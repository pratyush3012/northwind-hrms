"""Joining and exit: onboarding and offboarding checklists, employee documents and HR letters.

Plain code, no AI.

Checklists: every new joiner gets an onboarding list, and an accepted resignation starts an
offboarding list. Each step has an owner (HR, IT, the manager or the employee) and a due date
counted from the joining date or the last working day. The asset return step can only be ticked
once nothing is still assigned to the person.

Documents: an employee uploads proofs (PAN, Aadhaar, bank proof, degree and so on) and HR checks
them. Letters: anyone can make their own employment letter and salary certificate; HR issues
experience and relieving letters after the last working day. Each letter gets a reference number
and a copy of the facts it was made from, so it reads the same later.
"""
import json
import secrets
from datetime import date, timedelta
from pathlib import Path

from . import employees
from .errors import NotFound, PermissionDenied, ValidationError
from .permissions import is_hr, manages

OWNERS = {"hr": "HR", "it": "IT", "manager": "Manager", "employee": "Employee"}

ONBOARDING = [            # (step, owner, days from the joining date)
    ("Send the welcome mail and first day plan", "hr", -3),
    ("Keep the laptop and ID card ready", "it", -1),
    ("Create mail and tool accounts", "it", -1),
    ("Sign the offer letter and company policies", "employee", 0),
    ("Introduce the team and a buddy", "manager", 0),
    ("Upload ID proof, PAN and bank details", "employee", 3),
    ("Add to payroll with salary and bank account", "hr", 5),
    ("Set goals for the first 30 days", "manager", 7),
    ("30 day check in", "manager", 30),
]
OFFBOARDING = [           # (step, owner, days from the last working day)
    ("Plan the handover of work", "manager", -14),
    ("Exit interview", "hr", -2),
    ("Settle pending expense claims", "hr", 0),
    ("Return the laptop, ID card and other assets", "it", 0),
    ("Remove mail and tool access", "it", 0),
    ("Full and final settlement", "hr", 30),
    ("Issue experience and relieving letters", "hr", 1),
]
ASSET_STEP = "Return the laptop, ID card and other assets"
LETTER_STEP = "Issue experience and relieving letters"

DOC_KINDS = ["PAN card", "Aadhaar card", "Bank proof (cheque or passbook)", "Photo",
             "Degree certificate", "Previous experience letter", "Signed offer letter", "Other"]
DOC_SUFFIXES = (".pdf", ".jpg", ".jpeg", ".png")

LETTERS = {               # kind: (title, who can issue it)
    "employment": ("Employment letter", "self"),
    "salary": ("Salary certificate", "self"),
    "experience": ("Experience letter", "hr"),
    "relieving": ("Relieving letter", "hr"),
}


def _date(value, field):
    try:
        return date.fromisoformat(str(value).strip())
    except (ValueError, AttributeError):
        raise ValidationError("Use a date like 2027-01-15.", field)


# ===================================================================== checklists

def start(conn, user, employee_id, kind: str, anchor: date | None = None) -> int:
    """Create the checklist. anchor is the joining date or the last working day."""
    if kind not in ("onboarding", "offboarding"):
        raise ValidationError("Pick onboarding or offboarding.")
    emp = employees.get(conn, employee_id)
    if not emp:
        raise NotFound("No employee with that id.")
    if user is not None and not is_hr(user):
        raise PermissionDenied("Only HR can start a checklist.")
    steps = ONBOARDING if kind == "onboarding" else OFFBOARDING
    if anchor is None:
        anchor = date.fromisoformat(emp["join_date"]) if kind == "onboarding" else None
    if anchor is None:
        raise ValidationError("Pick the last working day.", "last_day")
    made = 0
    for pos, (step, owner, offset) in enumerate(steps):
        cur = conn.execute(
            "INSERT OR IGNORE INTO checklist_items (employee_id, kind, step, owner, due_on, position) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (employee_id, kind, step, owner, (anchor + timedelta(days=offset)).isoformat(), pos))
        made += cur.rowcount
    conn.commit()
    return made


def _can_tick(user, emp, owner) -> bool:
    if is_hr(user):
        return True
    if owner == "manager":
        return manages(user, emp)
    if owner == "employee":
        return user["id"] == emp["id"]
    return False


def items(conn, user, employee_id, kind: str):
    emp = employees.get(conn, employee_id)
    if not emp:
        raise NotFound("No employee with that id.")
    if not (is_hr(user) or user["id"] == emp["id"] or manages(user, emp)):
        raise PermissionDenied("Only HR, their manager or the person can see this list.")
    rows = conn.execute(
        "SELECT c.*, d.name AS done_by_name FROM checklist_items c LEFT JOIN employees d ON d.id = c.done_by "
        "WHERE c.employee_id = ? AND c.kind = ? ORDER BY c.due_on, c.position", (employee_id, kind)).fetchall()
    out = []
    for r in rows:
        x = dict(r)
        x["owner_label"] = OWNERS[r["owner"]]
        x["can_tick"] = _can_tick(user, emp, r["owner"])
        out.append(x)
    return out


def toggle(conn, user, item_id, today: date, note: str = "") -> bool:
    r = conn.execute("SELECT * FROM checklist_items WHERE id = ?", (item_id,)).fetchone()
    if not r:
        raise NotFound("No such step.")
    emp = employees.get(conn, r["employee_id"])
    if not _can_tick(user, emp, r["owner"]):
        raise PermissionDenied(f"{OWNERS[r['owner']]} ticks this step.")
    if r["done_at"]:
        conn.execute("UPDATE checklist_items SET done_at = NULL, done_by = NULL, note = NULL WHERE id = ?", (item_id,))
        conn.commit()
        return False
    if r["step"] == ASSET_STEP:
        left = conn.execute("SELECT tag FROM assets WHERE assigned_to = ? AND status = 'assigned'",
                            (emp["id"],)).fetchall()
        if left:
            raise ValidationError(f"{emp['name']} still has {', '.join(a['tag'] for a in left)}. "
                                  "Take them back on the Assets page first.")
    if r["step"] == LETTER_STEP:
        open_steps = conn.execute(
            "SELECT COUNT(*) FROM checklist_items WHERE employee_id = ? AND kind = 'offboarding' "
            "AND done_at IS NULL AND id != ?", (emp["id"], item_id)).fetchone()[0]
        if open_steps:
            raise ValidationError(f"Finish the other {open_steps} exit steps first.")
    conn.execute("UPDATE checklist_items SET done_at = ?, done_by = ?, note = ? WHERE id = ?",
                 (today.isoformat(), user["id"], (note or "").strip()[:300] or None, item_id))
    conn.commit()
    return True


def progress(conn, employee_id, kind):
    r = conn.execute("SELECT COUNT(*) AS n, SUM(done_at IS NOT NULL) AS done FROM checklist_items "
                     "WHERE employee_id = ? AND kind = ?", (employee_id, kind)).fetchone()
    return {"total": r["n"] or 0, "done": r["done"] or 0}


def board(conn, user, kind: str, today: date):
    """Everyone with an open list of this kind that the user can see, with progress and what's late."""
    if not (is_hr(user) or user["role"] == "manager"):
        from . import access
        if not access.has(conn, user, "view_team"):
            raise PermissionDenied("Only HR and managers see this board.")
    rows = conn.execute(
        "SELECT e.id, e.name, e.designation, e.department, e.join_date, e.manager_id, e.role, e.is_active, "
        "COUNT(c.id) AS total, SUM(c.done_at IS NOT NULL) AS done, "
        "SUM(c.done_at IS NULL AND c.due_on < ?) AS late, MIN(CASE WHEN c.done_at IS NULL THEN c.due_on END) AS next_due, "
        "MAX(c.due_on) AS last_due "
        "FROM checklist_items c JOIN employees e ON e.id = c.employee_id WHERE c.kind = ? "
        "GROUP BY e.id ORDER BY (SUM(c.done_at IS NOT NULL) = COUNT(c.id)), next_due",
        (today.isoformat(), kind)).fetchall()
    out = []
    for r in rows:
        if not (is_hr(user) or manages(user, r)):
            continue
        x = dict(r)
        x["done"] = x["done"] or 0
        x["late"] = x["late"] or 0
        x["mine"] = conn.execute(
            "SELECT COUNT(*) FROM checklist_items WHERE employee_id = ? AND kind = ? AND done_at IS NULL AND owner IN ({})"
            .format(",".join("?" * len(_my_owners(user)))), (r["id"], kind, *_my_owners(user))).fetchone()[0]
        lwd = conn.execute("SELECT last_working_day FROM resignations WHERE employee_id = ? AND status = 'accepted' "
                           "ORDER BY id DESC LIMIT 1", (r["id"],)).fetchone()
        x["last_day"] = lwd[0] if lwd else None
        out.append(x)
    return out


def _my_owners(user):
    return ("hr", "it") if is_hr(user) else ("manager",)


def my_open(conn, user):
    """Steps the user themselves has to do on their own lists."""
    return conn.execute("SELECT * FROM checklist_items WHERE employee_id = ? AND owner = 'employee' AND done_at IS NULL "
                        "ORDER BY due_on", (user["id"],)).fetchall()


# ===================================================================== documents

def _doc_dir(conn) -> Path:
    db_file = conn.execute("PRAGMA database_list").fetchone()[2]
    d = Path(db_file).parent / "documents"
    d.mkdir(parents=True, exist_ok=True)
    return d


def upload(conn, user, employee_id, kind: str, upload_file) -> int:
    emp = employees.get(conn, employee_id)
    if not emp:
        raise NotFound("No employee with that id.")
    if not (is_hr(user) or user["id"] == emp["id"]):
        raise PermissionDenied("You can only upload your own documents.")
    if kind not in DOC_KINDS:
        raise ValidationError("Pick what this document is.", "kind")
    if not upload_file or not upload_file[1]:
        raise ValidationError("Choose a file to upload.", "file")
    name, data = upload_file
    suffix = Path(name or "").suffix.lower()
    if suffix not in DOC_SUFFIXES:
        raise ValidationError("Upload a PDF, JPG or PNG.", "file")
    if len(data) > 3 * 1024 * 1024:
        raise ValidationError("The file must be under 3 MB.", "file")
    from .security import check_file
    check_file(suffix, data, "file")
    stored = f"{secrets.token_hex(12)}{suffix}"
    (_doc_dir(conn) / stored).write_bytes(data)
    status = "verified" if is_hr(user) else "submitted"
    cur = conn.execute(
        "INSERT INTO employee_documents (employee_id, kind, original_name, stored, uploaded_by, status, checked_by, checked_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (employee_id, kind, Path(name).name[:120], stored, user["id"], status,
         user["id"] if status == "verified" else None, date.today().isoformat() if status == "verified" else None))
    conn.commit()
    return cur.lastrowid


def documents(conn, user, employee_id=None, status=""):
    if employee_id is None and not is_hr(user):
        raise PermissionDenied("Only HR sees everyone's documents.")
    if employee_id is not None:
        emp = employees.get(conn, employee_id)
        if not emp or not (is_hr(user) or user["id"] == emp["id"]):
            raise PermissionDenied("Only HR and the person see these documents.")
    sql = ("SELECT d.*, e.name AS employee_name, c.name AS checked_by_name FROM employee_documents d "
           "JOIN employees e ON e.id = d.employee_id LEFT JOIN employees c ON c.id = d.checked_by WHERE 1 = 1")
    args = []
    if employee_id is not None:
        sql += " AND d.employee_id = ?"
        args.append(employee_id)
    if status:
        sql += " AND d.status = ?"
        args.append(status)
    return conn.execute(sql + " ORDER BY d.uploaded_at DESC, d.id DESC", args).fetchall()


def check(conn, user, doc_id, ok: bool, note: str = "") -> None:
    if not is_hr(user):
        raise PermissionDenied("Only HR checks documents.")
    d = conn.execute("SELECT * FROM employee_documents WHERE id = ?", (doc_id,)).fetchone()
    if not d:
        raise NotFound("No such document.")
    if not ok and not (note or "").strip():
        raise ValidationError("Say what's wrong, so they can upload it again.", "note")
    conn.execute("UPDATE employee_documents SET status = ?, checked_by = ?, checked_at = ?, note = ? WHERE id = ?",
                 ("verified" if ok else "rejected", user["id"], date.today().isoformat(), (note or "").strip()[:300], doc_id))
    conn.commit()


def document_path(conn, user, doc_id) -> tuple[Path, str]:
    d = conn.execute("SELECT * FROM employee_documents WHERE id = ?", (doc_id,)).fetchone()
    if not d:
        raise NotFound("No such document.")
    if not (is_hr(user) or user["id"] == d["employee_id"]):
        raise PermissionDenied("Only HR and the person can open this document.")
    p = _doc_dir(conn) / d["stored"]
    if not p.exists():
        raise NotFound("The file is missing.")
    return p, d["original_name"]


def pending_documents(conn, user) -> int:
    if not is_hr(user):
        return 0
    return conn.execute("SELECT COUNT(*) FROM employee_documents WHERE status = 'submitted'").fetchone()[0]


# ===================================================================== letters

def _facts(conn, emp, today):
    manager = employees.get(conn, emp["manager_id"]) if emp["manager_id"] else None
    res = conn.execute("SELECT last_working_day FROM resignations WHERE employee_id = ? AND status = 'accepted' "
                       "ORDER BY id DESC LIMIT 1", (emp["id"],)).fetchone()
    ctc = emp["annual_ctc"] if "annual_ctc" in emp.keys() else None
    return {"name": emp["name"], "emp_code": emp["emp_code"], "designation": emp["designation"] or "Team member",
            "department": emp["department"] or "", "join_date": emp["join_date"],
            "manager": manager["name"] if manager else "", "annual_ctc": ctc,
            "monthly_gross": round(ctc / 12) if ctc else None,
            "last_day": res[0] if res else (emp["deactivated_at"] or "")[:10] or None,
            "issued_on": today.isoformat()}


def _long(iso):
    if not iso:
        return ""
    d = date.fromisoformat(iso[:10])
    return f"{d.day} {d.strftime('%B %Y')}"


def issue(conn, user, employee_id, kind: str, today: date, purpose: str = "") -> int:
    if kind not in LETTERS:
        raise ValidationError("Pick a letter.", "kind")
    emp = employees.get(conn, employee_id)
    if not emp:
        raise NotFound("No employee with that id.")
    title, who = LETTERS[kind]
    if who == "self" and not (is_hr(user) or user["id"] == emp["id"]):
        raise PermissionDenied("You can only make this letter for yourself.")
    if who == "hr" and not is_hr(user):
        raise PermissionDenied(f"Only HR issues the {title.lower()}.")
    facts = _facts(conn, emp, today)
    if kind == "salary" and not facts["annual_ctc"]:
        raise ValidationError("No salary is set yet, so a salary certificate can't be made. Ask HR.")
    if kind in ("experience", "relieving"):
        if not facts["last_day"]:
            raise ValidationError(f"{emp['name']} has no accepted resignation or exit date yet.")
        if date.fromisoformat(facts["last_day"]) > today:
            raise ValidationError(f"This letter is issued on or after the last working day, {facts['last_day']}.")
    if kind == "relieving":
        open_steps = conn.execute(
            "SELECT COUNT(*) FROM checklist_items WHERE employee_id = ? AND kind = 'offboarding' AND done_at IS NULL "
            "AND step != ?", (emp["id"], LETTER_STEP)).fetchone()[0]
        if open_steps:
            raise ValidationError(f"{open_steps} exit steps are still open. Finish them before relieving.")
    facts["purpose"] = (purpose or "").strip()[:120]
    if is_hr(user):
        facts["signatory"] = user["name"]
    else:
        hr = conn.execute("SELECT name FROM employees WHERE role = 'hr_admin' AND is_active = 1 ORDER BY id LIMIT 1").fetchone()
        facts["signatory"] = hr[0] if hr else "People team"
    for k in ("join_date", "last_day", "issued_on"):
        facts[k + "_long"] = _long(facts.get(k))
    n = conn.execute("SELECT COUNT(*) FROM letters").fetchone()[0] + 1
    ref = f"NW/HR/{today.year}/{kind[:3].upper()}/{n:04d}"
    cur = conn.execute("INSERT INTO letters (employee_id, kind, ref, issued_by, issued_on, facts) VALUES (?, ?, ?, ?, ?, ?)",
                       (emp["id"], kind, ref, user["id"], today.isoformat(), json.dumps(facts)))
    conn.commit()
    return cur.lastrowid


def letters(conn, user, employee_id=None):
    if employee_id is None and not is_hr(user):
        employee_id = user["id"]
    if employee_id is not None and not (is_hr(user) or user["id"] == employee_id):
        raise PermissionDenied("Only HR and the person see these letters.")
    sql = ("SELECT l.*, e.name AS employee_name, i.name AS issued_by_name FROM letters l JOIN employees e ON e.id = l.employee_id "
           "LEFT JOIN employees i ON i.id = l.issued_by")
    args = []
    if employee_id is not None:
        sql += " WHERE l.employee_id = ?"
        args.append(employee_id)
    return conn.execute(sql + " ORDER BY l.id DESC LIMIT 100", args).fetchall()


def letter(conn, user, lid):
    r = conn.execute("SELECT l.*, i.name AS issued_by_name FROM letters l LEFT JOIN employees i ON i.id = l.issued_by "
                     "WHERE l.id = ?", (lid,)).fetchone()
    if not r:
        raise NotFound("No such letter.")
    if not (is_hr(user) or user["id"] == r["employee_id"]):
        raise PermissionDenied("Only HR and the person can open this letter.")
    x = dict(r)
    x["facts"] = json.loads(r["facts"])
    x["title"] = LETTERS[r["kind"]][0]
    return x
