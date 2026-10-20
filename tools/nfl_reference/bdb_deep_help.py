"""The help over the top on a long completion, from the throw to the catch -- NFL Big Data Bowl 2021 (2018 season;
licensed, local reference only). Owner, 2026-10-19: *"lets look at deep YAC again"*. The sim's catches 20+ air yards gain
9.1 yards after against the NFL's 5.6, and at the catch its deepest defender is level with the receiver (NFL 5 yd past).

For completions caught `MIN_AIR`+ yards past the line: at `pass_forward`, the receiver who catches it (depth, speed) and
his HELP -- the defender nearest him among those deeper than him at the throw -- how far over him and across, and how fast
the help is going downfield; the seconds from the snap to the throw and in the air; then, at `pass_outcome_caught`, the
same help's place against the catch, and the yards after. `sim_deep_help.py` measures the sim the same way.
Usage: python tools/nfl_reference/bdb_deep_help.py [weeks]"""
import csv
import glob
import math
import os
import re
import statistics as st
import sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
MIN_AIR = 20.0
END = ('tackle', 'out_of_bounds', 'touchdown', 'fumble')


def help_(rx, ry, defs):
    """The defender nearest the receiver among those deeper than him: (over, across, index) or None."""
    deeper = [(i, x - rx, abs(y - ry)) for i, (x, y) in enumerate(defs) if x > rx]
    if not deeper:
        return None
    i, over, across = min(deeper, key=lambda t: math.hypot(t[1], t[2]))
    return over, across, i


def summarize(label, rows):
    if not rows:
        print(label, 'no rows')
        return
    m = lambda k: st.median(r[k] for r in rows if r.get(k) is not None)
    hp = [r for r in rows if r.get('hOver') is not None]
    print('%s: %d completions %d+ air yd | YAC mean %.1f | snap to throw p50 %.2f s, in the air %.2f s' % (
        label, len(rows), MIN_AIR, st.mean(r['yac'] for r in rows), m('tThrow'), m('tAir')))
    print('  at the throw: receiver %.1f deep at %.1f yd/s | help over him %d%% -- over %.1f, across %.1f, %.1f deep, giving ground %.1f yd/s' % (
        m('rDepth'), m('rSpeed'), 100 * len(hp) / len(rows), m('hOver'), m('hAcross'), m('hDepth'), m('hVx')))
    print('  at the catch: %.1f air yd | the help over him %.1f, across %.1f; level or under %d%% | deepest defender past him %.1f' % (
        m('air'), st.median(r['cOver'] for r in hp), st.median(r['cAcross'] for r in hp),
        100 * sum(r['cOver'] <= 0.0 for r in hp) / max(1, len(hp)), m('deepPast')))
    under = [r for r in hp if r['cOver'] <= 0.0]
    over = [r for r in hp if r['cOver'] > 0.0]
    if under and over:
        print('  help beaten: YAC %.1f (at the throw over %.1f across %.1f) | help over: YAC %.1f (over %.1f across %.1f)' % (
            st.mean(r['yac'] for r in under), st.median(r['hOver'] for r in under), st.median(r['hAcross'] for r in under),
            st.mean(r['yac'] for r in over), st.median(r['hOver'] for r in over), st.median(r['hAcross'] for r in over)))


def measure(weeks):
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
            if None in (snap, cf, tf, qb) or tf >= cf:
                return
            off = qb['team']
            sgn = -1.0 if buf[0]['playDirection'] == 'left' else 1.0
            b0 = next((r for r in frames[snap] if r['team'] == 'football'), None)
            ball = next((r for r in frames[cf] if r['team'] == 'football'), None)
            mates = [r for r in frames[cf] if r['team'] == off and r['position'] != 'QB']
            if b0 is None or ball is None or not mates:
                return
            los = float(b0['x'])
            X = lambda r: sgn * (float(r['x']) - los)
            car = min(mates, key=lambda r: math.hypot(float(r['x']) - float(ball['x']), float(r['y']) - float(ball['y'])))
            if X(car) < MIN_AIR:
                return
            rt = next((r for r in frames[tf] if r['nflId'] == car['nflId']), None)
            if rt is None:
                return
            dT = [r for r in frames[tf] if r['team'] not in (off, 'football')]
            if not dT:
                return
            h = help_(X(rt), float(rt['y']), [(X(r), float(r['y'])) for r in dT])
            end = next((f for f in sorted(frames) if f > cf and any(r['event'] in END for r in frames[f])), max(frames))
            last = next((r for r in frames[end] if r['nflId'] == car['nflId']), None)
            if last is None:
                return
            dC = [r for r in frames[cf] if r['team'] not in (off, 'football')]
            if not dT or not dC:
                return
            row = {'air': X(car), 'yac': X(last) - X(car), 'tThrow': (tf - snap) / 10.0, 'tAir': (cf - tf) / 10.0,
                   'rDepth': X(rt), 'rSpeed': float(rt['s']),
                   'deepPast': max(X(r) for r in dC) - X(car)}
            if h is not None:
                hd = dT[h[2]]
                hc = next((r for r in dC if r['nflId'] == hd['nflId']), None)
                if hc is not None:
                    vx = sgn * float(hd['s']) * math.sin(math.radians(float(hd['dir'])))
                    row.update(hOver=h[0], hAcross=h[1], hDepth=X(hd), hVx=vx,
                               cOver=X(hc) - X(car), cAcross=abs(float(hc['y']) - float(car['y'])))
            rows.append(row)

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(buf)
                cur, buf = k, []
            buf.append(r)
        flush(buf)
    return rows


def byBand(label, rows):
    summarize(label, rows)
    for lo, hi in ((20, 30), (30, 99)):
        b = [r for r in rows if lo <= r['air'] < hi]
        if b:
            print('  %d-%d air yd: n %d, YAC mean %.1f median %.1f, 10+ %.0f%%, 20+ %.0f%%' % (
                lo, hi, len(b), st.mean(r['yac'] for r in b), st.median(r['yac'] for r in b),
                100 * sum(r['yac'] >= 10 for r in b) / len(b), 100 * sum(r['yac'] >= 20 for r in b) / len(b)))


if __name__ == '__main__':
    byBand('NFL 2018', measure(int(sys.argv[1]) if len(sys.argv) > 1 else 6))
