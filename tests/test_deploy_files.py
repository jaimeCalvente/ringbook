"""The deployment files: the Dockerfile, compose.yml for the local demo and compose.prod.yml for the server.

These tests describe the files the Ship it guide has you write. They fail until those files exist.
"""
import re

import yaml

from ringbook.profiles import ROOT

DEPLOY = ROOT / "deploy"


def test_the_image_runs_as_a_user_and_can_be_built_with_local_speech():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"^USER ringbook$", dockerfile, re.MULTILINE) and "HEALTHCHECK" in dockerfile
    assert "ARG UV_EXTRAS" in dockerfile
    assert "/data/models" in dockerfile  # model files live in the data volume


def test_the_local_demo_builds_the_image_and_stays_on_this_machine():
    local = yaml.safe_load((ROOT / "compose.yml").read_text(encoding="utf-8"))
    assert "build" in local["services"]["ringbook"] and local["services"]["ringbook"]["environment"]["RINGBOOK_DEMO"] == "1"
    for service in local["services"].values():
        assert all(port.startswith("127.0.0.1:") for port in service.get("ports", [])), service


def test_the_server_runs_the_published_image_behind_caddy():
    prod = yaml.safe_load((ROOT / "compose.prod.yml").read_text(encoding="utf-8"))
    app, caddy = prod["services"]["ringbook"], prod["services"]["caddy"]
    assert app["restart"] == "unless-stopped" and caddy["restart"] == "unless-stopped"
    assert "build" not in app and "RINGBOOK_IMAGE" in app["image"] and "RINGBOOK_TAG" in app["image"]
    assert app["ports"] == ["127.0.0.1:8160:8160"]  # from outside, Caddy is the only way in
    assert any("Caddyfile" in v for v in caddy["volumes"])
    assert "mail" not in prod["services"]  # the demo inbox never runs on a server


def test_the_env_example_names_what_the_server_compose_file_reads_and_holds_no_secret():
    read = set(re.findall(r"\$\{(RINGBOOK_[A-Z_]+)", (ROOT / "compose.prod.yml").read_text(encoding="utf-8")))
    text = (DEPLOY / "env.example").read_text(encoding="utf-8")
    documented = set(re.findall(r"^#?\s*(RINGBOOK_[A-Z_]+)=", text, re.MULTILINE))
    assert read and read - documented == set(), read - documented
    for name in ("ENCRYPTION_KEYS", "HASH_KEY", "SECRET", "TWILIO_AUTH_TOKEN", "SMTP_PASSWORD", "TWILIO_ACCOUNT_SID"):
        assert re.search(rf"^RINGBOOK_{name}=$", text, re.MULTILINE), name


def test_deployment_files_trust_the_proxy_headers():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "--no-proxy-headers" not in dockerfile and "--proxy-headers" in dockerfile
    assert "FORWARDED_ALLOW_IPS" in dockerfile
    prod = yaml.safe_load((ROOT / "compose.prod.yml").read_text(encoding="utf-8"))
    assert prod["services"]["ringbook"]["environment"]["FORWARDED_ALLOW_IPS"]
    assert set(prod["services"]["caddy"]["ports"]) == {"80:80", "443:443"}
    caddyfile = (ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8")
    assert "reverse_proxy ringbook:8160" in caddyfile and "{$RINGBOOK_DOMAIN}" in caddyfile
