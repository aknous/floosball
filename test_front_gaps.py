"""The front owns gaps: each down lineman lines up by his gap and takes a path through it.

Owner, 2026-09-26: *"make the linemen line up depending on their gap"* and *"d linemen should
have paths they are trying to take to the backfield instead of all aiming at the ball carrier"*.
The base front put all four linemen in the four interior gaps, so every lane was in the middle,
nobody on the line owned the outside, and on a pass all four rushed at one man.
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _runField(gap='B-right'):
    real = FS.frontShiftRead
    FS.frontShiftRead = lambda rng, instinct, toward: 0         # the base front, no slant
    try:
        f = FS.FieldState(25.0).align()
        f.assignRunObjectives(gap=gap)
    finally:
        FS.frontShiftRead = real
    return f


class TheLinemenLineUpByGap(unittest.TestCase):
    def testTheEndsAreOutsideTheTackles(self):
        tackle = abs(FS.OFFENSE_ALIGNMENT['ol5'][1])
        for slot in ('dl1', 'dl4'):
            self.assertGreater(abs(FS.DEFENSE_ALIGNMENT[slot][1]), tackle, f'{slot} is inside the tackle')

    def testEachAlignsOnTheShoulderOfTheBlockerInsideHisGap(self):
        for slot, gap in FS.BASE_FRONT_GAPS.items():
            y = FS.DEFENSE_ALIGNMENT[slot][1]
            self.assertLess(abs(y), abs(FS.frontGapY(gap)) + 1e-9, f'{slot} lines up in or past his gap')

    def testASlantMovesEveryManOneGap(self):
        base, right = FS.shiftedFrontGaps(0), FS.shiftedFrontGaps(1)
        for slot in base:
            self.assertEqual(FS.FRONT_GAP_LADDER.index(right[slot]),
                             min(len(FS.FRONT_GAP_LADDER) - 1, FS.FRONT_GAP_LADDER.index(base[slot]) + 1))


class HisGapIsHisJob(unittest.TestCase):
    def testOnARunHeHoldsHisGapNotHisSpot(self):
        f = _runField()
        for slot in ('dl1', 'dl2', 'dl3', 'dl4'):
            a = f.get(slot)
            job = FS.liveObjective(a)
            self.assertIsInstance(job, FS.FillGap)
            self.assertAlmostEqual(job.laneY, FS.frontGapY(a.frontGap))

    def testOnAPassHeRushesHisLane(self):
        f = FS.FieldState(25.0).align()
        f.assignObjectives(routes={'wr1': 'go', 'wr2': 'slant'}, coverage={'cb1': 'wr1', 'cb2': 'wr2'},
                           rush=('dl1', 'dl2', 'dl3', 'dl4'))
        end = f.get('dl4')
        job = FS.liveObjective(end)
        self.assertIsInstance(job, FS.RushPasser)
        self.assertAlmostEqual(job.laneY, FS.frontGapY(end.frontGap))
        # at the line he aims up his lane, not across at the passer
        at = lambda s: f.get(s).pos
        ty = job.target(end, f, at)[1]
        self.assertGreater(ty, FS.OFFENSE_ALIGNMENT['ol5'][1], 'the end rushed inside at the passer')


if __name__ == '__main__':
    unittest.main()
