"""How fast the man covering a receiver reacts to the receiver's break (2026-10-12: in flight the NFL's corner turns only
14-23 degrees on an inside breaker -- he is already headed to the catch point when the ball is thrown -- and the
engine's 22-57; the gap is opened before the throw). NFL Big Data Bowl 2026 analytics (2023 season), licensed, local
reference only. Man coverage, targeted wide receivers, his man as in `bdb2026_man_separation`; positions from the snap
through the flight (input + output frames, 0.1 s), so a break near the throw is still seen through.

`reaction()` is the one measure, shared with the engine's side (the man drill), so the two read the same way:
  turnT        -- the receiver's break (`bdb_route_shapes.turnOf`: half his speed toward the route's side, held)
  turnDeg      -- how far he turned: his line over the 0.3 s before it against the 0.3-0.6 s after
  lag          -- seconds from his break until his man has turned half as far, the same way (None: not within 1.5 s)
  atThrowShare -- how much of the receiver's turn his man had made by the throw (0 none, 1 all of it)
  gapDegThrow  -- degrees between the two men's lines at the throw
  sepTurn / sepThrow -- yards apart at the break and at the throw
Usage: python tools/nfl_reference/bdb2026_break_reaction.py [weeks]"""
import math, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb2026_man_separation as M
import bdb_route_shapes as RS

OUT = '/Users/andrew/Projects/floosball/data/datasets/derived/break_reaction_2023.jsonl'
DT = 0.1
ROUTES = ('SLANT', 'IN', 'POST', 'OUT', 'CORNER')
LAG_WINDOW = 1.5


def _dir(x, y, a, b):
    """Mean direction of travel over frames [a, b), radians, or None if he is barely moving."""
    a, b = max(0, a), min(len(x) - 1, b)
    if b <= a:
        return None
    vx, vy = (x[b] - x[a]) / ((b - a) * DT), (y[b] - y[a]) / ((b - a) * DT)
    return math.atan2(vy, vx) if math.hypot(vx, vy) > 1.0 else None


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def reaction(rx, ry, dx, dy, downSign, inward, route, throwIdx):
    """The shared measure: (rx, ry) the receiver, (dx, dy) his man, every DT seconds from the snap; downSign/inward turn
    field x/y into downfield/inside; route the NFL label; throwIdx the frame of the release."""
    rx, ry, dx, dy = map(np.asarray, (rx, ry, dx, dy))
    t = np.arange(len(rx)) * DT
    run, inside = (rx - rx[0]) * downSign, (ry - ry[0]) * inward
    spd = np.hypot(np.gradient(rx, DT), np.gradient(ry, DT))
    turn = RS.turnOf(t, run, inside, spd, route)
    if not turn:
        return None
    k = int(round(turn['turnT'] / DT))
    before, after = _dir(rx, ry, k - 3, k), _dir(rx, ry, k + 3, k + 6)
    if before is None or after is None:
        return None
    turnR = _wrap(after - before)
    if abs(turnR) < math.radians(15.0):
        return None
    d0 = _dir(dx, dy, k - 2, k + 1)
    lag = None
    if d0 is not None:
        for j in range(k, min(len(dx) - 3, k + int(LAG_WINDOW / DT))):
            dj = _dir(dx, dy, j, j + 2)
            dj2 = _dir(dx, dy, j + 1, j + 3)
            if dj is not None and dj2 is not None and all(
                    _wrap(v - d0) * math.copysign(1.0, turnR) >= abs(turnR) / 2.0 for v in (dj, dj2)):
                lag = (j - k) * DT
                break
    out = dict(turnT=float(turn['turnT']), turnDeg=float(math.degrees(abs(turnR))), lag=lag,
               sepTurn=float(math.hypot(dx[k] - rx[k], dy[k] - ry[k])),
               sepThrow=float(math.hypot(dx[throwIdx] - rx[throwIdx], dy[throwIdx] - ry[throwIdx])),
               throwAfter=float((throwIdx - k) * DT))
    if d0 is not None and throwIdx >= k + 1:
        dT, rT = _dir(dx, dy, throwIdx - 2, throwIdx + 1), _dir(rx, ry, throwIdx - 2, throwIdx + 1)
        if dT is not None:
            out['atThrowShare'] = float(_wrap(dT - d0) * math.copysign(1.0, turnR) / abs(turnR))
        if dT is not None and rT is not None:
            out['gapDegThrow'] = float(math.degrees(abs(_wrap(dT - rT))))
    return out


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
            m = meta.get((gid, pid))
            if m is None or str(m.route_of_targeted_receiver) not in ROUTES:
                continue
            tg, qb = M.track(p, 'Targeted Receiver'), M.track(p, 'Passer')
            if tg.empty or qb.empty or tg['frame_id'].iloc[0] != 1 or tg['player_position'].iloc[0] != 'WR':
                continue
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
                continue
            _, nid, d = best
            rx, ry, dx, dy = tx, ty, d['x'].to_numpy(), d['y'].to_numpy()
            o = out.get((gid, pid))
            if o is not None:
                ot = o[o['nfl_id'] == tg['nfl_id'].iloc[0]].sort_values('frame_id')
                od = o[o['nfl_id'] == nid].sort_values('frame_id')
                if len(ot) and len(ot) == len(od):
                    rx, ry = np.concatenate([rx, ot['x']]), np.concatenate([ry, ot['y']])
                    dx, dy = np.concatenate([dx, od['x']]), np.concatenate([dy, od['y']])
            sign = 1.0 if str(tg['play_direction'].iloc[0]) == 'right' else -1.0
            inward = 1.0 if float(qb['y'].iloc[0]) >= ty[0] else -1.0
            r = reaction(rx, ry, dx, dy, sign, inward, str(m.route_of_targeted_receiver), len(frames) - 1)
            if r:
                r.update(route=str(m.route_of_targeted_receiver), press=bool(
                    math.hypot(dx[0] - rx[0], dy[0] - ry[0]) <= M.PRESS_YARDS), res=str(m.pass_result))
                rows.append(r)
        print('week %d: %d' % (w, len(rows)), flush=True)
    t = pd.DataFrame(rows)
    t.to_json(OUT, orient='records', lines=True)
    report(t)


def report(t, label='NFL 2023'):
    print('\n%s, man coverage, targeted WRs: his man against the receiver\'s break (medians; lag p25/50/75)' % label)
    print('%-7s %-5s %4s | turn deg | lag s p25/50/75 (%% within 1.5 s) | turned by throw | deg apart at throw | throw after break | sep at break -> throw' % ('route', 'cover', 'n'))
    for route in ROUTES:
        for press in (True, False):
            g = t[(t['route'] == route) & (t['press'] == press)]
            if len(g) < 12:
                continue
            lag = g['lag'].dropna()
            q = lambda v: '%4.2f/%4.2f/%4.2f' % tuple(np.percentile(v, [25, 50, 75])) if len(v) else '-'
            print('%-7s %-5s %4d | %6.0f   | %s (%3.0f%%) | %15.2f | %18.0f | %17.2f | %5.2f -> %5.2f' % (
                route, 'press' if press else 'off', len(g), g['turnDeg'].median(), q(lag), 100.0 * len(lag) / len(g),
                g['atThrowShare'].median(), g['gapDegThrow'].median(), g['throwAfter'].median(), g['sepTurn'].median(),
                g['sepThrow'].median()))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 19)))
