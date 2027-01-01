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
    return jsonify({"user": employees.public(user)})


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


@bp.get("/me")
@api_login_required
def me():
    return jsonify({"user": employees.public(g.user)})


# ----------------------------------------------------------------- employees

@bp.get("/employees")
@api_login_required
def list_employees():
    rows = employees.search(get_db(), g.user, request.args.get("q", ""), request.args.get("status", "active"),
                            request.args.get("department", ""))
    return jsonify({"employees": [employees.public(r) for r in rows]})


@bp.get("/employees/<int:eid>")
@api_login_required
def get_employee(eid):
    return jsonify({"employee": employees.public(employees.get_for(get_db(), g.user, eid))})


@bp.post("/employees")
@api_login_required
def create_employee():
    eid = employees.create(get_db(), g.user, body(), current_app.config["DEMO_PASSWORD"])
    return jsonify({"employee": employees.public(employees.get(get_db(), eid))}), 201


@bp.patch("/employees/<int:eid>")
@api_login_required
def update_employee(eid):
    employees.update(get_db(), g.user, eid, body())
    return jsonify({"employee": employees.public(employees.get(get_db(), eid))})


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
    rows = get_db().execute("SELECT date, name FROM holidays ORDER BY date").fetchall()
    return jsonify({"holidays": [dict(r) for r in rows]})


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
