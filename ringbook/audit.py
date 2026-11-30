"""The audit log: who looked at, changed, booked, exported or deleted what.

Entries hold call ids, field names and counts, never transcript text or phone numbers.
"""
from __future__ import annotations

import json

from .store import now_iso


def audit(conn, actor, action, call_id=None, **detail):
    conn.execute("INSERT INTO audit (at, actor, action, call_id, detail) VALUES (?, ?, ?, ?, ?)",
                 (now_iso(), actor, action, call_id, json.dumps(detail, ensure_ascii=False, sort_keys=True)))


def entries(conn, *, call_id=None, limit=200):
    query = "SELECT * FROM audit"
    args = []
    if call_id:
        query += " WHERE call_id=?"
        args.append(call_id)
    rows = conn.execute(query + " ORDER BY id DESC LIMIT ?", (*args, limit)).fetchall()
    return [{**dict(row), "detail": json.loads(row["detail"])} for row in rows]
