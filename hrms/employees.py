"""Employee records: add, edit, deactivate, search, assign a manager."""
import re
import sqlite3
from datetime import date

from werkzeug.security import generate_password_hash

from .errors import NotFound, PermissionDenied, ValidationError
from .permissions import EMPLOYEE, HR, MANAGER, is_hr, require_hr, require_view_employee

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[0-9+\-() ]{7,20}$")
ROLES = (HR, MANAGER, EMPLOYEE)
EDITABLE_BY_HR = ("name", "email", "phone", "department", "designation", "role",
                  "manager_id", "join_date", "emp_code")
EDITABLE_BY_SELF = ("phone",)


def get(conn, employee_id) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM employees WHERE id = ?", (employee_id,)).fetchone()
    if not row:
        raise NotFound("No employee with that id.")
    return row


def get_for(conn, user, employee_id) -> sqlite3.Row:
    emp = get(conn, employee_id)
    require_view_employee(user, emp)
    return emp


PRIVATE_FIELDS = ("annual_ctc", "birth_date")   # salary and date of birth: the person and HR only


def public(row, viewer=None) -> dict:
    """Employee as a dict, without the password hash. Salary and date of birth are left out
    unless the viewer is HR or the person themselves (a manager doesn't get their team's pay)."""
    d = {k: row[k] for k in row.keys() if k != "password_hash"}
    d["is_active"] = bool(d["is_active"])
    from .permissions import manages
    if viewer is None or not (is_hr(viewer) or viewer["id"] == row["id"] or manages(viewer, row, "view_salaries")):
        for k in PRIVATE_FIELDS:
            d.pop(k, None)
    return d


def search(conn, user, q: str = "", status: str = "active", department: str = "") -> list:
    """HR sees everyone, a manager sees their team (and themselves), an employee sees themselves."""
    sql = ["SELECT e.*, m.name AS manager_name FROM employees e LEFT JOIN employees m ON m.id = e.manager_id WHERE 1=1"]
    args: list = []
    if not is_hr(user):
        from . import access
        conn_ = conn
        ids = set()
        for perm in ("view_team", "approve_requests", "edit_attendance"):
            r = access.reach(conn_, user, perm)
            ids = None if (r is None or ids is None) else ids | r
        if ids is None:
            pass
        else:
            ids.add(user["id"])
            sql.append(f"AND e.id IN ({','.join('?' * len(ids))})")
            args += sorted(ids)
    if status == "active":
        sql.append("AND e.is_active = 1")
    elif status == "inactive":
        sql.append("AND e.is_active = 0")
    if q:
        like = f"%{q.strip()}%"
        sql.append("AND (e.name LIKE ? OR e.email LIKE ? OR e.emp_code LIKE ? OR e.department LIKE ? OR e.designation LIKE ?)")
        args += [like] * 5
    if department:
        sql.append("AND e.department = ?")
        args.append(department)
    sql.append("ORDER BY e.name COLLATE NOCASE")
    return conn.execute(" ".join(sql), args).fetchall()


def departments(conn) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT department FROM employees WHERE department IS NOT NULL AND department != '' ORDER BY 1")]


def possible_managers(conn) -> list:
    return conn.execute(
        "SELECT id, name, emp_code, role FROM employees WHERE is_active = 1 AND role IN ('manager', 'hr_admin') ORDER BY name"
    ).fetchall()


def _clean(data: dict, fields) -> dict:
    out = {}
    for f in fields:
        if f in data:
            v = data[f]
            out[f] = v.strip() if isinstance(v, str) else v
    return out


def _validate(conn, values: dict, employee_id: int | None = None) -> dict:
    v = dict(values)
    if "name" in v and not v["name"]:
        raise ValidationError("Name is required.", "name")
    if "email" in v:
        if not v["email"]:
            raise ValidationError("Email is required.", "email")
        if not EMAIL_RE.match(v["email"]):
            raise ValidationError("That email doesn't look right, for example asha@northwind.test.", "email")
        clash = conn.execute("SELECT id FROM employees WHERE email = ? AND id != ?",
                             (v["email"], employee_id or -1)).fetchone()
        if clash:
            raise ValidationError("Another employee already uses this email.", "email")
    if "emp_code" in v:
        if not v["emp_code"]:
            raise ValidationError("Employee code is required.", "emp_code")
        clash = conn.execute("SELECT id FROM employees WHERE emp_code = ? AND id != ?",
                             (v["emp_code"], employee_id or -1)).fetchone()
        if clash:
            raise ValidationError("Another employee already has this employee code.", "emp_code")
    if v.get("phone"):
        if not PHONE_RE.match(v["phone"]):
            raise ValidationError("Phone can have digits, spaces, +, - and brackets (7 to 20 characters).", "phone")
    if "role" in v and v["role"] not in ROLES:
        raise ValidationError("Role must be HR admin, manager or employee.", "role")
    if "join_date" in v:
        try:
            date.fromisoformat(str(v["join_date"]))
        except ValueError:
            raise ValidationError("Joining date must be a date like 2026-07-15.", "join_date")
    if "manager_id" in v:
        mid = v["manager_id"]
        if mid in ("", None):
            v["manager_id"] = None
        else:
            try:
                mid = int(mid)
            except (TypeError, ValueError):
                raise ValidationError("Pick a manager from the list.", "manager_id")
            if employee_id is not None and mid == employee_id:
                raise ValidationError("Someone can't be their own manager.", "manager_id")
            mgr = conn.execute("SELECT * FROM employees WHERE id = ?", (mid,)).fetchone()
            if not mgr:
                raise ValidationError("That manager doesn't exist.", "manager_id")
            if not mgr["is_active"]:
                raise ValidationError("That manager has been deactivated.", "manager_id")
            if mgr["role"] not in (MANAGER, HR):
                raise ValidationError(
                    f"{mgr['name']} has the employee role. Make them a manager first.", "manager_id")
            # no loops: walk up from the new manager and make sure we never reach this employee
            seen, cur = set(), mgr
            while cur is not None and employee_id is not None:
                if cur["id"] == employee_id:
                    raise ValidationError("That would make a reporting loop.", "manager_id")
                if cur["id"] in seen or cur["manager_id"] is None:
                    break
                seen.add(cur["id"])
                cur = conn.execute("SELECT * FROM employees WHERE id = ?", (cur["manager_id"],)).fetchone()
            v["manager_id"] = mid
    return v


def create(conn, user, data: dict, default_password: str) -> int:
    require_hr(user, "add employees")
    v = _clean(data, EDITABLE_BY_HR)
    for f in ("name", "email", "join_date"):
        if not v.get(f):
            raise ValidationError(f"{f.replace('_', ' ').capitalize()} is required.", f)
    v.setdefault("role", EMPLOYEE)
    if not v.get("emp_code"):
        n = conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0] + 1
        while conn.execute("SELECT 1 FROM employees WHERE emp_code = ?", (f"NW{n:03d}",)).fetchone():
            n += 1
        v["emp_code"] = f"NW{n:03d}"
    v = _validate(conn, v)
    cols = list(v.keys()) + ["password_hash"]
    vals = list(v.values()) + [generate_password_hash(default_password)]
    cur = conn.execute(
        f"INSERT INTO employees ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})", vals)
    conn.commit()
    from . import lifecycle
    lifecycle.start(conn, None, cur.lastrowid, "onboarding")
    return cur.lastrowid


def update(conn, user, employee_id: int, data: dict) -> None:
    emp = get_for(conn, user, employee_id)
    if is_hr(user):
        v = _clean(data, EDITABLE_BY_HR)
    elif user["id"] == emp["id"]:
        extra = [k for k in data if k not in EDITABLE_BY_SELF and k not in ("csrf_token",)]
        if extra:
            raise PermissionDenied("You can only change your own phone number. Ask HR for other changes.")
        v = _clean(data, EDITABLE_BY_SELF)
    else:
        raise PermissionDenied("Only HR can edit someone else's record.")
    if not v:
        return
    if v.get("role") and v["role"] != emp["role"]:
        if emp["role"] in (MANAGER, HR) and v["role"] == EMPLOYEE:
            reports = conn.execute("SELECT COUNT(*) FROM employees WHERE manager_id = ? AND is_active = 1",
                                   (emp["id"],)).fetchone()[0]
            if reports:
                raise ValidationError(
                    f"{emp['name']} still manages {reports} people. Move them to another manager first.", "role")
        if emp["role"] == HR and v["role"] != HR:
            others = conn.execute("SELECT COUNT(*) FROM employees WHERE role = 'hr_admin' AND is_active = 1 AND id != ?",
                                  (emp["id"],)).fetchone()[0]
            if not others:
                raise ValidationError("There must be at least one active HR admin.", "role")
    v = _validate(conn, v, employee_id)
    sets = ", ".join(f"{k} = ?" for k in v)
    conn.execute(f"UPDATE employees SET {sets}, updated_at = datetime('now') WHERE id = ?",
                 list(v.values()) + [employee_id])
    conn.commit()


def deactivate(conn, user, employee_id: int) -> int:
    """Stop someone logging in. Their records stay. Returns pending requests cancelled."""
    require_hr(user, "deactivate employees")
    emp = get(conn, employee_id)
    if emp["id"] == user["id"]:
        raise ValidationError("You can't deactivate your own account.")
    if not emp["is_active"]:
        raise ValidationError(f"{emp['name']} is already deactivated.")
    reports = conn.execute("SELECT name FROM employees WHERE manager_id = ? AND is_active = 1",
                           (emp["id"],)).fetchall()
    if reports:
        names = ", ".join(r["name"] for r in reports[:3]) + (" and others" if len(reports) > 3 else "")
        raise ValidationError(f"{emp['name']} still manages {names}. Give them a new manager first.")
    if emp["role"] == HR:
        others = conn.execute("SELECT COUNT(*) FROM employees WHERE role = 'hr_admin' AND is_active = 1 AND id != ?",
                              (emp["id"],)).fetchone()[0]
        if not others:
            raise ValidationError("There must be at least one active HR admin.")
    cur = conn.execute(
        """UPDATE leave_requests SET status = 'cancelled', decided_by = ?, decided_at = datetime('now'),
           decision_note = 'Cancelled because the employee was deactivated'
           WHERE employee_id = ? AND status = 'pending'""", (user["id"], emp["id"]))
    note = "Cancelled because the employee was deactivated"
    conn.execute("UPDATE wfh_requests SET status = 'cancelled', decided_by = ?, decided_at = datetime('now') "
                 "WHERE employee_id = ? AND status = 'pending'", (user["id"], emp["id"]))
    conn.execute("UPDATE regularisations SET request_status = 'cancelled', decided_by = ?, decided_at = datetime('now'), "
                 "decision_note = ? WHERE employee_id = ? AND request_status = 'pending'", (user["id"], note, emp["id"]))
    conn.execute("UPDATE comp_offs SET status = 'cancelled' WHERE employee_id = ? AND status = 'pending'", (emp["id"],))
    conn.execute("UPDATE comp_offs SET use_status = 'cancelled' WHERE employee_id = ? AND use_status = 'pending'", (emp["id"],))
    conn.execute("UPDATE expense_claims SET status = 'cancelled', note = ? WHERE employee_id = ? AND status = 'pending'",
                 (note, emp["id"]))
    conn.execute("UPDATE employees SET is_active = 0, deactivated_at = datetime('now'), updated_at = datetime('now') WHERE id = ?",
                 (emp["id"],))
    conn.commit()
    return cur.rowcount


def reactivate(conn, user, employee_id: int) -> None:
    require_hr(user, "reactivate employees")
    emp = get(conn, employee_id)
    if emp["is_active"]:
        raise ValidationError(f"{emp['name']} is already active.")
    conn.execute("UPDATE employees SET is_active = 1, deactivated_at = NULL, updated_at = datetime('now') WHERE id = ?",
                 (emp["id"],))
    conn.commit()


def set_password(conn, user, employee_id: int, current: str, new: str) -> None:
    from werkzeug.security import check_password_hash
    if user["id"] != employee_id:
        raise PermissionDenied("You can only change your own password.")
    emp = get(conn, employee_id)
    if not check_password_hash(emp["password_hash"], current or ""):
        raise ValidationError("Your current password is wrong.", "current_password")
    if len(new or "") < 8:
        raise ValidationError("The new password needs at least 8 characters.", "new_password")
    conn.execute("UPDATE employees SET password_hash = ? WHERE id = ?", (generate_password_hash(new), employee_id))
    conn.commit()
