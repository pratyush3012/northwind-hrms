"""Finance and accounting: a chart of accounts, a double entry ledger, income and expenses, fee and
payment receipts, budgets and the reports built on them. Plain code, no AI.

Money is stored in paise (whole numbers), never as floats, so totals always add up to the paisa.

Every entry moves money from one account to another: it has a debit account and a credit account
and one amount, so the books always balance.

* Income: money comes in. Debit a cash or bank account, credit an income account.
* Expense: money goes out. Debit an expense account, credit a cash or bank account.
* Transfer: between two of the company's own accounts (bank to cash and so on).
* Journal: any other pair, for corrections and accruals.

Who may do what comes from access.py, like the rest of the portal:

* view_finance (finance analyst): see the accounts, ledger, receipts, budgets and reports.
* post_finance (accountant): record income, expenses and receipts.
* approve_finance (finance manager): approve or reject expenses, transfers and journals, void
  approved entries, set budgets and open accounts.

Income and receipts count at once, since the money is already in. Expenses, transfers and journals
wait for a finance manager. Nobody approves their own entry, unless nobody else could, and then the
entry is approved automatically and marked that way (the same rule as leave).
Only approved entries count in balances and reports.
"""
from __future__ import annotations

import calendar
import csv
import io
from datetime import date

from . import access
from .errors import NotFound, PermissionDenied, ValidationError

TYPES = ("asset", "liability", "equity", "income", "expense")
TYPE_LABELS = {"asset": "Asset", "liability": "Liability", "equity": "Equity", "income": "Income", "expense": "Expense"}
KINDS = {"income": "Income", "expense": "Expense", "transfer": "Transfer", "journal": "Journal"}
MODES = {"cash": "Cash", "upi": "UPI", "bank": "Bank transfer", "card": "Card", "cheque": "Cheque"}
PAGE_SIZE = 50
AUTO_NOTE = "Approved automatically: nobody else can approve finance entries yet."

# the starting chart of accounts (code, name, type); more can be added on the Accounts page
DEFAULT_ACCOUNTS = [
    ("1000", "Cash in hand", "asset"), ("1010", "Bank: HDFC current account", "asset"),
    ("1100", "Fees receivable", "asset"), ("1200", "Advances to employees", "asset"),
    ("2000", "Salaries payable", "liability"), ("2100", "PF payable", "liability"),
    ("2110", "ESI payable", "liability"), ("2120", "TDS payable", "liability"),
    ("2130", "Professional tax payable", "liability"), ("2200", "Vendors payable", "liability"),
    ("3000", "Owner's capital", "equity"),
    ("4000", "Service revenue", "income"), ("4100", "Fees collected", "income"), ("4200", "Other income", "income"),
    ("5000", "Salaries and wages", "expense"), ("5010", "Employer PF", "expense"), ("5020", "Employer ESI", "expense"), ("5030", "Gratuity and leave encashment", "expense"),
    ("5100", "Rent", "expense"), ("5200", "Software and tools", "expense"), ("5300", "Travel and reimbursements", "expense"),
    ("5400", "Office supplies", "expense"), ("5500", "Marketing", "expense"), ("5600", "Utilities", "expense"),
    ("5900", "Other expenses", "expense"),
]
MONEY_ACCOUNTS = ("1000", "1010")      # cash and bank: where income lands and expenses are paid from

SCHEMA = """
CREATE TABLE IF NOT EXISTS fin_accounts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    code       TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL,
    type       TEXT NOT NULL CHECK (type IN ('asset', 'liability', 'equity', 'income', 'expense')),
    is_active  INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS fin_txns (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    ref_no         TEXT NOT NULL UNIQUE,
    date           TEXT NOT NULL,
    kind           TEXT NOT NULL CHECK (kind IN ('income', 'expense', 'transfer', 'journal')),
    description    TEXT NOT NULL,
    party          TEXT,
    amount         INTEGER NOT NULL CHECK (amount > 0),
    debit_account  INTEGER NOT NULL REFERENCES fin_accounts(id),
    credit_account INTEGER NOT NULL REFERENCES fin_accounts(id),
    status         TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'void')),
    source         TEXT NOT NULL DEFAULT 'manual',
    source_id      INTEGER,
    employee_id    INTEGER REFERENCES employees(id),
    decided_by     INTEGER REFERENCES employees(id),
    decided_at     TEXT,
    note           TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_fin_txns_date ON fin_txns(date);
CREATE INDEX IF NOT EXISTS ix_fin_txns_status_date ON fin_txns(status, date);
CREATE INDEX IF NOT EXISTS ix_fin_txns_debit ON fin_txns(debit_account, status, date);
CREATE INDEX IF NOT EXISTS ix_fin_txns_credit ON fin_txns(credit_account, status, date);
CREATE INDEX IF NOT EXISTS ix_fin_txns_source ON fin_txns(source, source_id);
CREATE TABLE IF NOT EXISTS fin_receipts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_no  TEXT NOT NULL UNIQUE,
    date        TEXT NOT NULL,
    payer       TEXT NOT NULL,
    payer_email TEXT,
    fee_head    TEXT NOT NULL,
    amount      INTEGER NOT NULL CHECK (amount > 0),
    mode        TEXT NOT NULL,
    reference   TEXT,
    txn_id      INTEGER REFERENCES fin_txns(id),
    created_by  INTEGER REFERENCES employees(id),
    voided_at   TEXT,
    void_reason TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_fin_receipts_date ON fin_receipts(date);
CREATE TABLE IF NOT EXISTS fin_budgets (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES fin_accounts(id),
    year       INTEGER NOT NULL,
    month      INTEGER NOT NULL DEFAULT 0,
    amount     INTEGER NOT NULL CHECK (amount >= 0),
    set_by     INTEGER REFERENCES employees(id),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (account_id, year, month)
);
"""


# ---------------------------------------------------------------- setup and helpers

def ensure(conn) -> None:
    """Create the finance tables and the starting chart of accounts (once)."""
    conn.executescript(SCHEMA)
    have = {r[0] for r in conn.execute("SELECT code FROM fin_accounts")}
    for code, name, typ in DEFAULT_ACCOUNTS:
        if code not in have:
            conn.execute("INSERT INTO fin_accounts (code, name, type) VALUES (?, ?, ?)", (code, name, typ))
    conn.commit()


def paise(value, field="amount") -> int:
    """'1,250.50' or 1250.5 -> 125050. Refuses blanks, negatives and more than two decimals."""
    s = str(value if value is not None else "").replace(",", "").replace("₹", "").strip()
    try:
        if not s:
            raise ValueError
        if "." in s:
            whole, frac = s.split(".", 1)
            if len(frac) > 2 or not (whole or "0").isdigit() or (frac and not frac.isdigit()):
                raise ValueError
            p = int(whole or "0") * 100 + int((frac + "00")[:2])
        else:
            if not s.isdigit():
                raise ValueError
            p = int(s) * 100
    except ValueError:
        raise ValidationError("Enter an amount like 1250 or 1250.50.", field)
    if p <= 0:
        raise ValidationError("The amount has to be more than zero.", field)
    if p > 100_000_000_000:          # 1,000 crore: a typo guard, not a business rule
        raise ValidationError("That amount looks too large. Check the number.", field)
    return p


def rupees(p) -> float:
    return (p or 0) / 100


def _date(value, field="date") -> date:
    try:
        return date.fromisoformat(str(value).strip())
    except (ValueError, AttributeError):
        raise ValidationError("Use a date like 2027-01-15.", field)


def can(conn, user, perm) -> bool:
    return access.has(conn, user, perm)


def require(conn, user, perm, words) -> None:
    if not can(conn, user, perm):
        raise PermissionDenied(f"Only people with finance access can {words}.")


def account(conn, account_id) -> dict:
    r = conn.execute("SELECT * FROM fin_accounts WHERE id = ?", (account_id,)).fetchone()
    if not r:
        raise NotFound("No such account.")
    return dict(r)


def account_by_code(conn, code) -> dict:
    r = conn.execute("SELECT * FROM fin_accounts WHERE code = ?", (code,)).fetchone()
    if not r:
        raise NotFound(f"No account with code {code}.")
    return dict(r)


def accounts(conn, types=None, active_only=True) -> list[dict]:
    q, args = "SELECT * FROM fin_accounts WHERE 1 = 1", []
    if active_only:
        q += " AND is_active = 1"
    if types:
        q += f" AND type IN ({','.join('?' * len(types))})"
        args += list(types)
    return [dict(r) for r in conn.execute(q + " ORDER BY code", args)]


def _next_no(conn, table, col, prefix, year) -> str:
    like = f"{prefix}-{year}-%"
    last = conn.execute(f"SELECT {col} FROM {table} WHERE {col} LIKE ? ORDER BY id DESC LIMIT 1", (like,)).fetchone()
    n = int(last[0].rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}-{year}-{n:05d}"


def approvers(conn, exclude_id=None) -> list:
    """Active people who may approve finance entries."""
    rows = conn.execute("SELECT * FROM employees WHERE is_active = 1").fetchall()
    return [r for r in rows if r["id"] != exclude_id and access.has(conn, r, "approve_finance")]


# ---------------------------------------------------------------- accounts

def add_account(conn, user, data) -> int:
    require(conn, user, "approve_finance", "open accounts")
    code = (data.get("code") or "").strip()
    name = (data.get("name") or "").strip()
    typ = (data.get("type") or "").strip()
    if not code.isdigit() or not 3 <= len(code) <= 6:
        raise ValidationError("An account code is 3 to 6 digits, like 5250.", "code")
    if len(name) < 3:
        raise ValidationError("Give the account a name.", "name")
    if typ not in TYPES:
        raise ValidationError("Pick what kind of account it is.", "type")
    if conn.execute("SELECT 1 FROM fin_accounts WHERE code = ?", (code,)).fetchone():
        raise ValidationError(f"Code {code} is already used.", "code")
    cur = conn.execute("INSERT INTO fin_accounts (code, name, type) VALUES (?, ?, ?)", (code, name[:80], typ))
    conn.commit()
    return cur.lastrowid


def balance(conn, account_id, upto: date | None = None, since: date | None = None) -> int:
    """Signed balance in paise, in the account's natural direction (assets and expenses grow with debits)."""
    a = account(conn, account_id)
    q = "SELECT COALESCE(SUM(CASE WHEN debit_account = ? THEN amount ELSE 0 END), 0), " \
        "COALESCE(SUM(CASE WHEN credit_account = ? THEN amount ELSE 0 END), 0) FROM fin_txns " \
        "WHERE status = 'approved' AND (debit_account = ? OR credit_account = ?)"
    args = [account_id] * 4
    if upto:
        q += " AND date <= ?"
        args.append(upto.isoformat())
    if since:
        q += " AND date >= ?"
        args.append(since.isoformat())
    dr, cr = conn.execute(q, args).fetchone()
    return dr - cr if a["type"] in ("asset", "expense") else cr - dr


def ledger(conn, user, account_id, start: date | None = None, end: date | None = None, page: int = 1) -> dict:
    """One account's approved entries with a running balance, newest page last like a passbook."""
    require(conn, user, "view_finance", "see the ledger")
    a = account(conn, account_id)
    natural_debit = a["type"] in ("asset", "expense")
    opening = balance(conn, account_id, upto=date.fromordinal(start.toordinal() - 1)) if start else 0
    q = """SELECT t.*, da.name AS debit_name, ca.name AS credit_name FROM fin_txns t
           JOIN fin_accounts da ON da.id = t.debit_account JOIN fin_accounts ca ON ca.id = t.credit_account
           WHERE t.status = 'approved' AND (t.debit_account = ? OR t.credit_account = ?)"""
    args = [account_id, account_id]
    if start:
        q += " AND t.date >= ?"
        args.append(start.isoformat())
    if end:
        q += " AND t.date <= ?"
        args.append(end.isoformat())
    total = conn.execute(f"SELECT COUNT(*) FROM ({q})", args).fetchone()[0]
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(max(1, page), pages)
    # running balance up to the first row of this page
    before = conn.execute(f"""SELECT COALESCE(SUM(CASE WHEN debit_account = ? THEN amount ELSE -amount END), 0)
                              FROM (SELECT * FROM ({q}) ORDER BY date, id LIMIT ?)""",
                          [account_id] + args + [(page - 1) * PAGE_SIZE]).fetchone()[0]
    run = opening + (before if natural_debit else -before)
    rows = []
    for r in conn.execute(q + " ORDER BY t.date, t.id LIMIT ? OFFSET ?", args + [PAGE_SIZE, (page - 1) * PAGE_SIZE]):
        d = dict(r)
        dr = d["amount"] if d["debit_account"] == account_id else 0
        cr = d["amount"] if d["credit_account"] == account_id else 0
        run += (dr - cr) if natural_debit else (cr - dr)
        d.update(debit=dr, credit=cr, running=run,
                 other=d["credit_name"] if dr else d["debit_name"])
        rows.append(d)
    return {"account": a, "opening": opening, "rows": rows, "page": page, "pages": pages, "total": total,
            "closing": balance(conn, account_id, upto=end)}


# ---------------------------------------------------------------- entries

def _pair(conn, kind, data):
    """Work out the debit and credit accounts from the kind of entry and the two accounts picked."""
    def pick(field, words):
        v = data.get(field)
        if not v:
            raise ValidationError(f"Pick {words}.", field)
        try:
            return account(conn, int(v))
        except (TypeError, ValueError):
            raise ValidationError(f"Pick {words}.", field)
    if kind == "income":
        cat, money = pick("account_id", "the income account"), pick("money_account_id", "where the money came in")
        if cat["type"] != "income" or money["type"] != "asset":
            raise ValidationError("Income goes from an income account into cash or bank.", "account_id")
        return money, cat
    if kind == "expense":
        cat, money = pick("account_id", "the expense account"), pick("money_account_id", "where it was paid from")
        if cat["type"] != "expense" or money["type"] not in ("asset", "liability"):
            raise ValidationError("An expense comes out of cash, bank or a payable account.", "account_id")
        return cat, money
    dr, cr = pick("debit_account_id", "the account to debit"), pick("credit_account_id", "the account to credit")
    if kind == "transfer" and not (dr["type"] == cr["type"] == "asset"):
        raise ValidationError("A transfer moves money between two of the company's own cash or bank accounts.", "debit_account_id")
    return dr, cr


def record(conn, user, data: dict, today: date, source="manual", source_id=None, auto=False) -> int:
    """Record an entry. Income counts at once; the rest waits for a finance manager."""
    if not auto:
        require(conn, user, "post_finance", "record income and expenses")
    kind = (data.get("kind") or "").strip()
    if kind not in KINDS:
        raise ValidationError("Pick income, expense, transfer or journal.", "kind")
    when = _date(data.get("date") or today.isoformat())
    if when > today:
        raise ValidationError("An entry can't be dated in the future.", "date")
    if when.year < today.year - 1:
        raise ValidationError(f"{when.year} is closed. Date it in {today.year - 1} or {today.year}.", "date")
    desc = (data.get("description") or "").strip()
    if len(desc) < 3:
        raise ValidationError("Say what it was for.", "description")
    amount = data["amount_paise"] if "amount_paise" in data else paise(data.get("amount"))
    dr, cr = _pair(conn, kind, data)
    if dr["id"] == cr["id"]:
        raise ValidationError("Debit and credit have to be two different accounts.", "credit_account_id")
    if not (dr["is_active"] and cr["is_active"]):
        raise ValidationError("One of those accounts is closed.", "account_id")
    status = "approved" if kind == "income" or auto else "pending"
    ref = _next_no(conn, "fin_txns", "ref_no", {"income": "INC", "expense": "EXP", "transfer": "TRF", "journal": "JNL"}[kind], when.year)
    cur = conn.execute(
        """INSERT INTO fin_txns (ref_no, date, kind, description, party, amount, debit_account, credit_account, status,
                                 source, source_id, employee_id, decided_by, decided_at, note)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CASE WHEN ? = 'approved' THEN datetime('now') END, ?)""",
        (ref, when.isoformat(), kind, desc[:300], (data.get("party") or "").strip()[:120] or None, amount, dr["id"], cr["id"],
         status, source, source_id, user["id"] if user else None, (user["id"] if user else None) if status == "approved" else None,
         status, (data.get("note") or "").strip()[:300] or None))
    conn.commit()
    tid = cur.lastrowid
    if status == "pending" and user and not approvers(conn, exclude_id=user["id"]):
        _decide(conn, user, tid, True, AUTO_NOTE)
    return tid


def get(conn, user, txn_id) -> dict:
    require(conn, user, "view_finance", "see finance entries")
    r = conn.execute("""SELECT t.*, da.name AS debit_name, da.code AS debit_code, ca.name AS credit_name, ca.code AS credit_code,
                               e.name AS created_by_name, d.name AS decided_by_name
                        FROM fin_txns t JOIN fin_accounts da ON da.id = t.debit_account
                        JOIN fin_accounts ca ON ca.id = t.credit_account
                        LEFT JOIN employees e ON e.id = t.employee_id LEFT JOIN employees d ON d.id = t.decided_by
                        WHERE t.id = ?""", (txn_id,)).fetchone()
    if not r:
        raise NotFound("No such entry.")
    return dict(r)


def _decide(conn, user, txn_id, ok, note):
    conn.execute("UPDATE fin_txns SET status = ?, decided_by = ?, decided_at = datetime('now'), note = COALESCE(?, note) WHERE id = ?",
                 ("approved" if ok else "rejected", user["id"], note or None, txn_id))
    conn.commit()


def decide(conn, user, txn_id, approve: bool, note: str = "") -> dict:
    require(conn, user, "approve_finance", "approve finance entries")
    t = get(conn, user, txn_id)
    if t["status"] != "pending":
        raise ValidationError(f"This entry is already {t['status']}.")
    if t["employee_id"] == user["id"] and approvers(conn, exclude_id=user["id"]):
        raise PermissionDenied("You recorded this entry, so another finance manager approves it.")
    note = (note or "").strip()
    if not approve and len(note) < 3:
        raise ValidationError("Say why it's rejected, so the accountant can fix it.", "note")
    _decide(conn, user, txn_id, approve, note[:300])
    return get(conn, user, txn_id)


def void(conn, user, txn_id, reason: str) -> None:
    """Cancel an approved entry. It stays in the list, marked void, and stops counting."""
    require(conn, user, "approve_finance", "void finance entries")
    t = get(conn, user, txn_id)
    if t["status"] != "approved":
        raise ValidationError("Only an approved entry can be voided.")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ValidationError("Say why it's being voided.", "reason")
    conn.execute("UPDATE fin_txns SET status = 'void', note = ?, decided_by = ?, decided_at = datetime('now') WHERE id = ?",
                 (f"Voided: {reason[:250]}", user["id"], txn_id))
    conn.execute("UPDATE fin_receipts SET voided_at = datetime('now'), void_reason = ? WHERE txn_id = ? AND voided_at IS NULL",
                 (reason[:250], txn_id))
    conn.commit()


def search(conn, user, f: dict, page: int = 1) -> dict:
    """Entries with filters, newest first, a page at a time (works the same at 50 or 5 lakh rows)."""
    require(conn, user, "view_finance", "see finance entries")
    q = """FROM fin_txns t JOIN fin_accounts da ON da.id = t.debit_account JOIN fin_accounts ca ON ca.id = t.credit_account
           LEFT JOIN employees e ON e.id = t.employee_id WHERE 1 = 1"""
    args = []
    if f.get("status") in ("pending", "approved", "rejected", "void"):
        q += " AND t.status = ?"
        args.append(f["status"])
    if f.get("kind") in KINDS:
        q += " AND t.kind = ?"
        args.append(f["kind"])
    if str(f.get("account") or "").isdigit():
        q += " AND (t.debit_account = ? OR t.credit_account = ?)"
        args += [int(f["account"])] * 2
    for key, op in (("start", ">="), ("end", "<=")):
        if f.get(key):
            q += f" AND t.date {op} ?"
            args.append(_date(f[key], key).isoformat())
    if f.get("q"):
        q += " AND (t.description LIKE ? OR t.party LIKE ? OR t.ref_no LIKE ?)"
        args += [f"%{f['q'].strip()[:60]}%"] * 3
    total = conn.execute("SELECT COUNT(*) " + q, args).fetchone()[0]
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(max(1, page), pages)
    rows = conn.execute("""SELECT t.*, da.name AS debit_name, ca.name AS credit_name, e.name AS created_by_name """ + q +
                        " ORDER BY t.date DESC, t.id DESC LIMIT ? OFFSET ?", args + [PAGE_SIZE, (page - 1) * PAGE_SIZE]).fetchall()
    return {"rows": [dict(r) for r in rows], "total": total, "page": page, "pages": pages}


def pending_count(conn, user) -> int:
    if not can(conn, user, "approve_finance"):
        return 0
    return conn.execute("SELECT COUNT(*) FROM fin_txns WHERE status = 'pending' AND (employee_id IS NULL OR employee_id != ?)",
                        (user["id"],)).fetchone()[0]


# ---------------------------------------------------------------- receipts

def take_payment(conn, user, data: dict, today: date) -> int:
    """Record money received (a fee, an invoice payment) and issue a numbered receipt."""
    require(conn, user, "post_finance", "issue receipts")
    payer = (data.get("payer") or "").strip()
    if len(payer) < 2:
        raise ValidationError("Whose payment is it?", "payer")
    head = (data.get("fee_head") or "").strip()
    if len(head) < 3:
        raise ValidationError("Say what it's for, like Training fee or Invoice 1042.", "fee_head")
    mode = (data.get("mode") or "").strip()
    if mode not in MODES:
        raise ValidationError("Pick how it was paid.", "mode")
    email = (data.get("payer_email") or "").strip()
    if email and ("@" not in email or "." not in email.split("@")[-1]):
        raise ValidationError("That email doesn't look right.", "payer_email")
    amount = paise(data.get("amount"))
    when = _date(data.get("date") or today.isoformat())
    if when > today:
        raise ValidationError("A receipt can't be dated in the future.", "date")
    ref = (data.get("reference") or "").strip()
    if mode in ("upi", "bank", "card", "cheque") and len(ref) < 3:
        raise ValidationError("Add the UPI, bank, card or cheque reference.", "reference")
    income = account_by_code(conn, data.get("income_code") or "4100")
    money = account_by_code(conn, "1000" if mode == "cash" else "1010")
    tid = record(conn, user, {"kind": "income", "date": when.isoformat(), "description": f"{head}: {payer}",
                              "party": payer, "amount_paise": amount, "account_id": income["id"],
                              "money_account_id": money["id"]}, today, source="receipt")
    no = _next_no(conn, "fin_receipts", "receipt_no", "RCT", when.year)
    cur = conn.execute("""INSERT INTO fin_receipts (receipt_no, date, payer, payer_email, fee_head, amount, mode, reference, txn_id, created_by)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                       (no, when.isoformat(), payer[:120], email[:120] or None, head[:120], amount, mode, ref[:80] or None, tid, user["id"]))
    conn.execute("UPDATE fin_txns SET source_id = ? WHERE id = ?", (cur.lastrowid, tid))
    conn.commit()
    return cur.lastrowid


def receipt(conn, user, rid) -> dict:
    require(conn, user, "view_finance", "see receipts")
    r = conn.execute("""SELECT r.*, e.name AS created_by_name FROM fin_receipts r LEFT JOIN employees e ON e.id = r.created_by
                        WHERE r.id = ?""", (rid,)).fetchone()
    if not r:
        raise NotFound("No such receipt.")
    d = dict(r)
    d["words"] = in_words(d["amount"])
    return d


def receipts(conn, user, q: str = "", page: int = 1) -> dict:
    require(conn, user, "view_finance", "see receipts")
    where, args = "", []
    if q:
        where = "WHERE payer LIKE ? OR receipt_no LIKE ? OR fee_head LIKE ?"
        args = [f"%{q.strip()[:60]}%"] * 3
    total = conn.execute(f"SELECT COUNT(*) FROM fin_receipts {where}", args).fetchone()[0]
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(max(1, page), pages)
    rows = conn.execute(f"SELECT * FROM fin_receipts {where} ORDER BY date DESC, id DESC LIMIT ? OFFSET ?",
                        args + [PAGE_SIZE, (page - 1) * PAGE_SIZE]).fetchall()
    return {"rows": [dict(r) for r in rows], "total": total, "page": page, "pages": pages}


ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen",
        "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _words(n: int) -> str:
    if n < 20:
        return ONES[n]
    if n < 100:
        return (TENS[n // 10] + " " + ONES[n % 10]).strip()
    if n < 1000:
        return (ONES[n // 100] + " Hundred " + _words(n % 100)).strip()
    for size, name in ((10_000_000, "Crore"), (100_000, "Lakh"), (1000, "Thousand")):
        if n >= size:
            return (_words(n // size) + f" {name} " + _words(n % size)).strip()
    return ""


def in_words(p: int) -> str:
    """125050 -> 'Rupees One Thousand Two Hundred Fifty and Fifty Paise Only' (Indian style)."""
    r, ps = divmod(int(p), 100)
    out = "Rupees " + (_words(r) or "Zero")
    if ps:
        out += f" and {_words(ps)} Paise"
    return out + " Only"


# ---------------------------------------------------------------- budgets and reports

def set_budget(conn, user, data: dict) -> None:
    require(conn, user, "approve_finance", "set budgets")
    a = account(conn, int(data.get("account_id") or 0)) if str(data.get("account_id") or "").isdigit() else None
    if not a or a["type"] not in ("income", "expense"):
        raise ValidationError("Budgets are set on income and expense accounts.", "account_id")
    try:
        year, month = int(data.get("year")), int(data.get("month") or 0)
    except (TypeError, ValueError):
        raise ValidationError("Pick the year and month.", "year")
    if not (2000 <= year <= 2100 and 0 <= month <= 12):
        raise ValidationError("Pick the year and month.", "year")
    raw = str(data.get("amount") or "").strip()
    amount = 0 if raw in ("0", "0.0", "0.00") else paise(raw)
    conn.execute("""INSERT INTO fin_budgets (account_id, year, month, amount, set_by) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(account_id, year, month) DO UPDATE SET amount = excluded.amount, set_by = excluded.set_by,
                    updated_at = datetime('now')""", (a["id"], year, month, amount, user["id"]))
    conn.commit()


def _month_range(year, month):
    if month:
        return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    return date(year, 1, 1), date(year, 12, 31)


def _movement(conn, start, end) -> dict[int, int]:
    """Net approved movement per account between two dates, natural direction."""
    rows = conn.execute("""SELECT a.id, a.type,
            COALESCE((SELECT SUM(amount) FROM fin_txns WHERE debit_account = a.id AND status = 'approved' AND date BETWEEN ? AND ?), 0) AS dr,
            COALESCE((SELECT SUM(amount) FROM fin_txns WHERE credit_account = a.id AND status = 'approved' AND date BETWEEN ? AND ?), 0) AS cr
            FROM fin_accounts a""", (start.isoformat(), end.isoformat()) * 2).fetchall()
    return {r["id"]: (r["dr"] - r["cr"]) if r["type"] in ("asset", "expense") else (r["cr"] - r["dr"]) for r in rows}


def budget_vs_actual(conn, user, year: int, month: int = 0) -> dict:
    require(conn, user, "view_finance", "see budgets")
    start, end = _month_range(year, month)
    moved = _movement(conn, start, end)
    budgets = {}
    for r in conn.execute("SELECT account_id, month, amount FROM fin_budgets WHERE year = ?", (year,)):
        if month and r["month"] == month:
            budgets[r["account_id"]] = r["amount"]
        elif not month:
            budgets[r["account_id"]] = budgets.get(r["account_id"], 0) + r["amount"] if r["month"] else r["amount"]
    if month:                                      # a yearly budget with no monthly one counts as a twelfth a month
        for r in conn.execute("SELECT account_id, amount FROM fin_budgets WHERE year = ? AND month = 0", (year,)):
            budgets.setdefault(r["account_id"], round(r["amount"] / 12))
    rows = []
    for a in accounts(conn, ("income", "expense")):
        b, act = budgets.get(a["id"], 0), moved.get(a["id"], 0)
        if not b and not act:
            continue
        used = round(act * 100 / b) if b else None
        over = a["type"] == "expense" and b and act > b
        rows.append({**a, "budget": b, "actual": act, "diff": act - b, "used": used, "over": over})
    label = f"{calendar.month_name[month]} {year}" if month else str(year)
    return {"rows": rows, "label": label, "year": year, "month": month,
            "budget_exp": sum(r["budget"] for r in rows if r["type"] == "expense"),
            "actual_exp": sum(r["actual"] for r in rows if r["type"] == "expense"),
            "budget_inc": sum(r["budget"] for r in rows if r["type"] == "income"),
            "actual_inc": sum(r["actual"] for r in rows if r["type"] == "income")}


def profit_and_loss(conn, user, start: date, end: date) -> dict:
    require(conn, user, "view_finance", "see finance reports")
    moved = _movement(conn, start, end)
    inc = [{**a, "amount": moved.get(a["id"], 0)} for a in accounts(conn, ("income",), active_only=False) if moved.get(a["id"])]
    exp = [{**a, "amount": moved.get(a["id"], 0)} for a in accounts(conn, ("expense",), active_only=False) if moved.get(a["id"])]
    ti, te = sum(a["amount"] for a in inc), sum(a["amount"] for a in exp)
    return {"start": start, "end": end, "income": inc, "expense": exp, "total_income": ti, "total_expense": te,
            "net": ti - te}


def trial_balance(conn, user, upto: date) -> dict:
    require(conn, user, "view_finance", "see finance reports")
    rows, tdr, tcr = [], 0, 0
    for a in accounts(conn, active_only=False):
        dr, cr = conn.execute("""SELECT
            COALESCE((SELECT SUM(amount) FROM fin_txns WHERE debit_account = ? AND status = 'approved' AND date <= ?), 0),
            COALESCE((SELECT SUM(amount) FROM fin_txns WHERE credit_account = ? AND status = 'approved' AND date <= ?), 0)""",
                              (a["id"], upto.isoformat(), a["id"], upto.isoformat())).fetchone()
        net = dr - cr
        if not net:
            continue
        row = {**a, "debit": net if net > 0 else 0, "credit": -net if net < 0 else 0}
        tdr += row["debit"]
        tcr += row["credit"]
        rows.append(row)
    return {"upto": upto, "rows": rows, "debit": tdr, "credit": tcr, "balanced": tdr == tcr}


def monthly(conn, user, today: date, months: int = 6) -> list[dict]:
    """Income and expense for the last few months, oldest first, for the overview chart."""
    require(conn, user, "view_finance", "see finance reports")
    out, y, m = [], today.year, today.month
    for _ in range(months):
        start, end = _month_range(y, m)
        moved = _movement(conn, start, end)
        inc = sum(v for k, v in moved.items() if account(conn, k)["type"] == "income")
        exp = sum(v for k, v in moved.items() if account(conn, k)["type"] == "expense")
        out.append({"label": f"{calendar.month_abbr[m]} {str(y)[2:]}", "income": inc, "expense": exp})
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(out))


def overview(conn, user, today: date) -> dict:
    require(conn, user, "view_finance", "see finance")
    start, end = _month_range(today.year, today.month)
    money = [{**a, "balance": balance(conn, a["id"])} for a in accounts(conn, ("asset",)) if a["code"] in MONEY_ACCOUNTS]
    pl = profit_and_loss(conn, user, start, end)
    bva = budget_vs_actual(conn, user, today.year, today.month)
    return {"money": money, "cash_total": sum(a["balance"] for a in money), "month": pl,
            "pending": conn.execute("SELECT COUNT(*) FROM fin_txns WHERE status = 'pending'").fetchone()[0],
            "budget": bva, "trend": monthly(conn, user, today),
            "recent": search(conn, user, {}, 1)["rows"][:8],
            "receipts_month": conn.execute("SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM fin_receipts WHERE voided_at IS NULL AND date BETWEEN ? AND ?",
                                           (start.isoformat(), end.isoformat())).fetchone()}


def to_csv(header: list, rows: list) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow(r)
    return buf.getvalue()
