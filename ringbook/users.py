"""Staff accounts. Roles: staff (inbox, calls, bookings) and admin (also settings and privacy actions).

Manage accounts from the command line. Passwords are asked for and never echoed (or read from
RINGBOOK_NEW_PASSWORD for scripts):
    uv run python -m ringbook.users add anke "Anke Kühn" --role admin --language de
    uv run python -m ringbook.users set-language anke es
    uv run python -m ringbook.users list
    uv run python -m ringbook.users set-password anke
    uv run python -m ringbook.users disable jonas
    uv run python -m ringbook.users enable jonas
    uv run python -m ringbook.users delete jonas --yes

Every account has a session_version. Changing the password, disabling or changing the role of an account
raises it, and deleting removes the row, so the account's existing sessions stop working on the next request.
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

from .audit import audit
from .store import connect, migrate, now_iso

SCRYPT = {"n": 2**14, "r": 8, "p": 1}
MIN_PASSWORD_LENGTH = 10
LOCKOUT_FAILURES = 5
LOCKOUT_SECONDS = 15 * 60
DEMO_USERS = {
    "de": [("anke", "Anke Kühn", "admin"), ("jonas", "Jonas Brandt", "staff")],
    "es": [("lucia", "Lucía Ferrer", "admin"), ("pablo", "Pablo Navarro", "staff")],
    "en": [("sarah", "Sarah Whitlock", "admin"), ("daniel", "Daniel Okafor", "staff")],
}


class UserError(ValueError):
    pass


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


def check_password(password):
    if len(password) < MIN_PASSWORD_LENGTH:
        raise UserError(f"passwords need at least {MIN_PASSWORD_LENGTH} characters")


LANGUAGES = ("de", "en", "es")


def add_user(db, username, display_name, role, password, language=None):
    """Create an account, or replace an existing one's name, role and password (ending its sessions).
    language is the account's staff-desk and alert language; None keeps the current one (new accounts: English)."""
    if not re.fullmatch(r"[a-z][a-z0-9._-]{1,31}", username):
        raise UserError("usernames are 2-32 lower-case letters, digits, dots, dashes or underscores")
    if role not in {"staff", "admin"}:
        raise UserError("role must be staff or admin")
    if language not in {None, *LANGUAGES}:
        raise UserError(f"language must be one of {', '.join(LANGUAGES)}")
    check_password(password)
    with connect(db, write=True) as conn:
        conn.execute(
            "INSERT INTO users (username, display_name, role, password_hash, created_at, language)"
            " VALUES (?, ?, ?, ?, ?, COALESCE(?, 'en'))"
            " ON CONFLICT(username) DO UPDATE SET display_name=excluded.display_name, role=excluded.role,"
            " password_hash=excluded.password_hash, session_version=session_version + 1,"
            " language=COALESCE(?, language)",
            (username, display_name, role, hash_password(password), now_iso(), language, language),
        )


def seed_demo_users(db, languages, password):
    with connect(db) as conn:
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return
    for language in languages:
        for username, name, role in DEMO_USERS[language]:
            add_user(db, username, name, role, password, language)


def authenticate(db, username, password):
    with connect(db) as conn:
        row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if row is None:
        # Spend the same time as a real check so unknown names are not easier to spot.
        verify_password(hash_password("not-a-real-password"), password)
        return None
    if not verify_password(row["password_hash"], password) or row["disabled"]:
        return None
    return dict(row)


# Account management ---------------------------------------------------------------


def list_users(db):
    with connect(db) as conn:
        return [dict(row) for row in conn.execute(
            "SELECT username, display_name, role, disabled, language, created_at FROM users ORDER BY username")]


def existing(conn, username):
    row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if row is None:
        raise UserError(f"no account called {username}")
    return row


def last_active_admin(conn, row):
    """True when this account is the only enabled admin, so removing it would lock everyone out of settings."""
    if row["role"] != "admin" or row["disabled"]:
        return False
    return conn.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND disabled=0").fetchone()[0] == 1


def set_password(db, username, password, actor="cli"):
    check_password(password)
    with connect(db, write=True) as conn:
        existing(conn, username)
        conn.execute("UPDATE users SET password_hash=?, session_version=session_version + 1 WHERE username=?",
                     (hash_password(password), username))
        conn.execute("DELETE FROM login_failures WHERE username=?", (username,))
        audit(conn, actor, "user.password_changed", target=username)


def set_language(db, username, language, actor="cli"):
    """The language of the staff desk and of this person's alerts. Sessions stay valid."""
    if language not in LANGUAGES:
        raise UserError(f"language must be one of {', '.join(LANGUAGES)}")
    with connect(db, write=True) as conn:
        existing(conn, username)
        conn.execute("UPDATE users SET language=? WHERE username=?", (language, username))
        audit(conn, actor, "user.language_changed", target=username, language=language)


def set_disabled(db, username, disabled, actor="cli"):
    with connect(db, write=True) as conn:
        row = existing(conn, username)
        if disabled and last_active_admin(conn, row):
            raise UserError("that is the only active admin; add or enable another admin first")
        conn.execute("UPDATE users SET disabled=?, session_version=session_version + 1 WHERE username=?",
                     (int(disabled), username))
        audit(conn, actor, "user.disabled" if disabled else "user.enabled", target=username)


def delete_user(db, username, actor="cli"):
    with connect(db, write=True) as conn:
        row = existing(conn, username)
        if last_active_admin(conn, row):
            raise UserError("that is the only active admin; add or enable another admin first")
        conn.execute("DELETE FROM users WHERE username=?", (username,))
        audit(conn, actor, "user.deleted", target=username)


def read_password(confirm=True):
    password = os.getenv("RINGBOOK_NEW_PASSWORD")
    if password:
        return password
    password = getpass.getpass("Password: ")
    if confirm and getpass.getpass("Again: ") != password:
        raise UserError("the two passwords differ")
    return password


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


def default_language():
    """The business profile's main language (RINGBOOK_PROFILE), for accounts added without --language."""
    from .config import env
    from .profiles import load_profile

    try:
        return load_profile(env("PROFILE", "appliance-repair-berlin")).language
    except (OSError, ValueError):
        return "en"


def parser():
    top = argparse.ArgumentParser(prog="python -m ringbook.users")
    commands = top.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="create an account (use set-password to change an existing one)")
    add.add_argument("username")
    add.add_argument("display_name")
    add.add_argument("--role", choices=["staff", "admin"], default="staff")
    add.add_argument("--language", choices=LANGUAGES, default=None,
                     help="language of the staff desk and alerts (default: the business profile's language)")
    commands.add_parser("list", help="show all accounts")
    language = commands.add_parser("set-language", help="change an account's language")
    language.add_argument("username")
    language.add_argument("language", choices=LANGUAGES)
    for name, text in (("disable", "block sign-in and end the account's sessions"),
                       ("enable", "allow sign-in again (old sessions stay ended)"),
                       ("set-password", "set a new password and end the account's sessions"),
                       ("delete", "remove the account")):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("username")
        if name == "delete":
            sub.add_argument("--yes", action="store_true", help="confirm the deletion")
    return top


def main(argv=None):
    from .config import data_dir_from_env

    args = parser().parse_args(argv)
    db = data_dir_from_env() / "ringbook.db"
    migrate(db)
    try:
        match args.command:
            case "add":
                with connect(db) as conn:
                    if conn.execute("SELECT 1 FROM users WHERE username=?", (args.username,)).fetchone():
                        raise UserError(f"{args.username} already exists; use set-password to change the password")
                language = args.language or default_language()
                add_user(db, args.username, args.display_name, args.role, read_password(), language)
                print(f"Added {args.username} ({args.role}, {language}).")
            case "list":
                for user in list_users(db):
                    state = "disabled" if user["disabled"] else "active"
                    print(f"{user['username']:<20} {user['role']:<6} {state:<9} {user['language']}  {user['display_name']}")
            case "set-language":
                set_language(db, args.username, args.language)
                print(f"{args.username} now uses {args.language}.")
            case "set-password":
                set_password(db, args.username, read_password())
                print(f"Password changed for {args.username}; their sessions have ended.")
            case "disable":
                set_disabled(db, args.username, True)
                print(f"Disabled {args.username}; their sessions have ended.")
            case "enable":
                set_disabled(db, args.username, False)
                print(f"Enabled {args.username}.")
            case "delete":
                if not args.yes:
                    raise UserError("deleting cannot be undone; repeat the command with --yes")
                delete_user(db, args.username)
                print(f"Deleted {args.username}.")
    except UserError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
