"""The quick no in front of every reach question (`forecast.canReachBy`) is exact: it never answers differently from the
full calculation (`forecast.reachTime`), only sooner (2026-10-11, the replay scorecard's cost)."""
import math
import random
import unittest

import forecast as F


class CanReachByIsExact(unittest.TestCase):
    def testItAgreesWithTheFullCalculationEverywhere(self):
        rng = random.Random(7)
        for _ in range(20000):
            sp, h = rng.uniform(0.0, 9.0), rng.uniform(-math.pi, math.pi)
            face = rng.uniform(-math.pi, math.pi)
            m = F.Mover(x=0.0, y=0.0, vx=sp * math.cos(h), vy=sp * math.sin(h), top=rng.uniform(8.5, 11.0),
                        launch=rng.uniform(10.0, 16.0), grip=rng.uniform(6.5, 9.5), reaction=rng.uniform(0.0, 0.4),
                        fx=math.cos(face), fy=math.sin(face))
            px, py = rng.uniform(-15.0, 15.0), rng.uniform(-15.0, 15.0)
            within, t = rng.uniform(0.0, 1.5), rng.uniform(0.0, 3.0)
            self.assertEqual(F.canReachBy(m, px, py, within, t), F.reachTime(m, px, py, within) <= t)

    def testFarPointsAreAnsweredWithoutThePlans(self):
        m = F.Mover(x=0.0, y=0.0, vx=5.0, vy=0.0, top=10.0, launch=14.0, grip=8.0, reaction=0.3)
        calls = []
        was = F.reachTime
        F.reachTime = lambda *a, **k: calls.append(1) or was(*a, **k)
        try:
            self.assertFalse(F.canReachBy(m, 30.0, 0.0, 1.0, 1.0))   # 30 yd in a second: no
        finally:
            F.reachTime = was
        self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
