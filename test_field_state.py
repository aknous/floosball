"""The stage — who is where, and where they are a beat later.

⚠️ EVERY BUG PINNED HERE WAS A COORDINATION FAULT, not a physics one. `field.py`'s maths was
right throughout; what was missing was anyone owning the positions, and each fault below is
what happens when bodies are moved without a shared, frozen view of the field.
"""
import unittest

import field as F
import field_state as FS


# ⚠️ OFF COVERAGE BY DEFAULT (2026-09-28): these measure man coverage -- the mirror, the break, speed
# -- and with the jam live a press release decides the rep before any of that happens. Press is asked
# for by name where press is the thing under test.
def _run(ticks=6, wrSpeed=80.0, cbSpeed=80.0, technique='off',
         target=(70.0, -19.0), los=30.0):
    f = FS.FieldState(los).align(offenseSpeeds={'wr1': wrSpeed},
                                 defenseSpeeds={'cb1': cbSpeed},
                                 techniques={'cb1': technique})
    # ⚠️ SETTING `assignment` ALONE TESTS THE LEGACY PATH. Man coverage is an objective now
    # (`CoverMan`), and `assignObjectives` builds one; a fixture that only sets the string
    # exercises the fallback branch in `_defaultTarget`, which nothing live still takes.
    cb = f.get('cb1')
    cb.assignment = 'wr1'
    cb.objective = FS.CoverMan(mark='wr1')
    out = []
    for _ in range(ticks):
        f.advance(targets={'wr1': target})
        out.append(F.distance(f.get('wr1').pos, f.get('cb1').pos))
    return f, out


class MovementIsSimultaneous(unittest.TestCase):
    """⚠️ The turn economy's own rule: movement is free and resolves together, only ACTIONS
    interleave. If movement were taken on a player's turn, acting first would also mean
    MOVING first and initiative would compound with speed."""

    def testTargetsAreReadOffAFrozenSnapshot(self):
        """⚠️ Mutating in place meant an actor late in the dict chased where his man ENDED
        UP this tick rather than where he was — he reads the future. Measured on the first
        build: a corner in man coverage landed on the receiver's exact new coordinates,
        which is not coverage, it is teleportation."""
        f, seps = _run(ticks=3)
        self.assertGreater(min(seps), 0.05, 'defender is occupying the receiver')


class ManCoverageIsLeverage(unittest.TestCase):
    def testHeStaysBetweenHisManAndTheEndZone(self):
        """⚠️ Steering BEHIND the receiver — the first fix — sent a corner aligned six yards
        downfield backwards THROUGH him to get behind. That is a collision, not coverage."""
        # ⚠️ THE GUARD IS AGAINST PASSING THROUGH HIM, NOT AGAINST LOSING A STEP. It required
        # the corner never to be behind at all, which was reachable only while a reversal was
        # free. A press corner backpedals to read and then flips; against an equal athlete on
        # a pure vertical he gives up a step doing it and cannot buy it back, which is exactly
        # why press coverage needs a jam or safety help. Being two yards behind is a
        # completion; being SIX is a collision, and six is what the original bug produced.
        f, _ = _run(ticks=4)
        wr, cb = f.get('wr1'), f.get('cb1')
        self.assertGreater(cb.x, wr.x - 3.0,
                           f'the corner is not covering, he is chasing: {cb.x - wr.x:+.2f}')

    def testHeNeverSurrendersDepthHeAlreadyHas(self):
        """⚠️ The cushion is a MINIMUM, not a position to hold. Computed absolutely, a
        corner six yards off sprinted BACKWARDS to 1.5 on the first tick, so press and off
        produced identical separation (4.50 every tick) and alignment meant nothing."""
        f = FS.FieldState(30.0).align(techniques={'cb1': 'off'})
        f.get('cb1').assignment = 'wr1'
        before = f.get('cb1').x
        f.advance(targets={'wr1': (70.0, -19.0)})
        self.assertGreaterEqual(f.get('cb1').x, before,
                                'the corner retreated toward the line of scrimmage')

    def testHePlaysAnExpectedVerticalRelease(self):
        """⚠️ At the snap the receiver has no observed velocity, so anticipation has nothing
        to work with and the defender falls a full tick behind on the first beat — at six
        yards a tick he never recovers against an equal athlete. Without this, press trailed
        4.50 from the snap while off sat glued at 0.04: the two techniques exactly
        inverted."""
        # ⚠️ THE BARS ARE DERIVED FROM THE ALIGNMENT NOW, NOT PICKED. They were 2.0 and 3.0,
        # which asked an OFF corner -- aligned six yards downfield by definition -- to be
        # within three yards of his man after a single 0.75s beat. That was only reachable
        # while reversing was free: with facing, a backpedal costs 55% of top speed, so
        # driving forward into his own receiver is the only way to hit it, and doing so is
        # what left him beaten deep two tests down. An off corner playing off IS the point of
        # off coverage.
        _, press = _run(technique='press')
        _, off = _run(technique='off')
        pressAlign = FS.CORNER_DEPTH_BY_TECHNIQUE['press']
        offAlign = FS.CORNER_DEPTH_BY_TECHNIQUE['off']
        self.assertLess(press[0], pressAlign + 1.5,
                        f'press is not tight at the snap: {press[0]:.2f}')
        self.assertLess(off[0], offAlign + 1.5,
                        f'off coverage has lost its man from the snap: {off[0]:.2f}')
        self.assertGreater(off[0], press[0] + 1.0,
                           'press and off are indistinguishable, which is the old inversion')
        self.assertLess(press[-1], off[-1] + 0.6, 'press is not tighter than off')

    def testCoveredSeparationIsKnownTooTight(self):
        """⚠️ KNOWN GAP, MEASURED AND LEFT. An even matchup settles at 0.20 yards — a hip
        pocket, where real covered separation is 1-3. The cause is the depth rule
        interacting with the late read: once the corner is marginally ahead, `max(a.x, ...)`
        makes his own position the x target, so he only tracks laterally and never restores
        the cushion. Removing the `max()` from the corrective move was tried and is WORSE —
        it breaks the vertical-release case it exists for.

        ⚠️ The MATCHUPS are right either way, which is why this is a gap and not a blocker:
        a faster receiver pulls away 0.33 -> 3.48 and a faster corner stays attached. It is
        the resting value on an even matchup that is wrong, not the response to talent.
        """
        _, even = _run()
        self.assertLess(even[-1], 3.0, 'coverage has come apart')
        self.assertGreater(even[-1], 0.0)

    def testAFasterReceiverPullsAway(self):
        _, fastWr = _run(wrSpeed=94.0, cbSpeed=76.0)
        self.assertGreater(fastWr[-1], fastWr[0] + 1.0, 'speed buys no separation')

    def testAFasterCornerStaysAttached(self):
        _, fastCb = _run(wrSpeed=76.0, cbSpeed=94.0)
        self.assertLess(fastCb[-1], 2.5, 'an elite corner is being beaten by a slow man')


class ZoneIsAPlaceThatBecomesAPerson(unittest.TestCase):
    """⚠️ THE REASON THIS LAYER EXISTS (owner's original brief: spatial awareness for zone
    coverage). Man coverage needs only two players and can be resolved pairwise, which is
    how every model before this avoided a field. A zone defender guards an AREA, so there is
    no pairwise version of the question."""

    def testHeHoldsTheLandmarkUntilSomebodyEnters(self):
        """⚠️ IT USED TO MEASURE ON THE FIRST TICK, WHICH ASKED HIM TO TELEPORT. The safety
        aligns three yards short of this landmark and, at an honest acceleration, covers about
        a yard in the first 0.75s -- so a bar of one yard after one tick was a test of the old
        movement model, not of whether he holds his zone. Let him get there, THEN check he
        stays: holding is a property of the steady state."""
        f = FS.FieldState(30.0).align()
        z = FS.Zone(x=45.0, y=0.0, radius=10.0, label='deep middle')
        s = f.get('s')
        s.assignment = z
        s.objective = FS.CoverZone(zone=z)
        for _ in range(5):
            f.advance(targets={'wr1': (52.0, -20.0)})     # nobody enters the middle
        self.assertLess(F.distance(s.pos, z.landmark), 1.5,
                        'the safety never reached his zone')
        for _ in range(3):
            f.advance(targets={'wr1': (60.0, -20.0)})
        self.assertLess(F.distance(s.pos, z.landmark), 1.5,
                        'the safety abandoned his zone with nobody in it')

    def testHePlaysTheManOnceHeIsIn(self):
        """⚠️ THE BAR USED TO ENCODE ZERO REACTION TIME. It asked the safety to be past his
        landmark on the FOURTH tick, which was true only while every defender responded
        instantly. With reaction an attribute an average safety is 0.04 yards short there and
        clearly past on the fifth -- he is not failing to react, he is reacting with a
        reaction time. The fixture gives him one."""
        f = FS.FieldState(30.0).align()
        z = FS.Zone(x=45.0, y=0.0, radius=10.0)
        f.get('s').assignment = z
        for _ in range(5):
            f.advance(targets={'wr1': (52.0, -2.0)})
        self.assertTrue(z.contains(f.get('wr1').pos), 'fixture never entered the zone')
        self.assertGreater(f.get('s').x, z.x, 'the safety did not react to the threat')

    def testHowFastHeReactsIsAnAttribute(self):
        """⚠️ `instinct` decided where a defender AIMED and nothing about how fast he
        responded, so "he was late" -- the most legible mistake a big play is made of --
        could not happen to one man and not another. It now sets how much of each step he
        spends committed to what he decided before he can act on what actually happened:
        0.16s at instinct 100, 0.32s at 60. Measured on a comeback, the break gains +0.75
        against a sharp corner and +1.67 against a poor one.

        ⚠️ IT REACHES MAN COVERAGE ONLY. The react half of the step is written for a defender
        with a MAN assignment; a zone defender and anyone on an objective still respond
        instantly, which is the next thing to extend."""
        def breakGain(instinct):
            f = FS.FieldState(30.0).align(attrs={'cb1': {'instinct': instinct}})
            f.get('cb1').assignment = 'wr1'
            seps = []
            for _ in range(3):
                f.advance(targets={'wr1': (70.0, -18.0)})
                seps.append(F.distance(f.get('wr1').pos, f.get('cb1').pos))
            w = f.get('wr1')
            f.advance(targets={'wr1': (w.x - 6.0, w.y - 3.0)})
            seps.append(F.distance(f.get('wr1').pos, f.get('cb1').pos))
            return seps[3] - seps[2]
        sharp, poor = breakGain(100.0), breakGain(60.0)
        self.assertGreater(poor, sharp * 1.4,
                           f'reaction time is not an attribute: {sharp:.2f} vs {poor:.2f}')

    def testHeTakesTheDeepestThreat(self):
        f = FS.FieldState(30.0).align()
        z = FS.Zone(x=45.0, y=0.0, radius=14.0)
        f.get('s').assignment = z
        for _ in range(4):
            f.advance(targets={'wr1': (50.0, -3.0), 'te': (44.0, 4.0)})
        wr, te = f.get('wr1'), f.get('te')
        if z.contains(wr.pos) and z.contains(te.pos):
            deeper = wr if wr.x > te.x else te
            self.assertLess(abs(f.get('s').y - deeper.y), abs(f.get('s').y - (te.y if deeper is wr else wr.y)) + 6.0)


class TheFieldHasEdges(unittest.TestCase):
    """⚠️ `FIELD_HALF_WIDTH` was defined and barely used before this layer — a receiver could
    run the sideline at y = 40."""

    def testNobodyLeavesTheField(self):
        f = FS.FieldState(30.0).align()
        for _ in range(12):
            f.advance(targets={'wr1': (200.0, -90.0)})
        wr = f.get('wr1')
        # ⚠️ THERE IS GROUND PAST THE SIDELINE (2026-09-24): a man may run out of bounds onto the
        # apron -- that is how anybody goes out -- but no further.
        self.assertLessEqual(abs(wr.y), FS.FIELD_HALF_WIDTH + FS.SIDELINE_APRON + 1e-6)

    def testABlockIsAForceBalanceRatherThanAPinOrATax(self):
        """A block is a push, not a pin (owner, 2026-09-07).

        ⚠️ THIS TEST HAS NOW BEEN WRONG IN BOTH DIRECTIONS, and the two are instructive. It
        first asserted that an engaged man does NOT MOVE -- the pin the owner rejected outright
        ("blockers can't hold a defender, literally a penalty in real football"). It was then
        flipped to assert he creeps forward through the man on him, which is the drag model:
        a block as a fractional tax on his stride, so he always makes SOME ground however badly
        he is beaten. Both are wrong for the same reason -- neither is a contest.

        ⚠️ WHAT A FORCE MODEL CLAIMS INSTEAD, and what is pinned here: driving straight into an
        equal man gets you NOWHERE (he is not taxed, he is opposed), driving into a weaker one
        takes you THROUGH him, and neither has anything to do with whether he can still move --
        going AROUND is untouched, because a normal force is normal.
        """
        def rush(blockerBlocking, target, blocking=True):
            f = FS.FieldState(30.0).align()
            de, te = f.get('de'), f.get('te')
            te.x, te.y = de.x - 0.8, de.y            # squarely in his path
            te.blocking = blockerBlocking
            de.engagedWith, te.engagedWith = 'te', 'de'
            before = de.pos
            # ⚠️ BOTH MEN ARE DRIVEN BY AN EXPLICIT TARGET, so this measures the CONTACT LAW and
            # not `PassBlock`'s aiming. Building the fixture out of objectives put the blocker's
            # target BEHIND him -- `blockSpot` sets between his man and the passer, and hand-
            # placing him had already put him there -- so he pressed at nothing and the test
            # failed against a model that is correct in production. Measured on the real pass
            # path a blocker's intent points at his man with a median `n . w` of +0.74 and only
            # 5.6% points away. ⚠️ THAT IS THE UNIT-FIXTURE-TAKES-A-DIFFERENT-PATH TRAP (§15)
            # for the fourth time on this branch: check which path a fixture exercises before
            # believing what it says about the league.
            want = {'de': target(de)}
            if blocking:
                want['te'] = de.pos                  # he is driving into the man he is blocking
            f.advance(targets=want)
            # ⚠️ HE RUSHES TOWARD A SMALLER x -- the passer is behind the line -- so PROGRESS is
            # a fall in x. Reading the raw delta reports a won rep as a loss.
            return before[0] - de.x, abs(de.y - before[1])

        # ⚠️ ONE TICK, because this blocker cannot follow him -- with no objective he stands
        # where he is put, so from the second tick he is simply not in the way any more.
        f = FS.FieldState(30.0).align()
        fd = f.get('de'); fd.objective = FS.RushPasser()
        start = fd.x
        f.advance(targets={'de': (10.0, fd.y)})
        free = start - fd.x                         # ...with nobody in his way at all
        through, _ = rush(80.0, lambda de: (10.0, de.y))
        self.assertLess(abs(through), 0.05,
                        'an even man head-on was gone through, so the block is a tax not a wall')
        # ⚠️ WITH FOOTING A WEAKER BLOCKER GIVES GROUND SLOWLY, NOT ALL AT ONCE (owner, 2026-09-29: the
        # footing is right; who wins and how is the rush move's job, `_rushMoveWins`). A man being
        # carried backward brakes on a planted foot (`CONTACT_FOOTING`), so a 58 against an 80 is walked
        # back rather than run through -- measured 0.04 yards a tick against an even man's 0.008 -- and
        # only a badly outmatched blocker is driven straight through. What is pinned is the ORDER: the
        # weaker the blocker, the more ground he gives, and one side can still be far too strong.
        beaten, _ = rush(58.0, lambda de: (10.0, de.y))
        self.assertGreater(beaten, max(0.02, 3.0 * abs(through)),
                           'a clearly weaker blocker gave no more ground than an even one')
        routed, _ = rush(40.0, lambda de: (10.0, de.y))
        self.assertGreater(routed, 0.10,
                           'a badly outmatched blocker still stopped him -- one side cannot be too strong')
        # ⚠️ AND HE IS NOT FROZEN. The constraint is expressed along the line between the two
        # bodies and touches nothing else, so his lateral drive is his own -- which is what
        # "get around or through" (owner, 2026-09-10) needs in order to be two behaviours.
        _, sideways = rush(80.0, lambda de: (de.x, de.y + 20.0))
        self.assertGreater(sideways, 0.5, 'a blocked man cannot work laterally, which is a pin')
        # ⚠️ AND A BODY THAT IS NOT TRYING TO BLOCK HIM IS NOT A WALL -- he drives it along with
        # him and is slowed by carrying it, which is the mass being shared rather than a rule
        # about blocking. Without this the one contact law cannot be pointed at the whole field:
        # any two men who touched would lock together.
        luggage, _ = rush(80.0, lambda de: (10.0, de.y), blocking=False)
        self.assertGreater(luggage, 0.3, 'a man with no intent to block him stopped him dead')
        self.assertLess(luggage, free, 'driving a body along cost him nothing')

    def testTheManOnHimIsNoLongerDragAtAll(self):
        """⚠️ REWRITTEN AT STAGE 4, AND THE OLD ASSERTION WAS THE DEFECT. It required
        `dragOn` to take 65% of a blocked man's stride -- i.e. it pinned the block being a
        SLOW CLOCK, which is what §13 found and what `BLOCK_ENGAGED_DRAG` and
        `BLOCK_ENGAGED_FLOOR` were. The man he is in contact with is now a FORCE and is
        skipped by the drag entirely; charging him both would be a double count."""
        f = FS.FieldState(30.0).align()
        de, te = f.get('de'), f.get('te')
        de.objective, te.objective = FS.RushPasser(), FS.PassBlock()
        de.engagedWith, te.engagedWith = 'te', 'de'
        te.x, te.y = de.x - 0.8, de.y                 # squarely in his path
        self.assertEqual(FS.dragOn(f, de, (-1.0, 0.0)), 1.0,
                         'the man he is engaged with is still being charged as traffic')
        # ...and a bystander in the same spot still is traffic
        te.engagedWith = de.engagedWith = None
        self.assertLess(FS.dragOn(f, de, (-1.0, 0.0)), 1.0,
                        'a body in his path stopped costing anything')


class OneOrigin(unittest.TestCase):
    """⚠️ `field.receiverPosition` returns a position relative to the LINE OF SCRIMMAGE, so
    anything placed from it has to be offset before it is comparable to anyone else. Two
    coordinate systems in one play is the `puntLanding` trap, where a return ran the ball
    backwards."""

    def testAlignmentIsRelativeToTheLos(self):
        a = FS.FieldState(20.0).align()
        b = FS.FieldState(60.0).align()
        self.assertAlmostEqual(b.get('wr1').x - a.get('wr1').x, 40.0, places=6)
        self.assertAlmostEqual(a.get('wr1').y, b.get('wr1').y, places=6)

    def testYardsFromLosIsSigned(self):
        f = FS.FieldState(30.0).align()
        self.assertLess(f.yardsFromLos('qb'), 0.0, 'the quarterback is not behind the line')
        self.assertGreater(f.yardsFromLos('s'), 0.0)




class BurstIsNotSpeed(unittest.TestCase):
    """⚠️ NOTHING MODELLED ACCELERATION (owner: speed "doesnt really describe how long it
    takes to get to top speed"). Every player moved a flat `yardsPerRound(speed)` from a
    standing start, so a receiver hit full stride on the first tick and a runner breaking
    into open field had nothing left to do.

    ⚠️ THERE IS NO ACCELERATION ATTRIBUTE AND ONE IS NOT NEEDED. Burst derives from `power`
    and `agility` — but a BLEND of those correlates +0.80 with speed and would merely rename
    it. What makes it say something new is feeding time-to-top-speed as a RATIO, so the same
    burst means a different wind-up for a fast man than a slow one. Measured over the live
    league: 1.26s to 1.55s, against a real ~1.2-2.0s.
    """

    @staticmethod
    def _perTick(agility, power, speed, ticks=5):
        f = FS.FieldState(30.0).align(offenseSpeeds={'wr1': speed},
                                      attrs={'wr1': {'agility': agility, 'power': power}})
        out, last = [], f.get('wr1').pos
        for _ in range(ticks):
            f.advance(targets={'wr1': (90.0, -18.0)})
            p = f.get('wr1').pos
            out.append(F.distance(last, p))
            last = p
        return out

    def testHeDoesNotStartAtTopSpeed(self):
        d = self._perTick(80.0, 80.0, 80.0)
        self.assertLess(d[0], d[-1] * 0.9, 'full stride from a standstill')

    def testBurstWinsEarlyAndSpeedWinsLate(self):
        """The slot receiver and the deep threat, emerging rather than declared."""
        burst = self._perTick(88.0, 88.0, 73.0)
        fast = self._perTick(74.0, 74.0, 89.0)
        self.assertGreater(burst[0], fast[0], 'burst does not win the first step')
        self.assertGreater(fast[-1], burst[-1], 'top speed does not win the long run')
        self.assertGreater(sum(fast), sum(burst), 'the deep threat never gets there')

    def testTimeToTopSpeedIsFootball(self):
        """⚠️ THE BAR IS NOW MEASURED RATHER THAN ASSUMED, AND IT EXCLUDES THE OLD VALUE. It
        read 1.0-2.2s, which admitted the engine's own 1.37s -- and 1.37 is not football.
        Against `ngs_highlights` tracking, the biggest speed gain a real player achieves in any
        one-second window of a whole play is 4.19 yd/s at the median for a back and 5.47 at
        p90, so a constant rate has to sit below that and top speed arrives in roughly two to
        two and a half seconds. The old floor of 1.0s would need an acceleration no human
        produces even as a peak."""
        # ⚠️ MEASURED ON THE LAUNCH HE RUNS WITH (2026-10-09). This divided top speed by `accelerationOf`, a constant rate
        # the engine keeps only for leg drive into contact; running from a standstill is `launchOf`, which fades to
        # nothing at top speed, so "time to top" is the time to 95% of it. With the combine's top speeds that constant
        # quotient read 2.80 s at speed 90 while the legs actually get there in ~2.1.
        for speed in (65.0, 80.0, 93.0):
            f = FS.FieldState(30.0).align(offenseSpeeds={'wr1': speed})
            a = f.get('wr1')
            a0, top = FS.launchOf(a.agility, a.power), a.ratedTop
            t = 0.0
            while FS.launchAdvance(0.0, a0, top, t)[1] < 0.95 * top:
                t += 0.01
            self.assertTrue(1.8 <= t <= 2.8, f'{t:.2f}s to top speed at speed {speed}')


class ARouteBreakCreatesSeparation(unittest.TestCase):
    """⚠️ A PLAYER CANNOT TURN ON A DIME (owner). Before this a receiver cut six yards
    laterally in one tick at full speed, so a break cost him nothing — and a break that
    costs nothing cannot create separation, which is why `coverage.py` carries a hand-tuned
    `BREAK_SEPARATION` constant standing in for it.

    Measured, separation gained at the break:

        elite CB 70 v 96   +2.71
        quick CB 74 v 92   +3.34
        even    80 v 80    +4.75
        quick WR 92 v 74   +5.67
        elite WR 96 v 70   +6.04
    """

    @staticmethod
    def _comeback(wrAgi, cbAgi):
        f = FS.FieldState(30.0).align(
            techniques={'cb1': 'off'},          # the break is under test, not the release
            attrs={'wr1': {'agility': wrAgi, 'power': 80.0},
                   'cb1': {'agility': cbAgi, 'power': 80.0}})
        cb = f.get('cb1')
        cb.assignment = 'wr1'
        cb.objective = FS.CoverMan(mark='wr1')
        seps = []
        for _ in range(3):
            f.advance(targets={'wr1': (70.0, -18.0)})
            seps.append(F.distance(f.get('wr1').pos, f.get('cb1').pos))
        w = f.get('wr1')
        back = (w.x - 6.0, w.y - 3.0)
        for _ in range(2):
            f.advance(targets={'wr1': back})
            seps.append(F.distance(f.get('wr1').pos, f.get('cb1').pos))
        # ⚠️ RAW DISTANCE MEASURES A COMEBACK BACKWARDS. The receiver returns TOWARD a corner
        # who is trailing him, so the gap SHRINKS at the exact moment the corner is beaten --
        # measured, a good break scored -0.74 and a worse one -0.92, both "closer". What a
        # comeback creates is the defender carried PAST him, so the honest reading is how far
        # downfield of his man he has been left. Same trap as the coverage metric.
        cb, wr = f.get('cb1'), f.get('wr1')
        return seps, cb.x - wr.x

    def testBreakingBackShakesTheDefender(self):
        _s, overrun = self._comeback(80.0, 80.0)
        self.assertGreater(overrun, 1.0,
                           f'the comeback did not carry the defender past him: {overrun:+.2f}')

    def testAndHeRecovers(self):
        """Momentary separation, then the defender is back on him — not a permanent win."""
        s, _overrun = self._comeback(80.0, 80.0)
        self.assertLess(s[4], s[3] * 0.6, 'the defender never recovers from a break')

    def testAgilityDecidesIt(self):
        """⚠️ Took two goes. Raising the turn's SPEED cost did nothing because both men pay
        it — it is symmetric. And cutting speed then accelerating for a FULL tick restores
        it in the same call, so a 180-degree reversal ended at top speed: the break gained
        +4.20 for EVERY agility pairing, identical across a 96-v-70 mismatch. A turn has to
        cost TIME."""
        _a, wrWins = self._comeback(96.0, 70.0)      # quick receiver, heavy-footed corner
        _b, cbWins = self._comeback(70.0, 96.0)      # and the other way round
        self.assertGreater(wrWins, cbWins + 0.5,
                           f'agility is not deciding the break: {wrWins:+.2f} vs {cbWins:+.2f}')

    def testTheDefenderFollowsAManWhoComesBack(self):
        """⚠️ "Never surrender depth" is right against a vertical release and exactly wrong
        against a comeback — forbidden from following, the defender simply stood there and
        the break gained +8.07 whatever the matchup."""
        s, _overrun = self._comeback(80.0, 80.0)
        # ⚠️ 4.0, NOT 3.0 (2026-09-28). The failure this guards is the +8.07 of a defender forbidden
        # to follow; 3.0 sat just above the 2.84 the engine happened to produce. When a free runner
        # stopped losing speed to his own hips (`FACING_ONLY_WHEN_HELD`), the receiver kept a little
        # more through his reversal and it read 3.15 -- the corner still follows, by a wide margin.
        self.assertLess(s[4], 4.0, 'the defender is stranded downfield')


class TheSecondLevelIsAccountedFor(unittest.TestCase):
    """⚠️ EVERY ONE OF THESE WAS MASKED BY THE HANDOFF TO A SECOND MOVEMENT MODEL, and they
    surfaced the moment one loop owned the carry. The line phase ran a lenient break chance
    that hid an unblocked linebacker; the open field ran a carrier discount that hid a
    pursuit which could not close. Neither compensation exists now, so both faults have to be
    pinned where they actually live."""

    def _run(self, gap='B-right', los=30.0):
        f = FS.FieldState(los).align()
        f.assignRunObjectives(gap=gap, carrier='rb')
        return f

    def testBlockersDoNotAllClimbToTheSameMan(self):
        """⚠️ THE CLAIM SURVIVED ITS IMPLEMENTATION. This used to call `assignLeadBlocks`, a
        coordinator that assigned the whole unit at once, and it was written because greedy
        per-blocker choice put the tight end AND both receivers on the linebacker -- three men
        doing one job while the safety and both corners ran free.

        That coordinator is deleted (measured at **0 calls over 240 carries**, dead since
        blockers began choosing for themselves, and the one thing stopping objectives deciding
        off a `Picture`). So the property is asserted where it actually lives now: run the play
        and look at who ends up on whom.
        """
        # ⚠️ ASSERTED ON WHO THEY ARE GOING FOR, NOT ON WHO THEY HAVE HOLD OF. Whether a block
        # has FORMED by tick N is a timing accident of a synthetic field -- it moved when the
        # second level was given a read stance, and this test duly broke twice for reasons that
        # had nothing to do with clustering. Who each blocker has COMMITTED to is the claim.
        f = self._run()
        for _ in range(4):
            f.advance()
        on = {s: a.objective.committed for s, a in f.actors.items()
              if isinstance(a.objective, FS.LeadBlock) and a.objective.committed}
        self.assertTrue(on, 'no lead blocker picked anybody at all')
        self.assertEqual(len(on.values()), len(set(on.values())),
                         f'blockers are stacked on one man: {on}')

    def testTheReceiversTakeTheCornersAndTheTightEndWorksInside(self):
        """A receiver split eighteen yards wide has no business climbing to a linebacker."""
        f = self._run()
        for _ in range(4):
            f.advance()
        for wr, cb in (('wr1', 'cb1'), ('wr2', 'cb2')):
            got = f.get(wr).objective.committed
            self.assertIn(got, (None, cb), f'{wr} went hunting: he is going for {got}')
        te = f.get('te').objective.committed
        self.assertNotIn(te, ('cb1', 'cb2'), 'the tight end crossed the formation to a corner')

    def testPursuitTakesAnAngleRatherThanChasingTheMan(self):
        """⚠️ Running at where he IS closes at the difference of speeds, so a defender behind
        a carrier at full stride never arrives however long he chases. `interceptTime` is the
        one thing the retired movement model did better than the field."""
        f = self._run()
        rb = f.get('rb')
        rb.x, rb.y = f.los + 12.0, 0.0
        rb.vxs, rb.vys, rb.currentSpeed = 6.0, 0.0, 6.0   # away downfield, full stride
        # ⚠️ IN YARDS PER SECOND (`vxs`): the pursuit reads that, and setting the per-step `vx` left the back
        # standing still to the solver, so "run at the man" was the right answer and the test failed for it.
        cb = f.get('cb1')
        cb.x, cb.y = f.los + 12.0, -14.0            # abeam of him, out to the side
        f.ballCarrier = 'rb'
        at = {s: a.pos for s, a in f.actors.items()}
        t = FS.PursueBall().target(cb, f, lambda s: at[s])
        self.assertGreater(t[0], rb.x + 1.0,
                           f'he is running at the man, not at a point ahead of him: {t}')

    def testHeDoesNotRunHimselfIntoTheBackfield(self):
        """⚠️ The earliest point a linebacker can meet a back still gathering at the mesh IS
        the mesh, so an honest intercept sent him there at full speed: contact landed head-on
        two feet BEHIND the line on 60% of carries, with p25, p50 and p75 inside a tenth of a
        yard of each other. A spike that tight is a collision, not a distribution."""
        f = self._run()
        rb = f.get('rb')
        rb.x, rb.y = f.los - FS.MESH_DEPTH, 2.0     # taking the handoff, still behind it
        rb.vx, rb.vy = 0.2, 0.0
        lb = f.get('lb')
        f.ballCarrier = 'rb'
        at = {s: a.pos for s, a in f.actors.items()}
        t = FS.PursueBall().target(lb, f, lambda s: at[s])
        self.assertGreaterEqual(t[0], f.los,
                                f'the backer is chasing into the backfield: {t}')


class SettingTheEdgeIsAJobNobodyHas(unittest.TestCase):
    """⚠️ `Contain` is BUILT AND OFF, and the reason is measured rather than stylistic: over
    1,800 real carries the ball never once travelled wider than 7.2 yards from the middle
    (p50 1.8), while the corners align at -18.0 and +16.0. There is no outside run in this
    model, so a force player has no edge to set -- and switched on he measurably HURT, because
    leverage on a ball that never bounces is just a worse pursuit angle than the intercept.

    These pin what the verb DOES, so it is a dormant job rather than dead code, and they pin
    the alignment fact that keeps it dormant."""

    def _run(self, gap='B-right', los=30.0):
        f = FS.FieldState(los).align()
        f.assignRunObjectives(gap=gap, carrier='rb')
        return f

    def testHeKeepsTheBallInsideHim(self):
        f = self._run()
        rb = f.get('rb')
        rb.x, rb.y = f.los + 2.0, 4.0
        rb.vx, rb.vy = 4.0, 2.0                     # breaking for the right sideline
        cb = f.get('cb2')                            # the force man on that side
        f.ballCarrier = 'rb'
        at = {s: a.pos for s, a in f.actors.items()}
        t = FS.Contain().target(cb, f, lambda s: at[s])
        self.assertGreater(t[1], rb.y,
                           f'he gave up his outside shoulder: {t}')
        self.assertGreaterEqual(t[0], rb.x,
                                f'he let the ball get upfield of him: {t}')

    def testOnceTheBallIsOutsideHimHeTurnsAndRuns(self):
        """Recovering the edge after losing it is not something this model should hand out."""
        f = self._run()
        rb = f.get('rb')
        rb.x, rb.y = f.los + 2.0, 20.0              # already outside the corner
        rb.vx, rb.vy = 5.0, 1.0
        cb = f.get('cb2')
        f.ballCarrier = 'rb'
        at = {s: a.pos for s, a in f.actors.items()}
        job = FS.Contain()
        job.target(cb, f, lambda s: at[s])
        self.assertTrue(job.beaten, 'he still thinks he has the edge')
        rb.y = 0.0                                   # and the cutback does not give it back
        at['rb'] = rb.pos
        t = job.target(cb, f, lambda s: at[s])
        self.assertLess(t[1], 10.0, f'he recovered leverage he had lost: {t}')

    def testTheForcePlayersAreTheWidestOffBallDefenders(self):
        """⚠️ Naming the corners would make contain a fact about this roster. Taking a down
        lineman off his gap to set an edge turns a four-man front into a three-man front."""
        f = self._run()
        edges = set(f.edgeSetters())
        self.assertEqual(edges, {'cb1', 'cb2'}, f'wrong force players: {edges}')
        for slot in edges:
            self.assertFalse(f.get(slot).onTheLine, f'{slot} was pulled off the front')

    def testTheBallNeverGetsOutThereWhichIsWhyItIsOff(self):
        """The alignment fact that makes the verb dormant, pinned so a formation change that
        finally gives the run a perimeter shows up here as a failure worth reading."""
        widest = max(abs(FS.GAPS[g]) for g in FS.GAP_ORDER)
        for slot in ('cb1', 'cb2'):
            corner = abs(FS.DEFENSE_ALIGNMENT[slot][1])
            self.assertGreater(corner - widest, 5.0,
                               f'{slot} is now near the run -- contain may be live')
        self.assertFalse(FS.CONTAIN_ENABLED)


class TheLeadBlockActuallyHappens(unittest.TestCase):
    """⚠️ THE LINEBACKER WAS FREE ON 427 OF 427 TACKLES HE MADE, which is what put 53% of all
    carries on one collision whose p10 and p90 were two tenths of a yard apart. Two causes,
    both pinned here: he was tested at the wrong MOMENT, and the man assigned to him was
    aligned somewhere he could not get back from."""

    def _field(self, gap='B-right'):
        f = FS.FieldState(30.0).align()
        f.assignRunObjectives(gap=gap, carrier='rb')
        return f

    def testTheTightEndLeadsOnAnInsideRun(self):
        """⚠️ Attached at y=-6.0 he is nine yards from a linebacker at (+4.5, +2.0) and the
        carry is decided 1.5s after the snap, so he could not arrive whatever he was assigned
        to do. Measured, moving him into the backfield took the share of the backer's tackles
        made while BLOCKED from 0.3% to 32%."""
        # ⚠️ ELEVEN A SIDE (2026-09-24): the lead blocker is the blocking back, and the tight end
        # stays on the line blocking the end. The measurement below is the same lead block.
        f = self._field('B-right')
        te = f.get('hb')
        self.assertLess(abs(te.x - (f.los - FS.LEAD_BACK_DEPTH)), 1e-6,
                        'the lead back is not in the backfield on an inside run')
        self.assertLess(abs(te.y), abs(FS.GAPS['B-right']) + 0.01,
                        'he is not offset toward the hole')

    def testHeLeadsOnEveryRunNotJustInsideOnes(self):
        """⚠️ PRODUCTION ALREADY DECIDED THIS. `Play.runPlay` takes
        `blocker = self.offense.rosterDict['te']` UNCONDITIONALLY on every carry and feeds
        his blocking into `linePower` at 0.7 of 2.7, so the tight end is the runner's lead
        blocker in the live game whatever direction the play goes. A first pass here
        restricted it to inside gaps, which is a real football distinction and NOT the one
        the sim has been making -- inventing a second answer is how two engines diverge."""
        for gap in FS.GAP_ORDER:
            f = self._field(gap)
            self.assertLess(f.get('hb').x, f.los,
                            f'the lead back is not leading the run on {gap}')

    # ⚠️ PASSING AGAIN (2026-09-25) since blockers climb to the BALL SIDE of their man -- the tight
    # end's own block is the one that changed. It had hovered at the bar (2.66 -> 4.63 across a
    # 40-100 tight end) and flipped with unrelated changes; the note below is the history.
    def testTheTightEndsBlockingActuallyDecidesSomething(self):
        # ⚠️ EXPECTED FAILURE, ON PURPOSE (2026-09-22). Once contests ran every step and the
        # back's mesh deadline counted down on the real clock, this STOCK fixture -- every
        # defender a default 80, a run game averaging ~1.5 yards -- lost most of its line
        # sensitivity (600 carries: 1.72 -> 2.43 yards across a 40 -> 100 line). On REAL rosters
        # the gradient is intact and cleaner than before: 5.75 / 6.46 / 7.66 behind a
        # 60 / 80 / 100 line at 1,600 carries an arm, against 5.96 / 7.50 / 7.01 before. The
        # claim is right; this fixture can no longer see it. Re-point it at a real-roster pool
        # or delete it -- do not tune the engine to make a degenerate fixture pass.
        """⚠️ THE SILENT-DEFAULT FAMILY, and it already cost this engine `passRush`,
        `coverage` and `elusiveness`. Four sites contested a block with `(power + agility)/2`
        and there was no `blocking` attribute on the field at all, so a great blocking tight
        end and a poor one were the same man -- while production weights that attribute at
        26% of the line contest on every carry.

        ⚠️ FORCE THE VARIABLE, DO NOT CORRELATE IT. Terciles of real tight ends came back
        NON-MONOTONIC (4.12 / 5.04 / 3.99) because attributes proxy for one another -- the
        same trap `CLAUDE.md` records for coach `clockManagement` and wins. Forced, 40 against
        100 is 3.31 against 4.63 yards a carry."""
        import random

        import initiative as _I

        def arm(val, who='te'):
            # ⚠️ THROUGH THE TACKLE CONTEST, because that is where blocking now does its work.
            # A bare `advance` loop has no tackling, so the carrier simply runs to the end zone
            # and both arms saturate at 69.8 yards. Under the frozen model a block DELETED a
            # defender and showed up as position at the line; now it decides whether a man who
            # is still moving can bring the carrier down.
            rng = random.Random(3)
            out = []
            for i in range(120):
                slots = ['te'] if who == 'te' else list(FS.OFFENSE_LINE)
                out.append(_I.resolveRun({'attrs': {s: {'blocking': val} for s in slots}}, {},
                                         gap='B-right', rng=rng)['yards'])
            return sum(out) / len(out)

        weak, strong = arm(40.0, 'te'), arm(100.0, 'te')
        line0, line1 = arm(40.0, 'line'), arm(100.0, 'line')
        # ⚠️ THE LINE CARRIES THE CLAIM, BECAUSE ONE TIGHT END IS SMALLER THAN THE NOISE.
        # Measured over 400 carries with confidence intervals: the LINE moves ypc -0.81 -> 9.81
        # (+10.6, unmissable) while the tight end alone moves 7.21 +/-1.52 -> 8.05 +/-1.65, a
        # real +0.84 that needs on the order of 1500 carries to separate. At the 120 this test
        # can afford it is a coin flip, and it duly started failing BACKWARDS -- which reads as
        # "blocking decides nothing" when what it means is "this test cannot see it".
        self.assertGreater(line1, line0 + 3.0,
                           f'blocking decides nothing: 40 gave {line0:.2f}, 100 gave {line1:.2f}')
        self.assertGreater(strong + 2.0, weak, 'the tight end is actively backwards')

    def testEngagementIsTestedInsideTheTickNotAtItsEdge(self):
        """⚠️ A tick is 0.75s and a climbing blocker covers four yards in it. Measured over
        600 carries he was inside the radius at the BOUNDARY on 53.4% of ticks and passed
        inside it DURING the tick on 79.2% -- and at the decisive tick his mean boundary
        distance was 2.48 yards against a 2.40 radius. Missing by a tenth of a yard,
        systematically, on every carry in the league."""
        f = self._field()
        b, d = f.get('te'), f.get('lb')
        b.objective = FS.LeadBlock(gapY=0.0)
        b.objective.committed = 'lb'
        b.engagedWith = d.engagedWith = None
        # He starts and ends the tick well outside reach, but runs straight through his man.
        d.x, d.y, d.vx, d.vy = f.los, 0.0, 0.0, 0.0
        b.x, b.y = f.los, 9.0
        b.vx, b.vy = 0.0, 18.0                      # passed clean through him this tick
        f._engageLeadBlocks()
        self.assertEqual(b.engagedWith, 'lb',
                         'he ran through his man and the boundary test missed it')

    def testTheBackerIsBlockedOnARealCarry(self):
        """⚠️ The end-to-end version of the two above: over a real line phase, SOME lead
        block has to form. Zero is the signature of both faults and is what the run game
        measured for the whole of its life."""
        import random
        rng = random.Random(4)
        blocked = 0
        for _ in range(40):
            f = FS.FieldState(30.0, rng=rng).align()
            f.assignRunObjectives(gap='B-right', carrier='rb')
            for _t in range(4):
                f.advance()
                # ⚠️ ANY SECOND-LEVEL MAN, NOT THE `lb` SLOT. The slot is a label: on a B-right
                # run the man flowing across the hole is often `dl5`, the backside backer, while
                # `lb` plays a deep `LastLine` job -- and the lead blocker PICKS HIS OWN MAN. What
                # this pins is that he blocks SOMEBODY off the line; zero is the fault.
                te = f.get('te')
                d = f.get(te.engagedWith) if te.engagedWith else None
                if d is not None and not d.onTheLine:
                    blocked += 1
                    break
        self.assertGreater(blocked, 0, 'no lead block ever forms at the second level')



class EveryPlayerIsABody(unittest.TestCase):
    """Stage 2 of the force model (§14.4): mass and ONE accumulator, and nothing pushes yet.

    ⚠️ THE VALUE OF THE STAGE IS THAT IT DID NOT MOVE THE LEAGUE. Stages 4-6 are measured
    against it, so if introducing the integrator shifts anything, every later measurement is
    against a moved baseline. What is pinned here is therefore both halves: the machinery is
    real, and while nothing pushes it is inert.
    """

    def testMassIsAPositionAndNotASlotString(self):
        """⚠️ `ol1`..`ol5` are five interchangeable bodies and the digits are not part of the
        position. Looking the raw slot up means every numbered slot in the league misses the
        table and falls through to the default -- so the line would weigh what a quarterback
        weighs, silently and with nothing raising."""
        self.assertEqual(FS.massOf('ol1'), FS.massOf('ol5'))
        self.assertEqual(FS.massOf('wr1'), FS.massOf('wr2'))
        self.assertGreater(FS.massOf('ol3'), FS.massOf('cb1'))
        self.assertGreater(FS.massOf('dl1'), FS.massOf('wr1'))
        self.assertGreater(FS.massOf('lb'), FS.massOf('rb'))

    def testAStrongerBodyAtTheSamePositionIsHeavier(self):
        """Mass is the position AND the man -- `dragOn`'s own split, so the two cannot
        disagree once traffic becomes a force and that line is deleted."""
        self.assertGreater(FS.massOf('rb', 100.0), FS.massOf('rb', 80.0))
        self.assertGreater(FS.massOf('rb', 80.0), FS.massOf('rb', 60.0))
        self.assertAlmostEqual(FS.massOf('rb', 80.0), FS.MASS_BY_SLOT['rb'])

    def testTheIntegratorIsForceOverMass(self):
        """⚠️ THE SAME PUSH ON TWO BODIES MOVES THEM IN INVERSE PROPORTION TO THEIR MASS,
        exactly -- that is `a = F / m` and not a resemblance to it. Six contact models used to
        answer this in six currencies (a share of time, a dice roll, yards of give, a position
        write, another share, a probability) and none of them could compose with any other.

        ⚠️ MEASURED ON THE INTEGRATOR ITSELF, NOT THROUGH `moveToward`, because the top-speed
        cap sits below it and would clamp a push this size -- which is the open stage-4
        question, and a test that rode on the answer would freeze whichever one shipped."""
        heavy = FS.Actor('ol3', FS.OFFENSE, 0.0, 0.0)
        light = FS.Actor('cb1', FS.DEFENSE, 0.0, 0.0)
        for a in (heavy, light):
            a.applyForce(0.0, 2000.0)
            a._integrateForces(0.75)
        self.assertGreater(light.vys, heavy.vys)
        self.assertAlmostEqual(light.vys / heavy.vys, heavy.mass / light.mass, places=9)

    def testHisOwnLegsGoThroughTheSameSum(self):
        """⚠️ STAGE 3: pushing off the ground is not a privileged mechanism. A man who is
        driving with his legs and being driven by a blocker is ONE addition, not two
        mechanisms taking turns -- which is what lets one side be too strong rather than one
        side spending the other's clock."""
        a = FS.Actor('rb', FS.OFFENSE, 0.0, 0.0)
        self.assertEqual((a.forceX, a.forceY), (0.0, 0.0))
        a.moveToward((30.0, 0.0), 1.0, arrive=False)
        self.assertGreater(a.currentSpeed, 0.0, 'his legs never reached the accumulator')
        self.assertEqual((a.forceX, a.forceY), (0.0, 0.0), 'the sum was not spent')

    def testForcesAddRatherThanCompete(self):
        """⚠️ THE WHOLE REASON FOR AN ACCUMULATOR. A man blocked and jammed and in traffic
        used to take three unrelated penalties in three unrelated currencies; two pushes on
        one body are one sum."""
        a = FS.Actor('rb', FS.OFFENSE, 0.0, 0.0)
        a.applyForce(0.0, 300.0)
        a.applyForce(0.0, -700.0)
        self.assertAlmostEqual(a.forceY, -400.0)

    def testAPushIsSpentOnceAndThenGone(self):
        a = FS.Actor('rb', FS.OFFENSE, 0.0, 0.0)
        a.applyForce(0.0, 900.0)
        a.moveToward((30.0, 0.0), 1.0, arrive=False)
        self.assertEqual((a.forceX, a.forceY), (0.0, 0.0))

    def testAnEmptyAccumulatorTouchesNothing(self):
        """⚠️ THIS IS STAGE 2'S BYTE-IDENTITY, AS A PROPERTY RATHER THAN A HARNESS RESULT.
        `v += 0.0` is already identity in IEEE-754, but the short-circuit is what makes the
        claim readable off the code -- and a stage that moves the league by one ulp is a
        stage every later measurement is wrong against."""
        a = FS.Actor('rb', FS.OFFENSE, 0.0, 0.0)
        a.vxs, a.vys = 3.3, -1.7
        a._integrateForces(0.25)
        self.assertEqual((a.vxs, a.vys), (3.3, -1.7))

    def testTheFieldClearsForcesEverySliceRatherThanEveryRound(self):
        """⚠️ CONTACT IS GEOMETRY AND GEOMETRY IS PER SLICE. A force surviving into the next
        slice is a push from a collision that has already ended -- the same sampling-invariance
        split (rates per ROUND, geometry per SLICE) this file has paid for four times."""
        f = FS.FieldState(30.0).align()
        f.get('rb').applyForce(0.0, 5000.0)
        f.advance(targets={'rb': (60.0, 2.0)})
        self.assertEqual((f.get('rb').forceX, f.get('rb').forceY), (0.0, 0.0))
        # ...and a man who never moves does not hoard one either
        f.get('ol3').applyForce(0.0, 5000.0)
        f.advance()
        self.assertEqual((f.get('ol3').forceX, f.get('ol3').forceY), (0.0, 0.0))

if __name__ == '__main__':
    unittest.main(verbosity=2)
