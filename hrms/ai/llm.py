"""The only place that talks to an LLM (Anthropic's Claude, through the official SDK).

With no ANTHROPIC_API_KEY the app still runs: enabled() is False and the AI pages say so.
"""
import hashlib
import json
import os

from ..errors import AppError

DEFAULT_MODEL = "claude-opus-5-6"


class AIDisabled(AppError):
    status = 503


class AIFailed(AppError):
    status = 502


def model() -> str:
    return os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL)


def enabled() -> bool:
    # A key in the environment, or AI_USE_ANT_PROFILE=1 for people signed in with `ant auth login`
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                or os.environ.get("AI_USE_ANT_PROFILE") == "1")


def status() -> dict:
    if enabled():
        return {"enabled": True, "model": model(), "message": f"AI is on ({model()})."}
    return {"enabled": False, "model": None,
            "message": "AI is switched off because no ANTHROPIC_API_KEY is set. Everything else works. "
                       "Add a key to .env and restart to turn on the policy assistant and resume screening."}


def cache_key(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(str(p).encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


def _client():
    import anthropic
    return anthropic.Anthropic(max_retries=2, timeout=120.0)


def call_json(system: str, user: str, schema: dict, max_tokens: int = 4000) -> dict:
    """One request, answer forced into `schema` with structured outputs. Returns the parsed dict."""
    if not enabled():
        raise AIDisabled(status()["message"])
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
    except anthropic.AuthenticationError:
        raise AIFailed("The Anthropic API key was rejected. Check ANTHROPIC_API_KEY in .env.")
    except anthropic.RateLimitError:
        raise AIFailed("The AI service is busy right now (rate limit). Try again in a minute.")
    except anthropic.APIConnectionError:
        raise AIFailed("Couldn't reach the AI service. Check the internet connection.")
    except anthropic.APIStatusError as e:
        raise AIFailed(f"The AI service returned an error ({e.status_code}).")

    if response.stop_reason != "end_turn":
        raise AIFailed(f"The AI didn't give a usable answer (stopped because: {response.stop_reason}).")
    text = next((b.text for b in reversed(response.content) if b.type == "text"), "")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise AIFailed("The AI's answer wasn't valid JSON.")
