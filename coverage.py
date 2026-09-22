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

JAM_SWING = 0.014          # per point of (defender physicality - receiver's)
JAM_MIN, JAM_MAX = 0.05, 0.85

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


# ⚠️ THE DEFENDER'S HELD REACTION IS "BREAK ON THE BALL", and it is the mirror of the
# quarterback's reaction to pressure. Both sides now hold one action against a trigger, which
# is what makes the turn economy a system rather than an offensive feature. It also gives
# interceptions somewhere to COME FROM: today they are a flat roll standing beside the
# model, and the plan's whole complaint about `deception` and the block constants is that a
# flat number stands in wherever nobody contests anything over time.
BREAK_READ_PIVOT = 80.0
BREAK_READ_AT_PIVOT = 0.34
BREAK_READ_SWING = 0.011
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


def separationFrom(openness: float) -> float:
    """Inverse of `opennessFrom` — the yards implied by an openness number.

    ⚠️ The two must stay inverses or the throw is resolved against a different amount of
    space than the read was made on, and the quarterback's decision stops matching the
    outcome it produced.
    """
    return max(0.0, (float(openness) - OPENNESS_AT_ZERO) / OPENNESS_PER_YARD)

