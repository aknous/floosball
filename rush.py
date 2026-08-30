"""The pass rush as turns: rushers against blockers, and a sack is a rusher arriving.

⚠️ THIS MODULE IS THE DESIGN'S MOST FALSIFIABLE CLAIM. The sack is currently decided by
`calculateSackProbability` — a logistic over a raw attribute differential — and then
overridden in `passPlay` by "was the pocket ever COLLAPSING". Measured, the decision walk
says SACK on 0.05% of dropbacks while `_resolveSack` runs on 4.85%, so the whole duress
model is dead code for that outcome. Making the walk authoritative was tried and reverted:
it needs the menu, the collapse curve and the throw bar re-derived together.

Under initiative there is nothing to conjure. A rusher who beats his man advances; a sack is
what happens when one reaches the quarterback before the ball is out. **If this cannot
produce a realistic sack rate, the design is wrong, and that is worth finding out here
rather than after the engine has been rewritten around it.**
"""
from typing import List, Optional
import math
import random as _random

import field as _field

# ⚠️ A RUSHER DOES NOT RUN STRAIGHT AT THE QUARTERBACK, and modelling it that way makes every
# won rep an instant sack: a defensive end is six yards from a seven-step drop and covers
# that in a single round. He beats his man to one SIDE and has to come back, so the path he
# actually runs is far longer than the distance. This is the friction that makes a beaten
# blocker a pressure rather than an automatic sack.
# ⚠️ THE ARC IS A FIXED DETOUR, NOT A MULTIPLE OF THE DISTANCE — and getting that wrong
# inverted the model a second time. A rusher loops AROUND his blocker, and that loop is
# roughly the same length whether the quarterback is three yards back or seven; multiplying
# the whole distance instead made a deep drop's path grow faster than the extra rounds it
# bought, so a three-step drop came out at 28% and a seven-step at 1.62%. A quick game is
# not more dangerous than a seven-step drop.
#
# Fixed detour, added rather than multiplied: the depth then costs the rusher one extra
# round of running while buying him three extra rounds of time, which is the right sign.
# ⚠️ 11.0 UNTIL THE MODULES WERE COMPOSED. That value was fitted with ONE rusher standing
# in for the whole rush and with an arrival counted as a sack; against four rushers and a
# real disruption band it is far too short. Re-derived over 6,000 composed dropbacks, this
# is the length at which sacks, pressure AND pressure->sack all land at once.
# ⚠️ RE-DERIVED ON REAL ROSTERS. 14.0 was fitted against synthetic attributes drawn as
# independent gaussians spanning 55-99; the real league, after league compression, puts
# mean rusher quality in a band of 73.1 to 86.3 -- roughly THREE TIMES narrower. Tuning
# against a spread that does not exist is the exact failure `CLAUDE.md` records for the
# sack curve, where a synthetic harness "reproduced neither the real mean nor the real tail
# and ranked candidates differently".
RUSH_ARC_YARDS = 12.5

# How far behind the line the quarterback sets up, on top of his drop. He does not stop the
# instant he stops backpedalling.
QB_SETUP_DEPTH = 1.5

# The rep itself. ⚠️ Centred so an even matchup is a coin flip and the SPREAD does the work —
# the same shape as the run game's contact contest, deliberately, rather than a second
# curve to tune.
# ⚠️ CENTRED ON THE MEASURED MATCHUP, NOT ON ZERO — the same mistake `pocket.py` records
# making and the same fix. Protection systematically outweighs the rush in this sim
# (`rushDifferential` = rush - (mobility + blockingModifier*4), median about -17, which is
# exactly `pocket.DEGRADE_PIVOT`), so a curve centred on an even matchup puts almost every
# real rep past the clamp and against the floor. Measured that way, REP_BASE could be moved
# from 0.14 to 0.26 and the sack rate did not move at all — the model was running entirely
# on unblocked blitzers.
REP_PIVOT = -17.0          # the median rush-minus-protection in this league
REP_AT_PIVOT = 0.15        # ...where a lineman wins roughly six reps in seven
REP_SWING = 0.010          # per point away from the pivot
REP_MIN, REP_MAX = 0.02, 0.90

# ⚠️ SHEDDING A BLOCK IS ITSELF FORWARD PROGRESS — he does not stop to celebrate. A first
# version had an engaged rusher spend his whole round on the rep and move only on the NEXT
# one, and it broke the model twice over: at a three-step drop the ball was gone before a
# blocked rusher could ever arrive, so EVERY sack came from an unblocked blitzer (measured
# 7.97% at depth 0 against a blitz-arrival rate of 8.1%), and because the rep was the only
# place the rush RATING entered, an elite rush sacked LESS than a poor one (3.58% vs 3.92%).
# He wins the rep and comes off the block in the same motion, at a fraction of full stride.
# ⚠️ THE THIRD BAND, AND THE REASON CONVERSION WOULD NOT TUNE DOWN. "Pressure" and "a rusher
# in the quarterback's lap" were the SAME event, so every pressure demanded an escape and
# conversion floored at 1 - escape^arrivals (~34% against a real ~20%) whatever the escape
# chance was. Most real pressure never reaches him: it hurries the throw and is gone. A
# rusher inside this many yards is DISRUPTING; only distance <= 0 is an arrival he must
# actually beat.
DISRUPTION_YARDS = 3.0
SHED_MOVE_FRACTION = 0.55

# ⚠️ A BEATEN BLOCKER IS NOT DONE. He recovers, shoves the rusher past the arc, gets a hand
# on him — which is why beating your man is a pressure far more often than a sack. Without
# this the model has no way to be pressured-but-not-sacked, which is most of football.
RECOVERY_BASE = 0.75
RECOVERY_SWING = 0.012


# ⚠️ THE DROP IS DERIVED FROM BACKPEDAL SPEED, NOT HAND-SET. It was a flat 0.5 rounds per
# yard, which put a seven-step drop at 4 rounds — 3.0 seconds just to reach the top of the
# drop, against a real ~2.0s — and that timing error is most of why the composed play sacked
# at 52% on deep concepts. The spatial model already knows how far a man moves in a round,
# so the drop has no business being a separate constant: a quarterback backpedals at roughly
# BACKPEDAL_FRACTION of a sprint, and the rest is arithmetic. This is the plan's whole thesis
# applied to itself — a hand-tuned number standing in for geometry that was already there.
BACKPEDAL_FRACTION = 0.60      # a 7-step (6 yards) drop costs ~3 rounds


def dropRounds(dropbackDepth: float, speed: float = 80.0) -> int:
    """Rounds spent getting to the top of the drop, before the first read.

    ⚠️ Zero at zero depth — a quick snap has no drop to make — which is a pinned contract.
    """
    perRound = _field.yardsPerRound(speed) * BACKPEDAL_FRACTION
    return int(math.ceil(max(0.0, float(dropbackDepth)) / perRound))


def repChance(rushRating: float, protectionRating: float) -> float:
    diff = float(rushRating) - float(protectionRating)
    c = REP_AT_PIVOT + REP_SWING * (diff - REP_PIVOT)
    return max(REP_MIN, min(REP_MAX, c))


def recoveryChance(protectionRating: float, rushRating: float) -> float:
    c = RECOVERY_BASE + RECOVERY_SWING * (float(protectionRating) - float(rushRating))
    return max(0.02, min(0.85, c))


class Rusher:
    """One defender coming after the quarterback."""

    def __init__(self, name, rating, speed, blocker=None):
        self.name = name
        self.rating = float(rating)
        self.speed = float(speed)
        self.blocker = blocker          # a protection rating, or None if unblocked
        self.engaged = blocker is not None
        self.distance = None            # yards of path still to run; set at the snap

    def start(self, dropbackDepth):
        # ⚠️ THE PATH IS A HYPOTENUSE, NOT A SUM. The arc is LATERAL — a rusher loops
        # around his blocker and comes back inside — so depth and arc are perpendicular
        # legs, and the path grows SUBLINEARLY with depth: 11.1 yards at a quick snap
        # against 13.3 at a seven-step drop, not 12.5 against 18.5. Adding them made a
        # deeper drop cost the rusher a full extra yard of travel per yard of depth, which
        # almost exactly cancelled the extra round the drop buys him — so a seven-step drop
        # measured SAFER than the quick game (2.53% against 4.03%) and the depth inversion
        # this file was written to fix came straight back, wearing a different cause.
        self.distance = math.hypot(dropbackDepth + QB_SETUP_DEPTH, RUSH_ARC_YARDS)


def resolveRound(rushers: List[Rusher], rng) -> Optional[Rusher]:
    """One round of rush versus protection. Returns the rusher who got home, or None.

    ⚠️ MOVEMENT IS FREE AND THE ACTION IS THE REP, which is the turn economy applied: a
    rusher who is not engaged simply moves — nobody may decline to close — and a rusher who
    IS engaged spends his action trying to get off the block.
    """
    for r in rushers:
        if r.engaged:
            if rng.random() < repChance(r.rating, r.blocker):
                r.engaged = False                       # off the block...
                r.distance -= _field.yardsPerRound(r.speed) * SHED_MOVE_FRACTION
                if r.distance <= 0:
                    return r                            # ...and through, in one motion
            continue
        # free: he moves. ⚠️ Movement first, so a rusher who beats his man on the round he
        # arrives still has to cover ground — winning the rep is not arriving.
        r.distance -= _field.yardsPerRound(r.speed)
        if r.distance <= 0:
            return r
        if r.blocker is not None and rng.random() < recoveryChance(r.blocker, r.rating):
            r.engaged = True                            # the blocker recovers
    return None


def simulate(rushers: List[Rusher], dropbackDepth: float, throwOnRound: int, rng) -> dict:
    """Run the rush until the ball is out. `throwOnRound` is when the quarterback decides.

    ⚠️ THE SACK RATE IS NOT SET HERE. It is whatever the reps produce against however long
    the quarterback holds it — which is the entire point, and why the number this returns is
    a test of the design rather than a tuning surface.
    """
    for r in rushers:
        r.start(dropbackDepth)
    pressured = False
    # ⚠️ THE DROP ITSELF COSTS ROUNDS, and leaving it out inverted the whole model — a
    # three-step drop came out MORE dangerous than a seven-step one (7.97% against 0.70%).
    # A quarterback on a seven-step drop cannot throw at 0.75 seconds; he is still
    # backpedalling. His first read happens at the TOP of the drop, so the decision
    # checkpoint sits on top of the rounds the drop consumed. That is also the honest
    # reason a deep drop is dangerous: not a `(depth - 1) * 2` term bolted onto a rush
    # differential, but simply that he is back there longer.
    ballOut = dropRounds(dropbackDepth) + max(1, int(throwOnRound))
    for rnd in range(1, ballOut + 1):
        got = resolveRound(rushers, rng)
        if any(not r.engaged for r in rushers):
            pressured = True
        if got is not None:
            return {'sack': True, 'round': rnd, 'by': got.name, 'pressured': True}
    return {'sack': False, 'round': None, 'by': None, 'pressured': pressured}


# ── ⚠️ WHAT THIS CALIBRATES TO, AND THE CHOICE IT LEAVES OPEN ────────────────
# Driven by the sim's OWN harvested inputs — real pass-rush ratings, real
# `blockingModifier`, real dropback depths, and the round the decision walk actually throws
# on — over 2,456 dropbacks:
#
#                     RUSH_ARC 11 (here)   RUSH_ARC 9      the sim today   real football
#   sacks                   4.76%             6.47%            4.36%           ~7%
#   pressure               39.3%             39.0%          NO CONCEPT        ~35%
#   pressure -> sack         12%               17%               n/a           ~20%
#   by rush quality      3.6/4.3/6.8       4.6/5.4/10.4          flat
#
# ⚠️ LANDED ON THE SIM'S OWN RATE ON PURPOSE. The point of this step is to prove the
# MECHANISM, not to rebalance the league — at 11 yards the sack rate is unchanged and only
# its CAUSE is different, which makes it reviewable as a swap. Moving one physically
# meaningful constant to 9 produces real-football numbers instead; that is a balance
# decision and it is the owner's.
#
# ⚠️ EITHER WAY IT DISCRIMINATES BY PASS RUSH, WHICH THE THING IT REPLACES DOES NOT. And an
# earlier version of THIS module had elite rushes sacking LESS than poor ones, because the
# rep contest was contributing nothing — so the ordering is a real result and not a given.
#
# ⚠️ IT ALSO PRODUCES A PRESSURE RATE, which the current engine has no concept of at all.
# That is not a bonus: it is the number that makes a sack rate meaningful, since sacks are
# supposed to be the minority of pressures rather than a category of their own.
#
# ⚠️ NOTHING CONSUMES THIS YET. Deliberately isolated so the claim can be judged before the
# engine is rewritten around it.


def disrupting(rushers) -> bool:
    """Is anyone in the quarterback's lap? A hurry, not yet a sack to be escaped."""
    return any((not r.engaged) and r.distance is not None
               and r.distance <= DISRUPTION_YARDS for r in rushers)
