"""Out of bounds exists: a man can get there, and the sideline is a decision.

Owner, 2026-09-24: *"one thing that isnt really modeled is going out of bounds"*, *"theres also
defenders forcing receivers out of bounds"*.
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


class TheSideline(unittest.TestCase):
    def testTheLineItselfIsOut(self):
        self.assertFalse(FS.inBounds((50.0, FS.FIELD_HALF_WIDTH)))
        self.assertTrue(FS.inBounds((50.0, FS.FIELD_HALF_WIDTH - 0.1)))

    def testAManCanRunOutOfBounds(self):
        f = FS.FieldState(30.0).align()
        for _ in range(12):
            f.advance(targets={'wr1': (40.0, -60.0)})
        self.assertFalse(FS.inBounds(f.get('wr1').pos), 'nobody could ever get out of bounds')

    def _pinned(self, power):
        f = FS.FieldState(30.0).align()
        c, d = f.get('wr1'), f.get('cb1')
        f.actors = {'wr1': c, 'cb1': d}
        f.ballCarrier = 'wr1'
        c.x, c.y, c.power = 50.0, -(FS.FIELD_HALF_WIDTH - 1.0), power
        d.x, d.y = 51.0, c.y + 2.0                 # inside him, closing
        return FS.stepOutOfBounds(f, c)

    def testCorneredByAnInsideDefenderHeGetsOut(self):
        out = self._pinned(power=60.0)
        self.assertIsNotNone(out, 'pinned with the inside taken, a light man takes the sideline')
        self.assertLess(out[1], -FS.FIELD_HALF_WIDTH)

    def testAPowerfulManLowersHisShoulder(self):
        self.assertIsNone(self._pinned(power=100.0),
                          'a man whose legs beat the tackle coming does not step out')

    def testWithRoomHeKeepsRunning(self):
        f = FS.FieldState(30.0).align()
        c = f.get('wr1')
        c.y = 0.0
        self.assertIsNone(FS.stepOutOfBounds(f, c))


if __name__ == '__main__':
    unittest.main()
