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
# ⚠️ A READ TAKES TIME, AND HOW MUCH IS THE PASSER'S. `READ_SECONDS` is a neutral passer's
# beat -- the 0.75s every passer used to be given -- and it scales on the SAME instinct curve as
# his reaction time (`reactionOf`), so the quarterback who sees the field faster also works
# through it faster, with no second dial saying how much.
READ_SECONDS = 0.75
STEP_UP_LANE_DEGREES = 30.0  # how far off straight he looks for a lane through the line
STEP_UP_AND_RUN = False      # climb the pocket, then run through a lane -- OFF, built and not yet measured (see the loop)
TUCK_COUNTS_BLOCKED = True   # the room in front of him counts blocked defenders as bodies (`_daylight`)


RUSH_ORDER = ('dl1', 'dl4', 'dl2', 'dl3', 'dl5')   # who takes the 1st, 2nd... rating the caller lists


def readSecondsFor(qb) -> float:
    """How long one read in his progression takes him."""
    instinct = _fs.experienced(qb or {}, (qb or {}).get('instinct', 80.0))
    return READ_SECONDS * _fs.reactionOf(instinct) / _fs.reactionOf(80.0)


ESCAPE_AT_PIVOT = 0.719
ESCAPE_SWING = 0.019
ESCAPE_RUSHER_SWING = 0.005
ESCAPE_FLOOR = 0.04
ESCAPE_CEILING = 0.96
ESCAPE_SECOND_EFFORT = 0.276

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

ARRIVAL_YARDS = 1.536
# And how close before the passer feels him. Wider, because pressure is about proximity
# and arrival is about contact.
# ⚠️ AND THE DESIGN'S DISTINCTION SURVIVES. Pressure is proximity, arrival is contact, and at
# this sampling the two stay genuinely apart -- 1.6 against 1.3 -- where the discontinuous fix
# could only hit the rates by collapsing them onto the same number and breaking
# `testMostPressureNeverReachesHim`, which asserts they are different events.
DISRUPT_YARDS = 2.899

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
# ⚠️ CHALLENGED: A PASSER'S LEAD IS RIGHT ON AVERAGE, AND HIS READ SETS HOW FAR IT STRAYS (owner, 2026-10-12, the
# throwing machine: *"yes change the lead rule"*). The floor above made every passer short of perfect habitually lead
# SHORT -- an average one (instinct 80) by a median 9% of the lead -- so a receiver who never looked for the ball found
# it 0.6-0.9 yd behind him on a slant and 1.7-2.7 yd behind him on a go route, every time. Real passers miss both ways.
# On, the lead centres on where he will be and `instinct` sets only the spread (`ANTICIPATION_SPREAD`), so a poor read
# throws behind AND ahead of him, a perfect one never misses, and an overthrow is as likely as an underthrow.
LEAD_UNBIASED = __import__('os').environ.get('FLOOS_LEAD_UNBIASED', '1') not in ('0', 'False')
# ⚠️ THE PASSER'S SKILLS, SPLIT (owner, 2026-10-07; `docs/ATTRIBUTE_MODEL_NOTES.md`). `accuracy` did two jobs and a third
# skill did not exist. Now: ACCURACY is mechanics -- hitting the spot he aimed at, and a miss left or right. The LEAD --
# where the receiver will be, his speed and depth judged -- is `instinct` (`LEAD_BY_INSTINCT`). TOUCH is derived, so a
# dedicated attribute can replace it without changing what reads it: `creativity` decides whether he tries a finer
# throw, `accuracy` whether it comes off (`touchOf`). ⚠️ NFL tracking says passers throw near flat-out from ten yards
# out at every depth (ground speed 19-22 yd/s, the sim's too) and put only slightly more air under a deep ball at the
# same distance (35-40 yards: 1.90 s against the sim's 1.75) -- so touch does NOT choose a different flight here. It
# decides how fine he places the ball (`placeShareOf`) and how well he judges its carry (`CARRY_*`).
import os as _os
LEAD_BY_INSTINCT = _os.environ.get('FLOOS_LEAD_INSTINCT', '1') not in ('0', 'False')
PLACE_BY_TOUCH = _os.environ.get('FLOOS_PLACE_TOUCH', '1') not in ('0', 'False')
CARRY_JUDGMENT = _os.environ.get('FLOOS_CARRY', '1') not in ('0', 'False')
MISS_BY_CAUSE = _os.environ.get('FLOOS_MISS_CAUSE', '1') not in ('0', 'False')
MISS_SHORT_EXP = float(_os.environ.get('FLOOS_MISS_SHORT_EXP', '2.0'))   # a miss's odds of coming up short: (d / range) ** this
CARRY_ERR_POOR = 0.030           # sd of his carry error, a share of the distance, at accuracy 60
CARRY_ERR_FINE = 0.005           # ...and at accuracy 100
# ⚠️ THE CARRY ERROR WAS A THIRD OF ITS SIZE (2026-10-12, the throwing machine; `bdb2026_distance_error.py`). With the
# dice gone nothing else made a big miss, and deep balls were caught far too often. NFL open throws land 3+ yd PAST the
# receiver on 0-3% inside 30 yd, 13% at 30-45, ~36% at 45-70 (66 throws), and almost never 3+ yd short -- the miss
# runs one way. Swept in the go-route drill (receiver adjusting, measured the NFL's way), x3 lands 30-45 yd on 13% and
# 20-30 on 1%, and the one-sided shape comes on its own: the receiver comes back for the short ones (3+ yd short stays
# 0-2% at every size). Pitch-and-catch then catches 90 / 84 / 67% at 15-20 / 20-30 / 30-45 yd against the NFL's open
# 89 / 81 / 70. ⚠️ Open: 45-70 yd reads 17% past against the NFL's 36% -- the tail triples there in the NFL and this
# error, proportional to the throw, does not; small sample, and possibly the deliberate deep shot.
# ⚠️ RE-SIZED TO x5 once the catch could play an overthrow as it passes over him (`CATCH_PATH_BEFORE`): x3 had been sized
# against a catch that never tried it, and with it on, 30-45 yd balls were caught 82% (NFL 70). Read now in the
# pitch-and-catch drill -- the engine's own passer, every route, natural timing, the population closest to the NFL's open
# throws -- x5 puts 9% of 30-45 yd balls 3+ yd past (NFL 13) and catches 88 / 82 / 69% at 15-20 / 20-30 / 30-45 yd
# (NFL 89 / 81 / 70). The go-route drill at set releases reads 21% past there; it over-weights the deep shot.
CARRY_ERR_SCALE = float(_os.environ.get("FLOOS_CARRY_SCALE", "5.3"))


def _norm(v) -> float:
    return max(0.0, min(1.0, (float(v) - 60.0) / 40.0))


def touchOf(qb):
    """(will, skill): how far he will go from the plain throw (`creativity`) and how well it comes off -- his touch.
    ⚠️ TOUCH IS ITS OWN RATING NOW (owner, 2026-12-08: *"make touch a new attribute ... use other mental attributes to
    approximate it, like instinct and focus"*): `Player.touch`, (instinct + focus) / 2, the same `field_state.touchOf` reads
    for the pace of a throw. It was `accuracy` here, which left accuracy two jobs (`docs/ATTRIBUTE_MODEL_NOTES.md`)."""
    t = qb.get('touch')
    if t is None:
        t = 0.5 * (float(qb.get('instinct', 80.0)) + float(qb.get('focus', 80.0)))
    return _norm(qb.get('creativity', 80.0)), _norm(t)


def placeShareOf(qb) -> float:
    """How far toward the receiver's far hand he cuts a placed ball: willing AND able, so the geometric mean of the
    two halves of touch -- a passer with neither throws at the man's body."""
    will, skill = touchOf(qb)
    return _math.sqrt(will * skill)



# ⚠️ A QUARTERBACK COULD NOT OVERTHROW, AND THAT DELETED HALF OF WHY INTERCEPTIONS HAPPEN
# (owner, 2026-09-09, listing the causes: *"a bad throw by the QB, either under thrown and
# easier for the covering defender to catch, or overthrown where a player like the safety can
# catch it"*). The lead was scaled by a `pull` capped at 1.0, so the ball always landed BETWEEN
# where the receiver was and where he was going -- 82% of the way at accuracy 60, 91% at 80,
# 100% at 100. Every miss in the league was short. The overthrown ball the safety comes down
# with was not rare; it was unreachable.
#
# ⚠️ SUPERSEDED WHEN `LEAD_UNBIASED` IS ON (owner, 2026-10-12): the throwing machine found the bias applied to every
# passer short of perfect, an average one included, so the lead now centres on where he will be. Kept for the record:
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
# Openness below which a window counts as contested, matching the engine's own
# `CONTESTED_OPENNESS_THRESHOLD` so the two stat tables mean the same thing.
CONTESTED_OPENNESS = 40.0


# ⚠️ HOW LONG SPINNING OUT OF A RUSHER TAKES, in rounds. About four tenths of a second, which
# is the real cost of an escape and the reason he is not also throwing during it.
ESCAPE_SECONDS = 0.315 * 0.75     # how long working off an arrival occupies him (0.315 of a 0.75s step)


# ⚠️ `rollInitiative` IS DELETED. It rolled `instinct` and `focus` into an order for rushers,
# receivers and the quarterback -- and by the time the field owned movement and the rush
# resolved as a unit, two of those three kinds had no branch left to run. It was ordering one
# actor against nobody. Actions carry durations now (`ESCAPE_SECONDS`, `PlayState.busy`), so
# overlapping actions are arbitrated by the clock they already share.
#
# ⚠️ `INITIATIVE_SPREAD` IS KEPT AND IS NOW UNUSED. It is the only record of what the rolled
# order's variance was, and a future "who reacts first" question should start from it rather
# than reinventing a number.


class PlayState:
    """Everything one snap needs to know, mutable across rounds."""

    def busy(self, now: float) -> bool:
        """Is an action still running. ⚠️ This replaced `reactionSpent`, and the difference is
        that a duration is a fact about the clock rather than a bookkeeping rule -- it does not
        need resetting each round, it composes with any timestep, and it says WHY he cannot
        throw instead of merely that he may not."""
        return now < self.busyUntil

    def __init__(self, offense, defense, concept, dropbackDepth, rng,
                 yardsToEndzone=None, hashY=None):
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
        self.looks = {}          # slot -> what he made of that man when he read him
        self.yac = None
        self.sepAtCatch = None
        self.airYards = None
        self.aimYards = None
        self.tackleSeconds = None
        self.flight = None
        self.ballFlight = None
        self.throwQuality = None         # 0-100 at RELEASE, not by outcome
        self.overthrown = False          # did the lead error sail PAST the lead point
        self.contested = None            # was the window contested at release
        self.tackledBy = None            # slot of the primary tackler
        self.interceptedBy = None        # slot of the defender who picked it off
        self.pursuitSlots = []
        self.pressures = 0
        self.busyUntil = 0.0            # play-clock second at which his current action completes
        self.now = 0.0                  # play-clock seconds at the end of the current step

        self.receivers = []
        for slot, spec in concept.get('receivers', {}).items():
            r = dict(spec)
            r['slot'] = slot
            r['jamRoundsLost'] = 0
            r['cushionPenalty'] = 0.0
            r['jamResolved'] = False
            self.receivers.append(r)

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
        # ⚠️ A FULL PROFILE UNDERNEATH THE COVERAGE ONE. The coverage entry describes how a man
        # covers; `defense['attrs']` (when the caller has one) is the rest of him -- agility, power,
        # tackling -- and every defender the coverage entry does not name.
        _prof = defense.get('attrs') or {}
        _profSpeeds = defense.get('speeds') or {}
        _allDef = {slot: {**_prof.get(slot, {}), **byDefender.get(slot, {})}
                   for slot in set(_prof) | set(byDefender)}
        self.field = _fs.FieldState(lineOfScrimmage=self.los, rng=rng,
                                    hashY=hashY or 0.0).align(
            offenseSpeeds={r['slot']: r.get('speed', 84.0) for r in self.receivers},
            defenseSpeeds={**_profSpeeds,
                           **{slot: d.get('speed', 84.0) for slot, d in byDefender.items()}},
            attrs={r['slot']: _receiverBody(r) for r in self.receivers},
            # ⚠️ THE FIELD NEVER KNEW PRESS FROM OFF. `CORNER_DEPTH_BY_TECHNIQUE` and the
            # `techniques` parameter were built and never passed from the live path, so the
            # technique reached `coverage.py`'s separation model and nothing else -- a corner
            # aligned identically whatever the defense called. Same fault as `passRush` and
            # `coverage` before it: a decision the scheme makes, with nobody listening.
            techniques={slot: d.get('technique') for slot, d in byDefender.items()
                        if d.get('technique')},
            defAttrs=_allDef)
        # ⚠️ THE QUARTERBACK'S BODY GETS HIS ATTRIBUTES. They lived only on `self.qb`, a dict the
        # read consults, so the passer ON THE FIELD -- whose pocket feel, escape, scramble and arm
        # all read the actor -- had an 80 in every one, for every quarterback in the league.
        _qbA = self.field.get('qb')
        if _qbA is not None:
            for key in ('speed', 'agility', 'power', 'instinct', 'focus', 'poise', 'discipline',
                        'creativity', 'xFactor', 'vision', 'armStrength', 'accuracy', 'pressureHandling', 'experience'):
                if self.qb.get(key) is not None:
                    setattr(_qbA, key, float(self.qb[key]))
            # ⚠️ AND HIS REACTION IS HIS OWN (the audit of 2026-10-05). `addActor` derives `reaction` from instinct
            # when it builds him, which is before these are written, so every quarterback in the league escaped,
            # stepped up and slid on the neutral 0.325 s whatever his instinct.
            _qbA.reaction = _fs.reactionOf(float(getattr(_qbA, 'instinct', 80.0)))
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
        # ⚠️ THE ENDS RUSH FROM THE OUTSIDE. Every caller lists its rushers ends-first -- the
        # harness draws two DE-rated men then two linebacker-rated ones, `initiative_resolver`
        # passes (te, te, rb, rb) -- and they were handed out in `DEFENSE_LINE` order, which put
        # BOTH ends on the left (dl1 at -2.7, dl2 at -0.5). Measured on real rosters, 2026-09-25:
        # the left tackle beaten by 2.5s on 24% of reps against 2-5% for the right side and the
        # interior, and the back's protection side -- chosen away from the H-back, i.e. left --
        # was quietly covering for it. The outermost two slots take the first two ratings.
        frontSlots = [s for s in RUSH_ORDER if s in _fs.DEFENSE_LINE]
        self.blitzers = []
        self.varied = None
        _front = _fs.FRONTS.get(defense.get('front') or '')
        if _fs.THREE_FOUR_VARIABLE_RUSH and _front is not None and _front.rushCore and rushRatings:
            # ⚠️ A 3-4 PICKS ITS RUSH PER SNAP (`field_state.THREE_FOUR_VARIABLE_RUSH`): the core, then whoever is
            # drawn to come with them, from the play's side stream so the choice re-deals nothing.
            core = [s for s in _front.rushCore if self.field.get(s) is not None]
            picks = _fs.variableRush(self.field, _front, len(rushRatings) - len(core),
                                     _fs.sideRandom(self.field, 'rush34'))
            frontSlots = core + picks
            self.blitzers = [s for s in picks if s not in _fs.DEFENSE_LINE]
            self.varied = (_front, tuple(core))
        # ⚠️ THE NAMED END RUSHES (owner, 2026-10-14: *"yes the named DE should rush on most calls"*). Every call had
        # four unnamed linemen rush and the end drop -- he was in zone, man or reading on 300 of 300 dropbacks, and the
        # sacks were all the line's: his ratings moved nothing (60 -> 99: sacks 6.3 -> 6.7%, none his). On most snaps
        # (`DE_RUSH_SHARE`, NFL ends rush ~9 dropbacks in 10) he trades places with the lineman on his edge (`DE_SWAP_WITH`),
        # rushes with his own ratings and his own moves (`FieldState._diceLineMove`), and that man takes his job.
        self.deRushes = False
        self.deHandedTo = None
        self.deDropper = None                             # the backer who takes the end's spot (`DE_SWAP_LINEBACKER`)
        if (DE_RUSHES and self.varied is None and DE_SWAP_WITH in frontSlots and self.field.get('de') is not None
                and 'de' not in frontSlots and rushRatings):
            _dr = _fs.sideRandom(self.field, 'deRush')
            if (_dr.random() if _dr is not None else _random.random()) < DE_RUSH_SHARE:
                self.deRushes = True
                frontSlots = ['de'] + [s for s in frontSlots if s != DE_SWAP_WITH]
        self.blitzPackage = defense.get('blitz')
        if (BLITZ_PACKAGES and self.blitzPackage in ('safety', 'allOut') and self.field.get('s') is not None
                and rushRatings):
            # the safety rushes last, as the caller lists him; an all-out blitz sends the middle backer before him
            core = self.varied[1] if self.varied is not None else ()
            backer = 'dl5' if (self.field.get('dl5') is not None and 'dl5' not in core) else 'lb'
            extra = ([backer] if self.blitzPackage == 'allOut' else []) + ['s']
            if self.varied is not None:
                picks = [p_ for p_ in _fs.variableRush(self.field, self.varied[0], len(rushRatings) - len(core) - len(extra),
                                                       _fs.sideRandom(self.field, 'rush34')) if p_ not in extra]
                frontSlots = list(core) + picks
            else:
                frontSlots = [s_ for s_ in frontSlots if s_ not in extra][:len(rushRatings) - len(extra)]
                picks = []
            frontSlots += extra
            self.blitzers = [s_ for s_ in picks + extra if s_ not in _fs.DEFENSE_LINE]
        for extra in ('lb', 'de'):
            if len(frontSlots) >= len(rushRatings):
                break
            if extra in frontSlots:
                continue
            frontSlots.append(extra)
            self.blitzers.append(extra)
        rushSpecs = defense.get('rushers', [])
        for i, slot in enumerate(frontSlots):
            a = self.field.get(slot)
            if a is None or i >= len(rushRatings):
                continue
            if slot == 'de' and getattr(self, 'deRushes', False):
                continue                                  # the named end rushes as himself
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
            spec = rushSpecs[i] if i < len(rushSpecs) else {}
            # ⚠️ A RUSHER IS ONE PLAYER, NOT ONE NUMBER (the audit of 2026-10-05). The rating was written as his
            # `power`, `speed` AND `blocking`, so one composite set his mass, his top speed, his push, his hands and
            # his escape together -- while his agility, instinct and tackling came from a separately drawn profile,
            # in the harness a different man. A caller that hands over the player (`attrs`) gets that player: every
            # attribute his own, his speed his own, his hands the same `(power + agility) / 2` every defender in the
            # run game has (`FieldState.align`), and his reaction from his own instinct. The rating alone is the
            # fallback for a caller that only has a number.
            pa = spec.get('attrs')
            if pa:
                for key, v in pa.items():
                    setattr(a, key, float(v))
                a.speed = float(spec.get('speed', a.speed))
                a.blocking = (float(a.power) + float(a.agility)) / 2.0
                a.reaction = _fs.reactionOf(float(a.instinct))
            else:
                a.power = a.blocking = float(rushRatings[i])
                a.speed = float(spec.get('speed', rushRatings[i]))
            # `blocker: None` is the caller saying the protection has not accounted for
            # him. The field honours it, the same way it reads protection from `blocker`.
            a.unblocked = ('blocker' in spec and spec.get('blocker') is None)

        # the men the protection was not told about: the blitz, for the play text (`play_text`) and the coach's re-plan
        self.blitzSent = [s_ for s_ in frontSlots[:len(rushRatings)]
                          if self.field.get(s_) is not None and getattr(self.field.get(s_), 'unblocked', False)]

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
        manMap = {_COVER_BY_RECEIVER[r['slot']]: r['slot']
                  for r in self.receivers
                  if r['slot'] in _COVER_BY_RECEIVER
                  and _COVER_BY_RECEIVER[r['slot']] not in self.blitzers
                  and self.field.get(_COVER_BY_RECEIVER[r['slot']]) is not None}
        if getattr(self, 'deRushes', False) and 'de' in manMap:
            manMap[DE_SWAP_WITH] = manMap.pop('de')       # the man who took his spot takes his man
        deepLanes = {}
        # ⚠️ THE DEFENSE CALLS A REAL COVERAGE (owner, 2026-09-28: *"lets try incorporating actual NFL
        # defensive schemes"*). Every pass was one call -- man under, two deep halves -- so a caught
        # slant or seam had only the man who was beaten near it and the tail after the catch ran five
        # times the NFL's. A caller that names its coverage keeps it; otherwise the defense calls one
        # at the league's rates, drawn from the play's side stream so the choice re-deals nothing.
        if COVERAGE_CALLS_ENABLED and not defense.get('coverageType'):
            self.coverageCall = pickCoverage(_fs.sideRandom(self.field, 'coverage'))
            self.zoneCall = False
        if BLITZ_PACKAGES and 's' in self.blitzers:
            self.coverageCall = ('cover0' if self.blitzPackage == 'allOut'
                                 else BLITZ_SINGLE_HIGH.get(self.coverageCall, self.coverageCall))
        if self.varied is not None:
            coverage, deepLanes = self._threeFourCoverage(set(rushSlots or ()))
        elif self.coverageCall in NAMED_COVERAGES:
            coverage, deepLanes = self._namedCoverage(self.coverageCall, set(rushSlots or ()), manMap)
        elif self.zoneCall:
            coverage = self._coverageJobs()
        else:
            coverage = manMap
        # ⚠️ THE SPY (`field_state.Spy`, called by the defensive coach against a mobile passer, `physical_resolver._spyCall`):
        # the middle linebacker, when he is not rushing, gives up his coverage for it
        spy = None
        if defense.get('spy') and self.field.get('lb') is not None and 'lb' not in self.blitzers and 'lb' not in (rushSlots or ()):
            spy = 'lb'
            coverage = {k: v for k, v in coverage.items() if k != 'lb'}
            deepLanes = {k: v for k, v in (deepLanes or {}).items() if k != 'lb'}
        self.spy = spy
        self.field.assignObjectives(
            spy=spy,
            rush=rushSlots,
            rebalance=(_fs.OLB_SIDES + ('dl5', 'lb')) if self.varied is not None else (),
            swap=(('de', DE_SWAP_WITH) + ((self.deDropper,) if getattr(self, 'deDropper', None) else ()))
                 if getattr(self, 'deRushes', False) else (),
            routes={r['slot']: r.get('route', '') for r in self.receivers},
            coverage=coverage, deepLanes=deepLanes,
            dropDepth=dropbackDepth,
            expects=defense.get('expects'), front=defense.get('front'),
            formation=concept.get('formation'),
            checkRelease=tuple(s for s in (concept.get('checkRelease') or ())
                               if s in concept.get('receivers', {})),
            # ⚠️ A SCREEN IS NAMED BY THE PLAY (`field_state.screenCall`), 2026-09-28
            screen=concept.get('screen') if SCREEN_CALLS_ENABLED else None,
            playAction=bool(concept.get('playAction')), rollout=float(concept.get('rollout') or 0.0))
        if DEEP_SHELL and self.coverageCall in NAMED_COVERAGES:
            self._alignShell(self.coverageCall, deepLanes)      # after the front is placed: the call's shell on it
        _sb = self.field.get('s') if (BLITZ_PACKAGES and 's' in self.blitzers) else None
        if _sb is not None:
            # the blitzing safety walks down into the box before the snap, on his side of the ball
            _sb.x = self.field.los + BLITZ_SAFETY_DEPTH
            _sb.y = max(-BLITZ_SAFETY_WIDTH, min(BLITZ_SAFETY_WIDTH, _sb.y)) if abs(_sb.y) >= 1.0 else BLITZ_SAFETY_WIDTH * 0.5
            _resetDepth(_sb, self.field)
        _h = getattr(self, 'deHandedTo', None)
        _hm, _te = (self.field.get(_h), self.field.get(coverage.get(_h))) if _h else (None, None)
        if _hm is not None and _te is not None:
            # the man who takes the end's man lines up on him, as a man defender does (`DE_MAN_HANDOFF_DEPTH`)
            _hm.x, _hm.y = self.field.los + DE_MAN_HANDOFF_DEPTH, _te.y
            _resetDepth(_hm, self.field)
        _qp = getattr(self.field.get('qb'), 'playCall', None)
        if _fs.SCREEN_PRESS_OFFSET and _qp is not None:
            self.field._screenOffThePress(_qp)                    # once the corners are where they will be at the snap


    def _alignShell(self, name, deepLanes):
        """The safeties line up for the call (`DEEP_SHELL`): a deep job at its depth -- in the middle of the field if he is the
        only deep safety -- and a safety the call brings down at the rotated depth, where he is."""
        f = self.field
        deepSafeties = [s for s in ('s', 's2') if s in deepLanes]
        # ⚠️ NEVER PAST THE END LINE (the snap report, seed 20261058): from the 1 the shell put both safeties fourteen yards
        # deep -- three past the end line -- and the field pulled them back three yards in the first frame
        back = _fs.GOAL_LINE + _fs.ENDZONE_DEPTH - SHELL_END_LINE_ROOM
        if _fs.DEEP_FITS_THE_FIELD:
            back = min(back, f.los + _fs.deepRoom(f.los, _fs.DEEP_SNAP_ROOM_SHARE))   # half the room he has (`deepRoom`)
        for s in ('s', 's2'):
            a = f.get(s)
            if a is None or s in self.blitzers:
                continue
            if s in deepLanes:
                a.x = min(back, f.los + (SHELL_DEPTH_QUARTERS if name == 'cover4' else SHELL_DEPTH))
                if len(deepSafeties) == 1:
                    a.y = deepLanes[s][0]
                elif SHELL_TWO_DEEP_SPLIT and len(deepSafeties) == 2:
                    # ⚠️ TWO DEEP LINE UP OVER THEIR HALVES (owner, 2026-10-27, the SFP/PHI film Q1 10:06: *"the corner lets
                    # the receiver go, the safety doesnt come over to help and the receiver it wide open. flaw with the
                    # coverage logic or players being bad at defense?"*). Only a lone deep safety was moved across; with two
                    # deep each stayed where the FRONT had put him -- and a run front (`box`) has one in the middle and one
                    # walked down in the B gap, so Cover 2 was played with both halves from the middle of the field and the
                    # sideline half 18 yd from its safety (a square out at 16 yd, caught with him 9 yd off). Each takes the
                    # two-high width on his half's side (`field_state.TWO_HIGH_WIDTH`), off the middle of the field.
                    mid = -float(getattr(f, 'hashY', 0.0) or 0.0)
                    a.y = mid + (1.0 if deepLanes[s][0] >= 0.0 else -1.0) * _fs.TWO_HIGH_WIDTH
            else:
                a.x = min(back, f.los + SHELL_ROTATED_DEPTH)
            _resetDepth(a, f)
        if DEEP_CORNERS_OFF:
            # ⚠️ A CORNER WITH A DEEP ZONE LINES UP OFF (owner, 2026-10-18, the breakaways): pressed at a yard he had to
            # backpedal his whole third from the line and was 8-9 yards deep at the throw; the NFL's deep corners stand
            # 7-9 off and are 15 at the throw (`tools/nfl_reference/bdb2023_deep_shell.py`)
            for c in ('cb1', 'cb2'):
                a = f.get(c)
                if a is None or c not in deepLanes or c in self.blitzers:
                    continue
                a.x = min(back, max(a.x, f.los + SHELL_CORNER_DEPTH))
                _resetDepth(a, f)

    def _threeFourCoverage(self, rushing):
        """The coverage a 3-4 plays behind a varied rush: the call's jobs, worked out as though only the core rushed,
        then the underneath jobs handed to the backers who did not rush once the field is set (`field_state.rebalanceCoverage`).

        ⚠️ THE JOBS ARE THE CALL'S; WHO DOES THEM IS WHERE THEY STAND. The tables name slots (`de` on the tight end, `lb`
        on the back), which in a 4-3 are where those men line up. In a 3-4 the outside backer who rushed leaves his job to
        whoever dropped, and a job on the far side of the field goes to the man on that side, not to the slot name.
        A dropper with no job left (a five-man rush takes one) sits in a hook in front of him (`rebalanceCoverage`)."""
        f = self.field
        front, core = self.varied
        saved, self.blitzers = self.blitzers, []
        roleMan = {_COVER_BY_RECEIVER[r['slot']]: r['slot'] for r in self.receivers
                   if r['slot'] in _COVER_BY_RECEIVER and f.get(_COVER_BY_RECEIVER[r['slot']]) is not None}
        try:
            if self.coverageCall in NAMED_COVERAGES:
                coverage, lanes = self._namedCoverage(self.coverageCall, set(core) | {b for b in saved if b == 's'}, roleMan)
            elif self.zoneCall:
                coverage, lanes = self._coverageJobs(), {}
            else:
                coverage, lanes = dict(roleMan), {}
        finally:
            self.blitzers = saved
        return coverage, lanes

    def _namedCoverage(self, name, rushing, manMap):
        """({defender: receiver slot | Zone}, {defender: (laneY, laneWidth)}) for an NFL coverage.

        ⚠️ MEASURED FROM THE MIDDLE OF THE FIELD, NOT THE BALL. The engine keeps the ball at y=0 and
        moves the sidelines on a hash snap, so a flat landmark hung off the ball would put the
        boundary flat defender out of bounds; the field's middle is at -hashY.
        Whoever the call names who is rushing (a blitzer, the fifth lineman on a five-man rush) is
        simply not in coverage -- a rush costs a zone, which is why it is a gamble.
        """
        f = self.field
        mid = -float(getattr(f, 'hashY', 0.0) or 0.0)
        coverage, lanes = {}, {}
        jobs = dict(NAMED_COVERAGES[name])
        handTo = DE_MAN_HANDOFF.get(name) if (DE_MAN_TO_COVER and getattr(self, 'deRushes', False)) else None
        if BLITZ_PACKAGES and ('s' in rushing or 's' in self.blitzers) and jobs.get('s', ('',))[0] == 'deep':
            # the safety is blitzing: the second safety rolls to his deep job, and his own job underneath is the hole
            jobs['s2'] = jobs.pop('s')
            if handTo == 's2':
                handTo = 'dl5' if 'dl5' not in rushing and 'dl5' in jobs else None
        if (handTo in jobs and jobs.get('de', ('',))[0] == 'man' and handTo not in rushing
                and manMap.get(DE_SWAP_WITH, manMap.get('de')) is not None
                and handTo not in self.blitzers and f.get(handTo) is not None):
            jobs['de'], jobs[handTo] = jobs[handTo], ('man', 'te')   # the end's man goes to a cover man, his job to the lineman
            self.deHandedTo = handTo
        remap = {'de': DE_SWAP_WITH} if getattr(self, 'deRushes', False) else {}
        if remap and DE_SWAP_LINEBACKER:
            if self.deHandedTo in DE_SWAP_BACKERS:
                self.deDropper = self.deHandedTo          # a backer has his man already; the lineman plays that backer's zone
            else:
                end = f.get('de')
                free = [b for b in DE_SWAP_BACKERS if f.get(b) is not None and b not in rushing and b not in self.blitzers
                        and jobs.get(b, ('',))[0] == 'zone']
                # ...when the end has a job to hand over: a man call with no tight end out leaves him nobody, and rotating
                # then takes the backer's zone off him to give it to the lineman
                endJob = jobs.get('de', ('',))
                hasJob = endJob[0] in ('zone', 'deep') or (endJob[0] == 'man' and (len(endJob) > 1 or DE_SWAP_WITH in manMap))
                if free and end is not None and hasJob:
                    self.deDropper = min(free, key=lambda b: abs(f.get(b).y - end.y))
                    remap = {'de': self.deDropper, self.deDropper: DE_SWAP_WITH}
        for slot0, job in jobs.items():
            slot = remap.get(slot0, slot0)
            if slot in rushing or slot in self.blitzers or f.get(slot) is None:
                continue
            kind = job[0]
            if kind == 'man' and len(job) > 1:
                rcv = manMap.get(DE_SWAP_WITH, manMap.get('de'))      # the receiver the end had (`DE_MAN_HANDOFF`)
                if rcv is not None:
                    coverage[slot] = rcv
            elif kind == 'man':
                if slot0 == 'de' and DE_SWAP_WITH in manMap:
                    coverage[slot] = manMap[DE_SWAP_WITH]  # the end's man, whoever took his job
                elif slot in manMap:
                    coverage[slot] = manMap[slot]
            elif kind == 'zone':
                _k, depth, y = job
                coverage[slot] = _fs.Zone(x=f.los + depth, y=mid + y, radius=ZONE_RADIUS,
                                          label=f'{name}:{slot}')
            elif kind == 'deep':
                # (laneY, laneWidth[, home]): his lane -- whose deep men are his -- and, if apart from its middle, where
                # across the field he plays it
                lanes[slot] = (mid + job[1], job[2]) + ((mid + job[3],) if len(job) > 3 else ())
        return coverage, lanes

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


def _receiverBody(r):
    """A receiver's entry as the field reads it.

    ⚠️ THE RECEIVER'S AGILITY AND POWER NEVER REACHED THE FIELD (2026-10-01, found building diving catches: every
    receiver in a measured sample laid out at agility 80). Both builders -- the harness (`realroster_check.buildPass`)
    and the game (`initiative_resolver._concept`) -- name them `quickness` and `physicality`, the coverage model's words,
    while `FieldState.align` reads `agility` and `power`; so every route break, every collision, every layout and every
    move after the catch ran on an 80 for every receiver in the league. The same silence that hid the tight end's
    blocking and the corners' temperament."""
    out = dict(r)
    if 'agility' not in out and 'quickness' in out:
        out['agility'] = out['quickness']
    if 'power' not in out and 'physicality' in out:
        out['power'] = out['physicality']
    return out


PRESSURE_OVERRIDE = (float(_os.environ['FLOOS_PRESSURE']) if _os.environ.get('FLOOS_PRESSURE') else None)


def _stampSituation(field, sit):
    """Put the down and the first-down line on the field, for the players who run to them
    (`field_state.fieldMarks`). A play with no situation has neither.

    ⚠️ AND WHETHER THE CLOCK MATTERS (2026-09-27, light games): `clockOut` is the game's own
    judgment that the offense wants the clock stopped (`Game._isHurryUp` or a sideline call), and a
    carrier who has it gets out of bounds rather than fighting for yards in the middle
    (`field_state.clockOutAim`). The field cannot know the score or the clock; the game can."""
    field.clockOut = bool((sit or {}).get('clockOut'))
    field.finalDown = bool((sit or {}).get('finalDown'))           # the series' last snap (`field_state.mustReachMarker`)
    field.pressure = float((sit or {}).get('pressure') or 0.0)     # the game's pressure on this snap, 0-1 (`FS.clutchError`)
    if PRESSURE_OVERRIDE is not None:
        field.pressure = PRESSURE_OVERRIDE                          # a measurement's: every snap at this pressure
    if not sit or sit.get('ytg') is None:
        return
    field.down = int(sit.get('down') or 1)
    field.firstDownX = field.los + float(sit['ytg'])


def _armPowers(field, powers, glitches, context, weather=None) -> None:
    """What the game armed for this snap (`field_state.powerArmed`) and its weather (`field_state.wx`), on the field
    before anybody has the ball."""
    _fs.armWeather(field, weather)
    field.powers = {k: tuple(v) for k, v in (powers or {}).items()}
    field.glitches = dict(glitches or {})
    field.powerContext = context
    field.powersFired = []
    field.glitchFired = None


def resolveRun(offense: Dict, defense: Dict, gap: str = 'B-right', rng=None,
               concept: str = 'inside',
               yardsToEndzone: Optional[float] = None, observer=None,
               maxSeconds: float = 30.0, recorder=None, formation=None,
               hashY: Optional[float] = None, carrier: Optional[str] = None, motion: bool = False,
               reverseTo: Optional[str] = None, powers=None, glitches=None, weather=None) -> Dict:
    """Run one carry, from the snap to the whistle, on one field. `carrier` names a receiver for an end-around
    (`field_state.isEndAround`: a sweep he carries); otherwise the back has it, or the quarterback on a sneak.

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
    # ⚠️ A SITUATION RIDES ON THE PLAY when the caller drew one (`realroster_check.situation`),
    # so every harness that builds plays gets the field position and the hash without being told.
    sit = offense.get('situation') or {}
    if yardsToEndzone is None:
        yardsToEndzone = sit.get('toEndzone')
    if hashY is None:
        hashY = sit.get('hashY', 0.0)
    los = (_fs.GOAL_LINE - float(yardsToEndzone)) if yardsToEndzone is not None else PLAY_LOS
    # ⚠️ THE DEFENCE'S ATTRIBUTES WERE NEVER REACHING THE FIELD. `align` takes `defAttrs` and
    # this call never passed it, so every defender in every carry ran at the default 80 --
    # tackling, power, discipline and instinct alike. The harness has been building those
    # attributes for ten defenders and throwing them away at the door, which means no defensive
    # rating has decided anything in the run game, and any measurement of one came back inert
    # BY CONSTRUCTION. Found while checking whether `instinct` did any work: sharp and dull
    # defences measured identical to two decimals because they were the same players.
    field = _fs.FieldState(lineOfScrimmage=los, rng=rng, hashY=hashY or 0.0).align(
        offenseSpeeds=offense.get('speeds'), defenseSpeeds=defense.get('speeds'),
        attrs=offense.get('attrs'), defAttrs=defense.get('attrs'))
    _stampSituation(field, sit)
    _armPowers(field, powers, glitches, 'run', weather)
    # ⚠️ THE DEFENSE'S OWN CALL WHEN THE CALLER HAS ONE (`defense['expects']`, a guess from the
    # situation): then every defender reads the play instead of being told it, and the base call
    # is the same one a dropback gets -- man on the eligibles, four rushing. Without it the old
    # told-the-play run defense stands, for the fixtures written against it.
    _exp = defense.get('expects')
    # ⚠️ A SNEAK IS THE QUARTERBACK'S, FROM UNDER CENTRE (`field_state.QB_SNEAK`): from the gun it would be a different
    # play (a quarterback run with a read), so a sneak called from a gun or pistol set lines up in the I.
    sneak = _fs.QB_SNEAK and concept == 'sneak'
    carrier = carrier or ('qb' if sneak else 'rb')
    if sneak and _fs.formationNamed(formation) is not None and _fs.formationNamed(formation).spots.get('qb', (-1.5, 0))[0] < -2.0:
        formation = 'i'
    field.assignRunObjectives(gap=gap, carrier=carrier, concept=concept, formation=formation,
                              expects=_exp, front=defense.get('front'), motion=motion, reverseTo=reverseTo,
                              coverage=(dict(_BASE_RUN_COVERAGE) if _exp else None),
                              rush=(tuple(_fs.DEFENSE_LINE[:4]) if _exp else None))

    rb = field.get(carrier)
    if rb is None:
        return {'outcome': 'run', 'yards': 0.0, 'gap': gap, 'tackledBy': None}
    preSnap = field.runPreSnap()                 # any motion, before the snap (`field_state.PRE_SNAP_MOTION`)

    out = carryUntilDown(field, carrier, rng, maxSeconds=maxSeconds,
                         recorder=recorder, observer=observer, gap=gap)
    out['outcome'] = 'run'
    out['concept'] = concept
    out['carrier'] = carrier
    if preSnap:
        out['preSnapSeconds'] = round(preSnap, 2)
    if reverseTo and field.ballCarrier == reverseTo:
        out['carrier'] = reverseTo         # a reverse that reached him is his carry (`field_state.isReverse`)
        out['handedFrom'] = carrier
    out['formation'] = _fs.formationNamed(formation).name if formation else 'i'
    out['moveLog'] = [tuple(m) for m in (getattr(field, 'moveLog', None) or ())]    # (a report, as `_out` carries it)
    out['powersFired'] = list(getattr(field, 'powersFired', None) or ())
    out['glitchFired'] = getattr(field, 'glitchFired', None)
    return out


# ── the clock plays: a kneel and a spike ─────────────────────────────────────
# ⚠️ MEASURED, NOT DESIGNED (Big Data Bowl 2019, weeks 1-6: 114 kneels and 10 spikes,
# `tools/nfl_reference/bdb2019_spike_kneel.py`). Both are taken from under centre (1.2 and 1.46 yd deep at the snap);
# a kneel goes down 0.8 s after the snap having drifted back to 1.37 yd, a spike is thrown into the turf at 0.5 s from
# 1.51 yd; and NOBODY RUSHES either one -- in all 124 plays not one defender moved at the quarterback faster than
# 2 yd/s in the first second, and the nearest stood 2.2 yards off him when it happened. The ball is spotted where he
# goes down, which is the -1 the box score has always written.
KNEEL_SECONDS = 0.8
KNEEL_DRIFT = 0.17                     # how far back he settles before he goes down
KNEEL_WHISTLE = 0.3                    # he stays down until it is blown
SPIKE_SECONDS = 0.5
SPIKE_DRIFT = 0.05
SPIKE_FLIGHT = 0.12                    # from his hand to the turf, a yard in front of him
CLOCK_PLAY_JITTER = 0.1                # the act lands within this of its median, either way


class _Stand(_fs.Objective):
    """Stand where you are: everybody on a kneel or a spike but the man taking it."""
    def __init__(self, name):
        self.name = name

    def intent(self, a, field):
        return self.name


class _TakeTheSnap(_fs.Objective):
    """The quarterback on a clock play: settle back off the centre to his spot, then the act."""
    def __init__(self, spotX, act):
        self.spotX, self.act, self.done = spotX, act, False

    def intent(self, a, field):
        return self.act if self.done else 'take the snap'

    def target(self, a, field, at):
        return None if self.done else (self.spotX, a.y)


def _clockPlayField(offense, defense, rng, formation):
    sit = offense.get('situation') or {}
    yte = sit.get('toEndzone')
    los = (_fs.GOAL_LINE - float(yte)) if yte is not None else PLAY_LOS
    field = _fs.FieldState(lineOfScrimmage=los, rng=rng, hashY=sit.get('hashY', 0.0) or 0.0).align(
        offenseSpeeds=offense.get('speeds'), defenseSpeeds=defense.get('speeds'),
        attrs=offense.get('attrs'), defAttrs=defense.get('attrs'))
    _stampSituation(field, sit)
    _fs.formationNamed(formation).place(field, _fs.OFFENSE)
    field.moveLog = []
    for a in field.actors.values():
        a.objective = _Stand('stand' if a.side == _fs.OFFENSE else 'hold')
        a.assignment = None
    return field, los


def _runClockPlay(field, rng, act, seconds, drift, recorder):
    qb = field.get('qb')
    snapDepth = field.los - qb.x
    qb.objective = _TakeTheSnap(field.los - snapDepth - drift, act)
    if recorder is not None:
        recorder.bind(field)
        recorder.capture(field)
        recorder.mark('snap', 'qb')
    at = max(0.2, seconds + CLOCK_PLAY_JITTER * (2.0 * rng.random() - 1.0))
    while field.clock < at - 1e-9:
        field.step(min(_fs.STEP_SECONDS, at - field.clock))
        if recorder is not None:
            recorder.capture(field)
    qb.objective.done = True
    return qb


def resolveKneel(offense: Dict, defense: Dict, rng=None, recorder=None) -> Dict:
    """The quarterback takes the snap in the victory formation and goes down on one knee. The defense lets him."""
    rng = rng or _random.Random()
    field, los = _clockPlayField(offense, defense, rng, 'victory')
    qb = _runClockPlay(field, rng, 'kneel', KNEEL_SECONDS, KNEEL_DRIFT, recorder)
    qb.downFor = 1.0                       # on one knee: the Film Room draws him down
    qb.vx = qb.vy = 0.0
    field.moveLog.append(('qb', None, 'kneel'))
    field.step(KNEEL_WHISTLE)              # the whistle: a beat of him on one knee, for the tape to see
    if recorder is not None:
        recorder.capture(field)
        recorder.mark('kneel', 'qb')
    yards = qb.x - los
    return {'outcome': 'kneel', 'yards': yards, 'seconds': field.clock - KNEEL_WHISTLE, 'carrier': 'qb', 'formation': 'victory'}


def resolveSpike(offense: Dict, defense: Dict, rng=None, recorder=None, formation='pro') -> Dict:
    """The quarterback takes the snap from under centre and throws it straight into the ground: an incompletion
    on purpose, to stop the clock."""
    rng = rng or _random.Random()
    field, los = _clockPlayField(offense, defense, rng, formation)
    qb = _runClockPlay(field, rng, 'spike', SPIKE_SECONDS, SPIKE_DRIFT, recorder)
    field.giveBall(None)
    field.ball = _fs.BallInAir(frm='qb', to=None, at=(qb.x + 1.0, qb.y), seconds=SPIKE_FLIGHT, z=0.0,
                               origin=(qb.x, qb.y), z0=_fs.THROW_Z_RELEASE, total=SPIKE_FLIGHT)
    field.moveLog.append(('qb', None, 'spike'))
    if recorder is not None:
        recorder.mark('spike', 'qb')
    while field.ball is not None and field.ball.seconds > 1e-9:
        field.step(min(_fs.STEP_SECONDS, field.ball.seconds))
        if recorder is not None:
            recorder.capture(field)
    field.ball = None
    if recorder is not None:
        recorder.capture(field)
        recorder.mark('incomplete', 'qb')
    return {'outcome': 'spike', 'yards': 0.0, 'seconds': field.clock, 'formation': formation}


ARRIVAL_WINDOW_SECONDS = 0.75       # a rusher's arrival re-arms on this cadence of the play clock


class _PerWindow:
    """Which rushers have already arrived this window.

    ⚠️ TRANSITIONAL: the old per-round rule for a rusher getting home, kept in seconds. Tackles no
    longer use it -- a tackle is now contact over time (`holdCarrier`) and a defender tries again
    once he is back on his feet and reaches the carrier.
    """

    def __init__(self, field):
        self.field, self.seen, self.window = field, set(), None

    def _roll(self):
        w = int((self.field.clock + 1e-9) // ARRIVAL_WINDOW_SECONDS)
        if w != self.window:
            self.window, self.seen = w, set()

    def __contains__(self, slot):
        self._roll()
        return slot in self.seen

    def add(self, slot):
        self._roll()
        self.seen.add(slot)

    def discard(self, slot):
        self._roll()
        self.seen.discard(slot)


import os as _os
# ⚠️ A TURNOVER IS A CHANGE OF POSSESSION, NOT THE END OF THE PLAY (owner, 2026-09-30). The field decided who came
# down with an intercepted ball and then stopped, so no pick was ever returned -- light games handed the game no
# returner at all. The man who has it runs, through the same carry everyone uses (`FieldState.changePossession`).
TURNOVER_RETURNS = _os.environ.get('FLOOS_TURNOVER_RETURNS', '1') not in ('0', 'False')


def runItBack(field, slot, rng, maxSeconds=22.5, observer=None, recorder=None, startEvent='interception'):
    """The defender who has the ball runs with it until he is down, scores or goes out.

    Returns, in the ORIGINAL offense's frame: where he got it (`fromX`), where the ball ends (`spotX`), the return
    in yards toward the original offense's goal (`yards`), and whether it was a touchdown or a touchback."""
    c = field.get(slot)
    fromX = field.realX(c.x) if c is not None else field.los
    field.changePossession(slot)
    _fs.readTheTurnover(field)
    c = field.get(slot)
    x0 = c.x
    carried = carryUntilDown(field, slot, rng, maxSeconds=maxSeconds, recorder=recorder, observer=observer,
                             startX=x0, startEvent=startEvent)
    lost = bool(carried.get('possessionLost'))            # he fumbled it back to them
    td = bool(carried['touchdown'])
    spot = carried['spotReal']
    # downed in the end zone he is defending (caught there, or carried back into it): the ball comes out to the 20
    touchback = bool(carried.get('touchback')) or ((not lost) and (not td) and bool(carried.get('safety')))
    if touchback and not lost:
        spot = field.realX(_fs.OWN_GOAL + 20.0)              # the field is still in his team's frame
    return {'by': slot, 'fromX': fromX, 'spotX': spot, 'yards': 0.0 if touchback else float(fromX - spot),
            'touchdown': td and not lost, 'touchback': touchback, 'outOfBounds': bool(carried.get('outOfBounds')),
            'tackledBy': carried.get('tackledBy'), 'moves': carried.get('moves', []), 'seconds': field.clock,
            'fumble': carried.get('fumble'), 'fumbledBack': lost, 'theyScored': td and lost}


def carryUntilDown(field, carrier, rng, maxSeconds=30.0, recorder=None, observer=None,
                   gap=None, startX=None, startEvent='snap', jarrable=False):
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
                'moves': [], 'atLine': 0.0, 'seconds': field.clock, 'tackledBy': None}

    movesMade = []
    tackledBy = None
    atLine = None
    crossY = None              # where he crossed the line, across the field from the snap: the play text's lane (a report)
    field.whistle = None             # how this carry ends, set below (a fumble's carry sets its own)
    # ⚠️ THE RECORDER RIDES `onStep`, NOT `observer`. The observer fires once a ROUND (0.75s),
    # far too coarse to animate, and it is the sampling rate that produced a wrong run
    # diagnosis; `onStep` fires per SLICE, the rate the physics actually runs at. Record what
    # was computed, at the rate it was computed.
    if recorder is not None:
        recorder.bind(field)
        recorder.capture(field)
        recorder.mark(startEvent, carrier)
    # ⚠️ ONE ATTEMPT PER ENCOUNTER, RE-ARMED AFTER `ARRIVAL_WINDOW_SECONDS` OF CONTACT. This
    # was a set reset every 0.75s ROUND, so a defender who stayed on the carrier got a fresh
    # attempt each round -- a rule written in rounds. It is now the same rule in seconds, so it
    # does not change when the step does. The tackle rework replaces the single roll; until
    # then this keeps today's behaviour.
    attempted = set()
    wrappedBy = set()                # every man who got a hold on him on the way (tackle attempts, broken tackles)
    got = {}
    wentOut = False
    slid = False
    dove = False
    start = field.clock
    flippedAtStart = bool(getattr(field, 'flipped', False))
    while field.clock - start < maxSeconds - 1e-9:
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
        def _contest(before, slice_, _g=got, _a=attempted, _r=recorder):
            if _g:
                if _r is not None:
                    _r.capture(field)
                    _r.intents(field)
                return                       # the play is already over; later slices are moot
            # ⚠️ NOBODY HAS IT WHILE THE TOSS IS IN THE AIR: there is no carrier to tackle (`field_state.SWEEP_TOSS`).
            if getattr(field, 'tossInFlight', None):
                if _r is not None:
                    _r.capture(field)
                    _r.intents(field)
                return
            # a man arriving on a receiver still securing it knocks it loose when he gets there (`field_state.jarOnContact`)
            if jarrable and _fs.jarOnContact(field, rng):
                _g['jarred'] = field.catchNote['by']
                if _r is not None:
                    _r.capture(field)
                    _r.intents(field)
                return
            # ⚠️ WHOEVER HAS IT NOW. On a run that is the quarterback until the exchange.
            has = field.ballCarrier or carrier
            _c = field.get(has)
            # ⚠️ ON THE GROUND HE IS DOWN WHEN THEY TOUCH HIM (a diving catch, `field_state.DIVING_CATCH`): nobody wraps
            # a man lying there, and untouched he gets up and goes on.
            if _c is not None and _c.downFor > 0.0:
                _t = _fs.touchedOnTheGround(field, _c, before)
                if _t is not None:
                    _g['by'] = _t
                    if _r is not None:
                        _r.capture(field)
                        _r.mark('tackle', _t, on=has)
                return
            # a quarterback on a sneak lays out for the yard rather than run with it (`field_state.SNEAK_DIVES`)
            if _c is not None and not any(d.wrapping == has for d in field.side(_fs.DEFENSE)) and _fs.sneakDives(field, _c):
                _c.x = _fs.sneakDiveLanding(field, _c)
                _c.vx = _c.vy = _c.vxs = _c.vys = 0.0
                _c.downFor = max(float(getattr(_c, 'downFor', 0.0) or 0.0), _fs.DIVE_GROUND_SECONDS)
                _g['dive'] = has
                field.moveLog = getattr(field, 'moveLog', []) + [(has, None, 'dive for the line')]
                if _r is not None:
                    _r.capture(field)
                    _r.mark('dive', has)
                return
            # a quarterback about to take a hit gives himself up first (`field_state.slideNow`)
            if _c is not None and not any(d.wrapping == has for d in field.side(_fs.DEFENSE)) \
                    and not getattr(_c, 'surging', False) and _fs.slideNow(field, _c):   # a power carries him on
                _g['slide'] = has
                field.moveLog = getattr(field, 'moveLog', []) + [(has, None, 'slide')]
                if _r is not None:
                    _r.capture(field)
                    _r.mark('slide', has)
                return
            who_, move_, _when_ = _fs.contestCarrier(field, rng, before, carrierSlot=has, attempted=_a)
            for _d in field.side(_fs.DEFENSE):
                if _d.wrapping == has:
                    wrappedBy.add(_d.slot)
            if who_ is None:
                who_ = _fs.holdCarrier(field, rng, has, before, field.sliceSeconds)
            if getattr(field, 'looseBall', None) is not None:
                _g['fumble'] = has                   # the ball is out: `_afterFumble` plays it from here
                if _r is not None:
                    _r.capture(field)
                    _r.mark('fumble', has)
                return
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
        field.step(onStep=_contest)
        if observer is not None:
            observer(field, 'tick')
        # The depth he reached under his own steam, banked the moment he clears the front so
        # the box score can still separate the line from what came after it.
        # ⚠️ THE MAN WITH THE BALL, not the man it was meant for: on a run the quarterback holds
        # it until the exchange, and a loss at the mesh is his yardage.
        rb = field.get(field.ballCarrier) or rb
        if atLine is None and rb.x - los >= _fs.RUN_THROUGH_YARDS:
            atLine, crossY = rb.x - los, rb.y
        if got.get('jarred'):
            field.pendingJar = None
            return {'outcome': 'jarred', 'jarredBy': got['jarred'], 'yards': 0.0, 'seconds': field.clock}
        if got.get('fumble'):
            return _afterFumble(field, rng, los, atLine, movesMade, gap, recorder, observer,
                                maxSeconds - (field.clock - start), flippedAtStart)
        if got:
            tackledBy = got.get('by')
            slid = 'slide' in got
            dove = 'dive' in got
            break
        # ⚠️ THERE WAS NO SIDELINE. `field_state.inBounds` was DEFINED AND CALLED BY NOBODY,
        # so a run could only ever end two ways -- tackled, or a touchdown -- and that is the
        # whole reason the 15-25 yard band measured 0.0% in every experiment (owner, 2026-09-06:
        # *"in real football, most runs in the 15-25 band seem to be where the runner bounces
        # out to the sideline and gets pushed out of bounds"*). A carrier who beat the front
        # had no third way for the play to stop, so every escape ran to the end zone.
        # ⚠️ THE GOAL LINE FIRST: a man who crosses it has scored, whatever happens to his feet after.
        if rb.x >= _fs.GOAL_LINE:
            break
        if not _fs.inBounds(rb.pos, field):
            # ⚠️ AN END ZONE IS PART OF THE FIELD (owner, 2026-10-28, the MIA/VAN film Q1 4:20: *"it shows the defender
            # catching it and snaps the position of the defender wildly to the front of the endzone"*): clamped to the
            # field of play, a man out of bounds at the back of an end zone was put on the goal line, eight yards away
            rb.x, rb.y = _fs.clampToField(rb.pos, field=field, endzones=True)
            wentOut = True
            field.moveLog = getattr(field, 'moveLog', []) + [(rb.slot, None, 'outOfBounds')]
            if recorder is not None:
                recorder.mark('outOfBounds', carrier)
            break

    yards = min(rb.x, _fs.GOAL_LINE) - los
    if atLine is None:
        atLine = yards
    # ⚠️ HOW THE PLAY ENDED, SAID ONCE (2026-10-20, the film page). A tackle stops both men where they are
    # (`_bringDown`) and the whistle blows, so a film ends on a man still standing, and the page was guessing the
    # tackle from who was near him -- and missed every diving tackle, whose diver is still yards off when it lands.
    # A report only: nothing reads it back, and it rolls nothing (`tools/engine_fingerprint.py` holds it to that).
    field.whistle = {'carrier': rb.slot,
                     'how': ('touchdown' if rb.x >= _fs.GOAL_LINE else 'out of bounds' if wentOut else
                             'slide' if slid else 'dive' if dove else 'tackled' if tackledBy is not None else 'time'),
                     'by': tackledBy,
                     'hands': sorted(d.slot for d in field.side(_fs.DEFENSE) if d.wrapping == rb.slot)}
    if recorder is not None:
        recorder.capture(field)
        recorder.mark('whistle', carrier, yards=round(float(yards), 1))
    # ⚠️ WHETHER HE WENT OUT IS PART OF THE RESULT (2026-09-27, light games): the game stops the
    # clock on it, and the carry knew and never said -- every run and catch read as in bounds.
    end = min(rb.x, _fs.GOAL_LINE)
    return {'outcome': 'carry', 'yards': float(yards), 'gap': gap, 'crossY': crossY, 'endY': rb.y,
            'afterContact': float(yards - atLine), 'moves': movesMade,
            'atLine': float(atLine), 'seconds': field.clock, 'tackledBy': tackledBy,
            'wrappedBy': sorted(wrappedBy),
            'outOfBounds': wentOut, 'slid': slid,
            # ⚠️ WHERE THE BALL ENDS AND WHO HAS IT, relative to the team carrying when this carry began. With no
            # fumble that is always him; `_afterFumble` fills these in when the ball changed hands on the way.
            'fumble': None, 'possessionLost': False, 'spotReal': field.realX(end),
            'touchdown': rb.x >= _fs.GOAL_LINE, 'safety': rb.x <= _fs.OWN_GOAL, 'touchback': False}


LOOSE_BALL_MAX_SECONDS = 8.0     # a ball nobody gets to in this long is dead where it lies (a guard, not a rule)


def _afterFumble(field, rng, los, atLine, moves, gap, recorder, observer, remaining, flippedAtStart):
    """The ball is on the ground: play it until somebody has it or it is out, then finish the play from there.

    ⚠️ THE RULES THAT DECIDE WHERE IT ENDS. Out of bounds it stays with the team that fumbled, and a ball fumbled
    FORWARD out of bounds comes back to where it came out -- nobody gains by fumbling -- unless it went out through
    the end zone they were attacking, which is a touchback to the other side; out behind their own goal line is a
    safety. Fallen on, the play is over where he is: in the fumbling team's own end zone that is a safety if they
    have it and a touchdown if the other side does, and the other side falling on it in its own end zone is a
    touchback. Scooped, the man who has it runs -- a teammate straight on, an opponent after the field turns round
    (`FieldState.changePossession`) -- and he can fumble too."""
    fum = dict(getattr(field, 'fumble', None) or {})
    fum['yards'] = float(min(fum.get('x', los), _fs.GOAL_LINE) - los)
    box = []

    def _loose(before, slice_):
        if box:
            return
        r = _fs.looseBallStep(field, field.sliceSeconds)
        if recorder is not None:
            recorder.capture(field)
        if r is not None:
            box.append(r)

    t0 = field.clock
    while not box and field.clock - t0 < LOOSE_BALL_MAX_SECONDS:
        field.step(onStep=_loose)
        if observer is not None:
            observer(field, 'loose ball')
    kind, slot = box[0] if box else ('out', None)
    ball = field.looseBall
    bx = ball.x if ball is not None else fum.get('x', los)
    by_ = ball.y if ball is not None else fum.get('y', 0.0)
    field.looseBall = None
    fum['recovery'], fum['recoveredBy'] = kind, slot
    if getattr(field, 'fumble', None) is not None:
        field.fumble.update(recovery=kind, recoveredBy=slot)      # for anyone watching (the Film Room tape)
    fum['ballAt'], fum['looseSeconds'] = (bx, by_), field.clock - t0
    if recorder is not None:
        recorder.mark('recovery' if slot else 'fumble out', slot or fum.get('by'))
    base = {'outcome': 'carry', 'yards': fum['yards'], 'gap': gap, 'afterContact': float(fum['yards'] - (atLine or 0.0)),
            'moves': moves, 'atLine': float(atLine if atLine is not None else fum['yards']), 'tackledBy': fum.get('forcedBy'),
            'outOfBounds': kind == 'out', 'slid': False, 'fumble': fum}

    def finish(spotX, lostNow, td=False, safety=False, touchback=False):
        out = dict(base)
        out.update(seconds=field.clock, spotReal=field.realX(spotX),
                   possessionLost=(bool(getattr(field, 'flipped', False)) != flippedAtStart) != lostNow,
                   touchdown=td, safety=safety, touchback=touchback)
        return out

    if slot is None:
        if bx >= _fs.GOAL_LINE:
            return finish(_fs.GOAL_LINE - 20.0, True, touchback=True)
        if bx <= _fs.OWN_GOAL:
            return finish(_fs.OWN_GOAL, False, safety=True)
        return finish(min(bx, fum.get('x', bx)), False)
    a = field.get(slot)
    same = a.side == fum.get('side')
    if kind == 'fell':
        x = a.x
        if same:
            res = finish(min(x, _fs.GOAL_LINE), False, td=x >= _fs.GOAL_LINE, safety=x <= _fs.OWN_GOAL)
        elif x >= _fs.GOAL_LINE:
            res = finish(_fs.GOAL_LINE - 20.0, True, touchback=True)
        else:
            res = finish(max(x, _fs.OWN_GOAL), True, td=x <= _fs.OWN_GOAL)
        film = getattr(field, 'onCarryStep', None) if FILM_AFTER_WHISTLE > 0.0 else None   # the tape's hook (`export.Tape`)
        if film is not None or (recorder is not None and FILM_AFTER_WHISTLE > 0.0):
            # ⚠️ FILM ONLY: HE HAS IT (owner, 2026-10-23, the MON/SEA film, Q2 11:18: *"the runner fumbled and the defense
            # recovered, but there's nothing that shows the defense picking up the ball, it just stays on the ground"*). The
            # play ends the moment he falls on it, so the last frame showed a loose ball beside a man on the ground; one more
            # frame puts it in his hands. The result is already decided above.
            field.giveBall(slot)
            if film is not None:
                film(field)
            if recorder is not None:
                recorder.capture(field)
        return res
    if same:
        field.giveBall(slot)
        field.assignCarryObjectives(slot, returning=True)
    else:
        field.changePossession(slot)
    a = field.get(slot)
    rest = carryUntilDown(field, slot, rng, maxSeconds=max(1.0, remaining), recorder=recorder, observer=observer,
                          startX=a.x, startEvent='recovery')
    out = dict(base)
    out.update(seconds=rest['seconds'], spotReal=rest['spotReal'], outOfBounds=rest['outOfBounds'],
               tackledBy=rest.get('tackledBy'),
               possessionLost=bool(getattr(field, 'flipped', False)) != flippedAtStart,
               touchdown=rest['touchdown'], safety=rest['safety'], touchback=rest['touchback'])
    fum['returnYards'] = float(rest['yards'])
    fum['then'] = rest.get('fumble')
    return out


def resolve(offense: Dict, defense: Dict, concept: Dict, dropbackDepth: float,
            rng=None, maxSeconds: float = 30.0, observer=None,
            yardsToEndzone: Optional[float] = None, hashY: Optional[float] = None,
            powers=None, glitches=None, weather=None) -> Dict:
    """Run one dropback until the play ends. `powers` / `glitches`: what the game armed on the field this snap
    (`field_state.powerArmed`); the result says what fired (`powersFired`, `glitchFired`).

    ⚠️ THE PLAY IS UNBOUNDED AND ENDS WHEN IT DOES (owner) — `maxSeconds` is a runaway
    GUARD far above any real play, not a design cap. The free-agency draft's 100-round valve
    is the precedent: it exists to stop a spin, not to limit the draft.

    `observer(state, label)` is called once per round and once at the end, for anything that
    wants to watch rather than take part — the play viewer, a trace. It must never change
    the play: it is handed the live state because copying one every round is wasteful, and
    the contract is read-only.
    """
    rng = rng or _random
    if SCREEN_THROW_BAR and concept.get('screen') and 'throwBar' not in concept:
        # ⚠️ A SCREEN IS THROWN TO HIM UNLESS HE IS COVERED (owner, 2026-10-18, the back screen). Judged by what it is worth
        # a ball caught three yards behind the line lost to giving up the down, and with the rush let past him on purpose
        # the back read as covered: 22% of back screens thrown away a second after he was out, 9% sacked waiting on him.
        # A screen's worth is what its wall makes after the catch; it is a window call, and the window is wide.
        concept = dict(concept, throwBar=SCREEN_THROW_BAR)
    if SCREEN_PATIENCE and concept.get('screen'):
        # ...and he waits on him: one read's patience threw a back screen away on the read clock before the back was out
        # and looked at -- 46 of 81 throwaways never looked at him. Until the rush makes him, the screen is the play.
        concept = dict(concept, patience=max(int(concept.get('patience') or 1), SCREEN_PATIENCE))
    sit = concept.get('situation') or {}
    if yardsToEndzone is None:
        yardsToEndzone = sit.get('toEndzone')
    if hashY is None:
        hashY = sit.get('hashY', 0.0)
    st = PlayState(offense, defense, concept, dropbackDepth, rng,
                   yardsToEndzone=yardsToEndzone, hashY=hashY)
    _stampSituation(st.field, sit)
    _armPowers(st.field, powers, glitches, 'pass', weather)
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
    # ⚠️ THE PLAY RUNS ON THE CLOCK, NOT IN ROUNDS (stage 3 of retiring the turn economy). The
    # field advances one physics step at a time; the quarterback reads on HIS clock -- from the
    # moment his own objective says he is set at depth, one read every `readSecondsFor(qb)`.
    # It used to be one read per 0.75s round after `ceil` rounds of drop, so every passer in the
    # league read at one tempo and the drop was rounded up to the next beat.
    readSecs = readSecondsFor(st.qb)
    arrivals = _PerWindow(st.field)
    st._arrivals = arrivals                 # the throwing motion keeps counting arrivals in the same window
    setAt, decided = None, 0
    waited, lastNow = 0.0, None
    nextReadAt = None    # `DROPBACK_V2`: when his next read is due, on the clock from the snap
    hold = None          # (receiver, openness, forced, release time) -- he has picked his man
    scrambleBeat = 0     # decisions he has made on the move
    steppedUp = False    # he has decided whether to climb as he left the pocket
    laneLookAt = -1.0    # when he last looked for a lane through the line while climbing
    start = st.field.clock
    if concept.get('playAction') and _fs.PLAY_ACTION and _fs.DROPBACK_V2:
        # his back is to the field through the fake: his first read is a reaction after he turns round, or when it was due
        # anyway (the fake is part of his drop, not in front of it -- stacked, it cost 0.7 s: thrown at 4.17 s against 3.46)
        _react = float(getattr(st.field.get('qb'), 'reaction', _fs.REACTION_SECONDS) or _fs.REACTION_SECONDS)
        nextReadAt = start + max(readSecs, _fs.PLAY_ACTION_SECONDS + _react)
    while st.field.clock - start < maxSeconds - 1e-9:
        if PASSER_EYES_ON_READS and hold is None:
            _eyesOnRead(st, concept, decided)          # his eyes on the read he is working, from the snap
        _box = {}
        st.field.step(onStep=_pocketContest(st, rng, _box) if PHYSICAL_SACKS else None)
        st.now = st.field.clock
        if observer is not None:
            observer(st, f'{st.now:.2f}s')
        if _box:
            return _finishSack(st, _box, rng)

        _arrived, _disrupting = _fieldRush(st)
        if _disrupting:
            st.pressured = True
        if _arrived is not None and _arrived not in arrivals:
            arrivals.add(_arrived)
            st.pressures += 1
            if PHYSICAL_SACKS:
                st.pressuredNow = True
            elif not _survivesPressure(st, _rusherRating(st, _arrived), rng):
                # ⚠️ WAS HE THROWING? Holding a timed throw (`hold`), the last moments before the release are the
                # windup -- the ball cocked in one hand -- and the very last are his arm coming forward, which is a
                # pass by rule: the ball comes out incomplete, not a sack (`QB_ARM_FORWARD_SECONDS`).
                toRelease = (hold[3] - st.now) if (hold is not None and not THROW_MOTION) else None
                if toRelease is not None and 0.0 <= toRelease <= _fs.QB_ARM_FORWARD_SECONDS:
                    st.outcome, st.hitAsHeThrew = 'incomplete', _arrived
                    return _out(st)
                windup = toRelease is not None and toRelease <= _fs.QB_WINDUP_SECONDS
                st.outcome, st.sackedBy = 'sack', _arrived
                if _fs.stripOnSack(st.field, st.field.get('qb'), st.field.get(_arrived), windup=windup):
                    carried = _afterFumble(st.field, rng, st.field.los, None, [], None, None,
                                           (lambda _f, label: observer(st, label)) if observer else None,
                                           10.0, False)
                    st.carry = {k: carried.get(k) for k in ('fumble', 'possessionLost', 'spotReal',
                                                            'touchdown', 'safety', 'touchback')}
                    st.now = st.field.clock
                return _out(st)

        if PHYSICAL_SACKS and _qbWrapped(st):
            continue                              # somebody has hold of him: he is fighting it, not throwing

        # ⚠️ HE HAS DECIDED, AND HE IS WAITING ON THE ROUTE (owner, 2026-09-23: timing routes are
        # run with the receiver's back to the ball, and it is thrown to arrive as he turns). The
        # rush keeps coming while he holds it -- that is the price of the timing -- and a pocket
        # that caves in makes him let it go early, on a ball the receiver may never see.
        if hold is not None:
            # ⚠️ WHAT HE DOES WHEN THE POCKET CAVES IN WHILE HE WAITS IS HIS CALL, not a rule
            # that lets it go early (owner, 2026-09-23). He escapes if he backs himself to --
            # and then the timing is gone, the receivers are off their routes, and it is a
            # scramble -- throws it away if he will not, or stands in and takes the hit.
            want = _passerWant(st)
            if want == 'escape':
                hold = None
            elif want == 'away' and not _justRolled(st):
                # ⚠️ HE DOES NOT LET THE HELD BALL GO EARLY (owner, 2026-09-23) -- the man he is
                # waiting on has his back turned. But an OUTLET who is out and open is a dump,
                # not a throwaway; only with nobody there does it go out of bounds.
                alt = _bestLookSoFar(st, concept, max(1, st.round))
                _ok = (alt[0] is not None and (alt[2] >= (concept.get('throwBar') or _windowHeTakes(st)) if _byWindow(concept)
                                               else _worthThrowing(st, alt[0], alt[2], False)))
                if (_ok and alt[0] is not hold[0]
                        and alt[0]['slot'] in (concept.get('checkRelease') or ())):
                    st.target, st.openness, st.forced = alt[0], alt[1], False
                    return _resolveThrow(st, alt[0], alt[1], rng)
                done = _throwItAway(st, hold[1], 'checkHold')
                if done is not None:
                    return done
                hold = None
                continue
            else:
                # ⚠️ HE WATCHES THE ROUTE WHILE HE WAITS. A receiver the coverage slows breaks
                # late, and a release fixed at the read would leave on the original schedule and
                # beat him to the turn -- measured, one square-out's turn slid 0.34s during the
                # hold. He throws on the break he sees, so the release is re-timed every step.
                again = _onTimeRelease(st, hold[0])
                if again is not None:
                    hold = hold[:3] + (again,)
                if st.now + 1e-9 >= hold[3] - (THROW_MOTION_SECONDS if THROW_MOTION else 0.0):
                    st.target, st.openness, st.forced = hold[0], hold[1], hold[2]
                    return _resolveThrow(st, hold[0], hold[1], rng)
                continue

        _qb = st.field.get('qb')
        _obj = _fs.liveObjective(_qb) if _qb is not None else None
        if setAt is None and (not isinstance(_obj, _fs.Passer) or _obj._set(_qb, st.field)):
            setAt = st.now
        held = 0.0 if setAt is None else st.now - setAt
        if _obj is not None and hasattr(_obj, 'held'):
            _obj.held = held
        if isinstance(_obj, _fs.Passer) and _obj.scrambling:
            # ⚠️ STEP UP AND RUN (owner, 2026-09-28). The moment he decides to leave the pocket he has
            # two ways out, and rolling to the edge was the only one: measured against 443 NFL
            # scrambles in the Big Data Bowl tracking, about half are tucked INSIDE the tackles --
            # the rush comes round the edges, he climbs into the lane it leaves and runs through it.
            # Same test as a run from outside the pocket: the room in front of him against how much
            # room he needs. No room in front and he rolls out as before.
            # ⚠️ IT IS TWO MOVES: CLIMB, THEN RUN. Tucked the instant a lane showed, he ran from a
            # standstill seven yards deep at 2.4s into a lane that closed before he got there -- the
            # median step-up LOST yards (-0.6, p10 -8.4). Waiting a full read to decide got him sacked
            # on 40% of them instead. What a quarterback does is climb: with the rush coming off the
            # edges and the pocket in front of him clear he steps up into it, still a passer, and from
            # there -- at his own reaction time, not a read -- he runs if a lane through the line
            # opens. With the pocket in front of him closed (pressure up the middle) he rolls out.
            if STEP_UP_AND_RUN and not steppedUp:
                steppedUp = True
                if not _outsideTheBox(st.field, _qb) and _pocketAheadClear(st.field, _qb):
                    _obj.steppingUp = True
                    _qb.heldTarget = None
            # ⚠️ HE SEES THE LANE FROM THE TOP OF HIS CLIMB, NOT FROM THE BOTTOM OF HIS DROP. Checked
            # the instant he left the pocket, he "ran through a lane" from ten yards deep -- traced,
            # tucked at the top of the drop, then weaved and stopped against his own line.
            climbed = _qb.x >= st.field.los - _fs.SCRAMBLE_THROW_DEPTH - 2.0 * _fs.BODY_RADIUS
            if (getattr(_obj, 'steppingUp', False) and climbed
                    and st.now - laneLookAt >= max(0.05, _qb.reaction)):
                laneLookAt = st.now
                if _laneThroughTheLine(st.field, _qb):
                    return _tuckAndRun(st, rng)
            # ⚠️ ON THE MOVE HE DECIDES ON HIS OWN CLOCK, from the moment he left the pocket.
            if (_fs.DROPBACK_V2 and not st.busy(st.now) and _obj.ranOut(_qb, st.field)
                    and st.now - laneLookAt >= max(0.05, _qb.reaction)):
                # ⚠️ RUN DOWN ON THE MOVE, HE DECIDES ON HIS REACTION, NOT ON HIS NEXT READ (`DROPBACK_V2`). Deciding once
                # a read's length (~0.75 s) a chased scrambler was caught between decisions, and he tucked it only outside
                # the tackles with 5-10 yards of room: tucked runs were 0.3% of dropbacks, and 36-61% of scrambles ended in
                # a sack. NFL scrambles (BDB 2023, 744): run 39%, complete 22%, incomplete 31%, sack 6.5%, INT 2%.
                # ⚠️ AN OPEN MAN OR ROOM TO RUN IS TAKEN AT ONCE; GIVING UP THE DOWN WAITS UNTIL HE HAS RUN. He escapes
                # BECAUSE he is out of time, so a decision that could also throw it away fired one reaction after he left,
                # from where he started (0% outside the tackles, 4-5 yards of room); making the whole decision wait let
                # the chaser catch him instead (36% of scrambles sacked).
                laneLookAt = st.now
                ran = st.now - float(_obj.scrambleAt or st.now) >= 2.0 * max(0.05, _qb.reaction)
                done = _runDownDecision(st, _qb, _obj, concept, rng, mayGiveUp=ran)
                if done is not None:
                    return done
            beat = int((st.now - _obj.scrambleAt + 1e-9) // readSecs)
            if beat < 1 or beat == scrambleBeat or st.busy(st.now):
                continue
            scrambleBeat = beat
            done = _scrambleDecision(st, _qb, _obj, concept, rng)
            if done is not None:
                return done
            continue
        if setAt is None:
            continue
        # ⚠️ A READ TAKES TIME: the answer to his first read arrives one read AFTER he sets,
        # not the instant he does. Deciding at the set point had him letting it go about a
        # second early -- sacks fell 12.5% -> 1.8% and pressure 51% -> 24% on that alone. The
        # old loop got this right by accident, reading "the round after the drop".
        # ⚠️ A READ WAITS FOR THE ROUTE (owner, 2026-09-27, play 1005: the tight end *"running up the
        # seam and pretty open"* and the passer dumping it off). On a quick drop he set almost at
        # once, so his first read landed at 0.81s on a stick route 2.5 yards off the ball -- judged
        # "not open" before he had broken -- and the read was spent by the time he came open. A read
        # is a question about a man who has shown his route: while the man he is on has not reached
        # his break, the clock toward his next read does not run.
        step = 0.0 if lastNow is None else st.now - lastNow
        lastNow = st.now
        if (_fs.DROPBACK_V2 and isinstance(_obj, _fs.Passer) and not st.busy(st.now)
                and _obj.pressured(_qb, st.field)):
            # ⚠️ THE POCKET HAS RUN OUT AND HE ANSWERS NOW, NOT AT HIS NEXT READ (`DROPBACK_V2`). His want says
            # 'hold' while a step still buys him time; past that he answers in order.
            _w = _obj.desire(_qb, st.field)
            if _w != 'hold':
                done = _answerTheRush(st, _qb, _obj, concept, rng, decided, _w)
                if done is not None:
                    return done
                if _obj.scrambling:
                    continue
        if _fs.DROPBACK_V2:
            # ⚠️ THE READS RUN ON THE SNAP AND THE ROUTES, NOT ON HIS SET (`DROPBACK_V2`). His eyes are on his first
            # read from the snap; a read is answered once its time has come -- a read's length after the snap, or
            # after the read before it -- and the man has shown his route, and he can throw it only from the top of
            # his drop (the `setAt` gate above). On the set clock a drop timed to the routes started every decision
            # late: sacks 19.6% with `QB_DROP_TIMED` on.
            if nextReadAt is None:
                nextReadAt = start + readSecs
            if st.now + 1e-9 < nextReadAt or st.busy(st.now):
                continue
            _press = _obj.ranOut(_qb, st.field) if isinstance(_obj, _fs.Passer) else False
            if READ_WAITS_FOR_BREAK and not _press and not _hasShownRoute(st, concept, decided + 1):
                continue                          # the man he is on has not shown his route yet
            readCheckpoint = decided + 1
            nextReadAt = st.now + readSecs
            decided = readCheckpoint
            st.round = readCheckpoint
            st.pressuredNow = _press
            if isinstance(_obj, _fs.Passer):
                _obj.answered = True
        else:
            if READ_WAITS_FOR_BREAK and not st.pressuredNow:
                nxt = int((held - waited + 1e-9) // readSecs)
                if nxt >= 1 and nxt != decided and not _hasShownRoute(st, concept, nxt):
                    waited += step
            readCheckpoint = int((held - waited + 1e-9) // readSecs)
            if readCheckpoint < 1 or readCheckpoint == decided or st.busy(st.now):
                continue
            decided = readCheckpoint
            st.round = readCheckpoint
            _felt = _fs.pocketRead(st.field, _qb, rng)
            st.pressuredNow = _felt is not None and _felt <= _fs.POCKET_PANIC_SECONDS
        best, bestOpen, bestSeen = _read(st, concept, readCheckpoint)
        if DEEP_SHOT and not st.pressuredNow:
            shot = _deepShot(st, _qb, rng)
            if shot is not None:
                _r, _o = shot
                st.target, st.openness, st.forced = _r, _o, False
                st.deepShot = True
                return _resolveThrow(st, _r, _o, rng)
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
        if _byWindow(concept):
            # ⚠️ THE WINDOW BAR -- the live rule while `THROW_BY_VALUE` is off, and always for a
            # fixture that names its own bar, so the suites written against it still test it.
            forced = st.pressuredNow or readCheckpoint >= _patience(concept)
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
            _want = _passerWant(st)
            if _want == 'away' and bestSeen < _bar:
                # ⚠️ GETTING RID OF IT IS NOT THE SAME AS THROWING IT AWAY. A passer who has to
                # unload it dumps it to whoever he has seen open -- the outlet above all -- and only
                # throws it out of bounds when there is nobody. This tested only the man he happened
                # to be on at that beat, so the throwaway came first on 155 of 160 of them (measured
                # 2026-09-25, real rosters) with a released back sitting open underneath.
                alt = _bestLookSoFar(st, concept, readCheckpoint)
                if alt[0] is not None and alt[2] >= _bar:
                    best, bestOpen, bestSeen = alt
            if _want == 'away' and bestSeen < _bar and not _justRolled(st):
                done = _throwItAway(st, bestOpen, 'readAway')
                if done is not None:
                    return done
                continue
            # ⚠️ HE HAS JUST DECIDED TO LEAVE THE POCKET: nothing is thrown from it this beat, forced
            # or not. The scramble takes it from here.
            if _want == 'escape' and bestSeen < _bar:
                continue
            if bestSeen < _bar and forced and _fs.PASSER_DICE:
                # ⚠️ PRESSURED WITH NOBODY OPEN, HE CAN TAKE OFF (`field_state.PASSER_DICE`). Forcing it or throwing it
                # away were the only answers in the pocket -- a run had to start with leaving it -- so a third of his
                # throws were forced (complete 51%) and 0.2% of dropbacks were scrambles (NFL 4.6%). A roll on the room
                # straight up through the line over the room he wants (`_runBar`), as on the move.
                _qa = st.field.get('qb')
                if _qa is not None and st.field.ballCarrier == 'qb' and st.field.ball is None:
                    if rng.random() < POCKET_RUN_ODDS * _runOdds(st.field, _qa):
                        return _tuckAndRun(st, rng)
            if bestSeen < _bar and forced:
                best, bestOpen, bestSeen = _bestLookSoFar(st, concept, readCheckpoint)
                if FORCED_THROW_BY_VALUE and best is not None and not _worthThrowing(st, best, bestSeen, False):
                    done = _throwItAway(st, bestOpen, 'forcedNotWorth')
                    if done is not None:
                        return done
                    continue
            if best is not None and (bestSeen >= _bar or forced):
                # ⚠️ THE THROW IS NOT THE END OF THE PLAY. Ball flight is its own ticks,
                # the defence reacts during them, and a catch hands off into pursuit.
                release = _onTimeRelease(st, best)
                if release is not None and release > st.now + 1e-9:
                    hold = (best, bestOpen, bestSeen < _bar, release)
                    continue
                st.target, st.openness = best, bestOpen
                st.forced = bestSeen < _bar
                return _resolveThrow(st, best, bestOpen, rng)
            if readCheckpoint >= _patience(concept) + 1:
                done = _throwItAway(st, bestOpen, 'outOfReads')
                if done is not None:
                    return done
                continue
            if best is not None and bestSeen < _bar and not forced:
                _pumpFake(st, best)            # covered, and more reads to come: an owner may pump at him
            continue
        # ⚠️ THE THROW IS A VALUE DECISION (2026-09-25). The bar he used to compare a window
        # against (`WINDOW_AT_NEUTRAL`) was a number swept until the throwaway rate looked
        # right, against a read that turned out to be optimistic by 0.8 yards -- so correcting
        # the read made every passer in the league hold the ball too long. A throw is now worth
        # what it is worth (`_throwValue`): he takes the man in front of him if that beats an
        # ordinary read while he still has reads and a clean pocket, and otherwise takes the
        # best look he has had if it beats giving up the down.
        holding = not st.pressuredNow and readCheckpoint < _patience(concept)
        _want = _passerWant(st)
        if best is not None and _worthThrowing(st, best, bestSeen, holding):
            choice = (best, bestOpen, False)
        else:
            if _want == 'escape':
                continue                     # he backs himself to leave the pocket
            if holding and _want != 'away':
                continue                     # another read is worth more than this one
            alt = _bestLookSoFar(st, concept, readCheckpoint)
            if alt[0] is None or not _worthThrowing(st, alt[0], alt[2], False):
                if _want == 'stand' or _justRolled(st):
                    continue                 # a reckless passer stands in and takes it; a rolling one is still running
                done = _throwItAway(st, bestOpen, 'nothingWorth')
                if done is not None:
                    return done
                continue
            choice = (alt[0], alt[1], True)
        rcv, op, wasForced = choice
        release = _onTimeRelease(st, rcv)
        if release is not None and release > st.now + 1e-9:
            hold = (rcv, op, wasForced, release)
            continue
        st.target, st.openness, st.forced = rcv, op, wasForced
        return _resolveThrow(st, rcv, op, rng)
    st.outcome, st.throwawayWhy = 'throwaway', 'loopEnd'
    return _out(st)


SCRAMBLE_ACROSS_YARDS = 5.0      # how far back across his own line of travel a passer on the run will throw
PASSER_ROLLS_FROM_PRESSURE = _os.environ.get('FLOOS_PASSER_ROLLS', '1') not in ('0', 'False')   # (`_answerTheRush`)


def _justRolled(st) -> bool:
    """⚠️ ROLLING, HE DOES NOT GIVE UP THE DOWN BEFORE HE HAS RUN -- the scramble's rule (`_runDownDecision`,
    `mayGiveUp`): two of his reactions into the roll. Answering as in the pocket, a passer flushed into a roll threw it away
    a yard into it (pressure drill: four of six early rushes)."""
    qb = st.field.get('qb') if getattr(st, 'field', None) is not None else None
    job = getattr(qb, 'objective', None) if qb is not None else None
    if job is None or not getattr(job, 'rolling', 0.0) or getattr(job, 'scrambling', False):
        return False
    return st.now - float(job.rollAt or 0.0) < 2.0 * max(0.05, float(getattr(qb, 'reaction', 0.3) or 0.3))


def _throwableOnTheRun(st, qb, slot) -> bool:
    """Is this a throw a passer on the move makes at all.

    ⚠️ NOT BACK ACROSS THE FIELD, AND NOT BEHIND THE LINE (owner, 2026-09-24, viewer play 1012:
    *"running towards the sideline and then throwing across the field to a receiver behind the
    LOS"*). Measured on that play: the passer rolling right at 7.4 yards a second threw 19 yards
    back across the field to a catch point 2.6 yards behind the line. On the run a quarterback
    throws to the side he is rolling to or downfield of him -- a ball thrown back against his
    momentum floats, and one caught behind the line gains nothing a scramble would not. Both are
    the first things a quarterback is coached out of.
    """
    fld = st.field
    r = fld.get(slot)
    if r is None:
        return False
    catch, _secs, _flight = _timedCatch(fld, r, qb, slot, motion=(THROW_MOTION_SECONDS if THROW_MOTION else 0.0))
    if catch[0] < fld.los:
        return False
    vy = getattr(qb, 'vys', 0.0)
    if abs(vy) > 1.0 and (catch[1] - qb.y) * (1.0 if vy > 0 else -1.0) < -SCRAMBLE_ACROSS_YARDS:
        return False
    return True


def _scrambleDecision(st, qb, passer, concept, rng):
    """One decision on the move: throw to whoever has come open, tuck it, or give up the down.

    ⚠️ ALL THREE ARE HIS ATTRIBUTES (owner, 2026-09-23). He throws only to a man he sees open --
    he is scanning the whole field now, not a progression, because the progression was built on
    routes that are over. He runs when there is room in front of him, and how much room he needs
    is his speed, his agility and his nerve. He throws it away when he has extended it as long as
    he is willing to, and a disciplined passer is willing for less time than a reckless one.
    Returns the play's result, or None to keep scrambling.
    """
    best, bestOpen, bestSeen, bestScore = None, -1.0, -1e9, -1e9
    for r in st.receivers:
        if not _throwableOnTheRun(st, qb, r['slot']):
            continue
        o = _fieldOpenness(st, r['slot'])
        if o is None:
            continue
        seen = _seenOpenness(st, o, r['slot'])
        score = seen if _byWindow(concept) else _throwValue(st, r, seen)
        if best is None or score > bestScore:
            best, bestOpen, bestSeen, bestScore = r, o, seen, score
    # ⚠️ ON THE MOVE, THROWING BEATS EXTENDING ONLY IF IT BEATS AN ORDINARY LOOK -- the same value
    # decision as the pocket. A fixture with its own bar keeps the window rule.
    if _byWindow(concept):
        clears = best is not None and bestSeen >= (concept.get('throwBar') or _windowHeTakes(st))
    else:
        clears = best is not None and bestScore >= THROW_HOLD_VALUE
    if clears:
        st.target, st.openness, st.forced = best, bestOpen, False
        st.pressuredNow = True             # he is throwing on the run
        return _resolveThrow(st, best, bestOpen, rng)
    if _fs.PASSER_DICE:
        # ⚠️ RUN OR KEEP EXTENDING IS A ROLL (`field_state.PASSER_DICE`): the room in front of him -- outside the tackles,
        # or straight up through the line -- over the room he wants (`_runBar`), soft by `SCRAMBLE_RUN_TEMP` yards
        if rng.random() < _runOdds(st.field, qb):
            return _tuckAndRun(st, rng)
    elif _outsideTheBox(st.field, qb) and _daylight(st.field, qb) >= _runBar(qb):
        return _tuckAndRun(st, rng)
    disc = max(0.0, min(1.0, (_fs.experienced(qb, getattr(qb, 'discipline', 80.0)) - 60.0) / 40.0))
    patience = (_fs.SCRAMBLE_PATIENCE_MIN
                + (_fs.SCRAMBLE_PATIENCE_MAX - _fs.SCRAMBLE_PATIENCE_MIN) * (1.0 - disc))
    if st.now - passer.scrambleAt >= patience:
        # out of patience: the best man if he beats giving up the down, otherwise out of bounds
        # ⚠️ WHICHEVER WAY HE READS (owner, 2026-11-02, the PHI/STL film Q2 12:02: *"the QB rolls out and throws the ball
        # away, but where they ended up there was no pressure ... it doesnt seem like they even tried"*). The window rule
        # (`_byWindow`) only ever threw a man who cleared his pocket window, so out of patience it gave up the down
        # whatever was open: traced, the nearest rusher 7.5 yd off and his receiver 29.8 open (seen 23.9, under the ~27 bar),
        # thrown away. Out of patience the question is the one the value rule asks -- is the throw worth more than the
        # throwaway -- so he asks it of the same man by value (`_throwValue`) however he reads.
        worth = bestScore if not _byWindow(concept) else (
            _throwValue(st, best, bestSeen) if (best is not None and SCRAMBLE_GIVES_UP_BY_VALUE) else -1.0)
        if best is not None and worth >= 0.0:
            st.target, st.openness, st.forced = best, bestOpen, True
            st.pressuredNow = True
            return _resolveThrow(st, best, bestOpen, rng)
        return _throwItAway(st, bestOpen, 'scramblePatience')
    return None


SCRAMBLE_GIVES_UP_BY_VALUE = _os.environ.get('FLOOS_SCRAMBLE_BY_VALUE', '1') not in ('0', 'False')   # (`_scrambleDecision`)
RUN_DOWN_FORCES = _os.environ.get('FLOOS_RUN_DOWN_FORCES', '0') not in ('0', 'False')
RUN_DOWN_WINDOW_SHARE = float(_os.environ.get('FLOOS_RUN_DOWN_SHARE', '0.5'))   # ...of his own window, under the window rule


def _runDownDecision(st, qb, passer, concept, rng, mayGiveUp=True):
    """`DROPBACK_V2`: a scrambler out of time -- the chaser will be on him before he could look again and throw. In
    order: a man who is open, a run into ground in front of him (inside the tackles or out), the ball away, and only with
    none of those the sack. Returns the play's result, or None to keep going."""
    best, bestOpen, bestSeen, bestScore = None, -1.0, -1e9, -1e9
    for r in st.receivers:
        if not _throwableOnTheRun(st, qb, r['slot']):
            continue
        o = _fieldOpenness(st, r['slot'])
        if o is None:
            continue
        seen = _seenOpenness(st, o, r['slot'])
        score = seen if _byWindow(concept) else _throwValue(st, r, seen)
        if best is None or score > bestScore:
            best, bestOpen, bestSeen, bestScore = r, o, seen, score
    clears = best is not None and (bestSeen >= (concept.get('throwBar') or _windowHeTakes(st)) if _byWindow(concept)
                                   else bestScore >= THROW_HOLD_VALUE)
    if clears:
        st.target, st.openness, st.forced = best, bestOpen, False
        st.pressuredNow = True
        return _resolveThrow(st, best, bestOpen, rng)
    # the ground in front of him, inside the tackles or out: the minimum room a run wants (`SCRAMBLE_DAYLIGHT_MIN`)
    if _fs.PASSER_DICE:
        # ⚠️ PAST THE LINE (`_runOdds`): read from his feet, a scrambler six yards deep with four of room ran into a sack
        if rng.random() < _runOdds(st.field, qb):
            return _tuckAndRun(st, rng)
    elif _daylight(st.field, qb) >= _fs.SCRAMBLE_DAYLIGHT_MIN or _groundStraightUp(st.field, qb) >= _fs.SCRAMBLE_DAYLIGHT_MIN:
        return _tuckAndRun(st, rng)
    if not mayGiveUp:
        return None                      # he keeps running before he gives up the down
    # the best man if he beats giving up the down, as out of patience (`_scrambleDecision`), before out of bounds
    if RUN_DOWN_FORCES and best is not None and (
            bestSeen >= RUN_DOWN_WINDOW_SHARE * (concept.get('throwBar') or _windowHeTakes(st)) if _byWindow(concept)
            else bestScore >= 0.0):
        st.target, st.openness, st.forced = best, bestOpen, True
        st.pressuredNow = True
        return _resolveThrow(st, best, bestOpen, rng)
    return _throwItAway(st, bestOpen, 'scrambleGiveUp')


# ⚠️ NO THROWING IT AWAY FROM THE POCKET (owner, 2026-10-26: *"on throwaways, the QB isn't allowed to throw the ball away
# from the pocket, they have to attempt to target a receiver and just throw it short to them. if they cant do that then they
# need to escape the pocket before they are allowed to just throw it away"*). Intentional grounding: inside the tackle box
# (`_outsideTheBox`) a passer giving up the down throws it at a man out on a route, into the ground short of him where no
# defender can get to it; outside the box he may throw it out of bounds. With nobody he can put it in front of, he cannot
# give it up from the pocket at all -- he leaves it (the scramble takes over) or stands in.
GROUNDING = _os.environ.get('FLOOS_GROUNDING', '1') not in ('0', 'False')
GROUNDING_SHORT = 1.5            # yards short of him it goes into the ground
GROUNDING_CLEAR = 2.0            # ...with no defender this close to where it lands


def _groundingSpot(st, clear=None):
    """Where a passer in the pocket can put a throwaway: short of the nearest man out on a route, with no defender near
    where it comes down. None if there is nobody."""
    fld = st.field
    qb = fld.get('qb') if fld is not None else None
    if qb is None:
        return None
    best = None
    for m in fld.side(_fs.OFFENSE):
        # a man on a route, or the back on his checkdown, released or still in protection: an eligible receiver in the
        # area, ready for a pass or not (owner, 2026-10-27: *"the RB can still be a target for a throwaway spike even if
        # they arent ready, but not for a purposeful checkdown pass"*)
        if m.slot == 'qb' or not (isinstance(_fs.liveObjective(m), _fs.RunRoute) or isinstance(m.objective, _fs.CheckRelease)):
            continue
        d = _math.hypot(m.x - qb.x, m.y - qb.y)
        if d <= GROUNDING_SHORT + 1.0:
            continue
        k = (d - GROUNDING_SHORT) / d
        spot = (qb.x + (m.x - qb.x) * k, qb.y + (m.y - qb.y) * k)
        if any(_math.hypot(o.x - spot[0], o.y - spot[1]) < (GROUNDING_CLEAR if clear is None else clear) for o in fld.side(_fs.DEFENSE)):
            continue
        if best is None or d < best[0]:
            best = (d, spot, m.slot)
    return (best[1], best[2]) if best is not None else None


def _throwItAway(st, openness, why):
    """He gives up the down -- if the rules let him from where he is (`GROUNDING`). Returns the play's result, or None if
    he may not: then he is told to leave the pocket (`Passer.scrambling`) and the play goes on."""
    st.awayAt = None
    fld = st.field
    qb = fld.get('qb') if fld is not None else None
    if GROUNDING and qb is not None and not _outsideTheBox(fld, qb):
        spot = _groundingSpot(st)
        # ⚠️ ...BUT NOT WITH A SAFETY BEHIND HIM (owner, 2026-11-28: *"they need to do everything they can to avoid a safety,
        # including throwing the ball away"*). With nobody he can legally ground it at he was sent to scramble round his own
        # end zone; backed up he throws it at his nearest man whatever is near him, or out of bounds if there is nobody.
        if spot is None and _fs.sackDanger(qb) >= _fs.BACKED_UP_AWAY:
            spot = _groundingSpot(st, clear=0.0)
            if spot is None:
                st.outcome, st.openness, st.throwawayWhy = 'throwaway', openness, why + 'BackedUp'
                return _out(st)
        if spot is None:
            job = _fs.liveObjective(qb)
            if isinstance(job, _fs.Passer) and not job.scrambling:
                job.scrambling, job.scrambleAt = True, float(st.now)
            return None
        st.awayAt = spot
    st.outcome, st.openness, st.throwawayWhy = 'throwaway', openness, why
    return _out(st)


def _outsideTheBox(fld, qb) -> bool:
    """Has he scrambled out of the pocket -- outside the tackles' outside shoulders."""
    box = max(abs(_fs.OFFENSE_ALIGNMENT[s][1]) for s in _fs.OFFENSE_LINE) + _fs.BODY_RADIUS
    return abs(qb.y) > box


def _daylight(fld, qb) -> float:
    """Yards to the nearest free defender in front of him -- the room he would be running into.

    ⚠️ IN FRONT, NOT AROUND. A rusher chasing him out of the pocket is behind him, and he is
    running away from that man; what decides a run is whether anybody is waiting upfield.
    """
    best = 99.0
    for d in fld.side(_fs.DEFENSE):
        # ⚠️ A BLOCKED MAN IS STILL A BODY IN HIS WAY (2026-09-28). Skipping engaged defenders let him
        # tuck it into a lane with a blocked end standing in it: at the tuck ours had a median 4.0
        # yards of room counting every defender in front of him, a real scrambler 8.1 (Big Data Bowl
        # tracking, 443 scrambles). The man being blocked cannot chase him, but he can still be run into.
        if d.engagedWith is not None and not TUCK_COUNTS_BLOCKED:
            continue
        dx, dy = d.x - qb.x, d.y - qb.y
        n = _fs._field.distance(qb.pos, d.pos)
        if n < 1e-6 or dx / n < _fs.SCRAMBLE_DAYLIGHT_CONE:
            continue
        best = min(best, n)
    return best


def _groundStraightUp(fld, qb, degrees=None) -> float:
    """Yards UPFIELD he makes before anybody can meet him, on the best heading through the line.

    ⚠️ A LANE IS A GAP BETWEEN BLOCKS, AND IT IS RARELY DEAD AHEAD. Scored only straight up, a blocked
    pair always sat somewhere on that line and no quarterback ever stepped up and ran (0 of 28
    scrambles). He looks through the line within `STEP_UP_LANE_DEGREES` of straight, and the yards
    that count are the ones toward the line, not across it.

    ⚠️ THE SAME QUESTION THE OPEN-FIELD READ ASKS (`field_state._steerForGround`), asked of one
    heading. A corridor check looked only straight ahead, so a free end closing from a yard and a half
    to the side never entered it: traced, the quarterback climbed into that man's path and tucked it
    with him a yard away. A free defender closes at his speed, a blocked one is a body and arms in the
    way, and his own men are bodies too -- running up his center's back is no lane either.
    """
    vc = max(1.0, _fs._field.yardsPerSecond(float(getattr(qb, 'speed', 80.0))))
    men = []
    for m in fld.actors.values():
        if m is qb:
            continue
        if m.side == _fs.OFFENSE and m.x <= qb.x:
            continue                                      # behind him: not in his way
        reach = _fs.tacklerReach(m)
        if m.side == _fs.OFFENSE:
            vd, reach = 0.0, 2.0 * _fs.BODY_RADIUS
        elif m.engagedWith is not None:
            vd = 0.0
        else:
            vd = _fs._field.yardsPerSecond(float(getattr(m, 'speed', 80.0)))
            if SCRAMBLE_READ_REACTS:
                reach = _fs.reactsReach(m, qb, vd, reach)   # he has to see him go first (`field_state.reactsReach`)
        men.append((m.x, m.y, vd, reach))
    best = 0.0
    steps = 6
    fan = STEP_UP_LANE_DEGREES if degrees is None else degrees
    for k in range(-steps, steps + 1):
        th = _math.radians(fan * k / steps)
        ux, uy = _math.cos(th), _math.sin(th)
        t = 99.0
        for mx, my, vd, reach in men:
            tc = _fs._contactTime(qb.x - mx, qb.y - my, ux, uy, vc, vd, reach)
            if tc is not None and tc < t:
                t = tc
        best = max(best, ux * vc * t)
    return best


def _pressureFromTheEdge(fld, qb) -> bool:
    """Is the rusher he feels coming round the edge -- level with him or behind -- rather than in front.

    ⚠️ STEP UP AGAINST THE EDGE, GET OUT AGAINST THE MIDDLE. That is the read, and without it he
    climbed straight into an unblocked man coming at him from the front: 11 of 13 step-ups ended in a
    sack. The man is the one closing on him soonest, on the same clock `pocketRead` feels.
    """
    worst, soon = None, 1e9
    for d in fld.side(_fs.DEFENSE):
        if d.engagedWith is not None:
            continue
        dx, dy = qb.x - d.x, qb.y - d.y
        gap = _math.hypot(dx, dy)
        if gap < 1e-6:
            return False
        closing = ((d.vxs - qb.vxs) * dx + (d.vys - qb.vys) * dy) / gap
        if closing <= 0.2:
            continue
        if gap / closing < soon:
            worst, soon = d, gap / closing
    return worst is None or worst.x <= qb.x + 2.0 * _fs.BODY_RADIUS


def _pocketAheadClear(fld, qb) -> bool:
    """Can he climb: the rush is off the edge, and straight up carries him to a throwing depth before
    anybody meets him."""
    top = fld.los - _fs.SCRAMBLE_THROW_DEPTH
    return (qb.x < top and _pressureFromTheEdge(fld, qb)
            and _groundStraightUp(fld, qb) >= top - qb.x)


def _laneThroughTheLine(fld, qb) -> bool:
    """Is there a lane straight up through the line, with room past it.

    ⚠️ A LANE IS A GAP IN THE LINE, NOT OPEN FIELD. `_daylight` asks for the nearest defender anywhere
    in a 45-degree cone, which is the right question once he is outside and the wrong one in the
    pocket: there the nearest man in that cone is always a blocked lineman at the line of scrimmage,
    off to one side, so nobody ever stepped up and ran. The lane is the ground straight ahead: through
    the line, with the room he needs waiting on the far side of it.
    """
    # ⚠️ HIS ROOM IS MEASURED FROM HIM, as it is outside the pocket (`_daylight`) -- asking for it to
    # start past the line wanted ~12 clear yards and no quarterback ever had them. It must at least
    # carry him through the line.
    return _groundStraightUp(fld, qb) >= max(_runBar(qb), fld.los - qb.x + 1.0)


def _runOdds(fld, qb) -> float:
    """The odds he takes off now (`field_state.PASSER_DICE`): on the yards he would make PAST THE LINE before anybody meets
    him -- the room straight up through the line (or round the edge, once outside the tackles) less how far behind the
    line he is -- over the gain he wants (`_runBar`, read as yards past the line), soft by `SCRAMBLE_RUN_TEMP`.
    ⚠️ PAST THE LINE, NOT FROM WHERE HE STANDS: read from his feet, 3.9 yd of room six yards deep sent him off to be
    caught behind the line -- 55 of 94 tucks ended as sacks."""
    if EDGE_RUN_CLOSES and _outsideTheBox(fld, qb):
        # ⚠️ ROUND THE EDGE THE DEFENSE CLOSES TOO (owner, 2026-10-17, the bootleg's sacks). Outside the tackles the room
        # was `_daylight` -- the distance to the nearest man in front, as if he stood still: from nine yards deep on a
        # bootleg it read 11.1 yards, so he took off 97% of the time, and 45 of 208 tucks were run out of bounds behind
        # the line. The same read as through the line -- the yards upfield before anybody can meet him, every man closing
        # at his speed -- on a fan wide enough to take the edge (`EDGE_LANE_DEGREES`).
        room = _groundStraightUp(fld, qb, EDGE_LANE_DEGREES)
    else:
        room = max(_daylight(fld, qb) if _outsideTheBox(fld, qb) else 0.0, _groundStraightUp(fld, qb))
    gain = room - max(0.0, fld.los - qb.x)
    z = (gain - _runBar(qb) * SCRAMBLE_GAIN_SHARE) / SCRAMBLE_RUN_TEMP
    return 1.0 / (1.0 + _math.exp(-max(-30.0, min(30.0, z))))


def _runBar(qb) -> float:
    """The room he wants in front of him before he tucks it: less the faster and bolder he is."""
    mobility = max(0.0, min(1.0, ((float(getattr(qb, 'speed', 80.0))
                                   + float(getattr(qb, 'agility', 80.0))) / 2.0 - 60.0) / 40.0))
    will = 0.6 * mobility + 0.4 * _fs.flairOf(qb)
    return (_fs.SCRAMBLE_DAYLIGHT_MAX
            - (_fs.SCRAMBLE_DAYLIGHT_MAX - _fs.SCRAMBLE_DAYLIGHT_MIN) * will)


SCRAMBLE_BEHIND_THE_LINE_IS_A_SACK = True


def _tuckAndRun(st, rng):
    """He tucks it and runs: a carrier like any other, on the same field and the same loop."""
    fld = st.field
    fld.assignCarryObjectives('qb', plaster=True)
    _obs = getattr(st, '_observer', None)
    _fs.surgeIfArmed(fld, 'qb', 'scramble')     # his power: he breaks loose (`field_state.powerArmed`)
    carried = carryUntilDown(fld, 'qb', rng, maxSeconds=22.5, startX=fld.los,
                             startEvent='scramble',
                             observer=(lambda _f, label: _obs(st, label)) if _obs else None)
    st.outcome = 'scramble'
    st.outOfBounds = bool(carried.get('outOfBounds'))
    st.slid = bool(carried.get('slid'))
    st.rushYards = float(carried['yards'])
    st.endY = carried.get('endY')
    st.tackleSeconds = float(carried.get('seconds', 0.0))
    st.tackledBy = carried.get('tackledBy')
    st.carrierMoves = carried.get('moves', [])
    if SCRAMBLE_BEHIND_THE_LINE_IS_A_SACK and st.rushYards < 0.0 and not carried.get('fumble'):
        # ⚠️ DOWN BEHIND THE LINE ON A PASS PLAY IS A SACK, SCRAMBLE OR NOT (owner, 2026-10-05: *"are we counting
        # scrambles that end with the QB being tackled behind the LOS as sacks? if not they should be"*). The NFL's own
        # scoring: a passer brought down, run out of bounds or giving himself up behind the line is sacked, whether or
        # not he left the pocket first. The play is unchanged; only what it is called.
        st.outcome, st.sackedBy = 'sack', st.tackledBy
    return _out(st)


def _onTimeRelease(state, receiver):
    """When to let it go so it arrives as a timing receiver turns to it, or None to throw now.

    ⚠️ THE RELEASE IS TIMED TO THE ROUTE, NOT TO THE READ. Deciding who gets the ball and when it
    leaves the hand are two different moments on a timing route: a quarterback who has made his
    read before the break waits for it, so the ball lands just after the receiver has come out
    of it and got his head round. Measured before this existed, 18% of timing throws landed
    before the receiver could have seen them.
    """
    # ⚠️ A DESIGNED ROLLOUT THROWS FROM ITS LAUNCH POINT (`Passer.rollDesigned`, `launched`): he reads on the way and
    # holds the ball until he has planted there -- unless a man has run him down, and then it goes on the run.
    _q = state.field.get('qb') if getattr(state, 'field', None) is not None else None
    _j = getattr(_q, 'objective', None) if _q is not None else None
    if (_j is not None and getattr(_j, 'rollDesigned', False) and getattr(_j, 'rolling', 0.0)
            and not getattr(_j, 'chased', False) and not getattr(_j, 'scrambling', False)
            and (not getattr(_j, 'launched', False)
                 or (not _fs.ROLL_ON_THE_MOVE and _math.hypot(_q.vxs, _q.vys) > ROLLOUT_SET_SHARE * THROW_STEP_PACE))):
        # not there yet, or not planted: ask again next step (past the motion, so the held ball does not go now)
        return state.now + _fs.STEP_SECONDS + (THROW_MOTION_SECONDS if THROW_MOTION else 0.0)
    fld = getattr(state, 'field', None)
    r = fld.get(receiver['slot']) if fld is not None else None
    job = _fs.liveObjective(r) if r is not None else None
    qb = fld.get('qb') if fld is not None else None
    if not isinstance(job, _fs.RunRoute) or qb is None:
        return None
    _catch, arrive, flight = _timedCatch(fld, r, qb, receiver['slot'])
    onTime = fld.clock + arrive - flight
    if PASSER_THROWS_THE_STOP and job.stopsAtBreak() and job.isTiming():
        # ⚠️ A STOP ROUTE IS THROWN AS HE PLANTS, ON A BALL THAT MEETS HIM AS HE TURNS (2026-10-12, release timing). The
        # release was "arrival as he comes round, less the fastest flight" -- a hard, flat ball held until a beat after
        # his stop (hitch +0.2 s, curl +0.3, comeback +0.2, stick +0.7). The NFL's passers let a hitch go as he plants,
        # a median 0.2 s before his stop (`bdb2026_release_timing`), on a ball in the air 1.0 s where the engine's took
        # 0.7: it is on its way when he turns, and it arrives when he has (`_resolveThrow` hangs a timing ball until he
        # is ready). Released `PASSER_STOP_LEAD` before his stop, never on a ball longer than `PASSER_STOP_MAX_FLIGHT`.
        brokeAt = job.brokeOn
        if brokeAt is None:
            _pos, brokeAt = job._ghost(r, fld, 4.0, untilBreak=True)
        if brokeAt is not None:
            ready = fld.clock + arrive
            early = max(brokeAt - PASSER_STOP_LEAD, ready - PASSER_STOP_MAX_FLIGHT)
            return max(fld.clock, min(onTime, early))
    return onTime


LEAD_SOLVE_PASSES = 8             # a runaway guard; it settles in three or four
# ⚠️ HE THROWS HIS MAN OPEN: A BALL INTO A TIGHT WINDOW GOES TO THE RECEIVER'S FAR SIDE (2026-10-06). The aim was the
# receiver's projected path and nothing else, so where the defender stood never entered it -- and an under-led ball
# lands behind the receiver, which is where a trailing defender is. Measured at the arrival (`tools/nfl_reference/
# bdb_window.py`), windows under 2 yards: NFL passers put the ball on the side AWAY from the nearest defender 63% of
# the time (75% of completions); the sim put it there 33% (22% under a yard), and picked those windows at more than
# twice the NFL rate while throwing into them exactly as often. When a defender can get to the ball before it arrives,
# the passer aims at the receiver's far hand -- his body and his arms on the side the defender comes from -- and his
# anticipation error still applies on top of it.
PLACE_AWAY = _os.environ.get('FLOOS_PLACE_AWAY', '1') not in ('0', 'False')
SCREEN_TO_THE_SPOT = _os.environ.get('FLOOS_SCREEN_TO_SPOT', '1') not in ('0', 'False')   # a screen is thrown to its spot
# ⚠️ NO PASS HANGS LONGER THAN A 45-DEGREE THROW OVER ITS DISTANCE (owner, 2026-10-24, seed 146 Q1 4:47: *"the ball basically
# looks like it goes straight up in the air"*). A timing ball waits in the air for the man to turn (`timingWait`), and
# nothing bounded the wait: answering the rush, the passer threw an RB screen while the back was still drifting out to
# sell it, 2.27 s from setting up, and the ball was asked to hang 2.32 s over 3.7 yards -- where a 45-degree throw is up
# 0.83 s (`maxHangSeconds`, past which he "is not lofting it, he is punting it") -- so it went up nearly vertically and
# came down where the back set. A man who cannot be ready within any real flight is not thrown a timing ball: he is led as
# he runs, like any receiver on the move. And whatever the solve says, the ball never hangs past the 45-degree bound.
THROW_HANG_CAPPED = _os.environ.get('FLOOS_THROW_HANG_CAPPED', '1') not in ('0', 'False')
# ⚠️ HIS ARM IS HOW FAR AND HOW HARD HE CAN THROW IT, AND THE BALL USED TO IGNORE IT (owner, 2026-11-26: *"arm strength
# should also be what enables a QB to throw farther"*). `field_state.releaseSpeed` is his fastest ball, but the flight was
# solved for the aim BEFORE placement, carry error and the miss moved the landing spot, and the ball then flew whatever
# speed reached the new spot in the old time: in the throwing machine every arm's ball left ~1.5 yd/s over its own ceiling,
# and on film a 69 arm threw a screen at 25.6 yd/s against his 21.6. Past his range `solveThrow` returned a 45-degree
# hang and the ball still arrived, so a weak arm completed bombs a strong one would. Now the ball as it leaves his hand is
# held to his arm (`releaseSpeed` x `throwPower`): never faster than he can throw it, and never past the farthest it
# carries (`field_state.armReach`); a throw beyond that comes down short on the line of the throw, at his range.
ARM_LIMITS_THROW = _os.environ.get('FLOOS_ARM_LIMITS_THROW', '1') not in ('0', 'False')


def _heldToArm(passer, frm, land, secs, z1):
    """The throw as his arm can make it: `(land, secs, short)`. No faster than his fastest ball, and if `land` is beyond
    the farthest that ball carries, brought back along the throw to where it comes down."""
    v = _fs.releaseSpeed(float(getattr(passer, 'armStrength', 80.0))) * float(getattr(passer, 'throwPower', 1.0) or 1.0)
    dz = float(z1) - _fs.THROW_Z_RELEASE
    dx, dy = land[0] - frm[0], land[1] - frm[1]
    d = _math.hypot(dx, dy)
    if d < 1e-6:
        return land, secs, False
    if _fs.THROW_ZIP and secs > 1e-6:
        # ⚠️ SHORT OF SPEED, THE ZIP COMES UP SHORT; IT IS NOT LOFTED TO THE SPOT (owner, 2026-12-08: *"they still try for
        # the zip throw but they dont get enough speed on it to actually get it there"*). The throw he meant is the flight
        # he chose (`secs` over `d`); if his arm and legs (`throwPower`) do not have the speed for it, it leaves at the angle
        # he meant with what he has, and comes down where that takes it. It used to stretch the flight until the ball still
        # landed on the spot: the floater.
        g = _fs.GRAVITY_YPSS
        vx, vz = d / secs, (dz + 0.5 * g * secs * secs) / secs
        need = _math.hypot(vx, vz)
        if need <= v + 1e-6:
            return land, secs, False
        th = _math.atan2(vz, vx)
        vz2 = v * _math.sin(th)
        disc = vz2 * vz2 - 2.0 * g * dz
        if disc < 0.0:
            disc = vz2 * vz2 + 2.0 * g * _fs.THROW_Z_RELEASE          # never back up to the catch height: to the ground
        t = (vz2 + _math.sqrt(max(0.0, disc))) / g
        reach = max(0.5, v * _math.cos(th) * t)
        if reach >= d - 0.25:
            return land, secs, False
        return ((frm[0] + dx / d * reach, frm[1] + dy / d * reach), t, True)
    th = _fs.flattestAngle(d, v, dz)
    if th is not None:
        return land, max(secs, _fs.flightAt(d, th, dz)), False
    reach, th = _fs.armReach(v, dz)
    reach = max(0.5, reach)
    return ((frm[0] + dx / d * reach, frm[1] + dy / d * reach), reach / max(1e-6, v * _math.cos(th)), True)


# ⚠️ AND HE KNOWS HIS OWN RANGE (owner, 2026-11-26: *"yes the QB should know his own range"*). With the ball held to his arm
# a man beyond it can only be thrown a ball that comes down short of him, and a quarterback does not read a man he cannot
# reach: a catch point past the farthest his ball carries stepping into it (`throwPower` 1, arriving at the chest) is not a
# read (`_fieldOpenness`, `_quickWindow` return None, as for a back still in protection), and not a deep shot. Off with
# `ARM_LIMITS_THROW`.
ARM_KNOWS_RANGE = _os.environ.get('FLOOS_ARM_KNOWS_RANGE', '1') not in ('0', 'False')


def _beyondHisArm(qb, catch) -> bool:
    """Whether this catch point is past the farthest he can throw it."""
    if not (ARM_LIMITS_THROW and ARM_KNOWS_RANGE) or qb is None:
        return False
    reach = _fs.armReach(_fs.releaseSpeed(float(getattr(qb, 'armStrength', 80.0))),
                         _fs.THROW_Z_CHEST - _fs.THROW_Z_RELEASE)[0]
    return _math.hypot(catch[0] - qb.x, catch[1] - qb.y) > reach
PLACE_LOG = None                  # a list to record each throw's placement read into (measurement only)
LEAD_SOLVE_YARDS = 0.1            # the catch point has stopped moving


def _timedCatch(fld, r, qb, slot, motion=0.0):
    """(catch point, seconds until the ball arrives, seconds of flight) for a throw to `r`.

    ⚠️ `motion` IS THE THROW HE HAS NOT STARTED YET (`THROW_MOTION`). Read at the decision, the ball leaves a windup
    later, and judging the window as if it left now gave him a free extra look: the man who had just broken open was more
    open by the time it arrived, and completions rose five points (64.4 -> 69.6). A passer throws a man open -- he judges
    where the window will be when the ball gets there, motion included. At the release itself the motion is spent: 0.

    ⚠️ ONE ANSWER FOR THE READ AND THE RELEASE. A tracked ball is thrown now and led so he runs
    under it: the lead and the flight are solved together. A timing ball arrives as he turns
    (`RunRoute.readyAt`), so it may leave the hand after the read -- and the read has to judge
    the window at that arrival, not at the moment it was made.
    """
    frm = (qb.x, qb.y)
    job = _fs.liveObjective(r)
    if isinstance(job, _fs.RunRoute) and job.isTiming():
        wait = max(0.0, job.readyAt(r, fld) - fld.clock)
        arrive, flight = max(wait, motion), 0.0
        catch = _projectedCatch(fld, r, arrive)
        for _ in range(LEAD_SOLVE_PASSES):
            flight = _fs.chooseFlight(qb, frm, catch, None, field=fld, skip=('qb', slot))
            arrive = max(motion + flight, wait)
            nxt = _projectedCatch(fld, r, arrive)
            done = _math.hypot(nxt[0] - catch[0], nxt[1] - catch[1]) < LEAD_SOLVE_YARDS
            catch = nxt
            if done:
                break
        return catch, arrive, flight
    # ⚠️ SOLVED TO AGREEMENT, NOT FOR TWO PASSES (2026-09-26). A longer lead needs a longer flight
    # which needs a longer lead; the fixed point closes by the receiver's speed over the ball's
    # (~0.35) per pass, so two passes left a 20-yard go led ~1.3 yards short -- and once receivers
    # ran their routes at full speed, the man braked from 8.6 to 1.1 yd/s to wait for the ball
    # and the coverage caught him. Iterated until the catch point stops moving.
    # ⚠️ AND THE FLIGHT IS THE FASTEST BALL HE CAN GET THERE, NOT "HOWEVER LONG THE MAN NEEDS".
    # `chooseFlight` with a receiver takes the longer of the two -- but the aiming point is
    # itself where the man will BE after that flight, so for a receiver running a line every
    # flight time is self-consistent (longer flight, further lead, longer need) and the solve
    # drifted up to the maximum hang: a 15-yard lead thrown with 3.0s of air, the coverage given
    # three seconds to close and the receiver braking under it. Leading a runner is the intercept
    # problem -- the earliest ball that clears the traffic -- which is `chooseFlight` with no
    # receiver. "How long he needs" belongs only to a FIXED spot, which is the timing branch above.
    catch, secs = _projectedCatch(fld, r, motion) if motion > 0.0 else (r.x, r.y), 0.0
    for _ in range(LEAD_SOLVE_PASSES):
        secs = _fs.chooseFlight(qb, frm, catch, None, field=fld, skip=('qb', slot))
        nxt = _projectedCatch(fld, r, motion + secs)
        done = _math.hypot(nxt[0] - catch[0], nxt[1] - catch[1]) < LEAD_SOLVE_YARDS
        catch = nxt
        if done:
            break
    secs = _fs.chooseFlight(qb, frm, catch, None, field=fld, skip=('qb', slot))
    return catch, motion + secs, secs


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
        if not isinstance(_fs.liveObjective(d), _fs.RushPasser):   # the live job, through any read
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
        if gap <= DISRUPT_YARDS:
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


# ⚠️ A FORCED THROW HAS TO BEAT THROWING IT AWAY (owner, 2026-10-06: *"intereceptions and sacks are what i'm most worried
# about keeping from getting too high"*). Out of time or out of reads with nobody clearing his bar, he threw to his best
# look whatever it was: forced throws were 24% of throws and picked 6.7% (the picked ones read at 6, a defender standing
# on the catch), against 3.1% for an NFL throw under pressure, while the throws he CHOSE were picked 2.3% (NFL clean
# throws 2.2%). The engine already prices a throw against giving up the down (`_worthThrowing`, in expected points off
# the NFL table, his discipline deciding what a pick costs him); a forced throw now has to pass it, or he throws it away
# -- he still gets rid of it, so this is a throwaway, never a sack.
# ⚠️ OFF, AND WHY (2026-10-06). Paired over 3,000 dropbacks it took throwaways 3.9 -> 6.5% of dropbacks and removed NOT
# ONE interception (2.9% of dropbacks either way). The gate prices what he SEES, and on the forced throws that were
# picked his own projection read the window at 6 (a defender on the catch) while he saw 18 -- the same as the throws
# that were caught (16 -> 18) -- so it turned away throws that were caught 78% of the time and kept the picks. The read
# error (`READ_BLINDNESS`, one gaussian on the window) is the same for every defender, and 91% of the men who made the
# pick were in his clear view at the release. Turn this on once a man he can see is read as what he is.
FORCED_THROW_BY_VALUE = _os.environ.get('FLOOS_FORCED_VALUE', '0') not in ('0', 'False')
# ⚠️ OFF, AND WHY (2026-10-29). Out of time, judged by value instead of the window bar: throwaways 7.8 -> 2.5% of attempts
# (NFL 4.1) and interceptions 3.31 -> 4.35% (2.3), pressured throws picked 4.6 -> 7.2% -- on the regenerated table too.
# In expected points nearly any throw beats giving up the down, even a tight deep ball picked 15% of the time, so a
# passer maximising it throws everything. What the value cannot see is that a pressured throw misses far more often than
# an unpressured one in the NFL (26% uncatchable with the passer hit against ~10% here): fix that and revisit.
# ⚠️ ON (owner, 2026-10-30: *"yes turn it on"*). Once a defender had to see a ball to pick it (`field_state.ballInEyes`)
# interceptions sat at 1.36%, and the forced throws it brings back mostly no longer land on a man who cannot see them.
# 3 seeds x 60, off -> on: INT 1.36 -> 1.68% (NFL 2.3), throwaways 7.8 -> 2.9% of attempts (4.1), sacks 6.0 -> 6.9% (7.0),
# completion 63.5 -> 66.2 (65), Y/A 7.09 -> 7.36 (7.1), breakups 13.4 -> 14.8% (9.6), TDs 943 -> 933.
AWAY_BY_VALUE = _os.environ.get('FLOOS_AWAY_BY_VALUE', '1') not in ('0', 'False')   # (`_answerTheRush`)


def _answerTheRush(st, qb, passer, concept, rng, decided, want):
    """`DROPBACK_V2`: the pocket has run out and no step buys him time. He answers in order -- the best man he has seen,
    if he is open enough to throw to; the escape, if there is ground to escape into (`Passer._desireV2` said so); the
    ball away, once he has had a look ('away'); otherwise he stands in and his next read forces it ('stand').
    Returns the play's result, or None to play on."""
    st.pressuredNow = True
    bar = concept.get('throwBar') or _windowHeTakes(st)
    alt = _bestLookSoFar(st, concept, max(1, decided)) if decided >= 1 else (None, -1.0, -1e9)
    if alt[0] is not None and (alt[2] >= bar if _byWindow(concept) else _worthThrowing(st, alt[0], alt[2], False)):
        st.target, st.openness, st.forced = alt[0], alt[1], False
        return _resolveThrow(st, alt[0], alt[1], rng)
    if want in ('away', 'stand'):
        # ⚠️ OUT OF TIME HE GLANCES AT EVERYBODY HE CAN SEE BEFORE HE GIVES UP THE DOWN (`DROPBACK_V2`). His best look so
        # far is only the reads he has answered, and 113 of 123 throwaways came after ONE read -- the outlet and the hot
        # read never looked at. Off his progression now, any man in his view who is open enough gets it (not forced);
        # failing that, the reckless passer forces it to the best of them below and the disciplined one throws it away.
        qbA = st.field.get('qb')
        glance = None
        for r in _screenTargets(st, concept):
            m = st.field.get(r['slot'])
            if m is None or qbA is None or not _fs.canSee(qbA, m):
                continue
            o = _fieldOpenness(st, r['slot'])
            if o is None:
                continue
            seen = _seenOpenness(st, o, r['slot'])
            if glance is None or seen > glance[2]:
                glance = (r, o, seen)
        if glance is not None:
            ok = glance[2] >= bar if _byWindow(concept) else _worthThrowing(st, glance[0], glance[2], False)
            if not ok and want == 'away' and AWAY_BY_VALUE:
                # ⚠️ OUT OF TIME, THE QUESTION IS WHETHER IT BEATS GIVING UP THE DOWN, NOT WHETHER THE WINDOW CLEARS HIS BAR
                # (owner, 2026-10-29: *"lets look at the tuck/throw decision"*). The bar (`_windowHeTakes`) is the one he
                # holds a clean pocket to while he can wait for a better read; with the pocket gone the alternative is the
                # throwaway, which is `_worthThrowing`'s own question -- and the scramble's (`_scrambleDecision`, out of
                # patience). Measured at 201 pocket throwaways: every one had a man worth throwing to, a median 1.56
                # points over the throwaway, the lane clear; the window bar (~27) turned all of them down.
                ok = _worthThrowing(st, glance[0], glance[2], False)
            if ok:
                st.target, st.openness, st.forced = glance[0], glance[1], False
                return _resolveThrow(st, glance[0], glance[1], rng)
            if alt[0] is None or glance[2] > alt[2]:
                alt = glance
    if want == 'away' and _justRolled(st):
        return None                          # rolling, he has not run yet (`_justRolled`)
    if want == 'escape':
        if (PASSER_ROLLS_FROM_PRESSURE and not passer.rolling and decided < _patience(concept)
                and getattr(st, 'field', None) is not None):
            # ⚠️ FLUSHED WITH READS LEFT, HE ROLLS AND KEEPS PLAYING THE PLAY (owner, 2026-10-13: the rollout skill, *"from
            # pressure"*): away from the man who flushed him, still on his progression and its timing (`Passer.rolling`).
            # Flushed again on the move, or with his reads spent, it is a scramble.
            worst = min((d for d in st.field.side(_fs.DEFENSE) if getattr(d, 'engagedWith', None) is None),
                        key=lambda d: (d.x - qb.x) ** 2 + (d.y - qb.y) ** 2, default=None)
            side = (1.0 if qb.y - worst.y >= 0.0 else -1.0) if worst is not None else (1.0 if qb.y <= 0.0 else -1.0)
            _t, th = _fs.pocketThreat(st.field, qb)
            if _fs.ESCAPE_RUNS_THE_LANE and th is not None:
                lane = passer._escapeLane(qb, st.field, th)        # the side his ground is on (`Passer._escapeLane`)
                passer.escapeLane = (lane[1], lane[2])
                side = 1.0 if lane[2] >= 0.0 else -1.0
            passer.rolling, passer.rollAt = side, float(st.now)
            return None
        passer.scrambling, passer.scrambleAt = True, float(st.now)
        return None
    if want == 'away':
        return _throwItAway(st, alt[1], 'rushAway')
    if want == 'stand' and alt[0] is not None:
        # ⚠️ STANDING IN IS FORCING IT, NOT WAITING (the read-loop note above: *"in that window he either forces it into
        # coverage or wears the sack"*). Waiting for his next read under `DROPBACK_V2`, he held the ball while a man who
        # had beaten his block came at him -- free a median 1.25 s before the sack, 36 of 40 sacked passers having
        # answered a read. The reckless passer gets it out to the best man he has seen; the disciplined one throws it
        # away ('away'); with nobody seen at all he takes the hit.
        if FORCED_THROW_BY_VALUE and not _worthThrowing(st, alt[0], alt[2], False):
            return _throwItAway(st, alt[1], 'rushStandNotWorth')
        st.target, st.openness, st.forced = alt[0], alt[1], True
        return _resolveThrow(st, alt[0], alt[1], rng)
    return None


def _passerWant(state) -> str:
    """What the quarterback wants to do about the rush: 'hold' | 'stand' | 'escape' | 'away'.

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
        return obj.desire(qb, state.field, commit=True) or 'hold'
    except Exception:
        return 'hold'


# ⚠️ A SACK IS A TACKLE (owner, 2026-10-01: physical sacks over adjusting the roll). The pocket decided sacks with a roll
# on a rusher's arrival, and a SECOND arrival rolled against a designed penalty (`ESCAPE_SECOND_EFFORT`): 40% of sacks
# were a second rusher a fifth of a second after an escape, and pressured dropbacks ended in a sack 33% of the time
# against the NFL's 18% (BDB 2023, protection_report). With this on, the quarterback in the pocket is a ball carrier like
# any other: a rusher who reaches him collides, wraps and has to bring him down through the pile (`contestCarrier`,
# `holdCarrier`) -- the grip contest, the drive, the fall, the stall that is the in-the-grasp whistle. He escapes by
# breaking the grip; a man a blocker still has gets one arm on him; and a strip comes from the pile's own fumble physics,
# against a ball cocked in one hand during the windup (`QB_WINDUP_SECURITY`). A wrapped quarterback does not throw.
PHYSICAL_SACKS = _os.environ.get('FLOOS_PHYSICAL_SACKS', '1') not in ('0', 'False')


def _pocketContest(state, rng, box):
    """One slice of rushers trying to bring the quarterback down. Fills `box` with 'by' (a sack) or 'fumble'."""
    attempted = state.__dict__.setdefault('_sackAttempted', set())

    def onStep(before, slice_):
        fld = state.field
        if box or fld.ballCarrier != 'qb' or fld.ball is not None:
            return
        who, _move, _when = _fs.contestCarrier(fld, rng, before, carrierSlot='qb', attempted=attempted)
        # ⚠️ THE HIT JARS IT LOOSE, THE PILE PULLS IT LOOSE: two ways out, both real. The pile's hazard is a runner's
        # fumble -- arms tearing at a held ball -- and on its own it stripped 2 of 176 sacks. The strip-sack is the
        # impact: a rusher arriving at speed on a passer holding the ball up to throw, worst from the blind side
        # (`stripOnSack`). It fires once per man, the moment he gets his hands on him.
        hit = state.__dict__.setdefault('_sackHit', set())
        q = fld.get('qb')
        for d in fld.side(_fs.DEFENSE):
            if (who == d.slot or d.wrapping == 'qb') and d.slot not in hit:
                hit.add(d.slot)
                if _fs.stripOnSack(fld, q, d, windup=getattr(q, 'windup', False)):
                    box['fumble'] = True
                    return
        if who is None:
            who = _fs.holdCarrier(fld, rng, 'qb', before, fld.sliceSeconds)
        if getattr(fld, 'looseBall', None) is not None:
            box['fumble'] = True
        elif who is not None:
            box['by'] = who
    return onStep


def _qbWrapped(state) -> bool:
    fld = state.field
    return any(d.wrapping == 'qb' for d in fld.side(_fs.DEFENSE))


def _finishSack(state, box, rng):
    """The pocket contest ended the dropback: a sack, or a strip played out (`_afterFumble`)."""
    fld = state.field
    obs = getattr(state, '_observer', None)
    if box.get('fumble'):
        state.outcome = 'sack'
        state.sackedBy = (getattr(fld, 'fumble', None) or {}).get('forcedBy')
        carried = _afterFumble(fld, rng, fld.los, None, [], None, None,
                               (lambda _f, label: obs(state, label)) if obs else None, 10.0, False)
        state.carry = {k: carried.get(k) for k in ('fumble', 'possessionLost', 'spotReal',
                                                  'touchdown', 'safety', 'touchback')}
    else:
        state.outcome, state.sackedBy = 'sack', box['by']
        fld.whistle = {'carrier': 'qb', 'how': 'sacked', 'by': box['by'],           # (`carryUntilDown`)
                       'hands': sorted(d.slot for d in fld.side(_fs.DEFENSE) if d.wrapping == 'qb')}
    state.now = fld.clock
    return _out(state)


def _survivesPressure(state, rusherRating: float, rng) -> bool:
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
    penalised = state.busy(state.now)
    state.busyUntil = state.now + ESCAPE_SECONDS
    qb = state.qb
    # Pocket presence: feel it (instinct), stay calm (poise), get out of the way (agility).
    presence = (qb.get('instinct', 78) * 0.40 + qb.get('poise', 78) * 0.35
                + qb.get('agility', 78) * 0.25)
    chance = ESCAPE_AT_PIVOT + (presence - ESCAPE_PIVOT) * ESCAPE_SWING
    # A rusher who beat his man cleanly is harder to slip than one who ground his way there.
    chance -= (rusherRating - ESCAPE_PIVOT) * ESCAPE_RUSHER_SWING
    if penalised:
        chance *= ESCAPE_SECOND_EFFORT
    # ⚠️ The ceiling has to sit ABOVE the pivot or the whole top half of the league clamps to
    # one number and quarterback pocket presence stops mattering — which is the flat
    # constant this model exists to remove, reintroduced at the top end.
    if rng.random() >= max(ESCAPE_FLOOR, min(ESCAPE_CEILING, chance)):
        return False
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


# ⚠️ HIS VISION DECIDES WHAT HE SEES, NOT HOW BLURRED THE TRUTH IS (owner, 2026-10-06: *"QBs have a vision attribute
# for this very thing ... it shouldnt just be peripheral vision. theres also vision depth. seeing the receiver but not
# seeing the linebacker underneath, or the safety behind"*). The window read every defender's TRUE position and then
# added one gaussian to the answer (`READ_BLINDNESS`), the same for a linebacker squared up in the throwing lane as for a
# safety behind his eyes, and re-rolled it every look -- so forcing it to "the best look he has had" took the maximum
# of several independent draws, the one he happened to overrate. On the forced throws that were picked his projection
# read a defender on the catch (window 6) and he saw 18, the same as the throws that were caught.
#
# Now the window is computed from where he BELIEVES each defender is:
#   * a man in his view is placed with an error that grows with how far he is off the line of sight -- `VISION_CENTRAL_
#     DEG` of arc where he is looking, `VISION_EDGE_DEG` at the edge of his field of view (`canSee`) -- and in DEPTH, along
#     the line of sight, at `VISION_DEPTH_FRAC` of the range, more for a man well short of or past the spot he is focused
#     on (the linebacker underneath the receiver, the safety over the top);
#   * only a man near his line of sight (`VISION_HEADING_DEG`) is read for where he is going (`_manGoal`, `heldTarget`);
#     one in his periphery is carried on as he is moving;
#   * a man out of his view is where he last saw him, carried on at the speed he saw; one he never saw is not in it.
# `vision` scales every error from `VISION_SKILL_HI` (vision 60) to `VISION_SKILL_LO` (vision 100), and widens the
# view through `canSee`. An error is drawn once per look (`reaction`) and held until he looks again. ⚠️ THE SIZES ARE
# ARGUED, NOT MEASURED: NFL tracking carries body orientation, not gaze, so it cannot say what a passer saw
# (`tools/nfl_reference/bdb_qb_sight.py` -- interceptors stand where every other defender who plays the ball stands).
PASSER_VISION = _os.environ.get('FLOOS_PASSER_VISION', '1') not in ('0', 'False')
VISION_CENTRAL_DEG = 1.0         # lateral error, degrees of arc, for a man on his line of sight
VISION_EDGE_DEG = 8.0            # ...and at the edge of his field of view
VISION_DEPTH_FRAC = 0.06         # depth error, a share of the range, judged worse than direction
VISION_HEADING_DEG = 30.0        # within this of his line of sight he reads where a man is going
VISION_SKILL_HI = 1.5            # error scale at vision 60
VISION_SKILL_LO = 0.5            # ...and at vision 100


def _seeDefender(state, d, qb, look, focus, now):
    """Where this passer believes defender `d` is, as a stand-in to project (or None: he does not know he is there),
    and whether he reads where the man is going."""
    import copy as _copy
    fld = state.field
    mem = state.__dict__.setdefault('_qbSaw', {})
    if not _fs.canSee(qb, d):
        seen = mem.get(d.slot)
        if seen is None:
            return None, False
        x, y, vx, vy, t = seen
        g = _copy.copy(d)
        dt = max(0.0, now - t)
        g.x, g.y, g.vxs, g.vys = x + vx * dt, y + vy * dt, vx, vy
        g.currentSpeed = _math.hypot(vx, vy)
        g.heldTarget = None
        return g, False
    mem[d.slot] = (d.x, d.y, d.vxs, d.vys, now)
    rx, ry = d.x - qb.x, d.y - qb.y
    rng_ = _math.hypot(rx, ry)
    if rng_ < 1e-6:
        return d, True
    ux, uy = rx / rng_, ry / rng_
    ln = _math.hypot(look[0], look[1]) or 1.0
    off = _math.degrees(_math.acos(max(-1.0, min(1.0, (ux * look[0] + uy * look[1]) / ln))))
    skill = max(0.0, min(1.0, (float(getattr(qb, 'vision', 80.0)) - 60.0) / 40.0))
    scale = VISION_SKILL_HI + (VISION_SKILL_LO - VISION_SKILL_HI) * skill
    half = _fs.SIGHT_HALF_NARROW + (_fs.SIGHT_HALF_WIDE - _fs.SIGHT_HALF_NARROW) * skill
    share = max(0.0, min(1.0, off / max(1.0, half)))
    latDeg = (VISION_CENTRAL_DEG + (VISION_EDGE_DEG - VISION_CENTRAL_DEG) * share) * scale
    depthOff = abs(rng_ - focus) / max(1.0, focus)
    depthSd = VISION_DEPTH_FRAC * rng_ * (1.0 + depthOff) * (1.0 + share) * scale
    look_id = int(now / max(0.05, float(getattr(qb, 'reaction', 0.22))))
    rr = _fs.sideRandom(fld, 'qb', 'see', d.slot, look_id)
    if rr is None:
        return d, off <= VISION_HEADING_DEG
    lat = rr.gauss(0.0, rng_ * _math.tan(_math.radians(latDeg)))
    dep = rr.gauss(0.0, depthSd)
    g = _copy.copy(d)
    g.x = d.x + ux * dep - uy * lat
    g.y = d.y + uy * dep + ux * lat
    return g, off <= VISION_HEADING_DEG


# ⚠️ HE THROWS THROUGH A LANE, NOT ONLY TO A WINDOW (owner, 2026-10-29: *"yes lets build the QB lane read next"*). Once a
# man the ball goes by can play it (`_reachInFlight`), a passer who judged only the window where it arrives threw through
# the linebackers sitting in front of it: interceptions 2.74 -> 3.61% of attempts. He reads the lane with the same physics
# the defenders play it with (`_handChance`, `_pickChance`) along the throw he would make (`_timedCatch`, the arc
# `solveThrow` gives it), for every man he can see, where each man will be when the ball gets to him: the window he sees
# shrinks to the share of balls that get through, and what does not get through is a pick as often as those hands hold it.
LANE_READ = _os.environ.get('FLOOS_LANE_READ', '1') not in ('0', 'False')
LANE_STEP_YARDS = 0.5            # how finely he follows the ball down the lane


def _laneRead(state, slot):
    """(share of balls that get through the lane, chance one is picked in it) for a throw to `slot` now."""
    fld = getattr(state, 'field', None)
    if fld is None:
        return (1.0, 0.0)
    cache = state.__dict__.setdefault('_laneCache', {})
    key = (slot, round(fld.clock, 4))
    if key in cache:
        return cache[key]
    out = (1.0, 0.0)
    r, qb = fld.get(slot), fld.get('qb')
    if r is not None and qb is not None:
        motion = THROW_MOTION_SECONDS if THROW_MOTION else 0.0
        catch, arrive, flight = _timedCatch(fld, r, qb, slot, motion=motion)
        frm = (qb.x, qb.y)
        d = _math.hypot(catch[0] - frm[0], catch[1] - frm[1])
        if d > 1.0 and flight > 1e-3:
            _secs, th = _fs.solveThrow(qb, frm, catch, field=fld, skip=('qb', slot))
            z0, dz = _fs.THROW_Z_RELEASE, _fs.THROW_Z_CHEST - _fs.THROW_Z_RELEASE
            ux, uy = (catch[0] - frm[0]) / d, (catch[1] - frm[1]) / d
            vx, vy = ux * d / flight, uy * d / flight
            lead = max(0.0, arrive - flight)                  # until it leaves his hand
            hands = float(getattr(r, 'hands', 80.0))
            seen = [m for m in fld.side(_fs.DEFENSE) if getattr(m, 'downFor', 0.0) <= 0.0 and _fs.canSee(qb, m)]
            men = []
            n = max(1, int(d / LANE_STEP_YARDS))
            job = _fs.liveObjective(qb)
            stare = getattr(job, 'shownEyes', None) or getattr(job, 'eyes', None)
            lookingOff = stare is not None and getattr(job, 'eyes', None) is not None and stare != job.eyes
            staredFor = fld.clock - float(getattr(job, 'shownSince', fld.clock) or fld.clock)
            for m in seen:
                best = None
                # where he will be: drifting as he is until he has seen it thrown, then -- if he is a man who plays this
                # ball, by the rule every defender plays one (`field_state.playTheBall`) -- running at where it arrives
                mreact = float(getattr(m, 'reaction', _fs.REACTION_SECONDS))
                react = lead + mreact
                sight = max(0.0, min(1.0, (float(getattr(m, 'vision', 80.0)) - 60.0) / 40.0))
                breaks = (sight >= _fs.BALL_BREAK_SIGHT and _math.hypot(catch[0] - m.x, catch[1] - m.y)
                          <= _fs._field.yardsPerSecond(m.speed) * flight * _fs.BALL_BREAK_REACH)
                # ⚠️ ...OR SOONER, OFF HIS EYES (owner, 2026-10-29: *"lets try A"*). A zone defender who can see him and has
                # watched him stare at this man for his reaction time breaks before the ball is out (`readsTheEyes`): half the
                # clean throws a man undercut were men who had read the stare, two yards nearer the lane than a break at the
                # release puts them. The passer knows how long he has been staring and who can see him, and weighs it at the
                # man's own odds of reading it (his instinct, `FAKE_SEEN_THROUGH_*`); a look-off sends him nowhere.
                eyeOdds = 0.0
                if (_fs.QB_EYES_READ and breaks and stare == slot and not lookingOff and _fs.canSee(m, qb)
                        and isinstance(_fs.liveObjective(m), _fs.CoverZone)):
                    z = getattr(_fs.liveObjective(m), 'zone', None)
                    if z is not None and _math.hypot(r.x - z.x, r.y - z.y) <= z.radius * _fs.EYES_ZONE_REACH:
                        skill = max(0.0, min(1.0, (_fs.experienced(m, getattr(m, 'instinct', 80.0)) - 60.0) / 40.0))
                        eyeOdds = ((_fs.FAKE_SEEN_THROUGH_SLOW + (_fs.FAKE_SEEN_THROUGH_SHARP - _fs.FAKE_SEEN_THROUGH_SLOW)
                                    * skill) * _fs.STARE_READ_SCALE)
                early = max(0.0, mreact - staredFor)

                def breakFrom(start):
                    rx, ry = m.x + m.vxs * start, m.y + m.vys * start
                    return (rx, ry, catch[0] - rx, catch[1] - ry)
                plans = [(react, breakFrom(react), 1.0 - eyeOdds)] + ([(early, breakFrom(early), eyeOdds)] if eyeOdds > 0.0 else [])

                def whereAt(tau, start, plan):
                    rx, ry, tox, toy = plan
                    toLen = _math.hypot(tox, toy)
                    if not breaks or tau <= start or toLen < 1e-6:
                        return (m.x + m.vxs * tau, m.y + m.vys * tau)
                    k = min(toLen, _fs.distanceIn(m, tau - start)) / toLen
                    return (rx + tox * k, ry + toy * k)
                for i in range(1, n):
                    x = d * i / n
                    t = flight * i / n
                    if t <= BAT_LINE_SECONDS and not _fs.isCoverJob(_fs.liveObjective(m)):
                        continue                              # a rusher's bat at the line is a bat (`_batAtLine`)
                    if t < float(getattr(m, 'reaction', _fs.REACTION_SECONDS)):
                        continue                              # he will not have seen it thrown
                    bx, by = frm[0] + ux * x, frm[1] + uy * x
                    bz = _fs.ballHeightAt(x, d, th, z0, dz)
                    rg = _math.hypot(catch[0] - bx, catch[1] - by)
                    if rg <= max(0.0, _fs.standingReachAt(r, bz, _fs.JUMP_FOR_BALL)):
                        # his man's to play from here (`_reachInFlight`) -- unless this man is nearer it (`IN_FLIGHT_NEAREST_FIRST`)
                        if not IN_FLIGHT_NEAREST_FIRST:
                            break
                        mx0, my0 = whereAt(lead + t, plans[0][0], plans[0][1])
                        if _math.hypot(bx - mx0, by - my0) >= rg:
                            break
                    p, gapW = 0.0, 0.0
                    for start, plan, w in plans:
                        mx, my = whereAt(lead + t, start, plan)
                        # broken on it, he is looking at it (`playTheBall` turns him to the ball): square to it; drifting,
                        # his hips are where they are now
                        playing = breaks and lead + t > start
                        p += w * _handChance(m, bx, by, bz, mx, my, (-vx, -vy), square=1.0 if playing else None)
                        gapW += w * _math.hypot(bx - mx, by - my)
                    if p > 0.0 and (best is None or p > best[1]):
                        best = (x, p, (bx, by, bz), gapW)
                if best is not None:
                    men.append((best[0], best[1], _pickChance(m, hands, best[2], (vx, vy, 0.0), gap=best[3], square=1.0)))
            through, picked = 1.0, 0.0
            for _x, p, pk in sorted(men):
                picked += through * p * pk
                through *= 1.0 - p
            out = (through, picked)
    cache[key] = out
    return out


def _seenOpenness(state, actual, slot=None):
    """What this passer THINKS a receiver's openness is."""
    if PASSER_VISION and slot is not None and getattr(state, 'field', None) is not None:
        believed = _fieldOpenness(state, slot, believed=True)
        believed = actual if believed is None else believed
        if LANE_READ and believed is not None:
            believed *= _laneRead(state, slot)[0]             # a lane he cannot get it through is no window
        return believed
    v = _fs.experienced(state.qb, state.qb.get('vision', state.qb.get('instinct', 78)))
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
# ⚠️ SWEPT, AND IT GOVERNS THE THROWAWAY RATE AND NOTHING ELSE. 26/32/38/44/50 gave
# throwaways .011/.031/.043/.057/.108 against a real ~.035, so this is set where a
# league-average passer gives up on the down about as often as one really does. ⚠️ It does NOT
# control sacks: those sat at .002-.009 across the WHOLE sweep because the pass rush is the
# collapsed one from §11-§12 of the handoff, and no read setting can put them back.
# ⚠️ THE THROW IS A VALUE DECISION NOW (`_throwValue`, 2026-09-25) and these are its bins: the
# window he reads (openness) crossed with the depth of the catch point. See `pass_value_check.py`.
# ⚠️ OFF, AND WHY (2026-09-26). Built and measured: with the table regenerated on the corrected
# coverage physics, a passer maximising YARDS throws deep on nearly every snap (air yards 12.9,
# aimed completion 44.8%, the checkdown never thrown) -- correctly, because a yard is all he can
# see. Football prices a throw by expected points at a down and distance, where a sure five yards
# on 3rd and 4 beats a 30% shot at thirty; the engine carries no down yet, so the value it needs
# does not exist. Turn this on once the play knows its down and distance and `_throwValue` reads
# expected points instead of yards; until then the window bar decides.
THROW_BY_VALUE = False
THROW_MISS_UNDERTHROWN = True    # a miss near the limit of his arm comes up short (share = throw / his max range)
THROW_MISS_BY_DISTANCE = True    # an off-target throw misses by an angle, so by more the further it goes
THROW_MISS_REF_YARDS = 19.5      # ...and by the old fixed amount at the median throw (measured over 707 throws)
# ⚠️ A THROW MISSES BY AN ANGLE AT RELEASE, NOT BY A ROLLED DISTANCE (2026-10-11, the throw's execution error). The
# off-target dice (`coverage.onTargetChance`, then a miss of 1.2-3.4 yards scaled by `max(distance, tier yards)`) priced
# every throw by its route TIER, so a go route released at 12 yards missed like a 27-yard bomb and a short throw was the
# hardest to complete (accuracy drill: caught 59% at 10-20 yd, 92% at 45-70, against the NFL's 89% and 37%). Here the
# ball leaves his hand off line by theta ~ N(0, sigma) across the throw, so the lateral miss is distance x tan(theta)
# along the REAL throw. How far it carries stays `CARRY_JUDGMENT`; the lead stays `pull`.
# sigma is the release's own scatter, read from where NFL balls came down around an open target (BDB 2026, 2023
# season, `bdb2026_throw_scatter.py`) through the accuracy drill, which measures the same landing with the receiver's
# in-flight adjustment in it. RELEASE_ERR_PER_POINT: how much one accuracy point moves it, sized so the sim's 32
# starters spread as much as the NFL's (split-half true between-passer sd 0.088 deg on a 1.25 median, 7%, against a
# starter accuracy sd of 11.2 points).
# ⚠️ ON, AT 1.0 DEG (2026-10-12, the throwing machine). The NFL brackets it rather than measuring it: its landing
# scatter across the throw is ~constant in YARDS at 10-26 yd (median 0.37-0.41: hands against the chip, and the
# receiver's adjustment), so it is no angle there; at 34 / 46 yd (0.50 / 0.62) it is ~1.1-1.2 deg sigma if all of it
# were the throw, ~0.8-0.9 with the constant offset (the quickest throws') taken out. 1.0 is the middle; the first
# guess, 1.5, sat above the bracket. Like for like (go routes, the receiver adjusting) it catches 70% at 30-45 yd,
# the NFL's 70%. ⚠️ NO PRESSURE TERM YET: the dice charged a pressured or forced throw (`coverage.onTargetChance`);
# this does not, so under a rush the release is as clean as in the drills. Settle before the light games. (The bad ball
# below now carries the dice's pressure term, `BAD_BALL_SHARE`; the scatter itself still does not.)
CLUTCH_ACCURACY_POINTS = float(_os.environ.get('FLOOS_CLUTCH_ACC', '15.0'))   # accuracy a full-pressure rise (or tightening) is worth
RELEASE_ERROR = _os.environ.get('FLOOS_RELEASE_ERROR', '1') not in ('0', 'False')
RELEASE_ERR_DEG = float(_os.environ.get('FLOOS_RELEASE_DEG', '1.0'))
RELEASE_ERR_PER_POINT = float(_os.environ.get('FLOOS_RELEASE_PER_POINT', '0.0063'))
# ⚠️ THE BAD BALL (owner, 2026-10-26: *"is this back to the issue with the passer being too accurate across the
# spectrum?"*). With the release error on, `onTarget` was always True, so the off-target dice never fired and nothing in
# the league made a big miss: a Gaussian angle has no tail, and a 1-2 deg lateral miss on a 10-yard throw is a third of a
# yard the receiver runs down by design. Light games threw 6% uncatchable against the NFL's 14% (FTN 2023) on clean and
# pressured throws alike, and the misses came back as drops and breakups instead. Doubling the angle (2.2 deg) moved it
# to 7%. Now a share of the old off-target odds (`coverage.onTargetChance`: accuracy, depth, pressure, poise) misses BY
# CAUSE (short / high / wide, `MISS_BY_CAUSE`) on top of the scatter. Measured over 60 light games with `DROP_AT_EVEN`
# 0.03: uncatchable 6.2 -> 11.1%, Y/A 7.74 -> 7.06 (NFL 7.1), points 48.2 -> 45.4 (45.2), completion 62.0 -> 58.8 (the
# rest is breakups, 15.3% against 9.6), INT 2.3 -> 2.7. ⚠️ A pressured passer still throws it away (19%) more than he
# sprays it: pressured throws read 10% uncatchable against the NFL's 26% with the QB hit.
BAD_BALL_SHARE = float(_os.environ.get('FLOOS_BAD_BALL', '1.0'))
# ...and a deep ball goes bad more often than the dice's flat 0.6% a yard says (2026-10-26). NFL 2023 (FTN) calls 10 / 12 /
# 18 / 22 / 32 / 40% of attempts uncatchable at 0-5 / 5-10 / 10-15 / 15-20 / 20-30 / 30+ air yards; with the share alone
# the field read 8 / 9 / 11 / 11% short / medium / long / deep, and the misses came back as breakups and deep catches.
# Each yard of depth past `BAD_BALL_DEPTH_FROM` adds this much to the bad-ball chance. With `CATCH_DICE_L0` 0.4, 60 light
# games against the flag (0.0, -0.08): points 45.4 -> 45.1, completion 58.8 -> 60.3, Y/A 7.06 -> 7.08, INT 2.7 -> 2.55,
# breakups 15.3 -> 13.2, deep uncatchable 10.9 -> 16.2 (NFL 32). ⚠️ Most deep bad balls are still PLAYED -- the short
# one by the trailing corner, the wide one run down -- and the contested-catch dice books them as breakups.
BAD_BALL_PER_YARD = float(_os.environ.get('FLOOS_BAD_BALL_PER_YARD', '0.024'))
BAD_BALL_DEPTH_FROM = float(_os.environ.get('FLOOS_BAD_BALL_FROM', '10.0'))
# ⚠️ ...AND DEEP IS MEASURED AGAINST HIS ARM, NOT THE YARD LINES (owner, 2026-10-27: *"start with 1"*, making arm strength
# matter). The depth term priced every passer's 30-yard ball alike, so a cannon and a noodle went bad equally often and arm
# strength moved nothing measurable (pinned-QB light games, +-8 arm: Y/A 7.24 / 7.41, 20+ yd completion 39 / 39%) though
# the stronger ball did arrive with more room (20+ yd separation 1.62 / 1.18 yd). A throw is hard by how much of his range
# it uses: its depth counts in an average arm's yards, `deep x range(80) / range(his arm)` (range flat out at 45 degrees,
# `releaseSpeed`), so an average arm is priced exactly as before, a strong one goes bad later and a weak one sooner.
BAD_BALL_BY_RANGE = _os.environ.get('FLOOS_BAD_BALL_BY_RANGE', '1') not in ('0', 'False')


def releaseErrorDeg(accuracy):
    """The sd of the release angle across the throw, in degrees, for this accuracy (80 is the league's neutral)."""
    return RELEASE_ERR_DEG * max(0.3, 1.0 + RELEASE_ERR_PER_POINT * (80.0 - float(accuracy)))


# ⚠️ ON THE MOVE HE IS AS ACCURATE AS IN THE POCKET UNTIL HE OUTRUNS HIS FEET (owner, 2026-10-13: *"add the accuracy on
# the move"*). NFL 2023 targeted passes (`bdb2026_throw_on_run.py`): the ball lands as close to the receiver at 3-7 yd/s
# as from the pocket (median 1.1-1.2 yd), and only past ~7 does it spread (median 1.3, p75 2.2 against 2.0); the way he
# throws against his motion does not move it (with it 1.2, across 1.1, back against it 1.2). The pace he can throw
# from is the one he extends a play at with his feet under him (`field_state.SCRAMBLE_DRIFT_SHARE` of his top); the
# release spreads by however far past it he is running, as a share of it.
THROW_ON_THE_MOVE = _os.environ.get('FLOOS_THROW_ON_THE_MOVE', '1') not in ('0', 'False')


# ⚠️ THE THROW ON THE RUN (owner, 2026-10-16: the QB arsenal). Everything that widens a release beyond his accuracy -- his
# speed over his throwing pace (`onTheMoveFactor`), his balance at the release, falling away from a rusher -- an owner
# (agility over vision, `field_state.QB_ARSENAL_AXES`) pays `THROW_ON_RUN_KEEPS` of: he throws off-platform as if he were
# set. His accuracy itself is untouched; this is what the moment costs him.
THROW_ON_RUN = _os.environ.get('FLOOS_THROW_ON_RUN', '1') not in ('0', 'False')
THROW_ON_RUN_KEEPS = float(_os.environ.get('FLOOS_THROW_ON_RUN_KEEPS', '0.4'))


def onTheRunShare(qb) -> float:
    """The share of the on-the-move, balance and flinch spread he pays: less if he owns the throw on the run."""
    if qb is None or not (THROW_ON_RUN and _fs.ARSENAL) or 'throw on the run' not in _fs.qbArsenalOf(qb):
        return 1.0
    return THROW_ON_RUN_KEEPS


# ⚠️ THE TOUCH THROW (owner, 2026-10-16: the QB arsenal). Dropping a lofted ball in the bucket over a man: how far a throw
# carries is judged, short or long (`CARRY_JUDGMENT`), a lofted ball the harder to judge, and an owner (accuracy over arm)
# judges it `TOUCH_CARRY_KEEPS` as wrong. ⚠️ NOT PLACEMENT: built first as placing the ball out at his receiver's reach,
# away from the man (`PLACE_AWAY` already places every ball by touch) -- the surgeon profile lost completions either way
# (62.2 -> 61.6% at his whole reach, 61.8% at his two-hand reach): the reach cost more than the defender did.
TOUCH_THROW = _os.environ.get('FLOOS_TOUCH_THROW', '1') not in ('0', 'False')
TOUCH_CARRY_KEEPS = float(_os.environ.get('FLOOS_TOUCH_CARRY_KEEPS', '0.5'))


def ownsTouchThrow(qb) -> bool:
    return TOUCH_THROW and _fs.ARSENAL and qb is not None and 'touch throw' in _fs.qbArsenalOf(qb)


# ⚠️ ANTICIPATION, OWNED (owner, 2026-10-16: the QB arsenal). An owner (instinct over arm) reads any route a beat before
# its break (`_hasShownRoute`): shown once the break is `ANTICIPATION_READ_AHEAD` away -- the throwing motion and a beat --
# where every passer does it only for a stop route; and a man breaking across the field is shown at the break, not once
# he has turned. Nothing is taken from anybody else: the lead (`ANTICIPATION_*`, by instinct) stays everyone's.
ANTICIPATION_OWNED = _os.environ.get('FLOOS_ANTICIPATION_OWNED', '1') not in ('0', 'False')
ANTICIPATION_READ_AHEAD = float(_os.environ.get('FLOOS_ANTICIPATION_AHEAD', '0.35'))


def ownsAnticipation(qb) -> bool:
    return ANTICIPATION_OWNED and _fs.ARSENAL and qb is not None and 'anticipation' in _fs.qbArsenalOf(qb)


def onTheMoveFactor(qb) -> float:
    """How much his release angle spreads for the speed he is throwing at (1 at or under his throwing pace)."""
    if not THROW_ON_THE_MOVE or qb is None:
        return 1.0
    pace = max(0.5, _fs.SCRAMBLE_DRIFT_SHARE * float(getattr(qb, 'topSpeed', 8.0)))
    sp = _math.hypot(float(getattr(qb, 'vxs', 0.0)), float(getattr(qb, 'vys', 0.0)))
    return 1.0 + max(0.0, sp - pace) / pace
THROW_WINDOW_EDGES = (0.0, 10.0, 20.0, 30.0, 40.0, 55.0, 75.0, 97.0)
THROW_DEPTH_BANDS = (('short', -99.0, 6.0), ('mid', 6.0, 15.0), ('deep', 15.0, 999.0))
# What a throw produces in THIS engine, by the window he reads and the depth of the catch point:
# (completion rate, interception rate, yards AFTER the catch when complete) per `THROW_WINDOW_EDGES`
# bin, per `THROW_DEPTH_BANDS` band -- the catch point is known when he decides, so what he adds to
# it is the run after. ⚠️ MEASURED, NOT CHOSEN: `pass_value_check.py` over 6,000 real-roster
# dropbacks under the plain window bar (re-measured 2026-10-29, 5,111 throws over 3 seeds x 2,000, after the bad ball, the
# reach in flight and the lane read: the 09-27 table priced a tight deep throw at a 3.2% pick where it is now 14.8%, so out
# of time the passer threw into them; cells under 30 throws take the cell below). It is the passer knowing the game he
# plays in -- regenerate it when the catch, coverage or read physics moves.
THROW_OUTCOMES = {
    'short': ((0.551, 0.04, 3.8), (0.712, 0.021, 3.6), (0.685, 0.03, 3.0), (0.727, 0.018, 3.6), (0.789, 0.023, 4.1), (0.796, 0.005, 4.5), (0.779, 0.007, 5.6)),
    'mid': ((0.432, 0.096, 3.5), (0.583, 0.056, 2.9), (0.58, 0.044, 2.8), (0.611, 0.023, 3.1), (0.612, 0.071, 2.6), (0.712, 0.036, 2.3), (0.712, 0.036, 2.3)),
    'deep': ((0.348, 0.148, 5.7), (0.556, 0.083, 11.3), (0.476, 0.143, 7.2), (0.476, 0.143, 7.2), (0.476, 0.143, 7.2), (0.476, 0.143, 7.2), (0.476, 0.143, 7.2)),
}
# ⚠️ WHAT AN INTERCEPTION COSTS, IN YARDS, OVER THE INCOMPLETION HE WOULD OTHERWISE HAVE THROWN. An
# expected-points model prices a pick about 3.5 points worse than an incompletion, and a yard of
# field position at about 0.075 points (Burke): 3.5 / 0.075 = ~47 yards. From football, not from
# this engine's interception rate -- it is the price, not a dial.
TURNOVER_YARDS = 47.0
# ⚠️ WHAT HOLDING FOR THE NEXT READ IS WORTH: the value of an ordinary read, every read a passer
# makes whether he throws or not, measured alongside `THROW_OUTCOMES` (mean 6.4 yards over 10,346
# reads). He takes a better-than-ordinary look while he can afford to wait and passes on a worse one.
THROW_HOLD_VALUE = 6.4
# ...and in points, measured the same way with `THROW_VALUE_IN_POINTS`: mean 1.22 points over a
# throwaway across 9,362 reads, each priced at its own down, distance and field position
# (`pass_value_check.py`, 2026-09-27).
THROW_HOLD_POINTS = 1.22
# ⚠️ WHAT A WINDOW USUALLY IS, so he can discount what he sees by how far he trusts his eyes. The
# true window at a read, measured with `THROW_OUTCOMES`: mean 23.7, spread 15.0 (openness units; re-measured 2026-09-27).
THROW_WINDOW_PRIOR = (23.7, 15.0)

WINDOW_AT_NEUTRAL = float(_os.environ.get('FLOOS_WINDOW_NEUTRAL', '26.0'))         # openness a league-average passer calls throwable
WINDOW_DISCIPLINE_SWING = 8.0     # ...and how much his discipline moves it
BACKED_UP_WINDOW = float(_os.environ.get('FLOOS_BACKED_UP_WINDOW', '16.0'))   # ...less this with a safety behind him (`field_state.BACKED_UP_PASSER`)


# ⚠️ THE READ IS A GLANCE, NOT A SIMULATION (owner, 2026-10-14: *"we can also consider going back to more of a dice roll
# model for some decisions"*; production measured 2.45x slower than the laptop). The window used to be found by copying
# the receiver and stepping him along his route to the catch, then copying every defender and stepping each one there
# through the field's own movement, 0.05 s at a time -- for every receiver, twice (the truth and what he believes), every
# look: a fifth of a dropback. Now: the catch is where the receiver is heading (his held aim) after the ball's flight
# at `READ_BALL_SHARE` of his arm; each defender coasts through his reaction, then closes at his launch toward his top
# speed (`forecast._launchDistance`); only the few nearest are asked. What he BELIEVES still comes through his eyes
# (`_seeDefender`: misplaced by his vision, missed outside his view) -- that is the dice. The throw itself stays physical.
READ_QUICK = _os.environ.get('FLOOS_READ_QUICK', '1') not in ('0', 'False')
READ_BALL_SHARE = 0.85            # the ball's speed over the ground on an ordinary throw, as a share of his release speed
READ_NEAREST = 3                  # defenders asked about each window


# ⚠️ A CHECKDOWN IS THROWN TO A MAN WHO IS READY FOR IT, NOT ON TIME (owner, 2026-10-27, the KCS/COL film Q1 11:32: *"for
# the checkdowns, the receiver needs to be settled in an area and looking back at the QB ready to receive a pass. if the RB
# is still trying to get out of the pocket to get open, they are not ready to receive a pass. the QB needs to recognize
# this when checking down, its not a timing pass"*). Released late, a back walled in by the collapsing pocket read open
# -- his window projected out in the flat where he never got to -- and the passer, out of reads, forced it to him in the
# pile seven yards behind the line.
# ⚠️ READY IS OUT OF THE TRAFFIC, NOT STOPPED. Read first as "sat down in his window" it cut checkdowns 8.7 -> 0.3 a game:
# the back is a median 5 yd from his window at 5.8 yd/s when he is read, and so are the NFL's -- at the throw a back on a
# short pass is moving a median 5.1 yd/s, facing the passer 44% of the time (BDB 2021, `nfl_rb_ready.py`, 572 throws). What
# the NFL's never are is in a crowd: nobody within 2 yd of him on 93%, one man on 7%, two or more on none. So he is a read
# once he is clear of the pile -- fewer than `CHECKDOWN_CROWD` players either side within `CHECKDOWN_CLEAR_YARDS` -- and a
# back still in it is not one, as a back still in protection is not. (He is still a man to throw it away at: `_groundingSpot`.)
# ⚠️ OFF, AND WHY (2026-10-27): on, checkdowns 8.7 -> 6.1 a game and points +4.3 (3 seeds x 60) -- the reads it removed went
# down the field. 30% of the sim's checkdown reads find the back in a crowd, against none of the NFL's, because he is read
# 0.75 s after he releases, still 3.8 yd behind the line and 2.4 wide on his diagonal behind the pass-blocking pile (the
# NFL's at the throw: 7.9 wide, 0.9 behind). The release is the fault; this waits on it (owner: *"fix the RB release"*).
CHECKDOWN_SETTLES = _os.environ.get('FLOOS_CHECKDOWN_SETTLES', '1') not in ('0', 'False')
CHECKDOWN_CLEAR_YARDS = 2.0
CHECKDOWN_CROWD = 2


def _checkdownReady(r, field=None) -> bool:
    """A back on his checkdown has got out of the pocket (`CHECKDOWN_SETTLES`): swung clear of the box on his release
    (`field_state.CheckRelease.swungOut`), or, without the swing, clear of the traffic. Any other route is ready as it is."""
    job = _fs.liveObjective(r)
    if field is None or not isinstance(job, _fs.RunRoute) or job.route != 'checkdown':
        return True
    if _fs.CHECK_SWING and isinstance(r.objective, _fs.CheckRelease):
        return r.objective.swungOut
    crowd = sum(1 for o in field.actors.values() if o is not r and o.slot != 'qb'
                and _math.hypot(o.x - r.x, o.y - r.y) <= CHECKDOWN_CLEAR_YARDS)
    return crowd < CHECKDOWN_CROWD


def _quickAhead(r, secs: float):
    """Where a receiver will be `secs` from now: toward the point he is running at, at the speed he has (at least his
    route pace), stopping there if he gets there."""
    sp = max(_math.hypot(r.vxs, r.vys), 0.6 * float(getattr(r, 'topSpeed', 8.0)))
    tgt = getattr(r, 'heldTarget', None)
    if tgt is None:
        return (r.x + r.vxs * secs, r.y + r.vys * secs)
    dx, dy = tgt[0] - r.x, tgt[1] - r.y
    n = _math.hypot(dx, dy)
    if n < 1e-6:
        return (r.x, r.y)
    go = min(n, sp * secs)
    return (r.x + dx / n * go, r.y + dy / n * go)


def _quickGap(d, spot, secs: float) -> float:
    """How near defender `d` can get to `spot` in `secs`: his line through his reaction, then straight at it."""
    import forecast as _fc
    react = min(secs, float(getattr(d, 'reaction', 0.25)))
    px, py = d.x + d.vxs * react, d.y + d.vys * react
    dx, dy = spot[0] - px, spot[1] - py
    dist = _math.hypot(dx, dy)
    left = secs - react
    if left <= 0.0 or dist < 1e-6:
        return dist
    top = float(getattr(d, 'topSpeed', 8.0))
    toward = max(0.0, (d.vxs * dx + d.vys * dy) / dist)
    launch = _fs.launchOf(float(getattr(d, 'agility', 80.0)), float(getattr(d, 'power', 80.0)))
    return max(0.0, dist - _fc._launchDistance(left, min(toward, top), top, launch / max(0.1, top)))


def _quickWindow(state, slot, believed=False):
    """`_fieldOpenness` as a glance (`READ_QUICK`)."""
    fld = getattr(state, 'field', None)
    r = fld.get(slot) if fld is not None else None
    if r is None:
        return None
    if isinstance(r.objective, _fs.CheckRelease) and not r.objective.released:
        return None
    if CHECKDOWN_SETTLES and not _checkdownReady(r, fld):
        return None
    qb = fld.get('qb')
    if qb is None:
        catch, secs = (r.x, r.y), 0.0
    else:
        motion = THROW_MOTION_SECONDS if THROW_MOTION else 0.0
        ball = READ_BALL_SHARE * _fs.releaseSpeed(float(getattr(qb, 'armStrength', 80.0)))
        wait = 0.0
        job = _fs.liveObjective(r)
        if isinstance(job, _fs.RunRoute) and job.isTiming():
            wait = max(0.0, job.readyAt(r, fld) - fld.clock)
        secs = max(wait, motion + _math.hypot(r.x - qb.x, r.y - qb.y) / ball)
        catch = _quickAhead(r, secs)
        secs = max(wait, motion + _math.hypot(catch[0] - qb.x, catch[1] - qb.y) / ball)
        catch = _quickAhead(r, secs)
        if _beyondHisArm(qb, catch):
            return None                      # he cannot get it there (`ARM_KNOWS_RANGE`)
    walled = {d.engagedWith for d in fld.side(_fs.OFFENSE) if isinstance(d.objective, _fs.ScreenBlock)}
    defs = [d for d in fld.side(_fs.DEFENSE) if d.slot not in walled]
    if believed and qb is not None:
        look = _fs.lookOf(qb)
        focus = _math.hypot(catch[0] - qb.x, catch[1] - qb.y)
        defs = [g for g in (_seeDefender(state, d, qb, look, focus, fld.clock)[0] for d in defs) if g is not None]
    if not defs:
        return _cov.OPENNESS_MAX
    near = sorted(defs, key=lambda d: _math.hypot(d.x - catch[0], d.y - catch[1])
                  - float(getattr(d, 'topSpeed', 8.0)) * secs)[:READ_NEAREST]
    return _cov.opennessFrom(min(_quickGap(d, catch, secs) for d in near))


def _fieldOpenness(state, slot, believed=False):
    """How open the WINDOW is where the ball would meet him, in the model's shared units.

    ⚠️ THE WINDOW, NOT THE MAN. This read the gap to the nearest defender at the moment of the
    read, which answers "is anybody on him now" -- and a deep ball is not caught now. Measured on
    real rosters once receivers ran their own routes: 144 of 170 interceptions were the SAFETY,
    posts were picked 22.7% of the time, and picks ROSE with separation at release (0% at under a
    yard, 19% at three). The quarterback saw a man three yards clear of his corner and threw it
    into a safety who was twelve yards away when he let it go. A passer reads where the ball
    will arrive: the receiver projected along his route for the flight, and every defender
    closing on that spot for the same flight, less his reaction to the release.

    ⚠️ THROUGH `opennessFrom`, DELIBERATELY. The scale is shared with the catch model and with
    `separationFrom`, so re-sourcing the read does not silently re-scale everything downstream.
    ⚠️ It is the TRUTH the read starts from; `_seenOpenness` is what the passer makes of it.
    """
    if READ_QUICK:
        return _quickWindow(state, slot, believed)
    fld = getattr(state, 'field', None)
    r = fld.get(slot) if fld is not None else None
    if r is None:
        return None
    # ⚠️ A BACK STILL IN PROTECTION IS NOT A READ. He is a receiver only once he has released
    # (`CheckRelease`); until then there is no window, because nobody is going to be in it.
    if isinstance(r.objective, _fs.CheckRelease) and not r.objective.released:
        return None
    if CHECKDOWN_SETTLES and not _checkdownReady(r, fld):
        return None
    qb = fld.get('qb')
    catch, secs = (r.x, r.y), 0.0
    if qb is not None:
        # ⚠️ THE WINDOW WHERE THE BALL WILL ACTUALLY ARRIVE, which on a timing route is after he
        # turns -- the passer holds it until then, and every defender gets that time to close.
        catch, secs, _flight = _timedCatch(fld, r, qb, slot, motion=(THROW_MOTION_SECONDS if THROW_MOTION else 0.0))
        if _beyondHisArm(qb, catch):
            return None                      # he cannot get it there (`ARM_KNOWS_RANGE`)
    # ⚠️ A MAN WITH A SCREEN BLOCKER ON HIM IS NOT IN THE WINDOW (2026-09-28). The wall's block holds
    # through the throw (`FieldState.throw`), so ghosting the corner to the catch as if he were free
    # read a walled-off screen as covered, and the passer dumped it to the back instead on 27% of calls.
    walled = {d.engagedWith for d in fld.side(_fs.OFFENSE) if isinstance(d.objective, _fs.ScreenBlock)}
    if believed and qb is not None:
        look = _fs.lookOf(qb)
        focus = _math.hypot(catch[0] - qb.x, catch[1] - qb.y)
        gaps = []
        for d in fld.side(_fs.DEFENSE):
            if d.slot in walled:
                continue
            g, reads = _seeDefender(state, d, qb, look, focus, fld.clock)
            if g is not None:
                gaps.append(_closestBy(g, catch, secs, field=fld, readsHeading=reads))
        return _cov.opennessFrom(min(gaps)) if gaps else _cov.OPENNESS_MAX
    gaps = [_closestBy(d, catch, secs, field=fld) for d in fld.side(_fs.DEFENSE) if d.slot not in walled]
    return _cov.opennessFrom(min(gaps)) if gaps else _cov.OPENNESS_MAX   # nobody at all: wide open


def _manGoal(d, field, react: float):
    """Where a man-coverage defender is heading while he has not yet seen the throw: his man.

    ⚠️ HE IS NOT RUNNING A STRAIGHT LINE, HE IS FOLLOWING A RECEIVER. The copy used to carry on at
    its current velocity for the reaction window, so a corner trailing a receiver toward the very
    spot the ball is going drifted AWAY from it in the passer's picture. Measured 2026-09-25 on
    on-target throws: the defender who actually got to the ball finished a median 0.83 yards
    nearer than projected (p90 2.5 yards) -- corners 0.88, the end 1.04, safeties about zero --
    so every read was optimistic about exactly the man most likely to make the play. The passer
    knows the man is covering, and knows the route (`RunRoute.project`), so he projects the one
    by the other: the same rule the receiver's own projection already follows.
    """
    job = _fs.liveObjective(d)
    if field is None or not isinstance(job, _fs.CoverMan) or not job.mark:
        return None
    m = field.get(job.mark)
    if m is None:
        return None
    mj = _fs.liveObjective(m)
    if isinstance(mj, _fs.RunRoute) and not mj.drilling:
        return mj.project(m, field, react)
    return (m.x + m.vxs * react, m.y + m.vys * react)


# ⚠️ A ZONE DEFENDER AND A SAFETY ARE GOING SOMEWHERE TOO (2026-10-06). The man-coverage read follows the defender's man
# (`_manGoal`); everyone else was carried on in a straight line for his reaction, so a zone defender carrying a man and
# a safety sliding to the threat in his lane ended nearer the ball than the passer projected -- measured at the release
# against where the defender nearest the ball really got to: man coverage +0.10 yards, zone -0.45, deep help -1.15,
# and the throws that were picked had been read with that defender 1.17 yards off the catch (0.34 in truth). A passer
# reading a drop sees where the man is going, so for his reaction the projection heads him at the point his job is
# taking him (`heldTarget`), then at the catch.
READ_DEFENDER_HEADING = _os.environ.get('FLOOS_READ_HEADING', '1') not in ('0', 'False')


def _closestBy(d, spot, secs: float, dt: float = 0.05, field=None, readsHeading=True) -> float:
    """How near this defender can be to `spot` after `secs`, as the passer judges it.

    ⚠️ HE HAS A BODY. The first version let every defender sprint straight at the catch point at
    top speed from a standing start, the most pessimistic reading there is, and the passer found
    almost nothing he liked: 72% of throws forced, 13.7% thrown away against a real ~4%. So a copy
    of the defender keeps doing what he is doing for his reaction time -- he has not seen the
    throw yet -- and then runs at the spot through the same `moveToward` the field moves him
    with: his current speed and heading, his acceleration, the cost of turning around.
    """
    import copy as _copy
    ghost = _copy.copy(d)
    ghost.clearForces()
    heading = (ghost.x + ghost.vxs * 10.0, ghost.y + ghost.vys * 10.0)
    t = 0.0
    react = float(getattr(d, 'reaction', 0.0))
    reads = readsHeading
    man = _manGoal(d, field, min(react, secs)) if reads else None
    if man is not None:
        heading = man
    elif reads and READ_DEFENDER_HEADING and getattr(d, 'heldTarget', None) is not None:
        heading = d.heldTarget
    while t < secs - 1e-9:
        h = min(dt, secs - t)
        goal = heading if t < react else spot
        ghost.moveToward(goal, fraction=h / _field.ROUND_SECONDS)
        t += h
    return _math.hypot(ghost.x - spot[0], ghost.y - spot[1])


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
    _fld = getattr(state, 'field', None)
    danger = _fs.sackDanger(_fld.get('qb')) if _fld is not None else 0.0
    return WINDOW_AT_NEUTRAL + WINDOW_DISCIPLINE_SWING * (disc - 0.5) * 2.0 - BACKED_UP_WINDOW * danger


def _byWindow(concept) -> bool:
    """Is this throw decided by the window bar rather than by what the throw is worth."""
    return (not THROW_BY_VALUE) or ('throwBar' in concept)


def _catchAir(state, slot) -> float:
    """Air yards to where the ball would meet this man, as the passer times it."""
    fld = state.field
    r, qb = fld.get(slot), fld.get('qb')
    if r is None or qb is None:
        return 0.0
    catch, _secs, _flight = _timedCatch(fld, r, qb, slot, motion=(THROW_MOTION_SECONDS if THROW_MOTION else 0.0))
    return catch[0] - fld.los


def _throwValue(state, rec, seen: float) -> float:
    """What he believes a throw to this man is worth, in yards over throwing it away.

    Completion times gain, less interception times what a turnover costs -- read off
    `THROW_OUTCOMES` at the window he SEES, so his vision still decides what he believes. ⚠️ HIS
    DISCIPLINE IS THE PRICE HE PUTS ON THE TURNOVER: a reckless passer counts a pick at as little as
    half its cost (`recklessOf`, the same want that decides standing in against throwing it away),
    which is what a gunslinger is -- he sees the same window and likes it more.
    """
    air = _catchAir(state, rec['slot'])
    band = next((b for b in THROW_DEPTH_BANDS if b[1] <= air < b[2]), THROW_DEPTH_BANDS[-1])[0]
    edges = THROW_WINDOW_EDGES
    # ⚠️ HE BELIEVES WHAT HE SAW ONLY AS FAR AS HIS EYES DESERVE. Reading the table at the window he
    # SEES treats a noisy look as the truth, and choosing among several such looks then finds
    # whichever he happened to overrate -- the winner's curse `frontOfficeBrain._deWinnersCurse`
    # already corrects for scouting. Measured the first time this ran: picks 6.9% -> 11.8% of aimed
    # throws. Standard shrink to the prior, with his own read error (`_seenOpenness`) as the noise,
    # so a sharp reader keeps nearly all of it and a poor one leans on what windows usually are.
    mu, sdTrue = THROW_WINDOW_PRIOR
    v = _fs.experienced(state.qb, state.qb.get('vision', state.qb.get('instinct', 78)))
    noise = READ_BLINDNESS * (1.0 - max(0.0, min(1.0, (v - 60.0) / 40.0)))
    trust = sdTrue * sdTrue / (sdTrue * sdTrue + noise * noise)
    believed = mu + trust * (float(seen) - mu)
    o = max(edges[0], min(edges[-1] - 1e-6, believed))
    i = next(j for j in range(len(edges) - 1) if edges[j] <= o < edges[j + 1])
    pC, pI, yac = THROW_OUTCOMES[band][i]
    if LANE_READ:
        pI = pI + _laneRead(state, rec['slot'])[1]            # picked in the lane (`_laneRead`)
    qb = state.field.get('qb')
    careless = 1.0 - 0.5 * (_fs.recklessOf(qb) if qb is not None else 0.5)
    sit = (getattr(state, 'concept', None) or {}).get('situation') or {}
    if THROW_VALUE_IN_POINTS and sit.get('ytg') is not None:
        # ⚠️ IN POINTS, AT THIS DOWN AND DISTANCE (owner, 2026-09-27: *"try the throw value model
        # again"*; play 1001: *"a caught ball in the endzone scores, there can't be any YAC"*). A
        # yard is not a yard: five of them on 3rd and 4 are a first down and on 3rd and 12 are a
        # punt, and a ball caught past the goal line is seven points whatever happens after it.
        down, ytg, yl = int(sit.get('down') or 1), float(sit['ytg']), float(sit['toEndzone'])
        inc = _epAfter(down, ytg, yl, 0.0)
        comp = TOUCHDOWN_POINTS if air >= yl else _epAfter(down, ytg, yl, air + yac)
        pick = -expectedPoints(1, 10.0, 100.0 - max(1.0, yl - air))
        return pC * (comp - inc) + pI * (pick - inc) * careless
    cost = TURNOVER_YARDS * careless
    return pC * (air + yac) - pI * cost


def _worthThrowing(state, rec, seen: float, holding: bool) -> bool:
    """Does this throw beat what else he could do: another read while he can wait, a throwaway
    when he cannot."""
    if seen is None or seen <= -1e8:
        return False
    sit = (getattr(state, 'concept', None) or {}).get('situation') or {}
    hold = THROW_HOLD_POINTS if (THROW_VALUE_IN_POINTS and sit.get('ytg') is not None) else THROW_HOLD_VALUE
    return _throwValue(state, rec, seen) >= (hold if holding else 0.0)


# ── expected points ───────────────────────────────────────────────────────────
# ⚠️ MEASURED, NOT CHOSEN: nflverse 2024 play-by-play, nflfastR's `ep`, mean by down, distance
# bucket and five-yard field-position bucket, garbage time excluded (`data/nfl_ep_table.json`). The
# passer prices a throw by what the field is worth after it, which is a fact about football.
THROW_VALUE_IN_POINTS = True
TOUCHDOWN_POINTS = 6.95          # six and the extra point at its real make rate
_EP = None


def _epTable():
    global _EP
    if _EP is None:
        import json as _json, os as _os
        doc = _json.load(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                                            'data', 'nfl_ep_table.json')))
        cells = {tuple(int(v) for v in k.split('|')): ep for k, (ep, _n) in doc['ep'].items()}
        _EP = (doc['ytgBuckets'], cells)
    return _EP


def expectedPoints(down: int, ytg: float, yardsToEndzone: float) -> float:
    """What a snap at this down, distance and field position is worth, in points."""
    buckets, cells = _epTable()
    yl = max(1.0, min(99.0, float(yardsToEndzone)))
    t = max(1, int(round(min(float(ytg), yl))))
    yb = min(19, (int(round(yl)) - 1) // 5)
    tb = next((i for i, (a, b) in enumerate(buckets) if a <= t <= b), len(buckets) - 1)
    d = max(1, min(4, int(down)))
    # the nearest cell that exists: the same down, near in distance first, then in field position
    best = None
    for (cd, ct, cy), ep in cells.items():
        if cd != d:
            continue
        cost = abs(ct - tb) * 1.0 + abs(cy - yb) * 1.5
        if best is None or cost < best[0]:
            best = (cost, ep)
    return best[1] if best else 0.0


def _epAfter(down: int, ytg: float, yardsToEndzone: float, gain: float) -> float:
    """Expected points after a play that gains `gain` yards from here, for the side with the ball."""
    left = yardsToEndzone - gain
    if left <= 0.0:
        return TOUCHDOWN_POINTS
    if gain >= ytg:
        return expectedPoints(1, min(10.0, left), left)
    if down >= 4:
        return -expectedPoints(1, 10.0, 100.0 - left)      # turnover on downs
    return expectedPoints(down + 1, ytg - gain, left)


def _patience(concept) -> int:
    """How many reads he works before he must let it go.

    ⚠️ THE CHECKDOWN IS NOT AN EXTRA BEAT. Counting the back as one more read gave every passer a
    beat longer in the pocket before he had to let it go -- measured, sacks on four-man rushes
    tripled (33 -> 105 of 1,200), every one of them a rusher shedding his block at ~2.4s and
    arriving at ~3.0s while the passer was still reading. The outlet is what he goes to WHEN he
    is out of time (`_bestLookSoFar`), not a read the clock waits for.
    """
    return int(concept.get('patience', 3))


def _screenTargets(state, concept):
    """Who he can throw to from the pocket: everybody -- or, on a screen, the screen's own read (`SCREEN_ONE_READ`). The
    rush is let in on a screen on purpose and his answer to it is the screen; answered at whoever he glanced at, a back
    screen went to a clearing go route on 125 of 400 calls. Out of the pocket, a play broken down, he throws to anybody."""
    if not (SCREEN_ONE_READ and (concept or {}).get('screen')):
        return state.receivers
    order = {s for s in ((concept or {}).get('order') or ()) if s}
    return [r for r in state.receivers if r['slot'] in order] or state.receivers


def _progression(state, concept):
    """The receivers in the order he reads them."""
    order = [s for s in (concept.get('order') or ()) if s] or [r['slot'] for r in state.receivers]
    bySlot = {r['slot']: r for r in state.receivers}
    # ⚠️ A slot the progression never names is still a live receiver -- the back leaking
    # out of protection is not in the authored read order and is exactly who a quarterback
    # dumps it to. He is the LAST read, by design, which is what a checkdown is.
    chain = [bySlot[s] for s in order if s in bySlot]
    if not (SCREEN_ONE_READ and (concept or {}).get('screen')):
        chain += [r for r in state.receivers if r['slot'] not in order]
    # ⚠️ (A SCREEN IS ITS OWN READ, owner 2026-10-18: on a back screen the passer went on from the back to the two go routes
    # appended here as checkdowns -- 148 of 311 throws went to a wide receiver -- instead of the screen or the ball away)
    # ⚠️ A SIDELINE CALL READS THE OUTSIDE BREAKS FIRST (2026-09-27, light games). The game's play
    # caller decides the offense wants a ball it can take out of bounds (`Game._shouldTargetSideline`)
    # and the legacy resolver honored it; the physical passer read his authored order regardless.
    # The routes that break toward the boundary come first, each group in its authored order.
    sit = (concept or {}).get('situation') or {}
    if sit.get('sideline'):
        import routes as _routes
        out = lambda r: (_routes.ROUTE_TREE.get(r.get('route') or '') or {}).get('break') == 'out'
        chain = [r for r in chain if out(r)] + [r for r in chain if not out(r)]
    return chain


def _bestLookSoFar(state, concept, readCheckpoint):
    """When he has to let it go: the best man among the reads he has made.

    ⚠️ THE FORCED THROW WENT TO WHOEVER HE HAPPENED TO BE LOOKING AT. `_read`'s docstring has
    always said he still sees the men he has passed, and the code returned only the current
    read -- so a passer made to throw at his second read threw to the second read however
    covered, with the first read running free in his memory. Measured on real rosters,
    2026-09-25: **63% of forced throws went to someone other than the most open receiver**, and
    48% of them into a window under 10 of 100 (27% completed, 14% intercepted). A quarterback
    forced to throw throws to the best thing he has seen, which is still his read and still
    what he SEES, never the truth.

    ⚠️ ON THE IMPRESSION HE FORMED WHEN HE READ HIM, NOT A FRESH LOOK AT EACH. Re-reading every
    man and keeping the best is a maximum over noisy draws, which selects for whichever look he
    happened to misjudge upward -- the winner's curse the front office already paid for. His
    choice is his memory of each read; the ball is still thrown into what is there now.
    """
    chain = _progression(state, concept)
    if not chain:
        return None, -1.0, -1e9
    upTo = min(max(0, readCheckpoint - 1), len(chain) - 1)
    looks = getattr(state, 'looks', None) or {}
    best, bestScore = (None, -1.0, -1e9), -1e9
    outlets = set(concept.get('checkRelease') or ())
    for i, r in enumerate(chain):
        seen = looks.get(r['slot'])
        # ⚠️ THE OUTLET IS ALWAYS IN HIS PICTURE ONCE HE IS OUT. A checkdown is the one man a
        # passer never has to find -- he knows where the back releases to, which is the point of
        # having him -- so under pressure he is a candidate before the progression reaches him.
        if seen is None and r['slot'] in outlets and i > upTo:
            o = _fieldOpenness(state, r['slot'])
            if o is not None:
                seen = _seenOpenness(state, o, r['slot'])
                looks[r['slot']] = seen
        if seen is None or (i > upTo and r['slot'] not in outlets):
            continue
        o = _fieldOpenness(state, r['slot'])
        if o is None:
            continue
        # ⚠️ RANKED BY WHAT THE THROW IS WORTH, not by the window alone: a deep man in a tight
        # window can beat a checkdown in a wide one. A fixture with its own bar keeps the window.
        score = seen if _byWindow(concept) else _throwValue(state, r, seen)
        if best[0] is None or score > bestScore:
            best, bestScore = (r, o, seen), score
    return best


READ_WAITS_FOR_BREAK = True      # the progression holds on a man until he has broken (`_hasShownRoute`)
READ_WAIT_MAX = 1.0              # ...but no longer than this: a route that never breaks is read anyway


# ⚠️ THE PUMP FAKE (owner, 2026-10-16: the QB arsenal). On a read he is passing on -- the man is covered and he has reads
# to come -- a passer who owns it (`field_state.QB_ARSENAL_AXES`) may pump at him on his willingness (`flairOf`): every
# defender who believes the stare at that man (`readsTheEyes`) bites as if the ball were coming and keeps driving on it
# `PUMP_BITE_SECONDS` longer before he looks again, and the passer has spent `PUMP_SECONDS` with the ball cocked. Once a
# play, on the play's private dice.
PUMP_FAKE = _os.environ.get('FLOOS_PUMP_FAKE', '1') not in ('0', 'False')
PUMP_SECONDS = 0.3
PUMP_TRY = float(_os.environ.get('FLOOS_PUMP_TRY', '0.3'))
PUMP_TRY_FLAIR = 0.4
PUMP_BITE_SECONDS = float(_os.environ.get('FLOOS_PUMP_BITE', '0.4'))


def _pumpFake(st, best) -> bool:
    """He pumps at the covered man he is on (`PUMP_FAKE`); True if he did."""
    fld = st.field
    qa = fld.get('qb') if fld is not None else None
    if (not PUMP_FAKE or qa is None or best is None or getattr(st, 'pumped', False) or fld.ball is not None
            or 'pump fake' not in _fs.qbArsenalOf(qa)):
        return False
    st.pumped = True
    rr = _fs.sideRandom(fld, 'qb', 'pump')
    if rr is None or rr.random() >= PUMP_TRY + PUMP_TRY_FLAIR * _fs.flairOf(qa):
        return False
    bit = []
    for d in fld.side(_fs.DEFENSE):
        if d.downFor <= 0.0 and _fs.readsTheEyes(d, fld) == best['slot']:
            d.sinceDecision -= PUMP_BITE_SECONDS          # he drives on the pump: his next look comes late
            bit.append(d.slot)
    st.busyUntil = max(st.busyUntil, st.now + PUMP_SECONDS)
    # a rusher reading his eyes leaves his feet at it too; the film names the man in coverage who bit, if one did
    bit.sort(key=lambda sl: getattr(fld.get(sl), 'engagedWith', None) is not None or sl in _fs.DEFENSE_LINE or sl == 'de')
    fld.moveLog = getattr(fld, 'moveLog', []) + [('qb', bit[0] if bit else None, 'pump fake')]
    return True


# ⚠️ BUILT AND OFF (2026-10-16): owned, the look-off left most passers staring their man down and the league moved --
# sacks 6.5 -> 7.0% (NFL 6.4), Y/A 9.50 -> 9.26, INT 2.26 -> 2.12% -- and not through the defense: reading a plain stare
# half as often (`field_state.STARE_READ_SCALE` 0.5) left sacks at 7.0%. His head follows the eyes he shows
# (`Passer._toward`), so the look-off also sets what HE sees; that wants understanding before it is fitted.
LOOK_OFF_OWNED = _os.environ.get('FLOOS_LOOK_OFF_OWNED', '0') not in ('0', 'False')   # (`_lookOff`)


LOOKOFF_DOWNFIELD = _os.environ.get('FLOOS_LOOKOFF_DOWNFIELD', '1') not in ('0', 'False')   # (`_lookOff`)
LOOKOFF_MIN_AHEAD = 2.0          # yards in front of the passer a decoy must be
LOOKOFF_COMES_BACK = _os.environ.get('FLOOS_LOOKOFF_BACK', '1') not in ('0', 'False')   # (`_throwingMotion`)


def _lookOff(state, qb, read, readCheckpoint):
    """A decoy for his eyes while he works `read`, or None: a skilled passer looks off.

    ⚠️ THE BETTER PASSER HIDES WHERE HE IS GOING (owner, 2026-09-27: *"more skilled QBs can be better
    at disguising their reads and not telegraphing where they will throw"*). With defenders reading
    his eyes (`field_state.readsTheEyes`), a passer who stares his man down tells the coverage where
    the ball is going. On a share of his reads set by his instinct and vision he shows the receiver
    furthest across the field from the one he is really reading. `QB_LOOKOFF_MAX` is a new constant
    with no measurement behind it: the share for the best passer in the league. The choice comes off
    the private stream (`sideRandom`), so it cannot re-deal the play.
    """
    q = state.qb
    # ⚠️ OWNED (owner, 2026-10-16: the QB arsenal): only a passer with the look-off in his arsenal (vision over agility)
    # disguises his reads; the rest stare their man down (`LOOK_OFF_OWNED`)
    if LOOK_OFF_OWNED and _fs.ARSENAL and 'look off' not in _fs.qbArsenalOf(qb):
        return None
    skill = max(0.0, min(1.0, ((float(q.get('instinct', 80.0)) + float(q.get('vision', q.get('instinct', 80.0)))) / 2.0
                               - 60.0) / 40.0))
    rng = _fs.sideRandom(state.field, 'qb', 'lookoff', read, readCheckpoint)
    if rng is None or rng.random() >= _fs.QB_LOOKOFF_MAX * skill:
        return None
    target = state.field.get(read)
    if target is None:
        return None
    base = _math.atan2(target.y - qb.y, target.x - qb.x)
    best, far = None, 0.0
    for r in _screenTargets(state, getattr(state, 'concept', None)):
        a = state.field.get(r['slot'])
        if a is None or r['slot'] == read:
            continue
        # ⚠️ A DECOY IS DOWNFIELD (owner, 2026-12-07, game 211 Q2 9:47: *"the QB is facing the wrong direction when they
        # throw the ball"*). The furthest man by angle from a read out wide was his own back, a yard and a half behind him,
        # so he turned his hips to his backfield to "look off" the safety. A look-off sells a throw; only a man in front
        # of him can be one (`LOOKOFF_MIN_AHEAD`).
        if LOOKOFF_DOWNFIELD and a.x < qb.x + LOOKOFF_MIN_AHEAD:
            continue
        off = abs((_math.atan2(a.y - qb.y, a.x - qb.x) - base + _math.pi) % (2 * _math.pi) - _math.pi)
        if off > far:
            best, far = r['slot'], off
    return best


def _screenSetsInTime(fld, a, job) -> bool:
    """Will the receiver screen man be set on his spot by the time a ball thrown now gets to him (`SCREEN_QUICK`)."""
    qb = fld.get('qb')
    if qb is None:
        return False
    _pos, setAt = job._ghost(a, fld, 2.0, untilBreak=True)
    if setAt is None:
        return False
    _catch, arrive, _flight = _timedCatch(fld, a, qb, a.slot, motion=(THROW_MOTION_SECONDS if THROW_MOTION else 0.0))
    return setAt - fld.clock <= arrive


def _hasShownRoute(state, concept, readCheckpoint, record=True) -> bool:
    """Has the man he is about to read shown his route -- reached his break, or is he a route that
    is read in flight (a go, a post) and so is showing it from the snap."""
    chain = _progression(state, concept)
    if not chain:
        return True
    r = chain[min(max(0, readCheckpoint - 1), len(chain) - 1)]
    a = state.field.get(r['slot'])
    # ⚠️ A SCREEN BACK STILL BLOCKING IS NOT A READ YET (2026-09-28): the play is to let the rush in
    # and wait for him to get out, and a passer who looked at him in protection threw it into the
    # scrum before he had left.
    # ⚠️ AND ONCE HE HAS LEFT, HE IS SHOWN. His spot is the play, so the passer does not wait to see
    # him get there: he throws a timing ball to meet him as he turns (`_timedCatch`). Waiting for the
    # break put the ball out at a median 3.5s against a rush already on the passer at 2.1s.
    if a is not None and isinstance(a.objective, _fs.ScreenRelease):
        return a.objective.released or a.objective.committed
    job = _fs.liveObjective(a) if a is not None else None
    if not isinstance(job, _fs.RunRoute):
        return True
    if SCREEN_THROWN_ON_THE_SET and job.route in _fs.SCREEN_COME_PACE:
        # ⚠️ A SCREEN IS THROWN WHEN HE HAS SET, NOT FROM THE SNAP (owner, 2026-10-18: *"yes go ahead with both"*). Read
        # in flight like a go, it was shown from the snap and the ball went at 1.18 s wherever he was: from a spot a yard
        # back he walked two past the line meeting it, from three back he was still backing up. The NFL's is thrown at
        # 1.4 s as he sets and caught 1.2 behind the line coming forward (`tools/nfl_reference/bdb_screen.py`).
        if job.brokeOn is not None:
            return True
        # ⚠️ ...AND A QUICK SCREEN IS THROWN AS HE GETS THERE (owner, 2026-11-19, `field_state.SCREEN_QUICK`): waiting to see
        # him set and then winding up put the ball out at 1.55-1.68 s. He knows the spot, so the ball goes once he will be
        # on it by the time it gets there: his set no later than the throw's motion and flight.
        return _fs.SCREEN_QUICK and job.route == 'nowScreen' and _screenSetsInTime(state.field, a, job)
    _qa = state.field.get('qb') if getattr(state, 'field', None) is not None else None
    if ownsAnticipation(_qa):
        # ⚠️ ANTICIPATION (owner, 2026-10-16: the QB arsenal): he throws before the break, any route -- shown once the break
        # is the motion and a beat away, so the ball is there as his man turns -- and does not wait for a man breaking
        # across the field to finish his turn (`ANTICIPATION_READ_AHEAD`)
        if job.brokeOn is not None:
            return True
        brokeAt = job.breakEta(a, state.field)
        if brokeAt is not None and brokeAt - state.field.clock <= ANTICIPATION_READ_AHEAD:
            return True
    if (PASSER_THROWS_THE_STOP and job.brokeOn is None and job.stopsAtBreak() and job.isTiming()
            and getattr(state, 'field', None) is not None):
        # ⚠️ A STOP ROUTE IS READ BEFORE IT STOPS (2026-10-12, release timing). Read only once he had stopped, the ball
        # could not leave before his stop plus the throwing motion, however early the release was asked for; the NFL's
        # passers have a hitch out 0.2 s before it (`bdb2026_release_timing`). He knows where the route stops: it is
        # shown once the stop is a look, the motion and the lead away (`PASSER_STOP_READ_AHEAD`).
        brokeAt = job.breakEta(a, state.field)
        if brokeAt is None:
            _pos, brokeAt = job._ghost(a, state.field, 2.0, untilBreak=True)
        if brokeAt is not None and brokeAt - state.field.clock <= (
                (THROW_MOTION_SECONDS if THROW_MOTION else 0.0) + PASSER_STOP_LEAD + PASSER_STOP_READ_AHEAD):
            return True
    if job.brokeOn is not None and PASSER_SEES_THE_TURN and job.turnsAcross():
        # ⚠️ A BREAK ACROSS THE FIELD IS SHOWN WHEN HE HAS TURNED, NOT WHEN HE STARTS TO (2026-10-12, release timing). The
        # route counted as shown the moment it began its break, so on a slant, a dig or an out the read -- and the throw a
        # motion later -- came as the turn first showed: thrown 0.0-0.1 s after it (`bdb2026_release_timing`) against the
        # NFL's 0.3 / 0.4 / 0.4, and the corner covering him had not yet turned with him when the ball was in the air
        # (`bdb2026_break_reaction`). Run as a curve, he is across the field a beat after his break begins; the passer
        # reads him once he is -- half his speed across it, the turn the NFL's break is timed by.
        return job.hasTurned(a)
    if job.brokeOn is not None or job.lookingSince() == 0.0:
        return True
    if not record:
        # asked without starting his wait on this man (`_eyesOnRead`): the wait starts when the read comes due
        since = getattr(state, '_readWaitStart', {}).get(r['slot'])
        return since is not None and state.now - since >= READ_WAIT_MAX
    if not hasattr(state, '_readWaitStart'):
        state._readWaitStart = {}
    return state.now - state._readWaitStart.setdefault(r['slot'], state.now) >= READ_WAIT_MAX


# ⚠️ HIS EYES ARE ON HIS READ FROM THE SNAP, NOT FROM THE MOMENT HE ANSWERS IT (owner, 2026-10-13, the deep safety). The
# read loop's own note says "his eyes are on his first read from the snap", but they were set only inside `_read`, when
# a read was answered -- so his head came round to a man the instant he decided on him, a beat before the ball came out
# (traced in the safety drill: eyes set at 2.88 s, thrown at 3.17), and a defender reading his eyes (`readsTheEyes`) had
# nothing to read until it was too late to use. He works the read he is on: the first once its man shows his route, the
# next as soon as the one before is answered and not thrown.
PASSER_EYES_ON_READS = _os.environ.get('FLOOS_PASSER_EYES_ON_READS', '1') not in ('0', 'False')


def _eyesOnRead(state, concept, answered):
    """Put his eyes on the read after the `answered` ones (`Passer.eyes`, `shownEyes`, `shownSince`)."""
    qb = state.field.get('qb') if getattr(state, 'field', None) is not None else None
    job = getattr(qb, 'objective', None) if qb is not None else None
    if job is None or not hasattr(job, 'eyes') or getattr(job, 'scrambling', False):
        return
    chain = _progression(state, concept)
    if not chain:
        return
    # ⚠️ AND NOT UNTIL THE MAN HAS SHOWN HIS ROUTE -- the read waits for it (`READ_WAITS_FOR_BREAK`), and so do his eyes.
    # On a man from the snap, he stared down his first read for three seconds and the deep safety, reading it, went 15 yd
    # across by the release (NFL Cover 1: 1.4, starting ~0.9 s before it). Before the man shows it he looks downfield.
    if READ_WAITS_FOR_BREAK and not _hasShownRoute(state, concept, answered + 1, record=False):
        return
    slot = chain[min(answered, len(chain) - 1)]['slot']
    if job.eyes != slot:
        job.eyes = slot
        job.shownEyes = _lookOff(state, qb, slot, answered + 1) or slot
        job.shownSince = state.field.clock


def _deepShot(st, qb, rng):
    """The deep shot, his call (`DEEP_SHOT`): a receiver whose catch point is `DEEP_SHOT_AIR`+ downfield, one on one -- his
    man within `DEEP_SHOT_SEP` and trailing or level, not over the top -- and he rolls ONCE per man per play on giving him
    a chance, with odds from his boldness (flair, the lack of discipline) and his arm. Returns (receiver, openness) or
    None. ⚠️ ONCE PER MAN: a roll asked every read is a hazard rate, and a small chance adds up over a play."""
    fld = st.field
    tried = st.__dict__.setdefault('_shotsRolled', set())
    disc = max(0.0, min(1.0, (float(getattr(qb, 'discipline', 80.0)) - 60.0) / 40.0))
    arm = max(0.0, min(1.0, (float(getattr(qb, 'armStrength', 80.0)) - 60.0) / 40.0))
    bold = DEEP_SHOT_FLAIR * _fs.flairOf(qb) + DEEP_SHOT_DISCIPLINE * (1.0 - disc) + DEEP_SHOT_ARM * arm
    for rec in st.receivers:
        slot = rec['slot']
        if slot in tried:
            continue
        r = fld.get(slot)
        if r is None or not isinstance(_fs.liveObjective(r), _fs.RunRoute):
            continue
        air = _catchAir(st, slot)
        if air < DEEP_SHOT_AIR:
            continue
        ds = [d for d in fld.side(_fs.DEFENSE)]
        if not ds:
            continue
        man = min(ds, key=lambda d: _math.hypot(d.x - r.x, d.y - r.y))
        sep = _math.hypot(man.x - r.x, man.y - r.y)
        if sep > DEEP_SHOT_SEP or man.x > r.x + DEEP_SHOT_OVER_TOP:
            continue
        if any(d.x > r.x + DEEP_SHOT_OVER_TOP and abs(d.y - r.y) < DEEP_SHOT_HELP_WIDTH
               and d.x - r.x < DEEP_SHOT_HELP_DEPTH for d in ds):
            continue                                  # a man over the top of him: no shot
        if _beyondHisArm(qb, _timedCatch(fld, r, qb, slot, motion=(THROW_MOTION_SECONDS if THROW_MOTION else 0.0))[0]):
            continue                                  # past his arm (`ARM_KNOWS_RANGE`)
        tried.add(slot)
        odds = DEEP_SHOT_ODDS * _math.exp(DEEP_SHOT_BOLD_K * (bold - 0.5))
        if rng.random() < min(0.95, odds):
            o = _fieldOpenness(st, slot)
            return rec, (o if o is not None else 0.0)
    return None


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
    # ⚠️ EVERY PLAY HAS A PROGRESSION. A concept with no authored order used to fall back to
    # scanning every receiver through the abstract separation model (`_resolveCoverage`), so
    # the fixture and `realroster_check` -- neither passes an order -- measured the pass read
    # on the old model rather than the field. The receivers in the order they are listed ARE
    # an order.
    chain = _progression(state, concept)
    if not chain:
        return None, -1.0, -1e9

    # One read per beat, and the question is yes or no. He is on exactly one man.
    at = min(max(0, readCheckpoint - 1), len(chain) - 1)
    r = chain[at]
    # his eyes follow the progression (`Passer.look`)
    qb = state.field.get('qb') if getattr(state, 'field', None) is not None else None
    if qb is not None and hasattr(qb.objective, 'eyes') and qb.objective.eyes != r['slot']:
        job = qb.objective
        job.eyes = r['slot']
        job.shownEyes = _lookOff(state, qb, r['slot'], readCheckpoint) or r['slot']
        job.shownSince = state.field.clock
    # rolling, a man he cannot throw to on the run -- back across his body, or behind the line -- is not there (`Passer.rolling`)
    if (qb is not None and getattr(qb.objective, 'rolling', 0.0) and not getattr(qb.objective, 'scrambling', False)
            and not getattr(qb.objective, 'launched', False) and not _throwableOnTheRun(state, qb, r['slot'])):
        return None, -1.0, -1e9
    o = _fieldOpenness(state, r['slot'])
    # ⚠️ AND HE ANSWERS ON WHAT HE SEES. `_seenOpenness` existed, was vision-scaled, and was
    # called ZERO times on the live path -- both of its call sites sat in branches
    # production never reaches, so no quarterback in the league had vision at all.
    if o is None:
        return None, -1.0, -1e9               # he is on a man who is not out yet
    seen = _seenOpenness(state, o, r['slot'])
    if hasattr(state, 'looks'):
        state.looks[r['slot']] = seen
    return r, o, seen


# ⚠️ A THROW TAKES TIME TO GET OFF (owner, 2026-09-30, after "see if we can model fumbles on sacks if the QB is about to
# throw"). The ball left the instant he decided, so nobody was ever hit mid-throw -- yet 9.4% of throws went out with an
# unblocked rusher arriving within 0.3 s (scratchpad throwhit.py). The motion is THROW_MOTION_SECONDS of the field still
# running with the ball in his hand, and the rush is read through it exactly as in the pocket: a man who gets home while
# he is winding up sacks him with the ball cocked in one hand (`stripOnSack(windup=True)`); one who gets home in the last
# QB_ARM_FORWARD_SECONDS hits him as it comes out -- the ball is gone, thrown under duress (`forced`, `pressuredNow`).
# A timed throw starts its motion that much before its release, so the ball still leaves on the break.
PASSER_THROWS_THE_STOP = _os.environ.get('FLOOS_PASSER_THROWS_STOP', '1') not in ('0', 'False')   # (`_onTimeRelease`)
PASSER_STOP_LEAD = 0.2           # seconds before his stop the ball comes out of the hand
PASSER_STOP_MAX_FLIGHT = 1.2     # ...on a ball in the air no longer than this
PASSER_STOP_READ_AHEAD = 0.25    # ...read a look before that (`_hasShownRoute`)
PASSER_SEES_THE_TURN = _os.environ.get('FLOOS_PASSER_SEES_TURN', '1') not in ('0', 'False')   # (`_hasShownRoute`)
THROW_MOTION = _os.environ.get('FLOOS_THROW_MOTION', '1') not in ('0', 'False')
THROW_MOTION_SECONDS = 0.30
THROW_MECHANICS = _os.environ.get('FLOOS_THROW_MECHANICS', '1') not in ('0', 'False')   # (`_throwingMotion`)
THROW_STEP_YARDS = 10.0          # his feet drive toward his man through the motion (far enough not to brake onto it)
THROW_LEGS_SHARE = float(_os.environ.get('FLOOS_THROW_LEGS_SHARE', '0.1'))   # of the ball's speed his legs give it
THROW_IMBALANCE_SPREAD = float(_os.environ.get('FLOOS_THROW_IMBALANCE_SPREAD', '0.3'))   # release sd x (1 + this x imbalance)
THROW_FLINCH = _os.environ.get('FLOOS_THROW_FLINCH', '1') not in ('0', 'False')   # (`_flinchFrom`)
THROW_FLINCH_YARDS = 3.0         # a free rusher this close as he throws can make him flinch away
THROW_FLINCH_SHARE = float(_os.environ.get('FLOOS_THROW_FLINCH_SHARE', '4.0'))   # ...this x (nearness x lack of poise), capped at all of it
THROW_FLINCH_SPREAD = float(_os.environ.get('FLOOS_THROW_FLINCH_SPREAD', '1.0'))   # release sd x (1 + this x his flinch)
THROW_FLINCH_JUDGE = float(_os.environ.get('FLOOS_THROW_FLINCH_JUDGE', '0.15'))   # lead and carry sd x (1 + this x his flinch)
# ⚠️ IN THE GRASP HE GETS IT OFF, BUT NOT WELL (owner, 2026-10-29: *"yes take on the miss under pressure"*). A passer a
# rusher has hold of (`wrapping`) still throws (`_throwingMotion`: forced, under duress) -- and threw it as well as from a
# clean pocket: of the sim's throws with a rusher inside 1.5 yd, 62% were made in a man's grasp, caught 59% and picked
# 7.1%, where the NFL completes 35% with a rusher that close and 39% when PFF charged a hit (BDB 2023,
# `bdb2023_throw_pressure.py`). His feet and his trunk are the man's, so his release spreads like an off-platform throw
# (the flinch and the imbalance beside it). ⚠️ ANCHORED, NOT DERIVED, like `SACK_STRIP_K`: set against those NFL rates.
# ⚠️ ZERO, AND WHY (2026-10-29): spreading the held release only moved the misses onto defenders -- 1x: caught 56% / picked
# 10.9%; 2x: 53% / 7.2%; 4x: 38% / 10.1%, against the NFL's 39% / 5.2% with the passer hit. The decision is the lever
# (`HELD_THROWS_AWAY`), not the miss.
THROW_HELD_SPREAD = float(_os.environ.get('FLOOS_THROW_HELD_SPREAD', '0.0'))
# ⚠️ OFF, AND WHY (2026-10-29). Held, his own throws come right: caught 59 -> 38% (NFL 39% hit), picked 7.1 -> 6.5% (5.2).
# The league does not: 3 seeds x 60, throwaways 7.8 -> 10.5% of attempts (NFL 4.1), completion 64.4 -> 61.2 (65), Y/A 7.08
# -> 6.68 (7.1), INT 3.31 -> 3.21. The NFL's hit passer mostly throws a bad ball that falls incomplete; ours, given the
# choice, throws it away -- and a bad ball here is either in a defender's reach or deliberate. That is the open question.
HELD_THROWS_AWAY = _os.environ.get('FLOOS_HELD_AWAY', '0') not in ('0', 'False')   # (`_resolveThrow`)
ROLLOUT_SET_SHARE = 1.5         # a rollout is planted once he is down to this x his stepping pace (`_onTimeRelease`)
THROW_STEP_PACE = float(_os.environ.get('FLOOS_THROW_STEP_PACE', '2.0'))     # yd/s: the pace of a step into a throw
THROW_STEP_REF = float(_os.environ.get('FLOOS_THROW_STEP_REF', '2.0'))       # yd/s toward his man at the release: all of it


def _flinchFrom(fld, q):
    """(away x, away y, share): the way away from the nearest free rusher and how much of his step goes there -- the
    rusher's nearness inside `THROW_FLINCH_YARDS`, times how much he lacks poise."""
    if not THROW_FLINCH:
        return 0.0, 0.0, 0.0
    best, bd = None, THROW_FLINCH_YARDS
    for d in fld.side(_fs.DEFENSE):
        if getattr(d, 'engagedWith', None) is not None or getattr(d, 'downFor', 0.0) > 0.0:
            continue
        g = _math.hypot(d.x - q.x, d.y - q.y)
        if g < bd:
            best, bd = d, g
    if best is None:
        return 0.0, 0.0, 0.0
    near = 1.0 - bd / THROW_FLINCH_YARDS
    nerves = 1.0 - _norm(float(getattr(q, 'poise', 80.0)))
    ax, ay = q.x - best.x, q.y - best.y
    an = _math.hypot(ax, ay) or 1.0
    return ax / an, ay / an, max(0.0, min(1.0, near * nerves * THROW_FLINCH_SHARE))


def _throwingMotion(state, rng, receiver=None):
    """Run the windup. Returns 'sack' (the result is on `state`), or None and the ball goes (maybe under a hit)."""
    fld = state.field
    arrivals = getattr(state, '_arrivals', None)
    t0 = fld.clock
    obs = getattr(state, '_observer', None)
    q = fld.get('qb')
    # ⚠️ HE COMES BACK TO HIS MAN TO THROW TO HIM (same report): his hips square to where his eyes show (`Passer.facing`),
    # and nothing brought them back from a look-off, so the ball left with him facing the decoy and he turned to the
    # target only after it was gone. The windup starts with his eyes on the man he is throwing to; a defender reading his
    # eyes sees it then, a reaction later (`readsTheEyes`).
    job = _fs.liveObjective(q) if q is not None else None
    if (LOOKOFF_COMES_BACK and receiver is not None and job is not None and hasattr(job, 'shownEyes')
            and receiver.get('slot') and job.shownEyes != receiver['slot']):
        job.eyes = job.shownEyes = receiver['slot']
        job.shownSince = fld.clock
    # ⚠️ HE STEPS INTO THE THROW, AND HIS BODY DECIDES HOW MUCH OF IT HE GETS (owner, 2026-10-13: *"being on the move
    # would have an effect on pass quality ... balance I'm sure will play a part"*, option 2, through balance). A throw's
    # power is partly his legs: through the motion his feet drive toward his man, and the body does what it can --
    # standing or moving with the throw he gets all of it; moving across it he redirects only what his grip allows;
    # moving back against it he must brake first. Braking and turning at his grip build his balance meter, on for him
    # through the motion (`Actor.balanceOn`). At the release his drive toward the target sets the legs' share of the
    # ball's speed (`throwPower`, `field_state.solveThrow`) and his imbalance spreads the release (`_resolveThrow`).
    rcv = fld.get(receiver['slot']) if (THROW_MECHANICS and receiver is not None and q is not None) else None
    keptSpeed = getattr(q, 'chosenSpeed', None) if q is not None else None
    if rcv is not None:
        # his balance as he comes into the throw is his (on all play: `field_state.PASSER_BALANCE`); on only for the
        # motion, it starts clean
        if not getattr(q, 'balanceOn', False):
            q.imbalance = 0.0
        q.balanceOn, q.throwFlinch = True, 0.0
        q.effort = None                      # into the throw with all he has: a big redirection is at his limit
    while fld.clock - t0 < THROW_MOTION_SECONDS - 1e-9:
        step = None
        if rcv is not None:
            dx, dy = rcv.x - q.x, rcv.y - q.y
            dn = _math.hypot(dx, dy) or 1.0
            # ⚠️ A STEP INTO IT, NOT A SPRINT AT IT, AND EASED OVER THE MOTION. The body changes velocity at its full grip
            # whatever it is asked (nothing chooses a gentler plant: the backpedal drill), so asked for the step outright
            # every throw was a maximum effort and filled his meter. He eases toward it instead -- his stepping pace toward
            # his man, or what he already has that way -- spreading the change over what is left of the motion: an easy
            # change is inside his grip and costs him no balance; a big one (braking against his momentum, reversing
            # across it) is at the limit, and does.
            ux, uy = dx / dn, dy / dn
            # ⚠️ UNDER A RUSH HE MAY NOT STEP INTO IT -- AND THAT IS HIS POISE (owner, 2026-10-13: *"give poise a role in
            # the throw under pressure"*). NFL 2021 (BDB 2023, `bdb2023_throw_pressure.py`): with a rusher within 1.5 yd at
            # the release the ball comes off the hand 12% slower (19.6 yd/s against 22.4 clean) and the bad throws get
            # worse (miss p75 3.00 against 2.29) while the typical one does not (median 1.55 against 1.64) -- a passer
            # flinching away, not a passer aiming worse. The closer the free man, the more of his step goes away from him
            # instead of to his man (`THROW_FLINCH_YARDS`), by as much as he lacks poise; the body does the rest -- the
            # drive he loses is power (`throwPower`), the turn and the brake are his balance (the spread).
            ax, ay, flinch = _flinchFrom(fld, q)
            q.throwFlinch = max(float(getattr(q, 'throwFlinch', 0.0) or 0.0), flinch)
            if flinch > 0.0:
                bx, by = ux * (1.0 - flinch) + ax * flinch, uy * (1.0 - flinch) + ay * flinch
                bn = _math.hypot(bx, by) or 1.0
                ux, uy = bx / bn, by / bn
            want = max(THROW_STEP_PACE, q.vxs * ux + q.vys * uy)
            left = max(_fs.STEP_SECONDS, THROW_MOTION_SECONDS - (fld.clock - t0))
            k = min(1.0, _fs.STEP_SECONDS / left)
            cx, cy = q.vxs + (ux * want - q.vxs) * k, q.vys + (uy * want - q.vys) * k
            cn = _math.hypot(cx, cy)
            if cn > 1e-6:
                step = {'qb': (q.x + cx / cn * THROW_STEP_YARDS, q.y + cy / cn * THROW_STEP_YARDS)}
                q.chosenSpeed = cn
            else:
                step = {'qb': (q.x + ux * THROW_STEP_YARDS, q.y + uy * THROW_STEP_YARDS)}
                q.chosenSpeed = THROW_STEP_PACE
        left = THROW_MOTION_SECONDS - (fld.clock - t0)
        box = {}
        if PHYSICAL_SACKS and q is not None:
            q.windup = left > _fs.QB_ARM_FORWARD_SECONDS      # the ball cocked in one hand, until his arm comes forward
        fld.step(min(_fs.STEP_SECONDS, left), targets=step,
                 onStep=(_pocketContest(state, rng, box) if PHYSICAL_SACKS and left > _fs.QB_ARM_FORWARD_SECONDS
                         else None))
        state.now = fld.clock
        if obs is not None:
            obs(state, 'throwing')
        if box:
            if q is not None:
                q.windup = False
            _finishSack(state, box, rng)
            return 'sack'
        if PHYSICAL_SACKS:
            if _qbWrapped(state):
                state.forced = True                           # he gets it off with a man on him
                state.pressured = state.pressuredNow = True
            continue
        arrived, disrupting = _fieldRush(state)
        if disrupting:
            state.pressured = state.pressuredNow = True
        if arrived is None or (arrivals is not None and arrived in arrivals):
            continue
        if arrivals is not None:
            arrivals.add(arrived)
        state.pressures += 1
        if _survivesPressure(state, _rusherRating(state, arrived), rng):
            continue
        left = THROW_MOTION_SECONDS - (fld.clock - t0)
        if left <= _fs.QB_ARM_FORWARD_SECONDS:
            state.hitAsHeThrew = arrived          # his arm was coming forward: it is a pass, thrown as he is hit
            state.forced = True
            state.pressured = state.pressuredNow = True
            return None
        state.outcome, state.sackedBy = 'sack', arrived
        if _fs.stripOnSack(fld, fld.get('qb'), fld.get(arrived), windup=True):
            carried = _afterFumble(fld, rng, fld.los, None, [], None, None,
                                   (lambda _f, label: obs(state, label)) if obs else None, 10.0, False)
            state.carry = {k: carried.get(k) for k in ('fumble', 'possessionLost', 'spotReal',
                                                      'touchdown', 'safety', 'touchback')}
            state.now = fld.clock
        return 'sack'
    q = fld.get('qb')
    if q is not None:
        q.windup = False
        if rcv is not None:
            dx, dy = rcv.x - q.x, rcv.y - q.y
            dn = _math.hypot(dx, dy) or 1.0
            drive = (q.vxs * dx + q.vys * dy) / dn                # his speed toward his man as it leaves his hand
            ref = THROW_STEP_REF
            q.throwDrive = drive
            q.throwPower = (1.0 - THROW_LEGS_SHARE) + THROW_LEGS_SHARE * max(0.0, min(1.0, drive / ref))
            q.releaseImbalance = float(getattr(q, 'imbalance', 0.0))
            q.releaseHeld = any(d.wrapping == 'qb' for d in fld.side(_fs.DEFENSE))   # a man has hold of him (`THROW_HELD_SPREAD`)
            q.balanceOn = bool(_fs.PASSER_BALANCE)
            q.chosenSpeed = keptSpeed
    return None


# ⚠️ A BALL GOING OVER HIM IS CAUGHT AS IT GOES OVER HIM, NOT AFTER (owner, 2026-10-15, seed 20261221: *"the pass seems
# to go over the RB and it shows the ball past the receiver, and then snaps back to the receiver"*). A ball thrown past
# him was caught at its deepest point inside his reach on the way (`FS.CATCH_PATH_BEFORE`) -- but the field could not
# run back, so the film flew it on to its spot and then carried everyone back to the earlier moment. Each step of the
# flight he is checked: with the ball inside his reach, its spot outside it, and the ball now going away from him, the
# flight ends where the ball is.
CATCH_AS_IT_PASSES = _os.environ.get('FLOOS_CATCH_AS_IT_PASSES', '1') not in ('0', 'False')
# ⚠️ ...AND IT CAN GO OVER HIM BETWEEN TWO LOOKS (owner, 2026-10-26, the SEA/MON film, Q2 7:21: *"the pass is shown arcing
# over the receivers head, but then snaps back to the receiver"*). A step is an eighth of a second and a ball at 19 yd/s
# covers 2.4 yd of it, so one look had it still coming to him and the next already out of his reach past him: neither
# fired, it flew on to its spot, and the catch was carried back to the moment it went over. Each step now looks along
# the stretch of flight it is about to run, with him going on as he is going, and stops the step where the ball is
# deepest inside his reach.
CATCH_OVER_HIM_LOOKAHEAD = _os.environ.get('FLOOS_CATCH_LOOKAHEAD', '1') not in ('0', 'False')
CATCH_LOOKAHEAD_STEP = 0.01      # seconds between the looks along it


def _overHimWithin(fld, dt):
    """Seconds into the next `dt` at which the ball is deepest inside the receiver's reach on its way past him, if it
    goes over him inside that stretch with its spot out of his reach; else None."""
    b = fld.ball
    r = fld.get(b.to)
    if r is None:
        return None
    t0 = b.flown()
    sx, sy, sz = b.posAt(b.total)
    px, py = r.x + r.vxs * b.seconds, r.y + r.vys * b.seconds
    vx, vy, _vz = b.velAt(b.total)
    # ⚠️ ...UNLESS ITS SPOT IS PAST HIM (owner, 2026-10-28, the BOS/ANC film Q1 12:38: *"the receiver jumps to catch this
    # ball, but the ball looks like it goes past the receiver before it comes back into their hands"*). A spot inside his
    # reach let the ball come down there, and a ball he went up for counted a spot 1.1 yd beyond him at 2.4 yd high: it
    # flew over his head and was caught behind him. A ball going away from him at its spot has gone by him; it is caught
    # where it reached him.
    past = (sx - px) * vx + (sy - py) * vy > 0.0
    if not past and _math.hypot(sx - px, sy - py) <= _fs.standingReachAt(r, max(0.01, sz), _fs.JUMP_FOR_BALL):
        return None                                       # its spot is his anyway: let it come down there
    best, bestEx, n = None, None, max(1, int(_math.ceil(dt / CATCH_LOOKAHEAD_STEP)))
    for i in range(n + 1):
        u = dt * i / n
        bx, by, bz = b.posAt(t0 + u)
        if bz <= 0.0:
            break
        reach = _fs.standingReachAt(r, bz, _fs.JUMP_FOR_BALL)
        if reach < 0.0:
            continue
        ex = _math.hypot(bx - (r.x + r.vxs * u), by - (r.y + r.vys * u)) - reach
        if bestEx is None or ex < bestEx:
            best, bestEx = u, ex
    if bestEx is None or bestEx > 0.0 or best >= dt - 1e-9:
        return None                                       # out of his reach, or still coming to him at the end of it
    return best


# ⚠️ A TOUCHED BALL IS LIVE UNTIL IT HITS THE GROUND (owner, 2026-10-28: *"yes build the live tipped ball. I'd also like to see
# defenders actively try to tip balls (tip drills) for this very reason, same with pass rushers"*, and *"players need to
# hunt these tipped balls too, either to catch or bat away (offensive players)"*). A drop or a breakup ended the play the
# moment it happened, so a defender a step behind the receiver stopped where he was while the ball popped off his hands
# (the BUF/TAM film Q1 1:30). Now a touched ball either dies -- swatted into the turf or falling off the hands, as most
# do -- or pops up (`TIP_POP`), off its line, slower and rising (`_tipBall`), and is a ball in flight that every man near
# it hunts (`HuntTip`): the first to get it inside his reach plays it (`_tipContact`). A defender catches it or knocks it
# on; an offensive man catches it, or with a defender on it bats it into the ground. A rusher whose block has him in
# the throwing lane with his hands up can bat the throw itself (`_batAtLine`), and that ball is played the same way.
# NFL tracking (BDB 2021, 2018 weeks 1-8, 8,662 attempts, `pass_tipped`): 2.2% of attempts tipped, 161 of 192 at or
# behind the line; of tipped balls 8% caught by the offense, 12% intercepted, 80% incomplete; 11% of interceptions off a tip.
TIP_LIVE = _os.environ.get('FLOOS_TIP_LIVE', '1') not in ('0', 'False')
TIP_POP = {'drop': float(_os.environ.get('FLOOS_TIP_POP_DROP', '0.06')),
           'breakup': float(_os.environ.get('FLOOS_TIP_POP_BREAKUP', '0.04')),
           'bat': float(_os.environ.get('FLOOS_TIP_POP_BAT', '0.45')),
           'juggle': 0.5}
TIP_KEEP = (0.10, 0.35)          # share of its speed across the ground a tip keeps
TIP_TURN_SD = {'drop': 30.0, 'breakup': 60.0, 'bat': 75.0, 'juggle': 45.0}   # degrees off its line, sd
TIP_POP_VZ = (1.5, 4.0)          # yd/s it pops up
TIP_DOWN_VZ = (2.0, 5.0)         # ...or is swatted down into the turf (a bat that kills it, `_tipBall`)
TIP_OFF_VZ = (-1.0, 1.0)         # ...or falls off a receiver's hands (a drop nobody popped, `_tipBall`)
TIP_TOUCH_FLIES = _os.environ.get('FLOOS_TIP_TOUCH_FLIES', '1') not in ('0', 'False')   # every touch is flown (`_tipBall`)
TIP_REACT_BY_REDIRECT = _os.environ.get('FLOOS_TIP_REACT_REDIRECT', '1') not in ('0', 'False')   # (`_readsTheTip`)
TIP_DIVES = _os.environ.get('FLOOS_TIP_DIVES', '1') not in ('0', 'False')   # a man may lay out for a loose ball (`_tipContact`)
# ⚠️ A FINGERTIP DOES NOT STOP A THROW (owner, 2026-10-28: *"a batted ball could be tipped just enough to keep traveling and
# still be caught or picked off, it would just affect the trajectory"*). A glancing touch leaves most of its pace and
# nearly its line, a little up or down, and it flies on, live for whoever it reaches -- its receiver included.
TIP_GLANCE = {'bat': float(_os.environ.get('FLOOS_TIP_GLANCE_BAT', '0.25')), 'breakup': 0.0, 'drop': 0.0, 'juggle': 0.0}
TIP_GLANCE_KEEP = (0.60, 0.90)   # share of its speed across the ground a glancing touch leaves it
TIP_GLANCE_TURN_SD = 12.0        # degrees off its line, sd
TIP_GLANCE_VZ = (-1.5, 2.0)      # yd/s added to its rise
TIP_REACT = 0.25                 # seconds before the others see it is loose (the man it came off sees it at once)
TIP_HUNT_YARDS = 12.0            # men this near where it comes down go after it
TIP_CATCH_BASE = float(_os.environ.get('FLOOS_TIP_CATCH', '0.45'))   # a loose ball caught, square to it at even skill
TIP_CATCH_SKILL = 0.012          # ...per point of hands (ball skills, a defender) over 80
TIP_SAVE_YARDS = 2.0             # an offensive man who cannot catch it bats it down with a defender this near the ball
TIP_SAVE = 0.6                   # ...this often
TIP_MAX_TOUCHES = 3
TIP_STEP = 0.02
# the throw at the line: a hand up in the lane (`field_state.deflectVolume`'s ceiling; across, his arm off the ground)
BAT_LINE_SECONDS = 0.6           # it is past the line and the rushers after this long in the air
BAT_CONTACT = float(_os.environ.get('FLOOS_BAT_CONTACT', '0.5'))   # a ball through his hand's space is touched this often
BAT_RUSHERS_ONLY = _os.environ.get('FLOOS_BAT_RUSHERS_ONLY', '1') not in ('0', 'False')   # a man in coverage plays it instead


class HuntTip(_fs.Objective):
    """Go after a loose ball in the air: the first point on its path he can be at in time, else where it comes down.
    Until he has seen it is loose (`start`) he keeps doing what he was."""
    def __init__(self, prev, start):
        self.prev, self.start = prev, start

    def intent(self, a, field):
        return 'tip drill'

    def target(self, a, field, at):
        real = getattr(field, 'field', field)
        b = real.ball
        if b is None or real.clock < self.start:
            return self.prev.target(a, field, at) if self.prev is not None else None
        t0, rest = b.flown(), max(1e-6, b.total - b.flown())
        top = _fs.reachCeiling(a) + 0.3
        for i in range(1, 25):
            u = rest * i / 24
            bx, by, bz = b.posAt(t0 + u)
            if bz > top:
                continue
            if _fs.timeToCover(a, _math.hypot(bx - a.x, by - a.y)) <= u:
                return (bx, by)
        return b.at

    def arrive(self, a, field):
        return False


def _tipBall(fld, pos, vel, kind, toucher, rnd, down=False):
    """The ball off a hand: dead (None) or popped up, off its line and slower, as a ball in flight (`BallInAir`).
    `down`: swatted into the turf instead -- the dead ball a bat at the line leaves, played on so the film shows it."""
    glance, shape = False, 'down' if down else 'pop'
    if not down:
        u = rnd.random()
        pop, gl = TIP_POP.get(kind, 0.0), TIP_GLANCE.get(kind, 0.0)
        if u >= pop + gl:
            if not TIP_TOUCH_FLIES:
                return None
            # ⚠️ A TOUCH THAT DOES NOT POP IT STILL SENDS IT SOMEWHERE (owner, 2026-10-29: *"the engine should be telling the
            # viewer where the ball goes after its knocked down ... we need to be modeling what the ball does after something
            # changes its trajectory"*). Called dead on the spot, the film invented a path for it -- a third of its pace,
            # popped up -- that could come down beside a man who never played it, everyone stopped. Knocked down, it is
            # swatted toward the turf; off a receiver's hands, it falls off them. Flown either way, so whoever is there plays
            # it, and the hands decide (`_handsInTime`): a ball driven into the grass is all but uncatchable, one dropping
            # off his hands beside a defender is not.
            down, shape = True, ('off' if kind == 'drop' else 'down')
        else:
            glance = u >= pop
            shape = 'glance' if glance else 'pop'
    vx, vy = vel[0], vel[1]
    vx, vy = vel[0], vel[1]
    if glance:
        keep = TIP_GLANCE_KEEP[0] + (TIP_GLANCE_KEEP[1] - TIP_GLANCE_KEEP[0]) * rnd.random()
        t = _math.radians(rnd.gauss(0.0, TIP_GLANCE_TURN_SD))
    else:
        keep = TIP_KEEP[0] + (TIP_KEEP[1] - TIP_KEEP[0]) * rnd.random()
        t = _math.radians(rnd.gauss(0.0, TIP_TURN_SD.get(kind, 45.0)))
    c, s_ = _math.cos(t), _math.sin(t)
    hx, hy = (vx * c - vy * s_) * keep, (vx * s_ + vy * c) * keep
    if down and shape == 'off':
        vz = TIP_OFF_VZ[0] + (TIP_OFF_VZ[1] - TIP_OFF_VZ[0]) * rnd.random()
    elif down:
        vz = -(TIP_DOWN_VZ[0] + (TIP_DOWN_VZ[1] - TIP_DOWN_VZ[0]) * rnd.random())
    elif glance:
        vz = vel[2] * keep + TIP_GLANCE_VZ[0] + (TIP_GLANCE_VZ[1] - TIP_GLANCE_VZ[0]) * rnd.random()
    else:
        vz = TIP_POP_VZ[0] + (TIP_POP_VZ[1] - TIP_POP_VZ[0]) * rnd.random()
    z0 = max(0.3, float(pos[2]))
    g = _fs.GRAVITY_YPSS
    T = (vz + _math.sqrt(vz * vz + 2.0 * g * z0)) / g
    ball = _fs.BallInAir(frm=toucher, to=None, at=(pos[0] + hx * T, pos[1] + hy * T), seconds=T, z=0.0,
                         origin=(pos[0], pos[1]), z0=z0, total=T)
    ball.tippedBy, ball.tippedAt, ball.glanced, ball.shape = toucher, fld.clock, glance, shape
    # how much the touch changed it: the turn of its course (in its 3-d direction, as a share of a right angle) or the share
    # of its pace it lost, whichever is more -- a glance a little, a ball popped up, swatted down or off his hands all of it
    v0 = _math.sqrt(vel[0] ** 2 + vel[1] ** 2 + (vel[2] if len(vel) > 2 else 0.0) ** 2)
    v1 = _math.sqrt(hx * hx + hy * hy + vz * vz)
    if v0 > 1e-6 and v1 > 1e-6:
        cosT = (vel[0] * hx + vel[1] * hy + (vel[2] if len(vel) > 2 else 0.0) * vz) / (v0 * v1)
        turn = _math.degrees(_math.acos(max(-1.0, min(1.0, cosT)))) / 90.0
        ball.redirect = max(0.0, min(1.0, max(turn, 1.0 - v1 / v0)))
    else:
        ball.redirect = 1.0
    return ball


def _readsTheTip(a, b, since) -> bool:
    """Has he read where the touched ball is going, `since` seconds after the touch: his own reaction (`reaction`, his
    instinct) to as much of it as the touch changed (`ball.redirect`). ⚠️ (owner, 2026-10-29: *"there also needs to be
    reaction time, depending on the type of redirect"*): a flat `TIP_REACT` for everyone made a ball that glanced on along
    its line as hard to stay on as one popped straight up off a man's hands."""
    if not TIP_REACT_BY_REDIRECT:
        return since >= TIP_REACT
    return since >= float(getattr(a, 'reaction', _fs.REACTION_SECONDS)) * float(getattr(b, 'redirect', 1.0))


def _nobodysBall(a) -> bool:
    """⚠️ A NAMELESS OFFENSIVE MAN DOES NOT TAKE A LOOSE BALL (2026-11-01, light games seed 3: a tip caught by the blocking
    back, `hb`, ran in for a touchdown and the game had no receiver to credit -- `play.receiver` None, the game crashed).
    The offensive line and the blocking back are bodies on the field, not roster players (`field_state.ANONYMOUS`; the
    back is *"never a ball handler"*), so a ball that comes off a hand goes past them to somebody with a name."""
    return a.side == _fs.OFFENSE and a.slot in _fs.ANONYMOUS


def _tipContact(fld, dt, last):
    """The first man to get the loose ball inside his reach within the next `dt`: (seconds, slot) or None."""
    b = fld.ball
    t0 = b.flown()
    n = max(1, int(_math.ceil(dt / TIP_STEP)))
    for i in range(1, n + 1):
        u = dt * i / n
        if t0 + u > b.total:
            break
        bx, by, bz = b.posAt(t0 + u)
        if bz <= 0.05:
            return None
        best = None
        for a in fld.actors.values():
            if getattr(a, 'downFor', 0.0) > 0.0 or _nobodysBall(a):
                continue
            seen = _readsTheTip(a, b, fld.clock + u - getattr(b, 'tippedAt', 0.0))
            if a.slot == last and fld.clock + u - getattr(b, 'tippedAt', 0.0) < 0.15:
                continue                                  # it has only just come off him
            # ⚠️ HIS OWN SWAT HE GETS BACK ONLY BY LAYING OUT FOR IT (owner, 2026-10-29: *"a defender can definitely catch a
            # ball they just batted if it pops up into the air and theres enough time to get to it, they can also dive for it,
            # but that should be pretty rare"*). Knocking it down is driving it away from himself, his hand going on with it;
            # flown, 32 of the 34 knocked-down balls intercepted were the man who knocked it down taking it standing on its
            # way to the grass. One that pops up off his hand he plays like anybody.
            swat = a.slot == getattr(b, 'tippedBy', None) and getattr(b, 'shape', None) == 'down'
            reach = _fs.standingReachAt(a, bz, _fs.JUMP_FOR_BALL)
            d = _math.hypot(bx - (a.x + a.vxs * u), by - (a.y + a.vys * u))
            standing = reach >= 0.0 and d <= reach and not swat
            # ...and anybody may lay out for a loose ball past his standing reach, low enough to dive at (`catchRadius`,
            # the catch point's own dive): his hands get there less often, and a dive lands him on the grass (`_liveTip`)
            dive = (not standing and TIP_TOUCH_FLIES and TIP_DIVES and bz <= _fs.catchShoulderZ(a)
                    and d <= _fs.catchRadius(a))
            if dive:
                # ...if he is a man who lays out for it: his makeup and how far it is, the catch point's own call
                # (`receiverDives`: past the routine stretch a full layout is a move he owns) -- left to every man in reach,
                # 27 of 65 touches on a loose ball were dives
                stand0 = _fs.standingCatchReach(a)
                share = (d - stand0) / max(1e-6, _fs.catchRadius(a) - stand0)
                # going back for the ball he just swatted away is no routine lunge: a full layout, a move he must own (21 of
                # 29 dives were the knocker on his own swat while any short dive was free)
                dive = _fs.receiverDives(a, 1.0 if swat else max(0.0, share), False)
            if not (standing or dive):
                continue
            if (seen or a.slot == last or d <= 0.8):
                if TIP_TOUCH_FLIES:
                    # ⚠️ ONE CHANCE A MAN A BALL, ON THE HANDS OF A MAN REACHING FOR ONE GOING BY (owner, 2026-10-29). Any
                    # man the loose ball came within reach of touched it, so once every touch was flown, the bodies round a
                    # knocked-down ball or a drop touched nearly all of them and each touch popped it again: tipped 1.8 ->
                    # 7.1% of attempts, interceptions 2.29 -> 4.33%. He gets a hand to it as `_handChance` says -- square to
                    # it, deep in his reach -- once.
                    tried = b.__dict__.setdefault('touchTried', set())
                    if a.slot in tried:
                        continue
                    tried.add(a.slot)
                    bv = b.velAt(t0 + u)
                    rr = _fs.sideRandom(fld, a.slot, 'touch', round(fld.clock + u, 3))
                    if dive:
                        hand = _fs.squareToBall(a, (bx, by), (-bv[0], -bv[1])) * max(0.0, 1.0 - d / max(1e-6, _fs.catchRadius(a)))
                    else:
                        hand = _handChance(a, bx, by, bz, a.x + a.vxs * u, a.y + a.vys * u, (-bv[0], -bv[1]))
                    if rr is not None and rr.random() >= hand:
                        continue
                if best is None or d < best[1]:
                    best = (a.slot, d, dive)
        if best is not None:
            return (u, best[0], best[2])
    return None


def _batAtLine(fld, dt, rng, engaged):
    """A rusher's hand in the throwing lane, within the next `dt` of the ball's flight: (seconds, slot) or None."""
    b = fld.ball
    t0 = b.flown()
    if t0 > BAT_LINE_SECONDS:
        return None
    n = max(1, int(_math.ceil(dt / TIP_STEP)))
    for i in range(1, n + 1):
        u = dt * i / n
        if t0 + u > BAT_LINE_SECONDS:
            break
        bx, by, bz = b.posAt(t0 + u)
        for d in fld.side(_fs.DEFENSE):
            if getattr(d, 'downFor', 0.0) > 0.0 or abs(d.x - fld.los) > 4.0:
                continue
            # ⚠️ A RUSHER BATS IT; A MAN IN COVERAGE PLAYS IT (owner, 2026-10-28, Q2 1:12: *"why did the corner bat at the
            # ball when it was thrown right to him, should have tried to catch it"*). A pressed corner stands inside the
            # line's four yards, so a quick throw to his man went through his hands here and was swatted; his ball is
            # the catch's to settle (`field_state.resolveArrival`), where he can pick it off.
            if BAT_RUSHERS_ONLY and d.slot not in engaged and _fs.isCoverJob(_fs.liveObjective(d)):
                continue
            # a hand up, from where he stands: his arm across, a jump's fingertips up -- an arm only if he is still blocked
            top = _fs.reachCeiling(d) + _fs.DEFLECT_CEILING_ADD
            across = max(0.0, _fs.standingReachAt(d, min(bz, _fs.reachCeiling(d)), False))
            if d.slot in engaged:
                across *= _fs.DEFLECT_ENGAGED_REACH
                top = _fs.reachCeiling(d) + _fs.DEFLECT_CEILING_ADD * _fs.DEFLECT_ENGAGED_CEILING
            if bz > top or _math.hypot(bx - d.x, by - d.y) > across:
                continue
            # his hand has to be up: already, or by the time the ball is on him
            if not (_fs._preCommitted(d, fld) or t0 + u >= float(getattr(d, 'reaction', _fs.REACTION_SECONDS))):
                continue
            rr = _fs.sideRandom(fld, d.slot, 'bat', round(fld.clock + u, 3)) or rng
            if rr.random() < BAT_CONTACT:
                return (u, d.slot)
    return None


# ⚠️ A MAN THE BALL GOES BY REACHES FOR IT (owner, 2026-10-29, film g30 Q1 9:32: *"the defender right in front of the
# receiver is shown looking in the direction that the ball is being thrown from and the ball literally looks like it goes
# through the top of their head"*, and *"I feel like it should be part of the player behavior to reach for a ball in the
# air"*). The flight asked only whether the RECEIVER could play a ball going by him (`_passingOverHim`); a defender had a
# say at the catch point and nowhere else, so a safety squared up in the lane let it through his hands to the man behind.
# Now anyone in coverage the ball passes within reach of, before his receiver can reach it, plays it -- once he has seen
# the throw (his reaction since the release) and as often as he is square to it (`squareToBall`: facing it he gets a hand
# to it, turned side-on half the time, back to it never). He catches it as a defender first to the ball does
# (`PICK_AT_EVEN` and its facing, skill and difficulty terms); a ball off his hands is a live tip (`_liveTip`). The line's
# first `BAT_LINE_SECONDS` stay the rushers' (`_batAtLine`). Measured before (30 light games): 1.2% of throws, 0.7 a game,
# went by a man in coverage within his reach -- 13 caught by the receiver, 7 incomplete, none touched.
REACH_IN_FLIGHT = _os.environ.get('FLOOS_REACH_IN_FLIGHT', '1') not in ('0', 'False')
IN_FLIGHT_HANDS = _os.environ.get('FLOOS_IN_FLIGHT_HANDS', '1') not in ('0', 'False')   # (`_pickChance`)


def _handChance(d, bx, by, bz, dx, dy, incoming, square=None) -> float:
    """The chance a man at (dx, dy) gets a hand to a ball at (bx, by, bz) coming along `incoming`: as often as he is
    square to it, and as deep inside his reach as it is -- through his body every time, at the very tips of his fingers
    almost never (the catch point's own measure of a man's hands on it, `resolveArrival`'s share of his reach). The one
    reading of it, for the man reaching (`_reachInFlight`) and the passer judging his lane (`_laneRead`)."""
    reach = _fs.standingReachAt(d, bz, _fs.JUMP_FOR_BALL)
    if reach < 0.0:
        return 0.0
    gap = _math.hypot(bx - dx, by - dy)
    if gap > reach:
        return 0.0
    sq = _fs.squareToBall(d, (bx, by), incoming) if square is None else square
    return sq * max(0.0, 1.0 - gap / max(1e-6, reach))


def _pickChance(a, rcvHands, pos, vel, gap=None, square=None) -> float:
    """A defender with his hands on a ball going by comes down with it: a defender first to the ball (`PICK_AT_EVEN` and
    its skill, facing and difficulty terms), less the landing if he went up for it -- and only as much of it as his hands
    have time for (`IN_FLIGHT_HANDS`). `gap`: the ball from his middle (None: on him); `square`: his facing, if known."""
    skill = float(getattr(a, 'ballSkills', 80.0))
    speed = _math.hypot(vel[0], vel[1])
    sq = _fs.squareToBall(a, pos[:2], (-vel[0], -vel[1])) if square is None else square
    pick = (_fs.PICK_AT_EVEN + (skill - float(rcvHands)) * _fs.PICK_SWING) * sq ** _fs.PICK_FACING_EXP
    pick -= _fs.catchDifficulty(a, pos[:2], speed, skill)
    if _fs.standingReachAt(a, pos[2], False) < 0.0:
        pick -= _fs.jumpLandingCost(a, pos[2])                # up for it
    if IN_FLIGHT_HANDS and gap is not None:
        pick *= _handsInTime(a, pos, vel, gap)
        pick *= 1.0 - _fs.oneHandExtraDrop(a, min(float(gap), max(1e-6, _fs.standingReachAt(a, pos[2], _fs.JUMP_FOR_BALL))),
                                           pos[2], _fs.standingReachAt(a, pos[2], False) < 0.0, skill)
    return max(0.02, min(0.85, pick))


def _handsInTime(a, pos, vel, gap) -> float:
    """The share of a catch his hands have time for on a ball going by: its time inside his reach (the chord over its
    speed) against his hands reaching its line (`HAND_SPEED`) and closing (`CATCH_SECURE_SECONDS`). 1 for a slow ball."""
    speed = _math.hypot(vel[0], vel[1])
    reach = max(1e-6, _fs.standingReachAt(a, pos[2], _fs.JUMP_FOR_BALL))
    g = min(float(gap), reach)
    window = 2.0 * _math.sqrt(max(0.0, reach * reach - g * g)) / max(1.0, _math.hypot(speed, vel[2] if len(vel) > 2 else 0.0))
    need = g / _fs.HAND_SPEED + _fs.CATCH_SECURE_SECONDS
    return min(1.0, window / need)




# ⚠️ THE BALL MEETS WHOEVER IT REACHES FIRST (owner, 2026-11-01, the MON/ANC film, Q1 2:25: *"the pass is shown basically
# going right through the defender to the receiver behind him"*). The search for a man the ball goes by stopped the moment
# it was inside the receiver's reach, and a receiver reaching 1.3 yd back for it owned it while it went through a
# linebacker 0.1 yd off its line between them; the linebacker got only the arrival's contest, lost it, and it was a great
# catch in traffic. Inside his receiver's reach, a man nearer the ball than the receiver still gets his chance at it.
IN_FLIGHT_NEAREST_FIRST = _os.environ.get('FLOOS_IN_FLIGHT_NEAREST', '1') not in ('0', 'False')
# ⚠️ AND IT CANNOT GO THROUGH HIM (the same play): he got his chance (17.9%, the ball 0.6 yd from where he was projected to
# be) and missed, and the ball then went 0.1 yd from his middle at chest height on to the receiver. Hands are a roll, a
# body is not: a ball inside a defender's body (`BODY_RADIUS`) between his shins and his shoulders comes off him live.
BALL_HITS_BODIES = _os.environ.get('FLOOS_BALL_HITS_BODIES', '1') not in ('0', 'False')
BODY_HIT_LOW = 0.3               # yards: his shins
BODY_HIT_HIGH = 1.7              # ...to his shoulders


def _reachInFlight(fld, dt, rcvSlot, releaseAt):
    """A defender the ball passes within reach of, within the next `dt`, before his receiver can play it, who sees it and
    gets a hand to it: (seconds, slot) or None. ⚠️ ONE CHANCE A MAN A THROW, where it comes nearest him: rolled at every
    look while the ball crossed his reach, a ball a tenth of a second going by had five."""
    b = fld.ball
    t0 = b.flown()
    r = fld.get(rcvSlot)
    tried = b.__dict__.setdefault('reachTried', set())
    due = getattr(b, 'reachDue', None)
    if due is not None:
        # a hand found further along the ball's path than this step: it comes when the ball gets there
        return (due[0] - t0, due[1]) if due[0] - t0 <= dt + 1e-9 else None
    n = max(1, int(_math.ceil(dt / TIP_STEP)))
    bvx, bvy = (b.at[0] - b.origin[0]) / max(1e-6, b.total), (b.at[1] - b.origin[1]) / max(1e-6, b.total)

    def receiverGap(u, bx, by, bz):
        """How far the ball is from him at `u`, if it is inside his reach; else None."""
        if r is None:
            return None
        rr = _fs.standingReachAt(r, bz, _fs.JUMP_FOR_BALL)
        g = _math.hypot(bx - (r.x + r.vxs * u), by - (r.y + r.vys * u))
        return g if rr >= 0.0 and g <= rr else None

    def receiverHasIt(u, bx, by, bz, d=None):
        """His receiver can play it at `u` -- and (`IN_FLIGHT_NEAREST_FIRST`) is nearer it than the man `d` it is going by."""
        g = receiverGap(u, bx, by, bz)
        if g is None:
            return False
        if IN_FLIGHT_NEAREST_FIRST and d is not None:
            return g <= _math.hypot(bx - (d.x + d.vxs * u), by - (d.y + d.vys * u))
        return True

    def inside(d, u):
        """(gap, reach) if the ball is inside his reach at `u` seconds on, else None."""
        bx, by, bz = b.posAt(t0 + u)
        reach = _fs.standingReachAt(d, bz, _fs.JUMP_FOR_BALL)
        if reach < 0.0:
            return None
        gap = _math.hypot(bx - (d.x + d.vxs * u), by - (d.y + d.vys * u))
        return (gap, reach) if gap <= reach else None

    for i in range(1, n + 1):
        u = dt * i / n
        if t0 + u >= b.total:
            break
        bx, by, bz = b.posAt(t0 + u)
        if bz <= 0.05:
            return None
        if BALL_HITS_BODIES and BODY_HIT_LOW <= bz <= BODY_HIT_HIGH:
            for d in fld.side(_fs.DEFENSE):
                if getattr(d, 'downFor', 0.0) > 0.0:
                    continue
                if _math.hypot(bx - (d.x + d.vxs * u), by - (d.y + d.vys * u)) <= _fs.BODY_RADIUS:
                    b.bodyHit = d.slot                        # it is into him: off his body (`_playInFlight`)
                    return (u, d.slot)
        if receiverHasIt(u, bx, by, bz) and not IN_FLIGHT_NEAREST_FIRST:
            return None                                       # his receiver can play it: the arrival's contest
        for d in fld.side(_fs.DEFENSE):
            if d.slot in tried or getattr(d, 'downFor', 0.0) > 0.0:
                continue
            if IN_FLIGHT_NEAREST_FIRST and receiverHasIt(u, bx, by, bz, d):
                continue                                      # his receiver is nearer it: the arrival's contest
            if t0 + u <= BAT_LINE_SECONDS and not _fs.isCoverJob(_fs.liveObjective(d)):
                continue                                      # at the line it is a rusher's bat (`_batAtLine`)
            if releaseAt is not None and fld.clock + u - releaseAt < float(getattr(d, 'reaction', _fs.REACTION_SECONDS)):
                continue                                      # he has not seen it thrown yet
            here = inside(d, u)
            if here is None:
                continue
            # where it comes nearest him on its way through, before his receiver can have it
            best, w = (u, here), u
            while True:
                w += TIP_STEP
                if t0 + w >= b.total:
                    break
                nx, ny, nz = b.posAt(t0 + w)
                if receiverHasIt(w, nx, ny, nz, d if IN_FLIGHT_NEAREST_FIRST else None):
                    break
                nxt = inside(d, w)
                if nxt is None or nxt[0] > best[1][0]:
                    break
                best = (w, nxt)
            tried.add(d.slot)
            (uc, (gap, reach)) = best
            cx, cy, _cz = b.posAt(t0 + uc)
            hand = _handChance(d, cx, cy, b.posAt(t0 + uc)[2], d.x + d.vxs * uc, d.y + d.vys * uc, (-bvx, -bvy))
            rnd = _fs.sideRandom(fld, d.slot, 'reach', round(fld.clock + uc, 3))
            if rnd is not None and rnd.random() < hand:
                if uc <= dt + 1e-9:
                    return (uc, d.slot)
                b.reachDue = (t0 + uc, d.slot)                # the field steps no further than a step at a time
                return None
            # ⚠️ AND HE TRIED (owner, 2026-11-01: *"if a player makes a play on a pass, there should be a sprite that shows that,
            # even if they miss the ball altogether, otherwise it just looks like they didnt even react"*): where it came
            # nearest him, for the film (`export.Tape`, 'reaches'); it decides nothing
            fld.missedReaches = getattr(fld, 'missedReaches', []) + [dict(
                t=fld.clock + uc, who=d.slot, ball=(cx, cy, b.posAt(t0 + uc)[2]), d=(d.x + d.vxs * uc, d.y + d.vys * uc),
                flipped=bool(getattr(fld, 'flipped', False)))]
        if IN_FLIGHT_NEAREST_FIRST and receiverHasIt(u, bx, by, bz):
            return None                                       # in his receiver's reach, nobody nearer it: the arrival's contest
    return None


def _playInFlight(state, fld, rng, slot, rcvSlot, pos, vel):
    """He has his hands on a ball going by (`_reachInFlight`): caught, or off his hands. (outcome, byWho, dR, dD)."""
    a, r = fld.get(slot), fld.get(rcvSlot)
    # where it met him, for the film (`export.Tape.reach`): his hands to it, at the catch point's own record; decides nothing
    fld.arrivalPoint = dict(ball=(pos[0], pos[1], pos[2]), r=((r.x, r.y) if r is not None else (pos[0], pos[1])),
                            to=rcvSlot, d={slot: (a.x, a.y)}, flipped=bool(getattr(fld, 'flipped', False)))
    if BALL_HITS_BODIES and fld.ball is not None and getattr(fld.ball, 'bodyHit', None) == slot:
        # into his body, not his hands: nobody catches it off him, it comes off him live (`_liveTip`)
        fld.catchNote = {'kind': 'broken up', 'by': slot, 'on': rcvSlot, 'how': 'body', 'path': 'flight'}
        fld.moveLog = getattr(fld, 'moveLog', []) + [(slot, rcvSlot, 'off his body')]
        live, who = _liveTip(state, fld, rng, slot, 'breakup', pos, vel)
        return (live, who if live != 'incomplete' else slot, 99.0, 0.0)
    pick = _pickChance(a, getattr(r, 'hands', 80.0) if r is not None else 80.0, pos, vel,
                       gap=_math.hypot(pos[0] - a.x, pos[1] - a.y))
    rnd = _fs.sideRandom(fld, slot, 'reachcatch', round(fld.clock, 3)) or rng
    if rnd.random() < pick:
        if _fs.FEET_DOWN and not (_fs.inBounds(a.pos, fld) and _fs.feetComeDown(a, fld)):
            fld.catchNote = {'kind': 'feet out', 'by': slot}
            fld.moveLog = getattr(fld, 'moveLog', []) + [(slot, None, 'feet out')]
            return ('incomplete', slot, 99.0, 0.0)
        fld.catchNote = {'kind': 'pick how', 'by': slot, 'how': 'undercut'}
        fld.moveLog = getattr(fld, 'moveLog', []) + [(slot, rcvSlot, 'undercuts it')]
        return ('intercepted', slot, 99.0, 0.0)
    fld.catchNote = {'kind': 'broken up', 'by': slot, 'on': rcvSlot, 'how': 'ball', 'path': 'flight'}   # his hands on it
    fld.moveLog = getattr(fld, 'moveLog', []) + [(slot, rcvSlot, 'gets a hand to it')]
    live, who = _liveTip(state, fld, rng, slot, 'breakup', pos, vel)
    return (live, who if live != 'incomplete' else slot, 99.0, 0.0)


def _liveTip(state, fld, rng, toucher, kind, pos, vel):
    """Play a touched ball until it is caught or hits the ground: ('complete' | 'intercepted' | 'incomplete', slot)."""
    rnd = _fs.sideRandom(fld, toucher or 'ball', 'tip', round(fld.clock, 3)) or rng
    last, touches = toucher, 0
    while touches < TIP_MAX_TOUCHES:
        ball = _tipBall(fld, pos, vel, kind, last, rnd)
        if ball is None:
            if touches == 0 and kind == 'bat':
                # ⚠️ KNOCKED DOWN, NOT GONE (owner, 2026-10-28: *"the batted play, the ball just disappears after it says it
                # was batted"*): the throw ended in the batter's hand with no ball left to draw. It is swatted into the turf.
                fld.ball = _tipBall(fld, pos, vel, kind, last, rnd, down=True)
                while fld.ball is not None and fld.ball.seconds > 1e-9:
                    fld.step(min(_fs.STEP_SECONDS, fld.ball.seconds))
                fld.ball = None
                state.now = fld.clock
            return ('incomplete', None) if touches == 0 else ('incomplete', last)
        if getattr(ball, 'shape', 'pop') in ('pop', 'glance'):
            state.tipped = True                           # a ball popped or glanced on, not one knocked into the grass
        fld.ball = ball
        for a in fld.actors.values():
            if (_math.hypot(a.x - ball.at[0], a.y - ball.at[1]) <= TIP_HUNT_YARDS and not isinstance(a.objective, HuntTip)
                    and not _nobodysBall(a)):
                react = (float(getattr(a, 'reaction', _fs.REACTION_SECONDS)) * float(getattr(ball, 'redirect', 1.0))
                         if TIP_REACT_BY_REDIRECT else TIP_REACT)
                a.objective = HuntTip(a.objective, fld.clock + (0.0 if a.slot == last else react))
        hit = None
        while fld.ball is not None and fld.ball.seconds > 1e-9:
            dt = min(_fs.STEP_SECONDS, fld.ball.seconds)
            hit = _tipContact(fld, dt, last)
            if hit is not None:
                if hit[0] > 1e-6:
                    fld.step(hit[0])
                break
            fld.step(dt)
        state.now = fld.clock
        if hit is None:
            state.tipLanded = fld.ball                # where it came down, for the film after the whistle
            fld.ball = None
            return ('incomplete', None) if touches == 0 else ('incomplete', last)   # it came down on the grass
        slot = hit[1]
        dived = len(hit) > 2 and hit[2]
        a = fld.get(slot)
        b = fld.ball
        bx, by, bz = b.posAt(b.flown())
        bv = b.velAt(b.flown())
        if dived:
            fld.moveLog = getattr(fld, 'moveLog', []) + [(slot, None, 'dive for ball')]
            a.downFor = max(float(getattr(a, 'downFor', 0.0) or 0.0), _fs.DIVE_GROUND_SECONDS)   # laid out, on the grass
        skill = float(getattr(a, 'hands' if a.side == _fs.OFFENSE else 'ballSkills', 80.0))
        p = TIP_CATCH_BASE * _fs.squareToBall(a, (bx, by), (-bv[0], -bv[1])) + (skill - 80.0) * TIP_CATCH_SKILL
        if TIP_TOUCH_FLIES and IN_FLIGHT_HANDS:
            p *= _handsInTime(a, (bx, by, bz), bv, _math.hypot(bx - a.x, by - a.y))   # a ball driven past him is gone
        if dived:
            stand = _fs.standingCatchReach(a)
            share = (_math.hypot(bx - a.x, by - a.y) - stand) / max(1e-6, _fs.catchRadius(a) - stand)
            p -= _fs.diveLandingCost(a, share)                # coming down with it from a full layout
        p = max(0.01 if TIP_TOUCH_FLIES else 0.05, min(0.85, p))
        fld.ball = None
        if rnd.random() < p:
            if _fs.FEET_DOWN and not (_fs.inBounds(a.pos, fld) and _fs.feetComeDown(a, fld)):
                fld.moveLog = getattr(fld, 'moveLog', []) + [(slot, None, 'feet out')]
                return ('incomplete', slot)           # he came down with it out of bounds
            return ('complete' if a.side == _fs.OFFENSE else 'intercepted', slot)
        if a.side == _fs.OFFENSE:
            near = min((_math.hypot(d.x - bx, d.y - by) for d in fld.side(_fs.DEFENSE)), default=99.0)
            if near <= TIP_SAVE_YARDS and rnd.random() < TIP_SAVE:
                fld.moveLog = getattr(fld, 'moveLog', []) + [(slot, None, 'bats it down')]
                return ('incomplete', slot)           # he cannot have it, and nor can they
        last, touches, kind, pos, vel = slot, touches + 1, 'juggle', (bx, by, bz), (bv[0], bv[1], bv[2])
    return ('incomplete', last)


def _endFlightHere(fld):
    b = fld.ball
    t = b.flown()
    bx, by, bz = b.posAt(t)
    b.at, b.z, b.total, b.seconds = (bx, by), bz, max(1e-6, t), 0.0


def _passingOverHim(fld, state):
    b = fld.ball
    r = fld.get(b.to)
    if r is None:
        return
    t = b.flown()
    bx, by, bz = b.posAt(t)
    if bz <= 0.0:
        return
    reach = _fs.standingReachAt(r, bz, _fs.JUMP_FOR_BALL)
    d = _math.hypot(bx - r.x, by - r.y)
    prev = getattr(state, '_passGap', None)
    state._passGap = d
    if reach < 0.0 or d > reach or prev is None or d <= prev:
        return                                            # out of his reach, or still coming to him
    sx, sy, sz = b.posAt(b.total)
    if _math.hypot(sx - r.x, sy - r.y) <= _fs.standingReachAt(r, max(0.01, sz), _fs.JUMP_FOR_BALL):
        return                                            # its spot is his anyway: let it come down there
    b.at, b.z, b.total, b.seconds = (bx, by), bz, max(1e-6, t), 0.0


def _resolveThrow(state, receiver, openness, rng):
    """Ball in the air, then whatever happens after it comes down."""
    _job = _fs.liveObjective(state.field.get('qb')) if state.field is not None and state.field.get('qb') is not None else None
    state.thrownOnRun = ('scramble' if _job is not None and getattr(_job, 'scrambling', False)
                         else 'roll' if _job is not None and getattr(_job, 'rolling', 0.0) and getattr(_job, 'rollDesigned', False)
                         else 'rolled' if _job is not None and getattr(_job, 'rolling', 0.0) else None)   # (a report)
    _q0 = state.field.get('qb') if state.field is not None else None
    state.throwSpeed = (_math.hypot(_q0.vxs, _q0.vys) if _q0 is not None else None)   # his speed at the release (a report)
    state.releaseAt = state.field.clock if state.field is not None else None          # when he let it go (a report)
    if THROW_MOTION and _throwingMotion(state, rng, receiver) == 'sack':
        return _out(state)
    _qh = state.field.get('qb') if state.field is not None else None
    if HELD_THROWS_AWAY and _qh is not None and getattr(_qh, 'releaseHeld', False):
        # ⚠️ IN A MAN'S GRASP HE MAKES THE PRESSURED PASSER'S CALL (owner, 2026-10-29: *"yes try it"*). Held, he always
        # forced it to his man -- never once threw it away -- and of those throws 59% were caught and 7.1% picked, where
        # the NFL completes 39% with the passer hit (BDB 2023, `bdb2023_throw_pressure.py`). Widening his miss instead
        # made it worse (at 5x: 38% caught, ~10% picked: a wild ball finds a defender). The choice is his temper, as
        # under pressure everywhere else (`Passer.desire`): the reckless man forces it, the rest get rid of it where the
        # rules let them (`_throwItAway`, `GROUNDING`), and with nowhere legal to put it he throws to his man.
        # in the order the pocket answers the rush (`_answerTheRush`): a man open enough gets it; then his temper
        _openEnough = _seenOpenness(state, openness, receiver['slot']) >= (state.concept.get('throwBar') if getattr(state, 'concept', None)
                                                                        and state.concept.get('throwBar') else _windowHeTakes(state))
        _hr = _fs.sideRandom(state.field, 'qb', 'heldaway', round(state.field.clock, 3))
        if not _openEnough and _hr is not None and _hr.random() >= _fs.recklessOf(_qh):
            _job = _fs.liveObjective(_qh)
            _was = getattr(_job, 'scrambling', None)
            done = _throwItAway(state, openness, 'heldAway')
            if done is not None:
                return done
            if _job is not None and _was is not None:
                _job.scrambling = _was              # held, he cannot leave: he throws to his man (`_throwItAway`'s fallback)
    d = state.defenders.get(receiver['slot'], {})
    air = _routes.tierYards(_routes.routeSpec(receiver['route'])['tier'])
    sep = _cov.separationFrom(openness)
    qb = state.qb
    # ⚠️ THE MOMENT REACHES HIS WHOLE THROW, NOT ONLY ITS RELEASE (`FS.clutchError`). His accuracy works through the
    # throw's quality and his lead far more than through the release angle (60 against 80 widens it 13%), so scaling the
    # angle alone moved a choking passer's completions by a fraction of a point. Rising or tightening shifts the accuracy
    # he throws THIS ball with, by `CLUTCH_ACCURACY_POINTS` at full pressure.
    _qa = state.field.get('qb') if state.field is not None else None
    if _qa is not None:
        _n, state.clutch = _fs.clutchError(_qa, getattr(state.field, 'pressure', 0.0),
                                           _fs.sideRandom(state.field, 'qb', 'clutch', round(state.field.clock, 3)))
        if state.clutch in ('rises', 'tightens'):
            qb = dict(qb)
            qb['accuracy'] = float(qb.get('accuracy', 80.0)) + CLUTCH_ACCURACY_POINTS * (1.0 - _n) / _fs.CLUTCH_RISE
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
    _onChance = _cov.onTargetChance(qb.get('accuracy', 80.0), air, state.forced, duressSkill=qb.get('poise', 80.0),
                                    pressured=bool(state.pressuredNow))
    if RELEASE_ERROR and BAD_BALL_SHARE > 0.0:
        _br = _fs.sideRandom(fld, 'qb', 'badball', round(fld.clock, 3))
        _bRoll = _br.random if _br is not None else rng.random
        _deep = max(air, (rcv.x - fld.los) if rcv is not None else 0.0)
        if BAD_BALL_BY_RANGE:
            _deep *= (_fs.releaseSpeed(80.0) / _fs.releaseSpeed(arm)) ** 2
        onTarget = _bRoll() >= (BAD_BALL_SHARE * (1.0 - _onChance)
                                + BAD_BALL_PER_YARD * max(0.0, _deep - BAD_BALL_DEPTH_FROM))
        miss = 0.0 if onTarget else (1.2 + _bRoll() * 2.2)
    else:
        onTarget = RELEASE_ERROR or rng.random() < _onChance
        miss = 0.0 if onTarget else (1.2 + rng.random() * 2.2)
    ang = rng.random() * 6.283185
    # ⚠️ A RELEASE ERROR IS AN ANGLE, SO THE MISS GROWS WITH THE DISTANCE (owner, 2026-09-27: *"fix the
    # deep ball being too easy"*). The miss was a fixed 1.2-3.4 yards however far the ball went, so a
    # deep ball hanging 1.7s gave the receiver all the time he needed to run a small error down:
    # measured beyond 20 air yards, 54 of 98 OFF-target throws were caught and only 5 were out of his
    # reach -- off target was nearly as good as on it (65%). The size is unchanged at the median throw
    # (`THROW_MISS_REF_YARDS`, measured), and only its shape across distance moves.
    _q = state.field.get('qb')
    _dist = (_math.hypot(state.field.get(receiver['slot']).x - _q.x, state.field.get(receiver['slot']).y - _q.y)
             if _q is not None and state.field.get(receiver['slot']) is not None else THROW_MISS_REF_YARDS)
    _dist = max(_dist, air)
    missScale = (_dist / THROW_MISS_REF_YARDS) if THROW_MISS_BY_DISTANCE else 1.0
    miss *= missScale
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
        swing = _fs.THROW_Z_MISS * (0.5 + rng.random()) * missScale
        ballZ += swing if rng.random() < high else -swing * 0.8
        ballZ = max(0.0, ballZ)
    # ⚠️ THE LEAD IS WHERE HIS ROUTE TAKES HIM, NOT A STRAIGHT LINE FROM HIS VELOCITY. A
    # linear extrapolation throws to where he would be if he kept going the way he is pointed,
    # and a route CURVES -- so the ball landed where he was not and completions fell to 7.4%.
    lead = _projectedCatch(fld, rcv, secs)
    if lead is None:
        lead = ((rcv.x + rcv.vxs * secs) if rcv is not None else fld.los + air,
                (rcv.y + rcv.vys * secs) if rcv is not None else 0.0)
    # The projection is a POSITION he can reach in the flight, not an aiming point past his
    # break -- the round-paced target it replaced had to be clamped to his reach for that reason.
    aimX, aimY = lead
    # ⚠️ A SCREEN IS A SET PLAY (owner, 2026-10-30: *"a WR screen is meant to be a set play. QB gets the snap and throws the
    # screen to a set spot"*). The throw went through the reads a covered man gets: anticipation's pull (`pull`) and the
    # ball placed away from the nearest defender (`PLACE_AWAY`), who on a screen is always close. Aimed past the line on 17%
    # of receiver screens (one traced 2.5 yd ahead of his path), he sprinted up to it and caught it past the line on 30%. The
    # spot is the play: the ball goes where his screen path meets it, and only the throw's own miss moves it.
    _rj = _fs.liveObjective(rcv) if rcv is not None else None
    setSpot = (SCREEN_TO_THE_SPOT and isinstance(_rj, (_fs.RunRoute, _fs.CheckRelease))
               and getattr(_rj, 'route', None) in _fs.SCREEN_COME_PACE)
    if rcv is not None:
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
        # (owner, 2026-10-18, base attributes 4b: where his receiver will be is reading another man's decision, so a veteran
        # leads him better -- `field_state.experienced`)
        anticip = max(0.0, min(1.0, (_fs.experienced(qb, qb.get('instinct' if LEAD_BY_INSTINCT else 'accuracy', 80.0))
                                     - 60.0) / 40.0))
        # ⚠️ DRAWN ONCE AND REUSED. The re-lead loop below recomputes the aim from `pull`, so a
        # second draw there would have him leading his man by one error and throwing by another
        # -- the same lead-and-flight inconsistency that block already exists to close.
        # ⚠️ A FLINCH SPREADS THE LEAD TOO (owner, 2026-10-13: *"add the flinch effect on lead and carry"*): falling away
        # from a rusher he judges where his man will be no better than he judges the release (`_flinchFrom`).
        _flinch = 1.0 + THROW_FLINCH_JUDGE * float(getattr(fld.get('qb'), 'throwFlinch', 0.0) or 0.0) * onTheRunShare(fld.get('qb'))
        pull = ((1.0 if LEAD_UNBIASED else ANTICIPATION_FLOOR + (1.0 - ANTICIPATION_FLOOR) * anticip)
                + rng.gauss(0.0, ANTICIPATION_SPREAD
                            * (1.0 - anticip) ** ANTICIPATION_SPREAD_EXP * _flinch))
        pull = max(ANTICIPATION_PULL_MIN, min(ANTICIPATION_PULL_MAX, pull))
        if setSpot:
            pull = 1.0                           # the spot is the play, not a read of where he will be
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
        # a timing ball may not arrive before he turns to it (`RunRoute.readyAt`)
        _job = _fs.liveObjective(rcv)
        timingWait = (max(0.0, _job.readyAt(rcv, fld) - fld.clock)
                      if isinstance(_job, _fs.RunRoute) and _job.isTiming() else None)
        for _ in range(LEAD_SOLVE_PASSES):
            # ⚠️ HE THROWS OVER THE TRAFFIC, AND THAT INCLUDES HIS OWN LINE. The field and the
            # men to ignore go in, so the arc is decided by what is actually standing in the
            # lane rather than by a per-yard constant. `qb` and the target are skipped: he is
            # not throwing over himself, and the receiver is who the ball is FOR.
            # ⚠️ The earliest ball that clears it (no receiver: see `_timedCatch`), solved until
            # the lead and the flight agree rather than for two passes.
            secs = _fs.chooseFlight(passer, frm, (aimX, aimY), None,
                                    field=fld, skip=('qb', receiver['slot']))
            if (THROW_HANG_CAPPED and timingWait is not None
                    and timingWait > _fs.maxHangSeconds(_math.hypot(aimX - frm[0], aimY - frm[1]))):
                timingWait = None                    # he cannot be ready within any real throw: led as he runs
            if timingWait is not None:
                secs = max(secs, timingWait)
            reLead = _projectedCatch(fld, rcv, secs)
            if reLead is None:
                break
            rx, ry = reLead
            nx, ny = rcv.x + (rx - rcv.x) * pull, rcv.y + (ry - rcv.y) * pull
            settled = _math.hypot(nx - aimX, ny - aimY) < LEAD_SOLVE_YARDS
            aimX, aimY = nx, ny
            if settled:
                break
    if PLACE_AWAY and rcv is not None and not setSpot:
        # ⚠️ WHO CAN GET TO IT, NOT WHERE HE IS DRIFTING. A straight projection of each defender found nobody near the
        # catch on most tight windows -- separation at release was 2.2 yards and the window closed in the air, when the
        # defender broke on the ball. The passer reads leverage: a defender who can reach the spot before the ball does
        # (he reacts to the throw, then runs) is in the window, and the ball goes to the far side from where he comes.
        best, bestT = None, None
        _qbA = fld.get('qb')
        _look = _fs.lookOf(_qbA) if _qbA is not None else None
        _focus = _math.hypot(aimX - _qbA.x, aimY - _qbA.y) if _qbA is not None else 10.0
        for d0 in fld.side(_fs.DEFENSE):
            d = d0
            if PLACE_BY_TOUCH and PASSER_VISION and _qbA is not None:
                d, _reads = _seeDefender(state, d0, _qbA, _look, _focus, fld.clock)
                if d is None:
                    continue                                   # he does not know the man is there
            dx, dy = aimX - d.x, aimY - d.y
            gap = _math.hypot(dx, dy)
            run = gap - _fs.standingCatchReach(d)
            if run <= 0.0:
                t = 0.0
            else:
                t = (float(getattr(d, 'reaction', _fs.REACTION_SECONDS))
                     + _fs.timeToCover(d, run, toward=(dx / gap, dy / gap)))
            if t <= secs and (bestT is None or t < bestT):
                best, bestT = d, t
        if best is not None:
            gx, gy = aimX - best.x, aimY - best.y
            gn = _math.hypot(gx, gy)
            if gn > 1e-6:
                ux, uy = gx / gn, gy / gn
            else:                                                   # standing on it: away across the throw
                ux, uy = 0.0, (1.0 if aimY >= 0.0 else -1.0)
            hand = _fs.BODY_RADIUS + _fs.armsOf(getattr(rcv, 'reach', 80.0))
            if PLACE_BY_TOUCH:
                hand *= placeShareOf(qb)
            aimX, aimY = aimX + ux * hand, aimY + uy * hand
            state.placedAway = True
        if PLACE_LOG is not None:
            PLACE_LOG.append((best is not None, bestT, secs))
    if THROW_KEEPS_INBOUNDS:
        # ⚠️ HE THROWS THE BOUNDARY BALL WHERE HIS MAN CAN GET HIS FEET IN (2026-10-14, the fitting stage). His lead runs
        # along the route and his anticipation and placement push it on, and nothing asked where the sideline was: on
        # short throws to an open man (5+ yd) one in six came down out of bounds -- the ball a median 2 yd past the line,
        # whips, outs and flats, the receiver running out after it. The miss below can still put one out.
        _mid = -float(getattr(fld, 'hashY', 0.0) or 0.0)
        _edge = _fs.FIELD_HALF_WIDTH - THROW_SIDELINE_ROOM
        aimY = max(_mid - _edge, min(_mid + _edge, aimY))
    state.intendedAir = aimX - fld.los           # where he MEANT it, before any miss (for measurement)
    _pq = fld.get('qb')
    _frm = (_pq.x, _pq.y) if _pq is not None else (fld.los, 0.0)
    _tx, _ty = aimX - _frm[0], aimY - _frm[1]
    _td = max(1e-6, _math.hypot(_tx, _ty))
    _ux, _uy = _tx / _td, _ty / _td                    # along the throw
    # the weather on the throw (`field_state.wx`): rain on the ball and poor sight widen both errors
    _wxAcc = (_fs.wx(fld, 'passAccuracy') * _fs.wx(fld, 'visibility') ** _fs.WEATHER_VISIBILITY_SHARE) \
        ** _fs.WEATHER_ACCURACY_EXP
    _perfect = _fs.powerArmed(fld, 'qb', 'throw')
    if _perfect:
        _fs.firePower(fld, 'qb', 'throw')           # his power: the ball goes where he meant it (`powerArmed`)
    for _slot, _sits in (getattr(fld, 'powers', None) or {}).items():
        if 'pick' in _sits and fld.get(_slot) is not None:
            fld.get(_slot).reaction = 0.0           # his power: he reads the throw as it leaves the hand
    if CARRY_JUDGMENT and not _perfect:
        # ⚠️ HE CAN MISJUDGE THE BALL AS WELL AS THE MAN (owner, 2026-10-07: *"part of it is just misjudgement, same as
        # overthrows"*). How far a throw of this speed and arc carries is judged, short or long, and a lofted ball is the
        # harder one to judge -- its share of the flattest flight. Touch's skill half (`accuracy`) sets how finely.
        _skill = touchOf(qb)[1]
        _flat = _fs.flightSeconds(_td, arm)
        _loft = max(1.0, secs / max(1e-6, _flat))
        _sd = (_td * (CARRY_ERR_POOR + (CARRY_ERR_FINE - CARRY_ERR_POOR) * _skill) * _loft * CARRY_ERR_SCALE / _wxAcc
               * (TOUCH_CARRY_KEEPS if ownsTouchThrow(fld.get('qb')) else 1.0)       # the touch throw (`TOUCH_THROW`)
               * (1.0 + THROW_FLINCH_JUDGE * float(getattr(fld.get('qb'), 'throwFlinch', 0.0) or 0.0)
                  * onTheRunShare(fld.get('qb'))))   # ...and the carry
        _cr = _fs.sideRandom(fld, 'qb', 'carry', round(fld.clock, 3))
        if _cr is not None and _sd > 0.0:
            _e = _cr.gauss(0.0, _sd)
            aimX, aimY = aimX + _ux * _e, aimY + _uy * _e
    if RELEASE_ERROR and not _perfect:
        _rr = _fs.sideRandom(fld, 'qb', 'release', round(fld.clock, 3))
        # the moment: a big throw tightens an ice-cold passer's release and widens a choker's (`FS.clutchError`)
        _run = onTheRunShare(fld.get('qb'))          # an owner of the throw on the run pays a share (`THROW_ON_RUN`)
        _sig = (releaseErrorDeg(qb.get('accuracy', 80.0)) / _wxAcc * (1.0 + (onTheMoveFactor(fld.get('qb')) - 1.0) * _run)
                * (1.0 + THROW_IMBALANCE_SPREAD * float(getattr(fld.get('qb'), 'releaseImbalance', 0.0) or 0.0) * _run)
                # ⚠️ AND FALLING AWAY FROM IT IS AN OFF-PLATFORM THROW: the more of his step went away from the rusher, the
                # wider his release (NFL, a rusher within 1.5 yd: the miss p75 3.00 against 2.29 clean, the median not
                # moving). From a standstill the flinch is a launch, not a brake, so the balance meter does not see it.
                * (1.0 + THROW_FLINCH_SPREAD * float(getattr(fld.get('qb'), 'throwFlinch', 0.0) or 0.0) * _run)
                # ⚠️ AND A MAN WHO HAS HOLD OF HIM HAS TAKEN HIS PLATFORM (`THROW_HELD_SPREAD`)
                * (1.0 + (THROW_HELD_SPREAD if getattr(fld.get('qb'), 'releaseHeld', False) else 0.0)))
        _th = (_rr.gauss if _rr is not None else rng.gauss)(0.0, _math.radians(_sig))
        _lat = _td * _math.tan(_th)
        aimX, aimY = aimX - _uy * _lat, aimY + _ux * _lat
        state.releaseAngle = _math.degrees(_th)
        state.releaseSigma = _sig                      # the spread he threw with (a report: what made the throw)
        state.throwFlinch = float(getattr(fld.get('qb'), 'throwFlinch', 0.0) or 0.0)
    if miss > 0.0 and MISS_BY_CAUSE and not _perfect:
        # ⚠️ A MISS HAS A CAUSE, AND THE CAUSE IS AN ATTRIBUTE (owner, 2026-10-07: *"armstrength [shouldn't] be the only
        # attribute for underthrows"*). Which way an off-target throw went was a uniform angle, with a high-or-low lean
        # that read only the depth. Now, in order: SHORT because the throw used his arm's range (`armStrength`, the share
        # of it, as before); under PRESSURE, with no room to step into it or off balance -- a pressure miss with the odds
        # of his lacking poise, short or high evenly; LONG and high from too much on it, a big arm without control
        # (`armStrength` x the lack of `accuracy`); otherwise WIDE, mechanics. The size of the miss is unchanged.
        _mr = _fs.sideRandom(fld, 'qb', 'misscause', round(fld.clock, 3))
        _roll = _mr.random if _mr is not None else rng.random
        _v = _fs.releaseSpeed(arm)
        _range = _v * _v / _fs.GRAVITY_YPSS
        _poise = _norm(qb.get('poise', 80.0))
        _armN = _norm(arm)
        _acc = _norm(qb.get('accuracy', 80.0))
        # ⚠️ SQUARED (2026-12-08): at the share of his range alone, deep misses came up short 47% of the time against the
        # NFL's 34% (BDB 2021, incompletions thrown 20+, `bdb_ball_flight.py`) -- the balls the owner saw drop onto defenders
        if _roll() < max(0.0, min(1.0, _td / _range)) ** MISS_SHORT_EXP:
            cause = 'short'
        elif state.pressuredNow and _roll() < 1.0 - _poise:
            cause = 'short' if _roll() < 0.5 else 'high'
        elif _roll() < _armN * (1.0 - _acc):
            cause = 'high'
        else:
            cause = 'wide'
        if cause == 'short':
            ang = _math.atan2(-_uy, -_ux)                    # back along the throw
            ballZ = _fs.THROW_Z_CHEST
            state.underthrown = True
        elif cause == 'high':
            ang = _math.atan2(_uy, _ux)                      # on past him
            ballZ = _fs.THROW_Z_CHEST + _fs.THROW_Z_MISS * (0.5 + _roll()) * missScale
            state.overthrown = True
        else:
            ang = _math.atan2(_ux, -_uy) if _roll() < 0.5 else _math.atan2(-_ux, _uy)   # either side of the line
            ballZ = _fs.THROW_Z_CHEST + _fs.THROW_Z_MISS * (_roll() - 0.5) * missScale
            ballZ = max(0.0, ballZ)
        state.missCause = cause
    if miss > 0.0 and THROW_MISS_UNDERTHROWN and not MISS_BY_CAUSE:
        # ⚠️ A DEEP MISS COMES UP SHORT, AND HOW OFTEN IS THE ARM'S (owner, 2026-09-27: *"these are the
        # most difficult throws to be on target, and I'd expect most to be underthrown and at risk of
        # interception"*). The miss went in a random direction, so of the off-target throws beyond 20
        # air yards NOT ONE landed short of the receiver -- and the underthrow, the ball he has to come
        # back for while the man trailing him and the safety close, is where deep interceptions come
        # from. A throw near the limit of his arm errs short: the share that does is how much of his
        # range the throw uses (`releaseSpeed`, flat out at 45 degrees), so a cannon rarely comes up
        # short and a weak arm does on most deep misses. Drawn off the private stream (`sideRandom`).
        _pq = fld.get('qb')
        _frm = (_pq.x, _pq.y) if _pq is not None else (fld.los, 0.0)
        _v = _fs.releaseSpeed(arm)
        _range = _v * _v / _fs.GRAVITY_YPSS
        _d = _math.hypot(aimX - _frm[0], aimY - _frm[1])
        _side = _fs.sideRandom(fld, 'qb', 'underthrow', round(fld.clock, 3))
        if _side is not None and _side.random() < max(0.0, min(1.0, _d / _range)):
            ang = _math.atan2(_frm[1] - aimY, _frm[0] - aimX)       # back along the throw
            ballZ = _fs.THROW_Z_CHEST                                 # short, not high: who gets there first
            state.underthrown = True
    _land = (aimX + miss * _math.cos(ang), aimY + miss * _math.sin(ang))
    if THROW_HANG_CAPPED:
        _pq = fld.get('qb')
        _o = (_pq.x, _pq.y) if _pq is not None else (fld.los, 0.0)
        secs = min(secs, _fs.maxHangSeconds(_math.hypot(_land[0] - _o[0], _land[1] - _o[1])))
    state.beyondArm = False
    if ARM_LIMITS_THROW and fld.get('qb') is not None:
        _pq = fld.get('qb')
        _land, secs, state.beyondArm = _heldToArm(_pq, (_pq.x, _pq.y), _land, secs, ballZ)
        if state.beyondArm:
            state.underthrown = True
    engagedAtRelease ={a.slot for a in fld.side(_fs.DEFENSE) if a.engagedWith is not None}   # `_batAtLine`
    fld.throw('qb', receiver['slot'], _land, secs, z=ballZ)
    state.flight = secs
    batted, reached = None, None
    # where the ball was aimed, downfield of the line at the release -- the NFL's air yards, read the same way for every
    # throw whatever became of it (`airYards` is the catch depth for a completion and the route's tier otherwise)
    state.aimYards = aimX - fld.los
    # ⚠️ STEP TO THE CATCH, NOT PAST IT. Advancing whole rounds let the ball land mid-round and
    # everyone keep moving to the round's end before the arrival was judged; the last step is
    # trimmed so the catch is read where the ball actually comes down.
    while fld.ball is not None and fld.ball.seconds > 1e-9:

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
        dt = min(_fs.STEP_SECONDS, fld.ball.seconds)
        bat = _batAtLine(fld, dt, rng, engagedAtRelease) if TIP_LIVE else None
        if bat is not None:
            if bat[0] > 1e-6:
                fld.step(bat[0])
            state.now = fld.clock
            batted = bat[1]
            break
        got = _reachInFlight(fld, dt, receiver['slot'], getattr(state, 'releaseAt', None)) \
            if (TIP_LIVE and REACH_IN_FLIGHT) else None
        if got is not None:
            if got[0] > 1e-6:
                fld.step(got[0])
            state.now = fld.clock
            reached = got[1]
            break
        over = _overHimWithin(fld, dt) if (CATCH_AS_IT_PASSES and CATCH_OVER_HIM_LOOKAHEAD) else None
        if over is not None and over > 1e-6:
            fld.step(over)
        state.now = fld.clock
        if over is not None:
            _endFlightHere(fld)
        else:
            fld.step(dt)
            state.now = fld.clock
        if CATCH_AS_IT_PASSES and fld.ball is not None and fld.ball.seconds > 1e-9:
            _passingOverHim(fld, state)
        obs = getattr(state, '_observer', None)
        if obs is not None:
            state.ballFlight = max(0.0, 1.0 - fld.ball.seconds / max(1e-6, secs))
            obs(state, 'ball in the air')
    state.ballFlight = None
    flying = fld.ball
    if batted is not None:
        # a hand in the lane at the line: the ball is knocked down, or popped up and played (`_liveTip`)
        b = fld.ball
        pos, vel = b.posAt(b.flown()), b.velAt(b.flown())
        fld.ball = None
        state.battedBy = batted
        fld.moveLog = getattr(fld, 'moveLog', []) + [(batted, 'qb', 'bats the pass')]
        fld.catchNote = {'kind': 'broken up', 'by': batted, 'on': receiver['slot'], 'how': 'batted', 'path': 'line'}
        live, who = _liveTip(state, fld, rng, batted, 'bat', pos, vel)
        outcome, byWho, dR, dD = live, who, 99.0, 99.0
        if live == 'incomplete':
            byWho = batted
        flying = None
    elif reached is not None:
        # a man the ball goes by on its way to his receiver plays it: he catches it, or it comes off his hands and is
        # knocked down or played on (`_reachInFlight`, `_liveTip`)
        b = fld.ball
        pos, vel = b.posAt(b.flown()), b.velAt(b.flown())
        _endFlightHere(fld)                                    # the ball as it met his hand, for the film
        fld.ball = None
        outcome, byWho, dR, dD = _playInFlight(state, fld, rng, reached, receiver['slot'], pos, vel)
        note0 = {'kind': 'broken up', 'by': reached}           # a tip off him that somebody caught was off his hands
        # ⚠️ KNOCKED DOWN, NOT GONE (owner, 2026-10-29, film g31 Q1 1:17: *"the ball just disappears at the spot where its
        # broken up"*). A ball he got a hand to and that died is the after-whistle film's to knock away (`_afterTheWhistle`,
        # 'broken up'), as at the catch point; a tip that stayed live has already been played (`_liveTip`).
        flying = None if TIP_TOUCH_FLIES else (b if (outcome == 'incomplete' and not getattr(state, 'tipped', False)) else None)
    else:
        fld._jarLater = _fs.CATCH_HIT_ON_CONTACT       # a hit coming lands when he gets there (`field_state.jarOnContact`)
        outcome, byWho, dR, dD = _fs.resolveArrival(fld, rng)
        fld._jarLater = False
        note0 = getattr(fld, 'catchNote', None) or {}
        toucher = (note0.get('by') if note0.get('kind') in ('dropped', 'broken up') else None)
        if TIP_LIVE and outcome == 'incomplete' and toucher and fld.ball is not None:
            # off his hands, or off the defender's: dead, or popped up and played (`_liveTip`)
            b = fld.ball
            pos, vel = b.posAt(b.flown()), b.velAt(b.flown())
            fld.ball = None
            live, who = _liveTip(state, fld, rng, toucher, 'drop' if note0.get('kind') == 'dropped' else 'breakup', pos, vel)
            if live != 'incomplete' or getattr(state, 'tipped', False):
                outcome, byWho = live, (who if live != 'incomplete' else byWho)
                flying = None
            elif TIP_TOUCH_FLIES:
                flying = None                                  # flown to the grass (`_tipBall`); the film picks it up there
    if outcome in ('complete', 'intercepted') and getattr(state, 'tipped', False):
        off = getattr(state, 'battedBy', None) or (note0.get('by') if batted is None else None)
        if outcome == 'complete':
            receiver = dict(receiver, slot=byWho)
            state.caughtBy = byWho
            fld.catchNote = {'kind': 'catch how', 'by': byWho, 'how': 'tipped', 'off': off}
        else:
            fld.catchNote = {'kind': 'pick how', 'by': byWho, 'how': 'tipped', 'off': off}
    elif getattr(state, 'tipped', False) and isinstance(getattr(fld, 'catchNote', None), dict):
        fld.catchNote = dict(fld.catchNote, tipped=True)
    # ⚠️ THE BALL AS THE ARRIVAL LEFT IT (owner, 2026-10-27, Q2 1:27: *"on pass breakups or possibly any incompletion, the
    # ball has a tendency to bounce around wildly"*). Played on along its path to where he could get to it
    # (`field_state._carryToCatch`), the ball is a new one further on; the film's loose ball started from the old one's
    # spot, so it jumped back a yard and flew on again.
    flying = fld.ball or flying
    sepAtCatch = max(0.0, dD - dR)
    state.sepAtCatch = sepAtCatch                 # on every arrival: the narration reads how open he was (`live_credit.narrate`)
    if outcome == 'intercepted':
        state.interceptedBy = byWho
    fld.ball = None

    if outcome != 'complete':
        if outcome == 'intercepted':
            state.outcome = 'interception'
            # ⚠️ THE MAN WHO CAUGHT IT, set from the arrival above. This used to overwrite it
            # with whoever was ASSIGNED to the receiver -- written when the coverage model said
            # THAT a pass was picked but never by whom. The field says who got there, and
            # measured, safeties made 144 of 170 picks that went in the book as a corner's.
            if TURNOVER_RETURNS and byWho and fld.get(byWho) is not None:
                _obs = getattr(state, '_observer', None)
                state.returnInfo = runItBack(fld, byWho, rng, startEvent='interception',
                                             observer=(lambda _f, label: _obs(state, label)) if _obs else None)
                state.now = fld.clock
        else:
            state.outcome = 'incomplete'
            out = _out(state)
            _afterTheWhistle(state, ball=flying, note=getattr(fld, 'catchNote', None))
            return out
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
    _airBefore = state.airYards
    _caught = state.field.get(receiver['slot'])
    if _caught is not None:
        # a ball caught in the end zone is a touchdown from the line of scrimmage, no further
        air = min(_caught.x, _fs.GOAL_LINE) - state.field.los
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
    _fs.secureTheCatch(fld, caught)       # he secures it before he runs with it (`field_state.CATCH_SECURE_RUN`)
    # ⚠️ THE TWO OBSERVERS TAKE DIFFERENT THINGS, AND UNIFYING THE CARRIER CROSSED THEM.
    # `resolve` calls `observer(playState, label)`; `carryUntilDown` calls `observer(field,
    # label)`. Handing the play's observer straight through fed a FieldState to a callback
    # expecting a PlayState -- `tools/export_resolved.py` is the only caller that exercises it,
    # so it broke the viewer and nothing else, silently.
    _obs = getattr(state, '_observer', None)
    carried = carryUntilDown(fld, receiver['slot'], rng, maxSeconds=22.5,
                             # ⚠️ A CATCH IN THE END ZONE IS A TOUCHDOWN FROM THE GOAL LINE (owner, 2026-10-27, the KCS/COL film Q2
                             # 9:54: *"it looks like COL scored a TD, but then they play 2 more plays after that"*). His yards
                             # after the catch ran from where he caught it to where he went down, held at the goal line -- so a
                             # ball caught 2.8 yd deep booked 11 air yards and -2.8 after the catch, 8 yards to the 3, and 154 of
                             # 170 end-zone catches in 180 light games lost the touchdown. The air yards stop at the goal line;
                             # so does the start of the run after the catch.
                             startX=min(caught.x, _fs.GOAL_LINE) if caught is not None else fld.los,
                             startEvent='catch', jarrable=True,
                             observer=(lambda _f, label: _obs(state, label)) if _obs else None)
    if carried.get('outcome') == 'jarred':
        # knocked loose before he had it secured: an incomplete pass, broken up by the man who hit him
        state.outcome = 'incomplete'
        state.airYards = _airBefore
        state.now = fld.clock
        out = _out(state)
        _afterTheWhistle(state, note=fld.catchNote)
        return out
    state.yac = float(carried['yards'])
    state.outOfBounds = bool(carried.get('outOfBounds'))
    state.tackleSeconds = float(carried.get('seconds', 0.0))
    state.tackledBy = carried.get('tackledBy')
    state.carrierMoves = carried.get('moves', [])
    state.carry = {k: carried.get(k) for k in ('fumble', 'possessionLost', 'spotReal', 'touchdown', 'safety', 'touchback')}
    state.endY = carried.get('endY')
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
    # ⚠️ TWO DEEP IS COVER 2: each safety owns a deep half, and the seam between them is the
    # zone's known soft spot rather than an accident (owner, 2026-09-24: eleven a side).
    's': (17.0, -10.0),
    's2': (17.0, 10.0),
}
ZONE_RADIUS = 6.0

# ⚠️ NFL COVERAGES, IN THIS LEAGUE'S PERSONNEL (2026-09-28). Four rush from the line; the droppers
# are the end (aligned left, over the tight end), the linebacker (right), the fifth lineman (the
# middle, at linebacker depth), two corners and two safeties. Each job is ('man',) -- his man from
# the base pairing -- or ('zone', depth off the line, y off the field's middle), or ('deep', lane
# centre y, lane width). Landmarks are the standard drops: flats ~6 yards deep at the numbers,
# curls and hooks 9-11, the deep field split into halves (26.7 wide), thirds (17.8) or quarters (13.3).
_FIELD_WIDTH = 53.3
# ⚠️ THE UNDERNEATH ZONES SIT WHERE THE NFL'S LINEBACKERS ARE WHEN THE BALL COMES OUT (2026-10-14, the zone skill): NFL
# 2023 against zone (`bdb2026_zone.py`), coverage defenders' depth past the line at the throw: ILB p50 6.2, MLB 6.8, OLB 5.5
# (CB 10.1, safeties 15-16). The hook and curl landmarks were 8-10 yd, so a short throw always found grass in front of
# them. The flat corners of Cover 2 (6) and Cover 1's robber (11) are their own jobs and keep theirs.
UNDER_DEPTH = float(_os.environ.get('FLOOS_UNDER_DEPTH', '7.0'))
# ⚠️ THE SHELL IS THE CALL'S (2026-10-14, the deep coverage). Every safety lined up at 12 yd whatever was called; NFL 2023
# (BDB 2026), the deepest defender at the snap: 13.8 (Cover 1), 13.9 (Cover 3), 14.5 (Cover 2), 12.5 (Cover 4) -- and in
# a single-high call the second safety is already down at 7.4-8.5.
EDGE_RUN_CLOSES = _os.environ.get('FLOOS_EDGE_RUN_CLOSES', '1') not in ('0', 'False')   # (`_runOdds`)
EDGE_LANE_DEGREES = float(_os.environ.get('FLOOS_EDGE_LANE_DEGREES', '70.0'))   # outside the tackles: how far off straight he looks
POCKET_RUN_ODDS = float(_os.environ.get('FLOOS_POCKET_RUN', '1.0'))   # ...scaling the roll from the pocket
SCRAMBLE_READ_REACTS = _os.environ.get('FLOOS_SCRAMBLE_READ_REACTS', '1' if _fs.PASSER_DICE else '0') not in ('0', 'False')
SCRAMBLE_GAIN_SHARE = float(_os.environ.get('FLOOS_SCRAMBLE_GAIN_SHARE', '0.15'))   # of his run bar, as yards past the line
SCRAMBLE_RUN_TEMP = float(_os.environ.get('FLOOS_SCRAMBLE_RUN_TEMP', '0.4'))   # yards of room over his bar per e-fold
# ⚠️ THE DEEP SHOT IS HIS CALL (owner, 2026-10-14: *"some QBs would be more likely to throw into coverage than others"*;
# 2026-10-15: *"yes continue"*). The window decides WHEN he throws, not whether he throws deep into coverage: lowering it
# left separation at the release at 3.4-4.0 yd on 15-30 yd throws where the NFL throws them at 1.7-2.4 (BDB 2021,
# `bdb_window.py`), so deep balls went only to open men (30+ air caught 48%, NFL 29%). A one-on-one deep receiver gets a
# roll (`_deepShot`) whose odds are the passer's boldness -- flair, the lack of discipline, his arm -- so a gunslinger takes
# the shots a careful passer leaves, and lives with the picks the contested catch hands out.
DEEP_SHOT = _os.environ.get('FLOOS_DEEP_SHOT', '1') not in ('0', 'False')
DEEP_SHOT_AIR = float(_os.environ.get('FLOOS_DEEP_SHOT_AIR', '20.0'))             # yards: a catch point this far downfield is a shot
DEEP_SHOT_SEP = float(_os.environ.get('FLOOS_DEEP_SHOT_SEP', '3.5'))   # his man within this: one on one
DEEP_SHOT_OVER_TOP = 1.0         # ...and no deeper than this past him (trailing or level)
DEEP_SHOT_HELP_WIDTH = 8.0       # a man this close across and deeper than him is help over the top
DEEP_SHOT_HELP_DEPTH = 12.0      # ...within this far past him
DEEP_SHOT_ODDS = float(_os.environ.get('FLOOS_DEEP_SHOT_ODDS', '0.5'))   # the roll, an average passer
DEEP_SHOT_BOLD_K = float(_os.environ.get('FLOOS_DEEP_SHOT_BOLD_K', '10.0'))  # ...and how hard boldness tilts it
DEEP_SHOT_FLAIR = 0.5            # boldness: his flair...
DEEP_SHOT_DISCIPLINE = 0.3       # ...the lack of discipline...
DEEP_SHOT_ARM = 0.2              # ...and his arm
THROW_KEEPS_INBOUNDS = _os.environ.get('FLOOS_THROW_INBOUNDS', '1') not in ('0', 'False')
THROW_SIDELINE_ROOM = 1.0        # yards inside the sideline he puts a boundary throw, at most
DE_RUSHES = _os.environ.get('FLOOS_DE_RUSHES', '1') not in ('0', 'False')
DE_RUSH_SHARE = float(_os.environ.get('FLOOS_DE_RUSH_SHARE', '0.9'))
DE_SWAP_WITH = 'dl1'             # the lineman on his edge, who takes his place and his job
# ⚠️ BUT NOT HIS MAN (owner, 2026-10-26: *"ok lets try option 1"*). The end's man is the tight end, and handing it to the
# lineman who took his spot put a defensive tackle in man coverage on him on ~9 man-coverage dropbacks in 10 -- the
# nearest defender at the catch a lineman 2.4 yd off, and on the bootleg (play action, the tight end leaking into the
# flat) 4.7 yd: Boot 12.0 yd a dropback against the NFL's 6.82 for play-action rollouts, 90% to the tight end's flat.
# In a man call the tight end goes to a cover man -- the robber in Cover 1, the underneath zone in Cover 2 man -- and the
# lineman takes that man's zone. A zone call keeps the swap as it was: the lineman drops into the end's zone.
DE_MAN_TO_COVER = _os.environ.get('FLOOS_DE_MAN_TO_COVER', '1') not in ('0', 'False')
DE_MAN_HANDOFF = {'cover1': 's2', 'cover2man': 'dl5', 'cover0': 's2'}
# ⚠️ AND NOT HIS ZONE EITHER: A LINEBACKER DROPS, NOT THE LINEMAN (owner, 2026-10-31: *"the dropped lineman should be a
# linebacker, not dl1"*; of three options, *"End rushes as 4th, LB swaps"*). In a zone call the lineman who gave the end
# his rush spot took the end's zone -- in Cover 3 and Cover 4 the curl-flat 12-13 yd wide, where a receiver screen goes,
# so a defensive tackle was the man nearest a screen a second after the catch 55% of the time (NFL: a lineman 12%, BDB
# 2019, `tools/nfl_reference/bdb2019_wr_screen_defenders.py`). Now the end's job goes to the linebacker nearest him who is
# playing a zone (`dl5` on most snaps), the lineman takes that linebacker's job and spot, and the three rotate: the end
# onto the line, the lineman to the linebacker's spot, the linebacker to the end's. The rush is still four. In Cover 2
# man the end's man already goes to `dl5` (`DE_MAN_HANDOFF`), so the lineman plays `dl5`'s zone as before.
DE_SWAP_LINEBACKER = _os.environ.get('FLOOS_DE_SWAP_LB', '1') not in ('0', 'False')
DE_SWAP_BACKERS = ('dl5', 'lb')  # the backers who can take the end's job
DE_MAN_HANDOFF_DEPTH = 6.0       # ...and lines up this far off, over him (a safety on a tight end in man)
# ⚠️ THE BLITZ THE DEFENSE CALLED IS THE BLITZ THAT COMES (owner, 2026-11-02: *"do defenses blitz ever?"*, then *"do
# both"*). The game plan calls a linebacker blitz, a safety blitz or an all-out blitz (`gameplan.BlitzPackage`), and the
# field sent one extra man for all three -- the middle backer, 4.5 yd off the ball -- so a safety never rushed and nobody
# ever sent six (four league games: 18 all-out calls, never more than five rushing). Now a safety blitz sends the named
# safety, walked down before the snap (`BLITZ_SAFETY_DEPTH`), with the second safety rolling to the deep middle: a
# two-deep call turns single-high (`BLITZ_SINGLE_HIGH`), and the job the second safety had underneath is the hole the
# blitz costs. An all-out blitz sends the middle backer AND the safety -- six -- with Cover 0 behind it.
BLITZ_PACKAGES = _os.environ.get('FLOOS_BLITZ_PACKAGES', '1') not in ('0', 'False')
BLITZ_SINGLE_HIGH = {'cover2': 'cover3', 'cover4': 'cover3', 'cover2man': 'cover1'}
BLITZ_SAFETY_DEPTH = 6.0        # yards off the ball a blitzing safety lines up (walked down into the box)
BLITZ_SAFETY_WIDTH = 5.0        # ...no wider than this off the ball: over the guard to the tackle
DEEP_SHELL = _os.environ.get('FLOOS_DEEP_SHELL', '1') not in ('0', 'False')
SHELL_DEPTH = 14.0
SHELL_DEPTH_QUARTERS = 12.5
SHELL_END_LINE_ROOM = 1.5       # a deep man lines up no deeper than this short of the end line
SHELL_ROTATED_DEPTH = 8.0
DEEP_CORNERS_OFF = _os.environ.get('FLOOS_DEEP_CORNERS_OFF', '1') not in ('0', 'False')
SHELL_CORNER_DEPTH = 7.5        # a corner with a deep zone lines up this far off (`_alignShell`)
SHELL_JOBS_FOLLOW = _os.environ.get('FLOOS_SHELL_JOBS_FOLLOW', '1') not in ('0', 'False')


def _resetDepth(a, f):
    """⚠️ THE SHELL MOVES THE MAN AFTER HIS JOBS WERE HANDED OUT (2026-10-18, the breakaways): a deep safety's reading
    posture still held the 12 yards he stood at before the shell put him at 14 -- he walked up to it from the snap -- and
    his deep job took its drop from wherever he was when it first ran. Both start where he lines up (`SHELL_JOBS_FOLLOW`)."""
    if not SHELL_JOBS_FOLLOW:
        return
    a.heldTarget = None                   # and the point he was steering at before he moved: he looks again
    ob = getattr(a, 'objective', None)
    for job in (ob, getattr(ob, 'posture', None), getattr(ob, 'passJob', None), getattr(ob, 'runJob', None)):
        if job is None:
            continue
        if type(job).__name__ == 'ReadStance' and getattr(job, 'depth', 0.0):
            job.depth = a.x - f.los
        if hasattr(job, 'depth0'):
            job.depth0 = a.x - f.los
SHELL_TWO_DEEP_SPLIT = _os.environ.get('FLOOS_TWO_DEEP_SPLIT', '1') not in ('0', 'False')   # (`_alignShell`)
COVER2_SAFETY_Y = float(_os.environ.get('FLOOS_COVER2_SAFETY_Y', '9.5'))   # yards off the middle a Cover 2 half is played from
NAMED_COVERAGES = {
    # three deep, four under: the league's most common call
    'cover3': {'cb1': ('deep', -17.8, 17.8), 'cb2': ('deep', 17.8, 17.8), 's': ('deep', 0.0, 17.8),
               'de': ('zone', UNDER_DEPTH, -13.0), 's2': ('zone', UNDER_DEPTH, 13.0),
               'dl5': ('zone', UNDER_DEPTH, -5.0), 'lb': ('zone', UNDER_DEPTH, 5.0)},
    # man-free: man on every eligible, one deep in the middle, a robber in the short hole
    'cover1': {'cb1': ('man',), 'cb2': ('man',), 'de': ('man',), 'lb': ('man',),
               's': ('deep', 0.0, _FIELD_WIDTH), 's2': ('zone', 11.0, 0.0), 'dl5': ('zone', 6.0, 0.0)},
    # quarters: four deep, three under
    'cover4': {'cb1': ('deep', -20.0, 13.3), 's': ('deep', -6.7, 13.3), 's2': ('deep', 6.7, 13.3),
               'cb2': ('deep', 20.0, 13.3),
               'de': ('zone', UNDER_DEPTH, -12.0), 'lb': ('zone', UNDER_DEPTH, 12.0), 'dl5': ('zone', UNDER_DEPTH, 0.0)},
    # two deep halves, five under: corners squat in the flats
    # ⚠️ A HALF IS HIS LANE; HE PLAYS IT FROM INSIDE ITS MIDDLE (owner, 2026-10-19: *"try the width first"*). At the middle of
    # each half (13.3 yd off the middle) the two stood 26.6 apart and the far one was 26-28 yd across from the throw; NFL
    # 2023 (BDB 2026, `bdb2026_safety_width.py`), Cover 2's safeties are 6.8 off the middle at the snap and 9.5 at the throw,
    # 19 apart (Cover 2 man 9.4, 18.4). The fourth term is where across he plays (`CoverDeep.home`).
    'cover2': {'s': ('deep', -13.3, 26.7, -COVER2_SAFETY_Y), 's2': ('deep', 13.3, 26.7, COVER2_SAFETY_Y),
               'cb1': ('zone', 6.0, -16.0), 'cb2': ('zone', 6.0, 16.0),
               'de': ('zone', UNDER_DEPTH, -7.0), 'lb': ('zone', UNDER_DEPTH, 7.0), 'dl5': ('zone', UNDER_DEPTH, 0.0)},
    # two deep halves, man under (the call every pass used before)
    'cover2man': {'cb1': ('man',), 'cb2': ('man',), 'de': ('man',), 'lb': ('man',),
                  's': ('deep', -13.3, 26.7, -COVER2_SAFETY_Y), 's2': ('deep', 13.3, 26.7, COVER2_SAFETY_Y),
                  'dl5': ('zone', UNDER_DEPTH, 0.0)},
}
# ⚠️ AN ALL-OUT BLITZ PLAYS COVER 0 (`BLITZ_PACKAGES`): man on every eligible and nobody deep -- the safety and the
# middle backer are rushing -- with the second safety in the short hole. Never called on its own (not in the shares).
NAMED_COVERAGES['cover0'] = {'cb1': ('man',), 'cb2': ('man',), 'de': ('man',), 'lb': ('man',),
                             's2': ('zone', 6.0, 0.0), 'dl5': ('zone', 6.0, 0.0)}
# How often the league calls each (NFL charting, 2023-24, approximately: Cover 6 folded into quarters,
# Cover 0 not modelled). The shares ARE the design input -- how often a defense calls something --
# not an outcome anybody tuned toward.
COVERAGE_SHARES = (('cover3', 0.35), ('cover1', 0.24), ('cover4', 0.18), ('cover2', 0.13), ('cover2man', 0.05))
COVERAGE_CALLS_ENABLED = True
SCREEN_PATIENCE = int(_os.environ.get('FLOOS_SCREEN_PATIENCE', '0'))   # reads a screen waits on its man (`resolve`); OFF: 3 traded throwaways for sacks (61 / 56 against 81 / 35 of 400)
SCREEN_THROW_BAR = float(_os.environ.get('FLOOS_SCREEN_BAR', '15.0'))   # openness a screen is thrown at (`resolve`); 0 = by value
SCREEN_ONE_READ = _os.environ.get('FLOOS_SCREEN_ONE_READ', '1') not in ('0', 'False')   # (`_progression`)
SCREEN_THROWN_ON_THE_SET = _os.environ.get('FLOOS_SCREEN_ON_SET', '1') not in ('0', 'False')   # (`_hasShownRoute`)
SCREEN_CALLS_ENABLED = True     # a screen is walled off and caught behind the line (`field_state.screenCall`)


def pickCoverage(rng) -> str:
    """The call for this snap, at the league's rates. No stream means the old call."""
    if rng is None:
        return 'cover2man'
    total = sum(w for _n, w in COVERAGE_SHARES)
    pick = rng.random() * total
    for name, w in COVERAGE_SHARES:
        pick -= w
        if pick <= 0.0:
            return name
    return COVERAGE_SHARES[-1][0]

_COVER_BY_RECEIVER = {'wr1': 'cb1', 'wr2': 'cb2', 'te': 'de', 'rb': 'lb'}
_BASE_RUN_COVERAGE = {d: r for r, d in _COVER_BY_RECEIVER.items()}

def _projectedCatch(field, rcv, secs):
    """Where the passer expects the receiver to be when a ball of `secs` flight arrives.

    His own route, walked forward (`RunRoute.project`) -- or, for a man not running one, his
    current velocity carried on.
    """
    if rcv is None:
        return None
    obj = _fs.liveObjective(rcv)
    if isinstance(obj, _fs.RunRoute) and not obj.drilling:
        return obj.project(rcv, field, secs, thrown=True)
    return (rcv.x + rcv.vxs * secs, rcv.y + rcv.vys * secs)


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
    out = {'outcome': st.outcome, 'seconds': st.now, 'reads': st.round, 'sackedBy': st.sackedBy,
           'target': (st.target or {}).get('slot'), 'openness': st.openness,
           'pressured': st.pressured, 'pressures': st.pressures,
           'yac': st.yac, 'airYards': st.airYards, 'aimYards': getattr(st, 'aimYards', None), 'forced': st.forced,
           'sepAtCatch': st.sepAtCatch, 'tackleSeconds': st.tackleSeconds,
           'tackledBy': st.tackledBy, 'interceptedBy': st.interceptedBy,
           'throwQuality': st.throwQuality, 'overthrown': st.overthrown, 'contested': st.contested,
           'carrierMoves': list(st.carrierMoves),
           'rushYards': getattr(st, 'rushYards', None),
           'outOfBounds': bool(getattr(st, 'outOfBounds', False)),
           'slid': bool(getattr(st, 'slid', False)),
           'coverage': getattr(st, 'coverageCall', None),
           'blitz': getattr(st, 'blitzPackage', None) if getattr(st, 'blitzSent', None) else None,
           'blitzers': list(getattr(st, 'blitzSent', None) or ()),
           'intendedAir': getattr(st, 'intendedAir', None),
           'turnoverReturn': getattr(st, 'returnInfo', None),
           'carry': getattr(st, 'carry', None),
           # where across the field from the snap the ball carrier went down: the next snap's spot (`physical_resolver`)
           'endY': getattr(st, 'endY', None),
           # what happened at the arrival -- dropped, broken up and by whom (`resolveArrival`) -- for the stats
           'catchNote': getattr(getattr(st, 'field', None), 'catchNote', None),
           # what happened along the way, in order -- moves, missed tackles, the pocket, a slide (`field.moveLog`): a
           # report the play text reads, as the film's exporter does (`tools/viewer/export.py`)
           'moveLog': [tuple(m) for m in (getattr(getattr(st, 'field', None), 'moveLog', None) or ())],
           'releaseSigma': getattr(st, 'releaseSigma', None), 'throwFlinch': getattr(st, 'throwFlinch', None),
           'arrivalSep': getattr(getattr(st, 'field', None), 'arrivalSep', None), 'missCause': getattr(st, 'missCause', None),
           'dropParts': getattr(getattr(st, 'field', None), 'dropParts', None),
           'catchChance': getattr(getattr(st, 'field', None), 'catchChance', None),   # his odds of holding it (a report)
           # a touched ball played on (`_liveTip`): who caught it when it was not the target, who batted it at the line
           'tipped': bool(getattr(st, 'tipped', False)), 'caughtBy': getattr(st, 'caughtBy', None),
           'battedBy': getattr(st, 'battedBy', None),
           'arrivalAir': getattr(getattr(st, 'field', None), 'arrivalAir', None),
           'throwawayWhy': getattr(st, 'throwawayWhy', None),   # which branch gave up the down (a report)
           'throwSpeed': getattr(st, 'throwSpeed', None),
           'releaseAt': getattr(st, 'releaseAt', None),
           'outOfPocket': (getattr(st, 'thrownOnRun', None) if st.outcome != 'throwaway'
                           else getattr(st, 'throwawayWhy', None) in ('scrambleGiveUp', 'scramblePatience')),
           'powersFired': list(getattr(getattr(st, 'field', None), 'powersFired', None) or ()),
           'glitchFired': getattr(getattr(st, 'field', None), 'glitchFired', None)}
    # where the quarterback went down, from the line (2026-09-27, light games: the game needs the loss)
    if st.outcome == 'sack':
        q = st.field.get('qb') if getattr(st, 'field', None) is not None else None
        out['sackYards'] = min(0.0, q.x - st.field.los) if q is not None else None
        out['endY'] = q.y if q is not None else None
    _record(st, out)
    if st.outcome == 'throwaway' and FILM_AFTER_WHISTLE > 0.0 and not getattr(st, '_whistled', False):
        _afterTheWhistle(st, throwAway=True)
    return out


# ⚠️ THE FILM RUNS ON PAST THE WHISTLE (owner, 2026-10-15: *"I'd also like to see drops actually animated, right now it
# stops when the ball reaches the target and its hard to know what happened if I dont look at the label, same with
# throw aways"*). The play is decided where it was -- its result and its seconds are already written -- and for the film
# only (`FILM_AFTER_WHISTLE`, set while a play is taped; 0 in a game, so a league pays nothing for it) the field runs on:
# a dropped ball pops off his hands and falls, a ball broken up deflects away, one over his head flies on to the turf,
# and a throwaway is thrown -- out past the nearest sideline -- and everyone pulls up.
FILM_AFTER_WHISTLE = 0.0         # seconds of film past the whistle (`tools/viewer/export.record` sets it)


class _PullUp(_fs.Objective):
    """The play is over: ease off."""
    def intent(self, a, field):
        return 'pulls up'

    def target(self, a, field, at):
        a.chosenSpeed = 0.0
        return (a.x + a.vxs * 0.4, a.y + a.vys * 0.4)

    def facing(self, a, field, at):
        """Easing off, he does not turn round: left to face where he drifted, a passer settling off his drop spun to
        face his own end zone on the film of every incompletion. (Film only: `FILM_AFTER_WHISTLE` is 0 in a game.)"""
        return (a.fx, a.fy)


def _afterTheWhistle(st, ball=None, note=None, throwAway=False):
    fld = getattr(st, 'field', None)
    if FILM_AFTER_WHISTLE <= 0.0 or fld is None or getattr(st, '_whistled', False):
        return
    st._whistled = True
    # seeded from numbers only: a string's hash changes from one process to the next, and the film must not
    rr = _random.Random(int(round(fld.clock * 1000)) * 7919 + len(st.outcome or '') * 104729 + 17)
    fld.whistleClock = fld.clock
    lb = None
    kind = (note or {}).get('kind')
    landed = getattr(st, 'tipLanded', None)
    if landed is not None and not throwAway:
        ball, kind = landed, None                     # a touched ball the engine flew to the grass: it goes on from there
    if throwAway:
        q = fld.get('qb')
        if q is None:
            return
        away = getattr(st, 'awayAt', None)
        if away is not None:
            # from the pocket: into the ground short of his man (`GROUNDING`)
            lx, ly = away[0]
            secs = max(0.3, _math.hypot(lx - q.x, ly - q.y) / 20.0)
        else:
            lo, hi = _fs.sidelines(fld)
            edge = lo if (q.y - lo) < (hi - q.y) else hi
            out = -1.0 if edge == lo else 1.0
            lx, ly = max(fld.los + 2.0, q.x + 5.0 + 8.0 * rr.random()), edge + out * (1.5 + 3.0 * rr.random())
            secs = max(0.35, _math.hypot(lx - q.x, ly - q.y) / 23.0)      # thrown hard and flat, out of play
        z0 = 1.9
        lb = _fs.LooseBall(q.x, q.y, z0, (lx - q.x) / secs, (ly - q.y) / secs, (0.5 * _fs.GRAVITY_YPSS * secs * secs - z0) / secs)
        fld.moveLog = getattr(fld, 'moveLog', []) + [('qb', None, 'throws it away')]
    elif (note or {}).get('late') and fld.get(note.get('on')) is not None:
        # jarred loose by the hit (`field_state.jarOnContact`): out of his arms the way the hitter was going, and up
        c, h = fld.get(note['on']), fld.get(note.get('by'))
        hx, hy = ((h.vxs, h.vys) if h is not None else (0.0, 0.0))
        ang = rr.random() * 2.0 * _math.pi
        lb = _fs.LooseBall(c.x, c.y, 1.1, c.vxs * 0.5 + hx * 0.4 + 1.2 * _math.cos(ang),
                           c.vys * 0.5 + hy * 0.4 + 1.2 * _math.sin(ang), 2.5 + rr.random())
    elif ball is not None:
        t = ball.total
        bx, by, bz = ball.posAt(t)
        vx, vy, vz = ball.velAt(t)
        r = fld.get(ball.to)
        if kind == 'dropped' and r is not None:
            # off his hands: most of its pace gone, up and away -- from where it MET his hands, which is where the ball is.
            # ⚠️ Started at his body (owner, 2026-10-23, the MON/SEA film, Q1 4:52: *"the ball takes a hard 90 degree turn
            # towards the receiver"*): a ball he reached for 1.8 yd off his frame jumped those 1.8 yd sideways in one frame.
            ang = rr.random() * 2.0 * _math.pi
            # ⚠️ ...and it goes on through them (owner, 2026-10-26, Q4 10:58: *"it stops in mid air and falls"*): off his hands
            # at 15% of its pace it read as a ball stopping short of him; a ball that hits the hands keeps a third of it
            lb = _fs.LooseBall(bx, by, max(0.5, bz), vx * 0.35 + 1.5 * _math.cos(ang), vy * 0.35 + 1.5 * _math.sin(ang), 2.5 + rr.random())
        elif kind == 'broken up':
            # knocked away: a third of its pace, turned, and up
            turn = _math.radians((rr.random() * 2.0 - 1.0) * 70.0)
            c, s_ = _math.cos(turn), _math.sin(turn)
            lb = _fs.LooseBall(bx, by, max(0.5, bz), (vx * c - vy * s_) * 0.35, (vx * s_ + vy * c) * 0.35, 2.0 + 2.0 * rr.random())
        else:
            lb = _fs.LooseBall(bx, by, max(0.05, bz), vx, vy, vz)    # nobody touched it: it flies on
    fld.ball = None
    fld.giveBall(None)
    for d in (getattr(fld, '_dice', None), getattr(fld, '_runDice', None)):
        if d:
            d.clear()
    for a in fld.actors.values():
        a.objective = _PullUp()
        a.engagedWith, a.diceBody = None, False
    if lb is not None and (throwAway or kind not in ('late',)):
        lb.digs = True                            # a thrown ball into the grass dies (`field_state.BALL_DIGS_IN`)
    fld.looseBall = lb
    end = fld.clock + (max(FILM_AFTER_WHISTLE, secs + 0.4) if throwAway else FILM_AFTER_WHISTLE)
    # ⚠️ THE BALL MOVES WITH THE STEP, NOT AFTER IT (owner, 2026-10-28, Q3 14:08: *"just past the apex it stutters
    # slightly. the flight isnt smooth"*). The step films its frame, so moving the ball after it drew the first frame
    # past the arrival with the ball where it already was -- held a frame in mid air on a third of incompletions -- and
    # every frame after it a step behind.
    while fld.clock < end - 1e-9:
        if lb is not None:
            lb.advance(_fs.STEP_SECONDS, rr)
        fld.step()
    fld.looseBall = None
