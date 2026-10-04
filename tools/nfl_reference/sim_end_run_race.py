"""The sim's sweep after the line, measured as `bdb2019_end_run_race.py` measures NFL end runs.

Sweeps called to the D gap on real rosters (`realrun_check.carry`), the same selection as `sim_sweep.py`. From the
moment the carrier crosses the line: his heading every half second, and the three nearest defenders as he crosses.
Usage: python tools/nfl_reference/sim_end_run_race.py [carries] [seed]"""
import math, os, random, sys
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import logging; logging.disable(logging.CRITICAL)
import field_state as FS
import initiative as I
import realrun_check as RN
from bdb2019_end_run_race import heading, report


def main(n=400, seed=7):
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        off, dfn = RN.carry(rng)
        side = 'left' if rng.random() < 0.5 else 'right'
        out = -1.0 if side == 'left' else 1.0
        st = {'cross': None, 'heads': {}, 'row': None}

        def obs(field, phase, _s=st):
            a = field.get(field.ballCarrier) if field.ballCarrier else None
            if a is None or a.slot != 'rb':
                return
            if _s['cross'] is None and a.x > field.los:
                _s['cross'] = field.clock
                near = sorted(field.side(FS.DEFENSE), key=lambda d: math.hypot(d.x - a.x, d.y - a.y))[:3]
                lo, hi = FS.sidelines(field)
                _s['row'] = dict(
                    chase=[{'dist': math.hypot(d.x - a.x, d.y - a.y), 'outside': out * (d.y - a.y) > 0.0,
                            'ahead': d.x - a.x > 0.0,
                            'head': heading(d.vxs, d.vys, 1.0, out) if math.hypot(d.vxs, d.vys) > 1.0 else None,
                            'toLine': out * d.vys} for d in near],
                    carHead=heading(a.vxs, a.vys, 1.0, out), carToLine=out * a.vys,
                    toLineAtCross=(hi - a.y) if out > 0 else (a.y - lo),
                    wideAtCross=out * a.y, crossSecs=field.clock)
            if _s['cross'] is not None:
                t = round((field.clock - _s['cross']) * 2.0) / 2.0
                if t not in _s['heads'] and t <= 2.0 and math.hypot(a.vxs, a.vys) > 1.0:
                    _s['heads'][t] = heading(a.vxs, a.vys, 1.0, out)
        r = I.resolveRun(off, dfn, gap='D-' + side, concept='sweep', rng=rng, observer=obs,
                         formation=rng.choice(FS.RUN_FORMATIONS))
        if st['row'] is None:
            continue
        row = st['row']
        row.update(yards=float(r['yards']), oob=bool(r.get('outOfBounds')), heads=st['heads'])
        rows.append(row)
    report(rows, 'sim sweeps')


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 400, int(sys.argv[2]) if len(sys.argv) > 2 else 7)
