"""A quarterback's moves are his own (`FS.qbArsenalOf`; owner, 2026-10-16: *"ok lets move to the QB arsenal"*).

How many by his passing quality (accuracy, arm, vision, instinct), which by the contrasts between his attributes.
"""
import logging
import types
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import initiative as I


def _qb(f, **attrs):
    q = f.get('qb')
    for k, v in attrs.items():
        setattr(q, k, v)
    return q


def _flat(v):
    return dict(accuracy=v, armStrength=v, vision=v, instinct=v)


class HowManyAndWhich(unittest.TestCase):
    def testHowManyIsHisQuality(self):
        f = FS.FieldState(30.0).align()
        self.assertEqual([len(FS.qbArsenalOf(_qb(f, **_flat(v)))) for v in (60.0, 75.0, 82.0, 90.0, 97.0)],
                         [0, 1, 2, 3, 4])

    def testWhichIsWhoHeIs(self):
        f = FS.FieldState(30.0).align()
        cool = FS.qbArsenalOf(_qb(f, poise=97.0, armStrength=70.0, agility=70.0))
        runner = FS.qbArsenalOf(_qb(f, poise=70.0, armStrength=70.0, agility=97.0, vision=80.0))
        self.assertEqual(cool[0], 'pump fake')
        self.assertIn('escape', runner)
        self.assertNotIn('pump fake', runner)


class ThePumpFake(unittest.TestCase):
    class _Yes:
        def random(self):
            return 0.0

    def _pump(self, **qbAttrs):
        f = FS.FieldState(30.0).align()
        _qb(f, **qbAttrs)
        s = f.get('s')
        s.sinceDecision = 0.0
        st = types.SimpleNamespace(field=f, now=1.5, busyUntil=0.0, pumped=False)
        was = (FS.sideRandom, FS.readsTheEyes)
        FS.sideRandom = lambda *a, **k: self._Yes()
        FS.readsTheEyes = lambda d, fld: 'wr1' if d.slot == 's' else None   # the safety believes the stare at wr1
        try:
            did = I._pumpFake(st, {'slot': 'wr1'})
        finally:
            FS.sideRandom, FS.readsTheEyes = was
        return did, f, s, st

    def testTheManReadingHisEyesBites(self):
        did, f, s, st = self._pump(poise=97.0, **dict(_flat(90.0), armStrength=70.0))
        self.assertTrue(did)
        self.assertAlmostEqual(s.sinceDecision, -I.PUMP_BITE_SECONDS)
        self.assertAlmostEqual(st.busyUntil, 1.5 + I.PUMP_SECONDS)          # he spent the time with it cocked
        self.assertIn(('qb', 's', 'pump fake'), f.moveLog)

    def testOnlyAnOwnerAndOnceAPlay(self):
        did, f, s, st = self._pump(**_flat(60.0))
        self.assertFalse(did)
        self.assertEqual(s.sinceDecision, 0.0)
        did, f, s, st = self._pump(poise=97.0, **dict(_flat(90.0), armStrength=70.0))
        self.assertFalse(I._pumpFake(st, {'slot': 'wr1'}))                 # already pumped this play


class TheEscape(unittest.TestCase):
    """In the pocket a passer's only move is his escape (`FS.electEscape`)."""

    class _Yes:
        def random(self):
            return 0.0

    def testAnOwnerSpinsOutOfIt(self):
        f = FS.FieldState(30.0).align()
        q = _qb(f, agility=97.0, speed=92.0, **dict(_flat(85.0), armStrength=70.0))
        self.assertIn('escape', FS.qbArsenalOf(q))
        self.assertEqual(FS.electEscape(q, f.get('de'), self._Yes())[0], 'escape')

    def testAnEscapeArtistBacksHimselfToLeave(self):
        # owner: *"when I think escape I think dodging the rush and escaping the pocket"*: the same mobile passer, on the
        # same roll, leaves the pocket only if he owns the escape (`Passer._backsHimself`, `ESCAPE_LEAVES`)
        class Roll:
            def random(self):
                return 0.85
        leaves = []
        for owned in (True, False):
            f = FS.FieldState(30.0).align()
            q = _qb(f, agility=97.0, speed=92.0, **dict(_flat(85.0), armStrength=70.0))
            self.assertIn('escape', FS.qbArsenalOf(q))
            job = FS.Passer(depth=7.0)
            was = (FS.sideRandom, FS.ESCAPE_MOVE)
            FS.sideRandom, FS.ESCAPE_MOVE = (lambda *a, **k: Roll()), owned
            try:
                leaves.append(job._backsHimself(q, f))
            finally:
                FS.sideRandom, FS.ESCAPE_MOVE = was
        self.assertEqual(leaves, [True, False])

    def testWithoutItHeHasNoMoveInThePocket(self):
        f = FS.FieldState(30.0).align()
        q = _qb(f, **_flat(60.0))
        self.assertEqual(FS.electEscape(q, f.get('de'), self._Yes()), (None, 0.0))


class TheThrowOnTheRun(unittest.TestCase):
    """An owner pays a share of what moving, balance and flinching add to his release (`initiative.onTheRunShare`)."""

    def testAnOwnerPaysAShare(self):
        f = FS.FieldState(30.0).align()
        q = _qb(f, agility=97.0, **dict(_flat(85.0), vision=70.0))
        self.assertIn('throw on the run', FS.qbArsenalOf(q))
        self.assertEqual(I.onTheRunShare(q), I.THROW_ON_RUN_KEEPS)
        self.assertEqual(I.onTheRunShare(_qb(FS.FieldState(30.0).align(), **_flat(60.0))), 1.0)


class TheTouchThrow(unittest.TestCase):
    """An owner judges how far a lofted ball carries more finely (`initiative.TOUCH_CARRY_KEEPS`)."""

    def testOnlyAnOwnerHasIt(self):
        f = FS.FieldState(30.0).align()
        q = _qb(f, **dict(_flat(85.0), accuracy=97.0, armStrength=70.0))
        self.assertIn('touch throw', FS.qbArsenalOf(q))
        self.assertTrue(I.ownsTouchThrow(q))
        self.assertFalse(I.ownsTouchThrow(_qb(FS.FieldState(30.0).align(), **_flat(60.0))))


class TheAnticipation(unittest.TestCase):
    """An owner reads any route a beat before its break (`initiative.ownsAnticipation`)."""

    def testOnlyAnOwnerHasIt(self):
        f = FS.FieldState(30.0).align()
        q = _qb(f, **dict(_flat(85.0), instinct=97.0, armStrength=70.0))
        self.assertIn('anticipation', FS.qbArsenalOf(q))
        self.assertTrue(I.ownsAnticipation(q))
        self.assertFalse(I.ownsAnticipation(_qb(FS.FieldState(30.0).align(), **_flat(60.0))))


if __name__ == '__main__':
    unittest.main()
