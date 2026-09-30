"""The sim's pass-bys, measured the way `bdb_repursuit.py` measures the NFL's: a defender within PASS_BY_YARDS
going from ahead of the ball carrier to level with or behind him (along the carrier's heading), then his speed,
the gap and the closing rate 0 / 0.5 / 1.0 s on, and whether he gets back within a yard before the whistle.
usage: sim_repursuit.py N {run|catch}  (run from the repo root)"""
import random, logging, sys, math, collections, statistics as st
sys.path.insert(0, '.')
logging.disable(50)
import field_state as FS, initiative as I, realrun_check as RN, realroster_check as RC
RC.VERBOSE = False

n = int(sys.argv[1]); kind = sys.argv[2] if len(sys.argv) > 2 else 'run'
PASS_BY_YARDS = 3.0
AFTER = (0.0, 0.5, 1.0)
rec = {}
orig = FS.FieldState.step


def step(self, *a, **k):
    r = orig(self, *a, **k)
    c = self.get(self.ballCarrier) if self.ballCarrier else None
    if c is None or c.side != FS.OFFENSE or c.slot == 'qb':
        return r
    t = self.clock
    frame = {m.slot: (m.x, m.y, m.vxs, m.vys) for m in self.side(FS.DEFENSE)}
    frame['_c'] = (c.x, c.y, c.vxs, c.vys)
    rec['frames'].append((t, frame))
    return r


FS.FieldState.step = step


def analyse(frames):
    out = []
    passed, prev = set(), {}
    for idx, (t, fr) in enumerate(frames):
        cx, cy, cvx, cvy = fr['_c']
        cs = math.hypot(cvx, cvy)
        if cs < 1.0:
            continue
        ux, uy = cvx / cs, cvy / cs
        for s, (x, y, vx, vy) in fr.items():
            if s == '_c' or s in passed:
                continue
            rx, ry = x - cx, y - cy
            along = rx * ux + ry * uy
            if prev.get(s, -1) > 0.0 >= along and math.hypot(rx, ry) <= PASS_BY_YARDS:
                passed.add(s)
                row = {'carrier': cs}
                for T in AFTER:
                    j = next((j for j in range(idx, len(frames)) if frames[j][0] >= t + T - 1e-6), None)
                    if j is None:
                        break
                    f2 = frames[j][1]
                    c2 = f2['_c']; d2 = f2[s]
                    dx2, dy2 = d2[0] - c2[0], d2[1] - c2[1]
                    g = math.hypot(dx2, dy2) or 1e-9
                    row[T] = {'speed': math.hypot(d2[2], d2[3]), 'gap': g,
                              'closing': -((d2[2] - c2[2]) * dx2 + (d2[3] - c2[3]) * dy2) / g,
                              'cspeed': math.hypot(c2[2], c2[3])}
                else:
                    row['back'] = any(math.hypot(frames[j][1][s][0] - frames[j][1]['_c'][0],
                                                 frames[j][1][s][1] - frames[j][1]['_c'][1]) <= 1.0
                                      for j in range(idx + 3, len(frames)))
                    row['left'] = frames[-1][0] - t
                    out.append(row)
            prev[s] = along
    return out


rows = []
for i in range(n):
    rec.clear(); rec['frames'] = []
    if kind == 'run':
        rng = random.Random(5500001 + i)
        off, dfn = RN.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS))
    else:
        rng = random.Random(6600001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
        if o['outcome'] != 'complete':
            continue
    rows += analyse(rec['frames'])
print('sim %s pass-bys within %.0f yards: %d' % (kind, PASS_BY_YARDS, len(rows)))
for T in AFTER:
    v = [r[T] for r in rows if T in r]
    print('  +%.1fs  defender speed p50 %.1f  carrier %.1f  gap p50 %.1f  closing p50 %+.1f yd/s' % (
        T, st.median(x['speed'] for x in v), st.median(x['cspeed'] for x in v),
        st.median(x['gap'] for x in v), st.median(x['closing'] for x in v)))
print('  time from the pass-by to the whistle p25/p50/p75 %.1f / %.1f / %.1f s' % tuple(
    st.quantiles([r['left'] for r in rows], n=4)))
print('  carrier speed at the pass-by p50 %.1f;  defender back within a yard before the whistle: %.0f%%' % (
    st.median(r['carrier'] for r in rows), 100 * sum(r['back'] for r in rows) / len(rows)))
