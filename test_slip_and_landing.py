"""A rusher who wins his rep slips past at his own pace (`field_state.DICE_SLIP_AT_HIS_PACE`), and a man who goes up for the
ball gives up his stride when he lands, not at the top (`JUMP_LANDS_LATER`).

⚠️ OWNER, 2026-11-03, the COL/SLC film: Q2 2:23 *"odd rubber banding type movement from a rusher, kind of slingshots past
the offensive line block"*; Q3 3:43 *"they stop moving forward through the air and drop straight down to keep running"*.

Run: .venv/bin/python test_slip_and_landing.py
"""
import logging
import math
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


class TheSlip(unittest.TestCase):
    """(Switched off by the owner, 2026-11-03; tested with it switched on.)"""

    def setUp(self):
        self._keep = (FS.DICE_SLIP_AT_HIS_PACE, FS.DICE_SLIP_ENDS_ON_A_BLOCK)
        FS.DICE_SLIP_AT_HIS_PACE = FS.DICE_SLIP_ENDS_ON_A_BLOCK = True

    def tearDown(self):
        FS.DICE_SLIP_AT_HIS_PACE, FS.DICE_SLIP_ENDS_ON_A_BLOCK = self._keep

    def _slip(self):
        f = FS.FieldState(30.0).align()
        r = f.get('dl2')
        r.vxs = r.vys = 0.0
        r.currentSpeed = 2.0
        r.diceBody = True
        f._slips = {'dl2': {'to': (r.x - 3.0, r.y), 'from': f.clock, 'u': (1.0, 0.0), 'v0': 2.0}}
        return f, r

    def test_heComesOffAtHisOwnPace(self):
        f, r = self._slip()
        x0 = r.x
        f._slipMove(FS.STEP_SECONDS)
        self.assertLess(x0 - r.x, 4.0 * FS.STEP_SECONDS, 'not the old 18 yd/s')
        self.assertLessEqual(math.hypot(r.vxs, r.vys), r.topSpeed + 1e-6)

    def test_aManWhoTakesHoldOfHimEndsTheSlip(self):
        f, r = self._slip()
        r.engagedWith = 'rb'
        f._slipMove(FS.STEP_SECONDS)
        self.assertNotIn('dl2', f._slips)
        self.assertFalse(r.diceBody)


class TheLanding(unittest.TestCase):
    def test_heKeepsHisStrideUntilHisFeetComeDown(self):
        f = FS.FieldState(30.0).align()
        a = f.get('wr1')
        a.vxs, a.vys = 8.0, 0.0
        a.currentSpeed = 8.0
        a.jumpLandsAt = f.clock + 0.3
        f._jumpLandings()
        self.assertAlmostEqual(a.currentSpeed, 8.0)
        f.clock += 0.31
        f._jumpLandings()
        self.assertAlmostEqual(a.currentSpeed, 8.0 * FS.JUMP_KEEPS_SPEED, places=3)
        self.assertIsNone(a.jumpLandsAt)


if __name__ == '__main__':
    unittest.main()
