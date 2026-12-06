"""The recording opt-out has to work: consent by key press, an unrecorded call that still connects, a note for staff."""
import json

import pytest
from conftest import count
from pydantic import ValidationError
from test_telephony import RECORDING, VOICE, post_twilio, twilio_app

from ringbook.pipeline import Pipeline
from ringbook.profiles import Profile, all_profiles, load_profile
from ringbook.store import connect
from ringbook.telephony import twilio

CONSENT = "/telephony/twilio/consent"
DIAL_DONE = {**VOICE, "DialCallStatus": "completed", "DialCallDuration": "95"}


def only_call(services):
    with connect(services.db) as conn:
        rows = conn.execute("SELECT * FROM calls").fetchall()
    assert len(rows) == 1
    return rows[0]


def test_every_shipped_profile_asks_for_consent_first_with_texts_in_all_three_languages():
    for profile in all_profiles().values():
        assert profile.recording.mode == "consent_first", profile.id
        for texts in (profile.recording.consent_prompt, profile.recording.declined_notice, profile.voicemail.prompt):
            assert {"de", "en", "es"} <= set(texts), profile.id


def test_the_prompt_is_read_in_the_profiles_language_and_nothing_is_recorded_yet(tmp_path, fixtures):
    client, _, _, _ = twilio_app(tmp_path, fixtures)
    answer = post_twilio(client, "/telephony/twilio/voice", VOICE).text
    assert '<Say language="de-DE">Willkommen bei Kühn Hausgeräteservice' in answer
    assert "<Gather" in answer and 'action="http://127.0.0.1/telephony/twilio/consent"' in answer
    assert "<Dial" not in answer and "record=" not in answer


def test_pressing_one_records_with_one_channel_per_side(tmp_path, fixtures, monkeypatch):
    monkeypatch.setattr("ringbook.app.now_iso", lambda: "2026-11-23T08:14:00+00:00")  # the sample call's day
    client, services, _, speech = twilio_app(tmp_path, fixtures)
    post_twilio(client, "/telephony/twilio/voice", VOICE)
    agreed = post_twilio(client, CONSENT, {**VOICE, "Digits": "1"}).text
    assert 'record="record-from-answer-dual"' in agreed and "nicht aufgezeichnet" not in agreed
    assert post_twilio(client, "/telephony/twilio/dial-status", DIAL_DONE).status_code == 200
    assert count(services, "calls") == 0  # nothing for staff: the call is recorded and will be processed
    post_twilio(client, "/telephony/twilio/recording", RECORDING)
    call = Pipeline(services).load(only_call(services)["id"])
    assert call.state == "booked" and call.meta["recording_basis"] == "caller agreed by key press"
    assert speech.audio_seen[0][1] is True  # dual channel


@pytest.mark.parametrize(("digits", "wording"), [("2", "objected to recording (pressed 2)"),
                                                 ("", "did not agree to recording (no key pressed)"),
                                                 ("5", "objected to recording (pressed 5)")])
def test_a_caller_who_does_not_agree_is_connected_without_recording_and_staff_are_told(tmp_path, fixtures, digits,
                                                                                         wording):
    client, services, api, _ = twilio_app(tmp_path, fixtures)
    post_twilio(client, "/telephony/twilio/voice", VOICE)
    declined = post_twilio(client, CONSENT, {**VOICE, "Digits": digits} if digits else VOICE).text
    assert '<Say language="de-DE">Automatische Ansage: Dieses Gespräch wird nicht aufgezeichnet' in declined
    assert "<Dial" in declined and "<Number>+49 30 9999 0101</Number>" in declined  # the call still connects
    assert "record=" not in declined and "recordingStatusCallback" not in declined

    assert post_twilio(client, "/telephony/twilio/dial-status", DIAL_DONE).status_code == 200
    row = only_call(services)
    assert row["state"] == "needs_staff" and row["audio_file"] is None and row["transcript_enc"] is None
    reason = json.loads(row["reasons"])[0]
    assert wording in reason and "no recording was made" in reason
    meta = json.loads(row["meta"])
    assert meta["recording_basis"].startswith("none: caller declined") and meta["recording_declined"]
    assert row["duration_seconds"] == 95
    with connect(services.db) as conn:
        assert conn.execute("SELECT resolved_at FROM alerts WHERE call_id=?", (row["id"],)).fetchone()[0] is None
    assert not list(services.settings.audio_dir.glob("*")) if services.settings.audio_dir.exists() else True
    assert api.requests == []  # no recording was fetched or deleted at Twilio

    post_twilio(client, "/telephony/twilio/dial-status", DIAL_DONE)  # a retry adds nothing
    assert count(services, "calls") == 1 and count(services, "alerts") == 1


def test_the_objection_note_can_be_dismissed_like_any_inbox_item(client_for):
    from conftest import login

    client = client_for()
    login(client)
    services = client.app.state.workspace.active
    from ringbook.telephony import missed

    params = {"CallSid": "CA7", "From": "+4915199990311", "To": "+493099990100", "DialCallDuration": "30"}
    pending = {"consent": "declined: pressed 2", "started_at": "2026-11-24T10:00:00+00:00"}
    call_id, _ = missed.declined_recording(services, Pipeline(services), params, pending)
    assert client.get("/api/inbox").json()["items"][0]["id"] == call_id
    assert client.post(f"/api/calls/{call_id}/resolve", json={"resolution": "handled"}).status_code == 200
    assert client.get("/api/inbox").json()["items"] == []


def test_press_to_decline_records_unless_the_caller_presses_two(tmp_path, fixtures):
    client, _, _, _ = twilio_app(tmp_path, fixtures, recording={
        "mode": "consent_first", "consent_style": "press_to_decline",
        "consent_prompt": {"de": "Dieses Gespräch wird aufgezeichnet. Zum Ablehnen drücken Sie die 2."},
        "declined_notice": {"de": "Verstanden, keine Aufzeichnung."}})
    post_twilio(client, "/telephony/twilio/voice", VOICE)
    silent = post_twilio(client, CONSENT, VOICE).text
    assert 'record="record-from-answer-dual"' in silent and "Verstanden" not in silent
    refused = post_twilio(client, CONSENT, {**VOICE, "CallSid": "CA2", "Digits": "2"}).text
    assert "record=" not in refused and "Verstanden, keine Aufzeichnung." in refused
    other = post_twilio(client, CONSENT, {**VOICE, "CallSid": "CA3", "Digits": "7"}).text
    assert 'record="record-from-answer-dual"' in other


def test_consent_decision_follows_the_style():
    profile = load_profile("appliance-repair-berlin")
    assert twilio.consent_decision(profile, "1") == (True, None)
    assert twilio.consent_decision(profile, "") == (False, "no key pressed")
    assert twilio.consent_decision(profile, "9") == (False, "pressed 9")
    other = profile.model_copy(update={"recording": profile.recording.model_copy(
        update={"consent_style": "press_to_decline"})})
    assert twilio.consent_decision(other, "2") == (False, "pressed 2")
    assert twilio.consent_decision(other, "") == (True, None)


def test_texts_are_played_in_the_requested_language_with_a_fallback():
    profile = load_profile("appliance-repair-berlin")
    prompt = profile.recording.consent_prompt
    assert twilio.say(profile, prompt, "es").startswith('<Say language="es-ES">Le damos la bienvenida')
    assert twilio.say(profile, prompt, "en").startswith('<Say language="en-GB">Welcome')
    assert twilio.say(profile, prompt, "fr").startswith('<Say language="de-DE">Willkommen')
    assert twilio.say(profile, {}, "de") == ""


def test_a_profile_that_asks_for_consent_must_say_what_happens_when_it_is_refused():
    data = load_profile("appliance-repair-berlin").model_dump()
    data["recording"]["declined_notice"] = {}
    with pytest.raises(ValidationError, match="declined_notice needs text"):
        Profile.model_validate(data)
    data = load_profile("appliance-repair-berlin").model_dump()
    data["voicemail"]["prompt"] = {}
    with pytest.raises(ValidationError, match=r"voicemail.prompt needs text"):
        Profile.model_validate(data)


def trilingual(profile):
    return profile.model_copy(update={"languages": ["de", "en", "es"]})


@pytest.mark.parametrize(("number", "language"), [
    ("+4915199990311", "de"), ("+436641234567", "de"), ("+41791234567", "de"),
    ("+34600000214", "es"), ("+447700900999", "en"), ("+353851234567", "en"),
    ("+33612345678", "de"),  # France: no hint, so the profile's first language
    (None, "de"), ("anonymous", "de"), ("0151 99990311", "de"),
])
def test_the_first_prompt_is_in_the_language_of_the_callers_country(number, language):
    profile = trilingual(load_profile("appliance-repair-berlin"))
    assert twilio.call_language(profile, number) == language


def test_the_country_language_is_only_used_if_the_profile_offers_it():
    german_only = load_profile("appliance-repair-berlin").model_copy(update={"languages": ["de"]})
    assert twilio.call_language(german_only, "+34600000214") == "de"
    english_first = trilingual(load_profile("hair-salon-manchester")).model_copy(update={"languages": ["en", "es"]})
    assert twilio.call_language(english_first, "+4915199990311") == "en"
    assert twilio.call_language(english_first, "+34600000214") == "es"


@pytest.mark.parametrize(("number", "say"), [
    ("+4915199990311", 'language="de-DE">Willkommen'), ("+34600000214", 'language="es-ES">Le damos la bienvenida'),
    ("+447700900999", 'language="en-GB">Welcome')])
def test_the_prompts_on_a_call_follow_the_callers_country(tmp_path, fixtures, number, say):
    client, services, _, _ = twilio_app(tmp_path, fixtures)
    services.profile = trilingual(services.profile)
    caller = {**VOICE, "From": number}
    assert say in post_twilio(client, "/telephony/twilio/voice", caller).text
    declined = post_twilio(client, CONSENT, caller).text
    assert say.split(">")[0] in declined  # the declined notice is in the same language
    missed = post_twilio(client, "/telephony/twilio/dial-status", {**caller, "DialCallStatus": "no-answer"}).text
    assert say.split(">")[0] in missed  # and so is the voicemail prompt
