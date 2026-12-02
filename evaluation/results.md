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
### Fake provider (recorded model answers), 2026-12-02

| Measure | Result |
| --- | --- |
| Call type accuracy | 15/15 (100%) |
| Outcome accuracy (booked, needs staff, ignored) | 16/16 (100%) |
| Field accuracy (accepted value matches the label) | 45/45 (100%) |
| Bookings created that should not have been | 0 |
| Bookings missed (sent to staff instead) | 0 |
| Duplicate customers created | 0 |
| Needs-staff rate | 9/16 (56%) |
| Booking precision (bookings made that were right) | 5/5 (100%) |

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
| valencia-01-complete-appointment | booked | booked | new_appointment | new_appointment | 4/4 | 0.2 | - |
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

<!-- run:fake:de -->
### Fake provider (recorded model answers), de set, 2026-12-02

| Measure | Result |
| --- | --- |
| Call type accuracy | 35/35 (100%) |
| Outcome accuracy (booked, needs staff, ignored) | 36/36 (100%) |
| Field accuracy (accepted value matches the label) | 96/96 (100%) |
| Bookings created that should not have been | 0 |
| Bookings missed (sent to staff instead) | 0 |
| Duplicate customers created | 0 |
| Needs-staff rate | 17/36 (47%) |
| Booking precision (bookings made that were right) | 17/17 (100%) |
| Language detected correctly | 34/34 (100%) |
| Mixed-language calls recognised | 2/2 (100%) |
| Calls wrongly marked as mixed | 0 |

| Sample call | Expected | Got | Expected type | Got type | Fields | Seconds | Reasons given to staff |
| --- | --- | --- | --- | --- | --- | --- | --- |
| de-01-complete-booking-1 | booked | booked | new_booking | new_booking | 6/6 | 0.1 | - |
| de-02-complete-booking-2 | booked | booked | new_booking | new_booking | 6/6 | 0.1 | - |
| de-03-complete-booking-3 | booked | booked | new_booking | new_booking | 6/6 | 0.1 | - |
| de-04-complete-booking-4 | booked | booked | new_booking | new_booking | 6/6 | 0.1 | - |
| de-05-complete-booking-5 | booked | booked | new_booking | new_booking | 6/6 | 0.1 | - |
| de-06-complete-booking-6 | booked | booked | new_booking | new_booking | 6/6 | 0.1 | - |
| de-07-complete-booking-7 | booked | booked | new_booking | new_booking | 6/6 | 0.1 | - |
| de-08-complete-booking-8 | booked | booked | new_booking | new_booking | 6/6 | 0.1 | - |
| de-09-repeat-customer-1 | booked | booked | new_booking | new_booking | 6/6 | 0.1 | - |
| de-10-repeat-customer-2 | booked | booked | new_booking | new_booking | 6/6 | 0.1 | - |
| de-11-caller-hedges | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Booking not explicitly confirmed: the caller's answer holds back |
| de-12-no-confirmation-from-the-model | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Booking not explicitly confirmed on the call |
| de-13-hedge-with-a-confirmation | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Booking not explicitly confirmed: the caller's answer holds back |
| de-14-required-value-missing-1 | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Address missing |
| de-15-required-value-missing-2 | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Address missing |
| de-16-invented-value | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Address rejected: the quoted words are not in the transcript |
| de-17-invented-time | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: the time does not match the time said in the quote (minutes included) |
| de-18-part-of-day-as-exact-time-1 | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: only a part of the day was said, not a time; book a window or ask the caller |
| de-19-part-of-day-as-exact-time-2 | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: only a part of the day was said, not a time; book a window or ask the caller |
| de-20-part-of-day-as-a-window | booked | booked | new_booking | new_booking | 6/6 | 0.1 | - |
| de-21-closed-on-that-date-1 | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: the business is closed on that date (Heiligabend) |
| de-22-closed-on-that-date-2 | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: the business is closed on that date (Frauentag) |
| de-23-minutes-never-said | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: the time does not match the time said in the quote (minutes included) |
| de-24-two-days-named | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: more than one day was named |
| de-25-closed-weekday | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: the business is closed on that day |
| de-26-outside-opening-hours | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: the time is outside opening hours |
| de-27-not-a-booking-1 | needs_staff | needs_staff | reschedule | reschedule | 0/0 | 0.0 | Reschedule call, for staff to handle (no booking made) |
| de-28-not-a-booking-2 | needs_staff | needs_staff | existing_job | existing_job | 0/0 | 0.0 | Existing job call, for staff to handle (no booking made) |
| de-29-sales-call | ignored | ignored | spam | spam | 0/0 | 0.0 | Classified as spam |
| de-30-hang-up | ignored | ignored | - | - | 0/0 | 0.0 | Shorter than 8 seconds |
| de-31-dialect-booking-1 | booked | booked | new_booking | new_booking | 5/5 | 0.1 | - |
| de-32-dialect-booking-2 | booked | booked | new_booking | new_booking | 5/5 | 0.1 | - |
| de-33-code-switching-1 | booked | booked | new_booking | new_booking | 5/5 | 0.1 | - |
| de-34-code-switching-2 | booked | booked | new_booking | new_booking | 5/5 | 0.1 | - |
| de-35-caller-speaks-en-1 | booked | booked | new_booking | new_booking | 5/5 | 0.1 | - |
| de-36-caller-speaks-en-2 | booked | booked | new_booking | new_booking | 5/5 | 0.1 | - |
<!-- /run:fake:de -->

<!-- run:fake:en -->
### Fake provider (recorded model answers), en set, 2026-12-02

| Measure | Result |
| --- | --- |
| Call type accuracy | 35/35 (100%) |
| Outcome accuracy (booked, needs staff, ignored) | 36/36 (100%) |
| Field accuracy (accepted value matches the label) | 68/68 (100%) |
| Bookings created that should not have been | 0 |
| Bookings missed (sent to staff instead) | 0 |
| Duplicate customers created | 0 |
| Needs-staff rate | 17/36 (47%) |
| Booking precision (bookings made that were right) | 17/17 (100%) |
| Language detected correctly | 34/34 (100%) |
| Mixed-language calls recognised | 2/2 (100%) |
| Calls wrongly marked as mixed | 0 |

| Sample call | Expected | Got | Expected type | Got type | Fields | Seconds | Reasons given to staff |
| --- | --- | --- | --- | --- | --- | --- | --- |
| en-01-complete-booking-1 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-02-complete-booking-2 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-03-complete-booking-3 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-04-complete-booking-4 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-05-complete-booking-5 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-06-complete-booking-6 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-07-complete-booking-7 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-08-complete-booking-8 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-09-repeat-customer-1 | booked | booked | new_booking | new_booking | 4/4 | 0.3 | - |
| en-10-repeat-customer-2 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-11-caller-hedges | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Booking not explicitly confirmed: the caller's answer holds back |
| en-12-no-confirmation-from-the-model | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Booking not explicitly confirmed on the call |
| en-13-hedge-with-a-confirmation | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Booking not explicitly confirmed: the caller's answer holds back |
| en-14-required-value-missing-1 | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Service missing |
| en-15-required-value-missing-2 | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Service missing |
| en-16-invented-value | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Phone rejected: the quoted words are not in the transcript |
| en-17-invented-time | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: the time does not match the time said in the quote (minutes included) |
| en-18-part-of-day-as-exact-time-1 | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: only a part of the day was said, not a time; book a window or ask the caller |
| en-19-part-of-day-as-exact-time-2 | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: only a part of the day was said, not a time; book a window or ask the caller |
| en-20-part-of-day-as-a-window | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-21-closed-on-that-date-1 | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: the business is closed on that date (Christmas Day) |
| en-22-closed-on-that-date-2 | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: the business is closed on that date (Good Friday) |
| en-23-minutes-never-said | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: the time does not match the time said in the quote (minutes included) |
| en-24-two-days-named | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: more than one day was named |
| en-25-closed-weekday | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: the business is closed on that day |
| en-26-outside-opening-hours | needs_staff | needs_staff | new_booking | new_booking | 0/0 | 0.1 | Appointment rejected: the time is outside opening hours |
| en-27-not-a-booking-1 | needs_staff | needs_staff | reschedule | reschedule | 0/0 | 0.0 | Reschedule call, for staff to handle (no booking made) |
| en-28-not-a-booking-2 | needs_staff | needs_staff | cancellation | cancellation | 0/0 | 0.1 | Cancellation call, for staff to handle (no booking made) |
| en-29-sales-call | ignored | ignored | spam | spam | 0/0 | 0.1 | Classified as spam |
| en-30-hang-up | ignored | ignored | - | - | 0/0 | 0.0 | Shorter than 5 seconds |
| en-31-dialect-booking-1 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-32-dialect-booking-2 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-33-code-switching-1 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-34-code-switching-2 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-35-caller-speaks-de-1 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
| en-36-caller-speaks-de-2 | booked | booked | new_booking | new_booking | 4/4 | 0.1 | - |
<!-- /run:fake:en -->

<!-- run:fake:es -->
### Fake provider (recorded model answers), es set, 2026-12-02

| Measure | Result |
| --- | --- |
| Call type accuracy | 35/35 (100%) |
| Outcome accuracy (booked, needs staff, ignored) | 36/36 (100%) |
| Field accuracy (accepted value matches the label) | 68/68 (100%) |
| Bookings created that should not have been | 0 |
| Bookings missed (sent to staff instead) | 0 |
| Duplicate customers created | 0 |
| Needs-staff rate | 17/36 (47%) |
| Booking precision (bookings made that were right) | 17/17 (100%) |
| Language detected correctly | 34/34 (100%) |
| Mixed-language calls recognised | 2/2 (100%) |
| Calls wrongly marked as mixed | 0 |

| Sample call | Expected | Got | Expected type | Got type | Fields | Seconds | Reasons given to staff |
| --- | --- | --- | --- | --- | --- | --- | --- |
| es-01-complete-booking-1 | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| es-02-complete-booking-2 | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| es-03-complete-booking-3 | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| es-04-complete-booking-4 | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| es-05-complete-booking-5 | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| es-06-complete-booking-6 | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| es-07-complete-booking-7 | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| es-08-complete-booking-8 | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| es-09-repeat-customer-1 | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| es-10-repeat-customer-2 | booked | booked | new_appointment | new_appointment | 4/4 | 0.2 | - |
| es-11-caller-hedges | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Booking not explicitly confirmed: the caller's answer holds back |
| es-12-no-confirmation-from-the-model | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Booking not explicitly confirmed on the call |
| es-13-hedge-with-a-confirmation | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Booking not explicitly confirmed: the caller's answer holds back |
| es-14-required-value-missing-1 | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Reason missing |
| es-15-required-value-missing-2 | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Reason missing |
| es-16-invented-value | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Name rejected: the quoted words are not in the transcript |
| es-17-invented-time | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Appointment rejected: the time is outside opening hours |
| es-18-part-of-day-as-exact-time-1 | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Appointment rejected: the time is outside opening hours |
| es-19-part-of-day-as-exact-time-2 | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Appointment rejected: the time is outside opening hours |
| es-20-part-of-day-as-a-window | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| es-21-closed-on-that-date-1 | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Appointment rejected: the business is closed on that date (Inmaculada Concepción) |
| es-22-closed-on-that-date-2 | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Appointment rejected: the business is closed on that date (San Vicente Mártir (Valencia city)) |
| es-23-minutes-never-said | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Appointment rejected: the time does not match the time said in the quote (minutes included) |
| es-24-two-days-named | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Appointment rejected: more than one day was named |
| es-25-closed-weekday | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Appointment rejected: the business is closed on that day |
| es-26-outside-opening-hours | needs_staff | needs_staff | new_appointment | new_appointment | 0/0 | 0.1 | Appointment rejected: the time is outside opening hours |
| es-27-not-a-booking-1 | needs_staff | needs_staff | reschedule | reschedule | 0/0 | 0.0 | Reschedule call, for staff to handle (no booking made) |
| es-28-not-a-booking-2 | needs_staff | needs_staff | treatment_question | treatment_question | 0/0 | 0.0 | Treatment question call, for staff to handle (no booking made) |
| es-29-sales-call | ignored | ignored | spam | spam | 0/0 | 0.0 | Classified as spam |
| es-30-hang-up | ignored | ignored | - | - | 0/0 | 0.0 | Shorter than 6 seconds |
| es-31-dialect-booking-1 | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| es-32-dialect-booking-2 | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| es-33-code-switching-1 | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| es-34-code-switching-2 | booked | booked | new_appointment | new_appointment | 4/4 | 0.2 | - |
| es-35-caller-speaks-en-1 | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
| es-36-caller-speaks-en-2 | booked | booked | new_appointment | new_appointment | 4/4 | 0.1 | - |
<!-- /run:fake:es -->
