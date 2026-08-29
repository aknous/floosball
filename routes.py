"""The coverage clock: routes DEVELOP, and depth decides when they arrive.

⚠️ WHY THIS EXISTS. `calculateReceiverOpenness` is called ONCE per receiver, samples a
Gaussian and returns a number. Routes never develop and coverage never tightens — a
receiver is as open on the imaginary first second as on the fourth. So between that and a
single sack roll, nothing in a dropback has a time dimension at all.

⚠️ AND WITHOUT THIS THE POCKET SEQUENCE IS ONLY A COUNTDOWN. If openness never changes,
waiting can never pay, so the correct play is always to bail at the first checkpoint and
every quarterback is the same cautious quarterback. Development is what makes holding a
DECISION rather than a mistake:

    hold on and the deep route arrives — but the pocket degrades while you wait.

⚠️ IN STRUCTURE, TIME FAVOURS THE DEFENCE. A route has a designed break; hit it and the
receiver is at his most open, miss it and the defender recovers. That is the opposite of
what happens once the play breaks down (see the broken-play phase, where defenders are
covering with their backs to the ball and time starts favouring the offence). The two
clocks run in opposite directions and that inversion is the whole reason escaping is
worth something.

⚠️ PURE, like `pocket.py`. No game object, no side effects — so the curve can be read off
directly at every (tier, checkpoint) instead of inferred from played games.
"""
from typing import Dict, List, Optional

# When each route tier is at its most open, expressed as a checkpoint index (1-based).
# ⚠️ These mirror the dropback depths that carry them — a quick game runs short routes and
# gets one checkpoint; a seven-step drop runs deep routes and gets four. That alignment is
# the mechanism, not a coincidence: a concept buys exactly enough time for its own routes.
PEAK_CHECKPOINT: Dict[str, int] = {
    'short': 1,
    'medium': 2,
    'long': 3,
    'deep': 4,
    'hailMary': 4,
}
DEFAULT_PEAK = 2

# How much of its openness a route is missing per checkpoint it is EARLY.
#
# ⚠️ MEASURED IN ABSOLUTE CHECKPOINTS, NOT AS PROGRESS TOWARD ITS OWN PEAK. The first
# draft interpolated from a floor to 1.0 across each route's own span, which made medium,
# long and deep ALL equally unavailable at checkpoint 1 (0.35 apiece) — the one place they
# should differ most. Depth has to decide how far away a route is, or a seven-step concept
# and a five-step one look identical on the first read.
PRE_PEAK_STEP = 0.22

# ⚠️ NOT ZERO: a deep receiver is not uncoverable early, he is merely not there yet, so a
# QB who throws it anyway is making a bad decision rather than an impossible one.
PRE_PEAK_FLOOR = 0.25

# Per-checkpoint recovery once the break has been made and missed. ⚠️ GENTLER THAN THE
# RISE on purpose: a route springs open at its break and the defender closes gradually, so
# being a beat late is survivable and being early is not.
POST_PEAK_DECAY = 0.85


def peakFor(tier: str) -> int:
    """The checkpoint at which this route tier is at its best."""
    return PEAK_CHECKPOINT.get(tier, DEFAULT_PEAK)


def developmentFactor(tier: str, checkpoint: int) -> float:
    """Multiplier on a route's base openness at `checkpoint` (1-based).

    Rises from `PRE_PEAK_FLOOR` to 1.0 at the route's peak, then decays.
    """
    peak = peakFor(tier)
    cp = max(1, int(checkpoint))
    if cp == peak:
        return 1.0
    if cp < peak:
        # One step of absence per checkpoint the route is early, floored — so a deep route
        # on the first read is further away than a medium one on the same read.
        return max(PRE_PEAK_FLOOR, 1.0 - (peak - cp) * PRE_PEAK_STEP)
    return POST_PEAK_DECAY ** (cp - peak)


def opennessAt(baseOpenness: float, tier: str, checkpoint: int) -> float:
    """This receiver's openness at a given checkpoint, clamped to the 0-100 scale.

    `baseOpenness` is the existing per-play sample — the receiver's ceiling on this
    snap, from route running against coverage. Development says WHEN he reaches it.
    """
    return max(0.0, min(100.0, float(baseOpenness) * developmentFactor(tier, checkpoint)))


def bestAt(targets: List[dict], checkpoint: int) -> Optional[dict]:
    """The most open target at this checkpoint, by developed openness.

    `targets` are dicts carrying at least `openness` and `route`, which is the shape
    `selectPassTarget` already builds. Returns None for an empty list.

    ⚠️ THE ORDER CHANGES BETWEEN CHECKPOINTS, and that is the point — the short route
    leads early and the deep one leads late. A single sample can only ever produce one
    ordering, which is why the QB currently has no reason to wait for anything.
    """
    if not targets:
        return None
    return max(targets, key=lambda t: opennessAt(
        t.get('openness', 0) or 0, getattr(t.get('route'), 'name', t.get('route')), checkpoint))
