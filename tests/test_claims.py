"""Expense claims and assets. Today is 2027-03-10. Esha reports to Manny; Omar reports to Hana (HR)."""
from datetime import date

import pytest

from hrms import claims, payroll
from hrms.db import connect
from hrms.errors import NotFound, PermissionDenied, ValidationError

TODAY = date(2027, 3, 10)
PNG = ("r.png", b"\x89PNG\r\n\x1a\n" + b"0" * 100)


@pytest.fixture
def db(app):
    conn = connect(app.config["DATABASE"])
    yield conn, {r["email"].split("@")[0]: r for r in conn.execute("SELECT * FROM employees")}
    conn.close()


def test_claim_rules(db):
    conn, p = db
    esha = p["esha"]
    ok = {"category": "Travel", "amount": "1800", "spent_on": "2027-03-05", "description": "Cab to the client office"}
    with pytest.raises(ValidationError, match="receipt"):
        claims.claim(conn, esha, ok, TODAY)                                   # over ₹500 needs a receipt
    with pytest.raises(ValidationError, match="60 days"):
        claims.claim(conn, esha, {**ok, "spent_on": "2026-12-01"}, TODAY, PNG)
    with pytest.raises(ValidationError, match="already spent"):
        claims.claim(conn, esha, {**ok, "spent_on": "2027-03-11"}, TODAY, PNG)
    small = claims.claim(conn, esha, {**ok, "amount": "300"}, TODAY)          # small ones need no receipt
    assert small


def test_manager_approves_hr_pays_and_payslip_shows_it(db):
    conn, p = db
    esha, manny, hr, omar = p["esha"], p["manager"], p["hr"], p["omar"]
    cid = claims.claim(conn, esha, {"category": "Travel", "amount": "1800", "spent_on": "2027-03-05",
                                    "description": "Cab to the client office"}, TODAY, PNG)
    with pytest.raises(PermissionDenied):
        claims.decide(conn, esha, cid, True)                                  # not your own
    with pytest.raises(PermissionDenied):
        claims.decide(conn, omar, cid, True)                                  # not your team
    with pytest.raises(PermissionDenied):
        claims.mark_paid(conn, manny, cid, TODAY)                             # HR pays
    claims.decide(conn, manny, cid, True)
    claims.mark_paid(conn, hr, cid, TODAY)
    assert claims.paid_in_month(conn, esha["id"], 2027, 3) == 1800
    # the receipt opens for the person, their approver and HR, not for others
    assert claims.receipt_path(conn, manny, cid).exists()
    with pytest.raises(PermissionDenied):
        claims.receipt_path(conn, omar, cid)


def test_claim_above_the_limit_goes_to_hr(db):
    conn, p = db
    cid = claims.claim(conn, p["esha"], {"category": "Food while travelling", "amount": "2400", "spent_on": "2027-03-04",
                                         "description": "Team dinner on the Pune trip"}, TODAY, PNG)
    with pytest.raises(PermissionDenied, match="HR decides"):
        claims.decide(conn, p["manager"], cid, True)
    with pytest.raises(ValidationError):
        claims.decide(conn, p["hr"], cid, False, "")                          # a rejection needs a reason
    claims.decide(conn, p["hr"], cid, False, "Over the food limit, claim the rest as client meeting")
    assert conn.execute("SELECT status FROM expense_claims WHERE id = ?", (cid,)).fetchone()[0] == "rejected"


def test_assets_assign_return_and_history(db):
    conn, p = db
    hr, esha = p["hr"], p["esha"]
    with pytest.raises(PermissionDenied):
        claims.add_asset(conn, esha, {"kind": "Laptop", "name": "Dell"})
    aid = claims.add_asset(conn, hr, {"kind": "Laptop", "name": "Dell Latitude 5440", "serial": "ABC123"})
    tag = conn.execute("SELECT tag FROM assets WHERE id = ?", (aid,)).fetchone()[0]
    assert tag.startswith("NW-LAP-")
    claims.assign(conn, hr, aid, esha["id"], TODAY, "with charger")
    with pytest.raises(ValidationError):
        claims.assign(conn, hr, aid, p["omar"]["id"], TODAY)                  # it's with Esha already
    assert [a["id"] for a in claims.assets_of(conn, esha, esha["id"])] == [aid]
    with pytest.raises(ValidationError):
        claims.take_back(conn, hr, aid, "retired", "")                        # retiring needs a reason
    claims.take_back(conn, hr, aid, "repair", "Keyboard stopped working")
    assert [e["action"] for e in claims.history(conn, hr, aid)] == ["sent_to_repair", "assigned", "added"]
    with pytest.raises(PermissionDenied):
        claims.list_assets(conn, esha)


def test_pages_render(client):
    for email in ("hr@test.local", "manager@test.local", "esha@test.local"):
        client.login(email)
        for url in ("/expenses", "/assets", "/expenses?tab=team&status=pending"):
            assert client.c.get(url).status_code == 200, (email, url)
