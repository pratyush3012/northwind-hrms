"""Money going out: salary payouts (with failed transfers and retries), vendor bills, salary advances and
loans recovered through payroll, and full and final settlement when someone leaves.

Every step that moves money needs the right access, and the person who asked can't approve their own.
Each approved or paid step posts to the finance ledger, so the books always match."""
import calendar
import json
from datetime import date, timedelta

from . import access, finance
from .errors import NotFound, PermissionDenied, ValidationError

SCHEMA = """
CREATE TABLE IF NOT EXISTS payout_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      INTEGER REFERENCES pay_runs(id),
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    amount      INTEGER NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'paid', 'failed')),
    attempts    INTEGER NOT NULL DEFAULT 1,
    reason      TEXT,
    reference   TEXT,
    paid_on     TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (run_id, employee_id)
);
CREATE INDEX IF NOT EXISTS idx_payout_status ON payout_items (run_id, status);
CREATE TABLE IF NOT EXISTS vendors (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    gstin      TEXT,
    email      TEXT,
    payee_code TEXT,
    is_active  INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS vendor_bills (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    vendor_id   INTEGER NOT NULL REFERENCES vendors(id),
    bill_no     TEXT NOT NULL,
    bill_date   TEXT NOT NULL,
    due_date    TEXT NOT NULL,
    description TEXT NOT NULL,
    account_id  INTEGER NOT NULL REFERENCES fin_accounts(id),
    amount      INTEGER NOT NULL CHECK (amount > 0),
    status      TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'paid')),
    created_by  INTEGER REFERENCES employees(id),
    decided_by  INTEGER REFERENCES employees(id),
    decided_at  TEXT,
    note        TEXT,
    paid_on     TEXT,
    reference   TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (vendor_id, bill_no)
);
CREATE INDEX IF NOT EXISTS idx_bills_status ON vendor_bills (status, due_date);
CREATE TABLE IF NOT EXISTS employee_loans (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id  INTEGER NOT NULL REFERENCES employees(id),
    kind         TEXT NOT NULL CHECK (kind IN ('advance', 'loan')),
    amount       INTEGER NOT NULL CHECK (amount > 0),
    emi          INTEGER NOT NULL CHECK (emi > 0),
    start_year   INTEGER NOT NULL,
    start_month  INTEGER NOT NULL,
    reason       TEXT,
    status       TEXT NOT NULL DEFAULT 'requested' CHECK (status IN ('requested', 'approved', 'rejected', 'closed')),
    requested_by INTEGER REFERENCES employees(id),
    decided_by   INTEGER REFERENCES employees(id),
    decided_at   TEXT,
    note         TEXT,
    paid_on      TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_loans_emp ON employee_loans (employee_id, status);
CREATE TABLE IF NOT EXISTS loan_recoveries (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    loan_id       INTEGER NOT NULL REFERENCES employee_loans(id),
    run_id        INTEGER REFERENCES pay_runs(id) ON DELETE CASCADE,
    settlement_id INTEGER REFERENCES settlements(id),
    amount        INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_recoveries_loan ON loan_recoveries (loan_id);
CREATE TABLE IF NOT EXISTS settlements (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id   INTEGER NOT NULL UNIQUE REFERENCES employees(id),
    resignation_id INTEGER REFERENCES resignations(id),
    last_day      TEXT NOT NULL,
    data          TEXT NOT NULL,
    total         INTEGER NOT NULL,
    status        TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'paid')),
    created_by    INTEGER REFERENCES employees(id),
    approved_by   INTEGER REFERENCES employees(id),
    approved_at   TEXT,
    paid_on       TEXT,
    reference     TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

MAX_ADVANCE_MONTHS = 2          # an advance is at most two months of gross
MAX_LOAN_MONTHS = 6             # a loan at most six
MAX_EMIS = 24


def ensure(conn) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def _runner(conn, user):
    if not (user and access.has(conn, user, "run_payroll")):
        raise PermissionDenied("Only HR and people given payroll access can do this.")


def _others(conn, perm, me):
    rows = conn.execute("SELECT * FROM employees WHERE is_active = 1 AND id != ?", (me,)).fetchall()
    return [r for r in rows if access.has(conn, r, perm)]


def _post(conn, user, day, desc, amount_rupees, dr, cr, today, source, source_id, party=None, paise=False):
    amt = amount_rupees if paise else amount_rupees * 100
    if amt <= 0:
        return None
    return finance.record(conn, user, {"kind": "journal", "date": min(day, today).isoformat(), "description": desc, "party": party,
                                       "amount_paise": amt, "debit_account_id": finance.account_by_code(conn, dr)["id"],
                                       "credit_account_id": finance.account_by_code(conn, cr)["id"]},
                          today, source=source, source_id=source_id, auto=True)


def _day(v, today, field="paid_on", words="the date"):
    try:
        d = date.fromisoformat(v) if v else today
    except (TypeError, ValueError):
        raise ValidationError(f"Pick {words}.", field) from None
    if d > today:
        raise ValidationError("That date is in the future.", field)
    return d


# ===================================================================== salary payouts
def make_salary_items(conn, run_id) -> None:
    """One transfer per person with money to take home, made when the run is approved."""
    conn.execute("""INSERT OR IGNORE INTO payout_items (run_id, employee_id, amount)
                    SELECT run_id, employee_id, net FROM pay_run_lines WHERE run_id = ? AND net > 0""", (run_id,))


def salary_items(conn, user, run_id, status="") -> list[dict]:
    _runner(conn, user)
    sql = """SELECT p.*, e.name, e.emp_code FROM payout_items p JOIN employees e ON e.id = p.employee_id WHERE p.run_id = ?"""
    args = [run_id]
    if status in ("pending", "paid", "failed"):
        sql += " AND p.status = ?"
        args.append(status)
    return [dict(r) for r in conn.execute(sql + " ORDER BY CASE p.status WHEN 'failed' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END, e.name", args)]


def payout_counts(conn, run_id) -> dict:
    out = {"pending": [0, 0], "paid": [0, 0], "failed": [0, 0]}
    for r in conn.execute("SELECT status, COUNT(*), COALESCE(SUM(amount), 0) FROM payout_items WHERE run_id = ? GROUP BY status", (run_id,)):
        out[r[0]] = [r[1], r[2]]
    return out


def _run_row(conn, run_id):
    r = conn.execute("SELECT * FROM pay_runs WHERE id = ?", (run_id,)).fetchone()
    if not r:
        raise NotFound("No such payroll run.")
    if r["status"] == "draft":
        raise ValidationError("Approve the run first.")
    return r


def _close_run_if_done(conn, run_id, day):
    left = conn.execute("SELECT COUNT(*) FROM payout_items WHERE run_id = ? AND status != 'paid'", (run_id,)).fetchone()[0]
    if not left:
        conn.execute("UPDATE pay_runs SET status = 'paid', paid_on = COALESCE(paid_on, ?), paid_at = datetime('now') WHERE id = ?",
                     (day.isoformat(), run_id))


def pay_pending(conn, user, run_id, paid_on: str, reference: str, today: date) -> int:
    """Every pending transfer in the run went through. Returns how many."""
    _runner(conn, user)
    r = _run_row(conn, run_id)
    day = _day(paid_on, today, words="the date the salaries went out")
    rows = conn.execute("SELECT id, amount FROM payout_items WHERE run_id = ? AND status = 'pending'", (run_id,)).fetchall()
    if not rows:
        raise ValidationError("Nothing is waiting to be paid in this run.")
    total = sum(x["amount"] for x in rows)
    label = f"{calendar.month_name[r['month']]} {r['year']}"
    _post(conn, user, day, f"Payroll {label}: {len(rows)} salar{'y' if len(rows) == 1 else 'ies'} paid to bank", total, "2000", "1010",
          today, "payroll", run_id, "Employees")
    conn.execute(f"""UPDATE payout_items SET status = 'paid', paid_on = ?, reference = ?, reason = NULL
                     WHERE id IN ({','.join('?' * len(rows))})""", [day.isoformat(), (reference or "").strip()[:60] or None] + [x["id"] for x in rows])
    conn.execute("UPDATE pay_runs SET paid_by = ? WHERE id = ?", (user["id"], run_id))
    _close_run_if_done(conn, run_id, day)
    conn.commit()
    return len(rows)


def fail_item(conn, user, item_id, reason: str) -> None:
    """The bank sent a transfer back (wrong account, closed account)."""
    _runner(conn, user)
    it = conn.execute("SELECT * FROM payout_items WHERE id = ?", (item_id,)).fetchone()
    if not it:
        raise NotFound("No such payout.")
    if it["status"] != "pending":
        raise ValidationError("Only a transfer that is waiting can be marked as failed.")
    reason = (reason or "").strip()[:200]
    if len(reason) < 3:
        raise ValidationError("Say why it failed, like 'account closed'.", "reason")
    conn.execute("UPDATE payout_items SET status = 'failed', reason = ? WHERE id = ?", (reason, item_id))
    conn.commit()


def retry_item(conn, user, item_id) -> None:
    """Try a failed transfer again, once the bank details are fixed."""
    _runner(conn, user)
    it = conn.execute("SELECT * FROM payout_items WHERE id = ?", (item_id,)).fetchone()
    if not it:
        raise NotFound("No such payout.")
    if it["status"] != "failed":
        raise ValidationError("Only a failed transfer can be tried again.")
    conn.execute("UPDATE payout_items SET status = 'pending', attempts = attempts + 1 WHERE id = ?", (item_id,))
    conn.commit()


# ===================================================================== vendors and bills
def _fin(conn, user, perm, words):
    finance.require(conn, user, perm, words)


def vendors(conn, user) -> list[dict]:
    _fin(conn, user, "view_finance", "see vendors")
    return [dict(r) for r in conn.execute(
        """SELECT v.*, (SELECT COALESCE(SUM(amount), 0) FROM vendor_bills b WHERE b.vendor_id = v.id AND b.status = 'approved') AS owed,
                  (SELECT COUNT(*) FROM vendor_bills b WHERE b.vendor_id = v.id) AS bills
           FROM vendors v WHERE v.is_active = 1 ORDER BY v.name""")]


def add_vendor(conn, user, data) -> int:
    _fin(conn, user, "post_finance", "add vendors")
    name = (data.get("name") or "").strip()[:120]
    if len(name) < 2:
        raise ValidationError("Give the vendor's name.", "name")
    gstin = (data.get("gstin") or "").strip().upper()[:15] or None
    if gstin and len(gstin) != 15:
        raise ValidationError("A GSTIN has 15 letters and numbers.", "gstin")
    if conn.execute("SELECT 1 FROM vendors WHERE name = ?", (name,)).fetchone():
        raise ValidationError("That vendor is already on the list.", "name")
    vid = conn.execute("INSERT INTO vendors (name, gstin, email, payee_code) VALUES (?, ?, ?, ?)",
                       (name, gstin, (data.get("email") or "").strip()[:120] or None,
                        (data.get("payee_code") or "").strip()[:30] or None)).lastrowid
    conn.commit()
    return vid


def add_bill(conn, user, data, today: date) -> int:
    _fin(conn, user, "post_finance", "record vendor bills")
    try:
        vid = int(data.get("vendor_id"))
    except (TypeError, ValueError):
        raise ValidationError("Pick the vendor.", "vendor_id") from None
    if not conn.execute("SELECT 1 FROM vendors WHERE id = ? AND is_active = 1", (vid,)).fetchone():
        raise ValidationError("Pick the vendor.", "vendor_id")
    bill_no = (data.get("bill_no") or "").strip()[:40]
    if not bill_no:
        raise ValidationError("Give the bill number.", "bill_no")
    bdate = _day(data.get("bill_date"), today, "bill_date", "the bill date")
    try:
        due = date.fromisoformat(data.get("due_date") or (bdate + timedelta(days=30)).isoformat())
    except ValueError:
        raise ValidationError("Pick the due date.", "due_date") from None
    if due < bdate:
        raise ValidationError("The due date can't be before the bill date.", "due_date")
    desc = (data.get("description") or "").strip()[:200]
    if len(desc) < 3:
        raise ValidationError("Say what the bill is for.", "description")
    acc = finance.account(conn, int(data.get("account_id") or 0)) if str(data.get("account_id") or "").isdigit() else None
    if not acc or acc["type"] != "expense":
        raise ValidationError("Pick the expense account.", "account_id")
    amount = finance.paise(data.get("amount"))
    if conn.execute("SELECT 1 FROM vendor_bills WHERE vendor_id = ? AND bill_no = ?", (vid, bill_no)).fetchone():
        raise ValidationError("This vendor's bill with that number is already in.", "bill_no")
    bid = conn.execute("""INSERT INTO vendor_bills (vendor_id, bill_no, bill_date, due_date, description, account_id, amount, created_by)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                       (vid, bill_no, bdate.isoformat(), due.isoformat(), desc, acc["id"], amount, user["id"])).lastrowid
    conn.commit()
    if not _others(conn, "approve_finance", user["id"]):
        decide_bill(conn, user, bid, True, "Approved on entry: nobody else can approve finance.", today)
    return bid


def bill(conn, user, bid) -> dict:
    _fin(conn, user, "view_finance", "see vendor bills")
    r = conn.execute("""SELECT b.*, v.name AS vendor, a.name AS account, a.code AS account_code, c.name AS created_by_name,
                               d.name AS decided_by_name FROM vendor_bills b JOIN vendors v ON v.id = b.vendor_id
                        JOIN fin_accounts a ON a.id = b.account_id LEFT JOIN employees c ON c.id = b.created_by
                        LEFT JOIN employees d ON d.id = b.decided_by WHERE b.id = ?""", (bid,)).fetchone()
    if not r:
        raise NotFound("No such bill.")
    return dict(r)


def bills(conn, user, status="", page=1, per=50) -> dict:
    _fin(conn, user, "view_finance", "see vendor bills")
    where, args = "1 = 1", []
    if status in ("pending", "approved", "rejected", "paid"):
        where += " AND b.status = ?"
        args.append(status)
    total = conn.execute(f"SELECT COUNT(*) FROM vendor_bills b WHERE {where}", args).fetchone()[0]
    pages = max(1, -(-total // per))
    page = min(max(1, page), pages)
    rows = conn.execute(f"""SELECT b.*, v.name AS vendor FROM vendor_bills b JOIN vendors v ON v.id = b.vendor_id WHERE {where}
                            ORDER BY CASE b.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, b.due_date
                            LIMIT ? OFFSET ?""", args + [per, (page - 1) * per]).fetchall()
    return {"rows": [dict(r) for r in rows], "total": total, "page": page, "pages": pages}


def decide_bill(conn, user, bid, approve: bool, note: str, today: date) -> None:
    _fin(conn, user, "approve_finance", "approve vendor bills")
    b = bill(conn, user, bid)
    if b["status"] != "pending":
        raise ValidationError(f"This bill is already {b['status']}.")
    if b["created_by"] == user["id"] and _others(conn, "approve_finance", user["id"]) and not (note or "").startswith("Approved on entry"):
        raise PermissionDenied("Someone else has to approve a bill you entered.")
    note = (note or "").strip()[:300]
    if not approve and not note:
        raise ValidationError("Say why you're rejecting it.", "note")
    if approve:
        finance.record(conn, user, {"kind": "journal", "date": b["bill_date"], "description": f"Bill {b['bill_no']}: {b['description']}",
                                    "party": b["vendor"], "amount_paise": b["amount"], "debit_account_id": b["account_id"],
                                    "credit_account_id": finance.account_by_code(conn, "2200")["id"]},
                       max(today, date.fromisoformat(b["bill_date"])), source="bill", source_id=bid, auto=True)
    conn.execute("UPDATE vendor_bills SET status = ?, decided_by = ?, decided_at = datetime('now'), note = ? WHERE id = ?",
                 ("approved" if approve else "rejected", user["id"], note or None, bid))
    conn.commit()


def pay_bill(conn, user, bid, paid_on: str, reference: str, today: date) -> None:
    _fin(conn, user, "post_finance", "pay vendor bills")
    b = bill(conn, user, bid)
    if b["status"] != "approved":
        raise ValidationError("Only an approved bill can be paid." if b["status"] == "pending" else f"This bill is already {b['status']}.")
    day = _day(paid_on, today)
    ref = (reference or "").strip()[:60]
    if not ref:
        raise ValidationError("Give the bank reference (UTR or cheque number).", "reference")
    _post(conn, user, day, f"Paid bill {b['bill_no']}", b["amount"], "2200", "1010", today, "bill", bid, b["vendor"], paise=True)
    conn.execute("UPDATE vendor_bills SET status = 'paid', paid_on = ?, reference = ? WHERE id = ?", (day.isoformat(), ref, bid))
    conn.commit()


def bills_due(conn, user, today: date, days=7) -> list[dict]:
    if not finance.can(conn, user, "view_finance"):
        return []
    return [dict(r) for r in conn.execute(
        """SELECT b.*, v.name AS vendor FROM vendor_bills b JOIN vendors v ON v.id = b.vendor_id
           WHERE b.status IN ('pending', 'approved') AND b.due_date <= ? ORDER BY b.due_date LIMIT 8""",
        ((today + timedelta(days=days)).isoformat(),))]


# ===================================================================== advances and loans
def outstanding(conn, loan_id) -> int:
    l = conn.execute("SELECT amount FROM employee_loans WHERE id = ?", (loan_id,)).fetchone()
    got = conn.execute("""SELECT COALESCE(SUM(lr.amount), 0) FROM loan_recoveries lr LEFT JOIN pay_runs r ON r.id = lr.run_id
                          WHERE lr.loan_id = ? AND (lr.settlement_id IS NOT NULL OR r.status != 'draft')""", (loan_id,)).fetchone()[0]
    return (l["amount"] if l else 0) - got


def recovery_for(conn, employee_id, year, month) -> list[tuple[int, str, int]]:
    """What payroll takes back this month: (loan id, label, amount) for each running advance or loan."""
    out = []
    for l in conn.execute("""SELECT * FROM employee_loans WHERE employee_id = ? AND status = 'approved'
                             AND (start_year < ? OR (start_year = ? AND start_month <= ?))""", (employee_id, year, year, month)):
        before = conn.execute("""SELECT COALESCE(SUM(lr.amount), 0) FROM loan_recoveries lr JOIN pay_runs r ON r.id = lr.run_id
                                 WHERE lr.loan_id = ? AND r.status != 'draft' AND (r.year < ? OR (r.year = ? AND r.month < ?))""",
                              (l["id"], year, year, month)).fetchone()[0]
        left = l["amount"] - before
        if left > 0:
            out.append((l["id"], "Salary advance recovery" if l["kind"] == "advance" else "Loan EMI", min(l["emi"], left)))
    return out


def request_loan(conn, user, data, today: date, for_employee=None) -> int:
    """Someone asks for an advance or a loan; HR can also enter one for a person."""
    eid = user["id"]
    if for_employee and int(for_employee) != user["id"]:
        _runner(conn, user)
        eid = int(for_employee)
    emp = conn.execute("SELECT * FROM employees WHERE id = ? AND is_active = 1", (eid,)).fetchone()
    if not emp:
        raise NotFound("No such person.")
    kind = data.get("kind") or "advance"
    if kind not in ("advance", "loan"):
        raise ValidationError("Pick advance or loan.", "kind")
    try:
        amount = int(str(data.get("amount") or "").replace(",", "").split(".")[0])
        months = int(data.get("months") or (1 if kind == "advance" else 6))
    except ValueError:
        raise ValidationError("Amount and months have to be whole numbers.", "amount") from None
    monthly = round((emp["annual_ctc"] or 0) / 12)
    cap = monthly * (MAX_ADVANCE_MONTHS if kind == "advance" else MAX_LOAN_MONTHS)
    if amount <= 0:
        raise ValidationError("Give an amount in rupees.", "amount")
    if cap and amount > cap:
        raise ValidationError(f"An {'advance' if kind == 'advance' else 'loan'} can be up to ₹{cap:,} for you.", "amount")
    if not 1 <= months <= (3 if kind == "advance" else MAX_EMIS):
        raise ValidationError("Pick how many months to pay it back over." if kind == "loan" else "An advance is paid back within 3 months.",
                              "months")
    reason = (data.get("reason") or "").strip()[:300]
    if len(reason) < 3:
        raise ValidationError("Say what it's for.", "reason")
    if conn.execute("SELECT 1 FROM employee_loans WHERE employee_id = ? AND status IN ('requested', 'approved')", (eid,)).fetchone():
        raise ValidationError("There's already an advance or loan running. It has to be paid back first.")
    y, m = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    lid = conn.execute("""INSERT INTO employee_loans (employee_id, kind, amount, emi, start_year, start_month, reason, requested_by)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                       (eid, kind, amount, -(-amount // months), y, m, reason, user["id"])).lastrowid
    conn.commit()
    return lid


def loans(conn, user, mine=False) -> list[dict]:
    if not mine:
        _runner(conn, user)
    sql = """SELECT l.*, e.name, e.emp_code, d.name AS decided_by_name FROM employee_loans l JOIN employees e ON e.id = l.employee_id
             LEFT JOIN employees d ON d.id = l.decided_by"""
    args = []
    if mine:
        sql += " WHERE l.employee_id = ?"
        args.append(user["id"])
    out = []
    for r in conn.execute(sql + " ORDER BY CASE l.status WHEN 'requested' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, l.id DESC", args):
        d = dict(r)
        d["left"] = outstanding(conn, r["id"]) if r["status"] in ("approved", "closed") else r["amount"]
        d["starts"] = f"{calendar.month_abbr[r['start_month']]} {r['start_year']}"
        out.append(d)
    return out


def decide_loan(conn, user, lid, approve: bool, note: str, today: date) -> None:
    """A second person approves; the money goes out from the bank at once."""
    _runner(conn, user)
    l = conn.execute("SELECT l.*, e.name FROM employee_loans l JOIN employees e ON e.id = l.employee_id WHERE l.id = ?", (lid,)).fetchone()
    if not l:
        raise NotFound("No such request.")
    if l["status"] != "requested":
        raise ValidationError(f"This request is already {l['status']}.")
    if user["id"] in (l["employee_id"], l["requested_by"]) and _others(conn, "run_payroll", user["id"]):
        raise PermissionDenied("Someone else has to approve this.")
    note = (note or "").strip()[:300]
    if not approve and not note:
        raise ValidationError("Say why you're turning it down.", "note")
    if approve:
        _post(conn, user, today, f"Salary {l['kind']} to {l['name']}", l["amount"], "1200", "1010", today, "loan", lid, l["name"])
    conn.execute("UPDATE employee_loans SET status = ?, decided_by = ?, decided_at = datetime('now'), note = ?, paid_on = ? WHERE id = ?",
                 ("approved" if approve else "rejected", user["id"], note or None, today.isoformat() if approve else None, lid))
    conn.commit()


def close_paid_loans(conn) -> None:
    for l in conn.execute("SELECT id FROM employee_loans WHERE status = 'approved'").fetchall():
        if outstanding(conn, l["id"]) <= 0:
            conn.execute("UPDATE employee_loans SET status = 'closed' WHERE id = ?", (l["id"],))


# ===================================================================== full and final settlement
GRATUITY_YEARS = 5


def settleable(conn, user, today: date) -> list[dict]:
    """Accepted resignations leaving within 45 days (or already gone) with no settlement yet."""
    _runner(conn, user)
    return [dict(r) for r in conn.execute(
        """SELECT r.id AS resignation_id, r.last_working_day, e.id AS employee_id, e.name, e.emp_code, e.department
           FROM resignations r JOIN employees e ON e.id = r.employee_id
           WHERE r.status = 'accepted' AND r.last_working_day <= ?
             AND NOT EXISTS (SELECT 1 FROM settlements s WHERE s.employee_id = e.id) ORDER BY r.last_working_day""",
        ((today + timedelta(days=45)).isoformat(),))]


def work_out(conn, emp, last_day: date) -> dict:
    """The final pay: salary for the last month's days, unused casual leave paid out, gratuity after five
    years, less PF, professional tax, income tax and anything still owed on an advance or loan."""
    from . import payroll_run
    from .leave_rules import get_balance, holiday_dates, working_days
    from .payroll import annual_tax
    s = payroll_run.structure_for(conn, emp["id"])
    gross = round((emp["annual_ctc"] or 0) / 12)
    split = payroll_run.split(s, gross)
    basic = split[0][1]
    first = last_day.replace(day=1)
    end = last_day.replace(day=calendar.monthrange(last_day.year, last_day.month)[1])
    hol = holiday_dates(conn, emp["id"])
    work = working_days(first, end, hol)
    worked = [d for d in work if max(first, date.fromisoformat(emp["join_date"])) <= d <= last_day]
    paid_run = conn.execute("SELECT 1 FROM pay_runs WHERE year = ? AND month = ? AND status != 'draft'",
                            (last_day.year, last_day.month)).fetchone()
    share = 0 if paid_run else (len(worked) / len(work) if work else 0)
    salary = round(gross * share)
    bal = get_balance(conn, emp, "casual", last_day)
    leave_days = max(0, bal.credited - bal.used)
    encash = round(basic / 26 * leave_days)
    join = date.fromisoformat(emp["join_date"])
    months = (last_day.year - join.year) * 12 + last_day.month - join.month - (1 if last_day.day < join.day else 0)
    years = months // 12 + (1 if months % 12 >= 6 else 0)
    gratuity = round(15 / 26 * basic * years) if months >= GRATUITY_YEARS * 12 else 0
    pf = round(min(basic, payroll_run.PF_WAGE_CAP if s["pf_mode"] == "capped" else basic) * payroll_run.PF_RATE * share) \
        if s["pf_mode"] != "none" else 0
    pt = payroll_run.professional_tax(s["pt_state"], salary, last_day.month)
    tds = round(annual_tax(emp["annual_ctc"] or 0) / 12 * share)
    owed = [(l["id"], l["kind"], outstanding(conn, l["id"])) for l in
            conn.execute("SELECT * FROM employee_loans WHERE employee_id = ? AND status = 'approved'", (emp["id"],))]
    owed = [o for o in owed if o[2] > 0]
    earnings = [(f"Salary for {len(worked)} of {len(work)} working days" if not paid_run else "Salary (paid in the month's payroll)", salary),
                (f"Unused casual leave paid out ({leave_days:g} days)", encash)]
    if gratuity:
        earnings.append((f"Gratuity ({years} years)", gratuity))
    deductions = [("Provident fund", pf), ("Professional tax", pt), ("Income tax (estimate)", tds)]
    for lid, kind, amt in owed:
        deductions.append((f"{'Advance' if kind == 'advance' else 'Loan'} still owed", amt))
    total = sum(v for _, v in earnings) - sum(v for _, v in deductions)
    return {"employee": {"id": emp["id"], "name": emp["name"], "emp_code": emp["emp_code"], "department": emp["department"]},
            "last_day": last_day.isoformat(), "salary": salary, "encash": encash, "gratuity": gratuity, "pf": pf, "pt": pt, "tds": tds,
            "owed": owed, "earnings": [x for x in earnings if x[1] or "Salary" in x[0]], "deductions": [x for x in deductions if x[1]],
            "total": total, "years": years, "months": months}


def create_settlement(conn, user, resignation_id, today: date) -> int:
    _runner(conn, user)
    r = conn.execute("SELECT * FROM resignations WHERE id = ? AND status = 'accepted'", (resignation_id,)).fetchone()
    if not r:
        raise NotFound("No accepted resignation with that id.")
    if conn.execute("SELECT 1 FROM settlements WHERE employee_id = ?", (r["employee_id"],)).fetchone():
        raise ValidationError("This person already has a settlement.")
    emp = conn.execute("SELECT * FROM employees WHERE id = ?", (r["employee_id"],)).fetchone()
    data = work_out(conn, emp, date.fromisoformat(r["last_working_day"]))
    sid = conn.execute("""INSERT INTO settlements (employee_id, resignation_id, last_day, data, total, created_by)
                          VALUES (?, ?, ?, ?, ?, ?)""",
                       (emp["id"], resignation_id, r["last_working_day"], json.dumps(data), data["total"], user["id"])).lastrowid
    conn.commit()
    return sid


def settlement(conn, user, sid) -> dict:
    _runner(conn, user)
    r = conn.execute("""SELECT s.*, c.name AS created_by_name, a.name AS approved_by_name FROM settlements s
                        LEFT JOIN employees c ON c.id = s.created_by LEFT JOIN employees a ON a.id = s.approved_by WHERE s.id = ?""",
                     (sid,)).fetchone()
    if not r:
        raise NotFound("No such settlement.")
    d = dict(r)
    d["data"] = json.loads(r["data"])
    return d


def settlements(conn, user) -> list[dict]:
    _runner(conn, user)
    return [dict(r) for r in conn.execute("""SELECT s.*, e.name, e.emp_code FROM settlements s JOIN employees e ON e.id = s.employee_id
                                             ORDER BY CASE s.status WHEN 'draft' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, s.last_day DESC""")]


def refresh_settlement(conn, user, sid) -> None:
    s = settlement(conn, user, sid)
    if s["status"] != "draft":
        raise ValidationError("Only a draft settlement can be worked out again.")
    emp = conn.execute("SELECT * FROM employees WHERE id = ?", (s["employee_id"],)).fetchone()
    data = work_out(conn, emp, date.fromisoformat(s["last_day"]))
    conn.execute("UPDATE settlements SET data = ?, total = ? WHERE id = ?", (json.dumps(data), data["total"], sid))
    conn.commit()


def approve_settlement(conn, user, sid, today: date) -> None:
    s = settlement(conn, user, sid)
    if s["status"] != "draft":
        raise ValidationError("This settlement is already approved.")
    if s["created_by"] == user["id"] and _others(conn, "run_payroll", user["id"]):
        raise PermissionDenied("Someone else has to approve a settlement you worked out.")
    refresh_settlement(conn, user, sid)
    s = settlement(conn, user, sid)
    d, name = s["data"], s["data"]["employee"]["name"]
    day = date.fromisoformat(s["last_day"])
    src = ("settlement", sid)
    _post(conn, user, day, f"Final settlement {name}: salary", d["salary"], "5000", "2000", today, *src, name)
    _post(conn, user, day, f"Final settlement {name}: leave paid out and gratuity", d["encash"] + d["gratuity"], "5030", "2000", today, *src, name)
    _post(conn, user, day, f"Final settlement {name}: provident fund", d["pf"], "2000", "2100", today, *src, name)
    _post(conn, user, day, f"Final settlement {name}: professional tax", d["pt"], "2000", "2130", today, *src, name)
    _post(conn, user, day, f"Final settlement {name}: income tax", d["tds"], "2000", "2120", today, *src, name)
    for lid, _kind, amt in d["owed"]:
        _post(conn, user, day, f"Final settlement {name}: advance recovered", amt, "2000", "1200", today, *src, name)
        conn.execute("INSERT INTO loan_recoveries (loan_id, settlement_id, amount) VALUES (?, ?, ?)", (lid, sid, amt))
    close_paid_loans(conn)
    conn.execute("UPDATE settlements SET status = 'approved', approved_by = ?, approved_at = datetime('now') WHERE id = ?", (user["id"], sid))
    conn.commit()


def pay_settlement(conn, user, sid, paid_on: str, reference: str, today: date) -> None:
    s = settlement(conn, user, sid)
    if s["status"] != "approved":
        raise ValidationError("Approve the settlement first." if s["status"] == "draft" else "This settlement is already paid.")
    day = _day(paid_on, today)
    if s["total"] > 0:
        _post(conn, user, day, f"Final settlement {s['data']['employee']['name']}: paid", s["total"], "2000", "1010", today,
              "settlement", sid, s["data"]["employee"]["name"])
    conn.execute("UPDATE settlements SET status = 'paid', paid_on = ?, reference = ? WHERE id = ?",
                 (day.isoformat(), (reference or "").strip()[:60] or None, sid))
    conn.commit()


def settled_by(conn, employee_id, year, month) -> bool:
    """True when a final settlement already covers this month's pay."""
    r = conn.execute("SELECT last_day FROM settlements WHERE employee_id = ? AND status != 'draft'", (employee_id,)).fetchone()
    return bool(r) and (r["last_day"][:7] <= f"{year}-{month:02d}")


def money_overview(conn, user, today: date) -> dict | None:
    """The finance and payroll picture for the dashboard, for people who can see either."""
    view, pay = finance.can(conn, user, "view_finance"), access.has(conn, user, "run_payroll")
    if not (view or pay):
        return None
    out = {"view": view, "pay": pay}
    if view:
        out["cash"] = sum(finance.balance(conn, finance.account_by_code(conn, c)["id"]) for c in finance.MONEY_ACCOUNTS) // 100
        out["waiting"] = finance.pending_count(conn, user)
        out["bills"] = conn.execute("SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM vendor_bills WHERE status = 'approved'").fetchone()
        out["bills_due"] = conn.execute("SELECT COUNT(*) FROM vendor_bills WHERE status IN ('pending', 'approved') AND due_date <= ?",
                                        ((today + timedelta(days=7)).isoformat(),)).fetchone()[0]
    if pay:
        r = conn.execute("SELECT * FROM pay_runs ORDER BY year DESC, month DESC LIMIT 1").fetchone()
        out["run"] = dict(r) if r else None
        if r:
            out["run"]["label"] = f"{calendar.month_name[r['month']]} {r['year']}"
            out["counts"] = payout_counts(conn, r["id"])
        out["advances"] = conn.execute("SELECT COUNT(*) FROM employee_loans WHERE status = 'requested'").fetchone()[0]
        out["leaving"] = len(settleable(conn, user, today))
    return out
