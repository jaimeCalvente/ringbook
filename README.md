# Ringbook

[![CI](https://github.com/jaimeCalvente/ringbook/actions/workflows/ci.yml/badge.svg)](https://github.com/jaimeCalvente/ringbook/actions/workflows/ci.yml)

![The staff desk: the call list on the left and a booked repair call on the right, with every detail next to the words it was heard in and the same words marked in the transcript](docs/screenshots/call-detail.png)

In a small service business the phone is still where most bookings happen, and most of the admin after a call is copying: who called, what is broken, where they live, which morning was agreed. Ringbook works on the recording after a person has taken the call. It transcribes it, works out what kind of call it was, and when a new appointment was clearly agreed it finds or creates the customer, creates the booking, adds a private note with a link back to the call and reads the booking back to check it. Reschedules, cancellations, questions about existing jobs and anything unclear go to a staff inbox with the reason.

It is built for European businesses, so it treats call recordings as the personal data they are: a recording notice or the caller's consent first, audio and transcripts encrypted at rest, retention periods that delete data on their own, export and deletion for a phone number, an audit log, and models that can run on the business's own hardware. One configuration file per business decides the call types, the details to collect and the rules, so the same code serves an appliance repairer in Berlin, a dental clinic in Valencia, a hair salon in Manchester and the intake line of a law firm in Hamburg. An optional service-line block makes the same code the after-hours and overflow line of a machine builder's service department: urgent calls go to the on-call engineer at once (see [Industrial service line](#industrial-service-line)).

All businesses, people, addresses and phone numbers in this repository are invented. UK numbers come from Ofcom's ranges for drama; the German and Spanish numbers are made up and use obviously patterned digits.

## What it does

- **Calls in.** A Twilio number (any existing line can forward to it, for example a Deutsche Telekom business line) answers with a recording notice or asks for consent, rings the staff phones and records both sides on separate channels. Ringbook checks Twilio's signature, downloads the recording and deletes it from Twilio, so the audio only lives in Ringbook. An on-site phone system (3CX, Starface, Asterisk, a CompanyFlex SIP trunk PBX) can instead upload recordings with an HMAC signature, or drop them in a watched folder.
- **One row per call, one step at a time.** Each call moves through stored, transcribed, classified, extracted and checked, and every step saves its result before the next one starts. A webhook delivered twice, a restart halfway or two workers at once never repeat a finished step, never create a second customer for the same number and never create a second booking.
- **The model proposes, the code decides.** The model has to quote the words behind every value, and Ringbook only accepts a value when those words are in the transcript and agree with it. A booking also needs a sentence from the caller and one from the staff member agreeing to it. See [below](#the-model-proposes-the-code-decides).
- **A staff desk.** Inbox and Calls are split views: the list on the left (J and K move through it), the call on the right. Each call opens with one line saying what blocks the booking or what happened, the booking details with a check mark or an amber field to fix, and the processing record: which models and hosts saw the call and when its recording and transcript will be deleted. Recordings play with a waveform drawn from the audio in the browser; calls without audio show who spoke when instead. The transcript opens on request, with every quoted value marked and numbered like its field, and opening it is logged. Bookings, a small overview, and admin pages for privacy requests and settings complete it.
- **Alerts without personal data.** The in-app inbox always, plus optional email and a Teams or Slack style webhook. Alerts carry the reason and a link, never transcript text or the caller's number.

| Inbox: a booking held because the address was not found in the call | Calls: the full log, numbers masked until shown |
| --- | --- |
| ![Inbox split view: four calls with their reasons, and the selected call with an amber banner, the address field to fill in and the transcript with marked quotes](docs/screenshots/inbox.png) | ![Calls split view: six calls with masked numbers and outcomes, and a call waiting for a missing address with the call timeline strip](docs/screenshots/calls.png) |

<img src="docs/screenshots/phone-inbox.png" width="300" align="right" alt="The inbox on a phone: a top bar with a menu, and the list of calls waiting for staff">

| Privacy: export or delete a caller's data, and the audit log |
| --- |
| ![Privacy page with a phone number entered for export or deletion, and the audit log of sign-ins, opened transcripts and an export](docs/screenshots/settings-privacy.png) |

On a phone the sidebar becomes a menu, the list and the call become two screens with a back button, and the booking details stack under the transcript. More screenshots: the [overview](docs/screenshots/overview.png) and the [job board](docs/screenshots/bookings.png).

<br clear="right">

## Run it

With Docker:

```bash
docker compose up --build
```

| Page | Address |
| --- | --- |
| Staff desk | <http://127.0.0.1:8160/> |
| Mailpit inbox with the staff alerts | <http://127.0.0.1:8161/> |

The demo runs with the fake model providers, which replay answers recorded with the sample calls, so it needs no model and no audio. Sign in as **Anke Kühn** (admin) or **Jonas Brandt** (staff) with the password **`ringbook-demo`**, then click the business name at the top of the sidebar and choose **Load sample calls**. The same menu switches between the five example businesses, each with its own sample calls. Sample calls are moved to the last few days when they are loaded, keeping their weekday and time. `docker compose down` keeps the data volume.

Without Docker, install [uv](https://docs.astral.sh/uv/) and run from the repository root. It sets up Python 3.14 and the dependencies on first run:

```bash
RINGBOOK_SEED=1 RINGBOOK_DEMO=1 uv run uvicorn ringbook.app:app_from_env --factory --host 127.0.0.1 --port 8160
```

On Windows PowerShell, set the variables first, for example `$env:RINGBOOK_DEMO = "1"`. Every setting is listed in [`.env.example`](.env.example); the app reads them from the environment and does not load `.env` files itself.

To use a local model instead of the recorded answers, start [Ollama](https://ollama.com/), pull `qwen3.5:4b` and set `RINGBOOK_LLM_PROVIDER=ollama` and `RINGBOOK_LLM_REASONING_EFFORT=none`. Local transcription needs the optional extra: `uv sync --extra local-speech`, then `RINGBOOK_STT_PROVIDER=faster_whisper`. Real calls then come in through Twilio or the upload endpoint; see [docs/telephony.md](docs/telephony.md).

Outside demo mode there are no demo accounts. Create real ones with `uv run python -m ringbook.users add <username> "<Full name>" --role admin`; `list`, `set-password`, `disable`, `enable` and `delete` manage them afterwards. A password change or disable signs that user out everywhere. The staff desk, its error messages and the alerts speak German, English or Spanish, per user (`--language`, or the switch in the sidebar); the texts are in [`locales/`](locales). Outside demo mode Ringbook needs keys from the environment (`uv run python -m ringbook.crypto generate-keys` prints a set), see [docs/operations.md](docs/operations.md).

## How it works

```mermaid
flowchart LR
    caller([Caller]) --> phone["Twilio number or<br/>on-site phone system"]

    subgraph app [Ringbook: one FastAPI process]
        pipe["Call pipeline<br/>one saved step at a time"]
        db[("SQLite<br/>audio and text encrypted")]
        checks{"Evidence<br/>checks"}
    end

    phone -->|signed recording| pipe
    pipe <-->|transcript, prompts| models["Local or EU models<br/>Ollama, Whisper, cloud API"]
    pipe -.-> db
    pipe --> checks
    checks -->|confirmed and complete| board[("Job board<br/>or signed webhook")]
    checks -->|anything unclear| inbox["Staff inbox<br/>and alerts"]
    staff([Staff]) --> inbox

    classDef actor fill:#e3ecf7,stroke:#3d6599,color:#1d2a3a
    classDef step  fill:#eef1f4,stroke:#6b7a8c,color:#1d2a3a
    classDef store fill:#e6f1ea,stroke:#4f7a5c,color:#1d2a3a
    classDef gate  fill:#fbefd9,stroke:#b07a2a,color:#3a2a10
    classDef ext   fill:#efe7f5,stroke:#7a5a92,color:#2b1f33
    class caller,staff actor
    class pipe,inbox step
    class db,board store
    class checks gate
    class phone,models ext
    style app fill:none,stroke:#8a958a,stroke-dasharray:4 3,color:#6b756b
```

Each call is one row in SQLite, unique on its source and the phone system's call id. The pipeline moves it forward one state at a time:

```mermaid
stateDiagram-v2
    direction LR
    state "Received" as received
    state "Stored" as stored
    state "Transcribed" as transcribed
    state "Classified" as classified
    state "Extracted" as extracted
    state "Checked" as checked
    state "Booked" as booked
    state "Needs staff" as staff
    state "Ignored" as ignored
    state "Failed" as failed

    [*] --> received: webhook or upload
    received --> stored: audio kept, encrypted
    received --> ignored: blocked or too short
    stored --> transcribed
    transcribed --> classified: booking or intake type
    transcribed --> ignored: spam
    transcribed --> staff: other call types
    classified --> extracted
    extracted --> checked: every check passed
    extracted --> staff: missing, rejected or unconfirmed
    checked --> booked: created and read back
    checked --> staff: conflict or mismatch
    staff --> booked: staff book
    transcribed --> failed: three failed attempts
    failed --> transcribed: staff retry

    classDef done fill:#e6f1ea,stroke:#4f7a5c,color:#1d2a3a
    classDef held fill:#fbefd9,stroke:#b07a2a,color:#3a2a10
    classDef bad fill:#f6e9e6,stroke:#a35a4a,color:#331b16
    classDef moving fill:#e3ecf7,stroke:#3d6599,color:#1d2a3a
    class booked done
    class staff held
    class failed,ignored bad
    class received,stored,transcribed,classified,extracted,checked moving
```

- **Saved steps.** Every step writes its result and the next state in one transaction, and only if the call is still in the state the step started from. A lease stops two workers running the same call. After a network failure the call waits two minutes, then four, and after three attempts it fails and staff are told; **Retry** picks it up where it stopped.
- **No duplicates, even after a crash.** Every write to the booking system carries an idempotency key built from the call id, and the customer and booking carry the call id as a marker. Before creating a booking, Ringbook looks for one with that marker, so a crash between "created" and "recorded as created" finds the first booking on the retry instead of making a second. Customers are matched by phone number in E.164 form, and the same name with a different number goes to staff rather than becoming a second customer.
- **Read back.** After creating the booking and the private note, Ringbook reads the booking back and compares it with what it sent. A mismatch goes to staff.
- **Spam stops early.** Blocked numbers and calls shorter than the profile's minimum are dropped before any model sees them. A call the classifier calls spam keeps only its time, length and number; its audio and transcript are deleted at once.

Bookings go to the built-in job board, or to any system that can answer a signed webhook. [`examples/n8n/`](examples/n8n) has an n8n workflow and [`examples/webhook-receiver/`](examples/webhook-receiver) a small receiver in plain Python, which the tests run against. The destination interface (`find_customer`, `create_customer`, `find_booking`, `create_booking`, `add_private_note`, `get_booking`) is documented in [`ringbook/destinations/__init__.py`](ringbook/destinations/__init__.py) as the place to add a CRM or field-service system such as HubSpot, Pipedrive, Jobber or Housecall Pro.

## The model proposes, the code decides

```mermaid
flowchart LR
    model(["Model answer<br/>value + quote"]) --> said{"Quote in the<br/>transcript?"}
    said -- no --> drop[Value rejected]
    said -- yes --> agrees{"Value agrees<br/>with quote and type?"}
    agrees -- no --> drop
    agrees -- yes --> keep[Value accepted]
    drop --> required{Required field?}
    required -- yes --> staff([Staff inbox<br/>with the reason])
    required -- no --> blank["Left blank<br/>note for staff"]
    keep --> confirmed{"Both sides agreed<br/>in their own words?"}
    blank --> confirmed
    confirmed -- no --> staff
    confirmed -- yes --> book([Booking])

    classDef actor fill:#e3ecf7,stroke:#3d6599,color:#1d2a3a
    classDef step  fill:#eef1f4,stroke:#6b7a8c,color:#1d2a3a
    classDef store fill:#e6f1ea,stroke:#4f7a5c,color:#1d2a3a
    classDef gate  fill:#fbefd9,stroke:#b07a2a,color:#3a2a10
    classDef bad   fill:#f6e9e6,stroke:#a35a4a,color:#331b16
    class model,staff actor
    class keep,blank step
    class book store
    class said,agrees,required,confirmed gate
    class drop bad
```

The model returns JSON against a schema, which is validated; one invalid answer gets one retry with the error, and a second sends the call to staff. Then the code checks every value:

- **The quote must be in the transcript**, compared after lower-casing and removing punctuation, as whole words and otherwise exact. A value said in two places ("Neumann" and later "Julia") can be quoted in pieces.
- **The value must agree with its quote.** Every word of a name or address must be in the quote, and an address needs a house number. A phone number must parse for the business's country and match the digits said. An amount must be the number in the quote. A choice must be one of the profile's options and the quote must mention it.
- **Dates are checked in the business's time zone from the call time.** The model gives an ISO date and the code checks it against the weekday named ("Mittwoch", "el jueves"), "tomorrow", "mañana", "übermorgen", a day and month, a time said in digits or words ("halb zehn", "half five", "a las cinco de la tarde") or a part of the day ("Vormittag"). The date must be in the future, on an open day and inside opening hours. If the turn the quote comes from names two days ("martes o miércoles"), the date is refused even when the model quotes only one of them.
- **Missing is missing.** A detail that was not said stays empty. The caller's number from the phone system can fill a missing phone field, marked as coming from caller ID.
- **A booking needs agreement from both sides**: one sentence said by the caller and one by the staff member, in separate turns of the transcript. If the rest of the caller's turn holds back ("let me check with my wife and I'll call you back"), it is not a booking.
- **Required and optional fields.** A required field that is missing or fails a check sends the call to staff with the reason. An optional field that fails is left blank and noted on the call and in the booking's private note ("Fault not verified, left blank"), without stopping the booking.

Staff can correct any field on the call page and book with the corrected values. Their changes are stored as entered by staff, with their name, and the audit log records which fields changed.

## Local models or EU cloud

Classification and extraction use one client for any OpenAI-compatible chat endpoint: Ollama on the same machine, vLLM, or an EU-hosted service such as Mistral or Azure OpenAI in an EU region. Transcription can be `faster_whisper` (local, optional extra), any OpenAI-compatible `/audio/transcriptions` endpoint, or the fake provider.

Two privacy modes are enforced in code before anything is sent:

- `local_only` accepts only loopback and private network addresses. A host name must resolve to nothing else, so a cloud API is refused even if it is configured.
- `allowlist` accepts exactly the listed host names, for an EU endpoint the business has a processing agreement with.

The profile and the environment can both set a mode; the stricter one wins. Settings shows the model in use and every host that receives call data.

The evaluation runs the 16 labelled sample calls through the real pipeline (transcripts come from the fixtures, so speech recognition is not measured):

| | Fake provider (recorded answers) | Ollama, `qwen3.5:4b`, local |
| --- | --- | --- |
| Call type accuracy | 15/15 | 15/15 |
| Outcome (booked, needs staff, ignored) | 16/16 | 14/16 |
| Accepted values matching the label | 45/45 | 40/45 |
| Bookings that should not have been made | 0 | 0 |
| Bookings missed (sent to staff instead) | 0 | 2 |
| Needs-staff rate | 9/16 | 11/16 |

The recorded answers include deliberately wrong ones (an invented house number, a confirmation the caller never gave, one date picked from two), so the fake run shows the checks rather than a model. An earlier run of the local model booked two calls it should not have; the checks that would have caught them were added, and [`evaluation/results.md`](evaluation/results.md) describes that run and lists every call's result. On the development machine the local model took 12 to 47 seconds per call.

```bash
uv run python -m ringbook.evaluate --provider fake
uv run python -m ringbook.evaluate --provider ollama --model qwen3.5:4b
```

Each language also has 48 synthetic calls in [`evaluation/sets/`](evaluation/sets), generated by [`evaluation/generate_sets.py`](evaluation/generate_sets.py). The first 36 are for a small business (German for the Berlin repair business, English for the Manchester salon, Spanish for the Valencia clinic): complete bookings in ten ways of saying a time, repeat customers, calls that must go to staff (not confirmed, missing or invented values, a part of the day made into an exact time, minutes never said, two days named, closed days, holidays, times outside opening hours), dialect, callers who switch language and callers who speak another language than the business. The last 12 are calls to the machine builder's service line in the same language: maintenance, a remote session and a spare-parts callback that book; a stopped line, a safety incident, a line stop the model takes for maintenance, a fault where nobody says whether production runs, an answer that fits no call type and a "nobody is hurt" negation that must all be escalated; a date the caller will confirm later, an invented serial number and a sales call. `--lang de|en|es` runs one set and reports per-language booking precision, false bookings, missed and unexpected escalations and how often the call's language was detected; CI runs all three and the fake provider must make 0 false bookings and miss 0 escalations in each. The recorded answers are written by the generator, so these runs test the checks, not a model.

```bash
uv run python -m ringbook.evaluate --provider fake --lang de
```

## Privacy and GDPR

Recording mode per business (`off`, `announce` with a notice in the caller's language, or `consent_first`), audio and transcripts encrypted with keys from the environment, retention that deletes recordings after hours and transcripts after days, export and deletion for a phone number, an audit log of who viewed or changed what, phone numbers masked in logs, and staff and admin roles. Running it for real customers: [docs/operations.md](docs/operations.md) (server setup, monitoring, onboarding a business, deploy and rollback, backups), the draft legal pack in [docs/legal/](docs/legal/README.md) (German, English, Spanish, for a lawyer to review) and the real-audio test kit and pilot gate in [docs/testing/](docs/testing/README.md). `uv run python -m ringbook.check` checks a setup before a restart. [docs/gdpr.md](docs/gdpr.md) maps each GDPR principle to a feature and has templates for the record of processing, a DPIA outline, the processor list and a caller notice in German, Spanish and English, to be reviewed with a lawyer.

Deleting a caller's data keeps their bookings on the job board unless **Also delete job board bookings** is ticked. Bookings are the business's own records, which it may have to keep for invoicing and tax; the call, transcript, recording and alerts always go.

## Telephony

[docs/telephony.md](docs/telephony.md) covers Twilio with call forwarding, uploads from an on-site phone system, and the Deutsche Telekom setups: a business line with a FRITZ!Box, a CompanyFlex SIP trunk with a PBX, the Magenta Business Voice API, Cloud PBX 2.0 and Microsoft Teams. It also covers German consent rules (§201 StGB) and the works council. [`examples/asterisk/`](examples/asterisk) has a dialplan and an upload script. It is a documented example, not a container in Compose: the upload script was run against a local Ringbook, but not on a live Asterisk.

## Business profiles

Everything that differs between businesses lives in a YAML file in [`profiles/`](profiles), validated when Ringbook starts: opening hours, recording mode and notice, call types with plain-language definitions, which call types may book, the fields to collect and their types, the destination, alerts, retention and spam rules. [docs/profiles.md](docs/profiles.md) explains how to write one.

| Profile | Business | Language | Books from calls |
| --- | --- | --- | --- |
| `appliance-repair-berlin` | Appliance repair, two vans | German | New repair visits |
| `dental-clinic-valencia` | Dental clinic, split opening hours | Spanish | New appointments, after consent to record |
| `hair-salon-manchester` | Hair salon, late night on Thursdays | English | New appointments |
| `law-firm-hamburg` | Employment and tenancy law intake | German | Never (`book_on: []`), every enquiry goes to a lawyer |
| `packaging-machines-bielefeld` | Service line of a packaging-machine builder, on-call at night | German, with English and Spanish customers | Maintenance visits, remote sessions and spare-parts callbacks; urgent calls are escalated, never booked |

A production deployment runs one profile. Demo mode lets an admin switch between them to show the same code serving all five.

## Industrial service line

The fifth profile is the after-hours and overflow line of a fictional machine builder's service department. It is the same product with an optional `service_line` block in the profile; a profile without the block behaves exactly as before. [docs/industrial-service-line.md](docs/industrial-service-line.md) is the design note.

- **Escalation, decided by code.** A call is escalated when the caller says one of the profile's urgent words (checked right after transcription, before any model, so it works when the model is down), when it is a safety incident or fits no call type, when an accepted value says production has stopped or there is a hazard, or when a fault call never established whether production runs. Escalation wins over booking: a line stop the model mistakes for planned maintenance is still escalated, not booked.
- **The on-call engineer is alerted by SMS and email**, in their language: a first alert as soon as urgent words are heard, then one with the accepted machine values (type, serial number, fault code, production status) and a link to the call. Never the caller's name, number or address.
- **"I'm on it" and a backup.** The call page has a button that records who took the escalation. If nobody has within 15 minutes (set per profile), the backup list gets the same alert, once.
- **The urgent key.** Optionally, callers hear "if production has stopped or safety is at risk, press 9", which rings the on-call phone straight away and marks the call as escalated even if nobody answers. Outside opening hours the call rings the on-call numbers anyway.
- **A service ticket in two universal forms**, because Ringbook does not know the customer's ticketing or ERP system: a signed `ticket.upsert` webhook with a new revision at each outcome and when someone takes the call (failed deliveries are retried), and an email. [`examples/webhook-receiver`](examples/webhook-receiver) accepts it. Adapters to specific systems come later.
- **Serial numbers, customer numbers and fault codes** use a new `identifier` field type: the value must be exactly the letters and digits the caller said, with an optional pattern such as `HV\d{6}`. An invented serial number is left blank and noted.

A live voice agent that answers the line itself is not part of Ringbook; it works after the call.

## Tests

```bash
uv run ruff check .
uv run pytest -q
```

The tests cover duplicate webhooks, a crash between creating a booking and recording it, invented values, missing and unconfirmed bookings, reschedules and cancellations, spam rules, the privacy modes, retention, export and deletion, Twilio signatures, upload signatures and replays, log masking, profile validation, customer matching, the webhook destination against the example receiver, the staff API with its roles and CSRF checks, and the service line: the escalation rule, alert contents (no name or number, the recipient's language), the backup alert, "I'm on it", signed and retried tickets, after-hours routing and the urgent key. CI also runs the fake evaluation, which fails if any sample call is booked that should not be or an urgent call is not escalated, and builds the Docker image. The faster-whisper test only runs when the `local-speech` extra is installed.

## Limits

- Speakers are only known when the recording has one channel per side, as Twilio's dual-channel recordings do. For a mixed recording, the caller's and the staff member's agreement must still come from two different turns, but the code cannot tell who said which.
- The checks are deliberately strict. A small local model misses some bookings a person would have made, and those go to staff. The checks cannot tell when a quote is in the transcript but means something else, which is why a booking also needs the caller's agreement in their own words.
- The fake providers only know the sample calls. Real calls need a model and transcription. The sample calls have no audio, so transcription is not part of the evaluation.
- The n8n workflow's JavaScript was run outside n8n against the real webhook destination, but not inside n8n itself. The Docker image was not built on the development machine; CI builds it.
- One process. SQLite with a single worker thread suits a small business's call volume; it is not built to scale out.
- The staff desk is in English whatever the profile's language.
- The service line escalates after the call ends, except through the urgent key. The urgent words cannot read negation ("nobody is hurt" escalates), and the identifier check does not read number words, so both err towards a person. Serial and customer numbers are not looked up in the customer's records. Alerts, tickets and the urgent key were tested against fakes only: no real SMS was sent and no Twilio call was made. The on-call contacts, ticket targets and after-hours numbers come from the environment (listed in [`.env.example`](.env.example) and in the design note's "Deployment" section); the local demo's `compose.yml` on this branch does not pass them, the server's `.env` does.

## Licence

Proprietary, all rights reserved. Use requires a written licence agreement ([LICENSE](LICENSE)).

Geist and Geist Mono are distributed under the [SIL Open Font License](ringbook/static/fonts/OFL.txt).

[Third-party licence audit](docs/third-party-licences.md)
