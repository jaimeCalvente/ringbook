"""The call pipeline: one row per call, moved forward one persisted step at a time.

The states, in order, are received, stored, transcribed, classified, extracted, checked and
booked. A call can also stop at needs_staff, ignored or failed.

Every step writes its result and the next state in one transaction, guarded by the state it
started from, so running a call twice (a re-delivered webhook, a restart, two workers) never
repeats a finished step. A lease stops two workers from running the same call at once.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import escalation, language as detection, prompts
from .destinations import CustomerConflict, DestinationError
from .evidence import (
    CURRENCIES,
    Rejected,
    Transcript,
    check_confirmation,
    check_fields,
    field_label,
    identifier_form,
    parse_amount,
    parse_window,
)
from .geocode import NoGeocoder
from .privacy import number_hash, to_e164
from .router import HostRefused, ModelError, ModelUnavailable, ask
from .store import FINAL_STATES, connect, now_iso

log = logging.getLogger("ringbook.pipeline")
MAX_ATTEMPTS = 3
LEASE_SECONDS = 600


class Retry(Exception):
    """A step failed in a way that may work later (network, a busy endpoint)."""


class Stop(Exception):
    """A step cannot go on; the call fails and staff are told."""


@dataclass
class Services:
    settings: object
    profile: object
    vault: object
    llm: object
    stt: object
    destination: object
    notifier: object
    policy: object
    twilio: object = None
    geocoder: object = None
    tickets: object = None  # the service ticket sender of a service line (ringbook/tickets.py)

    @property
    def db(self):
        return self.settings.db_path


@dataclass
class Call:
    row: dict
    services: Services

    def __getattr__(self, name):
        try:
            return self.row[name]
        except KeyError:
            raise AttributeError(name) from None

    @property
    def meta(self):
        return json.loads(self.row["meta"])

    @property
    def started(self):
        return datetime.fromisoformat(self.row["started_at"])

    @property
    def caller(self):
        return self.services.vault.decrypt_text(self.row["caller_enc"])

    def decrypt_json(self, column):
        return self.services.vault.decrypt_json(self.row[column])


def new_call_id():
    return secrets.token_hex(6)


def audio_path(services, name):
    return Path(services.settings.audio_dir) / name


def write_audio(services, call_id, audio: bytes):
    folder = Path(services.settings.audio_dir)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{call_id}.enc"
    temporary = folder / f"{name}.part"
    temporary.write_bytes(services.vault.encrypt(audio))
    temporary.replace(folder / name)
    return name


def delete_audio(services, name):
    if name:
        audio_path(services, name).unlink(missing_ok=True)


def ingest(services, *, source, external_id, caller, called, started_at, duration, audio=None, meta=None):
    """Create the call row once. Returns (call_id, created); a repeat delivery returns the first call."""
    region = services.profile.phone_region
    e164 = to_e164(caller, region)
    with connect(services.db, write=True) as conn:
        existing = conn.execute("SELECT id FROM calls WHERE source=? AND external_id=?",
                                (source, external_id)).fetchone()
        if existing:
            return existing["id"], False
        call_id = new_call_id()
        audio_file = write_audio(services, call_id, audio) if audio else None
        stamp = now_iso()
        conn.execute(
            "INSERT INTO calls (id, source, external_id, profile_id, state, caller_enc, caller_hash, called_number,"
            " started_at, duration_seconds, audio_file, meta, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, 'received', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (call_id, source, external_id, services.profile.id, services.vault.encrypt_text(e164),
             number_hash(services.settings.hash_key, e164) if e164 else None, to_e164(called, region) or called,
             started_at.astimezone(UTC).isoformat(timespec="seconds"), int(duration), audio_file,
             json.dumps(meta or {}), stamp, stamp),
        )
        conn.execute("INSERT INTO call_events (call_id, state, at) VALUES (?, 'received', ?)", (call_id, stamp))
    log.info("Call %s received from %s", call_id, source)
    return call_id, True


class Pipeline:
    def __init__(self, services):
        self.services = services
        self.steps = {
            "received": self.store,
            "stored": self.transcribe,
            "transcribed": self.classify,
            "classified": self.extract,
            "extracted": self.check,
            "checked": self.book,
        }

    # Running ---------------------------------------------------------------

    def load(self, call_id):
        with connect(self.services.db) as conn:
            row = conn.execute("SELECT * FROM calls WHERE id=?", (call_id,)).fetchone()
        return Call(dict(row), self.services) if row else None

    def claim(self, call_id):
        with connect(self.services.db, write=True) as conn:
            cursor = conn.execute(
                "UPDATE calls SET lease_until=? WHERE id=? AND (lease_until IS NULL OR lease_until < ?)",
                (time.time() + LEASE_SECONDS, call_id, time.time()),
            )
            return cursor.rowcount == 1

    def release(self, call_id):
        with connect(self.services.db, write=True) as conn:
            conn.execute("UPDATE calls SET lease_until=NULL WHERE id=?", (call_id,))

    def run(self, call_id):
        """Move the call forward until it reaches a final state or has to wait for a retry."""
        call = self.load(call_id)
        if call is None or call.profile_id != self.services.profile.id or not self.claim(call_id):
            return call.state if call else None
        try:
            while True:
                call = self.load(call_id)
                if call.state in FINAL_STATES:
                    return call.state
                try:
                    self.steps[call.state](call)
                except Retry as problem:
                    return self.retry_later(call, str(problem))
                except Stop as problem:
                    self.fail(call, str(problem))
        finally:
            self.release(call_id)

    def pending(self, now=None):
        """Calls that stopped part-way (a restart, a failed attempt), once their wait is over.

        After a failed attempt the call waits two minutes, then four, before the next try.
        """
        now = now or datetime.now(UTC)
        with connect(self.services.db) as conn:
            rows = conn.execute(
                "SELECT id, attempts, updated_at FROM calls WHERE state NOT IN ('booked','needs_staff','ignored',"
                "'failed') AND profile_id=? AND (lease_until IS NULL OR lease_until < ?) ORDER BY created_at",
                (self.services.profile.id, time.time())).fetchall()
        return [row["id"] for row in rows
                if now - datetime.fromisoformat(row["updated_at"]) >= timedelta(minutes=2 * row["attempts"])]

    def advance(self, call, new_state, *, actor="ringbook", **columns):
        """Persist a step's result and the next state, but only if nobody moved the call meanwhile."""
        columns = {**columns, "state": new_state, "updated_at": now_iso()}
        assignments = ", ".join(f"{name}=?" for name in columns)
        with connect(self.services.db, write=True) as conn:
            cursor = conn.execute(f"UPDATE calls SET {assignments} WHERE id=? AND state=?",
                                  (*columns.values(), call.id, call.state))
            if cursor.rowcount != 1:
                raise Stop("the call was changed by another process")
            if new_state != call.state:
                conn.execute("INSERT INTO call_events (call_id, state, at, actor) VALUES (?, ?, ?, ?)",
                             (call.id, new_state, columns["updated_at"], actor))
        call.row.update(columns)

    def retry_later(self, call, problem):
        attempts = call.attempts + 1
        if attempts >= MAX_ATTEMPTS:
            self.fail(call, f"gave up after {attempts} attempts: {problem}")
            return "failed"
        with connect(self.services.db, write=True) as conn:
            conn.execute("UPDATE calls SET attempts=?, last_error=?, updated_at=? WHERE id=?",
                         (attempts, problem, now_iso(), call.id))
        log.warning("Call %s will be retried (%s)", call.id, problem)
        return call.state

    def fail(self, call, problem):
        meta = {**call.meta, "resume_state": call.state}
        self.advance(call, "failed", last_error=problem, meta=json.dumps(meta),
                     reasons=json.dumps([f"Processing failed: {problem}"]))
        self.services.notifier.alert(call.id, f"Processing failed at the {meta['resume_state']} step")

    def to_staff(self, call, reasons, **columns):
        if call.meta.get("missed"):
            # A missed call stays a callback whatever the model said about the voicemail: only a booking that
            # passes every check may change its type (found by kit-bench: a voicemail classified as a booking
            # that then failed its checks lost the callback type).
            columns["call_type"] = "callback"
            if not reasons[0].startswith("Missed call"):
                reasons = ["Missed call: nobody answered, a callback is needed", *reasons]
        escalated = escalation.reasons_of(call.meta) if self.services.profile.service_line else []
        if escalated:
            # An escalated call says why first, whatever else holds it.
            reasons = [*escalated, *[r for r in reasons if r not in escalated]]
        self.advance(call, "needs_staff", reasons=json.dumps(reasons), **columns)
        summary = reasons[0] if len(reasons) == 1 else f"{reasons[0]} (and {len(reasons) - 1} more)"
        self.services.notifier.alert(call.id, summary)
        if escalated:
            self.services.notifier.escalation(call.id)
        self.send_ticket(call)

    def escalate(self, call, reasons, *, early=False):
        """Add reasons to the call's escalation record (a service line only). Returns whether the call is escalated."""
        if not self.services.profile.service_line:
            return False
        if reasons:
            self.record(call, meta=json.dumps(escalation.merge(call.meta, reasons, early=early)))
        return bool(escalation.reasons_of(call.meta))

    def send_ticket(self, call):
        tickets = self.services.tickets
        if tickets is not None and self.services.profile.service_line:
            tickets.send(call.id)

    def ignore(self, call, reason, **columns):
        """Spam: keep only minimal metadata and delete audio and transcript now."""
        delete_audio(self.services, call.audio_file)
        stamp = now_iso()
        self.advance(call, "ignored", reasons=json.dumps([reason]), audio_file=None,
                     audio_deleted_at=stamp if call.audio_file else None, transcript_enc=None,
                     transcript_deleted_at=stamp if call.transcript_enc else None, classification_enc=None,
                     summary_enc=None, **columns)
        self.resolve_alert(call)

    # Steps -----------------------------------------------------------------

    def store(self, call):
        profile = self.services.profile
        caller = call.caller
        blocked = {to_e164(n, profile.phone_region) for n in profile.spam.blocked_numbers}
        spam_reason = None
        if caller and caller in blocked:
            spam_reason = "Blocked number"
        elif call.duration_seconds < profile.spam.min_duration_seconds and not call.meta.get("missed"):
            # (a short voicemail still needs a callback, so the length rule does not apply to missed calls)
            spam_reason = f"Shorter than {profile.spam.min_duration_seconds} seconds"
        twilio = call.source == "twilio" and self.services.twilio
        if spam_reason:
            if twilio:
                self.delete_remote(call)
            self.ignore(call, spam_reason)
            return
        audio_file = call.audio_file
        if not audio_file and twilio:
            try:
                audio = self.services.twilio.download(call.meta)
            except OSError as error:
                raise Retry(f"recording download failed: {error}") from None
            audio_file = write_audio(self.services, call.id, audio)
            self.record(call, audio_file=audio_file)
            self.delete_remote(call)
        if not audio_file and getattr(self.services.stt, "needs_audio", True):
            raise Stop("no audio was delivered for this call")
        self.advance(call, "stored", audio_file=audio_file)

    def delete_remote(self, call):
        if not self.services.settings.twilio_delete_recordings:
            return
        meta = call.meta
        try:
            self.services.twilio.delete(meta)
            meta["remote_deleted_at"] = now_iso()
        except OSError as error:
            meta["remote_delete_error"] = str(error)
            log.warning("Could not delete the recording for call %s from Twilio: %s", call.id, error)
        with connect(self.services.db, write=True) as conn:
            conn.execute("UPDATE calls SET meta=? WHERE id=?", (json.dumps(meta), call.id))
        call.row["meta"] = json.dumps(meta)

    def transcribe(self, call):
        audio = None
        if call.audio_file:
            audio = self.services.vault.decrypt(audio_path(self.services, call.audio_file).read_bytes())
        meta = {**call.meta, "caller_channel": self.services.profile.telephony.caller_channel}
        try:
            result = self.services.stt.transcribe(audio, dual_channel=bool(meta.get("dual_channel")),
                                                  languages=self.services.profile.languages, meta=meta)
        except ModelUnavailable as error:
            raise Retry(str(error)) from None
        except (ModelError, HostRefused) as error:
            raise Stop(f"transcription failed: {error}") from None
        segments = [s for s in result.get("segments", []) if s.get("text", "").strip()]
        if not segments:
            self.to_staff(call, ["No speech found in the recording"], transcript_enc=None)
            return
        # What was said decides the language, not only the speech model's guess; a call that switches is mixed.
        found = detection.detect(segments, fallback=result.get("language"))
        spoken = found["language"] or self.services.profile.language
        transcript = {"language": spoken, "stt_language": result.get("language"), "segments": segments}
        meta = {**call.meta, "languages_seen": found["languages"] or [spoken], "mixed_languages": found["mixed"]}
        # A service line looks for urgent words before any model: an engineer is alerted even if the model is down.
        words = escalation.urgent_words(self.services.profile, segments)
        early = bool(words) and not escalation.reasons_of(meta)
        if words:
            meta = escalation.merge(meta, [escalation.WORDS.format(words=", ".join(words))], early=True)
        self.advance(call, "transcribed", transcript_enc=self.services.vault.encrypt_json(transcript),
                     language=spoken, meta=json.dumps(meta))
        if early:
            self.services.notifier.escalation(call.id, kind="escalation_early")
        if meta.get("voicemail"):
            # A thank-you in the language the message was left in (the profile decides whether to send one).
            self.services.notifier.sms_caller(call.id, call.caller, spoken, kind="voicemail_ack")

    def transcript(self, call):
        return Transcript(call.decrypt_json("transcript_enc")["segments"])

    def classify(self, call):
        profile = self.services.profile
        transcript = self.transcript(call)
        try:
            answer = ask(self.services.llm, prompts.CLASSIFY_SYSTEM,
                         prompts.classification_prompt(profile, transcript, call.started), "classification",
                         prompts.classification_schema(profile), prompts.Classification,
                         prompts.validate_classification(profile))
        except ModelUnavailable as error:
            raise Retry(str(error)) from None
        except HostRefused as error:
            raise Stop(str(error)) from None
        except ModelError as error:
            log.warning("Call %s: classification unusable (%s)", call.id, error)
            self.escalate(call, escalation.by_type(profile, None, model_failed=True))
            self.to_staff(call, ["The model's classification could not be used"])
            return
        call_type = answer.call_type
        spec = profile.call_types.get(call_type)
        verdict = {"answer": answer.model_dump(), "confirmation_problem": None}
        escalated = self.escalate(call, escalation.by_type(profile, call_type))
        # On a service line a voicemail about a fault is extracted like a call, so the alert and the ticket have
        # the machine and fault details. It still cannot book: a voicemail has no agreement from staff.
        detail_voicemail = bool(profile.service_line) and bool(spec) and spec.extract and not spec.ignore
        if call.meta.get("missed") and call_type not in profile.book_on and not detail_voicemail:
            # A voicemail that is not a booking stays a callback for staff, with the summary for context. The
            # model calling it spam is not enough to drop a missed call (only blocked numbers are dropped, in code).
            reason = ("Voicemail left after a missed call: callback needed" if not (spec and spec.ignore) else
                      "Voicemail left after a missed call: the model thinks it is spam, please check")
            self.to_staff(call, [reason], call_type="callback",
                          summary_enc=self.services.vault.encrypt_text(answer.summary),
                          classification_enc=self.services.vault.encrypt_json(verdict))
            return
        if call_type in profile.book_on:
            verdict["confirmation_problem"] = check_confirmation(
                transcript, answer.confirmation.model_dump() if answer.confirmation else None)
        columns = {
            "call_type": call_type,
            "summary_enc": self.services.vault.encrypt_text(answer.summary),
            "classification_enc": self.services.vault.encrypt_json(verdict),
        }
        if spec and spec.ignore and escalated:
            # Urgent words or the urgent key outweigh the model's "spam": the call is kept and escalated.
            self.to_staff(call, ["Classified as spam, but kept because the call was escalated"], **columns)
        elif spec and spec.ignore:
            self.ignore(call, "Classified as spam", call_type=call_type)
        elif spec and (spec.extract or call_type in profile.book_on):
            self.advance(call, "classified", **columns)
        else:
            label = "Call that fits no call type" if call_type == "other" else f"{field_label_text(call_type)} call"
            self.to_staff(call, [f"{label}, for staff to handle (no booking made)"], **columns)

    def extract(self, call):
        profile = self.services.profile
        transcript = self.transcript(call)
        try:
            answer = ask(self.services.llm, prompts.EXTRACT_SYSTEM,
                         prompts.extraction_prompt(profile, transcript, call.started), "extraction",
                         prompts.extraction_schema(profile), prompts.extraction_model(profile))
        except ModelUnavailable as error:
            raise Retry(str(error)) from None
        except HostRefused as error:
            raise Stop(str(error)) from None
        except ModelError as error:
            log.warning("Call %s: extraction unusable (%s)", call.id, error)
            # On a fault call nothing was established, so the must_establish rule escalates it.
            self.escalate(call, escalation.by_fields(profile, call.call_type, {}))
            self.to_staff(call, ["The model's extraction could not be used"])
            return
        proposals = {name: (value.model_dump() if value else None) for name, value in answer}
        self.advance(call, "extracted", extraction_enc=self.services.vault.encrypt_json({"proposals": proposals}))

    def check(self, call):
        profile = self.services.profile
        extraction = call.decrypt_json("extraction_enc")
        verdict = call.decrypt_json("classification_enc")
        results, reasons, notes = check_fields(profile, extraction["proposals"], self.transcript(call),
                                               call.started, call.caller)
        self.check_addresses(call, results, reasons, notes)
        fields = {name: result.as_dict() for name, result in results.items()}
        extraction["fields"] = fields
        columns = {"extraction_enc": self.services.vault.encrypt_json(extraction), "check_notes": json.dumps(notes)}
        phone = fields.get("phone", {})
        if phone.get("status") == "accepted" and phone.get("value") != call.caller:
            columns["contact_hash"] = number_hash(self.services.settings.hash_key, phone["value"])
        # Escalation wins over booking: an urgent call is never booked on its own, even with a date agreed.
        escalated = self.escalate(call, escalation.by_fields(profile, call.call_type, results))
        if call.call_type not in profile.book_on:
            follow_up = f"{field_label_text(call.call_type)} to follow up (this business does not book from calls)"
            self.to_staff(call, [follow_up, *reasons], **columns)
            return
        if verdict.get("confirmation_problem"):
            reasons.insert(0, verdict["confirmation_problem"])
        if reasons or escalated:
            self.to_staff(call, reasons or ["Escalated, so not booked automatically"], **columns)
            return
        self.advance(call, "checked", **columns)

    def check_addresses(self, call, results, reasons, notes):
        """An address heard on the recording must exist as heard; otherwise staff check it (never corrected here)."""
        profile = self.services.profile
        geocoder = self.services.geocoder or NoGeocoder()
        language = getattr(call, "language", None) or profile.language
        for spec in profile.fields:
            result = results.get(spec.name)
            if spec.type != "address" or result is None or result.status != "accepted" or result.source != "transcript":
                continue
            problem = geocoder.verify(result.value, profile.address_country_codes, language)
            if problem is None:
                continue
            log.info("Call %s: address not confirmed by the address service", call.id)
            result.status, result.reason = "rejected", problem
            if spec.required:
                reasons.append(f"{field_label(spec)} rejected: {problem}")
            else:
                result.value = None
                notes.append(f"{field_label(spec)} not verified, left blank ({problem})")

    def book(self, call, *, actor=None):
        """Create the customer and booking, add the note, then read the booking back."""
        destination = self.services.destination
        fields = call.decrypt_json("extraction_enc")["fields"]
        values = {name: f["value"] for name, f in fields.items() if f["status"] == "accepted"}
        booking = booking_for(self.services.profile, call.id, values)
        try:
            found = destination.find_booking(call.id)
            if found is None:
                customer = destination.find_customer(values.get("phone"), values.get("name"))
                if customer is None:
                    customer = destination.create_customer(
                        {k: values.get(k) for k in ("name", "phone", "address") if values.get(k)},
                        f"{call.id}:customer")
                found = destination.create_booking(customer["id"], booking, f"{call.id}:booking")
            self.record(call, customer_ref=str(found["customer_id"]), booking_ref=str(found["id"]))
            if not call.note_added:
                destination.add_private_note(found["id"], self.note(call), f"{call.id}:note")
                self.record(call, note_added=1)
            stored = destination.get_booking(found["id"])
        except CustomerConflict:
            self.to_staff(call, ["A customer with the same name but another phone number already exists"])
            return
        except DestinationError as error:
            if error.retryable:
                raise Retry(str(error)) from None
            self.to_staff(call, [f"The booking system refused the booking ({error})"])
            return
        if not matches(stored, booking, found):
            self.to_staff(call, ["The booking could not be verified in the booking system"])
            return
        self.advance(call, "booked", actor=actor or "ringbook", booked_by=actor or "ringbook", last_error=None)
        self.resolve_alert(call)
        self.services.notifier.booking(call.id, booking["starts_at"])
        self.send_ticket(call)
        log.info("Call %s booked as %s", call.id, found["id"])

    def resolve_alert(self, call):
        """A call that reached a final state without staff (spam, a voicemail that booked) no longer needs the inbox."""
        with connect(self.services.db, write=True) as conn:
            conn.execute("UPDATE alerts SET resolved_at=? WHERE call_id=? AND resolved_at IS NULL",
                         (now_iso(), call.id))

    def record(self, call, **columns):
        assignments = ", ".join(f"{name}=?" for name in columns)
        with connect(self.services.db, write=True) as conn:
            conn.execute(f"UPDATE calls SET {assignments}, updated_at=? WHERE id=?",
                         (*columns.values(), now_iso(), call.id))
        call.row.update(columns)

    def note(self, call):
        settings = self.services.settings
        local = call.started.astimezone(self.services.profile.zone)
        summary = self.services.vault.decrypt_text(call.summary_enc) or "No summary."
        lines = [f"Booked from a phone call on {local:%Y-%m-%d %H:%M}.",
                 f"Summary (generated from the call): {summary}"]
        lines += [f"Check: {note}." for note in json.loads(call.check_notes)]
        lines.append(f"Call in Ringbook: {settings.public_url}/calls/{call.id}")
        return "\n".join(lines)


def field_label_text(name):
    return name.replace("_", " ").capitalize()


def booking_for(profile, call_id, values):
    window = values["appointment"]
    day = datetime.fromisoformat(window["date"])
    if window.get("start"):
        start = datetime.combine(day.date(), datetime.strptime(window["start"], "%H:%M").time(), profile.zone)
        if window.get("end"):
            end = datetime.combine(day.date(), datetime.strptime(window["end"], "%H:%M").time(), profile.zone)
        else:
            end = start + timedelta(minutes=profile.destination.default_duration_minutes)
        starts_at, ends_at = start.isoformat(), end.isoformat()
    else:
        starts_at, ends_at = window["date"], None
    details = {k: v for k, v in values.items() if k not in {"name", "phone", "address", "appointment"}}
    return {"marker": call_id, "starts_at": starts_at, "ends_at": ends_at, "details": details}


def matches(stored, sent, created):
    return bool(stored) and all([
        stored.get("marker") == sent["marker"],
        str(stored.get("id")) == str(created["id"]),
        stored.get("starts_at") == sent["starts_at"],
        stored.get("ends_at") == sent["ends_at"],
        stored.get("details") == sent["details"],
    ])


def check_staff_value(spec, value, profile):
    """Format checks for values staff type in. There is no quote, so the source is recorded as staff."""
    if value in (None, ""):
        return None
    match spec.type:
        case "phone":
            e164 = to_e164(value, profile.phone_region)
            if not e164:
                raise ValueError(f"{field_label(spec)}: not a valid phone number")
            return e164
        case "money":
            amount = parse_amount(str(value))
            if amount is None:
                raise ValueError(f"{field_label(spec)}: not an amount")
            return f"{amount:.2f} {CURRENCIES.get(profile.phone_region, 'EUR')}"
        case "choice":
            if value not in {o.value for o in spec.options}:
                raise ValueError(f"{field_label(spec)}: not one of the options")
            return value
        case "identifier":
            text = identifier_form(value)
            if not text or (spec.pattern and not re.fullmatch(spec.pattern, text)):
                raise ValueError(f"{field_label(spec)}: not in the expected form")
            return text
        case "date_window":
            if isinstance(value, dict):
                value = " ".join(filter(None, [value.get("date"), "-".join(filter(None, [value.get("start"),
                                                                                       value.get("end")]))]))
            try:
                day, start, end = parse_window(value)
            except Rejected as problem:
                raise ValueError(f"{field_label(spec)}: {problem}") from None
            return {"date": day.isoformat(), "start": start and start.strftime("%H:%M"),
                    "end": end and end.strftime("%H:%M")}
        case _:
            text = " ".join(str(value).split())
            if len(text) > 300:
                raise ValueError(f"{field_label(spec)}: too long")
            return text
