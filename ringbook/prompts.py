"""Prompts, JSON schemas and answer models for classification and extraction."""
from __future__ import annotations

from datetime import timedelta

from pydantic import BaseModel, ConfigDict, Field, create_model

FORMATS = {
    "text": "the words as said",
    "address": "street, number, postcode or district exactly as said; do not add a city that was not said",
    "phone": "digits as said, for example 0151 9999 0311",
    "money": "the number only, for example 85 or 49.50",
    "choice": "one of: {options}",
    "identifier": "the letters and digits as said, for example HV 24 0117",
    "date_window": "YYYY-MM-DD, or YYYY-MM-DD HH:MM for a start time, or YYYY-MM-DD HH:MM-HH:MM only if a "
                   "window was said; quote the words where the appointment was agreed, not where options were "
                   "offered",
}

CLASSIFY_SYSTEM = """You read transcripts of phone calls to a business and sort each call into one type.
Rules:
- Use only what is in the transcript. Never guess.
- For a booking type, fill "confirmation" only if the caller and the staff member both clearly agree
  to a specific appointment. Copy one short sentence said by the caller and one said by the staff
  member, word for word from the transcript. If the caller is still unsure, wants to check
  something first or will call back, set "confirmation" to null.
- For every other type, set "confirmation" to null.
- "summary" is one or two neutral sentences for the staff, in the language of the call.
- "summaries" is the same summary written once in each staff language, with the keys "de", "en" and "es".
  Translate the meaning; keep names, addresses and numbers as they were said.
Answer with JSON only."""

EXTRACT_SYSTEM = """You copy booking details out of phone call transcripts.
Rules:
- For each field give "value" and "quote". The quote is the exact words from the transcript that
  contain the value, copied character for character from one line. If the value is said in pieces
  on different lines, quote each piece and join the pieces with " ... ".
- A value without a quote is thrown away, so always give both or neither.
- If a detail was not said on the call, set both to null. Never invent, complete or correct a value,
  and never use details from outside the transcript.
- The value must use only words that are in its quote. Do not reword or summarise.
- If the caller corrects themselves, use the corrected value.
- Dates: look up the weekday in the calendar below. "Tomorrow" is the day after the call date.
Answer with JSON only."""


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    caller_quote: str = Field(min_length=1, max_length=400)
    staff_quote: str = Field(min_length=1, max_length=400)


class Classification(BaseModel):
    model_config = ConfigDict(extra="forbid")
    call_type: str
    summary: str = Field(max_length=600)
    summaries: dict[str, str] | None = None
    confirmation: Confirmation | None


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str | None = Field(default=None, max_length=400)
    quote: str | None = Field(default=None, max_length=600)


def call_types(profile):
    return [*profile.call_types, "other"]


def classification_schema(profile):
    quote = {"type": "string"}
    return {
        "type": "object",
        "properties": {
            "call_type": {"type": "string", "enum": call_types(profile)},
            "summary": {"type": "string"},
            "summaries": {
                "anyOf": [
                    {"type": "object", "properties": {lang: {"type": "string"} for lang in ("de", "en", "es")},
                     "required": ["de", "en", "es"], "additionalProperties": False},
                    {"type": "null"},
                ]
            },
            "confirmation": {
                "anyOf": [
                    {"type": "object", "properties": {"caller_quote": quote, "staff_quote": quote},
                     "required": ["caller_quote", "staff_quote"], "additionalProperties": False},
                    {"type": "null"},
                ]
            },
        },
        "required": ["call_type", "summary", "summaries", "confirmation"],
        "additionalProperties": False,
    }


def extraction_model(profile):
    fields = {spec.name: (Proposal | None, None) for spec in profile.fields}
    return create_model("Extraction", __config__=ConfigDict(extra="forbid"), **fields)


def extraction_schema(profile):
    nullable = {"type": ["string", "null"]}
    item = {"type": "object", "properties": {"value": nullable, "quote": nullable},
            "required": ["value", "quote"], "additionalProperties": False}
    return {
        "type": "object",
        "properties": {spec.name: item for spec in profile.fields},
        "required": [spec.name for spec in profile.fields],
        "additionalProperties": False,
    }


def call_context(profile, call_time):
    local = call_time.astimezone(profile.zone)
    hours = "; ".join(f"{day} {', '.join(ranges)}" for day, ranges in profile.opening_hours.items())
    # Small models get weekday arithmetic wrong, so they get the next two weeks to look up.
    days = (local.date() + timedelta(days=n) for n in range(1, 15))
    calendar = ", ".join(f"{day:%a} {day:%Y-%m-%d}" for day in days)
    return (
        f"Business: {profile.business_name} ({profile.business_kind})\n"
        f"Call date: {local:%A %Y-%m-%d}, {local:%H:%M} ({profile.timezone})\n"
        f"Calendar: {calendar}\n"
        f"Opening hours: {hours}"
    )


def classification_prompt(profile, transcript, call_time):
    types = "\n".join(f"- {name}: {spec.description}" for name, spec in profile.call_types.items())
    bookable = ", ".join(profile.book_on) or "none"
    return (
        f"{call_context(profile, call_time)}\n\n"
        f"Call types:\n{types}\n- other: anything that fits none of the types above\n"
        f"Booking types (need a confirmation): {bookable}\n\n"
        f"Transcript:\n{transcript.as_prompt()}"
    )


def extraction_prompt(profile, transcript, call_time):
    lines = []
    for spec in profile.fields:
        options = ", ".join(o.value for o in spec.options)
        lines.append(f"- {spec.name}: {spec.description} Format: {FORMATS[spec.type].format(options=options)}.")
    return (
        f"{call_context(profile, call_time)}\n\n"
        "Fields:\n" + "\n".join(lines) + "\n\n"
        f"Transcript:\n{transcript.as_prompt()}"
    )


def validate_classification(profile):
    allowed = set(call_types(profile))

    def check(answer):
        if answer.call_type not in allowed:
            raise ValueError(f"call_type must be one of {', '.join(sorted(allowed))}")

    return check
