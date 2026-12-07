"""A team that needs to score late, with the clock to do it at a huddle, scores LAST (owner, 2026-12-07).

Reported: *"teams need to take into account their field position when running no huddle. especially late in the 4th. the
objective is to score and also leave as little time left as possible for the other team to answer. I see teams go no huddle
with 90+ seconds left, get a quick score, and allow the other team an opportunity"*. Under 2:00 any team behind or tied was
in the drill (no-huddle on a running clock) wherever the ball was. Now `Game._scoresLast` reads whether the drive still
fits the clock at a normal huddle (`_driveSecsNeeded` at `SCORE_LAST_PRESNAP_SECS`, plus `SCORE_LAST_CUSHION_SECS`), and
while it does the offense huddles; a coach call once a drive (clock IQ).

Run: .venv/bin/python test_score_last.py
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


def spot(*, clock=100, ballOn=15, offScore=17, defScore=21, timeouts=2, iq=1.0, quarter=4):
    """`ballOn` is yards to the end zone (15: the opponent's 15)."""
    s = Scenario()
    s.situation(quarter=quarter, clock=clock, offense='home', offScore=offScore, defScore=defScore,
                down=1, distance=10, ballOn=ballOn, offTimeouts=timeouts, defTimeouts=3)
    g = s.game
    g.clockRunning = True
    g._coachClockIQ = lambda coach: iq
    return g


class TheRedZoneWithTimeHuddles(unittest.TestCase):

    def testAtTheOpponents15With140HeHuddles(self):
        g = spot()
        self.assertTrue(g._scoresLast())
        self.assertEqual(g._classifyTempoIntent()[0], 'neutral')
        self.assertFalse(g._isNoHuddle())
        self.assertFalse(g._isHurryUp())

    def testBackedUpHeIsStillInTheDrill(self):
        g = spot(ballOn=75)
        self.assertFalse(g._scoresLast())
        self.assertEqual(g._classifyTempoIntent()[0], 'hurryUp')
        self.assertTrue(g._isNoHuddle())

    def testTheDrillComesBackWhenTheClockGetsShort(self):
        self.assertTrue(spot(clock=100, ballOn=30)._scoresLast())
        self.assertFalse(spot(clock=40, ballOn=30, timeouts=0)._scoresLast())

    def testTheMoreToSpareTheSlowerTheHuddle(self):
        tight, roomy = spot(clock=75, ballOn=20), spot(clock=115, ballOn=5)
        self.assertTrue(tight._scoresLast() and roomy._scoresLast())
        self.assertLessEqual(tight._classifyTempoIntent()[1], roomy._classifyTempoIntent()[1])


class OnlyWhenHeNeedsToScore(unittest.TestCase):

    def testALeaderIsNotTouched(self):
        self.assertFalse(spot(offScore=24, defScore=21)._scoresLast())

    def testNotWhenHeLetsTheHalfRunOut(self):
        g = spot(quarter=2, clock=20, ballOn=90, timeouts=3)
        g._halfKneelOut = lambda: True
        self.assertFalse(g._scoresLast())

    def testNotBeforeTheLastTwoMinutes(self):
        self.assertFalse(spot(clock=200)._scoresLast())


class AndAtTheHalf(unittest.TestCase):
    """Game 131: the Broads, down 7 at the LVR 15 with 1:39 left in the half and three timeouts, went no-huddle, gave the ball
    up at the 11 and handed the Residents 1:13 before the break."""

    def testTheReportedSpotHuddles(self):
        g = spot(quarter=2, clock=99, ballOn=15, offScore=0, defScore=7, timeouts=3)
        self.assertTrue(g._scoresLast())
        self.assertFalse(g._isNoHuddle())
        self.assertFalse(g._isHurryUp())

    def testAnyScoreAtTheHalf(self):
        self.assertTrue(spot(quarter=2, clock=99, offScore=14, defScore=7, timeouts=3)._scoresLast())

    def testItPlaysForTheTouchdownNotTheKick(self):
        # in field-goal range from his own 45 with 1:10: the end zone is the target, so it is still the drill
        self.assertFalse(spot(quarter=2, clock=70, ballOn=55, timeouts=1)._scoresLast())


class ItIsTheCoachsRead(unittest.TestCase):

    def testAPoorClockManagerOftenMissesIt(self):
        import random
        random.seed(4)
        seen = sum(spot(iq=0.0)._scoresLast() for _ in range(200)) / 200
        self.assertGreater(seen, 0.25)
        self.assertLess(seen, 0.55)

    def testTheReadHoldsForTheDrive(self):
        import random
        random.seed(9)
        g = spot(iq=0.5)
        first = g._scoresLast()
        self.assertTrue(all(g._scoresLast() == first for _ in range(20)))


if __name__ == '__main__':
    unittest.main()
