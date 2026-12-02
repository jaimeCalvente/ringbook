"""The built-in job board: customers, bookings and notes in Ringbook's own database.

Names, phone numbers, addresses, booking details and notes are encrypted like the rest of the
personal data. The phone number is also stored as a keyed hash so a customer can be found
by number without decrypting every row.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing

from ..evidence import normalise
from ..privacy import number_hash
from ..store import connect, now_iso
from . import CustomerConflict, DestinationError


class JobBoard:
    label = "built-in job board"

    def __init__(self, path, vault, hash_key):
        self.path = path
        self.vault = vault
        self.hash_key = hash_key

    # Customers -----------------------------------------------------------------

    def find_customer(self, phone, name):
        with connect(self.path) as conn:
            if phone:
                row = conn.execute("SELECT * FROM jb_customers WHERE phone_hash=?",
                                   (number_hash(self.hash_key, phone),)).fetchone()
                if row:
                    return self._customer(row)
            if name:
                wanted = normalise(name)
                for row in conn.execute("SELECT * FROM jb_customers"):
                    customer = self._customer(row)
                    if normalise(customer["name"]) == wanted:
                        if phone:
                            raise CustomerConflict("a customer with this name has a different phone number")
                        return customer
        return None

    def create_customer(self, customer, key):
        phone = customer.get("phone")
        digest = number_hash(self.hash_key, phone) if phone else None
        with connect(self.path, write=True) as conn:
            existing = conn.execute(
                "SELECT * FROM jb_customers WHERE marker=? OR (phone_hash IS NOT NULL AND phone_hash=?)",
                (key, digest)).fetchone()
            if existing:
                return self._customer(existing)
            cursor = conn.execute(
                "INSERT INTO jb_customers (name, phone, phone_hash, address, marker, created_at, encrypted)"
                " VALUES (?, ?, ?, ?, ?, ?, 1)",
                (self.vault.encrypt_text(customer["name"]), self.vault.encrypt_text(phone), digest,
                 self.vault.encrypt_text(customer.get("address")), key, now_iso()),
            )
            return self._customer(conn.execute("SELECT * FROM jb_customers WHERE id=?", (cursor.lastrowid,)).fetchone())

    # Bookings ------------------------------------------------------------------

    def find_booking(self, marker):
        with connect(self.path) as conn:
            row = conn.execute("SELECT * FROM jb_bookings WHERE marker=?", (marker,)).fetchone()
        return self._booking(row)

    def create_booking(self, customer_id, booking, key):
        with connect(self.path, write=True) as conn:
            existing = conn.execute("SELECT * FROM jb_bookings WHERE marker=?", (booking["marker"],)).fetchone()
            if existing:
                return self._booking(existing)
            try:
                cursor = conn.execute(
                    "INSERT INTO jb_bookings (customer_id, marker, starts_at, ends_at, details, created_at, encrypted)"
                    " VALUES (?, ?, ?, ?, ?, ?, 1)",
                    (customer_id, booking["marker"], booking["starts_at"], booking["ends_at"],
                     self.vault.encrypt_json(booking["details"]), now_iso()),
                )
            except sqlite3.IntegrityError as error:
                raise DestinationError(f"job board refused the booking: {error}", retryable=False) from None
            row = conn.execute("SELECT * FROM jb_bookings WHERE id=?", (cursor.lastrowid,)).fetchone()
        return self._booking(row)

    def add_private_note(self, booking_id, body, key):
        with connect(self.path, write=True) as conn:
            conn.execute("INSERT OR IGNORE INTO jb_notes (booking_id, key, body, created_at, encrypted)"
                         " VALUES (?, ?, ?, ?, 1)", (booking_id, key, self.vault.encrypt_text(body), now_iso()))

    def get_booking(self, booking_id):
        with connect(self.path) as conn:
            row = conn.execute("SELECT * FROM jb_bookings WHERE id=?", (booking_id,)).fetchone()
        return self._booking(row)

    # Reading -------------------------------------------------------------------

    def _customer(self, row):
        return reveal_customer(self.vault, row)

    def _booking(self, row):
        if row is None:
            return None
        booking = dict(row)
        booking["details"] = reveal_details(self.vault, row)
        return booking


def reveal_customer(vault, row):
    """The customer row with name, phone and address in clear text."""
    customer = dict(row)
    if row["encrypted"]:
        for column in ("name", "phone", "address"):
            customer[column] = vault.decrypt_text(row[column])
    return customer


def reveal_details(vault, row):
    return vault.decrypt_json(row["details"]) if row["encrypted"] else json.loads(row["details"])


def reveal_note(vault, row):
    return vault.decrypt_text(row["body"]) if row["encrypted"] else row["body"]


def encrypt_existing(path, vault, hash_key):
    """Encrypt job-board rows written before encryption existed. Safe to run on every start.

    Afterwards the database is vacuumed so the old plaintext does not stay behind in free pages
    or in the write-ahead log. Returns the number of rows changed.
    """
    changed = 0
    with connect(path, write=True) as conn:
        for row in conn.execute("SELECT * FROM jb_customers WHERE encrypted=0").fetchall():
            phone = row["phone"]
            conn.execute("UPDATE jb_customers SET name=?, phone=?, phone_hash=?, address=?, encrypted=1 WHERE id=?",
                         (vault.encrypt_text(row["name"]), vault.encrypt_text(phone),
                          number_hash(hash_key, phone) if phone else None, vault.encrypt_text(row["address"]),
                          row["id"]))
            changed += 1
        for row in conn.execute("SELECT id, details FROM jb_bookings WHERE encrypted=0").fetchall():
            conn.execute("UPDATE jb_bookings SET details=?, encrypted=1 WHERE id=?",
                         (vault.encrypt_json(json.loads(row["details"])), row["id"]))
            changed += 1
        for row in conn.execute("SELECT id, body FROM jb_notes WHERE encrypted=0").fetchall():
            conn.execute("UPDATE jb_notes SET body=?, encrypted=1 WHERE id=?",
                         (vault.encrypt_text(row["body"]), row["id"]))
            changed += 1
    if changed:
        scrub(path)
    return changed


def scrub(path):
    """Overwrite freed pages and empty the write-ahead log after plaintext was replaced."""
    with closing(sqlite3.connect(path, isolation_level=None, timeout=10)) as conn:
        conn.execute("PRAGMA secure_delete=ON")
        conn.execute("VACUUM")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
