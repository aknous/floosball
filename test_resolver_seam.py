"""The resolution seam ships no behaviour change, and here is the proof.

`docs/PLAY_RESOLVER_CONTRACT.md` step 2: put an interface in front of the existing
resolver with the existing resolver behind it, and prove the seam while the old model is
still the one running. Everything after it becomes an A/B against a control arm rather
than a rewrite with nothing to compare against.

⚠️ THE PROOF IS THE RNG STREAM, NOT A SCORE COMPARISON. Two sims that happen to produce
the same score prove nothing — the engine has id-dependent behaviour and a paired offline
harness has already been measured drifting 3.9 points a game between two IDENTICALLY
configured arms. What can be proved is that the dispatch consumes no randomness, so with
`legacy` selected the stream reaching the resolver is untouched.

Run: .venv/bin/python test_resolver_seam.py
"""

import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import play_resolver
import floosball_game


class TheSeamExists(unittest.TestCase):

    def testLegacyIsTheDefault(self):
        """⚠️ Nothing changes until somebody chooses. A seam that defaults to the new
        model is not a seam, it is a deployment."""
        self.assertEqual('legacy', play_resolver.activeName())

    def testTheEntryPointsKeptTheirNames(self):
        """74 call sites reach these, so the seam had to go INSIDE `Play`."""
        self.assertTrue(callable(floosball_game.Play.passPlay))
        self.assertTrue(callable(floosball_game.Play.runPlay))

    def testTheOldResolverIsStillThere(self):
        """It was renamed, not moved. Moving two thousand lines cannot be reviewed for
        behaviour change, and the whole value of this step is having nothing to review."""
        self.assertTrue(callable(floosball_game.Play._legacyPassPlay))
        self.assertTrue(callable(floosball_game.Play._legacyRunPlay))

    def testAnUnknownResolverRaises(self):
        """⚠️ Silently falling back to the old model would make an A/B measure nothing —
        the arm under test would quietly be the control."""
        with self.assertRaises(ValueError):
            play_resolver.use('does-not-exist')
        self.assertEqual('legacy', play_resolver.activeName())

    def testSelectingIsReversible(self):
        class Fake(play_resolver.PlayResolver):
            name = 'fake-for-test'
            def passPlay(self, play, playKey): return 'pass'
            def runPlay(self, play): return 'run'
        play_resolver.register(Fake())
        try:
            play_resolver.use('fake-for-test')
            self.assertEqual('fake-for-test', play_resolver.activeName())
        finally:
            play_resolver.use('legacy')
        self.assertEqual('legacy', play_resolver.activeName())


class TheDispatchIsFree(unittest.TestCase):
    """⚠️ THIS IS THE LOAD-BEARING TEST. If the dispatch consumed a single random draw,
    every downstream roll would shift and 'no behaviour change' would be false in a way no
    score comparison could reliably detect."""

    def testDispatchDrawsNoRandomness(self):
        calls = []

        class Recorder(play_resolver.PlayResolver):
            name = 'recorder'
            def passPlay(self, play, playKey):
                calls.append(('pass', playKey))
            def runPlay(self, play):
                calls.append(('run',))

        play_resolver.register(Recorder())
        try:
            play_resolver.use('recorder')
            play = object.__new__(floosball_game.Play)

            random.seed(1234)
            before = [random.random() for _ in range(5)]

            random.seed(1234)
            floosball_game.Play.passPlay(play, 'someKey')
            floosball_game.Play.runPlay(play)
            after = [random.random() for _ in range(5)]

            self.assertEqual(before, after,
                             "the dispatch moved the RNG stream, so the seam is not free")
            self.assertEqual([('pass', 'someKey'), ('run',)], calls)
        finally:
            play_resolver.use('legacy')

    def testTheResolverGetsThePlayAndTheKey(self):
        """A resolver mutates the `Play`; it cannot do that without being handed it."""
        seen = {}

        class Catcher(play_resolver.PlayResolver):
            name = 'catcher'
            def passPlay(self, play, playKey):
                seen['play'], seen['key'] = play, playKey
            def runPlay(self, play):
                seen['runPlay'] = play

        play_resolver.register(Catcher())
        try:
            play_resolver.use('catcher')
            play = object.__new__(floosball_game.Play)
            floosball_game.Play.passPlay(play, 'k')
            floosball_game.Play.runPlay(play)
            self.assertIs(play, seen['play'])
            self.assertIs(play, seen['runPlay'])
            self.assertEqual('k', seen['key'])
        finally:
            play_resolver.use('legacy')


class TheContractIsDeclaredAndChecked(unittest.TestCase):
    """⚠️ THE CONTRACT WAS ONLY EVER IN A DOCUMENT, which is why a missing field is silent:
    `Play.__init__` sets 86 defaults, so a resolver that never touches `isPassCompletion`
    leaves it False — and False does not read as "nobody answered", it reads as an
    incompletion, forever, in league history. Declaring it lets the seam CHECK."""

    def testTheAuditIsOffByDefault(self):
        """A league does not need to check a resolver that has run for a season."""
        self.assertFalse(play_resolver.AUDIT)

    def testItNamesEveryFieldAResolverForgot(self):
        class Forgetful(play_resolver.PlayResolver):
            name = 'forgetful-test'
            def passPlay(self, play, playKey):
                play.yardage = 8          # "8 yards" and nothing else
            def runPlay(self, play):
                pass

        play_resolver.register(Forgetful())
        play = object.__new__(floosball_game.Play)
        for group in play_resolver.CONTRACT.values():
            for f in group:
                setattr(play, f, None)

        play_resolver.clearAudit()
        play_resolver.AUDIT = True
        play_resolver.use('forgetful-test')
        try:
            floosball_game.Play.passPlay(play, 'Mesh')
        finally:
            play_resolver.use('legacy')
            play_resolver.AUDIT = False

        rows = play_resolver.auditReport()
        self.assertEqual(1, len(rows))
        missing = rows[0]['unwritten']
        self.assertIn('outcome.isPassCompletion', missing)
        self.assertIn('attribution.tackledBy', missing)
        self.assertNotIn('outcome.yardage', missing, 'a field that WAS written was flagged')

    def testAResolverIsNotBlamedForPlaysItDeclines(self):
        """⚠️ A kick's result is not a passing resolver's to write. Calling that "missing"
        would train people to ignore the audit, which is worse than not having one."""
        self.assertIn('isFgGood', play_resolver.NOT_MINE['pass'])
        self.assertIn('forcedFumbleBy', play_resolver.NOT_MINE['pass'])

    def testTheFastPathStillDrawsNoRandomness(self):
        """⚠️ The audit must not creep into the model. With it off the dispatch is one
        lookup and a call, which is what makes the seam provably free."""
        import random
        class Quiet(play_resolver.PlayResolver):
            name = 'quiet-test'
            def passPlay(self, play, playKey): pass
            def runPlay(self, play): pass
        play_resolver.register(Quiet())
        play_resolver.use('quiet-test')
        try:
            play = object.__new__(floosball_game.Play)
            random.seed(99)
            before = [random.random() for _ in range(4)]
            random.seed(99)
            floosball_game.Play.passPlay(play, 'k')
            after = [random.random() for _ in range(4)]
            self.assertEqual(before, after)
        finally:
            play_resolver.use('legacy')


if __name__ == '__main__':
    unittest.main(verbosity=2)
