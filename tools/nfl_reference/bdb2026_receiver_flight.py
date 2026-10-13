"""The targeted receiver while the ball is in the air (2026-10-12, the catch-point contest: routes that run away across
the field opened up in flight because the receiver went flat out to a ball led well ahead of him). NFL Big Data Bowl 2026
analytics (2023 season), licensed, local reference only.

Input frames run to the release; output frames follow the targeted receiver through the flight to the arrival (positions
only, 0.1 s apart). For each targeted wide receiver:
  sThrow     -- his speed at the release (input `s`, last frame)
  sFlight    -- his mean speed over the flight (output path length / flight time)
  sCatch     -- his speed over the last FINAL_FRAMES of the flight
  lead       -- release position to where the ball came down (`ball_land_x/y`), yd
  leadAlong  -- ...along his direction of travel at the release; leadAcross, across it
  need       -- the speed he needs to be at the landing on arrival: lead / flight
  miss       -- where he finished against the landing, yd
Usage: python tools/nfl_reference/bdb2026_receiver_flight.py [weeks]"""
import math, os, sys
import numpy as np
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/114239_nfl_competition_files_published_analytics_final'
OUT = '/Users/andrew/Projects/floosball/data/datasets/derived/receiver_flight_2023.jsonl'
DT = 0.1
FINAL_FRAMES = 3


def main(weeks):
    sup = pd.read_csv(os.path.join(D, 'supplementary_data.csv'), low_memory=False)
    meta = {(r.game_id, r.play_id): r for r in sup.itertuples()}
    rows = []
    for w in weeks:
        inp = pd.read_csv(os.path.join(D, 'train', 'input_2023_w%02d.csv' % w))
        out = pd.read_csv(os.path.join(D, 'train', 'output_2023_w%02d.csv' % w))
        tg = inp[inp['player_role'] == 'Targeted Receiver']
        last = tg.sort_values('frame_id').groupby(['game_id', 'play_id']).tail(1)
        outs = {k: g.sort_values('frame_id') for k, g in out.groupby(['game_id', 'play_id', 'nfl_id'])}
        for r in last.itertuples():
            if r.player_position != 'WR':
                continue
            m = meta.get((r.game_id, r.play_id))
            o = outs.get((r.game_id, r.play_id, r.nfl_id))
            if m is None or o is None or len(o) < 3:
                continue
            xs = np.concatenate([[r.x], o['x'].to_numpy()])
            ys = np.concatenate([[r.y], o['y'].to_numpy()])
            flight = (len(xs) - 1) * DT
            steps = np.hypot(np.diff(xs), np.diff(ys))
            d = math.radians(r.dir)
            ux, uy = math.sin(d), math.cos(d)            # NGS dir: 0 = +y, clockwise
            lx, ly = r.ball_land_x - r.x, r.ball_land_y - r.y
            rows.append(dict(route=str(m.route_of_targeted_receiver), res=str(m.pass_result),
                             cover=str(m.team_coverage_man_zone), sThrow=float(r.s), flight=flight,
                             sFlight=float(steps.sum() / flight), sCatch=float(steps[-FINAL_FRAMES:].sum() / (FINAL_FRAMES * DT)),
                             lead=float(math.hypot(lx, ly)), leadAlong=float(lx * ux + ly * uy),
                             leadAcross=float(abs(-lx * uy + ly * ux)), need=float(math.hypot(lx, ly) / flight),
                             miss=float(math.hypot(xs[-1] - r.ball_land_x, ys[-1] - r.ball_land_y))))
        print('week %d: %d' % (w, len(rows)), flush=True)
    t = pd.DataFrame(rows)
    t.to_json(OUT, orient='records', lines=True)
    report(t)


def report(t):
    q = lambda v: '%4.1f/%4.1f/%4.1f' % tuple(np.percentile(v, [25, 50, 75]))
    print('\nNFL 2023, targeted WRs, the flight (p25/p50/p75)')
    print('%-7s %4s | %-14s | %-14s | %-14s | %-14s | %-14s | %-14s | caught' % ('route', 'n', 'sThrow', 'sFlight', 'sCatch',
                                                                       'need', 'leadAlong', 'flight s'))
    for route, g in sorted(t.groupby('route'), key=lambda kv: -len(kv[1])):
        if len(g) < 40:
            continue
        print('%-7s %4d | %s | %s | %s | %s | %s | %s | %3.0f%%' % (
            route, len(g), q(g.sThrow), q(g.sFlight), q(g.sCatch), q(g.need), q(g.leadAlong), q(g.flight),
            100 * (g.res == 'C').mean()))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 19)))
