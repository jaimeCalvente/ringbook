"""Profiles speak German, English and Spanish: labels, synonyms and every caller-facing text."""
from datetime import datetime

import pytest
from pydantic import ValidationError

from ringbook.evidence import Transcript, check_field
from ringbook.profiles import LANGUAGES, Profile, all_profiles, load_profile

LANGS = sorted(LANGUAGES)
WHEN = datetime.fromisoformat("2026-11-23T09:14:00+01:00")


def data(profile_id="appliance-repair-berlin"):
    return load_profile(profile_id).model_dump(mode="json")


@pytest.mark.parametrize("profile", all_profiles().values(), ids=lambda p: p.id)
def test_every_shipped_profile_is_fully_translated(profile):
    assert LANGUAGES <= set(profile.languages)
    for name, spec in profile.call_types.items():
        assert set(spec.labels) == LANGUAGES, name
    for field in profile.fields:
        assert set(field.labels) == LANGUAGES, field.name
        for option in field.options:
            assert set(option.labels) == LANGUAGES, option.value
    texts = [profile.recording.consent_prompt, profile.recording.declined_notice, profile.voicemail.prompt]
    assert all(set(t) >= LANGUAGES for t in texts)


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("profile", all_profiles().values(), ids=lambda p: p.id)
def test_staff_see_every_name_in_their_language(profile, lang):
    for name in profile.call_types:
        assert profile.call_type_label(name, lang)
    assert all(profile.field_label_in(f.name, lang) for f in profile.fields)


def test_field_names_are_translated_for_staff():
    berlin = load_profile("appliance-repair-berlin")
    assert berlin.field_label_in("appointment", "de") == "Termin"
    assert berlin.field_label_in("appointment", "es") == "Cita"
    assert berlin.field_label_in("appointment", "en") == "Appointment"


def choice(profile_id, field, value, quote):
    profile = load_profile(profile_id)
    transcript = Transcript([{"start": 0, "end": 1, "speaker": "caller", "text": quote}])
    return check_field(profile.field(field), {"value": value, "quote": quote}, transcript, profile, WHEN, None)


@pytest.mark.parametrize("quote", [
    "Ich hätte gern einen Haarschnitt.", "I'd like a haircut please.", "Quiero un corte de pelo.",
    "Ich möchte die Haare schneiden lassen.", "Just a trim, thanks.",
])
def test_haarschnitt_haircut_and_corte_de_pelo_are_the_same_service(quote):
    outcome = choice("hair-salon-manchester", "service", "cut", quote)
    assert (outcome.status, outcome.value) == ("accepted", "cut"), outcome.reason


@pytest.mark.parametrize(("quote", "value"), [
    ("Meine Waschmaschine ist kaputt.", "washing_machine"), ("My washing machine is broken.", "washing_machine"),
    ("Se me ha estropeado la lavadora.", "washing_machine"),
    ("Der Geschirrspüler leckt.", "dishwasher"), ("The dishwasher is leaking.", "dishwasher"),
    ("El lavavajillas no desagua.", "dishwasher"),
    ("Der Kühlschrank kühlt nicht.", "fridge"), ("The fridge is warm.", "fridge"), ("La nevera no enfría.", "fridge"),
    ("Der Herd geht nicht.", "oven"), ("The cooker has stopped.", "oven"), ("El horno no calienta.", "oven"),
    ("Der Trockner heizt nicht.", "dryer"), ("The tumble dryer squeaks.", "dryer"), ("La secadora hace ruido.", "dryer"),
])
def test_appliances_map_to_one_option_in_every_language(quote, value):
    assert choice("appliance-repair-berlin", "appliance", value, quote).status == "accepted"


@pytest.mark.parametrize(("quote", "value"), [
    ("Ich brauche eine Zahnreinigung.", "cleaning"), ("I need a cleaning.", "cleaning"), ("Una limpieza, por favor.", "cleaning"),
    ("Ich habe Zahnschmerzen.", "pain"), ("I have toothache.", "pain"), ("Me duele una muela.", "pain"),
    ("Zur Kontrolle bitte.", "checkup"), ("A check-up please.", "checkup"), ("Quiero una revisión.", "checkup"),
])
def test_dental_reasons_map_in_every_language(quote, value):
    assert choice("dental-clinic-valencia", "reason", value, quote).status == "accepted"


def test_a_label_in_any_language_is_accepted_for_the_same_option():
    for label in ("Haarschnitt", "Cut and finish", "Corte de pelo"):
        outcome = choice("hair-salon-manchester", "service", label, "Ich hätte gern einen Haarschnitt.")
        assert outcome.value == "cut"
    assert choice("hair-salon-manchester", "service", "colour", "Ich hätte gern einen Haarschnitt.").status == "rejected"


@pytest.mark.parametrize("change", [
    lambda d: d["recording"]["consent_prompt"].pop("es"),
    lambda d: d["recording"]["declined_notice"].pop("en"),
    lambda d: d["voicemail"]["prompt"].pop("de"),
])
def test_startup_fails_when_an_enabled_caller_text_misses_a_language(change):
    d = data()
    change(d)
    with pytest.raises(ValidationError, match="needs text for"):
        Profile.model_validate(d)


def test_a_disabled_feature_needs_no_texts_but_an_enabled_one_does():
    d = data()
    d["voicemail"] = {"enabled": False, "prompt": {}}
    Profile.model_validate(d)
    d["missed_call"] = {"sms_booking_link": True, "booking_url": "https://b.example.test",
                        "sms_text": {"de": "Termin buchen:", "en": "Book online:"}}
    with pytest.raises(ValidationError, match=r"sms_text needs text for: es"):
        Profile.model_validate(d)
    d["missed_call"]["sms_text"]["es"] = "Reserve en línea:"
    Profile.model_validate(d)
    d["missed_call"].update(sms_voicemail_ack=True, voicemail_ack_text={"de": "Danke."})
    with pytest.raises(ValidationError, match=r"voicemail_ack_text needs text for: en, es"):
        Profile.model_validate(d)


def test_the_announce_text_is_also_needed_in_every_language():
    d = data()
    d["recording"].update(mode="announce", announcement={"de": "Dieses Gespräch wird aufgezeichnet."})
    with pytest.raises(ValidationError, match=r"announcement needs text for: en, es"):
        Profile.model_validate(d)


@pytest.mark.parametrize("where", ["call type", "field", "option"])
def test_a_missing_label_is_refused(where):
    d = data()
    if where == "call type":
        del d["call_types"]["enquiry"]["labels"]["es"]
    elif where == "field":
        del d["fields"][0]["labels"]["de"]
    else:
        del d["fields"][3]["options"][0]["labels"]["en"]
    with pytest.raises(ValidationError, match="needs labels in"):
        Profile.model_validate(d)


def test_alert_recipients_can_have_their_own_language():
    d = data()
    d["notifications"]["email_to"] = ["a@x.test", {"address": "b@x.test", "language": "es"}]
    d["notifications"]["sms_to"] = [{"address": "+49 151 9999 0102", "language": "en"}]
    profile = Profile.model_validate(d)
    assert profile.recipients("email") == [("a@x.test", "de"), ("b@x.test", "es")]
    assert profile.recipients("sms") == [("+49 151 9999 0102", "en")]
    d["notifications"]["email_to"] = [{"address": "c@x.test", "language": "fr"}]
    with pytest.raises(ValidationError):
        Profile.model_validate(d)
