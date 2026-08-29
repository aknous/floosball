"""Schoolyard football: what happens after the structure is gone.

⚠️ BOTH CLOCKS INVERT, AND THAT IS THE WHOLE MECHANIC.

    In structure, time favours the DEFENCE. A route has a designed break; hit it and the
    receiver is at his most open, miss it and the defender recovers. That is what makes
    every checkpoint in `qb_decision` a countdown.

    Off-script, time favours the OFFENCE. Defenders are covering with their backs to the
    ball and no idea where it is going; the longer the play lives the more likely someone
    comes free.

Nothing in the sim expresses that today. `_resolveQbScramble` resolves the quarterback as
a RUNNER — "SPEED drives the yardage" — and the receivers are never consulted at all. A
scramble is a rush, full stop: there is no scramble drill, no second chance to throw, and
"escape and throw" does not exist.

⚠️ DIFFERENT ATTRIBUTES DECIDE IT, and none of them are the ones that mattered before the
play broke. Separation stops coming from `routeRunning` and starts coming from
`instinct` — does the receiver recognise it and break off — against the defender's
`discipline`, whether he stays with his man while the ball moves. A receiver who runs
beautiful routes but cannot read a scramble is a different player from one who can, and
the sim currently cannot tell them apart.

⚠️ IT IS BOUNDED BY THE PURSUIT, not by a timer. The rushers are still chasing, so this
gets a couple of checkpoints and the menu narrows to four: throw to a receiver, throw it
away, pull it down and run, or get sacked. Two checkpoints means exactly one decision to
extend, which is what keeps it from becoming an unbounded extension loop — there is
nowhere for it to run to.

⚠️ AND ITS CLOCK IS THE QUARTERBACK'S OWN LEGS. What paces the pursuit is his speed and
agility against the rush, so an athlete genuinely gets more schoolyard time than a pocket
passer. Escape is therefore worth more to an athlete without any special case being
written for it.
"""
from enum import Enum
from typing import Dict, List, Optional
import random as _random

MAX_CHECKPOINTS = 2

# How quickly coverage decays once nobody knows where the ball is going.
# ⚠️ SIZED SO THE FIRST LOOK CAN ACTUALLY SUCCEED. At a base of 34 nobody cleared the
# throw bar at checkpoint 1 — not even an instinct-90 receiver — so every broken play ran
# to the second checkpoint and "escaping buys you one look" was hollow. The band has to
# straddle the bar: a good reader is available immediately, a poor one is not available
# even on the second look.
SCRAMBLE_OPENNESS_BASE = 42.0
SCRAMBLE_RISE_PER_CHECKPOINT = 18.0
# Per-play variance. Even a poor reader occasionally finds space when nobody is watching
# the ball, and an elite one occasionally runs into the one defender who stayed home.
SCRAMBLE_OPENNESS_SD = 9.0
# The receiver's read against the defender's discipline. ⚠️ `instinct` is 9 reads in the
# whole engine and `discipline` is the anti-flair attribute already used to resist a
# runner's move — this is the same contest with the roles the other way round.
# ⚠️ THE SWING HAS TO BE WIDE ENOUGH FOR THE BAR TO SIT INSIDE IT. At 0.55 the whole
# instinct range spanned about 14 points, which is narrower than the gap between the
# first-look band and the throw bar — so no setting of the base could make a good reader
# open early AND a poor one covered late. Widening it is what separates the two.
INSTINCT_PIVOT = 78.0
INSTINCT_SWING = 0.9
DISCIPLINE_SWING = 0.7

# Chance the pursuit arrives at each checkpoint, before mobility.
PURSUIT_BASE = 0.38
PURSUIT_MOBILITY_PIVOT = 78.0
PURSUIT_MOBILITY_SLOPE = 0.012

# On the run, a throw is harder than from the pocket.
SCRAMBLE_THROW_BAR = 52.0


class BrokenPlay(Enum):
    THROW = 'throw'
    THROWAWAY = 'throwaway'
    SCRAMBLE = 'scramble'      # pulled it down and ran
    SACK = 'sack'


def pursuitChance(qbMobility: float, defenseRush: float) -> float:
    """Per-checkpoint chance the rush runs him down.

    ⚠️ MOBILITY IS THE CLOCK. A slow quarterback gets one look off-script and a fast one
    gets two, which is the whole reason escape is worth more to an athlete.
    """
    raw = (PURSUIT_BASE
           - PURSUIT_MOBILITY_SLOPE * (float(qbMobility) - PURSUIT_MOBILITY_PIVOT)
           + PURSUIT_MOBILITY_SLOPE * 0.5 * (float(defenseRush) - PURSUIT_MOBILITY_PIVOT))
    return max(0.05, min(0.9, raw))


def scrambleOpenness(receiverInstinct: float, defenderDiscipline: float,
                     checkpoint: int, *, rng=None) -> float:
    """How open a receiver gets once he is working for a scrambling quarterback.

    ⚠️ RISES with the checkpoint — the inversion. In structure this number would be
    falling away from the route's break.

    ⚠️ AND IT IS SAMPLED, NOT COMPUTED. The first draft was a pure function of instinct
    and discipline, so a given receiver-defender pairing resolved IDENTICALLY every time —
    a hand of good readers threw on 100% of broken plays and a hand of poor ones on 0%.
    Deterministic separation is the "same scene every time" failure the weather work had
    to fix; `calculateReceiverOpenness` already samples a Gaussian for exactly this reason
    and this is the off-script twin of it.
    """
    r = rng or _random
    edge = (INSTINCT_SWING * (float(receiverInstinct) - INSTINCT_PIVOT)
            - DISCIPLINE_SWING * (float(defenderDiscipline) - INSTINCT_PIVOT))
    rise = SCRAMBLE_RISE_PER_CHECKPOINT * (max(1, int(checkpoint)) - 1)
    jitter = r.gauss(0.0, SCRAMBLE_OPENNESS_SD)
    return max(0.0, min(100.0, SCRAMBLE_OPENNESS_BASE + edge + rise + jitter))


def resolve(receivers: List[dict], qbMobility: float, defenseRush: float,
            defenderDiscipline: float = 78.0, canThrowAway: bool = True,
            *, rng=None) -> Dict:
    """Walk the broken play. `receivers` carry at least `instinct`.

    Returns `{'decision', 'checkpoint', 'receiver', 'openness'}`.
    """
    r = rng or _random
    pursuit = pursuitChance(qbMobility, defenseRush)

    for cp in range(1, MAX_CHECKPOINTS + 1):
        # ⚠️ THE FIRST LOOK IS FREE, AND GETTING IT WRONG MADE ESCAPING WORTHLESS. The
        # first draft rolled the pursuit before checkpoint 1, so a pocket quarterback who
        # escaped was sacked 79% of the time anyway — the skill bought him nothing and
        # nobody would ever spend it. Escaping the pocket IS surviving to look once; the
        # pursuit decides whether he gets a SECOND look, which is the actual gamble.
        if cp > 1 and r.random() < pursuit:
            return _out(BrokenPlay.SACK, cp, None, 0.0)

        best, bestOpen = None, 0.0
        for rec in receivers:
            o = scrambleOpenness(rec.get('instinct', INSTINCT_PIVOT),
                                 defenderDiscipline, cp, rng=r)
            if o > bestOpen:
                best, bestOpen = rec, o

        if best is not None and bestOpen >= SCRAMBLE_THROW_BAR:
            return _out(BrokenPlay.THROW, cp, best, bestOpen)

        if cp < MAX_CHECKPOINTS:
            continue                     # one deferral, and only one — see MAX_CHECKPOINTS

        # Last look. Nothing open: take what the ground gives, or waste it.
        if canThrowAway and r.random() < 0.45:
            return _out(BrokenPlay.THROWAWAY, cp, None, bestOpen)
        return _out(BrokenPlay.SCRAMBLE, cp, None, bestOpen)

    return _out(BrokenPlay.SCRAMBLE, MAX_CHECKPOINTS, None, 0.0)


def _out(decision, checkpoint, receiver, openness) -> Dict:
    return {'decision': decision, 'checkpoint': checkpoint,
            'receiver': receiver, 'openness': round(float(openness), 1)}
