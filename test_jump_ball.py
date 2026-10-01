"""Going up for the ball (2026-10-01).

Over his standing reach a man can go up (`jumpCeiling`): his vertical comes from his burst and he gets all of it only
if he times it (`leapOf`, `ballSkills`). Both men use the same ceiling, so a high ball between them goes to whoever
gets his hands highest and closest. With a defender on the ball, going up means taking the hit in the air, and it is
nerve that sends him (`receiverGoesUp`).

Run: .venv/bin/python test_jump_ball.py
"""
import logging
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
logging.disable(logging.CRITICAL)

import field_state as FS


def _man(agility=80.0, power=80.0, ballSkills=80.0, reach=80.0, poise=80.0):
    a = FS.FieldState(30.0).align().get('wr1')
    a.agility, a.power, a.ballSkills, a.reach, a.poise = agility, power, ballSkills, reach, poise
    return a


class TheLeap(unittest.TestCase):
    def testItAddsToHisStandingReach(self):
        a = _man()
        self.assertGreater(FS.jumpCeiling(a), FS.reachCeiling(a))

    def testBurstBuysHeight(self):
        self.assertGreater(FS.leapOf(_man(agility=100.0, power=100.0)), FS.leapOf(_man(agility=60.0, power=60.0)))

    def testTimingBuysHeight(self):
        self.assertGreater(FS.leapOf(_man(ballSkills=100.0)), FS.leapOf(_man(ballSkills=60.0)))

    def testItIsAStretchPastWhatHisJumpReaches(self):
        a = _man()
        z = FS.reachCeiling(a) + 0.5 * FS.leapOf(a)
        self.assertEqual(FS.catchStretch(a, z, 0.0, jump=True), 0.0)       # he gets up there
        self.assertGreater(FS.catchStretch(a, z, 0.0, jump=False), 0.0)    # standing, he cannot
        self.assertGreater(FS.catchStretch(a, FS.jumpCeiling(a) + 0.4, 0.0), 0.0)


class TheContestAtTheTop(unittest.TestCase):
    def testTheBetterLeaperHasTheEasierBall(self):
        hops, flat = _man(agility=100.0, power=100.0, ballSkills=100.0), _man(agility=60.0, power=60.0, ballSkills=60.0)
        z = FS.reachCeiling(hops) + 0.9
        self.assertLess(FS.catchStretch(hops, z, 0.5), FS.catchStretch(flat, z, 0.5))


class Nerve(unittest.TestCase):
    def testWithNobodyThereEverybodyGoesUp(self):
        self.assertTrue(FS.receiverGoesUp(_man(poise=60.0), False))

    def testWithAHitComingItTakesNerve(self):
        self.assertFalse(FS.receiverGoesUp(_man(poise=62.0), True))
        self.assertTrue(FS.receiverGoesUp(_man(poise=90.0), True))


if __name__ == '__main__':
    unittest.main()
