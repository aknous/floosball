"""The corner and the safety on an outside run: where the play-side corner and the nearer safety are, against the back,
from the handoff -- NFL end runs (Big Data Bowl 2019, licensed, local reference only) against the sim's sweeps, measured
the same way on both sides -- and who makes the tackle.

With the offense attacking +x, for the play-side corner (the corner on the side the run goes) and the safety nearer that
side, at the handoff and +0.5 / 1.0 / 1.5 / 2.0 s: depth past the line, how far OUTSIDE the back he is (+ = between the
back and the sideline), his distance to the back, and his speed toward the run's sideline and downhill (toward the line).
The tackler's group: NFL from the play-by-play's tackler (initial + last name to a position), the sim's `tackledBy`.
Usage: python -I tools/nfl_reference/bdb2019_sweep_secondary.py nfl [games] | sim [carries] [seed]   (run from the repo root)"""
import collections, csv, glob, math, os, random, re, statistics as st, sys

sys.path.insert(0, os.path.join(os.getcwd(), 'tools', 'nfl_reference'))
AT = (0.0, 0.5, 1.0, 1.5, 2.0)
GROUP = {'CB': 'CB', 'SS': 'S', 'FS': 'S', 'S': 'S', 'DB': 'CB', 'ILB': 'LB', 'MLB': 'LB', 'OLB': 'LB', 'LB': 'LB',
         'DE': 'DL', 'DT': 'DL', 'NT': 'DL'}
SIM_GROUP = {'cb1': 'CB', 'cb2': 'CB', 's': 'S', 's2': 'S', 'lb': 'LB', 'dl5': 'LB', 'de': 'LB',
             'dl1': 'DL', 'dl2': 'DL', 'dl3': 'DL', 'dl4': 'DL'}


def report(rows, tacklers, label):
    print('%s: %d runs' % (label, len(rows)))
    for who in ('corner', 'safety'):
        print('  play-side %s:' % who)
        for t in AT:
            v = [r[who][t] for r in rows if r.get(who) and t in r[who]]
            if len(v) < 20:
                continue
            m = lambda i: st.median(x[i] for x in v)
            print('    +%.1f s  depth %+5.1f  outside the back %+5.1f  %4.1f yd from him  speed to the sideline %+4.1f, '
                  'downhill %+4.1f yd/s  (n %d)' % (t, m(0), m(1), m(2), m(3), m(4), len(v)))
    n = sum(tacklers.values())
    if n:
        print('  tackled by: ' + '  '.join('%s %d%%' % (k, 100 * v // n) for k, v in tacklers.most_common()))


def _state(los, sgn, d, dprev, b, dt=0.1):
    """(depth, outside the back, distance, speed to the sideline, downhill) for defender d (x, y) against back b."""
    vx, vy = (d[0] - dprev[0]) / dt, (d[1] - dprev[1]) / dt
    return (d[0] - los, (d[1] - b[1]) * sgn, math.hypot(d[0] - b[0], d[1] - b[1]), vy * sgn, -vx)


def nfl(nGames=999):
    import bdb2019_end_runs as E
    players = list(csv.DictReader(open(os.path.join(E.D, 'players.csv'))))
    pos = {r['nflId']: r['PositionAbbr'] for r in players}
    byName = collections.defaultdict(set)
    for r in players:
        byName[r['FirstName'][:1] + '.' + r['LastName']].add(GROUP.get(r['PositionAbbr'], 'other'))
    plays = {k: v for k, v in E.plays().items() if v['gap'] == 'end'}
    desc = {(r['gameId'], r['playId']): r['playDescription'] for r in csv.DictReader(open(os.path.join(E.D, 'plays.csv')))}
    rows, tack = [], collections.Counter()
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        mine = {k for k in plays if k[0] == gid}
        if not mine:
            continue
        for k, fr in E.track(path, mine).items():
            p = plays[k]
            frames = sorted(fr)
            ev = {}
            for f in frames:
                for v in fr[f].values():
                    if v[3] not in ('NA', ''):
                        ev.setdefault(v[3], f)
            snap, hand = ev.get('ball_snap'), ev.get('handoff')
            if snap is None or hand is None or 'ball' not in fr[snap] or 'ball' not in fr[hand]:
                continue
            los, by = fr[snap]['ball'][0], fr[snap]['ball'][1]
            side = p.get('side') or p.get('offense')
            offs = [n for n, v in fr[snap].items() if n != 'ball' and (side is None or v[2] == side)]
            if side is None:
                continue
            defs = [n for n, v in fr[snap].items() if n != 'ball' and v[2] != side]
            sx = 1.0 if st.mean(fr[snap][n][0] for n in offs) < los else -1.0
            b0 = fr[hand]['ball']
            back = min((n for n in offs if n in fr[hand]), key=lambda n: math.hypot(fr[hand][n][0] - b0[0], fr[hand][n][1] - b0[1]))
            sgn = 1.0 if p['dir'] == 'left' else -1.0      # the offense's left is +y once it attacks +x (`norm`)
            norm = lambda v: ((v[0] - los) * sx + los, (v[1] - by) * (1.0 if sx > 0 else -1.0))
            cbs = [n for n in defs if pos.get(n) in ('CB', 'DB')]
            ss = [n for n in defs if pos.get(n) in ('SS', 'FS', 'S')]
            if not cbs or not ss:
                continue
            ps = lambda n: norm(fr[snap][n])[1] * sgn
            corner = max(cbs, key=ps)
            safety = max(ss, key=ps)
            row = {}
            for who, n in (('corner', corner), ('safety', safety)):
                row[who] = {}
                for t in AT:
                    f = hand + int(round(t * 10))
                    if f not in fr or f - 1 not in fr or n not in fr[f] or n not in fr[f - 1] or back not in fr[f]:
                        continue
                    row[who][t] = _state(los, sgn, norm(fr[f][n]), norm(fr[f - 1][n]), norm(fr[f][back]))
            rows.append(row)
            m = re.search(r'\(([A-Z]\.[A-Za-z\'\-]+)', desc.get(k, ''))
            if m:
                g = byName.get(m.group(1))
                tack[next(iter(g)) if g and len(g) == 1 else 'unknown'] += 1
    report(rows, tack, 'NFL end runs')


def sim(n=500, seed=7):
    sys.path.insert(0, os.getcwd())
    import logging
    logging.disable(logging.CRITICAL)
    import field_state as FS
    import initiative as I
    import realrun_check as RN
    rng = random.Random(seed)
    rows, tack = [], collections.Counter()
    for i in range(n):
        off, dfn = RN.carry(rng)
        side = 'left' if rng.random() < 0.5 else 'right'
        sgn = 1.0 if side == 'right' else -1.0
        rec = {'series': {}}

        def obs(field, phase, _r=rec):
            if 'snap' not in _r:
                _r['snap'] = {d.slot: d.y for d in field.side(FS.DEFENSE)}
                _r['los'] = field.los
            c = field.ballCarrier
            if 'hand' not in _r and c and c != 'qb' and not getattr(field, 'tossInFlight', None):
                _r['hand'] = field.clock
            t = round(field.clock, 2)
            _r['series'][t] = {a.slot: (a.x, a.y) for a in field.actors.values()}
        r = I.resolveRun(off, dfn, gap='D-' + side, concept='sweep', rng=rng, formation=rng.choice(FS.RUN_FORMATIONS),
                         observer=obs)
        if 'hand' not in rec:
            continue
        snap = rec['snap']
        corner = max(('cb1', 'cb2'), key=lambda s: snap.get(s, 0.0) * sgn)
        safety = max(('s', 's2'), key=lambda s: snap.get(s, 0.0) * sgn)
        ts = sorted(rec['series'])
        at = lambda t: min(ts, key=lambda u: abs(u - t))
        row = {}
        for who, s_ in (('corner', corner), ('safety', safety)):
            row[who] = {}
            for t in AT:
                u = at(rec['hand'] + t)
                prev = at(u - 0.1)
                if abs(u - (rec['hand'] + t)) > 0.07 or u == prev:
                    continue
                f, g = rec['series'][u], rec['series'][prev]
                row[who][t] = _state(rec['los'], sgn, f[s_], g[s_], f['rb'], dt=u - prev)
        rows.append(row)
        if r.get('tackledBy'):
            tack[SIM_GROUP.get(r['tackledBy'], 'other')] += 1
    report(rows, tack, 'sim sweeps')


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 500, int(a[2]) if len(a) > 2 else 7)
    else:
        nfl(int(a[1]) if len(a) > 1 else 999)
