"""The breakdown caps how fast a defender CLOSES, not how fast he gets across (owner, 2026-10-09: start on the defender).

The tracking (`tools/nfl_reference/bdb_leverage.py`): a defender in front of a runner goes across with him -- p50 0.4
yd/s against a runner going across at 0-1, 2.2-2.8 at 3-4, 4.0-4.9 at 5+ -- while closing at 0.5-3 yd/s whatever the
runner does. Capped at square speed in TOTAL, the sim's defender could not go across with a runner angling away."""
import logging
import math
import os
import sys
import unittest

logging.disable(logging.CRITICAL)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools', 'viewer'))

import field_state as FS
import football_skills as SK
import drills as D


def _faceOff(runnerVy, gap=5.0):
    f = FS.FieldState(30.0).align()
    for s in [s for s in f.actors if s not in ('rb', 's')]:
        del f.actors[s]
    rb, d = f.get('rb'), f.get('s')
    rb.x, rb.y = 30.0, 0.0
    d.x, d.y = 30.0 + gap, 0.0
    D._launch(rb, 4.0, runnerVy)
    D._launch(d, -1.5, 0.0, face=(-1.0, 0.0))
    f.ballCarrier = 'rb'
    rb.push = d.push = FS.BALANCE_SAFE_SHARE
    t = SK.Tackle(goalX=110.0)
    d.objective = t
    return f, rb, d, t


class TheClosingCap(unittest.TestCase):
    def setUp(self):
        self.was = FS.BALANCE_ENABLED
        FS.BALANCE_ENABLED = True

    def tearDown(self):
        FS.BALANCE_ENABLED = self.was

    def testStraightAtHimHeClosesAtTheCap(self):
        f, rb, d, t = _faceOff(0.0)
        out = (rb.x, rb.y)
        t.closeCap = 3.0
        t._capClosing(d, out, rb)
        self.assertAlmostEqual(d.chosenSpeed, 3.0, places=6)

    def testAcrossHeRunsFaster(self):
        # a course 60 deg off the line to the runner closes at half its speed: he may run at twice the cap
        f, rb, d, t = _faceOff(0.0)
        h = math.radians(180.0 - 60.0)
        out = (d.x + 5.0 * math.cos(h), d.y + 5.0 * math.sin(h))
        t.closeCap = 2.0
        t._capClosing(d, out, rb)
        self.assertAlmostEqual(d.chosenSpeed, 4.0, places=4)

    def testStraightAcrossHeRunsFree(self):
        f, rb, d, t = _faceOff(0.0)
        out = (d.x, d.y + 5.0)
        t.closeCap = 2.0
        t._capClosing(d, out, rb)
        self.assertIsNone(d.chosenSpeed)

    def testReadyHeMirrorsTheRunnerAcross(self):
        # owner, 2026-10-09; the tracking: across speed follows the runner's. Ready (no side yet), his aim goes across
        # the way the runner is going, by the runner's lateral speed as he sees it
        f, rb, d, t = _faceOff(3.0, gap=7.0)
        pic = FS.Picture(f, d)
        car = pic.carrier()
        dist = math.hypot(car.x - d.x, car.y - d.y)
        reach = 2.0 * FS.BODY_RADIUS + FS.armsOf(getattr(d, 'reach', 80.0))
        tx, ty = t._readAndCommit(d, pic, car, dist, reach)
        self.assertIsNone(t.side)                            # still ready: too far out to commit
        self.assertGreater(ty - d.y, 1.0)                    # across with him, the way he is going
        self.assertIsNotNone(t.closeCap)


if __name__ == '__main__':
    unittest.main()
