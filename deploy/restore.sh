#!/usr/bin/env bash
# Restore a Ringbook backup into a NEW folder and prove it is usable. Never touches the live data.
#
#   deploy/restore.sh TARGET_DIR [SNAPSHOT_ID]      (SNAPSHOT_ID defaults to latest)
#
# Uses the same environment as backup.sh (RESTIC_REPOSITORY, RESTIC_PASSWORD_FILE, BACKUP_ENV_FILE).
# Afterwards TARGET_DIR/data holds ringbook.db and audio/. The script checks the database integrity and compares
# the row counts and the number of audio files with the manifest written at backup time; it fails if they differ.
#
# To start an instance on the restored data (the drill), use the SAME keys as production:
#   RINGBOOK_DATA_DIR=TARGET_DIR/data  RINGBOOK_ENCRYPTION_KEYS=...  RINGBOOK_HASH_KEY=...  RINGBOOK_SECRET=... \
#   RINGBOOK_PUBLIC_URL=http://127.0.0.1:8161  uv run uvicorn ringbook.app:app_from_env --factory --port 8161
# For a real recovery, stop the app, move the old data folder aside, and put TARGET_DIR/data in its place.
set -euo pipefail

if [ -n "${BACKUP_ENV_FILE:-}" ]; then
  set -a
  # shellcheck disable=SC1090
  . "$BACKUP_ENV_FILE"
  set +a
fi

TARGET="${1:?usage: restore.sh TARGET_DIR [SNAPSHOT_ID]}"
SNAPSHOT="${2:-latest}"
: "${RESTIC_REPOSITORY:?RESTIC_REPOSITORY is required}"
RESTIC="${RESTIC_BIN:-restic}"
PY="${PYTHON:-python3}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export RESTIC_REPOSITORY
[ -z "${RESTIC_PASSWORD_FILE:-}" ] || export RESTIC_PASSWORD_FILE
[ -z "${RESTIC_PASSWORD:-}" ] || export RESTIC_PASSWORD

if [ -e "$TARGET" ] && [ -n "$(ls -A "$TARGET" 2>/dev/null)" ]; then
  echo "restore: $TARGET exists and is not empty; choose a new folder" >&2
  exit 1
fi
umask 077
mkdir -p "$TARGET"

echo "restore: fetching snapshot $SNAPSHOT"
"$RESTIC" restore "$SNAPSHOT" --tag ringbook --host ringbook --target "$TARGET/.restored"

# The snapshot keeps the staging folder's path, so look for the manifest instead of assuming it.
MANIFEST="$(find "$TARGET/.restored" -name MANIFEST.txt | head -n 1)"
[ -n "$MANIFEST" ] || { echo "restore: no MANIFEST.txt in the snapshot" >&2; exit 1; }
SRC="$(dirname "$MANIFEST")"
mkdir -p "$TARGET/data"
mv "$SRC/ringbook.db" "$TARGET/data/ringbook.db"
mv "$SRC/audio" "$TARGET/data/audio"
cp "$MANIFEST" "$TARGET/MANIFEST.txt"
rm -rf "$TARGET/.restored"

COUNTS="$("$PY" "$HERE/dbtool.py" check "$TARGET/data/ringbook.db")"
AUDIO_FILES="$(find "$TARGET/data/audio" -type f | wc -l | tr -d ' ')"
RESTORED="$COUNTS audio_files=$AUDIO_FILES"
EXPECTED="$(grep -v '^taken_at=' "$TARGET/MANIFEST.txt")"
echo "restore: integrity check ok"
echo "restore: taken $(grep '^taken_at=' "$TARGET/MANIFEST.txt" | cut -d= -f2)"
echo "restore: restored $RESTORED"
if [ "$RESTORED" != "$EXPECTED" ]; then
  echo "restore: MISMATCH, the manifest says: $EXPECTED" >&2
  exit 1
fi
echo "restore: matches the manifest. Data folder: $TARGET/data"
# A restore that matched its manifest counts as a drill; the app's health report shows how long ago it was.
if [ -n "${RINGBOOK_DATA_DIR:-}" ] && [ -d "$RINGBOOK_DATA_DIR" ]; then
  "$PY" "$HERE/dbtool.py" status "$RINGBOOK_DATA_DIR" drill || echo "restore: could not record the drill" >&2
fi
