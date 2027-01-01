"""When a key stops working, AI pages show a note and HR can try again; nothing errors."""
import re

from hrms.ai import llm


def test_paused_ai_shows_note_and_retry(client, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "dead-key")
    llm.pause("key", "rejected")
    client.login("hr@test.local")
    r = client.c.get("/assistant")
    assert r.status_code == 200 and b"stopped working" in r.data and b"Try AI again" in r.data
    tok = re.search(r'name="csrf_token" value="([^"]+)"', r.data.decode()).group(1)
    r = client.c.post("/ai/try-again", data={"csrf_token": tok}, follow_redirects=True)
    assert r.status_code == 200 and llm.enabled()
    client.login("esha@test.local")
    llm.pause("key", "rejected")
    r = client.c.get("/assistant")
    assert r.status_code == 200 and b"Try AI again" not in r.data
