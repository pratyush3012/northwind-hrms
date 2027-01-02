"""Headers, cookies, login limits and upload checks."""
import re

import pytest

from hrms.errors import ValidationError
from hrms.security import check_file


def _tok(c, url="/login"):
    return re.search(r'name="csrf_token" value="([^"]+)"', c.get(url).data.decode()).group(1)


def test_security_headers(client):
    r = client.c.get("/login")
    csp = r.headers["Content-Security-Policy"]
    assert "script-src 'self' 'nonce-" in csp and "frame-ancestors 'none'" in csp and "unsafe-eval" not in csp
    assert r.headers["X-Frame-Options"] == "DENY" and r.headers["X-Content-Type-Options"] == "nosniff"
    nonce = re.search(r"'nonce-([^']+)'", csp).group(1)
    assert f'nonce="{nonce}"' in r.data.decode()                    # the page's own script carries it
    assert " onclick=" not in r.data.decode() and " onchange=" not in r.data.decode()


def test_signed_in_pages_are_not_cached_and_cookie_is_httponly(client):
    r = client.login("hr@test.local")
    cookie = r.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert client.c.get("/dashboard").headers.get("Cache-Control") == "no-store"


def test_wrong_passwords_lock_the_account_for_a_while(client):
    for _ in range(5):
        r = client.c.post("/api/login", json={"email": "esha@test.local", "password": "nope"})
        assert r.status_code == 401
    r = client.c.post("/api/login", json={"email": "esha@test.local", "password": "secret-password"})
    assert "Too many wrong tries" in r.json["error"]
    assert client.login("hr@test.local").status_code == 200           # other accounts are fine


def test_upload_must_match_its_type():
    check_file(".pdf", b"%PDF-1.7 ...")
    check_file(".png", b"\x89PNG\r\n\x1a\nabc")
    with pytest.raises(ValidationError):
        check_file(".pdf", b"<html><script>alert(1)</script></html>")
    with pytest.raises(ValidationError):
        check_file(".txt", b"<script>steal()</script>")


def test_no_secret_in_the_repo():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    env = (root / ".env").read_text()
    for line in env.splitlines():
        if line.strip() and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if any(w in k for w in ("KEY", "SECRET", "TOKEN")):
                assert v.strip() == "", f"{k} has a value in .env"
    pattern = re.compile(r"(sk-ant-[A-Za-z0-9_-]{20,}|gsk_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}|ghp_[A-Za-z0-9]{30,})")
    for p in list((root / "hrms").rglob("*.py")) + list((root / "hrms").rglob("*.html")) + list((root / "hrms").rglob("*.js")):
        assert not pattern.search(p.read_text(errors="ignore")), p


def test_health_is_public_and_light(client):
    r = client.c.get("/health")
    assert r.status_code == 200 and r.json == {"status": "ok", "db": True}
    assert client.c.head("/health").status_code == 200
    assert "Set-Cookie" not in r.headers or "nw_session" not in r.headers.get("Set-Cookie", "")
