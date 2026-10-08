"""How a runner meets a free tackler in the open field -- NFL designed runs (Big Data Bowl 2019, 2017 weeks 1-6, every
player tracked, licensed, local reference only) against the sim, measured the same way.

The meeting is the first moment after the carrier is `PAST` yards beyond the line that an unblocked defender (no offensive
player within `BLOCKED` yards of him in the half second before) comes within `CONTACT` yards of him. At it, and a
second before it: the tackler's angle off the runner's heading (0 = dead ahead, head on; 90 = at his side; 180 = behind),
and the closing speed along the line between them; whether the runner TURNED in that second (his heading change), and
which way (away from the tackler or toward him); his speed just before and just after (the share he kept); yards after.
Usage: python tools/nfl_reference/bdb2019_open_field.py nfl [games] | sim [carries] [seed]   (run from the repo root)"""
import collections, glob, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
PAST = 3.0
CONTACT = 1.0
BLOCKED = 1.2
BEFORE = 0.5
DT = 0.1
MARKS = (12.0, 10.0, 8.0, 6.0, 4.0, 2.0)     # yards apart at which both men's speeds are read


def _q(v):
    v = sorted(x for x in v if x is not None)
    if not v:
        return '-'
    return 'p25 %5.1f p50 %5.1f p75 %5.1f' % (v[len(v) // 4], v[len(v) // 2], v[3 * len(v) // 4])


def angleOff(cx, cy, vx, vy, tx, ty):
    """The tackler's angle off the runner's heading, degrees: 0 dead ahead."""
    dx, dy = tx - cx, ty - cy
    d, s = math.hypot(dx, dy), math.hypot(vx, vy)
    if d < 1e-6 or s < 0.3:
        return None
    return math.degrees(math.acos(max(-1.0, min(1.0, (dx * vx + dy * vy) / (d * s)))))


def turned(v0, v1, toT):
    """His heading change over the second, degrees, signed + away from the tackler (toT: unit vector to him)."""
    a0, a1 = math.atan2(v0[1], v0[0]), math.atan2(v1[1], v1[0])
    d = math.degrees((a1 - a0 + math.pi) % (2 * math.pi) - math.pi)
    # away = the new heading points less at the tackler than the old one
    c0 = (v0[0] * toT[0] + v0[1] * toT[1]) / (math.hypot(*v0) or 1e-6)
    c1 = (v1[0] * toT[0] + v1[1] * toT[1]) / (math.hypot(*v1) or 1e-6)
    return abs(d) if c1 < c0 else -abs(d)


def meeting(series, los, sx, offense, defense, groupOf=None):
    """series: {t: {id: (x, y)}} at DT steps from the handoff, carrier under 'car'. Returns the row or None."""
    ts = sorted(series)
    pos = lambda t, i: series[t].get(i)
    for k, t in enumerate(ts):
        c = pos(t, 'car')
        if c is None or (c[0] - los) * sx < PAST:
            continue
        for d in defense:
            p = pos(t, d)
            if p is None or math.hypot(p[0] - c[0], p[1] - c[1]) > CONTACT:
                continue
            free = True
            for tt in ts[max(0, k - int(BEFORE / DT)):k + 1]:
                q = pos(tt, d)
                if q is not None and any(pos(tt, o) is not None and math.hypot(pos(tt, o)[0] - q[0], pos(tt, o)[1] - q[1]) <= BLOCKED
                                         for o in offense):
                    free = False
                    break
            if not free:
                continue
            k1 = max(0, k - int(1.0 / DT))
            def vel(i, kk):
                a, b = ts[max(0, kk - 1)], ts[min(len(ts) - 1, kk + 1)]
                pa, pb = pos(a, i), pos(b, i)
                if pa is None or pb is None or b == a:
                    return None
                return ((pb[0] - pa[0]) / (b - a), (pb[1] - pa[1]) / (b - a))
            vc, vc1, vd = vel('car', k), vel('car', k1), vel(d, k)
            c1, d1 = pos(ts[k1], 'car'), pos(ts[k1], d)
            if vc is None or vc1 is None or vd is None or c1 is None or d1 is None:
                return None
            dx, dy = p[0] - c[0], p[1] - c[1]
            dd = math.hypot(dx, dy) or 1e-6
            closing = ((vd[0] - vc[0]) * -dx + (vd[1] - vc[1]) * -dy) / dd
            u1 = ((d1[0] - c1[0]), (d1[1] - c1[1]))
            n1 = math.hypot(*u1) or 1e-6
            # both men's speeds as the gap closes through 6, 4 and 2 yards: who slows, and when
            approach = {}
            for kk in range(max(0, k - int(4.0 / DT)), k + 1):
                cp, dp = pos(ts[kk], 'car'), pos(ts[kk], d)
                if cp is None or dp is None:
                    continue
                gap = math.hypot(dp[0] - cp[0], dp[1] - cp[1])
                for mark in MARKS:
                    if mark not in approach and gap <= mark:
                        a1, a2 = vel('car', kk), vel(d, kk)
                        if a1 and a2:
                            approach[mark] = (math.hypot(*a1), math.hypot(*a2))
            # his own top speed on the play, so his approach can be read as a share of it
            top = 0.0
            for kk in range(len(ts)):
                v = vel(d, kk)
                if v:
                    top = max(top, math.hypot(*v))
            kb, ka = max(0, k - int(0.3 / DT)), min(len(ts) - 1, k + int(0.3 / DT))
            vb, va = vel('car', kb), vel('car', ka)
            return {'ang1': angleOff(c1[0], c1[1], vc1[0], vc1[1], d1[0], d1[1]),
                    'ang0': angleOff(c[0], c[1], vc[0], vc[1], p[0], p[1]),
                    'closing': closing, 'turn': turned(vc1, vc, (u1[0] / n1, u1[1] / n1)),
                    'dist1': n1, 'kept': (math.hypot(*va) / max(0.3, math.hypot(*vb))) if va and vb else None,
                    'depth': (c[0] - los) * sx, 'approach': approach, 'top': top, 'who': d,
                    'grp': groupOf(d) if groupOf else None}
    return None


def report(name, rows):
    n = len(rows)
    print('== %s: %d open-field meetings with a free tackler' % (name, n))
    if not n:
        return
    for key, label in (('ang1', "tackler's angle off his heading a second before (0 = head on)"),
                       ('ang0', "...and at the meeting"), ('dist1', 'how far apart a second before (yd)'),
                       ('closing', 'closing speed at the meeting (yd/s)'), ('turn', 'his turn in that second (deg, + away from him)'),
                       ('kept', 'speed kept through it (0.3 s after / before)'), ('after', 'yards after the meeting')):
        print('  %-62s %s' % (label, _q([r.get(key) for r in rows])))
    for grp in (None, 'line', 'linebacker', 'back'):
        sub = [r for r in rows if grp is None or r.get('grp') == grp]
        if not sub:
            continue
        print('  %s (%d): speed p50 as the gap closes, yd apart -> runner / tackler' % (grp or 'all', len(sub)))
        cells = []
        for mark in MARKS:
            g = [r['approach'][mark] for r in sub if mark in r.get('approach', {})]
            if len(g) >= 10:
                cells.append('%2.0f: %.1f / %.1f' % (mark, st.median(x[0] for x in g), st.median(x[1] for x in g)))
        print('     ' + ' | '.join(cells))
        shares = []
        for mark in MARKS:
            g = [r['approach'][mark][1] / r['top'] for r in sub if mark in r.get('approach', {}) and r.get('top', 0) > 2.0]
            g2 = [r['approach'][mark][1] / r['trueTop'] for r in sub if mark in r.get('approach', {}) and r.get('trueTop')]
            if len(g) >= 10:
                shares.append('%2.0f: %.2f%s' % (mark, st.median(g), (' (of his top %.2f)' % st.median(g2)) if len(g2) >= 10 else ''))
        print('     tackler as a share of his own top speed on the play: ' + ' | '.join(shares)
              + ' | his top on the play p50 %.1f' % st.median(r['top'] for r in sub)
              + ((' | his top speed (fastest on any run, 6 weeks) p50 %.1f' % st.median(r['trueTop'] for r in sub if r.get('trueTop')))
                 if any(r.get('trueTop') for r in sub) else ''))
    hd = [r for r in rows if r['ang1'] is not None and r['ang1'] < 30]
    if hd:
        print('  head on a second before (<30 deg): %d%% of meetings | at the meeting their angle %s | turned %s | kept %s' % (
            100 * len(hd) // n, _q([r['ang0'] for r in hd]), _q([r['turn'] for r in hd]), _q([r['kept'] for r in hd])))


def nfl(nGames=999):
    import bdb2019_end_runs as E
    import csv
    pos = {r['nflId']: r['PositionAbbr'] for r in csv.DictReader(open(os.path.join(E.D, 'players.csv')))}
    ps = E.plays()
    rows = []
    fastest = collections.defaultdict(float)
    for path in sorted(glob.glob(os.path.join(E.D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        for k, fr in E.track(path, {k for k in ps if k[0] == gid}).items():
            p = ps[k]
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
            side = p['side']
            los = fr[snap]['ball'][0]
            offs = [v for kk, v in fr[snap].items() if kk != 'ball' and v[2] == side]
            sx = 1.0 if st.mean(v[0] for v in offs) < los else -1.0
            f2 = min(ids, key=lambda f: abs(f - (hand + 3)))
            b2 = fr[f2].get('ball')
            if b2 is None:
                continue
            car = min((x for x, v in fr[f2].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(fr[f2][x][0] - b2[0], fr[f2][x][1] - b2[1]))
            offense = [x for x, v in fr[snap].items() if x not in ('ball', car) and v[2] == side]
            defense = [x for x, v in fr[snap].items() if x != 'ball' and v[2] != side]
            for f in ids:
                if f + 1 in fr:
                    for x, v in fr[f].items():
                        w = fr[f + 1].get(x)
                        if x != 'ball' and w is not None:
                            sp = math.hypot(w[0] - v[0], w[1] - v[1]) / DT
                            if sp < 12.5:                 # a tracking glitch, not a man
                                fastest[x] = max(fastest[x], sp)
            series = {}
            for f in ids:
                if f < hand or f > end:
                    continue
                series[round((f - hand) * DT, 2)] = {('car' if x == car else x): v[:2] for x, v in fr[f].items() if x != 'ball'}
            G = {'DE': 'line', 'DT': 'line', 'NT': 'line', 'ILB': 'linebacker', 'MLB': 'linebacker',
                 'OLB': 'linebacker', 'LB': 'linebacker'}
            r = meeting(series, los, sx, offense, defense, groupOf=lambda x: G.get(pos.get(x, ''), 'back'))
            if r is not None:
                cEnd = fr[end].get(car)
                r['after'] = ((cEnd[0] - los) * sx - r['depth']) if cEnd else None
                rows.append(r)
    for r in rows:
        r['trueTop'] = fastest.get(r.get('who'))
    report('NFL', rows)


def sim(n=1500, seed=7):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import realrun_check as RR, initiative as I, field_state as FS
    rows = []
    orig = FS.FieldState.step
    rec = {}

    def step(self, *a, **k):
        r = orig(self, *a, **k)
        c = self.get(self.ballCarrier) if self.ballCarrier else None
        if c is None or c.side != FS.OFFENSE or c.slot != rec.get('car'):
            return r
        t = round(self.clock, 3)
        if rec.get('t0') is None:
            rec['t0'] = t
        if t - rec.get('last', -9) >= DT - 1e-6:
            rec['last'] = t
            rec['series'][round(t - rec['t0'], 2)] = dict(
                [('car', (c.x, c.y))] + [(m.slot, (m.x, m.y)) for m in self.actors.values() if m is not c])
        rec['los'] = self.los
        if 'tops' not in rec:
            rec['tops'] = {m.slot: m.topSpeed for m in self.actors.values()}
        rec['end'] = (c.x, c.y)
        return r

    FS.FieldState.step = step
    for i in range(n):
        rng = random.Random(seed * 1000003 + i)
        off, dfn = RR.carry(rng)
        gap, concept = (off['call'][0], off['call'][1]) if off.get('call') else (FS.GAP_ORDER[i % 6], 'inside')
        rec.clear()
        rec['car'], rec['series'] = 'rb', {}
        res = I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=rng.choice(FS.RUN_FORMATIONS))
        if not rec.get('series'):
            continue
        offense = [s for s in ('ol1', 'ol2', 'ol3', 'ol4', 'ol5', 'te', 'hb', 'wr1', 'wr2', 'qb')]
        defense = [s for s in ('dl1', 'dl2', 'dl3', 'dl4', 'dl5', 'de', 'lb', 'cb1', 'cb2', 's', 's2')]
        row = meeting(rec['series'], rec['los'], 1.0, offense, defense,
                      groupOf=lambda x: 'line' if x.startswith('dl') else 'linebacker' if x in ('lb', 'de') else 'back')
        if row is not None:
            row['after'] = res['yards'] - row['depth']
            row['trueTop'] = rec.get('tops', {}).get(row.get('who'))
            rows.append(row)
    FS.FieldState.step = orig
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 1500, int(a[2]) if len(a) > 2 else 7)
    else:
        nfl(int(a[1]) if len(a) > 1 else 999)
