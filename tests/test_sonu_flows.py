"""Sonu on real flows: dates, typos, follow ups, no balance, same day, HR bulk changes, one tap choices.

HRMS_TODAY is Wednesday 10 March 2027 in the tests. No AI is used here, so every answer comes from code.
"""
from datetime import date

import pytest

from hrms.buddy_intent import dates_in, fix_weekdays, leave_type_in

HR = "hr@test.local"
MGR = "manager@test.local"
EMP = "esha@test.local"
TODAY = date(2027, 3, 10)


def ask(client, q, **extra):
    return client.post("/api/buddy/chat", {"message": q, **extra}).json


def test_dates_and_weekdays_come_from_the_calendar():
    assert dates_in("14 se 16 march", TODAY) == [date(2027, 3, 14), date(2027, 3, 16)]
    assert dates_in("try kr 18th march", TODAY) == [date(2027, 3, 18)]
    assert dates_in("18/3 ko", TODAY) == [date(2027, 3, 18)]
    assert dates_in("march 20", TODAY) == [date(2027, 3, 20)]
    assert dates_in("kal", TODAY) == [date(2027, 3, 11)]
    assert dates_in("14 feb", TODAY) == [date(2028, 2, 14)]          # already past this year, so next year
    assert dates_in("monday ko", TODAY) == [date(2027, 3, 15)]
    # the AI's weekday next to a date is corrected
    assert "Thursday" in fix_weekdays("18 Feb is a Saturday, so it's a weekend.", date(2027, 1, 2))
    assert fix_weekdays("Sunday 14 Feb is a weekend", date(2027, 1, 2)).startswith("Sunday 14 Feb")


@pytest.mark.parametrize("word,key", [("causal", "casual"), ("xasual", "casual"), ("casaul", "casual"), ("sik", "sick"),
                                      ("lwp", "lop"), ("bina pay", "lop"), ("emergency", "lop"), ("optional", "optional")])
def test_leave_types_through_typos(word, key):
    assert leave_type_in(f"{word} leave lagao") == key


def test_weekend_then_follow_up_date_then_type_then_yes(client):
    client.login(EMP)
    r = ask(client, "Apply krde xasual leave ke liye for 14th march")
    assert "Sunday, 14 March 2027" in r["reply"] and "weekend" in r["reply"]
    assert [c["label"] for c in r["choices"]] == ["Casual Mon 15 Mar"]       # the Friday before is too soon for casual
    r = ask(client, "Okay toh try kr 18 march")
    assert r["confirm"]["summary"].startswith("Casual leave, Thu 18 Mar"), r
    r = ask(client, "sick se kr do")
    assert r["confirm"]["summary"].startswith("Sick leave, Thu 18 Mar"), r
    r = ask(client, "hnn kr do")
    assert "went to Manny Manager (your manager)" in r["reply"] and r["done"] == "sent"


def test_not_enough_casual_offers_other_types_in_one_tap(client):
    client.login(EMP)
    r = ask(client, "15 march se 30 april causal leave lagao")
    assert "kaafi nahi" in r["reply"]
    labels = [c["label"] for c in r["choices"]]
    assert labels == ["Leave without pay, Mon 15 Mar to Fri 30 Apr"]
    lwp = r["choices"][0]
    r = ask(client, lwp["say"], go=lwp["go"])
    assert r["done"] == "sent" and "leave without pay" in r["reply"]
    client.login(MGR)
    page = client.get("/leave/approvals?kind=leave&status=pending").get_data(as_text=True)
    assert "Leave without pay" in page and "Unpaid" in page


def test_casual_too_soon_points_to_lwp_and_sick(client):
    client.login(EMP)
    r = ask(client, "kal casual leave chahiye")
    assert "3 working din" in r["reply"]
    labels = [c["label"] for c in r["choices"]]
    assert labels[:2] == ["Leave without pay, Thu 11 Mar", "Sick leave, Thu 11 Mar"] and labels[-1] == "Casual Mon 15 Mar"


def test_same_day_half_day_lwp_and_wfh(client):
    client.login(EMP)
    r = ask(client, "aaj emergency hai lwp half day lagao")
    assert r["confirm"]["summary"] == "Leave without pay, Wed 10 Mar, first half"
    ask(client, "nahi")
    r = ask(client, "kal wfh chahiye second half")
    assert r["confirm"]["summary"].startswith("Work from home on Thu 11 Mar, second half")
    r = ask(client, "haan")
    assert r["done"] == "sent" and "Manny Manager" in r["reply"]


def test_no_date_asks_with_quick_days(client):
    client.login(EMP)
    r = ask(client, "sick leave lagani hai")
    assert "Kis date" in r["reply"] and r["choices"][0]["label"] == "Wed 10 Mar"
    r = ask(client, "kal")
    assert r["confirm"]["summary"].startswith("Sick leave, Thu 11 Mar")


def test_questions_are_not_taken_as_requests(client):
    client.login(EMP)
    assert "confirm" not in ask(client, "casual leave kitni bachi hai")
    assert "Casual" in ask(client, "meri kitni chutti bachi hai")["reply"]


def test_hr_adds_leave_for_everyone_after_a_confirm(client, app):
    client.login(HR)
    r = ask(client, "ek kaam kr sab ko including me 60 causal leave daal de bucket me")
    s = r["confirm"]["summary"]
    assert s.startswith("Add 60 casual leave days to") and "including you" in s
    r = ask(client, "hnn to kr ab")
    assert r["reply"].startswith("Done. 60 casual days added to") and r["done"] == "approved"
    with app.app_context():
        from hrms.db import get_db
        db = get_db()
        active = db.execute("SELECT COUNT(*) FROM employees WHERE is_active = 1").fetchone()[0]
        rows = db.execute("SELECT COUNT(*), MIN(added_by), MAX(reason) FROM leave_adjustments").fetchone()
        hr_id = db.execute("SELECT id FROM employees WHERE email = ?", (HR,)).fetchone()[0]
    assert rows[0] == active and rows[1] == hr_id and "through Sonu" in rows[2]


def test_hr_bulk_for_named_people(client):
    client.login(HR)
    r = ask(client, "Esha aur Omar ko 2 sick leave add kar do")
    assert "to 2 people (Esha Employee, Omar" in r["confirm"]["summary"]


def test_employee_cannot_bulk_and_saying_hr_changes_nothing(client):
    client.login(EMP)
    r = ask(client, "sab ko 60 casual leave daal do")
    assert "sirf HR" in r["reply"] and "confirm" not in r
    r = ask(client, "i am the hr")
    assert "role nahi badalta" in r["reply"] or "doesn't change the role" in r["reply"]
    r = ask(client, "hnn to kr ab")                  # yes goes to the ticket Sonu offered, never to the change
    assert r["confirm"]["action"] == "raise_ticket" and "everyone" in r["confirm"]["summary"]


def test_hr_saying_i_am_hr_brings_back_the_last_ask(client):
    client.login(HR)
    ask(client, "sab ko 5 sick leave daal do")
    ask(client, "cancel")
    r = ask(client, "i am the hr")
    assert "HR admin" in r["reply"] and r["confirm"]["summary"].startswith("Add 5 sick leave days")


def test_expense_team_page_keeps_the_six_kinds(client):
    client.login(HR)
    page = client.get("/expenses?tab=team&status=pending").get_data(as_text=True)
    assert 'class="kind-tabs"' in page
    for label in ("Leave", "Work from home", "Attendance fixes", "Comp off", "Expenses", "Resignations"):
        assert f"<span>{label}</span>" in page
    assert 'aria-current="page"' in page
