"""Load the starting data from data/seed/.

The brief attaches an employee file and a holiday file. We don't know their exact
format, so this loader accepts CSV, Excel (.xlsx) or JSON, and matches column names
loosely ("Full Name", "Employee Name" and "name" all work). See data/seed/README.md.
"""
import csv
import json
import os
import re
from datetime import date, datetime
from pathlib import Path

from werkzeug.security import generate_password_hash

EMPLOYEE_COLUMNS = {
    "emp_code": ["emp_code", "employee_code", "employee_id", "emp_id", "code", "id", "staff_id"],
    "name": ["name", "full_name", "employee_name", "employee"],
    "first_name": ["first_name", "firstname", "given_name"],
    "last_name": ["last_name", "lastname", "surname", "family_name"],
    "email": ["email", "email_address", "work_email", "mail", "official_email"],
    "phone": ["phone", "phone_number", "mobile", "contact", "contact_number"],
    "department": ["department", "dept", "team", "function"],
    "designation": ["designation", "title", "job_title", "position", "role_title"],
    "role": ["role", "access_role", "system_role", "portal_role", "access"],
    "manager": ["manager", "manager_email", "manager_name", "reports_to", "reporting_manager",
                "manager_id", "manager_code", "line_manager"],
    "join_date": ["join_date", "joining_date", "date_of_joining", "doj", "start_date", "joined_on",
                  "hire_date", "date_joined"],
    "status": ["status", "active", "employment_status", "is_active"],
    "birth_date": ["date_of_birth", "dob", "birth_date", "birthday", "birthdate"],
    "annual_ctc": ["annual_ctc", "ctc", "salary", "annual_salary", "package"],
}
HOLIDAY_COLUMNS = {
    "date": ["date", "holiday_date", "day"],
    "name": ["name", "holiday", "holiday_name", "occasion", "description", "festival"],
}


def _norm(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(header or "").strip().lower()).strip("_")


def _map_columns(headers, spec) -> dict:
    normed = {_norm(h): h for h in headers if h is not None}
    out = {}
    for key, aliases in spec.items():
        for a in aliases:
            if a in normed:
                out[key] = normed[a]
                break
    return out


def read_table(path: Path) -> list[dict]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            return [dict(r) for r in csv.DictReader(f)]
    if suffix in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb.worksheets[0]
        rows = list(ws.iter_rows(values_only=True))
        # first row that has at least two filled cells is the header
        start = next(i for i, r in enumerate(rows) if sum(1 for c in r if c not in (None, "")) >= 2)
        headers = [str(h).strip() if h is not None else "" for h in rows[start]]
        return [dict(zip(headers, r)) for r in rows[start + 1:] if any(c not in (None, "") for c in r)]
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = next((v for v in data.values() if isinstance(v, list)), [])
        return [dict(r) for r in data]
    raise ValueError(f"Can't read {path.name}: use CSV, XLSX or JSON.")


DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%d %b %Y", "%d %B %Y",
                "%b %d, %Y", "%B %d, %Y", "%d-%b-%Y", "%d.%m.%Y", "%Y/%m/%d")


def parse_any_date(value) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    s = re.sub(r"^(mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+", "", s, flags=re.I)  # "Monday, 26 Jan 2027"
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _role(value: str) -> str | None:
    v = _norm(value)
    if not v:
        return None
    if "hr" in v.split("_") or "admin" in v or v.startswith("hr"):
        return "hr_admin"
    if "manager" in v or "lead" in v or "head" in v:
        return "manager"
    return "employee"


def find_file(seed_dir: Path, keywords, suffixes) -> Path | None:
    for p in sorted(seed_dir.iterdir()) if seed_dir.exists() else []:
        if p.is_file() and p.suffix.lower() in suffixes and any(k in p.name.lower() for k in keywords):
            return p
    return None


def load_employees(conn, path: Path, password: str) -> list[str]:
    rows = read_table(path)
    if not rows:
        raise ValueError(f"{path.name} has no rows.")
    cols = _map_columns(rows[0].keys(), EMPLOYEE_COLUMNS)
    notes = [f"Employees from {path.name}: columns matched {sorted(cols)}"]
    pw_hash = generate_password_hash(password)  # one hash for all seed accounts keeps first start quick
    get = lambda r, k: (str(r.get(cols[k])).strip() if k in cols and r.get(cols[k]) not in (None, "") else "")

    pending_managers = []
    for i, r in enumerate(rows, start=1):
        name = get(r, "name") or " ".join(x for x in (get(r, "first_name"), get(r, "last_name")) if x)
        if not name:
            continue
        code = get(r, "emp_code") or f"NW{i:03d}"
        if code.replace(".0", "").isdigit():
            code = f"NW{int(float(code)):03d}"
        email = get(r, "email") or re.sub(r"[^a-z.]", "", name.lower().replace(" ", ".")) + "@northwind.test"
        jd = parse_any_date(r.get(cols["join_date"])) if "join_date" in cols else None
        status = _norm(get(r, "status"))
        active = 0 if status in ("inactive", "deactivated", "left", "exited", "false", "0", "no", "terminated") else 1
        dob = parse_any_date(r.get(cols["birth_date"])) if "birth_date" in cols else None
        ctc_raw = re.sub(r"[^0-9.]", "", get(r, "annual_ctc"))
        ctc = int(float(ctc_raw)) if ctc_raw else None
        conn.execute(
            """INSERT INTO employees (emp_code, name, email, phone, department, designation, role, join_date,
               is_active, password_hash, birth_date, annual_ctc) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (code, name, email.lower(), get(r, "phone") or None, get(r, "department") or None,
             get(r, "designation") or None, _role(get(r, "role")) or "employee",
             (jd or date(2024, 1, 1)).isoformat(), active, pw_hash,
             dob.isoformat() if dob else None, ctc))
        if get(r, "manager"):
            pending_managers.append((code, get(r, "manager")))
        if not jd:
            notes.append(f"{name}: no joining date, used 2024-01-01")

    # second pass: link managers by code, email or name
    for code, ref in pending_managers:
        ref_code = f"NW{int(float(ref)):03d}" if ref.replace(".0", "").isdigit() else ref
        mgr = conn.execute(
            "SELECT id FROM employees WHERE emp_code = ? OR email = ? OR name = ? COLLATE NOCASE",
            (ref_code, ref.lower(), ref)).fetchone()
        if mgr:
            conn.execute("UPDATE employees SET manager_id = ? WHERE emp_code = ? AND id != ?", (mgr["id"], code, mgr["id"]))
        else:
            notes.append(f"{code}: manager '{ref}' not found, left empty")

    # if the file had no role column, whoever has reports becomes a manager,
    # and the head of the HR department becomes the HR admin
    if "role" not in cols:
        conn.execute("""UPDATE employees SET role = 'manager'
                        WHERE id IN (SELECT DISTINCT manager_id FROM employees WHERE manager_id IS NOT NULL)""")
        hr = conn.execute("""SELECT id FROM employees WHERE lower(department) IN ('hr', 'human resources', 'people')
                             ORDER BY CASE WHEN role = 'manager' THEN 0 ELSE 1 END, join_date LIMIT 1""").fetchone()
        if hr:
            conn.execute("UPDATE employees SET role = 'hr_admin' WHERE id = ?", (hr["id"],))
        notes.append("No role column: people with reports became managers; the HR lead became HR admin")
    else:
        # anyone assigned as a manager needs at least the manager role
        conn.execute("""UPDATE employees SET role = 'manager' WHERE role = 'employee'
                        AND id IN (SELECT DISTINCT manager_id FROM employees WHERE manager_id IS NOT NULL)""")
    if not conn.execute("SELECT 1 FROM employees WHERE role = 'hr_admin'").fetchone():
        first = conn.execute("SELECT id FROM employees ORDER BY id LIMIT 1").fetchone()
        if first:
            conn.execute("UPDATE employees SET role = 'hr_admin' WHERE id = ?", (first["id"],))
            notes.append("No HR admin found in the file: made the first employee HR admin")
    return notes


def load_holidays(conn, path: Path) -> list[str]:
    rows = read_table(path)
    if not rows:
        return [f"{path.name} has no rows"]
    cols = _map_columns(rows[0].keys(), HOLIDAY_COLUMNS)
    notes, n = [], 0
    for r in rows:
        d = parse_any_date(r.get(cols.get("date")))
        name = str(r.get(cols.get("name")) or "Holiday").strip()
        if not d:
            notes.append(f"Skipped holiday row with no readable date: {r}")
            continue
        conn.execute("INSERT OR REPLACE INTO holidays (date, name) VALUES (?, ?)", (d.isoformat(), name))
        n += 1
    notes.insert(0, f"{n} holidays from {path.name}")
    return notes


def load_announcements(conn, path: Path) -> list[str]:
    rows = read_table(path)
    hr = conn.execute("SELECT id FROM employees WHERE role = 'hr_admin' ORDER BY id LIMIT 1").fetchone()
    n = 0
    for r in rows:
        cols = _map_columns(r.keys(), {"date": ["date"], "title": ["title", "subject"], "body": ["body", "message", "text"],
                                        "pinned": ["pinned"]})
        d = parse_any_date(r.get(cols.get("date"))) or date.today()
        title, body = str(r.get(cols.get("title")) or "").strip(), str(r.get(cols.get("body")) or "").strip()
        if not title or not body:
            continue
        pinned = str(r.get(cols.get("pinned")) or "").strip().lower() in ("1", "yes", "true")
        conn.execute("INSERT INTO announcements (title, body, author_id, pinned, created_at) VALUES (?, ?, ?, ?, ?)",
                     (title, body, hr["id"] if hr else None, 1 if pinned else 0, d.isoformat()))
        n += 1
    return [f"{n} announcements from {path.name}"]


def seed_all(conn, seed_dir) -> str:
    seed_dir = Path(seed_dir)
    password = os.environ.get("DEMO_PASSWORD", "northwind123")
    notes = []
    emp_file = find_file(seed_dir, ("employee", "staff", "people"), (".csv", ".xlsx", ".xlsm", ".json"))
    hol_file = find_file(seed_dir, ("holiday",), (".csv", ".xlsx", ".xlsm", ".json"))
    if emp_file:
        notes += load_employees(conn, emp_file, password)
    else:
        notes.append("No employee file found in data/seed/")
    if hol_file:
        notes += load_holidays(conn, hol_file)
    else:
        notes.append("No holiday file found in data/seed/")
    ann_file = find_file(seed_dir, ("announcement",), (".csv", ".xlsx", ".json"))
    if ann_file:
        notes += load_announcements(conn, ann_file)
    conn.commit()
    return json.dumps({"seeded_at": datetime.now().isoformat(timespec="seconds"), "notes": notes})


def load_hiring(conn, seed_dir) -> str:
    """Sample job openings and applications (jobs.json), with resumes copied to instance/resumes."""
    from . import recruitment
    seed_dir = Path(seed_dir)
    path = seed_dir / "jobs.json"
    if not path.exists():
        return json.dumps({"notes": ["No jobs.json in data/seed/, so no sample jobs."]})
    emp_id = lambda email: (conn.execute("SELECT id FROM employees WHERE email = ?", ((email or "").lower(),)).fetchone() or [None])[0]
    hr = conn.execute("SELECT id FROM employees WHERE role = 'hr_admin' ORDER BY id LIMIT 1").fetchone()
    jobs = json.loads(path.read_text(encoding="utf-8"))
    n_jobs = n_apps = 0
    notes = []
    for j in jobs:
        cur = conn.execute("""INSERT INTO jobs (title, department, location, employment_type, description, requirements,
                              status, hiring_manager_id, created_by) VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?)""",
                           (j["title"], j.get("department"), j.get("location"), j.get("employment_type", "Full time"),
                            j["description"], j["requirements"], emp_id(j.get("hiring_manager")), hr[0] if hr else None))
        job_id = cur.lastrowid
        n_jobs += 1
        for a in j.get("applicants", []):
            f = seed_dir / a["file"]
            if not f.exists():
                notes.append(f"Missing resume {a['file']}")
                continue
            try:
                stored, original, text = recruitment.read_resume(conn, f.name, f.read_bytes())
            except Exception as e:  # noqa: BLE001
                notes.append(f"Couldn't read {a['file']}: {e}")
                continue
            conn.execute("""INSERT OR IGNORE INTO applicants (job_id, name, email, phone, source, referred_by, resume_file,
                            resume_name, resume_text, stage) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'applied')""",
                         (job_id, a["name"], a["email"].lower(), a.get("phone"), a["source"], emp_id(a.get("referred_by")),
                          stored, original, text))
            n_apps += 1
        if j.get("status") == "closed":
            conn.execute("UPDATE jobs SET status = 'closed' WHERE id = ?", (job_id,))
    conn.commit()
    return json.dumps({"notes": [f"{n_jobs} jobs and {n_apps} applications from jobs.json"] + notes})


def load_activity(conn) -> str:
    """Made up recent activity so the demo isn't empty: the last few weeks of attendance with
    clock times (a few late, half days, absences and missed punches), some fix requests and
    comp offs waiting for a manager. Dates are relative to today, so it always looks recent."""
    import random
    from datetime import timedelta

    from .attendance import SHIFTS
    from .config import today
    from .leave_rules import holiday_dates, is_weekend

    t = today()
    holidays = holiday_dates(conn)
    people = conn.execute("SELECT * FROM employees WHERE is_active = 1 ORDER BY id").fetchall()
    days = [t - timedelta(days=n) for n in range(24, 0, -1)]
    days = [d for d in days if not is_weekend(d) and d not in holidays]
    marked = missed = 0
    missing = {}
    for p in people:
        rnd = random.Random(p["id"] * 7919)
        start = SHIFTS.get(p["shift"] if "shift" in p.keys() else "general", SHIFTS["general"])[1]
        sh, sm = (int(x) for x in start.split(":"))
        for d in days:
            if d < date.fromisoformat(p["join_date"]):
                continue
            if conn.execute("""SELECT 1 FROM leave_requests WHERE employee_id = ? AND status = 'approved'
                               AND start_date <= ? AND end_date >= ?""", (p["id"], d.isoformat(), d.isoformat())).fetchone():
                continue
            roll = rnd.random()
            if roll < 0.05:
                missing.setdefault(p["id"], []).append(d)
                missed += 1
                continue
            if roll < 0.08:
                conn.execute("INSERT OR IGNORE INTO attendance (employee_id, date, status, marked_by, source) VALUES (?, ?, 'absent', ?, 'manager')",
                             (p["id"], d.isoformat(), p["manager_id"] or p["id"]))
                marked += 1
                continue
            late = rnd.random() < 0.12
            offset = rnd.randint(17, 55) if late else rnd.randint(-20, 12)
            cin = sh * 60 + sm + offset
            length = rnd.randint(250, 290) if roll < 0.11 else rnd.randint(525, 600)
            cout = cin + length
            status = "half_day" if length < 270 else "present"
            fmt = lambda m: f"{m // 60:02d}:{m % 60:02d}"
            conn.execute("""INSERT OR IGNORE INTO attendance (employee_id, date, status, marked_by, check_in, check_out, source)
                            VALUES (?, ?, ?, ?, ?, ?, 'clock')""", (p["id"], d.isoformat(), status, p["id"], fmt(cin), fmt(cout)))
            marked += 1
    # fix requests from people who missed a punch, for their manager to approve
    reasons = ["Badge reader at the door wasn't working", "Was at the client office all day",
               "Forgot to clock in after the morning stand up", "Laptop died and I couldn't open the portal"]
    kinds = ["System or network problem", "Was at a client or on field work", "Forgot to clock in or out",
             "System or network problem"]
    fixes = 0
    for i, (pid, ds) in enumerate(sorted(missing.items())):
        if fixes >= 6:
            break
        d = ds[-1]
        conn.execute("""INSERT INTO regularisations (employee_id, date, status, check_in, check_out, kind, reason, request_status)
                        VALUES (?, ?, 'present', '09:40', '18:45', ?, ?, 'pending')""",
                     (pid, d.isoformat(), kinds[i % 4], reasons[i % 4]))
        fixes += 1
    # comp offs: one waiting for approval, one approved and ready to use
    last_sat = t - timedelta(days=(t.weekday() - 5) % 7 or 7)
    reports = conn.execute("""SELECT e.id FROM employees e JOIN employees m ON m.id = e.manager_id
                              WHERE e.is_active = 1 AND m.role = 'manager' ORDER BY e.id LIMIT 2""").fetchall()
    if reports:
        conn.execute("INSERT INTO comp_offs (employee_id, worked_date, reason, status) VALUES (?, ?, ?, 'pending')",
                     (reports[0][0], last_sat.isoformat(), "Release support for the payments launch"))
    if len(reports) > 1:
        conn.execute("""INSERT INTO comp_offs (employee_id, worked_date, reason, status, decided_at)
                        VALUES (?, ?, ?, 'approved', datetime('now'))""",
                     (reports[1][0], (last_sat - timedelta(days=7)).isoformat(), "Weekend data migration"))
    conn.commit()
    return json.dumps({"notes": [f"{marked} attendance days, {missed} missed punches, {fixes} fix requests, comp offs"]})


OPTIONAL_HOLIDAYS = [("01-13", "Lohri"), ("01-14", "Makar Sankranti and Pongal"), ("04-14", "Ambedkar Jayanti"),
                     ("05-01", "Labour Day"), ("12-24", "Christmas Eve"), ("12-31", "New Year's Eve")]


def load_optional_holidays(conn, years) -> str:
    """Optional (restricted) holidays: everyone can pick 2 a year as optional leave."""
    n = 0
    for y in years:
        for md, name in OPTIONAL_HOLIDAYS:
            d = f"{y}-{md}"
            if not conn.execute("SELECT 1 FROM holidays WHERE date = ?", (d,)).fetchone():
                conn.execute("INSERT INTO holidays (date, name, optional) VALUES (?, ?, 1)", (d, name))
                n += 1
    conn.commit()
    return json.dumps({"notes": [f"{n} optional holidays"]})


def load_assets_and_claims(conn) -> str:
    """Made up company kit (a laptop and an ID card for everyone, some monitors and spares) and a
    few expense claims in different states, relative to today."""
    from datetime import timedelta

    from .config import today

    t = today()
    people = conn.execute("SELECT id, name, join_date, manager_id FROM employees WHERE is_active = 1 ORDER BY id").fetchall()
    models = ["Dell Latitude 5440", "Lenovo ThinkPad T14", "MacBook Air M3", "HP EliteBook 840"]
    n = {"LAP": 0, "IDC": 0, "MON": 0, "PHN": 0}

    def add(prefix, kind, name, status, who=None, since=None):
        n[prefix] += 1
        tag = f"NW-{prefix}-{n[prefix]:03d}"
        cur = conn.execute("""INSERT INTO assets (tag, kind, name, serial, status, assigned_to, assigned_on)
                              VALUES (?, ?, ?, ?, ?, ?, ?)""",
                           (tag, kind, name, f"SN{4100 + n[prefix] * 7}{prefix[0]}", status, who, since))
        conn.execute("INSERT INTO asset_events (asset_id, action, employee_id, note) VALUES (?, ?, ?, ?)",
                     (cur.lastrowid, "assigned" if who else "added", who, "From the first stock count"))

    for i, p in enumerate(people):
        if p["join_date"] > t.isoformat():
            continue
        add("LAP", "Laptop", models[i % 4], "assigned", p["id"], p["join_date"])
        add("IDC", "ID card", "Office access card", "assigned", p["id"], p["join_date"])
        if i % 3 == 0:
            add("MON", "Monitor", "Dell 24 inch P2423", "assigned", p["id"], p["join_date"])
    for _ in range(3):
        add("LAP", "Laptop", models[0], "in_stock")
    add("LAP", "Laptop", models[1], "repair")
    add("MON", "Monitor", "Dell 24 inch P2423", "in_stock")
    add("PHN", "Phone", "Samsung Galaxy A55 (sales demo)", "in_stock")
    # expense claims from people who have a manager
    rows = [p for p in people if p["manager_id"] and p["join_date"] <= t.isoformat()]
    samples = [("Travel", 1840, 6, "Cab to the client office and back", "pending"),
               ("Food while travelling", 620, 9, "Lunch during the Pune client visit", "pending"),
               ("Client meeting", 7400, 4, "Dinner with the Kestrel Payments team", "pending"),
               ("Internet and phone", 999, 20, "Home broadband for December", "approved"),
               ("Training and books", 2350, 25, "Designing Data Intensive Applications", "paid"),
               ("Office supplies", 450, 12, "Notebook and pens for the workshop", "rejected")]
    for (cat, amt, ago, desc, status), p in zip(samples, rows[1::5]):
        limits = {"Travel": 10000, "Food while travelling": 1500, "Client meeting": 5000, "Internet and phone": 1000,
                  "Training and books": 5000, "Office supplies": 3000}
        conn.execute("""INSERT INTO expense_claims (employee_id, category, amount, spent_on, description, over_limit, status,
                        decided_by, decided_at, note, paid_on) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                     (p["id"], cat, amt, (t - timedelta(days=ago)).isoformat(), desc, 1 if amt > limits[cat] else 0, status,
                      p["manager_id"] if status != "pending" else None,
                      (t - timedelta(days=ago - 2)).isoformat() if status != "pending" else None,
                      "Receipt is for a personal purchase" if status == "rejected" else None,
                      (t - timedelta(days=ago - 5)).isoformat() if status == "paid" else None))
    conn.commit()
    return json.dumps({"notes": [f"{sum(n.values())} assets and {len(samples)} expense claims"]})


def load_lifecycle(conn) -> str:
    """Made up joining and exit lists: the three newest joiners get an onboarding list, done up to today, and
    one employee gets an accepted resignation a few weeks out, with the exit list started."""
    from datetime import date, timedelta

    from . import lifecycle
    from .config import today

    t = today()
    hr = conn.execute("SELECT id FROM employees WHERE role = 'hr_admin' ORDER BY id LIMIT 1").fetchone()
    hr_id = hr[0] if hr else None
    newest = conn.execute("SELECT id, join_date FROM employees WHERE is_active = 1 AND role = 'employee' "
                          "ORDER BY join_date DESC LIMIT 3").fetchall()
    made = 0
    for p in newest:
        made += lifecycle.start(conn, None, p["id"], "onboarding", date.fromisoformat(p["join_date"]))
        conn.execute("UPDATE checklist_items SET done_at = due_on, done_by = ? WHERE employee_id = ? AND kind = 'onboarding' "
                     "AND due_on < ?", (hr_id, p["id"], t.isoformat()))
    leaver = conn.execute(
        "SELECT e.id FROM employees e WHERE e.is_active = 1 AND e.role = 'employee' AND e.manager_id IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM resignations r WHERE r.employee_id = e.id) "
        "AND e.id NOT IN ({}) ORDER BY e.join_date LIMIT 1".format(",".join(str(p["id"]) for p in newest) or "0")).fetchone()
    if leaver:
        lwd = t + timedelta(days=18)
        mgr = conn.execute("SELECT manager_id FROM employees WHERE id = ?", (leaver[0],)).fetchone()[0]
        conn.execute("INSERT INTO resignations (employee_id, reason, submitted_on, notice_days, last_working_day, status, "
                     "decided_by, decided_at, note) VALUES (?, ?, ?, 30, ?, 'accepted', ?, ?, ?)",
                     (leaver[0], "Moving to another city for family reasons.", (t - timedelta(days=12)).isoformat(),
                      lwd.isoformat(), mgr, (t - timedelta(days=11)).isoformat(), "Thanks for everything, all the best."))
        made += lifecycle.start(conn, None, leaver[0], "offboarding", lwd)
        conn.execute("UPDATE checklist_items SET done_at = ?, done_by = ? WHERE employee_id = ? AND kind = 'offboarding' "
                     "AND step = 'Plan the handover of work'", ((t - timedelta(days=3)).isoformat(), mgr, leaver[0]))
    conn.commit()
    return f"{made} checklist steps"


def load_reviews(conn) -> str:
    """A made up review cycle for the last six months, open, with goals for everyone and reviews at
    every stage: some self reviews, some manager reviews, a few final ratings."""
    import random
    from datetime import date, timedelta

    from .config import today

    t = today()
    rnd = random.Random(7)
    end = date(t.year, 6, 30) if t.month > 6 else date(t.year - 1, 12, 31)
    start = date(end.year, 1, 1) if end.month == 6 else date(end.year, 7, 1)
    name = ("January to June " if end.month == 6 else "July to December ") + str(end.year)
    hr = conn.execute("SELECT id FROM employees WHERE role = 'hr_admin' ORDER BY id LIMIT 1").fetchone()
    cur = conn.execute("INSERT INTO review_cycles (name, period_start, period_end, self_due, manager_due, status, created_by) "
                       "VALUES (?, ?, ?, ?, ?, 'open', ?)", (name, start.isoformat(), end.isoformat(),
                       (t + timedelta(days=12)).isoformat(), (t + timedelta(days=26)).isoformat(), hr[0] if hr else None))
    cid = cur.lastrowid
    bank = {
        "Engineering": ["Ship the new billing flow", "Cut page load time by 30%", "Reach 80% test coverage on the API",
                        "Mentor one new engineer"],
        "Sales": ["Close 40 lakh in new business", "Add 25 qualified leads a month", "Keep the demo to deal rate above 20%"],
        "Product": ["Launch the mobile app beta", "Run 12 customer interviews", "Publish the Q-plan on time"],
        "Finance": ["Close the books by the 5th every month", "Move vendor payments to one tool"],
        "Operations": ["Cut laptop set up time to 1 day", "Keep helpdesk tickets under 48 hours"],
        "HR": ["Hire 10 people for engineering", "Run the engagement survey", "Move all letters into the portal"],
    }
    people = conn.execute("SELECT * FROM employees WHERE is_active = 1 AND join_date <= ? ORDER BY id", (end.isoformat(),)).fetchall()
    notes_self = ["I delivered most of what I planned and helped the team when releases got tight.",
                  "Good half overall. I want to get better at planning my week so fewer things slip."]
    notes_mgr = ["Dependable and calm under pressure. Next step is owning a bigger piece end to end.",
                 "Strong output this half. Should share updates earlier when something is at risk."]
    n = 0
    for i, e in enumerate(people):
        goals = bank.get(e["department"] or "", ["Finish the planned work for the half", "Learn one new skill"])[:3]
        weights = [40, 35, 25][:len(goals)] if len(goals) == 3 else [60, 40][:len(goals)]
        if len(goals) == 1:
            weights = [100]
        for gtitle, w in zip(goals, weights):
            prog = rnd.choice([40, 60, 75, 90, 100])
            conn.execute("INSERT INTO goals (employee_id, cycle_id, title, weight, progress, status, created_by) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?)", (e["id"], cid, gtitle, w, prog,
                         "done" if prog == 100 else rnd.choice(["on_track", "on_track", "at_risk"]), e["id"]))
        stage = i % 5            # 0 none, 1 self, 2 self + manager, 3 final, 4 self
        if stage == 0 or not e["manager_id"]:
            continue
        sr = rnd.choice([3, 4, 4, 5])
        conn.execute("INSERT INTO reviews (cycle_id, employee_id, self_rating, self_note, self_at) VALUES (?, ?, ?, ?, ?)",
                     (cid, e["id"], sr, notes_self[i % 2], (t - timedelta(days=3)).isoformat()))
        n += 1
        if stage in (2, 3):
            mr = max(2, min(5, sr + rnd.choice([-1, 0, 0])))
            conn.execute("UPDATE reviews SET mgr_rating = ?, mgr_note = ?, mgr_by = ?, mgr_at = ? WHERE cycle_id = ? AND employee_id = ?",
                         (mr, notes_mgr[i % 2], e["manager_id"], (t - timedelta(days=1)).isoformat(), cid, e["id"]))
            if stage == 3 and hr and e["id"] != hr[0]:
                conn.execute("UPDATE reviews SET final_rating = ?, final_by = ?, final_at = ? WHERE cycle_id = ? AND employee_id = ?",
                             (mr, hr[0], t.isoformat(), cid, e["id"]))
    conn.commit()
    return f"1 cycle, {n} reviews"
