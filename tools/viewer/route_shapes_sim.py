"""The engine's routes in the NFL's route fingerprint (2026-10-12, route running): where a receiver is and how fast,
at fixed times after the snap (`bdb_route_shapes.track`), each route of the tree run from a wide split with nobody
else but the passer on the field and nobody throwing. Read beside the NFL's wide receivers (split 8+ yd).
Usage: python tools/viewer/route_shapes_sim.py [--reps N]"""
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
SECONDS = 3.2


def runRoute(route, seed, attrs=None):
    import field_state as FS
    logging.disable(logging.CRITICAL)
    f = FS.FieldState(lineOfScrimmage=P.LOS, rng=random.Random(seed), hashY=0.0)
    base = {k: P.RATING for k in P.ATTRS}
    f.addActor('qb', FS.OFFENSE, P.LOS - P.QB_DEPTH, 0.0, dict(base), speed=P.RATING)
    f.addActor('wr1', FS.OFFENSE, P.LOS - 0.5, P.WIDE_Y, dict(base, **(attrs or {})), speed=P.RATING)
    qb, wr = f.get('qb'), f.get('wr1')
    qb.objective = FS.Passer(depth=7.0)
    wr.objective = FS.RunRoute(route=route, stemY=P.WIDE_Y)
    f.ballCarrier = 'qb'
    t, down, inside, speed = [], [], [], []
    nxt = 0.0
    while f.clock < SECONDS + 1e-9:
        if f.clock + 1e-9 >= nxt:
            t.append(round(nxt, 1))
            down.append(wr.x - P.LOS)
            inside.append(P.WIDE_Y - wr.y)              # the ball is at y = 0, he lined up at WIDE_Y
            speed.append(math.hypot(wr.vxs, wr.vys))
            nxt += RS.DT
        f.step()
    return RS.track(np.array(t), np.array(down), np.array(inside), np.array(speed))


def main(reps):
    import pandas as pd
    print('ENGINE routes from a %.0f-yd split, no defenders: depth / inside (yd) @ speed (yd/s) after the snap' % P.WIDE_Y)
    nfl = pd.read_json('/Users/andrew/Projects/floosball/data/datasets/derived/route_shapes_2018.jsonl', lines=True)
    nfl = nfl[(nfl['pos'] == 'WR') & (nfl['split'] >= 8.0)]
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


if __name__ == '__main__':
    main(int(sys.argv[sys.argv.index('--reps') + 1]) if '--reps' in sys.argv else 3)
