"""Momentum has a direction, and that is what makes a ball behind a receiver hard.

⚠️ FOR MOST OF THIS BUILD IT DID NOT. `currentSpeed` was a scalar and every step went straight
at the target, so a player could REVERSE AT A STROKE -- the facing model charged him speed for
having his hips wrong, and then he glided backwards at 45% of top gear without ever passing
through zero.

⚠️ THE SYMPTOM WAS THAT THE HARDEST THROW IN FOOTBALL WAS THE EASIEST TO CATCH. Measured on a
receiver at full stride with a one-second flight, a ball SIX YARDS BEHIND him arrived 0.12
yards away while one on the path he was already running arrived 2.25 away.

⚠️ AND THE RULE IS RELATIVE TO HIS OWN AXES, NOT THE FIELD'S (owner, 2026-09-06): *"it really
all depends on receiver momentum vectors ... balls thrown horizontally off target the receiver
can track to more easily."* A miss ALONG his path is expensive and a miss ACROSS it is cheap,
whichever way down the field he happens to be running.
"""
import unittest

import field as _f
import field_state as FS


def _runner(speed=85.0, agility=80.0, reach=80.0, ux=1.0, uy=0.0):
    """A receiver at full stride, moving and facing along (ux, uy)."""
    a = FS.Actor(slot='wr1', side=FS.OFFENSE, x=0.0, y=0.0, speed=speed, agility=agility,
                 vision=100.0, reach=reach, hands=80.0)
    top = _f.yardsPerSecond(speed)
    a.currentSpeed = top
    a.vxs, a.vys = ux * top, uy * top
    a.fx, a.fy = ux, uy
    return a, top


def _chase(at, flight=1.0, **kw):
    """Put a ball at `at`, let him track it for the flight, return (gap, difficulty)."""
    a, _top = _runner(**kw)
    f = FS.FieldState(lineOfScrimmage=0.0)
    f.actors['wr1'] = a
    f.ball = FS.BallInAir(frm='qb', to='wr1', at=at, seconds=flight)
    dt = flight / 12.0
    for _ in range(12):
        t = FS.playTheBall(a, f, mine=True)
        if t:
            a.moveToward(t, dt / _f.ROUND_SECONDS)
        f.ball.seconds -= dt
    gap = FS._field.distance(a.pos, f.ball.at)
    return gap, FS.catchStretch(a, 1.2, gap)


class HeCannotReverseAtAStroke(unittest.TestCase):
    def testHeCarriesOnForwardWhileBraking(self):
        """⚠️ THE TELL IS THE FIRST STEP. Under the scalar model he was already travelling
        backwards 0.1s after being asked to, having never passed through zero."""
        a, _ = _runner()
        start = a.x
        a.moveToward((-20.0, 0.0), 0.1)
        self.assertGreater(a.x, start, 'he reversed without killing his momentum')

    def testStoppingTakesRealTime(self):
        a, top = _runner()
        secs, elapsed = 0.0, 0.0
        while a.currentSpeed > 0.5 and elapsed < 4.0:
            a.moveToward((-50.0, 0.0), 0.1)
            elapsed += 0.1 * _f.ROUND_SECONDS
        self.assertGreater(elapsed, 0.4, 'he stopped from full stride almost instantly')
        self.assertGreater(a.x, 0.5, 'braking cost him no ground')

    def testBrakingIsHarderThanLaunching(self):
        """⚠️ STOPPING IS NOT ACCELERATING IN REVERSE -- real athletes brake harder than they
        launch, and without the split every cut in the sim goes soft."""
        self.assertGreater(FS.MOMENTUM_DECEL_MULT, 1.0)


class TheMissDecomposesOnHisOwnAxes(unittest.TestCase):
    """Owner's rule, 2026-09-06. Along his path is expensive; across it is cheap."""

    def testBehindIsHarderThanLongByTheSameDistance(self):
        _g, behind = _chase((-3.0, 0.0))
        _g, long_ = _chase((12.0, 0.0))     # he is 9 yd from the spot either way
        self.assertGreater(behind, long_,
                           'coming back costs no more than running on')

    def testAcrossIsCheaperThanAlong(self):
        """*"Balls thrown horizontally off target the receiver can track to more easily"* --
        he can redirect while still moving, where a ball long is one he is already at top
        speed toward and simply cannot gain on."""
        _g, wide = _chase((9.0, 4.0))
        _g, long_ = _chase((13.0, 0.0))
        self.assertLess(wide, long_, 'a lateral miss costs as much as an equal one downfield')

    def testItIsRelativeToHisTravelNotTheField(self):
        """A crossing receiver's 'behind' is sideways on the field, and it must still be the
        expensive direction."""
        down, _ = _chase((-3.0, 0.0), ux=1.0, uy=0.0)
        across, _ = _chase((0.0, -3.0), ux=0.0, uy=1.0)
        self.assertAlmostEqual(down, across, delta=0.5)

    def testAThrowOnTheMoneyCostsNothing(self):
        top = _f.yardsPerSecond(85.0)
        _g, easy = _chase((top, 0.0))
        self.assertEqual(easy, 0.0)


class TheAttributesCarryTheMiss(unittest.TestCase):
    def testSpeedCarriesAnOverthrow(self):
        _g, slow = _chase((13.0, 0.0), speed=65.0)
        _g, fast = _chase((13.0, 0.0), speed=95.0)
        self.assertLess(fast, slow, 'speed does not run an overthrow down')

    def testAgilityCarriesTheComeBack(self):
        _g, stiff = _chase((-3.0, 0.0), agility=62.0)
        _g, quick = _chase((-3.0, 0.0), agility=98.0)
        self.assertLess(quick, stiff, 'agility does not help him get back')


class ScalingSpeedMustScaleTheVector(unittest.TestCase):
    """⚠️ A BARE `currentSpeed *= x` IS A SILENT NO-OP UNDER MOMENTUM -- the vector is the
    state, so the magnitude is recomputed from it before the assignment is ever used. Three
    live sites did exactly that and would have stopped working without a word."""

    def testScaleSpeedMovesBoth(self):
        a, top = _runner()
        a.scaleSpeed(0.5)
        self.assertAlmostEqual(a.currentSpeed, top * 0.5, places=6)
        self.assertAlmostEqual(FS._m.hypot(a.vxs, a.vys), top * 0.5, places=6)

    def testNoSiteScalesTheScalarAlone(self):
        import re
        src = open('field_state.py').read()
        bad = [l.strip() for l in src.splitlines()
               if re.search(r'\.currentSpeed\s*(\*=|=\s*min\()', l)
               and 'self.currentSpeed' not in l
               and not l.lstrip().startswith('#')
               and '`' not in l]        # prose in a docstring is not a call site
        self.assertEqual(bad, [], f'these bypass scaleSpeed/setSpeed: {bad}')


if __name__ == '__main__':
    unittest.main()


class OutcomesComeFromGeometry(unittest.TestCase):
    """⚠️ OWNER'S STANDING RULE, 2026-09-06: *"these outcomes should all be emergent from the
    physics we're implementing, not something we have to hard code."* Two things stopped being
    league constants because of it -- how far a man can reach, and whether he is looking at the
    ball."""

    def testTheCatchEnvelopeIsHisOwnReach(self):
        short = FS.Actor(slot='a', side=FS.OFFENSE, x=0, y=0, reach=60.0)
        tall = FS.Actor(slot='b', side=FS.OFFENSE, x=0, y=0, reach=100.0)
        self.assertGreater(FS.catchRadius(tall), FS.catchRadius(short),
                           'every player in the league has the same catching envelope')

    def testABackTurnedDefenderCannotIntercept(self):
        """He can get a hand to it; catching it needs him turned. The break-up / interception
        split falls out of the same geometry that decided he was there."""
        d = FS.Actor(slot='cb', side=FS.DEFENSE, x=0.0, y=0.0)
        d.fx, d.fy = 1.0, 0.0
        self.assertEqual(FS.squareToBall(d, (5.0, 0.0)), 1.0)
        self.assertEqual(FS.squareToBall(d, (-5.0, 0.0)), 0.0)
        self.assertAlmostEqual(FS.squareToBall(d, (0.0, 5.0)), 0.5, places=6)

    def testSquareMeansFacingTheBallNotTheSpot(self):
        """⚠️ A CORNER RUNNING TO WHERE A DEEP BALL LANDS IS NOT SQUARE TO IT (2026-09-25). Facing
        the arrival point read a man sprinting downfield under a throw coming over his back as
        fully square -- deep picks had a median squareness of 0.94, turned corners included."""
        d = FS.Actor(slot='cb', side=FS.DEFENSE, x=0.0, y=0.0)
        d.fx, d.fy = 1.0, 0.0                       # running downfield
        spotAhead = (5.0, 0.0)                      # the ball comes down in front of him...
        overHisBack = (-1.0, 0.0)                   # ...thrown from behind him
        self.assertEqual(FS.squareToBall(d, spotAhead, overHisBack), 0.0)
        d.fx, d.fy = -1.0, 0.0                      # a safety facing the quarterback
        self.assertEqual(FS.squareToBall(d, (-5.0, 0.0), overHisBack), 1.0)

    def testTheTrailingDefenderIsClosestToABallThrownBehind(self):
        """⚠️ NOTHING IS WRITTEN FOR THIS. Owner's prediction -- *"a ball thrown behind a
        receiver on a crossing route might end up in the hands of the trailing defender"* --
        and it falls out because both men share `playTheBall`, `catchStretch` and the same
        physics, so the corner is simply the man the ball was thrown toward. Per-role behaviour
        would have had to hard-code it."""
        top = _f.yardsPerSecond(85.0)
        f = FS.FieldState(lineOfScrimmage=0.0)
        wr = FS.Actor(slot='wr1', side=FS.OFFENSE, x=12.0, y=0.0, speed=85.0, vision=100.0)
        cb = FS.Actor(slot='cb1', side=FS.DEFENSE, x=12.0, y=-2.5, speed=85.0, vision=100.0)
        for a in (wr, cb):                       # both crossing, the corner in trail
            a.currentSpeed = top
            a.vxs, a.vys = 0.0, top
            a.fx, a.fy = 0.0, 1.0
        f.actors['wr1'], f.actors['cb1'] = wr, cb
        flight = 0.9
        f.ball = FS.BallInAir(frm='qb', to='wr1', at=(12.0, -2.0), seconds=flight)
        dt = flight / 12.0
        for _ in range(12):
            for a in (wr, cb):
                t = FS.playTheBall(a, f, mine=(a is wr))
                if t:
                    a.moveToward(t, dt / _f.ROUND_SECONDS)
            f.ball.seconds -= dt
        dR = FS._field.distance(wr.pos, f.ball.at)
        dD = FS._field.distance(cb.pos, f.ball.at)
        self.assertLess(dD, dR, 'the trailing corner is not closer to a ball thrown behind')


class HeCatchesItInStride(unittest.TestCase):
    """⚠️ OWNER, 2026-09-06: *"receivers need to preserve momentum as best they can, run
    through the catch and then head upfield for YAC."*

    ⚠️ THE FIRST ATTEMPT AT THIS TURNED THE ARRIVE CLAMP OFF AND MEASURED BADLY -- completions
    62.4 -> 42.3, interceptions 2.07 -> 6.46 -- because without a clamp he reaches the spot
    EARLY and keeps going, ending FURTHER from the ball than if he had waited.

    ⚠️ THE CLAMP'S FAULT WAS ITS DEADLINE, NOT ITS EXISTENCE. `d / seconds` paced him to arrive
    within THIS TICK, so a man already on the spot needed a speed of nearly zero and braked to
    a stop. The ball is the only target on the field that says WHEN it will be there, and that
    is what makes the timing expressible.
    """

    def _catch(self, landing, flight=1.0, sp=85.0):
        f = FS.FieldState(lineOfScrimmage=0.0)
        a, top = _runner(speed=sp)
        f.actors['wr1'] = a
        f.ball = FS.BallInAir(frm='qb', to='wr1', at=(landing, 0.0), seconds=flight)
        dt = flight / 12.0
        for _ in range(12):
            t = FS.playTheBall(a, f, mine=True)
            if t:
                a.moveToward(t, dt / _f.ROUND_SECONDS, arrive=True,
                             pace=max(f.ball.seconds, 1e-6))
            f.ball.seconds -= dt
        return FS._field.distance(a.pos, f.ball.at), a.currentSpeed, top

    def testABallOnTheMoneyIsCaughtAtFullSpeed(self):
        top = _f.yardsPerSecond(85.0)
        gap, speed, top = self._catch(top)
        self.assertLess(gap, 0.5, 'he did not get there')
        self.assertGreater(speed / top, 0.9, 'he braked into a catch he was running onto')

    def testHeThrottlesForAShortOneRatherThanOverrunIt(self):
        _gap, fast, top = self._catch(_f.yardsPerSecond(85.0))
        gap, slow, _top = self._catch(4.0)
        self.assertLess(slow, fast, 'he ran through a ball thrown short of him')
        self.assertLess(gap, 0.5, 'throttling cost him the ball')

    def testTheObjectiveIsWhatKnowsTheDeadline(self):
        """It is a `pace` on the objective, not a special case in the mover -- the movement
        model cannot know that this particular target arrives at a particular time."""
        r = FS.RunRoute.__dict__.get('pace')
        self.assertIsNotNone(r, 'RunRoute no longer declares its deadline')
