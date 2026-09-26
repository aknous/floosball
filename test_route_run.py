"""A receiver runs his route at his own speed after the break, and the passer leads him with a
real throw rather than a hang ball.

2026-09-26, receiver separation on intermediate and long routes. With the ball in the air a post
moved at 2.7 yd/s, a dig 3.3 and a go 5.4 while the defenders ran 3.0-5.5 -- the receiver was caught
by the coverage he had just beaten. Two causes, both pinned here:

- the route's aiming point after the break crept on at 11-55% of the receiver's speed, so he
  arrived and jogged (`routes._AFTER`, `RunRoute.aim`);
- leading a runner took the longer of "the fastest ball" and "the time he needs to get there",
  but the lead is itself where he will be after that flight, so for a man running a line every
  flight time is self-consistent and the solve drifted to the maximum hang (a 15-yard lead thrown
  with 3.0s of air).
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import initiative as I
import routes as R


def _route(name, stemY=-18.0):
    return FS.RunRoute(route=name, stemY=stemY)


class ARunningRouteKeepsRunning(unittest.TestCase):
    def testAfterTheBreakTheAimIsFarDownTheRoute(self):
        los = 30.0
        for name in ('post', 'dig', 'corner', 'go', 'squareOut', 'slant'):
            job = _route(name)
            depth = R.tierYards(R.ROUTE_TREE[name]['tier'])
            job.aim(los + depth, 8.0, los, 1.0)             # reaches the break
            tx, ty = job.aim(los + depth + 0.5, 8.0, los, 1.5)
            gap = ((tx - (los + depth)) ** 2 + (ty - (-18.0)) ** 2) ** 0.5
            self.assertGreater(gap, 20.0, f'{name}: the aim sits {gap:.1f} yd away -- he will arrive and jog')

    def testDirectionsAreTheRoutes(self):
        los = 30.0
        post, corner = _route('post'), _route('corner')     # left side: inside is +y
        for job, name in ((post, 'post'), (corner, 'corner')):
            depth = R.tierYards(R.ROUTE_TREE[name]['tier'])
            job.aim(los + depth, 8.0, los, 1.0)
        py = post.aim(los + 18, 8.0, los, 1.5)[1]
        cy = corner.aim(los + 18, 8.0, los, 1.5)[1]
        self.assertGreater(py, -18.0, 'a post breaks inside')
        self.assertLess(cy, -18.0, 'a corner breaks outside')

    def testItStaysInBounds(self):
        job = _route('squareOut', stemY=-22.0)
        los = 30.0
        depth = R.tierYards(R.ROUTE_TREE['squareOut']['tier'])
        job.aim(los + depth, 8.0, los, 1.0)
        ty = job.aim(los + depth, 8.0, los, 1.5, bounds=(-26.67, 26.67))[1]
        self.assertGreaterEqual(ty, -26.67 + FS.ROUTE_SIDELINE_ROOM - 1e-9)

    def testASettleRouteStillSettles(self):
        self.assertTrue(R.ROUTE_TREE['stick'].get('settle'))
        self.assertNotIn('after', R.ROUTE_TREE['curl'])


class HeIsLedWithARealThrow(unittest.TestCase):
    def testALeadToARunnerIsNotAHangBall(self):
        f = FS.FieldState(30.0).align()
        f.assignObjectives(routes={'wr1': 'go', 'wr2': 'slant'},
                           coverage={'cb1': 'wr1', 'cb2': 'wr2'})
        for _ in range(40):                                 # let the go route get going
            f.step()
        qb, r = f.get('qb'), f.get('wr1')
        catch, secs, flight = I._timedCatch(f, r, qb, 'wr1')
        fastest = FS.chooseFlight(qb, (qb.x, qb.y), catch, None, field=f, skip=('qb', 'wr1'))
        self.assertAlmostEqual(flight, fastest, places=6)
        self.assertLess(flight, FS.maxHangSeconds(FS._field.distance((qb.x, qb.y), catch)) - 0.5,
                        'the lead drifted to the maximum hang time')

    def testTheSolveNeverPacesTheBallToTheRunner(self):
        """⚠️ THE CASE ABOVE CANNOT FAIL ON ITS OWN: the drift needs a state where "the time he
        needs" beats the fastest ball, which a fixture early in a route does not reach (the old
        solve lands on the same 1.65s there, and threw a 3.0s ball on a real Dagger go). So the
        structure is pinned: both lead solves ask `chooseFlight` for the earliest ball."""
        import inspect
        for fn in (I._timedCatch, I._resolveThrow):
            src = inspect.getsource(fn)
            self.assertNotIn(', r, field=fld', src, fn.__name__)
            self.assertNotIn('(aimX, aimY), rcv,', src, fn.__name__)


if __name__ == '__main__':
    unittest.main()
