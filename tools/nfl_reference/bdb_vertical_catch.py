"""How NFL receivers catch on vertical routes: running with the head turned (over the shoulder) or with the upper body
turned back to the ball (over the head), and what each costs (2026-10-12, the catch machine). NFL Big Data Bowl 2021
(2018 season, every player and the ball every tenth of a second, the route each receiver ran), licensed, local reference
only.

The target is the offensive player nearest the ball at the arrival (`pass_arrived`, else the first outcome event) --
the 2021 set names no target -- kept only if his route is vertical (VERTICAL_ROUTES) and he is within REACH of it. At
the arrival:
  twist     -- his body orientation (`o`, the shoulder pads) against the way he is moving (`dir`): 0 = chest down his run,
               180 = turned fully back. TWIST_CLASSES split it.
  from      -- where the ball comes from (its last 0.2 s of flight, reversed) against his chest: 0 = coming at his chest,
               180 = coming from directly behind him.
  along     -- the ball against him along his run, + ahead; closest = the nearest the ball came to him over
               CLOSEST_FRAMES either side of the arrival (2-D: height is not tracked).
  speed     -- his speed 0.5 s before the arrival and 0.5 s after.
Open = no defender within OPEN_YARDS of him at the arrival.
Usage: python tools/nfl_reference/bdb_vertical_catch.py [weeks]"""
import math, os, statistics as st, sys
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
ARRIVAL_EVENTS = ('pass_arrived', 'pass_outcome_caught', 'pass_outcome_incomplete', 'pass_outcome_interception')
VERTICAL_ROUTES = ('GO', 'POST', 'CORNER', 'WHEEL')
REACH = 3.0
OPEN_YARDS = 3.0
MOVING = 3.0
CLOSEST_FRAMES = 3
TWIST_CLASSES = ((0.0, 45.0, 'chest down his run (head turned)'), (45.0, 110.0, 'half turned'),
                 (110.0, 180.1, 'turned back to the ball'))


def unit(deg):
    h = math.radians(deg)
    return math.sin(h), math.cos(h)              # tracking angles: clockwise from +y


def angleBetween(ax, ay, bx, by):
    na, nb = math.hypot(ax, ay), math.hypot(bx, by)
    if na < 1e-9 or nb < 1e-9:
        return None
    return math.degrees(math.acos(max(-1.0, min(1.0, (ax * bx + ay * by) / (na * nb)))))


def main(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'))
    plays = plays[plays['passResult'].isin(['C', 'I', 'IN'])]
    info = {(r.gameId, r.playId): r for r in plays.itertuples()}
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['x', 'y', 's', 'o', 'dir', 'event', 'nflId', 'frameId', 'gameId', 'playId', 'team',
                                  'position', 'playDirection', 'route'])
        for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
            pl = info.get((gid, pid))
            if pl is None:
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
            if float(dist.min()) > REACH or str(t['route']) not in VERTICAL_ROUTES:
                continue
            if t['o'] != t['o'] or t['dir'] != t['dir'] or float(t['s']) < MOVING:
                continue
            tx, ty = float(t['x']), float(t['y'])
            mx, my = unit(float(t['dir']))
            ox, oy = unit(float(t['o']))
            twist = angleBetween(mx, my, ox, oy)
            prevB = p[(p['team'] == 'football') & (p['frameId'] == arr - 2)]
            frm = None
            if not prevB.empty:
                fx, fy = float(prevB['x'].iloc[0]) - bx, float(prevB['y'].iloc[0]) - by     # back up the flight
                frm = angleBetween(ox, oy, fx, fy)
            dx, dy = bx - tx, by - ty
            along, across = dx * mx + dy * my, -dx * my + dy * mx
            me = p[p['nflId'] == t['nflId']].drop_duplicates('frameId').set_index('frameId')
            bl = p[p['team'] == 'football'].drop_duplicates('frameId').set_index('frameId')
            near = None
            for f in range(arr - CLOSEST_FRAMES, arr + CLOSEST_FRAMES + 1):
                if f in me.index and f in bl.index:
                    d = math.hypot(float(bl.loc[f]['x']) - float(me.loc[f]['x']), float(bl.loc[f]['y']) - float(me.loc[f]['y']))
                    if near is None or d < near[0]:
                        cx, cy = float(bl.loc[f]['x']) - float(me.loc[f]['x']), float(bl.loc[f]['y']) - float(me.loc[f]['y'])
                        near = (d, cx * mx + cy * my)
            sB = float(me.loc[arr - 5]['s']) if (arr - 5) in me.index else None
            sA = float(me.loc[arr + 5]['s']) if (arr + 5) in me.index else None
            sign = -1.0 if str(t['playDirection']) == 'left' else 1.0
            depth = (bx - float(pl.absoluteYardlineNumber)) * sign
            sep = float((((foes['x'] - tx) ** 2 + (foes['y'] - ty) ** 2) ** 0.5).min())
            rows.append(dict(res=pl.passResult, route=str(t['route']), twist=twist, frm=frm, along=along,
                             across=abs(across), closest=near[0] if near else None, closestAlong=near[1] if near else None,
                             sBefore=sB, sAfter=sA, depth=depth, sep=sep))
        print('week %d: %d throws' % (w, len(rows)), flush=True)
    report(rows)


def rate(g):
    return '%3.0f%%/%-4d' % (100.0 * sum(r['res'] == 'C' for r in g) / len(g), len(g)) if len(g) >= 10 else '  -/%-4d' % len(g)


def report(rows):
    for name, g0 in (('all', rows), ('open', [r for r in rows if r['sep'] >= OPEN_YARDS])):
        print('NFL vertical routes (%s), %d throws within %.0f yd of the receiver at the arrival:' % (name, len(g0), REACH))
        for depthName, lo, hi in (('any depth', -99, 99), ('15+ yd downfield', 15, 99)):
            g1 = [r for r in g0 if lo <= r['depth'] < hi]
            print('  %s (%d):' % (depthName, len(g1)))
            for a, b, label in TWIST_CLASSES:
                g = [r for r in g1 if a <= r['twist'] < b]
                if not g:
                    continue
                lost = [r['sBefore'] - r['sAfter'] for r in g if r['sBefore'] is not None and r['sAfter'] is not None
                        and r['res'] == 'C']
                frm = [r['frm'] for r in g if r['frm'] is not None]
                print('    %-34s %4.0f%% of balls, caught %s | ball comes from p50 %3.0f deg off his chest | '
                      'speed lost over a catch p50 %s'
                      % (label, 100.0 * len(g) / len(g1), rate(g), st.median(frm) if frm else float('nan'),
                         ('%+.1f yd/s' % st.median(lost)) if len(lost) >= 10 else '-'))
                cells = []
                for lo2, hi2 in ((-3.0, -1.0), (-1.0, -0.25), (-0.25, 0.25), (0.25, 1.0), (1.0, 3.0)):
                    cells.append('%+.2g..%+.2g %s' % (lo2, hi2, rate([r for r in g if lo2 <= r['along'] < hi2
                                                                       and r['across'] < 1.0])))
                print('        by where it arrived along his run (within 1 yd across): ' + '  '.join(cells))
                cl = [r for r in g if r['closest'] is not None]
                cells = []
                for lo2, hi2 in ((0.0, 0.5), (0.5, 1.0), (1.0, 1.5), (1.5, 3.0)):
                    cells.append('%.1f-%.1f %s' % (lo2, hi2, rate([r for r in cl if lo2 <= r['closest'] < hi2])))
                print('        by the closest the ball came to him (+/-%d frames): ' % CLOSEST_FRAMES + '  '.join(cells))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 18)))
