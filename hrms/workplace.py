"""The rest of day-to-day HR: work from home, helpdesk tickets, resignations,
announcements, birthdays and anniversaries, and the org chart. Plain code, no AI."""
from datetime import date, timedelta

from . import employees
from .errors import NotFound, PermissionDenied, ValidationError
from .leave_rules import holiday_dates, is_weekend
from .permissions import can_decide_leave, is_hr, manages


def _date(value, field="date") -> date:
    try:
        return date.fromisoformat(str(value).strip())
    except (ValueError, AttributeError):
        raise ValidationError("Use a date like 2027-01-15.", field)


def _text(value, field, label, required=True, limit=2000) -> str:
    v = (value or "").strip()
    if required and not v:
        raise ValidationError(f"{label} is required.", field)
    if len(v) > limit:
        raise ValidationError(f"Keep {label.lower()} under {limit} characters.", field)
    return v


# ===================================================================== work from home
WFH_PER_WEEK = 2          # policy section 5
WFH_PROBATION_DAYS = 30   # policy section 5: first month in the office


def wfh_apply(conn, user, data: dict, today: date) -> int:
    emp = employees.get(conn, user["id"])
    day = _date(data.get("date"))
    reason = _text(data.get("reason"), "reason", "Reason", required=False, limit=300)
    half = (data.get("half") or "").strip().lower() or None
    if half not in (None, "first", "second"):
        raise ValidationError("Pick the whole day, the first half or the second half.", "half")
    join = date.fromisoformat(emp["join_date"])
    if day < today - timedelta(days=7):
        raise ValidationError("Work from home can be requested up to a week after the day, not earlier.", "date")
    if day.year > today.year + 1:
        raise ValidationError("That date is too far ahead.", "date")
    if is_weekend(day):
        raise ValidationError("That's a weekend, so there's nothing to request.", "date")
    hol = holiday_dates(conn, emp["id"]).get(day)
    if hol:
        raise ValidationError(f"That's a holiday for you ({hol}).", "date")
    if day < join + timedelta(days=WFH_PROBATION_DAYS):
        raise ValidationError("New joiners work from the office for their first month (policy section 5).", "date")
    iso = day.isoformat()
    if conn.execute("SELECT 1 FROM wfh_requests WHERE employee_id = ? AND date = ? AND status IN ('pending', 'approved')",
                    (emp["id"], iso)).fetchone():
        raise ValidationError("You already have a work from home request for that day.", "date")
    if conn.execute("""SELECT 1 FROM leave_requests WHERE employee_id = ? AND status IN ('pending', 'approved')
                       AND start_date <= ? AND end_date >= ?""", (emp["id"], iso, iso)).fetchone():
        raise ValidationError("You have leave on that day.", "date")
    monday = day - timedelta(days=day.weekday())
    used = conn.execute("""SELECT COALESCE(SUM(CASE WHEN half IS NULL THEN 1 ELSE 0.5 END), 0) FROM wfh_requests
                           WHERE employee_id = ? AND status IN ('pending', 'approved')
                           AND date BETWEEN ? AND ?""", (emp["id"], monday.isoformat(),
                                                         (monday + timedelta(days=6)).isoformat())).fetchone()[0]
    need = 0.5 if half else 1
    if used + need > WFH_PER_WEEK:
        shown = int(used) if float(used).is_integer() else used
        raise ValidationError(f"You already have {shown} work from home days that week. The limit is {WFH_PER_WEEK} a week.", "date")
    cur = conn.execute("INSERT INTO wfh_requests (employee_id, date, reason, status, half) VALUES (?, ?, ?, 'pending', ?)",
                       (emp["id"], iso, reason, half))
    conn.commit()
    from . import approvals
    approvals.settle_if_stuck(conn, emp["id"], "wfh", cur.lastrowid)
    return cur.lastrowid


def _wfh(conn, rid):
    row = conn.execute("SELECT w.*, e.name AS employee_name, e.manager_id FROM wfh_requests w JOIN employees e ON e.id = w.employee_id WHERE w.id = ?",
                       (rid,)).fetchone()
    if not row:
        raise NotFound("No work from home request with that id.")
    return row


def wfh_decide(conn, user, rid, approve: bool) -> None:
    req = _wfh(conn, rid)
    owner = employees.get(conn, req["employee_id"])
    if not can_decide_leave(user, owner):
        raise PermissionDenied("You can't decide your own request." if user["id"] == owner["id"]
                               else "You can only decide requests from your own team.")
    if req["status"] != "pending":
        raise ValidationError(f"This request is already {req['status']}.")
    conn.execute("UPDATE wfh_requests SET status = ?, decided_by = ?, decided_at = datetime('now') WHERE id = ?",
                 ("approved" if approve else "rejected", user["id"], rid))
    conn.commit()


def wfh_cancel(conn, user, rid, today: date) -> None:
    req = _wfh(conn, rid)
    if req["status"] not in ("pending", "approved"):
        raise ValidationError(f"This request is already {req['status']}.")
    if not is_hr(user):
        if user["id"] != req["employee_id"]:
            raise PermissionDenied("You can only cancel your own requests.")
        if req["status"] == "approved" and req["date"] <= today.isoformat():
            raise ValidationError("That day has already started, so ask HR to cancel it.")
    conn.execute("UPDATE wfh_requests SET status = 'cancelled', decided_by = ?, decided_at = datetime('now') WHERE id = ?",
                 (user["id"], rid))
    conn.commit()


def wfh_list(conn, user, scope="mine", status=""):
    sql = ["""SELECT w.*, e.name AS employee_name, e.manager_id, d.name AS decided_by_name FROM wfh_requests w
              JOIN employees e ON e.id = w.employee_id LEFT JOIN employees d ON d.id = w.decided_by WHERE 1=1"""]
    args = []
    if scope == "mine":
        sql.append("AND w.employee_id = ?"); args.append(user["id"])
    elif is_hr(user):
        sql.append("AND w.employee_id != ?"); args.append(user["id"])
    else:
        from . import access
        f, fa = access.team_filter(conn, user, "approve_requests")
        sql.append(f); args += fa
    if status:
        sql.append("AND w.status = ?"); args.append(status)
    sql.append("ORDER BY CASE w.status WHEN 'pending' THEN 0 ELSE 1 END, w.date DESC")
    return conn.execute(" ".join(sql), args).fetchall()


# ===================================================================== helpdesk tickets
CATEGORIES = ["Leave or attendance", "Payroll", "IT or equipment", "Workplace complaint",
              "Harassment (confidential)", "Other"]
TICKET_STATUSES = {"open": "Open", "in_progress": "In progress", "resolved": "Resolved"}


def ticket_create(conn, user, data: dict) -> int:
    cat = (data.get("category") or "").strip()
    if cat not in CATEGORIES:
        raise ValidationError("Pick a category from the list.", "category")
    subject = _text(data.get("subject"), "subject", "Subject", limit=120)
    desc = _text(data.get("description"), "description", "Description", limit=4000)
    confidential = 1 if (cat.startswith("Harassment") or data.get("confidential") in ("1", "on", True, "true")) else 0
    cur = conn.execute("""INSERT INTO tickets (employee_id, category, subject, description, confidential, status)
                          VALUES (?, ?, ?, ?, ?, 'open')""", (user["id"], cat, subject, desc, confidential))
    conn.commit()
    return cur.lastrowid


def ticket_get(conn, user, tid):
    t = conn.execute("""SELECT t.*, e.name AS employee_name, e.emp_code FROM tickets t JOIN employees e ON e.id = t.employee_id
                        WHERE t.id = ?""", (tid,)).fetchone()
    if not t:
        raise NotFound("No ticket with that id.")
    if not (is_hr(user) or t["employee_id"] == user["id"]):
        raise PermissionDenied("Tickets are seen only by the person who raised them and HR.")
    return t


def ticket_comments(conn, tid):
    return conn.execute("""SELECT c.*, e.name AS author_name, e.role AS author_role FROM ticket_comments c
                           JOIN employees e ON e.id = c.author_id WHERE ticket_id = ? ORDER BY c.id""", (tid,)).fetchall()


def ticket_comment(conn, user, tid, body: str) -> None:
    t = ticket_get(conn, user, tid)
    body = _text(body, "body", "Message", limit=2000)
    if t["status"] == "resolved" and not is_hr(user):
        raise ValidationError("This ticket is resolved. Raise a new one if you still need help.")
    conn.execute("INSERT INTO ticket_comments (ticket_id, author_id, body) VALUES (?, ?, ?)", (tid, user["id"], body))
    conn.execute("UPDATE tickets SET updated_at = datetime('now') WHERE id = ?", (tid,))
    conn.commit()


def ticket_set_status(conn, user, tid, status: str) -> None:
    if not is_hr(user):
        raise PermissionDenied("Only HR can change a ticket's status.")
    ticket_get(conn, user, tid)
    if status not in TICKET_STATUSES:
        raise ValidationError("Unknown status.", "status")
    conn.execute("UPDATE tickets SET status = ?, updated_at = datetime('now') WHERE id = ?", (status, tid))
    conn.commit()


def ticket_list(conn, user, status=""):
    sql = ["SELECT t.*, e.name AS employee_name FROM tickets t JOIN employees e ON e.id = t.employee_id WHERE 1=1"]
    args = []
    if not is_hr(user):
        sql.append("AND t.employee_id = ?"); args.append(user["id"])
    if status:
        sql.append("AND t.status = ?"); args.append(status)
    sql.append("ORDER BY CASE t.status WHEN 'open' THEN 0 WHEN 'in_progress' THEN 1 ELSE 2 END, t.updated_at DESC")
    return conn.execute(" ".join(sql), args).fetchall()


# ===================================================================== resignation
NOTICE_DAYS = 60            # policy section 6
PROBATION_NOTICE_DAYS = 15
PROBATION_MONTHS = 3


def _add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    import calendar
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def notice_for(emp, today: date) -> int:
    join = date.fromisoformat(emp["join_date"])
    return PROBATION_NOTICE_DAYS if today < _add_months(join, PROBATION_MONTHS) else NOTICE_DAYS


def resignation_current(conn, employee_id):
    return conn.execute("""SELECT r.*, d.name AS decided_by_name FROM resignations r LEFT JOIN employees d ON d.id = r.decided_by
                           WHERE r.employee_id = ? ORDER BY r.id DESC LIMIT 1""", (employee_id,)).fetchone()


def resign(conn, user, data: dict, today: date) -> int:
    emp = employees.get(conn, user["id"])
    cur = resignation_current(conn, emp["id"])
    if cur and cur["status"] in ("pending", "accepted"):
        raise ValidationError(f"You already have a resignation that is {cur['status']}.")
    reason = _text(data.get("reason"), "reason", "Reason", required=False, limit=1000)
    if data.get("confirm") not in ("1", "on", True, "true", "yes"):
        raise ValidationError("Tick the box to confirm you want to resign.", "confirm")
    days = notice_for(emp, today)
    lwd = today + timedelta(days=days)
    c = conn.execute("""INSERT INTO resignations (employee_id, reason, submitted_on, notice_days, last_working_day, status)
                        VALUES (?, ?, ?, ?, ?, 'pending')""", (emp["id"], reason, today.isoformat(), days, lwd.isoformat()))
    conn.commit()
    from . import approvals
    approvals.settle_if_stuck(conn, emp["id"], "resignation", c.lastrowid)
    return c.lastrowid


def resignation_decide(conn, user, rid, accept: bool, note: str = "") -> None:
    r = conn.execute("SELECT * FROM resignations WHERE id = ?", (rid,)).fetchone()
    if not r:
        raise NotFound("No resignation with that id.")
    owner = employees.get(conn, r["employee_id"])
    if not can_decide_leave(user, owner):
        raise PermissionDenied("You can't decide your own resignation." if user["id"] == owner["id"]
                               else "Only their manager or HR can decide this.")
    if r["status"] != "pending":
        raise ValidationError(f"This resignation is already {r['status']}.")
    conn.execute("UPDATE resignations SET status = ?, decided_by = ?, decided_at = datetime('now'), note = ? WHERE id = ?",
                 ("accepted" if accept else "rejected", user["id"], (note or "").strip()[:500], rid))
    conn.commit()
    if accept:
        from . import lifecycle
        lifecycle.start(conn, None, owner["id"], "offboarding", date.fromisoformat(r["last_working_day"]))


def resignation_withdraw(conn, user, rid) -> None:
    r = conn.execute("SELECT * FROM resignations WHERE id = ?", (rid,)).fetchone()
    if not r or r["employee_id"] != user["id"]:
        raise PermissionDenied("You can only withdraw your own resignation.")
    if r["status"] != "pending":
        raise ValidationError("Only a pending resignation can be withdrawn. Talk to HR.")
    conn.execute("UPDATE resignations SET status = 'withdrawn' WHERE id = ?", (rid,))
    conn.commit()


def resignations_to_decide(conn, user):
    sql = """SELECT r.*, e.name AS employee_name, e.manager_id FROM resignations r JOIN employees e ON e.id = r.employee_id
             WHERE r.employee_id != ? {} ORDER BY CASE r.status WHEN 'pending' THEN 0 ELSE 1 END, r.submitted_on DESC"""
    if is_hr(user):
        return conn.execute(sql.format(""), (user["id"],)).fetchall()
    from . import access
    f, fa = access.team_filter(conn, user, "approve_requests")
    return conn.execute(sql.format(f), [user["id"]] + fa).fetchall()


# ===================================================================== announcements
def announcements(conn, limit=6):
    return conn.execute("""SELECT a.*, e.name AS author_name FROM announcements a LEFT JOIN employees e ON e.id = a.author_id
                           ORDER BY a.pinned DESC, a.created_at DESC, a.id DESC LIMIT ?""", (limit,)).fetchall()


def announce(conn, user, data: dict, today: date) -> int:
    if not is_hr(user):
        raise PermissionDenied("Only HR can post announcements.")
    title = _text(data.get("title"), "title", "Title", limit=120)
    body = _text(data.get("body"), "body", "Message", limit=2000)
    pinned = 1 if data.get("pinned") in ("1", "on", True) else 0
    c = conn.execute("INSERT INTO announcements (title, body, author_id, pinned, created_at) VALUES (?, ?, ?, ?, ?)",
                     (title, body, user["id"], pinned, today.isoformat()))
    conn.commit()
    return c.lastrowid


def announcement_delete(conn, user, aid) -> None:
    if not is_hr(user):
        raise PermissionDenied("Only HR can remove announcements.")
    conn.execute("DELETE FROM announcements WHERE id = ?", (aid,))
    conn.commit()


# ===================================================================== celebrations and org chart
def celebrations(conn, today: date, days: int = 7) -> dict:
    """Birthdays and work anniversaries from today to `days` ahead (active people who have joined)."""
    window = [today + timedelta(days=i) for i in range(days + 1)]
    md = {(d.month, d.day): d for d in window}
    rows = conn.execute("""SELECT id, name, department, designation, birth_date, join_date FROM employees
                           WHERE is_active = 1 AND join_date <= ?""", (today.isoformat(),)).fetchall()
    bdays, annivs = [], []
    for r in rows:
        if r["birth_date"]:
            b = date.fromisoformat(r["birth_date"])
            if (b.month, b.day) in md:
                when = md[(b.month, b.day)]
                bdays.append({"id": r["id"], "name": r["name"], "department": r["department"], "date": when.isoformat(),
                              "is_today": when == today})
        j = date.fromisoformat(r["join_date"])
        if (j.month, j.day) in md:
            when = md[(j.month, j.day)]
            years = when.year - j.year
            if years >= 1:
                annivs.append({"id": r["id"], "name": r["name"], "department": r["department"], "date": when.isoformat(),
                               "years": years, "is_today": when == today})
    key = lambda x: (x["date"], x["name"])
    return {"birthdays": sorted(bdays, key=key), "anniversaries": sorted(annivs, key=key)}


def org_chart(conn) -> list:
    rows = conn.execute("""SELECT id, name, designation, department, role, manager_id FROM employees
                           WHERE is_active = 1 ORDER BY name""").fetchall()
    kids = {}
    for r in rows:
        kids.setdefault(r["manager_id"], []).append(r)
    ids = {r["id"] for r in rows}

    def build(r, depth=0):
        return {"id": r["id"], "name": r["name"], "designation": r["designation"], "department": r["department"],
                "role": r["role"], "reports": [build(k, depth + 1) for k in kids.get(r["id"], [])] if depth < 8 else []}

    roots = [r for r in rows if r["manager_id"] is None or r["manager_id"] not in ids]
    return [build(r) for r in roots]


def team_of(conn, employee) -> dict:
    """Manager, peers and direct reports, for the profile page."""
    mgr = conn.execute("SELECT id, name, designation, email, phone FROM employees WHERE id = ?",
                       (employee["manager_id"],)).fetchone() if employee["manager_id"] else None
    peers = conn.execute("""SELECT id, name, designation FROM employees WHERE manager_id = ? AND id != ? AND is_active = 1
                            ORDER BY name""", (employee["manager_id"], employee["id"])).fetchall() if employee["manager_id"] else []
    return {"manager": mgr, "peers": peers}


def wish(conn, user, to_id, kind: str, today: date) -> str:
    if kind not in ("birthday", "anniversary"):
        raise ValidationError("Unknown kind of wish.")
    to = employees.get(conn, to_id)
    if to["id"] == user["id"]:
        raise ValidationError("That's you. Happy day!")
    if not to["is_active"]:
        raise ValidationError(f"{to['name']} isn't active any more.")
    cel = celebrations(conn, today)
    if not any(c["id"] == to["id"] for c in cel["birthdays" if kind == "birthday" else "anniversaries"]):
        raise ValidationError(f"{to['name'].split(' ')[0]} has no {kind} this week.")
    conn.execute("INSERT OR IGNORE INTO wishes (from_id, to_id, kind, on_date) VALUES (?, ?, ?, ?)",
                 (user["id"], to["id"], kind, today.isoformat()))
    conn.commit()
    return to["name"].split(" ")[0]


def wishes_for(conn, user, today: date) -> list:
    """Who wished this person in the last 7 days."""
    return conn.execute("""SELECT w.kind, e.name FROM wishes w JOIN employees e ON e.id = w.from_id
                           WHERE w.to_id = ? AND w.on_date >= ? ORDER BY w.id DESC""",
                        (user["id"], (today - timedelta(days=7)).isoformat())).fetchall()


def wished_by(conn, user, today: date) -> set:
    return {(r["to_id"], r["kind"]) for r in conn.execute(
        "SELECT to_id, kind FROM wishes WHERE from_id = ? AND on_date >= ?", (user["id"], (today - timedelta(days=7)).isoformat()))}
