"""The defense calls its own play and reads the offense's; it is never told it.

Owner, 2026-09-26: *"misdirection and fooling the defense may help"* and *"I think the cheat was
coming in as a defensive play call, anticipating what they think the offense would do"*. Verified:
it was not -- `DefenseCall(expects='run')` was written by the function that builds the OFFENCE's
run call, on every run. The defense now guesses from the situation (the harness's
`defenseExpects`) and every defender reads (`ReadPlay`).
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS

COVER = {'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te', 'lb': 'rb'}


def _run(expects, gap='B-right'):
    real = FS.frontShiftRead
    FS.frontShiftRead = lambda rng, instinct, toward: 0
    try:
        f = FS.FieldState(25.0).align()
        f.assignRunObjectives(gap=gap, expects=expects, coverage=dict(COVER),
                              rush=FS.DEFENSE_LINE[:4])
    finally:
        FS.frontShiftRead = real
    return f


class TheCallIsTheDefensesOwn(unittest.TestCase):
    def testTheCallerDecidesWhatTheDefenseExpects(self):
        f = _run('pass')
        call = f.get('lb').playCall
        self.assertEqual(call.expects, 'pass')
        self.assertTrue(call.reads)

    def testAFixtureWithNoCallKeepsTheOldRunDefense(self):
        f = FS.FieldState(25.0).align()
        f.assignRunObjectives(gap='B-right')
        call = f.get('lb').playCall
        self.assertEqual((call.expects, call.reads), ('run', False))


class APassCallStartsInPassPosture(unittest.TestCase):
    def testTheUnassignedBackerDropsToAHook(self):
        f = _run('pass')
        job = f.get('dl5').objective
        self.assertIsInstance(job, FS.ReadPlay)
        self.assertIsInstance(job.posture, FS.CoverZone, 'a man with no pass assignment chased the ball')

    def testTheManOnTheBackReadsTheBack(self):
        f = _run('pass')
        self.assertIsInstance(f.get('lb').objective.posture, FS.ReadStance)

    def testTheSafetiesPlayDeep(self):
        f = _run('pass')
        self.assertIsInstance(f.get('s').objective.posture, FS.DeepHelp)

    def testARunCallHoldsAndReads(self):
        f = _run('run')
        self.assertIsInstance(f.get('dl5').objective.posture, FS.ReadStance)


class HeReadsThePlayAndChangesHisMind(unittest.TestCase):
    def testAHandoffIsReadAsARun(self):
        f = _run('pass')
        f.ballCarrier = 'rb'
        self.assertEqual(FS.playTell(f.get('dl5'), f), 'run')

    def testAPassReadSwitchesToTheRunOneReactionAfterTheHandoff(self):
        f = _run('pass')
        d = f.get('dl5')
        job = d.objective
        job.readAs = 'pass'
        job.current = job.passJob
        f.ballCarrier = 'rb'
        job._live(d, f)
        self.assertIs(job.current, job.passJob, 'he read it the instant it happened')
        f.clock += FS.runReadSeconds(d, f.get('rb').y) + 0.01
        job._live(d, f)
        self.assertIs(job.current, job.runJob)

    def testALineShowingPassReadsAsPass(self):
        """What makes a draw possible: the blockers are read through his picture, so a line
        SHOWING pass protection is pass protection to a man who buys it."""
        f = _run('run')
        for s in FS.OFFENSE_LINE:
            f.get(s).shows = 'PassBlock'
        real = FS.seesThrough
        FS.seesThrough = lambda viewer, target, at: False
        try:
            pic = FS.Picture(f, f.get('dl5'))
            self.assertEqual(FS.playTell(f.get('dl5'), pic), 'pass')
        finally:
            FS.seesThrough = real



class ADrawIsAPassUntilTheHandoff(unittest.TestCase):
    def _draw(self):
        real = FS.frontShiftRead
        FS.frontShiftRead = lambda rng, instinct, toward: 0
        try:
            f = FS.FieldState(25.0).align()
            f.assignRunObjectives(gap='B-right', concept='draw', expects='run',
                                  coverage=dict(COVER), rush=FS.DEFENSE_LINE[:4])
        finally:
            FS.frontShiftRead = real
        return f

    def testTheLinePassSetsUntilTheHandoff(self):
        f = self._draw()
        ol = f.get('ol3')
        self.assertIsInstance(ol.objective, FS.DrawBlock)
        self.assertIsInstance(FS.liveObjective(ol), FS.PassBlock)
        f.ballCarrier = 'rb'
        ol.objective._live(ol, f)
        self.assertIsInstance(FS.liveObjective(ol), FS.RunBlock)

    def testTheBackShowsProtectionAndTheExchangeIsAtThePassDrop(self):
        f = self._draw()
        rb, qb = f.get('rb'), f.get('qb')
        self.assertEqual(rb.shows, 'ProtectPocket')
        self.assertLessEqual(qb.objective.stand[0], f.los - rb.playCall.dropDepth + 0.3)
        f.giveBall('rb')
        self.assertEqual(rb.shows, '', 'having the ball ends the disguise')

    def testTheDefenseReadsPassOffIt(self):
        f = self._draw()
        self.assertEqual(FS.playTell(f.get('dl5'), f), 'pass')


if __name__ == '__main__':
    unittest.main()
