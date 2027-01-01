"""Every main flow, clicked through the real HTML pages and forms (with CSRF tokens),
for all three roles. These catch broken pages and broken redirects, not just broken rules."""
import html as _html
import re

from .conftest import PASSWORD, emp_id


class Browser:
    def __init__(self, app):
        self.c = app.test_client()

    def token(self, html):
        m = re.search(r'name="csrf_token" value="([^"]+)"', html)
        return m.group(1) if m else ""

    def get(self, url, expect=200):
        r = self.c.get(url, follow_redirects=True)
        assert r.status_code == expect, (url, r.status_code)
        return _html.unescape(r.data.decode())

    def post(self, url, data, page="/dashboard"):
        data = {"csrf_token": self.token(self.get(page)), **data}
        r = self.c.post(url, data=data, follow_redirects=True)
        assert r.status_code < 500, (url, r.status_code)
        return _html.unescape(r.data.decode())

    def login(self, email):
        tok = self.token(self.c.get("/login").data.decode())
        html = _html.unescape(self.c.post("/login", data={"email": email, "password": PASSWORD, "csrf_token": tok},
                                          follow_redirects=True).data.decode())
        assert "Good to see you" in html, html[:300]
        return html


def test_login_page_lists_demo_accounts_and_rejects_bad_password(app):
    b = Browser(app)
    html = b.get("/login")
    assert "hr@test.local" in html and "manager@test.local" in html
    r = b.c.post("/login", data={"email": "hr@test.local", "password": "wrong", "csrf_token": b.token(html)})
    assert "don't match" in _html.unescape(r.data.decode())
    r = b.c.post("/login", data={"email": "hr@test.local", "password": PASSWORD})      # no token: refused
    assert r.status_code == 400


def test_hr_adds_edits_and_deactivates_an_employee(app):
    b = Browser(app)
    b.login("hr@test.local")
    mgr = emp_id(_api(app), "manager@test.local")
    html = b.post("/employees/new", {"name": "Neel New", "email": "neel@test.local", "join_date": "2027-03-01",
                                     "role": "employee", "manager_id": str(mgr), "department": "Engineering"},
                  page="/employees/new")
    assert "Neel New was added" in html
    new_id = int(re.search(r'/employees/(\d+)/edit', html).group(1))
    html = b.post(f"/employees/{new_id}/edit", {"name": "Neel New", "email": "neel@test.local", "join_date": "2027-03-01",
                                                 "role": "employee", "manager_id": str(mgr), "designation": "Engineer"},
                  page=f"/employees/{new_id}/edit")
    assert "Saved." in html and "Engineer" in html
    html = b.post("/employees/new", {"name": "Bad", "email": "not-an-email", "join_date": "2027-03-01"}, page="/employees/new")
    assert "doesn't look right" in html
    html = b.post(f"/employees/{new_id}/deactivate", {})
    assert "Deactivated" in html
    assert "neel" not in b.get("/employees?q=neel").lower().split("nobody matches")[0].split("<tbody>")[1]
    assert "Neel New" in b.get("/employees?q=neel&status=inactive")


def test_employee_leave_flow_with_manager_decisions(app):
    emp, mgr = Browser(app), Browser(app)
    emp.login("esha@test.local")
    html = emp.get("/leave")
    assert "Apply for leave" in html and 'data-picker=' in html
    # across the Good Friday weekend: 2 days
    html = emp.post("/leave/apply", {"leave_type": "casual", "start_date": "2027-03-25", "end_date": "2027-03-29"}, page="/leave")
    assert "Leave request sent" in html and "Manny Manager (your manager)" in html
    # overlap is refused with a clear message, and the form keeps what was typed
    html = emp.post("/leave/apply", {"leave_type": "sick", "start_date": "2027-03-29", "end_date": "2027-03-29"}, page="/leave")
    assert "overlap" in html
    html = emp.post("/leave/apply", {"leave_type": "sick", "start_date": "2027-04-05", "end_date": "2027-04-06"}, page="/leave")
    assert "Leave request sent" in html and "Manny Manager (your manager)" in html

    mgr.login("manager@test.local")
    html = mgr.get("/leave/approvals")
    ids = re.findall(r'/leave/(\d+)/approve', html)
    assert len(ids) == 2
    assert "Approved." in mgr.post(f"/leave/{ids[0]}/approve", {}, page="/leave/approvals")
    assert "Rejected" in mgr.post(f"/leave/{ids[1]}/reject", {}, page="/leave/approvals")

    html = emp.get("/leave")
    assert "Approved" in html and "Rejected" in html
    # cancel the approved one (it hasn't started), days come back
    rid = re.search(r'/leave/(\d+)/cancel', html).group(1)
    assert "Cancelled" in emp.post(f"/leave/{rid}/cancel", {}, page="/leave")


def test_attendance_marking_and_month_view(app):
    mgr = Browser(app)
    mgr.login("manager@test.local")
    esha = emp_id(_api(app), "esha@test.local")
    html = mgr.get("/attendance")
    assert f'status_{esha}' in html
    html = mgr.post("/attendance/mark", {"date": "2027-03-10", f"status_{esha}": "half_day"}, page="/attendance")
    assert "Saved attendance for 1 person" in html
    html = mgr.get(f"/attendance/{esha}?month=2027-03")
    assert "Half day" in html and "Good Friday" in html


def test_access_denied_pages(app):
    b = Browser(app)
    b.login("esha@test.local")
    omar = emp_id(_api(app), "omar@test.local")
    b.login("esha@test.local")
    assert "You can only see your own record" in b.get(f"/employees/{omar}", expect=403)
    b.get("/leave/approvals", expect=403)
    b.get("/screening", expect=403)
    b.get("/employees/new", expect=403)
    m = Browser(app)
    m.login("manager@test.local")
    m.get(f"/employees/{omar}", expect=403)


def test_every_page_renders_for_every_role(app):
    for email in ("hr@test.local", "manager@test.local", "esha@test.local"):
        b = Browser(app)
        b.login(email)
        for url in ("/dashboard", "/employees", "/attendance", "/leave", "/holidays", "/assistant"):
            assert b.c.get(url, follow_redirects=True).status_code == 200, (email, url)


def test_logout(app):
    b = Browser(app)
    b.login("esha@test.local")
    html = b.post("/logout", {})
    assert "logged out" in html
    assert b.c.get("/dashboard").status_code == 302


def _api(app):
    from .conftest import Client
    return Client(app)
