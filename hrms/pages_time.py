"""Attendance pages beyond the daily sheet: clock in and out, fixing a day (regularisation),
HR and manager edits with a reason, comp off, shifts and the monthly register.
Every check lives in attendance.py, so the JSON API and these pages behave the same."""
import calendar
from datetime import date

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for

from . import attendance, employees
from .auth import login_required
from .config import today
from .db import get_db
from .errors import AppError, PermissionDenied
from .permissions import HR, MANAGER, is_hr, manages

bp = Blueprint("time", __name__)


def _form():
    return {k: v for k, v in request.form.items() if k not in ("csrf_token", "next")}


def _back(default, **kw):
    ref = request.form.get("next") or request.referrer
    if ref and ref.startswith(request.host_url):
        return redirect(ref)
    return redirect(url_for(default, **kw))


def _month_arg():
    t = today()
    raw = request.args.get("month", f"{t.year}-{t.month:02d}")
    try:
        y, m = (int(x) for x in raw.split("-"))
        date(y, m, 1)
    except ValueError:
        y, m = t.year, t.month
    return y, m


# ----------------------------------------------------------------- clock in and out

@bp.post("/attendance/clock-in")
@login_required
def clock_in():
    try:
        t = attendance.clock_in(get_db(), g.user, today())
        flash(f"Clocked in at {t}. Have a good day.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return _back("pages.attendance_today")


@bp.post("/attendance/clock-out")
@login_required
def clock_out():
    try:
        r = attendance.clock_out(get_db(), g.user, today())
        msg = f"Clocked out at {r['check_out']} after {attendance.fmt_hours(r['hours'])}."
        if r["status"] == "half_day":
            msg += f" That's under {attendance.HALF_DAY_BELOW_HOURS} hours, so it counts as a half day."
        flash(msg, "ok")
    except AppError as e:
        flash(e.message, "error")
    return _back("pages.attendance_today")


# ----------------------------------------------------------------- one day: edit by HR or manager

@bp.route("/attendance/<int:eid>/day", methods=["GET", "POST"])
@login_required
def day_edit(eid):
    db = get_db()
    emp = employees.get_for(db, g.user, eid)
    if not (is_hr(g.user) or manages(g.user, emp, "edit_attendance")):
        raise PermissionDenied("Only HR or their manager can edit a day. To fix your own day, send a fix request.")
    d = request.values.get("date", today().isoformat())
    try:
        day = date.fromisoformat(d)
    except ValueError:
        day = today()
    if request.method == "POST":
        try:
            if request.form.get("action") == "clear":
                attendance.clear(db, g.user, eid, day.isoformat(), today(), request.form.get("reason", ""))
                flash(f"Cleared {day.strftime('%d %b')} for {emp['name']}. It shows as not marked now.", "ok")
            else:
                changed = attendance.mark(db, g.user, eid, day.isoformat(), request.form.get("status", ""), today(),
                                          request.form.get("check_in"), request.form.get("check_out"),
                                          request.form.get("reason", ""), require_reason=True)
                flash(f"Saved {day.strftime('%d %b')} for {emp['name']}." if changed else "Nothing changed.", "ok")
            return redirect(url_for("pages.attendance_month", eid=eid, month=f"{day.year}-{day.month:02d}"))
        except AppError as e:
            flash(e.message, "error")
    row = db.execute("SELECT * FROM attendance WHERE employee_id = ? AND date = ?", (eid, day.isoformat())).fetchone()
    log = attendance.day_log(db, g.user, eid, day.isoformat(), day.isoformat())
    blocked = ""
    off = attendance.off_day(db, emp, day)
    try:
        attendance.check_working_day(db, emp, day, worked_off_day=bool(off))
        if day > today():
            blocked = "That day hasn't happened yet."
    except AppError as e:
        blocked = e.message
    is_wfh = bool(db.execute("SELECT 1 FROM wfh_requests WHERE employee_id = ? AND date = ? AND status = 'approved'",
                             (eid, day.isoformat())).fetchone())
    current = "wfh" if (row and row["status"] == "present" and is_wfh) else (row["status"] if row else "present")
    return render_template("attendance_day.html", emp=emp, day=day, row=row, log=log, blocked=blocked, off=off,
                           statuses=attendance.STATUSES, choices=attendance.OFF_DAY_CHOICES if off else attendance.CHOICES,
                           current=current, today=today(), shift=attendance.shift_of(emp))


@bp.post("/employees/<int:eid>/shift")
@login_required
def set_shift(eid):
    try:
        attendance.set_shift(get_db(), g.user, eid, request.form.get("shift", ""))
        flash("Shift changed. Late marks use the new start time from now on.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return _back("pages.employee_detail", eid=eid)


# ----------------------------------------------------------------- regularisation

@bp.route("/attendance/fix", methods=["GET", "POST"])
@login_required
def fix():
    db = get_db()
    draft = {"date": request.args.get("date", ""), "status": "present", "check_in": "", "check_out": ""}
    if request.method == "POST":
        draft = _form()
        try:
            attendance.regularise_apply(db, g.user, draft, today())
            from . import approvals
            flash(approvals.sent_line(db, g.user, today(), "Fix request"), "ok")
            from . import moments
            moments.moment("sent", "Attendance fix sent")
            return redirect(url_for("time.fix"))
        except AppError as e:
            flash(e.message, "error")
    mine = attendance.regularise_list(db, g.user, "mine")
    t = today()
    return render_template("attendance_fix.html", mine=mine, draft=draft, reasons=attendance.REG_REASONS,
                           statuses=attendance.STATUSES, limit=attendance.REGULARISE_PER_MONTH,
                           days_back=attendance.REGULARISE_DAYS_BACK, today=t,
                           min_date=date.fromordinal(t.toordinal() - attendance.REGULARISE_DAYS_BACK).isoformat())


@bp.post("/attendance/fix/<int:rid>/<action>")
@login_required
def fix_action(rid, action):
    db = get_db()
    try:
        if action == "approve":
            attendance.regularise_decide(db, g.user, rid, True, request.form.get("note", ""))
            flash("Approved. The day is updated and the change is in the log.", "ok")
            from . import moments
            moments.moment("approved", "Attendance fix approved")
        elif action == "reject":
            attendance.regularise_decide(db, g.user, rid, False, request.form.get("note", ""))
            flash("Rejected.", "ok")
            from . import moments
            moments.moment("rejected", "Attendance fix not approved")
        elif action == "cancel":
            attendance.regularise_cancel(db, g.user, rid)
            flash("Request cancelled.", "ok")
        else:
            abort(404)
    except AppError as e:
        flash(e.message, "error")
    return _back("time.fix")


# ----------------------------------------------------------------- comp off

@bp.route("/attendance/comp-off", methods=["GET", "POST"])
@login_required
def comp_off():
    db = get_db()
    if request.method == "POST":
        try:
            if request.form.get("part") == "use":
                attendance.comp_off_use(db, g.user, _form(), today())
                from . import approvals, moments
                flash(approvals.sent_line(db, g.user, today(), "Day off request"), "ok")
                moments.moment("sent", "Comp off day requested")
            else:
                attendance.comp_off_earn(db, g.user, _form(), today())
                from . import approvals, moments
                moments.moment("sent", "Comp off request sent")
                flash(approvals.sent_line(db, g.user, today(), "Comp off request") + " Once approved you can take a day off within "
                      f"{attendance.COMP_OFF_VALID_DAYS} days.", "ok")
            return redirect(url_for("time.comp_off"))
        except AppError as e:
            flash(e.message, "error")
    mine = attendance.comp_off_list(db, g.user, "mine")
    available = attendance.comp_off_available(db, g.user["id"], today())
    return render_template("attendance_compoff.html", mine=mine, available=available, today=today(),
                           valid_days=attendance.COMP_OFF_VALID_DAYS, days_back=attendance.REGULARISE_DAYS_BACK)


@bp.post("/attendance/comp-off/<int:cid>/<action>")
@login_required
def comp_off_action(cid, action):
    db = get_db()
    try:
        if action in ("approve_earn", "reject_earn", "approve_use", "reject_use"):
            verb, part = action.split("_")
            attendance.comp_off_decide(db, g.user, cid, verb == "approve", part)
            flash("Approved." if verb == "approve" else "Rejected.", "ok")
            from . import moments
            moments.moment("approved" if verb == "approve" else "rejected",
                           "Comp off approved" if verb == "approve" else "Comp off not approved")
        elif action == "cancel":
            attendance.comp_off_cancel(db, g.user, cid)
            flash("Cancelled.", "ok")
        else:
            abort(404)
    except AppError as e:
        flash(e.message, "error")
    return _back("time.comp_off")


# ----------------------------------------------------------------- monthly register

@bp.route("/attendance/register")
@login_required
def register():
    y, m = _month_arg()
    reg = attendance.register(get_db(), g.user, y, m, today())
    if request.args.get("format") == "csv":
        return Response(attendance.register_csv(reg), mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename=attendance-{y}-{m:02d}.csv"})
    prev_m = f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"
    next_m = f"{y + 1}-01" if m == 12 else f"{y}-{m + 1:02d}"
    return render_template("attendance_register.html", reg=reg, prev_m=prev_m, next_m=next_m,
                           month_value=f"{y}-{m:02d}", today=today())
