"""Service tickets: what a service line hands to the customer's own ticketing, ERP or paging system.

Ringbook does not know that system. It writes one ticket per call, in two universal forms the profile chooses
(service_line.ticket):

- a signed JSON POST to RINGBOOK_TICKET_WEBHOOK_URL, signed like the booking webhook (X-Ringbook-Timestamp and
  X-Ringbook-Signature, HMAC-SHA256 with RINGBOOK_TICKET_WEBHOOK_SECRET), with an Idempotency-Key header;
- an email with the machine and fault details and a link to the call, never the caller's name or number.

A ticket is written each time the call reaches an outcome (booked, needs staff, escalated) and when an engineer
takes an escalation. Each write is a new revision of the same ticket (ticket.upsert with the call id and the
revision), so a receiver keeps the latest. A failed POST is retried by the background worker with the same key.
"""
from __future__ import annotations

import json
import logging
import smtplib
from datetime import UTC, datetime, timedelta

import httpx

from . import i18n
from .escalation import reasons_of
from .notify import PRIVATE_TYPES
from .signing import signed_headers
from .store import connect, now_iso

log = logging.getLogger("ringbook.tickets")
RETRY_FOR = timedelta(hours=24)


class TicketSender:
    def __init__(self, settings, profile, vault, notifier, *, transport=None):
        self.settings = settings
        self.profile = profile
        self.vault = vault
        self.notifier = notifier
        self.client = httpx.Client(timeout=20, transport=transport, follow_redirects=False)

    @property
    def config(self):
        line = self.profile.service_line
        return line.ticket if line else None

    def webhook_ready(self):
        config = self.config
        return bool(config and config.webhook and self.settings.ticket_webhook_url
                    and self.settings.ticket_webhook_secret)

    def ticket(self, row, revision):
        """The ticket for a call row: outcome, escalation, accepted values, summary and a link."""
        meta = json.loads(row["meta"])
        fields = (self.vault.decrypt_json(row["extraction_enc"]) or {}).get("fields", {})
        record = meta.get("escalation") or {}
        escalated = bool(reasons_of(meta))
        outcome = "escalated" if escalated and row["state"] == "needs_staff" else row["state"]
        return {
            "id": row["id"],
            "revision": revision,
            "business": self.profile.id,
            "outcome": outcome,
            "call_type": row["call_type"],
            "started_at": row["started_at"],
            "language": row["language"],
            "reasons": json.loads(row["reasons"]),
            "escalation": {"reasons": reasons_of(meta), "at": record.get("at"), "taken_by": record.get("taken_by"),
                           "taken_at": record.get("taken_at")} if escalated else None,
            "booking_ref": row["booking_ref"],
            "fields": {name: f["value"] for name, f in fields.items() if f.get("status") == "accepted"},
            "summary": self.vault.decrypt_text(row["summary_enc"]),
            "link": f"{self.settings.public_url}/calls/{row['id']}",
        }

    def send(self, call_id, *, email=True):
        """Write the next revision of the call's ticket. email=False skips the email (an engineer taking the call
        is news for the ticketing system, not for the service desk's mailbox)."""
        config = self.config
        if not config or not (self.webhook_ready() or config.email_to):
            return None
        with connect(self.settings.db_path, write=True) as conn:
            row = conn.execute("SELECT * FROM calls WHERE id=?", (call_id,)).fetchone()
            if row is None:
                return None
            meta = json.loads(row["meta"])
            revision = int(meta.get("ticket_revision", 0)) + 1
            meta["ticket_revision"] = revision
            conn.execute("UPDATE calls SET meta=? WHERE id=?", (json.dumps(meta), call_id))
            row = conn.execute("SELECT * FROM calls WHERE id=?", (call_id,)).fetchone()
        ticket = self.ticket(row, revision)
        if self.webhook_ready():
            self.post(ticket)
        if email and config.email_to and self.settings.smtp_host:
            self.email(ticket)
        return ticket

    def post(self, ticket):
        channel = f"ticket:{ticket['revision']}:webhook"
        body = json.dumps({"action": "ticket.upsert", "ticket": ticket}, ensure_ascii=False, sort_keys=True).encode()
        headers = {"Content-Type": "application/json", **signed_headers(self.settings.ticket_webhook_secret, body),
                   "Idempotency-Key": f"{ticket['id']}:ticket:{ticket['revision']}"}
        try:
            response = self.client.post(self.settings.ticket_webhook_url, content=body, headers=headers)
            response.raise_for_status()
            status, detail = "sent", ""
        except httpx.HTTPError as error:
            status, detail = "failed", type(error).__name__
            log.warning("Ticket for call %s could not be delivered: %s", ticket["id"], detail)
        self.record(ticket["id"], channel, status, detail, body.decode())
        return status == "sent"

    def email(self, ticket):
        for number, (address, lang) in enumerate(self.profile.recipients("email", self.config)):
            channel = f"ticket:{ticket['revision']}:email:{number}"
            subject, body = self.email_text(ticket, lang)
            try:
                self.notifier._email(address, subject, body)
                status, detail = "sent", ""
            except (OSError, smtplib.SMTPException) as error:
                status, detail = "failed", type(error).__name__
                log.warning("Ticket email for call %s failed: %s", ticket["id"], detail)
            self.record(ticket["id"], channel, status, detail)

    def email_text(self, ticket, lang):
        """The ticket as an email: outcome, reasons, machine and fault details, link. No name or number."""
        terms = i18n.terms_for(self.profile, lang)
        outcome = i18n.t(f"mail.ticket.{ticket['outcome']}", lang)
        lines = [i18n.t("mail.ticket.first", lang, business=self.profile.business_name, outcome=outcome)]
        lines += [f"- {i18n.localize(reason, lang, terms)}" for reason in ticket["reasons"]]
        for spec in self.profile.fields:
            value = ticket["fields"].get(spec.name)
            if value is None or spec.name == "name" or spec.type in PRIVATE_TYPES:
                continue
            option = next((o for o in spec.options if o.value == value), None)
            lines.append(f"{spec.labels.get(lang) or spec.name}: "
                         f"{(option.labels.get(lang) or option.label) if option else value}")
        when = datetime.fromisoformat(ticket["started_at"]).astimezone(self.profile.zone)
        lines.append(i18n.t("mail.call_time", lang, time=f"{when:%Y-%m-%d %H:%M}"))
        lines.append(i18n.t("mail.open_call", lang, link=ticket["link"]))
        subject = i18n.t("mail.ticket.subject", lang, outcome=outcome, business=self.profile.business_name)
        return subject, "\n".join(lines)

    def record(self, call_id, channel, status, detail, body=None):
        with connect(self.settings.db_path, write=True) as conn:
            conn.execute(
                "INSERT INTO deliveries (call_id, channel, status, detail, attempted_at) VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT(call_id, channel) DO UPDATE SET status=excluded.status, detail=excluded.detail,"
                " attempted_at=excluded.attempted_at", (call_id, channel, status, detail, now_iso()))
            if body is not None and status == "failed":
                # The exact body, so the retry sends the same revision with the same key (kept encrypted).
                meta = json.loads(conn.execute("SELECT meta FROM calls WHERE id=?", (call_id,)).fetchone()["meta"])
                meta.setdefault("ticket_unsent", {})[channel] = self.vault.encrypt_text(body)
                conn.execute("UPDATE calls SET meta=? WHERE id=?", (json.dumps(meta), call_id))

    def retry_failed(self, now=None):
        """Send again the ticket POSTs that failed in the last 24 hours. Returns how many went through."""
        if not self.webhook_ready():
            return 0
        since = ((now or datetime.now(UTC)) - RETRY_FOR).isoformat(timespec="seconds")
        with connect(self.settings.db_path) as conn:
            rows = conn.execute(
                "SELECT d.call_id, d.channel, c.meta FROM deliveries d JOIN calls c ON c.id = d.call_id"
                " WHERE d.status='failed' AND d.channel LIKE 'ticket:%:webhook' AND d.attempted_at >= ?"
                " AND c.profile_id=?", (since, self.profile.id)).fetchall()
        done = 0
        for row in rows:
            stored = json.loads(row["meta"]).get("ticket_unsent", {}).get(row["channel"])
            if not stored:
                continue
            ticket = json.loads(self.vault.decrypt_text(stored))["ticket"]
            if self.post(ticket):
                done += 1
                with connect(self.settings.db_path, write=True) as conn:
                    meta = json.loads(conn.execute("SELECT meta FROM calls WHERE id=?",
                                                   (row["call_id"],)).fetchone()["meta"])
                    meta.get("ticket_unsent", {}).pop(row["channel"], None)
                    conn.execute("UPDATE calls SET meta=? WHERE id=?", (json.dumps(meta), row["call_id"]))
        return done
