from datetime import datetime

import pytest

from ringbook.evidence import Transcript, check_confirmation, check_field, check_fields
from ringbook.profiles import load_profile

BERLIN = load_profile("appliance-repair-berlin")
SALON = load_profile("hair-salon-manchester")
CLINIC = load_profile("dental-clinic-valencia")
# Monday 23 November 2026, 09:14 in Berlin.
MONDAY = datetime.fromisoformat("2026-11-23T09:14:00+01:00")


def transcript(*lines):
    return Transcript([{"start": i, "end": i + 1, "speaker": s, "text": t} for i, (s, t) in enumerate(lines)])


def check(profile, name, value, quote, lines, caller=None, when=MONDAY):
    return check_field(profile.field(name), {"value": value, "quote": quote}, transcript(*lines), profile, when,
                       caller)


def test_an_invented_address_is_rejected_even_with_a_plausible_quote():
    lines = [("caller", "In Friedrichshain, in der Boxhagener Straße. Die Hausnummer schreibe ich Ihnen noch.")]
    result = check(BERLIN, "address", "Boxhagener Straße 88", "in der Boxhagener Straße 88", lines)
    assert result.status == "rejected"
    assert result.value is None
    assert "not in the transcript" in result.reason


def test_a_value_must_agree_with_its_own_quote():
    lines = [("caller", "Ich wohne in der Boxhagener Straße.")]
    result = check(BERLIN, "address", "Boxhagener Straße 88", "in der Boxhagener Straße", lines)
    assert result.status == "rejected"
    assert "not in the quote" in result.reason


def test_quotes_are_matched_ignoring_case_and_punctuation_but_not_spelling():
    lines = [("caller", "Kastanienallee 41, 10435 Berlin, im dritten Stock.")]
    assert check(BERLIN, "address", "Kastanienallee 41, 10435 Berlin", "kastanienallee 41 10435 berlin",
                 lines).status == "accepted"
    assert check(BERLIN, "address", "Kastanienalee 41", "Kastanienalee 41", lines).status == "rejected"
    # Whole words only: "an" does not match inside "Kastanienallee".
    assert not transcript(*lines).has("an")


def test_a_name_said_in_two_places_can_be_quoted_in_parts():
    lines = [("caller", "Hallo, Neumann."), ("staff", "Ihr Vorname noch?"), ("caller", "Julia.")]
    assert check(BERLIN, "name", "Julia Neumann", "Neumann ... Julia.", lines).status == "accepted"
    assert check(BERLIN, "name", "Julia Neumann", "Neumann ... Jutta.", lines).status == "rejected"


def test_missing_phone_falls_back_to_caller_id_and_says_so():
    result = check(BERLIN, "phone", None, None, [("caller", "Sie haben ja meine Nummer.")], caller="+4915199990311")
    assert (result.status, result.value, result.source) == ("accepted", "+4915199990311", "caller_id")


def test_a_spoken_phone_number_must_match_the_quote():
    lines = [("caller", "Am besten mobil unter 0176 9999 0528.")]
    assert check(BERLIN, "phone", "0176 9999 0528", "mobil unter 0176 9999 0528", lines).value == "+4917699990528"
    assert check(BERLIN, "phone", "0176 9999 0582", "mobil unter 0176 9999 0528", lines).status == "rejected"


def test_money_and_choices_are_checked_against_the_quote():
    lines = [("staff", "Die Anfahrt kostet 59 Euro."), ("caller", "Unsere Spülmaschine piept.")]
    assert check(BERLIN, "callout_fee", "59", "Die Anfahrt kostet 59 Euro.", lines).value == "59.00 EUR"
    assert check(BERLIN, "callout_fee", "69", "Die Anfahrt kostet 59 Euro.", lines).status == "rejected"
    assert check(BERLIN, "appliance", "dishwasher", "Unsere Spülmaschine piept.", lines).value == "dishwasher"
    assert check(BERLIN, "appliance", "fridge", "Unsere Spülmaschine piept.", lines).status == "rejected"
    assert check(BERLIN, "appliance", "toaster", "Unsere Spülmaschine piept.", lines).status == "rejected"


@pytest.mark.parametrize(("value", "quote", "accepted"), [
    ("2026-11-25 08:00-12:00", "Mittwochvormittag zwischen acht und zwölf, das geht.", True),
    ("2026-11-25", "Mittwoch passt.", True),
    ("2026-11-24 10:00", "Dann morgen um zehn.", True),
    ("2026-11-25 10:00", "Dann morgen um zehn.", False),  # tomorrow is the 24th
    ("2026-11-26", "Mittwoch passt.", False),  # the 26th is a Thursday
    ("2026-12-02", "Mittwoch passt.", False),  # a bare weekday means the coming one
    ("2026-12-02", "Nächsten Mittwoch passt.", True),
    ("2026-11-29", "Sonntag passt.", False),  # closed on Sundays
    ("2026-11-25 19:00", "Mittwoch um sieben.", False),  # after closing time
    ("2026-11-25 09:30", "Mittwoch um halb zehn.", True),
    ("2026-11-25 11:00", "Mittwoch um zehn.", False),  # the hour was not said
    ("2026-11-25 10:00", "Mittwoch irgendwann.", False),  # no time in the quote
    ("2026-11-25 08:00-12:00", "Mittwochvormittag.", True),  # inside the morning
    ("2026-11-25 14:00", "Mittwochvormittag.", False),
    ("2026-11-23 08:00", "Heute um acht.", False),  # already past
    ("2026-11-24", "Dienstag oder Mittwoch.", False),  # two days named
    ("2026-12-03 10:00", "Am 3. Dezember um zehn.", True),
    ("2026-12-04 10:00", "Am 3. Dezember um zehn.", False),
    ("2026-11-25", "Irgendwann nächste Woche.", False),  # no day named
    ("25.11.2026", "Mittwoch passt.", False),  # wrong format
])
def test_dates_are_checked_against_what_was_said(value, quote, accepted):
    result = check(BERLIN, "appointment", value, quote, [("caller", quote)])
    assert (result.status == "accepted") is accepted, result.reason


def test_dates_in_spanish_and_english():
    tuesday = datetime.fromisoformat("2026-11-24T16:20:00+01:00")
    quote = "Mañana a las diez, sí, perfecto."
    assert check(CLINIC, "appointment", "2026-11-25 10:00", quote, [("caller", quote)], when=tuesday).status \
        == "accepted"
    quote = "el martes o el miércoles por la mañana"
    result = check(CLINIC, "appointment", "2026-11-24 09:30", quote, [("caller", quote)])
    assert result.reason == "more than one day was named"
    quote = "Thursday at half five would be perfect."
    assert check(SALON, "appointment", "2026-11-26 17:30", quote, [("caller", quote)]).status == "accepted"
    assert check(SALON, "appointment", "2026-11-26 05:30", quote, [("caller", quote)]).status == "rejected"


def test_confirmation_needs_both_sides_in_their_own_words():
    lines = transcript(("staff", "Dann trage ich Sie für Mittwoch ein."), ("caller", "Ja, das passt mir gut."))
    good = {"caller_quote": "Ja, das passt mir gut.", "staff_quote": "Dann trage ich Sie für Mittwoch ein."}
    assert check_confirmation(lines, good) is None
    assert "not explicitly confirmed" in check_confirmation(lines, None)
    invented = {**good, "caller_quote": "Ja, Mittwoch ist fest."}
    assert "not in the transcript" in check_confirmation(lines, invented)
    # The staff member's words cannot stand in for the caller's agreement.
    swapped = {"caller_quote": good["staff_quote"], "staff_quote": good["caller_quote"]}
    assert check_confirmation(lines, swapped) is not None


def test_unlabelled_speakers_still_need_two_separate_turns():
    lines = Transcript([{"speaker": "unknown", "text": "Donnerstag um 14 Uhr, ja, das machen wir so."},
                        {"speaker": "unknown", "text": "Gut, dann ist das fest eingetragen."}])
    assert check_confirmation(lines, {"caller_quote": "Donnerstag um 14 Uhr, ja, das machen wir so.",
                                      "staff_quote": "Gut, dann ist das fest eingetragen."}) is None
    assert check_confirmation(lines, {"caller_quote": "Gut, dann ist das fest eingetragen.",
                                      "staff_quote": "Gut, dann ist das fest eingetragen."}) is not None


def test_check_fields_lists_every_problem_without_personal_data():
    lines = transcript(("caller", "Hoffmann hier."), ("caller", "Freitag passt."))
    proposals = {"name": {"value": "Hoffmann", "quote": "Hoffmann hier."},
                 "address": {"value": "Kastanienallee 41", "quote": "Kastanienallee 41"},
                 "appointment": {"value": "2026-11-27", "quote": "Freitag passt."}}
    results, problems, notes = check_fields(BERLIN, proposals, lines, MONDAY, "+4915199990311")
    assert results["name"].status == "accepted"
    assert results["phone"].source == "caller_id"
    assert problems == ["Address rejected: the quoted words are not in the transcript", "Appliance missing"]
    assert not any("Kastanienallee" in p or "Hoffmann" in p for p in problems)
    assert notes == []


def test_a_failed_optional_value_is_left_blank_with_a_note_instead_of_blocking():
    lines = transcript(("caller", "Hoffmann hier. Die Waschmaschine pumpt nicht ab."), ("caller", "Freitag passt."))
    proposals = {"name": {"value": "Hoffmann", "quote": "Hoffmann hier."},
                 "address": {"value": "Kastanienallee 41", "quote": "Kastanienallee 41"},
                 "fault": {"value": "Laugenpumpe defekt", "quote": "Die Waschmaschine pumpt nicht ab."}}
    results, problems, notes = check_fields(BERLIN, proposals, lines, MONDAY, None)
    assert results["fault"].status == "rejected" and results["fault"].value is None
    assert notes == ["Fault not verified, left blank (the value contains words that are not in the quote)"]
    assert "Address rejected: the quoted words are not in the transcript" in problems
    assert not any(p.startswith("Fault") for p in problems)


def test_a_short_quote_cannot_hide_a_second_day_said_in_the_same_turn():
    line = "Pues el martes o el miércoles por la mañana, me da igual."
    result = check(CLINIC, "appointment", "2026-11-24", "el martes", [("caller", line)])
    assert result.reason == "more than one day was named"


def test_an_address_needs_a_house_number():
    line = "In Friedrichshain, in der Boxhagener Straße."
    result = check(BERLIN, "address", "Boxhagener Straße, Friedrichshain", line, [("caller", line)])
    assert result.reason == "no house number"


def test_a_confirmation_quote_cannot_cut_off_the_callers_reservation():
    lines = transcript(("staff", "I can do Saturday at quarter past nine with Jess."),
                       ("caller", "Quarter past nine. Let me check with my wife first, and I'll call you back."))
    confirmation = {"caller_quote": "Quarter past nine.", "staff_quote": "I can do Saturday at quarter past nine"}
    assert check_confirmation(lines, confirmation) == "Booking not explicitly confirmed: the caller's answer holds back"
