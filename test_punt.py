"""Punts on the physical field (2026-10-01): the kicker performs the punt.

His leg sets how fast the ball comes off his foot, the kind of punt sets the angle (distance against hang), his
accuracy sets how far it strays. He picks the punt from the field: a boomer from deep, a pooch when his full kick
would carry inside their 10 (or the coffin corner, if it is in his game), a directional one away from a dangerous
returner. The returner reads it: field it, fair-catch it, or let it go. Coverage works a release against the vises.

Run: .venv/bin/python test_punt.py
"""
import logging
import os
import random
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
logging.disable(logging.CRITICAL)

import field_state as FS
import punt as PU


def _punter(leg=75.0, acc=80.0, skills=()):
    return types.SimpleNamespace(slot='p', x=60.0, y=0.0, legStrength=leg, accuracy=acc, skills=set(skills),
                                 creativity=80.0, xFactor=80.0, discipline=80.0)


class TheKick(unittest.TestCase):
    def testALegIsDistance(self):
        weak, strong = PU.kickSpeed(_punter(leg=55)), PU.kickSpeed(_punter(leg=99))
        self.assertGreater(PU.puntRange(strong, 58.0), PU.puntRange(weak, 58.0))

    def testHigherIsShorterAndHangsLonger(self):
        v = PU.kickSpeed(_punter())
        self.assertLess(PU.puntRange(v, PU.PUNT_ANGLE['standard']), PU.puntRange(v, PU.PUNT_ANGLE['distance']))
        self.assertGreater(PU.puntHang(v, PU.PUNT_ANGLE['standard']), PU.puntHang(v, PU.PUNT_ANGLE['distance']))

    def testAPoochIsShortNotHigh(self):
        """Owner, 2026-10-01: the high punts went so high and not far. The NFL's pooch (PFF 'Aussie') travels 40
        yards against a spiral's 48 and hangs 4.31 s against 4.46 -- taken off, not hung up."""
        f = FS.FieldState(lineOfScrimmage=FS.GOAL_LINE - 55.0)
        p = _punter()
        p.x = f.los + PU.PUNTER_DEPTH
        ball, kick = PU.kickPunt(f, p, 'pooch', FS.OWN_GOAL + PU.PUNT_POOCH_TARGET, 0.0, random.Random(3))
        full = PU.puntHang(PU.kickSpeed(p), PU.PUNT_ANGLE['standard'])
        self.assertLess(kick['hang'], full + 0.3)
        self.assertLess(kick['gross'], 45.0)

    def testAMedianLegIsAnNflPunt(self):
        """The reference, not a fit: a median leg's standard punt is about the NFL's median (46 yards from the line,
        4.4 s of hang: `tools/nfl_reference/bdb_punt.py`)."""
        v = PU.kickSpeed(_punter(leg=77))
        self.assertAlmostEqual(PU.puntRange(v, PU.PUNT_ANGLE['standard']) - PU.PUNTER_DEPTH, 46.0, delta=6.0)
        self.assertAlmostEqual(PU.puntHang(v, PU.PUNT_ANGLE['standard']), 4.4, delta=0.4)

    def testAccuracyIsWhereItGoes(self):
        def spread(acc):
            f = FS.FieldState(lineOfScrimmage=60.0)
            p = _punter(acc=acc)
            p.x = 74.5
            ys = []
            for i in range(300):
                ball, kick = PU.kickPunt(f, p, 'standard', None, 0.0, random.Random(i))
                if not kick['shank']:
                    ys.append(ball.at[1])
            m = sum(ys) / len(ys)
            return (sum((y - m) ** 2 for y in ys) / len(ys)) ** 0.5
        self.assertLess(spread(95.0), spread(65.0))


class WhichPunt(unittest.TestCase):
    def _field(self, losKicking):
        # the return team's frame: their goal is OWN_GOAL, the kick goes toward it
        f = FS.FieldState(lineOfScrimmage=FS.GOAL_LINE - losKicking)
        p = _punter()
        p.x = f.los + PU.PUNTER_DEPTH
        r = types.SimpleNamespace(agility=80.0, power=80.0)
        return f, p, r

    def testFromDeepHeBoomsIt(self):
        # ⚠️ OR KICKS IT TO THE SIDELINE (`PU.PUNT_SIDELINE`, 2026-10-15): NFL punters put ~10% out of bounds from their own
        # 10 as from midfield. From deep he never pooches; he kicks it long, at the man or at the boundary.
        f, p, r = self._field(15.0)
        kinds = {PU.choosePunt(f, p, r, random.Random(seed))[0] for seed in range(40)}
        self.assertIn('distance', kinds)
        self.assertTrue(kinds <= {'distance', 'directional'}, kinds)

    def testFromMidfieldHePoochesIt(self):
        f, p, r = self._field(55.0)
        self.assertEqual(PU.choosePunt(f, p, r, random.Random(1))[0], 'pooch')

    def testTheCoffinCornerIsASkill(self):
        f, p, r = self._field(55.0)
        p.skills = {'coffin_corner'}
        p.creativity = p.xFactor = 100.0
        kinds = {PU.choosePunt(f, p, r, random.Random(i))[0] for i in range(40)}
        self.assertIn('coffin', kinds)

    def testADangerousReturnerGetsKickedAwayFrom(self):
        f, p, r = self._field(40.0)
        r.agility = r.power = 95.0
        self.assertEqual(PU.choosePunt(f, p, r, random.Random(1))[0], 'directional')


class ThePlay(unittest.TestCase):
    def _punt(self, seed):
        rng = random.Random(seed)
        k, r, los, hy = PU.harnessPunt(rng)
        return PU.resolvePunt(k, r, rng, los=los, hashY=hy), los

    def testItIsAPlay(self):
        ends = set()
        for seed in range(12):
            o, los = self._punt(seed)
            ends.add(o['outcome'])
            self.assertIsNotNone(o['outcome'])
            base = PU.SNAP_SECONDS + PU.CATCH_TO_KICK_SECONDS
            late = PU.PUNT_BAD_SNAP_SECONDS[1] if o.get('badSnap') else 0.0
            self.assertGreaterEqual(o['operation'], base - PU.PUNT_HURRY_SECONDS - 0.07)
            self.assertLessEqual(o['operation'], base + late + 0.07)
            if o['outcome'] == 'touchback':
                self.assertAlmostEqual(o['spotReal'], FS.GOAL_LINE - 20.0)
        self.assertGreaterEqual(len(ends), 2)

    def testTheSameSeedIsTheSamePunt(self):
        self.assertEqual(self._punt(7)[0], self._punt(7)[0])

    def testCoverageWorksAReleaseAndChasesOnlyTheReturner(self):
        self.assertTrue(PU.CoverKick.releases)
        f = FS.FieldState(lineOfScrimmage=50.0)
        g = f.addActor('g1', FS.DEFENSE, 50.0, 10.0)
        p = f.addActor('p', FS.DEFENSE, 64.5, 0.0)
        f.addActor('pr', FS.OFFENSE, 15.0, 0.0)
        f.giveBall('p')                                   # his own punter has it before the kick
        job = PU.CoverKick(1.0, gunner=True)
        t = job.target(g, f, None)
        self.assertLess(t[0], 30.0, 'the gunner chased his own punter')


class TheRush(unittest.TestCase):
    def _field(self):
        f = FS.FieldState(lineOfScrimmage=50.0)
        f.flipped = True                  # the return team's frame, as `resolvePunt` sets it: the kick goes -x
        p = f.addActor('p', FS.DEFENSE, 64.5, 0.0)
        p.legStrength, p.accuracy, p.skills = 75.0, 80.0, set()
        f.addActor('pr', FS.OFFENSE, 15.0, 0.0)
        return f, p

    def testARusherInItsPathBlocksIt(self):
        f, p = self._field()
        r = f.addActor('f3', FS.OFFENSE, 63.0, 0.4)
        r.objective = PU.RushKick()
        ball, _k = PU.kickPunt(f, p, 'standard', None, 0.0, random.Random(1))
        self.assertEqual(PU.blockedBy(f, p, ball), 'f3')

    def testOneThatDidNotGetThereDoesNot(self):
        f, p = self._field()
        r = f.addActor('f3', FS.OFFENSE, 59.0, 0.4)
        r.objective = PU.RushKick()
        ball, _k = PU.kickPunt(f, p, 'standard', None, 0.0, random.Random(1))
        self.assertIsNone(PU.blockedBy(f, p, ball))

    def testTheShieldKnowsWhereItsPunterIsWithoutSeeingHim(self):
        f, p = self._field()
        pw = f.addActor('pw1', FS.DEFENSE, 59.0, 1.4)
        job = PU.Shield(pw.pos)
        r = f.addActor('f3', FS.OFFENSE, 55.0, 3.0)
        r.objective = PU.RushKick()
        pic = types.SimpleNamespace(field=f, get=lambda s: f.get(s) if s != 'p' else None,
                                    side=lambda side: [types.SimpleNamespace(slot=a.slot, x=a.x, y=a.y, job='RushKick')
                                                       for a in f.side(side) if a.slot == 'f3'],
                                    los=f.los)
        self.assertIsNotNone(job.target(pw, pic, None))
        self.assertEqual(job.committed, 'f3')

    def testABeatenProtectorChasesHisMan(self):
        # the wing had f1; f1 beat him and is now past his depth, between him and the punter -- still his man
        f, p = self._field()
        pw = f.addActor('pw1', FS.DEFENSE, 59.0, 2.5)
        job = PU.Shield(pw.pos)
        job.committed = 'f1'
        r = f.addActor('f1', FS.OFFENSE, 61.0, 2.0)
        r.objective = PU.RushKick()
        t = job.target(pw, f, None)
        self.assertEqual(job.committed, 'f1', 'the wing dropped the man who beat him')
        self.assertGreater(t[0], r.x, 'he should be getting back in front of him, toward the punter')

    def testAManPastHisBlockerIsAnybodys(self):
        # the wing still names f1, but f1 has run past him; the personal protector picks him up
        f, p = self._field()
        pw = f.addActor('pw1', FS.DEFENSE, 59.0, 2.5)
        pw.objective = PU.Shield(pw.pos)
        pw.objective.committed = 'f1'
        pp = f.addActor('pp', FS.DEFENSE, 61.0, 0.0)
        job = PU.Shield(pp.pos)
        pp.objective = job
        r = f.addActor('f1', FS.OFFENSE, 60.5, 1.8)
        r.objective = PU.RushKick()
        job.target(pp, f, None)
        self.assertEqual(job.committed, 'f1')

    def testABiggerRushHurriesThePunter(self):
        ops = {}
        for call in ('safe', 'block'):
            v = []
            for seed in range(30):
                rng = random.Random(500 + seed)
                k, r, los, hy = PU.harnessPunt(rng)
                r['call'] = call
                o = PU.resolvePunt(k, r, rng, los=los, hashY=hy, fake=None)
                if not o.get('badSnap') and o.get('operation') is not None:
                    v.append(o['operation'])
            ops[call] = sorted(v)[len(v) // 2]
        self.assertLess(ops['block'], ops['safe'] - 0.04, ops)

    def testTheCallMixIsTheNflMix(self):
        calls = [PU.returnCall(random.Random(i)) for i in range(4000)]
        self.assertAlmostEqual(calls.count('safe') / 4000.0, 0.50, delta=0.03)


class TheFake(unittest.TestCase):
    """Owner, 2026-10-01: *"nobody on the offense does anything until the person that the snap is going to receives the
    ball. on fake punter runs the whole offense just stays stationary"*."""
    def _lineBeforeTheBall(self, kind, seed):
        """How far the line has gone, or whether it has hold of a man, by the time the ball is caught."""
        rng = random.Random(seed)
        k, r, los, hy = PU.harnessPunt(rng)
        seen = {}
        orig = FS.FieldState.step

        def step(f, *a, **kw):
            if 'start' not in seen:
                seen['start'] = {s: (f.get(s).x, f.get(s).y) for s in PU.LINE}
            out = orig(f, *a, **kw)
            if f.ballCarrier is not None:
                seen['caught'] = True             # a pass is in the air with nobody holding it too: snap only
            if not seen.get('caught'):
                seen['moved'] = [s for s in PU.LINE if f.get(s).engagedWith or
                                 abs(f.get(s).x - seen['start'][s][0]) + abs(f.get(s).y - seen['start'][s][1]) > 0.3]
            return out
        FS.FieldState.step = step
        try:
            PU.resolvePunt(k, r, rng, los=45.0, hashY=hy, ytg=2.0, fake=kind)
        finally:
            FS.FieldState.step = orig
        return seen.get('moved', [])

    def testTheLineBlocksFromTheSnapOnEveryFake(self):
        for kind in ('snap', 'pass', 'punter run'):
            for seed in (1, 2, 3):
                self.assertGreaterEqual(len(self._lineBeforeTheBall(kind, seed)), 3,
                                        '%s %d: the line stood still through the snap' % (kind, seed))

    def testTheProtectionWorksInEitherFrame(self):
        # the punt is played in the return team's frame (kick goes -x) and the fake in the kicking team's (+x)
        self.assertEqual(PU._kickUpfield(types.SimpleNamespace(flipped=True)), -1.0)
        self.assertEqual(PU._kickUpfield(types.SimpleNamespace(flipped=False)), 1.0)


if __name__ == '__main__':
    unittest.main()
