"""SQLite schema and connection helper."""
from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

STATES = ("received", "stored", "transcribed", "classified", "extracted", "checked",
          "booked", "needs_staff", "ignored", "failed")
FINAL_STATES = {"booked", "needs_staff", "ignored", "failed"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    profile_id TEXT NOT NULL,
    state TEXT NOT NULL,
    caller_enc TEXT,
    caller_hash TEXT,
    contact_hash TEXT,
    called_number TEXT,
    started_at TEXT NOT NULL,
    duration_seconds INTEGER NOT NULL,
    audio_file TEXT,
    audio_deleted_at TEXT,
    transcript_enc TEXT,
    transcript_deleted_at TEXT,
    classification_enc TEXT,
    extraction_enc TEXT,
    summary_enc TEXT,
    language TEXT,
    call_type TEXT,
    reasons TEXT NOT NULL DEFAULT '[]',
    check_notes TEXT NOT NULL DEFAULT '[]',
    customer_ref TEXT,
    booking_ref TEXT,
    note_added INTEGER NOT NULL DEFAULT 0,
    booked_by TEXT,
    resolution TEXT,
    resolved_by TEXT,
    resolved_at TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    lease_until REAL,
    meta TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (source, external_id),
    CHECK (state IN ('received','stored','transcribed','classified','extracted','checked',
                     'booked','needs_staff','ignored','failed'))
);
CREATE INDEX IF NOT EXISTS calls_caller ON calls(caller_hash);
CREATE INDEX IF NOT EXISTS calls_contact ON calls(contact_hash);
CREATE INDEX IF NOT EXISTS calls_state ON calls(state);

CREATE TABLE IF NOT EXISTS call_events (
    id INTEGER PRIMARY KEY,
    call_id TEXT NOT NULL REFERENCES calls(id) ON DELETE CASCADE,
    state TEXT NOT NULL,
    at TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'ringbook'
);
CREATE INDEX IF NOT EXISTS call_events_call ON call_events(call_id);

CREATE TABLE IF NOT EXISTS demo_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alerts (
    call_id TEXT PRIMARY KEY REFERENCES calls(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS deliveries (
    call_id TEXT NOT NULL REFERENCES calls(id) ON DELETE CASCADE,
    channel TEXT NOT NULL,
    status TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    attempted_at TEXT NOT NULL,
    PRIMARY KEY (call_id, channel)
);

CREATE TABLE IF NOT EXISTS twilio_pending (
    call_sid TEXT PRIMARY KEY,
    caller_enc TEXT,
    called_number TEXT,
    started_at TEXT NOT NULL,
    record INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    consent TEXT,
    outcome TEXT,
    urgent INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS upload_signatures (
    signature TEXT PRIMARY KEY,
    seen_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('staff', 'admin')),
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    session_version INTEGER NOT NULL DEFAULT 1,
    disabled INTEGER NOT NULL DEFAULT 0,
    language TEXT NOT NULL DEFAULT 'en'
);

CREATE TABLE IF NOT EXISTS login_failures (
    username TEXT PRIMARY KEY,
    failures INTEGER NOT NULL,
    locked_until REAL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    call_id TEXT,
    detail TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS audit_call ON audit(call_id);

CREATE TABLE IF NOT EXISTS jb_customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT,
    phone_hash TEXT,
    address TEXT,
    marker TEXT UNIQUE,
    created_at TEXT NOT NULL,
    encrypted INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS jb_bookings (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES jb_customers(id),
    marker TEXT UNIQUE NOT NULL,
    starts_at TEXT NOT NULL,
    ends_at TEXT,
    details TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked',
    created_at TEXT NOT NULL,
    encrypted INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS jb_notes (
    id INTEGER PRIMARY KEY,
    booking_id INTEGER NOT NULL REFERENCES jb_bookings(id) ON DELETE CASCADE,
    key TEXT UNIQUE NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    encrypted INTEGER NOT NULL DEFAULT 0
);
"""

# Columns added after the first release: (table, column, definition). Older databases get them in migrate().
ADDED_COLUMNS = [
    ("jb_customers", "phone_hash", "TEXT"),
    ("jb_customers", "encrypted", "INTEGER NOT NULL DEFAULT 0"),
    ("jb_bookings", "encrypted", "INTEGER NOT NULL DEFAULT 0"),
    ("jb_notes", "encrypted", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "session_version", "INTEGER NOT NULL DEFAULT 1"),
    ("users", "disabled", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "language", "TEXT NOT NULL DEFAULT 'en'"),
    ("calls", "language", "TEXT"),
    ("twilio_pending", "consent", "TEXT"),
    ("twilio_pending", "outcome", "TEXT"),
    ("twilio_pending", "urgent", "INTEGER NOT NULL DEFAULT 0"),
]


def now_iso():
    return datetime.now(UTC).isoformat(timespec="seconds")


@contextmanager
def connect(path: Path, *, write=False):
    """One connection per unit of work. The block runs in a transaction that commits on success."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
        conn.execute("PRAGMA secure_delete=ON")  # deleted personal data is overwritten, not just unlinked
        with conn:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn


def migrate(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA secure_delete=ON")
        conn.executescript(SCHEMA)
        for table, column, definition in ADDED_COLUMNS:
            if column not in {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS jb_customers_phone_hash ON jb_customers(phone_hash)")
        conn.commit()
