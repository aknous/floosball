"""Fumbles on the physical field (2026-09-30): the ball comes out of a tackle, bounces, and whoever gets it has it.

The pile's holds pull at the ball against the carrier's security (`fumbleHazard`); a loose ball arcs, bounces off
true and skids to a stop (`LooseBall`); nobody can get it until it is down low and he has seen it; the play then
ends by the rules of where it went (`initiative._afterFumble`)."""
import logging
import random
import types
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import initiative as I


class _Rnd:
    def __init__(self, v=0.5):
        self.v = v

    def random(self):
        return self.v


def _man(power=80.0, discipline=80.0, tackling=80.0):
    f = FS.FieldState(30.0).align()
    a = f.get('rb')
    a.power, a.discipline = power, discipline
    d = f.get('lb')
    d.tackling = tackling
    d.gripHold = FS.gripHold(d, a, 0.8)
    return a, d


class TheBallComesOutOfContact(unittest.TestCase):
    def testNoContactNoFumble(self):
        a, d = _man()
        self.assertEqual(FS.fumbleHazard(a, []), 0.0)

    def testMoreMenOnHimPullHarder(self):
        a, d = _man()
        self.assertAlmostEqual(FS.fumbleHazard(a, [d, d]), 2 * FS.fumbleHazard(a, [d]))

    def testAStrongDisciplinedCarrierHoldsOnBetter(self):
        loose, d = _man(power=65, discipline=60)
        tight, _ = _man(power=95, discipline=95)
        self.assertGreater(FS.fumbleHazard(loose, [d]), FS.fumbleHazard(tight, [d]))


class HeCoversItWhenHeSeesItComing(unittest.TestCase):
    """Ball security in traffic (owner, 2026-09-30): a man he saw coming meets two hands on the ball."""

    def _hit(self, fromAhead):
        a, d = _man()
        a.x, a.y, a.fx, a.fy = 30.0, 0.0, 1.0, 0.0           # going upfield, eyes upfield
        d.x, d.y = (31.0, 0.0) if fromAhead else (29.0, 0.0)  # in his face, or on his back
        return a, d

    def testHeSeesTheManInFrontAndNotTheManBehind(self):
        a, d = self._hit(True)
        self.assertTrue(FS.sawItComing(a, d))
        a, d = self._hit(False)
        self.assertFalse(FS.sawItComing(a, d))

    def testACoveredBallIsHarderToStrip(self):
        a, d = _man(discipline=95.0)
        d.bracedFor = False
        blind = FS.fumbleHazard(a, [d])
        d.bracedFor = True
        self.assertLess(FS.fumbleHazard(a, [d]), blind)

    def testDisciplineIsHowMuchOfTheSecondHandGetsOn(self):
        self.assertGreater(FS.tuckFactor(_man(discipline=95.0)[0]), FS.tuckFactor(_man(discipline=65.0)[0]))


class ALooseBallBounces(unittest.TestCase):
    def testItComesDownBouncesAndStops(self):
        b = FS.LooseBall(30.0, 0.0, FS.LOOSE_BALL_Z, 4.0, 0.0, 0.0)
        bounced, t = False, 0.0
        while t < 6.0:
            wasUp = b.z > 0.0
            b.advance(0.05, _Rnd(0.5))
            bounced |= wasUp and b.z == 0.0
            t += 0.05
        self.assertTrue(bounced)
        self.assertEqual((b.vx, b.vy), (0.0, 0.0))
        self.assertGreater(b.x, 30.0)                  # it went the way it was going
        self.assertLess(b.x, 40.0)                     # and a skid on grass stops it

    def testABounceNeedNotBeTrue(self):
        straight = FS.LooseBall(0.0, 0.0, 0.0, 4.0, 0.0, -3.0)
        skewed = FS.LooseBall(0.0, 0.0, 0.0, 4.0, 0.0, -3.0)
        straight.z = skewed.z = 0.01
        straight.advance(0.05, _Rnd(0.5))              # 0.5 -> no turn
        skewed.advance(0.05, _Rnd(1.0))                # the far end of the scatter
        self.assertAlmostEqual(straight.vy, 0.0)
        self.assertNotAlmostEqual(skewed.vy, 0.0)


class NobodyHasItUntilItIsDownAndSeen(unittest.TestCase):
    def _field(self, z, age):
        f = FS.FieldState(30.0, rng=random.Random(1)).align()
        for a in f.actors.values():
            a.x, a.y = 5.0, 20.0
        m = f.get('lb')
        m.x, m.y = 40.0, 0.0
        f.looseBall = FS.LooseBall(40.3, 0.0, z, 0.0, 0.0, 0.0, age=age)
        return f

    def testAtChestHeightNobodyCanGetIt(self):
        self.assertIsNone(FS.looseBallStep(self._field(1.0, 1.0), 0.0))

    def testBeforeHeHasSeenItHeDoesNotGoForIt(self):
        self.assertIsNone(FS.looseBallStep(self._field(0.0, 0.0), 0.0))

    def testAloneWithItOnTheGroundSomebodyGetsIt(self):
        got = None
        for age in range(1, 40):
            f = self._field(0.0, age * 0.3)
            f.clock = age * 0.3                            # a fresh draw each try (the private stream keys on the clock)
            got = FS.looseBallStep(f, 0.0)
            if got is not None:
                break
        self.assertIsNotNone(got)
        self.assertEqual(got[1], 'lb')


class WhereItEnds(unittest.TestCase):
    """The rules, with the loose ball's outcome forced (`looseBallStep` stubbed)."""

    def _play(self, outcome, ballX, recoverer=None, recoverX=None):
        f = FS.FieldState(30.0, rng=random.Random(2)).align()
        rb = f.get('rb')
        rb.x = 35.0
        f.fumble = {'by': 'rb', 'forcedBy': 'lb', 'x': 35.0, 'y': 0.0, 'side': FS.OFFENSE, 'clock': 0.0}
        f.looseBall = FS.LooseBall(ballX, 0.0, 0.0, 0.0, 0.0, 0.0)
        f.giveBall(None)
        if recoverer:
            f.get(recoverer).x = recoverX
        real = FS.looseBallStep
        FS.looseBallStep = lambda field, dt: (outcome, recoverer)
        try:
            return I._afterFumble(f, random.Random(3), 30.0, None, [], None, None, None, 5.0, False)
        finally:
            FS.looseBallStep = real

    def testForwardOutOfBoundsComesBack(self):
        r = self._play('out', 42.0)
        self.assertFalse(r['possessionLost'])
        self.assertAlmostEqual(r['spotReal'], 35.0)

    def testBackwardOutOfBoundsIsWhereItWentOut(self):
        r = self._play('out', 31.0)
        self.assertAlmostEqual(r['spotReal'], 31.0)

    def testOutOfTheirOwnEndZoneIsASafety(self):
        self.assertTrue(self._play('out', -2.0)['safety'])

    def testForwardOutOfTheEndZoneIsATouchbackForTheDefense(self):
        r = self._play('out', 105.0)
        self.assertTrue(r['possessionLost'] and r['touchback'])

    def testTheDefenseFallsOnIt(self):
        r = self._play('fell', 33.0, 'lb', 33.0)
        self.assertTrue(r['possessionLost'])
        self.assertAlmostEqual(r['spotReal'], 33.0, delta=0.2)   # he moves a step while it is found

    def testTheDefenseFallsOnItInTheirEndZoneIsATouchdown(self):
        r = self._play('fell', -1.0, 'lb', -1.0)
        self.assertTrue(r['possessionLost'] and r['touchdown'])

    def testTheOffenseFallsOnIt(self):
        r = self._play('fell', 33.0, 'wr1', 33.0)
        self.assertFalse(r['possessionLost'])
        self.assertAlmostEqual(r['spotReal'], 33.0, delta=0.2)


if __name__ == '__main__':
    unittest.main()
