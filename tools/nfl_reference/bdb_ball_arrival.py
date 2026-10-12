"""Where the ball arrives along the receiver's run, and how often it is caught there (2026-10-11, the drops on air). NFL
Big Data Bowl 2021 (2018 passing: the ball tracked to its arrival), licensed, local reference only; the sim side is the
pitch-and-catch drill (`tools/viewer/pass_drills.py`).

At the arrival (the `pass_arrived` event, else the first catch / incompletion / interception event) the target is the
offensive player nearest the ball (no target column); the ball's offset from him is split ALONG his run (+ ahead of him)
and ACROSS it, with his heading read twice: at the arrival, and HEADING_LEAD frames before it (before he has adjusted to
the ball). Reported for receivers moving over MOVING yd/s: where balls arrive, and -- for throws with no defender near
him (OPEN_YARDS) and the ball within REACH of him -- how often they are caught at each spot.
⚠️ HEIGHT IS NOT TRACKED (2-D tracking): high and low balls cannot be measured here.
Usage: python tools/nfl_reference/bdb_ball_arrival.py [weeks]"""
import math, os, statistics as st, sys
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
ARRIVAL_EVENTS = ('pass_arrived', 'pass_outcome_caught', 'pass_outcome_incomplete', 'pass_outcome_interception')
HEADING_LEAD = 5           # frames (0.5 s) before the arrival: his line before he adjusted to the ball
MOVING = 3.0
OPEN_YARDS = 3.0
REACH = 3.0
BINS = ((-3.0, -2.0), (-2.0, -1.5), (-1.5, -1.0), (-1.0, -0.5), (-0.5, -0.25), (-0.25, 0.25), (0.25, 0.5), (0.5, 1.0),
        (1.0, 3.0))
SPEEDS = ((3.0, 5.0), (5.0, 7.0), (7.0, 12.0))
END_EVENTS = ('tackle', 'out_of_bounds', 'touchdown', 'fumble')
AFTER = 5                  # frames (0.5 s) after the arrival: what the catch cost his stride


def offsets(bx, by, tx, ty, deg):
    h = math.radians(deg)
    ex, ey = math.sin(h), math.cos(h)            # tracking `dir`: clockwise from +y
    dx, dy = bx - tx, by - ty
    return dx * ex + dy * ey, -dx * ey + dy * ex


def main(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'))
    plays = plays[plays['passResult'].isin(['C', 'I', 'IN'])]
    result = {(r.gameId, r.playId): r.passResult for r in plays.itertuples()}
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['x', 'y', 's', 'dir', 'event', 'nflId', 'frameId', 'gameId', 'playId', 'team',
                                  'position', 'playDirection'])
        for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
            res = result.get((gid, pid))
            if res is None:
                continue
            ev = p[p['event'].isin(ARRIVAL_EVENTS)]
            if ev.empty:
                continue
            arr = ev[ev['event'] == 'pass_arrived']['frameId'].min()
            arr = int(arr) if arr == arr else int(ev['frameId'].min())
            fr = p[p['frameId'] == arr]
            ball = fr[fr['team'] == 'football']
            qb = fr[fr['position'] == 'QB']
            if ball.empty or qb.empty:
                continue
            off = qb['team'].iloc[0]
            bx, by = float(ball['x'].iloc[0]), float(ball['y'].iloc[0])
            mates = fr[(fr['team'] == off) & (fr['position'] != 'QB')]
            foes = fr[(fr['team'] != off) & (fr['team'] != 'football')]
            if mates.empty or foes.empty:
                continue
            dist = ((mates['x'] - bx) ** 2 + (mates['y'] - by) ** 2) ** 0.5
            t = mates.loc[dist.idxmin()]
            tx, ty = float(t['x']), float(t['y'])
            sep = float((((foes['x'] - tx) ** 2 + (foes['y'] - ty) ** 2) ** 0.5).min())
            dR = float(dist.min())
            if t['dir'] != t['dir']:
                continue
            along, across = offsets(bx, by, tx, ty, float(t['dir']))
            before = p[(p['nflId'] == t['nflId']) & (p['frameId'] == arr - HEADING_LEAD)]
            alongB = None
            if not before.empty and before['dir'].iloc[0] == before['dir'].iloc[0] and float(before['s'].iloc[0]) > MOVING:
                alongB, _ = offsets(bx, by, tx, ty, float(before['dir'].iloc[0]))
            me = p[p['nflId'] == t['nflId']].drop_duplicates('frameId').set_index('frameId')
            sB = float(me.loc[arr - HEADING_LEAD]['s']) if (arr - HEADING_LEAD) in me.index else None
            sA = float(me.loc[arr + AFTER]['s']) if (arr + AFTER) in me.index else None
            yac = None
            if res == 'C':
                endEv = p[p['event'].isin(END_EVENTS) & (p['frameId'] > arr)]['frameId']
                if len(endEv) and int(endEv.min()) in me.index:
                    sign = -1.0 if str(p['playDirection'].iloc[0]) == 'left' else 1.0
                    yac = (float(me.loc[int(endEv.min())]['x']) - tx) * sign
            # the ball's flight direction over the last 0.2 s: the arrival frame is only good to a frame, and the ball
            # covers ~2 yd of its own line in one -- so an offset ALONG the flight is partly timing, ACROSS it is not
            prevB = p[(p['team'] == 'football') & (p['frameId'] == arr - 2)]
            flightCos = None
            if not prevB.empty:
                fx, fy = bx - float(prevB['x'].iloc[0]), by - float(prevB['y'].iloc[0])
                fn = math.hypot(fx, fy)
                if fn > 0.5:
                    h = math.radians(float(t['dir']))
                    flightCos = abs((fx * math.sin(h) + fy * math.cos(h)) / fn)
            rows.append(dict(res=res, sep=sep, dR=dR, speed=float(t['s']), along=along, across=across, alongB=alongB,
                             sBefore=sB, sAfter=sA, yac=yac, flightCos=flightCos))
        print('week %d: %d throws' % (w, len(rows)), flush=True)
    report(rows)


CROSSING = float(os.environ.get('ARRIVAL_CROSSING', '0.5'))   # |cos| flight vs run under this: it crosses his path
INLINE = float(os.environ.get('ARRIVAL_INLINE', '0.5'))       # ...over this: it comes along his run
ACROSS = ((0.0, 0.25), (0.25, 0.5), (0.5, 1.0), (1.0, 1.5), (1.5, 2.0), (2.0, 3.0))


def report(rows):
    mv = [r for r in rows if r['speed'] > MOVING]
    op = [r for r in mv if r['sep'] >= OPEN_YARDS and r['dR'] <= REACH and abs(r['along']) <= 0.5]
    print('  off to his side (|across|, the ball within half a yard of him along his run), open, within %.0f yd:' % REACH)
    for lo, hi in ACROSS:
        o = [r for r in op if lo <= abs(r['across']) < hi]
        if len(o) >= 10:
            cc = [r for r in o if r['res'] == 'C']
            yac = [r['yac'] for r in cc if r['yac'] is not None]
            print('    %4.2f to %4.2f yd wide: n %4d, caught %3.0f%%, YAC p50 %s' % (
                lo, hi, len(o), 100.0 * len(cc) / len(o), ('%.1f' % st.median(yac)) if len(yac) >= 10 else '-'))
    print('  TIMING-SAFE: ahead/behind only where the ball crosses his run (|cos| < %.1f), wide only where it comes along'
          ' it (|cos| > %.1f); open, within %.0f yd:' % (CROSSING, INLINE, REACH))
    base = [r for r in mv if r['sep'] >= OPEN_YARDS and r['dR'] <= REACH and r.get('flightCos') is not None]
    cr = [r for r in base if r['flightCos'] < CROSSING]
    for lo, hi in BINS:
        o = [r for r in cr if lo <= r['along'] < hi]
        if len(o) >= 10:
            print('    along %5.2f to %5.2f: n %4d, caught %3.0f%%' % (lo, hi, len(o), 100.0 * sum(r['res'] == 'C' for r in o) / len(o)))
    al = [r for r in base if r['flightCos'] > INLINE]
    for lo, hi in ACROSS:
        o = [r for r in al if lo <= abs(r['across']) < hi]
        if len(o) >= 10:
            print('    wide  %4.2f to %4.2f: n %4d, caught %3.0f%%' % (lo, hi, len(o), 100.0 * sum(r['res'] == 'C' for r in o) / len(o)))
    print('NFL, %d throws, %d to a receiver moving over %.0f yd/s at the arrival' % (len(rows), len(mv), MOVING))
    for key, label in (('along', 'his heading at the arrival'), ('alongB', 'his heading %.1f s before it' % (HEADING_LEAD / 10.0))):
        g = [r for r in mv if r.get(key) is not None]
        print('  where the ball arrived along his run, by %s (n %d): p25/50/75 %+.2f %+.2f %+.2f yd'
              % (label, len(g), *st.quantiles([r[key] for r in g], n=4)))
        op = [r for r in g if r['sep'] >= OPEN_YARDS and r['dR'] <= REACH]
        for lo, hi in BINS:
            b = [r for r in g if lo <= r[key] < hi]
            o = [r for r in op if lo <= r[key] < hi]
            if b:
                cells = []
                for slo, shi in SPEEDS:
                    os_ = [r for r in o if slo <= (r['sBefore'] if r['sBefore'] is not None else r['speed']) < shi]
                    cells.append('%s' % (('%3.0f%%/%-4d' % (100.0 * sum(r['res'] == 'C' for r in os_) / len(os_), len(os_)))
                                          if len(os_) >= 15 else '  -/%-4d' % len(os_)))
                cc = [r for r in o if r['res'] == 'C']
                lost = [r['sBefore'] - r['sAfter'] for r in cc if r['sBefore'] is not None and r['sAfter'] is not None]
                yac = [r['yac'] for r in cc if r['yac'] is not None]
                print('    %5.2f to %5.2f: %5d balls (%3.0f%%) | open, within %.0f yd: n %4d, caught %s | by his speed '
                      '3-5 / 5-7 / 7+: %s | caught: speed lost over the catch p50 %s, YAC p50 %s'
                      % (lo, hi, len(b), 100.0 * len(b) / len(g), REACH, len(o),
                         ('%3.0f%%' % (100.0 * sum(r['res'] == 'C' for r in o) / len(o))) if len(o) >= 10 else '  - ',
                         ' / '.join(cells), ('%+.1f' % st.median(lost)) if len(lost) >= 10 else '  - ',
                         ('%.1f' % st.median(yac)) if len(yac) >= 10 else '  - '))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or [1, 2, 3, 4])
