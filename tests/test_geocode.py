"""An address heard on the recording must exist as heard, in the countries the business configures, or staff check it.

Found by kit-bench (rb-01, faster-whisper small on 8 kHz audio): "Kastanienallee 41, 10435 Berlin" was transcribed as
"Kesterneneile ein und 40, 10.435 Berlin" and booked, because the transcript checks only prove a value was said.
"""
import copy
import json

import httpx
import pytest
from conftest import make_settings, reasons

from ringbook.config import ConfigError, ModelEndpoint, Settings
from ringbook.evidence import Rejected, check_address, compound_numbers
from ringbook.fixtures import call_kwargs, load_fixtures
from ringbook.geocode import NOT_CONFIGURED, UNAVAILABLE, FakeGeocoder, NoGeocoder, OpenCageGeocoder, judge
from ringbook.pipeline import Pipeline, ingest
from ringbook.router import FakeChat
from ringbook.services import build_services
from ringbook.speech import FakeSpeech

KASTANIENALLEE = {"road": "Kastanienallee", "house_number": "41", "postcode": "10435", "city": "Berlin",
                  "country_code": "de"}
HAUPTSTRASSE_A = {"road": "Hauptstraße", "house_number": "5", "postcode": "10827", "city": "Berlin", "country_code": "de"}
HAUPTSTRASSE_B = {"road": "Hauptstraße", "house_number": "5", "postcode": "13158", "city": "Berlin", "country_code": "de"}
SALZBURG = {"road": "Getreidegasse", "house_number": "9", "postcode": "5020", "city": "Salzburg", "country_code": "at"}
VALENCIA = {"road": "Carrer de Colón", "house_number": "12", "postcode": "46004", "city": "València", "country_code": "es"}


def found(*places):
    return [{"components": p} for p in places]


# The matching rule ---------------------------------------------------------------------------------------------

def test_the_address_as_heard_is_found():
    assert judge("Kastanienallee 41, 10435 Berlin", found(KASTANIENALLEE)) is None


def test_a_postcode_said_with_a_dot_and_street_abbreviations_still_match():
    assert judge("Kastanienallee 41, 10.435 Berlin", found(KASTANIENALLEE)) is None
    assert judge("Hauptstr. 5, 10827 Berlin", found(HAUPTSTRASSE_A)) is None


def test_a_misheard_street_is_not_found_and_staff_get_the_closest_match():
    problem = judge("Kesterneneile 41, 10435 Berlin", found(KASTANIENALLEE))
    assert "did not find this address as heard" in problem and "Kastanienallee 41, 10435 Berlin" in problem


def test_another_house_number_or_postcode_is_not_a_match():
    assert judge("Kastanienallee 40, 10435 Berlin", found(KASTANIENALLEE)) is not None
    assert judge("Kastanienallee 41, 10437 Berlin", found(KASTANIENALLEE)) is not None


def test_the_same_street_and_number_in_two_places_needs_the_postcode():
    assert "more than one place" in judge("Hauptstraße 5, Berlin", found(HAUPTSTRASSE_A, HAUPTSTRASSE_B))
    assert judge("Hauptstraße 5, 13158 Berlin", found(HAUPTSTRASSE_A, HAUPTSTRASSE_B)) is None


def test_nothing_found():
    assert "found no such address" in judge("Nirgendwo 1", [])


def test_a_street_without_a_house_number_in_the_result_does_not_count():
    assert judge("Kastanienallee 41, 10435 Berlin", found({**KASTANIENALLEE, "house_number": None})) is not None


# Countries come from the business ------------------------------------------------------------------------------

def test_only_the_configured_countries_are_searched():
    service = FakeGeocoder([KASTANIENALLEE, SALZBURG, VALENCIA])
    assert service.verify("Getreidegasse 9, 5020 Salzburg", ["DE"], "de") is not None
    assert service.verify("Getreidegasse 9, 5020 Salzburg", ["DE", "AT"], "de") is None
    assert service.verify("Carrer de Colón 12, 46004 València", ["ES"], "es") is None


def test_a_profile_searches_its_own_country_unless_it_lists_more(services):
    assert services.profile.address_country_codes == ["DE"]
    wider = services.profile.model_copy(update={"address_countries": ["DE", "AT", "CH"]})
    assert wider.address_country_codes == ["DE", "AT", "CH"]


# The OpenCage client -------------------------------------------------------------------------------------------

def test_opencage_gets_only_the_address_the_countries_and_no_record():
    seen = []

    def answer(request):
        seen.append(dict(request.url.params))
        return httpx.Response(200, json={"results": found(KASTANIENALLEE)})

    service = OpenCageGeocoder(ModelEndpoint("opencage", api_key="test-key"), transport=httpx.MockTransport(answer))
    assert service.verify("Kastanienallee 41, 10435 Berlin", ["DE", "AT"], "de") is None
    (params,) = seen
    assert params["q"] == "Kastanienallee 41, 10435 Berlin"
    assert params["countrycode"] == "de,at" and params["no_record"] == "1" and params["language"] == "de"
    assert set(params) == {"q", "key", "countrycode", "language", "limit", "no_annotations", "no_record"}


@pytest.mark.parametrize("status", [401, 402, 429, 500])
def test_when_opencage_fails_the_address_is_unchecked_not_accepted(status):
    service = OpenCageGeocoder(ModelEndpoint("opencage", api_key="k"),
                               transport=httpx.MockTransport(lambda r: httpx.Response(status)))
    assert service.verify("Kastanienallee 41, 10435 Berlin", ["DE"], "de") == UNAVAILABLE


def test_opencage_needs_a_key():
    with pytest.raises(ValueError, match="GEOCODER_API_KEY"):
        OpenCageGeocoder(ModelEndpoint("opencage"))


def test_the_fake_service_is_refused_outside_the_demo(monkeypatch, tmp_path):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("RINGBOOK_ENCRYPTION_KEYS", Fernet.generate_key().decode())
    monkeypatch.setenv("RINGBOOK_HASH_KEY", "h" * 40)
    monkeypatch.setenv("RINGBOOK_SECRET", "s" * 40)
    monkeypatch.setenv("RINGBOOK_PUBLIC_URL", "https://ringbook.example.test")
    monkeypatch.setenv("RINGBOOK_GEOCODER_PROVIDER", "fake")
    with pytest.raises(ConfigError, match="GEOCODER_PROVIDER=fake"):
        Settings.from_env(data_dir=tmp_path)


# In the pipeline -----------------------------------------------------------------------------------------------

def misheard(fixture, heard):
    """The Berlin sample call with the address as a speech recogniser heard it."""
    fixture = copy.deepcopy(fixture)
    fixture["id"] = "berlin-misheard"
    for segment in fixture["transcript"]["segments"]:
        segment["text"] = segment["text"].replace("Kastanienallee 41, 10435 Berlin", heard)
    for extraction in fixture["responses"]["extraction"]:
        extraction["address"] = {"value": heard, "quote": heard}
    return fixture


def run(tmp_path, fixture, geocoder):
    fixtures = {fixture["id"]: fixture}
    services = build_services(make_settings(tmp_path), llm=FakeChat(fixtures), stt=FakeSpeech(fixtures),
                              geocoder=geocoder)
    call_id, _ = ingest(services, **call_kwargs(fixture))
    pipeline = Pipeline(services)
    pipeline.run(call_id)
    return pipeline.load(call_id)


@pytest.fixture
def berlin():
    return load_fixtures("appliance-repair-berlin")["berlin-01-complete-booking"]


def test_an_address_the_service_finds_as_heard_books_on_its_own(tmp_path, berlin):
    service = FakeGeocoder([KASTANIENALLEE])
    call = run(tmp_path, berlin, service)
    assert call.state == "booked"
    assert service.queries == [("Kastanienallee 41, 10435 Berlin", ("DE",), "de")]


def test_a_misheard_street_goes_to_staff_with_the_closest_match_and_is_never_corrected(tmp_path, berlin):
    call = run(tmp_path, misheard(berlin, "Kesterneneile 41, 10435 Berlin"), FakeGeocoder([KASTANIENALLEE]))
    assert call.state == "needs_staff"
    assert any("Address rejected" in r and "closest: Kastanienallee 41, 10435 Berlin" in r for r in reasons(call))
    fields = call.decrypt_json("extraction_enc")["fields"]
    assert fields["address"]["status"] == "rejected" and fields["address"]["value"] == "Kesterneneile 41, 10435 Berlin"


def test_a_compound_house_number_that_lost_its_unit_goes_to_staff(tmp_path, berlin):
    fixture = misheard(berlin, "Kastanienallee ein und 40, 10435 Berlin")
    for extraction in fixture["responses"]["extraction"]:
        extraction["address"]["value"] = "Kastanienallee 40, 10435 Berlin"
    call = run(tmp_path, fixture, FakeGeocoder([KASTANIENALLEE]))
    assert call.state == "needs_staff" and any("house number was said as 41" in r for r in reasons(call))


@pytest.mark.parametrize("service", [NoGeocoder(), OpenCageGeocoder(
    ModelEndpoint("opencage", api_key="k"), transport=httpx.MockTransport(lambda r: httpx.Response(503)))])
def test_without_a_working_service_the_address_goes_to_staff(tmp_path, berlin, service):
    call = run(tmp_path, berlin, service)
    assert call.state == "needs_staff"
    assert any(NOT_CONFIGURED in r or UNAVAILABLE in r for r in reasons(call))


def test_production_without_a_service_configured_has_none():
    services_settings = Settings(data_dir=".", profile="appliance-repair-berlin", encryption_keys=[], secret_key=b"",
                                 hash_key=b"")
    from ringbook.geocode import make_geocoder
    assert isinstance(make_geocoder(services_settings.geocoder, demo=False), NoGeocoder)
    assert isinstance(make_geocoder(services_settings.geocoder, demo=True), FakeGeocoder)


# House numbers said unit first ---------------------------------------------------------------------------------

@pytest.mark.parametrize(("quote", "numbers"), [
    ("Kesterneneile ein und 40, 10.435 Berlin", [41]),
    ("Hauptstraße einundvierzig", [41]),
    ("Lindenweg drei und zwanzig", [23]),
    ("zwischen 8 und 12 Uhr", []),
    ("Kastanienallee 41", []),
])
def test_compound_numbers(quote, numbers):
    assert compound_numbers(quote) == numbers


def test_an_address_that_drops_the_unit_of_a_compound_house_number_is_rejected():
    with pytest.raises(Rejected, match="said as 41"):
        check_address("Kesterneneile 40, 10.435 Berlin", "Kesterneneile ein und 40, 10.435 Berlin")
    assert check_address("Kastanienallee 41", "Kastanienallee einundvierzig 41")


def test_reasons_are_plain_json(tmp_path, berlin):
    call = run(tmp_path, misheard(berlin, "Kesterneneile 41, 10435 Berlin"), FakeGeocoder([KASTANIENALLEE]))
    assert isinstance(json.loads(call.reasons), list)


@pytest.mark.parametrize("lang", ["de", "es"])
@pytest.mark.parametrize("text", [
    "Address rejected: the address service did not find this address as heard (closest: Kastanienallee 41, 10435 Berlin)",
    "Address rejected: the address service found no such address",
    "Address rejected: more than one place has this street and house number; check the postcode or town with the caller",
    f"Address rejected: {NOT_CONFIGURED}",
    f"Address rejected: {UNAVAILABLE}",
    "Address rejected: the house number was said as 41 ('… und …'), but the address does not hold it",
    "Appointment rejected: a time was said, but the appointment has only a date; book the time or ask the caller",
    "Voicemail left after a missed call: the model thinks it is spam, please check",
])
def test_every_new_reason_reaches_staff_in_their_language(text, lang):
    from ringbook import i18n
    from ringbook.profiles import load_profile
    profile = load_profile("appliance-repair-berlin")
    shown = i18n.describe(text, lang, i18n.terms_for(profile, lang))
    assert shown["kind"] != "other" and shown["text"] != text, shown
    assert "rejected" not in shown["text"] and "address service" not in shown["text"]
