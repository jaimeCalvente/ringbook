"""Times and dates: to the minute, in German, English and Spanish; never an exact time from a part of the day;
no bookings on holidays or closure dates."""
from datetime import datetime

import pytest
from pydantic import ValidationError

from ringbook.clock import times_said
from ringbook.evidence import Transcript, check_field, check_fields
from ringbook.profiles import Closure, Profile, PublicHolidays, load_profile

BERLIN = load_profile("appliance-repair-berlin")
SALON = load_profile("hair-salon-manchester")
CLINIC = load_profile("dental-clinic-valencia")
MONDAY = datetime.fromisoformat("2026-11-23T09:14:00+01:00")  # Monday 23 November 2026


def result(profile, value, quote, when=MONDAY):
    transcript = Transcript([{"start": 0, "end": 1, "speaker": "caller", "text": quote}])
    return check_field(profile.field("appointment"), {"value": value, "quote": quote}, transcript, profile, when,
                       None)


def accepted(profile, value, quote, when=MONDAY):
    outcome = result(profile, value, quote, when)
    assert outcome.status == "accepted", f"{quote!r} -> {value}: {outcome.reason}"


def rejected(profile, value, quote, reason, when=MONDAY):
    outcome = result(profile, value, quote, when)
    assert outcome.status == "rejected", f"{quote!r} -> {value} was accepted"
    assert reason in outcome.reason, outcome.reason


# German (Berlin, Wednesday 25 November 2026) -------------------------------------------------------

@pytest.mark.parametrize(("time", "quote"), [
    ("09:30", "Mittwoch um halb zehn."),
    ("10:15", "Mittwoch um viertel nach zehn."),
    ("09:45", "Mittwoch um viertel vor zehn."),
    ("09:45", "Mittwoch um dreiviertel zehn."),
    ("09:10", "Mittwoch um zehn nach neun."),
    ("09:25", "Mittwoch um fünf vor halb zehn."),
    ("09:35", "Mittwoch um fünf nach halb zehn."),
    ("14:30", "Mittwoch um 14:30 Uhr."),
    ("14:30", "Mittwoch um 14.30 Uhr."),
    ("14:30", "Mittwoch um 14 Uhr 30."),
    ("10:30", "Mittwoch um zehn Uhr dreißig."),
    ("10:00", "Mittwoch um 10 Uhr."),
    ("10:00", "Mittwoch um zehn."),
])
def test_german_clock_times_are_read_to_the_minute(time, quote):
    accepted(BERLIN, f"2026-11-25 {time}", quote)


@pytest.mark.parametrize(("time", "quote"), [
    ("10:45", "Mittwoch um zehn."),  # minutes the caller never said
    ("10:00", "Mittwoch um halb zehn."),
    ("09:00", "Mittwoch um halb zehn."),
    ("09:30", "Mittwoch um zehn."),
    ("10:30", "Mittwoch um viertel nach zehn."),
    ("10:10", "Mittwoch um zehn nach neun."),  # the 10 in "zehn nach neun" is minutes, not the hour
    ("14:00", "Mittwoch um 14:30 Uhr."),
])
def test_german_times_with_invented_minutes_are_rejected(time, quote):
    rejected(BERLIN, f"2026-11-25 {time}", quote, "time")


@pytest.mark.parametrize("time", ["09:15", "09:45"])
def test_viertel_zehn_is_ambiguous_and_goes_to_staff(time):
    rejected(BERLIN, f"2026-11-25 {time}", "Mittwoch um viertel zehn.", "ambiguous")


@pytest.mark.parametrize("quote", ["Mittwoch morgens.", "Mittwoch am Vormittag.", "Mittwochvormittag."])
def test_a_part_of_day_never_becomes_an_exact_german_time(quote):
    rejected(BERLIN, "2026-11-25 09:00", quote, "part of the day")
    rejected(BERLIN, "2026-11-25 08:00-08:30", quote, "two hours or more")
    accepted(BERLIN, "2026-11-25 08:00-12:00", quote)  # a window is fine
    accepted(BERLIN, "2026-11-25", quote)  # or no time at all: the date alone


def test_german_parts_of_day_have_their_own_windows():
    accepted(BERLIN, "2026-11-25 14:00-17:00", "Mittwoch nachmittags.")
    rejected(BERLIN, "2026-11-25 14:00", "Mittwoch nachmittags.", "part of the day")
    rejected(BERLIN, "2026-11-25 09:00-12:00", "Mittwoch nachmittags.", "inside it")
    rejected(BERLIN, "2026-11-25 09:00-13:30", "Mittwoch morgens.", "inside it")


def test_a_part_of_day_with_a_stated_hour_still_needs_the_minutes():
    accepted(BERLIN, "2026-11-25 10:00", "Mittwochvormittag um zehn.")
    rejected(BERLIN, "2026-11-25 10:45", "Mittwochvormittag um zehn.", "part of the day")


# English (Manchester, Thursday 26 November 2026) ---------------------------------------------------

@pytest.mark.parametrize(("time", "quote"), [
    ("10:15", "Thursday at quarter past ten."),
    ("09:45", "Thursday at quarter to ten."),
    ("10:30", "Thursday at half past ten."),
    ("10:30", "Thursday at half ten."),
    ("10:30", "Thursday at ten thirty."),
    ("09:40", "Thursday at twenty to ten."),
    ("09:25", "Thursday at twenty five past nine."),
    ("10:00", "Thursday at ten o'clock."),
    ("17:30", "Thursday at half five."),
    ("17:00", "Thursday at 5pm."),
    ("17:30", "Thursday at 5:30 pm."),
    ("14:15", "Thursday at 2.15."),
])
def test_english_clock_times_are_read_to_the_minute(time, quote):
    accepted(SALON, f"2026-11-26 {time}", quote)


@pytest.mark.parametrize(("time", "quote"), [
    ("10:30", "Thursday at ten."),
    ("10:00", "Thursday at quarter past ten."),
    ("10:45", "Thursday at quarter to ten."),
    ("10:00", "Thursday at ten past nine."),
    ("09:30", "Thursday at ten thirty."),
])
def test_english_times_with_invented_minutes_are_rejected(time, quote):
    rejected(SALON, f"2026-11-26 {time}", quote, "time")


@pytest.mark.parametrize("quote", ["Thursday in the morning.", "Thursday morning.", "Thursday morning if possible."])
def test_a_part_of_day_never_becomes_an_exact_english_time(quote):
    rejected(SALON, "2026-11-26 10:00", quote, "part of the day")
    rejected(SALON, "2026-11-26 09:00-10:00", quote, "two hours or more")
    accepted(SALON, "2026-11-26 09:00-12:00", quote)


# Spanish (Valencia, Tuesday 24 November 2026) ------------------------------------------------------

@pytest.mark.parametrize(("time", "quote"), [
    ("10:30", "El martes a las diez y media."),
    ("10:15", "El martes a las diez y cuarto."),
    ("09:45", "El martes a las diez menos cuarto."),
    ("10:10", "El martes a las diez y diez."),
    ("10:50", "El martes a las once menos diez."),
    ("10:00", "El martes a las diez en punto."),
    ("10:30", "El martes a las 10:30."),
    ("13:30", "El martes a la una y media."),
    ("10:00", "El martes a las diez."),
])
def test_spanish_clock_times_are_read_to_the_minute(time, quote):
    accepted(CLINIC, f"2026-11-24 {time}", quote)


@pytest.mark.parametrize(("time", "quote"), [
    ("10:30", "El martes a las diez."),
    ("10:00", "El martes a las diez y media."),
    ("10:00", "El martes a las diez y cuarto."),
    ("10:15", "El martes a las diez menos cuarto."),
])
def test_spanish_times_with_invented_minutes_are_rejected(time, quote):
    rejected(CLINIC, f"2026-11-24 {time}", quote, "time")


def test_a_part_of_day_never_becomes_an_exact_spanish_time():
    quote = "El martes por la mañana."
    rejected(CLINIC, "2026-11-24 10:00", quote, "part of the day")
    rejected(CLINIC, "2026-11-24 10:00-11:00", quote, "two hours or more")
    accepted(CLINIC, "2026-11-24 10:00-13:00", quote)
    accepted(CLINIC, "2026-11-24 16:00-18:00", "El martes por la tarde.")
    rejected(CLINIC, "2026-11-24 16:00-19:00", "El martes por la tarde.", "inside it")


def test_the_clock_reader_reports_what_it_understood():
    def minutes(quote):
        found, _ = times_said(quote)
        return sorted((m // 60, m % 60) for m in found)

    assert minutes("zehn nach neun") == [(9, 10)]  # one reading, not 10:00 and 9:00
    assert minutes("zwischen acht und zwölf") == [(0, 0), (8, 0)]
    assert times_said("viertel zehn") == (set(), True)
    assert times_said("sometime next week") == (set(), False)


# Holidays and closure dates ------------------------------------------------------------------------

def test_a_booking_on_a_public_holiday_is_rejected_with_the_reason():
    when = datetime.fromisoformat("2026-12-21T09:00:00+01:00")  # Monday
    rejected(BERLIN, "2026-12-24 10:00", "Donnerstag um zehn.", "closed on that date (Heiligabend)", when)
    accepted(BERLIN, "2026-12-17 10:00", "Donnerstag um zehn.", datetime.fromisoformat("2026-12-14T09:00:00+01:00"))
    rejected(SALON, "2026-12-25 10:00", "Friday at ten.", "closed on that date (Christmas Day)", when)
    rejected(CLINIC, "2026-12-08 10:00", "El martes a las diez.", "Inmaculada",
             datetime.fromisoformat("2026-12-03T09:00:00+01:00"))


def test_a_run_of_closure_days_covers_every_day_in_it():
    when = datetime.fromisoformat("2027-03-15T09:00:00+01:00")
    rejected(CLINIC, "2027-03-18 10:00", "El jueves a las diez.", "Fallas", when)
    accepted(CLINIC, "2027-03-11 10:00", "El jueves a las diez.", datetime.fromisoformat("2027-03-08T09:00:00+01:00"))


def test_a_booking_on_a_closure_date_goes_to_staff_with_a_reason():
    when = datetime.fromisoformat("2026-12-21T09:00:00+01:00")
    quote = "Donnerstag um zehn."
    transcript = Transcript([{"start": 0, "end": 1, "speaker": "caller", "text": quote}])
    proposals = {"appointment": {"value": "2026-12-24 10:00", "quote": quote}}
    results, reasons, _ = check_fields(BERLIN, proposals, transcript, when, None)
    assert results["appointment"].status == "rejected"
    assert any("Appointment rejected: the business is closed on that date (Heiligabend)" in r for r in reasons)


def test_closures_are_validated():
    assert Closure(date="2026-12-24").covers(datetime(2026, 12, 24).date())
    with pytest.raises(ValidationError, match="either date, or start and end"):
        Closure()
    with pytest.raises(ValidationError, match="either date, or start and end"):
        Closure(date="2026-12-24", start="2026-12-24", end="2026-12-25")
    with pytest.raises(ValidationError, match="end on or after start"):
        Closure(start="2026-12-26", end="2026-12-24")
    data = BERLIN.model_dump()
    data["closures"] = [{"date": "tomorrow"}]
    with pytest.raises(ValidationError):
        Profile.model_validate(data)
    assert BERLIN.closed_on(datetime(2026, 12, 25).date()) == "Erster Weihnachtstag"
    assert BERLIN.closed_on(datetime(2026, 12, 23).date()) is None


# Public holidays are computed ------------------------------------------------------------------------

GOOD_FRIDAY = datetime(2027, 3, 26).date()


@pytest.mark.parametrize(("profile", "quote", "when", "name"), [
    (CLINIC, "El viernes a las diez.", "2027-03-22T09:00:00+01:00", "Viernes Santo"),
    (BERLIN, "Freitag um zehn.", "2027-03-22T09:00:00+01:00", "Karfreitag"),
    (SALON, "Friday at ten.", "2027-03-22T09:00:00+00:00", "Good Friday"),
])
def test_good_friday_2027_is_closed_in_spain_valencia_germany_berlin_and_england(profile, quote, when, name):
    assert profile.closed_on(GOOD_FRIDAY) == name
    rejected(profile, "2027-03-26 10:00", quote, f"closed on that date ({name})", datetime.fromisoformat(when))


def test_the_valencia_calendar_has_the_holidays_that_were_once_missing():
    easter_monday, san_vicente = datetime(2027, 3, 29).date(), datetime(2027, 1, 22).date()
    assert CLINIC.closed_on(easter_monday) == "Lunes de Pascua"
    # A Valencia city holiday the package lacks: it is a closure in the profile, not a public holiday.
    assert CLINIC.public_holidays.country == "ES" and CLINIC.public_holidays.subdiv == "VC"
    assert CLINIC.closed_on(san_vicente) == "San Vicente Mártir (Valencia city)"
    rejected(CLINIC, "2027-01-22 10:00", "El viernes a las diez.", "San Vicente",
             datetime.fromisoformat("2027-01-18T09:00:00+01:00"))


def test_the_berlin_only_holiday_is_closed_in_berlin_and_open_in_hamburg():
    womens_day = datetime(2027, 3, 8).date()  # Frauentag: a public holiday in Berlin only
    when = datetime.fromisoformat("2027-03-03T09:00:00+01:00")
    hamburg = BERLIN.model_copy(update={"public_holidays": PublicHolidays(country="DE", subdiv="HH")})
    assert BERLIN.closed_on(womens_day) == "Frauentag"
    assert hamburg.closed_on(womens_day) is None
    rejected(BERLIN, "2027-03-08 10:00", "Montag um zehn.", "closed on that date (Frauentag)", when)
    accepted(hamburg, "2027-03-08 10:00", "Montag um zehn.", when)
    assert load_profile("law-firm-hamburg").closed_on(womens_day) is None


def test_holidays_are_computed_for_any_year_not_listed_by_hand():
    assert BERLIN.closed_on(datetime(2031, 10, 3).date()) == "Tag der Deutschen Einheit"
    assert CLINIC.closed_on(datetime(2030, 4, 19).date()) == "Viernes Santo"  # Easter moves every year
    assert SALON.closed_on(datetime(2026, 12, 28).date()) == "Boxing Day (observed)"


def test_a_closure_overrides_the_package_name_and_unknown_calendars_are_refused():
    custom = BERLIN.model_copy(update={"closures": [Closure(date="2027-03-08", reason="Betriebsausflug")]})
    assert custom.closed_on(datetime(2027, 3, 8).date()) == "Betriebsausflug"
    with pytest.raises(ValidationError, match="no calendar"):
        PublicHolidays(country="DE", subdiv="XX")
    with pytest.raises(ValidationError, match="no calendar"):
        PublicHolidays(country="ZZ")


# A bare date must not drop a time the caller said (found by kit-bench, rb-01 with qwen3.5:4b) ----------

@pytest.mark.parametrize(("profile", "quote"), [
    (BERLIN, "Donnerstag zwischen 8 und 12 Uhr"),
    (BERLIN, "Donnerstagvormittag zwischen acht und zwölf, das geht."),
    (SALON, "Thursday at half past ten"),
    (CLINIC, "el jueves a las diez y media"),
])
def test_a_date_without_the_time_that_was_said_is_rejected(profile, quote):
    rejected(profile, "2026-11-26", quote, "appointment has only a date")


@pytest.mark.parametrize(("profile", "quote"), [
    (BERLIN, "Donnerstag passt mir."),
    (SALON, "Thursday is fine."),
    (CLINIC, "El jueves me va bien."),
])
def test_a_date_alone_is_still_accepted_when_no_time_was_said(profile, quote):
    accepted(profile, "2026-11-26", quote)
