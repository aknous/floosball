"""No move while he is still securing the catch (`field_state.CATCH_SECURE_NO_MOVES`).

⚠️ THE TAM/PIT FILM, Q1 5:36 (owner, 2026-11-02: *"the receiver uses a stiff arm immediately after catching the ball. not
sure this would even be possible as theyd still be gathering the catch at that point"*). The tape logged the catch and
the stiff arm in the same frame.

Run: .venv/bin/python test_no_move_while_securing.py
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


class _Rng:
    def random(self):
        return 0.99


def _contest(securing):
    f = FS.FieldState(30.0).align()
    wr = f.get('wr1')
    wr.x, wr.y, wr.vxs, wr.vys, wr.currentSpeed = 45.0, 0.0, 6.0, 0.0, 6.0
    f.ballCarrier = 'wr1'
    for a in f.side(FS.DEFENSE):
        a.x, a.y = 10.0, 25.0
    s = f.get('s')
    s.x, s.y, s.vxs, s.vys, s.currentSpeed = 45.6, 0.2, -3.0, 0.0, 3.0   # square in front, in reach
    if securing:
        FS.secureTheCatch(f, wr)
    tried = []
    real = FS.electMove
    FS.electMove = lambda *a, **k: tried.append(1) or ('stiff arm', 1.0)
    try:
        FS.contestCarrier(f, _Rng(), {'wr1': (44.6, 0.0), 's': (45.8, 0.2)}, carrierSlot='wr1', attempted=set())
    finally:
        FS.electMove = real
    return tried


class HandsOnTheBall(unittest.TestCase):
    def test_securingHeHasNoMove(self):
        self.assertEqual(_contest(True), [])

    def test_onceItIsTuckedHeDoes(self):
        self.assertEqual(_contest(False), [1])

    def test_offHeHadOne(self):
        keep = FS.CATCH_SECURE_NO_MOVES
        FS.CATCH_SECURE_NO_MOVES = False
        try:
            self.assertEqual(_contest(True), [1])
        finally:
            FS.CATCH_SECURE_NO_MOVES = keep


if __name__ == '__main__':
    unittest.main()
