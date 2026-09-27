"""Past the line a carrier takes the most GROUND before contact, not the safest way.

Owner, 2026-09-26, plays 1034 and 1170: *"the runner gets to the second level and runs towards the
sideline when they could have cut upfield way sooner"*. The danger mask scored a direction by
whether a defender could reach its endpoint, so a clean path along the sideline beat a contested
one up the field. Measured on 1034: 3 yards downfield for 14 across in 1.75 seconds.
"""
import logging
import math
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _openField():
    f = FS.FieldState(25.0).align()
    f.assignRunObjectives(gap='B-right')
    rb = f.get('rb')
    rb.x, rb.y = f.los + 4.6, 8.3                 # through the line, right of the ball (play 1034)
    rb.vx, rb.vy = 3.0, 6.0                       # already drifting to the sideline
    f.giveBall('rb')
    for d in f.side(FS.DEFENSE):                  # everyone out of the way ...
        d.x, d.y, d.engagedWith = f.los - 20.0, -20.0, None
    s2, s = f.get('s2'), f.get('s')
    s2.x, s2.y = rb.x + 1.4, rb.y - 2.4           # ... but one pursuer just inside him
    s.x, s.y = rb.x + 7.7, rb.y - 6.1             # and a safety ahead and inside
    return f, rb


class HeTakesGroundNotSafety(unittest.TestCase):
    def testHeAnglesUpfieldRatherThanRunningAtTheSideline(self):
        f, rb = _openField()
        horizon = FS.STEER_LOOKAHEAD
        lo, hi = FS.sidelines(f)
        ux, uy = FS._steerForGround(f, rb, horizon, lo, hi, prefer=None)
        angle = math.degrees(math.atan2(uy, ux))
        self.assertLess(angle, 60.0, f'he ran {angle:.0f} degrees off straight -- at the sideline')

    def testAHeadingThatGivesUpGroundIsNotKept(self):
        f, rb = _openField()
        lo, hi = FS.sidelines(f)
        flat = (math.cos(math.radians(77)), math.sin(math.radians(77)))
        ux, uy = FS._steerForGround(f, rb, FS.STEER_LOOKAHEAD, lo, hi, prefer=flat)
        self.assertNotEqual((round(ux, 3), round(uy, 3)), (round(flat[0], 3), round(flat[1], 3)))

    def testWithNobodyNearHeGoesStraight(self):
        f, rb = _openField()
        for d in f.side(FS.DEFENSE):
            d.x, d.y = f.los - 20.0, -20.0
        lo, hi = FS.sidelines(f)
        self.assertEqual(FS._steerForGround(f, rb, FS.STEER_LOOKAHEAD, lo, hi, prefer=None), (1.0, 0.0))

    def testContactTimeIsWhereTheyMeet(self):
        # carrier 10 yards in front of a defender running straight at him, closing at 8 + 6 yd/s
        t = FS._contactTime(10.0, 0.0, -1.0, 0.0, 8.0, 6.0, 1.0)
        self.assertAlmostEqual(t, 9.0 / 14.0, places=6)
        self.assertIsNone(FS._contactTime(10.0, 0.0, 1.0, 0.0, 8.0, 6.0, 1.0), 'a faster man running away')


if __name__ == '__main__':
    unittest.main()
