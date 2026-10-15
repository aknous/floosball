"""Punts by where they are kicked from, NFL against the sim (2026-10-15, punter placement; owner: *"ok lets continue with
punter placement"*). NFL 2018-20 regular season; sim: the real-roster punt harness. Zones by the kicking team's own yard
line. Usage: python tools/nfl_reference/punt_zones.py N   (run from the repo root)"""
import os
import sys
import random
import logging
from multiprocessing import Pool

D = '/Users/andrew/Projects/floosball/data/datasets/pbp'
ZONES = ((10, 25), (25, 35), (35, 45), (45, 56))
KINDS = ('returned', 'fair', 'downed', 'oob', 'touchback', 'blocked')


def zone(own):
    return next((z for z in ZONES if z[0] <= own < z[1]), None)


def nfl():
    import pandas as pd
    cols = ['season_type', 'punt_attempt', 'yardline_100', 'kick_distance', 'punt_blocked', 'punt_fair_catch', 'touchback',
            'punt_downed', 'punt_out_of_bounds', 'punt_inside_twenty', 'punt_returner_player_id', 'desc']
    t = pd.concat([pd.read_csv(os.path.join(D, 'play_by_play_%d.csv.gz' % y), usecols=cols, low_memory=False)
                   for y in (2018, 2019, 2020)])
    t = t[(t['season_type'] == 'REG') & (t['punt_attempt'] == 1) & ~t['desc'].str.contains('No Play', na=False)]
    rows = []
    for r in t.itertuples():
        own = 100 - r.yardline_100
        k = ('blocked' if r.punt_blocked == 1 else 'touchback' if r.touchback == 1 else 'oob' if r.punt_out_of_bounds == 1
             else 'downed' if r.punt_downed == 1 else 'fair' if r.punt_fair_catch == 1 else 'returned')
        rows.append((own, k, r.punt_inside_twenty == 1, r.kick_distance))
    return rows


def _one(i):
    logging.disable(50)
    import punt as PU
    rng = random.Random(9 * 1000003 + i)
    k, r, los, hy = PU.harnessPunt(rng)
    o = PU.resolvePunt(k, r, rng, los=los, hashY=hy, fake=None)
    oc = str(o.get('outcome'))
    kind = ('blocked' if oc.startswith('blocked') else 'touchback' if 'touchback' in oc else 'oob' if 'out of bounds' in oc
            else 'downed' if oc.startswith('downed') else 'fair' if oc.startswith('fair') else 'returned')
    spot = o.get('spotReal')
    in20 = spot is not None and spot >= 80 and kind not in ('touchback', 'blocked')
    return los, kind, in20, o.get('gross'), o.get('puntType')


def table(rows, label):
    print(label)
    print('  %-9s %5s  %s  in20  gross' % ('own yd', 'n', '  '.join('%8s' % k for k in KINDS)))
    for z in ZONES:
        g = [r for r in rows if zone(r[0]) == z]
        if not g:
            continue
        pct = lambda f: 100.0 * sum(1 for r in g if f(r)) / len(g)
        gross = [r[3] for r in g if r[3] == r[3] and r[3] is not None and r[1] != 'blocked']
        print('  %2d-%-6d %5d  %s  %4.1f  %4.1f' % (z[0], z[1] - 1, len(g), '  '.join('%7.1f%%' % pct(lambda r, k=k: r[1] == k)
                                                                              for k in KINDS),
                                                 pct(lambda r: r[2]), sum(gross) / max(1, len(gross))))


if __name__ == '__main__':
    sys.path.insert(0, '.')
    table(nfl(), 'NFL 2018-20')
    with Pool(4) as p:
        sim = p.map(_one, range(int(sys.argv[1]) if len(sys.argv) > 1 else 2000), chunksize=20)
    table(sim, 'sim')
    import collections
    for z in ZONES:
        print('  sim punt types from own %d-%d:' % (z[0], z[1] - 1),
              dict(collections.Counter(r[4] for r in sim if zone(r[0]) == z).most_common()))
