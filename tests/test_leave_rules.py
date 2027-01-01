"""The leave rules from section 3 of the brief. "Today" is 10 March 2027 in these tests."""
from datetime import date

from hrms.leave_rules import casual_credited, casual_entitlement, sick_entitlement, working_days

from .conftest import emp_id


# --- weekends and holidays -------------------------------------------------------

def test_weekend_and_holiday_are_not_counted(client):
    # Thu 25 Mar to Mon 29 Mar 2027: Fri 26 is Good Friday, then Sat and Sun.
    client.login("esha@test.local")
    r = client.apply("casual", "2027-03-25", "2027-03-29")
    assert r.status_code == 201, r.json
    assert r.json["request"]["days"] == 2


def test_dates_that_are_only_weekend_or_holiday_are_refused(client):
    client.login("esha@test.local")
    r = client.apply("sick", "2027-03-26", "2027-03-28")  # Good Friday + weekend
    assert r.status_code == 400
    assert "weekends or company holidays" in r.json["error"]


def test_working_days_helper():
    hol = {date(2027, 1, 26)}
    days = working_days(date(2027, 1, 22), date(2027, 1, 27), hol)  # Fri to Wed, Tue is a holiday
    assert days == [date(2027, 1, 22), date(2027, 1, 25), date(2027, 1, 27)]


# --- casual leave: 1 a month, no carry forward ------------------------------------

def test_casual_is_credited_one_per_month():
    joined = date(2022, 5, 1)
    assert casual_credited(joined, 2027, 1) == 1
    assert casual_credited(joined, 2027, 3) == 3
    assert casual_credited(joined, 2027, 12) == 12


def test_casual_cannot_exceed_what_is_credited_by_then(client):
    # By March, 3 casual days are credited.
    client.login("esha@test.local")
    r = client.apply("casual", "2027-03-15", "2027-03-18")  # Mon to Thu = 4 days
    assert r.status_code == 400
    assert "Not enough casual leave" in r.json["error"]
    r = client.apply("casual", "2027-03-15", "2027-03-17")  # 3 days
    assert r.status_code == 201, r.json


def test_future_month_can_use_credit_that_lands_by_then(client):
    # June leave can use the 6 days credited by June, but an earlier request still counts.
    client.login("esha@test.local")
    assert client.apply("casual", "2027-03-15", "2027-03-16").status_code == 201   # 2 days in March
    assert client.apply("casual", "2027-06-07", "2027-06-11").status_code == 400   # 5 more: 7 > 6
    assert client.apply("casual", "2027-06-07", "2027-06-10").status_code == 201   # 4 more: 6 = 6


def test_no_carry_forward_into_the_new_year(client, monkeypatch):
    # Nothing was used in 2027, but on 1 Jan 2028 only January's credit is there.
    client.login("esha@test.local")
    monkeypatch.setenv("HRMS_TODAY", "2028-01-03")
    bal = client.balance(emp_id(client, "esha@test.local"))
    assert bal["casual"]["credited"] == 1
    client.login("esha@test.local")
    r = client.apply("casual", "2028-01-10", "2028-01-11")
    assert r.status_code == 400


def test_request_cannot_cross_into_next_year(client):
    client.login("esha@test.local")
    r = client.apply("sick", "2027-12-30", "2028-01-03")
    assert r.status_code == 400
    assert "new year" in r.json["error"]


# --- sick leave: 8 on 1 January ---------------------------------------------------

def test_sick_is_eight_from_january_and_cannot_be_exceeded(client):
    client.login("esha@test.local")
    r = client.apply("sick", "2027-04-05", "2027-04-16")  # two weeks = 10 working days
    assert r.status_code == 400
    assert "Not enough sick leave" in r.json["error"]
    r = client.apply("sick", "2027-04-05", "2027-04-14")  # 8 working days
    assert r.status_code == 201, r.json


# --- overlap and reserved balance -------------------------------------------------

def test_overlap_with_pending_or_approved_is_refused(client):
    client.login("esha@test.local")
    first = client.apply("sick", "2027-04-05", "2027-04-07").json["request"]
    r = client.apply("casual", "2027-04-07", "2027-04-08")
    assert r.status_code == 400 and "overlap" in r.json["error"]
    # approved still blocks
    client.login("manager@test.local")
    assert client.post(f"/api/leave/{first['id']}/approve").status_code == 200
    client.login("esha@test.local")
    assert client.apply("casual", "2027-04-06").status_code == 400


def test_overlap_with_rejected_or_cancelled_is_fine(client):
    client.login("esha@test.local")
    req = client.apply("sick", "2027-04-05", "2027-04-07").json["request"]
    client.login("manager@test.local")
    client.post(f"/api/leave/{req['id']}/reject")
    client.login("esha@test.local")
    assert client.apply("sick", "2027-04-06").status_code == 201


def test_pending_requests_reserve_balance(client):
    client.login("esha@test.local")
    assert client.apply("sick", "2027-04-05", "2027-04-09").status_code == 201  # 5 pending
    r = client.apply("sick", "2027-04-12", "2027-04-15")                          # 4 more: 9 > 8
    assert r.status_code == 400
    bal = client.balance(emp_id(client, "esha@test.local"))["sick"]
    assert bal["pending"] == 5 and bal["available"] == 3


# --- cancel and reject give the days back -----------------------------------------

def test_cancel_returns_days(client):
    client.login("esha@test.local")
    req = client.apply("sick", "2027-04-05", "2027-04-09").json["request"]
    assert client.post(f"/api/leave/{req['id']}/cancel").status_code == 200
    bal = client.balance(emp_id(client, "esha@test.local"))["sick"]
    assert bal["pending"] == 0 and bal["available"] == 8


def test_reject_returns_days(client):
    client.login("esha@test.local")
    req = client.apply("casual", "2027-03-15", "2027-03-17").json["request"]
    client.login("manager@test.local")
    assert client.post(f"/api/leave/{req['id']}/reject").status_code == 200
    bal = client.balance(emp_id(client, "esha@test.local"))["casual"]
    assert bal["available"] == 3


def test_employee_cannot_cancel_approved_leave_that_started(client, monkeypatch):
    client.login("esha@test.local")
    req = client.apply("sick", "2027-03-10", "2027-03-12").json["request"]
    client.login("manager@test.local")
    client.post(f"/api/leave/{req['id']}/approve")
    client.login("esha@test.local")
    r = client.post(f"/api/leave/{req['id']}/cancel")
    assert r.status_code == 400 and "already started" in r.json["error"]


# --- mid-year joiners -------------------------------------------------------------

def test_mid_year_joiner_gets_pro_rated_balance():
    joined = date(2027, 7, 10)   # July to December = 6 months
    assert casual_entitlement(joined, 2027) == 6
    assert casual_credited(joined, 2027, 6) == 0
    assert casual_credited(joined, 2027, 7) == 1
    assert sick_entitlement(joined, 2027) == 4          # 8 x 6/12
    assert sick_entitlement(date(2027, 2, 15), 2027) == 7   # 8 x 11/12 = 7.33 -> 7
    assert sick_entitlement(date(2027, 11, 1), 2027) == 1   # 8 x 2/12 = 1.33 -> 1
    assert sick_entitlement(date(2026, 7, 10), 2027) == 8   # joined last year: full


def test_mid_year_joiner_cannot_take_leave_before_joining(client, monkeypatch):
    monkeypatch.setenv("HRMS_TODAY", "2027-08-02")
    client.login("jaya@test.local")
    r = client.apply("casual", "2027-07-05")
    assert r.status_code == 400 and "joining date" in r.json["error"]
    bal = client.balance(emp_id(client, "jaya@test.local"))
    assert bal["casual"]["credited"] == 2 and bal["sick"]["entitlement"] == 4
