"""A field goal unit has to get on the field (owner, 2026-12-08, game 323 Q2).

LAE completed a pass in bounds that ended at 0:09 with a timeout in hand, let the clock run, and the kicking unit came on
and snapped at 0:01: the pre-snap was floored at 8 s and squeezed under the clock (`calculatePreSnapTime`), and the
save-the-snap timeout skipped kicks. On a running clock a kick now takes `FG_FIRE_DRILL_SECS` to get off, and short of it
the offense calls its timeout.

Run: .venv/bin/python test_fg_fire_drill.py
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
import floosball_game as FG
from constants import FG_FIRE_DRILL_SECS


def kickSpot(clock, timeouts):
    s = Scenario()
    s.situation(quarter=2, clock=clock, offense='home', offScore=7, defScore=10, down=1, distance=10, ballOn=10,
                offTimeouts=timeouts, defTimeouts=3)
    g = s.game
    g.clockRunning = True
    g._coachClockIQ = lambda coach: 1.0
    g.play = FG.Play(g)
    g.play.playType = FG.PlayType.FieldGoal
    return g


class TheKickingUnitTakesTime(unittest.TestCase):

    def testTheReportedSpotCallsTheTimeoutAtTheKick(self):
        # the NFL's way: run it down, timeout with a few seconds left, the unit comes on during it
        g = kickSpot(9, 1)
        g.recordTempoIntent()
        self.assertTrue(g._preSnapClock())
        self.assertEqual(g.homeTimeoutsRemaining, 0)
        self.assertFalse(g.clockRunning)
        self.assertLessEqual(g.gameClockSeconds, 5)

    def testWithTimeToSetItDrainsInstead(self):
        g = kickSpot(40, 1)
        g._maybeCallTimeoutToSaveSnap()
        self.assertEqual(g.homeTimeoutsRemaining, 1)
        self.assertFalse(getattr(g, '_timeoutAtKickTarget', False))

    def testOnARunningClockTheSetupIsTheFireDrill(self):
        g = kickSpot(9, 0)
        g.recordTempoIntent()
        self.assertGreaterEqual(g.calculatePreSnapTime(), FG_FIRE_DRILL_SECS)   # past the clock: no snap


if __name__ == '__main__':
    unittest.main()
