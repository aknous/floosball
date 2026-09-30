"""Going down takes time, and stopped means stopped (2026-09-30, tackle speed).

When the pile took a runner's legs the whistle blew that instant, and the stall read his DOWNFIELD speed, so a
receiver moving across the field was "held under a walk" the moment he was grabbed. On tackled catches the sim ended
0.31 s after first contact against the NFL's 0.8. Now a knock-down starts a fall of sqrt(2h/g) on his momentum
(`FALL_TAKES_TIME`) and the stall means held under a walk or driven back (`PILE_STALL_IS_STOPPED`)."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


class _Rng:
    """Rolls in order, cycling: a grip-break roll comes first each step, then the knock-down roll."""
    def __init__(self, *vs):
        self.vs, self.i = vs, 0

    def random(self):
        v = self.vs[self.i % len(self.vs)]
        self.i += 1
        return v


def _wrapped(vx, vy=0.0):
    f = FS.FieldState(30.0).align()
    rb = f.get('rb')
    rb.x, rb.y = 40.0, 0.0
    rb.vxs, rb.vys = vx, vy
    rb.currentSpeed = (vx * vx + vy * vy) ** 0.5
    rb.heldV = (vx, vy)
    rb.aimx, rb.aimy = vx, vy
    f.ballCarrier = 'rb'
    for a in f.side(FS.DEFENSE):
        a.x, a.y = 10.0, 25.0
    s = f.get('s')
    s.x, s.y = 39.1, 0.0
    s.vxs, s.vys, s.currentSpeed = vx, vy, rb.currentSpeed
    lev = FS.tackleLeverage(s, rb)
    s.wrapping = 'rb'
    s.gripHold = s.gripDrive = FS.gripHold(s, rb, lev)
    s.gripMass = s.mass * FS.gripShare(s, rb)
    s.gripOffset = (-0.9, 0.0)
    return f, rb, s


def _step(f, rb, rng, dt=0.05):
    before = {m.slot: m.pos for m in f.actors.values()}
    rb.x += rb.vxs * dt
    rb.y += rb.vys * dt
    return FS.holdCarrier(f, rng, 'rb', before, dt)


class AKnockdownIsAFall(unittest.TestCase):
    def testTheFallIsHowLongHisCentreOfMassTakesToLand(self):
        self.assertAlmostEqual(FS.FALL_SECONDS, (2 * FS.CENTER_OF_MASS_YARDS / FS.GRAVITY_YPSS) ** 0.5)
        self.assertTrue(0.35 < FS.FALL_SECONDS < 0.6)

    def testHeGoesDownOverTheFallAndTravelsOnHisMomentum(self):
        f, rb, s = _wrapped(5.0)
        x0 = rb.x
        rng = _Rng(0.999, 0.0)                     # the grip holds, the legs go on the first step
        self.assertIsNone(_step(f, rb, rng))
        self.assertIsNotNone(getattr(rb, 'fallLeft', None))
        steps, who = 1, None
        while who is None and steps < 40:
            who = _step(f, rb, rng)
            steps += 1
        self.assertEqual(who, 's')
        self.assertGreater(steps * 0.05, FS.FALL_SECONDS - 0.051)
        self.assertGreater(rb.x - x0, 1.0)         # half a second on his momentum, not a dead stop

    def testWithoutTheRuleTheWhistleIsInstant(self):
        old = FS.FALL_TAKES_TIME
        FS.FALL_TAKES_TIME = False
        try:
            f, rb, s = _wrapped(5.0)
            self.assertEqual(_step(f, rb, _Rng(0.999, 0.0)), 's')
        finally:
            FS.FALL_TAKES_TIME = old

    def testNobodyTearsFreeWhileFalling(self):
        f, rb, s = _wrapped(5.0)
        rb.fallLeft, rb.fallBy = FS.FALL_SECONDS, 's'
        _step(f, rb, _Rng(0.0))                    # a grip-break roll of 0.0 would always break an upright grip
        self.assertEqual(s.wrapping, 'rb')


class StoppedMeansStopped(unittest.TestCase):
    def _stallAfter(self, vx, vy, on):
        old = FS.PILE_STALL_IS_STOPPED
        FS.PILE_STALL_IS_STOPPED = on
        try:
            f, rb, s = _wrapped(vx, vy)
            _step(f, rb, _Rng(0.999))              # no roll fires: only the stall can end it
            return rb.pileStall
        finally:
            FS.PILE_STALL_IS_STOPPED = old

    def testAReceiverRunningAcrossTheFieldIsNotStopped(self):
        self.assertEqual(self._stallAfter(0.3, 5.0, True), 0.0)

    def testTheOldRuleCalledHimStopped(self):
        self.assertGreater(self._stallAfter(0.3, 5.0, False), 0.0)

    def testHeldUnderAWalkIsStopped(self):
        self.assertGreater(self._stallAfter(0.8, 0.3, True), 0.0)


if __name__ == '__main__':
    unittest.main()
