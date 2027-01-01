"""Tara answers real questions by role, from the portal's own data, without the AI."""
import pytest


def login(client, email):
    assert client.login(email).status_code == 200


def ask(client, q):
    return client.post("/api/buddy/chat", {"message": q}).json


HR = "hr@test.local"
MGR = "manager@test.local"
EMP = "esha@test.local"


@pytest.mark.parametrize("email,q,must,must_not", [
    (HR, "tu mere id se kya kya kr skti hai ?", ["Hana HR", "HR admin", "sab permissions"], ["helpdesk ticket banayein"]),
    (HR, "What all things can you do for me?", ["HR admin", "headcount", "across the company"], []),
    (HR, "kitne log present hai aaj ?", ["present"], ["ticket", "nahi pata"]),
    (HR, "total employees kitne hai", ["Company me", "Engineering"], []),
    (HR, "What's waiting for HR right now?", ["helpdesk tickets", "expense claims"], []),
    (HR, "mera role kya hai", ["HR admin"], []),
    (MGR, "What can you do for me?", ["Manager", "approve", "in your team"], ["headcount by department"]),
    (MGR, "aaj team me kaun absent hai", ["Team"], []),
    (MGR, "meri team me kaun kaun hai", ["aapko report karte hain", "Esha Employee", "Jaya Joiner 2027-07-10 ko join"], ["Dev Gone"]),
    (MGR, "total company headcount kitna hai", ["HR ke liye"], []),
    (MGR, "Can I approve leave for someone outside my team?", ["No."], []),
    (MGR, "pending approvals dikhao", ["approval"], ["ticket"]),
    (EMP, "tu mere id se kya kya kr skti hai ?", ["Employee", "sirf aapke apne records"], ["across the company"]),
    (EMP, "kitne log present hai aaj ?", ["managers aur HR"], []),
    (EMP, "total employees kitne hai", ["HR ke liye"], ["Engineering 1"]),
    (EMP, "meri kitni chutti bachi hai", ["Casual"], []),
    (EMP, "mera manager kaun hai", ["Manny Manager"], []),
    (EMP, "can I see Rahul's salary?", ["No."], []),
    (EMP, "approve #1", ["don't approve"], []),
    (EMP, "kaisi ho tara", ["badhiya"], ["samajh nahi"]),
])
def test_role_questions(client, email, q, must, must_not):
    login(client, email)
    reply = ask(client, q)["reply"]
    for m in must:
        assert m in reply, (q, reply)
    for m in must_not:
        assert m not in reply, (q, reply)


def test_what_can_you_do_never_navigates(client):
    login(client, EMP)
    out = ask(client, "what all things can you do")
    assert not out.get("go") and not out.get("confirm")


def test_open_only_when_asked(client):
    login(client, MGR)
    assert ask(client, "open approvals").get("go")
    assert not ask(client, "pending approvals dikhao").get("go")


def test_language_follows_the_user(client):
    login(client, MGR)
    assert ask(client, "How many leaves do I have left?")["reply"].startswith("Your leave")
    assert ask(client, "meri kitni chutti bachi hai")["reply"].startswith("Aapki leave")


def test_employee_cannot_see_company_attendance_names(client):
    login(client, EMP)
    reply = ask(client, "who is absent today")["reply"]
    assert "Omar" not in reply and "Manny" not in reply


def test_policy_answer_quotes_the_document(client):
    login(client, EMP)
    out = ask(client, "How do I complain about harassment?")
    assert out.get("cite") and "Internal Committee" in out["reply"]


def test_ai_gets_role_facts_and_history(client, monkeypatch):
    from hrms.ai import llm
    seen = {}

    def fake(system, user_msg, *a, **k):
        seen["system"], seen["user"] = system, user_msg
        return {"reply": "Sure", "action": "open_page", "fields": {"page": "leave"}, "source": "", "quote": ""}
    monkeypatch.setattr(llm, "enabled", lambda: True)
    monkeypatch.setattr(llm, "call_json", fake)
    login(client, MGR)
    out = client.post("/api/buddy/chat", {"message": "tell me something nice about leave planning",
                                          "history": [{"who": "me", "text": "hello"}, {"who": "bot", "text": "hi there"}]}).json
    assert "Manny Manager" in seen["system"] and "Manager" in seen["system"]
    assert "report to you" in seen["system"] or "Approvals" in seen["system"] or "approve" in seen["system"]
    assert "Person: hello" in seen["user"] and "Tara: hi there" in seen["user"]
    assert not out.get("go")          # not asked to open, so it only offers the link
