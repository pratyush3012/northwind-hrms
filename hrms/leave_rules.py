"""Leave rules from section 3 of the brief. Plain code, no AI.

Every rule lives here so it can be read (and tested) in one place:

* Casual leave: 12 a year, 1 credited on the 1st of each month, no carry forward.
* Sick leave: 8 a year, all credited on 1 January.
* Weekends and company holidays are not counted as leave days.
* A request may not overlap another pending or approved request.
* A request may not exceed the balance; pending requests hold (reserve) days.
* Someone who joins mid-year gets a pro-rated balance.
* Cancelling or rejecting a request gives the days back.

Decisions where the brief was open are written in README.md ("Leave rule decisions").
"""
from __future__ import annotations

import calendar
import math
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

CASUAL_PER_YEAR = 12
SICK_PER_YEAR = 8
LEAVE_TYPES = ("casual", "sick")
ACTIVE_STATUSES = ("pending", "approved")  # these hold days; rejected/cancelled don't


# ---------------------------------------------------------------- working days

def holiday_dates(conn: sqlite3.Connection) -> dict[date, str]:
    rows = conn.execute("SELECT date, name FROM holidays").fetchall()
    return {date.fromisoformat(r["date"]): r["name"] for r in rows}


def is_weekend(d: date) -> bool:
    return d.weekday() >= 5  # Saturday = 5, Sunday = 6


def working_days(start: date, end: date, holidays: dict[date, str] | set[date]) -> list[date]:
    """Days between start and end (inclusive) that count as leave days."""
    days = []
    d = start
    while d <= end:
        if not is_weekend(d) and d not in holidays:
            days.append(d)
        d += timedelta(days=1)
    return days


# ------------------------------------------------------------------ entitlement

def _round_half_up(x: float) -> int:
    return int(math.floor(x + 0.5))


def first_credit_month(join_date: date, year: int) -> int | None:
    """Month from which casual leave is credited in `year` (None = not employed)."""
    if join_date.year > year:
        return None
    if join_date.year < year:
        return 1
    return join_date.month  # the joining month counts


def casual_credited(join_date: date, year: int, month: int) -> int:
    """Casual days credited by the end of `month` of `year` (credit lands on the 1st)."""
    start = first_credit_month(join_date, year)
    if start is None or month < start:
        return 0
    return min(CASUAL_PER_YEAR, month - start + 1)


def casual_entitlement(join_date: date, year: int) -> int:
    """Casual days credited over the whole year."""
    return casual_credited(join_date, year, 12)


def sick_entitlement(join_date: date, year: int) -> int:
    """8 on 1 January. A mid-year joiner gets 8 x (months left incl. joining month) / 12,
    rounded to the nearest whole day (half rounds up)."""
    start = first_credit_month(join_date, year)
    if start is None:
        return 0
    if start == 1:
        return SICK_PER_YEAR
    months_left = 12 - start + 1
    return _round_half_up(SICK_PER_YEAR * months_left / 12)


# --------------------------------------------------------------------- balances

@dataclass
class Balance:
    leave_type: str
    year: int
    entitlement: int      # credited over the whole year
    credited: int         # credited so far (as of `as_of`)
    used: int             # approved
    pending: int          # pending (reserved)
    available: int        # what can be booked now, starting this month

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def _requests_in_year(conn, employee_id: int, leave_type: str, year: int, exclude_id=None):
    rows = conn.execute(
        """SELECT id, start_date, end_date, days, status FROM leave_requests
           WHERE employee_id = ? AND leave_type = ? AND status IN ('pending', 'approved')
             AND substr(start_date, 1, 4) = ?""",
        (employee_id, leave_type, str(year)),
    ).fetchall()
    return [r for r in rows if r["id"] != exclude_id]


def _casual_room(join_date: date, year: int, booked: list[tuple[int, int]], from_month: int) -> int:
    """How many more casual days can start in `from_month` without any month going negative.

    Casual days are spent from credits that have landed by the month the leave starts.
    `booked` is a list of (start_month, days) for pending + approved casual requests.
    A request starting in month s uses credit from every month m >= s, so the room is the
    smallest (credited by m - booked starting on or before m) over m = s..12.
    """
    room = None
    for m in range(from_month, 13):
        used_by_m = sum(days for start_m, days in booked if start_m <= m)
        left = casual_credited(join_date, year, m) - used_by_m
        room = left if room is None else min(room, left)
    return max(0, room if room is not None else 0)


def get_balance(conn, employee: sqlite3.Row, leave_type: str, as_of: date) -> Balance:
    join = date.fromisoformat(employee["join_date"])
    year = as_of.year
    reqs = _requests_in_year(conn, employee["id"], leave_type, year)
    used = sum(r["days"] for r in reqs if r["status"] == "approved")
    pending = sum(r["days"] for r in reqs if r["status"] == "pending")
    if leave_type == "casual":
        entitlement = casual_entitlement(join, year)
        credited = casual_credited(join, year, as_of.month)
        booked = [(date.fromisoformat(r["start_date"]).month, r["days"]) for r in reqs]
        available = _casual_room(join, year, booked, as_of.month)
    else:
        entitlement = sick_entitlement(join, year)
        credited = entitlement if join <= as_of or join.year < year else 0
        available = max(0, entitlement - used - pending)
    return Balance(leave_type, year, entitlement, credited, used, pending, available)


# ------------------------------------------------------------------- validation

class LeaveRuleError(ValueError):
    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.message = message
        self.field = field


def check_new_request(conn, employee: sqlite3.Row, leave_type: str, start: date, end: date,
                      exclude_id: int | None = None) -> int:
    """Check every rule for a new request. Returns the number of leave days.

    Raises LeaveRuleError with a message a person can act on.
    """
    if leave_type not in LEAVE_TYPES:
        raise LeaveRuleError("Leave type must be casual or sick.", "leave_type")
    if end < start:
        raise LeaveRuleError("End date can't be before the start date.", "end_date")
    if start.year != end.year:
        raise LeaveRuleError(
            "A request can't cross into a new year, because balances reset on 1 January. "
            "Please split it into two requests.", "end_date")
    join = date.fromisoformat(employee["join_date"])
    if start < join:
        raise LeaveRuleError(
            f"Leave can't start before the joining date ({join.isoformat()}).", "start_date")

    holidays = holiday_dates(conn)
    days = working_days(start, end, holidays)
    if not days:
        raise LeaveRuleError(
            "These dates are all weekends or company holidays, so no leave is needed.", "start_date")
    n = len(days)

    overlap = conn.execute(
        """SELECT id, start_date, end_date, status, leave_type FROM leave_requests
           WHERE employee_id = ? AND status IN ('pending', 'approved')
             AND start_date <= ? AND end_date >= ? AND id != ?
           ORDER BY start_date LIMIT 1""",
        (employee["id"], end.isoformat(), start.isoformat(), exclude_id or -1),
    ).fetchone()
    if overlap:
        raise LeaveRuleError(
            f"These dates overlap your {overlap['status']} {overlap['leave_type']} leave "
            f"from {overlap['start_date']} to {overlap['end_date']}.", "start_date")

    year = start.year
    reqs = _requests_in_year(conn, employee["id"], leave_type, year, exclude_id)
    if leave_type == "sick":
        ent = sick_entitlement(join, year)
        held = sum(r["days"] for r in reqs)
        left = ent - held
        if n > left:
            raise LeaveRuleError(
                f"Not enough sick leave: this request needs {n} day(s), and {max(left, 0)} of "
                f"your {ent} for {year} are left (pending requests count as used).", "leave_type")
    else:
        booked = [(date.fromisoformat(r["start_date"]).month, r["days"]) for r in reqs]
        room = _casual_room(join, year, booked, start.month)
        if n > room:
            credited = casual_credited(join, year, start.month)
            month_name = calendar.month_name[start.month]
            raise LeaveRuleError(
                f"Not enough casual leave: this request needs {n} day(s), but only {room} can be "
                f"booked for {month_name} {year}. By then you'll have {credited} day(s) credited "
                f"(1 a month), and pending or approved requests already hold some of them.",
                "leave_type")
    return n
