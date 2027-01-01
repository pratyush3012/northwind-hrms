"""Roles HR can change, personal grants, a manager passing on approvals, the reporting line and the log.
People: Hana (HR), Manny (manager of Esha and Jaya), Esha, Omar (reports to Hana)."""
from datetime import date

import pytest

from hrms import access, leave
from hrms.db import connect
from hrms.errors import PermissionDenied, ValidationError

TODAY = date(2027, 3, 10)


def conn_and_people(app):
    conn = connect(app.config["DATABASE"])
    p = {r["email"].split("@")[0]: r for r in conn.execute("SELECT * FROM employees")}
    return conn, p


def test_manager_passes_approvals_to_a_team_member(app, client):
    conn, p = conn_and_people(app)
    hr, manny, esha, omar = p["hr"], p["manager"], p["esha"], p["omar"]
    # Jaya hasn't joined, so Esha asks for leave and Manny hands approvals to... a second report is needed:
    conn.execute("UPDATE employees SET join_date = '2022-01-01' WHERE email = 'jaya@test.local'")
    conn.commit()
    jaya = conn.execute("SELECT * FROM employees WHERE email = 'jaya@test.local'").fetchone()
    assert not access.has(conn, esha, "approve_requests")
    with pytest.raises(PermissionDenied):                       # managers can't pass on HR only access
        access.grant(conn, manny, esha["id"], {"perm": "adjust_leave", "reason": "try"})
    with pytest.raises(PermissionDenied):                       # only to their own team
        access.grant(conn, manny, omar["id"], {"perm": "approve_requests", "reason": "holiday cover"})
    with pytest.raises(ValidationError):                        # a reason is needed
        access.grant(conn, manny, esha["id"], {"perm": "approve_requests", "reason": ""})
    gid = access.grant(conn, manny, esha["id"], {"perm": "approve_requests", "reason": "Covering while I'm away",
                                                 "ends_on": "2027-03-20"})
    r = access.reach(conn, esha, "approve_requests")              # Manny's team, not herself, not Omar
    assert jaya["id"] in r and esha["id"] not in r and omar["id"] not in r
    conn.close()
    # Jaya applies, Esha approves through the API; Omar's leave stays out of her reach
    client.login("jaya@test.local")
    rid = client.apply("sick", "2027-03-15").json["request"]["id"]
    client.login("omar@test.local")
    oid = client.apply("sick", "2027-03-15").json["request"]["id"]
    client.login("esha@test.local")
    assert client.c.get("/leave/approvals").status_code == 200
    assert client.post(f"/api/leave/{oid}/approve").status_code == 403
    assert client.post(f"/api/leave/{rid}/approve").status_code == 200
    conn, p = conn_and_people(app)
    access.revoke(conn, p["manager"], gid, "Back from holiday")
    assert access.reach(conn, p["esha"], "approve_requests") == set()
    actions = [r["action"] for r in access.log(conn)]
    assert actions[:2] == ["revoke", "delegate"]
    conn.close()


def test_hr_changes_a_role_and_grants_one_person(app, client):
    conn, p = conn_and_people(app)
    hr, manny, esha, omar = p["hr"], p["manager"], p["esha"], p["omar"]
    with pytest.raises(PermissionDenied):
        access.set_role_perm(conn, manny, "manager", "approve_requests", False, "no")
    access.set_role_perm(conn, hr, "manager", "approve_requests", False, "HR approves everything this quarter")
    assert not access.has(conn, manny, "approve_requests")
    conn.close()
    client.login("esha@test.local")
    rid = client.apply("sick", "2027-03-15").json["request"]["id"]
    client.login("manager@test.local")
    assert client.post(f"/api/leave/{rid}/approve").status_code == 403
    conn, p = conn_and_people(app)
    access.set_role_perm(conn, p["hr"], "manager", "approve_requests", True, "Back to normal")
    # HR gives Omar the company wide holiday list and salary access
    access.grant(conn, p["hr"], p["omar"]["id"], {"perm": "view_salaries", "scope": "all", "reason": "Payroll audit"})
    assert access.reach(conn, p["omar"], "view_salaries") is None
    with pytest.raises(ValidationError):
        access.grant(conn, p["hr"], p["hr"]["id"], {"perm": "view_salaries", "reason": "self"})
    conn.close()
    client.login("omar@test.local")
    esha_id = p["esha"]["id"]
    assert client.get(f"/api/employees/{esha_id}").json["employee"].get("annual_ctc") == 1800000


def test_reporting_line_reaches_more_than_one_level(app, client):
    conn, p = conn_and_people(app)
    # Hana -> Manny -> Esha -> (new) Kabir: Manny can approve Kabir, two levels down
    conn.execute("""INSERT INTO employees (emp_code, name, email, role, manager_id, join_date, password_hash)
                    VALUES ('NW099', 'Kabir Deep', 'kabir@test.local', 'employee', ?, '2022-01-01', 'x')""", (p["esha"]["id"],))
    conn.commit()
    kabir = conn.execute("SELECT * FROM employees WHERE email = 'kabir@test.local'").fetchone()
    assert kabir["id"] in access.tree(conn, p["manager"]["id"])
    assert access.covers(p["manager"], kabir, "approve_requests", conn)
    assert not access.covers(p["esha"], kabir, "approve_requests", conn)    # Esha is an employee
    conn.close()


def test_access_page_for_each_role(client):
    for email in ("hr@test.local", "manager@test.local", "esha@test.local"):
        client.login(email)
        r = client.c.get("/access")
        assert r.status_code == 200 and b"What you can do" in r.data
    client.login("hr@test.local")
    assert b"What each role can do" in client.c.get("/access").data
    client.login("esha@test.local")
    assert b"What each role can do" not in client.c.get("/access").data
