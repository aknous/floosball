"""A corner on a run sets his edge deep of where the ball will be, not of where it is (`field_state.CONTAIN_KEEPS_IT_IN_FRONT`).

⚠️ OWNER, 2026-11-03 (breakaways: *"corners first then the back"*). Aimed a yard upfield of the ball as it was, he came
down to the line with the back still in the backfield and was passed: 0.29 corners in front of a carrier ten yards past
the line against the NFL's 1.46.

Run: .venv/bin/python test_corner_keeps_it_in_front.py
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _aim():
    f = FS.FieldState(30.0).align()
    f.ballCarrier = 'rb'
    rb = f.get('rb')
    rb.x, rb.y, rb.vxs, rb.vys = 29.0, 0.0, 6.0, 0.0           # a yard behind the line, coming hard upfield
    cb = f.get('cb1')
    cb.x, cb.y, cb.vxs, cb.vys = 36.0, -14.0, 0.0, 0.0
    job = FS.Contain()
    return job.target(cb, f, lambda s: (f.get(s).x, f.get(s).y))[0] - f.los


class TheBallInFrontOfHim(unittest.TestCase):
    def test_heSetsTheEdgeDeepOfWhereTheBallWillBe(self):
        self.assertGreater(_aim(), FS.CONTAIN_CUSHION + 2.0)

    def test_offHeCameDownToTheLine(self):
        keep = FS.CONTAIN_KEEPS_IT_IN_FRONT
        FS.CONTAIN_KEEPS_IT_IN_FRONT = False
        try:
            self.assertAlmostEqual(_aim(), FS.CONTAIN_CUSHION, places=3)
        finally:
            FS.CONTAIN_KEEPS_IT_IN_FRONT = keep


if __name__ == '__main__':
    unittest.main()
