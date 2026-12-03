/**
 * scene.mjs -- build a three.js scene from a story timeline and expose frame helpers.
 *
 * Runs in the browser (headless Chromium under src/render.mjs, or any page you open with
 * `npm start`). Rooms are dressed from the same Kenney GLB kits the Blender engine uses
 * (engine/assets/kenney). Characters are R6 rigs with a drawn face: the Roblox hair, outfit
 * and face meshes are not shipped in this repository (engine/tools/fetch_library.py fetches
 * them from Roblox), so those parts fall back to flat colours.
 */
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { sceneAt, shotAt, captionAt } from './story.mjs';

const SKIN = 0xf0c48c;

const material = (hex, roughness = 0.72) =>
  new THREE.MeshStandardMaterial({ color: hex, roughness, metalness: 0 });

function box(w, h, d, hex, roughness) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), material(hex, roughness));
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

const at = (mesh, x, y, z) => (mesh.position.set(x, y, z), mesh);

// ---------------------------------------------------------------- kit models

const loader = new GLTFLoader();
const kitCache = new Map();

function kitModel(ref) {
  if (!kitCache.has(ref)) {
    const [kit, name] = ref.split('/');
    const url = `/engine/assets/kenney/${kit}/Models/GLTF%20format/${name}.glb`;
    kitCache.set(ref, loader.loadAsync(url).then((gltf) => {
      gltf.scene.traverse((o) => {
        if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; }
      });
      return gltf.scene;
    }));
  }
  return kitCache.get(ref);
}

/**
 * One kit model placed in studs. `h` is the height it should end up at, or `w` the width;
 * the model is rescaled, turned about its own centre and dropped onto y.
 */
async function prop(ref, { x = 0, z = 0, y = 0, rot = 0, h = 2, w = 0 } = {}) {
  const m = (await kitModel(ref)).clone(true);
  const raw = new THREE.Box3().setFromObject(m).getSize(new THREE.Vector3());
  m.scale.setScalar((w || h) / ((w ? raw.x : raw.y) || 1));
  m.rotation.y = THREE.MathUtils.degToRad(rot);
  const b = new THREE.Box3().setFromObject(m);
  m.position.set(x - (b.min.x + b.max.x) / 2, y - b.min.y, z - (b.min.z + b.max.z) / 2);
  return m;
}

/** Flat floor plus three walls: the shell every interior preset shares. */
function shell(w, d, h, floorHex, wallHex) {
  const g = new THREE.Group();
  g.add(at(box(w, 0.6, d, floorHex, 0.9), 0, -0.3, 0));
  g.add(at(box(w, h, 0.8, wallHex, 0.95), 0, h / 2, -d / 2));
  g.add(at(box(0.8, h, d, wallHex, 0.95), -w / 2, h / 2, 0));
  g.add(at(box(0.8, h, d, wallHex, 0.95), w / 2, h / 2, 0));
  return g;
}

// ---------------------------------------------------------------- rooms

async function classroom() {
  const g = shell(90, 90, 24, 0xb08d63, 0xe8e2d4);
  g.add(at(box(34, 13, 0.5, 0x20372c, 0.6), 0, 12, -44.2));          // board
  const items = [];
  for (let row = 0; row < 2; row++) {
    for (let col = -2; col <= 2; col++) {
      const z = -26 - row * 9;                                      // desks hug the back wall
      items.push(prop('furniture-kit/desk', { x: col * 12, z, h: 2.5 }));
      items.push(prop('furniture-kit/chairDesk', { x: col * 12, z: z + 3.6, h: 3.0 }));
    }
  }
  items.push(prop('furniture-kit/bookcaseOpen', { x: -33, z: -41, h: 5.5 }));
  items.push(prop('furniture-kit/pottedPlant', { x: 33, z: -41, h: 3.5 }));
  for (const m of await Promise.all(items)) g.add(m);
  return g;
}

async function bedroom() {
  const g = shell(64, 64, 20, 0x9a7b5c, 0xdcd6c8);
  const items = [
    prop('furniture-kit/bedDouble', { x: -13, z: -18, h: 2.2 }),
    prop('furniture-kit/cabinetBedDrawer', { x: -23, z: -18, h: 2.8 }),
    prop('furniture-kit/rugRound', { x: 4, z: -5, w: 14 }),
    prop('furniture-kit/sideTable', { x: 11, z: -21, h: 2.6 }),
    prop('furniture-kit/lampRoundTable', { x: 11, z: -21, h: 3.4, y: 2.6 }),
    prop('furniture-kit/pottedPlant', { x: 26, z: -25, h: 3.4 }),
  ];
  for (const m of await Promise.all(items)) g.add(m);
  return g;
}

async function livingRoom() {
  const g = shell(72, 72, 22, 0x8f7a63, 0xe2dcce);
  const items = [
    prop('furniture-kit/rugRectangle', { x: -2, z: -16, w: 26 }),
    prop('furniture-kit/loungeSofa', { x: -2, z: -24, h: 3.2 }),
    prop('furniture-kit/tableCoffee', { x: -2, z: -13, h: 1.8 }),
    prop('furniture-kit/cabinetTelevision', { x: -2, z: -34, h: 2.8 }),
    prop('furniture-kit/televisionModern', { x: -2, z: -34.2, y: 2.8, w: 7.5 }),
    prop('furniture-kit/lampRoundFloor', { x: 26, z: -26, h: 6.0 }),
    prop('furniture-kit/pottedPlant', { x: -28, z: -30, h: 3.6 }),
  ];
  for (const m of await Promise.all(items)) g.add(m);
  return g;
}

async function kitchen() {
  const g = shell(60, 60, 20, 0xb6bec4, 0xe9e7e0);
  const items = [
    prop('furniture-kit/kitchenStove', { x: -20, z: -27, h: 3.4 }),
    prop('furniture-kit/kitchenSink', { x: -11, z: -27, h: 3.2 }),
    prop('furniture-kit/kitchenFridge', { x: -27, z: -27, h: 5.5 }),
    prop('furniture-kit/kitchenCabinet', { x: 2, z: -27, h: 3.4 }),
    prop('furniture-kit/kitchenBar', { x: 16, z: -27, h: 3.4 }),
    prop('furniture-kit/stoolBar', { x: 16, z: -20, h: 2.6 }),
    prop('furniture-kit/tableRound', { x: -2, z: -8, h: 2.8 }),
  ];
  for (const m of await Promise.all(items)) g.add(m);
  return g;
}

async function bathroom() {
  const g = shell(50, 50, 20, 0xaebac0, 0xeef1f2);
  const items = [
    prop('furniture-kit/bathtub', { x: -14, z: -18, h: 2.6 }),
    prop('furniture-kit/bathroomSink', { x: 13, z: -20, h: 3.0 }),
    prop('furniture-kit/toilet', { x: 4, z: -21, h: 2.6 }),
    prop('furniture-kit/bathroomMirror', { x: 13, z: -23.5, y: 4.6, h: 3.2 }),
  ];
  for (const m of await Promise.all(items)) g.add(m);
  return g;
}

async function store() {
  const g = shell(70, 70, 24, 0xc9c3b4, 0xe4ded1);
  const items = [];
  for (let row = 0; row < 3; row++) {
    for (let col = -2; col <= 2; col++) {
      items.push(prop('furniture-kit/bookcaseOpen', { x: col * 11, z: -30 + row * 7, h: 5.5 }));
    }
  }
  items.push(prop('furniture-kit/kitchenBar', { x: 0, z: -4, h: 3.6 }));
  items.push(prop('furniture-kit/cardboardBoxClosed', { x: -26, z: -12, h: 2.0 }));
  items.push(prop('furniture-kit/cardboardBoxOpen', { x: 24, z: -12, h: 2.0 }));
  for (const m of await Promise.all(items)) g.add(m);
  return g;
}

async function office() {
  const g = shell(64, 64, 22, 0x9b9282, 0xe0dcd2);
  const items = [
    prop('furniture-kit/rugRectangle', { x: 0, z: -12, w: 20 }),
    prop('furniture-kit/desk', { x: -8, z: -24, h: 2.8 }),
    prop('furniture-kit/chairDesk', { x: -8, z: -18, h: 3.2 }),
    prop('furniture-kit/computerScreen', { x: -8, z: -25.4, y: 2.9, w: 4.0 }),
    prop('furniture-kit/bookcaseClosed', { x: 22, z: -26, h: 5.5 }),
    prop('furniture-kit/plantSmall1', { x: -26, z: -26, h: 3.0 }),
  ];
  for (const m of await Promise.all(items)) g.add(m);
  return g;
}

async function hallway() {
  const g = shell(44, 80, 22, 0x8d8375, 0xe4dfd6);
  const items = [
    prop('furniture-kit/bench', { x: -16, z: -20, rot: 90, h: 2.2 }),
    prop('furniture-kit/coatRackStanding', { x: 16, z: -28, h: 6.0 }),
    prop('furniture-kit/pottedPlant', { x: 16, z: -6, h: 3.4 }),
  ];
  for (const m of await Promise.all(items)) g.add(m);
  return g;
}

async function schoolHallway() {
  const g = shell(50, 90, 24, 0x8f9aa3, 0xdfe4e8);
  const items = [
    prop('furniture-kit/bench', { x: -18, z: -24, rot: 90, h: 2.2 }),
    prop('furniture-kit/bookcaseClosed', { x: 0, z: -42, h: 5.5 }),
    prop('furniture-kit/coatRackStanding', { x: 18, z: -30, h: 6.0 }),
  ];
  for (const m of await Promise.all(items)) g.add(m);
  return g;
}

async function plainRoom() {
  const g = shell(60, 60, 20, 0x8f8a80, 0xded8cc);
  const items = [
    prop('furniture-kit/rugSquare', { x: 0, z: -10, w: 20 }),
    prop('furniture-kit/table', { x: 0, z: -18, h: 2.8 }),
    prop('furniture-kit/chair', { x: 0, z: -12, h: 3.2 }),
    prop('furniture-kit/pottedPlant', { x: 24, z: -24, h: 3.4 }),
  ];
  for (const m of await Promise.all(items)) g.add(m);
  return g;
}

async function outdoor(trees, floorHex) {
  const g = new THREE.Group();
  g.add(at(box(150, 0.6, 150, floorHex, 0.95), 0, -0.3, 0));
  const spots = [[-30, -30], [-12, -38], [9, -33], [27, -40], [36, -24], [-38, -14], [18, -16], [-2, -22]];
  const items = spots.slice(0, trees).map(([x, z], i) =>
    prop('nature-kit/tree_default', { x, z, rot: i * 47, scale: 2.2 }));
  for (const m of await Promise.all(items)) g.add(m);
  return g;
}

const ROOMS = {
  classroom, classroom2: classroom,
  bedroom, living_room: livingRoom, kitchen, bathroom,
  store, office, hallway, school_hallway: schoolHallway,
  room: plainRoom,
  park: () => outdoor(8, 0x6f9c53),
  forest: () => outdoor(8, 0x4f7a3c),
  street: () => outdoor(4, 0x3c4046),
  city: () => outdoor(4, 0x3c4046),
  wasteland: () => outdoor(2, 0x8a7a5f),
  vice: () => outdoor(3, 0x5c5a52),
};

// ---------------------------------------------------------------- characters

/** A Roblox-style face drawn on a canvas: eyes plus a mouth chosen by the cast's face key. */
function faceTexture(face = '') {
  const c = document.createElement('canvas');
  c.width = c.height = 128;
  const g = c.getContext('2d');
  const key = String(face).toLowerCase();
  const angry = /angry|mad|mean/.test(key);
  const cool = /cool|shade|sunglas/.test(key);
  g.fillStyle = '#20242a';
  if (cool) {
    g.fillRect(22, 46, 34, 12);
    g.fillRect(72, 46, 34, 12);
  } else {
    g.beginPath(); g.ellipse(39, 52, 8, 10, 0, 0, Math.PI * 2); g.fill();
    g.beginPath(); g.ellipse(89, 52, 8, 10, 0, 0, Math.PI * 2); g.fill();
  }
  g.fillRect(26, 30, 28, 6);                                        // left brow
  if (angry) {
    g.save(); g.translate(128, 0); g.scale(-1, 1); g.fillRect(26, 30, 28, 6); g.restore();
  } else {
    g.fillRect(74, 30, 28, 6);
  }
  g.lineWidth = 7;
  g.strokeStyle = '#20242a';
  g.beginPath();
  if (angry) { g.moveTo(46, 96); g.quadraticCurveTo(64, 84, 82, 96); }
  else { g.moveTo(44, 88); g.quadraticCurveTo(64, 106, 84, 88); }
  g.stroke();
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function character(cast) {
  const g = new THREE.Group();
  const { shirt = 0x888888, pants = 0x222222, hair = 0x3b2a1e } = cast;
  g.add(at(box(2.0, 2.0, 1.0, shirt), 0, 3.0, 0));                  // torso
  const head = at(box(1.25, 1.25, 1.25, SKIN), 0, 4.75, 0);
  const face = new THREE.Mesh(
    new THREE.PlaneGeometry(1.12, 1.12),
    new THREE.MeshBasicMaterial({ map: faceTexture(cast.face), transparent: true }),
  );
  face.position.set(0, 4.8, 0.631);
  face.castShadow = false;
  const armL = at(box(1.0, 2.0, 1.0, shirt), -1.5, 3.0, 0);
  const armR = at(box(1.0, 2.0, 1.0, shirt), 1.5, 3.0, 0);
  g.add(head, face, armL, armR);
  g.add(at(box(1.0, 2.0, 1.0, pants), -0.5, 1.0, 0));               // legs
  g.add(at(box(1.0, 2.0, 1.0, pants), 0.5, 1.0, 0));
  g.add(at(box(1.35, 0.55, 1.35, hair), 0, 5.45, 0));               // roblox hair cap
  const style = String(cast.hair_style ?? '').toLowerCase();
  if (style.includes('long') || style.includes('pony')) g.add(at(box(0.55, 1.7, 0.55, hair), 0, 4.6, -0.85));
  g.userData = { armL, armR, head, face };
  return g;
}

// ---------------------------------------------------------------- world

/**
 * @param {object} loaded  result of loadStory()
 * @param {{width:number,height:number}} view
 */
export async function createWorld(loaded, view) {
  const { story, timeline, fps } = loaded;
  const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(1);
  renderer.setSize(view.width, view.height);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x9fc4e8);

  const camera = new THREE.PerspectiveCamera(52, view.width / view.height, 0.1, 400);
  scene.add(camera);

  scene.add(new THREE.HemisphereLight(0xffffff, 0x6a7a8a, 1.6));
  const sun = new THREE.DirectionalLight(0xfff4e0, 2.0);
  sun.position.set(-26, 44, 30);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, { left: -46, right: 46, top: 46, bottom: -46, near: 1, far: 180 });
  sun.shadow.bias = -0.0006;
  scene.add(sun);

  // ---- captions: a canvas texture pinned in front of the camera ----
  const capH = Math.round(view.height * 0.16);
  const canvas = document.createElement('canvas');
  canvas.width = view.width;
  canvas.height = capH;
  const ctx = canvas.getContext('2d');
  const texture = new THREE.CanvasTexture(canvas);
  const hud = new THREE.Mesh(
    new THREE.PlaneGeometry(2, 2),
    new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthTest: false, depthWrite: false }),
  );
  hud.renderOrder = 999;
  hud.frustumCulled = false;
  const vh = 2 * Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2);
  const hh = vh * (capH / view.height);
  hud.scale.set((hh * (view.width / capH)) / 2, hh / 2, 1);
  hud.position.set(0, -vh / 2 + hh / 2, -1);
  camera.add(hud);

  let drawn = null;
  function drawCaption(text) {
    if (text === drawn) return;
    drawn = text;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (text) {
      const pad = Math.round(capH * 0.12);
      let size = Math.round(capH * 0.26);
      let width;
      do {
        ctx.font = `600 ${size}px system-ui, sans-serif`;
        width = ctx.measureText(text).width;
        size -= 2;
      } while (width > canvas.width - pad * 2 - 10 && size > 14);   // shrink to fit, never clip
      const bh = size * 2.0;
      const bw = Math.min(width + pad * 2, canvas.width - 8);
      ctx.fillStyle = 'rgba(12,14,18,0.72)';
      ctx.beginPath();
      ctx.roundRect((canvas.width - bw) / 2, (capH - bh) / 2, bw, bh, bh * 0.28);
      ctx.fill();
      ctx.fillStyle = '#fff';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(text, canvas.width / 2, capH / 2);
    }
    texture.needsUpdate = true;
  }

  // ---- one room per scene, built up front so a frame costs only drawing ----
  const castByName = new Map(story.cast.map((c) => [c.name, c]));
  const scenes = await Promise.all(timeline.map(async (s) => {
    const room = await (ROOMS[s.set?.preset] ?? plainRoom)();
    scene.add(room);
    const actors = {};
    for (const entry of s.cast) {
      const look = castByName.get(entry.name) ?? {};
      const actor = character({ ...look, ...entry });
      actor.position.set(entry.at?.[0] ?? 0, 0, entry.at?.[1] ?? 0);
      actor.rotation.y = ((entry.yaw ?? 0) * Math.PI) / 180;
      room.add(actor);
      actors[entry.name] = actor;
    }
    return { ...s, room, actors };
  }));

  const head = (actor) => actor.position.clone().setY(4.4);
  const facing = (actor) => new THREE.Vector3(Math.sin(actor.rotation.y), 0, Math.cos(actor.rotation.y));

  // portrait frame: solve the distance from both axes, because the horizontal FOV is narrower
  const fit = (halfWidth, halfHeight) => {
    const tv = Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2);
    return Math.max(halfWidth / (tv * camera.aspect), halfHeight / tv);
  };

  /** Nobody may stand between the camera and the actor it frames. */
  function clearLine(sc, from, to, ignore) {
    const seg = to.clone().sub(from);
    const len = seg.length();
    seg.normalize();
    for (const [name, actor] of Object.entries(sc.actors)) {
      if (ignore.includes(name)) continue;
      const rel = actor.position.clone().setY(2.6).sub(from);
      const proj = rel.dot(seg);
      if (proj < 0.6 || proj > len - 0.6) continue;
      if (rel.addScaledVector(seg, -proj).length() < 1.9) return false;
    }
    return true;
  }

  const insideRoom = (p) => p.z > -6 && Math.abs(p.x) < 34;

  /** No actor may fill the lens: keep every body at least 5.2 studs from the camera. */
  const lensClear = (sc, pos) => Object.values(sc.actors).every(
    (a) => Math.hypot(a.position.x - pos.x, a.position.z - pos.z) > 5.2);

  function placeCamera(sc, lt) {
    const shot = shotAt(sc, lt);
    if (!shot) return;
    const on = (shot.on ?? []).filter((n) => sc.actors[n]);
    if (!on.length) return;
    const heads = on.map((n) => head(sc.actors[n]));
    const target = heads.reduce((a, b) => a.add(b), new THREE.Vector3()).multiplyScalar(1 / heads.length);

    if (shot.kind === 'wide' && on.length > 1) {
      let radius = 0;
      for (const h of heads) radius = Math.max(radius, h.distanceTo(target));
      const need = Math.max(radius + 1.8, 4.0);
      let best = null;
      for (let i = 0; i < 72; i++) {
        const angle = (i / 72) * Math.PI * 2;
        const dir = new THREE.Vector3(Math.sin(angle), 0, Math.cos(angle));
        const pos = target.clone().addScaledVector(dir, need);
        if (!insideRoom(pos) || !lensClear(sc, pos) || !clearLine(sc, pos, target, on)) continue;
        let score = 0;
        for (const n of on) {
          const actor = sc.actors[n];
          const toCam = pos.clone().sub(head(actor)).setY(0).normalize();
          score += facing(actor).dot(toCam);        // +1 facing the lens, -1 back turned
        }
        if (!best || score > best.score) best = { score, dir };
      }
      const dir = best?.dir ?? new THREE.Vector3(0, 0, 1);
      const d = Math.max(fit(need, 3.4) * 1.04, need * 1.02);
      camera.position.copy(target).addScaledVector(dir, d).setY(Math.max(4.4, target.y * 0.55 + 2.0));
      camera.lookAt(target.setY(3.6));
    } else {
      const actor = sc.actors[on[0]];
      const base = facing(actor);
      const tight = shot.kind === 'close';
      const d = fit(tight ? 2.0 : 3.1, tight ? 2.7 : 4.4) * 1.02;
      let dir = base.clone();
      let dist = d;
      for (let step = 0; step < 3 && dist === d; step++) {             // back off, then step aside
        const dd = d * (1 + step * 0.35);
        for (const off of [0, 18, -18, 34, -34, 52, -52, 75, -75]) {
          const cand = base.clone().applyAxisAngle(new THREE.Vector3(0, 1, 0), THREE.MathUtils.degToRad(off));
          const pos = head(actor).addScaledVector(cand, dd);
          if (!insideRoom(pos) || !lensClear(sc, pos) || !clearLine(sc, pos, head(actor), on)) continue;
          dir = cand; dist = dd;
          break;
        }
      }
      camera.position.copy(head(actor)).addScaledVector(dir, dist).setY(tight ? 4.9 : 4.4);
      camera.lookAt(head(actor).setY(tight ? 4.7 : 3.9));
    }
    camera.updateProjectionMatrix();
  }

  function act(sc, lt) {
    for (const [name, actor] of Object.entries(sc.actors)) {          // idle bob
      const u = actor.userData;
      const phase = lt * 2.2 + name.length;
      u.armL.rotation.x = Math.sin(phase) * 0.1;
      u.armR.rotation.x = -Math.sin(phase) * 0.1;
      u.head.rotation.z = Math.sin(phase * 0.5) * 0.03;
      u.face.scale.y = 1;
    }
    for (const beat of sc.beats) {                                    // talk beats: gesture + mouth
      if (!beat.talk || lt < beat.t || lt >= beat.t + beat.talk) continue;
      const actor = sc.actors[beat.who];
      if (!actor) continue;
      const u = actor.userData;
      const dt = lt - beat.t;
      u.armR.rotation.x = -0.55 - Math.sin(dt * 9) * 0.3;
      u.armL.rotation.x = 0.2 + Math.sin(dt * 7) * 0.15;
      u.face.scale.y = 1 + Math.sin(dt * 18) * 0.45;
    }
  }

  /** Draw absolute time t (seconds). */
  function renderFrame(t) {
    const sc = sceneAt(scenes, t);
    const lt = t - sc.start;
    for (const s of scenes) s.room.visible = s === sc;
    act(sc, lt);
    placeCamera(sc, lt);
    drawCaption(captionAt(sc, lt));
    renderer.render(scene, camera);
  }

  const glInfo = () => {
    const gl = renderer.getContext();
    return {
      width: renderer.domElement.width,
      height: renderer.domElement.height,
      frames: Math.round(timeline.reduce((a, s) => a + s.seconds, 0) * fps),
      gl: `${gl.getParameter(gl.VERSION)} | ${gl.getParameter(gl.RENDERER)}`,
    };
  };

  return { renderer, scene, camera, renderFrame, info: glInfo, element: renderer.domElement };
}
