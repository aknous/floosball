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


class TheMuff(unittest.TestCase):
    def testAFairCatchIsNotMuffedAndAKickoffLessThanAPuntReturn(self):
        import punt as PU
        field = FS.FieldState(lineOfScrimmage=65.0)
        pr = field.addActor('pr', FS.OFFENSE, 10.0, 0.0, {'hands': 60.0}, 80.0)
        ball = types.SimpleNamespace(total=4.2)

        def rate(**kw):
            rng = random.Random(1)
            return sum(PU._muffs(pr, ball, field, rng, **kw) for _ in range(20000)) / 20000.0
        self.assertEqual(rate(fair=True), 0.0)                     # NFL: none in 1,640 fair catches
        punt, ko = rate(), rate(kind='kickoff')
        self.assertGreater(punt, 0.0)
        self.assertAlmostEqual(ko / punt, PU.MUFF_SHARE['kickoff'], delta=0.05)


class TheOtherKicks(unittest.TestCase):
    def testTheChoiceIsTheMoments(self):
        class Never:
            def random(self):
                return 0.999                      # past every share: kicked deep
        class Always:
            def random(self):
                return 0.0                        # the first kick on the moment's list
        self.assertEqual(K.kickoffChoice(1, 600, 0, Never()), 'deep')
        self.assertEqual(K.kickoffChoice(2, 60, 7, Always()), 'squib')         # the half ending
        self.assertEqual(K.kickoffChoice(4, 200, -3, Always()), 'pooch')       # behind late

    def testAPoochComesDownShortOfTheReturnerAndIsCaught(self):
        caught = 0
        for seed in range(20):
            rng = random.Random(seed)
            kk, rr = K.harnessKickoff(rng)
            o = K.resolveKickoff(kk, rr, rng, kind='pooch')
            self.assertEqual(o['style'], 'pooch')
            if o.get('caughtAt') is not None:
                caught += 1
                self.assertLess(65.0 - o['caughtAt'], K.RETURN_DEEP)           # in front of where he lined up
        self.assertGreater(caught, 15)

    def testASquibIsLiveAndBouncing(self):
        for seed in range(15):
            rng = random.Random(seed)
            kk, rr = K.harnessKickoff(rng)
            o = K.resolveKickoff(kk, rr, rng, kind='squib')
            self.assertEqual(o['style'], 'squib')
            self.assertIn(o['possession'], ('receiving', 'kicking'))

    def testTheFreeKickAfterASafetyIsFromTheTwenty(self):
        styles, free, normal = set(), [], []
        for seed in range(30):
            rng = random.Random(seed)
            kk, rr = K.harnessKickoff(rng)
            o = K.resolveKickoff(kk, rr, rng, safety=True)
            styles.add(o['style'])
            self.assertTrue(o['safety'])
            free.append(o['startYardLine'] if o['possession'] == 'receiving' else 100 - o['startYardLine'])
            normal.append(_kick(seed)['startYardLine'])
        self.assertEqual(styles, {'punt', 'deep'})                              # from the hand, or off the tee
        self.assertGreater(sum(free) / len(free), sum(normal) / len(normal) + 3.0)   # fifteen yards further back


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

        c.discipline = 100.0
        self.assertFalse(mayRecover(c))                          # five yards out, untouched: a disciplined man waits
        self.assertTrue(mayRecover(h))
        self.assertTrue(mayRecover(c))                           # a receiver has touched it

    def testAnEarlyTouchIsDeadThereForTheReceivers(self):
        # no penalties: a kicking-team hand on it short of ten downs it, and the receiving team has it at that spot
        ends = set()
        for seed in range(60):
            field = FS.FieldState(lineOfScrimmage=65.0, rng=random.Random(seed))
            field.flipped = True
            c = field.addActor('c1', FS.DEFENSE, 59.8, 3.0, {'discipline': 60.0}, 80.0)
            c.reaction = 0.0
            ball = FS.LooseBall(59.8, 3.0, 0.0, 0.0, 0.0, 0.0)
            ball.age = 1.0
            field.looseBall = ball
            state = {'touched': False}
            field.mayRecover = lambda a: K.mayRecover(field, a, 65.0, state)
            ends.add((FS.looseBallStep(field, 0.0) or (None,))[0])
        self.assertEqual(ends, {'early', None})                  # sometimes he grabs it, sometimes he waits

    def testItEndsWithSomebodysBall(self):
        poss = set()
        for seed in range(30):
            o = _kick(seed, onside=True)
            poss.add(o['possession'])
            self.assertEqual(o['kind'], 'onside')
        self.assertIn('receiving', poss)

    def testBothHopsGetKicked(self):
        styles = {_kick(seed, onside=True).get('style') for seed in range(30)}
        self.assertEqual(styles, {'pop', 'bouncer'})


class TheHop(unittest.TestCase):
    def testAPointTurnsPaceIntoHeight(self):
        # a ball rolling along that comes off a point stands up: it goes up, and slower
        class Always:
            def random(self):
                return 0.0
        b = K.HopBall(0.0, 0.0, 0.0, 10.0, 0.0, 0.0)
        b._point(Always())
        self.assertGreater(b.vz, 2.0)
        self.assertLess(b.vx, 10.0)

    def testAHopCanBeCaughtInTheAirAndAFumbleCannot(self):
        def chestHigh(ball):
            field = FS.FieldState(lineOfScrimmage=65.0)
            h = field.addActor('h1', FS.OFFENSE, 50.0, 0.0, {'hands': 100.0}, 80.0)
            h.reaction = 0.0
            ball.age = 1.0
            field.looseBall = ball
            ends = set()
            for i in range(40):
                ball.x, ball.y, ball.z, ball.vx, ball.vy, ball.vz = 50.3, 0.0, 1.3, 0.0, 0.0, 0.0
                ball.tried.clear()
                field.clock = float(i)
                ends.add((FS.looseBallStep(field, 0.0) or (None,))[0])
            return ends
        self.assertIn('scoop', chestHigh(K.HopBall(50.3, 0.0, 1.3, 0.0, 0.0, 0.0)))
        self.assertEqual(chestHigh(FS.LooseBall(50.3, 0.0, 1.3, 0.0, 0.0, 0.0)), {None})


if __name__ == '__main__':
    unittest.main()
