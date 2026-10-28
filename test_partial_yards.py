"""Partial yards, the spot across the field, and great catches (owner, 2026-10-28).

⚠️ PARTIAL YARDS: *"can we make yards be partial? ... in football theres the possibility of 'inches'"*. The field downs
a carrier at an exact spot; the game rounded every gain to a whole yard, so a back 0.4 short of the sticks had the first
down and one 0.4 short of the goal line scored. A physical game keeps the true spot of the ball and of the line to gain,
decides first downs and scores on them, and keeps whole yards for the box score (`Game._partialYards`).

⚠️ THE LATERAL SPOT: the next snap is where the last play ended -- between the hashes where he went down, on the nearer
hash outside them, back where it was after a ball not caught (`physical_resolver._settle`).

⚠️ GREAT CATCHES: a catch made at `GREAT_CATCH_CHANCE` (70%) or less is great; a miss at those odds, or after a dive or
a leap, is no drop (NFL charting: a drop is a ball he should have held with normal effort).

Run: .venv/bin/python test_partial_yards.py
"""
import os
import sys
import types
import unittest
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import logging
logging.disable(logging.CRITICAL)

if 'floosball_game' not in sys.modules:
    _stub = types.ModuleType('floosball_game')
    _stub.Game = type('G', (), {})
    sys.modules['floosball_game'] = _stub
    import managers.timingManager  # noqa: F401
    del sys.modules['floosball_game']

import floosball_game as FG  # noqa: E402
import field_state as FS  # noqa: E402
import physical_resolver as PR  # noqa: E402
import play_text as PT  # noqa: E402


def _game(yte, ytg, physical=True):
    g = FG.Game.__new__(FG.Game)
    g._physical = physical
    g.offensiveTeam = NS(abbr='OFF')
    g.yardsToEndzone, g.yardsToFirstDown = yte, ytg
    g._trueSpot = g._trueMarker = g._spotY = None
    g.gameRules = NS(firstDownDistance=10)
    return g


def _snap(g, trueYte, markerAt):
    """Place the ball and the line to gain exactly, as the main loop leaves them after a play."""
    g._trueSpot = (g.offensiveTeam, g.yardsToEndzone, trueYte)
    g._trueMarker = (g.offensiveTeam, g.yardsToEndzone - g.yardsToFirstDown, markerAt)


class PartialYards(unittest.TestCase):

    def testTheOfficialSpotNeverReadsTheGoalLineShortOfIt(self):
        self.assertEqual(FG.Game.officialSpot(0.3), 1)
        self.assertEqual(FG.Game.officialSpot(0.0), 0)
        self.assertEqual(FG.Game.officialSpot(-2.0), 0)
        self.assertEqual(FG.Game.officialSpot(99.7), 99)
        self.assertEqual(FG.Game.officialSpot(100.0), 100)
        self.assertEqual(FG.Game.officialSpot(10.5), 11)
        self.assertEqual(FG.Game.officialSpot(10.49), 10)

    def testAFirstDownIsDecidedOnTheTrueSpot(self):
        # 3rd & 1 at the 39.6, the marker 0.9 yd off: a 0.7-yd plunge is a whole yard on the box score
        g = _game(40, 1)
        _snap(g, 39.6, 38.7)
        self.assertEqual(PR._gain(g, 0.7), 1)                     # 39.6 -> 38.9: the 40 to the 39...
        play = NS(game=g, yardage=1, _trueSpotAfter=38.9)
        self.assertFalse(g._earnsFirstDown(play))                 # ...but he is 0.2 short
        play = NS(game=g, yardage=1, _trueSpotAfter=38.7)
        self.assertTrue(g._earnsFirstDown(play))                  # on the line is a first down

    def testShortOfTheGoalLineIsNotATouchdown(self):
        g = _game(1, 1)
        _snap(g, 0.8, 0.0)
        self.assertEqual(PR._gain(g, 0.5), 0)                     # 0.3 yd out: still the 1
        self.assertEqual(PR._gain(g, 0.8), 1)                     # across it: the whole yard to the goal

    def testTheDistanceToGoFollowsTheTrueMarker(self):
        g = _game(45, 5)
        _snap(g, 45.3, 40.6)                                      # 4.7 to go
        g.yardsToEndzone -= 4                                     # the main loop moves the whole yards: a 4-yd gain
        g.yardsToFirstDown -= 4
        g._settleTrueSpot(41.1, False, 40.6)                      # really 4.2 yards: 0.5 to go
        self.assertEqual(g.yardsToFirstDown, 1)
        self.assertAlmostEqual(g.trueYardsToGo(), 0.5)
        self.assertAlmostEqual(g.trueYardsToEndzone(), 41.1)

    def testAnotherCarryOfTheBallFallsBackToWholeYards(self):
        g = _game(45, 5)
        _snap(g, 45.3, 40.6)
        g.yardsToEndzone = 80                                     # a kick, a turnover: the whole yard moved under it
        self.assertEqual(g.trueYardsToEndzone(), 80.0)
        g.yardsToEndzone = 45
        g.offensiveTeam = NS(abbr='DEF')                          # the other side has the ball
        self.assertEqual(g.trueYardsToEndzone(), 45.0)

    def testALegacyGameKeepsWholeYards(self):
        g = _game(40, 1, physical=False)
        self.assertEqual(PR._gain(g, 0.5), 0)
        self.assertTrue(g._earnsFirstDown(NS(yardage=1)))


class LateralSpot(unittest.TestCase):

    def _settled(self, endY, snapY=1.0, yards=3.0):
        g = _game(50, 10)
        _snap(g, 50.0, 40.0)
        play = NS(game=g, yardage=3, _snapHashY=snapY)
        PR._settle(play, yards, endY)
        return play._spotY

    def testBetweenTheHashesItStaysWhereHeWentDown(self):
        self.assertAlmostEqual(self._settled(-2.0), -1.0)

    def testOutsideTheHashesItGoesToTheNearerOne(self):
        self.assertAlmostEqual(self._settled(12.0), FS.HASH_Y)
        self.assertAlmostEqual(self._settled(-30.0), -FS.HASH_Y)

    def testABallNotCaughtGoesBackToTheSnap(self):
        self.assertAlmostEqual(self._settled(None, snapY=-2.2, yards=0.0), -2.2)


class GreatCatches(unittest.TestCase):

    def testTheGradeIsHisOddsOfHoldingIt(self):
        f = NS(catchChance=0.40)
        self.assertTrue(FS._graded(f, {'kind': 'catch how', 'by': 'wr1', 'how': ''}).get('great'))
        f = NS(catchChance=0.60)
        self.assertFalse(FS._graded(f, {'kind': 'catch how', 'by': 'wr1', 'how': ''}).get('great'))
        f = NS(catchChance=None)                                  # a power catch: no odds, no grade
        self.assertFalse(FS._graded(f, {'kind': 'catch how', 'by': 'wr1', 'how': ''}).get('great'))

    def testTheTextSaysSo(self):
        self.assertEqual(PT._catchHow({'catchNote': {'kind': 'catch how', 'how': '', 'great': True}}), ', a great catch')
        self.assertEqual(PT._catchHow({'catchNote': {'kind': 'catch how', 'how': 'diving', 'great': True}}),
                         ', a spectacular diving catch')
        self.assertEqual(PT._catchHow({'catchNote': {'kind': 'catch how', 'how': 'diving'}}), ', a diving catch')

    def testAHardMissIsNoDrop(self):
        import live_credit as LC
        for note, drop, miss in (({'kind': 'dropped', 'by': 'wr1'}, 1, 0),
                                 ({'kind': 'dropped', 'by': 'wr1', 'effort': True}, 0, 1)):
            got = {'drop': 0, 'miss': 0}
            rcv = NS(addPassDrop=lambda reg: got.__setitem__('drop', got['drop'] + 1),
                     addRcvPassTarget=lambda reg: None, addAdvanced=lambda *a: None)
            qb = NS(addPassAttempt=lambda reg: None, addAdvanced=lambda *a: None,
                    addMissedPass=lambda reg: got.__setitem__('miss', got['miss'] + 1))
            play = NS(game=NS(isRegularSeasonGame=True), passer=qb, receiver=rcv, passIsDropped=False)
            LC.creditPass(play, {'outcome': 'incomplete', 'catchNote': note})
            self.assertEqual((got['drop'], got['miss']), (drop, miss), note)


class PuntOutOfBounds(unittest.TestCase):
    """⚠️ A punt out of bounds is spotted where it crossed the sideline (owner, 2026-10-28: *"if it lands out of bounds
    ... the ball gets spotted where it actually crossed out of bounds in the air, not placed laterally from there it came
    down"*)."""

    def _field(self):
        return NS(hashY=0.0)

    def testOverTheSidelineInTheAirIsOutWhereItCrossed(self):
        import punt as PU
        lo, hi = FS.sidelines(self._field())
        # kicked from (40, 0) to land at (0, hi + 10): it crosses the sideline four fifths of the way along its path
        ball = NS(total=4.0, posAt=lambda t: (40.0 - 10.0 * t, (hi + 10.0) * t / 4.0, 10.0 * t * (4.0 - t)))
        at = PU._flightOutOfBounds(self._field(), ball)
        self.assertIsNotNone(at)
        self.assertAlmostEqual(at[0], 40.0 * (1.0 - hi / (hi + 10.0)), delta=0.3)
        self.assertNotAlmostEqual(at[0], 0.0, delta=5.0)          # not level with where it came down

    def testInBoundsItIsNotOut(self):
        import punt as PU
        ball = NS(total=4.0, posAt=lambda t: (40.0 - 10.0 * t, 2.0 * t, 10.0 * t * (4.0 - t)))
        self.assertIsNone(PU._flightOutOfBounds(self._field(), ball))

    def testRollingOutIsOutWhereItCrossed(self):
        import punt as PU
        lo, hi = FS.sidelines(self._field())
        at = PU._sidelineCrossing(self._field(), (20.0, hi - 1.0), (18.0, hi + 1.0))
        self.assertAlmostEqual(at[0], 19.0)
        self.assertAlmostEqual(at[1], hi)


if __name__ == '__main__':
    unittest.main()
