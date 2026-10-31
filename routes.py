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
import os as _os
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
# ⚠️ A SKILL MOVE IS AN INVESTMENT IN THE BREAK, NOT A REPAIR OF THE BEAT IT HAPPENS ON
# (owner, 2026-08-29: "if a QB is expecting the receiver to be open on checkpoint 2, then
# checkpoint 1 is the time for the receiver to make a skill move like a stutter step that
# will help them get more open in checkpoint 2"). Exactly right, and the first build had it
# backwards: it fired on a lost beat and restored THAT beat, which is a receiver
# stutter-stepping after he has already been covered.
#
# He works to get open during the stem and it pays off where the quarterback is throwing —
# so the move fires on a beat BEFORE the break and improves the BREAK. That also makes it
# matter: repairing a pre-break beat helps nothing, because nobody is throwing there.
ROUTE_SAVE_BREAK_BOOST = 14.0  # openness added at the break when the move works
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
        rt = routeOf(t)
        last = max(1, int(lastCheckpoint))
        peak = min(peakFor(rt), last)
        traj = []
        spent = False
        boost = 0.0
        for cp in range(1, last + 1):
            mean = opennessAt(base, rt, cp)
            drawn = mean + rng.gauss(0.0, ROUTE_BEAT_SD)
            # ⚠️ THE MOVE HAPPENS IN THE STEM AND PAYS AT THE BREAK. One attempt per route,
            # not one per beat — a receiver does not stutter-step at every checkpoint, and
            # giving him an attempt at each turned a rare act into one fired several times a
            # play, with the marker along with it.
            if (saveFn is not None and not spent and cp < peak
                    and drawn < mean - ROUTE_BEAT_LOSS):
                spent = True
                if saveFn(t, cp, mean - drawn):
                    boost = ROUTE_SAVE_BREAK_BOOST
            traj.append(max(0.0, min(100.0, drawn)))
        if boost:
            traj[peak - 1] = max(0.0, min(100.0, traj[peak - 1] + boost))
        t[TRAJECTORY_KEY] = traj


def routeOf(target: dict):
    """The concrete route this receiver is running, or his depth band if none was assigned.

    ⚠️ `routeName` is the real route and `route` is the PassType it belongs to. Both stay on
    the target: everything downstream of the catch — throw quality weights, air yards, the
    interception proximity floor, YAC caps — is keyed on the BAND and must not start reading
    a route name it has never heard of.
    """
    return target.get('routeName') or target.get('route') or 'medium'


def opennessOf(target: dict, checkpoint: int) -> float:
    """What this receiver's openness ACTUALLY is at this checkpoint.

    Falls back to the deterministic mean when no trajectory was resolved — which keeps
    every direct caller of `opennessAt` (and the whole test suite) working unchanged.
    """
    traj = target.get(TRAJECTORY_KEY)
    if traj and 1 <= checkpoint <= len(traj):
        return traj[checkpoint - 1]
    return opennessAt(target.get('openness', 0) or 0, routeOf(target), checkpoint)


def expectedValueOf(target: dict, checkpoint: int) -> float:
    # ⚠️ Value comes from the BAND, timing from the ROUTE. A comeback is worth what a long
    # throw is worth however late it breaks.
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





# ── The route tree ───────────────────────────────────────────────────────────
# ⚠️ THERE WERE NO ROUTES (owner, 2026-08-29: "I don't think there's anything that defines
# quickouts, slants, comebacks, curls, square in/out, corner, posts, go routes"). Correct —
# `PassType` is a DEPTH BAND and nothing else. Its own enum comments name real routes only
# as examples of a band ("screen, quick hitch" / "go route, post, deep cross"), and the
# play-by-play says "out route" and "comeback route" as pure phrasing over a number.
#
# ⚠️ AND THAT MADE DEPTH AND TIME THE SAME VARIABLE, which is the part that actually
# mattered once checkpoints existed: `PEAK_CHECKPOINT` mapped short->1, medium->2, long->3,
# deep->4, so a route came open in proportion to how far it went. Real routes do not work
# that way and the interesting ones are precisely the exceptions —
#
#   a SLANT is short and is open at once, then the linebacker recovers;
#   a COMEBACK runs deep and breaks LATE, so it develops slower than its depth suggests;
#   a GO ROUTE never breaks at all — it is a race, won early or not at all;
#   a DRAG is shallow but takes time to cross, and once open it STAYS open.
#
# `breaksAt` is when it comes open and `decay` is how fast the defender recovers after.
#
# ⚠️ BUILT AGAINST A REAL ROUTE REFERENCE (owner-supplied, throwdeeppublishing.com), which
# corrected three things a first pass got wrong from intuition:
#   - a GO ROUTE is SLOW to develop, not fast. Calling it "a race, not a break" had it
#     peaking at checkpoint 3, which made it the QUICKEST deep route in the tree; you have
#     to run past the man first. It breaks last and barely decays — the "race" character is
#     the DECAY, not the break.
#   - a DRAG is QUICK (6-8 yards), not slow. It was the latest-breaking medium route.
#   - POST and CORNER are 10-12 yard routes, so they belong to the same band as the dig and
#     the curl. Only the go, the seam and the wheel are genuinely deep — putting post and
#     corner there made half the deep band routes that are not deep.
#
# ⚠️ The sim's own bands run DEEPER than real football (its `long` averages 17 air yards
# against the reference's 10-12), so routes are placed by their ORDER within the tree
# rather than by matching yardages. Do not re-band them off the reference's numbers.
# Depth still comes from the tier, so everything calibrated on `PassType` — throw quality
# weights, air yards, the interception proximity floor, YAC caps — is untouched.
# ⚠️ THAT IS THE TIER. The PHYSICAL route (`field_state.RunRoute`) breaks at its own measured
# depth since 2026-10-12 (`NFL_ROUTE_SHAPES`, below); only a route with no `breakDepth` falls
# back to its tier's yards.
# ⚠️ `break` IS THE MISSING HALF OF THE GEOMETRY, and it came from the owner's own route
# reference, which lists a direction for every route — inside, sideline, horizontal. It was
# not captured when the tree was first built, and without it a route has a depth and a time
# but no PATH, so nothing can ask whether a defender is in a position to make a play on it.
#
#   in       breaks toward the middle          out     breaks toward the sideline
#   back     comes back toward the ball        across  crosses the formation
#   straight never breaks at all — a race (go, seam)
#
# ⚠️ AND IT IS WHY PATH LENGTH IS NOT DEPTH. A comeback runs deeper than the point it is
# caught at; a drag runs mostly sideways; a screen runs backwards. Derived timing that used
# depth alone missed on exactly the routes that change direction.
ROUTE_TREE = {
    # ── quick game: there at the snap, and gone as fast ──
    'screen':      {'tier': 'short',  'breaksAt': 1, 'decay': 0.70, 'break': 'back', 'label': 'screen'},
    # ⚠️ SCREENS ARE CAUGHT BEHIND THE LINE (owner, 2026-09-28: *"a lot of the screens dont seem like
    # normal screens, they are always in front of the line"*). `screen` above is a short route that
    # comes back to the ball from three yards downfield. These two go BACKWARDS to their depth (a
    # negative `depth`, which `RunRoute._routeDepth` honors over the tier) and drift outside; the stem
    # is getting to the spot, wherever he started (`RunRoute._aimRaw`).
    'nowScreen':   {'tier': 'short',  'breaksAt': 1, 'decay': 0.70, 'break': 'out', 'label': 'screen',
                    'eyes': 'flight', 'depth': float(__import__('os').environ.get('FLOOS_SCREEN_DEPTH', '-2.5'))},
    # (-2.0, was -1.0, owner 2026-10-18: thrown as he sets (`initiative.SCREEN_THROWN_ON_THE_SET`) he is caught at the line coming
    # forward; from one back he walked two past it, from three back he was still backing up -- `bdb_screen.py`)
    # (-3.0, owner 2026-10-26, the film: *"screens to the WR like that are supposed to be behind the LOS"*: at two he was 1.3
    # back at the throw and came forward to meet it, caught ON the line at the median and past it 49%; at three, now thrown
    # once he is there (1.6 s), caught 1.5 behind and past the line 5% -- NFL 1.2 behind. 3 seeds x 60 light games.)
    # (-2.5, owner 2026-10-31, the film Q2 12:29: *"the QB waits way too long to throw the screen pass. these are supposed to
    # be pretty quick plays"*: three yards back he was thrown it at 1.62 s (NFL 1.40, `bdb_screen_set.py`); two and a half
    # back, 1.31 s. With `field_state.SCREEN_COME_PACE` 1.0 he is caught 1.3 behind, past the line 3%. Alone, -2.5 caught
    # him 0.7 behind and past the line 18%: he came on at 3 yd/s to a ball now in the air sooner.)
    # the back runs to his spot with his hips down his path and turns at it, so the ball is timed to
    # arrive as he turns -- not tracked from the snap like the receiver's step back
    'rbScreen':    {'tier': 'short',  'breaksAt': 1, 'decay': 0.70, 'break': 'out', 'label': 'screen',
                    'depth': -3.5},     # = field_state.SCREEN_RB_DEPTH
    'flat':        {'tier': 'short',  'breaksAt': 1, 'decay': 0.80, 'break': 'out', 'label': 'flat'},
    'whip':        {'tier': 'short',  'breaksAt': 1, 'decay': 0.78, 'break': 'out', 'label': 'whip'},
    'shallowCross':{'tier': 'short',  'breaksAt': 1, 'decay': 0.90, 'break': 'across', 'label': 'shallow cross'},
    'slant':       {'tier': 'short',  'breaksAt': 1, 'decay': 0.74, 'break': 'in', 'label': 'slant'},
    # ⚠️ THE BACK'S OUTLET (2026-09-25, `field_state.CheckRelease`). A flat, run from the
    # backfield after he has checked his protection, with his eyes on the passer the whole way --
    # the one route that exists to be found when everything else is covered.
    'checkdown':   {'tier': 'short',  'breaksAt': 1, 'decay': 0.80, 'break': 'out', 'label': 'checkdown',
                    'eyes': 'flight'},
    # ── intermediate quick: still quick-hitting, a little further out ──
    'quickOut':    {'tier': 'medium', 'breaksAt': 1, 'decay': 0.82, 'break': 'out', 'label': 'quick out'},
    'stick':       {'tier': 'medium', 'breaksAt': 1, 'decay': 0.85, 'break': 'in', 'label': 'stick'},
    'hitch':       {'tier': 'medium', 'breaksAt': 2, 'decay': 0.85, 'break': 'back', 'label': 'hitch'},
    'drag':        {'tier': 'medium', 'breaksAt': 2, 'decay': 0.94, 'break': 'across', 'label': 'drag'},
    # ── the 10-12 yard family: moderate to develop, and where most breaks live ──
    'curl':        {'tier': 'long',   'breaksAt': 3, 'decay': 0.92, 'break': 'back', 'label': 'curl'},
    'squareOut':   {'tier': 'long',   'breaksAt': 3, 'decay': 0.78, 'break': 'out', 'label': 'square out'},
    'dig':         {'tier': 'long',   'breaksAt': 3, 'decay': 0.85, 'break': 'in', 'label': 'dig'},
    'corner':      {'tier': 'long',   'breaksAt': 3, 'decay': 0.85, 'break': 'out', 'label': 'corner'},
    'post':        {'tier': 'long',   'breaksAt': 3, 'decay': 0.85, 'break': 'in', 'label': 'post'},
    'comeback':    {'tier': 'long',   'breaksAt': 4, 'decay': 0.90, 'break': 'back', 'label': 'comeback'},
    # ── genuinely deep: slow, and the only band where the receiver is still running ──
    'seam':        {'tier': 'deep',   'breaksAt': 3, 'decay': 0.92, 'break': 'straight', 'label': 'seam'},
    'go':          {'tier': 'deep',   'breaksAt': 4, 'decay': 0.95, 'break': 'straight', 'label': 'go route'},
    'wheel':       {'tier': 'deep',   'breaksAt': 4, 'decay': 0.90, 'break': 'out', 'label': 'wheel'},
    'postCorner':  {'tier': 'deep',   'breaksAt': 4, 'decay': 0.88, 'break': 'out', 'label': 'post-corner'},
}

# ⚠️ WHEN HE LOOKS FOR THE BALL IS PART OF THE ROUTE (owner, 2026-09-23: *"for shorter routes,
# these are supposed to be more timing routes where the receiver is not looking at the QB the
# whole time and they are just running their route, and then the ball is thrown to them and the
# receiver has to turn to the ball and anticipate it being there"*). A route that runs AWAY from
# the passer is thrown over his shoulder and he tracks it in flight; every other route is a
# timing route, and he gets his head around coming out of the break. Anything not listed here
# is a timing route.
TRACKED_IN_FLIGHT = ('post', 'corner', 'seam', 'go', 'wheel', 'postCorner')
for _name in TRACKED_IN_FLIGHT:
    ROUTE_TREE[_name]['eyes'] = 'flight'

# ⚠️ WHERE A ROUTE GOES AFTER THE BREAK, AND THAT IT KEEPS GOING (2026-09-26). The break used to
# aim at a point four yards to the side and a capped few yards deeper, and the aiming point after
# it crept on at 11-55% of the receiver's own speed -- so on a post, a dig, an out or a go he
# arrived and jogged. Measured with the ball in the air: a post moved at 2.7 yd/s, a dig 3.3, a
# corner 5.2, a go 5.4, against defenders at 3.0-5.5 -- the receiver was caught from behind by
# the coverage he had just beaten. `after` is the direction he runs once he has broken, as
# (across, downfield); he runs it at his own speed, and how deep the ball is caught is decided by
# when it is thrown, not by him slowing down. Across is toward the middle for 'in'/'across'
# breaks and toward the sideline for 'out'. `settle` routes sit down in a window instead.
_AFTER = {
    'flat': (1.0, 0.15), 'whip': (1.0, 0.0), 'shallowCross': (1.0, 0.1), 'slant': (1.0, 1.0),
    'quickOut': (1.0, 0.0), 'drag': (1.0, 0.0), 'squareOut': (1.0, 0.0), 'dig': (1.0, 0.0),
    'corner': (0.8, 1.0), 'post': (0.6, 1.0), 'seam': (0.0, 1.0), 'go': (0.0, 1.0),
    'wheel': (0.3, 1.0), 'postCorner': (0.8, 1.0),
}
# ⚠️ A SCREEN IS CAUGHT COMING FORWARD (owner, 2026-10-18: *"ok lets look at screens"*). With no `after` a screen man got to
# his spot behind the line and kept drifting out and back, so the ball met him going away from the line -- heading -6 to
# -9% downfield on a receiver screen, -41% on a back screen -- and his YAC was 3.0 and 5.6 (median 0.5) against the NFL's
# 7.5 and 9.7 (BDB 2021 `route` SCREEN, `tools/nfl_reference/bdb_screen.py`), with more room than the NFL's screens had.
# The NFL's is moving 51% / 40% of his speed downfield at the catch: from his spot he turns up and out to meet it.
if __import__('os').environ.get('FLOOS_SCREEN_COMES_FORWARD', '1') not in ('0', 'False'):
    _AFTER['nowScreen'] = (0.86, 0.51)
    _AFTER['rbScreen'] = (0.92, 0.40)
for _name, _vec in _AFTER.items():
    ROUTE_TREE[_name]['after'] = _vec
# ...and out only as far as there is room outside him: no drift at `outByRoom[0]` yards to the sideline, all of it at
# `[1]` (`field_state.RunRoute`; NFL, BDB 2021: 8-12 yd of room straight up, 12-18 a little out, 18+ out)
if __import__('os').environ.get('FLOOS_SCREEN_ROOM', '1') not in ('0', 'False'):
    ROUTE_TREE['nowScreen']['outByRoom'] = (10.0, 18.0)
for _name in ('stick', 'checkdown'):
    ROUTE_TREE[_name]['settle'] = True

# ⚠️ A ROUTE BREAKS AT ITS OWN DEPTH, NOT ITS TIER'S (owner, 2026-10-12, route running: *"per-route NFL depths"*). The
# physical route broke at `TIER_YARDS` -- every long route (dig, square out, curl, comeback, post, corner) at 17 yards
# and the quick out, hitch and stick at 8.25 -- because the tiers are the air-yard bands the old resolver is calibrated
# on (the note above: "do not re-band them off the reference's numbers"). That stays true of the TIER, which the legacy
# resolver and the coverage clock still read; it is not what a receiver runs. The NFL's free-release wide receivers
# (`tools/nfl_reference/bdb_route_shapes.py`, BDB 2021, where the route TURNS -- half his speed across -- yards from
# where he lined up, medians): slant 3.9, quick out 4.0 (OUT turning inside 8), hitch 5.8 (HITCH stopping inside 8),
# deep out 11.7, curl 12.2, dig 12.4, post 14.1, corner 14.4. `breakDepth` is where the engine starts the cut, past the
# line, set so the same reading of the engine's route lands on those (`tools/viewer/route_shapes_sim.py`); a tier's air
# yards are now what its routes produce. ⚠️ The comeback has no label of its own in the tracking (it is filed under
# HITCH); 15 yards, coming back to ~12, is authored. The stick is read as a hitch inside 8.
# ⚠️ AND IT RUNS OFF THE BREAK AT THE NFL'S ANGLE (`after`, as across/down, from the same tracking 0.5-1.0 s after the
# turn): slant 61 degrees from upfield, quick out 68, dig 73, deep out 74, post 55, corner 48. The authored vectors had
# the post at 31 and the corner at 39 -- both run far more across than that -- and the slant at 45.
# ⚠️ AND A FLAT OR A CROSSER HAS NO STEM: the NFL's turn at 0.3 yd (flat, 60 degrees outside) and 0.8 yd (cross, 53
# inside), 0.6-0.8 s into the play -- they angle off the line from the release. `levelAt` is where one flattens across
# the field: the flat at 4 (the NFL's is 4.6 deep at 3.0 s and 10.8 wide); the tracking's CROSS label mixes shallow and
# deep crossers, so the shallow cross's 4 and the drag's 6 are authored.
NFL_ROUTE_SHAPES = _os.environ.get('FLOOS_NFL_ROUTE_SHAPES', '1') not in ('0', 'False')
_NFL_BREAK_DEPTH = {
    'slant': 2.2, 'quickOut': 2.1, 'stick': 5.3, 'hitch': 4.8, 'squareOut': 8.7, 'dig': 9.5, 'curl': 11.6,
    'comeback': 14.5, 'post': 9.3, 'corner': 8.7, 'flat': -0.05, 'shallowCross': 0.3, 'drag': 0.3,
}
_NFL_AFTER = {
    'slant': (1.0, 0.55), 'quickOut': (1.0, 0.40), 'dig': (1.0, 0.31), 'squareOut': (1.0, 0.29),
    'post': (1.0, 0.70), 'corner': (1.0, 0.90), 'flat': (1.0, 0.58), 'shallowCross': (1.0, 0.75), 'drag': (1.0, 0.75),
}
_NFL_LEVEL_AT = {'shallowCross': 4.0, 'drag': 6.0, 'flat': 4.0}
if NFL_ROUTE_SHAPES:
    for _name, _d in _NFL_BREAK_DEPTH.items():
        ROUTE_TREE[_name]['breakDepth'] = _d
    for _name, _vec in _NFL_AFTER.items():
        ROUTE_TREE[_name]['after'] = _vec
    for _name, _d in _NFL_LEVEL_AT.items():
        ROUTE_TREE[_name]['levelAt'] = _d

# ⚠️ AGAINST PRESS HE RELEASES TO A SIDE, AND THE GO FADES (2026-10-12, corner coverage). Every stem ran straight up his
# alignment, so a pressed receiver ran into the corner's chest and the corner sat on top of him (0.5 yd off at 1.5 s, NFL
# 1.2): nothing put the receiver to one side of his man. NFL man coverage, targeted wide receivers (BDB 2026, 2023,
# `bdb2026_man_separation`), lateral yards off his alignment when he first reaches each depth: against press he steps
# OUTSIDE on the go, the hitch family and the outs (go 2.3 by 3 yd, 3.5 by 5, 3.8 by 8; hitch 1.9 / 3.2 / 3.9; out 1.8 /
# 2.9) and INSIDE on the in, the corner and the post (in 1.3 / 2.3 / 3.4; corner 1.7 / 2.4 / 3.7; post 0.7 / 1.3). Off
# coverage gives him no reason to (hitch 0.2 by 3 yd, in 0.0, post 0.1) -- except the go, which fades outside whatever is
# over him (1.4 by 3, 2.4 by 5, 3.5 by 8, 4.4 by 12). Each is (side, yards across per yard up, most across): near enough a
# straight line out to where it levels. A slant and a crosser break before a release would show.
PRESS_RELEASES = _os.environ.get('FLOOS_PRESS_RELEASE', '1') not in ('0', 'False')
_PRESS_RELEASE = {
    'go': ('out', 0.72, 3.8), 'seam': ('out', 0.72, 3.8),
    'hitch': ('out', 0.65, 3.9), 'curl': ('out', 0.65, 3.9), 'comeback': ('out', 0.65, 3.9),
    'quickOut': ('out', 0.60, 2.9), 'squareOut': ('out', 0.60, 2.9),
    'dig': ('in', 0.44, 3.5), 'stick': ('in', 0.44, 3.5), 'corner': ('in', 0.52, 3.8), 'post': ('in', 0.26, 1.4),
}
# ⚠️ THE FADE IS BUILT AND OFF: a go that fades runs a longer path to the same depth, arrives ~2 yd short of a ball led
# for a straight go, and the trailing corner reached it (off man, caught 45% -> 10%, broken up 0% -> 50%; NFL 33%
# caught). It wants the passer's lead and the corner's trail read against it together -- an open route item.
GO_FADES = _os.environ.get('FLOOS_GO_FADES', '0') not in ('0', 'False')
_FADE = {'go': ('out', 0.45, 4.4)}
if PRESS_RELEASES:
    for _name, _rel in _PRESS_RELEASE.items():
        ROUTE_TREE[_name]['pressRelease'] = _rel
if GO_FADES:
    for _name, _rel in _FADE.items():
        ROUTE_TREE[_name]['fade'] = _rel

ROUTES_BY_TIER = {}
for _name, _spec in ROUTE_TREE.items():
    ROUTES_BY_TIER.setdefault(_spec['tier'], []).append(_name)


# ⚠️ SEPARATION IS HARDER THE FURTHER YOU GO, AND NOTHING IN THE ENGINE SAID SO.
# `calculateReceiverOpenness` takes a receiver and a coverage rating and nothing else — no
# depth, no route — so a defender covered a go route exactly as well as he covered a
# screen. Measured over 4,189 routes, mean openness came out short 59.4 / medium 59.5 /
# long 58.5 / DEEP 61.4: flat across the board, and the deep band the MOST open of all.
#
# ⚠️ THIS IS A PRE-EXISTING DEFECT THAT THE ROUTE WORK EXPOSED RATHER THAN CAUSED, and it
# is why the throw bar kept having to move. If everyone is ~59 open whatever they run, then
# somebody is always open, and the only lever left to produce a throwaway is the bar
# itself. The bar was standing in for coverage.
# ⚠️ THE FIRST VALUES WERE SET FROM INTUITION AND WERE FAR TOO SHALLOW. Measured, they left
# deep openness at 66.2 against short's 72.8 — 9% tighter for a throw travelling nine times
# as far — and deep passes completed 61.7% against a real-world ~38%. A 27-yard ball
# completing nearly as often as a 9-yard one is why air yards per completion came out ABOVE
# the NFL (6.26 against ~5.6) while yards per catch came out far below it.
#
# ⚠️ The realised rate runs ~9 points ABOVE the catch model's own number because the
# quarterback only throws deep when it looks there, which is correct and is true of real
# quarterbacks too — so the model has to be tuned below the target, not at it.
# ⚠️ TIGHTENING ONE TIER PUSHES THROWS INTO THE OTHERS, so the realised rates do not move
# independently. Suppressing deep alone took LONG completion UP from 60.3% to 68.4% — the
# quarterback threw deep less, threw long more, and cherry-picked the best of those looks.
# Tune the table as a whole and re-measure every row.
SEPARATION_BY_TIER = {'short': 1.00, 'medium': 0.92, 'long': 0.74, 'deep': 0.55}


# ⚠️ COVERAGE HAD NO OPINION ABOUT ROUTES, only about depth. A comeback and a dig were the
# same thing to the defense; nobody jumped a slant, sat on a comeback or undercut a dig. So
# the offense had a timing dimension and the defense had nothing to answer it with — which
# is the other half of "the defense does not know what it is covering".
#
# The two coverages fail in OPPOSITE ways, and that is what makes the matrix worth having
# rather than a flat difficulty number:
#
#   MAN loses to traffic and to change of direction — crossers and rubs put a defender in a
#   crowd, a comeback runs him off and stops, a double move sells him one thing and takes
#   another. It WINS against anything that sits still, because he is in your hip pocket.
#
#   ZONE loses to routes that find the holes between defenders and sit in them, and to
#   anything that stresses one zone with two receivers. It WINS against crossers, because
#   they are simply passed off from one zone to the next.
#
# ⚠️ THESE ARE MIRROR IMAGES ON PURPOSE. A curl is the worst route in football against man
# and one of the best against zone; a drag is the reverse. If the table ever drifts to
# "good routes are good against everything" it has stopped being a matrix.
_MAN = {
    'drag': 1.18, 'shallowCross': 1.18, 'whip': 1.12, 'slant': 1.10, 'screen': 1.12,
    'comeback': 1.15, 'postCorner': 1.18, 'wheel': 1.15,
    'curl': 0.88, 'hitch': 0.88, 'stick': 0.90, 'squareOut': 0.95, 'flat': 0.95, 'checkdown': 0.95,
    'dig': 1.05, 'post': 1.06, 'corner': 1.05, 'seam': 1.02, 'go': 1.00, 'quickOut': 1.00,
}
_ZONE = {
    'curl': 1.18, 'hitch': 1.16, 'stick': 1.14, 'dig': 1.12, 'flat': 1.10, 'checkdown': 1.10,
    'seam': 1.08, 'go': 1.04, 'quickOut': 1.02,
    'drag': 0.88, 'shallowCross': 0.86, 'slant': 0.95, 'squareOut': 0.90,
    'whip': 0.90, 'postCorner': 0.90, 'wheel': 0.92, 'comeback': 1.00,
    'post': 1.00, 'corner': 1.00, 'screen': 1.00,
}


def coverageEdge(route, coverageType) -> float:
    """How this route fares against this coverage. 1.0 is neutral.

    ⚠️ MATCH IS THE MEAN OF THE OTHER TWO, not a third table. It is a hybrid — zone until a
    receiver enters the zone, then man — so it inherits both weaknesses at half strength,
    and giving it authored numbers would invent a coverage the gameplan does not model.
    """
    name = getattr(coverageType, 'value', coverageType)
    key = route if route in ROUTE_TREE else None
    if key is None:
        return 1.0
    if name == 'man':
        return _MAN.get(key, 1.0)
    if name == 'zone':
        return _ZONE.get(key, 1.0)
    if name == 'match':
        return (_MAN.get(key, 1.0) + _ZONE.get(key, 1.0)) / 2.0
    return 1.0


def conceptEdge(routesBySlot: dict, coverageType) -> float:
    """How a whole CONCEPT fares against a coverage — the mean edge of the routes it runs.

    ⚠️ Averaged rather than taken at the best route, because a concept is a package: one
    route that beats the coverage does not help if the quarterback is reading the other two
    first, and calling a concept for its single best matchup is exactly the "always throw
    the same play" degenerate the tendency read is meant to avoid.
    """
    live = [r for r in (routesBySlot or {}).values() if r in ROUTE_TREE]
    if not live:
        return 1.0
    return sum(coverageEdge(r, coverageType) for r in live) / len(live)


def separationDifficulty(route) -> float:
    """How much harder this route is to get open on, by how far it goes."""
    return SEPARATION_BY_TIER.get(routeSpec(route)['tier'], 1.0)


def routesForTier(tier: str) -> List[str]:
    return ROUTES_BY_TIER.get(tier, [])


def routeSpec(route):
    """Accepts a route name, and falls back to the tier's own timing when given a tier.

    ⚠️ THE FALLBACK IS LOAD-BEARING, not defensive. Plenty of callers still hold only a
    `PassType` — the tests, the broken play, anything reading a target that never had a
    route assigned — and they must keep getting the behaviour they were calibrated against.
    """
    spec = ROUTE_TREE.get(route)
    if spec is not None:
        return spec
    tier = getattr(route, 'name', route)
    return {'tier': tier, 'breaksAt': PEAK_CHECKPOINT.get(tier, 2),
            'decay': POST_PEAK_DECAY, 'label': str(tier)}


def peakFor(route) -> int:
    """The checkpoint at which this route BREAKS — when it is at its best.

    ⚠️ NO LONGER A FUNCTION OF DEPTH. A comeback runs long and breaks at 4; a go route runs
    deepest of all and is decided at 3, because it is a race rather than a break. Accepts a
    route name or a bare tier.
    """
    return routeSpec(route)['breaksAt']


def developmentFactor(route, checkpoint: int) -> float:
    """Multiplier on a route's base openness at `checkpoint` (1-based).

    Rises from `PRE_PEAK_FLOOR` to 1.0 when the route BREAKS, then decays at the rate that
    route recovers at. Accepts a route name or, for callers that only hold a depth band, a
    tier — see `routeSpec`.
    """
    spec = routeSpec(route)
    peak = spec['breaksAt']
    cp = max(1, int(checkpoint))
    if cp == peak:
        return 1.0
    if cp < peak:
        # One step of absence per checkpoint the route is early, floored — a route that
        # breaks late is further from being there on the first read than one that breaks
        # at the snap.
        return max(PRE_PEAK_FLOOR, 1.0 - (peak - cp) * PRE_PEAK_STEP)
    # ⚠️ DECAY IS PER-ROUTE, and it is half of what distinguishes them. A slant is gone
    # almost at once because the linebacker recovers underneath; a drag or a go route stays
    # live because the defender's momentum is carried away from the ball.
    return spec['decay'] ** (cp - peak)


def opennessAt(baseOpenness: float, route, checkpoint: int) -> float:
    """This receiver's openness at a given checkpoint, clamped to the 0-100 scale.

    `baseOpenness` is the existing per-play sample — the receiver's ceiling on this
    snap, from route running against coverage. Development says WHEN he reaches it.
    """
    return max(0.0, min(100.0, float(baseOpenness) * developmentFactor(route, checkpoint)))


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


# ⚠️ THE DOUBLE MOVE: SELL ONE BREAK, WIN A LATER ONE (owner, 2026-10-15: *"the double move is what I was talking about with
# the route fake"*). A route of two legs: the called route's stem and break, run `then[2]` yards past the break to sell
# it, then a turn onto `then[:2]` (across, down) -- up the field. Only a receiver who owns the move runs one, converted
# from his called route at the snap (`field_state.DOUBLE_MOVE_CALL`), so the passer knows it and leads the real route.
# ⚠️ ADDED AFTER `ROUTES_BY_TIER` ON PURPOSE: the legacy resolver draws its routes from that table, and a double move is
# not a route a play calls for anybody -- it is one an owner turns his route into.
DOUBLE_MOVES = {'slant': 'sluggo', 'quickOut': 'outAndUp', 'hitch': 'hitchAndGo', 'post': 'postCornerDouble'}
DOUBLE_MOVE_SELL_YARDS = 2.0     # past the break, then the turn (`then`: toward the sideline, up the field, sell yards)
ROUTE_TREE['sluggo'] = dict(ROUTE_TREE['slant'], tier='deep', label='slant-and-go', eyes='flight', decay=0.95,
                            then=(0.0, 1.0, DOUBLE_MOVE_SELL_YARDS))
ROUTE_TREE['outAndUp'] = dict(ROUTE_TREE['quickOut'], tier='deep', label='out-and-up', eyes='flight', decay=0.95,
                              then=(0.0, 1.0, DOUBLE_MOVE_SELL_YARDS))
ROUTE_TREE['hitchAndGo'] = dict(ROUTE_TREE['hitch'], tier='deep', label='hitch-and-go', eyes='flight', decay=0.95,
                                then=(0.0, 1.0, 1.0))          # the stop sells it: a yard back and he goes
# ⚠️ `postCorner` IS A CORNER ROUTE BY ANOTHER NAME (no post in it); this one sells the post three yards, then breaks out
ROUTE_TREE['postCornerDouble'] = dict(ROUTE_TREE['post'], tier='deep', label='post-corner', eyes='flight', decay=0.92,
                                      then=(0.9, 1.0, 3.0))
