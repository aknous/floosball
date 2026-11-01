"""The goal-line stand: runs snapped inside the 3, NFL (Big Data Bowl 2019, 2017 weeks 1-6, licensed, local reference
only) against the sim's carries into the goal-line front.

Everything is geometric and measured the same way on both sides. Depth is yards past the line of scrimmage toward the
end zone (the offense attacks +x), so a negative depth is in the offense's backfield.
  * outcome: touchdowns, stuffs (no gain or a loss);
  * the men on the line (defenders within 1.5 yards of it at the snap): their depth 0.5 / 1.0 / 1.5 s after the snap,
    and how many are more than a yard into the backfield;
  * the second level (defenders 1.5-6 yards off at the snap): their depth at the same times -- do they come downhill;
  * first contact (the first defender within a yard of the carrier after the handoff): when, and how deep the carrier
    was -- behind the line, at it, or past it;
  * the pile: defenders within 1.5 yards of the carrier when the play ends.
Usage: python tools/nfl_reference/bdb2019_goal_line.py nfl [games] [goal|all] | sim [carries] [seed] [scheme] [goal|all]"""
import csv, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
TIMES = (0.0, 0.5, 1.0, 1.5)
CONTACT = 1.0
PILE = 1.5


def q(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))] if v else float('nan')


def report(rows, label):
    n = len(rows)
    print('%s: %d runs, touchdowns %.0f%%, stuffed %.0f%%, yards p50 %.1f' % (
        label, n, 100.0 * sum(r['td'] for r in rows) / n, 100.0 * sum(r['yards'] <= 0 for r in rows) / n,
        q([r['yards'] for r in rows], .5)))
    print('  at the snap: on the line %.1f, second level %.1f (p50 depth %.1f)' % (
        st.mean(len(r['line0']) for r in rows), st.mean(len(r['lb0']) for r in rows),
        q([d for r in rows for d in r['lb0']], .5)))
    for t in TIMES:
        line = [d for r in rows if t in r['line'] for d in r['line'][t]]
        lb = [d for r in rows if t in r['lb'] for d in r['lb'][t]]
        ol = [d for r in rows if t in r.get('ol', {}) for d in r['ol'][t]]
        if ol:
            print('  +%.1f s  offensive line depth p25 %+.1f p50 %+.1f p75 %+.1f' % (t, q(ol, .25), q(ol, .5), q(ol, .75)))
        if line:
            print('  +%.1f s  line men depth p25 %+.1f p50 %+.1f p75 %+.1f, >1 yd in the backfield %3.0f%%   '
                  'second level p50 %+.1f (n %d)' % (
                      t, q(line, .25), q(line, .5), q(line, .75), 100.0 * sum(d < -1.0 for d in line) / len(line),
                      q(lb, .5), sum(1 for r in rows if t in r['line'])))
    c = [r for r in rows if r['contact'] is not None]
    if c:
        ct = [r['contact'][0] for r in c]
        cd = [r['contact'][1] for r in c]
        print('  first contact %.0f%% of runs: after the handoff p50 %.2f s; carrier depth p25 %+.1f p50 %+.1f p75 %+.1f;'
              ' behind the line %.0f%%' % (100.0 * len(c) / n, q(ct, .5), q(cd, .25), q(cd, .5), q(cd, .75),
                                            100.0 * sum(d < 0 for d in cd) / len(cd)))
        for lab, sub in (('  ...when it scored', [r for r in c if r['td']]), ('  ...when it did not', [r for r in c if not r['td']])):
            if sub:
                print('%s: contact depth p50 %+.1f, yards after contact p50 %.1f' % (
                    lab, q([r['contact'][1] for r in sub], .5), q([r['yards'] - r['contact'][1] for r in sub], .5)))
    e = [r for r in c if r.get('endT') is not None]
    if e:
        dur = [r['endT'] - r['contact'][0] for r in e]
        print('  from first contact to the whistle p25 %.2f p50 %.2f p75 %.2f s; the carrier gained p50 %.1f yd in it' % (
            q(dur, .25), q(dur, .5), q(dur, .75), q([r['endD'] - r['contact'][1] for r in e], .5)))
    h = [r for r in rows if r.get('hand') is not None]
    if h:
        print('  handoff %.2f s after the snap (p50), the carrier %+.1f deep; his speed at first contact p50 %.1f yd/s, '
              'downhill %.1f' % (q([r['hand'][0] for r in h], .5), q([r['hand'][1] for r in h], .5),
                                 q([r['cspeed'][0] for r in h if r.get('cspeed')], .5),
                                 q([r['cspeed'][1] for r in h if r.get('cspeed')], .5)))
    print('  the pile at the end: defenders within %.1f yd p50 %d, 3+ %.0f%%' % (
        PILE, q([r['pile'] for r in rows], .5), 100.0 * sum(r['pile'] >= 3 for r in rows) / n))


def nfl(nGames=999, scope='goal'):
    import bdb2019_end_runs as E
    ps = E.plays()
    yl = {}
    for r in csv.DictReader(open(os.path.join(E.D, 'plays.csv'))):
        try:
            num = int(r['yardlineNumber'])
        except ValueError:
            continue
        if scope != 'goal' or (r['yardlineSide'] != r['possessionTeam'] and num <= 3):
            yl[(r['gameId'], r['playId'])] = num if r['yardlineSide'] != r['possessionTeam'] else 100 - num
    ps = {k: v for k, v in ps.items() if k in yl}
    rows = []
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        want = {k for k in ps if k[0] == gid}
        if not want:
            continue
        for k, fr in E.track(path, want).items():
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
            side = ps[k]['side']
            ball = fr[snap]['ball']
            off = [v for kk, v in fr[snap].items() if kk != 'ball' and v[2] == side]
            sx = 1.0 if st.mean(v[0] for v in off) < ball[0] else -1.0
            los = ball[0]
            depth = lambda x: sx * (x - los)
            f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            dfn0 = {who: v for who, v in fr[snap].items() if who != 'ball' and v[2] != side}
            lineIds = [w for w, v in dfn0.items() if abs(depth(v[0])) <= 1.5 and abs(v[1] - ball[1]) <= 8.0]
            lbIds = [w for w, v in dfn0.items() if 1.5 < depth(v[0]) <= 6.0 and abs(v[1] - ball[1]) <= 8.0]
            olIds = [w for w, v in fr[snap].items() if w != 'ball' and v[2] == side and -2.0 <= depth(v[0]) <= 0.0
                     and abs(v[1] - ball[1]) <= 4.0]
            row = {'yards': ps[k]['yards'], 'td': ps[k]['yards'] >= yl[k] or 'touchdown' in ev,
                   'line0': [depth(dfn0[w][0]) for w in lineIds], 'lb0': [depth(dfn0[w][0]) for w in lbIds],
                   'line': {}, 'lb': {}, 'ol': {}, 'contact': None, 'pile': 0}
            for t in TIMES:
                f = snap + int(round(t * 10))
                if f in fr and f <= end:
                    row['ol'][t] = [depth(fr[f][w][0]) for w in olIds if w in fr[f]]
                    row['line'][t] = [depth(fr[f][w][0]) for w in lineIds if w in fr[f]]
                    row['lb'][t] = [depth(fr[f][w][0]) for w in lbIds if w in fr[f]]
            for f in ids:
                if f < hand or f > end or car not in fr[f]:
                    continue
                c = fr[f][car]
                if any(math.hypot(v[0] - c[0], v[1] - c[1]) <= CONTACT for w, v in fr[f].items()
                       if w != 'ball' and v[2] != side):
                    row['contact'] = ((f - hand) / 10.0, depth(c[0]))
                    if f - 1 in fr and f + 1 in fr and car in fr[f - 1] and car in fr[f + 1]:
                        vx = sx * (fr[f + 1][car][0] - fr[f - 1][car][0]) / 0.2
                        vy = (fr[f + 1][car][1] - fr[f - 1][car][1]) / 0.2
                        row['cspeed'] = (math.hypot(vx, vy), vx)
                    break
            if car in fr[hand]:
                row['hand'] = ((hand - snap) / 10.0, depth(fr[hand][car][0]))
            if end in fr and car in fr[end]:
                row['endT'], row['endD'] = (end - hand) / 10.0, depth(fr[end][car][0])
            if end in fr and car in fr[end]:
                c = fr[end][car]
                row['pile'] = sum(1 for w, v in fr[end].items() if w != 'ball' and v[2] != side
                                  and math.hypot(v[0] - c[0], v[1] - c[1]) <= PILE)
            rows.append(row)
    report(rows, 'NFL runs snapped inside the 3' if scope == 'goal' else 'NFL runs, all')


def sim(n=300, seed=11, scheme='43', scope='goal'):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import field_state as FS
    import initiative as I
    import realrun_check as RN
    import realroster_check as RR
    rng = random.Random(seed)
    rows, tries = [], 0
    while len(rows) < n and tries < 60000:
        tries += 1
        off, dfn = RN.carry(rng)
        sit = off.get('situation')
        if scope == 'goal' and (not sit or sit['toEndzone'] > 3.0):
            continue
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else ('B-right', 'inside')
        d = dict(dfn)
        if scope == 'goal':
            d['front'] = RR.schemeFront('goalLine', scheme)
        row = {'line': {}, 'lb': {}, 'ol': {}, 'contact': None, 'pile': 0}
        st_ = {}

        def obs(field, phase, _r=row, _s=st_):
            if 'snap' not in _s:
                _s['snap'] = True
                dd = lambda a: a.x - field.los
                _s['line'] = [a.slot for a in field.side(FS.DEFENSE) if abs(dd(a)) <= 1.5 and abs(a.y) <= 8.0]
                _s['lb'] = [a.slot for a in field.side(FS.DEFENSE) if 1.5 < dd(a) <= 6.0 and abs(a.y) <= 8.0]
                _r['line0'] = [dd(field.get(s)) for s in _s['line']]
                _r['lb0'] = [dd(field.get(s)) for s in _s['lb']]
            for t in TIMES:
                if t not in _r['line'] and field.clock >= t - 1e-9:
                    _r['line'][t] = [field.get(s).x - field.los for s in _s['line']]
                    _r['lb'][t] = [field.get(s).x - field.los for s in _s['lb']]
                    _r['ol'][t] = [field.get(s).x - field.los for s in FS.OFFENSE_LINE if field.get(s) is not None]
            c = field.get(field.ballCarrier) if field.ballCarrier and field.ballCarrier != 'qb' else None
            if c is not None and c.side == FS.OFFENSE:
                if 'hand' not in _s:
                    _s['hand'] = field.clock
                    _r['hand'] = (field.clock, c.x - field.los)
                near = [a for a in field.side(FS.DEFENSE) if math.hypot(a.x - c.x, a.y - c.y) <= CONTACT]
                if _r['contact'] is None and near:
                    _r['contact'] = (field.clock - _s['hand'], c.x - field.los)
                    _r['cspeed'] = (math.hypot(c.vxs, c.vys), c.vxs)
                _r['pile'] = sum(1 for a in field.side(FS.DEFENSE) if math.hypot(a.x - c.x, a.y - c.y) <= PILE)
                _r['endT'], _r['endD'] = field.clock - _s['hand'], c.x - field.los

        r = I.resolveRun(off, d, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS),
                         yardsToEndzone=sit['toEndzone'] if sit else None, observer=obs)
        row['yards'] = float(r['yards'])
        row['td'] = bool(r.get('touchdown'))
        row.setdefault('line0', []); row.setdefault('lb0', [])
        rows.append(row)
    report(rows, ('sim goal-line carries (%s)' if scope == 'goal' else 'sim runs, all (%s)') % scheme)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 300, int(a[2]) if len(a) > 2 else 11, a[3] if len(a) > 3 else '43',
            a[4] if len(a) > 4 else 'goal')
    else:
        nfl(int(a[1]) if len(a) > 1 else 999, a[2] if len(a) > 2 else 'goal')
