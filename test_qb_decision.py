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
    """⚠️ A TEST ABOUT WHAT REMAINS WHEN THE POCKET GOES MUST PASS `targets=COVERED`.

    The sack, the escape and the reach are the bottom of the menu — they only happen when
    there is nothing to throw — so measuring them against SHOT measures the THROW BAR
    instead. Calibrating the bar from 48 to 42 made SHOT's long route throwable one
    checkpoint earlier and four of these tests went to zero without the behaviour they
    describe having changed at all.
    """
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
            got, _ = rates(qb, BEATEN_LINE, targets=COVERED)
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
        sacks = [rates(qb, BEATEN_LINE, targets=COVERED)[0].get(Decision.SACK, 0)
                 for qb in (BELOW, AVERAGE, ABOVE)]
        self.assertEqual(sacks, sorted(sacks, reverse=True), f'{sacks}')
        self.assertGreater(sacks[0], 0.0, 'nobody is ever sacked')

    def testItRisesWhenTheLINEIsBeaten(self):
        good = rates(BELOW, GOOD_LINE, targets=COVERED)[0].get(Decision.SACK, 0)
        beaten = rates(BELOW, BEATEN_LINE, targets=COVERED)[0].get(Decision.SACK, 0)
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


class TheEngineBaselineIsNotATarget(unittest.TestCase):
    """⚠️ THE MOST EXPENSIVE MISREADING IN THIS BRANCH, recorded so it is not repeated.

    `THROW_BAR` was re-tuned three times to chase the engine arm's throwaway rate, on the
    assumption that the engine represented correct behaviour and this layer had drifted off
    it. It does not. `selectPassTarget` accepts a receiver on `perceivedOpenness >= 30 OR a
    "force it anyway" roll of 70-95%` per target — so with three targets it reaches its own
    throwaway branch at most 0.3^3 ~= 2.7% of the time, and only when EVERY receiver is
    under 30 openness.

    Measured: the bail CONDITION is satisfied on 10.2% of reads while throwaways come out at
    0.03%, because the acceptance loop above it has already returned. The engine is
    STRUCTURALLY INCAPABLE of the 3-5% its own comment says it is calibrated to, and this
    layer at ~3.7% is far closer to real football than the engine has ever been.
    """

    def testTheBarIsSetToTheBENCHMARKNotToTheEngine(self):
        """3-5% of dropbacks is the documented NFL target.

        ⚠️ THE BAR THAT PRODUCES IT IS NOT A FIXED NUMBER — it depends on how many receivers
        the quarterback is looking at, which is a property of the READ MODEL and not of the
        bar. This assertion was pinned at 48-56 when he scanned every receiver at every
        beat; once he works a progression only one or two men are live at a checkpoint,
        "nobody open" happens far more often, and the same 51 produced 10.5% throwaways.
        The correct bar fell to 34.
        """
        self.assertGreaterEqual(qd.THROW_BAR, 25.0)
        self.assertLessEqual(qd.THROW_BAR, 60.0)

    def testTheEnginesOwnAcceptanceLoopStillLooksTheWayThisAssumes(self):
        """⚠️ If the acceptance thresholds are ever fixed, the reasoning above stops holding
        and this layer should be re-derived against the repaired engine rather than the
        benchmark. This asserts the loop is still the version that was measured."""
        import os
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                'floosball_game.py')).read()
        i = src.index('def selectPassTarget')
        body = src[i:i + 9000]
        self.assertIn('perceivedOpenness >= 30 or batched_randint(1, 100) <= 70', body,
                      'the engine acceptance loop changed — re-derive the bar')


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
        """Nothing better means nothing better ON VALUE, and the best of it is available now.

        ⚠️ THIS FIXTURE USED TO BE `short 70 / deep 20` AND THAT IS NO LONGER "nothing
        better" — a 20% look at 27 yards outvalues a 70% look at 3.35, so waiting for it is
        correct and the walk now says so. The comparison moved from openness to openness x
        yards precisely because peak openness is identical at every depth, which made
        waiting never pay and collapsed the passing game into dump-offs.

        To refuse, the best VALUE has to be on the field right now: a short route wide open
        against a medium one that will not be worth as much even at its peak.
        """
        settled = [{'openness': 95, 'route': 'short'}, {'openness': 30, 'route': 'medium'}]
        self.assertFalse(qd.somethingBetterIsComing(settled, 1, 4))
        r = random.Random(3)
        self.assertEqual(sum(qd.willDefer(ABOVE, settled, 1, 4, r) for _ in range(500)), 0)

    def testACoveredDeepRouteIsStillWorthWaitingFor(self):
        """The half the value term exists for, pinned so it cannot quietly revert."""
        shot = [{'openness': 70, 'route': 'short'}, {'openness': 20, 'route': 'deep'}]
        self.assertTrue(qd.somethingBetterIsComing(shot, 1, 4))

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
        a = rates(lockedIn, BEATEN_LINE, targets=COVERED)[0]
        b = rates(checkedOut, BEATEN_LINE, targets=COVERED)[0]
        self.assertGreater(a.get(Decision.ESCAPE, 0), b.get(Decision.ESCAPE, 0),
                           'composure does not change whether he reaches for a skill')


class PatienceBuysTheDEEPBall(unittest.TestCase):
    """⚠️ THE CHECK THAT CAUGHT THE BIGGEST MISS. The throw check used to return
    unconditionally, so the FIRST target clearing the bar was always taken — on a
    four-checkpoint shot play the walk never once reached checkpoint 4, and the deep route
    it was built around was never read. Passing up a marginal completion for a real one is
    the entire point of a seven-step drop."""

    def testAPatientQBReachesTheLastCheckpointAndAnImpatientOneDoesNot(self):
        r = random.Random(31)
        depth = {}
        for name, qb in (('below', BELOW), ('above', ABOVE)):
            hits = 0
            for _ in range(4000):
                seq = pocket.pocketSequence(6, *BEATEN_LINE, rng=r)
                if qd.walk(seq, SHOT, qb, rng=r)['checkpoint'] == 4:
                    hits += 1
            depth[name] = hits / 4000
        self.assertGreater(depth['above'], depth['below'] * 3,
                           f'patience is not reaching the deep checkpoint: {depth}')

    def testThePATIENTQBThrowsDeeperOnTheSamePlay(self):
        """⚠️ THE DEEP ROUTE HAS TO BE UNAVAILABLE EARLY OR THIS TEST CANNOT DISCRIMINATE.

        SHOT puts the deep man at 66, which clears the throw bar by checkpoint 3 — and once
        a receiver is genuinely open and worth 27 yards, EVERY quarterback throws it, which
        is the value read working rather than a patience failure. Measured on SHOT after
        the read moved onto value: both tiers at 1.0.

        Here the deep route only becomes throwable at its peak, so reaching it is the whole
        difference between the two quarterbacks.
        """
        lateShot = [{'openness': 30, 'route': 'short'}, {'openness': 40, 'route': 'medium'},
                    {'openness': 55, 'route': 'long'}, {'openness': 52, 'route': 'deep'}]
        r = random.Random(32)
        deep = {}
        for name, qb in (('below', BELOW), ('above', ABOVE)):
            tiers = collections.Counter()
            for _ in range(4000):
                seq = pocket.pocketSequence(6, *BEATEN_LINE, rng=r)
                w = qd.walk(seq, lateShot, qb, rng=r)
                if w['decision'] is Decision.THROW and w['target']:
                    tiers[w['target']['route']] += 1
            total = sum(tiers.values()) or 1
            deep[name] = tiers['deep'] / total
        self.assertGreater(deep['above'], deep['below'],
                           f'the better QB is not getting the deep shot: {deep}')

    def testAWIDEOPENReceiverIsTakenImmediatelyByANYONE(self):
        """⚠️ Declining a wide-open man to wait is not patience, it is a mistake nobody
        makes — and without this guard better vision would start producing WORSE decisions
        than worse vision, which is the failure mode the whole model exists to avoid."""
        wide = [{'openness': 92, 'route': 'short'}, {'openness': 95, 'route': 'deep'}]
        r = random.Random(33)
        for qb in (BELOW, AVERAGE, ABOVE):
            for _ in range(400):
                w = qd.walk(CLEAN4, wide, qb, rng=r)
                self.assertIs(w['decision'], Decision.THROW)
                self.assertEqual(w['checkpoint'], 1, 'a wide-open receiver was passed up')

    def testACollapsingPocketTAKESTheAdequateThrow(self):
        """There is no next checkpoint worth waiting for when he is on the ground."""
        seq = [Pocket.CLEAN, Pocket.COLLAPSING, Pocket.COLLAPSING, Pocket.COLLAPSING]
        adequate = [{'openness': 55, 'route': 'medium'}, {'openness': 80, 'route': 'deep'}]
        r = random.Random(34)
        got = collections.Counter(qd.walk(seq, adequate, ABOVE, rng=r)['decision']
                                  for _ in range(600))
        self.assertGreater(got[Decision.THROW], 0)


class TheBlitzIsABetWithTwoFaces(unittest.TestCase):
    """⚠️ Measured on an ALL_OUT overload (two unblocked rushers), 8,000 dropbacks a cell:

        coverage intact     below average  sack 60%  |  above average  escape 67%, sack 2%
        skeletal coverage   below average  throw 100% |  above average  throw 100%

    The same call is a near-certain sack or a free completion depending only on whether the
    coverage it stripped actually broke down — which is the real risk and reward of
    blitzing, arrived at without either side being tuned in."""

    def testAnOverloadSacksAQBWhoOwnsNothing(self):
        r = random.Random(40)
        # ⚠️ MUST SIT BELOW THE BAR MINUS THE LARGEST PRESSURE RELIEF, not merely below
        # THROW_BAR. A collapsing pocket widens what counts as open, so at bar 39 the
        # effective floor here is 34 — and the old fixture used exactly 34, which meant
        # every overload resolved as a clean throw the moment the bar was re-tuned. Derived
        # from the constants so it cannot silently land on the boundary again.
        _floor = qd.THROW_BAR - max(qd.THROW_BAR_PRESSURE_RELIEF.values()) - 6
        tight = [{'openness': _floor, 'route': t} for t in ('short', 'medium', 'long', 'deep')]
        c = collections.Counter()
        for _ in range(4000):
            seq = pocket.pocketSequence(4, 84, 74, 3, freeRushers=2, rng=r)
            c[qd.walk(seq, tight, BELOW, rng=r)['decision']] += 1
        # ⚠️ ASSERTED AS THE DOMINANT OUTCOME, NOT AS A THRESHOLD. The bare `> 0.35`
        # assumed the ball could never come out under duress, which was true only while
        # the collapse menu had no forced throw in it — the defect that ran interceptions
        # 40% light and sacks 39% heavy. A skill-less quarterback now sometimes throws it
        # up into the coverage instead of going down, which is the pick this fixture's
        # tight windows exist to produce, so the sack share moves and must not be pinned.
        top = c.most_common(1)[0][0]
        self.assertIs(top, Decision.SACK,
                      f'an unblocked overload barely troubles a skill-less QB: {c}')
        self.assertGreater(c[Decision.SACK] / 4000, 0.30, f'{c}')

    def testTheSAMEOverloadIsSurvivedByASkilledOne(self):
        """The clearest statement of the option-count model there is: identical
        catastrophe, opposite outcome, and the only difference is what he owns."""
        r = random.Random(41)
        # ⚠️ MUST SIT BELOW THE BAR MINUS THE LARGEST PRESSURE RELIEF, not merely below
        # THROW_BAR. A collapsing pocket widens what counts as open, so at bar 39 the
        # effective floor here is 34 — and the old fixture used exactly 34, which meant
        # every overload resolved as a clean throw the moment the bar was re-tuned. Derived
        # from the constants so it cannot silently land on the boundary again.
        _floor = qd.THROW_BAR - max(qd.THROW_BAR_PRESSURE_RELIEF.values()) - 6
        tight = [{'openness': _floor, 'route': t} for t in ('short', 'medium', 'long', 'deep')]
        c = collections.Counter()
        for _ in range(4000):
            seq = pocket.pocketSequence(4, 84, 74, 3, freeRushers=2, rng=r)
            c[qd.walk(seq, tight, ABOVE, rng=r)['decision']] += 1
        self.assertGreater((c[Decision.ESCAPE] + c[Decision.SCRAMBLE]) / 4000, 0.5)
        self.assertLess(c[Decision.SACK] / 4000, 0.15)

    def testSKELETALCoverageFlipsItEntirely(self):
        """`BlitzPackage` calls ALL_OUT 'massive pressure, skeletal coverage' — so on the
        plays where the pocket dies fastest the receivers should be most open, and the bet
        pays off instead."""
        r = random.Random(42)
        wide = [{'openness': 72, 'route': t} for t in ('short', 'medium', 'long', 'deep')]
        for qb in (BELOW, ABOVE):
            c = collections.Counter()
            for _ in range(2000):
                seq = pocket.pocketSequence(4, 84, 74, 3, freeRushers=2, rng=r)
                c[qd.walk(seq, wide, qb, rng=r)['decision']] += 1
            self.assertGreater(c[Decision.THROW] / 2000, 0.8)

    def testSackRateRisesWithTheOVERLOAD(self):
        r = random.Random(43)
        # ⚠️ MUST SIT BELOW THE BAR MINUS THE LARGEST PRESSURE RELIEF, not merely below
        # THROW_BAR. A collapsing pocket widens what counts as open, so at bar 39 the
        # effective floor here is 34 — and the old fixture used exactly 34, which meant
        # every overload resolved as a clean throw the moment the bar was re-tuned. Derived
        # from the constants so it cannot silently land on the boundary again.
        _floor = qd.THROW_BAR - max(qd.THROW_BAR_PRESSURE_RELIEF.values()) - 6
        tight = [{'openness': _floor, 'route': t} for t in ('short', 'medium', 'long', 'deep')]
        got = []
        for free in (0, 1, 2):
            c = collections.Counter()
            for _ in range(3000):
                seq = pocket.pocketSequence(4, 84, 74, 3, freeRushers=free, rng=r)
                c[qd.walk(seq, tight, BELOW, rng=r)['decision']] += 1
            got.append(c[Decision.SACK] / 3000)
        self.assertEqual(got, sorted(got), f'sacks did not rise with free rushers: {got}')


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
