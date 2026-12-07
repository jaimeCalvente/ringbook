# Sub-processors

**DRAFT for review by a lawyer.** Facts only. Open questions are marked [OPEN].

| Sub-processor | Purpose | Data | Location and notes |
| --- | --- | --- | --- |
| Twilio (Twilio Ireland Limited) | Phone number, call forwarding, recording, voicemail, text messages if switched on | Caller number, call audio while the call runs, the recording until Ringbook has downloaded and deleted it (the default), text message content | Account in the Ireland region (`RINGBOOK_TWILIO_API_BASE`). [OPEN: Twilio's data processing addendum and transfer mechanism] |
| Hosting provider | Server that runs Ringbook and holds the encrypted database and audio | All data in encrypted form; the keys are in the server's environment | [OPEN: provider, data centre country, agreement] |
| Backup storage | Encrypted nightly backup of database and audio (restic), 30 days | Encrypted data only; the application keys are not stored there | [OPEN: provider (for example a Hetzner Storage Box), country, agreement] |
| Email provider (SMTP) | Alerts to staff | Alert text with a link, never transcript text or the caller's number | [OPEN: provider or the business's own mail server] |
| Speech and language model provider | Transcription and classification, only where the profile routes to a named host | Call audio (speech) and transcript text (language model) | Only under `allowlist` routing; see the table below. Under `local_only` no call data leaves the server |
| Address service (OpenCage GmbH, Berlin), optional | Checks that an address heard on the recording exists (`RINGBOOK_GEOCODER_PROVIDER=opencage`) | The address text only, never the caller's name or number; sent with `no_record=1` | Servers in the EU (Germany, Finland) according to OpenCage; queries deleted after six months according to OpenCage. [OPEN: data processing agreement, confirm retention and `no_record`] |

## Model routing by profile

<!-- generated:routing -->
| Profile | Model routing | Hosts that may receive call data |
| --- | --- | --- |
| Kühn Hausgeräteservice | local only (loopback and private addresses) | none |
| Clínica Dental Marqués Soler | local only (loopback and private addresses) | none |
| Whitlock Hair | list of named hosts | `api.mistral.ai` |
| Kanzlei Albers Voss | local only (loopback and private addresses) | none |
| Hollweg Verpackungsmaschinen | local only (loopback and private addresses) | none |
<!-- /generated:routing -->

A host in the table receives call data only if the environment also allows it (`RINGBOOK_PRIVACY_MODE`, `RINGBOOK_ALLOWED_MODEL_HOSTS`); the stricter of profile and environment wins. The settings page lists every host that receives call data. For each host named above: [OPEN: company, country, agreement, transfer basis, whether the provider uses data for training].

## Changes

[OPEN: how and when the controller is told about a new sub-processor]
