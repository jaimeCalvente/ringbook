import json
from datetime import datetime

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from ringbook.app import create_app
from ringbook.config import ModelEndpoint, Settings
from ringbook.fixtures import call_kwargs, load_fixtures
from ringbook.pipeline import Pipeline, ingest
from ringbook.services import build_services
from ringbook.store import connect
from ringbook.users import add_user

PASSWORD = "correct-horse-battery"


def make_settings(tmp_path, **overrides):
    values = {
        "data_dir": tmp_path,
        "profile": "appliance-repair-berlin",
        "encryption_keys": [Fernet.generate_key().decode()],
        "secret_key": b"s" * 32,
        "hash_key": b"h" * 32,
        "public_url": "http://127.0.0.1",
        # Finds every address as heard; tests of the address check pass their own FakeGeocoder with addresses.
        "geocoder": ModelEndpoint("fake"),
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def services_for(tmp_path):
    def build(profile="appliance-repair-berlin", **kwargs):
        settings_overrides = kwargs.pop("settings", {})
        settings = make_settings(tmp_path, profile=profile, **settings_overrides)
        return build_services(settings, **kwargs)

    return build


@pytest.fixture
def services(services_for):
    return services_for()


@pytest.fixture
def fixtures():
    return load_fixtures()


def run_fixture(services, fixture, **changes):
    kwargs = {**call_kwargs(fixture), **changes}
    call_id, _ = ingest(services, **kwargs)
    pipeline = Pipeline(services)
    pipeline.run(call_id)
    return pipeline.load(call_id)


def add_customer(services, name, phone, address=None):
    services.destination.create_customer({"name": name, "phone": phone, "address": address},
                                         f"setup:{count(services, 'jb_customers')}")


def count(services, table, where="1=1", args=()):
    with connect(services.db) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", args).fetchone()[0]


def reasons(call):
    return json.loads(call.reasons)


def started(text):
    return datetime.fromisoformat(text)


@pytest.fixture
def client_for(services_for):
    def build(profile="appliance-repair-berlin", **kwargs):
        kwargs.setdefault("settings", {"demo": True})
        services = services_for(profile, **kwargs)
        add_user(services.db, "anke", "Anke Kühn", "admin", PASSWORD)
        add_user(services.db, "jonas", "Jonas Brandt", "staff", PASSWORD)
        app = create_app(services=services, start_worker=False)
        return TestClient(app, base_url=services.settings.public_url)

    return build


def login(client, username="anke"):
    response = client.post("/api/login", json={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return response.json()
