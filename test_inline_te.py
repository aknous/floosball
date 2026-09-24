"""An inline tight end blocks from where he stands; only a backfield one leads.

Owner, 2026-09-24, from the viewer: *"it looks like the TE is always assigned to lead block, even
when they are lined up on the line. this seems to cause them to try a pull block, but they never
seem to get there. the TE needs a different intent when they are lined up on the line"*.
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _run(formation):
    f = FS.FieldState(lineOfScrimmage=25.0)
    f.align()
    f.assignRunObjectives(gap='B-right', formation=formation)
    return f


class HisJobFollowsWhereHeLinesUp(unittest.TestCase):
    def testInTheBackfieldTheBlockingBackLeads(self):
        # ⚠️ ELEVEN A SIDE (2026-09-24): the I's lead blocker is the blocking back, so the tight
        # end no longer leaves the line in any set.
        hb = _run('i').get('hb')
        self.assertIsInstance(FS.liveObjective(hb), FS.LeadBlock)

    def testOnTheLineHeBlocksTheEnd(self):
        for form in ('i', 'singleback', 'pistol', 'shotgun'):
            f = _run(form)
            job = FS.liveObjective(f.get('te'))
            self.assertIsInstance(job, FS.RunBlock, form)
            self.assertEqual(job.man, 'de', form)

    def testHeGetsToHimInsteadOfPullingAcross(self):
        f = _run('singleback')
        te = f.get('te')
        start = te.y
        while f.clock < 2.0 and te.engagedWith is None:
            f.step()
        self.assertEqual(te.engagedWith, 'de')
        self.assertLess(abs(te.y - start), 3.0, 'he blocks the man near him; he does not pull')

    def testReceiversStillStalk(self):
        f = _run('singleback')
        for wr in ('wr1', 'wr2'):
            self.assertIsInstance(FS.liveObjective(f.get(wr)), FS.LeadBlock)


if __name__ == '__main__':
    unittest.main()
