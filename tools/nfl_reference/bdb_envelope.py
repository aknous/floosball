"""The body's envelope: how much total acceleration real players reach at each speed, and how close to their own
limit they run -- NFL Big Data Bowl 2021 (2018 passing plays, licensed, local reference only; no linemen).

A fall is rare and the tracking cannot label one (`bdb_falls.py`), but every frame a player did NOT fall in says
what his feet held. So: the change of velocity over 0.2 s (from the tracking's own speed and direction), its total
size and its parts -- along his travel (speeding up / braking) and across it (turning) -- by speed band, at the top
percentiles. That is the friction circle a balance model has to sit on: inside it nothing happens; past it is where a
slip can. Then, per player, his own 99.9th-percentile total acceleration as HIS limit, and the share of his fast
frames spent above 70 / 80 / 90% of it -- how near the edge players actually work, which is what a "how hard to
push" skill would choose.

⚠️ THE TRACKING'S SPEED IS SMOOTHED, so absolute accelerations read low (a hard plant is spread over frames); compare
shapes and shares, not levels, with the engine's grip.

Usage: python tools/nfl_reference/bdb_envelope.py [weeks, e.g. 1-3]"""
import os, sys
import numpy as np
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
DT = 0.1
GROUPS = {'DB': ('CB', 'S', 'FS', 'SS', 'DB'), 'LB': ('ILB', 'OLB', 'MLB', 'LB'), 'WR/TE/RB': ('WR', 'TE', 'RB', 'HB', 'FB')}


def load(weeks):
    out = []
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['s', 'dir', 'event', 'nflId', 'position', 'frameId', 'gameId', 'playId'])
        df = df[df['nflId'].notna()]
        snap = df[df['event'] == 'ball_snap'].groupby(['gameId', 'playId'])['frameId'].min().rename('snapFrame')
        df = df.join(snap, on=['gameId', 'playId'])
        out.append(df[df['frameId'] >= df['snapFrame']])
    df = pd.concat(out).sort_values(['gameId', 'playId', 'nflId', 'frameId']).reset_index(drop=True)
    key = (df['gameId'].astype(np.int64) * 10000 + df['playId'].astype(np.int64)) * 100000 + df['nflId'].astype(np.int64)
    ok = (key.shift(-1) == key) & (key.shift(1) == key) & (df['frameId'].shift(-1) - df['frameId'].shift(1) == 2)
    r = np.radians(df['dir'])
    vx, vy = df['s'] * np.sin(r), df['s'] * np.cos(r)
    ax = (vx.shift(-1) - vx.shift(1)) / (2 * DT)
    ay = (vy.shift(-1) - vy.shift(1)) / (2 * DT)
    sp = df['s'].replace(0, np.nan)
    along = (ax * vx + ay * vy) / sp
    across = np.abs(-ax * vy + ay * vx) / sp
    return pd.DataFrame(dict(ok=ok, nflId=df['nflId'], position=df['position'], s=df['s'], key=key,
                             frame=df['frameId'], total=np.hypot(ax, ay), along=along, across=across))[ok]


def main(weeks):
    df = load(weeks)
    for gname, poss in GROUPS.items():
        g = df[df['position'].isin(poss)]
        print('\n######## %s  (%d players, %d frames)' % (gname, g['nflId'].nunique(), len(g)))
        print('   speed band | total accel p99 / p99.9 | speed-up p99.9 | braking p99.9 | turning p99.9   (yd/s^2)')
        for lo, hi in ((0, 2), (2, 4), (4, 6), (6, 8), (8, 99)):
            b = g[(g['s'] >= lo) & (g['s'] < hi)]
            if len(b) < 500:
                continue
            up, br = b['along'][b['along'] > 0], -b['along'][b['along'] < 0]
            print('   %-10s |  %5.1f / %5.1f          |  %5.1f         |  %5.1f        |  %5.1f      (n %d)' % (
                '%d-%s' % (lo, hi if hi < 99 else '+'), b['total'].quantile(0.99), b['total'].quantile(0.999),
                up.quantile(0.999), br.quantile(0.999), b['across'].quantile(0.999), len(b)))
        # how near his own edge he works
        lim = g.groupby('nflId')['total'].quantile(0.999).rename('lim')
        gg = g.join(lim, on='nflId')
        gg = gg[(gg['s'] >= 3.0) & (gg['lim'] > 3.0)]
        share = gg['total'] / gg['lim']
        print('   his own limit (p99.9 of his total accel): median %.1f, p10 %.1f, p90 %.1f yd/s^2 across players'
              % (lim.median(), lim.quantile(0.1), lim.quantile(0.9)))
        print('   fast frames (3+ yd/s) spent above 70%% / 80%% / 90%% of his own limit: %.2f%% / %.2f%% / %.2f%%' % (
            100 * (share > 0.7).mean(), 100 * (share > 0.8).mean(), 100 * (share > 0.9).mean()))
        per = gg.assign(hot=share > 0.8).groupby('nflId')['hot'].mean()
        print('   ...per player, share above 80%%: p10 %.2f%%  p50 %.2f%%  p90 %.2f%%  (how much players differ)' % (
            100 * per.quantile(0.1), 100 * per.quantile(0.5), 100 * per.quantile(0.9)))
        # how LONG he stays there: unbroken runs of frames above a share of his own limit (any speed), per play
        g2 = g.join(lim, on='nflId')
        g2 = g2[g2['lim'] > 3.0]
        for thr in (0.7, 0.85):
            hot = (g2['total'] / g2['lim'] > thr).to_numpy()
            k = g2['key'].to_numpy()
            fr = g2['frame'].to_numpy()
            runs, n = [], 0
            for j in range(len(hot)):
                cont = j > 0 and k[j] == k[j - 1] and fr[j] == fr[j - 1] + 1
                if hot[j] and cont and n:
                    n += 1
                elif hot[j]:
                    if n:
                        runs.append(n)
                    n = 1
                else:
                    if n:
                        runs.append(n)
                    n = 0
            if n:
                runs.append(n)
            r = np.asarray(runs) * DT
            print('   unbroken time above %d%% of his own limit: p50 %.1f  p90 %.1f  p99 %.1f  max %.1f s  (%d spells)' % (
                round(100 * thr), np.quantile(r, 0.5), np.quantile(r, 0.9), np.quantile(r, 0.99), r.max(), len(r)))


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else '1-3'
    weeks = list(range(int(arg.split('-')[0]), int(arg.split('-')[1]) + 1)) if '-' in arg else [int(arg)]
    main(weeks)
