/**
 * scene.mjs -- build a three.js scene from a story timeline and expose frame helpers.
 *
 * Runs in the browser (headless Chromium under src/render.mjs, or any page you open with
 * `npm start`). Everything is primitives: no asset library, no GLB loading.
 */
import * as THREE from 'three';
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

// ---------------------------------------------------------------- rooms

function classroom() {
  const g = new THREE.Group();
  g.add(at(box(90, 0.6, 90, 0xb9a07a, 0.9), 0, -0.3, 0));           // floor
  g.add(at(box(90, 24, 0.8, 0xe8e2d4, 0.95), 0, 12, -45));          // back wall
  g.add(at(box(0.8, 24, 90, 0xe8e2d4, 0.95), -45, 12, 0));          // side walls
  g.add(at(box(0.8, 24, 90, 0xe8e2d4, 0.95), 45, 12, 0));
  g.add(at(box(34, 13, 0.5, 0x20372c, 0.6), 0, 12, -44.2));         // board
  for (let row = 0; row < 2; row++) {
    for (let col = -2; col <= 2; col++) {
      const z = -26 - row * 9;                                      // desks hug the back wall, never the lens
      g.add(at(box(8, 0.5, 5, 0xd8cbb2), col * 12, 3.1, z));
      g.add(at(box(7, 2.6, 4.2, 0x8a8f96), col * 12, 1.3, z));
    }
  }
  return g;
}

function plainRoom() {
  const g = new THREE.Group();
  g.add(at(box(60, 0.6, 60, 0x8f8a80, 0.9), 0, -0.3, 0));
  g.add(at(box(60, 20, 0.8, 0xded8cc, 0.95), 0, 10, -30));
  g.add(at(box(0.8, 20, 60, 0xded8cc, 0.95), -30, 10, 0));
  return g;
}

const ROOMS = {
  classroom, classroom2: classroom, school_hallway: plainRoom,
  office: plainRoom, store: plainRoom, hallway: plainRoom, room: plainRoom,
};

// ---------------------------------------------------------------- characters

function character(cast) {
  const g = new THREE.Group();
  const { shirt = 0x888888, pants = 0x222222, hair = 0x3b2a1e } = cast;
  g.add(at(box(2.0, 2.0, 1.0, shirt), 0, 3.0, 0));                  // torso
  const head = at(box(1.25, 1.25, 1.25, SKIN), 0, 4.75, 0);
  const face = at(box(0.9, 0.42, 0.06, 0x22262c, 0.9), 0, 4.8, 0.63);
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
export function createWorld(loaded, view) {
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
  const scenes = timeline.map((s) => {
    const room = (ROOMS[s.set?.preset] ?? plainRoom)();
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
  });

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
        if (!insideRoom(pos) || !clearLine(sc, pos, target, on)) continue;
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
      for (const off of [0, 18, -18, 34, -34, 52, -52, 75, -75]) {   // step aside until the face is clear
        const cand = base.clone().applyAxisAngle(new THREE.Vector3(0, 1, 0), THREE.MathUtils.degToRad(off));
        const pos = head(actor).addScaledVector(cand, d);
        if (!insideRoom(pos) || !clearLine(sc, pos, head(actor), on)) continue;
        dir = cand;
        break;
      }
      camera.position.copy(head(actor)).addScaledVector(dir, d).setY(tight ? 4.9 : 4.4);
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
