"""The passer looks downfield at his reads; routes know the end line and the sticks; a read waits
for the route to break.

Owner, 2026-09-27: *"the QB cannot see anyone ... it looks like the QB is looking away from the LOS
at all times"*; *"the receivers are pinned to the back of the endzone ... we need to have players be
aware of landmarks on the field"*; and the tight end open up the seam while the passer dumped it off.
"""
import logging
import math
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import initiative as I
import routes as R


def _pass(los=30.0):
    f = FS.FieldState(los).align()
    f.assignObjectives(routes={'wr1': 'curl', 'wr2': 'slant', 'te': 'stick'},
                       coverage={'cb1': 'wr1', 'cb2': 'wr2'}, rush=('dl1', 'dl2', 'dl3', 'dl4'),
                       dropDepth=7.0)
    return f


class ThePasserLooksDownfield(unittest.TestCase):
    def testSetHeFacesHisReadNotHisBackfield(self):
        f = _pass()
        qb = f.get('qb')
        qb.objective.eyes = 'wr1'
        for _ in range(40):                       # drop and set
            f.step()
        wr1 = f.get('wr1')
        want = math.atan2(wr1.y - qb.y, wr1.x - qb.x)
        hips = math.atan2(qb.fy, qb.fx)
        self.assertLess(abs((hips - want + math.pi) % (2 * math.pi) - math.pi), math.radians(20),
                        'standing at the top of his drop he still faced the way he ran')
        self.assertTrue(FS.canSee(qb, wr1))


class RoutesKnowTheField(unittest.TestCase):
    def testNothingRunsPastTheEndLine(self):
        job = FS.RunRoute(route='curl', stemY=-18.0)
        los = FS.GOAL_LINE - 5.0
        marks = {'endLine': FS.GOAL_LINE + FS.ENDZONE_DEPTH, 'sticks': None, 'down': 1}
        x, _y = job.aim(los + 20.0, 80.0, los, 3.0, marks=marks)
        self.assertLessEqual(x, marks['endLine'] - FS.ROUTE_ENDLINE_ROOM + 1e-9)

    def testOnThirdDownAStopRouteSitsPastTheSticks(self):
        los = 30.0
        job = FS.RunRoute(route='hitch', stemY=-18.0)
        job._marks = {'endLine': 110.0, 'sticks': los + 12.0, 'down': 3}
        self.assertGreaterEqual(job._routeDepth(R.ROUTE_TREE['hitch'], los), 12.0)
        job._marks = {'endLine': 110.0, 'sticks': los + 12.0, 'down': 1}
        # off third down it breaks at its own depth: the NFL's where the tracking gives one, else its tier's
        spec = R.ROUTE_TREE['hitch']
        self.assertEqual(job._routeDepth(spec, los), spec.get('breakDepth', R.tierYards(spec['tier'])))


class AReadWaitsForTheBreak(unittest.TestCase):
    def testAManWhoHasNotBrokenIsNotReadYet(self):
        import types
        f = _pass()
        st = types.SimpleNamespace(field=f, now=0.5, receivers=[{'slot': 'te'}, {'slot': 'wr1'}])
        concept = {'order': ('te', 'wr1')}
        real = I._progression
        I._progression = lambda state, c: [{'slot': 'te'}, {'slot': 'wr1'}]
        try:
            self.assertFalse(I._hasShownRoute(st, concept, 1), 'a stick at the line was read as a route')
            f.get('te').objective.brokeOn = 0.4
            self.assertTrue(I._hasShownRoute(st, concept, 1))
        finally:
            I._progression = real


if __name__ == '__main__':
    unittest.main()


class ACornerOnTheCatchIsNotThrownOver(unittest.TestCase):
    def testNoLobOverTheManCoveringTheCatch(self):
        f = FS.FieldState(30.0).align()
        qb = f.get('qb')
        qb.x, qb.y = f.los - 3.0, 0.0
        aim = (f.los + 3.6, -18.5)
        cb = f.get('cb1')
        d = FS._field.distance(qb.pos, aim)
        t = (d - 0.4) / d                                   # standing just short of the catch
        cb.x, cb.y = qb.x + (aim[0] - qb.x) * t, qb.y + (aim[1] - qb.y) * t
        for s in FS.OFFENSE_LINE + FS.DEFENSE_LINE:          # nobody else in the lane
            f.get(s).x = f.los - 30.0
        thrown, theta = FS.solveThrow(qb, qb.pos, aim, field=f, skip=('qb', 'wr1'))
        flat, _t = FS.solveThrow(qb, qb.pos, aim)
        self.assertAlmostEqual(thrown, flat, places=6, msg='the passer lobbed over the man covering the catch')
