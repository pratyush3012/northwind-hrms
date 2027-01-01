"""Security settings that apply to every request.

- Cookies: HttpOnly, SameSite=Lax, and Secure when served over HTTPS (Render). Sessions end after
  8 hours without use, and a login always starts a fresh session.
- Headers: a Content Security Policy with a fresh nonce per page (no outside scripts, no inline event
  handlers, no framing), nosniff, a strict referrer policy, no camera, microphone or location, and
  HSTS over HTTPS. Signed in pages are not stored in the browser cache, so Back after log out shows
  nothing.
- Rate limits: failed logins per account and per address, sign ups, public job applications and AI
  calls per person, kept in the database so they hold across restarts of a worker.
- Uploads: the file's first bytes must match its type, so an HTML page can't be passed off as a PDF.
"""
import os
import secrets
import time
from datetime import timedelta

from flask import g, request, session
from werkzeug.middleware.proxy_fix import ProxyFix

from .errors import AppError, ValidationError

IDLE_LIMIT = 8 * 3600


class TooMany(AppError):
    status = 429


def https_expected() -> bool:
    return bool(os.environ.get("RENDER") or os.environ.get("HRMS_HTTPS") == "1")


def init_app(app) -> None:
    # Render sits behind a proxy: trust its one hop for the client address and https.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.config.update(
        SESSION_COOKIE_NAME="nw_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=https_expected(),
        PERMANENT_SESSION_LIFETIME=timedelta(seconds=IDLE_LIMIT),
    )
    app.before_request(_nonce)
    app.after_request(_headers)
    app.jinja_env.globals["csp_nonce"] = lambda: getattr(g, "csp_nonce", "")


def _nonce():
    g.csp_nonce = secrets.token_urlsafe(16)


def touch_session() -> bool:
    """Call for a signed in user. False means the session sat idle too long and was cleared."""
    now = int(time.time())
    seen = session.get("seen", now)
    if now - seen > IDLE_LIMIT:
        session.clear()
        return False
    if now - seen > 60:        # don't rewrite the cookie on every click
        session["seen"] = now
    session.permanent = True
    return True


def _headers(resp):
    nonce = getattr(g, "csp_nonce", "")
    h = resp.headers
    h.setdefault("Content-Security-Policy", "; ".join([
        "default-src 'self'",
        f"script-src 'self' 'nonce-{nonce}'",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com data:",
        "img-src 'self' data: blob:",
        "connect-src 'self'",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "object-src 'none'",
    ]))
    h["X-Content-Type-Options"] = "nosniff"
    h["X-Frame-Options"] = "DENY"
    h["Referrer-Policy"] = "strict-origin-when-cross-origin"
    h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
    h["Cross-Origin-Opener-Policy"] = "same-origin"
    if request.is_secure:
        h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if getattr(g, "user", None) is not None and not request.path.startswith("/static/"):
        h["Cache-Control"] = "no-store"
    h.pop("Server", None)
    return resp


# --------------------------------------------------------------------------- rate limits

def client_ip() -> str:
    return (request.remote_addr or "unknown")[:64]


def _conn():
    from .db import get_db
    return get_db()


def hits(key: str, window: int) -> int:
    conn = _conn()
    conn.execute("DELETE FROM rate_events WHERE at < ?", (time.time() - 86400,))
    return conn.execute("SELECT COUNT(*) FROM rate_events WHERE key = ? AND at > ?",
                        (key, time.time() - window)).fetchone()[0]


def record(key: str) -> None:
    conn = _conn()
    conn.execute("INSERT INTO rate_events (key, at) VALUES (?, ?)", (key, time.time()))
    conn.commit()


def clear(key: str) -> None:
    conn = _conn()
    conn.execute("DELETE FROM rate_events WHERE key = ?", (key,))
    conn.commit()


def limit(key: str, most: int, window: int, message: str) -> None:
    """Count this try, and refuse once there have been `most` in the last `window` seconds."""
    if hits(key, window) >= most:
        raise TooMany(message)
    record(key)


LOGIN_FAILS_PER_ACCOUNT = 5      # in 15 minutes
LOGIN_FAILS_PER_ADDRESS = 30
LOGIN_WINDOW = 15 * 60


def login_blocked(email: str) -> str | None:
    if hits(f"loginfail:{email}", LOGIN_WINDOW) >= LOGIN_FAILS_PER_ACCOUNT:
        return "Too many wrong tries for this account. Wait 15 minutes, or ask HR to reset your password."
    if hits(f"loginfail-ip:{client_ip()}", LOGIN_WINDOW) >= LOGIN_FAILS_PER_ADDRESS:
        return "Too many wrong tries from this network. Wait 15 minutes and try again."
    return None


def login_failed(email: str) -> None:
    record(f"loginfail:{email}")
    record(f"loginfail-ip:{client_ip()}")


def login_ok(email: str) -> None:
    clear(f"loginfail:{email}")


def ai_limit(user_id: int) -> None:
    limit(f"ai:{user_id}", 40, 3600, "You've used the AI a lot this hour. Try again a little later.")


# --------------------------------------------------------------------------- uploads

MAGIC = {
    ".pdf": (b"%PDF",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".docx": (b"PK\x03\x04",),
    ".webp": (b"RIFF",),
    ".txt": (),
}


def check_file(suffix: str, data: bytes, field: str = "file") -> None:
    """The file must start the way its type does. Text files must be plain text."""
    suffix = (suffix or "").lower()
    if suffix == ".txt":
        try:
            data[:4096].decode("utf-8")
        except UnicodeDecodeError:
            raise ValidationError("That text file isn't plain text.", field)
        if b"<script" in data[:4096].lower() or b"<html" in data[:4096].lower():
            raise ValidationError("That text file looks like a web page. Upload a PDF instead.", field)
        return
    starts = MAGIC.get(suffix)
    if starts is None:
        return
    if not any(data.startswith(s) for s in starts):
        raise ValidationError(f"That file isn't really a {suffix.lstrip('.').upper()}. Save it again and upload it.", field)
