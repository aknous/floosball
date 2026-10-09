"""A man whose hips follow his feet keeps his speed into a turn; a man whose job holds his hips pays
for running where they do not point (2026-09-28: sweep backs slowed 7.5 -> 2.4 yd/s at the corner)."""
import logging
import math
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _runner(faceWant=None):
    f = FS.FieldState(30.0).align()
    a = f.get('rb')
    a.x, a.y = 29.0, 10.0
    a.vxs, a.vys, a.currentSpeed = 0.0, 7.5, 7.5          # sprinting across the field
    a.fx, a.fy = 0.0, 1.0                                 # hips along his run
    a.faceWant = faceWant
    return f, a


def _speedAfterReaim(faceWant=None, steps=1):
    f, a = _runner(faceWant)
    for _ in range(steps):
        a.moveToward((a.x + 12.0, a.y), 1.0 / 12.0, arrive=False, defer=True)   # re-aimed straight upfield
        a.stride()
    return math.hypot(a.vxs, a.vys)


class ATurnIsHisFooting(unittest.TestCase):
    def testFreeHipsKeepMostOfHisSpeedIntoTheTurn(self):
        self.assertGreater(_speedAfterReaim(None), 6.0)

    def testHeldHipsStillPayForRunningOffThem(self):
        """A man told to keep facing across the field (a shuffle) cannot sprint upfield: he settles at his held cap,
        `FACING_LATERAL` of his top.

        ⚠️ AND HE GETS THERE AT HIS GRIP, NOT IN ONE STEP (2026-10-08, `capBleeds`). This used to assert under 5.5 yd/s
        after a SINGLE 1/12 s step -- 7.5 to 5.5 in 0.0625 s is 32 yd/s^2, four times what his feet can take, and it
        was the cap being clipped rather than his legs braking."""
        f, a = _runner((0.0, 1.0))
        one = _speedAfterReaim((0.0, 1.0), steps=1)
        seconds = (1.0 / 12.0) * 0.75
        self.assertGreater(one, 7.5 - FS.gripAt(a.agility, 7.5) * seconds - 0.05, 'lost speed faster than his grip')
        settled = _speedAfterReaim((0.0, 1.0), steps=24)
        cap = a.topSpeed * FS.facingFactor(0.0)
        self.assertLess(settled, cap + 0.25, 'still sprinting off his hips after a second and a half')
        self.assertLess(_speedAfterReaim((0.0, 1.0), steps=48), _speedAfterReaim(None, steps=48) - 1.0)


if __name__ == '__main__':
    unittest.main()
