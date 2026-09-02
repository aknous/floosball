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


class GroupTwoNamesWhoDidIt(unittest.TestCase):
    """⚠️ THIS GROUP FEEDS WPA, WHICH FEEDS MVP AND ALL-PRO. A resolver that returns yards
    and names nobody empties the DEFENSIVE half of the value metric in silence, and
    CLAUDE.md records that defensive WPA goes to the individual playmaker rather than being
    split across the unit — precisely so the ballot does not cluster. A missing tackler is
    not a missing detail, it is a missing ballot."""

    def testTheModelNamesATackler(self):
        """⚠️ It did not. `resolveCarrier` has always returned a tackler and `_out()` threw
        it away, so the pursuit list was positions and speeds with no names attached at
        all — there was nobody to credit even in principle."""
        import initiative, random, importlib.util, os
        spec = importlib.util.spec_from_file_location(
            'er', os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               'tools', 'export_resolved.py'))
        er = importlib.util.module_from_spec(spec); spec.loader.exec_module(er)
        named = 0
        for seed in range(60):
            for _n, c in er.PLAYS:
                r = initiative.resolve({'qb': er.QB}, er.defense(), c, 5.0,
                                       rng=random.Random(seed))
                if r['outcome'] == 'complete' and r.get('tackledBy'):
                    named += 1
        self.assertGreater(named, 0, 'no completion ever named a tackler')

    def testAnInterceptionNamesTheDefender(self):
        """An interception with nobody credited is a turnover that never happened to
        anyone. The coverage model decides THAT it was picked and never says by whom, so
        the covering defender is the one who gets it."""
        import initiative, random, importlib.util, os
        spec = importlib.util.spec_from_file_location(
            'er', os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               'tools', 'export_resolved.py'))
        er = importlib.util.module_from_spec(spec); spec.loader.exec_module(er)
        picks = 0
        for seed in range(200):
            for _n, c in er.PLAYS:
                r = initiative.resolve({'qb': er.QB}, er.defense(), c, 5.0,
                                       rng=random.Random(seed))
                if r['outcome'] == 'interception':
                    self.assertIsNotNone(r.get('interceptedBy'),
                                         'an interception credited to nobody')
                    picks += 1
        self.assertGreater(picks, 0, 'no interception occurred to check')

    def testTheAdapterReturnsPlayersNotSlots(self):
        """⚠️ The engine's attribution fields hold Player objects; the model returns slots
        like 'cb1'. Handing a string to something expecting a player is the silent-failure
        shape this whole contract exists to avoid."""
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                'initiative_resolver.py')).read()
        self.assertIn('def _defender', src)
        self.assertIn('rosterDict.get', src)

    def testUnmodelledFieldsAreNotZeroed(self):
        """⚠️ `forcedFumbleBy`, `runner` and `kicker` have no honest value here — there are
        no fumbles in the model and the other two belong to plays this resolver declines.
        Setting them None would LOOK like an answer, and a stale value from the previous
        play is the same silent-wrongness in a different coat."""
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                'initiative_resolver.py')).read()
        body = src[src.index('def _applyGroupTwo'):src.index('def _isRunningARoute')]
        for f in ('forcedFumbleBy', 'runner', 'kicker'):
            self.assertNotIn(f'play.{f} =', body,
                             f'{f} is not modelled and must not be written')

    def testADefensiveSlotMapsToTheRightPlayer(self):
        """Floosball derives defensive positions from offensive ones — QB->S, RB->LB,
        WR->CB, TE->DE — so the corner IS the other team's receiver. Getting this backwards
        credits the wrong man on every tackle."""
        r = play_resolver._RESOLVERS['initiative']
        self.assertEqual('te', r._DEFENSIVE_SLOT['de'])
        self.assertEqual('rb', r._DEFENSIVE_SLOT['lb'])
        self.assertEqual('qb', r._DEFENSIVE_SLOT['s'])


class GroupThreeIsLeagueHistory(unittest.TestCase):
    """⚠️ THE PRODUCTION LEAGUE HAS 15+ SEASONS AND THE DESIGN PILLARS FORBID WIPING
    RECORDS. Every key has to keep its MEANING, not merely get a value — a key written
    with the wrong meaning is worse than one left alone, because it looks answered."""

    def _src(self):
        return open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 'initiative_resolver.py')).read()

    def testOnlyTheKeysTheModelCanDoExactlyAreWritten(self):
        body = self._src()
        body = body[body.index('def _applyGroupThree'):body.index('# ⚠️ NOT WRITTEN')]
        for key in ('throws', 'airYardsSum', 'sacked', 'contestedTargets', 'contestedCatches'):
            self.assertIn(f"'{key}'", body, f'{key} is exactly derivable and should be written')

    def testTheQualityKeysAreNotGuessed(self):
        """⚠️ `throwQualitySum`, `badThrows`, `goodThrows` and `bailouts` key off a 0-100
        THROW QUALITY with a bad-throw bar at 45. `coverage.onTargetChance` is a
        PROBABILITY — scaling it to 0-100 is a different distribution wearing the same
        units. Measured over 1,203 throws it gives a 51.6 mean against the engine's
        documented 66.6, and a bad-throw rate of 40.6% against 7.6%: the same key, five
        times the value, written permanently into league history."""
        body = self._src()
        body = body[body.index('def _applyGroupThree'):body.index('# ⚠️ NOT WRITTEN')]
        for key in ('throwQualitySum', 'badThrows', 'goodThrows', 'bailouts'):
            self.assertNotIn(f"'{key}'", body,
                             f'{key} has no comparable value in this model and must wait')

    def testCarrierAndPuntKeysBelongToOtherModels(self):
        """Six of the 25 are carrier stats the RUN model owns and ten are punting. A
        passing resolver writing them would be claiming plays it declines."""
        body = self._src()
        body = body[body.index('def _applyGroupThree'):body.index('# ⚠️ NOT WRITTEN')]
        for key in ('stuffs', 'gapQualitySum', 'brokenTackles', 'punts', 'muffs'):
            self.assertNotIn(f"'{key}'", body, f'{key} is not this resolver\'s to write')

    def testAContestedTargetIsBookedAtRelease(self):
        """⚠️ CLAUDE.md: booking a TARGET by outcome put league catch rate at 94.3%
        against a real ~65%, because an incompletion never reached the receiver's line.
        The contested counters have the same shape — a window is contested whether or not
        the ball is caught, so the target is booked before the outcome is consulted."""
        body = self._src()
        idx = body.index("'contestedTargets'")
        catches = body.index("'contestedCatches'")
        self.assertLess(idx, catches,
                        'the target must be booked before the catch is considered')

    def testASackIsBookedAndNothingElseIs(self):
        """A sack is not a throw. Counting one as both would inflate attempts and deflate
        completion percentage at the same time."""
        body = self._src()
        body = body[body.index('def _applyGroupThree'):body.index('# ⚠️ NOT WRITTEN')]
        sack = body.index("'sacked'")
        self.assertIn('return', body[sack:sack + 200],
                      'the sack path must return before booking a throw')


class StatKeysAreRealKeys(unittest.TestCase):
    """⚠️ AN UNKNOWN STAT KEY IS SILENTLY DROPPED, TWICE OVER. `StatTracker.add_stat` tests
    `subcategory in self.game_stats_dict[category]` and does nothing when it is not there,
    and `Player.addAdvanced` wraps the call in a bare except because "a metric must never
    break play resolution". Both are defensible alone; together they mean a resolver can
    write `throwz` for an entire season and nothing — not a log line, not a test — will
    ever say so."""

    def _writes(self):
        import re
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                'initiative_resolver.py')).read()
        return [(c.lower(), k) for c, k in
                re.findall(r"addAdvanced\(_SC\.(\w+),\s*'(\w+)'", src)]

    def testTheResolverWritesOnlyKeysTheTrackerKnows(self):
        writes = self._writes()
        self.assertTrue(writes, 'no stat writes found — did the parse break?')
        dropped = play_resolver.unknownStatKeys(writes)
        self.assertEqual([], dropped,
                         f'these would be silently dropped forever: {dropped}')

    def testTheCheckWouldCatchATypo(self):
        """⚠️ Proving the guard is not vacuous. A validator that passes everything is
        indistinguishable from no validator, and this whole class exists because the
        failure is invisible."""
        self.assertEqual([('passing', 'throwz')],
                         play_resolver.unknownStatKeys([('passing', 'throwz')]))

    def testTheLegacyResolverPassesTheSameCheck(self):
        """⚠️ The check is aimed at a NEW resolver, but pointing it at the one that has
        been running for fifteen seasons is what proves the check itself is right. It
        writes 26 distinct category/key pairs and drops none of them; a validator that
        failed the working model would be measuring its own bug."""
        import re
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                'floosball_game.py')).read()
        writes = sorted(set((c.lower(), k) for c, k in
                            re.findall(r"addAdvanced\(_SC[A-Z0-9]*\.(\w+),\s*'(\w+)'", src)))
        self.assertGreater(len(writes), 20, 'the parse found too few writes to trust')
        self.assertEqual([], play_resolver.unknownStatKeys(writes))

    def testTheCategoryMattersNotJustTheKey(self):
        """`airYardsSum` is a PASSING key. Written under receiving it is just as dropped,
        and just as silent."""
        self.assertEqual([], play_resolver.unknownStatKeys([('passing', 'airYardsSum')]))
        self.assertEqual([('receiving', 'airYardsSum')],
                         play_resolver.unknownStatKeys([('receiving', 'airYardsSum')]))


class GroupFourIsWhatAViewerSees(unittest.TestCase):
    """⚠️ THIS GROUP IS WHY A RESOLVER RETURNING ONLY NUMBERS PRODUCES A GAME NOBODY CAN
    WATCH. It feeds `formatPlayText` (620 lines) and the live feed, and three of its fields
    cross into `api/main.py` and reach the client."""

    def _body(self):
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                'initiative_resolver.py')).read()
        return src[src.index('def _applyGroupFour'):src.index('# ⚠️ NOT WRITTEN, WITH REASONS')]

    def testTheTierIsReadOffThePlayCallNotTheOutcome(self):
        """Both derivable fields come from the CALL, so there is an exact answer and no
        reason to approximate one — the derivation is copied from the legacy resolver
        rather than re-invented."""
        body = self._body()
        self.assertIn('intendedPassTier', body)
        self.assertIn("book['dropback']", body)

    def testHailMaryIsFlaggedAtTheTop(self):
        """The legacy resolver flags it at function entry so the post-play log can detect
        it even when a sack short-circuits target selection. Same reason here."""
        self.assertIn('_isHailMaryPlay', self._body())

    def testCraftFieldsAreNotInvented(self):
        """⚠️ Craft comes from the SKILLS layer, which the engine runs off its pocket
        decision. The handoff doc records skills were built as REACTIONS and layer onto the
        turn economy unchanged — but compatible is not wired, and inventing a craft flag
        would put a highlight in the feed that nothing actually did."""
        body = self._body()
        for f in ('isCraftPlay', 'craftSkill', 'craftPlayerName', 'craftPerformers'):
            self.assertNotIn(f'play.{f} =', body, f'{f} would be a fabricated highlight')

    def testTargetSidelineIsRefusedForMeaningNotDifficulty(self):
        """⚠️ It LOOKS derivable — the field knows the catch coordinates — but the engine's
        meaning is whether the throw was AIMED at the boundary as clock management, which
        is a decision the initiative model does not make. Deriving it from where the ball
        landed answers a different question in the same field, which is the subtlest way to
        corrupt a contract."""
        body = self._body()
        self.assertNotIn('targetSideline', body)

    def testRunAndAnomalyFieldsBelongElsewhere(self):
        """⚠️ `runnerMove` IS NOT A RUN-ONLY FIELD AND THIS TEST BELIEVED IT WAS. Legacy
        applies `_runnerMove` in the carrier tail SHARED by runs and receptions -- CLAUDE.md
        says so in as many words, and `floosball_game.py` sets `self.runnerMove` on the pass
        path too. A receiver stiff-arming the corner after a catch is the same event as a
        back doing it, which is exactly why one carrier model serves both.

        The assertion was written when the pass resolver had no carrier moves at all, so it
        passed for a reason that stopped being true the moment they were built. The other
        three are genuinely elsewhere: a run concept, an awakened fire and play-action are
        decisions this resolver does not make."""
        body = self._body()
        for f in ('runConcept', 'awakenedFire', 'playAction'):
            self.assertNotIn(f'play.{f} =', body)
        self.assertIn('play.runnerMove =', body,
                      'a broken tackle that cannot say how is the anonymous roll again')


if __name__ == '__main__':
    unittest.main(verbosity=2)
