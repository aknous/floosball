"""How much room a receiver has when he catches it, by how far it was thrown -- NFL Big Data Bowl 2021 (2018 season,
licensed, local reference only). Owner, 2026-10-18, the breakaways: the sim's catches 10+ air yards gain 9-13 YAC
against the NFL's 3-5.

At `pass_outcome_caught`, the carrier (offensive player nearest the ball): air yards (his depth past the line of
scrimmage), the nearest defender's distance, how many defenders are IN FRONT of him (further downfield, within
`LANE` yards across) and the nearest of those -- the man between him and the end zone -- and his YAC to the play's end.
`sim_catch_space.py` measures the sim the same way.
Usage: python tools/nfl_reference/bdb_catch_space.py [weeks]"""
import csv
import glob
import math
import os
import re
import sys
import statistics as st

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
BANDS = ((-99, 0), (0, 5), (5, 10), (10, 15), (15, 20), (20, 30), (30, 99))
LANE = 10.0
END = ('tackle', 'out_of_bounds', 'touchdown', 'fumble')


def space(cx, cy, defenders, sgn=1.0):
    """(nearest defender, defenders in front, nearest in front, deepest defender's margin past him) for a carrier at
    (cx, cy) going +x (sgn)."""
    near = min((math.hypot(x - cx, y - cy) for x, y in defenders), default=99.0)
    front = [math.hypot(x - cx, y - cy) for x, y in defenders if sgn * (x - cx) > 0.0 and abs(y - cy) <= LANE]
    deep = max((sgn * (x - cx) for x, y in defenders), default=-99.0)
    return near, len(front), min(front, default=99.0), deep


def summarize(label, rows):
    print('%s: %d catches | at the throw: defenders 12+ yd deep %.2f a play (none %2.0f%%, one %2.0f%%, two+ %2.0f%%), second-deepest p50 %.1f yd' % (
        label, len(rows), st.mean(r.get('n12', 0) for r in rows), 100 * sum(r.get('n12', 0) == 0 for r in rows) / len(rows),
        100 * sum(r.get('n12', 0) == 1 for r in rows) / len(rows), 100 * sum(r.get('n12', 0) >= 2 for r in rows) / len(rows),
        st.median(r.get('deep2', 0.0) for r in rows)))
    for lo, hi in BANDS:
        g = [r for r in rows if lo <= r['air'] < hi]
        if len(g) < 15:
            continue
        print('  air %3s..%-3s n %4d | nearest %.1f yd | in front %.1f, nobody %2.0f%%, nearest %4.1f yd'
              ' | deepest defender past him %+.1f yd | deepest at the throw %.1f deep, at the snap %.1f | YAC %4.1f, 20+ %2.0f%%' % (
                  lo if lo > -99 else '', hi if hi < 99 else '', len(g), st.median(r['near'] for r in g),
                  st.mean(r['nfront'] for r in g), 100 * sum(r['nfront'] == 0 for r in g) / len(g),
                  st.median(min(r['front'], 40.0) for r in g), st.median(r['deep'] for r in g),
                  st.median(r.get('deepThrow', 0.0) for r in g), st.median(r.get('deepSnap', 0.0) for r in g), st.mean(r['yac'] for r in g),
                  100 * sum(r['yac'] >= 20 for r in g) / len(g)))


def measure(weeks=2):
    rows = []
    files = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
    for w in files[:weeks]:
        cur, buf = None, []

        def flush(buf):
            if not buf:
                return
            frames = {}
            for r in buf:
                frames.setdefault(int(r['frameId']), []).append(r)
            ev = {}
            for f in sorted(frames):
                for r in frames[f]:
                    ev.setdefault(r['event'], f)
            snap, cf, tf = ev.get('ball_snap'), ev.get('pass_outcome_caught'), ev.get('pass_forward')
            qb = next((r for r in buf if r['position'] == 'QB'), None)
            if snap is None or cf is None or qb is None:
                return
            off = qb['team']
            b0 = next((r for r in frames[snap] if r['team'] == 'football'), None)
            ball = next((r for r in frames[cf] if r['team'] == 'football'), None)
            mates = [r for r in frames[cf] if r['team'] == off and r['position'] != 'QB']
            if b0 is None or ball is None or not mates:
                return
            sgn = -1.0 if buf[0]['playDirection'] == 'left' else 1.0
            bx, by = float(ball['x']), float(ball['y'])
            car = min(mates, key=lambda r: math.hypot(float(r['x']) - bx, float(r['y']) - by))
            cx, cy = float(car['x']), float(car['y'])
            end = next((f for f in sorted(frames) if f > cf and any(r['event'] in END for r in frames[f])), max(frames))
            last = next((r for r in frames[end] if r['nflId'] == car['nflId']), None)
            if last is None:
                return
            defs = [(float(r['x']), float(r['y'])) for r in frames[cf] if r['team'] not in (off, 'football')]
            near, nfront, front, deep = space(cx, cy, defs, sgn)
            los = float(b0['x'])
            dt = max((sgn * (float(r['x']) - los) for r in frames.get(tf, ()) if r['team'] not in (off, 'football')), default=0.0)
            ds = max((sgn * (float(r['x']) - los) for r in frames.get(snap, ()) if r['team'] not in (off, 'football')), default=0.0)
            depths = sorted((sgn * (float(r['x']) - los) for r in frames.get(tf, ()) if r['team'] not in (off, 'football')), reverse=True)
            rows.append({'air': sgn * (cx - los), 'near': near, 'nfront': nfront, 'front': front, 'deep': deep,
                         'deepThrow': dt, 'deepSnap': ds, 'deep2': depths[1] if len(depths) > 1 else 0.0,
                         'n12': sum(d >= 12.0 for d in depths), 'yac': sgn * (float(last['x']) - cx)})

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(buf)
                cur, buf = k, []
            buf.append(r)
        flush(buf)
    return rows


if __name__ == '__main__':
    summarize('NFL', measure(int(sys.argv[1]) if len(sys.argv) > 1 else 2))
