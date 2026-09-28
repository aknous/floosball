"""A run defender watches the ball carrier, and the last man stays square to him while a shuffle gets
him where he is going (2026-09-27, the owner's film room play 1225: the safety crossed the field
looking at the sideline, and a small cut cost him a second to redirect)."""
import logging
import math
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _field(safetyAt, aim, carrierAt=(30.0, 0.0), carrierV=(6.0, 0.0)):
    f = FS.FieldState(30.0).align()
    rb = f.get('rb')
    rb.x, rb.y = carrierAt
    rb.vxs, rb.vys = carrierV
    f.ballCarrier = 'rb'
    s = f.get('s')
    s.x, s.y = safetyAt
    s.heldTarget = aim
    return f, s, rb


class HisEyesAreOnTheBall(unittest.TestCase):
    def testThePursuersLookAtTheCarrier(self):
        f, s, rb = _field((48.0, -8.0), (48.0, 3.0))
        want = ((rb.x - s.x), (rb.y - s.y))
        n = math.hypot(*want)
        for job in (FS.LastLine(), FS.PursueBall()):
            got = job.look(s, f, lambda sl: f.actors[sl].pos)
            self.assertIsNotNone(got, type(job).__name__)
            self.assertAlmostEqual(got[0], want[0] / n, places=6)
            self.assertAlmostEqual(got[1], want[1] / n, places=6)

    def testTheBoxStillReadsItsBlocker(self):
        """A man filling a gap reads the blocker in front of him to find the ball -- locking his eyes
        on the back is how a pulling guard he never saw takes him out."""
        self.assertFalse(hasattr(FS.FillGap, 'look'))
        self.assertFalse(hasattr(FS.Contain, 'look'))

    def testTheCarrierDoesNotLookAtHimself(self):
        f, s, rb = _field((48.0, -8.0), (48.0, 3.0))
        self.assertIsNone(FS.eyesOnTheBall(rb, f))


class _Flag:
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        self.was = getattr(FS, self.name)
        setattr(FS, self.name, True)

    def __exit__(self, *exc):
        setattr(FS, self.name, self.was)


class TheLastManStaysSquare(unittest.TestCase):
    """OFF by default (it cost the lateral chase); the rule itself is pinned so it can be revisited."""
    def _facing(self, aim, carrierAt=(30.0, 0.0)):
        f, s, rb = _field((48.0, -2.0), aim, carrierAt=carrierAt)
        with _Flag('LAST_LINE_SQUARE'):
            return FS.LastLine().facing(s, f, lambda sl: f.actors[sl].pos), s, rb

    def testWithTimeToShuffleHeFacesTheBall(self):
        got, s, rb = self._facing((48.0, 3.0))          # five yards across, the back three seconds off
        self.assertIsNotNone(got)
        self.assertAlmostEqual(math.hypot(*got), 1.0, places=6)
        self.assertLess(got[0], 0.0, 'square means facing back toward the ball')

    def testWhenTheShuffleCannotGetHimThereHeOpensAndRuns(self):
        got, s, rb = self._facing((48.0, 20.0), carrierAt=(44.0, 0.0))   # 22 yards across, no time
        self.assertIsNone(got)


class HelpIsAManWhoCanGetThere(unittest.TestCase):
    def testATeammateInTheBallsPathCounts(self):
        f, s, rb = _field((48.0, 0.0), (48.0, 0.0), carrierAt=(30.0, 0.0), carrierV=(6.0, 0.0))
        lb = f.get('lb')
        lb.x, lb.y, lb.vxs, lb.vys = 36.0, 1.0, 0.0, 0.0
        self.assertTrue(FS._canHelp(f, lb, rb, 3.0))

    def testAManAcrossTheFieldDoesNot(self):
        f, s, rb = _field((48.0, 0.0), (48.0, 0.0), carrierAt=(30.0, 0.0), carrierV=(6.0, 0.0))
        cb = f.get('cb1')
        cb.x, cb.y, cb.vxs, cb.vys = 40.0, 24.0, 0.0, 0.0      # between the ball and him, a field away
        self.assertFalse(FS._canHelp(f, cb, rb, 3.0))


class ThePacedMirrorIsADeadline(unittest.TestCase):
    """While the back still has help in front of him, the last man mirrors on a deadline; once
    nobody is left to make him cut, he sprints (owner, 2026-09-27: *"make it depend on situation"*)."""
    def _field(self, helpInFront):
        f, s, rb = _field((48.0, -4.0), (48.0, 0.0), carrierAt=(30.0, 0.0), carrierV=(3.0, 0.0))
        for d in f.side(FS.DEFENSE):
            if d.slot != 's':
                d.x, d.y, d.vxs, d.vys = 10.0, 25.0, 0.0, 0.0      # behind the ball, out of it
        if helpInFront:
            lb = f.get('lb')
            lb.x, lb.y = 36.0, 0.5                                # square in the back's path
        return f, s, rb

    def testWithHelpInFrontHeHasUntilTheFastestTheBallCouldArrive(self):
        f, s, rb = self._field(True)
        job = FS.LastLine()
        t = job.pace(s, f)
        self.assertIsNotNone(t)
        self.assertAlmostEqual(t, max(float(s.reaction), (job.holdAt(s, f) - rb.x) / max(3.0, rb.topSpeed)),
                               places=6)

    def testWithNobodyLeftToBeatHeSprints(self):
        f, s, rb = self._field(False)
        self.assertIsNone(FS.LastLine().pace(s, f))

    def testAttackingHeRunsFlatOut(self):
        f, s, rb = self._field(True)
        self.assertIsNone(FS.LastLine(attacking=True).pace(s, f))


if __name__ == '__main__':
    unittest.main()
