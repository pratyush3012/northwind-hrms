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
    date TEXT PRIMARY KEY,
    name TEXT NOT NULL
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
    leave_type  TEXT NOT NULL CHECK (leave_type IN ('casual', 'sick')),
    start_date  TEXT NOT NULL,
    end_date    TEXT NOT NULL,
    days        INTEGER NOT NULL,
    reason      TEXT,
    status      TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled')),
    decided_by  INTEGER REFERENCES employees(id),
    decided_at  TEXT,
    decision_note TEXT,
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

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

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
        seeded = conn.execute("SELECT value FROM meta WHERE key = 'seeded'").fetchone()
        if not seeded and app.config.get("AUTO_SEED", True):
            from .seed import seed_all

            report = seed_all(conn, app.config["SEED_DIR"])
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('seeded', ?)", (report,))
            conn.commit()
    finally:
        conn.close()


def _migrate(conn) -> None:
    """Add columns that later versions need to a database made by an earlier version."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(employees)")}
    if "birth_date" not in cols:
        conn.execute("ALTER TABLE employees ADD COLUMN birth_date TEXT")
    if "annual_ctc" not in cols:
        conn.execute("ALTER TABLE employees ADD COLUMN annual_ctc INTEGER")
    conn.commit()


def reset_database(app) -> None:
    path = Path(app.config["DATABASE"])
    if path.exists():
        path.unlink()
    init_database(app)
