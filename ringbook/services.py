"""Wires settings, profile, model router, destination and notifier together."""
from __future__ import annotations

from dataclasses import replace
from threading import Lock

from .config import Settings
from .crypto import Vault
from .destinations import make_destination
from .destinations.builtin import encrypt_existing
from .fixtures import load_fixtures
from .geocode import make_geocoder
from .notify import Notifier
from .pipeline import Pipeline, Services
from .profiles import all_profiles, load_profile
from .router import ChatClient, FakeChat, HostPolicy
from .speech import FakeSpeech, FasterWhisperSpeech, OpenAICompatibleSpeech
from .store import connect, migrate
from .telephony.twilio import TwilioRecordings
from .tickets import TicketSender


def make_llm(endpoint, policy, fixtures, transport=None):
    if endpoint.provider == "fake":
        return FakeChat(fixtures)
    if endpoint.provider in {"openai_compatible", "ollama"}:
        return ChatClient(endpoint, policy, transport=transport)
    raise ValueError(f"unknown LLM provider '{endpoint.provider}' (use fake, ollama or openai_compatible)")


def make_stt(endpoint, policy, fixtures, transport=None):
    match endpoint.provider:
        case "fake":
            return FakeSpeech(fixtures)
        case "faster_whisper":
            return FasterWhisperSpeech(endpoint.model or "small")
        case "openai_compatible":
            return OpenAICompatibleSpeech(endpoint, policy, transport=transport)
    raise ValueError(f"unknown speech provider '{endpoint.provider}' (use fake, faster_whisper or openai_compatible)")


def build_services(settings=None, profile=None, *, llm=None, stt=None, destination=None, geocoder=None,
                   transport=None):
    settings = settings or Settings.from_env()
    profile = profile or load_profile(settings.profile, settings.contacts)
    migrate(settings.db_path)
    vault = Vault(settings.encryption_keys)
    encrypt_existing(settings.db_path, vault, settings.hash_key)
    policy = HostPolicy.combine(profile.model_privacy, settings.privacy_mode, settings.allowed_model_hosts)
    fixtures = load_fixtures(profile.id)
    twilio = None
    if settings.twilio_account_sid and settings.twilio_auth_token:
        twilio = TwilioRecordings(settings, transport=transport)
    notifier = Notifier(settings, profile, transport=transport, vault=vault)
    tickets = TicketSender(settings, profile, vault, notifier, transport=transport) if profile.service_line else None
    return Services(
        settings=settings,
        profile=profile,
        vault=vault,
        llm=llm or make_llm(settings.llm, policy, fixtures, transport),
        stt=stt or make_stt(settings.stt, policy, fixtures, transport),
        destination=destination or make_destination(profile, settings, settings.db_path, vault, transport),
        notifier=notifier,
        policy=policy,
        twilio=twilio,
        tickets=tickets,
        geocoder=geocoder or make_geocoder(settings.geocoder, demo=settings.demo, transport=transport),
    )


class Workspace:
    """The services for the active profile, and for any other profile that has calls.

    In production there is one profile. In demo mode an admin can switch between the example
    profiles; every call keeps the id of the profile it came in under and is always processed
    with that profile.
    """

    def __init__(self, settings, services=None):
        self.settings = settings
        self.lock = Lock()
        self.cache = {}
        self.pipelines = {}
        if services is not None:
            self.cache[services.profile.id] = services
            self.active_id = services.profile.id
            return
        migrate(settings.db_path)
        self.active_id = settings.profile
        if settings.demo:
            with connect(settings.db_path) as conn:
                row = conn.execute("SELECT value FROM demo_settings WHERE key='profile'").fetchone()
            if row and row["value"] in all_profiles():
                self.active_id = row["value"]
        services = self.get(self.active_id)
        # RINGBOOK_PROFILE may be a path (a customer's own profile in the data volume): from here on the services
        # are found by the profile's id, which is what calls and pipelines use.
        self.cache[services.profile.id] = services
        self.active_id = services.profile.id

    def get(self, profile_id=None):
        profile_id = profile_id or self.active_id
        with self.lock:
            if profile_id not in self.cache:
                self.cache[profile_id] = build_services(replace(self.settings, profile=profile_id))
            return self.cache[profile_id]

    @property
    def active(self):
        return self.get(self.active_id)

    def pipeline(self, profile_id=None):
        services = self.get(profile_id)
        with self.lock:
            if services.profile.id not in self.pipelines:
                self.pipelines[services.profile.id] = Pipeline(services)
            return self.pipelines[services.profile.id]

    def switch(self, profile_id):
        if profile_id not in all_profiles():
            raise ValueError("unknown profile")
        self.get(profile_id)
        with connect(self.settings.db_path, write=True) as conn:
            conn.execute("INSERT INTO demo_settings (key, value) VALUES ('profile', ?)"
                         " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (profile_id,))
        self.active_id = profile_id

    def profiles_with_calls(self):
        with connect(self.settings.db_path) as conn:
            ids = {row["profile_id"] for row in conn.execute("SELECT DISTINCT profile_id FROM calls")}
        return sorted((ids & set(all_profiles())) | {self.active_id})
