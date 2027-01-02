"""Goals and performance reviews. Plain code, no AI.

HR opens a review cycle (for example "July to December 2026") with a date for self reviews and a
date for manager reviews. During a cycle each person keeps goals with a weight (all weights add up
to at most 100) and a progress figure. The person writes a self review, then their manager (or
anyone with approval access over them) writes theirs, then HR sets the final rating, with a note
whenever it differs from the manager's. Nobody rates themselves as the manager.
"""
from datetime import date

from . import employees
from .errors import NotFound, PermissionDenied, ValidationError
from .permissions import is_hr, manages

RATINGS = {1: "Needs a lot of work", 2: "Below expectations", 3: "Meets expectations",
           4: "Exceeds expectations", 5: "Outstanding"}
# the one or two words that fit under each number on the rating buttons; the full words are in the tooltip
RATING_SHORT = {1: "Needs work", 2: "Below", 3: "Meets", 4: "Exceeds", 5: "Top"}
GOAL_STATES = {"on_track": "On track", "at_risk": "At risk", "done": "Done", "dropped": "Dropped"}


def _date(value, field):
    try:
        return date.fromisoformat(str(value).strip())
    except (ValueError, AttributeError):
        raise ValidationError("Use a date like 2027-01-15.", field)


def _text(value, field, label, limit=1000, required=True):
    v = (value or "").strip()
    if required and not v:
        raise ValidationError(f"{label} is needed.", field)
    if len(v) > limit:
        raise ValidationError(f"{label} can be up to {limit} characters.", field)
    return v


def _rating(value, field="rating"):
    try:
        r = int(value)
    except (TypeError, ValueError):
        raise ValidationError("Pick a rating from 1 to 5.", field)
    if r not in RATINGS:
        raise ValidationError("Pick a rating from 1 to 5.", field)
    return r


# ===================================================================== cycles

def create_cycle(conn, user, data: dict) -> int:
    if not is_hr(user):
        raise PermissionDenied("Only HR opens a review cycle.")
    name = _text(data.get("name"), "name", "Name", 80)
    start, end = _date(data.get("period_start"), "period_start"), _date(data.get("period_end"), "period_end")
    self_due, mgr_due = _date(data.get("self_due"), "self_due"), _date(data.get("manager_due"), "manager_due")
    if end < start:
        raise ValidationError("The period ends before it starts.", "period_end")
    if mgr_due < self_due:
        raise ValidationError("Manager reviews are due after self reviews.", "manager_due")
    if conn.execute("SELECT 1 FROM review_cycles WHERE status = 'open'").fetchone():
        raise ValidationError("Close the open cycle before opening a new one.")
    cur = conn.execute("INSERT INTO review_cycles (name, period_start, period_end, self_due, manager_due, status, created_by) "
                       "VALUES (?, ?, ?, ?, ?, 'open', ?)",
                       (name, start.isoformat(), end.isoformat(), self_due.isoformat(), mgr_due.isoformat(), user["id"]))
    conn.commit()
    return cur.lastrowid


def close_cycle(conn, user, cycle_id) -> None:
    if not is_hr(user):
        raise PermissionDenied("Only HR closes a review cycle.")
    c = cycle(conn, cycle_id)
    left = conn.execute("SELECT COUNT(*) FROM employees e WHERE e.is_active = 1 AND e.join_date <= ? AND NOT EXISTS "
                        "(SELECT 1 FROM reviews r WHERE r.cycle_id = ? AND r.employee_id = e.id AND r.final_rating IS NOT NULL)",
                        (c["period_end"], cycle_id)).fetchone()[0]
    if left:
        raise ValidationError(f"{left} people still have no final rating.")
    conn.execute("UPDATE review_cycles SET status = 'closed' WHERE id = ?", (cycle_id,))
    conn.commit()


def cycle(conn, cycle_id):
    c = conn.execute("SELECT * FROM review_cycles WHERE id = ?", (cycle_id,)).fetchone()
    if not c:
        raise NotFound("No such review cycle.")
    return c


def current_cycle(conn):
    return conn.execute("SELECT * FROM review_cycles ORDER BY status = 'open' DESC, id DESC LIMIT 1").fetchone()


def cycles(conn):
    return conn.execute("SELECT * FROM review_cycles ORDER BY id DESC").fetchall()


# ===================================================================== goals

def _can_see(user, emp):
    return is_hr(user) or user["id"] == emp["id"] or manages(user, emp)


def _can_edit_goals(user, emp):
    return is_hr(user) or user["id"] == emp["id"] or manages(user, emp)


def goals(conn, user, employee_id, cycle_id):
    emp = employees.get(conn, employee_id)
    if not emp or not _can_see(user, emp):
        raise PermissionDenied("Only HR, their manager or the person can see these goals.")
    return conn.execute("SELECT g.*, c.name AS created_by_name FROM goals g LEFT JOIN employees c ON c.id = g.created_by "
                        "WHERE g.employee_id = ? AND g.cycle_id = ? ORDER BY g.id", (employee_id, cycle_id)).fetchall()


def _weight_used(conn, employee_id, cycle_id, skip=None):
    return conn.execute("SELECT COALESCE(SUM(weight), 0) FROM goals WHERE employee_id = ? AND cycle_id = ? "
                        "AND status != 'dropped' AND id != ?", (employee_id, cycle_id, skip or 0)).fetchone()[0]


def add_goal(conn, user, employee_id, cycle_id, data: dict) -> int:
    emp = employees.get(conn, employee_id)
    if not emp:
        raise NotFound("No employee with that id.")
    if not _can_edit_goals(user, emp):
        raise PermissionDenied("You can add goals for yourself and your team.")
    c = cycle(conn, cycle_id)
    if c["status"] != "open":
        raise ValidationError("This cycle is closed.")
    title = _text(data.get("title"), "title", "Goal", 160)
    detail = _text(data.get("detail"), "detail", "How it's measured", 600, required=False)
    try:
        weight = int(data.get("weight") or 0)
    except ValueError:
        raise ValidationError("Weight is a number from 5 to 100.", "weight")
    if not 5 <= weight <= 100:
        raise ValidationError("Weight is a number from 5 to 100.", "weight")
    used = _weight_used(conn, employee_id, cycle_id)
    if used + weight > 100:
        raise ValidationError(f"Goals can add up to 100. {used} is used, so this one can be {100 - used} at most.", "weight")
    cur = conn.execute("INSERT INTO goals (employee_id, cycle_id, title, detail, weight, progress, status, created_by) "
                       "VALUES (?, ?, ?, ?, ?, 0, 'on_track', ?)", (employee_id, cycle_id, title, detail, weight, user["id"]))
    conn.commit()
    return cur.lastrowid


def update_goal(conn, user, goal_id, data: dict) -> None:
    g = conn.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone()
    if not g:
        raise NotFound("No such goal.")
    emp = employees.get(conn, g["employee_id"])
    if not _can_edit_goals(user, emp):
        raise PermissionDenied("You can update goals for yourself and your team.")
    if cycle(conn, g["cycle_id"])["status"] != "open":
        raise ValidationError("This cycle is closed.")
    try:
        progress = int(data.get("progress", g["progress"]))
    except ValueError:
        raise ValidationError("Progress is a number from 0 to 100.", "progress")
    if not 0 <= progress <= 100:
        raise ValidationError("Progress is a number from 0 to 100.", "progress")
    status = data.get("status") or g["status"]
    if status not in GOAL_STATES:
        raise ValidationError("Pick a status.", "status")
    if status == "done":
        progress = 100
    conn.execute("UPDATE goals SET progress = ?, status = ?, updated_at = datetime('now') WHERE id = ?",
                 (progress, status, goal_id))
    conn.commit()


def goal_score(rows) -> float | None:
    live = [g for g in rows if g["status"] != "dropped"]
    total = sum(g["weight"] for g in live)
    if not total:
        return None
    return round(sum(g["weight"] * g["progress"] for g in live) / total)


# ===================================================================== reviews

def review(conn, user, employee_id, cycle_id):
    emp = employees.get(conn, employee_id)
    if not emp or not _can_see(user, emp):
        raise PermissionDenied("Only HR, their manager or the person can see this review.")
    r = conn.execute("SELECT r.*, m.name AS mgr_name, h.name AS hr_name FROM reviews r LEFT JOIN employees m ON m.id = r.mgr_by "
                     "LEFT JOIN employees h ON h.id = r.final_by WHERE r.cycle_id = ? AND r.employee_id = ?",
                     (cycle_id, employee_id)).fetchone()
    return dict(r) if r else {}


def _row(conn, employee_id, cycle_id):
    conn.execute("INSERT OR IGNORE INTO reviews (cycle_id, employee_id) VALUES (?, ?)", (cycle_id, employee_id))
    return conn.execute("SELECT * FROM reviews WHERE cycle_id = ? AND employee_id = ?", (cycle_id, employee_id)).fetchone()


def self_review(conn, user, cycle_id, data: dict, today: date) -> None:
    c = cycle(conn, cycle_id)
    if c["status"] != "open":
        raise ValidationError("This cycle is closed.")
    r = _row(conn, user["id"], cycle_id)
    if r["mgr_at"]:
        raise ValidationError("Your manager has already reviewed you, so your self review is locked.")
    conn.execute("UPDATE reviews SET self_rating = ?, self_note = ?, self_at = ? WHERE id = ?",
                 (_rating(data.get("rating")), _text(data.get("note"), "note", "What went well and what didn't", 2000),
                  today.isoformat(), r["id"]))
    conn.commit()


def manager_review(conn, user, employee_id, cycle_id, data: dict, today: date) -> None:
    emp = employees.get(conn, employee_id)
    if not emp:
        raise NotFound("No employee with that id.")
    if user["id"] == emp["id"]:
        raise PermissionDenied("You can't write your own manager review.")
    if not (is_hr(user) or manages(user, emp, "approve_requests")):
        raise PermissionDenied("Only their manager or HR writes this review.")
    c = cycle(conn, cycle_id)
    if c["status"] != "open":
        raise ValidationError("This cycle is closed.")
    r = _row(conn, employee_id, cycle_id)
    if not r["self_at"] and today.isoformat() <= c["self_due"]:
        raise ValidationError(f"Wait for {emp['name']}'s self review, or until {c['self_due']} when it's due.")
    if r["final_rating"]:
        raise ValidationError("HR has already set the final rating.")
    conn.execute("UPDATE reviews SET mgr_rating = ?, mgr_note = ?, mgr_by = ?, mgr_at = ? WHERE id = ?",
                 (_rating(data.get("rating")), _text(data.get("note"), "note", "Your review", 2000), user["id"],
                  today.isoformat(), r["id"]))
    conn.commit()


def finalise(conn, user, employee_id, cycle_id, data: dict, today: date) -> None:
    if not is_hr(user):
        raise PermissionDenied("Only HR sets the final rating.")
    emp = employees.get(conn, employee_id)
    if emp and emp["id"] == user["id"]:
        raise PermissionDenied("Someone else in HR sets your final rating.")
    r = _row(conn, employee_id, cycle_id)
    if not r["mgr_at"]:
        raise ValidationError("The manager review comes first.")
    final = _rating(data.get("rating"))
    note = (data.get("note") or "").strip()[:1000]
    if final != r["mgr_rating"] and not note:
        raise ValidationError("Say why the final rating is different from the manager's.", "note")
    conn.execute("UPDATE reviews SET final_rating = ?, final_note = ?, final_by = ?, final_at = ? WHERE id = ?",
                 (final, note, user["id"], today.isoformat(), r["id"]))
    conn.commit()


def team_status(conn, user, cycle_id):
    """One row per person the user can review (HR: everyone), with where their review stands."""
    c = cycle(conn, cycle_id)
    people = conn.execute("SELECT * FROM employees WHERE is_active = 1 AND join_date <= ? ORDER BY name",
                          (c["period_end"],)).fetchall()
    out = []
    for e in people:
        if e["id"] == user["id"] or not (is_hr(user) or manages(user, e, "approve_requests")):
            continue
        r = conn.execute("SELECT * FROM reviews WHERE cycle_id = ? AND employee_id = ?", (cycle_id, e["id"])).fetchone()
        gs = conn.execute("SELECT weight, progress, status FROM goals WHERE employee_id = ? AND cycle_id = ?",
                          (e["id"], cycle_id)).fetchall()
        stage = ("final" if r and r["final_rating"] else "manager" if r and r["mgr_at"] else
                 "self" if r and r["self_at"] else "none")
        out.append({"id": e["id"], "name": e["name"], "designation": e["designation"], "department": e["department"],
                    "stage": stage, "goals": len(gs), "score": goal_score(gs),
                    "self": r["self_rating"] if r else None, "mgr": r["mgr_rating"] if r else None,
                    "final": r["final_rating"] if r else None})
    return out


def distribution(conn, cycle_id):
    rows = conn.execute("SELECT final_rating AS r, COUNT(*) AS n FROM reviews WHERE cycle_id = ? AND final_rating IS NOT NULL "
                        "GROUP BY final_rating", (cycle_id,)).fetchall()
    got = {r["r"]: r["n"] for r in rows}
    return [{"rating": k, "label": v, "n": got.get(k, 0)} for k, v in RATINGS.items()]


def my_todo(conn, user):
    """What the user still has to do in the open cycle: their self review, and reviews of their team."""
    c = conn.execute("SELECT * FROM review_cycles WHERE status = 'open' ORDER BY id DESC LIMIT 1").fetchone()
    if not c:
        return None
    r = conn.execute("SELECT self_at FROM reviews WHERE cycle_id = ? AND employee_id = ?", (c["id"], user["id"])).fetchone()
    team = [t for t in team_status(conn, user, c["id"]) if t["stage"] in ("none", "self")] \
        if user["role"] != "employee" else []
    return {"cycle": c, "self_done": bool(r and r["self_at"]), "team_left": len(team)}
