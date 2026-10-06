"""The pass rush's get-off -- NFL (Big Data Bowl 2023, licensed, local reference only) against the sim, measured the same way.

Traditional dropbacks without play action. Every rusher (PFF role 'Pass Rush'; in the sim, a `RushPasser` once the play
is read), split edge (lined up outside his tackle's outside shoulder: the tackle's width + 0.5) and inside:
  * WHEN HE FIRST MOVES: the first moment he is 0.25 yards from where he stood at the snap;
  * HOW FAR UPFIELD at each tenth of a second -- toward the offense's backfield, from his depth at the snap;
  * his speed at each tenth.
Upfield is measured the same way on both sides: + = through the line toward the passer.
Usage: python tools/nfl_reference/bdb_getoff.py nfl [weeks] | sim [dropbacks] [FLAG=0|1 ...]  (run from the repo root)
"""
import collections, csv, glob, math, os, random, re, statistics as st, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023'
TIMES = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0)
MOVED = 0.25


def q(v, ps=(25, 50, 75)):
    v = sorted(v)
    if not v:
        return '-'
    return ' '.join('p%d %.2f' % (p, v[min(len(v) - 1, int(len(v) * p / 100))]) for p in ps)


def measure(path):
    """path: [(t, upfield, lateral)] from the snap. Returns {first, up{T}, speed{T}}."""
    t0, u0, l0 = path[0]
    row = {'first': None, 'up': {}, 'speed': {}}
    for i, (t, u, l) in enumerate(path):
        if row['first'] is None and math.hypot(u - u0, l - l0) >= MOVED:
            row['first'] = t - t0
        for T in TIMES:
            if abs(t - t0 - T) < 0.051 and T not in row['up']:
                row['up'][T] = u - u0
                if i > 0 and t > path[i - 1][0]:
                    row['speed'][T] = math.hypot(u - path[i - 1][1], l - path[i - 1][2]) / (t - path[i - 1][0])
    return row


def report(name, rows):
    for edge in (True, False, 'route'):
        g = [r for r in rows if r['edge'] == edge]
        if len(g) < 20:
            continue
        print('== %s %s: %d' % (name, {True: 'edge rushers', False: 'inside rushers', 'route': 'receivers off the line (a control: their launch is known to be quick)'}[edge], len(g)))
        print('  first moves (%.2f yd from his stance) at %s s' % (MOVED, q([r['first'] for r in g if r['first'] is not None])))
        print('  upfield  ' + '  '.join('%.1fs %+.2f' % (T, st.median([r['up'][T] for r in g if T in r['up']]))
                                     for T in TIMES if sum(1 for r in g if T in r['up']) >= 20))
        print('  speed    ' + '  '.join('%.1fs %.2f' % (T, st.median([r['speed'][T] for r in g if T in r['speed']]))
                                     for T in TIMES if sum(1 for r in g if T in r['speed']) >= 20))


def nfl(weeks=4):
    plays = {(r['gameId'], r['playId']) for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['dropBackType'] == 'TRADITIONAL' and r['pff_playAction'] == '0'}
    roles, lined = collections.defaultdict(dict), collections.defaultdict(dict)
    for r in csv.DictReader(open(os.path.join(D, 'pffScoutingData.csv'))):
        k = (r['gameId'], r['playId'])
        roles[k][r['nflId']] = r['pff_role']
        lined[k][r['nflId']] = r.get('pff_positionLinedUp', '')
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
            if snap is None:
                return
            ball = next((x for x in fr[snap] if x['team'] == 'football'), None)
            if ball is None:
                return
            rl, ln = roles.get(k, {}), lined.get(k, {})
            right = fr[snap][0]['playDirection'] == 'right'      # the offense goes toward +x
            los, by = float(ball['x']), float(ball['y'])
            up = lambda x: (los - x) if right else (x - los)      # + = into the offense's backfield
            tackles = [abs(float(x['y']) - by) for x in fr[snap] if ln.get(x['nflId']) in ('LT', 'RT')]
            if not tackles:
                return
            box = max(tackles) + 0.5
            paths = collections.defaultdict(list)
            for f in ids:
                if f < snap or f > snap + 12:
                    continue
                for x in fr[f]:
                    if rl.get(x['nflId']) == 'Pass Rush':
                        paths[x['nflId']].append(((f - snap) / 10.0, up(float(x['x'])), float(x['y']) - by))
                    elif rl.get(x['nflId']) == 'Pass Route' and ln.get(x['nflId'], '')[:2] in ('LW', 'RW', 'SL', 'SR'):
                        # a receiver going downfield: his "upfield" is the other way
                        paths[('r', x['nflId'])].append(((f - snap) / 10.0, -up(float(x['x'])), float(x['y']) - by))
            for nid, p in paths.items():
                if len(p) >= 6:
                    row = measure(p)
                    row['edge'] = 'route' if isinstance(nid, tuple) else abs(p[0][2]) > box
                    rows.append(row)

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(cur, fr)
                cur, fr = k, collections.defaultdict(list)
            fr[int(r['frameId'])].append(r)
        flush(cur, fr)
    report('NFL', rows)


def sim(n=600, flags=()):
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
        if 'paths' not in rec:                     # the snap: everybody where they stand
            rec['paths'] = collections.defaultdict(list)
            rec['los'], rec['t0'] = self.los, self.clock
            box = max(abs(self.get(s).y) for s in ('ol1', 'ol5') if self.get(s) is not None) + 0.5
            rec['edge'] = {d.slot: abs(d.y) > box for d in self.side(FS.DEFENSE)}
            for d in self.side(FS.DEFENSE):
                rec['paths'][d.slot].append((0.0, self.los - d.x, d.y))   # + = into the offense's backfield (-x)
            for s in ('wr1', 'wr2'):
                if self.get(s) is not None:
                    rec['paths'][s].append((0.0, self.get(s).x - self.los, self.get(s).y))
        r = orig(self, *a, **k)
        t = self.clock - rec['t0']
        if t <= 1.25:
            for d in self.side(FS.DEFENSE):
                rec['paths'][d.slot].append((t, rec['los'] - d.x, d.y))
            for s in ('wr1', 'wr2'):
                if self.get(s) is not None:
                    rec['paths'][s].append((t, self.get(s).x - rec['los'], self.get(s).y))
            rec.setdefault('rushers', set()).update(
                d.slot for d in self.side(FS.DEFENSE) if isinstance(FS.liveObjective(d), FS.RushPasser))
        return r
    FS.FieldState.step = step
    rows = []
    for i in range(n):
        rec.clear()
        rng = random.Random(7700001 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        I.resolve(of, d, con, dep, rng)
        for slot in tuple(rec.get('rushers', ())) + ('wr1', 'wr2'):
            p = rec['paths'].get(slot, [])
            if len(p) >= 6:
                row = measure(p)
                row['edge'] = 'route' if slot.startswith('wr') else rec['edge'].get(slot, False)
                rows.append(row)
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        rest = [x for x in a[1:] if '=' not in x]
        sim(int(rest[0]) if rest else 600, [x for x in a[1:] if '=' in x])
    else:
        nfl(int(a[1]) if len(a) > 1 else 4)
