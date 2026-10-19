"""The sim's deep safeties sliding toward the throw before it is thrown, measured the way `bdb2026_safety_slide.py`
measures the NFL's: completed passes of 10+ air yards (real-roster dropbacks, `realroster_check`), every safety (`s`,
`s2`) 10+ yd past the line at the throw, nearest the landing spot or the other, by the coverage call.
Usage: python tools/nfl_reference/sim_safety_slide.py N   (FLOOS_REGEN_BASES=1 for the base-drawn league)"""
import logging
import math
import os
import random
import statistics as st
import sys
from collections import defaultdict
from multiprocessing import Pool

sys.path.insert(0, os.getcwd())
MARKS = (0.6, 0.3, 0.0)


def one(i):
    logging.disable(logging.CRITICAL)
    import field_state as FS, initiative as I, realroster_check as RC
    tape = []
    real = FS.FieldState.step

    def step(self, *a, **kw):
        out = real(self, *a, **kw)
        tape.append((self.clock, self.ball is not None, self.los,
                     {s: (self.get(s).x, self.get(s).y, self.get(s).vxs, self.get(s).vys)
                      for s in ('s', 's2') if self.get(s) is not None},
                     self.ball.at if self.ball is not None else None, getattr(self, 'coverageCall', None)))
        return out
    FS.FieldState.step = step
    try:
        rng = random.Random(6600001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
    finally:
        FS.FieldState.step = real
    up = [k for k, t in enumerate(tape) if t[1]]
    if o['outcome'] != 'complete' or not up or (o.get('airYards') or 0.0) < 10.0:
        return None
    k0 = up[0]
    land = tape[k0][4]
    if land is None:
        return None
    lx, ly = land[0], land[1]
    los = tape[k0][2]
    deep = {s: v for s, v in tape[k0 - 1][3].items() if v[0] - los >= 10.0} if k0 > 0 else {}
    if not deep:
        return None
    near = min(deep, key=lambda s: math.hypot(deep[s][0] - lx, deep[s][1] - ly))
    t0 = tape[k0][0]
    out = []
    for slot in deep:
        row = {}
        for m in MARKS:
            k = min(range(k0), key=lambda j: abs(tape[j][0] - (t0 - m)))
            if slot not in tape[k][3]:
                continue
            x, y, vx, vy = tape[k][3][slot]
            side = 1.0 if ly >= y else -1.0
            row[m] = (vy * side, vx, abs(ly - y))
        if len(row) == len(MARKS):
            out.append(('nearest' if slot == near else 'other', o.get('coverage') or 'none', row))
    return out


if __name__ == '__main__':
    with Pool(8) as p:
        res = [x for r in p.map(one, range(int(sys.argv[1])), chunksize=25) if r for x in r]
    groups = defaultdict(list)
    for role, cov, row in res:
        groups[(cov, role)].append(row)
    for (cov, role), rows in sorted(groups.items()):
        if len(rows) < 20:
            continue
        cells = ['%.1f s: across %4.1f yd, toward its side %+4.1f, back %+4.1f' % (
            m, st.median(r[m][2] for r in rows), st.median(r[m][0] for r in rows), st.median(r[m][1] for r in rows))
            for m in MARKS]
        print('%-11s %-7s n %4d | %s' % (cov, role, len(rows), ' | '.join(cells)))
