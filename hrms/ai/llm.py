"""The only place that talks to an LLM.

Works with any of these, picked by which key is set (or by AI_PROVIDER):

    anthropic   ANTHROPIC_API_KEY    official Anthropic SDK, structured outputs
    openai      OPENAI_API_KEY
    gemini      GEMINI_API_KEY or GOOGLE_API_KEY
    groq        GROQ_API_KEY
    openrouter  OPENROUTER_API_KEY
    deepseek    DEEPSEEK_API_KEY
    mistral     MISTRAL_API_KEY
    together    TOGETHER_API_KEY
    custom      AI_BASE_URL + AI_API_KEY   any OpenAI compatible server (Ollama, LM Studio, vLLM...)

Everything except Anthropic goes through the OpenAI compatible chat completions API,
which all of the above offer. AI_API_KEY with AI_PROVIDER works for any of them, and
AI_MODEL picks the model.

With no key the app still runs: enabled() is False and the AI pages say so. If a key stops
working (wrong, expired, revoked, out of credit or quota), the first failed call switches AI off by
itself: every AI page then shows a plain "AI is switched off" note and the rest of the portal carries
on. A new key turns it back on at once; a quota pause retries after an hour, a rate limit after two
minutes, and HR can press "Try AI again" any time.
Every answer is checked against the expected JSON shape before the app uses it.
"""
import hashlib
import json
import os
import tempfile
import time
from pathlib import Path
import re
import urllib.error
import urllib.request

from ..errors import AppError


class AIDisabled(AppError):
    status = 503


class AIFailed(AppError):
    status = 502


# provider: (key variables in the order we look, base url, default model)
PROVIDERS = {
    "anthropic": (("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"), None, "claude-opus-5-6"),
    "openai": (("OPENAI_API_KEY",), "https://api.openai.com/v1", "gpt-4o-mini"),
    "gemini": (("GEMINI_API_KEY", "GOOGLE_API_KEY"),
               "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.5-flash"),
    "groq": (("GROQ_API_KEY",), "https://api.groq.com/openai/v1", "openai/gpt-oss-120b"),
    "openrouter": (("OPENROUTER_API_KEY",), "https://openrouter.ai/api/v1", "openai/gpt-4o-mini"),
    "deepseek": (("DEEPSEEK_API_KEY",), "https://api.deepseek.com/v1", "deepseek-chat"),
    "mistral": (("MISTRAL_API_KEY",), "https://api.mistral.ai/v1", "mistral-small-latest"),
    "together": (("TOGETHER_API_KEY",), "https://api.together.xyz/v1",
                 "meta-llama/Llama-3.3-70B-Instruct-Turbo"),
    "custom": ((), None, ""),
}
# If the chosen model isn't on the account (renamed, retired, not enabled), the app asks the provider
# which models the key can use and takes the first of these that is there.
PREFERRED = {
    "openai": ["gpt-4o-mini", "gpt-4.1-mini", "gpt-5-mini", "gpt-4o", "gpt-4.1"],
    "gemini": ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash", "gemini-flash-latest", "gemini-2.5-pro"],
    "groq": ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b", "qwen/qwen3-32b",
             "moonshotai/kimi-k2-instruct", "llama-3.1-8b-instant"],
    "openrouter": ["openai/gpt-4o-mini", "google/gemini-2.5-flash", "meta-llama/llama-3.3-70b-instruct"],
    "deepseek": ["deepseek-chat"],
    "mistral": ["mistral-small-latest", "mistral-medium-latest", "open-mistral-nemo"],
    "together": ["meta-llama/Llama-3.3-70B-Instruct-Turbo", "Qwen/Qwen2.5-72B-Instruct-Turbo"],
}
NOT_CHAT = ("whisper", "tts", "embed", "guard", "moderation", "audio", "image", "dall", "transcribe", "speech",
            "vision", "ocr", "rerank", "search")

LABELS = {"anthropic": "Anthropic", "openai": "OpenAI", "gemini": "Google Gemini", "groq": "Groq",
          "openrouter": "OpenRouter", "deepseek": "DeepSeek", "mistral": "Mistral",
          "together": "Together AI", "custom": "your AI server"}


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def provider() -> str:
    """Which provider to use. AI_PROVIDER wins; otherwise the first key that is set."""
    chosen = _env("AI_PROVIDER").lower()
    if chosen:
        return chosen if chosen in PROVIDERS else "custom"
    for name, (keys, _, _) in PROVIDERS.items():
        if any(_env(k) for k in keys):
            return name
    if _env("AI_USE_ANT_PROFILE") == "1":   # signed in with `ant auth login`, no key in .env
        return "anthropic"
    if _env("AI_BASE_URL"):
        return "custom"
    return ""


def api_key() -> str:
    p = provider()
    if not p:
        return ""
    if _env("AI_API_KEY"):
        return _env("AI_API_KEY")
    return next((_env(k) for k in PROVIDERS[p][0] if _env(k)), "")


def base_url() -> str:
    return (_env("AI_BASE_URL") or PROVIDERS.get(provider(), ((), None, ""))[1] or "").rstrip("/")


def configured_model() -> str:
    p = provider()
    if _env("AI_MODEL"):
        return _env("AI_MODEL")
    if p == "anthropic" and _env("ANTHROPIC_MODEL"):
        return _env("ANTHROPIC_MODEL")
    return PROVIDERS.get(p, ((), None, ""))[2] or ""


def model() -> str:
    """The configured model, or the one the app switched to after the configured one wasn't found."""
    want = configured_model()
    sw = _switched()
    if sw and sw.get("from") == want and sw.get("to"):
        return sw["to"]
    return want


def _account_id() -> str:
    return hashlib.sha256(f"{provider()}|{api_key()}|{base_url()}".encode()).hexdigest()[:16]


def _model_file():
    return Path(str(_state_file()) + ".model")


def _switched() -> dict | None:
    try:
        st = json.loads(_model_file().read_text())
    except (OSError, ValueError, NameError):
        return None
    return st if st.get("account") == _account_id() else None


def _remember_model(new: str) -> None:
    try:
        _model_file().write_text(json.dumps({"account": _account_id(), "from": configured_model(), "to": new}))
    except OSError:
        pass


def _list_models() -> list[str]:
    """Model ids this key can use, from the provider's OpenAI compatible /models list."""
    headers = {"User-Agent": "northwind-hrms"}
    if api_key():
        headers["Authorization"] = f"Bearer {api_key()}"
    req = urllib.request.Request(base_url() + "/models", headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:   # noqa: S310 (fixed provider urls or AI_BASE_URL)
        data = json.loads(resp.read().decode("utf-8"))
    items = data.get("data") or data.get("models") or []
    ids = []
    for it in items:
        mid = (it.get("id") or it.get("name") or "") if isinstance(it, dict) else str(it)
        mid = mid.removeprefix("models/")
        if mid and not any(w in mid.lower() for w in NOT_CHAT):
            ids.append(mid)
    return ids


def _pick_model(tried: set[str]) -> str | None:
    try:
        ids = _list_models()
    except Exception:  # noqa: BLE001  no list: nothing better to offer
        return None
    for m in PREFERRED.get(provider(), []):
        if m in ids and m not in tried:
            return m
    return next((m for m in ids if m not in tried), None)


def _model_missing(code: int, body: str) -> bool:
    b = (body or "").lower()
    if code == 404:
        return True
    return "model" in b and any(w in b for w in ("model_not_found", "does not exist", "not found", "decommissioned",
                                                 "no longer supported", "not available", "unknown model",
                                                 "invalid model"))


def configured() -> bool:
    """A key (or a local server) is set up. It may still be paused; see enabled()."""
    p = provider()
    if not p:
        return False
    if p == "anthropic":
        return bool(api_key() or _env("AI_USE_ANT_PROFILE") == "1")
    if p == "custom":
        # a local server like Ollama needs no key, but it needs an address and a model
        return bool(base_url() and model())
    return bool(api_key())


def enabled() -> bool:
    return configured() and paused() is None


# --------------------------------------------------------------------------- automatic pause
# Saved in a small file so every worker process sees it. Tied to a hash of the key, so a new key
# clears it by itself. The key itself is never written anywhere.

PAUSE_FOR = {"key": None, "quota": 3600, "busy": 120}


def _state_file() -> Path:
    return Path(os.environ.get("HRMS_AI_STATE") or Path(tempfile.gettempdir()) / "northwind_ai_state.json")


def _key_id() -> str:
    return hashlib.sha256(f"{provider()}|{api_key()}|{base_url()}|{model()}".encode()).hexdigest()[:16]


def paused() -> dict | None:
    try:
        st = json.loads(_state_file().read_text())
    except (OSError, ValueError):
        return None
    if st.get("key") != _key_id():
        return None
    if st.get("until") and time.time() >= st["until"]:
        return None
    return st


def pause(kind: str, detail: str = "") -> None:
    secs = PAUSE_FOR.get(kind)
    st = {"key": _key_id(), "kind": kind, "since": time.time(), "until": time.time() + secs if secs else None,
          "detail": detail[:200]}
    try:
        _state_file().write_text(json.dumps(st))
    except OSError:
        pass


def resume() -> None:
    try:
        _state_file().unlink()
    except OSError:
        pass


def _trip(kind: str, message: str):
    pause(kind, message)
    return AIFailed(message + " AI is now switched off by itself, and everything else keeps working.")


def _kind_from(code: int, body: str) -> str | None:
    b = (body or "").lower()
    quota_words = ("insufficient_quota", "quota", "credit balance", "billing", "exceeded your current", "payment")
    key_words = ("api key not valid", "api_key_invalid", "invalid api key", "invalid_api_key", "incorrect api key",
                 "expired", "revoked", "permission_denied")
    if code in (401, 403) or any(w in b for w in key_words):
        return "key"
    if code == 402 or any(w in b for w in quota_words):
        return "quota"
    if code == 429:
        return "busy"
    return None


def status() -> dict:
    p = paused() if configured() else None
    if p:
        who = LABELS.get(provider(), provider())
        msg = {"key": f"AI is switched off because the {who} key stopped working (it is wrong, expired or was "
                      "removed). Everything else works. Put a new key in Render's Environment tab, or in .env, and "
                      "AI turns back on by itself.",
               "quota": f"AI is paused because the {who} account is out of credit or over its limit. Everything "
                        "else works. It tries again by itself in an hour, or add credit or a new key.",
               "busy": f"AI is paused for two minutes because {who} said too many requests. Everything else works."}
        return {"enabled": False, "provider": provider(), "model": model(), "paused": p["kind"],
                "message": msg.get(p["kind"], "AI is paused.")}
    if enabled():
        who = LABELS.get(provider(), provider())
        return {"enabled": True, "provider": provider(), "model": model(),
                "message": f"AI is on ({who}, {model()})."}
    return {"enabled": False, "provider": None, "model": None,
            "message": "AI is switched off because no AI key is set. Everything else works. "
                       "Add a key for any provider (for example OPENAI_API_KEY, GEMINI_API_KEY, GROQ_API_KEY "
                       "or ANTHROPIC_API_KEY) to .env and restart to turn on the AI features."}


def cache_key(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(str(p).encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


# --------------------------------------------------------------------------- public call

def call_json(system: str, user: str, schema: dict, max_tokens: int = 4000, temperature: float = 0) -> dict:
    """One request whose answer must match `schema`. Returns the parsed dict."""
    if not enabled():
        raise AIDisabled(status()["message"])
    _rate_limit()
    try:
        if provider() == "anthropic":
            out = _anthropic(system, user, schema, max_tokens)
        else:
            out = _openai_compatible(system, user, schema, max_tokens, temperature=temperature)
    except AppError:
        raise
    except Exception as e:  # noqa: BLE001  anything unexpected from a provider never crashes a page
        raise AIFailed(f"The AI service failed in an unexpected way ({type(e).__name__}). Try again later.")
    problem = check_shape(out, schema)
    if problem:
        raise AIFailed(f"The AI's answer didn't have the expected shape ({problem}).")
    return out


def _rate_limit() -> None:
    """At most 40 AI calls an hour per person (or per address when nobody is signed in), so nobody
    can run up the AI bill. Outside a web request (scripts, tests of this module) there's no limit."""
    try:
        from flask import g, has_request_context
    except ImportError:
        return
    if not has_request_context():
        return
    from .. import security
    user = getattr(g, "user", None)
    security.limit(f"ai:{user['id'] if user else security.client_ip()}", 40, 3600,
                   "You've used the AI a lot this hour. Try again a little later.")


# --------------------------------------------------------------------------- anthropic

def _client():
    import anthropic
    return anthropic.Anthropic(api_key=api_key() or None, max_retries=2, timeout=120.0)


def _anthropic(system, user, schema, max_tokens) -> dict:
    import anthropic

    client = _client()
    params = dict(
        model=model(),
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": "medium",
                       "format": {"type": "json_schema", "schema": schema}},
    )
    try:
        try:
            # If a safety filter declines, let the API retry on its default fallback model.
            response = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"],
                                                   fallbacks="default", **params)
        except anthropic.BadRequestError as e:
            if "fallback" not in str(e).lower():
                raise
            response = client.messages.create(**params)
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
        raise _trip("key", "The Anthropic API key was rejected (wrong or expired).")
    except anthropic.RateLimitError as e:
        if _kind_from(429, str(e)) == "quota":
            raise _trip("quota", "The Anthropic account is out of credit or over its limit.")
        raise _trip("busy", "The AI service is busy right now (rate limit).")
    except anthropic.APIConnectionError:
        raise AIFailed("Couldn't reach the AI service. Check the internet connection.")
    except anthropic.NotFoundError:
        raise AIFailed(f"The model '{model()}' wasn't found. Set AI_MODEL to a model your account has.")
    except anthropic.APIStatusError as e:
        kind = _kind_from(e.status_code, str(e))
        if kind == "key":
            raise _trip("key", "The Anthropic API key was rejected (wrong or expired).")
        if kind == "quota":
            raise _trip("quota", "The Anthropic account is out of credit or over its limit.")
        raise AIFailed(f"The AI service returned an error ({e.status_code}).")

    if response.stop_reason != "end_turn":
        raise AIFailed(f"The AI didn't give a usable answer (stopped because: {response.stop_reason}).")
    text = next((b.text for b in reversed(response.content) if b.type == "text"), "")
    return parse_json(text)


# --------------------------------------------------------------------------- openai compatible

def _post(url: str, payload: dict, key: str) -> dict:
    headers = {"Content-Type": "application/json", "User-Agent": "northwind-hrms"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=120) as resp:   # noqa: S310 (fixed provider urls or AI_BASE_URL)
        return json.loads(resp.read().decode("utf-8"))


def _http_error(e: urllib.error.HTTPError) -> str:
    try:
        body = e.read().decode("utf-8", "replace")[:400]
    except Exception:  # noqa: BLE001
        body = ""
    return body


def _openai_compatible(system, user, schema, max_tokens, _tried=None, temperature: float = 0) -> dict:
    who = LABELS.get(provider(), provider())
    url = base_url() + "/chat/completions"
    key = api_key()
    instructions = (system + "\n\nReply with one JSON object only, no other text, that matches this JSON Schema:\n"
                    + json.dumps(schema, ensure_ascii=False))
    base = {"model": model(), "max_tokens": max_tokens, "temperature": temperature,
            "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": user}]}
    # Try the strictest JSON mode first, then plainer ones: not every server supports every mode.
    formats = [{"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}},
               {"type": "json_object"}, None]
    last = ""
    for fmt in formats:
        payload = dict(base)
        if fmt:
            payload["response_format"] = fmt
        try:
            data = _post(url, payload, key)
        except urllib.error.HTTPError as e:
            body = _http_error(e)
            kind = _kind_from(e.code, body) if e.code in (400, 401, 402, 403, 429) else None
            if kind == "key":
                raise _trip("key", f"The {who} API key was rejected (wrong or expired).")
            if kind == "quota":
                raise _trip("quota", f"The {who} account is out of credit or over its limit.")
            if kind == "busy":
                raise _trip("busy", "The AI service is busy right now (rate limit).")
            if _model_missing(e.code, body):
                tried = (_tried or set()) | {model()}
                alt = _pick_model(tried) if len(tried) < 4 else None
                if alt:
                    _remember_model(alt)      # later calls go straight to the model that works
                    return _openai_compatible(system, user, schema, max_tokens, tried, temperature=temperature)
                raise AIFailed(f"{who} didn't find the model '{model()}', and no other model on this key answered. "
                               "Set AI_MODEL to a model your account has.")
            if e.code in (400, 422):
                last = body
                continue          # most likely the JSON mode isn't supported: try the next one
            raise AIFailed(f"The AI service returned an error ({e.code}).")
        except (urllib.error.URLError, TimeoutError, OSError):
            raise AIFailed("Couldn't reach the AI service. Check the internet connection and AI_BASE_URL.")
        except json.JSONDecodeError:
            raise AIFailed("The AI service sent back something that isn't JSON.")
        try:
            choice = data["choices"][0]
            text = choice["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError):
            raise AIFailed("The AI service's reply was missing its answer.")
        if choice.get("finish_reason") == "length":
            raise AIFailed("The AI's answer was cut off because it was too long.")
        return parse_json(text)
    raise AIFailed("The AI service turned the request down" + (f": {last[:200]}" if last else "."))


# --------------------------------------------------------------------------- parsing and checks

def parse_json(text: str) -> dict:
    """Read a JSON object from a model's reply, allowing ``` fences or a little text around it."""
    t = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if fence:
        t = fence.group(1).strip()
    try:
        out = json.loads(t)
    except json.JSONDecodeError:
        start, end = t.find("{"), t.rfind("}")
        if start == -1 or end <= start:
            raise AIFailed("The AI's answer wasn't valid JSON.")
        try:
            out = json.loads(t[start:end + 1])
        except json.JSONDecodeError:
            raise AIFailed("The AI's answer wasn't valid JSON.")
    if not isinstance(out, dict):
        raise AIFailed("The AI's answer wasn't a JSON object.")
    return out


_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def check_shape(value, schema: dict, path: str = "answer") -> str:
    """A small JSON Schema check (type, required, properties, items, enum).
    Returns a short description of the first problem, or "" if it fits."""
    if not isinstance(schema, dict):
        return ""
    types = schema.get("type")
    if types:
        types = types if isinstance(types, list) else [types]
        ok = False
        for t in types:
            if t == "integer":
                ok = ok or (isinstance(value, int) and not isinstance(value, bool))
            elif t == "number":
                ok = ok or (isinstance(value, (int, float)) and not isinstance(value, bool))
            elif t in _TYPES:
                ok = ok or isinstance(value, _TYPES[t])
            else:
                ok = True
        if not ok:
            return f"{path} should be {' or '.join(types)}"
    if "enum" in schema and value not in schema["enum"]:
        return f"{path} has an unexpected value"
    if isinstance(value, dict):
        for k in schema.get("required", []):
            if k not in value:
                return f"{path}.{k} is missing"
        for k, sub in (schema.get("properties") or {}).items():
            if k in value:
                problem = check_shape(value[k], sub, f"{path}.{k}")
                if problem:
                    return problem
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for i, item in enumerate(value):
            problem = check_shape(item, schema["items"], f"{path}[{i}]")
            if problem:
                return problem
    return ""
