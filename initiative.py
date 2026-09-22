"""One play, resolved in initiative order — the three modules composed.

⚠️ EACH MODULE WAS VALIDATED ALONE AGAINST HARVESTED INPUTS. `field.py` proved pursuit works
by angle, `rush.py` that a turn loop produces a real sack AND pressure rate, `coverage.py`
that the depth gradient falls out of geometry. None of that tests them TOGETHER, and
composition is where the ordering bugs live — `rush.py` alone had two inversions that only
appeared once its pieces ran in sequence.

The turn economy (owner): MOVEMENT is free and always happens, ONE ACTION per turn, and a
REACTION is held against a trigger. Order is INTERLEAVED — all ten players in one order
regardless of side — rolled per play and held for it.

⚠️ MOVEMENT RESOLVES SIMULTANEOUSLY AT THE TOP OF THE ROUND; ONLY ACTIONS INTERLEAVE. If
movement were on-turn, acting first would also mean MOVING first, so speed and initiative
would compound and a quick player with a high roll would reach his spot before a defender
had moved at all. Geometry has to update together or the field is incoherent.
"""
from typing import Dict, List, Optional
import math as _math
import random as _random

import field as _field
import routes as _routes
import coverage as _cov
import field_state as _fs
import rush as _rush


# ⚠️ ACTING FIRST IS NOT SIMPLY BETTER, which is what makes the order interesting rather
# than a second rating. Initiating (a rusher, a receiver off the line) wants to act early;
# REACTING (coverage, a run/pass read) wants to act late, because acting early means
# committing before the play has said anything. The held action is how an early player buys
# his way out of that — so high initiative buys a CHOICE, not an outcome.
INITIATIVE_SPREAD = 6.0

# ── the quarterback's reaction to pressure ───────────────────────────────────
# ⚠️ TUNED AGAINST pressure->sack, NOT against the sack rate. The sack rate is an OUTPUT of
# how often a rusher arrives times how often the quarterback fails to deal with it, and
# tuning it directly would just restore the flat constant this whole model replaces.
ESCAPE_PIVOT = 80.0
# ⚠️ RE-DERIVED AFTER THE FORCED THROW LANDED, and the earlier 0.90 was correct for a model
# where a pressured quarterback had no way out. Once he could throw it away badly, plays
# that used to end with him on the ground ended with a bad ball instead and sacks fell
# 6.94% -> 3.69%. The temptation is to shorten the rusher's arc to buy them back; that runs
# pressure to 57% and prices the whole rush off one number again. The escape is the right
# dial because it is the term the forced throw actually competes with.
ESCAPE_AT_PIVOT = 0.719
ESCAPE_SWING = 0.019
ESCAPE_RUSHER_SWING = 0.005
ESCAPE_FLOOR = 0.04
ESCAPE_CEILING = 0.96
ESCAPE_SECOND_EFFORT = 0.276
ESCAPE_YARDS_BOUGHT = 5.0

# ── the catch, and what kind of runner it leaves ─────────────────────────────
# What a receiver keeps when the route asked him to stop and wait. Below the floor above,
# because that floor is for a man who is moving and merely covered.
HELP_SPREAD_BASE = 5.0
HELP_SPREAD_PER_AIR_YARD = 0.42
DEFENDERS_ON_FIELD = 5

# ⚠️ A PLAY RUNS AT A REAL YARD LINE, NOT AT ZERO. `clampToField` holds everyone inside
# the field and OWN_GOAL is 0, so a play aligned at the goal line has its whole backfield
# clamped away — the quarterback's drop, the pocket and the rush all flatten onto x=0.
# It also put the drawn play twenty-five yards left of the line of scrimmage, because the
# exporter was subtracting a line the field was not using.
# ⚠️ WHERE THE PLAY IS HAPPENING, and for a long time it was a CONSTANT. Every snap in the
# league was resolved as if from the offense's own 25 with seventy-five yards of field in
# front of it -- so a fade from the opponent's 8 ran routes into an end zone that was not
# there, coverage never compressed with the field, and the safety had room he does not have.
# Group 1 then truncated the gain at the REAL goal line, which turns every long red-zone
# completion into a touchdown: measured, 2.64 passing touchdowns a team-game against a real
# ~1.6, on 213 passing yards -- 81 yards per touchdown where real football needs 150. It is
# the whole of the scoring excess. Third-down conversion (40.2% against a real 39%), first
# downs and total yards were all already right; only the conversion of yards into points was
# not, at 16.0 yards per point against 19.2.
#
# Kept as the default so existing callers and every suite keep the frame they were written
# against; callers who know where they are should say so.
PLAY_LOS = 25.0

# ⚠️ ONE RUSH MODEL, AND IT IS THE FIELD'S. Two ran at once: `rush.py` decided whether a
# rusher got home from an arc length and a protection CONSTANT, while `field_state` moved
# real bodies through real blocks. They disagreed about everything except that pressure
# had happened — the drawn rush was never the rush that produced the sack, and neither
# knew about the other's protection. `rush.py` also has no idea a line exists: its
# PROTECTION_BASE of 80 stands in for blockers that are now on the field, so running both
# charges the offense for protection twice and the sack rate went where you would expect
# (70.5% of dropbacks at league-average ratings, against a real 7%).
# The field owns arrival now, because it is the model that knows where anybody is.
FIELD_RUSH = True
# How close an unblocked rusher must get to count as having arrived.
# ⚠️ RE-DERIVED AT THREE SLICES, AND IT WENT DOWN RATHER THAN UP. Under one sample a round a
# rusher's approach was measured once, at the tick edge, and the radius had to be generous to
# catch him at all; sampled at the model's own reaction time he is genuinely tracked into
# contact, so the radius can be tighter and still convert. That direction is the tell that
# sub-stepping is the right route -- the discontinuous kinematics fix needed this number
# LARGER (1.9) to paper over the same coarseness.
# ⚠️ THE THROW OUTCOME FROM THE FIELD. The ball is real (`FieldState.throw`, `BallInAir`,
# `flightSeconds` from distance and arm strength), the flight happens BEFORE the outcome, and
# `field_state.resolveArrival` reads who actually got to it -- replacing an interception
# credited by lookup to whoever was assigned.
#
# ⚠️ IT TOOK THREE FIXES, AND THE FIRST TWO ARE THE SAME BUG WEARING DIFFERENT CLOTHES: an
# off-target throw cost the offence nothing. Completions sat at 78% against a real 65 and
# interceptions at 0.05% against 2.3.
#
#   1. THE RECEIVER WAS HANDED THE ARRIVAL POINT BY THE CALLER. `flightTargets[receiver] =
#      ball.at`, pushed in from this loop -- the owner's "nothing is handed" rule broken in the
#      one place it most changes an outcome, and it gave the feed no `intent` to narrate. It is
#      a PHASE on `RunRoute` now, the shape `CoverMan` already had.
#
#   2. AND THE PHASE WAS CLAIRVOYANT, so fixing (1) alone changed nothing. Given the true
#      landing spot the instant the ball left the hand, he ran straight to it and arrived
#      **0.00 yards from it at the median** -- a throw three yards off caught as cleanly as one
#      on the numbers. `perceivedArrival` makes the read improve as the ball falls, so a bomb
#      starts as a guess and a slant is read at once. Median distance at arrival: 0.31 yards.
#
#   3. ⚠️ AND THE MISS STILL HAS TO SURVIVE THE FLIGHT, WHICH IN THE PLANE IT CANNOT. A ball
#      thrown wide is one a receiver can RUN TO -- that is what tracking is, and it is correct
#      football -- so horizontal accuracy is absorbed by design. Height is the miss he cannot
#      chase, because he cannot grow (owner, 2026-09-06). `BallInAir.z` against `reachCeiling`
#      is what makes `accuracy` bite, and it puts the fifth core-5 attribute to work: `reach`
#      is generated on every player in the league and neither engine has ever read it.
#
# ⚠️ ALL FOUR BALL-PLAYING ROLES SHARE ONE VERB (`field_state.playTheBall`). The receiver, the
# corner, the safety and the zone defender do the same thing when a ball is up, and building it
# per role is how the receiver ended up with a caller-side override while the corner had a
# phase -- two mechanisms for one behaviour.
#
# ⚠️ ON since 2026-09-06, and it is ON BECAUSE IT MEASURES BETTER THAN WHAT IT REPLACES, not
# because it is the nicer model. Weighted error against football, same seeds, same harness:
# the field arrival is **0.061**, the old separation-number path **0.157**. Completion 64.4
# against a real 65, interceptions 2.54 against 2.3, sacks 6.38 against 7.0.
FIELD_ARRIVAL = True

ARRIVAL_YARDS = 1.536
# And how close before the passer feels him. Wider, because pressure is about proximity
# and arrival is about contact.
# ⚠️ AND THE DESIGN'S DISTINCTION SURVIVES. Pressure is proximity, arrival is contact, and at
# this sampling the two stay genuinely apart -- 1.6 against 1.3 -- where the discontinuous fix
# could only hit the rates by collapsing them onto the same number and breaking
# `testMostPressureNeverReachesHim`, which asserts they are different events.
DISRUPT_YARDS = 2.899
# ⚠️ FREE RUSHERS ONLY. A held rusher's pressure is his blocker reaching the passer, and
# that distance is body contact -- see `_fieldRush`.
POCKET_COLLAPSE_YARDS = 2 * _fs.BODY_RADIUS

# ⚠️ THE BAR IS IN CORRECTED UNITS. It was 52, which under the old separation model meant
# 4.4 yards of space -- so the quarterback only ever threw to a man who was wide open, and
# every catch was uncontested by construction. Once separation was calibrated to the real
# ~2.7 yard average the same NUMBER meant something far stricter, and he held the ball,
# got pressured and forced instead. Move the two together or the read and the throw stop
# describing the same football.
# ⚠️ HOW MUCH OF THE LEAD A QUARTERBACK WITH NO ANTICIPATION AT ALL STILL GETS. Not zero --
# throwing at a sprinting receiver's back is not a throw anybody makes -- but low enough that
# a poor passer's ball is habitually behind the man.
ANTICIPATION_FLOOR = 0.82

# ⚠️ A QUARTERBACK COULD NOT OVERTHROW, AND THAT DELETED HALF OF WHY INTERCEPTIONS HAPPEN
# (owner, 2026-09-09, listing the causes: *"a bad throw by the QB, either under thrown and
# easier for the covering defender to catch, or overthrown where a player like the safety can
# catch it"*). The lead was scaled by a `pull` capped at 1.0, so the ball always landed BETWEEN
# where the receiver was and where he was going -- 82% of the way at accuracy 60, 91% at 80,
# 100% at 100. Every miss in the league was short. The overthrown ball the safety comes down
# with was not rare; it was unreachable.
#
# ⚠️ THE SHORT BIAS IS KEPT, BECAUSE IT IS A REAL CLAIM AND IT IS DELIBERATE. `ANTICIPATION_FLOOR`
# exists because a poor passer's characteristic error is throwing to where the man IS rather
# than where he will be, and symmetrising the miss would delete that. So the floor stays the
# CENTRE of the error and this is the SPREAD around it: a bad passer is both habitually short
# AND erratic, and the erratic half is what occasionally sails one past the lead point.
#
# ⚠️ IT SCALES WITH THE LEAD, WHICH IS WHY IT BELONGS HERE AND NOT IN YARDS. The same 0.15 of
# pull is inches on a screen and several yards on a go route -- so overthrows happen downfield,
# where they actually happen, without a depth term of their own.
#
# ⚠️ THE SPREAD MUST SHRINK FASTER THAN THE BIAS DOES, OR ACCURACY BUYS NOTHING IN FREQUENCY.
# With a linear spread the overthrow rate came out FLAT at ~11% from accuracy 60 to 90, and the
# arithmetic says why: the threshold in sigmas is `(1-FLOOR)(1-a) / (SPREAD(1-a))` and the
# `(1-a)` cancels, so how OFTEN he sails one is independent of how accurate he is -- only how
# far past changes. An elite passer overthrowing as often as a poor one is not a passing model.
# At `**1.4` the frequency falls 11.4% -> 9.2% -> 5.6% -> 1.9% -> 0% across 60/70/80/90/100,
# which is a real gradient, and a perfect passer still never misses.
ANTICIPATION_SPREAD_EXP = 1.4
ANTICIPATION_SPREAD = 0.15       # sd of the lead error for a passer with NO anticipation
ANTICIPATION_PULL_MIN = 0.50     # ...and the bounds, so a miss stays a throw
ANTICIPATION_PULL_MAX = 1.35

DEFAULT_THROW_BAR = 46.572
# ⚠️ THE QUARTERBACK WORKS A PROGRESSION, HE DOES NOT SURVEY THE FIELD. Reading every
# receiver and throwing to the most open one is the maximum of N draws, and the maximum of
# three is open almost always -- which is why the model threw long or deep on 29.8% of
# attempts against the production engine's 10.5%, on a playbook whose route slots are
# 39.7% long-or-deep. A downfield route is the one most likely to come open, so scanning
# selects for depth. Measured, that alone carried the air on completions to 10.6 yards
# against a real ~6.5, and it is why `PASS_DEPTH_MEANS` -- calibrated against production's
# own tier mix -- does not transfer: the constants are a fit to a distribution this model
# does not reproduce.
#
# ⚠️ AND THE ENGINE ALREADY AUTHORS THE READ ORDER. `PASS_PROGRESSIONS` names it per
# concept and reaches this model as `concept['order']`; the model was consuming only its
# LENGTH, as `patience`. Two parts of the build describing the same fact, one of them
# discarding it.
PROGRESSION_READ = True
SQUEEZE_FROM_YARDS = 20.0      # where the field starts to compress coverage
SQUEEZE_AT_GOAL = 0.62         # separation left at the goal line, against midfield
# ⚠️ RE-CENTRED FOR THE NEW CONTACT RATE, and it has to be. Once blocked defenders can
# tackle at all and traffic slows the carrier, a carry meets far more contact than it used
# to, so the same per-contact break chance produces a much lower mean: ypc fell 4.37 -> 2.66
# on changes that were each individually more correct. Moving 0.42 -> 0.68 restores it to
# 4.24 against a real 4.26 AND keeps what the structural work bought.
# ⚠️ AND HE DOES NOT COMPARE THE OPTIONS. A progression is a sequence of yes/no questions
# -- "is my guy there?", and if not, the next one -- not a ranking. Rating the men he has
# already reached and taking the best of them is the survey again, wearing an order: it
# reintroduces exactly the max-of-N selection the progression exists to remove, just one
# beat later. Measured, the primary read gets the ball 65.9% of the time either way, so
# the difference lives entirely in what he does AFTER coming off it.
SEQUENTIAL_READ = True
# Openness below which a window counts as contested, matching the engine's own
# `CONTESTED_OPENNESS_THRESHOLD` so the two stat tables mean the same thing.
CONTESTED_OPENNESS = 40.0


# ⚠️ HOW LONG SPINNING OUT OF A RUSHER TAKES, in rounds. About four tenths of a second, which
# is the real cost of an escape and the reason he is not also throwing during it.
ESCAPE_ROUNDS = 0.315


# ⚠️ `rollInitiative` IS DELETED. It rolled `instinct` and `focus` into an order for rushers,
# receivers and the quarterback -- and by the time the field owned movement and the rush
# resolved as a unit, two of those three kinds had no branch left to run. It was ordering one
# actor against nobody. Actions carry durations now (`ESCAPE_ROUNDS`, `PlayState.busy`), so
# overlapping actions are arbitrated by the clock they already share.
#
# ⚠️ `INITIATIVE_SPREAD` IS KEPT AND IS NOW UNUSED. It is the only record of what the rolled
# order's variance was, and a future "who reacts first" question should start from it rather
# than reinventing a number.


class PlayState:
    """Everything one snap needs to know, mutable across rounds."""

    def busy(self, rnd) -> bool:
        """Is an action still running. ⚠️ This replaced `reactionSpent`, and the difference is
        that a duration is a fact about the clock rather than a bookkeeping rule -- it does not
        need resetting each round, it composes with any timestep, and it says WHY he cannot
        throw instead of merely that he may not."""
        return rnd < self.busyUntil

    def __init__(self, offense, defense, concept, dropbackDepth, rng,
                 yardsToEndzone=None):
        self.rng = rng
        self.concept = concept
        self.depth = dropbackDepth
        self.round = 0
        self.ballOut = None
        self.outcome = None
        self.target = None
        self.openness = None
        self.sackedBy = None
        # 'man' | 'zone' | 'match'. Match starts as zone and converts, so it is resolved
        # as zone until the receiver enters an area and then as man -- which is exactly
        # what `Zone.contains` answers.
        self.coverageCall = str(defense.get('coverageType', 'man') or 'man').lower()
        self.zoneCall = self.coverageCall in ('zone', 'match')
        self.carrierMoves = []
        self.pressured = False
        # ⚠️ PRESSURE IS A STATE OF THIS INSTANT, THE STAT IS A PROPERTY OF THE PLAY.
        # `pressured` latches -- a dropback where a rusher got home once is a pressured
        # dropback forever, which is the correct STAT definition and the wrong input to a
        # DECISION. Left as one field it meant a single disrupting beat forced every
        # subsequent throw for the rest of the play, so the quarterback could never work
        # back to a clean read after stepping up. Measured, 15.9% of all throws were forced
        # by pressure at a mean openness of 18.2, completing 39.4% against real football's
        # ~46% under pressure -- and the same latch is why sacks read low, because a play
        # that would have ended on the ground ends in a bad throw instead.
        self.pressuredNow = False      # what he FEELS, not what is true
        self.forced = False
        self.yac = None
        self.sepAtCatch = None
        self.airYards = None
        self.tackleTicks = None
        self.flight = None
        self.ballFlight = None
        self.throwQuality = None         # 0-100 at RELEASE, not by outcome
        self.overthrown = False          # did the lead error sail PAST the lead point
        self.contested = None            # was the window contested at release
        self.tackledBy = None            # slot of the primary tackler
        self.interceptedBy = None        # slot of the defender who picked it off
        self.pursuitSlots = []
        self.pressures = 0
        self.busyUntil = 0.0            # round at which his current action completes

        self.receivers = []
        for slot, spec in concept.get('receivers', {}).items():
            r = dict(spec)
            r['slot'] = slot
            r['jamRoundsLost'] = 0
            r['cushionPenalty'] = 0.0
            r['jamResolved'] = False
            self.receivers.append(r)

        self.rushers = [_rush.Rusher(d['name'], d['rating'], d.get('speed', 80.0),
                                     blocker=d.get('blocker'))
                        for d in defense.get('rushers', [])]
        for r in self.rushers:
            r.start(dropbackDepth)
        self.qb = offense['qb']
        self.defenders = defense.get('coverage', {})      # slot -> defender dict

        # ⚠️ THE FIELD IS THE FIXTURE'S REPLACEMENT, NOT A SECOND SOURCE OF TRUTH. Pursuit
        # and blocking used to invent positions from `rng.gauss` because no field existed,
        # which meant every downstream number was partly a property of the fixture. This
        # aligns the same five defenders `field_state` already knows about, so the chase
        # reads geometry instead of a distribution.
        self.los = (_fs.GOAL_LINE - float(yardsToEndzone)) \
            if yardsToEndzone is not None else PLAY_LOS
        # ⚠️ `self.defenders` IS KEYED BY THE RECEIVER HE COVERS, NOT BY HIM. `defense['coverage']`
        # is a {receiverSlot: defenderDict} map, so handing it straight to `align` passed
        # `defAttrs`/`defenseSpeeds`/`techniques` under the keys 'wr1','wr2','te' while the
        # field's defenders are 'cb1','cb2','s','de','lb','dl1'..'dl5' -- **zero overlap**.
        # Measured: not one defender on the pass path has ever carried a real attribute, a
        # real speed, or a real technique; every one of them played at the default 80.
        #
        # ⚠️ THE COMMENT BELOW CLAIMED THIS WAS ALREADY FIXED. "THE FIELD NEVER KNEW PRESS FROM
        # OFF ... a decision the scheme makes, with nobody listening" -- and the fix passed
        # `techniques=` under the wrong key, so nobody was still listening. A parameter being
        # threaded is not the same as a value arriving.
        #
        # ⚠️ IT IS ALSO WHY THE CORNER'S WANT MEASURED FLAT. Forcing every corner's creativity
        # and discipline across three arms produced byte-identical passing -- completion,
        # interceptions, sacks, YAC and separation all to the decimal -- because the forced
        # values went into a dict nothing read.
        byDefender = {_COVER_BY_RECEIVER[slot]: d for slot, d in self.defenders.items()
                      if slot in _COVER_BY_RECEIVER}
        self.field = _fs.FieldState(lineOfScrimmage=self.los, rng=rng).align(
            offenseSpeeds={r['slot']: r.get('speed', 84.0) for r in self.receivers},
            defenseSpeeds={slot: d.get('speed', 84.0)
                           for slot, d in byDefender.items()},
            attrs={r['slot']: r for r in self.receivers},
            # ⚠️ THE FIELD NEVER KNEW PRESS FROM OFF. `CORNER_DEPTH_BY_TECHNIQUE` and the
            # `techniques` parameter were built and never passed from the live path, so the
            # technique reached `coverage.py`'s separation model and nothing else -- a corner
            # aligned identically whatever the defense called. Same fault as `passRush` and
            # `coverage` before it: a decision the scheme makes, with nobody listening.
            techniques={slot: d.get('technique') for slot, d in byDefender.items()
                        if d.get('technique')},
            defAttrs=dict(byDefender))
        # ⚠️ THE RUSH'S OWN RATINGS HAVE TO REACH THE FIELD, or the front the caller
        # described is not the front that plays. The field aligned its line at a default
        # 80 whatever `defense['rushers']` said, so a great pass rush and a poor one
        # produced the identical pocket — measured, sacks fell to 0.0% of dropbacks
        # because a generic front never beat a generic line before the ball came out.
        rushRatings = [d.get('rating', 80.0) for d in defense.get('rushers', [])]
        # ⚠️ A FIFTH RUSHER HAS TO COME FROM SOMEWHERE. Mapping extra rushers onto the
        # front's spare slots only overwrote a rating — the defender was still in coverage,
        # so a blitz changed nothing on the field and measured no more dangerous than a
        # four-man rush (9.2% sacks against 9.6%). Anyone past the four down linemen is
        # pulled OUT of coverage, which is what a blitz costs and why it is a gamble.
        frontSlots = list(_fs.DEFENSE_LINE)
        self.blitzers = []
        for extra in ('lb', 'de'):
            if len(frontSlots) >= len(rushRatings):
                break
            frontSlots.append(extra)
            self.blitzers.append(extra)
        rushSpecs = defense.get('rushers', [])
        for i, slot in enumerate(frontSlots):
            a = self.field.get(slot)
            if a is None or i >= len(rushRatings):
                continue
            # ⚠️ `blocking` IS THE ONE THE CONTACT READS, AND THE RUSH NEVER WROTE IT. This
            # is the identical fault the protection block below records fixing on the OTHER
            # side of the ball -- *"writing only power and agility is how protection stopped
            # mattering the FIRST time"* -- and only the offense was ever repaired. Measured
            # over 5,400 pass-rush contacts on real rosters, the rusher's hand-fighting term
            # came back **80.000 with a standard deviation of 0.000**: every pass rusher in
            # the league fought hands at exactly neutral while his blocker varied (sd 1.55),
            # so `an`, the pair's acceleration, averaged **-0.174** and the pocket EXPANDED.
            # That is why sack rate did not move with the rush (0.75% / 1.11% / 0.67% across
            # rating terciles) and why it sat at 0.7% against a real 7.0%.
            #
            # ⚠️ IT IS THE SAME PHYSICAL QUESTION FROM THE OTHER SIDE, which is why it reads
            # the same term rather than getting one of its own: hands inside and hips under
            # decide how much of a man's legs land in the man opposite, whoever he is. The
            # attribute was already being passed in and was being spent on `power`/`speed`
            # alone. `passRush` is named in this file's own list of silently-inert attributes
            # three times; this is it.
            a.power = a.speed = a.blocking = float(rushRatings[i])
            # `blocker: None` is the caller saying the protection has not accounted for
            # him. The field honours it, the same way it reads protection from `blocker`.
            spec = rushSpecs[i] if i < len(rushSpecs) else {}
            a.unblocked = ('blocker' in spec and spec.get('blocker') is None)

        # ⚠️ AND PROTECTION HAS TO REACH IT TOO, FROM WHERE CALLERS ALREADY PUT IT.
        # `rush.py` carried it per-rusher as `blocker=`, which is the shape every existing
        # caller and test uses; the field reads a line rating instead. Ignoring that field
        # made protection stop mattering entirely — three suites caught it, all asserting
        # that a better line produces fewer sacks and finding it produced exactly the same
        # number. `offense['protection']` is the direct way to say it; the per-rusher
        # `blocker` values are averaged when it is absent, so nothing had to be rewritten.
        prot = offense.get('protection')
        if prot is None:
            given = [d['blocker'] for d in defense.get('rushers', [])
                     if d.get('blocker') is not None]
            prot = sum(given) / len(given) if given else None
        if prot is not None:
            for slot in _fs.OFFENSE_LINE:
                a = self.field.get(slot)
                if a is not None:
                    # ⚠️ `blocking` IS THE ONE THE CONTEST READS, and writing only power and
                    # agility is how protection stopped mattering the FIRST time (see the
                    # note above). When the block contest moved onto a real `blocking`
                    # attribute this line silently stopped reaching it and two suites caught
                    # it again -- the same failure, the same shape, one attribute later.
                    # All three are written because callers mean "this is how good the line
                    # is", and power still does pocket work of its own.
                    a.blocking = a.power = a.agility = float(prot)

        # ⚠️ WITHOUT AN ASSIGNMENT A DEFENDER STANDS STILL. `_defaultTarget` returns None
        # for an unassigned actor, so aligning the field and never assigning anyone leaves
        # all five frozen at their snap spots — which is what a first wiring of this did:
        # a catch 18 yards downfield was chased by men standing 6 yards deep, and an open
        # receiver gained LESS than a covered one because the help was accidentally in
        # front of him. Aligning a field is not the same as running a play on it.
        # Everyone gets a job: receivers run their routes, the rest of the offense blocks,
        # the front rushes, the named defenders cover their man and the safety plays deep.
        # ⚠️ THE FRONT THE CALLER DESCRIBED IS THE FRONT THAT PLAYS. `assignObjectives` used to
        # leave `rush` unset, which falls back to `RUSHERS` -- every down lineman plus the end
        # and the linebacker -- so `defense['rushers']` said FOUR and SIX men rushed, two of
        # them carrying no rating because the caller only had four to hand out. Measured on the
        # unit fixture: 6.00 rushers on every snap. The men who get the ratings are exactly the
        # men who rush.
        rushSlots = tuple(frontSlots[:len(rushRatings)]) if rushRatings else None
        self.field.assignObjectives(
            rush=rushSlots,
            routes={r['slot']: r.get('route', '') for r in self.receivers},
            coverage=self._coverageJobs() if self.zoneCall else
                     {_COVER_BY_RECEIVER[r['slot']]: r['slot']
                      for r in self.receivers
                      if r['slot'] in _COVER_BY_RECEIVER
                      and _COVER_BY_RECEIVER[r['slot']] not in self.blitzers
                      and self.field.get(_COVER_BY_RECEIVER[r['slot']]) is not None},
            dropDepth=dropbackDepth)


    def _coverageJobs(self):
        """Zone landmarks for whoever is not rushing.

        ⚠️ HE PLAYS THE SPOT, NOT THE MAN, so the map is keyed by DEFENDER and its values
        are places. `assignObjectives` has accepted this shape since it was written and
        nothing had ever handed it one.
        """
        jobs = {}
        for slot, (x, y) in ZONE_SPOTS.items():
            if slot in self.blitzers or self.field.get(slot) is None:
                continue
            jobs[slot] = _fs.Zone(x=self.field.los + x, y=y,
                                  radius=ZONE_RADIUS, label=slot)
        return jobs


def _fieldSqueeze(state):
    """How much the shrinking field tightens coverage.

    ⚠️ THE RED ZONE IS NOT MIDFIELD WITH A CLOSER GOAL LINE. A defense inside the twenty
    does not have to respect a route it has no room to run, so it squeezes -- which is the
    whole reason red-zone completion rates fall while everything else improves. The model
    had no such term: `manSeparation` is a ladder that never hears where the ball is, so
    coverage at the opponent's eight was identical to coverage at your own thirty, and every
    long red-zone completion truncated at the goal line into a touchdown.

    ⚠️ MEASURED, THAT IS THE ENTIRE SCORING EXCESS AND THE ONLY BOX-SCORE LINE OUT OF PLACE.
    Against the legacy resolver on the same league the initiative model is closer to real
    football on attempts, completions, plays, first downs, third-down attempts,
    interceptions and turnovers -- and passing touchdowns read 2.56 a team-game against
    legacy's 0.82 and a real 1.60. Yards per point 16.1 against 19.2.

    ⚠️ AND IT IS NOT A REPAIR FOR THE GOAL-LINE TRUNCATION, which is correct: a gain that
    reaches the end zone IS a touchdown. What was wrong is how often a receiver was that
    open that close in.
    """
    space = _fs.GOAL_LINE - state.los
    if space >= SQUEEZE_FROM_YARDS:
        return 1.0
    t = max(0.0, space) / SQUEEZE_FROM_YARDS
    return SQUEEZE_AT_GOAL + (1.0 - SQUEEZE_AT_GOAL) * t


def _zoneClaims(state):
    """Pair every zone defender with at most ONE receiver, for this beat.

    ⚠️ A DEFENDER COVERS ONE MAN AT A TIME, and asking each receiver for his nearest zone
    independently does not say that -- it lets a single well-placed defender cover all four
    receivers at once, which is four defenders doing sixteen defenders' work. Measured, zone
    completed about 33% and the league fell to 54.5% on 3.5 interceptions a game, and moving
    the zone landmarks around did not shift it a point because placement was never the
    problem. This is the same global-pairing lesson the offensive line already paid for:
    greedy per-actor choice leaves somebody unblocked, or in this case covers somebody
    twice.

    ⚠️ THE RECEIVER NOBODY CLAIMED IS OPEN, and that is what a zone hole IS. Four underneath
    defenders cannot account for four receivers and the whole field; the man in the soft
    spot is the one the coverage gave up on.
    """
    tick = state.field.tick
    if getattr(state, '_zoneTick', None) == tick:
        return state._zoneClaimCache
    pairs = []
    for slot, a in state.field.actors.items():
        job = getattr(a, 'assignment', None)
        if not isinstance(job, _fs.Zone):
            continue
        for r in state.receivers:
            pos = state.field.get(r['slot'])
            if pos is None:
                continue
            pairs.append((_cov.zoneSeparation((pos.x, pos.y), job.landmark, job.radius),
                          slot, r['slot']))
    pairs.sort(key=lambda t: t[0])
    claims, takenD, takenR = {}, set(), set()
    for sep, d, rslot in pairs:
        if d in takenD or rslot in takenR:
            continue
        claims[rslot] = (sep, d)
        takenD.add(d)
        takenR.add(rslot)
    state._zoneTick = tick
    state._zoneClaimCache = claims
    return claims


def _zoneOpenness(state, receiver):
    """How open a receiver is against an area, measured on the field.

    ⚠️ THE RECEIVER'S QUICKNESS BUYS HIM NOTHING HERE. Man separation is a contest he can
    win; a zone is a place, so what decides it is WHERE HE IS -- which is why this cannot be
    expressed as a technique on the man ladder, and why standing in for zone with `OFF`
    coverage ran completions to 71%.
    """
    if state.field.get(receiver['slot']) is None:
        return None
    claim = _zoneClaims(state).get(receiver['slot'])
    if claim is None:
        return 90.0                                       # nobody in the league has him
    sep, _who = claim
    # ⚠️ MATCH CONVERTS. Once he is INSIDE the area the defender plays him as a man, which
    # is the one thing separating match from spot-drop zone -- so a receiver who settles in
    # a zone stops being open just because he ran there.
    if state.coverageCall == 'match' and sep <= 0.0:
        return None                                       # fall through to the man ladder
    d = state.defenders.get(receiver['slot'], {})
    air = _routes.tierYards(_routes.routeSpec(receiver['route'])['tier'])
    sep = _cov.separationAtCatch(sep, air, defenderClosing=d.get('closing', 1.0))
    return _cov.opennessFrom(sep * _fieldSqueeze(state))


def _resolveCoverage(state, receiver, checkpoint):
    """Where this receiver is and how open, from geometry alone."""
    d = state.defenders.get(receiver['slot'])
    if d is None:
        # ⚠️ THE FIELD KNOWS WHO IS COVERING HIM, AND IT OUTRANKS A MISSING ENTRY. A
        # receiver absent from `defense['coverage']` used to read as wide open at 90 —
        # which is right when nobody is on him and catastrophic when somebody is. Measured
        # on a checkdown: the field had the linebacker in man on the back while the
        # coverage model called him uncovered, so he caught it 7.5 yards clear and that one
        # route averaged 29.8 yards after the catch against 2.0 for the identical route run
        # by a tight end. Two models disagreeing about the same assignment, for the third
        # time in this build.
        covering = _COVER_BY_RECEIVER.get(receiver['slot'])
        actor = state.field.get(covering) if covering else None
        if actor is None or actor.assignment != receiver['slot']:
            return 90.0                                   # genuinely uncovered
        # ⚠️ A FLOOR, NOT A SUBSTITUTE. Callers should pass real coverage attributes; this
        # only stops a missing entry reading as nobody there. Deliberately league-average,
        # so a caller who forgets gets an ordinary defender rather than a good or bad one.
        d = {'coverage': 78.0, 'physicality': 78.0, 'speed': actor.speed,
             'instinct': 78.0, 'technique': _cov.PRESS, 'readChance': 0.35, 'closing': 1.0}
        state.defenders[receiver['slot']] = d
    if state.zoneCall:
        o = _zoneOpenness(state, receiver)
        if o is not None:
            return o
    # ⚠️ THE JAM IS RESOLVED ONCE, ON THE FIRST ROUND, and it is the receiver's release —
    # not something re-rolled every beat.
    if not receiver['jamResolved']:
        lost, pen = _cov.resolveJam(d.get('physicality', 78), receiver.get('physicality', 78),
                                    d.get('technique', _cov.PRESS), state.rng)
        receiver['jamRoundsLost'] = lost
        receiver['cushionPenalty'] = pen
        receiver['jamResolved'] = True
    sep = _cov.manSeparation(
        receiver['route'], checkpoint + receiver['jamRoundsLost'],
        receiver.get('quickness', 80), d.get('coverage', 80),
        technique=d.get('technique', _cov.PRESS),
        jamRoundsLost=receiver['jamRoundsLost'],
        cushionPenalty=receiver['cushionPenalty'],
        readsTheBreak=state.rng.random() < d.get('readChance', 0.35))
    air = _routes.tierYards(_routes.routeSpec(receiver['route'])['tier'])
    sep = _cov.separationAtCatch(sep, air, defenderClosing=d.get('closing', 1.0))
    return _cov.opennessFrom(sep * _fieldSqueeze(state))



# ⚠️ THE RUN'S OWN CONTACT MODEL LIVED HERE AND IS GONE. `_runContact`, `_closestApproach`,
# `_carrierAttrs` and `_defenderMeta` were the line phase's half of a play that finished
# somewhere else, and with `field_state.contestCarrier` owning the carry from the snap there
# is one contest again instead of two. Keeping them would leave the file with two answers to
# "did somebody bring him down", of which only the invisible one was load-bearing -- which is
# the failure `shouldClockRun` and the sideline goal already cost this project once.
#
# ⚠️ `RUN_BREAK_AT_EVEN` AND ITS BAND WENT WITH THEM, and they are not simply retired
# constants: 0.68 was a break chance re-centred to compensate for an unblocked linebacker
# meeting the back on 60% of carries. It made the LINE lenient enough to hide him. The
# linebacker is now accounted for where he stands -- see `field_state.assignLeadBlocks` and
# the line-of-scrimmage rule in `PursueBall` -- so a number papering over him has nothing to
# paper over. Do not reintroduce it to move the mean; it moves the mean by moving that spike.


def resolveRun(offense: Dict, defense: Dict, gap: str = 'B-right', rng=None,
               concept: str = 'inside',
               yardsToEndzone: Optional[float] = None, observer=None,
               maxTicks: int = 40, recorder=None) -> Dict:
    """Run one carry, from the snap to the whistle, on one field.

    ⚠️ THERE IS NO LONGER A HANDOFF, and removing it is the point. A carry used to resolve
    the LINE here and then pass the carrier to `field.resolveCarrier` to finish, which put a
    single play through two movement models: in the second one a defender is a `(pos, speed)`
    tuple and the carrier is a coordinate pair, so a defender's ability to bring a man down
    was his FORTY TIME and every carrier in the league broke tackles at exactly 80. Here an
    actor IS a player, and neither of those is expressible.

    ⚠️ AND THE SEAM WAS A SAMPLE POINT, not merely an inelegance. The boundary sat at three
    yards past the line, which is one of the two depths the run's bimodal distribution was
    made of: a carry was decided by whether contact landed before or after the handover, and
    the viewer showed a turn at the boundary in which the back was passed across at the
    position he already occupied and gained nothing.

    ⚠️ THE LINE IS NOT A YARDAGE DRAW AND NEITHER IS THE OPEN FIELD. Both are the same
    contest: everyone moves, and every defender who can reach the ball this tick gets a shot
    at it. What used to be a phase is now just where on the field the tick happened.
    """
    rng = rng or _random.Random()
    los = (_fs.GOAL_LINE - float(yardsToEndzone)) if yardsToEndzone is not None else PLAY_LOS
    # ⚠️ THE DEFENCE'S ATTRIBUTES WERE NEVER REACHING THE FIELD. `align` takes `defAttrs` and
    # this call never passed it, so every defender in every carry ran at the default 80 --
    # tackling, power, discipline and instinct alike. The harness has been building those
    # attributes for ten defenders and throwing them away at the door, which means no defensive
    # rating has decided anything in the run game, and any measurement of one came back inert
    # BY CONSTRUCTION. Found while checking whether `instinct` did any work: sharp and dull
    # defences measured identical to two decimals because they were the same players.
    field = _fs.FieldState(lineOfScrimmage=los, rng=rng).align(
        offenseSpeeds=offense.get('speeds'), defenseSpeeds=defense.get('speeds'),
        attrs=offense.get('attrs'), defAttrs=defense.get('attrs'))
    field.assignRunObjectives(gap=gap, carrier='rb', concept=concept)

    rb = field.get('rb')
    if rb is None:
        return {'outcome': 'run', 'yards': 0.0, 'gap': gap, 'tackledBy': None}

    out = carryUntilDown(field, 'rb', rng, maxTicks=maxTicks,
                         recorder=recorder, observer=observer, gap=gap)
    out['outcome'] = 'run'
    out['concept'] = concept
    return out


def carryUntilDown(field, carrier, rng, maxTicks=40, recorder=None, observer=None,
                   gap=None, startX=None, startEvent='snap'):
    """Run the ball until somebody brings him down. THE only carrier loop.

    ⚠️ THERE WERE TWO, AND THE SECOND ONE DECIDED EVERY YARD AFTER A CATCH (owner, 2026-09-06:
    *"I don't understand why there's a 'run' model. the receiver should use the same 'run the
    ball' action that the runner does"*). A carry and a catch produce the same situation -- one
    man holding the ball with eleven trying to bring him down -- and a completion left this
    field entirely for `field.resolveCarrier`, a positions-and-speeds model with no objectives,
    no engagements and no named defenders. Measured, that seam held yards after the catch at
    2.2 against a real 4.7, and no tuning on either side of it could move the number.

    ⚠️ AND IT TOOK A SYNTHETIC FIELD TO FEED IT. `_inStrideSpeed`, `_pursuitFrom` and
    `_blockersFrom` existed only to rebuild, out of scalars, a field that was sitting right
    there. Deleting the second model deletes them too.
    """
    los = field.los if startX is None else startX
    rb = field.get(carrier)
    if rb is None:
        return {'outcome': 'carry', 'yards': 0.0, 'gap': gap, 'afterContact': 0.0,
                'moves': [], 'atLine': 0.0, 'ticks': field.tick, 'tackledBy': None}

    movesMade = []
    tackledBy = None
    atLine = None
    # ⚠️ THE RECORDER RIDES `onStep`, NOT `observer`. The observer fires once a ROUND (0.75s),
    # far too coarse to animate, and it is the sampling rate that produced a wrong run
    # diagnosis; `onStep` fires per SLICE, the rate the physics actually runs at. Record what
    # was computed, at the rate it was computed.
    if recorder is not None:
        recorder.bind(field)
        recorder.capture(field)
        recorder.mark(startEvent, carrier)
    for _ in range(maxTicks):
        # ⚠️ EVERY ACTOR'S PREVIOUS POSITION, NOT JUST THE DEFENSE'S. `contestCarrier`
        # resolves contact INSIDE the tick -- a tick is 0.75s and the back covers four to
        # six yards in it, so testing proximity at a boundary asks whether two men happened
        # to stop next to each other -- and that needs both ends of the carrier's segment
        # as well as each defender's.
        # ⚠️ THE CONTEST RESOLVES EVERY TIME ANYBODY MOVES, not once a round. A tick is 0.75s
        # and a back covers six yards in it, so at one sample a round he crossed the
        # linebacker AND the corner between looks -- two of the three levels of the defense
        # were never a moment they could contest. `onStep` puts the contest on the same clock
        # as the movement, whatever `MOVEMENT_SUBSTEPS` is set to.
        got = {}
        attempted = set()

        def _contest(before, slice_, _g=got, _a=attempted, _r=recorder):
            if _g:
                if _r is not None:
                    _r.capture(field)
                    _r.intents(field)
                return                       # the play is already over; later slices are moot
            who_, move_, _when_ = _fs.contestCarrier(field, rng, before, carrierSlot=carrier, attempted=_a)
            # ⚠️ CAPTURE AFTER THE CONTEST, NOT BEFORE IT. `contestCarrier` rolls the carrier
            # BACK to the fraction of the slice where contact happened, and does it after the
            # frame would already have been recorded -- so the frame marked "tackle" drew him
            # at his full end-of-slice position with the tackler wherever he finished, and the
            # NEXT frame snapped him backwards while the tackler carried on. Reported from the
            # viewer as the tackler being on him, then the tackle landing a few ticks later
            # with nobody near. It also drops a broken tackle's `BREAK_YARDS_BOUGHT` and the
            # runner's move, which are real changes to the field the frame was missing.
            if _r is not None:
                _r.capture(field)
                _r.intents(field)
            if move_ is not None:
                movesMade.append(move_)
                if _r is not None:
                    _r.mark('move', carrier, move=move_)
            if who_ is not None:
                _g['by'] = who_
                if _r is not None:
                    _r.mark('tackle', who_, on=carrier)

        # ⚠️ HE RUNS AT WHAT THE LANE ALLOWS. `advance` takes a per-slot movement share;
        # without it the carrier covers his full stride through a crowd, which is what made
        # every carry land on the same handful of depths.
        # ⚠️ THE CARRIER USES THE SAME DRAG AS EVERYONE ELSE NOW. Passing his own
        # `trafficFraction` here OVERRODE it -- so the one player the old lane model covered was
        # the one player excluded from the general one, and the two were measuring different
        # things about the same crowd. `fractions` remains an override for a caller that really
        # does want to pin a single player; nothing in the live path does.
        field.advance(onStep=_contest)
        if observer is not None:
            observer(field, 'tick')
        # The depth he reached under his own steam, banked the moment he clears the front so
        # the box score can still separate the line from what came after it.
        if atLine is None and rb.x - los >= _fs.RUN_THROUGH_YARDS:
            atLine = rb.x - los
        if got:
            tackledBy = got['by']
            break
        # ⚠️ THERE WAS NO SIDELINE. `field_state.inBounds` was DEFINED AND CALLED BY NOBODY,
        # so a run could only ever end two ways -- tackled, or a touchdown -- and that is the
        # whole reason the 15-25 yard band measured 0.0% in every experiment (owner, 2026-09-06:
        # *"in real football, most runs in the 15-25 band seem to be where the runner bounces
        # out to the sideline and gets pushed out of bounds"*). A carrier who beat the front
        # had no third way for the play to stop, so every escape ran to the end zone.
        if not _fs.inBounds(rb.pos):
            rb.x, rb.y = _fs.clampToField(rb.pos)
            if recorder is not None:
                recorder.mark('outOfBounds', carrier)
            break
        if rb.x >= _fs.GOAL_LINE:
            break

    yards = rb.x - los
    if atLine is None:
        atLine = yards
    if recorder is not None:
        recorder.capture(field)
        recorder.mark('whistle', carrier, yards=round(float(yards), 1))
    return {'outcome': 'carry', 'yards': float(yards), 'gap': gap,
            'afterContact': float(yards - atLine), 'moves': movesMade,
            'atLine': float(atLine), 'ticks': field.tick, 'tackledBy': tackledBy}


def resolve(offense: Dict, defense: Dict, concept: Dict, dropbackDepth: float,
            rng=None, maxRounds: int = 40, observer=None,
            yardsToEndzone: Optional[float] = None) -> Dict:
    """Run one dropback until the play ends.

    ⚠️ ROUNDS ARE UNBOUNDED AND END WHEN THE PLAY DOES (owner) — `maxRounds` is a runaway
    GUARD far above any real play, not a design cap. The free-agency draft's 100-round valve
    is the precedent: it exists to stop a spin, not to limit the draft.

    `observer(state, label)` is called once per round and once at the end, for anything that
    wants to watch rather than take part — the play viewer, a trace. It must never change
    the play: it is handed the live state because copying one every round is wasteful, and
    the contract is read-only.
    """
    rng = rng or _random
    st = PlayState(offense, defense, concept, dropbackDepth, rng,
                   yardsToEndzone=yardsToEndzone)
    st._observer = observer
    if observer is not None:
        observer(st, 'snap')
    # ⚠️ INITIATIVE IS GONE, AND IT WAS ALREADY DOING NOTHING. The order held three kinds of
    # entry: `rusher`, which `continue`d because the field resolves the whole front at once;
    # `receiver`, which had no branch at all; and `qb`. So a table that existed to arbitrate
    # who acts first was ordering exactly ONE actor against nobody.
    #
    # ⚠️ AND A CLOCK ANSWERS IT BETTER ANYWAY. Initiative exists in tabletop games because
    # there is no clock; there is one here. Two actions that overlap in time both happen and
    # the earlier one resolves earlier -- position and a timestamp answer every question an
    # ordering table was invented for, and answer it more honestly.
    dropRounds = _rush.dropRounds(dropbackDepth)
    for rnd in range(1, maxRounds + 1):
        st.round = rnd

        # ── movement resolves for everyone, simultaneously, before any action ──
        # ⚠️ The field advances HERE, with movement, not on anyone's turn. That is the turn
        # economy's own rule and `FieldState.advance` states it: movement is free and
        # simultaneous, only actions interleave. Ticking it inside the action loop would
        # let whoever acts first also move first.
        st.field.advance(targets={r['slot']: t for r in st.receivers
                                  for t in [_routeTarget(st.field, r, rnd)] if t})
        if observer is not None:
            observer(st, f'round {rnd}')
        readCheckpoint = max(1, rnd - dropRounds)

        # ⚠️ THE RUSH IS RESOLVED ONCE PER ROUND, FOR THE WHOLE FRONT, because the field
        # already moved everyone simultaneously. Walking it per-rusher inside the
        # initiative order was `rush.py`'s shape — each man rolled his own arrival — and
        # that is what compounded four independent arrivals into a sack rate several times
        # reality.
        if FIELD_RUSH:
            _arrived, _disrupting = _fieldRush(st)
            # ⚠️ HE FEELS IT FOR HIMSELF RATHER THAN BEING TOLD. `_disrupting` is the world --
            # somebody IS within the radius -- and it still decides what happens. Whether the
            # passer has noticed is his own read, scaled by his vision, and the two are allowed
            # to disagree: a passer who does not see it coming is what a blindside sack is.
            _felt = _fs.pocketRead(st.field, st.field.get('qb'), rng)
            st.pressuredNow = _felt is not None and _felt <= _fs.POCKET_PANIC_SECONDS
            # ⚠️ HIS OBJECTIVE HAS TO KNOW HOW LONG HE HAS BEEN LOOKING, or `Passer` can never
            # want 'away' -- it refuses to give up a down before he has had a real look, and
            # `held` is the only thing that says he has.
            _qb = st.field.get('qb')
            _obj = _fs.liveObjective(_qb) if _qb is not None else None
            if _obj is not None and hasattr(_obj, 'held'):
                _obj.held = max(0, rnd - dropRounds) * _field.ROUND_SECONDS
            if _disrupting:
                st.pressured = True
            if _arrived is not None:
                st.pressures += 1
                # ⚠️ THE MAN WHO GOT HOME IS THE MAN WHO GOT HOME. This built a stand-in
                # `Rusher` at a flat 80.0 whatever his rating, and `_survivesPressure` reads
                # `rusher.rating` -- so the one term in the escape roll that prices the RUSH
                # was a constant, and an elite front converted its arrivals at exactly the
                # rate a poor one did. Same fault as `passRush`, `coverage` and `elusiveness`
                # before it: a silent default standing in for an attribute that is right there.
                if not _survivesPressure(st, _rush.Rusher(_arrived, _rusherRating(st, _arrived),
                                                          80.0), rng):
                    st.outcome, st.sackedBy = 'sack', _arrived
                    return _out(st)

        if not FIELD_RUSH:
            got = _rush.resolveRound(st.rushers, rng)
            st.pressuredNow = _rush.disrupting(st.rushers)
            if st.pressuredNow:
                st.pressured = True
            if got is not None:
                st.pressures += 1
                if not _survivesPressure(st, got, rng):
                    st.outcome, st.sackedBy = 'sack', got.name
                    return _out(st)
        # ⚠️ AN ACTION TAKES TIME, AND THAT IS THE ECONOMY. A quarterback who has just spun
        # out of a rusher is not also throwing -- not because a flag says his reaction is
        # spent, but because escaping took him four tenths of a second and they have not
        # elapsed. `reactionSpent` was that rule as bookkeeping; `busy()` is the same rule as a
        # fact about the clock, and it is what the initiative order was standing in for.
        if rnd > dropRounds and not st.busy(rnd):
            # ⚠️ HIS TURN IS HIS READ. The progression is not replaced by initiative, it
            # is what the quarterback DOES on his turn — which is why it folds in rather
            # than competing.
            best, bestOpen, bestSeen = _read(st, concept, readCheckpoint)
            # ⚠️ HE DOES NOT ALWAYS GET TO WAIT FOR AN OPEN MAN, and while he did,
            # EVERY throw was to one by construction — completions came out at 96-99%
            # and interceptions at 0.00% no matter where the bar, the contest range or
            # the pick rate were set, because a covered receiver was simply never
            # thrown to. Lowering the bar cannot fix that: he takes the BEST of two or
            # three reads, and the maximum of three draws is open almost every time.
            # The forced throw is the missing decision, and it is where interceptions
            # come from — a quarterback with a rusher on him lets it go into a window
            # that is not there.
            # ⚠️ THE FORCED THROW SIPHONS OFF SACKS, and that is a real interaction
            # rather than a bug: giving the quarterback a way to get rid of it took
            # sacks 6.94% -> 3.69% at an unchanged arc, because plays that used to end
            # with him on the ground now end with a bad throw. Pressure (33.9%) and
            # completions (67.5%) both stayed right, so the arc was NOT re-shortened to
            # buy the sack rate back -- doing that runs pressure to 57% and prices the
            # whole rush off one number again. What it really needs is a rusher who has
            # ARRIVED to deny the throw, which the escape roll already models one layer
            # down; wiring the two together is the open item.
            forced = (st.pressuredNow or readCheckpoint >= concept.get('patience', 3)) \
                and best is not None
            # ⚠️ UNDER PRESSURE WITH NOBODY OPEN THERE ARE TWO ANSWERS, AND HE PICKS. Forcing it
            # into coverage and giving up on the down are both real quarterbacking, and which
            # one he does was decided here by a rule about the situation rather than by him.
            # `Passer.desire` weighs his poise and his nerve; wanting 'away' is wanting to eat
            # the down rather than throw it to somebody who is covered.
            #
            # ⚠️ AN OPEN MAN STILL GETS THE BALL. The want only arbitrates the pressured case
            # where the read is NOT there -- a quarterback who throws one away with a receiver
            # running free is not decisive, he is broken.
            # ⚠️ THE BAR IS READ AGAINST WHAT HE SEES, AND THE CALLER USED TO TEST THE TRUTH.
            # `_read`'s own docstring says testing the real openness here "would leave the error
            # decorative -- he would still only ever throw to men who genuinely were open, which
            # is the whole defect" -- and that is exactly what this did.
            _bar = concept.get('throwBar') or _windowHeTakes(st)
            if _passerWant(st) == 'away' and bestSeen < _bar:
                st.outcome, st.openness = 'throwaway', bestOpen
                return _out(st)
            if bestSeen >= _bar or forced:
                # ⚠️ THE THROW IS NOT THE END OF THE PLAY. Ball flight is its own ticks,
                # the defence reacts during them, and a catch hands off into pursuit.
                st.target, st.openness = best, bestOpen
                st.forced = bestSeen < _bar
                return _resolveThrow(st, best, bestOpen, rng)
            if readCheckpoint >= concept.get('patience', 3) + 1:
                st.outcome, st.openness = 'throwaway', bestOpen
                return _out(st)
    st.outcome = 'throwaway'
    return _out(st)


def _fieldRush(state):
    """Who has beaten protection this round, and whether the passer is under duress.

    Returns (arrivedSlot | None, disrupting). Reads the field: a rusher is only a threat
    while he is UNENGAGED, which is the whole point of having a line — `rush.py` could not
    express "he is being blocked right now" at all, only a probability that he might be.

    ⚠️ ARRIVING IS STILL NOT A SACK. The quarterback's held reaction runs on top of this
    exactly as before; this replaces where the arrival COMES FROM, not what it means.
    """
    f = getattr(state, 'field', None)
    qb = f.get('qb') if f is not None else None
    if qb is None:
        return None, False
    arrived, disrupting = None, False
    best = None
    qbWas = (qb.x - qb.vx, qb.y - qb.vy)
    # ⚠️ A BLOCKED RUSHER IS NOT A NEUTRALISED ONE (owner, 2026-09-22: *"what is the win
    # condition of pass rushers - pressure. pushing their blocker back, collapsing the pocket,
    # forcing the QB to make a decision"*). This skipped anybody with `engagedWith` set, so the
    # ONLY way to generate pressure was to be unblocked -- which made the sack rate a measure of
    # how many men the assignment rules had left over rather than of anything anybody did.
    #
    # ⚠️ IT IS WHY BOTH BLOCKING MODELS PRODUCED INCOHERENT NUMBERS. Under man-blocking the
    # leftovers came from the `onTheLine` and `unblocked` filters; under the barrier they came
    # from having more rushers than blockers -- so six rushers against five linemen and a back
    # left NOBODY free and sacks read 0.00%, while a rusher who had driven his blocker to within
    # half a yard of the passer counted for nothing. Measured alongside: a rusher gets goalside
    # of his blocker **0.2%** of the time, so "beat your man and come free" is not a win
    # condition this engine can express at all.
    #
    # ⚠️ AND IT NEEDS NO NEW MECHANISM, WHICH IS THE POINT. A block's whole job is to keep the
    # rusher AWAY from the passer; the contact law already drives a losing blocker backwards, so
    # the distance below carries the whole thing. A held rusher sits a blocker's width plus arms
    # off the passer and reads as disruption; a rusher whose man has been driven into the
    # passer's lap crosses `ARRIVAL_YARDS` and gets his shot. The geometry distinguishes them
    # without anybody being flagged.
    for d in f.side(_fs.DEFENSE):
        if not isinstance(d.objective, _fs.RushPasser):
            continue
        # ⚠️ PRESSURE IS ANY RUSHER; A SACK IS A FREE ONE. Dropping the engagement test for BOTH
        # bands was tried and is far too blunt: a blocked rusher is inside `ARRIVAL_YARDS` on
        # 6.1% of his ticks, and over ~24 rusher-ticks a play that is a sack roll on 78% of
        # dropbacks. The distinction is in the owner's own sentence -- collapsing the pocket
        # FORCES A DECISION, it does not itself put the passer on the ground. A man with a
        # blocker still on him is bearing down; he has not got there.
        held = d.engagedWith is not None
        # ⚠️ HE PASSES THE PASSER, HE DOES NOT STOP BESIDE HIM. This read the gap at the tick
        # BOUNDARY, which asks whether a rusher and a quarterback happened to come to rest
        # next to each other -- and a rusher covers six yards in a 0.75s round, so a man who
        # went straight through the passer mid-round was scored as never having got there.
        # Measured, that made the radius a knife edge: sacks ran 5.19% at 1.7 yards, 6.74% at
        # 1.8 and 9.21% at 1.9, a near-doubling across a fifth of a yard, which is sampling
        # noise wearing a constant's name. `closestApproach` is the fix the lead block already
        # uses, and it lets the radius come from the model's own body size instead of being
        # inflated until the boundary happens to catch people.
        # ⚠️ ONE SAMPLING RULE, TWO RADII -- and the radii carry the distinction, which is
        # what makes the third band real. Sampling them differently was tried (a snapshot for
        # proximity, the swept path for contact) on the reasoning that feeling a rusher is a
        # STATE and getting home is an EVENT. It reads well and it does not survive
        # measurement: a rusher is almost never STANDING next to the passer, he is passing
        # through, so the snapshot caught essentially nobody the sweep did not and disruption
        # collapsed onto arrival from the other side -- 13.4% of plays felt pressure against
        # 12.9% where somebody got home, a ratio of 1.04 where the design wants 1.3.
        gap, _ = _fs.closestApproach((d.x - d.vx, d.y - d.vy), d.pos, qbWas, qb.pos)
        # ⚠️ A HELD RUSHER IS PRESSURE WHEN HIS BLOCKER HAS BEEN DRIVEN INTO THE PASSER, not
        # when he is within `DISRUPT_YARDS`. That radius was sized when only FREE rushers
        # counted, and a held rusher reaches it without collapsing anything: measured on real
        # rosters his swept gap sits inside 2.9 on 10% of ticks while his block is holding
        # (median 4.75), so pressure read 53.9% against a free-only 31.1%. The pocket has
        # collapsed when the man protecting it is in the passer's body -- blocker and passer
        # in contact, `2 * BODY_RADIUS` -- which is geometry, not a fitted distance.
        if held:
            blk = f.get(d.engagedWith)
            if blk is not None:
                blkGap, _ = _fs.closestApproach((blk.x - blk.vx, blk.y - blk.vy), blk.pos,
                                                qbWas, qb.pos)
                if blkGap <= POCKET_COLLAPSE_YARDS:
                    disrupting = True
        elif gap <= DISRUPT_YARDS:
            disrupting = True
        if not held and gap <= ARRIVAL_YARDS and (best is None or gap < best):
            arrived, best = d.slot, gap
    return arrived, disrupting


def _rusherRating(state, slot) -> float:
    """How good the man who just arrived is, read off the field rather than assumed.

    ⚠️ `align` writes a rusher's rating into BOTH `power` and `speed` (see the front
    plumbing in `PassPlay`), so either one recovers it; the mean is taken so a future front
    that sets them apart degrades honestly instead of picking a side.
    """
    f = getattr(state, 'field', None)
    a = f.get(slot) if f is not None else None
    if a is None:
        return 80.0
    return (float(getattr(a, 'power', 80.0)) + float(getattr(a, 'speed', 80.0))) / 2.0


def _passerWant(state) -> str:
    """What the quarterback wants to do about the rush: 'hold' | 'escape' | 'away'.

    ⚠️ IT IS HIS OBJECTIVE'S ANSWER, NOT THIS FILE'S. `Passer.desire` reads `pocketRead` --
    vision-scaled, and allowed to be wrong -- and weighs it against his poise, his agility and
    his nerve. Asking him is the point: giving up on a down used to be a value this module
    assigned when nothing else had worked (`st.outcome = 'throwaway'`), so no quarterback could
    decide to eat one and no attribute could make him better or worse at deciding.
    """
    qb = state.field.get('qb') if state.field is not None else None
    if qb is None:
        return 'hold'
    obj = _fs.liveObjective(qb)
    if obj is None or not hasattr(obj, 'desire'):
        return 'hold'
    try:
        return obj.desire(qb, state.field) or 'hold'
    except Exception:
        return 'hold'


def _survivesPressure(state, rusher, rng) -> bool:
    """The quarterback's held reaction to a rusher arriving.

    ⚠️ THIS IS THE ONE ACTION HE DID NOT SPEND ON HIS READ. Movement is free, he gets one
    action, and a reaction is held against a trigger — "a rusher gets home" is that trigger.
    Escaping is therefore not free: a quarterback who has already thrown cannot escape, and
    one who escapes has not thrown, which is what makes holding it a real decision rather
    than a bonus.

    ⚠️ IT IS SPENT FOR THE ROUND, NOT FOR THE PLAY — one reaction per round, which is the
    D&D economy as specified. Spending it for the whole snap was tried first and is the
    wrong reading: with four rushers the first arrival used it and every later arrival was
    an automatic sack, so pressure->sack came out at 71% against a real ~20%. Per round, a
    second rusher arriving in the SAME beat still gets him — which is what a collapsing
    pocket is — while one arriving two beats later meets a quarterback who has reset.
    """
    # ⚠️ A SPENT REACTION IS A PENALTY, NOT A BRICK WALL. Failing outright was 13.0% of all
    # arrivals and every one of them an automatic sack, which is not what happens: a
    # quarterback already climbing the pocket can still spin out of a second man, just
    # worse. Measured, the hard failure put a floor under pressure->sack that no escape
    # chance could reach.
    # ⚠️ ALREADY COMMITTED IS A PENALTY, NOT A BRICK WALL -- a quarterback mid-escape can
    # still spin out of a second man, just worse.
    penalised = state.busy(state.round)
    state.busyUntil = state.round + ESCAPE_ROUNDS
    qb = state.qb
    # Pocket presence: feel it (instinct), stay calm (poise), get out of the way (agility).
    presence = (qb.get('instinct', 78) * 0.40 + qb.get('poise', 78) * 0.35
                + qb.get('agility', 78) * 0.25)
    chance = ESCAPE_AT_PIVOT + (presence - ESCAPE_PIVOT) * ESCAPE_SWING
    # A rusher who beat his man cleanly is harder to slip than one who ground his way there.
    chance -= (rusher.rating - ESCAPE_PIVOT) * ESCAPE_RUSHER_SWING
    if penalised:
        chance *= ESCAPE_SECOND_EFFORT
    # ⚠️ The ceiling has to sit ABOVE the pivot or the whole top half of the league clamps to
    # one number and quarterback pocket presence stops mattering — which is the flat
    # constant this model exists to remove, reintroduced at the top end.
    if rng.random() >= max(ESCAPE_FLOOR, min(ESCAPE_CEILING, chance)):
        return False
    # ⚠️ HE MOVED, SO HE MOVED AWAY FROM EVERYONE — stepping up evades the RUSH, not the
    # one man who arrived. Pushing back only the arriving rusher left every other rusher
    # standing exactly where he was, so a second arrival in the same beat was an automatic
    # sack and pressure->sack floored at ~44% against a real ~20%. Raising the escape
    # chance cannot reach it (0.80 -> 0.90 moved it 50.6% -> 43.7%) because the floor is
    # the odds of two rushers arriving together, not the odds of beating one.
    for r in state.rushers:
        r.distance = max(r.distance, ESCAPE_YARDS_BOUGHT)
    rusher.engaged = False
    return True


# ⚠️ A QUARTERBACK HAD NO VISION AT ALL: `_read` returned the genuinely most open man, every
# time, so every throw in the league was made by a passer with a perfect picture of the field.
# Openness decided the throw and nothing about the passer decided which openness he saw --
# which is why an interception could only ever come from a FORCED throw, never from a bad read.
#
# ⚠️ HE CHOOSES ON WHAT HE SEES AND THE BALL IS THROWN INTO WHAT IS THERE. The error is applied
# to the PERCEIVED openness for the purpose of picking; the value returned is the REAL one, so
# the throw resolves against the actual coverage. That asymmetry is the whole mechanic -- a poor
# reader does not throw less accurately, he throws accurately to the wrong man.
READ_BLINDNESS = 45.0             # points of openness he can misjudge a receiver by, at vision 60


def _seenOpenness(state, actual):
    """What this passer THINKS a receiver's openness is."""
    v = float(state.qb.get('vision', state.qb.get('instinct', 78)))
    sight = max(0.0, min(1.0, (v - 60.0) / 40.0))
    spread = READ_BLINDNESS * (1.0 - sight)
    return actual + (state.rng.gauss(0.0, spread) if spread > 1e-6 else 0.0)


# ⚠️ THE QUARTERBACK READ A DIFFERENT FIELD THAN THE BALL LANDED ON. `_resolveCoverage`
# computes openness entirely inside `coverage.py` off the `state.defenders` DICT and never looks
# at the field, while `resolveArrival` decides the catch from where bodies actually are. Two
# models of "how open is this man", and only the one disconnected from the field decided
# anything the passer did. Measured over 1,202 throws that reached a receiver,
# **corr(his read, separation at arrival) = +0.014** -- his read predicted NOTHING about how
# open the man turned out to be -- and it was systematically optimistic besides (p50 26.6
# against the field's 17.4).
#
# ⚠️ THE PROGRESSION STAYS (owner, 2026-09-10: *"each play has a progression, look here first,
# here second, here third"*). This does NOT reintroduce the survey `SEQUENTIAL_READ`'s comment
# warns about -- he still works his reads in the authored order, one per beat, answering "is my
# guy there?" What changes is where the ANSWER comes from.
FIELD_READ = True                 # the read looks at the field; set False for the old model
# ⚠️ SWEPT, AND IT GOVERNS THE THROWAWAY RATE AND NOTHING ELSE. 26/32/38/44/50 gave
# throwaways .011/.031/.043/.057/.108 against a real ~.035, so this is set where a
# league-average passer gives up on the down about as often as one really does. ⚠️ It does NOT
# control sacks: those sat at .002-.009 across the WHOLE sweep because the pass rush is the
# collapsed one from §11-§12 of the handoff, and no read setting can put them back.
WINDOW_AT_NEUTRAL = 34.0          # openness a league-average passer calls throwable
WINDOW_DISCIPLINE_SWING = 8.0     # ...and how much his discipline moves it


def _fieldOpenness(state, slot):
    """How open this man is ON THE FIELD, in the units the rest of the model already speaks.

    ⚠️ THROUGH `opennessFrom`, DELIBERATELY. The scale is shared with the catch model and with
    `separationFrom`, so re-sourcing the read does not silently re-scale everything downstream.
    """
    fld = getattr(state, 'field', None)
    r = fld.get(slot) if fld is not None else None
    if r is None:
        return None
    best = None
    for d in fld.side(_fs.DEFENSE):
        g = _math.hypot(d.x - r.x, d.y - r.y)
        if best is None or g < best:
            best = g
    return None if best is None else _cov.opennessFrom(best)


def _windowHeTakes(state):
    """How open is open enough -- HIS answer, not the league's.

    ⚠️ `DEFAULT_THROW_BAR` NAMED NOTHING AND HAD NEVER BEEN REACHABLE. Measured on the live
    path, **1.1% of reads cleared it** -- so every throw in the league came through the `forced`
    branch and never through a read coming open, which is where a 17% throwaway rate comes from.
    A gunslinger throws into a window a careful passer waits on; that is a property of the man,
    which is what §14.1e says a constant is allowed to be.
    """
    qb = getattr(state, 'qb', None) or {}
    disc = max(0.0, min(1.0, (float(qb.get('discipline', 80.0)) - 60.0) / 40.0))
    return WINDOW_AT_NEUTRAL + WINDOW_DISCIPLINE_SWING * (disc - 0.5) * 2.0


def _read(state, concept, readCheckpoint):
    """Who the quarterback is looking at on this beat, and how open he is.

    ⚠️ HE TAKES THE FIRST ACCEPTABLE MAN, NOT THE BEST ONE. A progression is read in
    order and one read costs one beat, so the man he throws to is a function of how long
    he has had, not of who happens to be most open on the field. Scanning instead selects
    for whichever route came open, and downfield routes are the ones that do.

    ⚠️ HE STILL SEES THE MEN HE HAS ALREADY PASSED. A read is not forgotten -- a
    quarterback who works to his third read and gets nothing comes back to the checkdown
    rather than eating a sack. So the candidates are every read UP TO where he has got,
    and the ones ahead of him are the ones he has not seen yet. Restricting him to the
    single current read makes a late throw a coin flip on one man.
    """
    order = [s for s in (concept.get('order') or ()) if s]
    if not PROGRESSION_READ or not order:
        best, bestOpen, bestSeen = None, -1.0, -1e9
        for r in state.receivers:
            o = _resolveCoverage(state, r, readCheckpoint)
            seen = _seenOpenness(state, o)
            if seen > bestSeen:
                best, bestOpen, bestSeen = r, o, seen
        return best, bestOpen, bestSeen

    bySlot = {r['slot']: r for r in state.receivers}
    # ⚠️ A slot the progression never names is still a live receiver -- the back leaking
    # out of protection is not in the authored read order and is exactly who a quarterback
    # dumps it to. He is the LAST read, by design, which is what a checkdown is.
    chain = [bySlot[s] for s in order if s in bySlot]
    chain += [r for r in state.receivers if r['slot'] not in order]
    if not chain:
        return None, -1.0, -1e9

    bar = concept.get('throwBar', DEFAULT_THROW_BAR)
    if SEQUENTIAL_READ:
        # One read per beat, and the question is yes or no. He is on exactly one man.
        at = min(max(0, readCheckpoint - 1), len(chain) - 1)
        r = chain[at]
        o = None
        if FIELD_READ:
            o = _fieldOpenness(state, r['slot'])
        if o is None:
            o = _resolveCoverage(state, r, readCheckpoint)
        # ⚠️ AND HE ANSWERS ON WHAT HE SEES. `_seenOpenness` existed, was vision-scaled, and was
        # called ZERO times on the live path -- both of its call sites sat in branches
        # production never reaches, so no quarterback in the league had vision at all.
        return r, o, _seenOpenness(state, o)

    seen = chain[:max(1, readCheckpoint)]
    best, bestOpen, bestSeen = None, -1.0, -1e9
    for r in seen:
        o = _resolveCoverage(state, r, readCheckpoint)
        # ⚠️ THE BAR IS READ AGAINST WHAT HE SEES, NOT AGAINST THE TRUTH. A quarterback lets
        # it go because the man LOOKS open; whether he was is the defence's business. Testing
        # the real openness here would leave the error decorative -- he would still only ever
        # throw to men who genuinely were open, which is the whole defect.
        look = _seenOpenness(state, o)
        if look > bestSeen:
            best, bestOpen, bestSeen = r, o, look
        if look >= bar:
            return r, o, look
    return best, bestOpen, bestSeen


def _resolveThrow(state, receiver, openness, rng):
    """Ball in the air, then whatever happens after it comes down."""
    d = state.defenders.get(receiver['slot'], {})
    air = _routes.tierYards(_routes.routeSpec(receiver['route'])['tier'])
    sep = _cov.separationFrom(openness)
    qb = state.qb
    state.airYards = air

    # ⚠️ BANKED AT RELEASE, NOT BY OUTCOME. CLAUDE.md records that booking a TARGET by
    # outcome put league catch rate at 94.3% against a real ~65%, because an incompletion
    # never reached the receiver's line at all. Every counter here has the same shape: a
    # throw that is dropped was still a throw, and a window is contested whether or not the
    # ball is caught.
    # ⚠️ `pressuredNow`, NOT the latched `pressured`. This file's own note says the latch is the
    # correct STAT and the wrong input to a decision -- a play where a rusher once got home is
    # pressured forever, and a passer who has worked back to a clean pocket is not throwing
    # under duress. It was inert while the penalty only applied to forced throws; it is not now.
    state.throwQuality = 100.0 * _cov.onTargetChance(
        qb.get('accuracy', 80.0), air, state.forced,
        duressSkill=qb.get('poise', 80.0), pressured=bool(state.pressuredNow))
    state.contested = (openness < CONTESTED_OPENNESS)

    # ⚠️ THE FIELD KEEPS RUNNING WHILE THE BALL IS UP. `coverage.flightTicks` has always
    # said how long a throw hangs — it is the defence's window to react, and its own
    # docstring says so — but nothing advanced the field through it, so the throw resolved
    # in a single instant. Reported from the viewer as the receivers stopping dead and the
    # quarterback then throwing: they were not stopping, the play simply had no ticks left
    # in which anybody could move. A deep ball now hangs while routes carry on underneath
    # it and defenders close, which is the whole reason flight time was modelled.
    # ⚠️ THE FLIGHT NOW HAPPENS BEFORE THE OUTCOME, AND IT USED TO HAPPEN AFTER. The result
    # was computed from a separation NUMBER at release and the field was then advanced for the
    # duration purely so the viewer had something to draw -- so a corner breaking on the throw
    # was decoration, and an interception was credited to whoever was ASSIGNED rather than to
    # anybody who got there. The ball goes up, everyone reacts, and the arrival reads the field.
    #
    # ⚠️ THE TARGETED RECEIVER STILL DOES NOT RUN A FRESH ROUTE UNDER IT. The throw leads him --
    # that is what flight time is for -- so carrying on at route speed and then crediting where
    # he ends up counts the lead TWICE. Measured before that rule: 13.1 air yards a completion
    # against a real ~6.5, the whole gap being five yards of running under a ball already thrown
    # ahead of him. Everyone ELSE keeps working, which is what makes the defence's window mean
    # anything.
    fld = state.field
    rcv = fld.get(receiver['slot'])
    arm = qb.get('armStrength', qb.get('accuracy', 80.0))
    secs = _fs.flightSeconds(air, arm)      # provisional: the aim point needs a flight time
    onTarget = rng.random() < _cov.onTargetChance(
        qb.get('accuracy', 80.0), air, state.forced, duressSkill=qb.get('poise', 80.0),
        pressured=bool(state.pressuredNow))
    miss = 0.0 if onTarget else (1.2 + rng.random() * 2.2)
    ang = rng.random() * 6.283185
    # ⚠️ AN ERRANT THROW MISSES IN THREE DIMENSIONS, AND ONLY THE VERTICAL ONE STICKS. A ball
    # thrown wide is a ball the receiver can run to -- that is what tracking is, and it is
    # correct football -- so putting the whole error in the plane meant `accuracy` cost the
    # offence nothing at all. He cannot run UP. Height is where a miss survives the flight.
    #
    # ⚠️ AND IT IS BIASED HIGH, WHICH IS WHERE THE BALL ACTUALLY GOES. A quarterback misses
    # deep by sailing it; the dirt throw is the short one. So the bias rides air yards, which
    # also makes `reach` matter most exactly where a fan expects to see a leaping catch.
    ballZ = _fs.THROW_Z_CHEST
    if not onTarget:
        high = 0.35 + min(0.45, air * 0.012)
        swing = _fs.THROW_Z_MISS * (0.5 + rng.random())
        ballZ += swing if rng.random() < high else -swing * 0.8
        ballZ = max(0.0, ballZ)
    # ⚠️ THE LEAD IS WHERE HIS ROUTE TAKES HIM, NOT A STRAIGHT LINE FROM HIS VELOCITY. A
    # linear extrapolation throws to where he would be if he kept going the way he is pointed,
    # and a route CURVES -- so the ball landed where he was not and completions fell to 7.4%.
    flightRounds = max(1, int(round(secs / _field.ROUND_SECONDS)))
    lead = _routeTarget(fld, receiver, state.round + flightRounds)
    if lead is None:
        lead = ((rcv.x + rcv.vxs * secs) if rcv is not None else fld.los + air,
                (rcv.y + rcv.vys * secs) if rcv is not None else 0.0)
    # ⚠️ A ROUTE TARGET IS AN AIMING POINT, NOT A POSITION. Routes aim THROUGH their break --
    # `CarryTheBall` documents the same trap -- so throwing to the route's target puts the ball
    # well past where the man will actually be: measured, completions fell to 4.0%. The lead is
    # clamped to how far he can genuinely travel in the flight, which is what leading a
    # receiver means: a spot he can get to.
    aimX, aimY = lead
    if rcv is not None:
        reach = (_field.yardsPerRound(rcv.speed) / _field.ROUND_SECONDS) * secs
        dx, dy = aimX - rcv.x, aimY - rcv.y
        n = _math.hypot(dx, dy)
        if n > reach and n > 1e-6:
            aimX, aimY = rcv.x + dx / n * reach, rcv.y + dy / n * reach
        # ⚠️ `accuracy` IS ANTICIPATION, NOT A SCATTER CIRCLE (owner, 2026-09-06: *"arm
        # strength and accuracy mean something. how hard to throw it, and where to throw it
        # at -- anticipation of the receiver's route"*). It used to be a coin that either left
        # the ball on the spot or displaced it a uniform 1.2-3.4 yards in a RANDOM direction,
        # which is not how a quarterback misses: he misses by throwing to where the man IS
        # rather than where he will be.
        #
        # ⚠️ AND THAT MAKES THE MISS SYSTEMATIC, WHICH IS WHAT CONNECTS IT TO EVERYTHING ELSE.
        # Under-anticipation puts the ball BEHIND the receiver -- the one miss momentum says he
        # cannot run down, and the one the trailing defender is standing in. A poor passer now
        # throws the interception the coverage model was already built to take, instead of
        # scattering harmlessly in a circle.
        anticip = max(0.0, min(1.0, (qb.get('accuracy', 80.0) - 60.0) / 40.0))
        # ⚠️ DRAWN ONCE AND REUSED. The re-lead loop below recomputes the aim from `pull`, so a
        # second draw there would have him leading his man by one error and throwing by another
        # -- the same lead-and-flight inconsistency that block already exists to close.
        pull = (ANTICIPATION_FLOOR + (1.0 - ANTICIPATION_FLOOR) * anticip
                + rng.gauss(0.0, ANTICIPATION_SPREAD
                            * (1.0 - anticip) ** ANTICIPATION_SPREAD_EXP))
        pull = max(ANTICIPATION_PULL_MIN, min(ANTICIPATION_PULL_MAX, pull))
        state.overthrown = pull > 1.0
        aimX = rcv.x + (aimX - rcv.x) * pull
        aimY = rcv.y + (aimY - rcv.y) * pull
        # ⚠️ AND HOW HARD HE THROWS IT FOLLOWS FROM THE AIM, so it is decided here rather than
        # at the top: the ball speed that puts it there as the RECEIVER arrives.
        #
        # ⚠️ THE LEAD AND THE FLIGHT ARE THE SAME QUESTION AND MUST BE SOLVED TOGETHER. The
        # aim point is "where he will be in `secs`" and the flight is "how long to reach that
        # point" -- so choosing the flight from a lead computed at a PROVISIONAL flight leaves
        # the quarterback leading his man for one duration and throwing a ball that takes
        # another. Measured, deep balls were led for ~1.2s and thrown to hang 2.9s. One
        # refinement pass closes it: re-lead him for the flight actually chosen.
        passer = fld.get('qb')
        frm = (passer.x, passer.y) if passer is not None else (fld.los, 0.0)
        for _ in range(2):
            # ⚠️ HE THROWS OVER THE TRAFFIC, AND THAT INCLUDES HIS OWN LINE. The field and the
            # men to ignore go in, so the arc is decided by what is actually standing in the
            # lane rather than by a per-yard constant. `qb` and the target are skipped: he is
            # not throwing over himself, and the receiver is who the ball is FOR.
            secs = _fs.chooseFlight(passer, frm, (aimX, aimY), rcv,
                                    field=fld, skip=('qb', receiver['slot']))
            reFlight = max(1, int(round(secs / _field.ROUND_SECONDS)))
            reLead = _routeTarget(fld, receiver, state.round + reFlight)
            if reLead is None:
                break
            rx, ry = reLead
            span = (_field.yardsPerRound(rcv.speed) / _field.ROUND_SECONDS) * secs
            dx2, dy2 = rx - rcv.x, ry - rcv.y
            n2 = _math.hypot(dx2, dy2)
            if n2 > span and n2 > 1e-6:
                rx, ry = rcv.x + dx2 / n2 * span, rcv.y + dy2 / n2 * span
            aimX, aimY = rcv.x + (rx - rcv.x) * pull, rcv.y + (ry - rcv.y) * pull
    fld.throw('qb', receiver['slot'],
              (aimX + miss * _math.cos(ang), aimY + miss * _math.sin(ang)), secs, z=ballZ)
    state.flight = max(1, int(round(secs / _field.ROUND_SECONDS)))
    guard = 0
    while fld.ball is not None and fld.ball.seconds > 0 and guard < 20:
        guard += 1
        state.round += 1
        flightTargets = {r['slot']: t for r in state.receivers
                         if r['slot'] != receiver['slot']
                         for t in [_routeTarget(state.field, r, state.round)] if t}
        # ⚠️ HE TRACKS THE BALL, AND PREDICTING WHERE HE WILL BE INSTEAD DOES NOT WORK.
        # Two aim points were measured against where he actually ended up -- the route's own
        # target at the arrival round, and a straight extrapolation of his velocity -- and BOTH
        # left him a median four yards from the ball, inside the catch radius under 10% of the
        # time. A route curves, decelerates and breaks; no closed form predicts it. A real
        # receiver does not run to a predicted spot either, he watches the ball and adjusts.
        #
        # ⚠️ AND IT IS HIS OBJECTIVE THAT DOES IT, NOT THIS LOOP. `RunRoute` carries a `track`
        # phase, the same shape `CoverMan` already had -- a target pushed in from the caller
        # would be the corner's and the receiver's identical behaviour built twice, and it
        # would give the feed no `intent` to narrate.
        fld.advance(targets=flightTargets)
        obs = getattr(state, '_observer', None)
        if obs is not None:
            state.ballFlight = max(0.0, 1.0 - fld.ball.seconds / max(1e-6, secs))
            obs(state, 'ball in the air')
    state.ballFlight = None
    if FIELD_ARRIVAL:
        outcome, byWho, dR, dD = _fs.resolveArrival(fld, rng)
        sepAtCatch = max(0.0, dD - dR)
        if outcome == 'intercepted':
            state.interceptedBy = byWho
    else:
        # ⚠️ THE OLD PATH, AND IT IS STILL THE ONE THAT PRODUCES FOOTBALL. It decides the
        # outcome from a separation NUMBER rather than from where anybody got to, which is
        # exactly what the field model exists to replace -- but it lands the rates, and the
        # field model does not yet.
        outcome, sepAtCatch = _cov.resolveFlight(
            sep, air, d, receiver, rng,
            accuracy=qb.get('accuracy', 80.0), forced=state.forced,
            poise=qb.get('poise', 80.0))
    fld.ball = None

    if outcome != 'complete':
        if outcome == 'intercepted':
            state.outcome = 'interception'
            # ⚠️ The man covering him is the man who picks it off. The coverage model
            # decides THAT it was intercepted and never says by whom, and an interception
            # with no defender named is a turnover nobody is credited with.
            state.interceptedBy = _COVER_BY_RECEIVER.get(receiver['slot'])
        else:
            state.outcome = 'incomplete'
        return _out(state)
    # Caught. He is a ball carrier now and the ticks keep running.
    state.outcome = 'complete'
    state.sepAtCatch = sepAtCatch

    # ⚠️ THE CATCH HAPPENS WHERE HE ENDED UP, NOT AT THE ROUTE'S NOMINAL DEPTH. `air` is
    # what the quarterback threw — the route's depth at release — and once the field
    # advances through the ball's flight the receiver is somewhere else entirely. Measured
    # on a checkdown: `air` said 3.35 while the back was standing on 8.9, so the carrier
    # was dropped five yards behind himself and his covering defender was placed at
    # `air - separation` = -4.2, THIRTEEN yards behind the catch. Nothing was between the
    # ball and the safeties, and that one route averaged 29.8 yards after the catch
    # against the 2.0 the same route gains from a tight end.
    _caught = state.field.get(receiver['slot'])
    if _caught is not None:
        air = _caught.x - state.field.los
        state.airYards = air
    # ⚠️ THE CATCH HAPPENS WHERE HE IS, NOT ON THE MIDDLE OF THE FIELD. Catching at
    # (air, 0.0) while the help comes from real alignment mixes two coordinate frames: a
    # receiver split 18 yards wide was dropped into the middle of the formation, on top of
    # the safety and the linebacker, so an OPEN catch ran into more traffic than a covered
    # one and gained less. The lateral is his own.
    _r = state.field.get(receiver['slot'])
    catchY = _r.y if _r is not None else 0.0
    # ⚠️ HE IS A CARRIER NOW, ON THE SAME FIELD, IN THE SAME LOOP. This used to hand off to
    # `field.resolveCarrier` -- a second movement model with no objectives, no engagements and
    # no named defenders -- so a catch and a carry produced the same situation and the engine
    # answered it two different ways. The synthetic field that fed it (`_inStrideSpeed`,
    # `_pursuitFrom`, `_blockersFrom`) existed only to rebuild out of scalars a field that was
    # sitting right here.
    fld.assignCarryObjectives(receiver['slot'])
    caught = fld.get(receiver['slot'])
    # ⚠️ THE TWO OBSERVERS TAKE DIFFERENT THINGS, AND UNIFYING THE CARRIER CROSSED THEM.
    # `resolve` calls `observer(playState, label)`; `carryUntilDown` calls `observer(field,
    # label)`. Handing the play's observer straight through fed a FieldState to a callback
    # expecting a PlayState -- `tools/export_resolved.py` is the only caller that exercises it,
    # so it broke the viewer and nothing else, silently.
    _obs = getattr(state, '_observer', None)
    carried = carryUntilDown(fld, receiver['slot'], rng, maxTicks=30,
                             startX=caught.x if caught is not None else fld.los,
                             startEvent='catch',
                             observer=(lambda _f, label: _obs(state, label)) if _obs else None)
    state.yac = float(carried['yards'])
    state.tackleTicks = int(carried.get('ticks', 0))
    state.tackledBy = carried.get('tackledBy')
    state.carrierMoves = carried.get('moves', [])
    return _out(state)


# Which defender is covering which receiver, so pursuit can skip the man the separation
# already places. `field_state` keys defenders by their own slot; `initiative` keys coverage
# by the RECEIVER's slot, and joining them by position rather than by name would break the
# moment an alignment moved.
# ⚠️ THE TIGHT END'S MAN IS THE END, NOT THE SAFETY (owner, 2026-09-01). This is
# floosball's own position derivation — a player's defensive position comes from his
# offensive one, QB->S, RB->LB, WR->CB, TE->DE — so the DE covering the TE is not a
# scheme choice, it is who that player IS on the other side of the ball. The safety plays
# deep help, which is why he lines up twelve yards off.

# ⚠️ ZONE COVERAGE EXISTED AS A CLASS WITH NO CALLERS. `coverage.zoneSeparation` and
# `field_state.Zone` were both written, `assignObjectives` already accepted a `Zone` job,
# and nothing ever passed one -- so EVERY snap in the model was man coverage, including
# the 41% the engine's own `getDefensiveScheme` calls as zone. Standing in for it with
# `OFF` technique is not close: off is a man alignment that gives a flat six yards at every
# checkpoint, so a zone call read as an unconditional gift and completions ran to 71%.
#
# ⚠️ A ZONE IS A PLACE THAT BECOMES A PERSON, which is why the separation is GEOMETRIC and
# not a ladder: deep in his area the defender is on top of the throw, in the seam between
# two areas nobody is, and the receiver's own quickness buys him nothing because there is
# nobody to beat. That is the behavioural difference man coverage cannot express.
#
# ⚠️ THE SPOTS ARE PLACED AGAINST THE ACTUAL ALIGNMENT, and a first pass that was not left
# the offense nowhere to throw: four areas of eight-yard radius clustered inside the numbers
# covered the whole underneath field, zone completed about 33% and the league fell to 54.7%
# on 3.34 interceptions a game. A zone that has no holes is not a zone, it is a wall. The
# receivers line up at y = -18 / +16 / -6 with the back at +2, so the corners sit OUTSIDE
# their men to funnel in and the two hooks sit between the inside receivers -- which is
# where the soft spots come from.
ZONE_SPOTS = {
    'cb1': (11.0, -21.0),    # curl-flat, wide of the split
    'cb2': (11.0, 19.0),     # curl-flat, wide of the split
    'de': (7.0, -10.0),      # hook / curl, inside the end
    'lb': (9.0, 7.0),        # hook, opposite
    # ⚠️ THE SAFETY HAS TO BE IN THE POOL OR DEEP IS FREE. He carries a `DeepHelp`
    # objective, not a Zone, so he was absent from the claim pairing entirely -- and once
    # zone separation became a real uncapped distance, a receiver running past the
    # underneath areas had nobody within twenty yards and read as wide open. Deep middle IS
    # a zone; it is the one the whole coverage is built around.
    's': (17.0, 0.0),
}
ZONE_RADIUS = 6.0

_COVER_BY_RECEIVER = {'wr1': 'cb1', 'wr2': 'cb2', 'te': 'de', 'rb': 'lb'}

# Which way a break carries a receiver laterally, as a share of a stride. 'straight' and
# 'back' are zero here because they are DEPTH decisions, which the x term already carries.
_BREAK_LATERAL = {'out': 1.0, 'in': -1.0, 'across': -1.4, 'back': 0.0, 'straight': 0.0}
# How far the cut carries him sideways, once. A break is a change of direction, not a
# sustained drift, so this is a distance and not a per-tick rate.
_BREAK_YARDS = 4.0
# How much of his speed still goes DOWNFIELD after the cut. A go route is unaffected by its
# break and keeps running; a comeback is coming back and gains no depth at all.
_POST_BREAK_CARRY = {'straight': 1.0, 'in': 0.45, 'out': 0.30, 'across': 0.30, 'back': 0.0}


def _routeTarget(field, receiver, rnd):
    """Where this receiver is trying to be, in the field's frame.

    ⚠️ A RECEIVER WITH NO TARGET STANDS STILL, AND A STATIC RECEIVER FREEZES THE WHOLE
    FIELD. `FieldState._defaultTarget` returns None for an actor with no assignment and no
    ball, so aligning a field and ticking it moves nobody: measured, all five defenders sat
    on their snap coordinates through six rounds. That is worse than the `rng.gauss` scatter
    it replaced, because the help ends up ACCIDENTALLY IN FRONT of a deep catch — which is
    how an open receiver started gaining less than a covered one.

    ⚠️ Depth comes from the route's own tier, not from the tick count: `TIER_YARDS` is what
    the rest of the model already means by how far a route goes, and deriving it from speed
    here would let two models disagree about the same route.
    """
    spec = _routes.ROUTE_TREE.get(receiver.get('route') or '', None)
    a = field.get(receiver['slot'])
    if a is None:
        return None
    if spec is None:
        return (field.los + _routes.DEFAULT_TIER_YARDS, a.y)
    depth = _routes.tierYards(spec['tier'])
    breaksAt = max(1, int(spec.get('breaksAt', 2)))
    # Before the break he is selling depth, straight up the field on his alignment.
    if rnd < breaksAt:
        return (field.los + depth * (rnd / breaksAt), receiver.get('_stemY', a.y))

    # ⚠️ THE BREAK IS ONE CUT, TAKEN FROM A FIXED POINT. Offsetting from the receiver's
    # LIVE position re-cuts him every tick: the target is then always "one stride sideways
    # from wherever you are", he never arrives, and he slides forever. Measured on a slant
    # (breaksAt 1, stride 6.1 yards) he ran y=16 to y=-16 — clean across the formation, on
    # a route that gains about three yards inside.
    stemY = receiver.setdefault('_stemY', a.y)
    lateral = _BREAK_LATERAL.get(spec.get('break'), 0.0)
    breakY = stemY + lateral * _BREAK_YARDS

    # ⚠️ AND HE KEEPS RUNNING AFTER IT. Pinning x at the route's depth parks him there,
    # so a `go` stalls at 27 yards while the corner covering him runs past — the one
    # matchup where the receiver is supposed to be pulling away. Past the break he carries
    # on downfield at whatever the route's shape allows.
    beyond = max(0, rnd - breaksAt)
    carry = depth + beyond * _field.yardsPerRound(a.speed) * _POST_BREAK_CARRY.get(
        spec.get('break'), 0.35)
    return (field.los + carry, breakY)


def _pursuitFrom(state, target, air, sepAtCatch, rng):
    """Where everyone is when the ball comes down.

    ⚠️ THE COVERING DEFENDER STANDS WHERE THE SEPARATION PUTS HIM. He was planted at a flat
    2.2 yards whatever the throw was, so `resolveFlight` computed the separation at the catch
    and the pursuit threw it away -- a wide-open catch and a contested one produced an
    IDENTICAL chase. Measured directly, the pursuit model separates them cleanly (11.2 yards
    against 2.6); it was never being told which one had happened.

    ⚠️ HELP THINS OUT DOWNFIELD. Scattering the other four at a fixed distance from the
    catch point puts the same crowd around a 3-yard hitch and a 40-yard bomb, which is
    exactly backwards: the deeper the catch, the fewer defenders are still in front of it.
    """
    out = []
    field = getattr(state, 'field', None)

    # ⚠️ THE COVERING DEFENDER IS PLACED BY THE SEPARATION, NOT BY THE FIELD. The field
    # tracks where a route WOULD have carried him; `sepAtCatch` is what coverage actually
    # resolved after the jam, the break and the throw. Reading his position off the field
    # here would silently discard that whole chain and re-open the bug this function's
    # docstring records — a wide-open catch and a contested one chasing identically.
    # ⚠️ THE PURSUIT LIST HAS TO CARRY NAMES, or the tackler cannot be attributed. It was
    # positions and speeds only, so `resolveCarrier` returned an INDEX into a list nobody
    # kept — the defensive half of WPA, which feeds MVP and All-Pro, had nobody to credit.
    # `state.pursuitSlots` is the parallel list, in the same order.
    state.pursuitSlots = []
    coveringSlot = _COVER_BY_RECEIVER.get(target['slot'])
    # ⚠️ `air` IS LOS-RELATIVE AND THE FIELD IS ABSOLUTE. They coincided only while the
    # field ran at zero; at a real yard line, mixing them puts the pursuit twenty-five
    # yards from the catch. Everything below is converted into the LOS-relative frame the
    # carrier model already uses.
    los = field.los if field is not None else 0.0
    covering = state.defenders.get(target['slot'], {})
    a = field.get(target['slot']) if field is not None else None
    coverY = a.y if a is not None else 0.0
    out.append(((air - max(0.3, sepAtCatch), coverY), covering.get('speed', 84.0),
                {'tackling': covering.get('physicality', 80.0),
                 'discipline': covering.get('focus', 80.0),
                 'speed': covering.get('speed', 84.0),
                 'instinct': covering.get('instinct', 80.0)}))
    state.pursuitSlots.append(coveringSlot)

    # Everyone else comes from where they actually are. `field_state` aligns the same five
    # defenders this function used to fabricate, and its coordinates are LOS-relative with
    # x downfield, which is the frame `air` is already in.
    if field is not None:
        for a in field.side(_fs.DEFENSE):
            if a.slot == coveringSlot:
                continue
            out.append(((a.x - los, a.y), a.speed))
            state.pursuitSlots.append(a.slot)
        return out

    # No field (a bare PlayState in a unit test): fall back to the old scatter rather than
    # fielding one defender, which would make a receiver in space uncatchable.
    spread = HELP_SPREAD_BASE + air * HELP_SPREAD_PER_AIR_YARD
    for _ in range(max(0, DEFENDERS_ON_FIELD - 1)):
        out.append(((air + rng.gauss(spread * 1.4, spread * 0.8),
                     rng.gauss(0.0, 11.0)), 84.0))
        state.pursuitSlots.append(None)
    return out


def _blockersFrom(state, target, air, rng):
    """The other receivers, who are downfield and now blocking."""
    los = state.field.los if getattr(state, 'field', None) is not None else 0.0
    out = []
    for r in state.receivers:
        if r['slot'] == target['slot']:
            continue
        a = state.field.get(r['slot']) if getattr(state, 'field', None) else None
        pos = ((a.x - los, a.y) if a is not None
               else (air + rng.gauss(2.0, 4.0), rng.gauss(0.0, 8.0)))
        out.append((pos, r.get('physicality', 78.0), r.get('speed', 84.0)))
    return out


import os as _os
_TELEMETRY = _os.environ.get('FLOOS_PLAY_TELEMETRY')
_TELEMETRY_ROWS = []


def _record(st, out):
    """⚠️ OFF UNLESS ASKED FOR. Group 5 of the contract is telemetry and this is its first
    consumer: a play's own account of itself, written where the play ends rather than
    reconstructed from the box score, which cannot say what coverage was called or how open
    the man was."""
    if not _TELEMETRY:
        return
    _TELEMETRY_ROWS.append({
        'outcome': out.get('outcome'), 'coverage': st.coverageCall,
        'openness': out.get('openness'), 'air': out.get('airYards'),
        'yac': out.get('yac'), 'pressured': bool(out.get('pressured')),
        'route': (st.target or {}).get('route'),
        'moves': list(st.carrierMoves),
        # Where on the field it happened -- without it the red zone cannot be told from
        # midfield, and the red zone is where the scoring question lives.
        'toEndzone': round(_fs.GOAL_LINE - st.los, 1),
    })
    if len(_TELEMETRY_ROWS) >= 2000:
        import json
        with open(_TELEMETRY, 'a') as fh:
            for r in _TELEMETRY_ROWS:
                fh.write(json.dumps(r) + '\n')
        _TELEMETRY_ROWS.clear()


def _out(st, observer=None):
    obs = observer or getattr(st, '_observer', None)
    if obs is not None:
        obs(st, 'end')
    out = {'outcome': st.outcome, 'round': st.round, 'sackedBy': st.sackedBy,
           'target': (st.target or {}).get('slot'), 'openness': st.openness,
           'pressured': st.pressured, 'pressures': st.pressures,
           'yac': st.yac, 'airYards': st.airYards, 'forced': st.forced,
           'sepAtCatch': st.sepAtCatch, 'tackleTicks': st.tackleTicks,
           'tackledBy': st.tackledBy, 'interceptedBy': st.interceptedBy,
           'throwQuality': st.throwQuality, 'overthrown': st.overthrown, 'contested': st.contested,
           'carrierMoves': list(st.carrierMoves)}
    _record(st, out)
    return out
