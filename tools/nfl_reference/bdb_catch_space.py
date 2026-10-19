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


ROLE = {'CB': 'CB', 'DB': 'CB', 'SS': 'S', 'FS': 'S', 'S': 'S', 'ILB': 'LB', 'MLB': 'LB', 'OLB': 'LB', 'LB': 'LB',
        'DE': 'DL', 'DT': 'DL', 'NT': 'DL'}


def frontOf(cx, cy, tagged, sgn=1.0):
    """(distance, role) of the nearest defender in front of him (downfield, within `LANE` across), or (None, None).
    `tagged`: [(x, y, role)]."""
    f = [(math.hypot(x - cx, y - cy), role) for x, y, role in tagged if sgn * (x - cx) > 0.0 and abs(y - cy) <= LANE]
    return min(f) if f else (None, None)


def whoInFront(rows, lo, hi):
    """The role of the nearest man in front of a catch in this band: share, and his median distance."""
    g = [r for r in rows if lo <= r['air'] < hi and r.get('frontWho')]
    out = []
    for role in ('CB', 'S', 'LB', 'DL'):
        d = [r['frontDist'] for r in g if r['frontWho'] == role]
        if d:
            out.append('%s %2.0f%% at %.1f' % (role, 100 * len(d) / len(g), st.median(d)))
    return ', '.join(out)


def yacByRoom(label, rows, lo=5.0, hi=20.0):
    """(owner, 2026-10-19, the tier check: receivers) YAC on 5-20 air-yard catches by the nearest defender's distance at
    the catch: the same room, the same YAC? Splits too much YAC into too much room and too much made of it."""
    g = [r for r in rows if lo <= r['air'] < hi]
    out = []
    for a, b in ((0, 1), (1, 2), (2, 3), (3, 5), (5, 99)):
        h = [r['yac'] for r in g if a <= r['near'] < b]
        if len(h) >= 10:
            out.append('%d-%d yd: %3.0f%% YAC %4.1f (10+ %2.0f%%)' % (a, b if b < 99 else 99, 100 * len(h) / len(g),
                                                                  st.mean(h), 100 * sum(y >= 10 for y in h) / len(h)))
    print('  %s, %g-%g air yd, by the nearest man at the catch: %s' % (label, lo, hi, ' | '.join(out)))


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
        if any(r.get('frontWho') for r in g):
            print('               the man in front: %s' % whoInFront(rows, lo, hi))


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
            frontDist, frontWho = frontOf(cx, cy, [(float(r['x']), float(r['y']), ROLE.get(r['position'], 'other'))
                                                   for r in frames[cf] if r['team'] not in (off, 'football')], sgn)
            los = float(b0['x'])
            dt = max((sgn * (float(r['x']) - los) for r in frames.get(tf, ()) if r['team'] not in (off, 'football')), default=0.0)
            ds = max((sgn * (float(r['x']) - los) for r in frames.get(snap, ()) if r['team'] not in (off, 'football')), default=0.0)
            depths = sorted((sgn * (float(r['x']) - los) for r in frames.get(tf, ()) if r['team'] not in (off, 'football')), reverse=True)
            rows.append({'air': sgn * (cx - los), 'near': near, 'nfront': nfront, 'front': front, 'deep': deep,
                         'deepThrow': dt, 'deepSnap': ds, 'deep2': depths[1] if len(depths) > 1 else 0.0,
                         'n12': sum(d >= 12.0 for d in depths), 'yac': sgn * (float(last['x']) - cx),
                         'frontDist': frontDist, 'frontWho': frontWho})

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(buf)
                cur, buf = k, []
            buf.append(r)
        flush(buf)
    return rows


if __name__ == '__main__':
    _rows = measure(int(sys.argv[1]) if len(sys.argv) > 1 else 2)
    summarize('NFL', _rows)
    yacByRoom('NFL', _rows)
