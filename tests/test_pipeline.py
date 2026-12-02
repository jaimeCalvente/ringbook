import json
from datetime import UTC, datetime, timedelta

from conftest import add_customer, count, reasons, run_fixture

from ringbook.destinations.builtin import JobBoard
from ringbook.fixtures import call_kwargs
from ringbook.pipeline import Pipeline, ingest
from ringbook.privacy import number_hash
from ringbook.router import FakeChat, ModelUnavailable
from ringbook.staff import ActionRefused, staff_book, update_fields
from ringbook.store import connect


class CountingChat(FakeChat):
    def __init__(self, fixtures):
        super().__init__(fixtures)
        self.calls = 0

    def complete(self, messages, schema_name, schema):
        self.calls += 1
        return super().complete(messages, schema_name, schema)


class CrashAfterCreate(JobBoard):
    """Creates the booking, then dies before Ringbook can record that it did."""

    def __init__(self, path, vault, hash_key):
        super().__init__(path, vault, hash_key)
        self.crash = True

    def create_booking(self, customer_id, booking, key):
        created = super().create_booking(customer_id, booking, key)
        if self.crash:
            self.crash = False
            raise SystemExit("process killed")
        return created


def test_a_complete_call_becomes_one_verified_booking_with_a_private_note(services, fixtures):
    call = run_fixture(services, fixtures["berlin-01-complete-booking"])
    assert call.state == "booked"
    with connect(services.db) as conn:
        booking = conn.execute("SELECT * FROM jb_bookings").fetchone()
        customer = conn.execute("SELECT * FROM jb_customers").fetchone()
        note = services.vault.decrypt_text(conn.execute("SELECT body FROM jb_notes").fetchone()["body"])
    assert booking["marker"] == call.id
    assert booking["starts_at"] == "2026-11-25T08:00:00+01:00"
    assert booking["ends_at"] == "2026-11-25T12:00:00+01:00"
    assert services.vault.decrypt_json(booking["details"]) == {"appliance": "washing_machine", "callout_fee": "59.00 EUR",
                                              "fault": "pumpt das Wasser nicht mehr ab"}
    assert [services.vault.decrypt_text(customer[c]) for c in ("name", "phone")] == ["Katrin Hoffmann", "+4915199990311"]
    assert f"http://127.0.0.1/calls/{call.id}" in note
    assert "twilio" not in note.lower()


def test_delivering_the_same_call_twice_creates_nothing_twice(services, fixtures):
    fixture = fixtures["berlin-01-complete-booking"]
    first = run_fixture(services, fixture)
    second_id, created = ingest(services, **call_kwargs(fixture))
    assert (second_id, created) == (first.id, False)
    Pipeline(services).run(second_id)
    Pipeline(services).run(first.id)
    assert count(services, "calls") == 1
    assert count(services, "jb_bookings") == 1
    assert count(services, "jb_customers") == 1
    assert count(services, "jb_notes") == 1


def test_running_a_finished_call_again_does_not_call_the_model(services_for, fixtures):
    chat = CountingChat(fixtures)
    services = services_for(llm=chat)
    call = run_fixture(services, fixtures["berlin-01-complete-booking"])
    calls_made = chat.calls
    assert Pipeline(services).run(call.id) == "booked"
    assert chat.calls == calls_made == 2


def test_a_crash_between_create_and_record_does_not_duplicate_on_retry(services_for, tmp_path, fixtures):
    services = services_for()
    services.destination = CrashAfterCreate(services.db, services.vault, services.settings.hash_key)
    call_id, _ = ingest(services, **call_kwargs(fixtures["berlin-01-complete-booking"]))
    pipeline = Pipeline(services)
    try:
        pipeline.run(call_id)
    except SystemExit:
        pass
    call = pipeline.load(call_id)
    assert call.state == "checked"
    assert call.booking_ref is None
    assert count(services, "jb_bookings") == 1
    pipeline.release(call_id)  # the lease would expire on its own after a real crash
    assert pipeline.run(call_id) == "booked"
    assert count(services, "jb_bookings") == 1
    assert count(services, "jb_customers") == 1
    assert count(services, "jb_notes") == 1


def test_an_existing_customer_is_matched_by_phone_not_created_again(services_for, fixtures):
    services = services_for("hair-salon-manchester")
    add_customer(services, "Margaret O'Brien", "+441614960733")
    call = run_fixture(services, fixtures["manchester-04-repeat-customer"])
    assert call.state == "booked"
    assert count(services, "jb_customers") == 1
    second = fixtures["manchester-01-complete-booking"]
    run_fixture(services, second, external_id="again", caller="+44 161 496 0733")
    # The second call gives its own mobile number in the transcript, so that is a different customer.
    assert count(services, "jb_customers") == 2
    assert count(services, "jb_customers", "phone_hash=?", (number_hash(services.settings.hash_key, "+441614960733"),)) == 1


def test_same_name_with_another_number_goes_to_staff(services_for, fixtures):
    services = services_for("hair-salon-manchester")
    add_customer(services, "Chloe Barnes", "+447700900999")
    call = run_fixture(services, fixtures["manchester-01-complete-booking"])
    assert call.state == "needs_staff"
    assert reasons(call) == ["A customer with the same name but another phone number already exists"]
    assert count(services, "jb_bookings") == 0


def test_a_missing_required_field_sends_the_call_to_staff(services, fixtures):
    call = run_fixture(services, fixtures["berlin-02-missing-address"])
    assert call.state == "needs_staff"
    assert reasons(call) == ["Address missing"]
    assert count(services, "jb_bookings") == 0
    assert count(services, "alerts", "call_id=?", (call.id,)) == 1


def test_an_invented_value_is_caught_and_never_booked(services, fixtures):
    call = run_fixture(services, fixtures["berlin-06-invented-address"])
    assert call.state == "needs_staff"
    assert reasons(call) == ["Address rejected: the quoted words are not in the transcript"]
    fields = call.decrypt_json("extraction_enc")["fields"]
    assert fields["address"]["value"] is None
    assert count(services, "jb_bookings") == 0


def test_an_unconfirmed_booking_is_not_booked(services_for, fixtures):
    services = services_for("hair-salon-manchester")
    call = run_fixture(services, fixtures["manchester-02-not-confirmed"])
    assert call.state == "needs_staff"
    assert "not explicitly confirmed" in reasons(call)[0]
    assert count(services, "jb_bookings") == 0


def test_reschedules_cancellations_and_questions_only_alert_staff(services_for, fixtures):
    for profile, name, call_type in [
        ("appliance-repair-berlin", "berlin-03-reschedule", "reschedule"),
        ("appliance-repair-berlin", "berlin-04-existing-job", "existing_job"),
        ("dental-clinic-valencia", "valencia-03-cancellation", "cancellation"),
    ]:
        services = services_for(profile)
        call = run_fixture(services, fixtures[name])
        assert (call.state, call.call_type) == ("needs_staff", call_type)
        assert "no booking made" in reasons(call)[0]
        assert call.extraction_enc is None  # nothing extracted that is not needed
        assert count(services, "jb_bookings") == 0
        assert count(services, "alerts", "call_id=?", (call.id,)) == 1


def test_the_law_firm_never_books_even_with_complete_details(services_for, fixtures):
    services = services_for("law-firm-hamburg")
    call = run_fixture(services, fixtures["hamburg-01-employment-enquiry"])
    assert call.state == "needs_staff"
    assert reasons(call)[0].startswith("New enquiry to follow up")
    assert call.decrypt_json("extraction_enc")["fields"]["area_of_law"]["value"] == "employment"
    assert count(services, "jb_bookings") == 0
    try:
        staff_book(Pipeline(services), call.id, "anke")
    except ActionRefused as error:
        assert "does not take bookings" in str(error)
    else:
        raise AssertionError("the law firm must not book")


def test_spam_rules_stop_a_call_before_any_model_is_asked(services_for, fixtures):
    chat = CountingChat(fixtures)
    services = services_for(llm=chat)
    short = run_fixture(services, fixtures["berlin-05-short-hang-up"])
    blocked = run_fixture(services, fixtures["berlin-01-complete-booking"], external_id="blocked",
                          caller="+49 30 9999 0999")
    assert (short.state, reasons(short)) == ("ignored", ["Shorter than 8 seconds"])
    assert (blocked.state, reasons(blocked)) == ("ignored", ["Blocked number"])
    assert chat.calls == 0
    assert blocked.transcript_enc is None


def test_a_call_the_model_calls_spam_keeps_only_metadata(services_for, fixtures):
    services = services_for("hair-salon-manchester")
    fixture = fixtures["manchester-03-sales-call"]
    call = run_fixture(services, fixture, audio=b"RIFF fake audio")
    assert call.state == "ignored"
    assert call.audio_file is None and call.audio_deleted_at
    assert call.transcript_enc is None and call.summary_enc is None and call.classification_enc is None
    assert not list(services.settings.audio_dir.glob("*.enc"))


def test_one_bad_model_answer_gets_one_retry(services_for, fixtures):
    services = services_for("dental-clinic-valencia")
    call = run_fixture(services, fixtures["valencia-04-booking-for-father"])
    assert call.state == "booked"


def test_an_invented_optional_detail_is_dropped_and_noted_without_blocking_the_booking(services_for, fixtures):
    services = services_for("dental-clinic-valencia")
    call = run_fixture(services, fixtures["valencia-04-booking-for-father"])
    assert call.state == "booked"
    assert json.loads(call.check_notes) == [
        "Notes not verified, left blank (the value contains words that are not in the quote)"]
    with connect(services.db) as conn:
        details = services.vault.decrypt_json(conn.execute("SELECT details FROM jb_bookings").fetchone()["details"])
        note = services.vault.decrypt_text(conn.execute("SELECT body FROM jb_notes").fetchone()["body"])
    assert "notes" not in details
    assert "Check: Notes not verified, left blank" in note
    assert "tensión" not in note


def test_two_bad_model_answers_go_to_staff(services_for, fixtures):
    fixture = json.loads(json.dumps(fixtures["berlin-01-complete-booking"]))
    fixture["responses"]["classification"] = ["not json", {"call_type": "pizza", "summary": "", "confirmation": None}]
    services = services_for(llm=FakeChat({fixture["id"]: fixture}))
    call = run_fixture(services, fixture)
    assert (call.state, reasons(call)) == ("needs_staff", ["The model's classification could not be used"])


class Unreachable:
    label = "down"
    host = None

    def complete(self, messages, schema_name, schema):
        raise ModelUnavailable("connection refused")


def test_an_unreachable_model_is_retried_then_the_call_fails_and_staff_are_told(services_for, fixtures):
    services = services_for(llm=Unreachable())
    fixture = fixtures["berlin-01-complete-booking"]
    call_id, _ = ingest(services, **call_kwargs(fixture))
    pipeline = Pipeline(services)
    assert pipeline.run(call_id) == "transcribed"
    # The background worker waits before trying again.
    assert pipeline.pending() == []
    assert pipeline.pending(now=datetime.now(UTC) + timedelta(minutes=3)) == [call_id]
    assert pipeline.run(call_id) == "transcribed"
    assert pipeline.run(call_id) == "failed"
    call = pipeline.load(call_id)
    assert call.meta["resume_state"] == "transcribed"
    assert count(services, "alerts", "call_id=?", (call_id,)) == 1


def test_staff_can_fix_a_field_and_book_and_the_change_is_audited(services, fixtures):
    call = run_fixture(services, fixtures["berlin-02-missing-address"])
    pipeline = Pipeline(services)
    fields = update_fields(pipeline, call.id, {"address": "Sonnenallee 120, 12045 Berlin"}, "jonas")
    assert fields["address"] == {"name": "address", "status": "accepted", "value": "Sonnenallee 120, 12045 Berlin",
                                 "quote": None, "source": "staff", "reason": None}
    assert staff_book(pipeline, call.id, "jonas") == "booked"
    call = pipeline.load(call.id)
    assert (call.booked_by, call.resolution) == ("jonas", "booked")
    assert count(services, "jb_bookings") == 1
    with connect(services.db) as conn:
        actions = [r["action"] for r in conn.execute("SELECT action FROM audit WHERE call_id=? ORDER BY id",
                                                     (call.id,))]
        detail = conn.execute("SELECT detail FROM audit WHERE action='field.changed'").fetchone()["detail"]
    assert actions == ["field.changed", "booking.created_by_staff"]
    assert "Sonnenallee" not in detail
    history = call.decrypt_json("extraction_enc")["history"]
    assert history[0]["by"] == "jonas" and history[0]["previous_status"] == "missing"


def test_staff_values_are_still_format_checked(services, fixtures):
    call = run_fixture(services, fixtures["berlin-02-missing-address"])
    pipeline = Pipeline(services)
    for change in ({"phone": "not a number"}, {"appliance": "toaster"}, {"appointment": "next week"}):
        try:
            update_fields(pipeline, call.id, change, "jonas")
        except ActionRefused:
            continue
        raise AssertionError(f"{change} should have been refused")
