"""Payslips. The salaries are made up (seed file) and the tax is a simple estimate, not
real payroll. Plain code: every figure comes from the CTC and recorded attendance."""
import calendar
from datetime import date

from . import employees
from .errors import NotFound, PermissionDenied, ValidationError
from .leave_rules import holiday_dates, working_days
from .permissions import is_hr

PF_RATE, PF_CAP = 0.12, 1800      # employee PF: 12% of basic, capped at 12% of 15,000
PROFESSIONAL_TAX = 200
STANDARD_DEDUCTION = 75000
SLABS = [(400000, 0.0), (800000, 0.05), (1200000, 0.10), (1600000, 0.15), (2000000, 0.20), (2400000, 0.25), (None, 0.30)]
REBATE_LIMIT = 1200000            # no tax when taxable income is at or below this


def annual_tax(ctc: int) -> int:
    taxable = max(0, ctc - STANDARD_DEDUCTION)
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


def payslip(conn, user, employee_id, year: int, month: int, today: date) -> dict:
    emp = employees.get(conn, employee_id)
    _can_see(user, emp)
    if (year, month) not in available_months(emp, today):
        raise NotFound("No payslip for that month yet.")
    if not emp["annual_ctc"]:
        raise ValidationError("No salary is set for this employee. HR can add one.")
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

    gross = round(emp["annual_ctc"] / 12)
    basic = round(gross * 0.5)
    hra = round(gross * 0.2)
    special = gross - basic - hra
    prorate = len(worked_span) / len(work) if work else 1
    per_day = gross / len(work) if work else 0
    lop = round(per_day * lop_days)
    joining_adj = round(gross * (1 - prorate))
    earned = gross - joining_adj - lop
    from .claims import paid_in_month
    reimbursed = paid_in_month(conn, emp["id"], year, month)
    pf = min(PF_CAP, round(basic * PF_RATE * prorate))
    pt = PROFESSIONAL_TAX if earned > 0 else 0
    tds = round(annual_tax(emp["annual_ctc"]) / 12 * prorate)
    deductions = [("Provident fund (12% of basic)", pf), ("Professional tax", pt), ("Income tax (estimate)", tds)]
    if lop:
        what = "absent" if lop_days == absent_days else ("unpaid leave" if not absent_days else "absent or unpaid leave")
        deductions.insert(0, (f"Loss of pay ({lop_days:g} day{'s' if lop_days != 1 else ''} {what})", lop))
    if joining_adj:
        deductions.insert(0, ("Days before joining", joining_adj))
    total_ded = sum(v for _, v in deductions)
    return {
        "employee": {"id": emp["id"], "name": emp["name"], "emp_code": emp["emp_code"], "designation": emp["designation"],
                     "department": emp["department"]},
        "year": year, "month": month, "month_name": calendar.month_name[month],
        "working_days": len(work), "paid_days": round(len(worked_span) - lop_days, 1), "lop_days": lop_days,
        "earnings": [("Basic", basic), ("House rent allowance", hra), ("Special allowance", special)],
        "gross": gross, "deductions": deductions, "total_deductions": total_ded, "net": gross - total_ded + reimbursed,
        "reimbursed": reimbursed,
        "annual_ctc": emp["annual_ctc"],
    }


def months_for(conn, user, employee_id, today: date) -> list[dict]:
    emp = employees.get(conn, employee_id)
    _can_see(user, emp)
    return [{"year": y, "month": m, "label": f"{calendar.month_name[m]} {y}"} for y, m in available_months(emp, today)]
