"""Checks that decide whether a model's answer is backed by the transcript.

The model proposes a value and the words it took it from. Code accepts the value only when
those words are in the transcript and the value agrees with them. Anything else is left
empty with a reason for staff.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

import phonenumbers

from .clock import times_said, to_clock
from .privacy import to_e164

WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
    "montag": 0, "dienstag": 1, "mittwoch": 2, "donnerstag": 3, "freitag": 4, "samstag": 5, "sonnabend": 5,
    "sonntag": 6,
    "lunes": 0, "martes": 1, "miercoles": 2, "miércoles": 2, "jueves": 3, "viernes": 4, "sabado": 5,
    "sábado": 5, "domingo": 6,
}
# German runs weekday and part of day together ("Dienstagvormittag"), and "dienstags" means on Tuesdays.
WEEKDAY_SUFFIXES = ("", "s", "vormittag", "vormittags", "nachmittag", "nachmittags", "morgen", "früh", "abend",
                    "mittag")
MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
    "januar": 1, "jänner": 1, "februar": 2, "märz": 3, "maerz": 3, "mai": 5, "juni": 6, "juli": 7,
    "oktober": 10, "dezember": 12,
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
    "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}
NEXT_WORDS = {"next", "nächsten", "nächste", "kommenden", "kommende", "próximo", "proximo", "viene"}
PARTS_OF_DAY = {
    "morning": (time(6), time(13)),
    "afternoon": (time(12), time(18, 30)),
    "evening": (time(17), time(22)),
}
PART_WORDS = {
    "morning": "morning", "vormittag": "morning", "vormittags": "morning", "morgens": "morning",
    "früh": "morning", "afternoon": "afternoon", "nachmittag": "afternoon", "nachmittags": "afternoon",
    "tarde": "afternoon", "evening": "evening", "abend": "evening", "abends": "evening", "noche": "evening",
}
# Phrases in the caller's turn that mean the appointment is not settled yet.
HEDGES = [
    "call you back", "call back", "check with", "let me check", "think about it", "not sure", "maybe", "might",
    "get back to you",
    "zurückrufen", "rufe sie zurück", "rufe zurück", "melde mich", "muss erst", "absprechen", "überlegen",
    "vielleicht", "weiß nicht", "mal schauen",
    "le llamo", "la llamo", "te llamo", "vuelvo a llamar", "lo consulto", "tengo que mirar", "no sé", "quizás",
    "a lo mejor", "pensarlo",
]
CURRENCIES = {"DE": "EUR", "ES": "EUR", "AT": "EUR", "GB": "GBP"}


def normalise(text):
    text = unicodedata.normalize("NFKC", text or "").casefold()
    text = re.sub(r"[^\w\s]|_", " ", text)
    return " ".join(text.split())


def normalise_with_positions(text):
    """normalise() one character at a time, remembering where each output character came from."""
    out, positions = [], []
    for index, char in enumerate(text):
        for piece in unicodedata.normalize("NFKC", char).casefold():
            if re.fullmatch(r"[^\w\s]|_", piece) or piece.isspace():
                if out and out[-1] != " ":
                    out.append(" ")
                    positions.append(index)
                continue
            out.append(piece)
            positions.append(index)
    while out and out[-1] == " ":
        out.pop()
        positions.pop()
    return "".join(out), positions


def contains(haystack, needle):
    """Whole-word containment of already normalised text."""
    return bool(needle) and f" {needle} " in f" {haystack} "


class Transcript:
    def __init__(self, segments):
        self.segments = segments
        self.normalised = [normalise(s["text"]) for s in segments]
        self.joined = " ".join(self.normalised)

    def has(self, quote):
        return contains(self.joined, normalise(quote))

    def context(self, quote):
        """The whole turns a quote comes from, so a short quote cannot hide what was said around it."""
        needle = normalise(quote)
        turns = [text for text in self.normalised if contains(text, needle)]
        return " ".join(turns) or needle

    def locate(self, quote):
        """Where a quote sits in the original text: (segment index, start, end) for each turn it is in."""
        found = []
        for part in re.split(r"\s*(?:\.\.\.|…)\s*", quote or ""):
            needle = normalise(part)
            if not needle:
                continue
            for index, segment in enumerate(self.segments):
                text, positions = normalise_with_positions(segment["text"])
                at = f" {text} ".find(f" {needle} ")
                if at >= 0:
                    found.append((index, positions[at], positions[at + len(needle) - 1] + 1))
        return found

    def segments_with(self, quote, speaker):
        needle = normalise(quote)
        return {
            index for index, (segment, text) in enumerate(zip(self.segments, self.normalised, strict=True))
            if contains(text, needle) and segment.get("speaker", "unknown") in {speaker, "unknown"}
        }

    def as_prompt(self):
        lines = []
        for segment in self.segments:
            minutes, seconds = divmod(int(segment.get("start", 0)), 60)
            speaker = {"caller": "Caller", "staff": "Staff"}.get(segment.get("speaker"), "Speaker")
            lines.append(f"[{minutes:02}:{seconds:02}] {speaker}: {segment['text']}")
        return "\n".join(lines)


def check_confirmation(transcript, confirmation):
    """Return None when both sides are quoted agreeing to the appointment, otherwise the reason."""
    if not confirmation:
        return "Booking not explicitly confirmed on the call"
    caller = transcript.segments_with(confirmation.get("caller_quote") or "", "caller")
    staff = transcript.segments_with(confirmation.get("staff_quote") or "", "staff")
    if not caller or not staff:
        return "Booking not explicitly confirmed: the confirmation quoted by the model is not in the transcript"
    if not any(c != s for c in caller for s in staff):
        return "Booking not explicitly confirmed: caller and staff agreement not found as separate turns"
    # A short quote can leave out the rest of the turn ("Quarter past nine. Let me check with my wife").
    turns = " ".join(transcript.normalised[i] for i in caller)
    if any(contains(turns, normalise(phrase)) for phrase in HEDGES):
        return "Booking not explicitly confirmed: the caller's answer holds back"
    return None


@dataclass
class FieldResult:
    name: str
    status: str  # accepted, missing or rejected
    value: object = None
    quote: str | None = None
    source: str | None = None  # transcript, caller_id or staff
    reason: str | None = None

    def as_dict(self):
        return asdict(self)


class Rejected(Exception):
    pass


def tokens(text):
    return normalise(text).split()


def check_text(value, quote):
    value = " ".join(str(value).split())
    if not value or len(value) > 300:
        raise Rejected("empty or too long")
    missing = [token for token in tokens(value) if token not in tokens(quote)]
    if missing:
        raise Rejected("the value contains words that are not in the quote")
    return value


def check_phone(value, quote, profile):
    e164 = to_e164(value, profile.phone_region)
    if not e164:
        raise Rejected("not a valid phone number")
    national = str(phonenumbers.parse(e164).national_number)
    if national not in re.sub(r"\D", "", quote):
        raise Rejected("the number in the quote does not match")
    return e164


def parse_amount(text):
    match = re.search(r"\d[\d.,]*", text)
    if not match:
        return None
    raw = match.group(0).rstrip(".,")
    if "," in raw and "." in raw:
        decimal_mark = "," if raw.rfind(",") > raw.rfind(".") else "."
        raw = raw.replace("." if decimal_mark == "," else ",", "").replace(",", ".")
    elif "," in raw:
        whole, _, part = raw.rpartition(",")
        raw = f"{whole.replace(',', '')}.{part}" if len(part) != 3 else raw.replace(",", "")
    elif raw.count(".") == 1 and len(raw.rpartition(".")[2]) == 3:
        raw = raw.replace(".", "")
    try:
        return Decimal(raw)
    except InvalidOperation:
        return None


def check_money(value, quote, profile):
    amount = parse_amount(str(value))
    if amount is None or amount < 0 or amount > 100_000:
        raise Rejected("not an amount of money")
    said = {parse_amount(m) for m in re.findall(r"\d[\d.,]*", quote)}
    if amount not in said:
        raise Rejected("the amount in the quote does not match")
    return f"{amount:.2f} {CURRENCIES.get(profile.phone_region, 'EUR')}"


def keyword_in(keyword, quote_tokens, quote_text):
    words = normalise(keyword).split()
    if len(words) == 1:
        return any(token.startswith(words[0]) for token in quote_tokens)
    return contains(quote_text, " ".join(words))


def check_choice(value, quote, spec):
    wanted = normalise(str(value))
    option = next((o for o in spec.options
                   if wanted in {normalise(o.value), normalise(o.label), *map(normalise, o.labels.values())}), None)
    if option is None:
        raise Rejected("not one of the allowed options")
    quote_text = normalise(quote)
    if not any(keyword_in(k, quote_text.split(), quote_text) for k in option.keywords):
        raise Rejected("the quote does not mention this option")
    return option.value


def identifier_form(text):
    """The stored form of an identifier: capital letters and digits only ("hv-24 0117" is "HV240117")."""
    return re.sub(r"[^0-9A-Z]", "", unicodedata.normalize("NFKC", str(text or "")).upper())


def check_identifier(value, quote, spec):
    """A serial number, customer number or fault code. Its letters and digits must be exactly those of a run of
    whole words in the quote ("H V 24 0117" backs HV-24-0117), it must hold a digit, and it must match the
    field's pattern if it has one. Number words ("zwei eins vier") are not read as digits."""
    wanted = identifier_form(value)
    if not wanted or not re.search(r"\d", wanted):
        raise Rejected("an identifier needs at least one digit")
    tokens = [identifier_form(token) for token in normalise(quote).split()]
    found = any("".join(tokens[start:end]) == wanted
                for start in range(len(tokens)) if tokens[start]
                for end in range(start + 1, len(tokens) + 1))
    if not found:
        raise Rejected("the quote does not contain this identifier")
    if spec.pattern and not re.fullmatch(spec.pattern, wanted):
        raise Rejected("the identifier does not have the expected form")
    return wanted


def weekdays_named(quote_tokens):
    found = set()
    for token in quote_tokens:
        for name, number in WEEKDAYS.items():
            if any(token == name + suffix for suffix in WEEKDAY_SUFFIXES):
                found.add(number)
    return found


def relative_offset(quote_tokens):
    text = " ".join(quote_tokens)
    if contains(text, "übermorgen") or contains(text, "pasado mañana") or contains(text, "day after tomorrow"):
        return 2
    if contains(text, "tomorrow"):
        return 1
    for index, token in enumerate(quote_tokens):
        before = quote_tokens[index - 1] if index else ""
        if token == "morgen" and before != "guten":
            return 1
        if token == "mañana" and before not in {"la", "esta"}:
            return 1
    if any(t in {"today", "heute", "hoy"} for t in quote_tokens):
        return 0
    return None


def day_and_month(quote_text, raw_quote):
    month_names = "|".join(sorted(MONTHS, key=len, reverse=True))
    match = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th|ten|te)? (?:of |de )?({month_names})\b", quote_text)
    if match:
        return int(match[1]), MONTHS[match[2]]
    match = re.search(rf"\b({month_names}) (?:the )?(\d{{1,2}})(?:st|nd|rd|th)?\b", quote_text)
    if match:
        return int(match[2]), MONTHS[match[1]]
    match = re.search(r"\b(\d{1,2})\.(\d{1,2})\.", raw_quote)
    if match and 1 <= int(match[1]) <= 31 and 1 <= int(match[2]) <= 12:  # not a time ending a sentence
        return int(match[1]), int(match[2])
    return None


def part_of_day(quote_tokens):
    for index, token in enumerate(quote_tokens):
        before = quote_tokens[index - 1] if index else ""
        if token == "mañana" and before in {"la", "esta"}:
            return "morning"
        for word, part in PART_WORDS.items():
            if token == word or (token.endswith(word) and any(token.startswith(d) for d in WEEKDAYS)):
                return part
    return None


def parse_window(value):
    match = re.fullmatch(r"\s*(\d{4}-\d{2}-\d{2})(?:[ T](\d{1,2}:\d{2})(?:\s*-\s*(\d{1,2}:\d{2}))?)?\s*", str(value))
    if not match:
        raise Rejected("not a date in the expected format")
    try:
        day = date.fromisoformat(match[1])
        start = time.fromisoformat(match[2].zfill(5)) if match[2] else None
        end = time.fromisoformat(match[3].zfill(5)) if match[3] else None
    except ValueError:
        raise Rejected("not a real date or time") from None
    if start and end and end <= start:
        raise Rejected("the time window ends before it starts")
    return day, start, end


GERMAN_UNITS = {"ein": 1, "eins": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "funf": 5, "sechs": 6,
                "sieben": 7, "acht": 8, "neun": 9}
GERMAN_TENS = {"zwanzig": 20, "dreißig": 30, "dreissig": 30, "vierzig": 40, "fünfzig": 50, "funfzig": 50,
               "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90}
_UNIT = "|".join(sorted(GERMAN_UNITS, key=len, reverse=True))
_TENS = "|".join(sorted(GERMAN_TENS, key=len, reverse=True))
COMPOUND = re.compile(rf"(?<![\w])({_UNIT}|[1-9])\s*-?\s*und\s*-?\s*({_TENS}|[2-9]0)(?![\w])", re.IGNORECASE)


def compound_numbers(quote):
    """German numbers said unit first, as a speech recogniser may write them: "ein und 40", "einundvierzig",
    "drei und zwanzig" -> 41, 41, 23."""
    found = []
    for unit, tens in COMPOUND.findall(quote or ""):
        u = int(unit) if unit.isdigit() else GERMAN_UNITS[unit.casefold()]
        t = int(tens) if tens.isdigit() else GERMAN_TENS[tens.casefold()]
        found.append(t + u)
    return found


def check_address(value, quote):
    value = check_text(value, quote)
    if not re.search(r"\d", value):
        raise Rejected("no house number")
    numbers = set(re.findall(r"\d+", value))
    for number in compound_numbers(quote):
        if str(number) not in numbers:
            raise Rejected(f"the house number was said as {number} ('… und …'), but the address does not hold it")
    return value


PART_WINDOW_MINIMUM = timedelta(hours=2)


def check_time(start, end, quote):
    """The clock time (or window) must be what the caller said, to the minute.

    Only a part of the day ("morning", "Vormittag", "por la mañana") is never enough for an exact time. It can
    back a window that lies inside that part of the day and is at least two hours long.
    """
    said, ambiguous = times_said(quote)
    if to_clock(start.hour, start.minute) in said and (end is None or to_clock(end.hour, end.minute) in said):
        return
    window = PARTS_OF_DAY.get(part_of_day(tokens(quote)))
    if window:
        if end is None:
            raise Rejected("only a part of the day was said, not a time; book a window or ask the caller")
        length = datetime.combine(date.min, end) - datetime.combine(date.min, start)
        if window[0] <= start and end <= window[1] and length >= PART_WINDOW_MINIMUM:
            return
        raise Rejected("only a part of the day was said; the time window must lie inside it and last two hours or more")
    if ambiguous and not said:
        raise Rejected("the time is ambiguous (for example 'viertel zehn' can mean two times); ask the caller")
    if said:
        raise Rejected("the time does not match the time said in the quote (minutes included)")
    raise Rejected("the time is not stated in the quote")


def check_date_window(value, quote, profile, call_time: datetime, context=""):
    day, start, end = parse_window(value)
    local = call_time.astimezone(profile.zone)
    today = local.date()
    quote_tokens = tokens(quote)
    quote_text = " ".join(quote_tokens)

    named = weekdays_named(quote_tokens)
    offset = relative_offset(quote_tokens)
    explicit = day_and_month(quote_text, quote)
    if len(named | weekdays_named(context.split())) > 1:
        raise Rejected("more than one day was named")
    if not named and offset is None and explicit is None:
        raise Rejected("the quote does not name a day")
    if explicit and (day.day, day.month) != explicit:
        raise Rejected("the date does not match the day and month in the quote")
    if offset is not None and day != today + timedelta(days=offset):
        raise Rejected("the date does not match what was said (today, tomorrow)")
    if named:
        (weekday,) = named
        if day.weekday() != weekday:
            raise Rejected("the date is not on the weekday that was named")
        if explicit is None and offset is None:
            limit = 14 if NEXT_WORDS & set(quote_tokens) else 7
            if not 0 < (day - today).days <= limit:
                raise Rejected("the date is not the coming weekday that was named")

    if day < today or (day == today and start and start <= local.time()):
        raise Rejected("the date is in the past")
    if (day - today).days > 365:
        raise Rejected("the date is more than a year ahead")
    closed = profile.closed_on(day)
    if closed is not None:
        raise Rejected(f"the business is closed on that date ({closed})" if closed else "the business is closed on that date")
    ranges = profile.hours_on(day.weekday())
    if not ranges:
        raise Rejected("the business is closed on that day")
    if start:
        inside = [r for r in ranges if r[0] <= start < r[1]]
        if not inside or (end and end > inside[0][1]):
            raise Rejected("the time is outside opening hours")
        check_time(start, end, quote)
    else:
        # A bare date must not drop a clock time the caller said (found by kit-bench: "Donnerstag zwischen 8 und
        # 12 Uhr" was booked as Thursday with no time). A part of the day alone may still book the date alone.
        said, ambiguous = times_said(quote)
        if said or ambiguous:
            raise Rejected("a time was said, but the appointment has only a date; book the time or ask the caller")
    return {
        "date": day.isoformat(),
        "start": start.strftime("%H:%M") if start else None,
        "end": end.strftime("%H:%M") if end else None,
    }


def check_field(spec, proposal, transcript, profile, call_time, caller_number):
    value = (proposal or {}).get("value")
    quote = (proposal or {}).get("quote")
    if value in (None, "") or (isinstance(value, str) and not value.strip()):
        if spec.caller_id_fallback and caller_number:
            return FieldResult(spec.name, "accepted", caller_number, None, "caller_id")
        return FieldResult(spec.name, "missing", reason="not mentioned on the call")
    # A value said in pieces ("Neumann" ... later "Julia") is quoted as parts joined by "...".
    parts = [part for part in re.split(r"\s*(?:\.\.\.|…)\s*", quote or "") if normalise(part)]
    if not parts:
        return FieldResult(spec.name, "rejected", reason="the model gave no quote for this value")
    if not all(transcript.has(part) for part in parts):
        return FieldResult(spec.name, "rejected", reason="the quoted words are not in the transcript")
    quote = " ... ".join(parts)
    try:
        match spec.type:
            case "text":
                accepted = check_text(value, quote)
            case "address":
                accepted = check_address(value, quote)
            case "phone":
                accepted = check_phone(value, quote, profile)
            case "money":
                accepted = check_money(value, quote, profile)
            case "choice":
                accepted = check_choice(value, quote, spec)
            case "identifier":
                accepted = check_identifier(value, quote, spec)
            case "date_window":
                context = " ".join(transcript.context(part) for part in parts)
                accepted = check_date_window(value, quote, profile, call_time, context)
    except Rejected as problem:
        return FieldResult(spec.name, "rejected", quote=quote, reason=str(problem))
    return FieldResult(spec.name, "accepted", accepted, quote, "transcript")


def check_fields(profile, proposals, transcript, call_time, caller_number):
    """Check every profile field.

    Returns the results by name, the reasons that stop a booking (a required field missing or
    failing its check) and notes for staff (an optional value that failed and was left blank).
    """
    results = {}
    reasons = []
    notes = []
    for spec in profile.fields:
        result = check_field(spec, proposals.get(spec.name), transcript, profile, call_time, caller_number)
        results[spec.name] = result
        if result.status == "rejected" and spec.required:
            reasons.append(f"{field_label(spec)} rejected: {result.reason}")
        elif result.status == "rejected":
            result.value = None
            notes.append(f"{field_label(spec)} not verified, left blank ({result.reason})")
        elif result.status == "missing" and spec.required:
            reasons.append(f"{field_label(spec)} missing")
    return results, reasons, notes


def field_label(spec):
    return spec.name.replace("_", " ").capitalize()
