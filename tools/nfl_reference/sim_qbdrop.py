"""The sim's quarterback drop, measured the way `bdb_qbdrop.py` measures the NFL's.

Static-harness dropbacks (`realroster_check.buildPass`), thrown passes only, split by formation
(gun = shotgun / pistol, under centre otherwise). Depth is behind the line of scrimmage.
Usage: python tools/nfl_reference/sim_qbdrop.py N [FLAG=0|1 ...]  (run from the repo root)"""
import logging, random, statistics as st, sys
sys.path.insert(0, '.')
logging.disable(50)
import field_state as FS, initiative as I, realroster_check as RC
RC.VERBOSE = False

args = [a for a in sys.argv[1:] if '=' not in a]
n = int(args[0]) if args else 400
for kv in (a for a in sys.argv[1:] if '=' in a):
    k, v = kv.split('=')
    setattr(I if hasattr(I, k) and not hasattr(FS, k) else FS, k, v not in ('0', 'False'))
TIMES = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)

rec = {}
orig = FS.FieldState.step


def step(self, *a, **k):
    q = self.get('qb')
    if 'd0' not in rec and q is not None:
        rec['d0'] = self.los - q.x
        rec['track'] = []
    r = orig(self, *a, **k)
    if 'throw' not in rec and q is not None:
        if self.ball is not None:
            rec['throw'] = (self.clock, self.los - q.x)
        else:
            rec['track'].append((self.clock, self.los - q.x))
    return r


FS.FieldState.step = step
rows = []
for i in range(n):
    rec.clear()
    rng = random.Random(6600001 + i)
    of, d, con, dep, _r, _q = RC.buildPass(rng)
    I.resolve(of, d, con, dep, rng)
    if 'throw' not in rec:
        continue
    kind = 'gun' if (con.get('formation') or '') in FS.DROPBACK_FORMATIONS else 'under'
    row = {'kind': kind, 'tt': rec['throw'][0], 'atThrow': rec['throw'][1], 'd0': rec['d0'], 'call': dep}
    for T in TIMES:
        at = [dd for t, dd in rec['track'] if t <= T + 1e-9]
        if at and rec['track'][-1][0] >= T - 1e-9:
            row[T] = at[-1]
    rows.append(row)


def q(v):
    v = sorted(v)
    return ('p25 %.1f p50 %.1f p75 %.1f' % (v[len(v) // 4], v[len(v) // 2], v[3 * len(v) // 4])) if v else '-'


for kind in ('gun', 'under'):
    sub = [r for r in rows if r['kind'] == kind]
    if not sub:
        continue
    print('== sim %s: %d throws, depth at the snap %s' % (kind, len(sub), q([r['d0'] for r in sub])))
    print('  by time:  ' + '  '.join('t%.1f %.1f' % (T, st.median(r[T] for r in sub if T in r))
                                    for T in TIMES if sum(T in r for r in sub) >= 20))
    for lo, hi in ((0, 2.0), (2.0, 2.5), (2.5, 3.0), (3.0, 9.0)):
        b = [r for r in sub if lo <= r['tt'] < hi]
        if b:
            print('  thrown %.1f-%.1fs (%3d%%): depth at the throw %s' % (lo, hi, 100 * len(b) // len(sub), q([r['atThrow'] for r in b])))
    for c in sorted({r['call'] for r in sub}):
        b = [r for r in sub if r['call'] == c]
        print('  called drop %.0f (%3d%%): depth at the throw %s' % (c, 100 * len(b) // len(sub), q([r['atThrow'] for r in b])))
