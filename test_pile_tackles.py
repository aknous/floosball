"""A runner already held is easier to take down, not a fresh escape for each tackler (2026-09-27,
the owner's film room plays 1127 and 1178: tacklers reaching a held back dove at his legs and lay
beside the pile; several men wrapping him each lost him to his full strength; a pile inching
forward under four men never got its whistle)."""
import logging
import random
import types
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


class _Rng:
    """Every roll the same number: 0.99 misses anything that is not near-certain."""
    def __init__(self, v):
        self.v = v

    def random(self):
        return self.v


def _heldCarrier():
    """The back on the 40 running upfield, the backer already wrapped on him, a safety arriving
    from BEHIND his line -- where, unheld, a tackler dives for the legs."""
    f = FS.FieldState(30.0).align()
    rb = f.get('rb')
    rb.x, rb.y = 40.0, 0.0
    rb.vxs, rb.vys, rb.currentSpeed = 3.0, 0.0, 3.0
    f.ballCarrier = 'rb'
    for a in f.side(FS.DEFENSE):                  # everyone else well away
        a.x, a.y = 10.0, 25.0
    lb = f.get('lb')
    lb.x, lb.y = 40.6, 0.0
    lb.wrapping, lb.gripHold, lb.gripDrive, lb.gripMass = 'rb', 800.0, 800.0, 240.0
    lb.gripOffset = (0.6, 0.0)
    s = f.get('s')
    s.x, s.y = 39.4, 0.2                          # right behind him, closing
    s.vxs, s.vys, s.currentSpeed = 5.0, 0.0, 5.0
    before = {'rb': (39.8, 0.0), 'lb': (40.4, 0.0), 's': (38.9, 0.2)}
    return f, rb, lb, s, before


class ASecondTacklerJoinsTheWrap(unittest.TestCase):
    def _contest(self, join):
        # the grab from behind (`GRAB_FROM_BEHIND`) would also have him wrap here, since he is in
        # reach; with neither rule he dives, which is the case this pins
        old = (FS.PILE_JOIN_WRAPS, FS.GRAB_FROM_BEHIND)
        FS.PILE_JOIN_WRAPS = join
        FS.GRAB_FROM_BEHIND = join
        try:
            f, rb, lb, s, before = _heldCarrier()
            FS.contestCarrier(f, _Rng(0.99), before, carrierSlot='rb')
            return s
        finally:
            FS.PILE_JOIN_WRAPS, FS.GRAB_FROM_BEHIND = old

    def testHeWrapsAHeldManInsteadOfDivingAtHisLegs(self):
        s = self._contest(True)
        self.assertEqual(s.wrapping, 'rb')
        self.assertEqual(s.downFor, 0.0)

    def testWithoutTheRuleTheSameArrivalDivesAndMisses(self):
        s = self._contest(False)                  # the fixture really is the dive case
        self.assertIsNone(s.wrapping)
        # a missed dive costs him: time on the ground for a full lay-out, a stumble for a short
        # lunge (`MISSED_LUNGE_BY_STRETCH`) -- this one is from inside his reach, so the stumble
        self.assertTrue(s.downFor > 0.0 or s.shedding > 0.0)


class AHeldManCannotMakeAMove(unittest.TestCase):
    def testNoJukeWhileSomebodyHasHim(self):
        f, rb, lb, s, before = _heldCarrier()
        rb.creativity = rb.xFactor = 100.0
        calls = []
        orig = FS.electMove
        FS.electMove = lambda *a, **k: (calls.append(1), ('juke', 1.2))[1]
        try:
            _, move, _ = FS.contestCarrier(f, _Rng(0.0), before, carrierSlot='rb')
        finally:
            FS.electMove = orig
        self.assertIsNone(move)
        self.assertFalse(calls, 'a held runner was offered a move')


class HeFightsEveryGripWithOnePairOfLegs(unittest.TestCase):
    def _grips(self, n):
        rb = types.SimpleNamespace(mass=215.0, agility=80.0, power=80.0)
        return rb, [types.SimpleNamespace(gripHold=800.0, gripDrive=800.0) for _ in range(n)]

    def testASecondManHoldsTheFirstOnMoreTightly(self):
        rb, one = self._grips(1)
        _, two = self._grips(2)
        self.assertLess(FS.gripBreakRate(rb, two[0], two), FS.gripBreakRate(rb, one[0], one))

    def testAloneHeFightsAtFullStrength(self):
        rb, one = self._grips(1)
        self.assertAlmostEqual(FS.gripBreakRate(rb, one[0], one),
                               FS.GRIP_BREAK_RATE * FS.carrierFight(rb) / 800.0)

    def testMoreMenOnHimMeansHeLosesThemLessOftenInTotal(self):
        rb, _ = self._grips(1)
        totals = []
        for n in (1, 2, 4):
            _, hs = self._grips(n)
            totals.append(sum(FS.gripBreakRate(rb, h, hs) for h in hs) / n)
        self.assertEqual(totals, sorted(totals, reverse=True))


class ACrawlingPileIsAStoppedPile(unittest.TestCase):
    def testInchingForwardUnderTacklersGetsTheWhistle(self):
        f, rb, lb, s, before = _heldCarrier()
        rb.aimx, rb.aimy = 1.0, 0.0
        rb.heldV = (0.3, 0.0)                     # a third of a yard a second: held up
        rb.pileBest, rb.pileStall = None, 0.0
        lb.gripDrive = FS.carrierFight(rb)        # his legs and the grip even: the pile creeps
        downed, t = None, 0.0
        dt = 1.0 / 16.0
        while downed is None and t < 2.0:
            before = {'rb': rb.pos}
            downed = FS._drivePile(f, None, rb, [lb], before, dt)   # no rolls: only the whistle
            t += dt
        self.assertIsNotNone(downed, 'a pile held under a walk never ended')
        self.assertLessEqual(t, FS.PILE_STALL_SECONDS + 2 * dt)


class AManWhoCatchesHimGrabsHim(unittest.TestCase):
    """Within arm's reach from behind he wraps; the dive is for a man he cannot otherwise reach
    (2026-09-28: 36% of first contacts on 5-14 yard catches were missed dives from behind)."""
    def _behind(self, grab):
        old = FS.GRAB_FROM_BEHIND
        FS.GRAB_FROM_BEHIND = grab
        try:
            f = FS.FieldState(30.0).align()
            rb = f.get('rb')
            rb.x, rb.y, rb.vxs, rb.vys, rb.currentSpeed = 40.0, 0.0, 6.0, 0.0, 6.0
            f.ballCarrier = 'rb'
            for a in f.side(FS.DEFENSE):
                a.x, a.y = 10.0, 25.0
            s = f.get('s')
            # on his back, in reach: a tenth inside two bodies (his aim is not set here, so his reach is his body)
            gap = 2.0 * FS.BODY_RADIUS - 0.1
            s.x, s.y, s.vxs, s.vys, s.currentSpeed = 40.0 - gap, 0.1, 7.0, 0.0, 7.0
            FS.contestCarrier(f, _Rng(0.99), {'rb': (39.6, 0.0), 's': (39.6 - gap, 0.1)}, carrierSlot='rb')
            return s
        finally:
            FS.GRAB_FROM_BEHIND = old

    def testInReachHeWraps(self):
        s = self._behind(True)
        self.assertEqual(s.wrapping, 'rb')
        self.assertEqual(s.downFor, 0.0)

    def testTheOldRuleDoveAndMissed(self):
        s = self._behind(False)
        self.assertIsNone(s.wrapping)
        # a missed dive costs him: time on the ground for a full lay-out, a stumble for a short
        # lunge (`MISSED_LUNGE_BY_STRETCH`) -- this one is from inside his reach, so the stumble
        self.assertTrue(s.downFor > 0.0 or s.shedding > 0.0)


if __name__ == '__main__':
    unittest.main()
