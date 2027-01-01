"""The AI layer works with any provider's key, and checks every answer's shape."""
import io
import json
import urllib.error

import pytest

from hrms.ai import llm
from tests.conftest import AI_VARS

SCHEMA = {"type": "object", "required": ["answer", "score"],
          "properties": {"answer": {"type": "string"}, "score": {"type": "integer"},
                         "tags": {"type": "array", "items": {"type": "string"}}}}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for v in AI_VARS:
        monkeypatch.delenv(v, raising=False)


def test_no_key_means_ai_off():
    assert not llm.enabled()
    assert "no AI key" in llm.status()["message"]
    with pytest.raises(llm.AIDisabled):
        llm.call_json("s", "u", SCHEMA)


@pytest.mark.parametrize("var, provider, url_part", [
    ("OPENAI_API_KEY", "openai", "api.openai.com"),
    ("GEMINI_API_KEY", "gemini", "generativelanguage.googleapis.com"),
    ("GROQ_API_KEY", "groq", "api.groq.com"),
    ("ANTHROPIC_API_KEY", "anthropic", ""),
])
def test_provider_is_picked_from_the_key(monkeypatch, var, provider, url_part):
    monkeypatch.setenv(var, "test-not-real")
    assert llm.provider() == provider and llm.enabled()
    assert url_part in llm.base_url()
    assert llm.model()


def test_ai_provider_and_model_override(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "groq")
    monkeypatch.setenv("AI_API_KEY", "test-not-real")
    monkeypatch.setenv("AI_MODEL", "my-model")
    assert (llm.provider(), llm.api_key(), llm.model()) == ("groq", "test-not-real", "my-model")
    assert llm.status()["message"] == "AI is on (Groq, my-model)."


def test_custom_server_needs_no_key(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "custom")
    monkeypatch.setenv("AI_BASE_URL", "http://localhost:11434/v1/")
    assert not llm.enabled()          # no model yet
    monkeypatch.setenv("AI_MODEL", "llama3")
    assert llm.enabled() and llm.base_url() == "http://localhost:11434/v1"


def _reply(content, finish="stop"):
    return {"choices": [{"message": {"content": content}, "finish_reason": finish}]}


def test_openai_compatible_call_and_json_mode_fallback(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-not-real")
    sent = []

    def fake_post(url, payload, key):
        sent.append((url, payload.get("response_format"), key))
        if payload.get("response_format", {}).get("type") == "json_schema":
            raise urllib.error.HTTPError(url, 400, "bad", {}, io.BytesIO(b"response_format not supported"))
        return _reply('```json\n{"answer": "yes", "score": 3, "tags": ["a"]}\n```')

    monkeypatch.setattr(llm, "_post", fake_post)
    out = llm.call_json("system", "question", SCHEMA)
    assert out == {"answer": "yes", "score": 3, "tags": ["a"]}
    assert sent[0][0] == "https://api.openai.com/v1/chat/completions"
    assert [s[1]["type"] if s[1] else None for s in sent] == ["json_schema", "json_object"]
    assert sent[0][2] == "test-not-real"


def test_wrong_shape_is_refused(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-not-real")
    monkeypatch.setattr(llm, "_post", lambda *a: _reply(json.dumps({"answer": "yes", "score": "high"})))
    with pytest.raises(llm.AIFailed, match="score should be integer"):
        llm.call_json("s", "u", SCHEMA)
    monkeypatch.setattr(llm, "_post", lambda *a: _reply(json.dumps({"answer": "yes"})))
    with pytest.raises(llm.AIFailed, match="score is missing"):
        llm.call_json("s", "u", SCHEMA)


def test_bad_key_gives_a_plain_message(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-not-real")

    def fake_post(url, payload, key):
        raise urllib.error.HTTPError(url, 401, "no", {}, io.BytesIO(b"invalid key"))

    monkeypatch.setattr(llm, "_post", fake_post)
    with pytest.raises(llm.AIFailed, match="Groq API key was rejected"):
        llm.call_json("s", "u", SCHEMA)
