"""Moves are the Carry skill's choices (owner, 2026-10-09): the juke.

A juke is real motion -- a lean one way for one of the defender's reactions, then a sideways planted cut -- chosen when
its line beats his best plain line by a margin his flair sets; and a runner who chooses his moves does not also get the
engine's dice moves (`field_state.electMove`)."""
import logging
import math
import os
import sys
import unittest

logging.disable(logging.CRITICAL)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools', 'viewer'))

import field_state as FS
import football_skills as SK
import value as V
import drills as D


def _jukeAt(speed, meet=0.9, anyWorth=True):
    """The juke he would throw at a man meeting him in `meet` seconds. `anyWorth`: the best juke whatever it is worth
    against his plain line -- the SHAPE of the move, which these tests pin, apart from whether value takes it."""
    f = FS.FieldState(30.0).align()
    for s in [s for s in f.actors if s not in ('rb', 's')]:
        del f.actors[s]
    rb, d = f.get('rb'), f.get('s')
    rb.x, rb.y = 30.0, 0.0
    d.x, d.y = 30.0 + speed * meet + 1.0, 0.3
    D._launch(rb, speed, 0.0)
    D._launch(d, -2.0, 0.0, face=(-1.0, 0.0))
    f.ballCarrier = 'rb'
    rb.push = d.push = FS.BALANCE_SAFE_SHARE
    c = SK.Carry(goalX=110.0)
    rb.objective, d.objective = c, SK.Tackle(goalX=110.0)
    pic = FS.Picture(f, rb)
    me = FS.moverOf(rb, pic, reaction=0.0)
    defs, reaches, obstacles = c._defenders(pic)
    fld = V.Field()
    best, _ = V.expectedYards(me, defs, fld, headings=SK.linesInView(rb, SK.CARRY_HEADINGS), reaches=reaches,
                              obstacles=obstacles, plant=SK.CUT_TURN_SECONDS)
    was = SK.jukeMargin
    if anyWorth:
        SK.jukeMargin = lambda a: -1e9
    try:
        return c._considerJuke(rb, pic, me, defs, reaches, obstacles, fld, best, best.yards)
    finally:
        SK.jukeMargin = was


class TheJuke(unittest.TestCase):
    def setUp(self):
        self.was = FS.BALANCE_ENABLED
        FS.BALANCE_ENABLED = True

    def tearDown(self):
        FS.BALANCE_ENABLED = self.was

    def testFlairSetsTheMargin(self):
        f = FS.FieldState(30.0).align()
        rb = f.get('rb')
        rb.creativity = rb.xFactor = 100.0
        showman = SK.jukeMargin(rb)
        rb.creativity = rb.xFactor = 60.0
        self.assertGreater(SK.jukeMargin(rb), showman)

    def testHeChoosesHisOwnMoves(self):
        self.assertTrue(SK.Carry.choosesMoves)

    def testTheFasterHeGoesTheSmallerTheFake(self):
        # owner: "theyd have to be running slow enough to keep their grip". A juke is a quick lean (the tracking: lateral
        # speed reversed by ~1.5-2 yd/s at ~5 yd/s), so the grip limit is the SIZE of the fake: his grip turns him
        # through `grip x jab / speed`, less the faster he goes. Not a speed cap.
        slow, fast = _jukeAt(7.0), _jukeAt(9.0)
        self.assertIsNotNone(slow)
        if fast is not None:
            self.assertLess(abs(fast['fake']), abs(slow['fake']))

    def testTheJabIsALeanNotAReversal(self):
        j = _jukeAt(7.0)
        cur = 0.0
        self.assertLess(abs(j['fake'] - cur), 45.0)                       # a lean toward the fake
        self.assertGreaterEqual(7.0 * abs(math.sin(math.radians(j['line'].heading - cur))) + 1e-9,
                                SK.JUKE_LATERAL_MIN)                              # carries him sideways the other way
        self.assertLess((j['fake'] - cur) * (j['line'].heading - cur), 0.0)              # the other way

    def testTheCutbackDoesNotBrake(self):
        # owner, 2026-10-09: *"fix the cutback speed"*. The tracking's juke keeps its speed through the reversal
        # (`bdb_juke.py`: along his line p50 5.7 yd/s through it), so the cutback asks for no braking: no chosen speed,
        # and an aim close enough to his course that his top speed along it still covers his speed.
        f = FS.FieldState(30.0).align()
        for s in [s for s in f.actors if s not in ('rb', 's')]:
            del f.actors[s]
        rb = f.get('rb')
        rb.x, rb.y = 30.0, 0.0
        D._launch(rb, 7.0, -1.5)
        f.ballCarrier = 'rb'
        c = SK.Carry(goalX=110.0)
        rb.objective = c
        c.cutback = 30.0
        tx, ty = c.target(rb, FS.Picture(f, rb), None)
        self.assertIsNone(rb.chosenSpeed)
        aim = math.atan2(ty - rb.y, tx - rb.x)
        cur = math.atan2(rb.vys, rb.vxs)
        sp = math.hypot(rb.vxs, rb.vys)
        self.assertGreater(aim, cur)                                                    # round toward the real line
        self.assertGreaterEqual(rb.topSpeed * math.cos(aim - cur) + 1e-6, sp)           # without braking
        self.assertEqual(c.intent(rb, f), 'cutting back')


if __name__ == '__main__':
    unittest.main()
