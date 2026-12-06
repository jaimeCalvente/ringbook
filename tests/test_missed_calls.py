"""Calls nobody answers are never lost: callback item, voicemail prompt, voicemail through the pipeline."""
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import count, make_settings
from fastapi.testclient import TestClient
from test_telephony import SID, TOKEN, VOICE, FixedSpeech, TwilioApi, post_twilio, twilio_app

from ringbook.app import create_app
from ringbook.pipeline import Pipeline
from ringbook.profiles import MissedCall, Notifications, Voicemail, load_profile
from ringbook.router import FakeChat
from ringbook.services import build_services
from ringbook.store import connect
from ringbook.telephony import missed

DIAL = {**VOICE, "DialCallStatus": "no-answer", "DialCallDuration": "0"}
VOICEMAIL = {
    "AccountSid": SID, "CallSid": "CA1", "RecordingSid": "RE9", "RecordingStatus": "completed",
    "RecordingUrl": f"https://api.twilio.com/2010-04-01/Accounts/{SID}/Recordings/RE9",
    "RecordingDuration": "21", "RecordingChannels": "1",
}
VOICEMAIL_FIXTURE = {
    "id": "berlin-voicemail", "profile": "appliance-repair-berlin",
    "call": {"caller": "+4915199990311", "called": "+493099990100", "started_at": "2026-11-24T10:12:00+01:00",
             "duration_seconds": 21},
    "transcript": {"language": "de", "segments": [
        {"start": 0, "end": 12, "speaker": "unknown",
         "text": "Hallo, hier ist Katrin Hoffmann. Meine Waschmaschine pumpt nicht mehr ab, bitte rufen Sie mich zurück."}]},
    "responses": {"classification": [{"call_type": "enquiry", "confirmation": None,
                                      "summary": "Frau Hoffmann bittet wegen einer defekten Waschmaschine um Rückruf."}],
                  "extraction": []},
}


def only(services, query="SELECT * FROM calls"):
    with connect(services.db) as conn:
        rows = conn.execute(query).fetchall()
    assert len(rows) == 1, rows
    return rows[0]


def dial_status(client, status, **extra):
    return post_twilio(client, "/telephony/twilio/dial-status", {**DIAL, "DialCallStatus": status, **extra})


@pytest.mark.parametrize("status", ["no-answer", "busy", "failed"])
def test_an_unanswered_call_gets_the_voicemail_prompt_and_a_callback_item(tmp_path, fixtures, status):
    client, services, _, _ = twilio_app(tmp_path, fixtures)
    assert post_twilio(client, "/telephony/twilio/voice", VOICE).status_code == 200
    answer = dial_status(client, status)
    assert answer.status_code == 200
    assert '<Say language="de-DE">Dies ist eine automatische Ansage. Leider ist gerade niemand erreichbar' in answer.text
    assert 'recordingStatusCallback="http://127.0.0.1/telephony/twilio/voicemail"' in answer.text
    assert "<Record " in answer.text and 'maxLength="120"' in answer.text

    row = only(services)
    assert (row["state"], row["call_type"], row["source"]) == ("needs_staff", "callback", "twilio")
    assert status in json.loads(row["reasons"])[0] and "callback" in json.loads(row["reasons"])[0]
    assert json.loads(row["meta"])["missed"] == status
    assert row["audio_file"] is None
    alert = only(services, "SELECT * FROM alerts")
    assert alert["resolved_at"] is None
    assert only(services, "SELECT outcome FROM twilio_pending")["outcome"] == status


def test_the_callback_shows_in_the_inbox_through_the_api(client_for):
    client = client_for()
    from conftest import login

    login(client)
    services = client.app.state.workspace.active
    pipeline = Pipeline(services)
    missed.missed_call(services, pipeline, {"CallSid": "CA5", "From": "+4915199990311", "To": "+493099990100"},
                       "busy")
    item = client.get("/api/inbox").json()["items"][0]
    assert item["call_type"] == "callback" and "Missed call" in item["reasons"][0]
    assert item["caller"] != "+4915199990311"  # masked in lists like any caller


def test_an_answered_call_makes_no_inbox_item_and_hangs_up_when_the_leg_ends(tmp_path, fixtures):
    client, services, _, _ = twilio_app(tmp_path, fixtures)
    post_twilio(client, "/telephony/twilio/voice", VOICE)
    answer = dial_status(client, "completed", DialCallDuration="118")
    assert "<Hangup/>" in answer.text and "<Record" not in answer.text
    assert count(services, "calls") == 0 and count(services, "alerts") == 0
    assert only(services, "SELECT outcome FROM twilio_pending")["outcome"] == "answered"


def test_a_caller_who_hangs_up_while_it_rings_still_leaves_a_callback(tmp_path, fixtures):
    client, services, _, _ = twilio_app(tmp_path, fixtures)
    post_twilio(client, "/telephony/twilio/voice", VOICE)
    answer = dial_status(client, "canceled")
    assert "<Record" not in answer.text  # the caller is gone, nothing to play
    row = only(services)
    assert row["call_type"] == "callback" and "hung up" in json.loads(row["reasons"])[0]


def test_twilio_retrying_the_status_callback_creates_one_item(tmp_path, fixtures):
    client, services, _, _ = twilio_app(tmp_path, fixtures)
    post_twilio(client, "/telephony/twilio/voice", VOICE)
    dial_status(client, "no-answer")
    dial_status(client, "no-answer")
    assert count(services, "calls") == 1 and count(services, "alerts") == 1


def test_a_missed_call_without_a_pending_row_is_still_recorded(tmp_path, fixtures):
    client, services, _, _ = twilio_app(tmp_path, fixtures)
    dial_status(client, "no-answer")
    assert only(services)["call_type"] == "callback"


def test_status_callbacks_need_a_valid_twilio_signature(tmp_path, fixtures):
    client, services, _, _ = twilio_app(tmp_path, fixtures)
    response = post_twilio(client, "/telephony/twilio/dial-status", DIAL, token="wrong")
    assert response.status_code == 403
    assert client.post("/telephony/twilio/voicemail", data=VOICEMAIL).status_code == 403
    assert count(services, "calls") == 0


def test_voicemail_can_be_switched_off_and_the_callback_remains(tmp_path, fixtures):
    client, services, _, _ = twilio_app(tmp_path, fixtures)
    services.profile = services.profile.model_copy(update={"voicemail": Voicemail(enabled=False)})
    answer = dial_status(client, "no-answer")
    assert "<Record" not in answer.text and "<Hangup/>" in answer.text
    assert only(services)["call_type"] == "callback"


def voicemail_app(tmp_path, **overrides):
    api = TwilioApi()
    settings = make_settings(tmp_path, twilio_account_sid=SID, twilio_auth_token=TOKEN, **overrides)
    fixtures = {VOICEMAIL_FIXTURE["id"]: VOICEMAIL_FIXTURE}
    services = build_services(settings, stt=FixedSpeech(VOICEMAIL_FIXTURE), llm=FakeChat(fixtures),
                              transport=httpx.MockTransport(api))
    return TestClient(create_app(services=services, start_worker=False), base_url="http://127.0.0.1"), services, api


def test_a_voicemail_goes_through_the_normal_pipeline_and_stays_a_callback(tmp_path):
    client, services, api = voicemail_app(tmp_path)
    post_twilio(client, "/telephony/twilio/voice", VOICE)
    dial_status(client, "no-answer")
    assert post_twilio(client, "/telephony/twilio/voicemail", VOICEMAIL).status_code == 204
    # Twilio retries; the repeat changes nothing.
    assert post_twilio(client, "/telephony/twilio/voicemail", VOICEMAIL).status_code == 204

    row = only(services)  # still one row for the call, not a second item
    call = Pipeline(services).load(row["id"])
    assert call.state == "needs_staff" and call.call_type == "callback"
    assert call.meta["voicemail"] and call.meta["recording_sid"] == "RE9"
    assert call.meta["remote_deleted_at"]
    assert "Voicemail left after a missed call" in json.loads(call.reasons)[0] or \
        "Missed call" in json.loads(call.reasons)[0]
    assert services.vault.decrypt_text(call.summary_enc).startswith("Frau Hoffmann")
    assert call.transcript_enc and call.audio_file
    assert [m for m, _ in api.requests] == ["GET", "DELETE"]
    assert only(services, "SELECT * FROM alerts")["resolved_at"] is None


def test_a_voicemail_without_an_earlier_status_callback_creates_the_item(tmp_path):
    client, services, _ = voicemail_app(tmp_path)
    post_twilio(client, "/telephony/twilio/voicemail", VOICEMAIL)
    call = Pipeline(services).load(only(services)["id"])
    assert call.call_type == "callback" and call.state == "needs_staff" and call.transcript_enc


def test_a_very_short_voicemail_is_not_discarded_as_spam(tmp_path):
    client, services, _ = voicemail_app(tmp_path)
    post_twilio(client, "/telephony/twilio/voicemail", {**VOICEMAIL, "RecordingDuration": "1"})
    assert only(services)["state"] == "needs_staff"


def test_a_voicemail_from_a_blocked_number_is_ignored(tmp_path):
    client, services, _ = voicemail_app(tmp_path)
    blocked = services.profile.spam.model_copy(update={"blocked_numbers": ["+49 151 9999 0311"]})
    services.profile = services.profile.model_copy(update={"spam": blocked})
    post_twilio(client, "/telephony/twilio/voicemail", {**VOICEMAIL, "From": "+4915199990311"})
    assert only(services, "SELECT * FROM calls WHERE state='ignored'")["call_type"] == "callback"
    assert only(services, "SELECT * FROM alerts")["resolved_at"] is not None  # nothing left for staff to do


class Capture:
    """Records requests to the Twilio Messages API (and everything else) with their form bodies."""

    def __init__(self):
        self.messages = []

    def __call__(self, request):
        if request.url.path.endswith("/Messages.json"):
            form = dict(pair.split("=", 1) for pair in request.content.decode().split("&"))
            self.messages.append({k: httpx.QueryParams(f"{k}={v}")[k] for k, v in form.items()})
            return httpx.Response(201, json={"sid": "SM1"})
        return httpx.Response(204)


def sms_app(tmp_path, fixtures, *, notifications=None, missed_call=None, **overrides):
    capture = Capture()
    profile = load_profile("appliance-repair-berlin")
    update = {}
    if notifications:
        update["notifications"] = Notifications(**notifications)
    if missed_call:
        update["missed_call"] = MissedCall(**missed_call)
    settings = make_settings(tmp_path, twilio_account_sid=SID, twilio_auth_token=TOKEN, **overrides)
    services = build_services(settings, profile.model_copy(update=update),
                              stt=FixedSpeech(fixtures["berlin-01-complete-booking"]),
                              transport=httpx.MockTransport(capture))
    return TestClient(create_app(services=services, start_worker=False), base_url="http://127.0.0.1"), services, capture


def test_staff_get_an_sms_alert_when_configured_and_it_carries_no_phone_number(tmp_path, fixtures):
    client, services, capture = sms_app(tmp_path, fixtures, notifications={"sms_to": [{"address": "+49 151 9999 0102", "language": "en"}]},
                                        twilio_sms_from="+4930999900")
    assert services.notifier.channels() == ["inbox", "sms"]
    dial_status(client, "no-answer")
    assert len(capture.messages) == 1
    message = capture.messages[0]
    assert message["To"] == "+49 151 9999 0102" and message["From"] == "+4930999900"
    assert "Missed call" in message["Body"] and "/calls/" in message["Body"]
    assert "4915199990311" not in message["Body"]
    dial_status(client, "no-answer")  # a retry does not text staff again
    assert len(capture.messages) == 1


def test_there_is_no_sms_channel_without_a_sender_number(tmp_path, fixtures):
    _, services, _ = sms_app(tmp_path, fixtures, notifications={"sms_to": ["+49 151 9999 0102"]})
    assert services.notifier.channels() == ["inbox"]


BOOKING_LINK = {"sms_booking_link": True, "booking_url": "https://book.example.test/kuehn",
                "sms_text": {"de": "Wir haben Ihren Anruf verpasst. Termin online buchen:"}}


def test_the_booking_link_sms_to_the_caller_is_off_by_default(tmp_path, fixtures):
    client, _, capture = sms_app(tmp_path, fixtures, twilio_sms_from="+4930999900")
    dial_status(client, "no-answer")
    assert capture.messages == []


def test_the_booking_link_sms_goes_to_the_caller_once_when_the_profile_turns_it_on(tmp_path, fixtures):
    client, services, capture = sms_app(tmp_path, fixtures, missed_call=BOOKING_LINK, twilio_sms_from="+4930999900")
    dial_status(client, "no-answer")
    dial_status(client, "no-answer")
    assert [(m["To"], m["Body"]) for m in capture.messages] == [
        ("+4915199990311", "Wir haben Ihren Anruf verpasst. Termin online buchen: https://book.example.test/kuehn")]
    assert only(services, "SELECT * FROM deliveries WHERE channel='caller_sms'")["status"] == "sent"


def test_an_answered_call_never_gets_the_booking_link(tmp_path, fixtures):
    client, _, capture = sms_app(tmp_path, fixtures, missed_call=BOOKING_LINK, twilio_sms_from="+4930999900")
    dial_status(client, "completed")
    assert capture.messages == []


def test_a_booking_link_needs_https_and_text_in_every_language():
    profile = load_profile("appliance-repair-berlin")
    for bad in ({"sms_booking_link": True, "booking_url": "http://x.test", "sms_text": {"de": "x"}},
                {"sms_booking_link": True, "booking_url": "https://x.test", "sms_text": {}}):
        with pytest.raises(ValueError, match="missed_call"):
            type(profile).model_validate({**profile.model_dump(), "missed_call": bad})


def test_calls_that_never_reported_an_outcome_become_callbacks_after_two_hours(tmp_path, fixtures):
    client, services, _, _ = twilio_app(tmp_path, fixtures)
    post_twilio(client, "/telephony/twilio/voice", VOICE)
    pipeline = Pipeline(services)
    assert missed.sweep(services, pipeline) == 0  # too recent: the call may still be going on
    later = datetime.now(UTC) + timedelta(hours=3)
    assert missed.sweep(services, pipeline, now=later) == 1
    assert missed.sweep(services, pipeline, now=later) == 0
    row = only(services)
    assert row["call_type"] == "callback" and "without a status report" in json.loads(row["reasons"])[0]


def test_answered_calls_are_not_swept(tmp_path, fixtures):
    client, services, _, _ = twilio_app(tmp_path, fixtures)
    post_twilio(client, "/telephony/twilio/voice", VOICE)
    dial_status(client, "completed")
    assert missed.sweep(services, Pipeline(services), now=datetime.now(UTC) + timedelta(hours=3)) == 0
    assert count(services, "calls") == 0


def voicemail_answered_as(tmp_path, classification, extraction=()):
    fixture = {**VOICEMAIL_FIXTURE, "responses": {"classification": [classification], "extraction": list(extraction)}}
    settings = make_settings(tmp_path, twilio_account_sid=SID, twilio_auth_token=TOKEN)
    services = build_services(settings, stt=FixedSpeech(fixture), llm=FakeChat({fixture["id"]: fixture}),
                              transport=httpx.MockTransport(TwilioApi()))
    client = TestClient(create_app(services=services, start_worker=False), base_url="http://127.0.0.1")
    post_twilio(client, "/telephony/twilio/voice", VOICE)
    dial_status(client, "no-answer")
    post_twilio(client, "/telephony/twilio/voicemail", VOICEMAIL)
    return services, Pipeline(services).load(only(services)["id"])


def test_a_voicemail_the_model_calls_a_booking_stays_a_callback_when_it_cannot_be_booked(tmp_path):
    # Found by kit-bench (rb-02, qwen3.5:4b): the type became new_booking and a callback filter missed the call.
    services, call = voicemail_answered_as(tmp_path, {
        "call_type": "new_booking", "summary": "Frau Hoffmann bittet um Rückruf.",
        "confirmation": {"caller_quote": "bitte rufen Sie mich zurück", "staff_quote": "bitte rufen Sie mich zurück"}})
    assert call.state == "needs_staff" and call.call_type == "callback"
    assert json.loads(call.reasons)[0].startswith("Missed call")
    assert only(services, "SELECT * FROM alerts")["resolved_at"] is None


def test_a_voicemail_the_model_calls_spam_is_kept_for_staff(tmp_path):
    _, call = voicemail_answered_as(tmp_path, {"call_type": "spam", "summary": "Werbung.", "confirmation": None})
    assert call.state == "needs_staff" and call.call_type == "callback" and call.audio_file
    assert any("spam" in r for r in json.loads(call.reasons))
