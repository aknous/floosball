"""How much a quarterback changes with experience, the same man year over year -- nflverse play-by-play 2016-2024.
Owner, 2026-10-18: *"lets figure out how experience works"*.

A passer's first season is the first year he has 50+ dropbacks, among passers whose first such season is 2017 or later
(so a career that began before the data is not miscounted as a rookie year). For each pair of consecutive seasons with
150+ dropbacks each, the change in completion, INT, sack rate and yards per attempt, by which season he was in -- the
same man compared with himself, so his talent cancels.
Usage: python tools/nfl_reference/pbp_experience.py"""
import os
import math
import statistics as st
from collections import defaultdict

D = '/Users/andrew/Projects/floosball/data/datasets/pbp'


def main():
    import pandas as pd
    cols = ['season', 'season_type', 'two_point_attempt', 'qb_dropback', 'qb_spike', 'passer_player_id', 'pass_attempt',
            'sack', 'qb_scramble', 'complete_pass', 'interception', 'yards_gained']
    t = pd.concat([pd.read_csv(os.path.join(D, 'play_by_play_%d.csv.gz' % y), usecols=cols, low_memory=False)
                   for y in range(2016, 2025) if os.path.exists(os.path.join(D, 'play_by_play_%d.csv.gz' % y))])
    t = t[(t['season_type'] == 'REG') & (t['two_point_attempt'] != 1) & (t['qb_dropback'] == 1) & (t['qb_spike'] != 1)
          & (t['qb_scramble'] != 1) & t['passer_player_id'].notna()]
    g = defaultdict(lambda: {'db': 0, 'att': 0, 'comp': 0, 'int': 0, 'sack': 0, 'yds': 0.0})
    for r in t.itertuples():
        d = g[(r.passer_player_id, r.season)]
        d['db'] += 1
        if r.sack == 1:
            d['sack'] += 1
        elif r.pass_attempt == 1:
            d['att'] += 1
            d['comp'] += 1 if r.complete_pass == 1 else 0
            d['int'] += 1 if r.interception == 1 else 0
            d['yds'] += 0.0 if math.isnan(r.yards_gained) else float(r.yards_gained)
    first = {}
    for (pid, season), d in g.items():
        if d['db'] >= 50:
            first[pid] = min(first.get(pid, 9999), season)
    stat = lambda d: {'comp%': 100 * d['comp'] / d['att'], 'INT%': 100 * d['int'] / d['att'],
                      'sack%': 100 * d['sack'] / d['db'], 'Y/A': d['yds'] / d['att']}
    deltas = defaultdict(lambda: defaultdict(list))
    for (pid, season), d in g.items():
        f = first.get(pid)
        if f is None or f < 2017 or d['db'] < 150:
            continue
        nxt = g.get((pid, season + 1))
        if nxt is None or nxt['db'] < 150:
            continue
        year = season - f + 1
        a, b = stat(d), stat(nxt)
        for k in a:
            deltas[min(year, 5)][k].append(b[k] - a[k])
    print('change from season N to N+1, same passer (150+ dropbacks both seasons; first season 2017 or later)')
    for year in sorted(deltas):
        dd = deltas[year]
        n = len(dd['comp%'])
        print('  season %s -> %s  n %3d | ' % (year if year < 5 else '5+', year + 1 if year < 5 else '6+', n) + ' | '.join(
            '%s %+.2f (se %.2f)' % (k, st.mean(v), st.pstdev(v) / math.sqrt(len(v))) for k, v in dd.items()))


if __name__ == '__main__':
    main()
