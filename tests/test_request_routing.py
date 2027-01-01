"""Every kind of request reaches someone who can decide it, nobody decides their own, and the person who
sent it sees the decision. Also the awkward cases: the only HR admin, a deactivated manager, a delegate on
leave, and HR marking attendance on any day."""
import pytest

from hrms import access, approvals, attendance, claims, employees, leave, workplace
from hrms.db import connect
from hrms.errors import PermissionDenied, ValidationError

from .conftest import PASSWORD

TODAY = __import__("datetime").date(2027, 3, 10)      # a Wednesday, as HRMS_TODAY in conftest


@pytest.fixture
def db(app):
    conn = connect(app.config["DATABASE"])
    yield conn
    conn.close()


def who(db, email):
    return db.execute("SELECT * FROM employees WHERE email = ?", (email,)).fetchone()


def send_all(db, u):
    """One request of every kind from u. Returns {kind: id}."""
    ids = {}
    ids["leave"] = leave.apply(db, u, {"leave_type": "sick", "start_date": "2027-03-11", "end_date": "2027-03-11"}, TODAY)
    ids["wfh"] = workplace.wfh_apply(db, u, {"date": "2027-03-12", "reason": "plumber at home"}, TODAY)
    ids["fix"] = attendance.regularise_apply(db, u, {"date": "2027-03-09", "status": "present", "check_in": "09:30",
                                                     "check_out": "18:00", "reason": "forgot to clock in"}, TODAY)
    ids["comp_off"] = attendance.comp_off_earn(db, u, {"date": "2027-03-06", "reason": "release weekend work"}, TODAY)
    ids["claim"] = claims.claim(db, u, {"category": "Travel", "amount": "400", "spent_on": "2027-03-08",
                                        "description": "cab to the client office"}, TODAY)
    return ids


def pending_for(db, viewer):
    return {
        "leave": {r["id"] for r in leave.list_for(db, viewer, "team", "pending")},
        "wfh": {r["id"] for r in workplace.wfh_list(db, viewer, "team", "pending")},
        "fix": {r["id"] for r in attendance.regularise_list(db, viewer, "team", "pending")},
        "comp_off": {r["id"] for r in attendance.comp_off_list(db, viewer, "team", "pending")},
        "claim": {r["id"] for r in claims.list_claims(db, viewer, "team", "pending")},
    }


def decide(db, user, kind, rid, yes=True):
    if kind == "leave":
        leave.decide(db, user, rid, yes, "" if yes else "no")
    elif kind == "wfh":
        workplace.wfh_decide(db, user, rid, yes)
    elif kind == "fix":
        attendance.regularise_decide(db, user, rid, yes, "" if yes else "no")
    elif kind == "comp_off":
        attendance.comp_off_decide(db, user, rid, yes, "earn")
    elif kind == "claim":
        claims.decide(db, user, rid, yes, "" if yes else "no")


STATUS = {"leave": ("leave_requests", "status"), "wfh": ("wfh_requests", "status"), "fix": ("regularisations", "request_status"),
          "comp_off": ("comp_offs", "status"), "claim": ("expense_claims", "status")}


def status_of(db, kind, rid):
    t, c = STATUS[kind]
    return db.execute(f"SELECT {c} FROM {t} WHERE id = ?", (rid,)).fetchone()[0]


KINDS = list(STATUS)


def test_employee_requests_reach_manager_and_hr_not_others(db):
    esha, manny, hana, omar = (who(db, e) for e in ("esha@test.local", "manager@test.local", "hr@test.local", "omar@test.local"))
    ids = send_all(db, esha)
    for viewer in (manny, hana):
        seen = pending_for(db, viewer)
        for k in KINDS:
            assert ids[k] in seen[k], (viewer["name"], k)
    seen = pending_for(db, omar)
    assert not any(seen.values())
    for k in KINDS:
        with pytest.raises(PermissionDenied):
            decide(db, omar, k, ids[k])
        with pytest.raises(PermissionDenied):
            decide(db, esha, k, ids[k])           # not her own
    for k in KINDS:
        decide(db, manny, k, ids[k])
        assert status_of(db, k, ids[k]) == "approved", k
    mine = {r["id"]: r["status"] for r in leave.list_for(db, esha, "mine")}
    assert mine[ids["leave"]] == "approved"


def test_manager_requests_go_to_hr_and_manager_cannot_self_approve(db):
    manny, hana = who(db, "manager@test.local"), who(db, "hr@test.local")
    ids = send_all(db, manny)
    seen = pending_for(db, hana)
    for k in KINDS:
        assert ids[k] in seen[k], k
        with pytest.raises(PermissionDenied):
            decide(db, manny, k, ids[k])
    assert not any(pending_for(db, manny).values())       # his own requests never show as his to decide


def test_only_hr_admin_with_no_manager_is_not_stuck(db):
    hana = who(db, "hr@test.local")
    assert approvals.deciders(db, hana) == []
    ids = send_all(db, hana)
    for k in KINDS:
        assert status_of(db, k, ids[k]) == "approved", k
    row = db.execute("SELECT decision_note FROM leave_requests WHERE id = ?", (ids["leave"],)).fetchone()
    assert "automatically" in row["decision_note"]
    # but she still can't decide anything of hers by hand
    rid = leave.apply(db, who(db, "esha@test.local"), {"leave_type": "sick", "start_date": "2027-03-15", "end_date": "2027-03-15"}, TODAY)
    with pytest.raises(PermissionDenied):
        leave.decide(db, who(db, "esha@test.local"), rid, True)


def test_second_hr_admin_decides_the_first_ones_requests(db, client):
    hana = who(db, "hr@test.local")
    nid = employees.create(db, hana, {"name": "Hiro HR", "email": "hiro@test.local", "join_date": "2024-01-01",
                                      "role": "hr_admin", "department": "HR"}, PASSWORD)
    hiro = employees.get(db, nid)
    ids = send_all(db, hana)
    for k in KINDS:
        assert status_of(db, k, ids[k]) == "pending", k
        assert ids[k] in pending_for(db, hiro)[k]
        with pytest.raises(PermissionDenied):
            decide(db, hana, k, ids[k])
        decide(db, hiro, k, ids[k])
        assert status_of(db, k, ids[k]) == "approved"


def test_deactivated_manager_team_goes_to_hr_and_the_route_says_so(db):
    hana, esha, manny = who(db, "hr@test.local"), who(db, "esha@test.local"), who(db, "manager@test.local")
    db.execute("UPDATE employees SET is_active = 0 WHERE id = ?", (manny["id"],))       # as if left without a handover
    db.commit()
    r = approvals.route(db, esha, TODAY)
    assert "deactivated" in r["text"] and "Hana HR" in r["text"]
    rid = leave.apply(db, esha, {"leave_type": "sick", "start_date": "2027-03-11", "end_date": "2027-03-11"}, TODAY)
    assert rid in {x["id"] for x in leave.list_for(db, hana, "team", "pending")}


def test_deactivating_someone_closes_all_their_pending_requests(db):
    hana, omar = who(db, "hr@test.local"), who(db, "omar@test.local")
    ids = send_all(db, omar)
    employees.deactivate(db, hana, omar["id"])
    for k in KINDS:
        assert status_of(db, k, ids[k]) == "cancelled", k


def test_delegate_on_leave_still_leaves_manager_and_hr(db):
    hana, manny, esha = who(db, "hr@test.local"), who(db, "manager@test.local"), who(db, "esha@test.local")
    jaya_like = employees.create(db, hana, {"name": "Dara Delegate", "email": "dara@test.local", "join_date": "2023-01-01",
                                            "manager_id": manny["id"], "department": "Engineering"}, PASSWORD)
    db.execute("""INSERT INTO permission_grants (employee_id, perm, effect, scope, on_behalf_of, granted_by)
                  VALUES (?, 'approve_requests', 'grant', 'team', ?, ?)""", (jaya_like, manny["id"], manny["id"]))
    db.commit()
    dara = employees.get(db, jaya_like)
    lid = leave.apply(db, dara, {"leave_type": "sick", "start_date": "2027-03-10", "end_date": "2027-03-12"}, TODAY)
    leave.decide(db, manny, lid, True)
    names = {p["name"] for p in approvals.deciders(db, esha)}
    assert {"Manny Manager", "Hana HR", "Dara Delegate"} <= names
    assert "on leave today" in approvals.route(db, esha, TODAY)["text"]


def test_fix_requests_one_pending_per_day_and_monthly_limit(db):
    esha = who(db, "esha@test.local")
    attendance.regularise_apply(db, esha, {"date": "2027-03-09", "status": "present", "check_in": "09:30",
                                           "check_out": "18:00", "reason": "forgot to clock in"}, TODAY)
    with pytest.raises(ValidationError, match="already have a pending fix"):
        attendance.regularise_apply(db, esha, {"date": "2027-03-09", "status": "present", "check_in": "10:00",
                                               "check_out": "18:00", "reason": "forgot again"}, TODAY)
    for d in ("2027-03-01", "2027-03-02", "2027-03-03", "2027-03-04"):
        attendance.regularise_apply(db, esha, {"date": d, "status": "present", "check_in": "09:30",
                                               "check_out": "18:00", "reason": "card reader broken"}, TODAY)
    with pytest.raises(ValidationError, match="used all"):
        attendance.regularise_apply(db, esha, {"date": "2027-03-05", "status": "present", "check_in": "09:30",
                                               "check_out": "18:00", "reason": "card reader broken"}, TODAY)


def test_hr_marks_weekend_work_and_wfh_on_any_day(db):
    hana, esha, manny = who(db, "hr@test.local"), who(db, "esha@test.local"), who(db, "manager@test.local")
    # Saturday: HR records that Esha worked, she gets a comp off
    attendance.mark(db, hana, esha["id"], "2027-03-06", "present", TODAY)
    assert db.execute("SELECT status FROM attendance WHERE employee_id = ? AND date = '2027-03-06'", (esha["id"],)).fetchone()[0] == "present"
    assert attendance.comp_off_available(db, esha["id"], TODAY)
    # nobody is "absent" on a day off
    with pytest.raises(ValidationError, match="day off"):
        attendance.mark(db, hana, esha["id"], "2027-03-07", "absent", TODAY)
    # a manager can mark their team as working from home
    attendance.mark(db, manny, esha["id"], "2027-03-09", "wfh", TODAY)
    assert db.execute("SELECT status FROM wfh_requests WHERE employee_id = ? AND date = '2027-03-09'", (esha["id"],)).fetchone()[0] == "approved"
    view = attendance.month_view(db, hana, esha["id"], 2027, 3, TODAY)
    days = {d["date"]: d for d in view["days"]}
    assert days["2027-03-06"]["label"].startswith("Worked") and days["2027-03-09"]["label"] == "Present (WFH)"
    # an employee can't mark a weekend or WFH for themselves
    with pytest.raises((ValidationError, PermissionDenied)):
        attendance.mark(db, esha, esha["id"], "2027-03-10", "wfh", TODAY)


def test_attendance_page_lets_hr_mark_on_a_weekend(app, monkeypatch):
    from .test_flows import Browser
    monkeypatch.setenv("HRMS_TODAY", "2027-03-13")       # a Saturday
    b = Browser(app)
    b.login("hr@test.local")
    html = b.get("/attendance")
    assert "day off (Weekend)" in html and "Worked from home" in html and "Save attendance" in html
    conn = connect(app.config["DATABASE"])
    esha = who(conn, "esha@test.local")
    html = b.post("/attendance/mark", {"date": "2027-03-13", f"status_{esha['id']}": "present"}, page="/attendance")
    assert "Saved attendance for 1 person" in html
    assert attendance.comp_off_available(conn, esha["id"])


def test_request_pages_say_where_it_goes(app):
    from .test_flows import Browser
    b = Browser(app)
    b.login("esha@test.local")
    for page in ("/leave", "/wfh", "/attendance/fix", "/attendance/comp-off", "/expenses"):
        assert "Manny Manager (your manager)" in b.get(page), page
    h = Browser(app)
    h.login("hr@test.local")
    assert "approved automatically" in h.get("/leave")
