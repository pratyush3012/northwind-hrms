"""Nobody can open or change someone else's records by typing an address. Esha is a plain employee
(reports to Manny); Omar reports to HR. Esha tries every address that carries one of Omar's ids."""
import re
from datetime import date

import pytest

from hrms import claims, leave, lifecycle, workplace
from hrms.db import connect

TODAY = date(2027, 3, 10)
PNG = ("r.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64)
PDF = ("x.pdf", b"%PDF-1.4 test")


@pytest.fixture
def world(app):
    conn = connect(app.config["DATABASE"])
    p = {r["email"].split("@")[0]: r for r in conn.execute("SELECT * FROM employees")}
    omar, hr = p["omar"], p["hr"]
    ids = {"eid": omar["id"]}
    ids["rid"] = leave.apply(conn, omar, {"leave_type": "sick", "start_date": "2027-03-11", "end_date": "2027-03-11",
                                          "reason": "Fever"}, TODAY)
    ids["cid"] = claims.claim(conn, omar, {"category": "Travel", "amount": "900", "spent_on": "2027-03-05",
                                           "description": "Cab to the client office"}, TODAY, PNG)
    ids["did"] = lifecycle.upload(conn, omar, omar["id"], "PAN card", PDF)
    ids["lid"] = lifecycle.issue(conn, omar, omar["id"], "employment", TODAY)
    ids["tid"] = workplace.ticket_create(conn, omar, {"category": workplace.CATEGORIES[0], "subject": "Payslip question",
                                                      "description": "Private question about my pay"})
    ids["aid"] = claims.add_asset(conn, hr, {"kind": "Laptop", "name": "Dell"})
    claims.assign(conn, hr, ids["aid"], omar["id"], TODAY)
    conn.close()
    return ids


def _html_token(c):
    m = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/dashboard").data.decode())
    return m.group(1)


GETS = ["/employees/{eid}", "/employees/{eid}/edit", "/attendance/{eid}", "/attendance/{eid}/day?date=2027-03-09",
        "/employees/{eid}/checklist", "/expenses/{cid}/receipt", "/documents/{did}/file", "/documents?eid={eid}",
        "/letters/{lid}", "/assets/{aid}", "/leave/{rid}/doctor-note", "/payslips?employee_id={eid}",
        "/api/employees/{eid}", "/api/employees/{eid}/attendance", "/api/employees/{eid}/leave-balance",
        "/api/employees/{eid}/attendance-log"]


def test_employee_cannot_open_other_records(client, world):
    client.login("esha@test.local")
    for tmpl in GETS:
        url = tmpl.format(**world)
        r = client.c.get(url)
        body = r.data.decode(errors="ignore")
        leaked = r.status_code == 200 and ("omar@test.local" in body or "Private question" in body or body.startswith("%PDF")
                                           or "PAN card" in body and "omar" in body.lower())
        assert r.status_code in (302, 400, 403, 404) or not leaked, (url, r.status_code)
    if world.get("tid"):
        assert client.c.get(f"/helpdesk/{world['tid']}").status_code in (302, 403, 404)


def test_employee_cannot_change_other_records(client, world, app):
    client.login("esha@test.local")
    tok = _html_token(client.c)
    posts = [f"/leave/{world['rid']}/approve", f"/expenses/{world['cid']}/approve", f"/documents/{world['did']}/verify",
             f"/assets/{world['aid']}/back", f"/employees/{world['eid']}/deactivate", f"/employees/{world['eid']}/shift",
             f"/employees/{world['eid']}/leave-adjust", f"/employees/{world['eid']}/offboarding"]
    for url in posts:
        client.c.post(url, data={"csrf_token": tok, "shift": "late", "leave_type": "casual", "days": "5",
                                 "direction": "add", "reason": "hack attempt", "last_day": "2027-04-01",
                                 "condition": "in_stock"})
    assert client.c.post(f"/api/leave/{world['rid']}/approve", json={}).status_code in (403, 404)
    assert client.c.patch(f"/api/employees/{world['eid']}", json={"role": "hr_admin"}).status_code in (403, 404)
    conn = connect(app.config["DATABASE"])
    assert conn.execute("SELECT status FROM leave_requests WHERE id = ?", (world["rid"],)).fetchone()[0] == "pending"
    assert conn.execute("SELECT status FROM expense_claims WHERE id = ?", (world["cid"],)).fetchone()[0] == "pending"
    assert conn.execute("SELECT status FROM employee_documents WHERE id = ?", (world["did"],)).fetchone()[0] == "submitted"
    assert conn.execute("SELECT status FROM assets WHERE id = ?", (world["aid"],)).fetchone()[0] == "assigned"
    omar = conn.execute("SELECT * FROM employees WHERE id = ?", (world["eid"],)).fetchone()
    assert omar["is_active"] == 1 and omar["role"] == "employee"
    assert conn.execute("SELECT COUNT(*) FROM leave_adjustments WHERE employee_id = ?", (world["eid"],)).fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM checklist_items WHERE employee_id = ? AND kind = 'offboarding'",
                        (world["eid"],)).fetchone()[0] == 0
    conn.close()


def test_forms_without_token_are_refused(client, world):
    client.login("hr@test.local")
    r = client.c.post(f"/employees/{world['eid']}/deactivate", data={})
    assert r.status_code == 400
    r = client.c.post("/api/leave", data={"leave_type": "sick"})          # a form post to the JSON API
    assert r.status_code in (400, 415)
