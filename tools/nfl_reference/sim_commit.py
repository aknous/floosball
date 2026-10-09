"""The sim's commit, measured against `bdb_commit.py`: in the juke drill (`drills.jukeDrill`) and the open-field tackle
drills, when the Tackle skill commits to a side (`Tackle.side`), how far he is from the runner, how long before they are
closest, and whether the runner went past on the other side. NFL (BDB 2021, from ready): a median 3.8 yd (p25 2.6, p75
5.1), 0.7 s before they meet, wrong 16% (26% when 2-3 yd away). Usage: python tools/nfl_reference/sim_commit.py"""
import math, os, statistics as st, sys
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.join(os.getcwd(), 'tools/viewer'))
import logging; logging.disable(logging.CRITICAL)
import field_state as FS
import football_skills as SK
import drills as D

PASS_YARDS = 1.0
orig = FS.FieldState.step
cur = {}


def step(self, *a, **k):
    out = orig(self, *a, **k)
    rb = self.get('rb')
    for d in self.side(FS.DEFENSE):
        o = d.objective
        if not isinstance(o, SK.Tackle):
            continue
        gap = math.hypot(rb.x - d.x, rb.y - d.y)
        if o.side is not None and cur.get('commit') is None:
            ux, uy = (rb.x - d.x) / max(1e-6, gap), (rb.y - d.y) / max(1e-6, gap)
            cur['commit'] = (self.clock, gap, o.side, (-uy, ux), math.hypot(d.vxs, d.vys))
        if cur.get('closest') is None or gap < cur['closest'][1]:
            cur['closest'] = (self.clock, gap, rb.x - d.x, rb.y - d.y)
    return out


FS.FieldState.step = step
rows = []
for kind, n in (('juke', len(D.jukeConfigs())), ('tackle', len(D.tackleConfigs()))):
    for i in range(n):
        cur.clear()
        D.play(kind, i)
        c, cl = cur.get('commit'), cur.get('closest')
        if c is None or cl is None or cl[1] < PASS_YARDS:
            continue
        nx, ny = c[3]
        passed = 1 if cl[2] * nx + cl[3] * ny > 0 else -1
        rows.append(dict(dist=c[1], lead=cl[0] - c[0], wrong=passed != c[2], speed=c[4]))
print('== the sim\'s commits where the runner passed him on a side: %d' % len(rows))
if len(rows) >= 4:
    print('   distance when he committed: p25 %.1f  p50 %.1f  p75 %.1f yd' % tuple(st.quantiles([r['dist'] for r in rows], n=4)))
    print('   seconds before they were closest: p25 %.1f  p50 %.1f  p75 %.1f s' % tuple(st.quantiles([r['lead'] for r in rows], n=4)))
    print('   his speed when he committed: p25 %.1f  p50 %.1f  p75 %.1f yd/s' % tuple(
        st.quantiles([r['speed'] for r in rows], n=4)))
    print('   committed to the WRONG side: %d of %d (%.0f%%)' % (sum(r['wrong'] for r in rows), len(rows),
                                                             100.0 * sum(r['wrong'] for r in rows) / len(rows)))
