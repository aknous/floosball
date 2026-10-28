"""A play the clock ran out on never happened.

⚠️ THE HUDDLE WAS CHARGED AFTER THE PLAY HAD BEEN PLAYED (owner, 2026-10-28, the MEX/SFP film, Q1 0:08: *"the receiver
catches the ball and is clearly at least 3 yards past the LOS, but the ball is spotted right at the LOS"*). A run or a
pass is played inside `playCaller`, and the huddle came off the clock after it; when the huddle ran the quarter out the
loop broke and threw the play away -- but it had already been credited, fed and filmed. That one was a 3-yard screen the
receiver (1 catch for 0 -> 2 for 3) and the passer kept, while the next quarter opened on the same down at the same spot.
Now the play takes the huddle the instant before it is played (`Game._snapNow`), and a clock that runs out in it stops
the play before anything of it happens (`_ClockRanOut`).

Run: .venv/bin/python test_no_phantom_snap.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import logging
logging.disable(logging.CRITICAL)

import managers  # noqa: F401  -- breaks the floosball_game circular import
import floosball_game as fg
import play_resolver


class StubGame:
    _snapNow = fg.Game._snapNow
    _preSnap = fg.Game._preSnap

    def __init__(self, secs, huddle=20, running=True):
        self.gameClockSeconds = secs
        self.clockRunning = running
        self._snapPending = True
        self._huddle = huddle
        self._deadBallAdminSeconds = 0
        self.play = type('P', (), {'playType': None})()
        self.tempo = 0

    def recordTempoIntent(self):
        self.tempo += 1

    def _maybeCallTimeoutToSaveSnap(self):
        pass

    def calculatePreSnapTime(self):
        return self._huddle

    def consumeGameTime(self, secs):
        self.gameClockSeconds -= secs

    def checkTwoMinuteWarning(self):
        pass


class ThePlay:
    """Just enough of `Play` to call its own `runPlay` / `passPlay`."""
    runPlay = fg.Play.runPlay
    passPlay = fg.Play.passPlay

    def __init__(self, game):
        self.game = game

    def _tallyPassFacing(self):
        pass


class NoPhantomSnap(unittest.TestCase):

    def setUp(self):
        self.played = []
        self._dispatch = play_resolver.dispatch
        play_resolver.dispatch = lambda play, kind, *a: self.played.append(kind)
        fg._play_resolver.dispatch = play_resolver.dispatch

    def tearDown(self):
        play_resolver.dispatch = self._dispatch
        fg._play_resolver.dispatch = self._dispatch

    def testTheClockRunningOutInTheHuddleStopsThePlayBeforeItIsPlayed(self):
        g = StubGame(secs=8)
        with self.assertRaises(fg._ClockRanOut):
            ThePlay(g).passPlay('Play1')
        self.assertEqual(self.played, [])                 # nothing of it was played, credited or filmed
        self.assertLessEqual(g.gameClockSeconds, 0)

    def testWithTimeLeftTheHuddleComesOffFirstThenThePlay(self):
        g = StubGame(secs=60)
        ThePlay(g).runPlay()
        self.assertEqual(self.played, ['runPlay'])
        self.assertEqual(g.gameClockSeconds, 40)
        self.assertEqual(g.tempo, 1)

    def testOneHuddleASnap(self):
        g = StubGame(secs=60)
        p = ThePlay(g)
        p.runPlay()
        p.runPlay()                                       # an RPO's second look, a conversion: no second huddle
        self.assertEqual(g.gameClockSeconds, 40)
        self.assertEqual(g.tempo, 1)

    def testAStoppedClockCostsNothing(self):
        g = StubGame(secs=3, running=False)
        ThePlay(g).runPlay()
        self.assertEqual(self.played, ['runPlay'])
        self.assertEqual(g.gameClockSeconds, 3)

    def testItIsNotAnException(self):
        # a broad `except Exception` anywhere in the play caller must not swallow it
        self.assertFalse(issubclass(fg._ClockRanOut, Exception))


if __name__ == '__main__':
    unittest.main()
