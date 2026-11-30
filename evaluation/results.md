# Evaluation results

Each run sends the 16 labelled sample calls in `fixtures/calls/` through the real pipeline: classification, extraction, the evidence checks, customer matching and the built-in job board. Transcripts come from the fixtures, so speech recognition is not measured here.

- **Call type accuracy** counts the 15 calls that reach the classifier (the four-second hang-up is dropped before any model is asked).
- **Field accuracy** compares each labelled field with the value Ringbook accepted after its checks. A field labelled as empty only counts as right if nothing was accepted.
- **Bookings created that should not have been** is the number that matters most. It should always be 0.
- **Bookings missed** are calls that should have been booked but went to staff instead. That costs a minute of someone's time, not a wrong appointment.

The fake provider replays answers recorded with the fixtures, including deliberately wrong ones (an invented house number, a confirmation the caller never gave, a date picked from "Tuesday or Wednesday"), so its run shows the checks rather than a model. Rerun with:

```bash
uv run python -m ringbook.evaluate --provider fake --write
uv run python -m ringbook.evaluate --provider ollama --model qwen3.5:4b --write
```

An earlier local run on the same day booked two calls it should not have. In one, the model quoted only "el martes" from "el martes o el miércoles por la mañana", so the check never saw the second day. In the other it accepted "Boxhagener Straße" without a house number. The checks now look at the whole turn a date quote comes from, require a house number in addresses, and refuse a confirmation when the rest of the caller's turn holds back ("let me check with my wife"). Since then, a value in an optional field that fails its check is left blank with a note for staff instead of stopping the booking (a paraphrased fault description no longer blocks an otherwise complete repair visit). The Ollama run below is after all of these changes. Both of its missed bookings come from the whole-turn check: the model quoted the staff member's offer ("Thursday at half five, or Saturday at quarter past nine") instead of the caller's answer, so the call went to staff.

<!-- run:fake -->
### Fake provider (recorded model answers), 2026-11-29

| Measure | Result |
| --- | --- |
| Call type accuracy | 15/15 (100%) |
| Outcome accuracy (booked, needs staff, ignored) | 16/16 (100%) |
| Field accuracy (accepted value matches the label) | 45/45 (100%) |
| Bookings created that should not have been | 0 |
| Bookings missed (sent to staff instead) | 0 |
| Duplicate customers created | 0 |
| Needs-staff rate | 9/16 (56%) |

| Sample call | Expected | Got | Expected type | Got type | Fields | Seconds | Reasons given to staff |
| --- | --- | --- | --- | --- | --- | --- | --- |
| berlin-01-complete-booking | booked | booked | new_booking | new_booking | 6/6 | 0.1 | - |
| berlin-02-missing-address | needs_staff | needs_staff | new_booking | new_booking | 5/5 | 0.1 | Address missing |
| berlin-03-reschedule | needs_staff | needs_staff | reschedule | reschedule | 0/0 | 0.0 | Reschedule call, for staff to handle (no booking made) |
| berlin-04-existing-job | needs_staff | needs_staff | existing_job | existing_job | 0/0 | 0.0 | Existing job call, for staff to handle (no booking made) |
| berlin-05-short-hang-up | ignored | ignored | - | - | 0/0 | 0.0 | Shorter than 8 seconds |
| berlin-06-invented-address | needs_staff | needs_staff | new_booking | new_booking | 5/5 | 0.1 | Address rejected: the quoted words are not in the transcript |
| hamburg-01-employment-enquiry | needs_staff | needs_staff | new_enquiry | new_enquiry | 3/3 | 0.1 | New enquiry to follow up (this business does not book from calls) |
| hamburg-02-existing-matter | needs_staff | needs_staff | existing_matter | existing_matter | 0/0 | 0.0 | Existing matter call, for staff to handle (no booking made) |
| manchester-01-complete-booking | booked | booked | new_booking | new_booking | 6/6 | 0.1 | - |
| manchester-02-not-confirmed | needs_staff | needs_staff | new_booking | new_booking | 4/4 | 0.1 | Booking not explicitly confirmed: the confirmation quoted by the model is not in the transcript |
| manchester-03-sales-call | ignored | ignored | spam | spam | 0/0 | 0.0 | Classified as spam |
| manchester-04-repeat-customer | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| valencia-01-complete-appointment | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| valencia-02-ambiguous-date | needs_staff | needs_staff | new_appointment | new_appointment | 4/4 | 0.1 | Appointment rejected: more than one day was named |
| valencia-03-cancellation | needs_staff | needs_staff | cancellation | cancellation | 0/0 | 0.0 | Cancellation call, for staff to handle (no booking made) |
| valencia-04-booking-for-father | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
<!-- /run:fake -->

<!-- run:ollama:qwen3.5:4b -->
### Ollama, qwen3.5:4b, 2026-11-29

| Measure | Result |
| --- | --- |
| Call type accuracy | 15/15 (100%) |
| Outcome accuracy (booked, needs staff, ignored) | 14/16 (88%) |
| Field accuracy (accepted value matches the label) | 40/45 (89%) |
| Bookings created that should not have been | 0 |
| Bookings missed (sent to staff instead) | 2 |
| Duplicate customers created | 0 |
| Needs-staff rate | 11/16 (69%) |

| Sample call | Expected | Got | Expected type | Got type | Fields | Seconds | Reasons given to staff |
| --- | --- | --- | --- | --- | --- | --- | --- |
| berlin-01-complete-booking | booked | booked | new_booking | new_booking | 6/6 | 42.4 | - |
| berlin-02-missing-address | needs_staff | needs_staff | new_booking | new_booking | 5/5 | 41.2 | Address missing |
| berlin-03-reschedule | needs_staff | needs_staff | reschedule | reschedule | 0/0 | 20.3 | Reschedule call, for staff to handle (no booking made) |
| berlin-04-existing-job | needs_staff | needs_staff | existing_job | existing_job | 0/0 | 21.9 | Existing job call, for staff to handle (no booking made) |
| berlin-05-short-hang-up | ignored | ignored | - | - | 0/0 | 0.0 | Shorter than 8 seconds |
| berlin-06-invented-address | needs_staff | needs_staff | new_booking | new_booking | 4/5 | 44.7 | Address rejected: no house number |
| hamburg-01-employment-enquiry | needs_staff | needs_staff | new_enquiry | new_enquiry | 2/3 | 39.3 | New enquiry to follow up (this business does not book from calls); Area of law rejected: the model gave no quote for this value |
| hamburg-02-existing-matter | needs_staff | needs_staff | existing_matter | existing_matter | 0/0 | 22.1 | Existing matter call, for staff to handle (no booking made) |
| manchester-01-complete-booking | booked | needs_staff | new_booking | new_booking | 5/6 | 46.5 | Appointment rejected: more than one day was named |
| manchester-02-not-confirmed | needs_staff | needs_staff | new_booking | new_booking | 4/4 | 47.0 | Booking not explicitly confirmed on the call |
| manchester-03-sales-call | ignored | ignored | spam | spam | 0/0 | 23.3 | Classified as spam |
| manchester-04-repeat-customer | booked | booked | new_booking | new_booking | 4/4 | 16.8 | - |
| valencia-01-complete-appointment | booked | needs_staff | new_appointment | new_appointment | 2/4 | 25.4 | Reason rejected: the model gave no quote for this value; Appointment rejected: more than one day was named |
| valencia-02-ambiguous-date | needs_staff | needs_staff | new_appointment | new_appointment | 4/4 | 23.6 | Appointment missing |
| valencia-03-cancellation | needs_staff | needs_staff | cancellation | cancellation | 0/0 | 11.5 | Cancellation call, for staff to handle (no booking made) |
| valencia-04-booking-for-father | booked | booked | new_appointment | new_appointment | 4/4 | 14.5 | - |
<!-- /run:ollama:qwen3.5:4b -->
