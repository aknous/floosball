"""In the two-minute drill a needed timeout is automatic (owner, 2026-12-07).

Reported: *"two teams were tied, closing seconds in the 4th, and teams are in hurry up mode with timeouts available, and
they dont call the timeouts"*. The offense's timeout was a clock-IQ roll every snap (50-100%), so a team hurrying to
the line could still let a needed huddle's seconds run. 600 seeded games: SFP tied at its own 19 with 0:23 and two
timeouts, a completion in bounds, 15 seconds gone, then a punt with both timeouts in hand. Owner: *"make the timeout
automatic in the two-minute drill"*.

Run: .venv/bin/python test_drill_timeout.py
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

TRIALS = 200


def spot(*, clock=23, offScore=13, defScore=13, ballOn=81, clockMgmt=60, quarter=4, offTimeouts=2):
    s = Scenario()
    s.situation(quarter=quarter, clock=clock, offScore=offScore, defScore=defScore, down=2, distance=7,
                ballOn=ballOn, offTimeouts=offTimeouts, defTimeouts=3)
    s.g.offensiveTeam.coach.clockManagement = clockMgmt
    return s


def timeoutRate(**kw):
    random.seed(7)
    return sum(spot(**kw).clockDecision() == 'timeout' for _ in range(TRIALS)) / TRIALS


class TheDrillStopsTheClock(unittest.TestCase):

    def testTheReportedSpot(self):
        s = spot()
        self.assertTrue(s.g._isHurryUp(), 'tied in the last 2:30 is the drill')
        self.assertTrue(s.g._offensiveTimeoutNeeded(23, 2, 0, 'game'), 'the clock binds at his own 19 with 0:23')
        self.assertEqual(timeoutRate(), 1.0, 'a poor clock manager in the drill still stops the clock')

    def testBehindToo(self):
        self.assertEqual(timeoutRate(offScore=10, clock=30, ballOn=70), 1.0)

    def testNotWhenTheClockDoesNotBind(self):
        # midfield, 1:30, three timeouts: the drive has time, the timeouts are kept for later
        self.assertLess(timeoutRate(clock=90, ballOn=50, offTimeouts=3), 0.15)

    def testNotAheadOrInTheThirdQuarter(self):
        self.assertEqual(timeoutRate(offScore=20), 0.0)
        self.assertEqual(timeoutRate(quarter=3), 0.0)


if __name__ == '__main__':
    unittest.main()
