"""How the offensive line moves on an outside run: each lineman by his place in the line at the snap (play-side tackle
to backside tackle), his movement toward the run's side and downfield from where he lined up, every half second from
the snap -- NFL end runs (Big Data Bowl 2019, licensed, local reference only) against the sim's sweeps.
Usage: python tools/nfl_reference/bdb2019_line_flow.py nfl [games] [FORMATION] | sim [carries] [seed] [formation]"""
import collections, csv, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
TIMES = (0.5, 1.0, 1.5, 2.0, 2.5)
OL_POS = ('C', 'G', 'T', 'OG', 'OT')
DL_POS = ('DE', 'DT', 'NT')
PLACES = ('PS tackle', 'PS guard', 'center', 'BS guard', 'BS tackle')
DPLACES = ('PS end', 'PS tackle', 'BS tackle', 'BS end')
DEFENSE = os.environ.get('LINE') == 'defense'     # LINE=defense: the four down linemen instead


def report(moves, label, n):
    print('%s (%d plays): across toward the run / downfield from his alignment, p50' % (label, n))
    for i, name in enumerate(DPLACES if DEFENSE else PLACES):
        cells = []
        for t in TIMES:
            v = moves.get((i, t), [])
            cells.append('%+5.1f/%+4.1f' % (st.median(x[0] for x in v), st.median(x[1] for x in v)) if len(v) >= 10
                         else '     -    ')
        print('  %-10s ' % name + '  '.join('%.1fs %s' % (t, c) for t, c in zip(TIMES, cells)))


def nfl(nGames=999, form=None):
    import bdb2019_end_runs as E
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
    ps = {k: v for k, v in E.plays().items() if v['gap'] == 'end' and (form is None or v['form'] == form)}
    moves = collections.defaultdict(list)
    n = 0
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
            off0 = [v for kk, v in fr[snap].items() if kk != 'ball' and v[2] == side]
            sx = 1.0 if st.mean(v[0] for v in off0) < ball[0] else -1.0
            f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            last = max(f for f in ids if f <= end and car in fr[f])
            out = 1.0 if fr[last][car][1] >= fr[hand][car][1] else -1.0
            if DEFENSE:
                ol = [kk for kk, v in fr[snap].items() if kk != 'ball' and v[2] != side and pos.get(kk) in DL_POS]
                if len(ol) != 4:
                    continue
            else:
                ol = [kk for kk, v in fr[snap].items() if kk != 'ball' and v[2] == side and pos.get(kk) in OL_POS]
                if len(ol) != 5:
                    continue
            ol.sort(key=lambda kk: -out * fr[snap][kk][1])           # play side first
            n += 1
            for i, kk in enumerate(ol):
                x0, y0 = fr[snap][kk][0], fr[snap][kk][1]
                for t in TIMES:
                    f = snap + int(round(t * 10))
                    if f <= end and f in fr and kk in fr[f]:
                        moves[(i, t)].append((out * (fr[f][kk][1] - y0), sx * (fr[f][kk][0] - x0)))
    report(moves, 'NFL end runs' + (' from ' + form if form else ''), n)


def sim(n=200, seed=7, form=None):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import field_state as FS
    import initiative as I
    import realrun_check as RN
    rng = random.Random(seed)
    moves = collections.defaultdict(list)
    for i in range(n):
        off, dfn = RN.carry(rng)
        side = 'left' if rng.random() < 0.5 else 'right'
        out = -1.0 if side == 'left' else 1.0
        s = {}

        def obs(field, phase, _s=s):
            if 'ol' not in _s:
                group = [d for d in field.side(FS.DEFENSE) if d.slot in FS.DEFENSE_LINE and d.onTheLine] if DEFENSE \
                    else [field.get(x) for x in FS.OFFENSE_LINE]
                ol = sorted(group, key=lambda m: -out * m.y)
                _s['ol'] = [(m.slot, m.x, m.y) for m in ol]
            for idx, (slot, x0, y0) in enumerate(_s['ol']):
                m = field.get(slot)
                for t in TIMES:
                    if (idx, t) not in _s and field.clock >= t - 1e-9:
                        _s[(idx, t)] = True
                        moves[(idx, t)].append((out * (m.y - y0), m.x - x0))
        I.resolveRun(off, dfn, gap='D-' + side, concept='sweep', rng=rng, observer=obs,
                     formation=form or os.environ.get('SWEEP_FORM') or rng.choice(FS.RUN_FORMATIONS))
    report(moves, 'sim sweeps' + (' from ' + form if form else ''), n)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 200, int(a[2]) if len(a) > 2 else 7, a[3] if len(a) > 3 else None)
    else:
        nfl(int(a[1]) if len(a) > 1 else 999, a[2] if len(a) > 2 else None)
