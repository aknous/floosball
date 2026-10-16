"""A receiver's moves are his own (`FS.receiverArsenalOf`; owner, 2026-10-15: *"do the receivers' catches next"*).

How many by his receiving quality (hands, reach, agility, speed, route running), which by the contrasts between his
attributes: the diving catch lays out past the routine dive, the one-handed catch holds a ball only one hand reaches,
the contested catch wins it in traffic, the route fake sells his man the wrong way at the break.
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _man(**attrs):
    f = FS.FieldState(30.0).align()
    r = f.get('wr1')
    for k, v in attrs.items():
        setattr(r, k, v)
    return r


def _flat(v):
    return dict(hands=v, reach=v, agility=v, speed=v, routeRunning=v)


class HowManyAndWhich(unittest.TestCase):
    def testHowManyIsHisQuality(self):
        self.assertEqual([len(FS.receiverArsenalOf(_man(**_flat(v)))) for v in (60.0, 75.0, 82.0, 90.0, 97.0)],
                         [0, 1, 2, 3, 4])

    def testWhichIsWhoHeIs(self):
        deep = FS.receiverArsenalOf(_man(speed=95.0, agility=90.0, hands=75.0))
        big = FS.receiverArsenalOf(_man(power=95.0, reach=95.0, hands=90.0, speed=75.0))
        self.assertEqual(deep[0], 'diving catch')
        self.assertIn('contested catch', big)
        self.assertNotIn('contested catch', deep)


class WhatEachBuys(unittest.TestCase):
    def testOnlyAnOwnerLaysOutPastTheRoutineDive(self):
        bold = dict(creativity=99.0, xFactor=99.0, poise=99.0)
        owner = _man(speed=95.0, agility=90.0, hands=75.0, **bold)
        other = _man(power=95.0, reach=95.0, hands=90.0, speed=75.0, **bold)
        far = 0.9                                   # well past the routine dive
        self.assertTrue(FS.receiverDives(owner, far, False))
        self.assertFalse(FS.receiverDives(other, far, False))
        near = FS.DIVE_EFFORT_FLOOR * 0.5           # the routine dive just past his arms: anybody
        self.assertTrue(FS.receiverDives(_man(**_flat(60.0)), near, False))

    def testTheOneHandedCatchCostsAnOwnerLess(self):
        owner = _man(power=95.0, reach=95.0, hands=90.0, speed=75.0)
        self.assertIn('one-handed catch', FS.receiverArsenalOf(owner))
        self.assertEqual(FS.oneHandShare(owner), FS.ONE_HAND_OWNED_SHARE)
        self.assertEqual(FS.oneHandShare(_man(**_flat(60.0))), 1.0)


class TheDoubleMove(unittest.TestCase):
    """Sell one break, win a later one (owner: *"the double move is what I was talking about with the route fake"*)."""

    class _Yes:
        def random(self):
            return 0.0

    def _forced(self, fn):
        was = FS.sideRandom
        FS.sideRandom = lambda *a, **k: self._Yes()
        try:
            return fn()
        finally:
            FS.sideRandom = was

    def _owner(self, f):
        r = f.get('wr1')
        for k, v in dict(_flat(97.0), power=70.0).items():          # route over power: owns it
            setattr(r, k, v)
        self.assertIn('double move', FS.receiverArsenalOf(r))
        return r

    def testAnOwnerRunsHisRoutesDoubleVersion(self):
        f = FS.FieldState(30.0).align()
        r = self._owner(f)
        self.assertEqual(self._forced(lambda: FS.doubleMoveFor(r, 'slant', f)), 'sluggo')
        self.assertEqual(self._forced(lambda: FS.doubleMoveFor(r, 'dig', f)), 'dig')          # no double version
        other = f.get('wr2')
        for k, v in _flat(60.0).items():
            setattr(other, k, v)
        self.assertEqual(self._forced(lambda: FS.doubleMoveFor(other, 'slant', f)), 'slant')

    def testHeSellsTheBreakThenGoesUpTheField(self):
        job = FS.RunRoute(route='outAndUp', stemY=-10.0, brokeOn=0.5)
        los = 30.0
        depth = job._routeDepth(FS._routes.ROUTE_TREE['outAndUp'], los)
        sold = job._aimRaw(los + depth, 8.0, los, 1.0, y=-10.0 - 0.5)          # half a yard out: still selling the out
        self.assertLess(sold[1], -10.5)
        turned = job._aimRaw(los + depth + 0.2, 8.0, los, 1.5, y=-10.0 - 2.5)   # past the sell: up the field
        self.assertIsNotNone(job.turnedOn)
        self.assertGreater(turned[0] - (los + depth), 5.0)
        self.assertAlmostEqual(turned[1], -12.5, delta=0.5)

    def testHisManBitesAtTheTurn(self):
        f = FS.FieldState(30.0).align()
        r = self._owner(f)
        d = f.get('cb1')
        r.objective = FS.RunRoute(route='sluggo', brokeOn=1.0, turnedOn=1.4)

        class Man(FS.Objective):
            mark = 'wr1'
        d.objective, d.sinceDecision = Man(), 0.0
        self._forced(lambda: f._doubleMoveBite(r))
        self.assertTrue(r.objective.faked)
        self.assertAlmostEqual(d.sinceDecision, -FS.DOUBLE_MOVE_BITE_SECONDS)
        self.assertIn(('wr1', 'cb1', 'double move'), f.moveLog)
        self._forced(lambda: f._doubleMoveBite(r))                              # once, at the turn
        self.assertAlmostEqual(d.sinceDecision, -FS.DOUBLE_MOVE_BITE_SECONDS)


class TheRelease(unittest.TestCase):
    """Against press an owner swims or rips through a jam that would have landed (`_resolveJams`, `RELEASE_MOVE`)."""

    class _Yes:
        def random(self):
            return 0.0

    def _jam(self, **attrs):
        f = FS.FieldState(30.0).align()
        r, d = f.get('wr1'), f.get('cb1')
        for k, v in attrs.items():
            setattr(r, k, v)
        d.technique, d.assignment = 'press', 'wr1'
        d.x, d.y = r.x + 1.0, r.y
        f.clock = 0.0
        f.rng = self._Yes()                      # the jam lands...
        was = FS.sideRandom
        FS.sideRandom = lambda *a, **k: self._Yes()   # ...and, if he owns the release, he beats it
        try:
            f._resolveJams()
        finally:
            FS.sideRandom = was
        return f, r, d

    def testAnOwnerBeatsTheJam(self):
        f, r, d = self._jam(**dict(_flat(97.0), reach=70.0))       # agility over reach: owns the release
        self.assertIn('release', FS.receiverArsenalOf(r))
        self.assertFalse(f._jams[('cb1', 'wr1')])
        self.assertEqual(r.jamShare, 1.0)
        self.assertLess(d.jamShare, 1.0)                           # the corner reached at air
        self.assertIn(('wr1', 'cb1', 'release'), f.moveLog)

    def testWithoutItTheJamLands(self):
        f, r, d = self._jam(**_flat(60.0))
        self.assertTrue(f._jams[('cb1', 'wr1')])
        self.assertLess(r.jamShare, 1.0)


class TheBackShoulder(unittest.TestCase):
    """An owner works back to a ball thrown behind his run (`backShoulderGain`)."""

    def _running(self, **attrs):
        r = _man(**attrs)
        r.vxs, r.vys = 8.0, 0.0                    # running up the field
        return r

    def testAnOwnerGainsOnABallBehindHim(self):
        r = self._running(hands=97.0, speed=70.0, reach=90.0, agility=90.0, routeRunning=90.0)
        self.assertIn('back shoulder', FS.receiverArsenalOf(r))
        self.assertAlmostEqual(FS.backShoulderGain(r, (r.x - 2.0, r.y)), FS.BACK_SHOULDER_YARDS)
        self.assertAlmostEqual(FS.backShoulderGain(r, (r.x - 0.3, r.y)), 0.3)
        self.assertEqual(FS.backShoulderGain(r, (r.x + 2.0, r.y)), 0.0)          # ahead of him: nothing to adjust to

    def testNotWithoutIt(self):
        r = self._running(**_flat(60.0))
        self.assertEqual(FS.backShoulderGain(r, (r.x - 2.0, r.y)), 0.0)


if __name__ == '__main__':
    unittest.main()
