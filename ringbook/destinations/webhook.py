"""A signed JSON webhook for n8n, Make or any system that can answer an HTTP request.

Each method is one POST with {"action": ..., ...}. The receiver answers with JSON. Writes
carry an Idempotency-Key header, and the receiver must return the earlier result when it
sees a key again. examples/webhook-receiver/receiver.py is a complete receiver, and
examples/n8n/ has the same protocol as an n8n workflow.
"""
from __future__ import annotations

import json

import httpx

from ..signing import signed_headers
from . import CustomerConflict, DestinationError


class WebhookDestination:
    label = "signed webhook"

    def __init__(self, url, secret, *, timeout=20, transport=None):
        self.url = url
        self.secret = secret
        self.client = httpx.Client(timeout=timeout, transport=transport, follow_redirects=False)

    def _post(self, action, payload, key=None):
        body = json.dumps({"action": action, **payload}, ensure_ascii=False, sort_keys=True).encode()
        headers = {"Content-Type": "application/json", **signed_headers(self.secret, body)}
        if key:
            headers["Idempotency-Key"] = key
        try:
            response = self.client.post(self.url, content=body, headers=headers)
        except httpx.HTTPError as error:
            raise DestinationError(f"webhook not reachable: {type(error).__name__}") from None
        if response.status_code == 409:
            raise CustomerConflict("the destination reported a customer with the same name and another number")
        if response.status_code >= 400:
            raise DestinationError(f"webhook answered HTTP {response.status_code}",
                                   retryable=response.status_code >= 500 or response.status_code == 429)
        try:
            answer = response.json()
        except ValueError:
            raise DestinationError("webhook answer was not JSON") from None
        if not isinstance(answer, dict):
            raise DestinationError("webhook answer was not a JSON object")
        return answer

    def _created(self, answer, name):
        if not isinstance(answer.get(name), dict) or "id" not in answer[name]:
            raise DestinationError(f"webhook answer has no {name} id")
        return answer[name]

    def find_customer(self, phone, name):
        return self._post("customer.find", {"phone": phone, "name": name}).get("customer")

    def create_customer(self, customer, key):
        answer = self._post("customer.create", {"customer": customer, "marker": key}, key)
        return self._created(answer, "customer")

    def find_booking(self, marker):
        return self._post("booking.find", {"marker": marker}).get("booking")

    def create_booking(self, customer_id, booking, key):
        answer = self._post("booking.create", {"customer_id": customer_id, "booking": booking}, key)
        return self._created(answer, "booking")

    def add_private_note(self, booking_id, body, key):
        self._post("booking.note", {"booking_id": booking_id, "body": body}, key)

    def get_booking(self, booking_id):
        return self._post("booking.get", {"booking_id": booking_id}).get("booking")
