"""A timing route is run with the receiver's back to the ball.

Owner, 2026-09-23: *"for shorter routes, these are supposed to be more timing routes where the
receiver is not looking at the QB the whole time and they are just running their route, and then
the ball is thrown to them and the receiver has to turn to the ball and anticipate it being
there."* Before this, every receiver ran a bee-line to the landing spot from the moment of
release, which is right only for a ball tracked in flight.
"""
import logging
import random
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import routes as R


def _pass(route, slot='wr1'):
    f = FS.FieldState(lineOfScrimmage=25.0)
    f.align()
    f.assignObjectives(routes={slot: route}, dropDepth=5.0)
    return f


def _job(f, slot='wr1'):
    return FS.liveObjective(f.get(slot))


class WhenHeLooks(unittest.TestCase):
    def testShortAndIntermediateRoutesAreTimingRoutes(self):
        for name in ('slant', 'hitch', 'quickOut', 'curl', 'dig', 'comeback', 'flat'):
            self.assertNotEqual(R.ROUTE_TREE[name].get('eyes'), 'flight', name)

    def testRoutesRunAwayFromThePasserAreTrackedInFlight(self):
        for name in ('go', 'seam', 'post', 'corner', 'wheel', 'postCorner'):
            self.assertEqual(R.ROUTE_TREE[name].get('eyes'), 'flight', name)


class ATimingReceiverRunsHisRoute(unittest.TestCase):
    def testABallThrownBeforeHisBreakDoesNotPullHimOffIt(self):
        f = _pass('curl')
        f.step()
        wr = f.get('wr1')
        f.throw('qb', 'wr1', (wr.x + 6.0, wr.y + 1.0), 1.5)
        job = _job(f)
        self.assertIsNone(job.brokeOn)
        self.assertFalse(job.eyesOnBall(wr, f), 'he cannot see a ball behind him before his break')
        self.assertNotEqual(job.intent(wr, f), 'track')
        self.assertEqual(job.target(wr, f, lambda s: f.actors[s].pos),
                         job.aim(wr.x, wr.speed, f.los, f.clock),
                         'he keeps running the route, not the ball')

    def testHeFindsItOneReactionAfterHisBreak(self):
        f = _pass('hitch')
        while _job(f).brokeOn is None and f.clock < 4.0:
            f.step()
        job, wr = _job(f), f.get('wr1')
        brk = job.brokeOn
        self.assertIsNotNone(brk)
        f.throw('qb', 'wr1', (wr.x, wr.y), 1.0)
        react = FS.reactionOf(wr.instinct)
        while f.clock < brk + react - 0.07:
            self.assertFalse(job.eyesOnBall(wr, f))
            f.step(0.05)
        while f.clock < f.clock - f.ball.flown() + react + 0.07:
            f.step(0.05)
        self.assertTrue(job.eyesOnBall(wr, f))
        self.assertEqual(job.intent(wr, f), 'track')


class ADeepReceiverTracksIt(unittest.TestCase):
    def testHeFindsItOneReactionAfterRelease(self):
        f = _pass('go')
        f.step()
        wr = f.get('wr1')
        f.throw('qb', 'wr1', (wr.x + 30.0, wr.y), 2.5)
        job = _job(f)
        self.assertIsNone(job.brokeOn)
        f.step(FS.reactionOf(wr.instinct) + 0.01)
        self.assertTrue(job.eyesOnBall(wr, f), 'a deep ball is found in flight, before any break')


class ABallHeNeverSawCannotBeCaught(unittest.TestCase):
    def testItArrivesInHisBack(self):
        f = _pass('curl')
        f.step()
        wr = f.get('wr1')
        f.throw('qb', 'wr1', (wr.x, wr.y), 0.06)
        for d in f.side(FS.DEFENSE):          # nobody else anywhere near it
            d.x, d.y = d.x + 40.0, d.y
        f.ball.seconds = 0.0
        outcome, who, _r, _d = FS.resolveArrival(f, random.Random(1))
        self.assertNotEqual(outcome, 'complete')


class TheQuarterbackThrowsOnTime(unittest.TestCase):
    def testFromACleanPocketTheBallIsDueAfterTheReceiverTurns(self):
        """⚠️ THE PLAN, NOT THE OUTCOME. A receiver slowed by a defender can still break late with
        the ball already on its way -- that is how a jam wrecks the timing, and it is football. What
        the passer controls is when he lets it go, so that is what is pinned: released from a clean
        pocket, a timing ball is due no earlier than the turn he projected.

        ⚠️ SHOWN TO FAIL: with the hold disabled, timing balls were due before the turn.
        """
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            import realroster_check as RC
        RC.VERBOSE = False
        import initiative as I
        early, timing = [], 0
        state = {}
        origThrow, origResolve = FS.FieldState.throw, I._resolveThrow

        def resolve(st, rcv, op, rng):
            state['panic'] = bool(st.pressuredNow)
            return origResolve(st, rcv, op, rng)

        def throw(self, frm, to, at, seconds, z=1.2):
            r = self.get(to)
            job = FS.liveObjective(r) if r is not None else None
            if isinstance(job, FS.RunRoute) and job.isTiming() and not state.get('panic'):
                nonlocal timing
                timing += 1
                due, ready = self.clock + seconds, job.readyAt(r, self)
                if due < ready - FS.STEP_SECONDS:     # he can only let it go on a step
                    early.append((job.route, round(ready - due, 2)))
            return origThrow(self, frm, to, at, seconds, z)
        I._resolveThrow, FS.FieldState.throw = resolve, throw
        try:
            rng = random.Random(5)
            for _ in range(300):
                o, d, con, dep, _r, _q = RC.buildPass(rng)
                state.clear()
                I.resolve(o, d, con, dep, rng)
        finally:
            I._resolveThrow, FS.FieldState.throw = origResolve, origThrow
        self.assertGreater(timing, 80)
        self.assertEqual(early, [], f'{len(early)}/{timing} timing balls due before the turn')


if __name__ == '__main__':
    unittest.main()
