# Real-audio test kit (the M10 pilot gate)

This kit is for the test run that comes **after** the build: 50 to 100 consented real calls per pilot business, in German, English and Spanish, to see whether Ringbook is safe to let take real customers' calls. Nothing here is legal advice; the consent forms are drafts for a lawyer, like the rest of `docs/legal/`.

## What is in the kit

| File | What it is |
| --- | --- |
| `scripts/<profile>/<lang>.md` | One script per business and language (12 files): 12 scenarios with what the caller does and says, what must appear in Ringbook and what to record. **Generated** by `uv run python -m ringbook.testkit --write` from the profile, so opening hours, example services and wording follow the profile |
| `consent-form-de.md`, `-en.md`, `-es.md` | Consent form for test callers (draft for a lawyer) |
| `results-sheet.csv` | One row per test call |
| `uv run python -m ringbook.testkit check docs/testing/results-sheet.csv` | Validates the sheet and reports the gate per language |

## The 12 scenarios

`booking`, `reschedule`, `cancel`, `question` (question only), `spam`, `wrong_number`, `objects_to_recording`, `out_of_hours`, `holiday`, `noisy_line`, `voicemail_no_answer` and `mixed_language`. Try every scenario in every language the business serves, several times with different people, voices and phones. A business that does not book from calls (the law firm) expects every call in the inbox.

## Before the first call

1. Run the checks: `uv run python -m ringbook.check` (same environment as the service). Nothing may FAIL. Look at every WARN. The holiday line lists the next public holidays for the profile: compare them with the real calendar.
2. The real number is forwarded to Twilio and the Twilio voice URL is set (the check prints the URL). Two staff phones are ready to ring; one person per call answers the business phone.
3. The staff desk has an admin user and the people who read the inbox, each with their language.
4. A backup has run and a **restore drill** has been done on the production server (`docs/operations.md`). The gate needs it.
5. Every test caller has read and signed the consent form in their language (keep the forms). A call without a signed form is invalid and cannot count (the sheet has a column for it).
6. Tell the answering staff that these calls are recorded; their consent or the works agreement must be in place (`docs/legal/*/06-staff-information.md`).

## Running a call

1. Pick a scenario and a language; follow the script. Use real phones and, for `noisy_line`, a really noisy place.
2. For `voicemail_no_answer` nobody picks up; for `objects_to_recording` the caller does not press 1.
3. Right after the call, look at the staff desk: the inbox, the call's detail page (transcript, extracted details, the language shown) and Bookings. Do not correct anything in the desk before you have written down what Ringbook did on its own.
4. Add one row to `results-sheet.csv`. Never edit a recording or a result afterwards; add a note instead.

## The results sheet

Columns (all required except notes): `call_id` (the id of the call in the desk, or `voicemail-01` style), `date` (YYYY-MM-DD), `business` (profile id), `caller_language` (`de`, `en`, `es`), `scenario`, `consent_form` (`yes`), `expected_outcome` (from the script: `booked`, `inbox`, `ignored` or `booked_or_inbox`), `actual_outcome` (`booked`, `inbox`, `ignored` or `nothing`), `recording_made` (`yes`/`no`), `appears_in_inbox` (`yes`, `no`, `na`), `objection_honoured` (`yes`, `no`, `na`), `extraction_correct` (`yes`, `no`, `na`: for booking scenarios, is every accepted value and the day and time right), `false_booking` (`yes`/`no`) and `notes`.

A **false booking** is a booking the caller did not ask for or with a wrong value, day or time. The checker works it out from the other columns and complains if `false_booking` disagrees, so a wrong "no" cannot slip through.

## The gate

`uv run python -m ringbook.testkit check docs/testing/results-sheet.csv --min-calls 50 --min-per-language 10 --data-dir <data folder>` prints, per language:

- **0 false bookings** (any value above 0 fails that language);
- **every missed call in the inbox**: all `voicemail_no_answer` rows have `appears_in_inbox` yes, and there is at least one;
- **every objection honoured**: all `objects_to_recording` rows have `recording_made` no and `objection_honoured` yes, and there is at least one;
- enough calls (the minimums above), the extraction accuracy as information (no threshold is fixed here: the agreed per-language threshold goes in the pilot agreement [OPEN]), and which scenarios have not been tried;
- with `--data-dir`, whether a restore drill is on record.

The pilot goes live only if the last line says `GATE: PASS` for the whole sheet **and** the lawyer's sign-off (`docs/legal/`) is in. Keep the sheet and the signed consent forms as the record.
