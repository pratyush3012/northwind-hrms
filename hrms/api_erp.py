"""JSON API for the ERP parts: finance, receipts, budgets, reports, payroll and payslips.

Same service functions and permission checks as the pages. Sign in with POST /api/login and send the
session cookie, or send a personal API token as "Authorization: Bearer <token>" from another system.
Lists are paged (?page=2). The full description is at /api/openapi.json and /api/docs."""
import hashlib
import secrets
from datetime import date

from flask import Blueprint, g, jsonify, request

from . import finance, payroll, payroll_run
from .api import api_login_required, body
from .config import today
from .db import get_db
from .errors import AppError, NotFound, ValidationError

bp = Blueprint("api_erp", __name__)

TOKEN_SCHEMA = """
CREATE TABLE IF NOT EXISTS api_tokens (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id  INTEGER NOT NULL REFERENCES employees(id),
    name         TEXT NOT NULL,
    token_hash   TEXT NOT NULL UNIQUE,
    last4        TEXT NOT NULL,
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    last_used_at TEXT,
    revoked_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_api_tokens_emp ON api_tokens (employee_id);
"""
MAX_TOKENS = 5


def ensure(conn) -> None:
    conn.executescript(TOKEN_SCHEMA)
    conn.commit()


# ----------------------------------------------------------------- personal API tokens
def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def tokens(conn, user) -> list[dict]:
    return [dict(r) for r in conn.execute("""SELECT id, name, last4, created_at, last_used_at FROM api_tokens
                                             WHERE employee_id = ? AND revoked_at IS NULL ORDER BY id DESC""", (user["id"],))]


def make_token(conn, user, name: str) -> str:
    """A new token, shown once. Only its hash is kept."""
    name = (name or "").strip()[:60]
    if len(name) < 2:
        raise ValidationError("Say what the token is for, like 'Accounting sync'.", "name")
    if len(tokens(conn, user)) >= MAX_TOKENS:
        raise ValidationError(f"You can have {MAX_TOKENS} tokens. Remove one first.", "name")
    token = "nw_" + secrets.token_urlsafe(32)
    conn.execute("INSERT INTO api_tokens (employee_id, name, token_hash, last4) VALUES (?, ?, ?, ?)",
                 (user["id"], name, _hash(token), token[-4:]))
    conn.commit()
    return token


def revoke_token(conn, user, tid) -> None:
    cur = conn.execute("UPDATE api_tokens SET revoked_at = datetime('now') WHERE id = ? AND employee_id = ? AND revoked_at IS NULL",
                       (tid, user["id"]))
    conn.commit()
    if not cur.rowcount:
        raise NotFound("No such token.")


def load_token_user():
    """Runs before every /api request: a Bearer token signs the request in as its owner."""
    if g.get("user") is not None or not request.path.startswith("/api/"):
        return
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return
    conn = get_db()
    row = conn.execute("""SELECT e.*, t.id AS token_id FROM api_tokens t JOIN employees e ON e.id = t.employee_id
                          WHERE t.token_hash = ? AND t.revoked_at IS NULL AND e.is_active = 1""",
                       (_hash(auth[7:].strip()),)).fetchone()
    if row:
        conn.execute("UPDATE api_tokens SET last_used_at = datetime('now') WHERE id = ?", (row["token_id"],))
        conn.commit()
        g.user = conn.execute("SELECT * FROM employees WHERE id = ?", (row["id"],)).fetchone()
        g.api_token = True


# ----------------------------------------------------------------- helpers
@bp.errorhandler(AppError)
def _app_error(e: AppError):
    out = {"error": e.message}
    if e.field:
        out["field"] = e.field
    return jsonify(out), e.status


def _page():
    try:
        return max(1, int(request.args.get("page", 1)))
    except ValueError:
        raise ValidationError("page has to be a number.", "page") from None


def _day(key, default=None):
    v = request.args.get(key)
    if not v:
        return default
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise ValidationError(f"{key} has to be a date like 2027-01-31.", key) from None


def _money(row: dict, *keys) -> dict:
    """Amounts stored in paise go out as rupees (numbers with two decimals)."""
    for k in keys:
        if k in row and row[k] is not None:
            row[k] = row[k] / 100
    return row


def _entry(t: dict) -> dict:
    return _money({k: t.get(k) for k in ("id", "ref_no", "date", "kind", "description", "party", "amount", "status", "source",
                                         "debit_name", "credit_name", "debit_account", "credit_account", "created_by_name",
                                         "decided_by_name", "decided_at", "note")}, "amount")


# ----------------------------------------------------------------- finance
@bp.get("/finance/accounts")
@api_login_required
def fin_accounts():
    finance.require(get_db(), g.user, "view_finance", "see accounts")
    db = get_db()
    return jsonify({"accounts": [{"id": a["id"], "code": a["code"], "name": a["name"], "type": a["type"],
                                  "balance": finance.balance(db, a["id"]) / 100} for a in finance.accounts(db)]})


@bp.get("/finance/accounts/<int:aid>/ledger")
@api_login_required
def fin_ledger(aid):
    led = finance.ledger(get_db(), g.user, aid, _day("start"), _day("end"), _page())
    rows = [_money({k: r.get(k) for k in ("id", "ref_no", "date", "description", "other", "debit", "credit", "running")},
                   "debit", "credit", "running") for r in led["rows"]]
    return jsonify({"account": {"id": led["account"]["id"], "code": led["account"]["code"], "name": led["account"]["name"]},
                    "opening": led["opening"] / 100, "closing": led["closing"] / 100, "rows": rows,
                    "page": led["page"], "pages": led["pages"], "total": led["total"]})


@bp.get("/finance/entries")
@api_login_required
def fin_entries():
    f = {k: request.args.get(k, "") for k in ("status", "kind", "account", "start", "end", "q")}
    res = finance.search(get_db(), g.user, f, _page())
    return jsonify({"entries": [_entry(t) for t in res["rows"]], "page": res["page"], "pages": res["pages"], "total": res["total"]})


@bp.post("/finance/entries")
@api_login_required
def fin_entry_new():
    db = get_db()
    tid = finance.record(db, g.user, body(), today())
    return jsonify({"entry": _entry(finance.get(db, g.user, tid))}), 201


@bp.get("/finance/entries/<int:tid>")
@api_login_required
def fin_entry(tid):
    return jsonify({"entry": _entry(finance.get(get_db(), g.user, tid))})


@bp.post("/finance/entries/<int:tid>/<action>")
@api_login_required
def fin_entry_act(tid, action):
    db = get_db()
    data = body()
    if action in ("approve", "reject"):
        finance.decide(db, g.user, tid, action == "approve", data.get("note", ""))
    elif action == "void":
        finance.void(db, g.user, tid, data.get("reason", ""))
    else:
        raise NotFound("Use approve, reject or void.")
    return jsonify({"entry": _entry(finance.get(db, g.user, tid))})


def _receipt(r: dict) -> dict:
    return _money({k: r.get(k) for k in ("id", "receipt_no", "date", "payer", "payer_email", "fee_head", "amount", "mode", "reference",
                                         "txn_id", "voided_at", "words")}, "amount")


@bp.get("/finance/receipts")
@api_login_required
def fin_receipts():
    res = finance.receipts(get_db(), g.user, request.args.get("q", ""), _page())
    return jsonify({"receipts": [_receipt(r) for r in res["rows"]], "page": res["page"], "pages": res["pages"], "total": res["total"]})


@bp.post("/finance/receipts")
@api_login_required
def fin_receipt_new():
    db = get_db()
    rid = finance.take_payment(db, g.user, body(), today())
    return jsonify({"receipt": _receipt(finance.receipt(db, g.user, rid))}), 201


@bp.get("/finance/receipts/<int:rid>")
@api_login_required
def fin_receipt(rid):
    return jsonify({"receipt": _receipt(finance.receipt(get_db(), g.user, rid))})


@bp.get("/finance/budgets")
@api_login_required
def fin_budgets():
    t = today()
    try:
        year, month = int(request.args.get("year", t.year)), int(request.args.get("month", t.month))
    except ValueError:
        raise ValidationError("year and month have to be numbers.") from None
    b = finance.budget_vs_actual(get_db(), g.user, year, month)
    rows = [_money({k: r.get(k) for k in ("id", "code", "name", "type", "budget", "actual", "used", "over", "diff")}, "budget", "actual", "diff")
            for r in b["rows"]]
    return jsonify({"year": b["year"], "month": b["month"], "rows": rows, "budget_expense": b["budget_exp"] / 100,
                    "actual_expense": b["actual_exp"] / 100, "budget_income": b["budget_inc"] / 100, "actual_income": b["actual_inc"] / 100})


@bp.post("/finance/budgets")
@api_login_required
def fin_budget_set():
    finance.set_budget(get_db(), g.user, body())
    return jsonify({"ok": True}), 201


@bp.get("/finance/reports/profit-and-loss")
@api_login_required
def fin_pl():
    t = today()
    pl = finance.profit_and_loss(get_db(), g.user, _day("start", t.replace(day=1)), _day("end", t))
    line = lambda a: {"code": a["code"], "name": a["name"], "amount": a["amount"] / 100}
    return jsonify({"income": [line(a) for a in pl["income"]], "expenses": [line(a) for a in pl["expense"]],
                    "total_income": pl["total_income"] / 100, "total_expense": pl["total_expense"] / 100, "net": pl["net"] / 100})


@bp.get("/finance/reports/trial-balance")
@api_login_required
def fin_tb():
    tb = finance.trial_balance(get_db(), g.user, _day("end", today()))
    return jsonify({"balanced": tb["balanced"], "debit": tb["debit"] / 100, "credit": tb["credit"] / 100,
                    "rows": [{"code": a["code"], "name": a["name"], "type": a["type"], "debit": a["debit"] / 100, "credit": a["credit"] / 100}
                             for a in tb["rows"]]})


# ----------------------------------------------------------------- payroll
@bp.get("/payroll/structures")
@api_login_required
def pay_structures():
    payroll_run.require(get_db(), g.user)
    return jsonify({"structures": payroll_run.structures(get_db())})


@bp.post("/payroll/structures")
@api_login_required
def pay_structure_new():
    db = get_db()
    sid = payroll_run.save_structure(db, g.user, body())
    return jsonify({"structure": payroll_run.structure(db, sid)}), 201


@bp.patch("/payroll/structures/<int:sid>")
@api_login_required
def pay_structure_edit(sid):
    db = get_db()
    data = {**payroll_run.structure(db, sid), **body()}
    payroll_run.save_structure(db, g.user, data, sid)
    return jsonify({"structure": payroll_run.structure(db, sid)})


@bp.post("/payroll/structures/<int:sid>/assign")
@api_login_required
def pay_assign(sid):
    ids = body().get("employee_ids")
    if not isinstance(ids, list):
        raise ValidationError("employee_ids has to be a list of ids.", "employee_ids")
    n = payroll_run.assign(get_db(), g.user, sid, ids)
    return jsonify({"moved": n})


def _run(r: dict) -> dict:
    keep = ("id", "year", "month", "label", "status", "people", "gross", "deductions", "net", "employer", "cost", "pf", "esi", "pt", "tds",
            "employer_pf", "employer_esi", "reimbursed", "created_by_name", "approved_by_name", "approved_at", "paid_on")
    return {k: r[k] for k in keep if k in r}


@bp.get("/payroll/runs")
@api_login_required
def pay_runs():
    return jsonify({"runs": [_run(r) for r in payroll_run.runs(get_db(), g.user)]})


@bp.post("/payroll/runs")
@api_login_required
def pay_run_new():
    data = body()
    try:
        year, month = int(data.get("year")), int(data.get("month"))
    except (TypeError, ValueError):
        raise ValidationError("Send year and month as numbers.", "month") from None
    db = get_db()
    rid = payroll_run.create_run(db, g.user, year, month, today())
    return jsonify({"run": _run(payroll_run.run(db, g.user, rid))}), 201


@bp.get("/payroll/runs/<int:rid>")
@api_login_required
def pay_run(rid):
    db = get_db()
    r = payroll_run.run(db, g.user, rid)
    res = payroll_run.lines(db, g.user, rid, request.args.get("q", ""), _page())
    keep = ("employee_id", "emp_code", "name", "department", "gross", "earned", "pf", "esi", "pt", "tds", "reimbursed", "net",
            "employer_pf", "employer_esi", "lop_days")
    return jsonify({"run": _run(r), "lines": [{k: ln[k] for k in keep} for ln in res["rows"]],
                    "page": res["page"], "pages": res["pages"], "total": res["total"]})


@bp.post("/payroll/runs/<int:rid>/<action>")
@api_login_required
def pay_run_act(rid, action):
    db = get_db()
    data = body()
    if action == "approve":
        r = payroll_run.approve(db, g.user, rid, today())
    elif action == "paid":
        r = payroll_run.mark_paid(db, g.user, rid, data.get("paid_on", ""), today())
    elif action == "recalculate":
        payroll_run.recalculate(db, g.user, rid)
        r = payroll_run.run(db, g.user, rid)
    else:
        raise NotFound("Use approve, paid or recalculate.")
    return jsonify({"run": _run(r)})


@bp.delete("/payroll/runs/<int:rid>")
@api_login_required
def pay_run_delete(rid):
    payroll_run.delete_run(get_db(), g.user, rid)
    return jsonify({"ok": True})


@bp.get("/employees/<int:eid>/payslips/<int:year>/<int:month>")
@api_login_required
def payslip(eid, year, month):
    s = payroll.payslip(get_db(), g.user, eid, year, month, today())
    s = dict(s)
    s["earnings"] = [{"name": k, "amount": v} for k, v in s["earnings"]]
    s["deductions"] = [{"name": k, "amount": v} for k, v in s["deductions"]]
    return jsonify({"payslip": s})


# ----------------------------------------------------------------- description
@bp.get("/openapi.json")
def openapi():
    from .api_spec import spec
    return jsonify(spec(request.host_url.rstrip("/")))


# ----------------------------------------------------------------- the docs page, with your own tokens
@bp.route("/docs", methods=["GET", "POST"])
def docs():
    from flask import flash, redirect, render_template, url_for
    from .auth import login_required
    from .api_spec import ROUTES

    @login_required
    def page():
        db = get_db()
        new = None
        if request.method == "POST":
            try:
                if request.form.get("do") == "revoke":
                    revoke_token(db, g.user, int(request.form.get("id", 0)))
                    flash("Token removed. Anything using it stops working now.", "ok")
                    return redirect(url_for("api_erp.docs") + "#tokens")
                new = make_token(db, g.user, request.form.get("name", ""))
            except (AppError, ValueError) as e:
                flash(getattr(e, "message", "That didn't work."), "error")
        groups = {}
        for tag, method, path, summary, who, params, example in ROUTES:
            groups.setdefault(tag, []).append({"method": method.upper(), "path": path, "summary": summary, "who": who,
                                               "params": [p["name"] for p in params], "example": example})
        import json as _json
        return render_template("api_docs.html", groups=groups, tokens=tokens(db, g.user), new=new, dumps=_json.dumps,
                               base=request.host_url.rstrip("/"))
    return page()
