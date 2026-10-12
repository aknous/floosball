"""The runner's line into a defender coming at him (2026-10-11, the head-on defender). NFL Big Data Bowl 2021, licensed,
local reference only; `tools/viewer/headon_line_sim.py` measures the sim the same way.

Owner, watching the replays: *"head on doesnt happen because the runner angles away from the defender which leads to
side contact or rear contact from chasing"*. For each replay-scorecard moment, from that moment on: the carrier's
heading relative to his heading at the moment, signed so + is AWAY from the side the defender was on (as
`bdb_headon_cut.py` measures his turn), at each of MARKS seconds while the play is on; his speed at the same marks; and
the closest the defender gets to him, with how far to the side of the runner's line that is (+ = on the side he turned
away from) and when.
Usage: python tools/nfl_reference/bdb_headon_line.py [weeks]"""
import json, math, os, statistics as st, sys
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from bdb_contact_break import D

STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/approach_states.jsonl'
MARKS = (0.25, 0.5, 0.75, 1.0, 1.5)
ONSET_DEG = 10.0      # he has started bending off his line: heading this far off the moment's, two samples running
CUT_RATE = 60.0       # deg/s: turning this fast over a tenth of a second is a cut, slower is a bend


def lineOf(track, dtrack, step):
    """track / dtrack: lists of (x, y, vx, vy) for the carrier and the defender at `step`-second intervals from the moment
    to the end of the play. Returns the turn and speed at each mark, and the closest approach."""
    x0, y0, vx0, vy0 = track[0]
    h0 = math.atan2(vy0, vx0)
    dx, dy = dtrack[0][0] - x0, dtrack[0][1] - y0
    away = -1.0 if (math.cos(h0) * dy - math.sin(h0) * dx) > 0.0 else 1.0     # + away from the side he is on
    turns, speeds = [], []
    for m in MARKS:
        k = int(round(m / step))
        if k < len(track):
            x, y, vx, vy = track[k]
            sp = math.hypot(vx, vy)
            h = math.atan2(vy, vx) if sp > 0.5 else h0
            turns.append(math.degrees((h - h0 + math.pi) % (2.0 * math.pi) - math.pi) * away)
            speeds.append(sp)
        else:
            turns.append(None)
            speeds.append(None)
    onset = None
    for k in range(1, len(track) - 1):
        hs = []
        for x, y, vx, vy in (track[k], track[k + 1]):
            sp = math.hypot(vx, vy)
            hs.append(abs(math.degrees((math.atan2(vy, vx) - h0 + math.pi) % (2.0 * math.pi) - math.pi)) if sp > 0.5 else 0.0)
        if min(hs) >= ONSET_DEG:
            onset = k * step
            break
    best, at, side = 99.0, None, None
    for k, ((x, y, _vx, _vy), (ex, ey, _evx, _evy)) in enumerate(zip(track, dtrack)):
        d = math.hypot(ex - x, ey - y)
        if d < best:
            best, at = d, k * step
            # where he is across the runner's ORIGINAL line, + on the side the runner turned away from (his own side)
            side = (math.cos(h0) * (ey - y) - math.sin(h0) * (ex - x)) * -away
    # how he turns on the way in: his heading rate tenth by tenth, from the moment to first contact (the defender within a
    # yard) or 1.5 s -- before anybody's hands are on him, so it is his steering and nothing knocking him about
    touch = next((k for k, ((x, y, _a, _b), (ex, ey, _c, _d)) in enumerate(zip(track, dtrack))
                  if math.hypot(ex - x, ey - y) <= 1.0), None)
    upto = min(len(track) - 1, int(round(1.5 / step)), touch if touch is not None else 10 ** 6)
    rates, hs, lat = [], [], []
    for x, y, vx, vy in track[:upto + 1]:
        hs.append((math.degrees(math.atan2(vy, vx)), math.hypot(vx, vy)) if math.hypot(vx, vy) > 1.0 else None)
    for h1, h2 in zip(hs, hs[1:]):
        if h1 is not None and h2 is not None:
            w = abs((h2[0] - h1[0] + 180.0) % 360.0 - 180.0) / step
            rates.append(w)
            lat.append(0.5 * (h1[1] + h2[1]) * math.radians(w))      # sideways acceleration: speed x turn rate
    cuts, inCut = 0, False
    for r in rates:
        if r >= CUT_RATE and not inCut:
            cuts += 1
        inCut = r >= CUT_RATE
    return dict(turns=turns, speeds=speeds, closest=best, closestAt=at, closestSide=side, onset=onset, rates=rates, lat=lat,
                cuts=cuts, maxRate=max(rates) if rates else None,
                onsetBeforeMeet=(at - onset) if (onset is not None and at is not None and best <= 1.5) else None)


def summarize(rows, label):
    print(label)
    for kind in ('headon', 'side', 'behind'):
        g = [r for r in rows if r['kind'] == kind]
        if len(g) < 10:
            continue
        cells = []
        for i, m in enumerate(MARKS):
            t = [r['turns'][i] for r in g if r['turns'][i] is not None]
            if len(t) >= 10:
                q = st.quantiles(t, n=4)
                cells.append('%.2fs %+.0f (%+.0f..%+.0f)' % (m, st.median(t), q[0], q[2]))
        print('  %-6s n %4d  turn away from him, p50 (p25..p75): %s' % (kind, len(g), ' | '.join(cells)))
        sp = ['%.1f' % st.median([r['speeds'][i] for r in g if r['speeds'][i] is not None])
              for i in range(len(MARKS)) if sum(r['speeds'][i] is not None for r in g) >= 10]
        print('         speed at the marks: %s yd/s' % ' / '.join(sp))
        on = [r['onset'] for r in g if r['onset'] is not None]
        bm = [r['onsetBeforeMeet'] for r in g if r['onsetBeforeMeet'] is not None]
        print('         starts bending off his line (%.0f deg) p25/50/75 %.1f %.1f %.1f s after the moment, %3.0f%% never'
              ' | of those meeting within 1.5 yd, that is %.2f s before the meeting (p50)'
              % (ONSET_DEG, *st.quantiles(on, n=4), 100.0 * (len(g) - len(on)) / len(g), st.median(bm) if bm else 0.0))
        if any(r.get('sinceCatch') is not None for r in g):
            for lo, hi in ((0.0, 0.5), (0.5, 1.0), (1.0, 99.0)):
                h = [r for r in g if r.get('sinceCatch') is not None and lo <= r['sinceCatch'] < hi]
                o = [r['onset'] for r in h if r['onset'] is not None]
                if len(o) >= 10:
                    print('         moment %.1f-%.1f s after the catch: n %4d, starts bending at %.1f s p50 (%3.0f%% never),'
                          ' turn at 0.5 s %+.0f' % (lo, min(hi, 9.9), len(h), st.median(o), 100.0 * (len(h) - len(o)) / len(h),
                                                   st.median(r['turns'][1] for r in h if r['turns'][1] is not None)))
        rr = [x for r in g for x in r['rates']]
        if rr:
            q = st.quantiles(rr, n=10)
            print('         turning on the way in (deg/s, every tenth): p50 %.0f, p75 %.0f, p90 %.0f | share of tenths at a cut '
                  '(%d+) %.0f%% | cuts per play: none %.0f%%, one %.0f%%, two+ %.0f%% | fastest turn p50 %.0f'
                  % (st.median(rr), st.quantiles(rr, n=4)[2], q[8], CUT_RATE, 100.0 * sum(x >= CUT_RATE for x in rr) / len(rr),
                     100.0 * sum(r['cuts'] == 0 for r in g) / len(g), 100.0 * sum(r['cuts'] == 1 for r in g) / len(g),
                     100.0 * sum(r['cuts'] >= 2 for r in g) / len(g),
                     st.median(r['maxRate'] for r in g if r['maxRate'] is not None)))
        la = [x for r in g for x in r['lat']]
        if la:
            q = st.quantiles(la, n=10)
            print('         sideways acceleration on the way in (yd/s^2, every tenth): p50 %.1f, p75 %.1f, p90 %.1f, p95 %.1f'
                  ' | each play\'s hardest p50 %.1f'
                  % (st.median(la), st.quantiles(la, n=4)[2], q[8], st.quantiles(la, n=20)[18],
                     st.median(max(r['lat']) for r in g if r['lat'])))
        cl = [r['closest'] for r in g]
        print('         closest he gets p25/50/75 %.2f %.2f %.2f yd, at %.2f s p50 | within a yard %3.0f%% | across the '
              'runner\'s first line there p50 %+.1f yd (+ on his own side)'
              % (*st.quantiles(cl, n=4), st.median(r['closestAt'] for r in g), 100.0 * sum(c <= 1.0 for c in cl) / len(g),
                 st.median(r['closestSide'] for r in g)))


def main(weeks):
    want = {}
    for line in open(STATES):
        s = json.loads(line)
        if s.get('kind') in ('headon', 'side', 'behind') and s['week'] in weeks and s['drive'] >= 1.0:
            want.setdefault((s['gameId'], s['playId']), []).append(s)
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['x', 'y', 's', 'dir', 'event', 'nflId', 'frameId', 'gameId', 'playId'])
        for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
            if (gid, pid) not in want:
                continue
            ev = p[p['event'].notna()]
            endEv = ev[ev['event'].isin(['tackle', 'out_of_bounds', 'touchdown'])]
            if endEv.empty:
                continue
            end = int(endEv['frameId'].min())
            caught = ev[ev['event'] == 'pass_outcome_caught']['frameId']
            catch = int(caught.min()) if len(caught) else None
            for s in want[(gid, pid)]:
                car = p[p['nflId'] == s['carrier']].set_index('frameId')
                dfd = p[p['nflId'] == s['defender']].set_index('frameId')
                start = end - int(round(s['seconds'] * 10))
                frames = [f for f in range(start, end + 1) if f in car.index and f in dfd.index]
                if not frames or frames[0] != start:
                    continue

                def tr(t, f):
                    r = t.loc[f]
                    th = math.radians(float(r['dir']))
                    return (float(r['x']), float(r['y']), float(r['s']) * math.sin(th), float(r['s']) * math.cos(th))
                frames = [f for f in frames if f - start == frames.index(f)]     # stop at the first missing frame
                row = lineOf([tr(car, f) for f in frames], [tr(dfd, f) for f in frames], 0.1)
                row.update(kind=s['kind'], gameId=int(gid), playId=int(pid),
                           sinceCatch=(start - catch) / 10.0 if catch is not None else None)
                rows.append(row)
    summarize(rows, 'NFL, from the moment:')
    return rows


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 9)))
