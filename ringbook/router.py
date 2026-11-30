"""Where model calls go: the host policy, the chat client and the fake used offline."""
from __future__ import annotations

import ipaddress
import json
import re
import socket
from datetime import date, datetime
from urllib.parse import urlsplit

import httpx
from pydantic import ValidationError

from .evidence import normalise


class HostRefused(Exception):
    pass


class ModelError(Exception):
    """The model could not give a usable answer. The call goes to staff."""


class ModelUnavailable(ModelError):
    """The endpoint could not be reached or failed. Worth trying again later."""


LOCAL_NETWORKS = [ipaddress.ip_network(n) for n in (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
    "::1/128", "fc00::/7", "fe80::/10",
)]


def is_local_address(address):
    """Loopback, RFC 1918 private ranges, unique local IPv6 and link-local addresses."""
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return any(ip in network for network in LOCAL_NETWORKS)


class HostPolicy:
    """Decides which hosts may receive call audio or transcript text.

    local_only allows loopback and private network addresses only (a host name must resolve
    to nothing else). allowlist allows exactly the listed host names.
    """

    def __init__(self, mode="local_only", allowed_hosts=(), resolve=socket.getaddrinfo):
        if mode not in {"local_only", "allowlist"}:
            raise ValueError(f"unknown privacy mode '{mode}'")
        self.mode = mode
        self.allowed_hosts = sorted({h.lower() for h in allowed_hosts})
        self.resolve = resolve

    @classmethod
    def combine(cls, profile_policy, env_mode="", env_hosts=()):
        """The stricter of the profile and the environment wins."""
        modes = {profile_policy.mode, env_mode or profile_policy.mode}
        mode = "local_only" if "local_only" in modes else "allowlist"
        lists = [{h.lower() for h in hosts} for hosts in (profile_policy.allowed_hosts, env_hosts) if hosts]
        hosts = set.intersection(*lists) if lists else set()
        return cls(mode, hosts)

    def check(self, url):
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme not in {"http", "https"} or not host:
            raise HostRefused(f"'{url}' is not an http(s) URL")
        if self.mode == "allowlist":
            if host not in self.allowed_hosts:
                raise HostRefused(f"{host} is not on the allowed model host list")
            return host
        if host == "localhost" or host.endswith(".localhost"):
            return host
        try:
            if is_local_address(host):
                return host
            raise HostRefused(f"{host} is not a local or private network address (privacy mode local_only)")
        except ValueError:
            pass
        try:
            addresses = {info[4][0] for info in self.resolve(host, parts.port or 443, proto=socket.IPPROTO_TCP)}
        except OSError:
            raise HostRefused(f"{host} could not be resolved, so it cannot be confirmed as local") from None
        if not addresses or not all(is_local_address(a) for a in addresses):
            raise HostRefused(f"{host} is not a local or private network address (privacy mode local_only)")
        return host

    def describe(self):
        return {"mode": self.mode, "allowed_hosts": self.allowed_hosts}


class ChatClient:
    """Any OpenAI-compatible chat completions endpoint: Ollama, vLLM, Azure OpenAI, Mistral, OpenAI."""

    def __init__(self, endpoint, policy, *, timeout=180, transport=None):
        self.endpoint = endpoint
        self.policy = policy
        self.url = endpoint.base_url.rstrip("/") + "/chat/completions"
        self.host = policy.check(self.url)
        self.client = httpx.Client(timeout=timeout, transport=transport, follow_redirects=False)

    @property
    def label(self):
        return f"{self.endpoint.model} at {self.host}"

    def complete(self, messages, schema_name, schema):
        self.policy.check(self.url)
        body = {
            "model": self.endpoint.model,
            "messages": messages,
            "temperature": 0,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema, "strict": True},
            },
        }
        if self.endpoint.reasoning_effort:
            body["reasoning_effort"] = self.endpoint.reasoning_effort
        headers = {"Authorization": f"Bearer {self.endpoint.api_key}"} if self.endpoint.api_key else {}
        try:
            response = self.client.post(self.url, json=body, headers=headers)
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"] or ""
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            kind = ModelUnavailable if status >= 500 or status == 429 else ModelError
            raise kind(f"model endpoint answered HTTP {status}") from None
        except httpx.HTTPError as error:
            raise ModelUnavailable(f"model endpoint failed: {type(error).__name__}") from None
        except (KeyError, IndexError, TypeError, ValueError):
            raise ModelError("model endpoint gave an answer in an unexpected shape") from None


class FakeChat:
    """Replays the model answers recorded with each sample call.

    It finds the sample call by its transcript, which is in the prompt, so it sees exactly
    what a real model would. The answers then go through the same validation and checks.
    When a sample call is loaded at a later date (the demo moves them to the last few days),
    dates in the recorded answers move by the same number of days.
    """

    label = "recorded answers (fake provider)"
    host = None

    def __init__(self, fixtures):
        self.fixtures = fixtures

    def complete(self, messages, schema_name, schema):
        prompt = normalise(messages[1]["content"])
        for fixture in self.fixtures.values():
            lines = [normalise(s["text"]) for s in fixture["transcript"]["segments"]]
            if all(line in prompt for line in lines):
                answers = fixture["responses"].get(schema_name) or []
                if not answers:
                    raise ModelError(f"no recorded {schema_name} answer for this sample call")
                turn = sum(1 for m in messages if m["role"] == "assistant")
                answer = answers[min(turn, len(answers) - 1)]
                text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
                return shift_dates(text, fixture, messages[1]["content"])
        raise ModelError("no recorded answer for this transcript")


def shift_dates(text, fixture, prompt):
    match = re.search(r"Call date: \w+ (\d{4}-\d{2}-\d{2})", prompt)
    recorded = datetime.fromisoformat(fixture["call"]["started_at"]).date()
    if not match or date.fromisoformat(match[1]) == recorded:
        return text
    offset = date.fromisoformat(match[1]) - recorded
    return re.sub(r"\d{4}-\d{2}-\d{2}", lambda m: (date.fromisoformat(m[0]) + offset).isoformat(), text)


def ask(client, system, user, schema_name, schema, model, validate=None):
    """Ask for JSON, validate it, and give the model one retry with the validation error."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    problem = None
    for _ in range(2):
        content = client.complete(messages, schema_name, schema)
        try:
            parsed = model.model_validate_json(strip_fences(content))
            if validate:
                validate(parsed)
            return parsed
        except (ValidationError, ValueError) as error:
            problem = short_error(error)
            messages += [
                {"role": "assistant", "content": content},
                {"role": "user", "content": f"That answer was not valid: {problem}. Answer again with JSON only."},
            ]
    raise ModelError(f"model answer failed validation twice ({problem})")


def strip_fences(content):
    text = content.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    return text


def short_error(error):
    if isinstance(error, ValidationError):
        first = error.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "answer"
        return f"{where}: {first['msg']}"[:300]
    return str(error)[:300]
