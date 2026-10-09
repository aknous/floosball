"""Down by contact (owner, 2026-10-08, the Drill Room).

A linebacker held the back, lost him and went down; the back, off balance from fighting the hold, fell a step later,
got up and ran on. And a back who lost his feet while still held was carried on by the pile at running pace, on the
ground. The rule of the game: a carrier who goes to the ground after a defender has had his hands on him is down where
he lands (`DOWN_BY_CONTACT`); one who falls untouched gets up and keeps going."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


class _Rng:
    def __init__(self, v=0.999):
        self.v = v

    def random(self):
        return self.v                       # every grip holds, no knock-down roll lands


def _field():
    f = FS.FieldState(30.0).align()
    rb = f.get('rb')
    rb.x, rb.y = 40.0, 0.0
    rb.vxs, rb.vys, rb.currentSpeed = 6.0, 0.0, 6.0
    f.ballCarrier = 'rb'
    for a in f.side(FS.DEFENSE):
        a.x, a.y = 10.0, 25.0
    return f, rb, f.get('s')


def _wrap(rb, s):
    s.x, s.y = rb.x - 0.9, rb.y
    s.vxs, s.vys, s.currentSpeed = rb.vxs, rb.vys, rb.currentSpeed
    s.wrapping = 'rb'
    s.gripHold = s.gripDrive = FS.gripHold(s, rb, FS.tackleLeverage(s, rb))
    s.gripMass = s.mass * FS.gripShare(s, rb)
    s.gripOffset = (-0.9, 0.0)
    rb.heldV = (rb.vxs, rb.vys)


def _hold(f):
    before = {m.slot: m.pos for m in f.actors.values()}
    return FS.holdCarrier(f, _Rng(), 'rb', before, 0.05)


class DownByContact(unittest.TestCase):
    def testAWrapMarksHimTouched(self):
        f, rb, s = _field()
        _wrap(rb, s)
        _hold(f)
        self.assertEqual(rb.touchedBy, 's')

    def testFallingWhileHeldIsATackleWhereHeLands(self):
        f, rb, s = _field()
        _wrap(rb, s)
        rb.downFor = FS.FALL_SECONDS + FS.GET_UP_SECONDS    # his own feet went (`_settleBalance`)
        x0 = rb.x
        self.assertEqual(_hold(f), 's')
        self.assertEqual(rb.currentSpeed, 0.0)             # not carried on by the pile
        self.assertLess(rb.x - x0, 1.0)                    # the topple, not a slide

    def testFallingAfterBreakingFreeIsStillDown(self):
        f, rb, s = _field()
        rb.touchedBy = 's'                                  # held earlier, broke the grip
        rb.downFor = FS.FALL_SECONDS + FS.GET_UP_SECONDS
        self.assertEqual(_hold(f), 's')

    def testFallingUntouchedHeGetsUp(self):
        f, rb, s = _field()
        rb.downFor = FS.FALL_SECONDS + FS.GET_UP_SECONDS
        self.assertIsNone(_hold(f))

    def testAStiffArmIsContactAJukeIsNot(self):
        self.assertIn('stiff arm', FS.MOVES_THROUGH_CONTACT)
        self.assertIn('spin', FS.MOVES_THROUGH_CONTACT)
        self.assertNotIn('juke', FS.MOVES_THROUGH_CONTACT)

    def testOffItIsTheOldRule(self):
        was = FS.DOWN_BY_CONTACT
        FS.DOWN_BY_CONTACT = False
        try:
            f, rb, s = _field()
            rb.touchedBy = 's'
            rb.downFor = FS.FALL_SECONDS + FS.GET_UP_SECONDS
            self.assertIsNone(_hold(f))
        finally:
            FS.DOWN_BY_CONTACT = was


if __name__ == '__main__':
    unittest.main()
