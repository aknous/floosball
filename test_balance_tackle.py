"""A tackle works on the carrier's balance (owner, 2026-10-08, `BALANCE_TACKLE`).

The hold's pull loads his balance against `carrierBalance`; the hit jolts it by the velocity it forced on him; held, a
slip is a fall; the knock-down dice roll is retired wherever the meter is on."""
import logging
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
        s.gripDrive = 1.5 * FS.carrierBalance(rb)
        self.assertIsNotNone(_secondsToDown(f, rb))

    def testOffBalanceGoesDownSooner(self):
        f, rb, s = _held(lev=1.0)
        s.gripDrive = 1.2 * FS.carrierBalance(rb)
        settled = _secondsToDown(f, rb)
        f, rb, s = _held(lev=1.0)
        s.gripDrive = 1.2 * FS.carrierBalance(rb)
        rb.imbalance = 0.6                             # he was cutting when it hit
        mid = _secondsToDown(f, rb)
        self.assertLess(mid, settled)

    def testAWeakHoldHeCarries(self):
        f, rb, s = _held(lev=0.0)
        s.gripDrive = 0.5 * FS.carrierBalance(rb)
        self.assertIsNone(_secondsToDown(f, rb, limit=2.0))

    def testHeldASlipIsAFall(self):
        f, rb, s = _held()
        rb.slipLeft = FS.SLIP_SECONDS
        FS.holdCarrier(f, _Rng(), 'rb', {m.slot: m.pos for m in f.actors.values()}, 0.05)
        self.assertIsNotNone(getattr(rb, 'fallLeft', None))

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
