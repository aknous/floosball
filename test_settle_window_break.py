"""A settle route that sits down in a window shallower than its break depth has broken (`field_state.SETTLE_ARRIVAL_BREAKS`).

⚠️ THE TAM/PIT FILM, Q2 0:00 (owner, 2026-11-02: *"the QB held the ball for a very long time, somehow the rush never applied
pressure"*). A tight end's stick settled a yard past the line, four yards short of its break; the passer timed the ball to
a break that never came and held it 30 seconds.

Run: .venv/bin/python test_settle_window_break.py
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _stick(window):
    r = FS.RunRoute(route='stick', stemY=-4.0)
    r.window = window
    return r


class SatDownIsBroken(unittest.TestCase):
    los = 25.0

    def test_inAShallowWindowHeHasBroken(self):
        r = _stick((self.los + 1.0, -5.8))
        r._aimRaw(self.los + 1.0, 0.0, self.los, 4.0, y=-5.8)
        self.assertEqual(r.brokeOn, 4.0)

    def test_onHisWayToItHeHasNot(self):
        r = _stick((self.los + 1.0, -5.8))
        r._aimRaw(self.los - 0.5, 3.0, self.los, 1.0, y=-3.0)
        self.assertIsNone(r.brokeOn)

    def test_offHeNeverBreaksShortOfHisDepth(self):
        keep = FS.SETTLE_ARRIVAL_BREAKS
        FS.SETTLE_ARRIVAL_BREAKS = False
        try:
            r = _stick((self.los + 1.0, -5.8))
            r._aimRaw(self.los + 1.0, 0.0, self.los, 4.0, y=-5.8)
            self.assertIsNone(r.brokeOn)
        finally:
            FS.SETTLE_ARRIVAL_BREAKS = keep


if __name__ == '__main__':
    unittest.main()
