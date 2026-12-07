"""Language of each call: detection, mixed calls, summaries in the staff member's language, voicemail follow-up,
and the synthetic evaluation sets (at least 30 calls per language, no false bookings)."""
import json
import tempfile
from pathlib import Path

import pytest
from conftest import login, run_fixture
from test_notify_languages import Outbox, trilingual
from test_telephony import FixedSpeech

from ringbook import i18n
from ringbook.config import ModelEndpoint
from ringbook.evaluate import load_set, main, run_one, score
from ringbook.language import detect
from ringbook.pipeline import Pipeline
from ringbook.profiles import MissedCall, load_profile
from ringbook.router import FakeChat
from ringbook.speech import FakeSpeech
from ringbook.telephony import missed

SETS = {lang: load_set(lang) for lang in ("de", "en", "es")}


def say(speaker, text):
    return {"speaker": speaker, "text": text}


# Detection -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "language"), [
    ("Guten Morgen, ich möchte gern einen Termin für meine Waschmaschine, bitte.", "de"),
    ("Hi, I would like to book a haircut please, on Thursday if you have anything.", "en"),
    ("Hola, buenos días, quería una cita para una limpieza, por favor.", "es"),
])
def test_the_language_of_a_call_is_found_from_what_the_caller_says(text, language):
    found = detect([say("staff", "Guten Tag"), say("caller", text)])
    assert found["language"] == language and found["mixed"] is False


def test_a_call_that_switches_language_is_marked_mixed_and_keeps_the_main_language():
    found = detect([say("caller", "Hallo, ich hätte gern a haircut, bitte, und kann ich the blow dry also noch "
                                  "dazu haben, thanks, and could I come on Thursday please")])
    assert found["language"] == "de" and found["mixed"] and found["languages"] == ["de", "en"]
    spanglish = detect([say("caller", "Hola, buenos días, soy Ana, quería una cita para esta semana, por favor, "
                                      "and could I come on Thursday? Gracias.")])
    assert spanglish["language"] == "es" and spanglish["languages"] == ["es", "en"]


def test_only_the_callers_turns_decide_and_too_little_text_says_nothing():
    english_staff = [say("staff", "Whitlock Hair, good morning, this is Sarah speaking, how can I help you?"),
                     say("caller", "Guten Tag, ich hätte gern einen Termin, bitte, und zwar für meine Haare.")]
    assert detect(english_staff)["language"] == "de"
    nothing = detect([say("caller", "Kastanienallee 41")], fallback="German")
    assert nothing["language"] == "de" and nothing["shares"] == {}  # the speech model's own guess is used
    assert detect([say("caller", "41")])["language"] is None


# The sets ---------------------------------------------------------------------------------------------------------

def run_set(lang):
    fixtures = list(SETS[lang].values())
    results = []
    for fixture in fixtures:
        with tempfile.TemporaryDirectory() as folder:
            results.append(run_one(fixture, ModelEndpoint("fake"), Path(folder)))
    return fixtures, results


@pytest.fixture(scope="module", params=["de", "en", "es"])
def evaluated(request):
    fixtures, results = run_set(request.param)
    return request.param, fixtures, results, score(fixtures, results)[0]


def test_each_language_has_at_least_thirty_labelled_calls_covering_the_hard_cases():
    for lang, fixtures in SETS.items():
        assert len(fixtures) >= 30, lang
        titles = " ".join(f["title"] for f in fixtures.values())
        for case in ("complete booking", "repeat customer", "caller hedges", "required value missing",
                     "invented value", "part of day as exact time", "part of day as a window", "closed on that date",
                     "minutes never said", "two days named", "closed weekday", "outside opening hours",
                     "not a booking", "sales call", "hang up", "dialect booking", "code switching",
                     "caller speaks"):
            assert case in titles, (lang, case)
        assert {f["expected"]["outcome"] for f in fixtures.values()} == {"booked", "needs_staff", "escalated", "ignored"}
        service = [f for f in fixtures.values() if f["profile"] == "packaging-machines-bielefeld"]
        assert len(service) == 12 and sum(f["expected"]["outcome"] == "escalated" for f in service) == 6


def test_the_fake_provider_makes_no_false_booking_in_any_language(evaluated):
    _lang, fixtures, results, summary = evaluated
    assert summary["wrong_bookings"] == 0, [r["id"] for r, f in zip(results, fixtures, strict=True)
                                            if r["state"] == "booked" and f["expected"]["outcome"] != "booked"]
    assert summary["missed_bookings"] == 0
    assert summary["outcome_accuracy"] == (len(fixtures), len(fixtures))
    assert summary["booking_precision"][0] == summary["booking_precision"][1] > 10
    assert summary["field_accuracy"][0] == summary["field_accuracy"][1]
    assert summary["duplicate_customers"] == 0
    assert summary["escalations_missed"] == summary["escalations_unexpected"] == 0
    assert summary["escalation_precision"] == (6, 6)


def test_the_language_of_every_call_and_every_mixed_call_is_recognised(evaluated):
    _, fixtures, results, summary = evaluated
    assert summary["language_accuracy"][0] == summary["language_accuracy"][1] >= 30
    assert summary["mixed_found"] == (2, 2) and summary["mixed_false"] == 0
    foreign = [r for r, f in zip(results, fixtures, strict=True) if "caller speaks" in f["title"]]
    assert len(foreign) == 2 and all(r["state"] == "booked" for r in foreign)


def test_every_reason_staff_get_can_be_shown_in_german_and_spanish(evaluated):
    lang, _, results, _ = evaluated
    terms = {code: i18n.terms_for(load_profile(next(iter(SETS[lang].values()))["profile"]), code) for code in ("de", "es")}
    for result in results:
        for reason in result["reasons"]:
            for code in ("de", "es"):
                assert i18n.describe(reason, code, terms[code])["kind"] != "other", reason


def test_the_command_line_runs_one_language_and_reports_the_measures(capsys):
    assert main(["--provider", "fake", "--lang", "es"]) == 0
    out = capsys.readouterr().out
    assert "es set" in out and "Booking precision" in out and "Language detected correctly" in out
    assert "Bookings created that should not have been | 0 |" in out


def test_hard_cases_end_where_they_should():
    outcome = {f["id"]: r["state"] for lang in SETS for f, r in zip(*run_set(lang), strict=True)}
    for lang in SETS:
        assert outcome[next(i for i in outcome if i.startswith(f"{lang}-") and "part-of-day-as-exact-time-1" in i)] == "needs_staff"
        assert outcome[next(i for i in outcome if i.startswith(f"{lang}-") and "part-of-day-as-a-window" in i)] == "booked"
        assert outcome[next(i for i in outcome if i.startswith(f"{lang}-") and "closed-on-that-date-1" in i)] == "needs_staff"
        assert outcome[next(i for i in outcome if i.startswith(f"{lang}-") and "minutes-never-said" in i)] == "needs_staff"


# What the staff member reads ------------------------------------------------------------------------------------

def client_with(fixture, client_for):
    fixtures = {fixture["id"]: fixture}
    client = client_for(profile=fixture["profile"], stt=FakeSpeech(fixtures), llm=FakeChat(fixtures))
    login(client)
    return client, client.app.state.workspace.active


def test_a_summary_is_shown_in_the_staff_members_language_and_the_transcript_stays_original(client_for):
    fixture = SETS["en"]["en-34-code-switching-2"] if "en-34-code-switching-2" in SETS["en"] else next(
        f for f in SETS["en"].values() if f["title"] == "code switching 2")
    client, services = client_with(fixture, client_for)
    call = run_fixture(services, fixture)
    assert call.language == "en"
    detail = client.get(f"/api/calls/{call.id}").json()
    assert detail["language"] == "en" and detail["languages_seen"] == ["en", "de"] and not detail["summary_translated"]
    english = detail["summary"]
    for lang, marker in (("de", "bucht") if False else ("de", "gebucht"), ("es", "reserva")):
        client.post("/api/me/language", json={"language": lang})
        shown = client.get(f"/api/calls/{call.id}").json()
        assert marker in shown["summary"] and shown["summary"] != english and shown["summary_translated"] is True
    transcript = client.get(f"/api/calls/{call.id}/transcript").json()
    assert transcript["language"] == "en" and "Hallo" in transcript["segments"][1]["text"]  # original words


def test_a_german_call_read_by_a_german_member_of_staff_is_not_marked_translated(client_for):
    fixture = next(f for f in SETS["de"].values() if f["title"] == "complete booking 1")
    client, services = client_with(fixture, client_for)
    call = run_fixture(services, fixture)
    client.post("/api/me/language", json={"language": "de"})
    detail = client.get(f"/api/calls/{call.id}").json()
    assert detail["language"] == "de" and detail["summary_translated"] is False and "gebucht" in detail["summary"]


def test_a_summary_without_translations_falls_back_to_the_original(client_for, fixtures):
    client = client_for()
    login(client)
    services = client.app.state.workspace.active
    call = run_fixture(services, fixtures["berlin-01-complete-booking"])
    client.post("/api/me/language", json={"language": "es"})
    detail = client.get(f"/api/calls/{call.id}").json()
    assert detail["summary"].startswith("Frau Hoffmann") and detail["summary_translated"] is False


# Voicemail follow-up ------------------------------------------------------------------------------------------

def voicemail_services(services_for, outbox, text, *, ack=True):
    fixture = {"id": "vm", "profile": "appliance-repair-berlin",
               "call": {"caller": "+4915199990311", "called": "+493099990100", "started_at": "2026-11-24T10:12:00+01:00",
                        "duration_seconds": 20},
               "transcript": {"language": "unknown", "segments": [{"start": 0, "end": 8, "speaker": "unknown", "text": text}]},
               "responses": {"classification": [{"call_type": "enquiry", "confirmation": None, "summary": "Rückruf.",
                                                 "summaries": {"de": "Bittet um Rückruf.", "en": "Asks for a callback.",
                                                               "es": "Pide que le llamen."}}], "extraction": []}}
    speech = FixedSpeech(fixture)
    speech.needs_audio = False  # the recording itself is not needed for these tests
    services = services_for(stt=speech, llm=FakeChat({"vm": fixture}))
    services = trilingual(services, outbox)
    thanks = {"de": "Danke für Ihre Nachricht, wir rufen Sie zurück.", "en": "Thank you for your message, we will call you back.",
              "es": "Gracias por su mensaje, le devolveremos la llamada."}
    services.profile = services.profile.model_copy(update={"missed_call": MissedCall(
        sms_voicemail_ack=ack, voicemail_ack_text=thanks)})
    services.notifier.profile = services.profile
    return services


@pytest.mark.parametrize(("text", "expected"), [
    ("Hallo, hier ist Katrin Hoffmann, bitte rufen Sie mich zurück, ich habe ein Problem mit der Waschmaschine.",
     "Danke für Ihre Nachricht"),
    ("Hello, this is Katrin Hoffmann, please call me back, I have a problem with my washing machine and the water.",
     "Thank you for your message"),
    ("Hola, soy Katrin Hoffmann, por favor llámenme, tengo un problema con la lavadora y necesito una cita.",
     "Gracias por su mensaje"),
])
def test_the_voicemail_thank_you_text_is_in_the_language_of_the_message(services_for, outbox, text, expected):
    services = voicemail_services(services_for, outbox, text)
    params = {"CallSid": "CA77", "From": "+4915199990311", "To": "+493099990100", "RecordingSid": "RE1",
              "RecordingUrl": "https://api.twilio.com/x", "RecordingDuration": "20"}
    pipeline = Pipeline(services)
    call_id = missed.attach_voicemail(services, pipeline, params)
    pipeline.run(call_id)
    thanks = [t for t in outbox.texts if t["To"] == "+4915199990311"]
    assert len(thanks) == 1 and expected in thanks[0]["Body"]
    pipeline.run(call_id)  # nothing is sent twice
    assert len([t for t in outbox.texts if t["To"] == "+4915199990311"]) == 1


def test_the_voicemail_thank_you_is_off_unless_the_profile_turns_it_on(services_for, outbox):
    services = voicemail_services(services_for, outbox, "Hallo, bitte rufen Sie mich zurück, danke und tschüss.",
                                  ack=False)
    params = {"CallSid": "CA78", "From": "+4915199990311", "To": "+493099990100", "RecordingSid": "RE2",
              "RecordingUrl": "https://api.twilio.com/x", "RecordingDuration": "20"}
    pipeline = Pipeline(services)
    pipeline.run(missed.attach_voicemail(services, pipeline, params))
    assert [t for t in outbox.texts if t["To"] == "+4915199990311"] == []


def test_a_voicemail_alert_says_which_language_to_call_back_in(services_for, outbox):
    services = voicemail_services(services_for, outbox, "Hello, this is Katrin Hoffmann, please call me back, I have "
                                                        "a problem with my washing machine and the water.")
    pipeline = Pipeline(services)
    missed.missed_call(services, pipeline, {"CallSid": "CA79", "From": "+4915199990311", "To": "+493099990100"},
                       "no-answer")
    assert len(outbox.emails()) == 3  # "callback needed" went out first
    outbox.server.messages.clear()
    params = {"CallSid": "CA79", "From": "+4915199990311", "To": "+493099990100", "RecordingSid": "RE3",
              "RecordingUrl": "https://api.twilio.com/x", "RecordingDuration": "20"}
    pipeline.run(missed.attach_voicemail(services, pipeline, params))
    emails = outbox.emails()
    assert "Mailbox-Nachricht hinterlassen" in emails["anke@x.test"][0]
    assert "Sprache des Anrufs: English" in emails["anke@x.test"][1]
    assert "Language of the call: English" in emails["sarah@x.test"][1]
    assert "Idioma de la llamada: English" in emails["lucia@x.test"][1]


@pytest.fixture
def outbox():
    box = Outbox()
    yield box
    box.close()


def test_the_classification_schema_asks_for_a_summary_in_each_staff_language():
    from ringbook.prompts import CLASSIFY_SYSTEM, Classification, classification_schema

    schema = classification_schema(load_profile("appliance-repair-berlin"))
    assert "summaries" in schema["required"]
    assert set(schema["properties"]["summaries"]["anyOf"][0]["properties"]) == {"de", "en", "es"}
    assert '"de", "en" and "es"' in CLASSIFY_SYSTEM
    assert Classification(call_type="enquiry", summary="x", confirmation=None).summaries is None  # old answers still load
    assert json.loads(json.dumps(schema))  # plain JSON, as providers need
