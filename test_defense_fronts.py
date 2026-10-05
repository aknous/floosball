"""The defense picks a front from the situation: base, eight in the box, spread (and the stacked
goal-line and short-yardage fronts, built and off).

Owner, 2026-09-26: *"different defensive formations. like goal line and short distance to 1st line
stacking, or crowding the box to stop the run vs spreading out to defend the pass"*.
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import realroster_check as RC

COVER = {'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te', 'lb': 'rb'}


def _field(front, expects='run'):
    real = FS.frontShiftRead
    FS.frontShiftRead = lambda rng, instinct, toward: 0
    try:
        f = FS.FieldState(25.0).align()
        f.assignRunObjectives(gap='B-right', expects=expects, front=front, coverage=dict(COVER),
                              rush=FS.DEFENSE_LINE[:4])
    finally:
        FS.frontShiftRead = real
    return f


def _box(f):
    return sum(1 for d in f.side(FS.DEFENSE) if d.x - f.los <= 7.0 and abs(d.y) <= 7.5)


class EachFrontLinesUp(unittest.TestCase):
    def testTheBaseFrontIsTheOldOne(self):
        a, b = _field('base'), _field(None)
        for d in a.side(FS.DEFENSE):
            e = b.get(d.slot)
            self.assertEqual((round(d.x, 3), round(d.y, 3), d.frontGap), (round(e.x, 3), round(e.y, 3), e.frontGap), d.slot)

    def testEightInTheBoxBringsASafetyDown(self):
        f = _field('box')
        self.assertEqual(_box(f), _box(_field('base')) + 1)
        s2 = f.get('s2')
        self.assertTrue(s2.frontGap, 'the down safety fits a gap')
        self.assertIn('s2', f.get('s2').playCall.secondLevel())
        self.assertEqual(f.get('s2').playCall.deepHelp(), ('s',), 'one deep')

    def testTheSpreadLightensTheBox(self):
        self.assertLess(_box(_field('spread')), _box(_field('base')))

    def testGoalLineStacksSixOnTheLine(self):
        f = _field('goalLine')
        on = [d.slot for d in f.side(FS.DEFENSE) if d.onTheLine and d.frontGap]
        self.assertEqual(len(on), 6)
        self.assertIsInstance(FS.liveObjective(f.get('de')), FS.FillGap, 'a backer on the line attacks his gap')


class TheDefensePicksFromTheSituation(unittest.TestCase):
    def testTheCall(self):
        pick = RC.defenseFront
        # 1st and 10 is not a passing down, so not the spread -- a pass guess only puts the ends wide (`WIDE_PASS_RUSH`)
        self.assertEqual(pick({'down': 1, 'ytg': 10, 'toEndzone': 60}, 'pass'),
                         'passRush' if FS.WIDE_PASS_RUSH else 'base', '1st and 10 is not a passing down')
        self.assertEqual(pick({'down': 3, 'ytg': 9, 'toEndzone': 60}, 'pass'), 'spread')
        self.assertEqual(pick({'down': 2, 'ytg': 3, 'toEndzone': 60}, 'run'), 'box')
        stacked = 'goalLine' if RC.STACKED_FRONTS else 'box'
        self.assertEqual(pick({'down': 1, 'ytg': 2, 'toEndzone': 2}, 'pass'), stacked)


class ADrawBackSetsThenGoes(unittest.TestCase):
    def testHeHoldsHisSetThenHitsTheExchangeMoving(self):
        real = FS.frontShiftRead
        FS.frontShiftRead = lambda rng, instinct, toward: 0
        try:
            f = FS.FieldState(25.0).align()
            f.assignRunObjectives(gap='B-right', concept='draw', expects='run', coverage=dict(COVER),
                                  rush=FS.DEFENSE_LINE[:4], formation='singleback')
        finally:
            FS.frontShiftRead = real
        rb = f.get('rb')
        start = rb.pos
        f.step(); f.step()
        self.assertLess(FS._field.distance(start, rb.pos), 0.2, 'he crept instead of setting')
        speed = None
        for _ in range(60):
            f.step()
            if f.ballCarrier == 'rb':
                speed = rb.currentSpeed
                break
        self.assertIsNotNone(speed)
        self.assertGreater(speed, 2.5, 'he took the ball standing')


if __name__ == '__main__':
    unittest.main()
