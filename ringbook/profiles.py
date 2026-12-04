"""Business profiles: everything that differs from one business to the next."""
from __future__ import annotations

import re
from datetime import date as Date, time
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import holidays
import phonenumbers
import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ROOT = Path(__file__).resolve().parents[1]
PROFILE_DIR = ROOT / "profiles"
LANGUAGES = {"de", "en", "es"}
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
NAME = r"[a-z][a-z0-9_]{0,39}"
# Fields the booking step reads by name. Every bookable profile must define them.
BOOKING_FIELDS = {"name": "text", "phone": "phone", "appointment": "date_window"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Recording(Strict):
    """What callers hear about recording. All wording lives here, per language, so a lawyer can change it
    without touching code.

    consent_first (the default): the caller hears consent_prompt and agrees by key press. With press_to_record,
    pressing 1 agrees and anything else (another key, or staying on the line) connects the call without recording.
    With press_to_decline, pressing 2 refuses and anything else records. declined_notice is said when the call
    goes on unrecorded.
    """

    mode: Literal["off", "announce", "consent_first"] = "consent_first"
    consent_style: Literal["press_to_record", "press_to_decline"] = "press_to_record"
    announcement: dict[str, str] = {}
    consent_prompt: dict[str, str] = {}
    declined_notice: dict[str, str] = {}


class Voicemail(Strict):
    """Played when nobody answers the forwarded call. The message is processed like any other recording."""

    enabled: bool = True
    prompt: dict[str, str] = {}
    max_seconds: int = Field(default=120, ge=10, le=600)


class MissedCall(Strict):
    """Optional text message to a caller nobody answered, with a link to book online. Off by default.
    It needs wording a lawyer has approved, and a Twilio sender (RINGBOOK_TWILIO_SMS_FROM)."""

    sms_booking_link: bool = False
    booking_url: str = ""
    sms_text: dict[str, str] = {}
    # A short thank-you text after the caller left a voicemail, in the language the voicemail was spoken in.
    sms_voicemail_ack: bool = False
    voicemail_ack_text: dict[str, str] = {}


class CallType(Strict):
    labels: dict[str, str] = {}  # the name as staff see it, in de, en and es
    description: str = Field(min_length=10, max_length=600)
    extract: bool = False
    ignore: bool = False


class Choice(Strict):
    value: str = Field(pattern=NAME)
    label: str
    labels: dict[str, str] = {}  # the name as staff see it, in de, en and es
    # Words a caller may use for this option, in every language the business hears. A keyword must appear in
    # the quote for the option to be accepted.
    keywords: list[str] = Field(min_length=1)


class FieldSpec(Strict):
    name: str = Field(pattern=NAME)
    labels: dict[str, str] = {}  # the name as staff see it, in de, en and es
    type: Literal["text", "phone", "address", "date_window", "money", "choice"]
    description: str = Field(min_length=3, max_length=300)
    required: bool = False
    caller_id_fallback: bool = False
    options: list[Choice] = []

    @model_validator(mode="after")
    def check_type_options(self):
        if self.type == "choice" and not self.options:
            raise ValueError(f"choice field '{self.name}' needs options")
        if self.type != "choice" and self.options:
            raise ValueError(f"only choice fields take options ('{self.name}')")
        if self.caller_id_fallback and self.type != "phone":
            raise ValueError(f"caller_id_fallback only applies to phone fields ('{self.name}')")
        return self


class Destination(Strict):
    type: Literal["builtin", "webhook"] = "builtin"
    webhook_url: str | None = None
    default_duration_minutes: int = Field(default=60, ge=10, le=480)

    @model_validator(mode="after")
    def check_webhook(self):
        if self.type == "webhook" and not (self.webhook_url or "").startswith(("https://", "http://")):
            raise ValueError("a webhook destination needs webhook_url")
        return self


class Recipient(Strict):
    """A staff member who gets alerts, and the language they get them in."""

    address: str
    language: Literal["de", "en", "es"]


class Notifications(Strict):
    # An address (or number) alone gets alerts in the profile's first language; {address, language} picks one.
    email_to: list[str | Recipient] = []
    chat_webhook: bool = False
    sms_to: list[str | Recipient] = []  # staff mobiles; needs Twilio credentials and RINGBOOK_TWILIO_SMS_FROM
    booking_alerts: bool = False  # also tell staff about every booking made on its own (off: only calls needing staff)


class Retention(Strict):
    audio_hours: int = Field(ge=1, le=24 * 90)
    transcript_days: int = Field(ge=0, le=730)
    record_days: int = Field(ge=1, le=3650)
    # Job-board customers, bookings and notes, counted from the appointment date.
    jobboard_days: int = Field(default=365, ge=1, le=3650)

    @model_validator(mode="after")
    def check_order(self):
        if self.transcript_days > self.record_days:
            raise ValueError("transcripts cannot be kept longer than the call record")
        return self


class PublicHolidays(Strict):
    """Public holidays, computed for any year by the `holidays` package from the country and the state or region
    (DE/BE, DE/HH, ES/VC, GB/ENG). Bookings on these days go to staff."""

    country: str = Field(pattern=r"[A-Z]{2}")
    subdiv: str | None = None

    @model_validator(mode="after")
    def check_known(self):
        try:
            calendar(self.country, self.subdiv)
        except (NotImplementedError, KeyError, ValueError, AttributeError):
            raise ValueError(f"the holidays package has no calendar for {self.country}/{self.subdiv}") from None
        return self


@lru_cache(maxsize=16)
def calendar(country, subdiv):
    return holidays.country_holidays(country, subdiv=subdiv)


class Closure(Strict):
    """A day, or a run of days, on which the business is closed: public holidays, company holidays, a day off.
    Give either `date`, or `start` and `end` (both included). Bookings on these days go to staff."""

    date: Date | None = None
    start: Date | None = None
    end: Date | None = None
    reason: str = Field(default="", max_length=80)

    @model_validator(mode="after")
    def check_form(self):
        if (self.date is None) == (self.start is None and self.end is None):
            raise ValueError("a closure needs either date, or start and end")
        if self.date is None and (self.start is None or self.end is None or self.end < self.start):
            raise ValueError("a closure needs start and end, with end on or after start")
        return self

    def covers(self, day):
        return day == self.date if self.date else self.start <= day <= self.end


class Spam(Strict):
    min_duration_seconds: int = Field(default=5, ge=0, le=120)
    blocked_numbers: list[str] = []


class Telephony(Strict):
    staff_numbers: list[str] = []
    dial_timeout_seconds: int = Field(default=25, ge=5, le=120)
    # Which channel of a two-channel recording holds the caller. Twilio documents the first (left); confirm it
    # with a real test call and switch to right if the transcript shows the sides swapped.
    caller_channel: Literal["left", "right"] = "left"


class ModelPrivacy(Strict):
    mode: Literal["local_only", "allowlist"] = "local_only"
    allowed_hosts: list[str] = []


class Profile(Strict):
    id: str = Field(pattern=r"[a-z0-9][a-z0-9-]{1,60}")
    business_name: str = Field(min_length=2, max_length=120)
    business_kind: str = Field(min_length=2, max_length=120)
    business_kind_labels: dict[str, str] = {}  # the kind of business as staff see it, in de, en and es
    languages: list[str] = Field(min_length=1)
    timezone: str
    phone_region: str = Field(pattern=r"[A-Z]{2}")
    # Countries an address may be in when the address service checks it; empty means the business's own country
    # (phone_region). A business near a border, or one that takes customers from abroad, lists more.
    address_countries: list[Annotated[str, Field(pattern=r"[A-Z]{2}")]] = []
    opening_hours: dict[str, list[str]]
    recording: Recording
    call_types: dict[str, CallType]
    book_on: list[str]
    fields: list[FieldSpec]
    destination: Destination = Destination()
    notifications: Notifications = Notifications()
    voicemail: Voicemail = Voicemail()
    missed_call: MissedCall = MissedCall()
    public_holidays: PublicHolidays | None = None
    closures: list[Closure] = []  # the business's own closed days, and local holidays the package lacks
    retention: Retention
    spam: Spam = Spam()
    telephony: Telephony = Telephony()
    model_privacy: ModelPrivacy = ModelPrivacy()

    @property
    def address_country_codes(self):
        return self.address_countries or [self.phone_region]

    @field_validator("languages")
    @classmethod
    def check_languages(cls, value):
        unknown = set(value) - LANGUAGES
        if unknown:
            raise ValueError(f"unsupported language(s): {', '.join(sorted(unknown))}")
        return value

    @field_validator("timezone")
    @classmethod
    def check_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"unknown time zone '{value}'") from None
        return value

    @field_validator("opening_hours")
    @classmethod
    def check_hours(cls, value):
        for day, ranges in value.items():
            if day not in DAYS:
                raise ValueError(f"opening_hours uses unknown day '{day}' (use {', '.join(DAYS)})")
            previous = ""
            for text in ranges:
                match = re.fullmatch(r"((?:[01]\d|2[0-3]):[0-5]\d)-((?:[01]\d|2[0-3]):[0-5]\d)", text)
                if not match or match[1] >= match[2] or match[1] < previous:
                    raise ValueError(f"opening hours for {day} must be HH:MM-HH:MM ranges in order, not '{text}'")
                previous = match[2]
        return value

    @model_validator(mode="after")
    def check_consistency(self):
        types = self.call_types
        for name in types:
            if not re.fullmatch(NAME, name):
                raise ValueError(f"call type name '{name}' must be lower_snake_case")
        if "other" in types:
            raise ValueError("'other' is reserved for calls that fit no type")
        for name in self.book_on:
            if name not in types:
                raise ValueError(f"book_on lists '{name}', which is not a call type")
            if types[name].ignore:
                raise ValueError(f"'{name}' cannot be both ignored and bookable")
        names = [f.name for f in self.fields]
        if len(set(names)) != len(names):
            raise ValueError("field names must be unique")
        if self.book_on:
            by_name = {f.name: f for f in self.fields}
            for name, kind in BOOKING_FIELDS.items():
                spec = by_name.get(name)
                if not spec or spec.type != kind or not spec.required:
                    raise ValueError(f"bookable profiles need a required {kind} field called '{name}'")
        missing = [lang for lang in sorted(LANGUAGES) if not self.business_kind_labels.get(lang, "").strip()]
        if missing:
            raise ValueError(f"business_kind_labels needs text for: {', '.join(missing)}")
        for kind, labelled in [("call type", types), ("field", {f.name: f for f in self.fields}),
                               *[(f"option of {f.name}", {o.value: o for o in f.options}) for f in self.fields]]:
            for name, item in labelled.items():
                missing = [lang for lang in sorted(LANGUAGES) if not item.labels.get(lang, "").strip()]
                if missing:
                    raise ValueError(f"{kind} '{name}' needs labels in: {', '.join(missing)}")
        if self.recording.mode != "off":
            texts = self.recording.announcement if self.recording.mode == "announce" else self.recording.consent_prompt
            missing = [lang for lang in sorted(LANGUAGES) if not texts.get(lang, "").strip()]
            if missing:
                key = "announcement" if self.recording.mode == "announce" else "consent_prompt"
                raise ValueError(f"recording.{key} needs text for: {', '.join(missing)}")
        if self.recording.mode == "consent_first":
            missing = [lang for lang in sorted(LANGUAGES) if not self.recording.declined_notice.get(lang, "").strip()]
            if missing:
                raise ValueError(f"recording.declined_notice needs text for: {', '.join(missing)}")
        if self.voicemail.enabled:
            missing = [lang for lang in sorted(LANGUAGES) if not self.voicemail.prompt.get(lang, "").strip()]
            if missing:
                raise ValueError(f"voicemail.prompt needs text for: {', '.join(missing)} (or set enabled: false)")
        if self.missed_call.sms_booking_link:
            if not self.missed_call.booking_url.startswith("https://"):
                raise ValueError("missed_call.booking_url must be an https:// address")
            missing = [lang for lang in sorted(LANGUAGES) if not self.missed_call.sms_text.get(lang, "").strip()]
            if missing:
                raise ValueError(f"missed_call.sms_text needs text for: {', '.join(missing)}")
        if self.missed_call.sms_voicemail_ack:
            texts = self.missed_call.voicemail_ack_text
            missing = [lang for lang in sorted(LANGUAGES) if not texts.get(lang, "").strip()]
            if missing:
                raise ValueError(f"missed_call.voicemail_ack_text needs text for: {', '.join(missing)}")
        sms_numbers = [r if isinstance(r, str) else r.address for r in self.notifications.sms_to]
        for number in self.spam.blocked_numbers + self.telephony.staff_numbers + sms_numbers:
            try:
                parsed = phonenumbers.parse(number, self.phone_region)
            except phonenumbers.NumberParseException:
                parsed = None
            if parsed is None or not phonenumbers.is_possible_number(parsed):
                raise ValueError(f"'{number}' is not a usable phone number")
        return self

    @property
    def zone(self):
        return ZoneInfo(self.timezone)

    @property
    def language(self):
        return self.languages[0]

    def field(self, name):
        return next((f for f in self.fields if f.name == name), None)

    def kind_label(self, lang):
        return self.business_kind_labels.get(lang) or self.business_kind

    def call_type_label(self, name, lang):
        spec = self.call_types.get(name)
        return spec.labels.get(lang) if spec else None

    def field_label_in(self, name, lang):
        spec = self.field(name)
        return spec.labels.get(lang) if spec else None

    def recipients(self, kind):
        """(address, language) for each staff member who gets email or SMS alerts."""
        entries = self.notifications.email_to if kind == "email" else self.notifications.sms_to
        return [(r, self.language) if isinstance(r, str) else (r.address, r.language) for r in entries]

    def closed_on(self, day):
        """Why the business is closed on a date: a closure's reason (an empty string if none was given) or the
        public holiday's name; None when it is not a closed date."""
        own = next((c.reason for c in self.closures if c.covers(day)), None)
        if own is not None or not self.public_holidays:
            return own
        return calendar(self.public_holidays.country, self.public_holidays.subdiv).get(day)

    def hours_on(self, weekday):
        """Opening hours as (start, end) pairs for a Python weekday number (Monday is 0)."""
        ranges = self.opening_hours.get(DAYS[weekday], [])
        return [tuple(time.fromisoformat(t) for t in text.split("-")) for text in ranges]


def load_profile(source):
    """Load a profile from a path or from the name of a file in profiles/."""
    path = Path(source)
    if not path.suffix:
        path = PROFILE_DIR / f"{source}.yaml"
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    return Profile.model_validate(data)


def all_profiles():
    return {profile.id: profile for profile in map(load_profile, sorted(PROFILE_DIR.glob("*.yaml")))}
