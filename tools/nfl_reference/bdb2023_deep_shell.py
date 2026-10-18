"""How deep the deep defenders are, by coverage, at the snap and at the throw -- NFL 2021 weeks 1-8 (Big Data Bowl 2023,
licensed, local reference only; PFF's coverage label). Owner, 2026-10-18, the breakaways: at the throw the sim's deepest
defender is 3-6 yards shallower than the NFL's and it has 1.6 men 12+ deep against 2.5.

For each dropback that reaches `pass_forward`: the depths past the line of the four deepest defenders at the snap and at
the throw, and the seconds between. `sim_deep_shell.py` measures the sim the same way by its own calls.
Usage: python tools/nfl_reference/bdb2023_deep_shell.py [weeks]"""
import csv
import glob
import os
import re
import sys
import collections
import statistics as st

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023'
TIMES = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)
NAMES = {'Cover-3': 'cover3', 'Cover-1': 'cover1', 'Cover-2': 'cover2', 'Quarters': 'cover4', 'Cover-6': 'cover4',
         '2-Man': 'cover2man'}


def summarize(label, rows):
    print(label)
    for cov in ('cover3', 'cover1', 'cover4', 'cover2', 'cover2man'):
        g = [r for r in rows if r['cov'] == cov]
        if len(g) < 15:
            continue
        snap = [st.median(r['snap'][k] for r in g) for k in range(4)]
        thr = [st.median(r['throw'][k] for r in g) for k in range(4)]
        print('  %-9s n %4d | throw at %.2f s | deepest four at the snap %s | at the throw %s' % (
            cov, len(g), st.median(r['secs'] for r in g), ' '.join('%4.1f' % v for v in snap), ' '.join('%4.1f' % v for v in thr)))
        line = []
        for t in TIMES:
            v = [r['path'][t] for r in g if t in r.get('path', {})]
            if len(v) >= 10:
                line.append('%.1fs %4.1f/%4.1f' % (t, st.median(x[0] for x in v), st.median(x[1] for x in v)))
        print('            deepest / second-deepest over time: ' + ' | '.join(line))


def measure(weeks=8):
    cov = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        if r['pff_passCoverage'] in NAMES:
            cov[(r['gameId'], r['playId'])] = (NAMES[r['pff_passCoverage']], r['possessionTeam'])
    rows = []
    files = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
    for w in files[:weeks]:
        cur, buf = None, []

        def flush(k, buf):
            if k not in cov:
                return
            name, off = cov[k]
            frames = collections.defaultdict(list)
            for r in buf:
                frames[int(r['frameId'])].append(r)
            snap = next((f for f in sorted(frames) if any(r['event'] in ('ball_snap', 'autoevent_ballsnap') for r in frames[f])), None)
            fwd = next((f for f in sorted(frames) if any(r['event'] == 'pass_forward' for r in frames[f])), None)
            if snap is None or fwd is None:
                return
            ball = next((r for r in frames[snap] if r['team'] == 'football'), None)
            if ball is None:
                return
            sgn = -1.0 if buf[0]['playDirection'] == 'left' else 1.0
            los = float(ball['x'])

            def deepest(f):
                d = sorted((sgn * (float(r['x']) - los) for r in frames[f] if r['team'] not in (off, 'football')), reverse=True)
                return d[:4] if len(d) >= 4 else None
            a, b = deepest(snap), deepest(fwd)
            if a and b:
                path = {}
                for t in TIMES:
                    f = snap + int(round(t * 10))
                    if f <= fwd and f in frames:
                        d = deepest(f)
                        if d:
                            path[t] = (d[0], d[1])
                rows.append({'cov': name, 'snap': a, 'throw': b, 'secs': (fwd - snap) / 10.0, 'path': path})

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(cur, buf)
                cur, buf = k, []
            buf.append(r)
        flush(cur, buf)
    return rows


if __name__ == '__main__':
    summarize('NFL', measure(int(sys.argv[1]) if len(sys.argv) > 1 else 8))
