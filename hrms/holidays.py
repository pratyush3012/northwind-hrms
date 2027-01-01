"""Company holidays. HR publishes each year's list (policy section 4). Leave already booked keeps
the number of days it had when it was made; only new requests see a changed list."""
from datetime import date, timedelta

from .errors import NotFound, PermissionDenied, ValidationError
from .permissions import is_hr


def years(conn, today: date) -> list[int]:
    ys = {int(r[0]) for r in conn.execute("SELECT DISTINCT substr(date, 1, 4) FROM holidays")}
    return sorted(ys | {today.year, today.year + 1})


def for_year(conn, year: int):
    return conn.execute("SELECT date, name, optional FROM holidays WHERE substr(date, 1, 4) = ? ORDER BY date",
                        (str(year),)).fetchall()


def has_list(conn, year: int) -> bool:
    return conn.execute("SELECT 1 FROM holidays WHERE substr(date, 1, 4) = ? LIMIT 1", (str(year),)).fetchone() is not None


def add(conn, user, data: dict) -> date:
    from . import access
    if not (is_hr(user) or (access.db() is not None and access.has(access.db(), user, "manage_holidays"))):
        raise PermissionDenied("Only HR can change the holiday list.")
    try:
        d = date.fromisoformat((data.get("date") or "").strip())
    except ValueError:
        raise ValidationError("Use a date like 2028-01-26.", "date")
    name = (data.get("name") or "").strip()
    if not name:
        raise ValidationError("Give the holiday a name.", "name")
    if len(name) > 80:
        raise ValidationError("Keep the name under 80 characters.", "name")
    if conn.execute("SELECT 1 FROM holidays WHERE date = ?", (d.isoformat(),)).fetchone():
        raise ValidationError("There's already a holiday on that date.", "date")
    optional = 1 if str(data.get("optional") or "").lower() in ("1", "on", "true", "yes") else 0
    conn.execute("INSERT INTO holidays (date, name, optional) VALUES (?, ?, ?)", (d.isoformat(), name, optional))
    conn.commit()
    return d


def remove(conn, user, day: str) -> None:
    from . import access
    if not (is_hr(user) or (access.db() is not None and access.has(access.db(), user, "manage_holidays"))):
        raise PermissionDenied("Only HR can change the holiday list.")
    if not conn.execute("SELECT 1 FROM holidays WHERE date = ?", (day,)).fetchone():
        raise NotFound("No holiday on that date.")
    conn.execute("DELETE FROM holidays WHERE date = ?", (day,))
    conn.commit()


# ===================================================================== changes for some people
# HR can make a holiday a working day for chosen people ("work"), for example calling a team in on
# Diwali or taking an optional holiday away, or give chosen people a day off on a working day
# ("off"), for example a local festival for one office. Every change has a reason and stays in the
# list, marked removed when undone. Leave, attendance, work from home and payroll all read the
# person's own calendar through leave_rules.holiday_dates(conn, employee_id).

TARGETS = ("people", "team", "department", "everyone")


def _can_manage(user) -> bool:
    from . import access
    return is_hr(user) or (access.db() is not None and access.has(access.db(), user, "manage_holidays"))


def _targets(conn, user, data) -> list:
    mode = data.get("target") or "people"
    if mode not in TARGETS:
        raise ValidationError("Pick who this is for.", "target")
    active = "is_active = 1"
    if mode == "people":
        ids = data.get("employee_ids") or []
        if isinstance(ids, str):
            ids = [ids]
        ids = [int(i) for i in ids if str(i).isdigit()]
        if not ids:
            raise ValidationError("Pick at least one person.", "employee_ids")
        rows = conn.execute(f"SELECT * FROM employees WHERE {active} AND id IN ({','.join('?' * len(ids))})", ids).fetchall()
    elif mode == "team":
        from . import access
        try:
            mid = int(data.get("manager_id") or 0)
        except ValueError:
            mid = 0
        lead = conn.execute("SELECT * FROM employees WHERE id = ?", (mid,)).fetchone()
        if not lead:
            raise ValidationError("Pick whose team.", "manager_id")
        ids = access.tree(conn, mid)
        if data.get("include_lead"):
            ids = set(ids) | {mid}
        if not ids:
            raise ValidationError(f"{lead['name']} has no one in their team.", "manager_id")
        rows = conn.execute(f"SELECT * FROM employees WHERE {active} AND id IN ({','.join('?' * len(ids))})", list(ids)).fetchall()
    elif mode == "department":
        dept = (data.get("department") or "").strip()
        if not dept:
            raise ValidationError("Pick a department.", "department")
        rows = conn.execute(f"SELECT * FROM employees WHERE {active} AND department = ?", (dept,)).fetchall()
    else:
        rows = conn.execute(f"SELECT * FROM employees WHERE {active}").fetchall()
    if not rows:
        raise ValidationError("No one matches that choice.", "target")
    return rows


def override(conn, user, data: dict, today: date) -> dict:
    """Apply a change for chosen people. Returns {'done': [names], 'skipped': [(name, why)]}."""
    if not _can_manage(user):
        raise PermissionDenied("Only HR can change holidays for people.")
    try:
        d = date.fromisoformat((data.get("date") or "").strip())
    except ValueError:
        raise ValidationError("Pick the date.", "date")
    action = data.get("action")
    if action not in ("work", "off"):
        raise ValidationError("Pick what to do on that day.", "action")
    reason = (data.get("reason") or "").strip()
    if len(reason) < 3:
        raise ValidationError("Say why, for example: release weekend, or local festival for the Chennai office.", "reason")
    hol = conn.execute("SELECT name, optional FROM holidays WHERE date = ?", (d.isoformat(),)).fetchone()
    if action == "work":
        if not hol:
            raise ValidationError("That date isn't a holiday, so there's nothing to take away.", "date")
        name = hol["name"]
    else:
        if d.weekday() >= 5:
            raise ValidationError("That's a weekend already.", "date")
        if hol and not hol["optional"]:
            raise ValidationError(f"That's already a holiday for everyone ({hol['name']}).", "date")
        name = (data.get("name") or "").strip()[:80] or "Day off"
    if d < today - timedelta(days=60):
        raise ValidationError("That date is too far in the past to change.", "date")
    done, skipped = [], []
    for e in _targets(conn, user, data):
        busy = conn.execute(
            "SELECT leave_type, status FROM leave_requests WHERE employee_id = ? AND status IN ('pending', 'approved') "
            "AND start_date <= ? AND end_date >= ?", (e["id"], d.isoformat(), d.isoformat())).fetchone()
        if busy and (action == "off" or busy["leave_type"] == "optional"):
            skipped.append((e["name"], f"has {busy['status']} {busy['leave_type']} leave that day"))
            continue
        conn.execute("UPDATE holiday_overrides SET removed_at = ?, removed_by = ? WHERE employee_id = ? AND date = ? "
                     "AND removed_at IS NULL", (today.isoformat(), user["id"], e["id"], d.isoformat()))
        conn.execute("INSERT INTO holiday_overrides (date, employee_id, action, name, reason, created_by) VALUES (?, ?, ?, ?, ?, ?)",
                     (d.isoformat(), e["id"], action, name, reason[:300], user["id"]))
        done.append(e["name"])
    conn.commit()
    return {"done": done, "skipped": skipped, "date": d, "action": action, "name": name}


def remove_override(conn, user, oid, today: date) -> None:
    if not _can_manage(user):
        raise PermissionDenied("Only HR can change holidays for people.")
    r = conn.execute("SELECT * FROM holiday_overrides WHERE id = ?", (oid,)).fetchone()
    if not r or r["removed_at"]:
        raise NotFound("That change isn't there any more.")
    conn.execute("UPDATE holiday_overrides SET removed_at = ?, removed_by = ? WHERE id = ?", (today.isoformat(), user["id"], oid))
    conn.commit()


def remove_group(conn, user, day: str, action: str, reason: str, today: date) -> int:
    """Undo one change for everyone it was made for (same date, action and reason)."""
    if not _can_manage(user):
        raise PermissionDenied("Only HR can change holidays for people.")
    cur = conn.execute("UPDATE holiday_overrides SET removed_at = ?, removed_by = ? WHERE date = ? AND action = ? AND reason = ? "
                       "AND removed_at IS NULL", (today.isoformat(), user["id"], day, action, reason))
    conn.commit()
    return cur.rowcount


def overrides(conn, year: int, employee_id=None):
    sql = ("SELECT o.*, e.name AS employee_name, e.department, c.name AS created_by_name FROM holiday_overrides o "
           "JOIN employees e ON e.id = o.employee_id LEFT JOIN employees c ON c.id = o.created_by "
           "WHERE o.removed_at IS NULL AND substr(o.date, 1, 4) = ?")
    args = [str(year)]
    if employee_id is not None:
        sql += " AND o.employee_id = ?"
        args.append(employee_id)
    return conn.execute(sql + " ORDER BY o.date, o.action, o.reason, e.name", args).fetchall()


def override_groups(conn, year: int):
    """The changes grouped as HR made them: one row per date, action and reason, with the people."""
    groups = {}
    for r in overrides(conn, year):
        key = (r["date"], r["action"], r["reason"])
        g = groups.setdefault(key, {"date": r["date"], "action": r["action"], "name": r["name"], "reason": r["reason"],
                                    "by": r["created_by_name"], "people": []})
        g["people"].append({"id": r["id"], "name": r["employee_name"]})
    return list(groups.values())
