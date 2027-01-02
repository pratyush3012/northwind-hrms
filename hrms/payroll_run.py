"""Payroll: salary structures, the monthly payroll run and what it posts to the books.

A structure says how a monthly gross is split (basic, HRA, fixed allowances, special allowance)
and which statutory deductions apply (PF, ESI, professional tax by state). A run works out every
employee's pay for one month from their structure and attendance, waits for a second person to
approve it, then posts journal entries to the finance ledger and, once paid, clears the payable.
The statutory rates are simplified Indian rules for a demo, not tax advice."""
import calendar
import json
from datetime import date

from . import access, finance
from .errors import NotFound, PermissionDenied, ValidationError

PF_RATE, PF_WAGE_CAP = 0.12, 15000          # 12% of basic; "capped" means of at most 15,000
ESI_LIMIT, ESI_EMP, ESI_ER = 21000, 0.0075, 0.0325
PF_MODES = {"capped": "12% of basic, basic capped at ₹15,000", "full": "12% of the full basic", "none": "No PF"}
PT_STATES = {"Karnataka": "Karnataka", "Maharashtra": "Maharashtra", "West Bengal": "West Bengal",
             "Telangana": "Telangana", "None": "No professional tax (Delhi, UP, Haryana)"}
STATUS = {"draft": "Draft", "approved": "Approved and posted", "paid": "Paid"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS salary_structures (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    basic_pct   INTEGER NOT NULL DEFAULT 50 CHECK (basic_pct BETWEEN 30 AND 80),
    hra_pct     INTEGER NOT NULL DEFAULT 40 CHECK (hra_pct BETWEEN 0 AND 50),
    conveyance  INTEGER NOT NULL DEFAULT 1600 CHECK (conveyance >= 0),
    medical     INTEGER NOT NULL DEFAULT 1250 CHECK (medical >= 0),
    pf_mode     TEXT NOT NULL DEFAULT 'capped' CHECK (pf_mode IN ('capped', 'full', 'none')),
    esi         INTEGER NOT NULL DEFAULT 1,
    pt_state    TEXT NOT NULL DEFAULT 'Karnataka',
    is_default  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS employee_structures (
    employee_id  INTEGER PRIMARY KEY REFERENCES employees(id),
    structure_id INTEGER NOT NULL REFERENCES salary_structures(id),
    set_by       INTEGER REFERENCES employees(id),
    set_at       TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS pay_runs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    year         INTEGER NOT NULL,
    month        INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
    status       TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'paid')),
    people       INTEGER NOT NULL DEFAULT 0,
    gross        INTEGER NOT NULL DEFAULT 0,
    deductions   INTEGER NOT NULL DEFAULT 0,
    net          INTEGER NOT NULL DEFAULT 0,
    employer     INTEGER NOT NULL DEFAULT 0,
    created_by   INTEGER REFERENCES employees(id),
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    approved_by  INTEGER REFERENCES employees(id),
    approved_at  TEXT,
    paid_by      INTEGER REFERENCES employees(id),
    paid_at      TEXT,
    paid_on      TEXT,
    UNIQUE (year, month)
);
CREATE TABLE IF NOT EXISTS pay_run_lines (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id       INTEGER NOT NULL REFERENCES pay_runs(id) ON DELETE CASCADE,
    employee_id  INTEGER NOT NULL REFERENCES employees(id),
    department   TEXT,
    gross        INTEGER NOT NULL,
    earned       INTEGER NOT NULL,
    deductions   INTEGER NOT NULL,
    net          INTEGER NOT NULL,
    pf           INTEGER NOT NULL DEFAULT 0,
    esi          INTEGER NOT NULL DEFAULT 0,
    pt           INTEGER NOT NULL DEFAULT 0,
    tds          INTEGER NOT NULL DEFAULT 0,
    employer_pf  INTEGER NOT NULL DEFAULT 0,
    employer_esi INTEGER NOT NULL DEFAULT 0,
    reimbursed   INTEGER NOT NULL DEFAULT 0,
    slip         TEXT NOT NULL,
    UNIQUE (run_id, employee_id)
);
CREATE INDEX IF NOT EXISTS idx_pay_lines_emp ON pay_run_lines (employee_id, run_id);
CREATE INDEX IF NOT EXISTS idx_pay_runs_period ON pay_runs (year, month);
"""

DEFAULT_STRUCTURES = [
    # name, basic %, HRA % of basic, conveyance, medical, PF, ESI, PT state, default
    ("Standard", 50, 40, 1600, 1250, "capped", 1, "Karnataka", 1),
    ("Senior", 40, 50, 1600, 1250, "capped", 0, "Karnataka", 0),
    ("Mumbai office", 50, 50, 1600, 1250, "full", 1, "Maharashtra", 0),
]


def ensure(conn) -> None:
    conn.executescript(SCHEMA)
    if not conn.execute("SELECT 1 FROM salary_structures LIMIT 1").fetchone():
        conn.executemany("""INSERT INTO salary_structures (name, basic_pct, hra_pct, conveyance, medical, pf_mode, esi, pt_state, is_default)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", DEFAULT_STRUCTURES)
    conn.commit()


# ----------------------------------------------------------------- who may
def can(conn, user) -> bool:
    return bool(user) and access.has(conn, user, "run_payroll")


def require(conn, user) -> None:
    if not can(conn, user):
        raise PermissionDenied("Only HR and people given payroll access can run payroll.")


def runners(conn, exclude_id=None) -> list:
    rows = conn.execute("SELECT * FROM employees WHERE is_active = 1").fetchall()
    return [r for r in rows if r["id"] != exclude_id and access.has(conn, r, "run_payroll")]


# ----------------------------------------------------------------- statutory rules
def professional_tax(state: str, earned: int, month: int) -> int:
    """Monthly professional tax on what was earned, simplified state slabs."""
    if earned <= 0:
        return 0
    if state == "Karnataka":
        return (300 if month == 2 else 200) if earned >= 25000 else 0
    if state == "Maharashtra":
        if earned > 10000:
            return 300 if month == 2 else 200
        return 175 if earned > 7500 else 0
    if state == "West Bengal":
        for floor, tax in ((40000, 200), (25000, 150), (15000, 130), (10000, 110)):
            if earned > floor:
                return tax
        return 0
    if state == "Telangana":
        return 200 if earned > 20000 else (150 if earned > 15000 else 0)
    return 0


def split(structure, gross: int) -> list[tuple[str, int]]:
    """The earnings lines for a monthly gross. Special allowance takes whatever is left."""
    basic = round(gross * structure["basic_pct"] / 100)
    hra = round(basic * structure["hra_pct"] / 100)
    left = gross - basic - hra
    conv = min(structure["conveyance"], max(0, left))
    left -= conv
    med = min(structure["medical"], max(0, left))
    left -= med
    lines = [("Basic", basic), ("House rent allowance", hra)]
    if conv:
        lines.append(("Conveyance allowance", conv))
    if med:
        lines.append(("Medical allowance", med))
    lines.append(("Special allowance", left))
    return lines


# ----------------------------------------------------------------- structures
def structures(conn) -> list[dict]:
    rows = [dict(r) for r in conn.execute(
        """SELECT s.*, (SELECT COUNT(*) FROM employee_structures es JOIN employees e ON e.id = es.employee_id
                        WHERE es.structure_id = s.id AND e.is_active = 1) AS people
           FROM salary_structures s ORDER BY s.is_default DESC, s.name""")]
    loose = conn.execute("""SELECT COUNT(*) FROM employees e WHERE e.is_active = 1 AND e.annual_ctc > 0
                            AND NOT EXISTS (SELECT 1 FROM employee_structures es WHERE es.employee_id = e.id)""").fetchone()[0]
    if rows:
        rows[0]["people"] += loose            # anyone not moved anywhere is on the default
    return rows


def structure(conn, sid) -> dict:
    r = conn.execute("SELECT * FROM salary_structures WHERE id = ?", (sid,)).fetchone()
    if not r:
        raise NotFound("No such salary structure.")
    return dict(r)


def structure_for(conn, employee_id) -> dict:
    r = conn.execute("""SELECT s.* FROM employee_structures es JOIN salary_structures s ON s.id = es.structure_id
                        WHERE es.employee_id = ?""", (employee_id,)).fetchone()
    if not r:
        r = conn.execute("SELECT * FROM salary_structures ORDER BY is_default DESC, id LIMIT 1").fetchone()
    return dict(r) if r else dict(zip(("name", "basic_pct", "hra_pct", "conveyance", "medical", "pf_mode", "esi", "pt_state"),
                                      DEFAULT_STRUCTURES[0][:8]))


def _int(v, field, words, lo, hi):
    try:
        n = int(str(v).strip().replace(",", ""))
    except (TypeError, ValueError):
        raise ValidationError(f"{words} has to be a whole number.", field) from None
    if not lo <= n <= hi:
        raise ValidationError(f"{words} has to be between {lo:,} and {hi:,}.", field)
    return n


def save_structure(conn, user, data: dict, sid=None) -> int:
    require(conn, user)
    name = (data.get("name") or "").strip()
    if len(name) < 2:
        raise ValidationError("Give the structure a name.", "name")
    vals = (name[:60], _int(data.get("basic_pct"), "basic_pct", "Basic", 30, 80), _int(data.get("hra_pct"), "hra_pct", "HRA", 0, 50),
            _int(data.get("conveyance") or 0, "conveyance", "Conveyance", 0, 50000),
            _int(data.get("medical") or 0, "medical", "Medical", 0, 50000))
    pf = data.get("pf_mode") or "capped"
    state = data.get("pt_state") or "Karnataka"
    if pf not in PF_MODES:
        raise ValidationError("Pick how PF is worked out.", "pf_mode")
    if state not in PT_STATES:
        raise ValidationError("Pick the state for professional tax.", "pt_state")
    esi = 1 if data.get("esi") in ("1", "on", True, 1) else 0
    clash = conn.execute("SELECT id FROM salary_structures WHERE name = ? AND id IS NOT ?", (vals[0], sid)).fetchone()
    if clash:
        raise ValidationError("There's already a structure with that name.", "name")
    if sid:
        structure(conn, sid)
        conn.execute("""UPDATE salary_structures SET name = ?, basic_pct = ?, hra_pct = ?, conveyance = ?, medical = ?, pf_mode = ?,
                        esi = ?, pt_state = ? WHERE id = ?""", (*vals, pf, esi, state, sid))
    else:
        sid = conn.execute("""INSERT INTO salary_structures (name, basic_pct, hra_pct, conveyance, medical, pf_mode, esi, pt_state)
                              VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (*vals, pf, esi, state)).lastrowid
    conn.commit()
    return sid


def assign(conn, user, structure_id, employee_ids) -> int:
    require(conn, user)
    structure(conn, structure_id)
    ids = []
    for e in employee_ids:
        try:
            ids.append(int(e))
        except (TypeError, ValueError):
            continue
    if not ids:
        raise ValidationError("Pick at least one person.", "employee_ids")
    n = 0
    for eid in ids:
        if conn.execute("SELECT 1 FROM employees WHERE id = ?", (eid,)).fetchone():
            conn.execute("""INSERT INTO employee_structures (employee_id, structure_id, set_by) VALUES (?, ?, ?)
                            ON CONFLICT(employee_id) DO UPDATE SET structure_id = excluded.structure_id, set_by = excluded.set_by,
                            set_at = datetime('now')""", (eid, structure_id, user["id"]))
            n += 1
    conn.commit()
    return n


# ----------------------------------------------------------------- one person's month
def compute(conn, emp, year: int, month: int) -> dict:
    """One employee's pay for a month, in the payslip's shape, plus employer contributions."""
    from .payroll import annual_tax, attendance_days
    from .claims import paid_in_month
    if not emp["annual_ctc"]:
        raise ValidationError("No salary is set for this employee. HR can add one.")
    s = structure_for(conn, emp["id"])
    days = attendance_days(conn, emp, year, month)
    gross = round(emp["annual_ctc"] / 12)
    earnings = split(s, gross)
    basic = earnings[0][1]
    work = days["working_days"]
    prorate = days["worked_span"] / work if work else 1
    per_day = gross / work if work else 0
    lop = round(per_day * days["lop_days"])
    joining_adj = round(gross * (1 - prorate))
    earned = max(0, gross - joining_adj - lop)
    share = earned / gross if gross else 0
    pf_base = 0 if s["pf_mode"] == "none" else (min(basic, PF_WAGE_CAP) if s["pf_mode"] == "capped" else basic)
    pf = round(pf_base * PF_RATE * share)
    esi_on = s["esi"] and gross <= ESI_LIMIT
    esi = -(-round(earned * ESI_EMP * 100) // 100) if esi_on and earned else 0      # rounded up to the rupee
    esi_er = -(-round(earned * ESI_ER * 100) // 100) if esi_on and earned else 0
    pt = professional_tax(s["pt_state"], earned, month)
    tds = round(annual_tax(emp["annual_ctc"]) / 12 * prorate)
    deductions = []
    if joining_adj:
        deductions.append(("Days before joining", joining_adj))
    if lop:
        lop_days, absent = days["lop_days"], days["absent_days"]
        what = "absent" if lop_days == absent else ("unpaid leave" if not absent else "absent or unpaid leave")
        deductions.append((f"Loss of pay ({lop_days:g} day{'s' if lop_days != 1 else ''} {what})", lop))
    if pf:
        deductions.append(("Provident fund (12% of basic)", pf))
    if esi:
        deductions.append(("ESI (0.75%)", esi))
    if pt:
        deductions.append(("Professional tax", pt))
    deductions.append(("Income tax (estimate)", tds))
    from .payouts import recovery_for
    recoveries = recovery_for(conn, emp["id"], year, month)
    for _lid, label, amt in recoveries:
        deductions.append((label, amt))
    total_ded = sum(v for _, v in deductions)
    reimbursed = paid_in_month(conn, emp["id"], year, month)
    return {
        "employee": {"id": emp["id"], "name": emp["name"], "emp_code": emp["emp_code"], "designation": emp["designation"],
                     "department": emp["department"]},
        "year": year, "month": month, "month_name": calendar.month_name[month],
        "working_days": work, "paid_days": round(days["worked_span"] - days["lop_days"], 1), "lop_days": days["lop_days"],
        "earnings": earnings, "gross": gross, "earned": earned, "deductions": deductions, "total_deductions": total_ded,
        "net": gross - total_ded + reimbursed, "reimbursed": reimbursed, "annual_ctc": emp["annual_ctc"],
        "pf": pf, "esi": esi, "pt": pt, "tds": tds, "employer_pf": pf, "employer_esi": esi_er,
        "structure": s["name"], "pt_state": s["pt_state"],
        "recovery": sum(a for _, _, a in recoveries), "recoveries": [[lid, amt] for lid, _, amt in recoveries],
    }


def final_slip(conn, employee_id, year, month):
    """The payslip from an approved or paid run, if there is one."""
    r = conn.execute("""SELECT l.slip, r.status FROM pay_run_lines l JOIN pay_runs r ON r.id = l.run_id
                        WHERE l.employee_id = ? AND r.year = ? AND r.month = ? AND r.status != 'draft'""",
                     (employee_id, year, month)).fetchone()
    if not r:
        return None
    slip = json.loads(r["slip"])
    slip["earnings"] = [tuple(x) for x in slip["earnings"]]
    slip["deductions"] = [tuple(x) for x in slip["deductions"]]
    slip["final"] = True
    return slip


# ----------------------------------------------------------------- runs
def _month_end(year, month):
    return date(year, month, calendar.monthrange(year, month)[1])


def open_months(conn, today: date) -> list[tuple[int, int]]:
    """Months a new run can be made for: the last three finished months, and this one from the 25th."""
    out, y, m = [], today.year, today.month
    if today.day >= 25:
        out.append((y, m))
    for _ in range(3):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        out.append((y, m))
    have = {(r["year"], r["month"]) for r in conn.execute("SELECT year, month FROM pay_runs")}
    return [p for p in out if p not in have]


def _people(conn, year, month):
    first, last = date(year, month, 1), _month_end(year, month)
    rows = conn.execute("""SELECT * FROM employees WHERE annual_ctc > 0 AND join_date <= ?
                           AND (is_active = 1 OR date(deactivated_at) >= ?) ORDER BY department, name""",
                        (last.isoformat(), first.isoformat())).fetchall()
    from .payouts import settled_by
    return [e for e in rows if not settled_by(conn, e["id"], year, month)]   # a final settlement already pays them


def _fill(conn, run_id, year, month) -> None:
    conn.execute("DELETE FROM pay_run_lines WHERE run_id = ?", (run_id,))
    conn.execute("DELETE FROM loan_recoveries WHERE run_id = ?", (run_id,))
    tot = {"people": 0, "gross": 0, "deductions": 0, "net": 0, "employer": 0}
    for emp in _people(conn, year, month):
        s = compute(conn, emp, year, month)
        conn.execute("""INSERT INTO pay_run_lines (run_id, employee_id, department, gross, earned, deductions, net, pf, esi, pt, tds,
                                                   employer_pf, employer_esi, reimbursed, slip)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                     (run_id, emp["id"], emp["department"], s["gross"], s["earned"], s["total_deductions"], s["net"], s["pf"],
                      s["esi"], s["pt"], s["tds"], s["employer_pf"], s["employer_esi"], s["reimbursed"], json.dumps(s)))
        tot["people"] += 1
        tot["gross"] += s["earned"]
        tot["deductions"] += s["pf"] + s["esi"] + s["pt"] + s["tds"] + s["recovery"]
        for lid, amt in s["recoveries"]:
            conn.execute("INSERT INTO loan_recoveries (loan_id, run_id, amount) VALUES (?, ?, ?)", (lid, run_id, amt))
        tot["net"] += s["net"]
        tot["employer"] += s["employer_pf"] + s["employer_esi"]
    conn.execute("UPDATE pay_runs SET people = :people, gross = :gross, deductions = :deductions, net = :net, employer = :employer "
                 "WHERE id = :id", {**tot, "id": run_id})


def create_run(conn, user, year: int, month: int, today: date) -> int:
    require(conn, user)
    if (year, month) not in open_months(conn, today):
        if conn.execute("SELECT 1 FROM pay_runs WHERE year = ? AND month = ?", (year, month)).fetchone():
            raise ValidationError(f"There's already a payroll run for {calendar.month_name[month]} {year}.", "month")
        raise ValidationError("Pick one of the last three finished months, or this month from the 25th.", "month")
    rid = conn.execute("INSERT INTO pay_runs (year, month, created_by) VALUES (?, ?, ?)", (year, month, user["id"])).lastrowid
    _fill(conn, rid, year, month)
    conn.commit()
    return rid


def run(conn, user, run_id) -> dict:
    require(conn, user)
    r = conn.execute("""SELECT r.*, c.name AS created_by_name, a.name AS approved_by_name, p.name AS paid_by_name
                        FROM pay_runs r LEFT JOIN employees c ON c.id = r.created_by LEFT JOIN employees a ON a.id = r.approved_by
                        LEFT JOIN employees p ON p.id = r.paid_by WHERE r.id = ?""", (run_id,)).fetchone()
    if not r:
        raise NotFound("No such payroll run.")
    out = dict(r)
    out["label"] = f"{calendar.month_name[out['month']]} {out['year']}"
    t = conn.execute("""SELECT COALESCE(SUM(pf), 0) pf, COALESCE(SUM(esi), 0) esi, COALESCE(SUM(pt), 0) pt, COALESCE(SUM(tds), 0) tds,
                               COALESCE(SUM(employer_pf), 0) employer_pf, COALESCE(SUM(employer_esi), 0) employer_esi,
                               COALESCE(SUM(reimbursed), 0) reimbursed, COALESCE(SUM(gross), 0) full_gross
                        FROM pay_run_lines WHERE run_id = ?""", (run_id,)).fetchone()
    out.update(dict(t))
    out["recovery"] = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM loan_recoveries WHERE run_id = ?", (run_id,)).fetchone()[0]
    out["cost"] = out["gross"] + out["employer"]
    return out


def lines(conn, user, run_id, q: str = "", page: int = 1, per=50) -> dict:
    require(conn, user)
    where, args = "l.run_id = ?", [run_id]
    if q:
        where += " AND (e.name LIKE ? OR e.emp_code LIKE ? OR l.department LIKE ?)"
        args += [f"%{q}%"] * 3
    total = conn.execute(f"SELECT COUNT(*) FROM pay_run_lines l JOIN employees e ON e.id = l.employee_id WHERE {where}", args).fetchone()[0]
    pages = max(1, -(-total // per))
    page = min(max(1, page), pages)
    rows = conn.execute(f"""SELECT l.*, e.name, e.emp_code, e.designation FROM pay_run_lines l JOIN employees e ON e.id = l.employee_id
                            WHERE {where} ORDER BY l.department, e.name LIMIT ? OFFSET ?""", args + [per, (page - 1) * per]).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["lop_days"] = json.loads(r["slip"]).get("lop_days", 0)
        out.append(d)
    return {"rows": out, "total": total, "page": page, "pages": pages}


def runs(conn, user) -> list[dict]:
    require(conn, user)
    out = []
    for r in conn.execute("SELECT * FROM pay_runs ORDER BY year DESC, month DESC LIMIT 24"):
        d = dict(r)
        d["label"] = f"{calendar.month_name[d['month']]} {d['year']}"
        d["cost"] = d["gross"] + d["employer"]
        out.append(d)
    return out


def recalculate(conn, user, run_id) -> None:
    r = run(conn, user, run_id)
    if r["status"] != "draft":
        raise ValidationError("Only a draft run can be worked out again.")
    _fill(conn, run_id, r["year"], r["month"])
    conn.commit()


def delete_run(conn, user, run_id) -> None:
    r = run(conn, user, run_id)
    if r["status"] != "draft":
        raise ValidationError("An approved run is in the books and can't be deleted.")
    conn.execute("DELETE FROM loan_recoveries WHERE run_id = ?", (run_id,))
    conn.execute("DELETE FROM pay_run_lines WHERE run_id = ?", (run_id,))
    conn.execute("DELETE FROM pay_runs WHERE id = ?", (run_id,))
    conn.commit()


def _post(conn, user, day, desc, amount, dr, cr, run_id, today):
    if amount <= 0:
        return
    finance.record(conn, user, {"kind": "journal", "date": day.isoformat(), "description": desc, "party": "Employees",
                                "amount_paise": amount * 100, "debit_account_id": finance.account_by_code(conn, dr)["id"],
                                "credit_account_id": finance.account_by_code(conn, cr)["id"]},
                   today, source="payroll", source_id=run_id, auto=True)


def approve(conn, user, run_id, today: date) -> dict:
    """A second person approves; the run is posted to the ledger as journal entries."""
    r = run(conn, user, run_id)
    if r["status"] != "draft":
        raise ValidationError("This run is already approved.")
    if r["created_by"] == user["id"] and runners(conn, exclude_id=user["id"]):
        raise PermissionDenied("Someone else with payroll access has to approve a run you made.")
    if not r["people"]:
        raise ValidationError("There's nobody in this run.")
    _fill(conn, run_id, r["year"], r["month"])           # fresh figures at the moment of approval
    r = run(conn, user, run_id)
    day = min(_month_end(r["year"], r["month"]), today)
    label = r["label"]
    _post(conn, user, day, f"Payroll {label}: net pay", r["net"] - r["reimbursed"], "5000", "2000", run_id, today)
    _post(conn, user, day, f"Payroll {label}: employee PF", r["pf"], "5000", "2100", run_id, today)
    _post(conn, user, day, f"Payroll {label}: employee ESI", r["esi"], "5000", "2110", run_id, today)
    _post(conn, user, day, f"Payroll {label}: income tax held back", r["tds"], "5000", "2120", run_id, today)
    _post(conn, user, day, f"Payroll {label}: professional tax", r["pt"], "5000", "2130", run_id, today)
    _post(conn, user, day, f"Payroll {label}: employer PF", r["employer_pf"], "5010", "2100", run_id, today)
    _post(conn, user, day, f"Payroll {label}: employer ESI", r["employer_esi"], "5020", "2110", run_id, today)
    _post(conn, user, day, f"Payroll {label}: expense claims paid back", r["reimbursed"], "5300", "2000", run_id, today)
    _post(conn, user, day, f"Payroll {label}: advances and loans recovered", r["recovery"], "5000", "1200", run_id, today)
    conn.execute("UPDATE pay_runs SET status = 'approved', approved_by = ?, approved_at = datetime('now') WHERE id = ?",
                 (user["id"], run_id))
    from . import payouts
    payouts.make_salary_items(conn, run_id)
    payouts.close_paid_loans(conn)
    conn.commit()
    return run(conn, user, run_id)


def mark_paid(conn, user, run_id, paid_on: str, today: date, reference: str = "") -> dict:
    """Every transfer still waiting in the run went through (failed ones stay failed until retried)."""
    r = run(conn, user, run_id)
    if r["status"] == "draft":
        raise ValidationError("Approve the run before marking it paid.")
    if r["status"] == "paid":
        raise ValidationError("This run is already paid.")
    from . import payouts
    payouts.pay_pending(conn, user, run_id, paid_on, reference, today)
    return run(conn, user, run_id)


# ----------------------------------------------------------------- reports
def by_department(conn, user, run_id) -> list[dict]:
    require(conn, user)
    return [dict(r) for r in conn.execute(
        """SELECT COALESCE(department, 'No department') AS department, COUNT(*) AS people, SUM(earned) AS gross,
                  SUM(net) AS net, SUM(employer_pf + employer_esi) AS employer, SUM(earned + employer_pf + employer_esi) AS cost
           FROM pay_run_lines WHERE run_id = ? GROUP BY department ORDER BY cost DESC""", (run_id,))]


def statutory(conn, user, limit=12) -> list[dict]:
    """What is owed to the government for each approved run, with the usual due dates."""
    require(conn, user)
    out = []
    for r in conn.execute("""SELECT r.id, r.year, r.month, r.status, SUM(l.pf + l.employer_pf) AS pf, SUM(l.esi + l.employer_esi) AS esi,
                                    SUM(l.tds) AS tds, SUM(l.pt) AS pt FROM pay_runs r JOIN pay_run_lines l ON l.run_id = r.id
                             WHERE r.status != 'draft' GROUP BY r.id ORDER BY r.year DESC, r.month DESC LIMIT ?""", (limit,)):
        y, m = (r["year"] + 1, 1) if r["month"] == 12 else (r["year"], r["month"] + 1)
        out.append({**dict(r), "label": f"{calendar.month_abbr[r['month']]} {r['year']}",
                    "due_pf": date(y, m, 15), "due_tds": date(y, m, 7), "due_pt": date(y, m, 20)})
    return out


def trend(conn, user, limit=12) -> list[dict]:
    require(conn, user)
    rows = conn.execute("SELECT * FROM pay_runs WHERE status != 'draft' ORDER BY year DESC, month DESC LIMIT ?", (limit,)).fetchall()
    return [{"label": f"{calendar.month_abbr[r['month']]} {str(r['year'])[2:]}", "cost": r["gross"] + r["employer"], "net": r["net"],
             "people": r["people"]} for r in reversed(rows)]


def register_csv(conn, user, run_id) -> str:
    import csv
    import io
    r = run(conn, user, run_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Payroll", r["label"], STATUS[r["status"]]])
    w.writerow(["Employee code", "Name", "Department", "Monthly gross", "Earned", "PF", "ESI", "Professional tax", "Income tax",
                "Claims paid back", "Net pay", "Employer PF", "Employer ESI", "Loss of pay days"])
    for ln in lines(conn, user, run_id, per=10_000)["rows"]:
        w.writerow([ln["emp_code"], ln["name"], ln["department"] or "", ln["gross"], ln["earned"], ln["pf"], ln["esi"], ln["pt"],
                    ln["tds"], ln["reimbursed"], ln["net"], ln["employer_pf"], ln["employer_esi"], ln["lop_days"]])
    w.writerow(["", "Total", "", r["full_gross"], r["gross"], r["pf"], r["esi"], r["pt"], r["tds"], r["reimbursed"], r["net"],
                r["employer_pf"], r["employer_esi"], ""])
    return buf.getvalue()


def bank_csv(conn, user, run_id) -> str:
    """The transfer list for the bank. Account numbers are never stored here: the bank matches payees by code."""
    import csv
    import io
    r = run(conn, user, run_id)
    if r["status"] == "draft":
        raise ValidationError("Approve the run before making the bank file.")
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Payee code", "Payee name", "Amount", "Narration"])
    from . import payouts
    for it in payouts.salary_items(conn, user, run_id, "pending"):
        w.writerow([it["emp_code"], it["name"], f"{it['amount']:.2f}", f"Salary {r['label']}"])
    return buf.getvalue()
