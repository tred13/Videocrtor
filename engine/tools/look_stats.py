"""Measure display RGB (Rec.709 luma, HSV saturation), per tile then averaged.

python tools/look_stats.py sheet.jpg --grid 8x2
python tools/look_stats.py video.mp4
The centre proxy is the central 30% of BOTH dimensions; it is not a face detector.
"""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np


def stats(image, grid=(1, 1)):
    rgb = np.asarray(image, dtype=float) / 255
    cols, rows = grid
    h, w = rgb.shape[:2]
    if cols < 1 or rows < 1 or w < cols or h < rows:
        raise ValueError('grid must contain nonempty tiles')
    tiles = []
    for y in range(rows):
        for x in range(cols):
            a = rgb[y*h//rows:(y+1)*h//rows, x*w//cols:(x+1)*w//cols]
            luma = a @ np.array([.2126, .7152, .0722])
            hi, lo = a.max(2), a.min(2)
            sat = np.divide(hi-lo, hi, out=np.zeros_like(hi), where=hi > 0)
            th, tw = luma.shape
            centre = luma[int(th*.35):max(int(th*.35)+1, int(th*.65)),
                          int(tw*.35):max(int(tw*.35)+1, int(tw*.65))]
            tiles.append(dict(luminance=float(luma.mean()), saturation=float(sat.mean()),
                              dark_share=float((luma < .12).mean()), centre_luminance=float(centre.mean())))
    return dict(mean={k: float(np.mean([t[k] for t in tiles])) for k in tiles[0]}, tiles=tiles)


def gate(image, day=False):
    """Exposure/look gate (idea from Escapement tools/exposure_check.py, MIT). Returns (numbers, problems)."""
    from PIL import Image
    im = image.convert('RGB')
    if im.width > 640:
        im = im.resize((640, max(1, im.height * 640 // im.width)))
    a = np.asarray(im, dtype=float) / 255
    keep = a.max((1, 2)) > .03  # drop letterbox rows; run on renders BEFORE HUD/captions (overlay text reads as blown white)
    if keep.sum() > 8: a = a[keep]
    lum = a @ np.array([.2126, .7152, .0722])
    p5, p50, p95 = np.percentile(lum, [5, 50, 95])
    hi, lo = a.max(2), a.min(2)
    sat = np.divide(hi-lo, hi, out=np.zeros_like(hi), where=hi > 1e-3)
    rg, yb = a[..., 0]-a[..., 1], .5*(a[..., 0]+a[..., 1])-a[..., 2]
    n = dict(blown=float((lo > .985).mean()*100), clipped=float((hi > .985).mean()*100), white=float((lum > .92).mean()*100), p5=float(p5),
             p50=float(p50), p95=float(p95), sat=float(sat[lum > .08].mean()) if (lum > .08).any() else 0.,
             colourful=float((np.hypot(rg.std(), yb.std()) + .3*np.hypot(rg.mean(), yb.mean()))*255))
    probs = []
    # shortcut: limits tuned on 3 sources 2026-11-18 (anim20 v4, a channel Short v4, Escapement); retune on the next 3 Shorts
    if n['blown'] > .5: probs.append(f"blown white {n['blown']:.1f}% (max 0.5)")
    if n['clipped'] > 5: probs.append(f"flat colour clip {n['clipped']:.1f}% (one channel at max, max 5)")
    if n['white'] > 2: probs.append(f"near-white {n['white']:.1f}% (max 2)")
    if p50 > (.58 if day else .45): probs.append(f"overexposed median {p50:.2f} (max {.58 if day else .45})")
    if p50 < .04 and p95 < .25: probs.append(f'murky median {p50:.2f} p95 {p95:.2f}')
    if p5 > (.15 if day else .08): probs.append(f"lifted blacks p5 {p5:.2f} (max {.15 if day else .08})")
    if p95-p5 < .35: probs.append(f'low contrast {p95-p5:.2f} (min 0.35)')
    if n['colourful'] < 18: probs.append(f"dull colour {n['colourful']:.0f} (min 18)")
    if n['sat'] < .12: probs.append(f"desaturated {n['sat']:.2f} (min 0.12)")
    return n, probs


def _video_frames(path, td, count=16):
    probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                            '-of', 'json', str(path)], check=True, capture_output=True, text=True)
    duration = float(json.loads(probe.stdout)['format']['duration'])
    if duration <= 0:
        raise ValueError('video has no duration')
    subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-vf', f'fps={count}/{duration}',
                    '-frames:v', str(count), str(Path(td)/'%02d.png')], check=True)
    return sorted(Path(td).glob('*.png'))


def gate_paths(paths, day=False):
    """Gate stills and/or videos (16 frames each). Returns [(name, numbers, problems)]."""
    from PIL import Image
    out = []
    for path in map(Path, paths):
        if path.suffix.lower() in VIDEO:
            with tempfile.TemporaryDirectory() as td:
                for f in _video_frames(path, td):
                    with Image.open(f) as im:
                        out.append((f'{path.name}#{f.stem}', *gate(im, day)))
        else:
            with Image.open(path) as im:
                out.append((path.name, *gate(im, day)))
    return out


VIDEO = ('.mp4', '.mov', '.webm', '.mkv', '.avi')


def measure(path, grid=(8, 2)):
    from PIL import Image
    path = Path(path)
    if path.suffix.lower() not in VIDEO:
        with Image.open(path) as im:
            return stats(im.convert('RGB'), grid)
    with tempfile.TemporaryDirectory() as td:
        tiles = [measure(p, (1, 1))['mean'] for p in _video_frames(path, td)]
    if not tiles:
        raise ValueError('video has no decoded frames')
    return dict(mean={k: float(np.mean([t[k] for t in tiles])) for k in tiles[0]}, tiles=tiles)


if __name__ == '__main__':
    import sys
    if '--selftest' in sys.argv:
        from PIL import Image
        x = np.linspace(0, 1, 256)
        good = np.stack([np.tile(x, (256, 1)), np.tile(x[:, None], (1, 256)), np.full((256, 256), .3)], 2) * 230
        good[:, :24] = 0  # real blacks (columns, so the letterbox crop keeps them)
        assert not gate(Image.fromarray(good.astype(np.uint8)))[1], gate(Image.fromarray(good.astype(np.uint8)))
        probs = gate(Image.fromarray(np.full((64, 64, 3), 255, np.uint8)))[1]
        assert any('blown' in s for s in probs) and any('dull' in s for s in probs), probs
        print('selftest OK'); sys.exit(0)
    if '--gate' in sys.argv:
        p = argparse.ArgumentParser(description='look gate: PASS/FAIL per still or video frame')
        p.add_argument('--gate', action='store_true'); p.add_argument('--day', action='store_true')
        p.add_argument('--json', action='store_true'); p.add_argument('inputs', nargs='+')
        args = p.parse_args()
        rows = gate_paths(args.inputs, args.day)
        if args.json:
            print(json.dumps([dict(name=r[0], **r[1], problems=r[2]) for r in rows], indent=1))
        else:
            for name, n, probs in rows:
                print(f"{'PASS' if not probs else 'FAIL'} {name}  p5 {n['p5']:.2f} p50 {n['p50']:.2f} p95 {n['p95']:.2f} "
                      f"blown {n['blown']:.1f}% clip {n['clipped']:.1f}% sat {n['sat']:.2f} col {n['colourful']:.0f}  {'; '.join(probs)}")
            print(f'{sum(not r[2] for r in rows)}/{len(rows)} pass')
        sys.exit(0 if all(not r[2] for r in rows) else 2)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('input'); p.add_argument('--grid', default='8x2')
    args = p.parse_args()
    try:
        grid = tuple(map(int, args.grid.lower().split('x')))
        if len(grid) != 2 or min(grid) < 1: raise ValueError()
    except ValueError:
        p.error('--grid must be positive COLSxROWS')
    print(json.dumps(measure(args.input, grid)['mean'], indent=2))
