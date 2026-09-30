"""From the gun the passer still takes his drop (2026-09-29, BDB 2023: quick throws from the shotgun
leave 6.2 yards deep, caught at 4.6). The called depths are under-centre landings, so a quick call
walked a shotgun passer forward and a 5 left him standing where he caught it."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _passer(drop, formation):
    f = FS.FieldState(30.0).align()
    f.assignObjectives(routes={'wr1': 'go', 'wr2': 'slant', 'rb': 'checkdown'},
                       coverage={'cb1': 'wr1', 'cb2': 'wr2', 'lb': 'rb'},
                       rush=('dl1', 'dl2', 'dl3', 'dl4'), dropDepth=drop, formation=formation)
    qb = f.get('qb')
    return f, qb, FS.liveObjective(qb)


class FromTheGunHeStillDrops(unittest.TestCase):
    def testAQuickCallTakesAStepBackNotForward(self):
        f, qb, job = _passer(3.0, 'shotgun')
        caught = f.los - qb.x
        self.assertIsInstance(job, FS.Passer)
        self.assertGreaterEqual(job.depth, caught + FS.GUN_DROP_STEP_YARDS - 1e-9)

    def testADeepCallLandsWhereItSays(self):
        f, qb, job = _passer(9.0, 'shotgun')
        self.assertAlmostEqual(job.depth, 9.0)

    def testUnderCentreTheCallIsTheDepth(self):
        f, qb, job = _passer(5.0, 'singleback')
        self.assertLess(f.los - qb.x, 2.0, 'the fixture is under centre')
        self.assertAlmostEqual(job.depth, 5.0)


if __name__ == '__main__':
    unittest.main()
