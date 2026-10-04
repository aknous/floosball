"""The ball carrier's speed on a designed run, every half second from the handoff, and how fast he is on his best
stretch of the play: NFL runs (Big Data Bowl 2019, licensed, local reference only) by where they went (end / tackle /
guard / middle) against the sim's runs (sweeps for end runs, inside runs for the rest).
Usage: python tools/nfl_reference/bdb2019_back_speed.py nfl [games] | sim [carries] [seed]"""
import collections, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
AFTER = (0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0)


def report(rows, label):
    print(label)
    for g in ('end', 'inside'):
        rs = [r for r in rows if r['g'] == g]
        if not rs:
            continue
        cells = []
        for t in AFTER:
            v = [r['sp'][t] for r in rs if t in r['sp']]
            cells.append('+%.1f %4.1f' % (t, st.median(v)) if len(v) >= 20 else '+%.1f   - ' % t)
        top = [max(r['sp'].values()) for r in rs if r['sp']]
        print('  %-6s (%4d)  %s   best p50 %.1f p90 %.1f' % (g, len(rs), '  '.join(cells), st.median(top),
                                                         sorted(top)[int(0.9 * len(top))]))


def nfl(nGames=999):
    import bdb2019_end_runs as E
    ps = E.plays()
    rows = []
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        for k, fr in E.track(path, {k for k in ps if k[0] == gid}).items():
            ids = sorted(fr)
            ev = {}
            for f in ids:
                for v in fr[f].values():
                    if v[3] not in ('NA', ''):
                        ev.setdefault(v[3], f)
            hand = ev.get('handoff')
            if hand is None:
                continue
            end = min((ev[e] for e in ('tackle', 'out_of_bounds', 'touchdown') if e in ev), default=ids[-1])
            f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            side = ps[k]['side']
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            sp = {}
            for t in AFTER:
                f = hand + int(round(t * 10))
                if f + 1 <= end and f - 1 in fr and f + 1 in fr and car in fr[f - 1] and car in fr[f + 1]:
                    sp[t] = math.hypot(fr[f + 1][car][0] - fr[f - 1][car][0], fr[f + 1][car][1] - fr[f - 1][car][1]) / 0.2
            rows.append({'g': 'end' if ps[k]['gap'] == 'end' else 'inside', 'sp': sp})
    report(rows, 'NFL runs: carrier speed after the handoff (yd/s, p50)')


def sim(n=300, seed=7):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import field_state as FS
    import initiative as I
    import realrun_check as RN
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        off, dfn = RN.carry(rng)
        side = 'left' if rng.random() < 0.5 else 'right'
        sweep = i % 2 == 0
        gap = ('D-' if sweep else rng.choice(('A-', 'B-', 'C-'))) + side
        s = {'hand': None, 'sp': {}}

        def obs(field, phase, _s=s):
            if field.ballCarrier != 'rb':
                return
            if _s['hand'] is None:
                _s['hand'] = field.clock
            for t in AFTER:
                if t not in _s['sp'] and field.clock - _s['hand'] >= t - 1e-9:
                    a = field.get('rb')
                    _s['sp'][t] = math.hypot(a.vxs, a.vys)
        I.resolveRun(off, dfn, gap=gap, concept='sweep' if sweep else 'inside', rng=rng, observer=obs,
                     formation=os.environ.get('SWEEP_FORM') or rng.choice(FS.RUN_FORMATIONS))
        rows.append({'g': 'end' if sweep else 'inside', 'sp': s['sp']})
    report(rows, 'sim runs: carrier speed after the handoff (yd/s, p50)')


if __name__ == '__main__':
    if sys.argv[1:2] == ['sim']:
        sim(int(sys.argv[2]) if len(sys.argv) > 2 else 300, int(sys.argv[3]) if len(sys.argv) > 3 else 7)
    else:
        nfl(int(sys.argv[2]) if len(sys.argv) > 2 else 999)
