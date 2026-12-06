"""Deletes call data when the profile's retention periods run out.

Runs every hour inside the app, or once from the command line:
    uv run python -m ringbook.retention

Bookings in an external destination are the business's own records and are not touched. The built-in
job board keeps its customers, bookings and notes for retention.jobboard_days after the appointment.
"""
from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .audit import audit
from .signing import MAX_SKEW_SECONDS
from .store import connect


def cutoff(now, **delta):
    return (now - timedelta(**delta)).isoformat(timespec="seconds")


def strip_quotes(vault, token):
    """Keep checked values but drop the transcript excerpts that backed them."""
    extraction = vault.decrypt_json(token)
    if extraction is None:
        return None
    extraction.pop("proposals", None)
    for field in extraction.get("fields", {}).values():
        field["quote"] = None
    return vault.encrypt_json(extraction)


def purge_jobboard(conn, profile_id, limit):
    """Delete job-board bookings (with their notes) whose appointment is older than the limit, then
    customers left without bookings. Bookings of other profiles are kept; bookings whose call
    record is already gone count as this profile's."""
    deleted = conn.execute(
        "DELETE FROM jb_bookings WHERE starts_at < ? AND (marker IN (SELECT id FROM calls WHERE profile_id=?)"
        " OR marker NOT IN (SELECT id FROM calls))", (limit, profile_id)).rowcount
    conn.execute("DELETE FROM jb_customers WHERE created_at < ? AND id NOT IN (SELECT customer_id FROM jb_bookings)",
                 (limit,))
    return deleted


def purge(services, now=None):
    now = now or datetime.now(UTC)
    rules = services.profile.retention
    profile_id = services.profile.id
    audio_dir = Path(services.settings.audio_dir)
    counts = {"audio": 0, "transcripts": 0, "calls": 0, "jobboard": 0, "pending": 0}
    with connect(services.db, write=True) as conn:
        rows = conn.execute(
            "SELECT id, audio_file FROM calls WHERE profile_id=? AND audio_file IS NOT NULL"
            " AND (state='ignored' OR started_at < ?)", (profile_id, cutoff(now, hours=rules.audio_hours))).fetchall()
        for row in rows:
            (audio_dir / row["audio_file"]).unlink(missing_ok=True)
            conn.execute("UPDATE calls SET audio_file=NULL, audio_deleted_at=? WHERE id=?",
                         (now.isoformat(timespec="seconds"), row["id"]))
            counts["audio"] += 1

        rows = conn.execute(
            "SELECT id, extraction_enc FROM calls WHERE profile_id=? AND transcript_enc IS NOT NULL AND started_at < ?",
            (profile_id, cutoff(now, days=rules.transcript_days))).fetchall()
        for row in rows:
            conn.execute(
                "UPDATE calls SET transcript_enc=NULL, classification_enc=NULL, extraction_enc=?,"
                " transcript_deleted_at=? WHERE id=?",
                (strip_quotes(services.vault, row["extraction_enc"]), now.isoformat(timespec="seconds"), row["id"]))
            counts["transcripts"] += 1

        rows = conn.execute("SELECT id, audio_file FROM calls WHERE profile_id=? AND started_at < ?",
                            (profile_id, cutoff(now, days=rules.record_days))).fetchall()
        for row in rows:
            if row["audio_file"]:
                (audio_dir / row["audio_file"]).unlink(missing_ok=True)
            conn.execute("DELETE FROM calls WHERE id=?", (row["id"],))
            counts["calls"] += 1

        counts["jobboard"] = purge_jobboard(conn, profile_id, cutoff(now, days=rules.jobboard_days))
        counts["pending"] = conn.execute("DELETE FROM twilio_pending WHERE created_at < ?",
                                         (cutoff(now, days=1),)).rowcount
        conn.execute("DELETE FROM login_failures WHERE updated_at < ?", (time.time() - 86400,))
        conn.execute("DELETE FROM upload_signatures WHERE seen_at < ?", (time.time() - 2 * MAX_SKEW_SECONDS,))
        if any(counts.values()):
            audit(conn, "retention", "retention.purged", **counts)

    # Audio left behind by an interrupted upload or deletion.
    known = set()
    with connect(services.db) as conn:
        known = {row["audio_file"] for row in conn.execute("SELECT audio_file FROM calls WHERE audio_file IS NOT NULL")}
    if audio_dir.exists():
        for path in audio_dir.iterdir():
            if path.name not in known and path.stat().st_mtime < time.time() - 3600:
                path.unlink(missing_ok=True)
    return counts


def main():
    from .services import build_services

    services = build_services()
    counts = purge(services)
    print(f"Deleted audio for {counts['audio']} calls, transcripts for {counts['transcripts']} calls, "
          f"{counts['calls']} call records, {counts['jobboard']} job board bookings and {counts['pending']} unfinished Twilio calls.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
