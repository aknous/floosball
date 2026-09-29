"""A quarterback who tucks it reads the open field from the tuck, and his line keeps blocking (owner,
Film Room 1049: *"plenty of open space in front ... instead they just stretched to the sideline"*; 1083 /
1139: *"ideal situations to break to the sideline instead of cutting upfield"*)."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


class HeReadsTheGroundFromTheTuck(unittest.TestCase):
    def _heading(self, who):
        f = FS.FieldState(30.0).align()
        m = f.get(who)
        m.x, m.y = f.los - 2.0, 9.0
        f.ballCarrier = who
        old = FS._steerForGround
        FS._steerForGround = lambda *a, **k: 'ground'
        try:
            return FS.steerCarrier(f, m)
        finally:
            FS._steerForGround = old

    def testAQuarterbackBehindTheLineMakesTheOpenFieldRead(self):
        self.assertEqual(self._heading('qb'), 'ground')

    def testABackBehindTheLineStillReadsTheBackfield(self):
        self.assertNotEqual(self._heading('rb'), 'ground')


class TheLineKeepsBlockingWhenHeTucksIt(unittest.TestCase):
    def testAnEngagedProtectorKeepsHisManAndAFreeOneLeads(self):
        f = FS.FieldState(30.0).align()
        f.assignObjectives()
        held, free = f.get('ol2'), f.get('ol4')
        man = f.get('dl2')
        held.objective, free.objective = FS.PassBlock(), FS.PassBlock()
        held.engagedWith, man.engagedWith = man.slot, held.slot
        free.engagedWith = None
        q = f.get('qb')
        q.x = f.los - 3.0
        f.assignCarryObjectives('qb', plaster=True)
        self.assertIsInstance(FS.liveObjective(held), FS.PassBlock, 'he walked off his man at the tuck')
        self.assertEqual(held.engagedWith, man.slot)
        self.assertIsInstance(FS.liveObjective(free), FS.LeadBlock)


if __name__ == '__main__':
    unittest.main()
