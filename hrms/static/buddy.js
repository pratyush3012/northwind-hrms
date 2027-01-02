/* Sonu, the portal helper. On a phone he waits in a corner; on a bigger screen he wanders along the
   bottom of the page and plays with something for the season or festival (sonu3d.js draws him in 3D).
   He never covers what you click: he stops when your pointer comes near, and moves out of the way of
   fields you're typing in. */
(function () {
  var root = document.getElementById("buddy");
  if (!root) return;
  var me = root.querySelector(".buddy-me"), fx = root.querySelector(".buddy-fx");
  var chat = document.getElementById("buddy-chat"), log = chat.querySelector(".buddy-log");
  var form = chat.querySelector("[data-buddy-form]"), input = form.querySelector("input");
  var season = root.getAttribute("data-season");
  var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var wide = function () { return window.innerWidth >= 900; };
  var x = 0, y = 0, busy = false, hover = false, timer = null, flinging = false, justThrown = false, arrive = 0;

  /* ----------------------------------------------------------- moving around */
  function sideWidth() { var s = document.querySelector(".side, aside"); return s && wide() ? s.getBoundingClientRect().right : 0; }
  function place(nx, ny, secs) {
    var dx = nx - x;
    try { sessionStorage.setItem("sonuAt", JSON.stringify([nx / window.innerWidth, ny, window.innerHeight])); } catch (e) {}
    root.style.transition = "transform " + secs + "s cubic-bezier(.45,.05,.35,1)";
    root.style.transform = "translate3d(" + nx + "px," + ny + "px,0)";
    root.classList.toggle("facing-left", dx < 0);
    root.classList.toggle("walking", secs > 0.2);
    x = nx; y = ny;
    clearTimeout(arrive);
    arrive = setTimeout(function () {
      root.classList.remove("walking");
      // the page may have scrolled or changed while he walked: check the spot he arrived at
      if (!flinging && chat.hidden && clashes(x, y)) settle(0.6);
    }, secs * 1000 + 30);
  }
  /* never sit on something you might read or click: look at what's under his body before he stops */
  var TAKEN = "a,button,input,textarea,select,label,summary,[role=button],[role=tab],[role=link],.btn,.chip,img,svg,canvas,video,table";
  function hasText(el) {
    for (var n = el.firstChild; n; n = n.nextSibling) if (n.nodeType === 3 && n.nodeValue.trim()) return true;
    return false;
  }
  function takenAt(px, py) {
    if (px < 0 || py < 0 || px > window.innerWidth || py > window.innerHeight) return false;
    var els = document.elementsFromPoint(px, py);
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      if (root.contains(el) || chat.contains(el) || el.classList.contains("moment3d")) continue;
      if (el === document.body || el === document.documentElement) return false;
      return !!(el.closest(TAKEN) || hasText(el));
    }
    return false;
  }
  var TAB_W = 18, TAB_H = 64;
  function tabClash(nx, ny) {
    var n = 0;
    for (var cx = 0.15; cx <= 0.9; cx += 0.35)
      for (var cy = 0.05; cy <= 0.96; cy += 0.3) if (takenAt(nx + TAB_W * cx, ny + TAB_H * cy)) n++;
    return n;
  }
  // nowhere free for him: he steps off the screen and leaves a slim tab on the right edge, in the
  // page's margin, where it covers nothing. A tap on the tab still opens the chat.
  // on a phone or tablet the page runs edge to edge, so instead of a tab he moves into the top bar as a
  // small round button beside the menu, where he covers nothing
  var topbar = function () { return window.matchMedia("(max-width: 980px)").matches; };
  var head = null;
  function headButton() {
    if (head) return head;
    var bar = document.querySelector(".side"), tog = bar && bar.querySelector(".nav-toggle");
    if (!bar) return null;
    head = document.createElement("button");
    head.type = "button"; head.className = "sonu-head"; head.setAttribute("aria-label", "Ask Sonu, the portal helper");
    head.innerHTML = '<svg viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="22" r="13" fill="#ffb27a"/><path d="M7 19q13-16 26 0z" fill="#1f9d76"/>' +
      '<circle cx="20" cy="5.5" r="3" fill="#ff4f6d"/><circle cx="15.5" cy="23" r="1.8" fill="#2b1b16"/><circle cx="24.5" cy="23" r="1.8" fill="#2b1b16"/>' +
      '<path d="M16 28q4 3 8 0" stroke="#2b1b16" stroke-width="1.6" fill="none" stroke-linecap="round"/></svg>';
    head.addEventListener("click", function () { open(); });
    if (tog) bar.insertBefore(head, tog); else bar.appendChild(head);
    return head;
  }
  function setMode(s) {
    root.classList.toggle("peek", !!s.peek);
    var tuck = !!s.tuck;
    if (tuck) headButton();
    root.classList.toggle("tucked", tuck);
    document.body.classList.toggle("sonu-tucked", tuck);
    try { sessionStorage.setItem("sonuTuck", tuck ? "1" : "0"); } catch (e) {}
  }
  function tabSpot() {
    var tx = window.innerWidth - TAB_W, top = wide() ? 90 : 120, yy;
    for (yy = window.innerHeight - TAB_H - 16; yy >= top; yy -= 16) if (!tabClash(tx, yy)) return { x: tx, y: yy, peek: true };
    return { x: tx, y: window.innerHeight - TAB_H - 16, peek: true };
  }
  function clashes(nx, ny) {
    if (root.classList.contains("tucked")) return 0;
    return root.classList.contains("peek") ? tabClash(nx, ny) : bodyClash(nx, ny);
  }
  function bodyClash(nx, ny) {
    var w = wide() ? 96 : 70, h = wide() ? 150 : 110, n = 0;
    // his drawn body reaches a little above the button and stops short of its bottom
    for (var cx = 0.1; cx <= 0.91; cx += 0.2)
      for (var cy = -0.2; cy <= 0.71; cy += 0.13) if (takenAt(nx + w * cx, ny + h * cy)) n++;
    return n;
  }
  function freeSpot(preferX, random, maxRight) {
    var w = wide() ? 96 : 70, h = wide() ? 150 : 110, yy = window.innerHeight - h - (wide() ? 8 : 6);
    var left = sideWidth() + 12, right = Math.min(window.innerWidth - w - 8, maxRight || 1e9), best = null;
    var free = [];
    for (var cx = right; cx >= left; cx -= 24) {
      var c = bodyClash(cx, yy);
      if (!c) free.push(cx);
      if (!best || c < best.c) best = { x: cx, c: c };
    }
    if (free.length) {
      var pick = random ? free[Math.floor(Math.random() * free.length)]
        : free.reduce(function (a, b) { return Math.abs(b - preferX) < Math.abs(a - preferX) ? b : a; });
      return { x: pick, y: yy, peek: false };
    }
    return topbar() ? { x: right, y: yy, peek: false, tuck: true } : tabSpot();
  }
  function settle(secs) {
    if (flinging || !chat.hidden) return;
    var s = freeSpot(x, false);
    setMode(s);
    if (Math.abs(s.x - x) > 4 || Math.abs(s.y - y) > 4) place(s.x, s.y, secs === undefined ? Math.min(2, Math.abs(s.x - x) / 160 + 0.3) : secs);
  }
  window.__sonuSpot = function () { return { clash: clashes(x, y), x: x, y: y, spot: freeSpot(x, false) }; };
  function corner() {
    root.classList.add("docked");
    place(window.innerWidth - (wide() ? 104 : 80), window.innerHeight - (wide() ? 158 : 116), 0);
    [60, 900, 1900].forEach(function (ms) { setTimeout(function () { settle(0.8); }, ms); });   // the page slides in as it loads
  }
  function wander() {
    clearTimeout(timer);
    if (still || !wide() || busy || hover || flinging || document.hidden || !chat.hidden) {
      timer = setTimeout(wander, 3000); return;
    }
    root.classList.remove("docked");
    var spot = freeSpot(x, true);                                              // somewhere empty, picked at random
    var nx = spot.x, ny = spot.y;
    setMode(spot);
    var secs = Math.min(6, Math.max(2.2, Math.abs(nx - x) / 120));
    place(nx, ny, secs);
    timer = setTimeout(function () { play(); timer = setTimeout(wander, 2600 + Math.random() * 3000); }, secs * 1000 + 300);
  }
  me.addEventListener("pointerenter", function () { hover = true; root.classList.add("hover"); });
  me.addEventListener("pointerleave", function () { hover = false; root.classList.remove("hover"); });
  document.addEventListener("visibilitychange", function () { if (!document.hidden) wander(); });
  var scrollT = 0, scrollT2 = 0;
  window.addEventListener("scroll", function () {
    clearTimeout(scrollT);
    clearTimeout(scrollT2);
    scrollT = setTimeout(function () { if (!root.classList.contains("walking")) settle(); }, 220);
    // cards slide in as they scroll into view, so look again once they've settled
    scrollT2 = setTimeout(function () { if (!root.classList.contains("walking") && clashes(x, y)) settle(0.5); }, 900);
  }, { passive: true });
  var resizeT = 0;
  window.addEventListener("resize", function () {
    clearTimeout(resizeT);
    resizeT = setTimeout(function () {
      if (flinging) return;
      var w = wide() ? 96 : 70, h = wide() ? 150 : 110;
      if (x > window.innerWidth - w || y > window.innerHeight - 30) place(Math.min(x, window.innerWidth - w - 8), window.innerHeight - h - 8, 0);
      settle(0.6);
    }, 250);
  });

  /* ----------------------------------------------------------- playing with the season */
  var PLAY = {
    winter: { n: 3, cls: "snowball", arc: true }, christmas: { n: 14, cls: "snow", fall: true },
    holi: { n: 10, cls: "gulal", puff: true }, diwali: { n: 14, cls: "spark", puff: true },
    newyear: { n: 14, cls: "confetti", puff: true }, kites: { n: 1, cls: "kite", fly: true },
    spring: { n: 6, cls: "petal", fall: true }, summer: { n: 5, cls: "sunny", puff: true },
    monsoon: { n: 12, cls: "drop", fall: true }, autumn: { n: 6, cls: "leaf", fall: true },
    tricolour: { n: 12, cls: "tri", puff: true }, eid: { n: 8, cls: "star", puff: true },
    navratri: { n: 10, cls: "confetti", puff: true }, ganesh: { n: 8, cls: "spark", puff: true },
    rakhi: { n: 8, cls: "heart", puff: true }
  };
  var GULAL = ["#ff4fa0", "#1fc1b6", "#8bd346", "#ffd166", "#ff8a3d", "#7f5af0"];
  function play() {
    if (still) return;
    if (root.classList.contains("has-3d") && window.sonuAct) {
      // in 3D he chooses for himself; after a walk he only sometimes does something straight away
      if (Math.random() < 0.6) window.sonuAct();
      return;
    }
    var p = PLAY[season] || PLAY.winter;
    root.classList.add("playing");
    setTimeout(function () { root.classList.remove("playing"); }, 900);
    for (var i = 0; i < p.n; i++) {
      var b = document.createElement("i");
      b.className = "fx " + p.cls + (p.arc ? " arc" : p.fall ? " fall" : p.fly ? " fly" : " puff");
      var dir = root.classList.contains("facing-left") ? -1 : 1;
      b.style.setProperty("--tx", (p.arc ? dir * (140 + Math.random() * 160) : (Math.random() * 2 - 1) * 110) + "px");
      b.style.setProperty("--ty", (p.arc ? -(40 + Math.random() * 60) : p.fall ? 120 + Math.random() * 80 : -(40 + Math.random() * 110)) + "px");
      b.style.setProperty("--sx", (p.fall ? (Math.random() * 2 - 1) * 160 : 0) + "px");
      b.style.setProperty("--dl", (i * (p.arc ? 0.35 : 0.04)).toFixed(2) + "s");
      if (p.cls === "gulal" || p.cls === "confetti" || p.cls === "tri") {
        var cols = p.cls === "tri" ? ["#ff9933", "#ffffff", "#138808"] : GULAL;
        b.style.background = cols[i % cols.length];
      }
      fx.appendChild(b);
      setTimeout(function (el) { el.remove(); }.bind(null, b), 2600);
    }
  }

  /* ----------------------------------------------------------- chat */
  function open() {
    chat.hidden = false; me.setAttribute("aria-expanded", "true"); root.classList.add("chatting");
    // the panel sits at the bottom right; on a big screen Sonu walks over and stands beside it
    if (wide()) {
      var r = chat.getBoundingClientRect(), s = freeSpot(r.left - 104, false, r.left - 100);
      setMode(s);
      place(s.x, s.y, still ? 0 : 0.6);
    }
    log.scrollTop = log.scrollHeight;
    setTimeout(function () { input.focus(); }, 50);
  }
  function close() {
    chat.hidden = true; me.setAttribute("aria-expanded", "false"); root.classList.remove("chatting"); me.focus();
    if (wide()) corner();
  }
  me.addEventListener("click", function (e) {
    if (justThrown) { justThrown = false; e.preventDefault(); return; }   // a drag isn't a tap
    chat.hidden ? open() : close();
  });

  /* ----------------------------------------------------------- pick him up and throw him
     A short tap opens the chat. Press and move, and you're holding him: let go with a flick and he
     flies, falls, bounces off the edges of the screen and lands, a bit dizzy. Mouse and touch alike. */
  var drag = null, raf = 0;
  function size() { var r = root.getBoundingClientRect(); return { w: r.width || 96, h: r.height || 150 }; }
  function setPos(nx, ny) {
    x = nx; y = ny;
    root.style.transition = "none";
    root.style.transform = "translate3d(" + nx + "px," + ny + "px,0)";
  }
  me.addEventListener("pointerdown", function (e) {
    if (e.button !== undefined && e.button !== 0) return;
    if (root.classList.contains("peek")) return;          // the edge tab only opens the chat
    cancelAnimationFrame(raf);
    // stop him where he is right now, even halfway through a walk, so he stays under your pointer
    var now = root.getBoundingClientRect();
    clearTimeout(timer); setPos(now.left, now.top); root.classList.remove("walking");
    drag = { id: e.pointerId, sx: e.clientX, sy: e.clientY, ox: e.clientX - x, oy: e.clientY - y, moved: false,
             pts: [{ x: e.clientX, y: e.clientY, t: performance.now() }] };
  });
  window.addEventListener("pointermove", function (e) {
    if (!drag || e.pointerId !== drag.id) return;
    if (!drag.moved && Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) < 8) return;
    if (!drag.moved) {
      drag.moved = true; flinging = true; clearTimeout(timer);
      try { me.setPointerCapture(e.pointerId); } catch (err) {}
      root.classList.remove("docked", "walking", "flying", "landed", "peek");
      root.classList.add("held");
      if (window.sonuAct) window.sonuAct("held");
    }
    e.preventDefault();
    var s = size();
    setPos(Math.min(window.innerWidth - s.w * 0.4, Math.max(-s.w * 0.6, e.clientX - drag.ox)),
           Math.min(window.innerHeight - s.h * 0.4, Math.max(-s.h * 0.6, e.clientY - drag.oy)));
    root.classList.toggle("facing-left", e.movementX < 0);
    drag.pts.push({ x: e.clientX, y: e.clientY, t: performance.now() });
    if (drag.pts.length > 6) drag.pts.shift();
  });
  function letGo(e) {
    if (!drag || (e && e.pointerId !== drag.id)) return;
    var d = drag; drag = null;
    if (!d.moved) { if (wide() && !still) timer = setTimeout(wander, 4000); return; }
    justThrown = true; setTimeout(function () { justThrown = false; }, 400);
    var a = d.pts[0], b = d.pts[d.pts.length - 1], dt = Math.max(16, b.t - a.t) / 1000;
    var vx = Math.max(-2600, Math.min(2600, (b.x - a.x) / dt)), vy = Math.max(-2600, Math.min(2600, (b.y - a.y) / dt));
    root.classList.remove("held"); root.classList.add("flying");
    if (window.sonuAct) window.sonuAct("fly");
    var last = performance.now(), bounces = 0;
    function step(now) {
      var t = Math.min(0.04, (now - last) / 1000); last = now;
      var s = size(), floor = window.innerHeight - s.h - 6, right = window.innerWidth - s.w;
      vy += 2400 * t;
      var nx = x + vx * t, ny = y + vy * t;
      if (nx < 0) { nx = 0; vx = -vx * 0.55; }
      if (nx > right) { nx = right; vx = -vx * 0.55; }
      if (ny < 0) { ny = 0; vy = -vy * 0.4; }
      if (ny > floor) {
        ny = floor;
        if (Math.abs(vy) > 260) { vy = -vy * 0.42; bounces++; if (window.sonuAct) window.sonuAct("bump"); }
        else vy = 0;
        vx *= 0.82;                                             // the floor slows him down
      }
      setPos(nx, ny);
      root.classList.toggle("facing-left", vx < 0);
      if (ny >= floor && vy === 0 && Math.abs(vx) < 30) {
        root.classList.remove("flying"); root.classList.add("landed");
        flinging = false;
        if (window.sonuAct) window.sonuAct(bounces || Math.abs(vx) > 0 ? "dizzy" : "dizzy");
        setTimeout(function () { root.classList.remove("landed"); settle(); }, 2700);
        clearTimeout(timer); timer = setTimeout(wander, 5000);
        return;
      }
      raf = requestAnimationFrame(step);
    }
    raf = requestAnimationFrame(step);
  }
  window.addEventListener("pointerup", letGo);
  window.addEventListener("pointercancel", letGo);
  me.addEventListener("dragstart", function (e) { e.preventDefault(); });
  chat.querySelector("[data-buddy-close]").addEventListener("click", close);
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !chat.hidden) close(); });

  var history = [];
  function add(who, text) {
    if (who === "me" || who === "bot") { history.push({ who: who, text: text }); history = history.slice(-10); }
    var m = document.createElement("div");
    m.className = "b-msg " + who;
    m.textContent = text;
    log.appendChild(m); log.scrollTop = log.scrollHeight;
    return m;
  }
  function show(res) {
    var m = add("bot", res.reply || res.error || "Sorry, something went wrong.");
    if (res.mood === "savage") m.classList.add("savage");
    if (res.anim && window.sonuAct && root.classList.contains("has-3d")) window.sonuAct(res.anim);
    if (res.cite) {
      var c = document.createElement("blockquote");
      c.innerHTML = "<small></small><span></span>";
      c.querySelector("small").textContent = res.cite.source + " · " + res.cite.title;
      c.querySelector("span").textContent = "\u201c" + res.cite.quote + "\u201d";
      m.appendChild(c);
    }
    if (res.link && res.link.url) {
      var a = document.createElement("a"); a.href = res.link.url; a.textContent = "Open " + res.link.label + " \u2192";
      m.appendChild(a);
      if (res.go) setTimeout(function () { location.href = res.link.url; }, 700);
    }
    if (res.confirm) {
      var card = document.createElement("div"); card.className = "confirm";
      card.innerHTML = "<b></b><div><button type='button' class='btn small primary'>Confirm</button><button type='button' class='btn small ghost'>Cancel</button></div>";
      card.querySelector("b").textContent = res.confirm.summary;
      var yes = card.querySelectorAll("button")[0], no = card.querySelectorAll("button")[1];
      yes.addEventListener("click", function () { card.remove(); send("/api/buddy/confirm", { id: res.confirm.id }); });
      no.addEventListener("click", function () { card.remove(); send("/api/buddy/cancel", {}); });
      m.appendChild(card);
    }
    if (res.choices && res.choices.length) {
      var row = document.createElement("div"); row.className = "b-choices";
      res.choices.forEach(function (c) {
        var b = document.createElement("button"); b.type = "button"; b.className = "b-choice"; b.textContent = c.label;
        b.addEventListener("click", function () {
          row.remove(); add("me", c.label);
          send("/api/buddy/chat", { message: c.say, go: !!c.go, history: history.slice(0, -1) });
        });
        row.appendChild(b);
      });
      m.appendChild(row);
    }
    if (res.note) { var n = document.createElement("small"); n.className = "note"; n.textContent = res.note; m.appendChild(n); }
    if (res.done && window.nwMoment) window.nwMoment(res.done);
    log.scrollTop = log.scrollHeight;
  }
  function send(url, data) {
    busy = true;
    log.querySelectorAll(".b-choices").forEach(function (r) { r.remove(); });   // old picks go once the chat moves on
    var wait = add("bot typing", "Sonu is thinking\u2026");
    fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) })
      .then(function (r) { return r.json().catch(function () { return { error: "Something went wrong. Try again." }; }); })
      .then(function (res) { wait.remove(); show(res); })
      .catch(function () { wait.remove(); show({ error: "I couldn't reach the server. Check your internet." }); })
      .finally(function () { busy = false; });
  }
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var t = input.value.trim(); if (!t) return;
    add("me", t); input.value = "";
    send("/api/buddy/chat", { message: t, history: history.slice(0, -1) });
  });
  chat.querySelectorAll("[data-say]").forEach(function (b) {
    b.addEventListener("click", function () { add("me", b.getAttribute("data-say")); send("/api/buddy/chat", { message: b.getAttribute("data-say"), history: history.slice(0, -1) }); });
  });

  /* ----------------------------------------------------------- start
     He comes back to where he was on the last page, so a click that opens a page never makes him
     jump across the screen. He stays hidden until he's in place and drawn, so nothing flashes. */
  var saved = null;
  try { saved = JSON.parse(sessionStorage.getItem("sonuAt") || "null"); } catch (e) {}
  if (saved && saved.length === 3 && !still) {
    var sx = saved[0] * window.innerWidth >= window.innerWidth - TAB_W - 4 ? window.innerWidth - TAB_W
      : Math.min(window.innerWidth - (wide() ? 104 : 80), Math.max(0, saved[0] * window.innerWidth));
    var sy = Math.min(window.innerHeight - (wide() ? 158 : 116) + 80, saved[1] + (window.innerHeight - saved[2]));
    place(sx, sy, 0);
    root.classList.toggle("peek", !topbar() && sx >= window.innerWidth - TAB_W - 4);   // he was tucked into the edge tab
    var wasTucked = false;
    try { wasTucked = sessionStorage.getItem("sonuTuck") === "1"; } catch (e) {}
    if (wasTucked && topbar()) setMode({ tuck: true });
    [900, 1900].forEach(function (ms) { setTimeout(function () { if (clashes(x, y)) settle(0.8); }, ms); });
  } else {
    corner();
  }
  function reveal() { root.classList.add("placed"); }
  // show him once the 3D drawing is ready, or the flat drawing if 3D can't run here
  if (root.classList.contains("has-3d") || root.classList.contains("no-3d")) reveal();
  else {
    var waited = 0, iv = setInterval(function () {
      waited += 100;
      if (root.classList.contains("has-3d") || root.classList.contains("no-3d")) { clearInterval(iv); reveal(); }
      else if (waited >= 3000) { clearInterval(iv); root.classList.add("no-3d"); reveal(); }
    }, 100);
  }
  if (!still && wide()) timer = setTimeout(wander, 6000);
  else if (!still) setInterval(function () { if (chat.hidden && !document.hidden && !root.classList.contains("has-3d")) play(); }, 12000);
  // pages change under him (a card opens, a list loads), so he checks his spot every few seconds
  setInterval(function () {
    if (!document.hidden && !flinging && chat.hidden && !root.classList.contains("walking") &&
        (clashes(x, y) || root.classList.contains("tucked"))) settle();
  }, 2500);
})();
