"""Screens are called for a reason (owner, 2026-09-28: *"they're easy completions for the QB. its
something coaches should call if they're having trouble with the passing game. and RB screens, if the
defense is blitzing or theyre getting pressure often"*)."""
import types
import unittest

import gameplan as GP


def _coach(mind=95.0, adapt=90.0):
    return types.SimpleNamespace(offensiveMind=mind, adaptability=adapt)


def _stats(passYards=180, attempts=24, dropbacks=26, pressures=5, blitzes=6):
    return {'runPlays': 12, 'runYards': 48, 'passAttempts': attempts, 'passYards': passYards,
            'dropbacks': dropbacks, 'pressures': pressures, 'blitzesFaced': blitzes}


class TheCoachReachesForTheScreen(unittest.TestCase):
    def testAGameGoingNormallyCallsNoExtraScreens(self):
        plan = GP.OffensiveGameplan()
        GP.adjustOffensiveGameplan(plan, _coach(), _stats())
        self.assertEqual(plan.screenBias, 0.0)
        self.assertEqual(plan.rbScreenBias, 0.0)

    def testAStrugglingPassingGameLeansOnReceiverScreens(self):
        plan = GP.OffensiveGameplan()
        GP.adjustOffensiveGameplan(plan, _coach(), _stats(passYards=72))      # 3.0 a throw
        self.assertGreater(plan.screenBias, 0.2)
        self.assertEqual(plan.rbScreenBias, 0.0, 'a bad passing game is not a blitz')

    def testABlitzingDefenseDrawsTheBackScreen(self):
        plan = GP.OffensiveGameplan()
        GP.adjustOffensiveGameplan(plan, _coach(), _stats(blitzes=14))         # blitzed on 54% of dropbacks
        self.assertGreater(plan.rbScreenBias, 0.2)

    def testSoDoesAPassRushThatKeepsGettingHome(self):
        plan = GP.OffensiveGameplan()
        GP.adjustOffensiveGameplan(plan, _coach(), _stats(pressures=12))       # pressured on 46%
        self.assertGreater(plan.rbScreenBias, 0.2)

    def testKnowingTheAnswerIsTheOffensiveMind(self):
        sharp, dull = GP.OffensiveGameplan(), GP.OffensiveGameplan()
        GP.adjustOffensiveGameplan(sharp, _coach(mind=100.0), _stats(passYards=72, blitzes=14))
        GP.adjustOffensiveGameplan(dull, _coach(mind=60.0), _stats(passYards=72, blitzes=14))
        self.assertGreater(sharp.screenBias, dull.screenBias)
        self.assertGreater(sharp.rbScreenBias, dull.rbScreenBias)

    def testTooFewDropbacksIsNoRead(self):
        plan = GP.OffensiveGameplan()
        GP.adjustOffensiveGameplan(plan, _coach(), _stats(dropbacks=4, pressures=4, blitzes=4))
        self.assertEqual(plan.rbScreenBias, 0.0)


if __name__ == '__main__':
    unittest.main()
