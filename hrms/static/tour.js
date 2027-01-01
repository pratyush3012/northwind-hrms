/* Guided tour. The first time someone opens a page, a short tour highlights its main parts.
   Demo accounts are shared by every tester, so the tour is remembered per browser: each new device
   sees it once. An account someone made for themselves remembers it on the server, so it shows once
   however many devices they log in from. The compass button in the top bar replays it any time. */
(function () {
  "use strict";
  var shell = document.querySelector("[data-tour-page]");
  if (!shell) return;
  var PAGE = shell.getAttribute("data-tour-page"), MODE = shell.getAttribute("data-tour-mode");
  var UID = shell.getAttribute("data-tour-uid"), ROLE = shell.getAttribute("data-tour-role");
  var serverSeen = [];
  try { serverSeen = JSON.parse(shell.getAttribute("data-tour-seen") || "[]"); } catch (e) { serverSeen = []; }
  var KEY = "nwtour:v1:" + UID + ":";

  var HR = "hr_admin", MGR = "manager";
  /* steps: el = CSS selector to highlight (none = a centred card), roles = only for these roles */
  var TOURS = {
    "pages.dashboard": [
      { title: "Welcome to Northwind", text: "This is your people portal. A quick tour shows what's on each page. It takes a minute and only shows once on this page." },
      { el: ".side nav", title: "Everything is in the menu", text: "Time off, payslips, the helpdesk and hiring all live here. You only see what your role is allowed to use." },
      { el: ".quick", title: "Shortcuts", text: "The things people do most, one tap away." },
      { el: ".stats", title: "Today at a glance", text: "Headcount, who's in, what's waiting on you and new job applications.", roles: [HR, MGR] },
      { el: ".balances", title: "Your leave balance", text: "How many casual and sick days you can book right now. Pending requests already hold their days." },
      { el: ".bell", title: "Things waiting", text: "The bell counts approvals, tickets and applications that need you." },
      { el: "[data-tour-start]", title: "Tour again any time", text: "Tap the compass to replay the tour for the page you're on." }
    ],
    "pages.leave_page": [
      { el: ".picker .pk-cal, .picker", title: "Pick dates on the calendar", text: "Tap a start day, then an end day. Weekends and holidays don't count." },
      { el: ".type-pick", title: "Casual or sick", text: "Casual needs 3 working days' notice. Sick leave over 2 days asks for a doctor's note." },
      { el: "[data-pk-warn], .meter-ring", title: "Warnings before you send", text: "The calendar checks your balance and the rules as you tap. The server checks them all again." },
      { el: ".table, .card.flush", title: "Your requests", text: "Track each request here, cancel one or attach a doctor's note." }
    ],
    "pages.attendance_today": [
      { el: ".clock-card", title: "Clock in and out", text: "Start and end your day here. Coming in more than 15 minutes after your shift starts shows as late, and under 4.5 hours counts as a half day." },
      { el: ".att-nav", title: "Everything about attendance", text: "Your month, fixing a missed day, comp off for weekend work and, for managers and HR, the monthly register." },
      { el: "form.card.flush", title: "Mark the team", text: "Managers and HR mark their people here. Edit changes one person's day with times and a reason, and it goes in the change log.", roles: ["hr_admin", "manager"] }
    ],
    "time.fix": [
      { el: "[data-tour='fix-form']", title: "Fix a day", text: "Forgot to clock in, or a day shows wrong? Ask for a fix here. Your manager approves it and the day updates." }
    ],
    "time.comp_off": [
      { el: ".grid2", title: "Comp off", text: "Worked on a weekend or holiday? Ask for a comp off, and once it's approved pick a day off within 60 days." }
    ],
    "time.register": [
      { el: ".reg-wrap", title: "Monthly register", text: "Everyone's month at a glance. Tap any cell to edit that day, or download the whole month as a CSV." }
    ],
    "pages.approvals": [
      { el: ".kind-tabs, .tabs", title: "Leave, work from home and resignations", text: "Switch between the kinds of request waiting for you." },
      { el: ".table, .card.flush", title: "Decide in one tap", text: "Approve or reject. Rejecting gives the days back to their balance." }
    ],
    "more.wfh_page": [
      { el: ".picker", title: "Work from home", text: "Pick up to 2 days a week. Your manager approves them." }
    ],
    "pages.holidays": [
      { el: ".tabs, .year-tabs", title: "Holidays by year", text: "Switch years here. Until a year's list is out, every weekday counts as a working day." },
      { el: "form[action*='holidays/add']", title: "Add a holiday", text: "HR adds and removes holidays for any year.", roles: [HR] }
    ],
    "more.payslips": [
      { el: ".payslip, .card", title: "Your payslip", text: "Pick a month to see earnings and deductions. Download it as a file any time." }
    ],
    "more.helpdesk": [
      { el: ".tickets, .card.flush", title: "Tickets", text: "Pay problems, a broken laptop or a complaint. Only you and HR can see your tickets." },
      { el: "#raise", title: "Raise a ticket", text: "Describe the problem and HR replies on the ticket." },
      { el: ".queue", title: "Your queue", text: "Open, in progress and confidential tickets at a glance.", roles: [HR] }
    ],
    "more.resignation": [
      { el: ".card", title: "Resignation", text: "Your notice period is worked out for you. Your manager and HR see it once you submit." }
    ],
    "more.org": [
      { el: ".org-root", title: "Who reports to whom", text: "The head of the company sits on top. Each card below is one team." },
      { el: ".org-team", title: "Teams", text: "Tap anyone you're allowed to see to open their profile." }
    ],
    "pages.employee_list": [
      { el: "form.filters, .filters, form[method=get]", title: "Search and filter", text: "Find anyone by name, code, email or department." },
      { el: ".table", title: "People", text: "Open a profile to see details, attendance and leave." },
      { el: "a[href$='/employees/new']", title: "Add someone", text: "HR adds new joiners here.", roles: [HR] }
    ],
    "pages.employee_detail": [
      { el: ".photo-pick, .person.big", title: "Profile and photo", text: "Tap the picture to upload your own photo. It shows in the menu and the org chart." },
      { el: ".balances", title: "Leave balance", text: "Casual and sick days for this year." },
      { el: ".facts", title: "Details", text: "Job title, manager and contact details. Salary is shown only to HR and the person." }
    ],
    "hiring.jobs": [
      { el: ".job-rows", title: "Open jobs", text: "Every opening. HR and the hiring manager see candidate numbers; everyone else can refer a friend." },
      { el: "a[href$='/careers']", title: "Career site", text: "The public page candidates apply on. No login needed." },
      { el: "a[href$='/hiring/new']", title: "Open a job", text: "Write the requirements one per line. The AI shortlist checks resumes against them.", roles: [HR] },
      { el: "a[href$='/talent']", title: "Fit and CTC check", text: "Drop in any resume to see if it suits Northwind, which roles fit and what CTC to offer.", roles: [HR] }
    ],
    "hiring.job": [
      { el: ".ai-strip", title: "AI shortlist", text: "The AI reads each resume against every requirement and quotes the line it used. It only suggests; a person moves candidates." },
      { el: ".kanban", title: "The pipeline", text: "Applied, shortlisted, interview, offer, hired or rejected. Tap a card to open the candidate." },
      { el: "#add", title: "Add a candidate", text: "For a resume that came by mail, a portal you check by hand, or a walk in.", roles: [HR] },
      { el: "#refer", title: "Refer a friend", text: "Know someone good? Add them and follow their progress on the Hiring page." }
    ],
    "hiring.candidate": [
      { el: ".stage-bar", title: "Move them along", text: "Managers can shortlist, interview or turn down. HR makes offers and hires." },
      { el: ".verdicts, .card", title: "AI screen", text: "Each requirement with the exact resume line it's based on. Quotes that aren't in the resume are thrown out." },
      { el: ".kw", title: "Keyword match", text: "A rough check in plain code, no AI. It can miss synonyms, so read the resume too." },
      { el: ".timeline", title: "Feedback", text: "Interview notes and every stage change, in order." }
    ],
    "hiring.talent": [
      { el: "#talent-form", title: "Drop in any resume", text: "PDF, Word or text. It doesn't have to be an applicant." },
      { el: ".fit-result", title: "The verdict", text: "Whether they suit Northwind, which roles fit, and a CTC range from what people in that role earn here." }
    ],
    "hiring.access": [
      { el: ".table.access", title: "Who sees what", text: "Every rule here is checked on the server, not just hidden in the menu. Your column is highlighted." }
    ],
    "pages.assistant": [
      { el: "form", title: "Ask about the policy", text: "The answer quotes the policy section it's from, or says it doesn't know." }
    ],
    "more.ask": [
      { el: "form", title: "Ask HR in your own words", text: "Say what you need and the AI fills the right form. Nothing is sent until you press its button." }
    ],
    "pages.screening_page": [
      { el: ".card", title: "Resume screening", text: "Checks the supplied resumes against the job, with a quote for every requirement." }
    ]
  };

  function localSeen(page) { try { return localStorage.getItem(KEY + page) === "1" || localStorage.getItem(KEY + "*") === "1"; } catch (e) { return false; } }
  function setLocal(page) { try { localStorage.setItem(KEY + page, "1"); } catch (e) { /* private mode */ } }
  function seen(page) {
    if (MODE === "account") return serverSeen.indexOf(page) >= 0 || serverSeen.indexOf("*") >= 0;
    return localSeen(page);
  }
  function markSeen(page) {
    setLocal(page);
    if (MODE !== "account") return;
    serverSeen.push(page);
    fetch("/api/tour/seen", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
                             body: JSON.stringify({ pages: [page] }) }).catch(function () { /* next page load retries */ });
  }

  function visible(el) { if (!el) return false; var r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; }
  function find(sel) {
    if (!sel) return null;
    var parts = sel.split(",");
    for (var i = 0; i < parts.length; i++) { var el = document.querySelector(parts[i].trim()); if (visible(el)) return el; }
    return null;
  }
  function stepsFor(page) {
    return (TOURS[page] || []).filter(function (s) {
      return (!s.roles || s.roles.indexOf(ROLE) >= 0) && (!s.el || find(s.el));
    });
  }

  var layer, spot, pop, steps, idx, target, running = false;
  function build() {
    layer = document.createElement("div"); layer.className = "tour-layer";
    spot = document.createElement("div"); spot.className = "tour-spot";
    pop = document.createElement("div"); pop.className = "tour-pop"; pop.setAttribute("role", "dialog"); pop.setAttribute("aria-live", "polite");
    layer.appendChild(spot); layer.appendChild(pop); document.body.appendChild(layer);
    layer.addEventListener("click", function (e) { if (e.target === layer) next(); });
    window.addEventListener("resize", place); window.addEventListener("scroll", place, true);
    document.addEventListener("keydown", function (e) {
      if (!running) return;
      if (e.key === "Escape") finish(); else if (e.key === "ArrowRight" || e.key === "Enter") next(); else if (e.key === "ArrowLeft") back();
    });
  }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function show() {
    var s = steps[idx];
    target = find(s.el);
    pop.innerHTML = '<span class="tour-count">' + (idx + 1) + " of " + steps.length + "</span>" +
      "<h3>" + esc(s.title) + "</h3><p>" + esc(s.text) + "</p>" +
      '<div class="tour-btns"><button type="button" class="tour-skip">Skip tour</button><span>' +
      (idx ? '<button type="button" class="btn small ghost tour-back">Back</button>' : "") +
      '<button type="button" class="btn small primary tour-next">' + (idx === steps.length - 1 ? "Done" : "Next") + "</button></span></div>";
    pop.querySelector(".tour-next").onclick = next;
    pop.querySelector(".tour-skip").onclick = finish;
    if (pop.querySelector(".tour-back")) pop.querySelector(".tour-back").onclick = back;
    layer.classList.toggle("centred", !target);
    if (target) target.scrollIntoView({ block: "center", behavior: "smooth" });
    pop.classList.remove("in"); void pop.offsetWidth; pop.classList.add("in");
    setTimeout(place, target ? 380 : 0); place();
    pop.querySelector(".tour-next").focus({ preventScroll: true });
  }
  function place() {
    if (!running) return;
    var vw = window.innerWidth, vh = window.innerHeight, pw = Math.min(360, vw - 24), ph = pop.offsetHeight || 180;
    pop.style.width = pw + "px";
    if (!target) {
      spot.style.cssText = "left:50%;top:50%;width:0;height:0";
      pop.style.left = (vw - pw) / 2 + "px"; pop.style.top = Math.max(12, (vh - ph) / 2) + "px"; return;
    }
    var r = target.getBoundingClientRect(), pad = 8;
    var top = Math.max(6, r.top - pad), left = Math.max(6, r.left - pad);
    var h = Math.min(r.height + pad * 2, vh - 12), w = Math.min(r.width + pad * 2, vw - 12);
    spot.style.cssText = "left:" + left + "px;top:" + top + "px;width:" + w + "px;height:" + h + "px";
    var below = top + h + 14, above = top - ph - 14, x = Math.min(Math.max(12, r.left), vw - pw - 12), y;
    if (below + ph < vh) y = below; else if (above > 12) y = above;
    else { y = Math.max(12, Math.min(vh - ph - 12, r.top)); x = r.right + 14 + pw < vw ? r.right + 14 : Math.max(12, r.left - pw - 14); }
    pop.style.left = x + "px"; pop.style.top = y + "px";
  }
  function next() { if (idx < steps.length - 1) { idx++; show(); } else finish(); }
  function back() { if (idx > 0) { idx--; show(); } }
  function finish() {
    running = false; layer.classList.remove("on"); document.body.classList.remove("touring");
    markSeen(PAGE);
  }
  function start(force) {
    steps = stepsFor(PAGE);
    if (!steps.length) { if (force && window.nwToast) window.nwToast("This page has no tour yet.", "ok"); return; }
    if (!force && seen(PAGE)) return;
    if (!layer) build();
    idx = 0; running = true; layer.classList.add("on"); document.body.classList.add("touring"); show();
  }

  var btn = document.querySelector("[data-tour-start]");
  if (btn) btn.addEventListener("click", function () { start(true); });
  /* start after the page's entry animation, and not on top of a confirm dialog */
  window.addEventListener("load", function () { setTimeout(function () { if (!document.querySelector("dialog[open]")) start(false); }, 900); });
})();
