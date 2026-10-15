"""Snap report: how much a play's film jumps where it should move (2026-10-15; owner: *"do you think it would be good to
have a second pass through the play after its all computed to smooth over things ... make sure theres no weird
snapping"*; *"yes start with the snap report"*). Before smoothing anything, measure it -- and keep measuring it after,
so a kind of snap that keeps coming back points at the engine rather than being painted over.

Records plays exactly as the Film Room does (`export.record`) and reads the tape frame to frame:
  * PLAYER JUMP -- a player moved further between two frames than his recorded speed on either allows (by more than
    `TOL_YPS`, and at least `MIN_YARDS`). Tagged by what changed at that frame: a block formed or ended, he took or
    lost the ball, went down, got hold of a carrier, or nothing ("free").
  * BALL SNAP -- the ball jumped: from its last frame in the air to the hands that caught it (`catch`), from the
    passer's hands to its first frame in the air (`release`), or between two frames of flight (`flight`).
  * FACING FLIP -- a player at speed whose facing turned more than `FLIP_DEGREES` in one frame.
Usage: python tools/viewer/snap_report.py N [kinds...]   (N plays of each kind; default pass run punt ko fg)"""
import os
import sys
import math
import collections
import logging
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
TOL_YPS = 3.0                    # yd/s past his recorded speed before a move is a jump
MIN_YARDS = 0.3                  # ...and at least this far
BALL_SNAP_YARDS = 1.0            # a ball moving this much more than its flight explains
FLIP_DEGREES = 120.0
FLIP_SPEED = 3.0                 # yd/s: below this a man can turn on the spot
STRIDE = 9                       # values a player takes in a frame (`export.Tape.capture`)
FLAGS = ((1, 'block'), (2, 'wrap'), (4, 'down'), (8, 'shed'), (16, 'ball'), (32, 'slip'))


def _tags(f0, f1):
    """What changed between two flag words."""
    out = []
    for bit, name in FLAGS:
        if (f0 & bit) != (f1 & bit):
            out.append(('+' if f1 & bit else '-') + name)
    return ' '.join(out) or ('in block' if f1 & 1 else 'free')


def _one(args):
    kind, seed = args
    logging.disable(50)
    sys.path.insert(0, HERE)
    sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
    import export as EX
    try:
        tape, _r, _x = EX.record(kind, seed)
    except Exception as e:                                   # a play that cannot be taped is reported, not fatal
        return kind, seed, None, repr(e)
    slots, fr, clk, ball = tape.slots, tape.frames, tape.clock, tape.ball
    events = {}
    for e in tape.events:
        events.setdefault(e.get('t'), []).append(e.get('kind'))
    snaps = []
    for t in range(1, len(fr)):
        dt = max(1e-3, clk[t] - clk[t - 1])
        a, b = fr[t - 1], fr[t]
        for i, s in enumerate(slots):
            o = i * STRIDE
            x0, y0, h0, v0, fl0 = a[o] / 10, a[o + 1] / 10, a[o + 2], a[o + 3] / 10, a[o + 6]
            x1, y1, h1, v1, fl1 = b[o] / 10, b[o + 1] / 10, b[o + 2], b[o + 3] / 10, b[o + 6]
            d = math.hypot(x1 - x0, y1 - y0)
            allowed = (max(v0, v1) + TOL_YPS) * dt
            if d >= MIN_YARDS and d > allowed:
                snaps.append(('player', kind, seed, t, s, round(d - max(v0, v1) * dt, 2), _tags(fl0, fl1)))
            turn = abs((h1 - h0 + 180) % 360 - 180)
            if turn > FLIP_DEGREES and min(v0, v1) > FLIP_SPEED:
                snaps.append(('facing', kind, seed, t, s, round(turn), _tags(fl0, fl1)))
        # the ball
        b0, b1 = ball[t - 1], ball[t]
        def carrierAt(frame):
            for i, s in enumerate(slots):
                if frame[i * STRIDE + 6] & 16:
                    return s, frame[i * STRIDE] / 10, frame[i * STRIDE + 1] / 10
            return None
        prevB = ball[t - 2] if t >= 2 else None
        flyFrame = (math.hypot((b0[0] - prevB[0]) / 10, (b0[1] - prevB[1]) / 10) if (b0 is not None and prevB is not None)
                    else 0.0)                                  # how far the ball moved on its last frame in the air
        if b0 is not None and b1 is None:
            c = carrierAt(b)
            if c is not None:
                gap = math.hypot(c[1] - b0[0] / 10, c[2] - b0[1] / 10) - flyFrame
                if gap > BALL_SNAP_YARDS:
                    snaps.append(('ball', kind, seed, t, c[0], round(gap, 2), 'catch'))
        elif b0 is None and b1 is not None:
            c = carrierAt(a)
            nxt = ball[t + 1] if t + 1 < len(ball) else None
            fly = math.hypot((nxt[0] - b1[0]) / 10, (nxt[1] - b1[1]) / 10) if nxt is not None else 0.0
            if c is not None:
                gap = math.hypot(c[1] - b1[0] / 10, c[2] - b1[1] / 10) - fly
                if gap > BALL_SNAP_YARDS:
                    snaps.append(('ball', kind, seed, t, c[0], round(gap, 2), 'release'))
        elif b0 is not None and b1 is not None:
            d = math.hypot((b1[0] - b0[0]) / 10, (b1[1] - b0[1]) / 10)
            if d > 35.0 * dt + BALL_SNAP_YARDS:                    # faster than any ball flies
                snaps.append(('ball', kind, seed, t, '-', round(d, 2), 'flight'))
    return kind, seed, (len(fr), snaps), None


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    kinds = sys.argv[2:] or ['pass', 'run', 'punt', 'ko', 'fg']
    jobs = [(k, 20261000 + i) for k in kinds for i in range(n)]
    with Pool(4) as p:
        rows = p.map(_one, jobs, chunksize=4)
    allSnaps, frames, failed = [], collections.Counter(), []
    plays = collections.Counter()
    for kind, seed, got, err in rows:
        if got is None:
            failed.append((kind, seed, err))
            continue
        plays[kind] += 1
        frames[kind] += got[0]
        allSnaps += got[1]
    sub = [s for s in allSnaps if s[0] == 'player' and s[6] == 'in block']
    print('in-block jumps by slot:', dict(collections.Counter((s[1], s[4]) for s in sub).most_common(12)))
    print('plays %s, frames %s%s' % (dict(plays), dict(frames), (', %d failed to tape' % len(failed)) if failed else ''))
    for cat in ('player', 'ball', 'facing'):
        sub = [s for s in allSnaps if s[0] == cat]
        print('\n== %s snaps: %d (%.2f a play)' % (cat.upper(), len(sub), len(sub) / max(1, sum(plays.values()))))
        if not sub:
            continue
        byKind = collections.Counter(s[1] for s in sub)
        print('   by play kind (a play):', {k: round(byKind[k] / max(1, plays[k]), 2) for k in plays})
        print('   by what happened:', dict(collections.Counter(s[6] for s in sub).most_common(10)))
        sizes = sorted(s[5] for s in sub)
        q = lambda p: sizes[min(len(sizes) - 1, int(p * len(sizes)))]
        print('   size: p50 %.2f  p90 %.2f  max %.2f  (%s)' % (q(.5), q(.9), sizes[-1], 'degrees' if cat == 'facing' else 'yards'))
        for s in sorted(sub, key=lambda s: -s[5])[:8]:
            print('     worst: %-5s seed %d frame %3d %-5s %6.2f  %s' % s[1:])


if __name__ == '__main__':
    main()
