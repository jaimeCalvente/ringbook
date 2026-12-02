# Getting calls into Ringbook

Ringbook does not answer calls. A person does, on the phones they already use. Ringbook needs the recording afterwards, together with the caller's number, the number that was called, a call id, the start time and the length. There are three ways to hand those over.

| Route | Good for | Recording made by |
| --- | --- | --- |
| Twilio, with the business number forwarded to it | Any line, no hardware | Twilio, both sides on separate channels |
| Signed upload | An on-site phone system: 3CX, Starface, Asterisk, a PBX on a CompanyFlex SIP trunk | The phone system |
| Watched folder | A phone system that can only write files | The phone system |

Every route ends in the same place: one call row, unique on the source and the call id, so a repeated delivery never creates a second call.

## Twilio

1. Buy a Twilio number. For data residency, use an account in the Ireland region (IE1) and set `RINGBOOK_TWILIO_API_BASE=https://api.dublin.ie1.twilio.com`; check which Twilio features that region supports when you set it up.
2. Point the number's voice webhook at `POST https://<ringbook>/telephony/twilio/voice`.
3. Set `RINGBOOK_TWILIO_ACCOUNT_SID`, `RINGBOOK_TWILIO_AUTH_TOKEN` and `RINGBOOK_PUBLIC_URL` (the exact public origin Twilio calls; the signature check depends on it), and add the host name to `RINGBOOK_ALLOWED_HOSTS`.
4. List the staff phones in the profile under `telephony.staff_numbers`.

What happens on a call:

- **`consent_first`** (the default): Twilio reads `recording.consent_prompt` and waits for a key. With `consent_style: press_to_record` (default) pressing 1 connects the call with recording and anything else, including staying on the line, connects it without; with `press_to_decline` pressing 2 refuses and anything else records. When the call goes on unrecorded the caller hears `recording.declined_notice`, the call still connects, and the inbox gets an item "Caller objected to recording" (or "did not agree") so staff know to take notes by hand.
- **`announce`**: Twilio reads the profile's notice in the caller's language, then rings the staff phones with `record="record-from-answer-dual"`: the caller on one channel, staff on the other.
- **`off`**: the call is connected without recording.

All of these texts are in the profile, one per language, and are played with `<Say language="...">` for the call's language (until the caller has said anything, chosen from the caller's country code: +49/+43/+41 German, +34 Spanish, +44/+353 English, if the profile offers that language, otherwise the profile's first language). The wording is a draft for a lawyer to fix.

### Calls nobody answers

The `<Dial>` carries an `action` URL (`/telephony/twilio/dial-status`), which Twilio calls when the dialled leg ends:

- `no-answer`, `busy` or `failed`: the caller hears `voicemail.prompt` and can leave a message (`voicemail.max_seconds`). Either way the inbox gets a **callback** item with an alert (email, chat, and an SMS to `notifications.sms_to` when `RINGBOOK_TWILIO_SMS_FROM` is set). The alert holds a link, never the caller's number.
- `canceled` (the caller hung up while it rang): a callback item, no prompt.
- `completed`: nothing, the call was answered.

The voicemail recording arrives at `/telephony/twilio/voicemail`, is attached to the same call and goes through the normal pipeline (download, transcription, classification). The item stays a callback unless the voicemail is a booking that passes every check. A voicemail is a single speaker, so it has no staff channel and the confirmation check never lets it book by itself in practice.

If Twilio never reports how a call ended, the background worker turns any call without an outcome after two hours into a callback item ("ended without a status report").

The language of a voicemail is detected from what was said (`ringbook/language.py`: the caller's words are counted against common words of German, English and Spanish; a second language with a real share marks the call as mixed). It is stored on the call and shown in the staff desk, and the voicemail alert says which language to call back in. With `missed_call.sms_voicemail_ack: true` the caller gets a short thank-you text (`voicemail_ack_text`, de, en and es) in that language once the message has been transcribed.

Optional: `missed_call.sms_booking_link: true` texts the caller a link (`missed_call.booking_url`, wording in `missed_call.sms_text`) after a missed call. It is off by default, needs `RINGBOOK_TWILIO_SMS_FROM`, and the wording and legal basis must be agreed with a lawyer first.

When the recording is ready, Twilio calls `/telephony/twilio/recording`. Ringbook checks the `X-Twilio-Signature`, creates the call row, and in the background downloads the recording (only from Twilio's API host), encrypts it, and deletes it from Twilio unless `RINGBOOK_TWILIO_DELETE_RECORDINGS=0`. Twilio retries callbacks, and a retry finds the existing call.

Because both sides are on their own channel, Ringbook splits the stereo file (`ringbook/audio.py`, standard library only) and transcribes each channel on its own, with `faster_whisper` and with `openai_compatible` alike. Every segment is labelled `caller` or `staff`, and a channel that holds only silence is not sent to the model (models invent text for silence). That is what lets the confirmation check require the caller's own agreement. Twilio documents the caller (the parent call) on the first channel; `telephony.caller_channel: right` in the profile swaps it, so confirm the order with the first real test call. A recording that cannot be split (not PCM WAV) is transcribed as one mixed stream with speaker `unknown`, which the confirmation check sends to staff.

## Signed upload from a phone system

`POST /telephony/upload` as `multipart/form-data` with the fields `call_id`, `caller`, `called`, `started_at` (ISO 8601 with a UTC offset), `duration_seconds`, optionally `dual_channel=true`, and the file in `audio`. Two headers sign it with the shared secret in `RINGBOOK_UPLOAD_SECRET`:

```text
X-Ringbook-Timestamp: <unix seconds>
X-Ringbook-Signature: v1=<hex HMAC-SHA256(secret, timestamp + "." + message)>

message = call_id \n caller \n called \n started_at \n duration_seconds \n sha256(audio)
```

Requests more than five minutes old or in the future are refused. A signed request is accepted once; sending exactly the same request again within the window returns the first call id with `"duplicate": true`, which makes retries after a timeout safe.

[`examples/asterisk/`](../examples/asterisk) has a dialplan that records with MixMonitor and a script, `ringbook-upload.sh`, that signs and sends the file when the recording is closed, then deletes the local copy. It is a documented example rather than a container in Compose. The script was tested against a local Ringbook; the dialplan has not been run on a live Asterisk. The same upload works from 3CX (recordings folder and a scheduled script) or Starface (recording module and an export script).

## Watched folder

Set `RINGBOOK_WATCH_DIR`. For each recording the phone system writes the audio file and then a sidecar `<name>.json`:

```json
{"call_id": "1732349640.17", "caller": "+4915199990311", "called": "+493099990100",
 "started_at": "2026-11-23T09:14:00+01:00", "duration_seconds": 118, "audio": "1732349640.17.wav"}
```

Ringbook picks up complete pairs every 30 seconds, encrypts the audio and deletes both files. Unreadable sidecars move to `rejected/`.

## Deutsche Telekom setups in Germany

| Setup | How to connect Ringbook |
| --- | --- |
| Business line (for example DeutschlandLAN) with a FRITZ!Box | Set call forwarding (Rufumleitung) in the FRITZ!Box or in the Telekom customer centre to a Twilio number, and let Twilio ring the office phones. Alternatively forward to a German provider such as sipgate; check which of its products can record calls and send events before choosing it. Forwarding costs per minute on the Telekom side. |
| CompanyFlex SIP trunk with the business's own PBX | Record on site in the PBX and use the signed upload or the watched folder. The audio never leaves the business's network before Ringbook. |
| Magenta Business Voice API | Telekom's voice API runs on Vonage. Vonage's voice API can record calls; whether that is available through Telekom's offer has to be confirmed with Telekom. An adapter would hand over the same six things as the Twilio one. Not implemented. |
| Cloud PBX 2.0 | No documented way to get recordings out. Use call forwarding to Twilio for the lines that should be recorded. |
| Microsoft Teams with Operator Connect | Teams only allows recording of calls through certified compliance recording products and policies. That is a separate project with its own vendor; Ringbook could take the recordings through the upload endpoint. |

## Consent in Germany

- Recording the spoken word without consent is a criminal offence (§201 StGB). Telling the caller at the start and letting them object is common practice, but whether continuing the call counts as consent is debated. `consent_first` asks for an explicit yes and is the safer choice, and the only sensible one for sensitive calls.
- With an on-site PBX, `consent_first` works by staff asking and then starting the recording (in the Asterisk example, by pressing *1). Recordings that were never started never reach Ringbook.
- Staff are recorded too. Tell them, and where there is a works council, agree a works agreement first: recording systems fall under its co-determination right on technical monitoring (§87(1) no. 6 BetrVG).
- Spain and the UK also expect callers to be told before recording starts. The example profiles use a spoken notice in the caller's language.

See [gdpr.md](gdpr.md) for retention, encryption and the caller notice templates.
