"""Leaving your feet for the ball is a decision, and it costs you (2026-10-01).

Past what a man reaches standing (`standingCatchReach`) a ball is a dive, and a diver lands on the ground
(`DIVE_GROUND_SECONDS`) whether he came up with it or not. A carrier on the ground is down where a defender touches
him (`touchedOnTheGround`). The receiver always goes for it; a defender lays out only with help behind him, or as the
last man back when his flair outweighs his discipline -- and always for a ball in the end zone (`defenderDives`).

Run: .venv/bin/python test_diving_catch.py
"""
import logging
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
logging.disable(logging.CRITICAL)

import field_state as FS


def _field():
    f = FS.FieldState(30.0).align()
    for a in f.side(FS.DEFENSE):            # everybody well out of the way unless a test puts him somewhere
        a.x, a.y = f.los - 30.0, 0.0
    return f


class TheEnvelope(unittest.TestCase):
    def testStandingReachIsInsideTheDive(self):
        a = _field().get('wr1')
        for reach in (60.0, 80.0, 100.0):
            a.reach = reach
            self.assertLess(FS.standingCatchReach(a), FS.catchRadius(a))


class TheReceiverChooses(unittest.TestCase):
    """His makeup decides whether he lays out (owner, 2026-10-01)."""

    def _r(self, poise, flair):
        a = _field().get('wr1')
        a.poise, a.creativity, a.xFactor = poise, flair, flair
        return a

    def testJustPastHisArmsEverybodyGoes(self):
        self.assertTrue(FS.receiverDives(self._r(60.0, 60.0), 0.2, False))

    def testTheFullLayoutTakesAnAppetite(self):
        self.assertFalse(FS.receiverDives(self._r(60.0, 60.0), 0.9, False))
        self.assertTrue(FS.receiverDives(self._r(100.0, 100.0), 0.9, False))

    def testWithAHitComingItIsNerve(self):
        bold, calm = self._r(65.0, 100.0), self._r(100.0, 60.0)
        self.assertTrue(FS.receiverDives(bold, 0.7, False))
        self.assertFalse(FS.receiverDives(bold, 0.7, True))     # flair does not make him brave
        self.assertTrue(FS.receiverDives(calm, 0.7, True))


class AndHisBody(unittest.TestCase):
    """A high-skill play: how far he can lay out and whether he holds on are athleticism (owner, 2026-10-01)."""

    def testAnAthleteLaysOutFurther(self):
        a = _field().get('wr1')
        a.agility = 60.0
        stiff = FS.layoutReach(a)
        a.agility = 100.0
        self.assertGreater(FS.layoutReach(a), stiff)
        self.assertLessEqual(FS.layoutReach(a), FS.catchRadius(a) + 1e-9)
        self.assertGreater(stiff, FS.standingCatchReach(a))

    def testAStiffLandingLosesItMore(self):
        a = _field().get('wr1')
        a.agility = 60.0
        stiff = FS.diveLandingCost(a, 1.0)
        a.agility = 100.0
        self.assertGreater(stiff, FS.diveLandingCost(a, 1.0))
        self.assertLess(FS.diveLandingCost(a, 0.1), FS.diveLandingCost(a, 1.0) + 1e-9)


class TheDefenderChooses(unittest.TestCase):
    def _two(self, helpBehind):
        f = _field()
        r, d, s = f.get('wr1'), f.get('cb1'), f.get('s')
        r.x, r.y = f.los + 15.0, 10.0
        d.x, d.y = r.x - 1.5, r.y
        if helpBehind:
            s.x, s.y = r.x + 8.0, r.y - 4.0
        return f, r, d

    def testWithHelpBehindHePlaysTheBall(self):
        f, r, d = self._two(True)
        d.discipline, d.creativity, d.xFactor = 100.0, 60.0, 60.0
        self.assertTrue(FS.defenderDives(f, d, r))

    def testTheLastManBackStaysUp(self):
        f, r, d = self._two(False)
        d.discipline, d.creativity, d.xFactor = 100.0, 60.0, 60.0
        self.assertFalse(FS.defenderDives(f, d, r))

    def testUnlessHeIsAGambler(self):
        f, r, d = self._two(False)
        d.discipline, d.creativity, d.xFactor = 60.0, 100.0, 100.0
        self.assertTrue(FS.defenderDives(f, d, r))

    def testAlwaysInTheEndZone(self):
        f, r, d = self._two(False)
        d.discipline, d.creativity, d.xFactor = 100.0, 60.0, 60.0
        r.x = FS.GOAL_LINE + 3.0
        self.assertTrue(FS.defenderDives(f, d, r))


class TheGround(unittest.TestCase):
    def testADiverLandsOnTheGroundTowardTheBall(self):
        f = _field()
        a = f.get('wr1')
        a.x, a.y = 40.0, 5.0
        FS._landDive(f, a, (40.0, 7.0))
        self.assertGreater(a.downFor, 0.0)
        self.assertGreater(a.y, 5.0)
        self.assertAlmostEqual(a.currentSpeed, 0.0)

    def testATouchOnTheGroundIsDown(self):
        f = _field()
        rb, d = f.get('wr1'), f.get('cb1')
        rb.x, rb.y, rb.downFor = 40.0, 5.0, 0.8
        d.x, d.y = 40.6, 5.0
        before = {a.slot: a.pos for a in f.actors.values()}
        self.assertEqual(FS.touchedOnTheGround(f, rb, before), 'cb1')
        d.x = 45.0
        before = {a.slot: a.pos for a in f.actors.values()}
        self.assertIsNone(FS.touchedOnTheGround(f, rb, before))


if __name__ == '__main__':
    unittest.main()
