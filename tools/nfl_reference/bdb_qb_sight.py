"""Where the defender who made the play stood in the passer's sight at the release -- NFL (Big Data Bowl 2021, licensed,
local reference only) against the sim, measured the same way.

At the release (NFL `pass_forward`; sim the moment the ball is thrown): the TARGET is the offensive player nearest the ball
when it arrives (NFL `pass_arrived` / the first outcome event), the DEFENDER who made the play is the one nearest the ball
then (on an interception, the man who caught it). For that defender at the release:
  * ANGLE off the passer's facing (NFL `o`, body orientation; sim his hips, and his head where it differs);
  * DEPTH along the line of the throw, as a fraction of the distance to the target: under 0.8 underneath him, 0.8-1.2
    level, over 1.2 behind him; and how far off that line he is.
A check on the convention: the passer's facing against the direction to his target, which should mostly be small.
`before=SECS` takes everything that long before the release instead (NFL tracking is 10 frames a second): where the
passer was looking DURING the read, when a misread happens, rather than once he has turned to throw.
Usage: python tools/nfl_reference/bdb_qb_sight.py nfl [weeks] [before=SECS] | sim [dropbacks] [before=SECS]"""
import collections, csv, glob, math, os, random, re, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2021'


def _ang(ax, ay, bx, by):
    na, nb = math.hypot(ax, ay), math.hypot(bx, by)
    if na < 1e-6 or nb < 1e-6:
        return None
    return math.degrees(math.acos(max(-1.0, min(1.0, (ax * bx + ay * by) / (na * nb)))))


def geometry(q, f, tgt, d):
    """q passer, f his facing (unit), tgt target, d defender: (angle off facing, depth fraction, yards off the line,
    angle of the target off facing)."""
    tx, ty = tgt[0] - q[0], tgt[1] - q[1]
    L = math.hypot(tx, ty)
    dx, dy = d[0] - q[0], d[1] - q[1]
    along = (dx * tx + dy * ty) / max(1e-6, L)
    off = abs(dx * ty - dy * tx) / max(1e-6, L)
    return _ang(f[0], f[1], dx, dy), along / max(1e-6, L), off, _ang(f[0], f[1], tx, ty)


def report(name, rows):
    def q(v):
        v = sorted(x for x in v if x is not None)
        return 'p25 %.0f p50 %.0f p75 %.0f' % (v[len(v) // 4], v[len(v) // 2], v[3 * len(v) // 4]) if v else '-'
    print('== %s: %d throws, %d interceptions' % (name, len(rows), sum(1 for r in rows if r['int'])))
    print('  check -- his target off his facing at the release: %s deg' % q([r['tgtAng'] for r in rows]))
    for lbl, g in (('defender nearest every caught ball', [r for r in rows if r['comp']]),
                   ('defender nearest every incomplete', [r for r in rows if not r['comp'] and not r['int']]),
                   ('the INTERCEPTOR', [r for r in rows if r['int']])):
        if not g:
            continue
        n = len(g)
        a = [r['ang'] for r in g if r['ang'] is not None]
        print('  %-36s %5d | off his facing %s deg' % (lbl, n, q(a)))
        print('      angle  under 15 %4.1f%%  15-45 %4.1f%%  45-90 %4.1f%%  past 90 %4.1f%%' % tuple(
            100 * sum(1 for x in a if lo <= x < hi) / max(1, len(a)) for lo, hi in ((0, 15), (15, 45), (45, 90), (90, 181))))
        print('      depth  underneath %4.1f%%  level %4.1f%%  behind him %4.1f%% | off the throw line %s yd' % (
            100 * sum(1 for r in g if r['depth'] < 0.8) / n, 100 * sum(1 for r in g if 0.8 <= r['depth'] <= 1.2) / n,
            100 * sum(1 for r in g if r['depth'] > 1.2) / n,
            ('p50 %.1f' % sorted(r['off'] for r in g)[n // 2])))


def nfl(weeks=17, before=0.0):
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
            rel = next((f for f in ids if ev[f] == 'pass_forward'), None)
            arr = next((f for f in ids if ev[f] == 'pass_arrived'), None)
            if p['passResult'] == 'IN':
                arr = next((f for f in ids if ev[f] == 'pass_outcome_interception'), arr)
            if arr is None:
                arr = next((f for f in ids if ev[f] in ('pass_outcome_caught', 'pass_outcome_incomplete')), None)
            if rel is None or arr is None:
                return
            rel = rel - int(round(before * 10))
            if rel not in fr:
                return
            ball = next((x for x in fr[arr] if x['team'] == 'football'), None)
            if ball is None:
                return
            offSide = 'home' if p['possessionTeam'] == home.get(k[0]) else 'away'
            bx, by = float(ball['x']), float(ball['y'])
            qbs = [x for x in fr[rel] if x['team'] == offSide and x['position'] == 'QB']
            mates = [x for x in fr[arr] if x['team'] == offSide and x['position'] != 'QB']
            foes = [x for x in fr[arr] if x['team'] not in (offSide, 'football')]
            if not qbs or not mates or not foes:
                return
            qb = qbs[0]
            if qb['o'] in ('', 'NA'):
                return
            o = math.radians(float(qb['o']))
            face = (math.sin(o), math.cos(o))
            t = min(mates, key=lambda x: math.hypot(float(x['x']) - bx, float(x['y']) - by))
            dd = min(foes, key=lambda x: math.hypot(float(x['x']) - bx, float(x['y']) - by))
            at = {x['nflId']: x for x in fr[rel]}
            if t['nflId'] not in at or dd['nflId'] not in at:
                return
            tr, dr = at[t['nflId']], at[dd['nflId']]
            g = geometry((float(qb['x']), float(qb['y'])), face, (float(tr['x']), float(tr['y'])),
                         (float(dr['x']), float(dr['y'])))
            rows.append({'ang': g[0], 'depth': g[1], 'off': g[2], 'tgtAng': g[3],
                         'int': p['passResult'] == 'IN', 'comp': p['passResult'] == 'C'})

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(cur, fr)
                cur, fr = k, collections.defaultdict(list)
            fr[int(r['frameId'])].append(r)
        flush(cur, fr)
    report('NFL, %.1f s before the release' % before if before else 'NFL', rows)


def sim(n=3000, before=0.0):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import field_state as FS
    import initiative as I
    import realroster_check as RC
    RC.VERBOSE = False
    rec = {}
    origThrow = FS.FieldState.throw
    origStep = FS.FieldState.step

    def snap(self):
        qb = self.get('qb')
        if qb is None:
            return None
        lx, ly = FS.lookOf(qb)
        return dict(t=self.clock, q=(qb.x, qb.y), hips=(qb.fx, qb.fy), head=(lx, ly),
                    pos={a2.slot: (a2.x, a2.y) for a2 in list(self.side(FS.DEFENSE)) + list(self.side(FS.OFFENSE))})

    def step(self, *a, **k):
        if self.ball is None and self.ballCarrier == 'qb':
            s0 = snap(self)
            if s0 is not None:
                rec.setdefault('hist', []).append(s0)
        return origStep(self, *a, **k)

    def throw(self, frm, to, at, seconds, *a, **k):
        now = snap(self)
        if now is not None:
            if before > 0.0:
                h = [x for x in rec.get('hist', []) if x['t'] <= self.clock - before + 1e-6]
                rec['rel'] = h[-1] if h else None
            else:
                rec['rel'] = now
        return origThrow(self, frm, to, at, seconds, *a, **k)

    FS.FieldState.step = step

    FS.FieldState.throw = throw
    origArr = FS._resolveArrival

    def arr(field, rng):
        b = field.ball
        if b is not None:
            rec['tgt'] = b.to
            rec['near'] = min(field.side(FS.DEFENSE), key=lambda d: math.hypot(d.x - b.at[0], d.y - b.at[1])).slot
        return origArr(field, rng)

    FS._resolveArrival = arr
    rows, headRows = [], []
    for i in range(n):
        rec.clear()
        rng = random.Random(777 * 1000003 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
        if o['outcome'] not in ('complete', 'incomplete', 'interception') or not rec.get('rel') or 'near' not in rec:
            continue
        rl = rec['rel']
        if rec['tgt'] not in rl['pos'] or rec['near'] not in rl['pos']:
            continue
        for face, out in ((rl['hips'], rows), (rl['head'], headRows)):
            g = geometry(rl['q'], face, rl['pos'][rec['tgt']], rl['pos'][rec['near']])
            out.append({'ang': g[0], 'depth': g[1], 'off': g[2], 'tgtAng': g[3],
                        'int': o['outcome'] == 'interception', 'comp': o['outcome'] == 'complete'})
    tag = ', %.1f s before the release' % before if before else ''
    report('sim (his hips, as NFL body orientation)' + tag, rows)
    report('sim (his head, what the vision cone uses)' + tag, headRows)


if __name__ == '__main__':
    a = sys.argv[1:]
    bf = next((float(x.split('=')[1]) for x in a if x.startswith('before=')), 0.0)
    a = [x for x in a if not x.startswith('before=')]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 3000, bf)
    else:
        nfl(int(a[1]) if len(a) > 1 else 17, bf)
