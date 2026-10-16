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


if __name__ == '__main__':
    unittest.main()
