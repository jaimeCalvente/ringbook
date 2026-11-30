"""Encryption at rest for audio files and transcript text.

RINGBOOK_ENCRYPTION_KEYS holds one or more Fernet keys separated by commas. New data is
always encrypted with the first key; older keys are only used to read. To rotate, put a new
key first, keep the old one after it, run `python -m ringbook.crypto rotate`, then remove
the old key.
"""
from __future__ import annotations

import json
import os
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


def keys_from_env(data_dir: Path):
    """Read keys from the environment, or create a local key file for a first demo run."""
    configured = [k.strip() for k in os.getenv("RINGBOOK_ENCRYPTION_KEYS", "").split(",") if k.strip()]
    if configured:
        return configured, None
    path = data_dir / "encryption.key"
    if not path.exists():
        data_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(Fernet.generate_key().decode() + "\n", encoding="utf-8")
    return [path.read_text(encoding="utf-8").strip()], path


ENCRYPTED_COLUMNS = {
    "calls": ["caller_enc", "transcript_enc", "classification_enc", "extraction_enc", "summary_enc"],
    "twilio_pending": ["caller_enc"],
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
    from .store import connect

    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["new-key"]:
        print(Fernet.generate_key().decode())
        return 0
    if argv[:1] != ["rotate"]:
        print("usage: python -m ringbook.crypto new-key | rotate", file=sys.stderr)
        return 2
    settings = Settings.from_env()
    vault = Vault(settings.encryption_keys)
    with connect(settings.db_path) as conn:
        count = rotate_all(conn, vault, settings.audio_dir)
    print(f"Re-encrypted {count} values and files with the first key.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
