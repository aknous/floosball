"""Why a deep ball is harder to catch at the same distance from the receiver (2026-10-12, the catch machine). NFL Big
Data Bowl 2021 (2018 season, every player and the ball every tenth of a second), licensed, local reference only.

At the same lateral miss the NFL catches less the further the ball was thrown (BDB 2026, in-line throws: 1-1.5 yd to
his side, 70% at 10-20 yd, 33% at 30-45); the engine barely moves. This takes every open throw (no defender within
OPEN_YARDS of the receiver at the arrival), the target as the offensive player nearest the ball at the arrival, and
asks which candidate carries the depth effect: if catch rate stops depending on depth once a candidate is held fixed,
that candidate is the cause.
  closest -- the nearest the ball came to him over CLOSEST_FRAMES either side of the arrival (2-D)
  depth   -- yards downfield of the line at the arrival; air -- the ball's ground distance from release to arrival
  hang    -- pass_forward to the arrival; fall -- how steeply it comes down, from a drag-free arc over that distance
             and time, atan(g T / 2 / (air / T)): a line drive ~15 deg, a high deep ball 40+
  speed   -- his speed at the arrival; twist -- his shoulder pads against his run (0 = chest down it)
  fromRun -- where the ball comes from, off his run (180 = from straight behind)
Usage: python tools/nfl_reference/bdb_deep_catch.py [weeks]"""
import math, os, statistics as st, sys
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
ARRIVAL_EVENTS = ('pass_arrived', 'pass_outcome_caught', 'pass_outcome_incomplete', 'pass_outcome_interception')
REACH = 3.0
OPEN_YARDS = 3.0
CLOSEST_FRAMES = 3
G = 32.174 / 3.0          # yd/s^2


def unit(deg):
    h = math.radians(deg)
    return math.sin(h), math.cos(h)


def ang(ax, ay, bx, by):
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
            fwd = p[p['event'] == 'pass_forward']['frameId'].min()
            if ev.empty or fwd != fwd:
                continue
            arr = ev[ev['event'] == 'pass_arrived']['frameId'].min()
            arr = int(arr) if arr == arr else int(ev['frameId'].min())
            fwd = int(fwd)
            if arr <= fwd:
                continue
            bl = p[p['team'] == 'football'].drop_duplicates('frameId').set_index('frameId')
            if arr not in bl.index or fwd not in bl.index or (arr - 2) not in bl.index:
                continue
            fr = p[p['frameId'] == arr]
            qb = fr[fr['position'] == 'QB']
            if qb.empty:
                continue
            off = qb['team'].iloc[0]
            bx, by = float(bl.loc[arr]['x']), float(bl.loc[arr]['y'])
            mates = fr[(fr['team'] == off) & (fr['position'] != 'QB')]
            foes = fr[(fr['team'] != off) & (fr['team'] != 'football')]
            if mates.empty or foes.empty:
                continue
            dist = ((mates['x'] - bx) ** 2 + (mates['y'] - by) ** 2) ** 0.5
            if float(dist.min()) > REACH:
                continue
            t = mates.loc[dist.idxmin()]
            if t['o'] != t['o'] or t['dir'] != t['dir']:
                continue
            tx, ty = float(t['x']), float(t['y'])
            sep = float((((foes['x'] - tx) ** 2 + (foes['y'] - ty) ** 2) ** 0.5).min())
            if sep < OPEN_YARDS:
                continue
            me = p[p['nflId'] == t['nflId']].drop_duplicates('frameId').set_index('frameId')
            near = None
            for f in range(arr - CLOSEST_FRAMES, arr + CLOSEST_FRAMES + 1):
                if f in me.index and f in bl.index:
                    d = math.hypot(float(bl.loc[f]['x']) - float(me.loc[f]['x']), float(bl.loc[f]['y']) - float(me.loc[f]['y']))
                    near = d if near is None else min(near, d)
            hang = (arr - fwd) / 10.0
            air = math.hypot(bx - float(bl.loc[fwd]['x']), by - float(bl.loc[fwd]['y']))
            fall = math.degrees(math.atan2(G * hang / 2.0, max(0.1, air / hang)))
            mx, my = unit(float(t['dir']))
            ox, oy = unit(float(t['o']))
            px, py = float(bl.loc[arr - 2]['x']) - bx, float(bl.loc[arr - 2]['y']) - by
            sign = -1.0 if str(t['playDirection']) == 'left' else 1.0
            rows.append(dict(res=pl.passResult, closest=near, depth=(bx - float(pl.absoluteYardlineNumber)) * sign,
                             air=air, hang=hang, fall=fall, speed=float(t['s']), twist=ang(mx, my, ox, oy),
                             fromRun=ang(mx, my, px, py), route=str(t['route'])))
        print('week %d: %d open throws' % (w, len(rows)), flush=True)
    import json
    with open('/Users/andrew/Projects/floosball/data/datasets/derived/deep_catch_2018.jsonl', 'w') as fh:
        for r in rows:
            fh.write(json.dumps(r) + '\n')
    report(rows)
    chestDown(rows)


def chestDown(rows):
    """Inside the over-the-shoulder catch alone, which carries the depth effect: his speed, the ball's fall, its hang."""
    g = [r for r in rows if r['closest'] is not None and r['closest'] < 1.0 and r['twist'] is not None and r['twist'] < 45]
    print('\n  CHEST-DOWN ONLY (within 1.0 yd at the closest), n %d:' % len(g))
    for key, label, bands in (('speed', 'his speed', ((0, 6), (6, 8), (8, 12))),
                              ('fall', 'fall angle (deg)', ((0, 12), (12, 20), (20, 30), (30, 90))),
                              ('hang', 'hang (s)', ((0, 0.8), (0.8, 1.3), (1.3, 2.0), (2.0, 5.0)))):
        print('    %-17s ' % label + '  '.join('%g-%g %s' % (a, c, rate([r for r in g if a <= r[key] < c])) for a, c in bands))
    for a, c in ((0, 6), (6, 8), (8, 12)):
        b = [r for r in g if a <= r['speed'] < c]
        print('    speed %g-%g, by fall: ' % (a, c) + '  '.join('%g-%g %s' % (x, y, rate([r for r in b if x <= r['fall'] < y]))
                                                         for x, y in ((0, 15), (15, 25), (25, 90))))
    for x, y in ((0, 15), (15, 25), (25, 90)):
        b = [r for r in g if x <= r['fall'] < y]
        print('    fall %g-%g, by speed: ' % (x, y) + '  '.join('%g-%g %s' % (a, c, rate([r for r in b if a <= r['speed'] < c]))
                                                          for a, c in ((0, 6), (6, 8), (8, 12))))


def rate(g):
    return '%3.0f%%/%-4d' % (100.0 * sum(r['res'] == 'C' for r in g) / len(g), len(g)) if len(g) >= 15 else '  -/%-4d' % len(g)


DEPTHS = ((0, 10), (10, 20), (20, 30), (30, 60))
CLOSE = ((0.0, 0.5), (0.5, 1.0), (1.0, 1.5))


def depthTable(g, label):
    print('  %s -- caught %% by depth (rows) and closest approach (cols):' % label)
    for lo, hi in DEPTHS:
        b = [r for r in g if lo <= r['depth'] < hi]
        print('    %2d-%-2d yd: ' % (lo, hi) + '  '.join('%.1f-%.1f %s' % (a, c, rate([r for r in b if a <= r['closest'] < c]))
                                                 for a, c in CLOSE))


def report(rows):
    g = [r for r in rows if r['closest'] is not None and r['twist'] is not None]
    print('\nNFL 2018, open throws, %d' % len(g))
    depthTable(g, 'all')
    print('\n  what changes with depth (p50 by depth band):')
    for lo, hi in DEPTHS:
        b = [r for r in g if lo <= r['depth'] < hi]
        print('    %2d-%-2d yd: hang %.2f s, fall %.0f deg, his speed %.1f yd/s, chest-down (twist < 45) %.0f%%, '
              'ball from behind (fromRun > 120) %.0f%%' % (
                  lo, hi, st.median(r['hang'] for r in b), st.median(r['fall'] for r in b), st.median(r['speed'] for r in b),
                  100.0 * sum(r['twist'] < 45 for r in b) / len(b),
                  100.0 * sum((r['fromRun'] or 0) > 120 for r in b) / len(b)))
    print('\n  HOLDING EACH FIXED: does depth still matter? (balls within 1.0 yd at the closest)')
    near = [r for r in g if r['closest'] < 1.0]
    for key, label, bands in (
            ('twist', 'technique', ((0, 45, 'chest down'), (45, 110, 'half turned'), (110, 181, 'turned back'))),
            ('speed', 'his speed', ((0, 5, '<5 yd/s'), (5, 7, '5-7'), (7, 12, '7+'))),
            ('fall', 'fall angle', ((0, 20, '<20 deg'), (20, 30, '20-30'), (30, 40, '30-40'), (40, 90, '40+'))),
            ('hang', 'hang time', ((0, 1.0, '<1 s'), (1.0, 1.5, '1-1.5'), (1.5, 2.0, '1.5-2'), (2.0, 5.0, '2+'))),
            ('fromRun', 'ball comes from', ((0, 90, 'in front/side'), (90, 135, 'behind-side'), (135, 181, 'behind')))):
        print('    %s:' % label)
        for a, c, name in bands:
            b = [r for r in near if r[key] is not None and a <= r[key] < c]
            print('      %-14s ' % name + '  '.join('%d-%d yd %s' % (lo, hi, rate([r for r in b if lo <= r['depth'] < hi]))
                                                 for lo, hi in DEPTHS))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 18)))
