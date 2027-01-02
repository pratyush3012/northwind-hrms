# Northwind Labs HRMS portal

An HR portal for Northwind Labs, a fictional 40 person company: employees, attendance,
leave with the company's leave rules, a dashboard, and two AI features (a policy assistant
and resume screening).

Beyond the brief it also has the things people use an HR portal for every day: work from home
requests, a helpdesk for tickets and complaints, payslips, resignation with notice period,
birthdays and work anniversaries, announcements, an org chart, the reporting manager on every
profile, and an "Ask HR" chat that turns a plain message into the right form. Leave and WFH
are picked on a calendar that shows the balance and any rule problem as you tap.

It also has recruitment: a public career site, job portal intake (LinkedIn, Naukri, Indeed),
employee referrals, a candidate pipeline per job, and an AI shortlist that quotes the resume
for every requirement and never moves a candidate by itself.

HR can also drop in any resume for a fit and CTC check: whether the person suits Northwind, which of
its roles fit, and a CTC range worked out from what Northwind pays people in that role today.
People can upload a profile photo, make their own account, and get a short guided tour of each
page the first time they open it.

Built with Python, Flask and SQLite. No build step, no database server, no JavaScript framework.

## Run it (3 commands)

Needs Python 3.10 or newer.

```bash
git clone https://github.com/pratyush3012/northwind-hrms && cd northwind-hrms
python -m pip install -r requirements.txt
python run.py
```

Then open http://127.0.0.1:5000.

On macOS and Linux, use `python3` if `python` isn't found. On Windows, `py` works too
(`py -m pip install -r requirements.txt`, then `py run.py`).

The first start creates `instance/hrms.db` and loads the seed files from `data/seed/`.
The brief's attached seed files weren't received, so `data/seed/` holds a realistic made up set
(40 employees, 2027 holidays, a policy PDF, a job description and 5 resumes). See
`data/seed/README.md` for how to swap in other files.
Data stays in that file across refreshes and restarts. `python run.py --reset` deletes it
and loads the seed files again.

Run the tests with `python -m pytest`.

## Put it online (Render)

The repo has a `render.yaml`, so Render sets the service up by itself:

1. On Render, choose **New > Blueprint** and connect this GitHub repo.
2. Press **Apply**. It builds with `pip install -r requirements.txt` and starts with gunicorn.
3. To turn AI on, open the service's **Environment** tab and add `AI_PROVIDER` (for example `openai`)
   and `AI_API_KEY`. Save, and Render restarts the app with AI on. Any provider in the table below works.

On the free plan the disk isn't kept: the database is seeded again after each restart or
deploy, so demo data resets and uploaded photos and resumes go. The free service also sleeps
when idle, so the first visit after a while takes about a minute.

## Demo logins

Every seeded account uses the password `northwind123` (set `DEMO_PASSWORD` in `.env` to change it).
The login page lists one account for each role; click one to fill it in.

| Role | Email |
|---|---|
| HR admin | `ananya.rao@northwind.test` |
| Manager | `vikram.mehta@northwind.test` (manages the engineering team) |
| Employee | `priya.sharma@northwind.test` (reports to Vikram) |

These come from the seed employee file. If the seed file changes, the login page always shows the
right ones.

## Turning on the AI features

The app runs without any API key. The policy assistant and resume screening pages then say
clearly that AI is off, and everything else works.

Any AI provider works. Add two lines to the `.env` file in the project folder, then restart:

```
AI_PROVIDER=openai
AI_API_KEY=your-key-here
```

Or set just the provider's own key (for example `GEMINI_API_KEY=...`) and the app picks the
provider by itself. `AI_MODEL` changes the model.

| `AI_PROVIDER` | Key variable it also reads | Default model |
|---|---|---|
| `anthropic` | `ANTHROPIC_API_KEY` | `claude-opus-5-6` |
| `openai` | `OPENAI_API_KEY` | `gpt-4o-mini` |
| `gemini` | `GEMINI_API_KEY` or `GOOGLE_API_KEY` | `gemini-2.5-flash` |
| `groq` | `GROQ_API_KEY` | `openai/gpt-oss-120b` |
| `openrouter` | `OPENROUTER_API_KEY` | `openai/gpt-4o-mini` |
| `deepseek` | `DEEPSEEK_API_KEY` | `deepseek-chat` |
| `mistral` | `MISTRAL_API_KEY` | `mistral-small-latest` |
| `together` | `TOGETHER_API_KEY` | `meta-llama/Llama-3.3-70B-Instruct-Turbo` |
| `custom` | `AI_API_KEY` (optional), plus `AI_BASE_URL` | set `AI_MODEL` |

`custom` is any server with an OpenAI compatible API, such as Ollama
(`AI_BASE_URL=http://localhost:11434/v1`, `AI_MODEL=llama3.1`). If the model (the default or
the one in `AI_MODEL`) isn't on the account, for example because the provider renamed or retired it,
the app asks the provider which models the key can use, switches to the first good chat model it finds
(trying up to four) and remembers it for later calls. Setting a new `AI_MODEL` is tried first again.
If no model answers, the AI pages say so and `AI_MODEL` fixes it.

Anthropic goes through its official SDK with structured outputs. Every other provider goes
through the OpenAI compatible chat API in JSON mode. Either way the app checks each answer's
shape, and every quote the AI gives is checked against the source text before it is shown.

The repo ships a `.env` with every value empty. After you add your key, don't commit that change
(`git update-index --skip-worktree .env` makes git ignore it on your machine).

## What uses an LLM and what is plain rules

| Part | How |
|---|---|
| Login, roles, permissions | Plain code, checked on the server for every request |
| Employees, attendance, dashboard | Plain code |
| Leave balances and every leave rule | Plain code, in `hrms/leave_rules.py` |
| Reading the policy PDF and splitting it into sections | Plain code (`pypdf` and a heading pattern) |
| Answering a policy question | **LLM**, given only the policy's sections |
| Checking the policy answer's quote is really in the section | Plain code. If it isn't, the reply is "I don't know." |
| Pulling the requirement list out of the job description | Plain code (bullets under headings like "Requirements"). Only if there are none does the LLM list them, and the page says so |
| Judging each resume against each requirement | **LLM** |
| Checking each supporting quote is really in the resume | Plain code. A quote that isn't found turns the verdict into "Not supported" |
| Work from home, helpdesk, payslips, resignation, wishes, announcements, org chart | Plain code |
| Ask HR: turning a plain message into a leave, WFH or ticket draft | **LLM**. It only fills the form. Nothing is sent until the person presses the form's own button, and the form runs every rule in plain code |
| Summarising a helpdesk ticket for HR (urgency and next step) | **LLM**, HR only, shown as AI written |
| Explaining a payslip in plain words | **LLM**. Plain code then flags any number in the explanation that isn't on the payslip |
| Recruitment: jobs, career site, portal intake, referrals, stages, who sees candidates | Plain code |
| Keyword match of a resume against a job | Plain code. A requirement counts when half its key words are in the resume. Shown as a rough filter |
| AI shortlist: judging each candidate against each requirement | **LLM**, same prompt and quote check as resume screening |
| Score and Shortlist / Maybe / Not a match suggestion | Plain code from the checked verdicts (partial counts half; 60% or more suggests Shortlist) |
| Moving a candidate to Shortlisted | A person. The AI only suggests; HR can accept all its picks with one click |
| Fit and CTC check: overall fit, which Northwind roles fit, level against our people in that role | **LLM**, picking only from Northwind's own job titles, with a resume quote for each role and strength |
| Checking those quotes and role names, and the CTC range | Plain code. A role not on the list, or without a real quote, is dropped. CTC = current median pay for that role x 85 to 95% (below our level), 95 to 108% (at), 105 to 120% (above) |
| Sign up, photos, guided tour | Plain code |

AI answers are cached in the database, so asking the same thing again doesn't call the LLM twice.

## How access works

- **HR admin**: everything. Adds, edits, deactivates and reactivates employees, assigns managers,
  marks anyone's attendance, approves anyone's leave (except their own), runs resume screening.
- **Manager**: their own data, plus their **direct reports**: view their records, mark their
  attendance, approve or reject their leave.
- **Employee**: only their own record, attendance and leave. They can change their own phone
  number and password.

Salary and birth date are shown only to HR and the person themselves, in pages and the API.

| Hiring | HR admin | Manager | Employee |
|---|---|---|---|
| Open, edit, close jobs | Yes | No | No |
| See candidates | All jobs | Only jobs where they are the hiring manager | No |
| Move candidates | Any stage | Shortlist, interview, turn down | No |
| Offer and hire | Yes | No | No |
| Run the AI shortlist | Yes | Reads the result | No |
| Refer a friend | Yes | Yes | Yes |
| Ask HR | Not shown: HR answers in the helpdesk | Yes | Yes |

The portal has a "Who sees what" page with the full table for every module.

Every page and API route loads the record and checks the rule on the server
(`hrms/permissions.py`). Asking for someone else's record by changing the URL or calling the
API directly returns 403, for example `GET /api/employees/5` as an employee who isn't number 5.

A deactivated employee can't log in, and a session they already had stops working on their
next request. Their records stay.

### Changing access (roles, grants, delegation)

On **Who sees what** (`/access`):

- **HR** switches permissions on or off for the Manager and Employee roles: seeing the team,
  approving requests, editing attendance, the attendance register, adjusting leave, the holiday
  list and seeing salaries. HR admins always have everything, so HR can't be locked out.
- **HR** can give one person an extra permission, or take one away, for their team or the whole
  company, with an optional end date.
- **A manager** can pass on (delegate) a permission they have, such as approvals, to someone in
  their team, for example while on holiday. It covers only the manager's own team and never more
  than the manager has. The manager or HR can take it back.
- **Hierarchy.** "Team" is the whole reporting line below someone, so a manager's manager can also
  see and approve for people two levels down.
- Every change is in the access change log with who made it and why. All of it is checked on the
  server (`hrms/access.py`, used by `hrms/permissions.py`), not just hidden in the menu.

## Leave rule decisions

The brief says to decide where a rule is unclear and write it down. These are the decisions.

**Leave year.** The calendar year, 1 January to 31 December. A request can't cross from one
year into the next; split it into two.

**Casual leave, "credited 1 per month".** One day lands on the 1st of each month. A leave can
use the credit that will have landed by the month it starts, so in January you can book a
3-day casual leave for March (3 credits by March). The app checks every month from the leave's
start to December so that no month is overspent. Example: with 2 days booked in March, June can
take at most 4 more (6 credited by June minus 2). The "free now" number on the balance card is how
much you could book starting this month.

**No carry forward.** Balances are worked out per calendar year from that year's requests, so
anything unused is gone on 1 January.

**Sick leave, "credited on 1 January".** All 8 days are available from 1 January (or from the
joining date for a new joiner).

**Mid year joiners.** Casual leave is credited from the joining month, and the joining month counts
in full (join on 10 July, get July's credit, 6 for the year). Sick leave is
8 x (months left including the joining month) / 12, rounded to the nearest whole day, halves
rounded up (10 July: 8 x 6/12 = 4; 15 February: 8 x 11/12 = 7.3, so 7). Leave can't start before
the joining date. Anyone who joined in an earlier year gets the full amount.

**Counting days.** Only weekdays that aren't on the holiday list count. A request made only of
weekends and holidays is refused with a message, since no leave is needed. Leave is in whole
days; half days exist only in attendance. The number of days is fixed when the request is made.

**Overlap.** A request can't overlap any pending or approved request of the same person, of
either leave type. Rejected and cancelled requests don't block anything.

**Pending reserves balance.** Pending and approved requests both count against the balance. When
a request is rejected or cancelled its days come back, because only pending and approved
requests are counted.

**Who can cancel.** The employee can cancel their own pending request, or their approved one
before it starts. After it has started, HR has to cancel it. Managers reject, they don't cancel.

**Who approves.** The person's manager, or any HR admin. Nobody approves their own request, so
an HR admin's leave goes to their manager or another HR admin.

**Past dates.** Allowed within the current year (sick leave is often entered after the fact).
A year before the current one is closed, so leave can't be applied there.

**Notice for casual leave.** Policy 2.2 asks for 3 working days' notice, so casual leave can start
on the 3rd working day after today at the earliest. Sick leave needs no notice. HR applying on
someone's behalf can skip it, for the case where the manager already agreed.

**Doctor's note.** Policy 3.2 asks for one when sick leave is more than 2 days in a row. The
request still goes in without it, because people are often unwell when they apply, but it is
marked "Doctor's note needed" until the person or HR attaches one (PDF, JPG or PNG, up to 2 MB).
Only the person, their manager and HR can open it.

**Holiday list per year.** HR adds and removes holidays for any year on the Holidays page. Until a
year's list is out, every weekday counts as a working day, and the leave calendar says so.

**Deactivation.** Pending requests are cancelled, so they don't sit in a manager's queue. Approved
and past requests stay as history. Someone who still has active direct reports can't be
deactivated until they're moved, and the last HR admin can't be deactivated or demoted.

## More leave types (beyond the brief)

The brief's two types, casual and sick, keep exactly the rules above. These were added because
Indian companies have them, and HR asked for them:

| Type | Rule |
|---|---|
| Maternity | 182 calendar days (26 weeks, Maternity Benefit Act), after 80 days of service, paid |
| Paternity | 5 working days a year, paid |
| Bereavement | Up to 3 working days at a time, 5 a year, paid |
| Marriage | 5 working days once while employed, after 3 months, paid |
| Optional holiday | 2 a year, only on dates in the optional holiday list (HR marks a holiday as optional) |
| Leave without pay (LWP) | No limit, unpaid, for emergencies: can be asked for the same day, full or half; cut from that month's payslip |
| Sabbatical | Up to 90 calendar days, once, after 3 years, unpaid, approved by HR only |

- **Half days.** Casual, sick and leave without pay can be taken as a first or second half of one day
  (0.5 of a day). Balances show halves.
- **HR adjustments.** On a person's profile HR can add days to or take days from any type with a
  balance, for the current year, with a reason. Casual days added count from that month. Every
  change is listed with who made it and why. Days can't be taken below what's free.
- **Optional holidays** are working days for everyone who doesn't book them.
- **Leave without pay and sabbatical** days in a month are added to absences on the payslip.

## Expenses and assets

- **Expense claims.** Categories with a limit each (Travel ₹10,000, Food while travelling ₹1,500,
  Client meeting ₹5,000, Internet and phone ₹1,000, Training and books ₹5,000, Office supplies
  ₹3,000, Other ₹2,000). Claim within 60 days; a receipt is needed over ₹500. The manager (or
  anyone with approval access over the person) approves; above the limit, HR decides. HR marks it
  paid, and it shows on that month's payslip as a reimbursement, not taxed.
- **Assets.** HR keeps the list (laptops, monitors, phones, ID cards and more), each with a tag like
  NW-LAP-012. HR gives an item to someone, takes it back to stock, sends it to repair or retires it
  (with a reason). Every move is in the item's history. Everyone sees what they have; a profile
  shows the person's items.

## Joining and exit

- **Checklists.** Adding an employee starts a joining list (welcome mail, laptop and ID card, accounts,
  offer letter, buddy, documents, payroll, 30 day goals and check in), with due dates counted from the
  joining day. An accepted resignation starts the exit list (handover, exit interview, expense claims,
  assets back, access removed, letters, full and final), counted from the last working day. HR can also
  start an exit list without a resignation. HR ticks HR and IT steps, the manager ticks manager steps,
  and the person ticks their own. The asset step can't be ticked while anything is still assigned, and
  the letters step waits for every other exit step.
- **Documents.** Employees upload ID proof, PAN, bank proof, degree and the rest (PDF, JPG or PNG up to
  3 MB). HR checks each one or sends it back with a note. Only HR and the person can open a file.
- **Letters.** Anyone can make their own employment letter and salary certificate. HR issues experience
  and relieving letters on or after the last working day; relieving also waits for the exit checklist.
  Each letter gets a reference number and keeps a copy of the facts it was made from, and opens as a
  printable page (print or save as PDF).

## Changing leave and holidays for some people

- **Leave bucket.** On a profile HR picks **+ Add** or **− Take away**, the leave type, the days and a reason.
  Every change is listed with who made it; **Undo** (with a reason) removes an earlier change from the
  balance but keeps it in the history, struck through. Undoing days that were already used is refused.
- **Holidays for some people.** On the Holidays page HR picks a date and either makes it a **working day**
  for chosen people (call a team in on Diwali, or take an optional holiday away) or a **day off** for them
  (a local festival for one office). "Who" can be picked people, a whole team under a manager, a
  department or everyone, with a reason. People on leave that day are left out and named. Each change
  can be undone for one person or for everyone in it. Leave counting, attendance, work from home, comp
  off and payslips all use the person's own calendar, and the attendance sheet on a holiday lists only
  the people called in.

## Goals, reviews and reports

- **Review cycles.** HR opens a cycle (period, self review date, manager review date). Each person keeps
  goals with weights that add up to at most 100 and a progress slider; their manager can add goals too.
  The goal score is the weighted progress.
- **Review order.** Self review first (editable until the manager writes theirs), then the manager (or
  anyone with approval access over the person) rates 1 to 5 with a note. The manager can go ahead without
  a self review once its due date has passed. HR sets the final rating and must write a note when it
  differs from the manager's. Nobody reviews themselves as the manager, and HR's own final rating comes
  from someone else in HR. A cycle closes only when everyone has a final rating.
- **Reports (HR).** Headcount by department with 12 months of joiners, leavers and attrition; leave days
  by department and type; attendance by department for a month; expenses by category and department;
  review ratings. Every report downloads as CSV from the same numbers.

## When the AI key stops working

If a call fails because the key is wrong, expired or revoked, AI switches itself off and stays off until
the key changes. If the account is out of credit or quota it pauses for an hour, and for a rate limit two
minutes. While off, every AI page shows a plain note and the rest of the portal carries on; HR sees a
"Try AI again" button. The state is kept in a small file (a hash of the key, never the key itself).

## Security

- **No secrets in the repo.** `.env` holds only empty placeholders and demo settings; a test fails if a
  key, secret or token ever gets a value there or a key pattern shows up in the code. `SECRET_KEY`
  comes from the host (Render generates it), or a random one is made in `instance/` (git ignored).
- **Every record is checked on the server.** Routes call the service layer, which checks role,
  reporting line and grants before reading or changing anything. A test signs in as a plain employee
  and tries every address that carries someone else's id (profile, attendance, payslip, leave,
  receipts, documents, letters, assets, tickets, the JSON API): all refused, nothing changed.
- **Sessions.** HttpOnly, SameSite=Lax, Secure over HTTPS, a fresh session on every login, and an
  8 hour idle timeout. Signed in pages are sent with `Cache-Control: no-store`.
- **CSRF.** Every form, the login form included, carries a per session token; the JSON API only
  accepts JSON bodies, which another site's form can't send.
- **Limits.** 5 wrong passwords lock an account for 15 minutes (30 per network), sign ups and public
  job applications are capped per network, and AI calls are capped at 40 an hour per person.
- **Headers.** A Content Security Policy with a fresh nonce per page (no outside scripts, no inline
  handlers, no framing), nosniff, X-Frame-Options DENY, a strict referrer policy, no camera, mic or
  location, and HSTS over HTTPS.
- **Uploads.** Type and size are checked, and the file's first bytes must match its type, so a web
  page can't be uploaded as a "PDF". Files are stored under random names and only served to people
  allowed to see them.
- **Passwords** are hashed with Werkzeug (scrypt), at least 8 characters. Error pages never show a
  stack trace. SQL always uses parameters; templates escape everything.
- **AI can't widen access.** The AI only returns text and suggestions; anything it proposes runs
  through the same permission checks as a click, as the person who is signed in.

## Little moments

Sending a request plays a paper plane, an approval a 3D coin with a tick, birthday wishes a gift box,
and a finished goal a star. Your own request being approved shows the coin the next time you open the
portal. Each lasts about 2 seconds, never blocks a click, and is off when the device asks for reduced
motion.

## Tara, the portal helper

Tara is an original little character who lives on every signed in page. On a phone she waits in the
bottom corner; on a bigger screen she wanders along the bottom of the page and plays with something for
the season or festival (snowballs in winter, gulal on Holi, sparklers on Diwali, kites on Sankranti,
petals in spring, rain in the monsoon and more, picked from the holiday list and the month). She stops
when your pointer is on her, keeps away from fields you're typing in, and stays still when the device
asks for reduced motion.

Click her to chat. She answers from the HR handbook and `data/seed/northwind_workplace_guide.md`
(POSH, the portal's terms of use, privacy, how to do things), always with the exact line she used; an
answer that quotes something not in the documents is not shown. She can also do everyday things:
apply for leave or work from home, clock in or out, show the leave balance, raise a helpdesk ticket,
open a page, and for people with approval access, list and decide leave requests.

What keeps her safe: the actions she can offer are cut down to the person's role and grants before
the AI sees them; asking for more access is refused in plain code; nothing changes until the person
presses Confirm, and then it runs through the same service functions and permission checks as the
normal pages, as the signed in person. With AI off she still answers (keyword search of the same
documents) and understands simple phrases like "leave tomorrow" or "clock in".

## Other decisions

- **Attendance.** HR can mark or edit anyone, managers their direct reports, for any past or current
  working day, with clock in and out times. An edit from the day page needs a reason. Employees clock
  in and out for today only. Weekends, holidays, future dates, dates before joining and days on
  approved leave or comp off can't be marked, and say why.
- **Change log.** Every change to a day (clock, edit, approved fix, HR clear) is written to
  `attendance_log` with the old and new value, who did it and why. The month page shows it.
- **Shifts and late marks.** Three shifts: General 09:30 to 18:30 (default), Early 07:00 to 16:00,
  Late 13:00 to 22:00. HR sets a person's shift on their profile. Clocking in more than 15 minutes
  after the start is a late mark. Under 4.5 hours between in and out is a half day. Time past the
  shift length is shown as overtime.
- **Regularisation (fix a day).** An employee can ask to fix a working day from the last 30 days,
  up to 5 a month, with what it should show, the times and a reason. Their manager or HR approves or
  rejects (a rejection needs a note). Approval updates the day and logs who approved it.
- **Comp off.** Working on a weekend or company holiday can earn a comp off (manager approves). It
  must be used within 60 days on a working day, which the manager also approves.
- **Attendance register.** HR and managers see a monthly grid (P, HD, A, L, CO, WO, H) for their
  people with totals, late marks and hours, and can download it as CSV.
- **Demo activity.** On first start the app adds the last few weeks of made up attendance (clock
  times, a few late, half days, absences and missed punches), a few pending fix requests and comp
  offs, relative to today. `HRMS_DEMO_ACTIVITY=0` turns this off.
- **Managers.** A manager is someone with the manager (or HR admin) role. Assigning someone as a
  manager needs them to have that role, and reporting loops are refused. Managers see only direct
  reports, not their reports' reports.
- **Dashboard.** HR sees company numbers. A manager sees their team's. Everyone sees their own
  balances. "Today" uses the Asia/Kolkata time zone (`HRMS_TIMEZONE`).
- **Seed data.** If the employee file has no role column, people who have reports become managers
  and the head of HR becomes the HR admin. Joining dates in several common formats are accepted.
  What the loader did is stored in the database (`meta` table, key `seeded`).
- **Passwords.** Seeded accounts share the demo password, hashed with Werkzeug. This is for a demo;
  a real rollout would send each person a "set your password" link.
- **Half day work from home.** A first or second half counts as half a day of the 2 a week.
- **Work from home.** Policy section 5: up to 2 days a week (Monday to Sunday), approved by the
  manager. Weekends, holidays, days with leave and duplicate days are refused. New joiners work
  from the office for their first 30 days. A day can be asked for up to a week after it.
- **Recruitment.** A job has an optional hiring manager (a manager or HR admin). Applications come
  from the public career site (no login, with a hidden field that catches bots), job portals
  through `POST /api/intake/<portal>` with the `X-Intake-Token` header (switched off until
  `INTAKE_TOKEN` is set), employee referrals, or HR adding one by hand. One application per email
  per job, and a current employee's email is refused. Resumes are PDF, Word or text, up to 2 MB,
  stored outside the repo in `instance/resumes`. A closed job stops taking applications.
- **Sign up.** Anyone can make an account on the login page. It always starts as an Employee
  reporting to the HR admin, whatever the form sends; HR can change the role and manager. Only
  existing departments can be picked.
- **Profile photo.** JPG or PNG up to 2 MB, checked by the file's first bytes, not its name. Stored
  in `instance/photos`, shown only to logged in people. You change your own; HR can change anyone's.
- **Guided tour.** Each page has a short tour that highlights its main parts. The three demo
  accounts are shared by everyone trying the app, so their tour is remembered per browser: every
  new device sees it once. An account someone made for themselves remembers it on the server, so it
  shows once however many devices they log in from. The compass button replays it any time.
- **Helpdesk.** A ticket is seen only by the person who raised it and HR, not by their manager,
  so people can raise a complaint about their team. Harassment tickets are always confidential.
  Only HR changes a ticket's status; a resolved ticket takes no new messages from the employee.
- **Payslips.** The salaries are made up (an Annual CTC column in the seed file). Gross is CTC/12:
  basic 50%, HRA 20%, the rest special allowance. PF is 12% of basic capped at 1,800, professional
  tax 200, and income tax is a simple new regime estimate. Absent days (and half of half days)
  are loss of pay. Only finished months since joining, at most 12. Only the person and HR can
  see a payslip. "Download PDF" uses the browser's print to PDF.
- **Resignation.** Notice is 60 days, or 15 days while still inside the first 3 months
  (policy section 6). One open resignation at a time. The manager or HR accepts or rejects it;
  nobody decides their own. The person can withdraw it until it's decided.
- **Birthdays and anniversaries.** The dashboard shows the next 7 days. Wishes can be sent only
  to someone who has one that week, once per person per day, and the person sees who wished them.
- **Announcements.** Only HR posts or removes them.
- **The JSON API** (`/api/...`) uses the same functions and checks as the pages. Bodies must be
  JSON, which also stops cross site form posts; the HTML forms use a CSRF token.

## Project layout

```
run.py                 start the server
hrms/leave_rules.py    every leave rule, in one place
hrms/permissions.py    who may do what
hrms/employees.py      employee records
hrms/attendance.py     attendance and the monthly view
hrms/leave.py          apply, approve, reject, cancel
hrms/dashboard.py      dashboard numbers
hrms/workplace.py      work from home, helpdesk, resignation, announcements, wishes, org chart
hrms/payroll.py        payslips
hrms/recruitment.py    jobs, applications, candidate stages, keyword match
hrms/holidays.py       holiday list per year
hrms/seed.py           loads data/seed/
hrms/ai/llm.py         the only code that calls the LLM
hrms/ai/policy.py      policy assistant
hrms/ai/screening.py   resume screening
hrms/ai/helpdesk.py    Ask HR drafts, ticket summaries, payslip explanations
hrms/ai/shortlist.py   AI shortlist for a job's candidates
hrms/ai/talent.py      fit and CTC check for any resume
hrms/accounts.py       sign up, profile photos, tour progress
hrms/static/tour.js    the guided tour
hrms/pages_hiring.py   career site and hiring pages
hrms/api.py            JSON API
hrms/pages.py          HTML pages
hrms/pages_more.py     HTML pages for the extras
tests/                 pytest tests (leave rules, access, AI checks, page flows, extras)
data/seed/             the supplied seed files
```

## API quick reference

```
POST /api/login                       {"email": "...", "password": "..."}
GET  /api/me
GET  /api/dashboard
GET  /api/employees?q=&status=active|inactive|all
GET  /api/employees/<id>
POST /api/employees                   (HR)
PATCH /api/employees/<id>
POST /api/employees/<id>/deactivate   (HR)
GET  /api/employees/<id>/attendance?month=2027-03
POST /api/attendance                  {"employee_id": 3, "date": "2027-03-10", "status": "present|absent|half_day"}
GET  /api/employees/<id>/leave-balance
GET  /api/leave?scope=mine|team|employee&status=
POST /api/leave                       {"leave_type": "casual|sick", "start_date": "...", "end_date": "...", "reason": "..."}
POST /api/leave/<id>/approve | reject | cancel
POST /api/assistant/ask               {"question": "..."}
POST /api/screening/run               (HR)
GET  /api/jobs?status=open|closed
GET  /api/jobs/<id>/applicants        (HR, or the job's hiring manager)
POST /api/intake/<linkedin|naukri|indeed|other>   header X-Intake-Token, no login
GET  /api/holidays?year=2028
POST /api/tour/seen                   {"pages": ["pages.dashboard"]}
```

A job portal sends an application like this:

```
curl -X POST http://localhost:5000/api/intake/naukri \
  -H "Content-Type: application/json" -H "X-Intake-Token: $INTAKE_TOKEN" \
  -d '{"job_id": 1, "name": "Kabir Sen", "email": "kabir@example.com", "resume_text": "..."}'
```

Send `resume_base64` and `resume_filename` in place of `resume_text` to attach a file.

Errors come back as `{"error": "...", "field": "..."}` with status 400, 401, 403, 404 or 503
(AI switched off).
