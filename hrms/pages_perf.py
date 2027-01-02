"""Pages for goals, reviews and HR reports. Checks live in performance.py and reports.py."""
from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for

from . import employees, performance, reports
from .auth import login_required
from .config import today
from .db import get_db
from .errors import AppError, PermissionDenied
from .permissions import is_hr

bp = Blueprint("perf", __name__)


def _form():
    return {k: v for k, v in request.form.items() if k not in ("csrf_token", "next")}


def _cycle_id():
    db = get_db()
    cid = request.values.get("cycle", type=int)
    if cid:
        return performance.cycle(db, cid)
    return performance.current_cycle(db)


@bp.route("/reviews")
@login_required
def reviews():
    db = get_db()
    c = _cycle_id()
    if not c:
        return render_template("reviews.html", c=None, cycles=[], ratings=performance.RATINGS, today=today())
    me_goals = performance.goals(db, g.user, g.user["id"], c["id"])
    me_review = performance.review(db, g.user, g.user["id"], c["id"])
    team = performance.team_status(db, g.user, c["id"])
    return render_template("reviews.html", c=c, cycles=performance.cycles(db), goals=me_goals, review=me_review, team=team,
                           score=performance.goal_score(me_goals), ratings=performance.RATINGS,
                           states=performance.GOAL_STATES, dist=performance.distribution(db, c["id"]) if is_hr(g.user) else [],
                           today=today())


@bp.route("/reviews/<int:cid>/people/<int:eid>")
@login_required
def review_person(cid, eid):
    db = get_db()
    emp = employees.get(db, eid)
    if not emp:
        abort(404)
    try:
        c = performance.cycle(db, cid)
        gs = performance.goals(db, g.user, eid, cid)
        r = performance.review(db, g.user, eid, cid)
    except AppError as e:
        flash(e.message, "error")
        return redirect(url_for("perf.reviews"))
    return render_template("review_person.html", c=c, emp=emp, goals=gs, review=r, score=performance.goal_score(gs),
                           ratings=performance.RATINGS, states=performance.GOAL_STATES, today=today())


@bp.post("/reviews/cycles")
@login_required
def cycle_new():
    try:
        performance.create_cycle(get_db(), g.user, _form())
        flash("Review cycle opened. Everyone can add goals and write their self review now.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("perf.reviews"))


@bp.post("/reviews/cycles/<int:cid>/close")
@login_required
def cycle_close(cid):
    try:
        performance.close_cycle(get_db(), g.user, cid)
        flash("Cycle closed. Goals and reviews are now read only.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("perf.reviews", cycle=cid))


@bp.post("/reviews/<int:cid>/people/<int:eid>/goals")
@login_required
def goal_add(cid, eid):
    try:
        performance.add_goal(get_db(), g.user, eid, cid, _form())
        flash("Goal added.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(request.referrer or url_for("perf.reviews"))


@bp.post("/goals/<int:gid>")
@login_required
def goal_update(gid):
    try:
        performance.update_goal(get_db(), g.user, gid, _form())
        flash("Goal updated.", "ok")
        if request.form.get("status") == "done" or request.form.get("progress") == "100":
            from . import moments
            moments.moment("goal")
    except AppError as e:
        flash(e.message, "error")
    return redirect(request.referrer or url_for("perf.reviews"))


@bp.post("/reviews/<int:cid>/self")
@login_required
def self_review(cid):
    try:
        performance.self_review(get_db(), g.user, cid, _form(), today())
        flash("Self review saved. Your manager reviews next.", "ok")
        from . import moments
        moments.moment("sent", "Self review saved")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("perf.reviews", cycle=cid))


@bp.post("/reviews/<int:cid>/people/<int:eid>/<stage>")
@login_required
def review_stage(cid, eid, stage):
    db = get_db()
    try:
        if stage == "manager":
            performance.manager_review(db, g.user, eid, cid, _form(), today())
            flash("Review saved. HR sets the final rating.", "ok")
        elif stage == "final":
            performance.finalise(db, g.user, eid, cid, _form(), today())
            flash("Final rating saved.", "ok")
        else:
            abort(404)
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("perf.review_person", cid=cid, eid=eid))


# ----------------------------------------------------------------- reports

@bp.route("/reports")
@login_required
def reports_page():
    db = get_db()
    name = request.args.get("r", "headcount")
    params = {k: request.args.get(k) for k in ("year", "month", "cycle") if request.args.get(k)}
    try:
        rep = reports.build(db, g.user, name, today(), **params)
    except PermissionDenied as e:
        flash(e.message, "error")
        return redirect(url_for("pages.dashboard"))
    except AppError as e:
        flash(e.message, "error")
        return redirect(url_for("perf.reports_page"))
    if request.args.get("format") == "csv":
        return Response(reports.to_csv(rep), mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename=northwind-{name}-report.csv"})
    return render_template("reports.html", rep=rep, names=reports.REPORTS, params=params, today=today(),
                           cycles=performance.cycles(db))
