"""The bootleg is called, and called more into a blitz (owner, 2026-10-16: *"make it something coaches call when the
defense is blitzing often"*; `constants.BOOT_BASE_SHARE`, `gameplan.OffensiveGameplan.bootBias`)."""
import logging
import random
import types
import unittest

logging.disable(logging.CRITICAL)

import gameplan as GP
import floosball_game as G
import play_resolver as PR


def _coach(mind=95.0):
    return types.SimpleNamespace(offensiveMind=mind, adaptability=90.0, aggressiveness=80.0)


class TheLean(unittest.TestCase):
    def _plan(self, blitzes, dropbacks=20):
        plan = GP.OffensiveGameplan()
        stats = {'runPlays': 10, 'runYards': 45, 'passAttempts': dropbacks, 'passYards': 140,
                 'dropbacks': dropbacks, 'blitzesFaced': blitzes, 'pressures': 4}
        GP.adjustOffensiveGameplan(plan, _coach(), stats)
        return plan.bootBias

    def testBlitzedOftenHeLeansOnIt(self):
        self.assertEqual(self._plan(blitzes=4), 0.0)          # 20% of dropbacks: an ordinary rate
        self.assertGreater(self._plan(blitzes=12), 0.3)       # 60%


class TheCall(unittest.TestCase):
    def _calls(self, bias, resolver, n=4000):
        team = types.SimpleNamespace()
        game = types.SimpleNamespace(offensiveTeam=team, homeTeam=team,
                                     homeOffGameplan=types.SimpleNamespace(bootBias=bias),
                                     _finalSnapIsAHeave=lambda: False)   # no drive clock (`Game._finalSnapIsAHeave`)
        was = PR.activeName
        PR.activeName = lambda: resolver
        G._random.seed(7)
        try:
            out = 0
            for _ in range(n):
                try:
                    out += G.Game._selectPassPlay(game, 'medium') == 'Boot'
                except AttributeError:
                    pass                                       # not the bootleg: the rest of the selector needs a game
            return out / n
        finally:
            PR.activeName = was

    def testCalledAtItsRateAndMoreIntoABlitz(self):
        base, leaned = self._calls(0.0, 'initiative'), self._calls(1.0, 'initiative')
        self.assertAlmostEqual(base, G_BASE, delta=0.012)
        self.assertGreater(leaned, 2.5 * base)

    def testNeverOnTheLegacyEngine(self):
        self.assertEqual(self._calls(1.0, 'legacy'), 0.0)


from constants import BOOT_BASE_SHARE as G_BASE

if __name__ == '__main__':
    unittest.main()
