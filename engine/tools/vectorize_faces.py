"""vectorize_faces.py - redraw every flat decal face as crisp vector art and save face_hi.png (1440 px) next to it.

Roblox's public API hands out at most 700/720 px per face, and that copy is soft. These faces are two-tone
flat art with alpha, so tracing the silhouette with potrace and filling the outline again at any size gives
hard edges without inventing detail - the engine picks face_hi.png up on its own (faces.py lib_image).

  python engine/tools/vectorize_faces.py [--only slug] [--size 1440] [--dry]

Needs pip: pillow potracer cairosvg (author machine only; the Colab render does not run this).
"""
import argparse, sys
from pathlib import Path

from PIL import Image, ImageOps
import potrace, cairosvg

ROOT = Path(__file__).resolve().parents[1]
FACES = ROOT / 'assets' / 'faces'
DARK = 110   # luminance split between the black outline and the white highlights inside it


def outline(mask, turd=2):
    """potracer traces the 0-pixels, so it is handed the inverted mask; returns one SVG path string."""
    out = []
    for curve in potrace.Bitmap(ImageOps.invert(mask.convert('L'))).trace(turdsize=turd, alphamax=1.0, opttolerance=0.2):
        s, d = curve.start_point, [f'M{curve.start_point.x:.2f},{curve.start_point.y:.2f}']
        for seg in curve.segments:
            if seg.is_corner:
                d.append(f'L{seg.c.x:.2f},{seg.c.y:.2f}L{seg.end_point.x:.2f},{seg.end_point.y:.2f}')
            else:
                d.append(f'C{seg.c1.x:.2f},{seg.c1.y:.2f} {seg.c2.x:.2f},{seg.c2.y:.2f} {seg.end_point.x:.2f},{seg.end_point.y:.2f}')
        d.append('Z')
        out.append(''.join(d))
    return ' '.join(out)


def redraw(src, size):
    im = Image.open(src).convert('RGBA')
    w, h = im.size
    solid = im.getchannel('A').point(lambda v: 255 if v > 110 else 0)
    lum = im.convert('L')
    opaque = list(solid.getdata())
    lums = list(lum.getdata())
    mid = sum(1 for a_, v in zip(opaque, lums) if a_ and DARK - 40 < v < DARK + 40)
    if opaque.count(255) and mid / opaque.count(255) > 0.28:
        raise ValueError(f'{mid / opaque.count(255):.0%} mid-tone pixels: not flat two-tone art, kept the plain copy')
    dark = Image.composite(Image.new('L', (w, h), 255), Image.new('L', (w, h), 0),
                           Image.composite(lum.point(lambda v: 255 if v < DARK else 0), Image.new('L', (w, h), 0), solid))
    light = Image.composite(Image.new('L', (w, h), 255), Image.new('L', (w, h), 0),
                            Image.composite(lum.point(lambda v: 255 if v >= DARK else 0), Image.new('L', (w, h), 0), solid))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">'
           f'<path d="{outline(dark)}" fill="#000"/><path d="{outline(light)}" fill="#fff"/></svg>')
    tmp = src.with_suffix('.tmp.svg')
    tmp.write_text(svg, encoding='utf-8')
    try:
        cairosvg.svg2png(url=str(tmp), write_to=str(src.with_name('face_hi.png')),
                         output_width=size, output_height=size)
    finally:
        tmp.unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', help='one face slug')
    ap.add_argument('--size', type=int, default=1440)
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    todo = sorted(p for p in FACES.iterdir() if p.is_dir() and (not a.only or a.only in p.name))
    for d in todo:
        src = d / 'face.png'
        if not src.exists():
            print('SKIP', d.name, 'no face.png'); continue
        if a.dry:
            print('WOULD', d.name); continue
        try:
            redraw(src, a.size)
            print('OK', d.name)
        except Exception as e:
            print('FAIL', d.name, str(e)[:100])
    print('done', len(todo))


if __name__ == '__main__':
    main()
