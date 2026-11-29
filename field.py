"""Where players are, how fast they get places, and whether a pursuer can cut someone off.

⚠️ THE ONE THING THIS MODULE EXISTS TO GET RIGHT IS PURSUIT, and it is the largest measured
threat to the whole initiative design. Owner: "I have a feeling it will create more big
plays just because nobody can close the gap fast enough." Measured against the real league:

    in-game speed spans 71-91 (compression pulls it in from a raw 55-100)
    fastest realistic closing speed:   0.518 yards per round
    rounds to close a 3-yard gap:      6      (a play is ~4-8 rounds)
    if the CARRIER is faster:          it never closes at all

⚠️ SO A CHASE MODELLED AS A FOOTRACE CANNOT WORK, and the failure is worse than extra big
plays — separation becomes STATIC. A gap at round two is still there at round eight, which
is the same "decided before it starts" defect the route model had, in spatial form.

Real football does not have this problem because PURSUIT IS INTERCEPTION, NOT A FOOTRACE. A
defender runs at where the carrier WILL BE, and cutting the corner closes ground far faster
than any difference in top speeds. A slower defender routinely catches a quicker carrier
with a better angle, and a long run has usually beaten the ANGLE rather than the speed.
"""
import math
from typing import Optional, Tuple

# ── Coordinates ─────────────────────────────────────────────────────────────
# (depth, lateral) in YARDS. Depth is downfield from the line of scrimmage, negative behind
# it. Lateral is from the middle of the field, negative left and positive right.
#
# ⚠️ CONTINUOUS YARDS, NOT A COARSE GRID — a deliberate change from the first draft of the
# plan, which said "lateral third: left / middle / right" and warned against a continuous
# field. That warning was about not building a rendering model, and it was right about that;
# but thirds cannot express an ANGLE, and the angle is the entire pursuit fix. Two floats
# are not a physics engine.
FIELD_HALF_WIDTH = 26.5     # yards from the middle to a sideline


def distance(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


# ── Movement ────────────────────────────────────────────────────────────────
# ⚠️ ANCHORED, NOT INVENTED, and the anchor is checkable: a seven-step drop is ~3 seconds and
# yields four checkpoints, so a round is ~0.75s. An NFL receiver runs ~9 yd/s at speed and a
# slow one ~7. Tested against the hand-authored route tree, this reproduces 14 of 19 authored
# break checkpoints, with no miss worse than a single round.
ROUND_SECONDS = 0.75
# ⚠️ RE-ANCHORED AGAINST REAL TRACKING DATA (2026-09-04). These were 7.0 and 9.0, written for
# an attribute scale of 60-100 -- and the league does not use that scale. After the parity remap
# every player sits between 73 and 90, so the REALIZED spread was 7.75 to 8.40 yd/s: a 0.65-yard
# band for the entire league. Measured against `ngs_highlights` tracking, real players span
# p10 4.46 / p50 6.72 / p90 9.13 / max 10.75, and a ball carrier at full sprint peaks at a
# median of 9.99 -- so the engine's FASTEST POSSIBLE player was slower than the real 90th
# percentile and its SLOWEST was faster than the real median.
#
# ⚠️ THAT IS THE MEASURED CAUSE OF "NOTHING EVER CATCHES ANYBODY". A p90 chaser closed on a p50
# carrier at 0.14 yd/s, so a defender four yards behind needed forty seconds. It was never the
# pursuit logic -- which was rewritten twice chasing this -- it was that every player ran at the
# same speed.
#
# ⚠️ THE ENDPOINTS ARE NOT THE TARGET; THE REALIZED SPREAD IS. Widening the ceiling alone just
# makes the whole league faster. 10.8 is the fastest human speed in the tracking sample, so
# attribute 100 is now a real ceiling rather than an extrapolation, and the league's actual
# 73-90 lands at 7.56 to 9.60 -- a 2.04-yard spread where it used to be 0.65.
# ⚠️ RE-ANCHORED TO THE COMBINE (owner, 2026-10-09: *"lets try to match to the combine"*; *"I remember working on the
# speed previously and setting that rule. but it was to fix gaps in the model at the time"*). The September anchor
# above matched the league's SPREAD to per-frame game speeds -- how fast men move at any moment -- which is not a man's
# top, so the median player topped out at 8.04 yd/s and ran a 5.93 forty where the NFL's median back runs 4.57.
# Top speed and launch are now solved TOGETHER from the combine, a man at the league's pth percentile of rating (65 /
# 80 / 93 at p10 / 50 / 90 among ROSTERED players, every position -- not the 73-90 the note above assumes) running the NFL's pth-percentile forty for QB/RB/WR/TE pooled (4.86 / 4.58 /
# 4.41, nflverse, 2000 on) AND its ten-yard split (1.71 / 1.61 / 1.55, from the 2026 combine's splits: split = 0.06 +
# 0.338 x forty, residual 0.026 s, n 69 skill players; `combine_reference.py`, `bdb_top_speed.py`). Under the launch
# model (`field_state.launchOf`, acceleration fading to nothing at top speed) those two times fix both numbers: top
# 9.78 / 10.37 / 10.77 yd/s (20.0 / 21.2 / 22.0 mph) and launch 12.7 / 14.3 / 15.5 yd/s^2 -- straight lines in rating,
# so attribute 100 lands at 11.0 yd/s, the fastest speed real tracking records.
# ⚠️ THE SPREAD IS NARROWER THAN SEPTEMBER'S, AND THAT IS THE COMBINE'S: p10 to p90 of the league is 9.78 to 10.77 yd/s, a
# 1.0 yd/s band, where the September scale made it 6.6 to 9.7. The combine's forties span 4.41 to 4.86 at those
# percentiles, and that spread is what this reproduces.
# The tops sit ~0.6 yd/s above in-game peaks (receivers p50 9.70, corners 9.87): a game rarely gives a man a straight
# sprint long enough to reach his top. In-game peaks alone could not be used -- at the slow end they are too low to
# run their own forty at any launch (a rating-61 man at 8.07 cannot cover 40 in 4.86).
# ⚠️ AND THEN WIDENED, ON PURPOSE, PAST THE COMBINE (owner, 2026-11-28: *"I think this is where we should deviate from NFL
# metrics. lets try to widen the speed fit so faster players stand out from slow players"*). With the combine's band every
# man ran 20-22.5 mph, a safety rated 82 chased a tight end rated 88 at 0.2 yd/s less, and no angle ever paid. The band is
# now twice as wide about the same middle -- 80 still 10.31 yd/s, so the league's average pace is unchanged -- from
# 8.90 (18.2 mph) at 60 to 11.72 (24.0 mph) at 100, faster at the top than real tracking records.
# ⚠️ AND THEN LOWERED 0.5 yd/s, SAME WIDTH (owner, 2026-11-28, scoring: *"lets try the speed change"*, then *"Try a middle
# value"*). The middle was the combine's, which sits above what players reach in a game: 20+ yard catch-and-runs were carried
# at a rated 10.7 yd/s (p50) against NFL season peaks of 9.8, and ran ~1.2 yd/s faster than the NFL's at +2-4 s. Now 80 is
# 9.81 yd/s, 8.40 at 60 to 11.22 at 100. Route pace is set off the median (`ROUTE_PACE_YPS`), so routes did not change.
# Measured, 60 real-league games (seeds 21/22), as it was / 1.0 lower / this: points 52.9 / 48.4 / 48.6 (NFL 45.8), ypc
# 4.71 / 4.19 / 4.47 (4.58), Y/A 8.04 / 8.16 / 7.89 (7.12), 40+ passes 3.0 / 3.0 / 2.7% (1.3).
SPEED_FLOOR_YPS = 8.40      # yards per second at attribute 60 (the combine's band: 9.60; first widening: 8.90)
SPEED_CEIL_YPS = 11.22      # ...and at 100 (the combine's: 11.01; first widening: 11.72)


def yardsPerSecond(speed: float) -> float:
    """His top speed, in yards per second. THE unit -- a round is not a physical quantity."""
    s = max(0.0, min(100.0, float(speed)))
    yps = SPEED_FLOOR_YPS + (s - 60.0) * (SPEED_CEIL_YPS - SPEED_FLOOR_YPS) / 40.0
    return max(0.0, yps)


# ── Pursuit ─────────────────────────────────────────────────────────────────
def interceptTime(chaser, chaserSpeed: float,
                  carrier, carrierVelocity, carrierSpeed: float) -> Optional[float]:
    """Seconds until the chaser can reach a point the carrier will also reach, or None.

    `carrierVelocity` is in yards per SECOND -- `Actor.vxs`/`vys` -- and so is the answer.

    Solves |C + V*t - P| = s*t for the earliest positive t — the classic interception
    problem. ⚠️ THIS IS THE WHOLE POINT OF THE MODULE. Running at where he IS closes at the
    difference of speeds, which the measurement above shows is hopeless; running at where he
    WILL BE closes at a rate that depends on the ANGLE, and a defender with position on the
    carrier catches him without being faster.
    """
    sc = yardsPerSecond(chaserSpeed)
    if sc <= 0:
        return None
    vx, vy = carrierVelocity
    dx, dy = carrier[0] - chaser[0], carrier[1] - chaser[1]
    # (vx^2 + vy^2 - sc^2) t^2 + 2(dx*vx + dy*vy) t + (dx^2 + dy^2) = 0
    a = vx * vx + vy * vy - sc * sc
    b = 2.0 * (dx * vx + dy * vy)
    c = dx * dx + dy * dy
    if abs(a) < 1e-9:
        if abs(b) < 1e-9:
            return 0.0 if c < 1e-9 else None
        t = -c / b
        return t if t > 0 else None
    disc = b * b - 4 * a * c
    if disc < 0:
        return None                      # ⚠️ he cannot get there at any angle
    root = math.sqrt(disc)
    times = sorted(t for t in ((-b - root) / (2 * a), (-b + root) / (2 * a)) if t > 1e-9)
    return times[0] if times else None




# The pursuit tests' oracle for where an angle meets the carrier.
def interceptPoint(chaser, chaserSpeed, carrier, carrierVelocity, carrierSpeed):
    """Where to run. None when no angle exists and the chase is genuinely lost."""
    t = interceptTime(chaser, chaserSpeed, carrier, carrierVelocity, carrierSpeed)
    if t is None:
        return None
    return (carrier[0] + carrierVelocity[0] * t, carrier[1] + carrierVelocity[1] * t)


# ⚠️ CENTRED, NOT A PENALTY. The weights are chosen so an ORDINARY attempt still lands near
# the old flat rate; what changes is that a good shot and a desperate one stop being the
# same event. Sliding the whole band down would just make the defense worse.
# ⚠️ THE BAND HAS TO BE CENTRED ON 1.0 OR IT IS A LEAGUE-WIDE NERF WEARING A MODEL. A first
# pass ran 0.55 to 1.30, whose midpoint is 0.925 -- and the top is clipped at the 0.97
# success cap besides -- so an ORDINARY attempt quietly got worse and the whole defense went
# with it: scoring 40.4 -> 46.4 and passing yards 231 -> 259 on a change that was only
# supposed to redistribute. Spread is the point; the mean is not.
TACKLE_QUALITY_FLOOR = 0.68     # a dive from behind with nothing left
TACKLE_QUALITY_CEILING = 1.45   # squared up, set, in his path
TACKLE_LEVERAGE_WEIGHT = 0.6    # where he is matters more than how much tick he had
# ⚠️ THE THIN TAIL WAS PART FIXTURE AND PART A WRONG TARGET, and the wrong target is
# the one worth recording. ~8% is the share of 20+ yard RECEPTIONS (air yards plus YAC);
# 20+ yards AFTER the catch is ~2-3%. Measuring YAC against a receptions figure made a
# model roughly 2x light look 6x light and sent a whole lever sweep after a number that was
# never the target. Check which side of the catch a statistic is counted from.
#
# The fixture was the rest: placing help at fixed offsets from the catch point puts a
# defender within four yards on EVERY snap, a swarm no receiver escapes. Letting help
# distance vary -- as it really does, since on a deep ball the nearest man can be twenty
# yards away -- doubled 20+ YAC on its own (0.3% -> 1.2%) with the model untouched.

def tackleQuality(defenderPos, carrierPos, carrierVelocity, arrivalFraction) -> float:
    """How good a shot at him this defender actually has. 1.0 is squared up and set.

    ⚠️ ARRIVING IS NOT TACKLING (owner). Every attempt in the model was worth the same 84%
    however it was earned -- a safety stepping up square into the hole and a corner diving
    at a shoestring from directly astern rolled the identical die. The pass rush already
    has this lesson written down one layer up ("ARRIVING IS A PRESSURE, NOT A SACK"); the
    carrier never got it.

    ⚠️ AND THIS IS WHERE THE TAIL COMES FROM. A flat rate makes a long run the product of a
    16% coin flip landing three times, which is 0.4% and no distribution at all. Real
    breakaways are a STRING OF POOR ATTEMPTS -- a man taking a bad angle, then a man
    arriving with nothing left, then a corner reaching from behind -- and each of those is
    a fact the field already knows. So the tail stops being luck and becomes a legible
    sequence of misplays, which is the whole point of the engine.

    Two terms, both already available at the point of contact:

    LEVERAGE -- where he is relative to where the carrier is GOING. In front of him is a
    tackle; beside him is a shot at one; directly behind him is a dive at his heels.

    CONTROL -- how much of the tick he had left when he got there. Meeting the carrier
    early means he is set and can wrap; arriving as the tick expires means he is lunging.
    """
    cx, cy = carrierPos
    dx, dy = defenderPos[0] - cx, defenderPos[1] - cy
    vx, vy = carrierVelocity
    n = math.hypot(dx, dy)
    vn = math.hypot(vx, vy)
    align = 0.0 if (n < 1e-6 or vn < 1e-6) else (dx * vx + dy * vy) / (n * vn)
    leverage = 0.5 + 0.5 * max(-1.0, min(1.0, align))
    control = 1.0 - max(0.0, min(1.0, arrivalFraction))
    raw = TACKLE_LEVERAGE_WEIGHT * leverage + (1.0 - TACKLE_LEVERAGE_WEIGHT) * control
    return TACKLE_QUALITY_FLOOR + (TACKLE_QUALITY_CEILING - TACKLE_QUALITY_FLOOR) * raw


# ── the carrier beats a man ──────────────────────────────────────────────────
# ⚠️ A BROKEN TACKLE HAD NO CHARACTER, AND TWO ATTRIBUTES HAD NO JOB. The carrier's half of
# the contest was one anonymous roll off `elusiveness`, so the engine could say a man broke
# a tackle and never how -- against the whole point of the build, which is a legible
# sequence of events. `creativity` and `xFactor` feed nothing else in resolution:
# `CLAUDE.md` records that the legacy move system exists PRECISELY because those two were
# inert, and without it here they are inert again.
#
# ⚠️ THE SHAPE IS COPIED FROM LEGACY RATHER THAN INVENTED, because it is right and it is
# calibrated: WILLINGNESS from flair (creativity + xFactor) decides whether he TRIES,
# the move's own ATTRIBUTE decides whether it WORKS, and the defender resists with SKILL
# blended with DISCIPLINE. Flair deliberately never touches whether the move works -- that
# would make it a generic yardage buff instead of a personality.
CARRIER_MOVES = {
    'stiff arm': {'attrs': {'power': 1.0},                 'gain': (1.0, 3.0), 'risk': 0.6},
    'spin':      {'attrs': {'agility': 1.0},               'gain': (1.0, 4.0), 'risk': 0.9},
    'hurdle':    {'attrs': {'agility': 0.6, 'speed': 0.4}, 'gain': (2.0, 5.0), 'risk': 1.5},
}
MOVE_BASE_CHANCE = 0.05
MOVE_FLAIR_K = 0.18
MOVE_BASE_SUCCESS = 0.42
MOVE_SWING = 0.0115           # per point of (carrier attribute - defender resistance)
MOVE_SUCCESS_MIN = 0.12
MOVE_SUCCESS_MAX = 0.88
MOVE_DEF_TACKLING_W = 0.6
MOVE_DEF_DISCIPLINE_W = 0.4
MOVE_DISCIPLINE_RISK_K = 0.06
MOVE_MAX_CONTACT_YARDS = 12.0  # past this he is in open field with nobody to beat


def carrierFlair(attrs) -> float:
    """0..1 -- how likely this carrier is to TRY something. 0.5 at the house-neutral 80."""
    if not attrs:
        return 0.5
    c = float(attrs.get('creativity', 80.0))
    x = float(attrs.get('xFactor', 80.0))
    return max(0.0, min(1.0, ((c + x) / 2.0 - 60.0) / 40.0))


def electMove(carrierAttrs, defenderAttrs, yardsSoFar, rng):
    """Which move he tries and whether it lands. Returns (name, gainYards) or (None, 0.0).

    ⚠️ GATED TO THE POINT OF CONTACT. Past `MOVE_MAX_CONTACT_YARDS` he is in open field and
    there is nobody to stiff-arm; a move there is a yardage bonus wearing a name.

    ⚠️ HE PICKS THE MOVE HE IS BUILT FOR, not a random one -- a powerful back stiff-arms, a
    shifty one spins, a leaper hurdles. That is what makes the move say something about the
    player rather than about the dice.
    """
    if not carrierAttrs or yardsSoFar > MOVE_MAX_CONTACT_YARDS:
        return (None, 0.0)
    chance = MOVE_BASE_CHANCE + MOVE_FLAIR_K * carrierFlair(carrierAttrs)
    if rng.random() >= max(0.0, chance):
        return (None, 0.0)

    best, bestVal = None, -1e9
    for name, spec in CARRIER_MOVES.items():
        val = sum(float(carrierAttrs.get(a, 80.0)) * w for a, w in spec['attrs'].items())
        if val > bestVal:
            best, bestVal = name, val
    spec = CARRIER_MOVES[best]

    d = defenderAttrs or {}
    tackling = float(d.get('tackling', d.get('speed', 80.0)))
    discipline = float(d.get('discipline', 80.0))
    resist = tackling * MOVE_DEF_TACKLING_W + discipline * MOVE_DEF_DISCIPLINE_W
    # ⚠️ A DISCIPLINED DEFENDER IS WHAT NULLIFIES FLAIR, and he resists in proportion to how
    # audacious the move is: a hurdle against a squared-up veteran is a bad idea, against a
    # lunger it is not.
    extra = ((discipline - 80.0) / 20.0) * MOVE_DISCIPLINE_RISK_K * spec['risk']
    hit = max(MOVE_SUCCESS_MIN, min(MOVE_SUCCESS_MAX,
                                    MOVE_BASE_SUCCESS + (bestVal - resist) * MOVE_SWING - extra))
    if rng.random() >= hit:
        return (None, 0.0)
    lo, hi = spec['gain']
    return (best, lo + rng.random() * (hi - lo))

