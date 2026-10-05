"""The push: teammates move a pile, and a man pressing into a blocker's back drives the block.

Owner, 2026-10-05: *"ok lets work on the push"*.
"""
import logging
import random
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _pile(pusher=False, blocker=False):
    """A carrier held head on by one tackler, optionally with a teammate pressed into his back and/or a blocker still
    driving the tackler. Returns the carrier's speed along his heading after one step of the pile."""
    f = FS.FieldState(50.0, rng=random.Random(1)).align()
    rb = f.get('rb')
    rb.x, rb.y = 50.0, 0.0
    rb.vxs, rb.vys = 1.0, 0.0
    rb.aimx, rb.aimy = 1.0, 0.0
    rb.heldV = (1.0, 0.0)
    rb.pileBest, rb.pileStall = None, 0.0
    t = f.get('lb')
    t.x, t.y = rb.x + 0.7, 0.0
    t.wrapping = 'rb'
    t.gripOffset = (0.7, 0.0)
    t.gripMass = t.mass
    t.gripDrive = FS.carrierFight(t)
    t.vxs = t.vys = 0.0
    if pusher:
        p = f.get('hb')
        p.x, p.y = rb.x - 0.65, 0.0
        p.aimx, p.aimy = 1.0, 0.0
        p.engagedWith = None
    if blocker:
        b = f.get('ol3')
        b.x, b.y = t.x - 0.6, 0.6
        b.engagedWith = 'lb'
        # a blocker still on the tackler, driving him the way the carrier is going
        b.x, b.y = t.x - 0.5, t.y - 0.5
    f.ballCarrier = 'rb'
    FS._drivePile(f, None, rb, [t], {'rb': (rb.x, rb.y)}, 0.05)
    return rb.vxs


class ThePile(unittest.TestCase):
    def testATeammateBehindHimMovesThePile(self):
        self.assertGreater(_pile(pusher=True), _pile())

    def testABlockerStillOnTheTacklerMovesThePile(self):
        self.assertGreater(_pile(blocker=True), _pile())

    def testAPushedPileIsStoppedOnlyWhenItStopsGoingForward(self):
        self.assertTrue(FS.PUSHED_PILE_STAYS_ALIVE)


class Pressing(unittest.TestCase):
    def _two(self):
        f = FS.FieldState(50.0).align()
        a, b = f.get('rb'), f.get('ol3')
        a.x, a.y, b.x, b.y = 48.0, 0.0, 48.65, 0.0
        return f, a, b

    def testSquarelyBehindAndDrivingThrough(self):
        _f, a, b = self._two()
        a.aimx, a.aimy = 1.0, 0.0
        self.assertGreater(FS.pressingBehind(a, b, 1.0, 0.0), 0.9)

    def testNotTouchingIsNotPressing(self):
        _f, a, b = self._two()
        a.x -= 2.0
        a.aimx, a.aimy = 1.0, 0.0
        self.assertEqual(FS.pressingBehind(a, b, 1.0, 0.0), 0.0)

    def testRunningAwayIsNotPressing(self):
        _f, a, b = self._two()
        a.aimx, a.aimy = -1.0, 0.0
        self.assertEqual(FS.pressingBehind(a, b, 1.0, 0.0), 0.0)

    def testHisLegsGoIntoTheBlockAhead(self):
        f, a, b = self._two()
        d = f.get('dl3')
        d.x, d.y = b.x + 0.7, 0.0
        b.engagedWith, d.engagedWith = 'dl3', 'ol3'
        a.aimx, a.aimy = 1.0, 0.0
        a.forceX, a.forceY = 100.0, 0.0
        b.forceX, b.forceY = 0.0, 0.0
        f._transmitPushes([a, b, d])
        self.assertAlmostEqual(a.forceX, 0.0, places=6)
        self.assertGreater(b.forceX, 99.0)


class WhoComesToPush(unittest.TestCase):
    def _wrapped(self):
        f = FS.FieldState(50.0).align()
        rb = f.get('rb')
        rb.x, rb.y = 52.0, 0.0
        rb.aimx, rb.aimy = 1.0, 0.0
        f.ballCarrier = 'rb'
        f.get('lb').wrapping = 'rb'
        return f, rb

    def testAFreeTeammateCloseBehindComes(self):
        f, rb = self._wrapped()
        p = f.get('hb')
        p.x, p.y, p.engagedWith = 50.5, 0.5, None
        spot = FS.pushSpot(f, p)
        self.assertIsNotNone(spot)
        self.assertGreater(spot[0], rb.x, 'through his back, not onto it')

    def testNotFromAheadNotFromFarAndNotWhileBlocking(self):
        f, rb = self._wrapped()
        p = f.get('hb')
        p.x, p.y, p.engagedWith = 54.0, 0.0, None
        self.assertIsNone(FS.pushSpot(f, p), 'ahead of him')
        p.x = 45.0
        self.assertIsNone(FS.pushSpot(f, p), 'too far')
        p.x, p.engagedWith = 50.5, 'dl1'
        self.assertIsNone(FS.pushSpot(f, p), 'he has a man')

    def testNobodyPushesAFreeRunner(self):
        f, rb = self._wrapped()
        f.get('lb').wrapping = None
        p = f.get('hb')
        p.x, p.y, p.engagedWith = 50.5, 0.5, None
        self.assertIsNone(FS.pushSpot(f, p))


if __name__ == '__main__':
    unittest.main()
