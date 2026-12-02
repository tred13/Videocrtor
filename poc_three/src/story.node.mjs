/**
 * story.node.mjs -- the file-system half of story loading, kept out of story.mjs.
 *
 * story.mjs is imported by the browser page, so it must stay free of node: imports; this file
 * is only ever loaded by Node (render.mjs, tests).
 */
import { readFile } from 'node:fs/promises';
import { parseStory } from './story.mjs';

/** Read a story.json and return the parsed timeline, or throw with every problem listed. */
export async function loadStory(path) {
  const parsed = parseStory(await readFile(path, 'utf8'));
  if (parsed.errors.length) {
    throw new Error(`story is not usable:\n  - ${parsed.errors.join('\n  - ')}`);
  }
  return parsed;
}
