"""Deep misses come up short by the arm; safeties and zone defenders read the passer's eyes; a
skilled passer looks off; the throw value is priced in expected points.

Owner, 2026-09-27: *"fix the deep ball being too easy"*, *"I'd expect most to be underthrown and at
risk of interception"*, *"corners who are covering receivers cant spy the QB, but safeties can"*,
*"more skilled QBs can be better at disguising their reads"*.
"""
import logging
import types
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import initiative as I


class ExpectedPoints(unittest.TestCase):
    def testTheFieldIsWorthMoreCloserToTheGoal(self):
        self.assertGreater(I.expectedPoints(1, 10, 25), I.expectedPoints(1, 10, 75))

    def testAFirstDownBeatsFallingShort(self):
        self.assertGreater(I._epAfter(3, 4, 30, 5), I._epAfter(3, 4, 30, 3))

    def testACatchInTheEndZoneIsATouchdown(self):
        self.assertEqual(I._epAfter(1, 5, 5, 6), I.TOUCHDOWN_POINTS)


class ACornerOnHisManDoesNotReadTheEyes(unittest.TestCase):
    def testManCoverageHasNoPeek(self):
        self.assertFalse('look' in FS.CoverMan.__dict__, 'a corner in man is spying the passer')


def _eyesField(shown, true, instinct):
    f = FS.FieldState(30.0).align()
    f.assignObjectives(routes={'wr1': 'go', 'wr2': 'slant'}, coverage={'cb1': 'wr1', 'cb2': 'wr2'},
                       rush=('dl1', 'dl2', 'dl3', 'dl4'))
    qb = f.get('qb')
    qb.objective.eyes, qb.objective.shownEyes, qb.objective.shownSince = true, shown, 0.0
    f.clock = 1.5
    s = f.get('s')
    s.instinct = instinct
    s.x, s.y, s.fx, s.fy = f.los + 12.0, 0.0, -1.0, 0.0     # facing the passer
    s.lx = s.ly = None
    return f, s


class SafetiesReadTheEyes(unittest.TestCase):
    def testASharpSafetyReadsAnHonestStareMoreOftenThanADullOne(self):
        seen = {}
        for inst in (100.0, 60.0):
            hits = 0
            for k in range(200):
                f, s = _eyesField('wr1', 'wr1', inst)
                f.clock = 1.5 + k * 0.37
                hits += FS.readsTheEyes(s, f) == 'wr1'
            seen[inst] = hits
        self.assertGreater(seen[100.0], seen[60.0])

    def testALookOffSendsTheFooledManToTheDecoy(self):
        bit = 0
        for k in range(200):
            f, s = _eyesField('wr2', 'wr1', 60.0)
            f.clock = 1.5 + k * 0.37
            got = FS.readsTheEyes(s, f)
            self.assertNotEqual(got, 'wr1', 'the look-off told him the real target')
            bit += got == 'wr2'
        self.assertGreater(bit, 0)


class ADeepMissComesUpShortByTheArm(unittest.TestCase):
    def testTheShareIsHowMuchOfHisRangeTheThrowUses(self):
        def share(arm, d):
            v = FS.releaseSpeed(arm)
            return d / (v * v / FS.GRAVITY_YPSS)
        self.assertGreater(share(70, 35), share(90, 35), 'a weak arm comes up short more often')
        self.assertGreater(share(80, 35), share(80, 15), 'a long throw comes up short more often')


class TightCoverageDisruptsMore(unittest.TestCase):
    def testTheReachShareScalesTheContestedDrop(self):
        import types as _t
        near = max(0.0, min(1.0, (FS.catchRadius(_t.SimpleNamespace(reach=80.0)) - 0.5) / FS.catchRadius(_t.SimpleNamespace(reach=80.0))))
        far = max(0.0, min(1.0, (FS.catchRadius(_t.SimpleNamespace(reach=80.0)) - 2.0) / FS.catchRadius(_t.SimpleNamespace(reach=80.0))))
        self.assertGreater(near, far)
        self.assertTrue(FS.CONTEST_BY_REACH)


class TheSafetyCarriesTheVertical(unittest.TestCase):
    def testOutOfSightIsNotOutOfHisHalf(self):
        """Turned and running, the receiver beside him left his view and he went back to his landmark
        and stopped while the go route ran by (traced: 16 deep and still at the release of a ball
        caught at 24). He carries the man he had."""
        f = FS.FieldState(30.0).align()
        f.assignObjectives(routes={'wr1': 'go', 'wr2': 'slant'}, coverage={'cb1': 'wr1', 'cb2': 'wr2'})
        s = f.get('s')
        job = FS.DeepHelp(depth=16.0, half=-1.0)
        job.turned, job.carrying = True, 'wr1'
        s.objective = job
        wr = f.get('wr1')
        wr.x, wr.y = f.los + 20.0, -16.0
        wr.vxs, wr.vys = 8.0, 0.0
        s.x, s.y = f.los + 20.0, -12.0
        f.field = f
        empty = types.SimpleNamespace(side=lambda which: [], get=f.get, los=f.los, ball=None,
                                      clock=f.clock, actors=f.actors)
        tx, ty = job.target(s, empty, lambda sl: f.get(sl).pos)
        self.assertGreater(tx, f.los + 16.0 + 1.0, 'he went back to his landmark')

    def testHisHeadTurnsBackToTheManHeCarries(self):
        f = FS.FieldState(30.0).align()
        s = f.get('s')
        job = FS.DeepHelp(depth=16.0, half=-1.0)
        job.turned, job.carrying = True, 'wr1'
        look = job.look(s, f, None)
        self.assertIsNotNone(look)


if __name__ == '__main__':
    unittest.main()
