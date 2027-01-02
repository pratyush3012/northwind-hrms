"""Expense claims and company assets. Plain code, no AI.

Expenses: an employee claims money they spent for work, with a receipt. Their manager (or anyone
with approval access over them) approves it; a claim above the category's limit goes to HR. HR
marks approved claims as paid, and a paid claim shows on that month's payslip as a reimbursement.

Assets: HR keeps the list of laptops, phones, ID cards and the rest, assigns them to people and
takes them back. Every move is written to asset_events.
"""
import secrets
from datetime import date, timedelta
from pathlib import Path

from . import employees
from .errors import NotFound, PermissionDenied, ValidationError
from .permissions import can_decide_leave, is_hr, manages

CATEGORIES = {            # name: most that can be claimed at once without HR
    "Travel": 10000,
    "Food while travelling": 1500,
    "Client meeting": 5000,
    "Internet and phone": 1000,
    "Training and books": 5000,
    "Office supplies": 3000,
    "Other": 2000,
}
RECEIPT_ABOVE = 500       # a receipt is needed for anything over ₹500
CLAIM_DAYS_BACK = 60      # claim within 60 days of spending
RECEIPT_SUFFIXES = (".pdf", ".jpg", ".jpeg", ".png")


def _date(value, field):
    try:
        return date.fromisoformat(str(value).strip())
    except (ValueError, AttributeError):
        raise ValidationError("Use a date like 2027-01-15.", field)


def _receipt_dir(conn) -> Path:
    db_file = conn.execute("PRAGMA database_list").fetchone()[2]
    d = Path(db_file).parent / "receipts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _save_receipt(conn, upload) -> str:
    name, data = upload
    suffix = Path(name or "").suffix.lower()
    if suffix not in RECEIPT_SUFFIXES:
        raise ValidationError("Attach the receipt as a PDF, JPG or PNG.", "receipt")
    if not data or len(data) > 2 * 1024 * 1024:
        raise ValidationError("The receipt must be a file under 2 MB.", "receipt")
    from .security import check_file
    check_file(suffix, data, "receipt")
    stored = f"{secrets.token_hex(12)}{suffix}"
    (_receipt_dir(conn) / stored).write_bytes(data)
    return stored


# ===================================================================== expense claims

def claim(conn, user, data: dict, today: date, receipt=None) -> int:
    emp = employees.get(conn, user["id"])
    cat = (data.get("category") or "").strip()
    if cat not in CATEGORIES:
        raise ValidationError("Pick a category.", "category")
    try:
        amount = int(round(float(str(data.get("amount") or "").replace(",", ""))))
    except ValueError:
        raise ValidationError("Amount must be a number in rupees, like 1250.", "amount")
    if amount <= 0 or amount > 200000:
        raise ValidationError("Amount must be between ₹1 and ₹2,00,000.", "amount")
    spent = _date(data.get("spent_on"), "spent_on")
    if spent > today:
        raise ValidationError("You can only claim money already spent.", "spent_on")
    if spent < today - timedelta(days=CLAIM_DAYS_BACK):
        raise ValidationError(f"Claims have to be made within {CLAIM_DAYS_BACK} days of spending.", "spent_on")
    if spent < date.fromisoformat(emp["join_date"]):
        raise ValidationError("That's before you joined.", "spent_on")
    desc = (data.get("description") or "").strip()
    if len(desc) < 5:
        raise ValidationError("Say what it was for, for example: cab to the client office in Whitefield.", "description")
    stored = _save_receipt(conn, receipt) if receipt and receipt[1] else None
    if amount > RECEIPT_ABOVE and not stored:
        raise ValidationError(f"Attach the receipt. It's needed for anything over ₹{RECEIPT_ABOVE}.", "receipt")
    over = amount > CATEGORIES[cat]
    cur = conn.execute("""INSERT INTO expense_claims (employee_id, category, amount, spent_on, description, receipt,
                          over_limit, status) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')""",
                       (emp["id"], cat, amount, spent.isoformat(), desc[:500], stored, 1 if over else 0))
    conn.commit()
    from . import approvals
    approvals.settle_if_stuck(conn, emp["id"], "claim", cur.lastrowid)
    return cur.lastrowid


def _claim(conn, cid):
    row = conn.execute("""SELECT c.*, e.name AS employee_name, e.manager_id, d.name AS decided_by_name, p.name AS paid_by_name
                          FROM expense_claims c JOIN employees e ON e.id = c.employee_id
                          LEFT JOIN employees d ON d.id = c.decided_by LEFT JOIN employees p ON p.id = c.paid_by
                          WHERE c.id = ?""", (cid,)).fetchone()
    if not row:
        raise NotFound("No expense claim with that id.")
    return row


def decide(conn, user, cid, approve: bool, note: str = "") -> None:
    c = _claim(conn, cid)
    owner = employees.get(conn, c["employee_id"])
    if not can_decide_leave(user, owner):
        raise PermissionDenied("You can't decide your own claim." if user["id"] == owner["id"]
                               else "You can only decide claims from your own team.")
    if c["over_limit"] and not is_hr(user):
        raise PermissionDenied(f"This claim is above the ₹{CATEGORIES.get(c['category'], 0):,} limit for "
                               f"{c['category'].lower()}, so HR decides it.")
    if c["status"] != "pending":
        raise ValidationError(f"This claim is already {c['status']}.")
    note = (note or "").strip()[:300]
    if not approve and not note:
        raise ValidationError("Say why you're rejecting it.", "note")
    conn.execute("UPDATE expense_claims SET status = ?, decided_by = ?, decided_at = datetime('now'), note = ? WHERE id = ?",
                 ("approved" if approve else "rejected", user["id"], note or None, cid))
    conn.commit()


def mark_paid(conn, user, cid, today: date) -> None:
    if not is_hr(user):
        raise PermissionDenied("Only HR marks claims as paid.")
    c = _claim(conn, cid)
    if c["status"] != "approved":
        raise ValidationError("Only an approved claim can be paid.")
    conn.execute("UPDATE expense_claims SET status = 'paid', paid_by = ?, paid_on = ? WHERE id = ?",
                 (user["id"], today.isoformat(), cid))
    conn.commit()
    _to_books(conn, user, c, today)


def _to_books(conn, user, c, today: date) -> None:
    """A claim is paid back with the month's salary, so the payroll run puts it in the books. If that month's
    run is already approved, the claim is paid straight from the bank and goes in the books on its own."""
    try:
        done = conn.execute("SELECT 1 FROM pay_runs WHERE year = ? AND month = ? AND status != 'draft'",
                            (today.year, today.month)).fetchone()
    except Exception:
        return
    if not done:
        return
    from . import finance
    emp = conn.execute("SELECT name FROM employees WHERE id = ?", (c["employee_id"],)).fetchone()
    finance.record(conn, user, {"kind": "expense", "description": f"Expense claim paid back: {c['category']}",
                                "party": emp["name"] if emp else None, "amount_paise": c["amount"] * 100,
                                "account_id": finance.account_by_code(conn, "5300")["id"],
                                "money_account_id": finance.account_by_code(conn, "1010")["id"]},
                   today, source="claim", source_id=c["id"], auto=True)


def cancel(conn, user, cid) -> None:
    c = _claim(conn, cid)
    if c["employee_id"] != user["id"]:
        raise PermissionDenied("You can only cancel your own claims.")
    if c["status"] != "pending":
        raise ValidationError(f"This claim is already {c['status']}.")
    conn.execute("UPDATE expense_claims SET status = 'cancelled' WHERE id = ?", (cid,))
    conn.commit()


def receipt_path(conn, user, cid) -> Path:
    c = _claim(conn, cid)
    owner = employees.get(conn, c["employee_id"])
    if not (is_hr(user) or user["id"] == owner["id"] or manages(user, owner, "approve_requests")):
        raise PermissionDenied("Only the person, their approver and HR can open a receipt.")
    if not c["receipt"]:
        raise NotFound("No receipt attached.")
    p = _receipt_dir(conn) / Path(c["receipt"]).name
    if not p.exists():
        raise NotFound("The receipt file is missing.")
    return p


def list_claims(conn, user, scope="mine", status=""):
    sql = ["""SELECT c.*, e.name AS employee_name, d.name AS decided_by_name FROM expense_claims c
              JOIN employees e ON e.id = c.employee_id LEFT JOIN employees d ON d.id = c.decided_by WHERE 1=1"""]
    args = []
    if scope == "mine":
        sql.append("AND c.employee_id = ?"); args.append(user["id"])
    elif is_hr(user):
        sql.append("AND c.employee_id != ?"); args.append(user["id"])
    else:
        from . import access
        f, fa = access.team_filter(conn, user, "approve_requests")
        sql.append(f); args += fa
    if status:
        sql.append("AND c.status = ?"); args.append(status)
    sql.append("ORDER BY CASE c.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, c.spent_on DESC, c.id DESC")
    return conn.execute(" ".join(sql), args).fetchall()


def pending_count(conn, user) -> int:
    if not is_hr(user):
        from . import access
        if not access.has(conn, user, "approve_requests"):
            return 0
    rows = list_claims(conn, user, "team", "pending")
    return sum(1 for r in rows if is_hr(user) or not r["over_limit"])


def paid_in_month(conn, employee_id, year: int, month: int) -> int:
    first = date(year, month, 1).isoformat()
    last = (date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)).isoformat()
    return conn.execute("""SELECT COALESCE(SUM(amount), 0) FROM expense_claims WHERE employee_id = ? AND status = 'paid'
                           AND paid_on BETWEEN ? AND ?""", (employee_id, first, last)).fetchone()[0]


# ===================================================================== assets

KINDS = ["Laptop", "Monitor", "Phone", "Headset", "ID card", "Keyboard and mouse", "Other"]
STATES = {"in_stock": "In stock", "assigned": "With someone", "repair": "In repair", "retired": "Retired"}


def _asset(conn, aid):
    row = conn.execute("""SELECT a.*, e.name AS assigned_name FROM assets a LEFT JOIN employees e ON e.id = a.assigned_to
                          WHERE a.id = ?""", (aid,)).fetchone()
    if not row:
        raise NotFound("No asset with that id.")
    return row


def _event(conn, aid, action, user, employee_id=None, note=""):
    conn.execute("INSERT INTO asset_events (asset_id, action, employee_id, done_by, note) VALUES (?, ?, ?, ?, ?)",
                 (aid, action, employee_id, user["id"] if user else None, (note or "").strip()[:300] or None))


def add_asset(conn, user, data: dict) -> int:
    if not is_hr(user):
        raise PermissionDenied("Only HR adds assets.")
    kind = (data.get("kind") or "").strip()
    if kind not in KINDS:
        raise ValidationError("Pick what kind of item it is.", "kind")
    name = (data.get("name") or "").strip()
    if len(name) < 2:
        raise ValidationError("Give the model or a name, like Dell Latitude 5440.", "name")
    serial = (data.get("serial") or "").strip()[:60] or None
    prefix = {"Laptop": "LAP", "Monitor": "MON", "Phone": "PHN", "Headset": "HDS", "ID card": "IDC",
              "Keyboard and mouse": "KBM"}.get(kind, "OTH")
    n = conn.execute("SELECT COUNT(*) FROM assets WHERE tag LIKE ?", (f"NW-{prefix}-%",)).fetchone()[0] + 1
    tag = f"NW-{prefix}-{n:03d}"
    while conn.execute("SELECT 1 FROM assets WHERE tag = ?", (tag,)).fetchone():
        n += 1
        tag = f"NW-{prefix}-{n:03d}"
    cur = conn.execute("INSERT INTO assets (tag, kind, name, serial, status) VALUES (?, ?, ?, ?, 'in_stock')",
                       (tag, kind, name[:80], serial))
    _event(conn, cur.lastrowid, "added", user, note=data.get("note"))
    conn.commit()
    return cur.lastrowid


def assign(conn, user, aid, employee_id, today: date, note: str = "") -> None:
    if not is_hr(user):
        raise PermissionDenied("Only HR assigns assets.")
    a = _asset(conn, aid)
    if a["status"] != "in_stock":
        raise ValidationError(f"{a['tag']} is {STATES[a['status']].lower()}, so it can't be given out. Take it back first.")
    emp = employees.get(conn, employee_id)
    if not emp["is_active"]:
        raise ValidationError(f"{emp['name']} is deactivated.")
    conn.execute("UPDATE assets SET status = 'assigned', assigned_to = ?, assigned_on = ? WHERE id = ?",
                 (emp["id"], today.isoformat(), aid))
    _event(conn, aid, "assigned", user, emp["id"], note)
    conn.commit()


def take_back(conn, user, aid, condition: str, note: str = "") -> None:
    """Back from a person: to stock, to repair, or retired if it's beyond repair."""
    if not is_hr(user):
        raise PermissionDenied("Only HR takes assets back.")
    a = _asset(conn, aid)
    if condition not in ("in_stock", "repair", "retired"):
        raise ValidationError("Say where it goes: back to stock, to repair, or retired.", "condition")
    if a["status"] == condition:
        raise ValidationError(f"It's already {STATES[condition].lower()}.")
    if condition == "retired" and len((note or "").strip()) < 3:
        raise ValidationError("Say why it's being retired.", "note")
    prev = a["assigned_to"]
    conn.execute("UPDATE assets SET status = ?, assigned_to = NULL, assigned_on = NULL WHERE id = ?", (condition, aid))
    action = {"in_stock": "returned" if prev else "back_in_stock", "repair": "sent_to_repair", "retired": "retired"}[condition]
    _event(conn, aid, action, user, prev, note)
    conn.commit()


def list_assets(conn, user, status="", kind="", q=""):
    if not is_hr(user):
        raise PermissionDenied("Only HR sees every asset.")
    sql = ["SELECT a.*, e.name AS assigned_name FROM assets a LEFT JOIN employees e ON e.id = a.assigned_to WHERE 1=1"]
    args = []
    if status:
        sql.append("AND a.status = ?"); args.append(status)
    if kind:
        sql.append("AND a.kind = ?"); args.append(kind)
    if q:
        sql.append("AND (a.tag LIKE ? OR a.name LIKE ? OR a.serial LIKE ? OR e.name LIKE ?)"); args += [f"%{q}%"] * 4
    sql.append("ORDER BY a.kind, a.tag")
    return conn.execute(" ".join(sql), args).fetchall()


def assets_of(conn, user, employee_id):
    employees.get_for(conn, user, employee_id)
    return conn.execute("SELECT * FROM assets WHERE assigned_to = ? ORDER BY kind, tag", (employee_id,)).fetchall()


def history(conn, user, aid):
    if not is_hr(user):
        raise PermissionDenied("Only HR sees an asset's history.")
    return conn.execute("""SELECT v.*, e.name AS employee_name, b.name AS done_by_name FROM asset_events v
                           LEFT JOIN employees e ON e.id = v.employee_id LEFT JOIN employees b ON b.id = v.done_by
                           WHERE v.asset_id = ? ORDER BY v.id DESC""", (aid,)).fetchall()


def counts(conn) -> dict:
    out = {k: 0 for k in STATES}
    for r in conn.execute("SELECT status, COUNT(*) AS n FROM assets GROUP BY status"):
        out[r["status"]] = r["n"]
    return out
