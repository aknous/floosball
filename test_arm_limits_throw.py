"""The ball is held to the passer's arm (`initiative.ARM_LIMITS_THROW`, owner 2026-11-26: *"arm strength should also be what
enables a QB to throw farther"*): never faster than his fastest ball, never past the farthest it carries."""
import math
import unittest

import field_state as FS
import initiative as I


class P:
    def __init__(self, arm, power=1.0):
        self.armStrength, self.throwPower = arm, power


def speedOf(frm, land, secs, z1):
    d = math.hypot(land[0] - frm[0], land[1] - frm[1])
    vz = (z1 - FS.THROW_Z_RELEASE + 0.5 * FS.GRAVITY_YPSS * secs * secs) / secs
    return math.hypot(d / secs, vz)


class ArmLimits(unittest.TestCase):
    def testReachGrowsWithArm(self):
        reach = [FS.armReach(FS.releaseSpeed(a))[0] for a in (60, 70, 80, 90, 100)]
        self.assertEqual(reach, sorted(reach))
        self.assertAlmostEqual(FS.armReach(20.0)[0], 400.0 / FS.GRAVITY_YPSS, places=6)   # level heights: v^2 / g
        self.assertAlmostEqual(FS.armReach(20.0)[1], math.pi / 4.0, places=6)

    def testNeverFasterThanHisArm(self):
        # a throw solved for a nearer aim, then moved farther (placement, carry, the miss): the flight time would need more
        # arm than he has. ⚠️ Since 2026-12-08 (owner: a short-armed zip comes up short, it is not lofted to the spot,
        # `FS.THROW_ZIP`) it leaves at the angle he meant with what he has and comes down short on the line of the throw
        for arm in (60, 75, 90, 100):
            v = FS.releaseSpeed(arm)
            land, secs, short = I._heldToArm(P(arm), (0.0, 0.0), (25.0, 0.0), 0.6, FS.THROW_Z_CHEST)
            self.assertTrue(short)
            self.assertLess(land[0], 25.0)
            self.assertAlmostEqual(land[1], 0.0, places=6)                      # on the line of the throw
            self.assertLessEqual(speedOf((0.0, 0.0), land, secs, FS.THROW_Z_CHEST), v + 1e-6)

    def testASlowerBallIsLeftAlone(self):
        land, secs, short = I._heldToArm(P(90), (0.0, 0.0), (15.0, 0.0), 1.4, FS.THROW_Z_CHEST)
        self.assertEqual((land, secs, short), ((15.0, 0.0), 1.4, False))

    def testBeyondHisArmComesDownShort(self):
        z1 = FS.THROW_Z_CHEST
        reach60 = FS.armReach(FS.releaseSpeed(60), z1 - FS.THROW_Z_RELEASE)[0]
        land, secs, short = I._heldToArm(P(60), (0.0, 0.0), (50.0, 30.0), 3.0, z1)
        self.assertTrue(short)
        self.assertLessEqual(math.hypot(*land), reach60 + 1e-6)                # never past his range
        self.assertAlmostEqual(land[1] / land[0], 30.0 / 50.0, places=6)          # on the line of the throw
        self.assertLessEqual(speedOf((0.0, 0.0), land, secs, z1), FS.releaseSpeed(60) + 1e-6)
        # the same throw is in reach for a cannon
        land, secs, short = I._heldToArm(P(100), (0.0, 0.0), (50.0, 30.0), 3.0, z1)
        self.assertFalse(short)

    def testLegsCount(self):
        # a flat-footed throw (`throwPower` < 1) carries less than one he steps into
        full = I._heldToArm(P(70, 1.0), (0.0, 0.0), (80.0, 0.0), 3.0, FS.THROW_Z_CHEST)[0][0]
        flat = I._heldToArm(P(70, 0.9), (0.0, 0.0), (80.0, 0.0), 3.0, FS.THROW_Z_CHEST)[0][0]
        self.assertLess(flat, full)


if __name__ == '__main__':
    unittest.main()
