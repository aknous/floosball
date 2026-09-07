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
        return f, f.get('te')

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
