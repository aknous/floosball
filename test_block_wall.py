"""A block is one solid thing, and a sweep's lead back blocks on the side the play is going (2026-09-30).

Film Room 1410: the runner ran between a blocker and the man he had hold of (`BLOCKS_ARE_WALLS`). Film Room 1029: the
H-back wandered after the backside linebacker, then led for the sideline after the runner had turned up."""
import logging
import types
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _pair():
    f = FS.FieldState(30.0).align()
    for a in f.actors.values():
        a.x, a.y, a.vxs, a.vys = 5.0, 25.0, 0.0, 0.0
        a.engagedWith = None
    ol, dl, rb = f.get('ol1'), f.get('dl1'), f.get('rb')
    ol.x, ol.y = 29.2, -2.0
    dl.x, dl.y = 30.8, -2.0                      # 1.6 yards apart, arms locked across the gap
    ol.engagedWith, dl.engagedWith = 'dl1', 'ol1'
    return f, ol, dl, rb


class NobodyGoesBetweenThem(unittest.TestCase):
    def testHeCannotRunThroughTheGap(self):
        f, ol, dl, rb = _pair()
        rb.x, rb.y = 30.0, -1.7                  # level with the gap, running straight at it
        rb.vxs, rb.vys = 0.0, -6.0
        f._resolveBlockWalls(list(f.actors.values()))
        self.assertAlmostEqual(rb.vys, 0.0)

    def testHeSlidesAlongIt(self):
        f, ol, dl, rb = _pair()
        rb.x, rb.y = 30.0, -1.7
        rb.vxs, rb.vys = 4.0, -6.0
        f._resolveBlockWalls(list(f.actors.values()))
        self.assertAlmostEqual(rb.vxs, 4.0)       # the part of his run along the block is his
        self.assertAlmostEqual(rb.vys, 0.0)

    def testPastTheEndOfTheBlockHeIsFree(self):
        f, ol, dl, rb = _pair()
        rb.x, rb.y = 32.5, -1.7                  # beyond the defender: only a body, not the block
        rb.vxs, rb.vys = 0.0, -6.0
        f._resolveBlockWalls(list(f.actors.values()))
        self.assertAlmostEqual(rb.vys, -6.0)

    def testMovingAwayFromItIsHisOwnBusiness(self):
        f, ol, dl, rb = _pair()
        rb.x, rb.y = 30.0, -1.7
        rb.vxs, rb.vys = 0.0, 6.0
        f._resolveBlockWalls(list(f.actors.values()))
        self.assertAlmostEqual(rb.vys, 6.0)

    def testWithoutTheRuleTheGapIsAir(self):
        old = FS.BLOCKS_ARE_WALLS
        FS.BLOCKS_ARE_WALLS = False
        try:
            f, ol, dl, rb = _pair()
            rb.x, rb.y, rb.vxs, rb.vys = 30.0, -1.7, 0.0, -6.0
            f._resolveBodies(list(f.actors.values()), 'rb')
            self.assertAlmostEqual(rb.vys, -6.0)
        finally:
            FS.BLOCKS_ARE_WALLS = old


class TheSweepLeadReadsThePlay(unittest.TestCase):
    def _field(self):
        real = FS.frontShiftRead
        FS.frontShiftRead = lambda rng, instinct, toward: 0
        try:
            f = FS.FieldState(lineOfScrimmage=25.0)
            f.align()
            f.assignRunObjectives(gap='D-left', concept='sweep')
        finally:
            FS.frontShiftRead = real
        return f

    def testOnceHeSeesTheTurnHeLeadsUpfield(self):
        f = self._field()
        rb = f.get('rb')
        call = types.SimpleNamespace(kind='run', gap='D-left', concept='sweep')
        rb.x, rb.y, rb.vxs, rb.vys = f.los - 1.0, -6.0, 0.0, -7.0      # still stretching across
        self.assertLess(FS.carrierHeading(f, rb, call)[1], -0.5)
        rb.vxs, rb.vys = 7.0, -1.0                                      # turned up
        self.assertGreater(FS.carrierHeading(f, rb, call)[0], 0.9)

    def testTheBacksideIsNotHis(self):
        f = self._field()
        hb, rb = f.get('hb'), f.get('rb')
        if hb is None:
            self.skipTest('no H-back in this formation')
        for d in f.side(FS.DEFENSE):
            d.x, d.y, d.engagedWith = f.los - 30.0, 20.0, None        # out of the play
        lb = f.get('lb')
        lb.x, lb.y = f.los + 4.5, 4.0                                   # backside, the wrong side of the ball
        rb.x, rb.y, rb.vxs, rb.vys = f.los - 4.0, -1.5, 0.0, -5.0
        hb.objective.target(hb, f, lambda s: f.get(s).pos)
        self.assertNotEqual(hb.objective.committed, 'lb')


if __name__ == '__main__':
    unittest.main()
