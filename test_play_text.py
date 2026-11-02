"""The play text for a physical snap says what the field recorded, and nothing it did not.

⚠️ THE OLD TEXT NARRATED LABELS THE FIELD NEVER SAW (owner, 2026-10-26: *"I think we need to do a total re-work of the
play text"*). In one physical game 16 plays read "sets up a screen" and 3 were screens; two real screens read "works the
crossing routes"; a play-action fake was announced on plays the field ran without one. `play_text.describe` writes the
sentence from `play._physical['rec']` alone, and these cases pin each fact to its words: the route the target ran, what
happened at the arrival, the passer's pocket, who the carrier beat, who made the tackle, where the runner crossed the
line -- on the film's left and right, which are the field's right and left (`play_text._lane`).

Run: .venv/bin/python test_play_text.py
"""
import random
import unittest
from types import SimpleNamespace as NS

import play_text as PT


def _team(abbr, names):
    return NS(abbr=abbr, rosterDict={slot: NS(name=n) for slot, n in names.items()})


OFF = _team('MIN', {'qb': 'Crassus Boffin', 'rb': 'Frig Lagotis', 'wr1': 'Kangaroo Drive-In', 'wr2': 'Sharon Boing',
                    'te': 'Griffith Sand'})
# the defense is the other side of the roster: s <- qb, lb <- rb, cb1 <- wr1, cb2 <- wr2, de <- te
DEF = _team('SFP', {'qb': 'Pathos Ganache', 'rb': 'Linwood Spinelli', 'wr1': 'Poppy Questing', 'wr2': 'Martha Fright',
                    'te': 'Frangelico Dunebuggy'})


def _play(rec, yardage=0, **kw):
    p = NS(offense=OFF, defense=DEF, yardage=yardage, isFumble=False, isFumbleLost=False, forcedFumbleBy=None,
           returnYardage=0, _physical={'rec': rec})
    for k, v in kw.items():
        setattr(p, k, v)
    return p


def _pass(**kw):
    rec = {'kind': 'pass', 'outcome': 'complete', 'concept': 'SlantFlat', 'target': 'wr2', 'route': 'slant',
           'playAction': False, 'rollout': None, 'screen': None, 'catchNote': None, 'pressured': False,
           'sackedBy': None, 'interceptedBy': None, 'tackledBy': None, 'outOfBounds': False, 'slid': False,
           'touchdown': False, 'moveLog': []}
    rec.update(kw)
    return rec


def _run(**kw):
    rec = {'kind': 'run', 'concept': 'inside', 'carrier': 'rb', 'handedFrom': None, 'crossY': 0.4,
           'tackledBy': None, 'outOfBounds': False, 'slid': False, 'touchdown': False, 'safety': False, 'moveLog': []}
    rec.update(kw)
    return rec


class Passes(unittest.TestCase):
    def test_completionNamesTheRouteTheTacklerAndTheMiss(self):
        t = PT.describe(_play(_pass(tackledBy='s', moveLog=[('wr2', 'cb2', 'missed dive')]), 9))
        self.assertEqual(t, 'Crassus Boffin hits Sharon Boing on the slant for 9 yards, tackled by Pathos Ganache; '
                            'Martha Fright missed a diving tackle')

    def test_aScreenIsCalledAScreenOnlyWhenTheFieldRanOne(self):
        t = PT.describe(_play(_pass(target='wr1', route='nowScreen', screen='wr', tackledBy='cb2'), 1))
        self.assertEqual(t, "Crassus Boffin's screen to Kangaroo Drive-In gains 1 yard, tackled by Martha Fright")
        self.assertNotIn('screen', PT.describe(_play(_pass(), 6)))
        self.assertNotIn('crossing', PT.describe(_play(_pass(route='nowScreen', screen='wr'), 6)))

    def test_screenLoss(self):
        t = PT.describe(_play(_pass(target='rb', route='rbScreen', screen='rb', tackledBy='cb1'), -4))
        self.assertEqual(t, "Crassus Boffin's screen to Frig Lagotis loses 4 yards, tackled by Poppy Questing")

    def test_checkdownAndTheFlat(self):
        self.assertEqual(PT.describe(_play(_pass(target='rb', route='checkdown'), 3)),
                         'Crassus Boffin checks down to Frig Lagotis for 3 yards')
        self.assertEqual(PT.describe(_play(_pass(target='te', route='flat'), 6)),
                         'Crassus Boffin hits Griffith Sand in the flat for 6 yards')
        self.assertEqual(PT.describe(_play(_pass(target='te', route='flat', outcome='incomplete',
                                                 catchNote={'kind': 'dropped', 'by': 'te'}))),
                         "Crassus Boffin's pass to Griffith Sand in the flat is dropped")

    def test_theArrivalSaysWhatHappened(self):
        inc = lambda note, **kw: PT.describe(_play(_pass(outcome='incomplete', catchNote=note, **kw)))
        self.assertEqual(inc({'kind': 'dropped', 'by': 'wr2'}), "Crassus Boffin's slant to Sharon Boing is dropped")
        self.assertEqual(inc({'kind': 'off target', 'by': 'wr2'}), "Crassus Boffin's slant to Sharon Boing is off target")
        self.assertEqual(inc({'kind': 'broken up', 'by': 'cb2', 'on': 'wr2', 'how': 'hands'}),
                         "Crassus Boffin's slant to Sharon Boing is knocked away by Martha Fright")
        self.assertEqual(inc({'kind': 'broken up', 'by': 'cb2', 'on': 'wr2', 'how': 'hit'}),
                         "Crassus Boffin's slant to Sharon Boing is jarred loose by Martha Fright")
        self.assertEqual(inc({'kind': 'broken up', 'by': 's2', 'on': 'wr2', 'how': 'ball'}),
                         "Crassus Boffin's slant to Sharon Boing is broken up")      # the second safety has no name
        self.assertEqual(inc(None), "Crassus Boffin's slant to Sharon Boing falls incomplete")

    def test_thePocketLeadsTheSentence(self):
        log = [('qb', 'dl2', 'step up')]
        self.assertEqual(PT.describe(_play(_pass(outcome='incomplete', moveLog=log,
                                                 catchNote={'kind': 'dropped', 'by': 'wr2'}))),
                         "Crassus Boffin steps up and throws the slant to Sharon Boing, but it's dropped")
        self.assertEqual(PT.describe(_play(_pass(pressured=True), 9)),
                         'Under pressure, Crassus Boffin hits Sharon Boing on the slant for 9 yards')
        boot = _pass(playAction=True, rollout=1.0, target='te', route='flat')
        self.assertEqual(PT.describe(_play(boot, 4)),
                         'Crassus Boffin fakes the handoff, rolls right and hits Griffith Sand in the flat for 4 yards')

    def test_playActionOnlyWhenTheFieldRanIt(self):
        self.assertNotIn('fake', PT.describe(_play(_pass(), 9, playAction=True)))   # the legacy flag is not the field

    def test_throwawaySackPick(self):
        self.assertEqual(PT.describe(_play(_pass(outcome='throwaway', target=None, pressured=True))),
                         'Under pressure, Crassus Boffin throws it away')
        self.assertEqual(PT.describe(_play(_pass(outcome='sack', target=None, sackedBy='de'), -7)),
                         'Crassus Boffin is sacked by Frangelico Dunebuggy for a loss of 7 yards')
        self.assertEqual(PT.describe(_play(_pass(outcome='sack', target=None, sackedBy='dl3'), -5)),
                         'Crassus Boffin is sacked for a loss of 5 yards')
        self.assertEqual(PT.describe(_play(_pass(outcome='interception', interceptedBy='cb2',
                                                 catchNote={'kind': 'pick how', 'by': 'cb2', 'how': 'diving'}))),
                         "Crassus Boffin's slant to Sharon Boing is intercepted by Martha Fright, a diving pick")

    def test_catchStyleAndTheTouchdown(self):
        rec = _pass(target='wr1', route='corner', touchdown=True, tackledBy='cb1',
                    catchNote={'kind': 'catch how', 'by': 'wr1', 'how': 'diving contested'})
        self.assertEqual(PT.describe(_play(rec, 22)),
                         'Crassus Boffin hits Kangaroo Drive-In on the corner for 22 yards, a diving catch in traffic')

    def test_aDoubleMoveIsNamedForWhatItBecame(self):
        rec = _pass(route='slant', moveLog=[('wr2', 'cb2', 'double move')], touchdown=True)
        self.assertIn('on the slant-and-go', PT.describe(_play(rec, 41)))

    def test_scrambleAndSlide(self):
        rec = _pass(outcome='scramble', target=None, slid=True, moveLog=[('qb', 'dl1', 'escape'),
                                                                          ('qb', 'dl4', 'missed dive')])
        self.assertEqual(PT.describe(_play(rec, 5)),
                         'Crassus Boffin escapes the rush and scrambles for 5 yards, slipping a diving tackle, then slides')


class Runs(unittest.TestCase):
    def test_theLaneIsTheFilmsLeftAndRight(self):
        # negative y is the field's 'left' and the offense's RIGHT on the film (`play_text._lane`)
        self.assertEqual(PT.describe(_play(_run(crossY=-2.5, tackledBy='lb'), 4)),
                         'Frig Lagotis runs off right tackle for 4 yards, tackled by Linwood Spinelli')
        self.assertEqual(PT.describe(_play(_run(crossY=5.0), 7)), 'Frig Lagotis runs around left end for 7 yards')
        self.assertEqual(PT.describe(_play(_run(crossY=0.3), 1)), 'Frig Lagotis runs up the middle for 1 yard')

    def test_theConceptTheFieldRan(self):
        self.assertTrue(PT.describe(_play(_run(concept='sweep', crossY=6.0), 9)).startswith(
            'Frig Lagotis takes the pitch around left end'))
        self.assertTrue(PT.describe(_play(_run(concept='draw'), 3)).startswith('Frig Lagotis takes the draw'))
        self.assertEqual(PT.describe(_play(_run(concept='sneak', carrier='qb'), 1)), 'Crassus Boffin sneaks for 1 yard')
        self.assertTrue(PT.describe(_play(_run(carrier='wr2', handedFrom='rb', crossY=-6.0), 12)).startswith(
            'Sharon Boing takes the reverse around right end'))
        self.assertEqual(PT.describe(_play(_run(crossY=None, tackledBy='lb'), -2)),
                         'Frig Lagotis is stopped in the backfield for a loss of 2 yards, tackled by Linwood Spinelli')

    def test_whoHeBeatAndWhoMissed(self):
        log = [('rb', 'dl2', 'missed dive'), ('rb', 'cb2', 'spin'), ('rb', 'dl1', 'truck'), ('rb', 'dl3', 'juke'),
               ('rb', 's', 'missed dive')]
        t = PT.describe(_play(_run(moveLog=log[1:4], tackledBy='cb1'), 12))
        self.assertEqual(t, 'Frig Lagotis runs up the middle for 12 yards, spinning away from Martha Fright, trucking a '
                            'defender and juking another, tackled by Poppy Questing')
        t = PT.describe(_play(_run(moveLog=log), 30))
        self.assertIn(', breaking four tackles', t)
        self.assertTrue(t.endswith('; Pathos Ganache missed a diving tackle'))

    def test_aBeatenManWhoGetsBackToHim(self):
        t = PT.describe(_play(_run(moveLog=[('rb', 'lb', 'juke')], tackledBy='lb'), 6))
        self.assertEqual(t, 'Frig Lagotis runs up the middle for 6 yards, juking Linwood Spinelli, who recovers to make '
                            'the tackle')

    def test_fumbleOutOfBoundsTouchdown(self):
        forced = NS(name='Linwood Spinelli')
        self.assertEqual(PT.describe(_play(_run(tackledBy='lb'), 3, isFumble=True, isFumbleLost=True,
                                           forcedFumbleBy=forced)),
                         'Frig Lagotis runs up the middle for 3 yards, Linwood Spinelli forces a fumble, SFP recover')
        self.assertEqual(PT.describe(_play(_run(crossY=5.5, outOfBounds=True, tackledBy='cb1'), 8)),
                         'Frig Lagotis runs around left end for 8 yards, pushed out of bounds by Poppy Questing')
        self.assertEqual(PT.describe(_play(_run(touchdown=True, tackledBy='lb'), 2)),
                         'Frig Lagotis runs up the middle for 2 yards')


class Blitzes(unittest.TestCase):
    """⚠️ SAID WHEN IT GOT THERE (owner, 2026-11-02: *"do defenses blitz ever?"*): the man who came, named if he has a name."""
    def test_theSafetyWhoGotThereIsNamed(self):
        t = PT.describe(_play(_pass(outcome='sack', sackedBy='s', blitz='safety', blitzers=['s']), -6))
        self.assertEqual(t, 'Pathos Ganache is blitzing! Crassus Boffin is sacked by Pathos Ganache for a loss of 6 yards')

    def test_aNamelessBlitzerIsABlitz(self):
        t = PT.describe(_play(_pass(pressured=True, blitz='lb', blitzers=['dl5']), 9))
        self.assertTrue(t.startswith('Blitz! Under pressure, '), t)

    def test_allOut(self):
        t = PT.describe(_play(_pass(pressured=True, blitz='allOut', blitzers=['dl5', 's']), 9))
        self.assertTrue(t.startswith('All-out blitz! '), t)

    def test_aBlitzPickedUpIsNotSaid(self):
        t = PT.describe(_play(_pass(blitz='safety', blitzers=['s']), 9))
        self.assertFalse('litz' in t, t)


class Contract(unittest.TestCase):
    def test_aLegacyPlayGetsNoFieldText(self):
        self.assertIsNone(PT.describe(NS(_physical={'kind': 'kneel'})))
        self.assertIsNone(PT.describe(NS()))

    def test_theTextRollsNothing(self):
        random.seed(7)
        before = random.getstate()
        PT.describe(_play(_pass(tackledBy='s', moveLog=[('wr2', 'cb2', 'spin')]), 9))
        PT.describe(_play(_run(moveLog=[('rb', 'dl1', 'missed dive')]), 4))
        self.assertEqual(random.getstate(), before)


if __name__ == '__main__':
    unittest.main()
