"""The release against press (2026-10-14, route running: releases as a decision). NFL Big Data Bowl 2026 analytics (2023
season), licensed, local reference only.

Man coverage, targeted receiver pressed (his man within PRESS_YARDS at the snap). His RELEASE: which way he went across
the field over the first RELEASE_FRAMES (inside = toward the passer), against his man's LEVERAGE at the snap (inside /
outside of him); then the separation to his man at 1.0 s and at the throw, and caught. Also by the route family.
Usage: python tools/nfl_reference/bdb2026_press_release.py [weeks]"""
import os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb2026_man_separation as M

RELEASE_FRAMES = 6               # 0.6 s
LEAN_YARDS = 0.4                 # less across than this is straight up the field
OUTSIDE_ROUTES = {'GO', 'OUT', 'HITCH', 'CORNER', 'FLAT', 'WHEEL'}


def main(weeks):
    sup = pd.read_csv(os.path.join(M.D, 'supplementary_data.csv'), low_memory=False)
    meta = {(r.game_id, r.play_id): r for r in sup.itertuples() if str(r.team_coverage_man_zone) == 'MAN_COVERAGE'}
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(M.D, 'train', 'input_2023_w%02d.csv' % w))
        for (gid, pid), p in df.groupby(['game_id', 'play_id'], sort=False):
            m = meta.get((gid, pid))
            if m is not None:
                r = row(p, m)
                if r:
                    rows.append(r)
        print('week %d: %d pressed' % (w, len(rows)), flush=True)
    report(pd.DataFrame(rows))


def row(p, m):
    tg = M.track(p, 'Targeted Receiver')
    qb = M.track(p, 'Passer')
    if tg.empty or qb.empty or tg['frame_id'].iloc[0] != 1 or len(tg) <= RELEASE_FRAMES + 2:
        return None
    frames = tg['frame_id'].to_numpy()
    tx, ty = tg['x'].to_numpy(), tg['y'].to_numpy()
    inward = 1.0 if float(qb['y'].iloc[0]) >= ty[0] else -1.0
    best = None
    for nid, d in p[p['player_role'] == 'Defensive Coverage'].groupby('nfl_id'):
        d = d.set_index('frame_id').reindex(frames)
        if d['x'].isna().any():
            continue
        dist = np.hypot(d['x'].to_numpy() - tx, d['y'].to_numpy() - ty)
        score = dist[M.MAN_FROM:].mean()
        if best is None or score < best[0]:
            best = (score, d, dist)
    if best is None or best[2][0] > M.PRESS_YARDS:
        return None
    _s, d, dist = best
    lev = (float(d['y'].iloc[0]) - ty[0]) * inward          # + his man lines up inside him
    across = (ty[RELEASE_FRAMES] - ty[0]) * inward           # + he released inside
    rel = 'inside' if across > LEAN_YARDS else 'outside' if across < -LEAN_YARDS else 'straight'
    levSide = 'inside' if lev > 0.3 else 'outside' if lev < -0.3 else 'head-up'
    return dict(rel=rel, lev=levSide, route=str(m.route_of_targeted_receiver), res=str(m.pass_result),
                sep10=float(dist[10]) if len(dist) > 10 else None, sepThrow=float(dist[-1]))


def report(r):
    a = r[r['res'].isin(['C', 'I', 'IN'])]
    print('\nNFL 2023, man coverage, targeted receiver pressed: n %d' % len(a))
    print("  release given his man's leverage (share of reps):")
    for lev in ('inside', 'head-up', 'outside'):
        g = a[a['lev'] == lev]
        if len(g) < 30:
            continue
        print('    man %-8s n %4d | released inside %3.0f%% straight %3.0f%% outside %3.0f%%' % (
            lev, len(g), *(100 * (g['rel'] == k).mean() for k in ('inside', 'straight', 'outside'))))
    print('  away from his leverage vs into it: separation at 1.0 s / at the throw (p50), caught')
    away = a[((a['lev'] == 'inside') & (a['rel'] == 'outside')) | ((a['lev'] == 'outside') & (a['rel'] == 'inside'))]
    into = a[((a['lev'] == 'inside') & (a['rel'] == 'inside')) | ((a['lev'] == 'outside') & (a['rel'] == 'outside'))]
    for lab, g in (('away', away), ('into', into), ('straight', a[a['rel'] == 'straight'])):
        print('    %-9s n %4d | %.2f / %.2f | caught %.0f%%' % (lab, len(g), g['sep10'].median(), g['sepThrow'].median(),
                                                         100 * (g['res'] == 'C').mean()))
    print('  by route family: released outside / inside')
    for fam, g in (('outside routes', a[a['route'].isin(OUTSIDE_ROUTES)]), ('inside routes', a[~a['route'].isin(OUTSIDE_ROUTES)])):
        print('    %-15s n %4d | outside %3.0f%% inside %3.0f%%' % (fam, len(g), 100 * (g['rel'] == 'outside').mean(),
                                                               100 * (g['rel'] == 'inside').mean()))


if __name__ == '__main__':
    main([int(x) for x in sys.argv[1:]] or list(range(1, 19)))
