import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import { serve } from '../src/serve.mjs';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const STORY = process.env.STORY ?? path.join(ROOT, '..', 'stories', 'group_project', 'story.json');

test('the page loads, parses the story and gets a WebGL context', async (t) => {
  let server;
  try {
    server = await serve({ storyPath: STORY });
  } catch {
    return t.skip(`no story at ${STORY}`);
  }
  let browser;
  try {
    browser = await chromium.launch({
      executablePath: process.env.CHROME || undefined,
      args: ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
    });
  } catch {
    await server.close();
    return t.skip('no chromium available');
  }
  const page = await browser.newPage({ viewport: { width: 540, height: 960 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  try {
    await page.goto(`${server.url}?w=540&h=960`);
    await page.waitForFunction('window.ready === true', { timeout: 60_000 });
    const info = await page.evaluate('window.frameInfo()');
    assert.deepEqual(errors, []);
    assert.equal(info.width, 540);
    assert.equal(info.height, 960);
    assert.ok(info.frames > 0, 'the page reports a frame count for the story');
    assert.match(info.gl, /WebGL/i);
    const scenes = await page.evaluate('window.story.timeline.length');
    assert.ok(scenes >= 1);
  } finally {
    await browser.close();
    await server.close();
  }
});
