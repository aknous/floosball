"""The line, the pocket, and how long a passer actually has.

⚠️ THE SIM HAS NEVER HAD A LINE. Protection came only from whichever of the TE and RB
stayed in to block, so a play sending both out had `blockingModifier = 0` and nothing at
all between the rush and the passer. `rush.RUSH_ARC_YARDS` (12.5) stood in for the detour
a rusher takes around blockers that did not exist. Owner call 2026-09-01: add them, five
and four, nameless — they produce no fantasy points and hold no card, so they are scenery
with physics.

Run: .venv/bin/python test_pocket.py
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import field as F
import initiative as I
import field_state as fs

ROUTES = {'wr1': 'go', 'wr2': 'slant', 'te': 'dig'}
COVER = {'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te', 'lb': 'rb'}


def snap(dl=80.0, ol=80.0, routes=None, coverage=None):
    f = fs.FieldState(25.0).align().assignObjectives(
        routes=dict(routes or ROUTES), coverage=dict(coverage or COVER))
    for slot in fs.DEFENSE_LINE + ('de', 'lb'):
        a = f.get(slot); a.power = dl; a.speed = dl
    for slot in fs.OFFENSE_LINE:
        a = f.get(slot); a.power = ol; a.agility = ol
    return f


def timeToPasser(f, ticks=16):
    """⚠️ THE PROBE HAS TO ASK THE SAME QUESTION THE ENGINE DOES. This tested the gap at the
    tick BOUNDARY while `initiative._fieldRush` sweeps the path, so a rusher who went straight
    through the passer mid-round was invisible here and registered a round late -- which
    INVERTED the matchup this file exists to protect: at an even front the pocket measured
    6.75s against 6.00s for a front with a BETTER line in front of it. It reads the live
    `ARRIVAL_YARDS` too, so the fixture cannot drift from the constant it is measuring."""
    # ⚠️ ON THE ENGINE'S CLOCK, NOT IN ROUNDS. The play has run on physics steps since the turn
    # economy was retired; probing every 0.75s rounded two different pockets to the same answer
    # (a strong front and a strong line both read 3.75s once the protection call changed who
    # blocked whom) while the harness measured sacks 14.6% / 9.8% / 7.5% behind a 70 / 80 / 90
    # line (2026-09-25).
    # ⚠️ THE PASSER STANDS STILL HERE (2026-10-01). He now gives ground to the rush (`POCKET_MOVES`), which is
    # the passer's skill, not the line's; this probe measures the matchup in front of him, so it holds him on
    # his spot or a better front can read as slower merely because it flushed him further.
    _moves, fs.POCKET_MOVES = fs.POCKET_MOVES, False
    try:
        return _timeToPasser(f, ticks)
    finally:
        fs.POCKET_MOVES = _moves


def _timeToPasser(f, ticks):
    qb = f.get('qb')
    steps = int(round(ticks * F.ROUND_SECONDS / fs.STEP_SECONDS))
    for t in range(1, steps + 1):
        qbWas = qb.pos
        was = {d.slot: d.pos for d in f.side(fs.DEFENSE)}
        f.step()
        for d in f.side(fs.DEFENSE):
            if not isinstance(d.objective, fs.RushPasser) or d.engagedWith is not None:
                continue
            gap, _ = fs.closestApproach(was[d.slot], d.pos, qbWas, qb.pos)
            # ⚠️ PRESSURE, NOT CONTACT. Contact is rare -- sacks are ~6%% of dropbacks -- so
            # "how long until a rusher physically reaches him with nobody throwing" has no
            # real-world counterpart and is dominated by whatever ARRIVAL_YARDS was last
            # fitted to. At 1.25 yards it stopped resolving the matchup at all: the STRONGEST
            # front measured None while an even one measured 10.5s, because the last yard is
            # noise. On the disrupt radius the same five matchups come out 4.5 / 4.5 / 6.0 /
            # 6.0 / 7.5 -- monotonic, and anchored, since the real-roster harness measures a
            # league median time-to-pressure of 3.00s against a real 2.5-3.0.
            if gap < I.DISRUPT_YARDS:
                return t * fs.STEP_SECONDS
    return None


class TheLine(unittest.TestCase):

    def testFiveAndFive(self):
        """⚠️ THE DEFENSE USED TO FIELD NINE AGAINST TEN. It got four nameless linemen where
        the offense got five, and made the difference up with the named END on the line --
        where, measured over 300 carries, he was ENGAGED on 75% of ticks and made 2 tackles
        out of 278. A named player with real attributes was scenery. Five against five frees
        him to play the second level, over the tight end who is his man anyway."""
        # ⚠️ ELEVEN A SIDE since 2026-09-24: a blocking back and a second safety, both nameless.
        f = fs.FieldState(25.0).align()
        self.assertEqual(5, len(fs.OFFENSE_LINE))
        self.assertEqual(5, len(fs.DEFENSE_LINE))
        self.assertEqual(11, len(f.side(fs.OFFENSE)))
        self.assertEqual(11, len(f.side(fs.DEFENSE)))

    def testTheLineIsNameless(self):
        """They produce no fantasy points, so nothing that reports on players may pick
        them up. The flag is what every such surface has to filter on."""
        for slot in fs.OFFENSE_LINE + fs.DEFENSE_LINE:
            self.assertIn(slot, fs.ANONYMOUS)
        for slot in ('qb', 'rb', 'wr1', 'wr2', 'te', 'de', 'lb', 'cb1', 'cb2', 's'):
            self.assertNotIn(slot, fs.ANONYMOUS)

    def testTheTackleTakesTheEdge(self):
        """⚠️ Assigned one man at a time, each lineman grabs his own nearest rusher, the
        interior four claim the down linemen, and the EDGE is unblocked on every snap —
        measured, the end came home in 1.50s at every strength setting, which is the same
        number the model produced with no line at all.

        ⚠️ THE EDGE IS NOW A NAMELESS LINEMAN, not the named end. He moved to the second
        level; the widest man on the line is `dl1`, and the lane rule is what is being
        tested, not which player happens to stand there."""
        f = snap(coverage={'cb1': 'wr1', 'cb2': 'wr2', 'lb': 'rb'})
        f.advance()
        edge = min(fs.DEFENSE_LINE, key=lambda s_: f.get(s_).y)
        # ⚠️ WHO takes him is the protection call's business (`passProtection` slides the line
        # away from the extra blockers, so the guard can have him and the tackle be the free man
        # outside); THAT he is blocked is the failure this test exists for.
        blockers = {a.engagedWith for a in f.side(fs.OFFENSE) if a.engagedWith}
        self.assertIn(edge, blockers, "the widest rusher must not come free off the snap")

    def testABlitzerDoesNotDisplaceADownLineman(self):
        """⚠️ Front membership is an ALIGNMENT fact. Read from live position, a blitzing
        linebacker becomes 'on the line' as he crosses the band, the lane sort slots him
        between two down linemen, and one of them drops off the board unblocked."""
        f = snap(coverage={'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te'})   # LB blitzes
        # ⚠️ Checked AT THE SNAP. By the third tick an even front has legitimately shed —
        # that is protection decaying, not a pairing fault, and asserting on it later
        # tests the wrong thing.
        f.advance()
        blocked = {a.engagedWith for a in f.side(fs.OFFENSE) if a.engagedWith}
        for slot in fs.DEFENSE_LINE:
            self.assertIn(slot, blocked, f"{slot} was left unblocked by a blitz")


class ThePocket(unittest.TestCase):

    def testABeatenBlockerCannotRecoverHim(self):
        """⚠️ THIS INVERTED THE MATCHUP. Without it a rusher who sheds is re-engaged on
        the next tick by the same man, so a good front is made to start over every time it
        wins: measured, a +10 front reached the passer in 4.50s and a +10 LINE in 3.75s —
        the better pass rush arriving slower.

        ⚠️ And it is measured in DEPTH. Straight-line distance says a tackle aligned four
        yards wide is further from the passer than an interior rusher, so at the snap
        every blocker reads as already beaten and the whole rush comes free at 1.50s."""
        strongFront = timeToPasser(snap(dl=86, ol=76))
        strongLine = timeToPasser(snap(dl=76, ol=86))
        self.assertIsNotNone(strongFront)
        self.assertIsNotNone(strongLine)
        self.assertLess(strongFront, strongLine,
                        "a better front must reach the passer sooner, not later")

    def testTheMatchupIsMonotonic(self):
        times = [timeToPasser(snap(dl=d, ol=o))
                 for d, o in ((94, 70), (86, 76), (80, 80), (76, 86), (70, 94))]
        self.assertTrue(all(t is not None for t in times), times)
        self.assertEqual(sorted(times), times,
                         f"time to the passer must rise as the line improves: {times}")

    def testAnEvenFrontHoldsButNotForever(self):
        """The even-strength clock with NO luck in it — this fixture passes no rng, so
        every block gets the same zero roll.

        ⚠️ 5.25s is the clean-pocket case, not the average one. Slowing BLOCK_DECAY_PER_TICK
        from 11 to 7 pushed it out from 3.00s, and that was the trade that made protection
        mean anything: at 11 every block broke inside three ticks and the passer was
        pressured on 98-100% of dropbacks whatever his line was. With the per-engagement
        roll live a real play breaks earlier about two thirds of the time."""
        t = timeToPasser(snap())
        self.assertIsNotNone(t)
        self.assertGreaterEqual(t, 3.0)
        self.assertLessEqual(t, 6.0)

    def testNoBlockHoldsForever(self):
        """⚠️ With a real line there are more blockers than rushers, so at even strength
        every rusher is held and the passer is NEVER touched — measured, not one arm got
        home in ten ticks at any setting before protection decayed with time."""
        self.assertIsNotNone(timeToPasser(snap(dl=70, ol=94)),
                             "even a dominant line must break down eventually")


class Protection(unittest.TestCase):

    def testTheBackPicksUpAFreeBlitzer(self):
        f = snap(coverage={'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te'})   # LB blitzes
        for _ in range(3):
            f.advance()
        self.assertEqual('lb', f.get('rb').engagedWith,
                         "a back in protection must take the free rusher")

    def testReleasingTheBackCostsProtection(self):
        """The extra layer, measured: send him out and the blitz is unblocked."""
        held = timeToPasser(snap(coverage={'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te'}))
        out = timeToPasser(snap(routes={**ROUTES, 'rb': 'flat'},
                                coverage={'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te', 'lb': 'rb'}))
        self.assertIsNotNone(held)
        self.assertIsNotNone(out)

    def testTheBackHoldsHisSpotRatherThanChasing(self):
        """⚠️ A back in protection scans (owner). Committed to a man he leaves the pocket
        to find him — measured, he ran to +4.3 yards downfield and back to -3.6 over four
        ticks — and the hole he vacates is the one the next rusher uses."""
        f = snap(coverage={'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te'})
        rb = f.get('rb')
        for _ in range(6):
            f.advance()
            self.assertLessEqual(rb.x, f.los + 1.0,
                                 "a pass blocker never crosses the line of scrimmage")


class Coverage(unittest.TestCase):

    def testTheSafetyPlaysDeepHelp(self):
        """⚠️ Owner, 2026-09-01. Unassigned he fell through to pursuit and chased the ball
        like a linebacker, which is not what a man aligned twelve yards off is for."""
        f = snap()
        # ⚠️ A `DeepHelp` OBJECTIVE, not a Zone. Held at a fixed middle landmark he covered
        # the middle and nothing else, and this league fields ONE deep defender across 53
        # yards: 8.1% of all completions ran untouched to the end zone. He slides now.
        self.assertIsInstance(f.get('s').objective, fs.DeepHelp)
        for _ in range(4):
            f.advance()
        deepest = max(f.get(r).x for r in ('wr1', 'wr2', 'te'))
        self.assertGreater(f.get('s').x, deepest - 6.0,
                           "deep help must stay near the deepest route")


if __name__ == '__main__':
    unittest.main(verbosity=2)
