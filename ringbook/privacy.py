"""Phone number handling, pseudonymous hashes and log masking."""
from __future__ import annotations

import hashlib
import hmac
import logging
import re

import phonenumbers

PHONE_LIKE = re.compile(r"(?<![\w+])(?:\+|00|0)\d[\d \-/().]{5,}\d(?!\w)")


def to_e164(number, region):
    """Return the number in E.164 form, or None if it cannot be a phone number."""
    if not number or not str(number).strip():
        return None
    try:
        parsed = phonenumbers.parse(str(number), region)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_possible_number(parsed) or len(str(parsed.national_number)) < 6:
        return None
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def display_number(e164, home_region):
    """A number as people in the business write it: national format for the business's own country (0151 99990311),
    international for everyone else (+34 600 00 02 14)."""
    if not e164:
        return e164
    try:
        parsed = phonenumbers.parse(e164, home_region)
    except phonenumbers.NumberParseException:
        return e164
    home = parsed.country_code == phonenumbers.country_code_for_region(home_region)
    style = phonenumbers.PhoneNumberFormat.NATIONAL if home else phonenumbers.PhoneNumberFormat.INTERNATIONAL
    return phonenumbers.format_number(parsed, style)


def number_hash(key: bytes, e164):
    """A keyed hash of a number, used to find records and in audit entries without storing the number."""
    return hmac.new(key, e164.encode(), hashlib.sha256).hexdigest()


def mask_number(text):
    digits = re.sub(r"\D", "", text)
    if len(digits) < 7:
        return text
    prefix = "+" if text.startswith("+") else ""
    return f"{prefix}{digits[:2]}{'*' * (len(digits) - 4)}{digits[-2:]}"


def mask_text(text):
    return PHONE_LIKE.sub(lambda match: mask_number(match.group(0)), text)


class MaskPhoneNumbers(logging.Filter):
    """Masks anything that looks like a phone number before a log record is written."""

    def filter(self, record):
        message = record.getMessage()
        masked = mask_text(message)
        if masked != message:
            record.msg = masked
            record.args = None
        return True


def install_log_masking(logger=None):
    target = logger or logging.getLogger()
    if not any(isinstance(f, MaskPhoneNumbers) for f in target.filters):
        target.addFilter(MaskPhoneNumbers())
    for handler in target.handlers:
        if not any(isinstance(f, MaskPhoneNumbers) for f in handler.filters):
            handler.addFilter(MaskPhoneNumbers())
