"""Two real screens, both caught behind the line (owner, 2026-09-28: *"a lot of the screens dont seem
like normal screens, they are always in front of the line"*).

The receiver screen: the wide receiver steps back, the ball comes out now, and the tight end on his
side walls off the man over him. The back screen: the line and the tight end on one side pass-set
for a count, let the rush go and get out in front, and the ball goes over the rush to the back."""
import logging
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import floosball_game as G


def _pass(routes, screen):
    f = FS.FieldState(30.0).align()
    f.assignObjectives(routes=routes, coverage={'cb1': 'wr1', 'cb2': 'wr2'},
                       rush=('dl1', 'dl2', 'dl3', 'dl4'), dropDepth=7.0, screen=screen)
    return f, f.get('qb').playCall.screen


class TheReceiverScreen(unittest.TestCase):
    def setUp(self):
        self.f, self.call = _pass({'wr1': 'nowScreen', 'wr2': 'go'}, 'wr')

    def testTheTightEndOnHisSideBlocksForHim(self):
        wr, te = self.f.get('wr1'), self.f.get('te')
        self.assertEqual(self.call['target'], 'wr1')
        self.assertGreater(wr.y * te.y, 0.0, 'the fixture has the end on the receiver\'s side')
        self.assertEqual(self.call['blockers'], ('te',))
        self.assertIsInstance(te.objective, FS.ScreenBlock)
        self.assertEqual(self.call['releaseAt'], 0.0)

    def testTheEndLinesUpBesideHim(self):
        """(owner, 2026-09-28): the blocker starts next to the receiver, not twelve yards inside."""
        wr, te = self.f.get('wr1'), self.f.get('te')
        self.assertLessEqual(abs(te.y - wr.y), FS.SCREEN_WING_WIDTH + 0.01)
        self.assertLess(abs(te.y), abs(wr.y), 'he sets inside the receiver')

    def testTheWallHoldsHisManAndHoldsHimThroughTheThrow(self):
        """A released screen blocker drops the RUSH, not the man he went out to block; and the throw,
        which lets every pass block go, does not let his go."""
        te, cb = self.f.get('te'), self.f.get('cb1')
        te.engagedWith, cb.engagedWith = 'cb1', 'te'
        te.x, te.y = cb.x - 0.8, cb.y
        self.f._reformEngagements()
        self.assertEqual(te.engagedWith, 'cb1', 'the release rule let go of a man who is not the rush')
        self.f.throw('qb', 'wr1', (self.f.los - 1.0, self.f.get('wr1').y), 0.8)
        self.assertEqual(te.engagedWith, 'cb1', 'the throw let the wall go')

    def testHisRouteIsCaughtBehindTheLine(self):
        job = self.f.get('wr1').objective
        wr = self.f.get('wr1')
        tx, _ty = job.aim(wr.x, wr.speed, self.f.los, 0.0, y=wr.y)
        self.assertLess(tx, self.f.los, 'a screen is caught behind the line')

    def testTheEndGoesToTheManOverTheReceiverNotTheOneInFrontOfHim(self):
        """He walls off the corner, not the end he lined up across from (2026-09-28: he cannot SEE
        the receiver twelve yards to his side, so the catch is the call's spot, not a read)."""
        te = self.f.get('te')
        te.objective.target(te, FS.Picture(self.f, te), lambda s: self.f.get(s).pos)
        self.assertEqual(te.objective.stalk, 'cb1')


class HeTurnsUpfieldFromWhereHeCaughtIt(unittest.TestCase):
    """(Film Room play 1003, 2026-09-28): a receiver who caught a screen nineteen yards wide was
    handed the nearest RUN gap, eleven yards inside him, and ran laterally into the end.

    ⚠️ THE CALL'S CARRIER (`CarryTheBall`), which is what a catch hands over with the Carry skill off; with it on
    (`field_state.CARRY_SKILL`, 2026-10-14) the skill reads its own lanes and has no called lane to keep."""

    def setUp(self):
        self._was, FS.CARRY_SKILL = FS.CARRY_SKILL, False

    def tearDown(self):
        FS.CARRY_SKILL = self._was

    def testHisLaneIsWhereHeIsNotTheNearestGap(self):
        f, _call = _pass({'wr1': 'nowScreen', 'wr2': 'go'}, 'wr')
        wr = f.get('wr1')
        wr.x, wr.y = f.los - 1.4, -19.0
        f.assignCarryObjectives('wr1')
        job = wr.objective
        self.assertAlmostEqual(job.laneY, -19.0)
        self.assertLess(abs(job._laneAt(wr) - wr.y), 0.01)

    def testAHandoffStillRunsItsCalledGap(self):
        f, _call = _pass({'wr1': 'nowScreen', 'wr2': 'go'}, 'wr')
        f.assignCarryObjectives('rb', gap='B-left')
        self.assertIsNone(f.get('rb').objective.laneY)


class TheBackScreen(unittest.TestCase):
    def setUp(self):
        self.f, self.call = _pass({'wr1': 'go', 'wr2': 'go', 'rb': 'rbScreen'}, 'rb')

    def testTheLineAndTheEndOnOneSideAreTheWall(self):
        side = self.call['side']
        te = self.f.get('te')
        self.assertGreater(te.y * side, 0.0, 'the screen goes toward the tight end')
        line = [s for s in self.call['blockers'] if s in FS.OFFENSE_LINE]
        self.assertEqual(len(line), 2)
        for s in line:
            self.assertGreater(self.f.get(s).y * side, 0.0, f'{s} is on the other side')
        self.assertIn('te', self.call['blockers'])
        self.assertGreater(self.call['releaseAt'], 0.0, 'the line sells the pass set first')

    def testTheLineSetsThenLetsItsManGo(self):
        ol = [self.f.get(s) for s in self.call['blockers'] if s in FS.OFFENSE_LINE]
        self.assertTrue(all(isinstance(a.objective, FS.PassBlock) for a in ol))
        while self.f.clock < self.call['releaseAt'] + 0.6:
            self.f.step()
        for a in ol:
            self.assertIsInstance(a.objective, FS.ScreenBlock)
            self.assertTrue(FS.screenReleased(a))
            if a.engagedWith is not None:
                self.assertNotIn(self.f.get(a.engagedWith).slot, ('dl1', 'dl2', 'dl3', 'dl4', 'dl5'),
                                 f'{a.slot} was paired back onto the rush')

    def testTheConvoyKeepsItsJobAndItsManThroughTheCatch(self):
        """(owner, 2026-09-28: *"as soon as the RB catches it, the blockers immediately turn around
        and run towards the RB instead of hunting for defenders to block"*)."""
        while self.f.clock < self.call['releaseAt'] + 0.6:
            self.f.step()
        wall = [self.f.get(s) for s in self.call['blockers']]
        wall[0].objective.stalk = 'lb'
        self.f.assignCarryObjectives('rb')
        for a in wall:
            self.assertIsInstance(a.objective, FS.ScreenBlock, f'{a.slot} was re-aimed as a fresh lead blocker')
        self.assertEqual(wall[0].objective.stalk, 'lb', 'the catch made him forget his man')

    def testAConvoyManAheadOfTheBallDoesNotRunBackToIt(self):
        while self.f.clock < self.call['releaseAt'] + 0.6:
            self.f.step()
        rb = self.f.get('rb')
        rb.x, rb.y = self.f.los - 3.5, self.call['spot'][1]
        self.f.assignCarryObjectives('rb')
        a = self.f.get(self.call['blockers'][0])
        a.x, a.y, a.engagedWith = self.f.los + 1.0, rb.y, None
        a.objective.stalk = None
        tx, _ty = a.objective.target(a, FS.Picture(self.f, a), lambda s: self.f.get(s).pos)
        self.assertGreater(tx, rb.x + 1.0, 'he turned back to the ball instead of blocking in front of it')

    def testTheFarSideStillProtects(self):
        far = [s for s in FS.OFFENSE_LINE if s not in self.call['blockers']]
        while self.f.clock < self.call['releaseAt'] + 0.6:
            self.f.step()
        for s in far:
            self.assertFalse(FS.screenReleased(self.f.get(s)))

    def testTheBackReleasesAfterTheCountToASpotBehindTheLine(self):
        rb = self.f.get('rb')
        self.assertIsInstance(rb.objective, FS.ScreenRelease)
        self.assertFalse(rb.objective.released)
        while self.f.clock < self.call['releaseAt'] + 1e-6:
            self.f.step()
        while not rb.objective.released and self.f.clock < 3.0:
            self.f.step()
        self.assertTrue(rb.objective.released)
        tx, ty = FS.liveObjective(rb).aim(rb.x, rb.speed, self.f.los, self.f.clock, y=rb.y)
        self.assertLess(tx, self.f.los - 2.0)
        self.assertGreater(ty * self.call['side'], 0.0)


class TheQuickScreen(unittest.TestCase):
    """(owner, 2026-11-19: *"in my mind it should be a quick dropback and quick throw"*, `FS.SCREEN_QUICK`): on a receiver
    screen the passer takes one step behind the catch, and the ball is out once the receiver will be on his spot when it
    gets there -- not after he has set. Off, a Bubble whose first look read covered came back to the screen at 2.4 s."""

    def _releases(self, name, n=12):
        import random
        import initiative as I
        import realroster_check as RC
        out = []
        real, call = FS.FieldState.step, RC.callPass
        rec = {}

        def step(fld, *a, **kw):
            res = real(fld, *a, **kw)
            if fld.ball is not None and 'thrown' not in rec:
                rec['thrown'] = fld.clock
            return res
        FS.FieldState.step = step
        RC.callPass = lambda sit, _r: (name, 'short')
        try:
            for i in range(n):
                rec.clear()
                rng = random.Random(7700001 + i)
                of, d, con, dep, _r, _q = RC.buildPass(rng)
                I.resolve(of, d, con, dep, rng)
                if 'thrown' in rec:
                    out.append(rec['thrown'])
        finally:
            FS.FieldState.step, RC.callPass = real, call
        return sorted(out)

    def testHeTakesOneStepBehindTheCatch(self):
        if not FS.SCREEN_QUICK:
            self.skipTest('SCREEN_QUICK is off')
        f, _call = _pass({'wr1': 'nowScreen', 'wr2': 'go'}, 'wr')
        qb = f.get('qb')
        self.assertLessEqual(qb.objective.depth, max(f.los - qb.x, FS.UNDER_CENTRE_SNAP_DEPTH)
                             + FS.SCREEN_QUICK_STEP_YARDS + 1e-6)

    def testTheBallIsOutQuickly(self):
        if not FS.SCREEN_QUICK:
            self.skipTest('SCREEN_QUICK is off')
        for name in ('Screen', 'Bubble'):
            t = self._releases(name)
            self.assertGreaterEqual(len(t), 10, name)
            self.assertLess(t[len(t) // 2], 1.4, f'{name}: median release {t[len(t) // 2]:.2f} s')
            self.assertLess(t[-1], 2.0, f'{name}: slowest release {t[-1]:.2f} s')


class TheBookCarriesThem(unittest.TestCase):
    def testScreensAreShortThrowsOnTheirOwnDrop(self):
        for name in ('Screen', 'Bubble'):
            self.assertIn(name, G.PASS_POOLS_BY_TIER['short'], name)
            for tier in ('medium', 'long', 'deep'):
                self.assertNotIn(name, G.PASS_POOLS_BY_TIER[tier], f'{name} in the {tier} pool')
        # the back screen is in the book but never called (`BACK_SCREENS_CALLED`, owner 2026-10-30: cut it)
        for tier in ('short', 'medium', 'long', 'deep'):
            self.assertEqual('RBScreen' in G.PASS_POOLS_BY_TIER[tier], G.BACK_SCREENS_CALLED and tier == 'short', tier)
        self.assertEqual(G.passPlayBook['Screen']['dropback'], G.QbDropback.short)
        self.assertEqual(G.passPlayBook['RBScreen']['screen'], 'rb')
        self.assertEqual(G.passPlayBook['RBScreen']['progression'][0], 'rb')


if __name__ == '__main__':
    unittest.main()
