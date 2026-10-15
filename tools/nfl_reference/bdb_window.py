"""How tight the window is when the ball arrives, and how often each kind of window is intercepted -- NFL (Big Data Bowl
2021, licensed, local reference only) against the sim, measured the same way.

At the moment the pass arrives (NFL: the `pass_arrived` event, else the first catch / incompletion / interception event;
sim: the step the ball comes down), the TARGET is the offensive player nearest the ball (no target column), and
his SEPARATION is the distance to the nearest defender. Throws are banded by that separation; each band reports its share
of throws and its interception rate.
Usage: python tools/nfl_reference/bdb_window.py nfl [weeks] | sim [dropbacks] [FLAG=0|1 ...]  (run from the repo root)"""
import collections, csv, glob, math, os, random, re, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'   # 2021 tracks the whole pass; 2023 stops after the throw
BANDS = ((0.0, 0.5), (0.5, 1.0), (1.0, 2.0), (2.0, 3.0), (3.0, 5.0), (5.0, 99.0))


def rally(name, rows):
    """Completions: the defense round the catcher as the ball arrives, by air depth -- defenders within 5 and 10 yd, the
    nearest and second nearest, and the yards after (the gain less the depth it came down at)."""
    print('== %s rally at the catch (completions)' % name)
    for lo, hi in ((-10, 5), (5, 10), (10, 15), (15, 20), (20, 99)):
        g = [r for r in rows if r['comp'] and lo <= r.get('air', -99) < hi and len(r.get('fd') or ()) >= 2]
        if len(g) < 10:
            continue
        med = lambda v: sorted(v)[len(v) // 2]
        print('  air %3d-%-3s n %4d | catcher %.1f yd/s, nearest %.1f closing %+.1f | within 5 yd %.2f, 10 yd %.2f | nearest p50 %.1f, 2nd %.1f | yards after p50 %.1f p75 %.1f'
              % (lo, hi if hi < 90 else '+', len(g), med([r['rspeed'] for r in g]), med([r['dspeed'] for r in g]),
                 med([r['closing'] for r in g]), sum(sum(d < 5 for d in r['fd']) for r in g) / len(g),
                 sum(sum(d < 10 for d in r['fd']) for r in g) / len(g), med([r['fd'][0] for r in g]),
                 med([r['fd'][1] for r in g]), med([r['yards'] - r['air'] for r in g]),
                 sorted(r['yards'] - r['air'] for r in g)[3 * len(g) // 4]))
        dp = [r.get('deeper') or [] for r in g]
        print('      deeper than him: %.2f defenders | none %.0f%% | the nearest of them p50 %.1f yd' % (
            sum(len(x) for x in dp) / len(g), 100 * sum(not x for x in dp) / len(g), med([x[0] for x in dp if x] or [0])))
        for lagF in (5, 10):
            v = [r['after'][lagF] for r in g if lagF in (r.get('after') or {})]
            if len(v) >= 10:
                print('      +%.1f s n %4d | that defender %.1f yd off (p25 %.1f p75 %.1f), at %.1f yd/s | catcher %.1f yd/s' % (
                    lagF / 10, len(v), med([a[0] for a in v]), sorted(a[0] for a in v)[len(v) // 4],
                    sorted(a[0] for a in v)[3 * len(v) // 4], med([a[1] for a in v]), med([a[2] for a in v])))


def byDepth(name, rows):
    """Every throw by air depth at the arrival: how tight the window is (separation, receiver to nearest defender), how
    it came out, and how far the second defender is."""
    print('== %s windows by air depth (all throws)' % name)
    med = lambda v: sorted(v)[len(v) // 2] if v else float('nan')
    for lo, hi in ((0, 5), (5, 10), (10, 15), (15, 20), (20, 30), (30, 99)):
        g = [r for r in rows if lo <= r.get('air', -99) < hi]
        if len(g) < 20:
            continue
        seps = sorted(r['sep'] for r in g)
        tight = [r for r in g if r['sep'] < 2.0]
        rel = sorted(r['sepRel'] for r in g if r.get('sepRel') is not None)
        print('  air %3d-%-3s n %4d | at the release sep p50 %.1f | at the arrival sep p25 %.1f p50 %.1f p75 %.1f | under 2 yd %.0f%% | complete %.0f%% (under 2 yd %.0f%%, 2+ %.0f%%) | INT %.1f%%' % (
            lo, hi if hi < 90 else '+', len(g), med(rel), seps[len(seps) // 4], med(seps), seps[3 * len(seps) // 4],
            100 * len(tight) / len(g), 100 * sum(r['comp'] for r in g) / len(g),
            100 * sum(r['comp'] for r in tight) / max(1, len(tight)),
            100 * sum(r['comp'] for r in g if r['sep'] >= 2.0) / max(1, len(g) - len(tight)), 100 * sum(r['int'] for r in g) / len(g)))


def openCatch(name, rows):
    """Completions with nobody within `OPEN_CATCH_YARDS` as the ball arrives: the catcher's speed at the catch and 0.5 /
    1.0 s on -- does the catch itself cost him speed, with no defender to slow him?"""
    print('== %s catcher speed on an open catch (nearest defender %.0f+ yd)' % (name, OPEN_CATCH_YARDS))
    med = lambda v: sorted(v)[len(v) // 2]
    for lo, hi in ((-10, 5), (5, 15), (15, 99)):
        g = [r for r in rows if r['comp'] and lo <= r.get('air', -99) < hi and (r.get('fd') or [0])[0] >= OPEN_CATCH_YARDS
             and 10 in (r.get('after') or {}) and 5 in r['after']]
        if len(g) >= 10:
            g2 = [r for r in g if 20 in r['after']]
            print('  air %3d-%-3s n %4d | catcher %.1f -> %.1f -> %.1f yd/s | still going at 2.0 s (n %d): 1.5 s %.1f, 2.0 s %.1f'
                  % (lo, hi if hi < 90 else '+', len(g), med([r['rspeed'] for r in g]), med([r['after'][5][2] for r in g]),
                     med([r['after'][10][2] for r in g]), len(g2), med([r['after'][15][2] for r in g2] or [0]),
                     med([r['after'][20][2] for r in g2] or [0])))


OPEN_CATCH_YARDS = 5.0


def report(name, rows):
    rally(name, rows)
    openCatch(name, rows)
    byDepth(name, rows)
    n = len(rows)
    print('== %s: %d throws, INT %.1f%%' % (name, n, 100 * sum(1 for r in rows if r['int']) / max(1, n)))
    for lo, hi in BANDS:
        g = [r for r in rows if lo <= r['sep'] < hi]
        if not g:
            continue
        print('  separation %3.1f-%-4s yd: %5.1f%% of throws | INT %5.1f%% | complete %5.1f%%' % (
            lo, ('%.1f' % hi) if hi < 90 else '+', 100 * len(g) / n, 100 * sum(1 for r in g if r['int']) / len(g),
            100 * sum(1 for r in g if r['comp']) / len(g)))
    tight = [r for r in rows if r['sep'] < 2.0 and 'first' in r]
    if tight:
        print('  windows under 2 yd (%d): who is nearer the ball, and where the defender stands' % len(tight))
        for name, f in (('defender nearer the ball', lambda r: r['first']), ('receiver nearer the ball', lambda r: not r['first']),
                        ('defender in front (undercut)', lambda r: r['front']), ('defender behind him', lambda r: not r['front'])):
            g = [r for r in tight if f(r)]
            if g:
                print('    %-30s %5.1f%% | INT %5.1f%% | complete %5.1f%%' % (
                    name, 100 * len(g) / len(tight), 100 * sum(1 for r in g if r['int']) / len(g),
                    100 * sum(1 for r in g if r['comp']) / len(g)))
    pl = [r for r in rows if 'away' in r and r['sep'] < 2.0]
    if pl:
        def _mean(v):
            return sum(v) / max(1, len(v))
        print('  placement in windows under 2 yd: the ball\'s offset from the receiver, + = away from his nearest defender')
        for name, f in (('all', lambda r: True), ('completions', lambda r: r['comp']), ('interceptions', lambda r: r['int']),
                        ('under 1 yd', lambda r: r['sep'] < 1.0), ('1-2 yd', lambda r: r['sep'] >= 1.0)):
            g = [r for r in pl if f(r)]
            if g:
                print('    %-14s %5d | mean %+.2f yd | away side %3d%% | sideways (across the throw) mean %+.2f' % (
                    name, len(g), _mean([r['away'] for r in g]), 100 * sum(1 for r in g if r['away'] > 0) // len(g),
                    _mean([r['awaySide'] for r in g])))
    ld = [r for r in rows if 'lead' in r and r['rspeed'] > 3.0]
    if ld:
        def _q(v):
            v = sorted(v)
            return 'p25 %+.2f p50 %+.2f p75 %+.2f' % (v[len(v) // 4], v[len(v) // 2], v[3 * len(v) // 4])
        print('  lead: the ball along the receiver\'s run at arrival (+ = ahead of him), receivers moving over 3 yd/s')
        for name, f in (('all', lambda r: True), ('windows under 2 yd', lambda r: r['sep'] < 2.0),
                        ('completions', lambda r: r['comp']), ('interceptions', lambda r: r['int'])):
            g = [r for r in ld if f(r)]
            if g:
                print('    %-20s %5d | %s | ahead %3d%%' % (name, len(g), _q([r['lead'] for r in g]),
                                                         100 * sum(1 for r in g if r['lead'] > 0) // len(g)))
    play = [r for r in rows if r.get('first') and r.get('dD', 9) <= 1.0]
    if play:
        print('  defender first AND within a yard of the ball (%d): picked, by how square he is to the incoming ball' % len(play))
        for lo, hi in ((0, .25), (.25, .5), (.5, .75), (.75, 1.01)):
            g = [r for r in play if lo <= r['sq'] < hi]
            if g:
                print('    square %.2f-%.2f %5d | INT %5.1f%% | complete %5.1f%%' % (
                    lo, min(1, hi), len(g), 100 * sum(1 for r in g if r['int']) / len(g), 100 * sum(1 for r in g if r['comp']) / len(g)))
    firstAll = [r for r in rows if r.get('first') and 'dD' in r]
    if firstAll:
        print('  defender first, by how far HE is from the ball at arrival: picked')
        for lo, hi in ((0, .5), (.5, 1.0), (1.0, 1.5), (1.5, 2.0), (2.0, 3.0), (3.0, 99)):
            g = [r for r in firstAll if lo <= r['dD'] < hi]
            if g:
                print('    %.1f-%-4s yd %5d (%4.1f%% of throws) | INT %5.1f%% | complete %5.1f%%' % (
                    lo, ('%.1f' % hi) if hi < 90 else '+', len(g), 100 * len(g) / n,
                    100 * sum(1 for r in g if r['int']) / len(g), 100 * sum(1 for r in g if r['comp']) / len(g)))
        comps = [r for r in rows if r['comp'] and 'dR' in r]
        if comps:
            v = sorted(r['dR'] for r in comps)
            print('    yardstick -- completions (%d): receiver-to-ball p25 %.2f p50 %.2f p75 %.2f yd' % (
                len(v), v[len(v) // 4], v[len(v) // 2], v[3 * len(v) // 4]))
        ints = [r for r in rows if r['int'] and 'dD' in r]
        print('    all interceptions (%d): defender-to-ball p50 %.2f yd, beyond 1 yd %d%%' % (
            len(ints), sorted(r['dD'] for r in ints)[len(ints) // 2] if ints else 0,
            100 * sum(1 for r in ints if r['dD'] > 1.0) // max(1, len(ints))))
    first = [r for r in rows if r.get('first')]
    if first:
        print('  every throw the defender is nearer the ball (%d, %.1f%% of throws), by how much' % (len(first), 100 * len(first) / n))
        for lo, hi in ((0, .3), (.3, .6), (.6, 1.2), (1.2, 99)):
            g = [r for r in first if lo <= r['margin'] < hi]
            if g:
                print('    by %.1f-%-4s yd %5d | INT %5.1f%% | complete %5.1f%% | defender square to it %s' % (
                    lo, ('%.1f' % hi) if hi < 90 else '+', len(g), 100 * sum(1 for r in g if r['int']) / len(g),
                    100 * sum(1 for r in g if r['comp']) / len(g),
                    ('p50 %.2f' % sorted(r['sq'] for r in g)[len(g) // 2]) if all('sq' in r for r in g) else '-'))


def nfl(weeks=4):
    home = {r['gameId']: r['homeTeamAbbr'] for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['passResult'] in ('C', 'I', 'IN') and r['isDefensivePI'] != 'TRUE'}
    rows = []
    files = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
    for w in files[:weeks]:
        cur, fr = None, collections.defaultdict(list)

        def flush(k, fr):
            if k is None or k not in plays:
                return
            p = plays[k]
            ids = sorted(fr)
            ev = {f: next((x['event'] for x in fr[f] if x['event'] not in ('None', '', 'NA')), None) for f in ids}
            arr = next((f for f in ids if ev[f] == 'pass_arrived'), None)
            if arr is None:
                arr = next((f for f in ids if ev[f] in ('pass_outcome_caught', 'pass_outcome_incomplete',
                                                         'pass_outcome_interception')), None)
            if arr is None:
                return
            ball = next((x for x in fr[arr] if x['team'] == 'football'), None)
            if ball is None:
                return
            offSide = 'home' if p['possessionTeam'] == home.get(k[0]) else 'away'
            bx, by = float(ball['x']), float(ball['y'])
            mates = [x for x in fr[arr] if x['team'] == offSide and x['position'] != 'QB']
            foes = [x for x in fr[arr] if x['team'] not in (offSide, 'football')]
            if not mates or not foes:
                return
            t = min(mates, key=lambda x: math.hypot(float(x['x']) - bx, float(x['y']) - by))
            tx, ty = float(t['x']), float(t['y'])
            sep = min(math.hypot(float(x['x']) - tx, float(x['y']) - ty) for x in foes)
            dD = min(math.hypot(float(x['x']) - bx, float(x['y']) - by) for x in foes)
            near = min(foes, key=lambda x: math.hypot(float(x['x']) - tx, float(x['y']) - ty))
            prev = next((x for x in fr.get(arr - 2, []) if x['team'] == 'football'), None)
            ix, iy = (float(prev['x']) - bx, float(prev['y']) - by) if prev else (0.0, 0.0)   # toward where it came from
            n = math.hypot(ix, iy) or 1.0
            front = ((float(near['x']) - tx) * ix + (float(near['y']) - ty) * iy) / n > 0.0
            _dr = math.radians(float(t['dir']) if t['dir'] not in ('', 'NA') else 0.0)
            lead = (bx - tx) * math.sin(_dr) + (by - ty) * math.cos(_dr)
            ux, uy = tx - float(near['x']), ty - float(near['y'])
            un = math.hypot(ux, uy) or 1e-6
            away = ((bx - tx) * ux + (by - ty) * uy) / un
            # the away direction's component across the throw (the side, not along the flight)
            cx, cy = -iy / n, ix / n
            awaySide = ((bx - tx) * cx + (by - ty) * cy) * (1 if (ux * cx + uy * cy) >= 0 else -1)
            fd = sorted(math.hypot(float(x['x']) - tx, float(x['y']) - ty) for x in foes)
            def _v(x):
                a = math.radians(float(x['dir']) if x['dir'] not in ('', 'NA') else 0.0)   # 0 = +y, clockwise
                return float(x['s']) * math.sin(a), float(x['s']) * math.cos(a)
            rvx, rvy = _v(t)
            nvx, nvy = _v(near)
            _dx, _dy = tx - float(near['x']), ty - float(near['y'])
            _dn = math.hypot(_dx, _dy) or 1e-6
            closing = ((nvx - rvx) * _dx + (nvy - rvy) * _dy) / _dn
            dspeed = float(near['s'])
            after = {}
            for lagF in (5, 10, 15, 20):
                fa = fr.get(arr + lagF, [])
                t2 = next((x for x in fa if x['nflId'] == t['nflId']), None)
                n2 = next((x for x in fa if x['nflId'] == near['nflId']), None)
                if t2 is not None and n2 is not None:
                    after[lagF] = (math.hypot(float(t2['x']) - float(n2['x']), float(t2['y']) - float(n2['y'])),
                                   float(n2['s']), float(t2['s']))
            sign = 1.0 if str(t['playDirection']) == 'right' else -1.0
            fwd = next((f for f in ids if ev[f] == 'pass_forward'), None)
            sepRel = None
            if fwd is not None:
                t0 = next((x for x in fr[fwd] if x['nflId'] == t['nflId']), None)
                foes0 = [x for x in fr[fwd] if x['team'] not in (offSide, 'football')]
                if t0 is not None and foes0:
                    sepRel = min(math.hypot(float(x['x']) - float(t0['x']), float(x['y']) - float(t0['y'])) for x in foes0)
            snapBall = next((x for x in fr[ids[0]] if x['team'] == 'football'), None)
            los = float(p['absoluteYardlineNumber']) if p['absoluteYardlineNumber'] else (
                float(snapBall['x']) if snapBall else bx)
            air = (bx - los) * sign
            deeper = [math.hypot(float(x['x']) - tx, float(x['y']) - ty) for x in foes if (float(x['x']) - tx) * sign > 0.0]
            bd = min(foes, key=lambda x: math.hypot(float(x['x']) - bx, float(x['y']) - by))
            o = math.radians(float(bd['o']) if bd['o'] not in ('', 'NA') else 0.0)   # NFL 'o': 0 = +y, clockwise
            sq = max(0.0, min(1.0, (math.sin(o) * ix + math.cos(o) * iy) / n * 0.5 + 0.5))
            rows.append({'sep': sep, 'int': p['passResult'] == 'IN', 'comp': p['passResult'] == 'C',
                         'first': dD < math.hypot(tx - bx, ty - by), 'front': front,
                         'margin': math.hypot(tx - bx, ty - by) - dD, 'sq': sq, 'dD': dD, 'dR': math.hypot(tx - bx, ty - by),
                         'away': away, 'awaySide': awaySide, 'lead': lead, 'rspeed': float(t['s']),
                         'air': air, 'fd': fd[:4], 'yards': float(p['offensePlayResult'] or 0),
                         'closing': closing, 'dspeed': dspeed, 'after': after, 'deeper': sorted(deeper), 'sepRel': sepRel})

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(cur, fr)
                cur, fr = k, collections.defaultdict(list)
            fr[int(r['frameId'])].append(r)
        flush(cur, fr)
    report('NFL', rows)


def sim(n=1500, flags=()):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import field_state as FS
    import initiative as I
    import realroster_check as RC
    RC.VERBOSE = False
    for kv in flags:
        k, v = kv.split('=')
        setattr(I if hasattr(I, k) and not hasattr(FS, k) else FS, k, v not in ('0', 'False'))
    rec = {}
    orig = FS.FieldState.step

    def step(self, *a, **k):
        b = self.ball
        r = orig(self, *a, **k)
        if self.ball is not None and 'sepRel' not in rec:
            t0 = self.get(self.ball.to)
            if t0 is not None:
                rec['sepRel'] = min(math.hypot(d.x - t0.x, d.y - t0.y) for d in self.side(FS.DEFENSE))
        if b is not None and 'sep' not in rec and (self.ball is None or self.ball.seconds <= 1e-9):
            tgt = self.get(b.to)
            if tgt is not None:
                ds = list(self.side(FS.DEFENSE))
                rec['sep'] = min(math.hypot(d.x - tgt.x, d.y - tgt.y) for d in ds)
                rec['fd'] = sorted(math.hypot(d.x - tgt.x, d.y - tgt.y) for d in ds)[:4]
                rec['air'] = b.at[0] - self.los
                rec['deeper'] = sorted(math.hypot(d.x - tgt.x, d.y - tgt.y) for d in ds if d.x > tgt.x)
                _nr = min(ds, key=lambda d: math.hypot(d.x - tgt.x, d.y - tgt.y))
                _dx, _dy = tgt.x - _nr.x, tgt.y - _nr.y
                _dn = math.hypot(_dx, _dy) or 1e-6
                rec['closing'] = ((_nr.vxs - tgt.vxs) * _dx + (_nr.vys - tgt.vys) * _dy) / _dn
                rec['dspeed'] = math.hypot(_nr.vxs, _nr.vys)
                rec['_pair'] = (tgt.slot, _nr.slot, self.clock)
                rec['after'] = {}
                bx, by = b.at
                v = b.vel()
                ix, iy = -v[0], -v[1]
                n = math.hypot(ix, iy) or 1.0
                near = min(ds, key=lambda d: math.hypot(d.x - tgt.x, d.y - tgt.y))
                rec['first'] = min(math.hypot(d.x - bx, d.y - by) for d in ds) < math.hypot(tgt.x - bx, tgt.y - by)
                rec['front'] = ((near.x - tgt.x) * ix + (near.y - tgt.y) * iy) / n > 0.0
                bd = min(ds, key=lambda d: math.hypot(d.x - bx, d.y - by))
                rec['margin'] = math.hypot(tgt.x - bx, tgt.y - by) - math.hypot(bd.x - bx, bd.y - by)
                rec['sq'] = FS.squareToBall(bd, b.at, (ix, iy))
                rec['dD'] = math.hypot(bd.x - bx, bd.y - by)
                rec['dR'] = math.hypot(tgt.x - bx, tgt.y - by)
                _sp = math.hypot(tgt.vxs, tgt.vys)
                rec['rspeed'] = _sp
                rec['lead'] = ((bx - tgt.x) * tgt.vxs + (by - tgt.y) * tgt.vys) / _sp if _sp > 1e-6 else 0.0
                ux, uy = tgt.x - near.x, tgt.y - near.y
                un = math.hypot(ux, uy) or 1e-6
                rec['away'] = ((bx - tgt.x) * ux + (by - tgt.y) * uy) / un
                cx, cy = -iy / n, ix / n
                rec['awaySide'] = ((bx - tgt.x) * cx + (by - tgt.y) * cy) * (1 if (ux * cx + uy * cy) >= 0 else -1)
        pr = rec.get('_pair')
        if pr is not None:
            for lagF in (5, 10, 15, 20):
                if lagF not in rec['after'] and self.clock >= pr[2] + lagF * 0.1 - 1e-9:
                    t2, n2 = self.get(pr[0]), self.get(pr[1])
                    if t2 is not None and n2 is not None:
                        rec['after'][lagF] = (math.hypot(t2.x - n2.x, t2.y - n2.y), math.hypot(n2.vxs, n2.vys),
                                              math.hypot(t2.vxs, t2.vys))
        return r
    FS.FieldState.step = step
    rows = []
    for i in range(n):
        rec.clear()
        rng = random.Random(7700001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
        if o['outcome'] in ('complete', 'incomplete', 'interception') and 'sep' in rec:
            rows.append({'sep': rec['sep'], 'int': o['outcome'] == 'interception', 'comp': o['outcome'] == 'complete',
                         'first': rec['first'], 'front': rec['front'], 'margin': rec['margin'], 'sq': rec['sq'], 'dD': rec['dD'], 'dR': rec['dR'],
                         'away': rec['away'], 'awaySide': rec['awaySide'], 'lead': rec['lead'], 'rspeed': rec['rspeed'],
                         'air': rec['air'], 'fd': rec['fd'], 'closing': rec['closing'], 'dspeed': rec['dspeed'],
                         'after': dict(rec.get('after') or {}), 'deeper': rec.get('deeper') or [], 'sepRel': rec.get('sepRel'),
                         'yards': (o.get('airYards') or 0) + (o.get('yac') or 0) if o['outcome'] == 'complete' else 0})
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        rest = [x for x in a[1:] if '=' not in x]
        sim(int(rest[0]) if rest else 1500, [x for x in a[1:] if '=' in x])
    else:
        nfl(int(a[1]) if len(a) > 1 else 4)
