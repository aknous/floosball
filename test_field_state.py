"""The stage — who is where, and where they are a beat later.

⚠️ EVERY BUG PINNED HERE WAS A COORDINATION FAULT, not a physics one. `field.py`'s maths was
right throughout; what was missing was anyone owning the positions, and each fault below is
what happens when bodies are moved without a shared, frozen view of the field.
"""
import unittest

import field as F
import field_state as FS


def _run(ticks=6, wrSpeed=80.0, cbSpeed=80.0, technique='press',
         target=(70.0, -19.0), los=30.0):
    f = FS.FieldState(los).align(offenseSpeeds={'wr1': wrSpeed},
                                 defenseSpeeds={'cb1': cbSpeed},
                                 techniques={'cb1': technique})
    f.get('cb1').assignment = 'wr1'
    out = []
    for _ in range(ticks):
        f.advance(targets={'wr1': target})
        out.append(F.distance(f.get('wr1').pos, f.get('cb1').pos))
    return f, out


class MovementIsSimultaneous(unittest.TestCase):
    """⚠️ The turn economy's own rule: movement is free and resolves together, only ACTIONS
    interleave. If movement were taken on a player's turn, acting first would also mean
    MOVING first and initiative would compound with speed."""

    def testTargetsAreReadOffAFrozenSnapshot(self):
        """⚠️ Mutating in place meant an actor late in the dict chased where his man ENDED
        UP this tick rather than where he was — he reads the future. Measured on the first
        build: a corner in man coverage landed on the receiver's exact new coordinates,
        which is not coverage, it is teleportation."""
        f, seps = _run(ticks=3)
        self.assertGreater(min(seps), 0.05, 'defender is occupying the receiver')


class ManCoverageIsLeverage(unittest.TestCase):
    def testHeStaysBetweenHisManAndTheEndZone(self):
        """⚠️ Steering BEHIND the receiver — the first fix — sent a corner aligned six yards
        downfield backwards THROUGH him to get behind. That is a collision, not coverage."""
        f, _ = _run(ticks=4)
        wr, cb = f.get('wr1'), f.get('cb1')
        self.assertGreaterEqual(cb.x, wr.x - 0.5, 'the corner has fallen behind his man')

    def testHeNeverSurrendersDepthHeAlreadyHas(self):
        """⚠️ The cushion is a MINIMUM, not a position to hold. Computed absolutely, a
        corner six yards off sprinted BACKWARDS to 1.5 on the first tick, so press and off
        produced identical separation (4.50 every tick) and alignment meant nothing."""
        f = FS.FieldState(30.0).align(techniques={'cb1': 'off'})
        f.get('cb1').assignment = 'wr1'
        before = f.get('cb1').x
        f.advance(targets={'wr1': (70.0, -19.0)})
        self.assertGreaterEqual(f.get('cb1').x, before,
                                'the corner retreated toward the line of scrimmage')

    def testHePlaysAnExpectedVerticalRelease(self):
        """⚠️ At the snap the receiver has no observed velocity, so anticipation has nothing
        to work with and the defender falls a full tick behind on the first beat — at six
        yards a tick he never recovers against an equal athlete. Without this, press trailed
        4.50 from the snap while off sat glued at 0.04: the two techniques exactly
        inverted."""
        _, press = _run(technique='press')
        _, off = _run(technique='off')
        self.assertLess(press[0], 2.0, f'press is not tight at the snap: {press[0]:.2f}')
        self.assertLess(off[0], 3.0, f'off coverage is not coverage: {off[0]:.2f}')
        self.assertLess(press[-1], off[-1] + 0.6, 'press is not tighter than off')

    def testCoveredSeparationIsFootball(self):
        """Real: a covered receiver runs 1-3 yards; a beaten one grows it."""
        _, even = _run()
        self.assertTrue(0.5 <= even[-1] <= 3.0, f'even matchup at {even[-1]:.2f} yards')

    def testAFasterReceiverPullsAway(self):
        _, fastWr = _run(wrSpeed=94.0, cbSpeed=76.0)
        self.assertGreater(fastWr[-1], fastWr[0] + 1.0, 'speed buys no separation')

    def testAFasterCornerStaysAttached(self):
        _, fastCb = _run(wrSpeed=76.0, cbSpeed=94.0)
        self.assertLess(fastCb[-1], 2.5, 'an elite corner is being beaten by a slow man')


class ZoneIsAPlaceThatBecomesAPerson(unittest.TestCase):
    """⚠️ THE REASON THIS LAYER EXISTS (owner's original brief: spatial awareness for zone
    coverage). Man coverage needs only two players and can be resolved pairwise, which is
    how every model before this avoided a field. A zone defender guards an AREA, so there is
    no pairwise version of the question."""

    def testHeHoldsTheLandmarkUntilSomebodyEnters(self):
        f = FS.FieldState(30.0).align()
        z = FS.Zone(x=45.0, y=0.0, radius=10.0, label='deep middle')
        f.get('s').assignment = z
        start = f.get('s').pos
        f.advance(targets={'wr1': (52.0, -2.0)})
        self.assertLess(F.distance(f.get('s').pos, z.landmark), 1.0,
                        'the safety abandoned his zone with nobody in it')
        self.assertIsNotNone(start)

    def testHePlaysTheManOnceHeIsIn(self):
        f = FS.FieldState(30.0).align()
        z = FS.Zone(x=45.0, y=0.0, radius=10.0)
        f.get('s').assignment = z
        for _ in range(4):
            f.advance(targets={'wr1': (52.0, -2.0)})
        self.assertTrue(z.contains(f.get('wr1').pos), 'fixture never entered the zone')
        self.assertGreater(f.get('s').x, z.x, 'the safety did not react to the threat')

    def testHeTakesTheDeepestThreat(self):
        f = FS.FieldState(30.0).align()
        z = FS.Zone(x=45.0, y=0.0, radius=14.0)
        f.get('s').assignment = z
        for _ in range(4):
            f.advance(targets={'wr1': (50.0, -3.0), 'te': (44.0, 4.0)})
        wr, te = f.get('wr1'), f.get('te')
        if z.contains(wr.pos) and z.contains(te.pos):
            deeper = wr if wr.x > te.x else te
            self.assertLess(abs(f.get('s').y - deeper.y), abs(f.get('s').y - (te.y if deeper is wr else wr.y)) + 6.0)


class TheFieldHasEdges(unittest.TestCase):
    """⚠️ `FIELD_HALF_WIDTH` was defined and barely used before this layer — a receiver could
    run the sideline at y = 40."""

    def testNobodyLeavesTheField(self):
        f = FS.FieldState(30.0).align()
        for _ in range(12):
            f.advance(targets={'wr1': (200.0, -90.0)})
        wr = f.get('wr1')
        self.assertTrue(FS.inBounds(wr.pos), f'{wr.pos} is off the field')
        self.assertLessEqual(abs(wr.y), FS.FIELD_HALF_WIDTH + 1e-6)

    def testEngagementHoldsAPlayerInPlace(self):
        """⚠️ Letting a blocked man drift toward his target anyway is how blocking silently
        stops mattering."""
        f = FS.FieldState(30.0).align()
        f.get('de').engagedWith = 'te'
        before = f.get('de').pos
        f.advance(targets={'de': (10.0, 0.0)})
        self.assertEqual(f.get('de').pos, before)


class OneOrigin(unittest.TestCase):
    """⚠️ `field.receiverPosition` returns a position relative to the LINE OF SCRIMMAGE, so
    anything placed from it has to be offset before it is comparable to anyone else. Two
    coordinate systems in one play is the `puntLanding` trap, where a return ran the ball
    backwards."""

    def testAlignmentIsRelativeToTheLos(self):
        a = FS.FieldState(20.0).align()
        b = FS.FieldState(60.0).align()
        self.assertAlmostEqual(b.get('wr1').x - a.get('wr1').x, 40.0, places=6)
        self.assertAlmostEqual(a.get('wr1').y, b.get('wr1').y, places=6)

    def testYardsFromLosIsSigned(self):
        f = FS.FieldState(30.0).align()
        self.assertLess(f.yardsFromLos('qb'), 0.0, 'the quarterback is not behind the line')
        self.assertGreater(f.yardsFromLos('s'), 0.0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
