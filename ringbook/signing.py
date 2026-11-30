"""HMAC-SHA256 signatures with a timestamp, for the upload endpoint and the webhook destination."""
from __future__ import annotations

import hashlib
import hmac
import time

MAX_SKEW_SECONDS = 300


def signature(secret, timestamp, message: bytes):
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + message, hashlib.sha256).hexdigest()


def verify(secret, timestamp, message: bytes, supplied, *, now=None):
    """Return None when valid, otherwise the reason for refusing."""
    if not secret:
        return "no shared secret is configured"
    if not timestamp or not timestamp.isdigit():
        return "missing timestamp"
    if abs((now or time.time()) - int(timestamp)) > MAX_SKEW_SECONDS:
        return "timestamp is too old or in the future"
    expected = signature(secret, timestamp, message)
    if not supplied or not hmac.compare_digest(expected, supplied.removeprefix("v1=")):
        return "signature does not match"
    return None


def signed_headers(secret, message: bytes, *, now=None):
    timestamp = str(int(now or time.time()))
    return {"X-Ringbook-Timestamp": timestamp, "X-Ringbook-Signature": "v1=" + signature(secret, timestamp, message)}
