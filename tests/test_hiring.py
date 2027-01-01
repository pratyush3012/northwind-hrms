"""Recruitment (jobs, career site, job portals, referrals, AI shortlist) and the audit fixes:
salary privacy, no crashes on bad input, closed years, casual notice, doctor's notes, holidays.
Today is fixed at Wednesday 2027-03-10 (conftest)."""
import base64
from datetime import date

import pytest

from hrms import holidays, leave, recruitment
from hrms.db import get_db
from hrms.errors import PermissionDenied, ValidationError

from .conftest import emp_id
from .test_flows import Browser
from .test_workplace import run, user

TODAY = date(2027, 3, 10)
RESUME = ("Priya Das\npriya@mail.test\n6 years building web apps with Python and Flask.\n"
          "Designed PostgreSQL schemas and wrote SQL reports.\nLed a team of four engineers.\n")
JOB = {"title": "Backend Engineer", "department": "Engineering", "location": "Bengaluru",
       "employment_type": "Full time", "description": "Build our APIs and keep them fast.",
       "requirements": "3+ years building web apps with Python\nStrong SQL and PostgreSQL\nLed a team"}


def make_job(app, manager_email="manager@test.local", **extra):
    hr = user(app, "hr@test.local")
    data = {**JOB, "hiring_manager_id": user(app, manager_email)["id"] if manager_email else "", **extra}
    return run(app, recruitment.job_create, hr, data)


def applicant(app, job_id, email="priya@mail.test", text=RESUME, source="Career site", **kw):
    return run(app, recruitment.apply, job_id, {"name": "Priya Das", "email": email, "resume_text": text}, None, source, *kw.values())


# ----------------------------------------------------------------- who sees candidates
def test_only_hr_opens_jobs(app):
    with pytest.raises(PermissionDenied):
        run(app, recruitment.job_create, user(app, "manager@test.local"), JOB)


def test_employees_see_open_jobs_but_no_candidates(app, client):
    jid = make_job(app)
    applicant(app, jid)
    client.login("esha@test.local")
    jobs = client.get("/api/jobs").json["jobs"]
    assert [j["id"] for j in jobs] == [jid]
    assert jobs[0]["n_all"] is None                       # no candidate numbers for employees
    assert client.get(f"/api/jobs/{jid}/applicants").status_code == 403
    b = Browser(app); b.login("esha@test.local")
    page = b.get(f"/hiring/{jid}")
    assert "Refer a friend" in page and "Priya Das" not in page


def test_hiring_manager_sees_only_their_own_jobs(app, client):
    mine = make_job(app)
    other = make_job(app, manager_email=None, title="Sales Lead")
    aid = applicant(app, mine)
    bid = applicant(app, other, email="ravi@mail.test")
    client.login("manager@test.local")
    assert client.get(f"/api/jobs/{mine}/applicants").status_code == 200
    assert client.get(f"/api/jobs/{other}/applicants").status_code == 403
    b = Browser(app); b.login("manager@test.local")
    b.get(f"/candidates/{aid}")
    b.get(f"/candidates/{bid}", expect=403)
    b.get(f"/candidates/{aid}/resume", expect=404)          # came in as text, so no file


def test_manager_moves_are_limited_and_logged(app):
    jid = make_job(app)
    aid = applicant(app, jid)
    mgr, hr = user(app, "manager@test.local"), user(app, "hr@test.local")
    with pytest.raises(PermissionDenied):
        run(app, recruitment.move, mgr, aid, "interview")   # applied -> interview is HR's call
    run(app, recruitment.move, hr, aid, "shortlisted")
    run(app, recruitment.move, mgr, aid, "interview")
    with pytest.raises(PermissionDenied):
        run(app, recruitment.move, mgr, aid, "offer")       # offers are HR only
    run(app, recruitment.move, hr, aid, "offer")
    notes = run(app, recruitment.notes_for, aid)
    assert len(notes) == 3 and "Interview" in notes[1]["body"]


# ----------------------------------------------------------------- where applications come from
def test_career_site_apply_with_a_file(app):
    jid = make_job(app)
    b = Browser(app)
    page = b.get(f"/careers/{jid}")
    assert "Backend Engineer" in page
    from io import BytesIO
    r = b.c.post(f"/careers/{jid}", data={"csrf_token": b.token(page), "name": "Asha Rao", "email": "asha@mail.test",
                                          "resume": (BytesIO(RESUME.encode()), "asha.txt")},
                 content_type="multipart/form-data")
    assert r.status_code == 200 and "Thanks, Asha" in r.data.decode()
    with app.app_context():
        row = get_db().execute("SELECT * FROM applicants WHERE email = 'asha@mail.test'").fetchone()
        assert row["source"] == "Career site" and row["resume_file"] and "PostgreSQL" in row["resume_text"]


def test_career_site_refuses_bad_applications(app):
    jid = make_job(app)
    applicant(app, jid)
    with pytest.raises(ValidationError, match="already applied"):
        applicant(app, jid)
    with pytest.raises(ValidationError, match="current employee"):
        applicant(app, jid, email="esha@test.local")
    with pytest.raises(ValidationError, match="resume"):
        applicant(app, jid, email="x@mail.test", text="too short")
    with pytest.raises(ValidationError):
        run(app, recruitment.apply, jid, {"name": "X", "email": "x@mail.test"}, ("cv.exe", b"MZ" * 100), "Career site")
    with pytest.raises(ValidationError, match="2 MB"):
        run(app, recruitment.apply, jid, {"name": "X", "email": "x@mail.test"}, ("cv.txt", b"a" * (3 * 1024 * 1024)), "Career site")
    run(app, recruitment.job_set_status, user(app, "hr@test.local"), jid, "closed")
    with pytest.raises(ValidationError, match="isn't taking"):
        applicant(app, jid, email="late@mail.test")
    assert Browser(app).c.get(f"/careers/{jid}").status_code == 410


def test_career_site_honeypot_stores_nothing(app):
    jid = make_job(app)
    b = Browser(app)
    page = b.get(f"/careers/{jid}")
    b.c.post(f"/careers/{jid}", data={"csrf_token": b.token(page), "name": "Bot", "email": "bot@mail.test",
                                      "resume_text": RESUME, "website": "http://spam.test"})
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM applicants").fetchone()[0] == 0


def test_job_portal_intake_needs_the_token(app, monkeypatch):
    jid = make_job(app)
    c = app.test_client()
    body = {"job_id": jid, "name": "Kabir Sen", "email": "kabir@mail.test", "resume_text": RESUME}
    assert c.post("/api/intake/linkedin", json=body).status_code == 503          # switched off
    monkeypatch.setenv("INTAKE_TOKEN", "s3cret-test")
    assert c.post("/api/intake/linkedin", json=body).status_code == 401
    assert c.post("/api/intake/monster", json=body, headers={"X-Intake-Token": "s3cret-test"}).status_code == 404
    r = c.post("/api/intake/naukri", json=body, headers={"X-Intake-Token": "s3cret-test"})
    assert r.status_code == 201 and r.json["source"] == "Naukri"
    pdfless = {**body, "email": "k2@mail.test", "resume_text": None,
               "resume_base64": base64.b64encode(RESUME.encode()).decode(), "resume_filename": "k2.txt"}
    assert c.post("/api/intake/indeed", json=pdfless, headers={"X-Intake-Token": "s3cret-test"}).status_code == 201


def test_referrals_are_tracked_and_portal_sources_are_hr_only(app):
    jid = make_job(app)
    esha = user(app, "esha@test.local")
    run(app, recruitment.apply, jid, {"name": "Dia", "email": "dia@mail.test", "resume_text": RESUME}, None,
        "Referral", esha["id"], esha)
    assert [r["name"] for r in run(app, recruitment.my_referrals, esha)] == ["Dia"]
    with pytest.raises(PermissionDenied):
        run(app, recruitment.apply, jid, {"name": "Eli", "email": "eli@mail.test", "resume_text": RESUME}, None,
            "LinkedIn", None, esha)


# ----------------------------------------------------------------- shortlisting
def test_keyword_match_is_plain_code():
    reqs = ["3+ years building web apps with Python", "Strong SQL and PostgreSQL", "Kubernetes in production"]
    m = recruitment.keyword_match(reqs, RESUME)
    assert [r["met"] for r in m["rows"]] == [True, True, False] and m["met"] == 2


def test_ai_shortlist_suggests_but_never_moves(app, monkeypatch):
    from hrms.ai import llm, shortlist
    jid = make_job(app)
    good = applicant(app, jid)
    weak = applicant(app, jid, email="weak@mail.test", text="Sam\nI like cooking and long walks in the park.\n")
    hr = user(app, "hr@test.local")
    with pytest.raises(llm.AIDisabled):
        run(app, shortlist.shortlist_job, hr, jid)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-real")

    def fake(system, prompt, schema, **k):
        if "Flask" in prompt:
            return {"candidate_name": "Priya", "results": [
                {"requirement_number": 1, "verdict": "supported", "quote": "6 years building web apps with Python and Flask.", "reason": "6 years"},
                {"requirement_number": 2, "verdict": "supported", "quote": "Designed PostgreSQL schemas", "reason": "yes"},
                {"requirement_number": 3, "verdict": "supported", "quote": "Managed a team of forty", "reason": "made up"}]}
        return {"candidate_name": "Sam", "results": [{"requirement_number": i, "verdict": "not_supported", "quote": "", "reason": "no"} for i in (1, 2, 3)]}
    monkeypatch.setattr(llm, "call_json", fake)
    with pytest.raises(PermissionDenied):
        run(app, shortlist.shortlist_job, user(app, "manager@test.local"), jid)
    out = run(app, shortlist.shortlist_job, hr, jid)
    assert out == {"screened": 2, "errors": []}
    with app.app_context():
        rows = {r["id"]: r for r in get_db().execute("SELECT * FROM applicants")}
        ai = recruitment.ai_result(rows[good])
    assert ai["quotes_rejected"] == 1 and ai["rows"][2]["verdict"] == "not_supported"   # invented quote thrown out
    assert ai["score"] == pytest.approx(2 / 3, abs=0.01) and ai["suggestion"] == "Shortlist"
    assert shortlist.suggestion(rows[weak]["ai_score"]) == "Not a match"
    assert {r["stage"] for r in rows.values()} == {"applied"}                           # the AI moved nobody
    assert run(app, shortlist.accept_suggestions, hr, jid) == 1                          # HR's click does
    with app.app_context():
        assert get_db().execute("SELECT stage FROM applicants WHERE id = ?", (good,)).fetchone()[0] == "shortlisted"


# ----------------------------------------------------------------- audit fixes
def test_salary_and_birth_date_only_for_hr_and_self(client):
    esha = emp_id(client, "esha@test.local")
    client.login("hr@test.local")
    assert "annual_ctc" in client.get(f"/api/employees/{esha}").json["employee"]
    client.login("manager@test.local")
    e = client.get(f"/api/employees/{esha}").json["employee"]
    assert "annual_ctc" not in e and "birth_date" not in e
    others = [r for r in client.get("/api/employees").json["employees"] if r["email"] != "manager@test.local"]
    assert others and all("annual_ctc" not in r for r in others)   # their own row may show their own pay
    client.login("esha@test.local")
    assert "annual_ctc" in client.get(f"/api/employees/{esha}").json["employee"]


def test_bad_input_gives_a_clear_error_not_a_crash(app):
    b = Browser(app)
    b.login("hr@test.local")
    for url in ["/payslips?employee_id=abc", "/payslips?year=x&month=y", "/holidays?year=abc",
                "/leave/approvals?status=nonsense", "/hiring/999", "/candidates/999"]:
        r = b.c.get(url)
        assert r.status_code < 500, (url, r.status_code)


def test_leave_in_a_closed_year_is_refused(app):
    esha = user(app, "esha@test.local")
    with pytest.raises(ValidationError, match="2026 is closed"):
        run(app, leave.apply, esha, {"leave_type": "sick", "start_date": "2026-12-14", "end_date": "2026-12-14"}, TODAY)


def test_casual_leave_needs_three_working_days_notice(app):
    esha, hr = user(app, "esha@test.local"), user(app, "hr@test.local")
    assert run(app, leave.casual_earliest, TODAY) == date(2027, 3, 15)       # Thu, Fri, Mon
    with pytest.raises(ValidationError, match="notice"):
        run(app, leave.apply, esha, {"leave_type": "casual", "start_date": "2027-03-12"}, TODAY)
    run(app, leave.apply, esha, {"leave_type": "casual", "start_date": "2027-03-15"}, TODAY)
    run(app, leave.apply, esha, {"leave_type": "sick", "start_date": "2027-03-11"}, TODAY)    # sick needs none
    run(app, leave.apply, hr, {"leave_type": "casual", "start_date": "2027-03-12", "employee_id": esha["id"]}, TODAY)


def test_doctors_note_for_long_sick_leave(app):
    esha, omar, mgr = (user(app, e) for e in ("esha@test.local", "omar@test.local", "manager@test.local"))
    rid = run(app, leave.apply, esha, {"leave_type": "sick", "start_date": "2027-03-15", "end_date": "2027-03-17"}, TODAY)
    r = run(app, leave.get_request, rid)
    assert leave.needs_note(r) and not r["doctor_note"]
    with pytest.raises(ValidationError, match="PDF, JPG or PNG"):
        run(app, leave.attach_note, esha, rid, ("note.exe", b"x"))
    with pytest.raises(PermissionDenied):
        run(app, leave.attach_note, omar, rid, ("note.pdf", b"%PDF-1.4 note"))
    run(app, leave.attach_note, esha, rid, ("note.pdf", b"%PDF-1.4 note"))
    assert run(app, leave.note_path, mgr, rid).read_bytes() == b"%PDF-1.4 note"
    with pytest.raises(PermissionDenied):
        run(app, leave.note_path, omar, rid)


def test_hr_manages_holidays_for_any_year(app):
    hr, esha = user(app, "hr@test.local"), user(app, "esha@test.local")
    with pytest.raises(PermissionDenied):
        run(app, holidays.add, esha, {"date": "2028-01-26", "name": "Republic Day"})
    run(app, holidays.add, hr, {"date": "2028-01-26", "name": "Republic Day"})
    with pytest.raises(ValidationError):
        run(app, holidays.add, hr, {"date": "2028-01-26", "name": "Again"})
    assert [h["name"] for h in run(app, holidays.for_year, 2028)] == ["Republic Day"]
    run(app, holidays.remove, hr, "2028-01-26")
    assert run(app, holidays.for_year, 2028) == []


# ----------------------------------------------------------------- pages per role
@pytest.mark.parametrize("email", ["hr@test.local", "manager@test.local", "esha@test.local"])
def test_hiring_pages_render_for_every_role(app, email):
    jid = make_job(app)
    aid = applicant(app, jid)
    b = Browser(app)
    b.login(email)
    home = b.get("/dashboard")
    assert ("Ask HR</a>" in home) == (email != "hr@test.local")       # HR doesn't ask HR
    for url in ["/hiring", f"/hiring/{jid}", "/access", "/org", "/helpdesk"]:
        b.get(url)
    b.get(f"/candidates/{aid}", expect=200 if email != "esha@test.local" else 403)
    if email == "hr@test.local":
        assert "helpdesk" in b.c.get("/ask").headers["Location"]
        b.get("/hiring/new")
    assert "Backend Engineer" in Browser(app).get("/careers")          # public, no login
