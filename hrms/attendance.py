"""Attendance: clock in and out, marking by managers and HR, regularisation requests,
shifts with late marks and overtime, comp off, the change log and the monthly register.

Every change to a day's attendance is written to attendance_log with who did it and why.
Plain code, no AI.
"""
import calendar
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import employees
from .errors import NotFound, PermissionDenied, ValidationError
from .leave_rules import holiday_dates, is_weekend
from .permissions import can_decide_leave, can_mark_attendance, is_hr, manages

STATUSES = {"present": "Present", "absent": "Absent", "half_day": "Half day"}
# what a person marking attendance can pick; "wfh" is saved as present plus an approved work from home day
CHOICES = {"present": "Present", "wfh": "WFH", "half_day": "Half day", "absent": "Absent"}
OFF_DAY_CHOICES = {"present": "Worked", "wfh": "Worked from home", "half_day": "Half day"}
SHIFTS = {"general": ("General", "09:30", "18:30"),
          "early": ("Early", "07:00", "16:00"),
          "late": ("Late", "13:00", "22:00")}
GRACE_MINUTES = 15            # clocking in up to 15 minutes after the shift starts is not late
HALF_DAY_BELOW_HOURS = 4.5    # fewer hours than this between clock in and out counts as a half day
REGULARISE_DAYS_BACK = 30     # a fix can be asked for up to 30 days after the day
REGULARISE_PER_MONTH = 5      # at most 5 fix requests for days in one month
COMP_OFF_VALID_DAYS = 60      # a comp off must be used within 60 days of the day worked
REG_REASONS = ["Forgot to clock in or out", "Clocked the wrong time", "Was at a client or on field work",
               "Worked from another office", "System or network problem", "Other"]


# --------------------------------------------------------------------------- small helpers

def parse_date(value, field="date") -> date:
    try:
        return date.fromisoformat(str(value).strip())
    except (ValueError, AttributeError):
        raise ValidationError("Use a date like 2027-01-15.", field)


def parse_time(value, field) -> str | None:
    v = (value or "").strip()
    if not v:
        return None
    try:
        return datetime.strptime(v[:5], "%H:%M").strftime("%H:%M")
    except ValueError:
        raise ValidationError("Use a time like 09:30.", field)


def now_time() -> str:
    """The time now in the company's time zone, HH:MM. HRMS_NOW overrides it (tests, demos)."""
    if os.environ.get("HRMS_NOW"):
        return os.environ["HRMS_NOW"][:5]
    tz = ZoneInfo(os.environ.get("HRMS_TIMEZONE", "Asia/Kolkata"))
    return datetime.now(tz).strftime("%H:%M")


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def hours_between(check_in, check_out) -> float | None:
    if not check_in or not check_out:
        return None
    return round(max(0, _minutes(check_out) - _minutes(check_in)) / 60, 2)


def shift_of(emp) -> tuple:
    key = emp["shift"] if "shift" in emp.keys() and emp["shift"] in SHIFTS else "general"
    return (key,) + SHIFTS[key]


def day_facts(emp, check_in, check_out) -> dict:
    """Late mark, hours worked and overtime for one day."""
    key, label, start, end = shift_of(emp)
    shift_hours = (_minutes(end) - _minutes(start)) / 60
    late_by = (_minutes(check_in) - _minutes(start)) if check_in else 0
    hours = hours_between(check_in, check_out)
    return {"late": bool(check_in) and late_by > GRACE_MINUTES, "late_by": max(0, late_by),
            "hours": hours, "overtime": round(hours - shift_hours, 2) if hours and hours > shift_hours else 0,
            "shift": label}


def fmt_hours(h) -> str:
    if h is None:
        return ""
    return f"{int(h)}h {int(round((h - int(h)) * 60)):02d}m"


def _approved_leave(conn, emp_id, iso):
    return conn.execute("""SELECT leave_type FROM leave_requests WHERE employee_id = ? AND status = 'approved'
                           AND start_date <= ? AND end_date >= ?""", (emp_id, iso, iso)).fetchone()


def _comp_off_used(conn, emp_id, iso):
    return conn.execute("SELECT id FROM comp_offs WHERE employee_id = ? AND use_date = ? AND use_status = 'approved'",
                        (emp_id, iso)).fetchone()


def off_day(conn, emp, day: date) -> str:
    """'Weekend', the holiday's name, or '' on a working day."""
    if is_weekend(day):
        return "Weekend"
    return holiday_dates(conn, emp["id"]).get(day) or ""


def check_working_day(conn, emp, day: date, worked_off_day: bool = False) -> None:
    """Raise if attendance can't exist for this person on this day. worked_off_day lets HR or a manager
    record that someone worked on a weekend or holiday."""
    if day < date.fromisoformat(emp["join_date"]):
        raise ValidationError(f"{emp['name']} hadn't joined yet on that date.", "date")
    if not worked_off_day:
        if is_weekend(day):
            raise ValidationError("That date is a weekend.", "date")
        hol = holiday_dates(conn, emp["id"]).get(day)
        if hol:
            raise ValidationError(f"That date is a holiday for {emp['name']} ({hol}).", "date")
    lv = _approved_leave(conn, emp["id"], day.isoformat())
    if lv:
        raise ValidationError(f"{emp['name']} is on approved {lv['leave_type']} leave that day. Cancel the leave first.", "date")
    if _comp_off_used(conn, emp["id"], day.isoformat()):
        raise ValidationError(f"{emp['name']} has an approved comp off that day.", "date")


def _row(conn, emp_id, iso):
    return conn.execute("SELECT * FROM attendance WHERE employee_id = ? AND date = ?", (emp_id, iso)).fetchone()


def locked_month(conn, iso) -> None:
    """Attendance for a month is locked once that month's payroll is approved, so pay and attendance always agree."""
    try:
        y, m = int(iso[:4]), int(iso[5:7])
        done = conn.execute("SELECT 1 FROM pay_runs WHERE year = ? AND month = ? AND status != 'draft'", (y, m)).fetchone()
    except Exception:          # a database without payroll
        return
    if done:
        import calendar
        raise ValidationError(f"{calendar.month_name[m]} {y} is locked: its payroll is already approved.", "date")


def write(conn, emp_id, iso, status, check_in, check_out, by, source, reason="") -> bool:
    """Save a day and log the change. Returns False if nothing changed."""
    locked_month(conn, iso)
    old = _row(conn, emp_id, iso)
    if old and (old["status"], old["check_in"], old["check_out"]) == (status, check_in, check_out):
        return False
    conn.execute(
        """INSERT INTO attendance (employee_id, date, status, marked_by, check_in, check_out, source, note)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(employee_id, date) DO UPDATE SET status = excluded.status, marked_by = excluded.marked_by,
           marked_at = datetime('now'), check_in = excluded.check_in, check_out = excluded.check_out,
           source = excluded.source, note = excluded.note""",
        (emp_id, iso, status, by, check_in, check_out, source, reason or None))
    conn.execute(
        """INSERT INTO attendance_log (employee_id, date, old_status, new_status, old_in, old_out, new_in, new_out,
           changed_by, source, reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (emp_id, iso, old["status"] if old else None, status, old["check_in"] if old else None,
         old["check_out"] if old else None, check_in, check_out, by, source, reason or None))
    return True


def _check_times(status, check_in, check_out):
    if check_out and not check_in:
        raise ValidationError("Add the clock in time too.", "check_in")
    if check_in and check_out and _minutes(check_out) <= _minutes(check_in):
        raise ValidationError("Clock out has to be after clock in.", "check_out")
    if status == "absent" and (check_in or check_out):
        raise ValidationError("An absent day can't have clock times. Pick present or half day.", "status")


# --------------------------------------------------------------------------- marking and editing

def mark(conn, user, employee_id, day_value, status: str, today: date, check_in=None, check_out=None,
         reason: str = "", require_reason: bool = False) -> bool:
    """Set a day's attendance. Employees: their own, today only. Managers: their team.
    HR: anyone. Returns True if something changed."""
    emp = employees.get_for(conn, user, employee_id)
    day = parse_date(day_value)
    wfh = status == "wfh"
    if wfh:
        status = "present"
    if status not in STATUSES:
        raise ValidationError("Status must be present, work from home, half day or absent.", "status")
    if not can_mark_attendance(user, emp, day == today):
        if user["id"] == emp["id"]:
            raise PermissionDenied("You can mark your own attendance for today only. "
                                   "For another day, send a regularisation request.")
        raise PermissionDenied("You can only mark attendance for your own team.")
    if not emp["is_active"]:
        raise ValidationError(f"{emp['name']} is deactivated, so attendance can't be marked.")
    if day > today:
        raise ValidationError("Attendance can't be marked for a future date.", "date")
    by_other = user["id"] != emp["id"]
    off = off_day(conn, emp, day)
    if off and not by_other and not is_hr(user):
        raise ValidationError("Today is a day off. If you worked, ask for a comp off instead.", "date")
    if off and status == "absent":
        raise ValidationError(f"{day.strftime('%d %b')} is a day off ({off}), so nobody is absent. Pick who worked.", "status")
    if wfh and not by_other:
        raise ValidationError("To work from home, send a work from home request.", "status")
    check_working_day(conn, emp, day, worked_off_day=bool(off))
    check_in, check_out = parse_time(check_in, "check_in"), parse_time(check_out, "check_out")
    _check_times(status, check_in, check_out)
    reason = (reason or "").strip()[:300]
    if require_reason and not reason:
        raise ValidationError("Say why you're changing this day. It goes in the change log.", "reason")
    if user["id"] == emp["id"] and not (is_hr(user)):
        source = "self"
    else:
        source = "hr" if is_hr(user) else "manager"
    old = _row(conn, emp["id"], day.isoformat())
    if old and check_in is None and check_out is None and old["status"] == status:
        check_in, check_out = old["check_in"], old["check_out"]   # bulk save of the same status keeps the times
    if off and not reason:
        reason = f"Worked on a day off ({off})"
    if wfh and not reason:
        reason = "Worked from home"
    changed = write(conn, emp["id"], day.isoformat(), status, check_in, check_out, user["id"], source, reason)
    if wfh:
        changed = _record_wfh(conn, emp["id"], day, user["id"], status == "half_day") or changed
    elif by_other:
        conn.execute("""UPDATE wfh_requests SET status = 'cancelled', decided_by = ?, decided_at = datetime('now')
                        WHERE employee_id = ? AND date = ? AND status IN ('pending', 'approved') AND reason = 'Marked by HR or manager'""",
                     (user["id"], emp["id"], day.isoformat()))
    if off and by_other:
        _credit_comp_off(conn, emp["id"], day, user["id"], off)
    conn.commit()
    return changed


def _record_wfh(conn, emp_id, day: date, by, half=False):
    """HR or a manager says someone worked from home: keep an approved work from home day for the record."""
    iso = day.isoformat()
    row = conn.execute("SELECT id, status FROM wfh_requests WHERE employee_id = ? AND date = ? AND status IN ('pending', 'approved')",
                       (emp_id, iso)).fetchone()
    if row and row["status"] == "approved":
        return False
    if row:
        conn.execute("UPDATE wfh_requests SET status = 'approved', decided_by = ?, decided_at = datetime('now') WHERE id = ?",
                     (by, row["id"]))
        return True
    conn.execute("""INSERT INTO wfh_requests (employee_id, date, reason, status, decided_by, decided_at)
                    VALUES (?, ?, 'Marked by HR or manager', 'approved', ?, datetime('now'))""", (emp_id, iso, by))
    return True


def _credit_comp_off(conn, emp_id, day: date, by, off: str):
    """Working on a weekend or holiday, recorded by HR or a manager, earns a comp off straight away."""
    iso = day.isoformat()
    row = conn.execute("SELECT id, status FROM comp_offs WHERE employee_id = ? AND worked_date = ? AND status IN ('pending', 'approved')",
                       (emp_id, iso)).fetchone()
    if row and row["status"] == "approved":
        return
    if row:
        conn.execute("UPDATE comp_offs SET status = 'approved', decided_by = ?, decided_at = datetime('now') WHERE id = ?", (by, row["id"]))
        return
    conn.execute("""INSERT INTO comp_offs (employee_id, worked_date, reason, status, decided_by, decided_at)
                    VALUES (?, ?, ?, 'approved', ?, datetime('now'))""", (emp_id, iso, f"Worked on {off}, marked by HR or manager", by))


def wfh_days(conn, emp_id, first: str, last: str) -> set:
    return {r["date"] for r in conn.execute("""SELECT date FROM wfh_requests WHERE employee_id = ? AND status = 'approved'
                                               AND date BETWEEN ? AND ?""", (emp_id, first, last))}


def clear(conn, user, employee_id, day_value, today: date, reason: str) -> None:
    """HR only: remove a wrongly marked day, back to 'not marked'."""
    if not is_hr(user):
        raise PermissionDenied("Only HR can clear a day.")
    emp = employees.get(conn, employee_id)
    day = parse_date(day_value)
    reason = (reason or "").strip()[:300]
    if not reason:
        raise ValidationError("Say why you're clearing this day.", "reason")
    old = _row(conn, emp["id"], day.isoformat())
    if not old:
        raise ValidationError("That day isn't marked, so there's nothing to clear.")
    conn.execute("DELETE FROM attendance WHERE id = ?", (old["id"],))
    conn.execute("""INSERT INTO attendance_log (employee_id, date, old_status, new_status, old_in, old_out,
                    changed_by, source, reason) VALUES (?, ?, ?, NULL, ?, ?, ?, 'hr', ?)""",
                 (emp["id"], day.isoformat(), old["status"], old["check_in"], old["check_out"], user["id"], reason))
    conn.commit()


def clock_in(conn, user, today: date) -> str:
    emp = employees.get(conn, user["id"])
    check_working_day(conn, emp, today)
    old = _row(conn, emp["id"], today.isoformat())
    if old and old["check_in"]:
        raise ValidationError(f"You already clocked in at {old['check_in']}.")
    t = now_time()
    write(conn, emp["id"], today.isoformat(), "present", t, None, emp["id"], "clock")
    conn.commit()
    return t


def clock_out(conn, user, today: date) -> dict:
    emp = employees.get(conn, user["id"])
    old = _row(conn, emp["id"], today.isoformat())
    if not old or not old["check_in"]:
        raise ValidationError("Clock in first.")
    if old["check_out"]:
        raise ValidationError(f"You already clocked out at {old['check_out']}. Ask for a fix if that's wrong.")
    t = now_time()
    if _minutes(t) <= _minutes(old["check_in"]):
        raise ValidationError("Clock out has to be after clock in.")
    hours = hours_between(old["check_in"], t)
    status = "half_day" if hours < HALF_DAY_BELOW_HOURS else "present"
    write(conn, emp["id"], today.isoformat(), status, old["check_in"], t, emp["id"], "clock")
    conn.commit()
    return {"check_out": t, "hours": hours, "status": status}


def today_card(conn, user, today: date) -> dict:
    """What the clock in card shows for the signed in person."""
    emp = employees.get(conn, user["id"])
    row = _row(conn, emp["id"], today.isoformat())
    blocked = ""
    try:
        check_working_day(conn, emp, today)
    except ValidationError as e:
        blocked = e.message
    facts = day_facts(emp, row["check_in"] if row else None, row["check_out"] if row else None)
    return {"row": dict(row) if row else None, "blocked": blocked, "facts": facts,
            "shift": shift_of(emp), "hours_label": fmt_hours(facts["hours"])}


def set_shift(conn, user, employee_id, shift: str) -> None:
    if not is_hr(user):
        raise PermissionDenied("Only HR can change shifts.")
    if shift not in SHIFTS:
        raise ValidationError("Pick a shift from the list.", "shift")
    employees.get(conn, employee_id)
    conn.execute("UPDATE employees SET shift = ?, updated_at = datetime('now') WHERE id = ?", (shift, employee_id))
    conn.commit()


def day_log(conn, user, employee_id, first: str, last: str) -> list:
    employees.get_for(conn, user, employee_id)
    return conn.execute("""SELECT l.*, c.name AS changed_by_name FROM attendance_log l
                           LEFT JOIN employees c ON c.id = l.changed_by
                           WHERE l.employee_id = ? AND l.date BETWEEN ? AND ? ORDER BY l.id DESC""",
                        (employee_id, first, last)).fetchall()


# --------------------------------------------------------------------------- regularisation

def _reg(conn, rid):
    row = conn.execute("""SELECT r.*, e.name AS employee_name, e.manager_id FROM regularisations r
                          JOIN employees e ON e.id = r.employee_id WHERE r.id = ?""", (rid,)).fetchone()
    if not row:
        raise NotFound("No regularisation request with that id.")
    return row


def regularise_apply(conn, user, data: dict, today: date) -> int:
    emp = employees.get(conn, user["id"])
    day = parse_date(data.get("date"))
    status = (data.get("status") or "present").strip()
    if status not in STATUSES:
        raise ValidationError("Pick present, half day or absent.", "status")
    if day > today:
        raise ValidationError("You can only fix a day that has already happened.", "date")
    if day < today - timedelta(days=REGULARISE_DAYS_BACK):
        raise ValidationError(f"Fixes can be asked for up to {REGULARISE_DAYS_BACK} days back. Ask HR for older days.", "date")
    check_working_day(conn, emp, day)
    locked_month(conn, day.isoformat())
    check_in, check_out = parse_time(data.get("check_in"), "check_in"), parse_time(data.get("check_out"), "check_out")
    _check_times(status, check_in, check_out)
    if status in ("present", "half_day") and not check_in:
        raise ValidationError("Add the time you started work.", "check_in")
    kind = (data.get("kind") or REG_REASONS[0]).strip()
    if kind not in REG_REASONS:
        kind = "Other"
    reason = (data.get("reason") or "").strip()
    if len(reason) < 5:
        raise ValidationError("Write a line on what happened, so your manager can approve it.", "reason")
    iso = day.isoformat()
    if conn.execute("SELECT 1 FROM regularisations WHERE employee_id = ? AND date = ? AND request_status = 'pending'",
                    (emp["id"], iso)).fetchone():
        raise ValidationError("You already have a pending fix for that day.", "date")
    month_start = day.replace(day=1).isoformat()
    month_end = day.replace(day=calendar.monthrange(day.year, day.month)[1]).isoformat()
    used = conn.execute("""SELECT COUNT(*) FROM regularisations WHERE employee_id = ? AND request_status IN ('pending', 'approved')
                           AND date BETWEEN ? AND ?""", (emp["id"], month_start, month_end)).fetchone()[0]
    if used >= REGULARISE_PER_MONTH:
        raise ValidationError(f"You've used all {REGULARISE_PER_MONTH} fixes for {calendar.month_name[day.month]}. Talk to HR.", "date")
    current = _row(conn, emp["id"], iso)
    if current and (current["status"], current["check_in"], current["check_out"]) == (status, check_in, check_out):
        raise ValidationError("That day already shows exactly this.", "date")
    cur = conn.execute("""INSERT INTO regularisations (employee_id, date, status, check_in, check_out, kind, reason,
                          request_status) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')""",
                       (emp["id"], iso, status, check_in, check_out, kind, reason[:500]))
    conn.commit()
    from . import approvals
    approvals.settle_if_stuck(conn, emp["id"], "fix", cur.lastrowid)
    return cur.lastrowid


def regularise_decide(conn, user, rid, approve: bool, note: str = "") -> None:
    req = _reg(conn, rid)
    owner = employees.get(conn, req["employee_id"])
    if not can_decide_leave(user, owner):
        raise PermissionDenied("You can't decide your own request." if user["id"] == owner["id"]
                               else "You can only decide requests from your own team.")
    if req["request_status"] != "pending":
        raise ValidationError(f"This request is already {req['request_status']}.")
    note = (note or "").strip()[:300]
    if approve:
        check_working_day(conn, owner, date.fromisoformat(req["date"]))
        write(conn, owner["id"], req["date"], req["status"], req["check_in"], req["check_out"], user["id"],
              "regularised", f"Regularisation approved. {req['kind']}: {req['reason']}")
    elif not note:
        raise ValidationError("Say why you're rejecting it, so they know what to do.", "note")
    conn.execute("""UPDATE regularisations SET request_status = ?, decided_by = ?, decided_at = datetime('now'),
                    decision_note = ? WHERE id = ?""", ("approved" if approve else "rejected", user["id"], note or None, rid))
    conn.commit()


def regularise_cancel(conn, user, rid) -> None:
    req = _reg(conn, rid)
    if req["employee_id"] != user["id"] and not is_hr(user):
        raise PermissionDenied("You can only cancel your own requests.")
    if req["request_status"] != "pending":
        raise ValidationError(f"This request is already {req['request_status']}.")
    conn.execute("UPDATE regularisations SET request_status = 'cancelled', decided_at = datetime('now') WHERE id = ?", (rid,))
    conn.commit()


def regularise_list(conn, user, scope="mine", status=""):
    sql = ["""SELECT r.*, e.name AS employee_name, e.manager_id, d.name AS decided_by_name, a.status AS current_status,
              a.check_in AS current_in, a.check_out AS current_out FROM regularisations r
              JOIN employees e ON e.id = r.employee_id LEFT JOIN employees d ON d.id = r.decided_by
              LEFT JOIN attendance a ON a.employee_id = r.employee_id AND a.date = r.date WHERE 1=1"""]
    args = []
    if scope == "mine":
        sql.append("AND r.employee_id = ?"); args.append(user["id"])
    elif is_hr(user):
        sql.append("AND r.employee_id != ?"); args.append(user["id"])
    else:
        from . import access
        f, fa = access.team_filter(conn, user, "approve_requests")
        sql.append(f); args += fa
    if status:
        sql.append("AND r.request_status = ?"); args.append(status)
    sql.append("ORDER BY CASE r.request_status WHEN 'pending' THEN 0 ELSE 1 END, r.date DESC, r.id DESC")
    return conn.execute(" ".join(sql), args).fetchall()


# --------------------------------------------------------------------------- comp off

def _co(conn, cid):
    row = conn.execute("""SELECT c.*, e.name AS employee_name, e.manager_id FROM comp_offs c
                          JOIN employees e ON e.id = c.employee_id WHERE c.id = ?""", (cid,)).fetchone()
    if not row:
        raise NotFound("No comp off with that id.")
    return row


def comp_off_earn(conn, user, data: dict, today: date) -> int:
    """Ask for a comp off for working on a weekend or company holiday."""
    emp = employees.get(conn, user["id"])
    day = parse_date(data.get("date"))
    if day > today:
        raise ValidationError("Ask for a comp off after you've worked that day.", "date")
    if day < today - timedelta(days=REGULARISE_DAYS_BACK):
        raise ValidationError(f"Ask within {REGULARISE_DAYS_BACK} days of the day you worked.", "date")
    if not (is_weekend(day) or day in holiday_dates(conn, emp["id"])):
        raise ValidationError("Comp off is for working on a weekend or a company holiday.", "date")
    reason = (data.get("reason") or "").strip()
    if len(reason) < 5:
        raise ValidationError("Write a line on what you worked on.", "reason")
    if conn.execute("SELECT 1 FROM comp_offs WHERE employee_id = ? AND worked_date = ? AND status IN ('pending', 'approved')",
                    (emp["id"], day.isoformat())).fetchone():
        raise ValidationError("You already asked for a comp off for that day.", "date")
    cur = conn.execute("INSERT INTO comp_offs (employee_id, worked_date, reason, status) VALUES (?, ?, ?, 'pending')",
                       (emp["id"], day.isoformat(), reason[:500]))
    conn.commit()
    from . import approvals
    approvals.settle_if_stuck(conn, emp["id"], "comp_off", cur.lastrowid, "earn")
    return cur.lastrowid


def comp_off_use(conn, user, data: dict, today: date) -> None:
    """Spend an approved comp off on a working day."""
    emp = employees.get(conn, user["id"])
    day = parse_date(data.get("date"))
    credit = next((c for c in comp_off_available(conn, emp["id"], day)), None)
    if not credit:
        raise ValidationError("You have no comp off that can be used on that day.", "date")
    if day < today - timedelta(days=7):
        raise ValidationError("Pick a day from the last week or later.", "date")
    check_working_day(conn, emp, day)
    if conn.execute("SELECT 1 FROM comp_offs WHERE employee_id = ? AND use_date = ? AND use_status IN ('pending', 'approved')",
                    (emp["id"], day.isoformat())).fetchone():
        raise ValidationError("You already asked for a comp off on that day.", "date")
    if conn.execute("SELECT 1 FROM leave_requests WHERE employee_id = ? AND status = 'pending' AND start_date <= ? AND end_date >= ?",
                    (emp["id"], day.isoformat(), day.isoformat())).fetchone():
        raise ValidationError("You have a leave request for that day.", "date")
    conn.execute("UPDATE comp_offs SET use_date = ?, use_status = 'pending', use_decided_by = NULL, use_decided_at = NULL WHERE id = ?",
                 (day.isoformat(), credit["id"]))
    conn.commit()
    from . import approvals
    approvals.settle_if_stuck(conn, emp["id"], "comp_off", credit["id"], "use")


def comp_off_available(conn, emp_id, on: date | None = None) -> list:
    """Approved credits not used yet and not expired (on a given day, if one is given)."""
    rows = conn.execute("""SELECT * FROM comp_offs WHERE employee_id = ? AND status = 'approved'
                           AND (use_status IS NULL OR use_status IN ('rejected', 'cancelled')) ORDER BY worked_date""",
                        (emp_id,)).fetchall()
    out = []
    for r in rows:
        expires = date.fromisoformat(r["worked_date"]) + timedelta(days=COMP_OFF_VALID_DAYS)
        if on is None or on <= expires:
            out.append(r)
    return out


def comp_off_decide(conn, user, cid, approve: bool, part: str) -> None:
    """part is 'earn' (the day worked) or 'use' (the day off)."""
    c = _co(conn, cid)
    owner = employees.get(conn, c["employee_id"])
    if not can_decide_leave(user, owner):
        raise PermissionDenied("You can't decide your own request." if user["id"] == owner["id"]
                               else "You can only decide requests from your own team.")
    new = "approved" if approve else "rejected"
    if part == "earn":
        if c["status"] != "pending":
            raise ValidationError(f"This comp off is already {c['status']}.")
        conn.execute("UPDATE comp_offs SET status = ?, decided_by = ?, decided_at = datetime('now') WHERE id = ?",
                     (new, user["id"], cid))
    elif part == "use":
        if c["use_status"] != "pending":
            raise ValidationError("There's no pending day off on this comp off.")
        if approve:
            check_working_day(conn, owner, date.fromisoformat(c["use_date"]))
        conn.execute("UPDATE comp_offs SET use_status = ?, use_decided_by = ?, use_decided_at = datetime('now') WHERE id = ?",
                     (new, user["id"], cid))
    else:
        raise ValidationError("Unknown comp off action.")
    conn.commit()


def comp_off_cancel(conn, user, cid) -> None:
    c = _co(conn, cid)
    if c["employee_id"] != user["id"] and not is_hr(user):
        raise PermissionDenied("You can only cancel your own requests.")
    if c["use_status"] == "pending":
        conn.execute("UPDATE comp_offs SET use_status = 'cancelled' WHERE id = ?", (cid,))
    elif c["status"] == "pending":
        conn.execute("UPDATE comp_offs SET status = 'cancelled' WHERE id = ?", (cid,))
    else:
        raise ValidationError("Nothing pending to cancel.")
    conn.commit()


def comp_off_list(conn, user, scope="mine", status=""):
    sql = ["""SELECT c.*, e.name AS employee_name FROM comp_offs c JOIN employees e ON e.id = c.employee_id WHERE 1=1"""]
    args = []
    if scope == "mine":
        sql.append("AND c.employee_id = ?"); args.append(user["id"])
    elif is_hr(user):
        sql.append("AND c.employee_id != ?"); args.append(user["id"])
    else:
        from . import access
        f, fa = access.team_filter(conn, user, "approve_requests")
        sql.append(f); args += fa
    if status == "pending":
        sql.append("AND (c.status = 'pending' OR c.use_status = 'pending')")
    elif status:
        sql.append("AND c.status = ?"); args.append(status)
    sql.append("ORDER BY CASE WHEN c.status = 'pending' OR c.use_status = 'pending' THEN 0 ELSE 1 END, c.worked_date DESC")
    return conn.execute(" ".join(sql), args).fetchall()


def pending_counts(conn, user) -> dict:
    """Fixes and comp offs waiting for this person to decide."""
    from . import access
    f, fa = access.team_filter(conn, user, "approve_requests")
    reg = conn.execute(f"""SELECT COUNT(*) FROM regularisations r JOIN employees e ON e.id = r.employee_id
                           WHERE r.request_status = 'pending' AND r.employee_id != ? {f}""", [user["id"]] + fa).fetchone()[0]
    co = conn.execute(f"""SELECT COUNT(*) FROM comp_offs c JOIN employees e ON e.id = c.employee_id
                          WHERE (c.status = 'pending' OR c.use_status = 'pending') AND c.employee_id != ? {f}""",
                      [user["id"]] + fa).fetchone()[0]
    return {"regularise": reg, "compoff": co}


# --------------------------------------------------------------------------- month view and register

def month_view(conn, user, employee_id, year: int, month: int, today: date) -> dict:
    """Every day of the month with what it was: weekend, holiday, leave, comp off or attendance."""
    emp = employees.get_for(conn, user, employee_id)
    if not 1 <= month <= 12 or not 2000 <= year <= 2100:
        raise ValidationError("Pick a valid month.", "month")
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    holidays = holiday_dates(conn, emp["id"])
    marks = {r["date"]: r for r in conn.execute(
        "SELECT date, status, check_in, check_out, source FROM attendance WHERE employee_id = ? AND date BETWEEN ? AND ?",
        (emp["id"], first.isoformat(), last.isoformat()))}
    leaves = conn.execute(
        """SELECT start_date, end_date, leave_type FROM leave_requests WHERE employee_id = ?
           AND status = 'approved' AND start_date <= ? AND end_date >= ?""",
        (emp["id"], last.isoformat(), first.isoformat())).fetchall()
    comp = {r["use_date"] for r in conn.execute(
        "SELECT use_date FROM comp_offs WHERE employee_id = ? AND use_status = 'approved' AND use_date BETWEEN ? AND ?",
        (emp["id"], first.isoformat(), last.isoformat()))}
    pending_fix = {r["date"] for r in conn.execute(
        "SELECT date FROM regularisations WHERE employee_id = ? AND request_status = 'pending' AND date BETWEEN ? AND ?",
        (emp["id"], first.isoformat(), last.isoformat()))}
    join = date.fromisoformat(emp["join_date"])
    wfh = wfh_days(conn, emp["id"], first.isoformat(), last.isoformat())
    days = []
    counts = {"present": 0, "half_day": 0, "absent": 0, "leave": 0, "unmarked": 0, "comp_off": 0, "late": 0,
              "hours": 0.0, "overtime": 0.0}
    for d in range(1, last.day + 1):
        day = date(year, month, d)
        iso = day.isoformat()
        kind, label, extra = None, "", {}
        if day < join:
            kind, label = "before_join", "Not joined"
        elif (is_weekend(day) or day in holidays) and iso in marks:
            m = marks[iso]
            kind, label = m["status"], ("Worked from home" if iso in wfh else "Worked") + f" ({'weekend' if is_weekend(day) else holidays[day]})"
            counts[m["status"]] += 1
            extra = {"check_in": m["check_in"], "check_out": m["check_out"], "source": m["source"], "off_day": True}
        elif is_weekend(day):
            kind, label = "weekend", "Weekend"
        elif day in holidays:
            kind, label = "holiday", holidays[day]
        else:
            lv = next((l for l in leaves if l["start_date"] <= iso <= l["end_date"]), None)
            if lv:
                from .leave_rules import LABELS as _LL, UNPAID as _UN
                unpaid = lv["leave_type"] in _UN
                kind, label = "leave", _LL.get(lv["leave_type"], lv["leave_type"].capitalize()) + \
                    (" (unpaid)" if unpaid and _LL.get(lv["leave_type"], "").startswith("Leave") else (" leave (unpaid)" if unpaid else " leave"))
                extra = {"unpaid": unpaid, "leave_type": lv["leave_type"]}
                counts["leave"] += 1
            elif iso in comp:
                kind, label = "comp_off", "Comp off"
                counts["comp_off"] += 1
            elif iso in marks:
                m = marks[iso]
                kind, label = m["status"], STATUSES[m["status"]] + (" (WFH)" if iso in wfh else "")
                counts[m["status"]] += 1
                facts = day_facts(emp, m["check_in"], m["check_out"])
                extra = {"check_in": m["check_in"], "check_out": m["check_out"], "late": facts["late"],
                         "hours": facts["hours"], "hours_label": fmt_hours(facts["hours"]),
                         "overtime": facts["overtime"], "source": m["source"]}
                counts["late"] += 1 if facts["late"] else 0
                counts["hours"] += facts["hours"] or 0
                counts["overtime"] += facts["overtime"] or 0
            elif day <= today:
                kind, label = "unmarked", "Not marked"
                counts["unmarked"] += 1
            else:
                kind, label = "future", ""
        days.append({"date": iso, "day": d, "weekday": day.weekday(), "kind": kind, "label": label,
                     "pending_fix": iso in pending_fix, **extra})
    counts["hours"] = round(counts["hours"], 1)
    counts["overtime"] = round(counts["overtime"], 1)
    return {"employee": employees.public(emp),  # no viewer: salary and birth date are left out
            "year": year, "month": month, "month_name": calendar.month_name[month], "days": days,
            "counts": counts, "lead_blanks": first.weekday(), "shift": shift_of(emp)}


CODES = {"present": "P", "half_day": "HD", "absent": "A", "leave": "L", "comp_off": "CO", "weekend": "WO",
         "holiday": "H", "unmarked": "-", "future": "", "before_join": ""}


def register(conn, user, year: int, month: int, today: date) -> dict:
    """The monthly register (muster roll): one row per person, one column per day."""
    from . import access
    if not access.has(conn, user, "view_register"):
        raise PermissionDenied("You don't have access to the attendance register.")
    people = employees.search(conn, user, status="active")
    if not is_hr(user):
        r = access.reach(conn, user, "view_register")
        people = [p for p in people if p["id"] == user["id"] or r is None or p["id"] in r]
    rows = []
    for p in people:
        v = month_view(conn, user, p["id"], year, month, today)
        rows.append({"id": p["id"], "name": p["name"], "emp_code": p["emp_code"], "department": p["department"],
                     "cells": [{"code": "LWP" if d.get("unpaid") else CODES.get(d["kind"], ""), "kind": d["kind"], "late": d.get("late", False),
                                "date": d["date"], "title": d["label"] + (f" {d.get('check_in')} to {d.get('check_out') or '?'}"
                                                                          if d.get("check_in") else "")}
                               for d in v["days"]],
                     "counts": v["counts"]})
    last = calendar.monthrange(year, month)[1]
    return {"year": year, "month": month, "month_name": calendar.month_name[month], "rows": rows,
            "days": [{"day": d, "weekday": date(year, month, d).strftime("%a")[:2]} for d in range(1, last + 1)]}


def register_csv(reg: dict) -> str:
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Employee code", "Name", "Department"] + [str(d["day"]) for d in reg["days"]] +
               ["Present", "Half day", "Absent", "Leave", "Comp off", "Not marked", "Late", "Hours", "Overtime"])
    for r in reg["rows"]:
        c = r["counts"]
        w.writerow([r["emp_code"], r["name"], r["department"] or ""] + [cell["code"] for cell in r["cells"]] +
                   [c["present"], c["half_day"], c["absent"], c["leave"], c["comp_off"], c["unmarked"], c["late"],
                    c["hours"], c["overtime"]])
    return buf.getvalue()
