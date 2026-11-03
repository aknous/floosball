"""The dice lanes read hands and bodies apart (`football_skills.DICE_LANE_HANDS`).

⚠️ OWNER, 2026-11-02: *"it feels like ball carriers routinely choose paths that run straight towards defenders"*. A lane
ended wherever a man could get an arm to it, so a lane straight at him and one slipping past him at arm's length scored
alike. His body on the lane is the tackle; only his hands is a chance (`value.HANDS_ODDS`), the lane going on past him.

Run: .venv/bin/python test_dice_lane_hands.py
"""
import logging
import types
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import football_skills as K

REACH = 2 * FS.BODY_RADIUS + FS.armsOf(80.0)


def _runner():
    return types.SimpleNamespace(x=0.0, y=0.0, vxs=6.0, vys=0.0, topSpeed=8.0)


def _lane(men):
    return K._diceLane(_runner(), 0, men, [], 110.0, FS.FIELD_HALF_WIDTH)


class HandsAreNotABody(unittest.TestCase):
    def test_aManStraightAheadEndsTheLaneAtHisBody(self):
        self.assertLess(_lane([(7.0, 0.0, 7.0, 0.25, REACH)]), 7.0)

    def test_aManTheRunnerGoesByLeavesMostOfTheLane(self):
        beside = _lane([(3.0, 1.5, 7.0, 0.6, REACH)])
        ahead = _lane([(7.0, 0.0, 7.0, 0.25, REACH)])
        self.assertGreater(beside, ahead + 8.0, 'an arm reaching from beside him is a chance, not the end of the lane')

    def test_theFurtherHeIsOffTheLaneTheMoreItIsWorth(self):
        worths = [_lane([(7.0, off, 7.0, 0.25, REACH)]) for off in (0.0, 1.0, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 7.0)]
        for a, b in zip(worths, worths[1:]):
            self.assertLessEqual(a, b + 1e-9, worths)

    def test_offItIsTheOldLane(self):
        keep = K.DICE_LANE_HANDS
        K.DICE_LANE_HANDS = False
        try:
            self.assertEqual(_lane([(3.0, 1.5, 7.0, 0.6, REACH)]), 2.0 + 0.0 + 4.0)
        finally:
            K.DICE_LANE_HANDS = keep


if __name__ == '__main__':
    unittest.main()
