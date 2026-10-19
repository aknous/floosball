"""The race after the catch -- NFL Big Data Bowl 2021 (2018 season, licensed, local reference only). Owner, 2026-10-17:
yards after the catch (ours 8.4 a completion against 5.2; 20+ on 10% of catches against 3.6%).

For every caught pass: the carrier (the offensive player nearest the ball at `pass_outcome_caught`), his speed at the
catch and 0.5 / 1 / 2 s on, the nearest defender's gap then, and the speed of the three nearest defenders -- the
pursuit -- at each moment, until the play's end event. `sim_after_catch_race.py` measures the sim the same way.
Usage: python tools/nfl_reference/bdb_after_catch_race.py [weeks]"""
import csv
import glob
import math
import os
import re
import sys
import statistics as st

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
AT = (0.0, 0.5, 1.0, 2.0)
# route families, NFL labels (BDB 2021 `route`) and the engine's names alike
ROUTE_FAMILY = {'HITCH': 'hitch', 'hitch': 'hitch', 'curl': 'hitch', 'stick': 'hitch', 'CURL': 'hitch',
                'OUT': 'out', 'quickOut': 'out', 'squareOut': 'out', 'out': 'out', 'comeback': 'out',
                'FLAT': 'flat', 'flat': 'flat', 'SCREEN': 'screen', 'screen': 'screen', 'nowScreen': 'screen',
                'rbScreen': 'screen', 'checkdown': 'flat', 'ANGLE': 'flat', 'WHEEL': 'vertical',
                'SLANT': 'slant', 'slant': 'slant', 'CROSS': 'cross', 'shallowCross': 'cross', 'drag': 'cross',
                'dig': 'cross', 'IN': 'cross', 'whip': 'out',
                'GO': 'vertical', 'go': 'vertical', 'seam': 'vertical', 'fade': 'vertical',
                'POST': 'post/corner', 'post': 'post/corner', 'CORNER': 'post/corner', 'corner': 'post/corner'}
END = ('tackle', 'out_of_bounds', 'touchdown', 'fumble', 'first_contact_end')


def summarize(label, rows):
    print('%s: %d catches' % (label, len(rows)))
    for t in AT:
        g = [r[t] for r in rows if t in r]
        if len(g) < 20:
            continue
        print('  +%.1f s  n %4d | carrier %.1f yd/s, heading downfield %3.0f%% (share upfield of 45 deg %3.0f%%) | nearest defender %.1f yd | 3 nearest %.1f yd/s | gained %.1f yd'
              % (t, len(g), st.median(x['cs'] for x in g), 100 * st.median(x['fwd'] for x in g),
                 100 * sum(x['fwd'] > 0.707 for x in g) / len(g), st.median(x['gap'] for x in g),
                 st.median(x['ds'] for x in g), st.median(x['gain'] for x in g)))
    routes = {}
    for r in rows:
        routes.setdefault(ROUTE_FAMILY.get(r.get('route', ''), 'other'), []).append(r)
    for fam, g in sorted(routes.items(), key=lambda kv: -len(kv[1])):
        a, b = [r[0.0] for r in g if 0.0 in r], [r[1.0] for r in g if 1.0 in r]
        if len(a) >= 15 and len(b) >= 10:
            h = [r[0.5] for r in g if 0.5 in r]
            print('    %-11s %4.1f%% | downfield at catch %3.0f%%, at 1 s %3.0f%% | gained by 1 s %.1f yd | nearest defender at catch %.1f, 0.5 s %.1f, 1 s %.1f yd | speed at catch %.1f, 0.5 s %.1f, 1 s %.1f' % (
                fam, 100 * len(g) / len(rows), 100 * st.median(x['fwd'] for x in a), 100 * st.median(x['fwd'] for x in b),
                st.median(x['gain'] for x in b), st.median(x['gap'] for x in a), st.median(x['gap'] for x in h),
                st.median(x['gap'] for x in b), st.median(x['cs'] for x in a), st.median(x['cs'] for x in h),
                st.median(x['cs'] for x in b)))
    c0 = [r[0.0]['close'] for r in rows if 0.0 in r and 'close' in r[0.0]]
    if c0:
        q = st.quantiles(c0, n=4)
        print('  nearest defender closing at the catch: p25 %.1f p50 %.1f p75 %.1f yd/s; opening (negative) %.0f%%' % (
            q[0], q[1], q[2], 100 * sum(v < 0 for v in c0) / len(c0)))
    # (owner, 2026-10-19: *"look at the receivers speed after the catch"*) his speed by how close the nearest man is then
    for t in (0.5, 1.0):
        g = [r[t] for r in rows if t in r]
        cells = []
        for lo, hi in ((0, 1), (1, 2), (2, 4), (4, 99)):
            h = [x['cs'] for x in g if lo <= x['gap'] < hi]
            if len(h) >= 15:
                cells.append('%d-%s yd: %3.0f%% at %.1f' % (lo, hi if hi < 99 else '', 100 * len(h) / len(g), st.median(h)))
        print('  speed at +%.1f s by the nearest man then: %s' % (t, ' | '.join(cells)))
    print('  carrier top speed after the catch p50 %.1f p90 %.1f' % (st.median(r['top'] for r in rows),
                                                                    st.quantiles([r['top'] for r in rows], n=10)[8]))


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
            cf = next((f for f in sorted(frames) if any(r['event'] == 'pass_outcome_caught' for r in frames[f])), None)
            if cf is None:
                return
            qb = next((r for r in buf if r['position'] == 'QB'), None)
            if qb is None:
                return
            off = qb['team']
            ball = next((r for r in frames[cf] if r['team'] == 'football'), None)
            if ball is None:
                return
            bx, by = float(ball['x']), float(ball['y'])
            mates = [r for r in frames[cf] if r['team'] == off and r['position'] != 'QB']
            if not mates:
                return
            car = min(mates, key=lambda r: math.hypot(float(r['x']) - bx, float(r['y']) - by))
            cid = car['nflId']
            end = next((f for f in sorted(frames) if f > cf and any(r['event'] in END for r in frames[f])), max(frames))
            sgn = -1.0 if buf[0]['playDirection'] == 'left' else 1.0
            x0 = float(car['x'])
            row, top = {}, 0.0
            for f in sorted(frames):
                if f < cf or f > end:
                    continue
                c = next((r for r in frames[f] if r['nflId'] == cid), None)
                if c is None:
                    continue
                cx, cy, cs = float(c['x']), float(c['y']), float(c['s'])
                fwd = sgn * math.sin(math.radians(float(c['dir']))) if c['dir'] not in ('', 'NA') else 0.0
                top = max(top, cs)
                t = round((f - cf) / 10.0, 1)
                if t in AT:
                    def vel(r):
                        th = math.radians(float(r['dir'])) if r['dir'] not in ('', 'NA') else 0.0
                        return float(r['s']) * math.sin(th), float(r['s']) * math.cos(th)
                    cvx, cvy = vel(c)
                    ds = []
                    for r in frames[f]:
                        if r['team'] in (off, 'football'):
                            continue
                        dx, dy = float(r['x']) - cx, float(r['y']) - cy
                        g = math.hypot(dx, dy) or 1e-9
                        dvx, dvy = vel(r)
                        ds.append((g, float(r['s']), -((dvx - cvx) * dx + (dvy - cvy) * dy) / g))
                    ds.sort()
                    if ds:
                        row[t] = {'cs': cs, 'gap': ds[0][0], 'ds': st.mean(x[1] for x in ds[:3]), 'gain': sgn * (cx - x0), 'fwd': fwd,
                                  'close': ds[0][2]}
            if row:
                row['top'] = top
                row['route'] = car.get('route') or ''
                rows.append(row)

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
