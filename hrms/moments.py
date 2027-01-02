"""3D moments: the server notes one after an action, and the next page plays it once (moments3d.js).

sent          a request goes out (leave, fix a day, comp off, expense, ticket, self review)
wfh_sent      a work from home request goes out
approved      you approve someone's request
news          one of your requests was approved: the plane flies in carrying a note that says so
wfh_approved  the same, for work from home
wish          birthday or work anniversary wishes sent
goal          a goal is marked done
"""
from datetime import datetime, timedelta, timezone

from flask import session

KINDS = ("sent", "wfh_sent", "approved", "wfh_approved", "rejected", "wish", "goal", "news", "news_no")


def moment(kind: str, label: str = "") -> None:
    if kind in KINDS:
        session["moment"] = kind
        session["moment_label"] = (label or "")[:80]


def leave_words(conn, rid, what: str) -> str:
    """'Leave approved', 'Leave without pay approved', 'Sick leave not approved' and so on."""
    from .leave_rules import LABELS
    row = conn.execute("SELECT leave_type FROM leave_requests WHERE id = ?", (rid,)).fetchone()
    t = row["leave_type"] if row else ""
    name = {"casual": "Casual leave", "sick": "Sick leave", "lop": "Leave without pay"}.get(t) or \
        (f"{LABELS[t]} leave" if t in LABELS else "Leave")
    return f"{name} {what}"


# (table, status column, value that counts, when it changed, who decided, key in moment_seen, words)
YOURS = (
    ("leave_requests", "status", "approved", "decided_at", "decided_by", "leave", "approved"),
    ("leave_requests", "status", "rejected", "decided_at", "decided_by", "leave", "not approved"),
    ("wfh_requests", "status", "approved", "decided_at", "decided_by", "wfh", "Work from home approved"),
    ("wfh_requests", "status", "rejected", "decided_at", "decided_by", "wfh", "Work from home not approved"),
    ("regularisations", "request_status", "approved", "decided_at", "decided_by", "fix", "Attendance fix approved"),
    ("regularisations", "request_status", "rejected", "decided_at", "decided_by", "fix", "Attendance fix not approved"),
    ("comp_offs", "status", "approved", "decided_at", "decided_by", "comp_off", "Comp off approved"),
    ("comp_offs", "status", "rejected", "decided_at", "decided_by", "comp_off", "Comp off not approved"),
    ("expense_claims", "status", "approved", "decided_at", "decided_by", "claim", "Expense claim approved"),
    ("expense_claims", "status", "rejected", "decided_at", "decided_by", "claim", "Expense claim not approved"),
    ("resignations", "status", "accepted", "decided_at", "decided_by", "resignation", "Resignation accepted"),
    ("resignations", "status", "rejected", "decided_at", "decided_by", "resignation", "Resignation not accepted"),
    ("tickets", "status", "resolved", "updated_at", None, "ticket", "Ticket resolved"),
)
NEWS_DAYS = 30          # approvals older than this aren't news any more


def take(conn, user):
    """(kind, label) to play on this page, or None.

    An action on this page (sending, approving) plays its own moment. Otherwise, the first page someone
    opens after one of their requests was approved by someone else plays the paper plane carrying a note
    that says what was approved. Each approval is shown once, remembered in the database, so it survives
    logging out and in again."""
    m = session.pop("moment", None)
    label = session.pop("moment_label", "")
    if m or user is None:
        return (m, label) if m else None
    since = (datetime.now(timezone.utc) - timedelta(days=NEWS_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    fresh = []
    for table, col, value, when, by, key, words in YOURS:
        who = f"AND (r.{by} IS NULL OR r.{by} != ?)" if by else ""
        args = [user["id"], value, since] + ([user["id"]] if by else []) + [user["id"], key]
        try:
            rows = conn.execute(
                f"""SELECT r.id FROM {table} r WHERE r.employee_id = ? AND r.{col} = ? AND r.{when} > ? {who}
                    AND NOT EXISTS (SELECT 1 FROM moment_seen s WHERE s.employee_id = ? AND s.kind = ? AND s.ref_id = r.id)
                    ORDER BY r.{when} DESC""", args).fetchall()
        except Exception:  # noqa: BLE001  an old database without a column never breaks a page
            rows = []
        for r in rows:
            text = leave_words(conn, r["id"], words) if table == "leave_requests" else words
            fresh.append((key, r["id"], text, value != "rejected"))
    if not fresh:
        return None
    conn.executemany("INSERT OR IGNORE INTO moment_seen (employee_id, kind, ref_id) VALUES (?, ?, ?)",
                     [(user["id"], k, rid) for k, rid, _, _ in fresh])
    conn.commit()
    good = [f for f in fresh if f[3]]
    if len(fresh) == 1:
        return ("news" if fresh[0][3] else "news_no"), fresh[0][2]
    if good and len(good) == len(fresh):
        return "news", f"{len(fresh)} requests approved"
    if good:
        return "news", f"{len(good)} approved, {len(fresh) - len(good)} not approved"
    return "news_no", f"{len(fresh)} requests not approved"
