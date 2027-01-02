"""OpenAPI 3.0 description of the JSON API, written out by hand from the routes in api.py and api_erp.py.
The docs page (/api/docs) is drawn from the same table, so the two never drift apart."""

P = {"in": "path", "required": True, "schema": {"type": "integer"}}
PAGE = {"name": "page", "in": "query", "schema": {"type": "integer", "minimum": 1}, "description": "Page number, 50 rows a page"}


def q(name, desc, typ="string", fmt=None):
    s = {"type": typ}
    if fmt:
        s["format"] = fmt
    return {"name": name, "in": "query", "schema": s, "description": desc}


# tag, method, path, summary, who may, query params, example body
ROUTES = [
    ("Sign in", "post", "/api/login", "Sign in and get a session cookie", "Anyone", [], {"email": "ananya.rao@northwind.test", "password": "..."}),
    ("Sign in", "post", "/api/logout", "Sign out", "Signed in", [], None),
    ("Sign in", "get", "/api/me", "The signed in person", "Signed in", [], None),
    ("People", "get", "/api/employees", "People you can see", "Signed in", [q("q", "Name, email or code"), q("status", "active, inactive or all"), q("department", "Department")], None),
    ("People", "get", "/api/employees/{id}", "One person", "Signed in, in scope", [], None),
    ("People", "post", "/api/employees", "Add a person", "HR", [], {"name": "Riya Das", "email": "riya.das@northwind.test", "department": "Sales",
                                                                    "designation": "Sales Associate", "join_date": "2027-01-15", "role": "employee"}),
    ("People", "patch", "/api/employees/{id}", "Change a person's details", "HR", [], {"designation": "Senior Sales Associate"}),
    ("People", "post", "/api/employees/{id}/deactivate", "Deactivate a person", "HR", [], {}),
    ("People", "post", "/api/employees/{id}/reactivate", "Reactivate a person", "HR", [], {}),
    ("Attendance", "get", "/api/employees/{id}/attendance", "A person's attendance", "Self, manager or HR",
     [q("month", "Month like 2027-01")], None),
    ("Attendance", "post", "/api/attendance", "Mark attendance for someone", "Manager or HR", [], {"employee_id": 12, "date": "2027-01-04", "status": "present"}),
    ("Attendance", "post", "/api/attendance/clock-in", "Clock in now", "Signed in", [], {}),
    ("Attendance", "post", "/api/attendance/clock-out", "Clock out now", "Signed in", [], {}),
    ("Attendance", "get", "/api/regularisations", "Attendance correction requests", "Signed in", [q("scope", "mine, team or all"), q("status", "pending, approved, rejected")], None),
    ("Attendance", "post", "/api/regularisations", "Ask to correct a day", "Signed in", [], {"date": "2027-01-04", "status": "present", "reason": "Forgot to clock in"}),
    ("Attendance", "get", "/api/attendance/register", "Monthly attendance register", "Manager or HR", [q("month", "2027-01")], None),
    ("Leave", "get", "/api/employees/{id}/leave-balance", "Leave balance", "Self, manager or HR", [], None),
    ("Leave", "get", "/api/leave", "Leave requests you can see", "Signed in", [q("scope", "mine, team or all"), q("status", "pending, approved, rejected, cancelled")], None),
    ("Leave", "post", "/api/leave", "Apply for leave", "Signed in", [], {"leave_type": "casual", "start_date": "2027-01-18", "end_date": "2027-01-19", "reason": "Family function"}),
    ("Leave", "post", "/api/leave/{id}/approve", "Approve a leave request", "Approver", [], {}),
    ("Leave", "post", "/api/leave/{id}/reject", "Reject a leave request", "Approver", [], {"note": "Release week"}),
    ("Leave", "post", "/api/leave/{id}/cancel", "Cancel your own request", "The person who asked", [], {}),
    ("Leave", "get", "/api/holidays", "Holidays", "Signed in", [q("year", "Year", "integer")], None),
    ("Finance", "get", "/api/finance/accounts", "Chart of accounts with balances", "view_finance", [], None),
    ("Finance", "get", "/api/finance/accounts/{id}/ledger", "One account's ledger with a running balance", "view_finance",
     [q("start", "From", fmt="date"), q("end", "To", fmt="date"), PAGE], None),
    ("Finance", "get", "/api/finance/entries", "Entries, newest first", "view_finance",
     [q("status", "pending, approved, rejected, void"), q("kind", "income, expense, transfer, journal"), q("account", "Account id", "integer"),
      q("start", "From", fmt="date"), q("end", "To", fmt="date"), q("q", "Description, party or reference"), PAGE], None),
    ("Finance", "post", "/api/finance/entries", "Record income, an expense, a transfer or a journal", "post_finance", [],
     {"kind": "expense", "amount": "12500.00", "description": "Printer ink", "party": "Amazon Business", "account_id": 18, "money_account_id": 2}),
    ("Finance", "get", "/api/finance/entries/{id}", "One entry", "view_finance", [], None),
    ("Finance", "post", "/api/finance/entries/{id}/approve", "Approve an entry (not your own)", "approve_finance", [], {"note": ""}),
    ("Finance", "post", "/api/finance/entries/{id}/reject", "Reject an entry, with a reason", "approve_finance", [], {"note": "Wrong account"}),
    ("Finance", "post", "/api/finance/entries/{id}/void", "Void an approved entry", "approve_finance", [], {"reason": "Entered twice"}),
    ("Receipts", "get", "/api/finance/receipts", "Receipts", "view_finance", [q("q", "Payer, number or what it was for"), PAGE], None),
    ("Receipts", "post", "/api/finance/receipts", "Take a payment and issue a numbered receipt", "post_finance", [],
     {"payer": "Sunrise Public School", "fee_head": "Setup fee", "amount": "7500", "mode": "upi", "reference": "UPI 402118776551"}),
    ("Receipts", "get", "/api/finance/receipts/{id}", "One receipt, with the amount in words", "view_finance", [], None),
    ("Budgets", "get", "/api/finance/budgets", "Budget against actual for a month (month=0 for the year)", "view_finance",
     [q("year", "Year", "integer"), q("month", "1 to 12, or 0", "integer")], None),
    ("Budgets", "post", "/api/finance/budgets", "Set a budget", "approve_finance", [], {"account_id": 16, "year": 2027, "month": 2, "amount": "350000"}),
    ("Reports", "get", "/api/finance/reports/profit-and-loss", "Profit and loss", "view_finance", [q("start", "From", fmt="date"), q("end", "To", fmt="date")], None),
    ("Reports", "get", "/api/finance/reports/trial-balance", "Trial balance", "view_finance", [q("end", "As on", fmt="date")], None),
    ("Payroll", "get", "/api/payroll/structures", "Salary structures", "run_payroll", [], None),
    ("Payroll", "post", "/api/payroll/structures", "Add a salary structure", "run_payroll", [],
     {"name": "Sales", "basic_pct": 45, "hra_pct": 50, "conveyance": 1600, "medical": 1250, "pf_mode": "capped", "esi": 1, "pt_state": "Karnataka"}),
    ("Payroll", "patch", "/api/payroll/structures/{id}", "Change a salary structure", "run_payroll", [], {"basic_pct": 40}),
    ("Payroll", "post", "/api/payroll/structures/{id}/assign", "Move people to a structure", "run_payroll", [], {"employee_ids": [12, 15]}),
    ("Payroll", "get", "/api/payroll/runs", "Payroll runs", "run_payroll", [], None),
    ("Payroll", "post", "/api/payroll/runs", "Work out a month's payroll as a draft", "run_payroll", [], {"year": 2026, "month": 12}),
    ("Payroll", "get", "/api/payroll/runs/{id}", "A run with each person's pay", "run_payroll", [q("q", "Name, code or department"), PAGE], None),
    ("Payroll", "post", "/api/payroll/runs/{id}/approve", "Approve a run and post it to the books (someone else's run)", "run_payroll", [], {}),
    ("Payroll", "post", "/api/payroll/runs/{id}/paid", "Mark the salaries paid from the bank", "run_payroll", [], {"paid_on": "2026-12-31"}),
    ("Payroll", "post", "/api/payroll/runs/{id}/recalculate", "Work out a draft again", "run_payroll", [], {}),
    ("Payroll", "delete", "/api/payroll/runs/{id}", "Delete a draft run", "run_payroll", [], None),
    ("Payroll", "get", "/api/employees/{id}/payslips/{year}/{month}", "A payslip (final after the run is approved)", "Self, HR or view_salaries", [], None),
    ("Payouts", "get", "/api/payroll/runs/{id}/payouts", "Salary transfers in a run", "run_payroll", [q("status", "pending, paid or failed")], None),
    ("Payouts", "post", "/api/payroll/runs/{id}/payouts/pay", "Mark every waiting transfer as paid", "run_payroll", [], {"paid_on": "2027-01-31", "reference": "HDFC batch 2291"}),
    ("Payouts", "post", "/api/payouts/{id}/fail", "The bank sent a transfer back", "run_payroll", [], {"reason": "Account closed"}),
    ("Payouts", "post", "/api/payouts/{id}/retry", "Try a failed transfer again", "run_payroll", [], {}),
    ("Vendors", "get", "/api/finance/vendors", "Vendors with what is owed to each", "view_finance", [], None),
    ("Vendors", "post", "/api/finance/vendors", "Add a vendor", "post_finance", [], {"name": "Sparkle Facility Services", "gstin": "29AAGCS4821K1Z2"}),
    ("Vendors", "get", "/api/finance/bills", "Vendor bills", "view_finance", [q("status", "pending, approved, rejected, paid"), PAGE], None),
    ("Vendors", "post", "/api/finance/bills", "Enter a vendor bill", "post_finance", [],
     {"vendor_id": 1, "bill_no": "INV 2291", "bill_date": "2027-01-02", "due_date": "2027-01-17", "description": "Office cleaning", "account_id": 24, "amount": "18500"}),
    ("Vendors", "post", "/api/finance/bills/{id}/approve", "Approve a bill (not one you entered)", "approve_finance", [], {}),
    ("Vendors", "post", "/api/finance/bills/{id}/reject", "Reject a bill, with a reason", "approve_finance", [], {"note": "Duplicate"}),
    ("Vendors", "post", "/api/finance/bills/{id}/pay", "Mark a bill paid", "post_finance", [], {"paid_on": "2027-01-10", "reference": "UTR 4471209"}),
    ("Advances", "get", "/api/payroll/advances", "Advances and loans (your own unless you run payroll)", "Signed in", [q("mine", "1 for only your own")], None),
    ("Advances", "post", "/api/payroll/advances", "Ask for an advance or a loan", "Signed in", [], {"kind": "advance", "amount": "30000", "months": 2, "reason": "Rent deposit"}),
    ("Advances", "post", "/api/payroll/advances/{id}/approve", "Approve and pay out (someone else's request)", "run_payroll", [], {}),
    ("Advances", "post", "/api/payroll/advances/{id}/reject", "Turn down, with a reason", "run_payroll", [], {"note": "Too soon after the last one"}),
    ("Settlements", "get", "/api/payroll/settlements", "Full and final settlements, and who is leaving soon", "run_payroll", [], None),
    ("Settlements", "post", "/api/payroll/settlements", "Work out a settlement for an accepted resignation", "run_payroll", [], {"resignation_id": 1}),
    ("Settlements", "get", "/api/payroll/settlements/{id}", "One settlement with its breakdown", "run_payroll", [], None),
    ("Settlements", "post", "/api/payroll/settlements/{id}/approve", "Approve and post to the books", "run_payroll", [], {}),
    ("Settlements", "post", "/api/payroll/settlements/{id}/paid", "Mark it paid", "run_payroll", [], {"paid_on": "2027-01-25", "reference": "UTR 88231"}),
    ("Settlements", "post", "/api/payroll/settlements/{id}/recalculate", "Work a draft out again", "run_payroll", [], {}),
    ("Payroll", "get", "/api/employees/{id}/tax-summary", "Yearly tax summary like Form 16", "Self, HR or view_salaries", [q("fy", "Financial year start, like 2026", "integer")], None),
    ("Other", "get", "/api/dashboard", "Dashboard numbers for the signed in person", "Signed in", [], None),
    ("Other", "get", "/api/jobs", "Open jobs", "Signed in", [], None),
    ("Other", "get", "/api/openapi.json", "This description", "Anyone", [], None),
]


def spec(server: str) -> dict:
    paths = {}
    for tag, method, path, summary, who, params, example in ROUTES:
        op = {"tags": [tag], "summary": summary, "description": f"Who may call it: {who}.",
              "responses": {"200": {"description": "OK, as JSON"}, "400": {"description": "Something in the request is wrong: {\"error\", \"field\"}"},
                            "401": {"description": "Not signed in"}, "403": {"description": "Not allowed for this person"},
                            "404": {"description": "Not found"}}}
        pp = [dict(P, name=n) for n in ("id", "year", "month") if "{" + n + "}" in path]
        if pp or params:
            op["parameters"] = pp + params
        if method in ("post", "patch") and example is not None:
            op["requestBody"] = {"required": True, "content": {"application/json": {"schema": {"type": "object"}, "example": example}}}
        if path != "/api/login" and path != "/api/openapi.json":
            op["security"] = [{"session": []}, {"token": []}]
        paths.setdefault(path, {})[method] = op
    return {
        "openapi": "3.0.3",
        "info": {"title": "Northwind HRMS and ERP API", "version": "1.0",
                 "description": "People, attendance, leave, finance, receipts, budgets, payroll and payslips. Amounts are in rupees. "
                                "Every call runs the same permission checks as the web pages."},
        "servers": [{"url": server}],
        "components": {"securitySchemes": {
            "session": {"type": "apiKey", "in": "cookie", "name": "session", "description": "From POST /api/login"},
            "token": {"type": "http", "scheme": "bearer", "description": "A personal API token made on /api/docs"}}},
        "paths": paths,
    }
