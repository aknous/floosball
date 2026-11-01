"""A touched ball is live; a catch needs his feet down; a back with the ball has finished the exchange (owner, 2026-10-28).

⚠️ LIVE TIPS (`initiative._tipBall`): a touched ball dies, pops up, or -- a rusher's fingertip -- glances on near its
line, and a live one is a ball in flight that rises and comes down where its new course takes it.
⚠️ FEET DOWN (`field_state.feetComeDown`): his next step after a catch lands in bounds, or he drags his feet in on odds
that fall with how far his momentum carries him out -- a defender half as often as a receiver.
⚠️ THE EXCHANGE (`field_state.CarryTheBall._beforeMesh`): once the ball is his, he runs; he does not wait for the
play's set moment at the exchange point.

Run: .venv/bin/python test_live_tips.py
"""
import math
import os
import sys
import unittest
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import logging
logging.disable(logging.CRITICAL)

import field_state as FS  # noqa: E402
import initiative as I  # noqa: E402


class Dice:
    """A roll that comes up the given values in turn, then the middle of the range."""
    def __init__(self, *vals):
        self.vals = list(vals)

    def random(self):
        return self.vals.pop(0) if self.vals else 0.5

    def gauss(self, mu, sd):
        return mu


class LiveTips(unittest.TestCase):

    def _tip(self, kind, *rolls):
        return I._tipBall(NS(clock=1.0), (30.0, 2.0, 1.5), (20.0, 0.0, -2.0), kind, 'wr1', Dice(*rolls))

    def testMostTouchesKillTheBall(self):
        # ⚠️ KILLED, NOT GONE (owner, 2026-10-29): a touch that does not pop it is flown too -- knocked into the turf, or
        # off his hands -- so whoever is there can play it and the film shows where it went (`initiative.TIP_TOUCH_FLIES`)
        down = self._tip('breakup', 0.99)
        self.assertEqual(down.shape, 'down')
        self.assertLess(down.posAt(0.05)[2], 1.5)                 # driven down, not up
        self.assertLess(down.total, 0.6)                          # ...and on the grass at once
        off = self._tip('drop', 0.99)
        self.assertEqual(off.shape, 'off')
        self.assertLess(off.total, 1.0)                           # it falls off his hands near him
        I.TIP_TOUCH_FLIES = False
        try:
            self.assertIsNone(self._tip('breakup', 0.99))         # the old rule: dead on the spot
        finally:
            I.TIP_TOUCH_FLIES = True

    def testAPoppedBallRisesSlowerAndComesDown(self):
        b = self._tip('breakup', 0.0)
        self.assertIsNotNone(b)
        self.assertGreater(b.posAt(0.1)[2], 1.5)                  # it goes up off the hand
        self.assertAlmostEqual(b.posAt(b.total)[2], 0.0, places=6)   # ...and comes down on the grass
        speed = math.hypot(b.at[0] - b.origin[0], b.at[1] - b.origin[1]) / b.total
        self.assertLess(speed, 20.0 * I.TIP_KEEP[1] + 1e-6)          # ...much slower than the throw

    def testAGlancedBatFliesOnNearItsLine(self):
        pop = I.TIP_POP['bat']
        b = self._tip('bat', pop + 0.01)                          # inside the glance share
        self.assertIsNotNone(b)
        self.assertTrue(b.glanced)
        speed = math.hypot(b.at[0] - b.origin[0], b.at[1] - b.origin[1]) / b.total
        self.assertGreaterEqual(speed, 20.0 * I.TIP_GLANCE_KEEP[0] - 1e-6)
        self.assertGreater(b.at[0], b.origin[0])                  # still going the way it was thrown

    def testADeadBatIsSwattedIntoTheTurf(self):
        b = I._tipBall(NS(clock=1.0), (30.0, 2.0, 2.4), (20.0, 0.0, -1.0), 'bat', 'dl1', Dice(), down=True)
        self.assertLess(b.posAt(0.05)[2], 2.4)                    # down, not up
        self.assertLess(b.total, 0.6)


class ANamelessManIsNotABallHandler(unittest.TestCase):
    """⚠️ A tip caught by the blocking back ran in for a score with no receiver to credit, and the game crashed (light
    games seed 3, 2026-11-01). The line and the blocking back do not take a loose ball (`initiative._nobodysBall`)."""

    def testTheLineAndTheBlockingBackLetItGo(self):
        f = FS.FieldState(lineOfScrimmage=30.0).align()
        for slot in ('ol1', 'ol3', 'hb'):
            if f.get(slot) is not None:
                self.assertTrue(I._nobodysBall(f.get(slot)), slot)

    def testReceiversAndTheDefenseStillPlayIt(self):
        f = FS.FieldState(lineOfScrimmage=30.0).align()
        for slot in ('wr1', 'te', 'rb', 'dl1', 'cb1'):
            if f.get(slot) is not None:
                self.assertFalse(I._nobodysBall(f.get(slot)), slot)


class FeetDown(unittest.TestCase):

    def _man(self, side, y, vy, agility=80.0):
        return NS(slot='wr1' if side == FS.OFFENSE else 'cb1', side=side, x=40.0, y=y, vxs=0.0, vys=vy,
                  agility=agility, focus=80.0)

    def _field(self, seed=1):
        return NS(hashY=0.0, _sideSeed=seed)

    def testAStepInBoundsIsACatch(self):
        hi = FS.sidelines(self._field())[1]
        self.assertTrue(FS.feetComeDown(self._man(FS.OFFENSE, hi - 1.0, 2.0), self._field()))

    def testCarriedOutHeMostlyDragsThemInAndADefenderLessOften(self):
        hi = FS.sidelines(self._field())[1]
        rec = sum(FS.feetComeDown(self._man(FS.OFFENSE, hi - 0.1, 2.0), self._field(s)) for s in range(400))
        dfn = sum(FS.feetComeDown(self._man(FS.DEFENSE, hi - 0.1, 2.0), self._field(s)) for s in range(400))
        flung = sum(FS.feetComeDown(self._man(FS.OFFENSE, hi - 0.1, 12.0), self._field(s)) for s in range(400))
        self.assertGreater(rec, dfn)                              # a receiver drags them in more often
        self.assertGreater(rec, flung)                            # ...and less often the harder he is carried out
        self.assertGreater(rec, 200)


class TheExchange(unittest.TestCase):

    def testWithTheBallHeIsPastTheExchange(self):
        job = FS.CarryTheBall.__new__(FS.CarryTheBall)
        job.reverseTo, job.revMesh, job.meshSeconds, job.fromSlot = None, None, 1.0, 'qb'
        a = NS(slot='rb')
        field = NS(ballCarrier='rb', clock=0.69, get=lambda s: None)
        self.assertFalse(job._beforeMesh(a, field))


if __name__ == '__main__':
    unittest.main()
