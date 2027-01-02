"""Payslips. The salaries are made up (seed file) and the tax is a simple estimate. A month with an
approved payroll run shows that run's figures; any other finished month shows an estimate worked out
the same way, from the CTC, the salary structure and recorded attendance."""
import calendar
from datetime import date

from . import employees
from .errors import NotFound, PermissionDenied
from .leave_rules import holiday_dates, working_days
from .permissions import is_hr

STANDARD_DEDUCTION = 75000
SLABS = [(400000, 0.0), (800000, 0.05), (1200000, 0.10), (1600000, 0.15), (2000000, 0.20), (2400000, 0.25), (None, 0.30)]
REBATE_LIMIT = 1200000            # no tax when taxable income is at or below this


def annual_tax(ctc: int) -> int:
    return tax_on(max(0, ctc - STANDARD_DEDUCTION))


def tax_on(taxable: int) -> int:
    """New regime tax with the rebate and 4% cess, on income after deductions."""
    if taxable <= REBATE_LIMIT:
        return 0
    tax, lower = 0.0, 0
    for upper, rate in SLABS:
        top = taxable if upper is None else min(taxable, upper)
        if top > lower:
            tax += (top - lower) * rate
        if upper is None or taxable <= upper:
            break
        lower = upper
    return round(tax * 1.04)      # plus 4% cess


def _can_see(user, emp):
    from .permissions import manages
    if not (is_hr(user) or user["id"] == emp["id"] or manages(user, emp, "view_salaries")):
        raise PermissionDenied("Payslips are private. You can only see your own.")


def available_months(emp, today: date) -> list[tuple[int, int]]:
    """Completed months from the joining month, newest first, at most 12."""
    join = date.fromisoformat(emp["join_date"])
    out, y, m = [], today.year, today.month
    for _ in range(12):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        if (y, m) < (join.year, join.month):
            break
        out.append((y, m))
    return out


def attendance_days(conn, emp, year: int, month: int) -> dict:
    """Working days in the month, the ones after joining, and the days of loss of pay (absent or unpaid leave)."""
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    join = date.fromisoformat(emp["join_date"])
    hol = holiday_dates(conn, emp["id"])
    work = working_days(first, last, hol)
    paid_from = max(first, join)
    worked_span = [d for d in work if d >= paid_from]
    att = conn.execute("""SELECT status, COUNT(*) AS n FROM attendance WHERE employee_id = ? AND date BETWEEN ? AND ?
                          GROUP BY status""", (emp["id"], first.isoformat(), last.isoformat())).fetchall()
    counts = {r["status"]: r["n"] for r in att}
    lop_days = counts.get("absent", 0) + 0.5 * counts.get("half_day", 0)
    absent_days = lop_days
    for r in conn.execute("""SELECT start_date, end_date, half FROM leave_requests WHERE employee_id = ? AND status = 'approved'
                             AND leave_type IN ('lop', 'sabbatical') AND start_date <= ? AND end_date >= ?""",
                          (emp["id"], last.isoformat(), first.isoformat())):
        s_, e_ = max(first, date.fromisoformat(r["start_date"])), min(last, date.fromisoformat(r["end_date"]))
        span = [d for d in work if s_ <= d <= e_ and d >= paid_from]
        lop_days += 0.5 if r["half"] and span else len(span)
    return {"working_days": len(work), "worked_span": len(worked_span), "lop_days": lop_days, "absent_days": absent_days}


def payslip(conn, user, employee_id, year: int, month: int, today: date) -> dict:
    """The final payslip from an approved payroll run, or an estimate worked out the same way."""
    from . import payroll_run
    emp = employees.get(conn, employee_id)
    _can_see(user, emp)
    final = payroll_run.final_slip(conn, emp["id"], year, month)
    if final:
        return final
    if (year, month) not in available_months(emp, today):
        raise NotFound("No payslip for that month yet.")
    slip = payroll_run.compute(conn, emp, year, month)
    slip["final"] = False
    return slip


def months_for(conn, user, employee_id, today: date) -> list[dict]:
    emp = employees.get(conn, employee_id)
    _can_see(user, emp)
    return [{"year": y, "month": m, "label": f"{calendar.month_name[m]} {y}"} for y, m in available_months(emp, today)]


def tax_summary(conn, user, employee_id, fy: int, today: date) -> dict:
    """A yearly summary like Form 16 for the financial year starting 1 April of `fy`: every month's pay,
    PF, professional tax and income tax held back, and the tax on the year's income."""
    emp = employees.get(conn, employee_id)
    _can_see(user, emp)
    months, tot = [], {"gross": 0, "pf": 0, "pt": 0, "tds": 0, "net": 0}
    for i in range(12):
        y, m = (fy, 4 + i) if i < 9 else (fy + 1, i - 8)
        try:
            s = payslip(conn, user, emp["id"], y, m, today)
        except (NotFound, Exception):
            continue
        ded = dict(s["deductions"])
        row = {"label": f"{calendar.month_abbr[m]} {y}", "final": bool(s.get("final")), "year": y, "month": m,
               "gross": s.get("earned", s["gross"]), "pf": s.get("pf", ded.get("Provident fund (12% of basic)", 0)),
               "pt": s.get("pt", ded.get("Professional tax", 0)), "tds": s.get("tds", ded.get("Income tax (estimate)", 0)),
               "net": s["net"]}
        months.append(row)
        for k in tot:
            tot[k] += row[k]
    taxable = max(0, tot["gross"] - STANDARD_DEDUCTION - tot["pt"])
    return {"employee": {"id": emp["id"], "name": emp["name"], "emp_code": emp["emp_code"], "designation": emp["designation"]},
            "fy": fy, "label": f"April {fy} to March {fy + 1}", "months": months, "totals": tot,
            "standard_deduction": STANDARD_DEDUCTION if months else 0, "taxable": taxable, "tax": tax_on(taxable) if months else 0}
