"""HR reports: headcount and attrition, leave, attendance, expenses and ratings. Each report is a
title, column names and rows, so the page and the CSV download come from the same numbers."""
import calendar
import csv
import io
from datetime import date

from .errors import PermissionDenied, ValidationError
from .permissions import is_hr

REPORTS = {
    "headcount": "Headcount and attrition",
    "leave": "Leave taken",
    "attendance": "Attendance",
    "expenses": "Expenses",
    "ratings": "Review ratings",
}


def _months_back(today: date, n: int):
    y, m = today.year, today.month
    out = []
    for _ in range(n):
        out.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(out))


def headcount(conn, today: date, **_):
    depts = conn.execute(
        "SELECT COALESCE(NULLIF(department, ''), 'Unassigned') AS d, COUNT(*) AS n, "
        "SUM(role = 'manager') AS managers, ROUND(AVG((julianday(?) - julianday(join_date)) / 365.25), 1) AS tenure "
        "FROM employees WHERE is_active = 1 AND join_date <= ? GROUP BY d ORDER BY n DESC",
        (today.isoformat(), today.isoformat())).fetchall()
    rows = [[r["d"], r["n"], r["managers"] or 0, r["tenure"]] for r in depts]
    total = sum(r[1] for r in rows)
    months = []
    heads = []
    for y, m in _months_back(today, 12):
        first, last = date(y, m, 1).isoformat(), date(y, m, calendar.monthrange(y, m)[1]).isoformat()
        joined = conn.execute("SELECT COUNT(*) FROM employees WHERE join_date BETWEEN ? AND ?", (first, last)).fetchone()[0]
        left = conn.execute("SELECT COUNT(*) FROM employees WHERE is_active = 0 AND substr(deactivated_at, 1, 10) BETWEEN ? AND ?",
                            (first, last)).fetchone()[0]
        head = conn.execute("SELECT COUNT(*) FROM employees WHERE join_date <= ? AND (is_active = 1 OR substr(deactivated_at, 1, 10) > ?)",
                            (last, last)).fetchone()[0]
        heads.append(head)
        months.append([f"{calendar.month_abbr[m]} {y}", joined, left, head])
    leavers = sum(r[2] for r in months)
    avg = sum(heads) / len(heads) if heads else 0
    attrition = round(100 * leavers / avg, 1) if avg else 0.0
    return {
        "cards": [("People now", total), ("Joined in 12 months", sum(r[1] for r in months)),
                  ("Left in 12 months", leavers), ("Attrition, 12 months", f"{attrition}%")],
        "tables": [
            {"title": "By department", "cols": ["Department", "People", "Managers", "Average years here"], "rows": rows},
            {"title": "Month by month", "cols": ["Month", "Joined", "Left", "Headcount at month end"], "rows": months},
        ],
    }


def leave_report(conn, today: date, year=None, **_):
    year = int(year or today.year)
    from .leave_rules import LABELS
    types = [r[0] for r in conn.execute("SELECT DISTINCT leave_type FROM leave_requests WHERE status = 'approved' "
                                        "AND substr(start_date, 1, 4) = ? ORDER BY leave_type", (str(year),))]
    data = conn.execute(
        "SELECT COALESCE(NULLIF(e.department, ''), 'Unassigned') AS d, l.leave_type AS t, SUM(l.days) AS n FROM leave_requests l "
        "JOIN employees e ON e.id = l.employee_id WHERE l.status = 'approved' AND substr(l.start_date, 1, 4) = ? GROUP BY d, t",
        (str(year),)).fetchall()
    heads = {r["d"]: r["n"] for r in conn.execute(
        "SELECT COALESCE(NULLIF(department, ''), 'Unassigned') AS d, COUNT(*) AS n FROM employees WHERE is_active = 1 GROUP BY d")}
    by = {}
    for r in data:
        by.setdefault(r["d"], {})[r["t"]] = r["n"]
    rows = []
    for d in sorted(set(by) | set(heads)):
        vals = [round(by.get(d, {}).get(t, 0), 1) for t in types]
        total = round(sum(vals), 1)
        rows.append([d, heads.get(d, 0)] + vals + [total, round(total / heads[d], 1) if heads.get(d) else 0])
    pending = conn.execute("SELECT COUNT(*) FROM leave_requests WHERE status = 'pending'").fetchone()[0]
    all_days = round(sum(r[-2] for r in rows), 1)
    return {
        "cards": [("Leave days taken", all_days), ("Requests waiting", pending),
                  ("Days per person", round(all_days / max(1, sum(heads.values())), 1))],
        "tables": [{"title": f"Approved leave days in {year}", "cols": ["Department", "People"] + [LABELS.get(t, t) for t in types]
                    + ["Total", "Per person"], "rows": rows}],
        "year": year,
    }


def attendance_report(conn, today: date, month=None, **_):
    try:
        y, m = (int(x) for x in (month or today.strftime("%Y-%m")).split("-"))
        first = date(y, m, 1)
    except ValueError:
        raise ValidationError("Pick a month like 2027-01.", "month")
    last = date(y, m, calendar.monthrange(y, m)[1])
    data = conn.execute(
        "SELECT COALESCE(NULLIF(e.department, ''), 'Unassigned') AS d, a.status, COUNT(*) AS n, "
        "SUM(a.check_in > '09:45') AS late FROM attendance a JOIN employees e ON e.id = a.employee_id "
        "WHERE a.date BETWEEN ? AND ? GROUP BY d, a.status", (first.isoformat(), last.isoformat())).fetchall()
    by = {}
    for r in data:
        x = by.setdefault(r["d"], {"present": 0, "half_day": 0, "absent": 0, "late": 0})
        x[r["status"]] = x.get(r["status"], 0) + r["n"]
        x["late"] += r["late"] or 0
    rows = []
    for d in sorted(by):
        x = by[d]
        marked = x["present"] + x["half_day"] + x["absent"]
        rows.append([d, x["present"], x["half_day"], x["absent"], x["late"],
                     f"{round(100 * (x['present'] + 0.5 * x['half_day']) / marked)}%" if marked else "-"])
    fixes = conn.execute("SELECT COUNT(*) FROM regularisations WHERE date BETWEEN ? AND ?",
                         (first.isoformat(), last.isoformat())).fetchone()[0]
    tp = sum(r[1] for r in rows)
    ta = sum(r[3] for r in rows)
    return {
        "cards": [("Present days", tp), ("Absent days", ta), ("Late check ins", sum(r[4] for r in rows)),
                  ("Fix requests", fixes)],
        "tables": [{"title": f"{calendar.month_name[m]} {y} by department",
                    "cols": ["Department", "Present", "Half day", "Absent", "Late", "Attendance rate"], "rows": rows}],
        "month": f"{y:04d}-{m:02d}",
        "note": "Per person day by day is in the attendance register.",
    }


def expenses_report(conn, today: date, year=None, **_):
    year = int(year or today.year)
    cats = conn.execute(
        "SELECT category, COUNT(*) AS n, SUM(CASE WHEN status = 'paid' THEN amount ELSE 0 END) AS paid, "
        "SUM(CASE WHEN status = 'approved' THEN amount ELSE 0 END) AS approved, "
        "SUM(CASE WHEN status = 'pending' THEN amount ELSE 0 END) AS pending FROM expense_claims "
        "WHERE substr(spent_on, 1, 4) = ? AND status != 'cancelled' GROUP BY category ORDER BY paid DESC", (str(year),)).fetchall()
    rows = [[c["category"], c["n"], c["paid"] or 0, c["approved"] or 0, c["pending"] or 0] for c in cats]
    depts = conn.execute(
        "SELECT COALESCE(NULLIF(e.department, ''), 'Unassigned') AS d, SUM(x.amount) AS paid FROM expense_claims x "
        "JOIN employees e ON e.id = x.employee_id WHERE x.status = 'paid' AND substr(x.spent_on, 1, 4) = ? GROUP BY d "
        "ORDER BY paid DESC", (str(year),)).fetchall()
    return {
        "cards": [("Paid back", sum(r[2] for r in rows)), ("Approved, not paid", sum(r[3] for r in rows)),
                  ("Waiting", sum(r[4] for r in rows))],
        "money": True,
        "tables": [{"title": f"By category, {year}", "cols": ["Category", "Claims", "Paid", "Approved", "Waiting"], "rows": rows,
                    "money_cols": [2, 3, 4]},
                   {"title": "Paid by department", "cols": ["Department", "Paid"], "rows": [[d["d"], d["paid"]] for d in depts],
                    "money_cols": [1]}],
        "year": year,
    }


def ratings_report(conn, today: date, cycle=None, **_):
    from . import performance
    c = conn.execute("SELECT * FROM review_cycles WHERE id = ?", (cycle,)).fetchone() if cycle else performance.current_cycle(conn)
    if not c:
        return {"cards": [], "tables": [], "note": "No review cycle yet. Open one on the Reviews page."}
    dist = performance.distribution(conn, c["id"])
    total = sum(d["n"] for d in dist)
    stages = conn.execute(
        "SELECT SUM(self_at IS NOT NULL) AS s, SUM(mgr_at IS NOT NULL) AS m, SUM(final_rating IS NOT NULL) AS f "
        "FROM reviews WHERE cycle_id = ?", (c["id"],)).fetchone()
    by_dept = conn.execute(
        "SELECT COALESCE(NULLIF(e.department, ''), 'Unassigned') AS d, COUNT(*) AS n, ROUND(AVG(r.final_rating), 2) AS avg "
        "FROM reviews r JOIN employees e ON e.id = r.employee_id WHERE r.cycle_id = ? AND r.final_rating IS NOT NULL "
        "GROUP BY d ORDER BY avg DESC", (c["id"],)).fetchall()
    return {
        "cards": [("Self reviews", stages["s"] or 0), ("Manager reviews", stages["m"] or 0), ("Final ratings", stages["f"] or 0)],
        "tables": [{"title": f"Final ratings, {c['name']}", "cols": ["Rating", "People", "Share"],
                    "rows": [[f"{d['rating']}. {d['label']}", d["n"], f"{round(100 * d['n'] / total)}%" if total else "-"]
                             for d in dist]},
                   {"title": "Average by department", "cols": ["Department", "People rated", "Average"],
                    "rows": [[r["d"], r["n"], r["avg"]] for r in by_dept]}],
        "cycle": c,
    }


BUILDERS = {"headcount": headcount, "leave": leave_report, "attendance": attendance_report,
            "expenses": expenses_report, "ratings": ratings_report}


def build(conn, user, name: str, today: date, **params):
    if not is_hr(user):
        raise PermissionDenied("Only HR sees company reports.")
    if name not in BUILDERS:
        raise ValidationError("No such report.")
    out = BUILDERS[name](conn, today, **params)
    out["name"], out["title"] = name, REPORTS[name]
    return out


def to_csv(report: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([report["title"]])
    for label, value in report.get("cards", []):
        w.writerow([label, value])
    for t in report["tables"]:
        w.writerow([])
        w.writerow([t["title"]])
        w.writerow(t["cols"])
        w.writerows(t["rows"])
    return buf.getvalue()
