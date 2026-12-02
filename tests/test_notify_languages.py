"""Alerts reach each recipient in their own language: email, SMS and chat, for every kind of alert."""
import json
import socketserver
import threading
from email import message_from_string, policy

import httpx
import pytest
from conftest import run_fixture
from test_notify import Mailbox
from test_telephony import FixedSpeech

from ringbook.notify import Notifier
from ringbook.pipeline import Pipeline
from ringbook.profiles import Notifications
from ringbook.telephony import missed

PEOPLE = [("anke@x.test", "de"), ("sarah@x.test", "en"), ("lucia@x.test", "es")]
PHONES = [("+49 151 9999 0102", "de"), ("+44 7700 900111", "en"), ("+34 600 000 111", "es")]


class Outbox:
    """A mail server, a Twilio Messages endpoint and a chat webhook in one."""

    def __init__(self):
        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Mailbox)
        self.server.messages = []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.texts, self.chats = [], []

    def transport(self):
        def handler(request):
            if request.url.path.endswith("/Messages.json"):
                form = httpx.QueryParams(request.content.decode())
                self.texts.append({"To": form["To"], "Body": form["Body"]})
                return httpx.Response(201, json={"sid": "SM1"})
            self.chats.append(json.loads(request.content))
            return httpx.Response(200)

        return httpx.MockTransport(handler)

    def emails(self):
        parsed = [message_from_string(m, policy=policy.default) for m in self.server.messages]
        return {m["To"]: (str(m["Subject"]), m.get_content()) for m in parsed}

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def outbox():
    box = Outbox()
    yield box
    box.close()


def trilingual(services, outbox, **notify):
    services.settings.smtp_host = "127.0.0.1"
    services.settings.smtp_port = outbox.server.server_address[1]
    services.settings.chat_webhook_url = "https://chat.example.test/hook"
    services.settings.twilio_account_sid = "AC1"
    services.settings.twilio_auth_token = "token"
    services.settings.twilio_sms_from = "+4930999900"
    notifications = Notifications(
        email_to=[{"address": a, "language": lang} for a, lang in PEOPLE],
        sms_to=[{"address": n, "language": lang} for n, lang in PHONES], chat_webhook=True, **notify)
    services.profile = services.profile.model_copy(update={"notifications": notifications})
    services.notifier = Notifier(services.settings, services.profile, transport=outbox.transport())
    return services


@pytest.mark.parametrize(("kind", "reason", "english", "german", "spanish"), [
    ("attention", "Address missing", "a call needs attention", "ein Anruf braucht Aufmerksamkeit",
     "una llamada necesita atención"),
    ("callback", "Missed call: nobody answered (busy); callback needed", "callback needed", "Rückruf nötig",
     "hay que devolver una llamada"),
    ("objection", "Caller objected to recording (pressed 2); no recording was made, so take notes by hand if needed",
     "a caller declined recording", "ein Anrufer hat die Aufzeichnung abgelehnt", "alguien rechazó la grabación"),
    ("voicemail", "Voicemail left after a missed call: callback needed", "voicemail left",
     "Mailbox-Nachricht hinterlassen", "mensaje de voz recibido"),
    ("failed", "Processing failed at the transcribed step", "a call could not be processed",
     "ein Anruf konnte nicht verarbeitet werden", "no se pudo procesar una llamada"),
])
def test_each_kind_of_alert_arrives_in_the_recipients_own_language(services_for, fixtures, outbox, kind, reason,
                                                                   english, german, spanish):
    services = trilingual(services_for(), outbox)
    call = run_fixture(services, fixtures["berlin-02-missing-address"])
    outbox.server.messages.clear()
    outbox.texts.clear()
    outbox.chats.clear()
    from ringbook.store import connect

    with connect(services.db, write=True) as conn:
        conn.execute("DELETE FROM deliveries WHERE call_id=?", (call.id,))
    services.notifier.alert(call.id, reason, kind)

    emails = outbox.emails()
    assert set(emails) == {a for a, _ in PEOPLE}
    for (address, lang), headline in zip(PEOPLE, (german, english, spanish), strict=True):
        subject, body = emails[address]
        assert headline in subject and headline in body, (lang, subject)
        assert f"http://127.0.0.1/calls/{call.id}" in body
    texts = {t["To"]: t["Body"] for t in outbox.texts}
    assert german in texts["+49 151 9999 0102"] and english in texts["+44 7700 900111"]
    assert spanish in texts["+34 600 000 111"]
    assert german in outbox.chats[0]["text"]  # the chat channel uses the business's language


def test_the_reason_is_translated_with_the_businesss_own_field_names(services_for, fixtures, outbox):
    services = trilingual(services_for(), outbox)
    call = run_fixture(services, fixtures["berlin-02-missing-address"])  # Address missing
    emails = outbox.emails()
    assert "Adresse fehlt" in emails["anke@x.test"][1]
    assert "Address missing" in emails["sarah@x.test"][1]
    assert "Falta Dirección" in emails["lucia@x.test"][1]
    assert "Kastanienallee" not in emails["anke@x.test"][1]
    assert call.state == "needs_staff"


def test_a_missed_call_alerts_in_each_language_through_the_real_flow(services_for, outbox):
    services = trilingual(services_for(), outbox)
    params = {"CallSid": "CA42", "From": "+4915199990311", "To": "+493099990100"}
    missed.missed_call(services, Pipeline(services), params, "no-answer")
    emails = outbox.emails()
    assert "Verpasster Anruf: niemand hat abgenommen (nicht abgenommen)" in emails["anke@x.test"][1]
    assert "Missed call: nobody answered (no-answer); callback needed" in emails["sarah@x.test"][1]
    assert "Llamada perdida: nadie contestó (sin respuesta)" in emails["lucia@x.test"][1]
    assert "Rückruf nötig" in emails["anke@x.test"][0] and "devolver" in emails["lucia@x.test"][0]
    for _, body in emails.values():
        assert "4915199990311" not in body


def test_a_caller_who_declined_recording_alerts_as_an_objection(services_for, outbox):
    services = trilingual(services_for(), outbox)
    params = {"CallSid": "CA43", "From": "+4915199990311", "To": "+493099990100", "DialCallDuration": "30"}
    pending = {"consent": "declined: pressed 2", "started_at": "2026-11-24T10:00:00+00:00"}
    missed.declined_recording(services, Pipeline(services), params, pending)
    emails = outbox.emails()
    assert "ein Anrufer hat die Aufzeichnung abgelehnt" in emails["anke@x.test"][0]
    assert "widersprach der Aufzeichnung (Taste 2)" in emails["anke@x.test"][1]
    assert "se opuso a la grabación (pulsó 2)" in emails["lucia@x.test"][1]


def test_a_voicemail_alerts_as_a_voicemail(services_for, outbox, fixtures):
    fixture = {"id": "vm", "profile": "appliance-repair-berlin", "call": fixtures["berlin-01-complete-booking"]["call"],
               "transcript": {"language": "de", "segments": [
                   {"start": 0, "end": 5, "speaker": "unknown", "text": "Hallo, bitte um Rückruf, Katrin Hoffmann."}]},
               "responses": {"classification": [{"call_type": "enquiry", "confirmation": None,
                                                 "summary": "Rückrufbitte."}], "extraction": []}}
    from ringbook.router import FakeChat

    services = trilingual(services_for(stt=FixedSpeech(fixture), llm=FakeChat({"vm": fixture})), outbox)
    pipeline = Pipeline(services)
    params = {"CallSid": "CA44", "From": "+4915199990311", "To": "+493099990100", "RecordingSid": "RE1",
              "RecordingUrl": "https://api.twilio.com/x", "RecordingDuration": "9"}
    call_id = missed.attach_voicemail(services, pipeline, params)
    outbox.server.messages.clear()
    from ringbook.store import connect

    with connect(services.db, write=True) as conn:
        conn.execute("DELETE FROM deliveries WHERE call_id=?", (call_id,))
    services.notifier.alert(call_id, "Voicemail left after a missed call: callback needed")
    emails = outbox.emails()
    assert "voicemail left" in emails["sarah@x.test"][0]
    assert "Mailbox-Nachricht nach verpasstem Anruf: Rückruf nötig" in emails["anke@x.test"][1]


def test_every_booking_made_on_its_own_can_alert_in_each_language(services_for, fixtures, outbox):
    services = trilingual(services_for(), outbox, booking_alerts=True)
    call = run_fixture(services, fixtures["berlin-01-complete-booking"])
    assert call.state == "booked"
    emails = outbox.emails()
    assert "neue Buchung" in emails["anke@x.test"][0]
    assert "Gebucht für Mi 25. Nov, 08:00" in emails["anke@x.test"][1]
    assert "Booked for Wed 25 Nov, 08:00" in emails["sarah@x.test"][1]
    assert "Reservado para mié 25 nov, 08:00" in emails["lucia@x.test"][1]
    assert any("neue Buchung" in t["Body"] or "Gebucht" in t["Body"] for t in outbox.texts)
    for _, body in emails.values():
        assert "Hoffmann" not in body and "Kastanienallee" not in body


def test_booking_alerts_are_off_unless_the_profile_asks(services_for, fixtures, outbox):
    services = trilingual(services_for(), outbox)
    run_fixture(services, fixtures["berlin-01-complete-booking"])
    assert outbox.emails() == {} and outbox.texts == []
