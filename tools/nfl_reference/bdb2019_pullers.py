"""Pulling linemen on outside runs: how often the play-side guard or tackle pulls, and where pullers are -- wide toward the
run's side from where the ball was snapped, and depth from the line -- with their speed across, every half second from
the snap. NFL end runs (Big Data Bowl 2019, licensed, local reference only) against the sim's sweeps.

A puller is an offensive lineman who, 1.5 s after the snap, has moved more than 2 yards toward the run's side and is
still behind the line. Usage: python tools/nfl_reference/bdb2019_pullers.py nfl [games] [FORMATION] | sim [n] [seed] [form]"""
import collections, csv, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
TIMES = (0.5, 1.0, 1.5, 2.0, 2.5)
OL = ('C', 'G', 'T', 'OG', 'OT')


def report(rows, plays, label):
    print('%s: %d plays, a puller on %.0f%% of them, %d pullers' % (
        label, plays, 100.0 * len({r['play'] for r in rows}) / max(1, plays), len(rows)))
    for t in TIMES:
        w = [r['p'][t][0] for r in rows if t in r['p']]
        d = [r['p'][t][1] for r in rows if t in r['p']]
        v = [r['p'][t][2] for r in rows if t in r['p'] and r['p'][t][2] is not None]
        b = [r['p'][t][3] for r in rows if t in r['p'] and r['p'][t][3] is not None]
        if len(w) >= 10:
            print('  snap +%.1f s  puller wide p50 %5.1f  depth %5.1f  across %4.1f yd/s   (back wide %5.1f)   n %d' % (
                t, st.median(w), st.median(d), st.median(v) if v else float('nan'), st.median(b) if b else float('nan'),
                len(w)))


def nfl(nGames=999, form=None):
    import bdb2019_end_runs as E
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
    ps = {k: v for k, v in E.plays().items() if v['gap'] == 'end' and (form is None or v['form'] == form)}
    rows, plays = [], 0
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
            plays += 1
            f15 = snap + 15
            if f15 not in fr:
                continue
            for who, v in fr[snap].items():
                if who == 'ball' or v[2] != side or pos.get(who) not in OL or who not in fr[f15]:
                    continue
                moved = out * (fr[f15][who][1] - v[1])
                depth = sx * (fr[f15][who][0] - ball[0])
                if moved <= float(os.environ.get('PULL_MOVED', '2.0')) or depth > 0.0:
                    continue
                p = {}
                for t in TIMES:
                    f = snap + int(round(t * 10))
                    if f > end or f not in fr or who not in fr[f]:
                        continue
                    vy = ((fr[f + 1][who][1] - fr[f - 1][who][1]) / 0.2 * out
                          if f - 1 in fr and f + 1 in fr and who in fr[f - 1] and who in fr[f + 1] else None)
                    bw = out * (fr[f][car][1] - ball[1]) if car in fr[f] else None
                    p[t] = (out * (fr[f][who][1] - ball[1]), sx * (fr[f][who][0] - ball[0]), vy, bw)
                rows.append({'play': k, 'p': p})
    report(rows, plays, 'NFL end runs' + (' from ' + form if form else ''))


def sim(n=200, seed=7, form=None):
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
        st_ = {'pullers': None}

        def obs(field, phase, _s=st_, _i=i):
            if _s['pullers'] is None:
                _s['pullers'] = {a.slot: {} for a in field.side(FS.OFFENSE)
                                 if isinstance(FS.liveObjective(a), FS.LeadBlock) and FS.liveObjective(a).pull}
            b = field.get('rb')
            for slot, p in _s['pullers'].items():
                m = field.get(slot)
                for t in TIMES:
                    if t not in p and field.clock >= t - 1e-9:
                        p[t] = (out * m.y, m.x - field.los, out * m.vys, out * b.y)
        I.resolveRun(off, dfn, gap='D-' + side, concept='sweep', rng=rng, observer=obs,
                     formation=form or rng.choice(FS.RUN_FORMATIONS))
        for slot, p in (st_['pullers'] or {}).items():
            rows.append({'play': i, 'p': p})
    report(rows, n, 'sim sweeps' + (' from ' + form if form else ''))


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 200, int(a[2]) if len(a) > 2 else 7, a[3] if len(a) > 3 else None)
    else:
        nfl(int(a[1]) if len(a) > 1 else 999, a[2] if len(a) > 2 else None)
