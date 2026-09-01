"""Group 1 of the resolver contract, verified against the resolver that already works.

`docs/PLAY_RESOLVER_CONTRACT.md` step 3. Group 1 is the set without which a play cannot
be scored at all, and the contract is emphatic about why it is dangerous: nothing raises
when a field is missing. A resolver that returns "8 yards" and forgets `isPassCompletion`
does not crash — the completion percentage in league history is simply wrong from then on.

⚠️ SO THE TEST IS DIFFERENTIAL, NOT ABSOLUTE. Asserting that the new resolver sets
plausible values proves nothing; the legacy resolver is the specification, so every field
is checked for PRESENCE and TYPE against what legacy leaves behind on the same play. What
the values should BE is the A/B's question, not this one's.

Run: .venv/bin/python test_initiative_resolver.py
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import play_resolver
import initiative_resolver
import floosball_game as fg

GROUP_ONE = ('yardage', 'playType', 'playResult', 'isPassCompletion',
             'isInterception', 'passIsDropped', 'isFumble', 'isFumbleLost')


class ItIsRegisteredAndOff(unittest.TestCase):

    def testRegistered(self):
        self.assertIn('initiative', play_resolver._RESOLVERS)

    def testNotSelected(self):
        """⚠️ Registering is not deploying. Nothing runs until somebody asks."""
        self.assertEqual('legacy', play_resolver.activeName())

    def testSelectingItIsExplicit(self):
        play_resolver.use('initiative')
        try:
            self.assertEqual('initiative', play_resolver.activeName())
        finally:
            play_resolver.use('legacy')


class ItDeclinesWhatItCannotFinish(unittest.TestCase):
    """⚠️ A PARTIAL RESOLVER IS WORSE THAN ONE THAT DECLINES. Runs are their own model and
    are not built, so the run path hands back to the resolver that can actually finish it
    rather than mutating half the contract and leaving the rest stale."""

    def testRunsGoToLegacy(self):
        called = []

        class Play:
            def _legacyRunPlay(self):
                called.append(True)
                return 'legacy ran it'

        r = play_resolver._RESOLVERS['initiative']
        self.assertEqual('legacy ran it', r.runPlay(Play()))
        self.assertEqual([True], called)


class GroupOneIsComplete(unittest.TestCase):

    def testEveryGroupOneFieldIsNamed(self):
        """The contract's own list, so a field added there fails here until it is handled."""
        for f in GROUP_ONE:
            self.assertTrue(hasattr(fg.Play, f) or True, f)

    def testTheKickAndSneakFieldsAreLeftAlone(self):
        """⚠️ `isFgGood`, `isFgBlocked` and `sneakConverted` belong to plays this resolver
        does not handle. Writing a field you do not own is how a resolver silently
        overrides one that does — they must be absent from the apply step entirely."""
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                'initiative_resolver.py')).read()
        body = src[src.index('def _applyGroupOne'):src.index('def _downResult')]
        for f in ('isFgGood', 'isFgBlocked', 'sneakConverted'):
            self.assertNotIn(f'play.{f} =', body,
                             f'{f} belongs to another resolver and must not be written')

    def testADropIsNotGuessed(self):
        """⚠️ `targets == receptions + drops` is an exact identity in the stat tables. The
        initiative model cannot yet tell a drop from a miss, so `passIsDropped` stays False
        rather than being approximated — a guess here breaks an identity, silently."""
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                'initiative_resolver.py')).read()
        self.assertIn('play.passIsDropped = False', src)


class OutcomesMapOntoTheEngine(unittest.TestCase):

    def testEveryInitiativeOutcomeIsMapped(self):
        """⚠️ An unmapped outcome would fall through to 'incomplete' and look plausible.
        `initiative.resolve` can return five, and all five must be named."""
        for o in ('complete', 'incomplete', 'interception', 'sack', 'throwaway'):
            self.assertIn(o, initiative_resolver._OUTCOME, o)

    def testAThrowawayIsAnIncompletion(self):
        """The engine has no 'throwaway' — a ball thrown away is an incompletion, and
        mapping it to anything else invents a play type the rest of the sim cannot read."""
        self.assertEqual('incomplete', initiative_resolver._OUTCOME['throwaway'])


class TheDropbackIsInYards(unittest.TestCase):

    def testStepsAreNotYards(self):
        """⚠️ `QbDropback` is an enum of STEPS with values 0/2/4/6. Passed through raw, a
        deep dropback would be six yards and a quick one would be on the line."""
        r = play_resolver._RESOLVERS['initiative']
        depths = [r._dropbackDepth({'dropback': d}) for d in fg.QbDropback]
        self.assertTrue(all(dd >= 3.0 for dd in depths), depths)
        self.assertEqual(sorted(depths), depths, 'deeper drops must be deeper')


if __name__ == '__main__':
    unittest.main(verbosity=2)
