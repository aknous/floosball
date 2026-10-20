"""The sim's kickoff returns past the first wave, measured the way `bdb_kick_return_second_level.py` measures the NFL's:
kickoffs from `kickoff.harnessKickoff`, the returner once he has gained `PAST` yards from where he caught it -- who of the
kicking team is still in front of him within `LANE` yards across, the nearest, his speed -- and how far the return went.
Usage: python tools/nfl_reference/sim_kick_return_second_level.py N   (FLOOS_REGEN_BASES=1 for the base-drawn league)"""
import logging
import math
import os
import random
import sys
from multiprocessing import Pool

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bdb_kick_return_second_level import summarize, PAST, LANE   # noqa: E402


def one(i):
    logging.disable(logging.CRITICAL)
    import field_state as FS
    import kickoff as KO
    rec = {}
    real = FS.FieldState.step

    def step(self, *a, **kw):
        out = real(self, *a, **kw)
        c = self.ballCarrier
        car = self.get(c) if c else None
        if car is None or self.ball is not None or 'front' in rec:
            return out
        if 'x0' not in rec:
            rec['x0'], rec['side'] = car.x, car.side
        if abs(car.x - rec['x0']) >= PAST:     # his own direction: the way he has gone from where he caught it
            sgn = 1.0 if car.x > rec['x0'] else -1.0
            cov = [a for a in self.actors.values() if a.side != rec['side']]
            ahead = [a for a in cov if (a.x - car.x) * sgn > 0.0 and abs(a.y - car.y) <= LANE and a.downFor <= 0.0]
            rec['front'] = len(ahead)
            rec['aheadWide'] = sum(1 for a in cov if (a.x - car.x) * sgn > 0.0 and abs(a.y - car.y) > LANE and a.downFor <= 0.0)
            rec['behind'] = sum(1 for a in cov if (a.x - car.x) * sgn <= 0.0 and a.downFor <= 0.0)
            rec['down'] = sum(1 for a in cov if a.downFor > 0.0)
            rec['nearest'] = min((math.hypot(a.x - car.x, a.y - car.y) for a in ahead), default=None)
            rec['speed'] = car.currentSpeed
        return out
    FS.FieldState.step = step
    try:
        rng = random.Random(9 * 1000003 + i)
        h = KO.harnessKickoff(rng)
        o = KO.resolveKickoff(h[0], h[1], rng)
    finally:
        FS.FieldState.step = real
    if not str(o.get('outcome') or '').startswith('return'):
        return None
    return {'yards': float(o.get('returnYards') or 0.0), 'td': bool(o.get('touchdown')), 'front': rec.get('front'),
            'nearest': rec.get('nearest'), 'speed': rec.get('speed'), 'aheadWide': rec.get('aheadWide', 0),
            'behind': rec.get('behind', 0), 'down': rec.get('down', 0)}


if __name__ == '__main__':
    with Pool(8) as p:
        rows = [r for r in p.map(one, range(int(sys.argv[1])), chunksize=20) if r]
    summarize('sim', rows)
