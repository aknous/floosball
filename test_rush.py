"""The pass rush as turns — and the design's most falsifiable claim.

⚠️ THE SACK IS CURRENTLY CONJURED, NOT SIMULATED. `calculateSackProbability` is a logistic
over a raw attribute differential, and `passPlay` then overrides even that with "was the
pocket ever COLLAPSING" — measured, the decision walk says SACK on 0.05% of dropbacks while
`_resolveSack` runs on 4.85%. Making the walk authoritative was tried and reverted; it needs
the duress menu, the collapse curve and the throw bar re-derived together.

Under initiative there is nothing to conjure: a rusher who beats his man advances, and a
sack is what happens when one arrives before the ball is out. **If a turn loop cannot
produce a realistic sack rate, the design is wrong** — which is why this module exists in
isolation, consumed by nothing, ahead of any engine change.

Run: ./run_tests.sh rush
"""
import sys, os, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import logging; logging.disable(logging.WARNING)
import unittest
import rush as R

MEDIAN_PROT = 80 + 4.2 * 4          # the sim's real median blockingModifier
MEDIAN_RUSH = 80.0


class TheRepIsCentredOnTheRealMatchup(unittest.TestCase):
    def testThePivotIsTheMEASUREDDifferentialNotZero(self):
        """⚠️ The same mistake `pocket.py` records making. Protection systematically
        outweighs the rush here — the median differential is about -17, which is exactly
        `pocket.DEGRADE_PIVOT` — so a curve centred on an even matchup puts nearly every
        real rep past the clamp and against the floor. Measured that way, the rep chance
        could be moved from 0.14 to 0.26 and the sack rate did not move at all: the model
        was running entirely on unblocked blitzers."""
        self.assertAlmostEqual(R.repChance(MEDIAN_RUSH, MEDIAN_PROT), R.REP_AT_PIVOT, delta=0.05)

    def testALinemanWinsMostReps(self):
        self.assertLess(R.repChance(MEDIAN_RUSH, MEDIAN_PROT), 0.30)

    def testABetterRusherWinsMore(self):
        self.assertGreater(R.repChance(92, MEDIAN_PROT), R.repChance(70, MEDIAN_PROT))


class ShedingIsProgress(unittest.TestCase):
    def testWinningTheRepMovesHimTheSameRound(self):
        """⚠️ A first version had him spend the whole round on the rep and move only on the
        NEXT one, which broke the model twice: at a three-step drop the ball was gone before
        a blocked rusher could ever arrive, so EVERY sack came from an unblocked blitzer,
        and because the rep was the only place the rush RATING entered, an elite rush sacked
        LESS than a poor one (3.58% against 3.92%)."""
        self.assertGreater(R.SHED_MOVE_FRACTION, 0.0)
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rush.py')).read()
        i = src.index('r.engaged = False')
        self.assertIn('SHED_MOVE_FRACTION', src[i:i + 300])


class TheDropCostsRounds(unittest.TestCase):
    def testADeeperDropTakesLongerToReach(self):
        """⚠️ Leaving this out INVERTED the model — a three-step drop came out more dangerous
        than a seven-step one (7.97% against 0.70%), because a quarterback cannot throw at
        0.75 seconds when he is still backpedalling. His first read is at the TOP of the
        drop."""
        self.assertEqual(R.dropRounds(0), 0)
        self.assertGreater(R.dropRounds(6), R.dropRounds(2))

    def testADeepDropIsMoreDangerousThanAQuickOne(self):
        """⚠️ INVERTED TWICE while building, for two different reasons, so it is pinned.
        First by leaving the drop out of the timing entirely; then by making the rusher's
        arc a MULTIPLE of the distance rather than a fixed detour, which let a deep drop's
        path grow faster than the extra rounds it buys — a three-step drop measured 28%
        against a seven-step's 1.62%. A rusher loops AROUND his blocker and that loop is
        about the same length however deep the quarterback is.

        ⚠️ Measured at `throwOn=2`, not 1: with the ball out on the first read NOBODY
        arrives at any depth, so the fixture cannot discriminate there."""
        rng = random.Random(3)
        def rate(depth, n=4000):
            hits = 0
            for _ in range(n):
                rushers = [R.Rusher('DE', MEDIAN_RUSH, 80.0, blocker=MEDIAN_PROT)]
                hits += R.simulate(rushers, depth, 2, rng)['sack']
            return hits / n
        self.assertGreater(rate(6), rate(0),
                           'a quick game is not safer than a seven-step drop')

    def testTheARCIsAFixedDetourNotAMultiple(self):
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rush.py')).read()
        self.assertIn('RUSH_ARC_YARDS', src)
        self.assertNotIn('RUSH_PATH_MULT', src)


class ItProducesFootball(unittest.TestCase):
    """⚠️ Driven by the sim's OWN harvested inputs over 2,456 dropbacks, this model measures
    8.1% sacks, 37.6% pressure and a 22% pressure-to-sack conversion, against real football's
    ~7% / ~35% / ~20%. It matches all three AT ONCE, which the current model cannot do — it
    has no concept of pressure at all, so the relationship between them cannot be right or
    wrong there. It also nearly DOUBLES the sim's present 4.36%, which is a balance decision
    rather than a modelling one."""

    def _rate(self, rush, prot, depth=2, throwOn=2, n=4000, seed=11):
        rng = random.Random(seed)
        sacks = press = 0
        for _ in range(n):
            res = R.simulate([R.Rusher('DE', rush, 80.0, blocker=prot)], depth, throwOn, rng)
            sacks += res['sack']; press += res['pressured']
        return sacks / n, press / n

    def testAnUnblockedRusherGetsHomeFarMoreOften(self):
        blocked, _ = self._rate(MEDIAN_RUSH, MEDIAN_PROT)
        rng = random.Random(5)
        free = sum(R.simulate([R.Rusher('LB', MEDIAN_RUSH, 82.0, blocker=None)], 2, 2, rng)['sack']
                   for _ in range(2000)) / 2000
        self.assertGreater(free, blocked * 2)

    def testAnEliteRushBeatsAPoorOneAgainstTheSameLine(self):
        elite, _ = self._rate(92, MEDIAN_PROT)
        poor, _ = self._rate(68, MEDIAN_PROT)
        self.assertGreater(elite, poor)

    def testAGoodLineHoldsUpBetter(self):
        vsGood, _ = self._rate(MEDIAN_RUSH, 80 + 5.6 * 4)
        vsBad, _ = self._rate(MEDIAN_RUSH, 80 + 3.0 * 4)
        self.assertLess(vsGood, vsBad)

    def testHOLDINGTHEBALLLONGERGETSYOUSACKED(self):
        """The property the whole design exists for: the sack comes from TIME, not a curve."""
        quick, _ = self._rate(MEDIAN_RUSH, MEDIAN_PROT, throwOn=1)
        slow, _ = self._rate(MEDIAN_RUSH, MEDIAN_PROT, throwOn=4)
        self.assertGreater(slow, quick * 1.5)

    def testPressureIsAlwaysAtLeastAsCommonAsASack(self):
        s, p = self._rate(MEDIAN_RUSH, MEDIAN_PROT)
        self.assertGreaterEqual(p, s)


if __name__ == '__main__':
    unittest.main(verbosity=2)
