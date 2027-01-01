"""Attendance: mark present, absent or half day, and a monthly view per employee."""
import calendar
from datetime import date

from . import employees
from .errors import PermissionDenied, ValidationError
from .leave_rules import holiday_dates, is_weekend
from .permissions import can_mark_attendance

STATUSES = {"present": "Present", "absent": "Absent", "half_day": "Half day"}


def parse_date(value, field="date") -> date:
    try:
        return date.fromisoformat(str(value).strip())
    except (ValueError, AttributeError):
        raise ValidationError("Use a date like 2027-01-15.", field)


def mark(conn, user, employee_id, day_value, status: str, today: date) -> None:
    emp = employees.get_for(conn, user, employee_id)
    day = parse_date(day_value)
    if status not in STATUSES:
        raise ValidationError("Status must be present, absent or half day.", "status")
    if not can_mark_attendance(user, emp, day == today):
        if user["id"] == emp["id"]:
            raise PermissionDenied("You can mark your own attendance for today only. Ask your manager to fix other days.")
        raise PermissionDenied("You can only mark attendance for your own team.")
    if not emp["is_active"]:
        raise ValidationError(f"{emp['name']} is deactivated, so attendance can't be marked.")
    if day > today:
        raise ValidationError("Attendance can't be marked for a future date.", "date")
    if day < date.fromisoformat(emp["join_date"]):
        raise ValidationError(f"{emp['name']} hadn't joined yet on that date.", "date")
    if is_weekend(day):
        raise ValidationError("That date is a weekend.", "date")
    hol = holiday_dates(conn).get(day)
    if hol:
        raise ValidationError(f"That date is a company holiday ({hol}).", "date")
    on_leave = conn.execute(
        """SELECT leave_type FROM leave_requests WHERE employee_id = ? AND status = 'approved'
           AND start_date <= ? AND end_date >= ?""", (emp["id"], day.isoformat(), day.isoformat())).fetchone()
    if on_leave:
        raise ValidationError(
            f"{emp['name']} is on approved {on_leave['leave_type']} leave that day. Cancel the leave first.", "date")
    conn.execute(
        """INSERT INTO attendance (employee_id, date, status, marked_by) VALUES (?, ?, ?, ?)
           ON CONFLICT(employee_id, date) DO UPDATE SET status = excluded.status,
           marked_by = excluded.marked_by, marked_at = datetime('now')""",
        (emp["id"], day.isoformat(), status, user["id"]))
    conn.commit()


def month_view(conn, user, employee_id, year: int, month: int, today: date) -> dict:
    """Every day of the month with what it was: weekend, holiday, leave, or attendance."""
    emp = employees.get_for(conn, user, employee_id)
    if not 1 <= month <= 12 or not 2000 <= year <= 2100:
        raise ValidationError("Pick a valid month.", "month")
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    holidays = holiday_dates(conn)
    marks = {r["date"]: r["status"] for r in conn.execute(
        "SELECT date, status FROM attendance WHERE employee_id = ? AND date BETWEEN ? AND ?",
        (emp["id"], first.isoformat(), last.isoformat()))}
    leaves = conn.execute(
        """SELECT start_date, end_date, leave_type FROM leave_requests WHERE employee_id = ?
           AND status = 'approved' AND start_date <= ? AND end_date >= ?""",
        (emp["id"], last.isoformat(), first.isoformat())).fetchall()
    join = date.fromisoformat(emp["join_date"])
    days, counts = [], {"present": 0, "half_day": 0, "absent": 0, "leave": 0, "unmarked": 0}
    for d in range(1, last.day + 1):
        day = date(year, month, d)
        iso = day.isoformat()
        kind, label = None, ""
        if day < join:
            kind, label = "before_join", "Not joined"
        elif is_weekend(day):
            kind, label = "weekend", "Weekend"
        elif day in holidays:
            kind, label = "holiday", holidays[day]
        else:
            lv = next((l for l in leaves if l["start_date"] <= iso <= l["end_date"]), None)
            if lv:
                kind, label = "leave", f"{lv['leave_type'].capitalize()} leave"
                counts["leave"] += 1
            elif iso in marks:
                kind, label = marks[iso], STATUSES[marks[iso]]
                counts[marks[iso]] += 1
            elif day <= today:
                kind, label = "unmarked", "Not marked"
                counts["unmarked"] += 1
            else:
                kind, label = "future", ""
        days.append({"date": iso, "day": d, "weekday": day.weekday(), "kind": kind, "label": label})
    return {"employee": employees.public(emp),  # no viewer: salary and birth date are left out "year": year, "month": month,
            "month_name": calendar.month_name[month], "days": days, "counts": counts,
            "lead_blanks": first.weekday()}
