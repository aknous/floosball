"""The sim's room at the catch, measured the way `bdb_catch_space.py` measures the NFL's.
Usage: python tools/nfl_reference/sim_catch_space.py N  (run from the repo root)"""
import logging
import os
import random
import sys
from multiprocessing import Pool

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def one(i):
    logging.disable(logging.CRITICAL)
    import field_state as FS, initiative as I, realroster_check as RC
    from bdb_catch_space import space, frontOf
    role = lambda s: 'CB' if s.startswith('cb') else 'S' if s.startswith('s') else 'LB' if s.startswith('lb') else 'DL'
    rec = {}
    real = FS.FieldState.step

    def step(self, *a, **kw):
        if 'deepSnap' not in rec:
            rec['deepSnap'] = max(d.x - self.los for d in self.side(FS.DEFENSE))
        if self.ball is not None and 'deepThrow' not in rec:
            rec['deepThrow'] = max(d.x - self.los for d in self.side(FS.DEFENSE))
            dm = max(self.side(FS.DEFENSE), key=lambda d: d.x)
            dd = sorted((d.x - self.los for d in self.side(FS.DEFENSE)), reverse=True)
            rec['deep2'], rec['n12'] = dd[1], sum(x >= 12.0 for x in dd)
            rec['cover'] = getattr(self, 'coverageCall', None) or getattr(self, 'coverage', None)
            rec['deepJob'] = type(FS.liveObjective(dm)).__name__
        out = real(self, *a, **kw)
        c = self.ballCarrier
        if c in ('wr1', 'wr2', 'te', 'rb') and self.ball is None and 'at' not in rec:
            car = self.get(c)
            rec['at'] = (car.x - self.los,) + space(car.x, car.y, [(d.x, d.y) for d in self.side(FS.DEFENSE)])
            rec['front'] = frontOf(car.x, car.y, [(d.x, d.y, role(d.slot)) for d in self.side(FS.DEFENSE)])
        return out
    FS.FieldState.step = step
    try:
        rng = random.Random(6600001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
    finally:
        FS.FieldState.step = real
    if o['outcome'] != 'complete' or 'at' not in rec:
        return None
    air, near, nfront, front, deep = rec['at']
    return {'air': air, 'near': near, 'nfront': nfront, 'front': front, 'deep': deep, 'deepThrow': rec.get('deepThrow', 0.0), 'deepSnap': rec.get('deepSnap', 0.0), 'deepJob': rec.get('deepJob'), 'deep2': rec.get('deep2', 0.0), 'n12': rec.get('n12', 0),
            'cover': o.get('coverage'),
            'frontDist': rec.get('front', (None, None))[0], 'frontWho': rec.get('front', (None, None))[1],
            'yac': float(o.get('yac') or 0.0)}


if __name__ == '__main__':
    from bdb_catch_space import summarize
    with Pool(4) as p:
        rows = [r for r in p.map(one, range(int(sys.argv[1])), chunksize=25) if r]
    summarize('sim', rows)
    from bdb_catch_space import yacByRoom
    yacByRoom('sim', rows)
    import collections
    print('  coverage calls:', dict(collections.Counter(r['cover'] for r in rows).most_common()))
    print('  the deepest defender at the throw, his job:', dict(collections.Counter(r['deepJob'] for r in rows).most_common()))
