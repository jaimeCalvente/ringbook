"""Settings read from the environment. Every variable is listed in .env.example."""
from __future__ import annotations

import hashlib
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet

from .crypto import DEMO_ENCRYPTION_KEY, keys_from_env
from .profiles import ROOT

MIN_SECRET_LENGTH = 32
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class ConfigError(SystemExit):
    """The environment is not safe or complete enough to start. Exits with the message, no traceback."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("Ringbook cannot start:\n  - " + "\n  - ".join(self.problems)
                         + "\nCreate keys with: python -m ringbook.crypto generate-keys")


def env(name, default=""):
    return os.getenv(f"RINGBOOK_{name}", default).strip()


def env_list(name, default=""):
    return [item.strip() for item in env(name, default).split(",") if item.strip()]


# Deployment contacts of a service line, by the profile part they replace and the variable (without RINGBOOK_) that
# sets them. Comma-separated; "address:de" picks the recipient's language (default: the profile's first language).
CONTACTS = {
    "on_call_sms": "ONCALL_SMS_TO",
    "on_call_email": "ONCALL_EMAIL_TO",
    "backup_sms": "ONCALL_BACKUP_SMS_TO",
    "backup_email": "ONCALL_BACKUP_EMAIL_TO",
    "ticket_email": "TICKET_EMAIL_TO",
    "after_hours_numbers": "AFTER_HOURS_NUMBERS",
    "urgent_numbers": "URGENT_NUMBERS",
}


def env_flag(name, default="0"):
    return env(name, default).lower() in {"1", "true", "yes"}


def data_dir_from_env():
    return Path(env("DATA_DIR") or ROOT / "data")


def check_production(keys, secret, hash_secret, public_url, seed):
    """Everything real data needs, from the environment. Returns a list of problems."""
    problems = []
    if not keys:
        problems.append("RINGBOOK_ENCRYPTION_KEYS is not set")
    else:
        for key in keys:
            try:
                Fernet(key)
            except (ValueError, TypeError):
                problems.append("RINGBOOK_ENCRYPTION_KEYS holds a value that is not a Fernet key")
                break
    if len(secret) < MIN_SECRET_LENGTH:
        problems.append(f"RINGBOOK_SECRET must be set to at least {MIN_SECRET_LENGTH} characters")
    if len(hash_secret) < MIN_SECRET_LENGTH:
        problems.append(f"RINGBOOK_HASH_KEY must be set to at least {MIN_SECRET_LENGTH} characters")
    parts = urlsplit(public_url)
    if parts.scheme != "https" and (parts.hostname or "") not in LOOPBACK_HOSTS:
        problems.append("RINGBOOK_PUBLIC_URL must be an https:// address (TLS is terminated by the reverse proxy)")
    if seed:
        problems.append("RINGBOOK_SEED creates accounts with a published password and needs RINGBOOK_DEMO=1")
    return problems


@dataclass
class ModelEndpoint:
    provider: str
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    reasoning_effort: str = ""


@dataclass
class Settings:
    data_dir: Path
    profile: str
    encryption_keys: list[str]
    secret_key: bytes
    hash_key: bytes
    public_url: str = "http://127.0.0.1:8160"
    allowed_hosts: list[str] = field(default_factory=lambda: ["127.0.0.1", "localhost"])
    llm: ModelEndpoint = field(default_factory=lambda: ModelEndpoint("fake"))
    stt: ModelEndpoint = field(default_factory=lambda: ModelEndpoint("fake"))
    geocoder: ModelEndpoint = field(default_factory=lambda: ModelEndpoint(""))  # "": fake in demo, none otherwise
    privacy_mode: str = ""
    allowed_model_hosts: list[str] = field(default_factory=list)
    upload_secret: str = ""
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_sms_from: str = ""
    twilio_api_base: str = "https://api.twilio.com"
    twilio_delete_recordings: bool = True
    webhook_secret: str = ""
    ticket_webhook_url: str = ""
    ticket_webhook_secret: str = ""
    smtp_host: str = ""
    smtp_port: int = 25
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "ringbook@localhost"
    smtp_starttls: bool = False
    chat_webhook_url: str = ""
    watch_dir: Path | None = None
    seed: bool = False
    demo: bool = False
    background: bool = True
    demo_keys: bool = False
    stuck_hours: int = 2
    # Who is on call, and the numbers to ring, for this deployment (see CONTACTS): they change with the rota and
    # belong to the customer, so they come from the environment and replace what the profile says.
    contacts: dict[str, list[str]] = field(default_factory=dict)

    @property
    def db_path(self):
        return self.data_dir / "ringbook.db"

    @property
    def audio_dir(self):
        return self.data_dir / "audio"

    @property
    def secure_cookies(self):
        return self.public_url.startswith("https://") or not self.demo

    @classmethod
    def from_env(cls, **overrides):
        data_dir = Path(overrides.pop("data_dir", None) or data_dir_from_env())
        keys = keys_from_env()
        secret = env("SECRET")
        hash_secret = env("HASH_KEY")
        public_url = env("PUBLIC_URL", "http://127.0.0.1:8160").rstrip("/")
        demo = overrides.get("demo", env_flag("DEMO"))
        demo_keys = False
        if not demo:
            problems = check_production(keys, secret, hash_secret, public_url, env_flag("SEED"))
            if problems:
                raise ConfigError(problems)
        elif not keys or not hash_secret:
            # Fictional data only: fixed keys keep a demo database readable after a restart, and no key file is written.
            demo_keys = True
            keys = keys or [DEMO_ENCRYPTION_KEY]
            hash_secret = hash_secret or "ringbook-demo-hash-key"
        values = {
            "data_dir": data_dir,
            "profile": env("PROFILE", "appliance-repair-berlin"),
            "encryption_keys": keys,
            "demo_keys": demo_keys,
            "secret_key": hashlib.sha256(secret.encode()).digest() if len(secret) >= 32 else secrets.token_bytes(32),
            "hash_key": hashlib.sha256(hash_secret.encode()).digest(),
            "public_url": public_url,
            "allowed_hosts": env_list("ALLOWED_HOSTS", "127.0.0.1,localhost"),
            "llm": ModelEndpoint(
                provider=env("LLM_PROVIDER", "fake"),
                base_url=env("LLM_BASE_URL", "http://localhost:11434/v1"),
                model=env("LLM_MODEL", "qwen3.5:4b"),
                api_key=env("LLM_API_KEY"),
                reasoning_effort=env("LLM_REASONING_EFFORT"),
            ),
            "stt": ModelEndpoint(
                provider=env("STT_PROVIDER", "fake"),
                base_url=env("STT_BASE_URL"),
                model=env("STT_MODEL", "small"),
                api_key=env("STT_API_KEY"),
            ),
            "geocoder": ModelEndpoint(
                provider=env("GEOCODER_PROVIDER"),
                base_url=env("GEOCODER_BASE_URL"),
                api_key=env("GEOCODER_API_KEY"),
            ),
            "privacy_mode": env("PRIVACY_MODE"),
            "allowed_model_hosts": env_list("ALLOWED_MODEL_HOSTS"),
            "upload_secret": env("UPLOAD_SECRET"),
            "twilio_account_sid": env("TWILIO_ACCOUNT_SID"),
            "twilio_auth_token": env("TWILIO_AUTH_TOKEN"),
            "twilio_sms_from": env("TWILIO_SMS_FROM"),
            "twilio_api_base": env("TWILIO_API_BASE", "https://api.twilio.com").rstrip("/"),
            "twilio_delete_recordings": env_flag("TWILIO_DELETE_RECORDINGS", "1"),
            "webhook_secret": env("WEBHOOK_SECRET"),
            "ticket_webhook_url": env("TICKET_WEBHOOK_URL"),
            "ticket_webhook_secret": env("TICKET_WEBHOOK_SECRET"),
            "smtp_host": env("SMTP_HOST"),
            "smtp_port": int(env("SMTP_PORT", "25")),
            "smtp_user": env("SMTP_USER"),
            "smtp_password": env("SMTP_PASSWORD"),
            "smtp_from": env("SMTP_FROM", "ringbook@localhost"),
            "smtp_starttls": env_flag("SMTP_STARTTLS"),
            "chat_webhook_url": env("CHAT_WEBHOOK_URL"),
            "watch_dir": Path(env("WATCH_DIR")) if env("WATCH_DIR") else None,
            "seed": env_flag("SEED"),
            "demo": demo,
            "stuck_hours": int(env("STUCK_HOURS", "2")),
            "contacts": {key: env_list(name) for key, name in CONTACTS.items() if env_list(name)},
        }
        values.update(overrides)
        if not values["demo"] and values["geocoder"].provider == "fake":
            raise ConfigError(["GEOCODER_PROVIDER=fake finds every address and is for the demo only; use opencage or none"])
        return cls(**values)
