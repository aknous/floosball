"""The ball has a height, and `reach` is what answers it.

⚠️ THESE PIN THE THREE FIXES THAT MADE `accuracy` MATTER, and each one is a bug that the
previous fix quietly recreated. A test that only asserts "completions are near 65%" cannot tell
them apart: the receiver being handed the arrival point, the read being clairvoyant, and the
whole miss living in a plane he can simply run to all produce the SAME symptom.
"""
import math
import unittest

import field_state as FS


def _actor(slot='wr1', reach=80.0, hands=80.0, ballSkills=80.0, vision=80.0, x=10.0, y=0.0):
    return FS.Actor(slot=slot, side=FS.OFFENSE, x=x, y=y, reach=reach, hands=hands,
                    ballSkills=ballSkills, vision=vision)


class ReachAnswersHeight(unittest.TestCase):
    def testTheAttributeIsReadAtAll(self):
        """⚠️ `reach` IS A CORE-5 ATTRIBUTE THAT NEITHER ENGINE EVER READ -- generated on every
        player beside speed/power/agility/hands and consumed nowhere."""
        self.assertGreater(FS.reachCeiling(_actor(reach=100.0)),
                           FS.reachCeiling(_actor(reach=60.0)))

    def testABallOverHisHeadIsUncatchable(self):
        """⚠️ STANDING. Since 2026-10-01 he can go up for it (`jumpCeiling`), so a ball over his standing reach is
        a jump with its own landing cost (`test_jump_ball.py`); this pins what he reaches without leaving the ground,
        and that a ball over even his jump still costs him."""
        tall, short = _actor(reach=100.0), _actor(reach=60.0)
        over = FS.reachCeiling(short) + 0.5
        self.assertGreater(FS.catchStretch(short, over, 0.0, jump=False), 0.0,
                           'a ball above his ceiling costs him nothing')
        self.assertLess(FS.catchStretch(tall, over, 0.0, jump=False), FS.catchStretch(short, over, 0.0, jump=False),
                        'reach does not take an overthrow away from a taller man')
        self.assertGreater(FS.catchStretch(short, FS.jumpCeiling(short) + 0.5, 0.0), 0.0,
                           'a ball over his jump costs him nothing')

    def testTheBandIsNotSymmetric(self):
        """A ball at the ankles is caught far more often than one the SAME DISTANCE over the
        helmet -- he can bend and dive, and he cannot jump another foot.

        ⚠️ THE FIRST BUILD HAD THIS BACKWARDS and this is what caught it: the low side was a
        FLAT cost spread over a 0.15-yard window, which works out at 3.67 a yard against the
        high side's 1.30. A fixed penalty on a narrow band always comes out steeper than the
        gradient it is meant to be gentler than."""
        a = _actor()
        off = 0.30
        low = FS.catchStretch(a, FS.REACH_LOW - off, 0.0)
        # standing: going up for it is its own trade, with its own cost on the way down (`jumpLandingCost`)
        high = FS.catchStretch(a, FS.reachCeiling(a) + off, 0.0, jump=False)
        self.assertGreater(low, 0.0)
        self.assertLess(low, high, 'a ball at the shoetops is harder than one over the helmet')

    def testOnTheNumbersCostsNothing(self):
        self.assertEqual(FS.catchStretch(_actor(), FS.THROW_Z_CHEST, 0.0), 0.0)


class TheReadIsNotClairvoyant(unittest.TestCase):
    """⚠️ HANDED THE TRUE LANDING SPOT AT RELEASE, HE ARRIVED 0.00 YARDS FROM IT AT THE MEDIAN,
    so a throw three yards off was caught as cleanly as one on the numbers -- and the fix for
    the caller-side override had quietly recreated exactly that."""

    def _ball(self, seconds):
        return FS.BallInAir(frm='qb', to='wr1', at=(20.0, 4.0), seconds=seconds)

    def testTheErrorShrinksAsTheBallFalls(self):
        a = _actor()
        early = FS._field.distance(FS.perceivedArrival(a, self._ball(1.6), 0.5), (20.0, 4.0))
        late = FS._field.distance(FS.perceivedArrival(a, self._ball(0.2), 0.5), (20.0, 4.0))
        self.assertGreater(early, late, 'a bomb is read as precisely as a slant')

    def testVisionSharpensTheRead(self):
        a = _actor()
        b = self._ball(1.2)
        sharp = FS._field.distance(FS.perceivedArrival(a, b, 1.0), b.at)
        poor = FS._field.distance(FS.perceivedArrival(a, b, 0.0), b.at)
        self.assertLess(sharp, poor, 'vision does no work on the receiving end')

    def testItIsStableAcrossProcesses(self):
        """⚠️ `hash()` IS SALTED PER PROCESS, so the first version resolved the same play
        differently on every run -- a replay must not re-simulate and a fit cannot measure a
        moving target."""
        b = self._ball(1.0)
        seen = {FS.perceivedArrival(_actor(), b, 0.5) for _ in range(5)}
        self.assertEqual(len(seen), 1)
        # and it is a misread, not a jitter he chases: same answer every tick of the same ball
        self.assertNotEqual(FS.perceivedArrival(_actor(slot='wr1'), b, 0.5),
                            FS.perceivedArrival(_actor(slot='wr2'), b, 0.5))


class TheDepthIsReadLate(unittest.TestCase):
    """⚠️ A DEEP BALL'S CARRY IS JUDGED LATE (owner, 2026-12-06/07, `field_state.DEPTH_READ_LATE`). Reading it from the
    release, the man it was thrown to came back under 88% of deep balls thrown 3+ yd short of his path (NFL 45%)."""

    def _setup(self, seconds, slot='wr1', vision=80.0):
        a = _actor(slot=slot, vision=vision, x=10.0, y=0.0)
        a.vxs, a.vys = 7.5, 0.0                          # running straight downfield
        # thrown from (0, 0), coming down 5 yd short of where his run takes him
        land = (10.0 + 7.5 * seconds - 5.0, 0.0)
        b = FS.BallInAir(frm='qb', to='wr1', at=land, seconds=seconds, origin=(0.0, 0.0))
        return a, b

    def testEarlyHeTakesItToBeOnHisPath(self):
        a, b = self._setup(2.0)
        sx, _sy = FS._depthReadLate(a, b, 0.5)
        self.assertAlmostEqual(sx, a.x + a.vxs * b.seconds, places=6)

    def testLateHeReadsTheCarry(self):
        a, b = self._setup(0.2)
        self.assertEqual(FS._depthReadLate(a, b, 0.5), b.at)

    def testADefenderReadsItAsBefore(self):
        a, b = self._setup(2.0, slot='cb1')
        self.assertEqual(FS._depthReadLate(a, b, 0.5), b.at)

    def testVisionReadsItSooner(self):
        a, b = self._setup(FS.DEPTH_READ_SECONDS)
        sharp = FS._field.distance(FS._depthReadLate(a, b, 1.0), b.at)
        poor = FS._field.distance(FS._depthReadLate(a, b, 0.0), b.at)
        self.assertLess(sharp, poor)


class EveryRoleSharesOneVerb(unittest.TestCase):
    """⚠️ BUILDING IT PER ROLE IS HOW THE RECEIVER ENDED UP WITH A CALLER-SIDE OVERRIDE WHILE
    THE CORNER HAD A PHASE -- two mechanisms for one behaviour."""

    def testAllFourBallPlayingRolesUseIt(self):
        import inspect
        want = {'RunRoute', 'CoverMan', 'CoverZone', 'DeepHelp'}
        have = {n for n, c in vars(FS).items()
                if inspect.isclass(c) and issubclass(c, FS.Objective) and c is not FS.Objective
                and 'playTheBall' in inspect.getsource(c)}
        self.assertEqual(want, have & want, f'not sharing the verb: {want - have}')

    def testTheTargetManPlaysItWhereverItIs(self):
        f = FS.FieldState(lineOfScrimmage=0.0)
        f.actors['wr1'] = _actor(x=5.0, y=0.0)
        f.ball = FS.BallInAir(frm='qb', to='wr1', at=(40.0, 20.0), seconds=1.0)
        self.assertIsNotNone(FS.playTheBall(f.actors['wr1'], f, mine=True))

    def testEveryoneElseHasToBeAbleToGetThere(self):
        """Breaking from thirty yards is not a play on the ball, it is running toward one --
        which is what makes hang time a defender's currency."""
        f = FS.FieldState(lineOfScrimmage=0.0)
        d = _actor(slot='cb1', x=5.0, y=0.0, vision=100.0)
        f.actors['cb1'] = d
        f.ball = FS.BallInAir(frm='qb', to='wr1', at=(20.0, 6.0), seconds=0.35)
        self.assertIsNone(FS.playTheBall(d, f), 'he broke on a ball he cannot reach')
        f.ball.seconds = 3.0
        self.assertIsNotNone(FS.playTheBall(d, f), 'hang time buys a deep defender nothing')


if __name__ == '__main__':
    unittest.main()


class TheQuarterbackDecidesHowHardToThrowIt(unittest.TestCase):
    """⚠️ HE HAD NO CHOICE AT ALL, and that is a decision the position is mostly made of
    (owner, 2026-09-06: *"the QB also needs to make a decision on how hard to throw the ball
    and trajectory. the goal is to hit the receiver in stride, not make them stop or slow up to
    catch it."*). `flightSeconds` derived the time from distance and arm strength alone, so
    every throw was a fastball and `armStrength` set a rate rather than an option.
    """

    def _receiver(self, x, y, vx, vy, speed=85.0):
        import field as _f
        a = FS.Actor(slot='wr1', side=FS.OFFENSE, x=x, y=y, speed=speed, agility=80.0)
        top = _f.yardsPerSecond(speed)
        a.currentSpeed = top
        a.vxs, a.vys = vx * top, vy * top
        return a

    def _qb(self, arm=80.0):
        return FS.Actor(slot='qb', side=FS.OFFENSE, x=0.0, y=0.0, armStrength=arm)

    def testAShortThrowGoesOnALine(self):
        r = self._receiver(10.0, 0.0, 1.0, 0.0)
        fastest = FS.flightSeconds(14.0, 80.0)
        self.assertAlmostEqual(FS.chooseFlight(self._qb(), (0.0, 0.0), (14.0, 0.0), r),
                               fastest, delta=0.02)

    def testADeepBallIsLoftedSoHeCanRunUnderIt(self):
        """⚠️ THE ARC IS NOT A SECOND DIAL, it is what is left over when the receiver needs
        longer than the fastest ball takes."""
        r = self._receiver(10.0, 0.0, 1.0, 0.0)
        fastest = FS.flightSeconds(45.0, 80.0)
        self.assertGreater(FS.chooseFlight(self._qb(), (0.0, 0.0), (45.0, 0.0), r),
                           fastest + 0.1)

    def testAWeakArmIsLateOnTheDeepOut(self):
        """The throw where the ball travels far and the route does not -- which is what a weak
        arm actually costs a quarterback, with no rule saying so."""
        r = self._receiver(20.0, 8.0, 0.0, 1.0)
        need = FS.timeToCover(r, 14.0)
        weak = FS.chooseFlight(self._qb(62.0), (0.0, 0.0), (20.0, 22.0), r)
        strong = FS.chooseFlight(self._qb(98.0), (0.0, 0.0), (20.0, 22.0), r)
        self.assertGreater(weak, strong, 'arm strength buys nothing on the throw it should')
        self.assertGreater(weak, need, 'the weak arm was not late')

    def testTimeToCoverInvertsAdvance(self):
        """⚠️ THE TWO MUST NOT DRIFT -- the quarterback's estimate of when the receiver gets
        there has to be the same physics the receiver then runs."""
        r = self._receiver(0.0, 0.0, 1.0, 0.0)
        for d in (3.0, 9.0, 25.0):
            t = FS.timeToCover(r, d)
            covered, _v = FS.advance(r.currentSpeed,
                                     FS.accelerationOf(r.agility, r.power), r.topSpeed, t)
            self.assertAlmostEqual(covered, d, delta=0.05)

    def testHangTimeIsBallistic(self):
        """⚠️ THE FIRST VERSION INVENTED A "LOFTED BALL SPEED" and it cost real accuracy: at
        11 yd/s a 45-yard throw hung **3.9 seconds**, and hang time is the defence's currency,
        so that alone took interceptions 2.36 -> 3.65 with the anticipation model switched
        entirely OFF. A ball maximises its hang at a 45-degree launch."""
        self.assertAlmostEqual(FS.maxHangSeconds(45.0), 2.90, delta=0.06)
        self.assertLess(FS.maxHangSeconds(20.0), FS.maxHangSeconds(45.0))

    def testAtTheLimitOfTheArmItIsALineDriveNotALob(self):
        """Past a point the fastest ball he owns is already slower than a 45-degree lob, so
        there is no lofting decision left to make."""
        r = self._receiver(10.0, 0.0, 1.0, 0.0)
        far = 60.0
        self.assertGreater(FS.flightSeconds(far, 80.0), FS.maxHangSeconds(far))
        self.assertAlmostEqual(FS.chooseFlight(self._qb(), (0.0, 0.0), (far, 0.0), r),
                               FS.flightSeconds(far, 80.0), delta=0.02)
