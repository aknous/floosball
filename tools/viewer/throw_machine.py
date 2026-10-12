"""The throwing machine (owner, 2026-10-12: *"once we get to throwing, it needs to be a similar setup, the QB throws to
stationary targets, and then moving targets. catches arent the metric here, just how accurate they are at hitting the
target"*). The catch is taken out: the ball is read where it comes down and nobody plays it.

The throw is the engine's own (`initiative._resolveThrow`: the lead, the flight, the error, the carry, the placement),
released at a moment the drill sets so the passer's DECISION is not in it -- that is the QB replay's job.

STAGE 1, STANDING TARGETS (`standTarget`): a man stands at a spot the drill sets -- STAND_DEPTHS downfield of the line,
STAND_WIDTHS across -- and the passer, set at his drop, throws at him. Where it comes down against him: along the throw
(+ long), across it (wide), and the ball's height as it reaches him.
STAGE 2, MOVING TARGETS (`routeTarget`): a receiver runs a route and the ball goes at a set moment (ROUTE_RELEASES);
he does NOT look for it (his eyes never find the ball), so nothing he does closes the miss -- the measure is the lead
and the execution alone: where it came down against where he actually was at that moment, along his run (+ ahead) and
across it.

Every man is league-average (`pass_drills.RATING`) unless a sweep sets the passer's accuracy / arm.
Usage:
    python tools/viewer/throw_machine.py stand [--reps N] [--qb accuracy=60,armStrength=80]
    python tools/viewer/throw_machine.py routes [--reps N] [--qb ...]"""
import collections, json, logging, math, os, random, sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
import pass_drills as P

DROP = 7.0
STAND_DEPTHS = (5.0, 10.0, 15.0, 20.0, 30.0, 40.0)
STAND_WIDTHS = (-15.0, 0.0, 15.0)
ROUTES = ('slant', 'dig', 'quickOut', 'curl', 'post', 'go')
ROUTE_RELEASES = (1.0, 1.6, 2.2, 2.8)
QB_KEYS = ('armStrength', 'accuracy', 'vision', 'instinct', 'poise', 'discipline', 'focus', 'creativity', 'xFactor')


def _field(seed, qbAttrs):
    import field_state as FS
    rng = random.Random(seed)
    f = FS.FieldState(lineOfScrimmage=P.LOS, rng=rng, hashY=0.0)
    base = {k: P.RATING for k in P.ATTRS}
    f.addActor('qb', FS.OFFENSE, P.LOS - P.QB_DEPTH, 0.0, dict(base, **(qbAttrs or {})), speed=P.RATING)
    qb = f.get('qb')
    for k in QB_KEYS:
        setattr(qb, k, float((qbAttrs or {}).get(k, P.RATING)))
    qb.reaction = FS.reactionOf(float(qb.instinct))
    qb.objective = FS.Passer(depth=DROP)
    f.ballCarrier = 'qb'
    return FS, rng, f, base


def _state(I, rng, f, rec, route):
    qb = f.get('qb')
    qbDict = {k: float(getattr(qb, k, P.RATING)) for k in QB_KEYS + ('speed', 'agility', 'power')}
    st = I.PlayState.__new__(I.PlayState)
    receiver = dict(route=route, slot=rec, jamRoundsLost=0, cushionPenalty=0.0, jamResolved=False)
    st.__dict__.update(dict(rng=rng, concept={'receivers': {rec: {'route': route}}, 'order': [rec], 'patience': 1},
                            depth=DROP, round=0, ballOut=None, outcome=None, target=None, openness=None,
                            sackedBy=None, coverageCall='man', zoneCall=False, carrierMoves=[], pressured=False,
                            pressuredNow=False, forced=False, looks={}, yac=None, sepAtCatch=None, airYards=None,
                            tackleSeconds=None, flight=None, ballFlight=None, throwQuality=None, overthrown=False,
                            contested=None, tackledBy=None, interceptedBy=None, pursuitSlots=[], pressures=0,
                            busyUntil=0.0, now=0.0, receivers=[receiver], qb=qbDict, defenders={}, los=P.LOS, field=f,
                            blitzers=[], varied=None))
    return st, receiver


def _throw(f, st, receiver, rng, release, rec):
    """Step to `release`, throw with the engine's own throw, and read the ball as it comes down -- nobody plays it."""
    import field_state as FS
    import initiative as I
    got = {}
    origResolve, origCarry, origSeen = FS.resolveArrival, I.carryUntilDown, FS.RunRoute.eyesOnBall

    def arrival(field, rr):
        b, r, q = field.ball, field.get(rec), field.get('qb')
        got.update(at=tuple(b.at), z=float(b.z), origin=tuple(b.origin), r=(r.x, r.y), rv=(r.vxs, r.vys),
                   flight=b.total, clock=field.clock)
        # the ball's height as it passes him: the moment its run along the throw reaches his, on its own arc (past its
        # landing spot it keeps falling; below the grass it hit the ground short of him)
        ox, oy = b.origin
        fx, fy = b.at[0] - ox, b.at[1] - oy
        fn = max(1e-6, (fx * fx + fy * fy) ** 0.5)
        frac = ((r.x - ox) * fx + (r.y - oy) * fy) / (fn * fn)
        t = max(0.0, frac) * b.total
        got['zAtHim'] = b.z0 + b._vz0() * t - 0.5 * FS.GRAVITY_YPSS * t * t
        return ('incomplete', None, 99.0, 99.0)

    FS.resolveArrival, I.carryUntilDown = arrival, (lambda *a, **k: {'yards': 0.0, 'seconds': 0.0})
    FS.RunRoute.eyesOnBall = lambda self, a, field: False          # he never looks for it
    try:
        while f.clock + 1e-9 < release:
            f.step()
        st.now = f.clock
        I._resolveThrow(st, receiver, 96.0, rng)
    finally:
        FS.resolveArrival, I.carryUntilDown, FS.RunRoute.eyesOnBall = origResolve, origCarry, origSeen
    return got


def _miss(got, heading=None):
    """The ball against the target: along / across the throw, and (if he was moving) along / across his run."""
    if not got:
        return {}
    (bx, by), (ox, oy), (rx, ry) = got['at'], got['origin'], got['r']
    fx, fy = bx - ox, by - oy
    fn = max(1e-6, math.hypot(fx, fy))
    fx, fy = fx / fn, fy / fn
    dx, dy = bx - rx, by - ry
    out = dict(dist=round(fn, 2), miss=round(math.hypot(dx, dy), 2), long=round(dx * fx + dy * fy, 2),
               wide=round(-dx * fy + dy * fx, 2), z=round(got['z'], 2), flight=round(got['flight'], 2),
               zAtHim=round(got['zAtHim'], 2))
    if heading is not None:
        hx, hy = heading
        out.update(ahead=round(dx * hx + dy * hy, 2), across=round(-dx * hy + dy * hx, 2))
    return out


def standTarget(depth, width, seed, qbAttrs=None):
    import field_state as FS
    import initiative as I
    FS_, rng, f, base = _field(seed, qbAttrs)
    f.addActor('wr1', FS.OFFENSE, P.LOS + depth, width, dict(base), speed=P.RATING)
    tgt = f.get('wr1')
    tgt.objective = FS.Objective()                    # he stands there
    st, receiver = _state(I, rng, f, 'wr1', 'hitch')
    got = _throw(f, st, receiver, rng, 1.6, 'wr1')    # set at the top of his drop
    return dict(stage='stand', depth=depth, width=width, **_miss(got))


def routeTarget(route, release, seed, qbAttrs=None):
    import field_state as FS
    import initiative as I
    FS_, rng, f, base = _field(seed, qbAttrs)
    f.addActor('wr1', FS.OFFENSE, P.LOS - 0.5, P.WIDE_Y, dict(base), speed=P.RATING)
    wr = f.get('wr1')
    wr.objective = FS.RunRoute(route=route, stemY=P.WIDE_Y)
    st, receiver = _state(I, rng, f, 'wr1', route)
    got = _throw(f, st, receiver, rng, release, 'wr1')
    if not got:
        return None
    vx, vy = got['rv']
    sp = math.hypot(vx, vy)
    heading = (vx / sp, vy / sp) if sp > 1.0 else None
    return dict(stage='routes', route=route, release=release, speed=round(sp, 1), **_miss(got, heading))


def _job(args):
    logging.disable(logging.CRITICAL)
    kind = args[0]
    try:
        return standTarget(*args[1:]) if kind == 'stand' else routeTarget(*args[1:])
    except Exception as e:
        return {'stage': kind, 'error': repr(e)[:160]}


def q(xs, p):
    xs = sorted(xs)
    return xs[int(p * (len(xs) - 1))] if xs else float('nan')


def standSummary(rows, label):
    print('THROWING MACHINE, standing targets: %s (%d throws; the passer set at %.0f yd, the target standing)' % (label, len(rows), DROP))
    print('  %-14s %5s | %-22s | %-22s | %-15s | %s' % ('target', 'dist', 'miss p50 / p90 (yd)', 'wide p50 / p90 (yd)',
                                                       'long p10 / p90', 'height at him p10/50/90 (yd)'))
    for d in STAND_DEPTHS:
        for w in STAND_WIDTHS:
            g = [r for r in rows if r['depth'] == d and r['width'] == w and 'miss' in r]
            if not g:
                continue
            print('  %4.0f deep %+4.0f  %5.1f | %5.2f / %5.2f          | %5.2f / %5.2f          | %+5.2f / %+5.2f | %4.2f %4.2f %4.2f'
                  % (d, w, q([r['dist'] for r in g], 0.5), q([r['miss'] for r in g], 0.5), q([r['miss'] for r in g], 0.9),
                     q([abs(r['wide']) for r in g], 0.5), q([abs(r['wide']) for r in g], 0.9),
                     q([r['long'] for r in g], 0.1), q([r['long'] for r in g], 0.9),
                     q([r['z'] for r in g], 0.1), q([r['z'] for r in g], 0.5), q([r['z'] for r in g], 0.9)))
    print('  height of the ball as it passes him (yd; chest 1.2, top of his standing reach ~2.55, knee 0.55), by throw '
          'distance: p10 / p50 / p90 | over his reach (>2.55) / at his feet (<0.55) / hits the grass short of him')
    for lo, hi in ((10, 20), (20, 30), (30, 45), (45, 70)):
        g = [r for r in rows if 'zAtHim' in r and lo <= r['dist'] < hi]
        if g:
            z = [r['zAtHim'] for r in g]
            print('    %2d-%2d yd: %5.2f / %5.2f / %5.2f | %3.0f%% / %3.0f%% / %3.0f%%' % (
                lo, hi, q(z, 0.1), q(z, 0.5), q(z, 0.9), 100.0 * sum(v > 2.55 for v in z) / len(z),
                100.0 * sum(0.0 <= v < 0.55 for v in z) / len(z), 100.0 * sum(v < 0.0 for v in z) / len(z)))
    print('  by throw distance, all targets: wide as an angle p50 / p90 (deg): ' + '  '.join(
        '%d-%d yd %.2f / %.2f' % (lo, hi, q([math.degrees(math.atan2(abs(r['wide']), r['dist'])) for r in rows
                                             if 'miss' in r and lo <= r['dist'] < hi], 0.5),
                                   q([math.degrees(math.atan2(abs(r['wide']), r['dist'])) for r in rows
                                      if 'miss' in r and lo <= r['dist'] < hi], 0.9))
        for lo, hi in ((10, 20), (20, 30), (30, 45), (45, 70))))


def routeSummary(rows, label):
    print('THROWING MACHINE, moving targets: %s (%d throws; he never looks for the ball)' % (label, len(rows)))
    print('  %-9s %4s %5s %5s | %-20s | %-20s | %-20s | %s' % ('route', 'rel', 'dist', 'mph', 'miss p50 / p90',
                                                              'ahead p10/50/90', 'across |p50| / p90', 'height p50'))
    for rt in ROUTES:
        for t in ROUTE_RELEASES:
            g = [r for r in rows if r['route'] == rt and r['release'] == t and 'ahead' in r]
            if len(g) < 5:
                continue
            print('  %-9s %4.1f %5.1f %5.1f | %5.2f / %5.2f        | %+5.2f %+5.2f %+5.2f   | %5.2f / %5.2f        | %4.2f'
                  % (rt, t, q([r['dist'] for r in g], 0.5), q([r['speed'] for r in g], 0.5),
                     q([r['miss'] for r in g], 0.5), q([r['miss'] for r in g], 0.9),
                     q([r['ahead'] for r in g], 0.1), q([r['ahead'] for r in g], 0.5), q([r['ahead'] for r in g], 0.9),
                     q([abs(r['across']) for r in g], 0.5), q([abs(r['across']) for r in g], 0.9),
                     q([r['z'] for r in g], 0.5)))


def _qbFrom(argv):
    if '--qb' not in argv:
        return {}
    return {k: float(v) for k, v in (kv.split('=') for kv in argv[argv.index('--qb') + 1].split(','))}


if __name__ == '__main__':
    reps = int(sys.argv[sys.argv.index('--reps') + 1]) if '--reps' in sys.argv else 40
    qbAttrs = _qbFrom(sys.argv)
    stage = sys.argv[1] if len(sys.argv) > 1 else 'stand'
    label = ', '.join('%s %.0f' % kv for kv in qbAttrs.items()) or 'passer rated %.0f' % P.RATING
    if stage == 'stand':
        jobs = [('stand', d, w, 11000 * k + 31 * i + j, qbAttrs) for i, d in enumerate(STAND_DEPTHS)
                for j, w in enumerate(STAND_WIDTHS) for k in range(reps)]
    else:
        jobs = [('routes', rt, t, 13000 * k + 37 * i + j, qbAttrs) for i, rt in enumerate(ROUTES)
                for j, t in enumerate(ROUTE_RELEASES) for k in range(reps)]
    with Pool(3) as p:
        rows = [r for r in p.map(_job, jobs, chunksize=8) if r is not None]
    errs = [r for r in rows if 'error' in r]
    if errs:
        print('errors: %d, e.g. %s' % (len(errs), errs[0]['error']))
    rows = [r for r in rows if 'error' not in r]
    (standSummary if stage == 'stand' else routeSummary)(rows, label)
    if '--json' in sys.argv:
        with open(sys.argv[sys.argv.index('--json') + 1], 'w') as fh:
            for r in rows:
                fh.write(json.dumps(r) + '\n')
