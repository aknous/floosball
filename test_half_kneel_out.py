"""Deep in his own end at the end of the half, a coach may let it run out (owner, 2026-12-07).

Reported: *"just saw a team starting deep in their endzone with 30 seconds left in the 2nd quarter, and they ran a hurry up
offense and called timeouts to try to get into scoring position. I think at a certain point they just need to kneel out and
let the half end instead of pressing to score"*. `_halfPlayedOut` only gave up when nothing was in reach even after every
snap that fits, timeouts counted as free stops, so from his own 10 with 0:30 and three timeouts he always pressed. Now
`Game._halfKneelOut` reads the drive once at the NFL's rate (`constants.HALF_KNEEL_RATE`): from his own 15 or deeper, ~93%
with 0:25 or less, ~50% at 0:26-0:35. Played out, he kneels, with no hurry-up and no timeouts.

Run: .venv/bin/python test_half_kneel_out.py
"""
import os
import random
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import logging
logging.disable(logging.CRITICAL)
_stub = types.ModuleType('floosball_game'); _stub.Game = type('G', (), {})
sys.modules.setdefault('floosball_game', _stub)
import managers.timingManager  # noqa: F401
if sys.modules.get('floosball_game') is _stub:
    del sys.modules['floosball_game']

from scenario import Scenario

TRIALS = 300


def spot(*, clock=30, ballOn=90, quarter=2, offTimeouts=3, offScore=7, defScore=7):
    s = Scenario()
    s.situation(quarter=quarter, clock=clock, offScore=offScore, defScore=defScore, down=1, distance=10,
                ballOn=ballOn, offTimeouts=offTimeouts, defTimeouts=3)
    return s


def kneelRate(**kw):
    random.seed(11)
    return sum(spot(**kw).clockDecision() == 'kneel' for _ in range(TRIALS)) / TRIALS


class TheHalfRunsOut(unittest.TestCase):

    def testTheReportedSpot(self):
        # his own 10, 0:30, three timeouts: about half the time he lets it go (NFL 50%)
        r = kneelRate()
        self.assertGreater(r, 0.35)
        self.assertLess(r, 0.65)

    def testLateAndDeepHeAlmostAlwaysKneels(self):
        self.assertGreater(kneelRate(clock=20), 0.85)

    def testWithTimeHePushes(self):
        self.assertLess(kneelRate(clock=44, ballOn=70), 0.15)

    def testNearerThanHisOwn35HePushes(self):
        self.assertEqual(kneelRate(ballOn=60), 0.0)

    def testNotInTheFourthQuarter(self):
        self.assertEqual(kneelRate(quarter=4, offScore=7, defScore=14), 0.0)

    def testPlayedOutMeansNoHurryAndNoTimeout(self):
        random.seed(3)
        for _ in range(60):
            s = spot(clock=20)
            if s.g._halfKneelOut():
                self.assertFalse(s.g._isHurryUp())
                self.assertNotEqual(s.clockDecision(), 'timeout')
                return
        self.fail('no drive read as played out')

    def testTheReadHoldsForTheDrive(self):
        random.seed(5)
        s = spot(clock=30)
        first = s.g._halfKneelOut()
        self.assertTrue(all(s.g._halfKneelOut() == first for _ in range(20)))


if __name__ == '__main__':
    unittest.main()
