"""Routes develop, and that is what makes holding the ball a decision.

⚠️ WITHOUT THIS THE POCKET SEQUENCE IS ONLY A COUNTDOWN. `calculateReceiverOpenness` is
called once per receiver and returns a number, so openness never changes — which means
waiting can never pay, the correct play is always to bail at the first checkpoint, and
every quarterback is the same cautious quarterback. Development is the other half of the
trade:

    hold on and the deep route arrives — but the pocket degrades while you wait.

The shape, with a base openness of 60 on every route across a four-checkpoint drop:

    cp     short   medium    long    deep    best
     1      60.0     46.8    33.6    20.4    short
     2      51.0     60.0    46.8    33.6    medium
     3      43.3     51.0    60.0    46.8    long
     4      36.8     43.3    51.0    60.0    deep

⚠️ THE ORDERING ROTATES, and that is the whole point — a single sample can only ever
produce one ordering, which is why a quarterback currently has no reason to wait for
anything.

Run: .venv/bin/python test_route_development.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import routes  # noqa: E402

TIERS = ('short', 'medium', 'long', 'deep')


class EveryRouteArrivesOnItsOwnSchedule(unittest.TestCase):

    def testEachTierPeaksAtItsOwnCheckpoint(self):
        for tier in TIERS:
            peak = routes.peakFor(tier)
            self.assertAlmostEqual(routes.developmentFactor(tier, peak), 1.0, places=6)

    def testTheyPeakInDepthORDER(self):
        peaks = [routes.peakFor(t) for t in TIERS]
        self.assertEqual(peaks, sorted(peaks))
        self.assertEqual(len(set(peaks)), len(TIERS), 'two tiers peak together')

    def testAnUnknownTierFallsBackRatherThanCrashing(self):
        self.assertEqual(routes.peakFor('nonsense'), routes.DEFAULT_PEAK)


class DepthDecidesHowEarlyIsTOOEarly(unittest.TestCase):
    """⚠️ THE BUG THE FIRST DRAFT HAD. It interpolated from a floor to 1.0 across each
    route's OWN span, so medium, long and deep were all equally unavailable at checkpoint
    1 — the one place they should differ most. A seven-step concept and a five-step one
    looked identical on the first read."""

    def testDeeperRoutesAreLessAvailableOnTheFirstRead(self):
        first = [routes.developmentFactor(t, 1) for t in TIERS]
        self.assertEqual(first, sorted(first, reverse=True),
                         f'depth does not order availability at checkpoint 1: {first}')
        self.assertEqual(len(set(first)), len(TIERS),
                         'two tiers are equally available early — depth is not deciding')

    def testADeepRouteIsNotUNCOVERABLEEarly(self):
        """Not zero: he is not there YET. A QB who throws it anyway should be making a bad
        decision rather than an impossible one."""
        self.assertGreater(routes.developmentFactor('deep', 1), 0.0)
        self.assertGreaterEqual(routes.developmentFactor('deep', 1), routes.PRE_PEAK_FLOOR)


class BeingLateIsSurvivableAndBeingEarlyIsNot(unittest.TestCase):

    def testTheDecayIsGentlerThanTheRISE(self):
        """A route springs open at its break and the defender closes gradually."""
        rise = 1.0 - routes.developmentFactor('deep', 3)          # one checkpoint early
        decay = 1.0 - routes.developmentFactor('short', 2)        # one checkpoint late
        self.assertGreater(rise, decay,
                           'being a beat early should cost more than being a beat late')

    def testDevelopmentNeverEXCEEDSTheBaseSample(self):
        """It says WHEN a receiver reaches his ceiling on this snap, never that he beats
        it — the base sample is still the receiver-vs-coverage contest."""
        for tier in TIERS:
            for cp in range(1, 6):
                self.assertLessEqual(routes.developmentFactor(tier, cp), 1.0)
                self.assertLessEqual(routes.opennessAt(60, tier, cp), 60.0)

    def testOpennessStaysOnScale(self):
        self.assertEqual(routes.opennessAt(-10, 'short', 1), 0.0)
        self.assertEqual(routes.opennessAt(500, 'short', 1), 100.0)


class TheBESTTargetChanges(unittest.TestCase):
    """⚠️ THE ASSERTION THE WHOLE MODULE EXISTS FOR. One sample gives one ordering
    forever; this is what gives a quarterback something to wait for."""

    def testTheReadWalksOutwardsAsTheCheckpointsPass(self):
        targets = [{'openness': 60, 'route': t} for t in TIERS]
        picked = [routes.bestAt(targets, cp)['route'] for cp in (1, 2, 3, 4)]
        self.assertEqual(picked, list(TIERS),
                         f'the read did not walk short-to-deep: {picked}')

    def testAWIDEOPENShortRouteStillWinsLate(self):
        """Development is a multiplier on a real sample, not a replacement for it — a
        receiver who genuinely beat his man early should not be discarded because the
        clock moved on."""
        targets = [{'openness': 95, 'route': 'short'}, {'openness': 30, 'route': 'deep'}]
        self.assertEqual(routes.bestAt(targets, 4)['route'], 'short')

    def testAnEmptyTargetListIsNoneRatherThanAnError(self):
        self.assertIsNone(routes.bestAt([], 1))

    def testItReadsAnEnumROUTEAsWellAsAString(self):
        """`selectPassTarget` builds targets carrying a PassType, not a name."""
        class _T:
            name = 'deep'
        targets = [{'openness': 60, 'route': _T()}, {'openness': 60, 'route': 'short'}]
        self.assertIs(routes.bestAt(targets, 4)['route'].__class__, _T)


if __name__ == '__main__':
    unittest.main(verbosity=2)
