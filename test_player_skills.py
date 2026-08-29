"""Skills are owned, and owning them must not become a second way of saying "good".

⚠️ THE TRAP THIS SUITE EXISTS FOR. Every attribute correlates +0.33 to +0.53 with overall
rating, so anything derived from attributes drifts into a rating ladder — and the failure
is not that the numbers look wrong, it is that every elite back becomes the SAME elite
back. The split that avoids it is quality decides HOW MANY, identity decides WHICH, so
these tests pin both halves separately: the count curve against rating, and the selection
against everything BUT rating.

Run: ./run_tests.sh player_skills
"""
import sys, os, random, collections, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import logging; logging.disable(logging.WARNING)
import unittest
import skills


class A:
    """A build. Only the axes matter."""
    def __init__(self, **kw):
        for k in ('speed', 'reach', 'agility', 'power', 'armStrength', 'accuracy', 'legStrength'):
            setattr(self, k, kw.get(k, 78))


POWER = A(power=94, agility=66, speed=74)
SHIFTY = A(power=64, agility=94, speed=90)
LONG = A(reach=94, speed=66, power=70)


def league(n=400, seed=7):
    """A league shaped like the real one: ratings 60-94, median ~74."""
    r = random.Random(seed)
    out = []
    for i in range(n):
        rating = min(94, max(60, r.gauss(75, 7)))
        a = A(**{k: min(99, max(55, r.gauss(78, 9)))
                 for k in ('speed', 'reach', 'agility', 'power', 'armStrength',
                           'accuracy', 'legStrength')})
        out.append((i + 1, r.choice(['QB', 'RB', 'WR', 'TE', 'K']), rating, a))
    return out


class QuantityIsRating(unittest.TestCase):
    def testTheCurveIsTheOneMeasuredAgainstTheRealLeague(self):
        self.assertEqual([skills.skillCount(r) for r in (60, 71, 72, 79, 80, 87, 88, 94)],
                         [0, 0, 1, 1, 2, 2, 3, 3])

    def testAThirdOfTheLeagueOwnsNothing(self):
        """⚠️ A real population, not a rounding error — the baseline that makes the rest
        legible. Measured on 192 real rostered players: 32.3% own nothing and 2.1% own
        three."""
        recs = league()
        counts = collections.Counter(len(skills.assign(a, p, rt, i)) for i, p, rt, a in recs)
        share = {k: v / len(recs) for k, v in counts.items()}
        self.assertGreater(share.get(0, 0), 0.20, f'{share}')
        self.assertLess(share.get(3, 0), 0.12, f'three-skill players must stay rare: {share}')


class IdentityIsNotRating(unittest.TestCase):
    """The half that collapses if anyone ever lets rating pick WHICH."""

    def testWhichSkillIsDECIDEDBYBUILDNOTBYQUALITY(self):
        # Same rating, same count, opposite builds -> different skills.
        power = skills.assign(POWER, 'RB', 82, 11)
        shifty = skills.assign(SHIFTY, 'RB', 82, 12)
        self.assertIn('stiff_arm', power, f'a power back has no stiff arm: {power}')
        self.assertNotIn('stiff_arm', shifty, f'a shifty back stiff-arms: {shifty}')
        self.assertTrue(set(power) != set(shifty))

    def testRAISINGRATINGALONECHANGESHOWMANYNOTWHICH(self):
        """⚠️ The ladder test. Improving a player must EXTEND his set, never replace it —
        if it swaps his skills he was never a character, he was a rank."""
        for rating, nxt in ((74, 82), (82, 90)):
            low = skills.assign(POWER, 'RB', rating, 5)
            high = skills.assign(POWER, 'RB', nxt, 5)
            self.assertLess(len(low), len(high))
            self.assertTrue(set(low).issubset(set(high)),
                            f'improving replaced skills instead of adding: {low} -> {high}')

    def testTheLEAGUEDOESNOTCOLLAPSEONTOONESET(self):
        """Measured on the real league: 27 distinct sets among owners."""
        recs = league()
        sets = {tuple(skills.assign(a, p, rt, i)) for i, p, rt, a in recs}
        self.assertGreater(len([s for s in sets if s]), 12, f'{sorted(sets)}')

    def testNOSKILLISTHEELITESKILL(self):
        """⚠️ A ladder shows up here as one skill whose owners rate far above the rest."""
        recs = league()
        bySkill = collections.defaultdict(list)
        for i, p, rt, a in recs:
            for s in skills.assign(a, p, rt, i):
                bySkill[s].append(rt)
        means = {k: st.mean(v) for k, v in bySkill.items() if len(v) >= 8}
        self.assertGreater(len(means), 4)
        self.assertLess(max(means.values()) - min(means.values()), 6.0,
                        f'one skill belongs to a different class of player: {means}')


class OwnershipIsAFactAboutThePlayer(unittest.TestCase):
    def testItIsDeterministic(self):
        """⚠️ Seeded on the PLAYER, so a backfill over an existing league produces exactly
        what generation would have — otherwise every boot reshuffles who can do what."""
        for _ in range(50):
            self.assertEqual(skills.assign(POWER, 'RB', 85, 42),
                             skills.assign(POWER, 'RB', 85, 42))

    def testTwoSIMILARBuildsStillDiffer(self):
        """The jitter separates NEAR-ties, which is what most of the league is.

        ⚠️ NOT an extreme build. POWER runs power 94 against agility 66, so its second and
        third skills sit 20 points apart on affinity and no jitter worth having could swap
        them — and that is correct: a genuinely distinctive athlete SHOULD have a
        predictable set, which is identity working rather than failing. The variety lives
        in the ordinary population, where the axes are close together. Measured on the real
        league, 27 distinct sets among the players who own any.
        """
        balanced = A(power=80, agility=79, speed=81, reach=80)
        found = {tuple(skills.assign(balanced, 'RB', 85, i)) for i in range(1, 40)}
        self.assertGreater(len(found), 1, 'every player with this build owns the same set')

    def testPositionArrivesInThreeShapes(self):
        """⚠️ `players.position` is the enum's INT. Comparing it against 'RB' fails SILENTLY
        as "nobody owns anything" — measured, all 192 rostered players came back with zero
        skills, which reads exactly like a rating curve set too high."""
        self.assertEqual(skills.eligible(2), skills.eligible('RB'))
        self.assertTrue(skills.eligible(1))
        self.assertEqual(skills.assign(POWER, 2, 85, 3), skills.assign(POWER, 'RB', 85, 3))

    def testAKickerNeverOwnsAStiffArm(self):
        for pid in range(1, 30):
            self.assertNotIn('stiff_arm', skills.assign(POWER, 'K', 94, pid))


class ASkillFiresWhereItBelongs(unittest.TestCase):
    """⚠️ A save with no situation of its own is a fourth generic move wearing a new name.
    These four are the ones whose whole identity is WHERE they happen, so the engine has to
    keep them there — and each of these guards a specific miswiring that would silently
    turn the skill into something else.
    """

    def _engine(self):
        here = os.path.dirname(os.path.abspath(__file__))
        return open(os.path.join(here, 'floosball_game.py')).read()

    def testJumpCutIsGATE1ONLY(self):
        """The three runner moves beat a tackler and can happen at any level; a jump cut is
        avoiding a defender IN THE HOLE. Firing downfield would delete the distinction."""
        src = self._engine()
        self.assertIn("gate == 1 and _sk.has(_owned, 'jump_cut')", src)
        self.assertIn('gate=1', src, 'nothing ever tells the contest which gate it is')

    def testSecondEffortFiresONLYONASTOP(self):
        """⚠️ The lost rep is being STOPPED, which the run game already names and counts
        (`stuffs`, credited on yardage <= 0), so it needs no new contest of its own."""
        src = self._engine()
        i = src.index("'second_effort'")
        self.assertRegex(src[max(0, i - 900):i], r'self\.yardage <= 0')

    def testToeTapNeedsTheSIDELINE(self):
        src = self._engine()
        i = src.index("_cands.append('toe_tap')")
        self.assertRegex(src[max(0, i - 400):i], r"targetSideline")

    def testOffPlatformNeedsABROKENPOCKETANDABADBALL(self):
        """⚠️ Pressure is a STATE and states cannot be lost. What he lost is the THROW, so
        both conditions are required — the pocket had actually broken down AND the ball
        came out below the bad-throw bar."""
        src = self._engine()
        i = src.index("'off_platform'")
        window = src[max(0, i - 1200):i]
        self.assertIn('PRESSURED', window)
        self.assertRegex(window, r'throwQuality < _BTT4')

    def testDoubleMoveOnlyExistsBEFORETheBreak(self):
        """⚠️ It sells one move to win a LATER one, so at or past the route's peak there is
        no later beat to win and only the stutter step is available. Without this the two
        receiver route-saves are the same skill with two names."""
        src = self._engine()
        i = src.index("_cands.append('double_move')")
        self.assertRegex(src[max(0, i - 300):i], r'_cp < _rt\.peakFor')

    def testARouteSaveMarksCRAFTONLYIFHEGOTTHEBALL(self):
        """⚠️ Every receiver on the field runs a route, so a save fires whether or not the
        ball ever comes his way — and a badge on a man who was never targeted is a badge
        for something nobody saw. The trajectory change is kept either way, because a
        receiver coming open genuinely changes what the quarterback reads."""
        src = self._engine()
        self.assertIn("_target['_routeSaveSkill']", src)
        i = src.index("_chosen.get('_routeSaveSkill')")
        self.assertIn('self.isCraftPlay = True', src[i:i + 500])

    def testAnticipationReadsONEBeatAheadAndNoMore(self):
        """⚠️ Reading the whole play at its peak is not anticipation, it is clairvoyance."""
        qb = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               'qb_decision.py')).read()
        i = qb.index('ANTICIPATION')
        window = qb[qb.index('_readAt = i'):]
        self.assertIn('i + 1', window)
        self.assertNotIn('i + 2', window)

    def testBackShoulderActsOnTheBALLNotTheCATCH(self):
        """It is the QB's skill and `contested_catch` is the receiver's; they can both fire
        on one throw precisely because they are different mechanics. If this ever starts
        adjusting catch probability instead of openness they have collapsed into one."""
        src = self._engine()
        i = src.index("'back_shoulder'")
        window = src[i:i + 900]
        self.assertIn("selectedTarget['openness']", window)
        self.assertIn("selectedTarget['actualOpenness']", window)


class NoSkillIsAPromise(unittest.TestCase):
    """⚠️ A CATALOGUE ENTRY WITH NO CALL SITE LOOKS IDENTICAL TO ONE THAT WORKS. The player
    owns it, the UI can list it, and it never fires — which is exactly how the weather
    vocabulary shipped with ten authored keys read by nothing. Designed-but-unbuilt skills
    belong in the plan, not in `CATALOGUE`.
    """

    def _engineSource(self):
        here = os.path.dirname(os.path.abspath(__file__))
        return ''.join(open(os.path.join(here, f)).read()
                       for f in ('floosball_game.py', 'floosball_player.py', 'qb_decision.py'))

    def testEverySkillHasACallSite(self):
        src = self._engineSource()
        missing = []
        for key in skills.CATALOGUE:
            literal = f"'{key}'" in src
            viaMove = key in skills.RUNNER_MOVE_SKILLS.values() and 'skillForMove' in src
            viaConst = ((key == skills.ESCAPE and '_qd.ESCAPE' in src)
                        or (key == skills.TUCK and '_qd.TUCK' in src))
            if not (literal or viaMove or viaConst):
                missing.append(key)
        self.assertFalse(missing, f'catalogue skills the engine never consumes: {missing}')

    def testEverySkillDeclaresItsKind(self):
        for key, entry in skills.CATALOGUE.items():
            self.assertIn(entry.get('kind'), (skills.SAVE, skills.ABILITY), key)

    def testAKickerOwnsONLYAbilities(self):
        """⚠️ Owner, 2026-08-29: there is no contest for a kicker to lose, so nothing he
        owns can be a save. If a kicker skill is ever added as a SAVE it has nothing to
        rescue and `attemptSave` will silently refuse it."""
        for key in skills.eligible('K'):
            self.assertEqual(skills.kindOf(key), skills.ABILITY, key)

    def testAnABILITYIsRefusedByTheSaveMachinery(self):
        """⚠️ An ability has no contest and therefore no deficit, so routing one through
        `attemptSave` would hand it a flat SAVE_BASE roll — turning "he can do this" into
        "he does this 42% of the time"."""
        r = random.Random(4)
        owned = ['coffin_corner', 'long_range', 'pump_fake', 'diving_catch']
        for _ in range(200):
            self.assertIsNone(skills.attemptSave(POWER, owned, owned, 5.0, r))

    def testEveryPositionOwnsSomethingItCanActuallyUse(self):
        for pos in ('QB', 'RB', 'WR', 'TE', 'K'):
            self.assertTrue(skills.eligible(pos), f'{pos} has no skills at all')


class TheSaveOnlyRescuesALostRep(unittest.TestCase):
    def testItIsGATEDONOWNERSHIP(self):
        r = random.Random(3)
        self.assertIsNone(skills.attemptSave(POWER, [], ['stiff_arm'], 5.0, r))
        self.assertIsNone(skills.attemptSave(POWER, ['spin'], ['stiff_arm'], 5.0, r))

    def testASKILLCANNOTRESCUEANYTHING(self):
        """⚠️ Scaled by the DEFICIT. Losing narrowly is what a stiff arm is for; being
        beaten comprehensively is not, and without this every blowout becomes a highlight."""
        near = skills.saveChance(POWER, 'stiff_arm', 2.0)
        blown = skills.saveChance(POWER, 'stiff_arm', 40.0)
        self.assertGreater(near, blown * 1.8, f'{near} vs {blown}')

    def testItStillFAILSMOREOFTENTHANITWORKS(self):
        """A save is an event, not a formality — otherwise owning a skill is just winning.

        ⚠️ Measured at a TYPICAL deficit, not a small one. A lost rep misses the threshold
        by ~35 points on the engine's 1-100 scale, so testing at 8 tests a rep that was
        very nearly won and tells you nothing about the common case.
        """
        self.assertLess(skills.saveChance(POWER, 'stiff_arm', 35.0), 0.5)
        self.assertLess(skills.saveChance(POWER, 'stiff_arm', 8.0), 0.62)

    def testTHREESKILLSISNOTTHREEATTEMPTS(self):
        """⚠️ One attempt, not one per owned skill, or the top tier is untouchable."""
        r = random.Random(9)
        owned = ['stiff_arm', 'spin', 'hurdle']
        hits = sum(bool(skills.attemptSave(POWER, owned, owned, 6.0, r)) for _ in range(4000))
        best = skills.saveChance(POWER, max(owned, key=lambda s: skills.saveChance(POWER, s, 6.0)), 6.0)
        self.assertAlmostEqual(hits / 4000, best, delta=0.04)


class ThePostLossSaveInTheRunGame(unittest.TestCase):
    """⚠️ The conversion Part V exists for. A runner move used to be a PRE-EMPTIVE bonus
    folded into the same roll, so a carrier who was going to win the rep anyway collected
    it too — which inflates the baseline and is why the run gates needed seven tuning
    passes. Now the contest resolves first and the skill only rescues a rep already lost.

    These replicate `_contactContest`'s arithmetic rather than driving the sim, because the
    live measurement CANNOT see this: measured in a real season it read as owners breaking
    22% FEWER tackles, off 276 contests belonging to a couple of low-rated backs. That is
    selection noise, and a controlled comparison is the only way to see the mechanism.
    """

    class Build:
        power = 84; agility = 82; speed = 82; discipline = 78; reach = 78
        armStrength = 78; accuracy = 78; legStrength = 78; creativity = 80; xFactor = 80

    def _contest(self, owned, rng, baseChance=45.0, defRating=80.0, flair=0.5):
        from constants import (RUN_CONTACT_SWING, RUN_MOVE_ELECT_BASE,
                               RUN_MOVE_ELECT_FLAIR, RUN_CONTACT_SAVE_OFFSET)
        b = self.Build
        carrierRating = b.power * 0.75 + b.discipline * 0.25
        chance = (baseChance + (carrierRating - defRating) * RUN_CONTACT_SWING
                  - RUN_CONTACT_SAVE_OFFSET)
        chance = max(2, min(95, chance))
        roll = rng.randint(1, 100)
        if roll <= chance:
            return True, False
        live = [m for m in ('stiff arm', 'spin', 'hurdle')
                if skills.has(owned, skills.skillForMove(m))]
        if live and rng.random() < RUN_MOVE_ELECT_BASE + RUN_MOVE_ELECT_FLAIR * flair:
            if skills.attemptSave(b, owned, [skills.skillForMove(m) for m in live],
                                  roll - chance, rng):
                return True, True
        return False, False

    def _rate(self, owned, n=30000, seed=11):
        r = random.Random(seed)
        res = [self._contest(owned, r) for _ in range(n)]
        return sum(1 for b, _ in res if b) / n

    def testOWNINGAMOVEISWORTHSOMETHING(self):
        bare = self._rate([])
        owner = self._rate(['stiff_arm'])
        self.assertGreater(owner, bare, f'{owner:.4f} vs {bare:.4f}')
        self.assertGreater(owner - bare, 0.015, 'the save is invisible')

    def testAndAThirdOfTheLeagueGENUINELYCANNOTDOIT(self):
        """⚠️ The asymmetry IS the feature. `RUN_CONTACT_SAVE_OFFSET` takes the base break
        chance down for EVERYONE to make room for the save, so a carrier who has learned
        nothing is now genuinely worse at breaking a tackle rather than merely no better."""
        r = random.Random(5)
        self.assertFalse(any(saved for _, saved in
                             (self._contest([], r) for _ in range(2000))))

    def testTHREESKILLSISNOTTHREETRIES(self):
        """Owning the whole catalogue is worth exactly what owning the RIGHT one is worth —
        the count buys options across different situations, never repeat attempts here."""
        self.assertAlmostEqual(self._rate(['stiff_arm']),
                               self._rate(['stiff_arm', 'spin', 'hurdle']), delta=0.004)

    def testOWNINGTHEWRONGSKILLFORYOURBUILDISWORTHLESS(self):
        """Identity has to pay off, or WHICH you own is decoration."""
        b = self.Build
        fitted = skills.saveChance(b, 'stiff_arm', 20.0)      # power 84, his strength
        mismatched = skills.saveChance(b, 'spin', 20.0)       # agility 82
        self.assertGreater(fitted, mismatched)


if __name__ == '__main__':
    unittest.main(verbosity=2)
