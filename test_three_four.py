"""The 3-4 as a team's identity: the outside backers set the edge on a run, and the fourth rusher varies on a pass.

Owner, 2026-10-05: *"yes make those changes"* -- the outside backers set the edge rather than charging a gap, and the
fourth rusher is either outside backer or an inside backer, so protection has to account for all of them.
"""
import collections
import logging
import random
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS

COVER = {'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te', 'lb': 'rb'}


def _run(front='base34', technique=None):
    real = FS.frontShiftRead
    FS.frontShiftRead = lambda rng, instinct, toward: 0
    try:
        f = FS.FieldState(25.0).align(techniques=technique or {})
        f.assignRunObjectives(gap='B-right', expects='run', front=front, coverage=dict(COVER))
    finally:
        FS.frontShiftRead = real
    return f


def _pass(rush, coverage=None):
    f = FS.FieldState(25.0).align()
    f.assignObjectives(rush=rush, coverage=dict(coverage or COVER), expects='pass', front='base34',
                       rebalance=FS.OLB_SIDES + ('dl5', 'lb'))
    return f


class TheEdge(unittest.TestCase):
    def testBothOutsideBackersSetTheEdge(self):
        f = _run()
        for slot in FS.OLB_SIDES:
            job = f.get(slot).objective.runJob
            self.assertIsInstance(job, FS.EdgeFit, slot + ' sets the edge on a run')
        self.assertNotIsInstance(f.get('lb').objective.runJob, FS.EdgeFit,
                                 'an inside backer off the ball is not the edge')

    def testACoverageTechniqueDoesNotWalkHimOffTheLine(self):
        f = _run(technique={'de': 'off'})
        de = f.get('de')
        self.assertTrue(de.onTheLine, 'the front put him on the line; covering the tight end does not move him')


class TheRush(unittest.TestCase):
    def testTheFourthRusherVaries(self):
        f = FS.FieldState(25.0).align()
        rng = random.Random(3)
        got = collections.Counter(tuple(FS.variableRush(f, 'base34', 1, rng)) for _ in range(400))
        self.assertEqual(set(got), {('de',), ('dl3',), ('dl5',), ('lb',)})
        weak = 'dl3' if f.get('te').y < 0 else 'de'
        self.assertEqual(got.most_common(1)[0][0], (weak,), 'the weak-side backer is the usual rusher')

    def testWhoeverDropsTakesTheCoverage(self):
        f = _pass(rush=('dl1', 'dl4', 'dl2', 'de'))
        call = f.get('dl1').playCall
        self.assertNotIn('de', call.coverage, 'the rusher has no coverage job')
        self.assertIn('te', call.coverage.values(), 'somebody still has the tight end')
        for slot in ('dl3', 'dl5', 'lb'):
            self.assertIn(slot, call.coverage, slot + ' dropped and has a job')

    def testProtectionCountsEveryManOnTheLine(self):
        f = _pass(rush=('dl1', 'dl4', 'dl2', 'dl3'))
        self.assertIn('de', set(FS.passProtection(f).values()),
                      'a standing outside backer is a man the protection has to account for')


if __name__ == '__main__':
    unittest.main()
