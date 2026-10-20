"""Where every throw comes down around its target, NFL against the sim, by how far it travelled (owner, 2026-10-20:
*"yes look at the medium completion rate"*). NFL: the saved rows of `bdb2026_throw_scatter.py` (BDB 2026, 2023 season,
every targeted pass: the landing point against the target at that moment, his in-flight adjustment in it). Sim: the
real-roster dropbacks (`realroster_check.buildPass`), the ball's landing point against the target as it arrives.
Reported by the ball's travel from the passer: the miss (median, p75, p90), how many land 2+ and 3+ yards off him, and
how many are caught -- all throws, and those to a target with no defender within `OPEN_YARDS`.
Usage: python tools/nfl_reference/sim_throw_landing.py N   (FLOOS_REGEN_BASES=1 for the base-drawn league)"""
import json
import logging
import math
import os
import random
import sys
from multiprocessing import Pool

sys.path.insert(0, os.getcwd())
NFL = '/Users/andrew/Projects/floosball/data/datasets/derived/throw_scatter_2023.jsonl'
BANDS = ((0, 10), (10, 15), (15, 20), (20, 30), (30, 45), (45, 99))
OPEN_YARDS = 3.0


def table(label, rows):
    q = lambda v, p: sorted(v)[int(p * (len(v) - 1))] if v else float('nan')
    print(label)
    for lo, hi in BANDS:
        for kind, g in (('all ', [r for r in rows if lo <= r['dist'] < hi]),
                        ('open', [r for r in rows if lo <= r['dist'] < hi and r['sep'] >= OPEN_YARDS])):
            if len(g) < 15:
                continue
            m = [r['miss'] for r in g]
            L = [abs(r['long']) for r in g]
            W = [abs(r['wide']) for r in g]
            print('  %2d-%-2d yd %s n %5d | miss p50 %.2f p75 %.2f p90 %.2f | 2+ yd %4.1f%% 3+ yd %4.1f%% | caught %4.1f%% | |long| p50 %.2f p90 %.2f, |wide| p50 %.2f p90 %.2f' % (
                lo, hi, kind, len(g), q(m, .5), q(m, .75), q(m, .9), 100 * sum(x >= 2 for x in m) / len(m),
                100 * sum(x >= 3 for x in m) / len(m), 100 * sum(r['res'] == 'C' for r in g) / len(g),
                q(L, .5), q(L, .9), q(W, .5), q(W, .9)))


def grid(label, rows):
    """Caught, by how far the ball came down from him and how near his nearest defender was: the catch alone."""
    print(label + ' -- caught, by the miss (rows) and separation (columns), throws travelling 10-30 yd')
    seps = ((0, 1), (1, 2), (2, 3), (3, 99))
    print('             ' + ''.join('  sep %d-%-2s      ' % (a, b if b < 90 else '+') for a, b in seps))
    for mlo, mhi in ((0, 0.75), (0.75, 1.5), (1.5, 2.5), (2.5, 99)):
        cells = []
        for slo, shi in seps:
            g = [r for r in rows if 10 <= r['dist'] < 30 and mlo <= r['miss'] < mhi and slo <= r['sep'] < shi]
            cells.append('%5.1f%% (%4d)  ' % (100 * sum(r['res'] == 'C' for r in g) / len(g), len(g)) if len(g) >= 10 else '      -        ')
        print('  miss %.2f-%-4s ' % (mlo, mhi if mhi < 90 else '+') + ''.join(cells))


def one(i):
    logging.disable(logging.CRITICAL)
    import field_state as FS, initiative as I, realroster_check as RC
    rec = {}
    real = FS.resolveArrival

    def arr(field, rng):
        b = field.ball
        r = field.get(b.to) if b is not None and b.to else None
        if r is not None and 'miss' not in rec:
            ox, oy = b.origin[0], b.origin[1]
            dist = math.hypot(b.at[0] - ox, b.at[1] - oy)
            fx, fy = (b.at[0] - ox) / max(1e-6, dist), (b.at[1] - oy) / max(1e-6, dist)
            dx, dy = b.at[0] - r.x, b.at[1] - r.y
            rec.update(long=dx * fx + dy * fy, wide=abs(-dx * fy + dy * fx))
            rec.update(dist=dist, miss=math.hypot(dx, dy),
                       sep=min(math.hypot(d.x - r.x, d.y - r.y) for d in field.side(FS.DEFENSE)))
        return real(field, rng)
    FS.resolveArrival = arr
    try:
        rng = random.Random(8800001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
    finally:
        FS.resolveArrival = real
    if 'miss' not in rec or o['outcome'] not in ('complete', 'incomplete', 'interception'):
        return None
    rec['res'] = {'complete': 'C', 'incomplete': 'I', 'interception': 'IN'}[o['outcome']]
    return rec


if __name__ == '__main__':
    nfl = [json.loads(l) for l in open(NFL)]
    table('NFL 2023 (BDB 2026)', nfl)
    with Pool(8) as p:
        sim = [r for r in p.map(one, range(int(sys.argv[1])), chunksize=50) if r]
    table('sim', sim)
    grid('NFL', nfl)
    grid('sim', sim)
