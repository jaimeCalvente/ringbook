# Data protection impact assessment (Art. 35 GDPR)

**DRAFT for review by a lawyer.** Facts only. Open questions are marked [OPEN]. Subject: recording of business phone calls with automated extraction of booking details (Ringbook).

## 1. Description of the processing

**Flow.** The business forwards calls to a Twilio number. Twilio plays an automated message asking the caller to press 1 to be recorded. A caller who presses 1 is connected to the staff phones with a two-channel recording (caller on one channel, staff on the other); anyone else is connected without recording and staff get an inbox note that the caller declined. If nobody answers, the caller hears an automated voicemail prompt and can leave a message, and staff always get a callback item. After the call Ringbook downloads the recording, deletes it at Twilio, encrypts it, transcribes each channel, detects the language, classifies the call, takes booking details (name, phone, appointment, service, and so on) with the words they come from, checks each value against the transcript in code, and then either creates a booking (only if every required value is confirmed by both sides on the call) or puts the call in the staff inbox with the reason. Staff see, correct and book from the inbox.

**Data.** Phone number, voice, transcript, name, address, appointment, details about the request, language, summary (in three languages), alert and delivery logs, audit log. Employees answering: voice and words. See `01-avv.md`, section 4.

**Purposes.** Recording bookings and requests correctly; not losing missed calls; evidence for what was agreed. No profiling, no scoring of callers or staff, no advertising.

**Retention.** Per profile (table in `03-tom.md`): recordings in hours, transcripts in days, call records in days, job board in days after the appointment. Backups 30 days by default.

**Recipients and processors.** `02-subprocessors.md`. Under `local_only` routing no call data leaves the server.

## 2. Necessity and proportionality

| Question | Facts |
| --- | --- |
| Legal basis for recording | Consent given by key press after an automated notice (Art. 6(1)(a)); [OPEN: whether Art. 6(1)(b) or (f) can carry the transcript and booking data without the recording, and how each profile should justify it] |
| Transparency | The automated message names the business and says the call is recorded and why; further information (controller, purposes, retention, rights) is in the privacy text, `07-website-privacy.md` [OPEN: whether the first layer needs more] |
| Data minimisation | A value is accepted only if its quoted words are in the transcript; spam and very short calls are deleted at once; alerts carry no transcript text or number |
| Accuracy | Evidence checks in code; a booking needs both sides' agreement; staff correct values by hand and the change is recorded |
| Storage limitation | Short, profile-specific periods, run hourly; backups 30 days [OPEN: whether 30 days is acceptable for recordings already deleted] |
| Data subject rights | Export and deletion by phone number in the staff desk (`08-dsar-procedure.md`); a caller can refuse recording and still be served |
| Processors | Agreement template `01-avv.md`; sub-processors `02-subprocessors.md` |

## 3. Risks and measures

Likelihood and severity: [OPEN: to be assessed by the controller with the data protection officer].

| Risk | Measures in the software | Remaining question |
| --- | --- | --- |
| Unauthorised access to recordings, transcripts, numbers | Encryption at rest, roles, lockout, audit log, TLS (`03-tom.md`) | [OPEN] access rights of the hosting provider's administrators |
| Recording without agreement | Recording starts only after the key press; a refusal is honoured and noted; staff cannot start a recording | [OPEN] a caller who stays silent is treated as not agreeing |
| Wrong booking from a misheard or invented value | Checks in code, two-sided confirmation, anything doubtful goes to staff; evaluation sets with no false booking | [OPEN] acceptable error rate for a pilot |
| Employees' conversations recorded | Information sheet `06-staff-information.md`; no scoring or rating of staff | [OPEN] works agreement, consent or other basis for employees |
| Over-long retention | Hourly deletion by profile; secure delete | [OPEN] backups |
| Transfer to a model provider | `local_only` by default; named hosts only under `allowlist` | [OPEN] country and basis per host |
| Text messages or voicemail prompts that mislead | Every automated text says it is automated; SMS to callers is off by default | [OPEN] wording and basis for SMS |
| Loss of data or service | Persistent steps, nightly backup, restore drill | [OPEN] recovery time |

## 4. Result

Residual risk and the decision on prior consultation (Art. 36): [OPEN]. Reviewed by [OPEN], date [OPEN].

## 5. Special categories: health data (dental clinic profile)

**Facts.** The Valencia profile is for a dental clinic. Calls can reveal health information (pain, treatment, a relative's condition). The profile records only after consent by key press; keeps recordings 24 hours, transcripts 7 days and call records 90 days (see `03-tom.md`); routes models `local_only`; and puts every treatment question (`treatment_question`) in the staff inbox instead of answering it. A booking stores a reason from a fixed list (check-up, cleaning, pain, orthodontics) and free notes the caller gave.

**Open questions for the lawyer.**
- Art. 9 GDPR: is consent by key press "explicit consent" (Art. 9(2)(a)), or does Art. 9(2)(h) with Art. 9(3) apply to booking and care? [OPEN]
- Germany, if a German practice used the dental profile: §203 StGB (breach of private secrets) applies to doctors, dentists and lawyers; service providers who take part in the work need to be bound to secrecy (§203(3) and (4)). What does the processor undertaking need to say? [OPEN]. The same applies to the Hamburg law firm profile (lawyers, §203 StGB, professional secrecy).
- Spain: LOPDGDD (Ley Orgánica 3/2018) and the rules on patient records (Ley 41/2002); is a DPIA mandatory here, and which records must the clinic keep? [OPEN]
- Are call recordings of patients to be treated as part of the clinical record? [OPEN]
- Should the dental profile record at all, or only keep the booking? [OPEN]
