"""amc_to_anim.py - CMU Motion Capture Library (ASF skeleton + AMC motion) -> the engine's R6 clip format.

CMU publishes ASF/AMC, not BVH, so this reads both files and runs the skeleton forward itself:
  python engine/tools/amc_to_anim.py 02.asf 02_01.amc walk --start 1.5 --end 3.5
Writes assets/anims/<slug>/anim.json + meta.json in exactly the format bvh_to_anim writes, so anims.convert reads it
unchanged. Root translation is dropped (in-place clip) and the first frame's facing is turned to +Z.

ASF conventions used (CMU's own definitions):
  direction+length = the rest offset from the parent joint to this joint, in the global rest frame;
  axis = the bone's local frame (three angles in degrees about X, then Y, then Z);
  dof = the AMC angles, applied in the listed order about that local frame.
Rest units and up axis are CMU's: Y up, hip height ~16.7, right-handed; the same basis BVH uses.
"""
import argparse, json, math, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bvh_to_anim as B
import anims

I = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
# CMU bone names -> the joint names bvh_to_anim.clip() keys on. R6 draws one cylinder per limb, so the endpoint is the
# wrist and the ankle, not the elbow and the knee: the clip then shows the whole arm/leg reaching, which is all R6 has.
MAP = {'root': 'Hips', 'lowerback': 'Spine', 'thorax': 'Chest', 'head': 'Head',
       'rhumerus': 'RightArm', 'rwrist': 'RightForeArm', 'lhumerus': 'LeftArm', 'lwrist': 'LeftForeArm',
       'rfemur': 'RightUpLeg', 'rfoot': 'RightLeg', 'lfemur': 'LeftUpLeg', 'lfoot': 'LeftLeg'}


def _num(x):
    try: float(x); return True
    except ValueError: return False


def euler_deg(v):
    """ASF axis / root orientation: rotations about X, then Y, then Z (degrees)."""
    rx, ry, rz = (math.radians(c) for c in (v[0], v[1], v[2]))
    return B.mul(B.mul(B.rot('Z', math.degrees(rz)), B.rot('Y', math.degrees(ry))), B.rot('X', math.degrees(rx)))


def load_asf(path):
    """:root, :bonedata (direction, length, axis, dof), :hierarchy -> bones, parents, topological order, root."""
    bones, parent, mode, cur, root = {}, {}, None, None, {}
    for raw in Path(path).read_text(encoding='utf-8', errors='replace').splitlines():
        s = raw.split('#', 1)[0].strip()
        if not s: continue
        if s.startswith(':'):
            mode = s[1:].split()[0].lower(); cur = None; continue
        t = s.split()
        if mode == 'root':
            root[t[0].lower()] = [float(x) for x in t[1:] if _num(x)]
        elif mode == 'bonedata':
            if t[0] == 'begin': cur = {'dof': []}; continue
            if t[0] == 'end':
                bones[cur['name']] = cur; cur = None; continue
            if cur is None: continue
            if t[0] == 'name': cur['name'] = t[1].lower()
            elif t[0] == 'direction': cur['dir'] = tuple(float(x) for x in t[1:4])
            elif t[0] == 'length': cur['len'] = float(t[1])
            elif t[0] == 'axis': cur['axis'] = tuple(float(x) for x in t[1:4])
            elif t[0] == 'dof': cur['dof'] = [x.lower() for x in t[1:]]
        elif mode == 'hierarchy':
            for child in t[1:]: parent[child.lower()] = t[0].lower()
    order, seen = [], set()

    def walk(n):
        if n in seen: return
        seen.add(n)
        if n in bones: order.append(n)
        for child in sorted(c for c, p in parent.items() if p == n): walk(child)
    walk('root')
    for n in sorted(bones):
        if n not in seen: walk(n)
    return bones, parent, order, root


def load_amc(path):
    """AMC -> [{bone: [degrees...]}] in file order. CMU records at 120 frames per second."""
    out, cur, reading = [], None, False
    for raw in Path(path).read_text(encoding='utf-8', errors='replace').splitlines():
        s = raw.split('#', 1)[0].strip()
        if not s: continue
        if s.startswith(':'):
            reading = s.upper().startswith(':DEGREES'); continue
        if not reading: continue
        t = s.split()
        if len(t) == 1 and _num(t[0]):
            if cur is not None: out.append(cur)
            cur = {}
        elif cur is not None:
            cur[t[0].lower()] = [float(x) for x in t[1:] if _num(x)]
    if cur is not None: out.append(cur)
    return out


def pose(bones, parent, order, root, frame):
    """one AMC frame -> ({joint: world position}, {joint: rotation away from rest}) in the CMU global frame."""
    pos, rot = {}, {}
    r6 = list(frame.get('root') or [0.0] * 6)
    while len(r6) < 6: r6.append(0.0)
    pos['root'] = tuple(r6[:3])
    rot['root'] = euler_deg(r6[3:6])
    for name in order:
        if name == 'root': continue
        b = bones[name]
        p = parent.get(name, 'root')
        if p == 'root':
            pos[name] = pos['root']
        else:
            pb = bones[p]
            off = tuple(pb.get('dir', (0.0, 0.0, 0.0))[i] * pb.get('len', 0.0) for i in range(3))
            pos[name] = tuple(pos[p][i] + B.apply(rot[p], off)[i] for i in range(3))
        rax = euler_deg(b.get('axis', (0.0, 0.0, 0.0)))
        rd = I
        for dof, ang in zip(b['dof'], frame.get(name, [])):
            rd = B.mul(rd, B.rot(dof[1].upper(), ang))
        rot[name] = B.mul(rot[p], B.mul(rax, B.mul(rd, B.tr(rax))))
    return pos, rot


def _continuous(frames_):
    """AMC stores every angle modulo a turn, so a bone crossing +-180 jumps. Make each channel continuous first,
    otherwise interpolating between two frames sweeps the limb the long way round through zero."""
    width = {}
    for f in frames_:
        for b, vals in f.items():
            width[b] = max(width.get(b, 0), len(vals))
    for b, n in width.items():
        prev = [None] * n
        for f in frames_:
            v = f.get(b)
            if not v: continue
            for j in range(3 if b == 'root' else 0, min(n, len(v))):
                if prev[j] is not None:
                    v[j] += 360.0 * round((prev[j] - v[j]) / 360.0)
                prev[j] = v[j]
    return frames_


def _smooth(frames_, passes=1):
    """[1 2 1] over the recording's own frames: mocap has single-frame angle spikes that read as a limb teleporting
    once the clip is resampled to 30 fps."""
    for _ in range(passes):
        for b in {k for f in frames_ for k in f}:
            n = max(len(f.get(b, ())) for f in frames_)
            seq = [f.get(b) for f in frames_]
            for j in range(3 if b == 'root' else 0, n):
                col = [s[j] if s and j < len(s) else None for s in seq]
                keep = [i for i, v in enumerate(col) if v is not None]
                for i, v in enumerate(col):
                    if v is None or not 0 < i < len(col) - 1: continue
                    lo, hi = col[i - 1], col[i + 1]
                    if lo is None or hi is None: continue
                    col[i] = (lo + 2 * v + hi) / 4.0
                for i in keep:
                    seq[i][j] = col[i]
    return frames_


def _mix(a, b, j, f):
    """linear blend of one dof value between two AMC frames; a missing channel in 'b' holds 'a'."""
    if j >= len(b): return a
    return a + (b[j] - a) * f


def convert(asf, amc, slug, start=0.0, end=None, fps=30, src=120):
    """ASF+AMC -> (keyframes, meta). Samples at 'fps', drops root translation, turns the first facing to +Z."""
    bones, parent, order, root = load_asf(asf)
    frames_ = _smooth(_continuous(load_amc(amc)))
    i0 = max(0, int(round(start * src)))
    i1 = len(frames_) if end is None else min(len(frames_), int(round(end * src)))
    picked = []
    n = max(2, int(round((i1 - i0) / src * fps)) + 1)     # last sample lands exactly on 'end', so a trimmed cycle loops
    for k in range(n):
        at = i0 + k * (i1 - i0) / (n - 1)
        a = min(len(frames_) - 1, int(at))
        b = min(len(frames_) - 1, a + 1)
        f = at - a
        blend = {bone: [_mix(v, frames_[b].get(bone, []), j, f) for j, v in enumerate(vals)]
                 for bone, vals in frames_[a].items()}
        picked.append(pose(bones, parent, order, root, blend))
    yaw = math.degrees(math.atan2(picked[0][1]['root'][0][2], picked[0][1]['root'][0][0])) if picked else 0.0
    c = B.rot('Y', -yaw)
    out = []
    for pos, rot in picked:
        out.append(({MAP.get(n): B.apply(c, pos[n]) for n in pos if n in MAP},
                    {MAP[n]: B.mul(c, rot[n]) for n in rot if n in MAP}))
    kfs = B.clip(out, fps)
    # R6 is one rigid box per part with no neck and no spine: a CMU head turn slides the head block sideways off the
    # shoulders and a big torso twist shears the hips away from the legs. The head therefore rides the torso, and the
    # torso is clamped to the range a blocky body still reads as natural. Arms carry the gesture; the character's
    # position and facing are untouched.
    lim = (math.radians(28), math.radians(22), math.radians(40))   # torso pitch, roll, yaw
    for kf in kfs:
        if 'Head' in kf['p']: kf['p']['Head']['r'] = [0.0, 0.0, 0.0]
        t = kf['p'].get('Torso')
        if t and 'r' in t: t['r'] = [max(-l, min(l, v)) for v, l in zip(t['r'], lim)]
    first = kfs[0]['p'] if kfs else {}
    q0 = {p: anims._rotvec(first[p]['r']) for p in ('Right Arm', 'Left Arm') if p in first}   # the CMU standing pose holds the arms ~35 deg out; R6's rest is straight down
    for kf in kfs:
        for p, M0 in q0.items():
            if p in kf['p']:
                kf['p'][p]['r'] = B._rotvec(B.mul(B.tr(M0), anims._rotvec(kf['p'][p]['r'])))
    return kfs, {'slug': slug, 'source': Path(amc).name, 'fps': fps, 'frames': len(out),
                 'start': start, 'end': round(i1 / src, 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('asf'); ap.add_argument('amc'); ap.add_argument('slug')
    ap.add_argument('--start', type=float, default=0.0, help='seconds into the clip')
    ap.add_argument('--end', type=float, default=None, help='seconds (default: end of clip)')
    ap.add_argument('--fps', type=int, default=30)
    ap.add_argument('--out', default=str(anims.ROOT))
    a = ap.parse_args()
    kfs, meta = convert(a.asf, a.amc, a.slug, a.start, a.end, a.fps)
    d = Path(a.out) / a.slug
    d.mkdir(parents=True, exist_ok=True)
    (d / 'anim.json').write_text(json.dumps({'kf': kfs}), encoding='utf-8')
    (d / 'meta.json').write_text(json.dumps(meta), encoding='utf-8')
    print('OK', a.slug, len(kfs), 'keyframes at', a.fps, 'fps ->', d)


if __name__ == '__main__':
    main()
