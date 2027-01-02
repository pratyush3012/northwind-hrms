/* Sonu, the portal helper, as a small 3D character drawn with three.js.
   He digs chunks out of a block of ice and tosses them, makes snowballs and throws them, and changes
   his props for the season or festival. Left alone he picks what to do himself, at random times:
   a snowball fight, a nap, a dance, a cup of chai, a spin. All of it is only drawing: he never
   touches anyone's data. buddy.js moves him around the page; this file only draws him.
   The canvas never takes clicks: the button under it does. */
import * as THREE from "./vendor/three.module.min.js";

const root = document.getElementById("buddy");
const canvas = root && root.querySelector(".sonu-canvas");
if (root && canvas) start();

function start() {
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: "low-power" });
  } catch (e) {
    root.classList.add("no-3d");
    return;
  }
  root.classList.add("has-3d");
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  const season = root.getAttribute("data-season") || "winter";
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(28, 1, 0.1, 50);
  camera.position.set(0, 1.55, 9.2);
  camera.lookAt(0, 1.2, 0);
  scene.add(new THREE.HemisphereLight(0xfff4e6, 0x8a6a5a, 1.6));
  const sun = new THREE.DirectionalLight(0xffffff, 2.2);
  sun.position.set(3, 6, 5);
  scene.add(sun);
  const rim = new THREE.DirectionalLight(0xffc48a, 1.1);
  rim.position.set(-4, 3, -3);
  scene.add(rim);

  // toon shading: three flat tones, so he reads like a little animated toy
  const ramp = new THREE.DataTexture(new Uint8Array([90, 170, 255]), 3, 1, THREE.RedFormat);
  ramp.minFilter = ramp.magFilter = THREE.NearestFilter;
  ramp.needsUpdate = true;
  const toon = (c) => new THREE.MeshToonMaterial({ color: c, gradientMap: ramp });

  const LOOK = {
    winter: { jacket: 0xff7a3d, hat: 0x1f9d76, scarf: 0xe8456b },
    christmas: { jacket: 0x1f9d76, hat: 0xe23b3b, scarf: 0xffffff },
    newyear: { jacket: 0xe8456b, hat: 0xffc43d, scarf: 0x1f9d76 },
    holi: { jacket: 0xfff7ec, hat: 0xff4fa0, scarf: 0x1fc1b6 },
    diwali: { jacket: 0xc2410c, hat: 0xffc43d, scarf: 0xffd166 },
    monsoon: { jacket: 0xffc43d, hat: 0x1f9d76, scarf: 0xe8456b },
    summer: { jacket: 0x1fc1b6, hat: 0xffd166, scarf: 0xff7a3d },
    tricolour: { jacket: 0xffffff, hat: 0xff9933, scarf: 0x138808 },
  };
  const look = LOOK[season] || LOOK.winter;
  const snowy = ["winter", "christmas", "newyear", "kites"].includes(season) || !LOOK[season];

  /* --------------------------------------------------------------- the character */
  const sonu = new THREE.Group();
  scene.add(sonu);
  const bodyPivot = new THREE.Group();          // everything above the feet, so he can lean and bob
  sonu.add(bodyPivot);

  const ball = (r, c, x, y, z, sx = 1, sy = 1, sz = 1, parent = bodyPivot) => {
    const m = new THREE.Mesh(new THREE.SphereGeometry(r, 32, 20), typeof c === "number" ? toon(c) : c);
    m.position.set(x, y, z);
    m.scale.set(sx, sy, sz);
    parent.add(m);
    return m;
  };
  const body = ball(0.62, look.jacket, 0, 0.82, 0, 1, 1.05, 0.9);
  ball(0.38, 0xfff3e0, 0, 0.78, 0.38, 1, 1.1, 0.45);                 // tummy patch
  [0.98, 0.78, 0.58].forEach((y) => ball(0.045, 0x3a2a24, 0, y, 0.55)); // buttons

  const head = new THREE.Group();
  head.position.set(0, 1.68, 0);
  bodyPivot.add(head);
  ball(0.6, 0xffd7b5, 0, 0, 0, 1, 0.95, 0.95, head);
  const eyes = [];
  [-0.21, 0.21].forEach((x) => {
    const e = ball(0.095, 0x24160f, x, 0.04, 0.52, 1, 1.25, 0.6, head);
    ball(0.032, 0xffffff, x + 0.03, 0.09, 0.58, 1, 1, 1, head);
    eyes.push(e);
  });
  [-0.36, 0.36].forEach((x) => ball(0.09, 0xff8fa3, x, -0.13, 0.46, 1.3, 0.75, 0.5, head));  // cheeks
  const mouth = new THREE.Mesh(new THREE.TorusGeometry(0.085, 0.022, 8, 20, Math.PI), toon(0x7a2e2e));
  mouth.position.set(0, -0.16, 0.55);
  mouth.rotation.z = Math.PI;
  head.add(mouth);
  ball(0.05, 0xf4a582, 0, -0.04, 0.58, 1, 0.8, 0.8, head);           // nose

  // hat for the season
  const hat = new THREE.Group();
  head.add(hat);
  if (season === "newyear") {
    const cone = new THREE.Mesh(new THREE.ConeGeometry(0.32, 0.7, 24), toon(look.hat));
    cone.position.set(0.05, 0.78, 0); cone.rotation.z = -0.15; hat.add(cone);
    ball(0.08, 0xffffff, 0.1, 1.14, 0, 1, 1, 1, hat);
  } else if (season === "summer") {
    const brim = new THREE.Mesh(new THREE.CylinderGeometry(0.85, 0.85, 0.05, 32), toon(look.hat));
    brim.position.y = 0.42; hat.add(brim);
    ball(0.42, look.hat, 0, 0.5, 0, 1, 0.55, 1, hat);
  } else {
    const dome = new THREE.Mesh(new THREE.SphereGeometry(0.62, 32, 16, 0, Math.PI * 2, 0, Math.PI / 2.1), toon(look.hat));
    dome.position.y = 0.12; dome.scale.set(1, 0.9, 1); hat.add(dome);
    const band = new THREE.Mesh(new THREE.TorusGeometry(0.58, 0.09, 12, 36), toon(season === "christmas" ? 0xffffff : 0xfff3e0));
    band.rotation.x = Math.PI / 2; band.position.y = 0.16; hat.add(band);
    const pom = ball(0.16, season === "christmas" ? 0xffffff : look.scarf, season === "christmas" ? 0.45 : 0, 0.72, 0, 1, 1, 1, hat);
    hat.userData.pom = pom;
  }

  const scarf = new THREE.Mesh(new THREE.TorusGeometry(0.42, 0.12, 12, 30), toon(look.scarf));
  scarf.rotation.x = Math.PI / 2; scarf.position.y = 1.2; bodyPivot.add(scarf);
  const tail = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.42, 0.1), toon(look.scarf));
  tail.position.set(0.22, 0.98, 0.42); tail.rotation.z = 0.15; bodyPivot.add(tail);

  // arms: a pivot at the shoulder, so they can swing
  const arm = (side) => {
    const pivot = new THREE.Group();
    pivot.position.set(0.56 * side, 1.08, 0);
    bodyPivot.add(pivot);
    const sleeve = new THREE.Mesh(new THREE.CapsuleGeometry(0.14, 0.34, 6, 14), toon(look.jacket));
    sleeve.position.y = -0.26; pivot.add(sleeve);
    const hand = new THREE.Group();
    hand.position.y = -0.55; pivot.add(hand);
    ball(0.16, look.scarf, 0, 0, 0, 1, 1, 1, hand);                  // mitten
    pivot.rotation.z = 0.35 * side;
    return { pivot, hand };
  };
  const armL = arm(-1), armR = arm(1);

  const legs = [-0.24, 0.24].map((x) => {
    const pivot = new THREE.Group();
    pivot.position.set(x, 0.32, 0);
    sonu.add(pivot);
    const leg = new THREE.Mesh(new THREE.CapsuleGeometry(0.13, 0.12, 6, 12), toon(0x3b4a6b));
    leg.position.y = -0.1; pivot.add(leg);
    ball(0.17, 0x5a3a2a, 0, -0.26, 0.08, 1.05, 0.7, 1.35, pivot);      // boot
    return pivot;
  });

  // props
  const shovel = new THREE.Group();
  const handle = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 0.95, 10), toon(0x8a5a35));
  handle.position.y = -0.35; shovel.add(handle);
  const blade = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.32, 0.05), new THREE.MeshStandardMaterial({ color: 0xb8c4cc, metalness: 0.7, roughness: 0.3 }));
  blade.position.y = -0.9; shovel.add(blade);
  armR.hand.add(shovel);
  shovel.visible = false;

  const held = ball(0.14, 0xffffff, 0, 0, 0.1, 1, 1, 1, armR.hand);
  held.visible = false;

  // a cutting chai glass for his tea break
  const cup = new THREE.Group();
  const glass = new THREE.Mesh(new THREE.CylinderGeometry(0.17, 0.13, 0.34, 20, 1, true),
    new THREE.MeshStandardMaterial({ color: 0xfff6ea, transparent: true, opacity: 0.7, roughness: 0.15, side: THREE.DoubleSide }));
  cup.add(glass);
  const tea = new THREE.Mesh(new THREE.CylinderGeometry(0.155, 0.125, 0.26, 20), toon(0xc0702a));
  tea.position.y = -0.03; cup.add(tea);
  const foam = new THREE.Mesh(new THREE.CircleGeometry(0.155, 20), toon(0xe9b27a));
  foam.rotation.x = -Math.PI / 2; foam.position.y = 0.1; cup.add(foam);
  cup.position.set(0.05, 0.2, 0.22);
  armL.hand.add(cup);
  cup.visible = false;

  // the little z's that float up while he naps
  const zTex = (() => {
    const c = document.createElement("canvas"); c.width = c.height = 64;
    const g = c.getContext("2d");
    g.font = "700 50px Fraunces, Georgia, serif"; g.textAlign = "center"; g.textBaseline = "middle";
    g.lineWidth = 6; g.strokeStyle = "#ffffff"; g.strokeText("z", 32, 34);
    g.fillStyle = "#3a2418"; g.fillText("z", 32, 34);
    const tx = new THREE.CanvasTexture(c); tx.colorSpace = THREE.SRGBColorSpace; return tx;
  })();
  const jugglers = [0, 1, 2].map(() => {
    const b = new THREE.Mesh(new THREE.SphereGeometry(0.11, 16, 12), toon(snowy ? 0xffffff : 0xff8a3d));
    b.visible = false; scene.add(b); return b;
  });
  const zs = [];
  function puffZ() {
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: zTex, transparent: true, depthWrite: false }));
    sp.position.copy(head.getWorldPosition(new THREE.Vector3())).add(new THREE.Vector3(0.45, 0.55, 0.2));
    sp.scale.setScalar(0.42);
    scene.add(sp);
    zs.push({ sp, age: 0 });
  }
  function updateZ(dt) {
    for (let i = zs.length - 1; i >= 0; i--) {
      const z = zs[i];
      z.age += dt;
      z.sp.position.y += dt * 0.55;
      z.sp.position.x += Math.sin(z.age * 3) * dt * 0.25;
      z.sp.scale.setScalar(0.42 + z.age * 0.2);
      z.sp.material.opacity = Math.max(0, 1 - z.age / 2.2);
      if (z.age > 2.2) { scene.remove(z.sp); z.sp.material.dispose(); zs.splice(i, 1); }
    }
  }

  const iceMat = new THREE.MeshStandardMaterial({ color: 0xbfe9ff, transparent: true, opacity: 0.85, roughness: 0.15, metalness: 0.1 });
  const ice = new THREE.Mesh(new THREE.BoxGeometry(0.75, 0.5, 0.6), iceMat);
  ice.position.set(1.05, 0.25, 0.35); ice.rotation.y = -0.4;
  scene.add(ice);
  const mound = new THREE.Mesh(new THREE.SphereGeometry(1.1, 32, 12, 0, Math.PI * 2, 0, Math.PI / 2), toon(snowy ? 0xffffff : 0xf3e6d4));
  mound.scale.set(1.4, 0.16, 0.9); scene.add(mound);
  const shadow = new THREE.Mesh(new THREE.CircleGeometry(0.7, 32), new THREE.MeshBasicMaterial({ color: 0x3a2418, transparent: true, opacity: 0.16 }));
  shadow.rotation.x = -Math.PI / 2; shadow.position.y = 0.02; scene.add(shadow);
  ice.visible = false;
  let side = 1;                 // which side of him the ice and throws go: away from the screen edge

  // festival props in the left hand
  let sparkler = null, umbrella = null;
  if (season === "diwali") {
    sparkler = new THREE.Group();
    const stick = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.02, 0.7, 6), toon(0x777777));
    stick.position.y = 0.3; sparkler.add(stick);
    armL.hand.add(sparkler);
  }
  if (season === "monsoon") {
    umbrella = new THREE.Group();
    const top = new THREE.Mesh(new THREE.ConeGeometry(0.9, 0.35, 10, 1, true), new THREE.MeshToonMaterial({ color: 0x1f9d76, gradientMap: ramp, side: THREE.DoubleSide }));
    top.position.y = 1.05; umbrella.add(top);
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.025, 0.025, 1.1, 6), toon(0x5a3a2a));
    pole.position.y = 0.5; umbrella.add(pole);
    armL.hand.add(umbrella);
    armL.pivot.rotation.z = -2.6;
  }

  /* --------------------------------------------------------------- little flying bits */
  const bits = [];
  const chunkGeo = new THREE.DodecahedronGeometry(0.11, 0);
  const puffGeo = new THREE.SphereGeometry(0.09, 10, 8);
  const GULAL = [0xff4fa0, 0x1fc1b6, 0x8bd346, 0xffd166, 0xff8a3d, 0x7f5af0];
  function spawn(geo, color, pos, vel, life, spin = 6, opts = {}) {
    const mat = opts.standard ? iceMat.clone() : new THREE.MeshToonMaterial({ color, gradientMap: ramp, transparent: true });
    if (opts.standard) mat.color.setHex(color);
    const m = new THREE.Mesh(geo, mat);
    m.position.copy(pos);
    if (opts.scale) m.scale.setScalar(opts.scale);
    scene.add(m);
    bits.push({ m, v: vel.clone(), life, age: 0, spin: new THREE.Vector3(Math.random() * spin, Math.random() * spin, Math.random() * spin),
                g: opts.g === undefined ? 9 : opts.g, grow: opts.grow || 0, splat: opts.splat || null });
  }
  function updateBits(dt) {
    for (let i = bits.length - 1; i >= 0; i--) {
      const b = bits[i];
      b.age += dt;
      b.v.y -= b.g * dt;
      b.m.position.addScaledVector(b.v, dt);
      b.m.rotation.x += b.spin.x * dt; b.m.rotation.y += b.spin.y * dt;
      if (b.grow) b.m.scale.multiplyScalar(1 + b.grow * dt);
      const left = 1 - b.age / b.life;
      b.m.material.opacity = Math.max(0, Math.min(1, left * 2));
      if (b.splat && b.m.position.y < 0.1) { b.splat(b.m.position.clone()); b.splat = null; b.age = b.life; }
      if (b.age >= b.life) { scene.remove(b.m); b.m.material.dispose(); bits.splice(i, 1); }
    }
  }
  const handWorld = () => armR.hand.getWorldPosition(new THREE.Vector3());

  /* --------------------------------------------------------------- what he's doing */
  let action = "idle", actT = 0, lastAction = 0, thrown = false, dug = 0;
  const ACTIONS = snowy ? ["dig", "throw", "dig", "throw", "wave"] :
    season === "holi" ? ["throw", "jump", "throw"] :
    season === "diwali" ? ["sparkle", "wave", "sparkle"] :
    season === "monsoon" ? ["jump", "wave"] : ["throw", "wave", "jump"];
  // what he may pick by himself when nobody is talking to him
  const FREE = ["dance", "chai", "sleep", "spin", "laugh", "wave", "stretch", "juggle", "kick", "peek", "sit", "flip",
                "jump"].concat(snowy ? ["snowfight", "dig", "throw", "shiver"] : ACTIONS);
  let nextFree = 3 + Math.random() * 4, last = "", queue = [];
  const recent = [];
  function pickFree() {
    // a real random pick that never repeats any of the last four things he did
    const fresh = FREE.filter((a) => !recent.includes(a));
    const a = fresh[Math.floor(Math.random() * fresh.length)];
    recent.push(a); if (recent.length > 4) recent.shift();
    return a;
  }
  function act(name) {
    if (!name && action !== "idle") return;          // a nudge while he's busy doesn't cut him off
    if (!name) name = pickFree();
    if (name === "snowfight") { queue = ["throw"]; name = "throw"; }
    action = name;
    if (!snowy && action === "dig") action = "throw";
    last = action;
    actT = 0; thrown = false; dug = 0;
    shovel.visible = action === "dig";
    cup.visible = action === "chai";
    jugglers.forEach((b) => (b.visible = action === "juggle"));
    held.visible = false;
  }
  function done() {
    action = "idle"; lastAction = t; shovel.visible = false; cup.visible = false;
    jugglers.forEach((b) => (b.visible = false));
    if (queue.length) { act(queue.shift()); return; }
    nextFree = t + 4 + Math.random() * 9;          // a random pause before he picks something again
  }
  window.sonuAct = act;
  window.__sonuState = () => ({ action, actT });

  function throwBall() {
    const dir = side;
    const color = season === "holi" ? GULAL[Math.floor(Math.random() * GULAL.length)] : 0xffffff;
    spawn(puffGeo, color, handWorld(), new THREE.Vector3(2.6 * dir, 4.2, 1.2), 1.6, 3, {
      scale: 1.6, splat: (p) => {
        for (let i = 0; i < 12; i++) {
          const a = Math.random() * Math.PI * 2;
          spawn(puffGeo, season === "holi" ? GULAL[i % GULAL.length] : 0xffffff, p,
                new THREE.Vector3(Math.cos(a) * 1.8, 1.5 + Math.random() * 2, Math.sin(a) * 0.8), 0.9, 4, { scale: 0.7 });
        }
      } });
  }
  function digBurst() {
    const from = ice.position.clone().add(new THREE.Vector3(0, 0.3, 0));
    for (let i = 0; i < 5; i++) {
      spawn(chunkGeo, 0xd7f3ff, from, new THREE.Vector3(side * (0.8 + Math.random() * 1.6), 3 + Math.random() * 2.2, (Math.random() - 0.3) * 1.5),
            1.4, 9, { standard: true, scale: 0.7 + Math.random() * 0.7 });
    }
    for (let i = 0; i < 6; i++) {
      spawn(puffGeo, 0xffffff, from, new THREE.Vector3(side * (Math.random() - 0.2) * 2, 1 + Math.random() * 1.5, Math.random()), 0.8, 2, { scale: 0.6, g: 3 });
    }
    ice.userData.cut = Math.min(0.55, (ice.userData.cut || 0) + 0.15);
  }
  function sparks(dt) {
    if (!sparkler || Math.random() > dt * 60) return;
    const tip = sparkler.localToWorld(new THREE.Vector3(0, 0.68, 0));
    for (let i = 0; i < 2; i++) {
      const a = Math.random() * Math.PI * 2;
      spawn(puffGeo, [0xffd166, 0xffffff, 0xff8a3d][i % 3], tip, new THREE.Vector3(Math.cos(a) * 1.6, Math.random() * 2, Math.sin(a) * 1.6), 0.45, 2, { scale: 0.35, g: 2 });
    }
  }

  /* --------------------------------------------------------------- size and loop */
  function resize() {
    const r = canvas.getBoundingClientRect();
    const w = Math.max(60, r.width), h = Math.max(60, r.height);
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(canvas);
  resize();

  const clock = new THREE.Clock();
  let t = 0, blinkAt = 2, facing = 0;
  function frame() {
    const dt = Math.min(0.05, clock.getDelta());
    t += dt; actT += dt;
    const walking = root.classList.contains("walking");
    if (action === "idle" || actT < 0.05) {
      const r = root.getBoundingClientRect();
      side = r.left + r.width / 2 > window.innerWidth - 190 ? -1 : 1;
    }
    // the ice block appears for digging and melts away after
    const iceWant = snowy && action === "dig" && !walking ? 1 : 0;
    ice.userData.s = (ice.userData.s || 0) + (iceWant - (ice.userData.s || 0)) * Math.min(1, dt * 7);
    ice.visible = ice.userData.s > 0.02;
    ice.position.x = 1.05 * side; ice.rotation.y = -0.4 * side;
    ice.scale.x = ice.scale.z = ice.userData.s;
    if (!iceWant && ice.userData.s < 0.05) ice.userData.cut = 0;
    ice.scale.y = Math.max(0.001, ice.userData.s * (1 - (ice.userData.cut || 0)));
    ice.position.y = 0.25 * ice.scale.y;
    const left = root.classList.contains("facing-left");
    const hover = root.classList.contains("hover") || root.classList.contains("chatting");

    // turn toward where he walks, face you otherwise
    const want = walking ? (left ? -1.1 : 1.1) : 0;
    facing += (want - facing) * Math.min(1, dt * 6);
    sonu.rotation.y = facing;
    // use the hand nearest the ice or the throw: mirror him when they go to his left
    sonu.scale.x = !walking && (action === "dig" || action === "throw") ? side : 1;

    // reset pose each frame, then add the current action on top
    bodyPivot.position.y = Math.sin(t * 2.2) * 0.03;
    bodyPivot.rotation.x = 0; bodyPivot.rotation.z = Math.sin(t * 1.1) * 0.02;
    armL.pivot.rotation.set(0, 0, umbrella ? -2.6 : -0.35);
    armR.pivot.rotation.set(0, 0, 0.35);
    legs[0].rotation.x = legs[1].rotation.x = 0;
    head.rotation.set(0, Math.sin(t * 0.7) * 0.25, 0);
    sonu.position.y = 0;
    eyes.forEach((e) => (e.scale.y = 1.25));
    armL.pivot.rotation.y = 0;
    if (action !== "stretch") mouth.scale.set(1, 1, 1);
    mouth.rotation.z = Math.PI;
    if (action !== "bump") { sonu.scale.y = 1; sonu.scale.z = 1; }

    if (walking) {
      const s = Math.sin(t * 11);
      legs[0].rotation.x = s * 0.6; legs[1].rotation.x = -s * 0.6;
      armL.pivot.rotation.x = -s * 0.5; armR.pivot.rotation.x = s * 0.5;
      bodyPivot.position.y = Math.abs(Math.cos(t * 11)) * 0.08;
      shovel.visible = false; held.visible = false;
    } else if (hover && action === "idle") {
      armR.pivot.rotation.z = 2.5 + Math.sin(t * 12) * 0.35;        // waves at you
      head.rotation.z = 0.12;
    } else if (action === "dig") {
      // three swings into the ice, chunks fly out at the bottom of each swing
      const p = (actT % 1.05) / 1.05;
      const swing = p < 0.55 ? p / 0.55 : 1 - (p - 0.55) / 0.45;
      armR.pivot.rotation.x = -0.3 - swing * 1.2;
      armR.pivot.rotation.z = 0.2;
      armL.pivot.rotation.x = -0.3 - swing * 1.0;
      armL.pivot.rotation.z = -0.1;
      bodyPivot.rotation.x = 0.15 + swing * 0.35;
      head.rotation.y = 0.5 * side;
      sonu.rotation.y = 0.45 * side;
      const count = Math.floor(actT / 1.05);
      if (p > 0.55 && dug <= count) { dug = count + 1; digBurst(); }
      if (actT > 3.2) done();
    } else if (action === "throw") {
      if (actT < 0.6) {                                            // scoop snow
        bodyPivot.rotation.x = actT / 0.6 * 0.5;
        armR.pivot.rotation.x = -actT / 0.6 * 0.9;
      } else if (actT < 1.2) {                                     // pat it into a ball
        held.visible = true;
        bodyPivot.rotation.x = 0.5 - (actT - 0.6) / 0.6 * 0.5;
        armR.pivot.rotation.x = -0.9; armL.pivot.rotation.x = -0.9;
        armL.pivot.rotation.z = -0.1 + Math.sin(actT * 30) * 0.1;
      } else if (actT < 1.6) {                                     // wind up
        armR.pivot.rotation.x = -0.9 + (actT - 1.2) / 0.4 * 3.6;
        bodyPivot.rotation.x = -0.15;
      } else if (actT < 2.1) {                                     // throw
        armR.pivot.rotation.x = 2.7 - (actT - 1.6) / 0.5 * 4.2;
        bodyPivot.rotation.x = 0.2;
        if (!thrown && actT > 1.75) { thrown = true; held.visible = false; throwBall(); }
      } else done();
    } else if (action === "jump") {
      const j = Math.sin(Math.min(1, actT / 0.7) * Math.PI);
      sonu.position.y = j * 0.7;
      armL.pivot.rotation.z = umbrella ? -2.6 : -2.2 * j - 0.35;
      armR.pivot.rotation.z = 2.2 * j + 0.35;
      if (actT > 0.68 && !thrown) {
        thrown = true;
        for (let i = 0; i < 14; i++) {
          const a = Math.random() * Math.PI * 2;
          spawn(puffGeo, season === "holi" ? GULAL[i % GULAL.length] : season === "monsoon" ? 0x7cc6ff : 0xffffff,
                new THREE.Vector3(0, 0.1, 0), new THREE.Vector3(Math.cos(a) * 2, 2 + Math.random() * 2, Math.sin(a)), 0.9, 3, { scale: 0.8 });
        }
      }
      if (actT > 1.2) done();
    } else if (action === "sparkle") {
      armL.pivot.rotation.z = -1.6 + Math.sin(actT * 6) * 0.9;
      armL.pivot.rotation.x = -0.6;
      if (actT > 3) done();
    } else if (action === "wave") {
      armR.pivot.rotation.z = 2.5 + Math.sin(actT * 12) * 0.35;
      if (actT > 1.6) done();
    } else if (action === "sleep") {
      // nods off: head drops, slow breathing, z's float up, then a little start as he wakes
      const k = Math.min(1, actT / 0.8) * (actT > 5 ? Math.max(0, 1 - (actT - 5) / 0.3) : 1);
      head.rotation.set(0.25 * k, 0, 0.38 * k);
      bodyPivot.rotation.z = 0.12 * k;
      bodyPivot.rotation.x = 0.1 * k;
      bodyPivot.position.y = Math.sin(t * 1.6) * 0.04 * k;
      armL.pivot.rotation.z = -0.12; armR.pivot.rotation.z = 0.12;
      eyes.forEach((e) => (e.scale.y = 1.25 * (1 - 0.88 * k)));
      if (actT > 0.8 && actT < 5 && Math.floor(actT / 0.9) !== Math.floor((actT - dt) / 0.9)) puffZ();
      if (actT > 5.3 && actT < 5.6) sonu.position.y = Math.sin((actT - 5.3) / 0.3 * Math.PI) * 0.25;
      if (actT > 5.8) done();
    } else if (action === "dance") {
      const b = actT * 7.5;
      sonu.position.y = Math.abs(Math.sin(b)) * 0.14;
      bodyPivot.rotation.z = Math.sin(b) * 0.2;
      sonu.rotation.y = facing + Math.sin(b / 2) * 0.55;
      armL.pivot.rotation.z = -1.9 - Math.sin(b) * 0.7;
      armR.pivot.rotation.z = 1.9 - Math.sin(b) * 0.7;
      armL.pivot.rotation.x = armR.pivot.rotation.x = -0.3;
      legs[0].rotation.x = Math.sin(b) * 0.45; legs[1].rotation.x = -Math.sin(b) * 0.45;
      head.rotation.z = -Math.sin(b) * 0.18;
      if (actT > 4.2) done();
    } else if (action === "chai") {
      // two sips from the glass, steam curling up in between
      const sip = (a, z) => Math.max(0, Math.min(1, (actT - a) / 0.35, (z - actT) / 0.35));
      const k = Math.max(sip(0.9, 2.0), sip(2.7, 3.8));
      armL.pivot.rotation.x = -1.75 * k;
      armL.pivot.rotation.z = -0.5 + 0.9 * k;
      armL.pivot.rotation.y = 0.5 * k;
      head.rotation.x = -0.18 * k;
      if (k > 0.8) eyes.forEach((e) => (e.scale.y = 0.55));
      if (Math.random() < dt * 5) {
        const p = cup.getWorldPosition(new THREE.Vector3()).add(new THREE.Vector3(0, 0.18, 0));
        spawn(puffGeo, 0xffffff, p, new THREE.Vector3((Math.random() - 0.5) * 0.3, 0.6, 0), 1.1, 1, { scale: 0.45, g: -0.2, grow: 0.6 });
      }
      if (actT > 4.6) done();
    } else if (action === "spin") {
      const k = Math.min(1, actT / 1.1);
      const e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
      sonu.rotation.y = facing + e * Math.PI * 2;
      sonu.position.y = Math.sin(k * Math.PI) * 0.35;
      armL.pivot.rotation.z = -1.4; armR.pivot.rotation.z = 1.4;
      if (actT > 1.25) done();
    } else if (action === "laugh") {
      const shake = Math.sin(actT * 28) * 0.05;
      bodyPivot.rotation.x = -0.12 + shake;
      bodyPivot.position.y = Math.abs(Math.sin(actT * 14)) * 0.06;
      head.rotation.x = -0.22 + shake;
      armL.pivot.rotation.set(-0.7, 0, -0.75); armR.pivot.rotation.set(-0.7, 0, 0.75);
      eyes.forEach((e) => (e.scale.y = 0.4));
      if (actT > 1.9) done();
    } else if (action === "held") {
      // dangling from your pointer: legs kicking, arms flailing, mouth wide open
      legs[0].rotation.x = Math.sin(t * 16) * 0.8; legs[1].rotation.x = -Math.sin(t * 16) * 0.8;
      armL.pivot.rotation.z = -2.4 + Math.sin(t * 13) * 0.5; armR.pivot.rotation.z = 2.4 - Math.sin(t * 13 + 1) * 0.5;
      bodyPivot.rotation.z = Math.sin(t * 6) * 0.2;
      head.rotation.x = -0.2;
      mouth.scale.set(1.2, 2.2, 1); mouth.rotation.z = 0;
      if (!root.classList.contains("held")) { mouth.rotation.z = Math.PI; }
    } else if (action === "fly") {
      // tumbling through the air
      bodyPivot.rotation.x = -t * 9;
      armL.pivot.rotation.z = -2.6; armR.pivot.rotation.z = 2.6;
      legs[0].rotation.x = 0.6; legs[1].rotation.x = -0.6;
      mouth.scale.set(1.2, 2.2, 1); mouth.rotation.z = 0;
      if (!root.classList.contains("flying")) { mouth.rotation.z = Math.PI; act("dizzy"); }
    } else if (action === "bump") {
      // squashed for a moment on a bounce
      const k = Math.max(0, 1 - actT / 0.25);
      sonu.scale.y = 1 - 0.3 * k; sonu.scale.z = 1 + 0.2 * k;
      mouth.scale.set(1.2, 2.2, 1); mouth.rotation.z = 0;
      if (actT > 0.25) { sonu.scale.y = sonu.scale.z = 1; mouth.rotation.z = Math.PI; action = root.classList.contains("flying") ? "fly" : "dizzy"; actT = 0; }
    } else if (action === "dizzy") {
      // lands, wobbles with his head going round, then shakes it off
      const k = Math.max(0, 1 - actT / 2.4);
      head.rotation.z = Math.sin(actT * 7) * 0.35 * k;
      head.rotation.x = Math.cos(actT * 7) * 0.2 * k;
      bodyPivot.rotation.z = Math.sin(actT * 7 + 1) * 0.15 * k;
      eyes.forEach((e) => (e.scale.y = 1.25 * (0.45 + 0.55 * (1 - k))));
      if (actT < 0.2) { sonu.scale.y = 1 - 0.25 * (1 - actT / 0.2); }
      if (Math.random() < dt * 6 * k) {
        const a = actT * 7;
        spawn(puffGeo, 0xffd166, head.getWorldPosition(new THREE.Vector3()).add(new THREE.Vector3(Math.cos(a) * 0.6, 0.7, Math.sin(a) * 0.6)),
              new THREE.Vector3(0, 0.2, 0), 0.5, 2, { scale: 0.35, g: 0 });
      }
      if (actT > 2.6) done();
    } else if (action === "stretch") {
      // a big yawn and a stretch, arms up, up on his toes
      const k = Math.sin(Math.min(1, actT / 2.2) * Math.PI);
      armL.pivot.rotation.z = -0.35 - 2.6 * k; armR.pivot.rotation.z = 0.35 + 2.6 * k;
      bodyPivot.rotation.x = -0.18 * k; head.rotation.x = -0.3 * k;
      sonu.position.y = 0.08 * k;
      eyes.forEach((e) => (e.scale.y = 1.25 * (1 - 0.8 * k)));
      mouth.scale.set(1, 1 + 1.6 * k, 1);
      if (actT > 2.4) { mouth.scale.set(1, 1, 1); done(); }
    } else if (action === "juggle") {
      // three balls looping over his hands
      armL.pivot.rotation.set(-1.0, 0, -0.5 + Math.sin(actT * 9) * 0.25);
      armR.pivot.rotation.set(-1.0, 0, 0.5 - Math.sin(actT * 9 + Math.PI) * 0.25);
      head.rotation.x = -0.35;
      jugglers.forEach((b, i) => {
        const a = actT * 4.2 + (i * Math.PI * 2) / 3;
        b.position.set(Math.cos(a) * 0.45, 1.55 + Math.abs(Math.sin(a)) * 0.9, 0.55);
      });
      if (actT > 4) done();
    } else if (action === "kick") {
      // kicks a little spray of snow
      const k = Math.sin(Math.min(1, actT / 0.6) * Math.PI);
      legs[1].rotation.x = -1.3 * k;
      armL.pivot.rotation.z = -1.1 * k - 0.35; armR.pivot.rotation.x = 0.6 * k;
      bodyPivot.rotation.x = -0.12 * k;
      if (actT > 0.3 && !thrown) {
        thrown = true;
        for (let i = 0; i < 12; i++) spawn(puffGeo, snowy ? 0xffffff : 0xe9c9a0, new THREE.Vector3(0.25, 0.15, 0.4),
          new THREE.Vector3((Math.random() - 0.3) * 1.6, 2 + Math.random() * 1.6, 1 + Math.random()), 0.9, 3, { scale: 0.6 });
      }
      if (actT > 1.1) done();
    } else if (action === "peek") {
      // looks left, then right, as if checking who's around
      const p = actT < 1 ? Math.sin(actT * Math.PI) : -Math.sin((actT - 1) * Math.PI);
      head.rotation.y = 0.9 * p; bodyPivot.rotation.z = -0.12 * p;
      armR.pivot.rotation.set(-1.2, 0, 1.1);                          // hand over the eyes
      if (actT > 2.1) done();
    } else if (action === "sit") {
      // sits down in the snow for a bit, swinging his feet
      const k = Math.min(1, actT / 0.5) * (actT > 3.6 ? Math.max(0, 1 - (actT - 3.6) / 0.4) : 1);
      sonu.position.y = -0.28 * k;
      legs[0].rotation.x = -1.4 * k + Math.sin(actT * 5) * 0.2 * k;
      legs[1].rotation.x = -1.4 * k - Math.sin(actT * 5) * 0.2 * k;
      armL.pivot.rotation.z = -0.7 * k - 0.35; armR.pivot.rotation.z = 0.7 * k + 0.35;
      head.rotation.y = Math.sin(actT * 1.3) * 0.5;
      if (actT > 4) done();
    } else if (action === "flip") {
      // a little backflip
      const k = Math.min(1, actT / 1);
      sonu.position.y = Math.sin(k * Math.PI) * 0.9;
      bodyPivot.rotation.x = -k * Math.PI * 2;
      armL.pivot.rotation.z = -2.2; armR.pivot.rotation.z = 2.2;
      if (actT > 1.15) done();
    } else if (action === "shiver") {
      // brrr: shakes, rubs his arms, breath puffs
      bodyPivot.rotation.z = Math.sin(actT * 60) * 0.05;
      armL.pivot.rotation.set(-0.9, 0, 0.6 + Math.sin(actT * 20) * 0.1);
      armR.pivot.rotation.set(-0.9, 0, -0.6 - Math.sin(actT * 20) * 0.1);
      if (Math.random() < dt * 3) {
        const p = head.getWorldPosition(new THREE.Vector3()).add(new THREE.Vector3(0, -0.15, 0.6));
        spawn(puffGeo, 0xffffff, p, new THREE.Vector3(0, 0.3, 0.6), 1, 1, { scale: 0.5, g: 0, grow: 0.8 });
      }
      if (actT > 2.6) done();
    }
    if (sparkler) sparks(dt);
    if (hat.userData.pom) hat.userData.pom.position.x = (season === "christmas" ? 0.45 : 0) + Math.sin(t * 3) * 0.03;

    // blink
    if (t > blinkAt && !["sleep", "laugh", "chai", "stretch", "dizzy"].includes(action)) {
      const k = (t - blinkAt) / 0.14;
      const s = k < 1 ? 1 - Math.sin(k * Math.PI) * 0.9 : 1;
      eyes.forEach((e) => (e.scale.y = 1.25 * s));
      if (k >= 1) blinkAt = t + 2 + Math.random() * 3;
    }
    // left alone, he picks something to do by himself, at random times
    if (action === "idle" && !walking && !hover && t > nextFree) act(pickFree());

    updateBits(dt);
    updateZ(dt);
    renderer.render(scene, camera);
  }

  if (still) {
    frame();
    return;
  }
  let running = true;
  renderer.setAnimationLoop(frame);
  document.addEventListener("visibilitychange", () => {
    running = !document.hidden;
    renderer.setAnimationLoop(running ? frame : null);
    if (running) clock.getDelta();
  });
  setTimeout(() => act(), 1200 + Math.random() * 1500);
}
