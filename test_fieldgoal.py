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
        # NFL made kicks (bdb_fg.py): 1.2 / 1.6 / 2.3 / 3.0 s to 25 / 33 / 45 / 55 yards, at 0.1 s resolution, timed
        # from the kick event, which comes about 0.09 s before the foot meets the ball
        path = FGM.flight(0.0, 0.0, FGM.kickSpeed(_kicker()), FGM.FG_ANGLE, 0.0)
        for dist, nfl in ((25, 1.2), (33, 1.6), (45, 2.3), (55, 3.0)):
            t = next(p[0] for p in path if p[1] >= dist) + 0.09
            self.assertAlmostEqual(t, nfl, delta=0.15, msg='%d yards in %.2f s' % (dist, t))

    def testAMidRangeKickCrossesUnderSixtyFeet(self):
        # the owner, 2026-11-23: kicks flew far too high (a 33-yarder crossed at 70 ft). Struck true by the median leg
        for dist, lo, hi in ((20.0, 35.0, 55.0), (33.0, 45.0, 60.0), (45.0, 40.0, 58.0)):
            k = _kicker()
            path = FGM.flight(0.0, 0.0, FGM.kickSpeed(k), FGM.launchAngle(k, dist), 0.0)
            ft = FGM.judgeKick(path, dist)[2] * 3.0
            self.assertTrue(lo <= ft <= hi, '%d yards crossed at %.0f ft' % (dist, ft))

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


class TheCurveIsEarly(unittest.TestCase):
    """The sidespin's push goes with the ball's speed and its spin dies away, so the kick bends off the foot and not after
    the posts (owner, 2026-12-07: *"it curved massively after it was already through the uprights"*)."""

    @staticmethod
    def _bends(dist, hook=0.8):
        import math
        path = FGM.flight(0.0, 0.0, FGM.FG_SPEED_AT_77, 38.0, 0.0, hook=hook)
        i = next(k for k, p in enumerate(path) if p[1] >= dist)
        x1, y1 = path[i][1], path[i][2]
        h = math.hypot(x1, y1)
        bow = max((abs(x1 * p[2] - y1 * p[1]) / h for p in path[:i + 1]))
        a = path[i - 5]
        dx, dy = x1 - a[1], y1 - a[2]
        hh = math.hypot(dx, dy)
        after = max((abs(dx * (p[2] - y1) - dy * (p[1] - x1)) / hh for p in path[i:]), default=0.0)
        return bow, after

    def testAShortKickBarelyBendsPastThePosts(self):
        bow, after = self._bends(25)
        self.assertLess(after, 1.0)        # it was 2.2 yd with a constant push

    def testItBendsMostBeforeThePostsOnALongKick(self):
        bow, after = self._bends(45)
        self.assertGreater(bow, after)

    def testA40YardKickBowsAsTheNflFitHadIt(self):
        bow, _ = self._bends(40)
        self.assertAlmostEqual(bow, 0.33, delta=0.05)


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

    def _curve(self, name):
        field = FS.FieldState(lineOfScrimmage=75.0)
        k = _kicker(); k.name = name
        ball, kick = FGM.kickFieldGoal(field, k, 68.0, 0.0, _Still(), wind=(0.0, 0.0))
        p = ball.path
        x1, y1 = p[-1][1] - p[0][1], p[-1][2] - p[0][2]
        off = [((q[2] - p[0][2]) * x1 - (q[1] - p[0][1]) * y1) / math.hypot(x1, y1) for q in p]   # + left of the chord
        return kick, off

    def testAKickerWhoDrawsItBringsItBackFromTheRight(self):
        # the owner, 2026-11-23: real field goals curve. Cy Toe's usual curve is to his left: the ball starts right of the
        # middle and bends back onto it, off the straight line by about what an NFL kick bows (a third to half a yard at
        # this distance, `tools/nfl_reference/bdb_fg_curve.py`), and still goes through dead centre
        kick, off = self._curve('Cy Toe')
        self.assertGreater(FGM.kickerHook(types.SimpleNamespace(name='Cy Toe')), 0.0)
        self.assertEqual(kick['verdict'], 'good')
        self.assertAlmostEqual(kick['atPostsY'], 0.0, delta=0.05)
        self.assertLess(min(off), -0.15, 'it bowed only %.2f yd off the line' % -min(off))
        self.assertGreater(min(off), -0.8, 'it bowed %.2f yd: an NFL kick seldom bows a yard at 42' % -min(off))
        self.assertLess(max(off), 0.05)

    def testAKickerWhoFadesItBendsTheOtherWay(self):
        kick, off = self._curve('Sonny Kester')
        self.assertLess(FGM.kickerHook(types.SimpleNamespace(name='Sonny Kester')), 0.0)
        self.assertEqual(kick['verdict'], 'good')
        self.assertGreater(max(off), 0.15)
        self.assertGreater(min(off), -0.05)

    def testTheUsualCurveIsTheNfls(self):
        # by kicker, the NFL's usual sideways push is a median 0.35 yd/s^2 and 0.84 at most of nine in ten, and only 17 of
        # 46 kickers curve it to their left (`bdb_fg_curve.py`): a golf ball's hook it is not
        hooks = [FGM.kickerHook(types.SimpleNamespace(name='Kicker %d' % i)) for i in range(400)]
        mags = sorted(abs(h) for h in hooks)
        self.assertTrue(0.25 <= mags[200] <= 0.55, mags[200])
        self.assertLessEqual(mags[-1], 0.85)
        self.assertTrue(0.25 <= sum(h > 0 for h in hooks) / 400 <= 0.5)

    def testACurveDoesNotMissForHim(self):
        # he allows for his own spin, so the curve leaves where the kick goes alone: the straight kick's verdict and
        # crossing, struck the same, within a few inches
        was = FGM.FG_HOOK_ENABLED
        try:
            for dist_to_posts in (25.0, 40.0, 55.0):
                hold = FS.GOAL_LINE + FGM.POSTS_BEHIND_GOAL - dist_to_posts
                got = {}
                for on in (False, True):
                    FGM.FG_HOOK_ENABLED = on
                    k = _kicker(); k.name = 'Sonny Kester'
                    got[on] = FGM.kickFieldGoal(FS.FieldState(lineOfScrimmage=75.0), k, hold, 0.0, _Still(), wind=(0.0, 0.0))[1]
                self.assertEqual(got[False]['verdict'], got[True]['verdict'], dist_to_posts)
                self.assertAlmostEqual(got[False]['atPostsY'], got[True]['atPostsY'], delta=0.1)
                self.assertAlmostEqual(got[False]['atPostsZ'], got[True]['atPostsZ'], delta=0.15)
        finally:
            FGM.FG_HOOK_ENABLED = was

    def testAWorseKickerControlsHisCurveLess(self):
        # the owner, 2026-11-23: how well he controls the curve is his accuracy; a bad strike hooks or slices hard
        def spread(acc):
            rng, got = random.Random(5), []
            for _ in range(300):
                k = _kicker(acc=acc); k.name = 'Sonny Kester'
                got.append(FGM.kickFieldGoal(FS.FieldState(lineOfScrimmage=75.0), k, 68.0, 0.0, rng, wind=(0.0, 0.0))[1]['hook'])
            m = sum(got) / len(got)
            return math.sqrt(sum((h - m) ** 2 for h in got) / len(got)), m
        wild, usual = spread(60.0)
        tight, _ = spread(98.0)
        self.assertGreater(wild, 2.0 * tight, 'spin sd %.2f at accuracy 60, %.2f at 98' % (wild, tight))
        self.assertAlmostEqual(usual, FGM.kickerHook(types.SimpleNamespace(name='Sonny Kester')), delta=0.15)

    def testTheSameMishitBendsALongKickFurther(self):
        # aimed for his usual spin, a strike with more: off at the posts by far more from 55 yards than from 25
        k = _kicker()
        off = {}
        for d in (25.0, 55.0):
            ang, v, hook = FGM.launchAngle(k, d), FGM.kickSpeed(k), 1.5
            allow, more = FGM.aimForHook(0.0, 0.0, d, 0.0, v, ang, hook)
            off[d] = FGM.judgeKick(FGM.flight(0.0, 0.0, v + more, ang, allow, hook=hook + 0.8), d, 0.0)[1]
        self.assertGreater(off[25.0], 0.0)
        self.assertGreater(off[55.0], 3.0 * off[25.0], off)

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
        # five and a half yards out, standing, the ball is past his hands before it is low enough to reach -- unless he
        # is closing on it as it rises (four and a half until the arc came down, 2026-11-23)
        field, ball = self._field((73.5, 0.0))
        self.assertIsNone(FGM.blockedAt(field, ball, 68.0, 0.0))
        field, ball = self._field((73.5, 0.0), vel=(-7.0, 0.0))
        self.assertEqual(FGM.blockedAt(field, ball, 68.0, 0.0), 'd1')

    def _odds(self, rusherAt, vel=(0.0, 0.0), share=0.3, n=4000):
        field, ball = self._field(rusherAt, vel)
        rng = random.Random(3)
        return sum(FGM.blockedAt(field, ball, 68.0, 0.0, rng=rng, share=share) == 'd1' for _ in range(n)) / n

    def testAFingertipIsRarelyABlock(self):
        # the owner, 2026-11-23: dice may fit the outcome. A man who can only get his fingertips to it (standing, four
        # and a half yards out, the ball over him) blocks it about one time in ten; the same man coming at it, far more
        _t, _s, square = PU.blockChances(*self._field((72.5, 0.0)))[0]
        self.assertLess(square, 0.2)
        self.assertAlmostEqual(self._odds((72.5, 0.0)), FGM.FG_BLOCK_CLEAN * square, delta=0.03)   # (refit 2026-12-07)
        self.assertGreater(self._odds((72.5, 0.0), vel=(-7.0, 0.0)), 2.0 * self._odds((72.5, 0.0)))

    def testALongTryIsBlockedMoreOften(self):
        # the NFL blocks 2.6% from 50+ against 0.4% under 30, more than the flight explains: the same chance is worth
        # more at the end of his range (`FG_BLOCK_STRAIN`)
        self.assertEqual(FGM.blockStrain(0.3), 1.0)
        self.assertGreater(FGM.blockStrain(0.6), 1.0)
        self.assertEqual(FGM.blockStrain(0.9), FGM.FG_BLOCK_STRAIN[2])
        self.assertGreater(self._odds((72.5, 0.0), share=0.9), 2.0 * self._odds((72.5, 0.0), share=0.3))

    def testAManAtTheFootIsNotAlwaysABlock(self):
        # a man who split his seam and stands at the ball as it is struck blocked every time; the NFL's blockers are a
        # median 4.2 yards out and few are that close (`FG_BLOCK_AT_FOOT`)
        t, _s, _q = PU.blockChances(*self._field((69.5, 0.0)))[0]
        self.assertLessEqual(t, FGM.FG_BLOCK_FOOT_SECONDS)
        self.assertAlmostEqual(self._odds((69.5, 0.0)), FGM.FG_BLOCK_AT_FOOT, delta=0.03)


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
