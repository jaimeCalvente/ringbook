"""Calls that need a person but have no recording to process: nobody answered, or the caller declined recording.

Each becomes one call row (keyed by the Twilio call id, so a repeated webhook finds it) that lands in the staff
inbox with an alert. A voicemail left afterwards is attached to the same row and goes through the normal pipeline.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from .. import escalation
from ..pipeline import ingest
from ..store import connect, now_iso

# A pending call that never reported how it ended (the caller hung up while it rang and Twilio sent nothing).
STALE_AFTER = timedelta(hours=2)
CALLBACK = "callback"


def get_pending(services, call_sid):
    with connect(services.db) as conn:
        return conn.execute("SELECT * FROM twilio_pending WHERE call_sid=?", (call_sid,)).fetchone()


def set_outcome(services, call_sid, outcome):
    with connect(services.db, write=True) as conn:
        conn.execute("UPDATE twilio_pending SET outcome=? WHERE call_sid=?", (outcome, call_sid))


def started_at(pending):
    return datetime.fromisoformat(pending["started_at"]) if pending else datetime.now(UTC)


def inbox_item(services, pipeline, params, *, reason, meta, call_type=None, duration=0, pending=None):
    """Create the call row once and put it in the inbox. Returns (call_id, created)."""
    call_id, created = ingest(
        services, source="twilio", external_id=params["CallSid"], caller=params.get("From"),
        called=params.get("To"), started_at=started_at(pending), duration=duration, meta=meta)
    if created:
        pipeline.to_staff(pipeline.load(call_id), [reason], call_type=call_type)
    return call_id, created


def missed_reason(status):
    if status == "canceled":
        return "Missed call: the caller hung up before anyone answered; callback needed"
    if status == "unreported":
        return "Missed call: the call ended without a status report; callback needed"
    return f"Missed call: nobody answered ({status}); callback needed"


def urgent_meta(meta, pending):
    """A caller who pressed the urgent key is escalated whatever happens next (a service line only)."""
    if pending is not None and pending["urgent"]:
        return escalation.merge(meta, [escalation.KEY])
    return meta


def missed_call(services, pipeline, params, status, pending=None):
    meta = urgent_meta({"missed": status, "recording_basis": "none: nobody answered, no recording of the call"},
                       pending)
    return inbox_item(services, pipeline, params, reason=missed_reason(status), call_type=CALLBACK, pending=pending,
                      meta=meta)


def declined_recording(services, pipeline, params, pending):
    """The call was answered but not recorded because the caller did not agree."""
    detail = (pending["consent"] or "").removeprefix("declined: ")
    verb = "objected to" if detail.startswith("pressed") else "did not agree to"
    return inbox_item(
        services, pipeline, params, pending=pending, duration=int(params.get("DialCallDuration") or 0),
        reason=f"Caller {verb} recording ({detail}); no recording was made, so take notes by hand if needed",
        meta={"recording_declined": detail, "recording_basis": f"none: caller declined ({detail})"})


def attach_voicemail(services, pipeline, params, pending=None):
    """Hand the voicemail recording to the pipeline. Returns the call id to run, or None for a repeat delivery."""
    call_sid = params["CallSid"]
    with connect(services.db) as conn:
        row = conn.execute("SELECT * FROM calls WHERE source='twilio' AND external_id=?", (call_sid,)).fetchone()
    if row is None:
        call_id, _ = missed_call(services, pipeline, params, "voicemail", pending)
    else:
        call_id = row["id"]
    call = pipeline.load(call_id)
    meta = call.meta
    if meta.get("recording_sid") == params.get("RecordingSid"):
        return None
    meta.update({"missed": meta.get("missed") or "voicemail", "voicemail": True, "dual_channel": False,
                 "recording_sid": params.get("RecordingSid"), "recording_url": params.get("RecordingUrl"),
                 "recording_basis": "voicemail the caller left after a prompt"})
    stamp = now_iso()
    with connect(services.db, write=True) as conn:
        # Back into the pipeline: the voicemail is transcribed and checked like a call. The alert stays open.
        conn.execute("UPDATE calls SET meta=?, duration_seconds=?, state='received', resolution=NULL,"
                     " resolved_by=NULL, resolved_at=NULL, reasons='[]', attempts=0, last_error=NULL, updated_at=?"
                     " WHERE id=?", (json.dumps(meta), int(params.get("RecordingDuration") or 0), stamp, call_id))
        conn.execute("INSERT INTO call_events (call_id, state, at) VALUES (?, 'received', ?)", (call_id, stamp))
    return call_id


def sweep(services, pipeline, now=None):
    """Turn calls that never reported an outcome into callback items. Returns how many were created."""
    now = now or datetime.now(UTC)
    limit = (now - STALE_AFTER).isoformat(timespec="seconds")
    with connect(services.db) as conn:
        rows = conn.execute("SELECT * FROM twilio_pending WHERE outcome IS NULL AND created_at < ?",
                            (limit,)).fetchall()
    created = 0
    for row in rows:
        params = {"CallSid": row["call_sid"], "From": services.vault.decrypt_text(row["caller_enc"]),
                  "To": row["called_number"]}
        _, new = missed_call(services, pipeline, params, "unreported", row)
        set_outcome(services, row["call_sid"], "unreported")
        created += new
    return created
