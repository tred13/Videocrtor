/**
 * story.mjs -- read a Videocrtor story.json and turn it into a timed timeline.
 *
 * The file format is the one the Blender engine accepts (engine/short.schema.md in the other
 * repository): root `cast`, `fps`, and scenes of `seconds`, `set.preset`, `cast[]`, `beats[]`,
 * `shots[]`. This module only reads it; nothing here draws.
 */
export const PRESETS = new Set([
  'living_room', 'bedroom', 'kitchen', 'bathroom', 'store', 'hallway',
  'school_hallway', 'classroom', 'classroom2', 'office', 'street', 'city',
  'vice', 'park', 'forest', 'wasteland', 'room',
]);

/** Parse without touching disk, so tests can pass a literal. Throws on anything fatal. */
export function parseStory(raw) {
  const story = typeof raw === 'string' ? JSON.parse(raw) : raw;
  const errors = [];

  if (!story || typeof story !== 'object') throw new Error('story must be an object');
  const fps = Number(story.fps ?? 30);
  if (!Number.isFinite(fps) || fps <= 0) errors.push(`fps must be a positive number, got ${story.fps}`);

  const cast = Array.isArray(story.cast) ? story.cast : [];
  if (!cast.length) errors.push('cast is empty: every character is declared once in the root cast');
  const names = new Set(cast.map((c) => c.name));
  for (const c of cast) {
    if (!c.name) errors.push('a cast entry has no name');
    for (const key of ['shirt', 'pants', 'hair']) {
      if (c[key] && !/^#[0-9a-f]{6}$/i.test(c[key])) errors.push(`${c.name}.${key} is not a #rrggbb colour: ${c[key]}`);
    }
  }

  const scenes = Array.isArray(story.scenes) ? story.scenes : [];
  if (!scenes.length) errors.push('scenes is empty');
  if (scenes.length > 8) errors.push(`${scenes.length} scenes: the format allows 2 to 8`);

  let t = 0;
  const timeline = scenes.map((s, i) => {
    const seconds = Number(s.seconds ?? 8);
    const preset = s.set?.preset;
    if (!PRESETS.has(preset)) errors.push(`scene ${i + 1}: unknown set.preset ${preset}`);
    if (!(seconds > 0 && seconds <= 30)) errors.push(`scene ${i + 1}: seconds must be 1 to 30, got ${s.seconds}`);
    for (const c of s.cast ?? []) {
      if (!names.has(c.name)) errors.push(`scene ${i + 1}: ${c.name} is not in the root cast`);
    }
    const start = t;
    t += seconds;
    return { index: i, start, seconds, frames: Math.round(seconds * fps), set: s.set ?? {}, cast: s.cast ?? [],
             beats: [...(s.beats ?? [])].sort((a, b) => a.t - b.t),
             shots: [...(s.shots ?? [])].sort((a, b) => a.t - b.t) };
  });

  if (t > 60) errors.push(`story runs ${t.toFixed(1)} s: the format allows 60 s at most`);

  return { story, fps, cast, timeline, seconds: t, frames: Math.round(t * fps), errors };
}

/** The scene on screen at absolute time t (seconds). */
export function sceneAt(timeline, t) {
  return timeline.find((s) => t >= s.start && t < s.start + s.seconds) ?? timeline.at(-1);
}

/** The shot covering scene-local time lt. */
export function shotAt(scene, lt) {
  let shot = scene.shots[0];
  for (const s of scene.shots) if (lt >= s.t) shot = s;
  return shot;
}

/** The caption line visible at scene-local time lt, or null. */
export function captionAt(scene, lt) {
  let line = null;
  for (const b of scene.beats) if (b.say && b.talk && lt >= b.t && lt < b.t + b.talk + 0.15) line = b.say;
  return line;
}
