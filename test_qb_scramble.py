"""A scrambling quarterback breaks for the edge with room and protects himself (2026-09-27; NFL 2024
scrambles: 35% out of bounds, ours 1.6%)."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _field(qbAt, qbV=(6.0, 0.0)):
    f = FS.FieldState(30.0).align()
    q = f.get('qb')
    q.x, q.y = qbAt
    q.vxs, q.vys = qbV
    q.currentSpeed = (qbV[0] ** 2 + qbV[1] ** 2) ** 0.5
    for d in f.side(FS.DEFENSE):
        d.x, d.y, d.vxs, d.vys, d.engagedWith = 90.0, 20.0, 0.0, 0.0, None
    f.ballCarrier = 'qb'
    return f, q


class HeSlidesOnlyWhenEveryWayIsShut(unittest.TestCase):
    def testOpenFieldHeKeepsRunning(self):
        f, q = _field((36.0, 0.0))
        self.assertFalse(FS.slideNow(f, q))

    def testBoxedInPastTheLineHeGivesHimselfUp(self):
        f, q = _field((36.0, 0.0))
        for slot, (x, y) in zip(('lb', 's', 's2', 'cb1', 'cb2'),
                                ((37.5, 0.0), (37.0, 1.5), (37.0, -1.5), (36.0, 2.0), (36.0, -2.0))):
            d = f.get(slot)
            d.x, d.y = x, y
        self.assertTrue(FS.slideNow(f, q))

    def testBehindTheLineHeNeverSlides(self):
        f, q = _field((26.0, 0.0))
        for slot, (x, y) in zip(('lb', 's', 's2'), ((27.0, 0.0), (26.5, 1.0), (26.5, -1.0))):
            d = f.get(slot)
            d.x, d.y = x, y
        self.assertFalse(FS.slideNow(f, q))

    def testOnlyTheQuarterback(self):
        f, q = _field((36.0, 0.0))
        rb = f.get('rb')
        rb.x, rb.y, rb.vxs, rb.vys = 36.0, 5.0, 6.0, 0.0
        for slot, (x, y) in zip(('lb', 's', 's2', 'cb1', 'cb2'),
                                ((37.5, 5.0), (37.0, 6.5), (37.0, 3.5), (36.0, 7.0), (36.0, 3.0))):
            d = f.get(slot)
            d.x, d.y = x, y
        self.assertFalse(FS.slideNow(f, rb))


class HeBreaksAwayFromThePressure(unittest.TestCase):
    def testTheSideWithTheNearestFreeManIsNotHisWay(self):
        f, q = _field((23.0, 0.0), (0.0, 0.0))
        d = f.get('de')
        d.x, d.y = 23.5, 2.0                       # a free rusher on his right
        self.assertEqual(f._scrambleSide(q), 'D-left')
        d.y = -2.0                                 # now on his left
        self.assertEqual(f._scrambleSide(q), 'D-right')


if __name__ == '__main__':
    unittest.main()


class TheRolloutClimbs(unittest.TestCase):
    def testHeWidensAndComesTowardTheLine(self):
        f, q = _field((23.0, 0.0), (0.0, 0.0))
        d = f.get('de')
        d.x, d.y, d.engagedWith = 23.5, -2.0, None     # the threat on his left: he rolls right
        job = FS.Passer()
        job.scrambling, job.scrambleAt = True, 0.0
        tx, ty = job.target(q, f, lambda s: f.actors[s].pos)
        self.assertGreater(ty, q.y)
        self.assertGreater(tx, q.x, 'he climbs toward the line as he widens')
        self.assertLessEqual(tx, f.los - 1.0, 'and stays behind it to keep the throw legal')


class HeLeansForTheSidelineWithoutGivingUpTheField(unittest.TestCase):
    def _read(self, f, q):
        lo, hi = FS.sidelines(f)
        return FS._steerForGround(f, q, 2.5, lo, hi, None)

    def testWithRoomInFrontHeRunsUpTheFieldLeaningOut(self):
        f, q = _field((40.0, 5.0))                    # nearer the +y sideline, nobody near him
        ux, uy = self._read(f, q)
        self.assertGreater(ux, 0.85)                  # up the field...
        self.assertGreater(uy, 0.1)                   # ...leaning toward the nearer sideline

    def testABackDoesNotLean(self):
        f, q = _field((40.0, 5.0))
        q.slot = 'rb'
        ux, uy = self._read(f, q)
        q.slot = 'qb'
        self.assertGreater(ux, 0.99)                  # the ground alone: straight up an empty field

