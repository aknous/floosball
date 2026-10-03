"""How a defense flows to an outside run: each position group's speed toward the sideline the run is going to, every half
second from the handoff. NFL end runs (Big Data Bowl 2019, licensed, local reference only) against the sim's sweeps.

Groups: DL (DE/DT/NT; the sim's dl1-dl4), LB (ILB/MLB/OLB/LB; the sim's de, dl5 and lb -- its off-ball front men), DB
(CB/S/SS/FS/DB; the sim's corners and safeties). Positive = flowing toward the run's sideline.
Usage: python tools/nfl_reference/bdb2019_sweep_flow.py nfl [games] | sim [carries] [seed]"""
import collections, csv, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
GROUP = {'DE': 'DL', 'DT': 'DL', 'NT': 'DL', 'ILB': 'LB', 'MLB': 'LB', 'OLB': 'LB', 'LB': 'LB',
         'CB': 'DB', 'S': 'DB', 'SS': 'DB', 'FS': 'DB', 'DB': 'DB'}
SIM_GROUP = {'dl1': 'DL', 'dl2': 'DL', 'dl3': 'DL', 'dl4': 'DL', 'de': 'LB', 'dl5': 'LB', 'lb': 'LB',
             'cb1': 'DB', 'cb2': 'DB', 's': 'DB', 's2': 'DB'}
TIMES = (0.0, 0.5, 1.0, 1.5, 2.0)


def report(flow, label):
    print(label)
    for g in ('DL', 'LB', 'DB'):
        cells = []
        for t in TIMES:
            v = flow.get((g, t), [])
            cells.append('%+.1f' % st.median(v) if len(v) >= 10 else '  - ')
        print('  %-3s ' % g + '  '.join('+%.1fs %s' % (t, c) for t, c in zip(TIMES, cells)))


def nfl(nGames=999):
    import bdb2019_end_runs as E
    pos = {r['nflId']: GROUP.get(r['PositionAbbr']) for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
    ps = {k: v for k, v in E.plays().items() if v['gap'] == 'end'}
    flow = collections.defaultdict(list)
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        wanted = {k for k in ps if k[0] == gid}
        for k, fr in E.track(path, wanted).items():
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
            last = max(f for f in ids if f <= end and car in fr[f])
            out = 1.0 if fr[last][car][1] >= fr[hand][car][1] else -1.0
            for t in TIMES:
                f = hand + int(round(t * 10))
                if f + 1 > end or f - 1 not in fr or f + 1 not in fr:
                    continue
                for who, v in fr[f].items():
                    if who == 'ball' or v[2] == side or pos.get(who) is None:
                        continue
                    if who in fr[f - 1] and who in fr[f + 1]:
                        vy = (fr[f + 1][who][1] - fr[f - 1][who][1]) / 0.2
                        flow[(pos[who], t)].append(out * vy)
    report(flow, 'NFL end runs: speed toward the run\'s sideline (yd/s), median')


def sim(n=300, seed=7):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import field_state as FS
    import initiative as I
    import realrun_check as RN
    rng = random.Random(seed)
    flow = collections.defaultdict(list)
    for i in range(n):
        off, dfn = RN.carry(rng)
        side = 'left' if rng.random() < 0.5 else 'right'
        out = -1.0 if side == 'left' else 1.0
        st_ = {'hand': None, 'done': set()}

        def obs(field, phase, _s=st_):
            if field.ballCarrier != 'rb':
                return
            if _s['hand'] is None:
                _s['hand'] = field.clock
            t = round((field.clock - _s['hand']) * 2.0) / 2.0
            if t in TIMES and t not in _s['done']:
                _s['done'].add(t)
                for d in field.side(FS.DEFENSE):
                    g = SIM_GROUP.get(d.slot)
                    if g:
                        flow[(g, t)].append(out * d.vys)
        I.resolveRun(off, dfn, gap='D-' + side, concept='sweep', rng=rng, observer=obs,
                     formation=rng.choice(FS.RUN_FORMATIONS))
    report(flow, 'sim sweeps: speed toward the run\'s sideline (yd/s), median')


if __name__ == '__main__':
    if sys.argv[1:2] == ['sim']:
        sim(int(sys.argv[2]) if len(sys.argv) > 2 else 300, int(sys.argv[3]) if len(sys.argv) > 3 else 7)
    else:
        nfl(int(sys.argv[2]) if len(sys.argv) > 2 else 999)
