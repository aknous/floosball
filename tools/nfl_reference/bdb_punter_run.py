"""The punter who runs it -- NFL (Big Data Bowl 2022, 2018-20, licensed, local reference only) against the sim.

A punter run is a fake punt (result `Non-Special Teams Result`, not an aborted snap) whose ball carrier is the punter --
the kicking team's deepest man at the snap (`kickerId` is blank on a fake) -- with no pass. For each: his depth behind the line at the snap, when he TAKES OFF (first moment his speed toward the line is over
3 yd/s), and at that moment the nearest return man and how many are within 5 and within 10 yards of him; the gain.
Usage: python tools/nfl_reference/bdb_punter_run.py nfl | sim [N]   (run from the repo root)"""
import collections, csv, glob, math, os, random, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'


def q(v):
    v = sorted(x for x in v if x is not None)
    if not v:
        return '-'
    return 'p25 %.1f p50 %.1f p75 %.1f' % (v[len(v) // 4], v[len(v) // 2], v[3 * len(v) // 4])


def report(name, rows):
    print('== %s: %d punter runs' % (name, len(rows)))
    if not rows:
        return
    print('  depth at the snap      %s yd' % q([r['depth'] for r in rows]))
    print('  takes off              %s s after the snap' % q([r['go'] for r in rows]))
    print('  nearest return man     %s yd when he takes off' % q([r['near'] for r in rows]))
    print('  return men within 5 yd %s, within 10 yd %s' % (q([r['n5'] for r in rows]), q([r['n10'] for r in rows])))
    print('  gain                   %s yd' % q([r['gain'] for r in rows]))


def nfl():
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Punt' and r['specialTeamsResult'] == 'Non-Special Teams Result'
             and ' pass ' not in r['playDescription'] and 'Aborted' not in r['playDescription']}
    games = {r['gameId']: r for r in csv.DictReader(open(os.path.join(D, 'games.csv')))}
    keep = collections.defaultdict(list)
    for path in sorted(glob.glob(os.path.join(D, 'tracking20*.csv'))):
        for r in csv.DictReader(open(path)):
            k = (r['gameId'], r['playId'])
            if k in plays:
                keep[k].append(r)
    rows = []
    for k, buf in keep.items():
        p = plays[k]
        off = 'home' if p['possessionTeam'] == games[k[0]]['homeTeamAbbr'] else 'away'
        fr = collections.defaultdict(dict)
        for r in buf:
            fr[int(r['frameId'])][r['nflId'] or 'football'] = r
        snap = next((int(r['frameId']) for r in buf if r['event'] == 'ball_snap'), None)
        if snap is None:
            continue
        right = buf[0]['playDirection'] == 'right'
        ball0 = next((x for x in fr[snap].values() if x['team'] == 'football'), None)
        if ball0 is None:
            continue
        # `kickerId` is blank on a fake: the punter is the deepest man of the kicking team at the snap
        back = lambda x: (float(ball0['x']) - float(x['x'])) * (1.0 if right else -1.0)
        offs = [x for x in fr[snap].values() if x['team'] == off]
        if not offs:
            continue
        punter = max(offs, key=back)['nflId']
        # the punter carries it: he is the offensive man nearest the ball 1.5 s after the snap
        f = snap + 15
        b = next((x for x in fr.get(f, {}).values() if x['team'] == 'football'), None)
        mates = [x for x in fr.get(f, {}).values() if x['team'] == off]
        if b is None or not mates:
            continue
        car = min(mates, key=lambda x: math.hypot(float(x['x']) - float(b['x']), float(x['y']) - float(b['y'])))
        if car['nflId'] != punter:
            continue
        los = float(ball0['x'])
        fwd = 1.0 if right else -1.0
        depth = (los - float(fr[snap][punter]['x'])) * fwd
        go = None
        for g in sorted(x for x in fr if x >= snap):
            m = fr[g].get(punter)
            if m is None:
                continue
            d = math.radians(float(m['dir']) if m['dir'] not in ('', 'NA') else 0.0)
            vx = float(m['s']) * math.sin(d)
            if vx * fwd > 3.0:
                go = g
                break
        if go is None:
            continue
        m = fr[go][punter]
        foes = [x for x in fr[go].values() if x['team'] not in (off, 'football')]
        ds = [math.hypot(float(x['x']) - float(m['x']), float(x['y']) - float(m['y'])) for x in foes]
        rows.append({'depth': depth, 'go': (go - snap) / 10.0, 'near': min(ds) if ds else None,
                     'n5': sum(1 for x in ds if x < 5), 'n10': sum(1 for x in ds if x < 10),
                     'gain': float(p['playResult'] or 0), 'ytg': float(p['yardsToGo'] or 0)})
    report('NFL', rows)
    for r in rows:
        print('    %+5.1f yd on %d to go%s' % (r['gain'], r['ytg'], '  converted' if r['gain'] >= r['ytg'] else ''))
    print('  converted %d of %d' % (sum(1 for r in rows if r['gain'] >= r['ytg']), len(rows)))


def sim(n=150):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import punt as PU
    import field_state as FS
    rec = {}
    orig = FS.FieldState.step

    def step(self, *a, **k):
        r = orig(self, *a, **k)
        rec.setdefault('t0', self.clock - FS.STEP_SECONDS)
        p = self.get('p')
        if p is None:
            return r
        if 'depth' not in rec:
            rec['depth'] = self.los - p.x
        if 'go' not in rec and p.vxs > 3.0:
            ds = [math.hypot(d.x - p.x, d.y - p.y) for d in self.side(FS.DEFENSE)]
            rec.update(go=self.clock - rec['t0'], near=min(ds), n5=sum(1 for x in ds if x < 5),
                       n10=sum(1 for x in ds if x < 10))
        return r

    FS.FieldState.step = step
    rows = []
    for i in range(n):
        rec.clear()
        rng = random.Random(5500000 + i)
        kicking, receiving, los, hashY = PU.harnessPunt(rng)
        out = PU.resolveFake(kicking, receiving, rng, 'punter run', los=30.0 + 35.0 * rng.random(), ytg=4.0, hashY=hashY)
        if 'go' in rec:
            rows.append(dict(depth=rec['depth'], go=rec['go'], near=rec['near'], n5=rec['n5'], n10=rec['n10'],
                             gain=float(out.get('gain') or 0.0)))
    FS.FieldState.step = orig
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 150)
    else:
        nfl()
