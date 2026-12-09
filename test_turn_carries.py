"""A carrier's turn carries him; it does not stop him (`field_state.GROUND_TURN_CARRIES_HIM`).

Owner, 2026-11-19, Q1 5:24 of game 62: *"the receiver just gives up and runs out of bounds instead of attacking the corner
and taking on the defender"*. The open-field read charged a cut as dead time against a horizon of about a second, so a back
running 9 yd/s across the field scored every way upfield at nothing and held his line to the sideline, out at the line of
scrimmage. Here the turn's own motion counts as ground, and a turn that runs him out of bounds stops there.
"""
import logging
import math
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _acrossTheField():
    """A turned-up sweep, as on the reported play: going wide fast, a free safety upfield and outside, pursuit inside."""
    f = FS.FieldState(35.0).align()
    f.assignRunObjectives(gap='D-right')
    rb = f.get('rb')
    rb.x, rb.y = f.los - 1.0, 18.0               # a yard behind the line, eight from the sideline
    rb.vx, rb.vy = 0.5, 9.0                      # going nearly straight across, fast
    rb.vxs, rb.vys = 0.5, 9.0
    f.giveBall('rb')
    for d in f.side(FS.DEFENSE):                 # everyone out of the way ...
        d.x, d.y, d.engagedWith = f.los - 25.0, -20.0, None
    s2, lb, cb2 = f.get('s2'), f.get('lb'), f.get('cb2')
    s2.x, s2.y = rb.x + 7.0, rb.y + 8.0          # ... but the safety upfield and outside him
    lb.x, lb.y = rb.x + 7.0, rb.y - 2.0          # and pursuit upfield and inside
    cb2.x, cb2.y = rb.x + 4.0, rb.y - 3.0
    return f, rb


class TheTurnCarriesHim(unittest.TestCase):
    def setUp(self):
        self.was = FS.GROUND_TURN_CARRIES_HIM

    def tearDown(self):
        FS.GROUND_TURN_CARRIES_HIM = self.was

    def testUpfieldIsWorthGroundToAManRunningAcross(self):
        # nobody near: the old read scored straight upfield at nothing once the turn outlasted his horizon
        vc, v0, horizon = 9.0, (0.0, 9.0), 1.0
        lo, hi = -26.67, 26.67

        class Him:
            vxs, vys, agility = v0[0], v0[1], 80.0
        delay = FS._turnDelay(Him, vc, 1.0, 0.0)
        self.assertGreater(delay, horizon, 'the case needs a turn longer than his horizon')
        FS.GROUND_TURN_CARRIES_HIM = False
        old = FS._groundAlong([], vc, 0.0, 0.0, 1.0, 0.0, horizon, lo, hi, delay, v0)
        FS.GROUND_TURN_CARRIES_HIM = True
        new = FS._groundAlong([], vc, 0.0, 0.0, 1.0, 0.0, horizon, lo, hi, delay, v0)
        self.assertEqual(0.0, old)
        self.assertGreater(new, 1.0, f'turning upfield made him {new:.2f} yd')

    def testATurnThatRunsHimOutStopsThere(self):
        # a yard and a half from the sideline at 9 yd/s across: the turn takes him out before it is done
        vc, v0, horizon = 9.0, (0.0, 9.0), 1.0
        lo, hi = -26.67, 26.67

        class Him:
            vxs, vys, agility = v0[0], v0[1], 80.0
        delay = FS._turnDelay(Him, vc, 1.0, 0.0)
        g = FS._groundAlong([], vc, 0.0, hi - 1.5, 1.0, 0.0, horizon, lo, hi, delay, v0)
        self.assertLess(g, 1.0, f'he made {g:.2f} yd upfield on a turn that ran him out of bounds')

    def testHeTurnsUpRatherThanRunningOut(self):
        f, rb = _acrossTheField()
        lo, hi = FS.sidelines(f)
        horizon = 1.07                           # the reported back's (vision 77.6)
        FS.GROUND_TURN_CARRIES_HIM = True
        ux, uy = FS._steerForGround(f, rb, horizon, lo, hi, prefer=None)
        angle = math.degrees(math.atan2(uy, ux))
        # ⚠️ 50, NOT 35 (2026-12-09, `GROUND_TACKLER_REACTS`): the safety here stands still, so his reaction holds him a beat
        # and the read takes the runner 45 degrees upfield toward the room it buys. The old fault was 68.
        self.assertLess(angle, 50.0, f'he ran {angle:.0f} degrees off upfield -- at the sideline')
        FS.GROUND_TURN_CARRIES_HIM = False       # the old read sent him at the sideline here (68 degrees)
        reacts, FS.GROUND_TACKLER_REACTS = FS.GROUND_TACKLER_REACTS, False   # (the old read had no reaction either)
        try:
            ux, uy = FS._steerForGround(f, rb, horizon, lo, hi, prefer=None)
        finally:
            FS.GROUND_TACKLER_REACTS = reacts
        self.assertGreater(math.degrees(math.atan2(uy, ux)), 60.0, 'the case no longer shows the old fault')


if __name__ == '__main__':
    unittest.main()
