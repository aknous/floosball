"""The quarterback sneak: NFL (Big Data Bowl 2019, 2017 weeks 1-6, licensed, local reference only) against the sim's.

An NFL sneak is a designed run carried by the quarterback with no handoff -- the play-by-play names a gap ('up the middle',
'left guard', ...), there is no 'handoff' event, and the man nearest the ball when the play ends is a QB -- from under
centre (within 2 yards of the ball at the snap) with 1-2 to go; the rest are designed quarterback runs from the gun. Measured the
same way on both sides, depth in yards past the line of scrimmage (negative is behind it):
  * the situations (down, yards to go) and the outcome: yards, how often it made the line to gain;
  * the quarterback: how deep he is at the snap, when he reaches the line, his speed there;
  * first contact (the first defender within a yard of him): when, and how deep he was;
  * yards after contact, and the pile when the play ends.
Usage: python tools/nfl_reference/bdb2019_sneak.py nfl [games] | sim [carries] [seed]"""
import collections, csv, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
CONTACT = 1.0
PILE = 1.5


def q(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))] if v else float('nan')


def report(rows, label):
    n = len(rows)
    if not n:
        print(label, 'none')
        return
    ys = [r['yards'] for r in rows]
    short = [r for r in rows if r['ytg'] <= 2]
    print('%s: %d sneaks; yards mean %.2f p50 %.1f; gained nothing %.0f%%, 10+ %.0f%%; to go p50 %.0f (<= 2: %d, made it %.0f%%)' % (
        label, n, st.mean(ys), q(ys, .5), 100.0 * sum(y <= 0 for y in ys) / n, 100.0 * sum(y >= 10 for y in ys) / n,
        q([r['ytg'] for r in rows], .5), len(short),
        100.0 * sum(r['yards'] >= r['ytg'] for r in short) / max(1, len(short))))
    print('  quarterback at the snap %+.1f deep; at the line %.2f s after it (p50), going %.1f yd/s' % (
        q([r['depth0'] for r in rows], .5), q([r['lineT'] for r in rows if r['lineT'] is not None], .5),
        q([r['lineV'] for r in rows if r['lineV'] is not None], .5)))
    c = [r for r in rows if r['contact'] is not None]
    if c:
        print('  first contact %.0f%%: %.2f s after the snap (p50), %+.1f deep, going %.1f yd/s; yards after it p50 %.1f' % (
            100.0 * len(c) / n, q([r['contact'][0] for r in c], .5), q([r['contact'][1] for r in c], .5),
            q([r['contact'][2] for r in c], .5), q([r['yards'] - r['contact'][1] for r in c], .5)))
    print('  the pile at the end: defenders within %.1f yd p50 %d, 3+ %.0f%%' % (
        PILE, q([r['pile'] for r in rows], .5), 100.0 * sum(r['pile'] >= 3 for r in rows) / n))


def nfl(nGames=999):
    import bdb2019_end_runs as E
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
    ps = E.plays()
    info = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(E.D, 'plays.csv')))}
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
            snap = ev.get('ball_snap')
            if snap is None or 'handoff' in ev or 'ball' not in fr[snap]:
                continue
            end = min((ev[e] for e in ('tackle', 'out_of_bounds', 'touchdown') if e in ev), default=ids[-1])
            if end not in fr or 'ball' not in fr[end]:
                continue
            side = ps[k]['side']
            b = fr[end]['ball']
            car = min((x for x, v in fr[end].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[end][x][0] - b[0], fr[end][x][1] - b[1]))
            if pos.get(car) != 'QB' or car not in fr[snap]:
                continue
            ball = fr[snap]['ball']
            off = [v for kk, v in fr[snap].items() if kk != 'ball' and v[2] == side]
            sx = 1.0 if st.mean(v[0] for v in off) < ball[0] else -1.0
            depth = lambda x: sx * (x - ball[0])
            pr = info.get(k, {})
            try:
                ytg = float(pr.get('yardsToGo'))
            except (TypeError, ValueError):
                continue
            row = {'yards': ps[k]['yards'], 'ytg': ytg, 'depth0': depth(fr[snap][car][0]),
                   'lineT': None, 'lineV': None, 'contact': None, 'pile': 0}
            vel = lambda f: (math.hypot(fr[f + 1][car][0] - fr[f - 1][car][0], fr[f + 1][car][1] - fr[f - 1][car][1]) / 0.2
                             if (f - 1 in fr and f + 1 in fr and car in fr[f - 1] and car in fr[f + 1]) else None)
            for f in ids:
                if f < snap or f > end or car not in fr[f]:
                    continue
                c = fr[f][car]
                if row['lineT'] is None and depth(c[0]) >= 0.0:
                    row['lineT'], row['lineV'] = (f - snap) / 10.0, vel(f)
                if row['contact'] is None and any(math.hypot(v[0] - c[0], v[1] - c[1]) <= CONTACT
                                                  for w, v in fr[f].items() if w != 'ball' and v[2] != side):
                    row['contact'] = ((f - snap) / 10.0, depth(c[0]), vel(f) or 0.0)
            c = fr[end][car]
            row['pile'] = sum(1 for w, v in fr[end].items() if w != 'ball' and v[2] != side
                              and math.hypot(v[0] - c[0], v[1] - c[1]) <= PILE)
            rows.append(row)
    report([r for r in rows if r['depth0'] > -2.0 and r['ytg'] <= 2], 'NFL quarterback sneaks (under centre, 1-2 to go)')
    report([r for r in rows if not (r['depth0'] > -2.0 and r['ytg'] <= 2)], '  (the other designed quarterback runs)')


def sim(n=300, seed=5):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import field_state as FS
    import initiative as I
    import realrun_check as RN
    rng = random.Random(seed)
    rows, tries = [], 0
    while len(rows) < n and tries < 80000:
        tries += 1
        off, dfn = RN.carry(rng)
        sit = off.get('situation')
        if not sit or sit['ytg'] > 2:
            continue
        side = 'left' if rng.random() < 0.5 else 'right'
        row = {'ytg': float(sit['ytg']), 'lineT': None, 'lineV': None, 'contact': None, 'pile': 0}

        def obs(field, phase, _r=row):
            qb = field.get('qb')
            if qb is None or field.ballCarrier != 'qb':
                return
            if 'depth0' not in _r:
                _r['depth0'] = qb.x - field.los
            if _r['lineT'] is None and qb.x >= field.los:
                _r['lineT'], _r['lineV'] = field.clock, math.hypot(qb.vxs, qb.vys)
            if _r['contact'] is None and any(math.hypot(a.x - qb.x, a.y - qb.y) <= CONTACT for a in field.side(FS.DEFENSE)):
                _r['contact'] = (field.clock, qb.x - field.los, math.hypot(qb.vxs, qb.vys))
            _r['pile'] = sum(1 for a in field.side(FS.DEFENSE) if math.hypot(a.x - qb.x, a.y - qb.y) <= PILE)

        r = I.resolveRun(off, dfn, gap='B-' + side, concept='sneak', rng=rng, formation='i',
                         yardsToEndzone=sit['toEndzone'], observer=obs)
        row['yards'] = float(r['yards'])
        row.setdefault('depth0', -1.5)
        rows.append(row)
    report(rows, 'sim quarterback sneaks (3rd/4th or any down, 1-2 to go)')


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 300, int(a[2]) if len(a) > 2 else 5)
    else:
        nfl(int(a[1]) if len(a) > 1 else 999)
