"""The built-in job board: customers, bookings and notes in Ringbook's own database."""
from __future__ import annotations

import json
import sqlite3

from ..evidence import normalise
from ..store import connect, now_iso
from . import CustomerConflict, DestinationError


class JobBoard:
    label = "built-in job board"

    def __init__(self, path):
        self.path = path

    def find_customer(self, phone, name):
        with connect(self.path) as conn:
            if phone:
                row = conn.execute("SELECT * FROM jb_customers WHERE phone=?", (phone,)).fetchone()
                if row:
                    return dict(row)
            if name:
                wanted = normalise(name)
                for row in conn.execute("SELECT * FROM jb_customers"):
                    if normalise(row["name"]) == wanted:
                        if phone:
                            raise CustomerConflict("a customer with this name has a different phone number")
                        return dict(row)
        return None

    def create_customer(self, customer, key):
        with connect(self.path, write=True) as conn:
            existing = conn.execute("SELECT * FROM jb_customers WHERE marker=? OR (phone IS NOT NULL AND phone=?)",
                                    (key, customer.get("phone"))).fetchone()
            if existing:
                return dict(existing)
            cursor = conn.execute(
                "INSERT INTO jb_customers (name, phone, address, marker, created_at) VALUES (?, ?, ?, ?, ?)",
                (customer["name"], customer.get("phone"), customer.get("address"), key, now_iso()),
            )
            return dict(conn.execute("SELECT * FROM jb_customers WHERE id=?", (cursor.lastrowid,)).fetchone())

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
                    "INSERT INTO jb_bookings (customer_id, marker, starts_at, ends_at, details, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (customer_id, booking["marker"], booking["starts_at"], booking["ends_at"],
                     json.dumps(booking["details"], ensure_ascii=False, sort_keys=True), now_iso()),
                )
            except sqlite3.IntegrityError as error:
                raise DestinationError(f"job board refused the booking: {error}", retryable=False) from None
            row = conn.execute("SELECT * FROM jb_bookings WHERE id=?", (cursor.lastrowid,)).fetchone()
        return self._booking(row)

    def add_private_note(self, booking_id, body, key):
        with connect(self.path, write=True) as conn:
            conn.execute("INSERT OR IGNORE INTO jb_notes (booking_id, key, body, created_at) VALUES (?, ?, ?, ?)",
                         (booking_id, key, body, now_iso()))

    def get_booking(self, booking_id):
        with connect(self.path) as conn:
            row = conn.execute("SELECT * FROM jb_bookings WHERE id=?", (booking_id,)).fetchone()
        return self._booking(row)

    @staticmethod
    def _booking(row):
        if row is None:
            return None
        booking = dict(row)
        booking["details"] = json.loads(booking["details"])
        return booking
