"""The sim's defense after the catch, measured the way `bdb_pursuit_angle.py` measures the NFL's.
Usage: python tools/nfl_reference/sim_pursuit_angle.py N  (run from the repo root)"""
import logging
import os
import random
import sys

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
logging.disable(logging.CRITICAL)
import field_state as FS, initiative as I, realroster_check as RC
from bdb_pursuit_angle import summarize, classify, AT

rec = {}
real = FS.FieldState.step


def step(self, *a, **kw):
    out = real(self, *a, **kw)
    c = self.ballCarrier
    if c in ('wr1', 'wr2', 'te', 'rb') and self.ball is None:
        car = self.get(c)
        rec.setdefault('c0', self.clock)
        t = self.clock - rec['c0']
        for mark in AT:
            if mark not in rec and t >= mark - 1e-6:
                rec[mark] = classify(car.x, car.y, car.vxs, car.vys,
                                     [(d.x, d.y, d.vxs, d.vys) for d in self.side(FS.DEFENSE) if d.downFor <= 0.0])
    return out


FS.FieldState.step = step
rows = []
for i in range(int(sys.argv[1])):
    rec.clear()
    rng = random.Random(6600001 + i)
    of, d, con, dep, _r, _q = RC.buildPass(rng)
    o = I.resolve(of, d, con, dep, rng)
    if o['outcome'] == 'complete' and 'c0' in rec:
        rows.append({k: v for k, v in rec.items() if k in AT})
summarize('sim', rows)
