"""The forecast's drill: is `forecast.reachTime` the engine's own physics?

Two checks, random states throughout (top speed, agility and power across the league's range; any speed and heading; a
spot 1-20 yards off in any direction; with and without a reaction to hold through; reach 0 or a tackler's yard):

  1. the stepped reference (`forecast.simulate`) against a real actor moving on an empty field (`Actor.moveToward`,
     running through the spot) -- the reference has to BE the engine;
  2. the closed form (`forecast.reachTime`) against the reference -- the closed form has to agree with it.

Reported as error in seconds (forecast minus truth), overall and by how far he has to turn and how fast he starts.
Usage: python tools/forecast_check.py [states] [seed]   (run from the repo root)"""
import math, os, random, statistics as st, sys

sys.path.insert(0, os.getcwd())
import logging; logging.disable(logging.CRITICAL)
import field as _field
import field_state as FS
import forecast as F


def _q(v):
    v = sorted(v)
    if not v:
        return '-'
    return 'p10 %+.3f  p50 %+.3f  p90 %+.3f  |abs| p90 %.3f  (n %d)' % (
        v[len(v) // 10], v[len(v) // 2], v[9 * len(v) // 10], sorted(abs(x) for x in v)[9 * len(v) // 10], len(v))


def randomState(rng):
    speedRating = rng.uniform(60, 100)
    ag, pw = rng.uniform(60, 100), rng.uniform(60, 100)
    top = _field.yardsPerSecond(speedRating)
    sp = rng.uniform(0.0, top)
    hd = rng.uniform(-math.pi, math.pi)
    dist = rng.uniform(1.0, 20.0)
    ang = rng.uniform(-math.pi, math.pi)
    react = 0.0 if rng.random() < 0.5 else rng.uniform(0.1, 0.4)
    within = 0.3 if rng.random() < 0.5 else 1.0      # a body's width, or a tackler's reach (0 can orbit the spot forever)
    # his hips: along his travel, or (a backpedal, a shuffle) anywhere; held by his job half the time
    face = hd if rng.random() < 0.4 else rng.uniform(-math.pi, math.pi)
    return dict(speedRating=speedRating, ag=ag, pw=pw, top=top, vx=sp * math.cos(hd), vy=sp * math.sin(hd),
                px=dist * math.cos(ang), py=dist * math.sin(ang), react=react, within=within,
                turn=abs((ang - hd + math.pi) % (2 * math.pi) - math.pi) if sp > 0.5 else 0.0, sp=sp,
                fx=math.cos(face), fy=math.sin(face), held=rng.random() < 0.5)


def realActor(s, horizon=F.HORIZON):
    """Time for a real actor on an empty field to come within reach of the spot, running through it -- his hips held
    where they start if `s['held']`, else free to come round."""
    field = FS.FieldState()
    field.addActor('wr1', FS.OFFENSE, 0.0, 0.0, {'agility': s['ag'], 'power': s['pw']}, speed=s['speedRating'])
    a = field.get('wr1')
    a.vxs, a.vys = s['vx'], s['vy']
    sp = math.hypot(s['vx'], s['vy'])
    a.currentSpeed = sp
    a.fx, a.fy = s['fx'], s['fy']
    a.faceWant = (s['fx'], s['fy']) if s['held'] else None
    t, frac = 0.0, FS.STEP_SECONDS / _field.ROUND_SECONDS
    px, py = s['px'], s['py']
    while t < horizon:
        if math.hypot(px - a.x, py - a.y) <= s['within']:
            return t, a.topSpeed
        ox, oy = a.x, a.y
        if t >= s['react'] - 1e-9:
            a.moveToward((px, py), fraction=frac, arrive=False)
        else:
            a.x += a.vxs * FS.STEP_SECONDS
            a.y += a.vys * FS.STEP_SECONDS
        sx, sy = a.x - ox, a.y - oy
        ss = sx * sx + sy * sy
        if ss > 1e-12:
            k = max(0.0, min(1.0, ((px - ox) * sx + (py - oy) * sy) / ss))
            if math.hypot(ox + k * sx - px, oy + k * sy - py) <= s['within']:
                return t + k * FS.STEP_SECONDS, a.topSpeed
        t += FS.STEP_SECONDS
    return None, a.topSpeed


def mover(s, top=None):
    return F.Mover(0.0, 0.0, s['vx'], s['vy'], top=top if top is not None else s['top'],
                   launch=FS.launchOf(s['ag'], s['pw']), grip=FS.gripOf(s['ag']), reaction=s['react'],
                   fx=s['fx'], fy=s['fy'], held=s['held'], turnRate=FS.turnRateOf(s['ag']),
                   facingBack=FS.FACING_BACKWARD, facingLateral=FS.FACING_LATERAL, backLaunch=FS.BACKWARD_LAUNCH_SHARE,
                   gripFade=FS.GRIP_SPEED_FADE if FS.GRIP_FADES_WITH_SPEED else 0.0, gripFadeFrom=FS.GRIP_FADE_FROM_YPS,
                   gripFadeTo=FS.GRIP_FADE_TO_YPS)


def main(n=4000, seed=7):
    rng = random.Random(seed)
    refVsReal, formVsRef = [], []
    for _ in range(n):
        s = randomState(rng)
        real, top = realActor(s)
        hips = 'held' if s['held'] else 'open'
        through = F.simulate(mover(s), s['px'], s['py'], s['within'], mode='through', hips=hips)
        ref = F.simulate(mover(s), s['px'], s['py'], s['within'], hips=hips)
        form = F.reachTime(mover(s), s['px'], s['py'], s['within'], hips=hips)
        if real is not None and through is not None:
            refVsReal.append((through - real, s))
        if ref is not None:
            formVsRef.append((form - ref, s))
    print('== 1. the stepped law (running through) against a real actor on the field (seconds, stepped - real)')
    print('   all            ' + _q([e for e, _ in refVsReal]))
    print('   hips held      ' + _q([e for e, s in refVsReal if s['held']]))
    print('   hips free      ' + _q([e for e, s in refVsReal if not s['held']]))
    print('== 2. the closed form against the soonest he could (the best of the reference steering laws)')
    print('   all            ' + _q([e for e, _ in formVsRef]))
    for lo, hi, lbl in ((0, 45, 'turn 0-45'), (45, 90, 'turn 45-90'), (90, 135, 'turn 90-135'), (135, 181, 'turn 135-180')):
        g = [e for e, s in formVsRef if lo <= math.degrees(s['turn']) < hi and s['sp'] > 0.5]
        print('   %-14s ' % lbl + _q(g))
    for lo, hi in ((0, 2), (2, 5), (5, 99)):
        g = [e for e, s in formVsRef if lo <= s['sp'] < hi]
        print('   start %d-%s yd/s ' % (lo, hi if hi < 99 else '+') + _q(g))
    for lbl, f in (('hips held', lambda s: s['held']), ('hips free', lambda s: not s['held']),
                   ('no reaction', lambda s: s['react'] == 0.0), ('with reaction', lambda s: s['react'] > 0.0),
                   ('reach 0.3 yd', lambda s: s['within'] < 0.5), ('reach 1 yd', lambda s: s['within'] > 0.5)):
        print('   %-14s ' % lbl + _q([e for e, s in formVsRef if f(s)]))


if __name__ == '__main__':
    a = sys.argv[1:]
    main(int(a[0]) if a else 4000, int(a[1]) if len(a) > 1 else 7)
