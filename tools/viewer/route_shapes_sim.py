"""The engine's routes in the NFL's route fingerprint (2026-10-12, route running): where a receiver is and how fast,
at fixed times after the ball moves (`bdb_route_shapes.track`), and where each route turns (`turnOf`), each route of
the tree run from a wide split with nobody else but the passer on the field and nobody throwing. Read beside the NFL's
wide receivers (split 8+ yd) with a free release, as the drill has no defenders.
Usage: python tools/viewer/route_shapes_sim.py [--reps N] [--all: every NFL release, pressed or not]"""
import json, logging, math, os, random, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'nfl_reference'))
import pass_drills as P
import bdb_route_shapes as RS

# the engine's routes beside the NFL label each is filed under
PAIRS = (('SLANT', ('slant',)), ('CROSS', ('shallowCross', 'drag')), ('IN', ('dig',)),
         ('OUT', ('quickOut', 'squareOut')), ('HITCH', ('hitch', 'curl', 'stick', 'comeback')),
         ('CORNER', ('corner',)), ('POST', ('post',)), ('GO', ('go', 'seam')), ('FLAT', ('flat',)))
SECONDS = 4.2
ALIGN_BACK = 0.5               # he lines up this far off the ball


def runRoute(route, seed, attrs=None):
    import field_state as FS
    logging.disable(logging.CRITICAL)
    f = FS.FieldState(lineOfScrimmage=P.LOS, rng=random.Random(seed), hashY=0.0)
    base = {k: P.RATING for k in P.ATTRS}
    f.addActor('qb', FS.OFFENSE, P.LOS - P.QB_DEPTH, 0.0, dict(base), speed=P.RATING)
    f.addActor('wr1', FS.OFFENSE, P.LOS - ALIGN_BACK, P.WIDE_Y, dict(base, **(attrs or {})), speed=P.RATING)
    qb, wr = f.get('qb'), f.get('wr1')
    qb.objective = FS.Passer(depth=7.0)
    wr.objective = FS.RunRoute(route=route, stemY=P.WIDE_Y)
    f.ballCarrier = 'qb'
    t, down, inside, speed = [], [], [], []
    nxt = 0.0
    while f.clock < SECONDS + 1e-9:
        if f.clock + 1e-9 >= nxt:
            t.append(round(nxt, 1))
            down.append(wr.x - (P.LOS - ALIGN_BACK))     # downfield from where he lined up, as the NFL's
            inside.append(P.WIDE_Y - wr.y)              # the ball is at y = 0, he lined up at WIDE_Y
            speed.append(math.hypot(wr.vxs, wr.vys))
            nxt += RS.DT
        f.step()
    out = RS.track(np.array(t), np.array(down), np.array(inside), np.array(speed))
    label = TURN_AS.get(route)
    if label is not None:
        out.update(RS.turnOf(np.array(t), np.array(down), np.array(inside), np.array(speed), label[0]))
    return out


# the engine's route beside the NFL group whose turn it is read against: (label, band of turn depth from alignment)
TURN_AS = {'slant': ('SLANT', 0, 99), 'quickOut': ('OUT', 0, 8), 'squareOut': ('OUT', 8, 99), 'dig': ('IN', 8, 99),
           'stick': ('HITCH', 0, 8), 'hitch': ('HITCH', 0, 8), 'curl': ('HITCH', 8, 99), 'comeback': ('HITCH', 8, 99),
           'post': ('POST', 8, 99), 'corner': ('CORNER', 8, 99), 'shallowCross': ('CROSS', 0, 99),
           'drag': ('CROSS', 0, 99), 'flat': ('FLAT', 0, 99)}


def turnReport(nfl, reps):
    """Where each route turns (`bdb_route_shapes.turnOf`), the NFL's median beside the engine's: yards downfield from his
    alignment and the time, his speed into it and 0.5 / 1.0 s out of it, and the way he runs after it."""
    print('\nWHERE THE ROUTE TURNS -- yd from alignment @ s | stem top > at turn > +0.5 s > +1.0 s (yd/s) | after (deg)')
    for rt, (label, lo, hi) in TURN_AS.items():
        g = nfl[(nfl['route'] == label)].dropna(subset=['turnRun'])
        g = g[(g['turnRun'] >= lo) & (g['turnRun'] < hi)]
        rows = [r for r in (runRoute(rt, 100 + k) for k in range(reps)) if 'turnRun' in r]
        def line(name, get, n):
            print('  %-24s n %4d | %5.1f @ %4.2f | %4.1f > %4.1f > %4.1f > %4.1f | %+4.0f' % (
                name, n, get('turnRun'), get('turnT'), get('stemSpeed'), get('turnSpeed'), get('after5'), get('after10'),
                get('afterAngle')))
        line('NFL %s %d-%d' % (label, lo, hi), lambda c: g[c].median(), len(g))
        if rows:
            line('  ' + rt, lambda c: float(np.median([r.get(c, np.nan) for r in rows])), len(rows))
        else:
            print('    %-22s (no turn read)' % rt)


def main(reps, everyRelease=False):
    import pandas as pd
    print('ENGINE routes from a %.0f-yd split, no defenders, beside NFL wide receivers (split 8+ yd%s): downfield from '
          'where he lined up / inside (yd) @ speed (yd/s), from the ball moving' % (
              P.WIDE_Y, '' if everyRelease else ', FREE RELEASE'))
    nfl = pd.read_json(RS.OUT, lines=True)
    nfl = nfl[(nfl['pos'] == 'WR') & (nfl['split'] >= 8.0)]
    if not everyRelease:
        nfl = RS.freeRelease(nfl)
    print('  %-14s | ' % 'route' + ' | '.join('%-17s' % ('%.1f s' % at) for at in RS.TIMES))
    for label, routes in PAIRS:
        g = nfl[nfl['route'] == label]
        cells = []
        for at in RS.TIMES:
            k = 'd%.1f' % at
            h = g.dropna(subset=[k])
            cells.append('%5.1f %+5.1f @%4.1f' % (h[k].median(), h['i%.1f' % at].median(), h['s%.1f' % at].median())
                         if len(h) >= 10 else '%-17s' % '-')
        print('  %-14s | ' % ('NFL ' + label) + ' | '.join(cells))
        for rt in routes:
            rows = [runRoute(rt, 100 + k) for k in range(reps)]
            cells = []
            for at in RS.TIMES:
                k = 'd%.1f' % at
                v = [r for r in rows if k in r]
                cells.append('%5.1f %+5.1f @%4.1f' % (np.median([r[k] for r in v]), np.median([r['i%.1f' % at] for r in v]),
                                                      np.median([r['s%.1f' % at] for r in v])) if v else '%-17s' % '-')
            print('  %-14s | ' % ('  ' + rt) + ' | '.join(cells))
    turnReport(nfl, reps)


if __name__ == '__main__':
    main(int(sys.argv[sys.argv.index('--reps') + 1]) if '--reps' in sys.argv else 3, everyRelease='--all' in sys.argv)
