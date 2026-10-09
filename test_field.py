"""Positions, movement, and whether a pursuer can cut somebody off.

⚠️ THIS SUITE EXISTS FOR ONE CLAIM: that pursuit is INTERCEPTION and not a footrace. It is
the largest measured threat to the initiative design. Owner: "I have a feeling it will
create more big plays just because nobody can close the gap fast enough" — and measured
against the real league he is right about the footrace:

    in-game speed spans 71-91 (compression pulls it in from a raw 55-100)
    fastest realistic closing speed:   0.518 yards per round
    rounds to close a 3-yard gap:      6      (a play is ~4-8 rounds)

⚠️ The failure that implies is worse than extra big plays: separation would become STATIC,
which is the same "decided before it starts" defect the route model had, in spatial form.

Run: ./run_tests.sh field
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import logging; logging.disable(logging.WARNING)
import random
import field
import unittest
import field as F
import routes as R

# the rostered league's p10 / p50 / p90 speed rating (2026-10-09; the old 72 / 80 / 88 assumed a 71-91 league, and on
# the combine's speed scale 88 against 80 is a 0.3 yd/s difference -- a p75 against the median, not "faster")
SLOW, MID, FAST = 65.0, 80.0, 93.0


class MovementIsFree(unittest.TestCase):
    def testFasterPlayersCoverMoreGround(self):
        self.assertGreater(F.yardsPerSecond(FAST), F.yardsPerSecond(SLOW))

    def testTopSpeedIsTheCombines(self):
        """⚠️ THE SCALE IS THE COMBINE'S (owner, 2026-10-09: *"lets try to match to the combine"*). It was pinned to a
        SPREAD against per-frame game speeds (p10 4.46 / p50 6.72 / p90 9.13 -- how fast men move at any moment, not
        their top), which made the median player top out at 8.0 yd/s and run a 5.9 forty. Now a man at the rostered
        league's p10 / p50 / p90 rating (65 / 80 / 93) has the top speed that, with his launch, runs the NFL's forty AND
        ten-yard split at that percentile: 9.78 / 10.37 / 10.77 yd/s (`field.SPEED_FLOOR_YPS`, `combine_reference.py`).
        The fastest man alive tops out near what real tracking records."""
        for rating, top in ((65, 9.78), (80, 10.37), (93, 10.77)):
            self.assertAlmostEqual(F.yardsPerSecond(rating), top, delta=0.08)
        self.assertLessEqual(F.SPEED_CEIL_YPS, 11.2, 'faster than any speed real tracking records')
        self.assertGreaterEqual(F.SPEED_CEIL_YPS, 10.8, 'the fastest player alive must reach the tracked maximum')


class PursuitIsInterceptionNotAFootrace(unittest.TestCase):
    """The whole point of the module."""

    def _straight(self, speed):
        return (F.yardsPerSecond(speed), 0.0)

    def testAFootraceFromDirectlyBEHINDIsHopeless(self):
        """⚠️ The measurement that motivated all of this: closing at the DIFFERENCE of speeds
        is 0.5 yards a round, so a slower man behind a faster one never arrives."""
        t = F.interceptTime((0.0, 0.0), SLOW, (3.0, 0.0), self._straight(FAST), FAST)
        self.assertIsNone(t)

    def testBUTANANGLECATCHESHIM(self):
        """A slower defender with POSITION intercepts a faster carrier. This is the fact the
        whole design rests on — and it is why the closing risk is survivable."""
        t = F.interceptTime((15.0, 10.0), SLOW, (3.0, 0.0), self._straight(FAST), FAST)
        self.assertIsNotNone(t)
        self.assertLess(t, 8.0)

    def testAREALISTICALIGNMENTCatchesEvenAnEliteBack(self):
        """⚠️ THE ANSWER TO THE BIG-PLAY WORRY, and it is the ALIGNMENT that provides it:
        defenders start DOWNFIELD, so they hold angles by default. A big play means beating
        the last man's angle, not outrunning the field."""
        carrier, v = (3.0, 0.0), self._straight(91.0)
        alignment = [((5.0, 4.0), 80.0), ((7.0, 12.0), 84.0), ((12.0, 1.0), 82.0)]
        caught = [F.interceptTime(p, s, carrier, v, 91.0) for p, s in alignment]
        self.assertTrue(any(t is not None for t in caught),
                        'nobody can intercept from a normal alignment')

    # A carry is over in about six seconds. Anything that takes longer than a play does not
    # happen in a game, whatever the arithmetic says.
    PLAY_SECONDS = 6.0

    def testASMALLLEADIsCatchableAndABIGONEIsNot(self):
        """The run-down. A faster defender two yards back gets him; eight yards back does not
        get him BEFORE THE PLAY IS OVER, which is the difference between a long gain and a
        score.

        ⚠️ THE BAR USED TO BE 20 SECONDS AND THAT WAS A PROXY FOR "NEVER". It held only
        because the speed curve was too narrow to close anything: an 88 chased an 80 at 0.4
        yd/s, so eight yards took twenty seconds by arithmetic rather than by football. Real
        tracking puts a genuine speed difference near 1 yd/s, and a faster man really does run
        people down over forty yards -- so the honest question is whether he does it inside a
        play, not whether he could given a minute."""
        v = self._straight(MID)
        near = F.interceptTime((1.0, 0.0), FAST, (3.0, 0.0), v, MID)
        far = F.interceptTime((-5.0, 0.0), FAST, (3.0, 0.0), v, MID)
        self.assertIsNotNone(near)
        self.assertLess(near, self.PLAY_SECONDS, 'a two-yard lead has to be catchable')
        self.assertTrue(far is None or far > self.PLAY_SECONDS,
                        f'an eight-yard lead was run down inside a play: {far}')
        self.assertTrue(far is None or far > near * 2.5,
                        'a big lead is not qualitatively different from a small one')

class RoutesHaveAPathNotJustADepth(unittest.TestCase):
    def testEveryRouteDeclaresABreakDirection(self):
        """⚠️ From the owner's route reference, and the missing half of the geometry — a
        route with a depth and a time but no PATH cannot be covered, only counted."""
        for name, spec in R.ROUTE_TREE.items():
            self.assertIn(spec.get('break'), ('in', 'out', 'back', 'across', 'straight'), name)

if __name__ == '__main__':
    unittest.main(verbosity=2)
