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
        # five yards out, standing, the ball is past his hands before it is low enough to reach -- unless he is closing
        # on it as it rises (the window is 4.75-5.25 yards on the 42-degree arc; it was 4.5 on the old 48)
        field, ball = self._field((73.0, 0.0))
        self.assertIsNone(FGM.blockedAt(field, ball, 68.0, 0.0))
        field, ball = self._field((73.0, 0.0), vel=(-7.0, 0.0))
        self.assertEqual(FGM.blockedAt(field, ball, 68.0, 0.0), 'd1')


class TheInterior(unittest.TestCase):
    """Interior pressure: the inside men attack the seams and press on both men of one, the line holds its width and
    gives ground, a won rep splits the seam, and the defense's weight rushes inside (2026-10-02)."""

    def _aligned(self, seed=3):
        rng = random.Random(seed)
        k, d, los, hy = FGM.harnessFieldGoal(rng, distance=40.0)
        field = FS.FieldState(lineOfScrimmage=los, rng=rng, hashY=hy)
        FGM.alignFieldGoal(field, k, d, rng)
        return field

    def testTheInsideMenHaveSeamsAndTheEdgeDoesNot(self):
        field = self._aligned()
        self.assertEqual(set(FGM._seamOf(field, -0.7)), {'ls', 'lg1'})
        self.assertEqual(set(FGM._seamOf(field, 1.1)), {'lg2', 'lt2'})
        self.assertEqual(set(FGM._seamOf(field, -2.6)), {'le1', 'lw1'})       # outside the end, inside the wing
        self.assertIsNone(FGM._seamOf(field, 3.2))                            # outside the wing: the edge

    def testTheHeaviestRushInside(self):
        for seed in range(6):
            field = self._aligned(seed)
            rush = [field.get('d%d' % (i + 1)) for i in range(len(FGM.FG_DEFENSE_WIDTHS))]
            masses = [r.mass for r in rush if r is not None]
            self.assertEqual(masses, sorted(masses, reverse=True), seed)
            self.assertEqual(field.get('lg1').body, 'ol')

    def testTheLineGivesGroundButNotWidth(self):
        gave, wide = [], []
        for seed in range(12):
            rng = random.Random(500 + seed)
            k, d, los, hy = FGM.harnessFieldGoal(rng, distance=40.0)
            o = FGM.resolveFieldGoal(k, d, rng, los=los, hashY=hy)
            gave.append(o['lineBack'] - 0.55)                 # the interior line's middle man lines up 0.55 back
            wide += o['vsSide']
        self.assertGreater(sum(gave) / len(gave), 0.1)        # driven back...
        self.assertGreater(sorted(wide)[len(wide) // 2], 0.3)  # ...with the rushers in the seams, not head up

    def testABeatenProtectorGivesWayToTheManWhoBeatHim(self):
        field = FS.FieldState(lineOfScrimmage=50.0)
        g = field.addActor('lg1', FS.OFFENSE, 49.45, -0.9, {}, 80.0)
        r = field.addActor('d1', FS.DEFENSE, 49.0, -0.5, {}, 80.0)
        self.assertIsNone(field._givesWay(g, r))
        field._beaten[('lg1', 'd1')] = FS.SHED_REENGAGE_SECONDS
        self.assertIs(field._givesWay(g, r), g)
        self.assertIs(field._givesWay(r, g), g)

    def testAManThroughHisSeamGoesForTheKick(self):
        job = PU.RushKick()
        job.seam = ('ls', 'lg1')
        field = self._aligned()
        man = field.get('d1')
        self.assertEqual(job.seamContact(man, field), ('ls', 'lg1'))
        job.through = True
        self.assertIsNone(job.seamContact(man, field))


class TheExtraPoint(unittest.TestCase):
    """A try, not a down: from the 15, no spot on a miss, dead when blocked unless the defense scores off it."""

    def testItIsSnappedFromTheFifteen(self):
        rng = random.Random(7)
        k, d, los, hy = FGM.harnessExtraPoint(rng)
        o = FGM.resolveFieldGoal(k, d, rng, los=los, hashY=hy, kind='xp')
        self.assertAlmostEqual(o['distance'], FGM.XP_LINE_TO_GOAL + FGM.HOLD_DEPTH + FGM.POSTS_BEHIND_GOAL, delta=0.2)
        self.assertIn(o['points'], (0, 1))

    def testAMissGivesNobodyTheBall(self):
        for seed in range(40):
            rng = random.Random(100 + seed)
            k, d, los, hy = FGM.harnessExtraPoint(rng)
            o = FGM.resolveFieldGoal(k, d, rng, los=los, hashY=hy, kind='xp')
            self.assertNotIn('spotReal', o, o['outcome'])

    def testABlockedTryIsDeadUnlessTheDefenseScores(self):
        self.assertEqual(FGM._tryOver({'outcome': 'blocked, returned', 'touchdown': True, 'spotReal': 0.0})
                         ['defensePoints'], FGM.XP_DEFENSE_RETURN_POINTS)
        self.assertEqual(FGM._tryOver({'outcome': 'blocked, safety', 'spotReal': 0.0})['defensePoints'],
                         FGM.XP_DEFENSE_SAFETY_POINTS)
        for o in ('blocked, returned', 'blocked, recovered', 'blocked, kicking team recovered', 'blocked, dead'):
            r = FGM._tryOver({'outcome': o, 'touchdown': False, 'spotReal': 40.0})
            self.assertEqual(r['outcome'], 'blocked, try over')
            self.assertEqual(r['defensePoints'], 0)
            self.assertNotIn('spotReal', r)

    def testAFieldGoalStillHasItsSpot(self):
        rng = random.Random(11)
        k, d, los, hy = FGM.harnessFieldGoal(rng, distance=58.0)
        o = FGM.resolveFieldGoal(k, d, rng, los=los, hashY=hy)
        if o['points'] == 0 and not o['outcome'].startswith('blocked'):
            self.assertIn('spotReal', o)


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


class TheFake(unittest.TestCase):
    def _fake(self, seed, kind):
        rng = random.Random(seed)
        kk, dd, los, hy = FGM.harnessFieldGoal(rng, distance=40.0)
        return FGM.resolveFieldGoal(kk, dd, rng, los=los, hashY=hy, fake=kind, ytg=2)

    def testOnlyOnShortYardageAndOnlyIfHeDaresIt(self):
        class Always:
            def random(self):
                return 0.0
        self.assertIsNone(FGM.chooseFake({'boldness': 1.0}, 8, Always()))      # 4th and 8: kick it
        self.assertIsNone(FGM.chooseFake({'boldness': 1.0}, None, Always()))   # not a 4th down
        self.assertEqual(FGM.chooseFake({'boldness': 1.0}, 2, Always()), 'pass')

    def testThePassGoesToAManOutOfTheWingsAndTheRunIsTheHolders(self):
        for seed in range(6):
            o = self._fake(seed, 'pass')
            self.assertTrue(o['outcome'].startswith('fake pass'))
            self.assertIn(o.get('target'), FGM.FG_FAKE_TARGETS)
            r = self._fake(seed, 'run')
            self.assertTrue(r['outcome'].startswith('fake run'))
            self.assertEqual(r.get('carrier'), 'h')

    def testTheEdgeManReadsTheWingLeavingAtOnce(self):
        rng = random.Random(4)
        kk, dd, los, hy = FGM.harnessFieldGoal(rng, distance=40.0)
        seen = {}
        orig = PU.ReadsTheFake.__init__

        def spy(self, before, noticeAt, eligible=(), then=None):
            orig(self, before, noticeAt, eligible=eligible, then=then)
            seen[id(self)] = (noticeAt, then)
        PU.ReadsTheFake.__init__ = spy
        try:
            FGM.resolveFieldGoal(kk, dd, rng, los=los, hashY=hy, fake='pass', ytg=2)
        finally:
            PU.ReadsTheFake.__init__ = orig
        edge = [n for n, t in seen.values() if t is not None]
        rest = [n for n, t in seen.values() if t is None]
        self.assertTrue(edge)
        self.assertLess(max(edge), min(rest))                   # before the kick fails to come


if __name__ == '__main__':
    unittest.main()
