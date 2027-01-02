"""Payslip PDFs, all of a run's payslips as a ZIP, the yearly tax summary, the attendance lock and the money card."""
import io
import zipfile
from datetime import date

import pytest

from hrms import attendance, payroll, payroll_run, pdf
from hrms.errors import PermissionDenied, ValidationError

TODAY = date(2027, 3, 10)


@pytest.fixture
def db(app):
    with app.app_context():
        from hrms.db import get_db
        yield get_db()


def person(db, email):
    return db.execute("SELECT * FROM employees WHERE email = ?", (email,)).fetchone()


def approved(db):
    hr, mgr = person(db, "hr@test.local"), person(db, "manager@test.local")
    db.execute("INSERT INTO permission_grants (employee_id, perm, effect, scope, granted_by) VALUES (?, 'run_payroll', 'grant', 'all', ?)",
               (mgr["id"], hr["id"]))
    db.commit()
    rid = payroll_run.create_run(db, hr, 2027, 2, TODAY)
    payroll_run.approve(db, person(db, "manager@test.local"), rid, TODAY)
    return hr, rid


def test_payslip_pdf_is_a_real_pdf_with_the_figures(db):
    esha = person(db, "esha@test.local")
    s = payroll.payslip(db, esha, esha["id"], 2027, 2, TODAY)
    data = pdf.payslip_pdf([s])
    assert data.startswith(b"%PDF-1.4") and data.rstrip().endswith(b"%%EOF")
    from pypdf import PdfReader
    text = PdfReader(io.BytesIO(data)).pages[0].extract_text()
    assert "Esha Employee" in text and "Payslip for February 2027" in text and pdf._money(s["net"]) in text


def test_attendance_is_locked_once_payroll_is_approved(db):
    hr, _ = approved(db)
    esha = person(db, "esha@test.local")
    with pytest.raises(ValidationError):
        attendance.mark(db, hr, esha["id"], "2027-02-10", "absent", TODAY)
    attendance.mark(db, hr, esha["id"], "2027-03-09", "absent", TODAY)      # March is still open


def test_tax_summary_adds_up_the_year(db):
    esha = person(db, "esha@test.local")
    t = payroll.tax_summary(db, esha, esha["id"], 2026, TODAY)
    assert t["months"] and t["totals"]["gross"] == sum(m["gross"] for m in t["months"])
    assert t["taxable"] == t["totals"]["gross"] - 75000 - t["totals"]["pt"]
    with pytest.raises(PermissionDenied):
        payroll.tax_summary(db, person(db, "omar@test.local"), esha["id"], 2026, TODAY)
    assert pdf.tax_summary_pdf(t).startswith(b"%PDF")


def test_run_zip_and_pages(client, db):
    _, rid = approved(db)
    client.login("hr@test.local")
    r = client.get(f"/payroll/runs/{rid}/payslips.zip")
    assert r.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(r.data)).namelist()
    assert len(names) >= 3 and all(n.endswith(".pdf") for n in names)
    assert client.get("/payroll/tax").status_code == 200
    assert client.get("/payroll/tax?format=pdf").headers["Content-Type"] == "application/pdf"
    assert b"Money" in client.get("/dashboard").data
    client.login("esha@test.local")
    assert client.get("/payroll/payslip.pdf?year=2027&month=2").headers["Content-Type"] == "application/pdf"
    assert client.get(f"/payroll/runs/{rid}/payslips.zip").status_code == 403
    assert b"money-card" not in client.get("/dashboard").data
