"""The extras around the required modules: work from home, helpdesk tickets, payslips,
resignation, wishes and announcements, plus the AI helpdesk draft with a fake LLM.
Today is fixed at Wednesday 2027-03-10 (conftest)."""
import json
from datetime import date

import pytest

from hrms import payroll, workplace
from hrms.db import get_db
from hrms.errors import PermissionDenied, ValidationError

from .test_flows import Browser

TODAY = date(2027, 3, 10)


def user(app, email):
    with app.app_context():
        return dict(get_db().execute("SELECT * FROM employees WHERE email = ?", (email,)).fetchone())


def run(app, fn, *a):
    with app.app_context():
        return fn(get_db(), *a)


# ----------------------------------------------------------------- work from home
def test_wfh_limit_is_two_days_a_week(app):
    esha = user(app, "esha@test.local")
    run(app, workplace.wfh_apply, esha, {"date": "2027-03-11"}, TODAY)
    run(app, workplace.wfh_apply, esha, {"date": "2027-03-12"}, TODAY)
    with pytest.raises(ValidationError, match="limit is 2"):
        run(app, workplace.wfh_apply, esha, {"date": "2027-03-09"}, TODAY)
    # next week is a fresh week
    run(app, workplace.wfh_apply, esha, {"date": "2027-03-15"}, TODAY)


def test_wfh_half_days_count_as_half(app):
    esha = user(app, "esha@test.local")
    run(app, workplace.wfh_apply, esha, {"date": "2027-03-11"}, TODAY)
    run(app, workplace.wfh_apply, esha, {"date": "2027-03-12", "half": "first"}, TODAY)
    run(app, workplace.wfh_apply, esha, {"date": "2027-03-09", "half": "second"}, TODAY)   # 2 in all now
    with pytest.raises(ValidationError, match="limit is 2"):
        run(app, workplace.wfh_apply, esha, {"date": "2027-03-10", "half": "first"}, TODAY)
    with pytest.raises(ValidationError, match="half"):
        run(app, workplace.wfh_apply, esha, {"date": "2027-03-16", "half": "evening"}, TODAY)


def test_wfh_refuses_weekends_holidays_duplicates_and_leave_days(app):
    esha = user(app, "esha@test.local")
    for day, msg in [("2027-03-13", "weekend"), ("2027-03-22", "holiday")]:
        with pytest.raises(ValidationError, match=msg):
            run(app, workplace.wfh_apply, esha, {"date": day}, TODAY)
    run(app, workplace.wfh_apply, esha, {"date": "2027-03-17"}, TODAY)
    with pytest.raises(ValidationError, match="already have"):
        run(app, workplace.wfh_apply, esha, {"date": "2027-03-17"}, TODAY)
    from hrms import leave
    run(app, leave.apply, esha, {"leave_type": "casual", "start_date": "2027-03-18", "end_date": "2027-03-18"}, TODAY)
    with pytest.raises(ValidationError, match="leave on that day"):
        run(app, workplace.wfh_apply, esha, {"date": "2027-03-18"}, TODAY)


def test_wfh_first_month_is_in_the_office(app):
    jaya = user(app, "jaya@test.local")
    with pytest.raises(ValidationError, match="first month"):
        run(app, workplace.wfh_apply, jaya, {"date": "2027-07-20"}, TODAY)


def test_wfh_only_the_manager_or_hr_decides(app):
    esha, omar, mgr = (user(app, e) for e in ("esha@test.local", "omar@test.local", "manager@test.local"))
    rid = run(app, workplace.wfh_apply, esha, {"date": "2027-03-11"}, TODAY)
    with pytest.raises(PermissionDenied):
        run(app, workplace.wfh_decide, omar, rid, True)
    with pytest.raises(PermissionDenied):
        run(app, workplace.wfh_decide, esha, rid, True)
    run(app, workplace.wfh_decide, mgr, rid, True)
    with app.app_context():
        assert get_db().execute("SELECT status FROM wfh_requests WHERE id = ?", (rid,)).fetchone()[0] == "approved"


# ----------------------------------------------------------------- helpdesk
def test_tickets_are_private_to_the_owner_and_hr(app):
    esha, mgr, hr = (user(app, e) for e in ("esha@test.local", "manager@test.local", "hr@test.local"))
    tid = run(app, workplace.ticket_create, esha, {"category": "Workplace complaint", "subject": "Noise",
                                                    "description": "The floor is very loud."})
    with pytest.raises(PermissionDenied):
        run(app, workplace.ticket_get, mgr, tid)          # even her own manager can't read it
    assert run(app, workplace.ticket_get, hr, tid)["subject"] == "Noise"
    assert [t["id"] for t in run(app, workplace.ticket_list, mgr)] == []
    with pytest.raises(PermissionDenied):
        run(app, workplace.ticket_set_status, esha, tid, "resolved")
    run(app, workplace.ticket_set_status, hr, tid, "resolved")
    with pytest.raises(ValidationError, match="resolved"):
        run(app, workplace.ticket_comment, esha, tid, "one more thing")


def test_harassment_tickets_are_always_confidential(app):
    esha = user(app, "esha@test.local")
    tid = run(app, workplace.ticket_create, esha, {"category": "Harassment (confidential)", "subject": "x", "description": "y"})
    assert run(app, workplace.ticket_get, esha, tid)["confidential"] == 1


# ----------------------------------------------------------------- payslips
def test_payslip_numbers_add_up(app):
    esha = user(app, "esha@test.local")
    s = run(app, payroll.payslip, esha, esha["id"], 2027, 2, TODAY)
    assert s["gross"] == 150000                          # 18,00,000 / 12
    assert dict(s["earnings"])["Basic"] == 75000
    assert dict(s["deductions"])["Provident fund (12% of basic)"] == 1800   # capped
    assert s["net"] == s["gross"] - s["total_deductions"]
    assert payroll.annual_tax(1200000 + 75000) == 0      # rebate up to 12 lakh taxable


def test_payslips_are_private_and_only_for_finished_months(app):
    esha, mgr, hr = (user(app, e) for e in ("esha@test.local", "manager@test.local", "hr@test.local"))
    with pytest.raises(PermissionDenied):
        run(app, payroll.payslip, mgr, esha["id"], 2027, 2, TODAY)
    run(app, payroll.payslip, hr, esha["id"], 2027, 2, TODAY)
    from hrms.errors import NotFound
    with pytest.raises(NotFound):
        run(app, payroll.payslip, esha, esha["id"], 2027, 3, TODAY)   # March isn't over


def test_absent_days_become_loss_of_pay(app):
    esha, hr = user(app, "esha@test.local"), user(app, "hr@test.local")
    from hrms import attendance
    run(app, attendance.mark, hr, esha["id"], "2027-02-10", "absent", TODAY)
    s = run(app, payroll.payslip, esha, esha["id"], 2027, 2, TODAY)
    assert s["lop_days"] == 1 and any(k.startswith("Loss of pay") for k, _ in s["deductions"])


# ----------------------------------------------------------------- resignation
def test_notice_is_shorter_during_probation():
    assert workplace.notice_for({"join_date": "2027-01-20"}, TODAY) == 15
    assert workplace.notice_for({"join_date": "2022-05-01"}, TODAY) == 60


def test_resignation_flow(app):
    esha, mgr = user(app, "esha@test.local"), user(app, "manager@test.local")
    with pytest.raises(ValidationError, match="Tick the box"):
        run(app, workplace.resign, esha, {"reason": "x"}, TODAY)
    rid = run(app, workplace.resign, esha, {"reason": "Moving", "confirm": "1"}, TODAY)
    with pytest.raises(ValidationError, match="already have"):
        run(app, workplace.resign, esha, {"confirm": "1"}, TODAY)
    cur = run(app, workplace.resignation_current, esha["id"])
    assert cur["last_working_day"] == "2027-05-09"      # 60 days
    with pytest.raises(PermissionDenied):
        run(app, workplace.resignation_decide, esha, rid, True)
    run(app, workplace.resignation_decide, mgr, rid, True)
    with pytest.raises(ValidationError):
        run(app, workplace.resignation_withdraw, esha, rid)


# ----------------------------------------------------------------- wishes, announcements
def test_wishes_only_for_celebrations_this_week(app):
    esha, omar, mgr = (user(app, e) for e in ("esha@test.local", "omar@test.local", "manager@test.local"))
    assert run(app, workplace.wish, omar, esha["id"], "birthday", TODAY) == "Esha"    # 13 March
    assert run(app, workplace.wish, omar, mgr["id"], "anniversary", TODAY) == "Manny"  # joined 12 March 2020
    with pytest.raises(ValidationError, match="no birthday"):
        run(app, workplace.wish, esha, omar["id"], "birthday", TODAY)
    assert [w["name"] for w in run(app, workplace.wishes_for, esha, TODAY)] == ["Omar Other"]


def test_only_hr_posts_announcements(app):
    esha, hr = user(app, "esha@test.local"), user(app, "hr@test.local")
    with pytest.raises(PermissionDenied):
        run(app, workplace.announce, esha, {"title": "Hi", "body": "All"}, TODAY)
    run(app, workplace.announce, hr, {"title": "Hi", "body": "All"}, TODAY)
    assert run(app, workplace.announcements)[0]["title"] == "Hi"


# ----------------------------------------------------------------- AI helpdesk draft
def test_helpdesk_draft_only_prefills_and_cleans_dates(app, monkeypatch):
    from hrms.ai import helpdesk, llm
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-real")
    monkeypatch.setattr(llm, "call_json", lambda *a, **k: {
        "kind": "leave", "leave_type": "holiday", "start_date": "2027-03-19", "end_date": "2027-03-18",
        "category": "", "subject": "", "details": "Fever", "reply": "I drafted sick leave."})
    d = helpdesk.draft_request("fever, need friday off", TODAY)
    assert d["leave_type"] == "casual"                 # unknown type falls back
    assert d["end_date"] == d["start_date"] == "2027-03-19"
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM leave_requests").fetchone()[0] == 0   # nothing was filed


def test_payslip_explanation_flags_numbers_not_on_the_slip(monkeypatch):
    from hrms.ai import helpdesk, llm
    monkeypatch.setattr(llm, "call_json", lambda *a, **k: {"explanation": "Your gross is 150000 and a bonus of 9999 was paid."})
    slip = {"month_name": "February", "year": 2027, "earnings": [("Basic", 75000)], "deductions": [("PF", 1800)],
            "gross": 150000, "total_deductions": 1800, "net": 148200, "working_days": 20, "annual_ctc": 1800000}
    assert helpdesk.explain_payslip(slip)["unchecked_numbers"] == [9999]


def test_ai_pages_work_with_ai_switched_off(app):
    b = Browser(app)
    b.login("esha@test.local")
    assert "AI is switched off" in b.get("/ask")


# ----------------------------------------------------------------- every page, every role
PAGES = ["/dashboard", "/leave", "/wfh", "/attendance", "/holidays", "/payslips", "/helpdesk", "/resignation",
         "/org", "/ask", "/assistant"]


@pytest.mark.parametrize("email", ["hr@test.local", "manager@test.local", "esha@test.local"])
def test_every_nav_page_opens_for_every_role(app, email):
    b = Browser(app)
    html = b.login(email)
    me = user(app, email)
    for url in PAGES + [f"/employees/{me['id']}", f"/attendance/{me['id']}"]:
        b.get(url)
    if email != "esha@test.local":
        for k in ("leave", "wfh", "resignation"):
            b.get(f"/leave/approvals?kind={k}")
    else:
        b.get("/leave/approvals", expect=403)
    assert "My profile" in html
