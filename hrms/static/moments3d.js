/* The paper plane flow, drawn with three.js over the page for about four seconds.
   Every request that asks for permission uses it: when someone sends a request the plane flies off
   carrying a note that says what was asked ("Leave request sent"), when the approver decides it flies
   off from their screen with the answer ("Leave approved"), and the person who asked sees it arrive on
   the next page they open, even after logging in again. Approvals come with a burst of paper confetti.
   The plane glides nose first and banks into its turns; the note flutters on a string behind it.
   A goal marked done gets a spinning star instead. The canvas never takes clicks. */
import * as THREE from "./vendor/three.module.min.js";

const LABELS = {
  sent: "Request sent", wfh_sent: "Work from home request sent", approved: "Approved",
  wfh_approved: "Work from home approved", wish: "Wishes sent", goal: "Goal done", news: "Request approved",
  rejected: "Request not approved", news_no: "Request not approved",
};
const COLORS = [0xff8a3d, 0xe8456b, 0x1f9d76, 0xffc43d, 0xffd166, 0xc2410c, 0x1fc1b6, 0xffffff];
let busy = false;

function chip(label, kind) {
  const c = document.createElement("div");
  c.className = "moment3d-chip k-" + kind;
  c.setAttribute("role", "status");
  c.textContent = label;
  document.body.appendChild(c);
  requestAnimationFrame(() => c.classList.add("in"));
  setTimeout(() => c.classList.add("out"), 2700);
  setTimeout(() => c.remove(), 3300);
}

function play(kind, label) {
  if (!kind || busy) return;
  kind = String(kind);
  const text = label || LABELS[kind] || LABELS.sent;
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (kind === "goal" || still) chip(text, /^(news|wfh_approved)$/.test(kind) ? "approved" : kind);
  else { const sr = document.createElement("div"); sr.className = "sr-only"; sr.setAttribute("role", "status"); sr.textContent = text;
         document.body.appendChild(sr); setTimeout(() => sr.remove(), 5000); }
  if (still) return;
  const canvas = document.createElement("canvas");
  canvas.className = "moment3d";
  canvas.setAttribute("aria-hidden", "true");
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  } catch (e) {
    if (window.nwMomentCss) window.nwMomentCss(kind.replace("wfh_", ""));
    return;
  }
  busy = true;
  document.body.appendChild(canvas);
  const w = window.innerWidth, h = window.innerHeight;
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(w, h);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(35, w / h, 0.1, 100);
  camera.position.set(0, 0, 11);
  const narrow = w < 700;
  const scale = narrow ? 0.62 : 1;
  scene.add(new THREE.HemisphereLight(0xfff5e8, 0x6b4a3a, 1.5));
  const key = new THREE.DirectionalLight(0xffffff, 2.6); key.position.set(4, 6, 8); scene.add(key);
  const warm = new THREE.PointLight(0xffb347, 30, 20); warm.position.set(-3, 2, 5); scene.add(warm);

  const stage = new THREE.Group();
  stage.position.y = narrow ? 0.9 : 0.55;
  stage.scale.setScalar(scale);
  scene.add(stage);

  const std = (c, o = {}) => new THREE.MeshStandardMaterial(Object.assign({ color: c, roughness: 0.45, metalness: 0.05 }, o));
  const bits = [];
  function burst(n, from, speed = 5, opts = {}) {
    for (let i = 0; i < n; i++) {
      const geo = opts.geo || new THREE.PlaneGeometry(0.24, 0.11);
      const m = new THREE.Mesh(geo, std(opts.color || COLORS[i % COLORS.length], { side: THREE.DoubleSide, transparent: true }));
      m.position.copy(from);
      const a = Math.random() * Math.PI * 2, up = opts.up === undefined ? 0.6 : opts.up;
      const v = new THREE.Vector3(Math.cos(a) * speed * (0.4 + Math.random()), (up + Math.random()) * speed, (Math.random() - 0.3) * speed * 0.6);
      stage.add(m);
      bits.push({ m, v, life: (opts.life || 2.2) * (0.7 + Math.random() * 0.5), age: 0, g: opts.g === undefined ? 7 : opts.g,
                  spin: new THREE.Vector3(Math.random() * 10, Math.random() * 10, Math.random() * 10), drag: opts.drag || 0.985 });
    }
  }
  function tick(dt) {
    for (let i = bits.length - 1; i >= 0; i--) {
      const b = bits[i];
      b.age += dt;
      b.v.y -= b.g * dt; b.v.multiplyScalar(b.drag);
      b.m.position.addScaledVector(b.v, dt);
      b.m.rotation.x += b.spin.x * dt; b.m.rotation.y += b.spin.y * dt; b.m.rotation.z += b.spin.z * dt;
      b.m.material.opacity = Math.max(0, Math.min(1, (1 - b.age / b.life) * 2.5));
      if (b.age > b.life) { stage.remove(b.m); b.m.geometry.dispose(); b.m.material.dispose(); bits.splice(i, 1); }
    }
  }

  const ease = (x) => 1 - Math.pow(1 - Math.min(1, Math.max(0, x)), 3);
  const back = (x) => { x = Math.min(1, Math.max(0, x)); const c = 1.9; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); };

  /* ---------------------------------------------------------------- pieces */
  function plane() {
    // a classic dart: nose at +z, wings with a little V, a keel folded under, white on top
    const g = new THREE.Group();
    const v = (arr, idx) => {
      const geo = new THREE.BufferGeometry();
      geo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(arr), 3));
      if (idx) geo.setIndex(idx);
      geo.computeVertexNormals();
      return geo;
    };
    const top = std(0xfffcf5, { side: THREE.DoubleSide, roughness: 0.7 });
    const shade = std(0xf1e4d2, { side: THREE.DoubleSide, roughness: 0.7 });
    const stripe = std(0xe8456b, { side: THREE.DoubleSide, roughness: 0.6 });
    g.add(new THREE.Mesh(v([0, 0, 1.5, 0, 0, -0.9, -1.05, 0.22, -1.05]), top));          // left wing
    g.add(new THREE.Mesh(v([0, 0, 1.5, 1.05, 0.22, -1.05, 0, 0, -0.9]), top));           // right wing
    g.add(new THREE.Mesh(v([0, 0, 1.5, 0, -0.32, -0.95, 0, 0, -0.9]), shade));           // keel
    g.add(new THREE.Mesh(v([-0.62, 0.135, -0.5, -0.74, 0.16, -0.72, -1.05, 0.225, -1.05, -0.86, 0.186, -0.72], [0, 1, 3, 0, 3, 2]), stripe));
    g.add(new THREE.Mesh(v([0.62, 0.135, -0.5, 0.86, 0.186, -0.72, 1.05, 0.225, -1.05, 0.74, 0.16, -0.72], [0, 1, 3, 0, 3, 2]), stripe));
    return g;
  }
  function star() {
    const s = new THREE.Shape();
    for (let i = 0; i < 10; i++) {
      const r = i % 2 ? 0.6 : 1.5, a = (i / 10) * Math.PI * 2 + Math.PI / 2;
      i ? s.lineTo(Math.cos(a) * r, Math.sin(a) * r) : s.moveTo(Math.cos(a) * r, Math.sin(a) * r);
    }
    s.closePath();
    const geo = new THREE.ExtrudeGeometry(s, { depth: 0.35, bevelEnabled: true, bevelSize: 0.08, bevelThickness: 0.08, bevelSegments: 3 });
    geo.center();
    return new THREE.Mesh(geo, std(0xffc43d, { metalness: 0.3, roughness: 0.3, emissive: 0x8a5200, emissiveIntensity: 0.35 }));
  }

  /* ---------------------------------------------------------------- scenes */
  let update;
  // every request flow uses the plane: it goes out carrying what was asked, and comes back with the answer
  const news = kind !== "goal";
  const mood = /^(approved|wfh_approved|news)$/.test(kind) ? "yes" : /^(rejected|news_no)$/.test(kind) ? "no" : "out";
  const T = news ? 4.4 : 3.0;
  if (news) {
    // one smooth glide across the screen at an even speed: the nose follows the path and the plane
    // banks into each turn the way a real paper plane does, leaving a soft trail behind
    const p = plane(); stage.add(p);
    const k = narrow ? 0.34 : 1;                                      // the screen is much narrower on a phone
    const path = new THREE.CatmullRomCurve3(news ? [
      // carrying a note: a flatter, slower pass so the note can be read
      new THREE.Vector3(-9 * k, -0.9, 0), new THREE.Vector3(-4 * k, -0.35, 0.6),
      new THREE.Vector3(0, 0.15, 0.8), new THREE.Vector3(4 * k, 0.45, 0.5), new THREE.Vector3(10 * k, 1.0, -0.2),
    ] : [
      new THREE.Vector3(-8 * k, -2.4, 0), new THREE.Vector3(-3.6 * k, -1.35, 0.7),
      new THREE.Vector3(0, 0.15, 1.0), new THREE.Vector3(3.6 * k, 0.95, 0.5), new THREE.Vector3(8.5 * k, 2.3, -0.6),
    ], false, "centripetal");
    const fwd = new THREE.Vector3(), up = new THREE.Vector3(), right = new THREE.Vector3(), m4 = new THREE.Matrix4();
    const q = new THREE.Quaternion(), roll = new THREE.Quaternion(), WORLD_UP = new THREE.Vector3(0, 1, 0);
    let popped = false, bank = 0, trail = null;
    const trailPts = [], trailMat = new THREE.MeshBasicMaterial({ color: 0xff9a5c, transparent: true, opacity: 0.6 });
    const DUR = news ? 4.0 : 2.7;
    // the note: a strip of paper on a string, drawn with the words on a canvas, fluttering behind the tail
    let note = null, noteGeo = null, rope = null, baseX = null;
    const NOTE_W = 3.2, NOTE_H = 0.86, GAP = narrow ? 0.26 : 0.13;
    if (news) {
      const c = document.createElement("canvas"); c.width = 1024; c.height = 276;
      const g2 = c.getContext("2d");
      g2.fillStyle = "#fffaf0"; g2.fillRect(0, 0, 1024, 276);
      g2.strokeStyle = "#f0a33a"; g2.lineWidth = 10; g2.strokeRect(14, 14, 996, 248);
      g2.fillStyle = mood === "yes" ? "#1f9d76" : mood === "no" ? "#8a7d72" : "#e8456b";
      g2.beginPath(); g2.arc(120, 138, 62, 0, Math.PI * 2); g2.fill();
      g2.strokeStyle = "#ffffff"; g2.fillStyle = "#ffffff"; g2.lineWidth = 18; g2.lineCap = "round"; g2.lineJoin = "round";
      g2.beginPath();
      if (mood === "yes") { g2.moveTo(88, 140); g2.lineTo(112, 164); g2.lineTo(156, 112); g2.stroke(); }
      else if (mood === "no") { g2.moveTo(96, 138); g2.lineTo(144, 138); g2.stroke(); }
      else { g2.moveTo(84, 140); g2.lineTo(160, 104); g2.lineTo(132, 172); g2.lineTo(120, 146); g2.closePath(); g2.fill(); }
      let size = 104;
      do { g2.font = `700 ${size}px Fraunces, Georgia, serif`; size -= 4; } while (g2.measureText(text).width > 780 && size > 40);
      g2.fillStyle = "#3b2418"; g2.textBaseline = "middle"; g2.fillText(text, 210, 146);
      const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
      noteGeo = new THREE.PlaneGeometry(NOTE_W, NOTE_H, 28, 1);
      baseX = Float32Array.from(noteGeo.attributes.position.array.filter((_, i) => i % 3 === 0));
      note = new THREE.Mesh(noteGeo, new THREE.MeshBasicMaterial({ map: tex, side: THREE.DoubleSide, transparent: true }));
      if (narrow) note.scale.setScalar(1.3);
      stage.add(note);
      rope = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]),
                            new THREE.LineBasicMaterial({ color: 0x8a6a5a, transparent: true }));
      stage.add(rope);
    }
    update = (t, dt) => {
      const u = Math.min(1, t / DUR);
      const s2 = u;
      const pos = path.getPointAt(Math.min(0.999, s2));
      path.getTangentAt(Math.min(0.999, s2), fwd);
      const ahead = path.getTangentAt(Math.min(0.999, s2 + 0.04));
      // turning rate around the vertical axis sets how far it leans
      const turn = fwd.x * ahead.y - fwd.y * ahead.x;
      bank += (THREE.MathUtils.clamp(-turn * 18, -0.75, 0.75) - bank) * Math.min(1, dt * 6);
      right.crossVectors(fwd, WORLD_UP).normalize();
      up.crossVectors(right, fwd).normalize();
      m4.makeBasis(right.clone().negate(), up, fwd);                     // +z of the plane points along the path
      q.setFromRotationMatrix(m4);
      roll.setFromAxisAngle(fwd, bank + Math.sin(t * 7) * 0.04);          // lean, plus a tiny wobble in the air
      p.quaternion.copy(roll.multiply(q));
      p.position.copy(pos);
      p.scale.setScalar(narrow ? 0.7 : 0.78);
      // a soft ribbon trail behind the tail, rebuilt from the last few positions
      trailPts.push(pos.clone().addScaledVector(fwd, -0.8 * p.scale.x));
      if (trailPts.length > 34) trailPts.shift();
      if (trail) { stage.remove(trail); trail.geometry.dispose(); trail = null; }
      if (trailPts.length > 3 && u < 0.99 && !note) {
        trail = new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(trailPts), 48, 0.035, 6, false), trailMat);
        stage.add(trail);
      }
      trailMat.opacity = u > 0.9 ? Math.max(0, (1 - u) * 6) : 0.6;
      if (news) {
        const back = Math.max(0, s2 - GAP);
        const at = path.getPointAt(back), dir = path.getTangentAt(back);
        note.position.copy(at).add(new THREE.Vector3(0, -0.2, 0));
        note.rotation.set(0, 0, Math.atan2(dir.y, dir.x) * 0.35 + Math.sin(t * 3) * 0.025);
        const arr = noteGeo.attributes.position.array;
        for (let i = 0; i < baseX.length; i++) {
          const x = baseX[i], far = (NOTE_W / 2 - x) / NOTE_W;       // 0 at the end tied to the string, 1 at the tail
          arr[i * 3 + 2] = Math.sin(x * 2.4 - t * 9) * 0.12 * far;
          arr[i * 3 + 1] = (i < baseX.length / 2 ? NOTE_H / 2 : -NOTE_H / 2) + Math.sin(x * 1.7 - t * 7) * 0.05 * far;
        }
        noteGeo.attributes.position.needsUpdate = true;
        const lead = new THREE.Vector3(NOTE_W / 2 * note.scale.x, 0, 0).applyEuler(note.rotation).add(note.position);
        const tail = pos.clone().addScaledVector(fwd, -0.75 * p.scale.x);
        rope.geometry.setFromPoints([tail, lead]);
        const fade = u > 0.92 ? Math.max(0, (1 - u) * 12) : 1;
        note.material.opacity = fade; rope.material.opacity = fade;
      }
      if (!popped && mood === "yes" && u > 0.5) {
        popped = true;
        burst(60, pos.clone(), 3.4, { life: 1.8, g: 4 });
      }
    };
  } else if (kind === "goal") {
    const st = star(); stage.add(st);
    let popped = false;
    update = (t) => {
      st.scale.setScalar(Math.max(0.001, back(t / 0.7)));
      st.rotation.y = (1 - ease(t / 1.6)) * Math.PI * 6;
      st.position.y = Math.sin(t * 2) * 0.1;
      if (!popped && t > 0.7) { popped = true; burst(70, new THREE.Vector3(0, 0, 0.5), 5.2); }
    };
  }

  const clock = new THREE.Clock();
  let t = 0, seekTo = null;
  window.__momentSeek = (s) => { seekTo = s; };                           // for frame by frame checks only
  renderer.setAnimationLoop(() => {
    let dt = Math.min(0.05, clock.getDelta());
    if (seekTo !== null) {
      while (t + 1 / 60 < Math.min(seekTo, T)) { t += 1 / 60; update(t, 1 / 60); tick(1 / 60); }
      dt = 0;
      if (seekTo < T) { renderer.render(scene, camera); return; }
      t = T;
    }
    t += dt;
    update(t, dt);
    tick(dt);
    if (t > T - 0.5) canvas.style.opacity = String(Math.max(0, (T - t) / 0.5));
    renderer.render(scene, camera);
    if (t >= T) {
      renderer.setAnimationLoop(null);
      renderer.dispose();
      canvas.remove();
      busy = false;
    }
  });
}

window.__moment3d = true;
window.nwMoment = play;
play(document.body.getAttribute("data-moment"), document.body.getAttribute("data-moment-label"));
