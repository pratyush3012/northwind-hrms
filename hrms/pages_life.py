"""Pages for joining and exit: checklists, documents and letters. Checks live in lifecycle.py."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, send_file, url_for

from . import employees, lifecycle
from .auth import login_required
from .config import today
from .db import get_db
from .errors import AppError, PermissionDenied
from .permissions import is_hr

bp = Blueprint("life", __name__)


def _back(default, **kw):
    ref = request.form.get("next") or request.referrer
    if ref and ref.startswith(request.host_url):
        return redirect(ref)
    return redirect(url_for(default, **kw))


# ----------------------------------------------------------------- checklists

@bp.route("/joining-and-exit")
@login_required
def board():
    db = get_db()
    kind = "offboarding" if request.args.get("kind") == "offboarding" else "onboarding"
    try:
        rows = lifecycle.board(db, g.user, kind, today())
    except PermissionDenied:
        return redirect(url_for("life.checklist", eid=g.user["id"]))
    people = db.execute("SELECT id, name FROM employees WHERE is_active = 1 ORDER BY name").fetchall() if is_hr(g.user) else []
    return render_template("life_board.html", rows=rows, kind=kind, today=today(), people=people)


@bp.route("/employees/<int:eid>/checklist")
@login_required
def checklist(eid):
    db = get_db()
    emp = employees.get(db, eid)
    if not emp:
        abort(404)
    lists = {}
    try:
        for kind in ("onboarding", "offboarding"):
            got = lifecycle.items(db, g.user, eid, kind)
            if got:
                lists[kind] = got
    except PermissionDenied as e:
        flash(e.message, "error")
        return redirect(url_for("pages.dashboard"))
    kit = db.execute("SELECT tag, name FROM assets WHERE assigned_to = ? AND status = 'assigned'", (eid,)).fetchall()
    return render_template("life_checklist.html", emp=emp, lists=lists, kit=kit, today=today())


@bp.post("/checklist/<int:item_id>/toggle")
@login_required
def toggle(item_id):
    try:
        done = lifecycle.toggle(get_db(), g.user, item_id, today(), request.form.get("note", ""))
        flash("Step done." if done else "Step opened again.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return _back("life.board")


@bp.post("/joining-and-exit/start")
@login_required
def start_exit_any():
    return start_exit(request.form.get("eid", type=int) or 0)


@bp.post("/employees/<int:eid>/offboarding")
@login_required
def start_exit(eid):
    from datetime import date
    try:
        raw = request.form.get("last_day", "")
        try:
            lwd = date.fromisoformat(raw)
        except ValueError:
            raise lifecycle.ValidationError("Pick the last working day.", "last_day")
        made = lifecycle.start(get_db(), g.user, eid, "offboarding", lwd)
        flash("Exit checklist started." if made else "The exit checklist was already there.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return redirect(url_for("life.checklist", eid=eid))


# ----------------------------------------------------------------- documents

@bp.route("/documents", methods=["GET", "POST"])
@login_required
def documents():
    db = get_db()
    eid = request.values.get("eid", type=int) or g.user["id"]
    if request.method == "POST":
        f = request.files.get("file")
        try:
            lifecycle.upload(db, g.user, eid, request.form.get("kind", ""), (f.filename, f.read()) if f and f.filename else None)
            flash("Uploaded. HR will check it." if not is_hr(g.user) else "Uploaded and marked as checked.", "ok")
        except AppError as e:
            flash(e.message, "error")
        return redirect(url_for("life.documents", eid=eid if eid != g.user["id"] else None))
    tab = request.args.get("tab", "mine")
    try:
        if is_hr(g.user) and tab == "review":
            rows = lifecycle.documents(db, g.user, None, request.args.get("status", "submitted"))
            emp = None
        else:
            rows = lifecycle.documents(db, g.user, eid)
            emp = employees.get(db, eid)
            tab = "mine"
    except AppError as e:
        flash(e.message, "error")
        return redirect(url_for("life.documents"))
    have = {r["kind"] for r in rows if r["status"] != "rejected"} if emp else set()
    return render_template("life_documents.html", rows=rows, emp=emp, tab=tab, kinds=lifecycle.DOC_KINDS, have=have,
                           status=request.args.get("status", "submitted"))


@bp.post("/documents/<int:did>/<action>")
@login_required
def document_action(did, action):
    if action not in ("verify", "reject"):
        abort(404)
    try:
        lifecycle.check(get_db(), g.user, did, action == "verify", request.form.get("note", ""))
        flash("Marked as checked." if action == "verify" else "Sent back with your note.", "ok")
    except AppError as e:
        flash(e.message, "error")
    return _back("life.documents")


@bp.route("/documents/<int:did>/file")
@login_required
def document_file(did):
    try:
        path, name = lifecycle.document_path(get_db(), g.user, did)
    except AppError:
        abort(404)
    return send_file(path, download_name=name)


# ----------------------------------------------------------------- letters

@bp.route("/letters", methods=["GET", "POST"])
@login_required
def letters():
    db = get_db()
    if request.method == "POST":
        eid = request.form.get("employee_id", type=int) or g.user["id"]
        try:
            lid = lifecycle.issue(db, g.user, eid, request.form.get("kind", ""), today(), request.form.get("purpose", ""))
            return redirect(url_for("life.letter", lid=lid))
        except AppError as e:
            flash(e.message, "error")
        return redirect(url_for("life.letters"))
    rows = lifecycle.letters(db, g.user, None if is_hr(g.user) else g.user["id"])
    people = db.execute("SELECT id, name FROM employees ORDER BY is_active DESC, name").fetchall() if is_hr(g.user) else []
    return render_template("life_letters.html", rows=rows, people=people, kinds=lifecycle.LETTERS)


@bp.route("/letters/<int:lid>")
@login_required
def letter(lid):
    try:
        l = lifecycle.letter(get_db(), g.user, lid)
    except AppError:
        abort(404)
    return render_template("letter_print.html", l=l, f=l["facts"])
