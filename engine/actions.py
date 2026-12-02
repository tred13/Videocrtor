"""Creature ACTIONS - one-off story beats keyed on the pivots of the beasts.py / dragon.py creatures.
Serves the story keys: attack (lunge/bite/slam), hit (flinch from a blow), startle (jump-back fright), die (topple/sink).
Each function keys only pivot ROTATIONS and the '<name> body' location/rotation (plus body scale for the ghost's shrink/fade),
never the root, and returns (first_frame, last_frame) it owns. Units: studs, S = 0.5 m. Facing is local -Y."""
import math
import bpy
from mathutils import Vector
from dragon import S, _find, _smooth


def _maybe(root, name):
    """Object named name under root, or None."""
    return next((o for o in root.children_recursive if o.name == name), None)


def _kr(obj, index, keys):
    """Key rotation_euler[index] through (frame, degrees) pairs."""
    for f, deg in keys:
        obj.rotation_euler[index] = math.radians(deg)
        obj.keyframe_insert('rotation_euler', frame=f, index=index)
    _smooth(obj)


def _kl(obj, index, keys):
    """Key location[index] through (frame, studs) pairs."""
    for f, v in keys:
        obj.location[index] = v * S
        obj.keyframe_insert('location', frame=f, index=index)
    _smooth(obj)


def _ks(obj, keys):
    """Key uniform scale through (frame, factor) pairs."""
    for f, v in keys:
        obj.scale = (v, v, v)
        for i in range(3):
            obj.keyframe_insert('scale', frame=f, index=i)
    _smooth(obj)


def attack(root, kind, f0):
    """Wind up 5 f (lean/coil back), strike in 4 (lunge ~1.5 studs along -Y, neck forward), hold 3, recover 8."""
    n = root.name
    body = _find(root, n + ' body')
    fA, fS, fH, fE = f0 + 5, f0 + 9, f0 + 12, f0 + 20
    pitch = (-25.0, 10.0) if kind == 'spider' else (-6.0, 8.0)   # the spider rears up before it slams
    _kl(body, 1, ((f0, 0.0), (fA, 0.4), (fS, -1.5), (fH, -1.5), (fE, 0.0)))
    _kr(body, 0, ((f0, 0.0), (fA, pitch[0]), (fS, pitch[1]), (fH, pitch[1]), (fE, 0.0)))
    neck = _maybe(root, n + ' neck')
    if neck is not None:
        coil = -25.0 if kind == 'snake' else -10.0
        _kr(neck, 0, ((f0, 0.0), (fA, coil), (fS, 30.0 if kind == 'snake' else 22.0),
                      (fH, 30.0 if kind == 'snake' else 22.0), (fE, 0.0)))
    arms = [o for o in root.children_recursive if 'arm' in o]
    if kind == 'ogre':   # both arms swing down in an overhead smash
        for o in arms:
            _kr(o, 0, ((f0, 0.0), (fA, -100.0), (fS, 40.0), (fH, 40.0), (fE, 0.0)))
    elif kind == 'dragon':   # jaw opens, then snaps shut at the strike
        _kr(_find(root, n + ' jaw'), 0, ((f0, 0.0), (fA + 2, 35.0), (fS + 1, 0.0), (fE, 0.0)))
    elif kind == 'snake':   # coil back on segs 0-2, then straighten into the strike
        segs = sorted((o for o in root.children_recursive if 'seg' in o), key=lambda o: o['seg'])
        for o in segs[:3]:
            s = -1.0 if o['seg'] % 2 else 1.0
            _kr(o, 2, ((f0, 0.0), (fA, s * 20.0), (fS, -s * 6.0), (fH, -s * 6.0), (fE, 0.0)))
    elif kind == 'spider':   # front legs raised in the rear-up, slammed down
        for o in (o for o in root.children_recursive if 'leg' in o and o.name.endswith(('L0', 'R0'))):
            _kr(o, 1, ((f0, 0.0), (fA, -o['side'] * 35.0), (fS, o['side'] * 8.0), (fH, o['side'] * 8.0), (fE, 0.0)))
    elif kind == 'ghost':   # swoop: body drops a stud, arms flung out
        _kl(body, 2, ((f0, 0.0), (fS, -1.0), (fH, -1.0), (fE, 0.0)))
        for o in arms:
            s = 1.0 if o.location.x < 0 else -1.0
            _kr(o, 1, ((f0, 0.0), (fA, -s * 20.0), (fS, s * 55.0), (fH, s * 55.0), (fE, 0.0)))
    return (f0, fE)


def hit(root, kind, f0, side=0):
    """Flinch: body recoils +Y 0.8 studs and tilts away from the blow, neck snaps back, overshoots and settles in 12 f."""
    n = root.name
    body = _find(root, n + ' body')
    fP, fO, fS2, fE = f0 + 2, f0 + 5, f0 + 9, f0 + 12
    _kl(body, 1, ((f0, 0.0), (fP, 0.8), (fO, 0.15), (fS2, 0.03), (fE, 0.0)))
    if side == 0:
        _kr(body, 0, ((f0, 0.0), (fP, -10.0), (fO, 3.0), (fS2, -1.0), (fE, 0.0)))
    else:
        _kr(body, 1, ((f0, 0.0), (fP, -side * 12.0), (fO, side * 3.0), (fS2, -side * 1.0), (fE, 0.0)))
    neck = _maybe(root, n + ' neck')
    if neck is not None:
        _kr(neck, 0, ((f0, 0.0), (fP, -18.0), (fO, 6.0), (fS2, -2.0), (fE, 0.0)))
    else:   # ghost: arms flail back instead
        for o in (o for o in root.children_recursive if 'arm' in o):
            _kr(o, 0, ((f0, 0.0), (fP, -45.0), (fO, 10.0), (fS2, -3.0), (fE, 0.0)))
    return (f0, fE)


def startle(root, kind, f0):
    """Jump-back fright: body up ~0.6 studs and back +Y 1 stud in 4 f, neck up, settles over 10 more."""
    n = root.name
    body = _find(root, n + ' body')
    fU, fD, fB, fE = f0 + 4, f0 + 8, f0 + 11, f0 + 14
    _kl(body, 2, ((f0, 0.0), (fU, 0.6), (fD, -0.06), (fB, 0.02), (fE, 0.0)))
    _kl(body, 1, ((f0, 0.0), (fU, 1.0), (fD, 0.1), (fB, 0.03), (fE, 0.0)))
    neck = _maybe(root, n + ' neck')
    if neck is not None:
        _kr(neck, 0, ((f0, 0.0), (fU, -25.0 if kind == 'snake' else -18.0), (fD, 4.0), (fB, -1.0), (fE, 0.0)))
    else:   # ghost: shrinks, pops back, arms thrown up
        _ks(body, ((f0, 1.0), (fU, 0.8), (fD, 1.06), (fE, 1.0)))
        for o in (o for o in root.children_recursive if 'arm' in o):
            _kr(o, 0, ((f0, 0.0), (fU, -35.0), (fD, 8.0), (fE, 0.0)))
    return (f0, fE)


def die(root, kind, f0):
    """Topple onto the side over 14 f (body roll ~85 deg about local Y, lowered to land on the ground, limbs limp),
    a small bounce at landing, then still. Ghost: sinks and fades to scale 0 over 20 f. Snake: straightens, head drops."""
    n = root.name
    body = _find(root, n + ' body')
    if kind == 'ghost':
        fE = f0 + 20
        _kl(body, 2, ((f0, 0.0), (f0 + 6, -0.3), (fE, 0.0)))
        _ks(body, ((f0, 1.0), (f0 + 6, 0.9), (fE, 0.0)))
        for o in (o for o in root.children_recursive if 'arm' in o):
            _kr(o, 0, ((f0, 0.0), (fE, 25.0)))
        return (f0, fE)
    if kind == 'snake':
        fE = f0 + 14
        segs = sorted((o for o in root.children_recursive if 'seg' in o), key=lambda o: o['seg'])
        for o in segs:   # the wave dies out: every segment straightens
            _kr(o, 2, ((f0, 0.0), (fE, 0.0)))
        _kr(_find(root, n + ' neck'), 2, ((f0, 0.0), (f0 + 3, -6.0), (fE, 40.0)))   # the head slumps sideways
        return (f0, fE)
    fT, fB1, fB2, fE = f0 + 14, f0 + 16, f0 + 19, f0 + 22
    roll = 85.0
    parts = []   # (obj, channel, final degrees): legs/arms limp outward, head lolls, tail and wings slacken
    for o in (o for o in root.children_recursive if 'leg' in o):
        parts.append((o, 1, (-1.0 if o.location.x < 0 else 1.0) * 18.0))
    for o in (o for o in root.children_recursive if 'arm' in o):
        parts.append((o, 1, (1.0 if o.location.x < 0 else -1.0) * 35.0))
    neck = _maybe(root, n + ' neck')
    if neck is not None:
        parts.append((neck, 2, 25.0))
    tail = _maybe(root, n + ' tail')
    if tail is not None:
        parts.append((tail, 0, 15.0))
    if kind == 'dragon':
        for tag, s in (('wing L', 1.0), ('wing R', -1.0)):
            parts.append((_find(root, n + ' ' + tag), 1, s * 30.0))
    body.rotation_euler.y = math.radians(roll)   # measure how far the fallen pose sinks, so it lands on the ground
    for o, i, a in parts:
        o.rotation_euler[i] = math.radians(a)
    bpy.context.view_layer.update()
    lo = min((o.matrix_world @ Vector(c)).z for o in root.children_recursive if o.type == 'MESH' for c in o.bound_box)
    dz = -min(0.0, lo) / S
    body.rotation_euler.y = 0.0
    for o, i, a in parts:
        o.rotation_euler[i] = 0.0
    bpy.context.view_layer.update()
    _kr(body, 1, ((f0, 0.0), (f0 + 3, -6.0), (fT, roll), (fB1, roll - 3.0), (fB2, roll), (fE, roll)))
    _kl(body, 2, ((f0, 0.0), (fT, dz), (fB1, dz + 0.15), (fB2, dz), (fE, dz)))
    for o, i, a in parts:
        _kr(o, i, ((f0, 0.0), (fT, a), (fE, a)))
    return (f0, fE)
