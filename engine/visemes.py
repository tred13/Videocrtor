"""visemes.py - mouth timing for one spoken line, pure data (no bpy): frame -> closed or open mouth.

Two inputs, one output shape:
  cues  [[seconds, shape], ...] from Rhubard Lip Sync (scripts/voices.py --sync writes them into the beat as 'visemes').
        Rhubarb shapes: A = closed/P-B-M, B = slightly open, C = open, D = wide open, E = rounded, F = puckered,
        G = F/V (teeth on lip), H = long 'ee'. Only G/H and A close the drawn mouth; the rest open it.
  no cues -> a timed flap, the old fallback, so a story with no measured line still moves its mouth.
"""
CLOSED = ('A', 'G', 'H')   # Rhubarb shapes whose mouth is closed or nearly closed
FLAP = (3, 4, 4, 5)        # frames per flap when there is no measurement


def frame_of(t, fps):
    """Seconds -> frame, rounded the way the renderer keys (never before 0)."""
    return max(0, int(round(float(t) * fps)))


def schedule(base, start, talk, fps, cues=(), rng_choice=None):
    """Mouth keys for one line: {frame: base or base+'_talk'} plus the frame the mouth returns to base.

    base  the expression the face wears while the line runs ('smile', 'angry', ...), never a '_talk' twin
    start first frame of the line, talk length in seconds (the measured one when voices.py --sync ran)
    cues  Rhubarb pairs; empty -> timed flaps rng_choice(FLAP) frames apart
    """
    out = {}
    end = start + max(1, int(round(float(talk) * fps)))
    if cues:
        last = None
        for t, shape in cues:
            f = start + frame_of(t, fps)   # Rhubarb times are from the start of the line
            if not start < f < end:
                continue
            kind = base if shape in CLOSED else base + '_talk'
            if kind != last:   # neighbouring cues with the same mouth are one key
                out[f] = kind
                last = kind
    else:
        pick = rng_choice or (lambda seq: seq[0])
        f = start + 1
        open_ = False
        while f < end:
            open_ = not open_
            out[f] = base + '_talk' if open_ else base
            f += pick(FLAP)
    out[end] = base
    return out
