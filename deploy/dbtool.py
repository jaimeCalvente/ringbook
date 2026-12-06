#!/usr/bin/env python3
"""SQLite helpers for backup.sh and restore.sh. Standard library only, so the host needs nothing but Python 3.

    dbtool.py backup SOURCE DEST   consistent online copy (SQLite backup API, safe while Ringbook runs)
    dbtool.py check DB             integrity check, then print the row counts used to compare a restore
    dbtool.py status DIR KIND      record that a backup or a restore drill just succeeded (KIND: backup or drill)
                                   in DIR/backup-status.json, which the app's detailed health report reads
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime

COUNTED = ("calls", "jb_customers", "jb_bookings", "jb_notes", "users")


def backup(source, dest):
    with closing(sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30)) as src, \
            closing(sqlite3.connect(dest)) as out:
        src.backup(out)


def check(path):
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
        result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise SystemExit(f"integrity check failed: {result}")
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {name: conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] for name in COUNTED if name in tables}


def record(folder, kind):
    path = os.path.join(folder, "backup-status.json")
    try:
        with open(path, encoding="utf-8") as handle:
            status = json.load(handle)
    except (OSError, ValueError):
        status = {}
    status[f"last_{kind}_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    temporary = path + ".part"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(status, handle)
    os.replace(temporary, path)
    os.chmod(path, 0o644)  # the app (another user in the container) reads it


def main(argv):
    if len(argv) == 3 and argv[0] == "backup":
        backup(argv[1], argv[2])
        return 0
    if len(argv) == 2 and argv[0] == "check":
        print(" ".join(f"{name}={count}" for name, count in check(argv[1]).items()))
        return 0
    if len(argv) == 3 and argv[0] == "status" and argv[2] in {"backup", "drill"}:
        record(argv[1], argv[2])
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
