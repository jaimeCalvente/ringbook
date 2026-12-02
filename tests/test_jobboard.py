import sqlite3
from datetime import UTC, datetime, timedelta

from conftest import count, login, run_fixture
from cryptography.fernet import Fernet

from ringbook.crypto import Vault, rotate_all
from ringbook.destinations.builtin import encrypt_existing
from ringbook.privacy import number_hash
from ringbook.retention import purge
from ringbook.services import build_services
from ringbook.store import connect, migrate

BERLIN = "berlin-01-complete-booking"


def raw_bytes(services):
    """Everything on disk for the database: main file and write-ahead log."""
    blob = b""
    for suffix in ("", "-wal"):
        path = services.db.with_name(services.db.name + suffix)
        if path.exists():
            blob += path.read_bytes()
    return blob


def test_job_board_personal_data_is_not_readable_in_the_database_file(services, fixtures):
    call = run_fixture(services, fixtures[BERLIN])
    assert call.state == "booked"
    blob = raw_bytes(services)
    for plain in (b"Katrin Hoffmann", b"4915199990311", b"pumpt das Wasser", b"callout_fee"):
        assert plain not in blob
    with connect(services.db) as conn:
        customer = conn.execute("SELECT * FROM jb_customers").fetchone()
    assert customer["encrypted"] == 1
    assert customer["phone_hash"] == number_hash(services.settings.hash_key, "+4915199990311")


def test_the_job_board_still_finds_customers_by_number_and_by_name(services, fixtures):
    run_fixture(services, fixtures[BERLIN])
    assert services.destination.find_customer("+4915199990311", None)["name"] == "Katrin Hoffmann"
    assert services.destination.find_customer(None, "katrin hoffmann")["phone"] == "+4915199990311"
    assert services.destination.find_customer("+4900000000", None) is None


def test_the_bookings_api_returns_clear_text_to_signed_in_staff(client_for, fixtures):
    client = client_for()
    login(client)
    services = client.app.state.workspace.active
    run_fixture(services, fixtures[BERLIN])
    booking = client.get("/api/bookings").json()["bookings"][0]
    assert booking["customer_name"] == "Katrin Hoffmann" and booking["customer_phone"] == "+4915199990311"
    assert booking["details"]["fault"] == "pumpt das Wasser nicht mehr ab"
    assert booking["notes"] and "calls/" in booking["notes"][0]["body"]
    assert "encrypted" not in booking and "customer_encrypted" not in booking


OLD_JOB_BOARD = """
CREATE TABLE jb_customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT UNIQUE, address TEXT,
    marker TEXT UNIQUE, created_at TEXT NOT NULL);
CREATE TABLE jb_bookings (id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES jb_customers(id),
    marker TEXT UNIQUE NOT NULL, starts_at TEXT NOT NULL, ends_at TEXT, details TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked', created_at TEXT NOT NULL);
CREATE TABLE jb_notes (id INTEGER PRIMARY KEY,
    booking_id INTEGER NOT NULL REFERENCES jb_bookings(id) ON DELETE CASCADE,
    key TEXT UNIQUE NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL);
"""


def test_a_database_with_plaintext_job_board_rows_is_migrated_on_start(services_for, tmp_path):
    db = tmp_path / "ringbook.db"
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(OLD_JOB_BOARD)
        conn.execute("INSERT INTO jb_customers VALUES (1, 'Greta Lindqvist', '+4915112345678', 'Rosenweg 7',"
                     " 'c1', '2026-01-01')")
        conn.execute("INSERT INTO jb_bookings VALUES (1, 1, 'call-1', '2026-01-05T09:00:00+01:00', NULL,"
                     " '{\"fault\": \"Geschirrspueler laeuft aus\"}', 'booked', '2026-01-01')")
        conn.execute("INSERT INTO jb_notes VALUES (1, 1, 'k1', 'Rueckruf Frau Lindqvist', '2026-01-01')")
    assert b"Greta Lindqvist" in db.read_bytes() + (tmp_path / "ringbook.db-wal").read_bytes()

    services = services_for()
    blob = raw_bytes(services)
    for plain in (b"Greta Lindqvist", b"+4915112345678", b"Rosenweg", b"Geschirrspueler", b"Rueckruf"):
        assert plain not in blob
    customer = services.destination.find_customer("+4915112345678", None)
    assert (customer["name"], customer["address"]) == ("Greta Lindqvist", "Rosenweg 7")
    assert services.destination.find_booking("call-1")["details"] == {"fault": "Geschirrspueler laeuft aus"}
    with connect(services.db) as conn:
        body = conn.execute("SELECT body FROM jb_notes").fetchone()["body"]
    assert services.vault.decrypt_text(body) == "Rueckruf Frau Lindqvist"
    assert encrypt_existing(services.db, services.vault, services.settings.hash_key) == 0  # idempotent
    build_services(services.settings)  # a second start changes nothing and does not fail


def test_connections_overwrite_deleted_content(services):
    with connect(services.db) as conn:
        assert conn.execute("PRAGMA secure_delete").fetchone()[0] == 1


def test_key_rotation_covers_the_job_board(services, fixtures):
    run_fixture(services, fixtures[BERLIN])
    new = Fernet.generate_key().decode()
    with connect(services.db, write=True) as conn:
        vault = Vault([new, services.settings.encryption_keys[0]])
        assert rotate_all(conn, vault, services.settings.audio_dir) > 0
    with connect(services.db) as conn:
        row = conn.execute("SELECT name FROM jb_customers").fetchone()
    assert Vault([new]).decrypt_text(row["name"]) == "Katrin Hoffmann"


def test_job_board_rows_older_than_jobboard_days_are_purged(services, fixtures):
    call = run_fixture(services, fixtures[BERLIN])
    assert call.state == "booked"
    limit = services.profile.retention.jobboard_days
    with connect(services.db) as conn:
        starts = datetime.fromisoformat(conn.execute("SELECT starts_at FROM jb_bookings").fetchone()["starts_at"])
    assert purge(services, now=starts + timedelta(days=limit - 1))["jobboard"] == 0
    assert count(services, "jb_bookings") == 1 and count(services, "jb_customers") == 1
    counts = purge(services, now=datetime.now(UTC) + timedelta(days=limit + 1))
    assert counts["jobboard"] == 1
    assert count(services, "jb_bookings") == 0 and count(services, "jb_notes") == 0
    assert count(services, "jb_customers") == 0
    assert b"Katrin Hoffmann" not in raw_bytes(services)


def test_customers_without_bookings_follow_the_same_limit(services):
    services.destination.create_customer({"name": "Old Contact", "phone": "+441614960733"}, "setup:1")
    limit = services.profile.retention.jobboard_days
    assert purge(services, now=datetime.now(UTC) + timedelta(days=limit - 2))["jobboard"] == 0
    assert count(services, "jb_customers") == 1
    purge(services, now=datetime.now(UTC) + timedelta(days=limit + 2))
    assert count(services, "jb_customers") == 0


def test_migrate_adds_the_new_columns_to_an_old_schema(tmp_path):
    db = tmp_path / "old.db"
    with sqlite3.connect(db) as conn:
        conn.executescript(OLD_JOB_BOARD)
    migrate(db)
    migrate(db)
    with sqlite3.connect(db) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(jb_customers)")}
    assert {"phone_hash", "encrypted"} <= columns
