"""The sim's screens at the catch, measured the way `bdb_screen.py` measures the NFL's. Each screen in the book called
in turn on the static harness's plays.
Usage: python tools/nfl_reference/sim_screen.py N  (run from the repo root)"""
import logging
import math
import os
import random
import sys
from multiprocessing import Pool

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
PLAYS = ('Screen', 'Bubble', 'RBScreen')


def one(args):
    name, i = args
    logging.disable(logging.CRITICAL)
    import field_state as FS, initiative as I, realroster_check as RC
    from bdb_screen import look
    rec = {}
    real = FS.FieldState.step

    def step(self, *a, **kw):
        if self.ball is not None and 'thrown' not in rec:
            rec['thrown'] = self.clock
        out = real(self, *a, **kw)
        c = self.ballCarrier
        if c in ('wr1', 'wr2', 'te', 'rb') and self.ball is None:
            car = self.get(c)
            if 'at' not in rec:
                rec['t0'], rec['x0'] = self.clock, car.x
                rec['flight'] = self.clock - rec.get('thrown', self.clock)
                rec['at'] = (car.x - self.los,) + look(car.x, car.y, car.vxs, car.vys,
                                                     [(m.x, m.y) for m in self.side(FS.OFFENSE) if m.slot not in (c, 'qb')],
                                                     [(d.x, d.y) for d in self.side(FS.DEFENSE)]) + (math.hypot(car.vxs, car.vys),)
            elif 'g1' not in rec and self.clock - rec['t0'] >= 1.0:
                rec['g1'] = car.x - rec['x0']
        return out
    FS.FieldState.step = step
    call = RC.callPass
    RC.callPass = lambda sit, _r: (name, 'short')
    try:
        rng = random.Random(7700001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
    finally:
        FS.FieldState.step, RC.callPass = real, call
    if o['outcome'] != 'complete' or 'at' not in rec:
        return None
    depth, fwd, blk, dfn, near, speed = rec['at']
    return {'thrown': rec.get('thrown'), 'flight': rec.get('flight'), 'kind': name, 'depth': depth, 'speed': speed, 'fwd': fwd, 'blk': blk, 'dfn': dfn, 'near': near,
            'g1': rec.get('g1', float(o.get('yac') or 0.0)), 'yac': float(o.get('yac') or 0.0), 'outcome': o['outcome']}


if __name__ == '__main__':
    from bdb_screen import summarize
    n = int(sys.argv[1])
    with Pool(4) as p:
        rows = [r for r in p.map(one, [(name, i) for name in PLAYS for i in range(n)], chunksize=20) if r]
    summarize('sim', rows)
    for name in PLAYS:
        print('  %s completed %d of %d' % (name, sum(r['kind'] == name for r in rows), n))
