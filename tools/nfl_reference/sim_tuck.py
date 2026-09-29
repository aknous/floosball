"""The sim's scrambles measured the way `bdb_scramble.py` measures the NFL's: at the tuck and 0.6s later.

Prints one JSON list of scrambles. Run from the repo root; split N across a few processes by START.
Usage: python tools/nfl_reference/sim_tuck.py N START [FLAG=0|1 ...]"""
import random, logging, sys, math, statistics as st
sys.path.insert(0, '.')
logging.disable(50)
import field_state as FS, initiative as I, realroster_check as RC
RC.VERBOSE = False
n, start = int(sys.argv[1]), int(sys.argv[2])
for kv in ' '.join(sys.argv[3:]).split():
    k, v = kv.split('='); setattr(I if hasattr(I, k) and not hasattr(FS, k) else FS, k, v not in ('0', 'False'))
rec = []
cur = {}
origAssign = FS.FieldState.assignCarryObjectives
def assign(self, carrier, gap=None, plaster=False):
    if carrier == 'qb' and plaster and 'tuck' not in cur:
        q = self.get('qb')
        day = 99.0
        for d in self.side(FS.DEFENSE):
            rx, ry = d.x - q.x, d.y - q.y
            nn = math.hypot(rx, ry)
            if nn > 1e-6 and rx / nn >= 0.7:
                day = min(day, nn)
        cy = cur.get('snapY', 0.0)
        cur['tuck'] = dict(t=self.clock, depth=q.x - self.los, width=abs(q.y - cy), speed=math.hypot(q.vxs, q.vys),
                           vx=q.vxs, vyOut=q.vys * (1 if q.y - cy >= 0 else -1), day=day, side=(1 if q.y - cy >= 0 else -1))
    return origAssign(self, carrier, gap, plaster)
FS.FieldState.assignCarryObjectives = assign
origStep = FS.FieldState.step
def step(self, *a, **k):
    if 'snapY' not in cur:
        c = self.get('ol3') or self.get('qb')
        cur['snapY'] = c.y if c is not None else 0.0
    r = origStep(self, *a, **k)
    t = cur.get('tuck')
    if t and 'hd' not in cur and self.clock >= t['t'] + 0.6:
        q = self.get('qb')
        cur['hd'] = math.degrees(math.atan2(q.vys * t['side'], q.vxs))
    return r
FS.FieldState.step = step
for i in range(n):
    cur.clear()
    rng = random.Random(6600001 + start + i)
    of, d, con, dep, _r, _q = RC.buildPass(rng)
    o = I.resolve(of, d, con, dep, rng)
    if o['outcome'] == 'scramble' and 'tuck' in cur:
        rec.append(dict(cur['tuck'], hd=cur.get('hd'), yards=o.get('rushYards') or 0.0))
import json
print(json.dumps(rec))
