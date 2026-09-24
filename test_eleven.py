"""Eleven a side: a blocking back who only blocks, and a second safety.

Owner, 2026-09-24: *"lets try 11 on 11. for adding a player to offense, it should always only be a
blocker, never a skill player that can catch passes or run the ball."* Both new men are nameless,
like the lines -- no name, no stats, no card.
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _run(formation, gap='B-right'):
    f = FS.FieldState(lineOfScrimmage=25.0).align()
    f.assignRunObjectives(gap=gap, formation=formation)
    return f


class ElevenASide(unittest.TestCase):
    def testElevenEachWay(self):
        f = FS.FieldState(25.0).align()
        self.assertEqual(11, len(f.side(FS.OFFENSE)))
        self.assertEqual(11, len(f.side(FS.DEFENSE)))

    def testTheNewMenAreNameless(self):
        self.assertIn('hb', FS.ANONYMOUS)
        self.assertIn('s2', FS.ANONYMOUS)


class TheBlockingBackOnlyBlocks(unittest.TestCase):
    def testHeNeverRunsARouteEvenIfOneIsCalled(self):
        f = FS.FieldState(25.0).align()
        f.assignObjectives(routes={'wr1': 'go', 'hb': 'flat'})
        self.assertNotIsInstance(FS.liveObjective(f.get('hb')), FS.RunRoute)

    def testOnAPassHeProtects(self):
        f = FS.FieldState(25.0).align()
        f.assignObjectives(routes={'wr1': 'go', 'wr2': 'go'})
        self.assertIsInstance(FS.liveObjective(f.get('hb')), FS.ProtectPocket)

    def testInTheIHeLeadsAndTheTightEndStaysOnTheEnd(self):
        f = _run('i')
        self.assertIsInstance(FS.liveObjective(f.get('hb')), FS.LeadBlock)
        te = FS.liveObjective(f.get('te'))
        self.assertIsInstance(te, FS.RunBlock)
        self.assertEqual('de', te.man)

    def testOnTheLineHeTakesTheLinebackerOverHim(self):
        for form in ('singleback', 'pistol', 'shotgun'):
            job = FS.liveObjective(_run(form).get('hb'))
            self.assertIsInstance(job, FS.RunBlock, form)
            self.assertEqual('lb', job.man, form)


class TwoDeep(unittest.TestCase):
    def testOnAPassEachSafetyTakesAHalf(self):
        f = FS.FieldState(25.0).align()
        f.assignObjectives(routes={'wr1': 'go', 'wr2': 'go'})
        halves = {s: FS.liveObjective(f.get(s)).half for s in ('s', 's2')}
        self.assertEqual({-1.0, 1.0}, set(halves.values()), halves)

    def testASafetyStaysInHisHalf(self):
        f = FS.FieldState(25.0).align()
        f.assignObjectives(routes={'wr1': 'go', 'wr2': 'go'})
        for _ in range(3):
            f.advance()
        s, s2 = f.get('s'), f.get('s2')
        self.assertLess(s.y, 0.0)
        self.assertGreater(s2.y, 0.0)

    def testOnARunBothAreTheLastLine(self):
        f = _run('i')
        for s in ('s', 's2'):
            job = FS.liveObjective(f.get(s))
            self.assertIsInstance(job, FS.LastLine, s)
            self.assertTrue(job.onRead, s)


class TheOffBallLinebackerReads(unittest.TestCase):
    def testDl5ReadsTheRunLikeTheOtherTwo(self):
        f = _run('shotgun')
        for s in ('de', 'lb', 'dl5'):
            self.assertIsInstance(FS.liveObjective(f.get(s)), FS.LastLine, s)


if __name__ == '__main__':
    unittest.main()
