"""A pursuer's aim is continuous: with no intercept he runs to his closest approach, which is the
intercept point at the moment one barely exists (2026-09-27, the catch-and-run tail)."""
import logging
import math
import types
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _chase(carrierVx):
    f = FS.FieldState(30.0).align()
    d = f.get('s')
    d.x, d.y, d.currentSpeed = 45.0, 10.0, 0.0
    mark = types.SimpleNamespace(x=40.0, y=0.0, vxs=carrierVx, vys=0.0, slot='wr1')
    return d, mark, f


class TheAimDoesNotJump(unittest.TestCase):
    def testAcrossTheEdgeOfAnInterceptTheSpotMovesALittle(self):
        spots = []
        for v in [6.0 + 0.1 * k for k in range(40)]:
            d, mark, f = _chase(v)
            spots.append((FS.interceptSpot(d, mark) is not None, FS.pursuitSpot(d, mark, f)))
        flips = [i for i in range(1, len(spots)) if spots[i][0] != spots[i - 1][0]]
        self.assertTrue(flips, 'the fixture must cross from catchable to not')
        for i in flips:
            (_, a), (_, b) = spots[i - 1], spots[i]
            self.assertLess(math.hypot(a[0] - b[0], a[1] - b[1]), 3.0,
                            f'the aim jumped {a} -> {b} where the intercept vanished')

    def testWithAnInterceptHeStillTakesTheEarliest(self):
        d, mark, f = _chase(5.0)
        self.assertEqual(FS.pursuitSpot(d, mark, f), FS.interceptSpot(d, mark))


if __name__ == '__main__':
    unittest.main()
