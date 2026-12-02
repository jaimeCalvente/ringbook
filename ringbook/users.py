"""Staff accounts. Roles: staff (inbox, calls, bookings) and admin (also settings and privacy actions).

Add an account from the command line; the password is asked for and never echoed:
    uv run python -m ringbook.users add anke "Anke Kühn" --role admin
"""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import hmac
import os
import re
import secrets
import sys
import time

from .store import connect, migrate, now_iso

SCRYPT = {"n": 2**14, "r": 8, "p": 1}
LOCKOUT_FAILURES = 5
LOCKOUT_SECONDS = 15 * 60
DEMO_USERS = {
    "de": [("anke", "Anke Kühn", "admin"), ("jonas", "Jonas Brandt", "staff")],
    "es": [("lucia", "Lucía Ferrer", "admin"), ("pablo", "Pablo Navarro", "staff")],
    "en": [("sarah", "Sarah Whitlock", "admin"), ("daniel", "Daniel Okafor", "staff")],
}


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(stored, password):
    try:
        _, salt, digest = stored.split("$")
        candidate = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), dklen=32, **SCRYPT)
    except ValueError:
        return False
    return hmac.compare_digest(candidate, base64.b64decode(digest))


def add_user(db, username, display_name, role, password):
    if not re.fullmatch(r"[a-z][a-z0-9._-]{1,31}", username):
        raise ValueError("usernames are 2-32 lower-case letters, digits, dots, dashes or underscores")
    if role not in {"staff", "admin"}:
        raise ValueError("role must be staff or admin")
    if len(password) < 10:
        raise ValueError("passwords need at least 10 characters")
    with connect(db, write=True) as conn:
        conn.execute(
            "INSERT INTO users (username, display_name, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(username) DO UPDATE SET display_name=excluded.display_name, role=excluded.role,"
            " password_hash=excluded.password_hash",
            (username, display_name, role, hash_password(password), now_iso()),
        )


def seed_demo_users(db, languages, password):
    with connect(db) as conn:
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return
    for language in languages:
        for username, name, role in DEMO_USERS[language]:
            add_user(db, username, name, role, password)


def authenticate(db, username, password):
    with connect(db) as conn:
        row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if row is None:
        # Spend the same time as a real check so unknown names are not easier to spot.
        verify_password(hash_password("not-a-real-password"), password)
        return None
    return dict(row) if verify_password(row["password_hash"], password) else None


def lockout_remaining(db, username, now=None):
    """Seconds until the user may try again, 0 when not locked. Unknown names are tracked the same way."""
    now = time.time() if now is None else now
    with connect(db) as conn:
        row = conn.execute("SELECT locked_until FROM login_failures WHERE username=?", (username,)).fetchone()
    return max(0, int(row["locked_until"] - now) + 1) if row and row["locked_until"] and row["locked_until"] > now else 0


def record_failure(db, username, now=None):
    """Count a wrong password. The fifth in a row locks the name for 15 minutes. Returns True if now locked."""
    now = time.time() if now is None else now
    with connect(db, write=True) as conn:
        row = conn.execute("SELECT failures, locked_until FROM login_failures WHERE username=?",
                           (username,)).fetchone()
        failures = (row["failures"] if row and not (row["locked_until"] and row["locked_until"] <= now) else 0) + 1
        locked_until = now + LOCKOUT_SECONDS if failures >= LOCKOUT_FAILURES else None
        conn.execute(
            "INSERT INTO login_failures (username, failures, locked_until, updated_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(username) DO UPDATE SET failures=excluded.failures, locked_until=excluded.locked_until,"
            " updated_at=excluded.updated_at", (username, failures, locked_until, now))
    return locked_until is not None


def clear_failures(db, username):
    with connect(db, write=True) as conn:
        conn.execute("DELETE FROM login_failures WHERE username=?", (username,))


def main(argv=None):
    from .config import Settings

    parser = argparse.ArgumentParser(prog="python -m ringbook.users")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="add or update a staff account")
    add.add_argument("username")
    add.add_argument("display_name")
    add.add_argument("--role", choices=["staff", "admin"], default="staff")
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    migrate(settings.db_path)
    password = os.getenv("RINGBOOK_NEW_PASSWORD") or getpass.getpass("Password: ")
    try:
        add_user(settings.db_path, args.username, args.display_name, args.role, password)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Saved {args.username} ({args.role}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
