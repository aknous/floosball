"""Passing drills, the basics first (owner, 2026-10-11: *"start with the basics, just route running for receivers,
passing, and catching, no defenders yet. we can put some artificial obstacles that the receivers have to get around or
the QB has to avoid with their pass"*).

PITCH AND CATCH: a quarterback in the gun and one receiver, nobody else on the field. The receiver runs a route from the
engine's tree (`routes.ROUTE_TREE`, his `RunRoute` job), the engine's own passer reads him, times the throw and lets it
go (`initiative.resolve`, the live loop), and the ball flight and the catch are the game's (`field_state`). With no
defender every window is wide open, so what this measures is the throw and the catch themselves: how often the ball is
caught, and when it is not, why -- off target (out of his reach), dropped (in his reach, not held), feet out -- plus
when it comes out, how long it flies and where it is caught. The NFL's wide-open throws (the engine's own window
measure 75+ on the QB decision replay) complete 93% short and 81% intermediate.

Every man is league-average (`RATING`) unless a drill sweeps one. Usage:
    python tools/viewer/pass_drills.py [--reps N]       per-route table
The Drill Room shows one rep of each route (`pitchConfigs`, `pitchDrill`, `drills.allDrills`)."""
import json, logging, math, os, random, sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

RATING = 80.0
LOS = 30.0                      # the line, own 30: room for every route and nothing near a goal line
QB_DEPTH = 5.0                  # in the gun
WIDE_Y = 12.0                   # split of a wide receiver from the ball (yd); the slot is SLOT_Y
SLOT_Y = 5.0
DROP_DEPTH = {'short': 6.0, 'medium': 7.0, 'long': 8.0, 'deep': 9.0}   # the playbook's gun drops, by route tier
SKIP_ROUTES = ('screen', 'nowScreen', 'rbScreen')     # a screen is a different play: blockers out in front
ATTRS = ('agility', 'power', 'tackling', 'reach', 'vision', 'instinct', 'discipline', 'creativity', 'xFactor', 'hands',
         'ballSkills', 'poise', 'focus', 'speed')


def pitchConfigs():
    import routes as R
    return [(name, align) for name in R.ROUTE_TREE if name not in SKIP_ROUTES for align in ('wide', 'slot')]


def pitchRep(route, align, seed, mark=None, attrs=None, qbAttrs=None):
    """One throw to one receiver on air. Returns what happened, read off the engine's own outcome."""
    import field_state as FS
    import initiative as I
    import routes as R
    rng = random.Random(seed)
    f = FS.FieldState(lineOfScrimmage=LOS, rng=rng, hashY=0.0)
    base = {k: RATING for k in ATTRS}
    rec = 'wr1'
    y = WIDE_Y if align == 'wide' else SLOT_Y
    f.addActor('qb', FS.OFFENSE, LOS - QB_DEPTH, 0.0, dict(base, **(qbAttrs or {})), speed=RATING)
    f.addActor(rec, FS.OFFENSE, LOS - 0.5, y, dict(base, **(attrs or {})), speed=RATING)
    qb, wr = f.get('qb'), f.get(rec)
    for k in ('armStrength', 'accuracy', 'vision', 'instinct', 'poise', 'discipline', 'focus', 'creativity', 'xFactor'):
        setattr(qb, k, float((qbAttrs or {}).get(k, RATING)))
    qb.reaction = FS.reactionOf(float(qb.instinct))
    tier = R.ROUTE_TREE[route]['tier']
    qb.objective = FS.Passer(depth=DROP_DEPTH.get(tier, 7.0))
    wr.objective = FS.RunRoute(route=route, stemY=y)
    f.ballCarrier = 'qb'
    concept = {'receivers': {rec: {'route': route}}, 'order': [rec], 'patience': 1}
    qbDict = {k: float(getattr(qb, k, RATING)) for k in ('armStrength', 'accuracy', 'vision', 'instinct', 'poise',
                                                         'discipline', 'focus', 'creativity', 'xFactor', 'speed',
                                                         'agility', 'power')}
    st = I.PlayState.__new__(I.PlayState)
    st.__dict__.update(dict(rng=rng, concept=concept, depth=qb.objective.depth, round=0, ballOut=None, outcome=None,
                            target=None, openness=None, sackedBy=None, coverageCall='man', zoneCall=False,
                            carrierMoves=[], pressured=False, pressuredNow=False, forced=False, looks={}, yac=None,
                            sepAtCatch=None, airYards=None, tackleSeconds=None, flight=None, ballFlight=None,
                            throwQuality=None, overthrown=False, contested=None, tackledBy=None, interceptedBy=None,
                            pursuitSlots=[], pressures=0, busyUntil=0.0, now=0.0,
                            receivers=[dict(route=route, slot=rec, jamRoundsLost=0, cushionPenalty=0.0,
                                            jamResolved=False)],
                            qb=qbDict, defenders={}, los=LOS, field=f, blitzers=[], varied=None))
    got = {}
    saved = (I.PlayState, I._pocketContest, I.carryUntilDown, FS._resolveArrival, FS.BallInAir.__init__)
    origArrival, origBall = FS._resolveArrival, FS.BallInAir.__init__

    def arrival(field, rr):
        out = origArrival(field, rr)
        b = field.ball
        got['arrival'] = dict(kind=out[0], dR=round(out[2], 2) if out[2] is not None else None, at=round(field.clock, 2),
                              z=round(float(getattr(b, 'z', 0.0)), 2) if b is not None else None)
        r = field.get(rec)
        if b is not None and r is not None:
            got['arrival'].update(ballX=round(b.at[0], 2), ballY=round(b.at[1], 2), rx=round(r.x, 2), ry=round(r.y, 2))
        return out

    def ball(self, *a, **k):
        origBall(self, *a, **k)
        got.setdefault('release', round(f.clock, 2))
        got.setdefault('aimedAt', (round(self.at[0], 2), round(self.at[1], 2)))
        q = f.get('qb')
        got.setdefault('qbAt', (round(q.x, 2), round(q.y, 2)))

    I.PlayState = lambda *a, **k: st
    I._pocketContest = lambda *a, **k: None
    I.carryUntilDown = lambda *a, **k: {'yards': 0.0, 'seconds': 0.0}
    FS._resolveArrival, FS.BallInAir.__init__ = arrival, ball
    was = FS.BALANCE_ENABLED
    try:
        out = I.resolve({'qb': qbDict}, {}, concept, st.depth, rng=rng, maxSeconds=8.0)
    finally:
        I.PlayState, I._pocketContest, I.carryUntilDown, FS._resolveArrival, FS.BallInAir.__init__ = saved
        FS.BALANCE_ENABLED = was
    note = getattr(f, 'catchNote', None) or {}
    arr = got.get('arrival') or {}
    return {'drill': 'pitch', 'route': route, 'align': align, 'outcome': out['outcome'],
            'why': note.get('kind') if out['outcome'] != 'complete' else 'caught',
            'release': got.get('release'), 'arrive': arr.get('at'),
            'flight': round(arr['at'] - got['release'], 2) if arr.get('at') is not None and got.get('release') else None,
            'air': round(out['airYards'], 1) if out.get('airYards') is not None else
                   (round(got['aimedAt'][0] - LOS, 1) if got.get('aimedAt') else None),
            'missBy': arr.get('dR'), 'ballZ': arr.get('z'), 'overthrown': out.get('overthrown'),
            'throwQuality': out.get('throwQuality'), 'who': rec,
            # where it came down against where he was, along and across the throw (`bdb2026_throw_scatter.py`'s measure)
            **_scatter(got.get('qbAt'), arr)}


def _scatter(qbAt, arr):
    if not qbAt or arr.get('ballX') is None:
        return {}
    bx, by, rx, ry = arr['ballX'], arr['ballY'], arr['rx'], arr['ry']
    fx, fy = bx - qbAt[0], by - qbAt[1]
    fn = math.hypot(fx, fy)
    if fn < 1.0:
        return {}
    fx, fy = fx / fn, fy / fn
    dx, dy = bx - rx, by - ry
    return {'dist': round(fn, 2), 'miss': round(math.hypot(dx, dy), 2), 'long': round(dx * fx + dy * fy, 2),
            'wide': round(abs(-dx * fy + dy * fx), 2)}


# ── ACCURACY: the throw alone, at a distance the drill chooses ───────────────────────────────────────────────────────
# A receiver on a go route from wide, nobody else, and the ball released at a set moment (`ACCURACY_RELEASES`) rather
# than when the passer decides -- so the throws come out at 10 to 45+ yards and the scatter can be read against the
# NFL's at the same distance (`bdb2026_throw_scatter.py`: where the ball came down against the target at that moment,
# along and across the throw). The throw itself is the engine's (`initiative._resolveThrow`: the lead, the flight, the
# error, the catch). The QB is set at ACCURACY_DROP and does not move once he is.
ACCURACY_RELEASES = (0.8, 1.2, 1.6, 2.0, 2.4, 2.8, 3.2, 3.6)
ACCURACY_DROP = 7.0


def accuracyRep(release, seed, qbAttrs=None, attrs=None, route='go'):
    import field_state as FS
    import initiative as I
    rng = random.Random(seed)
    f = FS.FieldState(lineOfScrimmage=LOS, rng=rng, hashY=0.0)
    base = {k: RATING for k in ATTRS}
    rec = 'wr1'
    f.addActor('qb', FS.OFFENSE, LOS - QB_DEPTH, 0.0, dict(base, **(qbAttrs or {})), speed=RATING)
    f.addActor(rec, FS.OFFENSE, LOS - 0.5, WIDE_Y, dict(base, **(attrs or {})), speed=RATING)
    qb, wr = f.get('qb'), f.get(rec)
    for k in ('armStrength', 'accuracy', 'vision', 'instinct', 'poise', 'discipline', 'focus', 'creativity', 'xFactor'):
        setattr(qb, k, float((qbAttrs or {}).get(k, RATING)))
    qb.reaction = FS.reactionOf(float(qb.instinct))
    qb.objective = FS.Passer(depth=ACCURACY_DROP)
    wr.objective = FS.RunRoute(route=route, stemY=WIDE_Y)
    f.ballCarrier = 'qb'
    qbDict = {k: float(getattr(qb, k, RATING)) for k in ('armStrength', 'accuracy', 'vision', 'instinct', 'poise',
                                                         'discipline', 'focus', 'creativity', 'xFactor', 'speed',
                                                         'agility', 'power')}
    st = I.PlayState.__new__(I.PlayState)
    receiver = dict(route=route, slot=rec, jamRoundsLost=0, cushionPenalty=0.0, jamResolved=False)
    st.__dict__.update(dict(rng=rng, concept={'receivers': {rec: {'route': route}}, 'order': [rec], 'patience': 1},
                            depth=ACCURACY_DROP, round=0, ballOut=None, outcome=None, target=None, openness=None,
                            sackedBy=None, coverageCall='man', zoneCall=False, carrierMoves=[], pressured=False,
                            pressuredNow=False, forced=False, looks={}, yac=None, sepAtCatch=None, airYards=None,
                            tackleSeconds=None, flight=None, ballFlight=None, throwQuality=None, overthrown=False,
                            contested=None, tackledBy=None, interceptedBy=None, pursuitSlots=[], pressures=0,
                            busyUntil=0.0, now=0.0, receivers=[receiver], qb=qbDict, defenders={}, los=LOS, field=f,
                            blitzers=[], varied=None))
    got = {}
    origArrival, origBall, origCarry = FS._resolveArrival, FS.BallInAir.__init__, I.carryUntilDown

    def arrival(field, rr):
        out = origArrival(field, rr)
        b, r = field.ball, field.get(rec)
        got['arrival'] = dict(kind=out[0], at=round(field.clock, 2), ballX=b.at[0], ballY=b.at[1], rx=r.x, ry=r.y,
                              z=float(getattr(b, 'z', 0.0)))
        return out

    def ball(self, *a, **k):
        origBall(self, *a, **k)
        q = f.get('qb')
        got.setdefault('qbAt', (q.x, q.y))
        got.setdefault('release', round(f.clock, 2))

    FS._resolveArrival, FS.BallInAir.__init__ = arrival, ball
    I.carryUntilDown = lambda *a, **k: {'yards': 0.0, 'seconds': 0.0}
    try:
        while f.clock + 1e-9 < release:
            f.step()
        st.now = f.clock
        out = I._resolveThrow(st, receiver, 96.0, rng)
    finally:
        FS._resolveArrival, FS.BallInAir.__init__, I.carryUntilDown = origArrival, origBall, origCarry
    arr = got.get('arrival') or {}
    return dict({'drill': 'accuracy', 'route': route, 'releaseAt': release, 'outcome': out['outcome'],
                 'why': (getattr(f, 'catchNote', None) or {}).get('kind') if out['outcome'] != 'complete' else 'caught',
                 'flight': round(arr['at'] - got['release'], 2) if arr.get('at') is not None and got.get('release') else None,
                 'ballZ': round(arr['z'], 2) if arr.get('z') is not None else None},
                **_scatter(got.get('qbAt'), {k: arr.get(k) for k in ('ballX', 'ballY', 'rx', 'ry')}))


def _accRep(args):
    logging.disable(logging.CRITICAL)
    release, seed = args
    try:
        return accuracyRep(release, seed)
    except Exception as e:
        return {'outcome': 'error', 'why': repr(e)[:160], 'releaseAt': release}


def _rep(args):
    logging.disable(logging.CRITICAL)
    route, align, seed = args
    try:
        return pitchRep(route, align, seed)
    except Exception as e:                               # a rep that cannot be thrown is a finding, not a crash
        return {'route': route, 'align': align, 'outcome': 'error', 'why': repr(e)[:120]}


def summary(rows):
    import collections, statistics as st
    print('PITCH AND CATCH on air: QB in the gun, one receiver, no defenders, everyone rated %.0f (%d throws)'
          % (RATING, len(rows)))
    allOut = collections.Counter(r['outcome'] for r in rows)
    print('  all routes: ' + ', '.join('%s %.0f%%' % (k, 100.0 * v / len(rows)) for k, v in allOut.most_common()))
    why = collections.Counter(r['why'] for r in rows if r['outcome'] != 'complete')
    print('  not caught, why: ' + ', '.join('%s %d' % (k, v) for k, v in why.most_common()))
    print('  %-12s %-5s %4s %5s | %-26s | %5s %5s %5s %5s' % ('route', 'align', 'n', 'caught', 'not caught: why',
                                                             'rel s', 'fly s', 'air', 'miss'))
    for (route, align), g in sorted(collections.defaultdict(list, {k: [r for r in rows if (r['route'], r['align']) == k]
                                                                   for k in {(r['route'], r['align']) for r in rows}}).items()):
        c = sum(r['outcome'] == 'complete' for r in g)
        w = collections.Counter(r['why'] for r in g if r['outcome'] != 'complete')
        med = lambda key: st.median([r[key] for r in g if r.get(key) is not None]) if any(r.get(key) is not None for r in g) else float('nan')
        print('  %-12s %-5s %4d %5.0f%% | %-26s | %5.2f %5.2f %5.1f %5.2f' % (
            route, align, len(g), 100.0 * c / len(g), ', '.join('%s %d' % kv for kv in w.most_common(3)),
            med('release'), med('flight'), med('air'), med('missBy')))


if __name__ == '__main__':
    reps = int(sys.argv[sys.argv.index('--reps') + 1]) if '--reps' in sys.argv else 30
    if '--accuracy' in sys.argv:
        jobs = [(t, 7000 * k + i) for i, t in enumerate(ACCURACY_RELEASES) for k in range(reps)]
        with Pool(3) as p:
            rows = p.map(_accRep, jobs, chunksize=8)
        errs = [r for r in rows if r['outcome'] == 'error']
        if errs:
            print('errors:', len(errs), errs[0]['why'])
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'nfl_reference'))
        import bdb2026_throw_scatter as T
        good = [dict(r, res='C' if r['outcome'] == 'complete' else 'I', sep=99.0) for r in rows if r.get('dist')]
        T.report(good, 'ACCURACY drill (go route, set releases, no defenders)')
        if '--json' in sys.argv:
            with open(sys.argv[sys.argv.index('--json') + 1], 'w') as fh:
                for r in rows:
                    fh.write(json.dumps(r) + '\n')
        sys.exit(0)
    jobs = [(route, align, 1000 * k + i) for i, (route, align) in enumerate(pitchConfigs()) for k in range(reps)]
    with Pool(3) as p:
        rows = p.map(_rep, jobs, chunksize=8)
    summary(rows)
    if '--json' in sys.argv:
        with open(sys.argv[sys.argv.index('--json') + 1], 'w') as fh:
            for r in rows:
                fh.write(json.dumps(r) + '\n')
