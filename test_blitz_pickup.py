"""A back in protection takes the man nobody on the line has (owner, 2026-09-29: *"RB blitz pickup does
seem weak. I often see the RB totally whiff on picking up blocks"*)."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
from test_check_release import _passField


def _field():
    f = _passField(routes={'wr1': 'go', 'wr2': 'slant', 'te': 'dig'})
    f.step()
    return f


class TheBackPicksUpTheBlitzer(unittest.TestCase):
    def testACheckReleaseBackCanPutHisHandsOnAMan(self):
        f = _field()
        rb = f.get('rb')
        self.assertIsInstance(rb.objective, FS.CheckRelease)
        blitzer = f.get('dl5')
        blitzer.objective = FS.RushPasser()
        blitzer.unblocked = True                          # the play setup's declaration
        blitzer.engagedWith = None
        blitzer.x, blitzer.y = rb.x + 1.2, rb.y           # arriving at him
        blitzer.vxs, blitzer.vys = -5.0, 0.0
        f._resolveEngagements(FS.STEP_SECONDS)
        self.assertEqual(rb.engagedWith, 'dl5', 'the back let the blitzer run past him')

    def testHeLeavesALinemansManToTheLineman(self):
        f = _field()
        call = FS.passProtection(f)
        owner, man = next(iter(call.items()))
        self.assertIn(man, FS.claimedByTheLine(f))
        self.assertNotIn(man, FS.claimedByTheLine(f, owner), 'his own man is not somebody else\'s')

    def testALinemanWhoLostHisManFreesHimForTheBack(self):
        f = _field()
        call = FS.passProtection(f)
        owner, man = next(iter(call.items()))
        f._reengage[(owner, man)] = f.clock + 1.0         # he has just been beaten by him
        self.assertNotIn(man, FS.claimedByTheLine(f))


if __name__ == '__main__':
    unittest.main()
