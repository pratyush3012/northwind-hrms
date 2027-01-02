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
                r = payroll_run.mark_paid(db, g.user, rid, request.form.get("paid_on", ""), today(), request.form.get("reference", ""))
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
    from . import payouts
    items = payouts.salary_items(db, g.user, rid) if r["status"] != "draft" else []
    return render_template("payroll/run.html", r=r, res=res, q=q, depts=payroll_run.by_department(db, g.user, rid),
                           can_approve=can_approve, today=today(), status=payroll_run.STATUS, items=items,
                           counts=payouts.payout_counts(db, rid))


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


# ----------------------------------------------------------------- payouts inside a run
@bp.post("/runs/<int:rid>/payouts")
@login_required
def run_payouts(rid):
    _guard()
    from . import payouts
    db = get_db()
    act = request.form.get("do")
    try:
        if act == "pay":
            n = payouts.pay_pending(db, g.user, rid, request.form.get("paid_on", ""), request.form.get("reference", ""), today())
            flash(f"Marked {n} transfer{'s' if n != 1 else ''} as paid.", "ok")
            moments.moment("approved", "Salaries paid")
        elif act == "fail":
            payouts.fail_item(db, g.user, int(request.form.get("item", 0)), request.form.get("reason", ""))
            flash("Marked as failed. Fix the bank details, then try it again.", "ok")
        elif act == "retry":
            payouts.retry_item(db, g.user, int(request.form.get("item", 0)))
            flash("It's waiting to be paid again, and it's in the next bank file.", "ok")
    except (AppError, ValueError) as e:
        flash(getattr(e, "message", "That didn't work."), "error")
    return redirect(url_for("payroll.run_view", rid=rid) + "#payouts")


# ----------------------------------------------------------------- advances and loans
@bp.route("/advances", methods=["GET", "POST"])
@login_required
def advances():
    from . import payouts
    db = get_db()
    runner = payroll_run.can(db, g.user)
    if request.method == "POST":
        act = request.form.get("do")
        try:
            if act in ("approve", "reject"):
                payouts.decide_loan(db, g.user, int(request.form.get("id", 0)), act == "approve", request.form.get("note", ""), today())
                flash("Approved and paid out from the bank. It comes back through payroll." if act == "approve" else "Turned down.", "ok")
                moments.moment("approved" if act == "approve" else "rejected", "Advance " + ("approved" if act == "approve" else "turned down"))
            else:
                payouts.request_loan(db, g.user, request.form, today(), request.form.get("employee_id") if runner else None)
                flash("Request sent. Payroll will look at it.", "ok")
                moments.moment("sent", "Advance request sent")
        except (AppError, ValueError) as e:
            flash(getattr(e, "message", "That didn't work."), "error")
        return redirect(url_for("payroll.advances"))
    people = db.execute("SELECT id, name FROM employees WHERE is_active = 1 AND annual_ctc > 0 ORDER BY name").fetchall() if runner else []
    return render_template("payroll/advances.html", runner=runner, mine=payouts.loans(db, g.user, mine=True),
                           every=payouts.loans(db, g.user) if runner else [], people=people,
                           monthly=round((g.user["annual_ctc"] or 0) / 12), today=today())


# ----------------------------------------------------------------- full and final settlement
@bp.route("/settlements", methods=["GET", "POST"])
@login_required
def settlements():
    _guard()
    from . import payouts
    db = get_db()
    if request.method == "POST":
        try:
            sid = payouts.create_settlement(db, g.user, int(request.form.get("resignation_id", 0)), today())
            flash("Final settlement worked out as a draft.", "ok")
            return redirect(url_for("payroll.settlement_view", sid=sid))
        except (AppError, ValueError) as e:
            flash(getattr(e, "message", "That didn't work."), "error")
    return render_template("payroll/settlements.html", due=payouts.settleable(db, g.user, today()),
                           rows=payouts.settlements(db, g.user), today=today())


@bp.route("/settlements/<int:sid>", methods=["GET", "POST"])
@login_required
def settlement_view(sid):
    _guard()
    from . import payouts
    db = get_db()
    if request.method == "POST":
        act = request.form.get("do")
        try:
            if act == "refresh":
                payouts.refresh_settlement(db, g.user, sid)
                flash("Worked out again.", "ok")
            elif act == "approve":
                payouts.approve_settlement(db, g.user, sid, today())
                flash("Approved and posted to the books.", "ok")
                moments.moment("approved", "Final settlement approved")
            elif act == "paid":
                payouts.pay_settlement(db, g.user, sid, request.form.get("paid_on", ""), request.form.get("reference", ""), today())
                flash("Marked as paid.", "ok")
        except AppError as e:
            flash(e.message, "error")
        return redirect(url_for("payroll.settlement_view", sid=sid))
    try:
        s = payouts.settlement(db, g.user, sid)
    except AppError:
        abort(404)
    can_approve = s["status"] == "draft" and (s["created_by"] != g.user["id"] or not payroll_run.runners(db, exclude_id=g.user["id"]))
    return render_template("payroll/settlement.html", s=s, d=s["data"], can_approve=can_approve, today=today())


# ----------------------------------------------------------------- payslip PDFs, all of a run as a ZIP, yearly tax summary
def _int_arg(name, default=None):
    try:
        return int(request.args.get(name, default))
    except (TypeError, ValueError):
        abort(400)


@bp.get("/payslip.pdf")
@login_required
def payslip_pdf():
    from . import payroll, pdf
    db = get_db()
    eid, y, m = _int_arg("employee_id", g.user["id"]), _int_arg("year"), _int_arg("month")
    try:
        s = payroll.payslip(db, g.user, eid, y, m, today())
    except AppError as e:
        flash(e.message, "error")
        return redirect(url_for("more.payslips"))
    name = f"payslip-{s['employee']['emp_code']}-{y}-{m:02d}.pdf"
    return Response(pdf.payslip_pdf([s]), mimetype="application/pdf", headers={"Content-Disposition": f"attachment; filename={name}"})


@bp.get("/runs/<int:rid>/payslips.zip")
@login_required
def run_zip(rid):
    _guard()
    import io
    import zipfile
    from . import payroll, pdf
    db = get_db()
    r = payroll_run.run(db, g.user, rid)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for ln in payroll_run.lines(db, g.user, rid, per=100_000)["rows"]:
            s = payroll.payslip(db, g.user, ln["employee_id"], r["year"], r["month"], today())
            z.writestr(f"payslip-{ln['emp_code']}-{r['year']}-{r['month']:02d}.pdf", pdf.payslip_pdf([s]))
    return Response(buf.getvalue(), mimetype="application/zip",
                    headers={"Content-Disposition": f"attachment; filename=payslips-{r['year']}-{r['month']:02d}.zip"})


@bp.get("/tax")
@login_required
def tax():
    from . import payroll, pdf
    db = get_db()
    t = today()
    this_fy = t.year if t.month >= 4 else t.year - 1
    eid, fy = _int_arg("employee_id", g.user["id"]), _int_arg("fy", this_fy)
    if not this_fy - 3 <= fy <= this_fy:
        abort(404)
    try:
        s = payroll.tax_summary(db, g.user, eid, fy, t)
    except AppError as e:
        flash(e.message, "error")
        return redirect(url_for("more.payslips"))
    if request.args.get("format") == "pdf":
        return Response(pdf.tax_summary_pdf(s), mimetype="application/pdf",
                        headers={"Content-Disposition": f"attachment; filename=tax-summary-{s['employee']['emp_code']}-{fy}.pdf"})
    return render_template("payroll/tax.html", t=s, years=list(range(this_fy, this_fy - 3, -1)), eid=eid)
