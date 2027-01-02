"""3D moments: the server notes one after an action, and the next page plays it once (moments3d.js).

sent          a request goes out (leave, fix a day, comp off, expense, ticket, self review)
wfh_sent      a work from home request goes out
approved      someone approves a request, or one of yours was approved since you last looked
wfh_approved  the same, for work from home
wish          birthday or work anniversary wishes sent
goal          a goal is marked done
"""
from datetime import datetime, timezone

from flask import session

KINDS = ("sent", "wfh_sent", "approved", "wfh_approved", "wish", "goal")


def moment(kind: str, label: str = "") -> None:
    if kind in KINDS:
        session["moment"] = kind
        session["moment_label"] = (label or "")[:80]


# (table, status column, when decided, words for the moment)
YOURS = (
    ("leave_requests", "status", "decided_at", "approved", "Your leave was approved"),
    ("wfh_requests", "status", "decided_at", "wfh_approved", "Your work from home was approved"),
    ("regularisations", "request_status", "decided_at", "approved", "Your attendance fix was approved"),
    ("comp_offs", "status", "decided_at", "approved", "Your comp off was approved"),
    ("expense_claims", "status", "decided_at", "approved", "Your expense claim was approved"),
)


def take(conn, user):
    """(kind, label) to play on this page, or None. Also notices your own requests approved since your
    last visit (by someone else), so you see the moment when the good news arrives."""
    m = session.pop("moment", None)
    label = session.pop("moment_label", "")
    if m or user is None:
        return (m, label) if m else None
    last = session.get("approved_seen")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    session["approved_seen"] = now
    if last is None:
        return None
    for table, col, when, kind, words in YOURS:
        try:
            hit = conn.execute(f"SELECT 1 FROM {table} WHERE employee_id = ? AND {col} = 'approved' AND {when} > ? "
                               f"AND (decided_by IS NULL OR decided_by != ?) LIMIT 1", (user["id"], last, user["id"])).fetchone()
        except Exception:  # noqa: BLE001  an old database without a column never breaks a page
            hit = None
        if hit:
            return kind, words
    return None
