"""One carrier model. If you have the ball, you run with it.

⚠️ THERE WERE TWO, AND THE SECOND ONE DECIDED EVERY YARD AFTER A CATCH (owner, 2026-09-06:
*"I don't understand why there's a 'run' model. the receiver should use the same 'run the ball'
action that the runner does. the rule should be if they have the ball then run with it
(excluding QBs whose objective is to throw the ball first)."*)

A carry and a catch produce the same situation -- one man holding the ball with eleven trying
to bring him down -- and the engine answered it two ways: the run got objectives, engagements,
named tacklers and per-slice contact, while a completion left the field entirely for a
positions-and-speeds model. The seam was not a gap to close, it was a second model to delete.
"""
import random
import unittest

import field_state as FS
import initiative as I


class ThereIsOnlyOneCarrierLoop(unittest.TestCase):
    def testTheRunDelegatesToIt(self):
        import inspect
        src = inspect.getsource(I.resolveRun)
        self.assertIn('carryUntilDown', src, 'the run kept its own loop')

    def testTheCatchUsesTheSameOne(self):
        import inspect
        src = inspect.getsource(I._resolveThrow)
        self.assertIn('carryUntilDown', src, 'a completion still hands off elsewhere')
        self.assertNotIn('resolveCarrier(', src.replace('# ', ''),
                         'the second movement model is still live on the pass')


class WhoeverHasItCarriesIt(unittest.TestCase):
    def _field(self):
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.align()
        return f

    def testTheBallCarrierGetsTheCarryObjective(self):
        f = self._field()
        f.assignCarryObjectives('wr1')
        self.assertIsInstance(f.get('wr1').objective, FS.CarryTheBall)
        self.assertEqual(f.ballCarrier, 'wr1')

    def testHeEntersPastTheHandoffPhases(self):
        """⚠️ SAME OBJECTIVE, ENTERED AT THE DAYLIGHT PHASE. `CarryTheBall` opens with a mesh
        beat and a gap read, which are what a HANDOFF is -- a receiver who has just caught it
        has neither a mesh point nor a called hole. That shared daylight behaviour is the whole
        reason this is one action rather than two."""
        f = self._field()
        f.assignCarryObjectives('wr1')
        o = f.get('wr1').objective
        self.assertEqual(o.meshTicks, 0)
        self.assertTrue(o.committed)
        self.assertTrue(o.tookIt)

    def testEveryDefenderPursuesHim(self):
        f = self._field()
        f.assignCarryObjectives('wr1')
        kinds = {type(a.objective).__name__ for a in f.side(FS.DEFENSE)}
        self.assertTrue(kinds <= {'PursueBall', 'LastLine'}, kinds)

    def testTeammatesBlockForHim(self):
        f = self._field()
        f.assignCarryObjectives('wr1')
        others = [a for s, a in f.actors.items()
                  if a.side == FS.OFFENSE and s != 'wr1']
        self.assertTrue(all(isinstance(a.objective, FS.LeadBlock) for a in others))

    def testItReAimsRatherThanReAligns(self):
        """⚠️ `assignRunObjectives` MOVES THE TIGHT END into the backfield because it runs
        before the snap. Called at the catch, everybody is already where the play carried them
        and moving them would teleport the field."""
        f = self._field()
        f.get('te').x, f.get('te').y = 40.0, 9.0
        f.assignCarryObjectives('wr1')
        self.assertAlmostEqual(f.get('te').x, 40.0)
        self.assertAlmostEqual(f.get('te').y, 9.0)


class TheQuarterbackIsTheException(unittest.TestCase):
    """His objective is to throw it first. If he still has it at the end of that he is a
    carrier like anyone else -- which is what a scramble already is."""

    def testHeIsNotHandedACarryObjectiveWhileDroppingBack(self):
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.align()
        pass
        qb = f.get('qb')
        self.assertNotIsInstance(qb.objective, FS.CarryTheBall)

    def testButHeCarriesItOnceHeHasIt(self):
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.align()
        f.assignCarryObjectives('qb')
        self.assertIsInstance(f.get('qb').objective, FS.CarryTheBall)


class ACatchIsRunFromWhereItWasCaught(unittest.TestCase):
    def testYardsAreMeasuredFromTheCatchNotTheLine(self):
        """`startX` is what separates yards after the catch from total yards; without it a
        completion twenty yards downfield would report twenty yards of YAC."""
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.align()
        wr = f.get('wr1')
        wr.x = f.los + 14.0
        f.assignCarryObjectives('wr1')
        startX = wr.x
        out = I.carryUntilDown(f, 'wr1', random.Random(3), maxTicks=6, startX=startX)
        self.assertAlmostEqual(out['yards'], f.get('wr1').x - startX, places=5,
                               msg='YAC is not measured from the catch point')
        self.assertNotAlmostEqual(out['yards'], f.get('wr1').x - f.los, places=1,
                                  msg='the catch depth was counted as YAC')


if __name__ == '__main__':
    unittest.main()
