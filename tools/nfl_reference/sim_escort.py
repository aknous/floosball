"""The sim's blockers in space, classified the way `bdb_escort.py` classifies the NFL's return team: every 0.5 s,
each blocker (the carrier's teammates, not the quarterback) is engaged / between / ahead / out.
usage: sim_escort.py N {run|return} [FLAG=0|1 ...]  (run from the repo root)
  run    -- run plays, from the handoff
  return -- interception returns, from the pick (the returning team; static-harness dropbacks, so N is dropbacks)"""
import random, logging, sys, math, collections
sys.path.insert(0, '.')
sys.path.insert(0, 'tools/nfl_reference')
logging.disable(50)
import field_state as FS, initiative as I, realrun_check as RN, realroster_check as RC
from bdb_escort import classify, report
RC.VERBOSE = False
n, kind = int(sys.argv[1]), sys.argv[2]
for kv in sys.argv[3:]:
    k, v = kv.split('=')
    setattr(FS, k, v not in ('0', 'False'))
counts = collections.Counter()
last = [0.0]
seen = [0]
orig = FS.FieldState.step


def step(self, *a, **k):
    r = orig(self, *a, **k)
    c = self.get(self.ballCarrier) if self.ballCarrier else None
    if c is None or c.slot == 'qb' or self.clock - last[0] < 0.499:
        return r
    if kind == 'return' and not getattr(self, 'flipped', False):
        return r
    last[0] = self.clock
    seen[0] = 1
    opp = [(d.x, d.y) for d in self.side(FS.DEFENSE) if d.downFor <= 0.0]
    for m in self.side(FS.OFFENSE):
        if m is c or m.slot == 'qb':
            continue
        counts[classify(m.pos, c.pos, c.vxs, c.vys, opp)] += 1
    return r


FS.FieldState.step = step
plays = 0
for i in range(n):
    last[0] = 0.0
    seen[0] = 0
    if kind == 'run':
        rng = random.Random(5500001 + i)
        off, dfn = RN.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS))
    else:
        rng = random.Random(6600001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        I.resolve(of, d, con, dep, rng)
    plays += seen[0]
report('sim %s' % kind, counts, plays)
