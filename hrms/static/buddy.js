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
  var x = 0, y = 0, busy = false, hover = false, timer = null;

  /* ----------------------------------------------------------- moving around */
  function sideWidth() { var s = document.querySelector(".side, aside"); return s && wide() ? s.getBoundingClientRect().right : 0; }
  function place(nx, ny, secs) {
    var dx = nx - x;
    root.style.transition = "transform " + secs + "s cubic-bezier(.45,.05,.35,1)";
    root.style.transform = "translate3d(" + nx + "px," + ny + "px,0)";
    root.classList.toggle("facing-left", dx < 0);
    root.classList.toggle("walking", secs > 0.2);
    x = nx; y = ny;
    setTimeout(function () { root.classList.remove("walking"); }, secs * 1000);
  }
  function corner() {
    root.classList.add("docked");
    place(window.innerWidth - (wide() ? 104 : 80), window.innerHeight - (wide() ? 158 : 116), 0);
  }
  function wander() {
    clearTimeout(timer);
    if (still || !wide() || busy || hover || document.hidden || !chat.hidden) {
      timer = setTimeout(wander, 3000); return;
    }
    root.classList.remove("docked");
    var left = sideWidth() + 60, right = window.innerWidth - 150;
    var nx = left + Math.random() * Math.max(40, right - left);
    var ny = window.innerHeight - 156 - Math.random() * 10;
    var focus = document.activeElement;
    if (focus && /INPUT|TEXTAREA|SELECT/.test(focus.tagName)) {                 // keep away from where you type
      var fr = focus.getBoundingClientRect();
      if (Math.abs(fr.left - nx) < 160 && fr.bottom > ny - 40) nx = fr.left > window.innerWidth / 2 ? left : right;
    }
    var secs = Math.min(6, Math.max(2.2, Math.abs(nx - x) / 120));
    place(nx, ny, secs);
    timer = setTimeout(function () { play(); timer = setTimeout(wander, 2600 + Math.random() * 3000); }, secs * 1000 + 300);
  }
  me.addEventListener("pointerenter", function () { hover = true; root.classList.add("hover"); });
  me.addEventListener("pointerleave", function () { hover = false; root.classList.remove("hover"); });
  document.addEventListener("visibilitychange", function () { if (!document.hidden) wander(); });
  window.addEventListener("resize", function () { if (!wide() || still) corner(); });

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
    if (root.classList.contains("has-3d") && window.sonuAct) { window.sonuAct(); return; }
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
    setTimeout(function () { input.focus(); }, 50);
  }
  function close() { chat.hidden = true; me.setAttribute("aria-expanded", "false"); root.classList.remove("chatting"); me.focus(); }
  me.addEventListener("click", function () { chat.hidden ? open() : close(); });
  chat.querySelector("[data-buddy-close]").addEventListener("click", close);
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !chat.hidden) close(); });

  /* savage mode: the person's own switch, kept on this device */
  var savage = false, sv = chat.querySelector("[data-savage]");
  try { savage = localStorage.getItem("sonuSavage") === "1"; } catch (e) {}
  function paintSavage() {
    if (!sv) return;
    sv.setAttribute("aria-pressed", savage ? "true" : "false");
    sv.querySelector("[data-savage-label]").textContent = savage ? "Savage on" : "Savage off";
  }
  if (sv) sv.addEventListener("click", function () {
    savage = !savage; paintSavage();
    try { localStorage.setItem("sonuSavage", savage ? "1" : "0"); } catch (e) {}
    add("bot", savage ? "Savage mode on. Chhedoge to jawab milega, par tameez se." : "Savage mode off. Ab main ekdum shareef hoon.");
    if (window.sonuAct) window.sonuAct(savage ? "spin" : "wave");
  });
  paintSavage();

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
          send("/api/buddy/chat", { message: c.say, go: !!c.go, history: history.slice(0, -1), savage: savage });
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
    send("/api/buddy/chat", { message: t, history: history.slice(0, -1), savage: savage });
  });
  chat.querySelectorAll("[data-say]").forEach(function (b) {
    b.addEventListener("click", function () { add("me", b.getAttribute("data-say")); send("/api/buddy/chat", { message: b.getAttribute("data-say"), history: history.slice(0, -1), savage: savage }); });
  });

  /* ----------------------------------------------------------- start */
  corner();
  if (!still && wide()) timer = setTimeout(wander, 2500);
  else if (!still) setInterval(function () { if (chat.hidden && !document.hidden && !root.classList.contains("has-3d")) play(); }, 12000);
})();
