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
        def width(sealed):
            f = _field()
            rb, cb = f.get('rb'), f.get('cb2')
            if not sealed:
                cb.objective = FS.PursueBall()      # nobody accounts for him
                f.get('wr2').objective = FS.LeadBlock()
            for _ in range(4):
                f.advance()
            return abs(rb.y)
        self.assertLess(width(True), width(False),
                        'sealing the corner did not let him turn up any sooner')

    def testAnInsideRunDoesNotStretch(self):
        f = _field(concept='inside')
        rb = f.get('rb')
        for _ in range(3):
            f.advance()
        self.assertLess(abs(rb.y), 7.0)

    def testHeGivesUpOnHisOwnWidthNotTheDefendersPosition(self):
        """⚠️ THE FIRST BUILD TURNED HIM UP WHENEVER ANYBODY WAS OUTSIDE HIM -- but a corner
        ALIGNED fourteen yards wide is not beating him to the corner, that is just where
        corners stand, so the sweep turned up on the second tick having stretched five yards."""
        f = _field()
        rb = f.get('rb')
        f.advance()
        self.assertEqual(rb.objective.intent(rb, f), 'stretch',
                         'he gave up the edge to a man who was merely aligned wide')

    def testOnceHeTurnsUpHeIsAnOrdinaryCarrier(self):
        """⚠️ NO SECOND CARRIER IMPLEMENTATION. Past the corner the daylight steering, the
        moves, the contact tail and the sideline are the same model an inside run uses."""
        f = _field()
        rb = f.get('rb')
        for _ in range(8):
            f.advance()
        self.assertTrue(rb.objective.turnedUp)
        self.assertIn(rb.objective.intent(rb, f), ('press', 'cut', 'free'))


class TheEdgeReadIsPerception(unittest.TestCase):
    def testABlockedManCannotSetAnEdge(self):
        f = _field()
        rb = f.get('rb')
        for d in f.side(FS.DEFENSE):
            d.y = rb.y + 8.0
            d.x = rb.x + 1.0
        self.assertLess(FS.edgeIsWon(f, rb, 1.0), 0.0)
        for d in f.side(FS.DEFENSE):
            d.engagedWith = 'ol1'
        self.assertGreater(FS.edgeIsWon(f, rb, 1.0), 0.0,
                           'a blocked man is still setting the edge')

    def testAManBehindThePlayIsNotContaining(self):
        f = _field()
        rb = f.get('rb')
        for d in f.side(FS.DEFENSE):
            d.x, d.y = rb.x - 20.0, rb.y + 8.0
        self.assertGreater(FS.edgeIsWon(f, rb, 1.0), 0.0)


if __name__ == '__main__':
    unittest.main()
