"""A man not trying to hit you does not carry you, and a body is wider across the shoulders than it is
deep (owner, 2026-09-28: *"players sort of bulldoze other players in their way even if they arent
trying to ... real player bodies are able to slip by in small gaps"*, and *"it should probably depend
on the players hips as well"*)."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _pair():
    f = FS.FieldState(30.0).align()
    a, b = f.get('lb'), f.get('rb')                 # two men with no business with each other
    for m in (a, b):
        m.engagedWith = None
        m.faceWant = None
        m.clearForces()
    return f, a, b


class ABodyIsWiderThanItIsDeep(unittest.TestCase):
    def testSquaredHeIsHisShouldersAcrossAndHisChestAlong(self):
        f, a, b = _pair()
        a.fx, a.fy, a.vxs, a.vys = 1.0, 0.0, 0.0, 0.0
        self.assertAlmostEqual(FS.bodyExtent(a, 0.0, 1.0), FS.BODY_RADIUS)
        self.assertAlmostEqual(FS.bodyExtent(a, 1.0, 0.0), FS.BODY_DEPTH)

    def testMovingAndFreeHeTurnsAShoulderIntoHisPath(self):
        f, a, b = _pair()
        a.fx, a.fy, a.vxs, a.vys = 1.0, 0.0, 5.0, 0.0
        self.assertAlmostEqual(FS.bodyExtent(a, 0.0, 1.0), FS.BODY_DEPTH, msg='beside his path he is only as wide as he is deep')

    def testAManWhoseJobHoldsHisHipsCannotTurnThem(self):
        f, a, b = _pair()
        a.fx, a.fy, a.vxs, a.vys = 1.0, 0.0, 5.0, 0.0
        a.faceWant = (1.0, 0.0)
        self.assertAlmostEqual(FS.bodyExtent(a, 0.0, 1.0), FS.BODY_RADIUS)


class NobodyIsCarried(unittest.TestCase):
    def _runInto(self, slip):
        old = FS.BODIES_SLIP
        FS.BODIES_SLIP = slip
        try:
            f, a, b = _pair()
            a.x, a.y, a.vxs, a.vys, a.fx, a.fy = 10.0, 0.0, 6.0, 0.0, 1.0, 0.0
            a.currentSpeed = 6.0
            b.x, b.y, b.vxs, b.vys, b.fx, b.fy = 10.6, 0.0, 0.0, 0.0, -1.0, 0.0
            b.currentSpeed = 0.0
            b.faceWant = (-1.0, 0.0)                   # squared up, the full shoulders across
            FS.resolveBodies(a, b)
            return a, b
        finally:
            FS.BODIES_SLIP = old

    def testRunningIntoAStandingManStopsYouAndDoesNotMoveHim(self):
        a, b = self._runInto(True)
        self.assertAlmostEqual(b.vxs, 0.0, msg='the man he ran into was carried')
        self.assertLessEqual(a.vxs, 1e-9, msg='he kept going through him')

    def testTheOldLawCarriedHim(self):
        a, b = self._runInto(False)                   # the fixture really is the bulldoze case
        self.assertGreater(b.vxs, 1.0)


class TwoMenSlipPastEachOther(unittest.TestCase):
    def _pass(self, held):
        f, a, b = _pair()
        a.x, a.y, a.vxs, a.vys, a.fx, a.fy = 10.0, 0.0, 6.0, 0.0, 1.0, 0.0
        # b drifts a little toward a's line, so at 0.7 yards apart they are genuinely closing
        # 0.76 yards apart: inside two squared bodies (0.94 along this line), outside two turned (0.61)
        b.x, b.y, b.vxs, b.vys, b.fx, b.fy = 10.3, 0.7, -6.0, -0.5, -1.0, 0.0
        a.currentSpeed = b.currentSpeed = 6.0
        if held:
            a.faceWant, b.faceWant = (1.0, 0.0), (-1.0, 0.0)
        FS.resolveBodies(a, b)
        return a, b

    def testFreeTheyTurnAShoulderAndGoBy(self):
        a, b = self._pass(False)
        self.assertAlmostEqual(b.vys, -0.5, msg='two men turned sideways at 0.7 yards should not touch')
        self.assertAlmostEqual(a.vxs, 6.0)

    def testSquaredTheyMeet(self):
        a, b = self._pass(True)
        self.assertGreater(b.vys, -0.5 + 1e-6, 'two squared men at 0.7 yards did not touch')


if __name__ == '__main__':
    unittest.main()
