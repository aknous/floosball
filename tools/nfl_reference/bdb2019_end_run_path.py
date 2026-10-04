"""The back's path on an outside run, from the snap: how wide (yards toward the side he ran to, from where the ball was
snapped) and how deep (yards past the line) he is at the handoff and every half second after, NFL end runs (Big Data
Bowl 2019, licensed, local reference only) against the sim's sweeps.
Usage: python tools/nfl_reference/bdb2019_end_run_path.py nfl [games] | sim [carries] [seed]"""
import collections, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
AFTER = (0.0, 0.5, 1.0, 1.5, 2.0, 2.5)


def report(rows, label):
    q = lambda v, p: sorted(v)[min(len(v) - 1, int(p * len(v)))] if v else float('nan')
    print('%s (%d)' % (label, len(rows)))
    print('  handoff at %.2f s after the snap (p50); the back there %.1f wide, %.1f past the line' % (
        q([r['hand'] for r in rows], .5), q([r['path'][0.0][0] for r in rows if 0.0 in r['path']], .5),
        q([r['path'][0.0][1] for r in rows if 0.0 in r['path']], .5)))
    print('  at the snap he stood %.1f wide, %.1f behind the line; at the handoff he was moving across at %.1f yd/s (p50)' % (
        q([r['start'][0] for r in rows], .5), -q([r['start'][1] for r in rows], .5), q([r.get('across', 0.0) for r in rows], .5)))
    for t in AFTER[1:]:
        w = [r['path'][t][0] for r in rows if t in r['path']]
        d = [r['path'][t][1] for r in rows if t in r['path']]
        if len(w) >= 20:
            print('  +%.1f s from the handoff: wide p25 %5.1f p50 %5.1f p75 %5.1f   past the line p50 %5.1f   (n %d)' % (
                t, q(w, .25), q(w, .5), q(w, .75), q(d, .5), len(w)))


def nfl(nGames=999, form=None):
    import bdb2019_end_runs as E
    ps = {k: v for k, v in E.plays().items() if v['gap'] == 'end' and (form is None or v['form'] == form)}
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
            snap, hand = ev.get('ball_snap'), ev.get('handoff')
            if snap is None or hand is None or 'ball' not in fr[snap]:
                continue
            end = min((ev[e] for e in ('tackle', 'out_of_bounds', 'touchdown') if e in ev), default=ids[-1])
            ball = fr[snap]['ball']
            side = ps[k]['side']
            off = [v for kk, v in fr[snap].items() if kk != 'ball' and v[2] == side]
            sx = 1.0 if st.mean(v[0] for v in off) < ball[0] else -1.0
            f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            last = max(f for f in ids if f <= end and car in fr[f])
            out = 1.0 if fr[last][car][1] >= fr[hand][car][1] else -1.0
            p = {}
            for t in AFTER:
                f = hand + int(round(t * 10))
                if f <= end and f in fr and car in fr[f]:
                    p[t] = (out * (fr[f][car][1] - ball[1]), sx * (fr[f][car][0] - ball[0]))
            hv = (fr[hand + 1][car][1] - fr[hand - 1][car][1]) / 0.2 if (hand - 1 in fr and hand + 1 in fr and car in fr[hand - 1]
                                                                         and car in fr[hand + 1]) else 0.0
            rows.append({'hand': (hand - snap) * 0.1, 'path': p, 'across': out * hv, 'yards': ps[k]['yards'], 'oob': ps[k]['oob'],
                         'start': (out * (fr[snap][car][1] - ball[1]), sx * (fr[snap][car][0] - ball[0]))})
    report(rows, 'NFL end runs' + (' from ' + form if form else ''))
    y = [r['yards'] for r in rows]
    print('  ypc %.2f  p50 %.1f  stuffed %.0f%%  out of bounds %.0f%%' % (
        st.mean(y), st.median(y), 100 * sum(v <= 0 for v in y) / len(y), 100 * sum(r['oob'] for r in rows) / len(rows)))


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
        out = -1.0 if side == 'left' else 1.0
        s = {'hand': None, 'path': {}}

        def obs(field, phase, _s=s):
            a = field.get('rb')
            if field.ballCarrier != 'rb':
                return
            if _s['hand'] is None:
                _s['hand'] = field.clock
            t = round((field.clock - _s['hand']) * 2.0) / 2.0
            if t in AFTER and t not in _s['path']:
                _s['path'][t] = (out * a.y, a.x - field.los)
        start = {}

        def obs2(field, phase, _s=s, _st=start):
            if not _st:
                b = field.get('rb')
                _st['p'] = (out * b.y, b.x - field.los)
            if field.ballCarrier == 'rb' and 'across' not in _s:
                _s['across'] = out * field.get('rb').vys
            obs(field, phase)
        I.resolveRun(off, dfn, gap='D-' + side, concept='sweep', rng=rng, observer=obs2,
                     formation=os.environ.get('SWEEP_FORM') or rng.choice(FS.RUN_FORMATIONS))
        if s['hand'] is not None:
            s['start'] = start.get('p', (0.0, 0.0))
            rows.append(s)
    report(rows, 'sim sweeps')


if __name__ == '__main__':
    if sys.argv[1:2] == ['sim']:
        sim(int(sys.argv[2]) if len(sys.argv) > 2 else 300, int(sys.argv[3]) if len(sys.argv) > 3 else 7)
    else:
        nfl(int(sys.argv[2]) if len(sys.argv) > 2 else 999, sys.argv[3] if len(sys.argv) > 3 else None)
