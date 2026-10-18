"""The sim's deep shell by its coverage call, measured the way `bdb2023_deep_shell.py` measures the NFL's.
Usage: python tools/nfl_reference/sim_deep_shell.py N  (run from the repo root)"""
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
    rec = {}
    real = FS.FieldState.step

    def deepest(f):
        return sorted((d.x - f.los for d in f.side(FS.DEFENSE)), reverse=True)[:4]

    def step(self, *a, **kw):
        if 'snap' not in rec:
            rec['snap'], rec['t0'] = deepest(self), self.clock
        if self.ball is not None and 'throw' not in rec:
            rec['throw'], rec['secs'] = deepest(self), self.clock - rec['t0']
        if 'throw' not in rec:
            t = self.clock - rec['t0']
            for m in (0.5, 1.0, 1.5, 2.0, 2.5, 3.0):
                if m not in rec.setdefault('path', {}) and t >= m - 1e-6:
                    d = deepest(self)
                    rec['path'][m] = (d[0], d[1])
        return real(self, *a, **kw)
    FS.FieldState.step = step
    try:
        rng = random.Random(6600001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
    finally:
        FS.FieldState.step = real
    if 'throw' not in rec:
        return None
    return {'cov': o.get('coverage'), 'snap': rec['snap'], 'throw': rec['throw'], 'secs': rec['secs'], 'path': rec.get('path', {})}


if __name__ == '__main__':
    from bdb2023_deep_shell import summarize
    with Pool(4) as p:
        rows = [r for r in p.map(one, range(int(sys.argv[1])), chunksize=25) if r]
    summarize('sim', rows)
