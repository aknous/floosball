"""NFL Big Data Bowl 2021 (licensed, local reference only): does a runner hold his speed BECAUSE a man is in front of
him?

Owner, 2026-10-09: *"build the runner slowing down with a defender in front"*. With a lone defender 5-12 yd in front,
NFL runners go 5.3-6.0 yd/s and gain ~0.5 yd/s over the next second (`bdb_one_on_one.py`), where the sim's runner
launches flat out to 8-9.6. Before a rule is built on that, the control: runners at the SAME speed with nobody near.

For every frame after the catch, the carrier's speed now and SECONDS on, binned by speed now (SPEED_BINS), split by
what is in front of him: the nearest defender IN FRONT (bearing off his heading under 60 deg) within each DIST band and
nobody else within ALONE_YARDS; or OPEN -- no defender within OPEN_YARDS at all. Also, for the in-front frames, the
speed he holds against the distance to the man (does he slow as he closes?).
Usage: python tools/nfl_reference/bdb_runner_setup.py [weeks, e.g. 1-8]"""
import collections, math, os, statistics as st, sys
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
SECONDS = 1.0
SPEED_BINS = ((3.0, 4.5), (4.5, 6.0), (6.0, 7.5), (7.5, 12.0))
DIST = ((2.0, 4.0), (4.0, 7.0), (7.0, 10.0), (10.0, 14.0))
ALONE_YARDS = 12.0
OPEN_YARDS = 15.0


def vel(r):
    th = math.radians(float(r.dir)) if r.dir == r.dir else 0.0
    return float(r.s) * math.sin(th), float(r.s) * math.cos(th)


def main(weeks):
    plays = pd.read_csv(os.path.join(D, 'plays.csv'), usecols=['gameId', 'playId', 'passResult'])
    keep = {(r.gameId, r.playId) for r in plays.itertuples() if r.passResult == 'C'}
    gain = collections.defaultdict(list)       # (kind, speed bin) -> speed SECONDS on minus speed now
    held = collections.defaultdict(list)       # distance band -> speed now (a man in front, alone)
    k = int(SECONDS * 10)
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
            for r in ppl[ppl['team'] != off].itertuples():
                byFrame[r.frameId].append(r)
            for fr in range(int(catch) + 1, int(end) - k + 1):
                c, c2 = car.get(fr), car.get(fr + k)
                if c is None or c2 is None:
                    continue
                cvx, cvy = vel(c)
                sp = math.hypot(cvx, cvy)
                if sp < SPEED_BINS[0][0]:
                    continue
                ds = sorted(((math.hypot(r.x - c.x, r.y - c.y), r) for r in byFrame.get(fr, ())), key=lambda t: t[0])
                if not ds:
                    continue
                bin_ = next((b for b in SPEED_BINS if b[0] <= sp < b[1]), None)
                if bin_ is None:
                    continue
                dd, d = ds[0]
                if dd > OPEN_YARDS:
                    gain[('open', bin_)].append(float(c2.s) - sp)
                    continue
                if len(ds) > 1 and ds[1][0] <= ALONE_YARDS:
                    continue
                front = ((d.x - c.x) * cvx + (d.y - c.y) * cvy) / (dd * sp) >= math.cos(math.radians(60))
                if not front:
                    continue
                for lo, hi in DIST:
                    if lo <= dd < hi:
                        gain[((lo, hi), bin_)].append(float(c2.s) - sp)
                        held[(lo, hi)].append(sp)
        print('  week %d' % w, flush=True)
    print('\n== speed gained over the next %.1f s (p50, yd/s), by speed now: OPEN (nobody within %.0f yd) against a lone '
          'defender in front at each distance' % (SECONDS, OPEN_YARDS))
    head = '   %-14s' % '' + ''.join('  %4.1f-%-4.1f' % b for b in SPEED_BINS)
    print(head)
    for kind in ['open'] + list(DIST):
        cells = []
        for b in SPEED_BINS:
            g = gain[(kind, b)]
            cells.append('  %+5.2f(%4d)' % (st.median(g), len(g)) if len(g) >= 15 else '  %11s' % '-')
        print('   %-14s' % (kind if kind == 'open' else '%.0f-%.0f yd' % kind) + ''.join(cells))
    print('\n== his speed with a lone defender in front, by how far the man is (p25 p50 p75)')
    for band in DIST:
        g = held[band]
        if len(g) >= 15:
            print('   %.0f-%.0f yd: %.1f %.1f %.1f  (n %d)' % (band + tuple(st.quantiles(g, n=4)) + (len(g),)))


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else '1-8'
    weeks = list(range(int(arg.split('-')[0]), int(arg.split('-')[1]) + 1)) if '-' in arg else [int(arg)]
    main(weeks)
