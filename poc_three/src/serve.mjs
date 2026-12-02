/**
 * serve.mjs -- the tiny static server both `npm start` and the renderer use.
 *
 * The document root is the repository root, so the page can import three from
 * poc_three/node_modules and fetch /stories/<name>/story.json with the same relative URLs a
 * static host (or the Code preview) uses. One extra mount:
 *
 *   /story.json -> the story file the caller named (so a story outside the repo still works)
 *
 * A server is needed because ES modules and fetch() do not work from file:// (CORS).
 */
import { createServer } from 'node:http';
import { createReadStream } from 'node:fs';
import { stat } from 'node:fs/promises';
import path from 'node:path';
import { parseArgs } from 'node:util';
import { fileURLToPath } from 'node:url';

const SRC = path.dirname(fileURLToPath(import.meta.url));
const PKG = path.dirname(SRC);
export const ROOT = path.dirname(PKG);
export const PAGE = '/poc_three/src/index.html';

const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
};

/** Map a URL path to a file on disk, refusing anything outside the repo or the story. */
function resolve(urlPath, storyPath) {
  if (urlPath === '/story.json') return storyPath;
  const file = path.join(ROOT, path.normalize(urlPath));
  return file.startsWith(ROOT + path.sep) ? file : null;
}

/**
 * @param {{storyPath:string}} opts
 * @returns {Promise<{url:string, close:()=>Promise<void>}>}
 */
export async function serve({ storyPath }) {
  const server = createServer(async (req, res) => {
    const urlPath = decodeURIComponent(new URL(req.url, 'http://x').pathname);
    const file = resolve(urlPath, storyPath);
    try {
      if (!file || !(await stat(file)).isFile()) throw new Error('not found');
      res.writeHead(200, { 'content-type': TYPES[path.extname(file)] ?? 'application/octet-stream' });
      createReadStream(file).pipe(res);
    } catch {
      res.writeHead(404).end('not found');
    }
  });
  await new Promise((ok) => server.listen(0, '127.0.0.1', ok));
  const { port } = server.address();
  return {
    url: `http://127.0.0.1:${port}${PAGE}`,
    close: () => new Promise((ok) => server.close(ok)),
  };
}

// `npm start -- --story stories/group_project/story.json`
if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const { values } = parseArgs({ options: { story: { type: 'string', default: 'stories/group_project/story.json' } } });
  const { url } = await serve({ storyPath: path.resolve(values.story) });
  console.log(`three.js story preview: ${url}?w=540&h=960&story=/story.json`);
}
