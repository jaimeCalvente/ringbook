import pytest
import yaml
from pydantic import ValidationError

from ringbook.profiles import PROFILE_DIR, Profile, all_profiles


def base():
    return yaml.safe_load((PROFILE_DIR / "hair-salon-manchester.yaml").read_text(encoding="utf-8"))


def test_the_five_example_profiles_load():
    profiles = all_profiles()
    assert set(profiles) == {"appliance-repair-berlin", "dental-clinic-valencia", "hair-salon-manchester",
                             "law-firm-hamburg", "packaging-machines-bielefeld"}
    assert [p.id for p in profiles.values() if p.service_line] == ["packaging-machines-bielefeld"]
    assert profiles["law-firm-hamburg"].book_on == []
    assert {p.language for p in profiles.values()} == {"de", "es", "en"}


def test_split_opening_hours_are_read_in_order():
    clinic = all_profiles()["dental-clinic-valencia"]
    assert [(start.hour, end.hour) for start, end in clinic.hours_on(0)] == [(9, 14), (16, 20)]
    assert clinic.hours_on(5) == []


@pytest.mark.parametrize(("change", "message"), [
    (lambda p: p.update(book_on=["walk_in"]), "not a call type"),
    (lambda p: p.update(fields=[f for f in p["fields"] if f["name"] != "phone"]), "field called 'phone'"),
    (lambda p: p["recording"].update(mode="announce", announcement={}), "announcement needs text"),
    (lambda p: p["opening_hours"].update(tue=["17:30-09:00"]), "HH:MM-HH:MM"),
    (lambda p: p["opening_hours"].update(funday=["09:00-17:00"]), "unknown day"),
    (lambda p: p.update(languages=["fr"]), "unsupported language"),
    (lambda p: p.update(timezone="Europe/Atlantis"), "unknown time zone"),
    (lambda p: p["spam"].update(blocked_numbers=["12"]), "not a usable phone number"),
    (lambda p: p["call_types"]["spam"].update(ignore=True) or p.update(book_on=["spam"]), "ignored and bookable"),
    (lambda p: p["retention"].update(transcript_days=400, record_days=90), "longer than the call record"),
    (lambda p: p["fields"][2].pop("options"), "needs options"),
    (lambda p: p.update(surprise=True), "Extra inputs are not permitted"),
])
def test_invalid_profiles_are_refused_with_a_clear_message(change, message):
    data = base()
    change(data)
    with pytest.raises(ValidationError, match=message):
        Profile.model_validate(data)


def test_a_profile_without_bookings_needs_no_booking_fields():
    data = base()
    data["book_on"] = []
    data["fields"] = [{"name": "matter", "type": "text", "description": "What the call is about.",
                       "labels": {"de": "Anliegen", "en": "Matter", "es": "Asunto"}}]
    assert Profile.model_validate(data).book_on == []
