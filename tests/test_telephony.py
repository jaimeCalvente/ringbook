import json
import time

import httpx
from conftest import count, make_settings
from fastapi.testclient import TestClient

from ringbook.app import create_app
from ringbook.pipeline import Pipeline
from ringbook.profiles import Recording, load_profile
from ringbook.services import build_services
from ringbook.signing import signature
from ringbook.store import connect
from ringbook.telephony.twilio import expected_signature
from ringbook.telephony.upload import ingest_folder, upload_message

SID = "AC00000000000000000000000000000001"
TOKEN = "twilio-test-token"
SECRET = "upload-test-secret"


class FixedSpeech:
    """Returns one sample call's transcript for any audio, like a real provider would."""

    label = "fixed transcript"
    host = None
    needs_audio = True

    def __init__(self, fixture):
        self.transcript = fixture["transcript"]
        self.audio_seen = []

    def transcribe(self, audio, *, dual_channel, languages, meta):
        self.audio_seen.append((audio, dual_channel))
        return self.transcript


class TwilioApi:
    def __init__(self):
        self.requests = []

    def __call__(self, request):
        self.requests.append((request.method, str(request.url)))
        if request.method == "GET":
            return httpx.Response(200, content=b"RIFF....WAVEfmt dual channel audio")
        return httpx.Response(204)


def twilio_app(tmp_path, fixtures, profile="appliance-repair-berlin", fixture="berlin-01-complete-booking",
               recording=None, **overrides):
    api = TwilioApi()
    settings = make_settings(tmp_path, profile=profile, twilio_account_sid=SID, twilio_auth_token=TOKEN, **overrides)
    speech = FixedSpeech(fixtures[fixture])
    loaded = load_profile(profile)
    if recording:
        loaded = loaded.model_copy(update={"recording": Recording(**recording)})
    services = build_services(settings, loaded, stt=speech, transport=httpx.MockTransport(api))
    client = TestClient(create_app(services=services, start_worker=False), base_url="http://127.0.0.1")
    return client, services, api, speech


def post_twilio(client, path, params, token=TOKEN):
    signed = expected_signature(token, f"http://127.0.0.1{path}", params)
    return client.post(path, data=params, headers={"X-Twilio-Signature": signed})


VOICE = {"AccountSid": SID, "CallSid": "CA1", "From": "+4915199990311", "To": "+493099990100"}
RECORDING = {
    "AccountSid": SID, "CallSid": "CA1", "RecordingSid": "RE1", "RecordingStatus": "completed",
    "RecordingUrl": f"https://api.twilio.com/2010-04-01/Accounts/{SID}/Recordings/RE1",
    "RecordingDuration": "118", "RecordingChannels": "2",
}


def test_twilio_call_is_announced_recorded_fetched_deleted_and_booked_once(tmp_path, fixtures, monkeypatch):
    # The sample call took place on Monday 23 November at 09:14 Berlin time.
    monkeypatch.setattr("ringbook.app.now_iso", lambda: "2026-11-23T08:14:00+00:00")
    announce = {"mode": "announce", "announcement": {"de": "Willkommen bei Kühn. Dieses Gespräch wird aufgezeichnet."}}
    client, services, api, speech = twilio_app(tmp_path, fixtures, recording=announce)
    answer = post_twilio(client, "/telephony/twilio/voice", VOICE)
    assert answer.status_code == 200
    assert '<Say language="de-DE">Willkommen bei Kühn' in answer.text
    assert 'record="record-from-answer-dual"' in answer.text
    assert "<Number>+49 30 9999 0101</Number>" in answer.text
    assert 'action="http://127.0.0.1/telephony/twilio/dial-status"' in answer.text

    assert post_twilio(client, "/telephony/twilio/recording", RECORDING).status_code == 204
    # Twilio retries callbacks; the second delivery must not do anything again.
    assert post_twilio(client, "/telephony/twilio/recording", RECORDING).status_code == 204

    assert count(services, "calls") == 1
    assert count(services, "jb_bookings") == 1
    assert [m for m, _ in api.requests] == ["GET", "DELETE"]
    assert api.requests[0][1].endswith("/Recordings/RE1.wav?RequestedChannels=2")
    assert speech.audio_seen == [(b"RIFF....WAVEfmt dual channel audio", True)]
    call = Pipeline(services).load(only_call(services))
    assert call.state == "booked"
    assert call.caller == "+4915199990311"
    assert call.meta["remote_deleted_at"]
    assert call.meta["recording_basis"] == "announced at the start of the call"


def only_call(services):
    with connect(services.db) as conn:
        return conn.execute("SELECT id FROM calls").fetchone()["id"]


def test_twilio_requests_with_a_bad_signature_are_refused(tmp_path, fixtures):
    client, services, api, _ = twilio_app(tmp_path, fixtures)
    assert post_twilio(client, "/telephony/twilio/recording", RECORDING, token="wrong").status_code == 403
    tampered = {**RECORDING, "RecordingUrl": "https://attacker.example/rec"}
    signed = expected_signature(TOKEN, "http://127.0.0.1/telephony/twilio/recording", RECORDING)
    response = client.post("/telephony/twilio/recording", data=tampered, headers={"X-Twilio-Signature": signed})
    assert response.status_code == 403
    assert client.post("/telephony/twilio/voice", data=VOICE).status_code == 403
    assert count(services, "calls") == 0
    assert api.requests == []


def test_consent_first_only_records_after_the_caller_presses_one(tmp_path, fixtures):
    client, _, _, _ = twilio_app(tmp_path, fixtures, "law-firm-hamburg", "hamburg-01-employment-enquiry")
    answer = post_twilio(client, "/telephony/twilio/voice", VOICE)
    assert "<Gather" in answer.text and "drücken Sie bitte jetzt die 1" in answer.text
    assert "record=" not in answer.text
    agreed = post_twilio(client, "/telephony/twilio/consent", {**VOICE, "Digits": "1"})
    assert 'record="record-from-answer-dual"' in agreed.text
    silent = post_twilio(client, "/telephony/twilio/consent", VOICE)
    assert "<Dial" in silent.text and "record=" not in silent.text


def signed_upload(form, audio, *, secret=SECRET, at=None):
    timestamp = str(int(at or time.time()))
    message = upload_message(form["call_id"], form.get("caller", ""), form.get("called", ""), form["started_at"],
                             form["duration_seconds"], audio)
    return {"X-Ringbook-Timestamp": timestamp, "X-Ringbook-Signature": "v1=" + signature(secret, timestamp, message)}


def upload_client(tmp_path, fixtures):
    settings = make_settings(tmp_path, upload_secret=SECRET)
    services = build_services(settings, stt=FixedSpeech(fixtures["berlin-01-complete-booking"]))
    client = TestClient(create_app(services=services, start_worker=False), base_url="http://127.0.0.1")
    return client, services


FORM = {"call_id": "1732349640.17", "caller": "+4915199990311", "called": "+493099990100",
        "started_at": "2026-11-23T09:14:00+01:00", "duration_seconds": "118"}
AUDIO = b"RIFF....WAVEfmt mono pbx recording"


def test_a_signed_upload_is_processed_once(tmp_path, fixtures):
    client, services = upload_client(tmp_path, fixtures)
    headers = signed_upload(FORM, AUDIO)
    first = client.post("/telephony/upload", data=FORM, files={"audio": ("call.wav", AUDIO)}, headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["duplicate"] is False
    replay = client.post("/telephony/upload", data=FORM, files={"audio": ("call.wav", AUDIO)}, headers=headers)
    assert replay.json() == {"call_id": first.json()["call_id"], "duplicate": True}
    assert count(services, "calls") == 1
    assert count(services, "jb_bookings") == 1


def test_uploads_with_a_wrong_signature_or_an_old_timestamp_are_refused(tmp_path, fixtures):
    client, services = upload_client(tmp_path, fixtures)
    files = {"audio": ("call.wav", AUDIO)}
    wrong = signed_upload(FORM, AUDIO, secret="not-the-secret")
    assert client.post("/telephony/upload", data=FORM, files=files, headers=wrong).status_code == 401
    old = signed_upload(FORM, AUDIO, at=time.time() - 3600)
    response = client.post("/telephony/upload", data=FORM, files=files, headers=old)
    assert response.status_code == 401 and "too old" in response.text
    swapped = signed_upload(FORM, AUDIO)
    response = client.post("/telephony/upload", data=FORM, files={"audio": ("call.wav", b"other audio")},
                           headers=swapped)
    assert response.status_code == 401
    assert count(services, "calls") == 0


def test_the_watched_folder_picks_up_complete_recordings_and_removes_them(tmp_path, fixtures, services_for):
    services = services_for(stt=FixedSpeech(fixtures["berlin-01-complete-booking"]))
    folder = tmp_path / "incoming"
    folder.mkdir()
    (folder / "call-17.wav").write_bytes(AUDIO)
    (folder / "call-17.json").write_text(json.dumps({
        "call_id": "17", "caller": "+4915199990311", "called": "+493099990100", "audio": "call-17.wav",
        "started_at": "2026-11-23T09:14:00+01:00", "duration_seconds": 118}), encoding="utf-8")
    (folder / "broken.json").write_text("{", encoding="utf-8")
    (folder / "waiting.json").write_text(json.dumps({"call_id": "18", "audio": "not-yet.wav",
                                                     "started_at": "2026-11-23T09:20:00+01:00",
                                                     "duration_seconds": 30}), encoding="utf-8")
    created = ingest_folder(services, folder)
    assert len(created) == 1
    assert sorted(p.name for p in folder.iterdir()) == ["rejected", "waiting.json"]
    assert Pipeline(services).run(created[0]) == "booked"
    assert ingest_folder(services, folder) == []
