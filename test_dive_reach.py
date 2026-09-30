"""A dive is only as good as the part of the diver that gets there (owner, Film Room play 1003: *"I'm
curious how the DE makes the tackle ... they seem too far behind the ball carrier"*). Traced: the end
laid out from 2.2 yards behind a receiver running away at his own speed and tripped him on a coin
flip, because the dive was graded as his whole body at any reach.

NFL reference (`tools/nfl_reference/bdb_tackle.py`, BDB 2021 caught passes): a tackle from behind is
a man CATCHING the carrier -- 6.2 yd/s against 4.9 at his arrival, the carrier pulling away in only
8% of them."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


class _Rng:
    def __init__(self, v):
        self.v = v

    def random(self):
        return self.v


def _chase(extra):
    """The back running away upfield at 6, a safety behind him at 5 -- the gap is opening, so he
    lays out -- `extra` yards beyond his arms."""
    f = FS.FieldState(30.0).align()
    rb = f.get('rb')
    f.ballCarrier = 'rb'
    for a in f.side(FS.DEFENSE):
        a.x, a.y = 10.0, 25.0
    s = f.get('s')
    gap = FS.reachBetween(s, rb) + extra
    rb.x, rb.y, rb.vxs, rb.vys, rb.currentSpeed = 40.0, 0.0, 6.0, 0.0, 6.0
    s.x, s.y, s.vxs, s.vys, s.currentSpeed = 40.0 - gap, 0.0, 5.0, 0.0, 5.0
    before = {'rb': (39.625, 0.0), 's': (40.0 - gap - 0.3125, 0.0)}
    return f, rb, s, before


def _shareAt(extra):
    got = []
    real = FS.tripOdds
    FS.tripOdds = lambda t, c, lev, share=1.0: (got.append(share), real(t, c, lev, share))[1]
    try:
        f, rb, s, before = _chase(extra)
        FS.contestCarrier(f, _Rng(0.99), before, carrierSlot='rb')
    finally:
        FS.tripOdds = real
    return got


class OnlyWhatReachesHimHoldsHim(unittest.TestCase):
    def testFingertipsAreALongShot(self):
        f, rb, s, _ = _chase(0.9)
        lev = FS.tackleLeverage(s, rb)
        self.assertLess(FS.tripOdds(s, rb, lev, 0.1), 0.5 * FS.tripOdds(s, rb, lev, 1.0))
        self.assertEqual(FS.tripOdds(s, rb, lev, 0.0), 0.0)

    def testTheCloserHisHandsTheBetterTheTrip(self):
        f, rb, s, _ = _chase(0.5)
        lev = FS.tackleLeverage(s, rb)
        odds = [FS.tripOdds(s, rb, lev, share) for share in (0.2, 0.5, 0.8, 1.0)]
        self.assertEqual(odds, sorted(odds))

    def testTheDiveIsGradedOnItsStretch(self):
        far, close = _shareAt(0.9), _shareAt(0.2)
        self.assertEqual(len(far), 1, 'the fixture is a dive')
        self.assertEqual(len(close), 1)
        # graded on the closest the two came during the step, which was at its start: he is pulling away
        self.assertAlmostEqual(far[0], 0.1, delta=0.1)
        self.assertAlmostEqual(close[0], 0.8, delta=0.1)

    def testWithoutTheRuleHeDivesWithHisWholeBody(self):
        old = FS.DIVE_BY_REACH
        FS.DIVE_BY_REACH = False
        try:
            self.assertEqual(_shareAt(0.9), [1.0])
        finally:
            FS.DIVE_BY_REACH = old


if __name__ == '__main__':
    unittest.main()
