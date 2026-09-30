"""A tackler beaten by a move is out of position, not out of the play (2026-09-30). A spin, hurdle or stiff arm
used to spend his one attempt for the encounter and leave him on the runner's hip with no second grab."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


class _Rng:
    def random(self):
        return 0.99


def _beaten(move):
    f = FS.FieldState(30.0).align()
    rb = f.get('rb')
    rb.x, rb.y, rb.vxs, rb.vys, rb.currentSpeed = 45.0, 0.0, 6.0, 0.0, 6.0
    f.ballCarrier = 'rb'
    for a in f.side(FS.DEFENSE):
        a.x, a.y = 10.0, 25.0
    s = f.get('s')
    s.x, s.y, s.vxs, s.vys, s.currentSpeed = 45.6, 0.2, -3.0, 0.0, 3.0   # square in front, in reach
    attempted = set()
    real = FS.electMove
    FS.electMove = lambda *a, **k: (move, 1.0)
    try:
        FS.contestCarrier(f, _Rng(), {'rb': (44.6, 0.0), 's': (45.8, 0.2)}, carrierSlot='rb', attempted=attempted)
    finally:
        FS.electMove = real
    return s, attempted


class ABeatenTacklerRegathers(unittest.TestCase):
    def testASpinCostsHimABeatNotTheEncounter(self):
        s, attempted = _beaten('spin')
        self.assertGreater(s.shedding, 0.0, 'he should be regathering')
        self.assertNotIn('s', attempted, 'and free to try again once he has')

    def testAJukeStillLeavesHimLunging(self):
        s, attempted = _beaten('juke')
        self.assertGreater(s.shedding, 0.0)

    def testWithoutTheRuleTheEncounterWasSpent(self):
        old = FS.MOVE_LEAVES_A_SECOND_TRY
        FS.MOVE_LEAVES_A_SECOND_TRY = False
        try:
            s, attempted = _beaten('spin')
        finally:
            FS.MOVE_LEAVES_A_SECOND_TRY = old
        self.assertIn('s', attempted)
        self.assertEqual(s.shedding, 0.0)


if __name__ == '__main__':
    unittest.main()
