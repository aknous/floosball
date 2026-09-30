"""A carrier who believes he is clear eases up, as far as his discipline lets him (owner, 2026-09-30: *"less
disciplined players slowing up early because they think they're home free and getting caught from behind"*)."""
import logging
import types
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _field(defenderAt):
    f = FS.FieldState(30.0).align()
    rb = f.get('rb')
    rb.x, rb.y, rb.vxs, rb.vys, rb.currentSpeed = 50.0, 0.0, 8.0, 0.0, 8.0
    f.ballCarrier = 'rb'
    for d in f.side(FS.DEFENSE):
        d.x, d.y = 10.0, 25.0                 # well behind the play
    s = f.get('s')
    s.x, s.y = defenderAt
    return f, rb


class HeEasesWhenHeThinksHeIsClear(unittest.TestCase):
    def testNobodyInFrontIsHomeFree(self):
        f, rb = _field((40.0, 3.0))           # a safety behind him, out of his picture
        self.assertTrue(FS.CarryTheBall()._homeFree(rb, f.pictureFor(rb)))

    def testAManWhoCanReachHisLineIsNot(self):
        f, rb = _field((62.0, 4.0))           # twelve yards on, four across: he gets there first
        self.assertFalse(FS.CarryTheBall()._homeFree(rb, f.pictureFor(rb)))

    def testAManLevelWithHimAnywhereIsNot(self):
        # Film Room 1122: a safety level and four yards across still has an angle downfield
        f, rb = _field((50.3, 4.0))
        self.assertFalse(FS.CarryTheBall()._homeFree(rb, f.pictureFor(rb)))
        f, rb = _field((51.0, 20.0))          # level at any width: he has not broken free of him
        self.assertFalse(FS.CarryTheBall()._homeFree(rb, f.pictureFor(rb)))

    def testBeingTackledIsNot(self):
        f, rb = _field((40.0, 3.0))
        f.get('lb').x, f.get('lb').y = 49.5, 0.3
        f.get('lb').wrapping = 'rb'
        self.assertFalse(FS.CarryTheBall()._homeFree(rb, f.pictureFor(rb)))

    def testStillBehindTheFrontIsNot(self):
        f, rb = _field((10.0, 25.0))
        rb.x = f.los + 1.0
        self.assertFalse(FS.CarryTheBall()._homeFree(rb, f.pictureFor(rb)))

    def testDisciplineDecidesHowMuchHeEases(self):
        job = FS.CarryTheBall()
        rb = FS.Actor(slot='rb', side=FS.OFFENSE, x=0.0, y=0.0, speed=90.0)
        rb.discipline = 60.0
        loose = job._easedSpeed(rb)
        rb.discipline = 100.0
        tight = job._easedSpeed(rb)
        self.assertAlmostEqual(loose, FS.CRITICAL_SPEED_SHARE * rb.ratedTop)
        self.assertAlmostEqual(tight, rb.ratedTop)


if __name__ == '__main__':
    unittest.main()
