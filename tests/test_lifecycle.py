"""Joining and exit checklists, documents and letters. Today is 2027-03-10."""
from datetime import date

import pytest

from hrms import claims, employees, lifecycle, workplace
from hrms.db import connect
from hrms.errors import PermissionDenied, ValidationError

TODAY = date(2027, 3, 10)
PDF = ("pan.pdf", b"%PDF-1.4 test file")


@pytest.fixture
def db(app):
    conn = connect(app.config["DATABASE"])
    yield conn, {r["email"].split("@")[0]: r for r in conn.execute("SELECT * FROM employees")}
    conn.close()


def test_new_joiner_gets_a_joining_list(db):
    conn, p = db
    eid = employees.create(conn, p["hr"], {"name": "Nisha Rao", "email": "nisha@test.local", "join_date": "2027-03-15",
                                           "manager_id": str(p["manager"]["id"])}, "pw")
    steps = lifecycle.items(conn, p["hr"], eid, "onboarding")
    assert len(steps) == len(lifecycle.ONBOARDING)
    first = steps[0]
    assert first["due_on"] == "2027-03-12"                     # welcome mail 3 days before joining
    nisha = employees.get(conn, eid)
    own = next(s for s in lifecycle.items(conn, nisha, eid, "onboarding") if s["owner"] == "employee")
    assert own["can_tick"] and lifecycle.toggle(conn, nisha, own["id"], TODAY)
    hr_step = next(s for s in steps if s["owner"] == "hr")
    with pytest.raises(PermissionDenied):
        lifecycle.toggle(conn, nisha, hr_step["id"], TODAY)
    mgr_step = next(s for s in steps if s["owner"] == "manager")
    assert lifecycle.toggle(conn, p["manager"], mgr_step["id"], TODAY)
    with pytest.raises(PermissionDenied):
        lifecycle.items(conn, p["omar"], eid, "onboarding")    # not their team


def test_accepted_resignation_starts_exit_and_assets_must_come_back(db):
    conn, p = db
    esha, manny, hr = p["esha"], p["manager"], p["hr"]
    rid = workplace.resign(conn, esha, {"reason": "Higher studies", "confirm": "1"}, TODAY)
    workplace.resignation_decide(conn, manny, rid, True)
    steps = {s["step"]: s for s in lifecycle.items(conn, hr, esha["id"], "offboarding")}
    assert len(steps) == len(lifecycle.OFFBOARDING)
    aid = claims.add_asset(conn, hr, {"kind": "Laptop", "name": "Dell Latitude"})
    claims.assign(conn, hr, aid, esha["id"], TODAY)
    with pytest.raises(ValidationError, match="still has"):
        lifecycle.toggle(conn, hr, steps[lifecycle.ASSET_STEP]["id"], TODAY)
    with pytest.raises(ValidationError, match="other"):
        lifecycle.toggle(conn, hr, steps[lifecycle.LETTER_STEP]["id"], TODAY)
    claims.take_back(conn, hr, aid, "in_stock", "fine")
    assert lifecycle.toggle(conn, hr, steps[lifecycle.ASSET_STEP]["id"], TODAY)


def test_documents_upload_and_check(db):
    conn, p = db
    esha, hr, omar = p["esha"], p["hr"], p["omar"]
    with pytest.raises(ValidationError):
        lifecycle.upload(conn, esha, esha["id"], "PAN card", ("pan.exe", b"MZ"))
    did = lifecycle.upload(conn, esha, esha["id"], "PAN card", PDF)
    with pytest.raises(PermissionDenied):
        lifecycle.upload(conn, omar, esha["id"], "PAN card", PDF)
    with pytest.raises(PermissionDenied):
        lifecycle.document_path(conn, omar, did)
    assert lifecycle.pending_documents(conn, hr) == 1
    with pytest.raises(PermissionDenied):
        lifecycle.check(conn, esha, did, True)
    with pytest.raises(ValidationError):
        lifecycle.check(conn, hr, did, False, "")
    lifecycle.check(conn, hr, did, True)
    assert lifecycle.documents(conn, esha, esha["id"])[0]["status"] == "verified"


def test_letters(db):
    conn, p = db
    esha, hr = p["esha"], p["hr"]
    lid = lifecycle.issue(conn, esha, esha["id"], "employment", TODAY, "bank loan")
    l = lifecycle.letter(conn, esha, lid)
    assert l["facts"]["name"] == esha["name"] and l["ref"].startswith("NW/HR/2027/EMP/")
    with pytest.raises(PermissionDenied):
        lifecycle.issue(conn, esha, p["omar"]["id"], "employment", TODAY)
    with pytest.raises(PermissionDenied):
        lifecycle.issue(conn, esha, esha["id"], "experience", TODAY)
    with pytest.raises(ValidationError, match="no accepted resignation"):
        lifecycle.issue(conn, hr, esha["id"], "experience", TODAY)
    with pytest.raises(PermissionDenied):
        lifecycle.letter(conn, p["omar"], lid)


def test_pages_render(client):
    for email in ("hr@test.local", "manager@test.local", "esha@test.local"):
        client.login(email)
        for url in ("/joining-and-exit", "/documents", "/letters"):
            r = client.c.get(url, follow_redirects=True)
            assert r.status_code == 200, (email, url)
    client.login("hr@test.local")
    assert client.c.get("/documents?tab=review").status_code == 200
