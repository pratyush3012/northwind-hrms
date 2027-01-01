/* Small progressive enhancements. The portal works fully without this file:
   forms post normally and the server does every check. This only adds motion,
   toasts, a confirm dialog, loading states and a live leave day counter. */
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
  function toast(text, kind) {
    var box = document.getElementById("toasts");
    if (!box) { box = document.createElement("div"); box.id = "toasts"; box.setAttribute("aria-live", "polite"); document.body.appendChild(box); }
    var t = document.createElement("div");
    t.className = "toast " + (kind === "error" ? "error" : "ok");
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
  $$(".main > .flash, .glass .flash.ok").forEach(function (f) { toast(f.textContent.trim(), f.classList.contains("error") ? "error" : "ok"); });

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

  /* ---------------------------------------------------------------- count up numbers */
  $$("[data-count]").forEach(function (el) {
    var end = parseFloat(el.getAttribute("data-count")) || 0;
    if (calm || end === 0) { el.textContent = String(end); return; }
    var t0 = null, dur = 900;
    el.textContent = "0";
    function step(t) {
      if (!t0) t0 = t;
      var p = Math.min(1, (t - t0) / dur), eased = 1 - Math.pow(1 - p, 3);
      el.textContent = String(Math.round(end * eased));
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

  /* ---------------------------------------------------------------- leave form: live day count */
  var lf = document.querySelector("[data-holidays]");
  if (lf) {
    var hol = {};
    try { JSON.parse(lf.getAttribute("data-holidays")).forEach(function (h) { hol[h.date] = h.name; }); } catch (err) { /* keep going without */ }
    var out = document.getElementById("live-count");
    var s = lf.querySelector("[name=start_date]"), en = lf.querySelector("[name=end_date]");
    var iso = function (d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); };
    var parse = function (v) { var p = v.split("-"); return new Date(+p[0], +p[1] - 1, +p[2]); };
    var update = function () {
      if (!s.value) { out.hidden = true; return; }
      var a = parse(s.value), b = parse(en.value || s.value);
      out.hidden = false; out.classList.remove("err");
      if (b < a) { out.classList.add("err"); out.innerHTML = "<span>The end date is before the start date.</span>"; return; }
      var n = 0, skipped = [], d = new Date(a);
      while (d <= b && n < 400) {
        var k = iso(d), wd = d.getDay();
        if (wd === 0 || wd === 6) { /* weekend */ }
        else if (hol[k]) skipped.push(hol[k]);
        else n++;
        d.setDate(d.getDate() + 1);
      }
      var b1 = document.createElement("b"); b1.textContent = n;
      var t = document.createElement("span");
      t.textContent = (n === 1 ? "working day" : "working days") + (skipped.length ? ". Skipping " + skipped.join(", ") + " and weekends." : ". Weekends aren't counted.");
      if (n === 0) { out.classList.add("err"); t.textContent = "No working days in these dates, so there's nothing to apply for."; }
      out.innerHTML = ""; out.appendChild(b1); out.appendChild(t);
    };
    s.addEventListener("input", update); en.addEventListener("input", update); update();
  }
})();
