"""Payroll pages: runs, one run's register, salary structures and payroll reports.
Every rule lives in payroll_run.py; these only read the form and show the result."""
import calendar

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for

from . import moments, payroll_run
from .auth import login_required
from .config import today
from .db import get_db
from .errors import AppError

bp = Blueprint("payroll", __name__, url_prefix="/payroll")


def _guard():
    if not payroll_run.can(get_db(), g.user):
        abort(403)


def _csv(text, name):
    return Response(text, mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={name}"})


@bp.app_context_processor
def _pay_ctx():
    if g.get("user") is None:
        return {}
    return {"can_payroll": payroll_run.can(get_db(), g.user)}


@bp.route("", methods=["GET", "POST"])
@login_required
def home():
    _guard()
    db = get_db()
    if request.method == "POST":
        try:
            y, m = (int(x) for x in request.form.get("period", "").split("-"))
        except ValueError:
            flash("Pick a month.", "error")
            return redirect(url_for("payroll.home"))
        try:
            rid = payroll_run.create_run(db, g.user, y, m, today())
            r = payroll_run.run(db, g.user, rid)
            others = [p["name"] for p in payroll_run.runners(db, exclude_id=g.user["id"])[:2]]
            flash(f"{r['label']} payroll is ready as a draft for {r['people']} people." +
                  (f" {' or '.join(others)} can approve it." if others else ""), "ok")
            moments.moment("sent", f"{r['label']} payroll drafted")
            return redirect(url_for("payroll.run_view", rid=rid))
        except AppError as e:
            flash(e.message, "error")
    t = today()
    return render_template("payroll/home.html", runs=payroll_run.runs(db, g.user), trend=payroll_run.trend(db, g.user),
                           open=[(y, m, f"{calendar.month_name[m]} {y}") for y, m in payroll_run.open_months(db, t)],
                           structures=payroll_run.structures(db), today=t)


@bp.route("/runs/<int:rid>", methods=["GET", "POST"])
@login_required
def run_view(rid):
    _guard()
    db = get_db()
    if request.method == "POST":
        act = request.form.get("do")
        try:
            if act == "recalculate":
                payroll_run.recalculate(db, g.user, rid)
                flash("Worked out again with today's attendance and salaries.", "ok")
            elif act == "approve":
                r = payroll_run.approve(db, g.user, rid, today())
                flash(f"{r['label']} payroll approved and posted to the books. Payslips are final now.", "ok")
                moments.moment("approved", f"{r['label']} payroll approved")
            elif act == "paid":
                r = payroll_run.mark_paid(db, g.user, rid, request.form.get("paid_on", ""), today())
                flash(f"{r['label']} salaries marked as paid from the bank.", "ok")
                moments.moment("approved", "Salaries paid")
            elif act == "delete":
                payroll_run.delete_run(db, g.user, rid)
                flash("Draft deleted.", "ok")
                return redirect(url_for("payroll.home"))
        except AppError as e:
            flash(e.message, "error")
        return redirect(url_for("payroll.run_view", rid=rid))
    try:
        r = payroll_run.run(db, g.user, rid)
    except AppError:
        abort(404)
    fmt = request.args.get("format")
    try:
        if fmt == "csv":
            return _csv(payroll_run.register_csv(db, g.user, rid), f"payroll-{r['year']}-{r['month']:02d}.csv")
        if fmt == "bank":
            return _csv(payroll_run.bank_csv(db, g.user, rid), f"salary-transfer-{r['year']}-{r['month']:02d}.csv")
    except AppError as e:
        flash(e.message, "error")
        return redirect(url_for("payroll.run_view", rid=rid))
    q = request.args.get("q", "").strip()
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    res = payroll_run.lines(db, g.user, rid, q, page)
    can_approve = r["status"] == "draft" and (r["created_by"] != g.user["id"] or not payroll_run.runners(db, exclude_id=g.user["id"]))
    return render_template("payroll/run.html", r=r, res=res, q=q, depts=payroll_run.by_department(db, g.user, rid),
                           can_approve=can_approve, today=today(), status=payroll_run.STATUS)


@bp.route("/structures", methods=["GET", "POST"])
@bp.route("/structures/<int:sid>", methods=["GET", "POST"])
@login_required
def structures(sid=None):
    _guard()
    db = get_db()
    draft = {}
    if request.method == "POST":
        draft = {k: v for k, v in request.form.items() if k != "csrf_token"}
        try:
            if request.form.get("do") == "assign":
                n = payroll_run.assign(db, g.user, request.form.get("structure_id"), request.form.getlist("employee_ids"))
                flash(f"Moved {n} {'person' if n == 1 else 'people'}. Their next payslip uses the new split.", "ok")
            else:
                new = payroll_run.save_structure(db, g.user, draft, sid)
                flash("Structure saved.", "ok")
                return redirect(url_for("payroll.structures", sid=new))
            return redirect(url_for("payroll.structures", sid=sid) if sid else url_for("payroll.structures"))
        except AppError as e:
            flash(e.message, "error")
    current = None
    if sid:
        try:
            current = payroll_run.structure(db, sid)
        except AppError:
            abort(404)
    people = db.execute("""SELECT e.id, e.name, e.department, e.annual_ctc, s.name AS structure FROM employees e
                           LEFT JOIN employee_structures es ON es.employee_id = e.id LEFT JOIN salary_structures s ON s.id = es.structure_id
                           WHERE e.is_active = 1 AND e.annual_ctc > 0 ORDER BY e.name""").fetchall()
    default = next((s["name"] for s in payroll_run.structures(db) if s["is_default"]), "Standard")
    example = payroll_run.split(current or payroll_run.structure_for(db, 0), 100000)
    return render_template("payroll/structures.html", rows=payroll_run.structures(db), current=current, draft=draft,
                           people=people, default=default, example=example, pf_modes=payroll_run.PF_MODES,
                           pt_states=payroll_run.PT_STATES)


@bp.route("/reports")
@login_required
def reports():
    _guard()
    db = get_db()
    runs = [r for r in payroll_run.runs(db, g.user) if r["status"] != "draft"]
    rid = request.args.get("run", type=int) or (runs[0]["id"] if runs else None)
    stat = payroll_run.statutory(db, g.user)
    if request.args.get("format") == "csv":
        import csv
        import io
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Month", "PF (employee and employer)", "ESI (employee and employer)", "Income tax held back", "Professional tax",
                    "PF and ESI due", "Income tax due", "Professional tax due"])
        for s in stat:
            w.writerow([s["label"], s["pf"], s["esi"], s["tds"], s["pt"], s["due_pf"], s["due_tds"], s["due_pt"]])
        return _csv(buf.getvalue(), "payroll-statutory.csv")
    return render_template("payroll/reports.html", runs=runs, rid=rid, stat=stat, trend=payroll_run.trend(db, g.user),
                           depts=payroll_run.by_department(db, g.user, rid) if rid else [],
                           sel=payroll_run.run(db, g.user, rid) if rid else None, today=today())
