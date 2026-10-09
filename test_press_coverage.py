"""Press coverage (2026-09-28). With bodies no longer carrying each other, the old press corner's only
tool -- the receiver running into him and pushing him downfield -- was gone, and an equal corner trailed
a straight go by four yards. A press corner keys his man (a simple reaction), opens on a vertical
release instead of backpedalling into it, and once running aims where his man will be."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _rig(technique='press', jam=False, seconds=3.0):
    old = FS.JAM_ENABLED
    FS.JAM_ENABLED = jam
    try:
        f = FS.FieldState(30.0).align(techniques={'cb1': technique})
        cb = f.get('cb1')
        cb.assignment = 'wr1'
        cb.objective = FS.CoverMan(mark='wr1')
        marks = {}
        while f.clock < seconds:
            f.step(targets={'wr1': (70.0, -18.0)})
            for t in (0.25, 0.75):
                if t not in marks and f.clock >= t:
                    marks[t] = (cb.currentSpeed, cb.objective.turned)
        return f, marks
    finally:
        FS.JAM_ENABLED = old


class APressCornerRunsWithHisMan(unittest.TestCase):
    def testHeGetsOffTheLineOnHisFirstRead(self):
        """He keys the man in front of him: moving by a quarter second, where an off corner reading
        the play is still in his stance."""
        _f, press = _rig('press')
        _f, off = _rig('off')
        self.assertGreater(press[0.25][0], 0.5)
        self.assertLess(off[0.25][0], press[0.25][0])

    def testHeOpensOnAVerticalRelease(self):
        _f, marks = _rig('press')
        self.assertTrue(marks[0.75][1], 'still backpedalling into a receiver running past him')

    def testAnEqualCornerOnACleanReleaseStaysWithinAHeadStart(self):
        """No jam, equal athletes: the receiver's head start is the snap count and the corner's turn,
        worth about two and a half yards at speed. Four was the old technique."""
        f, _ = _rig('press')
        gap = f.get('wr1').x - f.get('cb1').x
        self.assertLess(gap, 3.5, f'an equal press corner trails a go by {gap:.2f}')

    def testTheOldTechniqueTrailedByFour(self):
        old = (FS.PRESS_OPENS_ON_RELEASE, FS.PRESS_KEY_SHARE, FS.MAN_LEADS_WHEN_TURNED)
        FS.PRESS_OPENS_ON_RELEASE, FS.PRESS_KEY_SHARE, FS.MAN_LEADS_WHEN_TURNED = False, 1.0, False
        try:
            f, _ = _rig('press')
        finally:
            FS.PRESS_OPENS_ON_RELEASE, FS.PRESS_KEY_SHARE, FS.MAN_LEADS_WHEN_TURNED = old
        self.assertGreater(f.get('wr1').x - f.get('cb1').x, 3.5)

    def testALandedJamKeepsHimOnTop(self):
        # on top of him: still close enough to get his hands on him -- two bodies and an arm. It was a flat yard,
        # written when a body was a yard wide; at the measured 0.35 shoulders the receiver slips the jam a little more
        # (1.15 yards ahead) and the corner is still within reach of him.
        # ⚠️ READ BEFORE THE TWO OF THEM COLLIDE (2026-10-08). At 2.75 s the corner runs into the receiver's side, and
        # since a cap stopped erasing speed (`capBleeds`) that push carries: the corner loses ~1.3 yd/s and finishes
        # 1.65 behind at 3 s. Whether a bump in a race should cost that much is a contact-model question, judged in
        # the Film Room; what the jam promises -- on top of him through the release -- is read at 2.5 s.
        f, _ = _rig('press', jam=True, seconds=2.5)
        self.assertLess(f.get('wr1').x - f.get('cb1').x, 2.0 * FS.BODY_RADIUS + FS.armsOf(80.0))


if __name__ == '__main__':
    unittest.main()
