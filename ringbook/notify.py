"""Staff alerts: always the in-app inbox, optionally email, SMS and a chat webhook.

Alerts carry the reason and a link to the call, never transcript text or the caller's number,
so personal data does not spread into mailboxes and chat histories.
"""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

import httpx

from .store import connect, now_iso

log = logging.getLogger("ringbook.notify")


def alert_text(profile, call_id, reason, public_url):
    link = f"{public_url}/calls/{call_id}"
    return f"{profile.business_name}: a call needs attention. {reason}. Open the call: {link}", link


class Notifier:
    def __init__(self, settings, profile, *, transport=None):
        self.settings = settings
        self.profile = profile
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

    def alert(self, call_id, reason):
        """Record the alert once per call and send it on each channel that has not had it yet."""
        with connect(self.settings.db_path, write=True) as conn:
            conn.execute(
                "INSERT INTO alerts (call_id, reason, created_at) VALUES (?, ?, ?)"
                " ON CONFLICT(call_id) DO UPDATE SET reason=excluded.reason, resolved_at=NULL",
                (call_id, reason, now_iso()),
            )
            sent = {row["channel"] for row in conn.execute(
                "SELECT channel FROM deliveries WHERE call_id=? AND status='sent'", (call_id,))}
        text, link = alert_text(self.profile, call_id, reason, self.settings.public_url)
        for channel in self.channels():
            if channel == "inbox" or channel in sent:
                continue
            try:
                if channel == "email":
                    self._email(text)
                elif channel == "sms":
                    for number, _ in self.profile.recipients("sms"):
                        self._sms(number, text)
                else:
                    self._chat(text, link)
                status, detail = "sent", ""
            except (OSError, smtplib.SMTPException, httpx.HTTPError) as error:
                status, detail = "failed", type(error).__name__
                log.warning("Alert for call %s on %s failed: %s", call_id, channel, detail)
            with connect(self.settings.db_path, write=True) as conn:
                conn.execute(
                    "INSERT INTO deliveries (call_id, channel, status, detail, attempted_at) VALUES (?, ?, ?, ?, ?)"
                    " ON CONFLICT(call_id, channel) DO UPDATE SET status=excluded.status, detail=excluded.detail,"
                    " attempted_at=excluded.attempted_at",
                    (call_id, channel, status, detail, now_iso()),
                )

    def _sms(self, to, body):
        """One text message through the Twilio Messages API (the account that carries the calls)."""
        s = self.settings
        response = self.client.post(f"{s.twilio_api_base}/2010-04-01/Accounts/{s.twilio_account_sid}/Messages.json",
                                    data={"From": s.twilio_sms_from, "To": to, "Body": body[:600]},
                                    auth=(s.twilio_account_sid, s.twilio_auth_token))
        response.raise_for_status()

    def sms_caller(self, call_id, number, language=None):
        """The optional booking link for a caller nobody answered. Off unless the profile turns it on; sent once."""
        rules = self.profile.missed_call
        if not (rules.sms_booking_link and number and self.sms_ready()):
            return False
        with connect(self.settings.db_path) as conn:
            done = conn.execute("SELECT 1 FROM deliveries WHERE call_id=? AND channel='caller_sms'",
                                (call_id,)).fetchone()
        if done:
            return False
        language = language if language in rules.sms_text else self.profile.language
        body = f"{rules.sms_text[language].strip()} {rules.booking_url}"
        try:
            self._sms(number, body)
            status, detail = "sent", ""
        except (OSError, httpx.HTTPError) as error:
            status, detail = "failed", type(error).__name__
            log.warning("Booking link SMS for call %s failed: %s", call_id, detail)
        with connect(self.settings.db_path, write=True) as conn:
            conn.execute("INSERT OR REPLACE INTO deliveries (call_id, channel, status, detail, attempted_at)"
                         " VALUES (?, 'caller_sms', ?, ?, ?)", (call_id, status, detail, now_iso()))
        return status == "sent"

    def _email(self, text):
        message = EmailMessage()
        message["From"] = self.settings.smtp_from
        message["To"] = ", ".join(address for address, _ in self.profile.recipients("email"))
        message["Subject"] = f"Ringbook: a call needs attention ({self.profile.business_name})"
        message.set_content(text)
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
