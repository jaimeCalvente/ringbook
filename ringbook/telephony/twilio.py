"""Twilio: answer with TwiML, forward to staff with recording, collect the recording afterwards.

Any existing number can use this through call forwarding, for example a Deutsche Telekom
business line forwarding to a Twilio number in the Ireland region.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
from datetime import UTC, datetime
from urllib.parse import urlsplit
from xml.sax.saxutils import escape, quoteattr

import httpx
import phonenumbers

SAY_LANGUAGES = {"de": "de-DE", "es": "es-ES", "en": "en-GB"}


def expected_signature(auth_token, url, params):
    payload = url + "".join(f"{key}{params[key]}" for key in sorted(params))
    digest = hmac.new(auth_token.encode(), payload.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def valid_signature(auth_token, url, params, supplied):
    if not auth_token or not supplied:
        return False
    return hmac.compare_digest(expected_signature(auth_token, url, params), supplied)


ANSWERED = {"completed", "answered"}
UNANSWERED = {"no-answer", "busy", "failed"}


# Before anyone has spoken the caller's country code is the only hint about the language.
COUNTRY_LANGUAGES = {49: "de", 43: "de", 41: "de", 34: "es", 44: "en", 353: "en"}


def call_language(profile, caller=None):
    """The language for a prompt played before the caller has said anything: the one for the caller's country
    code (+49/+43/+41 German, +34 Spanish, +44/+353 English), if the profile offers it, else the profile's first."""
    try:
        code = phonenumbers.parse(caller, None).country_code if caller else None
    except phonenumbers.NumberParseException:
        code = None
    language = COUNTRY_LANGUAGES.get(code)
    return language if language in profile.languages else profile.language


def say(profile, texts, language=None):
    """A <Say> in the call's language, from the profile's text for that language."""
    language = language if language in SAY_LANGUAGES else call_language(profile)
    text = (texts.get(language) or texts.get(profile.language) or "").strip()
    if not text:
        return ""
    return f"<Say language={quoteattr(SAY_LANGUAGES[language])}>{escape(text)}</Say>"


def numbers_now(profile, now=None):
    """Who to ring: the staff numbers, or outside opening hours and on closed days the after-hours (on-call)
    numbers when the profile has them."""
    if profile.telephony.after_hours_numbers and not profile.is_open(now or datetime.now(UTC)):
        return profile.telephony.after_hours_numbers
    return profile.telephony.staff_numbers


def urgent_numbers(profile):
    line = profile.service_line
    return (line.urgent_numbers if line else []) or profile.telephony.after_hours_numbers


def dial(profile, public_url, *, record, numbers=None, now=None):
    numbers = "".join(f"<Number>{escape(n)}</Number>" for n in (numbers or numbers_now(profile, now)))
    # The action URL is called when the dialled leg ends, whatever the result; that is how a call nobody
    # answered is noticed.
    action = quoteattr(f"{public_url}/telephony/twilio/dial-status")
    attributes = f' timeout="{profile.telephony.dial_timeout_seconds}" action={action}'
    if record:
        callback = quoteattr(f"{public_url}/telephony/twilio/recording")
        attributes += (f' record="record-from-answer-dual" recordingStatusCallback={callback}'
                       ' recordingStatusCallbackEvent="completed"')
    return f"<Dial{attributes}>{numbers}</Dial>"


def twiml(body):
    return f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>'


def connect_staff(profile, public_url, *, record, language=None):
    """Ring staff, or on a service line with the urgent key first offer it: pressing 9 rings the on-call engineer
    at once (handled by the urgent endpoint, which then dials)."""
    line = profile.service_line
    if line and line.urgent_key:
        action = quoteattr(f"{public_url}/telephony/twilio/urgent")
        prompt = say(profile, line.urgent_prompt, language)
        return (f'<Gather numDigits="1" timeout="5" action={action}>{prompt}</Gather>'
                f"<Redirect>{escape(public_url)}/telephony/twilio/urgent</Redirect>")
    return dial(profile, public_url, record=record)


def after_urgent(profile, public_url, *, record, urgent):
    """After the urgent prompt: 9 rings the urgent (on-call) numbers, anything else the usual ones."""
    return twiml(dial(profile, public_url, record=record, numbers=urgent_numbers(profile) if urgent else None))


def urgent_pressed(profile, digits):
    line = profile.service_line
    return bool(line and line.urgent_key) and (digits or "").strip() == "9"


def answer(profile, public_url, language=None):
    """TwiML for an incoming call, following the profile's recording mode."""
    if not (profile.telephony.staff_numbers or profile.telephony.after_hours_numbers):
        return twiml("<Hangup/>")
    mode = profile.recording.mode
    if mode == "off":
        return twiml(connect_staff(profile, public_url, record=False, language=language))
    if mode == "announce":
        return twiml(say(profile, profile.recording.announcement, language)
                     + connect_staff(profile, public_url, record=True, language=language))
    action = quoteattr(f"{public_url}/telephony/twilio/consent")
    prompt = say(profile, profile.recording.consent_prompt, language)
    gather = f'<Gather numDigits="1" timeout="6" action={action}>{prompt}</Gather>'
    return twiml(gather + f"<Redirect>{escape(public_url)}/telephony/twilio/consent</Redirect>")


def consent_decision(profile, digits):
    """Whether to record, and how the caller declined when not. Returns (record, detail); detail is None when
    recording, otherwise "pressed 2" or "no key pressed"."""
    digits = (digits or "").strip()
    if profile.recording.consent_style == "press_to_decline":
        return (False, "pressed 2") if digits == "2" else (True, None)
    if digits == "1":
        return True, None
    return False, f"pressed {digits}" if digits else "no key pressed"


def after_consent(profile, public_url, record, language=None):
    notice = "" if record else say(profile, profile.recording.declined_notice, language)
    return twiml(notice + connect_staff(profile, public_url, record=record, language=language))


def after_dial(profile, public_url, status, language=None):
    """What the caller hears when the dialled leg ends. Unanswered calls go to voicemail."""
    voicemail = profile.voicemail
    if status not in UNANSWERED or not voicemail.enabled:
        return twiml("<Hangup/>")
    done = quoteattr(f"{public_url}/telephony/twilio/hangup")
    callback = quoteattr(f"{public_url}/telephony/twilio/voicemail")
    record = (f'<Record maxLength="{voicemail.max_seconds}" playBeep="true" trim="trim-silence" action={done}'
              f' recordingStatusCallback={callback} recordingStatusCallbackEvent="completed"/>')
    return twiml(say(profile, voicemail.prompt, language) + record + "<Hangup/>")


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
