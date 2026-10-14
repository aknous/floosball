"""The throw under pressure (2026-10-13, owner: *"give poise a role in the throw under pressure"*). NFL Big Data Bowl 2023
(2021 season, weeks 1-8, the pass-rush set: every player and the ball tracked through the dropback, PFF's hits and
hurries). Licensed, local reference only.

Every pass thrown (C / I / IN): at the release (`pass_forward`) the nearest pass rusher (PFF `Pass Rush`) to the passer
-- his distance, and how fast he is closing -- and whether PFF charged the play a hit or a hurry; then the throw: the
ball's speed off the hand (the ball's tracked speed over the first frames after the release), whether it was caught,
and how far from the nearest receiver it came down (the ball against the nearest offensive player other than the passer
at `pass_arrived` / the outcome).
Usage: python tools/nfl_reference/bdb2023_throw_pressure.py [weeks]"""
import math, os, sys
import numpy as np
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023'
OUT = '/Users/andrew/Projects/floosball/data/datasets/derived/throw_pressure_2021.jsonl'
RELEASE = ('pass_forward', 'autoevent_passforward')
ARRIVE = ('pass_arrived', 'pass_outcome_caught', 'pass_outcome_incomplete', 'pass_outcome_interception')
BALL_FRAMES = (2, 3, 4)          # frames after the release the ball's speed is read over (0.2-0.4 s)
NEAR_BANDS = ((0.0, 1.5), (1.5, 3.0), (3.0, 5.0), (5.0, 99.0))


def main(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'))
    plays = plays[plays['passResult'].isin(['C', 'I', 'IN'])]
    meta = {(r.gameId, r.playId): r for r in plays.itertuples()}
    pff = pd.read_csv(os.path.join(D, 'pffScoutingData.csv'))
    roles = {k: g for k, g in pff.groupby(['gameId', 'playId'])}
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w))
        for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
            m = meta.get((gid, pid))
            r = roles.get((gid, pid))
            if m is None or r is None:
                continue
            row = playRow(p, m, r)
            if row:
                rows.append(row)
        print('week %d: %d throws' % (w, len(rows)), flush=True)
    t = pd.DataFrame(rows)
    t.to_json(OUT, orient='records', lines=True)
    report(t)


def playRow(p, m, r):
    ev = p[p['event'].isin(RELEASE)]
    if ev.empty:
        return None
    f0 = int(ev['frameId'].min())
    passer = r[r['pff_role'] == 'Pass']['nflId'].tolist()
    rushers = r[r['pff_role'] == 'Pass Rush']['nflId'].tolist()
    if not passer:
        return None
    at = p[p['frameId'] == f0]
    q = at[at['nflId'] == passer[0]]
    if q.empty:
        return None
    qx, qy = float(q['x'].iloc[0]), float(q['y'].iloc[0])
    rs = at[at['nflId'].isin(rushers)]
    near, closing = None, None
    if not rs.empty:
        d = np.hypot(rs['x'].to_numpy() - qx, rs['y'].to_numpy() - qy)
        k = int(np.argmin(d))
        near = float(d[k])
        prev = p[(p['frameId'] == f0 - 2) & (p['nflId'] == rs['nflId'].iloc[k])]
        qprev = p[(p['frameId'] == f0 - 2) & (p['nflId'] == passer[0])]
        if not prev.empty and not qprev.empty:
            d0 = math.hypot(float(prev['x'].iloc[0]) - float(qprev['x'].iloc[0]),
                            float(prev['y'].iloc[0]) - float(qprev['y'].iloc[0]))
            closing = (d0 - near) / 0.2
    rush = r[r['pff_role'] == 'Pass Rush']
    row = dict(res=str(m.passResult), near=near, closing=closing, hit=bool((rush['pff_hit'] == 1).any()),
               hurry=bool((rush['pff_hurry'] == 1).any()), dropback=str(m.dropBackType),
               qbSpeed=float(q['s'].iloc[0]))
    ball = p[p['team'] == 'football'].set_index('frameId')
    sp = [float(ball.loc[f0 + k, 's']) for k in BALL_FRAMES if (f0 + k) in ball.index]
    if sp:
        row['ballSpeed'] = float(np.median(sp))
    arr = p[p['event'].isin(ARRIVE) & (p['frameId'] > f0)]
    if not arr.empty and not ball.empty:
        fa = int(arr['frameId'].min())
        if fa in ball.index:
            bx, by = float(ball.loc[fa, 'x']), float(ball.loc[fa, 'y'])
            off = p[(p['frameId'] == fa) & (p['team'] == q['team'].iloc[0]) & (p['nflId'] != passer[0])]
            if not off.empty:
                row['miss'] = float(np.min(np.hypot(off['x'].to_numpy() - bx, off['y'].to_numpy() - by)))
                row['throwLen'] = float(math.hypot(bx - qx, by - qy))
    return row


def _q(s, f='%5.2f'):
    s = s.dropna()
    if len(s) < 20:
        return '   -             '
    return (f + ' ' + f + ' ' + f) % tuple(np.percentile(s, [25, 50, 75]))


def report(t):
    print('\nNFL 2021 (BDB 2023), passes thrown: the throw against the rush at the release')
    print('  %-34s %6s | caught  INT | ball off the hand p25/50/75 | miss p25/50/75' % ('', 'n'))

    def line(lab, g):
        print('  %-34s %6d | %5.1f%% %4.1f%% | %s | %s' % (lab, len(g), 100 * (g['res'] == 'C').mean(),
              100 * (g['res'] == 'IN').mean(), _q(g['ballSpeed'], '%5.1f'), _q(g['miss'])))
    line('all', t)
    line('clean (no hit or hurry charged)', t[~t['hit'] & ~t['hurry']])
    line('hurried', t[t['hurry'] & ~t['hit']])
    line('hit', t[t['hit']])
    for lo, hi in NEAR_BANDS:
        line('nearest rusher %g-%s yd at the release' % (lo, hi if hi < 90 else '+'),
             t[(t['near'] >= lo) & (t['near'] < hi)])
    print('\n  like for like, throws 10-25 yd (hand to landing):')
    mid = t[(t['throwLen'] >= 10) & (t['throwLen'] < 25)]
    for lo, hi in NEAR_BANDS:
        line('  nearest rusher %g-%s yd' % (lo, hi if hi < 90 else '+'), mid[(mid['near'] >= lo) & (mid['near'] < hi)])
    line('  hit', mid[mid['hit']])


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 9)))
