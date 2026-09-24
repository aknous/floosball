"""The lead blocker lines up where his job is.

⚠️ A BLOCKER EIGHT YARDS FROM HIS ASSIGNMENT AT THE SNAP LOOKS LIKE A BLOCKER WHO QUITS
(owner, 2026-09-07: *"the TE is supposed to be the lead blocker, but it abandons the runner
immediately"*). He was not quitting. `assignRunObjectives` aligned him on the CALLED gap while
giving him a `LeadBlock` aim at the perimeter, so on a sweep he set at y=+0.6 with his work at
y=+9.0 and the first thing he could possibly do was leave. Measured, he engaged somebody on
10.2% of ticks; aligned to the play side, 35.1%.

⚠️ THE ALIGNMENT IS PART OF THE PLAY CALL, WHICH IS WHY THE FIX BELONGS HERE AND NOT IN THE
OBJECTIVE. `LeadBlock` was doing its job correctly the whole time -- it was being asked to do it
from the wrong side of the formation.
"""
import unittest

import field_state as FS


class TheLeadBlockerAlignsToHisWork(unittest.TestCase):

    def _te(self, concept, gap='C-right'):
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.align()
        f.assignRunObjectives(gap=gap, concept=concept)
        return f, f.get('hb')   # the I's lead blocker: the blocking back since eleven a side

    def testInsideRunSetsHimOnTheCalledGap(self):
        _f, te = self._te('inside')
        self.assertAlmostEqual(te.y, FS.GAPS['C-right'] * FS.LEAD_BACK_GAP_SHARE, places=6,
                               msg='an inside run leads through the hole that was called')

    def testSweepSetsHimOnThePlaySide(self):
        _f, te = self._te('sweep')
        self.assertGreater(te.y, 3.0, 'on a sweep he sets to the perimeter, not to the called gap')

    def testHeStartsOnTheSameSideOfTheBallAsHisAssignment(self):
        """The bug in one assertion: aim and alignment pointed different ways."""
        for concept in ('inside', 'sweep'):
            with self.subTest(concept=concept):
                _f, te = self._te(concept)
                aim = te.objective.gapY
                self.assertGreaterEqual(te.y * aim, 0.0,
                                        f'{concept}: he lines up at {te.y:+.1f} to block {aim:+.1f}')

    def testHeIsNeverFartherFromHisAimThanTheCarrierIs(self):
        """He is the LEAD blocker: he cannot start behind the man he is leading."""
        f, te = self._te('sweep')
        rb = f.get('rb')
        self.assertLessEqual(abs(te.y - te.objective.gapY), abs(rb.y - te.objective.gapY),
                             'the lead blocker started farther from the perimeter than the back')

    def testTheDepthIsUnchangedByTheConcept(self):
        """Only his LATERAL alignment follows the call; he still sets ahead of the carrier."""
        fi, ti = self._te('inside')
        fs, ts = self._te('sweep')
        self.assertAlmostEqual(ti.x, ts.x, places=6)
        self.assertLess(ti.x, fi.los, 'he sets behind the line of scrimmage')


if __name__ == '__main__':
    unittest.main()


class TheBlockerGetsBetweenHisManAndTheBall(unittest.TestCase):
    """⚠️ AIMING PAST A MAN IS NOT BLOCKING HIM (owner, 2026-09-08: *"it looks like the
    receivers blow right by the corners"*, and *"the tight end should lead the runner and block
    the first unblocked defender that is in the way"*).

    `LeadBlock` aimed a body PAST his man and away from the called gap, which is a DRIVE aim and
    is right only for a defender coming AT the hole. On a sweep the corner runs downhill inside
    while the receiver was sent outside and four yards beyond him, so the two crossed without
    ever meeting: measured over 200 sweeps the force defender was blocked on **0%** of them
    while making **91%** of the tackles, and the tight end spent every play sealing a linebacker
    the ball never reached.
    """

    def setUp(self):
        self.wasFlag = FS.BLOCK_AS_IMPEDIMENT
        FS.BLOCK_AS_IMPEDIMENT = True

    def tearDown(self):
        FS.BLOCK_AS_IMPEDIMENT = self.wasFlag

    def _sweep(self):
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.align()
        f.assignRunObjectives(gap='C-right', concept='sweep')
        return f

    def testHeAimsBetweenHisManAndTheCarrier(self):
        f = self._sweep()
        te = f.get('hb')
        te.objective.committed = 'cb2'
        d, rb = f.get('cb2'), f.get('rb')
        aim = te.objective.target(te, f, lambda s: f.actors[s].pos)
        self.assertIsNotNone(aim)
        # the aim must lie on the carrier's side of the defender, not beyond him
        toCarrier = (rb.x - d.x, rb.y - d.y)
        toAim = (aim[0] - d.x, aim[1] - d.y)
        self.assertGreater(toCarrier[0] * toAim[0] + toCarrier[1] * toAim[1], 0.0,
                           'the blocker aimed away from the ball, so his man runs to it')

    def testTheForceDefenderActuallyGetsBlocked(self):
        """The end-to-end version: run sweeps and check the edge man is accounted for."""
        import initiative as I
        import random
        blocked = 0
        rng = random.Random(4)
        for _ in range(25):
            f = self._sweep()
            for _ in range(10):
                f.advance()
                if f.get('cb2').engagedWith:
                    blocked += 1
                    break
        self.assertGreater(blocked, 12, f'the force defender was blocked on only {blocked}/25')

    def testInTheWayIsAboutThePathNotAPoint(self):
        """⚠️ THE PATH COMES FROM THE CALL, NOT FROM THE CARRIER'S HEAD. `carrierHeading` used
        to read the carrier's OBJECTIVE to learn the concept -- one player reaching into another
        to find out where he meant to go. A blocker knows because he was in the huddle, so the
        call is passed in; without it the heading falls back to motion, which at the snap is
        nothing, and every defender correctly reads as not-in-the-way."""
        f = self._sweep()
        rb = f.get('rb')
        call = f.get('hb').playCall
        # the corner the sweep is running at is on the path; the backside corner is not
        self.assertIsNotNone(FS.inTheWay(f, rb, f.get('cb2'), call))
        self.assertIsNone(FS.inTheWay(f, rb, f.get('cb1'), call),
                          'the backside corner is not in the way of a play going the other way')
        self.assertIsNone(FS.inTheWay(f, rb, f.get('cb2')),
                          'with no call and no motion, nobody should read as being in the way')


class ACornerHasToGuess(unittest.TestCase):
    """⚠️ THE DEFENSE WAS TOLD THE PLAY CALL (owner, 2026-09-08: *"corners are supposed to cover
    their receivers because they have to assume its a pass play every play... the corners
    immediately break to the runner"*).

    `assignRunObjectives` handed every off-ball defender a RUN job at the snap, which is perfect
    information about the one thing a defense most has to guess. `ReadRun` makes him cover until
    he reads it. It ships OFF -- see the constant -- because the rest of the defense cannot yet
    absorb the delay, but the mechanism is built and measured.
    """

    def _field(self, read):
        was = FS.RUN_READ_ENABLED
        FS.RUN_READ_ENABLED = read
        try:
            f = FS.FieldState(lineOfScrimmage=25.0)
            f.align()
            f.assignRunObjectives(gap='C-right', concept='inside')
            return f
        finally:
            FS.RUN_READ_ENABLED = was

    def testWithTheReadOnHeStartsInCoverage(self):
        f = self._field(True)
        cb = f.get('cb2')
        self.assertIsInstance(cb.objective, FS.ReadRun)
        live = cb.objective._live(cb, f)
        self.assertIsInstance(live, FS.CoverMan, 'he plays pass until he reads run')

    def testHeGetsToTheRunJobOnceHeHasRead(self):
        f = self._field(True)
        cb = f.get('cb2')
        cb.objective._live(cb, f)           # he looks once, which starts his read clock
        self.assertIsNotNone(cb.objective.readAt)
        f.clock = cb.objective.readAt + 0.01
        self.assertNotIsInstance(cb.objective._live(cb, f), FS.CoverMan)

    def testAWiderCornerReadsItLater(self):
        """Alignment is the situation; instinct is the attribute."""
        f = self._field(True)
        near, far = f.get('cb2'), f.get('cb1')   # cb1 aligns wider
        self.assertGreater(abs(far.y), abs(near.y))
        self.assertGreater(FS.runReadSeconds(far, 0.0), FS.runReadSeconds(near, 0.0))

    def testInstinctBeatsAlignment(self):
        f = self._field(True)
        cb = f.get('cb2')
        cb.instinct = 100.0
        fast = FS.runReadSeconds(cb, 0.0)
        cb.instinct = 60.0
        self.assertGreater(FS.runReadSeconds(cb, 0.0), fast)

    def testOffByDefaultTheCornerHasHisRunJobAtTheSnap(self):
        f = self._field(False)
        self.assertNotIsInstance(f.get('cb2').objective, FS.ReadRun)
