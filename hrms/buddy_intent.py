"""Sonu's sure footed part: leave, work from home and HR bulk changes worked out in plain code.

The AI is good at free questions but guesses weekdays and forgets what was said a line ago. So the
requests people make most are read here first:

* dates ("14th feb", "18/2", "kal", "14 se 16 feb", "monday") become real dates, and the weekday
  always comes from the calendar, never from the model;
* leave types are read through typos ("causal", "xasual", "sik", "lwp", "bina pay");
* short follow ups ("try kr 18 feb", "sick se kr do", "hnn kr do") use the last request in this chat;
* when a leave can't go (no balance, weekend, notice rule) Sonu says why and offers the ways that
  work, each as one tap;
* HR, and only a login that really is HR, can add or take leave days for many people at once, after
  a confirm card. Each change is saved with who made it, the same as the page's adjustments.

The role always comes from the login. Saying "I am HR" in the chat changes nothing.
"""
from __future__ import annotations

import difflib
import re
import time
from datetime import date, timedelta

from . import employees, leave
from .errors import ValidationError
from .leave_rules import (EXTRA_TYPES, HALF_DAY_TYPES, LABELS, LEAVE_TYPES, LeaveRuleError, check_new_request,
                          holiday_dates, is_weekend, optional_dates)
from .permissions import ROLE_LABELS, is_hr

MONTHS = {"jan": 1, "january": 1, "feb": 2, "february": 2, "febuary": 2, "march": 3, "mar": 3, "april": 4, "apr": 4,
          "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sept": 9,
          "sep": 9, "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12}
WEEKDAYS = {"monday": 0, "mon": 0, "somvar": 0, "tuesday": 1, "tue": 1, "tues": 1, "mangalvar": 1, "wednesday": 2,
            "wed": 2, "budhvar": 2, "thursday": 3, "thu": 3, "thurs": 3, "guruvar": 3, "friday": 4, "fri": 4,
            "shukravar": 4, "saturday": 5, "sat": 5, "shanivar": 5, "sunday": 6, "sun": 6, "ravivar": 6}
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# words for each leave type, typos handled separately by fuzzy matching
TYPE_WORDS = [
    ("lop", r"\b(lwp|lop|without pay|unpaid|bina (pay|salary|paise|paisa)|loss of pay|emergency|salary kat)"),
    ("sick", r"\b(sick|sik|bimar|beemar|bimaar|medical|fever|bukhar|unwell|tabiyat|tabiyet)"),
    ("optional", r"\b(optional|restricted holiday|\brh\b)"),
    ("casual", r"\b(casual|\bcl\b)"),
    ("paternity", r"\bpaternity"),
    ("maternity", r"\bmaternity"),
    ("bereavement", r"\b(bereavement|death in|funeral|demise)"),
    ("marriage", r"\b(marriage leave|shaadi|shadi|wedding leave)"),
]
FUZZY = {"casual": "casual", "sick": "sick", "optional": "optional", "unpaid": "lop", "paternity": "paternity",
         "maternity": "maternity", "bereavement": "bereavement"}
LEAVE_WORD = r"\b(leave|leaves|chutti|chhutti|chuti|chhuti|off|holiday|lwp|lop)\b"
WFH_WORD = r"\b(wfh|work from home|work frm home|ghar se( kaam)?|home se)\b"
DO_WORD = (r"\b(apply|aply|appy|lagao|laga|lga|lgao|lgado|lagado|laga do|daal|dal|daalo|dalo|de do|dedo|krde|kr de|kardo|"
           r"kar do|karde|kar de|krdo|kr do|book|chahiye|chaiye|chahie|le lo|lelo|lena|leni|leni hai|lena hai|mark|request|"
           r"bhej|bhejo|bhejdo|set|put|take|need|want|kr|kar|karo|kro|lagani|lagana|lagwa|lagwani|lgani|lgana|karni|karna|krni|"
           r"krna|leni|lena|apply karni|chahie)\b")
YES = re.compile(r"^(hnn+|hn|haan+|han|ha|haa+|yes|yep|yeah|ya|ok+|okay|okk|theek|thik|theek hai|thik hai|sure|done|chalo|"
                 r"kr do|kar do|krdo|kardo|krde|karde|kr de|kar de|go ahead|confirm|haan kr do|hnn kr do|to kr|to kar|"
                 r"kr ab|kar ab|to kr ab|to kar ab|ab kr|ab kar|hnn to kr ab|han to kar ab|haan to kr|kro|karo|kr)[\s.!]*$", re.I)
NO = re.compile(r"^(no|nahi|nhi|nahin|na|mat|mt|cancel|rehne do|rehnedo|chhodo|chodo|leave it|nope|mat karo|mt kr)[\s.!]*$", re.I)
SELF_ROLE = re.compile(r"\b(i am|i'm|im|main|mai)\s+(the\s+|an?\s+|hi\s+)?(hr|admin|manager|boss)\b(?!\s*(ko|se|ke|ki|team|department))"
                       r"|^(hr|admin) (hu|hoon|hun|hai|h)\b", re.I)
EVERYONE = re.compile(r"\b(sab|sabko|sabhi|sabki|sabke|everyone|everybody|all employees|all staff|all|har ek|har kisi|harek|"
                      r"poori company|puri company|whole company|company me|pure office|saare|sare)\b", re.I)
ADD_WORD = re.compile(r"\b(add|daal|dal|daalo|dalo|de do|dedo|de|credit|badha|badhao|increase|give|top ?up|bucket|jod|jodo|"
                      r"plus)\b", re.I)
TAKE_WORD = re.compile(r"\b(take away|take back|remove|kaat|kaato|kato|hata|hatao|minus|kam|deduct|reduce|wapas le)\b", re.I)
NOT_ME = re.compile(r"\b(except me|not me|mere alawa|mere alava|mujhe chhod|mujhe chod|mujhe nahi|mujhe nhi|minus me|excluding me)\b", re.I)
CTX_MINUTES = 20


def hinglish(msg: str) -> bool:
    from .buddy_data import hinglish as hi
    return hi(msg) or bool(re.search(r"\b(krde|kr|kro|krdo|daal|lagao|mujhe|mera|sab|sabko|hnn|haan|nhi|ke liye|wala)\b", msg, re.I))


def say(message, en, hi):
    return hi if hinglish(message) else en


def nice(d: date) -> str:
    return f"{DAY_NAMES[d.weekday()][:3]} {d.day} {d.strftime('%b')}" + ("" if d.year >= date.today().year - 1 and d.year <= date.today().year else f" {d.year}")


def full_day(d: date) -> str:
    return f"{DAY_NAMES[d.weekday()]}, {d.day} {d.strftime('%B %Y')}"


# ---------------------------------------------------------------- reading the message

def clean(text: str) -> str:
    t = text.lower()
    t = re.sub(r"[’`]", "'", t)
    t = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", t)
    return re.sub(r"\s+", " ", t).strip()


def leave_type_in(text: str) -> str | None:
    t = clean(text)
    for key, pat in TYPE_WORDS:
        if re.search(pat, t):
            return key
    for word in re.findall(r"[a-z]{4,}", t):
        hit = difflib.get_close_matches(word, FUZZY.keys(), n=1, cutoff=0.78)
        if hit and word not in ("social", "special", "actual", "usual", "visual", "manual", "annual"):
            return FUZZY[hit[0]]
    return None


def half_in(text: str) -> str | None:
    t = clean(text)
    if re.search(r"\b(second half|2nd half|dusra half|doosra half|dusre half|post lunch|afternoon|shaam|lunch ke baad|baad ka half)\b", t):
        return "second"
    if re.search(r"\b(first half|1st half|pehla half|pehle half|pahla half|morning|subah|lunch (se )?pehle|half day|half-day|halfday|aadha din|adha din|half)\b", t):
        return "first"
    return None


def _year_for(month: int, day: int, today: date) -> date | None:
    for y in (today.year, today.year + 1):
        try:
            d = date(y, month, day)
        except ValueError:
            return None
        if d >= today - timedelta(days=7):
            return d
    return None


def _month(word: str) -> int | None:
    if word in MONTHS:
        return MONTHS[word]
    hit = difflib.get_close_matches(word, [k for k in MONTHS if len(k) > 3], n=1, cutoff=0.8)
    return MONTHS[hit[0]] if hit else None


def dates_in(text: str, today: date) -> list[date]:
    """Every date named in the message, in order. A range gives its first and last day."""
    t = clean(text)
    found: list[tuple[int, date]] = []
    mon = r"([a-z]{3,9})"
    # a day range in one month: "14 se 16 feb", "14-16 feb", "14 to 16 february"
    for m in re.finditer(r"\b(\d{1,2})\s*(?:se|to|till|tak|-|–|and|aur|&)\s*(\d{1,2})\s*(?:of\s+)?" + mon + r"(?:\s+(\d{4}))?\b", t):
        mo = _month(m.group(3))
        if mo:
            for g in (1, 2):
                d = _explicit(int(m.group(g)), mo, m.group(4), today)
                if d:
                    found.append((m.start(g), d))
    for m in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", t):
        try:
            found.append((m.start(), date(int(m.group(1)), int(m.group(2)), int(m.group(3)))))
        except ValueError:
            pass
    for m in re.finditer(r"\b(\d{1,2})\s*(?:of\s+)?" + mon + r"(?:\s+(\d{4}))?\b", t):
        mo = _month(m.group(2))
        if mo and not any(abs(p - m.start()) < 3 for p, _ in found):
            d = _explicit(int(m.group(1)), mo, m.group(3), today)
            if d:
                found.append((m.start(), d))
    for m in re.finditer(r"\b" + mon + r"\s+(\d{1,2})(?:\s*,?\s*(\d{4}))?\b", t):
        mo = _month(m.group(1))
        if mo and m.group(1) not in ("se", "to", "and", "aur", "tak", "till") and not any(abs(p - m.start()) < 8 for p, _ in found):
            d = _explicit(int(m.group(2)), mo, m.group(3), today)
            if d:
                found.append((m.start(), d))
    for m in re.finditer(r"(?<![\d-])(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?(?![\d-])", t):
        yr = m.group(3)
        if yr and len(yr) == 2:
            yr = "20" + yr
        d = _explicit(int(m.group(1)), int(m.group(2)), yr, today)
        if d:
            found.append((m.start(), d))
    words = [
        (r"\b(day after tomorrow|parso|parson|parsoon)\b", today + timedelta(days=2)),
        (r"\b(tomorrow|tmrw|tmr|kal|kl)\b", today + timedelta(days=1)),
        (r"\b(today|aaj|abhi)\b", today),
    ]
    for pat, d in words:
        m = re.search(pat, t)
        if m:
            found.append((m.start(), d))
    for m in re.finditer(r"\b(next |agle |is |this |coming )?(" + "|".join(WEEKDAYS) + r")\b", t):
        target = WEEKDAYS[m.group(2)]
        ahead = (target - today.weekday()) % 7 or 7
        found.append((m.start(), today + timedelta(days=ahead)))
    found.sort(key=lambda x: x[0])
    out: list[date] = []
    for _, d in found:
        if d not in out:
            out.append(d)
    return out


def _explicit(day: int, month: int, year, today: date) -> date | None:
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    if year:
        try:
            return date(int(year), month, day)
        except ValueError:
            return None
    return _year_for(month, day, today)


def weekday_table(text: str, today: date) -> str:
    """For the AI: the real weekday of every date in the message, so it never has to guess."""
    ds = dates_in(text, today)
    return "; ".join(f"{d.isoformat()} is a {DAY_NAMES[d.weekday()]}" for d in ds)


WD_CLAIM = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?(?:\s+(\d{4}))?\s*(?:,|is|was|hai|ko|\(|-)?\s*(?:a|an|ek)?\s*"
                      r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)", re.I)
WD_BEFORE = re.compile(r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})"
                       r"(?:\s+(\d{4}))?", re.I)


def fix_weekdays(reply: str, today: date) -> str:
    """Correct any weekday the AI wrote next to a date."""
    def after(m):
        mo = _month(m.group(2).lower())
        d = _explicit(int(m.group(1)), mo, m.group(3), today) if mo else None
        if not d:
            return m.group(0)
        return m.group(0)[: m.start(4) - m.start(0)] + DAY_NAMES[d.weekday()] + m.group(0)[m.end(4) - m.start(0):]

    def before(m):
        mo = _month(m.group(3).lower())
        d = _explicit(int(m.group(2)), mo, m.group(4), today) if mo else None
        if not d:
            return m.group(0)
        return DAY_NAMES[d.weekday()] + m.group(0)[len(m.group(1)):]
    return WD_BEFORE.sub(before, WD_CLAIM.sub(after, reply))


# ---------------------------------------------------------------- memory of the last request

def _ctx_get():
    from flask import session
    c = session.get("buddy_ctx")
    if not c or time.time() - c.get("t", 0) > CTX_MINUTES * 60:
        return None
    return c


def remember(action: str, fields: dict):
    from flask import session
    session["buddy_ctx"] = {"action": action, "fields": dict(fields), "t": time.time()}


def forget():
    from flask import session
    session.pop("buddy_ctx", None)


# ---------------------------------------------------------------- the entry point

def handle(conn, user, message: str, today: date, go: bool = False) -> dict | None:
    """Sonu's answer for a leave, work from home or bulk request, or None to let the rest handle it."""
    from flask import session
    t = clean(message)
    pending = session.get("buddy_pending")
    ctx = _ctx_get()

    # a plain yes or no to the card on screen
    if pending and YES.match(t):
        from .buddy import confirm
        return confirm(conn, user, pending["id"], today)
    if pending and NO.match(t):
        session.pop("buddy_pending", None)
        return {"reply": say(message, "Okay, dropped it.", "Theek hai, chhod diya.")}

    if pending and not (YES.match(t) or NO.match(t)):
        session.pop("buddy_pending", None)           # a new message replaces the card on screen

    # "I am HR": the login decides, not the chat
    if SELF_ROLE.search(t) and len(t.split()) <= 8:
        return _role_answer(conn, user, message, today, ctx)

    # a ticket to HR from a one tap choice
    m = re.match(r"^raise ticket to hr: (.{3,200})$", t)
    if m:
        from .buddy import _propose, allowed
        if "raise_ticket" in allowed(conn, user):
            out = _propose(conn, user, "raise_ticket", {"category": "Leave", "subject": m.group(1)[:120],
                                                         "description": m.group(1)}, today)
            out.setdefault("reply", "Here's the ticket for HR. Check it and confirm.")
            return out

    bulk = _bulk(conn, user, message, today)
    if bulk:
        return bulk

    ltype = leave_type_in(message)
    ds = dates_in(message, today)
    half = half_in(message)
    is_leave = bool(re.search(LEAVE_WORD, t)) or ltype is not None
    is_wfh = bool(re.search(WFH_WORD, t))
    asks = bool(re.search(DO_WORD, t)) or bool(ds)

    # a short follow up that only changes the date, the type or the half of the last request
    if ctx and ctx["action"] in ("apply_leave", "apply_wfh"):
        f = dict(ctx["fields"])
        act = ctx["action"]
        new_info = ds or (ltype and act == "apply_leave") or half
        fresh = (is_leave and ltype and ds) or (is_wfh and act == "apply_leave") or (is_leave and act == "apply_wfh")
        if len(t.split()) <= 9 and new_info and not fresh and not _is_question_only(t):
            if ds:
                if act == "apply_wfh":
                    f["date"] = ds[0].isoformat()
                else:
                    f["start_date"], f["end_date"] = ds[0].isoformat(), ds[-1].isoformat()
                f.pop("half", None)
            if ltype and act == "apply_leave":
                f["leave_type"] = ltype
            if half:
                f["half"] = half
            if act == "apply_leave" and not f.get("start_date"):
                return {"reply": say(message, "Which date?", "Kis date ke liye?"),
                        "choices": _day_choices(conn, user, message, today, f.get("leave_type", "casual"), f.get("half"))}
            if act == "apply_wfh" and not f.get("date"):
                return {"reply": say(message, "Which day?", "Kis din?"),
                        "choices": _day_choices(conn, user, message, today, "wfh", f.get("half"))}
            return propose(conn, user, message, act, f, today, go)
        if YES.match(t) and ctx.get("next"):
            nxt = ctx["next"]
            return handle(conn, user, nxt["say"], today, False) if not nxt.get("go") else \
                handle(conn, user, nxt["say"], today, False)
        if YES.match(t) and (f.get("start_date") or f.get("date")):
            return propose(conn, user, message, act, f, today, go)
    if ctx and ctx["action"] == "bulk_leave" and YES.match(t) and is_hr(user):
        return _bulk_propose(conn, user, message, ctx["fields"], today)
    if ctx and ctx["action"] == "ticket" and YES.match(t):
        return handle(conn, user, ctx["fields"]["say"], today, False)
    if YES.match(t) and not pending:
        return {"reply": say(message, "Yes to what? Tell me what to do and I'll set it up.",
                             "Kis cheez ke liye haan? Bolo kya karna hai, main set kar dunga.")}

    if is_wfh and (ds or asks):
        if not ds:
            remember("apply_wfh", {"half": half} if half else {})
            return {"reply": say(message, "Sure. Which day do you want to work from home?",
                                 "Haan zaroor. Kis din ghar se kaam karna hai?"),
                    "choices": _day_choices(conn, user, message, today, "wfh", half)}
        f = {"date": ds[0].isoformat()}
        if half:
            f["half"] = half
        return propose(conn, user, message, "apply_wfh", f, today, go)

    if is_leave and asks and not _is_question_only(t):
        f = {"leave_type": ltype or "casual"}
        if half:
            f["half"] = half
        if not ds:
            remember("apply_leave", f)
            label = LABELS[f["leave_type"]].lower()
            return {"reply": say(message, f"Sure, {label} leave. Which date?", f"Theek hai, {label} leave. Kis date ke liye?"),
                    "choices": _day_choices(conn, user, message, today, f["leave_type"], half)}
        f["start_date"], f["end_date"] = ds[0].isoformat(), ds[-1].isoformat()
        if ltype is None:
            f["_guessed"] = "1"
        return propose(conn, user, message, "apply_leave", f, today, go)
    return None


def _is_question_only(t: str) -> bool:
    return bool(re.search(r"\b(kitni|kitne|how many|balance|bachi|bache|left|policy|rule|kya hai|what is|kaise|how do|how to)\b", t)) \
        and not re.search(r"\b(apply|lagao|laga|daal|krde|kr de|kardo|kar do|book|bhej)\b", t)


# ---------------------------------------------------------------- leave and work from home

def _working_near(conn, user, d: date, direction: int) -> date:
    hol = holiday_dates(conn, user["id"])
    x = d
    for _ in range(14):
        x = x + timedelta(days=direction)
        if not is_weekend(x) and x not in hol:
            return x
    return x


def _good_days_near(conn, emp, f, day, today) -> list[date]:
    """The nearest working day before and after `day` on which this request would really go through."""
    out = []
    for direction in (-1, 1):
        x = day
        for _ in range(10):
            x = _working_near(conn, emp, x, direction)
            if x < today:
                break
            try:
                check_new_request(conn, emp, f["leave_type"], x, x, half=f.get("half"))
                if f["leave_type"] == "casual" and x < leave.casual_earliest(conn, today):
                    if direction < 0:
                        break
                    continue
            except LeaveRuleError:
                continue
            out.append(x)
            break
    return sorted(set(out))


def _day_choices(conn, user, message, today, kind, half):
    """Quick picks for the next few working days."""
    hol = holiday_dates(conn, user["id"])
    out, d = [], today
    while len(out) < 3:
        if not is_weekend(d) and d not in hol:
            out.append(d)
        d += timedelta(days=1)
    say_kind = "wfh" if kind == "wfh" else f"{kind} leave"
    return [{"label": nice(x), "say": f"apply {say_kind} {x.isoformat()}" + (f" {half} half" if half else "")} for x in out]


def _choice(label, action, f):
    bits = [("wfh" if action == "apply_wfh" else f"{f['leave_type']} leave"), f.get("start_date") or f.get("date")]
    if f.get("end_date") and f.get("end_date") != f.get("start_date"):
        bits += ["to", f["end_date"]]
    if f.get("half"):
        bits.append(f"{f['half']} half")
    return {"label": label, "say": "apply " + " ".join(bits), "go": True}


def propose(conn, user, message, action, f, today, go=False) -> dict:
    """Check the request with the real rules, then show a confirm card, or say what works instead."""
    out = _propose_inner(conn, user, message, action, f, today, go)
    if out.get("choices") and not out.get("confirm"):
        from flask import session
        c = session.get("buddy_ctx")
        if c:
            c["next"] = out["choices"][0]
            session["buddy_ctx"] = c
    return out


def _propose_inner(conn, user, message, action, f, today, go=False) -> dict:
    from . import buddy
    f = {k: v for k, v in f.items() if v not in (None, "")}
    guessed = f.pop("_guessed", None)
    emp = employees.get(conn, user["id"])
    if action == "apply_wfh":
        remember(action, f)
        d = date.fromisoformat(f["date"])
        hol = holiday_dates(conn, user["id"])
        if is_weekend(d) or d in hol:
            why = "a weekend" if is_weekend(d) else f"a company holiday ({hol[d]})"
            whyh = "weekend" if is_weekend(d) else f"company holiday ({hol[d]})"
            prev, nxt = _working_near(conn, user, d, -1), _working_near(conn, user, d, 1)
            return {"reply": say(message, f"{full_day(d)} is {why}, so there's no work from home to ask for. Pick a working day?",
                                 f"{full_day(d)} ko {whyh} hai, us din WFH ki zaroorat nahi. Koi working day chuno?"),
                    "choices": [_choice(f"WFH {nice(x)}", action, {**f, "date": x.isoformat()}) for x in (prev, nxt) if x >= today]}
        out = buddy._propose(conn, user, action, f, today)
        if "confirm" in out:
            out.setdefault("reply", say(message, "Here it is. Check and confirm.", "Ye raha. Check karke confirm karo."))
        return _maybe_go(conn, user, out, go, today)

    lt = f.get("leave_type", "casual")
    start, end = date.fromisoformat(f["start_date"]), date.fromisoformat(f.get("end_date") or f["start_date"])
    half = f.get("half")
    if half and lt not in HALF_DAY_TYPES:
        f.pop("half")
        half = None
    if half:
        end = start
        f["end_date"] = f["start_date"]
    remember(action, f)
    label = LABELS.get(lt, lt).lower() if lt != "lop" else "leave without pay"
    problem = None
    try:
        check_new_request(conn, emp, lt, start, end, half=half)
        if lt == "casual":
            earliest = leave.casual_earliest(conn, today)
            if start < earliest:
                problem = ("notice", earliest)
    except LeaveRuleError as e:
        problem = ("rule", e.message)
    if problem is None:
        out = buddy._propose(conn, user, action, f, today)
        if "confirm" in out:
            out.setdefault("reply", say(message, "Here it is. Check and confirm.", "Ye raha. Check karke confirm karo."))
        if guessed and "confirm" in out:
            out["reply"] = say(message, "You didn't say which leave, so I've put casual. Change it below if you like.",
                               "Aapne leave type nahi bataya, isliye casual rakha hai. Chaho to neeche se badal lo.")
            out["choices"] = _type_choices(conn, emp, f, today, exclude=lt)
        return _maybe_go(conn, user, out, go, today)

    hol = holiday_dates(conn, user["id"])
    if start == end and (is_weekend(start) or start in hol):
        why = "a weekend" if is_weekend(start) else f"a company holiday ({hol[start]})"
        whyh = "weekend" if is_weekend(start) else f"company holiday ({hol[start]})"
        picks = _good_days_near(conn, emp, f, start, today)
        return {"reply": say(message, f"{full_day(start)} is {why}, so no leave is needed that day. Want the working day before or after?",
                             f"{full_day(start)} ko {whyh} hai, us din leave lagane ki zaroorat nahi. Pehle ya baad wala working day chahiye?"),
                "choices": [_choice(f"{LABELS[lt] if lt != 'lop' else 'LWP'} {nice(x)}", action,
                                    {**f, "start_date": x.isoformat(), "end_date": x.isoformat()}) for x in picks]}
    alts = _type_choices(conn, emp, f, today, exclude=lt)
    if problem[0] == "notice":
        en = (f"Casual leave needs 3 working days' notice, so the earliest is {nice(problem[1])}. "
              "For an emergency, leave without pay or sick leave can go for this date.")
        hi = (f"Casual leave 3 working din pehle lagti hai, sabse jaldi {nice(problem[1])} se. "
              "Emergency hai to is date ke liye leave without pay ya sick leave lag sakti hai.")
        later_end = max(end, problem[1])
        later = {**f, "start_date": problem[1].isoformat(), "end_date": later_end.isoformat()}
        alts.append(_choice(f"Casual {nice(problem[1])}" + ("" if later_end == problem[1] else f" to {nice(later_end)}"),
                            action, later))
        return {"reply": say(message, en, hi), "choices": alts}
    msg = problem[1]
    if msg.startswith("Not enough"):
        left = _left(conn, emp, lt, today)
        en = f"Your {label} leave isn't enough for this ({left}). You can take it as one of these instead:"
        hi = f"Aapki {label} leave is ke liye kaafi nahi hai ({left}). Inme se koi laga sakte ho:"
        return {"reply": say(message, en, hi), "choices": alts}
    return {"reply": say(message, msg + (" Other options:" if alts else ""),
                         msg + (" Ye options hain:" if alts else "")), "choices": alts}


def _left(conn, emp, lt, today) -> str:
    try:
        b = leave.balances(conn, emp, emp["id"], today, every_type=True)
        v = b.get(LABELS.get(lt, lt)) or b.get(lt)
        if v:
            return f"{v['available']:g} free"
    except Exception:  # noqa: BLE001
        pass
    return "not enough free"


def _type_choices(conn, emp, f, today, exclude) -> list[dict]:
    """Other leave types that would really go for these dates, as one tap buttons."""
    start, end = date.fromisoformat(f["start_date"]), date.fromisoformat(f.get("end_date") or f["start_date"])
    out = []
    order = ["lop", "sick", "optional", "casual"]
    opt = optional_dates(conn, emp["id"])
    for lt in order:
        if lt == exclude:
            continue
        if lt == "optional" and not all(d in opt for d in (start, end)):
            continue
        half = f.get("half") if lt in HALF_DAY_TYPES else None
        try:
            check_new_request(conn, emp, lt, start, end, half=half)
            if lt == "casual" and start < leave.casual_earliest(conn, today):
                continue
        except LeaveRuleError:
            continue
        name = {"lop": "Leave without pay", "sick": "Sick leave", "optional": "Optional holiday", "casual": "Casual leave"}[lt]
        span = nice(start) + ("" if end == start else f" to {nice(end)}") + (f", {half} half" if half else "")
        g = {**f, "leave_type": lt}
        if not half:
            g.pop("half", None)
        out.append(_choice(f"{name}, {span}", "apply_leave", g))
    return out


def _maybe_go(conn, user, out, go, today):
    """A tap on a one tap choice sends it at once: the button already said exactly what it does."""
    if go and out.get("confirm"):
        from .buddy import confirm
        from flask import session
        return confirm(conn, user, session["buddy_pending"]["id"], today)
    return out


# ---------------------------------------------------------------- who am I

def _role_answer(conn, user, message, today, ctx):
    role = ROLE_LABELS.get(user["role"], user["role"])
    claims_hr = bool(re.search(r"\b(hr|admin)\b", message, re.I))
    if is_hr(user):
        out = {"reply": say(message, "Yes, you're signed in as HR admin, so I can do HR work for you.",
                            "Haan, aap HR admin ki id se logged in ho, isliye HR wale kaam main kar sakta hoon.")}
        if ctx and ctx["action"] == "bulk_leave":
            more = _bulk_propose(conn, user, message, ctx["fields"], today)
            more["reply"] = out["reply"] + " " + more.get("reply", "")
            return more
        if ctx and ctx["action"] in ("apply_leave", "apply_wfh"):
            return propose(conn, user, message, ctx["action"], ctx["fields"], today)
        return out
    if claims_hr:
        return {"reply": say(message, f"Your login is {role}. Saying it in the chat doesn't change the role, so HR work needs an HR login. "
                                      "I can send a ticket to HR for you.",
                             f"Aapka login {role} ka hai. Chat me bolne se role nahi badalta, HR wale kaam HR ki id se hi honge. "
                             "Chaho to HR ko ticket bhej deta hoon.")}
    return {"reply": say(message, f"You're signed in as {role}.", f"Aap {role} ki id se logged in ho.")}


# ---------------------------------------------------------------- HR: leave days for many people

def _bulk(conn, user, message, today):
    t = clean(message)
    lt = leave_type_in(message)
    num = re.search(r"\b(\d+(?:\.5)?)\b", t)
    if not num or not (lt or re.search(LEAVE_WORD, t)):
        return None
    names = _named_people(conn, t, user)
    everyone = bool(EVERYONE.search(t))
    if not (everyone or names):
        return None
    if not (ADD_WORD.search(t) or TAKE_WORD.search(t) or "bucket" in t):
        return None
    if dates_in(message, today):
        return None
    direction = "take" if TAKE_WORD.search(t) and not ADD_WORD.search(t) else "add"
    f = {"leave_type": lt or "casual", "days": num.group(1), "direction": direction,
         "who": "everyone" if everyone else "named", "ids": [p["id"] for p in names],
         "self": "0" if NOT_ME.search(t) else "1"}
    if not is_hr(user):
        from .buddy import allowed
        role = ROLE_LABELS.get(user["role"], user["role"])
        out = {"reply": say(message, f"Only HR can change other people's leave balances, and your login is {role}. "
                                     "Want me to send this to HR as a ticket?",
                            f"Dusron ki leave balance sirf HR badal sakta hai, aur aapka login {role} ka hai. "
                            "HR ko ticket bhej du?")}
        if "raise_ticket" in allowed(conn, user):
            who = "everyone" if everyone else ", ".join(p["name"] for p in names)
            tip = {"label": "Send to HR", "say": f"raise ticket to HR: please {direction} {f['days']} "
                                                f"{LABELS.get(f['leave_type'], 'casual').lower()} leave days for {who}"}
            out["choices"] = [tip]
            remember("ticket", {"say": tip["say"]})
        return out
    remember("bulk_leave", f)
    return _bulk_propose(conn, user, message, f, today)


def _named_people(conn, t, user):
    rows = conn.execute("SELECT id, name FROM employees WHERE is_active = 1").fetchall()
    out = []
    for r in rows:
        first = r["name"].split()[0].lower()
        if len(first) >= 3 and re.search(r"\b" + re.escape(first) + r"\b", t):
            out.append(r)
    if re.search(r"\b(me|mujhe|mere ko|myself|mera|meri|apne ko|including me)\b", t) and not any(r["id"] == user["id"] for r in out):
        if out:
            out.append(employees.get(conn, user["id"]))
    return out


def _bulk_targets(conn, user, f):
    if f.get("who") == "everyone":
        rows = conn.execute("SELECT id, name FROM employees WHERE is_active = 1 ORDER BY name").fetchall()
    else:
        ids = [int(i) for i in f.get("ids") or []]
        rows = [r for r in conn.execute("SELECT id, name FROM employees WHERE is_active = 1 ORDER BY name").fetchall()
                if r["id"] in ids]
    if f.get("self") == "0":
        rows = [r for r in rows if r["id"] != user["id"]]
    return rows


def _bulk_propose(conn, user, message, f, today):
    from flask import session
    import secrets
    lt = f.get("leave_type", "casual")
    if lt not in LEAVE_TYPES or lt == "lop" or EXTRA_TYPES.get(lt, {}).get("unpaid"):
        return {"reply": say(message, "Leave without pay has no balance, so there's nothing to add. Pick casual, sick or another paid type.",
                             "Leave without pay ka koi balance nahi hota. Casual, sick ya koi aur paid leave chuno.")}
    try:
        days = float(f["days"])
    except (TypeError, ValueError):
        return None
    if days <= 0 or days > 60 or days * 2 != int(days * 2):
        return {"reply": say(message, "I can add or take whole or half days, up to 60 at a time.",
                             "Ek baar me 60 tak, poore ya aadhe din hi add ya kam ho sakte hain.")}
    people = _bulk_targets(conn, user, f)
    if not people:
        return {"reply": say(message, "I couldn't find anyone active for that.", "Isme koi active employee nahi mila.")}
    remember("bulk_leave", f)
    who = ("everyone active" if f.get("who") == "everyone" else ", ".join(p["name"] for p in people[:5]) +
           (f" and {len(people) - 5} more" if len(people) > 5 else ""))
    you = any(p["id"] == user["id"] for p in people)
    verb = "Add" if f.get("direction") != "take" else "Take away"
    summary = (f"{verb} {days:g} {LABELS[lt].lower()} leave day{'s' if days != 1 else ''} "
               f"{'to' if verb == 'Add' else 'from'} {len(people)} people ({who}{', including you' if you and f.get('who') == 'everyone' else ''}) "
               f"for {today.year}. Saved with your name; each one can be undone on that person's leave page.")
    pid = secrets.token_urlsafe(8)
    session["buddy_pending"] = {"id": pid, "action": "bulk_leave", "fields": {**f, "ids": [p["id"] for p in people],
                                                                           "who": "named"}}
    return {"reply": say(message, "Here's the change. Check the numbers and confirm.",
                         "Ye change hai. Number check karke confirm karo."),
            "confirm": {"id": pid, "action": "bulk_leave", "summary": summary}}


def run_bulk(conn, user, f, today) -> dict:
    if not is_hr(user):
        from .errors import PermissionDenied
        raise PermissionDenied("Only HR can change leave balances for other people.")
    lt, days = f["leave_type"], float(f["days"])
    reason = "Added by HR through Sonu" if f.get("direction") != "take" else "Taken back by HR through Sonu"
    done, skipped = 0, []
    for p in _bulk_targets(conn, user, f):
        try:
            leave.adjust(conn, user, p["id"], {"leave_type": lt, "days": days, "direction": f.get("direction", "add"),
                                               "reason": reason}, today)
            done += 1
        except ValidationError:
            skipped.append(p["name"])
    forget()
    word = "added to" if f.get("direction") != "take" else "taken from"
    reply = f"Done. {days:g} {LABELS[lt].lower()} day{'s' if days != 1 else ''} {word} {done} people."
    if skipped:
        reply += f" Skipped {len(skipped)} who didn't have enough free: {', '.join(skipped[:5])}."
    return {"reply": reply, "done": "approved", "link": {"label": "Employees", "page": "employees"}}
