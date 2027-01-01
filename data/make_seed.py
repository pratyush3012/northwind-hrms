"""Makes the fictional seed documents in data/seed/ (policy PDF, job description, resumes).

The app does NOT need this script to run: its output is committed. It's kept so anyone can see
how the sample files were made and change them. It needs two extra libraries, used only here:

    python -m pip install reportlab python-docx
    python data/make_seed.py

Every person and company in these files is made up.
"""
from pathlib import Path

from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

SEED = Path(__file__).parent / "seed"
styles = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=styles["Title"], fontSize=20, spaceAfter=6)
H2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=13, spaceBefore=10, spaceAfter=4)
H3 = ParagraphStyle("h3", parent=styles["Heading3"], fontSize=11, spaceBefore=6, spaceAfter=2)
P = ParagraphStyle("p", parent=styles["BodyText"], fontSize=10, leading=14)


def pdf(path: Path, blocks):
    """blocks: list of (kind, text) with kind in title, h2, h3, p, ul (text is a list)."""
    story = []
    for kind, text in blocks:
        if kind == "title":
            story.append(Paragraph(text, H1))
        elif kind == "h2":
            story.append(Paragraph(text, H2))
        elif kind == "h3":
            story.append(Paragraph(text, H3))
        elif kind == "p":
            story.append(Paragraph(text, P))
        elif kind == "ul":
            for t in text:
                story.append(Paragraph("\u2022 " + t, ParagraphStyle("li", parent=P, leftIndent=14, firstLineIndent=-9)))
        elif kind == "space":
            story.append(Spacer(1, 6))
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                      topMargin=18 * mm, bottomMargin=18 * mm, title=path.stem).build(story)


def docx(path: Path, blocks):
    d = Document()
    for kind, text in blocks:
        if kind == "title":
            d.add_heading(text, 0)
        elif kind in ("h2", "h3"):
            d.add_heading(text, 2 if kind == "h2" else 3)
        elif kind == "p":
            d.add_paragraph(text)
        elif kind == "ul":
            for t in text:
                d.add_paragraph("\u2022 " + t)
    d.save(str(path))


POLICY = [
    ("title", "Northwind Labs Employee Handbook 2027"),
    ("p", "This handbook sets out the HR policies for everyone employed by Northwind Labs. "
          "If anything here is unclear, ask HR before you act on it."),
    ("h2", "1. Working hours"),
    ("p", "Office hours are 9:30 am to 6:30 pm, Monday to Friday, with a one hour lunch break."),
    ("p", "Core hours are 11:00 am to 4:00 pm. Everyone should be available during core hours."),
    ("p", "Saturdays and Sundays are weekly offs."),
    ("h2", "2. Attendance"),
    ("p", "Managers mark attendance for their team each working day as present, absent or half day."),
    ("p", "A day with less than 4.5 hours of work is marked as a half day."),
    ("p", "Arriving after 10:30 am three times in one month is raised with your manager."),
    ("p", "An absence without approved leave is marked absent and may lead to loss of pay."),
    ("h2", "3. Leave"),
    ("h3", "3.1 Casual leave"),
    ("p", "Employees get 12 days of casual leave a year. One day is credited on the 1st of every month."),
    ("p", "Unused casual leave does not carry forward to the next year and cannot be encashed."),
    ("h3", "3.2 Sick leave"),
    ("p", "Employees get 8 days of sick leave a year, all credited on 1 January."),
    ("p", "A doctor's note is needed for sick leave of more than 2 days in a row."),
    ("h3", "3.3 Joining during the year"),
    ("p", "Someone who joins during the year gets leave in proportion to the months left, counting the joining month."),
    ("h3", "3.4 Applying for leave"),
    ("p", "Apply for leave through the HR portal. Casual leave should be applied for at least 3 working days in advance."),
    ("p", "Your manager approves or rejects the request. HR can also approve it. Nobody approves their own leave."),
    ("p", "Weekends and company holidays that fall inside a leave request are not counted as leave days."),
    ("p", "A request cannot overlap another request that is pending or approved."),
    ("p", "Pending requests hold days from your balance until they are decided."),
    ("h3", "3.5 Cancelling leave"),
    ("p", "You can cancel a pending request at any time, or an approved request before it starts. The days go back to your balance."),
    ("p", "Once approved leave has started, only HR can cancel it."),
    ("h2", "4. Company holidays"),
    ("p", "Northwind Labs publishes its holiday list at the start of each year. There are 12 company holidays in 2027."),
    ("p", "If a holiday falls on a weekend, it is not moved to another day."),
    ("h2", "5. Working from home"),
    ("p", "Employees may work from home on up to 2 days a week, with their manager's approval."),
    ("p", "Employees on probation work from the office for their first month."),
    ("h2", "6. Probation and notice period"),
    ("p", "New employees are on probation for 3 months. The notice period during probation is 15 days."),
    ("p", "After probation, the notice period is 60 days for everyone."),
    ("h2", "7. Expenses and travel"),
    ("p", "Submit expense claims with receipts within 30 days of spending the money. Claims are paid with the next salary."),
    ("p", "For work travel, book economy class flights and trains in 3 tier AC. Your manager approves the trip before you book."),
    ("h2", "8. Laptops and equipment"),
    ("p", "Every employee gets a company laptop. Return it to IT on your last working day."),
    ("p", "Report a lost or stolen laptop to IT within 24 hours."),
    ("h2", "9. Code of conduct"),
    ("p", "Treat colleagues, clients and candidates with respect. Harassment of any kind is not tolerated."),
    ("p", "Complaints of sexual harassment go to the Internal Committee, which can be reached through HR. Complaints are kept confidential."),
    ("h2", "10. Changes to this handbook"),
    ("p", "HR may update this handbook. Changes are announced by email and take effect from the date in the announcement."),
]

JOB = [
    ("title", "Senior Backend Engineer"),
    ("p", "Northwind Labs, Bengaluru (hybrid, 2 days a week from home)"),
    ("h2", "About the role"),
    ("p", "You'll build and run the services behind our customer dashboards, and help two junior engineers grow."),
    ("h2", "Requirements"),
    ("ul", ["4+ years building backend services in Python",
            "Strong SQL and hands on experience with PostgreSQL",
            "Has designed and maintained REST APIs used by other teams",
            "Writes automated tests and has set up CI pipelines",
            "Has deployed and run services on a cloud platform such as AWS or GCP",
            "Clear written communication in English"]),
    ("h2", "What we offer"),
    ("ul", ["A small team that ships every week", "Hybrid working", "A yearly learning budget"]),
]

RESUMES = {
    "asha_verma.pdf": [
        ("title", "Asha Verma"), ("p", "Senior Software Engineer · Bengaluru · asha.verma@example.com"),
        ("h2", "Experience"),
        ("h3", "Kestrel Payments, Senior Software Engineer (2021 to present)"),
        ("ul", ["Built and maintained payment APIs in Python (Django and FastAPI) used by four internal teams.",
                "Designed the REST API for merchant refunds, now handling 2 million calls a day.",
                "Moved reporting from MySQL to PostgreSQL and tuned queries, cutting report time by half.",
                "Added pytest suites to every service and set up GitHub Actions CI for the team.",
                "Runs services on AWS (ECS, RDS, SQS) with Terraform."]),
        ("h3", "Brightline Logistics, Software Engineer (2019 to 2021)"),
        ("ul", ["Wrote Python services for shipment tracking.", "Wrote the team's API style guide and onboarding docs."]),
        ("h2", "Education"), ("p", "B.Tech in Computer Science, 2019"),
    ],
    "rohit_kulkarni.docx": [
        ("title", "Rohit Kulkarni"), ("p", "Frontend Developer · Pune · rohit.k@example.com"),
        ("h2", "Experience"),
        ("h3", "Brightside Media, Frontend Developer (2022 to present)"),
        ("ul", ["Built React dashboards for the ad sales team.",
                "Wrote small Node.js scripts to export campaign data to CSV.",
                "Added Jest tests for shared UI components."]),
        ("h2", "Skills"), ("p", "React, TypeScript, CSS, Figma, some Node.js"),
        ("h2", "Education"), ("p", "BCA, 2022"),
    ],
    "sneha_pillai.pdf": [
        ("title", "Sneha Pillai"), ("p", "Backend Engineer · Chennai · sneha.pillai@example.com"),
        ("h2", "Experience"),
        ("h3", "Orbit Insurance, Lead Backend Engineer (2018 to present)"),
        ("ul", ["Builds claims services in Java and Spring Boot on PostgreSQL.",
                "Owns the public REST API that partner insurers integrate with.",
                "Set up Jenkins CI and contract tests for all partner facing services.",
                "Deploys services to Google Cloud (GKE and Cloud SQL).",
                "Writes Python scripts for data fixes and reports."]),
        ("h3", "Infotrail, Software Engineer (2016 to 2018)"),
        ("ul", ["Java web services for an HR product."]),
        ("h2", "Education"), ("p", "M.Tech, 2016"),
    ],
    "imran_sheikh.docx": [
        ("title", "Imran Sheikh"), ("p", "Junior Python Developer · Hyderabad · imran.s@example.com"),
        ("h2", "Experience"),
        ("h3", "Tinyleaf Tech, Python Developer (2025 to present)"),
        ("ul", ["Builds internal tools in Python with Django and PostgreSQL.",
                "Added REST endpoints to an existing inventory app.",
                "Writes unit tests with pytest for the features I build."]),
        ("h3", "Internship, Tinyleaf Tech (2024)"),
        ("ul", ["Fixed bugs in a Flask admin panel."]),
        ("h2", "Education"), ("p", "B.E. in Information Technology, 2024"),
    ],
    "kavita_rao.pdf": [
        ("title", "Kavita Rao"), ("p", "Data Engineer · Bengaluru · kavita.rao@example.com"),
        ("h2", "Experience"),
        ("h3", "Sunfield Retail, Data Engineer (2020 to present)"),
        ("ul", ["Builds data pipelines in Python and Airflow that load sales data into PostgreSQL and BigQuery.",
                "Writes complex SQL for finance and supply chain reports.",
                "Runs the pipelines on AWS with Docker and added data quality tests.",
                "Writes the weekly data notes that go to the leadership team."]),
        ("h2", "Education"), ("p", "B.Sc in Statistics, 2019"),
    ],
}

if __name__ == "__main__":
    (SEED / "resumes").mkdir(parents=True, exist_ok=True)
    pdf(SEED / "northwind_hr_policy.pdf", POLICY)
    pdf(SEED / "job_description_senior_backend_engineer.pdf", JOB)
    for name, blocks in RESUMES.items():
        (pdf if name.endswith(".pdf") else docx)(SEED / "resumes" / name, blocks)
    print("Seed documents written to", SEED)
