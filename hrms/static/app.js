/* Small progressive enhancements. The portal works fully without this file:
   forms post normally and the server does every check. This only adds motion,
   toasts, a confirm dialog, loading states, a calendar picker for leave and WFH, and confetti. */
(function () {
  "use strict";
  var root = document.documentElement;
  root.classList.add("js");
  var calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var $$ = function (sel, el) { return Array.prototype.slice.call((el || document).querySelectorAll(sel)); };

  var ICONS = {
    ok: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5L20 7"/></svg>',
    error: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"><path d="M12 7v6M12 17h.01"/></svg>'
  };

  /* ---------------------------------------------------------------- toasts */
  window.nwToast = function (text, kind) { toast(text, kind); };
  function toast(text, kind) {
    var box = document.getElementById("toasts");
    if (!box) { box = document.createElement("div"); box.id = "toasts"; box.setAttribute("aria-live", "polite"); document.body.appendChild(box); }
    var t = document.createElement("div");
    t.className = "toast " + (kind === "error" ? "error" : kind === "celebrate" ? "celebrate" : "ok");
    t.setAttribute("role", kind === "error" ? "alert" : "status");
    var icon = document.createElement("span"); icon.className = "ti"; icon.innerHTML = ICONS[kind === "error" ? "error" : "ok"];
    var msg = document.createElement("span"); msg.textContent = text;
    var close = document.createElement("button"); close.type = "button"; close.setAttribute("aria-label", "Close"); close.textContent = "\u00d7";
    t.appendChild(icon); t.appendChild(msg); t.appendChild(close);
    box.appendChild(t);
    var gone = function () { t.classList.add("out"); setTimeout(function () { t.remove(); }, 350); };
    close.addEventListener("click", gone);
    setTimeout(gone, kind === "error" ? 7000 : 4200);
  }
  window.hrmsToast = toast;
  $$(".main > .flash, .glass .flash.ok").forEach(function (f) { toast(f.textContent.trim(), f.classList.contains("error") ? "error" : f.classList.contains("celebrate") ? "celebrate" : "ok"); });

  /* ---------------------------------------------------------------- phone tables: label each cell */
  $$("table.stack").forEach(function (t) {
    var heads = $$("thead th", t).map(function (th) { return th.textContent.trim(); });
    $$("tbody tr", t).forEach(function (tr) {
      var i = 0;
      $$("td", tr).forEach(function (td) { if (!td.hasAttribute("data-l")) td.setAttribute("data-l", heads[i] || ""); i += td.colSpan || 1; });
    });
  });

  /* ---------------------------------------------------------------- entrance */
  var reveal = $$("[data-reveal]");
  reveal.forEach(function (el, i) {
    setTimeout(function () { el.classList.add("revealed"); }, calm ? 0 : 60 + i * 70);
  });
  var auth = document.querySelector(".auth");
  if (auth) requestAnimationFrame(function () { requestAnimationFrame(function () { auth.classList.add("in"); }); });

  /* ---------------------------------------------------------------- page leave + progress bar */
  var bar = document.createElement("div"); bar.id = "progress"; document.body.appendChild(bar);
  function startProgress() { bar.style.opacity = "1"; bar.style.width = "30%"; setTimeout(function () { bar.style.width = "75%"; }, 250); }
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[href]");
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || a.target) return;
    var href = a.getAttribute("href");
    if (!href || href.charAt(0) === "#" || a.origin !== location.origin) return;
    e.preventDefault();
    startProgress();
    document.body.classList.add("leaving");
    setTimeout(function () { location.href = a.href; }, calm ? 0 : 170);
  });
  window.addEventListener("pageshow", function () { document.body.classList.remove("leaving"); bar.style.width = "0"; bar.style.opacity = "0"; });

  /* ---------------------------------------------------------------- profile photo: upload as soon as one is picked */
  $$("[data-photo-input]").forEach(function (inp) {
    inp.addEventListener("change", function () {
      var f = inp.files && inp.files[0];
      if (!f) return;
      if (f.size > 2 * 1024 * 1024) { toast("The photo must be under 2 MB.", "error"); inp.value = ""; return; }
      inp.closest("form").submit();
    });
  });

  /* ---------------------------------------------------------------- phone menu drawer */
  (function () {
    var side = document.querySelector(".side"), btn = document.querySelector("[data-nav-toggle]");
    if (!side || !btn) return;
    function set(open) {
      side.classList.toggle("open", open); document.body.classList.toggle("nav-open", open);
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      btn.setAttribute("aria-label", open ? "Close the menu" : "Open the menu");
    }
    btn.addEventListener("click", function () { set(!side.classList.contains("open")); });
    $$("[data-nav-close]").forEach(function (el) { el.addEventListener("click", function () { set(false); }); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") set(false); });
    window.addEventListener("resize", function () { if (window.innerWidth > 980) set(false); });
  })();

  /* ---------------------------------------------------------------- tables on small screens */
  /* stacked tables get a label per cell from the header; other wide tables scroll sideways */
  $$("table.table").forEach(function (t) {
    var heads = $$("thead th", t).map(function (th) { return th.textContent.trim(); });
    if (t.classList.contains("stack")) {
      $$("tbody tr", t).forEach(function (tr) {
        $$("td", tr).forEach(function (td, i) { if (!td.hasAttribute("data-l") && heads[i]) td.setAttribute("data-l", heads[i]); });
      });
    } else if (!t.closest(".table-scroll")) {
      var wrap = document.createElement("div"); wrap.className = "table-scroll";
      t.parentNode.insertBefore(wrap, t); wrap.appendChild(t);
    }
  });

  /* ---------------------------------------------------------------- selects that save on change (shift) */
  $$("[data-autosubmit]").forEach(function (sel) {
    sel.addEventListener("change", function () { sel.closest("form").submit(); });
  });

  /* ---------------------------------------------------------------- live clock on the attendance card */
  $$("[data-live-clock]").forEach(function (el) {
    var tz = document.documentElement.getAttribute("data-tz") || "Asia/Kolkata";
    function tick() {
      try { el.textContent = new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: tz }); }
      catch (err) { el.textContent = new Date().toTimeString().slice(0, 8); }
    }
    tick(); setInterval(tick, 1000);
  });

  /* ---------------------------------------------------------------- count up numbers */
  function inr(n) {   /* 173625 -> 1,73,625 (Indian grouping) */
    var s = String(Math.abs(n)), head = s.slice(0, -3), tail = s.slice(-3), parts = [];
    while (head.length > 2) { parts.unshift(head.slice(-2)); head = head.slice(0, -2); }
    if (head) parts.unshift(head);
    return (n < 0 ? "-" : "") + (parts.length ? parts.join(",") + "," : "") + tail;
  }
  $$("[data-count]").forEach(function (el) {
    var end = parseFloat(el.getAttribute("data-count")) || 0;
    var prefix = el.getAttribute("data-prefix") || "", money = el.hasAttribute("data-prefix");
    var fmt = function (v) { return prefix + (money ? inr(v) : String(v)); };
    if (calm || end === 0) { el.textContent = fmt(end); return; }
    var t0 = null, dur = 900;
    el.textContent = fmt(0);
    function step(t) {
      if (!t0) t0 = t;
      var p = Math.min(1, (t - t0) / dur), eased = 1 - Math.pow(1 - p, 3);
      el.textContent = fmt(Math.round(end * eased));
      if (p < 1) requestAnimationFrame(step);
    }
    setTimeout(function () { requestAnimationFrame(step); }, 200);
  });

  /* ---------------------------------------------------------------- charts: bars, donut, gauges */
  setTimeout(function () {
    $$("[data-w]").forEach(function (el) { el.style.width = el.getAttribute("data-w") + "%"; });
    $$("[data-dash]").forEach(function (el) { el.style.strokeDasharray = el.getAttribute("data-dash"); });
    $$("[data-offset]").forEach(function (el) { el.style.strokeDashoffset = el.getAttribute("data-offset"); });
  }, calm ? 0 : 250);

  /* ---------------------------------------------------------------- 3D tilt on hover */
  if (!calm && window.matchMedia("(hover: hover)").matches) {
    $$("[data-tilt]").forEach(function (el) {
      el.addEventListener("mousemove", function (e) {
        var r = el.getBoundingClientRect();
        var x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
        var max = parseFloat(el.getAttribute("data-tilt")) || 7;
        el.style.transform = "rotateX(" + (-y * max) + "deg) rotateY(" + (x * max) + "deg) translateY(-3px)";
      });
      el.addEventListener("mouseleave", function () { el.style.transform = ""; });
    });
  }

  /* ---------------------------------------------------------------- button ripple */
  document.addEventListener("pointerdown", function (e) {
    var b = e.target.closest && e.target.closest(".btn");
    if (!b || calm || b.disabled) return;
    var r = b.getBoundingClientRect(), s = Math.max(r.width, r.height);
    var rip = document.createElement("span"); rip.className = "rip";
    rip.style.width = rip.style.height = s + "px";
    rip.style.left = (e.clientX - r.left - s / 2) + "px"; rip.style.top = (e.clientY - r.top - s / 2) + "px";
    b.appendChild(rip); setTimeout(function () { rip.remove(); }, 650);
  });

  /* ---------------------------------------------------------------- confirm dialog and loading states */
  var dlg = null;
  function ask(title, text, danger) {
    return new Promise(function (resolve) {
      if (!window.HTMLDialogElement) { resolve(window.confirm(text)); return; }
      if (!dlg) {
        dlg = document.createElement("dialog");
        dlg.innerHTML = '<h2></h2><p></p><div class="actions"><button type="button" class="btn ghost" value="no">Keep it</button><button type="button" class="btn primary" value="yes">Yes, go ahead</button></div>';
        document.body.appendChild(dlg);
      }
      dlg.querySelector("h2").textContent = title;
      dlg.querySelector("p").textContent = text;
      var yes = dlg.querySelector('[value="yes"]');
      yes.className = "btn " + (danger ? "danger" : "primary");
      var done = function (v) { dlg.close(); resolve(v); };
      yes.onclick = function () { done(true); };
      dlg.querySelector('[value="no"]').onclick = function () { done(false); };
      dlg.oncancel = function () { resolve(false); };
      dlg.showModal();
      yes.focus();
    });
  }
  function busy(form) {
    var btn = form.querySelector("button[type=submit], button:not([type])");
    if (btn && !btn.querySelector(".spin")) {
      btn.disabled = true;
      var s = document.createElement("span"); s.className = "spin"; btn.insertBefore(s, btn.firstChild);
    }
    var target = form.getAttribute("data-loading");
    if (target) { var el = document.getElementById(target); if (el) el.classList.add("loading"); }
    startProgress();
  }
  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (form.hasAttribute("data-confirm") && !form.__ok) {
      e.preventDefault();
      ask(form.getAttribute("data-confirm-title") || "Are you sure?", form.getAttribute("data-confirm"), form.hasAttribute("data-danger"))
        .then(function (yes) { if (yes) { form.__ok = true; busy(form); form.submit(); } });
      return;
    }
    if (!e.defaultPrevented) busy(form);
  });
  window.addEventListener("pageshow", function () {
    $$("button .spin").forEach(function (s) { var b = s.parentNode; s.remove(); b.disabled = false; });
    $$(".loading").forEach(function (el) { el.classList.remove("loading"); });
  });

  /* ---------------------------------------------------------------- show / hide password */
  $$("[data-pw]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var input = document.getElementById(btn.getAttribute("data-pw"));
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.textContent = show ? "Hide" : "Show";
    });
  });

  /* ---------------------------------------------------------------- demo login rows */
  $$("[data-demo]").forEach(function (row) {
    row.addEventListener("click", function () {
      var f = document.getElementById("login-form");
      f.querySelector("[name=email]").value = row.getAttribute("data-demo");
      f.querySelector("[name=password]").value = row.getAttribute("data-pass");
      busy(f); f.submit();
    });
  });

  /* ---------------------------------------------------------------- attendance: mark everyone */
  $$("[data-mark-all]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var v = btn.getAttribute("data-mark-all");
      $$('.seg input[value="' + v + '"]:not(:disabled)').forEach(function (r) { r.checked = true; });
      toast("Everyone set to " + btn.textContent.trim().toLowerCase() + ". Press Save to keep it.", "ok");
    });
  });

  /* ---------------------------------------------------------------- policy assistant: sample questions */
  $$("[data-q]").forEach(function (b) {
    b.addEventListener("click", function () {
      var ta = document.querySelector(".ask textarea");
      if (ta && !ta.disabled) { ta.value = b.getAttribute("data-q"); ta.focus(); }
    });
  });

  /* ---------------------------------------------------------------- confetti for good news */
  function confetti() {
    if (calm) return;
    var c = document.createElement("canvas"); c.id = "confetti"; document.body.appendChild(c);
    var ctx = c.getContext("2d"), W = c.width = innerWidth, H = c.height = innerHeight;
    var colors = ["#ff9a3d", "#ff5a4e", "#ffb547", "#1c9b72", "#e83e6b", "#ffffff"];
    var bits = [];
    for (var i = 0; i < 140; i++) bits.push({ x: W / 2 + (Math.random() - .5) * 160, y: H * .35, vx: (Math.random() - .5) * 14,
      vy: -Math.random() * 14 - 4, r: Math.random() * 6 + 3, c: colors[i % colors.length], a: Math.random() * 6, s: (Math.random() - .5) * .4 });
    var t0 = performance.now();
    (function frame(t) {
      ctx.clearRect(0, 0, W, H);
      bits.forEach(function (b) { b.vy += .35; b.vx *= .99; b.x += b.vx; b.y += b.vy; b.a += b.s;
        ctx.save(); ctx.translate(b.x, b.y); ctx.rotate(b.a); ctx.fillStyle = b.c; ctx.fillRect(-b.r / 2, -b.r / 4, b.r, b.r / 2); ctx.restore(); });
      if (t - t0 < 2600) requestAnimationFrame(frame); else c.remove();
    })(t0);
  }
  window.hrmsConfetti = confetti;
  if (document.querySelector(".main > .flash.celebrate, .pub-main .flash.celebrate")) setTimeout(confetti, 250);

  /* ---------------------------------------------------------------- calendar picker (leave and WFH) */
  $$("[data-picker]").forEach(function (form) {
    var P; try { P = JSON.parse(form.getAttribute("data-picker")); } catch (e) { return; }
    var mode = form.getAttribute("data-mode");
    var grid = form.querySelector("[data-pk-grid]"), title = form.querySelector("[data-pk-title]");
    var inStart = form.querySelector("[data-pk-start]"), inEnd = form.querySelector("[data-pk-end]");
    var warnBox = form.querySelector("[data-pk-warn]"), okBox = form.querySelector("[data-pk-ok]");
    var ring = form.querySelector("[data-pk-ring]"), left = form.querySelector("[data-pk-left]");
    var daysEl = form.querySelector("[data-pk-days]"), rangeEl = form.querySelector("[data-pk-range]");
    var forSel = form.querySelector("[data-pk-for]"), noteBox = form.querySelector("[data-pk-note]");
    var halfBox = form.querySelector("[data-half-box]"), typeNote = form.querySelector("[data-type-note]");
    var typePick = form.querySelector(".type-pick"), moreBtn = form.querySelector("[data-more-types]");
    var C = 238.76, MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];
    var iso = function (d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); };
    var parse = function (v) { if (!v) return null; var p = v.split("-"); return new Date(+p[0], +p[1] - 1, +p[2]); };
    var today = parse(P.today), join = parse(P.join_date);
    var start = parse(inStart.value), end = inEnd ? parse(inEnd.value) : null, hover = null;
    var view = new Date((start || today).getFullYear(), (start || today).getMonth(), 1);
    var wfhSet = {}; (P.wfh || []).forEach(function (d) { wfhSet[d] = 1; });
    (P.wfh_half || []).forEach(function (d) { wfhSet[d] = 0.5; });
    var isWeekend = function (d) { var w = d.getDay(); return w === 0 || w === 6; };
    var takenBy = function (k) { for (var i = 0; i < (P.taken || []).length; i++) { var t = P.taken[i]; if (t.start_date <= k && k <= t.end_date) return t; } return null; };
    var type = function () { var r = form.querySelector("[name=leave_type]:checked"); return r ? r.value : "casual"; };
    var forSelf = function () { return !forSel || forSel.value === forSel.options[0].value; };

    function range() {
      if (!start) return [];
      var a = start, b = end || (hover && hover >= start ? hover : start), out = [], d = new Date(a);
      while (d <= b && out.length < 400) { out.push(new Date(d)); d.setDate(d.getDate() + 1); }
      return out;
    }
    function draw() {
      title.textContent = MONTHS[view.getMonth()] + " " + view.getFullYear();
      var html = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"].map(function (h) { return '<div class="h">' + h + "</div>"; }).join("");
      var first = new Date(view), lead = (first.getDay() + 6) % 7;
      for (var i = 0; i < lead; i++) html += '<div class="pk-day blank"></div>';
      var sel = {}; range().forEach(function (d) { sel[iso(d)] = 1; });
      var dcount = new Date(view.getFullYear(), view.getMonth() + 1, 0).getDate();
      for (var n = 1; n <= dcount; n++) {
        var d = new Date(view.getFullYear(), view.getMonth(), n), k = iso(d), cls = ["pk-day"], lab = "";
        var hol = P.holidays[k], tk = mode === "leave" ? takenBy(k) : (wfhSet[k] ? 1 : null);
        if (isWeekend(d)) { cls.push("off"); }
        if (hol) { cls.push("hol"); lab = hol; }
        if (!hol && P.optional && P.optional[k]) { cls.push("opt"); lab = "Optional"; }
        if (tk) { cls.push("taken"); lab = mode === "leave" ? (tk.status === "pending" ? "Pending" : "Booked") : "Requested"; }
        if (mode === "wfh" && !tk && takenBy(k)) { cls.push("taken"); lab = "On leave"; }
        if (d < today) cls.push("past");
        if (k === P.today) cls.push("today");
        if (sel[k]) cls.push("in");
        if ((start && k === iso(start)) || (end && k === iso(end))) cls.push("edge");
        html += '<button type="button" class="' + cls.join(" ") + '" data-d="' + k + '" aria-label="' + d.toDateString() + (lab ? ", " + lab : "") + '"' + (lab ? ' title="' + lab.replace(/[<>&"]/g, "") + '"' : "") + (sel[k] ? ' aria-pressed="true"' : "") + ">" + n + (lab ? "<small>" + lab.replace(/[<>&"]/g, "") + "</small>" : "") + "</button>";
      }
      grid.innerHTML = html;
      update();
    }
    function show(el, text) { el.textContent = text || ""; el.classList.toggle("show", !!text); }
    function setRing(value, max) {
      var frac = max > 0 ? Math.max(0, Math.min(1, value / max)) : 0;
      ring.style.strokeDashoffset = String(C * (1 - frac));
      left.textContent = String(Math.max(0, value));
    }
    function update() {
      var warn = "", ok = "";
      if (mode === "wfh") {
        var perWeek = P.per_week || 2, lw = perWeek;
        if (start) {
          var k = iso(start), mon = new Date(start); mon.setDate(mon.getDate() - ((mon.getDay() + 6) % 7));
          var used = 0; for (var i = 0; i < 7; i++) { var x = new Date(mon); x.setDate(mon.getDate() + i); used += wfhSet[iso(x)] || 0; }
          var hs = form.querySelector("[name=half]:checked"), need = hs && hs.value ? 0.5 : 1;
          lw = perWeek - used;
          var probationEnd = new Date(join); probationEnd.setDate(probationEnd.getDate() + (P.probation_days || 30));
          if (isWeekend(start)) warn = "That's a weekend, so there's nothing to request.";
          else if (P.holidays[k]) warn = "That's a company holiday (" + P.holidays[k] + ").";
          else if (wfhSet[k]) warn = "You already asked to work from home that day.";
          else if (takenBy(k)) warn = "You have leave on that day.";
          else if (start < probationEnd) warn = "New joiners work from the office for their first month.";
          else if (lw < need) warn = "You already have " + used + " work from home days that week. The limit is " + perWeek + ".";
          else ok = "Looks good. After this you'll have " + (lw - need) + " left that week.";
          daysEl.textContent = start.toDateString().slice(0, 10);
          setRing(Math.max(0, lw - (warn ? 0 : need)), perWeek);
        } else { setRing(perWeek, perWeek); }
        rangeEl.textContent = start ? "Days left that week after this one" : "Pick a day on the calendar";
        show(warnBox, warn); show(okBox, warn ? "" : ok);
        return;
      }
      var t = type(), X = (P.types || {})[t];
      var halfSel = form.querySelector("[name=half]:checked"), half = halfSel ? halfSel.value : "";
      var canHalf = (P.half_types || []).indexOf(t) >= 0 && (!end || !start || iso(end) === iso(start));
      if (halfBox) halfBox.classList.toggle("hidden", !canHalf);
      if (!canHalf) half = "";
      var days;
      if (X && X.only_optional) days = range().filter(function (d) { return P.optional && P.optional[iso(d)]; }).length;
      else if (X && X.days === "calendar") days = range().length;
      else days = range().filter(function (d) { return !isWeekend(d) && !P.holidays[iso(d)]; }).length;
      if (half && days) days = 0.5;
      var avail = X ? X.left : (t === "sick" ? P.sick_left : (start && start.getFullYear() === P.year ? P.casual_room[String(start.getMonth() + 1)] : P.casual_room[String(today.getMonth() + 1)]));
      var ent = X ? Math.max(X.left || 1, 1) : (P.entitlement[t] || 1);
      var label = X ? X.label.toLowerCase() : t;
      if (typeNote) typeNote.textContent = X ? X.note : (t === "casual" ? "Needs 3 working days' notice. One day is credited each month." : "Over 2 days in a row needs a doctor's note.");
      if (start) {
        var b = end || start, skipped = range().length - days;
        var unit = X && X.days === "calendar" ? " day" : " working day";
        daysEl.textContent = days + (days === 1 ? unit : unit + "s");
        rangeEl.textContent = start.toDateString().slice(4, 10) + (iso(b) !== iso(start) ? " to " + b.toDateString().slice(4, 10) : "") + (skipped ? " · " + skipped + " weekend or holiday day" + (skipped === 1 ? "" : "s") + " skipped" : "");
        var clash = null; range().some(function (d) { clash = takenBy(iso(d)); return !!clash; });
        if (start < join) warn = "That's before your joining date.";
        else if (b.getFullYear() !== start.getFullYear() && !(X && X.days === "calendar")) warn = "A request can't cross into a new year. Split it into two.";
        else if (X && X.only_optional && days < range().length) warn = "Pick dates from the optional holiday list. They're marked Optional on the calendar.";
        else if (days === 0) warn = "These dates are only weekends or holidays, so no leave is needed.";
        else if (clash) warn = "These dates overlap your " + clash.status + " " + clash.leave_type + " leave (" + clash.start_date + " to " + clash.end_date + ").";
        else if (t === "casual" && forSelf() && P.casual_earliest && iso(start) < P.casual_earliest) warn = "Casual leave needs 3 working days' notice, so the earliest start is " + parse(P.casual_earliest).toDateString().slice(0, 10) + ". If you're unwell pick sick leave, and for an emergency today pick leave without pay.";
        else if (X && X.per_request && days > X.per_request) warn = X.label + " leave is up to " + X.per_request + " days at a time. This is " + days + ".";
        else if (forSelf() && avail != null && start.getFullYear() === P.year && days > avail) warn = "Not enough " + label + " leave: this needs " + days + ", and " + avail + " can be booked" + (X ? "." : " for " + MONTHS[start.getMonth()] + (t === "casual" ? " (casual lands 1 a month)." : "."));
        else if (avail == null) ok = "Looks good. This leave is unpaid, so it's cut from that month's pay.";
        else ok = forSelf() ? "Looks good. You'll have " + Math.max(0, avail - days) + " " + label + " day" + (avail - days === 1 ? "" : "s") + " left after this." : "The server will check their balance when you send it.";
        if (!warn && t === "sick" && days > (P.note_after || 2)) ok += " Attach a doctor's note, since this is more than " + (P.note_after || 2) + " days.";
        if (!warn && P.holiday_years && P.holiday_years.indexOf(start.getFullYear()) < 0) ok += " The " + start.getFullYear() + " holiday list isn't out yet, so every weekday counts.";
        if (avail == null) { setRing(1, 1); left.textContent = "-"; }
        else setRing(forSelf() ? Math.max(0, avail - (warn ? 0 : days)) : avail, ent);
      } else {
        daysEl.textContent = "0 days"; rangeEl.textContent = "Tap a start day, then an end day";
        if (avail == null) { setRing(1, 1); left.textContent = "-"; } else setRing(avail, ent);
      }
      show(warnBox, warn); show(okBox, warn ? "" : ok);
      if (noteBox) noteBox.classList.toggle("show", t === "sick");
    }
    grid.addEventListener("click", function (e) {
      var b = e.target.closest("[data-d]"); if (!b) return;
      var d = parse(b.getAttribute("data-d"));
      if (mode === "wfh" || !start || end || d < start) { start = d; end = null; }
      else { end = d; }
      if (mode !== "wfh" && end && iso(end) === iso(start)) end = null;
      inStart.value = iso(start); if (inEnd) inEnd.value = end ? iso(end) : "";
      draw();
    });
    grid.addEventListener("mouseover", function (e) {
      var b = e.target.closest("[data-d]"); if (!b || mode === "wfh" || !start || end) return;
      /* redraw only when the pointer moves to another day: redrawing under the pointer on every
         mouseover replaced the button between press and release, so the end day's click was lost */
      var k = b.getAttribute("data-d");
      if (hover && iso(hover) === k) return;
      hover = parse(k); draw();
    });
    grid.addEventListener("mouseleave", function () { if (hover) { hover = null; draw(); } });
    form.querySelector("[data-pk-prev]").addEventListener("click", function () { view.setMonth(view.getMonth() - 1); draw(); });
    form.querySelector("[data-pk-next]").addEventListener("click", function () { view.setMonth(view.getMonth() + 1); draw(); });
    $$("[name=leave_type]", form).forEach(function (r) { r.addEventListener("change", update); });
    $$("[name=half]", form).forEach(function (r) { r.addEventListener("change", update); });
    if (moreBtn && typePick) moreBtn.addEventListener("click", function () {
      var all = typePick.classList.toggle("all");
      moreBtn.textContent = all ? "Show fewer" : "Show all leave types";
    });
    if (forSel) forSel.addEventListener("change", update);
    [inStart, inEnd].forEach(function (inp) { if (inp) inp.addEventListener("change", function () {
      start = parse(inStart.value); end = inEnd ? parse(inEnd.value) : null;
      if (start) view = new Date(start.getFullYear(), start.getMonth(), 1);
      draw();
    }); });
    draw();
  });
})();

/* ---------------------------------------------------------------- holiday changes for some people */
(function () {
  const f = document.querySelector("[data-hol-change]");
  if (!f) return;
  const sel = f.querySelector("[data-hol-date]"), other = f.querySelector("[data-hol-other]");
  const nameBox = f.querySelector("[data-hol-name]"), picked = f.querySelector("[data-picked]");
  function sync() {
    const useOther = !sel.value;
    other.disabled = !useOther; other.hidden = !useOther; sel.name = useOther ? "" : "date";
    const off = f.querySelector("input[name=action]:checked").value === "off";
    nameBox.hidden = !off;
    const who = f.querySelector("input[name=target]:checked").value;
    f.querySelectorAll("[data-hol-for]").forEach(b => { b.hidden = b.dataset.holFor !== who; });
    picked.textContent = f.querySelectorAll("input[name=employee_ids]:checked").length + " picked";
  }
  f.addEventListener("change", sync);
  const filter = f.querySelector("[data-people-filter]");
  filter && filter.addEventListener("input", () => {
    const q = filter.value.trim().toLowerCase();
    f.querySelectorAll(".people-pick label").forEach(l => { l.hidden = q && !l.dataset.name.includes(q); });
  });
  sync();
})();

/* ---------------------------------------------------------------- print buttons (no inline handlers, for the CSP) */
document.addEventListener("click", function (e) {
  var b = e.target.closest && e.target.closest("[data-print]");
  if (b) { e.preventDefault(); window.print(); }
});

/* ---------------------------------------------------------------- 3D moments: sent, approved, wish, goal */
window.nwMomentCss = function (kind) {
  if (!kind) return;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  var COLORS = ["#ff8a3d", "#e8456b", "#1f9d76", "#f0a33a", "#ffd166", "#c2410c"];
  var stage = document.createElement("div");
  stage.className = "moment m-" + kind;
  stage.setAttribute("aria-hidden", "true");
  var scene = {
    sent: '<div class="m-plane"><i class="w1"></i><i class="w2"></i><i class="body"></i></div><div class="m-trail"></div><b class="m-word">Sent</b>',
    approved: '<div class="m-coin"><i class="f front"><svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></i><i class="f back"></i><i class="edge"></i></div><b class="m-word">Approved</b>',
    wish: '<div class="m-gift"><i class="lid"></i><i class="bow"></i><i class="box"><i class="ribbon"></i></i></div><b class="m-word">Wishes sent</b>',
    goal: '<div class="m-star"><svg viewBox="0 0 24 24"><path d="M12 2.5l2.9 6 6.6.9-4.8 4.6 1.2 6.5L12 17.4l-5.9 3.1 1.2-6.5L2.5 9.4l6.6-.9z"/></svg></div><b class="m-word">Goal done</b>'
  }[kind];
  if (!scene) return;
  stage.innerHTML = scene;
  var n = kind === "sent" ? 10 : 26;
  for (var i = 0; i < n; i++) {
    var c = document.createElement("span");
    c.className = kind === "wish" && i % 3 === 0 ? "bit heart" : "bit";
    var a = Math.random() * Math.PI * 2, d = 90 + Math.random() * 140;
    c.style.setProperty("--x", Math.round(Math.cos(a) * d) + "px");
    c.style.setProperty("--y", Math.round(Math.sin(a) * d * 0.8 - 60) + "px");
    c.style.setProperty("--r", Math.round(Math.random() * 720 - 360) + "deg");
    c.style.setProperty("--d", (Math.random() * 0.25).toFixed(2) + "s");
    c.style.background = c.className.indexOf("heart") > -1 ? "" : COLORS[i % COLORS.length];
    stage.appendChild(c);
  }
  document.body.appendChild(stage);
  setTimeout(function () { stage.classList.add("out"); }, 1700);
  setTimeout(function () { stage.remove(); }, 2200);
};
window.nwMoment = window.nwMoment || window.nwMomentCss;   // moments3d.js replaces this with the 3D version
setTimeout(function () {                                     // if the 3D file never loaded, play the simple one
  if (!window.__moment3d) window.nwMomentCss((document.body.getAttribute("data-moment") || "").replace("wfh_", ""));
}, 1500);

/* ---------------------------------------------------------------- finance: the entry form shows the fields for its kind */
(function () {
  var form = document.querySelector("[data-fin-entry]");
  if (!form) return;
  function sync() {
    var kind = (form.querySelector("input[name=kind]:checked") || {}).value || "expense";
    form.querySelectorAll("[data-show]").forEach(function (el) {
      var on = el.getAttribute("data-show").split(" ").indexOf(kind) >= 0;
      el.hidden = !on;
      el.querySelectorAll("select,input").forEach(function (i) { i.disabled = !on; });
    });
    form.querySelectorAll("[data-when]").forEach(function (el) {
      var on = el.getAttribute("data-when").split(" ").indexOf(kind) >= 0;
      if (el.tagName === "OPTGROUP") { el.hidden = !on; el.disabled = !on; } else el.hidden = !on;
    });
    var sel = form.querySelector("select[name=account_id]");
    if (sel && sel.selectedOptions[0] && sel.selectedOptions[0].parentNode.disabled) {
      var first = sel.querySelector("optgroup:not([disabled]) option"); if (first) sel.value = first.value;
    }
  }
  form.addEventListener("change", sync); sync();
})();
