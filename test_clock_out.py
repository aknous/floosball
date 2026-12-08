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



class HeMovesTheChainsBeforeHeGoesOut(unittest.TestCase):
    def _field(self, marker, defenderAt=None):
        f = FS.FieldState(30.0).align()
        for d in f.side(FS.DEFENSE):
            d.x, d.y, d.vxs, d.vys, d.engagedWith = 90.0, -20.0, 0.0, 0.0, None
        rb = f.get('rb')
        rb.x, rb.y, rb.vxs, rb.vys, rb.currentSpeed = 38.0, 0.0, 7.0, 0.0, 7.0
        f.ballCarrier = 'rb'
        f.firstDownX = marker
        if defenderAt is not None:
            d = f.get('lb')
            d.x, d.y = defenderAt
        return f, rb

    def testShortOfAReachableMarkerHeGoesToIt(self):
        f, rb = self._field(40.0)
        got = FS.sticksFirst(f, rb)
        self.assertIsNotNone(got)
        self.assertGreater(got[0], 40.0)

    def testPastTheMarkerNothingChanges(self):
        f, rb = self._field(36.0)
        self.assertIsNone(FS.sticksFirst(f, rb))

    def testAManInTheWayMeansHeTakesWhatHeHas(self):
        f, rb = self._field(40.0, defenderAt=(39.5, 0.0))
        self.assertIsNone(FS.sticksFirst(f, rb))


class BehindHisLineHeDoesNotStepOutForTheClock(unittest.TestCase):
    """Game 140, Q4 1:10 (owner, 2026-12-07): a quarterback who tucked it eight yards deep ran flat to the sideline and
    stepped out nine yards behind the line, the nearest man seven yards off. Out of bounds for the clock is past the line
    only (`CLOCK_OUT_PAST_THE_LINE`); a man closing with the inside of him still puts him out."""

    def _field(self, at, rusherAt=None):
        f = FS.FieldState(30.0).align()
        f.clockOut = True
        qb = f.get('qb')
        qb.x, qb.y = at
        qb.vxs, qb.vys, qb.currentSpeed = 0.5, 7.0, 7.0
        f.ballCarrier = 'qb'
        lo, hi = FS.sidelines(f)
        for d in f.side(FS.DEFENSE):
            d.x, d.y = (rusherAt if (rusherAt and d.slot == 'de') else (d.x + 25.0, d.y))
        return f, qb, hi

    def testDeepBehindTheLineHeStaysIn(self):
        f, qb, hi = self._field((21.0, 0.0))
        qb.y = hi - 1.5
        self.assertIsNone(FS.stepOutOfBounds(f, qb))

    def testPastTheLineHeTakesTheBoundary(self):
        f, qb, hi = self._field((36.0, 0.0))
        qb.y = hi - 1.5
        self.assertIsNotNone(FS.stepOutOfBounds(f, qb))



class OnTheLastDownShortOfTheMarkerHeFightsForIt(unittest.TestCase):
    """Game 147's last snap (owner, 2026-12-07): 4th and 19, the receiver stepped out ten yards short. On the series' last
    snap, short of the marker, a carrier does not step out, angle out for the clock or slide (`mustReachMarker`)."""

    def _field(self, at, finalDown, marker):
        f = FS.FieldState(30.0).align()
        f.clockOut, f.finalDown, f.firstDownX = True, finalDown, marker
        rb = f.get('rb')
        rb.x, rb.y = at
        rb.vxs, rb.vys, rb.currentSpeed = 7.0, 2.0, 7.0
        f.ballCarrier = 'rb'
        lo, hi = FS.sidelines(f)
        rb.y = hi - 1.5
        for d in f.side(FS.DEFENSE):
            d.x, d.y = d.x + 25.0, d.y
        return f, rb

    def testShortOfItOnTheLastDownHeStaysIn(self):
        f, rb = self._field((39.0, 0.0), True, 49.0)
        self.assertIsNone(FS.stepOutOfBounds(f, rb))
        self.assertIsNone(FS.clockOutAim(f, rb))

    def testOnAnEarlierDownHeTakesTheBoundary(self):
        f, rb = self._field((39.0, 0.0), False, 49.0)
        self.assertIsNotNone(FS.stepOutOfBounds(f, rb))

    def testPastTheMarkerOnTheLastDownHeMayGoOut(self):
        f, rb = self._field((51.0, 0.0), True, 49.0)
        self.assertIsNotNone(FS.stepOutOfBounds(f, rb))


if __name__ == '__main__':
    unittest.main()
