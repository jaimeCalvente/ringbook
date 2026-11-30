"""Twilio: answer with TwiML, forward to staff with recording, collect the recording afterwards.

Any existing number can use this through call forwarding, for example a Deutsche Telekom
business line forwarding to a Twilio number in the Ireland region.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
from urllib.parse import urlsplit
from xml.sax.saxutils import escape, quoteattr

import httpx

SAY_LANGUAGES = {"de": "de-DE", "es": "es-ES", "en": "en-GB"}


def expected_signature(auth_token, url, params):
    payload = url + "".join(f"{key}{params[key]}" for key in sorted(params))
    digest = hmac.new(auth_token.encode(), payload.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def valid_signature(auth_token, url, params, supplied):
    if not auth_token or not supplied:
        return False
    return hmac.compare_digest(expected_signature(auth_token, url, params), supplied)


def say(profile, texts):
    language = profile.language
    text = texts.get(language, "").strip()
    if not text:
        return ""
    return f"<Say language={quoteattr(SAY_LANGUAGES[language])}>{escape(text)}</Say>"


def dial(profile, public_url, *, record):
    numbers = "".join(f"<Number>{escape(n)}</Number>" for n in profile.telephony.staff_numbers)
    attributes = f' timeout="{profile.telephony.dial_timeout_seconds}"'
    if record:
        callback = quoteattr(f"{public_url}/telephony/twilio/recording")
        attributes += (f' record="record-from-answer-dual" recordingStatusCallback={callback}'
                       ' recordingStatusCallbackEvent="completed"')
    return f"<Dial{attributes}>{numbers}</Dial>"


def twiml(body):
    return f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>'


def answer(profile, public_url):
    """TwiML for an incoming call, following the profile's recording mode."""
    if not profile.telephony.staff_numbers:
        return twiml("<Hangup/>")
    mode = profile.recording.mode
    if mode == "off":
        return twiml(dial(profile, public_url, record=False))
    if mode == "announce":
        return twiml(say(profile, profile.recording.announcement) + dial(profile, public_url, record=True))
    action = quoteattr(f"{public_url}/telephony/twilio/consent")
    gather = f'<Gather numDigits="1" timeout="6" action={action}>{say(profile, profile.recording.consent_prompt)}</Gather>'
    return twiml(gather + f"<Redirect>{escape(public_url)}/telephony/twilio/consent</Redirect>")


def after_consent(profile, public_url, digits):
    return twiml(dial(profile, public_url, record=digits == "1"))


class TwilioRecordings:
    def __init__(self, settings, *, transport=None):
        self.settings = settings
        self.auth = (settings.twilio_account_sid, settings.twilio_auth_token)
        self.api_host = urlsplit(settings.twilio_api_base).hostname
        # Twilio answers a media request with a redirect to its storage host.
        self.client = httpx.Client(timeout=60, transport=transport, follow_redirects=True)

    def recording_url_allowed(self, url):
        parts = urlsplit(url or "")
        host = parts.hostname or ""
        return parts.scheme == "https" and host in {self.api_host, "api.twilio.com"}

    def download(self, meta):
        url = meta.get("recording_url", "")
        if not self.recording_url_allowed(url):
            raise OSError("recording URL is not a Twilio API address")
        params = {"RequestedChannels": "2"} if meta.get("dual_channel") else {}
        try:
            response = self.client.get(url + ".wav", params=params, auth=self.auth)
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise OSError(f"Twilio download failed: {type(error).__name__}") from None
        return response.content

    def delete(self, meta):
        sid = meta.get("recording_sid", "")
        if not sid:
            return
        url = (f"{self.settings.twilio_api_base}/2010-04-01/Accounts/{self.settings.twilio_account_sid}"
               f"/Recordings/{sid}.json")
        try:
            response = self.client.delete(url, auth=self.auth)
            if response.status_code not in {204, 404}:
                response.raise_for_status()
        except httpx.HTTPError as error:
            raise OSError(f"Twilio delete failed: {type(error).__name__}") from None
