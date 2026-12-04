"""Does the address the caller gave exist, as it was heard?

A misheard street ("Kästerneneile 40" for "Kastanienallee 41") passes every transcript check, because it is in the
transcript. So an address from the recording is looked up in an address service, limited to the countries the
business configures. Ringbook books on its own only when the service finds exactly that street, house number and
(when one was said) postcode, in one place. Anything else goes to staff with the reason and the closest match; Ringbook
never corrects an address by itself.

Only the address text is sent, never the caller's name or number.
"""
from __future__ import annotations

import difflib
import re
import unicodedata

import httpx

from .router import HostRefused

NOT_CONFIGURED = "the address could not be checked (no address service is configured)"
UNAVAILABLE = "the address could not be checked (the address service did not answer)"

STREET_WORDS = [
    (r"\bstra(?:ss|ß)e\b|\bstr\b\.?", "str"),
    (r"(?<=\w)stra(?:ss|ß)e\b|(?<=\w)str\b\.?", "str"),
    (r"\bc/\s*", "calle "),
    (r"\bavda\b\.?|\bav\b\.?", "avenida"),
    (r"\bpl\b\.?", "platz"),
    (r"\bst\b\.?(?=\s|$)", "street"),
    (r"\brd\b\.?(?=\s|$)", "road"),
]


def fold(text):
    """Lower case, accents and umlauts kept as letters, ß as ss, punctuation gone."""
    text = unicodedata.normalize("NFC", str(text or "")).casefold().replace("ß", "ss")
    for pattern, replacement in STREET_WORDS:
        text = re.sub(pattern, replacement, text)
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def squash(text):
    return re.sub(r"\s+", "", fold(text))


def postcodes_in(value):
    """Postcode-like tokens in the address as heard: 4 or 5 digits (DE, ES, AT, CH ...); '10.435' counts as 10435."""
    text = re.sub(r"(?<=\d)[.\s](?=\d{3}\b)", "", str(value or ""))
    return set(re.findall(r"(?<!\d)\d{4,5}(?!\d)", text))


def place_of(components):
    return (fold(components.get("road")), fold(components.get("house_number")), squash(components.get("postcode")))


def describe(components):
    street = " ".join(p for p in (components.get("road"), components.get("house_number")) if p)
    town = " ".join(p for p in (components.get("postcode"),
                                components.get("city") or components.get("town") or components.get("village")) if p)
    return ", ".join(p for p in (street, town) if p) or "?"


def judge(value, results):
    """None if exactly one place matches the address as heard, else the reason for staff."""
    heard = fold(value)
    heard_squashed = squash(value)
    heard_tokens = set(heard.split())
    said_postcodes = postcodes_in(value)
    matches = set()
    for result in results:
        c = result.get("components") or {}
        road, number, postcode = place_of(c)
        if not road or not number:
            continue
        if road not in heard and road.replace(" ", "") not in heard_squashed:
            continue
        if number not in heard_tokens:
            continue
        if said_postcodes and postcode and postcode not in said_postcodes:
            continue
        matches.add((road, number, postcode))
    if len(matches) == 1:
        return None
    if len(matches) > 1:
        return "more than one place has this street and house number; check the postcode or town with the caller"
    if not results:
        return "the address service found no such address"
    closest = describe(results[0].get("components") or {})
    return f"the address service did not find this address as heard (closest: {closest})"


class OpenCageGeocoder:
    """OpenCage (OpenCage GmbH, Berlin; servers in the EU). `no_record=1` asks it not to log the query."""

    def __init__(self, endpoint, *, transport=None):
        if not endpoint.api_key:
            raise ValueError("GEOCODER_API_KEY is required for the opencage address service")
        self.endpoint = endpoint
        self.base_url = (endpoint.base_url or "https://api.opencagedata.com/geocode/v1").rstrip("/")
        self.client = httpx.Client(timeout=10, transport=transport)

    def search(self, value, countries, language):
        response = self.client.get(f"{self.base_url}/json", params={
            "q": value, "key": self.endpoint.api_key, "countrycode": ",".join(c.lower() for c in countries),
            "language": language, "limit": 5, "no_annotations": 1, "no_record": 1,
        })
        response.raise_for_status()
        return response.json().get("results") or []

    def verify(self, value, countries, language):
        try:
            results = self.search(value, countries, language)
        except (httpx.HTTPError, ValueError, HostRefused):
            return UNAVAILABLE
        return judge(value, results)


class FakeGeocoder:
    """For the demo and tests. Without a list of addresses it finds every address as heard (the demo data is
    fictional); with one it behaves like a real service limited to those addresses."""

    def __init__(self, addresses=None):
        self.addresses = addresses
        self.queries = []

    def search(self, value, countries, language):
        heard = fold(value)
        allowed = {c.upper() for c in countries}
        found = [a for a in self.addresses if (a.get("country_code") or "").upper() in allowed]
        scored = sorted(found, key=lambda a: -difflib.SequenceMatcher(None, heard, fold(describe(a))).ratio())
        return [{"components": a} for a in scored[:5]
                if difflib.SequenceMatcher(None, heard, fold(describe(a))).ratio() > 0.4]

    def verify(self, value, countries, language):
        self.queries.append((value, tuple(countries), language))
        if self.addresses is None:
            return None
        return judge(value, self.search(value, countries, language))


class NoGeocoder:
    def verify(self, value, countries, language):
        return NOT_CONFIGURED


def make_geocoder(endpoint, *, demo, transport=None):
    provider = endpoint.provider or ("fake" if demo else "none")
    match provider:
        case "fake":
            return FakeGeocoder()
        case "opencage":
            return OpenCageGeocoder(endpoint, transport=transport)
        case "none":
            return NoGeocoder()
    raise ValueError(f"unknown address service '{provider}' (use none, fake or opencage)")
