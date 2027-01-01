"""Test setup: a fresh database per test, seeded from small files written here,
so the tests never depend on the real seed data."""
import pytest

EMPLOYEES = """Employee ID,Full Name,Email,Department,Designation,Manager Email,Date of Joining,Role,Status,Date of Birth,Annual CTC
NW001,Hana HR,hr@test.local,HR,HR Manager,,2020-01-01,hr_admin,Active,1985-06-01,2400000
NW002,Manny Manager,manager@test.local,Engineering,Engineering Manager,hr@test.local,2020-03-12,manager,Active,1988-09-09,3000000
NW003,Esha Employee,esha@test.local,Engineering,Engineer,manager@test.local,2022-05-01,employee,Active,2000-03-13,1800000
NW004,Omar Other,omar@test.local,Sales,Sales Associate,hr@test.local,2022-05-01,employee,Active,1999-11-20,600000
NW005,Jaya Joiner,jaya@test.local,Engineering,Engineer,manager@test.local,2027-07-10,employee,Active,2001-01-01,900000
NW006,Dev Gone,dev@test.local,Engineering,Engineer,manager@test.local,2021-01-01,employee,Inactive,1995-03-11,900000
"""
HOLIDAYS = """Date,Holiday
2027-01-26,Republic Day
2027-03-22,Holi
2027-03-26,Good Friday
"""
PASSWORD = "testpass123"


AI_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "AI_USE_ANT_PROFILE", "ANTHROPIC_MODEL",
           "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
           "DEEPSEEK_API_KEY", "MISTRAL_API_KEY", "TOGETHER_API_KEY",
           "AI_PROVIDER", "AI_API_KEY", "AI_MODEL", "AI_BASE_URL")


@pytest.fixture
def app(tmp_path, monkeypatch):
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / "employees.csv").write_text(EMPLOYEES)
    (seed / "holidays.csv").write_text(HOLIDAYS)
    monkeypatch.setenv("HRMS_SEED_DIR", str(seed))
    monkeypatch.setenv("HRMS_DATABASE", str(tmp_path / "test.db"))
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    monkeypatch.setenv("SECRET_KEY", "test-only")
    monkeypatch.setenv("HRMS_TODAY", "2027-03-10")
    monkeypatch.setenv("HRMS_DEMO_ACTIVITY", "0")
    monkeypatch.setenv("HRMS_AI_STATE", str(tmp_path / "ai_state.json"))
    for var in AI_VARS:
        monkeypatch.delenv(var, raising=False)
    from hrms import create_app
    return create_app()


class Client:
    """Small wrapper: log in as someone and call the JSON API."""

    def __init__(self, app):
        self.c = app.test_client()

    def login(self, email):
        self.c.post("/api/logout")
        r = self.c.post("/api/login", json={"email": email, "password": PASSWORD})
        return r

    def get(self, url):
        return self.c.get(url)

    def post(self, url, body=None):
        return self.c.post(url, json=body or {})

    def patch(self, url, body):
        return self.c.patch(url, json=body)

    def apply(self, leave_type, start, end=None, **extra):
        return self.post("/api/leave", {"leave_type": leave_type, "start_date": start,
                                        "end_date": end or start, **extra})

    def balance(self, emp_id):
        return self.get(f"/api/employees/{emp_id}/leave-balance").json["balances"]


@pytest.fixture
def client(app):
    return Client(app)


def emp_id(client, email):
    """Look up an employee's id as HR."""
    client.login("hr@test.local")
    rows = client.get(f"/api/employees?q={email}&status=all").json["employees"]
    return rows[0]["id"]
