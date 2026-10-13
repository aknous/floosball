"""Where a targeted receiver goes next, and how soon the ball gets to him, from what a defender can see of him now
(2026-10-13, the coverage race: scored by the WORST place a ball could meet his man, the corner never commits to a stop,
because a stopped man can still go deep; the NFL's corner takes that risk because the ball is far likelier at the stop).
NFL Big Data Bowl 2026 analytics (2023 season), licensed, local reference only.

Every targeted wide receiver (man or zone), every frame before the release from 0.5 s, followed on through the flight
(output frames, positions only). His state now: his speed, and whether he is SLOWING (losing SLOWING_YPSS or more over
the last LOOK_BACK). Then:
  where -- his heading change by T (his course over the last 0.2 s against the way he went from now to T), in
           TURN_BINS, and how far he got (speed share): stopped (< STOPPED_SHARE of his speed now) counts on its own
  when  -- seconds from now until the ball arrives (the last output frame)
`nextOf()` is the shared measure, so the engine's drill reads the same way.
Usage: python tools/nfl_reference/bdb2026_receiver_next.py [weeks]"""
import math, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bdb2026_man_separation as M

OUT = '/Users/andrew/Projects/floosball/data/datasets/derived/receiver_next_2023.jsonl'
DT = 0.1
TIMES = (0.5, 1.0, 1.5)
LOOK_BACK = 3                 # frames his slowing is read over (0.3 s)
SLOWING_YPSS = 2.0            # yd/s^2 lost along his course: he is braking
STOPPED_SHARE = 0.3           # got less than this share of the ground his speed now would cover: he stopped
TURN_BINS = (0, 20, 45, 90, 135, 180)
SPEED_BANDS = ((0.0, 2.0), (2.0, 4.0), (4.0, 6.0), (6.0, 99.0))
EVERY = 2                     # frames between samples on one play (0.2 s)


def nextOf(x, y, k, horizonIdx):
    """At frame k of a track (x, y every DT): his speed, how fast he is losing it along his course, and for each of
    `horizonIdx` (frames ahead): (heading change in degrees, share of his speed's ground he covered)."""
    if k < LOOK_BACK + 2:
        return None
    vx, vy = (x[k] - x[k - 2]) / (2 * DT), (y[k] - y[k - 2]) / (2 * DT)
    sp = math.hypot(vx, vy)
    pvx, pvy = (x[k - LOOK_BACK] - x[k - LOOK_BACK - 2]) / (2 * DT), (y[k - LOOK_BACK] - y[k - LOOK_BACK - 2]) / (2 * DT)
    psp = math.hypot(pvx, pvy)
    along = (vx * pvx + vy * pvy) / psp if psp > 0.5 else sp
    slowing = (psp - along) / (LOOK_BACK * DT)
    out = dict(speed=sp, slowing=slowing)
    for h in horizonIdx:
        j = k + h
        if j >= len(x):
            continue
        dx, dy = x[j] - x[k], y[j] - y[k]
        d = math.hypot(dx, dy)
        turn = math.degrees(math.acos(max(-1.0, min(1.0, (dx * vx + dy * vy) / (d * sp))))) if d > 0.05 and sp > 0.5 else None
        out['turn%d' % h] = turn
        out['got%d' % h] = d / max(0.5, sp * h * DT)
    return out


def main(weeks):
    sup = pd.read_csv(os.path.join(M.D, 'supplementary_data.csv'), low_memory=False)
    meta = {(r.game_id, r.play_id): r for r in sup.itertuples()}
    rows = []
    hz = [int(round(t / DT)) for t in TIMES]
    for w in weeks:
        df = pd.read_csv(os.path.join(M.D, 'train', 'input_2023_w%02d.csv' % w))
        out = {k: g.sort_values('frame_id') for k, g in pd.read_csv(
            os.path.join(M.D, 'train', 'output_2023_w%02d.csv' % w)).groupby(['game_id', 'play_id', 'nfl_id'])}
        tg = df[(df['player_role'] == 'Targeted Receiver') & (df['player_position'] == 'WR')]
        for (gid, pid, nid), g in tg.groupby(['game_id', 'play_id', 'nfl_id']):
            m = meta.get((gid, pid))
            o = out.get((gid, pid, nid))
            if m is None or o is None or len(o) < 2:
                continue
            g = g.sort_values('frame_id')
            nIn = len(g)
            x = np.concatenate([g['x'].to_numpy(), o['x'].to_numpy()])
            y = np.concatenate([g['y'].to_numpy(), o['y'].to_numpy()])
            arrive = (len(x) - 1) * DT
            for k in range(M.MAN_FROM, nIn, EVERY):
                r = nextOf(x, y, k, hz)
                if r is None:
                    continue
                r.update(route=str(m.route_of_targeted_receiver), cover=str(m.team_coverage_man_zone),
                         now=k * DT, untilArrive=arrive - k * DT, untilThrow=(nIn - 1 - k) * DT)
                rows.append(r)
        print('week %d: %d samples' % (w, len(rows)), flush=True)
    r = pd.DataFrame(rows)
    r.to_json(OUT, orient='records', lines=True)
    report(r)


def _state(r):
    return r.assign(band=pd.cut(r['speed'], [b[0] for b in SPEED_BANDS] + [99.0], right=False,
                                labels=['%g-%g' % b if b[1] < 90 else '%g+' % b[0] for b in SPEED_BANDS]),
                    slow=r['slowing'] >= SLOWING_YPSS)


def report(r, label='NFL 2023, targeted WRs before the release'):
    r = _state(r)
    print('\n%s: where he is T s from now, by his state now (share of samples)' % label)
    for T in TIMES:
        h = int(round(T / DT))
        print('  T %.1f s | %-6s %-7s %6s | stopped | turned by: %s' % (
            T, 'speed', 'slowing', 'n', ' '.join('%7s' % ('%d-%d' % (a, b)) for a, b in zip(TURN_BINS, TURN_BINS[1:]))))
        for (band, slow), g in r.groupby(['band', 'slow'], observed=True):
            g = g.dropna(subset=['got%d' % h])
            if len(g) < 50:
                continue
            stop = g['got%d' % h] < STOPPED_SHARE
            moving = g[~stop].dropna(subset=['turn%d' % h])
            cells = []
            for a, b in zip(TURN_BINS, TURN_BINS[1:]):
                cells.append(((moving['turn%d' % h] >= a) & (moving['turn%d' % h] < b + (1 if b == 180 else 0))).sum()
                             / len(g))
            print('            %-6s %-7s %6d | %6.0f%% | %s' % (band, 'yes' if slow else 'no', len(g), 100 * stop.mean(),
                                                           ' '.join('%6.0f%%' % (100 * c) for c in cells)))
    print('\n  how soon the ball arrives from now (s, p25 p50 p75), by his state now')
    for (band, slow), g in r.groupby(['band', 'slow'], observed=True):
        if len(g) < 50:
            continue
        q = np.percentile(g['untilArrive'], [25, 50, 75])
        print('            %-6s %-7s %6d | %5.2f %5.2f %5.2f | arrives within 1.0 s %3.0f%%' % (
            band, 'yes' if slow else 'no', len(g), q[0], q[1], q[2], 100 * (g['untilArrive'] <= 1.0).mean()))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 19)))
