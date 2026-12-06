#!/usr/bin/env bash
# Nightly backup of Ringbook to an encrypted restic repository (for example a Hetzner Storage Box in the EU).
#
# What is saved: a consistent copy of the SQLite database (SQLite backup API, safe while the app runs) and the
# encrypted audio files. restic encrypts everything again with the repository password. What is NOT saved, on
# purpose: RINGBOOK_ENCRYPTION_KEYS, RINGBOOK_HASH_KEY and RINGBOOK_SECRET. Keep them in a password manager;
# without the encryption keys a restored backup cannot be read.
#
# Configuration comes from the environment, or from the file named in BACKUP_ENV_FILE:
#   RINGBOOK_DATA_DIR      folder holding ringbook.db and audio/ (required; for compose, the ringbook-data volume path)
#   RESTIC_REPOSITORY      e.g. sftp:u123456@u123456.your-storagebox.de:ringbook   (required)
#   RESTIC_PASSWORD_FILE   file with the repository password (or set RESTIC_PASSWORD)  (required)
#   BACKUP_KEEP_DAYS       snapshots older than this are deleted, default 30
#   BACKUP_STAGING         scratch folder, default /var/backups/ringbook-staging; emptied after every run
#   BACKUP_HEALTHCHECK_URL optional URL fetched after a successful run (dead man's switch)
#   RESTIC_BIN, PYTHON     tool names, default restic and python3
set -euo pipefail

if [ -n "${BACKUP_ENV_FILE:-}" ]; then
  set -a
  # shellcheck disable=SC1090
  . "$BACKUP_ENV_FILE"
  set +a
fi

: "${RINGBOOK_DATA_DIR:?RINGBOOK_DATA_DIR is required}"
: "${RESTIC_REPOSITORY:?RESTIC_REPOSITORY is required}"
if [ -z "${RESTIC_PASSWORD:-}" ] && [ -z "${RESTIC_PASSWORD_FILE:-}" ]; then
  echo "backup: set RESTIC_PASSWORD_FILE (or RESTIC_PASSWORD)" >&2
  exit 2
fi
export RESTIC_REPOSITORY
[ -z "${RESTIC_PASSWORD_FILE:-}" ] || export RESTIC_PASSWORD_FILE
[ -z "${RESTIC_PASSWORD:-}" ] || export RESTIC_PASSWORD

RESTIC="${RESTIC_BIN:-restic}"
PY="${PYTHON:-python3}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-30}"
STAGING="${BACKUP_STAGING:-/var/backups/ringbook-staging}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DB="$RINGBOOK_DATA_DIR/ringbook.db"

[ -f "$DB" ] || { echo "backup: $DB not found" >&2; exit 1; }
case "$KEEP_DAYS" in '' | *[!0-9]*) echo "backup: BACKUP_KEEP_DAYS must be a number" >&2; exit 2 ;; esac

umask 077
mkdir -p "$STAGING"
clean() { rm -rf "${STAGING:?}"/* "${STAGING:?}"/.[!.]* 2>/dev/null || true; }
trap clean EXIT
clean

echo "backup: copying the database"
"$PY" "$HERE/dbtool.py" backup "$DB" "$STAGING/ringbook.db"
COUNTS="$("$PY" "$HERE/dbtool.py" check "$STAGING/ringbook.db")"

if [ -d "$RINGBOOK_DATA_DIR/audio" ]; then
  cp -a "$RINGBOOK_DATA_DIR/audio" "$STAGING/audio"
else
  mkdir "$STAGING/audio"
fi
AUDIO_FILES="$(find "$STAGING/audio" -type f | wc -l | tr -d ' ')"
# The manifest lets restore.sh prove that what it restored is what was saved.
printf 'taken_at=%s\n%s audio_files=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$COUNTS" "$AUDIO_FILES" > "$STAGING/MANIFEST.txt"

echo "backup: uploading ($COUNTS audio_files=$AUDIO_FILES)"
"$RESTIC" backup --tag ringbook --host ringbook "$STAGING"
echo "backup: removing snapshots older than ${KEEP_DAYS} days"
"$RESTIC" forget --tag ringbook --host ringbook --keep-within "${KEEP_DAYS}d" --prune
"$RESTIC" check

if [ -n "${BACKUP_HEALTHCHECK_URL:-}" ]; then
  curl -fsS -m 10 --retry 2 -o /dev/null "$BACKUP_HEALTHCHECK_URL" || echo "backup: health check ping failed" >&2
fi
"$PY" "$HERE/dbtool.py" status "$RINGBOOK_DATA_DIR" backup  # the app's health report shows how old this is
echo "backup: done"
