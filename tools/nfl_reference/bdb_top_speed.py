"""NFL Big Data Bowl 2021 (licensed, local reference only): each player's top speed, by position.

Owner, 2026-10-09: *"lets try to match to the combine"*. The engine's speed scale (`field.SPEED_FLOOR_YPS` /
`_CEIL_`) was set against how fast players move at ANY moment in a game, which is not a man's top; the combine 40 says
the median back peaks near 10 yd/s where the sim's median runs 8.04. This measures the thing the scale should map: a
player's TOP speed -- his peak over the weeks read, smoothed so one noisy frame cannot be it (the lowest of SMOOTH
consecutive frames, i.e. a speed he actually held for that long) -- for every player with at least MIN_FRAMES frames
of play, by position: the percentiles a rating percentile should land on.
Usage: python tools/nfl_reference/bdb_top_speed.py [weeks, e.g. 1-8]"""
import collections, os, statistics as st, sys
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'
SMOOTH = 3            # frames (0.3 s): a speed he held, not a spike
MIN_FRAMES = 2000     # enough football that his peak is a peak
GROUPS = {'QB': ('QB',), 'RB': ('RB', 'FB', 'HB'), 'WR': ('WR',), 'TE': ('TE',),
          'S': ('S', 'FS', 'SS'), 'CB': ('CB', 'DB'), 'LB': ('LB', 'OLB', 'ILB', 'MLB'), 'DE': ('DE', 'DL', 'NT', 'DT')}


def main(weeks):
    peak, frames, pos = collections.defaultdict(float), collections.Counter(), {}
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'week%d.csv' % w), usecols=['nflId', 'position', 's', 'gameId', 'playId',
                                                                      'frameId'])
        df = df[df['nflId'].notna()].sort_values(['gameId', 'playId', 'nflId', 'frameId'])
        held = df.groupby(['gameId', 'playId', 'nflId'])['s'].transform(lambda x: x.rolling(SMOOTH).min())
        df = df.assign(held=held)
        g = df.groupby('nflId')
        for nid, m in g['held'].max().items():
            if m == m and m > peak[nid]:
                peak[nid] = float(m)
        for nid, c in g.size().items():
            frames[nid] += int(c)
        for nid, p in g['position'].first().items():
            pos[nid] = p
        print('  week %d: %d players' % (w, len(peak)), flush=True)
    print('\n== top speed (yd/s, held %d frames), players with %d+ frames (p10 p25 p50 p75 p90)' % (SMOOTH, MIN_FRAMES))
    allSkill = []
    for grp, names in GROUPS.items():
        xs = [peak[n] for n in peak if pos.get(n) in names and frames[n] >= MIN_FRAMES]
        if len(xs) < 20:
            continue
        if grp in ('RB', 'WR', 'TE', 'QB'):
            allSkill += xs
        q = st.quantiles(xs, n=20)
        print('   %-3s n %4d  p10 %5.2f  p25 %5.2f  p50 %5.2f  p75 %5.2f  p90 %5.2f  max %5.2f' % (
            grp, len(xs), q[1], q[4], q[9], q[14], q[17], max(xs)))
    q = st.quantiles(allSkill, n=20)
    print('   QB/RB/WR/TE pooled n %d  p10 %5.2f  p50 %5.2f  p90 %5.2f' % (len(allSkill), q[1], q[9], q[17]))


if __name__ == '__main__':
    arg = sys.argv[1] if len(sys.argv) > 1 else '1-8'
    weeks = list(range(int(arg.split('-')[0]), int(arg.split('-')[1]) + 1)) if '-' in arg else [int(arg)]
    main(weeks)
