"""JSON API. Same service functions and the same permission checks as the pages.

Log in with POST /api/login, then send the session cookie. POST/PATCH bodies must be
application/json (this is also what stops cross-site form posts).
"""
from functools import wraps

from flask import Blueprint, current_app, g, jsonify, request, session

from . import attendance, dashboard, employees, leave
from .auth import authenticate, start_session
from .config import today
from .db import get_db
from .errors import AppError, NotLoggedIn, ValidationError

bp = Blueprint("api", __name__)


@bp.errorhandler(AppError)
def _app_error(e: AppError):
    body = {"error": e.message}
    if e.field:
        body["field"] = e.field
    return jsonify(body), e.status


@bp.errorhandler(404)
def _nf(_e):
    return jsonify({"error": "Not found."}), 404


@bp.errorhandler(405)
def _na(_e):
    return jsonify({"error": "Method not allowed."}), 405


def api_login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            raise NotLoggedIn("Log in first (POST /api/login).")
        if request.method in ("POST", "PATCH", "PUT", "DELETE") and not request.is_json:
            raise ValidationError("Send the body as JSON (Content-Type: application/json).")
        return view(*args, **kwargs)
    return wrapped


def body() -> dict:
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValidationError("The JSON body must be an object.")
    return data


@bp.post("/login")
def login():
    if not request.is_json:
        raise ValidationError("Send the body as JSON (Content-Type: application/json).")
    data = body()
    user, error = authenticate(data.get("email"), data.get("password"))
    if not user:
        return jsonify({"error": error}), 401
    start_session(user)
    return jsonify({"user": employees.public(user, user)})


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


@bp.get("/me")
@api_login_required
def me():
    return jsonify({"user": employees.public(g.user, g.user)})


# ----------------------------------------------------------------- employees

@bp.get("/employees")
@api_login_required
def list_employees():
    rows = employees.search(get_db(), g.user, request.args.get("q", ""), request.args.get("status", "active"),
                            request.args.get("department", ""))
    return jsonify({"employees": [employees.public(r, g.user) for r in rows]})


@bp.get("/employees/<int:eid>")
@api_login_required
def get_employee(eid):
    return jsonify({"employee": employees.public(employees.get_for(get_db(), g.user, eid), g.user)})


@bp.post("/employees")
@api_login_required
def create_employee():
    eid = employees.create(get_db(), g.user, body(), current_app.config["DEMO_PASSWORD"])
    return jsonify({"employee": employees.public(employees.get(get_db(), eid), g.user)}), 201


@bp.patch("/employees/<int:eid>")
@api_login_required
def update_employee(eid):
    employees.update(get_db(), g.user, eid, body())
    return jsonify({"employee": employees.public(employees.get(get_db(), eid), g.user)})


@bp.post("/employees/<int:eid>/deactivate")
@api_login_required
def deactivate_employee(eid):
    cancelled = employees.deactivate(get_db(), g.user, eid)
    return jsonify({"ok": True, "pending_requests_cancelled": cancelled})


@bp.post("/employees/<int:eid>/reactivate")
@api_login_required
def reactivate_employee(eid):
    employees.reactivate(get_db(), g.user, eid)
    return jsonify({"ok": True})


# ---------------------------------------------------------------- attendance

@bp.get("/employees/<int:eid>/attendance")
@api_login_required
def month_attendance(eid):
    t = today()
    month = request.args.get("month", f"{t.year}-{t.month:02d}")
    try:
        y, m = (int(x) for x in month.split("-"))
    except ValueError:
        raise ValidationError("month must look like 2027-01.", "month")
    return jsonify(attendance.month_view(get_db(), g.user, eid, y, m, t))


@bp.post("/attendance")
@api_login_required
def mark_attendance():
    d = body()
    attendance.mark(get_db(), g.user, d.get("employee_id", g.user["id"]), d.get("date", today().isoformat()),
                    d.get("status", ""), today())
    return jsonify({"ok": True})


@bp.post("/attendance/clock-in")
@api_login_required
def api_clock_in():
    return jsonify({"check_in": attendance.clock_in(get_db(), g.user, today())})


@bp.post("/attendance/clock-out")
@api_login_required
def api_clock_out():
    return jsonify(attendance.clock_out(get_db(), g.user, today()))


@bp.patch("/employees/<int:eid>/attendance/<day>")
@api_login_required
def api_edit_day(eid, day):
    d = body()
    changed = attendance.mark(get_db(), g.user, eid, day, d.get("status", ""), today(), d.get("check_in"),
                              d.get("check_out"), d.get("reason", ""), require_reason=True)
    return jsonify({"ok": True, "changed": changed})


@bp.get("/employees/<int:eid>/attendance-log")
@api_login_required
def api_attendance_log(eid):
    rows = attendance.day_log(get_db(), g.user, eid, request.args.get("from", "0000-01-01"),
                              request.args.get("to", "9999-12-31"))
    return jsonify([dict(r) for r in rows])


@bp.get("/regularisations")
@api_login_required
def api_reg_list():
    rows = attendance.regularise_list(get_db(), g.user, request.args.get("scope", "mine"), request.args.get("status", ""))
    return jsonify([dict(r) for r in rows])


@bp.post("/regularisations")
@api_login_required
def api_reg_apply():
    return jsonify({"id": attendance.regularise_apply(get_db(), g.user, body(), today())}), 201


@bp.post("/regularisations/<int:rid>/<action>")
@api_login_required
def api_reg_action(rid, action):
    d = body() if request.data else {}
    if action in ("approve", "reject"):
        attendance.regularise_decide(get_db(), g.user, rid, action == "approve", d.get("note", ""))
    elif action == "cancel":
        attendance.regularise_cancel(get_db(), g.user, rid)
    else:
        raise ValidationError("Action must be approve, reject or cancel.")
    return jsonify({"ok": True})


@bp.get("/attendance/register")
@api_login_required
def api_register():
    t = today()
    month = request.args.get("month", f"{t.year}-{t.month:02d}")
    try:
        y, m = (int(x) for x in month.split("-"))
    except ValueError:
        raise ValidationError("month must look like 2027-01.", "month")
    return jsonify(attendance.register(get_db(), g.user, y, m, t))


# --------------------------------------------------------------------- leave

@bp.get("/employees/<int:eid>/leave-balance")
@api_login_required
def leave_balance(eid):
    return jsonify({"as_of": today().isoformat(), "balances": leave.balances(get_db(), g.user, eid, today())})


@bp.get("/leave")
@api_login_required
def list_leave():
    scope = request.args.get("scope", "mine")
    rows = leave.list_for(get_db(), g.user, scope, request.args.get("status", ""), request.args.get("employee_id"))
    return jsonify({"requests": [leave.as_dict(r) for r in rows]})


@bp.post("/leave")
@api_login_required
def apply_leave():
    rid = leave.apply(get_db(), g.user, body(), today())
    return jsonify({"request": leave.as_dict(leave.get_request(get_db(), rid))}), 201


@bp.post("/leave/<int:rid>/approve")
@api_login_required
def approve_leave(rid):
    leave.decide(get_db(), g.user, rid, True, body().get("note", ""))
    return jsonify({"request": leave.as_dict(leave.get_request(get_db(), rid))})


@bp.post("/leave/<int:rid>/reject")
@api_login_required
def reject_leave(rid):
    leave.decide(get_db(), g.user, rid, False, body().get("note", ""))
    return jsonify({"request": leave.as_dict(leave.get_request(get_db(), rid))})


@bp.post("/leave/<int:rid>/cancel")
@api_login_required
def cancel_leave(rid):
    leave.cancel(get_db(), g.user, rid, today())
    return jsonify({"request": leave.as_dict(leave.get_request(get_db(), rid))})


@bp.get("/holidays")
@api_login_required
def holidays():
    year = request.args.get("year", "")
    if year:
        if not year.isdigit():
            raise ValidationError("year must be a number like 2027.", "year")
        rows = get_db().execute("SELECT date, name FROM holidays WHERE substr(date, 1, 4) = ? ORDER BY date", (year,)).fetchall()
    else:
        rows = get_db().execute("SELECT date, name FROM holidays ORDER BY date").fetchall()
    return jsonify({"holidays": [dict(r) for r in rows], "year": int(year) if year else None,
                    "published": bool(rows) if year else None})


# ----------------------------------------------------------------- dashboard

@bp.get("/dashboard")
@api_login_required
def dash():
    return jsonify(dashboard.summary(get_db(), g.user, today()))


# ------------------------------------------------------------------------ AI

@bp.get("/ai/status")
@api_login_required
def ai_status():
    from .ai import llm
    return jsonify(llm.status())


@bp.post("/assistant/ask")
@api_login_required
def ask():
    from .ai import policy
    return jsonify(policy.ask(get_db(), g.user, body().get("question", "")))


@bp.post("/screening/run")
@api_login_required
def run_screening():
    from .ai import screening
    from .permissions import require_hr
    require_hr(g.user, "run resume screening")
    return jsonify(screening.run(get_db(), force=bool(body().get("force"))))


# ----------------------------------------------------------------- job portal intake
@bp.post("/intake/<portal>")
def intake(portal):
    """Applications pushed by a job portal (LinkedIn, Naukri, Indeed or another), or by a script
    that imports them. Not a logged-in call: the portal sends the shared INTAKE_TOKEN header.
    Body: {"job_id", "name", "email", "phone"?, "resume_text"} or resume_base64 + resume_filename."""
    import base64
    import os
    import secrets as _secrets
    from . import recruitment
    expected = os.environ.get("INTAKE_TOKEN", "")
    if not expected:
        return jsonify({"error": "Job portal intake is switched off. Set INTAKE_TOKEN in .env to turn it on."}), 503
    if not _secrets.compare_digest(request.headers.get("X-Intake-Token", ""), expected):
        return jsonify({"error": "Wrong or missing X-Intake-Token."}), 401
    if portal not in recruitment.PORTALS:
        return jsonify({"error": f"Unknown portal. Use one of: {', '.join(recruitment.PORTALS)}."}), 404
    if not request.is_json:
        raise ValidationError("Send the body as JSON (Content-Type: application/json).")
    data = body()
    try:
        job_id = int(data.get("job_id"))
    except (TypeError, ValueError):
        raise ValidationError("job_id must be a number.", "job_id")
    resume = None
    if data.get("resume_base64"):
        try:
            resume = (str(data.get("resume_filename") or "resume.pdf"), base64.b64decode(data["resume_base64"], validate=True))
        except (ValueError, TypeError):
            raise ValidationError("resume_base64 isn't valid base64.", "resume")
    aid = recruitment.apply(get_db(), job_id, data, resume, recruitment.PORTALS[portal])
    return jsonify({"applicant_id": aid, "source": recruitment.PORTALS[portal]}), 201


@bp.get("/jobs")
@api_login_required
def list_jobs():
    from . import recruitment
    return jsonify({"jobs": recruitment.jobs_list(get_db(), g.user, request.args.get("status", ""))})


@bp.get("/jobs/<int:job_id>/applicants")
@api_login_required
def list_applicants(job_id):
    from . import recruitment
    keep = ("id", "job_id", "name", "email", "phone", "source", "stage", "ai_score", "created_at")
    rows = recruitment.applicants_for(get_db(), g.user, job_id, request.args.get("stage", ""))
    return jsonify({"applicants": [{k: r[k] for k in keep} for r in rows]})


# ----------------------------------------------------------------- guided tour progress
@bp.post("/tour/seen")
@api_login_required
def tour_seen():
    """Remember which page tours this account finished (used for accounts people made themselves)."""
    from . import accounts
    pages = body().get("pages") or []
    if not isinstance(pages, list):
        raise ValidationError("pages must be a list.", "pages")
    return jsonify({"seen": accounts.mark_tour_seen(get_db(), g.user, pages[:50])})


@bp.post("/tour/reset")
@api_login_required
def tour_reset():
    from . import accounts
    accounts.reset_tour(get_db(), g.user)
    return jsonify({"seen": []})


# ----------------------------------------------------------------- Sonu, the helper

def _buddy_out(res: dict) -> dict:
    from . import buddy
    link = res.get("link")
    if link and link.get("page"):
        url = buddy.page_url(link["page"], g.user)
        res["link"] = {"label": link["label"], "url": url} if url else None
    return res


@bp.post("/buddy/chat")
@api_login_required
def buddy_chat():
    from . import buddy
    hist = body().get("history") or []
    hist = hist[-8:] if isinstance(hist, list) else []
    return jsonify(_buddy_out(buddy.chat(get_db(), g.user, str(body().get("message") or ""), today(), hist,
                                         go=bool(body().get("go")), savage=bool(body().get("savage")))))


@bp.post("/buddy/confirm")
@api_login_required
def buddy_confirm():
    from . import buddy
    return jsonify(_buddy_out(buddy.confirm(get_db(), g.user, str(body().get("id") or ""), today())))


@bp.post("/buddy/cancel")
@api_login_required
def buddy_cancel():
    session.pop("buddy_pending", None)
    return jsonify({"reply": "Okay, I've dropped it."})
