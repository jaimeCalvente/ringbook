"""python -m ringbook.check: what an operator must see before restarting the service."""
import dataclasses
from datetime import date

import pytest
from conftest import PASSWORD, make_settings
from cryptography.fernet import Fernet

from ringbook import check
from ringbook.config import ModelEndpoint
from ringbook.profiles import Closure, PublicHolidays, load_profile
from ringbook.store import migrate
from ringbook.users import add_user

TODAY = date(2026, 12, 2)


def levels(results):
    return {name: level for level, name, _ in results}


def detail(results, name):
    return next(d for _, n, d in results if n == name)


def good_settings(tmp_path, **changes):
    values = {"public_url": "https://calls.example.com", "twilio_account_sid": "AC1", "twilio_auth_token": "token",
              "smtp_host": "mail.example.com", "twilio_sms_from": "+4930999900", **changes}
    return make_settings(tmp_path, **values)


def add_admin(settings, role="admin"):
    migrate(settings.db_path)
    add_user(settings.db_path, "anke", "Anke Kühn", role, PASSWORD, "de")


def berlin(**changes):
    return load_profile("appliance-repair-berlin").model_copy(update=changes)


def test_a_complete_setup_has_no_failure_and_shows_what_to_check_and_what_to_enter_in_twilio(tmp_path):
    settings = good_settings(tmp_path)
    add_admin(settings)
    results = check.run_checks(settings, berlin(), TODAY)
    assert "FAIL" not in levels(results).values()
    assert "Erster Weihnachtstag" in detail(results, "public holidays") and "2026-12-25" in detail(results, "public holidays")
    assert "Heiligabend" in detail(results, "closures")
    assert detail(results, "twilio voice URL").startswith("POST https://calls.example.com/telephony/twilio/voice")
    assert levels(results)["users"] == "OK" and "de" in detail(results, "users")


def test_missing_staff_numbers_demo_mode_and_a_missing_admin_fail(tmp_path):
    settings = dataclasses.replace(good_settings(tmp_path), demo=True)
    profile = berlin(telephony=load_profile("appliance-repair-berlin").telephony.model_copy(update={"staff_numbers": []}))
    results = check.run_checks(settings, profile, TODAY)
    found = levels(results)
    assert found["staff numbers"] == "FAIL" and found["demo mode"] == "FAIL" and found["users"] == "FAIL"
    migrate(settings.db_path)
    add_user(settings.db_path, "jonas", "Jonas", "staff", PASSWORD, "de")
    assert levels(check.check_state(settings, TODAY))["users"] == "FAIL"  # staff only: nobody can open Settings


def test_holidays_and_closures_that_need_attention_are_warned_about():
    base = load_profile("appliance-repair-berlin")
    results = check.check_profile(base.model_copy(update={"public_holidays": None}), TODAY)
    assert levels(results)["public holidays"] == "WARN"
    old = base.model_copy(update={"closures": [Closure(date="2025-12-24", reason="Heiligabend")]})
    assert levels(check.check_profile(old, TODAY))["closures"] == "WARN"
    assert levels(check.check_profile(base.model_copy(update={"closures": []}), TODAY))["closures"] == "INFO"
    other = base.model_copy(update={"public_holidays": PublicHolidays(country="ES", subdiv="VC")})
    assert "Año Nuevo" in detail(check.check_profile(other, date(2026, 12, 30)), "public holidays")


def test_alert_recipients_need_a_mail_server_and_a_sms_sender(tmp_path):
    notifications = berlin().notifications.model_copy(update={"email_to": ["a@x.test"], "sms_to": ["+49 151 9999 0102"]})
    profile = berlin(notifications=notifications)
    bare = dataclasses.replace(good_settings(tmp_path), smtp_host="", twilio_sms_from="")
    found = levels(check.check_settings(bare, profile))
    assert found["email alerts"] == "FAIL" and found["sms alerts"] == "FAIL"
    found = levels(check.check_settings(good_settings(tmp_path), profile))
    assert found["email alerts"] == "OK" and found["sms alerts"] == "OK"
    silent = berlin(notifications=notifications.model_copy(update={"email_to": [], "sms_to": []}))
    assert levels(check.check_settings(good_settings(tmp_path), silent))["alerts"] == "WARN"


def test_a_model_host_the_privacy_mode_refuses_fails(tmp_path):
    settings = good_settings(tmp_path, llm=ModelEndpoint("openai_compatible", base_url="https://api.openai.com/v1",
                                                         model="gpt"))
    results = check.check_settings(settings, berlin())
    assert levels(results)["language model"] == "FAIL" and "privacy mode" in detail(results, "language model")
    local = good_settings(tmp_path, llm=ModelEndpoint("ollama", base_url="http://localhost:11434/v1", model="q"))
    assert levels(check.check_settings(local, berlin()))["language model"] == "OK"
    assert levels(check.check_settings(good_settings(tmp_path), berlin()))["providers"] == "WARN"  # still the fakes


def test_no_twilio_credentials_is_a_warning_and_no_database_a_failure(tmp_path):
    settings = good_settings(tmp_path, twilio_account_sid="", twilio_auth_token="")
    assert levels(check.check_settings(settings, berlin()))["twilio"] == "WARN"
    state = check.check_state(good_settings(tmp_path / "nothing-here"), TODAY)
    assert levels(state)["users"] == "FAIL" and levels(state)["backup"] == "WARN"


def test_the_command_exits_with_the_failures_and_prints_every_line(tmp_path, monkeypatch, capsys):
    for name in ("ENCRYPTION_KEYS", "HASH_KEY", "SECRET", "DEMO", "SEED", "PUBLIC_URL"):
        monkeypatch.delenv(f"RINGBOOK_{name}", raising=False)
    monkeypatch.setenv("RINGBOOK_DATA_DIR", str(tmp_path))
    assert check.main(["appliance-repair-berlin"]) == 1  # no keys: refuses like the service would
    out = capsys.readouterr().out
    assert "FAIL  settings: RINGBOOK_ENCRYPTION_KEYS is not set" in out and "OK    profile" in out

    monkeypatch.setenv("RINGBOOK_ENCRYPTION_KEYS", Fernet.generate_key().decode())
    monkeypatch.setenv("RINGBOOK_HASH_KEY", "h" * 40)
    monkeypatch.setenv("RINGBOOK_SECRET", "s" * 40)
    monkeypatch.setenv("RINGBOOK_PUBLIC_URL", "https://calls.example.com")
    code = check.main(["appliance-repair-berlin"])
    out = capsys.readouterr().out
    assert code == 1 and "FAIL  users" in out  # nothing created yet: no database
    assert "WARN  twilio" in out and "failed," in out.splitlines()[-1]
    assert check.main(["--strict", "nonexistent-profile"]) == 1
    assert "FAIL  profile" in capsys.readouterr().out


@pytest.mark.parametrize("profile", ["appliance-repair-berlin", "dental-clinic-valencia", "hair-salon-manchester",
                                     "law-firm-hamburg"])
def test_every_shipped_profile_passes_the_profile_checks(profile):
    results = check.check_profile(load_profile(profile), TODAY)
    assert "FAIL" not in levels(results).values(), results
