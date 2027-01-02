/* Sonu, the portal helper, as a small 3D character drawn with three.js.
   Left alone he picks something to do at random times, and it always starts with his pocket: he digs
   in, pulls something out and plays with it (a phone for a selfie, a paper plane, a yo-yo, bubbles,
   shades, a magnifying glass, a laddoo, a party popper, a coin, a book, a cutting chai, juggling balls,
   headphones, an eye mask for a nap), then puts it back. All of it is only drawing: he never touches
   anyone's data. buddy.js moves him around the page; this file only draws him.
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
  [0.99, 0.84].forEach((y) => ball(0.045, 0x3a2a24, 0, y, 0.55));     // buttons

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

  /* --------------------------------------------------------------- his pocket and what comes out of it */
  ball(0.3, 0xf1d9b8, 0, 0.53, 0.43, 1.05, 0.5, 0.3);       // a kangaroo pouch on his tummy
  ball(0.3, look.scarf, 0, 0.66, 0.45, 1.08, 0.07, 0.28);

  // the right hand stays upright in his own frame, so whatever he holds stays the right way up
  armR.hand.rotation.order = "ZYX";
  const mesh = (geo, m, parent, x = 0, y = 0, z = 0) => { const k = new THREE.Mesh(geo, m); k.position.set(x, y, z); parent.add(k); return k; };
  const metal = (c) => toon(c);            // flat shaded like him; real metal reads black without a room to reflect
  const group = (parent) => { const g = new THREE.Group(); g.visible = false; parent.add(g); return g; };

  // a phone for a selfie
  const phone = group(armR.hand);
  mesh(new THREE.BoxGeometry(0.22, 0.4, 0.04), toon(0x26262e), phone);
  mesh(new THREE.BoxGeometry(0.19, 0.35, 0.01), toon(look.scarf), phone, 0, 0, 0.021);
  mesh(new THREE.CylinderGeometry(0.035, 0.035, 0.02, 14), metal(0x222222), phone, 0.05, 0.13, 0.03).rotation.x = Math.PI / 2;
  phone.position.set(0, 0.26, 0.06); phone.rotation.y = 0.7; phone.scale.setScalar(1.3);

  // a paper plane
  const planeGeo = new THREE.BufferGeometry();
  planeGeo.setAttribute("position", new THREE.Float32BufferAttribute([
    0, 0, 0.32, -0.26, 0.03, -0.2, 0, -0.02, -0.2,
    0, 0, 0.32, 0, -0.02, -0.2, 0.26, 0.03, -0.2,
    0, 0, 0.32, 0, -0.02, -0.2, 0, -0.1, -0.16], 3));
  planeGeo.computeVertexNormals();
  const paper = new THREE.MeshToonMaterial({ color: 0xfffaf0, gradientMap: ramp, side: THREE.DoubleSide, transparent: true });
  const plane = group(armR.hand);
  mesh(planeGeo, paper, plane);
  plane.position.set(0, 0.14, 0.1); plane.rotation.set(0.5, Math.PI / 2, 0.55); plane.scale.setScalar(1.6);
  const planeFly = new THREE.Mesh(planeGeo, paper.clone()); planeFly.visible = false; planeFly.scale.setScalar(1.6); scene.add(planeFly);
  const planeVel = new THREE.Vector3(); let planeAge = 0;

  // a yo-yo on a string
  const yoyoMake = (parent) => {
    const g = group(parent);
    mesh(new THREE.CylinderGeometry(0.17, 0.17, 0.1, 24), toon(look.hat), g).rotation.x = Math.PI / 2;
    mesh(new THREE.CylinderGeometry(0.07, 0.07, 0.12, 16), toon(0xffffff), g).rotation.x = Math.PI / 2;
    return g;
  };
  const yoyo = yoyoMake(armR.hand); yoyo.position.set(0, -0.22, 0.08);
  const yoyoFly = yoyoMake(scene);
  const string = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]),
    new THREE.LineBasicMaterial({ color: 0x5a3a2a }));
  string.visible = false; scene.add(string);

  // a bubble wand
  const wand = group(armR.hand);
  mesh(new THREE.CylinderGeometry(0.02, 0.02, 0.46, 8), toon(0x1fc1b6), wand, 0, 0.12, 0);
  mesh(new THREE.TorusGeometry(0.1, 0.018, 8, 24), toon(0xff4fa0), wand, 0, 0.44, 0);
  wand.position.set(-0.05, 0.05, 0.12); wand.rotation.x = -0.5;
  const BUBBLES = [0xbfe9ff, 0xffd1e8, 0xd6ffd9, 0xfff1bf];

  // shades, first in the hand, then on his face
  const shadesMake = (parent) => {
    const g = group(parent), dark = metal(0x17171b);
    [-0.2, 0.2].forEach((x) => {
      const lens = mesh(new THREE.CylinderGeometry(0.16, 0.16, 0.04, 24), dark, g, x, 0, 0);
      lens.rotation.x = Math.PI / 2; lens.scale.z = 0.78;
    });
    mesh(new THREE.BoxGeometry(0.12, 0.03, 0.03), dark, g, 0, 0.05, 0);
    return g;
  };
  const shadesHand = shadesMake(armR.hand); shadesHand.position.set(-0.1, 0.2, 0.1); shadesHand.scale.setScalar(0.7);
  const shadesHead = shadesMake(head); shadesHead.position.set(0, 0.05, 0.58);

  // a magnifying glass
  const glassMag = group(armR.hand);
  mesh(new THREE.CylinderGeometry(0.03, 0.035, 0.3, 10), toon(0x8a5a35), glassMag, 0, 0.05, 0);
  mesh(new THREE.TorusGeometry(0.15, 0.025, 10, 28), metal(0xd4a94a), glassMag, 0, 0.36, 0);
  mesh(new THREE.CircleGeometry(0.14, 28), new THREE.MeshStandardMaterial({ color: 0xcfeaff, transparent: true, opacity: 0.35, roughness: 0.05 }), glassMag, 0, 0.36, 0.005);
  glassMag.position.set(-0.08, 0.1, 0.12);

  // a laddoo for a snack
  const laddoo = group(armR.hand);
  mesh(new THREE.DodecahedronGeometry(0.14, 1), toon(0xf5a524), laddoo);
  [[0.05, 0.08, 0.11], [-0.07, 0.03, 0.12], [0.02, -0.06, 0.13]].forEach((q) => mesh(new THREE.SphereGeometry(0.018, 6, 4), toon(0xfff3d6), laddoo, q[0], q[1], q[2]));
  laddoo.position.set(0, 0.14, 0.12); laddoo.scale.setScalar(1.35);

  // a party popper
  const popper = group(armR.hand);
  mesh(new THREE.ConeGeometry(0.1, 0.32, 18), toon(0xff4fa0), popper, 0, 0.16, 0).rotation.x = Math.PI;
  mesh(new THREE.TorusGeometry(0.085, 0.02, 8, 20), toon(0xffd166), popper, 0, 0.27, 0).rotation.x = Math.PI / 2;
  popper.position.set(0, 0.14, 0.06); popper.scale.setScalar(1.5);

  // a coin to flip
  const coinGeo = new THREE.CylinderGeometry(0.14, 0.14, 0.035, 24), gold = toon(0xffc93c);
  const coin = group(armR.hand); mesh(coinGeo, gold, coin).rotation.x = Math.PI / 2; coin.position.set(0, 0.12, 0.08);
  const coinFly = mesh(coinGeo, gold, scene); coinFly.visible = false;
  let coinFrom = new THREE.Vector3(), coinHappy = true;

  // a little book, open towards him
  const book = group(armR.hand);
  [-1, 1].forEach((sd) => {
    const half = new THREE.Group(); half.rotation.y = -0.38 * sd; book.add(half);
    mesh(new THREE.BoxGeometry(0.28, 0.38, 0.03), toon(look.hat), half, 0.14 * sd, 0, 0);
    mesh(new THREE.BoxGeometry(0.26, 0.35, 0.02), toon(0xfffaf0), half, 0.135 * sd, 0, -0.022);
    mesh(new THREE.BoxGeometry(0.2, 0.035, 0.01), toon(0xffd166), half, 0.14 * sd, 0.08, 0.02);
  });
  book.position.set(-0.3, 0.12, 0.14);

  // a cutting chai glass for his tea break
  const cup = group(armR.hand);
  const glass = new THREE.Mesh(new THREE.CylinderGeometry(0.17, 0.13, 0.34, 20, 1, true),
    new THREE.MeshStandardMaterial({ color: 0xfff6ea, transparent: true, opacity: 0.7, roughness: 0.15, side: THREE.DoubleSide }));
  cup.add(glass);
  const tea = new THREE.Mesh(new THREE.CylinderGeometry(0.155, 0.125, 0.26, 20), toon(0xc0702a));
  tea.position.y = -0.03; cup.add(tea);
  const foam = new THREE.Mesh(new THREE.CircleGeometry(0.155, 20), toon(0xe9b27a));
  foam.rotation.x = -Math.PI / 2; foam.position.y = 0.1; cup.add(foam);
  cup.position.set(-0.04, 0.16, 0.14);

  // juggling balls: one comes out of the pocket, then three are in the air
  const jugCols = [look.jacket, look.hat, look.scarf];
  const jugBall = group(armR.hand); mesh(new THREE.SphereGeometry(0.11, 16, 12), toon(jugCols[0]), jugBall); jugBall.position.set(0, 0.1, 0.08);
  const jugglers = jugCols.map((c) => { const b = new THREE.Mesh(new THREE.SphereGeometry(0.11, 16, 12), toon(c)); b.visible = false; scene.add(b); return b; });

  // headphones for a dance
  const phonesMake = (parent) => {
    const g = group(parent), dark = toon(0x2a2a30);
    mesh(new THREE.TorusGeometry(0.72, 0.055, 8, 28, Math.PI), dark, g);
    [-0.7, 0.7].forEach((x) => {
      const cupM = mesh(new THREE.CylinderGeometry(0.2, 0.2, 0.14, 20), dark, g, x, -0.02, 0); cupM.rotation.z = Math.PI / 2;
      const ring = mesh(new THREE.CylinderGeometry(0.15, 0.15, 0.15, 20), toon(look.scarf), g, x * 1.02, -0.02, 0); ring.rotation.z = Math.PI / 2;
    });
    return g;
  };
  const phonesHand = phonesMake(armR.hand); phonesHand.scale.setScalar(0.32); phonesHand.position.set(-0.05, 0.14, 0.1);
  const phonesHead = phonesMake(head); phonesHead.position.set(0, 0.05, 0);

  // an eye mask for a nap
  const maskMake = (parent) => {
    const g = group(parent);
    mesh(new THREE.SphereGeometry(0.2, 20, 12), toon(0x2b3a55), g).scale.set(2.3, 0.85, 0.45);
    [-0.2, 0.2].forEach((x) => mesh(new THREE.TorusGeometry(0.06, 0.012, 6, 12, Math.PI), toon(0xffffff), g, x, -0.01, 0.09));
    return g;
  };
  const maskHand = maskMake(armR.hand); maskHand.scale.setScalar(0.55); maskHand.position.set(-0.05, 0.14, 0.12);
  const maskHead = maskMake(head); maskHead.position.set(0, 0.05, 0.5);

  // little glyphs that float up: z's while he naps, notes while he dances
  const glyph = (ch, col) => {
    const c = document.createElement("canvas"); c.width = c.height = 64;
    const g = c.getContext("2d");
    g.font = "700 50px Fraunces, Georgia, serif"; g.textAlign = "center"; g.textBaseline = "middle";
    g.lineWidth = 6; g.strokeStyle = "#ffffff"; g.strokeText(ch, 32, 34);
    g.fillStyle = col; g.fillText(ch, 32, 34);
    const tx = new THREE.CanvasTexture(c); tx.colorSpace = THREE.SRGBColorSpace; return tx;
  };
  const zTex = glyph("z", "#3a2418"), noteTex = glyph("\u266a", "#c2410c");
  const zs = [];
  function puffZ(tex = zTex) {
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false }));
    sp.position.copy(head.getWorldPosition(new THREE.Vector3())).add(new THREE.Vector3((Math.random() < 0.5 ? -1 : 1) * 0.5, 0.55, 0.2));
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
  let side = 1;                 // which side of him a throw goes: away from the screen edge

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
  const confettiGeo = new THREE.BoxGeometry(0.13, 0.065, 0.01);
  const puffGeo = new THREE.SphereGeometry(0.09, 10, 8);
  const GULAL = [0xff4fa0, 0x1fc1b6, 0x8bd346, 0xffd166, 0xff8a3d, 0x7f5af0];
  function spawn(geo, color, pos, vel, life, spin = 6, opts = {}) {
    const mat = opts.mat ? opts.mat.clone() : new THREE.MeshToonMaterial({ color, gradientMap: ramp, transparent: true });
    if (opts.mat && color !== null) mat.color.setHex(color);
    const m = new THREE.Mesh(geo, mat);
    m.position.copy(pos);
    if (opts.scale) m.scale.setScalar(opts.scale);
    scene.add(m);
    bits.push({ m, v: vel.clone(), life, age: 0, spin: new THREE.Vector3(Math.random() * spin, Math.random() * spin, Math.random() * spin),
                g: opts.g === undefined ? 9 : opts.g, grow: opts.grow || 0, splat: opts.splat || null, op: opts.op || (opts.mat ? opts.mat.opacity : 1) });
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
      b.m.material.opacity = Math.max(0, Math.min(b.op, left * 2 * b.op));
      if (b.splat && b.m.position.y < 0.1) { b.splat(b.m.position.clone()); b.splat = null; b.age = b.life; }
      if (b.age >= b.life) { scene.remove(b.m); b.m.material.dispose(); bits.splice(i, 1); }
    }
  }
  const handWorld = () => armR.hand.getWorldPosition(new THREE.Vector3());

  /* --------------------------------------------------------------- what he's doing */
  let action = "idle", actT = 0, lastAction = 0, thrown = false, stowFrom = null;
  const R = armR.pivot.rotation, L = armL.pivot.rotation;
  const mix = (a, b, k) => a + (b - a) * k;
  const sm = (k) => { k = Math.max(0, Math.min(1, k)); return k * k * (3 - 2 * k); };
  const bump = (u, a, z, e = 0.3) => Math.max(0, Math.min(1, (u - a) / e, (z - u) / e));     // 0 → 1 → 0 between a and z
  const crossed = (u, at, dt) => u >= at && u - dt < at;
  const PRESENT = { x: -1.25, z: -0.2 };
  const POUCH = { x: -0.7, z: -0.62 };                     // hand down in the pouch                  // holding something up in front of his chest
  const MOUTH = { x: -1.8, z: -0.42, y: -0.45 };           // bringing it up to his face
  const rArm = (x, z, y = 0) => { R.x = x; R.z = z; R.y = y; };
  const lArm = (x, z, y = 0) => { if (!umbrella) { L.x = x; L.z = z; L.y = y; } };
  const fromPresent = (x, z, y, k) => rArm(mix(PRESENT.x, x, k), mix(PRESENT.z, z, k), mix(0, y, k));
  const fromRest = (x, z, y, k) => lArm(mix(0, x, k), mix(-0.35, z, k), mix(0, y, k));
  const wp = (o, x = 0, y = 0, z = 0) => o.localToWorld(new THREE.Vector3(x, y, z));
  const swap = (a, b, toB) => { a.visible = !toB; b.visible = toB; };
  const happyEyes = (k) => eyes.forEach((e) => (e.scale.y = 1.25 * (1 - 0.6 * k)));
  const openMouth = (sx, sy) => mouth.scale.set(sx, sy, 1);        // a wide open grin

  // each trick: what he pulls out, how long he plays with it, and the moves while he does
  const POCKET = {
    selfie: { prop: phone, use: 2.4, run(u, dt) {
      const k = sm(u / 0.35);
      fromPresent(-2.35, 0.95, 0, k);
      fromRest(-2.1, 0.7, 0.3, sm((u - 0.25) / 0.3));                      // a peace sign by his cheek
      head.rotation.set(-0.12 * k, 0.32 * k, -0.15 * k);
      bodyPivot.rotation.z = -0.08 * k;
      mouth.scale.set(1 + 0.5 * k, 1 + 0.8 * k, 1);
      if (crossed(u, 1.0, dt) || crossed(u, 1.7, dt)) flash(wp(phone, 0, 0, 0.05));
      if (bump(u, 0.95, 1.2, 0.05) || bump(u, 1.65, 1.9, 0.05)) happyEyes(1);
    } },
    plane: { prop: plane, use: 1.9, mirror: true, run(u, dt) {
      if (u < 0.5) { const k = sm(u / 0.5); fromPresent(0.55, 0.45, 0, k); bodyPivot.rotation.x = -0.15 * k; head.rotation.y = 0.35 * k; }
      else if (u < 0.8) {
        const k = sm((u - 0.5) / 0.3);
        rArm(mix(0.55, -2.5, k), mix(0.45, 0.3, k)); bodyPivot.rotation.x = mix(-0.15, 0.22, k); head.rotation.y = 0.35;
        if (crossed(u, 0.64, dt)) launchPlane();
      } else {
        const k = sm((u - 0.8) / 0.4);
        rArm(mix(-2.5, -0.6, k), 0.3); bodyPivot.rotation.x = 0.22 * (1 - k);
        fromRest(-2.3, 0.75, 0.4, k);                                          // hand over his eyes, watching it go
        head.rotation.set(-0.3 * k, 0.55 * k, 0);
      }
    } },
    yoyo: { prop: yoyo, use: 3.15, run(u) {
      const k = sm(u / 0.3), len = 0.1 + 0.82 * Math.pow(Math.sin(Math.PI * u / 1.05), 2);
      fromPresent(-1.15 + 0.22 * Math.cos(2 * Math.PI * u / 1.05), -0.05, 0, k);
      yoyo.visible = false; yoyoFly.visible = string.visible = true;
      const h = wp(armR.hand);
      yoyoFly.position.set(h.x, h.y - 0.12 - len, h.z + 0.08);
      yoyoFly.rotation.z -= 0.35;
      string.geometry.setFromPoints([h, yoyoFly.position.clone().add(new THREE.Vector3(0, 0.05, 0))]);
      head.rotation.x = 0.1 + 0.3 * len;
      bodyPivot.position.y += Math.sin(u * 6) * 0.015;
    } },
    bubbles: { prop: wand, use: 3.2, run(u, dt) {
      const k = sm(u / 0.4);
      fromPresent(MOUTH.x, MOUTH.z, MOUTH.y, k);
      if (u > 0.45 && u < 2.9) {
        mouth.scale.set(0.5, 0.8, 1);                                        // lips pursed, blowing
        head.rotation.y = Math.sin(u * 1.6) * 0.15;
        if (Math.random() < dt * 8) {
          const r = wp(wand, 0, 0.44, 0), sz = 0.6 + Math.random() * 0.9;
          spawn(puffGeo, BUBBLES[Math.floor(Math.random() * 4)], r, new THREE.Vector3(side * (0.2 + Math.random() * 0.9), 0.5 + Math.random() * 0.6, 0.4 + Math.random() * 0.4),
                2.2, 0.5, { scale: sz, g: -0.25, grow: 0.08, op: 0.6 });
        }
      }
    } },
    shades: { prop: shadesHand, use: 3.4, run(u) {
      if (u < 0.5) { fromPresent(-2.05, -0.35, -0.35, sm(u / 0.45)); }
      else if (u < 2.9) {
        swap(shadesHand, shadesHead, true);
        const k = sm((u - 0.5) / 0.35);
        rArm(mix(-2.05, -0.15, k), mix(-0.35, 0.3, k), mix(-0.35, 0, k));
        fromRest(-0.5, 0.2, 0, k);
        head.rotation.x = Math.abs(Math.sin(u * 4.5)) * -0.1;                  // nodding along, too cool
        bodyPivot.rotation.z = Math.sin(u * 4.5) * 0.06;
        mouth.scale.set(1.35, 0.6, 1);
      } else {
        const k = sm((u - 2.9) / 0.35);
        rArm(mix(-0.15, -2.05, k), mix(0.3, -0.35, k), mix(0, -0.35, k));
        if (u > 3.2) swap(shadesHand, shadesHead, false);
      }
    } },
    magnify: { prop: glassMag, use: 2.9, run(u) {
      const k = sm(u / 0.35), look = Math.sin(u * 2.1) * 0.4 * k;
      fromPresent(-1.95, -0.12, look * 0.6, k);
      head.rotation.y = look; bodyPivot.rotation.x = 0.1 * k;
      eyes[1].scale.set(1 + 0.9 * k, 1.25 * (1 + 0.9 * k), 0.6);
      openMouth(0.8, 0.8 + 0.6 * k);
    } },
    laddoo: { prop: laddoo, use: 3.1, run(u, dt) {
      const kb = Math.max(bump(u, 0.35, 0.95), bump(u, 1.15, 1.75), bump(u, 1.95, 2.45));
      fromPresent(MOUTH.x, MOUTH.z, MOUTH.y, kb);
      [0.75, 1.55, 2.25].forEach((at, i) => {
        if (crossed(u, at, dt)) {
          laddoo.scale.setScalar(laddoo.userData.s * [0.66, 0.36, 0.001][i]);
          for (let j = 0; j < 6; j++) spawn(chunkGeo, 0xf5a524, wp(laddoo), new THREE.Vector3((Math.random() - 0.5) * 1.4, 1 + Math.random(), 0.8), 0.7, 6, { scale: 0.3 });
        }
      });
      if (u > 0.75 && u < 2.7) mouth.scale.set(1, 1 + 0.6 * Math.abs(Math.sin(u * 14)), 1);
      if (u > 2.3) { const k = sm((u - 2.3) / 0.3); lArm(-0.6 * k, -0.35 + 0.8 * k + Math.sin(u * 12) * 0.12 * k); happyEyes(k); bodyPivot.rotation.z = Math.sin(u * 8) * 0.05; }
    } },
    popper: { prop: popper, use: 2.0, run(u, dt) {
      const k = sm(u / 0.35);
      fromPresent(-2.7, 0.3, 0, k);
      if (crossed(u, 0.45, dt)) {
        const tip = wp(popper, 0, 0.32, 0);
        for (let i = 0; i < 30; i++) {
          const a = Math.random() * Math.PI * 2, c = GULAL[i % GULAL.length];
          spawn(confettiGeo, c, tip, new THREE.Vector3(Math.cos(a) * 1.5 - 0.4, 1.2 + Math.random() * 1.6, Math.sin(a) * 0.9 + 0.5), 1.9, 12, { g: 1.6 });
        }
      }
      if (u > 0.45) {
        const j = Math.max(0, Math.sin(Math.min(1, (u - 0.45) / 0.5) * Math.PI));
        sonu.position.y = 0.3 * j; R.x -= 0.25 * j;
        fromRest(-2.6, -0.3, 0, sm((u - 0.45) / 0.25));
        openMouth(1.2, 2.0); happyEyes(0.6);
      }
    } },
    coin: { prop: coin, use: 2.3, run(u, dt) {
      const k = sm(u / 0.3);
      fromPresent(-1.15, -0.1, 0, k);
      if (crossed(u, 0.3, dt)) { coinFrom = wp(coin); coin.visible = false; coinFly.visible = true; coinHappy = Math.random() < 0.6; }
      const f = u - 0.3, h = 3.3 * f - 3.7 * f * f;
      if (coinFly.visible) {
        if (f > 0 && h > -0.01) {
          coinFly.position.set(coinFrom.x, coinFrom.y + Math.max(0, h), coinFrom.z);
          coinFly.rotation.x += dt * 26;
          head.rotation.x = -0.45 * Math.max(0, h) / 0.74;
        } else if (f > 0.1) { coinFly.visible = false; coin.visible = true; }
      }
      if (f > 0.95) {
        const q = sm((f - 0.95) / 0.3);
        head.rotation.x = 0.3 * q;
        if (f > 1.35) {
          const w = sm((f - 1.35) / 0.3);
          if (coinHappy) { fromRest(-2.5, -0.3, 0, w); happyEyes(w); openMouth(1.1, 1.6); }
          else { fromRest(-0.6, -1.0, 0, w); head.rotation.z = 0.2 * w; }           // a shrug
        }
      }
    } },
    book: { prop: book, use: 3.6, run(u, dt) {
      const k = sm(u / 0.35);
      fromPresent(-1.1, -0.45, 0, k);
      fromRest(-1.1, 0.45, 0, k);
      head.rotation.x = 0.35 * k;
      head.rotation.y = (-0.22 + ((u * 0.8) % 1) * 0.44) * k;                  // reading line by line
      if (u > 1.8 && u < 2.2) book.rotation.z = Math.sin((u - 1.8) / 0.4 * Math.PI) * 0.15;
      if (u > 3.1) happyEyes(sm((u - 3.1) / 0.3));
    } },
    chai: { prop: cup, use: 3.7, run(u, dt) {
      const kb = Math.max(bump(u, 0.5, 1.5, 0.35), bump(u, 2.1, 3.1, 0.35));
      fromPresent(MOUTH.x, MOUTH.z, MOUTH.y, kb);
      cup.rotation.x = -0.5 * kb;
      head.rotation.x = -0.15 * kb;
      if (kb > 0.8) happyEyes(1);
      if (Math.random() < dt * 5) {
        spawn(puffGeo, 0xffffff, wp(cup, 0, 0.2, 0), new THREE.Vector3((Math.random() - 0.5) * 0.3, 0.6, 0), 1.1, 1, { scale: 0.45, g: -0.2, grow: 0.6 });
      }
    } },
    juggle: { prop: jugBall, use: 3.8, run(u) {
      const k = sm(u / 0.3), inAir = u > 0.25 && u < 3.55;
      rArm(mix(PRESENT.x, -1.0, k), mix(PRESENT.z, 0.5 - Math.sin(u * 9 + Math.PI) * 0.25, k));
      fromRest(-1.0, -0.5 + Math.sin(u * 9) * 0.25, 0, k);
      head.rotation.x = -0.35 * k;
      jugBall.visible = !inAir;
      jugglers.forEach((b, i) => {
        b.visible = inAir;
        const a = u * 4.2 + (i * Math.PI * 2) / 3;
        b.position.set(Math.cos(a) * 0.45, 1.55 + Math.abs(Math.sin(a)) * 0.9, 0.55);
      });
    } },
    music: { prop: phonesHand, use: 4.8, run(u, dt) {
      if (u < 0.5 || u > 4.2) {
        const k = u < 0.5 ? sm(u / 0.45) : sm((4.8 - u) / 0.45);
        rArm(mix(u < 0.5 ? PRESENT.x : 0, -2.7, k), mix(u < 0.5 ? PRESENT.z : 0.35, 0.15, k));
        fromRest(-2.7, -0.15, 0, k);
        swap(phonesHand, phonesHead, u > 0.45 && u < 4.55);
        return;
      }
      swap(phonesHand, phonesHead, true);
      const b = (u - 0.5) * 7.5, w = sm((u - 0.5) / 0.25) * sm((4.2 - u) / 0.25);
      sonu.position.y = Math.abs(Math.sin(b)) * 0.14 * w;
      bodyPivot.rotation.z = Math.sin(b) * 0.2 * w;
      sonu.rotation.y = facing + Math.sin(b / 2) * 0.55 * w;
      rArm(mix(-2.7, -0.3, w), mix(0.15, 1.9 - Math.sin(b) * 0.7, w));
      lArm(mix(-2.7, -0.3, w), mix(-0.15, -1.9 - Math.sin(b) * 0.7, w));
      legs[0].rotation.x = Math.sin(b) * 0.45 * w; legs[1].rotation.x = -Math.sin(b) * 0.45 * w;
      head.rotation.z = -Math.sin(b) * 0.18 * w;
      happyEyes(0.5 * w);
      if (Math.random() < dt * 2.2) puffZ(noteTex);
    } },
    nap: { prop: maskHand, use: 6.4, run(u, dt) {
      if (u < 0.55 || u > 5.8) {
        const k = u < 0.55 ? sm(u / 0.5) : sm((6.4 - u) / 0.5);
        rArm(mix(u < 0.55 ? PRESENT.x : 0, -2.2, k), mix(u < 0.55 ? PRESENT.z : 0.35, -0.3, k));
        fromRest(-2.2, 0.3, 0, k);
        swap(maskHand, maskHead, u > 0.5 && u < 6.1);
        return;
      }
      swap(maskHand, maskHead, true);
      const s = u - 0.55, k = sm(s / 0.6) * (s > 4.6 ? Math.max(0, 1 - (s - 4.6) / 0.3) : 1);
      head.rotation.set(0.25 * k, 0, 0.38 * k);
      bodyPivot.rotation.z = 0.12 * k; bodyPivot.rotation.x = 0.1 * k;
      bodyPivot.position.y = Math.sin(t * 1.6) * 0.04 * k;
      rArm(0, 0.12); lArm(0, -0.12);
      eyes.forEach((e) => (e.scale.y = 0.15));
      if (s > 0.6 && s < 4.5 && Math.floor(s / 0.9) !== Math.floor((s - dt) / 0.9)) puffZ();
      if (s > 4.8 && s < 5.1) sonu.position.y = Math.sin((s - 4.8) / 0.3 * Math.PI) * 0.25;   // wakes with a little start
    } },
  };
  const REACH = 0.45, PULL = 0.9, STOW = 0.6;
  const ALIAS = { dance: "music", sleep: "nap", throw: "plane", dig: "plane", snowfight: "plane", juggle: "juggle" };
  // what he may pick by himself when nobody is talking to him: always something from his pocket
  const FREE = Object.keys(POCKET);
  let nextFree = 3 + Math.random() * 4, queue = [];
  const recent = [];
  function pickFree() {
    // a real random pick that never repeats any of the last five things he did
    const fresh = FREE.filter((a) => !recent.includes(a));
    const a = fresh[Math.floor(Math.random() * fresh.length)];
    recent.push(a); if (recent.length > 5) recent.shift();
    return a;
  }
  function hideProps() {
    Object.values(POCKET).forEach((p) => { p.prop.visible = false; p.prop.scale.setScalar(p.prop.userData.s || 1); });
    [shadesHead, phonesHead, maskHead, yoyoFly, string, coinFly].forEach((o) => (o.visible = false));
    jugglers.forEach((b) => (b.visible = false));
    book.rotation.z = 0; cup.rotation.x = 0;
  }
  Object.values(POCKET).forEach((p) => (p.prop.userData.s = p.prop.scale.x));
  function act(name) {
    if (!name && action !== "idle") return;          // a nudge while he's busy doesn't cut him off
    if (!name) name = pickFree();
    name = ALIAS[name] || name;
    action = name;
    actT = 0; thrown = false; stowFrom = null;
    hideProps();
  }
  function done() {
    action = "idle"; lastAction = t;
    hideProps();
    if (queue.length) { act(queue.shift()); return; }
    nextFree = t + 4 + Math.random() * 9;          // a random pause before he picks something again
  }
  window.sonuAct = act;
  window.__sonuState = () => ({ action, actT });

  function flash(at) {
    spawn(puffGeo, 0xffffff, at, new THREE.Vector3(0, 0, 0), 0.28, 0, { scale: 1.2, g: 0, grow: 9 });
  }
  function launchPlane() {
    plane.visible = false;
    plane.getWorldPosition(planeFly.position);
    planeVel.set(side * 2.5, 1.4, 1.6);
    planeAge = 0; planeFly.material.opacity = 1; planeFly.visible = true;
  }
  function updateFlyers(dt) {
    if (!planeFly.visible) return;
    planeAge += dt;
    planeVel.y -= 1.1 * dt;
    planeFly.position.addScaledVector(planeVel, dt);
    planeFly.lookAt(planeFly.position.clone().add(planeVel));
    planeFly.rotateZ((0.7 + Math.sin(planeAge * 7) * 0.3) * side);       // banked, so you see its wings
    planeFly.material.opacity = Math.max(0, Math.min(1, (1.6 - planeAge) / 0.4));
    if (planeAge > 1.6) planeFly.visible = false;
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
    const left = root.classList.contains("facing-left");
    const hover = root.classList.contains("hover") || root.classList.contains("chatting");

    // turn toward where he walks, face you otherwise
    const want = walking ? (left ? -1.1 : 1.1) : 0;
    facing += (want - facing) * Math.min(1, dt * 6);
    sonu.rotation.y = facing;
    // a paper plane goes away from the screen edge: mirror him when it goes to his left
    sonu.scale.x = !walking && POCKET[action] && POCKET[action].mirror ? side : 1;
    if (walking && POCKET[action]) done();             // a walk puts whatever he was playing with away

    // reset pose each frame, then add the current action on top
    bodyPivot.position.y = Math.sin(t * 2.2) * 0.03;
    bodyPivot.rotation.x = 0; bodyPivot.rotation.z = Math.sin(t * 1.1) * 0.02;
    armL.pivot.rotation.set(0, 0, umbrella ? -2.6 : -0.35);
    armR.pivot.rotation.set(0, 0, 0.35);
    legs[0].rotation.x = legs[1].rotation.x = 0;
    head.rotation.set(0, Math.sin(t * 0.7) * 0.25, 0);
    sonu.position.y = 0;
    eyes.forEach((e) => e.scale.set(1, 1.25, 0.6));
    armL.pivot.rotation.y = 0;
    if (action !== "stretch") mouth.scale.set(1, 1, 1);
    mouth.rotation.z = Math.PI;
    if (action !== "bump") { sonu.scale.y = 1; sonu.scale.z = 1; }

    if (walking) {
      const s = Math.sin(t * 11);
      legs[0].rotation.x = s * 0.6; legs[1].rotation.x = -s * 0.6;
      armL.pivot.rotation.x = -s * 0.5; armR.pivot.rotation.x = s * 0.5;
      bodyPivot.position.y = Math.abs(Math.cos(t * 11)) * 0.08;
    } else if (hover && action === "idle") {
      armR.pivot.rotation.z = 2.5 + Math.sin(t * 12) * 0.35;        // waves at you
      head.rotation.z = 0.12;
    } else if (POCKET[action]) {
      // digs in the pocket, pulls the thing out, plays with it, then puts it back
      const P = POCKET[action], end = PULL + P.use;
      if (actT < REACH) {
        const k = sm(actT / REACH);
        rArm(POUCH.x * k, mix(0.35, POUCH.z, k));
        bodyPivot.rotation.x = 0.12 * k; head.rotation.set(0.35 * k, 0.1 * k, 0);
      } else if (actT < PULL) {
        const k = sm((actT - REACH) / (PULL - REACH));
        P.prop.visible = true;
        P.prop.scale.setScalar(P.prop.userData.s * (k < 0.7 ? k / 0.7 * 1.15 : 1.15 - (k - 0.7) / 0.3 * 0.15));
        rArm(mix(POUCH.x, PRESENT.x, k), mix(POUCH.z, PRESENT.z, k));
        bodyPivot.rotation.x = 0.12 * (1 - k); head.rotation.set(mix(0.35, 0.1, k), mix(0.1, 0.15, k), 0);
        eyes.forEach((e) => e.scale.set(1 + 0.2 * Math.sin(k * Math.PI), 1.25 * (1 + 0.3 * Math.sin(k * Math.PI)), 0.6));   // ooh
      } else if (actT < end) {
        P.run(actT - PULL, dt);
      } else if (actT < end + STOW) {
        if (!stowFrom) stowFrom = { rx: R.x, rz: R.z, ry: R.y, lx: L.x, lz: L.z, ly: L.y };
        const s = actT - end, f = stowFrom;
        if (s < 0.35) {
          const k = sm(s / 0.35);
          rArm(mix(f.rx, POUCH.x, k), mix(f.rz, POUCH.z, k), mix(f.ry, 0, k));
          lArm(mix(f.lx, 0, k), mix(f.lz, -0.35, k), mix(f.ly, 0, k));
          P.prop.scale.setScalar(P.prop.userData.s * Math.max(0.001, 1 - k));
          bodyPivot.rotation.x = 0.12 * k; head.rotation.set(0.35 * k, 0.1 * k, 0);
        } else {
          hideProps();
          const k = sm((s - 0.35) / (STOW - 0.35));
          rArm(mix(POUCH.x, 0, k), mix(POUCH.z, 0.35, k));
          bodyPivot.rotation.x = 0.12 * (1 - k); head.rotation.set(0.35 * (1 - k), 0.1 * (1 - k), 0);
        }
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
          spawn(puffGeo, season === "monsoon" ? 0x7cc6ff : GULAL[i % GULAL.length],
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
    } else if (action === "peek") {
      // looks left, then right, as if checking who's around
      const p = actT < 1 ? Math.sin(actT * Math.PI) : -Math.sin((actT - 1) * Math.PI);
      head.rotation.y = 0.9 * p; bodyPivot.rotation.z = -0.12 * p;
      armR.pivot.rotation.set(-1.2, 0, 1.1);                          // hand over the eyes
      if (actT > 2.1) done();
    } else if (action === "flip") {
      // a little backflip
      const k = Math.min(1, actT / 1);
      sonu.position.y = Math.sin(k * Math.PI) * 0.9;
      bodyPivot.rotation.x = -k * Math.PI * 2;
      armL.pivot.rotation.z = -2.2; armR.pivot.rotation.z = 2.2;
      if (actT > 1.15) done();
    }
    if (sparkler) sparks(dt);
    if (hat.userData.pom) hat.userData.pom.position.x = (season === "christmas" ? 0.45 : 0) + Math.sin(t * 3) * 0.03;

    // blink
    if (t > blinkAt && !["nap", "laugh", "chai", "stretch", "dizzy", "selfie"].includes(action)) {
      const k = (t - blinkAt) / 0.14;
      const s = k < 1 ? 1 - Math.sin(k * Math.PI) * 0.9 : 1;
      eyes.forEach((e) => (e.scale.y = 1.25 * s));
      if (k >= 1) blinkAt = t + 2 + Math.random() * 3;
    }
    // left alone, he picks something to do by himself, at random times
    if (action === "idle" && !walking && !hover && t > nextFree) act(pickFree());

    armR.hand.rotation.set(-R.x, -R.y, -R.z);     // keeps what he holds upright
    updateBits(dt);
    updateZ(dt);
    updateFlyers(dt);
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
