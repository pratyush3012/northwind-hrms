"""Payouts: salary transfers that fail and get retried, vendor bills, advances paid back through payroll,
and full and final settlement. Every step keeps the books balanced."""
from datetime import date

import pytest

from hrms import finance, payouts, payroll_run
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


def bal(db, code):
    return finance.balance(db, finance.account_by_code(db, code)["id"])


def approved_run(db, year=2027, month=2):
    hr = person(db, "hr@test.local")
    boss = grant(db, "manager@test.local", "run_payroll", "view_finance", "post_finance", "approve_finance")
    rid = payroll_run.create_run(db, hr, year, month, TODAY)
    payroll_run.approve(db, boss, rid, TODAY)
    return hr, boss, rid


def test_a_failed_transfer_waits_until_it_is_retried(db):
    hr, boss, rid = approved_run(db)
    items = payouts.salary_items(db, hr, rid)
    bad = items[0]
    payouts.fail_item(db, hr, bad["id"], "Account closed")
    with pytest.raises(ValidationError):
        payouts.fail_item(db, hr, bad["id"], "again")
    payouts.pay_pending(db, hr, rid, "2027-03-01", "HDFC 2291", TODAY)
    assert payroll_run.run(db, hr, rid)["status"] == "approved"               # one still failed
    assert bal(db, "2000") == bad["amount"] * 100                             # its pay is still owed
    payouts.retry_item(db, hr, bad["id"])
    assert "Salary" in payroll_run.bank_csv(db, hr, rid)                       # back in the bank file
    payouts.pay_pending(db, hr, rid, "2027-03-05", "", TODAY)
    assert payroll_run.run(db, hr, rid)["status"] == "paid" and bal(db, "2000") == 0
    assert finance.trial_balance(db, hr, TODAY)["balanced"]


def test_vendor_bill_is_approved_by_someone_else_then_paid(db):
    acct = grant(db, "esha@test.local", "view_finance", "post_finance")
    boss = grant(db, "manager@test.local", "view_finance", "approve_finance")
    vid = payouts.add_vendor(db, acct, {"name": "Sparkle Facility Services", "gstin": "29ABCDE1234F1Z5"})
    bid = payouts.add_bill(db, acct, {"vendor_id": vid, "bill_no": "INV 7", "bill_date": "2027-03-01", "description": "Cleaning, Feb",
                                      "account_id": finance.account_by_code(db, "5900")["id"], "amount": "18500"}, TODAY)
    with pytest.raises(ValidationError):                                      # the same bill twice
        payouts.add_bill(db, acct, {"vendor_id": vid, "bill_no": "INV 7", "description": "dup", "amount": "1",
                                    "account_id": finance.account_by_code(db, "5900")["id"]}, TODAY)
    with pytest.raises(PermissionDenied):
        payouts.decide_bill(db, acct, bid, True, "", TODAY)
    with pytest.raises(ValidationError):
        payouts.pay_bill(db, acct, bid, "", "UTR 1", TODAY)                   # not approved yet
    payouts.decide_bill(db, boss, bid, True, "", TODAY)
    assert bal(db, "2200") == 1850000 and bal(db, "5900") == 1850000
    with pytest.raises(ValidationError):
        payouts.pay_bill(db, acct, bid, "", "", TODAY)                        # needs the bank reference
    payouts.pay_bill(db, acct, bid, "2027-03-09", "UTR 88231", TODAY)
    assert bal(db, "2200") == 0 and payouts.bill(db, acct, bid)["status"] == "paid"


def test_an_advance_is_paid_out_and_recovered_through_payroll(db):
    hr = person(db, "hr@test.local")
    boss = grant(db, "manager@test.local", "run_payroll")
    esha = person(db, "esha@test.local")
    lid = payouts.request_loan(db, esha, {"kind": "advance", "amount": "30000", "months": "2", "reason": "Rent deposit"}, date(2027, 1, 20))
    with pytest.raises(ValidationError):
        payouts.request_loan(db, esha, {"kind": "advance", "amount": "1000", "months": "1", "reason": "More"}, date(2027, 1, 20))
    with pytest.raises(PermissionDenied):
        payouts.decide_loan(db, esha, lid, True, "", date(2027, 1, 20))
    payouts.decide_loan(db, hr, lid, True, "", date(2027, 1, 21))
    assert bal(db, "1200") == 3000000
    rid = payroll_run.create_run(db, hr, 2027, 2, TODAY)                      # starts the month after the request
    slip = next(l for l in payroll_run.lines(db, hr, rid)["rows"] if l["employee_id"] == esha["id"])
    assert "Salary advance recovery" in slip["slip"]
    payroll_run.approve(db, boss, rid, TODAY)
    assert payouts.outstanding(db, lid) == 15000 and bal(db, "1200") == 1500000
    assert finance.trial_balance(db, hr, TODAY)["balanced"]


def test_an_advance_can_only_be_a_few_months_of_pay(db):
    esha = person(db, "esha@test.local")                                       # 1,50,000 a month
    with pytest.raises(ValidationError):
        payouts.request_loan(db, esha, {"kind": "advance", "amount": "400000", "months": "1", "reason": "Too much"}, TODAY)


def test_full_and_final_pays_the_last_days_and_takes_back_what_is_owed(db):
    hr = person(db, "hr@test.local")
    boss = grant(db, "manager@test.local", "run_payroll")
    omar = person(db, "omar@test.local")
    lid = payouts.request_loan(db, hr, {"kind": "advance", "amount": "20000", "months": "2", "reason": "Medical"}, date(2027, 2, 1),
                               for_employee=omar["id"])
    payouts.decide_loan(db, boss, lid, True, "", date(2027, 2, 2))
    rid = db.execute("""INSERT INTO resignations (employee_id, submitted_on, notice_days, last_working_day, status)
                        VALUES (?, '2027-02-10', 30, '2027-03-12', 'accepted')""", (omar["id"],)).lastrowid
    db.commit()
    assert any(d["employee_id"] == omar["id"] for d in payouts.settleable(db, hr, TODAY))
    sid = payouts.create_settlement(db, hr, rid, TODAY)
    s = payouts.settlement(db, hr, sid)
    assert s["data"]["salary"] > 0 and any("Advance" in k for k, _ in s["data"]["deductions"])
    with pytest.raises(PermissionDenied):
        payouts.approve_settlement(db, hr, sid, TODAY)
    payouts.approve_settlement(db, boss, sid, TODAY)
    assert payouts.outstanding(db, lid) == 0
    payouts.pay_settlement(db, boss, sid, "2027-03-10", "UTR 5", TODAY)
    assert bal(db, "2000") == 0 and finance.trial_balance(db, hr, TODAY)["balanced"]
    with pytest.raises(ValidationError):
        payroll_run.create_run(db, hr, 2027, 3, TODAY)                        # March isn't open yet anyway
    assert payouts.settled_by(db, omar["id"], 2027, 3)                         # March pay is in the settlement


def test_only_payroll_people_see_payouts(db):
    esha = person(db, "esha@test.local")
    with pytest.raises(PermissionDenied):
        payouts.loans(db, esha)
    assert payouts.loans(db, esha, mine=True) == []
    with pytest.raises(PermissionDenied):
        payouts.settleable(db, esha, TODAY)


def test_pages_open(client, db):
    hr, boss, rid = approved_run(db)
    client.login("hr@test.local")
    for url in (f"/payroll/runs/{rid}", "/payroll/advances", "/payroll/settlements", "/finance/bills"):
        assert client.get(url).status_code == 200, url
    client.login("esha@test.local")
    assert client.get("/payroll/advances").status_code == 200                 # everyone can ask for an advance
    assert client.get("/payroll/settlements").status_code == 403
