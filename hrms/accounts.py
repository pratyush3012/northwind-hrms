"""Things a person does with their own account: sign up, profile photo, guided tour progress."""
import json
import re
import secrets
from datetime import date
from pathlib import Path

from werkzeug.security import generate_password_hash

from .errors import NotFound, PermissionDenied, ValidationError
from .permissions import is_hr

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHOTO_MAX = 2 * 1024 * 1024
# file types by their first bytes, not by the name someone gave the file
PHOTO_KINDS = {b"\xff\xd8\xff": ".jpg", b"\x89PNG\r\n\x1a\n": ".png"}
TOUR_PAGE = re.compile(r"^[a-z_]+\.[a-z_]+$")


# ----------------------------------------------------------------- sign up
def departments(conn) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT department FROM employees WHERE department IS NOT NULL AND department != '' ORDER BY department")]


def signup(conn, data: dict, today: date) -> int:
    """A new person makes their own account. It always starts as an Employee reporting to HR;
    HR can change the role and manager later. Nobody can make themselves HR or a manager."""
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    dept = (data.get("department") or "").strip()
    title = (data.get("designation") or "").strip()
    if not 2 <= len(name) <= 80:
        raise ValidationError("Enter your full name.", "name")
    if not EMAIL.match(email) or len(email) > 120:
        raise ValidationError("That email doesn't look right.", "email")
    if conn.execute("SELECT 1 FROM employees WHERE email = ?", (email,)).fetchone():
        raise ValidationError("There's already an account with this email. Log in instead.", "email")
    if len(password) < 8:
        raise ValidationError("Use a password of at least 8 characters.", "password")
    if password != (data.get("password2") or ""):
        raise ValidationError("The two passwords don't match.", "password2")
    if dept not in departments(conn):
        raise ValidationError("Pick your department from the list.", "department")
    if len(title) > 80:
        raise ValidationError("Keep the job title under 80 characters.", "designation")
    hr = conn.execute("SELECT id FROM employees WHERE role = 'hr_admin' AND is_active = 1 ORDER BY id LIMIT 1").fetchone()
    n = conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0] + 1
    while conn.execute("SELECT 1 FROM employees WHERE emp_code = ?", (f"NW{n:03d}",)).fetchone():
        n += 1
    cur = conn.execute(
        """INSERT INTO employees (emp_code, name, email, department, designation, role, manager_id, join_date,
                                  password_hash, self_signup) VALUES (?, ?, ?, ?, ?, 'employee', ?, ?, ?, 1)""",
        (f"NW{n:03d}", name, email, dept, title or None, hr["id"] if hr else None, today.isoformat(),
         generate_password_hash(password)))
    conn.commit()
    return cur.lastrowid


# ----------------------------------------------------------------- profile photo
def _photo_dir(conn) -> Path:
    db_file = conn.execute("PRAGMA database_list").fetchone()[2]
    d = Path(db_file).parent / "photos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def set_photo(conn, user, employee_id: int, upload) -> None:
    if user["id"] != employee_id and not is_hr(user):
        raise PermissionDenied("You can change only your own photo.")
    emp = conn.execute("SELECT id, photo FROM employees WHERE id = ?", (employee_id,)).fetchone()
    if not emp:
        raise NotFound("No employee with that id.")
    name, data = upload if upload else ("", b"")
    if not data:
        raise ValidationError("Pick a photo first.", "photo")
    if len(data) > PHOTO_MAX:
        raise ValidationError("The photo must be under 2 MB.", "photo")
    suffix = next((ext for magic, ext in PHOTO_KINDS.items() if data.startswith(magic)), None)
    if not suffix:
        raise ValidationError("Use a JPG or PNG photo.", "photo")
    stored = f"{employee_id}-{secrets.token_hex(6)}{suffix}"
    (_photo_dir(conn) / stored).write_bytes(data)
    _remove_file(conn, emp["photo"])
    conn.execute("UPDATE employees SET photo = ?, updated_at = datetime('now') WHERE id = ?", (stored, employee_id))
    conn.commit()


def remove_photo(conn, user, employee_id: int) -> None:
    if user["id"] != employee_id and not is_hr(user):
        raise PermissionDenied("You can change only your own photo.")
    emp = conn.execute("SELECT photo FROM employees WHERE id = ?", (employee_id,)).fetchone()
    if not emp:
        raise NotFound("No employee with that id.")
    _remove_file(conn, emp["photo"])
    conn.execute("UPDATE employees SET photo = NULL WHERE id = ?", (employee_id,))
    conn.commit()


def _remove_file(conn, stored):
    if stored:
        p = _photo_dir(conn) / Path(stored).name
        if p.exists():
            p.unlink()


def photo_path(conn, employee_id: int) -> Path:
    emp = conn.execute("SELECT photo FROM employees WHERE id = ?", (employee_id,)).fetchone()
    if not emp or not emp["photo"]:
        raise NotFound("No photo.")
    p = _photo_dir(conn) / Path(emp["photo"]).name
    if not p.exists():
        raise NotFound("No photo.")
    return p


def photo_map(conn) -> dict[int, str]:
    """{employee id: version} for everyone with a photo, so pages can show them cheaply."""
    return {r["id"]: r["photo"].split("-")[-1].split(".")[0]
            for r in conn.execute("SELECT id, photo FROM employees WHERE photo IS NOT NULL")}


# ----------------------------------------------------------------- guided tour
def tour_mode(user) -> str:
    """Demo accounts are shared by everyone who tries the app, so their tour is remembered per
    browser (each new device sees it once). An account someone made for themselves remembers it on
    the server, so it shows once however many devices they use."""
    return "account" if user["self_signup"] else "device"


def tour_seen(user) -> list[str]:
    try:
        seen = json.loads(user["tour_seen"] or "[]")
        return [s for s in seen if isinstance(s, str)]
    except (ValueError, TypeError):
        return []


def mark_tour_seen(conn, user, pages: list) -> list[str]:
    seen = tour_seen(user)
    for p in pages:
        if isinstance(p, str) and (TOUR_PAGE.match(p) or p == "*") and p not in seen:
            seen.append(p)
    seen = seen[-200:]
    conn.execute("UPDATE employees SET tour_seen = ? WHERE id = ?", (json.dumps(seen), user["id"]))
    conn.commit()
    return seen


def reset_tour(conn, user) -> None:
    conn.execute("UPDATE employees SET tour_seen = '[]' WHERE id = ?", (user["id"],))
    conn.commit()
