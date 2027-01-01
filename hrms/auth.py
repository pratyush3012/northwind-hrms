"""Login, logout, sessions and CSRF protection."""
import secrets
from functools import wraps

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from .db import get_db

bp = Blueprint("auth", __name__)

GENERIC_LOGIN_ERROR = "That email and password don't match an account."


def load_user():
    """Runs before every request. A deactivated account is logged out straight away,
    even if it still holds a valid session cookie."""
    g.user = None
    uid = session.get("uid")
    if uid is None:
        return
    row = get_db().execute("SELECT * FROM employees WHERE id = ?", (uid,)).fetchone()
    if row is None or not row["is_active"]:
        session.clear()
        return
    g.user = row


def authenticate(email: str, password: str):
    """Returns (user, error)."""
    email = (email or "").strip().lower()
    if not email or not password:
        return None, "Enter your email and password."
    row = get_db().execute("SELECT * FROM employees WHERE email = ?", (email,)).fetchone()
    if row is None or not check_password_hash(row["password_hash"], password):
        return None, GENERIC_LOGIN_ERROR
    if not row["is_active"]:
        return None, "This account has been deactivated. Please contact HR."
    return row, None


def start_session(user):
    session.clear()
    session["uid"] = user["id"]
    session["csrf"] = secrets.token_urlsafe(24)


def csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def check_csrf():
    """HTML forms must send the token. The JSON API is protected differently: it only
    accepts application/json bodies, which a cross-site form can't send."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
    if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
        abort(400, description="Your session expired. Please reload the page and try again.")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("auth.login", next=request.path))
        check_csrf()
        return view(*args, **kwargs)
    return wrapped


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user is not None:
        return redirect(url_for("pages.dashboard"))
    error = None
    if request.method == "POST":
        user, error = authenticate(request.form.get("email"), request.form.get("password"))
        if user:
            start_session(user)
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("pages.dashboard"))
    db = get_db()
    demo = []
    for role in ("hr_admin", "manager", "employee"):
        r = db.execute("""SELECT name, email, role FROM employees WHERE role = ? AND is_active = 1
                          ORDER BY CASE WHEN manager_id IS NULL THEN 1 ELSE 0 END, id LIMIT 1""", (role,)).fetchone()
        if role == "manager":
            r = db.execute("""SELECT e.name, e.email, e.role FROM employees e WHERE e.role = 'manager' AND e.is_active = 1
                              ORDER BY (SELECT COUNT(*) FROM employees x WHERE x.manager_id = e.id) DESC, e.id LIMIT 1""").fetchone()
        if r:
            demo.append(r)
    from flask import current_app
    return render_template("login.html", error=error, demo=demo,
                           demo_password=current_app.config["DEMO_PASSWORD"],
                           email=request.form.get("email", ""))


@bp.route("/logout", methods=["POST"])
def logout():
    check_csrf()
    session.clear()
    flash("You're logged out.", "ok")
    return redirect(url_for("auth.login"))
