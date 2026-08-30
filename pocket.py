"""The pocket as a SEQUENCE, not a single roll.

⚠️ WHY THIS EXISTS. `calculateSackProbability` fires once, before the throw resolves, and
`dropbackDepth` — the one parameter that knows a seven-step drop takes longer than a
three-step — is spent on a flat `rushDifferential += (dropbackDepth - 1) * 2`. So a deep
drop is riskier by a MODIFIER, and nothing in a dropback has a time dimension at all. There
is no duration for "held the ball too long" to be long relative to, and no moment at which
a quarterback could have decided anything.

This is the substitution `_resolveRunGates` already made on the ground. That replaced "a
flat pass/fail cascade in which a broken tackle was a post-hoc yardage bonus" with three
staged contests carrying state between them, for exactly this reason: a single roll cannot
express a sequence. The passing game never got it.

**Depth buys CHECKPOINTS, not a modifier.** A deep drop is dangerous because the
quarterback is in the pocket for more moments, each of which can go wrong — and it is
rewarding for the same reason, because a deep route needs those moments to arrive. The
risk and reward of the deep ball become emergent rather than two hand-set constants.

⚠️ DELIBERATELY NOT A REAL-TIME MODEL. `docs/FIELD_GRAPHIC_PLAN.md` costed a spatial
simulation and deferred it. Three or four discrete phases are enough to make "too long"
mean something without any geometry.

⚠️ PURE, AND THAT IS THE POINT. No game object, no RNG of its own beyond an injected one,
no side effects — so the sequence can be measured directly at every protection/rush
matchup instead of inferred from played games. `calculateSackProbability` was retuned once
by chasing a mean while the tail was the fault; this one can be swept.
"""
from enum import IntEnum
from typing import List, Optional
import random as _random


class Pocket(IntEnum):
    """How much room the quarterback has, worst-monotonic.

    ⚠️ ORDERED AND ONE-WAY. A pocket never improves — protection that has been beaten
    stays beaten — so the sequence is monotonic and `COLLAPSING` is terminal. That is what
    makes "he was still holding it at phase 3" a fact rather than a coincidence.
    """
    CLEAN = 0
    PRESSURED = 1
    COLLAPSING = 2


# Checkpoints per dropback depth. The playbook's `dropback` values are 0 / 2 / 4 / 6
# across 5 / 7 / 7 / 5 of the 24 pass plays.
#
# ⚠️ ONE CHECKPOINT IS NOT A DEGENERATE CASE — it is the quick game, correctly. The ball is
# out; there is barely a decision, and that is why a three-step drop is structurally safe
# rather than safe because a constant says so.
CHECKPOINTS_BY_DEPTH = {0: 1, 2: 2, 4: 3, 6: 4}
DEFAULT_CHECKPOINTS = 2

# Per-checkpoint chance the pocket gives ground, as a logistic in the rush differential.
# ⚠️ CENTRE AND SLOPE ARE THE TUNING SURFACE and are deliberately separate: the sack model
# was once retuned by moving a cap, which forced the base rate up to hold the mean and
# flattened the curve into "pass rush quality is irrelevant". Keep the two apart.
# ⚠️ PIVOTED ON THE MEASURED TYPICAL MATCHUP, NOT ON ZERO. Protection systematically
# outweighs the rush — `qbProtection = qbMobility + blockingModifier * 4` — so a
# differential of 0 is not a normal play, it is a bad one. Measured over 940 real
# dropbacks: min -54, p25 -28, **median -17**, p75 -9, max +43. Centring on 0 put every
# ordinary matchup at the clamp floor and made the whole curve dead.
#
# This is the same trap CLAUDE.md records for `SACK_BASE_RATE`: "a CURVE parameter, not
# the realized rate ... the typical rushDifferential is negative and the logistic lands
# well below it." Pivoting makes DEGRADE_BASE mean what it says — the chance at a
# TYPICAL matchup — which is the number worth tuning.
DEGRADE_PIVOT = -17.0      # measured median rush differential
# ⚠️ RE-DERIVED AFTER THE ROUTE TREE. This sets how often a pocket reaches COLLAPSING, and
# COLLAPSING is where the sack comes from — so it is the one number deciding whether this
# layer sacks more or fewer quarterbacks than the engine it replaces.
#
# It had to move because real routes changed WHEN the ball comes out: every short route and
# two medium ones break at the first checkpoint now, so the quarterback throws earlier,
# pockets collapse less often and sacks fell to 2.67% against the engine's 3.97%. The
# constant tracks the decision timing; it is not a feel dial.
#
#   0.20 -> 3.93%    0.23 -> 4.43%    0.26 -> 5.12%   (engine arm: 3.97-4.08%)
#
# ⚠️ RE-DERIVED AGAIN once the drop was made to cover each concept's latest-breaking route.
# Deeper drops mean MORE checkpoints, and more checkpoints mean more chances to degrade, so
# the identical 0.20 that produced 3.93% then produced 5.06% after. The constant is a
# per-checkpoint rate and the number of checkpoints is not fixed — anything changing the
# drop distribution has to re-derive it.
#   0.13 -> 2.70%    0.16 -> 3.62%    0.19 -> 4.19%   (engine arm: 4.01-4.31%)
#
# ⚠️ And once more for the progression, which holds the ball longer:
#   0.16 -> 3.24%    0.19 -> 4.50%   (engine arm: 3.96-4.21%)
DEGRADE_BASE = 0.17        # per-checkpoint degrade chance at a typical matchup
# ⚠️ The differential spans ~100 points, so a steep slope saturates the clamps and pass
# rush quality stops mattering — the exact failure the sack curve had when its cap was
# dropped. 0.008 gives roughly ±0.3 across the real range without pinning.
# ⚠️ 0.008 WAS STILL TOO STEEP AT THE LOW END and the regression caught it: the best
# protection in the league (-54, 37 points below the pivot) computed to a NEGATIVE chance
# and clamped, so every elite line was on the floor together and protection quality
# stopped separating them — the same saturation failure at the other end of the curve.
# 0.004 keeps the whole observed range off both clamps: -54 lands at 0.042 and +43 at
# 0.43, with the interquartile band spanning 0.15 to 0.22.
DEGRADE_SLOPE = 0.004      # per point of rush differential away from the pivot
DEGRADE_MIN = 0.02
DEGRADE_MAX = 0.85


def checkpointsFor(dropbackDepth: int) -> int:
    """How many decision moments this play's depth buys."""
    return CHECKPOINTS_BY_DEPTH.get(dropbackDepth, DEFAULT_CHECKPOINTS)


def rushDifferential(defensePassRush: float, qbMobility: float,
                     blockingModifier: float) -> float:
    """Rush against protection — the same expression `calculateSackProbability` uses.

    ⚠️ KEPT IDENTICAL ON PURPOSE so the two models are comparable during the changeover
    and a difference in outcome can only come from the SEQUENCE, never from a different
    reading of the matchup.

    ⚠️ `blockingModifier` is the pocket's own attribute and it has been read ONCE in the
    entire engine. Here it sets how fast the pocket gives ground, which is the job it
    should always have had — the pressure signal the QB decision has never been able to
    see is the same hole as the unused attribute.
    """
    return float(defensePassRush) - (float(qbMobility) + float(blockingModifier) * 4.0)


def degradeChance(differential: float) -> float:
    """Per-checkpoint probability the pocket gives ground, clamped."""
    raw = DEGRADE_BASE + DEGRADE_SLOPE * (float(differential) - DEGRADE_PIVOT)
    return max(DEGRADE_MIN, min(DEGRADE_MAX, raw))


def pocketSequence(dropbackDepth: int, defensePassRush: float, qbMobility: float,
                   blockingModifier: float, freeRushers: int = 0, *,
                   rng=None) -> List[Pocket]:
    """The pocket's state AT each checkpoint, oldest first.

    Returns one `Pocket` per checkpoint. The first is the state the quarterback faces on
    his first read, not the state before the snap — a badly beaten line can be leaking
    already.

    ⚠️ MONOTONIC: the walk only ever moves toward `COLLAPSING`, and stops there. A pocket
    that has been broken is not repaired by the next checkpoint arriving.

    ⚠️ `freeRushers` IS THE BLITZ, AND IT IS A COUNT RATHER THAN A RATING. Erosion and
    being outnumbered are different events: a strong rush wears protection down over
    checkpoints, but an UNBLOCKED rusher is not a worse matchup, he is an immediate one.
    Without this the model could not collapse a pocket before the second checkpoint at all
    — one degrade step per checkpoint means `COLLAPSING` needs two of them — so a
    quarterback always got one clean read no matter who was coming free. That is the
    opposite of what an overload blitz does.
    #
    `BlitzPackage` already supplies the numerator (BASE sends none, LB and SAFETY one,
    ALL_OUT two) and the play's protection the denominator — CLAUDE.md records that **14 of
    the 24 pass plays leave only ONE back or TE in to block**, so being outnumbered is
    common rather than exotic. The count is passed IN so this module stays pure and holds
    no opinion about how the offence chose to protect.

    ⚠️ Each free rusher forces one guaranteed step on the FIRST checkpoint, on top of the
    normal roll. So one unblocked man means pressure right now, and two mean the pocket is
    gone before the quarterback has read anybody — which is the sack that arrives "way
    sooner" rather than the one he held the ball into. `heldTooLong` already refuses to
    blame him for it.
    """
    # ⚠️ `rng` IS KEYWORD-ONLY DELIBERATELY. Adding `freeRushers` ahead of it silently
    # turned every positional `pocketSequence(d, rush, mob, blk, r)` into "four free
    # rushers, no rng" — a Random object accepted as an int count. Six callers broke at
    # once and the failure was a TypeError deep inside the walk rather than at the call.
    # Forcing the keyword makes that mistake impossible to make again.
    r = rng or _random
    n = checkpointsFor(dropbackDepth)
    diff = rushDifferential(defensePassRush, qbMobility, blockingModifier)
    p = degradeChance(diff)
    out: List[Pocket] = []
    state = Pocket.CLEAN
    for step in range(n):
        if step == 0 and freeRushers > 0:
            for _ in range(int(freeRushers)):
                if state is Pocket.COLLAPSING:
                    break
                state = Pocket(int(state) + 1)
        if state is not Pocket.COLLAPSING and r.random() < p:
            state = Pocket(int(state) + 1)
        out.append(state)
    return out


def heldTooLong(sequence: List[Pocket], threwAtCheckpoint: Optional[int]) -> bool:
    """Did the quarterback still have the ball once the pocket was gone?

    ⚠️ THIS IS THE FACT THE WHOLE MODULE EXISTS TO MAKE STATABLE. Before a sequence there
    was no such thing as "too long", because there was no length. `threwAtCheckpoint` is
    the index he got rid of it at, or None if he never did.
    """
    if not sequence:
        return False
    if Pocket.COLLAPSING not in sequence:
        return False
    firstCollapse = sequence.index(Pocket.COLLAPSING)
    # ⚠️ AN INSTANT COLLAPSE IS NOT HIS FAULT. If the pocket was gone on the first
    # checkpoint he never had a moment to act in, and calling that "too long" blames a
    # quarterback for his line. He must have had at least one earlier chance.
    if firstCollapse == 0:
        return False
    if threwAtCheckpoint is None:
        return True
    # ⚠️ AND THE FIRST DRAFT WAS STRICTER THAN THE PHRASE. It required him to still be
    # holding a checkpoint AFTER the collapse — but the walk resolves a collapsed pocket
    # immediately, so that could never happen and the flag was dead (measured: False in
    # every one of 500 collapsed-pocket dropbacks). Still having the ball WHEN it went is
    # the thing the phrase means.
    return threwAtCheckpoint >= firstCollapse
