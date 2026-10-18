"""Where the defense is after the catch, and how it pursues -- NFL Big Data Bowl 2021 (2018 season, licensed, local
reference only). Owner, 2026-10-17, yards after the catch: 43% of the sim's tackles on catches come from behind (NFL 27%).

At the catch and 0.5 / 1.0 s on, for every defender within `NEAR` yards of the carrier:
  WHERE   in front / beside / behind him, by the bearing from his own heading (<60, 60-120, >120 deg)
  LEAD    for a pursuer (beside or behind, moving faster than 2 yd/s): the angle between where he runs and the line to
          the carrier, signed + when he aims ahead of the carrier (cutting him off), - behind him; 0 is a straight chase
`sim_pursuit_angle.py` measures the sim the same way.
Usage: python tools/nfl_reference/bdb_pursuit_angle.py [weeks]"""
import csv
import glob
import math
import os
import re
import sys
import statistics as st

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
AT = (0.0, 0.5, 1.0)
NEAR = 12.0
END = ('tackle', 'out_of_bounds', 'touchdown', 'fumble')


def classify(cx, cy, cvx, cvy, defenders):
    """[(where, lead or None)] for each defender (x, y, vx, vy) within NEAR of the carrier."""
    out = []
    cs = math.hypot(cvx, cvy)
    if cs < 1.0:
        return out
    hx, hy = cvx / cs, cvy / cs
    for x, y, vx, vy in defenders:
        dx, dy = x - cx, y - cy
        g = math.hypot(dx, dy)
        if g > NEAR or g < 1e-6:
            continue
        b = math.degrees(math.acos(max(-1.0, min(1.0, (dx * hx + dy * hy) / g))))
        where = 'front' if b < 60 else 'beside' if b < 120 else 'behind'
        lead = None
        s = math.hypot(vx, vy)
        if where != 'front' and s > 2.0:
            ux, uy = -dx / g, -dy / g                  # toward the carrier
            wx, wy = vx / s, vy / s                    # where he runs
            ang = math.degrees(math.acos(max(-1.0, min(1.0, ux * wx + uy * wy))))
            lead = ang if (wx - ux) * hx + (wy - uy) * hy >= 0.0 else -ang
        out.append((where, lead))
    return out


def summarize(label, rows):
    print('%s: %d catches' % (label, len(rows)))
    for t in AT:
        g = [x for r in rows for x in r.get(t, ())]
        if not g:
            continue
        n = len(g)
        leads = [l for _, l in g if l is not None]
        q = st.quantiles(leads, n=4) if len(leads) > 4 else (0, 0, 0)
        print('  +%.1f s  defenders within %.0f yd: %.1f a catch | in front %2.0f%%  beside %2.0f%%  behind %2.0f%% | pursuers'
              ' lead p25 %+.0f p50 %+.0f p75 %+.0f deg, straight chase (|lead|<10) %2.0f%%, cutting off (>20) %2.0f%%' % (
                  t, NEAR, n / len(rows), 100 * sum(w == 'front' for w, _ in g) / n, 100 * sum(w == 'beside' for w, _ in g) / n,
                  100 * sum(w == 'behind' for w, _ in g) / n, q[0], q[1], q[2],
                  100 * sum(abs(l) < 10 for l in leads) / max(1, len(leads)), 100 * sum(l > 20 for l in leads) / max(1, len(leads))))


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
            qb = next((r for r in buf if r['position'] == 'QB'), None)
            if cf is None or qb is None:
                return
            off = qb['team']
            ball = next((r for r in frames[cf] if r['team'] == 'football'), None)
            mates = [r for r in frames[cf] if r['team'] == off and r['position'] != 'QB']
            if ball is None or not mates:
                return
            bx, by = float(ball['x']), float(ball['y'])
            cid = min(mates, key=lambda r: math.hypot(float(r['x']) - bx, float(r['y']) - by))['nflId']
            end = next((f for f in sorted(frames) if f > cf and any(r['event'] in END for r in frames[f])), max(frames))

            def vel(r):
                if r['dir'] in ('', 'NA'):
                    return 0.0, 0.0
                th = math.radians(float(r['dir']))
                return float(r['s']) * math.sin(th), float(r['s']) * math.cos(th)
            row = {}
            for t in AT:
                f = cf + int(round(t * 10))
                if f > end or f not in frames:
                    continue
                c = next((r for r in frames[f] if r['nflId'] == cid), None)
                if c is None:
                    continue
                cvx, cvy = vel(c)
                defs = [(float(r['x']), float(r['y'])) + vel(r) for r in frames[f] if r['team'] not in (off, 'football')]
                row[t] = classify(float(c['x']), float(c['y']), cvx, cvy, defs)
            if row:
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
