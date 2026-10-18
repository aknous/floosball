"""Screens at the catch -- NFL Big Data Bowl 2021 (2018 season, licensed, local reference only; the targeted receiver's
`route` SCREEN). Owner, 2026-10-18: screens (the sim's throws behind the line gain 3.3 YAC against the NFL's 8.9).

At `pass_outcome_caught`: the carrier's depth past the line (negative = behind it), his speed and the share of it going
downfield, his blockers within `NEAR` yards in front of him (teammates further downfield), the defenders within `NEAR`
in front, the nearest defender, then the yards gained 1 s on and his YAC to the end of the play.
`sim_screen.py` measures the sim the same way.
Usage: python tools/nfl_reference/bdb_screen.py [weeks]"""
import csv
import glob
import math
import os
import re
import sys
import statistics as st

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
NEAR = 8.0
END = ('tackle', 'out_of_bounds', 'touchdown', 'fumble')


def look(cx, cy, cvx, cvy, mates, defs, sgn=1.0):
    """(downfield share of his speed, blockers in front, defenders in front, nearest defender) at the catch."""
    cs = math.hypot(cvx, cvy)
    fwd = sgn * cvx / cs if cs > 1e-6 else 0.0
    ahead = lambda pts: sum(1 for x, y in pts if sgn * (x - cx) > 0.0 and math.hypot(x - cx, y - cy) <= NEAR)
    near = min((math.hypot(x - cx, y - cy) for x, y in defs), default=99.0)
    return fwd, ahead(mates), ahead(defs), near


def summarize(label, rows):
    print('%s: %d screens caught' % (label, len(rows)))
    for k in sorted({r['kind'] for r in rows}):
        g = [r for r in rows if r['kind'] == k and r.get('thrown') is not None]
        if len(g) >= 10:
            print('  %-9s thrown at %.2f s, in the air %.2f s' % (k, st.median(r['thrown'] for r in g), st.median(r['flight'] for r in g)))
    for k in sorted({r['kind'] for r in rows}):
        g = [r for r in rows if r['kind'] == k]
        if len(g) < 10:
            continue
        print('  %-9s n %4d | caught %+.1f yd from the line | speed %.1f, %3.0f%% downfield | blockers in front %.1f |'
              ' defenders in front %.1f | nearest defender %.1f | gained by 1 s %.1f | YAC mean %.1f p50 %.1f, 10+ %2.0f%%' % (
                  k, len(g), st.median(r['depth'] for r in g), st.median(r['speed'] for r in g),
                  100 * st.median(r['fwd'] for r in g), st.mean(r['blk'] for r in g), st.mean(r['dfn'] for r in g),
                  st.median(r['near'] for r in g), st.median(r['g1'] for r in g if r['g1'] is not None),
                  st.mean(r['yac'] for r in g), st.median(r['yac'] for r in g), 100 * sum(r['yac'] >= 10 for r in g) / len(g)))


def measure(weeks=4):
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
            bx, by = float(ball['x']), float(ball['y'])
            car = min(mates, key=lambda r: math.hypot(float(r['x']) - bx, float(r['y']) - by))
            if car.get('route') != 'SCREEN':
                return
            sgn = -1.0 if buf[0]['playDirection'] == 'left' else 1.0
            th = math.radians(float(car['dir'])) if car['dir'] not in ('', 'NA') else 0.0
            cx, cy, s = float(car['x']), float(car['y']), float(car['s'])
            fwd, blk, dfn, near = look(cx, cy, s * math.sin(th), s * math.cos(th),
                                       [(float(r['x']), float(r['y'])) for r in mates if r['nflId'] != car['nflId']],
                                       [(float(r['x']), float(r['y'])) for r in frames[cf] if r['team'] not in (off, 'football')], sgn)
            end = next((f for f in sorted(frames) if f > cf and any(r['event'] in END for r in frames[f])), max(frames))
            last = next((r for r in frames[end] if r['nflId'] == car['nflId']), None)
            one = next((r for r in frames.get(min(end, cf + 10), ()) if r['nflId'] == car['nflId']), None)
            if last is None:
                return
            rows.append({'thrown': (tf - snap) / 10.0 if tf else None, 'flight': (cf - tf) / 10.0 if tf else None,
                         'kind': 'RB' if car['position'] == 'RB' else 'WR/TE', 'depth': sgn * (cx - float(b0['x'])),
                         'speed': s, 'fwd': fwd, 'blk': blk, 'dfn': dfn, 'near': near,
                         'g1': sgn * (float(one['x']) - cx) if one is not None else None, 'yac': sgn * (float(last['x']) - cx)})

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(buf)
                cur, buf = k, []
            buf.append(r)
        flush(buf)
    return rows


if __name__ == '__main__':
    summarize('NFL', measure(int(sys.argv[1]) if len(sys.argv) > 1 else 4))
