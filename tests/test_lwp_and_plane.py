"""Leave without pay for emergencies (same day, half day, no balance used) and the paper plane flow:
the person who asked sees the answer arrive once, on the next page after the decision, even after
logging in again."""
import re

from hrms import leave
from hrms.db import connect

from .test_flows import Browser


def who(conn, email):
    return conn.execute("SELECT * FROM employees WHERE email = ?", (email,)).fetchone()


def test_lwp_same_day_half_day_uses_no_balance(app, client):
    conn = connect(app.config["DATABASE"])
    esha = who(conn, "esha@test.local")
    before = leave.balances(conn, esha, esha["id"], __import__("datetime").date(2027, 3, 10))
    rid = leave.apply(conn, esha, {"leave_type": "lop", "start_date": "2027-03-10", "half": "first",
                                   "reason": "family emergency"}, __import__("datetime").date(2027, 3, 10))
    row = leave.get_request(conn, rid)
    assert row["days"] == 0.5 and row["status"] == "pending"
    after = leave.balances(conn, esha, esha["id"], __import__("datetime").date(2027, 3, 10))
    assert before["casual"]["available"] == after["casual"]["available"]
    assert before["sick"]["available"] == after["sick"]["available"]
    # casual leave today is still refused by the notice rule, and the message points to what works today
    import pytest
    from hrms.errors import ValidationError
    with pytest.raises(ValidationError, match="notice"):
        leave.apply(conn, esha, {"leave_type": "casual", "start_date": "2027-03-11"}, __import__("datetime").date(2027, 3, 10))


def test_manager_sees_unpaid_and_same_day_tags(app):
    emp, mgr = Browser(app), Browser(app)
    emp.login("esha@test.local")
    html = emp.get("/leave")
    assert "Leave without pay" in html and "same day ok" in html
    html = emp.post("/leave/apply", {"leave_type": "lop", "start_date": "2027-03-10", "end_date": "2027-03-10"}, page="/leave")
    assert "Leave request sent" in html and 'data-moment="sent"' in html and "Leave without pay request sent" in html
    conn = connect(app.config["DATABASE"])         # as if it was sent on that day (tests fix today at 10 March)
    conn.execute("UPDATE leave_requests SET created_at = '2027-03-10 04:30:00'"); conn.commit()
    mgr.login("manager@test.local")
    html = mgr.get("/leave/approvals")
    assert "Leave without pay" in html and ">Unpaid<" in html and ">Same day<" in html


def test_answer_arrives_once_even_after_logging_in_again(app):
    emp, mgr = Browser(app), Browser(app)
    emp.login("esha@test.local")
    emp.post("/leave/apply", {"leave_type": "lop", "start_date": "2027-03-10", "end_date": "2027-03-10"}, page="/leave")
    conn = connect(app.config["DATABASE"])
    rid = conn.execute("SELECT id FROM leave_requests ORDER BY id DESC LIMIT 1").fetchone()[0]
    mgr.login("manager@test.local")
    html = mgr.post(f"/leave/{rid}/approve", {}, page="/leave/approvals")
    assert 'data-moment="approved"' in html and "Leave without pay approved" in html      # the approver's plane
    emp2 = Browser(app)
    html = emp2.login("esha@test.local")
    assert 'data-moment="news"' in html and 'data-moment-label="Leave without pay approved"' in html
    html = emp2.get("/dashboard")
    assert 'data-moment="news"' not in html                                                  # only once
    emp3 = Browser(app)
    html = emp3.login("esha@test.local")
    assert 'data-moment="news"' not in html                                                  # not again after a new login


def test_a_no_comes_back_too(app):
    emp, mgr = Browser(app), Browser(app)
    emp.login("esha@test.local")
    emp.post("/wfh/apply", {"date": "2027-03-12", "reason": "plumber"}, page="/wfh")
    conn = connect(app.config["DATABASE"])
    rid = conn.execute("SELECT id FROM wfh_requests ORDER BY id DESC LIMIT 1").fetchone()[0]
    mgr.login("manager@test.local")
    html = mgr.post(f"/wfh/{rid}/reject", {}, page="/leave/approvals?kind=wfh")
    assert 'data-moment="rejected"' in html
    html = Browser(app).login("esha@test.local")
    assert 'data-moment="news_no"' in html and "Work from home not approved" in html


def test_register_marks_lwp(app):
    conn = connect(app.config["DATABASE"])
    esha, manny = who(conn, "esha@test.local"), who(conn, "manager@test.local")
    import datetime
    rid = leave.apply(conn, esha, {"leave_type": "lop", "start_date": "2027-03-09"}, datetime.date(2027, 3, 10))
    leave.decide(conn, manny, rid, True)
    from hrms import attendance
    reg = attendance.register(conn, manny, 2027, 3, datetime.date(2027, 3, 10))
    row = next(r for r in reg["rows"] if r["id"] == esha["id"])
    cell = next(c for c in row["cells"] if c["date"] == "2027-03-09")
    assert cell["code"] == "LWP" and "unpaid" in cell["title"]
