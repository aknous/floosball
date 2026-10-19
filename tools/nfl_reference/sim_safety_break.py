"""The sim's safety before the ball leaves, measured the way `bdb_safety_break.py` measures the NFL's: real-roster
dropbacks (`realroster_check`), catches of 10+ air yards whose nearest defender at the catch is a safety (`s`, `s2`).
Also reports his job at the throw.
Usage: python tools/nfl_reference/sim_safety_break.py N   (FLOOS_REGEN_BASES=1 for the base-drawn league)"""
import collections
import logging
import math
import os
import random
import sys
from multiprocessing import Pool

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bdb_safety_break import summarize, MARKS   # noqa: E402


def one(i):
    logging.disable(logging.CRITICAL)
    import field_state as FS, initiative as I, realroster_check as RC
    tape = []
    real = FS.FieldState.step

    def step(self, *a, **kw):
        out = real(self, *a, **kw)
        tape.append((self.clock, self.ball is not None, self.los,
                     {d.slot: (d.x, d.y, d.vxs, d.vys, type(FS.liveObjective(d)).__name__) for d in self.side(FS.DEFENSE)},
                     {s: (self.get(s).x, self.get(s).y) for s in ('wr1', 'wr2', 'wr3', 'te', 'rb') if self.get(s)}))
        return out
    FS.FieldState.step = step
    try:
        rng = random.Random(6600001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
    finally:
        FS.FieldState.step = real
    if o['outcome'] != 'complete':
        return None
    up = [k for k, t in enumerate(tape) if t[1]]
    if not up or up[-1] + 1 >= len(tape):
        return None
    k0, k1 = up[0], up[-1] + 1
    who = o.get('target')
    if who not in tape[k1][4]:
        return None
    bx, by = tape[k1][4][who]
    los = tape[k0][2]
    if bx - los < 10.0:
        return None
    dslot = min(tape[k1][3], key=lambda s: math.hypot(tape[k1][3][s][0] - bx, tape[k1][3][s][1] - by))
    if dslot not in ('s', 's2'):
        return None
    t0 = tape[k0][0]

    def at(t):
        k = min(range(len(tape)), key=lambda j: abs(tape[j][0] - t))
        if abs(tape[k][0] - t) > 0.08:
            return None
        x, y, vx, vy, _job = tape[k][3][dslot]
        dx, dy = bx - x, by - y
        g = math.hypot(dx, dy) or 1e-9
        return (vx, (vx * dx + vy * dy) / g, g, vy * (1.0 if dy >= 0 else -1.0), abs(dy), dx)
    row = {'air': bx - los, 'depth': tape[k0][3][dslot][0] - los, 'job': tape[k0][3][dslot][4]}
    for m in MARKS:
        s = at(t0 + m)
        if s is not None:
            row[m] = s
    back = [tape[k][0] for k in range(k0 + 1) if tape[k][3][dslot][2] > 1.0]
    row['stopped'] = (t0 - max(back)) if back else None
    return row


if __name__ == '__main__':
    with Pool(8) as p:
        rows = [r for r in p.map(one, range(int(sys.argv[1])), chunksize=25) if r]
    summarize('sim', rows)
    print('  his job at the throw:', dict(collections.Counter(r['job'] for r in rows).most_common()))
