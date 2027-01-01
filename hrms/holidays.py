"""Company holidays. HR publishes each year's list (policy section 4). Leave already booked keeps
the number of days it had when it was made; only new requests see a changed list."""
from datetime import date

from .errors import NotFound, PermissionDenied, ValidationError
from .permissions import is_hr


def years(conn, today: date) -> list[int]:
    ys = {int(r[0]) for r in conn.execute("SELECT DISTINCT substr(date, 1, 4) FROM holidays")}
    return sorted(ys | {today.year, today.year + 1})


def for_year(conn, year: int):
    return conn.execute("SELECT date, name, optional FROM holidays WHERE substr(date, 1, 4) = ? ORDER BY date",
                        (str(year),)).fetchall()


def has_list(conn, year: int) -> bool:
    return conn.execute("SELECT 1 FROM holidays WHERE substr(date, 1, 4) = ? LIMIT 1", (str(year),)).fetchone() is not None


def add(conn, user, data: dict) -> date:
    from . import access
    if not (is_hr(user) or (access.db() is not None and access.has(access.db(), user, "manage_holidays"))):
        raise PermissionDenied("Only HR can change the holiday list.")
    try:
        d = date.fromisoformat((data.get("date") or "").strip())
    except ValueError:
        raise ValidationError("Use a date like 2028-01-26.", "date")
    name = (data.get("name") or "").strip()
    if not name:
        raise ValidationError("Give the holiday a name.", "name")
    if len(name) > 80:
        raise ValidationError("Keep the name under 80 characters.", "name")
    if conn.execute("SELECT 1 FROM holidays WHERE date = ?", (d.isoformat(),)).fetchone():
        raise ValidationError("There's already a holiday on that date.", "date")
    optional = 1 if str(data.get("optional") or "").lower() in ("1", "on", "true", "yes") else 0
    conn.execute("INSERT INTO holidays (date, name, optional) VALUES (?, ?, ?)", (d.isoformat(), name, optional))
    conn.commit()
    return d


def remove(conn, user, day: str) -> None:
    from . import access
    if not (is_hr(user) or (access.db() is not None and access.has(access.db(), user, "manage_holidays"))):
        raise PermissionDenied("Only HR can change the holiday list.")
    if not conn.execute("SELECT 1 FROM holidays WHERE date = ?", (day,)).fetchone():
        raise NotFound("No holiday on that date.")
    conn.execute("DELETE FROM holidays WHERE date = ?", (day,))
    conn.commit()
