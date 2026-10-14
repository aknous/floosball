"""The runner's forecast of a defender, made honest (2026-10-09, the sidestep at contact).

A hand is a chance, not the end of the line (`value.HANDS_ODDS`); a torn-off hand comes again (`HANDS_MISS_*`); a
defender answers a change at his next look (`football_skills.owedReaction`); the runner plans at the speed he will run
with a man in front of him (`SETUP_IN_PLAN`)."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import football_skills as SK
import forecast as F
import value as V


def _mover(x, y, vx, vy, reaction=0.0):
    return F.Mover(x=x, y=y, vx=vx, vy=vy, top=10.0, launch=14.0, grip=8.0, reaction=reaction)


class CarryForecast(unittest.TestCase):
    def testAHandIsAChanceAndABodyIsTheTackle(self):
        car = _mover(0.0, 0.0, 5.0, 0.0)
        fld = V.Field(goalX=40.0, halfWidth=26.0)
        # standing a little over a yard to the side of the runner's line, too slow to get his body across in time
        d = F.Mover(x=3.0, y=1.15, vx=0.0, vy=0.0, top=10.0, launch=1.0, grip=1.0, reaction=0.3)
        old = V.lineValue(car, 0.0, [d], fld, reaches=[1.25])
        new = V.lineValue(car, 0.0, [d], fld, reaches=[1.25], bodies=[FS.BODY_ON_YARDS])
        self.assertEqual(old.ends, 'met')
        self.assertEqual(new.ends, 'hands')
        self.assertGreater(new.yards, old.yards)
        # straight at him, his body gets there: the tackle either way
        d0 = F.Mover(x=3.0, y=0.0, vx=0.0, vy=0.0, top=10.0, launch=14.0, grip=8.0, reaction=0.0)
        self.assertEqual(V.lineValue(car, 0.0, [d0], fld, reaches=[1.25], bodies=[FS.BODY_ON_YARDS]).ends, 'met')

    def testATornOffHandComesAgain(self):
        # the engine's own numbers, mirrored in the pure module
        self.assertAlmostEqual(V.HANDS_MISS_FRONT_SECONDS, FS.SHED_RECOVERY_SECONDS)
        self.assertAlmostEqual(V.HANDS_MISS_BEHIND_SECONDS, FS.GET_UP_SECONDS)
        # a slow runner going past a man who met him from in front: regathered, he gets his body on him after all
        car = _mover(0.0, 0.0, 2.0, 0.0)
        pts = V.path(car, 0.0)
        d = _mover(3.5, 1.1, -1.0, 0.0)      # in front of where he grabs, whatever the path's step
        h = next(i for i, (t, x, y) in enumerate(pts) if x >= 3.0)
        self.assertIsNotNone(V._rejoin(d, pts, h, FS.BODY_ON_YARDS))

    def testADefenderAnswersAChangeAtHisNextLook(self):
        self.assertAlmostEqual(SK.owedReaction(0.4), 0.2)            # half a reaction, on average
        self.assertAlmostEqual(SK.owedReaction(0.4, 0.4), 0.0)       # he has looked since
        self.assertLess(SK.owedReaction(0.4, 0.2), SK.owedReaction(0.4, 0.1))
        was = SK.REACTION_BY_PHASE
        SK.REACTION_BY_PHASE = False
        try:
            self.assertAlmostEqual(SK.owedReaction(0.4, 0.1), 0.3)   # the whole reaction, less what he has seen
        finally:
            SK.REACTION_BY_PHASE = was

    def testHisVisionReadsTheManComingAtHimBreakingDown(self):
        # a defender eight yards off, coming at him: read as he really comes, he is slower to a spot to the runner's side
        d = F.Mover(x=8.0, y=0.0, vx=-3.0, vy=0.0, top=10.0, launch=14.0, grip=8.0, reaction=0.2)
        cap = 8.0 * SK.CUT_TURN_SECONDS / SK.TACKLE_SQUARE_RADIANS
        plain = F.reachTime(d, 1.0, 2.5, FS.BODY_ON_YARDS)
        self.assertAlmostEqual(V.approachReach(d, 1.0, 2.5, FS.BODY_ON_YARDS, None), plain)
        read = V.approachReach(d, 1.0, 2.5, FS.BODY_ON_YARDS, (cap, -1.0, 0.0, SK.TACKLE_CLOSE_YARDS, 1.0))
        half = V.approachReach(d, 1.0, 2.5, FS.BODY_ON_YARDS, (cap, -1.0, 0.0, SK.TACKLE_CLOSE_YARDS, 0.5))
        self.assertGreater(read, plain)
        self.assertAlmostEqual(half, plain + 0.5 * (read - plain))
        # vision is how much of it he reads
        class _A:
            vision = 60.0
        self.assertAlmostEqual(SK.anticipation(_A()), 0.0)
        _A.vision = 100.0
        self.assertAlmostEqual(SK.anticipation(_A()), 1.0)

    def testHePlansAtTheSpeedHeWillRun(self):
        f = FS.FieldState(30.0).align()
        rb = f.get('rb')
        rb.x, rb.y, rb.vxs, rb.vys = 40.0, 0.0, 6.0, 0.0
        f.ballCarrier = 'rb'
        for a in f.side(FS.DEFENSE):
            a.x, a.y = 10.0, 25.0                           # out of his way
        carry = SK.Carry()
        pic = FS.Picture(f, rb)
        self.assertIsNone(carry._setUpCap(rb, pic))
        s = f.get('s')
        s.x, s.y = 46.0, 0.5                               # a man in front of him
        pic = FS.Picture(f, rb)
        cap = carry._setUpCap(rb, pic)
        self.assertIsNotNone(cap)
        self.assertLess(cap, rb.topSpeed)
        # a man in front stops him speeding up; it does not slow him (`SETUP_HOLDS`, the NFL's runners hold their speed)
        self.assertAlmostEqual(cap, 6.0)
        was = SK.SETUP_HOLDS
        SK.SETUP_HOLDS = False
        try:
            self.assertLess(carry._setUpCap(rb, pic), 6.0)       # the old cap braked him to his cut speed
        finally:
            SK.SETUP_HOLDS = was


if __name__ == '__main__':
    unittest.main()
