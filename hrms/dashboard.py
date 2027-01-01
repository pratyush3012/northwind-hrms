"""Dashboard numbers: headcount, today's attendance, pending approvals."""
from datetime import date

from .leave_rules import holiday_dates, is_weekend
from .permissions import is_hr


def summary(conn, user, today: date) -> dict:
    if is_hr(user):
        scope_sql, scope_args, scope_label = "", [], "Company"
    else:
        from . import access
        scope_sql, scope_args = access.team_filter(conn, user, "view_team")
        scope_label = "Your team"

    iso = today.isoformat()
    # headcount counts people who have started; future joiners are shown separately
    active = conn.execute(f"SELECT COUNT(*) FROM employees e WHERE is_active = 1 AND join_date <= ? {scope_sql}",
                          [iso] + scope_args).fetchone()[0]
    joining = conn.execute(f"SELECT COUNT(*) FROM employees e WHERE is_active = 1 AND join_date > ? {scope_sql}",
                           [iso] + scope_args).fetchone()[0]
    inactive = conn.execute(f"SELECT COUNT(*) FROM employees e WHERE is_active = 0 {scope_sql}", scope_args).fetchone()[0]
    by_dept = conn.execute(
        f"""SELECT COALESCE(NULLIF(department, ''), 'Unassigned') AS dept, COUNT(*) AS n FROM employees e
            WHERE is_active = 1 AND join_date <= ? {scope_sql} GROUP BY dept ORDER BY n DESC, dept""",
        [iso] + scope_args).fetchall()

    holiday = holiday_dates(conn).get(today)
    working_day = not is_weekend(today) and not holiday
    rows = conn.execute(
        f"""SELECT e.id, e.name, e.department,
                   a.status AS att,
                   (SELECT leave_type FROM leave_requests r WHERE r.employee_id = e.id AND r.status = 'approved'
                      AND r.start_date <= ? AND r.end_date >= ?) AS on_leave
            FROM employees e LEFT JOIN attendance a ON a.employee_id = e.id AND a.date = ?
            WHERE e.is_active = 1 AND e.join_date <= ? {scope_sql} ORDER BY e.name""",
        [iso, iso, iso, iso] + scope_args).fetchall()
    att = {"present": 0, "half_day": 0, "absent": 0, "on_leave": 0, "not_marked": 0}
    on_leave_people, unmarked_people = [], []
    for r in rows:
        if r["on_leave"]:
            att["on_leave"] += 1
            on_leave_people.append({"id": r["id"], "name": r["name"], "leave_type": r["on_leave"]})
        elif r["att"]:
            att[r["att"]] += 1
        else:
            att["not_marked"] += 1
            unmarked_people.append({"id": r["id"], "name": r["name"]})

    if is_hr(user):
        pending = conn.execute(
            """SELECT r.*, e.name AS employee_name FROM leave_requests r JOIN employees e ON e.id = r.employee_id
               WHERE r.status = 'pending' AND r.employee_id != ? ORDER BY r.start_date""", (user["id"],)).fetchall()
    else:
        from . import access
        f, fa = access.team_filter(conn, user, "approve_requests")
        pending = conn.execute(
            f"""SELECT r.*, e.name AS employee_name FROM leave_requests r JOIN employees e ON e.id = r.employee_id
               WHERE r.status = 'pending' {f} ORDER BY r.start_date""", fa).fetchall()
    my_pending = conn.execute(
        "SELECT COUNT(*) FROM leave_requests WHERE employee_id = ? AND status = 'pending'", (user["id"],)).fetchone()[0]

    upcoming_holidays = conn.execute(
        "SELECT date, name FROM holidays WHERE date >= ? ORDER BY date LIMIT 4", (iso,)).fetchall()

    return {
        "scope": scope_label,
        "date": iso,
        "headcount": {"active": active, "inactive": inactive, "joining_soon": joining,
                      "by_department": [{"department": r["dept"], "count": r["n"]} for r in by_dept]},
        "today": {"working_day": working_day, "holiday": holiday, "weekend": is_weekend(today),
                  "counts": att, "expected": len(rows), "on_leave": on_leave_people,
                  "not_marked": unmarked_people[:12]},
        "pending_approvals": {"count": len(pending),
                              "items": [{k: p[k] for k in ("id", "employee_id", "employee_name", "leave_type",
                                                          "start_date", "end_date", "days")} for p in pending[:8]]},
        "my_pending": my_pending,
        "upcoming_holidays": [{"date": h["date"], "name": h["name"]} for h in upcoming_holidays],
    }
