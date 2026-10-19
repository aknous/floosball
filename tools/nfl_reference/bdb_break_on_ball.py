"""How the defense breaks on the throw -- NFL Big Data Bowl 2021 (2018 season, licensed, local reference only). Owner,
2026-10-17: yards after the catch. For every caught pass, the defender nearest the catch at `pass_outcome_caught`:
his speed and his velocity toward the catch spot at `pass_forward`, 0.3 s later, halfway and at the catch.
`sim_break_on_ball.py` measures the sim the same way.
Usage: python tools/nfl_reference/bdb_break_on_ball.py [weeks]"""
import csv
import glob
import math
import os
import re
import sys
import statistics as st

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
MARKS = ('throw', '+0.3 s', 'halfway', 'catch')


def summarize(label, rows):
    print('%s: %d catches | flight p50 %.2f s' % (label, len(rows), st.median(r['flight'] for r in rows)))
    for m in MARKS:
        g = [r[m] for r in rows if m in r]
        print('  %-8s speed %.1f yd/s | toward the catch spot %.1f yd/s | to it %.1f yd' % (
            m, st.median(x[0] for x in g), st.median(x[1] for x in g), st.median(x[2] for x in g)))


ROLE = {'CB': 'CB', 'DB': 'CB', 'SS': 'S', 'FS': 'S', 'S': 'S', 'ILB': 'LB', 'MLB': 'LB', 'OLB': 'LB', 'LB': 'LB'}
BANDS = ((0, 5), (5, 10), (10, 15), (15, 20), (20, 99))


def summarizeBy(rows):
    """(owner, 2026-10-19, the tier check: receivers) the same, by how deep the catch was and who the nearest man is."""
    for lo, hi in BANDS:
        for role in ('CB', 'S', 'LB'):
            g = [r for r in rows if r.get('role') == role and r.get('air') is not None and lo <= r['air'] < hi]
            if len(g) < 12:
                continue
            m = lambda k, i: st.median(r[k][i] for r in g)
            print('  air %2d-%-2d %-2s n %4d | at the throw %4.1f yd away, closing %4.1f | +0.3 s closing %4.1f | '
                  'halfway %4.1f | at the catch %4.1f yd' % (lo, hi, role, len(g), m('throw', 2), m('throw', 1),
                                                            m('+0.3 s', 1), m('halfway', 1), m('catch', 2)))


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
            tf, cf = ev.get('pass_forward'), ev.get('pass_outcome_caught')
            qb = next((r for r in buf if r['position'] == 'QB'), None)
            if tf is None or cf is None or qb is None or cf <= tf:
                return
            ball = next((r for r in frames[cf] if r['team'] == 'football'), None)
            if ball is None:
                return
            bx, by = float(ball['x']), float(ball['y'])
            defs = [r for r in frames[cf] if r['team'] not in (qb['team'], 'football')]
            if not defs:
                return
            d = min(defs, key=lambda r: math.hypot(float(r['x']) - bx, float(r['y']) - by))
            snap = ev.get('ball_snap')
            b0 = next((r for r in frames.get(snap, ()) if r['team'] == 'football'), None) if snap is not None else None
            sgn = -1.0 if buf[0]['playDirection'] == 'left' else 1.0
            row = {'flight': (cf - tf) / 10.0, 'role': ROLE.get(d['position'], 'other'),
                   'air': sgn * (bx - float(b0['x'])) if b0 is not None else None}
            for m, f in (('throw', tf), ('+0.3 s', min(cf, tf + 3)), ('halfway', (tf + cf) // 2), ('catch', cf)):
                r = next((x for x in frames.get(f, ()) if x['nflId'] == d['nflId']), None)
                if r is None or r['dir'] in ('', 'NA'):
                    continue
                th = math.radians(float(r['dir']))
                vx, vy = float(r['s']) * math.sin(th), float(r['s']) * math.cos(th)
                dx, dy = bx - float(r['x']), by - float(r['y'])
                g = math.hypot(dx, dy) or 1e-9
                row[m] = (float(r['s']), (vx * dx + vy * dy) / g, g)
            if all(m in row for m in MARKS):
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
    rows = measure(int(sys.argv[1]) if len(sys.argv) > 1 else 2)
    summarize('NFL', rows)
    summarizeBy(rows)
    sys.exit(0)
    summarize('NFL', measure(int(sys.argv[1]) if len(sys.argv) > 1 else 2))
