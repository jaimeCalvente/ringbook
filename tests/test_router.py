import json
import socket

import httpx
import pytest

from ringbook.config import ModelEndpoint
from ringbook.profiles import ModelPrivacy
from ringbook.prompts import Classification
from ringbook.router import ChatClient, HostPolicy, HostRefused, ModelError, ask
from ringbook.speech import OpenAICompatibleSpeech


def resolver(table):
    def resolve(host, port, proto=None):
        if host not in table:
            raise socket.gaierror("unknown host")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port)) for address in table[host]]

    return resolve


LOCAL = HostPolicy("local_only", resolve=resolver({"ollama": ["172.18.0.5"], "api.openai.com": ["162.159.140.245"],
                                                   "sneaky.example": ["10.0.0.4", "8.8.4.4"]}))


@pytest.mark.parametrize("url", [
    "http://localhost:11434/v1",
    "http://127.0.0.1:11434/v1",
    "http://[::1]:8000/v1",
    "http://10.1.2.3:8000/v1",
    "http://192.168.178.20:11434/v1",
    "http://ollama:11434/v1",
    "http://whisper.localhost/v1",
])
def test_local_only_allows_loopback_and_private_networks(url):
    LOCAL.check(url)


@pytest.mark.parametrize("url", [
    "https://api.openai.com/v1",
    "https://api.mistral.ai/v1",  # cannot be resolved here, so it cannot be confirmed as local
    "http://8.8.8.8/v1",
    "http://100.64.0.1/v1",
    "http://[::ffff:8.8.8.8]/v1",
    "http://sneaky.example/v1",  # one private and one public address is not local
    "ftp://localhost/v1",
])
def test_local_only_refuses_cloud_hosts(url):
    with pytest.raises(HostRefused):
        LOCAL.check(url)


def test_local_only_is_enforced_before_anything_is_sent():
    sent = []
    transport = httpx.MockTransport(lambda request: sent.append(request) or httpx.Response(200))
    endpoint = ModelEndpoint("openai_compatible", base_url="https://api.openai.com/v1", model="gpt", api_key="k")
    policy = HostPolicy("local_only", resolve=resolver({"api.openai.com": ["162.159.140.245"]}))
    with pytest.raises(HostRefused):
        ChatClient(endpoint, policy, transport=transport)
    with pytest.raises(HostRefused):
        OpenAICompatibleSpeech(endpoint, policy, transport=transport)
    assert sent == []


def test_allowlist_permits_only_listed_hosts():
    policy = HostPolicy("allowlist", ["api.mistral.ai"])
    assert policy.check("https://api.mistral.ai/v1/chat/completions") == "api.mistral.ai"
    with pytest.raises(HostRefused):
        policy.check("https://api.openai.com/v1")
    with pytest.raises(HostRefused):
        policy.check("http://localhost:11434/v1")


def test_the_stricter_of_profile_and_environment_wins():
    assert HostPolicy.combine(ModelPrivacy(mode="allowlist", allowed_hosts=["api.mistral.ai"]), "local_only").mode \
        == "local_only"
    assert HostPolicy.combine(ModelPrivacy(mode="local_only"), "allowlist", ["api.mistral.ai"]).mode == "local_only"
    combined = HostPolicy.combine(ModelPrivacy(mode="allowlist", allowed_hosts=["api.mistral.ai", "localhost"]),
                                  "allowlist", ["localhost"])
    assert combined.allowed_hosts == ["localhost"]


def chat_with(answers, seen):
    def reply(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": answers.pop(0)}}]})

    endpoint = ModelEndpoint("ollama", base_url="http://localhost:11434/v1", model="qwen3.5:4b",
                             reasoning_effort="none")
    return ChatClient(endpoint, HostPolicy(), transport=httpx.MockTransport(reply))


def test_the_chat_client_asks_for_json_schema_output_and_retries_once_with_the_error():
    seen = []
    good = {"call_type": "spam", "summary": "Sales call.", "confirmation": None}
    client = chat_with(["```json\n{\"call_type\": 5}\n```", json.dumps(good)], seen)
    answer = ask(client, "system", "user", "classification", {"type": "object"}, Classification)
    assert answer.call_type == "spam"
    first, second = seen
    assert first["response_format"]["type"] == "json_schema"
    assert first["temperature"] == 0 and first["reasoning_effort"] == "none"
    assert "not valid" in second["messages"][-1]["content"]
    assert len(second["messages"]) == 4


def test_two_invalid_answers_raise_a_model_error():
    client = chat_with(["{}", "{}"], [])
    with pytest.raises(ModelError, match="failed validation twice"):
        ask(client, "system", "user", "classification", {"type": "object"}, Classification)
