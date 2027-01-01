"""Leave requests: apply, approve, reject, cancel. The rules themselves are in leave_rules.py."""
import secrets
from datetime import date, timedelta
from pathlib import Path

from . import employees
from .errors import NotFound, PermissionDenied, ValidationError
from .leave_rules import (BASE_TYPES, EXTRA_TYPES, HALF_DAY_TYPES, LABELS, LEAVE_TYPES, LeaveRuleError,
                          check_new_request, get_balance)
from .permissions import can_decide_leave, is_hr, manages


def _parse(value, field):
    try:
        return date.fromisoformat(str(value).strip())
    except (ValueError, AttributeError):
        raise ValidationError("Use a date like 2027-01-15.", field)


def balances(conn, user, employee_id, today: date, every_type: bool = False) -> dict:
    """Casual and sick (the brief's two) by default; every type with every_type=True."""
    emp = employees.get_for(conn, user, employee_id)
    types = LEAVE_TYPES if every_type else BASE_TYPES
    return {t: get_balance(conn, emp, t, today).as_dict() for t in types}


def type_cards(conn, user, employee_id, today: date) -> list[dict]:
    """The other leave types with what's left, for the leave page."""
    emp = employees.get_for(conn, user, employee_id)
    out = []
    for t, cfg in EXTRA_TYPES.items():
        b = get_balance(conn, emp, t, today).as_dict()
        start = date.fromisoformat(emp["join_date"]) + timedelta(days=cfg.get("min_service", 0))
        out.append({"type": t, "label": cfg["label"], "note": cfg["note"], "unpaid": cfg.get("unpaid", False),
                    "hr_only": cfg.get("hr_only", False), "eligible_from": start.isoformat() if start > today else None, **b})
    return out


def adjust(conn, user, employee_id, data: dict, today: date) -> None:
    """HR adds days to (or takes days from) someone's leave for this year, with a reason."""
    emp = employees.get(conn, employee_id)
    if not (is_hr(user) or manages(user, emp, "adjust_leave")):
        raise PermissionDenied("Only HR can add or take away leave days.")
    t = (data.get("leave_type") or "").strip()
    if t not in LEAVE_TYPES or t == "lop":
        raise ValidationError("Pick a leave type that has a balance.", "leave_type")
    try:
        days = float(data.get("days"))
    except (TypeError, ValueError):
        raise ValidationError("Days must be a number, like 2 or 0.5.", "days")
    if data.get("direction") == "take":
        days = -abs(days)
    elif data.get("direction") == "add":
        days = abs(days)
    if days == 0 or abs(days) > 60 or (days * 2) != int(days * 2):
        raise ValidationError("Use whole or half days, between -60 and 60, not 0.", "days")
    reason = (data.get("reason") or "").strip()
    if len(reason) < 3:
        raise ValidationError("Say why, for example: comp off for the launch weekend.", "reason")
    if days < 0:
        left = get_balance(conn, emp, t, today).available or 0
        if -days > left:
            raise ValidationError(f"{emp['name']} has only {left} {LABELS[t].lower()} day(s) free, so you can take "
                                  f"away at most that.", "days")
    conn.execute("""INSERT INTO leave_adjustments (employee_id, leave_type, year, month, days, reason, added_by)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""", (emp["id"], t, today.year, today.month, days, reason[:300], user["id"]))
    conn.commit()


def remove_adjustment(conn, user, adj_id, reason: str, today: date) -> None:
    """Undo an earlier add or take away. The row stays in the history, marked as removed."""
    a = conn.execute("SELECT * FROM leave_adjustments WHERE id = ?", (adj_id,)).fetchone()
    if not a:
        raise NotFound("No such change.")
    emp = employees.get(conn, a["employee_id"])
    if not (is_hr(user) or manages(user, emp, "adjust_leave")):
        raise PermissionDenied("Only HR can undo a leave change.")
    if a["removed_at"]:
        raise ValidationError("This change was already undone.")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ValidationError("Say why you are undoing it.", "reason")
    if a["days"] > 0:
        left = get_balance(conn, emp, a["leave_type"], date(a["year"], 12, 31) if a["year"] < today.year else today).available or 0
        if a["days"] > left:
            raise ValidationError(f"{emp['name']} has already used some of these days: only {left} "
                                  f"{LABELS[a['leave_type']].lower()} day(s) are free. Take away {left} instead, "
                                  "or cancel a leave first.")
    conn.execute("UPDATE leave_adjustments SET removed_at = ?, removed_by = ?, removed_reason = ? WHERE id = ?",
                 (today.isoformat(), user["id"], reason[:300], adj_id))
    conn.commit()


def adjustment_log(conn, user, employee_id) -> list:
    employees.get_for(conn, user, employee_id)
    return conn.execute("""SELECT a.*, e.name AS added_by_name, r.name AS removed_by_name FROM leave_adjustments a
                           LEFT JOIN employees e ON e.id = a.added_by LEFT JOIN employees r ON r.id = a.removed_by
                           WHERE a.employee_id = ? ORDER BY a.id DESC""", (employee_id,)).fetchall()


CASUAL_NOTICE_DAYS = 3        # policy 3.4: casual leave at least 3 working days ahead
NOTE_AFTER_DAYS = 2           # policy 3.2: sick leave over 2 days in a row needs a doctor's note
NOTE_SUFFIXES = (".pdf", ".jpg", ".jpeg", ".png")


def casual_earliest(conn, today: date) -> date:
    """First day casual leave can start: the 3rd working day after today."""
    from .leave_rules import holiday_dates, is_weekend
    hol, d, n = holiday_dates(conn), today, 0
    while n < CASUAL_NOTICE_DAYS:
        d = d + timedelta(days=1)
        if not is_weekend(d) and d not in hol:
            n += 1
    return d


def _note_dir(conn) -> Path:
    db_file = conn.execute("PRAGMA database_list").fetchone()[2]
    d = Path(db_file).parent / "doctor_notes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _save_note(conn, upload) -> str:
    name, data = upload
    suffix = Path(name or "").suffix.lower()
    if suffix not in NOTE_SUFFIXES:
        raise ValidationError("Attach the doctor's note as a PDF, JPG or PNG.", "doctor_note")
    if not data or len(data) > 2 * 1024 * 1024:
        raise ValidationError("The doctor's note must be a file under 2 MB.", "doctor_note")
    from .security import check_file
    check_file(suffix, data, "doctor_note")
    stored = f"{secrets.token_hex(12)}{suffix}"
    (_note_dir(conn) / stored).write_bytes(data)
    return stored


def needs_note(row) -> bool:
    return row["leave_type"] == "sick" and row["days"] > NOTE_AFTER_DAYS


def attach_note(conn, user, request_id, upload) -> None:
    r = get_request(conn, request_id)
    if r["employee_id"] != user["id"] and not is_hr(user):
        raise PermissionDenied("Only the person on leave or HR can attach the doctor's note.")
    if r["leave_type"] != "sick":
        raise ValidationError("Doctor's notes go with sick leave.")
    if r["status"] in ("rejected", "cancelled"):
        raise ValidationError(f"This request is {r['status']}.")
    conn.execute("UPDATE leave_requests SET doctor_note = ? WHERE id = ?", (_save_note(conn, upload), request_id))
    conn.commit()


def note_path(conn, user, request_id) -> Path:
    r = get_request(conn, request_id)
    if not (is_hr(user) or r["employee_id"] == user["id"] or r["manager_id"] == user["id"]):
        raise PermissionDenied("Only the person, their manager and HR can open a doctor's note.")
    if not r["doctor_note"]:
        raise NotFound("No doctor's note attached.")
    p = _note_dir(conn) / Path(r["doctor_note"]).name
    if not p.exists():
        raise NotFound("The note file is missing.")
    return p


def apply(conn, user, data: dict, today: date, note_upload=None) -> int:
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
    half = (data.get("half") or "").strip().lower() or None
    if half in ("full", "none"):
        half = None
    reason = (data.get("reason") or "").strip()
    if len(reason) > 500:
        raise ValidationError("Keep the reason under 500 characters.", "reason")
    if start.year < today.year:
        raise ValidationError(f"{start.year} is closed, so leave can't be added to it any more. "
                              "Ask HR if a past record needs fixing.", "start_date")
    try:
        days = check_new_request(conn, emp, leave_type, start, end, half=half)
    except LeaveRuleError as e:
        raise ValidationError(e.message, e.field)
    on_behalf = is_hr(user) and target_id != user["id"]
    if leave_type == "casual" and not on_behalf:
        earliest = casual_earliest(conn, today)
        if start < earliest:
            raise ValidationError(
                f"Casual leave needs {CASUAL_NOTICE_DAYS} working days' notice (policy 3.4), so the earliest start is "
                f"{earliest.strftime('%a %d %b')}. If you're unwell, use sick leave instead.", "start_date")
    note = _save_note(conn, note_upload) if note_upload and note_upload[1] else None
    if note and leave_type != "sick":
        raise ValidationError("Doctor's notes go with sick leave.", "doctor_note")
    cur = conn.execute(
        """INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days, half, reason, status, doctor_note)
           VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
        (emp["id"], leave_type, start.isoformat(), end.isoformat(), days, half, reason, note))
    conn.commit()
    if not on_behalf:
        from . import approvals
        approvals.settle_if_stuck(conn, emp["id"], "leave", cur.lastrowid)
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
    if EXTRA_TYPES.get(req["leave_type"], {}).get("hr_only") and not is_hr(user):
        raise PermissionDenied(f"{LABELS[req['leave_type']]} leave is approved by HR.")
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
            from . import access
            f, fa = access.team_filter(conn, user, "approve_requests")
            sql.append(f)
            args += fa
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
    from .leave_rules import optional_dates
    left = {c["type"]: c["available"] for c in type_cards(conn, user, user["id"], today)}
    return {
        "today": today.isoformat(), "year": year, "join_date": emp["join_date"],
        "holidays": {d.isoformat(): n for d, n in holiday_dates(conn, emp["id"]).items()},
        "taken": [dict(r) for r in rows],
        "wfh": [r["date"] for r in wfh],
        "casual_room": {m: _casual_room(join, year, booked, m) for m in range(1, 13)},
        "sick_left": bal["sick"]["available"],
        "casual_earliest": casual_earliest(conn, today).isoformat(),
        "note_after": NOTE_AFTER_DAYS,
        "holiday_years": sorted({d.year for d in holiday_dates(conn)}),
        "entitlement": {"casual": bal["casual"]["entitlement"], "sick": bal["sick"]["entitlement"]},
        "types": {t: {"label": cfg["label"], "days": cfg["days"], "left": left.get(t), "per_request": cfg.get("per_request"),
                      "only_optional": cfg.get("only_optional", False), "note": cfg["note"]}
                  for t, cfg in EXTRA_TYPES.items()},
        "optional": {d.isoformat(): n for d, n in optional_dates(conn).items()},
        "half_types": list(HALF_DAY_TYPES),
    }
