"""The sim's yards after first contact on a caught pass, measured the way `bdb_after_contact.py` measures the
NFL's: first frame after the catch at which any defender is within CONTACT_YARDS of the carrier, then yards
along the field, seconds and distinct defenders within CONTACT_YARDS to the whistle. Tackled catches only.
usage: sim_after_contact.py N [catch|run]  (run from the repo root; `run` has no NFL tracking to set it against)"""
import random, logging, sys, math
sys.path.insert(0, '.')
sys.path.insert(0, 'tools/nfl_reference')
logging.disable(50)
import field_state as FS, initiative as I, realroster_check as RC, realrun_check as RN
from bdb_after_contact import report, fromWhere, CONTACT_YARDS
RC.VERBOSE = False
rec = {}
orig = FS.FieldState.step


def step(self, *a, **k):
    r = orig(self, *a, **k)
    c = self.get(self.ballCarrier) if self.ballCarrier else None
    if c is None or c.side != FS.OFFENSE or c.slot == 'qb':
        return r
    near = {d.slot for d in self.side(FS.DEFENSE) if math.hypot(d.x - c.x, d.y - c.y) <= CONTACT_YARDS}
    if rec.get('caughtX') is None:
        rec['caughtX'] = c.x
    rec['touched'] |= near
    if near and rec.get('first') is None:
        rec['first'] = (self.clock, c.x)
        rec['s0'] = math.hypot(c.vxs, c.vys)
        d = min((d for d in self.side(FS.DEFENSE) if d.slot in near), key=lambda d: math.hypot(d.x - c.x, d.y - c.y))
        rec['from'] = fromWhere(c.x, c.y, c.vxs, c.vys, d.x, d.y)
    if rec.get('first') is not None and rec.get('s5') is None and self.clock - rec['first'][0] >= 0.5 - 1e-6:
        rec['s5'] = math.hypot(c.vxs, c.vys)
    rec['last'] = (self.clock, c.x)
    rec['sLast'] = math.hypot(c.vxs, c.vys)
    return r


FS.FieldState.step = step
rows = []
kind = sys.argv[2] if len(sys.argv) > 2 else 'catch'
for i in range(int(sys.argv[1])):
    rec.clear(); rec['touched'] = set()
    if kind == 'run':
        rng = random.Random(5500001 + i)
        off, dfn = RN.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        o = I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS))
        ok = bool(o.get('tackledBy'))
    else:
        rng = random.Random(6600001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
        ok = o['outcome'] == 'complete' and bool(o.get('tackledBy'))
    if not ok or rec.get('first') is None:
        continue
    (t0, x0), (t1, x1) = rec['first'], rec['last']
    rows.append({'yards': x1 - x0, 'secs': t1 - t0, 'before': x0 - rec['caughtX'], 'touched': len(rec['touched']),
                 'from': rec['from'], 's0': rec.get('s0'), 's5': rec.get('s5', rec.get('sLast'))})
report('sim %s' % kind, rows)
