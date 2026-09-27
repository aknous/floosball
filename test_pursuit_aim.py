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
        d.discipline = 100.0                      # no self-overrating: the true intercept
        self.assertEqual(FS.pursuitSpot(d, mark, f), FS.interceptSpot(d, mark))


if __name__ == '__main__':
    unittest.main()


def _ball(f, to, at, seconds):
    return types.SimpleNamespace(to=to, at=at, seconds=seconds, frm='qb')


class HeReadsTheThrowInFlight(unittest.TestCase):
    def _setup(self, safetyAt, seconds):
        f = FS.FieldState(30.0).align()
        r = f.get('wr2')
        r.x, r.y = 36.0, 18.0
        r.vxs, r.vys = 6.0, 2.4                   # running on toward the sideline
        d = f.get('s2')
        d.x, d.y, d.currentSpeed = safetyAt[0], safetyAt[1], 6.0
        b = _ball(f, 'wr2', (37.3, 20.0), seconds)
        return f, r, d, b

    def testCloseEnoughHeMeetsTheCatch(self):
        f, r, d, b = self._setup((39.0, 17.0), 1.0)
        self.assertEqual(FS.cutOffAfterCatch(d, f, b, b.at), b.at)

    def testTooFarHeCutsHimOffUpfield(self):
        f, r, d, b = self._setup((43.0, 13.5), 0.3)
        spot = FS.cutOffAfterCatch(d, f, b, b.at)
        self.assertGreater(spot[0], b.at[0] + 1.0, 'he aimed at the catch spot he could not reach')
        lo, hi = FS.sidelines(f)
        self.assertLessEqual(spot[1], hi, 'his cut-off is off the field')


class ARecklessManTakesTooSharpAnAngle(unittest.TestCase):
    def testHeAimsShorterThanADisciplinedMan(self):
        spots = {}
        for disc in (100.0, 60.0):
            d, mark, f = _chase(8.0)
            d.discipline = disc
            spots[disc] = FS.pursuitSpot(d, mark, f)
        self.assertLess(spots[60.0][0], spots[100.0][0], 'the reckless man took the same angle')


class HeCannotRunOffTheField(unittest.TestCase):
    def testTheProjectedPathTurnsUpTheSideline(self):
        mark = types.SimpleNamespace(x=36.0, y=21.0, vxs=5.6, vys=2.4)
        bounds = (-26.67, 23.42)                   # a snap on the right hash (play 1009)
        x, y = FS.markAt(mark, 2.0, bounds)
        self.assertLessEqual(y, bounds[1] - 1.0 + 1e-9)
        self.assertGreater(x, 36.0 + 5.6 * 2.0, 'the lateral run turns into ground up the line')

    def testAPursuersCutOffIsOnTheField(self):
        f = FS.FieldState(30.0, hashY=3.25).align()
        d = f.get('s2')
        d.x, d.y, d.currentSpeed, d.discipline = 58.0, 8.0, 7.0, 100.0
        mark = types.SimpleNamespace(x=37.3, y=20.0, vxs=5.6, vys=2.4, slot='wr2')
        spot = FS.pursuitSpot(d, mark, f)
        self.assertLessEqual(spot[1], FS.sidelines(f)[1], f'he aimed off the field at {spot}')
