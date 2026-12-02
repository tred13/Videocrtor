import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseStory, sceneAt, shotAt, captionAt } from '../src/story.mjs';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const FIXTURE = JSON.parse(JSON.stringify({
  title: 'Fixture',
  fps: 10,
  cast: [
    { name: 'A', shirt: '#112233', pants: '#445566', hair: '#778899' },
    { name: 'B', shirt: '#223344', pants: '#556677', hair: '#889900' },
  ],
  scenes: [
    { seconds: 2, set: { preset: 'classroom2' },
      cast: [{ name: 'A', at: [0, 0], yaw: 0 }, { name: 'B', at: [3, 0], yaw: 180 }],
      beats: [{ t: 1.5, who: 'B', say: 'second', talk: 0.4 }, { t: 0.5, who: 'A', say: 'first', talk: 0.4 }],
      shots: [{ t: 1.2, kind: 'medium', on: ['B'] }, { t: 0, kind: 'wide', on: ['A', 'B'] }] },
    { seconds: 3, set: { preset: 'street' }, cast: [{ name: 'A', at: [0, 0], yaw: 90 }], beats: [], shots: [{ t: 0, kind: 'wide', on: ['A'] }] },
  ],
}));

test('fps, frames and scene timing come from the file', () => {
  const s = parseStory(FIXTURE);
  assert.deepEqual(s.errors, []);
  assert.equal(s.fps, 10);
  assert.equal(s.seconds, 5);
  assert.equal(s.frames, 50);
  assert.deepEqual(s.timeline.map((x) => [x.start, x.frames]), [[0, 20], [2, 30]]);
});

test('beats and shots are sorted by t even when the file is not', () => {
  const s = parseStory(FIXTURE);
  assert.deepEqual(s.timeline[0].beats.map((b) => b.t), [0.5, 1.5]);
  assert.deepEqual(s.timeline[0].shots.map((x) => x.t), [0, 1.2]);
});

test('sceneAt picks the scene covering an absolute time', () => {
  const { timeline } = parseStory(FIXTURE);
  assert.equal(sceneAt(timeline, 0).index, 0);
  assert.equal(sceneAt(timeline, 1.99).index, 0);
  assert.equal(sceneAt(timeline, 2).index, 1);
  assert.equal(sceneAt(timeline, 99).index, 1, 'past the end stays on the last scene');
});

test('shotAt holds a shot until the next one starts', () => {
  const { timeline } = parseStory(FIXTURE);
  assert.equal(shotAt(timeline[0], 0).kind, 'wide');
  assert.equal(shotAt(timeline[0], 1.19).kind, 'wide');
  assert.equal(shotAt(timeline[0], 1.2).kind, 'medium');
});

test('captionAt shows a line for its talk duration plus the tail', () => {
  const { timeline } = parseStory(FIXTURE);
  assert.equal(captionAt(timeline[0], 0.4), null);
  assert.equal(captionAt(timeline[0], 0.5), 'first');
  assert.equal(captionAt(timeline[0], 1.0), 'first', 'talk 0.4 + 0.1 tail');
  assert.equal(captionAt(timeline[0], 1.2), null);
});

test('a cast name that is not declared at the root is an error', () => {
  const bad = structuredClone(FIXTURE);
  bad.scenes[0].cast.push({ name: 'Ghost', at: [1, 1] });
  assert.match(parseStory(bad).errors.join(' '), /Ghost is not in the root cast/);
});

test('an unknown set preset is an error, not a silent fallback', () => {
  const bad = structuredClone(FIXTURE);
  bad.scenes[1].set.preset = 'volcano';
  assert.match(parseStory(bad).errors.join(' '), /unknown set\.preset volcano/);
});

test('length and scene-count limits are enforced', () => {
  const bad = structuredClone(FIXTURE);
  bad.scenes = [{ seconds: 61, set: { preset: 'room' }, cast: [], beats: [], shots: [] }];
  const errors = parseStory(bad).errors.join(' ');
  assert.match(errors, /seconds must be 1 to 30/);
  const many = structuredClone(FIXTURE);
  many.scenes = Array.from({ length: 9 }, () => ({ seconds: 1, set: { preset: 'room' }, cast: [], beats: [], shots: [] }));
  assert.match(parseStory(many).errors.join(' '), /allows 2 to 8/);
});

test('the real story in this repository parses', async (t) => {
  const file = process.env.STORY ?? path.join(ROOT, '..', 'stories', 'group_project', 'story.json');
  let raw;
  try { raw = await readFile(file, 'utf8'); } catch { return t.skip(`no story at ${file}`); }
  const s = parseStory(raw);
  assert.deepEqual(s.errors, []);
  assert.ok(s.frames > 0);
});
