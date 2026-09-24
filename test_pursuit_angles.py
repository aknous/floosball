"""Pursuit: run through the angle, pass `arrive` through wrappers, and find the EARLY intercept.

Owner, 2026-09-24 (pursuit). Measured on real rosters, 10% of carries went 40+ yards and nobody
was ever run down from the second level.
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _mover(slot, side, x, y, vx, vy, speed=80.0):
    a = FS.Actor(slot, side, x, y)
    a.speed = speed
    a.vx, a.vy = vx * FS.STEP_SECONDS, vy * FS.STEP_SECONDS
    a.setSpeed((vx * vx + vy * vy) ** 0.5)
    return a


class TheEarlyIntercept(unittest.TestCase):
    def testAManInFrontOfAFasterCarrierStillHasAnAngle(self):
        """The solver asked the END of its window first, so a defender who could meet a faster back
        in the next second was told there was no angle at all."""
        back = _mover('rb', FS.OFFENSE, 0.0, 0.0, 9.7, 0.0, speed=95.0)
        back.vxs, back.vys = 9.7, 0.0
        safety = _mover('s', FS.DEFENSE, 8.0, 0.8, 0.0, 0.0, speed=70.0)
        t = FS.interceptWhen(safety, back)
        self.assertIsNotNone(t, "he is standing on the back's line; of course he can meet him")
        self.assertLess(t, 1.5)


class HeRunsThroughIt(unittest.TestCase):
    def testAPursuerDoesNotBrakeOntoHisAngle(self):
        p = FS.PursueBall()
        p.holding = False
        self.assertFalse(p.arrive(None, None))
        p.holding = True
        self.assertTrue(p.arrive(None, None), 'waiting on the line for the ball is a spot to hold')

    def testTheLastManHoldsHisCushionAndAttacksThroughTheBall(self):
        ll = FS.LastLine()
        ll.attacking = False
        self.assertTrue(ll.arrive(None, None))
        ll.attacking = True
        self.assertFalse(ll.arrive(None, None))

    def testAReadPassesItThrough(self):
        """The step asks the OUTER objective; a wrapper that did not answer made every wrapped
        pursuer brake whatever his real job said."""
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.align()
        f.assignRunObjectives(gap='B-right')
        wrapped = [a for a in f.side(FS.DEFENSE) if isinstance(a.objective, FS.ReadRun)]
        self.assertTrue(wrapped)
        a = wrapped[0]
        rr = a.objective
        rr.readAt = -1.0                          # he has read it: his run job is live
        live = rr._live(a, f)
        if hasattr(live, 'attacking'):
            live.attacking = True
        if hasattr(live, 'holding'):
            live.holding = False
        self.assertEqual(rr.arrive(a, f), live.arrive(a, f))
        self.assertFalse(rr.arrive(a, f))


class TheLastManCommits(unittest.TestCase):
    def _field(self):
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.align()
        f.assignRunObjectives(gap='B-right')
        f.giveBall('rb')
        return f

    def testOnceHeComesHeKeepsComing(self):
        f = self._field()
        s = f.get('s')
        ll = FS.LastLine()
        ll.attacking = True
        rb = f.get('rb')
        rb.x = f.los + 3.0
        s.x = rb.x + 40.0                      # far outside any cushion
        tgt = ll.target(s, f, lambda slot: f.actors[slot].pos)
        self.assertTrue(ll.attacking)
        self.assertLess(tgt[0], s.x, 'he comes downhill, he does not go back to holding depth')

    def testHeDoesNotChaseIntoTheBackfield(self):
        f = self._field()
        s = f.get('s')
        ll = FS.LastLine()
        ll.attacking = True
        rb = f.get('rb')
        rb.x, rb.y = f.los - 5.0, 0.0
        rb.vxs, rb.vys = -3.0, 2.0              # drifting back and wide at the mesh
        s.x, s.y = f.los + 4.0, 0.0             # inside his cushion: he is coming
        s.setSpeed(0.0)
        tgt = ll.target(s, f, lambda slot: f.actors[slot].pos)
        self.assertGreaterEqual(tgt[0], f.los - 1e-9)


if __name__ == '__main__':
    unittest.main()
