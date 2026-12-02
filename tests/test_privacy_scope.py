"""Subject access and erasure cover everything Phases 1 to 3 added: callback items, voicemails, objection notes,
alert and delivery logs, the encrypted job board, and customers stored under another number than the caller's."""
import json
from datetime import UTC, datetime

from conftest import count, run_fixture

from ringbook import subjects
from ringbook.pipeline import Pipeline, ingest
from ringbook.store import connect, now_iso
from ringbook.telephony import missed

NUMBER = "+4915199990311"
PARAMS = {"From": NUMBER, "To": "+493099990100"}


def seed(services):
    """A missed call, a voicemail with audio and transcript, and a caller who declined recording."""
    pipeline = Pipeline(services)
    callback, _ = missed.missed_call(services, pipeline, {**PARAMS, "CallSid": "CA1"}, "no-answer")
    voicemail, _ = ingest(services, source="twilio", external_id="CA2", caller=NUMBER, called=PARAMS["To"],
                          started_at=datetime(2026, 11, 24, 9, 0, tzinfo=UTC), duration=20, audio=b"RIFF voicemail",
                          meta={"missed": "voicemail", "voicemail": True, "recording_basis": "voicemail"})
    call = pipeline.load(voicemail)
    pipeline.to_staff(call, ["Voicemail left after a missed call: callback needed"], call_type="callback",
                      transcript_enc=services.vault.encrypt_json(
                          {"language": "de", "segments": [{"start": 0, "end": 3, "speaker": "unknown", "text": "Hallo"}]}))
    objection, _ = missed.declined_recording(
        services, pipeline, {**PARAMS, "CallSid": "CA3", "DialCallDuration": "40"},
        {"consent": "declined: pressed 2", "started_at": "2026-11-24T10:00:00+00:00"})
    with connect(services.db, write=True) as conn:
        for call_id in (callback, voicemail, objection):
            conn.execute("INSERT OR REPLACE INTO deliveries (call_id, channel, status, detail, attempted_at)"
                         " VALUES (?, 'email', 'sent', '', ?)", (call_id, now_iso()))
        conn.execute("INSERT INTO twilio_pending (call_sid, caller_enc, called_number, started_at, record, created_at)"
                     " VALUES ('CA9', ?, '+493099990100', ?, 0, ?)",
                     (services.vault.encrypt_text(NUMBER), now_iso(), now_iso()))
    return callback, voicemail, objection


def test_the_export_holds_callbacks_voicemails_objections_and_their_alert_logs(services):
    ids = seed(services)
    export = subjects.export(services, "0151 99990311", "anke", include_audio=True)
    assert {c["id"] for c in export["calls"]} == set(ids)
    by_type = {c["id"]: c for c in export["calls"]}
    voicemail = by_type[ids[1]]
    assert voicemail["audio_base64"] and voicemail["transcript"]["segments"][0]["text"] == "Hallo"
    assert voicemail["recording_basis"] == "voicemail"
    for item in export["calls"]:
        assert item["alerts"] and item["alerts"][0]["reason"]
        assert item["deliveries"] and item["deliveries"][0]["channel"] == "email"
        assert item["events"][0]["state"] == "received" and item["language"] in {None, "de"}
    assert "objected" in json.dumps(by_type[ids[2]]["reasons"])


def test_erasure_removes_every_trace_of_those_calls_including_alerts_deliveries_and_audio(services):
    ids = seed(services)
    marks = ",".join("?" * len(ids))
    assert count(services, "alerts", f"call_id IN ({marks})", ids) == 3
    counts = subjects.delete(services, NUMBER, "anke")
    assert counts["calls"] == 3 and counts["audio_files"] == 1
    for table in ("calls", "alerts", "deliveries", "call_events"):
        column = "id" if table == "calls" else "call_id"
        assert count(services, table, f"{column} IN ({marks})", ids) == 0, table
    assert not list(services.settings.audio_dir.glob("*.enc"))
    assert count(services, "twilio_pending") == 0
    with connect(services.db) as conn:
        entries = [r["detail"] for r in conn.execute("SELECT detail FROM audit WHERE action='privacy.deleted'")]
    assert len(entries) == 1 and "4915199990311" not in entries[0]
    assert subjects.export(services, NUMBER, "anke")["calls"] == []


def test_the_job_board_customer_is_found_by_the_callers_number_even_when_booked_under_another(services_for, fixtures):
    services = services_for("dental-clinic-valencia")
    run_fixture(services, fixtures["valencia-01-complete-appointment"])  # caller 960 000 377, booked for 600 000 214
    export = subjects.export(services, "+34 960 000 377", "lucia")
    customers = export["job_board_customers"]
    assert len(customers) == 1 and customers[0]["phone"] == "+34600000214" and customers[0]["bookings"][0]["notes"]
    assert "phone_hash" not in customers[0] and "encrypted" not in customers[0]
    kept = subjects.delete(services, "+34 960 000 377", "lucia")
    assert kept["customers"] == 0 and count(services, "jb_bookings") == 1  # bookings stay unless asked


def test_erasure_with_bookings_by_the_callers_number_removes_the_customer_booked_under_another(services_for, fixtures):
    services = services_for("dental-clinic-valencia")
    run_fixture(services, fixtures["valencia-01-complete-appointment"])
    counts = subjects.delete(services, "+34 960 000 377", "lucia", include_bookings=True)
    assert counts["customers"] == 1 and counts["bookings"] == 1
    assert count(services, "jb_customers") == 0 and count(services, "jb_notes") == 0
    raw = services.db.read_bytes() + (services.db.with_name(services.db.name + "-wal").read_bytes()
                                      if services.db.with_name(services.db.name + "-wal").exists() else b"")
    assert b"600000214" not in raw  # secure_delete and encryption: nothing readable is left behind
