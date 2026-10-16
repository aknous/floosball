"""The move is the tackle he is looking at (owner, 2026-09-24: *"are runners using any moves like
stiff arms, spin moves, cut backs, hurdles"*). A back used to throw the same move every time."""
import logging
import random
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


class _Always:
    """An rng that always says yes: he tries, and it works."""
    def random(self):
        return 0.0


def _move(lev, dive, **attrs):
    f = FS.FieldState(30.0).align()
    c, d = f.get('rb'), f.get('lb')
    for k, v in attrs.items():
        setattr(c, k, v)
    return FS.electMove(c, d, _Always(), lev=lev, dive=dive)[0]


class TheMoveFitsTheTackle(unittest.TestCase):
    def testADiveAtHisLegsIsHurdled(self):
        # a back who owns the hurdle (`ARSENAL`): fast for his strength
        self.assertEqual('hurdle', _move(0.9, True, speed=95.0, power=70.0, agility=85.0))

    def testFromBehindThereIsNoMove(self):
        self.assertIsNone(_move(0.1, False))

    def testFromTheSideAStrongManStiffArms(self):
        self.assertEqual('stiff arm', _move(0.5, False, power=99.0, agility=70.0))

    def testSquaredUpAQuickManJukes(self):
        self.assertIn(_move(0.95, False, agility=99.0, vision=99.0, power=60.0), ('juke', 'spin'))

    def testAJukeCostsSpeed(self):
        lo, hi = FS.CARRIER_MOVES['juke']['burst']
        self.assertLess(hi, 1.0)


class TheArsenal(unittest.TestCase):
    """A move is something he has (`FS.arsenalOf`, owner: *"low rated players have one or zero moves, high rated have
    2-4"*): how many by his quality, which by the contrasts between his attributes."""

    def _arsenal(self, **attrs):
        f = FS.FieldState(30.0).align()
        c = f.get('rb')
        for k, v in attrs.items():
            setattr(c, k, v)
        return FS.arsenalOf(c)

    def testHowManyIsHisQuality(self):
        flat = lambda v: dict(agility=v, power=v, speed=v, vision=v)
        self.assertEqual([len(self._arsenal(**flat(v))) for v in (60.0, 75.0, 82.0, 90.0, 97.0)], [0, 1, 2, 3, 4])

    def testWhichIsWhoHeIs(self):
        power = self._arsenal(power=95.0, agility=70.0, speed=75.0)
        scat = self._arsenal(agility=95.0, speed=92.0, power=65.0)
        self.assertEqual(power[0], 'stiff arm')
        self.assertEqual(set(scat), {'spin', 'hurdle'})
        self.assertNotIn('stiff arm', scat)

    def testAPowerBackTrucksAndStiffArms(self):
        # owner, 2026-10-15: *"a truck or power move to plow through tackles. so a power back gets that plus stiff arms"*
        self.assertEqual(set(self._arsenal(power=95.0, agility=70.0, speed=75.0)), {'stiff arm', 'truck'})
        self.assertEqual('truck', _move(0.95, False, power=95.0, agility=70.0, speed=75.0))
        self.assertIn('truck', FS.MOVES_THROUGH_CONTACT)

    def testATruckMeetsTheTacklersStrength(self):
        # the same truck, against a strong tackler and a weak one: strength stops it, discipline does not
        class Half:
            def __init__(self):
                self.n = 0
            def random(self):
                self.n += 1
                return 0.0 if self.n == 1 else 0.60          # he tries; it lands at 0.68 on a weak man, 0.51 on a strong one
        f = FS.FieldState(30.0).align()
        c, d = f.get('rb'), f.get('lb')
        c.power, c.agility, c.speed = 95.0, 70.0, 75.0
        lands = []
        for strength in (60.0, 99.0):
            d.power, d.discipline = strength, 80.0
            lands.append(FS.electMove(c, d, Half(), lev=0.95, dive=False)[0])
        self.assertEqual(lands, ['truck', None])

    def testAMoveHeDoesNotOwnIsNotThrown(self):
        # squared up and willing, a man with nothing in his arsenal has nothing to throw
        self.assertIsNone(_move(0.95, False, agility=60.0, power=60.0, speed=60.0, vision=60.0))

    def testHisOwnBestMoveFirst(self):
        # squared up, juke and spin both fit: he reaches for his own first move
        self.assertEqual('juke', _move(0.95, False, vision=95.0, speed=70.0, agility=85.0, power=80.0))


if __name__ == '__main__':
    unittest.main()
