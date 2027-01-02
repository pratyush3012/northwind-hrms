"""What Sonu can look up for the signed in person, straight from the portal's data.

Every function checks the person's access first and only counts people in their reach, the same way
the pages do. Each returns (english, hinglish) text plus a few facts the AI may use.
"""
from datetime import date, timedelta

from . import access, employees, leave, workplace
from .leave_rules import LABELS, holiday_dates, is_weekend
from .permissions import ROLE_LABELS, is_hr

HI_WORDS = {"hai", "kya", "kitne", "kitni", "kitna", "mera", "meri", "mere", "mujhe", "kaun", "kon", "aaj", "kal", "kar", "karo",
            "krdo", "kr", "tu", "tum", "hu", "hoon", "kaise", "kaisi", "bata", "batao", "btao", "nahi", "nhi", "ki", "dikhao",
            "ke", "ko", "se", "pe", "chutti", "chhutti", "sakti", "skti", "sakta", "log", "bande", "aur", "hain", "wala", "koi",
            "hafte", "kab", "bachi", "chahiye", "chaiye", "lagao", "kaam", "kyu", "kyun", "tha", "thi", "apna", "apni", "parso"}


def hinglish(msg: str) -> bool:
    from .sonu_voice import hinglish as hi
    words = set(msg.lower().replace("?", " ").replace(",", " ").split())
    return hi(msg) or len(words & HI_WORDS) >= 1


def _names(rows, n=6):
    rows = list(rows)
    if not rows:
        return ""
    shown = ", ".join(r["name"] for r in rows[:n])
    return shown + (f" and {len(rows) - n} more" if len(rows) > n else "")


def _scope(conn, user, perm="view_team"):
    """People the user may see for this: None means everyone (HR)."""
    return access.reach(conn, user, perm)


def _people(conn, user, perm="view_team"):
    r = _scope(conn, user, perm)
    rows = conn.execute("SELECT id, name, department, manager_id, join_date FROM employees WHERE is_active = 1 ORDER BY name").fetchall()
    return [p for p in rows if r is None or p["id"] in r]


# ----------------------------------------------------------------- who am I and what can I do

def whoami(conn, user, today):
    emp = employees.get(conn, user["id"])
    mgr = employees.get(conn, emp["manager_id"]) if emp["manager_id"] else None
    role = ROLE_LABELS.get(emp["role"], emp["role"])
    reports = conn.execute("SELECT COUNT(*) FROM employees WHERE manager_id = ? AND is_active = 1", (emp["id"],)).fetchone()[0]
    en = (f"You're signed in as {emp['name']} ({role}), {emp['designation'] or 'team member'}"
          + (f" in {emp['department']}" if emp["department"] else "") + ". "
          + (f"You report to {mgr['name']}. " if mgr else "You don't report to anyone in the portal. ")
          + (f"{reports} people report to you directly." if reports else ""))
    hi = (f"Aap {emp['name']} ki id se logged in ho, role {role}, {emp['designation'] or 'team member'}"
          + (f", {emp['department']} team" if emp["department"] else "") + ". "
          + (f"Aapke manager {mgr['name']} hain. " if mgr else "")
          + (f"{reports} log seedha aapko report karte hain." if reports else ""))
    return en.strip(), hi.strip()


def capabilities(conn, user, today):
    role = ROLE_LABELS.get(user["role"], user["role"])
    mine = access.my_access(conn, user)["rows"]
    can = [r for r in mine if r["has"]]
    do = [("apply for leave, full or half day", "leave apply karna, poora ya half day"),
          ("ask to work from home", "work from home ki request"),
          ("clock you in or out", "clock in ya clock out"),
          ("show your leave balance, requests and latest payslip", "aapka leave balance, requests aur latest payslip batana"),
          ("tell you your manager, team and upcoming holidays", "aapke manager, team aur agli chhuttiyan batana"),
          ("answer HR policy, POSH, privacy and portal rules questions", "HR policy, POSH, privacy aur portal ke rules ke sawaal")]
    look = []
    if access.has(conn, user, "approve_requests"):
        do.append(("show what's waiting for your approval, and approve or reject leave once you confirm",
                   "aapke pending approvals dikhana, aur aapke confirm karne pe leave approve ya reject karna"))
    if is_hr(user) or access.has(conn, user, "view_team"):
        where = ("across the company", "poori company ka") if is_hr(user) else ("in your team", "aapki team ka")
        look.append((f"who is present, absent, on leave or working from home today {where[0]}",
                     f"aaj {where[1]} kaun present, absent, leave pe ya WFH pe hai"))
        look.append(("who is on leave this week", "is hafte kaun leave pe hai"))
    if is_hr(user):
        look += [("headcount by department and new joiners", "department ke hisaab se headcount aur naye joiners"),
                 ("open helpdesk tickets, documents to check, expense claims and open jobs",
                  "open tickets, check karne wale documents, expense claims aur open jobs")]
    else:
        do.append(("raise a helpdesk ticket to HR", "HR ko helpdesk ticket bhejna"))
    look.append(("birthdays and work anniversaries this week", "is hafte ke birthdays aur work anniversaries"))
    if is_hr(user):
        perms_en, perms_hi = "as HR admin you have every permission, for everyone", "HR admin hone se aapke paas sab permissions hain, sabke liye"
    else:
        perms_en = "; ".join(f"{r['desc'].lower()} ({r['scope'].lower()})" for r in can) or "your own records only"
        perms_hi = perms_en if can else "sirf aapke apne records"
    en = (f"You're signed in as {user['name']} ({role}). Here's what I can do for you:\n- " + "\n- ".join(a for a, _ in do)
          + ("\n\nI can also tell you:\n- " + "\n- ".join(a for a, _ in look))
          + f"\n\nYour access: {perms_en}. I can't change anyone's access; HR does that.")
    hi = (f"Aap {user['name']} ki id se ho ({role}). Main aapke liye ye kar sakta hoon:\n- " + "\n- ".join(b for _, b in do)
          + ("\n\nYe bhi bata sakta hoon:\n- " + "\n- ".join(b for _, b in look))
          + f"\n\nAapka access: {perms_hi}. Access badalna mere haath me nahi, wo HR karta hai.")
    return en, hi


# ----------------------------------------------------------------- attendance today

def _last_working_day(conn, today):
    hol = holiday_dates(conn)
    d = today
    for _ in range(10):
        if not is_weekend(d) and d not in hol:
            return d
        d -= timedelta(days=1)
    return today


def attendance_today(conn, user, today):
    if not (is_hr(user) or access.has(conn, user, "view_team")):
        return ("You can see your own attendance on the Attendance page; team numbers are for managers and HR.",
                "Aap apni attendance Attendance page pe dekh sakte ho; poori team ke numbers managers aur HR ke liye hain.")
    hol = holiday_dates(conn)
    note_en = note_hi = ""
    day = today
    if is_weekend(today) or today in hol:
        why = hol.get(today) or today.strftime("%A")
        day = _last_working_day(conn, today - timedelta(days=1))
        note_en = f"Today is {why}, so no attendance today. On {day.strftime('%A %d %b')}: "
        note_hi = f"Aaj {why} hai, to aaj attendance nahi hai. {day.strftime('%A %d %b')} ko: "
    people = [p for p in _people(conn, user) if p["join_date"] <= day.isoformat() and p["id"] != user["id"]]
    ids = {p["id"] for p in people}
    marks = {r["employee_id"]: r["status"] for r in conn.execute("SELECT employee_id, status FROM attendance WHERE date = ?", (day.isoformat(),))
             if r["employee_id"] in ids}
    on_leave = {r["employee_id"] for r in conn.execute(
        "SELECT employee_id FROM leave_requests WHERE status = 'approved' AND start_date <= ? AND end_date >= ?",
        (day.isoformat(), day.isoformat())) if r["employee_id"] in ids}
    wfh = {r["employee_id"] for r in conn.execute("SELECT employee_id FROM wfh_requests WHERE status = 'approved' AND date = ?",
                                                   (day.isoformat(),)) if r["employee_id"] in ids}
    present = [p for p in people if marks.get(p["id"]) == "present"]
    half = [p for p in people if marks.get(p["id"]) == "half_day"]
    absent = [p for p in people if marks.get(p["id"]) == "absent"]
    leave_p = [p for p in people if p["id"] in on_leave]
    unmarked = [p for p in people if p["id"] not in marks and p["id"] not in on_leave]
    scope = "company" if is_hr(user) else "team"
    en = (note_en + f"{len(present)} of {len(people)} people in the {scope} were present"
          + (f", {len(half)} half day" if half else "") + (f", {len(absent)} absent ({_names(absent)})" if absent else "")
          + (f", {len(leave_p)} on leave ({_names(leave_p)})" if leave_p else "")
          + (f", {len(wfh)} working from home" if wfh else "")
          + (f", and {len(unmarked)} not marked yet" if unmarked else "") + ".")
    hi = (note_hi + f"{scope == 'company' and 'Company' or 'Team'} ke {len(people)} me se {len(present)} log present the"
          + (f", {len(half)} half day" if half else "") + (f", {len(absent)} absent ({_names(absent)})" if absent else "")
          + (f", {len(leave_p)} leave pe ({_names(leave_p)})" if leave_p else "")
          + (f", {len(wfh)} work from home" if wfh else "")
          + (f", aur {len(unmarked)} ki attendance abhi mark nahi hui" if unmarked else "") + ".")
    return en, hi


def on_leave_week(conn, user, today):
    if not (is_hr(user) or access.has(conn, user, "view_team")):
        return ("I can only show your own leave. Ask me for your leave balance or requests.",
                "Main sirf aapki apni leave dikha sakta hoon. Balance ya requests pooch lo.")
    end = today + timedelta(days=6)
    ids = {p["id"] for p in _people(conn, user)}
    rows = conn.execute(
        "SELECT r.*, e.name FROM leave_requests r JOIN employees e ON e.id = r.employee_id WHERE r.status = 'approved' "
        "AND r.start_date <= ? AND r.end_date >= ? ORDER BY r.start_date", (end.isoformat(), today.isoformat())).fetchall()
    rows = [r for r in rows if r["employee_id"] in ids]
    if not rows:
        who = ("in the company", "company me") if is_hr(user) else ("in your team", "aapki team me")
        return f"Nobody {who[0]} is on leave in the next 7 days.", f"Agle 7 din me {who[1]} koi leave pe nahi hai."
    items = "; ".join(f"{r['name']} ({LABELS.get(r['leave_type'], r['leave_type'])}, {r['start_date']}"
                      + ("" if r["end_date"] == r["start_date"] else f" to {r['end_date']}") + ")" for r in rows[:10])
    return f"On leave in the next 7 days: {items}.", f"Agle 7 din me leave pe: {items}."


# ----------------------------------------------------------------- my things

def balance(conn, user, today):
    b = leave.balances(conn, user, user["id"], today)
    pend = conn.execute("SELECT COUNT(*) FROM leave_requests WHERE employee_id = ? AND status = 'pending'", (user["id"],)).fetchone()[0]
    parts = [f"{LABELS.get(t, t)} {v['available']:g} free (of {v['entitlement']:g} this year)" for t, v in b.items()]
    en = "Your leave right now: " + ", ".join(parts) + "." + (f" {pend} request(s) are waiting for approval." if pend else "")
    hi = "Aapki leave abhi: " + ", ".join(parts) + "." + (f" {pend} request approval ke liye pending hai." if pend else "")
    return en, hi


def my_requests(conn, user, today):
    rows = conn.execute("SELECT * FROM leave_requests WHERE employee_id = ? ORDER BY id DESC LIMIT 5", (user["id"],)).fetchall()
    if not rows:
        return "You haven't applied for any leave yet.", "Aapne abhi tak koi leave apply nahi ki."
    items = "; ".join(f"{LABELS.get(r['leave_type'], r['leave_type'])} {r['start_date']}"
                      + ("" if r["end_date"] == r["start_date"] else f" to {r['end_date']}") + f": {r['status']}" for r in rows)
    return f"Your latest leave requests: {items}.", f"Aapki latest leave requests: {items}."


def manager(conn, user, today):
    emp = employees.get(conn, user["id"])
    if not emp["manager_id"]:
        return "You don't have a manager set in the portal.", "Portal me aapka koi manager set nahi hai."
    m = employees.get(conn, emp["manager_id"])
    return (f"Your manager is {m['name']}, {m['designation'] or ''} ({m['email']}).",
            f"Aapke manager {m['name']} hain, {m['designation'] or ''} ({m['email']}).")


def team(conn, user, today):
    rows = conn.execute("SELECT name, designation, join_date FROM employees WHERE manager_id = ? AND is_active = 1 ORDER BY name", (user["id"],)).fetchall()
    if rows:
        now = [r for r in rows if r["join_date"] <= today.isoformat()]
        soon = [r for r in rows if r["join_date"] > today.isoformat()]
        extra_en = f" {_names(soon)} joins on {soon[0]['join_date']}." if len(soon) == 1 else (f" {len(soon)} more are joining soon." if soon else "")
        extra_hi = f" {_names(soon)} {soon[0]['join_date']} ko join karenge." if len(soon) == 1 else (f" {len(soon)} log jald join karenge." if soon else "")
        return (f"{len(now)} people report to you: {_names(now, 12)}.{extra_en}", f"{len(now)} log aapko report karte hain: {_names(now, 12)}.{extra_hi}")
    emp = employees.get(conn, user["id"])
    if emp["manager_id"]:
        mates = conn.execute("SELECT name FROM employees WHERE manager_id = ? AND is_active = 1 AND id != ? AND join_date <= ? ORDER BY name",
                             (emp["manager_id"], emp["id"], today.isoformat())).fetchall()
        return (f"You work with {len(mates)} people under the same manager: {_names(mates, 12)}.",
                f"Aap {len(mates)} logon ke saath same manager ke under ho: {_names(mates, 12)}.")
    return "Nobody reports to you.", "Aapko koi report nahi karta."


def holidays_next(conn, user, today):
    hol = sorted((d, n) for d, n in holiday_dates(conn, user["id"]).items() if d >= today)[:3]
    opt = conn.execute("SELECT date, name FROM holidays WHERE optional = 1 AND date >= ? ORDER BY date LIMIT 2", (today.isoformat(),)).fetchall()
    if not hol:
        return "No more holidays are on the list yet.", "Abhi list me aage koi holiday nahi hai."
    items = ", ".join(f"{n} on {d.strftime('%a %d %b')}" for d, n in hol)
    o = ", ".join(f"{r['name']} ({r['date']})" for r in opt)
    return (f"Next holidays: {items}." + (f" Optional: {o}." if o else ""),
            f"Agli chhuttiyan: {items}." + (f" Optional: {o}." if o else ""))


def celebrations(conn, user, today):
    c = workplace.celebrations(conn, today)
    b = ", ".join(f"{x['name']} ({'today' if x['is_today'] else x['date']})" for x in c["birthdays"][:6])
    a = ", ".join(f"{x['name']}, {x['years']} years ({'today' if x['is_today'] else x['date']})" for x in c["anniversaries"][:6])
    if not b and not a:
        return "No birthdays or work anniversaries this week.", "Is hafte koi birthday ya anniversary nahi hai."
    return ((f"Birthdays this week: {b}. " if b else "") + (f"Work anniversaries: {a}." if a else ""),
            (f"Is hafte birthdays: {b}. " if b else "") + (f"Work anniversaries: {a}." if a else ""))


def pending(conn, user, today):
    if not access.has(conn, user, "approve_requests"):
        return "You don't approve anyone's requests, so nothing waits on you.", "Aap kisi ki requests approve nahi karte, to aapke paas kuch pending nahi hai."
    rows = leave.list_for(conn, user, "team", "pending")
    wfh = workplace.wfh_list(conn, user, "team", "pending") if hasattr(workplace, "wfh_list") else []
    if not rows and not wfh:
        return "Nothing is waiting for your approval. Nice!", "Aapke paas koi approval pending nahi hai."
    items = "; ".join(f"#{r['id']} {r['employee_name']} {LABELS.get(r['leave_type'], r['leave_type'])} {r['start_date']}"
                      + ("" if r["end_date"] == r["start_date"] else f" to {r['end_date']}") for r in rows[:8])
    en = f"{len(rows)} leave request(s) waiting" + (f": {items}" if items else "") + (f". Also {len(wfh)} work from home request(s)." if wfh else ".")
    hi = f"{len(rows)} leave request pending" + (f": {items}" if items else "") + (f". Aur {len(wfh)} WFH request." if wfh else ".")
    tail = " Say \"approve #id\" and I'll set it up for you to confirm."
    return en + tail, hi + " \"approve #id\" likho, main confirm ke liye tayyar kar dunga."


def headcount(conn, user, today):
    if not (is_hr(user) or access.has(conn, user, "view_team")):
        return ("Company numbers are for HR. I can tell you about your own team and records.",
                "Company ke numbers HR ke liye hain. Main aapki team aur records ke baare me bata sakta hoon.")
    people = _people(conn, user)
    people = [p for p in people if p["join_date"] <= today.isoformat()]
    depts = {}
    for p in people:
        depts[p["department"] or "Unassigned"] = depts.get(p["department"] or "Unassigned", 0) + 1
    by = ", ".join(f"{d} {n}" for d, n in sorted(depts.items(), key=lambda x: -x[1]))
    joining = conn.execute("SELECT COUNT(*) FROM employees WHERE is_active = 1 AND join_date > ?", (today.isoformat(),)).fetchone()[0] if is_hr(user) else 0
    if is_hr(user):
        return (f"{len(people)} people in the company: {by}." + (f" {joining} more are joining soon." if joining else ""),
                f"Company me {len(people)} log hain: {by}." + (f" {joining} log jald join karenge." if joining else ""))
    return (f"Company wide numbers are for HR. Your team has {len(people)} people: {by}.",
            f"Poori company ke numbers HR ke liye hain. Aapki team me {len(people)} log hain: {by}.")


def hr_queue(conn, user, today):
    if not is_hr(user):
        return None
    t = conn.execute("SELECT COUNT(*) FROM tickets WHERE status = 'open'").fetchone()[0]
    d = conn.execute("SELECT COUNT(*) FROM employee_documents WHERE status = 'submitted'").fetchone()[0]
    e = conn.execute("SELECT COUNT(*) FROM expense_claims WHERE status IN ('pending', 'approved')").fetchone()[0]
    j = conn.execute("SELECT COUNT(*) FROM jobs WHERE status = 'open'").fetchone()[0]
    return (f"For HR right now: {t} open helpdesk tickets, {d} documents to check, {e} expense claims to approve or pay, {j} open jobs.",
            f"HR ke liye abhi: {t} open tickets, {d} documents check karne hain, {e} expense claims, {j} open jobs.")


def payslip_last(conn, user, today):
    from . import payroll
    try:
        months = payroll.months_for(conn, user, user["id"], today)
        if not months:
            return "No payslip yet.", "Abhi koi payslip nahi hai."
        m = months[0]
        p = payroll.payslip(conn, user, user["id"], m["year"], m["month"], today)
    except Exception:  # noqa: BLE001
        return "I couldn't find your payslip. It's on the Payslips page.", "Payslip nahi mili. Payslips page pe dekh lo."
    return (f"Your {p['month_name']} {p['year']} payslip: net pay ₹{p['net']:,}, gross ₹{p['gross']:,}.",
            f"Aapki {p['month_name']} {p['year']} payslip: net ₹{p['net']:,}, gross ₹{p['gross']:,}.")


def hello(conn, user, today):
    from .sonu_voice import HELLO, pick
    first = user["name"].split(" ")[0]
    return pick(HELLO, False, first=first), pick(HELLO, True, first=first)


def thanks(conn, user, today):
    from .sonu_voice import THANKS, pick
    return pick(THANKS, False), pick(THANKS, True)


def not_approver(conn, user, today):
    if access.has(conn, user, "approve_requests"):
        return None
    return ("You don't approve anyone's requests, so I can't approve or reject anything for you.",
            "Aap kisi ki request approve nahi karte, isliye main aapke liye approve ya reject nahi kar sakta.")


def approve_scope(conn, user, today):
    if is_hr(user):
        return ("As HR you can approve requests for anyone in the company.", "HR hone se aap company me kisi ki bhi request approve kar sakte ho.")
    if access.has(conn, user, "approve_requests"):
        return ("No. You approve requests only for the people in your reach (your team). For anyone else, their own manager or HR approves.",
                "Nahi. Aap sirf apni team ki requests approve kar sakte ho. Baaki logon ki unke manager ya HR karte hain.")
    return ("You don't approve requests. Your manager approves yours, and HR can too.",
            "Aap requests approve nahi karte. Aapki request aapke manager approve karte hain, HR bhi kar sakta hai.")


def others_salary(conn, user, today):
    if is_hr(user) or access.has(conn, user, "view_salaries"):
        return ("You can see salaries for the people in your reach on their profile, under Pay.",
                "Aap apne scope ke logon ki salary unki profile me Pay ke neeche dekh sakte ho.")
    return ("No. Salaries are private: you can see only your own payslips. HR sees pay for everyone.",
            "Nahi. Salary private hoti hai: aap sirf apni payslip dekh sakte ho. Sabki salary sirf HR dekhta hai.")


INTENTS = [   # (name, pattern, function): checked in order, first match answers
    ("hello", r"^(hi|hello|hey|hii+|namaste|namaskar)\b[ !.]*(sonu|tara)?[ !.]*$|how are you|kaisi (ho|hai)|kaise ho|kya haal|how's it going|how r u", hello),
    ("thanks", r"^(thanks|thank you|thx|shukriya|dhanyawad|ok thanks|great thanks)\b", thanks),
    ("not_approver", r"\b(approve|reject)\b\s*#?\d+", not_approver),
    ("approve_scope", r"(approve|approval).*(outside|other team|dusri team|kisi ki bhi|anyone|someone else|kisi aur)", approve_scope),
    ("others_salary", r"(see|dekh|know|pata|kitni|how much).*\b(\w+'s|uski|unki|uska|unka|his|her|their|others'?|dusron ki|sabki|team ki)\b.*(salary|pay|ctc)|(salary|pay|ctc) of (my team|others|someone|\w+)", others_salary),
    ("capabilities", r"(what|kya)( all| kya)? .*(can|kar|kr) ?(you|u|sakti|skti|sakte|skte|sakta)|what can you do|help kya|features?|tum kya kar|tu kya kar|kya kya kar|kya kya kr|what all|my access|mera access|meri access|what access|kya access|permissions? (kya|do i)", capabilities),
    ("whoami", r"who am i|mera role|my role|main kaun|kaun hu|kis role|which role|logged in|meri id|my id", whoami),
    ("attendance_today", r"present|absent|kitne log (aaye|aaj)|kaun aaya|kon aaya|who('s| is) (in|absent|present)|attendance (today|aaj)|aaj (ki )?attendance|office me kitne", attendance_today),
    ("on_leave_week", r"(on leave|leave pe|chutti pe|chhutti pe).*(today|aaj|week|hafte|kal)|who('s| is) on leave|kaun (leave|chutti)", on_leave_week),
    ("pending", r"pending|approvals?|approve karna|waiting for me|mere paas kya", pending),
    ("balance", r"balance|kitni (chutti|chhutti|leave)|kitne leave|leaves? left|bachi|bache|how many leaves?", balance),
    ("my_requests", r"my (leave )?requests|meri (leave )?request|status of my leave|meri leave ka status", my_requests),
    ("manager", r"(my|mera|meri|mere) (manager|boss|reporting)|report (to|kis)|manager kaun", manager),
    ("team", r"my team|meri team|team me kaun|who reports", team),
    ("holidays_next", r"next holiday|agli (chutti|chhutti|holiday)|upcoming holiday|holidays? (kab|list)|chutti kab", holidays_next),
    ("celebrations", r"birthday|janamdin|anniversar", celebrations),
    ("headcount", r"headcount|kitne (log|employees|bande)|total employees|how many (people|employees)|department.*(people|log)", headcount),
    ("hr_queue", r"waiting for hr|hr ke liye|open tickets|documents to check|hr queue|kya kaam (baaki|pending)|hr ka kaam", hr_queue),
    ("payslip", r"^(?!.*\b(can|who|see|dekh|kaun)\b).*(my (latest |last )?(payslip|salary|net pay)|meri (salary|payslip)|mera (salary|payslip)|salary kitni|in hand|payslip)", payslip_last),
]


def answer(conn, user, message, today):
    """A straight answer from the data when the question is one of the common ones, else None."""
    import re
    t = message.lower()
    for name, pat, fn in INTENTS:
        if re.search(pat, t):
            out = fn(conn, user, today)
            if out is None:
                continue
            en, hi = out
            return {"reply": hi if hinglish(message) else en, "intent": name}
    return None


def facts(conn, user, today) -> str:
    """A short snapshot of what this person may know, for the AI to answer free form questions."""
    lines = []
    for fn in (whoami, balance, my_requests, manager, team, holidays_next, celebrations):
        try:
            lines.append(fn(conn, user, today)[0])
        except Exception:  # noqa: BLE001
            pass
    if access.has(conn, user, "approve_requests"):
        lines.append(pending(conn, user, today)[0])
    if is_hr(user) or access.has(conn, user, "view_team"):
        lines.append(attendance_today(conn, user, today)[0])
        lines.append(on_leave_week(conn, user, today)[0])
        lines.append(headcount(conn, user, today)[0])
    q = hr_queue(conn, user, today)
    if q:
        lines.append(q[0])
    return "\n".join(f"- {x}" for x in lines if x)
