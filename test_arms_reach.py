"""Reach after the body was narrowed to its measured shoulders (2026-10-02).

The 0.15 that came out of `BODY_RADIUS` went into the arms, and the contact law scales arms by how hard a man presses
into the other -- so "body plus arms is unchanged" held only at full press. These pin that it holds at any press."""
import logging
import sys
import types
import unittest

sys.path.insert(0, '.')
logging.disable(logging.CRITICAL)

import field_state as FS


def _man(slot, x, y, aim=(0.0, 0.0)):
    m = types.SimpleNamespace(slot=slot, x=x, y=y, reach=80.0, aimx=aim[0], aimy=aim[1])
    return m


class ReachAtAnyPress(unittest.TestCase):
    def testTwoMenNotPressingReachAsTheOldBodiesDid(self):
        # the old body was 0.5 with 0.15 of arm in it: two men touching at 1.0 whatever they were doing
        a, b = _man('a', 0.0, 0.0), _man('b', 1.0, 0.0)
        self.assertAlmostEqual(FS.reachBetween(a, b, 1.0, 0.0, 0.0, 0.0), 2.0 * (FS.BODY_RADIUS + FS.ARM_REACH_ALWAYS))
        self.assertAlmostEqual(2.0 * (FS.BODY_RADIUS + FS.ARM_REACH_ALWAYS), 1.0)

    def testFullPressIsTheWholeArm(self):
        a, b = _man('a', 0.0, 0.0), _man('b', 1.0, 0.0)
        full = 2.0 * FS.BODY_RADIUS + 2.0 * FS.armsOf(80.0)
        self.assertAlmostEqual(FS.reachBetween(a, b, 1.0, 0.0, 1.0, 1.0), full)

    def testPressGrowsTheRestOfTheArm(self):
        lo = FS._armsPressing(_man('a', 0, 0), 0.0)
        mid = FS._armsPressing(_man('a', 0, 0), 0.5)
        hi = FS._armsPressing(_man('a', 0, 0), 1.0)
        self.assertAlmostEqual(lo, FS.ARM_REACH_ALWAYS)
        self.assertLess(lo, mid)
        self.assertLess(mid, hi)

    def testHandsInStillAddNothing(self):
        a, b = _man('a', 0.0, 0.0), _man('b', 1.0, 0.0)
        a.handsIn = b.handsIn = True
        self.assertAlmostEqual(FS.reachBetween(a, b, 1.0, 0.0, 0.0, 0.0), 2.0 * FS.BODY_RADIUS)


if __name__ == '__main__':
    unittest.main()
