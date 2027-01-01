"""Clock in and out, late marks, fix requests, HR and manager edits with a log, comp off and the register.
Today is Wednesday 2027-03-10 in every test."""
from tests.conftest import emp_id


def test_clock_in_late_and_short_day_is_half_day(client, monkeypatch):
    client.login("esha@test.local")
    monkeypatch.setenv("HRMS_NOW", "09:52")
    r = client.post("/api/attendance/clock-in")
    assert r.status_code == 200 and r.json["check_in"] == "09:52"
    assert client.post("/api/attendance/clock-in").status_code == 400      # only once a day
    monkeypatch.setenv("HRMS_NOW", "11:30")
    r = client.post("/api/attendance/clock-out")
    assert r.json["status"] == "half_day" and r.json["hours"] == 1.63
    eid = emp_id(client, "esha@test.local")
    client.login("esha@test.local")
    day = next(d for d in client.get(f"/api/employees/{eid}/attendance?month=2027-03").json["days"] if d["date"] == "2027-03-10")
    assert day["kind"] == "half_day" and day["late"] and day["check_in"] == "09:52"


def test_fix_request_flow_and_who_can_approve(client):
    esha = emp_id(client, "esha@test.local")
    client.login("esha@test.local")
    bad = client.post("/api/regularisations", {"date": "2027-03-13", "status": "present", "check_in": "09:30", "reason": "weekend"})
    assert bad.status_code == 400                                          # a weekend
    bad = client.post("/api/regularisations", {"date": "2027-03-11", "status": "present", "check_in": "09:30", "reason": "future day"})
    assert bad.status_code == 400                                          # hasn't happened yet
    bad = client.post("/api/regularisations", {"date": "2027-01-04", "status": "present", "check_in": "09:30", "reason": "too old"})
    assert bad.status_code == 400                                          # more than 30 days back
    r = client.post("/api/regularisations", {"date": "2027-03-08", "status": "present", "check_in": "09:30",
                                             "check_out": "18:30", "kind": "Forgot to clock in or out",
                                             "reason": "Was in the office, forgot to clock in"})
    assert r.status_code == 201
    rid = r.json["id"]
    assert client.post(f"/api/regularisations/{rid}/approve").status_code == 403   # not your own
    client.login("omar@test.local")
    assert client.post(f"/api/regularisations/{rid}/approve").status_code == 403   # not their manager
    client.login("manager@test.local")
    assert client.post(f"/api/regularisations/{rid}/reject", {"note": ""}).status_code == 400  # a reason is needed
    assert client.post(f"/api/regularisations/{rid}/approve").status_code == 200
    day = next(d for d in client.get(f"/api/employees/{esha}/attendance?month=2027-03").json["days"] if d["date"] == "2027-03-08")
    assert day["kind"] == "present" and day["source"] == "regularised" and day["check_out"] == "18:30"
    log = client.get(f"/api/employees/{esha}/attendance-log").json
    assert log[0]["source"] == "regularised" and log[0]["new_status"] == "present"


def test_hr_edits_any_day_with_a_reason_and_it_is_logged(client):
    esha = emp_id(client, "esha@test.local")
    omar = emp_id(client, "omar@test.local")
    client.login("hr@test.local")
    assert client.patch(f"/api/employees/{esha}/attendance/2027-03-09", {"status": "absent"}).status_code == 400  # no reason
    r = client.patch(f"/api/employees/{esha}/attendance/2027-03-09", {"status": "absent", "reason": "No show, confirmed"})
    assert r.status_code == 200 and r.json["changed"]
    r = client.patch(f"/api/employees/{esha}/attendance/2027-03-09",
                     {"status": "present", "check_in": "10:00", "check_out": "19:00", "reason": "Was at the client site"})
    log = client.get(f"/api/employees/{esha}/attendance-log").json
    assert [l["new_status"] for l in log[:2]] == ["present", "absent"] and log[0]["reason"] == "Was at the client site"
    assert client.patch(f"/api/employees/{esha}/attendance/2027-03-09",
                        {"status": "absent", "check_in": "10:00", "reason": "x"}).status_code == 400  # absent with times
    client.login("manager@test.local")
    assert client.patch(f"/api/employees/{omar}/attendance/2027-03-09", {"status": "present", "reason": "x"}).status_code == 403
    client.login("esha@test.local")
    assert client.patch(f"/api/employees/{esha}/attendance/2027-03-08", {"status": "present", "reason": "x"}).status_code == 403


def test_comp_off_earn_use_and_it_blocks_attendance(client, app):
    esha = emp_id(client, "esha@test.local")
    client.login("esha@test.local")
    page = client.c.get("/attendance/comp-off")
    assert page.status_code == 200
    from hrms import attendance
    from hrms.db import connect
    from datetime import date
    with app.app_context():
        conn = connect(app.config["DATABASE"])
        user = conn.execute("SELECT * FROM employees WHERE id = ?", (esha,)).fetchone()
        mgr = conn.execute("SELECT * FROM employees WHERE email = 'manager@test.local'").fetchone()
        today = date(2027, 3, 10)
        try:
            attendance.comp_off_earn(conn, user, {"date": "2027-03-09", "reason": "weekday work"}, today)
            assert False, "a weekday can't earn a comp off"
        except Exception as e:
            assert "weekend" in str(e.message)
        cid = attendance.comp_off_earn(conn, user, {"date": "2027-03-06", "reason": "Release support"}, today)
        attendance.comp_off_decide(conn, mgr, cid, True, "earn")
        assert len(attendance.comp_off_available(conn, esha, today)) == 1
        attendance.comp_off_use(conn, user, {"date": "2027-03-12"}, today)
        attendance.comp_off_decide(conn, mgr, cid, True, "use")
        v = attendance.month_view(conn, mgr, esha, 2027, 3, today)
        assert next(d for d in v["days"] if d["date"] == "2027-03-12")["kind"] == "comp_off"
        assert attendance.comp_off_available(conn, esha, today) == []
        conn.close()


def test_register_csv_for_hr_only(client):
    client.login("hr@test.local")
    r = client.get("/attendance/register?month=2027-03&format=csv")
    assert r.status_code == 200 and r.mimetype == "text/csv"
    lines = r.data.decode().splitlines()
    assert lines[0].startswith("Employee code,Name,Department,1,2,3") and "Hana HR" in r.data.decode()
    assert ",WO," in lines[1]                      # weekends are marked
    assert client.get("/api/attendance/register?month=2027-03").json["rows"]
    client.login("esha@test.local")
    assert client.get("/attendance/register").status_code == 403


def test_attendance_pages_render_for_every_role(client):
    for email in ("hr@test.local", "manager@test.local", "esha@test.local"):
        client.login(email)
        for url in ("/attendance", "/attendance/fix", "/attendance/comp-off"):
            assert client.c.get(url).status_code == 200, (email, url)
    client.login("hr@test.local")
    esha = emp_id(client, "esha@test.local")
    assert client.c.get(f"/attendance/{esha}/day?date=2027-03-09").status_code == 200
    assert client.c.get("/leave/approvals?kind=regularise").status_code == 200
    assert client.c.get("/leave/approvals?kind=compoff").status_code == 200
    assert client.c.get(f"/attendance/{esha}?month=2027-03").status_code == 200
