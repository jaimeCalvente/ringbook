"""Check a business's setup before (re)starting the service.

    uv run python -m ringbook.check                       the profile named by RINGBOOK_PROFILE
    uv run python -m ringbook.check profiles/my-shop.yaml
    uv run python -m ringbook.check --strict              warnings also fail

Run it with the same environment the service gets (for Docker: `docker compose run --rm --no-deps ringbook python -m
ringbook.check`). It prints one line per check, FAIL for what stops the service or the pilot, WARN for what needs a
decision, OK and INFO for the rest, and the URLs to enter in Twilio. The exit code is 1 when anything fails. It makes
no network call and writes nothing.
"""
from __future__ import annotations

import sqlite3
import sys
from datetime import UTC, date, datetime, timedelta

import phonenumbers
from pydantic import ValidationError

from . import health
from .config import ConfigError, Settings, env
from .profiles import calendar, load_profile
from .router import HostPolicy, HostRefused
from .store import connect


def line(level, name, detail):
    return level, name, detail


def upcoming_holidays(profile, today, count=4):
    if not profile.public_holidays:
        return []
    holidays = calendar(profile.public_holidays.country, profile.public_holidays.subdiv)
    found = []
    for offset in range(366):
        day = today + timedelta(days=offset)
        name = holidays.get(day)
        if name:
            found.append(f"{day.isoformat()} {name}")
        if len(found) == count:
            break
    return found


def check_profile(profile, today):
    results = [line("OK", "profile", f"{profile.id} loads: {profile.business_name} ({', '.join(profile.languages)})"),
               line("INFO", "recording", f"mode {profile.recording.mode}, consent style {profile.recording.consent_style}")]
    if profile.public_holidays:
        results.append(line("OK", "public holidays", f"{profile.public_holidays.country}/{profile.public_holidays.subdiv}: "
                            + "; ".join(upcoming_holidays(profile, today)) + "  (check these against the local calendar)"))
    else:
        results.append(line("WARN", "public holidays", "none configured: bookings on public holidays will not be refused "
                            "(set public_holidays: {country, subdiv})"))
    future = sorted((c for c in profile.closures if (c.date or c.end) >= today), key=lambda c: c.date or c.start)
    if not profile.closures:
        results.append(line("INFO", "closures", "none (company holidays and days off go in closures)"))
    elif not future:
        results.append(line("WARN", "closures", "every closure is in the past: add this year's and next year's days"))
    else:
        first = future[0]
        results.append(line("OK", "closures", f"{len(future)} still to come, next: {first.date or first.start}"
                            f"{' ' + first.reason if first.reason else ''}"))
    if not profile.telephony.staff_numbers:
        results.append(line("FAIL", "staff numbers", "none: calls are answered with a hang-up (telephony.staff_numbers)"))
    else:
        results.append(line("OK", "staff numbers", f"{len(profile.telephony.staff_numbers)} to ring, "
                            f"{profile.telephony.dial_timeout_seconds} s before voicemail"))
    if profile.voicemail.enabled:
        results.append(line("OK", "voicemail", f"prompt in {', '.join(sorted(profile.voicemail.prompt))}, up to "
                            f"{profile.voicemail.max_seconds} s"))
    else:
        results.append(line("WARN", "voicemail", "off: missed calls still reach the inbox, but callers cannot leave a message"))
    for number in profile.telephony.staff_numbers + [a for a, _ in profile.recipients("sms")]:
        parsed = phonenumbers.parse(number, profile.phone_region)
        if not phonenumbers.is_valid_number(parsed):
            results.append(line("WARN", "phone number", f"{number} does not look like a real number"))
    return results


def check_settings(settings, profile):
    results = []
    if settings.demo:
        results.append(line("FAIL", "demo mode", "RINGBOOK_DEMO is on: never use it with real calls"))
    results.append(line("OK", "keys and URL", f"public URL {settings.public_url}"))
    if not (settings.twilio_account_sid and settings.twilio_auth_token):
        results.append(line("WARN", "twilio", "RINGBOOK_TWILIO_ACCOUNT_SID / AUTH_TOKEN not set: no Twilio calls are accepted"))
    else:
        results.append(line("OK", "twilio", f"account configured, API {settings.twilio_api_base}"))
        base = settings.public_url
        results.append(line("INFO", "twilio voice URL", f"POST {base}/telephony/twilio/voice  (the number's \"A call comes in\")"))
        results.append(line("INFO", "twilio forwarding", "forward the business line to the Twilio number; the staff phones "
                            "are rung by Ringbook"))
    emails, texts = profile.recipients("email"), profile.recipients("sms")
    if not emails and not texts:
        results.append(line("WARN", "alerts", "no email or SMS recipients: staff only see the inbox"))
    if emails and not settings.smtp_host:
        results.append(line("FAIL", "email alerts", "recipients are set but RINGBOOK_SMTP_HOST is not"))
    elif emails:
        results.append(line("OK", "email alerts", f"{len(emails)} recipient(s): "
                            + ", ".join(f"{a} ({lang})" for a, lang in emails)))
    if texts and not (settings.twilio_account_sid and settings.twilio_sms_from):
        results.append(line("FAIL", "sms alerts", "recipients are set but RINGBOOK_TWILIO_SMS_FROM / Twilio are not"))
    elif texts:
        results.append(line("OK", "sms alerts", f"{len(texts)} recipient(s)"))
    policy = HostPolicy.combine(profile.model_privacy, settings.privacy_mode, settings.allowed_model_hosts)
    for name, endpoint, used in (("language model", settings.llm, settings.llm.provider != "fake"),
                                 ("speech model", settings.stt, settings.stt.provider == "openai_compatible")):
        if used:
            try:
                host = policy.check(endpoint.base_url)
                results.append(line("OK", name, f"{endpoint.provider} at {host or 'a local address'} ({policy.mode})"))
            except HostRefused as error:
                results.append(line("FAIL", name, f"refused by the privacy mode: {error}"))
    results.append(line("INFO", "model routing", f"{policy.mode}"
                        + (f", hosts {', '.join(sorted(policy.allowed_hosts))}" if policy.mode == "allowlist" else "")))
    if settings.stt.provider == "fake" or settings.llm.provider == "fake":
        results.append(line("WARN", "providers", "a fake speech or language provider is set: it only knows the sample calls"))
    return results + check_service_line(settings, profile)


def check_service_line(settings, profile):
    """The on-call alerts and the service ticket of a service line, against the mail, SMS and webhook settings."""
    service = profile.service_line
    if service is None:
        extra = sorted(set(settings.contacts) - {"after_hours_numbers"})
        if extra:
            return [line("WARN", "service line", f"on-call settings are set ({', '.join(extra)}) but the profile has no "
                         "service_line block, so they are ignored")]
        return []
    results = []
    for name, group in (("on call", service.on_call), ("backup", service.backup)):
        emails, texts = profile.recipients("email", group), profile.recipients("sms", group)
        if emails and not settings.smtp_host:
            results.append(line("FAIL", f"{name} email", "recipients are set but RINGBOOK_SMTP_HOST is not"))
        if texts and not (settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_sms_from):
            results.append(line("FAIL", f"{name} sms", "recipients are set but RINGBOOK_TWILIO_SMS_FROM / Twilio are not"))
        if emails or texts:
            results.append(line("OK", name, f"{len(texts)} SMS and {len(emails)} email recipient(s)"))
    if service.backup.empty:
        results.append(line("WARN", "backup", "no backup recipients: an escalation nobody takes is not sent on"))
    ticket = service.ticket
    if ticket.webhook and not settings.ticket_webhook_url:
        results.append(line("WARN", "ticket webhook", "on in the profile but RINGBOOK_TICKET_WEBHOOK_URL is not set"))
    elif ticket.webhook and not settings.ticket_webhook_secret:
        results.append(line("FAIL", "ticket webhook", "RINGBOOK_TICKET_WEBHOOK_SECRET is not set: tickets are not sent"))
    elif ticket.webhook:
        results.append(line("OK", "ticket webhook", f"signed POST to {settings.ticket_webhook_url}"))
    if ticket.email_to and not settings.smtp_host:
        results.append(line("FAIL", "ticket email", "recipients are set but RINGBOOK_SMTP_HOST is not"))
    if service.urgent_key:
        numbers = service.urgent_numbers or profile.telephony.after_hours_numbers
        results.append(line("OK", "urgent key", f"pressing 9 rings {len(numbers)} number(s)"))
    return results


def check_state(settings, today=None):
    results = []
    if settings.db_path.exists():
        with connect(settings.db_path) as conn:
            try:
                rows = conn.execute("SELECT role, language, disabled FROM users").fetchall()
            except sqlite3.OperationalError:  # an old or empty database: the service migrates it on start
                rows = []
        active = [r for r in rows if not r["disabled"]]
        if not any(r["role"] == "admin" for r in active):
            results.append(line("FAIL", "users", "no active admin: python -m ringbook.users add NAME \"Full name\" "
                                "--role admin --language de"))
        else:
            languages = sorted({r["language"] for r in active})
            results.append(line("OK", "users", f"{len(active)} active, languages {', '.join(languages)}"))
    else:
        results.append(line("FAIL", "users", "no database yet: start the service once, then add the staff accounts"))
    status = health.read_status(settings.data_dir)
    if status.get("last_backup_at"):
        results.append(line("OK", "backup", f"last at {status['last_backup_at']}"))
    else:
        results.append(line("WARN", "backup", "none recorded yet (deploy/backup.sh, docs/operations.md)"))
    if status.get("last_drill_at"):
        results.append(line("OK", "restore drill", f"last at {status['last_drill_at']}"))
    else:
        results.append(line("WARN", "restore drill", "none recorded yet: do one before the pilot goes live"))
    return results


def run_checks(settings, profile, today=None):
    today = today or datetime.now(UTC).date()
    return [*check_profile(profile, today), *check_settings(settings, profile), *check_state(settings, today)]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    strict = "--strict" in argv
    names = [a for a in argv if not a.startswith("--")]
    source = names[0] if names else env("PROFILE", "appliance-repair-berlin")
    results = []
    try:
        settings, problems = Settings.from_env(), []
    except ConfigError as error:
        settings, problems = None, error.problems
    try:
        # The environment's on-call contacts go into the profile before it is checked, as the service does.
        profile = load_profile(source, settings.contacts if settings else None)
    except (OSError, ValidationError, ValueError) as error:
        print(f"{'FAIL':<5} profile: {str(error).splitlines()[0]}")
        return 1
    if settings is None:
        results = [line("FAIL", "settings", problem) for problem in problems]
        results += check_profile(profile, date.today())
    else:
        results = run_checks(settings, profile)
    for level, name, detail in results:
        print(f"{level:<5} {name}: {detail}")
    fails = sum(r[0] == "FAIL" for r in results)
    warns = sum(r[0] == "WARN" for r in results)
    print(f"\n{fails} failed, {warns} warnings")
    return 1 if fails or (strict and warns) else 0


if __name__ == "__main__":
    raise SystemExit(main())
