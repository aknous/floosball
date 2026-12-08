"""A pick fumbled back on the return is the offense's ball (owner, 2026-12-07, game 161 Q3 10:00).

`initiative.runItBack` reported `fumbledBack` and nothing read it, so the interceptors kept the ball. `_handTurnover` now
marks the play `turnoverWonBack` with the gain to where the ball ended, and the game gives the offense a new series there.

Run: .venv/bin/python test_pick_fumbled_back.py
"""
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import logging
logging.disable(logging.CRITICAL)
import physical_resolver as PR
import field_state as FS


def fakePlay(ret, toEndzone=60, toSafety=40):
    g = types.SimpleNamespace(yardsToEndzone=toEndzone, yardsToSafety=toSafety, _partialYards=lambda: False)
    dfn = types.SimpleNamespace(rosterDict={'qb': 'the safety'})
    return types.SimpleNamespace(game=g, defense=dfn, isInterception=True), {'toEndzone': toEndzone}


class AFumbledBackPick(unittest.TestCase):

    def ret(self, **kw):
        los = FS.GOAL_LINE - 60
        r = {'by': 's', 'fromX': los + 15, 'spotX': los + 12, 'yards': 3.0, 'touchdown': False, 'touchback': False,
             'outOfBounds': False, 'fumbledBack': True, 'theyScored': False}
        r.update(kw)
        return r

    def testTheOffenseKeepsItWhereTheBallEnded(self):
        play, sit = fakePlay(None)
        PR._handTurnover(play, {'turnoverReturn': self.ret()}, sit)
        self.assertTrue(play.turnoverWonBack)
        self.assertFalse(play.turnoverWonBackScored)
        self.assertEqual(play.yardage, 12)
        self.assertEqual(play.returnYardage, 0)
        self.assertTrue(play.isInterception)          # the passer still threw it

    def testTheyCanTakeItIn(self):
        play, sit = fakePlay(None)
        PR._handTurnover(play, {'turnoverReturn': self.ret(theyScored=True)}, sit)
        self.assertTrue(play.turnoverWonBackScored)
        self.assertEqual(play.yardage, 60)

    def testNeverASafetyOrAScoreShortOfTheLine(self):
        los = FS.GOAL_LINE - 60
        play, sit = fakePlay(None)
        PR._handTurnover(play, {'turnoverReturn': self.ret(spotX=los - 45)}, sit)
        self.assertEqual(play.yardage, -39)            # his own 1, not his end zone
        play, sit = fakePlay(None)
        PR._handTurnover(play, {'turnoverReturn': self.ret(spotX=los + 70)}, sit)
        self.assertEqual(play.yardage, 59)

    def testAPlainReturnIsStillTheirs(self):
        play, sit = fakePlay(None)
        PR._handTurnover(play, {'turnoverReturn': self.ret(fumbledBack=False)}, sit)
        self.assertFalse(getattr(play, 'turnoverWonBack', False))


class ItIsANewSeries(unittest.TestCase):

    def testEarnsTheFirstDown(self):
        import floosball_game as FG
        g = types.SimpleNamespace(_partialYards=lambda: False, yardsToFirstDown=10)
        p = types.SimpleNamespace(turnoverWonBack=True, yardage=-4)
        self.assertTrue(FG.Game._earnsFirstDown(g, p))


if __name__ == '__main__':
    unittest.main()
