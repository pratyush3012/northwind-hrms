"""Sample books for the demo: three months of income, expenses and receipts, budgets for this year,
and finance access for the Finance team (Arjun approves, Shreya records, Rakesh reads).
Every figure is made up. Runs once, only when demo activity is on."""
from datetime import date, timedelta

from .config import today as _today


def _acc(conn, code):
    return conn.execute("SELECT id FROM fin_accounts WHERE code = ?", (code,)).fetchone()[0]


def _emp(conn, email):
    r = conn.execute("SELECT id FROM employees WHERE email = ?", (email,)).fetchone()
    return r[0] if r else None


def _txn(conn, n, day, kind, desc, party, rupees, dr, cr, status, by, decider=None, source="manual"):
    prefix = {"income": "INC", "expense": "EXP", "transfer": "TRF", "journal": "JNL"}[kind]
    ref = f"{prefix}-{day.year}-{n:05d}"
    conn.execute("""INSERT INTO fin_txns (ref_no, date, kind, description, party, amount, debit_account, credit_account, status,
                                          source, employee_id, decided_by, decided_at, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                 (ref, day.isoformat(), kind, desc, party, int(rupees * 100), _acc(conn, dr), _acc(conn, cr), status, source, by,
                  decider if status != "pending" else None, (day.isoformat() + " 12:00:00") if status != "pending" else None,
                  day.isoformat() + " 10:00:00"))
    return conn.execute("SELECT last_insert_rowid()").fetchone()[0]


def load_finance(conn) -> str:
    t = _today()
    hr = _emp(conn, "ananya.rao@northwind.test")
    arjun, shreya, rakesh = (_emp(conn, e) for e in ("arjun.nair@northwind.test", "shreya.ghosh@northwind.test",
                                                      "rakesh.jain@northwind.test"))
    for who, perms in ((arjun, ("view_finance", "post_finance", "approve_finance", "run_payroll")),
                       (shreya, ("view_finance", "post_finance")), (rakesh, ("view_finance",))):
        for perm in perms:
            if who:
                conn.execute("""INSERT INTO permission_grants (employee_id, perm, effect, scope, reason, granted_by)
                                VALUES (?, ?, 'grant', 'all', 'Finance team', ?)""", (who, perm, hr))
    by, ok = shreya or hr, arjun or hr
    counters = {"income": 0, "expense": 0, "transfer": 0, "journal": 0}

    def add(day, kind, desc, party, amt, dr, cr, status="approved"):
        counters[kind] += 1
        return _txn(conn, counters[kind], day, kind, desc, party, amt, dr, cr, status, by, ok)

    start = date(t.year, t.month, 1)
    months = []
    d = start
    for _ in range(4):
        months.append(d)
        d = (d - timedelta(days=1)).replace(day=1)
    months.reverse()
    conn.execute("INSERT INTO fin_txns (ref_no, date, kind, description, party, amount, debit_account, credit_account, status, "
                 "employee_id, decided_by, decided_at) VALUES (?, ?, 'journal', 'Opening capital', 'Founders', ?, ?, ?, 'approved', ?, ?, ?)",
                 (f"JNL-{months[0].year}-00000", (months[0] - timedelta(days=1)).isoformat(), 6_000_000_00, _acc(conn, "1010"),
                  _acc(conn, "3000"), by, ok, months[0].isoformat()))
    clients = [("Kestrel Payments", 2_250_000), ("Orbit Health", 1_540_000), ("Lumen Retail", 1_160_000), ("Northstar Logistics", 1_050_000)]
    for i, m in enumerate(months):
        last = m.replace(day=28)
        is_now = m == start
        for j, (client, amt) in enumerate(clients):
            day = m + timedelta(days=4 + j * 6)
            if day <= t:
                add(day, "income", f"Invoice {1040 + i * 3 + j}: platform build", client, amt + i * 35_000, "1010", "4000")
        if m + timedelta(days=1) <= t:
            add(m + timedelta(days=1), "expense", "Office rent", "Prestige Estates", 350_000, "5100", "1010")
        if m + timedelta(days=3) <= t:
            add(m + timedelta(days=3), "expense", "Cloud and software subscriptions", "AWS, GitHub, Figma", 118_000 + i * 4_000, "5200", "1010")
        if not is_now:
            add(m + timedelta(days=9), "expense", "Electricity and internet", "BSES, Airtel", 41_500 + i * 900, "5600", "1010")
            add(m + timedelta(days=14), "expense", "Performance marketing", "Google Ads", 145_000 + i * 12_000, "5500", "1010")
            add(m + timedelta(days=18), "expense", "Team travel for client visits", "MakeMyTrip", 62_000 + i * 5_500, "5300", "1010")
            add(m + timedelta(days=20), "expense", "Stationery and pantry", "Amazon Business", 18_400 + i * 700, "5400", "1010")
            if i < len(months) - 3:          # the last two finished months come from payroll runs (load_payroll)
                add(last, "expense", "Salaries for the month", "Employees", 4_450_000 + i * 40_000, "5000", "1010")
            add(m + timedelta(days=22), "transfer", "Petty cash top up", "", 25_000, "1000", "1010")
    # waiting for the finance manager this month
    if arjun:
        add(max(start, t - timedelta(days=1)), "expense", "New laptops for two joiners", "Croma Business", 236_000, "5400", "1010", "pending")
        add(t, "expense", "Annual design tool licences", "Adobe", 84_500, "5200", "1010", "pending")
    # receipts: training fees and a deposit
    rec_no = 0
    for k, (payer, head, amt, mode, ref) in enumerate([
            ("Sunrise Public School", "Payroll setup fee", 75_000, "bank", "NEFT HDFC00921"),
            ("Neha Arora", "Workshop fee: HR analytics", 4_500, "upi", "UPI 402118776551"),
            ("Kabir Sethi", "Workshop fee: HR analytics", 4_500, "upi", "UPI 402118990114"),
            ("Orbit Health", "Annual support retainer", 1_20_000, "cheque", "Cheque 004512"),
            ("Walk in: Priya M", "Document verification fee", 500, "cash", ""),
            ("Lumen Retail", "Onboarding fee", 45_000, "card", "Card ****4421")]):
        day = max(months[1], t - timedelta(days=40 - k * 7))
        if day > t:
            day = t
        counters["income"] += 1
        tid = _txn(conn, counters["income"], day, "income", f"{head}: {payer}", payer, amt, "1000" if mode == "cash" else "1010",
                   "4100", "approved", by, ok, source="receipt")
        rec_no += 1
        conn.execute("""INSERT INTO fin_receipts (receipt_no, date, payer, fee_head, amount, mode, reference, txn_id, created_by)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                     (f"RCT-{day.year}-{rec_no:05d}", day.isoformat(), payer, head, amt * 100, mode, ref or None, tid, by))
        conn.execute("UPDATE fin_txns SET source_id = last_insert_rowid() WHERE id = ?", (tid,))
    # budgets for this year: a monthly figure per expense account, and an income target
    for code, monthly in (("5000", 4_800_000), ("5100", 350_000), ("5200", 130_000), ("5300", 60_000), ("5400", 40_000),
                          ("5500", 150_000), ("5600", 45_000), ("5900", 20_000), ("4000", 6_200_000), ("4100", 150_000)):
        for month in range(1, 13):
            conn.execute("INSERT OR IGNORE INTO fin_budgets (account_id, year, month, amount, set_by) VALUES (?, ?, ?, ?, ?)",
                         (_acc(conn, code), t.year, month, monthly * 100, ok))
    conn.commit()
    return f"finance demo: {sum(counters.values())} entries, {rec_no} receipts"


def load_payroll(conn) -> str:
    """Salary structures for the seniors, and approved, paid payroll runs for the last two finished months."""
    from . import payroll_run
    t = _today()
    hr = conn.execute("SELECT * FROM employees WHERE email = 'ananya.rao@northwind.test'").fetchone()
    arjun = conn.execute("SELECT * FROM employees WHERE email = 'arjun.nair@northwind.test'").fetchone()
    if not hr:
        return "payroll demo: skipped"
    senior = conn.execute("SELECT id FROM salary_structures WHERE name = 'Senior'").fetchone()
    if senior:
        ids = [r[0] for r in conn.execute("SELECT id FROM employees WHERE annual_ctc >= 2500000")]
        if ids:
            payroll_run.assign(conn, hr, senior[0], ids)
    done = []
    y, m = t.year, t.month
    months = []
    for _ in range(2):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        months.append((y, m))
    from . import payouts
    # an advance taken before the first run, paid back through it
    aarav = conn.execute("SELECT * FROM employees WHERE email = 'aarav.khanna@northwind.test'").fetchone()
    first_y, first_m = months[-1]
    if aarav:
        req_day = date(first_y, first_m, 1) - timedelta(days=12)
        lid = payouts.request_loan(conn, aarav, {"kind": "advance", "amount": "60000", "months": "3", "reason": "Rent deposit for a new flat"},
                                   req_day)
        payouts.decide_loan(conn, arjun or hr, lid, True, "", req_day + timedelta(days=1))
    for n, (y, m) in enumerate(reversed(months)):
        rid = payroll_run.create_run(conn, hr, y, m, t)
        payroll_run.approve(conn, arjun or hr, rid, t)
        end = payroll_run._month_end(y, m)
        if n == len(months) - 1:                  # the latest month: one transfer came back from the bank
            items = payouts.salary_items(conn, hr, rid)
            if items:
                payouts.fail_item(conn, hr, items[-1]["id"], "Account closed at the bank, asked for new details")
        payroll_run.mark_paid(conn, arjun or hr, rid, min(end, t).isoformat(), t, f"HDFC batch {2200 + n}")
        done.append(f"{y}-{m:02d}")
    # an advance request waiting for approval
    neha = conn.execute("SELECT * FROM employees WHERE is_active = 1 AND role = 'employee' AND annual_ctc > 0 ORDER BY id DESC LIMIT 1").fetchone()
    if neha:
        try:
            payouts.request_loan(conn, neha, {"kind": "loan", "amount": "90000", "months": "6", "reason": "Bike for the daily commute"}, t)
        except Exception:
            pass
    # vendors and their bills
    shreya = conn.execute("SELECT * FROM employees WHERE email = 'shreya.ghosh@northwind.test'").fetchone() or hr
    acc = lambda code: conn.execute("SELECT id FROM fin_accounts WHERE code = ?", (code,)).fetchone()[0]
    vend = {}
    for name, gst in (("Sparkle Facility Services", "29AAGCS4821K1Z2"), ("Croma Business", "29AACCI1234M1Z9"),
                      ("Prestige Estates", "29AABCP7711Q1Z1"), ("BrightPrint Studio", None)):
        vend[name] = payouts.add_vendor(conn, shreya, {"name": name, "gstin": gst or ""})
    bills = [("Sparkle Facility Services", "SFS 1187", 20, "Office cleaning, last month", "5900", "18500", "paid"),
             ("BrightPrint Studio", "BPS 044", 9, "Brochures for the client event", "5500", "12600", "approved"),
             ("Croma Business", "CB 99812", 3, "Two monitors for the design team", "5400", "38400", "pending"),
             ("Sparkle Facility Services", "SFS 1203", 1, "Deep cleaning after the holidays", "5900", "9200", "pending")]
    for vname, no, ago, desc, code, amt, state in bills:
        bday = t - timedelta(days=ago)
        bid = payouts.add_bill(conn, shreya, {"vendor_id": vend[vname], "bill_no": no, "bill_date": bday.isoformat(),
                                              "due_date": (bday + timedelta(days=15)).isoformat(), "description": desc,
                                              "account_id": acc(code), "amount": amt}, t)
        if state in ("approved", "paid") and payouts.bill(conn, hr, bid)["status"] == "pending":
            payouts.decide_bill(conn, arjun or hr, bid, True, "", t)
        if state == "paid":
            payouts.pay_bill(conn, shreya, bid, (bday + timedelta(days=6)).isoformat(), "UTR 4471209", t)
    return "payroll demo: runs " + ", ".join(done)
