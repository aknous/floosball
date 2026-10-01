"""Does skill matter? Shift every named player on ONE side by a fixed number of rating points (clamped 60-100, the rating range),
hold the other side at the real pool, and see what the plays do.

  tools/skill_sweep.py run off 2000      offense shifted -12 / 0 / +12, defense real
  tools/skill_sweep.py pass def 1500     defense shifted, offense real
"""
import random, logging, sys, statistics as st, collections
sys.path.insert(0, '.')
logging.disable(50)
import field_state as FS, initiative as I, realroster_check as RC
import realrun_check as RR
RC.VERBOSE = False

SKIP = {'readChance', 'closing'}


def shift(d, delta):
    if isinstance(d, dict):
        return {k: (shift(v, delta) if k not in SKIP else v) for k, v in d.items()}
    if isinstance(d, list):
        return [shift(v, delta) for v in d]
    if isinstance(d, (int, float)) and not isinstance(d, bool) and 30.0 <= d <= 100.0:
        return d if delta == 0 else max(60.0, min(100.0, d + delta))
    return d


def runArm(side, delta, n, seed):
    rng = random.Random(seed)
    ys = []
    for i in range(n):
        off, dfn = RR.carry(rng)
        if side == 'off':
            off = dict(off, attrs=shift(off['attrs'], delta), speeds=shift(off['speeds'], delta))
        else:
            dfn = dict(dfn, attrs=shift(dfn['attrs'], delta), speeds=shift(dfn['speeds'], delta))
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        r = I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS))
        ys.append(r['yards'])
    ys.sort()
    m = len(ys)
    return ('ypc %5.2f  p50 %4.1f  stuffs %4.1f%%  10+ %4.1f%%  20+ %4.1f%%' % (
        st.mean(ys), ys[m // 2], 100 * sum(y <= 0 for y in ys) / m, 100 * sum(y >= 10 for y in ys) / m,
        100 * sum(y >= 20 for y in ys) / m))


def passArm(side, delta, n, seed):
    rng = random.Random(seed)
    o = collections.Counter(); yds = []; pres = 0
    for i in range(n):
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        if side == 'off':
            of = shift(of, delta)
            con = dict(con, receivers=shift(con['receivers'], delta))
            d = dict(d, rushers=[dict(r, blocker=(shift(r['blocker'], delta) if r.get('blocker') else None))
                                 for r in d['rushers']])
        else:
            d = dict(d, coverage=shift(d['coverage'], delta), attrs=shift(d['attrs'], delta),
                     speeds=shift(d['speeds'], delta),
                     rushers=[dict(r, rating=shift(r['rating'], delta), speed=shift(r['speed'], delta))
                              for r in d['rushers']])
        r = I.resolve(of, d, con, dep, rng)
        o[r['outcome']] += 1
        pres += bool(r.get('pressured'))
        if r['outcome'] == 'complete':
            yds.append((r.get('airYards') or 0) + (r.get('yac') or 0))
        elif r['outcome'] in ('incomplete', 'interception', 'throwaway'):
            yds.append(0.0)
    att = o['complete'] + o['incomplete'] + o['interception'] + o['throwaway']
    return ('comp %4.1f%%  y/att %4.1f  sack %4.1f%%  int %3.1f%%  pressured %4.1f%%' % (
        100 * o['complete'] / max(1, att), sum(yds) / max(1, att), 100 * o['sack'] / n,
        100 * o['interception'] / max(1, att), 100 * pres / n))


kind, side, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
for delta in (-12, 0, 12):
    f = runArm if kind == 'run' else passArm
    print('%s %s %+3d  %s' % (kind, side, delta, f(side, delta, n, 4040)), flush=True)
