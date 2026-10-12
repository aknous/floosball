"""What an NFL route looks like (2026-10-12, route running). NFL Big Data Bowl 2021 (2018 passing plays, every
receiver's route labelled), licensed, local reference only.

One reading made the same way on an NFL track and on an engine route (`tools/viewer/route_shapes_sim.py`), in the frame
of the route: DOWNFIELD from where he lined up, and INSIDE (toward the ball's spot at the snap). Time zero is the BALL
MOVING (`ballMoves`, as `bdb_start.py` and the engine's start curves), and the track runs to the throw (or 4 s):
  track    -- where he is and how fast at each of TIMES (`track`): no break to detect, the route's fingerprint
  turnOf   -- where the route turns: the first moment half his speed goes toward the route's own side and stays there
              (a hitch: he stops coming downfield) -- yards from his alignment, the time, his speed into it and 0.5 /
              1.0 / 1.5 s out of it, and the way he runs 0.5-1.0 s after it (0 upfield, +90 inside, -90 the sideline)
  cushion / contact -- the nearest defender as the ball moves, and the closest one comes in the first 1.5 s:
              `freeRelease` keeps the routes nobody pressed, to read beside the engine's drill with no defenders
  top      -- his own top speed over the weeks read (the peak he held 0.3 s, `bdb_top_speed.py`)
  shape    -- the sharpest bend once he is running (the first reading; it mostly finds the release)
Saves every route to `OUT` and prints the fingerprint: every release, free release, and free release for the one
population still running at 3.0 s (the tracking stops at the throw, so a later moment otherwise holds only the routes
not yet thrown to).
Usage: python tools/nfl_reference/bdb_route_shapes.py [weeks, default 1-4]"""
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


TIMES = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5)
BALL_MOVED = 0.15          # yd: the ball has moved (`bdb_start.ballMoves`) -- time zero, as the engine's start curves
CUSHION_FRAMES = 15        # the release: the first 1.5 s after the ball moves


def track(t, down, inside, speed):
    """Where he is and how fast at fixed times after the snap -- the route's fingerprint, with no break to detect."""
    out = {}
    for at in TIMES:
        k = int(round(at / DT))
        if k < len(t) and not (np.isnan(down[k]) or np.isnan(inside[k]) or np.isnan(speed[k])):
            out['d%.1f' % at], out['i%.1f' % at], out['s%.1f' % at] = float(down[k]), float(inside[k]), float(speed[k])
    return out


def ballMoves(ball, snap):
    """The frame the ball first moves, or None. `ball` is {frame: (x, y)} (as `bdb_start.ballMoves`)."""
    base = ball.get(snap - 3) or ball.get(snap - 2) or ball.get(snap - 1) or ball.get(snap)
    if base is None:
        return None
    for f in range(snap - 2, snap + 6):
        p = ball.get(f)
        if p is not None and math.hypot(p[0] - base[0], p[1] - base[1]) >= BALL_MOVED:
            return f
    return None


def main(weeks):
    """Every labelled route from the BALL MOVING to the throw (or 4 s), in the frame of the route, with the coverage
    around his release: `cushion` the nearest defender as the ball moves, `contact` the closest one comes in the first
    1.5 s -- so a free release (nobody pressing him) can be read beside the engine's routes on air."""
    plays = pd.read_csv(os.path.join(D, 'plays.csv'))
    los = {(r.gameId, r.playId): r.absoluteYardlineNumber for r in plays.itertuples()}
    rows, top = [], {}
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['x', 'y', 's', 'event', 'nflId', 'frameId', 'gameId', 'playId', 'route', 'position',
                                  'team', 'playDirection'])
        ev = df[df['event'].notna()]
        snap = ev[ev['event'] == 'ball_snap'].groupby(['gameId', 'playId'])['frameId'].min()
        throw = ev[ev['event'].isin(['pass_forward', 'pass_shovel'])].groupby(['gameId', 'playId'])['frameId'].min()
        balls = {k: dict(zip(g['frameId'].to_numpy(), zip(g['x'].to_numpy(), g['y'].to_numpy())))
                 for k, g in df[df['team'] == 'football'].groupby(['gameId', 'playId'])}
        people = df[df['team'] != 'football']
        held = people.sort_values(['gameId', 'playId', 'nflId', 'frameId']).groupby(
            ['gameId', 'playId', 'nflId'])['s'].transform(lambda v: v.rolling(TOP_SMOOTH).min())
        for nid, m in held.groupby(people['nflId']).max().items():
            if m == m:
                top[int(nid)] = max(top.get(int(nid), 0.0), float(m))
        for (gid, pid), play in people.groupby(['gameId', 'playId'], sort=False):
            k = (gid, pid)
            if k not in snap.index or k not in los or k not in balls:
                continue
            f0 = ballMoves(balls[k], int(snap[k]))
            if f0 is None or f0 not in balls[k]:
                continue
            f1 = int(throw[k]) if k in throw.index else f0 + 40
            recs = play[play['route'].isin(ROUTES) & play['position'].isin(['WR', 'TE', 'RB'])]
            if recs.empty:
                continue
            offTeam = recs['team'].iloc[0]
            defs = play[(play['team'] != offTeam) & (play['frameId'] >= f0) & (play['frameId'] < f0 + CUSHION_FRAMES)]
            dpos = {f: g[['x', 'y']].to_numpy() for f, g in defs.groupby('frameId')}
            by = balls[k][f0][1]
            for nid, g in recs.groupby('nflId', sort=False):
                g = g[(g['frameId'] >= f0) & (g['frameId'] <= max(f1, f0 + 15))].drop_duplicates('frameId')
                g = g.sort_values('frameId')
                if len(g) < 16 or int(g['frameId'].iloc[0]) != f0:
                    continue
                sign = -1.0 if str(g['playDirection'].iloc[0]) == 'left' else 1.0
                x, y, sp = g['x'].to_numpy(), g['y'].to_numpy(), g['s'].to_numpy()
                ins = 1.0 if by >= y[0] else -1.0
                down = (x - float(los[k])) * sign
                inside = (y - y[0]) * ins
                t = (g['frameId'].to_numpy() - f0) * DT
                near = []
                for f, px, py in zip(g['frameId'].to_numpy(), x, y):
                    if f in dpos and len(dpos[f]):
                        near.append(float(np.min(np.hypot(dpos[f][:, 0] - px, dpos[f][:, 1] - py))))
                sh = shape(t, down, inside, sp) or {}
                sh.update(track(t, down - down[0], inside, sp))          # downfield from where he lined up
                sh.update(turnOf(t, down - down[0], inside, sp, g['route'].iloc[0]))
                sh.update(route=g['route'].iloc[0], pos=g['position'].iloc[0], split=abs(y[0] - by), nflId=int(nid),
                          d0=float(down[0]), thrownAt=(f1 - f0) * DT if k in throw.index else None,
                          cushion=near[0] if near else None, contact=min(near) if near else None)
                rows.append(sh)
        print('week %d: %d routes' % (w, len(rows)), flush=True)
    r = pd.DataFrame(rows)
    r['top'] = r['nflId'].map(top)              # his top over every snap read: the peak he held 0.3 s
    r.to_json(OUT, orient='records', lines=True)
    wr = r[(r['pos'] == 'WR') & (r['split'] >= 8.0)]
    trackReport(wr, 'NFL 2018, wide receivers split 8+ yd, every route (each time: those not yet thrown to)')
    trackReport(freeRelease(wr), 'the same, FREE RELEASE (cushion %.0f+ yd, nobody within %.1f yd in the first 1.5 s)'
                % (FREE_CUSHION, FREE_CONTACT))
    trackReport(freeRelease(wr)[lambda d: d['thrownAt'].fillna(9) >= 3.0],
                'free release, ONE population: the ball still in the passer\'s hand at 3.0 s')


OUT = '/Users/andrew/Projects/floosball/data/datasets/derived/route_shapes_2018.jsonl'
TOP_SMOOTH = 3             # frames: a top speed is one he held for 0.3 s (`bdb_top_speed`)
TURN_SHARE = 0.5           # he has broken when half his speed is across (30 degrees off his stem), held...
TURN_HOLD = 3              # ...for this many frames
STOP_SPEED = 1.5           # a hitch has stopped when he is coming downfield slower than this (yd/s)
IN_ROUTES = ('SLANT', 'IN', 'POST', 'CROSS')
OUT_ROUTES = ('OUT', 'CORNER', 'FLAT')


def turnOf(t, run, inside, speed, route):
    """Where the route turns, read off the way he moves rather than the sharpest bend: the first moment (0.5 s+) that
    half his speed goes toward the route's own side and stays there -- inside for a slant, dig, post or cross, outside
    for an out, corner or flat -- or, for a hitch, that he stops coming downfield. `turnT` / `turnRun` (yd downfield from
    his alignment) / `turnSpeed`; `stemSpeed` his fastest before it, `afterAngle` the way he runs 0.5-1.0 s after it,
    `after5` / `after10` / `after15` his speed 0.5 / 1.0 / 1.5 s after it."""
    vd, vi = np.gradient(run, DT), np.gradient(inside, DT)
    lo = int(round(0.5 / DT))
    side = 1.0 if route in IN_ROUTES else -1.0 if route in OUT_ROUTES else 0.0
    k = None
    for j in range(lo, len(t) - TURN_HOLD):
        if side != 0.0:
            ok = all(side * vi[j + h] >= TURN_SHARE * max(speed[j + h], 1.0) for h in range(TURN_HOLD))
        elif route == 'HITCH':
            ok = run[j] >= 2.0 and all(vd[j + h] <= STOP_SPEED for h in range(TURN_HOLD))
        else:
            ok = False
        if ok:
            k = j
            break
    if k is None:
        return {}
    out = dict(turnT=float(t[k]), turnRun=float(run[k]), turnIn=float(inside[k]), turnSpeed=float(speed[k]),
               stemSpeed=float(speed[:k + 1].max()))
    if k + 10 < len(t):
        out['afterAngle'] = float(np.degrees(np.arctan2(inside[k + 10] - inside[k + 5], run[k + 10] - run[k + 5])))
    for h in (5, 10, 15):                        # how fast he runs it 0.5 / 1.0 / 1.5 s after the turn
        if k + h < len(t):
            out['after%d' % h] = float(speed[k + h])
    return out
FREE_CUSHION = 5.0         # yd: off coverage at the snap
FREE_CONTACT = 2.0         # yd: and nobody gets his hands on him through the release


def freeRelease(r):
    return r[(r['cushion'] >= FREE_CUSHION) & (r['contact'] >= FREE_CONTACT)]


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
