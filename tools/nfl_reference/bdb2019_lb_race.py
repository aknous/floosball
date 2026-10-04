"""The race to the edge on an outside run, from the snap: how wide the back is, how wide the most play-side linebacker
is, and how often a linebacker is outside the back and in front of him -- NFL end runs (Big Data Bowl 2019, licensed,
local reference only) against the sim's sweeps, optionally for one formation.

Wide is yards toward the side the run went, from where the ball was snapped. Linebackers: ILB/MLB/OLB/LB in the NFL;
the sim's off-ball front men (`de`, `dl5`, `lb`), as `bdb2019_sweep_flow.py` groups them.
Usage: python tools/nfl_reference/bdb2019_lb_race.py nfl [games] [FORMATION] | sim [carries] [seed] [formation]"""
import collections, csv, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
LB_POS = ('ILB', 'MLB', 'OLB', 'LB')
SIM_LB = ('de', 'dl5', 'lb')
TIMES = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)


def report(rows, label):
    """rows: per play, {t: (backWide, backDepth, [(lbWide, lbDepth), ...])}."""
    print('%s (%d)' % (label, len(rows)))
    for t in TIMES:
        bw, lw, gap, ahead, sp = [], [], [], 0, []
        n = 0
        for r in rows:
            if t not in r:
                continue
            b, bd, lbs, vel = r[t]
            if vel:
                sp.append(vel)
            if not lbs:
                continue
            n += 1
            bw.append(b)
            top = max(lbs, key=lambda p: p[0])
            lw.append(top[0])
            gap.append(top[0] - b)
            if any(w > b and d > bd for w, d in lbs):
                ahead += 1
        if n >= 20:
            print('  snap +%.1f s  back wide %5.1f   most play-side LB wide %5.1f   LB minus back %+5.1f   '
                  'a LB outside him and in front %3.0f%%   (n %d)' % (
                      t, st.median(bw), st.median(lw), st.median(gap), 100.0 * ahead / n, n))
            if sp:
                print('               back speed %.1f yd/s: across %.1f, downfield %.1f (p50)' % (
                    st.median(v[0] for v in sp), st.median(v[1] for v in sp), st.median(v[2] for v in sp)))


def nfl(nGames=999, form=None):
    import bdb2019_end_runs as E
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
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
            row = {}
            for t in TIMES:
                f = snap + int(round(t * 10))
                if f > end or f not in fr or car not in fr[f]:
                    continue
                c = fr[f][car]
                lbs = [(out * (v[1] - ball[1]), sx * (v[0] - ball[0])) for who, v in fr[f].items()
                       if who != 'ball' and v[2] != side and pos.get(who) in LB_POS]
                v = ((fr[f + 1][car][0] - fr[f - 1][car][0]) / 0.2, (fr[f + 1][car][1] - fr[f - 1][car][1]) / 0.2) if (
                    f - 1 in fr and f + 1 in fr and car in fr[f - 1] and car in fr[f + 1]) else None
                row[t] = (out * (c[1] - ball[1]), sx * (c[0] - ball[0]), lbs,
                          (math.hypot(*v), out * v[1], sx * v[0]) if v else None)
            rows.append(row)
    report(rows, 'NFL end runs' + (' from ' + form if form else ''))


def sim(n=300, seed=7, form=None):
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
        row = {}

        def obs(field, phase, _r=row):
            for t in TIMES:
                if t not in _r and field.clock >= t - 1e-9 and field.ballCarrier in ('rb', None):
                    b = field.get('rb')
                    lbs = [(out * d.y, d.x - field.los) for d in field.side(FS.DEFENSE) if d.slot in SIM_LB]
                    _r[t] = (out * b.y, b.x - field.los, lbs, (math.hypot(b.vxs, b.vys), out * b.vys, b.vxs))
        I.resolveRun(off, dfn, gap='D-' + side, concept='sweep', rng=rng, observer=obs,
                     formation=form or rng.choice(FS.RUN_FORMATIONS))
        rows.append(row)
    report(rows, 'sim sweeps' + (' from ' + form if form else ''))


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 300, int(a[2]) if len(a) > 2 else 7, a[3] if len(a) > 3 else None)
    else:
        nfl(int(a[1]) if len(a) > 1 else 999, a[2] if len(a) > 2 else None)
