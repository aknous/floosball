"""When the game wants the clock stopped, the field knows it (2026-09-27, light games): a sideline
call reads the outside breaks first, a carrier who can reach the boundary takes it, and the carry
says whether it went out."""
import logging
import types
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import initiative as I


class TheSituationCarriesTheClock(unittest.TestCase):
    def testStampedOntoTheField(self):
        f = FS.FieldState(30.0).align()
        I._stampSituation(f, {'down': 2, 'ytg': 7, 'clockOut': True})
        self.assertTrue(f.clockOut)
        I._stampSituation(f, {'down': 2, 'ytg': 7})
        self.assertFalse(f.clockOut)


class ASidelineCallReadsTheOutsideBreaksFirst(unittest.TestCase):
    def _state(self):
        recs = [{'slot': 'wr1', 'route': 'dig'}, {'slot': 'te', 'route': 'seam'},
                {'slot': 'wr2', 'route': 'corner'}, {'slot': 'rb', 'route': 'flat'}]
        return types.SimpleNamespace(receivers=recs)

    def testTheAuthoredOrderWithoutTheCall(self):
        chain = I._progression(self._state(), {'order': ('wr1', 'te', 'wr2', 'rb')})
        self.assertEqual([r['slot'] for r in chain], ['wr1', 'te', 'wr2', 'rb'])

    def testOutsideBreaksFirstEachInItsOrder(self):
        chain = I._progression(self._state(), {'order': ('wr1', 'te', 'wr2', 'rb'),
                                               'situation': {'sideline': True}})
        self.assertEqual([r['slot'] for r in chain], ['wr2', 'rb', 'wr1', 'te'])


class ACarrierTakesTheBoundaryOnlyWhenItMatters(unittest.TestCase):
    def _field(self, clockOut, carrierAt):
        f = FS.FieldState(30.0).align()
        f.clockOut = clockOut
        rb = f.get('rb')
        rb.x, rb.y = carrierAt
        rb.vxs, rb.vys, rb.currentSpeed = 7.0, 0.0, 7.0
        f.ballCarrier = 'rb'
        return f, rb

    def testNoClockIntentNoTurn(self):
        f, rb = self._field(False, (45.0, 18.0))
        self.assertIsNone(FS.clockOutAim(f, rb))

    def testBehindTheLineHeIsStillRunningThePlay(self):
        f, rb = self._field(True, (29.0, 0.0))
        self.assertIsNone(FS.clockOutAim(f, rb))

    def testCommittedHeKeepsGoingForTheBoundary(self):
        f, rb = self._field(True, (45.0, 18.0))
        aim = FS.clockOutAim(f, rb, committed=True)
        self.assertIsNotNone(aim)
        lo, hi = FS.sidelines(f)
        self.assertGreater(aim[1], hi)          # beyond the near sideline
        self.assertGreater(aim[0], rb.x)        # and still going forward


if __name__ == '__main__':
    unittest.main()
