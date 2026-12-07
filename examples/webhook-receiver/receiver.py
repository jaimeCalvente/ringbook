"""A small receiver for Ringbook's signed webhook destination, using only the standard library.

It keeps customers and bookings in memory, which is enough to try the protocol and is what the
tests run against. A real receiver does the same against its own database or business system.

    RINGBOOK_WEBHOOK_SECRET=change-me python examples/webhook-receiver/receiver.py 8170

Protocol: every request is a POST with a JSON body {"action": ..., ...} and these headers:
    X-Ringbook-Timestamp   Unix time in seconds
    X-Ringbook-Signature   v1=hex(HMAC-SHA256(secret, timestamp + "." + body))
    Idempotency-Key         on writes; a repeated key must return the first answer

The same receiver also takes a service line's tickets (action "ticket.upsert", sent to
RINGBOOK_TICKET_WEBHOOK_URL and signed with RINGBOOK_TICKET_WEBHOOK_SECRET).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock


class Store:
    def __init__(self):
        self.customers = {}
        self.bookings = {}
        self.notes = []
        self.tickets = {}
        self.answers = {}
        self.lock = Lock()

    def handle(self, request, key):
        action = request.get("action")
        with self.lock:
            if key and key in self.answers:
                return self.answers[key]
            answer = self.dispatch(action, request)
            if key:
                self.answers[key] = answer
            return answer

    def dispatch(self, action, request):
        if action == "customer.find":
            phone, name = request.get("phone"), (request.get("name") or "").strip().lower()
            for customer in self.customers.values():
                if phone and customer["phone"] == phone:
                    return {"customer": customer}
            for customer in self.customers.values():
                if name and customer["name"].strip().lower() == name:
                    if phone:
                        return 409, {"detail": "same name, different phone number"}
                    return {"customer": customer}
            return {"customer": None}
        if action == "customer.create":
            customer = {"id": f"c{len(self.customers) + 1}", **request["customer"], "marker": request["marker"]}
            self.customers[customer["id"]] = customer
            return {"customer": customer}
        if action == "booking.find":
            found = next((b for b in self.bookings.values() if b["marker"] == request["marker"]), None)
            return {"booking": found}
        if action == "booking.create":
            booking = {"id": f"b{len(self.bookings) + 1}", "customer_id": request["customer_id"], **request["booking"]}
            self.bookings[booking["id"]] = booking
            return {"booking": booking}
        if action == "booking.note":
            self.notes.append({"booking_id": request["booking_id"], "body": request["body"]})
            return {"ok": True}
        if action == "booking.get":
            return {"booking": self.bookings.get(request["booking_id"])}
        if action == "ticket.upsert":
            # A service line's ticket: one per call, a new revision at each outcome. Keep the latest; a revision
            # that arrives late (after a newer one) is acknowledged and ignored.
            ticket = request["ticket"]
            current = self.tickets.get(ticket["id"])
            if current is None or ticket["revision"] > current["revision"]:
                self.tickets[ticket["id"]] = ticket
            return {"ok": True, "revision": self.tickets[ticket["id"]]["revision"]}
        return 400, {"detail": f"unknown action {action!r}"}


def make_server(secret, port=0, store=None):
    store = store or Store()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            timestamp = self.headers.get("X-Ringbook-Timestamp", "")
            supplied = self.headers.get("X-Ringbook-Signature", "").removeprefix("v1=")
            expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
            if not timestamp.isdigit() or abs(time.time() - int(timestamp)) > 300 \
                    or not hmac.compare_digest(supplied, expected):
                return self.reply(401, {"detail": "bad signature"})
            answer = store.handle(json.loads(body), self.headers.get("Idempotency-Key"))
            status, answer = answer if isinstance(answer, tuple) else (200, answer)
            self.reply(status, answer)

        def reply(self, status, payload):
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.store = store
    return server


if __name__ == "__main__":
    secret = os.environ.get("RINGBOOK_WEBHOOK_SECRET", "")
    if not secret:
        sys.exit("Set RINGBOOK_WEBHOOK_SECRET first.")
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8170
    print(f"Listening on http://127.0.0.1:{port}")
    make_server(secret, port).serve_forever()
