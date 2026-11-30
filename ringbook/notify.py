"""Staff alerts: always the in-app inbox, optionally email and a chat webhook.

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
        if self.profile.notifications.email_to and self.settings.smtp_host:
            channels.append("email")
        if self.profile.notifications.chat_webhook and self.settings.chat_webhook_url:
            channels.append("chat")
        return channels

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

    def _email(self, text):
        message = EmailMessage()
        message["From"] = self.settings.smtp_from
        message["To"] = ", ".join(self.profile.notifications.email_to)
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
