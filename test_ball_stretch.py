"""A carrier going down reaches the ball out for the line (2026-10-01).

He lands a reach ahead of his feet (`_bringDown`); with the marker or the goal line just past that, he pushes the ball
out at arm's length (`stretchFor`), and the spot is where the ball is. Everybody does it for the goal line, and for
the marker on the last two downs; on an early down only a man whose flair outweighs his discipline risks the ball.
The ball held out is a one-handed ball, and the pile pulls it loose more easily (`fumbleHazard`).

Run: .venv/bin/python test_ball_stretch.py
"""
import logging
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
logging.disable(logging.CRITICAL)

import field_state as FS


def _field(down=1, ytg=10.0):
    f = FS.FieldState(30.0).align()
    f.down, f.firstDownX = down, f.los + ytg
    return f, f.get('rb')


class HeReachesForTheLine(unittest.TestCase):
    def testTheGoalLineAlways(self):
        f, rb = _field()
        rb.discipline, rb.creativity, rb.xFactor = 100.0, 60.0, 60.0      # the most careful man there is
        self.assertGreater(FS.stretchFor(f, rb, FS.GOAL_LINE - 0.4), 0.0)

    def testTheMarkerOnThirdDown(self):
        f, rb = _field(down=3, ytg=4.0)
        rb.discipline, rb.creativity, rb.xFactor = 100.0, 60.0, 60.0
        self.assertGreater(FS.stretchFor(f, rb, f.firstDownX - 0.4), 0.0)

    def testOnFirstDownItIsHisMakeup(self):
        f, rb = _field(down=1, ytg=10.0)
        rb.discipline, rb.creativity, rb.xFactor = 100.0, 60.0, 60.0
        self.assertEqual(FS.stretchFor(f, rb, f.firstDownX - 0.4), 0.0)  # the next snap can get the yard
        rb.discipline, rb.creativity, rb.xFactor = 60.0, 100.0, 100.0
        self.assertGreater(FS.stretchFor(f, rb, f.firstDownX - 0.4), 0.0)

    def testNotForALineOutOfReach(self):
        f, rb = _field(down=4, ytg=4.0)
        self.assertEqual(FS.stretchFor(f, rb, f.firstDownX - 1.5), 0.0)
        self.assertEqual(FS.stretchFor(f, rb, f.firstDownX + 0.5), 0.0)   # already there

    def testLongerArmsReachFurther(self):
        rb = FS.FieldState(30.0).align().get('rb')
        rb.reach = 60.0
        short = FS.stretchReach(rb)
        rb.reach = 100.0
        self.assertGreater(FS.stretchReach(rb), short)


class AndItCostsHimTheBall(unittest.TestCase):
    def testTheBallHeldOutIsLooser(self):
        f, rb = _field()
        d = f.get('lb')
        d.gripHold = FS.gripHold(d, rb, 0.8)
        rb.ballStretch = 0.0
        tucked = FS.fumbleHazard(rb, [d])
        rb.ballStretch = 0.75
        self.assertGreater(FS.fumbleHazard(rb, [d]), tucked)


if __name__ == '__main__':
    unittest.main()
