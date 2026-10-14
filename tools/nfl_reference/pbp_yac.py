"""Yards after the catch, NFL 2021-23 (nflverse play-by-play): per completion overall and by air yards, so the sim's
completions -- shorter than the NFL's -- are compared like for like. Mean, p25/50/75/90 and the share of 10+.
Usage: python tools/nfl_reference/pbp_yac.py"""
import os
import numpy as np
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/pbp'
BANDS = ((-10, 0), (0, 3), (3, 6), (6, 10), (10, 15), (15, 99))


def main():
    cols = ['complete_pass', 'air_yards', 'yards_after_catch', 'season_type', 'two_point_attempt']
    t = pd.concat([pd.read_csv(os.path.join(D, 'play_by_play_%d.csv.gz' % y), usecols=cols, low_memory=False)
                   for y in (2021, 2022, 2023)])
    c = t[(t['complete_pass'] == 1) & (t['season_type'] == 'REG') & (t['two_point_attempt'] != 1)
          & t['yards_after_catch'].notna() & t['air_yards'].notna()]

    def row(lab, g):
        y = g['yards_after_catch'].to_numpy()
        print('  %-14s n %6d | YAC mean %5.2f  p25 %4.1f p50 %4.1f p75 %4.1f p90 %4.1f | 10+ %4.1f%% | air %5.2f'
              % (lab, len(y), y.mean(), *np.percentile(y, [25, 50, 75, 90]), 100 * (y >= 10).mean(),
                 g['air_yards'].mean()))
    print('NFL 2021-23 regular season, completions')
    row('all', c)
    for lo, hi in BANDS:
        row('air %d-%s' % (lo, hi if hi < 90 else '+'), c[(c['air_yards'] >= lo) & (c['air_yards'] < hi)])


if __name__ == '__main__':
    main()
