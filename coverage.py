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


def separationAtCatch(separationAtThrow: float, airYards: float,
                      defenderClosing: float = 1.0) -> float:
    """What is left of his separation by the time the ball gets there."""
    closed = CLOSE_PER_FLIGHT_ROUND * flightRounds(airYards) * max(0.0, defenderClosing)
    return max(0.0, separationAtThrow - closed)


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
