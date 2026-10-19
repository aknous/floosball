"""Where the deep safeties stand across the field, by coverage -- NFL Big Data Bowl 2026 (2023, every frame to the throw;
licensed, local reference only). Owner, 2026-10-19 (the tier check, the safety): *"try the width first"* -- the sim's
far safety in a two-high call stood 26-28 yd across from the throw against the NFL's 17-18.

Every pass play: each safety (FS, SS, S) 10+ yd past the line at the throw, his distance from the middle of the field
(y = 26.65) at the first frame and at the throw (the last frame), by `team_coverage_type`; and for two deep, how far
apart they are.
Usage: python tools/nfl_reference/bdb2026_safety_width.py"""
import glob
import os
import statistics as st
from collections import defaultdict

D = '/Users/andrew/Projects/floosball/data/datasets/114239_nfl_competition_files_published_analytics_final'
MID = 53.3 / 2.0


def main():
    import pandas as pd
    sup = pd.read_csv(os.path.join(D, 'supplementary_data.csv'), low_memory=False)
    cov = {(int(g), int(p)): str(c) for g, p, c in zip(sup['game_id'], sup['play_id'], sup['team_coverage_type'])}
    first, last, apart = defaultdict(list), defaultdict(list), defaultdict(list)
    for path in sorted(glob.glob(os.path.join(D, 'train', 'input_2023_w0[1-9].csv'))):
        t = pd.read_csv(path, usecols=['game_id', 'play_id', 'frame_id', 'play_direction', 'absolute_yardline_number',
                                       'player_position', 'player_side', 'nfl_id', 'x', 'y'])
        t = t[(t['player_side'] == 'Defense') & t['player_position'].isin(['FS', 'SS', 'S'])]
        for (g, p), play in t.groupby(['game_id', 'play_id']):
            c = cov.get((int(g), int(p)), 'none')
            sgn = -1.0 if play['play_direction'].iloc[0] == 'left' else 1.0
            los = float(play['absolute_yardline_number'].iloc[0])
            f0, f1 = int(play['frame_id'].min()), int(play['frame_id'].max())
            end = play[play['frame_id'] == f1]
            deep = end[sgn * (end['x'] - los) >= 10.0]
            ys = []
            for r in deep.itertuples():
                st0 = play[(play['nfl_id'] == r.nfl_id) & (play['frame_id'] == f0)]
                if st0.empty:
                    continue
                first[c].append(abs(float(st0['y'].iloc[0]) - MID))
                last[c].append(abs(r.y - MID))
                ys.append(r.y)
            if len(ys) == 2:
                apart[c].append(abs(ys[0] - ys[1]))
    for c in sorted(first, key=lambda k: -len(first[k])):
        if len(first[c]) < 50:
            continue
        print('%-12s deep safeties n %5d | from the middle at the start p50 %4.1f, at the throw p50 %4.1f (p25 %4.1f, p75 %4.1f)'
              ' | two deep: %4d plays, apart at the throw p50 %4.1f' % (
                  c, len(first[c]), st.median(first[c]), st.median(last[c]), st.quantiles(last[c], n=4)[0],
                  st.quantiles(last[c], n=4)[2], len(apart[c]), st.median(apart[c]) if apart[c] else float('nan')))


if __name__ == '__main__':
    main()
