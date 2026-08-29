"""The pocket is a sequence, and depth buys checkpoints rather than a modifier.

⚠️ WHAT THIS REPLACES. `calculateSackProbability` fires once, before the throw resolves,
and spends `dropbackDepth` on `rushDifferential += (dropbackDepth - 1) * 2` — so a
seven-step drop is riskier by a flat number and nothing in a dropback has a duration. There
is no length for "held it too long" to be long relative to.

A deep drop is not dangerous because of a +4. It is dangerous because the quarterback is in
the pocket for more MOMENTS, each of which can go wrong — and rewarding for the same
reason, because a deep route needs those moments to arrive. Both sides of that trade should
emerge from the count, not from two hand-set constants.

⚠️ CALIBRATED AGAINST REAL MATCHUPS, NOT GUESSED. Over 940 observed dropbacks the rush
differential runs min -54, p25 -28, **median -17**, p75 -9, max +43 — protection
systematically outweighs the rush, exactly as CLAUDE.md records for `SACK_BASE_RATE`. The
first draft centred the curve on 0, which put every ordinary matchup on the clamp floor and
made the whole thing dead (CLEAN 83.7%). Pivoting on the measured median gives:

    worst state reached      CLEAN 69.7%   PRESSURED 26.8%   COLLAPSING 3.5%
    by depth (checkpoints)   1cp: 20% pressured+,  0% collapsing
                             2cp: 32%,  5%
                             3cp: 51%, 10%
                             4cp: 68%, 11%

⚠️ THE SLOPE WAS WRONG TWICE, AT BOTH ENDS, and the regression caught the second one. At
0.008 the best protection in the league (-54, i.e. 37 points below the pivot) computed to a
NEGATIVE chance and clamped — so every elite line sat on the floor together and protection
quality stopped separating them. Same saturation failure as centring on zero, at the other
end of the curve. 0.004 keeps the whole observed range off both clamps.

Run: .venv/bin/python test_pocket_sequence.py
"""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pocket  # noqa: E402
from pocket import Pocket  # noqa: E402

# The real distribution, so nothing here is tested at a matchup that does not occur.
TYPICAL = pocket.DEGRADE_PIVOT      # -17
GOOD_PROTECTION = -40.0
BEATEN_LINE = +25.0


class DepthBuysCheckpoints(unittest.TestCase):

    def testEachDropbackDepthHasItsOwnCount(self):
        self.assertEqual([pocket.checkpointsFor(d) for d in (0, 2, 4, 6)], [1, 2, 3, 4])

    def testAnUnknownDepthFallsBackRatherThanCrashing(self):
        self.assertEqual(pocket.checkpointsFor(99), pocket.DEFAULT_CHECKPOINTS)

    def testTheSequenceIsOnePerCheckpoint(self):
        r = random.Random(0)
        for d in (0, 2, 4, 6):
            seq = pocket.pocketSequence(d, 82, 78, 4, rng=r)
            self.assertEqual(len(seq), pocket.checkpointsFor(d))

    def testTheQUICKGAMECANNOTCOLLAPSE(self):
        """⚠️ NOT a degenerate case — it is the point. One checkpoint means one chance to
        give ground, so a three-step drop is STRUCTURALLY safe rather than safe because a
        constant says so. The quick-game suppression logic elsewhere stops needing to
        assert what the shape already guarantees."""
        r = random.Random(1)
        for _ in range(500):
            seq = pocket.pocketSequence(0, 95, 60, 0, rng=r)   # worst protection available
            self.assertNotIn(Pocket.COLLAPSING, seq)


class ThePocketOnlyEverGetsWorse(unittest.TestCase):

    def testItIsMonotonic(self):
        """A pocket that has been beaten is not repaired by the next checkpoint arriving.
        This is what makes "still holding at phase 3" a fact rather than a coincidence."""
        r = random.Random(2)
        for _ in range(400):
            seq = pocket.pocketSequence(6, 88, 72, 3, rng=r)
            self.assertEqual(list(seq), sorted(seq),
                             f'pocket improved during the play: {[s.name for s in seq]}')

    def testCollapsingIsTerminal(self):
        r = random.Random(3)
        for _ in range(400):
            seq = pocket.pocketSequence(6, 95, 60, 0, rng=r)
            if Pocket.COLLAPSING in seq:
                first = seq.index(Pocket.COLLAPSING)
                self.assertTrue(all(s is Pocket.COLLAPSING for s in seq[first:]))


class TheCurveIsAliveAcrossTheREALRange(unittest.TestCase):

    def testATypicalMatchupSitsAtTheBaseRate(self):
        """⚠️ The pivot is what makes `DEGRADE_BASE` mean what it says. Centred on zero it
        meant 'the chance at a matchup that never happens'."""
        self.assertAlmostEqual(pocket.degradeChance(TYPICAL), pocket.DEGRADE_BASE, places=6)

    def testProtectionAndRushBOTHMoveIt(self):
        good = pocket.degradeChance(GOOD_PROTECTION)
        typical = pocket.degradeChance(TYPICAL)
        beaten = pocket.degradeChance(BEATEN_LINE)
        self.assertLess(good, typical)
        self.assertLess(typical, beaten)

    def testItDoesNotSATURATEAcrossTheObservedRange(self):
        """⚠️ THE FAILURE THIS IS GUARDING. The differential spans ~100 points. A slope
        steep enough to feel decisive pins both ends against the clamps, and pass-rush
        quality stops mattering — which is exactly what happened to the sack curve when
        its cap was dropped and the base rate had to rise to hold the mean.
        """
        p25, p75 = pocket.degradeChance(-28.0), pocket.degradeChance(-9.0)
        self.assertGreater(p75 - p25, 0.05,
                           'the interquartile range of real matchups barely moves it')
        self.assertGreater(pocket.degradeChance(-54.0), pocket.DEGRADE_MIN,
                           'the best protection in the league is on the floor')
        self.assertLess(pocket.degradeChance(43.0), pocket.DEGRADE_MAX,
                        'the worst matchup in the league is on the ceiling')

    def testTheDifferentialMatchesTheEXISTINGSackModel(self):
        """Kept identical so a difference in outcome can only come from the SEQUENCE,
        never from a different reading of the matchup."""
        self.assertEqual(pocket.rushDifferential(80, 70, 3), 80 - (70 + 12))


class RiskRisesWithDepthWithoutBeingToldTo(unittest.TestCase):

    def testMoreCheckpointsMeansMorePressure(self):
        """⚠️ THE POINT OF THE WHOLE MODULE. Nothing here says a deep drop is riskier;
        it is riskier because it is longer."""
        r = random.Random(7)
        rates = []
        for d in (0, 2, 4, 6):
            hit = sum(1 for _ in range(3000)
                      if max(pocket.pocketSequence(d, 82, 74, 3, rng=r)) > Pocket.CLEAN)
            rates.append(hit / 3000)
        self.assertEqual(rates, sorted(rates), f'pressure did not rise with depth: {rates}')
        self.assertGreater(rates[-1], rates[0] * 1.8,
                           'the deep drop is barely more dangerous than the quick game')

    def testTheLEAGUEWIDESHAPEIsPlausible(self):
        """Sanity band against the real matchup distribution — pressure should be common
        and a fully collapsed pocket should not."""
        r = random.Random(11)
        worst = [max(pocket.pocketSequence(d, 82, 74, 3, rng=r))
                 # weighted to the observed depth mix: 424/350/138/28
                 for d, n in ((0, 424), (2, 350), (4, 138), (6, 28)) for _ in range(n)]
        pressured = sum(1 for w in worst if w > Pocket.CLEAN) / len(worst)
        collapsed = sum(1 for w in worst if w is Pocket.COLLAPSING) / len(worst)
        self.assertTrue(0.20 < pressured < 0.45, f'pressure rate {pressured:.0%}')
        self.assertTrue(0.02 < collapsed < 0.15, f'collapse rate {collapsed:.0%}')


class ABlitzThatIsNotPickedUpArrivesAtONCE(unittest.TestCase):
    """⚠️ EROSION AND BEING OUTNUMBERED ARE DIFFERENT EVENTS, and the model could only do
    the first. One degrade step per checkpoint means `COLLAPSING` needs two of them, so a
    quarterback always got one clean read no matter who was coming free — the opposite of
    what an overload blitz does. `BlitzPackage` already supplies the count (BASE none, LB
    and SAFETY one, ALL_OUT two) and CLAUDE.md records that 14 of the 24 pass plays keep
    only ONE back or TE in to block, so being outnumbered is common rather than exotic."""

    def testOneFreeRusherMeansPressureIMMEDIATELY(self):
        r = random.Random(20)
        for _ in range(500):
            seq = pocket.pocketSequence(4, 84, 74, 3, freeRushers=1, rng=r)
            self.assertGreaterEqual(seq[0], Pocket.PRESSURED)

    def testTwoFreeRushersMeanThePocketIsGONEBeforeTheFirstRead(self):
        r = random.Random(21)
        for _ in range(500):
            seq = pocket.pocketSequence(4, 84, 74, 3, freeRushers=2, rng=r)
            self.assertIs(seq[0], Pocket.COLLAPSING)

    def testNoFreeRushersLeavesTheOldBehaviourUNCHANGED(self):
        """The blitz path must not disturb the ordinary walk."""
        a = pocket.pocketSequence(6, 84, 74, 3, rng=random.Random(5))
        b = pocket.pocketSequence(6, 84, 74, 3, freeRushers=0, rng=random.Random(5))
        self.assertEqual(a, b)

    def testItIsSTILLMonotonic(self):
        r = random.Random(22)
        for free in (1, 2):
            for _ in range(300):
                seq = pocket.pocketSequence(6, 84, 74, 3, freeRushers=free, rng=r)
                self.assertEqual(list(seq), sorted(seq))

    def testAnOverloadIsNOTTheQuarterbacksFault(self):
        """⚠️ `heldTooLong` refuses to blame him, and this is the case it was written for:
        the sack that arrives way sooner rather than the one he held the ball into."""
        r = random.Random(23)
        for _ in range(300):
            seq = pocket.pocketSequence(4, 84, 74, 3, freeRushers=2, rng=r)
            self.assertFalse(pocket.heldTooLong(seq, threwAtCheckpoint=0))


class HeldTooLongBecomesStatable(unittest.TestCase):
    """⚠️ Before a sequence there was no such thing as "too long", because there was no
    length. This is the fact the module exists to make available to the feed."""

    def testHoldingPastACollapseCounts(self):
        seq = [Pocket.CLEAN, Pocket.PRESSURED, Pocket.COLLAPSING, Pocket.COLLAPSING]
        self.assertTrue(pocket.heldTooLong(seq, threwAtCheckpoint=3))

    def testThrowingBEFOREItCollapsedDoesNot(self):
        seq = [Pocket.CLEAN, Pocket.PRESSURED, Pocket.COLLAPSING]
        self.assertFalse(pocket.heldTooLong(seq, threwAtCheckpoint=1))

    def testCommittingINACollapsedPocketCounts(self):
        """⚠️ THIS ASSERTION USED TO SAY THE OPPOSITE, and it was written before the
        definition was pinned down. It claimed that getting rid of it AS the pocket broke
        was not holding too long — which sounds reasonable and made the flag DEAD: the
        walk resolves a collapsed pocket immediately, so there is never a later checkpoint
        to still be holding at, and the flag was False in every one of 500 collapsed
        dropbacks. With discrete checkpoints there is no gap between "as it collapsed" and
        "after it collapsed"; the useful line is whether he was still holding the ball at
        a checkpoint where the pocket was gone, having had an earlier chance to act."""
        seq = [Pocket.CLEAN, Pocket.COLLAPSING]
        self.assertTrue(pocket.heldTooLong(seq, threwAtCheckpoint=1))

    def testAnINSTANTCollapseIsNeverHisFault(self):
        """No earlier checkpoint means no moment he could have acted in — calling that
        "too long" blames a quarterback for his line."""
        self.assertFalse(pocket.heldTooLong([Pocket.COLLAPSING, Pocket.COLLAPSING], 1))
        self.assertFalse(pocket.heldTooLong([Pocket.COLLAPSING], None))

    def testNeverThrowingCountsIfItEverCollapsed(self):
        self.assertTrue(pocket.heldTooLong([Pocket.CLEAN, Pocket.COLLAPSING], None))
        self.assertFalse(pocket.heldTooLong([Pocket.CLEAN, Pocket.PRESSURED], None))


if __name__ == '__main__':
    unittest.main(verbosity=2)
