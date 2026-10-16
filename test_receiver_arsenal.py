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


class TheRouteFake(unittest.TestCase):
    """At his break an owner sells his man the wrong way: the man looks again a beat later (`_routeFake`)."""

    class _Yes:
        def random(self):
            return 0.0

    def _break(self, **attrs):
        f = FS.FieldState(30.0).align()
        r, d = f.get('wr1'), f.get('cb1')
        for k, v in attrs.items():
            setattr(r, k, v)
        r.objective = FS.RunRoute(route='slant', brokeOn=1.0)

        class Man(FS.Objective):
            mark = 'wr1'
        d.objective = Man()
        d.sinceDecision = 0.0
        was = FS.sideRandom
        FS.sideRandom = lambda *a, **k: self._Yes()
        try:
            f._routeFake(r)
        finally:
            FS.sideRandom = was
        return f, r, d

    def testAnOwnerSellsItAndHisManLooksLate(self):
        f, r, d = self._break(**dict(_flat(99.0), speed=80.0))     # quick feet over speed: owns the fake
        self.assertIn('route fake', FS.receiverArsenalOf(r))
        self.assertTrue(r.objective.faked)
        self.assertAlmostEqual(d.sinceDecision, -FS.ROUTE_FAKE_BITE_SECONDS)
        self.assertIn(('wr1', 'cb1', 'route fake'), f.moveLog)

    def testOnceAtTheBreakAndOnlyForAnOwner(self):
        f, r, d = self._break(**_flat(60.0))
        self.assertFalse(r.objective.faked)
        self.assertEqual(d.sinceDecision, 0.0)
        f._routeFake(r)                                            # asked again: it was decided at the break
        self.assertEqual(d.sinceDecision, 0.0)


if __name__ == '__main__':
    unittest.main()
