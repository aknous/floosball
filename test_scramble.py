"""The scramble, and the receiver who turns into a timing ball.

Owner, 2026-09-23: *"QBs should be able to scramble. timing routes require the throw to be in the
air at a certain time, so if the QB is needing to scramble and misses the timing window, the
receivers are done with their routes and now their new objective is to just get open if they see
the QB is scrambling. throwing the ball away or tucking and running are also viable options, based
on the QBs attributes"* and *"they should be anticipating that the ball will be there on those
timing routes. there is a point where they cant react in time, but that should be attribute
gated"*.
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _pass(routes):
    f = FS.FieldState(lineOfScrimmage=25.0)
    f.align()
    f.assignObjectives(routes=routes, dropDepth=5.0)
    return f


def _scramble(f, at=None):
    p = FS.liveObjective(f.get('qb'))
    p.scrambling, p.scrambleAt = True, f.clock if at is None else at
    return p


class HeTurnsIntoTheBall(unittest.TestCase):
    def testBetterHandsNeedLessOfIt(self):
        good, poor = FS.Actor('wr1', FS.OFFENSE, 0, 0), FS.Actor('wr2', FS.OFFENSE, 0, 0)
        good.hands = good.instinct = 100.0
        poor.hands = poor.instinct = 60.0
        self.assertAlmostEqual(FS.pickupSeconds(good), FS.PICKUP_FAST)
        self.assertAlmostEqual(FS.pickupSeconds(poor), FS.PICKUP_SLOW)
        self.assertLess(FS.PICKUP_SLOW, FS.REACTION_SLOW, 'turning into an expected ball beats reacting to a throw')

    def testABallAlreadyOnItsWayIsPickedUpNotReactedTo(self):
        f = _pass({'wr1': 'hitch'})
        while FS.liveObjective(f.get('wr1')).brokeOn is None and f.clock < 4.0:
            f.step()
        wr, job = f.get('wr1'), FS.liveObjective(f.get('wr1'))
        turn = job.brokeOn
        f.ball = FS.BallInAir(frm='qb', to='wr1', at=(wr.x, wr.y), seconds=0.8, total=2.0)  # released 1.2s ago
        pick = FS.pickupSeconds(wr)
        f.clock = turn + pick - 0.02
        job.tracking = False
        self.assertFalse(job.eyesOnBall(wr, f), 'inside his pickup time he cannot get his hands to it')
        f.clock = turn + pick + 0.02
        self.assertTrue(job.eyesOnBall(wr, f))


class HeLeavesThePocketForGood(unittest.TestCase):
    def testAskingWhatHeWantsDoesNotMakeHimLeave(self):
        f = _pass({'wr1': 'go'})
        p = FS.liveObjective(f.get('qb'))
        p.desire(f.get('qb'), f)                   # a caller asking, not him deciding
        self.assertFalse(p.scrambling)

    def testOnceHeHasGoneHeKeepsGoing(self):
        f = _pass({'wr1': 'go'})
        p = _scramble(f)
        self.assertEqual(p.desire(f.get('qb'), f), 'escape')

    def testHeRollsOutRatherThanRetreats(self):
        f = _pass({'wr1': 'go'})
        qb = f.get('qb')
        _scramble(f)
        d = f.get('dl3')
        d.x, d.y = qb.x + 1.0, qb.y                # a rusher coming straight through the middle
        tx, ty = FS.liveObjective(qb).target(qb, f, lambda s: f.actors[s].pos)
        self.assertLessEqual(tx, qb.x + 1e-9, 'he never runs deeper to escape')
        self.assertGreater(abs(ty - qb.y), 1.0, 'he escapes sideways')
        self.assertFalse(FS.liveObjective(qb).arrive(qb, f), 'a scramble is run through, not to')


class HeRunsFromOutsideThePocket(unittest.TestCase):
    """Owner: *"its usually never a decision made as the pocket collapses. its usually made after
    the QB has scrambled out of the pocket to buy time. if they dont see anyone to throw to and
    there's daylight in front, then running from where they are after scrambling is an option"*."""

    def _field(self):
        import initiative as I
        f = _pass({'wr1': 'go'})
        for d in f.side(FS.DEFENSE):          # nobody anywhere near him to start
            d.x, d.y, d.engagedWith = f.los + 25.0, d.y, None
        return I, f, f.get('qb')

    def testNotFromInsideTheBox(self):
        I, f, qb = self._field()
        qb.y = 2.0
        self.assertFalse(I._outsideTheBox(f, qb))
        qb.y = -7.0
        self.assertTrue(I._outsideTheBox(f, qb))

    def testOnlyWhoIsInFrontCounts(self):
        I, f, qb = self._field()
        qb.y = 8.0
        chaser = f.get('dl3')
        chaser.x, chaser.y = qb.x - 1.0, qb.y        # right behind him, chasing
        self.assertGreater(I._daylight(f, qb), 20.0)
        waiting = f.get('lb')
        waiting.x, waiting.y = qb.x + 4.0, qb.y + 0.5  # waiting upfield
        self.assertLess(I._daylight(f, qb), 4.5)

    def testAQuickerBolderQuarterbackWantsLessRoom(self):
        import initiative as I
        fast, slow = FS.Actor('qb', FS.OFFENSE, 0, 0), FS.Actor('qb', FS.OFFENSE, 0, 0)
        for k in ('speed', 'agility', 'creativity', 'xFactor'):
            setattr(fast, k, 100.0)
            setattr(slow, k, 60.0)
        self.assertAlmostEqual(I._runBar(fast), FS.SCRAMBLE_DAYLIGHT_MIN)
        self.assertAlmostEqual(I._runBar(slow), FS.SCRAMBLE_DAYLIGHT_MAX)


class TheReceiversGetOpen(unittest.TestCase):
    def testOnlyOnceHeHasSeenIt(self):
        f = _pass({'wr1': 'curl'})
        f.step()
        wr, job = f.get('wr1'), FS.liveObjective(f.get('wr1'))
        _scramble(f)
        for _ in range(3):
            f.step()
        self.assertIsNone(job.brokeOn)
        self.assertFalse(job._drillDue(wr, f), 'a timing receiver on his stem has his back to it')

    def testATrackedRouteSeesItAfterOneReaction(self):
        f = _pass({'wr1': 'go'})
        f.step()
        wr, job = f.get('wr1'), FS.liveObjective(f.get('wr1'))
        _scramble(f)
        f.step(FS.reactionOf(wr.instinct) + 0.01)
        self.assertTrue(job._drillDue(wr, f))
        self.assertEqual(job.intent(wr, f), 'scramble')
        self.assertFalse(job.isTiming(), 'off his route, nothing about him is timed')
        x, y = job.drillSpot(wr, f)
        self.assertGreaterEqual(x, f.los + 1.0 - 1e-9)


class CoverageHoldsUntilHeCrossesTheLine(unittest.TestCase):
    def testPlaster(self):
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.align()
        f.assignObjectives(routes={'wr1': 'go'}, coverage={'cb1': 'wr1'}, dropDepth=5.0)
        f.step()
        cb = f.get('cb1')
        self.assertIsInstance(FS.liveObjective(cb), FS.CoverMan)
        f.assignCarryObjectives('qb', plaster=True)
        self.assertIsInstance(cb.objective, FS.Plaster)
        cb.objective.target(cb, f, lambda s: f.actors[s].pos)
        self.assertIsInstance(FS.liveObjective(cb), FS.CoverMan, 'behind the line he can still throw it')
        f.get('qb').x = f.los + 0.5
        cb.objective.target(cb, f, lambda s: f.actors[s].pos)
        self.assertIsInstance(FS.liveObjective(cb), FS.PursueBall)


if __name__ == '__main__':
    unittest.main()
