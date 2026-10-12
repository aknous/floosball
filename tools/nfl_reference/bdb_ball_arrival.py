"""Where the ball arrives along the receiver's run, and how often it is caught there (2026-10-11, the drops on air). NFL
Big Data Bowl 2021 (2018 passing: the ball tracked to its arrival), licensed, local reference only; the sim side is the
pitch-and-catch drill (`tools/viewer/pass_drills.py`).

At the arrival (the `pass_arrived` event, else the first catch / incompletion / interception event) the target is the
offensive player nearest the ball (no target column); the ball's offset from him is split ALONG his run (+ ahead of him)
and ACROSS it, with his heading read twice: at the arrival, and HEADING_LEAD frames before it (before he has adjusted to
the ball). Reported for receivers moving over MOVING yd/s: where balls arrive, and -- for throws with no defender near
him (OPEN_YARDS) and the ball within REACH of him -- how often they are caught at each spot.
Usage: python tools/nfl_reference/bdb_ball_arrival.py [weeks]"""
import math, os, statistics as st, sys
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
ARRIVAL_EVENTS = ('pass_arrived', 'pass_outcome_caught', 'pass_outcome_incomplete', 'pass_outcome_interception')
HEADING_LEAD = 5           # frames (0.5 s) before the arrival: his line before he adjusted to the ball
MOVING = 3.0
OPEN_YARDS = 3.0
REACH = 2.0
BINS = ((-9.0, -1.0), (-1.0, -0.5), (-0.5, -0.25), (-0.25, 0.25), (0.25, 0.5), (0.5, 9.0))


def offsets(bx, by, tx, ty, deg):
    h = math.radians(deg)
    ex, ey = math.sin(h), math.cos(h)            # tracking `dir`: clockwise from +y
    dx, dy = bx - tx, by - ty
    return dx * ex + dy * ey, -dx * ey + dy * ex


def main(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'))
    plays = plays[plays['passResult'].isin(['C', 'I', 'IN'])]
    result = {(r.gameId, r.playId): r.passResult for r in plays.itertuples()}
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['x', 'y', 's', 'dir', 'event', 'nflId', 'frameId', 'gameId', 'playId', 'team',
                                  'position'])
        for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
            res = result.get((gid, pid))
            if res is None:
                continue
            ev = p[p['event'].isin(ARRIVAL_EVENTS)]
            if ev.empty:
                continue
            arr = ev[ev['event'] == 'pass_arrived']['frameId'].min()
            arr = int(arr) if arr == arr else int(ev['frameId'].min())
            fr = p[p['frameId'] == arr]
            ball = fr[fr['team'] == 'football']
            qb = fr[fr['position'] == 'QB']
            if ball.empty or qb.empty:
                continue
            off = qb['team'].iloc[0]
            bx, by = float(ball['x'].iloc[0]), float(ball['y'].iloc[0])
            mates = fr[(fr['team'] == off) & (fr['position'] != 'QB')]
            foes = fr[(fr['team'] != off) & (fr['team'] != 'football')]
            if mates.empty or foes.empty:
                continue
            dist = ((mates['x'] - bx) ** 2 + (mates['y'] - by) ** 2) ** 0.5
            t = mates.loc[dist.idxmin()]
            tx, ty = float(t['x']), float(t['y'])
            sep = float((((foes['x'] - tx) ** 2 + (foes['y'] - ty) ** 2) ** 0.5).min())
            dR = float(dist.min())
            if t['dir'] != t['dir']:
                continue
            along, across = offsets(bx, by, tx, ty, float(t['dir']))
            before = p[(p['nflId'] == t['nflId']) & (p['frameId'] == arr - HEADING_LEAD)]
            alongB = None
            if not before.empty and before['dir'].iloc[0] == before['dir'].iloc[0] and float(before['s'].iloc[0]) > MOVING:
                alongB, _ = offsets(bx, by, tx, ty, float(before['dir'].iloc[0]))
            rows.append(dict(res=res, sep=sep, dR=dR, speed=float(t['s']), along=along, across=across, alongB=alongB))
        print('week %d: %d throws' % (w, len(rows)), flush=True)
    report(rows)


def report(rows):
    mv = [r for r in rows if r['speed'] > MOVING]
    print('NFL, %d throws, %d to a receiver moving over %.0f yd/s at the arrival' % (len(rows), len(mv), MOVING))
    for key, label in (('along', 'his heading at the arrival'), ('alongB', 'his heading %.1f s before it' % (HEADING_LEAD / 10.0))):
        g = [r for r in mv if r.get(key) is not None]
        print('  where the ball arrived along his run, by %s (n %d): p25/50/75 %+.2f %+.2f %+.2f yd'
              % (label, len(g), *st.quantiles([r[key] for r in g], n=4)))
        op = [r for r in g if r['sep'] >= OPEN_YARDS and r['dR'] <= REACH]
        for lo, hi in BINS:
            b = [r for r in g if lo <= r[key] < hi]
            o = [r for r in op if lo <= r[key] < hi]
            if b:
                print('    %5.2f to %5.2f: %5d balls (%3.0f%%) | open, within %.0f yd of him: n %4d, caught %s'
                      % (lo, hi, len(b), 100.0 * len(b) / len(g), REACH, len(o),
                         ('%3.0f%%' % (100.0 * sum(r['res'] == 'C' for r in o) / len(o))) if len(o) >= 10 else '  - '))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or [1, 2, 3, 4])
