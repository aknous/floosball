"""Passes by air yards, NFL 2021-23 (nflverse play-by-play): how often each depth is thrown, caught and picked, and the
yards per attempt. Usage: python tools/nfl_reference/pbp_pass_depth.py"""
import os
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/pbp'
BANDS = ((-10, 0), (0, 5), (5, 10), (10, 15), (15, 20), (20, 30), (30, 99))


def main():
    cols = ['pass_attempt', 'sack', 'air_yards', 'complete_pass', 'interception', 'yards_gained', 'season_type',
            'two_point_attempt', 'qb_spike']
    t = pd.concat([pd.read_csv(os.path.join(D, 'play_by_play_%d.csv.gz' % y), usecols=cols, low_memory=False)
                   for y in (2021, 2022, 2023)])
    a = t[(t['pass_attempt'] == 1) & (t['sack'] != 1) & (t['season_type'] == 'REG') & (t['two_point_attempt'] != 1)
          & (t['qb_spike'] != 1) & t['air_yards'].notna()]
    n = len(a)
    print('NFL 2021-23 regular season, aimed passes (no sacks, spikes): n %d | aDOT %.2f | comp %.1f%% | INT %.2f%% | '
          'Y/A %.2f' % (n, a['air_yards'].mean(), 100 * a['complete_pass'].mean(), 100 * a['interception'].mean(),
                        a['yards_gained'].fillna(0).mean()))
    for lo, hi in BANDS:
        g = a[(a['air_yards'] >= lo) & (a['air_yards'] < hi)]
        print('  air %3d-%-3s share %5.1f%% | comp %5.1f%% | INT %4.2f%% | Y/A %5.2f'
              % (lo, hi if hi < 90 else '+', 100 * len(g) / n, 100 * g['complete_pass'].mean(),
                 100 * g['interception'].mean(), g['yards_gained'].fillna(0).mean()))


if __name__ == '__main__':
    main()
