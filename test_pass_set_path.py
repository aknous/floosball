"""A pass blocker sets in his man's lane, as deep as he can still beat him there, with his man on his
outside shoulder (owner, Film Room 1343 and 1095: *"it just seems like the OL1 and OL2 dont make a
decision on how to block. looks like OL2 gets in front of DL2 but doesnt seem to engage them"*)."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
from test_check_release import _passField


def _setUp(manAt, qbDepth=5.0, blocker=('ol2', -2.2), man='dl2', edge=False):
    """A lineman at the snap (the left guard unless told), his man put at `manAt` (downfield, width)
    from the line, standing."""
    f = _passField(checkRelease=(), routes={'wr1': 'go', 'wr2': 'slant', 'te': 'dig'})
    g, d, q = f.get(blocker[0]), f.get(man), f.get('qb')
    g.x, g.y = f.los, blocker[1]
    d.x, d.y = f.los + manAt[0], manAt[1]
    q.x, q.y = f.los - qbDepth, 0.0
    for m in (g, d):
        m.vxs = m.vys = m.currentSpeed = 0.0
    spot = FS.raceToHisPath(g, d, lambda s: f.get(s).pos, q.pos, edge=edge)
    return f, g, d, spot


class HeSetsInHisMansLane(unittest.TestCase):
    def testAgainstAThreeTechniqueHeGoesOutNotIn(self):
        # the straight line to the passer runs INSIDE the guard; the 3-technique comes upfield outside
        f, g, d, spot = _setUp((2.1, -2.7))
        self.assertIsNotNone(spot)
        self.assertLess(spot[1], g.y, 'he stepped inside, away from the lane his man will use')

    def testHeGivesGround(self):
        f, g, d, spot = _setUp((2.1, -2.7))
        self.assertLessEqual(spot[0], g.x, 'a pass set does not step up past where he stands')
        self.assertLess(spot[0], g.x - 0.5, 'and it is a set, not a stand at the line')

    def testHisManStaysOnHisOutsideShoulder(self):
        f, g, d, spot = _setUp((2.1, -2.7))
        self.assertGreater(spot[1], d.y, 'set on the man\'s own line, the passer\'s side is open')

    def testAWideEndGetsAVerticalSetInHisLane(self):
        # the tackle against an end whose path runs wide of the pocket: he kicks back toward the
        # passer's depth in the end's lane, not across to the ring
        f, g, d, spot = _setUp((2.0, -6.0), blocker=('ol1', -4.5), man='dl1', edge=True)
        self.assertIsNotNone(spot)
        self.assertLess(spot[0], g.x - 2.0)
        self.assertLess(spot[1], g.y, 'he kicked inside, away from the end\'s lane')

    def testAManHeCannotBeatToHisLaneIsLeftToTheRing(self):
        f, g, d, spot = _setUp((1.0, -6.5))
        self.assertIsNone(spot)


if __name__ == '__main__':
    unittest.main()
