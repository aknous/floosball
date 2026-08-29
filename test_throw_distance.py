"""The ball travels from where he releases it, and arm strength has to cover that.

⚠️ TWO THINGS WERE MISSING AND THEY COMPOUND. `dropbackDepth` reached exactly one thing in
the whole engine — the sack probability — so a quarterback releasing from a 6-yard drop
throwing 27 air yards downfield was making a 33-yard throw the sim priced as a 27-yard one.
And there was no RANGE model at all: arm strength gated distance only on the hail-mary
heave cap, so a weak arm drove the ball as far as a cannon and was merely less accurate
about it, against a docstring that claims a weak-armed QB "struggles to drive the ball
downfield".

⚠️ THE TRAP THIS SUITE GUARDS. Adding a distance penalty on top of the per-tier difficulty
multiplier charges TWICE for the same thing, because that multiplier is already a crude
stand-in for distance — the same "a term that can only subtract" mistake the route
development curve made, which cost 15% of the passing game. The compensation is therefore
load-bearing and is asserted here directly.

Run: ./run_tests.sh throw_distance
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import logging; logging.disable(logging.WARNING)
import unittest
from constants import (LEAGUE_COMPRESSION_FACTOR as F, LEAGUE_COMPRESSION_MEAN as M,
                       ARM_COMFORT_YARDS as CY, ARM_COMFORT_PIVOT as CP,
                       ARM_COMFORT_PER_POINT as PP, ARM_STRAIN_K as K,
                       ARM_STRAIN_FLOOR as FL, PASS_DEPTH_MEANS as PDM,
                       PASS_DIFFICULTY_DEEP_COMPENSATED as DEEP_DIFF)

# The real league, measured: rostered QB arm strength runs 55-93 with a median of 76.
WEAKEST, MEDIAN_QB, STRONGEST = 55, 76, 93
OLD_DEEP_DIFFICULTY = 0.65


def inGame(raw):
    """⚠️ COMPRESSION IS NOT OPTIONAL HERE. The strain term reads `gameAttributes`, so the
    number that matters is the COMPRESSED one — mean 84 at factor 0.45 pulls the league's
    55-93 spread down to 71-88. Reasoning about raw attributes overstates every archetype
    effect by more than double."""
    return M + F * (raw - M)


def comfort(raw):
    return CY + (inGame(raw) - CP) * PP


def travel(tier, drop):
    return PDM[tier] + drop


def strainMod(raw, tier, drop):
    return max(FL, 1.0 - K * max(0.0, travel(tier, drop) - comfort(raw)))


class TheReleasePointIsBehindTheLine(unittest.TestCase):
    def testADeepBallOffADeepDropIsAThirtyThreeYardThrow(self):
        self.assertAlmostEqual(travel('deep', 6), 33.0, places=1)
        self.assertAlmostEqual(travel('short', 0), 3.35, places=2)

    def testTheSAMETIERFromADeeperDropIsALongerThrow(self):
        """⚠️ This is the case that exists and was unpriced. Measured live, 13.5% of throws
        are OFF-TIER — a short throw off a 6-yard drop travels 9.3 yards against a typical
        3.4, and the pocket layer's read-downs make those MORE common, not less."""
        self.assertGreater(travel('short', 6), travel('short', 0) * 2.5)
        self.assertGreater(travel('medium', 6), travel('medium', 2))


class TheLeagueAverageMustNotMove(unittest.TestCase):
    """The compensation. If this fails, the change is a league-wide tax on passing."""

    def testTheMEDIANQBThrowsTheDeepBallExactlyAsWellAsBefore(self):
        effective = DEEP_DIFF * strainMod(MEDIAN_QB, 'deep', 6)
        self.assertAlmostEqual(effective, OLD_DEEP_DIFFICULTY, delta=0.005,
                               msg=f'{effective:.4f} vs {OLD_DEEP_DIFFICULTY}')

    def testCompensatingOnTheCURVEPIVOTIsNotTheSameThing(self):
        """⚠️ The pivot (78) is a curve parameter; the median QB is 76 RAW and 80.4 in game.
        Compensating on the pivot made deep balls ~3% EASIER rather than neutral."""
        self.assertNotAlmostEqual(comfort(CP), comfort(MEDIAN_QB), places=3)

    def testNOTHINGSHORTOFDEEPISTAXEDATALL(self):
        """Only the deep ball strains anyone, so only its difficulty was compensated —
        touching the others would move throws that never changed."""
        for tier, drop in (('short', 0), ('short', 6), ('medium', 2),
                           ('medium', 6), ('long', 4)):
            self.assertEqual(strainMod(MEDIAN_QB, tier, drop), 1.0,
                             f'{tier} off a {drop}-yard drop is being taxed')


class ArmStrengthFinallyGovernsDistance(unittest.TestCase):
    def testTheWEAKESTARMISWORSEDEEPTHANTHESTRONGEST(self):
        weak = DEEP_DIFF * strainMod(WEAKEST, 'deep', 6)
        strong = DEEP_DIFF * strainMod(STRONGEST, 'deep', 6)
        self.assertGreater(strong / weak - 1, 0.08,
                           f'arm barely matters: {weak:.4f} vs {strong:.4f}')

    def testAndItIsMONOTONIC(self):
        mods = [strainMod(r, 'deep', 6) for r in (55, 65, 76, 85, 93)]
        self.assertEqual(mods, sorted(mods))

    def testTheFLOORSTOPSITFROMERASINGAQB(self):
        self.assertGreaterEqual(strainMod(20, 'deep', 6), FL)


class TheDoubleChargeGuards(unittest.TestCase):
    def testHailMaryIsEXEMPT(self):
        """⚠️ `passDistance` already caps the heave by arm strength, so straining it here
        charges the same arm twice on the ONE throw that already has a range model."""
        import floosball_game as FG
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                'floosball_game.py')).read()
        i = src.index('strainMod = 1.0')
        self.assertIn('passType is not PassType.hailMary', src[i:i + 200])

    def testTheDeepDifficultyWasACTUALLYSoftened(self):
        """The compensation has to be in the constant, not merely intended."""
        self.assertGreater(DEEP_DIFF, OLD_DEEP_DIFFICULTY)


if __name__ == '__main__':
    unittest.main(verbosity=2)
