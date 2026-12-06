# Data processing agreement (Art. 28 GDPR), template

**DRAFT for review by a lawyer.** Facts only. Open questions are marked [OPEN].

## 1. Parties

- Controller: [Business, legal form, address, representative] [OPEN]
- Processor: [operator of the Ringbook service, legal form, address] [OPEN: which company operates the service for the business]
- Data protection contacts of both parties [OPEN]

## 2. Subject matter and duration

The processor runs Ringbook for the controller: it receives recordings of the controller's business phone calls, turns them into text, sorts them by type, takes booking details from them, checks those details against the words said, and creates bookings or puts the call in the controller's staff inbox. The agreement lasts as long as the service is provided [OPEN: term and notice].

## 3. Nature and purpose of the processing

- Receiving calls forwarded to a Twilio number, optionally recording them after the caller has agreed (key press), voicemail when nobody answers.
- Encrypted storage, transcription, classification, extraction of booking details, evidence checks, booking in the built-in job board or a webhook destination, alerts to staff (inbox, email, optionally SMS and chat), optional text messages to callers (off by default).
- Deletion by retention periods, and access and erasure for one phone number.

## 4. Types of personal data and data subjects

- Callers: phone number, voice, transcript, name, address, appointment, details given about the request, language of the call. For the dental profile also health data (Art. 9 GDPR), see the data protection impact assessment.
- The controller's employees who answer: their voice and what they say, name where spoken.
- Staff users of Ringbook: name, user name, password hash, role, language, audit log entries.

## 5. Instructions

The controller instructs the processor through the business profile (recording mode, retention periods, model routing, destination of bookings) and the server's settings. The settings page shows what is in force. Further instructions in writing [OPEN: contact and form].

## 6. Confidentiality

Persons who process the data are bound to confidentiality [OPEN: undertaking]. For professional secrecy (§203 StGB, lawyers and doctors) see the DPIA, section on special categories.

## 7. Security

The technical and organisational measures are in `03-tom.md` (generated from the software and the profiles) and are part of this agreement. Measures that the software cannot know are marked [OPEN] there.

## 8. Sub-processors

The sub-processors are listed in `02-subprocessors.md`. [OPEN: general authorisation with notice of changes, or specific authorisation; notice period]. The processor imposes the same obligations on each sub-processor.

## 9. Support for data subject rights

Ringbook exports everything held for one phone number as JSON and deletes it on request (Settings, Privacy), see `08-dsar-procedure.md`. The processor forwards requests it receives to the controller without delay [OPEN: period].

## 10. Support with Art. 32 to 36

The processor supports security, breach notification, impact assessments and consultation of the authority. Breach notification to the controller: [OPEN: deadline in hours].

## 11. Deletion and return

Data is deleted by the retention periods in the profile (see the table in `03-tom.md`). Backups are kept for the backup retention period and carry deleted data until then. At the end of the agreement the controller can export its data; the processor deletes the rest [OPEN: period; treatment of backups].

## 12. Evidence and audits

The audit log and the settings page show who looked at what and what is in force. The controller may audit the processor [OPEN: notice, frequency, costs].

## 13. Transfers to third countries

Processing takes place in the EU (hosting [OPEN: provider and country]; Twilio account in the Ireland region). A speech or language model host is used only where the profile's `allowlist` names it (see `02-subprocessors.md`) [OPEN: country of each such host and the transfer basis, if outside the EU/EEA].

## 14. Liability and costs

[OPEN]
