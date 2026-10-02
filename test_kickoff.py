"""Kickoffs on the physical field (`kickoff.py`): the traditional kickoff and the onside kick.

These pin behaviors, not the league's rates (those are the probe's)."""
import logging
import random
import sys
import types
import unittest

sys.path.insert(0, '.')
logging.disable(logging.CRITICAL)

import field_state as FS
import kickoff as K


def _kick(seed, onside=False):
    rng = random.Random(seed)
    kk, rr = K.harnessKickoff(rng)
    return K.resolveKickoff(kk, rr, rng, onside=onside)


class TheKick(unittest.TestCase):
    def testAMedianLegKicksItDeepWithFourSecondsOfHang(self):
        # NFL deep kicks (bdb_kickoff_flight.py): 71 yards from the tee after 4.0 s
        k = types.SimpleNamespace(legStrength=77.0, accuracy=100.0, skills=set(), slot='k')

        class Still:
            def gauss(self, mu, sd):
                return mu

            def random(self):
                return 0.9                        # not a directional kick

        ball, kick = K.kickDeep(None, k, 65.0, Still(), wind=(0.0, 0.0))
        self.assertAlmostEqual(65.0 - ball.at[0], 70.0, delta=3.0)
        self.assertAlmostEqual(kick['hang'], 4.1, delta=0.25)

    def testABiggerLegKicksItFurther(self):
        lo = K.kickoffSpeed(types.SimpleNamespace(legStrength=65.0, skills=set()))
        hi = K.kickoffSpeed(types.SimpleNamespace(legStrength=95.0, skills=set()))
        self.assertGreater(hi, lo)


class TheReturn(unittest.TestCase):
    def testAKickoffEndsSomewhereWithSomebody(self):
        seen = set()
        for seed in range(30):
            o = _kick(seed)
            seen.add(o['outcome'].split(',')[0])
            self.assertIn(o['possession'], ('receiving', 'kicking'))
            self.assertTrue(0.0 <= o['startYardLine'] <= 100.0, o)
        self.assertIn('touchback', seen)
        self.assertIn('return', seen)

    def testATouchbackIsAtTheTwentyFive(self):
        for seed in range(30):
            o = _kick(seed)
            if o['outcome'] == 'touchback':
                self.assertEqual(o['startYardLine'], K.KICKOFF_TOUCHBACK)
                self.assertEqual(o['possession'], 'receiving')

    def testHowDeepHeBringsItOutIsHisNerve(self):
        careful = types.SimpleNamespace(creativity=60.0, xFactor=60.0, discipline=100.0, poise=60.0)
        bold = types.SimpleNamespace(creativity=100.0, xFactor=100.0, discipline=60.0, poise=100.0)
        self.assertTrue(K.bringsItOut(careful, -2.0))           # in the field of play: always
        self.assertFalse(K.bringsItOut(careful, 3.0))
        self.assertTrue(K.bringsItOut(bold, 3.0))
        self.assertFalse(K.bringsItOut(bold, 8.0))

    def testEveryBlockerHasAMan(self):
        rng = random.Random(3)
        kk, rr = K.harnessKickoff(rng)
        field, tee = K._field(rng)
        K.alignKickoff(field, kk, rr, tee)
        field.returnLane = 0.0
        K.assignReturnBlocks(field)
        men = [a.objective.stalk for a in field.side(FS.OFFENSE) if a.slot != 'pr']
        self.assertEqual(len(men), 10)
        self.assertEqual(len(set(men)), 10)
        self.assertNotIn('k', men)                               # the kicker trails: the returner's to beat


class TheOnsideKick(unittest.TestCase):
    def testTheKickingTeamCannotTouchItBeforeTenYards(self):
        field = FS.FieldState(lineOfScrimmage=65.0)
        field.flipped = True
        c = field.addActor('c1', FS.DEFENSE, 60.0, 3.0, {}, 80.0)
        h = field.addActor('h1', FS.OFFENSE, 60.0, 3.0, {}, 80.0)
        ball = FS.LooseBall(60.0, 3.0, 0.0, 0.0, 0.0, 0.0)
        field.looseBall = ball
        state = {'touched': False}
        mayRecover = lambda a: K.mayRecover(field, a, 65.0, state)

        self.assertFalse(mayRecover(c))                          # five yards out, untouched
        self.assertTrue(mayRecover(h))
        self.assertTrue(mayRecover(c))                           # a receiver has touched it

    def testItEndsWithSomebodysBall(self):
        poss = set()
        for seed in range(30):
            o = _kick(seed, onside=True)
            poss.add(o['possession'])
            self.assertEqual(o['kind'], 'onside')
        self.assertIn('receiving', poss)


if __name__ == '__main__':
    unittest.main()
