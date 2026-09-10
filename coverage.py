import math
"""Coverage as turns: the jam, the mirror, and the zone defender's held action.

⚠️ WHAT THIS REPLACES. `calculateReceiverOpenness` takes a receiver and a coverage rating
and NOTHING ELSE — no depth, no route, no position — so a defender covered a go route
exactly as well as a screen. Measured over 4,189 routes, mean openness came out short 59.4
/ medium 59.5 / long 58.5 / DEEP 61.4: flat, with the deep band the MOST open of all, and
deep passes completing 61.7% against a real-world ~38%.

`routes.SEPARATION_BY_TIER` was added to patch that, and it is a hand-tuned constant
standing in for geometry. ⚠️ **THE CLAIM THIS MODULE HAS TO EARN is that the depth gradient
falls out of DISTANCE AND TIME instead — a deep route is hard to complete because the
defender has more rounds to close, which is a fact and not a table.**

⚠️ AND MAN COVERAGE DOES NOT START AS A FOOTRACE. There is no press, jam or release concept
anywhere in the engine today, so the first thing that happens in real man coverage is the
one thing never modelled — and per the pursuit measurement it is most of the answer to how
a slower defender ever stays with a quicker receiver. He does not run with him; he disrupts
the release.
"""
from typing import Optional
import field as _field
import routes as _routes

# ── Technique ───────────────────────────────────────────────────────────────
PRESS = 'press'      # contest the release. Win and his timing breaks; lose and he is gone.
OFF = 'off'          # concede the quick throw, keep everything in front.
ZONE = 'zone'        # an area, not a man — the held action.

# Where a defender starts, in yards of cushion.
PRESS_CUSHION = 1.0
OFF_CUSHION = 6.0
OFF_CUSHION_CLOSE_PER_ROUND = 0.35
ZONE_BREAK_REACH = 2.6         # ground a zone defender covers breaking on the ball  # how fast an off corner eats his own head start

# ⚠️ THE JAM'S CURRENCY IS TIME, NOT SPEED. A won jam does not slow the receiver — it costs
# him a ROUND, so his break arrives late and the quarterback's progression reaches that read
# before he does. That is how coverage actually works, and it is the unit the whole
# initiative system already trades in, so it needs no velocity model.
JAM_BASE = 0.45
JAM_SWING = 0.014          # per point of (defender physicality - receiver's)
JAM_MIN, JAM_MAX = 0.05, 0.85

# ⚠️ AND LOSING THE JAM COSTS THE DEFENDER, or press is free and everyone presses. A beaten
# press is a defender with no cushion and a receiver already past him.
JAM_LOSS_CUSHION_PENALTY = 2.5

# The mirror: how separation moves per round in man coverage.
MIRROR_SWING = 0.055       # yards per point of (receiver quickness - defender coverage)
BREAK_SEPARATION = 1.9     # yards a clean break buys, before the defender's read
BREAK_READ_RECOVERY = 0.75 # ...of which a defender who reads it takes back

# ── Openness from distance ──────────────────────────────────────────────────
# ⚠️ CALIBRATED TO THE ENGINE'S OWN SCALE so this is a like-for-like swap: `openness` is a
# 0-100 number the catch model already consumes, and the league mean it currently produces
# is 59.4. Separation of about 2.5 yards is therefore the middle of the distribution.
OPENNESS_AT_ZERO = 6.0
OPENNESS_PER_YARD = 10.5
OPENNESS_MAX = 96.0


def opennessFrom(separationYards: float) -> float:
    """Turn distance into the number the catch model already speaks."""
    o = OPENNESS_AT_ZERO + OPENNESS_PER_YARD * max(0.0, separationYards)
    return max(0.0, min(OPENNESS_MAX, o))


def jamChance(defenderPhysicality: float, receiverPhysicality: float) -> float:
    c = JAM_BASE + JAM_SWING * (float(defenderPhysicality) - float(receiverPhysicality))
    return max(JAM_MIN, min(JAM_MAX, c))


def resolveJam(defenderPhysicality, receiverPhysicality, technique, rng):
    """Returns (roundsLost, cushionPenalty). Only press contests the release.

    ⚠️ A ZONE DEFENDER DOES NOT JAM — he has an area, not a man — which is a third real
    difference between the coverages rather than a fourth multiplier on top of
    `routes.coverageEdge`.
    """
    if technique != PRESS:
        return (0, 0.0)
    if rng.random() < jamChance(defenderPhysicality, receiverPhysicality):
        return (1, 0.0)                                   # his timing is broken
    return (0, JAM_LOSS_CUSHION_PENALTY)                  # ...and now he is behind


def manSeparation(route, checkpoint, receiverQuickness, defenderCoverage,
                  technique=PRESS, jamRoundsLost=0, cushionPenalty=0.0,
                  readsTheBreak=False):
    """Yards between a receiver and the man covering him, at the top of `checkpoint`.

    ⚠️ SEPARATION ACCUMULATES OVER ROUNDS, which is the whole point — it is not one roll at
    the snap that later checkpoints merely reveal. A quicker receiver pulls away a little
    every round, a better defender claws it back, and the BREAK is where most of it is won.
    """
    # ⚠️ AN OFF CORNER IS CLOSING THE CUSHION, NOT DONATING IT. The alignment is a head
    # start measured at the SNAP, and it was being added to separation at every checkpoint
    # as a flat term that never decayed -- so a corner who lined up six yards off was still
    # six yards off when the ball arrived, on a three-yard slant. Measured in-engine once
    # the press rate became realistic (26%, from a hardcoded 100%), completions ran to 71.0%
    # against a real 65.0%: the old calibration was resting on half the league jamming.
    # He closes toward press alignment as the route develops, and can never do better than
    # a man who jammed at the line.
    cushion = (PRESS_CUSHION if technique == PRESS else OFF_CUSHION) + cushionPenalty
    live = max(0, checkpoint - jamRoundsLost)
    if live <= 0:
        return max(0.0, cushion - 0.5)                    # still fighting hands at the line

    if technique != PRESS:
        cushion = max(PRESS_CUSHION + cushionPenalty,
                      cushion - OFF_CUSHION_CLOSE_PER_ROUND * live)
    sep = cushion + MIRROR_SWING * (receiverQuickness - defenderCoverage) * live
    peak = _routes.routeSpec(route)['breaksAt']
    if live >= peak:
        gained = BREAK_SEPARATION - (BREAK_READ_RECOVERY if readsTheBreak else 0.0)
        sep += gained
        # ⚠️ AND HE CLOSES IT BACK AFTER THE BREAK — the defender is still taking turns, so
        # separation won at the break decays if the ball does not come out. This is where
        # the depth gradient comes from: a deep route breaks LATE and there is less time
        # left to be open in, while a slant breaks at once and the corner recovers.
        sep -= 0.45 * (live - peak)
    return max(0.0, sep)


def zoneSeparation(receiverPos, zoneCenter, zoneRadius=6.0):
    """A zone defender's separation is where the receiver is RELATIVE TO HIS AREA.

    ⚠️ THE HELD ACTION, ENTIRELY. He does not cover a man — he waits, and reacts when
    somebody enters. Deep in his zone he is on top of the throw; in the seam between zones
    nobody is.

    ⚠️ THE SCALE WAS NEVER MEASURED, because until zone coverage was wired this function
    had NO CALLERS -- it was authored alongside `field_state.Zone` and left speculative. Live
    on the 41% of snaps the engine calls as zone, the original 0.35 put a receiver standing
    on a landmark under a yard from cover and one at the edge of the area under three, so
    zone completed about 30% against man coverage's 70% and dragged the league to 53.6%.
    Real zone concedes the underneath catch and rallies; it does not erase the throw.

    ⚠️ IT IS A REAL DISTANCE, NOT A COMPRESSED ONE. Scaling by 0.80 inside the area and
    capping the soft spot at 7.5 yards were both arbitrary squeezes of a measurement the
    field already makes exactly, and they put zone separation at 1.35 yards against man
    coverage's 3.3 -- so zone completed 46% against man's 69.5% and picked at 5.33%. Real
    zone concedes MORE space underneath than man, not less: the defender is standing on a
    spot, not attached to a receiver. What he gets back is the break on the ball, which is
    what `ZONE_BREAK_REACH` is -- ground he covers once it is thrown, and the only reason a
    receiver near a landmark is covered at all.
    """
    d = _field.distance(receiverPos, zoneCenter)
    return max(0.0, d - ZONE_BREAK_REACH)


# ── The ball is in the air for rounds too ───────────────────────────────────
# ⚠️ THIS IS WHERE THE DEPTH GRADIENT ACTUALLY COMES FROM, and leaving it out reproduced the
# exact defect this module exists to fix. A first version measured openness at each route's
# own break and came out FLAT — 88.4 / 88.3 / 87.0 / 87.9 across the four bands — because the
# mirror is symmetric: a quicker receiver pulls away, a better defender claws back, and on
# average neither wins. There is no systematic depth effect in coverage ALONE.
#
# The asymmetry is the FLIGHT. A deep ball hangs; a screen does not. The defender is still
# taking turns while it is in the air, so a deep throw is contested by a defender who has had
# time to arrive and a quick throw is not. That is a fact about distance and time, and it is
# what `routes.SEPARATION_BY_TIER` was a hand-tuned stand-in for.
BALL_YARDS_PER_SECOND = 19.0
CLOSE_PER_FLIGHT_ROUND = 1.05      # yards a defender takes back while the ball travels


def flightRounds(airYards: float) -> float:
    return max(0.0, float(airYards)) / BALL_YARDS_PER_SECOND / _field.ROUND_SECONDS


# ⚠️ CALIBRATED TO REAL SEPARATION AT THE CATCH, which is ~2.7 yards on average. The model
# produced 4.05 and that single number was distorting everything downstream: 73% of catches
# came with 4+ yards of space, and since a receiver 5 yards clear of a defender running the
# same speed is never caught from behind, YAC came out at a mean of 22 against a real ~4.7.
# The gradient was already right (2.25 yards contested against 34.5 wide open) -- the whole
# distribution was simply shifted open.
SEPARATION_SCALE = 0.65


def separationAtCatch(separationAtThrow: float, airYards: float,
                      defenderClosing: float = 1.0) -> float:
    """What is left of his separation by the time the ball gets there."""
    closed = CLOSE_PER_FLIGHT_ROUND * flightRounds(airYards) * max(0.0, defenderClosing)
    return max(0.0, (separationAtThrow - closed) * SEPARATION_SCALE)


# ── ⚠️ THE CLAIM THIS MODULE HAD TO EARN, AND WHAT IT MEASURED ───────────────
# `routes.SEPARATION_BY_TIER` is a hand-tuned table added to stop deep passes completing at
# 61.7%. The claim was that the same gradient falls out of DISTANCE AND TIME instead. Over
# 8,000 sampled routes at real attribute spreads:
#
#   band      this model    engine native    the hand-tuned table
#   short        65.9           59.4                 59.5
#   medium       61.9           59.5                 57.4
#   long         56.6           58.5                 52.3
#   deep         48.6           61.4                 49.9
#   league mean  58.5           59.4
#
# ⚠️ IT REPRODUCES THE TABLE IT WOULD REPLACE, at the right league mean, from geometry — and
# the engine's NATIVE column is the defect it fixes: flat across the bands, with the deep
# band the MOST open of all.
#
# ⚠️ AND THE GRADIENT DOES NOT COME FROM COVERAGE. A first version measured openness at each
# route's own break and came out FLAT (88.4 / 88.3 / 87.0 / 87.9), because the mirror is
# symmetric — a quicker receiver pulls away, a better defender claws it back, and neither
# wins on average. The asymmetry is the BALL FLIGHT: a deep ball hangs for nearly two rounds
# while the defender keeps taking turns, and a screen does not. That is the whole mechanism,
# and it lives in `separationAtCatch` rather than anywhere in the coverage itself.
#
# ⚠️ NOTHING CONSUMES THIS YET, like `field.py` and `rush.py` before it.


# ── the ball in the air ──────────────────────────────────────────────────────
# ⚠️ EVERY THROW COSTS AT LEAST ONE TICK, AND THAT IS A RULING RATHER THAN THE PHYSICS
# (owner, 2026-08-30). By the arithmetic a slant hangs 0.16s = 0.24 of a tick and a quick
# out 0.58, so both would floor to ZERO reaction windows and no defender could ever break on
# a short throw — which is exactly how an interception ends up as a flat roll bolted on
# beside the model instead of something the model produces. The tick is what gives the
# defence its turn, so the floor is load-bearing: the reaction is the point.
FLIGHT_TICK_FLOOR = 1


def flightTicks(airYards: float) -> int:
    """Whole ticks the ball is airborne — the defence's window to react to the throw.

    ⚠️ Rounded UP, not to nearest. A ball still in the air when a tick ends is still in the
    air, and rounding 1.19 down to one tick silently hands a deep post the same reaction
    window as a hitch.
    """
    return max(FLIGHT_TICK_FLOOR,
               int(math.ceil(max(0.0, float(airYards)) / (BALL_YARDS_PER_SECOND * _field.ROUND_SECONDS))))


# ⚠️ THE DEFENDER'S HELD REACTION IS "BREAK ON THE BALL", and it is the mirror of the
# quarterback's reaction to pressure. Both sides now hold one action against a trigger, which
# is what makes the turn economy a system rather than an offensive feature. It also gives
# interceptions somewhere to COME FROM: today they are a flat roll standing beside the
# model, and the plan's whole complaint about `deception` and the block constants is that a
# flat number stands in wherever nobody contests anything over time.
BREAK_READ_PIVOT = 80.0
BREAK_READ_AT_PIVOT = 0.34
BREAK_READ_SWING = 0.011
BREAK_CLOSE_YARDS = 1.5          # ground a good break buys, per tick of flight
DRIFT_CLOSE_YARDS = 0.45         # ground he makes up anyway, just running with it
PICK_SEPARATION = -0.6           # in front of the receiver: he can take it
CONTEST_SEPARATION = 3.2       # close enough to play the ball
CONTEST_SKILL_SWING = 0.012
# ⚠️ Most balls a defender wins are BROKEN UP, not caught. Making every win a turnover put
# the deep interception rate above 30%.
PICK_GIVEN_WON = 0.50


def breakChance(defenderInstinct: float, defenderFocus: float, disguisePenalty: float = 0.0) -> float:
    """Whether he reads the throw and breaks, rather than drifting with his man."""
    read = defenderInstinct * 0.6 + defenderFocus * 0.4
    return max(0.03, min(0.90,
        BREAK_READ_AT_PIVOT + (read - BREAK_READ_PIVOT) * BREAK_READ_SWING - disguisePenalty))


# ⚠️ THE BALL HAS TO BE PUT THERE. Without a placement term the flight model assumed every
# throw was perfect, so an open receiver ALWAYS caught it and completions came out at
# 94-99% however the bar, contest range and pick rate were set. Real football misses roughly
# a third of its throws and most of those are not coverage at all — they are the throw.
# Accuracy also degrades under duress, and it degrades FASTEST for the least skilled, which
# is what makes a forced throw a real risk rather than a dice roll.
THROW_PIVOT = 80.0
# ⚠️ THIS IS THE LEAGUE'S COMPLETION CEILING, and 0.66 put it 15 points under football.
# Measured by separation rather than by average: a WIDE OPEN receiver -- 50+ openness, no
# defender in the frame -- completed 74% short and 75% medium, where real football catches
# an uncontested underneath throw at 85-90%. The read model cannot reach that number and
# neither can the throw bar (swept 26 to 38, completions moved 61.4% to 59.2%), because the
# ceiling is set here: a neutral passer was on target 66% of the time and a receiver cannot
# catch what is not thrown to him.
#
# ⚠️ AND THE FORCED THROW WAS THE WRONG SUSPECT. Forced throws are 24% of attempts and
# complete at 39.4%, which looks like the gap until the arithmetic is done: real football's
# 65% with 35% pressure at ~46% requires the CLEAN throw to be ~75%, so fixing the forced
# half cannot get there and the clean half is where the shortfall lives.
#
# 0.78 is real football's own number (league-average on-target runs 77-78%), not a value
# fitted to make the league land -- which is why it is trustworthy at the tails too.
THROW_AT_PIVOT = 0.78          # on-target rate for a neutral quarterback, clean
THROW_SWING = 0.009
THROW_FORCED_PENALTY = 0.26    # letting it go to a covered man with a rusher on him
# ⚠️ PRESSURE ONLY TAXED A *FORCED* THROW, so a quarterback with a man in his face throwing to
# an OPEN receiver was exactly as accurate as one standing clean (owner, 2026-09-09: *"does
# passing under pressure degrade the throw quality at all?"*). `forced` is set only when the
# best read is below the throw bar, so the whole pressured-and-open case paid nothing -- and
# that is most of what a pocket does to a passer. The result was a pocket with no gradient:
# fine, fine, fine, sack.
#
# ⚠️ IT IS SMALLER THAN THE FORCED PENALTY AND MUST STAY SO. Throwing to a covered man while
# being hit is a worse throw than throwing to an open one while being hit; collapsing the two
# would delete the distinction `forced` exists to draw.
THROW_DURESS_PENALTY = 0.11    # ...and letting it go to an OPEN man with a rusher on him
THROW_DEPTH_PENALTY = 0.006    # per air yard: a deep ball is harder to place
# ⚠️ A ball off target is not automatically incomplete — a good receiver goes and gets it,
# which is the bailout the receiver stat already tracks.
BAILOUT_PIVOT = 80.0
BAILOUT_AT_PIVOT = 0.30
BAILOUT_SWING = 0.010
# ⚠️ CALIBRATED TO REAL FOOTBALL, NOT TO THE SIM. Every other number in this build landed
# on the sim's own rate so the change would read as a mechanism swap, and this one
# deliberately does not: the sim throws 0.45% interceptions on 73.5% completions against a
# real ~2.3% and ~65%, so preserving it would have meant reproducing a known defect. The
# owner asked for this one to be fixed.
OFFTARGET_PICK_CHANCE = 0.25   # a badly missed ball can land in the wrong hands


def onTargetChance(accuracy, airYards, forced, duressSkill=None, pressured=False):
    """⚠️ THE DURESS PENALTY SCALES WITH SKILL. A composed, accurate passer loses far less
    off a forced throw than a poor one, so pressure punishes the weak rather than taxing
    everybody equally.

    ⚠️ AND IT APPLIES TO ANY THROW UNDER PRESSURE, not only a forced one. `forced` means the
    READ was not there; `pressured` means a rusher was. They are different facts and the model
    used to charge only the first, so a passer with a man in his face hitting an open receiver
    threw as well as one standing clean.
    """
    p = THROW_AT_PIVOT + (accuracy - THROW_PIVOT) * THROW_SWING
    p -= airYards * THROW_DEPTH_PENALTY
    if forced or pressured:
        skill = accuracy if duressSkill is None else duressSkill
        cost = THROW_FORCED_PENALTY if forced else THROW_DURESS_PENALTY
        p -= cost * (2.0 - max(0.4, min(1.6, skill / THROW_PIVOT)))
    return max(0.05, min(0.97, p))


def resolveFlight(separationAtRelease, airYards, defender, receiver, rng,
                  disguisePenalty=0.0, accuracy=80.0, forced=False, poise=None):
    """Carry the ball to the catch point, one tick at a time.

    Returns (outcome, separationAtCatch), outcome in 'complete'|'incomplete'|'intercepted'.

    ⚠️ THE INTERCEPTION IS AN OUTPUT. It needs a read, a break, enough flight time to use
    them, AND beating the receiver to the ball — today it is a flat roll standing beside the
    model. A quick slant gets one tick and is nearly unpickable; a bomb gets four, which is
    why long throws are risky without anyone having to say so.

    ⚠️ CLOSING GOES AS THE SQUARE ROOT OF FLIGHT TIME, NOT LINEARLY. Per-tick closing made a
    four-tick bomb collapse 6 yards of separation and picked at 33.9%; the receiver is also
    running, also tracking it, and also adjusting to the ball, so extra hang time has
    sharply diminishing returns for the defender.

    ⚠️ AND ARRIVING IS NOT INTERCEPTING — the receiver contests. Without him the defender
    took every ball he reached, which is the same "arrival equals outcome" mistake the pass
    rush made one layer earlier.
    """
    # Was it put where it had to go?
    onTarget = rng.random() < onTargetChance(accuracy, airYards, forced, poise)
    ticks = flightTicks(airYards)
    broke = rng.random() < breakChance(defender.get('instinct', 78),
                                       defender.get('focus', 78), disguisePenalty)
    close = (BREAK_CLOSE_YARDS if broke else DRIFT_CLOSE_YARDS) * math.sqrt(ticks)
    sep = float(separationAtRelease) - close
    if not onTarget:
        # Off target. The receiver can still rescue it, or it can go the other way.
        bail = BAILOUT_AT_PIVOT + (receiver.get('hands', 78) - BAILOUT_PIVOT) * BAILOUT_SWING
        if rng.random() < max(0.05, min(0.85, bail)):
            return 'complete', sep
        if broke and sep <= CONTEST_SEPARATION and rng.random() < OFFTARGET_PICK_CHANCE:
            return 'intercepted', sep
        return 'incomplete', sep
    if sep > CONTEST_SEPARATION:
        return 'complete', sep                      # nobody there; it is a catch
    # He is in position. Who comes down with it?
    dSkill = defender.get('ballSkills', defender.get('coverage', 78))
    rSkill = receiver.get('hands', 78) * 0.6 + receiver.get('physicality', 78) * 0.4
    # Being IN FRONT is what turns a contest into a chance at the ball.
    inFront = max(0.0, (CONTEST_SEPARATION - sep) / (CONTEST_SEPARATION - PICK_SEPARATION))
    edge = 0.5 + (dSkill - rSkill) * CONTEST_SKILL_SWING
    defenderWins = rng.random() < max(0.02, min(0.95, edge)) * inFront
    if not defenderWins:
        return 'complete', sep
    # He won it. In front and breaking on it, he can take it; otherwise he knocks it down.
    if broke and sep <= PICK_SEPARATION and rng.random() < PICK_GIVEN_WON:
        return 'intercepted', sep
    return 'incomplete', sep


def separationFrom(openness: float) -> float:
    """Inverse of `opennessFrom` — the yards implied by an openness number.

    ⚠️ The two must stay inverses or the throw is resolved against a different amount of
    space than the read was made on, and the quarterback's decision stops matching the
    outcome it produced.
    """
    return max(0.0, (float(openness) - OPENNESS_AT_ZERO) / OPENNESS_PER_YARD)


# ── the bridge to the engine's openness scale ────────────────────────────────
# ⚠️ THE TWO SCALES DIVERGED DELIBERATELY and neither is wrong. This model's openness is
# calibrated against REAL separation at the catch (~2.7 yards on average); the engine's
# `calculateReceiverOpenness` is its own 0-100 construct. Measured over a live sim and a
# matched model run on the same real rosters:
#
#                        p10   p50   p90   mean
#   engine                 27    53    81   53.4
#   model, AT THE THROW    11    42    65   38.4
#   model, at the catch     6    34    59   32.9
#
# ⚠️ AGAINST THE THROW, NOT THE CATCH. `calculateReceiverOpenness` answers how open he is
# AT THE READ; the first fit used the model's CATCH openness, which already has the
# defender's ball-flight closing subtracted — so the wiring treated a throw-time number as
# a catch-time one and never applied the closing at all. Measured in the engine, that put
# the selected target at 4.24 yards of separation where the model gives ~2.6, and the
# interception rate reached only 1.17% against a real ~2.3%.
#
# The offset against the throw is flat enough to be an offset rather than a curve fit
# (16, 11, 16 across the deciles) and the slope is ~1.
#
# ⚠️ ANYTHING COMPARING THE TWO MUST GO THROUGH HERE, a throw bar above all. That
# miscalibration already happened once inside this model: the bar stayed at 52 through a
# separation recalibration and completions fell to 58% while sacks doubled.
# ⚠️ The read this base describes — see `opennessForEngine`.
BASE_CHECKPOINT = 2

ENGINE_OPENNESS_OFFSET = 14.0


def toEngineOpenness(modelOpenness: float) -> float:
    """This model's openness, expressed on the engine's scale."""
    return max(0.0, min(100.0, float(modelOpenness) + ENGINE_OPENNESS_OFFSET))


def fromEngineOpenness(engineOpenness: float) -> float:
    """The engine's openness, expressed on this model's scale."""
    return max(0.0, float(engineOpenness) - ENGINE_OPENNESS_OFFSET)


def separationFromEngineOpenness(engineOpenness: float, airYards: float = None) -> float:
    """Yards of separation implied by an engine openness number.

    ⚠️ PASS `airYards` AND GET SEPARATION AT THE CATCH; omit it and you get separation at
    the THROW. The engine's number is a throw-time read, so anything asking what the
    defender can do to the ball has to carry it forward through the flight — that is the
    whole of why a deep ball is harder to complete than a hitch, and leaving it out made
    every throw look 1.6 yards more open than it was.
    """
    sep = separationFrom(fromEngineOpenness(engineOpenness))
    if airYards is None:
        return sep
    return separationAtCatch(sep / SEPARATION_SCALE, float(airYards))


def interceptionChance(separationYards, airYards, defender, receiver,
                       accuracy=80.0, forced=False, poise=None,
                       disguisePenalty=0.0) -> float:
    """The chance this throw is intercepted, as a percentage.

    ⚠️ THE SAME MODEL AS `resolveFlight`, IN CLOSED FORM. The engine resolves a pass through
    a `catchProbs` dictionary of competing percentages rather than by playing the ball out,
    so the flight model has to be able to state its answer as a number to slot in beside
    catch and drop. Both read the same constants; `test_coverage.py` pins them against each
    other by Monte Carlo, so a change to one that forgets the other fails.

    ⚠️ IT IS DRIVEN BY THE THROW, NOT BY THE COVERAGE, which is the whole finding. The
    engine's three additive terms are led by openness against coverage, and it produces
    0.45% interceptions against a real ~2.3% -- because a throw that is simply MISSED is
    not represented. Accuracy, depth and being forced are what put the ball where it should
    not be.
    """
    onTarget = onTargetChance(accuracy, airYards, forced, poise)
    broke = breakChance(defender.get('instinct', 78), defender.get('focus', 78),
                        disguisePenalty)
    ticks = flightTicks(airYards)
    close = (BREAK_CLOSE_YARDS if True else DRIFT_CLOSE_YARDS) * math.sqrt(ticks)
    sepIfBroke = float(separationYards) - close
    inRange = 1.0 if sepIfBroke <= CONTEST_SEPARATION else 0.0

    # Off target: he can still be bailed out, otherwise it can go the other way.
    bail = max(0.05, min(0.85, BAILOUT_AT_PIVOT
                         + (receiver.get('hands', 78) - BAILOUT_PIVOT) * BAILOUT_SWING))
    pOff = (1.0 - onTarget) * (1.0 - bail) * broke * inRange * OFFTARGET_PICK_CHANCE

    # On target and contested: he has to beat the receiver to it AND be in front.
    dSkill = defender.get('ballSkills', defender.get('coverage', 78))
    rSkill = receiver.get('hands', 78) * 0.6 + receiver.get('physicality', 78) * 0.4
    inFront = max(0.0, (CONTEST_SEPARATION - sepIfBroke)
                  / (CONTEST_SEPARATION - PICK_SEPARATION)) if inRange else 0.0
    edge = max(0.02, min(0.95, 0.5 + (dSkill - rSkill) * CONTEST_SKILL_SWING))
    pOn = (onTarget * inRange * edge * min(1.0, inFront) * broke
           * (1.0 if sepIfBroke <= PICK_SEPARATION else 0.0) * PICK_GIVEN_WON)
    return 100.0 * max(0.0, min(0.35, pOff + pOn))


def opennessForEngine(route, receiverAttrs, defenderRating, coverageType, rng,
                      readOrder=None):
    """Openness on the ENGINE's 0-100 scale, from this model's geometry.

    ⚠️ IT RETURNS THE ENGINE SCALE, NOT THIS MODEL'S. Everything downstream — the throw bar,
    the defer comparison, the catch probability, the interception model — is calibrated
    against `calculateReceiverOpenness`'s construct, so handing back a raw model number
    would silently re-price all four. `toEngineOpenness` is the one place that conversion
    lives.

    ⚠️ AT A NEUTRAL CHECKPOINT, NOT AT THE ROUTE'S BREAK, and this is the trap. Sampling at
    `breaksAt` looks obviously right — a route is open when it breaks — but this function
    returns the BASE that `routes.resolveDevelopment` then shapes per checkpoint downstream,
    so handing it the peak counts the break TWICE. Measured, it put the median at 62 against
    the engine's 53 and every receiver read more open than he was: completions rose to
    73.2% (from 70.9%, against a real ~65%) and interceptions FELL to 0.79%.
    At checkpoint 2 the model reproduces the engine's mean exactly (53.4) and its p10 (27).

    ⚠️ ITS OWN RNG, PASSED IN. `pocket.py` records six games diverging completely because an
    "observe-only" layer drew from the global stream; the caller seeds this per snap so the
    flag stays an A/B arm rather than a second simulation.
    """
    import routes as _routes
    _routes.routeSpec(route)                     # validates the route exists
    cp = BASE_CHECKPOINT
    technique = PRESS if rng.random() < 0.5 else OFF
    lost, penalty = resolveJam(defenderRating,
                               receiverAttrs.get('physicality', 78),
                               technique, rng)
    sep = manSeparation(route, cp,
                        receiverAttrs.get('quickness', 78),
                        defenderRating,
                        technique=technique,
                        jamRoundsLost=lost,
                        cushionPenalty=penalty,
                        readsTheBreak=rng.random() < 0.35)
    # ⚠️ AT THE THROW, so no ball-flight closing here — that belongs to whoever carries the
    # number forward to the catch, which is `separationFromEngineOpenness(…, airYards)`.
    # Applying it twice is the bug this file already records once.
    return toEngineOpenness(opennessFrom(sep * SEPARATION_SCALE))
