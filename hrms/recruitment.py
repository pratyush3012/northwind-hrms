"""Recruitment: job openings, applications (career site, job portals, referrals, added by HR),
the candidate pipeline, and a plain-code keyword match. The AI shortlist lives in ai/shortlist.py.

Who can do what:
* HR admin: everything here.
* Hiring manager (a manager named on a job): sees that job's candidates, adds feedback, and moves
  candidates between Shortlisted and Interview, or rejects them at those stages.
* Employee: sees open jobs and refers a friend. Never sees other candidates.
* Anyone, without logging in: the career site and its apply form.
"""
import json
import re
import secrets
import sqlite3
from pathlib import Path

from . import employees
from .errors import NotFound, PermissionDenied, ValidationError
from .permissions import HR, MANAGER, is_hr

SOURCES = ["Career site", "LinkedIn", "Naukri", "Indeed", "Referral", "Walk in", "Other"]
PORTALS = {"linkedin": "LinkedIn", "naukri": "Naukri", "indeed": "Indeed", "other": "Other"}
STAGES = {"applied": "Applied", "shortlisted": "Shortlisted", "interview": "Interview",
          "offer": "Offer", "hired": "Hired", "rejected": "Rejected"}
MANAGER_MOVES = {("shortlisted", "interview"), ("interview", "shortlisted"),
                 ("shortlisted", "rejected"), ("interview", "rejected")}
EMPLOYMENT_TYPES = ["Full time", "Part time", "Contract", "Internship"]
RESUME_SUFFIXES = (".pdf", ".docx", ".txt")
MAX_RESUME_BYTES = 2 * 1024 * 1024
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
STOP = set("""a an and or the of to in on for with at by from as is are be been has have having this that
these those your you our we will can able using use used years year experience strong good
hands into across any all its their them they who what when where which while about over least""".split())


# ----------------------------------------------------------------- helpers
def resume_dir(conn) -> Path:
    """Resumes sit next to the database (instance/resumes), never in the repo."""
    db_file = conn.execute("PRAGMA database_list").fetchone()[2]
    d = Path(db_file).parent / "resumes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _text(value, field, label, required=True, limit=4000) -> str:
    v = (value or "").strip()
    if required and not v:
        raise ValidationError(f"{label} is required.", field)
    if len(v) > limit:
        raise ValidationError(f"{label} is too long (at most {limit} characters).", field)
    return v


def requirement_list(job) -> list[str]:
    return [r.strip(" -*\u2022\t") for r in (job["requirements"] or "").splitlines() if r.strip(" -*\u2022\t")]


def _int(value, field, label):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValidationError(f"Pick a {label} from the list.", field)


# ----------------------------------------------------------------- jobs
def _job_fields(conn, data: dict) -> dict:
    out = {
        "title": _text(data.get("title"), "title", "Job title", limit=120),
        "department": _text(data.get("department"), "department", "Department", required=False, limit=80),
        "location": _text(data.get("location"), "location", "Location", required=False, limit=80) or "Bengaluru",
        "employment_type": (data.get("employment_type") or "Full time").strip(),
        "description": _text(data.get("description"), "description", "Description", limit=6000),
        "requirements": _text(data.get("requirements"), "requirements", "Requirements", limit=4000),
    }
    if out["employment_type"] not in EMPLOYMENT_TYPES:
        raise ValidationError("Pick an employment type from the list.", "employment_type")
    if not requirement_list(out):
        raise ValidationError("Add at least one requirement, one per line.", "requirements")
    hm = data.get("hiring_manager_id")
    if hm in (None, "", "0"):
        out["hiring_manager_id"] = None
    else:
        mgr = conn.execute("SELECT id, role, is_active, name FROM employees WHERE id = ?",
                           (_int(hm, "hiring_manager_id", "hiring manager"),)).fetchone()
        if not mgr or not mgr["is_active"] or mgr["role"] not in (HR, MANAGER):
            raise ValidationError("The hiring manager must be an active manager or HR admin.", "hiring_manager_id")
        out["hiring_manager_id"] = mgr["id"]
    return out


def job_create(conn, user, data: dict) -> int:
    if not is_hr(user):
        raise PermissionDenied("Only HR can open a job.")
    f = _job_fields(conn, data)
    cur = conn.execute("""INSERT INTO jobs (title, department, location, employment_type, description, requirements,
                          status, hiring_manager_id, created_by) VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?)""",
                       (f["title"], f["department"], f["location"], f["employment_type"], f["description"],
                        f["requirements"], f["hiring_manager_id"], user["id"]))
    conn.commit()
    return cur.lastrowid


def job_update(conn, user, job_id: int, data: dict) -> None:
    if not is_hr(user):
        raise PermissionDenied("Only HR can edit a job.")
    job_get(conn, job_id)
    f = _job_fields(conn, data)
    conn.execute("""UPDATE jobs SET title = ?, department = ?, location = ?, employment_type = ?, description = ?,
                    requirements = ?, hiring_manager_id = ? WHERE id = ?""",
                 (f["title"], f["department"], f["location"], f["employment_type"], f["description"],
                  f["requirements"], f["hiring_manager_id"], job_id))
    conn.commit()


def job_set_status(conn, user, job_id: int, status: str) -> None:
    if not is_hr(user):
        raise PermissionDenied("Only HR can open or close a job.")
    if status not in ("open", "closed"):
        raise ValidationError("Unknown status.", "status")
    job_get(conn, job_id)
    conn.execute("UPDATE jobs SET status = ? WHERE id = ?", (status, job_id))
    conn.commit()


def job_get(conn, job_id) -> sqlite3.Row:
    row = conn.execute("""SELECT j.*, m.name AS hiring_manager_name FROM jobs j
                          LEFT JOIN employees m ON m.id = j.hiring_manager_id WHERE j.id = ?""", (job_id,)).fetchone()
    if not row:
        raise NotFound("No job with that id.")
    return row


def can_see_candidates(user, job) -> bool:
    return is_hr(user) or (job["hiring_manager_id"] is not None and job["hiring_manager_id"] == user["id"])


def job_for(conn, user, job_id) -> sqlite3.Row:
    """A job as this user may see it. Employees only see open jobs (to refer someone)."""
    job = job_get(conn, job_id)
    if can_see_candidates(user, job) or job["status"] == "open":
        return job
    raise NotFound("No open job with that id.")


def jobs_list(conn, user, status: str = ""):
    sql = ["""SELECT j.*, m.name AS hiring_manager_name,
                     (SELECT COUNT(*) FROM applicants a WHERE a.job_id = j.id) AS n_all,
                     (SELECT COUNT(*) FROM applicants a WHERE a.job_id = j.id AND a.stage = 'applied') AS n_new,
                     (SELECT COUNT(*) FROM applicants a WHERE a.job_id = j.id AND a.stage IN ('shortlisted', 'interview', 'offer')) AS n_active
              FROM jobs j LEFT JOIN employees m ON m.id = j.hiring_manager_id WHERE 1=1"""]
    args: list = []
    if status in ("open", "closed"):
        sql.append("AND j.status = ?"); args.append(status)
    if not is_hr(user):
        sql.append("AND (j.status = 'open' OR j.hiring_manager_id = ?)"); args.append(user["id"])
    sql.append("ORDER BY CASE j.status WHEN 'open' THEN 0 ELSE 1 END, j.created_at DESC, j.id DESC")
    rows = conn.execute(" ".join(sql), args).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["can_see_candidates"] = can_see_candidates(user, r)
        if not d["can_see_candidates"]:
            d.update(n_all=None, n_new=None, n_active=None)   # employees don't get candidate numbers
        out.append(d)
    return out


def open_jobs(conn):
    return conn.execute("SELECT * FROM jobs WHERE status = 'open' ORDER BY created_at DESC, id DESC").fetchall()


# ----------------------------------------------------------------- resumes
def read_resume(conn, filename: str, data: bytes) -> tuple[str, str, str]:
    """Check and store an uploaded resume. Returns (stored file name, original name, text)."""
    original = Path(filename or "").name[:120]
    suffix = Path(original).suffix.lower()
    if suffix not in RESUME_SUFFIXES:
        raise ValidationError("Upload the resume as a PDF, Word (.docx) or text file.", "resume")
    if not data:
        raise ValidationError("The resume file is empty.", "resume")
    if len(data) > MAX_RESUME_BYTES:
        raise ValidationError("The resume is bigger than 2 MB. Please upload a smaller file.", "resume")
    from .security import check_file
    check_file(suffix, data, "resume")
    stored = f"{secrets.token_hex(12)}{suffix}"
    path = resume_dir(conn) / stored
    path.write_bytes(data)
    from .ai.docs import read_text
    try:
        text = read_text(path)
    except Exception:  # noqa: BLE001 - a broken file is the applicant's problem to fix, not a crash
        path.unlink(missing_ok=True)
        raise ValidationError("We couldn't open that file. Please upload a normal PDF or Word file.", "resume")
    if len(text.strip()) < 40:
        path.unlink(missing_ok=True)
        raise ValidationError("We couldn't read any text in that resume (it may be a scanned image). "
                              "Please upload a PDF or Word file with selectable text.", "resume")
    return stored, original, text[:60000]


def resume_text_only(conn, filename: str, data: bytes) -> str:
    """Read an uploaded resume's text without keeping the file (for the fit and CTC check)."""
    stored, _original, text = read_resume(conn, filename, data)
    (resume_dir(conn) / stored).unlink(missing_ok=True)
    return text


# ----------------------------------------------------------------- applications
def apply(conn, job_id, data: dict, resume: tuple[str, bytes] | None, source: str,
          referred_by: int | None = None, by_user=None) -> int:
    """One application. `resume` is (file name, bytes); `data` can carry resume_text instead (job portals)."""
    job = job_get(conn, job_id)
    if job["status"] != "open":
        raise ValidationError("This job isn't taking applications any more.")
    if source not in SOURCES:
        raise ValidationError("Pick where the candidate came from.", "source")
    if source in ("LinkedIn", "Naukri", "Indeed", "Walk in", "Other") and by_user is not None and not is_hr(by_user):
        raise PermissionDenied("Only HR adds candidates from job portals.")
    name = _text(data.get("name"), "name", "Name", limit=120)
    email = _text(data.get("email"), "email", "Email", limit=200).lower()
    if not EMAIL.match(email):
        raise ValidationError("That email doesn't look right.", "email")
    phone = _text(data.get("phone"), "phone", "Phone", required=False, limit=30)
    note = _text(data.get("note"), "note", "Note", required=False, limit=2000)
    if conn.execute("SELECT 1 FROM applicants WHERE job_id = ? AND email = ?", (job["id"], email)).fetchone():
        raise ValidationError("Someone with this email has already applied for this job.", "email")
    if conn.execute("SELECT 1 FROM employees WHERE lower(email) = ? AND is_active = 1", (email,)).fetchone():
        raise ValidationError("That's a current employee's email. Internal moves go through HR.", "email")
    stored = original = None
    if resume and resume[1]:
        stored, original, text = read_resume(conn, resume[0], resume[1])
    else:
        text = _text(data.get("resume_text"), "resume", "Resume", limit=60000)
        if len(text) < 40:
            raise ValidationError("Attach a resume.", "resume")
    cur = conn.execute("""INSERT INTO applicants (job_id, name, email, phone, source, referred_by, resume_file,
                          resume_name, resume_text, note, stage) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'applied')""",
                       (job["id"], name, email, phone, source, referred_by, stored, original, text, note))
    conn.commit()
    return cur.lastrowid


def applicant_get(conn, user, aid) -> sqlite3.Row:
    a = conn.execute("""SELECT a.*, j.title AS job_title, j.hiring_manager_id, j.requirements, j.status AS job_status,
                               r.name AS referred_by_name
                        FROM applicants a JOIN jobs j ON j.id = a.job_id
                        LEFT JOIN employees r ON r.id = a.referred_by WHERE a.id = ?""", (aid,)).fetchone()
    if not a:
        raise NotFound("No candidate with that id.")
    if not (is_hr(user) or (a["hiring_manager_id"] is not None and a["hiring_manager_id"] == user["id"])):
        raise PermissionDenied("Only HR and the job's hiring manager can see candidates.")
    return a


def applicants_for(conn, user, job_id, stage: str = ""):
    job = job_get(conn, job_id)
    if not can_see_candidates(user, job):
        raise PermissionDenied("Only HR and the job's hiring manager can see candidates.")
    sql = """SELECT a.*, r.name AS referred_by_name FROM applicants a
             LEFT JOIN employees r ON r.id = a.referred_by WHERE a.job_id = ?"""
    args: list = [job_id]
    if stage:
        if stage not in STAGES:
            raise ValidationError("Unknown stage.", "stage")
        sql += " AND a.stage = ?"; args.append(stage)
    sql += " ORDER BY CASE WHEN a.ai_score IS NULL THEN 1 ELSE 0 END, a.ai_score DESC, a.created_at DESC, a.id DESC"
    return conn.execute(sql, args).fetchall()


def move(conn, user, aid, stage: str) -> None:
    a = applicant_get(conn, user, aid)
    if stage not in STAGES:
        raise ValidationError("Unknown stage.", "stage")
    if stage == a["stage"]:
        return
    if not is_hr(user) and (a["stage"], stage) not in MANAGER_MOVES:
        raise PermissionDenied("Hiring managers move candidates between Shortlisted and Interview, or reject them. "
                               "HR makes offers and hires.")
    conn.execute("UPDATE applicants SET stage = ?, updated_at = datetime('now') WHERE id = ?", (stage, aid))
    conn.execute("INSERT INTO applicant_notes (applicant_id, author_id, body) VALUES (?, ?, ?)",
                 (aid, user["id"], f"Moved from {STAGES[a['stage']]} to {STAGES[stage]}."))
    conn.commit()


def add_note(conn, user, aid, body: str) -> None:
    applicant_get(conn, user, aid)
    body = _text(body, "body", "Feedback", limit=2000)
    conn.execute("INSERT INTO applicant_notes (applicant_id, author_id, body) VALUES (?, ?, ?)", (aid, user["id"], body))
    conn.execute("UPDATE applicants SET updated_at = datetime('now') WHERE id = ?", (aid,))
    conn.commit()


def notes_for(conn, aid):
    return conn.execute("""SELECT n.*, e.name AS author_name, e.role AS author_role FROM applicant_notes n
                           JOIN employees e ON e.id = n.author_id WHERE applicant_id = ? ORDER BY n.id""", (aid,)).fetchall()


def my_referrals(conn, user):
    return conn.execute("""SELECT a.id, a.name, a.stage, a.created_at, j.title AS job_title FROM applicants a
                           JOIN jobs j ON j.id = a.job_id WHERE a.referred_by = ? ORDER BY a.id DESC""",
                        (user["id"],)).fetchall()


def resume_path(conn, user, aid) -> tuple[Path, str]:
    a = applicant_get(conn, user, aid)
    if not a["resume_file"]:
        raise NotFound("This candidate came in without a file, only resume text.")
    p = resume_dir(conn) / Path(a["resume_file"]).name
    if not p.exists():
        raise NotFound("The resume file is missing.")
    return p, a["resume_name"] or p.name


def hiring_counts(conn, user) -> dict:
    if is_hr(user):
        where, args = "1=1", []
    else:
        where, args = "j.hiring_manager_id = ?", [user["id"]]
    row = conn.execute(f"""SELECT SUM(a.stage = 'applied') AS new, SUM(a.stage IN ('shortlisted', 'interview')) AS active,
                                  COUNT(DISTINCT CASE WHEN j.status = 'open' THEN j.id END) AS jobs
                           FROM jobs j LEFT JOIN applicants a ON a.job_id = j.id WHERE {where}""", args).fetchone()
    return {"new": row["new"] or 0, "active": row["active"] or 0, "jobs": row["jobs"] or 0}


# ----------------------------------------------------------------- keyword match (plain code, no AI)
def _keywords(req: str) -> list[str]:
    words = re.findall(r"[a-zA-Z][a-zA-Z+#.]{1,}", req.lower())
    out = []
    for w in words:
        w = w.strip(".")
        if (len(w) >= 3 or w in ("ci", "ai", "ml", "go", "ui", "ux", "qa")) and w not in STOP and w not in out:
            out.append(w)
    return out


def keyword_match(requirements: list[str], text: str) -> dict:
    """For each requirement: which of its key words appear in the resume. A requirement counts as
    matched when at least half its key words appear. It's a rough filter, labelled as such."""
    hay = " " + re.sub(r"[^a-z0-9+#.]+", " ", (text or "").lower()) + " "
    rows, met = [], 0
    for req in requirements:
        kws = _keywords(req)
        found = [k for k in kws if f" {k} " in hay or f" {k}s " in hay or (len(k) > 5 and k in hay)]
        ok = bool(kws) and len(found) * 2 >= len(kws)
        met += ok
        rows.append({"requirement": req, "found": found, "missing": [k for k in kws if k not in found], "met": ok})
    return {"rows": rows, "met": met, "total": len(requirements)}


def ai_result(a) -> dict | None:
    return json.loads(a["ai_result"]) if a["ai_result"] else None
