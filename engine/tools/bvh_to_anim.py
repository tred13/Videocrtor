"""bvh_to_anim.py - turn a captured BVH (RGB MoCap / SyncRig / any) into the engine's R6 clip format.

  python engine/tools/bvh_to_anim.py walk.bvh walk --fps 30
  -> engine/assets/anims/walk/{anim.json,meta.json}

The six-part R6 rig has no elbows or knees, so the capture is simplified the way the rig is: an arm is one
segment (shoulder -> elbow) and a leg one segment (hip -> knee); ForeArm/Leg/Hand/Foot only give the direction.
BVH is assumed Y-up with the character facing +Z (what RGB MoCap and SyncRig export).

anim.json is {'kf': [{'t', 'p': {part: {'r': [x,y,z] pose rotation vector, 'e', 'd'}}}]} - the same Pose
rotations the engine reads, computed without Blender.

Capture -> clip:
1. RGB MoCap (Windows, free) or SyncRig (Blender 4.x, Apache 2.0): record the move, export BVH.
2. python engine/tools/bvh_to_anim.py that.bvh <slug> --fps 30
3. python engine/anims.py --list   (or story --tier none) to confirm the clip loads.
4. Delete the BVH and the video; only assets/anims/<slug>/anim.json stays.
"""
import argparse, json, math
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import anims  # _mm, _t, _rotvec, _euler_xyz, _P, and the rig's C0 rotations

ARM = {'Right Arm': ('RightArm', 'RightForeArm'), 'Left Arm': ('LeftArm', 'LeftForeArm')}
LEG = {'Right Leg': ('RightUpLeg', 'RightLeg'), 'Left Leg': ('LeftUpLeg', 'LeftLeg')}
I = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def load(path):
    joints, stack, motion, mode, ft = [], [], [], 'hier', None
    for line in Path(path).read_text(encoding='utf-8', errors='replace').splitlines():
        s = line.strip()
        if s.startswith('MOTION'):
            mode = 'motion'; continue
        if mode == 'motion':
            if s.lower().startswith('frame time:'):
                ft = float(s.split(':', 1)[1]) if s.split(':', 1)[1].strip() else None
            elif s and not s.lower().startswith('frames:'):
                motion.append([float(x) for x in s.split()])
            continue
        if s.startswith(('ROOT', 'JOINT')):
            joints.append({'name': s.split()[1], 'parent': stack[-1] if stack else None, 'off': (0, 0, 0), 'ch': []})
            stack.append(s.split()[1])
        elif s.startswith('End Site'):
            stack.append('__end__')
        elif s == '}':
            if stack: stack.pop()
        elif s.startswith('OFFSET'):
            joints[-1]['off'] = tuple(float(x) for x in s.split()[1:4])
        elif s.startswith('CHANNEL'):
            joints[-1]['ch'].extend(s.split()[2:])   # 'CHANNELS 3 Xrotation ...' -> the names, not the count
    order = [ch for j in joints for ch in j['ch']]
    return joints, motion, order, ft


def rot(axis, deg):
    t = math.radians(deg); c, s = math.cos(t), math.sin(t)
    if axis == 'X': return ((1, 0, 0), (0, c, -s), (0, s, c))
    if axis == 'Y': return ((c, 0, s), (0, 1, 0), (-s, 0, c))
    return ((c, -s, 0), (s, c, 0), (0, 0, 1))


def mul(a, b): return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))
def tr(m): return tuple(tuple(m[j][i] for j in range(3)) for i in range(3))
def apply(m, v): return tuple(sum(m[i][k] * v[k] for k in range(3)) for i in range(3))
def sub(a, b): return tuple(a[i] - b[i] for i in range(3))


def frames(joints, motion, order):
    out = []
    for row in motion:
        pos, rots, idx = {}, {}, 0
        for j in joints:
            R = I
            for ch in j['ch']:                      # slice per joint: channel names repeat across joints
                R = mul(R, rot(ch[0], row[idx] if idx < len(row) else 0.0))
                idx += 1
            p = j['parent']
            base = pos.get(p, (0, 0, 0))
            bp = rots.get(p, I)
            pos[j['name']] = tuple(base[i] + apply(bp, j['off'])[i] for i in range(3))
            rots[j['name']] = mul(bp, R)
        out.append((pos, rots))
    return out


def to_rig(v):
    """a BVH direction (Y up, Z forward) in the rig's axes, through the engine's own Roblox -> rig basis."""
    return apply(anims._P, v)


def part_from_dir(d, c0):
    """direction (rig axes) -> the Pose rotation vector whose rig matrix sends (0,0,-1) onto it."""
    n = math.sqrt(sum(c * c for c in d)) or 1.0
    d = tuple(c / n for c in d)
    z = (0.0, 0.0, -1.0)
    ax = (z[1] * d[2] - z[2] * d[1], z[2] * d[0] - z[0] * d[2], z[0] * d[1] - z[1] * d[0])
    ang = math.acos(max(-1.0, min(1.0, sum(z[i] * d[i] for i in range(3)))))
    na = math.sqrt(sum(c * c for c in ax)) or 1.0
    v = (ax[0] / na * ang, ax[1] / na * ang, ax[2] / na * ang)
    M = anims._mm(anims._rotvec(v), ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))
    R = anims._mm(anims._mm(tr(c0), anims._mm(anims._mm(anims._t(anims._P), M), anims._P)), c0)
    ang = math.acos(max(-1.0, min(1.0, (R[0][0] + R[1][1] + R[2][2] - 1) / 2)))
    if ang < 1e-7: return (0.0, 0.0, 0.0)
    s = math.sin(ang)
    axs = ((R[2][1] - R[1][2]) / (2 * s), (R[0][2] - R[2][0]) / (2 * s), (R[1][0] - R[0][1]) / (2 * s))
    return (axs[0] * ang, axs[1] * ang, axs[2] * ang)


def rig_vec(x, y, z, c0):
    """body/head euler (x, twist, lean) in degrees -> the Pose rotation vector the engine reads back as it."""
    return (math.radians(x), math.radians(z), math.radians(y))


def _rotvec(R):
    """rotation matrix -> the shortest rotation vector (axis times angle)."""
    ang = math.acos(max(-1.0, min(1.0, (R[0][0] + R[1][1] + R[2][2] - 1) / 2)))
    if ang < 1e-7: return (0.0, 0.0, 0.0)
    s = math.sin(ang)
    return ((R[2][1] - R[1][2]) / (2 * s) * ang, (R[0][2] - R[2][0]) / (2 * s) * ang,
            (R[1][0] - R[0][1]) / (2 * s) * ang)


def part_vec(M, c0):
    """A part's world rotation -> the Pose rotation vector for it (the engine conjugates by c0, so undo that).
    Three euler angles put back together lost up to 1.87 of the matrix on a twisted chest."""
    return _rotvec(anims._mm(anims._mm(tr(c0), M), c0))


def euler_part(M, c0):
    R = anims._mm(anims._mm(tr(c0), anims._mm(anims._mm(anims._t(anims._P), M), anims._P)), c0)
    return anims._euler_xyz(R)


def _same_turn(angles, prev):
    """Torso/Head angles are read modulo a turn; keep each axis on the turn nearest the previous frame, so a yaw
    crossing +-180 does not snap a full circle in one frame."""
    if prev is None: return angles
    return tuple(a + 360.0 * round((p - a) / 360.0) for a, p in zip(angles, prev))


def clip(frames_, fps=30):
    """(pos, rots) frames keyed by joint name -> the engine's keyframe list (t, parts)."""
    frames_ = list(frames_)
    have = {n for pos, rots in frames_ for n in rots}
    body = next((n for n in ('Chest', 'Spine', 'Spine1', 'Torso', 'Hips') if n in have), 'Hips')
    kfs = []
    prev_body = prev_head = None
    for i, (pos, rots) in enumerate(frames_):
        p, Rb = {}, rots.get(body, I)
        for part, (a, b) in ARM.items():
            if a in have and b in have:
                p[part] = {'r': part_from_dir(to_rig(apply(tr(Rb), sub(pos[b], pos[a]))), anims.JOINT[part][1]),
                           'e': 'Linear', 'd': 'In'}
        for part, (a, b) in LEG.items():
            if a in have and b in have:
                p[part] = {'r': part_from_dir(to_rig(apply(tr(rots.get('Hips', I)), sub(pos[b], pos[a]))), anims.JOINT[part][1]),
                           'e': 'Linear', 'd': 'In'}
        if 'Chest' in have or 'Spine' in have:
            p['Torso'] = {'r': part_vec(Rb, anims._RJ), 'e': 'Linear', 'd': 'In'}
        if 'Head' in have:
            p['Head'] = {'r': part_vec(mul(tr(Rb), rots['Head']), anims._RJ), 'e': 'Linear', 'd': 'In'}
        kfs.append({'t': round(i / fps, 3), 'p': p})
    return kfs


def convert(path, name='clip', fps=None):
    """BVH -> keyframes. fps=None follows the file's own Frame Time (CMU is 120, most rigs 30)."""
    joints, motion, order, ft = load(path)
    if fps is None:
        fps = round(1.0 / ft) if ft else 30
    return clip(frames(joints, motion, order), fps), fps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('bvh'); ap.add_argument('slug')
    ap.add_argument('--fps', type=int, default=None, help='default: the file\'s Frame Time line')
    ap.add_argument('--out', default=str(anims.ROOT))
    a = ap.parse_args()
    kfs, fps = convert(a.bvh, a.slug, a.fps)
    d = Path(a.out) / a.slug
    d.mkdir(parents=True, exist_ok=True)
    (d / 'anim.json').write_text(json.dumps({'kf': kfs}), encoding='utf-8')
    (d / 'meta.json').write_text(json.dumps({'slug': a.slug, 'source': Path(a.bvh).name,
                                             'fps': fps, 'frames': len(kfs)}), encoding='utf-8')
    print('OK', a.slug, len(kfs), 'keyframes at', fps, 'fps ->', d)


if __name__ == '__main__':
    main()
