"""A settle route sits down in the passer's window, not behind the pile.

Owner, 2026-09-26: *"numerous 'check down' throws where the QB seems to lob the ball to the RB over a
couple defenders"*. The checkdown settled at a fixed spot whose lane crossed the line of scrimmage
where the end and the tackle were locked up, so every ball to it was floated.
"""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS


def _field():
    f = FS.FieldState(30.0).align()
    f.assignObjectives(routes={'wr1': 'go', 'wr2': 'slant', 'rb': 'checkdown'},
                       coverage={'cb1': 'wr1', 'cb2': 'wr2'}, rush=('dl1', 'dl2', 'dl3', 'dl4'),
                       checkRelease=('rb',))
    return f


class HeSitsWhereTheBallCanReachHim(unittest.TestCase):
    def testTheWindowHasAFirmLaneWhenOneExists(self):
        f = _field()
        qb, rb = f.get('qb'), f.get('rb')
        qb.x = f.los - 7.0
        landmark = (f.los + 3.4, -9.0)
        # a blocked pair standing on the line from the passer to the landmark
        t = 0.6
        px, py = qb.x + (landmark[0] - qb.x) * t, qb.y + (landmark[1] - qb.y) * t
        ol, dl = f.get('ol1'), f.get('dl1')
        ol.x, ol.y, dl.x, dl.y = px, py, px + 0.8, py
        ol.engagedWith, dl.engagedWith = 'dl1', 'ol1'
        rb.x, rb.y = f.los - 1.0, -6.0
        job = FS.RunRoute(route='checkdown', stemY=-9.0)
        spot = job._settleWindow(rb, f, landmark)
        thrown, _ = FS.solveThrow(qb, qb.pos, spot, field=f, skip=('qb', 'rb'))
        flat, _ = FS.solveThrow(qb, qb.pos, spot)
        self.assertLessEqual(thrown - flat, FS.SETTLE_FIRM_SLACK + 1e-9, 'he sat behind the pile')
        blocked, _ = FS.solveThrow(qb, qb.pos, landmark, field=f, skip=('qb', 'rb'))
        self.assertGreater(blocked - FS.solveThrow(qb, qb.pos, landmark)[0], FS.SETTLE_FIRM_SLACK,
                           'the fixture must actually block the landmark')

    def testThePasserLeadsTheWindow(self):
        """The passer's copy of him runs to the same spot, so the ball goes where he sits."""
        job = FS.RunRoute(route='checkdown', stemY=-9.0, window=(33.0, -5.0))
        self.assertEqual(job.aim(31.0, 80.0, 30.0, 1.0), (33.0, -5.0))


if __name__ == '__main__':
    unittest.main()
