"""NFL Big Data Bowl 2021: what a defender does after the ball carrier runs past him.

Reference only -- licensed competition data, outside version control. Caught passes, weeks 1-2. A PASS-BY is the
first frame after the catch at which a defender within PASS_BY_YARDS goes from ahead of the carrier to level with
or behind him (along the carrier's heading). From that frame: the defender's speed, how fast the gap to the
carrier closes, the gap itself, and whether he gets back within a yard of the carrier before the whistle.
Compare with `sim_repursuit.py`. Usage: python tools/nfl_reference/bdb_repursuit.py [weeks]"""
import csv, collections, glob, math, os, re, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
PASS_BY_YARDS = 3.0
AFTER = (0.0, 0.5, 1.0)

cat = {(r['gameId'], r['playId']) for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))) if r['passResult'] == 'C'}
frames = collections.defaultdict(lambda: collections.defaultdict(list))
weeks = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
for w in weeks[:int(sys.argv[1]) if len(sys.argv) > 1 else 2]:
    for r in csv.DictReader(open(w)):
        k = (r['gameId'], r['playId'])
        if k in cat:
            frames[k][int(r['frameId'])].append(r)


def vel(r):
    s = float(r['s'])
    th = math.radians(float(r['dir'])) if r['dir'] not in ('NA', '') else 0.0
    return s * math.sin(th), s * math.cos(th), s


rows = []
for k, fr in frames.items():
    ids = sorted(fr)
    ev = {i: next((r['event'] for r in fr[i] if r['event'] not in ('None', '')), None) for i in ids}
    caught = next((i for i in ids if ev[i] == 'pass_outcome_caught'), None)
    end = next((i for i in ids if caught and i > caught and ev[i] in ('tackle', 'out_of_bounds', 'touchdown')), None)
    if caught is None or end is None:
        continue
    ball = next((r for r in fr[caught] if r['team'] == 'football'), None)
    qbTeam = {r['team'] for r in fr[ids[0]] if r['position'] == 'QB'}
    if ball is None or not qbTeam:
        continue
    off = [r for r in fr[caught] if r['team'] in qbTeam]
    if not off:
        continue
    car = min(off, key=lambda r: math.hypot(float(r['x']) - float(ball['x']), float(r['y']) - float(ball['y'])))['nflId']
    who = lambda i, n: next((r for r in fr[i] if r['nflId'] == n), None)
    defs = {r['nflId'] for r in fr[caught] if r['team'] not in qbTeam and r['team'] != 'football'}
    passed = set()
    prevAlong = {}
    for i in range(caught, end + 1):
        c = who(i, car)
        if c is None:
            continue
        cvx, cvy, cs = vel(c)
        if cs < 1.0:
            continue
        ux, uy = cvx / cs, cvy / cs
        for n in defs:
            if n in passed:
                continue
            d = who(i, n)
            if d is None:
                continue
            rx, ry = float(d['x']) - float(c['x']), float(d['y']) - float(c['y'])
            along = rx * ux + ry * uy
            dist = math.hypot(rx, ry)
            if prevAlong.get(n, -1) > 0.0 >= along and dist <= PASS_BY_YARDS:
                passed.add(n)
                row = {'carrier': cs}
                for T in AFTER:
                    j = i + int(round(T * 10))
                    c2, d2 = who(j, car), who(j, n)
                    if c2 is None or d2 is None or j > end:
                        break
                    cx2, cy2 = float(c2['x']), float(c2['y'])
                    dx2, dy2 = float(d2['x']) - cx2, float(d2['y']) - cy2
                    g = math.hypot(dx2, dy2) or 1e-9
                    dvx, dvy, ds = vel(d2)
                    c2vx, c2vy, _ = vel(c2)
                    row[T] = {'speed': ds, 'gap': g, 'closing': -((dvx - c2vx) * dx2 + (dvy - c2vy) * dy2) / g,
                              'cspeed': float(c2['s'])}
                else:
                    back = any(math.hypot(float(who(j, n)['x']) - float(who(j, car)['x']),
                                          float(who(j, n)['y']) - float(who(j, car)['y'])) <= 1.0
                               for j in range(i + 3, end + 1) if who(j, n) is not None and who(j, car) is not None)
                    row['back'] = back
                    row['left'] = (end - i) / 10.0
                    rows.append(row)
            prevAlong[n] = along

print('NFL pass-bys within %.0f yards after a catch: %d' % (PASS_BY_YARDS, len(rows)))
for T in AFTER:
    print('  +%.1fs  defender speed p50 %.1f  carrier %.1f  gap p50 %.1f  closing p50 %+.1f yd/s' % (
        T, st.median(r[T]['speed'] for r in rows), st.median(r[T]['cspeed'] for r in rows),
        st.median(r[T]['gap'] for r in rows), st.median(r[T]['closing'] for r in rows)))
print('  time from the pass-by to the whistle p25/p50/p75 %.1f / %.1f / %.1f s' % tuple(
    st.quantiles([r['left'] for r in rows], n=4)))
print('  carrier speed at the pass-by p50 %.1f;  defender back within a yard before the whistle: %.0f%%' % (
    st.median(r['carrier'] for r in rows), 100 * sum(r['back'] for r in rows) / len(rows)))
