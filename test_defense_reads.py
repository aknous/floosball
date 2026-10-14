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
        job = f.get('s').objective.posture
        # the deep help, old or skill (`football_skills.CoverDeep` over a lane shows itself as `DeepHelp`)
        self.assertTrue(isinstance(job, FS.DeepHelp) or getattr(job, 'looksLike', None) == 'DeepHelp', job)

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


class ACounterShowsTheOtherWay(unittest.TestCase):
    def _counter(self, gap='C-right'):
        f = FS.FieldState(25.0).align()
        f.assignRunObjectives(gap=gap, concept='counter', expects='run',
                              coverage=dict(COVER), rush=FS.DEFENSE_LINE[:4])
        return f

    def testTheBacksFirstStepsGoTheWrongWay(self):
        f = self._counter('C-right')
        rb = f.get('rb')
        y0 = rb.y
        for _ in range(10):
            f.step()
        self.assertLess(rb.y, y0, 'the back never showed the other side')

    def testTheBacksideGuardPullsBehindTheLine(self):
        f = self._counter('C-right')
        g = f.get(FS.counterPuller('C-right'))
        self.assertIsInstance(g.objective, FS.LeadBlock)
        self.assertTrue(g.objective.pull)
        deepest = 0.0
        for _ in range(20):                              # 1.25s: a pull takes about a second
            f.step()
            deepest = min(deepest, g.x - f.los)
        self.assertLess(deepest, -0.5, 'he went forward instead of pulling behind his line')
        self.assertGreater(g.y, 0.0, 'he never got across to the play side')

    def testTheSlantReadKeysTheFlow(self):
        """The linebacker reads the backfield's flow, which is what a counter lies about: with no
        rng his read is always right about what he sees, so he slants to the FAKE side."""
        f = self._counter('C-right')
        self.assertLess(f.get('lb').playCall.shift, 0)

    def testTheBacksideEndIsHingedNotLeft(self):
        """The backside tight end takes the end over him: left to nobody, that end read run and
        ran the cutback down (1.99 ypc against 3.27 with the hinge, same plays)."""
        f = FS.FieldState(25.0).align()
        f.assignRunObjectives(gap='C-right', concept='counter', expects='run',
                              coverage=dict(COVER), rush=FS.DEFENSE_LINE[:4], formation='pro')
        te = f.get('te')                     # the pro set's tight end is on the left: the backside
        man = FS.liveObjective(te).man
        self.assertIn(man, FS.DEFENSE_LINE, 'the backside tight end climbed instead of hinging')


class ABackerFitsAndSheds(unittest.TestCase):
    def testHisRunJobIsAGapFit(self):
        f = _run('run')
        job = f.get('dl5').objective.runJob
        self.assertIsInstance(job, FS.FitGap)
        self.assertAlmostEqual(job.laneY, FS.frontGapY(f.get('dl5').frontGap))

    def testEngagedHeWorksRoundTheBlockerNotIntoHim(self):
        """A block breaks only while he is working PAST his blocker (`pressingInto`); aimed straight
        at a gap the blocker stands in, a backer never got the chance."""
        f = _run('run')
        lb, ol = f.get('dl5'), f.get('ol2')
        job = FS.FitGap(laneY=lb.y, home=lb.frontGap)
        lb.objective = job
        ol.x, ol.y = lb.x - 1.0, lb.y                    # the blocker squarely between him and the line
        lb.engagedWith, ol.engagedWith = ol.slot, lb.slot
        f.get('rb').x, f.get('rb').y = f.los - 1.0, lb.y + 4.0
        f.ballCarrier = 'rb'
        at = lambda s: f.get(s).pos
        tx, ty = job.target(lb, f, at)
        away = ((tx - lb.x) * (ol.x - lb.x) + (ty - lb.y) * (ol.y - lb.y))
        straight = (FS.GAPS['B-right'], None)
        self.assertGreater(abs(ty - lb.y), 0.5, 'he aimed straight through the man on him')
        self.assertGreater(ty - lb.y, 0.0, 'he went round on the wrong side of the ball')


class HowFarHeChasesTheFlow(unittest.TestCase):
    def _fit(self, home, backY, vy, discipline):
        f = _run('run')
        lb = f.get('dl5')
        lb.discipline = discipline
        job = FS.FitGap(laneY=FS.frontGapY(home), home=home)
        back = f.get('rb')
        back.y, back.vys = backY, vy
        real = FS.FLOW_COMMIT_BY_TRAIT
        FS.FLOW_COMMIT_BY_TRAIT = True
        try:
            job._fit(lb, f)
        finally:
            FS.FLOW_COMMIT_BY_TRAIT = real
        return job.laneY

    def testADisciplinedBackerScrapesOneGap(self):
        self.assertAlmostEqual(self._fit('C-left', 1.0, 3.0, 100.0), FS.frontGapY('B-left'))

    def testARecklessOneGoesOverTheTopOfTheBall(self):
        """Not one more gap: two gaps toward the flow from the play side is still between the back
        and the hole, which is where a counter goes."""
        y = self._fit('C-left', 1.0, 3.0, 60.0)
        self.assertGreater(y, 1.0, 'he stopped short of the ball')

    def testTheDecisionNeverDrawsFromThePlaysRng(self):
        """One extra draw from the play's rng re-deals the rest of the play (measured: counter ypc
        3.34 -> 1.99 with nothing else changed), so a personal decision has its own stream."""
        import random
        rng = random.Random(7)
        f = FS.FieldState(25.0, rng=rng)
        before = rng.getstate()
        a = FS.sideRandom(f, 'dl5', 'flow').random()
        b = FS.sideRandom(f, 'dl5', 'flow').random()
        self.assertEqual(rng.getstate(), before)
        self.assertEqual(a, b, 'the same decision is the same draw')
        self.assertNotEqual(a, FS.sideRandom(f, 'lb', 'flow').random())


if __name__ == '__main__':
    unittest.main()
