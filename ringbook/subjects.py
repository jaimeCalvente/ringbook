"""Data subject requests: export or delete everything Ringbook holds for one phone number."""
from __future__ import annotations

import base64
import json
from pathlib import Path

from .audit import audit, entries
from .destinations.builtin import reveal_customer, reveal_details, reveal_note
from .privacy import number_hash, to_e164
from .store import connect, now_iso


class SubjectError(Exception):
    pass


def lookup(services, number):
    e164 = to_e164(number, services.profile.phone_region)
    if not e164:
        raise SubjectError("that is not a phone number Ringbook can read")
    return e164, number_hash(services.settings.hash_key, e164)


def matching_calls(conn, digest):
    return conn.execute("SELECT * FROM calls WHERE caller_hash=? OR contact_hash=? ORDER BY started_at",
                        (digest, digest)).fetchall()


def customers_of(conn, digest, calls):
    """Job-board customers for a number: the one stored under it, and the one the bookings of its calls went to
    (a caller who gave another number for the booking has the customer under that other number)."""
    ids = [row["id"] for row in calls]
    marks = ",".join("?" * len(ids))
    return conn.execute(
        "SELECT * FROM jb_customers WHERE phone_hash=? OR id IN"
        f" (SELECT customer_id FROM jb_bookings WHERE marker IN ({marks}))", (digest, *ids)).fetchall()


def export(services, number, actor, *, include_audio=False):
    e164, digest = lookup(services, number)
    vault = services.vault
    audio_dir = Path(services.settings.audio_dir)
    with connect(services.db, write=True) as conn:
        calls = []
        matched = matching_calls(conn, digest)
        for row in matched:
            item = {
                "id": row["id"],
                "received_via": row["source"],
                "started_at": row["started_at"],
                "duration_seconds": row["duration_seconds"],
                "caller": vault.decrypt_text(row["caller_enc"]),
                "state": row["state"],
                "call_type": row["call_type"],
                "summary": vault.decrypt_text(row["summary_enc"]),
                "transcript": vault.decrypt_json(row["transcript_enc"]),
                "details": (vault.decrypt_json(row["extraction_enc"]) or {}).get("fields"),
                "reasons": json.loads(row["reasons"]),
                "check_notes": json.loads(row["check_notes"]),
                "language": row["language"],
                "recording_basis": json.loads(row["meta"]).get("recording_basis"),
                "alerts": [dict(a) for a in conn.execute(
                    "SELECT reason, created_at, resolved_at FROM alerts WHERE call_id=?", (row["id"],))],
                "deliveries": [dict(d) for d in conn.execute(
                    "SELECT channel, status, attempted_at FROM deliveries WHERE call_id=?", (row["id"],))],
                "events": [dict(e) for e in conn.execute(
                    "SELECT state, at, actor FROM call_events WHERE call_id=? ORDER BY id", (row["id"],))],
                "booking_ref": row["booking_ref"],
                "audio_held": bool(row["audio_file"]),
                "history": entries(conn, call_id=row["id"]),
            }
            if include_audio and row["audio_file"]:
                audio = vault.decrypt((audio_dir / row["audio_file"]).read_bytes())
                item["audio_base64"] = base64.b64encode(audio).decode()
            calls.append(item)
        customers = []
        for row in customers_of(conn, digest, matched):
            customer = reveal_customer(vault, row)
            bookings = []
            for booking in conn.execute("SELECT * FROM jb_bookings WHERE customer_id=?", (customer["id"],)):
                notes = [{"body": reveal_note(vault, n), "created_at": n["created_at"]} for n in conn.execute(
                    "SELECT body, created_at, encrypted FROM jb_notes WHERE booking_id=?", (booking["id"],))]
                bookings.append({**dict(booking), "details": reveal_details(vault, booking), "notes": notes})
            customers.append({k: v for k, v in customer.items() if k not in {"phone_hash", "encrypted"}}
                             | {"bookings": bookings})
        audit(conn, actor, "privacy.exported", number_hash=digest, calls=len(calls), customers=len(customers))
    return {
        "phone_number": e164,
        "exported_at": now_iso(),
        "business": services.profile.business_name,
        "calls": calls,
        "job_board_customers": customers,
    }


def delete(services, number, actor, *, include_bookings=False):
    e164, digest = lookup(services, number)
    audio_dir = Path(services.settings.audio_dir)
    counts = {"calls": 0, "audio_files": 0, "customers": 0, "bookings": 0}
    with connect(services.db, write=True) as conn:
        matched = matching_calls(conn, digest)
        customers = customers_of(conn, digest, matched)  # found before the calls (and their bookings' markers) go
        for row in matched:
            if row["audio_file"]:
                (audio_dir / row["audio_file"]).unlink(missing_ok=True)
                counts["audio_files"] += 1
            conn.execute("DELETE FROM calls WHERE id=?", (row["id"],))
            counts["calls"] += 1
        for row in conn.execute("SELECT call_sid, caller_enc FROM twilio_pending").fetchall():
            if services.vault.decrypt_text(row["caller_enc"]) == e164:
                conn.execute("DELETE FROM twilio_pending WHERE call_sid=?", (row["call_sid"],))
        if include_bookings:
            for customer in customers:
                counts["bookings"] += conn.execute("DELETE FROM jb_bookings WHERE customer_id=?",
                                                   (customer["id"],)).rowcount
                conn.execute("DELETE FROM jb_customers WHERE id=?", (customer["id"],))
                counts["customers"] += 1
        audit(conn, actor, "privacy.deleted", number_hash=digest, include_bookings=include_bookings, **counts)
    return counts
