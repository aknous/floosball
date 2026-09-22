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

SLOW, MID, FAST = 72.0, 80.0, 88.0          # the real in-game range is 71-91


class MovementIsFree(unittest.TestCase):
    def testFasterPlayersCoverMoreGround(self):
        self.assertGreater(F.yardsPerSecond(FAST), F.yardsPerSecond(SLOW))

    def testTheSPREADIsTheOneRealTrackingMeasured(self):
        """⚠️ THIS USED TO PIN THE ENDPOINTS (9.0 at attribute 100, 7.0 at 60) AND THE ENDPOINTS
        ARE NOT THE THING THAT MATTERS. The league does not use the 60-100 scale -- after the
        parity remap every player sits between 73 and 90 -- so those endpoints produced a
        REALIZED spread of 7.75 to 8.40 yd/s, a 0.65-yard band for the entire league, and
        nothing ever caught anybody.

        ⚠️ SO IT ASSERTS THE REALIZED SPREAD AGAINST REAL TRACKING INSTEAD. Measured over
        `ngs_highlights`, skill positions and the front seven peak at p10 4.46 / p50 6.72 /
        p90 9.13 with a maximum of 10.75 yd/s. The old constants fail this: their fastest
        possible player was slower than the real 90th percentile."""
        top = F.SPEED_CEIL_YPS
        self.assertLessEqual(top, 11.0, 'faster than any speed real tracking records')
        self.assertGreaterEqual(top, 10.0, 'the fastest player alive must clear the real p90')
        lo = F.yardsPerSecond(73)
        hi = F.yardsPerSecond(90)
        self.assertGreater(hi - lo, 1.5,
                           f'the league is one speed: {lo:.2f} to {hi:.2f} yd/s')


class PursuitIsInterceptionNotAFootrace(unittest.TestCase):
    """The whole point of the module."""

    def _straight(self, speed):
        return (F.yardsPerSecond(speed) * F.ROUND_SECONDS, 0.0)   # per ROUND, as interceptTime reads it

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
