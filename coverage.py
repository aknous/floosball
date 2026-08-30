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
    cushion = (PRESS_CUSHION if technique == PRESS else OFF_CUSHION) + cushionPenalty
    live = max(0, checkpoint - jamRoundsLost)
    if live <= 0:
        return max(0.0, cushion - 0.5)                    # still fighting hands at the line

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
    """
    d = _field.distance(receiverPos, zoneCenter)
    if d <= zoneRadius:
        return max(0.0, d * 0.35)                         # he is right there
    return min(6.0, (d - zoneRadius) * 0.9)               # the soft spot between zones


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
THROW_AT_PIVOT = 0.66          # on-target rate for a neutral quarterback, clean
THROW_SWING = 0.009
THROW_FORCED_PENALTY = 0.26    # letting it go with a rusher on him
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


def onTargetChance(accuracy, airYards, forced, duressSkill=None):
    """⚠️ THE DURESS PENALTY SCALES WITH SKILL. A composed, accurate passer loses far less
    off a forced throw than a poor one, so pressure punishes the weak rather than taxing
    everybody equally."""
    p = THROW_AT_PIVOT + (accuracy - THROW_PIVOT) * THROW_SWING
    p -= airYards * THROW_DEPTH_PENALTY
    if forced:
        skill = accuracy if duressSkill is None else duressSkill
        p -= THROW_FORCED_PENALTY * (2.0 - max(0.4, min(1.6, skill / THROW_PIVOT)))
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
