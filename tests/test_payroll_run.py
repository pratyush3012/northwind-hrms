"""Payroll: structures, statutory deductions, the monthly run, approval by a second person and the books."""
from datetime import date

import pytest

from hrms import finance, payroll, payroll_run
from hrms.errors import PermissionDenied, ValidationError

TODAY = date(2027, 3, 10)


@pytest.fixture
def db(app):
    with app.app_context():
        from hrms.db import get_db
        yield get_db()


def person(db, email):
    return db.execute("SELECT * FROM employees WHERE email = ?", (email,)).fetchone()


def grant(db, email, *perms):
    hr = person(db, "hr@test.local")
    for p in perms:
        db.execute("INSERT INTO permission_grants (employee_id, perm, effect, scope, granted_by) VALUES (?, ?, 'grant', 'all', ?)",
                   (person(db, email)["id"], p, hr["id"]))
    db.commit()
    return person(db, email)


def test_professional_tax_follows_the_state():
    assert payroll_run.professional_tax("Karnataka", 30000, 5) == 200
    assert payroll_run.professional_tax("Karnataka", 30000, 2) == 300          # February tops up the year
    assert payroll_run.professional_tax("Karnataka", 20000, 5) == 0
    assert payroll_run.professional_tax("Maharashtra", 9000, 5) == 175
    assert payroll_run.professional_tax("West Bengal", 30000, 5) == 150
    assert payroll_run.professional_tax("None", 90000, 5) == 0


def test_a_structure_splits_the_salary_and_adds_up():
    s = {"basic_pct": 50, "hra_pct": 40, "conveyance": 1600, "medical": 1250}
    lines = dict(payroll_run.split(s, 100000))
    assert lines["Basic"] == 50000 and lines["House rent allowance"] == 20000
    assert sum(lines.values()) == 100000
    small = dict(payroll_run.split(s, 10000))                                   # allowances never go negative
    assert sum(small.values()) == 10000 and min(small.values()) >= 0


def test_esi_applies_only_to_low_salaries(db):
    hr = person(db, "hr@test.local")
    omar = person(db, "omar@test.local")                                       # 6,00,000 a year = 50,000 a month
    assert payroll_run.compute(db, omar, 2027, 2)["esi"] == 0
    db.execute("UPDATE employees SET annual_ctc = 240000 WHERE id = ?", (omar["id"],))   # 20,000 a month
    db.commit()
    s = payroll_run.compute(db, person(db, "omar@test.local"), 2027, 2)
    assert s["esi"] == 150 and s["employer_esi"] == 650
    assert hr  # HR exists for the rest of the suite


def test_run_needs_a_second_person_and_posts_balanced_books(db):
    hr = person(db, "hr@test.local")
    boss = grant(db, "manager@test.local", "run_payroll", "view_finance")
    rid = payroll_run.create_run(db, hr, 2027, 2, TODAY)
    r = payroll_run.run(db, hr, rid)
    assert r["status"] == "draft" and r["people"] >= 3
    with pytest.raises(ValidationError):
        payroll_run.create_run(db, hr, 2027, 2, TODAY)                          # one run a month
    with pytest.raises(PermissionDenied):
        payroll_run.approve(db, hr, rid, TODAY)                                 # someone else has to approve
    before = finance.balance(db, finance.account_by_code(db, "5000")["id"])
    r = payroll_run.approve(db, boss, rid, TODAY)
    assert r["status"] == "approved"
    salaries = finance.balance(db, finance.account_by_code(db, "5000")["id"]) - before
    assert salaries == r["gross"] * 100                                        # the whole earned pay is an expense
    assert finance.trial_balance(db, hr, TODAY)["balanced"]
    payable = finance.account_by_code(db, "2000")["id"]
    assert finance.balance(db, payable) == r["net"] * 100
    payroll_run.mark_paid(db, boss, rid, "2027-03-01", TODAY)
    assert finance.balance(db, payable) == 0
    with pytest.raises(ValidationError):
        payroll_run.delete_run(db, hr, rid)                                     # it's in the books now


def test_payslip_becomes_final_after_approval(db):
    hr = person(db, "hr@test.local")
    esha = person(db, "esha@test.local")
    est = payroll.payslip(db, esha, esha["id"], 2027, 2, TODAY)
    assert est["final"] is False
    boss = grant(db, "manager@test.local", "run_payroll")
    rid = payroll_run.create_run(db, hr, 2027, 2, TODAY)
    payroll_run.approve(db, boss, rid, TODAY)
    fin = payroll.payslip(db, esha, esha["id"], 2027, 2, TODAY)
    assert fin["final"] is True and fin["net"] == est["net"] and fin["earnings"] == est["earnings"]


def test_only_payroll_people_can_run_it(db, client):
    esha = person(db, "esha@test.local")
    with pytest.raises(PermissionDenied):
        payroll_run.create_run(db, esha, 2027, 2, TODAY)
    with pytest.raises(PermissionDenied):
        payroll_run.save_structure(db, esha, {"name": "Mine", "basic_pct": 80, "hra_pct": 0})
    client.login("esha@test.local")
    assert client.get("/payroll").status_code == 403


def test_the_month_has_to_be_open(db):
    hr = person(db, "hr@test.local")
    with pytest.raises(ValidationError):
        payroll_run.create_run(db, hr, 2027, 3, TODAY)                          # March opens on the 25th
    with pytest.raises(ValidationError):
        payroll_run.create_run(db, hr, 2026, 6, TODAY)                          # too far back


def test_structures_save_and_move_people(db):
    hr = person(db, "hr@test.local")
    sid = payroll_run.save_structure(db, hr, {"name": "Sales", "basic_pct": "45", "hra_pct": "50", "conveyance": "0",
                                              "medical": "0", "pf_mode": "full", "pt_state": "Maharashtra"})
    with pytest.raises(ValidationError):
        payroll_run.save_structure(db, hr, {"name": "Bad", "basic_pct": "95", "hra_pct": "40"})
    omar = person(db, "omar@test.local")
    payroll_run.assign(db, hr, sid, [omar["id"]])
    s = payroll_run.compute(db, omar, 2027, 2)
    assert s["structure"] == "Sales" and dict(s["earnings"])["Basic"] == round(50000 * 0.45)
    assert s["pf"] == round(22500 * 0.12)                                       # full basic, not capped


def test_payroll_pages_open_for_hr(client, db):
    hr = person(db, "hr@test.local")
    boss = grant(db, "manager@test.local", "run_payroll")
    rid = payroll_run.create_run(db, hr, 2027, 2, TODAY)
    payroll_run.approve(db, boss, rid, TODAY)
    client.login("hr@test.local")
    for url in ("/payroll", f"/payroll/runs/{rid}", f"/payroll/runs/{rid}?format=csv", f"/payroll/runs/{rid}?format=bank",
                "/payroll/structures", "/payroll/structures/1", "/payroll/reports", "/payroll/reports?format=csv"):
        assert client.get(url).status_code == 200, url


def test_a_claim_paid_after_the_run_goes_in_the_books_on_its_own(db):
    from hrms import claims
    hr, esha = person(db, "hr@test.local"), person(db, "esha@test.local")
    boss = grant(db, "manager@test.local", "run_payroll")
    rid = payroll_run.create_run(db, hr, 2027, 3, date(2027, 3, 26))
    payroll_run.approve(db, boss, rid, date(2027, 3, 26))
    cid = db.execute("""INSERT INTO expense_claims (employee_id, category, amount, spent_on, description, status)
                        VALUES (?, 'Travel', 1800, '2027-03-20', 'Cab to client', 'approved')""", (esha["id"],)).lastrowid
    db.commit()
    travel = finance.account_by_code(db, "5300")["id"]
    before = finance.balance(db, travel)
    claims.mark_paid(db, hr, cid, date(2027, 3, 27))
    assert finance.balance(db, travel) - before == 180000
