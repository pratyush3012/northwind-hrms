"""Pages for work from home, helpdesk, payslips, resignation, announcements, org chart
and the AI helpdesk. Same pattern as pages.py: every check is in the service functions."""
import json
from datetime import date

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from . import employees, payroll, workplace
from .auth import login_required
from .config import today
from .db import get_db
from .errors import AppError, PermissionDenied, ValidationError
from .leave_rules import holiday_dates
from .permissions import HR, MANAGER, is_hr

bp = Blueprint("more", __name__)


def _form():
    return {k: v for k, v in request.form.items() if k not in ("csrf_token", "next")}


def _num(value, default, label):
    """A number from the address or a form; a wrong one is a clear 400, not a crash."""
    if value in (None, ""):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValidationError(f"That {label} isn't a number.")


def _back(default, **kw):
    ref = request.form.get("next") or request.referrer
    if ref and ref.startswith(request.host_url):
        return redirect(ref)
    return redirect(url_for(default, **kw))


# ----------------------------------------------------------------- work from home
@bp.route("/wfh")
@login_required
def wfh_page():
    db = get_db()
    rows = workplace.wfh_list(db, g.user, "mine")
    t = today()
    leave_rows = db.execute("""SELECT start_date, end_date, status, leave_type FROM leave_requests
                               WHERE employee_id = ? AND status IN ('pending', 'approved')""", (g.user["id"],)).fetchall()
    picker = {"today": t.isoformat(), "year": t.year, "join_date": g.user["join_date"],
              "holidays": {d.isoformat(): n for d, n in holiday_dates(db, g.user["id"]).items()},
              "wfh": [r["date"] for r in rows if r["status"] in ("pending", "approved")],
              "wfh_half": [r["date"] for r in rows if r["status"] in ("pending", "approved") and r["half"]],
              "taken": [dict(r) for r in leave_rows], "per_week": workplace.WFH_PER_WEEK,
              "probation_days": workplace.WFH_PROBATION_DAYS}
    return render_template("wfh.html", rows=rows, picker=picker, today=t,
                           values=request.args, per_week=workplace.WFH_PER_WEEK)


@bp.post("/wfh/apply")
@login_required
def wfh_apply():
    try:
        workplace.wfh_apply(get_db(), g.user, _form(), today())
        from . import approvals
        flash(approvals.sent_line(get_db(), g.user, today(), "Work from home request"), "celebrate")
        from . import moments
        moments.moment("wfh_sent")
        return redirect(url_for("more.wfh_page"))
    except AppError as e:
        flash(e.message, "error")
        return redirect(url_for("more.wfh_page", **_form()))


@bp.post("/wfh/<int:rid>/<action>")
@login_required
def wfh_action(rid, action):
    db = get_db()
    try:
        if action in ("approve", "reject"):
            workplace.wfh_decide(db, g.user, rid, action == "approve")
            flash("Approved." if action == "approve" else "Rejected.", "ok")
            from . import moments
            moments.moment("wfh_approved" if action == "approve" else "rejected",
                           "Work from home approved" if action == "approve" else "Work from home not approved")
        elif action == "cancel":
            workplace.wfh_cancel(db, g.user, rid, today())
            flash("Work from home request cancelled.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return _back("more.wfh_page")


# ----------------------------------------------------------------- helpdesk
@bp.route("/helpdesk")
@login_required
def helpdesk():
    db = get_db()
    status = request.args.get("status", "")
    rows = workplace.ticket_list(db, g.user, status if status in workplace.TICKET_STATUSES else "")
    return render_template("helpdesk.html", rows=rows, status=status, categories=workplace.CATEGORIES,
                           statuses=workplace.TICKET_STATUSES, values=request.args)


@bp.post("/helpdesk/new")
@login_required
def ticket_new():
    try:
        tid = workplace.ticket_create(get_db(), g.user, _form())
        flash("Ticket raised. HR will reply here.", "celebrate")
        from . import moments
        moments.moment("sent", "Ticket sent to HR")
        return redirect(url_for("more.ticket", tid=tid))
    except AppError as e:
        flash(e.message, "error")
        return redirect(url_for("more.helpdesk", **_form()))


@bp.route("/helpdesk/<int:tid>")
@login_required
def ticket(tid):
    db = get_db()
    t = workplace.ticket_get(db, g.user, tid)
    summary = json.loads(t["ai_summary"]) if t["ai_summary"] else None
    return render_template("ticket.html", t=t, comments=workplace.ticket_comments(db, tid), summary=summary,
                           statuses=workplace.TICKET_STATUSES)


@bp.post("/helpdesk/<int:tid>/comment")
@login_required
def ticket_comment(tid):
    try:
        workplace.ticket_comment(get_db(), g.user, tid, request.form.get("body"))
        flash("Message added.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("more.ticket", tid=tid))


@bp.post("/helpdesk/<int:tid>/status")
@login_required
def ticket_status(tid):
    try:
        workplace.ticket_set_status(get_db(), g.user, tid, request.form.get("status", ""))
        flash("Status updated.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("more.ticket", tid=tid))


@bp.post("/helpdesk/<int:tid>/summarize")
@login_required
def ticket_summarize(tid):
    from .ai import helpdesk as ai_help
    db = get_db()
    try:
        if not is_hr(g.user):
            raise PermissionDenied("Only HR can ask for an AI summary.")
        t = workplace.ticket_get(db, g.user, tid)
        ai_help.summarize_ticket(db, t, workplace.ticket_comments(db, tid))
        flash("AI summary added.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("more.ticket", tid=tid))


# ----------------------------------------------------------------- payslips
@bp.route("/payslips")
@login_required
def payslips():
    db = get_db()
    t = today()
    eid = _num(request.args.get("employee_id"), g.user["id"], "employee id")
    emp = employees.get(db, eid)
    months = payroll.months_for(db, g.user, eid, t)
    slip, explanation = None, None
    if months:
        y = _num(request.args.get("year"), months[0]["year"], "year")
        m = _num(request.args.get("month"), months[0]["month"], "month")
        slip = payroll.payslip(db, g.user, eid, y, m, t)
    people = employees.search(db, g.user, status="all") if is_hr(g.user) else []
    return render_template("payslips.html", emp=emp, months=months, slip=slip, people=people, explanation=explanation)


@bp.post("/payslips/explain")
@login_required
def payslip_explain():
    from .ai import helpdesk as ai_help
    db = get_db()
    eid = _num(request.form.get("employee_id"), g.user["id"], "employee id")
    y, m = _num(request.form.get("year"), None, "year"), _num(request.form.get("month"), None, "month")
    if y is None or m is None:
        raise ValidationError("Pick a month first.")
    try:
        slip = payroll.payslip(db, g.user, eid, y, m, today())
        exp = ai_help.explain_payslip(slip)
    except AppError as e:
        flash(e.message, "error")
        return redirect(url_for("more.payslips", employee_id=eid, year=y, month=m))
    emp = employees.get(db, eid)
    return render_template("payslips.html", emp=emp, months=payroll.months_for(db, g.user, eid, today()), slip=slip,
                           people=employees.search(db, g.user, status="all") if is_hr(g.user) else [], explanation=exp)


# ----------------------------------------------------------------- resignation
@bp.route("/resignation", methods=["GET", "POST"])
@login_required
def resignation():
    db = get_db()
    t = today()
    if request.method == "POST":
        try:
            workplace.resign(db, g.user, _form(), t)
            from . import approvals
            flash(approvals.sent_line(db, g.user, t, "Your resignation was"), "ok")
            from . import moments
            moments.moment("sent", "Resignation sent")
        except AppError as e:
            flash(e.message, "error")
        return redirect(url_for("more.resignation"))
    emp = employees.get(db, g.user["id"])
    cur = workplace.resignation_current(db, g.user["id"])
    days = workplace.notice_for(emp, t)
    from datetime import timedelta
    return render_template("resignation.html", cur=cur, notice_days=days, lwd=(t + timedelta(days=days)), today=t)


@bp.post("/resignation/<int:rid>/<action>")
@login_required
def resignation_action(rid, action):
    db = get_db()
    try:
        if action == "withdraw":
            workplace.resignation_withdraw(db, g.user, rid)
            flash("Resignation withdrawn.", "ok")
        elif action in ("accept", "reject"):
            workplace.resignation_decide(db, g.user, rid, action == "accept", request.form.get("note", ""))
            flash("Resignation accepted." if action == "accept" else "Resignation rejected.", "ok")
            from . import moments
            moments.moment("approved" if action == "accept" else "rejected",
                           "Resignation accepted" if action == "accept" else "Resignation not accepted")
    except AppError as e:
        flash(e.message, "error")
    return _back("more.resignation")


# ----------------------------------------------------------------- announcements, org chart
@bp.post("/announcements")
@login_required
def announce():
    try:
        workplace.announce(get_db(), g.user, _form(), today())
        flash("Announcement posted for everyone.", "celebrate")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("pages.dashboard"))


@bp.post("/announcements/<int:aid>/delete")
@login_required
def announcement_delete(aid):
    try:
        workplace.announcement_delete(get_db(), g.user, aid)
        flash("Announcement removed.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("pages.dashboard"))


@bp.post("/wish/<int:eid>/<kind>")
@login_required
def wish(eid, kind):
    try:
        first = workplace.wish(get_db(), g.user, eid, kind, today())
        flash(f"Your wishes are on their way to {first}.", "celebrate")
        from . import moments
        moments.moment("wish")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("pages.dashboard"))


@bp.route("/org")
@login_required
def org():
    return render_template("org.html", tree=workplace.org_chart(get_db()))


# ----------------------------------------------------------------- AI helpdesk
@bp.route("/ask", methods=["GET", "POST"])
@login_required
def ask():
    from .ai import helpdesk as ai_help, llm
    if is_hr(g.user):   # HR is who "Ask HR" asks, so HR goes to the helpdesk queue instead
        flash("Ask HR is for employees to reach you. Their requests land in the helpdesk.", "ok")
        return redirect(url_for("more.helpdesk"))
    draft, text = None, ""
    if request.method == "POST":
        text = request.form.get("text", "")
        try:
            draft = ai_help.draft_request(text, today())
        except AppError as e:
            flash(e.message, "error")
    return render_template("ask.html", draft=draft, text=text, status=llm.status(), categories=workplace.CATEGORIES)
