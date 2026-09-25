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
        self.assertEqual('hurdle', _move(0.9, True))

    def testFromBehindThereIsNoMove(self):
        self.assertIsNone(_move(0.1, False))

    def testFromTheSideAStrongManStiffArms(self):
        self.assertEqual('stiff arm', _move(0.5, False, power=99.0, agility=70.0))

    def testSquaredUpAQuickManJukes(self):
        self.assertIn(_move(0.95, False, agility=99.0, vision=99.0, power=60.0), ('juke', 'spin'))

    def testAJukeCostsSpeed(self):
        lo, hi = FS.CARRIER_MOVES['juke']['burst']
        self.assertLess(hi, 1.0)


if __name__ == '__main__':
    unittest.main()
