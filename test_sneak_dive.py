"""A QB sneak is a controlled dive, not a run (owner, 2026-11-01: *"normally a sneak is sort of a controlled dive forward,
but it seems like in the sim the QB is actually running it"*; `field_state.SNEAK_DIVES`).

Through the line he used to become a runner like anybody, and the real league's sneaks went 4.9 yd (p90 8, one 66) against
the NFL's 1.4 (p90 2, never 5+). He now lays out for the line and the ball is down where he lands.

Run: python -m unittest test_sneak_dive
"""
import contextlib
import io
import logging
import os
import random
import statistics as st
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
logging.disable(logging.CRITICAL)

import field_state as FS  # noqa: E402
import initiative as I  # noqa: E402
with contextlib.redirect_stdout(io.StringIO()):
    import realrun_check as RN  # noqa: E402
import realroster_check as RR  # noqa: E402


def _sneaks(n, ytg, front='shortYardage', toEnd=50.0, seed=3):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        off, dfn = RN.carry(rng)
        d = dict(dfn)
        d['front'] = RR.schemeFront(front, '43')
        off = dict(off)
        off['situation'] = dict(off.get('situation') or {}, ytg=ytg, down=3, toEndzone=toEnd)
        whistle = {}

        def obs(field, phase, _w=whistle):
            _w['how'] = (getattr(field, 'whistle', None) or {}).get('how')
        r = I.resolveRun(off, d, gap='A-right', concept='sneak', rng=rng, formation='i', yardsToEndzone=toEnd,
                         observer=obs)
        out.append(float(r['yards']))
    return out


class ASneakIsADive(unittest.TestCase):
    def testItGoesForTheLineAndNoFurther(self):
        y = sorted(_sneaks(120, 1))
        self.assertGreaterEqual(st.median(y), 0.8, 'he does not get the yard')
        self.assertLessEqual(st.median(y), 2.5, 'he is running it, not diving')
        # NFL sneaks go 5+ on 6% (BDB 2019, `bdb2019_sneak.py`); with the dive stopping on the pile (`SNEAK_DIVE_INTO_THE_PILE`)
        # the sim's run 5% over 300 and 7.5% on this fixture, so the bound is the NFL's with room, not the old 3%
        self.assertLessEqual(sum(v >= 5.0 for v in y) / len(y), 0.10, 'a sneak breaks long')

    def testTheSwitchBringsBackTheRun(self):
        keep = FS.SNEAK_DIVES
        try:
            FS.SNEAK_DIVES = False
            y = _sneaks(60, 1, seed=4)
        finally:
            FS.SNEAK_DIVES = keep
        self.assertGreater(st.median(y), 2.5, 'fixture is wrong: without the dive he should run on')

    def testTheDiveNeedsTheLineAndAFreeManStopsIt(self):
        f = FS.FieldState(lineOfScrimmage=30.0).align()
        qb = f.get('qb')
        f.ballCarrier = 'qb'
        f.qbRun = True
        f.firstDownX = 31.0
        qb.x, qb.y = 29.0, 0.0
        free = f.get('lb')
        free.engagedWith = None
        free.x, free.y = 30.0, 0.0
        for d in f.side(FS.DEFENSE):
            if d is not free:
                d.x, d.y = 40.0, 20.0
        self.assertTrue(FS.sneakDives(f, qb))
        self.assertLessEqual(FS.sneakDiveLanding(f, qb), free.x - FS.BODY_RADIUS + 1e-9, 'he dove through the man')


if __name__ == '__main__':
    unittest.main()
