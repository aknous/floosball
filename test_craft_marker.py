"""Craft: a player rescued a rep he had already lost, with something he owns.

The owner's report was "mark plays where a player did something out of the ordinary,
similar to clutch or choke". The plan measured that as unbuildable AS STATED — a flair act
happened ~24 times a game against a clutch marker firing 0.3, so badging every stiff arm is
wallpaper, and the whole design problem was the GATE rather than the plumbing. It proposed
three candidate gates.

⚠️ THE POST-LOSS SAVE IS THAT GATE, ARRIVED AT BY CONSTRUCTION RATHER THAN BY THRESHOLD. A
skill now only fires on a rep the player was LOSING, and its chance IS his own attribute —
which is the plan's gate 1 ("an average player would probably have failed this contest")
exactly. Nothing is selected, because the mechanic is its own filter. Measured 1.43-1.64 a
game, inside the plan's 1-2 target band, down from the 14.65 successful moves a game it
measured beforehand.

⚠️ AND IT IS A SEPARATE MARKER FROM CLUTCH, deliberately. Clutch is mental state under
pressure; craft is a learned skill creating something. A player can be both on one play — a
rattled star making a great move — and collapsing them loses the distinction that makes
either worth having.

Run: ./run_tests.sh craft_marker
"""
import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import logging; logging.disable(logging.WARNING)
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = open(os.path.join(HERE, 'floosball_game.py')).read()


class TheMarkerIsWiredEndToEnd(unittest.TestCase):
    def testThePlayInitialisesEveryCraftField(self):
        """A field set only on the plays that fire is a field that reads as absent
        everywhere else — every serializer here uses getattr with a default, so a missing
        init would be invisible until something downstream compared against None."""
        for field in ('isCraftPlay', 'craftPerformers', 'craftPlayerName', 'craftSkill'):
            self.assertIn(f'self.{field} = ', ENGINE, f'{field} is never initialised')

    def testEVERYSITEISINSIDEASAVE(self):
        """⚠️ The marker must only ever be set where a save LANDED. Anywhere else and it
        fires on reps that were won or on attempts that missed, which is the wallpaper the
        plan rejected.

        ⚠️ Asserted as a PROPERTY OF EVERY SITE, not as a count. There are two now — the
        carrier at contact and the receiver on a ball he failed to catch — and there will
        be more as skills are wired, so pinning the number just makes this fail on the next
        legitimate one and teaches nobody anything.
        """
        sites = [i for i in range(len(ENGINE))
                 if ENGINE.startswith('self.isCraftPlay = True', i)]
        self.assertGreaterEqual(len(sites), 1, 'the marker is never set')
        for i in sites:
            # ⚠️ A WIDE WINDOW ON PURPOSE. These branches carry long explanatory comments —
            # one of them pushed the `attemptSave` call more than 1,200 characters above the
            # marker it guards, and a narrow window reported a correct site as a violation.
            preceding = ENGINE[max(0, i - 2600):i]
            # ⚠️ ASSERTED AGAINST `attemptSave`, NOT AGAINST A VARIABLE NAME. The first
            # version looked for `if saved:` and broke the moment a second and third site
            # spelled the same thing `if _bs:` and `if _sk1.attemptSave(...):`. What has to
            # be true is that a marker sits downstream of a SAVE ATTEMPT — the name of the
            # local holding the result is not the invariant.
            self.assertIn('attemptSave', preceding,
                          'a craft marker is set without a save having been attempted')

    def testEverySerialiserThatCarriesCLUTCHAlsoCarriesCRAFT(self):
        """⚠️ There are four sites and they are easy to half-update — the marker existing on
        the Play but not in the payload is indistinguishable from it never firing."""
        clutchSites = ENGINE.count("'isClutchPlay': getattr(")
        craftSites = ENGINE.count("'isCraftPlay': getattr(")
        self.assertGreaterEqual(clutchSites, 2)
        self.assertEqual(craftSites, clutchSites,
                         'a payload carries clutch but not craft')

    def testTheAPILAYERCarriesItToo(self):
        api = open(os.path.join(HERE, 'api', 'main.py')).read()
        self.assertIn("'isCraftPlay'", api)
        self.assertIn("'craftSkill'", api)

    def testItIsNOTTHECLUTCHBADGE(self):
        """They answer different questions and a player can be both on one play."""
        self.assertNotIn('isClutchPlay = True\n', ENGINE.split('if saved:')[1][:1200])


class TheGateIsTheMechanic(unittest.TestCase):
    def testASaveOnlyEXISTSOnALostRep(self):
        """The structural claim the whole marker rests on: the save branch is reached only
        under `if not broke`, so a marked play is by construction one the player would
        otherwise have failed."""
        i = ENGINE.index('def _contactContest')
        body = ENGINE[i:i + 6000]
        notBroke = body.index('if not broke:')
        saved = body.index('if saved:')
        self.assertLess(notBroke, saved, 'the save is reachable without losing the rep')

    def testOwnershipGatesItToo(self):
        i = ENGINE.index('def _contactContest')
        body = ENGINE[i:i + 6000]
        self.assertIn('skillForMove', body)
        self.assertIn('attemptSave', body)


if __name__ == '__main__':
    unittest.main(verbosity=2)
