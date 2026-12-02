# Ringbook and the GDPR

A recorded business call is personal data twice over: the caller's voice, number and whatever they say about themselves, and the voice of the member of staff who answers. Ringbook is built so a small business can run it lawfully, but the software alone does not make a business compliant. The business decides why and how calls are recorded, writes the notices and signs the contracts.

This page is not legal advice. The templates at the end are starting points to go through with a lawyer or the business's data protection officer, not finished documents.

## How each principle maps to a feature

| GDPR principle (Article 5) | What Ringbook does |
| --- | --- |
| Lawfulness, fairness and transparency | Each profile sets a recording mode. `consent_first` (the default) only records after the caller agrees by key press (Twilio; a caller who does not agree is connected without recording and staff get an inbox note) or after staff ask and start the recording (on-site phone system). `announce` plays a notice in the caller's language before the call is put through. `off` records nothing. The notice text lives in the profile, next to the business's other settings, and the settings page shows it. Each Twilio call stores how the recording was justified ("announced at the start of the call" or "caller agreed by key press"). |
| Purpose limitation | Recordings are used to fill in a booking and to show staff what was said. Nothing is used for training models, and the fake and local providers send nothing anywhere. |
| Data minimisation | Spam rules run before any model sees a call. Calls classified as spam keep only time, length and number; audio, transcript and model output are deleted at once. Reschedules, cancellations and questions are not run through extraction, because no booking details are needed for them. Alerts by email or chat carry a reason and a link, never transcript text or the caller's number. |
| Accuracy | The model must quote the words behind every value and the code checks them, so a value the caller did not say cannot reach a booking. Staff can correct fields; their changes are stored as entered by staff, with their name. |
| Storage limitation | Each profile sets `audio_hours`, `transcript_days`, `record_days` and (for the built-in job board) `jobboard_days`. A background job deletes recordings, then transcripts together with the quotes taken from them, then the call records, then job board bookings whose appointment is older than `jobboard_days`. Names, numbers, addresses, booking details and notes on the job board are encrypted like the call data, and SQLite `secure_delete` overwrites deleted content. It runs every hour and from the command line (`uv run python -m ringbook.retention`). Bookings in an external destination are the business's own records and follow its own retention. |
| Integrity and confidentiality | Audio files, transcripts, extracted details, model summaries and caller numbers are encrypted at rest with Fernet keys from the environment. Staff sign in with their own accounts and roles (`staff` and `admin`); sessions are signed cookies, revoked on sign-out, with CSRF tokens and a strict content security policy. Telephony webhooks are signed (Twilio's signature, HMAC-SHA256 for uploads). Phone numbers are masked in application logs and in the call list until someone chooses to show them. |
| Accountability | The audit log records who signed in, viewed a transcript, played a recording, showed phone numbers, changed a field, booked or dismissed a call, exported or deleted data, and every retention run. Audit entries hold call ids, field names and counts, never transcript text or numbers. |

## Rights of the people who call

- **Access and portability (Articles 15 and 20).** Settings, Privacy requests, Export as JSON gives everything held for one phone number: calls, transcripts, extracted details, summaries, the call history and the job board customer with bookings and notes. Recordings can be included. Calls are found both by caller ID and by a phone number the caller gave during the call. The export is written to the audit log.
- **Erasure (Article 17).** Delete removes every call for the number, with its recording, transcript, alerts and delivery records. The audit entry keeps a keyed hash of the number, so the deletion can be shown later without keeping the number. Job board bookings stay unless **Also delete job board bookings** is ticked: they are the business's own records of work agreed, which it may need for invoices, guarantees or tax, and which it may have a legal duty to keep. When no such reason applies, tick the box.
- **Objection and restriction.** A caller who does not want to be recorded does not press 1 (`consent_first`): the call still connects, nothing is recorded and the inbox shows that the caller objected. Under `announce` they would have to say so at the start, which Ringbook cannot detect, so the profiles no longer use `announce`. Staff can dismiss a call so it is not processed further, and delete it.

## Encryption and key rotation

`RINGBOOK_ENCRYPTION_KEYS` holds one or more Fernet keys separated by commas. New data is encrypted with the first; the others are only used to read. To rotate:

1. Create a key with `uv run python -m ringbook.crypto new-key`.
2. Put it first in `RINGBOOK_ENCRYPTION_KEYS`, keeping the old key after it, and restart.
3. Run `uv run python -m ringbook.crypto rotate`, which re-encrypts every stored value and audio file with the new key.
4. Remove the old key and restart.

Outside demo mode Ringbook refuses to start unless `RINGBOOK_ENCRYPTION_KEYS`, `RINGBOOK_HASH_KEY` and a `RINGBOOK_SECRET` of at least 32 characters come from the environment, and it never writes a key into the data folder. `uv run python -m ringbook.crypto generate-keys` prints a fresh set once. Demo mode without keys uses published demo keys, which is fine for fictional data only. `RINGBOOK_HASH_KEY` keys the hashes used to find a number's records and in audit entries; set it once and never change it, or old records can no longer be found by number.

Backups (see [operations.md](operations.md)) are encrypted and kept 30 days, so deleted recordings and transcripts can survive in them for that long; repeat erasure requests after a restore.

## Where call data goes

| Component | Sees | Notes |
| --- | --- | --- |
| Ringbook (the business's server) | Everything | Encrypted at rest; retention applies. |
| Twilio, if used | Caller number, audio while the call runs, the recording until Ringbook downloads and deletes it | Use an account in the Ireland region and Twilio's data processing addendum. Set `RINGBOOK_TWILIO_DELETE_RECORDINGS=1` (the default). |
| On-site phone system, if used | Audio, caller number | The recording is deleted from the upload folder once Ringbook has it. |
| Local models (Ollama, faster-whisper) | Audio and transcript, on the same machine or network | No data leaves the business's network. `local_only` enforces this. |
| Cloud models, if used | Audio (transcription) or transcript text (classification and extraction) | Use an EU endpoint with a processing agreement, list its host in `allowlist` mode, and check the provider does not keep or train on the data. |
| Email and chat alerts, if used | The business name, the reason and a link | No transcript text or numbers. |
| Webhook destination, if used | The checked booking details and a short summary | The receiving system is the business's own; it needs its own retention. |

## Special cases

- **Health data.** A dental clinic's calls can reveal health information (Article 9). The example profile records only after consent, keeps recordings for 24 hours and transcripts for 7 days, and runs models locally.
- **Professional secrecy.** Lawyers, doctors and therapists are bound by professional secrecy (in Germany §203 StGB). Every service provider that can see call content then needs a written confidentiality obligation as well as a processing agreement. Running models locally avoids most of that question. The law firm profile never books from calls and keeps recordings for 24 hours.
- **Staff are recorded too.** Employees must be told how their calls are recorded and used. In Germany a works council has a say in technical systems that can monitor staff (§87(1) no. 6 BetrVG), so agree a works agreement before switching recording on. Ringbook does not score or rate staff.
- **EU AI Act.** No AI talks to callers and nothing is decided about a person by a model alone: models only propose, code checks, and staff handle everything unclear. It is not a high-risk system as such, but say in the caller notice and in internal documentation that calls are processed with AI assistance.

## Templates

These are templates to fill in and review with a lawyer. Square brackets mark what to replace.

### Record of processing activities (Article 30)

| Item | Entry |
| --- | --- |
| Controller | [Business name, address, contact; data protection officer if appointed] |
| Purpose | Recording incoming business calls to record bookings and requests correctly and to follow up calls staff could not complete. |
| Legal basis | [Article 6(1)(b) for booking requests; Article 6(1)(f) legitimate interest in correct records, or Article 6(1)(a) consent where the caller pressed 1; Article 9(2)(a) or (h) for health data] |
| People concerned | Callers (customers, prospective customers, patients, other callers); employees who answer calls. |
| Data | Phone number, voice recording, transcript, name, address, appointment details, details given about the request; for employees, voice and name. |
| Recipients | [Telephony provider; model provider if cloud; booking system; email provider] |
| Transfers outside the EU | [None / describe and give the safeguard] |
| Retention | Recordings [72] hours, transcripts [30] days, call records [180] days, bookings per [the business's retention policy]. |
| Security | Encryption at rest, access by named accounts with roles, audit log, signed telephony webhooks, masked numbers in logs. |

### DPIA outline (Article 35)

Recording calls systematically, possibly with health data or employee monitoring, usually calls for a data protection impact assessment. Cover at least:

1. Description: what is recorded, by which systems, for what, for how long (use the table above and the "Where call data goes" table).
2. Necessity and proportionality: why recordings are needed, why the retention periods are as short as they are, why local or EU models were chosen.
3. Risks for callers and staff: disclosure of recordings, wrong bookings from model mistakes, monitoring of staff, health or confidential information.
4. Measures: recording modes and notices, encryption, retention, roles and audit log, evidence checks with staff review, works agreement.
5. Residual risk and sign-off: [who decided, when, review date].

### Processors and what each one sees

| Processor | Role | What it sees | Agreement |
| --- | --- | --- | --- |
| [Hosting provider] | Runs Ringbook | Encrypted data at rest; everything in memory while processing | [DPA reference] |
| [Twilio Ireland] | Telephony and recording | Caller number, call audio, recording until deleted | [DPA reference] |
| [Cloud model provider, if any] | Transcription and/or text analysis | Audio or transcript of each call | [DPA reference, no-training clause] |
| [Email provider] | Staff alerts | Business name, reason, link | [DPA reference] |

### Caller notice

Short version for the recording announcement (already in the example profiles), and a fuller version for the website and to read out on request.

**Deutsch**

> Wir zeichnen Anrufe auf, damit wir Ihren Auftrag richtig erfassen. Die Aufnahme wird mit Unterstützung von Software, die auf unseren eigenen Rechnern läuft, in Text umgewandelt; daraus übernehmen wir Ihren Termin und Ihre Angaben. Aufnahmen löschen wir nach [72 Stunden], Gesprächsprotokolle nach [30 Tagen]. Wenn Sie nicht aufgezeichnet werden möchten, sagen Sie es zu Beginn des Gesprächs. Sie können Auskunft über Ihre Daten und deren Löschung verlangen: [Kontakt]. Weitere Informationen: [Link zur Datenschutzerklärung].

**Español**

> Grabamos las llamadas para registrar correctamente su cita. La grabación se transcribe con ayuda de un programa que funciona en nuestros propios equipos y de ahí tomamos su cita y sus datos. Borramos las grabaciones a las [24 horas] y las transcripciones a los [7 días]. Solo grabamos si usted lo acepta al principio de la llamada. Puede pedir acceso a sus datos o su supresión en [contacto]. Más información: [enlace a la política de privacidad].

**English**

> We record calls so we get your booking right. The recording is turned into text with the help of software that runs on our own computers, and we take your appointment and details from it. We delete recordings after [48 hours] and transcripts after [14 days]. If you would rather not be recorded, tell us when we answer. You can ask for a copy of your data or for it to be deleted: [contact]. More information: [link to privacy notice].
