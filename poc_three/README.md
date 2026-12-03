# poc_three -- a three.js render path

This is a **separate render path that ships on `main` beside the engine**, not a
replacement for it. The Blender engine and `scripts/validate_story.py` are untouched.

## Why it exists

The Cycles render of the 24 s story (`stories/group_project/story.json`) takes tens of minutes on
a Colab T4 for 720 frames at 540x960. This path renders the same story with three.js (WebGL) to
see what wall-clock cost looks like when nothing is path traced.

## Measured (headless Chromium, software WebGL on a machine without a GPU)

| Run | Frames | Wall clock | Per frame |
| --- | --- | --- | --- |
| 540x960 | 720 (the whole story) | 27.0 s | 0.038 s |
| 1080x1920 (final size, no upscale step) | 60 (2 s sample) | 7.3 s | 0.16 s |

Extrapolating the 1080x1920 number to the whole story gives about 2 minutes. These numbers come
from SwiftShader, because the machine has no GPU; hardware WebGL on a T4 should be no slower, but
that was **not measured here**. The Blender `preview` tier it is compared with (540x960, 8
samples, 720 frames) had not finished after 22 minutes on the user's Colab T4.

## Layout

```
poc_three/
  src/story.mjs        story.json -> validated timeline (fps, scenes, beats, shots, captions)
  src/story.node.mjs   the same parse, reading the file from disk
  src/scene.mjs        the three.js world: sets, cast, camera, renderFrame(t)
  src/index.html       the live page (import map, timeline scrubber)
  src/serve.mjs        the loopback static server used by the page and the renderer
  src/render.mjs       frame loop -> PNGs -> MP4 through ffmpeg-static
  test/                node:test suites (story parse, page + WebGL gate)
```

## Run it

```bash
npm --prefix poc_three install          # three, playwright, ffmpeg-static
npx --prefix poc_three playwright install chromium   # once, if the browser is missing
npm --prefix poc_three run render -- --story "$PWD/stories/group_project/story.json" \
  --w 1080 --h 1920 --out "$PWD/out/group_project"
# -> out/group_project/three.mp4
```

Look at one frame without writing a video (the page is served, not encoded):

```bash
npm --prefix poc_three start        # prints a loopback URL with ?w=&h=&story=
```

`CHROME=/path/to/chrome` overrides the browser. `--frames 0-59` renders a slice;
`--progress 50` sets how often the progress line prints (every 50 frames, default 10).

## What it reads from story.json

`fps`, `scenes[].seconds`, `scenes[].set.preset`, `scenes[].cast[]` (`at`, `yaw`), the root
`cast` colours, `scenes[].shots[]` (`t`, `kind`, `on`) and `scenes[].beats[]` (`t`, `who`,
`say`, `talk`). The page fetches the real file over a loopback HTTP server, so a story edit shows
up on the next run with no copy step.

## What it does not do (yet)

- Only `classroom2` / `classroom` sets are modelled; other presets fall back to a plain room.
- No Roblox asset library: hair, faces and props are boxes built from the cast colours.
- No lip-sync, no camera easing, no music or voice mixing -- `scripts/voices.py` is the only
  audio path and it is not wired in here.
- No collision or framing gates: nothing checks that a face is in frame.
- Resolution is the render resolution; there is no upscale step.

## Running it on Colab

Open **`colab/three_render.ipynb`** and run the cells in order. It clones the repository's
`main` branch, installs Chromium through Playwright plus three.js and ffmpeg-static, renders one frame
as a check, then the whole story, and shows the MP4. Nothing in it installs bpy or calls the
Blender engine.

Rendering is run by the human in Colab; this folder does not ship rendered output.

## The engine's own scene, drawn by three.js

`engine/build.py --export-glb <out>.glb` writes the scene the Blender engine built (real
Kenney set, real Roblox characters and hair, the six cameras, the lights) plus `<out>.json`
with the frame of each camera cut. `src/glb.html?glb=<url>&cuts=<url>&w=1080&h=1920&frame=<n>`
plays it in three.js with no Blender in the render loop.
