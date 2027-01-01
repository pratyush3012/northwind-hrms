"""Who may do what. Every route calls these on the server before touching data,
so hiding a button in the page is never the only protection.

    HR admin  - full access.
    Manager   - their own data, plus view / approve for their direct reports.
    Employee  - their own data only.
"""
from .errors import PermissionDenied

HR, MANAGER, EMPLOYEE = "hr_admin", "manager", "employee"
ROLE_LABELS = {HR: "HR admin", MANAGER: "Manager", EMPLOYEE: "Employee"}


def is_hr(user) -> bool:
    return user["role"] == HR


def manages(user, employee, perm: str = "view_team") -> bool:
    """True if `user` may act on `employee` with `perm`: someone anywhere below them in the
    reporting line (when their role or a grant gives them perm), or in the team of a manager who
    delegated perm to them. See access.py."""
    from . import access
    if user["id"] == employee["id"]:
        return False
    return access.covers(user, employee, perm)


def can_view_employee(user, employee) -> bool:
    return is_hr(user) or user["id"] == employee["id"] or manages(user, employee, "view_team") \
        or manages(user, employee, "approve_requests") or manages(user, employee, "edit_attendance") \
        or manages(user, employee, "view_salaries")


def require_view_employee(user, employee) -> None:
    if not can_view_employee(user, employee):
        raise PermissionDenied("You can only see your own record" +
                               (" and your team's." if user["role"] == MANAGER else "."))


def require_hr(user, action: str = "do this") -> None:
    if not is_hr(user):
        raise PermissionDenied(f"Only an HR admin can {action}.")


def can_mark_attendance(user, employee, is_today: bool) -> bool:
    if is_hr(user) or manages(user, employee, "edit_attendance"):
        return True
    return user["id"] == employee["id"] and is_today


def can_decide_leave(user, request_owner) -> bool:
    """Approve or reject. Nobody decides their own request."""
    if user["id"] == request_owner["id"]:
        from . import approvals
        return approvals.auto_allowed(request_owner["id"])   # only the automatic path for someone nobody can approve
    return is_hr(user) or manages(user, request_owner, "approve_requests")
