"""Little 3D moments: the server notes one after an action, and the next page plays it once.

sent     a request goes out (leave, work from home, fix a day, expense, self review)
approved someone approves a request, or your own request was approved since you last looked
wish     birthday or work anniversary wishes sent
goal     a goal is marked done
"""
from datetime import datetime, timezone

from flask import session

KINDS = ("sent", "approved", "wish", "goal")


def moment(kind: str) -> None:
    if kind in KINDS:
        session["moment"] = kind


def take(conn, user) -> str | None:
    """The moment to play on this page, if any. Also notices your own requests approved since your
    last visit, so you see the moment when the good news arrives."""
    m = session.pop("moment", None)
    if m or user is None:
        return m
    last = session.get("approved_seen")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    if last is None:
        session["approved_seen"] = now
        return None
    hit = conn.execute(
        "SELECT 1 FROM leave_requests WHERE employee_id = ? AND status = 'approved' AND decided_at > ? "
        "UNION SELECT 1 FROM wfh_requests WHERE employee_id = ? AND status = 'approved' AND decided_at > ? LIMIT 1",
        (user["id"], last, user["id"], last)).fetchone()
    session["approved_seen"] = now
    return "approved" if hit else None
