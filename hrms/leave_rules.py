"""Leave rules from section 3 of the brief. Plain code, no AI.

Every rule lives here so it can be read (and tested) in one place:

* Casual leave: 12 a year, 1 credited on the 1st of each month, no carry forward.
* Sick leave: 8 a year, all credited on 1 January.
* Weekends and company holidays are not counted as leave days.
* A request may not overlap another pending or approved request.
* A request may not exceed the balance; pending requests hold (reserve) days.
* Someone who joins mid-year gets a pro-rated balance.
* Cancelling or rejecting a request gives the days back.

Beyond the brief (see README, "More leave types"): half days for casual, sick and leave without pay,
maternity, paternity, bereavement, marriage, optional holidays, leave without pay (LWP, internal key
"lop", allowed for the same day) and sabbatical, and
HR adjustments that add days to or take days from a person's leave for a year.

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
# Leave types beyond the brief's two. days: "working" skips weekends and holidays, "calendar" counts
# every day (as the Maternity Benefit Act does). Caps are in days; HR adjustments add to them.
EXTRA_TYPES = {
    "maternity": {"label": "Maternity", "days": "calendar", "per_year": 182, "min_service": 80,
                  "note": "26 weeks, paid (Maternity Benefit Act). After 80 days of service."},
    "paternity": {"label": "Paternity", "days": "working", "per_year": 5,
                  "note": "5 working days a year, paid, around a birth or adoption."},
    "bereavement": {"label": "Bereavement", "days": "working", "per_year": 5, "per_request": 3,
                    "note": "Up to 3 working days each time, 5 a year, paid."},
    "marriage": {"label": "Marriage", "days": "working", "per_employment": 5, "min_service": 90,
                 "note": "5 working days once while you work here, paid. After 3 months."},
    "optional": {"label": "Optional holiday", "days": "working", "per_year": 2, "only_optional": True,
                 "note": "Pick 2 days a year from the optional holiday list."},
    "lop": {"label": "Leave without pay", "short": "LWP", "days": "working", "unpaid": True, "half": True,
            "note": "Unpaid, for emergencies: you can ask for today, even a half day. It doesn't use any "
                    "leave balance, and the day is cut from that month's pay."},
    "sabbatical": {"label": "Sabbatical", "days": "calendar", "per_request": 90, "per_employment": 90,
                   "min_service": 1095, "unpaid": True, "hr_only": True,
                   "note": "Unpaid break of up to 90 days, after 3 years. HR approves it."},
}
BASE_TYPES = ("casual", "sick")
LEAVE_TYPES = BASE_TYPES + tuple(EXTRA_TYPES)
HALF_DAY_TYPES = ("casual", "sick", "lop")
LABELS = {"casual": "Casual", "sick": "Sick", **{k: v["label"] for k, v in EXTRA_TYPES.items()}}
UNPAID = {k for k, v in EXTRA_TYPES.items() if v.get("unpaid")}
ACTIVE_STATUSES = ("pending", "approved")  # these hold days; rejected/cancelled don't


# ---------------------------------------------------------------- working days

def _overrides(conn, employee_id):
    if employee_id is None:
        return []
    try:
        return conn.execute("SELECT date, action, name FROM holiday_overrides WHERE employee_id = ? AND removed_at IS NULL",
                            (employee_id,)).fetchall()
    except sqlite3.OperationalError:     # a database from before holiday changes existed
        return []


def holiday_dates(conn: sqlite3.Connection, employee_id: int | None = None) -> dict[date, str]:
    """Company holidays everyone gets. Optional holidays are not in here: they're working days
    unless the person books one as optional leave. With employee_id, HR's changes for that person
    count too: a holiday they were called in for drops out, a day off given to them comes in."""
    rows = conn.execute("SELECT date, name FROM holidays WHERE COALESCE(optional, 0) = 0").fetchall()
    out = {date.fromisoformat(r["date"]): r["name"] for r in rows}
    for o in _overrides(conn, employee_id):
        d = date.fromisoformat(o["date"])
        if o["action"] == "work":
            out.pop(d, None)
        else:
            out[d] = o["name"] or "Day off"
    return out


def optional_dates(conn: sqlite3.Connection, employee_id: int | None = None) -> dict[date, str]:
    rows = conn.execute("SELECT date, name FROM holidays WHERE optional = 1").fetchall()
    out = {date.fromisoformat(r["date"]): r["name"] for r in rows}
    for o in _overrides(conn, employee_id):
        d = date.fromisoformat(o["date"])
        if o["action"] == "work" or (o["action"] == "off" and d in out):
            out.pop(d, None)
    return out


def adjustments(conn, employee_id: int, leave_type: str, year: int) -> dict[int, float]:
    """HR adjustments for a year, by the month they were made in (month -> days, can be negative)."""
    out: dict[int, float] = {}
    for r in conn.execute("""SELECT month, SUM(days) AS d FROM leave_adjustments WHERE employee_id = ?
                             AND leave_type = ? AND year = ? AND removed_at IS NULL GROUP BY month""", (employee_id, leave_type, year)):
        out[int(r["month"])] = float(r["d"] or 0)
    return out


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


def _casual_room(join_date: date, year: int, booked: list[tuple[int, int]], from_month: int,
                 extra: dict[int, float] | None = None) -> float:
    """How many more casual days can start in `from_month` without any month going negative.

    Casual days are spent from credits that have landed by the month the leave starts.
    `booked` is a list of (start_month, days) for pending + approved casual requests.
    A request starting in month s uses credit from every month m >= s, so the room is the
    smallest (credited by m - booked starting on or before m) over m = s..12.
    """
    room = None
    for m in range(from_month, 13):
        used_by_m = sum(days for start_m, days in booked if start_m <= m)
        added = sum(d for am, d in (extra or {}).items() if am <= m)
        left = casual_credited(join_date, year, m) + added - used_by_m
        room = left if room is None else min(room, left)
    room = max(0, room if room is not None else 0)
    return int(room) if float(room).is_integer() else room


def _n(x):
    """2.0 -> 2, 1.5 -> 1.5, so whole days read as whole days."""
    x = round(float(x), 2)
    return int(x) if x.is_integer() else x


def get_balance(conn, employee: sqlite3.Row, leave_type: str, as_of: date) -> Balance:
    join = date.fromisoformat(employee["join_date"])
    year = as_of.year
    reqs = _requests_in_year(conn, employee["id"], leave_type, year)
    used = sum(r["days"] for r in reqs if r["status"] == "approved")
    pending = sum(r["days"] for r in reqs if r["status"] == "pending")
    adj = adjustments(conn, employee["id"], leave_type, year)
    if leave_type == "casual":
        entitlement = casual_entitlement(join, year) + sum(adj.values())
        credited = casual_credited(join, year, as_of.month) + sum(d for m, d in adj.items() if m <= as_of.month)
        booked = [(date.fromisoformat(r["start_date"]).month, r["days"]) for r in reqs]
        available = _casual_room(join, year, booked, as_of.month, adj)
    elif leave_type == "sick":
        entitlement = sick_entitlement(join, year) + sum(adj.values())
        credited = entitlement if join <= as_of or join.year < year else 0
        available = max(0, entitlement - used - pending)
    else:
        cfg = EXTRA_TYPES[leave_type]
        if cfg.get("per_employment"):
            allr = conn.execute("""SELECT status, days FROM leave_requests WHERE employee_id = ? AND leave_type = ?
                                   AND status IN ('pending', 'approved')""", (employee["id"], leave_type)).fetchall()
            used = sum(r["days"] for r in allr if r["status"] == "approved")
            pending = sum(r["days"] for r in allr if r["status"] == "pending")
        cap = cfg.get("per_year") or cfg.get("per_employment")
        if cap is None:                      # leave without pay has no limit
            entitlement = credited = available = None
        else:
            entitlement = credited = cap + sum(adj.values())
            available = max(0, entitlement - used - pending)
    f = lambda x: None if x is None else _n(x)
    return Balance(leave_type, year, f(entitlement), f(credited), _n(used), _n(pending), f(available))


# ------------------------------------------------------------------- validation

class LeaveRuleError(ValueError):
    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.message = message
        self.field = field


def check_new_request(conn, employee: sqlite3.Row, leave_type: str, start: date, end: date,
                      exclude_id: int | None = None, half: str | None = None) -> float:
    """Check every rule for a new request. Returns the number of leave days (0.5 for a half day).

    Raises LeaveRuleError with a message a person can act on.
    """
    if leave_type not in LEAVE_TYPES:
        raise LeaveRuleError("Pick a leave type from the list.", "leave_type")
    if end < start:
        raise LeaveRuleError("End date can't be before the start date.", "end_date")
    if half:
        if half not in ("first", "second"):
            raise LeaveRuleError("A half day is the first half or the second half.", "half")
        if leave_type not in HALF_DAY_TYPES:
            raise LeaveRuleError(f"{LABELS[leave_type]} leave is taken in full days.", "half")
        if end != start:
            raise LeaveRuleError("A half day is for one date. Pick the same start and end day.", "end_date")
    if leave_type in EXTRA_TYPES:
        n = _check_extra(conn, employee, leave_type, start, end, exclude_id)
        return 0.5 if half else n
    if start.year != end.year:
        raise LeaveRuleError(
            "A request can't cross into a new year, because balances reset on 1 January. "
            "Please split it into two requests.", "end_date")
    join = date.fromisoformat(employee["join_date"])
    if start < join:
        raise LeaveRuleError(
            f"Leave can't start before the joining date ({join.isoformat()}).", "start_date")

    holidays = holiday_dates(conn, employee["id"])
    days = working_days(start, end, holidays)
    if not days:
        raise LeaveRuleError(
            "These dates are all weekends or company holidays, so no leave is needed.", "start_date")
    n = 0.5 if half else len(days)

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
        ent = _n(sick_entitlement(join, year) + sum(adjustments(conn, employee["id"], "sick", year).values()))
        held = sum(r["days"] for r in reqs)
        left = ent - held
        if n > left:
            raise LeaveRuleError(
                f"Not enough sick leave: this request needs {_n(n)} day(s), and {_n(max(left, 0))} of "
                f"your {ent} for {year} are left (pending requests count as used).", "leave_type")
    else:
        booked = [(date.fromisoformat(r["start_date"]).month, r["days"]) for r in reqs]
        room = _casual_room(join, year, booked, start.month, adjustments(conn, employee["id"], "casual", year))
        if n > room:
            credited = casual_credited(join, year, start.month)
            month_name = calendar.month_name[start.month]
            raise LeaveRuleError(
                f"Not enough casual leave: this request needs {_n(n)} day(s), but only {room} can be "
                f"booked for {month_name} {year}. By then you'll have {credited} day(s) credited "
                f"(1 a month), and pending or approved requests already hold some of them.",
                "leave_type")
    return n


def _overlap(conn, employee, start: date, end: date, exclude_id):
    return conn.execute(
        """SELECT id, start_date, end_date, status, leave_type FROM leave_requests
           WHERE employee_id = ? AND status IN ('pending', 'approved')
             AND start_date <= ? AND end_date >= ? AND id != ?
           ORDER BY start_date LIMIT 1""",
        (employee["id"], end.isoformat(), start.isoformat(), exclude_id or -1),
    ).fetchone()


def _check_extra(conn, employee, leave_type: str, start: date, end: date, exclude_id) -> float:
    """Rules for the leave types beyond casual and sick."""
    cfg = EXTRA_TYPES[leave_type]
    label = cfg["label"]
    join = date.fromisoformat(employee["join_date"])
    if start < join:
        raise LeaveRuleError(f"Leave can't start before the joining date ({join.isoformat()}).", "start_date")
    if cfg["days"] == "working" and start.year != end.year:
        raise LeaveRuleError("A request can't cross into a new year. Please split it into two requests.", "end_date")
    if cfg.get("min_service") and (start - join).days < cfg["min_service"]:
        need = cfg["min_service"]
        when = "3 years" if need >= 1095 else ("3 months" if need == 90 else f"{need} days")
        raise LeaveRuleError(f"{label} leave can be taken after {when} of service.", "leave_type")
    if cfg.get("only_optional"):
        opt = optional_dates(conn, employee["id"])
        span = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        not_opt = [d for d in span if d not in opt]
        if not_opt:
            raise LeaveRuleError(f"{not_opt[0].strftime('%d %b')} isn't on the optional holiday list. "
                                 "Pick a date from that list.", "start_date")
        n = len(span)
    elif cfg["days"] == "calendar":
        n = (end - start).days + 1
    else:
        n = len(working_days(start, end, holiday_dates(conn, employee["id"])))
        if not n:
            raise LeaveRuleError("These dates are all weekends or company holidays, so no leave is needed.", "start_date")
    clash = _overlap(conn, employee, start, end, exclude_id)
    if clash:
        raise LeaveRuleError(f"These dates overlap your {clash['status']} {clash['leave_type']} leave "
                             f"from {clash['start_date']} to {clash['end_date']}.", "start_date")
    if cfg.get("per_request") and n > cfg["per_request"]:
        raise LeaveRuleError(f"{label} leave is up to {cfg['per_request']} days at a time. This is {n}.", "end_date")
    adj = sum(adjustments(conn, employee["id"], leave_type, start.year).values())
    if cfg.get("per_year"):
        held = sum(r["days"] for r in _requests_in_year(conn, employee["id"], leave_type, start.year, exclude_id))
        left = cfg["per_year"] + adj - held
        if n > left:
            raise LeaveRuleError(f"Not enough {label.lower()} leave: this needs {n} day(s) and {_n(max(left, 0))} "
                                 f"are left for {start.year}.", "leave_type")
    if cfg.get("per_employment"):
        held = conn.execute("""SELECT COALESCE(SUM(days), 0) FROM leave_requests WHERE employee_id = ? AND leave_type = ?
                               AND status IN ('pending', 'approved') AND id != ?""",
                            (employee["id"], leave_type, exclude_id or -1)).fetchone()[0]
        left = cfg["per_employment"] + adj - held
        if n > left:
            raise LeaveRuleError(f"{label} leave is {cfg['per_employment']} days while you work here, and "
                                 f"{_n(max(left, 0))} are left.", "leave_type")
    return n

