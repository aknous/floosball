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
import unittest
import field as F
import routes as R

SLOW, MID, FAST = 72.0, 80.0, 88.0          # the real in-game range is 71-91


class MovementIsFree(unittest.TestCase):
    def testFasterPlayersCoverMoreGround(self):
        self.assertGreater(F.yardsPerRound(FAST), F.yardsPerRound(SLOW))

    def testTheANCHORIsTheOneThatReproducedTheRouteTree(self):
        """⚠️ Not invented: a seven-step drop is ~3s and yields four checkpoints, so a round
        is ~0.75s, and ~9 yd/s for a quick receiver. Tested against the hand-authored tree
        this reproduces 14 of 19 break checkpoints with no miss worse than one round — two
        independent methods agreeing, which is why the anchor is trusted."""
        self.assertAlmostEqual(F.yardsPerRound(100), 9.0 * 0.75, places=2)
        self.assertAlmostEqual(F.yardsPerRound(60), 7.0 * 0.75, places=2)


class PursuitIsInterceptionNotAFootrace(unittest.TestCase):
    """The whole point of the module."""

    def _straight(self, speed):
        return (F.yardsPerRound(speed), 0.0)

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

    def testASMALLLEADIsCatchableAndABIGONEIsNot(self):
        """The run-down. A faster defender two yards back gets him; eight yards back does
        not, which is the difference between a long gain and a score."""
        v = self._straight(MID)
        near = F.interceptTime((1.0, 0.0), FAST, (3.0, 0.0), v, MID)
        far = F.interceptTime((-5.0, 0.0), FAST, (3.0, 0.0), v, MID)
        self.assertIsNotNone(near)
        self.assertLess(near, 8.0)
        self.assertTrue(far is None or far > 20.0, f'an eight-yard lead was run down in {far}')

    def testTheANGLEQualityIsBoundedAndZeroWhenLost(self):
        self.assertEqual(F.pursuitAngleQuality((0.0, 0.0), SLOW, (3.0, 0.0),
                                               self._straight(FAST), FAST), 0.0)
        q = F.pursuitAngleQuality((15.0, 10.0), SLOW, (3.0, 0.0), self._straight(FAST), FAST)
        self.assertGreater(q, 0.0)
        self.assertLessEqual(q, 1.0)


class RoutesHaveAPathNotJustADepth(unittest.TestCase):
    def testEveryRouteDeclaresABreakDirection(self):
        """⚠️ From the owner's route reference, and the missing half of the geometry — a
        route with a depth and a time but no PATH cannot be covered, only counted."""
        for name, spec in R.ROUTE_TREE.items():
            self.assertIn(spec.get('break'), ('in', 'out', 'back', 'across', 'straight'), name)

    def testACROSSERACTUALLYCROSSES(self):
        """⚠️ Lateral is signed relative to the receiver's OWN side. A first pass had
        `across` positive and sent a drag from the right hash out to lateral 23 — running
        him off the field instead of across it."""
        for start in (12.0, -12.0):
            end = F.receiverPosition('drag', 4, startLateral=start)[1]
            self.assertLess(end * start, 0, f'a drag from {start} finished at {end}')

    def testInAndOutBreakOppositeWays(self):
        inn = F.receiverPosition('slant', 4, startLateral=12.0)[1]
        out = F.receiverPosition('squareOut', 4, startLateral=12.0)[1]
        self.assertLess(inn, 12.0)
        self.assertGreater(out, 12.0)

    def testAFasterReceiverReachesHisBreakSooner(self):
        """⚠️ What the hand-authored `breaksAt` table CANNOT express, and the reason movement
        belongs in the model at all."""
        slow = F.receiverPosition('dig', 3, speed=SLOW)[0]
        fast = F.receiverPosition('dig', 3, speed=FAST)[0]
        self.assertGreater(fast, slow)

    def testTheJAMCostsROUNDSNotSpeed(self):
        """⚠️ The currency of the jam. A won jam must not slow him — it must delay him, so
        the throw arrives at the read before he does. That is how coverage actually works,
        and it is the unit the whole system already trades in."""
        clean = F.receiverPosition('dig', 3, speed=MID)
        jammed = F.receiverPosition('dig', 3, speed=MID, jammed=1)
        self.assertLess(jammed[0], clean[0])
        # ...and he is exactly one round behind, not moving slower
        self.assertAlmostEqual(jammed[0], F.receiverPosition('dig', 2, speed=MID)[0], places=3)

    def testAJammedReceiverIsStillAtTheLineOnRoundOne(self):
        self.assertEqual(F.receiverPosition('go', 1, startLateral=9.0, jammed=1), (0.0, 9.0))


if __name__ == '__main__':
    unittest.main(verbosity=2)
