"""Sign up, profile photos, the guided tour rule, and the fit and CTC check.
Today is fixed at Wednesday 2027-03-10 (conftest)."""
import json
import re
from io import BytesIO

import pytest

from hrms import accounts
from hrms.db import get_db
from hrms.errors import PermissionDenied, ValidationError

from .test_flows import Browser
from .test_hiring import RESUME, make_job, applicant
from .test_workplace import run, user

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
SIGNUP = {"name": "Nia New", "email": "nia@test.local", "password": "longpass1", "password2": "longpass1",
          "department": "Engineering", "designation": "Engineer"}


def signup(app, **over):
    b = Browser(app)
    page = b.get("/signup")
    r = b.c.post("/signup", data={"csrf_token": b.token(page), **SIGNUP, **over}, follow_redirects=True)
    return b, r


# ----------------------------------------------------------------- sign up
def test_signup_makes_an_employee_and_logs_in(app):
    b, r = signup(app, role="hr_admin")                 # a role in the form is ignored
    assert r.status_code == 200 and "Welcome to Northwind" in r.data.decode()
    nia = user(app, "nia@test.local")
    assert nia["role"] == "employee" and nia["self_signup"] == 1
    assert nia["manager_id"] == user(app, "hr@test.local")["id"] and nia["join_date"] == "2027-03-10"
    b.get("/leave/approvals", expect=403)                # no manager powers


def test_signup_checks(app):
    for over, msg in [({"email": "esha@test.local"}, "already an account"), ({"password": "short", "password2": "short"}, "8 characters"),
                      ({"password2": "different1"}, "don't match"), ({"department": "Space"}, "department"),
                      ({"email": "not-an-email"}, "doesn't look right")]:
        _, r = signup(app, **over)
        assert r.status_code == 400 and msg in r.data.decode().replace("&#39;", "'"), over
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM employees WHERE email = 'nia@test.local'").fetchone()[0] == 0


def test_signup_needs_the_form_token(app):
    r = app.test_client().post("/signup", data=SIGNUP)
    assert r.status_code == 400


# ----------------------------------------------------------------- photos
def test_photo_upload_rules(app):
    esha, omar, hr = (user(app, e) for e in ("esha@test.local", "omar@test.local", "hr@test.local"))
    with pytest.raises(ValidationError, match="JPG or PNG"):
        run(app, accounts.set_photo, esha, esha["id"], ("me.png", b"<svg onload=alert(1)>"))   # name lies, bytes don't
    with pytest.raises(ValidationError, match="2 MB"):
        run(app, accounts.set_photo, esha, esha["id"], ("me.png", PNG + b"\x00" * (3 * 1024 * 1024)))
    with pytest.raises(PermissionDenied):
        run(app, accounts.set_photo, omar, esha["id"], ("x.png", PNG))
    run(app, accounts.set_photo, esha, esha["id"], ("me.png", PNG))
    run(app, accounts.set_photo, hr, omar["id"], ("o.png", PNG))                              # HR may set anyone's
    with app.app_context():
        assert set(accounts.photo_map(get_db())) == {esha["id"], omar["id"]}


def test_photo_shows_in_pages_and_needs_login(app):
    esha = user(app, "esha@test.local")
    b = Browser(app); b.login("esha@test.local")
    page = b.get(f"/employees/{esha['id']}")
    r = b.c.post(f"/employees/{esha['id']}/photo", data={"csrf_token": b.token(page), "photo": (BytesIO(PNG), "me.png")},
                 content_type="multipart/form-data", follow_redirects=True)
    html = r.data.decode()
    assert "new photo is up" in html
    src = re.search(r'src="(/photos/%d\?v=[a-f0-9]+)"' % esha["id"], html).group(1)
    assert b.c.get(src).data == PNG
    assert app.test_client().get(src).status_code == 302                                      # logged out: to login
    assert "has-photo" in b.get("/org")


# ----------------------------------------------------------------- guided tour
def test_demo_accounts_remember_the_tour_per_browser(app):
    b = Browser(app); b.login("esha@test.local")
    html = b.get("/dashboard")
    assert 'data-tour-mode="device"' in html and 'data-tour-page="pages.dashboard"' in html
    assert "tour.js" in html


def test_own_accounts_remember_the_tour_on_the_server(app):
    b, _ = signup(app)
    html = b.get("/dashboard")
    assert 'data-tour-mode="account"' in html and "data-tour-seen='[]'" in html
    r = b.c.post("/api/tour/seen", json={"pages": ["pages.dashboard", "not a page; drop table", 5]})
    assert r.json["seen"] == ["pages.dashboard"]
    b2 = Browser(app)                                                  # another device, same account
    b2.c.post("/login", data={"email": "nia@test.local", "password": "longpass1", "csrf_token": b2.token(b2.get("/login"))})
    assert "data-tour-seen='[\"pages.dashboard\"]'" in b2.get("/dashboard")
    assert b2.c.post("/api/tour/reset", json={}).json["seen"] == []


# ----------------------------------------------------------------- fit and CTC check
def fake_talent(role="Engineer", quote="6 years building web apps with Python and Flask.", level="at"):
    def fake(system, prompt, schema, **k):
        return {"candidate_name": "Priya Das", "years_experience": 6, "experience_quote": quote, "fit": "strong",
                "summary": "Strong backend engineer.",
                "strengths": [{"point": "Python", "quote": quote}, {"point": "Made up", "quote": "Won a Nobel prize"}],
                "concerns": ["No cloud experience mentioned"],
                "roles": [{"role": role, "level": level, "reason": "Python web apps", "quote": quote},
                          {"role": "Chief Wizard", "level": "above", "reason": "x", "quote": quote}],
                "open_jobs": [{"job_id": 1, "reason": "Python and SQL"}, {"job_id": 999, "reason": "no such job"}]}
    return fake


def test_fit_check_is_hr_only_and_works_without_ai(app):
    make_job(app)
    b = Browser(app); b.login("manager@test.local")
    b.get("/talent", expect=403)
    b = Browser(app); b.login("hr@test.local")
    page = b.get("/talent")
    html = b.post("/talent", {"resume_text": RESUME * 2}, page="/talent")
    assert "AI is off" in html and "Keyword match with open jobs" in html and "Backend Engineer" in html


def test_fit_check_ctc_comes_from_company_pay_not_the_model(app, monkeypatch):
    from hrms.ai import llm, talent
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-real")
    make_job(app)
    monkeypatch.setattr(llm, "call_json", fake_talent())
    out = run(app, talent.assess, RESUME * 2)
    assert [r["role"] for r in out["roles"]] == ["Engineer"]               # invented title dropped
    eng = out["roles"][0]
    # active Engineers are paid 18,00,000 and 9,00,000, so the median is 13,50,000; "at" level is 95% to 108%
    assert eng["ctc"] == {"low": 1280000, "high": 1460000, "basis": 1350000}
    assert len(out["strengths"]) == 1 and [j["job_id"] for j in out["open_jobs"]] == [1]
    assert any("Chief Wizard" in d for d in out["dropped"])
    assert talent.lakh(1460000) == "14.6 L"


def test_fit_check_drops_roles_without_a_real_quote(app, monkeypatch):
    from hrms.ai import llm, talent
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-real")
    monkeypatch.setattr(llm, "call_json", fake_talent(quote="Ran a team of 300 at Google"))
    out = run(app, talent.assess, RESUME * 2)
    assert out["roles"] == [] and out["fit"] == "possible" and out["years"] is None


def test_fit_check_from_a_candidate_page(app, monkeypatch):
    from hrms.ai import llm
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-real")
    monkeypatch.setattr(llm, "call_json", fake_talent())
    jid = make_job(app)
    aid = applicant(app, jid, text=RESUME * 2)
    b = Browser(app); b.login("hr@test.local")
    assert "Fit and CTC check" in b.get(f"/candidates/{aid}")
    html = b.get(f"/talent?applicant_id={aid}")
    assert "Good fit for Northwind" in html and "₹12.8 L to ₹14.6 L" in html
