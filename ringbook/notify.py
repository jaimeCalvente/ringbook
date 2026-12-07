"""Staff alerts: always the in-app inbox, optionally email, SMS and a chat webhook.

Alerts carry the reason and a link to the call, never transcript text or the caller's number,
so personal data does not spread into mailboxes and chat histories.

Each recipient gets the alert in their own language (profile notifications.email_to and sms_to take
{address, language}); the chat webhook uses the profile's first language. The kinds are: a call that needs
attention, a callback to make, a caller who declined recording, a voicemail, a call that failed and (when the
profile asks for it) every booking made on its own.

On a service line, escalated calls also go to the on-call engineer (escalation alerts): a short one straight after
transcription when urgent words were heard, the full one with the machine and fault details once they are checked,
and one to the backup list when nobody has taken the call in time. They never carry the caller's name, number or
words; only values the checks accepted, and only when the profile allows details.
"""
from __future__ import annotations

import json
import logging
import smtplib
from datetime import datetime
from email.message import EmailMessage

import httpx

from . import i18n
from .escalation import reasons_of
from .store import connect, now_iso

log = logging.getLogger("ringbook.notify")


def alert_kind(row):
    """What kind of alert a call row is, for the headline."""
    meta = json.loads(row["meta"])
    if row["state"] == "failed":
        return "failed"
    if meta.get("recording_declined"):
        return "objection"
    if meta.get("voicemail"):
        return "voicemail"
    if row["call_type"] == "callback":
        return "callback"
    return "attention"


ESCALATION_KINDS = ("escalation_early", "escalation", "escalation_backup")
# Never in an alert, whatever the profile says: who called and how to reach them, and where they live.
PRIVATE_TYPES = {"phone", "address", "date_window"}


class Notifier:
    def __init__(self, settings, profile, *, transport=None, vault=None):
        self.settings = settings
        self.profile = profile
        self.vault = vault
        self.client = httpx.Client(timeout=10, transport=transport, follow_redirects=False)

    def channels(self):
        channels = ["inbox"]
        if self.profile.recipients("email") and self.settings.smtp_host:
            channels.append("email")
        if self.profile.notifications.chat_webhook and self.settings.chat_webhook_url:
            channels.append("chat")
        if self.profile.recipients("sms") and self.sms_ready():
            channels.append("sms")
        return channels

    def sms_ready(self):
        s = self.settings
        return bool(s.twilio_account_sid and s.twilio_auth_token and s.twilio_sms_from)

    # Texts -----------------------------------------------------------------------------------------------------

    def text(self, kind, call_id, reason, lang, spoken=None):
        """The alert in one language: (subject, body, link). The reason is a server message and is translated.
        spoken is the language the caller used, when known; a voicemail alert says which one to call back in."""
        link = f"{self.settings.public_url}/calls/{call_id}"
        headline = i18n.t(f"mail.headline.{kind}", lang)
        reason = i18n.localize(reason, lang, i18n.terms_for(self.profile, lang))
        name = self.profile.business_name
        body = i18n.t("mail.body", lang, business=name, headline=headline, reason=reason, link=link)
        if kind == "voicemail" and spoken:
            body += "\n" + i18n.t("mail.language_line", lang, language=i18n.t(f"lang.name.{spoken}", lang))
        return i18n.t("mail.subject", lang, headline=headline, business=name), body, link

    # Sending ---------------------------------------------------------------------------------------------------

    def alert(self, call_id, reason, kind=None):
        """Record the alert once per call and send it on each channel that has not had it yet."""
        with connect(self.settings.db_path, write=True) as conn:
            conn.execute(
                "INSERT INTO alerts (call_id, reason, created_at) VALUES (?, ?, ?)"
                " ON CONFLICT(call_id) DO UPDATE SET reason=excluded.reason, resolved_at=NULL",
                (call_id, reason, now_iso()),
            )
            row = conn.execute("SELECT state, call_type, meta, language FROM calls WHERE id=?", (call_id,)).fetchone()
            kind = kind or (alert_kind(row) if row else "attention")
            # A voicemail is a second alert for a call that already alerted "callback needed": it goes out again.
            prefix = "voicemail:" if kind == "voicemail" else ""
            sent = {r["channel"].removeprefix(prefix) for r in conn.execute(
                "SELECT channel FROM deliveries WHERE call_id=? AND status='sent'", (call_id,))
                if (r["channel"].startswith(prefix) if prefix else ":" not in r["channel"])}
        self.deliver(call_id, reason, kind, sent, prefix=prefix, spoken=row["language"] if row else None)

    def booking(self, call_id, starts_at):
        """Tell staff about a booking made on its own (only when the profile has booking_alerts on)."""
        if not self.profile.notifications.booking_alerts:
            return
        with connect(self.settings.db_path) as conn:
            sent = {row["channel"].removeprefix("booking:") for row in conn.execute(
                "SELECT channel FROM deliveries WHERE call_id=? AND status='sent'", (call_id,))
                if row["channel"].startswith("booking:")}
        self.deliver(call_id, f"@booking {starts_at}", "booking", sent, prefix="booking:")

    def reason_for(self, reason, lang):
        if reason.startswith("@booking "):
            when = datetime.fromisoformat(reason.removeprefix("@booking "))
            time = f"{when:%H:%M}" if "T" in reason else None
            return i18n.t("mail.booking_reason", lang, when=i18n.short_date(when.date(), lang, time))
        return reason

    def deliver(self, call_id, reason, kind, sent, prefix="", spoken=None):
        for channel in self.channels():
            if channel == "inbox" or channel in sent:
                continue
            try:
                if channel == "email":
                    for address, lang in self.profile.recipients("email"):
                        self._email(address, *self.text(kind, call_id, self.reason_for(reason, lang), lang, spoken)[:2])
                elif channel == "sms":
                    for number, lang in self.profile.recipients("sms"):
                        self._sms(number, self.text(kind, call_id, self.reason_for(reason, lang), lang, spoken)[1])
                else:
                    lang = self.profile.language
                    _, body, link = self.text(kind, call_id, self.reason_for(reason, lang), lang, spoken)
                    self._chat(body, link)
                status, detail = "sent", ""
            except (OSError, smtplib.SMTPException, httpx.HTTPError) as error:
                status, detail = "failed", type(error).__name__
                log.warning("Alert for call %s on %s failed: %s", call_id, channel, detail)
            with connect(self.settings.db_path, write=True) as conn:
                conn.execute(
                    "INSERT INTO deliveries (call_id, channel, status, detail, attempted_at) VALUES (?, ?, ?, ?, ?)"
                    " ON CONFLICT(call_id, channel) DO UPDATE SET status=excluded.status, detail=excluded.detail,"
                    " attempted_at=excluded.attempted_at",
                    (call_id, prefix + channel, status, detail, now_iso()),
                )

    # On-call escalation ---------------------------------------------------------------------------------------

    def escalation(self, call_id, kind="escalation"):
        """Alert the on-call engineer (or the backup list) about an escalated call, once per recipient."""
        line = self.profile.service_line
        if not line or kind not in ESCALATION_KINDS:
            return
        group = line.backup if kind == "escalation_backup" else line.on_call
        with connect(self.settings.db_path) as conn:
            row = conn.execute("SELECT meta, started_at, extraction_enc FROM calls WHERE id=?", (call_id,)).fetchone()
            sent = {r["channel"] for r in conn.execute(
                "SELECT channel FROM deliveries WHERE call_id=? AND status='sent' AND channel LIKE ?",
                (call_id, f"{kind}:%"))}
        if row is None:
            return
        reasons = reasons_of(json.loads(row["meta"]))
        details = self.alert_details(row) if kind != "escalation_early" and line.alert_details else {}
        targets = []
        if self.settings.smtp_host:
            targets += [("email", n, address, lang)
                        for n, (address, lang) in enumerate(self.profile.recipients("email", group))]
        if self.sms_ready():
            targets += [("sms", n, address, lang)
                        for n, (address, lang) in enumerate(self.profile.recipients("sms", group))]
        if group.chat_webhook and self.settings.chat_webhook_url:
            targets.append(("chat", 0, None, self.profile.language))
        for channel, number, address, lang in targets:
            name = f"{kind}:{channel}:{number}"
            if name in sent:
                continue
            subject, body, link = self.escalation_text(kind, call_id, reasons, details, row["started_at"], lang)
            try:
                if channel == "email":
                    self._email(address, subject, body)
                elif channel == "sms":
                    self._sms(address, body)
                else:
                    self._chat(body, link)
                status, detail = "sent", ""
            except (OSError, smtplib.SMTPException, httpx.HTTPError) as error:
                status, detail = "failed", type(error).__name__
                log.warning("Escalation for call %s on %s failed: %s", call_id, channel, detail)
            with connect(self.settings.db_path, write=True) as conn:
                conn.execute(
                    "INSERT INTO deliveries (call_id, channel, status, detail, attempted_at) VALUES (?, ?, ?, ?, ?)"
                    " ON CONFLICT(call_id, channel) DO UPDATE SET status=excluded.status, detail=excluded.detail,"
                    " attempted_at=excluded.attempted_at", (call_id, name, status, detail, now_iso()))

    def alert_details(self, row):
        """The accepted values an alert may show, by field name (never names, numbers, addresses or dates)."""
        if self.vault is None:
            return {}
        fields = (self.vault.decrypt_json(row["extraction_enc"]) or {}).get("fields", {})
        return {spec.name: fields[spec.name]["value"] for spec in self.profile.fields
                if spec.name != "name" and spec.type not in PRIVATE_TYPES
                and fields.get(spec.name, {}).get("status") == "accepted"}

    def escalation_text(self, kind, call_id, reasons, details, started_at, lang):
        """(subject, body, link) of an escalation alert in one language."""
        link = f"{self.settings.public_url}/calls/{call_id}"
        terms = i18n.terms_for(self.profile, lang)
        headline = i18n.t(f"mail.headline.{kind}", lang)
        name = self.profile.business_name
        reason = "; ".join(i18n.localize(r, lang, terms) for r in reasons) or i18n.t("mail.headline.attention", lang)
        lines = [i18n.t("mail.escalation_line", lang, business=name, headline=headline, reason=reason)]
        for spec in self.profile.fields:
            if spec.name not in details:
                continue
            value = details[spec.name]
            option = next((o for o in spec.options if o.value == value), None)
            shown = (option.labels.get(lang) or option.label) if option else value
            lines.append(f"{spec.labels.get(lang) or spec.name}: {shown}")
        when = datetime.fromisoformat(started_at).astimezone(self.profile.zone)
        lines.append(i18n.t("mail.call_time", lang, time=f"{when:%Y-%m-%d %H:%M}"))
        lines.append(i18n.t("mail.open_call", lang, link=link))
        return i18n.t("mail.subject", lang, headline=headline, business=name), "\n".join(lines), link

    def _sms(self, to, body):
        """One text message through the Twilio Messages API (the account that carries the calls)."""
        s = self.settings
        response = self.client.post(f"{s.twilio_api_base}/2010-04-01/Accounts/{s.twilio_account_sid}/Messages.json",
                                    data={"From": s.twilio_sms_from, "To": to, "Body": body[:600]},
                                    auth=(s.twilio_account_sid, s.twilio_auth_token))
        response.raise_for_status()

    def sms_caller(self, call_id, number, language=None, kind="booking_link"):
        """A text to the caller, in their language: the optional booking link after a missed call, or the thank-you
        after a voicemail. Off unless the profile turns it on; each kind is sent once per call."""
        rules = self.profile.missed_call
        enabled = rules.sms_booking_link if kind == "booking_link" else rules.sms_voicemail_ack
        if not (enabled and number and self.sms_ready()):
            return False
        channel = "caller_sms" if kind == "booking_link" else "caller_ack_sms"
        with connect(self.settings.db_path) as conn:
            done = conn.execute("SELECT 1 FROM deliveries WHERE call_id=? AND channel=?", (call_id, channel)).fetchone()
        if done:
            return False
        texts = rules.sms_text if kind == "booking_link" else rules.voicemail_ack_text
        language = language if language in texts else self.profile.language
        body = texts[language].strip()
        if kind == "booking_link":
            body = f"{body} {rules.booking_url}"
        try:
            self._sms(number, body)
            status, detail = "sent", ""
        except (OSError, httpx.HTTPError) as error:
            status, detail = "failed", type(error).__name__
            log.warning("Text to the caller for call %s failed: %s", call_id, detail)
        with connect(self.settings.db_path, write=True) as conn:
            conn.execute("INSERT OR REPLACE INTO deliveries (call_id, channel, status, detail, attempted_at)"
                         " VALUES (?, ?, ?, ?, ?)", (call_id, channel, status, detail, now_iso()))
        return status == "sent"

    def _email(self, to, subject, body):
        message = EmailMessage()
        message["From"] = self.settings.smtp_from
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=10) as smtp:
            if self.settings.smtp_starttls:
                smtp.starttls()
            if self.settings.smtp_user:
                smtp.login(self.settings.smtp_user, self.settings.smtp_password)
            smtp.send_message(message)

    def _chat(self, text, link):
        # "text" is understood by Slack and by Teams incoming webhooks; "link" is there for other tools.
        response = self.client.post(self.settings.chat_webhook_url, json={"text": text, "link": link})
        response.raise_for_status()
