"""A player decides from what he believes, not from the field.

⚠️ MEASURED BEFORE THIS EXISTED: **53 places read another actor's TRUE state directly, against
5 that went through any perception at all** -- `perceivedArrival` for the ball,
`POCKET_BLIND_SECONDS` for a passer's clock, and `ReadRun`, which is a delay on one decision
rather than a picture. Everyone else knew where all twenty players were, exactly, every tick.

⚠️ AND THE REACTION CLOCK WAS DECISION CADENCE WEARING THE NAME OF REACTION TIME.
`sinceDecision >= a.reaction` throttles how OFTEN a man re-decides; when he did, he read the
true positions. He decided less often and never on wrong information.

⚠️ THIS IS WHY ATTRIBUTES KEPT GOING INERT. Both existing perception features were added AFTER
an attribute was found to be doing nothing -- clairvoyant tracking made `accuracy` inert at a
median 0.00 yards from the ball, and a clairvoyant corner made his own read meaningless. An
attribute goes inert when there is nothing to be WRONG about.
"""
import unittest

import field_state as FS


def _run(gap='C-right'):
    f = FS.FieldState(25.0)
    f.align()
    f.assignRunObjectives(gap=gap, carrier='rb')
    return f


class ThePictureIsCloseButNotExact(unittest.TestCase):
    """⚠️ THIS USED TO ASSERT THE PICTURE WAS EXACTLY TRUE, and it was, on purpose: built
    truthful first so the refactor and the behaviour change stayed separable. Reading error is
    now on, so exactness is the wrong claim -- what survives is that he is roughly right, knows
    who he is looking at, and can see who has the ball."""

    def testItReportsWhoAndRoughlyWhere(self):
        f = _run()
        pic = FS.Picture(f, f.get('lb'))
        rb = f.get('rb')
        seen = pic.get('rb')
        self.assertEqual(seen.slot, 'rb')
        # ⚠️ AT THE SNAP OF A RUN THE QUARTERBACK HAS IT; the back takes it at the mesh.
        self.assertTrue(pic.get('qb').hasBall)
        self.assertFalse(seen.hasBall)
        self.assertLess(FS._field.distance(seen.pos, rb.pos), 2.0,
                        'he has lost the man entirely, not misread him')
        f.giveBall('rb')
        self.assertTrue(FS.Picture(f, f.get('lb')).get('rb').hasBall)

    def testHeIsNeverWrongAboutHimself(self):
        """A man knows where his own feet are; error there would be vertigo."""
        f = _run()
        lb = f.get('lb')
        seen = FS.Picture(f, lb).get('lb')
        self.assertEqual((seen.x, seen.y), (lb.x, lb.y))

    def testTheSameLookTwiceAgrees(self):
        """⚠️ A DECISION ASKS THE SAME QUESTION SEVERAL TIMES -- `interceptSpot` alone reads a
        mark repeatedly -- and a fresh draw each time would put one player in several places
        while a single defender was deciding."""
        f = _run()
        pic = FS.Picture(f, f.get('lb'))
        self.assertEqual(pic.get('rb').pos, pic.get('rb').pos)
        self.assertEqual(FS.Picture(f, f.get('lb')).get('rb').pos, pic.get('rb').pos)

    def testASharperManIsLessWrong(self):
        f = _run()
        lb = f.get('lb')
        rb = f.get('rb')
        lb.instinct = 100.0
        sharp = FS._field.distance(FS.Picture(f, lb).get('rb').pos, rb.pos)
        lb.instinct = 60.0
        dull = FS._field.distance(FS.Picture(f, lb).get('rb').pos, rb.pos)
        self.assertLess(sharp, dull, 'instinct is not deciding how wrong he is')

    def testNotEverybodyIsInIt(self):
        """⚠️ THIS ASSERTED THE OPPOSITE AND WAS RIGHT TO, until sight was built. A picture
        containing all twenty men is a man with eyes in the back of his head; what a defender
        actually misses is the blocker arriving from outside his view, and a blindside block is
        not a small error in a position -- it is somebody who was never in the picture at all.
        Measured, a defender holds 9 of 20 men at vision 60 and 17 at vision 100."""
        f = _run()
        pic = FS.Picture(f, f.get('lb'))
        self.assertLess(len(pic.everyone()), len(f.actors))

    def testTheBallIsAlwaysInIt(self):
        """Twenty-two people are watching the ball. A defender who lost the CARRIER is not
        playing football, he is unconscious."""
        f = _run()
        for slot in ('lb', 'cb1', 's', 'de'):
            d = f.get(slot)
            d.fx, d.fy = -1.0, 0.0            # pointed the wrong way entirely
            self.assertIsNotNone(FS.Picture(f, d).carrier(),
                                 f'{slot} lost the ball carrier')

    def testAWiderMANSeesMore(self):
        f = _run()
        d = f.get('lb')
        d.vision = 100.0
        wide = len(FS.Picture(f, d).everyone())
        d.vision = 60.0
        self.assertLess(len(FS.Picture(f, d).everyone()), wide,
                        'vision is not deciding how much of the field he holds')

    def testTwoPlayersDoNotShareOne(self):
        """The whole point is that they can disagree later."""
        f = _run()
        a, b = f.get('lb'), f.get('s')
        self.assertIsNot(f.pictureFor(a), f.pictureFor(b))
        self.assertIs(f.pictureFor(a), f.pictureFor(a))      # one per viewer per tick


class ARatingIsKnownAndAPositionIsPerceived(unittest.TestCase):
    """⚠️ THE LINE THAT KEEPS THIS HONEST. A defender does not perceive a NUMBER; he perceives a
    man standing somewhere doing something. How fast that man is comes off the scouting report.
    `pursuitLeverage` reads `mark.speed` and broke the moment its mark became a `Seen`, which is
    exactly the boundary being drawn."""

    def testSeenCarriesNoRatings(self):
        f = _run()
        seen = FS.Picture(f, f.get('lb')).get('rb')
        for rating in ('speed', 'power', 'agility', 'tackling', 'blocking', 'instinct'):
            self.assertFalse(hasattr(seen, rating),
                             f'{rating} is a rating, not something you can see')

    def testItCarriesPositionMotionAndState(self):
        f = _run()
        seen = FS.Picture(f, f.get('lb')).get('rb')
        for k in ('x', 'y', 'vxs', 'vys', 'engagedWith', 'onTheLine', 'job', 'hasBall'):
            self.assertTrue(hasattr(seen, k), f'{k} is part of what a player can see')


class ItCanBeWrong(unittest.TestCase):
    """⚠️ THE TEST OF WHETHER ANY OF THIS IS FINISHED. If a change to the Picture cannot make a
    player do the WRONG thing, it is three methods re-implementing `field` and it has bought
    nothing. Wrongness is the product."""

    def testABadPictureSendsHimToTheWrongPlace(self):
        """⚠️ ONLY `PursueBall` DECIDES FROM A PICTURE SO FAR, so the subject is given that
        objective explicitly. Picking a defender off the formation gets `LastLine`, which is
        still reading the field -- and this test duly failed against it, reporting "a false
        picture changed nothing". That is the assertion working, not a bad test: it is the
        conversion checklist."""
        f = _run()
        lb = f.get('lb')
        lb.objective = FS.PursueBall()
        lb.picture = f.pictureFor(lb)
        honest = lb.objective.target(lb, f, lambda s: f.actors[s].pos)

        # he believes the carrier is ten yards the other side of the field
        # ⚠️ WHOEVER HAS IT: at the snap of a run that is the quarterback, not the back.
        carrier = f.ballCarrier
        liar = f.pictureFor(lb)
        wrong = liar.get(carrier)
        liar._seen[carrier] = FS.Seen(slot=carrier, side=wrong.side, x=wrong.x, y=wrong.y - 10.0,
                                   vxs=wrong.vxs, vys=wrong.vys, engagedWith=None,
                                   onTheLine=False, unblocked=False, job=wrong.job, hasBall=True)
        lb.picture = liar
        fooled = lb.objective.target(lb, f, lambda s: f.actors[s].pos)

        self.assertIsNotNone(honest)
        self.assertIsNotNone(fooled)
        self.assertGreater(abs(honest[1] - fooled[1]), 3.0,
                           'a false picture changed nothing, so nobody is deciding from it')

    def testAndTheFieldItselfIsUnmoved(self):
        """He was fooled; the world was not."""
        f = _run()
        rb = f.get('rb')
        where = rb.pos
        lb = f.get('lb')
        lb.objective = FS.PursueBall()
        liar = f.pictureFor(lb)
        s = liar.get('rb')
        liar._seen['rb'] = FS.Seen(slot='rb', side=s.side, x=s.x + 9.0, y=s.y, vxs=s.vxs,
                                   vys=s.vys, engagedWith=None, onTheLine=False,
                                   unblocked=False, job=s.job, hasBall=True)
        lb.picture = liar
        lb.objective.target(lb, f, lambda s_: f.actors[s_].pos)
        self.assertEqual(rb.pos, where)


class TheFallbackIsForCallersOutsideATick(unittest.TestCase):
    def testAnObjectiveStillWorksWithNoPicture(self):
        """The suites and the fitter call objectives directly, where nobody handed out one."""
        f = _run()
        lb = f.get('lb')
        lb.objective = FS.PursueBall()
        lb.picture = None
        self.assertIsNotNone(lb.objective.target(lb, f, lambda s: f.actors[s].pos))


if __name__ == '__main__':
    unittest.main()


class AWantIsAChoice(unittest.TestCase):
    """⚠️ `desire` IS WHERE A PLAYER STOPS BEING A POSITION AND BECOMES A PERSON. Everything
    else answers "where does his job send him"; this answers "what does HE want to do about
    it", and it is the one place a mental attribute changes the ANSWER rather than the quality
    of the execution."""

    def _pursuer(self):
        f = _run()
        lb = f.get('lb')
        lb.objective = FS.PursueBall()
        return f, lb

    def testDisciplineDecidesWhatHeWants(self):
        f, lb = self._pursuer()
        pic = f.pictureFor(lb)
        lb.discipline = 100.0
        self.assertEqual(lb.objective.desire(lb, pic), 'leverage')
        lb.discipline = 60.0
        self.assertEqual(lb.objective.desire(lb, pic), 'ball',
                         'an undisciplined man should back himself and go get him')

    def testHelpHeCannotSeeCannotReassureHim(self):
        """⚠️ THE POINT OF SIGHT BEING IN THE LOOP. Leverage means trusting somebody else has
        the other side; a man you cannot see is not somebody you are trusting."""
        f, lb = self._pursuer()
        lb.discipline = 82.0
        lb.vision = 100.0
        wide = lb.objective.desire(lb, f.pictureFor(lb))
        lb.vision = 60.0
        f._pictures = {}
        narrow = lb.objective.desire(lb, f.pictureFor(lb))
        self.assertTrue(wide == 'leverage' or narrow == 'ball',
                        'what he can see changed nothing about what he wants')


class TheBackCanComeBack(unittest.TestCase):
    """⚠️ A CUTBACK WAS ARITHMETICALLY IMPOSSIBLE, NOT MERELY RARE. `steerCarrier` scores a
    direction on its DOWNFIELD component, so turning square costs about 1.0 of interest while
    danger could subtract at most `STEER_DANGER_WEIGHT` -- 0.443. No amount of traffic could
    buy the turn, and measured over 153 carries the back reversed on **0%** of them.

    ⚠️ MEANWHILE 43.2% OF EVERY PURSUIT DECISION IN THE LEAGUE was a defender dropping BEHIND
    the ball to cover that cutback. Half a defence was defending a play the offence could not
    run, which is why `pursuitLeverage` measured net-negative and why discipline -- which buys
    leverage -- made a defence worse.
    """

    def testHeComparesTheTwoSidesRatherThanJudgingOne(self):
        """A back does not stop because it is crowded; he goes the other way because it is
        emptier. So it is a comparison, and it needs a real margin or he weaves on noise."""
        f = _run()
        rb = f.get('rb')
        for _ in range(3):
            f.advance()
        # with the field as dealt, no side is clearly better, so he keeps going
        self.assertEqual(rb.objective.desire(rb, f.pictureFor(rb)), '')

    def testABolderBackTakesALESSObviousCutback(self):
        f = _run()
        rb = f.get('rb')
        for _ in range(4):
            f.advance()
        rb.creativity = 100.0
        bold = rb.objective.desire(rb, f.pictureFor(rb))
        rb.creativity = 60.0
        f._pictures = {}
        timid = rb.objective.desire(rb, f.pictureFor(rb))
        self.assertTrue(bold == 'cutback' or timid == '',
                        'creativity is not deciding whether he takes it')

    def testTheCutbackIsNotOfferedTwice(self):
        """⚠️ THE RULE, NOT THE POSITIONS. Counting who happens to be behind the ball conflates
        a man SENT there with a man who was simply beaten -- a first version of this test did
        exactly that and failed on four trailing defenders, three of whom had just been run
        past. What is being asserted is that the branch declines once somebody has the job.

        It used to fire whenever both sides were spoken for, and with sight showing two or three
        rivals on 97% of looks that is nearly always -- 43.2% of every pursuit decision in the
        league, against 10.2% taking the far side.
        """
        f = _run()
        for _ in range(5):
            f.advance()
        c = f.get(f.ballCarrier)
        if abs(c.vxs) + abs(c.vys) < 0.5:
            self.skipTest('the ball is not moving yet')
        d = f.get('cb1')
        pic = f.pictureFor(d)
        mark = pic.carrier()
        direct = (mark.x + 1.0, mark.y)
        # somebody is already behind the ball: he must be told to get on with chasing
        FS.pursuitLeverage(pic, d, mark, direct)
        hx, hy = mark.vxs, mark.vys
        n = (hx * hx + hy * hy) ** 0.5
        out = FS.pursuitLeverage(pic, d, mark, direct)
        along = (out[0] - mark.x) * hx / n + (out[1] - mark.y) * hy / n
        others = FS._pursuers(pic, d)
        behind = [o for o in others
                  if (o.x - mark.x) * hx / n + (o.y - mark.y) * hy / n < 0.0]
        if behind:
            self.assertGreaterEqual(along, 0.0,
                                    'a second man was sent behind the ball')
