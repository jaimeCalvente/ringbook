"""The real-audio test kit: generated scripts, consent forms and the results sheet with its gate."""
import csv
import json

import pytest

from ringbook import testkit
from ringbook.profiles import ROOT, all_profiles

TESTING = ROOT / "docs" / "testing"
PROFILES = all_profiles()


def test_the_scripts_are_what_the_profiles_render():
    assert testkit.main(["--check"]) == 0
    for profile in PROFILES.values():
        for lang in testkit.LANGS:
            assert testkit.path_for(profile.id, lang).read_text(encoding="utf-8") == testkit.render(profile, lang)


@pytest.mark.parametrize("lang", ["de", "en", "es"])
@pytest.mark.parametrize("profile", PROFILES.values(), ids=lambda p: p.id)
def test_every_script_covers_all_twelve_scenarios_and_names_the_businesss_own_facts(profile, lang):
    text = testkit.path_for(profile.id, lang).read_text(encoding="utf-8")
    for scenario in testkit.SCENARIOS:
        assert f"`{scenario}`" in text
    assert len(testkit.SCENARIOS) == 12 and profile.business_name in text
    assert f"consent-form-{lang}.md" in text
    for _, option in [(f.name, o) for f in profile.fields if f.type == "choice" for o in f.options[:1]]:
        assert option.labels[lang] in text
    first_hours = profile.hours_on(testkit.first_open_day(profile))[0]
    assert f"{first_hours[0].hour + 1}" in text


def test_the_scripts_expect_what_the_profile_does():
    berlin, law = PROFILES["appliance-repair-berlin"], PROFILES["law-firm-hamburg"]
    assert testkit.expected_for(berlin, "booking") == "booked" and testkit.expected_for(law, "booking") == "inbox"
    assert testkit.expected_for(law, "mixed_language") == "inbox" and testkit.expected_for(berlin, "spam") == "ignored"
    assert "Ignorada como spam" in testkit.render(berlin, "es") and "Ignored as spam" in testkit.render(berlin, "en")


@pytest.mark.parametrize("lang", ["de", "en", "es"])
def test_the_consent_forms_are_drafts_with_open_questions_and_a_signature_line(lang):
    text = (TESTING / f"consent-form-{lang}.md").read_text(encoding="utf-8")
    marker = {"de": "[OFFEN]", "en": "[OPEN]", "es": "[ABIERTO]"}[lang]
    draft = {"de": "ENTWURF", "en": "DRAFT", "es": "BORRADOR"}[lang]
    assert draft in text.splitlines()[2] and marker in text and "____" in text
    assert {"de": "Unterschrift", "en": "Signature", "es": "Firma"}[lang] in text


def test_the_committed_sheet_is_only_the_header_and_reports_no_pass():
    header, rows = testkit.read_sheet(TESTING / "results-sheet.csv")
    assert header == testkit.COLUMNS and rows == []
    assert testkit.main(["check", str(TESTING / "results-sheet.csv")]) == 1


def row(n, lang="de", scenario="booking", business=None, **changes):
    business = business or {"de": "appliance-repair-berlin", "en": "hair-salon-manchester",
                            "es": "dental-clinic-valencia"}[lang]
    expected = testkit.expected_for(PROFILES[business], scenario)
    values = {"call_id": f"{lang}-{n}", "date": "2026-12-14", "business": business, "caller_language": lang,
              "scenario": scenario, "consent_form": "yes", "expected_outcome": expected,
              "actual_outcome": {"booked": "booked", "booked_or_inbox": "booked", "inbox": "inbox", "ignored": "ignored"}[expected],
              "recording_made": "no" if scenario == "objects_to_recording" else "yes",
              "appears_in_inbox": "yes" if expected == "inbox" else "na", "objection_honoured": "na",
              "extraction_correct": "yes" if expected in {"booked", "booked_or_inbox"} else "na",
              "false_booking": "no", "notes": ""}
    if scenario == "objects_to_recording":
        values["objection_honoured"] = "yes"
    values.update(changes)
    return values


def full_sheet(per_language=18):
    rows = []
    for lang in testkit.LANGS:
        scenarios = list(testkit.SCENARIOS) + ["booking"] * (per_language - len(testkit.SCENARIOS))
        rows += [row(i, lang, s) for i, s in enumerate(scenarios)]
    return rows


def write(path, rows, header=None):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header or testkit.COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def result(rows, **options):
    return testkit.report(rows, testkit.COLUMNS, **options)


def test_a_clean_sheet_with_enough_calls_in_every_language_passes_the_gate():
    text, ok = result(full_sheet())
    assert ok and text.splitlines()[-1] == "GATE: PASS"
    for lang in testkit.LANGS:
        assert f"[{lang}] PASS: 18 calls" in text
    assert "false bookings: 0" in text and "objections honoured: 1 of 1" in text


def test_a_booking_nobody_asked_for_fails_that_language_only():
    rows = full_sheet()
    target = next(r for r in rows if r["caller_language"] == "en" and r["scenario"] == "question")
    target.update(actual_outcome="booked", appears_in_inbox="no", false_booking="yes")
    text, ok = result(rows)
    assert not ok and "[en] FAIL" in text and "[de] PASS" in text and "[es] PASS" in text
    assert f"false bookings: 1 ({target['call_id']})" in text


def test_a_booking_with_a_wrong_day_or_time_is_a_false_booking_too():
    rows = full_sheet()
    target = next(r for r in rows if r["caller_language"] == "es" and r["scenario"] == "booking")
    target.update(extraction_correct="no", false_booking="yes")
    text, ok = result(rows)
    assert not ok and "[es] FAIL" in text and "false bookings: 1" in text


def test_a_missed_call_that_is_not_in_the_inbox_fails_and_so_does_having_no_missed_call_test():
    rows = full_sheet()
    lost = next(r for r in rows if r["caller_language"] == "de" and r["scenario"] == "voicemail_no_answer")
    lost.update(appears_in_inbox="no", actual_outcome="nothing")
    text, ok = result(rows)
    assert not ok and "[de] FAIL" in text and f"not in the inbox: {lost['call_id']}" in text
    without = [r for r in full_sheet() if not (r["caller_language"] == "es" and r["scenario"] == "voicemail_no_answer")]
    text, ok = result(without)
    assert not ok and "no missed-call test yet" in text


def test_an_objection_that_was_recorded_or_not_honoured_fails():
    rows = full_sheet()
    broken = next(r for r in rows if r["caller_language"] == "en" and r["scenario"] == "objects_to_recording")
    broken.update(recording_made="yes", objection_honoured="no")
    text, ok = result(rows)
    assert not ok and f"not honoured: {broken['call_id']}" in text
    rows = full_sheet()
    next(r for r in rows if r["caller_language"] == "de" and r["scenario"] == "objects_to_recording").update(
        recording_made="yes")  # honoured says yes but a recording exists
    assert not result(rows)[1]


def test_too_few_calls_do_not_pass_even_when_everything_is_clean():
    text, ok = result(full_sheet(12), min_calls=50)
    assert not ok and "fewer than 50" in text
    text, ok = result(full_sheet(12), min_calls=30, min_per_language=15)
    assert not ok and "FAIL calls: 12 (at least 15 per language)" in text
    assert result(full_sheet(12), min_calls=30, min_per_language=12)[1]


def test_the_restore_drill_is_part_of_the_gate_when_asked_for():
    assert result(full_sheet(), drill="2026-12-01T10:00:00+00:00")[1]
    text, ok = result(full_sheet(), drill="")
    assert not ok and "NOT recorded" in text


def test_the_sheet_is_validated_before_it_is_believed():
    rows = full_sheet()
    rows[0]["consent_form"] = "no"
    rows[1]["date"] = "14.12.2026"
    rows[2]["scenario"] = "chat"
    rows[3]["call_id"] = rows[4]["call_id"]
    rows[5]["business"] = "pizza-place"
    rows[12]["expected_outcome"] = "inbox"  # a booking scenario at a business that books
    rows[7]["false_booking"] = "yes"  # says yes, but nothing in the row says a false booking
    rows[8].update(actual_outcome="booked", expected_outcome="inbox", scenario="reschedule", false_booking="no")
    text, ok = result(rows)
    assert not ok and text.startswith("INVALID SHEET")
    for part in ("no signed consent form", "date must be YYYY-MM-DD", "scenario must be one of", "appears twice",
                 "unknown business", "expected_outcome should be booked", "false_booking is yes but",
                 "false_booking is no but"):
        assert part in text, part


def test_wrong_columns_are_refused():
    text, ok = testkit.report([], ["call_id", "date"])
    assert not ok and "the columns must be exactly" in text


def test_the_command_reads_a_sheet_and_the_data_folders_drill_record(tmp_path, capsys):
    sheet = tmp_path / "sheet.csv"
    write(sheet, full_sheet())
    assert testkit.main(["check", str(sheet)]) == 0
    assert "GATE: PASS" in capsys.readouterr().out
    (tmp_path / "backup-status.json").write_text(json.dumps({"last_drill_at": "2026-12-01T10:00:00+00:00"}), encoding="utf-8")
    assert testkit.main(["check", str(sheet), "--data-dir", str(tmp_path)]) == 0
    assert "restore drill: recorded 2026-12-01" in capsys.readouterr().out
    assert testkit.main(["check", str(sheet), "--data-dir", str(tmp_path / "empty")]) == 1
    assert testkit.main(["check", str(sheet), "--min-calls", "100"]) == 1
