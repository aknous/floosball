"""Coverage as turns — the jam, the mirror, the zone's held action, and the ball in the air.

⚠️ WHAT THIS REPLACES. `calculateReceiverOpenness` takes a receiver and a coverage rating and
nothing else — no depth, no route, no position — so a defender covers a go route exactly as
well as a screen. Measured over 4,189 routes: short 59.4 / medium 59.5 / long 58.5 / DEEP
61.4. Flat, with the deep band the MOST open of all, and deep passes completing 61.7%
against a real-world ~38%. `routes.SEPARATION_BY_TIER` is the hand-tuned patch for that.

**The claim this module had to earn is that the same gradient falls out of distance and
time.** It does — see the note at the foot of `coverage.py`.

Run: ./run_tests.sh coverage
"""
import sys, os, random, statistics as st, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import logging; logging.disable(logging.WARNING)
import unittest
import coverage as C
import routes as R
from constants import PASS_DEPTH_MEANS as PDM


class TheJamCostsTimeNotSpeed(unittest.TestCase):
    """⚠️ There is no press, jam or release concept anywhere in the engine, so the first
    thing that happens in real man coverage is the one thing never modelled — and per the
    pursuit measurement it is most of how a slower defender stays with a quicker receiver.
    He does not run with him; he disrupts the release."""

    def testOnlyPRESSContestsTheRelease(self):
        """⚠️ A zone defender has an area, not a man — a third real difference between the
        coverages rather than a fourth multiplier on `routes.coverageEdge`."""
        rng = random.Random(1)
        for tech in (C.OFF, C.ZONE):
            for _ in range(50):
                self.assertEqual(C.resolveJam(95, 60, tech, rng), (0, 0.0))

    def testAWonJamCostsAROUNDAndNotVelocity(self):
        rng = random.Random(2)
        wins = [C.resolveJam(95, 60, C.PRESS, rng) for _ in range(200)]
        self.assertTrue(any(lost == 1 for lost, _ in wins))
        for lost, pen in wins:
            self.assertIn(lost, (0, 1))

    def testLOSINGTHEJAMCOSTSTHEDEFENDER(self):
        """⚠️ Or press is free and everyone presses. A beaten press is a defender with no
        cushion and a receiver already past him."""
        rng = random.Random(3)
        losses = [pen for lost, pen in
                  (C.resolveJam(55, 99, C.PRESS, rng) for _ in range(200)) if lost == 0]
        self.assertTrue(losses)
        self.assertGreater(max(losses), 0.0)

    def testAJammedReceiverIsBehindNotSlower(self):
        clean = C.manSeparation('dig', 3, 80, 80, technique=C.PRESS)
        jammed = C.manSeparation('dig', 3, 80, 80, technique=C.PRESS, jamRoundsLost=1)
        self.assertLess(jammed, clean)


class SeparationAccumulates(unittest.TestCase):
    def testAQuickerReceiverPullsAwayOverRounds(self):
        """⚠️ Not one roll at the snap that later checkpoints reveal — the defect the owner
        identified in the route model, which must not reappear here."""
        early = C.manSeparation('go', 1, 92, 70, technique=C.OFF)
        late = C.manSeparation('go', 3, 92, 70, technique=C.OFF)
        self.assertGreater(late, early)

    def testABetterDefenderClawsItBack(self):
        good = C.manSeparation('dig', 3, 80, 92, technique=C.OFF)
        poor = C.manSeparation('dig', 3, 80, 68, technique=C.OFF)
        self.assertLess(good, poor)

    def testReadingTheBreakTakesSeparationBack(self):
        read = C.manSeparation('dig', 3, 80, 80, readsTheBreak=True)
        beat = C.manSeparation('dig', 3, 80, 80, readsTheBreak=False)
        self.assertLess(read, beat)


class TheGradientComesFromFLIGHTNotCoverage(unittest.TestCase):
    """⚠️ THE FINDING THIS SUITE EXISTS FOR. A first version measured openness at each
    route's own break and came out FLAT — 88.4 / 88.3 / 87.0 / 87.9 — because the mirror is
    symmetric: a quicker receiver pulls away, a better defender claws it back, and neither
    wins on average. THERE IS NO DEPTH EFFECT IN COVERAGE ALONE. The asymmetry is the ball
    hanging."""

    def testADeepBallHangsAndAScreenDoesNot(self):
        self.assertGreater(C.flightRounds(PDM['deep']), C.flightRounds(PDM['short']) * 5)

    def testTheDefenderCLOSESWhileItIsInTheAir(self):
        held = C.separationAtCatch(4.0, PDM['deep'])
        quick = C.separationAtCatch(4.0, PDM['short'])
        self.assertLess(held, quick)

    def testTHEGRADIENTEMERGESWithoutAPerTierTable(self):
        """The whole claim, measured: monotonically harder with depth, at the engine's own
        league mean, from geometry rather than from `SEPARATION_BY_TIER`."""
        rng = random.Random(5)
        by = collections.defaultdict(list)
        for _ in range(6000):
            rt = rng.choice(list(R.ROUTE_TREE)); spec = R.ROUTE_TREE[rt]
            tech = C.PRESS if rng.random() < 0.45 else C.OFF
            lost, pen = C.resolveJam(rng.gauss(80, 5), rng.gauss(80, 5), tech, rng)
            sep = C.manSeparation(rt, spec['breaksAt'] + lost, rng.gauss(80, 5),
                                  rng.gauss(80, 5), technique=tech, jamRoundsLost=lost,
                                  cushionPenalty=pen, readsTheBreak=rng.random() < 0.35)
            sep = C.separationAtCatch(sep, PDM[spec['tier']], rng.gauss(1.0, 0.25))
            by[spec['tier']].append(C.opennessFrom(sep))
        means = [st.mean(by[t]) for t in ('short', 'medium', 'long', 'deep')]
        self.assertEqual(means, sorted(means, reverse=True), f'not monotonic: {means}')
        self.assertGreater(means[0] - means[3], 10.0, f'gradient too shallow: {means}')

    def testTheLeagueMeanHasDivergedFromTheEngineDELIBERATELY(self):
        """⚠️ IT USED TO MATCH AT 59.4 AND NO LONGER DOES, and that is a decision rather than
        a regression. This model's openness was calibrated against the ENGINE's 0-100 scale;
        it is now calibrated against REAL separation at the catch, which averages ~2.7 yards.
        The old scale put the average catch 4.05 yards clear, and since a receiver five yards
        clear of a defender running his speed is never caught from behind, that one number
        drove league YAC to a mean of 22 against a real ~4.7.

        ⚠️ SO WIRING THIS IN NEEDS AN OPENNESS REMAP, not a straight substitution. The
        engine's `calculateReceiverOpenness` and this function no longer speak the same
        units, and anything comparing them — a throw bar most of all — has to be re-expressed
        or the quarterback reads a different game than the one he is playing. That already
        happened once inside this model: the bar stayed at 52 through the recalibration and
        completions fell to 58% while sacks doubled.
        """
        # ⚠️ EACH ROUTE'S OWN AIR YARDS. Forcing a flat 12 makes a `go` (27 air yards) hang
        # less than half as long as it really does, and the ball-flight closing is exactly
        # what produces the depth gradient — so the fixture measures a league that does not
        # exist and reads 11.2 against the real mix's 40.2.
        vals = []
        for route in ('slant', 'out', 'comeback', 'go'):
            air = R.tierYards(R.routeSpec(route)['tier'])
            for cp in (1, 2, 3):
                for tech in (C.PRESS, C.OFF):
                    s = C.manSeparation(route, cp, 80.0, 80.0, technique=tech)
                    vals.append(C.opennessFrom(C.separationAtCatch(s, air)))
        mean = st.mean(vals)
        self.assertLess(mean, 55.0, f'openness {mean:.1f}: the recalibration did not land')
        self.assertGreater(mean, 25.0, f'openness {mean:.1f}: coverage has become airtight')



class TheZoneIsAHeldAction(unittest.TestCase):
    def testHeIsTightInHisAreaAndAbsentBetweenZones(self):
        """⚠️ A zone defender does not cover a man. He waits, and reacts when somebody enters
        — which is the held action entirely, and is not expressible in the current model."""
        inZone = C.zoneSeparation((12.0, 2.0), (12.0, 0.0))
        seam = C.zoneSeparation((12.0, 14.0), (12.0, 0.0))
        self.assertLess(inZone, seam)




class TheThrowHasToBePutThere(unittest.TestCase):
    """⚠️ WITHOUT A PLACEMENT TERM THE FLIGHT MODEL ASSUMED EVERY BALL WAS PERFECT, so an
    open receiver always caught it and completions came out at 94-99% no matter where the
    throw bar, the contest range or the pick rate were set. Real football misses about a
    third of its throws and most of those are not coverage — they are the throw."""

    def testAccuracyMovesTheCompletion(self):
        poor = C.onTargetChance(62.0, 10.0, forced=False)
        elite = C.onTargetChance(96.0, 10.0, forced=False)
        self.assertGreater(elite, poor * 1.15, f'flat accuracy: {poor:.3f} vs {elite:.3f}')

    def testADeepBallIsHarderToPlace(self):
        self.assertLess(C.onTargetChance(80.0, 30.0, forced=False),
                        C.onTargetChance(80.0, 4.0, forced=False))

    def testDuressPunishesTheWeakHardest(self):
        """⚠️ Owner, this session: a forced throw should degrade faster the lower the skill.
        A flat penalty taxes everyone equally and makes pressure a dice roll."""
        poorClean = C.onTargetChance(62.0, 10.0, forced=False)
        poorForced = C.onTargetChance(62.0, 10.0, forced=True, duressSkill=62.0)
        eliteClean = C.onTargetChance(96.0, 10.0, forced=False)
        eliteForced = C.onTargetChance(96.0, 10.0, forced=True, duressSkill=96.0)
        self.assertGreater(poorClean - poorForced, eliteClean - eliteForced,
                           'duress costs the elite passer as much as the poor one')


class InterceptionsAreAnOutput(unittest.TestCase):
    """Calibrated against REAL football rather than the sim, deliberately: the sim throws
    0.45% interceptions on 73.5% completions against a real ~2.3% and ~65%, so preserving
    its rate would have meant reproducing a known defect.

    Measured over 9,000 composed dropbacks: completions 67.0%, interceptions 2.30% of
    attempts, 8.56% on forced throws against 0.85% on clean ones.
    """

    def testAForcedThrowIsFarMoreDangerous(self):
        rng = random.Random(4)
        D = {'instinct': 80, 'focus': 80, 'coverage': 80, 'ballSkills': 80}
        R = {'hands': 80, 'physicality': 80}
        def rate(forced, n=20000):
            picks = 0
            for _ in range(n):
                o, _s = C.resolveFlight(2.0, 12.0, D, R, rng, accuracy=78.0,
                                        forced=forced, poise=78.0)
                picks += (o == 'intercepted')
            return picks / n
        forced, clean = rate(True), rate(False)
        # ⚠️ 1.4x AT EQUAL SEPARATION, not the 10x the composed play shows. Holding
        # separation constant isolates the ACCURACY half of forcing; in a real play a
        # forced throw is by definition into a window that did not clear the bar, so the
        # tighter window supplies the rest. Measured 4.51 -> 7.50 at 4.0 yards of
        # separation and 4.59 -> 7.38 at 1.5, so the accuracy penalty stands on its own.
        self.assertGreater(forced, clean * 1.4,
                           f'forcing it is no more dangerous: {forced:.4f} vs {clean:.4f}')

    def testABadlyMissedBallCanGoTheOtherWay(self):
        self.assertGreater(C.OFFTARGET_PICK_CHANCE, 0.0)



class TheBridgeToTheEngineScale(unittest.TestCase):
    """⚠️ THE TWO OPENNESS SCALES DIVERGED DELIBERATELY and neither is wrong: this model is
    calibrated against real separation at the catch, the engine's `calculateReceiverOpenness`
    is its own 0-100 construct. Measured live against a matched model run:

                             p10   p50   p90   mean
        engine                27    53    81   53.4
        model, AT THE THROW   11    42    65   38.4
        model, at the catch    6    34    59   32.9

    ⚠️ FIT AGAINST THE THROW, NOT THE CATCH. The first fit used the model's CATCH openness,
    which already has the defender's ball-flight closing subtracted, so the wiring treated a
    throw-time number as a catch-time one and never applied the closing at all.
    """

    def testItIsAnOffsetNotACurveFit(self):
        """The slope is ~1 across the deciles, which is what makes it safe both ways."""
        for e in (30.0, 50.0, 70.0):
            self.assertAlmostEqual(C.toEngineOpenness(C.fromEngineOpenness(e)), e, delta=0.01)

    def testAirYardsCarryItForwardToTheCatch(self):
        """⚠️ Omitting them made every throw look more open than it was."""
        atThrow = C.separationFromEngineOpenness(60.0)
        atCatch = C.separationFromEngineOpenness(60.0, 20.0)
        self.assertLess(atCatch, atThrow)

    def testADeepBallClosesMoreThanAHitch(self):
        self.assertLess(C.separationFromEngineOpenness(60.0, 30.0),
                        C.separationFromEngineOpenness(60.0, 5.0))


class TheClosedFormMatchesTheSimulation(unittest.TestCase):
    """⚠️ `interceptionChance` and `resolveFlight` are the SAME model in two forms — the
    engine resolves a pass through competing percentages rather than by playing the ball
    out, so the flight model has to be able to state its answer as a number. Pinned against
    each other so a change to one that forgets the other fails."""

    def testTheyAgree(self):
        rng = random.Random(5)
        D = {'instinct': 80, 'focus': 80, 'coverage': 80, 'ballSkills': 80}
        R = {'hands': 78, 'physicality': 78}
        for sep in (0.5, 2.0, 4.0):
            for air in (5.0, 17.0):
                for forced in (False, True):
                    closed = C.interceptionChance(sep, air, D, R, accuracy=78,
                                                  forced=forced, poise=78)
                    hits = sum(C.resolveFlight(sep, air, D, R, rng, accuracy=78,
                                               forced=forced, poise=78)[0] == 'intercepted'
                               for _ in range(6000))
                    mc = 100.0 * hits / 6000
                    self.assertAlmostEqual(closed, mc, delta=2.0,
                                           msg=f'sep={sep} air={air} forced={forced}')

if __name__ == '__main__':
    unittest.main(verbosity=2)
