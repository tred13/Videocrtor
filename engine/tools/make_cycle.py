"""make_cycle.py - write a looping walk/run cycle as an R6 clip (assets/anims/<slug>/anim.json).

Timing measured from the reference renders: walk 29 frames x 30 ms = 0.87 s, run 19 x 30 ms = 0.57 s
(the last frame repeats the first, which is what makes the loop seamless). A GIF carries no joint data,
so the poses are ours: legs swing about the hip, arms counter-swing 0.8 of that, the body leans forward.

  python engine/tools/make_cycle.py walk --period 0.87 --leg 28 --arm 22 --lean 5
  python engine/tools/make_cycle.py run  --period 0.57 --leg 40 --arm 30 --lean 10
"""
import argparse, json, math, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import anims
from bvh_to_anim import part_from_dir


def swing(theta):
    """limb direction in rig axes (x right, y forward, z up) for a hip/shoulder pitch of theta radians."""
    return (0.0, math.sin(theta), -math.cos(theta))


def build(period, leg, arm, lean, fps=30):
    n = max(4, round(period * fps))
    kfs = []
    for i in range(n + 1):                       # +1 closes the loop on the first pose
        s = math.sin(2 * math.pi * i / n)
        p = {}
        for part, sign in (('Right Leg', -1), ('Left Leg', 1)):
            p[part] = {'r': part_from_dir(swing(sign * math.radians(leg) * s), anims.JOINT[part][1]),
                       'e': 'Linear', 'd': 'In'}
        for part, sign in (('Right Arm', 1), ('Left Arm', -1)):      # arms counter-swing the legs
            p[part] = {'r': part_from_dir(swing(sign * math.radians(arm) * s), anims.JOINT[part][1]),
                       'e': 'Linear', 'd': 'In'}
        p['Torso'] = {'r': (math.radians(lean), 0.0, 0.0), 'e': 'Linear', 'd': 'In'}
        p['Head'] = {'r': (math.radians(-lean * 0.5), 0.0, 0.0), 'e': 'Linear', 'd': 'In'}
        kfs.append({'t': round(i / fps, 3), 'p': p})
    return kfs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('slug')
    ap.add_argument('--period', type=float, default=0.87)
    ap.add_argument('--leg', type=float, default=28)
    ap.add_argument('--arm', type=float, default=22)
    ap.add_argument('--lean', type=float, default=5)
    ap.add_argument('--fps', type=int, default=30)
    ap.add_argument('--out', default=str(anims.ROOT))
    a = ap.parse_args()
    kfs = build(a.period, a.leg, a.arm, a.lean, a.fps)
    d = Path(a.out) / a.slug
    d.mkdir(parents=True, exist_ok=True)
    (d / 'anim.json').write_text(json.dumps({'kf': kfs}), encoding='utf-8')
    (d / 'meta.json').write_text(json.dumps({'slug': a.slug, 'source': 'make_cycle.py', 'period': a.period,
                                             'fps': a.fps, 'frames': len(kfs)}), encoding='utf-8')
    print('OK', a.slug, len(kfs), 'keyframes,', a.period, 's loop ->', d)


if __name__ == '__main__':
    main()
