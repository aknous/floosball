"""A route against man coverage: how far the receiver gets from the man covering him, and when (2026-10-12, the next
stage of route running: one receiver, one defender). NFL Big Data Bowl 2026 analytics (2023 season), licensed, local
reference only.

That set labels the coverage (`team_coverage_man_zone`, PFF) and the targeted receiver's route, and tracks every
player from the snap (input frame 1: everyone standing, a median 27 frames to the throw) to the release. Man coverage
only. His man is the defender in coverage who stays closest to him through the route (mean distance from 0.5 s to the
throw). Read in the frame of the play: DOWNFIELD past where the target lined up, INSIDE toward the passer.
  at the snap -- the cushion (how far off the defender lines up, and how much of it is depth), PRESS when he is within
                 PRESS_YARDS, his leverage (inside / outside of the receiver)
  separation  -- receiver to his man at each of TIMES and at the throw, and where the man is: trailing (behind him
                 along his run) or over the top
  the break   -- the receiver's turn (`bdb_route_shapes.turnOf`), and his man at that moment: the cushion, how fast he
                 is giving ground (+ backpedalling), and how long until he DRIVES -- comes forward at DRIVE_SPEED for
                 DRIVE_HOLD frames -- after it
Usage: python tools/nfl_reference/bdb2026_man_separation.py [weeks]"""
import math, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb_route_shapes as RS

D = '/Users/andrew/Projects/floosball/data/datasets/114239_nfl_competition_files_published_analytics_final'
OUT = '/Users/andrew/Projects/floosball/data/datasets/derived/man_separation_2023.jsonl'
DT = 0.1
TIMES = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)
PRESS_YARDS = 2.5          # a defender this close at the snap is pressing him
MAN_FROM = 5               # frames: who he is covered by is read from 0.5 s on (the shuffle at the snap is not it)
DRIVE_SPEED = 1.0          # yd/s toward the line: he has stopped giving ground and is coming
DRIVE_HOLD = 2             # ...for this many frames


def main(weeks):
    sup = pd.read_csv(os.path.join(D, 'supplementary_data.csv'), low_memory=False)
    sup = sup[sup['team_coverage_man_zone'] == 'MAN_COVERAGE']
    meta = {(r.game_id, r.play_id): r for r in sup.itertuples()}
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(D, 'train', 'input_2023_w%02d.csv' % w))
        after = {k: g for k, g in pd.read_csv(os.path.join(D, 'train', 'output_2023_w%02d.csv' % w)).groupby(
            ['game_id', 'play_id'])}
        for (gid, pid), p in df.groupby(['game_id', 'play_id'], sort=False):
            m = meta.get((gid, pid))
            if m is None:
                continue
            row = playRow(p, m, after.get((gid, pid)))
            if row:
                rows.append(row)
        print('week %d: %d man-coverage targets' % (w, len(rows)), flush=True)
    r = pd.DataFrame(rows)
    r.to_json(OUT, orient='records', lines=True)
    report(r)
    cushionReport(r)
    breakReport(r)


def track(p, role):
    g = p[p['player_role'] == role].sort_values('frame_id')
    return g


def playRow(p, m, after=None):
    tg = track(p, 'Targeted Receiver')
    qb = track(p, 'Passer')
    if tg.empty or qb.empty or tg['frame_id'].iloc[0] != 1:
        return None
    sign = 1.0 if str(tg['play_direction'].iloc[0]) == 'right' else -1.0
    los = float(tg['absolute_yardline_number'].iloc[0])
    qy = float(qb['y'].iloc[0])
    frames = tg['frame_id'].to_numpy()
    tx, ty = tg['x'].to_numpy(), tg['y'].to_numpy()
    inward = 1.0 if qy >= ty[0] else -1.0          # toward the passer
    best = None
    for nid, d in p[p['player_role'] == 'Defensive Coverage'].groupby('nfl_id'):
        d = d.set_index('frame_id').reindex(frames)
        if d['x'].isna().any():
            continue
        dist = np.hypot(d['x'].to_numpy() - tx, d['y'].to_numpy() - ty)
        if len(dist) <= MAN_FROM:
            continue
        score = dist[MAN_FROM:].mean()
        if best is None or score < best[0]:
            best = (score, nid, d, dist)
    if best is None:
        return None
    _s, nid, d, dist = best
    dx, dy = d['x'].to_numpy(), d['y'].to_numpy()
    down = lambda x: (x - los) * sign                  # past the line of scrimmage
    cushion = dist[0]
    depthGap = down(dx[0]) - down(tx[0])               # how far deeper than him he lines up
    lever = (dy[0] - ty[0]) * inward                    # + he lines up inside the receiver
    row = dict(route=str(m.route_of_targeted_receiver), res=str(m.pass_result), coverage=str(m.team_coverage_type),
               align=str(m.receiver_alignment), pos=str(tg['player_position'].iloc[0]),
               defPos=str(d['player_position'].iloc[0]), cushion=float(cushion), depthGap=float(depthGap),
               leverage=float(lever), press=bool(cushion <= PRESS_YARDS), thrownAt=(frames[-1] - 1) * DT,
               sepThrow=float(dist[-1]), meanSep=float(_s), rid=int(tg['nfl_id'].iloc[0]), did=int(nid))
    # where the man is against the receiver's run at the throw: + ahead of him (over the top), - trailing
    vx, vy = tx[-1] - tx[-3], ty[-1] - ty[-3]
    sp = math.hypot(vx, vy)
    row['manAlongThrow'] = float(((dx[-1] - tx[-1]) * vx + (dy[-1] - ty[-1]) * vy) / sp) if sp > 0.05 else None
    give = np.gradient(down(dx), DT)                     # his downfield velocity: + giving ground
    for at in TIMES:
        k = int(round(at / DT))
        if k < len(dist):
            row['sep%.1f' % at] = float(dist[k])
            row['run%.1f' % at] = float(down(tx[k]) - down(tx[0]))
            row['deeper%.1f' % at] = float(down(dx[k]) - down(tx[k]))    # how much deeper than him he is
            row['give%.1f' % at] = float(give[k])
    # the break, and what his man does about it -- carried on past the throw where the tracking follows both of them
    # through the ball's flight (the output frames: positions only, numbered from 1 again after the release)
    ax, ay, bx, by = tx, ty, dx, dy
    if after is not None:
        ot = after[after['nfl_id'] == tg['nfl_id'].iloc[0]].sort_values('frame_id')
        od = after[after['nfl_id'] == nid].sort_values('frame_id')
        if len(ot) and len(od) and len(ot) == len(od):
            ax, ay = np.concatenate([tx, ot['x'].to_numpy()]), np.concatenate([ty, ot['y'].to_numpy()])
            bx, by = np.concatenate([dx, od['x'].to_numpy()]), np.concatenate([dy, od['y'].to_numpy()])
            row['sepCatch'] = float(math.hypot(ax[-1] - bx[-1], ay[-1] - by[-1]))
            row['followed'] = len(ot) * DT
    t = np.arange(len(ax)) * DT
    run = down(ax) - down(ax[0])
    inside = (ay - ay[0]) * inward
    spd = np.hypot(np.gradient(ax, DT), np.gradient(ay, DT))
    turn = RS.turnOf(t, run, inside, spd, row['route'])
    if turn:
        k = int(round(turn['turnT'] / DT))
        dist = np.hypot(bx - ax, by - ay)
        dx = bx
        tx = ax
        cv = np.gradient(down(bx), DT)                   # his downfield velocity: + giving ground
        drive = next((j for j in range(k, len(cv) - DRIVE_HOLD + 1)
                      if all(cv[j + h] <= -DRIVE_SPEED for h in range(DRIVE_HOLD))), None)
        row.update(turnT=turn['turnT'], turnRun=turn['turnRun'], cushionAtTurn=float(dist[k]),
                   depthAtTurn=float(down(dx[k]) - down(tx[k])), giveAtTurn=float(cv[k]),
                   giveBefore=float(cv[:k + 1].max()), driveDelay=(drive - k) * DT if drive is not None else None)
    return row


def report(r):
    print('\nNFL 2023, MAN coverage, the targeted receiver against his man (median; n at each time = not yet thrown)')
    for label, g in (('every target', r), ('wide receivers', r[r['pos'] == 'WR'])):
        print('  %s: n %d, pressed %.0f%%, cushion at the snap p25/50/75 %s yd, man %.0f%% of the time a CB'
              % (label, len(g), 100 * g['press'].mean(), np.percentile(g['cushion'], [25, 50, 75]).round(1),
                 100 * (g['defPos'] == 'CB').mean()))
    wr = r[r['pos'] == 'WR']
    print('\n  wide receivers by route and press: separation from his man (yd) at each time, and at the throw')
    print('  %-8s %-5s %4s | ' % ('route', 'snap', 'n') + ' '.join('%6s' % ('%.1f s' % t) for t in TIMES)
          + ' | throw  at s  caught')
    for route, g in sorted(wr.groupby('route'), key=lambda kv: -len(kv[1])):
        for press, h in ((True, g[g['press']]), (False, g[~g['press']])):
            if len(h) < 15:
                continue
            cells = []
            for t in TIMES:
                v = h['sep%.1f' % t].dropna()
                cells.append('%6.2f' % v.median() if len(v) >= 10 else '%6s' % '-')
            print('  %-8s %-5s %4d | ' % (route, 'press' if press else 'off', len(h)) + ' '.join(cells)
                  + ' | %5.2f  %4.1f  %4.0f%%' % (h['sepThrow'].median(), h['thrownAt'].median(),
                                                 100 * (h['res'] == 'C').mean()))


def cushionReport(r):
    """Off man, wide receivers: how much deeper than him his man is, and how fast he gives ground, at each time."""
    wr = r[(r['pos'] == 'WR') & (~r['press'])]
    print('\n  OFF man, wide receivers: his man deeper than him by (yd) @ giving ground (yd/s), medians')
    groups = (('quick (HITCH OUT SLANT IN)', ('HITCH', 'OUT', 'SLANT', 'IN')), ('deep (GO POST CORNER)', ('GO', 'POST', 'CORNER')),
              ('CROSS', ('CROSS',)))
    print('  %-27s %4s | ' % ('routes', 'n') + ' '.join('%13s' % ('%.1f s' % t) for t in TIMES))
    for name, labs in groups:
        g = wr[wr['route'].isin(labs)]
        cells = []
        for t in TIMES:
            h = g.dropna(subset=['deeper%.1f' % t])
            cells.append('%5.2f @%5.2f' % (h['deeper%.1f' % t].median(), h['give%.1f' % t].median()) if len(h) >= 20
                         else '%13s' % '-')
        print('  %-27s %4d | ' % (name, len(g)) + ' '.join(cells))


def breakReport(r):
    """Off man coverage, wide receivers: when he breaks, where his man is, and how long the man takes to drive on it."""
    wr = r[(r['pos'] == 'WR') & (~r['press'])].dropna(subset=['turnT'])
    q = lambda v: ' '.join('%5.2f' % x for x in np.percentile(v, [25, 50, 75])) if len(v) else '-'
    print('\n  OFF man, wide receivers: his man at the break (p25 p50 p75)')
    print('  %-7s %4s | %-17s | %-17s | %-17s | %-17s | %-17s' % ('route', 'n', 'break s', 'cushion yd',
          'deeper by yd', 'giving yd/s', 'drives after s'))
    for route, g in sorted(wr.groupby('route'), key=lambda kv: -len(kv[1])):
        if len(g) < 20:
            continue
        d = g['driveDelay'].dropna()
        print('  %-7s %4d | %s | %s | %s | %s | %s (%.0f%% drive)' % (
            route, len(g), q(g['turnT']), q(g['cushionAtTurn']), q(g['depthAtTurn']), q(g['giveAtTurn']),
            q(d), 100.0 * len(d) / len(g)))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 19)))
