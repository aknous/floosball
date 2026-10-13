"""The man covering the targeted receiver, while the ball is in the air (2026-10-12: the engine's press corner reaches the
throw at the NFL's separation and loses it in flight on the post, the dig, the slant). NFL Big Data Bowl 2026 analytics
(2023 season), licensed, local reference only. Man coverage, targeted wide receivers; his man is the coverage player
closest to him from 0.5 s to the throw (`bdb2026_man_separation`), followed through the flight where the output frames
track both (positions, 0.1 s apart).

At the throw, in the receiver's frame (+ along his run, + toward the side his run turns to by the catch):
  along0 / side0 -- where his man is; sep0
Through the flight:
  sDef / sRec     -- mean speeds over the flight
  sDef0 / sRec0   -- speeds at the release
  pathDef / pathRec -- how far each ran; the man running LESS and closing is cutting under, MORE is going round
  aimBall         -- cos of the man's flight displacement against the line from him to where the ball came down
  aimRec          -- ...against the line from him to where the receiver was at the throw
  turnDef         -- degrees between his velocity at the throw and his displacement over the flight
  along1 / side1 / sep1 -- where his man is at the catch, in the receiver's frame at the catch
Usage: python tools/nfl_reference/bdb2026_corner_flight.py [weeks]"""
import math, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb2026_man_separation as M

OUT = '/Users/andrew/Projects/floosball/data/datasets/derived/corner_flight_2023.jsonl'
DT = 0.1


def unit(x, y):
    n = math.hypot(x, y)
    return (x / n, y / n) if n > 1e-6 else (0.0, 0.0)


def main(weeks):
    sup = pd.read_csv(os.path.join(M.D, 'supplementary_data.csv'), low_memory=False)
    sup = sup[sup['team_coverage_man_zone'] == 'MAN_COVERAGE']
    meta = {(r.game_id, r.play_id): r for r in sup.itertuples()}
    rows = []
    for w in weeks:
        df = pd.read_csv(os.path.join(M.D, 'train', 'input_2023_w%02d.csv' % w))
        out = {k: g for k, g in pd.read_csv(os.path.join(M.D, 'train', 'output_2023_w%02d.csv' % w)).groupby(
            ['game_id', 'play_id'])}
        for (gid, pid), p in df.groupby(['game_id', 'play_id'], sort=False):
            m, o = meta.get((gid, pid)), out.get((gid, pid))
            if m is None or o is None:
                continue
            row = playRow(p, m, o)
            if row:
                rows.append(row)
        print('week %d: %d' % (w, len(rows)), flush=True)
    t = pd.DataFrame(rows)
    t.to_json(OUT, orient='records', lines=True)
    report(t)


def playRow(p, m, o):
    tg = M.track(p, 'Targeted Receiver')
    if tg.empty or tg['frame_id'].iloc[0] != 1 or tg['player_position'].iloc[0] != 'WR':
        return None
    frames = tg['frame_id'].to_numpy()
    tx, ty = tg['x'].to_numpy(), tg['y'].to_numpy()
    best = None
    for nid, d in p[p['player_role'] == 'Defensive Coverage'].groupby('nfl_id'):
        d = d.set_index('frame_id').reindex(frames)
        if d['x'].isna().any() or len(frames) <= M.MAN_FROM:
            continue
        s_ = np.hypot(d['x'].to_numpy() - tx, d['y'].to_numpy() - ty)[M.MAN_FROM:].mean()
        if best is None or s_ < best[0]:
            best = (s_, nid, d)
    if best is None:
        return None
    _, nid, d = best
    ot = o[o['nfl_id'] == tg['nfl_id'].iloc[0]].sort_values('frame_id')
    od = o[o['nfl_id'] == nid].sort_values('frame_id')
    if len(ot) < 3 or len(ot) != len(od):
        return None
    rx = np.concatenate([[tx[-1]], ot['x'].to_numpy()]); ry = np.concatenate([[ty[-1]], ot['y'].to_numpy()])
    dx = np.concatenate([[d['x'].iloc[-1]], od['x'].to_numpy()]); dy = np.concatenate([[d['y'].iloc[-1]], od['y'].to_numpy()])
    flight = (len(rx) - 1) * DT
    lr = tg.iloc[-1]
    ld = d.iloc[-1]
    rdir, ddir = math.radians(lr['dir']), math.radians(ld['dir'])
    ru = (math.sin(rdir), math.cos(rdir))                 # NGS dir: 0 = +y, clockwise
    du = (math.sin(ddir), math.cos(ddir))
    # the side his run turns to by the catch, so "+ side" means the side he is breaking toward
    disp = unit(rx[-1] - rx[0], ry[-1] - ry[0])
    turnSign = 1.0 if (ru[0] * disp[1] - ru[1] * disp[0]) >= 0.0 else -1.0

    def frame(i, u):
        ox, oy = dx[i] - rx[i], dy[i] - ry[i]
        px, py = -u[1], u[0]
        return ox * u[0] + oy * u[1], (ox * px + oy * py) * turnSign

    a0, s0 = frame(0, ru)
    endU = unit(rx[-1] - rx[-3], ry[-1] - ry[-3])
    a1, s1 = frame(len(rx) - 1, endU if endU != (0.0, 0.0) else ru)
    ddisp = unit(dx[-1] - dx[0], dy[-1] - dy[0])
    toBall = unit(lr['ball_land_x'] - dx[0], lr['ball_land_y'] - dy[0])
    toRec = unit(rx[0] - dx[0], ry[0] - dy[0])
    return dict(route=str(m.route_of_targeted_receiver), res=str(m.pass_result), press=bool(
        math.hypot(d['x'].iloc[0] - tx[0], d['y'].iloc[0] - ty[0]) <= M.PRESS_YARDS), flight=flight,
        sep0=float(math.hypot(dx[0] - rx[0], dy[0] - ry[0])), sep1=float(math.hypot(dx[-1] - rx[-1], dy[-1] - ry[-1])),
        along0=a0, side0=s0, along1=a1, side1=s1,
        sRec0=float(lr['s']), sDef0=float(ld['s']),
        pathRec=float(np.hypot(np.diff(rx), np.diff(ry)).sum()), pathDef=float(np.hypot(np.diff(dx), np.diff(dy)).sum()),
        aimBall=float(ddisp[0] * toBall[0] + ddisp[1] * toBall[1]), aimRec=float(ddisp[0] * toRec[0] + ddisp[1] * toRec[1]),
        turnDef=float(math.degrees(math.acos(max(-1.0, min(1.0, du[0] * ddisp[0] + du[1] * ddisp[1]))))))


def report(t):
    q = lambda v: '%5.2f' % np.median(v) if len(v) else '    -'
    print('\nNFL 2023, man coverage, targeted WRs: his man from the throw to the catch (medians)')
    print('%-7s %-5s %4s | sep0 -> sep1 | along0 side0 -> along1 side1 | sRec sDef (at throw) | pathRec pathDef | turnDef aimBall aimRec | flight' % ('route', 'cover', 'n'))
    for route in ('SLANT', 'IN', 'POST', 'OUT', 'HITCH', 'GO', 'CORNER', 'CROSS'):
        for press in (True, False):
            g = t[(t.route == route) & (t.press == press)]
            if len(g) < 12:
                continue
            g = g.assign(sRec=g.pathRec / g.flight, sDef=g.pathDef / g.flight)
            print('%-7s %-5s %4d | %s -> %s | %s %s -> %s %s | %s %s (%s %s) | %s %s | %5.0f %s %s | %s' % (
                route, 'press' if press else 'off', len(g), q(g.sep0), q(g.sep1), q(g.along0), q(g.side0), q(g.along1),
                q(g.side1), q(g.sRec), q(g.sDef), q(g.sRec0), q(g.sDef0), q(g.pathRec), q(g.pathDef), np.median(g.turnDef),
                q(g.aimBall), q(g.aimRec), q(g.flight)))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 19)))
