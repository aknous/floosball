"""The defense calls real coverages (2026-09-28): Cover 3, Cover 1, quarters, Cover 2 and 2-man, each
handing its droppers a man, a zone or a deep lane."""
import logging
import random
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import initiative as I


class TheCallsAreWhatTheySay(unittest.TestCase):
    def _call(self, name, hashY=0.0):
        f = FS.FieldState(30.0, hashY=hashY).align()
        st = I.PlayState.__new__(I.PlayState)
        st.field, st.blitzers = f, []
        manMap = {'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te', 'lb': 'rb'}
        return f, _named(st, name, manMap)

    def testCoverThreeCornersBailToTheOutsideThirds(self):
        f, (cov, lanes) = self._call('cover3')
        self.assertIn('cb1', lanes)
        self.assertIn('cb2', lanes)
        self.assertLess(lanes['cb1'][0], 0.0)
        self.assertGreater(lanes['cb2'][0], 0.0)
        self.assertAlmostEqual(lanes['s'][0], 0.0)
        self.assertTrue(all(isinstance(z, FS.Zone) for z in cov.values()), 'Cover 3 underneath is all zone')

    def testCoverOneIsManWithOneDeepAndARobber(self):
        f, (cov, lanes) = self._call('cover1')
        self.assertEqual(cov['cb1'], 'wr1')
        self.assertEqual(cov['de'], 'te')
        self.assertEqual(list(lanes), ['s'])
        self.assertIsInstance(cov['s2'], FS.Zone)

    def testQuartersPutsFourDeep(self):
        f, (cov, lanes) = self._call('cover4')
        self.assertEqual(sorted(lanes), ['cb1', 'cb2', 's', 's2'])

    def testLandmarksHangOffTheFieldNotTheBall(self):
        """On the left hash the field's middle is right of the ball; a flat stays in bounds."""
        f, (cov, lanes) = self._call('cover2', hashY=-FS.HASH_Y)
        lo, hi = FS.sidelines(f)
        for z in cov.values():
            self.assertTrue(lo < z.y < hi, f'{z.label} at y {z.y:.1f} is off the field')
        self.assertAlmostEqual(lanes['s'][0] + lanes['s2'][0], 2.0 * FS.HASH_Y, places=6)

    def testARusherIsNotInCoverage(self):
        f = FS.FieldState(30.0).align()
        st = I.PlayState.__new__(I.PlayState)
        st.field, st.blitzers = f, []
        cov, lanes = _named(st, 'cover3', {'cb1': 'wr1'}, rushing={'dl1', 'dl2', 'dl3', 'dl4', 'dl5'})
        self.assertNotIn('dl5', cov)


def _named(st, name, manMap, rushing=frozenset({'dl1', 'dl2', 'dl3', 'dl4'})):
    return I.PlayState._namedCoverage(st, name, set(rushing), manMap)


class ADeepLaneIsDeepHelp(unittest.TestCase):
    def testACornerWithALanePlaysDeep(self):
        f = FS.FieldState(30.0).align()
        call = FS.DefenseCall(deepLanes={'cb1': (-17.8, 17.8)})
        job = FS.defenseJob(f.get('cb1'), call, f)
        self.assertIsInstance(job, FS.DeepHelp)
        self.assertEqual(job.laneY, -17.8)
        self.assertTrue(job._inLane(-12.0))
        self.assertFalse(job._inLane(0.0))


class TheLeagueCallsThemAtItsRates(unittest.TestCase):
    def testNoStreamIsTheOldCall(self):
        self.assertEqual(I.pickCoverage(None), 'cover2man')

    def testTheSharesComeOut(self):
        rng = random.Random(3)
        n = 20000
        got = {}
        for _ in range(n):
            c = I.pickCoverage(rng)
            got[c] = got.get(c, 0) + 1
        total = sum(w for _n, w in I.COVERAGE_SHARES)
        for name, w in I.COVERAGE_SHARES:
            self.assertAlmostEqual(got.get(name, 0) / n, w / total, delta=0.015)


if __name__ == '__main__':
    unittest.main()
