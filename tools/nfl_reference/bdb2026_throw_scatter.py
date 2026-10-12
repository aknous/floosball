"""Where NFL throws come down around their target (2026-10-11, the throw's execution error). NFL Big Data Bowl 2026
analytics (2023 season, weeks 1-18), licensed, local reference only; the sim side is the pitch-and-catch drill
(`tools/viewer/pass_drills.py --json`).

This set names the target ('Targeted Receiver'), records where the ball came down (`ball_land_x/y`) and tracks the
target through the flight (the output frames, the last of them the landing). So the miss is measured directly and needs
no arrival-frame timing: the landing point against where the target was at that moment, split along the throw (+ long,
past him) and across it, and along his own run (+ ahead of him), by how far the ball travelled from the passer's last
position before the release. The receiver's adjustment in flight is in it -- as it is in the sim drill, which measures
the same thing -- so the two compare like for like. OPEN: the nearest tracked defender (the output's predicted
defenders) at least OPEN_YARDS from him at the landing.
Usage: python tools/nfl_reference/bdb2026_throw_scatter.py [weeks]"""
import math, os, statistics as st, sys
import pandas as pd

D = '/Users/andrew/Projects/floosball/data/datasets/114239_nfl_competition_files_published_analytics_final'
OPEN_YARDS = 3.0
DIST_BINS = ((0, 10), (10, 20), (20, 30), (30, 45), (45, 70))


def main(weeks):
    sup = pd.read_csv(os.path.join(D, 'supplementary_data.csv'), low_memory=False)
    res = {(r.game_id, r.play_id): r for r in sup.itertuples()}
    rows = []
    for w in weeks:
        i = pd.read_csv(os.path.join(D, 'train', 'input_2023_w%02d.csv' % w))
        o = pd.read_csv(os.path.join(D, 'train', 'output_2023_w%02d.csv' % w))
        outBy = {k: g for k, g in o.groupby(['game_id', 'play_id'])}
        for (gid, pid), p in i.groupby(['game_id', 'play_id'], sort=False):
            sp = res.get((gid, pid))
            po = outBy.get((gid, pid))
            if sp is None or po is None or sp.pass_result not in ('C', 'I', 'IN'):
                continue
            last = p['frame_id'].max()
            qb = p[(p['player_role'] == 'Passer') & (p['frame_id'] == last)]
            tg = p[p['player_role'] == 'Targeted Receiver']
            if qb.empty or tg.empty:
                continue
            tid = tg['nfl_id'].iloc[0]
            path = po[po['nfl_id'] == tid].sort_values('frame_id')
            if len(path) < 2:
                continue
            bx, by = float(p['ball_land_x'].iloc[0]), float(p['ball_land_y'].iloc[0])
            qx, qy = float(qb['x'].iloc[0]), float(qb['y'].iloc[0])
            rx, ry = float(path['x'].iloc[-1]), float(path['y'].iloc[-1])
            vx, vy = (rx - float(path['x'].iloc[-2])) * 10.0, (ry - float(path['y'].iloc[-2])) * 10.0
            fx, fy = bx - qx, by - qy
            fn = math.hypot(fx, fy)
            if fn < 1.0:
                continue
            fx, fy = fx / fn, fy / fn
            dx, dy = bx - rx, by - ry
            sp_ = math.hypot(vx, vy)
            alongRun = (dx * vx + dy * vy) / sp_ if sp_ > 1.0 else None
            cosRun = abs(vx * fx + vy * fy) / sp_ if sp_ > 1.0 else None   # 1: he runs along the throw, 0: across it
            last_f = path['frame_id'].iloc[-1]
            defs = po[(po['nfl_id'] != tid) & (po['frame_id'] == last_f)]
            sep = float((((defs['x'] - rx) ** 2 + (defs['y'] - ry) ** 2) ** 0.5).min()) if len(defs) else 99.0
            rows.append(dict(tid=int(tid), qb=int(qb['nfl_id'].iloc[0]), qbName=str(qb['player_name'].iloc[0]), res=sp.pass_result, dist=fn, miss=math.hypot(dx, dy), long=dx * fx + dy * fy,
                             wide=abs(-dx * fy + dy * fx), alongRun=alongRun, cosRun=cosRun, flight=len(path) / 10.0, speed=sp_, sep=sep,
                             route=str(sp.route_of_targeted_receiver)))
        print('week %d: %d throws' % (w, len(rows)), flush=True)
    report(rows)
    perPasser(rows)
    import json
    with open('/Users/andrew/Projects/floosball/data/datasets/derived/throw_scatter_2023.jsonl', 'w') as fh:
        for r in rows:
            fh.write(json.dumps(r) + '\n')


def perPasser(rows, lo=10.0, hi=30.0, minN=60):
    """How much throwing scatter differs between passers: each one's wide miss (across the throw) on open throws of
    lo-hi yd, as an angle (wide / distance), for passers with at least minN of them."""
    by = {}
    for r in rows:
        if r['sep'] >= OPEN_YARDS and lo <= r['dist'] < hi:
            by.setdefault((r['qb'], r['qbName']), []).append(math.degrees(math.atan2(r['wide'], r['dist'])))
    meds = sorted((st.median(v), k[1], len(v)) for k, v in by.items() if len(v) >= minN)
    if not meds:
        return
    vals = [m for m, _n, _c in meds]
    print('per passer (%d with %d+ open throws of %.0f-%.0f yd): median wide miss as an angle p10/p50/p90 %.2f / %.2f / '
          '%.2f deg | tightest %s %.2f, loosest %s %.2f' % (len(meds), minN, lo, hi, *[vals[int(q * (len(vals) - 1))]
          for q in (0.1, 0.5, 0.9)], meds[0][1], meds[0][0], meds[-1][1], meds[-1][0]))
    # Split-half: each passer's throws alternately into two halves; the covariance of the two halves' medians across
    # passers is the TRUE between-passer variance (sampling noise is independent between halves and drops out).
    halves = [(st.median(v[0::2]), st.median(v[1::2])) for v in by.values() if len(v) >= minN]
    if len(halves) >= 5:
        a, b = [h[0] for h in halves], [h[1] for h in halves]
        ma, mb = st.mean(a), st.mean(b)
        cov = sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (len(a) - 1)
        print('  split-half: true between-passer sd of the median angle %.3f deg (observed sd %.3f, reliability %.2f)'
              % (math.sqrt(max(0.0, cov)), st.pstdev(vals), cov / max(1e-9, st.stdev(a) * st.stdev(b))))
    allA = [math.degrees(math.atan2(r['wide'], r['dist'])) for r in rows if r['sep'] >= OPEN_YARDS and lo <= r['dist'] < hi]
    print('  league, every such throw: wide miss as an angle p25/50/75/90 %.2f %.2f %.2f %.2f deg' % (
        *st.quantiles(allA, n=4), sorted(allA)[int(0.9 * (len(allA) - 1))]))


def report(rows, label='NFL'):
    q = lambda xs: st.quantiles(xs, n=4) if len(xs) >= 4 else [float('nan')] * 3
    op = [r for r in rows if r['sep'] >= OPEN_YARDS]
    print('%s: %d throws, %d to a target with no tracked defender within %.0f yd at the landing' % (label, len(rows), len(op), OPEN_YARDS))
    for name, g in (('open', op), ('all', rows)):
        print('  %s throws, by distance from the passer to where it came down:' % name)
        for lo, hi in DIST_BINS:
            b = [r for r in g if lo <= r['dist'] < hi]
            if len(b) < 20:
                continue
            print('    %2d-%-2d yd: n %5d | miss from him p25/50/75/90 %.2f %.2f %.2f %.2f yd | long (+past him) p50 %+.2f'
                  ' p10/p90 %+.2f/%+.2f | wide p50 %.2f p90 %.2f | within 1 / 2 / 3 yd %.0f / %.0f / %.0f%% | caught %.0f%%'
                  % (lo, hi, len(b), *q([r['miss'] for r in b]), sorted(r['miss'] for r in b)[int(0.9 * (len(b) - 1))],
                     st.median(r['long'] for r in b), sorted(r['long'] for r in b)[int(0.1 * (len(b) - 1))],
                     sorted(r['long'] for r in b)[int(0.9 * (len(b) - 1))], st.median(r['wide'] for r in b),
                     sorted(r['wide'] for r in b)[int(0.9 * (len(b) - 1))],
                     100.0 * sum(r['miss'] <= 1.0 for r in b) / len(b), 100.0 * sum(r['miss'] <= 2.0 for r in b) / len(b),
                     100.0 * sum(r['miss'] <= 3.0 for r in b) / len(b), 100.0 * sum(r['res'] == 'C' for r in b) / len(b)))


if __name__ == '__main__':
    main([int(a) for a in sys.argv[1:]] or list(range(1, 19)))
