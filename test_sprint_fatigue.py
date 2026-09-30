"""Nobody holds top speed (2026-09-30): above his critical speed a man spends a sprint reserve, and his top slides
toward that critical speed as it empties. NFL long carries peak 2.5-3.5s in and then run at 85-92% of the peak."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _runner():
    a = FS.Actor(slot='rb', side=FS.OFFENSE, x=0.0, y=0.0, speed=90.0)
    return a


class NobodyHoldsTopSpeed(unittest.TestCase):
    def testFreshHeHasHisRatedTop(self):
        a = _runner()
        self.assertAlmostEqual(a.topSpeed, a.ratedTop)

    def testSprintingSpendsIt(self):
        a = _runner()
        top = a.ratedTop
        for _ in range(60):                     # ~4 seconds flat out
            a.currentSpeed = a.topSpeed
            a._spendSprint(1.0 / 16.0)
        self.assertLess(a.topSpeed, 0.93 * top)
        self.assertGreaterEqual(a.topSpeed, FS.CRITICAL_SPEED_SHARE * top - 1e-9)

    def testCruisingCostsNothing(self):
        a = _runner()
        for _ in range(100):
            a.currentSpeed = 0.8 * a.ratedTop     # under his critical speed
            a._spendSprint(1.0 / 16.0)
        self.assertAlmostEqual(a.topSpeed, a.ratedTop)

    def testItDoesNotComeBackWithinAPlay(self):
        a = _runner()
        for _ in range(60):
            a.currentSpeed = a.topSpeed
            a._spendSprint(1.0 / 16.0)
        tired = a.topSpeed
        for _ in range(40):
            a.currentSpeed = 0.0
            a._spendSprint(1.0 / 16.0)
        self.assertAlmostEqual(a.topSpeed, tired)

    def testOffItIsTheRatedTop(self):
        old = FS.SPRINT_FATIGUE
        FS.SPRINT_FATIGUE = False
        try:
            a = _runner()
            a.sprintReserve = 0.0
            self.assertAlmostEqual(a.topSpeed, a.ratedTop)
        finally:
            FS.SPRINT_FATIGUE = old


if __name__ == '__main__':
    unittest.main()
