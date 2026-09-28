"""A blocker in space breaks down square in his man's path, and a man with hands on him carries the
blocker's weight (owner, 2026-09-28: *"lets keep going with the blocking"*; second-level blocks broke
at a median 0.62s, and a "blocked" corner accelerated to 7.8 yd/s with his receiver towed on his hip)."""
import logging
import math
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _pair():
    f = FS.FieldState(30.0).align()
    b, d = f.get('wr1'), f.get('cb1')
    for m in (b, d):
        m.engagedWith = None
        m.faceWant = None
        m.clearForces()
    return f, b, d


class HeSetsUpInFrontOfHisMan(unittest.TestCase):
    def testTheSpotIsOnTheBallSideAtBodyContactNotPastHim(self):
        f, b, d = _pair()
        d.x, d.y, d.vxs, d.vys = 10.0, 0.0, 0.0, 0.0
        b.x, b.y = 4.0, 6.0
        sx, sy = FS.breakDownSpot(b, d, 0.0, 0.0)
        self.assertAlmostEqual(sx, 10.0 - 2.0 * FS.BODY_RADIUS)
        self.assertAlmostEqual(sy, 0.0)

    def testARunningManIsMetOnTheLineHeIsRunning(self):
        f, b, d = _pair()
        d.x, d.y, d.vxs, d.vys = 10.0, 0.0, -3.0, -4.0     # pursuing on an angle, toward the ball
        b.x, b.y = 4.0, 6.0
        sx, sy = FS.breakDownSpot(b, d, 0.0, -20.0)
        self.assertAlmostEqual(sx, 10.0 - 0.6 * 2.0 * FS.BODY_RADIUS)
        self.assertAlmostEqual(sy, 0.0 - 0.8 * 2.0 * FS.BODY_RADIUS)

    def testThePushIsNotReadAsHisPathOnlyOnceTheyAreEngaged(self):
        f, b, d = _pair()
        d.x, d.y, d.vxs, d.vys = 10.0, 0.0, -3.0, -4.0
        b.x, b.y = 10.0, 2.0                                # his run carries him straight away from b
        free = FS.pathOf(d, 0.0, -20.0, blocker=b)
        self.assertAlmostEqual(free[0], -0.6, msg='before contact nobody is pushing him')
        b.engagedWith, d.engagedWith = d.slot, b.slot
        held = FS.pathOf(d, 0.0, -20.0, blocker=b)
        self.assertAlmostEqual(held[0], -1.0, msg='engaged, the part carrying him away from b is the push')
        self.assertAlmostEqual(held[1], 0.0)


class AHeldManCarriesHisBlocker(unittest.TestCase):
    def _pull(self, share):
        old = FS.HOLD_SHARES_MOMENTUM
        FS.HOLD_SHARES_MOMENTUM = share
        try:
            f, b, d = _pair()
            b.engagedWith, d.engagedWith = d.slot, b.slot
            reach = FS.reachBetween(b, d)
            b.x, b.y, b.vxs, b.vys = 10.0, 0.0, 1.0, 0.0
            d.x, d.y, d.vxs, d.vys = 10.0 + reach + 0.5, 0.0, 7.0, 2.0
            before = b.mass * b.vxs + d.mass * d.vxs
            f._holdBlocks()
            return b, d, before
        finally:
            FS.HOLD_SHARES_MOMENTUM = old

    def testAlongTheGripTheyLeaveAtOneSpeedAndMomentumIsKept(self):
        b, d, before = self._pull(True)
        self.assertAlmostEqual(d.vxs, b.vxs, msg='still pulling apart after the grip drew them together')
        self.assertAlmostEqual(b.mass * b.vxs + d.mass * d.vxs, before)
        self.assertLess(d.vxs, 7.0)

    def testAcrossTheGripHisFeetAreHisOwn(self):
        b, d, _ = self._pull(True)
        self.assertAlmostEqual(d.vys, 2.0)
        self.assertAlmostEqual(b.vys, 0.0)

    def testOffItMovesThemAndLeavesTheirVelocitiesAlone(self):
        b, d, _ = self._pull(False)
        self.assertAlmostEqual(d.vxs, 7.0)
        self.assertAlmostEqual(b.vxs, 1.0)


if __name__ == '__main__':
    unittest.main()
