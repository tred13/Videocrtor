#!/usr/bin/env node
/**
 * render.mjs -- draw every frame of a story with three.js and write <out>/three.mp4.
 *
 *   node src/render.mjs --story ../Videocrtor/stories/group_project/story.json --w 1080 --h 1920
 *
 * Everything is JavaScript: Chromium is driven by Playwright, the frames are PNGs written by
 * this process, and ffmpeg (ffmpeg-static) joins them. There is no Python and no Blender step.
 */
import { mkdir, writeFile, rm } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import path from 'node:path';
import { parseArgs } from 'node:util';
import ffmpeg from 'ffmpeg-static';
import { chromium } from 'playwright';
import { loadStory } from './story.node.mjs';
import { serve } from './serve.mjs';

const { values: opt } = parseArgs({
  options: {
    story: { type: 'string', default: 'stories/group_project/story.json' },
    out: { type: 'string', default: 'out' },
    w: { type: 'string', default: '1080' },
    h: { type: 'string', default: '1920' },
    frames: { type: 'string' },
    keep: { type: 'boolean', default: false },
    'chrome': { type: 'string', default: process.env.CHROME },
    verbose: { type: 'boolean', default: false },
    progress: { type: 'string', default: '10' },
  },
});

const storyPath = path.resolve(opt.story);
const outDir = path.resolve(opt.out);
const width = Number(opt.w);
const height = Number(opt.h);

let loaded;
try {
  loaded = await loadStory(storyPath);
} catch (err) {
  if (err.code !== 'ENOENT') throw err;
  throw new Error(`--story ${opt.story} -> ${storyPath} does not exist.\n` +
    `Relative paths are read from ${process.cwd()} (npm --prefix runs the script inside the package), ` +
    `so pass an absolute path.`);
}
const total = loaded.frames;
const [first, last] = (opt.frames ?? `0-${total - 1}`).split('-').map(Number);
if (!(first >= 0 && last < total && first <= last)) {
  throw new Error(`--frames ${opt.frames}: this story has frames 0-${total - 1}`);
}
const count = last - first + 1;
const every = Math.max(1, Number(opt.progress) || 1);

await mkdir(outDir, { recursive: true });
console.log(`${storyPath}\n${count} frame(s) of ${total} at ${loaded.fps} fps, ${width}x${height} -> ${outDir}`);

const server = await serve({ storyPath });
const browser = await chromium.launch({
  executablePath: opt.chrome || undefined,
  args: ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
         '--disable-dev-shm-usage', '--hide-scrollbars'],
});
const page = await browser.newPage({ viewport: { width, height } });
const pageErrors = [];
page.on('pageerror', (err) => pageErrors.push(String(err)));
page.on('console', (msg) => { if (msg.type() === 'error' && !msg.text().includes('404')) pageErrors.push(msg.text()); });

await page.goto(`${server.url}?w=${width}&h=${height}`);
await page.waitForFunction('window.ready === true', { timeout: 60_000 });
console.log('GL:', await page.evaluate('window.frameInfo()'), pageErrors.length ? `errors: ${pageErrors}` : '');

const started = Date.now();
for (let frame = first, i = 1; frame <= last; frame++, i++) {
  await page.evaluate((t) => window.renderFrame(t), frame / loaded.fps);
  const dataUrl = await page.evaluate('window.grabFrame()');
  await writeFile(path.join(outDir, `${String(frame).padStart(4, '0')}.png`),
                  Buffer.from(dataUrl.split(',')[1], 'base64'));
  if (i % every === 0 || i === count) {
    const elapsed = (Date.now() - started) / 1000;
    const eta = (elapsed / i) * (count - i);
    console.log(`frame ${frame} | ${i}/${count} | ${(elapsed / i).toFixed(2)}s/frame | eta ${eta.toFixed(0)}s`);
  }
}

await browser.close();
await server.close();
const seconds = (Date.now() - started) / 1000;
console.log(`RENDER ${seconds.toFixed(1)}s | ${(seconds / count).toFixed(3)}s/frame | ${count} frames`);

if (pageErrors.length) {
  console.error('page errors during the run:\n  ' + pageErrors.join('\n  '));
  process.exitCode = 1;
}

// ---- encode ----
const mp4 = path.join(outDir, 'three.mp4');
const pattern = path.join(outDir, '%04d.png');
const ff = spawn(ffmpeg, ['-v', 'error', '-y', '-framerate', String(loaded.fps), '-start_number', String(first),
                          '-i', pattern, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '20', mp4],
                 { stdio: ['ignore', 'inherit', 'inherit'] });
const code = await new Promise((ok) => ff.on('close', ok));
if (code !== 0) throw new Error(`ffmpeg exited ${code}`);
console.log(`VIDEO ${mp4} | ${(count / loaded.fps).toFixed(1)}s`);

if (!opt.keep) {
  for (let frame = first; frame <= last; frame++) {
    await rm(path.join(outDir, `${String(frame).padStart(4, '0')}.png`), { force: true });
  }
}
