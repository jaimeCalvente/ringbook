import importlib.util
import threading
from pathlib import Path

import pytest
from conftest import run_fixture

from ringbook.destinations import DestinationError
from ringbook.destinations.webhook import WebhookDestination
from ringbook.fixtures import call_kwargs
from ringbook.pipeline import Pipeline, ingest

RECEIVER = Path(__file__).resolve().parents[1] / "examples" / "webhook-receiver" / "receiver.py"
SECRET = "webhook-test-secret"


def load_receiver():
    spec = importlib.util.spec_from_file_location("receiver", RECEIVER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def receiver():
    server = load_receiver().make_server(SECRET)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def url(server):
    return f"http://127.0.0.1:{server.server_address[1]}/ringbook"


class DropsAfterCreate(WebhookDestination):
    """The receiver creates the booking, but the answer never arrives."""

    dropped = False

    def create_booking(self, customer_id, booking, key):
        super().create_booking(customer_id, booking, key)
        if not self.dropped:
            self.dropped = True
            raise DestinationError("webhook not reachable: ReadTimeout")
        return super().create_booking(customer_id, booking, key)


def test_a_booking_goes_through_the_signed_webhook_and_is_verified(services_for, fixtures, receiver):
    services = services_for(destination=WebhookDestination(url(receiver), SECRET))
    call = run_fixture(services, fixtures["berlin-01-complete-booking"])
    assert call.state == "booked"
    store = receiver.store
    assert len(store.customers) == 1 and len(store.bookings) == 1
    booking = next(iter(store.bookings.values()))
    assert booking["marker"] == call.id
    assert store.notes[0]["body"].endswith(f"/calls/{call.id}")


def test_a_lost_answer_after_create_does_not_duplicate_the_booking(services_for, fixtures, receiver):
    services = services_for(destination=DropsAfterCreate(url(receiver), SECRET))
    call_id, _ = ingest(services, **call_kwargs(fixtures["berlin-01-complete-booking"]))
    pipeline = Pipeline(services)
    assert pipeline.run(call_id) == "checked"
    assert pipeline.load(call_id).last_error.startswith("webhook not reachable")
    assert pipeline.run(call_id) == "booked"
    assert len(receiver.store.bookings) == 1
    assert len(receiver.store.customers) == 1


def test_the_receiver_refuses_a_wrong_signature(receiver):
    destination = WebhookDestination(url(receiver), "not-the-secret")
    with pytest.raises(DestinationError, match="HTTP 401") as error:
        destination.find_booking("abc")
    assert error.value.retryable is False


def test_an_unreachable_webhook_is_retried_later(services_for, fixtures):
    services = services_for(destination=WebhookDestination("http://127.0.0.1:9/ringbook", SECRET, timeout=1))
    call_id, _ = ingest(services, **call_kwargs(fixtures["berlin-01-complete-booking"]))
    pipeline = Pipeline(services)
    assert pipeline.run(call_id) == "checked"
    assert pipeline.run(call_id) == "checked"
    assert pipeline.run(call_id) == "failed"
