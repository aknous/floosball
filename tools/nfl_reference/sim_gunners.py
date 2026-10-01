"""The sim's gunners against its vises, measured the way `bdb_gunners.py` measures the NFL's.

Usage: python tools/nfl_reference/sim_gunners.py [punts]"""
import math, os, random, statistics as st, sys, collections, logging

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
logging.disable(50)
import field_state as FS
import punt as PU
import realroster_check as RC
from bdb_gunners import q, ARMS

RC.VERBOSE = False


def main(n=200):
    release, clear, pace, speed4, arrival, engaged = [], [], collections.defaultdict(list), [], [], []
    real = FS.FieldState.step
    cur = {}

    def step(self, *a, **k):
        out = real(self, *a, **k)
        if getattr(self, 'kickPlay', False):
            cur.setdefault('rows', []).append((self.clock, {s: (x.x, x.y, x.currentSpeed, x.engagedWith)
                                                            for s, x in self.actors.items()},
                                               self.ball.posAt(self.ball.total) if (self.ball is not None
                                                                                    and self.ball.to == 'pr') else None))
        return out

    FS.FieldState.step = step
    realMuff = PU._muffs

    def muffs(pr, ball, field, rng, knuckle=False, fair=False):
        g = [field.get(s) for s in ('g1', 'g2')]
        cur['arrival'] = min(math.hypot(x.x - pr.x, x.y - pr.y) for x in g if x is not None)
        return realMuff(pr, ball, field, rng, knuckle, fair)

    PU._muffs = muffs
    try:
        for i in range(n):
            cur.clear()
            rng = random.Random(12000 + i)
            k, r, los, hy = PU.harnessPunt(rng)
            PU.resolvePunt(k, r, rng, los=los, hashY=hy)
            rows = cur.get('rows', [])
            if not rows:
                continue
            t0 = rows[0][0]
            first = rows[0][1]
            for g, v in (('g1', 'v1'), ('g2', 'v2')):
                gx0 = first[g][0]
                rel = clr = None
                eng = 0.0
                for t, pos, _b in rows:
                    gx, gy, gs, ge = pos[g]
                    vx, vy, _vs, _ve = pos[v]
                    tt = t - t0 + FS.STEP_SECONDS
                    if ge:
                        eng += FS.STEP_SECONDS
                    if rel is None and gx < vx:                   # downfield is -x in the return team's frame
                        rel = tt
                    if clr is None and math.hypot(gx - vx, gy - vy) > ARMS:
                        clr = tt
                    for mark in (1.0, 2.0, 3.0, 4.0):
                        if abs(tt - mark) < FS.STEP_SECONDS / 2.0:
                            pace[mark].append(gx0 - gx)
                            if mark == 4.0:
                                speed4.append(gs)
                if rel is not None:
                    release.append(rel)
                if clr is not None:
                    clear.append(clr)
                engaged.append(eng)
            if 'arrival' in cur:
                arrival.append(cur['arrival'])
    finally:
        FS.FieldState.step = real
        PU._muffs = realMuff
    print('sim punts %d' % n)
    print('seconds until past his vise     ' + q(release))
    print('seconds until clear of the vise ' + q(clear))
    print('seconds engaged with anybody    ' + q(engaged))
    for mark in (1.0, 2.0, 3.0, 4.0):
        print('downfield at %.0f s               ' % mark + q(pace[mark]))
    print('speed at 4 s (yd/s)             ' + q(speed4))
    print('nearer gunner to the returner at the catch ' + q(arrival))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 200)
