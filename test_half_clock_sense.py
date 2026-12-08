"""The end of the half is played for what is still possible (owner, 2026-12-07, game 195).

The Sand Dollars, down 11, called a timeout at 0:02 to make the Broads punt from their own 12; the Broads, up 11 on their
own 13 with 0:20 left, had gone no-huddle to get that snap off. A defense stops the clock before the half only with
`DEF_TIMEOUT_HALF_MIN_SECS` left, and an offense with nothing in reach (`_halfPlayedOut`) does not hurry.

Run: .venv/bin/python test_half_clock_sense.py
"""
import os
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


def spot(*, clock, ballOn, down=4, distance=6, offScore=14, defScore=3, offTimeouts=3, defTimeouts=2, iq=1.0):
    s = Scenario()
    s.situation(quarter=2, clock=clock, offense='home', offScore=offScore, defScore=defScore,
                down=down, distance=distance, ballOn=ballOn, offTimeouts=offTimeouts, defTimeouts=defTimeouts)
    g = s.game
    g.clockRunning = True
    g._coachClockIQ = lambda coach: iq
    return g


def defTimeoutsAfter(g):
    before = g.awayTimeoutsRemaining
    g._checkDefensiveTimeout()
    return before - g.awayTimeoutsRemaining


class TheDefenseNeedsTimeToUseIt(unittest.TestCase):

    def testNotAtTwoSecondsBeforeThePunt(self):
        import random
        random.seed(3)
        self.assertEqual(sum(defTimeoutsAfter(spot(clock=2, ballOn=88)) for _ in range(40)), 0)

    def testStillWithTimeToGetTheBallBack(self):
        import random
        random.seed(3)
        self.assertGreater(sum(defTimeoutsAfter(spot(clock=40, ballOn=88)) for _ in range(40)), 0)


class NothingInReachNoHurry(unittest.TestCase):

    def testTheReportedSpot(self):
        g = spot(clock=20, ballOn=87, down=3, distance=5)
        g._halfKneelOut = lambda: False
        self.assertTrue(g._halfPlayedOut())
        self.assertFalse(g._isHurryUp())

    def testInRangeHeStillHurries(self):
        g = spot(clock=40, ballOn=45, down=1, distance=10, offScore=3, defScore=7)
        g._halfKneelOut = lambda: False
        g._scoresLast = lambda: False
        self.assertTrue(g._isHurryUp())


class NoTimeoutToSaveAHopelessSnap(unittest.TestCase):
    """Game 211: the Broads, down 7 on their own 29 with 0:08 and a timeout, stopped the clock and threw a pick six."""

    def offense(self, **kw):
        g = spot(**kw)
        g._halfKneelOut = lambda: False
        g._isNoHuddle = lambda: False
        g._offenseEffectiveSecs = lambda: g.gameClockSeconds
        return g

    def testTheReportedSpot(self):
        g = self.offense(clock=8, ballOn=71, down=2, distance=17, offScore=3, defScore=10, offTimeouts=1)
        before = g.homeTimeoutsRemaining
        g._maybeCallTimeoutToSaveSnap()
        self.assertEqual(g.homeTimeoutsRemaining, before)

    def testInRangeItStillSavesTheSnap(self):
        g = self.offense(clock=8, ballOn=25, down=2, distance=5, offScore=3, defScore=10, offTimeouts=1)
        before = g.homeTimeoutsRemaining
        g._maybeCallTimeoutToSaveSnap()
        self.assertEqual(g.homeTimeoutsRemaining, before - 1)


if __name__ == '__main__':
    unittest.main()
