"""A pass rep is lost when the rusher's shoulder is past his blocker, on the way to the passer (2026-09-29).

With rush moves on, a won move was the only way off a pass block, so a rusher who worked round his
man on his feet stayed "engaged" with the blocker on his back: 72 of 76 pressures by an engaged
rusher had him between his blocker and the passer."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
from test_check_release import _passField


def _pair(dx, dy):
    """The left guard on the left 3-technique, the rusher put `dx` yards downfield of him and `dy`
    wider (the passer is at -x). No luck, so no move can win: only the geometry decides."""
    f = _passField(checkRelease=(), routes={'wr1': 'go', 'wr2': 'slant', 'te': 'dig'})
    f.step()
    f.rng = None
    g, d = f.get('ol2'), f.get('dl2')
    for m in f.actors.values():
        m.engagedWith = None
    g.x, g.y = f.los - 1.0, -2.2
    d.x, d.y = g.x + dx, g.y + dy
    g.engagedWith, d.engagedWith = d.slot, g.slot
    f._resolveEngagements(FS.STEP_SECONDS)
    return g, d


class ALostRepEndsTheBlock(unittest.TestCase):
    def testInFrontOfHimHeIsStillBlocked(self):
        g, d = _pair(0.9, -0.3)
        self.assertEqual(g.engagedWith, 'dl2')

    def testBetweenHimAndThePasserHeIsFree(self):
        g, d = _pair(-0.8, -0.4)
        self.assertIsNone(g.engagedWith, 'the rusher is past him and still counted as blocked')
        self.assertIsNone(d.engagedWith)

    def testOutsideAndLevelIsBeingRiddenNotPast(self):
        # level with him but OUTSIDE, away from the passer: the ride round the pocket still holds
        g, d = _pair(0.0, -1.0)
        self.assertEqual(g.engagedWith, 'dl2')

    def testWithoutTheRuleHeStaysOnHisBack(self):
        old = FS.PASS_SHOULDER_PAST
        FS.PASS_SHOULDER_PAST = False
        try:
            g, d = _pair(-0.8, -0.4)
        finally:
            FS.PASS_SHOULDER_PAST = old
        self.assertEqual(g.engagedWith, 'dl2')


if __name__ == '__main__':
    unittest.main()
