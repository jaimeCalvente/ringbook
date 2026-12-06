"""Where bookings go.

A destination implements these methods. Every write takes an idempotency key derived from
the call id, and every customer and booking carries a marker with the call id, so a retry
after a crash can find what was already created instead of creating it again.

    find_customer(phone, name) -> {"id", "name", "phone", ...} | None, or raises CustomerConflict
    create_customer(customer, key) -> {"id", ...}
    find_booking(marker) -> booking | None
    create_booking(customer_id, booking, key) -> booking
    add_private_note(booking_id, body, key) -> None
    get_booking(booking_id) -> booking | None

A booking is {"id", "customer_id", "marker", "starts_at", "ends_at", "details"} where
details holds the checked field values.

To connect a CRM or field-service system (HubSpot, Pipedrive, Jobber, Housecall Pro), add a
module here with the same methods and map them onto that system's API: search contacts by
phone, create the contact, search jobs by a custom field holding the marker, create the job,
add a private note, read the job back. Systems without an API can be driven by browser
automation, but only with the client's written permission and the system's terms in mind.
"""
from __future__ import annotations


class DestinationError(Exception):
    """A write failed. retryable is False when trying again cannot help."""

    def __init__(self, message, *, retryable=True):
        super().__init__(message)
        self.retryable = retryable


class CustomerConflict(Exception):
    """A customer with the same name but a different number exists. Staff decide."""


def make_destination(profile, settings, store_path, vault, transport=None):
    from .builtin import JobBoard
    from .webhook import WebhookDestination

    if profile.destination.type == "webhook":
        if not settings.webhook_secret:
            raise RuntimeError("RINGBOOK_WEBHOOK_SECRET is required for the webhook destination")
        return WebhookDestination(profile.destination.webhook_url, settings.webhook_secret, transport=transport)
    return JobBoard(store_path, vault, settings.hash_key)
