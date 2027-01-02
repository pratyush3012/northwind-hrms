"""Pages for expense claims and company assets. Checks live in claims.py."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, send_file, url_for

from . import claims, employees
from .auth import login_required
from .config import today
from .db import get_db
from .errors import AppError
from .permissions import is_hr

bp = Blueprint("claims", __name__)


def _form():
    return {k: v for k, v in request.form.items() if k not in ("csrf_token", "next")}


def _back(default, **kw):
    ref = request.form.get("next") or request.referrer
    if ref and ref.startswith(request.host_url):
        return redirect(ref)
    return redirect(url_for(default, **kw))


# ----------------------------------------------------------------- expenses

@bp.route("/expenses", methods=["GET", "POST"])
@login_required
def expenses():
    db = get_db()
    draft = {}
    if request.method == "POST":
        draft = _form()
        f = request.files.get("receipt")
        try:
            claims.claim(db, g.user, draft, today(), (f.filename, f.read()) if f and f.filename else None)
            from . import approvals
            flash(approvals.sent_line(db, g.user, today(), "Claim"), "ok")
            from . import moments
            moments.moment("sent", "Expense claim sent")
            return redirect(url_for("claims.expenses"))
        except AppError as e:
            flash(e.message, "error")
    tab = request.args.get("tab", "mine")
    rows = claims.list_claims(db, g.user, "mine")
    team = []
    if tab == "team":
        st = request.args.get("status", "")
        team = claims.list_claims(db, g.user, "team", st if st in ("pending", "approved", "rejected", "paid") else "")
    t = today()
    counts = {}
    if tab == "team":
        from .pages import approval_counts
        counts = approval_counts(db, g.user)
    return render_template("expenses.html", rows=rows, team=team, tab=tab, draft=draft, cats=claims.CATEGORIES, counts=counts, kind="expense",
                           receipt_above=claims.RECEIPT_ABOVE, days_back=claims.CLAIM_DAYS_BACK, today=t,
                           status=request.args.get("status", ""))


@bp.post("/expenses/<int:cid>/<action>")
@login_required
def expense_action(cid, action):
    db = get_db()
    try:
        if action == "approve":
            claims.decide(db, g.user, cid, True, request.form.get("note", ""))
            flash("Approved. HR pays it with the next payroll.", "ok")
            from . import moments
            moments.moment("approved", "Expense claim approved")
        elif action == "reject":
            claims.decide(db, g.user, cid, False, request.form.get("note", ""))
            flash("Rejected.", "ok")
            from . import moments
            moments.moment("rejected", "Expense claim not approved")
        elif action == "paid":
            claims.mark_paid(db, g.user, cid, today())
            flash("Marked as paid. It shows on this month's payslip.", "ok")
        elif action == "cancel":
            claims.cancel(db, g.user, cid)
            flash("Claim cancelled.", "ok")
        else:
            abort(404)
    except AppError as e:
        flash(e.message, "error")
    return _back("claims.expenses")


@bp.route("/expenses/<int:cid>/receipt")
@login_required
def receipt(cid):
    p = claims.receipt_path(get_db(), g.user, cid)
    return send_file(p, as_attachment=False, download_name=f"receipt-{cid}{p.suffix}")


# ----------------------------------------------------------------- assets

@bp.route("/assets")
@login_required
def assets():
    db = get_db()
    if not is_hr(g.user):
        return render_template("assets.html", mine=claims.assets_of(db, g.user, g.user["id"]), hr=False,
                               states=claims.STATES)
    st = request.args.get("status", "")
    kind = request.args.get("kind", "")
    q = request.args.get("q", "").strip()
    people = db.execute("SELECT id, name FROM employees WHERE is_active = 1 ORDER BY name").fetchall()
    return render_template("assets.html", hr=True, rows=claims.list_assets(db, g.user, st, kind, q), status=st, kind=kind,
                           q=q, kinds=claims.KINDS, states=claims.STATES, counts=claims.counts(db), people=people,
                           mine=claims.assets_of(db, g.user, g.user["id"]))


@bp.post("/assets/add")
@login_required
def asset_add():
    try:
        aid = claims.add_asset(get_db(), g.user, _form())
        flash("Added to stock.", "ok")
        return redirect(url_for("claims.asset_detail", aid=aid))
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("claims.assets"))


@bp.route("/assets/<int:aid>")
@login_required
def asset_detail(aid):
    db = get_db()
    events = claims.history(db, g.user, aid)
    people = db.execute("SELECT id, name FROM employees WHERE is_active = 1 ORDER BY name").fetchall()
    return render_template("asset_detail.html", a=claims._asset(db, aid), events=events, people=people,
                           states=claims.STATES)


@bp.post("/assets/<int:aid>/<action>")
@login_required
def asset_action(aid, action):
    db = get_db()
    try:
        if action == "assign":
            claims.assign(db, g.user, aid, int(request.form.get("employee_id") or 0), today(), request.form.get("note", ""))
            flash("Given out.", "ok")
        elif action == "back":
            claims.take_back(db, g.user, aid, request.form.get("condition", ""), request.form.get("note", ""))
            flash("Saved.", "ok")
        else:
            abort(404)
    except (ValueError, TypeError):
        flash("Pick a person.", "error")
    except AppError as e:
        flash(e.message, "error")
    return _back("claims.asset_detail", aid=aid)
