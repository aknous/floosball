"""The ball changes hands on the field, and a new carrier does not stall.

Two faults reported from the Film Room viewer (owner, 2026-09-23):

1. *"the RB starts with the ball. the QB doesnt drop back to hand the ball off"* -- the play call
   handed the back possession before the snap, and the quarterback's run job was a one-yard
   drop he was already deeper than, so he never moved.
2. *"the TE caught it and stopped briefly before continuing"* -- a new carrier kept steering at
   his last chosen point (where the ball would land, now behind him) until his reaction time ran
   out, and the backwards speed cap cut him from 6.8 to 3.5 yd/s in one step.
"""
import logging
import random
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import initiative as I


def _run(gap='C-right'):
    f = FS.FieldState(25.0)
    f.align()
    f.assignRunObjectives(gap=gap, carrier='rb')
    return f


class TheQuarterbackHandsItOff(unittest.TestCase):
    def testHeHasItAtTheSnap(self):
        f = _run()
        self.assertEqual(f.ballCarrier, 'qb')
        self.assertTrue(f.get('qb').hasBall)
        self.assertFalse(f.get('rb').hasBall)
        self.assertIsInstance(FS.liveObjective(f.get('qb')), FS.HandOff)

    def testTheExchangeHappensAtTheMeshWithinReach(self):
        for gap in FS.GAP_ORDER:
            f = _run(gap)
            got = None
            while f.clock < 3.0:
                f.step()
                if f.ballCarrier == 'rb':
                    got = f.clock
                    break
            self.assertIsNotNone(got, f'{gap}: the ball never reached the back')
            # the back paces to the mesh for MESH_SECONDS; the exchange follows within a beat
            self.assertLess(got, FS.MESH_SECONDS + 0.5, gap)
            self.assertLessEqual(FS._field.distance(f.get('qb').pos, f.get('rb').pos),
                                 FS.HANDOFF_REACH + 1e-6, gap)
            self.assertTrue(f.get('rb').hasBall)
            self.assertFalse(f.get('qb').hasBall)
            # and the quarterback walked to it rather than standing where he aligned
            self.assertLess(f.get('qb').x, f.los - 1.5 + 1e-6, gap)

    def testAMeshNobodyReachesLeavesTheQuarterbackRunningWithIt(self):
        f = _run()
        del f.actors['rb']
        while f.clock < FS.MESH_SECONDS + FS.HANDOFF_ABORT_SECONDS + 0.2:
            f.step()
        self.assertEqual(f.ballCarrier, 'qb')
        self.assertIsInstance(FS.liveObjective(f.get('qb')), FS.CarryTheBall)

    def testAQuarterbackBeingTackledCannotHandItOff(self):
        f = _run()
        f.get('dl3').wrapping = 'qb'
        f.get('rb').x, f.get('rb').y = f.get('qb').x - 0.5, f.get('qb').y
        f._exchange()
        self.assertEqual(f.ballCarrier, 'qb')

    def testEveryRealRunIsHandedOff(self):
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            import realrun_check as RR
        seen = []
        orig = FS.FieldState.giveBall

        def spy(self, slot):
            if slot == 'rb' and self.ballCarrier == 'qb':
                seen.append(self.clock)
            return orig(self, slot)
        FS.FieldState.giveBall = spy
        try:
            for i in range(40):
                rng = random.Random(100 + i)
                off, dfn = RR.carry(rng)
                I.resolveRun(off, dfn, gap=FS.GAP_ORDER[i % 6], rng=rng)
        finally:
            FS.FieldState.giveBall = orig
        self.assertEqual(len(seen), 40)


class ANewCarrierKeepsRunning(unittest.TestCase):
    def testHeReDecidesTheMomentHeHasIt(self):
        f = _run()
        te = f.get('te')
        te.heldTarget = (te.x - 3.0, te.y)       # a point behind him, as a landing spot becomes
        te.sinceDecision = 0.0
        f.giveBall('te')
        self.assertIsNone(te.heldTarget, 'he must not keep steering at a point he has run past')

    def testACatchInStrideStaysInStride(self):
        """Every fast catch over a run of seeds (the reported one was seed 1010, a tight end on a
        crosser; seeds moved when the harness began drawing formations, so this sweeps instead of
        pinning one). A catch followed within six frames by the whistle is a tackle, not a stall.

        ⚠️ SHOWN TO FAIL: with the new carrier's old aim restored, 11 of 27 fast catches stalled.
        """
        import sys, os
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools', 'viewer'))
        import export
        fast, stalled = 0, []
        for seed in range(1000, 1150):
            tape, res, _x = export.record('pass', seed)
            if res['outcome'] != 'complete':
                continue
            caught = [e['t'] for e in tape.events if e['kind'] == 'catch']
            if not caught:
                continue
            k, c, F = tape.slots.index(res['target']), caught[0], tape.frames
            before = F[c - 1][k * 8 + 3]
            if before < 50 or len(F) - c <= 6:
                continue                      # not running at the catch, or tackled on it
            fast += 1
            after = min(F[i][k * 8 + 3] for i in range(c, c + 6))
            if after < 0.6 * before:
                stalled.append((seed, before / 10, after / 10))
        self.assertGreater(fast, 10, 'not enough catches in stride to judge')
        self.assertEqual(stalled, [], 'speed collapsed through the catch (seed, before, after)')


if __name__ == '__main__':
    unittest.main()
