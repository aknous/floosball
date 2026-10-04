"""The sim's outside run, measured as `pbp_run_direction.py` measures the NFL's end runs, plus the back's path.

Sweeps called to the D gap on real rosters in NFL run situations (`realrun_check.carry`). For each: yards, out of
bounds, and from the back's path how wide he got (yards outside where he took it), how far past the line he was when
he turned up the field (the first moment his run is more downfield than across), and how close he finished to the
sideline. Usage: python tools/nfl_reference/sim_sweep.py [carries] [seed]"""
import os, statistics as st, sys, random
sys.path.insert(0, os.getcwd())
import logging; logging.disable(logging.CRITICAL)
import field_state as FS
import initiative as I
import realrun_check as RN


def main(n=600, seed=7):
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        off, dfn = RN.carry(rng)
        side = 'left' if rng.random() < 0.5 else 'right'
        path, where = [], {}

        def obs(field, phase, _p=path, _w=where):
            _w['lines'] = FS.sidelines(field)
            a = field.get(field.ballCarrier) if field.ballCarrier else None
            if a is not None and a.slot == 'rb':
                sg = -1.0 if side == 'left' else 1.0
                # defenders outside him and in front of him, free to play him: the edge he has to beat
                edge = sum(1 for d in field.side(FS.DEFENSE) if d.engagedWith is None and d.downFor <= 0.0
                           and sg * (d.y - a.y) > 0.0 and 0.0 < d.x - a.x < 8.0)
                _p.append((field.clock, a.x - field.los, a.y, a.vxs, a.vys, edge))
        r = I.resolveRun(off, dfn, gap='D-' + side, concept='sweep', rng=rng, observer=obs,
                         formation=os.environ.get('SWEEP_FORM') or rng.choice(FS.RUN_FORMATIONS))
        if not path:
            continue
        sgn = -1.0 if side == 'left' else 1.0
        y0 = path[0][2]
        k = max(range(len(path)), key=lambda j: (path[j][2] - y0) * sgn)   # his widest moment: where he turned up
        wide = (path[k][2] - y0) * sgn
        turn = path[k][1]
        edgeAtTurn = path[k][5]
        lo, hi = where['lines']
        endY = path[-1][2]
        toLine = (hi - endY) if sgn > 0 else (endY - lo)
        rows.append((float(r['yards']), bool(r.get('outOfBounds')), wide, turn, toLine, edgeAtTurn))
    ys = sorted(x[0] for x in rows)
    m = len(ys)
    q = lambda v, p: v[min(len(v) - 1, int(p * len(v)))]
    print('sim sweeps %d  ypc %.2f  p50 %.1f  p90 %.1f  stuffed %.1f%%  10+ %.1f%%  20+ %.1f%%  out of bounds %.1f%%' % (
        m, st.mean(ys), q(ys, .5), q(ys, .9), 100.0 * sum(y <= 0 for y in ys) / m, 100.0 * sum(y >= 10 for y in ys) / m,
        100.0 * sum(y >= 20 for y in ys) / m, 100.0 * sum(x[1] for x in rows) / m))
    print('   NFL end runs  ypc 4.91  p50 4.0  p90 12.0  stuffed 21.9%  10+ 14.7%  20+ 3.7%  out of bounds 20.3%')
    w = sorted(x[2] for x in rows)
    t = sorted(x[3] for x in rows if x[3] is not None)
    e = sorted(x[4] for x in rows)
    print('   widest he got, yards outside where he took it: p25 %.1f  p50 %.1f  p75 %.1f' % (q(w, .25), q(w, .5), q(w, .75)))
    print('   depth past the line at his widest: p25 %.1f  p50 %.1f  p75 %.1f' % (q(t, .25), q(t, .5), q(t, .75)))
    print('   a free defender outside and in front of him there: %.0f%% of sweeps' % (
        100.0 * sum(1 for x in rows if x[5] > 0) / m))
    for has in (True, False):
        b = sorted(x[0] for x in rows if (x[5] > 0) == has)
        if b:
            print('      %s: %d, ypc %.2f, out of bounds %.0f%%' % ('edge held' if has else 'edge lost', len(b), st.mean(b),
                  100.0 * sum(1 for x in rows if (x[5] > 0) == has and x[1]) / len(b)))
    print('   where he finished, yards from his sideline: p10 %.1f  p25 %.1f  p50 %.1f' % (q(e, .1), q(e, .25), q(e, .5)))
    for lo_, hi_ in ((-99, 0), (1, 3), (4, 6), (7, 9), (10, 14), (15, 99)):
        b = [x for x in rows if lo_ <= x[0] <= hi_ + 0.999]
        if b:
            print('   %3d..%-3d %4d  out %.1f%%' % (lo_, hi_, len(b), 100.0 * sum(x[1] for x in b) / len(b)))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 600, int(sys.argv[2]) if len(sys.argv) > 2 else 7)
