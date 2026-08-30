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


def _play(rng, depth=5.0, patience=3, rushers=4, blitz=False,
          rushRating=80.0, qbPresence=80.0, prot=80.0):
    def p(m=80.0, s=9.0):
        return max(55.0, min(99.0, rng.gauss(m, s)))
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
        poor = _rate(seed=3, qbPresence=68.0)
        elite = _rate(seed=3, qbPresence=94.0)
        self.assertGreater(poor, elite * 1.4,
                           f'pocket presence does not save him: {poor:.3f} vs {elite:.3f}')


class TheReactionIsPerRound(unittest.TestCase):
    """⚠️ Spending it for the whole PLAY put pressure->sack at 71% against a real ~20% —
    with four rushers the first arrival used it and every later one was a free sack."""

    def testASecondArrivalLaterInTheDownIsNotAutomatic(self):
        self.assertIn('st.reactionSpent = False', open('initiative.py').read(),
                      'the reaction must reset each round')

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
        poor = _rate(seed=9, rushRating=68.0)
        elite = _rate(seed=9, rushRating=94.0)
        self.assertGreater(elite, poor * 1.5, f'flat rush: {poor:.3f} vs {elite:.3f}')

    def testPocketPresenceMattersAsMuchAsTheRush(self):
        """⚠️ Nearly 3x across the range, and the sim has nothing like it -- today no
        attribute of the quarterback affects whether he is sacked."""
        poor = _rate(seed=41, qbPresence=66.0)
        elite = _rate(seed=41, qbPresence=96.0)
        self.assertGreater(poor, elite * 1.8, f'{poor:.3f} vs {elite:.3f}')

    def testPressureIsInTheRightBand(self):
        rng = random.Random(21)
        pressed = sum(_play(rng)['pressured'] for _ in range(4000)) / 4000
        self.assertTrue(0.22 <= pressed <= 0.48, f'pressure {pressed:.3f}')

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
        self.assertGreater(_rate(seed=17, prot=66.0), _rate(seed=17, prot=94.0))


class RoundsAreUnbounded(unittest.TestCase):
    """⚠️ Owner: rounds end when the play does. The cap is a runaway guard far above any
    real play, the free-agency draft's 100-round valve being the precedent."""

    def testTheCapIsAGuardNotADesignLimit(self):
        rng = random.Random(2)
        longest = max(_play(rng, depth=7.0, patience=4)['round'] for _ in range(2000))
        self.assertLess(longest, 40, 'plays are reaching the runaway guard')


if __name__ == '__main__':
    unittest.main(verbosity=2)
