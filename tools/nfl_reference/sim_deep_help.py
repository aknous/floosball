"""The sim's help over the top on a long completion, measured the way `bdb_deep_help.py` measures the NFL's.
Usage: python tools/nfl_reference/sim_deep_help.py N   (FLOOS_REGEN_BASES=1 for the base-drawn league)"""
import logging
import math
import os
import random
import sys
from multiprocessing import Pool

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bdb_deep_help import help_, byBand, MIN_AIR   # noqa: E402


def one(i):
    logging.disable(logging.CRITICAL)
    import field_state as FS, initiative as I, realroster_check as RC
    rec = {}
    real = FS.FieldState.step

    def step(self, *a, **kw):
        if 'snap' not in rec:
            rec['snap'] = self.clock
        if self.ball is not None and 'throw' not in rec and getattr(self.ball, 'to', None):
            r = self.get(self.ball.to)
            if r is not None:
                defs = list(self.side(FS.DEFENSE))
                h = help_(r.x - self.los, r.y, [(d.x - self.los, d.y) for d in defs])
                rec['throw'] = dict(t=self.clock, slot=r.slot, rDepth=r.x - self.los, rSpeed=r.currentSpeed)
                if h is not None:
                    d = defs[h[2]]
                    rec['throw'].update(hOver=h[0], hAcross=h[1], hDepth=d.x - self.los, hVx=float(d.vxs))
                    rec['help'] = d.slot
        out = real(self, *a, **kw)
        c = self.ballCarrier
        if 'throw' in rec and 'catch' not in rec and c in ('wr1', 'wr2', 'te', 'rb') and self.ball is None:
            car = self.get(c)
            rec['catch'] = dict(air=car.x - self.los, tAir=self.clock - rec['throw']['t'],
                                deepPast=max(d.x for d in self.side(FS.DEFENSE)) - car.x)
            hd = self.get(rec['help']) if 'help' in rec else None
            if hd is not None:
                rec['catch'].update(cOver=hd.x - car.x, cAcross=abs(hd.y - car.y))
        return out
    FS.FieldState.step = step
    try:
        rng = random.Random(6600001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
    finally:
        FS.FieldState.step = real
    if o['outcome'] != 'complete' or 'catch' not in rec or rec['catch']['air'] < MIN_AIR:
        return None
    row = dict(rec['throw'])
    row.update(rec['catch'])
    row['tThrow'] = row.pop('t') - rec['snap']
    row['yac'] = float(o.get('yac') or 0.0)
    if 'cOver' not in row:
        row.pop('hOver', None)
    return row


if __name__ == '__main__':
    with Pool(8) as p:
        rows = [r for r in p.map(one, range(int(sys.argv[1])), chunksize=25) if r]
    byBand('sim', rows)
