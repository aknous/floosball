"""Does the deep safety slide toward the throw before it is thrown -- by coverage. NFL Big Data Bowl 2026 (2023 season,
weeks 1-18, every frame to the throw; licensed, local reference only). Owner, 2026-10-19, the tier check (receivers):
*"yes lets look at the safety"*. The sim's safety nearest a 10+ yd catch does not move across before the throw (0.0
yd/s); the NFL's nearest (BDB 2021) slides toward the catch's side at 0.7 / 1.4 / 2.1 / 2.9 yd/s 1.0 / 0.6 / 0.3 / 0 s
before it. That sample is the safety who ended nearest, so it may be the one who moved; this one takes every deep safety.

Completed passes of 10+ air yards (`pass_length`). For each safety (FS, SS, S) 10+ yd past the line at the throw (the last
input frame): his speed across toward the landing spot's side (`ball_land_y`) and back (+ deeper) at 1.0 / 0.6 / 0.3 / 0
s before the throw, and how far across from the landing spot he is -- split by whether he is the safety nearest the
landing spot or the other one, and by coverage (`team_coverage_type`).
Usage: python tools/nfl_reference/bdb2026_safety_slide.py"""
import glob
import math
import os
import statistics as st
from collections import defaultdict

D = '/Users/andrew/Projects/floosball/data/datasets/114239_nfl_competition_files_published_analytics_final'
MARKS = (1.0, 0.6, 0.3, 0.0)
SAFETY = ('FS', 'SS', 'S')
FAMILY = {'COVER_1_MAN': 'cover1', 'COVER_3_ZONE': 'cover3', 'COVER_2_ZONE': 'cover2', 'COVER_2_MAN': 'cover2man',
          'COVER_4_ZONE': 'cover4', 'COVER_6_ZONE': 'cover6'}


def main():
    import pandas as pd
    sup = pd.read_csv(os.path.join(D, 'supplementary_data.csv'), low_memory=False)
    sup = sup[(sup['pass_result'] == 'C') & (sup['pass_length'] >= 10)]
    cov = {(int(g), int(p)): str(c) for g, p, c in zip(sup['game_id'], sup['play_id'], sup['team_coverage_type'])}
    out = defaultdict(lambda: defaultdict(list))
    for path in sorted(glob.glob(os.path.join(D, 'train', 'input_2023_w*.csv'))):
        t = pd.read_csv(path, usecols=['game_id', 'play_id', 'frame_id', 'play_direction', 'absolute_yardline_number',
                                       'player_position', 'player_side', 'nfl_id', 'x', 'y', 's', 'dir',
                                       'ball_land_x', 'ball_land_y'])
        t = t[[(g, p) in cov for g, p in zip(t['game_id'], t['play_id'])]]
        for (g, p), play in t.groupby(['game_id', 'play_id']):
            last = int(play['frame_id'].max())
            sgn = -1.0 if play['play_direction'].iloc[0] == 'left' else 1.0
            los = float(play['absolute_yardline_number'].iloc[0])
            ly = float(play['ball_land_y'].iloc[0])
            lx = float(play['ball_land_x'].iloc[0])
            saf = play[(play['player_side'] == 'Defense') & (play['player_position'].isin(SAFETY))]
            end = saf[saf['frame_id'] == last]
            deep = end[sgn * (end['x'] - los) >= 10.0]
            if deep.empty:
                continue
            near = min(deep.itertuples(), key=lambda r: math.hypot(r.x - lx, r.y - ly)).nfl_id
            fam = FAMILY.get(cov[(g, p)], 'other')
            for who in deep.itertuples():
                role = 'nearest' if who.nfl_id == near else 'other'
                track = saf[saf['nfl_id'] == who.nfl_id].set_index('frame_id')
                row = {}
                for m in MARKS:
                    f = last - int(round(m * 10))
                    if f not in track.index:
                        continue
                    r = track.loc[f]
                    th = math.radians(float(r['dir']))
                    vx, vy = float(r['s']) * math.sin(th), float(r['s']) * math.cos(th)
                    side = 1.0 if ly >= float(r['y']) else -1.0
                    row[m] = (vy * side, sgn * vx, abs(ly - float(r['y'])))
                if len(row) == len(MARKS):
                    out[(fam, role)]['rows'].append(row)
    for (fam, role), d in sorted(out.items()):
        rows = d['rows']
        if len(rows) < 20:
            continue
        cells = ['%.1f s: across %4.1f yd, toward its side %+4.1f, back %+4.1f' % (
            m, st.median(r[m][2] for r in rows), st.median(r[m][0] for r in rows), st.median(r[m][1] for r in rows))
            for m in MARKS]
        print('%-11s %-7s n %4d | %s' % (fam, role, len(rows), ' | '.join(cells)))


if __name__ == '__main__':
    main()
