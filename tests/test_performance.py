"""Goals, reviews and HR reports. Today is 2027-03-10. Esha reports to Manny; Omar reports to Hana (HR)."""
from datetime import date

import pytest

from hrms import performance, reports
from hrms.db import connect
from hrms.errors import PermissionDenied, ValidationError

TODAY = date(2027, 3, 10)
CYCLE = {"name": "July to December 2026", "period_start": "2026-07-01", "period_end": "2026-12-31",
         "self_due": "2027-03-15", "manager_due": "2027-03-31"}


@pytest.fixture
def db(app):
    conn = connect(app.config["DATABASE"])
    yield conn, {r["email"].split("@")[0]: r for r in conn.execute("SELECT * FROM employees")}
    conn.close()


def test_goals_weights_add_up_to_100(db):
    conn, p = db
    with pytest.raises(PermissionDenied):
        performance.create_cycle(conn, p["esha"], CYCLE)
    cid = performance.create_cycle(conn, p["hr"], CYCLE)
    with pytest.raises(ValidationError, match="Close the open cycle"):
        performance.create_cycle(conn, p["hr"], CYCLE)
    esha = p["esha"]
    g1 = performance.add_goal(conn, esha, esha["id"], cid, {"title": "Ship billing", "weight": "60"})
    with pytest.raises(ValidationError, match="40 at most"):
        performance.add_goal(conn, esha, esha["id"], cid, {"title": "Too big", "weight": "50"})
    performance.add_goal(conn, p["manager"], esha["id"], cid, {"title": "Mentor a junior", "weight": "40"})
    with pytest.raises(PermissionDenied):
        performance.add_goal(conn, p["omar"], esha["id"], cid, {"title": "x", "weight": "5"})
    performance.update_goal(conn, esha, g1, {"progress": "50", "status": "on_track"})
    rows = performance.goals(conn, esha, esha["id"], cid)
    assert performance.goal_score(rows) == 30              # 60% weight at 50%, 40% weight at 0%
    performance.update_goal(conn, esha, g1, {"status": "done"})
    assert performance.goal_score(performance.goals(conn, esha, esha["id"], cid)) == 60


def test_review_order_and_who_decides(db):
    conn, p = db
    hr, esha, manny, omar = p["hr"], p["esha"], p["manager"], p["omar"]
    cid = performance.create_cycle(conn, hr, CYCLE)
    with pytest.raises(ValidationError, match="Wait for"):
        performance.manager_review(conn, manny, esha["id"], cid, {"rating": "4", "note": "Good"}, TODAY)
    performance.self_review(conn, esha, cid, {"rating": "5", "note": "Shipped billing and more"}, TODAY)
    with pytest.raises(PermissionDenied):
        performance.manager_review(conn, omar, esha["id"], cid, {"rating": "4", "note": "x"}, TODAY)
    with pytest.raises(PermissionDenied):
        performance.manager_review(conn, esha, esha["id"], cid, {"rating": "5", "note": "me"}, TODAY)
    with pytest.raises(ValidationError, match="manager review comes first"):
        performance.finalise(conn, hr, esha["id"], cid, {"rating": "4"}, TODAY)
    performance.manager_review(conn, manny, esha["id"], cid, {"rating": "4", "note": "Strong half"}, TODAY)
    with pytest.raises(ValidationError, match="locked"):
        performance.self_review(conn, esha, cid, {"rating": "5", "note": "edit"}, TODAY)
    with pytest.raises(PermissionDenied):
        performance.finalise(conn, manny, esha["id"], cid, {"rating": "4"}, TODAY)
    with pytest.raises(ValidationError, match="different"):
        performance.finalise(conn, hr, esha["id"], cid, {"rating": "3"}, TODAY)
    performance.finalise(conn, hr, esha["id"], cid, {"rating": "3", "note": "Calibrated with the team"}, TODAY)
    assert performance.review(conn, esha, esha["id"], cid)["final_rating"] == 3
    assert next(d for d in performance.distribution(conn, cid) if d["rating"] == 3)["n"] == 1
    # after the self review's due date the manager can go ahead without it
    performance.manager_review(conn, hr, omar["id"], cid, {"rating": "3", "note": "Fine"}, date(2027, 3, 20))
    with pytest.raises(ValidationError, match="still have no final rating"):
        performance.close_cycle(conn, hr, cid)


def test_reports_are_hr_only_and_csv(db):
    conn, p = db
    with pytest.raises(PermissionDenied):
        reports.build(conn, p["manager"], "headcount", TODAY)
    for name in reports.REPORTS:
        rep = reports.build(conn, p["hr"], name, TODAY)
        assert rep["title"] == reports.REPORTS[name]
        assert reports.to_csv(rep).startswith(reports.REPORTS[name])
    hc = reports.build(conn, p["hr"], "headcount", TODAY)
    assert hc["cards"][0][1] == conn.execute("SELECT COUNT(*) FROM employees WHERE is_active = 1 AND join_date <= ?",
                                             (TODAY.isoformat(),)).fetchone()[0]


def test_pages(client):
    client.login("hr@test.local")
    assert client.c.get("/reviews").status_code == 200
    for r in ("headcount", "leave", "attendance", "expenses", "ratings"):
        assert client.c.get(f"/reports?r={r}").status_code == 200
    csv = client.c.get("/reports?r=headcount&format=csv")
    assert csv.status_code == 200 and csv.mimetype == "text/csv"
    client.login("esha@test.local")
    assert client.c.get("/reviews").status_code == 200
    assert client.c.get("/reports", follow_redirects=False).status_code == 302
