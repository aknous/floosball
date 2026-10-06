"""The quarterback after his drop: does he keep going back, and how -- NFL (Big Data Bowl 2023, licensed, local reference
only) against the sim's dropbacks, measured the same way.

Traditional dropbacks without play action (NFL `dropBackType` TRADITIONAL, `pff_playAction` 0), from the gun (5+ yards
deep at the snap... measured: deeper than 2 yards) or under centre. Depth is yards behind the ball at the snap, + deeper.
  * DEPTH over time from the snap, while the ball is still in his hands;
  * THE SET: once he is 1.5 yards deeper than at the snap, the first moment his backward speed stays under 1 yd/s for
    0.2 s -- when, and how deep;
  * AFTER THE SET until the throw: how much deeper he goes, how far sideways, the rate, and the time held;
    split by whether a rusher was within 2 yards before the throw (pressure).
Usage: python tools/nfl_reference/bdb_qbdrift.py nfl [weeks] | sim [dropbacks] [FLAG=0 ...]"""
import collections, csv, glob, math, os, random, re, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023'
TIMES = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5)
SET_SPEED = 1.0          # yd/s backward: slower than this for SET_HOLD seconds is set
SET_HOLD = 0.2
SET_AFTER_DROP = 1.5    # yards deeper than at the snap before a stop counts as his set
PRESSURE = 2.0


def q(v, ps=(25, 50, 75)):
    v = sorted(x for x in v if x is not None)
    if not v:
        return '-'
    return ' '.join('p%d %.1f' % (p, v[min(len(v) - 1, int(len(v) * p / 100))]) for p in ps)


def measure(path, rushPaths):
    """path: [(t, depth, width)] for the quarterback from the snap to the throw; rushPaths: [[(t, x, y)]] for the
    rushers in the same frame (x = -depth). Returns the row, or None."""
    if len(path) < 4:
        return None
    t0 = path[0][0]
    row = {'d0': path[0][1], 'tt': path[-1][0] - t0, 'depth': {}, 'atThrow': path[-1][1]}
    for T in TIMES:
        p = min(path, key=lambda r: abs(r[0] - t0 - T))
        if abs(p[0] - t0 - T) <= 0.06:
            row['depth'][T] = p[1]
    # the set
    setAt = None
    for i in range(1, len(path)):
        t = path[i][0] - t0
        if t < 0.3 or path[i][1] < path[0][1] + SET_AFTER_DROP:
            continue                          # not before he has dropped: a gun quarterback pauses to catch the snap
        j = i
        ok = True
        while j < len(path) and path[j][0] - path[i][0] <= SET_HOLD + 1e-9:
            if j > 0:
                dt = path[j][0] - path[j - 1][0]
                if dt > 0 and (path[j][1] - path[j - 1][1]) / dt >= SET_SPEED:
                    ok = False
                    break
            j += 1
        if ok and path[min(j, len(path) - 1)][0] - path[i][0] >= SET_HOLD - 1e-9:
            setAt = i
            break
    if setAt is not None:
        s = path[setAt]
        e = path[-1]
        held = e[0] - s[0]
        row['set'] = {'t': s[0] - t0, 'depth': s[1], 'held': held, 'deeper': e[1] - s[1], 'side': abs(e[2] - s[2])}
    # pressure before the throw
    qAt = {round(t, 3): (d, w) for t, d, w in path}
    pr = False
    for rp in rushPaths:
        for t, x, y in rp:
            qq = qAt.get(round(t, 3))
            if qq and math.hypot(-qq[0] - x, qq[1] - y) <= PRESSURE:
                pr = True
                break
        if pr:
            break
    row['pressured'] = pr
    return row


def report(name, rows):
    for kind in ('gun', 'under'):
        g = [r for r in rows if r['kind'] == kind]
        if len(g) < 20:
            continue
        print('== %s, %s: %d dropbacks to a throw; at the snap %s deep; throw at %s s' % (
            name, kind, len(g), q([r['d0'] for r in g], (50,)), q([r['tt'] for r in g])))
        print('  depth over time (p50, still holding it): ' + '  '.join(
            '%.1fs %.1f' % (T, st.median([r['depth'][T] for r in g if T in r['depth']]))
            for T in TIMES if sum(1 for r in g if T in r['depth']) >= 20))
        cells = []
        for lo, hi in ((0.0, 1.5), (1.5, 2.0), (2.0, 2.5), (2.5, 3.0), (3.0, 4.0), (4.0, 9.0)):
            b = [r['atThrow'] for r in g if lo <= r['tt'] < hi]
            if len(b) >= 15:
                cells.append('%.1f-%.1fs %.1f (n %d)' % (lo, hi, st.median(b), len(b)))
        print('  depth AT THE THROW by when it came (p50): ' + '  '.join(cells))
        s = [r for r in g if r.get('set')]
        print('  set on %d%%: at %s s, %s deep' % (100 * len(s) // max(1, len(g)), q([r['set']['t'] for r in s]),
                                                   q([r['set']['depth'] for r in s])))
        for lab, sub in (('not pressured', [r for r in s if not r['pressured']]), ('pressured', [r for r in s if r['pressured']])):
            if not sub:
                continue
            long_ = [r for r in sub if r['set']['held'] >= 0.5]
            print('  after the set, %-13s %4d: held %s s | deeper %s yd | sideways %s yd' % (
                lab, len(sub), q([r['set']['held'] for r in sub]), q([r['set']['deeper'] for r in sub]),
                q([r['set']['side'] for r in sub])))
            if long_:
                print('      held 0.5 s or more (%d): deeper at %s yd/s, sideways %s yd/s' % (
                    len(long_), q([r['set']['deeper'] / r['set']['held'] for r in long_]),
                    q([r['set']['side'] / r['set']['held'] for r in long_])))


def nfl(weeks=8):
    plays = {}
    for r in csv.DictReader(open(os.path.join(D, 'plays.csv'))):
        if r['dropBackType'] == 'TRADITIONAL' and r['pff_playAction'] == '0':
            plays[(r['gameId'], r['playId'])] = r
    roles = collections.defaultdict(dict)
    for r in csv.DictReader(open(os.path.join(D, 'pffScoutingData.csv'))):
        roles[(r['gameId'], r['playId'])][r['nflId']] = r['pff_role']
    rows = []
    files = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
    for w in files[:weeks]:
        cur, fr = None, collections.defaultdict(list)

        def flush(k, fr):
            if k is None or k not in plays:
                return
            ids = sorted(fr)
            ev = {f: next((x['event'] for x in fr[f] if x['event'] not in ('None', '', 'NA')), None) for f in ids}
            snap = next((f for f in ids if ev[f] in ('ball_snap', 'autoevent_ballsnap')), None)
            throw = next((f for f in ids if ev[f] in ('pass_forward', 'autoevent_passforward')), None)
            if snap is None or throw is None or throw <= snap:
                return
            ball = next((x for x in fr[snap] if x['team'] == 'football'), None)
            rl = roles.get(k, {})
            qbId = next((n for n, ro in rl.items() if ro == 'Pass'), None)
            if ball is None or qbId is None:
                return
            left = fr[snap][0]['playDirection'] == 'left'
            los, by = float(ball['x']), float(ball['y'])
            norm = lambda x, y: ((x - los) if left else (los - x), (by - y) if left else (y - by))  # (depth, width)
            path, rush = [], collections.defaultdict(list)
            for f in ids:
                if f < snap or f > throw:
                    continue
                for x in fr[f]:
                    if x['nflId'] in ('NA', ''):
                        continue
                    d, wdt = norm(float(x['x']), float(x['y']))
                    t = (f - snap) / 10.0
                    if x['nflId'] == qbId:
                        path.append((t, d, wdt))
                    elif rl.get(x['nflId']) == 'Pass Rush':
                        rush[x['nflId']].append((t, -d, wdt))
            row = measure(path, list(rush.values()))
            if row:
                row['kind'] = 'gun' if row['d0'] > 2.0 else 'under'
                rows.append(row)

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(cur, fr)
                cur, fr = k, collections.defaultdict(list)
            fr[int(r['frameId'])].append(r)
        flush(cur, fr)
    report('NFL', rows)


def sim(n=800, flags=()):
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
        r = orig(self, *a, **k)
        if rec.get('done'):
            return r
        qb = self.get('qb')
        if qb is None:
            return r
        if 'los' not in rec:
            rec['los'], rec['by'], rec['path'], rec['rush'] = self.los, qb.y, [], collections.defaultdict(list)
        if self.ball is not None or self.ballCarrier != 'qb':
            rec['done'] = 'throw' if self.ball is not None else 'other'
            return r
        t = self.clock
        rec['path'].append((t, rec['los'] - qb.x, qb.y - rec['by']))
        for d in self.side(FS.DEFENSE):
            if isinstance(FS.liveObjective(d), FS.RushPasser):
                rec['rush'][d.slot].append((t, d.x - rec['los'], d.y - rec['by']))
        return r
    FS.FieldState.step = step
    rows = []
    for i in range(n):
        rec.clear()
        rng = random.Random(7700001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
        if rec.get('done') != 'throw' or not rec.get('path'):
            continue
        row = measure(rec['path'], list(rec['rush'].values()))
        if row:
            row['kind'] = 'gun' if row['d0'] > 2.0 else 'under'
            rows.append(row)
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        rest = [x for x in a[1:] if '=' not in x]
        sim(int(rest[0]) if rest else 800, [x for x in a[1:] if '=' in x])
    else:
        nfl(int(a[1]) if len(a) > 1 else 8)
