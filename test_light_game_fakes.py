"""A fake punt or field goal on the physical field is handed back as the run or pass it became (`physical_resolver._applyFake`).

These pin the hand-off, not how often a coach fakes (that is `punt.chooseFake` / `fieldgoal.chooseFake`)."""
import logging
import types
import unittest

logging.disable(logging.CRITICAL)

import light_game                          # noqa: F401  (the circular-import dance)
import physical_resolver as LG
from floosball_game import PlayType as PT, PlayResult as PR


def _play(yte=40, ytg=3, down=4):
    game = types.SimpleNamespace(yardsToEndzone=yte, yardsToSafety=100 - yte, yardsToFirstDown=ytg, down=down)
    roster = lambda: {s: types.SimpleNamespace(slot=s) for s in ('qb', 'rb', 'wr1', 'wr2', 'te', 'k')}
    return types.SimpleNamespace(game=game, offense=types.SimpleNamespace(rosterDict=roster()),
                                 defense=types.SimpleNamespace(rosterDict=roster()), playType=PT.Punt)


class TheFakeBecomesThePlay(unittest.TestCase):
    def testAConvertedRunIsAFirstDownForTheMan(self):
        p = _play()
        LG._applyFake(p, {'fake': 'snap', 'carrier': 'pp', 'gain': 4.6}, 60.0, {'pp': 'rb'}, 'punt')
        self.assertIs(p.playType, PT.Run)
        self.assertIs(p.runner, p.offense.rosterDict['rb'])
        self.assertEqual(p.yardage, 5)
        self.assertEqual(p.playResult, PR.FirstDown)
        self.assertTrue(p.isFake)

    def testAnIncompleteFakeIsNoGainOnTheLastDown(self):
        p = _play()
        LG._applyFake(p, {'fake': 'pass', 'target': 'pw1', 'caught': False, 'gain': 0.0}, 60.0, {'pw1': 'te'}, 'punt')
        self.assertIs(p.playType, PT.Pass)
        self.assertIs(p.passer, p.offense.rosterDict['k'])            # the punter threw it
        self.assertFalse(p.isPassCompletion)
        self.assertEqual(p.yardage, 0)
        self.assertNotIn(p.playResult, (PR.FirstDown, PR.Touchdown))

    def testAFieldGoalFakeTouchdownScores(self):
        p = _play(yte=12)
        LG._applyFake(p, {'fake': 'pass', 'target': 'lw1', 'caught': True, 'touchdown': True, 'gain': 12.0}, 88.0,
                      {'lw1': 'te'}, 'fg')
        self.assertIs(p.passer, p.offense.rosterDict['qb'])           # the holder is the quarterback
        self.assertIs(p.receiver, p.offense.rosterDict['te'])
        self.assertEqual(p.playResult, PR.Touchdown)

    def testAnInterceptionIsTheDefensesWithItsReturn(self):
        p = _play()
        LG._applyFake(p, {'fake': 'pass', 'target': 'pw2', 'intercepted': 'f3', 'spotReal': 52.0, 'gain': 0.0},
                      60.0, {'pw2': 'wr1', 'f3': 'rb'}, 'punt')
        self.assertTrue(p.isInterception)
        self.assertIs(p.interceptedBy, p.defense.rosterDict['rb'])
        self.assertEqual(p.yardage, -8)                               # the ball ended eight yards behind the line
        self.assertTrue(p._physicalReturn)                            # the game does not run it back again


if __name__ == '__main__':
    unittest.main()
