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


def manages(user, employee) -> bool:
    """True if `employee` reports directly to `user`."""
    return employee["manager_id"] is not None and employee["manager_id"] == user["id"]


def can_view_employee(user, employee) -> bool:
    return is_hr(user) or user["id"] == employee["id"] or manages(user, employee)


def require_view_employee(user, employee) -> None:
    if not can_view_employee(user, employee):
        raise PermissionDenied("You can only see your own record" +
                               (" and your team's." if user["role"] == MANAGER else "."))


def require_hr(user, action: str = "do this") -> None:
    if not is_hr(user):
        raise PermissionDenied(f"Only an HR admin can {action}.")


def can_mark_attendance(user, employee, is_today: bool) -> bool:
    if is_hr(user) or manages(user, employee):
        return True
    return user["id"] == employee["id"] and is_today


def can_decide_leave(user, request_owner) -> bool:
    """Approve or reject. Nobody decides their own request."""
    if user["id"] == request_owner["id"]:
        return False
    return is_hr(user) or manages(user, request_owner)
