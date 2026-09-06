"""Nine men converging is not a defence.

⚠️ EVERY PURSUER SOLVED THE SAME INTERCEPT AGAINST THE SAME CARRIER, so they all took the same
angle. The run's missing 7-15 yard band and the pass's all-or-nothing yards after the catch are
that ONE defect seen from two sides: either the nearest man arrives and it is over (median carry
1.1, median YAC 1.9) or nobody does and the carrier has the field (mean YAC 12.8, with the top
1% of carries holding 37% of all the league's yards).

⚠️ WHAT WAS MISSING IS NOT SPEED OR ANGLES, IT IS DIVIDING THE FIELD. Leverage is the football
word: somebody takes the inside, somebody the outside, somebody plays the cutback. A defender
who is not the best man to the ball is worth more where the ball might GO than added to a pile
that already has it.
"""
import math
import unittest

import field_state as FS


def _carrier(field, x=30.0, y=0.0, vx=8.0, vy=0.0):
    a = FS.Actor(slot='rb', side=FS.OFFENSE, x=x, y=y, speed=85.0)
    a.currentSpeed = math.hypot(vx, vy)
    a.vxs, a.vys = vx, vy
    field.actors['rb'] = a
    field.ballCarrier = 'rb'
    return a


def _chaser(field, slot, x, y):
    d = FS.Actor(slot=slot, side=FS.DEFENSE, x=x, y=y, speed=85.0)
    d.objective = FS.PursueBall(crossed=True)
    field.actors[slot] = d
    return d


class TheBestManToTheBallIsNotMoved(unittest.TestCase):
    """⚠️ LEVERAGE IS WHAT THE REDUNDANT DEFENDERS ARE FOR. Shifting everybody would leave the
    ball uncovered, which is the same mistake one step to the side."""

    def testAloneHeTakesTheDirectIntercept(self):
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.actors.clear()
        rb = _carrier(f)
        d = _chaser(f, 'lb', 34.0, 0.0)
        at = lambda s: f.actors[s].pos
        p = FS._field.interceptPoint((d.x, d.y), d.speed, rb.pos, (rb.vxs, rb.vys), rb.speed)
        self.assertEqual(FS.pursuitLeverage(f, d, rb, p), p)

    def testTheManWithTheBestAngleKeepsIt(self):
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.actors.clear()
        rb = _carrier(f)
        near = _chaser(f, 'lb', 33.0, 3.0)      # closest, same side
        _far = _chaser(f, 'cb1', 40.0, 9.0)     # same side, worse angle
        p = FS._field.interceptPoint((near.x, near.y), near.speed, rb.pos,
                                     (rb.vxs, rb.vys), rb.speed)
        self.assertEqual(FS.pursuitLeverage(f, near, rb, p), p,
                         'the best man to the ball was pulled off it')


class TheRedundantManTakesWhatIsLeft(unittest.TestCase):
    def testHeCrossesToTheUnclaimedSide(self):
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.actors.clear()
        rb = _carrier(f)
        _near = _chaser(f, 'lb', 33.0, 3.0)     # owns the left
        redundant = _chaser(f, 'cb1', 40.0, 8.0)  # same side, beaten to it
        p = FS._field.interceptPoint((redundant.x, redundant.y), redundant.speed, rb.pos,
                                     (rb.vxs, rb.vys), rb.speed)
        got = FS.pursuitLeverage(f, redundant, rb, p)
        self.assertNotEqual(got, p, 'he doubled a lane that was already owned')
        self.assertLess(got[1], p[1], 'he did not cross to the free side')

    def testWithBothSidesTakenHePlaysTheCutback(self):
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.actors.clear()
        rb = _carrier(f)
        _l = _chaser(f, 'lb', 33.0, 3.0)
        _r = _chaser(f, 'cb2', 33.0, -3.0)
        third = _chaser(f, 'cb1', 42.0, 7.0)
        p = FS._field.interceptPoint((third.x, third.y), third.speed, rb.pos,
                                     (rb.vxs, rb.vys), rb.speed)
        got = FS.pursuitLeverage(f, third, rb, p)
        self.assertLess(got[0], rb.x, 'the cutback man is not behind the ball')

    def testAStationaryCarrierIsNotDivided(self):
        """⚠️ IT DEGRADES HONESTLY. At the snap nobody is moving and there is no line of travel
        to take a side of, which is exactly when a defence really is undifferentiated."""
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.actors.clear()
        rb = _carrier(f, vx=0.0, vy=0.0)
        d = _chaser(f, 'lb', 33.0, 3.0)
        _o = _chaser(f, 'cb1', 34.0, 4.0)
        self.assertEqual(FS.pursuitLeverage(f, d, rb, (1.0, 2.0)), (1.0, 2.0))


class ItIsPerceivedNotDeclared(unittest.TestCase):
    """⚠️ SETTLED RULE, do not re-litigate: a shared "I have him" flag is a central assignment
    wearing a decentralised coat. Nobody is told which lane is his -- he reads who else is
    closing from their own geometry and takes what is left."""

    def testNoLaneIsStoredAnywhere(self):
        import inspect
        src = inspect.getsource(FS.pursuitLeverage) + inspect.getsource(FS.PursueBall)
        for word in ('self.lane', 'self.claimed', 'field.lanes', '_claimedLane'):
            self.assertNotIn(word, src, f'{word} is a declared assignment')


if __name__ == '__main__':
    unittest.main()
