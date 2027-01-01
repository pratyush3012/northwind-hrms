"""Access is checked on the server, whatever the page shows."""
from .conftest import emp_id


def test_employee_cannot_read_another_employees_record(client):
    other = emp_id(client, "omar@test.local")
    client.login("esha@test.local")
    assert client.get(f"/api/employees/{other}").status_code == 403
    assert client.get(f"/api/employees/{other}/leave-balance").status_code == 403
    assert client.get(f"/api/employees/{other}/attendance").status_code == 403
    assert client.c.get(f"/employees/{other}").status_code == 403


def test_employee_can_only_edit_own_phone(client):
    me = emp_id(client, "esha@test.local")
    client.login("esha@test.local")
    assert client.patch(f"/api/employees/{me}", {"phone": "+91 98765 43210"}).status_code == 200
    assert client.patch(f"/api/employees/{me}", {"role": "hr_admin"}).status_code == 403


def test_manager_sees_and_approves_only_their_team(client):
    omar = emp_id(client, "omar@test.local")   # reports to HR, not to the manager
    client.login("omar@test.local")
    req = client.apply("sick", "2027-04-05").json["request"]
    client.login("manager@test.local")
    assert client.get(f"/api/employees/{omar}").status_code == 403
    assert client.post(f"/api/leave/{req['id']}/approve").status_code == 403
    client.login("esha@test.local")
    mine = client.apply("sick", "2027-04-06").json["request"]
    client.login("manager@test.local")
    assert client.post(f"/api/leave/{mine['id']}/approve").status_code == 200


def test_nobody_approves_their_own_leave(client):
    client.login("hr@test.local")
    req = client.apply("sick", "2027-04-05").json["request"]
    assert client.post(f"/api/leave/{req['id']}/approve").status_code == 403


def test_deactivated_employee_cannot_log_in_but_history_stays(client):
    esha = emp_id(client, "esha@test.local")
    client.login("esha@test.local")
    client.apply("sick", "2027-04-05")
    # the manager can't deactivate; HR can, but only after nobody reports to the person
    client.login("manager@test.local")
    assert client.post(f"/api/employees/{esha}/deactivate").status_code == 403
    client.login("hr@test.local")
    r = client.post(f"/api/employees/{esha}/deactivate")
    assert r.status_code == 200 and r.json["pending_requests_cancelled"] == 1
    assert client.login("esha@test.local").status_code == 401
    client.login("hr@test.local")
    assert client.get(f"/api/employees/{esha}").json["employee"]["is_active"] is False
    reqs = client.get(f"/api/leave?scope=employee&employee_id={esha}").json["requests"]
    assert len(reqs) == 1 and reqs[0]["status"] == "cancelled"


def test_existing_session_is_cut_off_when_deactivated(app, client):
    from .conftest import Client
    esha = emp_id(client, "esha@test.local")
    esha_client = Client(app)
    esha_client.login("esha@test.local")
    assert esha_client.get("/api/me").status_code == 200
    client.login("hr@test.local")
    client.post(f"/api/employees/{esha}/deactivate")
    assert esha_client.get("/api/me").status_code == 401


def test_validation_messages_are_clear(client):
    client.login("hr@test.local")
    r = client.post("/api/employees", {"name": "X", "email": "not-an-email", "join_date": "2027-01-01"})
    assert r.status_code == 400 and r.json["field"] == "email"
    r = client.post("/api/employees", {"name": "X", "email": "x@test.local", "join_date": "tomorrow"})
    assert r.status_code == 400 and r.json["field"] == "join_date"
    client.login("esha@test.local")
    r = client.apply("vacation", "2027-04-05")
    assert r.status_code == 400 and r.json["field"] == "leave_type"
    r = client.apply("sick", "2027-04-09", "2027-04-05")
    assert r.status_code == 400 and r.json["field"] == "end_date"


def test_attendance_rules(client):
    esha = emp_id(client, "esha@test.local")
    client.login("esha@test.local")
    assert client.post("/api/attendance", {"status": "present"}).status_code == 200          # today, self
    assert client.post("/api/attendance", {"date": "2027-03-09", "status": "present"}).status_code == 403
    client.login("manager@test.local")
    assert client.post("/api/attendance", {"employee_id": esha, "date": "2027-03-09", "status": "half_day"}).status_code == 200
    r = client.post("/api/attendance", {"employee_id": esha, "date": "2027-03-13", "status": "present"})
    assert r.status_code == 400   # Saturday, and in the future
    r = client.post("/api/attendance", {"employee_id": esha, "date": "2027-03-22", "status": "present"})
    assert r.status_code == 400   # future
    view = client.get(f"/api/employees/{esha}/attendance?month=2027-03").json
    assert view["counts"]["present"] == 1 and view["counts"]["half_day"] == 1


def test_data_survives_a_restart(app):
    from hrms import create_app
    from .conftest import Client
    c = Client(app)
    c.login("esha@test.local")
    c.apply("sick", "2027-04-05")
    again = Client(create_app())   # new app, same database file
    again.login("esha@test.local")
    assert len(again.get("/api/leave").json["requests"]) == 1


def test_ai_parts_are_off_without_a_key(client):
    client.login("esha@test.local")
    assert client.get("/api/ai/status").json["enabled"] is False
    r = client.post("/api/assistant/ask", {"question": "How many sick days?"})
    assert r.status_code == 503 and "switched off" in r.json["error"]
    assert client.c.get("/assistant").status_code == 200
