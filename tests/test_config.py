import pytest
from cryptography.fernet import Fernet

from ringbook import crypto
from ringbook.config import ConfigError, Settings

VARIABLES = ["ENCRYPTION_KEYS", "HASH_KEY", "SECRET", "DEMO", "SEED", "PUBLIC_URL", "DATA_DIR"]


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    for name in VARIABLES:
        monkeypatch.delenv(f"RINGBOOK_{name}", raising=False)
    monkeypatch.setenv("RINGBOOK_DATA_DIR", str(tmp_path / "data"))
    return monkeypatch


def production(monkeypatch, **changes):
    values = {"ENCRYPTION_KEYS": Fernet.generate_key().decode(), "HASH_KEY": "h" * 40, "SECRET": "s" * 40,
              "PUBLIC_URL": "https://calls.example.com", **changes}
    for name, value in values.items():
        if value is None:
            monkeypatch.delenv(f"RINGBOOK_{name}", raising=False)
        else:
            monkeypatch.setenv(f"RINGBOOK_{name}", value)


def test_production_starts_with_everything_set(clean_env, tmp_path):
    production(clean_env)
    settings = Settings.from_env()
    assert not settings.demo and not settings.demo_keys and settings.secure_cookies
    assert not (tmp_path / "data").exists()  # nothing is written, least of all a key file


@pytest.mark.parametrize("missing", ["ENCRYPTION_KEYS", "HASH_KEY", "SECRET"])
def test_production_refuses_a_missing_key(clean_env, missing):
    production(clean_env, **{missing: None})
    with pytest.raises(SystemExit) as stopped:
        Settings.from_env()
    assert isinstance(stopped.value, ConfigError)
    assert f"RINGBOOK_{missing}" in str(stopped.value)
    assert "generate-keys" in str(stopped.value)


@pytest.mark.parametrize("name", ["HASH_KEY", "SECRET"])
def test_production_refuses_a_short_secret(clean_env, name):
    production(clean_env, **{name: "too-short"})
    with pytest.raises(ConfigError, match=f"RINGBOOK_{name} must be set to at least 32"):
        Settings.from_env()


def test_production_refuses_a_malformed_encryption_key(clean_env):
    production(clean_env, ENCRYPTION_KEYS="not-a-key")
    with pytest.raises(ConfigError, match="not a Fernet key"):
        Settings.from_env()


def test_production_reports_every_problem_at_once(clean_env):
    with pytest.raises(ConfigError) as stopped:
        Settings.from_env()
    assert len(stopped.value.problems) >= 3


def test_production_needs_https_unless_local(clean_env):
    production(clean_env, PUBLIC_URL="http://calls.example.com")
    with pytest.raises(ConfigError, match="https"):
        Settings.from_env()
    production(clean_env, PUBLIC_URL="http://127.0.0.1:8160")
    assert Settings.from_env().secure_cookies


def test_seeded_accounts_need_demo_mode(clean_env):
    production(clean_env, SEED="1")
    with pytest.raises(ConfigError, match="RINGBOOK_SEED"):
        Settings.from_env()


def test_demo_mode_needs_no_setup_and_writes_no_key_file(clean_env, tmp_path):
    clean_env.setenv("RINGBOOK_DEMO", "1")
    first = Settings.from_env()
    second = Settings.from_env()
    assert first.demo and first.demo_keys and not first.secure_cookies
    assert first.encryption_keys == second.encryption_keys  # a demo database stays readable after a restart
    assert first.hash_key == second.hash_key
    crypto.Vault(first.encryption_keys)
    assert not (tmp_path / "data").exists()


def test_demo_mode_uses_configured_keys_when_given(clean_env):
    key = Fernet.generate_key().decode()
    clean_env.setenv("RINGBOOK_DEMO", "1")
    clean_env.setenv("RINGBOOK_ENCRYPTION_KEYS", key)
    clean_env.setenv("RINGBOOK_HASH_KEY", "h" * 40)
    settings = Settings.from_env()
    assert settings.encryption_keys == [key] and not settings.demo_keys


def test_generate_keys_prints_usable_values_once(capsys):
    assert crypto.main(["generate-keys"]) == 0
    printed = dict(line.split("=", 1) for line in capsys.readouterr().out.splitlines() if "=" in line)
    Fernet(printed["RINGBOOK_ENCRYPTION_KEYS"])
    assert len(printed["RINGBOOK_HASH_KEY"]) >= 32 and len(printed["RINGBOOK_SECRET"]) >= 32
    assert crypto.generate_keys() != crypto.generate_keys()


def test_a_first_start_creates_the_data_folder_it_needs(clean_env, tmp_path):
    from ringbook.services import build_services

    clean_env.setenv("RINGBOOK_DEMO", "1")
    build_services(Settings.from_env())
    assert (tmp_path / "data" / "ringbook.db").exists()
    assert sorted(p.name for p in (tmp_path / "data").iterdir() if p.suffix == ".key") == []  # still no key file
