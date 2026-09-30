"""With one deep safety he is the last line (2026-09-30). The second safety rolled down into the box on a run
read, and the lone deep man then took the alley -- `all()` of an empty list is True -- filled to five yards,
and a back who bounced outside ran past him with nobody behind the play."""
import logging
import types
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _field(deepSafeties):
    f = FS.FieldState(30.0).align()
    for slot in ('s', 's2'):
        f.get(slot).objective = FS.LastLine(depth=FS.LAST_LINE_HOLD, onRead=True) if slot in deepSafeties else None
    return f


class ALoneDeepManIsThePost(unittest.TestCase):
    def testAloneHeKeepsHisDepth(self):
        f = _field(('s',))
        job = f.get('s').objective
        self.assertFalse(job._alley(f.get('s'), f, 0.0))
        self.assertEqual(job.role, 'post')

    def testTwoDeepStillSplitTheRun(self):
        f = _field(('s', 's2'))
        roles = []
        for slot in ('s', 's2'):
            job = f.get(slot).objective
            job._alley(f.get(slot), f, f.get('s').y)      # the ball on s's side
            roles.append(job.role)
        self.assertEqual(sorted(roles), ['alley', 'post'])

    def testWithoutTheRuleHeTookTheAlley(self):
        old = FS.LONE_SAFETY_IS_POST
        FS.LONE_SAFETY_IS_POST = False
        try:
            f = _field(('s',))
            job = f.get('s').objective
            self.assertTrue(job._alley(f.get('s'), f, 0.0))
        finally:
            FS.LONE_SAFETY_IS_POST = old


if __name__ == '__main__':
    unittest.main()
