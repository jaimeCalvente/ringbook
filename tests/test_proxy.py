"""Running behind a TLS-terminating proxy: public URL, HSTS, secure cookies, login lockout."""
import time

import yaml
from conftest import PASSWORD, count, login, make_settings
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from ringbook.app import create_app
from ringbook.config import ROOT
from ringbook.services import build_services
from ringbook.store import connect
from ringbook.telephony.twilio import expected_signature
from ringbook.users import LOCKOUT_SECONDS, add_user

SID = "AC00000000000000000000000000000001"
TOKEN = "twilio-test-token"
PUBLIC = "https://calls.example.com"
VOICE = {"AccountSid": SID, "CallSid": "CA1", "From": "+4915199990311", "To": "+493099990100"}


def proxied_app(tmp_path, **overrides):
    settings = make_settings(tmp_path, public_url=PUBLIC, allowed_hosts=["calls.example.com"],
                             twilio_account_sid=SID, twilio_auth_token=TOKEN, **overrides)
    app = create_app(services=build_services(settings), start_worker=False)
    return app, settings


def test_twilio_signature_is_checked_against_the_public_url_behind_the_proxy(tmp_path):
    app, settings = proxied_app(tmp_path)
    # What uvicorn --proxy-headers does with the headers Caddy adds: the app itself is reached over plain http.
    client = TestClient(ProxyHeadersMiddleware(app, trusted_hosts="*"), base_url="http://calls.example.com")
    path = "/telephony/twilio/voice"
    headers = {"X-Forwarded-Proto": "https", "X-Forwarded-For": "203.0.113.9", "Host": "calls.example.com"}

    good = expected_signature(TOKEN, PUBLIC + path, VOICE)
    answer = client.post(path, data=VOICE, headers={**headers, "X-Twilio-Signature": good})
    assert answer.status_code == 200 and "<Response>" in answer.text

    internal = expected_signature(TOKEN, "http://calls.example.com" + path, VOICE)
    refused = client.post(path, data=VOICE, headers={**headers, "X-Twilio-Signature": internal})
    assert refused.status_code == 403
    assert count(build_services(settings), "twilio_pending") == 1


def test_responses_carry_hsts_and_cookies_are_secure_outside_demo_mode(tmp_path):
    app, settings = proxied_app(tmp_path)
    add_user(settings.db_path, "anke", "Anke Kühn", "admin", PASSWORD)
    client = TestClient(app, base_url=PUBLIC)
    response = client.get("/health")
    assert response.headers["Strict-Transport-Security"].startswith("max-age=31536000")
    signed_in = client.post("/api/login", json={"username": "anke", "password": PASSWORD})
    cookie = signed_in.headers["set-cookie"].lower()
    assert "secure" in cookie and "httponly" in cookie and "samesite=strict" in cookie


def test_demo_mode_over_plain_http_sets_no_hsts(client_for):
    client = client_for()
    assert "Strict-Transport-Security" not in client.get("/health").headers


def wrong(client, username="anke"):
    return client.post("/api/login", json={"username": username, "password": "not-the-password"})


def test_the_sixth_attempt_after_five_wrong_passwords_is_refused_even_with_the_right_one(client_for):
    client = client_for()
    for _ in range(5):
        assert wrong(client).status_code == 401
    locked = client.post("/api/login", json={"username": "anke", "password": PASSWORD})
    assert locked.status_code == 429
    assert int(locked.headers["Retry-After"]) > LOCKOUT_SECONDS - 5
    assert wrong(client).status_code == 429


def test_the_lockout_is_per_user_and_ends_after_fifteen_minutes(client_for):
    client = client_for()
    services = client.app.state.workspace.active
    for _ in range(5):
        wrong(client)
    login(client, "jonas")  # someone else is not affected
    client.headers.pop("X-CSRF-Token")
    with connect(services.db, write=True) as conn:
        conn.execute("UPDATE login_failures SET locked_until=? WHERE username='anke'", (time.time() - 1,))
    assert wrong(client).status_code == 401  # the count starts again
    login(client)  # and a right password works


def test_a_right_password_clears_earlier_failures(client_for):
    client = client_for()
    for _ in range(4):
        wrong(client)
    login(client)
    client.headers.pop("X-CSRF-Token")
    for _ in range(4):
        assert wrong(client).status_code == 401


def test_unknown_names_lock_out_the_same_way(client_for):
    client = client_for()
    for _ in range(5):
        assert wrong(client, "nobody").status_code == 401
    assert wrong(client, "nobody").status_code == 429


def test_deployment_files_trust_the_proxy_headers():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "--no-proxy-headers" not in dockerfile and "--proxy-headers" in dockerfile
    assert "FORWARDED_ALLOW_IPS" in dockerfile
    prod = yaml.safe_load((ROOT / "compose.prod.yml").read_text(encoding="utf-8"))
    assert prod["services"]["ringbook"]["environment"]["FORWARDED_ALLOW_IPS"]
    assert set(prod["services"]["caddy"]["ports"]) == {"80:80", "443:443"}
    caddyfile = (ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8")
    assert "reverse_proxy ringbook:8160" in caddyfile and "{$RINGBOOK_DOMAIN}" in caddyfile
