"""Field goals on the physical field (`fieldgoal.py`).

The kick is a ball with drag, judged at the posts; the block is geometry against a rusher still coming. These pin the
behaviors, not the league's make rates (those are the harness's: `fgcheck`)."""
import logging
import math
import random
import sys
import types
import unittest

sys.path.insert(0, '.')
logging.disable(logging.CRITICAL)

import field_state as FS
import fieldgoal as FGM
import punt as PU


class _Still:
    """An rng whose every error is zero: a kick struck exactly as meant."""
    def gauss(self, mu, sd):
        return mu

    def random(self):
        return 0.5

    def choice(self, seq):
        return seq[0]


def _kicker(leg=77.0, acc=82.0, skills=()):
    return types.SimpleNamespace(slot='k', legStrength=leg, accuracy=acc, skills=set(skills), x=0.0, y=0.0)


class TheFlight(unittest.TestCase):
    def testTheAirTakesSpeedOffItAsTheNflSays(self):
        # NFL made kicks (bdb_fg.py): 1.2 / 1.6 / 2.3 / 3.0 s to 25 / 33 / 45 / 55 yards, at 0.1 s resolution
        path = FGM.flight(0.0, 0.0, FGM.kickSpeed(_kicker()), FGM.FG_ANGLE, 0.0)
        for dist, nfl in ((25, 1.2), (33, 1.6), (45, 2.3), (55, 3.0)):
            t = next(p[0] for p in path if p[1] >= dist)
            self.assertAlmostEqual(t, nfl, delta=0.15, msg='%d yards in %.2f s' % (dist, t))

    def testWithoutDragItWouldNotSlow(self):
        saved = FGM.FG_DRAG
        try:
            FGM.FG_DRAG = 0.0
            path = FGM.flight(0.0, 0.0, 30.0, 40.0, 0.0)
        finally:
            FGM.FG_DRAG = saved
        v0 = (path[1][1] - path[0][1]) / (path[1][0] - path[0][0])
        mid = len(path) // 2
        v1 = (path[mid + 1][1] - path[mid][1]) / (path[mid + 1][0] - path[mid][0])
        self.assertAlmostEqual(v0, v1, places=3)

    def testAWindAcrossCarriesItMoreTheLongerItFlies(self):
        drift = []
        for dist in (25, 50):
            path = FGM.flight(0.0, 0.0, FGM.kickSpeed(_kicker()), FGM.FG_ANGLE, 0.0, wind=(0.0, 3.0))
            drift.append(next(p[2] for p in path if p[1] >= dist))
        self.assertGreater(drift[0], 0.0)
        self.assertGreater(drift[1], 3.0 * drift[0], 'drift should grow faster than the distance')


class ThePosts(unittest.TestCase):
    def _path(self, y, z):
        return [(0.0, 0.0, 0.0, 0.3), (1.0, 50.0, y, z)]

    def testDeadCenterOverTheBarIsGood(self):
        self.assertEqual(FGM.judgeKick(self._path(0.0, 5.0), 40.0)[0], 'good')

    def testWideIsWideOnTheSideItWent(self):
        self.assertEqual(FGM.judgeKick(self._path(6.0, 5.0), 50.0)[0], 'wide left')
        self.assertEqual(FGM.judgeKick(self._path(-6.0, 5.0), 50.0)[0], 'wide right')

    def testUnderTheBarIsShort(self):
        self.assertEqual(FGM.judgeKick(self._path(0.0, 2.0), 50.0)[0], 'short')

    def testCloseToAnUprightHitsIt(self):
        y = FGM.UPRIGHT_HALF + 0.05
        self.assertEqual(FGM.judgeKick(self._path(y, 5.0), 50.0)[0], 'upright')
        self.assertEqual(FGM.judgeKick(self._path(y - 0.1, 5.0), 50.0)[0], 'good')

    def testTheMiddleOfTheUprightsIsWhereThePostsAre(self):
        # from a hash the ball is at y = 0 and the posts at -hashY (`FS.sidelines`)
        self.assertEqual(FGM.judgeKick(self._path(-3.0, 5.0), 50.0, postsY=-3.0)[0], 'good')
        self.assertEqual(FGM.judgeKick(self._path(0.0, 5.0), 50.0, postsY=-3.5)[0], 'wide left')


class TheLeg(unittest.TestCase):
    def testTheMedianLegReachesAboutSixty(self):
        # the typical kick the NFL's ground tracks and landings give (bdb_fg_flight.py, bdb_fg_landing.py) clears the
        # bar from about 62 yards; short misses only start to matter past 55
        self.assertAlmostEqual(FGM.kickRange(_kicker(77.0)), 62.0, delta=2.0)

    def testMoreLegMoreRange(self):
        self.assertLess(FGM.kickRange(_kicker(55.0)) + 5.0, FGM.kickRange(_kicker(99.0)))

    def testLongRangeIsAboutFourYards(self):
        gain = FGM.kickRange(_kicker(77.0, skills=('long_range',))) - FGM.kickRange(_kicker(77.0))
        self.assertAlmostEqual(gain, 4.0, delta=1.5)


class TheKick(unittest.TestCase):
    def testFromTheHashAKickStruckTrueIsGood(self):
        for hashY in (-3.08, 0.0, 3.08):
            field = FS.FieldState(lineOfScrimmage=75.0, hashY=hashY)
            ball, kick = FGM.kickFieldGoal(field, _kicker(), 68.0, 0.0, _Still(), wind=(0.0, 0.0))
            self.assertEqual(kick['verdict'], 'good', 'hash %.2f: %s' % (hashY, kick))
            self.assertAlmostEqual(kick['atPostsY'], 0.0, delta=0.05)

    def testTheBallOnTheFieldFliesTheDragPath(self):
        field = FS.FieldState(lineOfScrimmage=75.0)
        ball, kick = FGM.kickFieldGoal(field, _kicker(), 68.0, 0.0, _Still(), wind=(0.0, 0.0))
        mid = ball.path[len(ball.path) // 2]
        x, y, z = ball.posAt(mid[0])
        self.assertAlmostEqual(x, mid[1], places=4)
        self.assertAlmostEqual(z, mid[3], places=4)


class TheBlock(unittest.TestCase):
    def testALayoutIsLowAndALeapIsNarrow(self):
        a = types.SimpleNamespace(reach=80, agility=80, power=80, ballSkills=80, hands=80)
        low, high = PU.blockReach(a, 0.8), PU.blockReach(a, FS.reachCeiling(a))
        self.assertAlmostEqual(low, FS.layoutReach(a))
        self.assertAlmostEqual(high, FS.standingCatchReach(a))
        self.assertEqual(PU.blockReach(a, FS.jumpCeiling(a) + 0.1), 0.0)

    def _field(self, rusherAt, vel=(0.0, 0.0)):
        field = FS.FieldState(lineOfScrimmage=75.0)
        r = field.addActor('d1', FS.DEFENSE, rusherAt[0], rusherAt[1], {}, 80.0)
        r.objective = PU.RushKick()
        r.vxs, r.vys = vel
        ball, _kick = FGM.kickFieldGoal(field, _kicker(), 68.0, 0.0, _Still(), wind=(0.0, 0.0))
        return field, ball

    def testAManInItsPathBlocksIt(self):
        field, ball = self._field((69.5, 0.0))
        self.assertEqual(FGM.blockedAt(field, ball, 68.0, 0.0), 'd1')

    def testAManBesideItDoesNot(self):
        field, ball = self._field((70.0, 3.0))
        self.assertIsNone(FGM.blockedAt(field, ball, 68.0, 0.0))

    def testAManStillComingCanGetThere(self):
        # four and a half yards out, standing, the ball is past his hands before it is low enough to reach -- unless he
        # is closing on it as it rises
        field, ball = self._field((72.5, 0.0))
        self.assertIsNone(FGM.blockedAt(field, ball, 68.0, 0.0))
        field, ball = self._field((72.5, 0.0), vel=(-7.0, 0.0))
        self.assertEqual(FGM.blockedAt(field, ball, 68.0, 0.0), 'd1')


class ThePlay(unittest.TestCase):
    def testItIsAPlay(self):
        ends = set()
        for seed in range(10):
            rng = random.Random(9000 + seed)
            k, d, los, hy = FGM.harnessFieldGoal(rng, distance=35.0)
            o = FGM.resolveFieldGoal(k, d, rng, los=los, hashY=hy)
            ends.add(o['outcome'])
            self.assertIn(o['points'], (0, 3))
            self.assertAlmostEqual(o['operation'], FGM.FG_OPERATION_SECONDS, delta=0.06)
        self.assertIn('good', ends)

    def testTheSameSeedIsTheSameKick(self):
        def one():
            rng = random.Random(4242)
            k, d, los, hy = FGM.harnessFieldGoal(rng)
            return FGM.resolveFieldGoal(k, d, rng, los=los, hashY=hy)['outcome']
        self.assertEqual(one(), one())


if __name__ == '__main__':
    unittest.main()
