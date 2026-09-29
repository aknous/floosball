"""Corners fit a run outside-in, a block is not taken at a man's back, and a catch out of bounds is
no catch (owner, 2026-09-28: *"give corners their run fits"*; Film Room play 1203, an interception by
a corner standing past the sideline)."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _field():
    f = FS.FieldState(30.0).align()
    f.ballCarrier = 'rb'
    return f


class TheCornerHoldsHisAlleyThenSqueezes(unittest.TestCase):
    def _target(self, carrierX):
        f = _field()
        rb, cb = f.get('rb'), f.get('cb1')
        rb.x, rb.y = carrierX, 0.0
        cb.x, cb.y = f.los + 6.0, 16.0
        job = FS.Contain()
        return f, job.target(cb, f, lambda s: f.actors[s].pos)

    def testWhileTheBallIsInTheBackfieldHeHoldsTheLaneOutsideTheWidestGap(self):
        f, (x, y) = self._target(_field().los - 3.0)
        alley = max(abs(g) for g in FS.GAPS.values()) + FS.CONTAIN_LEVERAGE
        self.assertAlmostEqual(y, alley, msg='he squeezed to the ball before it had chosen a hole')
        self.assertGreaterEqual(x, f.los, msg='a force player meets it at the line, not in the backfield')

    def testOnceTheBallCommitsAtTheLineHeSqueezesOnItsOutsideShoulder(self):
        f, (x, y) = self._target(_field().los + 1.0)
        self.assertAlmostEqual(y, FS.CONTAIN_LEVERAGE)

    def testTheBallOutsideHimMeansHeIsBeatenAndPursues(self):
        f = _field()
        rb, cb = f.get('rb'), f.get('cb1')
        rb.x, rb.y = f.los - 2.0, 18.0
        cb.x, cb.y = f.los + 6.0, 16.0
        job = FS.Contain()
        job.target(cb, f, lambda s: f.actors[s].pos)
        self.assertTrue(job.beaten)


class NoBlockAtHisBack(unittest.TestCase):
    def testHisBackIsWhereHisHipsSayNotWhereHeIsRunning(self):
        f = _field()
        wr, cb = f.get('wr1'), f.get('cb1')
        cb.x, cb.y, cb.fx, cb.fy, cb.vxs, cb.vys = 30.0, 10.0, 0.0, -1.0, 0.0, -6.0
        wr.x, wr.y = 30.0, 12.0                          # behind him, the way his hips face
        self.assertTrue(f._behindHim(wr, cb))
        cb.fx, cb.fy = -1.0, 0.0                         # running sideways, squared to the line
        wr.x, wr.y = 28.5, 10.5                          # the lead back meeting him from the front
        self.assertFalse(f._behindHim(wr, cb), msg='square to the blocker is legal, whatever his feet are doing')


class ACatchOutOfBoundsIsNoCatch(unittest.TestCase):
    def _judge(self, verdict, who, y):
        f = _field()
        m = f.get(who)
        m.x, m.y = f.los + 10.0, y
        old = FS._resolveArrival
        FS._resolveArrival = lambda field, rng: (verdict, who, 0.5, 0.3)
        try:
            return FS.resolveArrival(f, None)[0]
        finally:
            FS._resolveArrival = old

    def testAPickByAManPastTheSidelineIsIncomplete(self):
        lo, hi = FS.sidelines(_field())
        self.assertEqual(self._judge('intercepted', 'cb1', lo - 1.0), 'incomplete')
        self.assertEqual(self._judge('intercepted', 'cb1', lo + 2.0), 'intercepted')

    def testSoIsACatchByAReceiverStandingOutOfBounds(self):
        lo, hi = FS.sidelines(_field())
        self.assertEqual(self._judge('complete', 'wr1', hi + 0.5), 'incomplete')
        self.assertEqual(self._judge('complete', 'wr1', hi - 1.0), 'complete')


if __name__ == '__main__':
    unittest.main()
