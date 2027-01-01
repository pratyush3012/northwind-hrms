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
def clean_env(monkeypatch, tmp_path):
    monkeypatch.setenv("HRMS_AI_STATE", str(tmp_path / "ai_state.json"))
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


def _http(code, body):
    def boom(url, payload, key):
        raise urllib.error.HTTPError(url, code, "err", {}, io.BytesIO(body.encode()))
    return boom


@pytest.mark.parametrize("code, body, kind", [
    (401, '{"error": "Incorrect API key provided"}', "key"),
    (400, '{"error": {"message": "API key expired. Please renew the API key.", "status": "INVALID_ARGUMENT"}}', "key"),
    (429, '{"error": {"code": "insufficient_quota", "message": "You exceeded your current quota"}}', "quota"),
    (402, '{"error": "Payment required"}', "quota"),
    (429, '{"error": "Too many requests"}', "busy"),
])
def test_dead_key_switches_ai_off_by_itself(monkeypatch, code, body, kind):
    monkeypatch.setenv("GROQ_API_KEY", "old-key")
    monkeypatch.setattr(llm, "_post", _http(code, body))
    with pytest.raises(llm.AIFailed, match="switched off by itself"):
        llm.call_json("s", "u", SCHEMA)
    assert not llm.enabled() and llm.status()["paused"] == kind
    with pytest.raises(llm.AIDisabled):                  # no more calls to the provider
        llm.call_json("s", "u", SCHEMA)
    if kind == "key":
        monkeypatch.setenv("GROQ_API_KEY", "new-key")   # a new key turns it back on
        assert llm.enabled()
    llm.resume()
    monkeypatch.setenv("GROQ_API_KEY", "old-key")
    assert llm.enabled()


def test_quota_pause_ends_after_an_hour(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    llm.pause("quota")
    assert not llm.enabled()
    real = llm.time.time
    monkeypatch.setattr(llm.time, "time", lambda: real() + 3601)
    assert llm.enabled()


def test_unexpected_error_never_crashes(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    def broken(url, payload, key):
        raise RuntimeError("boom")
    monkeypatch.setattr(llm, "_post", broken)
    with pytest.raises(llm.AIFailed):
        llm.call_json("s", "u", SCHEMA)
    assert llm.enabled()                                   # a one off failure doesn't switch it off


def test_missing_model_switches_to_one_the_key_has(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    calls = []

    def post(url, payload, key):
        calls.append(payload["model"])
        if payload["model"] != "llama-3.1-8b-instant":
            raise urllib.error.HTTPError(url, 404, "nf", {}, io.BytesIO(
                b'{"error": {"message": "The model does not exist or you do not have access to it.", "code": "model_not_found"}}'))
        return {"choices": [{"message": {"content": '{"answer": "ok", "score": 1}'}, "finish_reason": "stop"}]}

    monkeypatch.setattr(llm, "_post", post)
    monkeypatch.setattr(llm, "_list_models", lambda: ["whisper-large-v3", "llama-3.1-8b-instant", "some-other"])
    assert llm.call_json("s", "u", SCHEMA)["answer"] == "ok"
    assert calls[0] == "openai/gpt-oss-120b" and llm.model() == "llama-3.1-8b-instant"
    calls.clear()
    llm.call_json("s", "u", SCHEMA)
    assert calls == ["llama-3.1-8b-instant"]             # remembered, no second miss
    monkeypatch.setenv("AI_MODEL", "my-choice")           # a new choice in settings is tried first again
    assert llm.model() == "my-choice"


def test_missing_model_with_no_other_gives_a_clear_message(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setattr(llm, "_post", _http(404, '{"error": "model not found"}'))
    monkeypatch.setattr(llm, "_list_models", lambda: [])
    with pytest.raises(llm.AIFailed, match="AI_MODEL"):
        llm.call_json("s", "u", SCHEMA)
    assert llm.enabled()
