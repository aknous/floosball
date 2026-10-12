"""How far off a go route's line NFL throws come down, and how far the receiver moves to get them (2026-10-11, the
throw's execution error). NFL Big Data Bowl 2026 analytics (2023 season), licensed, local reference only.

The landing scatter around the target (`bdb2026_throw_scatter.py`) has the receiver's adjustment in it: he watches the
ball and moves, so what it measures at a long flight is mostly how well he runs a ball down. This separates the two on
the one route where his line is known without the play's design -- GO, straight downfield. At the release (the last
input frame) his line is his position and his heading over the last half second (LINE_DOWNFIELD=1: straight
downfield instead); then:
  off line   -- the landing point's distance across that line: the throw's lateral error, plus where the passer meant
                to put it (a go ball is thrown down the line or to the outside, so this has a placement share in it)
  moved      -- his own distance across the line at the landing: the adjustment he made in the flight
  left       -- the landing against him at that moment, across the throw (the scatter script's `wide`)
by how far the ball travelled. Open = no tracked defender within OPEN_YARDS of him at the landing.
Usage: python tools/nfl_reference/bdb2026_release_line.py [weeks]"""
import math, os, statistics as st, sys
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/114239_nfl_competition_files_published_analytics_final'
OPEN_YARDS = 3.0
HEADING_FRAMES = int(os.environ.get('HEADING_FRAMES', '5'))   # his line: heading over the last half second
HALF_WIDTH = 53.3 / 2.0
LINE_DOWNFIELD = os.environ.get('LINE_DOWNFIELD', '0') == '1'
MIN_SPEED = 4.0            # yd/s at the release: running the route, not settling
DIST_BINS = ((10, 20), (20, 30), (30, 45), (45, 70))


def rowsFor(weeks, routes=('GO',)):
    sup = pd.read_csv(os.path.join(D, 'supplementary_data.csv'), low_memory=False)
    res = {(r.game_id, r.play_id): r for r in sup.itertuples() if r.route_of_targeted_receiver in routes}
    rows = []
    for w in weeks:
        i = pd.read_csv(os.path.join(D, 'train', 'input_2023_w%02d.csv' % w))
        o = pd.read_csv(os.path.join(D, 'train', 'output_2023_w%02d.csv' % w))
        outBy = {k: g for k, g in o.groupby(['game_id', 'play_id'])}
        for (gid, pid), p in i.groupby(['game_id', 'play_id'], sort=False):
            sp, po = res.get((gid, pid)), outBy.get((gid, pid))
            if sp is None or po is None or sp.pass_result not in ('C', 'I', 'IN'):
                continue
            last = p['frame_id'].max()
            qb = p[(p['player_role'] == 'Passer') & (p['frame_id'] == last)]
            tg = p[p['player_role'] == 'Targeted Receiver'].sort_values('frame_id')
            if qb.empty or len(tg) < 2:
                continue
            tid = tg['nfl_id'].iloc[0]
            path = po[po['nfl_id'] == tid].sort_values('frame_id')
            if len(path) < 2:
                continue
            x0, y0 = float(tg['x'].iloc[-1]), float(tg['y'].iloc[-1])
            k = min(HEADING_FRAMES, len(tg) - 1)        # a two-frame heading carries ~5 deg of position noise
            vx, vy = (x0 - float(tg['x'].iloc[-1 - k])) * 10.0 / k, (y0 - float(tg['y'].iloc[-1 - k])) * 10.0 / k
            spd = math.hypot(vx, vy)
            if spd < MIN_SPEED:
                continue
            hx, hy = vx / spd, vy / spd
            if LINE_DOWNFIELD:                               # a go route's line: straight down the field
                hx, hy = (1.0 if hx >= 0.0 else -1.0), 0.0
            bx, by = float(p['ball_land_x'].iloc[0]), float(p['ball_land_y'].iloc[0])
            qx, qy = float(qb['x'].iloc[0]), float(qb['y'].iloc[0])
            rx, ry = float(path['x'].iloc[-1]), float(path['y'].iloc[-1])
            across = lambda px, py: -(px - x0) * hy + (py - y0) * hx
            along = lambda px, py: (px - x0) * hx + (py - y0) * hy
            fx, fy = bx - qx, by - qy
            dist = math.hypot(fx, fy)
            if dist < 1.0:
                continue
            fx, fy = fx / dist, fy / dist
            dx, dy = bx - rx, by - ry
            lastF = path['frame_id'].iloc[-1]
            defs = po[(po['nfl_id'] != tid) & (po['frame_id'] == lastF)]
            sep = float((((defs['x'] - rx) ** 2 + (defs['y'] - ry) ** 2) ** 0.5).min()) if len(defs) else 99.0
            flight = len(path) / 10.0
            out_ = 1.0 if y0 >= HALF_WIDTH else -1.0              # toward his own sideline
            toSide = (-(0.0) * hy + out_ * hx)                     # the across axis's sideline-ward sign
            toSide = 1.0 if toSide >= 0.0 else -1.0
            rows.append(dict(res=sp.pass_result, dist=dist, flight=flight, speed=spd, sep=sep,
                             offSide=toSide * across(bx, by), movedSide=toSide * across(rx, ry),
                             offLine=abs(across(bx, by)), moved=abs(across(rx, ry)),
                             ballAhead=along(bx, by) - spd * flight,      # + past where a constant pace takes him
                             left=abs(-dx * fy + dy * fx)))
        print('week %d: %d throws' % (w, len(rows)), flush=True)
    return rows


def report(rows, label='NFL GO routes'):
    pct = lambda xs, q: sorted(xs)[int(q * (len(xs) - 1))]
    for name, g in (('open', [r for r in rows if r['sep'] >= OPEN_YARDS]), ('all', rows)):
        print('%s, %s throws (%d):' % (label, name, len(g)))
        for lo, hi in DIST_BINS:
            b = [r for r in g if lo <= r['dist'] < hi]
            if len(b) < 15:
                continue
            ang = [math.degrees(math.atan2(r['offLine'], r['dist'])) for r in b]
            print('  %2d-%-2d yd: n %4d flight %.1fs | off his line p50 %.2f p90 %.2f yd (%.2f / %.2f deg) | he moved p50 %.2f '
                  'p90 %.2f | left p50 %.2f p90 %.2f | caught %.0f%%'
                  % (lo, hi, len(b), st.median(r['flight'] for r in b), st.median(r['offLine'] for r in b),
                     pct([r['offLine'] for r in b], 0.9), st.median(ang), pct(ang, 0.9),
                     st.median(r['moved'] for r in b), pct([r['moved'] for r in b], 0.9),
                     st.median(r['left'] for r in b), pct([r['left'] for r in b], 0.9),
                     100.0 * sum(r['res'] == 'C' for r in b) / len(b)))
            sd = [r['offSide'] for r in b]
            q1, q2, q3 = st.quantiles(sd, n=4)
            print('           signed toward his sideline: ball p25/50/75 %+.2f %+.2f %+.2f (IQR %.2f yd = %.2f deg as a '
                  'normal sd) | he moved p50 %+.2f'
                  % (q1, q2, q3, q3 - q1, math.degrees(math.atan2((q3 - q1) / 1.349, st.median(r['dist'] for r in b))),
                     st.median(r['movedSide'] for r in b)))


if __name__ == '__main__':
    report(rowsFor([int(a) for a in sys.argv[1:]] or list(range(1, 19))))
