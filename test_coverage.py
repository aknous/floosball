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

    def testAndTheLEAGUEMEANStillMatchesTheEngine(self):
        """A like-for-like swap: `openness` is a 0-100 number the catch model already
        consumes, and the engine's own league mean is 59.4.
        ⚠️ SAMPLED UNDER THE SAME CONDITIONS THE MEAN WAS CALIBRATED AGAINST — the real mix
        of press and off, the jam resolved, and the break sometimes read. A first version of
        this test omitted all three and measured a higher mean, which is not a disagreement
        about the model but about what is being averaged: coverage with no jam in it is not
        the league.
        """
        rng = random.Random(7)
        vals = []
        for _ in range(5000):
            rt = rng.choice(list(R.ROUTE_TREE)); spec = R.ROUTE_TREE[rt]
            tech = C.PRESS if rng.random() < 0.45 else C.OFF
            lost, pen = C.resolveJam(rng.gauss(80, 5), rng.gauss(80, 5), tech, rng)
            sep = C.manSeparation(rt, spec['breaksAt'] + lost, rng.gauss(80, 5),
                                  rng.gauss(80, 5), technique=tech, jamRoundsLost=lost,
                                  cushionPenalty=pen, readsTheBreak=rng.random() < 0.35)
            sep = C.separationAtCatch(sep, PDM[spec['tier']], rng.gauss(1.0, 0.25))
            vals.append(C.opennessFrom(sep))
        self.assertAlmostEqual(st.mean(vals), 59.4, delta=6.0)


class TheZoneIsAHeldAction(unittest.TestCase):
    def testHeIsTightInHisAreaAndAbsentBetweenZones(self):
        """⚠️ A zone defender does not cover a man. He waits, and reacts when somebody enters
        — which is the held action entirely, and is not expressible in the current model."""
        inZone = C.zoneSeparation((12.0, 2.0), (12.0, 0.0))
        seam = C.zoneSeparation((12.0, 14.0), (12.0, 0.0))
        self.assertLess(inZone, seam)


if __name__ == '__main__':
    unittest.main(verbosity=2)
