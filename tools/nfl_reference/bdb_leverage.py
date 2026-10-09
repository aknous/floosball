"""NFL Big Data Bowl 2021 (licensed, local reference only): how a defender in front moves against a runner going across.

Owner, 2026-10-09: start on the defender -- in the juke drill a plain cut beat him two times in three. Traced, the runner
angled away at ~45 deg from nine yards and the defender, broken down to the speed at which he can turn square, could
not get across with him. The question for the tracking: does a defender in front of a runner who is moving across hold
his speed down, or does he go across with him -- and how fast does he close while he does?

For every frame after the catch with the carrier running at least RUN_MIN and the nearest defender IN FRONT of him
(bearing off his heading under 60 deg) within LOOK_YARDS: on the line between them, the carrier's speed ACROSS it, the
defender's speed across it (signed: positive = the way the carrier is going), the defender's CLOSING speed (his own
velocity toward the carrier) and his total speed -- binned by how fast the carrier is going across, and by distance.
OUTCOME: whether that defender gets within CONTACT_YARDS of the carrier in the next BEAT_SECONDS.
Usage: python tools/nfl_reference/bdb_leverage.py [weeks, e.g. 1-4]"""
import collections, math, os, statistics as st, sys
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
RUN_MIN = 3.0
LOOK_YARDS = 8.0
CONTACT_YARDS = 1.0
BEAT_SECONDS = 1.5
ACROSS_BINS = ((0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 20))
DIST_BINS = ((1, 3), (3, 5), (5, 8.01))


def vel(r):
    th = math.radians(float(r.dir)) if r.dir == r.dir else 0.0
    return float(r.s) * math.sin(th), float(r.s) * math.cos(th)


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
            car = {r.frameId: r for r in ppl[ppl['nflId'] == cid].itertuples()}
            dfn = ppl[ppl['team'] != off]
            pos = collections.defaultdict(dict)                 # nflId -> frame -> (x, y)
            byFrame = collections.defaultdict(list)
            for r in dfn.itertuples():
                pos[r.nflId][r.frameId] = (r.x, r.y)
                byFrame[r.frameId].append(r)
            for fr in range(int(catch) + 1, int(end) + 1):
                c = car.get(fr)
                if c is None:
                    continue
                cvx, cvy = vel(c)
                sp = math.hypot(cvx, cvy)
                if sp < RUN_MIN:
                    continue
                hx, hy = cvx / sp, cvy / sp
                best = None
                for r in byFrame.get(fr, ()):
                    dx, dy = r.x - c.x, r.y - c.y
                    dd = math.hypot(dx, dy)
                    if dd < 1e-6 or dd > LOOK_YARDS or (dx * hx + dy * hy) / dd < 0.5:
                        continue
                    if best is None or dd < best[0]:
                        best = (dd, r)
                if best is None:
                    continue
                dd, d = best
                ux, uy = (c.x - d.x) / dd, (c.y - d.y) / dd     # from him to the carrier
                nx, ny = -uy, ux
                cAcross = cvx * nx + cvy * ny
                sign = 1.0 if cAcross >= 0 else -1.0
                dvx, dvy = vel(d)
                dAcross = sign * (dvx * nx + dvy * ny)
                dClose = dvx * ux + dvy * uy
                met = False
                for f2 in range(fr, fr + int(BEAT_SECONDS * 10) + 1):
                    cc, dp = car.get(f2), pos[d.nflId].get(f2)
                    if cc is not None and dp is not None and math.hypot(cc.x - dp[0], cc.y - dp[1]) <= CONTACT_YARDS:
                        met = True
                        break
                rows.append(dict(dist=dd, cAcross=abs(cAcross), dAcross=dAcross, dClose=dClose,
                                 dSpeed=math.hypot(dvx, dvy), cAlong=cvx * -ux + cvy * -uy, met=met))
        print('  week %d: %d frames' % (w, len(rows)), flush=True)

    def q(xs):
        return '%5.1f %5.1f %5.1f' % tuple(st.quantiles(xs, n=4)) if len(xs) >= 4 else '  -'

    print('\n== a defender in front within %.0f yd: %d frames (p25 p50 p75)' % (LOOK_YARDS, len(rows)))
    for dlo, dhi in DIST_BINS:
        print('\n  %.0f-%.0f yd apart' % (dlo, dhi))
        print('    carrier across | n      | his across        | his closing       | his speed         | met <%.1fs'
              % BEAT_SECONDS)
        for lo, hi in ACROSS_BINS:
            g = [r for r in rows if dlo <= r['dist'] < dhi and lo <= r['cAcross'] < hi]
            if len(g) < 30:
                continue
            print('    %3.0f-%-3.0f yd/s   | %6d | %s | %s | %s | %3.0f%%' % (
                lo, hi, len(g), q([r['dAcross'] for r in g]), q([r['dClose'] for r in g]),
                q([r['dSpeed'] for r in g]), 100.0 * sum(r['met'] for r in g) / len(g)))


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else '1-4'
    weeks = list(range(int(arg.split('-')[0]), int(arg.split('-')[1]) + 1)) if '-' in arg else [int(arg)]
    main(weeks)
