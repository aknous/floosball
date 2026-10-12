"""The catch machine (owner, 2026-10-11: *"we need to make sure receivers catch balls correctly separately from making
sure QBs are able to throw balls"*). No passer decision and no throwing error: a machine puts the ball exactly where the
drill says, so the only thing being measured is the catch.

STAGE 1, STANDING (`standRep`): the receiver stands still, square to the machine, and balls arrive on a ring around his
chest in the plane he faces -- every angle (right, up-right, up, ... down-right) out to RING_RADII yards -- from a
machine MACHINE_YARDS away. What decides it is the engine's own arrival (`field_state.resolveArrival`): his reach, his
step, his jump, his dive, his hands. Read against the BODY a combine wide receiver has (`bodyReach`): the reach of a
straight arm from either shoulder, with a step to the side, a jump up, a crouch down.

STAGE 2, ROUTES (`routeRep`): the receiver runs a route and the engine's passer decides when to throw; the machine then
replaces the throw -- the ball goes to where his route takes him (`initiative._projectedCatch`, the passer's own perfect
lead), offset along his run (behind / ahead, which on a vertical route is under / over thrown), across it (wide), or in
height (over his head, at his feet). He tracks it and adjusts as he would in a game. Read by where the ball ARRIVED
against him, after his adjustment -- the same measure the NFL can give (`bdb_ball_arrival.py`, `bdb2026_throw_scatter.py`).

Every man is league-average (`pass_drills.RATING`) unless a sweep sets one.
Usage:
    python tools/viewer/catch_machine.py stand [--reps N] [--attr reach=60]
    python tools/viewer/catch_machine.py routes [--reps N]"""
import collections, json, logging, math, os, random, sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
import pass_drills as P

MACHINE_YARDS = 12.0
CHEST_Z = 1.2                    # the engine's ball on the numbers (`THROW_Z_CHEST`)
RING_ANGLES = (0, 45, 90, 135, 180, 225, 270, 315)       # 0 = to his right, 90 = straight up, in the plane he faces
RING_NAMES = {0: 'right', 45: 'up-right', 90: 'up', 135: 'up-left', 180: 'left', 225: 'down-left', 270: 'down',
              315: 'down-right'}
RING_RADII = (0.0, 0.5, 1.0, 1.5, 2.0, 2.5)

# ── the body a combine wide receiver has (combine_official_splits.csv, wide receivers, p50) ────────────────────────────
# height 73.0 in, arm length (shoulder to fingertip) 32.0 in, wingspan 76.75 in -> shoulder half-width 38.4 - 32.0 =
# 6.4 in; vertical jump 35.5 in. Shoulder height 0.818 x stature (the standard segment ratio). A step to the side is
# taken as one stride's lateral reach without leaving his feet (`field_state.STANDING_CATCH_STEP`, 0.3 yd, the engine's
# own). Low: he bends -- shoulders down to CROUCH_SHOULDER_YD.
IN = 1.0 / 36.0
BODY_SHOULDER_Z = 0.818 * 73.0 * IN
BODY_SHOULDER_HALF = 6.4 * IN
BODY_ARM = 32.0 * IN
BODY_LEAP = 35.5 * IN
BODY_STEP = 0.3
CROUCH_SHOULDER_YD = 0.75


def bodyReach(angleDeg, jump=True):
    """How far from his chest point, at this angle in the plane he faces, a combine-median receiver can get a hand to the
    ball: a straight arm from either shoulder, the shoulders free to shift by a step sideways, rise by his jump, or drop
    to a crouch."""
    ux, uz = math.cos(math.radians(angleDeg)), math.sin(math.radians(angleDeg))
    best = 0.0
    r = 0.0
    while r <= 4.0:
        px, pz = r * ux, CHEST_Z + r * uz
        if pz < 0.0:
            break
        ok = False
        for side in (-1.0, 1.0):
            sx = side * BODY_SHOULDER_HALF
            # shift the shoulder by up to a step sideways, and anywhere from a crouch to the top of his jump
            dx = max(0.0, abs(px - sx) - BODY_STEP)
            top = BODY_SHOULDER_Z + (BODY_LEAP if jump else 0.0)
            dz = 0.0 if CROUCH_SHOULDER_YD <= pz <= top else (CROUCH_SHOULDER_YD - pz if pz < CROUCH_SHOULDER_YD
                                                               else pz - top)
            if math.hypot(dx, dz) <= BODY_ARM:
                ok = True
                break
        if ok:
            best = r
        r += 0.02
    return best


def _setup(seed, attrs=None):
    import field_state as FS
    rng = random.Random(seed)
    f = FS.FieldState(lineOfScrimmage=P.LOS, rng=rng, hashY=0.0)
    base = {k: P.RATING for k in P.ATTRS}
    return FS, rng, f, base


def standRep(angle, radius, seed, attrs=None, machineYards=MACHINE_YARDS):
    """One ball to a receiver standing still: arriving `radius` yards from his chest at `angle` in the plane he faces."""
    FS, rng, f, base = _setup(seed)
    mx = P.LOS - 5.0
    f.addActor('qb', FS.OFFENSE, mx, 0.0, dict(base), speed=P.RATING)
    f.addActor('wr1', FS.OFFENSE, mx + machineYards, 0.0, dict(base, **(attrs or {})), speed=P.RATING)
    qb, wr = f.get('qb'), f.get('wr1')
    qb.objective, wr.objective = FS.Objective(), FS.Objective()
    wr.fx, wr.fy = -1.0, 0.0                       # square to the machine
    f.ballCarrier = 'qb'
    # facing the machine (-x), his right hand is at -y
    lat = radius * math.cos(math.radians(angle))
    z = CHEST_Z + radius * math.sin(math.radians(angle))
    if z < 0.0:
        return None
    at = (wr.x, wr.y - lat)
    secs = FS.chooseFlight(qb, (qb.x, qb.y), at, None, field=f, skip=('qb', 'wr1'))
    f.throw('qb', 'wr1', at, secs, z=z)
    while f.ball is not None and f.ball.seconds > 1e-9:
        f.step(min(FS.STEP_SECONDS, f.ball.seconds))
    out = FS.resolveArrival(f, rng)
    note = getattr(f, 'catchNote', None) or {}
    moves = [m[2] for m in getattr(f, 'moveLog', []) if m and m[0] == 'wr1']
    if out[0] == 'complete':
        how = 'caught'
    elif note.get('kind') == 'dropped':
        how = 'dropped'
    elif 'pulls up' in moves:
        how = 'pulled up'
    else:
        how = 'out of reach'
    return dict(stage='stand', angle=angle, radius=radius, z=round(z, 2), how=how, flight=round(secs, 2),
                dove='dive for ball' in moves, went='goes up' in moves)


def _standJob(args):
    logging.disable(logging.CRITICAL)
    angle, radius, seed, attrs = args
    return standRep(angle, radius, seed, attrs)


def standSummary(rows, label):
    print('CATCH MACHINE, standing: %s (%d balls from %.0f yd; ring around his chest at %.1f yd)'
          % (label, len(rows), MACHINE_YARDS, CHEST_Z))
    print('  caught %% by where the ball arrives -- radius from his chest (yd), and the reach a combine-median body has'
          ' at that angle (straight arm from a shoulder + a step / jump / crouch)')
    print('  %-10s ' % 'angle' + ' '.join('%6.1f' % r for r in RING_RADII) + ' | body reach  (no jump)')
    for a in RING_ANGLES:
        cells = []
        for r in RING_RADII:
            g = [x for x in rows if x['angle'] == a and x['radius'] == r]
            cells.append('%5.0f%%' % (100.0 * sum(x['how'] == 'caught' for x in g) / len(g)) if g else '     -')
        print('  %-10s ' % RING_NAMES[a] + ' '.join(cells) + ' | %5.2f yd  (%4.2f)' % (bodyReach(a), bodyReach(a, False)))
    why = collections.Counter(x['how'] for x in rows if x['how'] != 'caught')
    print('  not caught: ' + ', '.join('%s %d' % kv for kv in why.most_common()))
    print('  inside 1.0 yd of his chest, not caught, by angle: ' + ', '.join(
        '%s %s' % (RING_NAMES[a], dict(collections.Counter(x['how'] for x in rows if x['angle'] == a
                                                            and x['radius'] <= 1.0 and x['how'] != 'caught')))
        for a in RING_ANGLES))


# ── stage 3: ball speed, by hands ────────────────────────────────────────────────────────────────────────────────
# A standing receiver, the ball on his numbers from SPEED_YARDS away, the machine setting how fast it comes (horizontal
# yd/s, which is what the NFL can give: distance / flight time) and his `hands` swept. Read against the NFL's open, on-target
# throws by speed quartile within a distance (`bdb2026_throw_scatter.py` rows, flight = output frames / 10).
SPEED_YARDS = 15.0
SPEEDS = (12.0, 15.0, 18.0, 21.0, 24.0, 27.0, 30.0)
HANDS = (60.0, 70.0, 80.0, 90.0, 100.0)


def speedRep(speed, hands, seed, yards=SPEED_YARDS):
    FS, rng, f, base = _setup(seed)
    mx = P.LOS - 5.0
    f.addActor('qb', FS.OFFENSE, mx, 0.0, dict(base), speed=P.RATING)
    f.addActor('wr1', FS.OFFENSE, mx + yards, 0.0, dict(base, hands=hands), speed=P.RATING)
    qb, wr = f.get('qb'), f.get('wr1')
    qb.objective, wr.objective = FS.Objective(), FS.Objective()
    wr.fx, wr.fy = -1.0, 0.0
    f.ballCarrier = 'qb'
    f.throw('qb', 'wr1', (wr.x, wr.y), yards / speed, z=CHEST_Z)
    v = f.ball.velAt(f.ball.total)
    while f.ball is not None and f.ball.seconds > 1e-9:
        f.step(min(FS.STEP_SECONDS, f.ball.seconds))
    out = FS.resolveArrival(f, rng)
    return dict(stage='speed', speed=speed, hands=hands, caught=out[0] == 'complete',
                arrive=round(math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2), 1))


def _speedJob(args):
    logging.disable(logging.CRITICAL)
    return speedRep(*args)


def speedSummary(rows):
    print('CATCH MACHINE, ball speed: standing, ball on his numbers from %.0f yd (%d balls)' % (SPEED_YARDS, len(rows)))
    print('  caught %% by horizontal ball speed (yd/s; arrival speed incl. the drop in brackets) and his hands')
    print('  %-14s ' % 'speed' + ' '.join('%8s' % ('hands %d' % h) for h in HANDS))
    for v in SPEEDS:
        g0 = [r for r in rows if r['speed'] == v]
        cells = []
        for h in HANDS:
            g = [r for r in g0 if r['hands'] == h]
            cells.append('%7.0f%%' % (100.0 * sum(r['caught'] for r in g) / len(g)))
        print('  %4.0f (%4.1f)    ' % (v, g0[0]['arrive']) + ' '.join(cells))


# ── stage 2: routes ──────────────────────────────────────────────────────────────────────────────────────────────
ROUTE_FAMILIES = (('crossing', ('shallowCross', 'drag', 'slant', 'dig')),
                  ('vertical', ('go', 'seam', 'post', 'corner', 'wheel', 'postCorner')),
                  ('breaking out', ('flat', 'quickOut', 'squareOut', 'whip', 'checkdown')),
                  ('settling', ('hitch', 'curl', 'comeback', 'stick')))
# (kind, along his run +ahead, across it, height) -- one variable at a time, the rest on target
ROUTE_OFFSETS = ([('along', a, 0.0, CHEST_Z) for a in (-2.0, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 2.0, 3.0)]
                 + [('across', 0.0, w, CHEST_Z) for w in (0.5, 1.0, 1.5, 2.0, 2.5)]
                 + [('height', 0.0, 0.0, z) for z in (0.3, 0.6, 2.2, 2.6, 3.0)])
SETTLED_SPEED = 1.0              # yd/s: under this he has sat down, and "along his run" is along the throw instead


def _heading(rcv, fallback):
    sp = math.hypot(rcv.vxs, rcv.vys)
    if sp >= SETTLED_SPEED:
        return rcv.vxs / sp, rcv.vys / sp
    return fallback


VERTICAL_RELEASES = (1.6, 2.4, 3.2)   # a vertical route also gets the ball at set moments, so the deep ball is in it


def routeRep(route, kind, along, across, z, seed, align='wide', attrs=None, release=None):
    """One route; the engine's passer chooses the moment, the machine throws the ball: to where his route takes him,
    then `along` yards ahead (+) / behind (-) on his run, `across` yards to one side of it, arriving `z` yards high."""
    import field_state as FS
    import initiative as I
    rec, info = 'wr1', {}
    side = 1.0 if seed % 2 else -1.0
    origThrow, origArrival = FS.FieldState.throw, FS._resolveArrival

    def machine(self, frm, to, at, seconds, z=1.2):
        rcv, qb = self.get(to), self.get(frm)
        src = (qb.x, qb.y)
        secs, aim, head = seconds, at, (1.0, 0.0)
        # a timing ball may not arrive before he turns to it -- the passer's own rule (`RunRoute.readyAt`)
        job = FS.liveObjective(rcv)
        wait = (max(0.0, job.readyAt(rcv, self) - self.clock)
                if isinstance(job, FS.RunRoute) and job.isTiming() else 0.0)
        for _ in range(8):
            p = I._projectedCatch(self, rcv, secs)
            q = I._projectedCatch(self, rcv, max(0.0, secs - 0.1))
            hx, hy = p[0] - q[0], p[1] - q[1]
            n = math.hypot(hx, hy)
            if n >= SETTLED_SPEED * 0.1:
                head = (hx / n, hy / n)
            else:                                               # sat down: ahead = on past him along the throw
                tx, ty = p[0] - src[0], p[1] - src[1]
                tn = max(1e-6, math.hypot(tx, ty))
                head = (tx / tn, ty / tn)
            aim = (p[0] + head[0] * along - head[1] * across * side, p[1] + head[1] * along + head[0] * across * side)
            nxt = max(wait, FS.chooseFlight(qb, src, aim, None, field=self, skip=(frm, to)))
            done = abs(nxt - secs) < 0.01
            secs = nxt
            if done:
                break
        dist = math.hypot(aim[0] - src[0], aim[1] - src[1])
        info.update(release=self.clock, flight=secs, head=head, settled=n < SETTLED_SPEED * 0.1, dist=dist,
                    # 1: the throw runs along his run, 0: across it (`bdb2026_catch_by_route`'s filter)
                    cosRun=abs((aim[0] - src[0]) * head[0] + (aim[1] - src[1]) * head[1]) / max(1e-6, dist))
        return origThrow(self, frm, to, aim, secs, z=zt)

    zt = z

    def arrival(field, rr):
        b0, r0 = field.ball, field.get(rec)
        job = FS.liveObjective(r0) if r0 is not None else None
        info['saw'] = bool(job.eyesOnBall(r0, field)) if isinstance(job, FS.RunRoute) and b0 is not None else True
        out = origArrival(field, rr)
        b, r = field.ball, field.get(rec)
        if b is not None and r is not None:
            # his run is where his route was taking him when the ball went up: a man who turns back for a short ball is
            # moving toward it by the time it arrives, and his own velocity would read the ball as ahead of him
            hx, hy = info.get('head') or _heading(r, (1.0, 0.0))
            # where it was against him when it reached its spot -- the NFL's arrival -- and, if the catch was played
            # further along the ball's path (`field_state.CATCH_ALONG_PATH`), where he played it
            spot = getattr(field, '_arrivalAtSpot', None)
            if spot:
                (sx, sy), (px, py) = spot['at'], spot['r']
            else:
                (sx, sy), (px, py) = b.at, (r.x, r.y)
            dx, dy = sx - px, sy - py
            cx, cy = b.at[0] - r.x, b.at[1] - r.y
            info.update(finalAlong=dx * hx + dy * hy, finalAcross=abs(-dx * hy + dy * hx), arriveZ=float(b.z),
                        playedGap=math.hypot(cx, cy), carried=round(b.total - info.get('flight', b.total), 2),
                        faceVsRun=round(math.degrees(math.acos(max(-1.0, min(1.0, (r.fx * hx + r.fy * hy)
                                                                               / max(1e-6, math.hypot(r.fx, r.fy)))))), 0),
                        speedAtCatch=math.hypot(r.vxs, r.vys), posture=getattr(r, 'catchPosture', None))
        return out

    FS.FieldState.throw, FS._resolveArrival = machine, arrival
    try:
        res = (P.accuracyRep(release, seed, attrs=attrs, route=route) if release is not None
               else P.pitchRep(route, align, seed, attrs=attrs))
    finally:
        FS.FieldState.throw, FS._resolveArrival = origThrow, origArrival
    if 'release' not in info:
        return None                                             # the passer never threw (a sack, a scramble)
    return dict(stage='routes', route=route, kind=kind, along=along, across=across, z=z, outcome=res['outcome'],
                releaseAt=release,
                how='caught' if res['outcome'] == 'complete' else ('never saw it' if not info.get('saw', True)
                                                                    else res.get('why')),
                **{k: (round(v, 2) if isinstance(v, float) else v) for k, v in info.items() if k != 'head'})


def _routeJob(args):
    logging.disable(logging.CRITICAL)
    route, kind, along, across, z, seed, attrs, release = args
    try:
        return routeRep(route, kind, along, across, z, seed, attrs=attrs, release=release)
    except Exception as e:
        return dict(stage='routes', route=route, kind=kind, outcome='error', how=repr(e)[:160])


def _label(kind, along, across, z):
    if kind == 'along':
        return 'on him' if along == 0 else ('%.1f ahead' % along if along > 0 else '%.1f behind' % -along)
    if kind == 'across':
        return '%.1f wide' % across
    return '%.1f high' % z if z > CHEST_Z else 'at %.1f yd' % z


def routeSummary(rows, label):
    print('CATCH MACHINE, routes: %s (%d balls; the passer picks the moment, the machine places the ball)' % (label, len(rows)))
    fams = [(n, [r for r in rows if r['route'] in rs]) for n, rs in ROUTE_FAMILIES]
    print('  caught %% by where the machine put it (yd, against where his route took him; height = yd off the ground)')
    print('  %-12s ' % 'ball' + ' '.join('%13s' % n for n, _ in fams))
    for kind, a, w, z in ROUTE_OFFSETS:
        cells = []
        for _n, g in fams:
            c = [r for r in g if r['kind'] == kind and r['along'] == a and r['across'] == w and r['z'] == z]
            cells.append('%5.0f%% (%3d) ' % (100.0 * sum(r['how'] == 'caught' for r in c) / len(c), len(c)) if c else '%13s' % '-')
        print('  %-12s ' % _label(kind, a, w, z) + ' '.join(cells))
    why = collections.Counter(r['how'] for r in rows if r['how'] != 'caught')
    print('  not caught: ' + ', '.join('%s %d' % kv for kv in why.most_common()))
    deep = [r for r in rows if r.get('releaseAt') is not None]
    if deep:
        dbins = ((10, 20), (20, 30), (30, 45), (45, 70))
        print('  vertical routes, ball released at %s s: caught %% by distance the ball travelled' % (VERTICAL_RELEASES,))
        print('  %-12s ' % 'ball' + ' '.join('%13s' % ('%d-%d yd' % b) for b in dbins))
        for kind, a, w, z in ROUTE_OFFSETS:
            cells = []
            for lo, hi in dbins:
                c = [r for r in deep if r['kind'] == kind and r['along'] == a and r['across'] == w and r['z'] == z
                     and lo <= r.get('dist', 0.0) < hi]
                cells.append('%5.0f%% (%3d) ' % (100.0 * sum(r['how'] == 'caught' for r in c) / len(c), len(c)) if c else '%13s' % '-')
            print('  %-12s ' % _label(kind, a, w, z) + ' '.join(cells))
        print('  flight s p50 by distance: ' + ', '.join('%d-%d %.2f' % (lo, hi, _med([r['flight'] for r in deep
                                                             if lo <= r.get('dist', 0.0) < hi])) for lo, hi in dbins))
    rows = [r for r in rows if r.get('releaseAt') is None]
    # where it ARRIVED, after he adjusted: the NFL's measure
    print('  by where it ARRIVED against him (after his adjustment), chest-height balls: caught %, n')
    alongBins = ((-3.0, -2.0), (-2.0, -1.5), (-1.5, -1.0), (-1.0, -0.5), (-0.5, -0.25), (-0.25, 0.25), (0.25, 0.5),
                 (0.5, 1.0), (1.0, 3.0))
    chest = [r for r in rows if r['z'] == CHEST_Z and r.get('finalAlong') is not None]
    print('    along (+ahead), within 0.5 yd across: ' + '  '.join(
        '%+.2f..%+.2f %s' % (lo, hi, _rate([r for r in chest if lo <= r['finalAlong'] < hi and r['finalAcross'] < 0.5]))
        for lo, hi in alongBins))
    print('    across, within 0.5 yd along:          ' + '  '.join(
        '%.2f..%.2f %s' % (lo, hi, _rate([r for r in chest if lo <= r['finalAcross'] < hi and abs(r['finalAlong']) < 0.5]))
        for lo, hi in ((0.0, 0.25), (0.25, 0.5), (0.5, 1.0), (1.0, 1.5), (1.5, 2.0), (2.0, 3.0))))
    byFamily(rows)
    moved = [r for r in rows if r['kind'] != 'height' and r.get('finalAlong') is not None]
    print('  he closed: planned offset -> arrived offset (median), by planned size: ' + '  '.join(
        '%.1f->%.2f' % (s, _med([math.hypot(r['finalAlong'], r['finalAcross']) for r in moved
                                if abs(math.hypot(r['along'], r['across']) - s) < 1e-6]))
        for s in (0.5, 1.0, 1.5, 2.0, 3.0)))
    print('  flight s p50 by family: ' + ', '.join('%s %.2f' % (n, _med([r['flight'] for r in g if r.get('flight')]))
                                                 for n, g in fams))


def byFamily(rows):
    """Where it arrived, by route family, beside the NFL's open throws read the same way (`bdb2026_catch_by_route`):
    ahead / behind on throws that cross his run, wide on throws along it -- the tracking's own filters."""
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'nfl_reference'))
    import bdb2026_catch_by_route as N
    fam = {rt: name for name, rts in ROUTE_FAMILIES for rt in rts}
    mine = [dict(family=fam.get(r['route']), caught=r['how'] == 'caught', along=r['finalAlong'], across=r['finalAcross'],
                 cosRun=r.get('cosRun', 0.0)) for r in rows
            if r['z'] == CHEST_Z and r.get('finalAlong') is not None and fam.get(r['route'])]
    nfl = N.rows()
    names = [n for n, _ in N.FAMILIES] + ['all']
    print('  by route family, where it arrived (machine | NFL 2023 open under %.0f yd; along on throws crossing his run, '
          'wide on throws along it):' % N.MAX_YARDS)
    print('    %-16s ' % 'ball' + ' '.join('%23s' % n for n in names))
    tm = [N.table(mine, n if n != 'all' else None) for n in names]
    tn = [N.table(nfl, n if n != 'all' else None) for n in names]
    for key in [('along', lo, hi) for lo, hi in N.ALONG_BINS] + [('across', lo, hi) for lo, hi in N.ACROSS_BINS]:
        name = '%s %+.2f..%+.2f' % key if key[0] == 'along' else 'wide %.2f..%.2f' % key[1:]
        print('    %-16s ' % name + ' '.join('%11s|%-11s' % (N.cell(a[key]).strip(), N.cell(b[key]).strip())
                                             for a, b in zip(tm, tn)))


def _rate(g):
    return '%.0f%%/%d' % (100.0 * sum(r['how'] == 'caught' for r in g) / len(g), len(g)) if g else '-/0'


def _med(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else float('nan')


def _attrsFrom(argv):
    out = {}
    for i, a in enumerate(argv):
        if a == '--attr':
            k, v = argv[i + 1].split('=')
            out[k] = float(v)
    return out


if __name__ == '__main__':
    reps = int(sys.argv[sys.argv.index('--reps') + 1]) if '--reps' in sys.argv else 40
    attrs = _attrsFrom(sys.argv)
    stage = sys.argv[1] if len(sys.argv) > 1 else 'stand'
    if stage == 'stand':
        jobs = [(a, r, 9000 * k + 37 * i + j, attrs) for i, a in enumerate(RING_ANGLES) for j, r in enumerate(RING_RADII)
                for k in range(reps)]
        with Pool(3) as p:
            rows = [r for r in p.map(_standJob, jobs, chunksize=16) if r is not None]
        standSummary(rows, ', '.join('%s %.0f' % kv for kv in attrs.items()) or 'everyone rated %.0f' % P.RATING)
    elif stage == 'speed':
        jobs = [(v, h, 3000 * k + 17 * i + j) for i, v in enumerate(SPEEDS) for j, h in enumerate(HANDS) for k in range(reps)]
        with Pool(3) as p:
            rows = p.map(_speedJob, jobs, chunksize=32)
        speedSummary(rows)
    elif stage == 'routes':
        routes = [r for _n, rs in ROUTE_FAMILIES for r in rs]
        vertical = dict(ROUTE_FAMILIES)['vertical']
        jobs = [(rt, kind, a, w, z, 5000 * k + 101 * i + j, attrs, None) for i, rt in enumerate(routes)
                for j, (kind, a, w, z) in enumerate(ROUTE_OFFSETS) for k in range(reps)]
        jobs += [(rt, kind, a, w, z, 70000 + 5000 * k + 101 * i + 13 * j + m, attrs, t) for i, rt in enumerate(vertical)
                 for j, (kind, a, w, z) in enumerate(ROUTE_OFFSETS) for m, t in enumerate(VERTICAL_RELEASES)
                 for k in range(max(1, reps // 2))]
        with Pool(3) as p:
            rows = [r for r in p.map(_routeJob, jobs, chunksize=8) if r is not None]
        errs = [r for r in rows if r.get('outcome') == 'error']
        if errs:
            print('errors: %d, e.g. %s' % (len(errs), errs[0]['how']))
        rows = [r for r in rows if r.get('outcome') != 'error']
        routeSummary(rows, ', '.join('%s %.0f' % kv for kv in attrs.items()) or 'everyone rated %.0f' % P.RATING)
    if '--json' in sys.argv:
        with open(sys.argv[sys.argv.index('--json') + 1], 'w') as fh:
            for r in rows:
                fh.write(json.dumps(r) + '\n')
