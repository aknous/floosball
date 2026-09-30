"""A held runner's legs obey the same launch law as a free one (2026-09-30, broken safety wraps).

The pile gave the carrier his full standing drive at any speed, braked a dragged tackler only at his launch
strength, and let the carrier tear out of a grip at full strength while in stride -- so a back at speed carried a
safety as though standing still and broke his grip early. `_footing`, which blocks already use, now applies to all
three (`PILE_CARRIER_FOOTING`, `PILE_TACKLER_FOOTING`, `PILE_FIGHT_FOOTING`)."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _wrapped(speed):
    """The back on the 40 going upfield at `speed`, a safety wrapped on his back."""
    f = FS.FieldState(30.0).align()
    rb = f.get('rb')
    rb.x, rb.y = 40.0, 0.0
    rb.vxs, rb.vys, rb.currentSpeed = speed, 0.0, speed
    rb.heldV = (speed, 0.0)
    f.ballCarrier = 'rb'
    for a in f.side(FS.DEFENSE):
        a.x, a.y = 10.0, 25.0
    s = f.get('s')
    s.x, s.y = 39.1, 0.0
    s.vxs, s.vys, s.currentSpeed = speed, 0.0, speed
    lev = FS.tackleLeverage(s, rb)
    s.wrapping = 'rb'
    s.gripHold = FS.gripHold(s, rb, lev)
    s.gripDrive = FS.gripHold(s, rb, lev)
    s.gripMass = s.mass * FS.gripShare(s, rb)
    s.gripOffset = (-0.9, 0.0)
    return f, rb, s


def _speedAfter(speed, flags):
    old = {k: getattr(FS, k) for k in flags}
    for k, v in flags.items():
        setattr(FS, k, v)
    try:
        f, rb, s = _wrapped(speed)
        before = {'rb': rb.pos, 's': s.pos}
        rb.x += speed * 0.05
        FS._drivePile(f, None, rb, [s], before, 0.05)
        return rb.currentSpeed
    finally:
        for k, v in old.items():
            setattr(FS, k, v)


class APileSlowsAManInStride(unittest.TestCase):
    OFF = {'PILE_CARRIER_FOOTING': False, 'PILE_TACKLER_FOOTING': False}
    ON = {'PILE_CARRIER_FOOTING': True, 'PILE_TACKLER_FOOTING': True}

    def testAtSpeedTheWeightOnHimCostsSpeed(self):
        f, rb, s = _wrapped(1.0)
        v = 0.85 * rb.topSpeed
        self.assertLess(_speedAfter(v, self.ON), _speedAfter(v, self.OFF))

    def testTheOldPileLetHimCarryASafetyAtFullSpeed(self):
        f, rb, s = _wrapped(1.0)
        v = 0.85 * rb.topSpeed
        lostOff = v - _speedAfter(v, self.OFF)
        lostOn = v - _speedAfter(v, self.ON)
        self.assertGreater(lostOn, lostOff * 1.5)


class HeTearsFreeWhenSlowedNotInStride(unittest.TestCase):
    def _rate(self, speed, on):
        old = FS.PILE_FIGHT_FOOTING
        FS.PILE_FIGHT_FOOTING = on
        try:
            f, rb, s = _wrapped(speed)
            return FS.gripBreakRate(rb, s, [s])
        finally:
            FS.PILE_FIGHT_FOOTING = old

    def testInStrideHisLegsAreSpent(self):
        f, rb, s = _wrapped(1.0)
        fast = 0.85 * rb.topSpeed
        self.assertLess(self._rate(fast, True), 0.3 * self._rate(fast, False))

    def testPlantedHeFightsAtFullStrength(self):
        self.assertAlmostEqual(self._rate(0.0, True), self._rate(0.0, False))

    def testTheSlowerHeIsTheHarderHeTears(self):
        f, rb, s = _wrapped(1.0)
        self.assertGreater(self._rate(0.3 * rb.topSpeed, True), self._rate(0.8 * rb.topSpeed, True))


if __name__ == '__main__':
    unittest.main()
