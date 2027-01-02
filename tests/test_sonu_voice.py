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


def test_teasing_always_gets_a_clean_comeback_in_the_same_language(client):
    client.login(EMP)
    hi = ask(client, "sale")
    assert hi["mood"] == "savage" and hi["reply"] in ROAST["hi"]
    hi = ask(client, "chutiye")
    assert hi["reply"] in ROAST["hi"]
    en = ask(client, "you are a useless idiot")
    assert en["reply"] in ROAST["en"]
    assert "confirm" not in hi and "done" not in hi                    # words only, nothing happens to data


def test_the_request_inside_the_insult_still_gets_done_after_a_jab(client):
    client.login(EMP)
    r = ask(client, "abe bsdk kal wfh laga de")
    assert r["confirm"]["summary"].startswith("Work from home on Thu 11 Mar")
    assert r["reply"].split(".")[0] and "confirm" in r                   # a jab, then the card; still needs Confirm


def test_a_real_complaint_is_never_roasted(client):
    client.login(EMP)
    assert not insult_in("mera manager mujhe chutiya bolta hai, complaint karni hai")
    r = ask(client, "mera manager mujhe gaali deta hai, POSH complaint kaise karu")
    assert r.get("mood") != "savage"


def test_roasts_vary_and_dont_repeat_back_to_back(client):
    client.login(EMP)
    seen = [ask(client, "tu useless hai")["reply"] for _ in range(8)]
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


def test_there_is_no_savage_switch_any_more(client):
    client.login(EMP)
    page = client.get("/dashboard").get_data(as_text=True)
    assert "data-savage" not in page and "Savage off" not in page


@pytest.mark.parametrize("q,lang", [("meri kitni chutti bachi hai", "hi"), ("How many leaves do I have?", "en"),
                                    ("kaise ho sonu", "hi"), ("hello sonu, how are you", "en")])
def test_reply_language_follows_the_message(client, q, lang):
    from hrms.sonu_voice import HELLO
    client.login(EMP)
    r = ask(client, q)["reply"]
    words = set(re.findall(r"[a-z]+", r.lower()))
    hindi = bool(words & {"aapki", "hai", "hoon", "bataiye", "bolo", "abhi", "badhiya", "karein", "kya"})
    assert hindi == (lang == "hi"), (q, r)
