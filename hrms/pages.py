"""HTML pages. Each view calls the same service functions as the JSON API, so the
server checks permissions no matter how a request arrives."""
from datetime import date

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from . import attendance, employees, leave
from . import dashboard as dashboard_service
from .auth import csrf_token, login_required
from .config import today
from .db import get_db
from .errors import AppError, NotFound, PermissionDenied, ValidationError
from .permissions import HR, MANAGER, ROLE_LABELS, can_decide_leave, is_hr

bp = Blueprint("pages", __name__)


def avatar(pid, name, cls=""):
    """A round photo if the person uploaded one, otherwise their first letter."""
    from markupsafe import Markup, escape
    from . import accounts
    if "photo_map" not in g:
        g.photo_map = accounts.photo_map(get_db())
    v = g.photo_map.get(pid)
    if v:
        return Markup(f'<span class="av has-photo {escape(cls)}"><img src="{url_for("pages.photo", eid=pid, v=v)}" '
                      f'alt="" loading="lazy"></span>')
    return Markup(f'<span class="av {escape(cls)}">{escape((name or "?")[:1])}</span>')


def register_filters(app):
    from .leave_rules import LABELS as LEAVE_LABELS
    app.jinja_env.globals.update(csrf_token=csrf_token, ROLE_LABELS=ROLE_LABELS, HR=HR, MANAGER=MANAGER, avatar=avatar,
                                 LEAVE_LABELS=LEAVE_LABELS)

    @app.template_filter("days")
    def days_filter(value):
        """2.0 -> 2, 1.5 -> 1.5"""
        if value is None:
            return ""
        v = round(float(value), 2)
        return str(int(v)) if v.is_integer() else f"{v:g}"

    @app.template_filter("nice_date")
    def nice_date(value):
        if not value:
            return ""
        d = date.fromisoformat(str(value)[:10])
        return d.strftime("%a, %d %b %Y")

    @app.template_filter("money")
    def money(p):
        """Paise to rupees with Indian grouping, paise shown only when there are any: 125050 -> 1,250.50."""
        p = int(p or 0)
        sign, p = ("-" if p < 0 else ""), abs(p)
        r, ps = divmod(p, 100)
        return sign + inr(r)[1:] + (f".{ps:02d}" if ps else "")

    @app.template_filter("inr")
    def inr(value):
        """Indian digit grouping: 1234567 -> 12,34,567."""
        n = int(round(float(value or 0)))
        sign, s = ("-" if n < 0 else ""), str(abs(n))
        if len(s) > 3:
            head, tail = s[:-3], s[-3:]
            parts = []
            while len(head) > 2:
                parts.insert(0, head[-2:]); head = head[:-2]
            if head:
                parts.insert(0, head)
            s = ",".join(parts) + "," + tail
        return "₹" + sign + s

    @app.template_filter("local_day")
    def local_day(value):
        """The date, in the company's time zone, of a UTC timestamp saved by the database."""
        if not value:
            return ""
        import os
        from datetime import datetime, timezone
        from zoneinfo import ZoneInfo
        try:
            t = datetime.strptime(str(value)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            return t.astimezone(ZoneInfo(os.environ.get("HRMS_TIMEZONE", "Asia/Kolkata"))).date().isoformat()
        except (ValueError, KeyError):
            return str(value)[:10]

    @app.template_filter("short_date")
    def short_date(value):
        if not value:
            return ""
        return date.fromisoformat(str(value)[:10]).strftime("%d %b")

    # a version on every static link, from the files themselves, so a new deploy is never hidden behind
    # a cached old script or style sheet
    import hashlib
    import os
    _root = os.path.join(os.path.dirname(__file__), "static")
    _h = hashlib.sha1()
    for _dir, _subs, _files in sorted(os.walk(_root)):
        for _f in sorted(_files):
            if _f.endswith((".js", ".css", ".svg")):
                _h.update(_f.encode()); _h.update(str(os.path.getmtime(os.path.join(_dir, _f))).encode())
                _h.update(str(os.path.getsize(os.path.join(_dir, _f))).encode())
    _ver = _h.hexdigest()[:10]

    @app.context_processor
    def inject_asset():
        from flask import url_for

        def asset(filename):
            return url_for("static", filename=filename, v=_ver)
        from .performance import RATING_SHORT
        return {"asset": asset, "rating_short": RATING_SHORT}

    @app.context_processor
    def inject_tour():
        from . import accounts
        if g.get("user") is None:
            return {}
        return {"tour": {"mode": accounts.tour_mode(g.user), "seen": accounts.tour_seen(g.user), "uid": g.user["id"]}}

    @app.context_processor
    def inject():
        from .ai import llm
        t = today()
        counts = {"approvals": 0, "tickets": 0, "hiring": 0, "hiring_manager": False, "total": 0}
        if g.get("user") is not None:
            db = get_db()
            u = g.user
            from . import access
            if access.has(db, u, "approve_requests"):
                f, fa = access.team_filter(db, u, "approve_requests")
                q = lambda table: db.execute(
                    f"SELECT COUNT(*) FROM {table} r JOIN employees e ON e.id = r.employee_id "
                    f"WHERE r.status = 'pending' AND r.employee_id != ? {f}", [u["id"]] + fa).fetchone()[0]
                counts["approvals"] = q("leave_requests") + q("wfh_requests") + q("resignations")
                counts["approvals"] += sum(attendance.pending_counts(db, u).values())
                from . import claims as _claims
                counts["approvals"] += _claims.pending_count(db, u)
                from . import lifecycle as _life
                counts["documents"] = _life.pending_documents(db, u)
            if is_hr(u):
                counts["tickets"] = db.execute("SELECT COUNT(*) FROM tickets WHERE status = 'open'").fetchone()[0]
            else:
                counts["own"] = db.execute("SELECT COUNT(*) FROM leave_requests WHERE employee_id = ? AND status = 'pending'",
                                           (u["id"],)).fetchone()[0]
            from . import recruitment
            hc = recruitment.hiring_counts(db, u)
            counts["hiring"] = hc["new"] if (is_hr(u) or hc["jobs"]) else 0
            counts["hiring_manager"] = bool(hc["jobs"]) and not is_hr(u)
            counts["total"] = counts["approvals"] + counts["tickets"] + counts.get("own", 0) + counts["hiring"]
        import os
        perms = {}
        if g.get("user") is not None:
            from . import access
            perms = {p: access.has(get_db(), g.user, p) for p in access.PERMS}
        from . import moments
        try:
            play = moments.take(db, g.user) if g.user else None
        except Exception:  # noqa: BLE001  a missing column on an old database never breaks a page
            play = None
        from . import buddy
        try:
            sea = buddy.season(get_db(), t)
        except Exception:  # noqa: BLE001
            sea = {"key": "winter", "name": "Winter"}
        return {"ai_on": llm.enabled(), "today_iso": t.isoformat(), "nav_counts": counts, "can": perms, "moment": play,
                "buddy_season": sea, "my_route": _my_route,
                "hrms_tz": os.environ.get("HRMS_TIMEZONE", "Asia/Kolkata"),
                "today_nice": t.strftime("%A, %d %B %Y")}

    def _my_route():
        from . import approvals
        if g.get("user") is None:
            return ""
        db = get_db()
        return approvals.route(db, db.execute("SELECT * FROM employees WHERE id = ?", (g.user["id"],)).fetchone(), today())["text"]

    @app.errorhandler(PermissionDenied)
    def _denied(e):
        return render_template("error.html", title="Not allowed", message=e.message, code=403), 403

    @app.errorhandler(NotFound)
    def _nf(e):
        return render_template("error.html", title="Not found", message=e.message, code=404), 404

    @app.errorhandler(404)
    def _404(_e):
        return render_template("error.html", title="Not found", message="That page doesn't exist.", code=404), 404

    @app.errorhandler(AppError)
    def _app_error(e):
        # anything a service refuses (a bad month, a bad id in the address) is a clear 400 page, never a 500
        return render_template("error.html", title="Something was off", message=e.message, code=e.status), e.status

    @app.errorhandler(405)
    def _405(_e):
        return render_template("error.html", title="Not allowed", message="That action isn't allowed here.", code=405), 405

    @app.errorhandler(500)
    def _500(_e):
        return render_template("error.html", title="Something went wrong",
                               message="Something broke on our side. Nothing you did caused it. Please try again.",
                               code=500), 500

    @app.errorhandler(413)
    def _413(_e):
        return render_template("error.html", title="File too big",
                               message="That upload is too big. Resumes can be up to 2 MB.", code=413), 413

    @app.errorhandler(400)
    def _400(e):
        return render_template("error.html", title="Something was off", message=e.description), 400


def back(default="pages.dashboard", **kw):
    ref = request.form.get("next") or request.referrer
    if ref and ref.startswith(request.host_url):
        return redirect(ref)
    return redirect(url_for(default, **kw))


def form_data():
    return {k: v for k, v in request.form.items() if k not in ("csrf_token", "next")}


# ------------------------------------------------------------------ dashboard

@bp.route("/")
@login_required
def dashboard_page():
    return redirect(url_for("pages.dashboard"))


@bp.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    t = today()
    from . import workplace
    data = dashboard_service.summary(db, g.user, t)
    bal = leave.balances(db, g.user, g.user["id"], t)
    wfh_pending = len(workplace.wfh_list(db, g.user, "team", "pending")) if g.user["role"] in (HR, MANAGER) else 0
    res_pending = sum(1 for r in workplace.resignations_to_decide(db, g.user) if r["status"] == "pending") \
        if g.user["role"] in (HR, MANAGER) else 0
    open_tickets = len(workplace.ticket_list(db, g.user, "open")) if is_hr(g.user) else 0
    from . import recruitment
    return render_template("dashboard.html", d=data, bal=bal, today=t, cel=workplace.celebrations(db, t),
                           hiring=recruitment.hiring_counts(db, g.user),
                           news=workplace.announcements(db), wfh_pending=wfh_pending, res_pending=res_pending,
                           open_tickets=open_tickets, team=workplace.team_of(db, g.user),
                           my_wishes=workplace.wishes_for(db, g.user, t), wished=workplace.wished_by(db, g.user, t),
                           money=_money_overview(db, t))


def _money_overview(db, t):
    try:
        from . import payouts
        return payouts.money_overview(db, g.user, t)
    except Exception:          # the dashboard never breaks because of the finance card
        return None


# ------------------------------------------------------------------ employees

@bp.route("/employees")
@login_required
def employee_list():
    from . import access
    if g.user["role"] not in (HR, MANAGER) and not access.has(get_db(), g.user, "view_team"):
        return redirect(url_for("pages.employee_detail", eid=g.user["id"]))
    db = get_db()
    q = request.args.get("q", "")
    status = request.args.get("status", "active")
    dept = request.args.get("department", "")
    rows = employees.search(db, g.user, q, status, dept)
    return render_template("employees.html", rows=rows, q=q, status=status, dept=dept,
                           departments=employees.departments(db))


@bp.route("/employees/new", methods=["GET", "POST"])
@login_required
def employee_new():
    from .permissions import require_hr
    require_hr(g.user, "add employees")
    db = get_db()
    values = {"role": "employee", "join_date": today().isoformat()}
    error_field = None
    if request.method == "POST":
        values = form_data()
        try:
            eid = employees.create(db, g.user, values, current_app.config["DEMO_PASSWORD"])
            flash(f"{values.get('name')} was added. Their first password is the demo password.", "ok")
            return redirect(url_for("pages.employee_detail", eid=eid))
        except AppError as e:
            flash(e.message, "error")
            error_field = e.field
    return render_template("employee_form.html", emp=None, values=values, error_field=error_field,
                           managers=employees.possible_managers(db), departments=employees.departments(db))


@bp.route("/employees/<int:eid>")
@login_required
def employee_detail(eid):
    db = get_db()
    emp = employees.get_for(db, g.user, eid)
    t = today()
    mgr = db.execute("SELECT id, name FROM employees WHERE id = ?", (emp["manager_id"],)).fetchone() if emp["manager_id"] else None
    reports = db.execute("SELECT id, name, designation, is_active FROM employees WHERE manager_id = ? ORDER BY name",
                         (emp["id"],)).fetchall()
    bal = leave.balances(db, g.user, eid, t)
    reqs = leave.list_for(db, g.user, "employee", employee_id=eid)[:10]
    from . import workplace
    from .leave_rules import LABELS as LEAVE_LABELS
    return render_template("employee_detail.html", emp=emp, mgr=mgr, reports=reports, bal=bal, reqs=reqs,
                           can_decide=can_decide_leave(g.user, emp), today=t, team=workplace.team_of(db, emp),
                           resignation=workplace.resignation_current(db, emp["id"]),
                           cards=leave.type_cards(db, g.user, eid, t),
                           kit=__import__("hrms.claims", fromlist=["x"]).assets_of(db, g.user, eid),
                           journey={k: __import__("hrms.lifecycle", fromlist=["x"]).progress(db, eid, k) for k in ("onboarding", "offboarding")},
                           adj_log=leave.adjustment_log(db, g.user, eid) if is_hr(g.user) else [],
                           adj_types=[(k, v) for k, v in LEAVE_LABELS.items() if k != "lop"])


@bp.route("/employees/<int:eid>/edit", methods=["GET", "POST"])
@login_required
def employee_edit(eid):
    db = get_db()
    emp = employees.get_for(db, g.user, eid)
    if not is_hr(g.user) and g.user["id"] != emp["id"]:
        raise PermissionDenied("Only HR can edit someone else's record.")
    values = dict(emp)
    error_field = None
    if request.method == "POST":
        values = {**values, **form_data()}
        try:
            employees.update(db, g.user, eid, form_data())
            flash("Saved.", "ok")
            return redirect(url_for("pages.employee_detail", eid=eid))
        except AppError as e:
            flash(e.message, "error")
            error_field = e.field
    return render_template("employee_form.html", emp=emp, values=values, error_field=error_field,
                           managers=[m for m in employees.possible_managers(db) if m["id"] != emp["id"]],
                           departments=employees.departments(db))


@bp.post("/employees/<int:eid>/deactivate")
@login_required
def employee_deactivate(eid):
    try:
        n = employees.deactivate(get_db(), g.user, eid)
        msg = "Deactivated. They can't log in now, and their records are kept."
        if n:
            msg += f" {n} pending leave request(s) were cancelled."
        flash(msg, "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("pages.employee_detail", eid=eid))


@bp.post("/employees/<int:eid>/reactivate")
@login_required
def employee_reactivate(eid):
    try:
        employees.reactivate(get_db(), g.user, eid)
        flash("Reactivated. They can log in again.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("pages.employee_detail", eid=eid))


@bp.post("/account/password")
@login_required
def change_password():
    try:
        employees.set_password(get_db(), g.user, g.user["id"], request.form.get("current_password"),
                               request.form.get("new_password"))
        flash("Password changed.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("pages.employee_detail", eid=g.user["id"]))


# ----------------------------------------------------------------- attendance

@bp.route("/attendance")
@login_required
def attendance_today():
    db = get_db()
    t = today()
    day = request.args.get("date", t.isoformat())
    try:
        day_d = date.fromisoformat(day)
    except ValueError:
        day_d = t
    people = employees.search(db, g.user, status="active")
    if g.user["role"] == "employee":
        people = [p for p in people if p["id"] == g.user["id"]]
    marks = {r["employee_id"]: r["status"] for r in db.execute(
        "SELECT employee_id, status FROM attendance WHERE date = ?", (day_d.isoformat(),))}
    leave_today = {r["employee_id"]: r["leave_type"] for r in db.execute(
        "SELECT employee_id, leave_type FROM leave_requests WHERE status = 'approved' AND start_date <= ? AND end_date >= ?",
        (day_d.isoformat(), day_d.isoformat()))}
    from .leave_rules import holiday_dates, is_weekend
    hol = holiday_dates(db).get(day_d)
    ov = {r["employee_id"]: r for r in db.execute(
        "SELECT employee_id, action, name, reason FROM holiday_overrides WHERE date = ? AND removed_at IS NULL", (day_d.isoformat(),))}
    hol_work = {k for k, v in ov.items() if v["action"] == "work"}
    personal_off = {k: v["name"] for k, v in ov.items() if v["action"] == "off"}
    off = "Weekend" if is_weekend(day_d) else (hol or "")
    wfh_today = {r["employee_id"] for r in db.execute(
        "SELECT employee_id FROM wfh_requests WHERE date = ? AND status = 'approved'", (day_d.isoformat(),))}
    times = {r["employee_id"]: r for r in db.execute(
        "SELECT employee_id, check_in, check_out FROM attendance WHERE date = ?", (day_d.isoformat(),))}
    return render_template("attendance.html", people=people, marks=marks, leave_today=leave_today,
                           day=day_d, today=t, holiday=hol, weekend=is_weekend(day_d), times=times,
                           hol_work=hol_work, personal_off=personal_off,
                           late={p["id"] for p in people if p["id"] in times and times[p["id"]]["check_in"]
                                 and attendance.day_facts(p, times[p["id"]]["check_in"], None)["late"]},
                           statuses=attendance.STATUSES, card=attendance.today_card(db, g.user, t), off=off,
                           choices=attendance.OFF_DAY_CHOICES if off else attendance.CHOICES, wfh_today=wfh_today,
                           comp_left=len(attendance.comp_off_available(db, g.user["id"], t)))


@bp.post("/attendance/mark")
@login_required
def attendance_mark():
    db = get_db()
    day = request.form.get("date", today().isoformat())
    done, errors = 0, []
    # a form can send many people at once: status_<employee_id>=present
    items = [(k.split("_", 1)[1], v) for k, v in request.form.items() if k.startswith("status_") and v]
    for eid, status in items:
        try:
            attendance.mark(db, g.user, eid, day, status, today())
            done += 1
        except AppError as e:
            name = db.execute("SELECT name FROM employees WHERE id = ?", (eid,)).fetchone()
            errors.append(f"{name['name'] if name else eid}: {e.message}")
    if done:
        flash(f"Saved attendance for {done} {'person' if done == 1 else 'people'}.", "ok")
    for e in errors[:5]:
        flash(e, "error")
    if not items:
        flash("Pick a status for at least one person.", "error")
    return back("pages.attendance_today")


@bp.route("/attendance/<int:eid>")
@login_required
def attendance_month(eid):
    t = today()
    month = request.args.get("month", f"{t.year}-{t.month:02d}")
    try:
        y, m = (int(x) for x in month.split("-"))
    except ValueError:
        y, m = t.year, t.month
    db = get_db()
    view = attendance.month_view(db, g.user, eid, y, m, t)
    prev_m = f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"
    next_m = f"{y + 1}-01" if m == 12 else f"{y}-{m + 1:02d}"
    emp = employees.get(db, eid)
    can_edit = is_hr(g.user) or (emp["manager_id"] == g.user["id"])
    first = view["days"][0]["date"]
    last = view["days"][-1]["date"]
    log = [l for l in attendance.day_log(db, g.user, eid, first, last) if l["source"] != "clock"]
    fix_from = date.fromordinal(t.toordinal() - attendance.REGULARISE_DAYS_BACK).isoformat()
    return render_template("attendance_month.html", v=view, prev_m=prev_m, next_m=next_m, today=t,
                           can_edit=can_edit, is_me=eid == g.user["id"], log=log, fix_from=fix_from)


# ---------------------------------------------------------------------- leave

@bp.route("/leave")
@login_required
def leave_page():
    db = get_db()
    t = today()
    bal = leave.balances(db, g.user, g.user["id"], t)
    reqs = leave.list_for(db, g.user, "mine")
    others = employees.search(db, g.user, status="active") if is_hr(g.user) else []
    hols = [dict(r) for r in db.execute("SELECT date, name FROM holidays ORDER BY date")]
    return render_template("leave.html", bal=bal, reqs=reqs, today=t, others=others, holidays=hols,
                           picker=leave.picker_data(db, g.user, t), values=request.args,
                           cards=leave.type_cards(db, g.user, g.user["id"], t))


@bp.post("/employees/<int:eid>/leave-adjust")
@login_required
def leave_adjust(eid):
    try:
        leave.adjust(get_db(), g.user, eid, form_data(), today())
        flash("Leave balance updated. The change and reason are in the history below.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("pages.employee_detail", eid=eid) + "#leave-bucket")


@bp.post("/ai/try-again")
@login_required
def ai_retry():
    from .ai import llm
    if g.user["role"] != "hr_admin":
        abort(403)
    llm.resume()
    flash("AI is on again. If the key still doesn't work, it switches off by itself on the next try." if llm.enabled()
          else llm.status()["message"], "ok" if llm.enabled() else "error")
    return redirect(request.referrer or url_for("pages.dashboard"))


@bp.post("/leave-adjustments/<int:aid>/undo")
@login_required
def leave_adjust_undo(aid):
    db = get_db()
    row = db.execute("SELECT employee_id FROM leave_adjustments WHERE id = ?", (aid,)).fetchone()
    try:
        leave.remove_adjustment(db, g.user, aid, request.form.get("reason", ""), today())
        flash("Change undone. The balance is back to what it was without it.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("pages.employee_detail", eid=row["employee_id"]) + "#leave-bucket" if row else url_for("pages.dashboard"))


@bp.post("/leave/apply")
@login_required
def leave_apply():
    try:
        f = request.files.get("doctor_note")
        rid = leave.apply(get_db(), g.user, form_data(), today(), (f.filename, f.read()) if f and f.filename else None)
        r = leave.get_request(get_db(), rid)
        from . import approvals
        msg = approvals.sent_line(get_db(), g.user, today(), "Leave request")
        if r["status"] == "pending":
            msg += " The days are held from your balance until it's decided."
        if leave.needs_note(r) and not r["doctor_note"]:
            msg += " Sick leave over 2 days needs a doctor's note: add it from My requests."
        flash(msg, "celebrate")
        from . import moments
        moments.moment("sent", moments.leave_words(get_db(), rid, "request sent") if r["status"] == "pending"
                       else moments.leave_words(get_db(), rid, "approved"))
        return redirect(url_for("pages.leave_page"))
    except AppError as e:
        flash(e.message, "error")
        return redirect(url_for("pages.leave_page", **form_data()))


@bp.post("/leave/<int:rid>/doctor-note")
@login_required
def leave_note_upload(rid):
    f = request.files.get("doctor_note")
    try:
        if not f or not f.filename:
            raise ValidationError("Pick the doctor's note file first.", "doctor_note")
        leave.attach_note(get_db(), g.user, rid, (f.filename, f.read()))
        flash("Doctor's note attached.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return back("pages.leave_page")


@bp.route("/leave/<int:rid>/doctor-note")
@login_required
def leave_note_download(rid):
    from flask import send_file
    return send_file(leave.note_path(get_db(), g.user, rid), as_attachment=True,
                     download_name=f"doctors-note-{rid}" + leave.note_path(get_db(), g.user, rid).suffix)


@bp.route("/photos/<int:eid>")
@login_required
def photo(eid):
    from flask import send_file
    from . import accounts
    r = send_file(accounts.photo_path(get_db(), eid))
    r.headers["Cache-Control"] = "private, max-age=86400"
    return r


@bp.post("/employees/<int:eid>/photo")
@login_required
def photo_upload(eid):
    from . import accounts
    try:
        if request.form.get("remove") == "1":
            accounts.remove_photo(get_db(), g.user, eid)
            flash("Photo removed.", "ok")
        else:
            f = request.files.get("photo")
            accounts.set_photo(get_db(), g.user, eid, (f.filename, f.read()) if f and f.filename else None)
            flash("Looking good! Your new photo is up.", "celebrate" if eid == g.user["id"] else "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("pages.employee_detail", eid=eid))


def approval_counts(db, user) -> dict:
    """Pending requests of each kind for an approver, for the six tiles."""
    from . import claims as _claims, workplace
    return {"leave": len(leave.list_for(db, user, "team", "pending")),
            "wfh": len(workplace.wfh_list(db, user, "team", "pending")),
            "resignation": sum(1 for r in workplace.resignations_to_decide(db, user) if r["status"] == "pending"),
            **attendance.pending_counts(db, user), "expense": _claims.pending_count(db, user)}


@bp.route("/leave/approvals")
@login_required
def approvals():
    from . import access
    if not access.has(get_db(), g.user, "approve_requests"):
        raise PermissionDenied("You don't approve requests. HR can give you that access.")
    from . import workplace
    db = get_db()
    kind = request.args.get("kind", "leave")
    status = request.args.get("status", "pending")
    if status not in ("pending", "approved", "rejected", "cancelled", "accepted", "withdrawn", "all"):
        status = "pending"
    st = status if status != "all" else ""
    rows = wfh = res = []
    regs = cos = []
    if kind == "regularise":
        regs = attendance.regularise_list(db, g.user, "team", st if st in ("pending", "approved", "rejected", "cancelled") else "")
    elif kind == "compoff":
        cos = attendance.comp_off_list(db, g.user, "team", st if st in ("pending", "approved", "rejected", "cancelled") else "")
    elif kind == "wfh":
        wfh = workplace.wfh_list(db, g.user, "team", st)
    elif kind == "resignation":
        res = [r for r in workplace.resignations_to_decide(db, g.user) if not st or r["status"] == st or
               (st == "approved" and r["status"] == "accepted")]
    else:
        kind = "leave"
        rows = leave.list_for(db, g.user, "team", st)
    counts = approval_counts(db, g.user)
    return render_template("approvals.html", rows=rows, wfh=wfh, res=res, regs=regs, cos=cos, status=status,
                           kind=kind, counts=counts)


@bp.post("/leave/<int:rid>/<action>")
@login_required
def leave_action(rid, action):
    db = get_db()
    try:
        if action == "approve":
            leave.decide(db, g.user, rid, True, request.form.get("note", ""))
            flash("Approved.", "ok")
            from . import moments
            moments.moment("approved", moments.leave_words(db, rid, "approved"))
        elif action == "reject":
            leave.decide(db, g.user, rid, False, request.form.get("note", ""))
            flash("Rejected. The days are back in their balance.", "ok")
            from . import moments
            moments.moment("rejected", moments.leave_words(db, rid, "not approved"))
        elif action == "cancel":
            leave.cancel(db, g.user, rid, today())
            flash("Cancelled. The days are back in the balance.", "ok")
        else:
            abort(404)
    except AppError as e:
        flash(e.message, "error")
    return back("pages.leave_page")


@bp.route("/holidays")
@login_required
def holidays():
    from . import holidays as hol
    db, t = get_db(), today()
    ys = hol.years(db, t)
    try:
        year = int(request.args.get("year") or t.year)
    except ValueError:
        year = t.year
    can_manage = hol._can_manage(g.user)
    extra = {}
    if can_manage:
        extra = {"people": db.execute("SELECT id, name, department FROM employees WHERE is_active = 1 ORDER BY name").fetchall(),
                 "leads": db.execute("SELECT DISTINCT m.id, m.name FROM employees m JOIN employees e ON e.manager_id = m.id "
                                     "WHERE e.is_active = 1 ORDER BY m.name").fetchall(),
                 "depts": [r[0] for r in db.execute("SELECT DISTINCT department FROM employees WHERE is_active = 1 "
                                                    "AND COALESCE(department, '') != '' ORDER BY department")],
                 "groups": hol.override_groups(db, year)}
    mine = hol.overrides(db, year, g.user["id"])
    return render_template("holidays.html", rows=hol.for_year(db, year), year=year, years=ys, today=t,
                           values=request.args, can_manage=can_manage, mine=mine, **extra)


@bp.post("/holidays/changes")
@login_required
def holiday_override():
    from . import holidays as hol
    data = form_data()
    data["employee_ids"] = request.form.getlist("employee_ids")
    try:
        res = hol.override(get_db(), g.user, data, today())
        what = "is now a working day" if res["action"] == "work" else f"is now a day off ({res['name']})"
        msg = f"{res['date'].strftime('%d %b %Y')} {what} for {len(res['done'])} {'person' if len(res['done']) == 1 else 'people'}."
        if res["skipped"]:
            msg += " Left out: " + "; ".join(f"{n} {why}" for n, why in res["skipped"][:5]) + "."
        flash(msg, "ok" if res["done"] else "error")
        return redirect(url_for("pages.holidays", year=res["date"].year) + "#changes")
    except AppError as e:
        flash(e.message, "error")
        return redirect(url_for("pages.holidays") + "#changes")


@bp.post("/holidays/changes/<int:oid>/remove")
@login_required
def holiday_override_remove(oid):
    from . import holidays as hol
    try:
        hol.remove_override(get_db(), g.user, oid, today())
        flash("Removed for that person. Their calendar is back to the company list for that day.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect((request.referrer or url_for("pages.holidays")).split("#")[0] + "#changes")


@bp.post("/holidays/changes/remove-all")
@login_required
def holiday_override_remove_group():
    from . import holidays as hol
    try:
        n = hol.remove_group(get_db(), g.user, request.form.get("date", ""), request.form.get("action", ""),
                             request.form.get("reason", ""), today())
        flash(f"Undone for {n} {'person' if n == 1 else 'people'}.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect((request.referrer or url_for("pages.holidays")).split("#")[0] + "#changes")


@bp.post("/holidays/add")
@login_required
def holiday_add():
    from . import holidays as hol
    try:
        d = hol.add(get_db(), g.user, form_data())
        flash(f"Added. New leave requests now skip {d.strftime('%d %b %Y')}.", "ok")
        return redirect(url_for("pages.holidays", year=d.year))
    except AppError as e:
        flash(e.message, "error")
        return redirect(url_for("pages.holidays", **form_data()))


@bp.post("/holidays/<day>/delete")
@login_required
def holiday_delete(day):
    from . import holidays as hol
    try:
        hol.remove(get_db(), g.user, day)
        flash("Holiday removed.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("pages.holidays", year=day[:4]))


# ------------------------------------------------------------------------- AI

@bp.route("/assistant", methods=["GET", "POST"])
@login_required
def assistant():
    from .ai import llm, policy
    db = get_db()
    result, question = None, ""
    if request.method == "POST":
        question = request.form.get("question", "")
        try:
            result = policy.ask(db, g.user, question)
        except AppError as e:
            flash(e.message, "error")
    history = db.execute(
        "SELECT question, answer, section, answered, created_at FROM assistant_log WHERE employee_id = ? ORDER BY id DESC LIMIT 6",
        (g.user["id"],)).fetchall()
    doc = policy.load_policy()
    return render_template("assistant.html", result=result, question=question, history=history,
                           doc=doc, status=llm.status())


@bp.route("/screening", methods=["GET", "POST"])
@login_required
def screening_page():
    from .ai import llm, screening
    from .permissions import require_hr
    require_hr(g.user, "use resume screening")
    db = get_db()
    result = None
    if request.method == "POST":
        try:
            result = screening.run(db, force=request.form.get("force") == "1")
            if result.get("errors"):
                for e in result["errors"][:3]:
                    flash(e, "error")
        except AppError as e:
            flash(e.message, "error")
    if result is None:
        result = screening.cached(db)
    return render_template("screening.html", result=result, inputs=screening.load_inputs(), status=llm.status())
