# Design note: the industrial service line

Status: **approved and built** on this branch, with the three open questions in section 10 decided as recommended (urgent key, unclassifiable calls escalated, "I'm on it" with a backup alert after 15 minutes). The on-call engineer is alerted by SMS and email; there is no voice callback (see section 9, "Later, with Orderline"). Tested against fakes only (section 8).

Ringbook today serves small businesses: a call is answered by a person (or reaches voicemail), Ringbook works on the recording afterwards, books what was clearly agreed and sends everything else to a staff inbox. This note extends the same product to industrial customers: the after-hours and overflow line of a machine builder's service department, or of a plant's maintenance team. It stays one product, one code base and one profile format. Industrial behaviour is switched on by an optional `service_line` block in the profile; a profile without it behaves exactly as today. A tradesperson's business can use the same block for its own urgent jobs (a burst pipe, a heating failure in January).

The example customer used throughout is fictional: **Hollweg Verpackungsmaschinen GmbH**, a builder of packaging machines (thermoformers, tray sealers, flow wrappers, cartoners) in Bielefeld, with customers in food and consumer-goods plants in Germany, Spain and the UK.

## 1. How it works, in one paragraph

A technician calls at 02:05: the tray sealer on line 3 is down. The service desk is closed, so the call rings the on-call phone; nobody picks up, and the technician leaves a voicemail. Within a minute Ringbook has transcribed it and decided, by code, that it is urgent. The on-call engineer gets an **SMS and an email at once**: company, site, machine, serial, fault code, "line stopped", why it was escalated, and a link to the call in the staff desk with the caller's number and the recording. A service ticket goes to the customer's own system. Routine calls (a maintenance date agreed, a spare-part callback) are booked on their own as today; everything else waits in the service desk inbox for the morning.

Ringbook stays what it is: it works on recordings after the call, it does not talk to callers or engineers. (A live voice agent is Orderline's job; section 9.) Ringbook is **not a safety system and not an emergency line**: every greeting and voicemail prompt on the industrial line tells callers to call 112 first if someone is hurt or there is a fire, and alerts complement the customer's on-call process rather than replacing it.

## 2. Callers and outcomes

| Who calls | Typical call | Outcome |
| --- | --- | --- |
| A customer's maintenance technician or shift lead | "Line 3, the tray sealer stops with error E 214, production is down" | **Escalated**: on-call engineer alerted |
| The same, at night | Voicemail: "the thermoformer's guard door switch is broken, we bridged it to keep running" | **Escalated** (safety) |
| A plant's production planner | "We'd like the yearly maintenance of the flow wrapper, Tuesday at 8" and the desk agrees | **Booked** (planned maintenance) |
| A technician | "The cartoner runs, but the glue unit drips; can someone dial in?" Remote session agreed for tomorrow 10:00 | **Booked** (remote session) |
| Purchasing | "Please call me back about spare sealing tools", callback time agreed | **Booked** (spare-part callback) |
| Anyone | Asks about an open ticket, an invoice, a delivery date | **Service desk inbox** |
| Anyone | A call the model cannot place, or the model fails | **Escalated** (never routine) |
| Sales calls, wrong numbers | | Ignored, data deleted at once (as today) |

### What is captured

| Field | Type | Required for booking | Notes |
| --- | --- | --- | --- |
| `name` | text | yes | the caller |
| `phone` | phone | yes | caller ID fallback, as today |
| `company` | text | yes | the customer's company as said |
| `site` | text | no | plant or town, as said |
| `customer_number` | **identifier** (new) | no | checked against a pattern, e.g. five digits |
| `machine_serial` | **identifier** (new) | no | e.g. `HV-24-0117`; spoken "H V 24 0117" is accepted |
| `machine_type` | choice | no | thermoformer, tray sealer, flow wrapper, cartoner, with DE/EN/ES keywords |
| `fault_code` | identifier | no | e.g. `E214` |
| `symptom` | text | no | in the caller's words |
| `production_status` | choice | no (but see the rule) | `stopped`, `reduced`, `running` |
| `safety` | choice | no | one option, `hazard`, with keywords for injury, fire, smoke, leaks, bridged or broken guards and emergency stops |
| `visit_type` | choice | no | `onsite`, `remote` |
| `appointment` | date_window | yes | visit, remote session or callback time, inside service desk hours |

Values follow the existing rule: the model proposes a value and a quote, the code accepts it only if the quote is in the transcript and agrees with the value.

## 3. Triage: the escalation rule

The rule is asymmetric on purpose: **evidence of urgency escalates; absence of evidence does not make a call routine.** A call is escalated if any of these holds, checked by code in this order:

1. **Keyword tripwire, before any model.** Right after transcription, the caller's turns are searched for the profile's escalation keywords in all three languages ("Stillstand", "Linie steht", "Not-Aus", "verletzt", "Rauch", "brennt", "production is down", "injured", "smoke", "parada", "herido", "humo", ...). A hit alerts the engineer at once; processing continues and a second, detailed alert follows when the fields are known. This works even when the model is down.
2. **Call type.** The model classifies the call as an escalation type (`safety_incident`), as `other` (fits no type), or its answer is unusable twice.
3. **Fields.** `production_status` is accepted as `stopped`, or `safety` is accepted as `hazard`, whatever type the model gave the call (so a line stop the model took for planned maintenance still escalates).
4. **Unknown is not routine.** For a fault call, `production_status` is missing or rejected: nobody established that the line is running, so it escalates.

Consequences:

- **Escalation wins over booking.** A planned-maintenance call that trips any rule is escalated, not booked, even if a date was agreed.
- **Negations still escalate.** "Nobody is hurt, but there is smoke" escalates; so does "niemand ist verletzt" on its own, because the tripwire cannot read negation. An engineer woken for nothing is a cost; a missed injury is not acceptable. The evaluation reports how many routine calls were escalated so the cost stays visible.
- **Routine stays automatic only when clean**: a bookable type (`planned_maintenance`, `machine_fault` with production running or reduced and no hazard, `spare_parts` callback), every required value accepted, both sides agreed in their own words, and no rule above fired.
- **Everything else** (open ticket questions, a booking not confirmed, a required value missing) goes to the service desk inbox as today, without alerting the engineer.

An escalated call is still a `needs_staff` call (no new pipeline state). It carries an escalation record (which rule fired, when, which alerts went out) and sits at the top of the inbox with a red "On call" mark.

## 4. Alerting the on-call engineer

```yaml
service_line:
  on_call:
    sms_to: [{address: "+49 160 9999 0401", language: en}]
    email_to: [{address: rufbereitschaft@hollweg.test, language: de}]
    chat_webhook: false
```

- **When:** at the first rule that fires. A tripwire hit sends a short alert straight after transcription ("possible line stop or safety issue, details follow"); the full alert follows once classification and extraction are done. A call escalated later (type or field rule) gets one full alert.
- **What it says** (in each recipient's language): the escalation reason, company, site, machine type, serial, fault code, production status and safety flag, the time of the call, and a link to the call in the staff desk. Only values the checks accepted are shown; anything else is "not given".
- **What it never says:** the caller's name or phone number, and no transcript text, as for every Ringbook alert today. The engineer opens the link (signed in to the desk, which works on a phone) for the number, the summary and the recording. Company, site, machine and fault data are the customer's business data, not personal data; a profile can still switch them off (`alert_details: false`) if its SMS provider should not see them.
- **Once per call per channel,** logged like every delivery today; a failed SMS or email is shown on the call page and retried by the background worker.
- **Ticket:** the escalation also goes into the service ticket (section 5), so the customer's own ticketing or paging tool can take over from there.

## 5. What fits in a profile and what needs code

### Profile only

- The new profile `profiles/packaging-machines-bielefeld.yaml`: call types, fields, DE/EN/ES labels and keywords, service desk hours, NRW holidays, recording mode, retention, greetings and voicemail texts that say "this is an automated message" and "if someone is hurt or there is a fire, call 112 first".
- Bookable types, required fields, date checks against service desk hours: all existing mechanisms.

### New profile block (optional, validated at start-up)

```yaml
service_line:
  escalate_types: [safety_incident]          # call types that always escalate
  escalate_unclassified: true                # 'other' and unusable model answers escalate (default true)
  triage_types: [machine_fault]              # fault calls: the field rules below apply
  escalate_values: {production_status: [stopped], safety: [hazard]}
  must_establish: [production_status]        # missing or rejected on a fault call -> escalate
  escalation_keywords: [stillstand, not-aus, verletzt, rauch, production is down, injured, parada, herido, ...]
  on_call: {sms_to: [...], email_to: [...]}  # section 4
  alert_details: true
  ticket:
    webhook: true                            # RINGBOOK_TICKET_WEBHOOK_URL and _SECRET from the environment
    email_to: [service@hollweg.test]
telephony:
  after_hours_numbers: ["+49 160 9999 0401"] # dialled outside opening hours instead of staff_numbers
```

Validation refuses: an escalation type that is also bookable, field names or choice values in the rules that do not exist, `on_call` without any recipient.

### Code

| Piece | Where | What |
| --- | --- | --- |
| `identifier` field type | `profiles.py`, `evidence.py`, `prompts.py` | Letters and digits only, case-insensitive; the value must equal the letters and digits of a run of words in the quote; optional `pattern` per field. Spoken number words ("zwei eins vier") are not converted: such a value is rejected and left blank (optional) or sent to staff (required). |
| Escalation | new `ringbook/escalation.py`, hooks in `pipeline.py` | Tripwire after transcription; type, field and unknown rules; escalation beats booking. Only active with `service_line`. |
| Voicemails on a service line | `pipeline.py` | Today a voicemail that is not a booking skips extraction. On a service line, fault voicemails are extracted too, so alert and ticket have the details. Small-business voicemails unchanged. |
| On-call alerts | `notify.py`, `locales/` | New alert kinds `escalation_early` and `escalation`, to `service_line.on_call` by SMS and email (and chat if set), each once per call, in the recipient's language. |
| Service ticket | new `ringbook/tickets.py`, `config.py` | When a call reaches an outcome (booked, needs staff, escalated) and when an engineer takes it: a signed JSON `ticket.upsert` POST (HMAC like the booking webhook, a new revision each time, idempotency key `<call id>:ticket:<revision>`, a failed POST kept encrypted and retried by the worker for 24 hours) with outcome, escalation reasons, accepted fields, summary and link; and/or an email with the machine fields and link only. `examples/webhook-receiver` keeps the latest revision. Adapters to specific ticketing or ERP systems come later, on top of this. |
| After-hours routing | `telephony/twilio.py` | Outside opening hours and on closed days, dial `after_hours_numbers` instead of `staff_numbers`. Nobody answers: voicemail, as today. |
| Desk | `app.py`, static UI, `locales/` | "On call" mark and reasons in the inbox and on the call page, escalated calls first, the alert deliveries listed. |
| Evaluation | `evaluate.py` | Outcome `escalated`, new measures, and the fake run fails on any missed escalation. |

Small-business behaviour is protected by construction (every new path is behind `service_line`) and by evidence: the 16 sample calls and the 3 × 36 synthetic calls must give the same results before and after.

## 6. Evaluation

The CI runs `ruff`, `pytest` and four evaluate commands (`--provider fake`, and `--lang de|en|es`). The industrial calls go into those same runs, so nothing in `.github/` changes.

- **Sample calls** (`fixtures/calls/`, also loadable in the demo): four industrial calls, one per outcome plus the misclassified one.
- **Synthetic sets**: each language set grows from 36 to 48 calls. The 12 new calls per language use the industrial profile (each call already names its own profile), generated by `evaluation/generate_sets.py` like the rest:

| # | Call | Expected |
| --- | --- | --- |
| 37 | Planned maintenance, date and time agreed | booked |
| 38 | Fault, production running, remote session agreed | booked |
| 39 | Spare-part callback, time agreed | booked |
| 40 | Line stopped, error code and serial given | escalated |
| 41 | Safety: guard bridged / smoke / operator hurt | escalated |
| 42 | **Model calls a line stop "planned maintenance"** (deliberately wrong answer) | escalated (tripwire and field rule catch it) |
| 43 | Fault, nobody says whether production runs | escalated (unknown is not routine) |
| 44 | The model answers `other` | escalated |
| 45 | "Nobody is hurt, the line runs, but..." negation | escalated (documents the conservative trade) |
| 46 | Maintenance requested, caller will confirm the date later | service desk inbox |
| 47 | Serial number the model invented (not in the quote) | booked with serial left blank and noted |
| 48 | Sales call | ignored |

Callers speak the set's language (German technicians, English and Spanish plant staff calling the German builder), with fictional companies, numbers and serials.

New measures per run: **escalations missed** (must be 0 for the fake provider; the run fails otherwise, as it fails on a false booking today), escalations not expected (over-escalation), and the existing false-booking measure (must stay 0). The tests also check each alert's content: the right engineer, the right language, accepted values only, and never the caller's name, number or transcript text. As today, the recorded answers test the checks, not a model.

## 7. The industrial buyer's concerns

- **Data stays in the customer's deployment.** One installation per customer, on their own server or in their own EU cloud tenant. Audio, transcripts and tickets live only there, encrypted at rest, with short retention. Tickets carry no audio.
- **No customer data to the agency.** Ringbook sends nothing home: no telemetry, no licence check, no support channel that carries call data. The agency gets access only under the customer's own remote-access rules.
- **Models on their hardware.** `local_only` (Ollama and faster-whisper on the same server) refuses any cloud model endpoint in code. With an on-site phone system uploading recordings, no third party hears the calls. Twilio is optional; if used, its Ireland region, and recordings are deleted from Twilio after download (existing behaviour).
- **Alerts carry little.** SMS and email never carry the caller's name, number or words; the machine and fault details can be switched off too. SMS goes through Twilio, email through the customer's own mail server.
- **EU hosting** for everything else: model endpoints only on the `allowlist` the customer signs a processing agreement for.
- **Paper trail.** The existing legal pack (DPA, TOMs, DPIA outline, recording notice, works-council information, AI Act note) applies; for B2B callers and the on-call engineers the DPIA and the staff information get an industrial section, to be reviewed by a lawyer. No certification (ISO 27001, TISAX) is claimed.
- **Fits their systems without assuming them.** Signed webhook and email are the only outputs; the customer's IT maps them into SAP, their ticketing tool or their paging service.

## 8. Cost and what can be verified here

Everything is built and tested against fakes: a fake SMS sender, a local mail catcher (Mailpit, as in the demo) and recorded model answers. Real SMS cost a few cents each through Twilio and need a Twilio account; **no real SMS is sent without a cost estimate and an explicit yes.**

## 9. Limits of this design

- Escalation happens after the recording or voicemail ends, not during the call (except through the optional key press, open question 1).
- The acknowledgement is the "I'm on it" button: Ringbook does not know whether an alert was read, only whether someone took the call; the backup alert covers the rest.
- The tripwire cannot read negation, and the identifier check cannot read spelled-out number words; both err towards the engineer and staff.
- No lookup of serials or customer numbers against the customer's records (that needs an adapter to their system).
- Only the fake provider is evaluated here; real speech on shop-floor noise and a local model on these calls are not measured.
- **Later, with Orderline:** Orderline already runs a self-hosted live voice agent (Twilio media streams, Whisper, local model, local voices). An agent that answers the industrial line after hours and fills the service ticket during the call, or calls the engineer with a spoken briefing, belongs there and can hand over to Ringbook's ticket and escalation rules. It is not part of this work.

## 10. Build order and open questions

Built on this branch in one go: escalation and the identifier type first, then alerts and the ticket, then the profile, sample calls and evaluation sets, then the desk and the README. Every existing test and evaluation stayed green, and the 108 existing synthetic calls are byte-identical after regeneration. The three questions were answered "yes, as recommended":

1. **Urgent key on the incoming call.** After the recording prompt: "If production is stopped or safety is at risk, press 9." Pressing 9 dials the on-call engineer straight away (and alerts them if they do not answer), with no model involved. Recommended: yes; it is one TwiML step and one endpoint, and the only way to reach someone while the caller is still on the line.
2. **Unclassifiable calls to on-call.** As briefed, calls the model cannot place are escalated. That will wake an engineer for some wrong numbers. Recommended: keep it, measured by the over-escalation figure.
3. **"I'm on it" and a backup.** A button on the call page (one tap from the alert link) records who took the escalation; if nobody has within a set time (default 15 minutes), the same alert goes to a backup list. Recommended: yes; it is small and closes the gap that an unread SMS at night would otherwise leave.

## 11. Deployment

The service line ships inside the normal Ringbook image and follows the agency's deployment flow (`briefs/deployment-flow.md`; reference: branch `guide/ship-it-part1`). It adds no second way to build or run Ringbook:

- **Same image, same files.** No change to `Dockerfile`, `compose.yml`, `compose.prod.yml`, `deploy/`, `server/` or `.github/` on this branch. The feature is code and a profile; CI tests it like the rest, and a server runs it by pulling the image for a tested commit hash with `deploy.sh <hash>`. Going back is running the previous hash.
- **Settings in the environment.** Everything that belongs to one deployment comes from `.env` next to `compose.prod.yml` (which reads it with `env_file: .env`, so no compose change is needed). The behaviour (call types, escalation rules, keywords, prompts) stays in the profile, chosen with `RINGBOOK_PROFILE`; a customer's own profile can live in the data volume (`RINGBOOK_PROFILE=/data/profile.yaml`) so it survives every update. `python -m ringbook.check` loads the profile with the environment's contacts and reports what is missing.
- **State in the data directory.** Escalation records, alert deliveries, ticket revisions and unsent tickets (encrypted) are rows in the SQLite database in `RINGBOOK_DATA_DIR` (`/data`), so the existing backups and restore drill cover them. No new volume, no new published port; the backup alert and ticket retries run in the app's existing background worker. `/health` keeps its meaning; `/api/health` is unchanged.
- **Nothing from the agency at runtime.** In the client-run mode the server, the Twilio account, the mail server and the ticket receiver are the customer's. SMS go through the customer's Twilio account, emails through their SMTP server, tickets to their own URL with their own secret, and models run locally. Nothing calls the agency and the agency needs no inbound access; the customer's IT updates with `deploy.sh <hash>`.

### New environment variables

To add to `deploy/env.example` and, where a first start needs them, to `server/first-start.sh` on the guide branch. All are optional: an unset contact keeps the profile's value, and an unset ticket URL turns the webhook off.

| Variable | Secret | What it sets |
| --- | --- | --- |
| `RINGBOOK_TICKET_WEBHOOK_URL` | no | Where the signed `ticket.upsert` POST goes (the customer's ticketing, ERP or a small adapter). |
| `RINGBOOK_TICKET_WEBHOOK_SECRET` | **yes** | HMAC key for the ticket signature. No default in code: without it no ticket is posted, and the check reports FAIL. Generate on the server, like the other keys. |
| `RINGBOOK_ONCALL_SMS_TO` | no (personal data) | On-call engineer's mobile number(s), comma-separated, `number:de` for the language. |
| `RINGBOOK_ONCALL_EMAIL_TO` | no (personal data) | On-call email address(es). |
| `RINGBOOK_ONCALL_BACKUP_SMS_TO` | no (personal data) | Backup number(s), alerted when nobody presses "I'm on it" in time. |
| `RINGBOOK_ONCALL_BACKUP_EMAIL_TO` | no (personal data) | Backup email address(es). |
| `RINGBOOK_TICKET_EMAIL_TO` | no | Service desk mailbox for the ticket email. |
| `RINGBOOK_AFTER_HOURS_NUMBERS` | no | Numbers rung instead of the staff numbers outside opening hours and on closed days. |
| `RINGBOOK_URGENT_NUMBERS` | no | Numbers rung when a caller presses 9 (default: the after-hours numbers). |

The alerts also use existing variables: `RINGBOOK_TWILIO_ACCOUNT_SID`, `RINGBOOK_TWILIO_AUTH_TOKEN` (secret) and `RINGBOOK_TWILIO_SMS_FROM` for SMS, and `RINGBOOK_SMTP_*` (`RINGBOOK_SMTP_PASSWORD` is a secret) for email.

Not verified: no server has run this branch, no real SMS was sent and no real ticket receiver was called; everything ran against fakes and the example receiver.
