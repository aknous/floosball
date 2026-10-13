"""The engine side of `bdb2026_release_timing` on full real-roster pass plays (`realroster_check.buildPass`, the game's
concepts and read orders, 11 on 11): every throw to a receiver, his break and the release by the NFL's own `timing()`, and
where in the progression he was. ⚠️ Measure release timing HERE, not in the pitch-and-catch or man drill: a drill has
one receiver, so every route is the first read, and a crosser or a flat -- rarely a first read -- comes out a second
early there (2026-10-13). Usage: python tools/nfl_reference/sim_release_timing.py N [CONST=VALUE ...]  (field_state, or
I.NAME for initiative; run from the repo root)"""
import sys, math, random, logging
import numpy as np
import pandas as pd
from multiprocessing import Pool
sys.path.insert(0, '.'); sys.path.insert(0, 'tools/nfl_reference')
N = int(sys.argv[1]) if len(sys.argv) > 1 else 1500
SETS = [a.split('=', 1) for a in sys.argv[2:] if '=' in a]


def _set():
    import field_state as FS, initiative as I
    for k, v in SETS:
        mod = I if k.startswith('I.') else FS
        k = k[2:] if k.startswith('I.') else k
        try:
            v = float(v)
        except ValueError:
            pass
        if v in ('0', '1', 'True', 'False'):
            v = v in ('1', 'True')
        setattr(mod, k, v)


def run(i):
    logging.disable(logging.CRITICAL)
    _set()
    import field_state as FS, initiative as I, realroster_check as RC
    import bdb2026_release_timing as B
    RC.VERBOSE = False
    tr, meta = [], {}
    orig = FS.FieldState.step

    def step(self, *a, **k):
        out = orig(self, *a, **k)
        if 'los' not in meta:
            meta['los'] = self.los
            q = self.get('qb')
            meta['qby'] = q.y if q is not None else 0.0
        pos = {s: (self.get(s).x, self.get(s).y) for s in ('wr1', 'wr2', 'te', 'rb') if self.get(s) is not None}
        b = self.ball
        tr.append((self.clock, pos, b.to if b is not None else None))
        return out
    FS.FieldState.step = step
    try:
        rng = random.Random(8800001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
    except Exception:
        return None
    finally:
        FS.FieldState.step = orig
    thr = next((k for k, x in enumerate(tr) if x[2] is not None), None)
    if thr is None:
        return None
    slot = tr[thr][2]
    route = con['receivers'].get(slot, {}).get('route')
    label = FS.ROUTE_START.get(route)
    if label not in B.ROUTES:
        return None
    s, nxt = [], 0.0
    for x in tr:
        if x[0] + 1e-9 >= nxt and slot in x[1]:
            s.append(x); nxt += 0.1
    ti = next((k for k, x in enumerate(s) if x[2] is not None), None)
    if ti is None:
        return None
    xs, ys = [x[1][slot][0] for x in s], [x[1][slot][1] for x in s]
    inward = -1.0 if ys[0] > meta['qby'] else 1.0
    t = B.timing(xs, ys, 1.0, inward, label, ti)
    if not t:
        return None
    order = list(con.get('order') or ())
    t.update(route=label, engineRoute=route, slot=slot, concept=con.get('name'),
             readIdx=(order.index(slot) + 1) if slot in order else 9, outcome=o.get('outcome'))
    return t


if __name__ == '__main__':
    with Pool(3) as p:
        rows = [x for x in p.map(run, range(N), chunksize=16) if x]
    t = pd.DataFrame(rows)
    q = lambda v: '%5.2f %5.2f %5.2f' % tuple(np.percentile(v, [25, 50, 75])) if len(v) else '-'
    # the NFL's are targeted wide receivers, so the comparable rows are the wide receivers'
    print('ENGINE full plays: release against the break, targeted WIDE RECEIVERS (p25 p50 p75)')
    for rt, g in t[t['slot'].isin(['wr1', 'wr2'])].groupby('route'):
        print('  %-7s n %4d after %s | break %s | thrown %s | breakRun %s' % (rt, len(g), q(g['after']), q(g['breakT']),
              q(g['thrownT']), q(g['breakRun'])))
    print('\nENGINE full plays: every targeted receiver (the back and the tight end too)')
    for rt, g in t.groupby('route'):
        print('  %-7s n %4d after %s | break %s | thrown %s | breakRun %s' % (rt, len(g), q(g['after']), q(g['breakT']),
              q(g['thrownT']), q(g['breakRun'])))
    print('\n  by engine route and slot: n | after p50 | thrown p50 | read index shares')
    for (r, sl), g in t.groupby(['engineRoute', 'slot']):
        if len(g) < 10:
            continue
        print('  %-12s %-3s %4d | %5.2f | %5.2f | %s' % (r, sl, len(g), g['after'].median(), g['thrownT'].median(),
              ' '.join('%d:%.0f%%' % (k, 100.0 * v) for k, v in g['readIdx'].value_counts(normalize=True).sort_index().items())))
    if '--json' in sys.argv:
        t.to_json(sys.argv[sys.argv.index('--json') + 1], orient='records', lines=True)
