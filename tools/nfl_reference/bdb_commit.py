"""NFL Big Data Bowl 2021 (licensed, local reference only): when a defender in front of a runner COMMITS to a side, and
how often he guesses wrong.

Owner, 2026-10-09: *"defenders probably expect the runner will cut one way or the other. its like in soccer with
penalty shots ... the keeper has to be ready to move either direction and is reading the runner on which way to commit
to"*. For each completed pass: the FIRST defender to be in front of the catcher (bearing off his heading under 60 deg)
within START_YARDS with the runner closing on him. The axis is the line from that defender to the runner at that moment
and its perpendicular ACROSS. Followed until they are closest (or the whistle):
- he COMMITS at the first frame his velocity ACROSS reaches COMMIT_SPEED one way and holds that sign for HOLD frames,
  AFTER having been READY -- across at under READY_SPEED, balanced on his feet -- so the motion he arrived with (a
  pursuit angle, a coverage drop) does not count as a read: the distance between them then, and how long before they
  are closest. ⚠️ Without the ready condition most "commits" registered at the encounter's start (~7 yd) and were wrong
  48% of the time -- the motion he came in with, not a read;
- the runner PASSES on the side of him he is on, across the axis, where they are closest -- read only when they were at
  least PASS_YARDS apart there (a man who ran into him did not pass on a side);
- WRONG: he committed one way and the runner passed the other.
Two thresholds, so the answer does not hinge on one. Usage: python tools/nfl_reference/bdb_commit.py [weeks]"""
import math, os, statistics as st, sys
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
START_YARDS = 8.0
RUN_MIN = 3.0
COMMIT_SPEEDS = (1.5, 2.5)
HOLD = 2                 # frames (0.2 s)
READY_SPEED = 1.0        # yd/s across: balanced, not yet going either way
PASS_YARDS = 1.0


def vel(s, d):
    th = math.radians(d) if d == d else 0.0
    return s * math.sin(th), s * math.cos(th)


def main(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'), usecols=['gameId', 'playId', 'passResult'])
    keep = {(r.gameId, r.playId) for r in plays.itertuples() if r.passResult == 'C'}
    rows = []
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
            frames = [fr for fr in range(int(catch), int(end) + 1) if fr in car.index]
            start = None
            for fr in frames:
                c = car.loc[fr]
                cvx, cvy = vel(float(c['s']), float(c['dir']))
                sp = math.hypot(cvx, cvy)
                if sp < RUN_MIN:
                    continue
                g = dfn[dfn['frameId'] == fr]
                for r in g.itertuples():
                    dx, dy = r.x - c['x'], r.y - c['y']
                    dd = math.hypot(dx, dy)
                    if dd < 1e-6 or dd > START_YARDS:
                        continue
                    if (dx * cvx + dy * cvy) / (dd * sp) < math.cos(math.radians(60)):
                        continue
                    if start is None or dd < start[1]:
                        start = (fr, dd, int(r.nflId), dx, dy)
                if start is not None:
                    break
            if start is None:
                continue
            fr0, d0, did, dx0, dy0 = start
            ux, uy = -dx0 / d0, -dy0 / d0                      # from him to the runner
            nx, ny = -uy, ux                                    # across
            me = dfn[dfn['nflId'] == did].set_index('frameId').sort_index()
            track = []
            for fr in frames:
                if fr < fr0 or fr not in me.index:
                    continue
                c, m = car.loc[fr], me.loc[fr]
                rx, ry = c['x'] - m['x'], c['y'] - m['y']
                mvx, mvy = vel(float(m['s']), float(m['dir']))
                track.append((fr, math.hypot(rx, ry), rx * nx + ry * ny, mvx * nx + mvy * ny, float(m['s'])))
            if len(track) < 4:
                continue
            k = min(range(len(track)), key=lambda i: track[i][1])
            closest = track[k]
            passed = None if closest[1] < PASS_YARDS else (1 if closest[2] > 0 else -1)
            row = {'closest': closest[1], 'passed': passed, 'start': d0}
            for thr in COMMIT_SPEEDS:
                commit, ready = None, False
                for i in range(k + 1):
                    v = track[i][3]
                    if abs(v) < READY_SPEED:
                        ready = True
                    if not ready or abs(v) < thr:
                        continue
                    sign = 1 if v > 0 else -1
                    if all(i + h <= k and track[i + h][3] * sign >= thr for h in range(HOLD)):
                        commit = (track[i][1], (track[k][0] - track[i][0]) / 10.0, sign, track[i][4],
                                  track[max(0, i - 3)][4])
                        break
                row[thr] = commit
            rows.append(row)
        print('  week %d: %d encounters' % (w, len(rows)), flush=True)

    print('\n== the first defender in front of the catcher within %.0f yd: %d encounters' % (START_YARDS, len(rows)))
    sided = [r for r in rows if r['passed'] is not None]
    print('   runner passed him on a side (closest >= %.0f yd): %d   ran into him: %d' % (
        PASS_YARDS, len(sided), len(rows) - len(sided)))
    for thr in COMMIT_SPEEDS:
        com = [r for r in sided if r[thr] is not None]
        if len(com) < 10:
            continue
        dist = [r[thr][0] for r in com]
        lead = [r[thr][1] for r in com]
        wrong = sum(1 for r in com if r[thr][2] != r['passed'])
        qd, ql = st.quantiles(dist, n=4), st.quantiles(lead, n=4)
        print('   commit at %.1f yd/s across, from ready: %d of %d committed (%.0f%%)' % (thr, len(com), len(sided),
                                                                         100.0 * len(com) / len(sided)))
        print('      distance to the runner when he committed: p25 %.1f  p50 %.1f  p75 %.1f yd' % tuple(qd))
        print('      seconds before they were closest:          p25 %.1f  p50 %.1f  p75 %.1f s' % tuple(ql))
        print('      committed to the WRONG side: %d of %d (%.0f%%)' % (wrong, len(com), 100.0 * wrong / len(com)))
        print('      his speed when he committed: p25 %.1f  p50 %.1f  p75 %.1f yd/s;  0.3 s before: p50 %.1f' % (
            *st.quantiles([r[thr][3] for r in com], n=4), st.median([r[thr][4] for r in com])))
        for lo, hi in ((0, 2), (2, 3), (3, 4), (4, 8.01)):
            g = [r for r in com if lo <= r[thr][0] < hi]
            if len(g) >= 15:
                print('        committed %.0f-%.0f yd away: n %4d  wrong %3.0f%%' % (
                    lo, hi, len(g), 100.0 * sum(1 for r in g if r[thr][2] != r['passed']) / len(g)))
    ran = [r for r in rows if r['passed'] is None]
    for thr in COMMIT_SPEEDS:
        print('   ran into him, he had committed (%.1f): %d of %d' % (thr, sum(1 for r in ran if r[thr]), len(ran)))


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else '1-4'
    weeks = list(range(int(arg.split('-')[0]), int(arg.split('-')[1]) + 1)) if '-' in arg else [int(arg)]
    main(weeks)
