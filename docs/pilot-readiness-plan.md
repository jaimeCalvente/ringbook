# Ringbook: pilot-readiness development plan

Branch: `feature/pilot-readiness` (from `main` @ 2241db1)
Goal: bring Ringbook from "strong demo" to **ready for real-call testing** with paying pilot businesses in Germany and Spain, in **German, English and Spanish**.
Status: plan only. Development starts when the owner gives the go.

"Ready for testing" means: every Must item below is merged and has passing tests, the trilingual work is done, the legal pack is drafted for a lawyer's review, and the real-audio test kit is prepared. The real-audio test run itself (M10) is the next phase and has its own pass gate at the end of this document.

## Summary

| Phase | Content | Effort |
|---|---|---|
| 0 | Owner prerequisites (numbers, partners, lawyer, server) | owner, in parallel |
| 1 | Secure by default (M4, M5, M6, M11, M7) | 4–7 d |
| 2 | Call-flow correctness (M1, M2, M8, M9) | 5–8 d |
| 3 | Trilingual DE / EN / ES (M3 + caller-facing texts + profiles + eval sets) | 4–6 d |
| 4 | Legal pack DE + ES (M12) | 2–3 d + lawyer |
| 5 | Deployment and test kit (pilot gate prep for M10) | 2–3 d |
| **Total before testing** | | **≈ 3.5–5 weeks** |
| Next | Real-audio test run (M10), 50–100 consented calls per pilot | 1–2 weeks |

Each phase lands as its own pull request into `feature/pilot-readiness` (or as a series of commits on it), with tests, so the branch stays green at every step.

## Phase 0: what the owner must provide

These run in parallel with development. Nothing here is done by the developer.

- **Twilio account upgraded** with a German local number (needs a German address and business documents; regulatory bundle approval can take days) and a Spanish local number for the Valencia pilot.
- **Two or three pilot businesses** that agree to the recording notice and to test calls: one in Germany (e.g. appliance repair or salon), one in Spain (e.g. dental clinic). Health data (dental) raises the bar: Art. 9 GDPR, so it should be the second pilot, not the first.
- **A data-protection lawyer** (DE; ideally one who also covers ES or a Spanish colleague) for the AVV/DPA, DPIA and the recording notice wording.
- **Hosting decision**: an EU VPS (Hetzner CPU VPS for `local_only` faster-whisper, or a GPU box later) and an EU object store or Storage Box for backups.
- **Speech model routing decision** per pilot: `local_only` (faster-whisper on the server) or `allowlist` with an EU provider. Cloud routing needs the provider listed as a sub-processor.

## Phase 1: secure by default

Status: implemented on this branch (M4, M5, M6, M11, M7); see [operations.md](operations.md). The restore drill ran in tests against a restic stand-in; the drill with real restic on the production server is still open.

| # | Work | Files | Acceptance |
|---|---|---|---|
| M4 | Refuse to start outside demo mode unless `ENCRYPTION_KEYS`, `HASH_KEY` and a `SECRET` of ≥ 32 chars are set from the environment. Stop writing a key file inside the data directory. Add a `ringbook keys generate` command that prints new keys once. | `ringbook/crypto.py:49-58`, `ringbook/config.py` | Test: production config with a missing or short key exits with a clear error; demo mode still works with generated keys; no key file is created under `data/`. |
| M5 | Encrypt the job-board fields (caller name, phone, address, notes) like the other personal data. Add `retention.jobboard_days` and purge on the retention run. Turn on SQLite `secure_delete`. | `ringbook/store.py:119-145`, `ringbook/retention.py` | Test: raw DB bytes contain no plaintext name or phone; job-board rows older than the limit are gone after a retention run. |
| M6 | Run behind Caddy with TLS. Replace `--no-proxy-headers` in the Dockerfile with `--proxy-headers` and a configured `forwarded-allow-ips`. Per-user login lockout (5 failures → 15 min), HSTS and secure cookies. Ship a `deploy/Caddyfile`. | `Dockerfile`, `compose.yml`, `ringbook/staff.py`, `ringbook/users.py` | Test: Twilio signature validation passes behind the proxy with the public URL; 6th wrong password is refused; response carries HSTS. |
| M11 | User management CLI: `users add/disable/delete/set-password/list`. A `session_version` column so a password change or disable logs the user out everywhere (also covers S9). | `ringbook/users.py`, `ringbook/staff.py` | Test: disabled user's existing session is rejected on the next request. |
| M7 | Backups: nightly SQLite `.backup` plus recordings to the EU Storage Box (restic or Litestream), encrypted, 30-day retention aligned with the retention policy. A documented restore drill script. | `deploy/backup.sh`, `docs/operations.md` (new) | Restore drill run once on a copy: the restored instance opens and shows the same bookings. |

## Phase 2: call-flow correctness

Status: implemented on this branch (M1, M2, M8, M9). Still to confirm with real calls: which channel of Twilio's dual-channel recording holds the caller (`telephony.caller_channel`), and the wording of every caller-facing text (drafts in the profiles, for the lawyer).

| # | Work | Files | Acceptance |
|---|---|---|---|
| M1 | Missed calls must never be lost. Add an `action` URL to `<Dial>`; when the business does not answer, play the voicemail prompt and `<Record>`; create a `callback` call type that lands in the staff inbox with an alert (email and optional SMS to staff). Optional SMS booking link to the caller (off by default, needs consent wording). | `ringbook/telephony/twilio.py:39-64`, `ringbook/pipeline.py`, `ringbook/notify.py` | Tests with Twilio webhook fixtures for `no-answer`, `busy`, `failed`, `completed`: every non-answered call produces an inbox item; voicemail recordings go through the same pipeline. |
| M2 | The opt-out the profiles promise must actually work. Default flow becomes `consent_first`: notice + "press 1 to continue, or stay on the line to speak without recording" (or the reverse, per lawyer). If the caller objects: no recording, call still connects, an inbox note "caller objected to recording". Remove the unimplemented promise text from profiles. | `ringbook/telephony/twilio.py`, `profiles/*.yaml` (e.g. `appliance-repair-berlin.yaml:17-23`) | Tests: DTMF 1 → recorded; objection → `<Dial>` without `record`, no audio stored, inbox note created. |
| M8 | Keep speaker labels with cloud STT: record dual-channel, split the stereo file into caller and business channels before transcription, label segments by channel. | `ringbook/speech.py:95`, `ringbook/telephony/twilio.py` | Test with a stereo fixture: transcript turns are attributed correctly with both the local and the OpenAI-compatible backend. |
| M9 | Close the evidence-check holes: check minutes, not only hours (`evidence.py:299-303`); a part of day ("morning", "Vormittag", "por la mañana") must never become an invented exact time: book as a time window or send to the inbox; reject bookings on profile holidays and closure dates. Add the holiday/closure list to the profile schema. | `ringbook/evidence.py`, `ringbook/profiles.py` | New evidence tests in all three languages: "halb zehn", "a las diez y media", "quarter past ten"; "morgens" without a time → window or inbox, never 09:00; booking on a closure date → inbox. |

## Phase 3: trilingual (DE / EN / ES)

Status: implemented on this branch. Open: the texts in `locales/` and in the profiles are drafts (German and Spanish were written without a native review), per-language accuracy with a real model and real audio is for the M10 run, and the language detector is a word-list heuristic tuned on the synthetic sets.

| Work | Detail | Acceptance |
|---|---|---|
| M3 Staff desk i18n | Extract every string in `ringbook/static` and server-rendered messages into `locales/{de,en,es}.json`; per-user language setting with a switch in the header; dates, times and phone numbers formatted per locale. | No hard-coded English left (lint check that fails on untranslated keys); screenshots in all three languages. |
| Staff alerts | Email/SMS alerts (new booking, callback needed, caller objected) in the staff user's language. | `notify.py` tests per language. |
| Caller-facing texts | Recording notice and consent prompt, AI/automation notice, voicemail prompt, "we will call you back", missed-call SMS, booking-link SMS: one reviewed text per language per profile, no machine improvisation. Played with a tested Twilio/Polly voice per language (or pre-recorded audio files). | Profile schema requires all three languages for every caller-facing text the profile enables; startup fails if one is missing. |
| Language detection | Per call: profile default language, overridden by the transcript's detected language; mixed-language calls keep the original text in the inbox and the extraction in the staff language. | Tests with DE/EN/ES and mixed fixtures. |
| Profiles | Service names, durations and synonyms translated in each profile, so extraction maps "Haarschnitt", "haircut", "corte de pelo" to the same service. | Profile tests per language. |
| Evaluation sets | Extend `evaluation/` with a set per language (≥ 30 synthetic transcripts each, incl. dialect and code-switching cases); report per-language precision and false-booking count. | `ringbook evaluate --lang de|en|es` runs and reports 0 false bookings on the synthetic sets. |

## Phase 4: legal pack (M12), DE and ES

Status: drafts written in `docs/legal/{de,en,es}/` (see its README); the technical measures and the quoted texts are generated and tested. Nothing in them has been reviewed by a lawyer; every `[OPEN]` is for the lawyer or the business.

Drafts in `docs/legal/` for the lawyer, each in German, Spanish and English:

- AVV / DPA (Art. 28 GDPR) template and sub-processor list (Twilio, hosting, backup store, optional speech provider).
- TOM (technical and organisational measures), generated from the actual configuration.
- DPIA (Art. 35) for call recording and automated extraction; extra section for health data (dental, Art. 9 GDPR, §203 StGB, Spanish LOPDGDD).
- Recording notice wording for §201 StGB (DE) and AEPD guidance (ES); staff information sheet (employees' calls are recorded too).
- Privacy text for the business's website, DSAR procedure (existing DSAR tooling, scope fix S11).
- EU AI Act Art. 50 note: Ringbook does not talk to callers as an AI, but any automated prompt or SMS says it is automated.

Acceptance: pack complete and sent to the lawyer; nothing goes live with a pilot before the lawyer's sign-off.

## Phase 5: deployment and test kit

Status: done as `deploy/`, `docs/operations.md`, `python -m ringbook.check` and `docs/testing/` with `python -m ringbook.testkit`. The restore drill, the first real transcription and the test run itself still have to happen on real infrastructure.

- `deploy/`: compose file with Caddy, app, backup job; systemd alternative; health endpoint checked by an uptime monitor (S4 minimal).
- Pilot runbook in `docs/operations.md`: onboarding a business (profile, number, forwarding, staff users), rollback, key rotation, restore.
- Real-audio test kit for M10: test-call scripts per business type and language (booking, reschedule, cancel, question only, spam, wrong number, caller objects to recording, out-of-hours, noisy line), a consent form for test callers, and a results sheet that scores each call (correct booking / correct inbox / false booking).

## Pilot gate (the testing phase that follows this branch)

M10: 50–100 consented real calls per pilot, across all three languages and both countries. The pilot may go live only if:

- **0 false bookings** (a booking that the caller did not ask for, or with a wrong day/time);
- every missed call shows up in the inbox;
- every objection to recording is honoured;
- per-language extraction accuracy is reported, and no language is below the agreed threshold;
- restore drill passed on the production server.

## After the pilot starts (Shoulds, not in this branch)

S1 Google Calendar / Cal.com adapter and an email booking draft for Shore/Treatwell users; S2 spam quarantine; S3 ops tooling for many tenants; S4 full monitoring; S5 service durations and stylist choice; S6 shared-phone customer matching; S7 shared Whisper server; S8 security hygiene sweep; S10 SMS callback flow; S11 DSAR scope.
