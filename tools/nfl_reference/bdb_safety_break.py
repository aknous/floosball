"""What the safety does before the ball leaves -- NFL Big Data Bowl 2021 (2018 season, licensed, local reference only).
Owner, 2026-10-19, the tier check (receivers): *"yes lets look at the safety"*. The sim's safety nearest a 10-20 yd catch is
still giving ground as the ball leaves the hand (-0.8 yd/s toward the catch spot) where the NFL's is already closing (3.3).

For every caught pass of 10+ air yards whose nearest defender at `pass_outcome_caught` is a safety: at 1.0 / 0.6 / 0.3 s
before `pass_forward`, at it, and 0.3 s after -- his speed going deeper (+) or coming downhill (-), his speed toward
where the ball is caught, and how far off it he is; his depth past the line at the throw; and when he stopped going
deeper (the last moment before the throw he was going back at more than 1 yd/s). `sim_safety_break.py` measures the sim.
Usage: python tools/nfl_reference/bdb_safety_break.py [weeks]"""
import csv
import glob
import math
import os
import re
import sys
import statistics as st

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
MARKS = (-1.0, -0.6, -0.3, 0.0, 0.3)
SAFETY = ('SS', 'FS', 'S')


def summarize(label, rows):
    print('%s: %d catches 10+ air yd with a safety nearest at the catch | his depth at the throw p50 %.1f, catch %.1f yd'
          % (label, len(rows), st.median(r['depth'] for r in rows), st.median(r['air'] for r in rows)))
    for m in MARKS:
        g = [r[m] for r in rows if m in r]
        if len(g) < 10:
            continue
        print('  %+.1f s  going deeper %+5.1f yd/s (back >1 yd/s %3.0f%%, downhill >1 %3.0f%%) | toward the catch %+5.1f yd/s'
              ' | off it %4.1f yd' % (m, st.median(x[0] for x in g), 100 * sum(x[0] > 1.0 for x in g) / len(g),
                                     100 * sum(x[0] < -1.0 for x in g) / len(g), st.median(x[1] for x in g),
                                     st.median(x[2] for x in g)))
        print('          across: %4.1f yd from the catch, moving toward its side %+4.1f yd/s | the catch %+4.1f yd past him' % (
            st.median(x[4] for x in g), st.median(x[3] for x in g), st.median(x[5] for x in g)))
    stop = [r['stopped'] for r in rows if r.get('stopped') is not None]
    if stop:
        print('  stopped going back: median %.2f s before the throw (p25 %.2f, p75 %.2f); never went back %d%%' % (
            st.median(stop), st.quantiles(stop, n=4)[0], st.quantiles(stop, n=4)[2],
            100 * sum(r.get('stopped') is None for r in rows) / len(rows)))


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
            snap, tf, cf = ev.get('ball_snap'), ev.get('pass_forward'), ev.get('pass_outcome_caught')
            qb = next((r for r in buf if r['position'] == 'QB'), None)
            if snap is None or tf is None or cf is None or qb is None or cf <= tf:
                return
            b0 = next((r for r in frames[snap] if r['team'] == 'football'), None)
            ball = next((r for r in frames[cf] if r['team'] == 'football'), None)
            if b0 is None or ball is None:
                return
            sgn = -1.0 if buf[0]['playDirection'] == 'left' else 1.0
            los, bx, by = float(b0['x']), float(ball['x']), float(ball['y'])
            air = sgn * (bx - los)
            if air < 10.0:
                return
            defs = [r for r in frames[cf] if r['team'] not in (qb['team'], 'football')]
            if not defs:
                return
            d = min(defs, key=lambda r: math.hypot(float(r['x']) - bx, float(r['y']) - by))
            if d['position'] not in SAFETY:
                return
            mine = {f: next((x for x in frames[f] if x['nflId'] == d['nflId']), None) for f in frames}
            row = {'air': air}

            def state(f):
                r = mine.get(f)
                if r is None or r['dir'] in ('', 'NA'):
                    return None
                th = math.radians(float(r['dir']))
                vx, vy = float(r['s']) * math.sin(th), float(r['s']) * math.cos(th)
                dx, dy = bx - float(r['x']), by - float(r['y'])
                g = math.hypot(dx, dy) or 1e-9
                lat = vy * (1.0 if dy >= 0 else -1.0)
                return (sgn * vx, (vx * dx + vy * dy) / g, g, lat, abs(dy), sgn * (bx - float(r['x'])))
            for m in MARKS:
                s = state(tf + int(round(m * 10)))
                if s is not None:
                    row[m] = s
            r0 = mine.get(tf)
            if r0 is None or 0.0 not in row:
                return
            row['depth'] = sgn * (float(r0['x']) - los)
            back = [f for f in range(snap, tf + 1) if (state(f) or (0.0,))[0] > 1.0]
            row['stopped'] = (tf - max(back)) / 10.0 if back else None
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
    summarize('NFL', measure(int(sys.argv[1]) if len(sys.argv) > 1 else 4))
