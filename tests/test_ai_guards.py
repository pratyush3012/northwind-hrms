"""The plain-code checks around the AI. The LLM is replaced by a fake here,
so these run without a key and without network."""
from hrms.ai import docs, policy, screening
from hrms.ai.policy import PolicyDoc, Section


def make_doc():
    return PolicyDoc(None, name="policy.pdf", sections=[
        Section("S1", "1 Working hours", 1, "Office hours are 9:30 am to 6:30 pm, Monday to Friday.\n"),
        Section("S2", "2 Sick leave", 2, "Employees get 8 days of sick leave a year.\nA doctor's note is needed for more than 2 days in a row.\n"),
    ])


def test_answer_with_a_real_quote_is_accepted():
    r = policy.check_answer(make_doc(), {"answerable": True, "answer": "You get 8 sick days a year.",
                                         "section_id": "S2", "quote": "Employees get 8 days of sick leave a year."})
    assert r["answered"] and r["section"]["title"] == "2 Sick leave"


def test_made_up_quote_becomes_i_dont_know():
    r = policy.check_answer(make_doc(), {"answerable": True, "answer": "You get 12 sick days.",
                                         "section_id": "S2", "quote": "Employees get 12 days of sick leave."})
    assert not r["answered"] and r["answer"] == "I don't know."


def test_wrong_section_is_corrected_when_quote_is_elsewhere():
    r = policy.check_answer(make_doc(), {"answerable": True, "answer": "9:30 to 6:30.",
                                         "section_id": "S2", "quote": "Office hours are 9:30 am to 6:30 pm"})
    assert r["answered"] and r["section"]["id"] == "S1"


def test_unanswerable_is_i_dont_know():
    r = policy.check_answer(make_doc(), {"answerable": False, "answer": "", "section_id": "", "quote": ""})
    assert r["answer"] == "I don't know."


def test_quote_matching_ignores_spacing_case_and_pdf_line_breaks():
    text = "A doctor's note is needed for more than 2\ndays in a row."
    assert docs.quote_found("a doctor’s note is needed for more than 2 days in a row", text)
    assert docs.quote_found("A doctor's note ... in a row.", text)
    assert not docs.quote_found("A doctor's note is never needed", text)


def test_section_splitting_finds_numbered_headings():
    pages = ["Northwind Labs Policy\n1. Working hours\nOffice hours are 9:30.\n2. Leave\n2.1 Sick leave\n8 days a year.\n"
             "1. Apply 3 days ahead.\n"]
    secs = policy.split_sections(pages)
    titles = [s.title for s in secs]
    assert "1 Working hours" in titles and "2.1 Sick leave" in titles
    assert not any("Apply 3 days" in t for t in titles)   # a list item, not a heading


def test_requirements_come_from_the_bullets_under_the_heading():
    jd = "About us\nWe build things.\nRequirements\n- 3+ years of Python\n- Experience with SQL\nBenefits\n- Free lunch\n"
    assert screening.extract_requirements(jd) == ["3+ years of Python", "Experience with SQL"]


def test_screening_rejects_quotes_not_in_the_resume():
    resume = "Priya Sharma\nBuilt REST APIs in Python for 4 years.\n"
    reqs = ["3+ years of Python", "Experience with Kubernetes"]
    raw = {"candidate_name": "Priya", "results": [
        {"requirement_number": 1, "verdict": "supported", "quote": "Built REST APIs in Python for 4 years.", "reason": ""},
        {"requirement_number": 2, "verdict": "supported", "quote": "Ran Kubernetes clusters at scale.", "reason": ""},
    ]}
    rows = screening.check_resume_result(raw, reqs, resume)
    assert rows[0]["verdict"] == "supported"
    assert rows[1]["verdict"] == "not_supported" and rows[1]["rejected_quote"]


def test_screening_fills_in_missing_requirements():
    rows = screening.check_resume_result({"results": []}, ["Python"], "text")
    assert rows[0]["verdict"] == "not_supported"


class _Block:
    def __init__(self, text):
        self.type, self.text = "text", text


class _Resp:
    def __init__(self, text, stop="end_turn"):
        self.content, self.stop_reason = [_Block(text)], stop


class _FakeClient:
    """Stands in for anthropic.Anthropic(): returns a canned JSON answer."""

    def __init__(self, text):
        self.text = text
        self.calls = []
        outer = self

        class _M:
            def create(self, **kw):
                outer.calls.append(kw)
                return _Resp(outer.text)

        class _B:
            messages = _M()

        self.beta, self.messages = _B(), _M()


def test_assistant_end_to_end_with_a_fake_llm(client, monkeypatch, tmp_path):
    import json
    from hrms.ai import llm
    seed = tmp_path / "seed"
    (seed / "policy.md").write_text("1. Sick leave\nEmployees get 8 days of sick leave a year.\n2. Travel\nBook trains in advance.\n")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-real")
    fake = _FakeClient(json.dumps({"answerable": True, "answer": "8 days a year.", "section_id": "S1",
                                   "quote": "Employees get 8 days of sick leave a year."}))
    monkeypatch.setattr(llm, "_client", lambda: fake)
    client.login("esha@test.local")
    r = client.post("/api/assistant/ask", {"question": "How many sick days do I get?"})
    assert r.status_code == 200 and r.json["answered"] and r.json["section"]["title"] == "1 Sick leave"
    sent = fake.calls[0]
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert "Employees get 8 days" in sent["messages"][0]["content"]
    # the same question again comes from the cache, with no second call
    client.post("/api/assistant/ask", {"question": "How many sick days do I get?"})
    assert len(fake.calls) == 1
