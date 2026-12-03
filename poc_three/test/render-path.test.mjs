import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { spawnSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadStory } from '../src/story.node.mjs';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const REPO = path.dirname(ROOT);
const STORY = path.join(REPO, 'stories', 'group_project', 'story.json');
const NOTEBOOK = path.join(REPO, 'colab', 'three_render.ipynb');

test('loadStory reads the story from an absolute path', async () => {
  const s = await loadStory(STORY);
  assert.ok(s.frames > 0, 'the story has frames');
});

test('a relative --story fails fast and names the directory it resolved from', () => {
  const r = spawnSync(process.execPath, ['src/render.mjs', '--story', 'stories/group_project/story.json', '--frames', '0-0'], {
    cwd: ROOT, encoding: 'utf8',
  });
  assert.equal(r.status, 1, 'exits 1 instead of rendering');
  const err = r.stdout + r.stderr;
  assert.match(err, /does not exist/);
  assert.ok(err.includes(path.join(ROOT, 'stories', 'group_project', 'story.json')), 'prints the resolved path');
  assert.ok(err.includes(ROOT), 'names the working directory npm --prefix sets');
});

test('the colab notebook hands the renderer absolute story and output paths', async () => {
  const nb = JSON.parse(await readFile(NOTEBOOK, 'utf8'));
  const cells = nb.cells.map((c) => (Array.isArray(c.source) ? c.source.join('') : c.source));
  const setup = cells.find((s) => s.includes('STORY_PATH = ')) ?? '';
  assert.match(setup, /ROOT = os\.getcwd\(\)/);
  assert.match(setup, /STORY_PATH = os\.path\.join\(ROOT, STORY\)/);
  assert.match(setup, /CHECK_DIR\s+= os\.path\.join\(ROOT, 'out', 'check'\)/);
  assert.match(setup, /VIDEO_DIR\s+= os\.path\.join\(ROOT, 'out', 'video'\)/);

  const renders = cells.filter((s) => s.includes('npm --prefix poc_three run render'));
  assert.equal(renders.length, 2, 'one-frame check and the full render');
  for (const s of renders) {
    assert.ok(s.includes('% (STORY_PATH,'), '--story comes from STORY_PATH');
    assert.ok(!s.includes('--story %s --w %d --h %d --frames 0-0 --out out/check'), 'no relative out/check');
    assert.ok(!s.includes('--out out/'), 'no relative --out');
  }
  assert.ok(renders.some((s) => s.includes('CHECK_DIR')), 'the frame check writes to CHECK_DIR');
  assert.ok(renders.some((s) => s.includes('VIDEO_DIR')), 'the full render writes to VIDEO_DIR');
  assert.ok(cells.some((s) => s.includes("os.path.join(VIDEO_DIR, 'three.mp4')")), 'the last cell reads that file');
});
