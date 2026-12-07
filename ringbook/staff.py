"""What staff can do with a call: fix fields, book it themselves, dismiss it, mark it handled, retry it."""
from __future__ import annotations

import json

from . import escalation
from .audit import audit
from .pipeline import Retry, check_staff_value
from .store import connect, now_iso


class ActionRefused(Exception):
    pass


def update_fields(pipeline, call_id, changes, actor):
    services = pipeline.services
    profile = services.profile
    call = pipeline.load(call_id)
    if call is None:
        raise ActionRefused("call not found")
    if call.state not in {"needs_staff", "failed"}:
        raise ActionRefused("only calls waiting for staff can be changed")
    unknown = set(changes) - {f.name for f in profile.fields}
    if unknown:
        raise ActionRefused(f"unknown field(s): {', '.join(sorted(unknown))}")
    checked = {}
    for name, value in changes.items():
        try:
            checked[name] = check_staff_value(profile.field(name), value, profile)
        except ValueError as error:
            raise ActionRefused(str(error)) from None
    extraction = call.decrypt_json("extraction_enc") or {"proposals": {}}
    fields = extraction.setdefault("fields", {})
    history = extraction.setdefault("history", [])
    for name, value in checked.items():
        previous = fields.get(name, {})
        if value is None:
            fields[name] = {"name": name, "status": "missing", "value": None, "quote": None, "source": "staff",
                            "reason": "cleared by staff"}
        else:
            fields[name] = {"name": name, "status": "accepted", "value": value, "quote": None, "source": "staff",
                            "reason": None}
        history.append({"field": name, "by": actor, "at": now_iso(), "previous_source": previous.get("source"),
                        "previous_status": previous.get("status")})
    with connect(services.db, write=True) as conn:
        conn.execute("UPDATE calls SET extraction_enc=?, updated_at=? WHERE id=?",
                     (services.vault.encrypt_json(extraction), now_iso(), call_id))
        audit(conn, actor, "field.changed", call_id, fields=sorted(checked))
    return fields


def staff_book(pipeline, call_id, actor):
    services = pipeline.services
    profile = services.profile
    call = pipeline.load(call_id)
    if call is None:
        raise ActionRefused("call not found")
    if not profile.book_on:
        raise ActionRefused("this business does not take bookings from calls")
    if call.state != "needs_staff":
        raise ActionRefused("only calls waiting for staff can be booked by hand")
    fields = (call.decrypt_json("extraction_enc") or {}).get("fields", {})
    missing = [s.name for s in profile.fields if s.required and fields.get(s.name, {}).get("status") != "accepted"]
    if missing:
        raise ActionRefused(f"fill in the required field(s) first: {', '.join(missing)}")
    pipeline.advance(call, "checked", actor=actor, reasons="[]")
    try:
        pipeline.book(call, actor=actor)
    except Retry as problem:
        pipeline.retry_later(call, str(problem))
    call = pipeline.load(call_id)
    with connect(services.db, write=True) as conn:
        audit(conn, actor, "booking.created_by_staff", call_id, outcome=call.state)
        if call.state == "booked":
            conn.execute("UPDATE alerts SET resolved_at=? WHERE call_id=?", (now_iso(), call_id))
            conn.execute("UPDATE calls SET resolution='booked', resolved_by=?, resolved_at=? WHERE id=?",
                         (actor, now_iso(), call_id))
    return call.state


def resolve(pipeline, call_id, actor, resolution):
    if resolution not in {"handled", "dismissed"}:
        raise ActionRefused("resolution must be handled or dismissed")
    call = pipeline.load(call_id)
    if call is None:
        raise ActionRefused("call not found")
    if call.state not in {"needs_staff", "failed"}:
        raise ActionRefused("only calls waiting for staff can be resolved")
    with connect(pipeline.services.db, write=True) as conn:
        conn.execute("UPDATE calls SET resolution=?, resolved_by=?, resolved_at=?, updated_at=? WHERE id=?",
                     (resolution, actor, now_iso(), now_iso(), call_id))
        conn.execute("UPDATE alerts SET resolved_at=? WHERE call_id=?", (now_iso(), call_id))
        audit(conn, actor, f"call.{resolution}", call_id)


def take(pipeline, call_id, actor):
    """An engineer takes an escalated call ("I'm on it"): recorded once, which stops the backup alert, and sent to
    the ticket. The call stays in the inbox until it is marked handled."""
    services = pipeline.services
    call = pipeline.load(call_id)
    if call is None:
        raise ActionRefused("call not found")
    if not escalation.reasons_of(call.meta) or call.state != "needs_staff":
        raise ActionRefused("only escalated calls waiting for staff can be taken")
    if call.meta["escalation"].get("taken_by"):
        raise ActionRefused("this call has already been taken")
    with connect(services.db, write=True) as conn:
        conn.execute("UPDATE calls SET meta=?, updated_at=? WHERE id=?",
                     (json.dumps(escalation.take(call.meta, actor)), now_iso(), call_id))
        audit(conn, actor, "escalation.taken", call_id)
    if services.tickets is not None:
        services.tickets.send(call_id, email=False)


def retry(pipeline, call_id, actor):
    call = pipeline.load(call_id)
    if call is None:
        raise ActionRefused("call not found")
    if call.state != "failed":
        raise ActionRefused("only failed calls can be retried")
    resume = call.meta.get("resume_state", "received")
    meta = {k: v for k, v in call.meta.items() if k != "resume_state"}
    pipeline.advance(call, resume, actor=actor, attempts=0, last_error=None, reasons="[]", meta=json.dumps(meta))
    with connect(pipeline.services.db, write=True) as conn:
        conn.execute("UPDATE alerts SET resolved_at=? WHERE call_id=?", (now_iso(), call_id))
        audit(conn, actor, "call.retried", call_id, from_state=resume)
    return pipeline.run(call_id)
