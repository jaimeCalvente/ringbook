"""Staff-facing language: German, English and Spanish.

Texts live in locales/{de,en,es}.json. Keys that start with "ui." are the staff desk's own strings (the browser
loads them); "msg." keys are the messages the server produces and stores in English (reasons a call needs staff,
refusals, errors) and "mail." keys are alert texts.

The server stores its messages in English, which stays the one canonical form in the database and in the tests.
They are translated when they are shown: the English text of every "msg." key doubles as the template the
message is matched against, so `localize("Address missing", "de")` gives "Adresse fehlt". A message that matches
no template is shown as it is, and a test fails for every message the server can produce that has no template.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache

from .profiles import LANGUAGES, ROOT

LOCALES = ROOT / "locales"
LANGS = tuple(sorted(LANGUAGES))
DEFAULT = "en"
# Templates that match any "x: y" text; they only apply when x is a known term (a field name).
NEEDS_TERM = {"msg.staff.other"}


@lru_cache(maxsize=8)
def catalog(lang):
    return json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))


def t(key, lang, /, **values):
    text = catalog(lang if lang in LANGS else DEFAULT).get(key) or catalog(DEFAULT)[key]
    return text.format(**values) if values else text


def ui_strings(lang):
    """What the browser needs: the staff desk's strings plus names for dates and states."""
    data = catalog(lang if lang in LANGS else DEFAULT)
    return {k: v for k, v in data.items() if k.startswith(("ui.", "date.", "state.", "status.", "lang."))}


def best_language(header, fallback=DEFAULT):
    """The first language in an Accept-Language header that Ringbook speaks."""
    ranked = []
    for part in (header or "").split(","):
        name, _, quality = part.strip().partition(";q=")
        try:
            ranked.append((float(quality or 1), name.strip().lower()[:2]))
        except ValueError:
            continue
    for _, code in sorted(ranked, key=lambda item: -item[0]):
        if code in LANGS:
            return code
    return fallback


# Matching the server's own English messages ----------------------------------------------------------------------

PLACEHOLDER = re.compile(r"\{(\w+)\}")


@lru_cache(maxsize=1)
def templates():
    """(key, compiled pattern) for every msg. template, most specific first."""
    found = []
    for key, text in catalog(DEFAULT).items():
        if not key.startswith("msg."):
            continue
        regex, last = "", 0
        for match in PLACEHOLDER.finditer(text):
            regex += re.escape(text[last:match.start()]) + f"(?P<{match.group(1)}>.+?)"
            last = match.end()
        regex += re.escape(text[last:])
        literal = len(PLACEHOLDER.sub("", text))
        found.append((literal, key, re.compile(f"^{regex}$", re.DOTALL)))
    found.sort(key=lambda item: -item[0])
    return [(key, pattern) for _, key, pattern in found]


def match(text, terms=None):
    """(key, raw parameters) for a server message, or None."""
    for key, pattern in templates():
        found = pattern.match(text or "")
        if not found:
            continue
        values = found.groupdict()
        if key in NEEDS_TERM and (terms is None or values.get("field") not in terms):
            continue
        return key, values
    return None


def translate_value(value, lang, terms):
    if terms and value in terms:
        return terms[value]
    return localize(value, lang, terms)


def describe(text, lang, terms=None):
    """{"kind", "text", "params"} for a message: what it is, in the reader's language, and its parts."""
    found = match(text, terms)
    if not found:
        return {"kind": "other", "text": text, "params": {}, "kinds": {}}
    key, values = found
    params = {name: translate_value(value, lang, terms) for name, value in values.items()}
    kind = key.removeprefix("msg.")
    # What each part is, when it is itself a known message ("why" of a rejected field), for short displays.
    kinds = {name: (match(value, terms) or ("",))[0].removeprefix("msg.") for name, value in values.items()
             if match(value, terms)}
    return {"kind": kind, "text": t(key, lang, **params), "params": params, "kinds": kinds}


def localize(text, lang, terms=None):
    if not text or lang not in LANGS or lang == DEFAULT and not terms:
        return text
    return describe(text, lang, terms)["text"]


def terms_for(profile, lang):
    """English names the server writes into messages (field and call type names, states) as the reader sees them."""
    terms = {}
    for spec in profile.fields:
        terms[english_name(spec.name)] = spec.labels.get(lang) or english_name(spec.name)
    for name, spec in profile.call_types.items():
        terms[english_name(name)] = spec.labels.get(lang) or english_name(name)
    if profile.service_line:
        # Option values written into escalation reasons ("Production status is Stopped").
        for name in profile.service_line.escalate_values:
            for option in profile.field(name).options:
                terms.setdefault(english_name(option.value), option.labels.get(lang) or option.label)
    for state in ("received", "stored", "transcribed", "classified", "extracted", "checked", "booked",
                  "needs_staff", "ignored", "failed"):
        terms[state.replace("_", " ")] = t(f"state.{state}", lang)
    for status in ("no-answer", "busy", "failed", "voicemail", "canceled"):
        terms[status] = t(f"status.{status}", lang)
    return terms


def english_name(name):
    return name.replace("_", " ").capitalize()


# Dates in messages -----------------------------------------------------------------------------------------------

def short_date(day, lang, time=None):
    weekdays = t("date.weekdays_short", lang).split("|")
    months = t("date.months_short", lang).split("|")
    weekday = weekdays[(day.weekday() + 1) % 7]
    text = f"{weekday} {day.day}. {months[day.month - 1]}" if lang == "de" else \
        f"{weekday} {day.day} {months[day.month - 1]}"
    return f"{text}, {time}" if time else text
