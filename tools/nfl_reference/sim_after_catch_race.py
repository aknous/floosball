"""The sim's race after the catch, measured the way `bdb_after_catch_race.py` measures the NFL's: static-harness
dropbacks (`realroster_check.buildPass`), from the step the receiver has the ball.
Usage: python tools/nfl_reference/sim_after_catch_race.py N  (run from the repo root)"""
import logging
import math
import os
import random
import statistics as st
import sys

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
logging.disable(logging.CRITICAL)
import field_state as FS, initiative as I, realroster_check as RC
from bdb_after_catch_race import summarize, AT

rec = {}
real = FS.FieldState.step


def step(self, *a, **kw):
    out = real(self, *a, **kw)
    c = self.ballCarrier
    if c in ('wr1', 'wr2', 'te', 'rb') and self.ball is None:
        car = self.get(c)
        if 'c0' not in rec:
            rec['c0'], rec['x0'] = self.clock, car.x
        t = self.clock - rec['c0']
        cs = math.hypot(car.vxs, car.vys)
        rec['top'] = max(rec.get('top', 0.0), cs)
        for mark in AT:
            if mark not in rec and t >= mark - 1e-6:
                ds = []
                for d in self.side(FS.DEFENSE):
                    dx, dy = d.x - car.x, d.y - car.y
                    g = math.hypot(dx, dy) or 1e-9
                    ds.append((g, math.hypot(d.vxs, d.vys), -((d.vxs - car.vxs) * dx + (d.vys - car.vys) * dy) / g))
                ds.sort()
                rec[mark] = {'cs': cs, 'gap': ds[0][0], 'ds': st.mean(x[1] for x in ds[:3]), 'gain': car.x - rec['x0'],
                             'fwd': car.vxs / cs if cs > 1e-6 else 0.0, 'close': ds[0][2]}
    return out


FS.FieldState.step = step
rows = []
for i in range(int(sys.argv[1])):
    rec.clear()
    rng = random.Random(6600001 + i)
    of, d, con, dep, _r, _q = RC.buildPass(rng)
    o = I.resolve(of, d, con, dep, rng)
    if o['outcome'] == 'complete' and 'c0' in rec:
        row = {k: v for k, v in rec.items() if k in AT or k == 'top'}
        row['route'] = ((con.get('receivers') or {}).get(o.get('target')) or {}).get('route') or ''
        rows.append(row)
summarize('sim', rows)
