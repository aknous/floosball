"""A sweep is a different play, not an emergent bounce.

⚠️ THE RUN GAME HAD ONE DIMENSION. Every carry was a north-south collision at the called hole:
the ball never travelled wider than 9.3 yards from centre against a sideline at 26.6, so
`Contain` had nothing to contain and `inBounds` never fired. Owner, 2026-09-06: *"in real
football, most runs in the 15-25 band seem to be where the runner bounces out to the sideline
and gets pushed out of bounds."*
"""
import unittest

import field_state as FS


def _field(gap='D-right', concept='sweep'):
    # ⚠️ AGAINST THE BASE FRONT, NOT A SLANT (2026-09-26). These pin the SWEEP's mechanics; with no
    # rng the linebacker's slant read is always right, and since the front owns gaps outside the
    # tackles a correct slant puts the end in the very D gap the fixture runs at -- the back then
    # bounces off a filled hole, which is right, and says nothing about stretching or turning up.
    real = FS.frontShiftRead
    FS.frontShiftRead = lambda rng, instinct, toward: 0
    try:
        f = FS.FieldState(lineOfScrimmage=25.0)
        f.align()
        f.assignRunObjectives(gap=gap, concept=concept)
    finally:
        FS.frontShiftRead = real
    return f


class ItIsACalledPlay(unittest.TestCase):
    def testTheCarrierKnowsHeIsSweeping(self):
        self.assertEqual(_field().get('rb').objective.concept, 'sweep')
        self.assertEqual(_field(concept='inside').get('rb').objective.concept, 'inside')

    def testLeadBlockersPullToThePerimeter(self):
        """Blocking the called gap while the ball runs fifteen yards wide is the offence
        solving a problem it no longer has."""
        wide = _field().get('hb').objective.gapY
        tight = _field(concept='inside').get('hb').objective.gapY
        self.assertGreater(abs(wide), abs(tight))

    def testSomebodySetsTheEdge(self):
        """⚠️ `Contain` HAS BEEN BUILT AND DORMANT because nothing attacked the perimeter. A
        sweep with no edge defender is a free lane, not a gamble."""
        held = [s for s, a in _field().actors.items()
                if isinstance(FS.liveObjective(a), FS.Contain)]
        self.assertTrue(held, 'nobody is setting an edge against a sweep')


class HeStretchesThenTurnsUp(unittest.TestCase):
    def testHeGoesWideBeforeHeGoesForward(self):
        f = _field()
        rb = f.get('rb')
        f.advance(); f.advance(); f.advance()
        self.assertGreater(abs(rb.y), 4.0, 'he never got width')
        self.assertLess(rb.x - f.los, 2.0, 'he went downhill instead of stretching it')

    def testASealedCornerLetsHimTurnUpSOONER(self):
        """⚠️ THE THRESHOLD ABOVE WAS 6.0 AND IT WAS MEASURING THE WRONG THING. It was set when
        receivers ran at the ball and never blocked a corner at all, so the back had to run
        himself to the sideline before the edge was ever his. Once the receiver walls the corner
        off, turning up INSIDE that block is the whole point of the play -- he reached 5.3 yards
        instead of 6.0 and the suite read it as a regression.

        So the claim is made properly: he stretches, and a corner who has been sealed lets him
        turn up EARLIER than one who is free. That is a comparison, not a magic number.
        """
        # ⚠️ MEASURED AT THE TURN, NOT FOUR LOOKS LATER (2026-10-03). Once turned he reads the ground and bends outward
        # with whatever room the defense leaves (`SWEEP_TURN_READS_GROUND`) -- a sealed corner leaves MORE room to bend
        # into -- so his width after the turn is no longer a proxy for when he turned. The claim is about the turn.
        def turnTick(sealed):
            f = _field()
            rb, cb = f.get('rb'), f.get('cb2')
            if not sealed:
                # nobody accounts for him: he keeps his contain and the receiver is out of the play. (Making him
                # PURSUE instead -- the old fixture -- sends him crashing inside at the ball, which hands the runner
                # the edge rather than taking it away; and a receiver merely re-jobbed as a lead blocker goes and
                # finds the same corner, so that was never unsealed either.)
                f.get('wr2').downFor = 99.0
            for t in range(8):
                f.advance()
                if getattr(rb.objective, 'turnedUp', False):
                    return t
            return 99
        # (with no pullers: running on a puller's hip holds the turn whichever way the corner goes, so the edge read is
        # only isolated without them -- `SWEEP_FOLLOWS_PULLER`)
        was = FS.SWEEP_PIN_AND_PULL
        FS.SWEEP_PIN_AND_PULL = False
        try:
            sealed, free = turnTick(True), turnTick(False)
        finally:
            FS.SWEEP_PIN_AND_PULL = was
        self.assertLessEqual(sealed, free, 'sealing the corner made him turn up later')

    def testAnInsideRunDoesNotStretch(self):
        # ⚠️ WHILE HE PRESSES THE HOLE, NOT AT A FIXED CLOCK (2026-10-09). This read his width at 2.25 s against half a
        # sweep's stretch, and on the combine's speed scale he covers more ground in that time: the same press-then-bounce
        # (C gap at ~4.5 yd, then a cut outside it) reached 8.5 yd where the slower back reached 6.3. A bounce after the
        # read is not a stretch; pressing his hole, he stays inside half a sweep's width.
        f = _field(concept='inside')
        rb = f.get('rb')
        pressed = 0
        for _ in range(5):
            f.advance()
            if rb.objective.intent(rb, f) == 'press':
                pressed += 1
                self.assertLess(abs(rb.y), FS.SWEEP_AIM_WIDTH / 2.0)
        self.assertGreater(pressed, 0, 'he never pressed the hole')

    def testHeGivesUpOnHisOwnWidthNotTheDefendersPosition(self):
        """⚠️ THE FIRST BUILD TURNED HIM UP WHENEVER ANYBODY WAS OUTSIDE HIM -- but a corner
        ALIGNED fourteen yards wide is not beating him to the corner, that is just where
        corners stand, so the sweep turned up on the second tick having stretched five yards."""
        f = _field()
        rb = f.get('rb')
        f.advance()
        # (a toss is a timed mesh now, so a tick in he may still be gathering into the pitch -- `SWEEP_TOSS`)
        self.assertIn(rb.objective.intent(rb, f), ('mesh', 'stretch'))
        self.assertFalse(rb.objective.turnedUp, 'he gave up the edge to a man who was merely aligned wide')

    def testOnceHeTurnsUpHeIsAnOrdinaryCarrier(self):
        """⚠️ NO SECOND CARRIER IMPLEMENTATION. Past the corner the daylight steering, the
        moves, the contact tail and the sideline are the same model an inside run uses."""
        f = _field()
        rb = f.get('rb')
        for _ in range(8):
            f.advance()
        self.assertTrue(rb.objective.turnedUp)
        self.assertIn(rb.objective.intent(rb, f), ('press', 'cut', 'free'))


def _outside(f):
    """The back already outside the end of his line, a yard behind it and standing still: the defender rules alone."""
    rb = f.get('rb')
    rb.x, rb.y = f.los - 1.0, 10.0
    rb.vxs = rb.vys = rb.currentSpeed = 0.0
    return rb


class TheEdgeReadIsPerception(unittest.TestCase):
    def testABlockedManCannotSetAnEdge(self):
        f = _field()
        rb = _outside(f)
        for d in f.side(FS.DEFENSE):
            d.y = rb.y + 8.0
            d.x = rb.x + FS.BODY_RADIUS            # inside his turn (it is never less than two bodies deep)
        self.assertLess(FS.edgeIsWon(f, rb, 1.0), 0.0)
        for d in f.side(FS.DEFENSE):
            d.engagedWith = 'ol1'
        self.assertGreater(FS.edgeIsWon(f, rb, 1.0), 0.0,
                           'a blocked man is still setting the edge')

    def testAReachNotYetWonIsStillTheEdgeAKickOutIsNot(self):
        f = _field()
        rb = _outside(f)
        # a corner on a receiver's block: a front body at the line would be the line's end (`edgeIsWon`), not this rule
        d, b = f.get('cb2'), f.get('wr2')
        for o in f.side(FS.DEFENSE):
            o.y, o.x = -20.0, rb.x - 9.0                  # everyone else out of the way
        d.x, d.y = rb.x + FS.BODY_RADIUS, rb.y + 3.0      # a defender outside him, at the corner
        d.engagedWith, b.engagedWith = 'wr2', 'cb2'
        b.x, b.y = d.x, d.y + 1.0                         # the blocker outside him: a reach not yet won
        self.assertLess(FS.edgeIsWon(f, rb, 1.0), 0.0, 'a man pinned from outside still owns the corner')
        b.y = d.y - 1.0                                   # the blocker inside him: sealed outside, a kick-out
        self.assertGreater(FS.edgeIsWon(f, rb, 1.0), 0.0, 'a man kicked out cannot set the edge')

    def testAManBehindThePlayIsNotContaining(self):
        f = _field()
        rb = _outside(f)
        for d in f.side(FS.DEFENSE):
            d.x, d.y = rb.x - 20.0, rb.y + 8.0
        self.assertGreater(FS.edgeIsWon(f, rb, 1.0), 0.0)


class TheCornerIsWhereTheLineEnds(unittest.TestCase):
    """2026-09-30, Film Room 1007/1028/1076/1410: the edge, the path and the turn."""

    def _clear(self, f, rb):
        for d in f.side(FS.DEFENSE):
            d.x, d.y = rb.x - 20.0, -20.0           # nobody on the defense in the play

    def testInsideHisOwnLineTheEdgeIsNotHis(self):
        f = _field()
        rb = f.get('rb')
        rb.y, rb.vxs, rb.vys = 1.0, 0.0, 0.0        # inside his tackle
        self._clear(f, rb)
        self.assertLess(FS.edgeIsWon(f, rb, 1.0), 0.0)

    def testAManDeeperThanHisTurnIsNotSettingTheEdge(self):
        f = _field()
        rb = _outside(f)
        rb.currentSpeed = 6.0
        self._clear(f, rb)
        cb = f.get('cb2')
        cb.x, cb.y = rb.x + 1.0, rb.y + 6.0          # at the corner: setting it
        self.assertLess(FS.edgeIsWon(f, rb, 1.0), 0.0)
        cb.x = rb.x + 15.0                           # fifteen yards downfield: the alley, not the corner
        self.assertGreater(FS.edgeIsWon(f, rb, 1.0), 0.0)

    def testHeStartsTheTurnBeforeTheCorner(self):
        f = _field()
        rb = f.get('rb')
        self._clear(f, rb)
        end = max(m.y for m in f.actors.values() if m.slot in FS._FRONT_BODIES and abs(m.x - f.los) < 3.0)
        rb.x, rb.y = f.los - 2.0, end - 0.2          # just inside the end of the line
        rb.vxs, rb.vys = 0.0, 0.0
        self.assertLess(FS.edgeIsWon(f, rb, 1.0), 0.0)
        rb.vys = 8.0                                 # going hard across: his turn carries him outside
        self.assertGreater(FS.edgeIsWon(f, rb, 1.0), 0.0)

    def testTurnedUpHisLaneIsWhereHeTurns(self):
        f = _field()
        rb = f.get('rb')
        for _ in range(8):
            f.advance()
        if rb.objective.turnedUp and rb.objective.laneY is not None:
            self.assertGreater(abs(rb.objective.laneY), abs(FS.GAPS[rb.objective.gap]) - 1e-6)


class APatientBackStaysOnHisBlockersHip(unittest.TestCase):
    """Film Room 1050 (owner, 2026-09-30): whether he waits for his lead's block is who he is (`_sweepLead`)."""

    def _setup(self, discipline, creativity, leadSpeed):
        f = _field()
        rb = f.get('rb')
        rb.x, rb.y, rb.vxs, rb.vys = f.los - 3.0, 3.0, 0.0, 6.0
        rb.discipline, rb.creativity, rb.xFactor = discipline, creativity, creativity
        for m in f.side(FS.OFFENSE):
            if m is not rb:
                m.engagedWith = None
                m.x, m.y, m.vxs, m.vys = f.los - 25.0, -20.0, 0.0, 0.0
        lead = f.get('te')
        lead.x, lead.y, lead.vxs, lead.vys = f.los - 1.0, 5.5, 0.0, leadSpeed
        return f, rb, lead

    def testPatientFollowsARealLead(self):
        f, rb, lead = self._setup(95.0, 65.0, 6.0)
        self.assertIs(rb.objective._sweepLead(rb, f, 1.0), lead)

    def testImpatientTakesTheCrease(self):
        f, rb, lead = self._setup(65.0, 95.0, 6.0)
        self.assertIsNone(rb.objective._sweepLead(rb, f, 1.0))

    def testNotBehindAManWalkingToABlock(self):
        f, rb, lead = self._setup(95.0, 65.0, 1.5)
        self.assertIsNone(rb.objective._sweepLead(rb, f, 1.0))


if __name__ == '__main__':
    unittest.main()
