"""A turnover is a change of possession, not the end of the play (2026-09-30).

`FieldState.changePossession` turns the field round -- a rotation about midfield, the sides swapped -- so the team
that took the ball attacks +x and every carry rule works for it unchanged; `initiative.runItBack` runs the new
carrier and reports the result in the original offense's frame."""
import logging
import random
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import initiative as I


def _field():
    f = FS.FieldState(40.0, hashY=3.0).align()
    for a in f.actors.values():
        a.vxs, a.vys = 1.0, 0.5
    return f


class TheFieldTurnsRound(unittest.TestCase):
    def testARotationNotAMirror(self):
        f = _field()
        cb = f.get('cb1')
        was = (cb.x, cb.y)
        f.changePossession('cb1')
        self.assertAlmostEqual(cb.x, FS.GOAL_LINE + FS.OWN_GOAL - was[0])
        self.assertAlmostEqual(cb.y, -was[1])
        self.assertAlmostEqual((cb.vxs, cb.vys), (-1.0, -0.5))
        self.assertAlmostEqual(f.hashY, -3.0)
        self.assertAlmostEqual(f.realX(cb.x), was[0])
        self.assertAlmostEqual(f.realY(cb.y), was[1])

    def testTheTeamsSwapAndTheNewCarrierRuns(self):
        f = _field()
        f.changePossession('cb1')
        self.assertEqual(f.get('cb1').side, FS.OFFENSE)
        self.assertEqual(f.get('qb').side, FS.DEFENSE)
        self.assertEqual(f.ballCarrier, 'cb1')
        self.assertIsInstance(FS.liveObjective(f.get('cb1')), FS.CarryTheBall)
        self.assertTrue(all(isinstance(FS.liveObjective(a), FS.PursueBall) for a in f.side(FS.DEFENSE)))

    def testNothingCarriesOver(self):
        f = _field()
        f.get('ol1').engagedWith, f.get('dl1').engagedWith = 'dl1', 'ol1'
        f.changePossession('cb1')
        self.assertTrue(all(a.engagedWith is None and a.wrapping is None for a in f.actors.values()))

    def testTurningBackRestoresTheFrame(self):
        f = _field()
        was = {s: (a.x, a.y) for s, a in f.actors.items()}
        f.changePossession('cb1')
        f.changePossession('qb')
        for s, a in f.actors.items():
            self.assertAlmostEqual((a.x, a.y), was[s])
        self.assertFalse(f.flipped)


class HeRunsItBack(unittest.TestCase):
    def testAnOpenReturnGoesTowardTheOffensesGoal(self):
        f = _field()
        cb = f.get('cb1')
        cb.x, cb.y = 60.0, 0.0                       # picked in the open, nobody near
        for a in f.side(FS.OFFENSE):
            a.x, a.y = 75.0, 20.0
        r = I.runItBack(f, 'cb1', random.Random(3), maxSeconds=4.0)
        self.assertAlmostEqual(r['fromX'], 60.0)
        self.assertGreater(r['yards'], 5.0)
        self.assertLess(r['spotX'], r['fromX'])        # back toward the offense's own goal
        self.assertAlmostEqual(r['fromX'] - r['spotX'], r['yards'])

    def testAPickInHisOwnEndZoneDownedThereIsATouchback(self):
        f = _field()
        cb = f.get('cb1')
        cb.x, cb.y = 105.0, 0.0
        r = {'touchback': False}
        # surrounded in the end zone he cannot get out of: stop the return at once
        real = I.carryUntilDown
        I.carryUntilDown = lambda field, slot, rng, **kw: {
            'outOfBounds': False, 'tackledBy': 'qb', 'moves': [], 'possessionLost': False, 'touchdown': False,
            'safety': True, 'touchback': False, 'spotReal': field.realX(field.get(slot).x), 'fumble': None}
        try:
            r = I.runItBack(f, 'cb1', random.Random(3))
        finally:
            I.carryUntilDown = real
        self.assertTrue(r['touchback'])
        self.assertAlmostEqual(r['spotX'], FS.GOAL_LINE - 20.0)


if __name__ == '__main__':
    unittest.main()
