"""Sonu's savage mode, varied wording and the rule that he never acts on his own."""
import re

import pytest

from hrms.sonu_voice import CALM, ROAST, insult_in

EMP = "esha@test.local"
HR = "hr@test.local"
BANNED = re.compile(r"\b(chutiy|madarchod|bhenchod|bsdk|gandu|harami|kamina|kutt|saala|fuck|bitch|idiot|stupid|randi|lund)", re.I)


def ask(client, q, **extra):
    return client.post("/api/buddy/chat", {"message": q, **extra}).json


def test_no_comeback_ever_swears_or_picks_on_a_person():
    for pool in (ROAST, CALM):
        for lines in pool.values():
            for line in lines:
                assert not BANNED.search(line), line
                assert not re.search(r"\b(mota|kala|moti|caste|jaat|dharam|religion|maa|behen|baap|kill|maar dunga)\b", line, re.I), line


def test_savage_mode_roasts_and_calm_mode_stays_calm(client):
    client.login(EMP)
    savage = ask(client, "tu bekar bot hai chup kar", savage=True)
    assert savage["mood"] == "savage" and savage["reply"] in ROAST["hi"] + ROAST["en"]
    assert "confirm" not in savage and "done" not in savage            # words only, nothing happens to data
    calm = ask(client, "tu bekar bot hai chup kar")
    assert calm["reply"] in CALM["hi"] + CALM["en"] and "mood" not in calm


def test_the_request_inside_the_insult_still_gets_done_after_a_jab(client):
    client.login(EMP)
    r = ask(client, "abe bsdk kal wfh laga de", savage=True)
    assert r["confirm"]["summary"].startswith("Work from home on Thu 11 Mar")
    assert r["reply"].split(".")[0] and "confirm" in r                   # a jab, then the card; still needs Confirm


def test_a_real_complaint_is_never_roasted(client):
    client.login(EMP)
    assert not insult_in("mera manager mujhe chutiya bolta hai, complaint karni hai")
    r = ask(client, "mera manager mujhe gaali deta hai, POSH complaint kaise karu", savage=True)
    assert r.get("mood") != "savage"


def test_roasts_vary_and_dont_repeat_back_to_back(client):
    client.login(EMP)
    seen = [ask(client, "tu useless hai", savage=True)["reply"] for _ in range(8)]
    assert len(set(seen)) >= 4
    assert all(a != b for a, b in zip(seen, seen[1:]))


def test_wording_varies_but_facts_dont(client):
    client.login(EMP)
    lines, sums = set(), set()
    for _ in range(10):
        r = ask(client, "18 march ko sick leave lagao")
        lines.add(r["reply"]); sums.add(r["confirm"]["summary"])
        ask(client, "nahi")
    assert len(lines) >= 2 and sums == {"Sick leave, Thu 18 Mar"}


def test_savage_toggle_is_in_the_chat(client):
    client.login(EMP)
    page = client.get("/dashboard").get_data(as_text=True)
    assert 'data-savage aria-pressed="false"' in page and "Savage off" in page
