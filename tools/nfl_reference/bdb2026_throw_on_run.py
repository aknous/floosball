"""Throwing on the move (2026-10-13, owner: *"we need to teach QBs how to move and throw ... I want to see the throw on
the run drill"*). NFL Big Data Bowl 2026 analytics (2023 season), licensed, local reference only.

Every targeted pass: the passer at the release (the last input frame) -- his speed, and the way he was moving against
the way he threw (with his momentum, across it, or back against it) -- and how the throw came out: caught, and how far
from the targeted receiver the ball came down (the landing against where he was at the last output frame). Also how
long he held it, where he was when he let it go (behind the line, across the field from where he started), and the
dropback type (traditional, scramble, designed rollout).
  speed bands -- SPEED_BANDS, yd/s, from his positions over the last LOOK_BACK frames
  with/across -- the angle between his motion and the throw: WITH under 60 deg, ACROSS 60-120, AGAINST past 120
Usage: python tools/nfl_reference/bdb2026_throw_on_run.py [weeks]"""
import math, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb2026_man_separation as M

OUT = '/Users/andrew/Projects/floosball/data/datasets/derived/throw_on_run_2023.jsonl'
DT = 0.1
LOOK_BACK = 2                 # frames his release velocity is read over (0.2 s)
SPEED_BANDS = ((0.0, 1.0), (1.0, 3.0), (3.0, 5.0), (5.0, 7.0), (7.0, 99.0))


def main(weeks):
    sup = pd.read_csv(os.path.join(M.D, 'supplementary_data.csv'), low_memory=False)
    meta = {(r.game_id, r.play_id): r for r in sup.itertuples()}
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(M.D, 'train', 'input_2023_w%02d.csv' % w))
        after = {k: g for k, g in pd.read_csv(os.path.join(M.D, 'train', 'output_2023_w%02d.csv' % w)).groupby(
            ['game_id', 'play_id'])}
        for (gid, pid), p in df.groupby(['game_id', 'play_id'], sort=False):
            m = meta.get((gid, pid))
            if m is None:
                continue
            row = playRow(p, m, after.get((gid, pid)))
            if row:
                rows.append(row)
        print('week %d: %d throws' % (w, len(rows)), flush=True)
    r = pd.DataFrame(rows)
    r.to_json(OUT, orient='records', lines=True)
    report(r)


def playRow(p, m, after):
    qb = M.track(p, 'Passer')
    tg = M.track(p, 'Targeted Receiver')
    if qb.empty or tg.empty or len(qb) < LOOK_BACK + 2:
        return None
    sign = 1.0 if str(qb['play_direction'].iloc[0]) == 'right' else -1.0
    los = float(qb['absolute_yardline_number'].iloc[0])
    x, y = qb['x'].to_numpy(), qb['y'].to_numpy()
    vx, vy = (x[-1] - x[-1 - LOOK_BACK]) / (LOOK_BACK * DT), (y[-1] - y[-1 - LOOK_BACK]) / (LOOK_BACK * DT)
    sp = math.hypot(vx, vy)
    lx, ly = float(qb['ball_land_x'].iloc[0]), float(qb['ball_land_y'].iloc[0])
    tx, ty = lx - x[-1], ly - y[-1]
    tn = math.hypot(tx, ty)
    ang = math.degrees(math.acos(max(-1.0, min(1.0, (vx * tx + vy * ty) / (sp * tn))))) if sp > 0.5 and tn > 0.5 else None
    row = dict(res=str(m.pass_result), dropback=str(m.dropback_type), route=str(m.route_of_targeted_receiver),
               coverage=str(m.team_coverage_man_zone), speed=float(sp), angle=ang, held=(len(qb) - 1) * DT,
               depth=float((los - x[-1]) * sign), across=float(abs(y[-1] - y[0])), air=float((lx - los) * sign),
               throwLen=float(tn), downhill=float(vx * sign))       # + moving toward the line as he lets it go
    if after is not None:
        ot = after[after['nfl_id'] == tg['nfl_id'].iloc[0]].sort_values('frame_id')
        if len(ot):
            row['miss'] = float(math.hypot(lx - ot['x'].to_numpy()[-1], ly - ot['y'].to_numpy()[-1]))
    return row


def _q(s, f='%5.1f'):
    s = s.dropna()
    if len(s) < 5:
        return '   -           '
    return (f + ' ' + f + ' ' + f) % tuple(np.percentile(s, [25, 50, 75]))


def report(r):
    print('\nNFL 2023 targeted passes: the passer at the release')
    print('  dropback types: %s' % ', '.join('%s %.1f%%' % (k, 100 * v) for k, v in
                                           r['dropback'].value_counts(normalize=True).items()))
    att = r[r['res'].isin(['C', 'I', 'IN'])]
    print('\n  by his speed at the release (yd/s)     n   share | caught   INT | miss p25/50/75 | held p50 | air p50')
    for lo, hi in SPEED_BANDS:
        g = att[(att['speed'] >= lo) & (att['speed'] < hi)]
        if len(g) < 30:
            continue
        print('    %-6s %7d %6.1f%% | %5.1f%% %4.1f%% | %s | %5.2f | %5.1f' % (
            '%g-%g' % (lo, hi) if hi < 90 else '%g+' % lo, len(g), 100 * len(g) / len(att), 100 * (g['res'] == 'C').mean(),
            100 * (g['res'] == 'IN').mean(), _q(g['miss']), g['held'].median(), g['air'].median()))
    mv = att[att['speed'] >= 3.0]
    print('\n  moving (3+ yd/s), by the throw against his motion')
    for lab, lo, hi in (('with it (<60 deg)', 0, 60), ('across it (60-120)', 60, 120), ('against it (120+)', 120, 181)):
        g = mv[(mv['angle'] >= lo) & (mv['angle'] < hi)]
        if len(g) < 30:
            continue
        print('    %-20s %5d %5.1f%% | caught %5.1f%% INT %4.1f%% | miss %s | air %5.1f' % (
            lab, len(g), 100 * len(g) / len(mv), 100 * (g['res'] == 'C').mean(), 100 * (g['res'] == 'IN').mean(),
            _q(g['miss']), g['air'].median()))
    print('\n  by dropback type')
    for d, g in att.groupby('dropback'):
        if len(g) < 30:
            continue
        print('    %-24s %5d | speed %s | caught %5.1f%% | miss %s | held %4.2f | across from the snap %s' % (
            d, len(g), _q(g['speed']), 100 * (g['res'] == 'C').mean(), _q(g['miss']), g['held'].median(), _q(g['across'])))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 19)))
