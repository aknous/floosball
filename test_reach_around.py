"""The ball coming to a blocked man frees him only around his blocker (`field_state.RUN_DICE_REACH_AROUND`).

⚠️ OWNER, 2026-11-02/03 (receiver screens: *"the corner comes off the block to make the tackle"*; then *"it was more
realistic. can we try getting that under control?"*). A carrier inside `RUN_DICE_REACH_YARDS` made a rep near-certain to
win wherever he was, so a man walled off from the ball came off through his blocker's body.

Run: .venv/bin/python test_reach_around.py
"""
import types
import unittest

import field_state as FS


def _pair():
    # blocker at x=10, defender a yard upfield of him: `ux, uy` points from the blocker to the defender
    st = {'ux': 1.0, 'uy': 0.0}
    d = types.SimpleNamespace(x=11.0, y=0.0)
    return st, d


class AroundTheBlocker(unittest.TestCase):
    def test_straightBehindHisBlockerHeIsWalledOff(self):
        st, d = _pair()
        self.assertAlmostEqual(FS._blockerInTheWay(st, d, types.SimpleNamespace(x=7.0, y=0.0)), 1.0)

    def test_levelWithThePairHeIsNot(self):
        st, d = _pair()
        self.assertAlmostEqual(FS._blockerInTheWay(st, d, types.SimpleNamespace(x=11.0, y=3.0)), 0.0)

    def test_pastHimOnHisSideHeIsNot(self):
        st, d = _pair()
        self.assertEqual(FS._blockerInTheWay(st, d, types.SimpleNamespace(x=13.0, y=1.0)), 0.0)

    def test_comingAtTheBlockFromAnAngleItIsPartly(self):
        st, d = _pair()
        w = FS._blockerInTheWay(st, d, types.SimpleNamespace(x=8.0, y=3.0))
        self.assertGreater(w, 0.5)
        self.assertLess(w, 1.0)

    def test_theRuleIsOnAndTheDiceAreRefitForIt(self):
        self.assertTrue(FS.RUN_DICE_REACH_AROUND)
        if not FS._BASE_LEAGUE:
            self.assertEqual(FS.RUN_DICE_SHED, 0.32)
        self.assertEqual(FS.RUN_DICE_REACH, 9.0)


if __name__ == '__main__':
    unittest.main()
