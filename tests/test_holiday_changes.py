"""Leave adjustments can be undone, and HR can change a holiday for chosen people. Today is 2027-03-10."""
from datetime import date

import pytest

from hrms import attendance, holidays, leave, workplace
from hrms.db import connect
from hrms.errors import PermissionDenied, ValidationError
from hrms.leave_rules import get_balance, holiday_dates, optional_dates

TODAY = date(2027, 3, 10)


@pytest.fixture
def db(app):
    conn = connect(app.config["DATABASE"])
    conn.execute("INSERT OR IGNORE INTO holidays (date, name, optional) VALUES ('2027-03-22', 'Holi', 0)")
    conn.execute("INSERT OR IGNORE INTO holidays (date, name, optional) VALUES ('2027-04-14', 'Ambedkar Jayanti', 1)")
    conn.commit()
    yield conn, {r["email"].split("@")[0]: r for r in conn.execute("SELECT * FROM employees")}
    conn.close()


def _left(conn, emp, t="casual"):
    return get_balance(conn, emp, t, TODAY).available


def test_take_away_and_undo(db):
    conn, p = db
    hr, esha = p["hr"], p["esha"]
    start = _left(conn, esha)
    leave.adjust(conn, hr, esha["id"], {"leave_type": "casual", "days": "12", "direction": "add", "reason": "Long weekend bonus"}, TODAY)
    assert _left(conn, esha) == start + 12
    leave.adjust(conn, hr, esha["id"], {"leave_type": "casual", "days": "2", "direction": "take", "reason": "Wrong credit"}, TODAY)
    assert _left(conn, esha) == start + 10
    log = leave.adjustment_log(conn, hr, esha["id"])
    added = next(a for a in log if a["days"] == 12)
    with pytest.raises(ValidationError):
        leave.remove_adjustment(conn, hr, added["id"], "", TODAY)          # needs a reason
    with pytest.raises(PermissionDenied):
        leave.remove_adjustment(conn, esha, added["id"], "mine", TODAY)
    leave.remove_adjustment(conn, hr, added["id"], "Given by mistake", TODAY)
    assert _left(conn, esha) == start - 2
    with pytest.raises(ValidationError, match="already"):
        leave.remove_adjustment(conn, hr, added["id"], "again", TODAY)


def test_call_people_in_on_a_holiday(db):
    conn, p = db
    hr, esha, manny = p["hr"], p["esha"], p["manager"]
    with pytest.raises(PermissionDenied):
        holidays.override(conn, esha, {"date": "2027-03-22", "action": "work", "target": "everyone", "reason": "x x x"}, TODAY)
    with pytest.raises(ValidationError, match="isn't a holiday"):
        holidays.override(conn, hr, {"date": "2027-03-23", "action": "work", "target": "everyone", "reason": "release"}, TODAY)
    res = holidays.override(conn, hr, {"date": "2027-03-22", "action": "work", "target": "team", "manager_id": str(manny["id"]),
                                       "reason": "Release weekend"}, TODAY)
    assert esha["name"] in res["done"] and manny["name"] not in res["done"]
    assert date(2027, 3, 22) not in holiday_dates(conn, esha["id"])
    assert date(2027, 3, 22) in holiday_dates(conn, p["omar"]["id"])           # others keep the holiday
    attendance.check_working_day(conn, esha, date(2027, 3, 22))                  # it's a working day for Esha now
    with pytest.raises(ValidationError):
        attendance.check_working_day(conn, p["omar"], date(2027, 3, 22))
    # undo for everyone in that change
    assert holidays.remove_group(conn, hr, "2027-03-22", "work", "Release weekend", TODAY) == len(res["done"])
    assert date(2027, 3, 22) in holiday_dates(conn, esha["id"])


def test_take_optional_holiday_away_and_give_a_day_off(db):
    conn, p = db
    hr, esha, omar = p["hr"], p["esha"], p["omar"]
    holidays.override(conn, hr, {"date": "2027-04-14", "action": "work", "target": "people",
                                 "employee_ids": [str(esha["id"])], "reason": "Client audit that week"}, TODAY)
    assert date(2027, 4, 14) not in optional_dates(conn, esha["id"])
    with pytest.raises(Exception, match="optional holiday list"):
        leave.apply(conn, esha, {"leave_type": "optional", "start_date": "2027-04-14", "end_date": "2027-04-14",
                                 "reason": "Festival"}, TODAY)
    res = holidays.override(conn, hr, {"date": "2027-03-24", "action": "off", "name": "Office shift day", "target": "people",
                                       "employee_ids": [str(omar["id"])], "reason": "Office moving to the new floor"}, TODAY)
    assert res["done"] == [omar["name"]]
    assert holiday_dates(conn, omar["id"])[date(2027, 3, 24)] == "Office shift day"
    with pytest.raises(ValidationError, match="holiday for you"):
        workplace.wfh_apply(conn, omar, {"date": "2027-03-24"}, TODAY)
    oid = holidays.overrides(conn, 2027, omar["id"])[0]["id"]
    holidays.remove_override(conn, hr, oid, TODAY)
    assert date(2027, 3, 24) not in holiday_dates(conn, omar["id"])


def test_holidays_page(client):
    client.login("hr@test.local")
    r = client.c.get("/holidays")
    assert r.status_code == 200 and b"Change a holiday for some people" in r.data
    client.login("esha@test.local")
    assert b"Change a holiday for some people" not in client.c.get("/holidays").data
