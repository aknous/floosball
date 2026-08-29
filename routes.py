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


# ⚠️ WAITING HAS TO BE WORTH SOMETHING, AND OPENNESS ALONE CANNOT SAY SO. The engine
# samples openness as `50 + skillDifferential/2` for EVERY route regardless of depth, so a
# deep receiver's peak openness equals a short receiver's peak openness — and a decision
# that compares openness across checkpoints therefore finds nothing better ever coming.
# Measured live: the walk decided at checkpoint 1.36 on average, threw short nearly every
# time, and the passing game collapsed into dump-offs.
#
# What makes a deep route worth waiting for is not that the receiver gets MORE open. It is
# that the completion is worth four times the yards. Air yards from `PASS_DEPTH_MEANS`.
TIER_YARDS = {'short': 3.35, 'medium': 8.25, 'long': 17.0, 'deep': 27.0, 'hailMary': 40.0}
DEFAULT_TIER_YARDS = 8.25


def tierYards(tier: str) -> float:
    return TIER_YARDS.get(tier, DEFAULT_TIER_YARDS)


def expectedValueAt(baseOpenness: float, tier: str, checkpoint: int) -> float:
    """Openness x what the completion is worth — the number a DEFER decision compares.

    ⚠️ Deliberately NOT what `bestAt` uses. Who you throw to is a question about who is
    open; whether you WAIT is a question about what is coming, and those are different.
    Ranking the live read by value would have a quarterback passing up an open checkdown to
    stare at a covered deep man, which is the opposite of the intended behaviour.
    """
    return opennessAt(baseOpenness, tier, checkpoint) * tierYards(tier)


# ⚠️ A ROUTE TAKES TIME, AND UNTIL NOW IT DID NOT (owner, 2026-08-29: "routes also take
# time and shouldn't be decided at stage 1"). `calculateReceiverOpenness` rolls ONCE at the
# snap, and `developmentFactor` then applied a fixed multiplier to that one number — so a
# receiver either won or lost his matchup before the ball was snapped, and the checkpoints
# merely REVEALED a figure already decided. Nothing happened between them.
#
# That is also exactly why `stutter_step`, `double_move` and `anticipation` had nowhere to
# attach: a skill that beats coverage at the break needs a break to exist, and a save needs
# a beat that can be LOST. Neither did.
#
# So each checkpoint is now its own beat in the matchup, drawn around the developing mean.
# ⚠️ THE MEAN IS UNCHANGED, which is what protects everything calibrated against it — the
# throw bar, the throwaway rate, the interception rate and the deep share were all tuned to
# `base x developmentFactor`, and a symmetric draw leaves that where it was while giving
# the play something to actually resolve.
ROUTE_BEAT_SD = 9.0            # how much a single beat can go for or against him
# ⚠️ A LOST BEAT HAS TO BE A REAL ONE. At 5.0 (with sd 9) roughly a third of every beat in
# the game qualified, and since a receiver got an attempt at EVERY checkpoint the stutter
# step alone fired 7.84 times a game — one play in six, which is the wallpaper Part II
# exists to avoid.
ROUTE_BEAT_LOSS = 11.0         # falling this far under the mean is a beat he LOST
TRAJECTORY_KEY = '_traj'


def resolveDevelopment(targets, lastCheckpoint: int, rng, saveFn=None) -> None:
    """Resolve every receiver's openness AT EACH CHECKPOINT, once, onto the target dict.

    ⚠️ RESOLVED ONCE AND CACHED, NEVER DRAWN PER READ. The walk reads a checkpoint many
    times over — the throw test, the defer comparison, the value ranking, the outcome — and
    a fresh draw each time would have them disagreeing about the same instant, which is not
    variance, it is incoherence.

    `saveFn(target, checkpoint, deficit) -> bool` is how a receiver's own skill reaches a
    beat he lost. Passed in rather than imported so this module stays pure.
    """
    for t in targets:
        base = t.get('openness', 0) or 0
        tier = t.get('route') or 'medium'
        traj = []
        spent = False
        for cp in range(1, max(1, int(lastCheckpoint)) + 1):
            mean = opennessAt(base, tier, cp)
            drawn = mean + rng.gauss(0.0, ROUTE_BEAT_SD)
            # ⚠️ ONE ATTEMPT PER ROUTE, NOT ONE PER BEAT. A receiver does not stutter-step
            # at every checkpoint of the same route; giving him an attempt at each turned a
            # rare act into one fired several times a play, and the marker with it.
            if saveFn is not None and not spent and drawn < mean - ROUTE_BEAT_LOSS:
                spent = True
                if saveFn(t, cp, mean - drawn):
                    drawn = mean
            traj.append(max(0.0, min(100.0, drawn)))
        t[TRAJECTORY_KEY] = traj


def opennessOf(target: dict, checkpoint: int) -> float:
    """What this receiver's openness ACTUALLY is at this checkpoint.

    Falls back to the deterministic mean when no trajectory was resolved — which keeps
    every direct caller of `opennessAt` (and the whole test suite) working unchanged.
    """
    traj = target.get(TRAJECTORY_KEY)
    if traj and 1 <= checkpoint <= len(traj):
        return traj[checkpoint - 1]
    return opennessAt(target.get('openness', 0) or 0,
                      target.get('route') or 'medium', checkpoint)


def expectedValueOf(target: dict, checkpoint: int) -> float:
    return opennessOf(target, checkpoint) * tierYards(target.get('route') or 'medium')


def bestThrowableAt(targets: List[dict], checkpoint: int, bar: float) -> Optional[dict]:
    """The receiver a quarterback actually throws to: open ENOUGH, then most VALUABLE.

    ⚠️ `bestAt` ranks on openness alone, and using it as the throw read gives the ball to
    the shortest developed route almost every time — a short at 55 beats a long at 52 while
    being worth a fifth as much. Measured against the pre-layer engine that halved the long
    and deep share of the passing game (long 9.0% -> 6.4%, short 48.1% -> 57.6%).

    ⚠️ THE BAR STILL COMES FIRST, and that is what keeps this from becoming "stare down the
    deep man". Value only breaks the tie among receivers who are genuinely open; a covered
    deep route is not throwable however much it would be worth. Below the bar there is no
    throwable receiver at all, so the caller's FORCE path falls back to plain openness —
    when you are throwing into coverage you want the best chance, not the biggest prize.
    """
    live = [t for t in targets if opennessOf(t, checkpoint) >= bar]
    if not live:
        return None
    return max(live, key=lambda t: expectedValueOf(t, checkpoint))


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
    return max(targets, key=lambda t: opennessOf(t, checkpoint))
