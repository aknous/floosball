"""Yards after the catch for receivers, NFL against the sim, by how deep the ball was caught (owner, 2026-10-19, the tier
check: receivers). NFL: 2021-23 play-by-play, completions to receivers whose aDOT is 4+ (the backs out, as
`player_spread`). Sim: real-roster dropbacks (`realroster_check`), completions to wr1/wr2/wr3/te. Per band: catches, mean
and median YAC, the share with 10+ and 20+.
Usage: python tools/nfl_reference/yac_shape.py N   (FLOOS_REGEN_BASES=1 for the base-drawn league)"""
import os
import sys
import math
import random
import logging
import statistics as st
from collections import defaultdict
from multiprocessing import Pool

sys.path.insert(0, '.')
D = '/Users/andrew/Projects/floosball/data/datasets/pbp'
BANDS = ((-10, 0), (0, 5), (5, 10), (10, 15), (15, 20), (20, 99))


def nfl():
    import pandas as pd
    cols = ['season_type', 'two_point_attempt', 'pass_attempt', 'sack', 'complete_pass', 'air_yards', 'yards_after_catch',
            'receiver_player_id']
    t = pd.concat([pd.read_csv(os.path.join(D, 'play_by_play_%d.csv.gz' % y), usecols=cols, low_memory=False)
                   for y in (2021, 2022, 2023)])
    t = t[(t['season_type'] == 'REG') & (t['two_point_attempt'] != 1) & (t['pass_attempt'] == 1) & (t['sack'] != 1)
          & t['receiver_player_id'].notna() & t['air_yards'].notna()]
    adot = t.groupby('receiver_player_id')['air_yards'].agg(['mean', 'size'])
    keep = set(adot[(adot['mean'] >= 4.0) & (adot['size'] >= 60)].index)
    c = t[(t['complete_pass'] == 1) & t['receiver_player_id'].isin(keep) & t['yards_after_catch'].notna()]
    return [(float(a), float(y)) for a, y in zip(c['air_yards'], c['yards_after_catch'])]


def _one(i):
    logging.disable(50)
    import realroster_check as RC
    import initiative
    rng = random.Random(4242 * 1000003 + i)
    o, d, c, dep, _r, _q = RC.buildPass(rng)
    r = initiative.resolve(o, d, c, dep, rng)
    if r['outcome'] == 'complete' and r.get('target') in ('wr1', 'wr2', 'wr3', 'te'):
        return (float(r.get('airYards') or 0.0), float(r.get('yac') or 0.0))
    return None


def table(label, rows):
    print(label)
    print('  air yards   catches   share   mean YAC  median   10+     20+')
    for lo, hi in BANDS:
        b = [y for a, y in rows if lo <= a < hi]
        if not b:
            continue
        print('  %3d-%-3d    %6d   %5.1f%%   %6.2f   %5.1f   %5.1f%%  %5.1f%%' % (
            lo, hi, len(b), 100 * len(b) / len(rows), st.mean(b), st.median(b), 100 * sum(y >= 10 for y in b) / len(b),
            100 * sum(y >= 20 for y in b) / len(b)))
    ys = [y for _a, y in rows]
    print('  all        %6d            %6.2f   %5.1f   %5.1f%%  %5.1f%%' % (
        len(ys), st.mean(ys), st.median(ys), 100 * sum(y >= 10 for y in ys) / len(ys), 100 * sum(y >= 20 for y in ys) / len(ys)))


if __name__ == '__main__':
    n = int(sys.argv[1])
    table('NFL 2021-23 receivers', nfl())
    with Pool(8) as p:
        rows = [r for r in p.map(_one, range(n), chunksize=50) if r is not None]
    table('sim receivers', rows)
