"""A pass against zone coverage (2026-10-14, owner: *"yes continue"*, zone coverage as a skill). NFL Big Data Bowl 2026
analytics (2023 season), licensed, local reference only.

Zone plays only (`team_coverage_man_zone` == ZONE_COVERAGE). For the targeted receiver: his separation from the NEAREST
defender in coverage at the throw (last input frame) and at the catch (last output frame, among the defenders the
output tracks), whether that man is OVER him (deeper) or UNDER, and how deep the nearest man is past the line; the
throw's air yards; caught or not. Also every coverage defender's depth past the line at the throw, by position.
Usage: python tools/nfl_reference/bdb2026_zone.py [weeks]"""
import math, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb2026_man_separation as M

OUT = '/Users/andrew/Projects/floosball/data/datasets/derived/zone_2023.jsonl'
AIR_BANDS = ((-10, 0), (0, 5), (5, 10), (10, 15), (15, 20), (20, 99))


def main(weeks):
    sup = pd.read_csv(os.path.join(M.D, 'supplementary_data.csv'), low_memory=False)
    meta = {(r.game_id, r.play_id): r for r in sup.itertuples() if str(r.team_coverage_man_zone) == 'ZONE_COVERAGE'}
    rows, depths = [], []
    for w in weeks:
        df = pd.read_csv(os.path.join(M.D, 'train', 'input_2023_w%02d.csv' % w))
        after = {k: g for k, g in pd.read_csv(os.path.join(M.D, 'train', 'output_2023_w%02d.csv' % w)).groupby(
            ['game_id', 'play_id'])}
        for (gid, pid), p in df.groupby(['game_id', 'play_id'], sort=False):
            m = meta.get((gid, pid))
            if m is None:
                continue
            row = playRow(p, m, after.get((gid, pid)), depths)
            if row:
                rows.append(row)
        print('week %d: %d zone throws' % (w, len(rows)), flush=True)
    r = pd.DataFrame(rows)
    r.to_json(OUT, orient='records', lines=True)
    report(r, pd.DataFrame(depths))


def playRow(p, m, after, depths):
    tg = M.track(p, 'Targeted Receiver')
    if tg.empty:
        return None
    sign = 1.0 if str(tg['play_direction'].iloc[0]) == 'right' else -1.0
    los = float(tg['absolute_yardline_number'].iloc[0])
    last = int(tg['frame_id'].max())
    tx, ty = float(tg['x'].iloc[-1]), float(tg['y'].iloc[-1])
    cov = p[(p['player_role'] == 'Defensive Coverage') & (p['frame_id'] == last)]
    if cov.empty:
        return None
    for d in cov.itertuples():
        depths.append(dict(pos=str(d.player_position), depth=(d.x - los) * sign, cov=str(m.team_coverage_type)))
    dist = np.hypot(cov['x'].to_numpy() - tx, cov['y'].to_numpy() - ty)
    k = int(np.argmin(dist))
    near = cov.iloc[k]
    lx, ly = float(tg['ball_land_x'].iloc[0]), float(tg['ball_land_y'].iloc[0])
    row = dict(res=str(m.pass_result), cov=str(m.team_coverage_type), route=str(m.route_of_targeted_receiver),
               pos=str(tg['player_position'].iloc[0]), nearPos=str(near['player_position']),
               sepThrow=float(dist[k]), nearDepth=float((near['x'] - los) * sign),
               over=float((near['x'] - tx) * sign), air=float((lx - los) * sign), thrownAt=(last - 1) * 0.1)
    if after is not None:
        ot = after[after['nfl_id'] == tg['nfl_id'].iloc[0]].sort_values('frame_id')
        if len(ot):
            f = int(ot['frame_id'].max())
            ax, ay = float(ot['x'].iloc[-1]), float(ot['y'].iloc[-1])
            ds = after[(after['frame_id'] == f) & (after['nfl_id'].isin(cov['nfl_id']))]
            if len(ds):
                row['sepCatch'] = float(np.hypot(ds['x'].to_numpy() - ax, ds['y'].to_numpy() - ay).min())
    return row


def report(r, dep):
    att = r[r['res'].isin(['C', 'I', 'IN'])]
    print('\nNFL 2023, passes against zone: n %d | caught %.1f%% | INT %.2f%% | sep throw p50 %.2f catch p50 %.2f'
          % (len(att), 100 * (att['res'] == 'C').mean(), 100 * (att['res'] == 'IN').mean(), att['sepThrow'].median(),
             att['sepCatch'].median()))
    print('  nearest man over the target (deeper) %.0f%% of throws' % (100 * (att['over'] > 0).mean()))
    for lo, hi in AIR_BANDS:
        g = att[(att['air'] >= lo) & (att['air'] < hi)]
        print('  air %3d-%-3s n %5d | caught %5.1f%% INT %4.2f%% | sep throw %.2f catch %.2f | nearest over %3.0f%% depth %.1f'
              % (lo, hi if hi < 90 else '+', len(g), 100 * (g['res'] == 'C').mean(), 100 * (g['res'] == 'IN').mean(),
                 g['sepThrow'].median(), g['sepCatch'].median(), 100 * (g['over'] > 0).mean(), g['nearDepth'].median()))
    print('\n  by coverage')
    for c, g in att.groupby('cov'):
        if len(g) >= 100:
            print('    %-22s n %5d | caught %5.1f%% | sep throw %.2f catch %.2f' % (c, len(g), 100 * (g['res'] == 'C').mean(),
                                                                             g['sepThrow'].median(), g['sepCatch'].median()))
    print('\n  coverage defenders\' depth past the line at the throw, by position: p25 / p50 / p75')
    for pos, g in dep.groupby('pos'):
        if len(g) >= 300:
            print('    %-4s n %6d | %5.1f %5.1f %5.1f' % (pos, len(g), *np.percentile(g['depth'], [25, 50, 75])))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 19)))
