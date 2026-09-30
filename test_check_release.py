"""The pass game's outlet, its protection, and what the passer does when he has to let it go.

2026-09-25, "lets look at the pass next". Measured on real rosters at the start: 42% of aimed
throws complete against a real ~64%, 12% of dropbacks thrown away against ~3.5%, interceptions
around three times the real rate. The causes this file pins, each a behaviour rather than a dial:

- the back never ran a route, so a covered progression had no outlet (`CheckRelease`);
- a forced throw went to whoever the passer was looking at, not the best man he had read;
- the throwaway came before he considered a dump to an open outlet;
- pass protection paired the line in lane order, so the spare always fell on the right end, next
  to the extra blocker, while the left tackle blocked alone (`passProtection`);
- the rush ratings went to the front in slot order, putting both ends on the left (`RUSH_ORDER`).
"""
import logging
import random
import types
import unittest

logging.disable(logging.CRITICAL)

import field_state as FS
import initiative as I


def _passField(checkRelease=('rb',), routes=None, coverage=None):
    f = FS.FieldState(30.0).align()
    f.assignObjectives(routes=dict(routes or {'wr1': 'go', 'wr2': 'slant', 'rb': 'checkdown'}),
                       coverage=dict(coverage or {'cb1': 'wr1', 'cb2': 'wr2', 'lb': 'rb'}),
                       rush=('dl1', 'dl2', 'dl3', 'dl4'), checkRelease=checkRelease)
    return f


class TheBackCheckReleases(unittest.TestCase):
    def testHeBlocksFirstAndReleasesOffTheDrop(self):
        f = _passField()
        back = f.get('rb')
        self.assertIsInstance(back.objective, FS.CheckRelease)
        self.assertIsInstance(FS.liveObjective(back), FS.ProtectPocket, 'he starts in protection')
        releasedAt = setAt = None
        qb = f.get('qb')
        drop = back.playCall.dropDepth
        for _ in range(60):
            f.step()
            if setAt is None and qb.x <= f.los - drop + 0.5:
                setAt = f.clock
            if releasedAt is None and back.objective.released:
                releasedAt = f.clock
        self.assertIsNotNone(releasedAt, 'with nobody coming he gets out')
        self.assertGreaterEqual(releasedAt + 1e-9, setAt,
                                'and not before the passer has hit the top of his drop')
        self.assertIsInstance(FS.liveObjective(back), FS.RunRoute)

    def testOnceHeHasAManHeStaysIn(self):
        f = _passField()
        back = f.get('rb')
        back.engagedWith = 'lb'
        back.objective._live(back, f)
        self.assertTrue(back.objective.committed)
        back.engagedWith = None
        for _ in range(60):
            f.step()
        self.assertFalse(back.objective.released, 'a back who has blocked a man does not leave')

    def testABackStillBlockingIsNotARead(self):
        f = _passField()
        st = types.SimpleNamespace(field=f)
        self.assertIsNone(I._fieldOpenness(st, 'rb'))
        f.get('rb').objective.released = True
        f.get('rb').objective.runner = FS.RunRoute(route='checkdown', stemY=5.0)
        f.get('rb').objective.current = f.get('rb').objective.runner
        self.assertIsNotNone(I._fieldOpenness(st, 'rb'))

    def testTheCheckdownIsNotAnExtraBeat(self):
        # counting him as a read tripled sacks on four-man rushes
        self.assertEqual(I._patience({'patience': 3, 'checkRelease': ('rb',)}), 3)


def _readState(looks, openness):
    recs = [{'slot': s} for s in ('wr1', 'wr2', 'te', 'rb')]
    st = types.SimpleNamespace(receivers=recs, looks=dict(looks), qb={'vision': 100.0},
                               rng=random.Random(1))
    real = I._fieldOpenness
    I._fieldOpenness = lambda state, slot: openness.get(slot)
    return st, real


class HeThrowsToTheBestManHeHasSeen(unittest.TestCase):
    def testAForcedThrowGoesToTheBestLookSoFar(self):
        st, real = _readState({'wr1': 40.0, 'wr2': 5.0}, {'wr1': 38.0, 'wr2': 4.0, 'te': 60.0})
        try:
            best, o, seen = I._bestLookSoFar(st, {'order': ('wr1', 'wr2', 'te')}, 2)
        finally:
            I._fieldOpenness = real
        self.assertEqual(best['slot'], 'wr1', 'not the man he happened to be on, and not one unread')
        self.assertEqual(seen, 40.0, 'on the impression he formed, not a fresh look')

    def testTheOutletIsAlwaysInHisPicture(self):
        st, real = _readState({'wr1': 5.0}, {'wr1': 4.0, 'rb': 70.0})
        try:
            best, o, seen = I._bestLookSoFar(
                st, {'order': ('wr1', 'wr2', 'te'), 'checkRelease': ('rb',)}, 1)
        finally:
            I._fieldOpenness = real
        self.assertEqual(best['slot'], 'rb')

    def testABackStillBlockingIsNoOutlet(self):
        st, real = _readState({'wr1': 5.0}, {'wr1': 4.0, 'rb': None})
        try:
            best, o, seen = I._bestLookSoFar(
                st, {'order': ('wr1', 'wr2', 'te'), 'checkRelease': ('rb',)}, 1)
        finally:
            I._fieldOpenness = real
        self.assertEqual(best['slot'], 'wr1')


class TheLineSlidesAwayFromTheExtraBlocker(unittest.TestCase):
    def testTheCallIsTheTightestPairing(self):
        """Against the gap front (ends outside the tackles) each tackle takes his end and nobody
        crosses anybody: the uncovered man is whoever leaves the least lateral distance."""
        f = _passField(checkRelease=(), routes={'wr1': 'go', 'wr2': 'slant', 'te': 'dig'})
        call = FS.passProtection(f)
        self.assertEqual(len(call), 4)
        pairs = sorted(((f.get(o).y, f.get(d).y) for o, d in call.items()))
        self.assertEqual([p[1] for p in pairs], sorted(p[1] for p in pairs), 'two blockers cross')
        self.assertEqual(call.get('ol1'), 'dl1', 'the left tackle takes the end outside him')
        self.assertEqual(call.get('ol5'), 'dl4', 'the right tackle takes the end outside him')

    def testATieGoesAwayFromTheExtraBlocker(self):
        """With four rushers inside the tackles every choice costs the same, and the spare is on the
        side the extra blockers are not on (the H-back is right, so the left tackle is free)."""
        f = _passField(checkRelease=(), routes={'wr1': 'go', 'wr2': 'slant', 'te': 'dig'})
        for slot, y in (('dl1', -2.7), ('dl2', -0.5), ('dl3', 0.5), ('dl4', 2.7)):
            f.get(slot).y = y * FS.LINE_SPLIT          # inside the tackles at whatever spacing the line uses
        f.get('rb').y = 0.0
        f._protectionCall = None
        call = FS.passProtection(f)
        self.assertNotIn('ol1', call)
        self.assertEqual(sorted(call.values()), ['dl1', 'dl2', 'dl3', 'dl4'])

    def testOneCallForTheWholeLine(self):
        f = _passField(checkRelease=(), routes={'wr1': 'go', 'wr2': 'slant', 'te': 'dig'})
        f.step()
        committed = [f.get(s).objective.committed for s in FS.OFFENSE_LINE]
        taken = [c for c in committed if c]
        self.assertEqual(len(taken), len(set(taken)), f'two linemen on one man: {committed}')

    def testTheLineIsPairedByTheCall(self):
        f = _passField(checkRelease=(), routes={'wr1': 'go', 'wr2': 'slant', 'te': 'dig'})
        f.get('rb').y = 0.0
        call = FS.passProtection(f)
        # ⚠️ A PASS BLOCK BEGINS WHEN THEY MEET (2026-09-29, `PASS_ENGAGE_AT_CONTACT`): an edge block
        # first touches at ~1.2s in the NFL, so after half a second a tackle is still setting and not
        # yet engaged. What the call decides is WHO: each lineman commits to his man, and any man he
        # has his hands on is that one.
        for k in range(24):
            f.step()
            if k == 1:                               # the call is the man he sets to at the snap
                for ol, dl in call.items():
                    self.assertEqual(FS.liveObjective(f.get(ol)).committed, dl, f'{ol} should be on {dl}')
            for ol, dl in call.items():
                m = f.get(ol)
                self.assertIn(m.engagedWith, (None, dl), f'{ol} engaged somebody other than {dl}')


class TheEndsRushFromTheOutside(unittest.TestCase):
    def testTheFirstTwoRatingsGoToTheOutermostSlots(self):
        ends = I.RUSH_ORDER[:2]
        ys = sorted(FS.DEFENSE_ALIGNMENT[s][1] for s in FS.DEFENSE_LINE if FS.DEFENSE_ALIGNMENT[s][0] < 3.0)
        self.assertEqual(sorted(FS.DEFENSE_ALIGNMENT[s][1] for s in ends), [ys[0], ys[-1]])


if __name__ == '__main__':
    unittest.main()
