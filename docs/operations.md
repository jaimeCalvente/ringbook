# Operations: setup, keys, TLS, users, backups, restore, monitoring, onboarding, deploy

For a server that takes real calls. The demo (`docker compose up`) needs none of this. The legal pack is in
[`docs/legal/`](legal/README.md) and the test kit for the pilot gate in [`docs/testing/`](testing/README.md).

## Settings that are required outside demo mode

Ringbook refuses to start unless all of these are true, and prints every problem at once:

| Setting | Rule |
|---|---|
| `RINGBOOK_ENCRYPTION_KEYS` | one or more Fernet keys, from the environment (never a file in the data folder) |
| `RINGBOOK_HASH_KEY` | at least 32 characters; never change it once records exist |
| `RINGBOOK_SECRET` | at least 32 characters; signs session cookies |
| `RINGBOOK_PUBLIC_URL` | `https://...` (a loopback address is allowed for local runs) |
| `RINGBOOK_SEED` | off (it creates accounts with a published password and needs `RINGBOOK_DEMO=1`) |

Print a fresh set once; nothing is stored:

```
uv run python -m ringbook.crypto generate-keys
# or: docker compose run --rm --no-deps ringbook python -m ringbook.crypto generate-keys
```

Put the three values into the server's environment (for Compose: an `.env` file next to `compose.yml`, mode 600, never
committed) and **into a password manager**. The encryption keys are not part of any backup. Lose them and every
recording, transcript, job-board entry and backup is unreadable.

## TLS with Caddy

`compose.yml` has a `caddy` service (profile `proxy`) using [`deploy/Caddyfile`](../deploy/Caddyfile). It obtains and renews a
Let's Encrypt certificate for `RINGBOOK_DOMAIN`, so ports 80 and 443 must reach the server.

```
RINGBOOK_DEMO=0  RINGBOOK_SEED=0
RINGBOOK_DOMAIN=calls.example.com
RINGBOOK_PUBLIC_URL=https://calls.example.com
# 127.0.0.1 stays in the list: Docker's health check and the health timer ask the app on 127.0.0.1,
# and setting this variable replaces the default list.
RINGBOOK_ALLOWED_HOSTS=calls.example.com,127.0.0.1
docker compose up -d --build ringbook caddy
```

- The app container runs `uvicorn --proxy-headers` and trusts `X-Forwarded-For` and `X-Forwarded-Proto` only from
  `FORWARDED_ALLOW_IPS` (compose sets the private network `172.30.0.0/24`, where Caddy is the only other client; override
  with `RINGBOOK_FORWARDED_ALLOW_IPS`). Never use `*` when port 8160 is reachable by anyone else. Caddy overwrites any
  forwarded headers a client sends.
- Twilio signatures are checked against `RINGBOOK_PUBLIC_URL`, not against the address the app sees, so the public URL
  must be exactly what is configured as the voice webhook in Twilio.
- Outside demo mode cookies are `Secure` and every response carries `Strict-Transport-Security`.
- Repeated wrong passwords lock a username for 15 minutes after 5 failures in a row (also for names that do not exist, so
  the lockout does not reveal which accounts exist). The side effect is that someone who knows a username can keep that
  user locked out; the audit log shows `session.locked_out`. The per-address rate limit still applies.
- Port 8160 is published on `127.0.0.1` only. Do not expose it directly.

## Staff accounts

```
uv run python -m ringbook.users add anke "Anke Kühn" --role admin --language de   # asks for the password twice
uv run python -m ringbook.users list
uv run python -m ringbook.users set-language anke es
uv run python -m ringbook.users set-password anke
uv run python -m ringbook.users disable jonas
uv run python -m ringbook.users enable jonas
uv run python -m ringbook.users delete jonas --yes
```

In Docker: `docker compose exec ringbook python -m ringbook.users list`. Scripts can set `RINGBOOK_NEW_PASSWORD`
instead of typing. A password change, disable, role change or delete ends all of that user's sessions on their next
request, on every device. `--language de|en|es` sets the language of the staff desk and of that person's alerts (default: the business profile's language); people can also switch it in the desk's sidebar, and the choice is kept on their account. The last active admin cannot be disabled or deleted. Changes are written to the audit log
(`user.password_changed`, `user.disabled`, `user.enabled`, `user.deleted`; never the password).

## Backups

What is saved nightly: a consistent copy of `ringbook.db` (SQLite backup API; the app keeps running) and the encrypted
`audio/` files, as one [restic](https://restic.net/) snapshot. restic encrypts it again with the repository password.
Personal data in the database is already encrypted with your Fernet keys; the repository password protects the rest.
Not saved: the keys (see above).

Set up once, on the host that has the data folder (for Compose, the volume path, `docker volume inspect ringbook_ringbook-data`):

1. Order a Storage Box in an EU location and enable SSH. Add the host's SSH public key to the box.
2. Install restic and Python 3. Create the repository password file: `install -m 600 /dev/null /etc/ringbook/restic.pass`
   and write a long random password into it. Store the same password in the password manager.
3. Create `/etc/ringbook/backup.env` (mode 600):
   ```
   RINGBOOK_DATA_DIR=/var/lib/docker/volumes/ringbook_ringbook-data/_data
   RESTIC_REPOSITORY=sftp:u123456@u123456.your-storagebox.de:ringbook
   RESTIC_PASSWORD_FILE=/etc/ringbook/restic.pass
   BACKUP_KEEP_DAYS=30
   # BACKUP_HEALTHCHECK_URL=https://...   (optional dead man's switch)
   ```
4. `restic init` once (`set -a; . /etc/ringbook/backup.env; set +a; restic init`).
5. Copy `deploy/` to `/opt/ringbook/deploy`, copy the two `ringbook-backup.*` files to `/etc/systemd/system/`, then
   `systemctl enable --now ringbook-backup.timer`. Check with `systemctl list-timers` and
   `journalctl -u ringbook-backup`. Run once by hand: `BACKUP_ENV_FILE=/etc/ringbook/backup.env deploy/backup.sh`.

[`deploy/backup.sh`](../deploy/backup.sh) copies the database, runs an integrity check on the copy, saves it with the audio and a
`MANIFEST.txt` (row counts, number of audio files), deletes snapshots older than `BACKUP_KEEP_DAYS` (default 30) and runs
`restic check`. The scratch folder is emptied afterwards. Any failure ends the script with a non-zero exit code, which
systemd records.

### Retention and backups

Backups hold what the live system had on the night they were taken. A recording that Ringbook deletes after
`audio_hours` can therefore still exist in backups for up to 30 more days, and so can a transcript deleted after
`transcript_days`. Say so in the privacy notice and the processing record (30 days is the default; it is the figure to
keep short). Erasure requests (Article 17) are carried out on the live system only: keep a list of requests received in
the last 30 days (date and phone number) and **repeat them after any restore** before the instance takes calls again.

## Restore, and the restore drill

[`deploy/restore.sh`](../deploy/restore.sh) restores into a new, empty folder, so it can run on the production host or anywhere else without
touching live data:

```
BACKUP_ENV_FILE=/etc/ringbook/backup.env deploy/restore.sh /srv/restore-drill            # latest snapshot
BACKUP_ENV_FILE=/etc/ringbook/backup.env deploy/restore.sh /srv/restore-drill 1a2b3c4d   # a specific one (restic snapshots)
```

It prints `integrity check ok`, the time of the backup and the restored row counts, and exits non-zero unless they match
the manifest. Then prove the data is usable by starting an instance on it with the production keys:

```
RINGBOOK_DATA_DIR=/srv/restore-drill/data RINGBOOK_PUBLIC_URL=http://127.0.0.1:8161 \
RINGBOOK_ENCRYPTION_KEYS=... RINGBOOK_HASH_KEY=... RINGBOOK_SECRET=... \
uv run uvicorn ringbook.app:app_from_env --factory --port 8161
```

Sign in at `http://127.0.0.1:8161`, open Bookings and Calls and compare with production (same bookings, transcripts readable).
Stop the instance and delete the drill folder (`rm -rf /srv/restore-drill`).

**Drill checklist (do it once before the pilot goes live, then quarterly and after any change to keys or hosting):**
backup ran last night; restore into a new folder; manifest matches; instance starts with the keys from the password manager;
bookings and a transcript open; time taken written down; drill folder deleted.

**Result so far.** The scripts are exercised by `tests/test_backup.py` on a populated demo copy with a stand-in for restic
(which copies folders): backup, restore, integrity and manifest checks pass, and an instance started on the restored folder
returns the same bookings and calls as the original. The drill against a real restic repository on the Storage Box has
**not** been run yet (restic is not installed on the development machine); it is part of the pilot gate on the production server.

**Real recovery.** Stop the app (`docker compose stop ringbook`), move the old data folder/volume content aside, put
`restore-drill/data/*` in its place (same owner as the container user, uid 10001), start the app, repeat recent erasure
requests, then delete the old copy once nothing is missing.

## Key rotation

When: a key may have leaked, or a person who knew it leaves. Routine rotation once a year is reasonable.

1. `uv run python -m ringbook.crypto new-key` prints a new Fernet key.
2. Put it **first** in `RINGBOOK_ENCRYPTION_KEYS`, keep the old key after it (`new,old`), restart.
3. `uv run python -m ringbook.crypto rotate` re-encrypts every stored value (calls, pending Twilio calls, job-board customers,
   bookings and notes) and every audio file with the new key. Run it while the app is idle if possible; it is safe to run twice.
4. Take a backup (`deploy/backup.sh`), then a restore drill with the new key list.
5. **Keep the old key until the last backup made before step 3 has expired** (30 days). Those backups are encrypted with the
   old key only. Then remove it from `RINGBOOK_ENCRYPTION_KEYS`, restart, and delete it from the password manager.

Other secrets: `RINGBOOK_SECRET` can be changed at any time (everyone signs in again). `RINGBOOK_HASH_KEY` cannot be changed
without recomputing every stored hash, so treat it like the encryption keys. The restic repository password can be changed with
`restic key passwd`; update the password file and the password manager.

## Setting up a server

One small EU server (a CPU VPS is enough for `local_only` transcription with a small model; a GPU box later), Docker with the Compose plugin, a DNS name pointing at it, and an EU Storage Box for backups.

1. `git clone` the repository to `/opt/ringbook`.
2. Copy [`deploy/env.example`](../deploy/env.example) to `/etc/ringbook/ringbook.env` (mode 600) and fill it in: keys from `generate-keys` (shown once, copy them into a password manager as well), domain and public URL, Twilio, SMTP, models. Nothing secret goes into the repository.
3. `cp deploy/ringbook.service /etc/systemd/system/` (and `ringbook-backup.*`, `ringbook-health.*`), then `systemctl daemon-reload && systemctl enable --now ringbook.service ringbook-backup.timer ringbook-health.timer`. The service runs `docker compose up -d --build ringbook caddy` (the demo's Mailpit inbox is not started) and restarts the containers after a reboot. Without systemd: run that command by hand.
4. Set up the backup ([Backups](#backups)) and do a restore drill before the first real call.
5. Add the staff accounts and run the profile check (below).

### Optional: transcription on the server (`local_only`)

```
RINGBOOK_UV_EXTRAS="--extra local-speech"   # build argument: adds faster-whisper to the image
RINGBOOK_STT_PROVIDER=faster_whisper
RINGBOOK_STT_MODEL=small                    # tiny, base, small, medium, large-v3
RINGBOOK_PRIVACY_MODE=local_only
docker compose build ringbook && docker compose up -d ringbook caddy
```

The model is downloaded once into the data volume (`/data/models`, so it survives rebuilds), loaded when the service starts and warmed up with a second of silence, so the first call does not wait. The health report shows `speech_model: loading` until it is ready. Allow time on a small server: the container's health check has a two-minute start period. Call audio never leaves the server in this mode; only the model files come from the internet, once.

## Monitoring

- **Uptime monitor (outside):** `GET https://<domain>/health` answers `{"status": "ok"}` when the database answers, and nothing else.
- **Detailed report (inside):** `GET /api/health` is for signed-in admins, and for requests from the server itself or its private network that did not pass the proxy, so `curl http://127.0.0.1:8160/api/health` on the server works and the public internet gets 403. It reports the database, free disk space, the background worker, the speech model, calls being processed and **stuck** longer than `RINGBOOK_STUCK_HOURS` (default 2), failed calls waiting for staff, and the age of the **last backup** (warn after 26 h) and the **last restore drill** (warn after 100 days). The status is `ok`, `warn` (look at it today) or `fail` (HTTP 503: the service is not working).
- [`deploy/healthcheck.sh`](../deploy/healthcheck.sh) prints that report and exits non-zero unless everything is ok (`HEALTH_ALLOW_WARN=1` tolerates warnings). `ringbook-health.timer` runs it every five minutes, so a failing check shows in `systemctl --failed`; point your monitoring at that, or run the script from cron with `MAILTO`.
- `backup.sh` and `restore.sh` write their times to `backup-status.json` in the data folder; that is where the report reads them.

## Onboarding a business

For each new business (one profile per business; the shipped profiles are examples):

1. **Profile.** Copy the closest file in `profiles/`, set `id`, `business_name`, `business_kind` and its labels, `languages` (`[main, ...]`), `timezone`, `phone_region`, `opening_hours`, the call types and fields (with `labels` and `keywords` in all three languages), `book_on`, `destination`, retention, `telephony.staff_numbers`, `telephony.dial_timeout_seconds`, `notifications` and the texts callers hear (consent prompt, declined notice, voicemail; all three languages, saying they are automated). Point `RINGBOOK_PROFILE` at it (a path works too). See [profiles.md](profiles.md).
2. **Holidays and closures.** Set `public_holidays: {country, subdiv}`; put the business's own days off in `closures` (fixed dates, check them every year). Run the profile check and compare the printed holidays with the real calendar.
3. **Twilio number.** Buy a number in the country (German local number for Germany, Spanish for Valencia; regulatory bundles can take days), in an account in the Ireland region (`RINGBOOK_TWILIO_API_BASE`). Set the number's voice webhook to `POST https://<domain>/telephony/twilio/voice`. Set `RINGBOOK_TWILIO_ACCOUNT_SID`, `RINGBOOK_TWILIO_AUTH_TOKEN`, `RINGBOOK_PUBLIC_URL` and the domain in `RINGBOOK_ALLOWED_HOSTS`; the signature check uses the public URL, so it must be exactly the address Twilio calls.
4. **Forwarding.** On the business's own line, forward calls to the Twilio number (unconditional, or on busy and no answer). Ringbook rings the staff numbers from the profile, so the forwarded call should not ring the same phone twice. Make a call and check that the staff phone rings.
5. **Staff users with a language.** `docker compose exec ringbook python -m ringbook.users add NAME "Full name" --role admin --language de` for at least one admin, then the others (`--language de|en|es`). Staff can switch language in the desk.
6. **Alert recipients.** `notifications.email_to` (and `sms_to` with `RINGBOOK_TWILIO_SMS_FROM`): an address alone gets alerts in the profile's first language, `{address, language}` picks one. Set `RINGBOOK_SMTP_*`. Test: make a missed call and see the email.
7. **Profile check** (below) with no FAIL. 8. **Backup, restore drill, health report** ok. 9. **Legal pack** reviewed and signed off (`docs/legal/`), staff informed (`06-staff-information.md`), consent forms ready (`docs/testing/`). 10. Test calls (`docs/testing/README.md`) and the gate.

## The profile check

Before (re)starting after any change to a profile or the environment, with the environment the service gets:

```
docker compose run --rm --no-deps ringbook python -m ringbook.check            # RINGBOOK_PROFILE, or name a file
docker compose run --rm --no-deps ringbook python -m ringbook.check --strict   # warnings fail too
```

It prints OK, INFO, WARN or FAIL per check (settings and keys, profile validity, staff numbers, voicemail, public holidays with the next dates, closures still to come, Twilio, alert recipients against the mail and SMS settings, the model hosts against the privacy mode, admin users, last backup and drill) and the URL to enter in Twilio. It makes no network call and writes nothing; exit code 1 when anything FAILs.

## Deploy and roll back

```
cd /opt/ringbook
git fetch && git log --oneline HEAD..origin/main                       # what is coming
deploy/backup.sh                                                      # (with BACKUP_ENV_FILE) a backup right before
git pull --ff-only && docker compose build ringbook
docker compose run --rm --no-deps ringbook python -m ringbook.check
docker compose up -d ringbook caddy
deploy/healthcheck.sh && curl -fsS https://<domain>/health
```

The database migrates itself on start (new columns are added, never dropped), so **rolling back code does not undo a migration**: older code ignores the new columns. To roll back: `git checkout <previous tag or commit>`, `docker compose build ringbook`, `docker compose up -d ringbook caddy`, then the health check. If the data itself is damaged (not just the code), stop the app and restore from the backup (**Real recovery** above) and repeat the erasure requests received since. Keep the previous image tag until the new version has run a day: `docker image ls`, `docker tag`.

## Pilot gate: what must be true before the first real customer call

- `python -m ringbook.check --strict` has no FAIL and the warnings are understood.
- A backup ran last night, and a **restore drill passed on the production server** (the health report shows both).
- The legal pack is signed off and the consent forms, staff information and the works agreement are in place (`docs/legal/`).
- The test run is done and `python -m ringbook.testkit check docs/testing/results-sheet.csv --data-dir <data folder>` prints `GATE: PASS` for every language (`docs/testing/README.md`).

## Upgrading an existing install

- Set `RINGBOOK_HASH_KEY` (32+ characters) and `RINGBOOK_SECRET` (32+) in the environment. Installs that relied on generated key
  files must copy the contents of `data/encryption.key` into `RINGBOOK_ENCRYPTION_KEYS` and the contents of `data/hash.key` into
  `RINGBOOK_HASH_KEY`, then delete both files. Ringbook ignores them and no longer writes them.
- `RINGBOOK_PUBLIC_URL` must be https, and cookies become Secure; users sign in again once (sessions now carry a version).
- On the first start the job board's plaintext rows are encrypted and the database is vacuumed; take a backup before upgrading.
  Older backups still contain the plaintext until they expire.
- New profile setting `retention.jobboard_days` (default 365): bookings older than that after the appointment are deleted by the
  retention run, with their notes and customers without bookings.
