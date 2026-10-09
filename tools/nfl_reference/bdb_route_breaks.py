"""How much a receiver slows to make a cut, by how sharp the cut is -- NFL Big Data Bowl 2021 (2018 passing plays,
licensed, local reference only). Every receiver's route is labelled (POST, CORNER, OUT, IN, SLANT, HITCH, ...).

For each route, from the snap to the throw: the BREAK is the moment his travel turns fastest (the heading change over
0.6 s, centred, is largest) once he is 0.5 s into the route. At it: the angle he turned through (net heading change
from 0.5 s before to 0.5 s after), his speed going in (0.5 s before), the slowest he went through it, and his speed
0.5 s after. Read per route and by cut angle -- the second is what a cut skill needs: the speed a man carries into a
cut of a given sharpness.

⚠️ The tracking's speed is smoothed (~0.1-0.2 s), so the true minimum through a hard plant is a little lower than it
reads. Usage: python tools/nfl_reference/bdb_route_breaks.py [weeks, e.g. 1-3]"""
import os, sys
import numpy as np
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
DT = 0.1


def wrap(a):
    return (a + 180.0) % 360.0 - 180.0


def main(weeks):
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['s', 'dir', 'event', 'nflId', 'frameId', 'gameId', 'playId', 'route', 'position'])
        ev = df[df['event'].notna()]
        snap = ev[ev['event'] == 'ball_snap'].groupby(['gameId', 'playId'])['frameId'].min()
        throw = ev[ev['event'].isin(['pass_forward', 'pass_shovel'])].groupby(['gameId', 'playId'])['frameId'].min()
        df = df[df['route'].notna() & df['position'].isin(['WR', 'TE', 'RB'])]
        for (gid, pid, nid), g in df.groupby(['gameId', 'playId', 'nflId'], sort=False):
            k = (gid, pid)
            if k not in snap.index:
                continue
            s0 = snap[k]
            s1 = throw[k] if k in throw.index else s0 + 40
            g = g[(g['frameId'] >= s0) & (g['frameId'] <= s1 + 3)].sort_values('frameId')
            if len(g) < 16:
                continue
            sp = g['s'].to_numpy()
            hd = g['dir'].to_numpy()
            turn = np.abs(wrap(hd[6:] - hd[:-6]))             # heading change over 0.6 s
            lo = 5                                            # at least 0.5 s into the route
            if len(turn) <= lo + 2:
                continue
            j = lo + int(np.argmax(turn[lo:]))
            c = j + 3                                         # centre of that window
            if c - 5 < 0 or c + 5 >= len(sp):
                continue
            ang = abs(wrap(hd[c + 5] - hd[c - 5]))
            rows.append(dict(route=g['route'].iloc[0], angle=ang, vin=sp[c - 5], vmin=sp[c - 5:c + 4].min(),
                             vout=sp[c + 5]))
    r = pd.DataFrame(rows)
    q = lambda v: '%4.1f' % np.median(v)
    print('== by route (medians): angle turned, speed in -> slowest -> out (yd/s), and the slowest as a share of in')
    for route, g in r.groupby('route'):
        if len(g) < 100:
            continue
        print('   %-8s n %5d  angle %4.0f  in %s -> min %s -> out %s   min/in %.2f' % (
            route, len(g), np.median(g['angle']), q(g['vin']), q(g['vmin']), q(g['vout']), np.median(g['vmin'] / g['vin'])))
    print('\n== by cut angle, every route, his speed going in 4+ yd/s: slowest through the cut (median, p25-p75)')
    fast = r[r['vin'] >= 4.0]
    for lo, hi in ((15, 35), (35, 55), (55, 75), (75, 105), (105, 135), (135, 180)):
        g = fast[(fast['angle'] >= lo) & (fast['angle'] < hi)]
        if len(g) < 50:
            continue
        print('   %3d-%3d deg  n %5d  in %s  slowest %s (p25 %.1f, p75 %.1f)  out %s   slowest/in %.2f' % (
            lo, hi, len(g), q(g['vin']), q(g['vmin']), np.quantile(g['vmin'], 0.25), np.quantile(g['vmin'], 0.75),
            q(g['vout']), np.median(g['vmin'] / g['vin'])))


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else '1-3'
    weeks = list(range(int(arg.split('-')[0]), int(arg.split('-')[1]) + 1)) if '-' in arg else [int(arg)]
    main(weeks)
