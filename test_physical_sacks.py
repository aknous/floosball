"""A sack is a tackle (owner, 2026-10-01: physical sacks over a tuned roll).

The pocket used to decide sacks with a roll on a rusher's arrival. Now the quarterback is a ball carrier like any
other: a rusher who reaches him has to wrap and bring him down through the pile (`contestCarrier`, `holdCarrier`),
strips come from the pile's fumble physics, and a quarterback cocked to throw has the ball in one hand
(`QB_WINDUP_SECURITY`). Because the roll had been standing in for pocket movement, he now gives ground to the rush
himself: up under an edge rush, away from a front one (`Passer._pocketMove`), and only from a man he knows is there.

Run: .venv/bin/python test_physical_sacks.py
"""
import logging
import random
import sys
import os
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
logging.disable(logging.CRITICAL)

import field_state as FS
import initiative as I


def _pocket(threatAt, eyes=(1.0, 0.0)):
    """A set quarterback on the 25 at depth 6 with one rusher at `threatAt` (offset from him), closing in 1 s."""
    f = FS.FieldState(25.0).align()
    qb, d = f.get('qb'), f.get('de')
    qb.x, qb.y = f.los - 6.0, 0.0
    qb.fx, qb.fy = eyes
    d.x, d.y = qb.x + threatAt[0], qb.y + threatAt[1]
    o = FS.Passer(depth=6.0)
    return f, qb, d, o


class HeGivesGroundToTheRush(unittest.TestCase):
    def setUp(self):
        self._real = FS.pocketThreat

    def tearDown(self):
        FS.pocketThreat = self._real

    def _move(self, threatAt, t=1.0, eyes=(1.0, 0.0)):
        f, qb, d, o = _pocket(threatAt, eyes)
        FS.pocketThreat = lambda field, a: (t, d)
        return f, qb, o._pocketMove(qb, f), o

    def testHeStepsUpUnderAnEdgeRush(self):
        f, qb, spot, _ = self._move((0.0, 3.0))           # level with him, three yards outside
        self.assertIsNotNone(spot)
        self.assertGreater(spot[0], qb.x + 1.0)          # up toward the line
        self.assertLessEqual(spot[0], f.los - FS.POCKET_FLOOR + 1e-9)

    def testHeSlidesAwayFromAFrontRush(self):
        f, qb, spot, _ = self._move((2.0, 0.5))           # coming straight through, a little to his left
        self.assertIsNotNone(spot)
        self.assertAlmostEqual(spot[0], qb.x)
        self.assertLess(spot[1], qb.y)                   # away from the side the man is on

    def testTheBlindSideManIsTheSack(self):
        # behind him, outside the feel radius, and his eyes are downfield: he never knows
        f, qb, spot, _ = self._move((-4.0, 0.0))
        self.assertIsNone(spot)

    def testARushStillFarOffMovesNobody(self):
        f, qb, spot, _ = self._move((0.0, 3.0), t=FS.POCKET_FEEL_SECONDS + 0.5)
        self.assertIsNone(spot)

    def testHeIsStillSetWhereHeMovedTo(self):
        f, qb, spot, o = self._move((0.0, 3.0))
        qb.x, qb.y = spot
        self.assertTrue(o._set(qb, f))                  # a step up is not leaving the pocket


class TheBallInOneHand(unittest.TestCase):
    def testTheWindupIsTheLooseBall(self):
        f = FS.FieldState(25.0).align()
        qb, d = f.get('qb'), f.get('de')
        d.gripHold = FS.gripHold(d, qb, 0.8)
        qb.windup = False
        settled = FS.fumbleHazard(qb, [d])
        qb.windup = True
        self.assertGreater(FS.fumbleHazard(qb, [d]), settled)


class TheRollIsGone(unittest.TestCase):
    def testSacksComeFromTacklesNotTheRoll(self):
        import realroster_check as RC
        RC.VERBOSE = False
        real = I._survivesPressure

        def boom(*a, **k):
            raise AssertionError('the sack roll was consulted')

        I._survivesPressure = boom
        try:
            sacks = []
            for i in range(120):
                rng = random.Random(7100001 + i)
                of, d, con, dep, _r, _q = RC.buildPass(rng)
                o = I.resolve(of, d, con, dep, rng)
                if o['outcome'] == 'sack':
                    sacks.append(o)
        finally:
            I._survivesPressure = real
        self.assertTrue(sacks, 'no sacks at all in 120 dropbacks')
        self.assertTrue(all(o.get('sackedBy') for o in sacks), 'a sack with nobody credited')


if __name__ == '__main__':
    unittest.main()
