"""A man held by a blocker at his side keeps driving at the ball (`field_state.RUN_DICE_KEEPS_GOING`); one taken square in
his path does not.

⚠️ THE SND/CLE FILM, Q1 2:38 (owner, 2026-11-03: *"they have a free lane to the runner, and then a blocker to the side of
the stops them immediately. the LB should at least still be able to move forward, if not slowed, towards the runner and
make a play"*).

Run: .venv/bin/python test_held_man_keeps_going.py
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _drift(blockerAt):
    f = FS.FieldState(30.0).align()
    f.ballCarrier = 'rb'
    rb, lb, ol = f.get('rb'), f.get('lb'), f.get('ol5')
    rb.x, rb.y, rb.vxs, rb.vys = 34.0, -7.0, 5.0, 0.0
    lb.x, lb.y, lb.vxs, lb.vys = 34.0, -3.0, 0.0, -7.5          # running at the back
    ol.x, ol.y = lb.x + blockerAt[0], lb.y + blockerAt[1]
    dx, dy = lb.x - ol.x, lb.y - ol.y
    n = (dx * dx + dy * dy) ** 0.5
    st = {'b': ['ol5'], 'ux': dx / n, 'uy': dy / n, 'cx': (lb.x + ol.x) / 2, 'cy': (lb.y + ol.y) / 2,
          'next': 99.0, 'from': f.clock, 'v': 0.0, 'shed': 0.0,
          'drag': 7.5 * lb.mass / (lb.mass + ol.mass) if FS.RUN_DICE_KEEPS_GOING else 0.0}
    f._runDice = {'lb': st}
    lb.engagedWith, ol.engagedWith = 'ol5', 'lb'
    y0 = st['cy']
    f._runDiceCarrier = lambda: rb
    f._diceRunMove(0.2)
    return y0 - st['cy']                                          # yards the pair went toward the back (-y)


class HeKeepsGoing(unittest.TestCase):
    def test_takenFromTheSideHeKeepsDrivingAtTheBall(self):
        self.assertGreater(_drift((-1.0, 0.0)), 0.3)

    def test_takenSquareInHisPathHeIsStopped(self):
        self.assertLess(_drift((0.0, -1.0)), 0.05)

    def test_offTheSideBlockStoppedHimToo(self):
        keep = FS.RUN_DICE_KEEPS_GOING
        FS.RUN_DICE_KEEPS_GOING = False
        try:
            self.assertLess(_drift((-1.0, 0.0)), 0.05)
        finally:
            FS.RUN_DICE_KEEPS_GOING = keep


if __name__ == '__main__':
    unittest.main()
