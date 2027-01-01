"""Who decides someone's requests, and what happens when nobody else can.

Every request (leave, work from home, attendance fix, comp off, expense claim, resignation) is decided by
anyone who covers the person with the approve permission: HR admins, their manager and the managers above,
and anyone a manager delegated approvals to. Nobody decides their own request.

One case has nobody: the only active HR admin, with no active manager above them. Their request would wait
forever, so it is approved automatically at the moment it is sent, with a note saying why. That is the only
way a request is ever decided with the owner's id on it, and the note makes it visible in every list.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date

from . import access
from .permissions import HR

AUTO_NOTE = ("Approved automatically: nobody else in the company can approve requests from the only HR admin. "
             "Add a second HR admin on Who sees what to change this.")
_auto_for: ContextVar[int | None] = ContextVar("auto_decide_for", default=None)


def auto_allowed(owner_id: int) -> bool:
    """True only inside auto_approve for this owner."""
    return _auto_for.get() == owner_id


@contextmanager
def _auto(owner_id: int):
    token = _auto_for.set(owner_id)
    try:
        yield
    finally:
        _auto_for.reset(token)


def deciders(conn, owner) -> list:
    """Active people, other than the owner, who may approve or reject the owner's requests."""
    oid = owner["id"]
    people = conn.execute("SELECT * FROM employees WHERE is_active = 1 AND id != ? ORDER BY name", (oid,)).fetchall()
    out = []
    for p in people:
        if p["role"] == HR:
            out.append(p)
            continue
        r = access.reach(conn, p, "approve_requests")
        if r is None or oid in r:
            out.append(p)
    return out


def on_leave(conn, emp_id: int, day: date) -> bool:
    return bool(conn.execute("""SELECT 1 FROM leave_requests WHERE employee_id = ? AND status = 'approved'
                                AND start_date <= ? AND end_date >= ?""", (emp_id, day.isoformat(), day.isoformat())).fetchone())


def route(conn, owner, today: date) -> dict:
    """Plain words on where this person's requests go."""
    people = deciders(conn, owner)
    if not people:
        return {"auto": True, "text": "Nobody else can approve your requests yet, so they're approved automatically "
                                      "and marked that way. Adding a second HR admin changes this.", "people": []}
    manager = next((p for p in people if p["id"] == owner["manager_id"]), None)
    mid = manager["id"] if manager else None
    hr = [p for p in people if p["role"] == HR and p["id"] != mid]
    others = [p for p in people if p["id"] != mid and p["role"] != HR]
    parts = []
    if manager:
        parts.append(f"{manager['name']} (your manager)" + (", on leave today" if on_leave(conn, manager["id"], today) else ""))
    elif owner["manager_id"]:
        gone = conn.execute("SELECT name, is_active FROM employees WHERE id = ?", (owner["manager_id"],)).fetchone()
        if gone and not gone["is_active"]:
            parts.append(f"your manager {gone['name']} is deactivated, so HR decides")
    for p in others[:3]:
        parts.append(p["name"] + (", on leave today" if on_leave(conn, p["id"], today) else ""))
    if hr:
        parts.append("HR (" + ", ".join(p["name"] for p in hr[:3]) + ")")
    elif manager and manager["role"] == HR:
        parts[0] = f"{manager['name']} (your manager, HR)"
    text = "Your requests go to " + "; ".join(parts) + "."
    if manager and on_leave(conn, manager["id"], today) and hr:
        text += " While your manager is away, HR can decide them."
    return {"auto": False, "text": text, "people": [p["name"] for p in people]}


def settle_if_stuck(conn, owner_id: int, kind: str, rid: int, part: str = "earn") -> bool:
    """Call right after a request is saved. Approves it automatically only when nobody else can decide it."""
    owner = conn.execute("SELECT * FROM employees WHERE id = ?", (owner_id,)).fetchone()
    if not owner or deciders(conn, owner):
        return False
    with _auto(owner_id):
        if kind == "leave":
            from . import leave
            leave.decide(conn, owner, rid, True, AUTO_NOTE)
        elif kind == "wfh":
            from . import workplace
            workplace.wfh_decide(conn, owner, rid, True)
        elif kind == "fix":
            from . import attendance
            attendance.regularise_decide(conn, owner, rid, True, AUTO_NOTE[:300])
        elif kind == "comp_off":
            from . import attendance
            attendance.comp_off_decide(conn, owner, rid, True, part)
        elif kind == "claim":
            from . import claims
            claims.decide(conn, owner, rid, True, AUTO_NOTE[:300])
        elif kind == "resignation":
            from . import workplace
            workplace.resignation_decide(conn, owner, rid, True, AUTO_NOTE)
        else:
            return False
    return True


def sent_line(conn, user, today: date, what: str) -> str:
    """The message after someone sends a request: where it went, or that it was approved automatically."""
    owner = conn.execute("SELECT * FROM employees WHERE id = ?", (user["id"],)).fetchone()
    r = route(conn, owner, today)
    if r["auto"]:
        return f"{what} approved automatically, because nobody else can approve requests from the only HR admin."
    return f"{what} sent. " + r["text"].replace("Your requests go to", "It's waiting with")
