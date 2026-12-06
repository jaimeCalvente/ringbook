"""Backup and restore drill. restic is replaced by a small stand-in that copies folders, so this checks
backup.sh, restore.sh and dbtool.py (what is saved, the manifest, the integrity and count checks), not restic."""
import dataclasses
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import login, run_fixture
from fastapi.testclient import TestClient

from ringbook.app import create_app
from ringbook.config import ROOT
from ringbook.services import build_services

DEPLOY = ROOT / "deploy"
BASH = shutil.which("bash")

FAKE_RESTIC = """#!/usr/bin/env bash
set -e
REPO="$RESTIC_REPOSITORY"
cmd="$1"; shift
case "$cmd" in
  backup)
    path="${@: -1}"
    n=$(ls "$REPO" 2>/dev/null | wc -l)
    dest="$REPO/snap-$((n + 1))/$(basename "$path")"
    mkdir -p "$dest"
    cp -a "$path"/. "$dest"/
    echo "$cmd $*" >> "$REPO.log" ;;
  restore)
    target=""
    while [ $# -gt 0 ]; do [ "$1" = --target ] && target="$2"; shift; done
    snap=$(ls -d "$REPO"/snap-* | sort -V | tail -1)
    mkdir -p "$target"
    cp -a "$snap"/. "$target"/ ;;
  forget | check)
    echo "$cmd $*" >> "$REPO.log" ;;
  *) echo "unexpected restic command $cmd" >&2; exit 1 ;;
esac
"""


def usable_bash():
    if not BASH:
        return False
    try:
        probe = subprocess.run([BASH, "-c", "echo $BASH_VERSION"], check=False, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return False
    return probe.returncode == 0 and probe.stdout.strip() != ""


pytestmark = pytest.mark.skipif(not usable_bash(), reason="needs a working bash")


def posix(path):
    return Path(path).as_posix()


@pytest.fixture
def drill(tmp_path, client_for, fixtures):
    client = client_for()
    login(client)
    services = client.app.state.workspace.active
    run_fixture(services, fixtures["berlin-01-complete-booking"], audio=b"RIFF fake audio")
    fake = tmp_path / "restic"
    fake.write_text(FAKE_RESTIC, encoding="utf-8", newline="\n")
    fake.chmod(0o755)
    repo = tmp_path / "repo"
    repo.mkdir()
    env = {**os.environ, "RINGBOOK_DATA_DIR": posix(services.settings.data_dir), "RESTIC_REPOSITORY": posix(repo),
           "RESTIC_PASSWORD": "repo-password-for-tests", "RESTIC_BIN": posix(fake), "PYTHON": posix(sys.executable),
           "BACKUP_STAGING": posix(tmp_path / "staging"), "BACKUP_KEEP_DAYS": "30"}
    env.pop("BACKUP_ENV_FILE", None)

    def run(script, *args, **extra):
        return subprocess.run([BASH, posix(DEPLOY / script), *args], env={**env, **extra}, check=False, capture_output=True,
                              text=True, timeout=120)

    return client, services, run, tmp_path


def test_backup_then_restore_gives_an_instance_with_the_same_bookings(drill):
    client, services, run, tmp_path = drill
    before = client.get("/api/bookings").json()["bookings"]
    assert len(before) == 1

    saved = run("backup.sh")
    assert saved.returncode == 0, saved.stderr
    assert "calls=1" in saved.stdout and "jb_bookings=1" in saved.stdout and "audio_files=1" in saved.stdout
    assert not list((tmp_path / "staging").iterdir())  # nothing is left behind in the scratch folder

    log = (tmp_path / "repo.log").read_text(encoding="utf-8")
    assert "--keep-within 30d" in log and "--prune" in log and "check" in log

    restored = tmp_path / "restored"
    result = run("restore.sh", posix(restored))
    assert result.returncode == 0, result.stderr
    assert "integrity check ok" in result.stdout and "matches the manifest" in result.stdout
    assert (restored / "data" / "ringbook.db").exists() and len(list((restored / "data" / "audio").iterdir())) == 1

    settings = dataclasses.replace(services.settings, data_dir=restored / "data")
    second = TestClient(create_app(services=build_services(settings), start_worker=False),
                        base_url=settings.public_url)
    login(second)
    assert second.get("/api/bookings").json()["bookings"] == before
    assert [c["id"] for c in second.get("/api/calls").json()["calls"]] == \
        [c["id"] for c in client.get("/api/calls").json()["calls"]]


def test_the_live_data_is_never_modified_by_a_backup(drill):
    _, services, run, _ = drill
    before = (services.db.stat().st_size, sorted(p.name for p in services.settings.audio_dir.iterdir()))
    assert run("backup.sh").returncode == 0
    assert (services.db.stat().st_size, sorted(p.name for p in services.settings.audio_dir.iterdir())) == before


def test_restore_refuses_a_folder_that_is_not_empty(drill):
    _, _, run, tmp_path = drill
    assert run("backup.sh").returncode == 0
    target = tmp_path / "occupied"
    target.mkdir()
    (target / "keep.txt").write_text("x", encoding="utf-8")
    result = run("restore.sh", posix(target))
    assert result.returncode == 1 and "not empty" in result.stderr
    assert (target / "keep.txt").exists()


def test_restore_fails_when_the_restored_data_does_not_match_the_manifest(drill):
    _, _, run, tmp_path = drill
    assert run("backup.sh").returncode == 0
    snapshot = next((tmp_path / "repo").glob("snap-*/staging"))
    for path in snapshot.joinpath("audio").iterdir():
        path.unlink()  # a damaged repository: the audio file is gone
    result = run("restore.sh", posix(tmp_path / "restored"))
    assert result.returncode == 1 and "MISMATCH" in result.stderr


def test_restore_fails_on_a_damaged_database(drill):
    _, _, run, tmp_path = drill
    assert run("backup.sh").returncode == 0
    database = next((tmp_path / "repo").glob("snap-*/staging/ringbook.db"))
    data = bytearray(database.read_bytes())
    data[4096:4196] = b"\x00" * 100
    database.write_bytes(bytes(data))
    result = run("restore.sh", posix(tmp_path / "restored"))
    assert result.returncode != 0


def test_backup_explains_missing_settings(drill):
    _, _, run, _ = drill
    result = run("backup.sh", RESTIC_PASSWORD="", RESTIC_PASSWORD_FILE="")
    assert result.returncode == 2 and "RESTIC_PASSWORD_FILE" in result.stderr
    result = run("backup.sh", RESTIC_REPOSITORY="")
    assert result.returncode != 0 and "RESTIC_REPOSITORY" in result.stderr
