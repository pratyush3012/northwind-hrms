"""SQLite storage. One file (instance/hrms.db) so data survives restarts."""
import sqlite3
from pathlib import Path

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS employees (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    emp_code      TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    phone         TEXT,
    department    TEXT,
    designation   TEXT,
    role          TEXT NOT NULL CHECK (role IN ('hr_admin', 'manager', 'employee')),
    manager_id    INTEGER REFERENCES employees(id),
    join_date     TEXT NOT NULL,
    is_active     INTEGER NOT NULL DEFAULT 1,
    deactivated_at TEXT,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS holidays (
    date     TEXT PRIMARY KEY,
    name     TEXT NOT NULL,
    optional INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS leave_adjustments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    leave_type  TEXT NOT NULL,
    year        INTEGER NOT NULL,
    month       INTEGER NOT NULL,
    days        REAL NOT NULL,
    reason      TEXT NOT NULL,
    added_by    INTEGER REFERENCES employees(id),
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS attendance (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    date        TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('present', 'absent', 'half_day')),
    marked_by   INTEGER REFERENCES employees(id),
    marked_at   TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (employee_id, date)
);

CREATE TABLE IF NOT EXISTS leave_requests (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    leave_type  TEXT NOT NULL,
    start_date  TEXT NOT NULL,
    end_date    TEXT NOT NULL,
    days        REAL NOT NULL,
    half        TEXT,
    reason      TEXT,
    status      TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled')),
    decided_by  INTEGER REFERENCES employees(id),
    decided_at  TEXT,
    decision_note TEXT,
    doctor_note   TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS ai_cache (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS assistant_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER REFERENCES employees(id),
    question    TEXT NOT NULL,
    answer      TEXT NOT NULL,
    section     TEXT,
    answered    INTEGER NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS wfh_requests (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    date        TEXT NOT NULL,
    reason      TEXT,
    status      TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled')),
    decided_by  INTEGER REFERENCES employees(id),
    decided_at  TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS tickets (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    category    TEXT NOT NULL,
    subject     TEXT NOT NULL,
    description TEXT NOT NULL,
    confidential INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL CHECK (status IN ('open', 'in_progress', 'resolved')),
    ai_summary  TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS ticket_comments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id  INTEGER NOT NULL REFERENCES tickets(id),
    author_id  INTEGER NOT NULL REFERENCES employees(id),
    body       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS resignations (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id      INTEGER NOT NULL REFERENCES employees(id),
    reason           TEXT,
    submitted_on     TEXT NOT NULL,
    notice_days      INTEGER NOT NULL,
    last_working_day TEXT NOT NULL,
    status           TEXT NOT NULL CHECK (status IN ('pending', 'accepted', 'withdrawn', 'rejected')),
    decided_by       INTEGER REFERENCES employees(id),
    decided_at       TEXT,
    note             TEXT
);

CREATE TABLE IF NOT EXISTS announcements (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT NOT NULL,
    body       TEXT NOT NULL,
    author_id  INTEGER REFERENCES employees(id),
    pinned     INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wishes (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    from_id   INTEGER NOT NULL REFERENCES employees(id),
    to_id     INTEGER NOT NULL REFERENCES employees(id),
    kind      TEXT NOT NULL CHECK (kind IN ('birthday', 'anniversary')),
    on_date   TEXT NOT NULL,
    UNIQUE (from_id, to_id, kind, on_date)
);

CREATE TABLE IF NOT EXISTS jobs (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    title             TEXT NOT NULL,
    department        TEXT,
    location          TEXT,
    employment_type   TEXT NOT NULL DEFAULT 'Full time',
    description       TEXT NOT NULL,
    requirements      TEXT NOT NULL,
    status            TEXT NOT NULL CHECK (status IN ('open', 'closed')),
    hiring_manager_id INTEGER REFERENCES employees(id),
    created_by        INTEGER REFERENCES employees(id),
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS applicants (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id          INTEGER NOT NULL REFERENCES jobs(id),
    name            TEXT NOT NULL,
    email           TEXT NOT NULL,
    phone           TEXT,
    source          TEXT NOT NULL,
    referred_by     INTEGER REFERENCES employees(id),
    resume_file     TEXT,
    resume_name     TEXT,
    resume_text     TEXT NOT NULL DEFAULT '',
    note            TEXT,
    stage           TEXT NOT NULL CHECK (stage IN ('applied', 'shortlisted', 'interview', 'offer', 'hired', 'rejected')),
    ai_result       TEXT,
    ai_score        REAL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (job_id, email)
);

CREATE TABLE IF NOT EXISTS applicant_notes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    applicant_id INTEGER NOT NULL REFERENCES applicants(id),
    author_id    INTEGER NOT NULL REFERENCES employees(id),
    body         TEXT NOT NULL,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS attendance_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    date        TEXT NOT NULL,
    old_status  TEXT,
    new_status  TEXT,
    old_in      TEXT,
    old_out     TEXT,
    new_in      TEXT,
    new_out     TEXT,
    changed_by  INTEGER REFERENCES employees(id),
    source      TEXT,
    reason      TEXT,
    changed_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS regularisations (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id    INTEGER NOT NULL REFERENCES employees(id),
    date           TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('present', 'absent', 'half_day')),
    check_in       TEXT,
    check_out      TEXT,
    kind           TEXT,
    reason         TEXT,
    request_status TEXT NOT NULL CHECK (request_status IN ('pending', 'approved', 'rejected', 'cancelled')),
    decided_by     INTEGER REFERENCES employees(id),
    decided_at     TEXT,
    decision_note  TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS comp_offs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id    INTEGER NOT NULL REFERENCES employees(id),
    worked_date    TEXT NOT NULL,
    reason         TEXT,
    status         TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled')),
    decided_by     INTEGER REFERENCES employees(id),
    decided_at     TEXT,
    use_date       TEXT,
    use_status     TEXT CHECK (use_status IN ('pending', 'approved', 'rejected', 'cancelled')),
    use_decided_by INTEGER REFERENCES employees(id),
    use_decided_at TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS role_permissions (
    role    TEXT NOT NULL,
    perm    TEXT NOT NULL,
    allowed INTEGER NOT NULL,
    PRIMARY KEY (role, perm)
);

CREATE TABLE IF NOT EXISTS permission_grants (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id  INTEGER NOT NULL REFERENCES employees(id),
    perm         TEXT NOT NULL,
    effect       TEXT NOT NULL CHECK (effect IN ('grant', 'deny')),
    scope        TEXT NOT NULL CHECK (scope IN ('team', 'all')),
    on_behalf_of INTEGER REFERENCES employees(id),
    ends_on      TEXT,
    reason       TEXT,
    granted_by   INTEGER REFERENCES employees(id),
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    revoked_at   TEXT,
    revoked_by   INTEGER REFERENCES employees(id)
);

CREATE TABLE IF NOT EXISTS permission_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id  INTEGER REFERENCES employees(id),
    action    TEXT NOT NULL,
    target_id INTEGER REFERENCES employees(id),
    role      TEXT,
    perm      TEXT,
    detail    TEXT,
    reason    TEXT,
    at        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS expense_claims (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    category    TEXT NOT NULL,
    amount      INTEGER NOT NULL,
    spent_on    TEXT NOT NULL,
    description TEXT,
    receipt     TEXT,
    over_limit  INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'paid', 'cancelled')),
    decided_by  INTEGER REFERENCES employees(id),
    decided_at  TEXT,
    note        TEXT,
    paid_by     INTEGER REFERENCES employees(id),
    paid_on     TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS assets (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tag         TEXT NOT NULL UNIQUE,
    kind        TEXT NOT NULL,
    name        TEXT NOT NULL,
    serial      TEXT,
    status      TEXT NOT NULL CHECK (status IN ('in_stock', 'assigned', 'repair', 'retired')),
    assigned_to INTEGER REFERENCES employees(id),
    assigned_on TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS asset_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id    INTEGER NOT NULL REFERENCES assets(id),
    action      TEXT NOT NULL,
    employee_id INTEGER REFERENCES employees(id),
    done_by     INTEGER REFERENCES employees(id),
    note        TEXT,
    at          TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS checklist_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    kind        TEXT NOT NULL CHECK (kind IN ('onboarding', 'offboarding')),
    step        TEXT NOT NULL,
    owner       TEXT NOT NULL CHECK (owner IN ('hr', 'it', 'manager', 'employee')),
    due_on      TEXT,
    done_at     TEXT,
    done_by     INTEGER REFERENCES employees(id),
    note        TEXT,
    position    INTEGER NOT NULL DEFAULT 0,
    UNIQUE (employee_id, kind, step)
);

CREATE TABLE IF NOT EXISTS employee_documents (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id   INTEGER NOT NULL REFERENCES employees(id),
    kind          TEXT NOT NULL,
    original_name TEXT NOT NULL,
    stored        TEXT NOT NULL,
    uploaded_by   INTEGER REFERENCES employees(id),
    uploaded_at   TEXT NOT NULL DEFAULT (datetime('now')),
    status        TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted', 'verified', 'rejected')),
    checked_by    INTEGER REFERENCES employees(id),
    checked_at    TEXT,
    note          TEXT
);

CREATE TABLE IF NOT EXISTS letters (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    kind        TEXT NOT NULL,
    ref         TEXT NOT NULL UNIQUE,
    issued_by   INTEGER REFERENCES employees(id),
    issued_on   TEXT NOT NULL,
    facts       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS holiday_overrides (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    date        TEXT NOT NULL,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    action      TEXT NOT NULL CHECK (action IN ('work', 'off')),
    name        TEXT,
    reason      TEXT NOT NULL,
    created_by  INTEGER REFERENCES employees(id),
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    removed_at  TEXT,
    removed_by  INTEGER REFERENCES employees(id)
);
CREATE INDEX IF NOT EXISTS idx_holov ON holiday_overrides(employee_id, date);

CREATE TABLE IF NOT EXISTS review_cycles (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end   TEXT NOT NULL,
    self_due     TEXT NOT NULL,
    manager_due  TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('open', 'closed')),
    created_by   INTEGER REFERENCES employees(id),
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS goals (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    cycle_id    INTEGER NOT NULL REFERENCES review_cycles(id),
    title       TEXT NOT NULL,
    detail      TEXT,
    weight      INTEGER NOT NULL,
    progress    INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'on_track',
    created_by  INTEGER REFERENCES employees(id),
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT
);

CREATE TABLE IF NOT EXISTS reviews (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    cycle_id     INTEGER NOT NULL REFERENCES review_cycles(id),
    employee_id  INTEGER NOT NULL REFERENCES employees(id),
    self_rating  INTEGER, self_note TEXT, self_at TEXT,
    mgr_rating   INTEGER, mgr_note TEXT, mgr_by INTEGER REFERENCES employees(id), mgr_at TEXT,
    final_rating INTEGER, final_note TEXT, final_by INTEGER REFERENCES employees(id), final_at TEXT,
    UNIQUE (cycle_id, employee_id)
);

CREATE TABLE IF NOT EXISTS moment_seen (
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    kind        TEXT NOT NULL,
    ref_id      INTEGER NOT NULL,
    seen_at     TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (employee_id, kind, ref_id)
);

CREATE TABLE IF NOT EXISTS rate_events (
    id  INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL,
    at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rate ON rate_events(key, at);

CREATE INDEX IF NOT EXISTS idx_attlog_emp ON attendance_log(employee_id, date);
CREATE INDEX IF NOT EXISTS idx_reg_emp ON regularisations(employee_id, request_status);
CREATE INDEX IF NOT EXISTS idx_leave_emp ON leave_requests(employee_id, status);
CREATE INDEX IF NOT EXISTS idx_att_emp ON attendance(employee_id, date);
"""


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, detect_types=0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_database(app) -> None:
    """Create tables, and load seed data the first time only."""
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(app.config["DATABASE"])
    try:
        conn.executescript(SCHEMA)
        _migrate(conn)
        from . import finance, payroll_run
        finance.ensure(conn)
        payroll_run.ensure(conn)
        from . import payouts
        payouts.ensure(conn)
        from . import api_erp
        api_erp.ensure(conn)
        seeded = conn.execute("SELECT value FROM meta WHERE key = 'seeded'").fetchone()
        if not seeded and app.config.get("AUTO_SEED", True):
            from .seed import seed_all

            report = seed_all(conn, app.config["SEED_DIR"])
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('seeded', ?)", (report,))
            conn.commit()
        import os
        optional = conn.execute("SELECT value FROM meta WHERE key = 'seeded_optional'").fetchone()
        if not optional and app.config.get("AUTO_SEED", True) and os.environ.get("HRMS_DEMO_ACTIVITY", "1") != "0":
            from .config import today as _today
            from .seed import load_optional_holidays

            note = load_optional_holidays(conn, (_today().year, _today().year + 1))
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('seeded_optional', ?)", (note,))
            conn.commit()
        kit = conn.execute("SELECT value FROM meta WHERE key = 'seeded_kit'").fetchone()
        if not kit and app.config.get("AUTO_SEED", True) and os.environ.get("HRMS_DEMO_ACTIVITY", "1") != "0":
            from .seed import load_assets_and_claims

            note = load_assets_and_claims(conn)
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('seeded_kit', ?)", (note,))
            conn.commit()
        activity = conn.execute("SELECT value FROM meta WHERE key = 'seeded_activity'").fetchone()
        if not activity and app.config.get("AUTO_SEED", True) and os.environ.get("HRMS_DEMO_ACTIVITY", "1") != "0":
            from .seed import load_activity

            note = load_activity(conn)
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('seeded_activity', ?)", (note,))
            conn.commit()
        life = conn.execute("SELECT value FROM meta WHERE key = 'seeded_lifecycle'").fetchone()
        if not life and app.config.get("AUTO_SEED", True) and os.environ.get("HRMS_DEMO_ACTIVITY", "1") != "0":
            from .seed import load_lifecycle

            note = load_lifecycle(conn)
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('seeded_lifecycle', ?)", (note,))
            conn.commit()
        perf = conn.execute("SELECT value FROM meta WHERE key = 'seeded_reviews'").fetchone()
        if not perf and app.config.get("AUTO_SEED", True) and os.environ.get("HRMS_DEMO_ACTIVITY", "1") != "0":
            from .seed import load_reviews

            note = load_reviews(conn)
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('seeded_reviews', ?)", (note,))
            conn.commit()
        books = conn.execute("SELECT value FROM meta WHERE key = 'seeded_finance'").fetchone()
        if not books and app.config.get("AUTO_SEED", True) and os.environ.get("HRMS_DEMO_ACTIVITY", "1") != "0":
            from .seed_finance import load_finance

            note = load_finance(conn)
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('seeded_finance', ?)", (note,))
            conn.commit()
        payruns = conn.execute("SELECT value FROM meta WHERE key = 'seeded_payroll'").fetchone()
        if not payruns and app.config.get("AUTO_SEED", True) and os.environ.get("HRMS_DEMO_ACTIVITY", "1") != "0":
            from .seed_finance import load_payroll

            note = load_payroll(conn)
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('seeded_payroll', ?)", (note,))
            conn.commit()
        hiring = conn.execute("SELECT value FROM meta WHERE key = 'seeded_hiring'").fetchone()
        if not hiring and app.config.get("AUTO_SEED", True):
            # a database made before recruitment existed gets the sample jobs once, too
            from .seed import load_hiring

            note = load_hiring(conn, app.config["SEED_DIR"])
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('seeded_hiring', ?)", (note,))
            conn.commit()
    finally:
        conn.close()


def _migrate(conn) -> None:
    """Add columns that later versions need to a database made by an earlier version."""
    adj_cols = {r[1] for r in conn.execute("PRAGMA table_info(leave_adjustments)")}
    for col in ("removed_at TEXT", "removed_by INTEGER", "removed_reason TEXT"):
        if col.split()[0] not in adj_cols:
            conn.execute(f"ALTER TABLE leave_adjustments ADD COLUMN {col}")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(employees)")}
    if "birth_date" not in cols:
        conn.execute("ALTER TABLE employees ADD COLUMN birth_date TEXT")
    if "annual_ctc" not in cols:
        conn.execute("ALTER TABLE employees ADD COLUMN annual_ctc INTEGER")
    if "photo" not in cols:
        conn.execute("ALTER TABLE employees ADD COLUMN photo TEXT")
    if "self_signup" not in cols:   # 1 = made their own account on the sign up page
        conn.execute("ALTER TABLE employees ADD COLUMN self_signup INTEGER NOT NULL DEFAULT 0")
    if "tour_seen" not in cols:     # JSON list of pages whose guided tour this account has finished
        conn.execute("ALTER TABLE employees ADD COLUMN tour_seen TEXT NOT NULL DEFAULT '[]'")
    if "shift" not in cols:         # general, early or late (attendance.SHIFTS)
        conn.execute("ALTER TABLE employees ADD COLUMN shift TEXT NOT NULL DEFAULT 'general'")
    acols = {r[1] for r in conn.execute("PRAGMA table_info(attendance)")}
    for col in ("check_in", "check_out", "source", "note"):
        if col not in acols:
            conn.execute(f"ALTER TABLE attendance ADD COLUMN {col} TEXT")
    hcols = {r[1] for r in conn.execute("PRAGMA table_info(holidays)")}
    if "optional" not in hcols:
        conn.execute("ALTER TABLE holidays ADD COLUMN optional INTEGER NOT NULL DEFAULT 0")
    old_sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'leave_requests'").fetchone()
    if old_sql and "IN ('casual', 'sick')" in old_sql[0]:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(leave_requests)")]
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("""CREATE TABLE leave_requests_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT, employee_id INTEGER NOT NULL REFERENCES employees(id),
            leave_type TEXT NOT NULL, start_date TEXT NOT NULL, end_date TEXT NOT NULL, days REAL NOT NULL,
            half TEXT, reason TEXT,
            status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled')),
            decided_by INTEGER REFERENCES employees(id), decided_at TEXT, decision_note TEXT, doctor_note TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')))""")
        keep = [c for c in cols if c in ("id", "employee_id", "leave_type", "start_date", "end_date", "days", "reason",
                                          "status", "decided_by", "decided_at", "decision_note", "doctor_note", "created_at")]
        conn.execute(f"INSERT INTO leave_requests_new ({', '.join(keep)}) SELECT {', '.join(keep)} FROM leave_requests")
        conn.execute("DROP TABLE leave_requests")
        conn.execute("ALTER TABLE leave_requests_new RENAME TO leave_requests")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_leave_emp ON leave_requests(employee_id, status)")
        conn.execute("PRAGMA foreign_keys = ON")
    wcols = {r[1] for r in conn.execute("PRAGMA table_info(wfh_requests)")}
    if "half" not in wcols:         # first or second half of the day; empty means the whole day
        conn.execute("ALTER TABLE wfh_requests ADD COLUMN half TEXT")
    lcols = {r[1] for r in conn.execute("PRAGMA table_info(leave_requests)")}
    if "doctor_note" not in lcols:
        conn.execute("ALTER TABLE leave_requests ADD COLUMN doctor_note TEXT")
    conn.commit()


def reset_database(app) -> None:
    path = Path(app.config["DATABASE"])
    if path.exists():
        path.unlink()
    init_database(app)
