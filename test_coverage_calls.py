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


class ALinebackerTakesTheRushingEndsJob(unittest.TestCase):
    """⚠️ NOT THE LINEMAN WHO GAVE HIM HIS SPOT (owner, 2026-10-31: *"the dropped lineman should be a linebacker, not
    dl1"*). The end rushes in `dl1`'s place; his zone goes to the nearest backer playing one, and `dl1` takes that
    backer's job (`initiative.DE_SWAP_LINEBACKER`)."""

    def _call(self, name, rushing=frozenset({'de', 'dl2', 'dl3', 'dl4'}), manMap=None):
        f = FS.FieldState(30.0).align()
        st = I.PlayState.__new__(I.PlayState)
        st.field, st.blitzers, st.deRushes, st.deHandedTo, st.deDropper = f, [], True, None, None
        manMap = dict(manMap or {'cb1': 'wr1', 'cb2': 'wr2', 'dl1': 'te', 'lb': 'rb'})
        cov, lanes = I.PlayState._namedCoverage(st, name, set(rushing), manMap)
        return st, cov

    def testTheFlatGoesToTheBackerAndTheLinemanTakesHisHook(self):
        st, cov = self._call('cover3')
        flat, hook = I.NAMED_COVERAGES['cover3']['de'], I.NAMED_COVERAGES['cover3']['dl5']
        self.assertEqual(st.deDropper, 'dl5')
        self.assertAlmostEqual(cov['dl5'].y, flat[2])
        self.assertAlmostEqual(cov['dl1'].y, hook[2])

    def testABlitzingBackerHandsItToTheOther(self):
        st, cov = self._call('cover3', rushing={'de', 'dl2', 'dl3', 'dl4', 'dl5'})
        self.assertEqual(st.deDropper, 'lb')
        self.assertAlmostEqual(cov['lb'].y, I.NAMED_COVERAGES['cover3']['de'][2])

    def testInCoverTwoManTheBackerHasTheTightEndAndTheLinemanHisZone(self):
        st, cov = self._call('cover2man')
        self.assertEqual(cov['dl5'], 'te')
        self.assertIsInstance(cov['dl1'], FS.Zone)
        self.assertEqual(st.deDropper, 'dl5')

    def testTheThreeRotateSpotsAndTheSecondLevelFollows(self):
        call = FS.DefenseCall(swap=('de', 'dl1', 'dl5'))
        self.assertEqual(call.swapStandsIn(), {'dl1': 'de', 'dl5': 'dl1', 'de': 'dl5'})
        self.assertNotIn('de', call.secondLevel())
        self.assertIn('dl1', call.secondLevel())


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


class TheCalledBlitzIsTheOneThatComes(unittest.TestCase):
    """⚠️ A SAFETY BLITZ SENDS THE SAFETY, AN ALL-OUT BLITZ SENDS SIX (owner, 2026-11-02: *"do both"*): the field sent one
    middle backer for every package (`initiative.BLITZ_PACKAGES`)."""
    def _play(self, blitz, seed=5):
        import realroster_check as RC
        keep = RC.BLITZ_CALL
        RC.BLITZ_CALL = blitz
        try:
            for n in range(seed, seed + 200):
                offense, defense, concept, depth, _r, _q = RC.buildPass(random.Random(n))
                if not concept.get('screen'):
                    break
        finally:
            RC.BLITZ_CALL = keep
        return I.PlayState(offense, defense, concept, depth, random.Random(1)), defense

    def testTheCoverageRollsTheOtherSafetyDeep(self):
        f = FS.FieldState(30.0).align()
        st = I.PlayState.__new__(I.PlayState)
        st.field, st.blitzers = f, ['s']
        cov, lanes = _named(st, 'cover1', {'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te', 'lb': 'rb'})
        self.assertEqual(list(lanes), ['s2'], 'the second safety takes the deep middle')
        self.assertNotIn('s', cov)

    def testASafetyBlitzSendsTheSafetyFromTheBox(self):
        st, defense = self._play('safety')
        self.assertEqual(defense['blitz'], 'safety')
        self.assertEqual(st.blitzSent, ['s'])
        self.assertNotIn(st.coverageCall, ('cover2', 'cover2man', 'cover4'), 'a safety blitz plays single-high')
        s = st.field.get('s')
        self.assertAlmostEqual(s.x - st.field.los, I.BLITZ_SAFETY_DEPTH)
        self.assertLessEqual(abs(s.y), I.BLITZ_SAFETY_WIDTH)

    def testAnAllOutBlitzSendsSixWithNobodyDeep(self):
        st, defense = self._play('allOut')
        self.assertEqual(len(defense['rushers']), 6)
        self.assertEqual(sorted(st.blitzSent), ['dl5', 's'])
        self.assertEqual(st.coverageCall, 'cover0')

    def testALinebackerBlitzIsAsItWas(self):
        st, defense = self._play('lb')
        self.assertEqual(len(defense['rushers']), 5)
        self.assertNotIn('s', st.blitzSent)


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
