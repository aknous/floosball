"""An archetype says WHAT a player does under duress — derived, never assigned.

⚠️ THE WHOLE DESIGN CONSTRAINT IN ONE LINE: BUILD IT FROM A CONTRAST, NEVER FROM A CLUSTER.
Generation makes good players good at everything, so every attribute correlates +0.33 to
+0.53 with overall rating and any single-attribute archetype is a rating ladder wearing a
costume. This codebase has been bitten by exactly that before — `flairOf` correlates +0.77
with `instinct`, which is why the audible grid uses `_undiscipline` instead.

Run: ./run_tests.sh archetypes
"""
import sys, os, random, collections, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import logging; logging.disable(logging.WARNING)
import unittest
import archetypes as A


class Attrs:
    def __init__(self, **kw):
        for n in A.MENTAL + A.PHYSICAL:
            setattr(self, n, kw.get(n, 78))
        self.pressureHandling = kw.get('pressureHandling', 0)


POCKET_COMPOSED = Attrs(creativity=88, xFactor=86, discipline=90, instinct=88, focus=88,
                        vision=90, agility=64, speed=64, accuracy=70, pressureHandling=6)
POCKET_RATTLED = Attrs(creativity=88, xFactor=86, discipline=90, instinct=88, focus=88,
                       vision=90, agility=64, speed=64, accuracy=70, pressureHandling=-7)
ATHLETE_COMPOSED = Attrs(creativity=70, xFactor=68, discipline=68, instinct=70, focus=68,
                         vision=70, agility=92, speed=94, accuracy=84, pressureHandling=6)
ATHLETE_RATTLED = Attrs(creativity=70, xFactor=68, discipline=68, instinct=70, focus=68,
                        vision=70, agility=92, speed=94, accuracy=84, pressureHandling=-7)


class TheFourQuadrants(unittest.TestCase):
    def testTheOwnersFourExamplesLandWhereHeSaidTheyWould(self):
        """⚠️ THE ENCOURAGING PART: the axes were chosen from the correlation structure, not
        from his list, and his four descriptions fall out of them unprompted —
        rolls out and makes a play / pulls it down and runs / throws it away / takes the
        sack."""
        self.assertEqual(A.archetypeOf(ATHLETE_COMPOSED), A.IMPROVISER)
        self.assertEqual(A.archetypeOf(ATHLETE_RATTLED), A.SCRAMBLER)
        self.assertEqual(A.archetypeOf(POCKET_COMPOSED), A.TECHNICIAN)
        self.assertEqual(A.archetypeOf(POCKET_RATTLED), A.STATUE)

    def testTheAxesAreINDEPENDENT(self):
        """Style must not move when only composure does, or the 2x2 is a 1x4."""
        self.assertEqual(A.styleAxis(POCKET_COMPOSED), A.styleAxis(POCKET_RATTLED))
        self.assertEqual(A.styleAxis(ATHLETE_COMPOSED), A.styleAxis(ATHLETE_RATTLED))


class ItIsNotARatingLadder(unittest.TestCase):
    """The failure mode this whole design exists to avoid."""

    def _league(self, n=400, seed=5):
        r = random.Random(seed)
        out = []
        for _ in range(n):
            # ⚠️ CORRELATED GENERATION, which is the realistic and the DANGEROUS case: good
            # players are good at everything, so a naive archetype tracks quality.
            #
            # ⚠️ AND THE MENTAL CLUSTER IS OFFSET ABOVE THE PHYSICAL ONE, because the real
            # league is — that offset is exactly what `STYLE_PIVOT` (21.4) encodes. A
            # generator that draws every attribute from one base centres the contrast on
            # ZERO and puts the whole synthetic league on the athlete side of the pivot,
            # which reads as "the archetype is broken" when it is the fixture that is wrong.
            # The `Scenario` harness has this same flaw and cannot show archetype variety
            # at all: its style axis runs -26.9 to -12.9, 0% on the pocket side.
            base = r.gauss(78, 7)
            a = Attrs(**{k: base + A.STYLE_PIVOT * (1 if k in A.MENTAL else -1) * 0.5
                         + r.gauss(0, 6) for k in A.MENTAL + A.PHYSICAL})
            a.pressureHandling = r.uniform(-10, 10)
            out.append((a, base))
        return out

    def testEveryQuadrantIsPopulated(self):
        counts = collections.Counter(A.archetypeOf(a) for a, _ in self._league())
        for k in A.ALL:
            self.assertGreater(counts[k], 10, f'{k} is nearly empty: {counts}')

    def testNoQuadrantIsTHEGOODONE(self):
        """⚠️ Measured on the real league at 192 players: 76.9 / 76.7 / 71.2 / 74.6, a
        5.6-point spread. If one archetype's mean pulls far away from the rest, the axis has
        become a proxy for quality and every bad quarterback is the same bad quarterback."""
        by = collections.defaultdict(list)
        for a, rating in self._league():
            by[A.archetypeOf(a)].append(rating)
        means = {k: st.mean(v) for k, v in by.items() if len(v) > 10}
        self.assertLess(max(means.values()) - min(means.values()), 7.0, means)

    def testRAISINGEVERYATTRIBUTEDoesNotChangeTheArchetype(self):
        """⚠️ The sharpest statement of rating-neutrality: make a player better at
        EVERYTHING and he is still the same kind of player."""
        for a in (POCKET_COMPOSED, ATHLETE_RATTLED):
            better = Attrs(pressureHandling=a.pressureHandling,
                           **{n: getattr(a, n) + 8 for n in A.MENTAL + A.PHYSICAL})
            self.assertEqual(A.archetypeOf(a), A.archetypeOf(better))


class TheBiasIsATiltNotAScript(unittest.TestCase):
    def testEachArchetypePrefersItsOwnWay(self):
        self.assertGreater(A.duressBias(A.IMPROVISER, 'escape'), 1.0)
        self.assertGreater(A.duressBias(A.SCRAMBLER, 'scramble'), 1.0)
        self.assertGreater(A.duressBias(A.TECHNICIAN, 'throwaway'), 1.0)
        self.assertGreater(A.duressBias(A.STATUE, 'sack'), 1.0)

    def testNOBODYISSCRIPTED(self):
        """⚠️ A Scrambler who ALWAYS runs is not an archetype, he is a scripted player."""
        for arch in A.ALL:
            for opt in ('escape', 'scramble', 'throwaway', 'sack'):
                self.assertLess(A.duressBias(arch, opt), 2.0, (arch, opt))
                self.assertGreater(A.duressBias(arch, opt), 0.5, (arch, opt))

    def testAnUnknownArchetypeIsNeutral(self):
        self.assertEqual(A.duressBias(None, 'escape'), 1.0)
        self.assertEqual(A.duressBias('nonsense', 'sack'), 1.0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
