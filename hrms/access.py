"""Who may do what, beyond the three fixed roles.

* Each role has a set of permissions. HR can change which permissions the Manager and Employee
  roles have. The HR admin role always has everything, so nobody can lock HR out.
* HR can give a person an extra permission, or take one away from them, for their team or for
  the whole company.
* A manager can pass on (delegate) a permission they hold to someone in their team, for example
  approvals while they are on holiday. It covers only the manager's own team, never more than the
  manager has, and can have an end date. The manager or HR can take it back.
* "Team" means the whole reporting line below someone: direct reports and their reports too.
* Every change is written to permission_log with who made it and why.

Pages and the JSON API both go through permissions.py, which asks this module.
"""
from __future__ import annotations

from datetime import date

from .errors import NotFound, PermissionDenied, ValidationError

HR, MANAGER, EMPLOYEE = "hr_admin", "manager", "employee"

# name: (what it lets someone do, can a manager pass it on, roles that have it by default)
PERMS = {
    "view_team": ("See their team's profiles, attendance and leave", True, {MANAGER}),
    "approve_requests": ("Approve leave, work from home, attendance fixes and comp off for their team", True, {MANAGER}),
    "edit_attendance": ("Mark and edit their team's attendance", True, {MANAGER}),
    "view_register": ("See and download their team's attendance register", True, {MANAGER}),
    "adjust_leave": ("Add or take away leave days", False, set()),
    "manage_holidays": ("Change the holiday list", False, set()),
    "view_salaries": ("See salaries and payslips of the people in scope", False, set()),
    "view_finance": ("See the finance books: accounts, ledger, receipts, budgets and reports", False, set()),
    "post_finance": ("Record income and expenses and issue receipts (accountant)", False, set()),
    "approve_finance": ("Approve finance entries, set budgets and open accounts (finance manager)", False, set()),
    "run_payroll": ("Run the monthly payroll and post it to the books", False, set()),
}
ORDER = list(PERMS)


def _cache():
    try:
        from flask import g, has_request_context
        if has_request_context():
            if "access_cache" not in g:
                g.access_cache = {}
            return g.access_cache
    except Exception:  # noqa: BLE001
        pass
    return None


def db():
    """The request's connection when there is one; None outside a request (pure role rules then)."""
    try:
        from flask import has_app_context
        if has_app_context():
            from .db import get_db
            return get_db()
    except Exception:  # noqa: BLE001
        pass
    return None


def _today() -> date:
    from .config import today
    return today()


# ----------------------------------------------------------------------------- reading

def role_perms(conn, role: str) -> set[str]:
    if role == HR:
        return set(PERMS)
    rows = conn.execute("SELECT perm, allowed FROM role_permissions WHERE role = ?", (role,)).fetchall()
    have = {p for p, (_, _, roles) in PERMS.items() if role in roles}
    for r in rows:
        if r["perm"] in PERMS:
            (have.add if r["allowed"] else have.discard)(r["perm"])
    return have


def grants_for(conn, employee_id: int) -> list:
    """Active personal grants and removals for someone (not expired, not revoked)."""
    t = _today().isoformat()
    return conn.execute("""SELECT g.*, b.name AS granted_by_name FROM permission_grants g
                           LEFT JOIN employees b ON b.id = g.granted_by
                           WHERE g.employee_id = ? AND g.revoked_at IS NULL AND (g.ends_on IS NULL OR g.ends_on >= ?)
                           ORDER BY g.id""", (employee_id, t)).fetchall()


def has(conn, user, perm: str) -> bool:
    if user["role"] == HR:
        return True
    gs = [g for g in grants_for(conn, user["id"]) if g["perm"] == perm]
    if any(g["effect"] == "deny" for g in gs):
        return False
    if any(g["effect"] == "grant" for g in gs):
        return True
    return perm in role_perms(conn, user["role"])


def tree(conn, uid: int) -> set[int]:
    """Everyone below uid in the reporting line (not uid)."""
    cache = _cache()
    key = ("tree", uid)
    if cache is not None and key in cache:
        return cache[key]
    below, frontier = set(), [uid]
    while frontier:
        rows = conn.execute(f"SELECT id FROM employees WHERE manager_id IN ({','.join('?' * len(frontier))})",
                            frontier).fetchall()
        frontier = [r["id"] for r in rows if r["id"] not in below and r["id"] != uid]
        below.update(frontier)
    if cache is not None:
        cache[key] = below
    return below


def reach(conn, user, perm: str) -> set[int] | None:
    """The people `user` may act on with `perm`. None means everyone."""
    if user["role"] == HR:
        return None
    cache = _cache()
    key = ("reach", user["id"], perm)
    if cache is not None and key in cache:
        return cache[key]
    gs = [g for g in grants_for(conn, user["id"]) if g["perm"] == perm]
    out: set[int] | None = set()
    if any(g["effect"] == "deny" for g in gs):
        out = set()
    else:
        if any(g["effect"] == "grant" and g["scope"] == "all" for g in gs):
            out = None
        else:
            if perm in role_perms(conn, user["role"]) or any(g["effect"] == "grant" and g["scope"] == "team" and not g["on_behalf_of"] for g in gs):
                out |= tree(conn, user["id"])
            for g in gs:   # delegated by a manager: covers that manager's team
                if g["effect"] == "grant" and g["on_behalf_of"]:
                    out |= tree(conn, g["on_behalf_of"])
    if out is not None:
        out.discard(user["id"])
    if cache is not None:
        cache[key] = out
    return out


def covers(user, employee, perm: str, conn=None) -> bool:
    """True if user may act on employee with perm (HR checks live in permissions.py)."""
    conn = conn or db()
    if conn is None:   # no database at hand: the plain rule, a manager and their direct reports
        return (user["role"] in PERMS[perm][2] and employee["manager_id"] is not None
                and employee["manager_id"] == user["id"])
    r = reach(conn, user, perm)
    return r is None or employee["id"] in r


def team_filter(conn, user, perm: str, column: str = "e.id") -> tuple[str, list]:
    """SQL to keep only rows the user may act on: ('AND e.id IN (...)', args)."""
    r = reach(conn, user, perm)
    if r is None:
        return "", []
    if not r:
        return "AND 0", []
    ids = sorted(r)
    return f"AND {column} IN ({','.join('?' * len(ids))})", ids


# ----------------------------------------------------------------------------- changing

def _log(conn, actor, action, detail, target_id=None, role=None, perm=None, reason=""):
    conn.execute("""INSERT INTO permission_log (actor_id, action, target_id, role, perm, detail, reason)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""", (actor["id"], action, target_id, role, perm, detail, reason or None))


def _reason(data):
    reason = (data.get("reason") or "").strip()
    if len(reason) < 3:
        raise ValidationError("Say why, so the change makes sense later.", "reason")
    return reason[:300]


def set_role_perm(conn, user, role: str, perm: str, allowed: bool, reason: str) -> None:
    if user["role"] != HR:
        raise PermissionDenied("Only HR can change what a role can do.")
    if role not in (MANAGER, EMPLOYEE):
        raise ValidationError("HR admins always have every permission.", "role")
    if perm not in PERMS:
        raise ValidationError("Unknown permission.", "perm")
    reason = _reason({"reason": reason})
    conn.execute("""INSERT INTO role_permissions (role, perm, allowed) VALUES (?, ?, ?)
                    ON CONFLICT(role, perm) DO UPDATE SET allowed = excluded.allowed""", (role, perm, 1 if allowed else 0))
    _log(conn, user, "role_on" if allowed else "role_off", f"{'Gave' if allowed else 'Took'} {perm} {'to' if allowed else 'from'} {role}",
         role=role, perm=perm, reason=reason)
    conn.commit()


def grant(conn, user, employee_id: int, data: dict) -> int:
    """HR: any permission, scope team or all, grant or remove. Manager: delegate a permission they
    hold to someone in their team, covering the manager's own team only."""
    from . import employees
    emp = employees.get(conn, employee_id)
    perm = (data.get("perm") or "").strip()
    if perm not in PERMS:
        raise ValidationError("Pick a permission from the list.", "perm")
    effect = (data.get("effect") or "grant").strip()
    if effect not in ("grant", "deny"):
        raise ValidationError("Give or take away.", "effect")
    ends_on = (data.get("ends_on") or "").strip() or None
    if ends_on:
        try:
            if date.fromisoformat(ends_on) < _today():
                raise ValidationError("The end date has already passed.", "ends_on")
        except ValueError:
            raise ValidationError("Use a date like 2027-02-15.", "ends_on")
    reason = _reason(data)
    if emp["id"] == user["id"]:
        raise ValidationError("You can't change your own access.", "employee_id")
    if emp["role"] == HR:
        raise ValidationError("HR admins already have every permission.", "employee_id")
    if user["role"] == HR:
        scope = (data.get("scope") or "team").strip()
        if scope not in ("team", "all"):
            raise ValidationError("Scope is their team or the whole company.", "scope")
        on_behalf = None
    else:
        if effect != "grant":
            raise PermissionDenied("Only HR can take a permission away from someone.")
        if not PERMS[perm][1]:
            raise PermissionDenied("That permission can only be given by HR.")
        if not has(conn, user, perm):
            raise PermissionDenied("You can only pass on a permission you have yourself.")
        if emp["id"] not in tree(conn, user["id"]):
            raise PermissionDenied("You can only pass on access to someone in your team.")
        scope, on_behalf = "team", user["id"]
    cur = conn.execute("""INSERT INTO permission_grants (employee_id, perm, effect, scope, on_behalf_of, ends_on, reason, granted_by)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (emp["id"], perm, effect, scope, on_behalf, ends_on, reason, user["id"]))
    what = ("Delegated" if on_behalf else ("Gave" if effect == "grant" else "Took away")) + f" {perm}"
    _log(conn, user, "delegate" if on_behalf else effect, f"{what} ({'their own team' if on_behalf else scope}"
         f"{', until ' + ends_on if ends_on else ''})", target_id=emp["id"], perm=perm, reason=reason)
    conn.commit()
    return cur.lastrowid


def revoke(conn, user, grant_id: int, reason: str = "") -> None:
    row = conn.execute("SELECT * FROM permission_grants WHERE id = ?", (grant_id,)).fetchone()
    if not row or row["revoked_at"]:
        raise NotFound("No active access change with that id.")
    if not (user["role"] == HR or row["granted_by"] == user["id"]):
        raise PermissionDenied("Only HR or the person who gave it can take it back.")
    conn.execute("UPDATE permission_grants SET revoked_at = datetime('now'), revoked_by = ? WHERE id = ?", (user["id"], grant_id))
    _log(conn, user, "revoke", f"Took back {row['perm']}", target_id=row["employee_id"], perm=row["perm"],
         reason=(reason or "").strip()[:300] or "Taken back")
    conn.commit()


def matrix(conn) -> list[dict]:
    out = []
    for p in ORDER:
        desc, delegable, _ = PERMS[p]
        out.append({"perm": p, "desc": desc, "delegable": delegable,
                    "manager": p in role_perms(conn, MANAGER), "employee": p in role_perms(conn, EMPLOYEE)})
    return out


def log(conn, limit: int = 60) -> list:
    return conn.execute("""SELECT l.*, a.name AS actor_name, t.name AS target_name FROM permission_log l
                           LEFT JOIN employees a ON a.id = l.actor_id LEFT JOIN employees t ON t.id = l.target_id
                           ORDER BY l.id DESC LIMIT ?""", (limit,)).fetchall()


def all_grants(conn, user) -> list:
    """HR sees every active change; a manager sees the ones they gave."""
    t = _today().isoformat()
    sql = """SELECT g.*, e.name AS employee_name, b.name AS granted_by_name, o.name AS on_behalf_name
             FROM permission_grants g JOIN employees e ON e.id = g.employee_id
             LEFT JOIN employees b ON b.id = g.granted_by LEFT JOIN employees o ON o.id = g.on_behalf_of
             WHERE g.revoked_at IS NULL AND (g.ends_on IS NULL OR g.ends_on >= ?)"""
    args = [t]
    if user["role"] != HR:
        sql += " AND g.granted_by = ?"
        args.append(user["id"])
    return conn.execute(sql + " ORDER BY g.id DESC", args).fetchall()


def my_access(conn, user) -> dict:
    """What the signed in person can do, and why, for the access page."""
    rows = []
    for p in ORDER:
        r = reach(conn, user, p)
        rows.append({"perm": p, "desc": PERMS[p][0], "has": has(conn, user, p),
                     "scope": "Everyone" if r is None else (f"{len(r)} people" if r else "Nobody")})
    return {"rows": rows, "grants": grants_for(conn, user["id"])}
