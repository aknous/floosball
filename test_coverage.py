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


if __name__ == '__main__':
    unittest.main(verbosity=2)
