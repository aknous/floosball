"""When the ball comes out against the receiver's break (2026-10-12: the engine's corner turns with a break as fast as
the NFL's, but its passer throws at or before the break where the NFL's throws ~0.3-0.5 s after it, so the corner turns
in flight). NFL Big Data Bowl 2026 analytics (2023 season), licensed, local reference only. Every targeted wide receiver,
man or zone; his break read off his own motion (`bdb_route_shapes.turnOf`: half his speed to the route's side held, or a
hitch's stop) from the snap through the flight (input + output frames, 0.1 s).

`timing()` is the one measure, shared with the engine's pitch-and-catch (no defenders):
  breakT       -- his break, seconds from the snap; thrownT -- the release
  after        -- thrownT - breakT (+ the ball came out after the break)
  breakRun     -- yards downfield of where he lined up at the break
Usage: python tools/nfl_reference/bdb2026_release_timing.py [weeks]"""
import os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb2026_man_separation as M
import bdb_route_shapes as RS

OUT = '/Users/andrew/Projects/floosball/data/datasets/derived/release_timing_2023.jsonl'
DT = 0.1
ROUTES = ('SLANT', 'IN', 'POST', 'CROSS', 'OUT', 'CORNER', 'FLAT', 'HITCH')


def timing(rx, ry, downSign, inward, route, throwIdx):
    rx, ry = np.asarray(rx), np.asarray(ry)
    t = np.arange(len(rx)) * DT
    run, inside = (rx - rx[0]) * downSign, (ry - ry[0]) * inward
    spd = np.hypot(np.gradient(rx, DT), np.gradient(ry, DT))
    turn = RS.turnOf(t, run, inside, spd, route)
    if not turn:
        return None
    return dict(breakT=float(turn['turnT']), thrownT=float(throwIdx * DT), after=float(throwIdx * DT - turn['turnT']),
                breakRun=float(turn['turnRun']))


def main(weeks):
    sup = pd.read_csv(os.path.join(M.D, 'supplementary_data.csv'), low_memory=False)
    meta = {(r.game_id, r.play_id): r for r in sup.itertuples()}
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(M.D, 'train', 'input_2023_w%02d.csv' % w))
        out = pd.read_csv(os.path.join(M.D, 'train', 'output_2023_w%02d.csv' % w))
        outs = {k: g.sort_values('frame_id') for k, g in out.groupby(['game_id', 'play_id', 'nfl_id'])}
        tgs = df[df['player_role'] == 'Targeted Receiver']
        qbs = {k: g for k, g in df[df['player_role'] == 'Passer'].groupby(['game_id', 'play_id'])}
        for (gid, pid), tg in tgs.groupby(['game_id', 'play_id'], sort=False):
            m = meta.get((gid, pid))
            if m is None or str(m.route_of_targeted_receiver) not in ROUTES:
                continue
            tg = tg.sort_values('frame_id')
            qb = qbs.get((gid, pid))
            if qb is None or tg['frame_id'].iloc[0] != 1 or tg['player_position'].iloc[0] != 'WR':
                continue
            rx, ry = tg['x'].to_numpy(), tg['y'].to_numpy()
            o = outs.get((gid, pid, tg['nfl_id'].iloc[0]))
            if o is not None:
                rx, ry = np.concatenate([rx, o['x']]), np.concatenate([ry, o['y']])
            sign = 1.0 if str(tg['play_direction'].iloc[0]) == 'right' else -1.0
            inward = 1.0 if float(qb['y'].iloc[0]) >= ry[0] else -1.0
            r = timing(rx, ry, sign, inward, str(m.route_of_targeted_receiver), len(tg) - 1)
            if r:
                r.update(route=str(m.route_of_targeted_receiver), cover=str(m.team_coverage_man_zone),
                         dropback=str(getattr(m, 'dropback_type', '')), res=str(m.pass_result))
                rows.append(r)
        print('week %d: %d' % (w, len(rows)), flush=True)
    t = pd.DataFrame(rows)
    t.to_json(OUT, orient='records', lines=True)
    report(t)


def report(t, label='NFL 2023, targeted WRs'):
    q = lambda v: '%5.2f/%5.2f/%5.2f' % tuple(np.percentile(v, [25, 50, 75]))
    print('\n%s: the release against the break (p25/p50/p75, s; + after the break)' % label)
    print('%-7s %5s | break at          | thrown at         | thrown after break | break yd downfield' % ('route', 'n'))
    for route in ROUTES:
        g = t[t['route'] == route]
        if len(g) < 12:
            continue
        print('%-7s %5d | %s | %s | %s  | %5.1f' % (route, len(g), q(g['breakT']), q(g['thrownT']), q(g['after']),
                                                     g['breakRun'].median()))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 19)))
