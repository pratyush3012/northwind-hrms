"""The ERP JSON API: tokens, finance, receipts, payroll and the OpenAPI description."""
import json
from datetime import date

import pytest

TODAY = date(2027, 3, 10)


def login(client, email):
    r = client.c.post("/api/login", json={"email": email, "password": client.password}) if hasattr(client, "password") else None
    client.login(email)


def grant(app, email, *perms):
    with app.app_context():
        from hrms.db import get_db
        db = get_db()
        hr = db.execute("SELECT id FROM employees WHERE email = 'hr@test.local'").fetchone()[0]
        me = db.execute("SELECT id FROM employees WHERE email = ?", (email,)).fetchone()[0]
        for p in perms:
            db.execute("INSERT INTO permission_grants (employee_id, perm, effect, scope, granted_by) VALUES (?, ?, 'grant', 'all', ?)", (me, p, hr))
        db.commit()


def make_token(app, email, name="Sync"):
    with app.app_context():
        from hrms.db import get_db
        from hrms import api_erp
        db = get_db()
        user = db.execute("SELECT * FROM employees WHERE email = ?", (email,)).fetchone()
        return api_erp.make_token(db, user, name)


def test_a_token_signs_in_and_a_removed_one_does_not(app):
    token = make_token(app, "hr@test.local")
    c = app.test_client()
    h = {"Authorization": f"Bearer {token}"}
    r = c.get("/api/me", headers=h)
    assert r.status_code == 200 and r.get_json()["user"]["email"] == "hr@test.local"
    assert c.get("/api/me", headers={"Authorization": "Bearer nw_wrong"}).status_code == 401
    with app.app_context():
        from hrms.db import get_db
        from hrms import api_erp
        db = get_db()
        user = db.execute("SELECT * FROM employees WHERE email = 'hr@test.local'").fetchone()
        stored = db.execute("SELECT token_hash FROM api_tokens").fetchone()[0]
        assert token not in stored                                   # only the hash is kept
        api_erp.revoke_token(db, user, api_erp.tokens(db, user)[0]["id"])
    assert c.get("/api/me", headers=h).status_code == 401


def test_finance_over_the_api(app):
    grant(app, "esha@test.local", "view_finance", "post_finance")
    token = make_token(app, "esha@test.local")
    c = app.test_client()
    h = {"Authorization": f"Bearer {token}"}
    accts = {a["code"]: a["id"] for a in c.get("/api/finance/accounts", headers=h).get_json()["accounts"]}
    r = c.post("/api/finance/entries", headers=h, json={"kind": "expense", "amount": "1250.50", "description": "Printer ink",
                                                         "account_id": accts["5400"], "money_account_id": accts["1010"]})
    assert r.status_code == 201
    e = r.get_json()["entry"]
    assert e["amount"] == 1250.5 and e["status"] == "pending"
    assert c.post(f"/api/finance/entries/{e['id']}/approve", headers=h, json={}).status_code == 403    # can't approve
    bad = c.post("/api/finance/entries", headers=h, json={"kind": "expense", "amount": "-5", "description": "x"})
    assert bad.status_code == 400 and "error" in bad.get_json()
    r = c.post("/api/finance/receipts", headers=h, json={"payer": "Sunrise School", "fee_head": "Setup", "amount": "7500", "mode": "cash"})
    assert r.status_code == 201 and r.get_json()["receipt"]["words"].startswith("Rupees Seven Thousand Five Hundred")
    assert c.get("/api/finance/reports/trial-balance", headers=h).get_json()["balanced"] is True
    assert c.get("/api/finance/entries?page=1", headers=h).get_json()["total"] >= 2


def test_people_without_access_get_403(app):
    token = make_token(app, "esha@test.local")
    c = app.test_client()
    h = {"Authorization": f"Bearer {token}"}
    assert c.get("/api/finance/entries", headers=h).status_code == 403
    assert c.get("/api/payroll/runs", headers=h).status_code == 403
    assert c.post("/api/payroll/runs", headers=h, json={"year": 2027, "month": 2}).status_code == 403


def test_payroll_over_the_api(app):
    grant(app, "manager@test.local", "run_payroll")
    hr, boss = make_token(app, "hr@test.local"), make_token(app, "manager@test.local")
    c = app.test_client()
    r = c.post("/api/payroll/runs", headers={"Authorization": f"Bearer {hr}"}, json={"year": 2027, "month": 2})
    assert r.status_code == 201
    rid = r.get_json()["run"]["id"]
    assert c.post(f"/api/payroll/runs/{rid}/approve", headers={"Authorization": f"Bearer {hr}"}, json={}).status_code == 403
    r = c.post(f"/api/payroll/runs/{rid}/approve", headers={"Authorization": f"Bearer {boss}"}, json={})
    assert r.status_code == 200 and r.get_json()["run"]["status"] == "approved"
    lines = c.get(f"/api/payroll/runs/{rid}", headers={"Authorization": f"Bearer {hr}"}).get_json()["lines"]
    esha = next(l for l in lines if l["emp_code"] == "NW003")
    slip = c.get(f"/api/employees/{esha['employee_id']}/payslips/2027/2", headers={"Authorization": f"Bearer {hr}"}).get_json()["payslip"]
    assert slip["final"] is True and slip["net"] == esha["net"]


def test_openapi_lists_every_route(app):
    c = app.test_client()
    spec = c.get("/api/openapi.json").get_json()
    assert spec["openapi"].startswith("3.")
    described = {(m.upper(), p) for p, ops in spec["paths"].items() for m in ops}
    import re
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/api/") or rule.endpoint.startswith("static") or rule.rule == "/api/docs":
            continue
        path = re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", rule.rule)
        if any(x in path for x in ("/buddy/", "/tour/", "/intake/", "/screening/", "/assistant/", "/ai/", "/applicants",
                                   "attendance-log", "/attendance/{day}", "/regularisations/{rid}", "{action}")):
            continue                                                  # internal helpers for the app's own pages
        path = path.replace("{eid}", "{id}").replace("{tid}", "{id}").replace("{rid}", "{id}").replace("{aid}", "{id}").replace("{sid}", "{id}")
        for m in rule.methods - {"HEAD", "OPTIONS"}:
            assert (m, path) in described, f"{m} {path} is not in the OpenAPI file"


def test_docs_page_makes_a_token(client):
    client.login("hr@test.local")
    page = client.get("/api/docs")
    assert page.status_code == 200 and b"/api/finance/entries" in page.data
