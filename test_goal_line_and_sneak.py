"""The goal-line stand and the quarterback sneak on the physical field.

Owner, 2026-10-05: *"yes build 1 and 2. also, lets work on QB sneaks for short yardages"* -- the back hits it at the goal
line, the stacked fronts' down linemen charge their gaps, and a sneak is the quarterback's from the snap.
"""
import logging
import random
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import initiative as I


def _run(los, concept='inside', gap='B-right', front='goalLine', formation='i'):
    real = FS.frontShiftRead
    FS.frontShiftRead = lambda rng, instinct, toward: 0
    try:
        f = FS.FieldState(los, rng=random.Random(1)).align()
        f.assignRunObjectives(gap=gap, carrier='qb' if concept == 'sneak' else 'rb', concept=concept,
                              formation=formation, expects='run', front=front,
                              coverage={'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te', 'lb': 'rb'}, rush=FS.DEFENSE_LINE[:4])
    finally:
        FS.frontShiftRead = real
    return f


class TheGoalLine(unittest.TestCase):
    def testTheBackHasNoPatienceInsideTheThree(self):
        f = _run(FS.GOAL_LINE - 2.0)
        self.assertTrue(FS.atTheGoalLine(f))
        f.ballCarrier = 'rb'
        back = f.get('rb')
        job = FS.liveObjective(back)
        self.assertIsNone(job._readingSpeed(back, f), 'no reading pace at the goal line')
        self.assertFalse(FS.atTheGoalLine(_run(60.0, front='base')), 'the 40 is not the goal line')

    def testGoalLineLinemenAlignInTheirGapsAndSplitTheSeam(self):
        f = _run(FS.GOAL_LINE - 2.0)
        for slot in ('dl1', 'dl2', 'dl3', 'dl4'):
            d = f.get(slot)
            self.assertAlmostEqual(d.y, FS.frontGapY(d.frontGap), places=3, msg=slot + ' aligns in his gap')
            seam = FS.liveObjective(d).seam
            self.assertIsNotNone(seam, slot + ' has two blockers to split')
            ys = sorted(f.get(s).y for s in seam)
            self.assertTrue(ys[0] <= d.y <= ys[1], slot + "'s seam is the two men either side of him")

    def testABaseFrontStillShades(self):
        f = _run(60.0, front='base')
        d = f.get('dl1')
        self.assertIsNone(getattr(FS.liveObjective(d), 'seam', None))
        self.assertAlmostEqual(d.y, FS.frontTechniqueY(d.frontGap), places=3)


class TheSneak(unittest.TestCase):
    def testTheQuarterbackHasItFromTheSnapAndItIsARun(self):
        f = _run(70.0, concept='sneak', front='shortYardage')
        self.assertEqual(f.ballCarrier, 'qb')
        self.assertTrue(FS.qbCarriesTheRun(f))
        self.assertTrue(FS._isRunPlay(f), 'blockers run-block a sneak')
        self.assertIsInstance(FS.liveObjective(f.get('qb')), FS.CarryTheBall)
        self.assertIsInstance(FS.liveObjective(f.get('ol3')), FS.RunBlock)
        self.assertEqual(FS.playTell(f.get('dl1'), f), 'run')

    def testAPassIsStillAPass(self):
        f = FS.FieldState(70.0).align()
        f.assignObjectives(rush=FS.DEFENSE_LINE[:4], expects='pass')
        self.assertFalse(FS.qbCarriesTheRun(f))

    def testASneakFromTheGunLinesUpUnderCentre(self):
        seen = {}

        def obs(field, phase):
            seen.setdefault('qb', field.get('qb').x - field.los)

        r = I.resolveRun({}, {}, gap='B-right', concept='sneak', rng=random.Random(2), formation='shotgun',
                         yardsToEndzone=30.0, observer=obs)
        self.assertEqual(r['carrier'], 'qb')
        self.assertGreater(seen['qb'], -2.0, 'under centre, not in the gun')

    def testTheQuarterbackDrivesStraightAtHisGap(self):
        f = _run(70.0, concept='sneak', front='shortYardage')
        qb = f.get('qb')
        tx, ty = FS.liveObjective(qb).target(qb, f, lambda s: f.get(s).pos)
        self.assertGreater(tx - qb.x, 5.0)
        self.assertAlmostEqual(ty, FS.GAPS['B-right'], places=3)


if __name__ == '__main__':
    unittest.main()
