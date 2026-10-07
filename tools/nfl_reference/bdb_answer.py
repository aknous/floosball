"""When a passer answers the rush -- NFL (Big Data Bowl 2023, licensed, local reference only) against the sim.

At the moment he ACTS -- the throw (`pass_forward`), or the escape from the pocket (as `bdb_escape.py`: 1.5 yards
past his set depth, over 3 yd/s for 0.3 s, still behind the line) -- the nearest pass rusher's distance and his time to
reach the passer at the rate he is closing (distance / closing speed; None when nobody is closing). Dropbacks with no
play action, split PRESSURED (PFF charted a hit, hurry or sack on the play) and CLEAN. The sim measures the same at its
release and at the moment he commits to scrambling, with its own latched pressure flag.
Usage: python tools/nfl_reference/bdb_answer.py nfl [weeks] | sim [dropbacks]   (run from the repo root)"""
import collections, csv, glob, math, os, random, re, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2023'


def q(v, ps=(25, 50, 75)):
    v = sorted(x for x in v if x is not None)
    if not v:
        return '-'
    return ' '.join('p%d %.2f' % (p, v[min(len(v) - 1, int(len(v) * p / 100))]) for p in ps)


def nearest(qx, qy, qvx, qvy, rushers):
    """(distance, time to reach) of the closest rusher, each rusher as (x, y, vx, vy)."""
    gap0, ttr = None, None
    for x, y, vx, vy in rushers:
        dx, dy = qx - x, qy - y
        gap = math.hypot(dx, dy)
        closing = ((vx - qvx) * dx + (vy - qvy) * dy) / max(1e-6, gap)
        t = gap / closing if closing > 0.2 else None
        if gap0 is None or gap < gap0:
            gap0 = gap
        if t is not None and (ttr is None or t < ttr):
            ttr = t
    return gap0, ttr


def report(name, rows):
    print('== %s: %d actions' % (name, len(rows)))
    for kind in ('throw', 'escape'):
        for pk in ('pressured', 'clean'):
            g = [r for r in rows if r['kind'] == kind and r['press'] == (pk == 'pressured')]
            if len(g) < 10:
                continue
            print('  %-6s %-9s %5d | at %s s after the snap | nearest rusher %s yd | time to reach %s s (nobody closing %d%%)' % (
                kind, pk, len(g), q([r['t'] for r in g]), q([r['gap'] for r in g]), q([r['ttr'] for r in g]),
                100 * sum(1 for r in g if r['ttr'] is None) // len(g)))


def _vel(r):
    s, d = float(r['s']), math.radians(float(r['dir']) if r['dir'] not in ('', 'NA') else 0.0)
    return s * math.sin(d), s * math.cos(d)


def nfl(weeks=8):
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['pff_playAction'] == '0' and r['passResult'] in ('C', 'I', 'IN', 'S', 'R')}
    role, press, lined = collections.defaultdict(dict), collections.defaultdict(bool), collections.defaultdict(dict)
    for r in csv.DictReader(open(os.path.join(D, 'pffScoutingData.csv'))):
        k = (r['gameId'], r['playId'])
        if k not in plays:
            continue
        role[k][r['nflId']] = r['pff_role']
        lined[k][r['nflId']] = r['pff_positionLinedUp']
        if r['pff_role'] == 'Pass Rush' and '1' in (r['pff_hit'], r['pff_hurry'], r['pff_sack']):
            press[k] = True
    rows = []
    files = sorted(glob.glob(os.path.join(D, 'week*.csv')), key=lambda p: int(re.findall(r'\d+', os.path.basename(p))[0]))
    for w in files[:weeks]:
        cur, buf = None, []

        def flush(k, buf):
            if k is None or k not in plays:
                return
            snap = next((int(r['frameId']) for r in buf if r['event'] in ('ball_snap', 'autoevent_ballsnap')), None)
            if snap is None:
                return
            fr = collections.defaultdict(dict)
            for r in buf:
                fr[int(r['frameId'])][r['nflId']] = r
            rl = role.get(k, {})
            qb = next((n for n, x in rl.items() if x == 'Pass'), None)
            ball = next((r for r in buf if int(r['frameId']) == snap and r['team'] == 'football'), None)
            if qb is None or ball is None or qb not in fr[snap]:
                return
            right = buf[0]['playDirection'] == 'right'
            los = float(ball['x'])
            depth = lambda x: (los - x) if right else (x - los)

            def at(f, kind):
                qq = fr[f].get(qb)
                if qq is None:
                    return
                qvx, qvy = _vel(qq)
                rush = [(float(x['x']), float(x['y']), *_vel(x)) for n, x in fr[f].items() if rl.get(n) == 'Pass Rush']
                if not rush:
                    return
                gap, ttr = nearest(float(qq['x']), float(qq['y']), qvx, qvy, rush)
                rows.append({'kind': kind, 'press': press[k], 't': (f - snap) / 10.0, 'gap': gap, 'ttr': ttr})

            rel = next((int(r['frameId']) for r in buf if r['event'] == 'pass_forward'), None)
            fids = sorted(f for f in fr if f >= snap)
            d0 = depth(float(fr[snap][qb]['x']))
            esc = None
            for f in fids:
                if rel is not None and f >= rel:
                    break
                qq = fr[f].get(qb)
                if qq is None or (depth(float(qq['x'])) < d0 + 1.5 and f - snap < 10):
                    continue
                if depth(float(qq['x'])) <= 0.0:
                    break
                if all(fr[g].get(qb) is not None and float(fr[g][qb]['s']) > 3.0 for g in range(f, f + 4)):
                    esc = f
                    break
            if plays[k]['dropBackType'].startswith('SCRAMBLE') and esc is not None:
                at(esc, 'escape')
            if rel is not None and not plays[k]['dropBackType'].startswith('SCRAMBLE'):
                at(rel, 'throw')

        for r in csv.DictReader(open(w)):
            k = (r['gameId'], r['playId'])
            if k != cur:
                flush(cur, buf)
                cur, buf = k, []
            buf.append(r)
        flush(cur, buf)
    report('NFL', rows)


def sim(n=3000):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import field_state as FS
    import initiative as I
    import realroster_check as RC
    RC.VERBOSE = False
    rec = {}

    def snapshot(fld, kind):
        qb = fld.get('qb')
        if qb is None or kind in rec:
            return
        rush = [(d.x, d.y, d.vxs, d.vys) for d in fld.side(FS.DEFENSE) if type(FS.liveObjective(d)).__name__ == 'RushPasser']
        if not rush:
            return
        gap, ttr = nearest(qb.x, qb.y, qb.vxs, qb.vys, rush)
        rec[kind] = {'t': fld.clock, 'gap': gap, 'ttr': ttr}

    origThrow = FS.FieldState.throw

    def throw(self, frm, to, at, seconds, *a, **k):
        if 'escape' not in rec:
            snapshot(self, 'throw')
        return origThrow(self, frm, to, at, seconds, *a, **k)

    FS.FieldState.throw = throw
    origStep = FS.FieldState.step

    def step(self, *a, **k):
        qb = self.get('qb')
        if qb is not None and self.ball is None and self.ballCarrier == 'qb':
            j = FS.liveObjective(qb)
            if isinstance(j, FS.Passer) and j.scrambling:
                snapshot(self, 'escape')
        return origStep(self, *a, **k)

    FS.FieldState.step = step
    rows = []
    for i in range(n):
        rec.clear()
        rng = random.Random(777 * 1000003 + i)
        of, d, con, dep, _r, _q = RC.buildPass(rng)
        o = I.resolve(of, d, con, dep, rng)
        for kind in ('throw', 'escape'):
            if kind in rec:
                rows.append(dict(rec[kind], kind=kind, press=bool(o.get('pressured'))))
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 3000)
    else:
        nfl(int(a[1]) if len(a) > 1 else 8)
