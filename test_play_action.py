"""Play-action: the line shows run while it protects, and the back and the passer sell the mesh (`FS.sellPlayAction`).

Owner, 2026-10-16: *"we should also add some plays like play action that make the QB roll out of the pocket, make it
something coaches call when the defense is blitzing often"*. This is the fake; the rollout and the call come after it.
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _field(pa):
    f = FS.FieldState(lineOfScrimmage=30.0)
    f.align()
    f.assignObjectives(routes={'wr1': 'post', 'wr2': 'dig', 'te': 'corner'}, dropDepth=7.0, playAction=pa,
                       expects='pass')
    return f


class TheFake(unittest.TestCase):
    def testTheLineShowsRunUntilTheFakeIsOver(self):
        f = _field(True)
        for sl in FS.OFFENSE_LINE:
            m = f.get(sl)
            self.assertEqual(m.shows, 'RunBlock')
            self.assertAlmostEqual(m.showsUntil, f.clock + FS.PLAY_ACTION_SECONDS)
        lb = f.get('lb')
        pic = FS.Picture(f, lb)
        pic.at = f.clock + FS.PLAY_ACTION_SECONDS + 0.05           # once the fake is over he is seen protecting
        self.assertNotEqual(pic._jobOf(f.get('ol3')), 'RunBlock')

    def testThePasserAndTheBackMeet(self):
        f = _field(True)
        qb, rb = f.get('qb'), f.get('rb') or f.get('hb')
        self.assertIsNotNone(qb.fakeTo)
        self.assertLess(qb.fakeTo[0], qb.x)                        # the mesh is behind where he took it
        if rb is not None:
            self.assertIsNotNone(getattr(rb, 'fakeTo', None))
        self.assertIsNotNone(FS.fakeFacing(f, qb))                 # he faces the back through the fake

    def testWithoutItNothingIsSold(self):
        f = _field(False)
        self.assertFalse(any(getattr(f.get(sl), 'shows', '') for sl in FS.OFFENSE_LINE))
        self.assertIsNone(getattr(f.get('qb'), 'fakeTo', None))


if __name__ == '__main__':
    unittest.main()
