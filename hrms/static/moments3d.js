/* Big 3D moments, drawn with three.js over the page for about three seconds:
   sent          a paper plane swoops across with a trail of colour
   wfh_sent      a little house pops up and a laptop opens in front of it
   approved      a gold coin with a tick spins in and confetti bursts out
   wfh_approved  the house lights up, with the tick and confetti
   wish / goal   a gift that opens with hearts / a spinning star
   The canvas never takes clicks, so work goes on underneath. */
import * as THREE from "./vendor/three.module.min.js";

const LABELS = {
  sent: "Request sent", wfh_sent: "Work from home request sent", approved: "Approved",
  wfh_approved: "Work from home approved", wish: "Wishes sent", goal: "Goal done",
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
  chip(text, kind);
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
      const geo = opts.geo || (i % 3 === 0 ? new THREE.BoxGeometry(0.16, 0.16, 0.16) : new THREE.PlaneGeometry(0.22, 0.12));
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
  function tickShape(size) {
    const s = new THREE.Shape();
    s.moveTo(-0.55 * size, 0.05 * size); s.lineTo(-0.18 * size, -0.35 * size); s.lineTo(0.6 * size, 0.45 * size);
    s.lineTo(0.45 * size, 0.6 * size); s.lineTo(-0.18 * size, -0.02 * size); s.lineTo(-0.4 * size, 0.22 * size); s.closePath();
    return new THREE.ExtrudeGeometry(s, { depth: 0.12, bevelEnabled: true, bevelSize: 0.03, bevelThickness: 0.03, bevelSegments: 2 });
  }
  function coin(r = 1.5) {
    const g = new THREE.Group();
    const gold = std(0xf2b233, { metalness: 0.85, roughness: 0.22, emissive: 0x4a2a00, emissiveIntensity: 0.25 });
    const body = new THREE.Mesh(new THREE.CylinderGeometry(r, r, 0.32, 64), gold);
    body.rotation.x = Math.PI / 2; g.add(body);
    const rimT = new THREE.Mesh(new THREE.TorusGeometry(r, 0.09, 12, 64), std(0xffd27a, { metalness: 0.9, roughness: 0.2 }));
    g.add(rimT);
    const face = new THREE.Mesh(new THREE.CircleGeometry(r * 0.78, 64), std(0x1f9d76, { roughness: 0.35 }));
    face.position.z = 0.17; g.add(face);
    const back = face.clone(); back.position.z = -0.17; back.rotation.y = Math.PI; g.add(back);
    const t1 = new THREE.Mesh(tickShape(r * 0.95), std(0xffffff, { roughness: 0.3 }));
    t1.position.z = 0.18; g.add(t1);
    const t2 = t1.clone(); t2.rotation.y = Math.PI; t2.position.z = -0.18; g.add(t2);
    return g;
  }
  function plane() {
    const g = new THREE.Group();
    const geo = new THREE.BufferGeometry();
    const v = new Float32Array([
      0, 0, 1.4, -1.1, 0.05, -0.9, 0, 0, -0.55,       // left wing
      0, 0, 1.4, 0, 0, -0.55, 1.1, 0.05, -0.9,         // right wing
      0, 0, 1.4, 0, -0.45, -0.75, 0, 0, -0.55,         // keel
    ]);
    geo.setAttribute("position", new THREE.BufferAttribute(v, 3));
    geo.computeVertexNormals();
    g.add(new THREE.Mesh(geo, std(0xfffaf0, { side: THREE.DoubleSide, roughness: 0.6 })));
    const edge = new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: 0xe8456b }));
    g.add(edge);
    g.scale.setScalar(1.3);
    return g;
  }
  function house() {
    const g = new THREE.Group();
    const walls = new THREE.Mesh(new THREE.BoxGeometry(2.4, 1.7, 1.8), std(0xfff3e0));
    walls.position.y = -0.2; g.add(walls);
    const roof = new THREE.Mesh(new THREE.ConeGeometry(2.1, 1.3, 4), std(0xd2452a, { roughness: 0.6 }));
    roof.position.y = 1.3; roof.rotation.y = Math.PI / 4; roof.scale.set(1, 1, 0.86); g.add(roof);
    const chimney = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.6, 0.3), std(0x8a4a35)); chimney.position.set(0.7, 1.6, 0); g.add(chimney);
    const door = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.85, 0.05), std(0x6b3b24)); door.position.set(0, -0.62, 0.91); g.add(door);
    const glow = std(0x5a4a30, { emissive: 0xffc43d, emissiveIntensity: 0.15 });
    const w1 = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.45, 0.05), glow); w1.position.set(-0.72, 0.05, 0.91); g.add(w1);
    const w2 = w1.clone(); w2.position.x = 0.72; g.add(w2);
    g.userData.glow = glow;
    // laptop in front
    const lap = new THREE.Group(); lap.position.set(0.15, -1.15, 1.6); g.add(lap);
    const base = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.07, 0.85), std(0x2b2f36, { metalness: 0.6, roughness: 0.35 }));
    lap.add(base);
    const lid = new THREE.Group(); lid.position.set(0, 0.03, -0.42); lap.add(lid);
    const lidBox = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.85, 0.05), std(0x2b2f36, { metalness: 0.6, roughness: 0.35 }));
    lidBox.position.y = 0.42; lid.add(lidBox);
    const screen = new THREE.Mesh(new THREE.PlaneGeometry(1.15, 0.7), std(0x0f3b33, { emissive: 0x1fc1b6, emissiveIntensity: 0.9 }));
    screen.position.set(0, 0.42, 0.03); lid.add(screen);
    lid.rotation.x = Math.PI / 2;
    g.userData.lid = lid;
    const mug = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.14, 0.32, 20), std(0xe8456b)); mug.position.set(-1.0, -1.0, 1.55); g.add(mug);
    g.userData.mug = mug;
    return g;
  }
  function gift() {
    const g = new THREE.Group();
    const box = new THREE.Mesh(new THREE.BoxGeometry(1.8, 1.5, 1.8), std(0xe8456b)); box.position.y = -0.4; g.add(box);
    const rib = new THREE.Mesh(new THREE.BoxGeometry(0.3, 1.52, 1.82), std(0xffc43d)); rib.position.y = -0.4; g.add(rib);
    const lid = new THREE.Group(); lid.position.y = 0.4; g.add(lid);
    lid.add(new THREE.Mesh(new THREE.BoxGeometry(2, 0.35, 2), std(0xd63a60)));
    const bow = new THREE.Mesh(new THREE.TorusKnotGeometry(0.28, 0.09, 64, 8, 2, 3), std(0xffc43d)); bow.position.y = 0.4; lid.add(bow);
    g.userData.lid = lid;
    return g;
  }
  function heartGeo() {
    const s = new THREE.Shape();
    s.moveTo(0, -0.3); s.bezierCurveTo(-0.6, 0.1, -0.35, 0.55, 0, 0.3); s.bezierCurveTo(0.35, 0.55, 0.6, 0.1, 0, -0.3);
    return new THREE.ExtrudeGeometry(s, { depth: 0.12, bevelEnabled: true, bevelSize: 0.03, bevelThickness: 0.03, bevelSegments: 2 });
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
    return new THREE.Mesh(geo, std(0xffc43d, { metalness: 0.7, roughness: 0.25, emissive: 0x663300, emissiveIntensity: 0.3 }));
  }

  /* ---------------------------------------------------------------- scenes */
  let update;
  const T = 3.0;
  if (kind === "sent") {
    // a big paper plane flies in, loops once in the middle of the screen, and zooms off
    const p = plane(); p.scale.setScalar(2.3); stage.add(p);
    const start = new THREE.Vector3(-10, -3.5, 1), mid = new THREE.Vector3(0, 0.2, 1.5), end = new THREE.Vector3(11, 4.5, -3);
    let trailT = 0, popped = false;
    const at = (t) => {
      if (t < 0.8) return start.clone().lerp(mid, ease(t / 0.8));
      if (t < 2.0) {
        const a = ((t - 0.8) / 1.2) * Math.PI * 2;
        return new THREE.Vector3(Math.sin(a) * 1.6, 0.2 + (1 - Math.cos(a)) * 1.2, 1.5 + Math.sin(a) * 0.6);
      }
      const k = (t - 2.0) / 0.8;
      return mid.clone().lerp(end, k * k);
    };
    update = (t, dt) => {
      const pos = at(t), ahead = at(t + 0.02);
      p.position.copy(pos); p.lookAt(ahead);
      if (t > 0.8 && t < 2.0) p.rotateZ(-0.5);
      trailT += dt;
      if (trailT > 0.025 && t < 2.6) { trailT = 0; burst(2, pos, 0.7, { g: 1.0, life: 1.3, up: 0.1 }); }
      if (!popped && t > 0.8) { popped = true; burst(90, mid.clone().add(new THREE.Vector3(0, 1, 0)), 5.5, { life: 2 }); }
    };
  } else if (kind === "wfh_sent" || kind === "wfh_approved") {
    const hs = house(); stage.add(hs);
    hs.scale.setScalar(0.001);
    const ok = kind === "wfh_approved";
    const badge = ok ? coin(0.55) : null;
    if (badge) { badge.position.set(1.6, 1.9, 1); badge.scale.setScalar(0.001); stage.add(badge); }
    let burstDone = false, steam = 0;
    update = (t, dt) => {
      const s = back(t / 0.7);
      hs.scale.setScalar(Math.max(0.001, s * 0.82));
      hs.rotation.y = -0.5 + ease(t / 1.2) * 0.35 + Math.sin(t * 1.5) * 0.04;
      hs.position.y = Math.sin(t * 2) * 0.06;
      hs.userData.lid.rotation.x = Math.PI / 2 - ease((t - 0.5) / 0.8) * (Math.PI / 2 + 0.25);
      hs.userData.glow.emissiveIntensity = ok ? 0.15 + ease((t - 0.6) / 0.5) * 1.6 : 0.15 + ease((t - 0.9) / 0.6) * 0.9;
      steam += dt;
      if (steam > 0.18 && t < 2.4) {
        steam = 0;
        const from = hs.userData.mug.getWorldPosition(new THREE.Vector3()).sub(stage.position).divideScalar(scale);
        burst(1, from.add(new THREE.Vector3(0, 0.2, 0)), 0.6, { geo: new THREE.SphereGeometry(0.09, 8, 6), color: 0xffffff, g: -0.8, life: 1.2, up: 0.8 });
      }
      if (badge) {
        badge.scale.setScalar(Math.max(0.001, back((t - 0.7) / 0.6)));
        badge.rotation.y = (1 - ease((t - 0.7) / 1.2)) * Math.PI * 4;
      }
      if (!burstDone && t > (ok ? 0.9 : 0.6)) { burstDone = true; burst(ok ? 110 : 45, new THREE.Vector3(0, 1.4, 0.5), ok ? 6 : 4.5); }
    };
  } else if (kind === "wish") {
    const gb = gift(); stage.add(gb);
    const hg = heartGeo();
    let popped = false;
    update = (t) => {
      gb.scale.setScalar(Math.max(0.001, back(t / 0.6)));
      gb.rotation.y = 0.6 + Math.sin(t * 1.4) * 0.15;
      if (t > 0.8) { gb.userData.lid.position.y = 0.4 + ease((t - 0.8) / 0.4) * 1.6; gb.userData.lid.rotation.z = ease((t - 0.8) / 0.4) * 0.8; }
      if (!popped && t > 0.85) { popped = true; burst(26, new THREE.Vector3(0, 0.6, 0), 3.2, { geo: hg, color: 0xe8456b, g: -0.6, life: 2.2, up: 0.9 }); burst(40, new THREE.Vector3(0, 0.6, 0), 4.5); }
    };
  } else if (kind === "goal") {
    const st = star(); stage.add(st);
    let popped = false;
    update = (t) => {
      st.scale.setScalar(Math.max(0.001, back(t / 0.7)));
      st.rotation.y = (1 - ease(t / 1.6)) * Math.PI * 6;
      st.position.y = Math.sin(t * 2) * 0.1;
      if (!popped && t > 0.7) { popped = true; burst(80, new THREE.Vector3(0, 0, 0.5), 5.5); }
    };
  } else {
    const cn = coin(); stage.add(cn);
    let popped = false;
    update = (t) => {
      cn.scale.setScalar(Math.max(0.001, back(t / 0.65)));
      cn.rotation.y = (1 - ease(t / 1.5)) * Math.PI * 6;
      cn.rotation.x = Math.sin(t * 2.2) * 0.12;
      cn.position.y = Math.sin(t * 2) * 0.08;
      if (!popped && t > 0.55) { popped = true; burst(130, new THREE.Vector3(0, 0, 0.5), 6.2); }
    };
  }

  const clock = new THREE.Clock();
  let t = 0;
  renderer.setAnimationLoop(() => {
    const dt = Math.min(0.05, clock.getDelta());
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
