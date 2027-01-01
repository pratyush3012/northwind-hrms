"""Leave requests: apply, approve, reject, cancel. The rules themselves are in leave_rules.py."""
from datetime import date

from . import employees
from .errors import NotFound, PermissionDenied, ValidationError
from .leave_rules import LEAVE_TYPES, LeaveRuleError, check_new_request, get_balance
from .permissions import can_decide_leave, is_hr, manages


def _parse(value, field):
    try:
        return date.fromisoformat(str(value).strip())
    except (ValueError, AttributeError):
        raise ValidationError("Use a date like 2027-01-15.", field)


def balances(conn, user, employee_id, today: date) -> dict:
    emp = employees.get_for(conn, user, employee_id)
    return {t: get_balance(conn, emp, t, today).as_dict() for t in LEAVE_TYPES}


def apply(conn, user, data: dict, today: date) -> int:
    """Apply for leave. HR may apply on someone's behalf by passing employee_id."""
    target_id = data.get("employee_id") or user["id"]
    try:
        target_id = int(target_id)
    except (TypeError, ValueError):
        raise ValidationError("Unknown employee.", "employee_id")
    if target_id != user["id"] and not is_hr(user):
        raise PermissionDenied("You can only apply for leave for yourself.")
    emp = employees.get(conn, target_id)
    if not emp["is_active"]:
        raise ValidationError(f"{emp['name']} is deactivated.")
    leave_type = (data.get("leave_type") or "").strip().lower()
    if not data.get("start_date"):
        raise ValidationError("Start date is required.", "start_date")
    start = _parse(data.get("start_date"), "start_date")
    end = _parse(data.get("end_date") or data.get("start_date"), "end_date")
    reason = (data.get("reason") or "").strip()
    if len(reason) > 500:
        raise ValidationError("Keep the reason under 500 characters.", "reason")
    try:
        days = check_new_request(conn, emp, leave_type, start, end)
    except LeaveRuleError as e:
        raise ValidationError(e.message, e.field)
    cur = conn.execute(
        """INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days, reason, status)
           VALUES (?, ?, ?, ?, ?, ?, 'pending')""",
        (emp["id"], leave_type, start.isoformat(), end.isoformat(), days, reason))
    conn.commit()
    return cur.lastrowid


def get_request(conn, request_id):
    row = conn.execute(
        """SELECT r.*, e.name AS employee_name, e.manager_id, e.emp_code, d.name AS decided_by_name
           FROM leave_requests r JOIN employees e ON e.id = r.employee_id
           LEFT JOIN employees d ON d.id = r.decided_by WHERE r.id = ?""", (request_id,)).fetchone()
    if not row:
        raise NotFound("No leave request with that id.")
    return row


def _owner(conn, req):
    return employees.get(conn, req["employee_id"])


def decide(conn, user, request_id, approve: bool, note: str = "") -> None:
    req = get_request(conn, request_id)
    owner = _owner(conn, req)
    if not can_decide_leave(user, owner):
        if user["id"] == owner["id"]:
            raise PermissionDenied("You can't approve or reject your own leave.")
        raise PermissionDenied("You can only approve or reject leave for your own team.")
    if req["status"] != "pending":
        raise ValidationError(f"This request is already {req['status']}.")
    conn.execute(
        """UPDATE leave_requests SET status = ?, decided_by = ?, decided_at = datetime('now'), decision_note = ?
           WHERE id = ?""", ("approved" if approve else "rejected", user["id"], (note or "").strip()[:500], req["id"]))
    conn.commit()


def cancel(conn, user, request_id, today: date) -> None:
    """The employee can cancel a pending request, or an approved one that hasn't started yet.
    HR can cancel any pending or approved request. The days go back to the balance."""
    req = get_request(conn, request_id)
    owner = _owner(conn, req)
    if req["status"] not in ("pending", "approved"):
        raise ValidationError(f"This request is already {req['status']}.")
    if not is_hr(user):
        if user["id"] != owner["id"]:
            raise PermissionDenied("You can only cancel your own leave.")
        if req["status"] == "approved" and date.fromisoformat(req["start_date"]) <= today:
            raise ValidationError("This leave has already started, so ask HR to cancel it.")
    conn.execute(
        """UPDATE leave_requests SET status = 'cancelled', decided_by = ?, decided_at = datetime('now'),
           decision_note = COALESCE(NULLIF(decision_note, ''), 'Cancelled') WHERE id = ?""",
        (user["id"], req["id"]))
    conn.commit()


def list_for(conn, user, scope: str = "mine", status: str = "", employee_id=None) -> list:
    """scope: mine | team (manager's reports, HR: everyone) | employee (one person)."""
    sql = ["""SELECT r.*, e.name AS employee_name, e.emp_code, e.manager_id, d.name AS decided_by_name
              FROM leave_requests r JOIN employees e ON e.id = r.employee_id
              LEFT JOIN employees d ON d.id = r.decided_by WHERE 1=1"""]
    args = []
    if scope == "mine":
        sql.append("AND r.employee_id = ?")
        args.append(user["id"])
    elif scope == "employee":
        emp = employees.get_for(conn, user, employee_id)
        sql.append("AND r.employee_id = ?")
        args.append(emp["id"])
    elif scope == "team":
        if is_hr(user):
            sql.append("AND r.employee_id != ?")
            args.append(user["id"])
        else:
            sql.append("AND e.manager_id = ?")
            args.append(user["id"])
    else:
        raise ValidationError("Unknown list.")
    if status:
        if status not in ("pending", "approved", "rejected", "cancelled"):
            raise ValidationError("Unknown status.", "status")
        sql.append("AND r.status = ?")
        args.append(status)
    sql.append("ORDER BY CASE r.status WHEN 'pending' THEN 0 ELSE 1 END, r.start_date DESC")
    return conn.execute(" ".join(sql), args).fetchall()


def as_dict(row) -> dict:
    return {k: row[k] for k in row.keys()}


def picker_data(conn, user, today: date) -> dict:
    """What the interactive leave calendar needs to warn before the server does."""
    from .leave_rules import _casual_room, _requests_in_year, holiday_dates
    emp = employees.get(conn, user["id"])
    join = date.fromisoformat(emp["join_date"])
    year = today.year
    booked = [(date.fromisoformat(r["start_date"]).month, r["days"]) for r in _requests_in_year(conn, emp["id"], "casual", year)]
    rows = conn.execute("""SELECT start_date, end_date, status, leave_type FROM leave_requests
                           WHERE employee_id = ? AND status IN ('pending', 'approved')""", (emp["id"],)).fetchall()
    wfh = conn.execute("""SELECT date FROM wfh_requests WHERE employee_id = ? AND status IN ('pending', 'approved')""",
                       (emp["id"],)).fetchall()
    bal = balances(conn, user, user["id"], today)
    return {
        "today": today.isoformat(), "year": year, "join_date": emp["join_date"],
        "holidays": {d.isoformat(): n for d, n in holiday_dates(conn).items()},
        "taken": [dict(r) for r in rows],
        "wfh": [r["date"] for r in wfh],
        "casual_room": {m: _casual_room(join, year, booked, m) for m in range(1, 13)},
        "sick_left": bal["sick"]["available"],
        "entitlement": {"casual": bal["casual"]["entitlement"], "sick": bal["sick"]["entitlement"]},
    }
