import json
import logging
from datetime import datetime, timedelta

from conftest import add_customer, count, run_fixture
from cryptography.fernet import Fernet

from ringbook import subjects
from ringbook.crypto import Vault, rotate_all
from ringbook.pipeline import Pipeline
from ringbook.privacy import MaskPhoneNumbers, mask_text, number_hash
from ringbook.retention import purge
from ringbook.store import connect


def test_phone_numbers_are_masked_in_log_lines():
    assert mask_text("Call from +49 151 99990311 to 030 9999 0100") == "Call from +49*********11 to 03*******00"
    assert mask_text("UK 07700 900417 and 0044 20 7946 0321") == "UK 07*******17 and 00**********21"
    # Dates, times, call ids and amounts stay readable.
    unchanged = "Call 3f9a12bc at 2026-11-23 09:14, 59 Euro, attempt 2 of 3"
    assert mask_text(unchanged) == unchanged


def test_the_log_filter_masks_numbers_passed_as_arguments(caplog):
    logger = logging.getLogger("ringbook.test")
    caplog.handler.addFilter(MaskPhoneNumbers())
    with caplog.at_level(logging.INFO, logger="ringbook.test"):
        logger.info("Caller %s asked for a callback on %s", "+4917699990528", "0176 9999 0528")
    assert caplog.messages == ["Caller +49*********28 asked for a callback on 01********28"]


def test_audio_and_transcripts_are_encrypted_at_rest(services, fixtures):
    call = run_fixture(services, fixtures["berlin-02-missing-address"], audio=b"RIFF secret audio bytes")
    raw = services.settings.db_path.read_bytes()
    for text in ("Yılmaz", "Spülmaschine", "Donnerstag", "+4917699990187"):
        assert text.encode() not in raw
    audio = services.settings.audio_dir / call.audio_file
    assert b"secret audio" not in audio.read_bytes()
    assert services.vault.decrypt(audio.read_bytes()) == b"RIFF secret audio bytes"


def test_key_rotation_re_encrypts_everything_with_the_new_key(services, fixtures, tmp_path):
    run_fixture(services, fixtures["berlin-02-missing-address"], audio=b"RIFF audio")
    old_key = services.settings.encryption_keys[0]
    new_key = Fernet.generate_key().decode()
    with connect(services.db, write=True) as conn:
        rotated = rotate_all(conn, Vault([new_key, old_key]), services.settings.audio_dir)
    assert rotated >= 5
    only_new = Vault([new_key])
    with connect(services.db) as conn:
        row = conn.execute("SELECT * FROM calls").fetchone()
    assert only_new.decrypt_json(row["transcript_enc"])["segments"]
    assert only_new.decrypt((services.settings.audio_dir / row["audio_file"]).read_bytes()) == b"RIFF audio"


def test_retention_deletes_audio_then_transcripts_then_records(services, fixtures):
    call = run_fixture(services, fixtures["berlin-01-complete-booking"], audio=b"RIFF audio")
    started = datetime.fromisoformat("2026-11-23T08:14:00+00:00")
    rules = services.profile.retention

    assert purge(services, now=started + timedelta(hours=rules.audio_hours - 1))["audio"] == 0
    counts = purge(services, now=started + timedelta(hours=rules.audio_hours + 1))
    assert counts["audio"] == 1 and counts["transcripts"] == 0
    assert not list(services.settings.audio_dir.iterdir())

    counts = purge(services, now=started + timedelta(days=rules.transcript_days + 1))
    assert counts["transcripts"] == 1
    row = Pipeline(services).load(call.id)
    assert row.transcript_enc is None and row.classification_enc is None
    fields = row.decrypt_json("extraction_enc")["fields"]
    assert fields["address"]["value"] == "Kastanienallee 41, 10435 Berlin"
    assert all(f["quote"] is None for f in fields.values())

    counts = purge(services, now=started + timedelta(days=rules.record_days + 1))
    assert counts["calls"] == 1
    assert count(services, "calls") == 0
    assert count(services, "alerts") == 0
    # The booking is the business's own record and stays.
    assert count(services, "jb_bookings") == 1


def test_spam_audio_is_deleted_straight_away(services_for, fixtures):
    services = services_for("hair-salon-manchester")
    call = run_fixture(services, fixtures["manchester-03-sales-call"], audio=b"RIFF spam")
    assert call.state == "ignored" and call.audio_file is None
    assert not list(services.settings.audio_dir.glob("*.enc"))


def test_export_returns_everything_held_for_a_number_and_is_audited(services_for, fixtures):
    services = services_for("hair-salon-manchester")
    add_customer(services, "Margaret O'Brien", "+441614960733")
    run_fixture(services, fixtures["manchester-04-repeat-customer"], audio=b"RIFF audio")
    run_fixture(services, fixtures["manchester-01-complete-booking"])
    export = subjects.export(services, "0161 496 0733", "sarah", include_audio=True)
    assert export["phone_number"] == "+441614960733"
    assert len(export["calls"]) == 1
    exported = export["calls"][0]
    assert exported["transcript"]["segments"][1]["text"].startswith("Morning Sarah")
    assert exported["details"]["service"]["value"] == "blow_dry"
    assert exported["audio_base64"]
    assert export["job_board_customers"][0]["bookings"][0]["notes"]
    with connect(services.db) as conn:
        entry = conn.execute("SELECT * FROM audit WHERE action='privacy.exported'").fetchone()
    assert entry["actor"] == "sarah"
    assert "4960733" not in entry["detail"]
    assert json.loads(entry["detail"])["number_hash"] == number_hash(services.settings.hash_key, "+441614960733")


def test_deleting_a_number_cascades_and_leaves_only_a_hashed_audit_entry(services_for, fixtures):
    services = services_for("dental-clinic-valencia")
    first = run_fixture(services, fixtures["valencia-01-complete-appointment"], audio=b"RIFF audio")
    # The patient gave a mobile number, so the call is found by that number as well as by caller ID.
    counts = subjects.delete(services, "+34 600 000 214", "lucia")
    assert counts == {"calls": 1, "audio_files": 1, "customers": 0, "bookings": 0}
    assert count(services, "calls") == 0
    assert count(services, "alerts", "call_id=?", (first.id,)) == 0
    assert not list(services.settings.audio_dir.glob("*.enc"))
    assert count(services, "jb_bookings") == 1  # kept unless asked for

    counts = subjects.delete(services, "+34 600 000 214", "lucia", include_bookings=True)
    assert counts["customers"] == 1 and counts["bookings"] == 1
    assert count(services, "jb_customers") == 0 and count(services, "jb_notes") == 0
    with connect(services.db) as conn:
        details = [r["detail"] for r in conn.execute("SELECT detail FROM audit WHERE action='privacy.deleted'")]
    assert len(details) == 2
    assert not any("600000214" in d or "600 000 214" in d for d in details)
