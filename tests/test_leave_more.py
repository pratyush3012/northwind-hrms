"""Half days, the extra leave types, HR adjustments and unpaid leave on the payslip.
Today is Wednesday 2027-03-10. Esha joined 2022-05-01 and reports to Manny."""
import sqlite3

from tests.conftest import emp_id


def test_half_day_casual_uses_half_a_day(client):
    client.login("esha@test.local")
    before = client.balance(emp_id(client, "esha@test.local"))["casual"]["available"]
    client.login("esha@test.local")
    r = client.apply("casual", "2027-03-17", half="first")
    assert r.status_code == 201, r.json
    esha = emp_id(client, "esha@test.local")
    client.login("esha@test.local")
    bal = client.balance(esha)["casual"]
    assert bal["pending"] == 0.5 and bal["available"] == before - 0.5
    assert client.apply("casual", "2027-03-18", "2027-03-19", half="first").status_code == 400   # half is one day
    assert client.apply("maternity", "2027-03-18", half="first").status_code == 400              # full days only


def test_extra_types_follow_their_rules(client):
    client.login("esha@test.local")
    r = client.apply("bereavement", "2027-03-15", "2027-03-18")             # 4 working days, cap is 3 a time
    assert r.status_code == 400 and "3 days at a time" in r.json["error"]
    assert client.apply("bereavement", "2027-03-15", "2027-03-17").status_code == 201
    r = client.apply("paternity", "2027-04-05", "2027-04-12")               # 6 working days, 5 a year
    assert r.status_code == 400 and "paternity" in r.json["error"].lower()
    assert client.apply("paternity", "2027-04-05", "2027-04-09").status_code == 201
    # maternity counts calendar days, weekends included
    r = client.apply("maternity", "2027-05-03", "2027-05-16")
    assert r.status_code == 201
    rows = client.get("/api/leave?scope=mine").json
    rows = rows["requests"] if isinstance(rows, dict) else rows
    mat = next(x for x in rows if x["leave_type"] == "maternity")
    assert mat["days"] == 14
    # loss of pay has no limit; sabbatical needs 3 years and HR to approve
    assert client.apply("lop", "2027-06-01", "2027-06-30").status_code == 201


def test_sabbatical_is_decided_by_hr_only_and_needs_service(client):
    client.login("jaya@test.local")                                          # joins 2027-07-10
    assert client.apply("sabbatical", "2027-08-02", "2027-08-20").status_code == 400
    client.login("esha@test.local")
    r = client.apply("sabbatical", "2027-08-02", "2027-09-30")
    assert r.status_code == 201
    rid = r.json["request"]["id"]
    client.login("manager@test.local")
    assert client.post(f"/api/leave/{rid}/approve").status_code == 403
    client.login("hr@test.local")
    assert client.post(f"/api/leave/{rid}/approve").status_code == 200


def test_optional_holiday_only_on_listed_dates(client, app):
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.execute("INSERT INTO holidays (date, name, optional) VALUES ('2027-04-14', 'Ambedkar Jayanti', 1)")
    conn.commit(); conn.close()
    client.login("esha@test.local")
    assert client.apply("optional", "2027-04-13").status_code == 400
    assert client.apply("optional", "2027-04-14").status_code == 201
    # an optional holiday is a normal working day for everyone else
    r = client.apply("casual", "2027-04-14")
    assert r.status_code == 400 and "overlap" in r.json["error"]


def test_hr_adds_and_takes_days_with_a_reason(client):
    esha = emp_id(client, "esha@test.local")
    client.login("hr@test.local")
    sick = client.balance(esha)["sick"]["available"]
    c = client.c
    # pages post forms with a CSRF token, so call the service the way the page does
    from hrms import leave
    from hrms.db import connect
    from datetime import date
    conn = connect(client.c.application.config["DATABASE"])
    hr = conn.execute("SELECT * FROM employees WHERE email = 'hr@test.local'").fetchone()
    mgr = conn.execute("SELECT * FROM employees WHERE email = 'manager@test.local'").fetchone()
    today = date(2027, 3, 10)
    leave.adjust(conn, hr, esha, {"leave_type": "sick", "days": "2", "reason": "Extra for surgery recovery"}, today)
    assert leave.balances(conn, hr, esha, today)["sick"]["available"] == sick + 2
    leave.adjust(conn, hr, esha, {"leave_type": "casual", "days": "1.5", "reason": "Comp off for launch weekend"}, today)
    import pytest
    from hrms.errors import PermissionDenied, ValidationError
    with pytest.raises(ValidationError):
        leave.adjust(conn, hr, esha, {"leave_type": "sick", "days": "2", "reason": ""}, today)
    with pytest.raises(ValidationError):
        leave.adjust(conn, hr, esha, {"leave_type": "sick", "days": "-99", "reason": "too much"}, today)
    with pytest.raises(PermissionDenied):
        leave.adjust(conn, mgr, esha, {"leave_type": "sick", "days": "1", "reason": "manager"}, today)
    assert len(leave.adjustment_log(conn, hr, esha)) == 2
    conn.close()
    client.login("hr@test.local")
    assert c.get(f"/employees/{esha}").status_code == 200


def test_unpaid_leave_is_cut_from_pay(client, app):
    esha = emp_id(client, "esha@test.local")
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.execute("""INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days, status)
                    VALUES (?, 'lop', '2027-02-08', '2027-02-09', 2, 'approved')""", (esha,))
    conn.commit(); conn.close()
    client.login("esha@test.local")
    page = client.c.get(f"/payslips?employee_id={esha}&year=2027&month=2")
    assert page.status_code == 200
    assert b"unpaid leave" in page.data


def test_old_database_is_upgraded(tmp_path, monkeypatch):
    """A database from before this change (two leave types only) keeps its rows and takes new types."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE employees (id INTEGER PRIMARY KEY AUTOINCREMENT, emp_code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
          email TEXT NOT NULL UNIQUE, phone TEXT, department TEXT, designation TEXT,
          role TEXT NOT NULL CHECK (role IN ('hr_admin', 'manager', 'employee')), manager_id INTEGER, join_date TEXT NOT NULL,
          is_active INTEGER NOT NULL DEFAULT 1, deactivated_at TEXT, password_hash TEXT NOT NULL,
          created_at TEXT NOT NULL DEFAULT (datetime('now')), updated_at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TABLE holidays (date TEXT PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE leave_requests (id INTEGER PRIMARY KEY AUTOINCREMENT, employee_id INTEGER NOT NULL REFERENCES employees(id),
          leave_type TEXT NOT NULL CHECK (leave_type IN ('casual', 'sick')), start_date TEXT NOT NULL, end_date TEXT NOT NULL,
          days INTEGER NOT NULL, reason TEXT, status TEXT NOT NULL, decided_by INTEGER, decided_at TEXT, decision_note TEXT,
          created_at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO meta VALUES ('seeded', '{}'), ('seeded_hiring', '{}');
        INSERT INTO employees (emp_code, name, email, role, join_date, password_hash) VALUES ('X1', 'Old One', 'old@test.local', 'employee', '2020-01-01', 'x');
        INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days, status) VALUES (1, 'casual', '2027-01-05', '2027-01-05', 1, 'approved');
    """)
    conn.commit(); conn.close()
    monkeypatch.setenv("HRMS_DATABASE", str(path))
    monkeypatch.setenv("SECRET_KEY", "t")
    monkeypatch.setenv("HRMS_DEMO_ACTIVITY", "0")
    from hrms import create_app
    create_app()
    conn = sqlite3.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM leave_requests").fetchone()[0] == 1
    conn.execute("INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days, half, status) VALUES (1, 'lop', '2027-02-01', '2027-02-01', 0.5, 'first', 'pending')")
    assert conn.execute("SELECT days FROM leave_requests WHERE leave_type = 'lop'").fetchone()[0] == 0.5
    conn.close()
