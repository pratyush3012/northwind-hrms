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
    from .security import touch_session
    if not touch_session():
        return
    g.user = row


def authenticate(email: str, password: str):
    """Returns (user, error)."""
    email = (email or "").strip().lower()
    if not email or not password:
        return None, "Enter your email and password."
    from . import security
    blocked = security.login_blocked(email)
    if blocked:
        return None, blocked
    row = get_db().execute("SELECT * FROM employees WHERE email = ?", (email,)).fetchone()
    if row is None or not check_password_hash(row["password_hash"], password):
        security.login_failed(email)
        return None, GENERIC_LOGIN_ERROR
    security.login_ok(email)
    if not row["is_active"]:
        return None, "This account has been deactivated. Please contact HR."
    return row, None


def start_session(user):
    import time
    session.clear()
    session["uid"] = user["id"]
    session["csrf"] = secrets.token_urlsafe(24)
    session["seen"] = int(time.time())
    session.permanent = True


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
        check_csrf()
        user, error = authenticate(request.form.get("email"), request.form.get("password"))
        if user:
            start_session(user)
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("pages.dashboard"))
    db = get_db()
    # one account per role: the HR admin, the manager with the biggest team, and someone on that team
    hr = db.execute("SELECT id, name, email, role FROM employees WHERE role = 'hr_admin' AND is_active = 1 ORDER BY id LIMIT 1").fetchone()
    mgr = db.execute("""SELECT e.id, e.name, e.email, e.role FROM employees e WHERE e.role = 'manager' AND e.is_active = 1
                        ORDER BY (SELECT COUNT(*) FROM employees x WHERE x.manager_id = e.id AND x.is_active = 1) DESC, e.id
                        LIMIT 1""").fetchone()
    emp = db.execute("""SELECT id, name, email, role FROM employees WHERE role = 'employee' AND is_active = 1
                        ORDER BY CASE WHEN manager_id = ? THEN 0 ELSE 1 END, id LIMIT 1""",
                     (mgr["id"] if mgr else -1,)).fetchone()
    demo = [r for r in (hr, mgr, emp) if r]
    from flask import current_app
    return render_template("login.html", error=error, demo=demo,
                           demo_password=current_app.config["DEMO_PASSWORD"],
                           email=request.form.get("email", ""))


@bp.route("/signup", methods=["GET", "POST"])
def signup():
    """Make your own account. It starts as an Employee; HR can change the role later."""
    from . import accounts
    from .config import today
    from .errors import ValidationError
    if g.user is not None:
        return redirect(url_for("pages.dashboard"))
    db = get_db()
    error, field, values = None, None, {}
    if request.method == "POST":
        check_csrf()
        values = {k: v for k, v in request.form.items() if k not in ("password", "password2", "csrf_token")}
        if request.form.get("website"):            # hidden field only bots fill in
            return redirect(url_for("auth.login"))
        try:
            from .security import client_ip, limit
            limit(f"signup:{client_ip()}", 10, 3600, "Too many new accounts from this network. Try again in an hour.")
            uid = accounts.signup(db, request.form, today())
            start_session(db.execute("SELECT * FROM employees WHERE id = ?", (uid,)).fetchone())
            flash("Welcome to Northwind! Your account is ready. A quick tour will show you around.", "celebrate")
            return redirect(url_for("pages.dashboard"))
        except ValidationError as e:
            error, field = e.message, e.field
    return render_template("signup.html", error=error, field=field, values=values,
                           departments=accounts.departments(db)), (400 if error else 200)


@bp.route("/logout", methods=["POST"])
def logout():
    check_csrf()
    session.clear()
    flash("You're logged out.", "ok")
    return redirect(url_for("auth.login"))
