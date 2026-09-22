"""The three modules composed into one play.

⚠️ EVERY FAULT PINNED HERE WAS INVISIBLE UNTIL THE MODULES RAN TOGETHER. Each of `field`,
`rush` and `coverage` passed its own suite before and after; the defects lived in the seams,
which is the whole reason composition was done offline before any engine wiring.
"""
import collections
import random
import statistics as st
import unittest

import initiative
import coverage as cov
import rush as R


# ⚠️ THE REAL COMPRESSED DISTRIBUTION, NOT A WIDE SYNTHETIC ONE. Measured over every active
# player with league compression applied: mean 80.6, sd 4.25, range 66-91. The fixture used
# to draw gauss(80, 9) clipped 55-99 -- a range of 44 against reality's 25, nearly twice as
# wide -- and every constant in this build was first tuned against it. `realroster_check.py`
# re-derived the two that mattered (rusher arc 14.0 -> 12.5, escape 0.72 -> 0.64) and at the
# corrected values this fixture read 57.9% pressure where real rosters read 36.3%.
# ⚠️ Real attributes are also CORRELATED (mean |r| 0.258 across 91 pairs, speed x agility
# +0.774) and these draws are independent, so this still OVERSTATES the gap between a good
# matchup and a bad one. It is a shape fixture; `realroster_check.py` is the rate authority.
REAL_ATTR_MEAN = 80.6
REAL_ATTR_SD = 4.25
REAL_ATTR_MIN = 66.0
REAL_ATTR_MAX = 91.2


def _play(rng, depth=5.0, patience=3, rushers=4, blitz=False,
          rushRating=80.0, qbPresence=80.0, prot=80.0):
    def p(m=REAL_ATTR_MEAN, s=REAL_ATTR_SD):
        return max(REAL_ATTR_MIN, min(REAL_ATTR_MAX, rng.gauss(m, s)))
    receivers = {'wr1': {'route': 'go'}, 'wr2': {'route': 'out'}, 'te': {'route': 'flat'}}
    for spec in receivers.values():
        spec.update(quickness=p(), physicality=p(), instinct=p(), focus=p())
    ru = [{'name': f'r{j}', 'rating': rushRating, 'speed': 80.0, 'blocker': prot}
          for j in range(rushers)]
    if blitz:
        ru.append({'name': 'b', 'rating': rushRating, 'speed': 80.0, 'blocker': None})
    off = {'qb': {'instinct': qbPresence, 'focus': qbPresence,
                  'poise': qbPresence, 'agility': qbPresence}}
    de = {'rushers': ru,
          'coverage': {s: {'coverage': p(), 'physicality': p(), 'technique': cov.PRESS,
                           'readChance': 0.35, 'closing': 1.0} for s in receivers}}
    c = {'receivers': receivers, 'patience': patience, 'throwBar': 52.0}
    return initiative.resolve(off, de, c, depth, rng)


def _rate(seed=1, n=3000, key='sack', **kw):
    rng = random.Random(seed)
    return sum(_play(rng, **kw)['outcome'] == key for _ in range(n)) / n


class ArrivingIsNotASacking(unittest.TestCase):
    """⚠️ THE COMPOSITION'S HEADLINE FINDING. `rush.py` returns the rusher who got home and
    was calibrated with ONE rusher standing in for the whole rush, so the caller had nothing
    to do but book a sack. A real play sends four, and four independent arrivals compounded
    to 49.5% "sacks" against a real ~7%. The missing step is the quarterback reacting."""

    def testTheQuarterbackGetsAReactionToPressure(self):
        rng = random.Random(7)
        arrivals = sacks = 0
        for _ in range(4000):
            r = _play(rng)
            arrivals += r['pressures']
            sacks += r['outcome'] == 'sack'
        self.assertGreater(arrivals, sacks * 1.5,
                           'every arrival is becoming a sack; the reaction is not firing')

    def testPocketPresenceDecidesWhoSurvivesIt(self):
        """⚠️ A signal the sim has never had — today nothing about the quarterback affects
        whether he is sacked."""
        poor = _rate(seed=3, qbPresence=REAL_ATTR_MIN)
        elite = _rate(seed=3, qbPresence=REAL_ATTR_MAX)
        self.assertGreater(poor, elite * 1.4,
                           f'pocket presence does not save him: {poor:.3f} vs {elite:.3f}')


class TheReactionIsPerRound(unittest.TestCase):
    """⚠️ Spending it for the whole PLAY put pressure->sack at 71% against a real ~20% —
    with four rushers the first arrival used it and every later one was a free sack.

    ⚠️ THE MECHANISM CHANGED AND THE PROPERTY DID NOT. `reactionSpent` was a flag reset at the
    top of every round; an escape now occupies `ESCAPE_SECONDS` of the clock and `PlayState.busy`
    reads it. The thing being protected is the same — a man who spun out of one rusher is not
    free game for the next one two beats later — so these assert the property rather than
    grepping for the old line, which is what let the previous version pass on a mechanism that
    no longer existed."""

    def testAnEscapeOccupiesRealTimeAndThenEnds(self):
        st = self._state()
        R = initiative._field.ROUND_SECONDS
        st.round, st.now = 3, 3 * R
        self.assertFalse(st.busy(3 * R), 'he starts the round free')
        st.busyUntil = st.now + initiative.ESCAPE_SECONDS
        self.assertTrue(st.busy(3 * R), 'the escape has to occupy him now')
        self.assertFalse(st.busy(4 * R), 'and it has to release him later in the down')

    def testTheEscapeIsShorterThanARound(self):
        """⚠️ Longer than a round and a second arrival in the SAME beat is a free sack, which
        is the 71% failure from the other direction."""
        self.assertGreater(initiative.ESCAPE_SECONDS, 0.0)
        self.assertLess(initiative.ESCAPE_SECONDS, initiative._field.ROUND_SECONDS)

    def testInitiativeIsGone(self):
        """⚠️ It ordered rushers who `continue`d, receivers with no branch, and the passer —
        one actor against nobody. A clock arbitrates overlapping actions now."""
        src = open('initiative.py').read()
        self.assertNotIn('def rollInitiative', src)
        self.assertNotIn('for entry in order:', src)

    def _state(self):
        return initiative.PlayState(
            {'qb': {'instinct': 80, 'focus': 80, 'poise': 80, 'agility': 80, 'accuracy': 80}},
            {'rushers': [{'name': 'r', 'rating': 80, 'speed': 80, 'blocker': 80}],
             'coverage': {'wr1': {'coverage': 80, 'speed': 80}}},
            {'receivers': {'wr1': {'route': 'go', 'speed': 80, 'hands': 80}}},
            5.0, __import__('random').Random(1))

    def testASpentReactionIsAPenaltyNotABrickWall(self):
        """⚠️ Hard failure was 13.0% of all arrivals, every one an automatic sack, and it put
        a floor under pressure->sack that no escape chance could reach."""
        self.assertLess(initiative.ESCAPE_SECOND_EFFORT, 1.0)
        self.assertGreater(initiative.ESCAPE_SECOND_EFFORT, 0.0)

    def testTheCeilingSitsAboveThePivot(self):
        """⚠️ Or the whole top half of the league clamps to one number and presence stops
        mattering — the flat constant this model removes, reintroduced at the top end."""
        self.assertGreater(initiative.ESCAPE_CEILING, initiative.ESCAPE_AT_PIVOT)


class EscapingEvadesTheRushNotOneMan(unittest.TestCase):
    def testStepUpRelocatesAwayFromEveryRusher(self):
        """⚠️ Pushing back only the arriving rusher left the others standing where they
        were, so a second arrival in the same beat was an automatic sack."""
        src = open('initiative.py').read()
        self.assertIn('for r in state.rushers:', src)


class TheRushPathIsAHypotenuse(unittest.TestCase):
    """⚠️ THE DEPTH INVERSION CAME BACK WEARING A THIRD CAUSE. `depth + arc` as a SUM made a
    deeper drop cost the rusher a full extra yard of travel per yard of depth, cancelling the
    extra round the drop buys him — a seven-step drop measured SAFER than the quick game."""

    def testDepthAndArcArePerpendicular(self):
        self.assertIn('math.hypot', open('rush.py').read())

    def testPathGrowsSublinearlyWithDepth(self):
        r0 = R.Rusher('x', 80, 80, blocker=80); r0.start(0.0)
        r7 = R.Rusher('x', 80, 80, blocker=80); r7.start(7.0)
        self.assertLess(r7.distance - r0.distance, 4.0,
                        'the path is growing with depth as if it were a sum')

    def testADeepDropIsStillMoreDangerous(self):
        self.assertGreater(_rate(seed=5, depth=7.0, patience=3),
                           _rate(seed=5, depth=1.5, patience=3))


class TheDropIsDerivedNotHandSet(unittest.TestCase):
    """⚠️ A flat 0.5 rounds/yard put a seven-step drop at 3.0 seconds against a real ~2.0s,
    and that timing error was most of why deep concepts sacked at 52%. The spatial model
    already knows how far a man moves in a round."""

    def testItComesFromBackpedalSpeed(self):
        src = open('rush.py').read()
        self.assertIn('BACKPEDAL_FRACTION', src)
        self.assertNotIn('DROP_ROUNDS_PER_YARD', src)

    def testSevenStepReachesTheTopInAboutTwoSeconds(self):
        import field
        self.assertAlmostEqual(R.dropRounds(7.0) * field.ROUND_SECONDS, 1.5, delta=0.8)


class ItProducesFootball(unittest.TestCase):
    """Measured over 15,000 composed dropbacks on a seed NOT used for tuning:

        sacks           6.75%   (real ~7%,  sim today 4.36%)
        pressure       33.76%   (real ~35%, sim today has NO concept of it)
        pressure->sack  20.0%   (real ~20%)
        completions     67.6%   (real ~65%, sim today 73.5%)
        interceptions   1.99%   (real ~2.3%, sim today 0.45%)

    ⚠️ FIVE AT ONCE, which the model it would replace cannot do: `calculateSackProbability`
    is a single curve with no notion of pressure, so the RELATIONSHIP between pressure and
    sacks cannot be right or wrong there, only absent.

    ⚠️ THE SACK RATE IS AN OUTPUT AND HAD TO BE RE-DERIVED TWICE. It was right at 6.94%,
    then the forced throw landed and took it to 3.69% without anything in the pass rush
    changing -- plays that used to end with the quarterback on the ground now ended with a
    bad ball. The fix was the ESCAPE chance, not the rusher's arc: shortening the arc buys
    the sacks back but runs pressure to 57%, which prices the whole rush off one number
    again. Tune the term the forced throw actually competes with.

    ⚠️ IT DISCRIMINATES ON BOTH SIDES: pass rush 3.25 / 6.78 / 9.97, and quarterback pocket
    presence 8.78 / 6.91 / 3.41 -- the second of which the sim has no concept of at all.
    """

    def testPassRushQualityDiscriminates(self):
        poor = _rate(seed=9, rushRating=REAL_ATTR_MIN)
        elite = _rate(seed=9, rushRating=REAL_ATTR_MAX)
        self.assertGreater(elite, poor * 1.5, f'flat rush: {poor:.3f} vs {elite:.3f}')

    def testPocketPresenceMattersAsMuchAsTheRush(self):
        """⚠️ Nearly 3x across the range, and the sim has nothing like it -- today no
        attribute of the quarterback affects whether he is sacked."""
        poor = _rate(seed=41, qbPresence=REAL_ATTR_MIN)
        elite = _rate(seed=41, qbPresence=REAL_ATTR_MAX)
        self.assertGreater(poor, elite * 1.8, f'{poor:.3f} vs {elite:.3f}')

    def testPressureRespondsToProtection(self):
        """⚠️ THIS FIXTURE IS NOT THE RATE AUTHORITY — `realroster_check.py` is.

        It pins every rusher and every blocker at exactly 80, which is a fixed EVEN matchup
        and not the league's average one, and it draws attributes independently where real
        ones correlate at a mean |r| of 0.258. It reads 58.6% pressure and 12.1% sacks where
        real rosters read 36.3% and 7.5%. Asserting a band here would be pinning a number
        about a league that does not exist -- which is exactly how the whole build came to
        be tuned against a spread three times too wide.

        So this asserts the SHAPE: pressure must respond to protection, in the right
        direction, by a real margin.
        """
        rng = random.Random(21)
        def pressureAt(prot, n=1500):
            return sum(_play(rng, prot=prot)['pressured'] for _ in range(n)) / n
        weak = pressureAt(REAL_ATTR_MIN)
        strong = pressureAt(REAL_ATTR_MAX)
        self.assertGreater(weak, strong * 1.15,
                           f'protection does not move pressure: {weak:.3f} vs {strong:.3f}')
        self.assertLess(strong, 0.95, 'pressure is saturated even behind elite protection')

    def testAnUnblockedBlitzerIsMoreDangerous(self):
        self.assertGreater(_rate(seed=13, blitz=True), _rate(seed=13, blitz=False))

    def testMostPressureNeverReachesHim(self):
        """⚠️ The third band. If disruption and arrival collapse back into one event,
        conversion returns to its ~34% floor and no constant can pull it down."""
        rng = random.Random(31)
        disrupted = reached = 0
        for _ in range(4000):
            r = _play(rng)
            disrupted += bool(r['pressured'])
            reached += bool(r['pressures'])          # ⚠️ PLAYS, not arrivals: `pressures`
        # counts events and can be >1 on a snap, so comparing it against a play count is
        # comparing two different units and fails on a model that is working.
        self.assertGreater(disrupted, reached * 1.3,
                           f'disruption and arrival have collapsed: {disrupted} vs {reached}')

    def testProtectionMatters(self):
        self.assertGreater(_rate(seed=17, prot=REAL_ATTR_MIN), _rate(seed=17, prot=REAL_ATTR_MAX))


class RoundsAreUnbounded(unittest.TestCase):
    """⚠️ Owner: rounds end when the play does. The cap is a runaway guard far above any
    real play, the free-agency draft's 100-round valve being the precedent."""

    def testTheCapIsAGuardNotADesignLimit(self):
        rng = random.Random(2)
        longest = max(_play(rng, depth=7.0, patience=4)['round'] for _ in range(2000))
        self.assertLess(longest, 40, 'plays are reaching the runaway guard')



class YardsAfterTheCatch(unittest.TestCase):
    """⚠️ YAC IS IN STRIDE + HOW OPEN + HOW MANY TO EVADE (owner), and the composed play was
    modelling none of the three.

    `resolveFlight` computed the separation at the catch and the pursuit THREW IT AWAY,
    planting the covering defender at a flat 2.2 yards whatever the throw had been — so a
    wide-open catch and a contested one produced an identical chase. Measured directly, the
    pursuit model separates them cleanly (11.2 yards against 2.6); it was never being told
    which had happened.

    Nothing modelled catching it IN STRIDE either, so a receiver who had to stop and turn
    back for a contested ball ran at the same speed as one taking it clean at full stride.

    And the defence was ONE MAN PER RECEIVER — `state.defenders` is keyed by receiver slot,
    so a two-receiver concept was pursued by two defenders while five stood on the field.
    A receiver clear of two men is never caught, which is the whole of why the open band ran
    to a 25-yard mean and league YAC to 22 against a real ~4.7.

    Measured over 16,000 dropbacks on a seed not used for tuning:

        separation      n     mean   p50    p90   ticks
        contested <1  520     0.55   0.0    1.5    1.27
        tight 1-2    1226     0.90   0.5    1.9    1.21
        some 2-3     3247     2.30   1.9    4.0    1.21
        open 3-4     2787     4.30   3.7    6.4    1.27
        wide 4+      1743     8.07   5.5    9.3    1.95
    """

    @staticmethod
    def _catches(n=4000, seed=90210):
        rng = random.Random(seed)
        def p(m=REAL_ATTR_MEAN, s=REAL_ATTR_SD):
            return max(REAL_ATTR_MIN, min(REAL_ATTR_MAX, rng.gauss(m, s)))
        rows = []
        for _ in range(n):
            rec = {'wr1': {'route': 'go'}, 'wr2': {'route': 'out'}, 'te': {'route': 'flat'}}
            for spec in rec.values():
                spec.update(quickness=p(), physicality=p(), instinct=p(), focus=p(),
                            hands=p(), speed=p())
            ru = [{'name': f'r{j}', 'rating': p(), 'speed': p(), 'blocker': p()}
                  for j in range(4)]
            de = {'rushers': ru,
                  'coverage': {s: {'coverage': p(), 'physicality': p(), 'instinct': p(),
                                   'focus': p(), 'speed': p(), 'ballSkills': p(),
                                   'technique': cov.PRESS, 'readChance': 0.35,
                                   'closing': 1.0} for s in rec}}
            r = initiative.resolve(
                {'qb': {'instinct': p(), 'focus': p(), 'poise': p(),
                        'agility': p(), 'accuracy': p()}},
                de, {'receivers': rec, 'patience': 3}, 5.0, rng)
            if r['outcome'] == 'complete':
                rows.append((r['sepAtCatch'], r['yac']))
        return rows

    def testAnOpenReceiverGainsMoreThanACoveredOne(self):
        """⚠️ The separation has to REACH the pursuit. It is computed at the catch and was
        being discarded, which made this comparison come out flat."""
        rows = self._catches()
        # ⚠️ BANDS SET TO WHAT THIS FIXTURE ACTUALLY PRODUCES. With real (narrow) attribute
        # spreads it yields separations of roughly -0.9 to 3.7, so a 4.0+ "open" band is
        # EMPTY and the comparison silently had nothing to compare.
        tight = [y for s, y in rows if s < 1.0]
        openn = [y for s, y in rows if s >= 2.5]
        self.assertTrue(tight and openn, 'no separation spread in the sample')
        self.assertGreater(sum(openn) / len(openn), sum(tight) / len(tight) * 3.0,
                           'being open buys nothing after the catch')

    def testTheGradientIsMonotonic(self):
        rows = self._catches()
        means = []
        for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 99)):
            b = [y for s, y in rows if lo <= s < hi]
            if b:
                means.append(sum(b) / len(b))
        self.assertEqual(means, sorted(means), f'not monotonic in openness: {means}')

    # ⚠️ THE IN-STRIDE MODEL IS GONE, AND THIS TEST WAS THE ONLY THING HOLDING IT UP.
    # `_inStrideSpeed` had no production caller -- the synthetic field that fed it was
    # replaced when the real field took over the carrier, and the function survived the
    # replacement with a test keeping it warm. The physics now produces what it approximated,
    # and produces it BETTER: it reads the receiver's own velocity at the catch rather than
    # his separation from a defender, so an UNCONTESTED underthrow -- nobody near him, he
    # stops and comes back alone -- is correctly a dead stop where the old model scored it
    # "wide open, full stride". Measured on a real deep ball: led ahead he keeps 8.4 yd/s and
    # gains 6.30 next tick; thrown behind him he is running at -179 degrees and his first
    # carrying tick goes BACKWARDS.

    def testTheWholeDefencePursues(self):
        """⚠️ One man per receiver meant a two-receiver concept was chased by two defenders
        while five stood on the field."""
        self.assertGreaterEqual(initiative.DEFENDERS_ON_FIELD, 5)

    def testTheTailIsKnownThin(self):
        """⚠️ 0.63% of catches gain 20+ against a real ~2.5%, and league YAC is 3.62 against
        ~4.7. With five defenders converging and no eleven-man field to spring through, the
        model is short of houses. Left measured rather than tuned."""
        rows = self._catches()
        big = sum(1 for _s, y in rows if y >= 20) / len(rows)
        self.assertLess(big, 0.05)

if __name__ == '__main__':
    unittest.main(verbosity=2)
