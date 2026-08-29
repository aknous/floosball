"""Off-script, time stops favouring the defence.

⚠️ THE INVERSION IS THE MECHANIC. In structure a route has a designed break, so missing it
lets the coverage close — that is what makes every checkpoint in `qb_decision` a countdown.
Once the play breaks, defenders are covering with their backs to the ball and the longer it
lives the more likely someone comes free. Nothing in the sim expresses that:
`_resolveQbScramble` resolves the quarterback as a RUNNER and the receivers are never
consulted at all.

Measured, 10,000 broken plays a cell:

    the quarterback's legs are the clock
      pocket QB (mob 66)   throw 69%   sack 31%
      average   (mob 78)   throw 77%   sack 22%
      athlete   (mob 92)   throw 87%   sack 13%

    the receivers' ability to READ it
      poor readers  (66)   throw 52%   sack 33%   scramble 8%   throwaway 7%
      mixed         (90/74/70) throw 85%   sack 15%
      good readers  (92)   throw 98%   sack  2%

Run: .venv/bin/python test_broken_play.py
"""
import collections
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import broken_play as bp  # noqa: E402
from broken_play import BrokenPlay  # noqa: E402

MIXED = [{'instinct': 78}, {'instinct': 84}, {'instinct': 72}]
POOR = [{'instinct': 66}] * 3
GOOD = [{'instinct': 92}] * 3


def rates(receivers, mobility, n=10000, seed=50, rush=80, discipline=78):
    r = random.Random(seed)
    c = collections.Counter()
    cps = []
    for _ in range(n):
        w = bp.resolve(receivers, mobility, rush, discipline, rng=r)
        c[w['decision']] += 1
        cps.append(w['checkpoint'])
    return {k: v / n for k, v in c.items()}, sum(cps) / len(cps)


class TimeFavoursTheOffence(unittest.TestCase):

    def testOpennessRISESWithTheCheckpoint(self):
        """⚠️ The opposite of `routes.py`, where a missed break costs a receiver."""
        r = random.Random(1)
        early = [bp.scrambleOpenness(78, 78, 1, rng=r) for _ in range(2000)]
        late = [bp.scrambleOpenness(78, 78, 2, rng=r) for _ in range(2000)]
        self.assertGreater(sum(late) / len(late), sum(early) / len(early) + 10)

    def testItIsSAMPLEDRatherThanComputed(self):
        """⚠️ The first draft was a pure function, so a pairing resolved identically every
        time — good readers threw on 100% of broken plays and poor ones on 0%. Determinism
        is the 'same scene every time' failure the weather work had to fix."""
        r = random.Random(2)
        seen = {round(bp.scrambleOpenness(78, 78, 1, rng=r), 3) for _ in range(200)}
        self.assertGreater(len(seen), 100, 'separation off-script is deterministic')


class TheQuarterbacksLegsAreTheClock(unittest.TestCase):

    def testAnAthleteSurvivesFarMoreOften(self):
        sacks = [rates(MIXED, m)[0].get(BrokenPlay.SACK, 0) for m in (66, 78, 92)]
        self.assertEqual(sacks, sorted(sacks, reverse=True), f'{sacks}')
        self.assertGreater(sacks[0], sacks[2] * 1.8,
                           'mobility barely changes who gets run down')

    def testPursuitRisesAsMobilityFalls(self):
        self.assertGreater(bp.pursuitChance(60, 80), bp.pursuitChance(95, 80))

    def testTHEFIRSTLOOKISFREE(self):
        """⚠️ THE FIX THAT MADE ESCAPE WORTH OWNING. Rolling the pursuit before checkpoint
        1 sacked an escaping pocket QB 79% of the time — the skill bought him nothing and
        nobody would ever spend it. Escaping IS surviving to look once; the pursuit decides
        whether he gets a SECOND look."""
        r = random.Random(3)
        wideOpen = [{'instinct': 100}]
        for _ in range(500):
            w = bp.resolve(wideOpen, 40, 99, rng=r)   # slowest QB, fiercest rush
            self.assertNotEqual((w['decision'], w['checkpoint']), (BrokenPlay.SACK, 1))

    def testItIsBOUNDED(self):
        """The rushers are still chasing, so this cannot become an extension loop — two
        checkpoints means exactly one decision to extend and nowhere further to run."""
        r = random.Random(4)
        for _ in range(500):
            self.assertLessEqual(bp.resolve(POOR, 95, 60, rng=r)['checkpoint'],
                                 bp.MAX_CHECKPOINTS)


class ReadingAScrambleIsItsOwnSkill(unittest.TestCase):
    """⚠️ A receiver who runs beautiful routes but cannot read a scramble is a different
    player from one who can, and `routeRunning` — the only separation input in structure —
    cannot tell them apart."""

    def testGoodReadersGetTheQuarterbackOutOfTrouble(self):
        poor = rates(POOR, 82)[0]
        good = rates(GOOD, 82)[0]
        self.assertGreater(good.get(BrokenPlay.THROW, 0), poor.get(BrokenPlay.THROW, 0))
        self.assertLess(good.get(BrokenPlay.SACK, 0), poor.get(BrokenPlay.SACK, 0))

    def testADISCIPLINEDDefenceSuppressesIt(self):
        """The defender's job off-script is to stay with his man while the ball moves."""
        loose = rates(MIXED, 82, discipline=62)[0]
        tight = rates(MIXED, 82, discipline=94)[0]
        self.assertGreater(loose.get(BrokenPlay.THROW, 0), tight.get(BrokenPlay.THROW, 0))


class TheMenuIsFour(unittest.TestCase):

    def testEveryOutcomeIsReachable(self):
        got = set()
        for recs in (POOR, MIXED, GOOD):
            for mob in (60, 78, 95):
                got |= set(rates(recs, mob, n=3000)[0])
        self.assertEqual(got, set(BrokenPlay), f'unreachable outcomes: {set(BrokenPlay) - got}')

    def testItCanBeDeniedTheThrowaway(self):
        r = random.Random(6)
        got = collections.Counter(
            bp.resolve(POOR, 78, 80, canThrowAway=False, rng=r)['decision']
            for _ in range(2000))
        self.assertEqual(got[BrokenPlay.THROWAWAY], 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
