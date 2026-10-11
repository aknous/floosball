"""NFL Big Data Bowl 2021 (licensed, local reference only): does a runner still set up for the man in front of him when
another is closing on him from the side or behind?

The Carry skill's set-up (`football_skills.Carry._setUp`) was grounded on a LONE man in front (`bdb_runner_setup.py`: he
holds 5.1-5.8 yd/s rather than accelerating). On the replay scorecard's side moments the cap bound in 57% of replays
before first contact and cost the runner ~1.5 yd/s, where the NFL's runners there barely slow (5.8 -> 5.6) -- but
those runners had a man coming from the side as well (2026-10-11).

Every frame after the catch, the carrier's speed now and SECONDS on, binned by speed now, split by:
- FRONT: a defender in front (bearing off his heading under FRONT_DEG) within FRONT_YARDS;
- PRESSURE: a defender beside or behind (bearing FRONT_DEG+) closing on him with the meeting within PRESSURE_SECONDS
  (distance over closing speed) and within PRESSURE_YARDS;
into front only / front + pressure / pressure only / open (no defender within OPEN_YARDS).
Usage: python tools/nfl_reference/bdb_setup_pressure.py [weeks]"""
import collections, math, os, statistics as st, sys
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
SECONDS = (0.5, 1.0)
SPEED_BINS = ((4.5, 6.0), (6.0, 7.5), (7.5, 12.0))
FRONT_DEG = 60.0
FRONT_YARDS = (2.0, 14.0)
PRESSURE_SECONDS = 1.5
PRESSURE_YARDS = 8.0
OPEN_YARDS = 15.0


def vel(r):
    th = math.radians(float(r.dir)) if r.dir == r.dir else 0.0
    return float(r.s) * math.sin(th), float(r.s) * math.cos(th)


def main(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'), usecols=['gameId', 'playId', 'passResult'])
    keep = {(r.gameId, r.playId) for r in plays.itertuples() if r.passResult == 'C'}
    gain = collections.defaultdict(list)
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
            if ball.empty or at.empty:
                continue
            offTeam = at[at['position'] == 'QB']['team']
            if offTeam.empty:
                continue
            offTeam = offTeam.iloc[0]
            bx, by = float(ball['x'].iloc[0]), float(ball['y'].iloc[0])
            mine = at[at['team'] == offTeam]
            cid = mine.loc[((mine['x'] - bx) ** 2 + (mine['y'] - by) ** 2).idxmin(), 'nflId']
            car = ppl[ppl['nflId'] == cid].set_index('frameId')
            byFrame = {fr: g for fr, g in ppl[ppl['team'] != offTeam].groupby('frameId')}
            last = int(end) - int(SECONDS[-1] * 10)
            for fr in range(int(catch) + 2, last + 1):
                if fr not in car.index or fr not in byFrame:
                    continue
                c = car.loc[fr]
                sp = float(c['s'])
                b = next((bb for bb in SPEED_BINS if bb[0] <= sp < bb[1]), None)
                if b is None:
                    continue
                cvx, cvy = vel(c)
                hx, hy = cvx / sp, cvy / sp
                front = pressure = near = False
                for r in byFrame[fr].itertuples():
                    lx, ly = r.x - c['x'], r.y - c['y']
                    d = math.hypot(lx, ly)
                    if d < 1e-6:
                        continue
                    near = near or d <= OPEN_YARDS
                    bearing = math.degrees(math.acos(max(-1.0, min(1.0, (hx * lx + hy * ly) / d))))
                    if bearing < FRONT_DEG:
                        front = front or FRONT_YARDS[0] <= d <= FRONT_YARDS[1]
                    elif d <= PRESSURE_YARDS:
                        dvx, dvy = vel(r)
                        closing = ((dvx - cvx) * -lx + (dvy - cvy) * -ly) / d
                        pressure = pressure or (closing > 0.5 and d / closing <= PRESSURE_SECONDS)
                kind = ('front + pressure' if front and pressure else 'front only' if front else
                        'pressure only' if pressure else 'open' if not near else None)
                if kind is None:
                    continue
                later = [float(car.loc[fr + int(s * 10)]['s']) - sp if fr + int(s * 10) in car.index else None
                         for s in SECONDS]
                if None in later:
                    continue
                gain[(kind, b)].append(later)
    print('speed change over the next %s s, by speed now and what is around him (frames after the catch):'
          % ' / '.join('%.1f' % s for s in SECONDS))
    for b in SPEED_BINS:
        print('  speed %.1f-%.1f yd/s' % b)
        for kind in ('open', 'front only', 'front + pressure', 'pressure only'):
            g = gain.get((kind, b), [])
            if len(g) < 20:
                continue
            print('    %-17s n %6d  %s' % (kind, len(g), '  '.join('+%.1f s: %+.2f' % (s, st.median(x[i] for x in g))
                                                               for i, s in enumerate(SECONDS))))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 5)))
