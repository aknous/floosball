"""A passer on the move throws where a passer on the move throws; the drill keeps its depth.

Owner, 2026-09-24, viewer play 1012: *"running towards the sideline and then throwing across the
field to a receiver behind the LOS"*, and *"when receivers are trying to get open, they should
maintain a certain amount of depth past the LOS"*.
"""
import logging
import types
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import initiative as I


def _state(qbVy, rx, ry):
    f = FS.FieldState(30.0).align()
    qb, r = f.get('qb'), f.get('wr1')
    qb.x, qb.y, qb.vxs, qb.vys = f.los - 5.0, 3.0, 0.0, qbVy
    r.x, r.y, r.vxs, r.vys = f.los + rx, ry, 0.0, 0.0
    r.objective = None
    return types.SimpleNamespace(field=f), qb


class OnTheRun(unittest.TestCase):
    def testNotToACatchBehindTheLine(self):
        st, qb = _state(6.0, -2.0, 12.0)
        self.assertFalse(I._throwableOnTheRun(st, qb, 'wr1'))

    def testNotBackAcrossTheField(self):
        st, qb = _state(6.0, 10.0, -15.0)        # rolling right, man far on the left
        self.assertFalse(I._throwableOnTheRun(st, qb, 'wr1'))

    def testToTheSideHeIsRollingTo(self):
        st, qb = _state(6.0, 10.0, 15.0)
        self.assertTrue(I._throwableOnTheRun(st, qb, 'wr1'))

    def testStraightDownfieldIsFine(self):
        st, qb = _state(6.0, 12.0, 0.0)
        self.assertTrue(I._throwableOnTheRun(st, qb, 'wr1'))


class TheDrillKeepsItsDepth(unittest.TestCase):
    def testTheSpotIsNeverShallowerThanTheFloor(self):
        f = FS.FieldState(30.0).align()
        r = f.get('wr1')
        r.x, r.y = f.los + 1.0, -12.0             # he has drifted back to the line
        job = FS.RunRoute(route='drag', stemY=r.y)
        x, _y = job.drillSpot(r, f)
        self.assertGreaterEqual(x, f.los + FS.SCRAMBLE_DRILL_MIN_DEPTH - 1e-6)


if __name__ == '__main__':
    unittest.main()
