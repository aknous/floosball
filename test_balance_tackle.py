"""A tackle works on the carrier's balance (owner, 2026-10-08, `BALANCE_TACKLE`).

The hold's pull loads his balance against `carrierBalance`; the hit jolts it by the velocity it forced on him; held, a
slip is a fall; the knock-down dice roll is retired wherever the meter is on."""
import logging
import math
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


class _Rng:
    def random(self):
        return 0.999                         # no grip ever breaks: only his balance can end it


def _held(lev=0.5):
    f = FS.FieldState(30.0).align()
    rb = f.get('rb')
    rb.x, rb.y = 40.0, 0.0
    rb.vxs, rb.vys, rb.currentSpeed = 6.0, 0.0, 6.0
    rb.heldV = (6.0, 0.0)
    f.ballCarrier = 'rb'
    for a in f.side(FS.DEFENSE):
        a.x, a.y = 10.0, 25.0
    s = f.get('s')
    s.x, s.y = rb.x - 0.9, rb.y
    s.vxs, s.vys, s.currentSpeed = 6.0, 0.0, 6.0
    s.wrapping = 'rb'
    s.gripHold = s.gripDrive = FS.gripHold(s, rb, lev)
    s.gripMass = s.mass * FS.gripShare(s, rb)
    s.gripOffset = (-0.9, 0.0)
    return f, rb, s


def _secondsToDown(f, rb, dt=1.0 / 16.0, limit=6.0):
    t = 0.0
    while t < limit:
        before = {m.slot: m.pos for m in f.actors.values()}
        rb._settleBalance(rb.holdLoad, dt)            # his feet's load this step, as `_withinGrip` charges it
        if FS.holdCarrier(f, _Rng(), 'rb', before, dt) is not None:
            return t
        t += dt
    return None


class BalanceTackle(unittest.TestCase):
    def setUp(self):
        self.was = FS.BALANCE_ENABLED
        FS.BALANCE_ENABLED = True

    def tearDown(self):
        FS.BALANCE_ENABLED = self.was

    def testTheLoadIsThePullOverWhatKeepsHimUp(self):
        f, rb, s = _held()
        FS.holdCarrier(f, _Rng(), 'rb', {m.slot: m.pos for m in f.actors.values()}, 0.05)
        self.assertAlmostEqual(rb.holdLoad, s.gripDrive / FS.carrierBalance(rb))

    def testTheCarrierBalanceIsTheTippingPull(self):
        # a check on the number, not a fit: per unit mass ~ g x half his width / height of his centre of mass
        f, rb, s = _held()
        tip = FS.GRAVITY_YPSS * FS.BODY_RADIUS / FS.CENTER_OF_MASS_YARDS
        self.assertLess(abs(FS.carrierBalance(rb) / rb.mass - tip) / tip, 0.25)

    def testAHardHoldTakesHimDownWithNoDice(self):
        f, rb, s = _held(lev=1.0)
        s.body = 'ol'                                   # a lineman's base, which holds: this is the carrier's side
        s.gripDrive = 1.5 * FS.carrierBalance(rb)
        self.assertIsNotNone(_secondsToDown(f, rb))

    def testOffBalanceGoesDownSooner(self):
        f, rb, s = _held(lev=1.0)
        s.body = 'ol'
        s.gripDrive = 1.2 * FS.carrierBalance(rb)
        settled = _secondsToDown(f, rb)
        f, rb, s = _held(lev=1.0)
        s.body = 'ol'
        s.gripDrive = 1.2 * FS.carrierBalance(rb)
        rb.imbalance = 0.6                             # he was cutting when it hit
        mid = _secondsToDown(f, rb)
        self.assertLess(mid, settled)

    def testAWeakHoldHeCarries(self):
        f, rb, s = _held(lev=0.0)
        s.gripDrive = 0.5 * FS.carrierBalance(rb)
        self.assertIsNone(_secondsToDown(f, rb, limit=2.0))

    def testHeldASlipIsAStumbleAndTheFallLineIsAFall(self):
        # one balance law for everyone (2026-10-11): feet sliding under a pull are not a body toppling
        f, rb, s = _held()
        rb.slipLeft = FS.SLIP_SECONDS
        FS.holdCarrier(f, _Rng(), 'rb', {m.slot: m.pos for m in f.actors.values()}, 0.05)
        self.assertIsNone(getattr(rb, 'fallLeft', None))
        # past the fall line (`_settleBalance` puts him down), held: the fall on his momentum, then the tackle
        f, rb, s = _held()
        rb.downFor = FS.FALL_SECONDS + FS.GET_UP_SECONDS
        FS.holdCarrier(f, _Rng(), 'rb', {m.slot: m.pos for m in f.actors.values()}, 0.05)
        self.assertIsNotNone(getattr(rb, 'fallLeft', None))
        self.assertEqual(rb.downFor, 0.0)

    def testHeldHeTopplesAtThePaceTheExcessPullCanTipHim(self):
        was = FS.HELD_TOPPLE
        FS.HELD_TOPPLE = True
        try:
            def toFall(load, dt=1.0 / 16.0):
                f, rb, s = _held()
                rb.tipPerMass = FS.carrierBalance(rb) / rb.mass
                rb.holdLoad, rb.imbalance, rb.toppleV, t = load, 0.0, 0.0, 0.0
                while rb.downFor <= 0.0 and t < 5.0:
                    rb._balanceStep(load, dt)
                    t += dt
                return t if rb.downFor > 0.0 else None
            self.assertIsNone(toFall(0.95))                 # under his tipping pull he is not tipped
            slow, fast = toFall(1.5), toFall(3.0)
            self.assertGreater(slow, fast)
            # the edge of his base under constant excess acceleration: t = sqrt(2 r / a), not proportional to the load
            f, rb, s = _held()
            tip = FS.carrierBalance(rb) / rb.mass
            for load, t in ((1.5, slow), (3.0, fast)):
                self.assertAlmostEqual(t, (2.0 * FS.BODY_RADIUS / ((load - 1.0) * tip)) ** 0.5, delta=0.13)
        finally:
            FS.HELD_TOPPLE = was

    def testTheHitJoltGrowsWithWhatItTookAndBalanceResistsIt(self):
        f, rb, s = _held()
        small, big = FS.hitJolt(rb, -1.0, 0.0), FS.hitJolt(rb, -4.0, 0.0)
        self.assertAlmostEqual(big, 4.0 * small)
        rb.agility = 95.0
        self.assertLess(FS.hitJolt(rb, -4.0, 0.0), big)

    def testAJoltPastTheLineTakesHisFeet(self):
        f, rb, s = _held()
        rb.jolt(1.2)
        self.assertGreater(rb.slipLeft, 0.0)

    def testReleasedTheLoadGoes(self):
        f, rb, s = _held()
        FS.holdCarrier(f, _Rng(), 'rb', {m.slot: m.pos for m in f.actors.values()}, 0.05)
        s.wrapping = None
        FS.holdCarrier(f, _Rng(), 'rb', {m.slot: m.pos for m in f.actors.values()}, 0.05)
        self.assertEqual(rb.holdLoad, 0.0)

    def testFromBehindHeGoesForTheLegsAndTopplesHim(self):
        # the drill-13 grab: from behind at the carrier's own speed, the weakest wrap there is. As a restraint he is
        # carried; at the legs he is an anchor and the carrier goes over
        f, rb, s = _held(lev=0.0)
        s.gripDrive = 0.5 * FS.carrierBalance(rb)      # as a pull, well inside what keeps him up
        s.gripLow = True
        t = _secondsToDown(f, rb)
        self.assertIsNotNone(t)
        self.assertLess(t, 1.3)                         # NFL one-man tackles from behind: p90 1.1 s

    def testTheAnchorIsHisWeightOnHisGrip(self):
        f, rb, s = _held(lev=0.0)
        s.gripLow = True
        want = s.mass * FS.gripShare(s, rb) * FS.gripAt(s.agility, 6.0) * s.tackling / FS.NEUTRAL_RATING
        self.assertAlmostEqual(FS.legAnchor(s, rb, 6.0), want)
        self.assertAlmostEqual(FS.holdLoadOf(rb, [s]), want / FS.carrierBalance(rb))

    def testWithHisLegsHeldHeCannotRecover(self):
        f, rb, s = _held(lev=0.0)
        s.gripLow = True
        FS.holdCarrier(f, _Rng(), 'rb', {m.slot: m.pos for m in f.actors.values()}, 0.05)
        self.assertTrue(rb.legsHeld)
        rb.imbalance = 0.5
        rb._settleBalance(0.0, 0.5)                     # nothing asked of him, and still no recovery
        self.assertAlmostEqual(rb.imbalance, 0.5)

    def testGoingDownTheLoadStops(self):
        f, rb, s = _held(lev=0.0)
        s.gripLow = True
        rb.fallLeft = FS.FALL_SECONDS
        FS.holdCarrier(f, _Rng(), 'rb', {m.slot: m.pos for m in f.actors.values()}, 0.05)
        self.assertEqual(rb.holdLoad, 0.0)

    # ── leverage (owner, 2026-10-09): low man, square, force ───────────────────────────────────────────────────
    def _even(self, lev=1.0):
        f, rb, s = _held(lev=lev)
        s.body, s.agility, s.power = 'rb', rb.agility, rb.power      # the same body: only leverage differs
        s.gripDrive = 1.2 * FS.carrierBalance(rb)
        return f, rb, s

    def _whoWins(self, f, rb, s, limit=3.0):
        dt, t = 1.0 / 16.0, 0.0
        while t < limit:
            before = {m.slot: m.pos for m in f.actors.values()}
            rb._settleBalance(rb.holdLoad, dt)
            who = FS.holdCarrier(f, _Rng(), 'rb', before, dt)
            if who is not None:
                return 'tackler'
            if s.wrapping is None:
                return 'carrier'
            t += dt
        return None

    def testTheForceRunsCentreToCentre(self):
        self.assertAlmostEqual(FS.liftShare(0.2, 0.2), 0.0)
        self.assertGreater(FS.liftShare(0.3, 0.0), 0.0)            # the tackler is under him
        self.assertLess(FS.liftShare(0.0, 0.3), 0.0)               # the carrier is under the tackler
        self.assertAlmostEqual(FS.liftShare(0.3, 0.0), -FS.liftShare(0.0, 0.3))

    def testLiftTakesWeightOffHisFeet(self):
        f, rb, s = _held()
        self.assertLess(FS.footWeight(rb, 500.0), 1.0)
        self.assertGreater(FS.footWeight(rb, -500.0), 1.0)
        self.assertAlmostEqual(FS.footWeight(rb, 0.0), 1.0)

    def testTheLowManWins(self):
        f, rb, s = self._even()
        s.lift = FS.liftShare(0.3, 0.0)
        self.assertEqual(self._whoWins(f, rb, s), 'tackler')

    def testTheLowRunnerGetsOutMoreOften(self):
        # owner, 2026-10-09: *"if the runner is lower, then they are more likely to win"* -- MORE LIKELY. A tackler whose feet
        # go hangs on (`HANG_ON`), so a runner under him no longer wins by the tackler's slip alone: he wins by tearing out
        # of the arms (the dice) while his own feet hold, and getting under the man gives him longer to do it
        import random

        def breaks(lift):
            n = 0
            for seed in range(200):
                f, rb, s = self._even()
                s.lift = lift
                rng, dt, t = random.Random(seed), 1.0 / 16.0, 0.0
                while t < 3.0:
                    before = {m.slot: m.pos for m in f.actors.values()}
                    rb._settleBalance(rb.holdLoad, dt)
                    if FS.holdCarrier(f, rng, 'rb', before, dt) is not None:
                        break
                    if s.wrapping is None:
                        n += 1
                        break
                    t += dt
            return n
        self.assertGreater(breaks(FS.liftShare(0.0, 0.3)), breaks(FS.liftShare(0.3, 0.0)))

    def testATacklerWhoLosesHisFeetHangsOn(self):
        # owner, 2026-10-09: *"have the tackler hang on when he slips"* -- his weight is the runner's to carry
        f, rb, s = self._even()
        s.slipLeft = 0.3
        FS.holdCarrier(f, None, 'rb', {m.slot: m.pos for m in f.actors.values()}, 1.0 / 16.0)
        self.assertEqual(s.wrapping, 'rb')
        self.assertTrue(s.hanging)
        self.assertAlmostEqual(FS._force(s, rb, 0.0), s.gripMass * FS.GRAVITY_YPSS)

    def testSideOnHeSlidesPast(self):
        # side-on a man gets his arms on the carrier without his body behind them (`squareWrap`), so the carrier tears
        # out of them more often in the wrestle -- the one place the dice are, so it is a rate over many contests
        import random

        def breaks(square):
            n = 0
            for seed in range(200):
                f, rb, s = self._even()
                s.square = square
                s.gripHold = s.gripDrive = 1.2 * FS.carrierBalance(rb) * FS.squareWrap(s)
                rng, dt, t = random.Random(seed), 1.0 / 16.0, 0.0
                while t < 3.0:
                    before = {m.slot: m.pos for m in f.actors.values()}
                    rb._settleBalance(rb.holdLoad, dt)
                    if FS.holdCarrier(f, rng, 'rb', before, dt) is not None:
                        break
                    if s.wrapping is None:
                        n += 1
                        break
                    t += dt
            return n
        self.assertGreater(breaks(0.2), breaks(1.0))

    def testSquareWrapRunsFromAnArmToAFullWrap(self):
        f, rb, s = _held()
        s.square = 1.0
        self.assertAlmostEqual(FS.squareWrap(s), 1.0)
        s.square = 0.0
        self.assertAlmostEqual(FS.squareWrap(s), FS.ARM_ONLY_TACKLE)
        s.gripLow = True
        self.assertAlmostEqual(FS.squareWrap(s), 1.0)              # at the legs it is the anchor

    def testAManFlyingInCannotGetLow(self):
        f, rb, s = _held()
        s.tackling = 100.0
        s.vxs, s.vys = s.topSpeed, 0.0
        self.assertAlmostEqual(FS.padDrop(None, s, carrier=False), 0.0)
        s.vxs = 0.0
        self.assertAlmostEqual(FS.padDrop(None, s, carrier=False),
                               FS.CENTER_OF_MASS_YARDS * FS.PAD_DROP_MAX)

    def testHeLowersHisShoulderOnlyForAManHeSaw(self):
        f, rb, s = _held()
        rb.power = 100.0
        self.assertGreater(FS.padDrop(None, rb, carrier=True, sawIt=True), 0.0)
        self.assertAlmostEqual(FS.padDrop(None, rb, carrier=True, sawIt=False), 0.0)

    def testSquareIsHisChestOnTheMan(self):
        f, rb, s = _held()
        s.fx, s.fy = 1.0, 0.0                           # facing up the field, the man ahead of him
        self.assertAlmostEqual(FS.squareOn(s, rb), 1.0)
        s.fx, s.fy = 0.0, 1.0                           # side-on
        self.assertAlmostEqual(FS.squareOn(s, rb), 0.0, places=6)

    def testHisHandsGetThereBeforeHisBody(self):
        f, rb, s = _held(lev=0.0)
        s.x, s.y = rb.x - 1.0, rb.y                    # hands on him at arm's length
        s.fx, s.fy = 1.0, 0.0
        s.vxs, s.vys, rb.vxs, rb.vys = 7.0, 0.0, 6.0, 0.0   # running him down, a yard a second faster
        s.currentSpeed, rb.currentSpeed = 7.0, 6.0
        t = FS.bodyInSeconds(s, rb, 1.0)
        self.assertGreater(t, 0.0)
        self.assertLess(t, 1.0)                         # the forecast: he gets his body onto him
        self.assertTrue(FS.keepsClosing(s, rb, 1.0) or t > s.reaction)
        s.vxs, s.vys, s.fx, s.fy = 0.0, -7.0, 0.0, -1.0  # running across his path, away from him
        s.currentSpeed = 7.0
        self.assertEqual(FS.bodyInSeconds(s, rb, 1.0), FS.LEG_BODY_NEVER)
        self.assertFalse(FS.keepsClosing(s, rb, 1.0))   # so he takes the legs now, while his hands still reach

    def testUntilHisBodyArrivesItIsAnArm(self):
        f, rb, s = _held(lev=0.0)
        s.gripLow, s.bodyInLeft = True, 0.3
        arm = FS.legAnchor(s, rb, 6.0)
        s.bodyInLeft = 0.0
        self.assertAlmostEqual(arm, FS.ARM_ONLY_TACKLE * FS.legAnchor(s, rb, 6.0))
        s.bodyInLeft = 0.3
        self.assertGreater(FS.gripBreakRate(rb, s, [s]), 0.0)
        torn = FS.gripBreakRate(rb, s, [s])
        s.bodyInLeft = 0.0
        self.assertAlmostEqual(torn, FS.gripBreakRate(rb, s, [s]) / FS.ARM_ONLY_TACKLE)   # an arm tears off sooner

    def testSquarenessMattersHeadOnNotAlongside(self):
        # NFL: facing the man is worth 73% vs 65% from the front, 80% vs 78% from the side
        f, rb, s = _held()
        s.square = 0.0                                  # side-on
        s.frontness = 1.0                               # meeting him in his path: only his arms in front of him
        self.assertAlmostEqual(FS.squareWrap(s), FS.ARM_ONLY_TACKLE)
        s.frontness = 0.0                               # alongside: he turns into the man as he wraps
        self.assertAlmostEqual(FS.squareWrap(s), 1.0)
        self.assertAlmostEqual(FS.frontnessOf(1.0), 1.0)
        self.assertAlmostEqual(FS.frontnessOf(0.5), 0.0)
        self.assertAlmostEqual(FS.frontnessOf(0.0), 0.0)

    def testAnAnkleReachIsATripOrAGripByTheSituation(self):
        # owner: "how fast the runner is doing, how much of a hold the defender has"
        f, rb, s = _held(lev=0.0)
        s.handShare = 1.0
        fast, slow = FS.tripJolt(rb, s, 8.0), FS.tripJolt(rb, s, 2.0)
        self.assertGreater(fast, slow)                  # at speed a hand on the ankle trips him
        self.assertAlmostEqual(fast, FS.hitJolt(rb, 8.0, 0.0) * FS.TRIP_FOOT_SHARE)
        s.handShare = 0.1
        self.assertLess(FS.tripJolt(rb, s, 8.0), fast)  # fingertips barely register
        self.assertAlmostEqual(FS.handShareOf(1.0, 1.0), 0.0)                  # at the edge of his reach
        self.assertAlmostEqual(FS.handShareOf(2 * FS.BODY_RADIUS, 1.0), 1.0)   # at body contact

    def testHandsOnlyHeReachesWhereTheManPassesClosest(self):
        f, rb, s = _held(lev=0.0)
        s.x, s.y = rb.x - 0.6, rb.y + 0.9               # behind and to the side, inside his reach
        s.fx, s.fy, s.vxs, s.vys = 0.0, -1.0, 0.0, -7.0   # running across the man's path: his body is not coming
        rb.vxs, rb.vys = 6.0, 0.0
        near = math.hypot(rb.x - s.x, rb.y - s.y)
        self.assertFalse(FS.bodyStillComing(s, rb))
        self.assertTrue(FS.keepsClosing(s, rb, near))   # the ankle is still coming to him
        s.vys = 7.0                                     # running away from him: the gap is opening -- reach now
        self.assertFalse(FS.keepsClosing(s, rb, near))

    def testALegIsTornFreeByLegStrengthAtAnySpeed(self):
        # pulling a leg out of a hand is the stride's own swing; the footing fade is about pushing his body faster
        f, rb, s = _held(lev=0.0)
        s.gripLow = True
        rb.vxs = 1.0
        slow = FS.gripBreakRate(rb, s, [s])
        rb.vxs = rb.topSpeed
        self.assertAlmostEqual(FS.gripBreakRate(rb, s, [s]), slow)
        s.gripLow = False                               # a waist wrap is still fought on his footing
        self.assertLess(FS.gripBreakRate(rb, s, [s]), slow)

    def testAHitAlongHisOwnLineIsTakenBraced(self):
        # owner, 2026-10-09: *"I would expect the defender to carry momentum into the hit"*. The NFL's first man makes
        # it 59% moving away from the carrier and 87% driving into him at 6+ yd/s, while closing speed -- what a
        # symmetric collision turns on -- moves it not at all. A man slowing along his own line leans into it; a push
        # across him, or a shove from behind, carries his body past his feet.
        v0 = (6.0, 0.0)
        self.assertEqual(FS.unbracedDv(v0, (-3.0, 0.0), True), (0.0, 0.0))        # slowed head on, braced: nothing
        self.assertEqual(FS.unbracedDv(v0, (-3.0, 0.0), False), (-3.0, 0.0))      # he never saw it: all of it
        ux, uy = FS.unbracedDv(v0, (-2.0, 2.5), True)
        self.assertAlmostEqual(ux, 0.0)
        self.assertAlmostEqual(uy, 2.5)                                            # the push across him is not braced
        self.assertEqual(FS.unbracedDv(v0, (1.5, 0.5), True), (1.5, 0.5))         # shoved on from behind: all of it

    def testTheBracedHitLoadsTheRunnerMoreThanTheManDrivingIntoHim(self):
        # a tackler running across him at speed: the tackler slows along his own line (braced), the runner is pushed
        # across his (not) -- so the same impulse costs the runner more
        rbV0, aV0 = (6.0, 0.0), (0.0, 5.0)
        rbDv, aDv = (0.0, 2.5), (0.0, -2.5)                                         # equal and opposite
        carrierUnbraced = math.hypot(*FS.unbracedDv(rbV0, rbDv, True))
        tacklerUnbraced = math.hypot(*FS.unbracedDv(aV0, aDv, True))
        self.assertGreater(carrierUnbraced, tacklerUnbraced)
        self.assertAlmostEqual(tacklerUnbraced, 0.0)

    def testFromInFrontHisHandsGetThereBeforeHisBodyToo(self):
        # head on, half the NFL's broken contacts are a brush: hands on him for a beat, and the runner goes by
        f, rb, s = _held(lev=1.0)
        s.gripLow, s.bodyInLeft = False, 0.3            # a waist grab, his body not on the man yet
        arm = FS._force(s, rb, 6.0)
        torn = FS.gripBreakRate(rb, s, [s])
        s.bodyInLeft = 0.0
        self.assertAlmostEqual(arm, FS.ARM_ONLY_TACKLE * FS._force(s, rb, 6.0))     # an arm pulls as an arm
        self.assertAlmostEqual(torn, FS.gripBreakRate(rb, s, [s]) / FS.ARM_ONLY_TACKLE)   # and tears off sooner
        self.assertTrue(FS.handsFirst(1.0) and FS.handsFirst(0.0))

    def testHisBodyIsOnTheManAtTheDistanceAWrapHoldsHim(self):
        f, rb, s = _held()
        self.assertAlmostEqual(FS.BODY_ON_YARDS, FS.TACKLE_CONTACT_YARDS)
        self.assertEqual(FS.bodyInSeconds(s, rb, FS.TACKLE_CONTACT_YARDS - 0.05), 0.0)

    def testAManGoingPastIsGoneBeforeHisBodyCanTurnAndChaseHim(self):
        # alley drill: a safety meeting a back head on, hands in reach at 1.1 yd, chased him instead of taking him
        f, rb, s = _held(lev=1.0)
        rb.x, rb.y, rb.vxs, rb.vys = 40.0, 0.0, 5.0, 0.0
        s.x, s.y = rb.x - 0.1, rb.y + 1.05              # just past level, to the side, inside his hands
        s.fx, s.fy, s.vxs, s.vys = -1.0, 0.0, -3.0, 0.0  # coming the other way
        s.currentSpeed = 3.0
        s.wrapping, s.engagedWith = None, None
        self.assertLess(FS.reachLeftSeconds(s, rb), 0.3)
        self.assertFalse(FS.bodyBeatsTheHands(s, rb))   # however a chase from behind would end
        self.assertFalse(FS.keepsClosing(s, rb, 1.09))  # so he takes him with his hands, now
        # a chaser gaining on him from behind keeps him in reach as he closes: he still takes him with his body
        s.x, s.y = rb.x - 1.0, rb.y
        s.fx, s.fy, s.vxs, s.vys, s.currentSpeed = 1.0, 0.0, 6.0, 0.0, 6.0
        self.assertTrue(FS.bodyBeatsTheHands(s, rb))

    def testOffItIsTheDiceAgain(self):
        was = FS.BALANCE_TACKLE
        FS.BALANCE_TACKLE = False
        try:
            self.assertFalse(FS.balanceTackle())
        finally:
            FS.BALANCE_TACKLE = was
        FS.BALANCE_ENABLED = False
        self.assertFalse(FS.balanceTackle())          # and games, where the meter is off, keep it


if __name__ == '__main__':
    unittest.main()
