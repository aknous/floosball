"""NFL Big Data Bowl 2021 (licensed, local reference only): the juke, after the catch.

Owner, 2026-10-09: *"can you tell by the NFL data how close a runner is to a defender when they juke?"* -- and the
mirroring the Tackle skill is to get: how a defender in front follows the runner's lateral motion, and how late.

A JUKE here is a quick reversal of the carrier's lateral velocity: across the runner's own line of travel (his
heading REVERSE_LOOK s before the reversal), lateral speed at least LATERAL_MIN one way at REVERSE_LOOK s before and
at least LATERAL_MIN the other way REVERSE_LOOK s after, while running at least RUN_MIN. At the reversal: the nearest
defender in FRONT of him (bearing off his heading under 60 deg) within LOOK_YARDS -- how far, how fast closing --
and whether that man gets within CONTACT_YARDS of the carrier in the next BEAT_SECONDS (not beaten) or not (beaten).

MIRRORING: for every frame with a defender in front within MIRROR_YARDS, the defender's lateral velocity against the
carrier's lateral velocity LAG seconds earlier, both ACROSS THE LINE BETWEEN THEM (the axis a man mirrors on; across
the carrier's own heading his lateral speed is zero by definition): the lag with the strongest correlation is how late
he follows, and the slope how fully.
Usage: python tools/nfl_reference/bdb_juke.py [weeks]"""
import collections, math, os, statistics as st, sys
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
LATERAL_MIN = 1.5        # yd/s across his line, each way
RUN_MIN = 3.0            # yd/s: he is running, not standing
REVERSE_LOOK = 3         # frames (0.3 s) either side of the reversal
LOOK_YARDS = 8.0
CONTACT_YARDS = 1.0
BEAT_SECONDS = 1.0
MIRROR_YARDS = 6.0
LAGS = tuple(range(0, 11))     # frames, to a second
PROFILE = tuple(range(-8, 9))  # frames either side of the reversal, for the shape of the move


def vel(r):
    th = math.radians(float(r['dir'])) if r['dir'] == r['dir'] else 0.0
    return float(r['s']) * math.sin(th), float(r['s']) * math.cos(th)


def main(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'), usecols=['gameId', 'playId', 'passResult'])
    keep = {(r.gameId, r.playId) for r in plays.itertuples() if r.passResult == 'C'}
    jukes, mirror = [], collections.defaultdict(list)
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w),
                         usecols=['x', 'y', 's', 'dir', 'event', 'nflId', 'frameId', 'gameId', 'playId', 'team',
                                  'position'])
        for (gid, pid), p in df.groupby(['gameId', 'playId'], sort=False):
            if (gid, pid) not in keep:
                continue
            ev = p[p['event'].notna()]
            catch = ev[ev['event'] == 'pass_outcome_caught']['frameId'].min()
            end = ev[ev['event'].isin(['tackle', 'out_of_bounds', 'touchdown'])]['frameId'].min()
            if pd.isna(catch) or pd.isna(end):
                continue
            ball = p[(p['team'] == 'football') & (p['frameId'] == catch)]
            ppl = p[p['nflId'].notna()]
            at = ppl[ppl['frameId'] == catch]
            off = at[at['position'] == 'QB']['team']
            if ball.empty or at.empty or off.empty:
                continue
            off = off.iloc[0]
            bx, by = float(ball['x'].iloc[0]), float(ball['y'].iloc[0])
            mine = at[at['team'] == off]
            cid = mine.loc[((mine['x'] - bx) ** 2 + (mine['y'] - by) ** 2).idxmin(), 'nflId']
            car = ppl[ppl['nflId'] == cid].set_index('frameId').sort_index()
            dfn = ppl[ppl['team'] != off]
            byFrame = {fr: g for fr, g in dfn.groupby('frameId')}
            frames = [fr for fr in range(int(catch), int(end) + 1) if fr in car.index]
            cv = {fr: vel(car.loc[fr]) for fr in frames}
            cp = {fr: (float(car.loc[fr]['x']), float(car.loc[fr]['y'])) for fr in frames}

            def front(fr, hx, hy, within):
                g = byFrame.get(fr)
                if g is None:
                    return None
                x, y = cp[fr]
                best = None
                for r in g.itertuples():
                    dx, dy = r.x - x, r.y - y
                    dd = math.hypot(dx, dy)
                    if dd < 1e-6 or dd > within:
                        continue
                    if (dx * hx + dy * hy) / dd < math.cos(math.radians(60)):
                        continue
                    if best is None or dd < best[0]:
                        best = (dd, r)
                return best

            # the mirroring: defender lateral velocity vs carrier lateral velocity LAG frames earlier
            for fr in frames:
                vx, vy = cv[fr]
                sp = math.hypot(vx, vy)
                if sp < RUN_MIN:
                    continue
                hx, hy = vx / sp, vy / sp
                f = front(fr, hx, hy, MIRROR_YARDS)
                if f is None:
                    continue
                dd, d = f
                x, y = cp[fr]
                ux, uy = (x - d.x) / dd, (y - d.y) / dd        # the line from him to the carrier
                nx, ny = -uy, ux                                # across it
                th = math.radians(d.dir) if d.dir == d.dir else 0.0
                dlat = (d.s * math.sin(th)) * nx + (d.s * math.cos(th)) * ny
                for lag in LAGS:
                    if fr - lag in cv:
                        cvx, cvy = cv[fr - lag]
                        mirror[lag].append((cvx * nx + cvy * ny, dlat))
            # the jukes
            for i, fr in enumerate(frames):
                a, b = fr - REVERSE_LOOK, fr + REVERSE_LOOK
                if a not in cv or b not in cv:
                    continue
                # his line THROUGH the move: the average of the way he was going before it and after it (his own
                # heading before it has no lateral speed by definition)
                vx, vy = (cv[a][0] + cv[b][0]) / 2.0, (cv[a][1] + cv[b][1]) / 2.0
                sp = math.hypot(vx, vy)
                if sp < RUN_MIN:
                    continue
                hx, hy = vx / sp, vy / sp
                latA = cv[a][0] * -hy + cv[a][1] * hx
                latB = cv[b][0] * -hy + cv[b][1] * hx
                latNow = cv[fr][0] * -hy + cv[fr][1] * hx
                latPrev = cv[fr - 1][0] * -hy + cv[fr - 1][1] * hx if fr - 1 in cv else latNow
                if not (abs(latA) >= LATERAL_MIN and abs(latB) >= LATERAL_MIN and latA * latB < 0):
                    continue
                if latPrev * latNow > 0:
                    continue                                # the reversal frame itself
                f = front(fr, hx, hy, LOOK_YARDS)
                if f is None:
                    continue
                dd, d = f
                x, y = cp[fr]
                dvx, dvy = vel(d._asdict() if hasattr(d, '_asdict') else d)
                closing = ((dvx - cv[fr][0]) * (x - d.x) + (dvy - cv[fr][1]) * (y - d.y)) / max(1e-6, dd)
                touched = False
                for fr2 in range(fr, fr + int(BEAT_SECONDS * 10) + 1):
                    g = byFrame.get(fr2)
                    if g is None or fr2 not in cp:
                        continue
                    m = g[g['nflId'] == d.nflId]
                    if not m.empty and math.hypot(float(m['x'].iloc[0]) - cp[fr2][0],
                                                  float(m['y'].iloc[0]) - cp[fr2][1]) <= CONTACT_YARDS:
                        touched = True
                        break
                low = min(math.hypot(*cv[f2]) for f2 in range(a, b + 1) if f2 in cv)
                before = math.hypot(*cv[a])
                # the shape of the move: lateral speed at each frame around the reversal, the fake side negative, and
                # speed along his line through it
                sign = -1.0 if latA > 0 else 1.0
                prof = {k: (sign * (cv[fr + k][0] * -hy + cv[fr + k][1] * hx), cv[fr + k][0] * hx + cv[fr + k][1] * hy)
                        for k in PROFILE if fr + k in cv}
                jukes.append(dict(dist=dd, closing=closing, speed=sp, beat=not touched, low=low, before=before,
                                  after=math.hypot(*cv[b]), prof=prof))
        print('  week %d: %d jukes' % (w, len(jukes)), flush=True)

    print('\n== jukes after the catch with a defender in front within %.0f yd: %d' % (LOOK_YARDS, len(jukes)))
    ds = [j['dist'] for j in jukes]
    q = st.quantiles(ds, n=10)
    print('   distance to him at the reversal: p10 %.1f  p25 %.1f  p50 %.1f  p75 %.1f  p90 %.1f yd' % (
        q[0], q[1], q[4], q[6], q[8]))
    sp = [j['speed'] for j in jukes]
    print('   runner speed going into it: p25 %.1f  p50 %.1f  p75 %.1f yd/s' % tuple(st.quantiles(sp, n=4)))
    print('   speed 0.3 s before the reversal: p25 %.1f  p50 %.1f  p75 %.1f yd/s' % tuple(
        st.quantiles([j['before'] for j in jukes], n=4)))
    print('   LOWEST speed through the move:   p10 %.1f  p25 %.1f  p50 %.1f  p75 %.1f yd/s' % (
        st.quantiles([j['low'] for j in jukes], n=10)[0], *st.quantiles([j['low'] for j in jukes], n=4)))
    print('   speed 0.3 s after:               p25 %.1f  p50 %.1f  p75 %.1f yd/s' % tuple(
        st.quantiles([j['after'] for j in jukes], n=4)))
    for lo, hi in ((0, 2), (2, 3.5), (3.5, 5), (5, 20)):
        g = [j for j in jukes if lo <= j['low'] < hi]
        if len(g) >= 20:
            print('     slowed to %.1f-%.1f yd/s: n %4d  the man never got within a yard in the next second %3.0f%%' % (
                lo, hi, len(g), 100.0 * sum(j['beat'] for j in g) / len(g)))
    print('   the move, frame by frame (lateral speed, the fake side negative; speed along his line):')
    for k in PROFILE:
        lat = [j['prof'][k][0] for j in jukes if k in j['prof']]
        al = [j['prof'][k][1] for j in jukes if k in j['prof']]
        if len(lat) >= 20:
            ql, qa = st.quantiles(lat, n=4), st.quantiles(al, n=4)
            print('     %+.1f s: lateral p25 %+.1f  p50 %+.1f  p75 %+.1f   along p50 %.1f' % (k / 10.0, ql[0], ql[1], ql[2], qa[1]))
    rate = [(j['prof'][1][0] - j['prof'][-1][0]) / 0.2 for j in jukes if 1 in j['prof'] and -1 in j['prof']]
    print('   lateral acceleration through the reversal (+-0.1 s): p25 %.1f  p50 %.1f  p75 %.1f yd/s2' % tuple(
        st.quantiles(rate, n=4)))
    cl = [j['closing'] for j in jukes]
    print('   closing speed: p25 %.1f  p50 %.1f  p75 %.1f yd/s' % tuple(st.quantiles(cl, n=4)))
    for lo, hi in ((0, 2), (2, 3), (3, 4), (4, 6), (6, 8.01)):
        g = [j for j in jukes if lo <= j['dist'] < hi]
        if len(g) >= 20:
            print('   %3.0f-%-3.0f yd away: n %4d  he never got within a yard in the next second %3.0f%%' % (
                lo, hi, len(g), 100.0 * sum(j['beat'] for j in g) / len(g)))
    print('\n== mirroring: defender lateral velocity vs the carrier\'s LAG earlier (defender in front within %.0f yd)'
          % MIRROR_YARDS)
    for lag in LAGS:
        pts = mirror[lag]
        if len(pts) < 50:
            continue
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        mx, my = st.mean(xs), st.mean(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        syy = sum((y - my) ** 2 for y in ys)
        r = sxy / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else 0.0
        print('   lag %.1f s: n %6d  correlation %+.2f  slope %+.2f' % (lag / 10.0, len(pts), r, sxy / sxx if sxx else 0))


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else '1-4'
    weeks = list(range(int(arg.split('-')[0]), int(arg.split('-')[1]) + 1)) if '-' in arg else [int(arg)]
    main(weeks)
