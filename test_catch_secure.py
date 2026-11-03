"""Securing the catch (`field_state.secureTheCatch`) and a man standing on his spot.

⚠️ THE BOS/DET FILM, Q2 11:00 (owner, 2026-11-02: *"the receiver caught the ball, spun around, starting going backwards
first before going downfield"*). A square out caught drifting back stood on the catch spot for the securing with his
speed still on him, then set off backwards with it.

Run: .venv/bin/python test_catch_secure.py
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _receiver(vx, vy):
    f = FS.FieldState(30.0).align()
    a = f.get('wr2')
    a.vxs, a.vys = vx, vy
    return f, a


class CaughtDriftingBack(unittest.TestCase):
    def test_heCarriesOnAcrossTheField(self):
        f, a = _receiver(-2.6, 2.8)
        FS.secureTheCatch(f, a)
        self.assertEqual(a.secureDir, (0.0, 1.0), 'across, toward the sideline the out was going to')

    def test_caughtGoingForwardHeKeepsHisLine(self):
        f, a = _receiver(3.0, 4.0)
        FS.secureTheCatch(f, a)
        self.assertAlmostEqual(a.secureDir[0], 0.6)
        self.assertAlmostEqual(a.secureDir[1], 0.8)

    def test_caughtStraightBackHeGathersOnTheSpot(self):
        f, a = _receiver(-3.0, 0.5)
        FS.secureTheCatch(f, a)
        self.assertIsNone(a.secureDir)


class StandingOnHisSpot(unittest.TestCase):
    def test_heHasNoSpeedLeftOnHim(self):
        f = FS.FieldState(30.0).align()
        a = f.get('wr2')
        a.vxs, a.vys = -2.6, 2.8
        a.moveToward((a.x, a.y))
        self.assertEqual((a.vxs, a.vys), (0.0, 0.0))



class CaughtSlowHeRunsHisLane(unittest.TestCase):
    """(owner, 2026-11-03, the ANC/STL film Q1 6:59 and Q2 11:59: the screen man stood, or drifted along the line.)"""

    def test_caughtStillHeRunsHisLane(self):
        f, a = _receiver(0.0, 0.0)
        FS.secureTheCatch(f, a)
        self.assertFalse(FS.securesOnHisLine(a))

    def test_caughtSlowGoingAcrossHeRunsHisLane(self):
        f, a = _receiver(0.3, 3.0)
        FS.secureTheCatch(f, a)
        self.assertFalse(FS.securesOnHisLine(a))

    def test_caughtAtSpeedHeKeepsHisLine(self):
        f, a = _receiver(1.0, 6.0)
        FS.secureTheCatch(f, a)
        self.assertTrue(FS.securesOnHisLine(a))


if __name__ == '__main__':
    unittest.main()
