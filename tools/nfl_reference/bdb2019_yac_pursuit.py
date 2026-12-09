"""A catch-and-run once it is loose -- NFL completions (Big Data Bowl 2019, 2017 weeks 1-6, every player tracked, licensed,
local reference only) against the sim's real league, measured the same way (owner, 2026-12-08: *"lets look at the long
touchdowns"*; *"we cant assume every long YAC play is due to bad architecture"*). Past 20 yards after the catch with 30+ yd
of room the sim reaches 40 after the catch 2.5x as often as the NFL (nflverse 2021-23 17%) and scores 3-4x as often (7%).

At the moment the carrier is 10 and then 20 yd past where he caught it: his speed, the nearest defender, how many are in
front of him (and within 10 yd in front), the mean closing speed of the 3 nearest (+ = closing), and one second on. Then
how far he went, and who ended it: a man in front of him (within 45 deg of his path), from the side, or from behind.
Usage: python tools/nfl_reference/bdb2019_yac_pursuit.py nfl [games] | sim GAMES SEED OUT.json [src.db]  (repo root)
       python tools/nfl_reference/bdb2019_yac_pursuit.py report NFL.json SIM.json ..."""
import collections, csv, glob, json, math, os, random, statistics as st, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2019'
MARKS = (0, 10, 20)
ROOM = 30.0          # yards to the goal line still to go at the 20-yd mark


def look(cx, cy, cvx, cvy, defs, sx):
    near = sorted(defs, key=lambda d: math.hypot(d[0] - cx, d[1] - cy))
    d0 = math.hypot(near[0][0] - cx, near[0][1] - cy) if near else 99.0
    ahead = [d for d in defs if (d[0] - cx) * sx > 0.0]
    ahead10 = [d for d in ahead if math.hypot(d[0] - cx, d[1] - cy) <= 10.0]
    closing = []
    for d in near[:3]:
        dx, dy = cx - d[0], cy - d[1]
        n = math.hypot(dx, dy) or 1e-6
        closing.append(((d[2] - cvx) * dx + (d[3] - cvy) * dy) / n)
    fr = min((math.hypot(d[0] - cx, d[1] - cy) for d in ahead), default=99.0)
    grp = {g: sum(1 for d in ahead if len(d) > 4 and d[4] == g) for g in ('CB', 'S', 'LB', 'DL')}
    return dict(cs=math.hypot(cvx, cvy), d0=d0, ahead=len(ahead), ahead10=len(ahead10), frontNear=fr, grp=grp,
                closing=st.mean(closing) if closing else 0.0,
                fast=max((math.hypot(d[2], d[3]) for d in near[:3]), default=0.0))


def group(p):
    p = (p or '').upper()
    if p.startswith('CB') or p in ('DB',):
        return 'CB'
    if p.startswith('S') or p in ('FS', 'SS'):
        return 'S'
    if 'LB' in p:
        return 'LB'
    return 'DL'


def endedBy(cx, cy, cvx, cvy, tx, ty):
    cs = math.hypot(cvx, cvy)
    dx, dy = tx - cx, ty - cy
    d = math.hypot(dx, dy) or 1e-6
    if cs < 0.3:
        return None
    a = math.degrees(math.acos(max(-1.0, min(1.0, (dx * cvx + dy * cvy) / (d * cs)))))
    return 'front' if a < 45 else ('behind' if a >= 135 else 'side')


# ── NFL ──
def nfl(nGames=999):
    home = {}
    for r in csv.DictReader(open(os.path.join(D, 'games.csv'))):
        home[r['gameId']] = r['homeTeamAbbr']
    posOf = {r['nflId']: group(r['PositionAbbr']) for r in csv.DictReader(open(os.path.join(D, 'players.csv')))}
    plays = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        if r['PassResult'] != 'C' or r['isSTPlay'] == 'TRUE' or r['isPenalty'] == 'TRUE':
            continue
        try:
            yac = float(r['YardsAfterCatch'])
        except ValueError:
            continue
        if yac < 10:
            continue                                     # only the ones that got loose are measured
        plays[(r['gameId'], r['playId'])] = {'side': 'home' if r['possessionTeam'] == home.get(r['gameId']) else 'away',
                                             'yac': yac, 'td': 'TOUCHDOWN' in r['playDescription'].upper()}
    rows = []
    for path in sorted(glob.glob(os.path.join(D, 'tracking_gameId_*.csv')))[:nGames]:
        gid = os.path.basename(path)[16:26]
        want = {k for k in plays if k[0] == gid}
        if not want:
            continue
        fr = collections.defaultdict(lambda: collections.defaultdict(dict))
        with open(path) as fh:
            for r in csv.DictReader(fh):
                k = (r['gameId'], r['playId'])
                if k not in want or r['x'] == 'NA':
                    continue
                fr[k][int(r['frame.id'])]['ball' if r['team'] == 'ball' else r['nflId']] = (
                    float(r['x']), float(r['y']), r['team'], r['event'])
        for k, F in fr.items():
            p = plays[k]
            ids = sorted(F)
            ev = {}
            for f in ids:
                for v in F[f].values():
                    if v[3] not in ('NA', ''):
                        ev.setdefault(v[3], f)
            snap, catch = ev.get('ball_snap'), ev.get('pass_outcome_caught')
            if snap is None or catch is None or 'ball' not in F[snap] or 'ball' not in F[catch]:
                continue
            end = min((ev[e] for e in ('tackle', 'out_of_bounds', 'touchdown', 'fumble') if e in ev and ev[e] > catch), default=ids[-1])
            side = p['side']
            off = [v for kk, v in F[snap].items() if kk != 'ball' and v[2] == side]
            los = F[snap]['ball'][0]
            sx = 1.0 if st.mean(v[0] for v in off) < los else -1.0
            b = F[catch]['ball']
            car = min((x for x, v in F[catch].items() if x != 'ball' and v[2] == side),
                      key=lambda x: math.hypot(F[catch][x][0] - b[0], F[catch][x][1] - b[1]))
            cx0 = F[catch][car][0]
            goal = 110.0 if sx > 0 else 10.0

            def state(f):
                g0 = f - 1
                if car not in F[f] or g0 not in F or car not in F[g0]:
                    return None
                cx, cy = F[f][car][0], F[f][car][1]
                cvx, cvy = (cx - F[g0][car][0]) * 10.0, (cy - F[g0][car][1]) * 10.0
                defs = [(v[0], v[1], (v[0] - F[g0][x][0]) * 10.0, (v[1] - F[g0][x][1]) * 10.0, posOf.get(x, 'DL'))
                        for x, v in F[f].items() if x != 'ball' and v[2] != side and x in F[g0]]
                return look(cx, cy, cvx, cvy, defs, sx), (cx, cy, cvx, cvy), defs
            row = {'yac': p['yac'], 'td': p['td'], 'marks': {}}
            for m in MARKS:
                for f in ids:
                    if f < catch or f > end or car not in F[f]:
                        continue
                    if (F[f][car][0] - cx0) * sx >= m:
                        s = state(f)
                        if s:
                            s1 = state(min(ids, key=lambda g: abs(g - (f + 10))))
                            row['marks'][str(m)] = {'at': s[0], 'at1': s1[0] if s1 and f + 10 <= end else None,
                                                    'room': (goal - F[f][car][0]) * sx}
                        break
            if 'tackle' in ev and ev['tackle'] in F and ev['tackle'] > catch:
                s = state(ev['tackle'])
                if s and s[2]:
                    cx, cy, cvx, cvy = s[1]
                    t = min(s[2], key=lambda d: math.hypot(d[0] - cx, d[1] - cy))
                    row['end'] = endedBy(cx, cy, cvx, cvy, t[0], t[1])
            row['oob'] = 'out_of_bounds' in ev and ev['out_of_bounds'] > catch
            rows.append(row)
        print('  %s %d' % (gid, len(rows)), file=sys.stderr, flush=True)
    return rows


# ── sim: the real league, physical resolver ──
def sim(games, seed, src, league='/dev/null'):
    sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.join(os.getcwd(), 'tools'))
    import field_state as FS
    import initiative as I
    rec, rows = {}, []
    orig = FS.FieldState.step

    def step(self, *a, **k):
        r = orig(self, *a, **k)
        if rec.get('fid') not in (None, id(self)):
            return r
        c = self.get(self.ballCarrier) if self.ballCarrier else None
        if c is None or c.side != FS.OFFENSE or self.ballCarrier == 'qb' or self.ball is not None:
            return r
        if 'cx0' not in rec:
            if not rec.get('pass'):
                return r
            rec['fid'] = id(self)
            rec['cx0'] = c.x
        defs = [(d.x, d.y, d.vxs, d.vys, group(d.slot.rstrip('0123456789'))) for d in self.side(FS.DEFENSE) if d.downFor <= 0.0]
        for m in MARKS:
            if str(m) not in rec['marks'] and c.x - rec['cx0'] >= m:
                rec['marks'][str(m)] = {'at': look(c.x, c.y, c.vxs, c.vys, defs, 1.0), 'at1': None, 't': self.clock,
                                        'room': FS.GOAL_LINE - c.x}
            mk = rec['marks'].get(str(m))
            if mk and mk['at1'] is None and self.clock - mk['t'] >= 1.0:
                mk['at1'] = look(c.x, c.y, c.vxs, c.vys, defs, 1.0)
        if defs:
            t = min(defs, key=lambda d: math.hypot(d[0] - c.x, d[1] - c.y))
            rec['last'] = (c.x, c.y, c.vxs, c.vys, t[0], t[1])
        rec['xLast'] = c.x
        return r
    FS.FieldState.step = step
    oRes = I.resolve

    def resolve(*a, **k):
        rec.clear(); rec['marks'] = {}; rec['pass'] = True
        out = oRes(*a, **k)
        if rec.get('cx0') is not None and isinstance(out, dict) and out.get('outcome') == 'complete':
            yac = rec.get('xLast', rec['cx0']) - rec['cx0']
            if yac >= 10 or rec['marks']:
                row = {'yac': yac, 'td': bool(out.get('touchdown')) or rec.get('xLast', 0) >= FS.GOAL_LINE,
                       'marks': {m: {kk: vv for kk, vv in v.items() if kk != 't'} for m, v in rec['marks'].items()},
                       'oob': bool(out.get('outOfBounds'))}
                if rec.get('last') and not row['td'] and not row['oob']:
                    row['end'] = endedBy(*rec['last'])
                rows.append(row)
        rec.clear()
        return out
    I.resolve = resolve
    import parity_check as PCK
    PCK.play('physical', games, seed, league, src)
    return rows


def report(name, rows):
    print('== %s' % name)
    for m in MARKS:
        g = [r for r in rows if str(m) in r['marks'] and r['marks'][str(m)]['room'] >= ROOM + (20 - m)
             and (m > 0 or r['yac'] >= 10)]
        if not g:
            continue
        reach = lambda y: 100 * sum(1 for r in g if r['yac'] >= y) / len(g)
        print('  at %d yd after the catch (%d plays, room %d+): reach %d %.0f%% | %d %.0f%% | %d %.0f%% | scored %.0f%%' % (
            m, len(g), ROOM + 20 - m, m + 10, reach(m + 10), m + 20, reach(m + 20), m + 30, reach(m + 30),
            100 * sum(1 for r in g if r['td']) / len(g)))
        for k, lbl in (('at', 'then'), ('at1', '1 s on')):
            x = [r['marks'][str(m)][k] for r in g if r['marks'][str(m)].get(k)]
            if not x:
                continue
            print('    %-7s carrier %.1f yd/s | nearest %.1f yd | in front %.2f (within 10 yd %.2f) | nearest in front %.1f yd | '
                  'closing (3 nearest) %+.1f | fastest of 3 nearest %.1f' % (
                      lbl, st.median(a['cs'] for a in x), st.median(a['d0'] for a in x), st.mean(a['ahead'] for a in x),
                      st.mean(a['ahead10'] for a in x), st.median(min(a['frontNear'], 60) for a in x),
                      st.median(a['closing'] for a in x), st.median(a['fast'] for a in x)))
        gx = [r['marks'][str(m)]['at'].get('grp') for r in g if r['marks'][str(m)]['at'].get('grp')]
        if gx:
            print('    in front by position: ' + ', '.join('%s %.2f' % (k, st.mean(x[k] for x in gx)) for k in ('CB', 'S', 'LB', 'DL')))
        e = collections.Counter(r.get('end') for r in g if r.get('end'))
        n = sum(e.values())
        if n:
            print('    ended by a man in front %d%%, side %d%%, behind %d%% (%d tackled) | out of bounds %d%%' % (
                100 * e['front'] // n, 100 * e['side'] // n, 100 * e['behind'] // n, n, 100 * sum(1 for r in g if r.get('oob')) // len(g)))


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[0] == 'nfl':
        rows = nfl(int(a[1]) if len(a) > 1 else 999)
        json.dump(rows, open(a[2] if len(a) > 2 else 'nfl_yac_pursuit.json', 'w'))
        report('NFL (BDB 2019)', rows)
    elif a[0] == 'sim':
        src = a[4] if len(a) > 4 else os.path.join(os.getcwd(), 'data', 'floosball.db')
        rows = sim(int(a[1]), int(a[2]), src, a[3] + '.league.json')
        json.dump(rows, open(a[3], 'w'))
        report('sim', rows)
    else:
        for f in a[1:]:
            report(os.path.basename(f), json.load(open(f)))
