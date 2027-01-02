"""Finance: double entry books, approvals, receipts, budgets and reports, and who may do what."""
from datetime import date

import pytest

from hrms import finance
from hrms.errors import PermissionDenied, ValidationError

TODAY = date(2027, 3, 10)


@pytest.fixture
def db(app):
    with app.app_context():
        from hrms.db import get_db
        conn = get_db()
        yield conn


def person(db, email):
    return db.execute("SELECT * FROM employees WHERE email = ?", (email,)).fetchone()


def grant(db, email, *perms):
    hr = person(db, "hr@test.local")
    for p in perms:
        db.execute("INSERT INTO permission_grants (employee_id, perm, effect, scope, granted_by) VALUES (?, ?, 'grant', 'all', ?)",
                   (person(db, email)["id"], p, hr["id"]))
    db.commit()
    return person(db, email)


def acc(db, code):
    return finance.account_by_code(db, code)["id"]


def test_amounts_are_exact_paise():
    assert finance.paise("1,250.50") == 125050
    assert finance.paise("99") == 9900
    assert finance.paise("0.05") == 5
    for bad in ("", "-5", "12.345", "abc", "0"):
        with pytest.raises(ValidationError):
            finance.paise(bad)
    assert finance.in_words(125050) == "Rupees One Thousand Two Hundred Fifty and Fifty Paise Only"
    assert finance.in_words(1_23_45_600) == "Rupees One Lakh Twenty Three Thousand Four Hundred Fifty Six Only"


def test_income_counts_at_once_expense_waits_and_nobody_approves_their_own(db):
    acct = grant(db, "esha@test.local", "view_finance", "post_finance")
    boss = grant(db, "manager@test.local", "view_finance", "post_finance", "approve_finance")
    inc = finance.record(db, acct, {"kind": "income", "amount": "50000", "description": "Invoice 1", "account_id": acc(db, "4000"),
                                    "money_account_id": acc(db, "1010")}, TODAY)
    assert finance.get(db, acct, inc)["status"] == "approved"
    exp = finance.record(db, acct, {"kind": "expense", "amount": "1200.50", "description": "Printer ink", "account_id": acc(db, "5400"),
                                    "money_account_id": acc(db, "1010")}, TODAY)
    t = finance.get(db, acct, exp)
    assert t["status"] == "pending" and t["ref_no"] == "EXP-2027-00001"
    assert finance.balance(db, acc(db, "1010")) == 5_000_000            # the expense doesn't count yet
    with pytest.raises(PermissionDenied):
        finance.decide(db, acct, exp, True)                              # an accountant can't approve
    with pytest.raises(ValidationError):
        finance.decide(db, boss, exp, False, "")                          # a rejection needs a reason
    finance.decide(db, boss, exp, True)
    assert finance.balance(db, acc(db, "1010")) == 5_000_000 - 120050
    assert finance.balance(db, acc(db, "5400")) == 120050
    own = finance.record(db, boss, {"kind": "expense", "amount": "10", "description": "Tea", "account_id": acc(db, "5900"),
                                    "money_account_id": acc(db, "1000")}, TODAY)
    hr = person(db, "hr@test.local")
    with pytest.raises(PermissionDenied):
        finance.decide(db, boss, own, True)                               # someone else (HR) can, so he may not
    finance.decide(db, hr, own, True)


def test_void_stops_counting_and_the_books_balance(db):
    hr = person(db, "hr@test.local")
    a = finance.record(db, hr, {"kind": "income", "amount": "1000", "description": "Fee", "account_id": acc(db, "4100"),
                                "money_account_id": acc(db, "1000")}, TODAY)
    finance.record(db, hr, {"kind": "transfer", "amount": "300", "description": "Deposit cash", "debit_account_id": acc(db, "1010"),
                            "credit_account_id": acc(db, "1000")}, TODAY)
    tb = finance.trial_balance(db, hr, TODAY)
    assert tb["balanced"]
    finance.void(db, hr, a, "Entered twice")
    assert finance.get(db, hr, a)["status"] == "void"
    assert finance.trial_balance(db, hr, TODAY)["balanced"]
    with pytest.raises(ValidationError):
        finance.record(db, hr, {"kind": "transfer", "amount": "5", "description": "Bad", "debit_account_id": acc(db, "5100"),
                                "credit_account_id": acc(db, "1000")}, TODAY)


def test_receipts_are_numbered_and_post_income(db):
    acct = grant(db, "esha@test.local", "view_finance", "post_finance")
    r1 = finance.take_payment(db, acct, {"payer": "Sunrise School", "fee_head": "Setup fee", "amount": "7500", "mode": "upi",
                                         "reference": "UPI 123456"}, TODAY)
    r2 = finance.take_payment(db, acct, {"payer": "Walk in", "fee_head": "Document fee", "amount": "500", "mode": "cash"}, TODAY)
    assert finance.receipt(db, acct, r1)["receipt_no"] == "RCT-2027-00001"
    assert finance.receipt(db, acct, r2)["receipt_no"] == "RCT-2027-00002"
    assert finance.balance(db, acc(db, "4100")) == 800000
    with pytest.raises(ValidationError):
        finance.take_payment(db, acct, {"payer": "X Y", "fee_head": "Fee", "amount": "10", "mode": "upi"}, TODAY)   # needs a reference


def test_budget_vs_actual_flags_overspending(db):
    hr = person(db, "hr@test.local")
    finance.set_budget(db, hr, {"account_id": acc(db, "5100"), "year": 2027, "month": 3, "amount": "30000"})
    finance.record(db, hr, {"kind": "expense", "amount": "35000", "description": "Rent", "account_id": acc(db, "5100"),
                            "money_account_id": acc(db, "1010")}, TODAY)
    b = finance.budget_vs_actual(db, hr, 2027, 3)
    row = next(r for r in b["rows"] if r["code"] == "5100")
    assert row["over"] and row["used"] == 117 and row["diff"] == 500000
    pl = finance.profit_and_loss(db, hr, date(2027, 3, 1), TODAY)
    assert pl["total_expense"] == 3_500_000 and pl["net"] == -3_500_000


def test_people_without_finance_access_see_nothing(db, client):
    emp = person(db, "esha@test.local")
    with pytest.raises(PermissionDenied):
        finance.search(db, emp, {})
    with pytest.raises(PermissionDenied):
        finance.record(db, grant(db, "omar@test.local", "view_finance"), {"kind": "income"}, TODAY)
    client.login("esha@test.local")
    assert client.get("/finance").status_code == 403


def test_the_list_is_paged(db):
    hr = person(db, "hr@test.local")
    for i in range(finance.PAGE_SIZE + 5):
        finance.record(db, hr, {"kind": "income", "amount": "1", "description": f"Tiny {i}", "account_id": acc(db, "4200"),
                                "money_account_id": acc(db, "1000")}, TODAY)
    first, second = finance.search(db, hr, {}, 1), finance.search(db, hr, {}, 2)
    assert first["pages"] == 2 and len(first["rows"]) == finance.PAGE_SIZE and len(second["rows"]) == 5


def test_finance_pages_open_for_the_finance_manager(client, db):
    grant(db, "manager@test.local", "view_finance", "post_finance", "approve_finance")
    client.login("manager@test.local")
    for url in ("/finance", "/finance/entries", "/finance/receipts", "/finance/accounts", "/finance/budgets", "/finance/reports",
                "/finance/reports?r=tb"):
        assert client.get(url).status_code == 200, url
