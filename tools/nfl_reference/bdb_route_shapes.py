"""What an NFL route looks like (2026-10-12, route running). NFL Big Data Bowl 2021 (2018 passing plays, every
receiver's route labelled), licensed, local reference only.

One measure (`shape`) read the same way on an NFL track and on an engine route (`tools/viewer/route_shapes_sim.py`), in
the frame of the route: DOWNFIELD past the line, and INSIDE (toward the ball's spot at the snap). From the snap to the
throw (NFL; the engine's route runs to ROUTE_SECONDS):
  break    -- the moment his travel turns fastest (heading change over 0.6 s) once he is 0.5 s into it: the time after
              the snap, the depth past the line, how far he turned (0.5 s either side)
  speeds   -- going in (0.5 s before), the slowest through it, coming out (0.5 s after); his fastest before it
  after    -- the way he runs 0.5-1.0 s after the break, as an angle: 0 = straight upfield, +90 = straight inside,
              -90 = to the sideline, +-180 = back toward the line
  at 2 / 3 s -- where he is: depth past the line, and how far inside (+) or outside (-) of where he lined up
Usage: python tools/nfl_reference/bdb_route_shapes.py [weeks]"""
import math, os, sys
import numpy as np
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
DT = 0.1
BREAK_MIN_SPEED = 3.5      # yd/s at both ends of the window before his heading counts
BREAK_EARLIEST = 0.8       # s after the snap: the release is not the break
ROUTES = ('SLANT', 'FLAT', 'OUT', 'HITCH', 'IN', 'CROSS', 'ANGLE', 'CORNER', 'POST', 'GO', 'WHEEL')


def wrap(a):
    return (a + 180.0) % 360.0 - 180.0


def shape(t, down, inside, speed):
    """The route's shape from arrays sampled every DT from the snap: time, depth past the line, inside of where he
    lined up, speed. Headings come from the path itself, so both sides are read alike."""
    n = len(t)
    if n < 16:
        return None
    if np.isnan(down).any() or np.isnan(inside).any() or np.isnan(speed).any():
        return None
    vd, vi = np.gradient(down, DT), np.gradient(inside, DT)
    hd = np.degrees(np.arctan2(vi, vd))                  # 0 upfield, +90 inside
    turn = np.abs(wrap(hd[6:] - hd[:-6]))
    # a heading is only a heading once he is running: off the line it is noise (BREAK_MIN_SPEED at both ends)
    moving = (speed[6:] >= BREAK_MIN_SPEED) & (speed[:-6] >= BREAK_MIN_SPEED)
    turn = np.where(moving, turn, 0.0)
    lo = int(round(BREAK_EARLIEST / DT))
    if len(turn) <= lo + 2 or turn[lo:].max() <= 0.0:
        return None
    j = lo + int(np.argmax(turn[lo:]))
    c = j + 3
    if c - 5 < 0 or c + 10 >= n:
        return None
    out = dict(breakT=t[c], breakDepth=down[c], turn=abs(wrap(hd[c + 5] - hd[c - 5])), vin=speed[c - 5],
               vmin=speed[c - 5:c + 4].min(), vout=speed[c + 5], vtop=speed[:c].max(),
               after=float(np.degrees(np.arctan2(inside[c + 10] - inside[c + 5], down[c + 10] - down[c + 5]))))
    return out


TIMES = (1.0, 1.5, 2.0, 2.5, 3.0)


def track(t, down, inside, speed):
    """Where he is and how fast at fixed times after the snap -- the route's fingerprint, with no break to detect."""
    out = {}
    for at in TIMES:
        k = int(round(at / DT))
        if k < len(t) and not (np.isnan(down[k]) or np.isnan(inside[k]) or np.isnan(speed[k])):
            out['d%.1f' % at], out['i%.1f' % at], out['s%.1f' % at] = float(down[k]), float(inside[k]), float(speed[k])
    return out


def main(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'))
    los = {(r.gameId, r.playId): r.absoluteYardlineNumber for r in plays.itertuples()}
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['x', 'y', 's', 'event', 'nflId', 'frameId', 'gameId', 'playId', 'route', 'position',
                                  'team', 'playDirection'])
        ev = df[df['event'].notna()]
        snap = ev[ev['event'] == 'ball_snap'].groupby(['gameId', 'playId'])['frameId'].min()
        throw = ev[ev['event'].isin(['pass_forward', 'pass_shovel'])].groupby(['gameId', 'playId'])['frameId'].min()
        ball = df[df['team'] == 'football'].set_index(['gameId', 'playId', 'frameId'])['y']
        rec = df[df['route'].isin(ROUTES) & df['position'].isin(['WR', 'TE', 'RB'])]
        for (gid, pid, nid), g in rec.groupby(['gameId', 'playId', 'nflId'], sort=False):
            k = (gid, pid)
            if k not in snap.index or k not in los:
                continue
            s0 = int(snap[k])
            s1 = int(throw[k]) if k in throw.index else s0 + 40
            g = g[(g['frameId'] >= s0) & (g['frameId'] <= s1)].drop_duplicates('frameId').sort_values('frameId')
            if len(g) < 16 or (gid, pid, s0) not in ball.index:
                continue
            sign = -1.0 if str(g['playDirection'].iloc[0]) == 'left' else 1.0
            x, y = g['x'].to_numpy(), g['y'].to_numpy()
            by = float(ball.loc[(gid, pid, s0)])
            ins = 1.0 if by >= y[0] else -1.0
            down = (x - float(los[k])) * sign
            inside = (y - y[0]) * ins
            t = (g['frameId'].to_numpy() - s0) * DT
            sh = shape(t, down, inside, g['s'].to_numpy()) or {}
            sh.update(track(t, down, inside, g['s'].to_numpy()))
            sh.update(route=g['route'].iloc[0], pos=g['position'].iloc[0], split=abs(y[0] - by))
            rows.append(sh)
        print('week %d: %d routes' % (w, len(rows)), flush=True)
    r = pd.DataFrame(rows)
    r.to_json('/Users/andrew/Projects/floosball/data/datasets/derived/route_shapes_2018.jsonl', orient='records', lines=True)
    trackReport(r[(r['pos'] == 'WR') & (r['split'] >= 8.0)], 'NFL 2018, wide receivers split 8+ yd')


def trackReport(r, label):
    """Per route: depth / inside (yd) and speed (yd/s) at each of TIMES, medians, and how many are still running."""
    print('\n%s -- where he is at each moment after the snap: depth past the line / inside of where he lined up '
          '(yd) @ speed (yd/s), medians' % label)
    print('  %-12s %5s | ' % ('route', 'n') + ' | '.join('%-17s' % ('%.1f s' % at) for at in TIMES))
    for route, g in sorted(r.groupby('route'), key=lambda kv: kv[0]):
        if len(g) < 20:
            continue
        cells = []
        for at in TIMES:
            k = 'd%.1f' % at
            h = g.dropna(subset=[k]) if k in g else g.iloc[0:0]
            cells.append('%5.1f %+5.1f @%4.1f' % (h[k].median(), h['i%.1f' % at].median(), h['s%.1f' % at].median())
                         if len(h) >= 10 else '%-17s' % '-')
        print('  %-12s %5d | ' % (route, len(g)) + ' | '.join(cells))


def report(r, label):
    m = lambda v: '%5.1f' % np.nanmedian(v) if len(v) else '    -'
    r = r.dropna(subset=['breakDepth', 'after'])
    print('\n%s -- route shapes, medians (p10-p90 for the break depth and the way he runs after it)' % label)
    print('  %-12s %5s | %-5s %-14s %-5s | %-17s | %-15s | %-11s | %-11s' % (
        'route', 'n', 'brk s', 'depth p10-p90', 'turn', 'in > slowest > out', 'after p10/50/90', 'at 2 s d/i', 'at 3 s d/i'))
    for route, g in sorted(r.groupby('route'), key=lambda kv: kv[0]):
        if len(g) < 20:
            continue
        a = g['after'].to_numpy()
        print('  %-12s %5d | %s %5.1f %5.1f %5.1f %s | %s %s %s | %+4.0f %+4.0f %+4.0f | %s %s | %s %s' % (
            route, len(g), m(g['breakT']), np.percentile(g['breakDepth'], 10), np.median(g['breakDepth']),
            np.percentile(g['breakDepth'], 90), m(g['turn']), m(g['vin']), m(g['vmin']), m(g['vout']),
            np.percentile(a, 10), np.median(a), np.percentile(a, 90),
            m(g['d2'].dropna()) if 'd2' in g else '-', m(g['i2'].dropna()) if 'i2' in g else '-',
            m(g['d3'].dropna()) if 'd3' in g else '-', m(g['i3'].dropna()) if 'i3' in g else '-'))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or [1, 2, 3, 4])
