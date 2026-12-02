"""Encryption at rest for audio files and transcript text.

RINGBOOK_ENCRYPTION_KEYS holds one or more Fernet keys separated by commas. New data is
always encrypted with the first key; older keys are only used to read. To rotate, put a new
key first, keep the old one after it, run `python -m ringbook.crypto rotate`, then remove
the old key.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import sys
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken, MultiFernet


class Vault:
    def __init__(self, keys):
        if not keys:
            raise ValueError("at least one encryption key is needed")
        self.fernet = MultiFernet([Fernet(key) for key in keys])

    def encrypt(self, data: bytes) -> bytes:
        return self.fernet.encrypt(data)

    def decrypt(self, token: bytes) -> bytes:
        try:
            return self.fernet.decrypt(token)
        except InvalidToken:
            raise ValueError("data was encrypted with a key that is not configured") from None

    def encrypt_text(self, text):
        return None if text is None else self.encrypt(text.encode()).decode()

    def decrypt_text(self, token):
        return None if token is None else self.decrypt(token.encode()).decode()

    def encrypt_json(self, value):
        return None if value is None else self.encrypt_text(json.dumps(value, ensure_ascii=False))

    def decrypt_json(self, token):
        return None if token is None else json.loads(self.decrypt_text(token))

    def rotate(self, token: bytes) -> bytes:
        return self.fernet.rotate(token)


# Demo mode with no keys configured uses this published key. It protects nothing: the demo holds fictional data only.
DEMO_ENCRYPTION_KEY = base64.urlsafe_b64encode(hashlib.sha256(b"ringbook-demo-encryption-key").digest()).decode()


def keys_from_env():
    """The configured keys, the first used for new data. Never writes a key file."""
    return [k.strip() for k in os.getenv("RINGBOOK_ENCRYPTION_KEYS", "").split(",") if k.strip()]


def generate_keys():
    """Fresh values for the three required settings. The command line prints them once and stores nothing."""
    return {"RINGBOOK_ENCRYPTION_KEYS": Fernet.generate_key().decode(),
            "RINGBOOK_HASH_KEY": secrets.token_hex(32),
            "RINGBOOK_SECRET": secrets.token_hex(32)}


ENCRYPTED_COLUMNS = {
    "calls": ["caller_enc", "transcript_enc", "classification_enc", "extraction_enc", "summary_enc"],
    "twilio_pending": ["caller_enc"],
    "jb_customers": ["name", "phone", "address"],
    "jb_bookings": ["details"],
    "jb_notes": ["body"],
}


def rotate_all(conn, vault, audio_dir: Path):
    """Re-encrypt every stored value and audio file with the primary key."""
    count = 0
    for table, columns in ENCRYPTED_COLUMNS.items():
        for column in columns:
            rows = conn.execute(f"SELECT rowid, {column} FROM {table} WHERE {column} IS NOT NULL").fetchall()
            for rowid, token in rows:
                fresh = vault.rotate(token.encode()).decode()
                conn.execute(f"UPDATE {table} SET {column}=? WHERE rowid=?", (fresh, rowid))
                count += 1
    for path in audio_dir.glob("*.enc"):
        path.write_bytes(vault.rotate(path.read_bytes()))
        count += 1
    return count


def main(argv=None):
    from .config import Settings
    from .destinations.builtin import encrypt_existing
    from .store import connect, migrate

    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["new-key"]:
        print(Fernet.generate_key().decode())
        return 0
    if argv[:1] == ["generate-keys"]:
        print("# Shown once and stored nowhere. Put them in the server's environment and in a password manager.")
        print("# Losing RINGBOOK_ENCRYPTION_KEYS makes every recording, transcript and backup unreadable.")
        for name, value in generate_keys().items():
            print(f"{name}={value}")
        return 0
    if argv[:1] != ["rotate"]:
        print("usage: python -m ringbook.crypto generate-keys | new-key | rotate", file=sys.stderr)
        return 2
    settings = Settings.from_env()
    vault = Vault(settings.encryption_keys)
    migrate(settings.db_path)
    encrypt_existing(settings.db_path, vault, settings.hash_key)
    with connect(settings.db_path) as conn:
        count = rotate_all(conn, vault, settings.audio_dir)
    print(f"Re-encrypted {count} values and files with the first key.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
