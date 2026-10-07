"""When the return team sees a fake punt -- NFL (Big Data Bowl 2022, 2018-20, licensed, local reference only) against the
sim, measured the same way.

A fake is a punt whose result is `Non-Special Teams Result`. Its BALL CARRIER is whoever has the ball after it (the
offensive player nearest the ball 0.8 s after the snap on a run; on a pass, the targeted man -- the offensive player
nearest the ball where it arrives). Each return-team player within 15 yards of him at the snap COMMITS to him at the
first moment his speed toward the carrier is over 2 yd/s and stays there for 0.3 s; reported in seconds after the snap,
by kind (run / pass), with the share who never commit.
Usage: python tools/nfl_reference/bdb_fake.py nfl | sim [N]   (run from the repo root)"""
import collections, csv, glob, math, os, random, re, sys

D = '/Users/andrew/Projects/floosball/data/datasets/nfl-big-data-bowl-2022'
COMMIT = 2.0
HOLD = 3                          # frames (0.1 s each) the closing speed must hold


def q(v, ps=(25, 50, 75)):
    v = sorted(x for x in v if x is not None)
    if not v:
        return '-'
    return ' '.join('p%d %.2f' % (p, v[min(len(v) - 1, int(len(v) * p / 100))]) for p in ps)


def commitTime(track, carrier, frames, dt):
    """Seconds after the first frame when this man first closes on the carrier at COMMIT for HOLD frames, or None."""
    run = 0
    for i, f in enumerate(frames):
        m, c = track.get(f), carrier.get(f)
        if m is None or c is None:
            run = 0
            continue
        dx, dy = c[0] - m[0], c[1] - m[1]
        d = math.hypot(dx, dy) or 1e-6
        closing = (m[2] * dx + m[3] * dy) / d
        run = run + 1 if closing >= COMMIT else 0
        if run >= HOLD:
            return (i - HOLD + 1) * dt
    return None


def report(name, rows):
    print('== %s: %d defenders on %d fakes' % (name, len(rows), len({r['play'] for r in rows})))
    for kind in ('run', 'pass'):
        g = [r for r in rows if r['kind'] == kind]
        if not g:
            continue
        print('  %-5s %4d | commit to the carrier at %s s after the snap | never %d%%' % (
            kind, len(g), q([r['t'] for r in g]), 100 * sum(1 for r in g if r['t'] is None) // len(g)))
        near = [r for r in g if r['gap0'] < 8.0]
        if near:
            print('        within 8 yd at the snap %4d | %s s | never %d%%' % (
                len(near), q([r['t'] for r in near]), 100 * sum(1 for r in near if r['t'] is None) // len(near)))


def nfl():
    plays = {(r['gameId'], r['playId']): r for r in csv.DictReader(open(os.path.join(D, 'plays.csv')))
             if r['specialTeamsPlayType'] == 'Punt' and r['specialTeamsResult'] == 'Non-Special Teams Result'}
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
        desc = p['playDescription']
        kind = 'pass' if ' pass ' in desc else 'run'
        home = games[k[0]]['homeTeamAbbr']
        off = 'home' if p['possessionTeam'] == home else 'away'
        fr = collections.defaultdict(dict)
        for r in buf:
            fr[int(r['frameId'])][r['nflId'] or 'football'] = r
        snap = next((int(r['frameId']) for r in buf if r['event'] == 'ball_snap'), None)
        if snap is None:
            continue
        fids = sorted(f for f in fr if f >= snap)
        ball = lambda f: next((x for x in fr[f].values() if x['team'] == 'football'), None)
        if kind == 'run':
            f8 = snap + 8
            b = ball(f8) if f8 in fr else None
            if b is None:
                continue
            mates = [x for x in fr[f8].values() if x['team'] == off]
            car = min(mates, key=lambda x: math.hypot(float(x['x']) - float(b['x']), float(x['y']) - float(b['y'])))['nflId']
        else:
            arr = next((int(r['frameId']) for r in buf if r['event'] in ('pass_arrived', 'pass_outcome_caught',
                                                                        'pass_outcome_incomplete')), None)
            if arr is None:
                continue
            b = ball(arr)
            mates = [x for x in fr[arr].values() if x['team'] == off]
            if b is None or not mates:
                continue
            car = min(mates, key=lambda x: math.hypot(float(x['x']) - float(b['x']), float(x['y']) - float(b['y'])))['nflId']

        def track(nid):
            out = {}
            for f in fids:
                x = fr[f].get(nid)
                if x is not None:
                    s, d = float(x['s']), math.radians(float(x['dir']) if x['dir'] not in ('', 'NA') else 0.0)
                    out[f] = (float(x['x']), float(x['y']), s * math.sin(d), s * math.cos(d))
            return out
        ct = track(car)
        if snap not in ct:
            continue
        for nid, x in fr[snap].items():
            if x['team'] in (off, 'football'):
                continue
            gap0 = math.hypot(float(x['x']) - ct[snap][0], float(x['y']) - ct[snap][1])
            if gap0 > 15.0:
                continue
            rows.append({'play': k, 'kind': kind, 'gap0': gap0, 't': commitTime(track(nid), ct, fids, 0.1)})
    report('NFL', rows)


def sim(n=200):
    sys.path.insert(0, os.getcwd())
    import logging; logging.disable(logging.CRITICAL)
    import punt as PU
    import field_state as FS
    rows = []
    orig = FS.FieldState.step
    rec = {}

    def step(self, *a, **k):
        r = orig(self, *a, **k)
        t0 = rec.setdefault('t0', self.clock)
        f = int(round((self.clock - t0) / 0.1))
        if abs((self.clock - t0) - f * 0.1) < 0.026 and f not in rec['frames']:
            rec['frames'][f] = True
            for m in self.actors.values():
                rec['tracks'].setdefault(m.slot, {})[f] = (m.x, m.y, m.vxs, m.vys)
                rec['side'][m.slot] = m.side
            c = self.ballCarrier or (self.ball.to if self.ball is not None else None)
            if c:
                rec['carrier'] = c
        return r

    FS.FieldState.step = step
    # the kicking team is the offense in a fake's frame, so the return team is the defense
    for kind, ytg, pk in (('snap', 3.0, 'run'), ('punter run', 4.0, 'run'), ('pass', 5.0, 'pass')):
        for i in range(n):
            rec.clear()
            rec.update(frames={}, tracks={}, side={})
            rng = random.Random(5500000 + i)
            kicking, receiving, los, hashY = PU.harnessPunt(rng)
            PU.resolveFake(kicking, receiving, rng, kind, los=30.0 + 35.0 * rng.random(), ytg=ytg, hashY=hashY)
            frames = sorted(rec['frames'])
            car = rec.get('carrier')
            if not frames or car not in rec['tracks']:
                continue
            ct = rec['tracks'][car]
            f0 = frames[0]
            for slot, tr in rec['tracks'].items():
                if rec['side'].get(slot) != FS.DEFENSE or f0 not in tr or f0 not in ct:
                    continue
                gap0 = math.hypot(tr[f0][0] - ct[f0][0], tr[f0][1] - ct[f0][1])
                if gap0 > 15.0:
                    continue
                rows.append({'play': (kind, i), 'kind': pk, 'gap0': gap0, 't': commitTime(tr, ct, frames, 0.1)})
    FS.FieldState.step = orig
    report('sim', rows)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['sim']:
        sim(int(a[1]) if len(a) > 1 else 200)
    else:
        nfl()
