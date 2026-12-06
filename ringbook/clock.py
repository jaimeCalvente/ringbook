"""Times of day said aloud, in German, English and Spanish, as minutes after midnight.

The check wants to know which clock times a quote can mean, so a booking at 10:45 is not accepted
because the caller said "ten". Every phrase is read to the minute: "halb zehn" is 9:30, "quarter past ten"
10:15, "a las diez y media" 10:30. Times are compared modulo twelve hours, because callers say "ten" for 10:00
and 22:00 alike and the opening hours decide which is meant.

A phrase that two regions read differently ("viertel zehn" is 9:15 in Berlin and 9:45 in Bavaria) is reported
as ambiguous and backs no time at all, so staff ask the caller.
"""
from __future__ import annotations

import re

HALF_DAY = 12 * 60

HOURS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "noon": 12, "midday": 12,
    "eins": 1, "ein": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8,
    "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12,
    "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
    "nueve": 9, "diez": 10, "once": 11, "doce": 12, "mediodía": 12,
}
MINUTES = {
    "five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "fünf": 5, "zehn": 10, "fünfzehn": 15, "zwanzig": 20, "fünfundzwanzig": 25, "dreißig": 30, "dreissig": 30,
    "fünfunddreißig": 35, "vierzig": 40, "fünfundvierzig": 45, "fünfzig": 50,
    "cinco": 5, "diez": 10, "quince": 15, "veinte": 20, "veinticinco": 25, "treinta": 30, "cuarenta": 40,
    "cincuenta": 50,
}
# English compounds said as two words: "twenty five past nine".
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
UNITS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
AMBIGUOUS = "ambiguous"


def to_clock(hour, minute):
    return (hour * 60 + minute) % HALF_DAY


def number(token):
    """An hour or minute written as digits or said as a word, or None."""
    if token.isdigit():
        return int(token)
    return HOURS.get(token)


def hour_of(token):
    value = number(token)
    return value if value is not None and 0 <= value <= 24 else None


def minute_at(tokens, i):
    """A minute amount starting at tokens[i]: (minutes, tokens used) or None. Handles 'twenty five'."""
    token = tokens[i] if i < len(tokens) else ""
    if token in TENS and i + 1 < len(tokens) and tokens[i + 1] in UNITS:
        return TENS[token] + UNITS[tokens[i + 1]], 2
    if token.isdigit() and 1 <= int(token) <= 59:
        return int(token), 1
    if token in MINUTES:
        return MINUTES[token], 1
    return None


CLOCK = re.compile(r"(?<![\d.:])(\d{1,2})(?:\s*[:.h]\s*|\s*uhr\s+)([0-5]\d)(?![\d:]|\.\d)")
AM_PM = re.compile(r"(?<![\d.:])(\d{1,2})\s*[ap]\.?\s?m\b\.?")
O_CLOCK = re.compile(r"(?<![\d.:])(\d{1,2})\s*(?:uhr|o'?\s?clock|en\s+punto)\b")


def times_said(quote):
    """The clock times a quote can mean, as minutes after midnight modulo twelve hours, and whether it holds a
    phrase that cannot be read safely. Returns (times, ambiguous)."""
    text = (quote or "").casefold().replace("’", "'")
    found, ambiguous = set(), False

    def take(hour, minute):
        if 0 <= hour <= 24:
            found.add(to_clock(hour, minute))
        return " "

    text = CLOCK.sub(lambda m: take(int(m[1]), int(m[2])), text)
    text = O_CLOCK.sub(lambda m: take(int(m[1]), 0), text)
    text = AM_PM.sub(lambda m: take(int(m[1]), 0), text)  # "5pm" is 5 modulo twelve hours, like a bare "five"
    tokens = re.sub(r"[^\w\s]|_", " ", text).split()

    def hour_at(i):
        return hour_of(tokens[i]) if i < len(tokens) else None

    i = 0
    while i < len(tokens):
        token = tokens[i]
        used = 0
        # German: "halb zehn", "viertel nach zehn", "zehn vor neun", "fünf vor halb zehn", "dreiviertel zehn".
        if token in {"fünf"} and tokens[i + 1:i + 3] in (["vor", "halb"], ["nach", "halb"]) and hour_at(i + 3):
            before = tokens[i + 1] == "vor"
            take(hour_at(i + 3) - 1, 25 if before else 35)
            used = 4
        elif token == "halb" and hour_at(i + 1):
            take(hour_at(i + 1) - 1, 30)
            used = 2
        elif token == "dreiviertel" and hour_at(i + 1):
            take(hour_at(i + 1) - 1, 45)
            used = 2
        elif token == "drei" and tokens[i + 1:i + 2] == ["viertel"] and hour_at(i + 2):
            take(hour_at(i + 2) - 1, 45)
            used = 3
        elif token == "viertel":
            if tokens[i + 1:i + 2] == ["nach"] and hour_at(i + 2):
                take(hour_at(i + 2), 15)
                used = 3
            elif tokens[i + 1:i + 2] == ["vor"] and hour_at(i + 2):
                take(hour_at(i + 2) - 1, 45)
                used = 3
            elif hour_at(i + 1):
                ambiguous, used = True, 2
        # English: "half past ten", "half ten", "quarter past ten", "quarter to ten", "twenty to ten".
        elif token == "half" and tokens[i + 1:i + 2] == ["past"] and hour_at(i + 2):
            take(hour_at(i + 2), 30)
            used = 3
        elif token == "half" and hour_at(i + 1):
            take(hour_at(i + 1), 30)
            used = 2
        elif token == "quarter" and tokens[i + 1:i + 2] in (["past"], ["to"]) and hour_at(i + 2):
            past = tokens[i + 1] == "past"
            take(hour_at(i + 2) - (0 if past else 1), 15 if past else 45)
            used = 3
        # "<minutes> nach/past <hour>" and "<minutes> vor/to <hour>".
        elif (minutes := minute_at(tokens, i)) and tokens[i + minutes[1]:i + minutes[1] + 1] in (["nach"], ["past"], ["vor"], ["to"]) \
                and hour_at(i + minutes[1] + 1):
            after = tokens[i + minutes[1]] in {"nach", "past"}
            hour = hour_at(i + minutes[1] + 1)
            take(hour if after else hour - 1, minutes[0] if after else 60 - minutes[0])
            used = minutes[1] + 2
        elif hour_at(i) is not None:
            hour = hour_at(i)
            after = tokens[i + 1:i + 3]
            # Spanish: "las diez y media", "y cuarto", "menos cuarto", "y veinte", "menos diez", "en punto".
            if after[:1] == ["y"] and after[1:2] == ["media"]:
                take(hour, 30)
                used = 3
            elif after[:1] == ["y"] and after[1:2] == ["cuarto"]:
                take(hour, 15)
                used = 3
            elif after[:1] == ["menos"] and after[1:2] == ["cuarto"]:
                take(hour - 1, 45)
                used = 3
            elif after[:1] in (["y"], ["menos"]) and (extra := minute_at(tokens, i + 2)):
                if after[0] == "y":
                    take(hour, extra[0])
                else:
                    take(hour - 1, 60 - extra[0])
                used = 2 + extra[1]
            # "ten thirty", "nine fifteen" (English), "zehn uhr dreißig", "zehn uhr fünfzehn".
            elif after[:1] == ["uhr"] and (extra := minute_at(tokens, i + 2)) and extra[0] >= 10:
                take(hour, extra[0])
                used = 2 + extra[1]
            elif after[:1] == ["uhr"]:
                take(hour, 0)
                used = 2
            elif tokens[i + 1:i + 2] and (tokens[i + 1] == "fifteen" or tokens[i + 1] in TENS)                     and (extra := minute_at(tokens, i + 1)):
                take(hour, extra[0])
                used = 1 + extra[1]
            else:
                take(hour, 0)
                used = 1
        i += max(used, 1)
    return found, ambiguous
