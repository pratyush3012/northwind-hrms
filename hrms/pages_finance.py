"""Finance pages: overview, entries, receipts, accounts and ledgers, budgets and reports.
Every check lives in finance.py; these only read the form and show the result."""
from datetime import date

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for

from . import finance
from .auth import login_required
from .config import today
from .db import get_db
from .errors import AppError, PermissionDenied

bp = Blueprint("finance", __name__, url_prefix="/finance")


def _form():
    return {k: v for k, v in request.form.items() if k not in ("csrf_token", "next")}


def _page():
    try:
        return max(1, int(request.args.get("page", 1)))
    except ValueError:
        return 1


def _guard(perm="view_finance"):
    if not finance.can(get_db(), g.user, perm):
        abort(403)


@bp.app_context_processor
def _fin_ctx():
    if g.get("user") is None:
        return {}
    db = get_db()
    return {"fin": {"view": finance.can(db, g.user, "view_finance"), "post": finance.can(db, g.user, "post_finance"),
                    "approve": finance.can(db, g.user, "approve_finance"),
                    "pending": finance.pending_count(db, g.user)},
            "paise": lambda p: finance.rupees(p)}


@bp.route("")
@login_required
def overview():
    _guard()
    db = get_db()
    return render_template("finance/overview.html", o=finance.overview(db, g.user, today()), today=today())


@bp.route("/entries", methods=["GET", "POST"])
@login_required
def entries():
    _guard()
    db = get_db()
    draft = {}
    if request.method == "POST":
        draft = _form()
        try:
            tid = finance.record(db, g.user, draft, today())
            t = finance.get(db, g.user, tid)
            from . import moments
            if t["status"] == "approved":
                flash(f"{t['ref_no']} recorded and counted.", "ok")
                moments.moment("approved", f"{finance.KINDS[t['kind']]} recorded")
            else:
                names = ", ".join(a["name"] for a in finance.approvers(db, exclude_id=g.user["id"])[:2])
                flash(f"{t['ref_no']} sent for approval{(' to ' + names) if names else ''}.", "ok")
                moments.moment("sent", f"{finance.KINDS[t['kind']]} sent for approval")
            return redirect(url_for("finance.entries"))
        except AppError as e:
            flash(e.message, "error")
    f = {k: request.args.get(k, "") for k in ("status", "kind", "account", "start", "end", "q")}
    try:
        res = finance.search(db, g.user, f, _page())
    except AppError as e:
        flash(e.message, "error")
        res = finance.search(db, g.user, {}, 1)
    if request.args.get("format") == "csv":
        allr = finance.search(db, g.user, f, 1)
        rows = []
        for p in range(1, allr["pages"] + 1):
            rows += finance.search(db, g.user, f, p)["rows"]
        csv = finance.to_csv(["Ref", "Date", "Kind", "Description", "Party", "Debit", "Credit", "Amount", "Status"],
                             [[r["ref_no"], r["date"], r["kind"], r["description"], r["party"] or "", r["debit_name"], r["credit_name"],
                               f"{r['amount'] / 100:.2f}", r["status"]] for r in rows])
        return Response(csv, mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=finance-entries.csv"})
    return render_template("finance/entries.html", res=res, f=f, draft=draft, today=today(),
                           income=finance.accounts(db, ("income",)), expense=finance.accounts(db, ("expense",)),
                           money=finance.accounts(db, ("asset",)), payable=finance.accounts(db, ("liability",)),
                           every=finance.accounts(db), kinds=finance.KINDS)


@bp.route("/entries/<int:tid>", methods=["GET", "POST"])
@login_required
def entry(tid):
    _guard()
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action")
        try:
            from . import moments
            if action in ("approve", "reject"):
                t = finance.decide(db, g.user, tid, action == "approve", request.form.get("note", ""))
                flash(f"{t['ref_no']} {'approved' if action == 'approve' else 'rejected'}.", "ok")
                moments.moment("approved" if action == "approve" else "rejected",
                               f"{finance.KINDS[t['kind']]} {'approved' if action == 'approve' else 'not approved'}")
            elif action == "void":
                finance.void(db, g.user, tid, request.form.get("reason", ""))
                flash("Voided. It no longer counts in the books.", "ok")
            return redirect(url_for("finance.entry", tid=tid))
        except AppError as e:
            flash(e.message, "error")
    t = finance.get(db, g.user, tid)
    rec = db.execute("SELECT id, receipt_no FROM fin_receipts WHERE txn_id = ?", (tid,)).fetchone()
    return render_template("finance/entry.html", t=t, rec=rec, kinds=finance.KINDS,
                           own=t["employee_id"] == g.user["id"] and bool(finance.approvers(db, exclude_id=g.user["id"])))


@bp.route("/approvals")
@login_required
def approvals():
    _guard("approve_finance")
    return redirect(url_for("finance.entries", status="pending"))


@bp.route("/receipts", methods=["GET", "POST"])
@login_required
def receipts():
    _guard()
    db = get_db()
    draft = {}
    if request.method == "POST":
        draft = _form()
        try:
            rid = finance.take_payment(db, g.user, draft, today())
            r = finance.receipt(db, g.user, rid)
            flash(f"Receipt {r['receipt_no']} issued.", "ok")
            from . import moments
            moments.moment("approved", "Payment received")
            return redirect(url_for("finance.receipt_view", rid=rid))
        except AppError as e:
            flash(e.message, "error")
    return render_template("finance/receipts.html", res=finance.receipts(db, g.user, request.args.get("q", ""), _page()),
                           draft=draft, modes=finance.MODES, today=today(), q=request.args.get("q", ""),
                           income=finance.accounts(db, ("income",)))


@bp.route("/receipts/<int:rid>")
@login_required
def receipt_view(rid):
    _guard()
    r = finance.receipt(get_db(), g.user, rid)
    return render_template("finance/receipt.html", r=r, modes=finance.MODES)


@bp.route("/accounts", methods=["GET", "POST"])
@login_required
def accounts():
    _guard()
    db = get_db()
    draft = {}
    if request.method == "POST":
        draft = _form()
        try:
            finance.add_account(db, g.user, draft)
            flash("Account opened.", "ok")
            return redirect(url_for("finance.accounts"))
        except AppError as e:
            flash(e.message, "error")
    rows = [{**a, "balance": finance.balance(db, a["id"])} for a in finance.accounts(db, active_only=False)]
    return render_template("finance/accounts.html", rows=rows, types=finance.TYPE_LABELS, draft=draft)


@bp.route("/accounts/<int:aid>")
@login_required
def account_ledger(aid):
    _guard()
    db = get_db()
    start = _d(request.args.get("start"))
    end = _d(request.args.get("end"))
    led = finance.ledger(db, g.user, aid, start, end, _page())
    if request.args.get("format") == "csv":
        rows = []
        for p in range(1, led["pages"] + 1):
            rows += finance.ledger(db, g.user, aid, start, end, p)["rows"]
        csv = finance.to_csv(["Date", "Ref", "Description", "Against", "Debit", "Credit", "Balance"],
                             [[r["date"], r["ref_no"], r["description"], r["other"], f"{r['debit'] / 100:.2f}",
                               f"{r['credit'] / 100:.2f}", f"{r['running'] / 100:.2f}"] for r in rows])
        return Response(csv, mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename=ledger-{led['account']['code']}.csv"})
    return render_template("finance/ledger.html", led=led, start=start, end=end)


def _d(v):
    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        return None


@bp.route("/budgets", methods=["GET", "POST"])
@login_required
def budgets():
    _guard()
    db = get_db()
    t = today()
    if request.method == "POST":
        try:
            finance.set_budget(db, g.user, _form())
            flash("Budget saved.", "ok")
        except AppError as e:
            flash(e.message, "error")
        return redirect(url_for("finance.budgets", year=request.form.get("year"), month=request.form.get("month", 0)))
    try:
        year = int(request.args.get("year", t.year))
        month = int(request.args.get("month", t.month))
    except ValueError:
        year, month = t.year, t.month
    bva = finance.budget_vs_actual(db, g.user, year, month)
    if request.args.get("format") == "csv":
        csv = finance.to_csv(["Code", "Account", "Type", "Budget", "Actual", "Difference", "Used %"],
                             [[r["code"], r["name"], r["type"], f"{r['budget'] / 100:.2f}", f"{r['actual'] / 100:.2f}",
                               f"{r['diff'] / 100:.2f}", r["used"] if r["used"] is not None else ""] for r in bva["rows"]])
        return Response(csv, mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename=budget-{year}-{month}.csv"})
    return render_template("finance/budgets.html", b=bva, today=t, accounts=finance.accounts(db, ("income", "expense")))


@bp.route("/reports")
@login_required
def reports():
    _guard()
    db = get_db()
    t = today()
    kind = request.args.get("r", "pl")
    start = _d(request.args.get("start")) or date(t.year, t.month, 1)
    end = _d(request.args.get("end")) or t
    if start > end:
        start, end = end, start
    if kind == "tb":
        rep = finance.trial_balance(db, g.user, end)
        if request.args.get("format") == "csv":
            csv = finance.to_csv(["Code", "Account", "Type", "Debit", "Credit"],
                                 [[r["code"], r["name"], r["type"], f"{r['debit'] / 100:.2f}", f"{r['credit'] / 100:.2f}"] for r in rep["rows"]]
                                 + [["", "Total", "", f"{rep['debit'] / 100:.2f}", f"{rep['credit'] / 100:.2f}"]])
            return Response(csv, mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=trial-balance.csv"})
    else:
        kind = "pl"
        rep = finance.profit_and_loss(db, g.user, start, end)
        if request.args.get("format") == "csv":
            rows = [["Income", a["code"], a["name"], f"{a['amount'] / 100:.2f}"] for a in rep["income"]]
            rows += [["Expense", a["code"], a["name"], f"{a['amount'] / 100:.2f}"] for a in rep["expense"]]
            rows += [["", "", "Net", f"{rep['net'] / 100:.2f}"]]
            csv = finance.to_csv(["Section", "Code", "Account", "Amount"], rows)
            return Response(csv, mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=profit-and-loss.csv"})
    return render_template("finance/reports.html", rep=rep, kind=kind, start=start, end=end, today=t,
                           trend=finance.monthly(db, g.user, t, 12))


# ----------------------------------------------------------------- vendors and bills
@bp.route("/bills", methods=["GET", "POST"])
@login_required
def bills():
    _guard()
    from . import payouts
    db = get_db()
    draft = {}
    if request.method == "POST":
        draft = _form()
        try:
            if request.form.get("do") == "vendor":
                payouts.add_vendor(db, g.user, draft)
                flash("Vendor added.", "ok")
                return redirect(url_for("finance.bills") + "#new")
            bid = payouts.add_bill(db, g.user, draft, today())
            b = payouts.bill(db, g.user, bid)
            from . import moments
            if b["status"] == "approved":
                flash(f"Bill {b['bill_no']} recorded and approved.", "ok")
                moments.moment("approved", "Bill recorded")
            else:
                flash(f"Bill {b['bill_no']} sent for approval.", "ok")
                moments.moment("sent", "Bill sent for approval")
            return redirect(url_for("finance.bills"))
        except AppError as e:
            flash(e.message, "error")
    status = request.args.get("status", "")
    return render_template("finance/bills.html", res=payouts.bills(db, g.user, status, _page()), status=status,
                           vendors=payouts.vendors(db, g.user), expense=finance.accounts(db, ("expense",)), draft=draft, today=today())


@bp.route("/bills/<int:bid>", methods=["GET", "POST"])
@login_required
def bill_view(bid):
    _guard()
    from . import moments, payouts
    db = get_db()
    if request.method == "POST":
        act = request.form.get("do")
        try:
            if act in ("approve", "reject"):
                payouts.decide_bill(db, g.user, bid, act == "approve", request.form.get("note", ""), today())
                flash("Approved and posted to vendors payable." if act == "approve" else "Rejected.", "ok")
                moments.moment("approved" if act == "approve" else "rejected", "Bill " + ("approved" if act == "approve" else "rejected"))
            elif act == "pay":
                payouts.pay_bill(db, g.user, bid, request.form.get("paid_on", ""), request.form.get("reference", ""), today())
                flash("Marked as paid from the bank.", "ok")
                moments.moment("approved", "Vendor paid")
        except AppError as e:
            flash(e.message, "error")
        return redirect(url_for("finance.bill_view", bid=bid))
    try:
        b = payouts.bill(db, g.user, bid)
    except AppError:
        abort(404)
    others = [a for a in finance.approvers(db, exclude_id=g.user["id"])]
    return render_template("finance/bill.html", b=b, can_decide=fin_can(db, "approve_finance") and (b["created_by"] != g.user["id"] or not others),
                           today=today())


def fin_can(db, perm):
    return finance.can(db, g.user, perm)
