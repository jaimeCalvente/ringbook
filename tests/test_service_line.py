"""The industrial service line: identifiers, the escalation rule, on-call alerts and the backup alert, "I'm on it",
service tickets, after-hours routing and the urgent key. A small business without a service line works as before."""
import json
import threading
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import yaml
from conftest import count, login, reasons, run_fixture
from test_notify_languages import Outbox
from test_telephony import RECORDING, VOICE, post_twilio, twilio_app

from ringbook import escalation, signing
from ringbook.evidence import Rejected, check_identifier
from ringbook.profiles import PROFILE_DIR, Profile, load_profile
from ringbook.router import FakeChat
from ringbook.speech import FakeSpeech
from ringbook.store import connect
from ringbook.telephony import twilio

PROFILE = "packaging-machines-bielefeld"
LINE = load_profile(PROFILE)
BERLIN = load_profile("appliance-repair-berlin")
ON_CALL, BACKUP = "+49 160 9999 0401", "+49 160 9999 0409"  # as the profile writes them
CALLER = "+4915199990777"
TICKETS = "https://tickets.example.test/hook"
SECRET = "ticket-secret"
FIELDS = ["name", "phone", "company", "site", "customer_number", "machine_serial", "machine_type", "fault_code",
          "symptom", "production_status", "safety", "visit_type", "appointment"]

INTRO = "Guten Tag, hier ist Petra Lindner von Feinkost Brüggemann, Kundennummer 40117."
STOPPED = "Unsere Linie steht, die Tiefziehmaschine zeigt Fehler E 312, Seriennummer HV 23 0458."
RUNNING = "Unsere Tiefziehmaschine zeigt Fehler E 312, Seriennummer HV 23 0458. Die Linie läuft noch."
OFFER = "Ein Techniker könnte am Dienstag um acht Uhr vor Ort sein."
AGREE = "Dienstag um acht Uhr, ja, das passt."
BOOK = "Dann trage ich den Technikereinsatz vor Ort am Dienstag um acht Uhr ein."


def segments(lines, speaker_of=None):
    return [{"start": 4.0 * i, "end": 4.0 * i + 3, "speaker": speaker_of or speaker, "text": text}
            for i, (speaker, text) in enumerate(lines)]


def service_fixture(lines, call_type, fields=None, *, confirmed=False, started="2026-11-23T09:20:00+01:00",
                    speaker=None):
    """A sample call for the machine builder: lines are (speaker, text); fields maps a name to (value, quote)."""
    proposals = {name: {"value": None, "quote": None} for name in FIELDS}
    proposals.update({name: {"value": value, "quote": quote} for name, (value, quote) in (fields or {}).items()})
    confirmation = {"caller_quote": AGREE, "staff_quote": BOOK} if confirmed else None
    return {"id": "svc", "profile": PROFILE, "title": "service call",
            "call": {"caller": CALLER, "called": "+49 521 9999 0100", "started_at": started, "duration_seconds": 60},
            "setup": {"customers": []},
            "transcript": {"language": "de", "segments": segments(lines, speaker)},
            "responses": {"classification": [{"call_type": call_type, "summary": "Störung gemeldet.",
                                              "confirmation": confirmation}],
                          "extraction": [proposals] if fields is not None else []},
            "expected": {"call_type": call_type, "outcome": "escalated", "fields": {}}}


def stopped_line(call_type="machine_fault", **kw):
    lines = [("staff", "Hollweg Service, Schulte."), ("caller", INTRO), ("caller", STOPPED), ("staff", OFFER),
             ("caller", AGREE), ("staff", BOOK)]
    fields = {"name": ("Petra Lindner", INTRO), "company": ("Feinkost Brüggemann", INTRO),
              "customer_number": ("40117", INTRO), "machine_serial": ("HV230458", STOPPED),
              "machine_type": ("thermoformer", STOPPED), "fault_code": ("E312", STOPPED),
              "production_status": ("stopped", "Unsere Linie steht"), "visit_type": ("onsite", OFFER),
              "appointment": ("2026-11-24 08:00", "Dienstag um acht Uhr")}
    return service_fixture(lines, call_type, fields, confirmed=True, **kw)


class Wire:
    """Twilio's Messages API and the customer's ticket receiver, recorded."""

    def __init__(self, ticket_status=200):
        self.texts, self.tickets, self.ticket_status = [], [], ticket_status

    def __call__(self, request):
        if request.url.path.endswith("/Messages.json"):
            form = httpx.QueryParams(request.content.decode())
            self.texts.append({"To": form["To"], "Body": form["Body"]})
            return httpx.Response(201, json={"sid": "SM1"})
        if str(request.url) == TICKETS:
            self.tickets.append({"headers": dict(request.headers), "body": request.content})
            return httpx.Response(self.ticket_status)
        return httpx.Response(404)


@pytest.fixture
def outbox():
    box = Outbox()
    yield box
    box.close()


@pytest.fixture
def line_services(services_for, outbox):
    """Services for the machine builder with mail, SMS and the ticket webhook switched on."""
    def build(fixture, wire=None):
        wire = wire or Wire()
        fixtures = {fixture["id"]: fixture}
        settings = {"smtp_host": "127.0.0.1", "smtp_port": outbox.server.server_address[1],
                    "twilio_account_sid": "AC1", "twilio_auth_token": "token", "twilio_sms_from": "+4952199990000",
                    "ticket_webhook_url": TICKETS, "ticket_webhook_secret": SECRET}
        services = services_for(PROFILE, stt=FakeSpeech(fixtures), llm=FakeChat(fixtures), settings=settings,
                                transport=httpx.MockTransport(wire))
        return services, wire
    return build


def meta_of(call):
    return json.loads(call.row["meta"])


def deliveries(services, call_id):
    with connect(services.db) as conn:
        return {r["channel"]: r["status"] for r in conn.execute(
            "SELECT channel, status FROM deliveries WHERE call_id=?", (call_id,))}


# Identifiers ---------------------------------------------------------------------------------------------------

def spec(name):
    return next(f for f in LINE.fields if f.name == name)


def test_an_identifier_is_read_letter_by_letter_from_the_quote():
    assert check_identifier("HV-24-0117", "Die Seriennummer ist HV 24 0117.", spec("machine_serial")) == "HV240117"
    assert check_identifier("E214", "Er zeigt den Fehler E 214.", spec("fault_code")) == "E214"
    with pytest.raises(Rejected, match="does not contain"):  # one digit off: invented, not heard
        check_identifier("HV240118", "Die Seriennummer ist HV 24 0117.", spec("machine_serial"))
    with pytest.raises(Rejected, match="at least one digit"):  # number words are not read as digits
        check_identifier("zweivierzehn", "Fehler zwei vierzehn", spec("fault_code"))
    with pytest.raises(Rejected, match="expected form"):
        check_identifier("4011", "Kundennummer 4011", spec("customer_number"))
    with pytest.raises(Rejected, match="does not contain"):  # only whole words count: 40117 is not in 401170
        check_identifier("40117", "Kundennummer 401170", spec("customer_number"))


def raw_profile():
    return yaml.safe_load((PROFILE_DIR / f"{PROFILE}.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize(("change", "message"), [
    (lambda p: p["fields"][2].update(pattern="\\d+"), "identifier"),
    (lambda p: p["fields"][4].update(pattern="[unclosed"), "pattern"),
    (lambda p: p["service_line"].update(escalate_types=["machine_fault"]), "cannot both escalate and book"),
    (lambda p: p["service_line"].update(escalate_values={"production_status": ["exploded"]}), "unknown option"),
    (lambda p: p["service_line"].update(triage_types=["breakdown"]), "not a call type"),
    (lambda p: p["service_line"].update(on_call={}), "on_call needs at least one recipient"),
    (lambda p: p["service_line"]["urgent_prompt"].pop("es"), "urgent_prompt needs text for: es"),
])
def test_a_wrong_service_line_profile_is_refused(change, message):
    data = raw_profile()
    change(data)
    with pytest.raises(ValueError, match=message):
        Profile.model_validate(data)


# The escalation rule -------------------------------------------------------------------------------------------

def test_the_rule_listens_to_the_caller_and_reads_types_and_values():
    said = segments([("staff", "Steht die Linie still?"), ("caller", "Ja, die Linie steht seit einer Stunde.")])
    assert escalation.urgent_words(LINE, said) == ["linie steht"]
    assert escalation.urgent_words(LINE, said[:1]) == []  # the staff member's words do not count
    assert escalation.urgent_words(LINE, segments([("unknown", "Es brennt an der Maschine")])) == ["brennt"]
    assert escalation.by_type(LINE, "safety_incident") == ["Escalated: Safety incident call"]
    assert escalation.by_type(LINE, "other") == [escalation.UNCLASSIFIED]
    assert escalation.by_type(LINE, "spare_parts", model_failed=True) == [escalation.MODEL]
    assert escalation.by_type(LINE, "planned_maintenance") == []
    stopped = {"production_status": {"status": "accepted", "value": "stopped"}}
    running = {"production_status": {"status": "accepted", "value": "running"}}
    assert escalation.by_fields(LINE, "machine_fault", stopped) == ["Escalated: Production status is Stopped"]
    assert escalation.by_fields(LINE, "machine_fault", running) == []
    assert escalation.by_fields(LINE, "machine_fault", {}) == [
        "Escalated: Production status not established on a fault call"]
    # An urgent value escalates whatever type the model chose; "not established" only counts on a fault call.
    assert escalation.by_fields(LINE, "planned_maintenance", stopped) == ["Escalated: Production status is Stopped"]
    assert escalation.by_fields(LINE, "planned_maintenance", {}) == []


def test_a_business_without_a_service_line_never_escalates():
    said = segments([("caller", "Es brennt, die Linie steht!")])
    assert escalation.urgent_words(BERLIN, said) == []
    assert escalation.by_type(BERLIN, "other") == []
    assert escalation.by_fields(BERLIN, "new_booking", {}) == []


# Calls through the pipeline ------------------------------------------------------------------------------------

def test_a_stopped_line_is_escalated_not_booked_and_the_on_call_engineer_is_alerted(line_services, outbox):
    services, wire = line_services(stopped_line())
    call = run_fixture(services, stopped_line())
    assert call.state == "needs_staff" and count(services, "jb_bookings") == 0  # escalation wins over booking
    found = escalation.reasons_of(meta_of(call))
    assert found[0] == "Escalated: urgent words heard (linie steht)"
    assert "Escalated: Production status is Stopped" in found
    assert reasons(call)[:len(found)] == found and "Escalated, so not booked automatically" in reasons(call)
    sent = deliveries(services, call.id)
    assert sent["escalation_early:sms:0"] == sent["escalation:sms:0"] == sent["escalation:email:0"] == "sent"
    early, full = [t["Body"] for t in wire.texts if t["To"] == ON_CALL]
    assert "möglicher Notfall" in early and "Produktion" not in early  # the first alert goes out before the model
    assert "Produktion: Steht" in full and "Seriennummer: HV230458" in full and "Fehlercode: E312" in full
    assert f"/calls/{call.id}" in full
    subject, body = outbox.emails()["rufbereitschaft@hollweg-verpackung.test"]
    assert "Rufbereitschaft" in subject and "Maschinentyp: Tiefziehverpackungsmaschine" in body
    for alert in (early, full, body):  # never who called or from where, nor the date agreed
        assert "Lindner" not in alert and "99990777" not in alert and "2026-11-24" not in alert
    assert not [t for t in wire.texts if t["To"] == BACKUP]


def test_a_line_stop_the_model_calls_maintenance_is_still_escalated(line_services):
    fixture = stopped_line("planned_maintenance")
    services, _ = line_services(fixture)
    call = run_fixture(services, fixture)
    assert call.state == "needs_staff" and count(services, "jb_bookings") == 0
    assert "Escalated: Production status is Stopped" in escalation.reasons_of(meta_of(call))


def test_a_fault_needs_its_production_status_and_a_running_line_is_booked(line_services):
    lines = [("staff", "Hollweg Service, Schulte."), ("caller", INTRO), ("caller", RUNNING), ("staff", OFFER),
             ("caller", AGREE), ("staff", BOOK)]
    fields = {"name": ("Petra Lindner", INTRO), "company": ("Feinkost Brüggemann", INTRO),
              "machine_serial": ("HV230458", RUNNING), "visit_type": ("onsite", OFFER),
              "appointment": ("2026-11-24 08:00", "Dienstag um acht Uhr")}
    unknown = service_fixture(lines, "machine_fault", fields, confirmed=True)
    services, _ = line_services(unknown)
    call = run_fixture(services, unknown)
    assert call.state == "needs_staff"
    assert escalation.reasons_of(meta_of(call)) == ["Escalated: Production status not established on a fault call"]
    running = service_fixture(lines, "machine_fault", {**fields, "production_status": ("running", "Die Linie läuft noch")},
                              confirmed=True)
    running["id"] = "svc-running"  # another call, not a repeat of the first
    services, wire = line_services(running)
    call = run_fixture(services, running)
    assert call.state == "booked" and "escalation" not in meta_of(call), reasons(call)
    ticket = json.loads(wire.tickets[-1]["body"])["ticket"]
    assert ticket["outcome"] == "booked" and ticket["fields"]["production_status"] == "running"
    assert not [t for t in wire.texts if t["To"] == ON_CALL]


def test_spam_with_urgent_words_is_kept_for_staff(line_services):
    fixture = service_fixture([("staff", "Hollweg Service."), ("caller", "Hallo, bei uns brennt es an der Anlage!")],
                              "spam")
    services, _ = line_services(fixture)
    call = run_fixture(services, fixture)
    assert call.state == "needs_staff"
    assert "Classified as spam, but kept because the call was escalated" in reasons(call)


def test_a_call_the_model_cannot_place_is_escalated(line_services):
    fixture = service_fixture([("staff", "Hollweg Service."), ("caller", ("Seit dem Update macht die Maschine ein "
                                                                       "komisches Geräusch. Können wir so weiterarbeiten?"))],
                              "other")
    services, _ = line_services(fixture)
    call = run_fixture(services, fixture)
    assert call.state == "needs_staff" and escalation.reasons_of(meta_of(call)) == [escalation.UNCLASSIFIED]


def test_a_voicemail_about_a_fault_is_extracted_and_escalated_but_never_booked(line_services):
    text = (f"{INTRO} {STOPPED} Bitte rufen Sie zurück.")
    fields = {"name": ("Petra Lindner", text), "machine_serial": ("HV230458", text), "fault_code": ("E312", text),
              "production_status": ("stopped", "Unsere Linie steht")}
    fixture = service_fixture([("unknown", text)], "machine_fault", fields, speaker="unknown")
    services, wire = line_services(fixture)
    call = run_fixture(services, fixture, meta={"fixture": "svc", "missed": True, "voicemail": True})
    assert call.state == "needs_staff" and count(services, "jb_bookings") == 0
    accepted = {n: f["value"] for n, f in call.decrypt_json("extraction_enc")["fields"].items()
                if f["status"] == "accepted"}
    assert accepted["machine_serial"] == "HV230458" and accepted["production_status"] == "stopped"
    full = [t["Body"] for t in wire.texts if t["To"] == ON_CALL][-1]
    assert "Seriennummer: HV230458" in full


def test_the_backup_is_alerted_once_when_nobody_takes_the_call(line_services):
    services, wire = line_services(stopped_line())
    call = run_fixture(services, stopped_line())
    at = datetime.fromisoformat(meta_of(call)["escalation"]["at"])
    assert escalation.backups_due(services, at + timedelta(minutes=14)) == []
    assert escalation.send_backups(services, at + timedelta(minutes=16)) == 1
    backup = [t["Body"] for t in wire.texts if t["To"] == BACKUP]
    assert len(backup) == 1 and "noch nicht übernommen" in backup[0]
    assert escalation.send_backups(services, at + timedelta(minutes=30)) == 0  # once only


def test_im_on_it_records_who_took_the_call_stops_the_backup_and_updates_the_ticket(client_for, outbox):
    fixture = stopped_line()
    wire = Wire()
    fixtures = {fixture["id"]: fixture}
    client = client_for(PROFILE, stt=FakeSpeech(fixtures), llm=FakeChat(fixtures), transport=httpx.MockTransport(wire),
                        settings={"demo": True, "ticket_webhook_url": TICKETS, "ticket_webhook_secret": SECRET})
    login(client, "jonas")
    services = client.app.state.workspace.active
    call = run_fixture(services, fixture)
    summary = next(c for c in client.get("/api/calls").json()["calls"] if c["id"] == call.id)
    assert summary["escalation"]
    detail = client.get(f"/api/calls/{call.id}").json()
    assert detail["can_take"] is True
    assert client.post(f"/api/calls/{call.id}/take").json() == {"taken_by": "jonas"}
    again = client.post(f"/api/calls/{call.id}/take")
    assert again.status_code == 409 and "already been taken" in again.json()["detail"]
    detail = client.get(f"/api/calls/{call.id}").json()
    assert detail["can_take"] is False
    assert escalation.send_backups(services, datetime.now(UTC) + timedelta(hours=1)) == 0
    revisions = [json.loads(t["body"])["ticket"] for t in wire.tickets]
    assert [t["revision"] for t in revisions] == [1, 2]
    assert revisions[0]["outcome"] == "escalated" and revisions[1]["escalation"]["taken_by"] == "jonas"


def test_only_an_escalated_call_can_be_taken(client_for, fixtures):
    client = client_for()
    login(client)
    call = run_fixture(client.app.state.workspace.active, fixtures["berlin-02-missing-address"])
    refused = client.post(f"/api/calls/{call.id}/take")
    assert refused.status_code == 409 and "only escalated calls" in refused.json()["detail"]


# Service tickets -----------------------------------------------------------------------------------------------

def test_the_ticket_is_signed_keyed_and_carries_accepted_values_only(line_services, outbox):
    services, wire = line_services(stopped_line())
    call = run_fixture(services, stopped_line())
    sent = wire.tickets[0]
    headers = sent["headers"]
    assert headers["idempotency-key"] == f"{call.id}:ticket:1"
    assert signing.verify(SECRET, headers["x-ringbook-timestamp"], sent["body"],
                          headers["x-ringbook-signature"]) is None
    body = json.loads(sent["body"])
    assert body["action"] == "ticket.upsert"
    ticket = body["ticket"]
    assert ticket["outcome"] == "escalated" and ticket["business"] == PROFILE
    assert ticket["fields"]["machine_serial"] == "HV230458" and ticket["fields"]["production_status"] == "stopped"
    assert ticket["escalation"]["reasons"] == escalation.reasons_of(meta_of(call))
    subject, mail = outbox.emails()["service@hollweg-verpackung.test"]
    assert "Serviceticket" in subject and "Seriennummer: HV230458" in mail
    assert "Lindner" not in mail and "99990777" not in mail


def test_a_ticket_that_could_not_be_delivered_is_sent_again_with_the_same_key(line_services):
    wire = Wire(ticket_status=503)
    services, _ = line_services(stopped_line(), wire)
    call = run_fixture(services, stopped_line())
    assert deliveries(services, call.id)["ticket:1:webhook"] == "failed"
    assert "ticket_unsent" in meta_of(call) and "Lindner" not in call.row["meta"]  # stored encrypted
    wire.ticket_status = 200
    assert services.tickets.retry_failed() == 1
    assert [t["headers"]["idempotency-key"] for t in wire.tickets] == [f"{call.id}:ticket:1"] * 2
    assert wire.tickets[0]["body"] == wire.tickets[1]["body"]
    with connect(services.db) as conn:
        meta = json.loads(conn.execute("SELECT meta FROM calls WHERE id=?", (call.id,)).fetchone()["meta"])
    assert meta["ticket_unsent"] == {} and deliveries(services, call.id)["ticket:1:webhook"] == "sent"
    assert services.tickets.retry_failed() == 0


def test_the_example_receiver_keeps_the_latest_revision_of_each_ticket(services_for):
    from test_destinations import load_receiver

    server = load_receiver().make_server(SECRET)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        fixture = stopped_line()
        fixtures = {fixture["id"]: fixture}
        hook = f"http://127.0.0.1:{server.server_address[1]}/tickets"
        services = services_for(PROFILE, stt=FakeSpeech(fixtures), llm=FakeChat(fixtures),
                                settings={"ticket_webhook_url": hook, "ticket_webhook_secret": SECRET})
        call = run_fixture(services, fixture)
        services.tickets.send(call.id, email=False)
        kept = server.store.tickets[call.id]
        assert kept["revision"] == 2 and kept["outcome"] == "escalated"
        assert deliveries(services, call.id)["ticket:2:webhook"] == "sent"
    finally:
        server.shutdown()
        server.server_close()


# Telephony -----------------------------------------------------------------------------------------------------

def berlin_time(text):
    return datetime.fromisoformat(f"{text}+01:00").astimezone(UTC)


def test_after_hours_and_on_closed_days_the_on_call_phone_rings():
    staff, on_call = LINE.telephony.staff_numbers, LINE.telephony.after_hours_numbers
    assert twilio.numbers_now(LINE, berlin_time("2026-11-24T10:00:00")) == staff  # Tuesday morning
    assert twilio.numbers_now(LINE, berlin_time("2026-11-24T22:00:00")) == on_call  # Tuesday night
    assert twilio.numbers_now(LINE, berlin_time("2026-11-27T16:00:00")) == on_call  # Friday after 15:00
    assert twilio.numbers_now(LINE, berlin_time("2026-11-28T10:00:00")) == on_call  # Saturday
    assert twilio.numbers_now(LINE, berlin_time("2026-12-24T10:00:00")) == on_call  # the desk's closure
    assert twilio.numbers_now(BERLIN, berlin_time("2026-11-24T22:00:00")) == BERLIN.telephony.staff_numbers


def hollweg_app(tmp_path, fixtures):
    return twilio_app(tmp_path, fixtures, PROFILE, "hollweg-02-line-stopped")


def test_the_urgent_key_rings_the_on_call_engineer_and_escalates_the_call(tmp_path, fixtures):
    client, services, _api, _ = hollweg_app(tmp_path, fixtures)
    assert "<Gather" in post_twilio(client, "/telephony/twilio/voice", VOICE).text
    agreed = post_twilio(client, "/telephony/twilio/consent", {**VOICE, "Digits": "1"})
    assert "/telephony/twilio/urgent" in agreed.text and "drücken Sie jetzt die 9" in agreed.text
    assert "<Dial" not in agreed.text  # nobody is rung before the caller had the chance to press 9
    pressed = post_twilio(client, "/telephony/twilio/urgent", {**VOICE, "Digits": "9"})
    assert f"<Number>{LINE.telephony.after_hours_numbers[0]}</Number>" in pressed.text
    assert 'record="record-from-answer-dual"' in pressed.text  # the caller's consent still holds
    assert post_twilio(client, "/telephony/twilio/recording", RECORDING).status_code == 204
    with connect(services.db) as conn:
        meta = json.loads(conn.execute("SELECT meta FROM calls").fetchone()["meta"])
    assert escalation.KEY in escalation.reasons_of(meta)


def test_an_urgent_call_nobody_answers_still_alerts_the_on_call_engineer(tmp_path, fixtures):
    client, services, _api, _ = twilio_app(tmp_path, fixtures, PROFILE, "hollweg-02-line-stopped",
                                           twilio_sms_from="+4952199990000")
    post_twilio(client, "/telephony/twilio/voice", VOICE)
    post_twilio(client, "/telephony/twilio/consent", {**VOICE, "Digits": "1"})
    post_twilio(client, "/telephony/twilio/urgent", {**VOICE, "Digits": "9"})
    post_twilio(client, "/telephony/twilio/dial-status", {**VOICE, "DialCallStatus": "no-answer"})
    with connect(services.db) as conn:
        row = conn.execute("SELECT id, state, reasons FROM calls").fetchone()
    assert row["state"] == "needs_staff" and json.loads(row["reasons"])[0] == escalation.KEY
    assert "escalation:sms:0" in deliveries(services, row["id"])


def test_without_the_urgent_key_the_usual_numbers_ring(tmp_path, fixtures):
    client, _services, _api, _ = hollweg_app(tmp_path, fixtures)
    post_twilio(client, "/telephony/twilio/voice", VOICE)
    post_twilio(client, "/telephony/twilio/consent", {**VOICE, "Digits": "1"})
    waited = post_twilio(client, "/telephony/twilio/urgent", VOICE)
    assert "<Dial" in waited.text and "/telephony/twilio/urgent" not in waited.text
    assert not twilio.urgent_pressed(BERLIN, "9")  # no urgent key without a service line


# Deployment: contacts from the environment ---------------------------------------------------------------------

CONTACT_VARIABLES = ["ONCALL_SMS_TO", "ONCALL_EMAIL_TO", "ONCALL_BACKUP_SMS_TO", "ONCALL_BACKUP_EMAIL_TO",
                     "TICKET_EMAIL_TO", "AFTER_HOURS_NUMBERS", "URGENT_NUMBERS"]


def test_the_on_call_rota_comes_from_the_environment_and_replaces_the_profile(monkeypatch, tmp_path):
    for name in CONTACT_VARIABLES:
        monkeypatch.delenv(f"RINGBOOK_{name}", raising=False)
    monkeypatch.setenv("RINGBOOK_DEMO", "1")
    monkeypatch.setenv("RINGBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RINGBOOK_ONCALL_SMS_TO", "+49 160 9999 0477:en, +49 160 9999 0478")
    monkeypatch.setenv("RINGBOOK_ONCALL_EMAIL_TO", "nacht@kunde.test:es")
    monkeypatch.setenv("RINGBOOK_AFTER_HOURS_NUMBERS", "+49 160 9999 0477")
    from ringbook.config import Settings

    settings = Settings.from_env()
    assert set(settings.contacts) == {"on_call_sms", "on_call_email", "after_hours_numbers"}
    profile = load_profile(PROFILE, settings.contacts)
    assert profile.recipients("sms", profile.service_line.on_call) == [("+49 160 9999 0477", "en"),
                                                                       ("+49 160 9999 0478", "de")]
    assert profile.recipients("email", profile.service_line.on_call) == [("nacht@kunde.test", "es")]
    assert profile.telephony.after_hours_numbers == ["+49 160 9999 0477"]
    assert profile.recipients("sms", profile.service_line.backup) == [("+49 160 9999 0409", "de")]  # not set: kept
    assert load_profile("appliance-repair-berlin", settings.contacts).service_line is None


def test_a_profile_without_contacts_gets_them_from_the_environment_and_bad_ones_are_refused():
    data = raw_profile()
    data["service_line"]["on_call"] = {}
    with pytest.raises(ValueError, match="on_call needs at least one recipient"):
        Profile.model_validate(data)
    from ringbook.profiles import with_contacts

    filled = Profile.model_validate(with_contacts(data, {"on_call_email": ["oncall@kunde.test"]}))
    assert filled.recipients("email", filled.service_line.on_call) == [("oncall@kunde.test", "de")]
    with pytest.raises(ValueError):
        Profile.model_validate(with_contacts(data, {"on_call_sms": ["not a number"]}))


def test_the_profile_check_reports_what_the_service_line_still_needs(tmp_path):
    from conftest import make_settings

    from ringbook import check

    ready = make_settings(tmp_path, smtp_host="mail.example.test", twilio_account_sid="AC1", twilio_auth_token="t",
                          twilio_sms_from="+4952199990000", ticket_webhook_url=TICKETS, ticket_webhook_secret=SECRET)
    found = {name: level for level, name, _ in check.check_service_line(ready, LINE)}
    assert found == {"on call": "OK", "backup": "OK", "ticket webhook": "OK", "urgent key": "OK"}
    bare = make_settings(tmp_path, ticket_webhook_url=TICKETS)  # no mail, no SMS, and the secret has no default
    found = {name: level for level, name, _ in check.check_service_line(bare, LINE)}
    assert found["on call email"] == found["on call sms"] == found["ticket email"] == "FAIL"
    assert found["ticket webhook"] == "FAIL"
    stray = make_settings(tmp_path, contacts={"on_call_sms": ["+49 160 9999 0477"]})
    assert [level for level, _, _ in check.check_service_line(stray, BERLIN)] == ["WARN"]


def test_a_customers_own_profile_can_live_in_the_data_volume(tmp_path):
    from conftest import make_settings

    from ringbook.services import Workspace

    data = raw_profile()
    data["id"] = "kunde-service"
    path = tmp_path / "profile.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    settings = make_settings(tmp_path, profile=str(path),
                             contacts={"on_call_email": ["nacht@kunde.test"]})
    workspace = Workspace(settings)
    assert workspace.active_id == "kunde-service"
    assert workspace.get("kunde-service") is workspace.active  # the worker finds it by id, not by path
    on_call = workspace.active.profile.service_line.on_call
    assert workspace.active.profile.recipients("email", on_call) == [("nacht@kunde.test", "de")]


def test_a_small_business_call_is_unchanged(services, fixtures):
    assert services.tickets is None
    call = run_fixture(services, fixtures["berlin-01-complete-booking"])
    assert call.state == "booked" and "escalation" not in meta_of(call), reasons(call)
    assert not [c for c in deliveries(services, call.id) if c.startswith(("escalation", "ticket"))]
    assert "<Gather" not in twilio.connect_staff(BERLIN, "https://x.test", record=True)
