"""The option menu narrows by tier, and the bad outcome is what is left.

⚠️ THE ONE THING THIS HAS TO GET RIGHT. A below-average quarterback is not choosing badly
— he has fewer legal moves. Escape and tuck are absent because he owns no skill; DEFER is
often absent because he fails the read. The sack is not a behaviour anyone wrote; it is
what remains once every other option has been ruled out.

Measured over 8,000 dropbacks per cell, a seven-step shot play (four checkpoints):

    good protection      cp    throw  force  checkdown  away  escape  scramble  sack
      below average     1.95     34%    31%       17%   16%       -         -     1%
      average           2.18     47%    17%       13%   21%       -        2%     0%
      above average     2.87     90%     1%        2%    4%      2%        1%     0%

    beaten line
      below average     1.93     33%    25%       24%   14%       -         -     4%
      average           2.13     43%    14%       20%   18%       -        5%     2%
      above average     2.80     83%     1%        3%    4%      8%        3%     0%

Every gradient the plan predicted before a line was written: force falls with quality,
sacks concentrate in the below-average tier AND behind a beaten line, escapes appear only
where the skill is owned, and better quarterbacks hold the ball longer.

Run: .venv/bin/python test_qb_decision.py
"""
import collections
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pocket  # noqa: E402
import qb_decision as qd  # noqa: E402
from pocket import Pocket  # noqa: E402
from qb_decision import Decision, QbProfile  # noqa: E402

SHOT = [{'openness': 30, 'route': 'short'}, {'openness': 40, 'route': 'medium'},
        {'openness': 55, 'route': 'long'}, {'openness': 66, 'route': 'deep'}]
COVERED = [{'openness': 18, 'route': t} for t in ('short', 'medium', 'long', 'deep')]

BELOW = QbProfile(vision=68, discipline=68, composure=-0.2, skills=set())
AVERAGE = QbProfile(vision=78, discipline=78, composure=0.0, skills={qd.TUCK})
ABOVE = QbProfile(vision=90, discipline=88, composure=0.3, skills={qd.ESCAPE, qd.TUCK})

COLLAPSED = [Pocket.CLEAN, Pocket.PRESSURED, Pocket.COLLAPSING, Pocket.COLLAPSING]
CLEAN4 = [Pocket.CLEAN] * 4


def rates(qb, protection, n=8000, seed=4, targets=SHOT):
    r = random.Random(seed)
    c = collections.Counter()
    cps = []
    for _ in range(n):
        seq = pocket.pocketSequence(6, *protection, rng=r)
        w = qd.walk(seq, targets, qb, rng=r)
        c[w['decision']] += 1
        cps.append(w['checkpoint'])
    return {k: v / n for k, v in c.items()}, sum(cps) / len(cps)


GOOD_LINE = (78, 76, 4)
BEATEN_LINE = (94, 70, 1)


class QualityIsOptionCount(unittest.TestCase):

    def testASkilllessQBCanNEVEREscapeOrScramble(self):
        """⚠️ Not 'rarely' — never. The menu is the model."""
        r = random.Random(1)
        for _ in range(3000):
            w = qd.walk(COLLAPSED, COVERED, BELOW, rng=r)
            self.assertNotIn(w['decision'], (Decision.ESCAPE, Decision.SCRAMBLE))

    def testEscapeAppearsONLYWhereTheSkillIsOwned(self):
        for qb, expected in ((BELOW, False), (AVERAGE, False), (ABOVE, True)):
            got, _ = rates(qb, BEATEN_LINE)
            self.assertEqual(got.get(Decision.ESCAPE, 0) > 0, expected,
                             f'escape presence wrong for skills={qb.skills}')

    def testForcingFallsAsQualityRises(self):
        forced = [rates(qb, GOOD_LINE)[0].get(Decision.FORCE, 0)
                  for qb in (BELOW, AVERAGE, ABOVE)]
        self.assertEqual(forced, sorted(forced, reverse=True), f'{forced}')
        self.assertGreater(forced[0], forced[2] * 5,
                           'a poor QB should force it far more often than a good one')

    def testBetterQuarterbacksHoldTheBallLONGER(self):
        cps = [rates(qb, GOOD_LINE)[1] for qb in (BELOW, AVERAGE, ABOVE)]
        self.assertEqual(cps, sorted(cps), f'checkpoint depth did not rise with quality: {cps}')


class TheSackIsWhatRemains(unittest.TestCase):

    def testItConcentratesInTheBelowAverageTier(self):
        sacks = [rates(qb, BEATEN_LINE)[0].get(Decision.SACK, 0)
                 for qb in (BELOW, AVERAGE, ABOVE)]
        self.assertEqual(sacks, sorted(sacks, reverse=True), f'{sacks}')
        self.assertGreater(sacks[0], 0.0, 'nobody is ever sacked')

    def testItRisesWhenTheLINEIsBeaten(self):
        good = rates(BELOW, GOOD_LINE)[0].get(Decision.SACK, 0)
        beaten = rates(BELOW, BEATEN_LINE)[0].get(Decision.SACK, 0)
        self.assertGreater(beaten, good, 'protection quality does not change the sack rate')

    def testAComposedSkilledQBEscapesTheSameSpotAPoorOneIsSackedIn(self):
        r = random.Random(9)
        poor = collections.Counter(qd.walk(COLLAPSED, COVERED, BELOW, rng=r)['decision']
                                   for _ in range(2000))
        r = random.Random(9)
        good = collections.Counter(qd.walk(COLLAPSED, COVERED, ABOVE, rng=r)['decision']
                                   for _ in range(2000))
        self.assertGreater(poor[Decision.SACK], good[Decision.SACK])
        self.assertGreater(good[Decision.ESCAPE], 0)


class HoldingTheBallHasTwoCauses(unittest.TestCase):
    """⚠️ DEFER and FREEZE look identical from outside and are opposites. Without FREEZE a
    poor quarterback decided at the first checkpoint every time and was NEVER sacked —
    measured at zero in 24,000 dropbacks, which is the reverse of the reported behaviour."""

    def testAPatientQBDefersWhenSomethingBetterIsGenuinelyComing(self):
        self.assertTrue(qd.somethingBetterIsComing(SHOT, 1, 4))
        r = random.Random(2)
        deferred = sum(qd.willDefer(ABOVE, SHOT, 1, 4, r) for _ in range(2000))
        self.assertGreater(deferred / 2000, 0.5)

    def testNobodyDefersWhenNothingBetterIsComing(self):
        """The deep route is the WORST here, so waiting cannot pay and the read says so."""
        backwards = [{'openness': 70, 'route': 'short'}, {'openness': 20, 'route': 'deep'}]
        self.assertFalse(qd.somethingBetterIsComing(backwards, 1, 4))
        r = random.Random(3)
        self.assertEqual(sum(qd.willDefer(ABOVE, backwards, 1, 4, r) for _ in range(500)), 0)

    def testFreezingIsDrivenByTheABSENCEOfVisionAndComposure(self):
        r = random.Random(5)
        frozenPoor = sum(qd.willFreeze(BELOW, r) for _ in range(4000)) / 4000
        frozenGood = sum(qd.willFreeze(ABOVE, r) for _ in range(4000)) / 4000
        self.assertGreater(frozenPoor, frozenGood,
                           'a locked-in quarterback should freeze less than a checked-out one')


class StateGatesTheSkillsHeOwns(unittest.TestCase):
    """⚠️ Ownership and USE come apart — a three-skill star having a bad afternoon plays
    like a one-skill player, visibly."""

    def testACheckedOutStarReachesLessOften(self):
        lockedIn = QbProfile(vision=90, discipline=88, composure=0.9,
                             skills={qd.ESCAPE, qd.TUCK})
        checkedOut = QbProfile(vision=90, discipline=88, composure=-0.9,
                               skills={qd.ESCAPE, qd.TUCK})
        a = rates(lockedIn, BEATEN_LINE)[0]
        b = rates(checkedOut, BEATEN_LINE)[0]
        self.assertGreater(a.get(Decision.ESCAPE, 0), b.get(Decision.ESCAPE, 0),
                           'composure does not change whether he reaches for a skill')


class TheGuardsThatMustHold(unittest.TestCase):

    def testMustThrowNeverCONCEDESThePossession(self):
        """⚠️ It forbids CONCEDING the ball, not being sacked. A sack is not a choice, and
        a quarterback going down on fourth down is a real outcome — but voluntarily
        dumping it off or throwing it away is exactly what the flag exists to prevent.
        The first draft of this test asserted no sacks and was simply wrong about what
        the flag means."""
        r = random.Random(6)
        for _ in range(2000):
            w = qd.walk(COLLAPSED, COVERED, BELOW, mustThrow=True, rng=r)
            self.assertNotIn(w['decision'], (Decision.THROWAWAY, Decision.CHECKDOWN))

    def testPressureRELIEFCannotRescueACollapse(self):
        """⚠️ The first draft's 6/12 relief dropped the bar so far that something always
        cleared it, so the collapse menu never ran and escapes, scrambles and sacks were
        all zero. The relief must be a nudge."""
        self.assertLess(qd.throwBar(Pocket.CLEAN) - qd.throwBar(Pocket.COLLAPSING), 8.0)

    def testAnOpenReceiverIsThrownToRegardlessOfTier(self):
        wide = [{'openness': 95, 'route': 'short'}]
        r = random.Random(7)
        w = qd.walk(CLEAN4, wide, BELOW, rng=r)
        self.assertIs(w['decision'], Decision.THROW)
        self.assertEqual(w['checkpoint'], 1)

    def testAnEmptySequenceDoesNotCrash(self):
        self.assertIs(qd.walk([], SHOT, AVERAGE)['decision'], Decision.THROWAWAY)

    def testHeldTooLongRidesOnTheResult(self):
        r = random.Random(8)
        seen = {qd.walk(COLLAPSED, COVERED, BELOW, rng=r)['heldTooLong'] for _ in range(500)}
        self.assertIn(True, seen, 'nobody ever held it too long in a collapsed pocket')

    def testAnINSTANTCollapseIsNotHeldTooLong(self):
        """If the pocket was gone on the first checkpoint he never had a moment to act in,
        and calling that "too long" blames a quarterback for his line."""
        instant = [Pocket.COLLAPSING] * 3
        r = random.Random(12)
        for _ in range(300):
            self.assertFalse(qd.walk(instant, COVERED, BELOW, rng=r)['heldTooLong'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
