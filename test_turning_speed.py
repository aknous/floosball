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


def _speedAfterReaim(faceWant=None):
    f, a = _runner(faceWant)
    a.moveToward((a.x + 12.0, a.y), 1.0 / 12.0, arrive=False, defer=True)   # re-aimed straight upfield
    a.stride()
    return math.hypot(a.vxs, a.vys)


class ATurnIsHisFooting(unittest.TestCase):
    def testFreeHipsKeepMostOfHisSpeedIntoTheTurn(self):
        self.assertGreater(_speedAfterReaim(None), 6.0)

    def testHeldHipsStillPayForRunningOffThem(self):
        # a man told to keep facing across the field (a shuffle) cannot sprint upfield
        self.assertLess(_speedAfterReaim((0.0, 1.0)), 5.5)


if __name__ == '__main__':
    unittest.main()
