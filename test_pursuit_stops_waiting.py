"""A pursuer on the carrier's heels does not wait forever for a gap that is not closing (`PURSUIT_STOPS_WAITING`), and a
missed tackler who stays in reach gets another go (`ENCOUNTER_RETRY`).

⚠️ THE PHI/STL FILM, Q1 5:49 (owner, 2026-11-02): *"theres a defender literaly right on top of the recevier and they dont
try for a tackle, and then on the pursuit the defender is right on the heels of the receiver and never attempts a dive"*.

Run: .venv/bin/python test_pursuit_stops_waiting.py
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _pair(gap, chaserSpeed, carrierSpeed=9.0):
    f = FS.FieldState(30.0).align()
    rb, cb = f.get('wr1'), f.get('cb1')
    rb.x, rb.y, rb.vxs, rb.vys = 60.0, -14.6, carrierSpeed, 0.0
    cb.x, cb.y, cb.vxs, cb.vys = 60.0 - gap, -14.6, chaserSpeed, 0.0
    return cb, rb


class TheGapHasToCloseInTime(unittest.TestCase):
    def test_runningHimDownHeWaitsForHisBody(self):
        cb, rb = _pair(1.5, 10.0)
        self.assertTrue(FS.closesWithin(cb, rb, FS.BODY_ON_YARDS))

    def test_onHisHeelsAndNotGainingHeGoesNow(self):
        cb, rb = _pair(1.5, 9.1)          # 0.1 yd/s faster: 6 s to his body, past the horizon
        self.assertFalse(FS.closesWithin(cb, rb, FS.BODY_ON_YARDS))

    def test_fallingBehindHeGoesNow(self):
        cb, rb = _pair(1.5, 8.5)
        self.assertFalse(FS.closesWithin(cb, rb, FS.BODY_ON_YARDS))

    def test_theRetryIsOn(self):
        self.assertTrue(FS.ENCOUNTER_RETRY)


if __name__ == '__main__':
    unittest.main()
