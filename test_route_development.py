"""Routes develop, and that is what makes holding the ball a decision.

⚠️ WITHOUT THIS THE POCKET SEQUENCE IS ONLY A COUNTDOWN. `calculateReceiverOpenness` is
called once per receiver and returns a number, so openness never changes — which means
waiting can never pay, the correct play is always to bail at the first checkpoint, and
every quarterback is the same cautious quarterback. Development is the other half of the
trade:

    hold on and the deep route arrives — but the pocket degrades while you wait.

The shape, with a base openness of 60 on every route across a four-checkpoint drop:

    cp     short   medium    long    deep    best
     1      60.0     46.8    33.6    20.4    short
     2      51.0     60.0    46.8    33.6    medium
     3      43.3     51.0    60.0    46.8    long
     4      36.8     43.3    51.0    60.0    deep

⚠️ THE ORDERING ROTATES, and that is the whole point — a single sample can only ever
produce one ordering, which is why a quarterback currently has no reason to wait for
anything.

Run: .venv/bin/python test_route_development.py
"""
import os, random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import routes  # noqa: E402

TIERS = ('short', 'medium', 'long', 'deep')


class EveryRouteArrivesOnItsOwnSchedule(unittest.TestCase):

    def testEachTierPeaksAtItsOwnCheckpoint(self):
        for tier in TIERS:
            peak = routes.peakFor(tier)
            self.assertAlmostEqual(routes.developmentFactor(tier, peak), 1.0, places=6)

    def testTheyPeakInDepthORDER(self):
        peaks = [routes.peakFor(t) for t in TIERS]
        self.assertEqual(peaks, sorted(peaks))
        self.assertEqual(len(set(peaks)), len(TIERS), 'two tiers peak together')

    def testAnUnknownTierFallsBackRatherThanCrashing(self):
        self.assertEqual(routes.peakFor('nonsense'), routes.DEFAULT_PEAK)


class DepthDecidesHowEarlyIsTOOEarly(unittest.TestCase):
    """⚠️ THE BUG THE FIRST DRAFT HAD. It interpolated from a floor to 1.0 across each
    route's OWN span, so medium, long and deep were all equally unavailable at checkpoint
    1 — the one place they should differ most. A seven-step concept and a five-step one
    looked identical on the first read."""

    def testDeeperRoutesAreLessAvailableOnTheFirstRead(self):
        first = [routes.developmentFactor(t, 1) for t in TIERS]
        self.assertEqual(first, sorted(first, reverse=True),
                         f'depth does not order availability at checkpoint 1: {first}')
        self.assertEqual(len(set(first)), len(TIERS),
                         'two tiers are equally available early — depth is not deciding')

    def testADeepRouteIsNotUNCOVERABLEEarly(self):
        """Not zero: he is not there YET. A QB who throws it anyway should be making a bad
        decision rather than an impossible one."""
        self.assertGreater(routes.developmentFactor('deep', 1), 0.0)
        self.assertGreaterEqual(routes.developmentFactor('deep', 1), routes.PRE_PEAK_FLOOR)


class BeingLateIsSurvivableAndBeingEarlyIsNot(unittest.TestCase):

    def testTheDecayIsGentlerThanTheRISE(self):
        """A route springs open at its break and the defender closes gradually."""
        rise = 1.0 - routes.developmentFactor('deep', 3)          # one checkpoint early
        decay = 1.0 - routes.developmentFactor('short', 2)        # one checkpoint late
        self.assertGreater(rise, decay,
                           'being a beat early should cost more than being a beat late')

    def testDevelopmentNeverEXCEEDSTheBaseSample(self):
        """It says WHEN a receiver reaches his ceiling on this snap, never that he beats
        it — the base sample is still the receiver-vs-coverage contest."""
        for tier in TIERS:
            for cp in range(1, 6):
                self.assertLessEqual(routes.developmentFactor(tier, cp), 1.0)
                self.assertLessEqual(routes.opennessAt(60, tier, cp), 60.0)

    def testOpennessStaysOnScale(self):
        self.assertEqual(routes.opennessAt(-10, 'short', 1), 0.0)
        self.assertEqual(routes.opennessAt(500, 'short', 1), 100.0)


class TheBESTTargetChanges(unittest.TestCase):
    """⚠️ THE ASSERTION THE WHOLE MODULE EXISTS FOR. One sample gives one ordering
    forever; this is what gives a quarterback something to wait for."""

    def testTheReadWalksOutwardsAsTheCheckpointsPass(self):
        targets = [{'openness': 60, 'route': t} for t in TIERS]
        picked = [routes.bestAt(targets, cp)['route'] for cp in (1, 2, 3, 4)]
        self.assertEqual(picked, list(TIERS),
                         f'the read did not walk short-to-deep: {picked}')

    def testAWIDEOPENShortRouteStillWinsLate(self):
        """Development is a multiplier on a real sample, not a replacement for it — a
        receiver who genuinely beat his man early should not be discarded because the
        clock moved on."""
        targets = [{'openness': 95, 'route': 'short'}, {'openness': 30, 'route': 'deep'}]
        self.assertEqual(routes.bestAt(targets, 4)['route'], 'short')

    def testAnEmptyTargetListIsNoneRatherThanAnError(self):
        self.assertIsNone(routes.bestAt([], 1))

    def testItReadsAnEnumROUTEAsWellAsAString(self):
        """`selectPassTarget` builds targets carrying a PassType, not a name."""
        class _T:
            name = 'deep'
        targets = [{'openness': 60, 'route': _T()}, {'openness': 60, 'route': 'short'}]
        self.assertIs(routes.bestAt(targets, 4)['route'].__class__, _T)


class TheRouteResolvesOverTime(unittest.TestCase):
    """⚠️ Owner, 2026-08-29: "routes also take time and shouldn't be decided at stage 1."

    They were. `calculateReceiverOpenness` rolls ONCE at the snap and `developmentFactor`
    applied a fixed multiplier to that one number, so a receiver won or lost his matchup
    before the ball was snapped and the checkpoints merely REVEALED a figure already
    decided. That is also why `stutter_step`, `double_move` and `anticipation` had nowhere
    to attach — a skill that beats coverage at the break needs a break to exist, and a save
    needs a beat that can be lost.
    """

    def _targets(self):
        return [{'openness': 55, 'route': 'medium'}, {'openness': 50, 'route': 'deep'}]

    def testTheMEANISPRESERVED(self):
        """⚠️ THE PROTECTION FOR EVERYTHING CALIBRATED AGAINST THE CURVE — the throw bar,
        the throwaway rate, the interception rate, the deep share. A symmetric draw around
        the developing mean leaves the average exactly where it was."""
        sums = {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0}
        n = 4000
        for i in range(n):
            t = [{'openness': 55, 'route': 'medium'}]
            routes.resolveDevelopment(t, 4, random.Random(i))
            for cp in (1, 2, 3, 4):
                sums[cp] += routes.opennessOf(t[0], cp)
        for cp in (1, 2, 3, 4):
            expected = routes.opennessAt(55, 'medium', cp)
            self.assertAlmostEqual(sums[cp] / n, expected, delta=1.0,
                                   msg=f'checkpoint {cp} drifted off its mean')

    def testItIsRESOLVEDONCENOTPERREAD(self):
        """⚠️ The walk reads one checkpoint many times over — the throw test, the defer
        comparison, the value ranking, the outcome. Drawing per read would have them
        disagreeing about the same instant, which is incoherence rather than variance."""
        t = self._targets()
        routes.resolveDevelopment(t, 4, random.Random(3))
        for cp in (1, 2, 3, 4):
            first = routes.opennessOf(t[0], cp)
            for _ in range(20):
                self.assertEqual(routes.opennessOf(t[0], cp), first)

    def testBeatsGENUINELYDIFFERBetweenRuns(self):
        seen = set()
        for i in range(40):
            t = self._targets()
            routes.resolveDevelopment(t, 4, random.Random(i))
            seen.add(round(routes.opennessOf(t[0], 2), 3))
        self.assertGreater(len(seen), 10, 'every play resolves the same route identically')

    def testONEATTEMPTPERROUTENOTPERBEAT(self):
        """⚠️ A receiver does not stutter-step at every checkpoint of the same route. With
        an attempt per beat the stutter step fired 7.84 times a game — one play in six,
        which is the wallpaper Part II exists to avoid."""
        calls = []
        t = [{'openness': 20, 'route': 'deep'}]        # low enough to lose beats often
        routes.resolveDevelopment(t, 4, random.Random(1),
                                  saveFn=lambda tgt, cp, d: calls.append(cp) or False)
        self.assertLessEqual(len(calls), 1, f'saved at {calls}')

    def testNoTrajectoryFallsBackToTheMean(self):
        """Every direct caller of `opennessAt` — and this whole suite — must keep working
        when nothing has resolved a trajectory."""
        t = {'openness': 60, 'route': 'long'}
        self.assertEqual(routes.opennessOf(t, 2), routes.opennessAt(60, 'long', 2))


class TheRouteTreeIsReal(unittest.TestCase):
    """⚠️ Owner, 2026-08-29: nothing defined quickouts, slants, comebacks, curls, square
    in/out, corners, posts or go routes — and that was right. `PassType` is a DEPTH BAND and
    its own enum comments name real routes only as examples of one. So depth and DEVELOPMENT
    TIME were the same variable, which is exactly wrong for the routes that matter.

    Built against an owner-supplied reference (throwdeeppublishing.com), which corrected
    three things a first pass got wrong from intuition. Each is pinned below, because each
    would silently revert to "sounds about right".
    """

    def testAGoRouteIsSLOWToDevelop(self):
        """⚠️ Calling it "a race, not a break" had it peaking at checkpoint 3 — the QUICKEST
        deep route in the tree. You have to run past the man first. The race character is
        the DECAY (it stays live), never an early break."""
        self.assertEqual(routes.peakFor('go'), 4)
        self.assertGreater(routes.ROUTE_TREE['go']['decay'], 0.9)

    def testADragIsQUICK(self):
        """It was the latest-breaking medium route; the reference has it quick, 6-8 yards."""
        self.assertLessEqual(routes.peakFor('drag'), 2)
        self.assertGreater(routes.ROUTE_TREE['drag']['decay'], 0.9,
                           'a crosser should stay open once it is open')

    def testPostAndCornerAreNOTTheDeepestBand(self):
        """⚠️ They are 10-12 yard routes, so they belong with the dig and the curl. Putting
        them in `deep` made half that band routes that are not deep."""
        for r in ('post', 'corner'):
            self.assertEqual(routes.ROUTE_TREE[r]['tier'], 'long', r)
        self.assertEqual({routes.ROUTE_TREE[r]['tier'] for r in ('go', 'seam', 'wheel')},
                         {'deep'})

    def testDEPTHANDTIMINGAREDECOUPLED(self):
        """The whole point. Two routes at the same depth must be able to break at different
        times, or the tree is `PassType` with more names."""
        self.assertEqual(routes.ROUTE_TREE['comeback']['tier'],
                         routes.ROUTE_TREE['dig']['tier'])
        self.assertGreater(routes.peakFor('comeback'), routes.peakFor('dig'))
        self.assertEqual(routes.ROUTE_TREE['quickOut']['tier'],
                         routes.ROUTE_TREE['hitch']['tier'])
        self.assertLess(routes.peakFor('quickOut'), routes.peakFor('hitch'))

    def testEveryBandHasRoutes(self):
        for tier in ('short', 'medium', 'long', 'deep'):
            self.assertTrue(routes.routesForTier(tier), tier)

    def testABARETIERSTILLWORKS(self):
        """⚠️ LOAD-BEARING, not defensive. Plenty of callers hold only a `PassType` — the
        broken play, this suite, any target built before a route was assigned — and they
        must keep the behaviour they were calibrated against."""
        for tier in ('short', 'medium', 'long', 'deep'):
            self.assertEqual(routes.peakFor(tier), routes.PEAK_CHECKPOINT[tier])

    def testTheDECAYIsPerRouteAndActuallyDiffers(self):
        """A slant dies underneath and a curl sits in the zone. Identical decay everywhere
        would make the tree a list of break times."""
        late = {n: routes.developmentFactor(n, 4) for n in routes.routesForTier('short')}
        self.assertGreater(max(late.values()) - min(late.values()), 0.25, late)


class CoverageHasAnOpinionAboutRoutes(unittest.TestCase):
    """⚠️ It did not. A comeback and a dig were the same thing to the defense — coverage saw
    a slot and a rating and nothing else — so nobody jumped a slant, sat on a comeback or
    undercut a dig, and the offense had a timing dimension the defense could not answer.

    The matrix's whole value is that the two coverages fail in OPPOSITE ways. If it ever
    drifts toward "good routes are good against everything" it has stopped being a matrix
    and become a second difficulty number.
    """

    def testMANANDZONEAREMIRRORSNotAScale(self):
        """A curl is the worst route in football against man and among the best against
        zone; a drag is the reverse. That inversion IS the feature."""
        self.assertGreater(routes.coverageEdge('drag', 'man'),
                           routes.coverageEdge('drag', 'zone'))
        self.assertLess(routes.coverageEdge('curl', 'man'),
                        routes.coverageEdge('curl', 'zone'))
        self.assertGreater(routes.coverageEdge('shallowCross', 'man'),
                           routes.coverageEdge('shallowCross', 'zone'))
        self.assertLess(routes.coverageEdge('hitch', 'man'),
                        routes.coverageEdge('hitch', 'zone'))

    def testNoRouteBeatsEVERYTHING(self):
        """The degenerate a matrix exists to prevent: one route that is simply the best
        call whatever the defense is in."""
        for name in routes.ROUTE_TREE:
            m, z = routes.coverageEdge(name, 'man'), routes.coverageEdge(name, 'zone')
            self.assertFalse(m > 1.05 and z > 1.05,
                             f'{name} beats both coverages ({m}, {z})')

    def testMATCHIsTheMEANNotAThirdTable(self):
        """⚠️ It is zone until a receiver enters the zone and then man, so it inherits both
        weaknesses at half strength. Authoring numbers for it would invent a coverage the
        gameplan does not model."""
        for name in ('drag', 'curl', 'comeback'):
            self.assertAlmostEqual(
                routes.coverageEdge(name, 'match'),
                (routes.coverageEdge(name, 'man') + routes.coverageEdge(name, 'zone')) / 2,
                places=6)

    def testAConceptIsJudgedONAVERAGENotAtItsBestRoute(self):
        """⚠️ A concept is a package. One route that beats the coverage does not help if the
        quarterback reads the other two first, and calling a concept for its single best
        matchup is the "always throw the same play" degenerate."""
        pkg = {'wr1': 'drag', 'wr2': 'curl', 'te': 'curl'}
        edge = routes.conceptEdge(pkg, 'zone')
        self.assertLess(edge, routes.coverageEdge('curl', 'zone'))
        self.assertGreater(edge, routes.coverageEdge('drag', 'zone'))

    def testAnUnknownRouteIsNEUTRALNotZero(self):
        """Every caller still holding a bare PassType must be unaffected."""
        self.assertEqual(routes.coverageEdge('medium', 'man'), 1.0)
        self.assertEqual(routes.conceptEdge({}, 'zone'), 1.0)

    def testDeepSeparationIsMUCHHarderNotSlightlyHarder(self):
        """⚠️ The first values were set from intuition and were far too shallow — they left
        deep openness at 66.2 against short's 72.8, 9% tighter for a throw travelling nine
        times as far, and deep passes completed 61.7% against a real-world ~38%. A 27-yard
        ball completing nearly as often as a 9-yard one is why air yards per COMPLETION came
        out above the NFL while yards per CATCH came out far below it."""
        d = routes.SEPARATION_BY_TIER
        self.assertLess(d['deep'], 0.70, f'deep separation is too easy: {d}')
        self.assertGreater(d['short'] - d['deep'], 0.30, f'the gradient is too flat: {d}')

    def testSeparationIsHarderTheDeeperYouGo(self):
        """⚠️ Measured flat before this existed — short 59.4 / medium 59.5 / long 58.5 /
        DEEP 61.4, with the deep band the MOST open of all."""
        d = [routes.separationDifficulty(t) for t in ('short', 'medium', 'long', 'deep')]
        self.assertEqual(d, sorted(d, reverse=True))
        self.assertLess(d[3], d[0])


class EveryConceptGivesItsRoutesTimeToBreak(unittest.TestCase):
    """⚠️ THE DEEP GAME'S ACTUAL DEFECT, and it was invisible because nothing failed.

    The dropback decides how many checkpoints a play has (`pocket.CHECKPOINTS_BY_DEPTH`),
    and a route breaking at checkpoint 4 on a three-checkpoint play NEVER REACHES ITS PEAK.
    Measured, 9 of 22 concepts did exactly that — including Dagger and Flood, the two
    go-route shot plays, where the go breaks at 4 and the play had 3. That receiver is
    capped at 0.78 development times the 0.80 deep separation penalty, so he is never
    actually open and the quarterback correctly never throws it. It was a large part of why
    the long+deep share sat at 6.3% against the engine's 10.5%.

    ⚠️ REQUIRED FROM THE LATEST BREAK, NOT THE DEEPEST TIER. An earlier attempt derived the
    drop from depth and put 17 of 22 plays on a long or extra-long drop, taking sacks to
    5.02%. Break time is not depth: a curl is a long route breaking at 3, a drag a medium
    one breaking at 2, a comeback a long one needing the deepest drop in the book.
    """

    def testNoConceptAsksForARouteItHasNoTimeToRun(self):
        import floosball_game as FG
        from pocket import CHECKPOINTS_BY_DEPTH
        bad = []
        for name, entry in FG.passPlayBook.items():
            if name.startswith('HailMary'):
                continue
            # ⚠️ A SCREEN IS EXEMPT BY DESIGN (2026-09-28): its other receivers clear out on routes
            # nobody means to throw on time, and the drop is set for the screen, not for them
            # (`floosball_game._buildPassPlayBook`, `test_screens.py`).
            if entry.get('screen'):
                continue
            cps = CHECKPOINTS_BY_DEPTH.get(entry['dropback'].value, 1)
            latest = max((routes.peakFor(r) for r in (entry.get('routes') or {}).values()
                          if r in routes.ROUTE_TREE), default=1)
            if latest > cps:
                bad.append(f'{name}: breaks at {latest}, has {cps} checkpoints')
        self.assertFalse(bad, f'routes that never reach their break: {bad}')

    def testTheBookIsWEIGHTEDTOWARDTheQuickGame(self):
        """⚠️ Because the drop must cover the LATEST break, a book of 10-12 yard concepts is
        a book of long drops — and dropback depth feeds the rush differential directly, so
        that shows up as a league-wide sack rate. Real playbooks are roughly 40% quick."""
        import floosball_game as FG
        quick = sum(1 for n, e in FG.passPlayBook.items()
                    if not n.startswith('HailMary') and e['dropback'].value <= 2)
        total = sum(1 for n in FG.passPlayBook if not n.startswith('HailMary'))
        self.assertGreater(quick / total, 0.30, f'{quick}/{total} quick-game concepts')


class TheQuarterbackWorksAProgression(unittest.TestCase):
    """⚠️ A PASS PLAY IS TIMED (owner, 2026-08-29: "routes need to be timed out with the QB,
    and routes need to define which checkpoint the QB expects them to be open").

    The first build had him SCANNING every receiver at every checkpoint and throwing to
    whoever happened to be most open. That is not how a pass play works, and it is why the
    deep game could not be tuned from the defer path: on a Four Verticals the go route was
    competing with the checkdown at the FIRST beat, when it is not his read yet — so making
    him decline the checkdown was fixing the wrong end of the problem.
    """

    def testAReadIsNotLiveUntilThePlayReachesIt(self):
        t = [{'openness': 60, 'route': 'slant', 'readOrder': 3},
             {'openness': 40, 'route': 'go', 'readOrder': 1}]
        import qb_decision as qd
        live = qd.readableAt(t, 1)
        self.assertEqual([x['route'] for x in live], ['go'])

    def testHeKEEPSReadsHeHasAlreadyPassed(self):
        """A receiver who came open late is still there — the progression opens reads, it
        does not close them."""
        import qb_decision as qd
        t = [{'openness': 60, 'route': 'slant', 'readOrder': 1},
             {'openness': 40, 'route': 'go', 'readOrder': 2}]
        self.assertEqual(len(qd.readableAt(t, 3)), 2)

    def testTheFirstBeatIsNeverBlank(self):
        import qb_decision as qd
        t = [{'openness': 50, 'route': 'go', 'readOrder': 4}]
        self.assertEqual(len(qd.readableAt(t, 1)), 1)

    def testNoReadOrderMeansEVERYBODYIsLive(self):
        """⚠️ Load-bearing: the broken play, this suite and any target built before the
        concept book existed all carry no read order and must keep the old behaviour."""
        import qb_decision as qd
        t = [{'openness': 50, 'route': 'go'}, {'openness': 60, 'route': 'slant'}]
        self.assertEqual(len(qd.readableAt(t, 1)), 2)

    def testASkillMoveInvestsInTheBREAKNotTheBeatItHappensOn(self):
        """⚠️ Owner: "if a QB is expecting the receiver to be open on checkpoint 2, then
        checkpoint 1 is the time for the receiver to make a skill move". The first build
        fired on a lost beat and repaired THAT beat — a receiver stutter-stepping after he
        was already covered, on a beat nobody is throwing to."""
        fired = []
        t = [{'openness': 30, 'route': 'comeback'}]      # breaks at 4
        routes.resolveDevelopment(t, 4, random.Random(2),
                                  saveFn=lambda tgt, cp, d: fired.append(cp) or True)
        if fired:
            self.assertLess(fired[0], routes.peakFor('comeback'),
                            'the move fired at or after the break')

    def testTheBoostLandsAtThePeak(self):
        base = [{'openness': 30, 'route': 'comeback'}]
        routes.resolveDevelopment(base, 4, random.Random(2), saveFn=lambda *a: False)
        saved = [{'openness': 30, 'route': 'comeback'}]
        routes.resolveDevelopment(saved, 4, random.Random(2), saveFn=lambda *a: True)
        peak = routes.peakFor('comeback')
        self.assertGreaterEqual(routes.opennessOf(saved[0], peak),
                                routes.opennessOf(base[0], peak))


class ThePlayCallerAsksForTheRightDEPTHS(unittest.TestCase):
    """⚠️ THE BINDING CONSTRAINT ON THE DEEP GAME WAS THE CALLER, NOT THE QUARTERBACK.

    Measured, the caller produced short 42% / medium 42% / long 14% / deep 3% of pass
    calls, so only 16.7% of dropbacks had three or more checkpoints — on the other 83% a
    deep route was not on the field at all and no amount of patience could produce a deep
    throw. Medium was absorbing the long and deep game.
    """

    def _rows(self):
        import floosball_game as FG
        import inspect, re
        src = inspect.getsource(FG.Game._getBasePlayWeights)
        return [{k: float(v) for k, v in re.findall(r"'(\w+)': ([\d.]+)", row)}
                for row in re.findall(r"return \{([^}]*)\}", src) if 'short' in row]

    def testMediumNoLongerSwallowsTheDeepGame(self):
        """First down dominates the blend, and its old 22/18/8/2 is 44/36/16/4 — against a
        real-world ~40/30/22/9 by air yards. The sim's bands line up with those (medium
        averages 8.25 air yards, long 17.0, deep 27.0), so it is like for like."""
        rows = self._rows()
        self.assertTrue(rows, 'could not parse the weight table')
        first = rows[0]
        passTotal = sum(first[k] for k in ('short', 'medium', 'long', 'deep'))
        self.assertGreater(first['long'] / passTotal, 0.18, f'1st down: {first}')
        self.assertGreater(first['deep'] / passTotal, 0.05, f'1st down: {first}')

    def testEVERYROWSTILLASKSFORTHESAMEAMOUNTOFPASS(self):
        """⚠️ THE GUARD THAT MATTERS. The run weights and the pass/run split are separately
        calibrated to ~60/40 across a drive; reshaping the DEPTH mix must not touch it. The
        pass totals below are the ones the split was tuned against — a row whose total
        changes has silently moved the balance the whole offense sits on."""
        expected = [50.0, 42.0, 55.0, 78.0, 40.0, 75.0, 88.0, 94.0]
        got = [sum(r[k] for k in ('short', 'medium', 'long', 'deep')) for r in self._rows()]
        self.assertEqual(got, expected,
                         'a row\'s pass total moved — the pass/run split has shifted')


if __name__ == '__main__':
    unittest.main(verbosity=2)
