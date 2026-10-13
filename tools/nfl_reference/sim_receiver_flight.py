"""The engine side of `bdb2026_receiver_flight` on full real-roster pass plays (`realroster_check.buildPass`): the targeted
wide receiver's speed at the release, over the flight and at the catch, and how far downfield he has run at each of
TIMES -- beside the NFL's (flight speeds from `bdb2026_receiver_flight`, the run from `bdb2026_man_separation`).
Usage: python tools/nfl_reference/sim_receiver_flight.py N [CONST=VALUE ...]  (field_state, or I.NAME for initiative)"""
import sys, math, random, logging
import numpy as np
import pandas as pd
from multiprocessing import Pool
sys.path.insert(0, '.'); sys.path.insert(0, 'tools/nfl_reference')
N = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 1500
SETS = [a.split('=', 1) for a in sys.argv[2:] if '=' in a]
TIMES = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)
FINAL = 0.3                      # s: his speed at the catch is over the last of the flight (`FINAL_FRAMES`)
ROUTES = ('GO', 'POST', 'CORNER', 'OUT', 'IN', 'SLANT', 'HITCH', 'CROSS')


def _set():
    import field_state as FS, initiative as I
    for k, v in SETS:
        mod = I if k.startswith('I.') else FS
        k = k[2:] if k.startswith('I.') else k
        try:
            v = float(v)
        except ValueError:
            pass
        setattr(mod, k, v)


def run(i):
    logging.disable(logging.CRITICAL)
    _set()
    import field_state as FS, initiative as I, realroster_check as RC
    RC.VERBOSE = False
    tr, meta = [], {}
    orig = FS.FieldState.step

    def step(self, *a, **k):
        b0 = self.ball
        out = orig(self, *a, **k)
        pos = {s: (self.get(s).x, self.get(s).y) for s in ('wr1', 'wr2') if self.get(s) is not None}
        b = self.ball
        tr.append((self.clock, pos, b.to if b is not None else None, b0 is not None and b is None))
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
    if slot not in ('wr1', 'wr2'):
        return None
    land = next((k for k in range(thr, len(tr)) if tr[k][2] is None), None)
    if land is None or land - thr < 2:
        return None
    route = con['receivers'][slot]['route']
    path = lambda a, b: sum(math.hypot(tr[k + 1][1][slot][0] - tr[k][1][slot][0], tr[k + 1][1][slot][1] - tr[k][1][slot][1])
                            for k in range(a, b) if slot in tr[k][1] and slot in tr[k + 1][1])
    t0, t1 = tr[thr][0], tr[land][0]
    k0 = max(0, thr - 2)
    sThrow = path(k0, thr) / max(1e-6, tr[thr][0] - tr[k0][0])
    kf = next((k for k in range(thr, land) if tr[k][0] >= t1 - FINAL), thr)
    row = dict(route=FS.ROUTE_START.get(route), engineRoute=route, sThrow=sThrow, flight=t1 - t0,
               sFlight=path(thr, land) / (t1 - t0), sCatch=path(kf, land) / max(1e-6, t1 - tr[kf][0]),
               thrownAt=t0, outcome=o.get('outcome'))
    x0 = tr[0][1][slot][0]
    for T in TIMES:
        k = next((j for j, x in enumerate(tr) if x[0] >= T - 1e-9), None)
        if k is not None and k <= land:
            row['run%.1f' % T] = tr[k][1][slot][0] - x0
    return row


if __name__ == '__main__':
    import bdb2026_receiver_flight as RF, bdb2026_man_separation as M
    with Pool(3) as p:
        rows = [x for x in p.map(run, range(N), chunksize=16) if x]
    t = pd.DataFrame(rows)
    nf = pd.read_json(RF.OUT, lines=True)
    ns = pd.read_json(M.OUT, lines=True)
    ns = ns[ns.pos == 'WR']
    m = lambda v: '%5.2f' % v.dropna().median() if v.notna().sum() >= 5 else '    -'
    print('targeted WRs, medians: speed yd/s at the release / over the flight / at the catch | flight s | thrown s')
    for r in ROUTES:
        g, h = t[t.route == r], nf[nf.route == r]
        if len(g) < 5:
            continue
        print('  %-6s engine n %4d | %s %s %s | %s | %s' % (r, len(g), m(g.sThrow), m(g.sFlight), m(g.sCatch), m(g.flight),
                                                           m(g.thrownAt)))
        print('  %-6s NFL    n %4d | %s %s %s | %s |' % ('', len(h), m(h.sThrow), m(h.sFlight), m(h.sCatch), m(h.flight)))
    print('\ndownfield from where he lined up (yd) at ' + ' '.join('%5.1fs' % x for x in TIMES)
          + '   (NFL: man coverage, targeted, `bdb2026_man_separation`)')
    for r in ROUTES:
        g, h = t[t.route == r], ns[ns.route == r]
        if len(g) < 5:
            continue
        print('  %-6s engine | ' % r + ' '.join('%6s' % m(g['run%.1f' % x]) if 'run%.1f' % x in g else '     -' for x in TIMES))
        print('  %-6s NFL    | ' % '' + ' '.join('%6s' % m(h['run%.1f' % x]) for x in TIMES))
    print('\n  by engine route: n | release / flight / catch speed | thrown')
    for r, g in t.groupby('engineRoute'):
        if len(g) >= 10:
            print('  %-12s %4d | %s %s %s | %s' % (r, len(g), m(g.sThrow), m(g.sFlight), m(g.sCatch), m(g.thrownAt)))
    if '--json' in sys.argv:
        t.to_json(sys.argv[sys.argv.index('--json') + 1], orient='records', lines=True)
