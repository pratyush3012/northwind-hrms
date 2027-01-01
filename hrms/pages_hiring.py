"""Recruitment pages: the public career site, jobs and candidates inside the portal, referrals,
and the AI shortlist. Every permission check is in recruitment.py."""
from flask import Blueprint, flash, g, redirect, render_template, request, send_file, url_for

from . import employees, recruitment
from .auth import check_csrf, login_required
from .db import get_db
from .errors import ValidationError, AppError, PermissionDenied
from .permissions import HR, MANAGER, is_hr

bp = Blueprint("hiring", __name__)


def _form():
    return {k: v for k, v in request.form.items() if k not in ("csrf_token", "next", "website")}


def _upload():
    f = request.files.get("resume")
    if not f or not f.filename:
        return None
    return f.filename, f.read()


def _managers(db):
    return db.execute("""SELECT id, name, designation FROM employees WHERE is_active = 1 AND role IN (?, ?)
                         ORDER BY name""", (HR, MANAGER)).fetchall()


# ----------------------------------------------------------------- public career site (no login)
@bp.route("/careers")
def careers():
    return render_template("careers.html", jobs=recruitment.open_jobs(get_db()))


@bp.route("/careers/<int:job_id>", methods=["GET", "POST"])
def career_job(job_id):
    db = get_db()
    job = recruitment.job_get(db, job_id)
    if job["status"] != "open":
        return render_template("careers.html", jobs=recruitment.open_jobs(db),
                               notice="That job is closed now. Here's what's open."), 410
    error, field, values = None, None, {}
    if request.method == "POST":
        check_csrf()
        values = _form()
        if request.form.get("website"):        # hidden field only bots fill in
            return render_template("career_applied.html", job=job, name="there")
        try:
            from .security import client_ip, limit
            limit(f"apply:{client_ip()}", 20, 3600, "Too many applications from this network. Try again in an hour.")
            recruitment.apply(db, job_id, values, _upload(), "Career site")
            return render_template("career_applied.html", job=job, name=values.get("name", "").split(" ")[0])
        except AppError as e:
            error, field = e.message, e.field
    return render_template("career_job.html", job=job, reqs=recruitment.requirement_list(job),
                           error=error, field=field, values=values), (400 if error else 200)


# ----------------------------------------------------------------- jobs inside the portal
@bp.route("/hiring")
@login_required
def jobs():
    db = get_db()
    status = request.args.get("status", "")
    return render_template("jobs.html", jobs=recruitment.jobs_list(db, g.user, status), status=status,
                           counts=recruitment.hiring_counts(db, g.user),
                           referrals=recruitment.my_referrals(db, g.user), stages=recruitment.STAGES)


@bp.route("/hiring/new", methods=["GET", "POST"])
@login_required
def job_new():
    db = get_db()
    if not is_hr(g.user):
        raise PermissionDenied("Only HR can open a job.")
    values, error, field = {"employment_type": "Full time"}, None, None
    if request.method == "POST":
        values = _form()
        try:
            jid = recruitment.job_create(db, g.user, values)
            flash("Job is open. It's live on the career site now.", "celebrate")
            return redirect(url_for("hiring.job", job_id=jid))
        except AppError as e:
            error, field = e.message, e.field
    return render_template("job_form.html", values=values, error=error, field=field, managers=_managers(db),
                           types=recruitment.EMPLOYMENT_TYPES, job=None), (400 if error else 200)


@bp.route("/hiring/<int:job_id>/edit", methods=["GET", "POST"])
@login_required
def job_edit(job_id):
    db = get_db()
    if not is_hr(g.user):
        raise PermissionDenied("Only HR can edit a job.")
    job = recruitment.job_get(db, job_id)
    values, error, field = dict(job), None, None
    if request.method == "POST":
        values = {**values, **_form()}
        try:
            recruitment.job_update(db, g.user, job_id, values)
            flash("Job saved.", "ok")
            return redirect(url_for("hiring.job", job_id=job_id))
        except AppError as e:
            error, field = e.message, e.field
    return render_template("job_form.html", values=values, error=error, field=field, managers=_managers(db),
                           types=recruitment.EMPLOYMENT_TYPES, job=job), (400 if error else 200)


@bp.post("/hiring/<int:job_id>/status")
@login_required
def job_status(job_id):
    try:
        st = request.form.get("status", "")
        recruitment.job_set_status(get_db(), g.user, job_id, st)
        flash("Job closed. It's off the career site." if st == "closed" else "Job reopened.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("hiring.job", job_id=job_id))


@bp.route("/hiring/<int:job_id>")
@login_required
def job(job_id):
    db = get_db()
    job = recruitment.job_for(db, g.user, job_id)
    if not recruitment.can_see_candidates(g.user, job):
        return render_template("job_public.html", job=job, reqs=recruitment.requirement_list(job), values=request.args)
    from .ai import llm, shortlist
    rows = recruitment.applicants_for(db, g.user, job_id)
    board = {s: [] for s in recruitment.STAGES}
    for a in rows:
        board[a["stage"]].append({**dict(a), "suggestion": shortlist.suggestion(a["ai_score"]),
                                  "kw": recruitment.keyword_match(recruitment.requirement_list(job), a["resume_text"])})
    unscreened = sum(1 for a in rows if a["stage"] in ("applied", "shortlisted") and not a["ai_result"])
    picks = sum(1 for a in board["applied"] if a["suggestion"] == "Shortlist")
    return render_template("job_board.html", job=job, reqs=recruitment.requirement_list(job), board=board,
                           stages=recruitment.STAGES, sources=recruitment.SOURCES, ai=llm.status(),
                           unscreened=unscreened, picks=picks, total=len(rows), values=request.args)


@bp.post("/hiring/<int:job_id>/refer")
@login_required
def refer(job_id):
    db = get_db()
    try:
        recruitment.job_for(db, g.user, job_id)
        recruitment.apply(db, job_id, _form(), _upload(), "Referral", referred_by=g.user["id"], by_user=g.user)
        flash("Thanks for the referral. HR will take it from here, and you can follow it on the Hiring page.", "celebrate")
        return redirect(url_for("hiring.jobs"))
    except AppError as e:
        flash(e.message, "error")
        return redirect(url_for("hiring.job", job_id=job_id, **{k: v for k, v in _form().items() if k != "resume_text"}))


@bp.post("/hiring/<int:job_id>/add")
@login_required
def add_candidate(job_id):
    db = get_db()
    try:
        if not is_hr(g.user):
            raise PermissionDenied("Only HR adds candidates.")
        data = _form()
        src = data.get("source", "")
        ref = None
        if src == "Referral" and data.get("referred_by"):
            ref = employees.get(db, int(data["referred_by"]) if data["referred_by"].isdigit() else 0)["id"]
        aid = recruitment.apply(db, job_id, data, _upload(), src, referred_by=ref, by_user=g.user)
        flash("Candidate added.", "ok")
        return redirect(url_for("hiring.candidate", aid=aid))
    except AppError as e:
        flash(e.message, "error")
        return redirect(url_for("hiring.job", job_id=job_id, **{k: v for k, v in _form().items() if k != "resume_text"}) + "#add")


@bp.post("/hiring/<int:job_id>/shortlist")
@login_required
def ai_shortlist(job_id):
    from .ai import shortlist
    try:
        out = shortlist.shortlist_job(get_db(), g.user, job_id, force=request.form.get("force") == "1")
        msg = f"AI screened {out['screened']} candidate{'' if out['screened'] == 1 else 's'}."
        if out["errors"]:
            msg += " Some couldn't be screened: " + "; ".join(out["errors"][:3])
        flash(msg, "ok" if not out["errors"] else "error")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("hiring.job", job_id=job_id))


@bp.post("/hiring/<int:job_id>/accept")
@login_required
def accept_picks(job_id):
    from .ai import shortlist
    try:
        n = shortlist.accept_suggestions(get_db(), g.user, job_id)
        flash(f"{n} candidate{'' if n == 1 else 's'} moved to Shortlisted.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("hiring.job", job_id=job_id))


# ----------------------------------------------------------------- one candidate
@bp.route("/candidates/<int:aid>")
@login_required
def candidate(aid):
    db = get_db()
    a = recruitment.applicant_get(db, g.user, aid)
    job = recruitment.job_get(db, a["job_id"])
    from .ai import llm, shortlist
    ai = recruitment.ai_result(a)
    allowed = [s for s in recruitment.STAGES if s != a["stage"] and
               (is_hr(g.user) or (a["stage"], s) in recruitment.MANAGER_MOVES)]
    return render_template("candidate.html", a=a, job=job, ai=ai, suggestion=shortlist.suggestion(a["ai_score"]),
                           kw=recruitment.keyword_match(recruitment.requirement_list(job), a["resume_text"]),
                           notes=recruitment.notes_for(db, aid), stages=recruitment.STAGES, allowed=allowed,
                           ai_status=llm.status())


@bp.post("/candidates/<int:aid>/move")
@login_required
def candidate_move(aid):
    try:
        st = request.form.get("stage", "")
        recruitment.move(get_db(), g.user, aid, st)
        flash(f"Moved to {recruitment.STAGES.get(st, st)}.", "celebrate" if st == "hired" else "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("hiring.candidate", aid=aid))


@bp.post("/candidates/<int:aid>/note")
@login_required
def candidate_note(aid):
    try:
        recruitment.add_note(get_db(), g.user, aid, request.form.get("body"))
        flash("Feedback added.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("hiring.candidate", aid=aid))


@bp.post("/candidates/<int:aid>/screen")
@login_required
def candidate_screen(aid):
    from .ai import shortlist
    db = get_db()
    try:
        if not is_hr(g.user):
            raise PermissionDenied("Only HR runs the AI screen.")
        a = recruitment.applicant_get(db, g.user, aid)
        shortlist.screen_applicant(db, recruitment.job_get(db, a["job_id"]), a, force=True)
        flash("AI screen done. Check each quote before you decide.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("hiring.candidate", aid=aid))


@bp.route("/candidates/<int:aid>/resume")
@login_required
def candidate_resume(aid):
    path, name = recruitment.resume_path(get_db(), g.user, aid)
    return send_file(path, as_attachment=True, download_name=name)


# ----------------------------------------------------------------- fit and CTC check
@bp.route("/talent", methods=["GET", "POST"])
@login_required
def talent():
    """HR drops in any resume: does it suit Northwind, which roles fit, what CTC to offer."""
    from .ai import llm
    from .ai import talent as talent_ai
    db = get_db()
    if not is_hr(g.user):
        raise PermissionDenied("Only HR can run the fit and CTC check.")
    result, error, text, source, kw = None, None, "", None, None
    aid = request.values.get("applicant_id", "")
    try:
        if aid:
            a = recruitment.applicant_get(db, g.user, int(aid) if aid.isdigit() else 0)
            text, source = a["resume_text"], f"{a['name']}, applied for {a['job_title']}"
        if request.method == "POST":
            f = request.files.get("resume")
            if f and f.filename:
                text, source = recruitment.resume_text_only(db, f.filename, f.read()), f.filename
            elif request.form.get("resume_text", "").strip():
                text, source = request.form["resume_text"], "Pasted text"
            if not text:
                raise ValidationError("Attach a resume or paste its text.", "resume")
        if text:
            kw = talent_ai.keyword_jobs(db, text)
            if llm.enabled():
                result = talent_ai.assess(db, text, force=request.form.get("force") == "1")
    except AppError as e:
        error = e.message
    return render_template("talent.html", result=result, error=error, source=source, kw=kw, aid=aid,
                           ai=llm.status(), catalogue=talent_ai.role_catalogue(db), lakh=talent_ai.lakh,
                           has_text=bool(text)), (400 if error and request.method == "POST" else 200)


# ----------------------------------------------------------------- who can do what
@bp.route("/access")
@login_required
def access():
    from . import access as acc
    from .config import today
    db = get_db()
    u = g.user
    delegable = [p for p, (_, d, _) in acc.PERMS.items() if d and acc.has(db, u, p)] if not is_hr(u) else []
    if is_hr(u):
        people = db.execute("SELECT id, name, role FROM employees WHERE is_active = 1 AND role != 'hr_admin' ORDER BY name").fetchall()
    else:
        below = acc.tree(db, u["id"])
        people = [p for p in db.execute("SELECT id, name, role FROM employees WHERE is_active = 1 ORDER BY name").fetchall()
                  if p["id"] in below]
        if not people:
            delegable = []
    return render_template("access.html", perms=acc.PERMS, matrix=acc.matrix(db), mine=acc.my_access(db, u),
                           delegable=delegable, people=people, grants=acc.all_grants(db, u),
                           plog=acc.log(db) if is_hr(u) else [], today=today())


@bp.post("/access/role")
@login_required
def access_role():
    from . import access as acc
    try:
        acc.set_role_perm(get_db(), g.user, request.form.get("role", ""), request.form.get("perm", ""),
                          request.form.get("allowed") == "1",
                          request.form.get("reason") or "Changed in the roles table")
        flash("Saved. Everyone with that role has the change now.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("hiring.access"))


@bp.post("/access/grant")
@login_required
def access_grant():
    from . import access as acc
    try:
        eid = int(request.form.get("employee_id") or 0)
        acc.grant(get_db(), g.user, eid, _form())
        flash("Access saved. It works straight away and is in the log.", "ok")
    except (ValueError, TypeError):
        flash("Pick a person.", "error")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("hiring.access"))


@bp.post("/access/grant/<int:gid>/revoke")
@login_required
def access_revoke(gid):
    from . import access as acc
    try:
        acc.revoke(get_db(), g.user, gid, request.form.get("reason", ""))
        flash("Taken back.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("hiring.access"))
