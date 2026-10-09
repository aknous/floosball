"""NFL Big Data Bowl 2021 (licensed, local reference only): a lone defender against a runner in space -- how often he
gets to him at all, by where he starts.

Owner, 2026-10-09: *"go ahead with getting a hand on him"*. In the tackle drill a lone defender starts 5 / 8 / 12 yd
from the carrier, straight ahead or 30 / 45 deg off his line, and in 12 of 18 reps never gets a hand on him. Whether
that is wrong depends on how often a lone NFL defender starting there gets to a runner who has the field to use.

For every frame after the catch with the carrier running at least RUN_MIN: the nearest defender at DISTANCES (+-
BAND_YARDS) and bearing off the carrier's heading in ANGLES (+- BAND_DEG) -- a man approaching, not trailing -- with
NO OTHER defender within ALONE_YARDS of the carrier. Outcome: does THAT defender get within CONTACT_YARDS (centres,
`bdb_contact_break_factors.py`'s contact) in the next HORIZON seconds, before the play ends? One frame per (play,
defender, band) -- the first that qualifies -- so a long approach is not counted twenty times.
Usage: python tools/nfl_reference/bdb_one_on_one.py [weeks, e.g. 1-8]"""
import collections, math, os, sys
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
RUN_MIN = 3.0
DISTANCES = (5.0, 8.0, 12.0)
BAND_YARDS = 1.0
ANGLES = (0.0, 30.0, 45.0)
BAND_DEG = 10.0
ALONE_YARDS = 12.0
CONTACT_YARDS = 1.0
HORIZON = 4.0


def vel(r):
    th = math.radians(float(r.dir)) if r.dir == r.dir else 0.0
    return float(r.s) * math.sin(th), float(r.s) * math.cos(th)


def main(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'), usecols=['gameId', 'playId', 'passResult'])
    keep = {(r.gameId, r.playId) for r in plays.itertuples() if r.passResult == 'C'}
    out = collections.defaultdict(list)              # (dist, ang) -> [reached?]
    speeds = collections.defaultdict(list)
    motion = collections.defaultdict(list)          # (dist, frames on) -> (runner speed, runner across, defender speed)
    sideline = collections.defaultdict(list)        # dist -> (yards to the sideline on his escape side, reached?)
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
            car = {r.frameId: r for r in ppl[ppl['nflId'] == cid].itertuples()}
            byFrame = collections.defaultdict(list)
            pos = collections.defaultdict(dict)
            for r in ppl[ppl['team'] != off].itertuples():
                byFrame[r.frameId].append(r)
                pos[r.nflId][r.frameId] = (r.x, r.y)
            done = set()
            for fr in range(int(catch) + 1, int(end) + 1):
                c = car.get(fr)
                if c is None:
                    continue
                cvx, cvy = vel(c)
                sp = math.hypot(cvx, cvy)
                if sp < RUN_MIN:
                    continue
                ds = sorted(((math.hypot(r.x - c.x, r.y - c.y), r) for r in byFrame.get(fr, ())), key=lambda t: t[0])
                if not ds:
                    continue
                dd, d = ds[0]
                if len(ds) > 1 and ds[1][0] <= ALONE_YARDS:
                    continue                                   # somebody else is close: not one on one
                b = math.degrees(math.acos(max(-1.0, min(1.0, ((d.x - c.x) * cvx + (d.y - c.y) * cvy) / (dd * sp)))))
                for D0 in DISTANCES:
                    if abs(dd - D0) > BAND_YARDS:
                        continue
                    for A0 in ANGLES:
                        if abs(b - A0) > BAND_DEG or (d.nflId, D0, A0) in done:
                            continue
                        done.add((d.nflId, D0, A0))
                        got = False
                        for f2 in range(fr, min(int(end), fr + int(HORIZON * 10)) + 1):
                            cc, dp = car.get(f2), pos[d.nflId].get(f2)
                            if cc is not None and dp is not None and math.hypot(cc.x - dp[0], cc.y - dp[1]) <= CONTACT_YARDS:
                                got = True
                                break
                        out[(D0, A0)].append(got)
                        speeds[(D0, A0)].append(sp)
                        # the sideline on his ESCAPE side -- away from the defender (the near one when he is head on)
                        across = (d.x - c.x) * -cvy / sp + (d.y - c.y) * cvx / sp
                        toLeft, toRight = 53.3 - c.y, c.y                # field y runs 0..53.3
                        # his left (+y when he runs +x) is the side the across vector points at with cvx > 0
                        leftIsDefender = (across > 0) == (cvx >= 0)
                        if abs(across) < 1.0:
                            escape = min(toLeft, toRight)
                        else:
                            escape = toRight if leftIsDefender else toLeft
                        sideline[D0].append((escape, got))
                        # both men over the next second: the runner's speed and how much of it goes across his
                        # starting line, the defender's speed (the shape a drill rep should have)
                        for k in (5, 10):
                            cc = car.get(fr + k)
                            dm = [r for r in byFrame.get(fr + k, ()) if r.nflId == d.nflId]
                            if cc is not None:
                                vx2, vy2 = vel(cc)
                                motion[(D0, k)].append((math.hypot(vx2, vy2),
                                                        abs(vx2 * -cvy / sp + vy2 * cvx / sp),
                                                        float(dm[0].s) if dm else None))
        print('  week %d: %d approaches' % (w, sum(len(v) for v in out.values())), flush=True)
    print('\n== a lone defender (nobody else within %.0f yd) approaching a runner: does he get within %.0f yd in %.0f s?'
          % (ALONE_YARDS, CONTACT_YARDS, HORIZON))
    for D0 in DISTANCES:
        for A0 in ANGLES:
            g = out[(D0, A0)]
            if g:
                print('   %4.0f yd, %2.0f deg off his line: n %4d  reached %3.0f%%   (runner p50 %.1f yd/s)' % (
                    D0, A0, len(g), 100.0 * sum(g) / len(g), sorted(speeds[(D0, A0)])[len(g) // 2]))
    import statistics as st
    print('\n== the sideline on his escape side (away from the defender), yards (p25 p50 p75), and reached by band')
    for D0 in DISTANCES:
        g = sideline[D0]
        if len(g) >= 8:
            q = st.quantiles([x[0] for x in g], n=4)
            near = [x[1] for x in g if x[0] < q[1]]
            far = [x[1] for x in g if x[0] >= q[1]]
            print('   %4.0f yd: %.1f %.1f %.1f   reached: closer than p50 %3.0f%%, farther %3.0f%%   (n %d)' % (
                D0, q[0], q[1], q[2], 100.0 * sum(near) / max(1, len(near)), 100.0 * sum(far) / max(1, len(far)), len(g)))
    print('\n== over the next second (p50): the runner\'s speed / across his starting line, the defender\'s speed')
    for D0 in DISTANCES:
        for k in (5, 10):
            m = motion[(D0, k)]
            if len(m) >= 10:
                dsp = [x[2] for x in m if x[2] is not None]
                print('   %4.0f yd, +%.1f s: runner %.1f yd/s, across %.1f; defender %.1f yd/s   (n %d)' % (
                    D0, k / 10.0, st.median(x[0] for x in m), st.median(x[1] for x in m), st.median(dsp), len(m)))


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else '1-8'
    weeks = list(range(int(arg.split('-')[0]), int(arg.split('-')[1]) + 1)) if '-' in arg else [int(arg)]
    main(weeks)
