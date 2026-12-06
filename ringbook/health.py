"""The detailed health report for monitoring: what an operator needs to know before a caller notices.

GET /health is public and says only "ok" (the database answers). GET /api/health is for signed-in admins and for
requests that come from this machine or its private network without having passed a proxy (for example
`curl http://127.0.0.1:8160/api/health` on the server); it reports the database, free disk space, the worker, the
speech model, the calls waiting or stuck, and the age of the last backup and the last restore drill. The overall
status is ok, warn (look at it today) or fail (the service is not working, HTTP 503).
"""
from __future__ import annotations

import ipaddress
import json
import shutil
import sqlite3
import time
from datetime import UTC, datetime, timedelta

from .store import FINAL_STATES, connect

BACKUP_STALE = timedelta(hours=26)  # a nightly backup that is more than a night late
DRILL_STALE = timedelta(days=100)  # a quarterly drill and a few weeks of slack
WORKER_STALE = 300  # seconds without the background worker coming round
DISK_WARN, DISK_FAIL = 0.10, 0.03  # share of the disk that is free
STATUS_FILE = "backup-status.json"  # written by deploy/backup.sh and deploy/restore.sh next to the database


def is_local(client_host, forwarded_for=None):
    """True for a request from this machine or its private network that did not come through the proxy."""
    if forwarded_for:
        return False
    try:
        address = ipaddress.ip_address(client_host or "")
    except ValueError:
        return False
    return address.is_loopback or address.is_private


def check(name, status, detail):
    return {"name": name, "status": status, "detail": detail}


def read_status(data_dir):
    try:
        return json.loads((data_dir / STATUS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def age(stamp, now):
    try:
        return now - datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return None


def hours(delta):
    return f"{delta.total_seconds() / 3600:.0f} h"


def backup_checks(settings, now):
    if settings.demo:
        return [check("backup", "ok", "demo mode: no backup expected")]
    status = read_status(settings.data_dir)
    last, drill = age(status.get("last_backup_at"), now), age(status.get("last_drill_at"), now)
    checks = []
    if last is None:
        checks.append(check("backup", "warn", "no backup has been recorded"))
    elif last > BACKUP_STALE:
        checks.append(check("backup", "warn", f"the last backup is {hours(last)} old"))
    else:
        checks.append(check("backup", "ok", f"the last backup is {hours(last)} old"))
    if drill is None:
        checks.append(check("restore_drill", "warn", "no restore drill has been recorded"))
    elif drill > DRILL_STALE:
        checks.append(check("restore_drill", "warn", f"the last restore drill is {drill.days} days old"))
    else:
        checks.append(check("restore_drill", "ok", f"the last restore drill is {drill.days} days old"))
    return checks


def report(settings, runtime, now=None):
    now = now or datetime.now(UTC)
    checks = []
    try:
        with connect(settings.db_path) as conn:
            conn.execute("SELECT 1")
            marks = ",".join("?" * len(FINAL_STATES))
            pending = conn.execute(
                f"SELECT updated_at FROM calls WHERE state NOT IN ({marks})", tuple(FINAL_STATES)).fetchall()
            failed = conn.execute("SELECT COUNT(*) FROM calls c JOIN alerts a ON a.call_id = c.id"
                                  " WHERE c.state='failed' AND a.resolved_at IS NULL").fetchone()[0]
            inbox = conn.execute("SELECT COUNT(*) FROM alerts WHERE resolved_at IS NULL").fetchone()[0]
        checks.append(check("database", "ok", "answers"))
    except (sqlite3.Error, OSError) as error:  # the report must still come back when the database does not
        return {"status": "fail", "checks": [check("database", "fail", type(error).__name__)]}

    usage = shutil.disk_usage(settings.data_dir if settings.data_dir.exists() else settings.data_dir.parent)
    free = usage.free / usage.total
    state = "fail" if free < DISK_FAIL else "warn" if free < DISK_WARN else "ok"
    checks.append(check("disk", state, f"{usage.free / 1e9:.1f} GB free ({free:.0%})"))

    if runtime.get("worker"):
        beat = runtime.get("beat")
        if beat is None:
            checks.append(check("worker", "warn", "the background worker has not run yet"))
        elif time.time() - beat > WORKER_STALE:
            checks.append(check("worker", "fail", f"the background worker last ran {time.time() - beat:.0f} s ago"))
        else:
            checks.append(check("worker", "ok", "running"))
    else:
        checks.append(check("worker", "ok", "not started in this process"))

    warm = runtime.get("warm", "not needed")
    checks.append(check("speech_model", "warn" if warm in {"loading", "failed"} else "ok", warm))

    stuck_after = timedelta(hours=settings.stuck_hours)
    stuck = [row for row in pending if (age(row["updated_at"], now) or timedelta()) > stuck_after]
    checks.append(check("queue", "warn" if stuck else "ok",
                        f"{len(pending)} calls being processed, {len(stuck)} stuck for more than {settings.stuck_hours} h"))
    checks.append(check("failed_calls", "warn" if failed else "ok", f"{failed} failed calls waiting for staff"))
    checks += backup_checks(settings, now)
    states = {c["status"] for c in checks}
    return {"status": "fail" if "fail" in states else "warn" if "warn" in states else "ok", "checks": checks,
            "inbox": inbox, "pending_calls": len(pending), "stuck_calls": len(stuck)}
