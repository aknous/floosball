"""The sim's break on the throw, measured the way `bdb_break_on_ball.py` measures the NFL's.
Usage: python tools/nfl_reference/sim_break_on_ball.py N  (run from the repo root)"""
import logging
import math
import os
import random
import sys

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
logging.disable(logging.CRITICAL)
import field_state as FS, initiative as I, realroster_check as RC
from bdb_break_on_ball import summarize, summarizeBy, MARKS

tape = []
real = FS.FieldState.step


def step(self, *a, **kw):
    out = real(self, *a, **kw)
    tape.append((self.clock, self.ball is not None, self.ballCarrier,
                 {d.slot: (d.x, d.y, d.vxs, d.vys) for d in self.side(FS.DEFENSE)},
                 {s: (self.get(s).x, self.get(s).y) for s in ('wr1', 'wr2', 'te', 'rb') if self.get(s) is not None}))
    return out


FS.FieldState.step = step
rows = []
for i in range(int(sys.argv[1])):
    tape.clear()
    rng = random.Random(6600001 + i)
    of, d, con, dep, _r, _q = RC.buildPass(rng)
    o = I.resolve(of, d, con, dep, rng)
    if o['outcome'] != 'complete':
        continue
    up = [k for k, t in enumerate(tape) if t[1]]
    if not up:
        continue
    k0, k1 = up[0], up[-1] + 1
    if k1 >= len(tape):
        continue
    who = o.get('target')
    if who not in tape[k1][4]:
        continue
    bx, by = tape[k1][4][who]
    dslot = min(tape[k1][3], key=lambda s: math.hypot(tape[k1][3][s][0] - bx, tape[k1][3][s][1] - by))
    t0 = tape[k0][0]
    k3 = next((k for k in range(k0, k1 + 1) if tape[k][0] >= t0 + 0.3), k1)
    role = 'CB' if dslot.startswith('cb') else 'S' if dslot.startswith('s') else 'LB' if dslot.startswith('lb') else 'DL'
    row = {'flight': tape[k1][0] - t0, 'role': role, 'air': o.get('airYards')}
    for m, k in (('throw', k0), ('+0.3 s', min(k3, k1)), ('halfway', (k0 + k1) // 2), ('catch', k1)):
        x, y, vx, vy = tape[k][3][dslot]
        dx, dy = bx - x, by - y
        g = math.hypot(dx, dy) or 1e-9
        row[m] = (math.hypot(vx, vy), (vx * dx + vy * dy) / g, g)
    rows.append(row)
summarize('sim', rows)
summarizeBy(rows)
