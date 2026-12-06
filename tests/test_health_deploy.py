"""Monitoring and deployment: the public and the detailed health report, speech warm-up, the files under deploy/."""
import dataclasses
import json
import re
import shutil
import sqlite3
import subprocess
import time
from collections import namedtuple
from datetime import UTC, datetime, timedelta

import pytest
import yaml
from conftest import login, make_settings
from fastapi.testclient import TestClient
from test_backup import BASH, drill, usable_bash  # noqa: F401  (drill: a populated demo copy and the backup scripts)
from test_stereo import FakeWhisper

from ringbook import health
from ringbook.app import create_app
from ringbook.pipeline import ingest
from ringbook.profiles import ROOT
from ringbook.services import build_services
from ringbook.speech import FasterWhisperSpeech
from ringbook.store import connect

DEPLOY = ROOT / "deploy"


def local_client(app, host="127.0.0.1", **kwargs):
    return TestClient(app, base_url="http://127.0.0.1", client=(host, 50000), **kwargs)


def demo_settings(settings):
    return dataclasses.replace(settings, demo=True)


def real_settings(settings):
    """The settings of a real server (not demo mode): a backup is expected."""
    return dataclasses.replace(settings, demo=False)


def test_the_public_health_answer_says_nothing_but_ok(client_for):
    client = client_for()
    assert client.get("/health").json() == {"status": "ok"}


def test_the_detailed_report_is_for_admins_and_for_this_machine_only(client_for):
    client = client_for()
    services = client.app.state.workspace.active
    assert client.get("/api/health").status_code == 403  # the test client is an unknown address
    login(client, "jonas")
    assert client.get("/api/health").status_code == 403  # staff are not admins
    client.cookies.clear()
    login(client, "anke")
    assert client.get("/api/health").json()["status"] in {"ok", "warn"}
    app = client.app
    assert services
    for host, allowed in [("127.0.0.1", True), ("::1", True), ("172.30.0.1", True), ("10.0.0.7", True),
                          ("8.8.8.8", False), ("testclient", False)]:
        assert (local_client(app, host).get("/api/health").status_code == 200) is allowed, host
    # A request that went through the proxy carries the visitor's address in X-Forwarded-For: never local.
    assert local_client(app).get("/api/health", headers={"X-Forwarded-For": "203.0.113.9"}).status_code == 403


def checks(settings, runtime=None, now=None):
    report = health.report(settings, runtime or {"worker": False}, now)
    return report, {c["name"]: c for c in report["checks"]}


def test_a_healthy_demo_instance_is_ok_and_expects_no_backup(services):
    report, by = checks(demo_settings(services.settings))
    assert report["status"] == "ok" and by["database"]["status"] == "ok" and "demo" in by["backup"]["detail"]
    assert by["disk"]["status"] == "ok" and by["queue"]["status"] == "ok" and by["speech_model"]["detail"] == "not needed"


def test_a_real_server_warns_until_a_backup_and_a_restore_drill_have_been_recorded(services):
    settings = real_settings(services.settings)
    report, by = checks(settings)
    assert report["status"] == "warn"
    assert by["backup"]["status"] == by["restore_drill"]["status"] == "warn"
    now = datetime.now(UTC)
    status = {"last_backup_at": (now - timedelta(hours=5)).isoformat(), "last_drill_at": (now - timedelta(days=10)).isoformat()}
    (settings.data_dir / health.STATUS_FILE).write_text(json.dumps(status), encoding="utf-8")
    report, by = checks(settings)
    assert report["status"] == "ok" and "5 h" in by["backup"]["detail"] and "10 days" in by["restore_drill"]["detail"]
    status["last_backup_at"] = (now - timedelta(hours=40)).isoformat()
    status["last_drill_at"] = (now - timedelta(days=130)).isoformat()
    (settings.data_dir / health.STATUS_FILE).write_text(json.dumps(status), encoding="utf-8")
    _, by = checks(settings)
    assert "40 h" in by["backup"]["detail"] and by["backup"]["status"] == "warn"
    assert "130 days" in by["restore_drill"]["detail"] and by["restore_drill"]["status"] == "warn"


def test_calls_stuck_longer_than_the_limit_are_reported(services):
    call_id, _ = ingest(services, source="twilio", external_id="CA1", caller="+4915199990311", called="+493099990100",
                        started_at=datetime(2026, 11, 24, 9, 0, tzinfo=UTC), duration=60)
    settings = demo_settings(services.settings)
    report, by = checks(settings)
    assert by["queue"]["status"] == "ok" and "1 calls being processed, 0 stuck" in by["queue"]["detail"]
    old = (datetime.now(UTC) - timedelta(hours=5)).isoformat(timespec="seconds")
    with connect(services.db, write=True) as conn:
        conn.execute("UPDATE calls SET updated_at=? WHERE id=?", (old, call_id))
    report, by = checks(settings)
    assert by["queue"]["status"] == "warn" and "1 stuck for more than 2 h" in by["queue"]["detail"]
    assert report["status"] == "warn" and report["stuck_calls"] == 1
    later, _ = checks(dataclasses.replace(settings, stuck_hours=8))
    assert later["status"] == "ok"  # the limit is a setting (RINGBOOK_STUCK_HOURS)


def test_failed_calls_a_silent_worker_a_low_disk_and_a_broken_database_are_reported(services, monkeypatch):
    assert checks(services.settings, {"worker": True, "beat": time.time()})[1]["worker"]["status"] == "ok"
    assert checks(services.settings, {"worker": True})[1]["worker"]["status"] == "warn"
    stale, by = checks(services.settings, {"worker": True, "beat": time.time() - 900})
    assert stale["status"] == "fail" and by["worker"]["status"] == "fail"

    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda path: usage(100, 92, 8))
    assert checks(services.settings)[1]["disk"]["status"] == "warn"
    monkeypatch.setattr(shutil, "disk_usage", lambda path: usage(100, 98, 2))
    assert checks(services.settings)[0]["status"] == "fail"
    monkeypatch.undo()

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(health, "connect", broken)
    report = health.report(services.settings, {"worker": False})
    assert report["status"] == "fail" and report["checks"][0]["detail"] == "OperationalError"


def test_a_failing_report_is_an_http_503(client_for, monkeypatch):
    client = client_for()
    login(client)
    monkeypatch.setattr(health, "report", lambda settings, runtime: {"status": "fail", "checks": []})
    assert client.get("/api/health").status_code == 503


def test_the_speech_model_is_warmed_up_when_the_service_starts(tmp_path):
    calls = []

    class Model(FakeWhisper):
        def transcribe(self, path, **options):
            calls.append(open(path, "rb").read()[:4])  # noqa: SIM115
            return super().transcribe(path, **options)

    speech = FasterWhisperSpeech(model=Model([]))
    settings = make_settings(tmp_path, demo=True)
    app = create_app(services=build_services(settings, stt=speech), start_worker=False)
    with local_client(app) as client:
        deadline = time.time() + 5
        while time.time() < deadline and health.report(settings, {"worker": False}):
            state = client.get("/api/health").json()
            if next(c for c in state["checks"] if c["name"] == "speech_model")["detail"] == "ready":
                break
            time.sleep(0.05)
        assert next(c for c in state["checks"] if c["name"] == "speech_model")["detail"] == "ready"
    assert calls == [b"RIFF"]  # one second of silence, as a WAV file


def test_a_speech_model_that_cannot_warm_up_is_reported_not_fatal(tmp_path):
    class Broken:
        label, host, needs_audio = "broken", None, True

        def warm_up(self):
            raise RuntimeError("no model")

    settings = make_settings(tmp_path, demo=True)
    app = create_app(services=build_services(settings, stt=Broken()), start_worker=False)
    with local_client(app) as client:
        time.sleep(0.3)
        by = {c["name"]: c for c in client.get("/api/health").json()["checks"]}
    assert by["speech_model"]["detail"] == "failed" and by["speech_model"]["status"] == "warn"


@pytest.mark.skipif(not usable_bash(), reason="needs a working bash")
def test_backup_and_restore_record_their_age_for_the_health_report(drill):  # noqa: F811
    _, services, run, tmp_path = drill
    settings = real_settings(services.settings)
    assert run("backup.sh").returncode == 0
    status = json.loads((settings.data_dir / health.STATUS_FILE).read_text(encoding="utf-8"))
    assert "last_backup_at" in status and "last_drill_at" not in status
    assert run("restore.sh", (tmp_path / "restored").as_posix()).returncode == 0
    status = json.loads((settings.data_dir / health.STATUS_FILE).read_text(encoding="utf-8"))
    assert {"last_backup_at", "last_drill_at"} <= set(status)
    _, by = checks(settings)
    assert by["backup"]["status"] == by["restore_drill"]["status"] == "ok"


# Files under deploy/ ------------------------------------------------------------------------------------------

def unit(name):
    text = (DEPLOY / name).read_text(encoding="utf-8")
    return dict(re.findall(r"^([A-Za-z]+)=(.*)$", text, re.MULTILINE)), text


def test_the_image_runs_as_a_user_and_can_be_built_with_local_speech():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"^USER ringbook$", dockerfile, re.MULTILINE) and "HEALTHCHECK" in dockerfile
    assert "ARG UV_EXTRAS" in dockerfile
    assert "/data/models" in dockerfile  # model files live in the data volume


def test_the_local_demo_builds_the_image_and_stays_on_this_machine():
    local = yaml.safe_load((ROOT / "compose.yml").read_text(encoding="utf-8"))
    assert "build" in local["services"]["ringbook"] and local["services"]["ringbook"]["environment"]["RINGBOOK_DEMO"] == "1"
    for service in local["services"].values():
        assert all(port.startswith("127.0.0.1:") for port in service.get("ports", [])), service


def test_the_server_runs_the_published_image_behind_caddy():
    prod = yaml.safe_load((ROOT / "compose.prod.yml").read_text(encoding="utf-8"))
    app, caddy = prod["services"]["ringbook"], prod["services"]["caddy"]
    assert app["restart"] == "unless-stopped" and caddy["restart"] == "unless-stopped"
    assert "build" not in app and "RINGBOOK_IMAGE" in app["image"] and "RINGBOOK_TAG" in app["image"]
    assert app["ports"] == ["127.0.0.1:8160:8160"]  # from outside, Caddy is the only way in
    assert any("Caddyfile" in v for v in caddy["volumes"])
    assert "mail" not in prod["services"]  # the demo inbox never runs on a server


def test_systemd_units_cover_the_backup_timer_and_the_health_check():
    backup, _ = unit("ringbook-backup.service")
    assert backup["ExecStart"].endswith("backup.sh") and unit("ringbook-backup.timer")[0]["OnCalendar"]
    health_unit, _ = unit("ringbook-health.service")
    assert health_unit["ExecStart"].endswith("healthcheck.sh")
    assert "Persistent=true" in (DEPLOY / "ringbook-backup.timer").read_text(encoding="utf-8")
    assert unit("ringbook-health.timer")[0]["OnUnitActiveSec"] == "5min"


def test_the_env_example_names_what_the_server_compose_file_reads_and_holds_no_secret():
    read = set(re.findall(r"\$\{(RINGBOOK_[A-Z_]+)", (ROOT / "compose.prod.yml").read_text(encoding="utf-8")))
    text = (DEPLOY / "env.example").read_text(encoding="utf-8")
    documented = set(re.findall(r"^#?\s*(RINGBOOK_[A-Z_]+)=", text, re.MULTILINE))
    assert read and read - documented == set(), read - documented
    for name in ("ENCRYPTION_KEYS", "HASH_KEY", "SECRET", "TWILIO_AUTH_TOKEN", "SMTP_PASSWORD", "TWILIO_ACCOUNT_SID"):
        assert re.search(rf"^RINGBOOK_{name}=$", text, re.MULTILINE), name


@pytest.mark.skipif(not usable_bash(), reason="needs a working bash")
def test_the_health_check_script_reads_the_report_and_sets_its_exit_code(tmp_path):
    import http.server
    import threading

    body = {"ok": {"status": "ok", "checks": [{"name": "database", "status": "ok", "detail": "answers"}]},
            "warn": {"status": "warn", "checks": [{"name": "backup", "status": "warn", "detail": "40 h"}]},
            "fail": {"status": "fail", "checks": [{"name": "worker", "status": "fail", "detail": "silent"}]}}
    state = {"key": "ok"}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(503 if state["key"] == "fail" else 200)
            self.end_headers()
            self.wfile.write(json.dumps(body[state["key"]]).encode())

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env = {"RINGBOOK_HEALTH_URL": f"http://127.0.0.1:{server.server_port}/api/health", "PYTHON": "python"}
    import os

    def run(**extra):
        return subprocess.run([BASH, (DEPLOY / "healthcheck.sh").as_posix()], env={**os.environ, **env, **extra},
                              capture_output=True, text=True, check=False, timeout=30)

    try:
        assert run().returncode == 0 and "overall: ok" in run().stdout
        state["key"] = "warn"
        assert run().returncode == 1 and run(HEALTH_ALLOW_WARN="1").returncode == 0
        state["key"] = "fail"
        failed = run()
        assert failed.returncode == 1 and "worker: silent" in failed.stdout
    finally:
        server.shutdown()
    unreachable = subprocess.run([BASH, (DEPLOY / "healthcheck.sh").as_posix()],
                                 env={**os.environ, "RINGBOOK_HEALTH_URL": "http://127.0.0.1:9/api/health"},
                                 capture_output=True, text=True, check=False, timeout=30)
    assert unreachable.returncode == 2


def test_the_documents_name_only_files_and_commands_that_exist():
    import importlib

    text = " ".join((ROOT / name).read_text(encoding="utf-8")
                    for name in ("docs/operations.md", "docs/testing/README.md", "docs/legal/README.md"))
    for path in set(re.findall(r"`(deploy/[A-Za-z0-9._-]+)`", text)) | set(re.findall(r"\]\(\.\./(deploy/[A-Za-z0-9._-]+)\)", text)):
        assert (ROOT / path).exists(), path
    for module in set(re.findall(r"python -m (ringbook\.[a-z_]+)", text)):
        assert importlib.import_module(module), module
