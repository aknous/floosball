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
SPEED_FLOOR_YPS = 6.0       # yards per second at attribute 60
SPEED_CEIL_YPS = 10.8       # ...and at 100, which is the fastest speed real tracking records


def yardsPerSecond(speed: float) -> float:
    """His top speed, in yards per second. THE unit -- a round is not a physical quantity."""
    s = max(0.0, min(100.0, float(speed)))
    yps = SPEED_FLOOR_YPS + (s - 60.0) * (SPEED_CEIL_YPS - SPEED_FLOOR_YPS) / 40.0
    return max(0.0, yps)


def yardsPerRound(speed: float) -> float:
    """How far this player moves in one round. ⚠️ LEGACY: only the retired `resolveCarrier`
    and its tests still think in rounds. Everything live uses `yardsPerSecond`."""
    return yardsPerSecond(speed) * ROUND_SECONDS


# ── Pursuit ─────────────────────────────────────────────────────────────────
def interceptTime(chaser, chaserSpeed: float,
                  carrier, carrierVelocity, carrierSpeed: float) -> Optional[float]:
    """Rounds until the chaser can reach a point the carrier will also reach, or None.

    Solves |C + V*t - P| = s*t for the earliest positive t — the classic interception
    problem. ⚠️ THIS IS THE WHOLE POINT OF THE MODULE. Running at where he IS closes at the
    difference of speeds, which the measurement above shows is hopeless; running at where he
    WILL BE closes at a rate that depends on the ANGLE, and a defender with position on the
    carrier catches him without being faster.
    """
    sc = yardsPerRound(chaserSpeed)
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


def interceptPoint(chaser, chaserSpeed, carrier, carrierVelocity, carrierSpeed):
    """Where to run. None when no angle exists and the chase is genuinely lost."""
    t = interceptTime(chaser, chaserSpeed, carrier, carrierVelocity, carrierSpeed)
    if t is None:
        return None
    return (carrier[0] + carrierVelocity[0] * t, carrier[1] + carrierVelocity[1] * t)


def pursuitAngleQuality(chaser, chaserSpeed, carrier, carrierVelocity, carrierSpeed) -> float:
    """0..1 — how good this pursuer's angle is. 1.0 means he arrives with time to spare.

    ⚠️ THE ANGLE IS WHERE `instinct` AND `vision` BELONG, not `speed`. This function answers
    what is geometrically possible; whether a given defender FINDS that angle is a read, and
    a missed angle is the legible mistake a long run should be made of.
    """
    t = interceptTime(chaser, chaserSpeed, carrier, carrierVelocity, carrierSpeed)
    if t is not None:
        return max(0.0, min(1.0, 1.0 / (1.0 + t / 4.0)))

    # ⚠️ "CANNOT INTERCEPT" IS NOT "TAKING A BAD ANGLE", and conflating them is what let a
    # carrier in the clear run the length of the field. No intercept solution means the
    # geometry does not let him CUT THE MAN OFF; it does not mean he misplays it. He runs
    # the best line there is — straight at him — and whether he gets there is then a
    # footrace, which is the correct question.
    #
    # Measured before this: a chaser who could not intercept scored quality 0.0 and kept
    # only 45% of his speed, so the gap grew ~3.7 yards a tick and NOBODY ever caught a
    # carrier with nobody in front of him. A defender who was FASTER than the carrier
    # scored 0.0 too, which is the tell that this was a defect and not a tuning value:
    # 8.1% of all completions ran untouched to the end zone and carried 81% of the
    # league's yards after the catch.
    #
    # ⚠️ Deliberately not 1.0. He is behind and the carrier is going away from him, so he
    # is a step slower to the spot than a man with a true angle — he just is not crippled.
    cx, cy = carrier
    hx, hy = chaser
    vx, vy = carrierVelocity
    toCarrier = (cx - hx, cy - hy)
    n = math.hypot(*toCarrier)
    vn = math.hypot(vx, vy)
    if n < 1e-6 or vn < 1e-6:
        return CHASE_QUALITY
    # How much of his run is spent going the way the carrier already is: a pursuer coming
    # from the side still has some angle on him, one directly astern has none.
    align = (toCarrier[0] * vx + toCarrier[1] * vy) / (n * vn)
    return CHASE_QUALITY * (1.0 - CHASE_ASTERN_LOSS * max(0.0, align))


# ── Where a receiver is ─────────────────────────────────────────────────────
# ⚠️ THE ROUTE'S PATH, NOT ITS DEPTH. Before the break he is running his stem; after it he is
# going wherever the route sends him. Both halves matter and only the first was ever
# modelled — `PASS_DEPTH_MEANS` gives where the ball is caught, which is not where the man
# is at round two.
#
# ⚠️ Movement is FREE and this is what it buys: a fast receiver is further along his stem at
# every round than a slow one, so his break arrives sooner. The hand-authored `breaksAt`
# cannot express that and this can.
# ⚠️ SIGNED RELATIVE TO THE RECEIVER'S OWN SIDE, which `receiverPosition` applies — so a
# NEGATIVE value moves him toward the middle and a positive one toward his sideline.
# `across` must therefore be negative and LARGE: a crosser leaves his own side entirely. A
# first pass had it at +11 and sent a drag from the right hash out to lateral 23, running
# him off the field instead of across it.
BREAK_LATERAL_YARDS = {'in': -6.0, 'out': 6.0, 'across': -18.0, 'back': 0.0, 'straight': 0.0}
BREAK_DEPTH_MULT = {'back': -0.35, 'across': 0.0, 'in': 0.15, 'out': 0.0, 'straight': 1.0}


def receiverPosition(route, checkpoint, startLateral=0.0, speed=80.0, jammed=0):
    """Where this receiver is at the top of `checkpoint`, in (depth, lateral) yards.

    `jammed` is rounds LOST to contact at the line — the currency of the jam. ⚠️ It does not
    slow him; it costs him ROUNDS, so he arrives at his break late and the throw gets there
    before he does. That is how coverage actually works and it is the unit this system
    already trades in.
    """
    import routes as _rt
    spec = _rt.routeSpec(route)
    brk = spec.get('break', 'straight')
    ypr = yardsPerRound(speed)
    live = max(0.0, checkpoint - max(0, jammed))
    if live <= 0:
        return (0.0, startLateral)                    # still fighting the jam

    peak = spec['breaksAt']
    if live <= peak:                                   # running the stem
        return (ypr * live, startLateral)

    stem = ypr * peak
    after = live - peak                                # rounds since the break
    lat = BREAK_LATERAL_YARDS.get(brk, 0.0)
    sign = 1.0 if startLateral >= 0 else -1.0          # "out" is toward HIS sideline
    depth = stem + ypr * after * BREAK_DEPTH_MULT.get(brk, 1.0)
    lateral = startLateral + sign * lat * min(1.0, after)
    return (depth, max(-FIELD_HALF_WIDTH, min(FIELD_HALF_WIDTH, lateral)))


# ── after the catch: the play is not over ────────────────────────────────────
# ⚠️ TICKS RUN UNTIL THE WHISTLE (owner, twice). A catch is a HANDOFF INTO PURSUIT, not an
# outcome — the receiver becomes a carrier and every defender on the field starts running at
# him. Ending the play at the catch is what leaves `YAC_TIER_CAPS` standing: yards after the
# catch become a table lookup precisely because nobody is modelled chasing him.
TACKLE_RADIUS = 1.2          # close enough to bring him down
PURSUIT_ANGLE_PENALTY = 0.55  # a chaser taking a bad angle loses this share of his closing
# What a pursuer who cannot cut the carrier off still gets. He is running the best line
# available, so he keeps most of his closing speed and the outcome becomes a footrace.
CHASE_QUALITY = 0.88
# ... less a little when he is directly astern, where there is no angle to take at all.
CHASE_ASTERN_LOSS = 0.25
# ⚠️ ARRIVING IS NOT TACKLING — the third time this exact mistake has shown up in this
# model. A rusher arriving was not a sack; a defender arriving at the catch point was not an
# interception; a pursuer arriving is not a tackle. Without the contest `resolveCarrier` is
# fully DETERMINISTIC — same positions, same yards, every single time — so YAC has no
# variance at all and there is no such thing as a broken tackle or a housecall.
TACKLE_PIVOT = 80.0
TACKLE_AT_PIVOT = 0.84
TACKLE_SWING = 0.011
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
BREAK_YARDS_BOUGHT = 2.5     # ground he gains shaking one off
# ⚠️ BEING HIT COSTS MOMENTUM, and without it the play is BIMODAL: break one tackle and
# nothing behind you can ever catch you again, so a broken tackle WAS a touchdown and 17.6%
# of receptions went the distance against a real ~2-3%. There was no middle outcome at all
# — p50 6.3 yards and p90 = max = 97. A carrier who has been hit is slower, which is what
# lets the pursuit rally.
BREAK_SPEED_COST = 0.95
CARRIER_PATH_EFFICIENCY = 0.55  # net downfield rate against top stride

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

# -- downfield blocking ------------------------------------------------------
# ⚠️ ENGAGING IS NOT BLOCKING -- the fourth appearance of this trap (a rusher arriving
# was not a sack, a defender arriving was not an interception, a pursuer arriving was not a
# tackle). A blocker who DELETES a defender turns every catch near a teammate into a big
# gain. He holds him for as long as he can, and the defender works off it.
#
# ⚠️ THEY ARE WORTH LESS THAN THEY LOOK, AND THAT IS THE MODEL BEING HONEST: a play
# lasts 1.33 ticks on average and a blocker needs a tick or more just to reach his man, so
# on a routine catch the covering defender makes the tackle before blocking can matter.
# Blocking pays off only on the plays where the carrier beats the first man -- which is
# exactly when it pays off in real football.
BLOCK_ENGAGE_RANGE = 2.6
BLOCK_SHED_AT_PIVOT = 0.42
BLOCK_SHED_SWING = 0.010
BLOCK_MAX_TICKS = 3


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


def _defenderParts(entry):
    """Accept `(pos, speed)` or `(pos, speed, attrs)`.

    ⚠️ THE PURSUIT LIST CARRIED POSITIONS AND SPEEDS ONLY, so a defender's ability to bring
    a man down WAS HIS FORTY TIME -- `tackling`, `discipline`, `instinct` and `vision` could
    not reach the contest at all. The two-tuple form is kept because the suites and several
    callers are written against it, and a defender with no attributes simply falls back to
    what he always was.
    """
    if len(entry) >= 3:
        return entry[0], entry[1], (entry[2] or {})
    return entry[0], entry[1], {}


def _tackled(defenderRating, elusive, rng, quality: float = 1.0) -> bool:
    """Does he bring him down, or does the carrier shake him off?

    ⚠️ `carrier` WAS A POSITION TUPLE AND THIS ASKED IT FOR AN ATTRIBUTE. The old signature
    took the carrier as its second argument and read `getattr(carrier, 'elusiveness')` off
    it -- but every caller passes a COORDINATE PAIR, so the lookup never once found a value
    and every ball carrier in the league broke tackles at exactly the league-average 80. A
    shifty back and a plodder were identical. The same silent-default fault as `passRush`
    and `coverage`, and the third time it has been found in this build.

    ⚠️ AND `defenderRating` IS HANDED HIS SPEED, which is what got him there rather than
    what brings a man down. It stays speed only because the pursuit list carries positions
    and speeds; a real tackling rating is a plumbing change at both call sites.
    """
    chance = (TACKLE_AT_PIVOT + (defenderRating - TACKLE_PIVOT) * TACKLE_SWING
              - (float(elusive) - TACKLE_PIVOT) * TACKLE_SWING) * float(quality)
    return rng.random() < max(0.06, min(0.97, chance))


def _blockAssignments(blockers, defenders, carrierPos, carrierVelocity, carrierSpeed, engaged):
    """Each free blocker takes the defender most likely to make the tackle.

    ⚠️ THE THREAT IS WHO CAN CUT HIM OFF, NOT WHO IS NEAREST. Ranking by raw distance to
    the carrier picks the man TRAILING him -- the carrier's problem to outrun, not a
    blocker's -- and sends the blocker running backwards to wall off somebody already beaten.
    `interceptTime` already answers the real question, so it decides here too.
    """
    taken = set(engaged.values())
    out = {}
    for bi, (bpos, _brating, _bspeed) in enumerate(blockers):
        if bi in engaged:
            continue
        best, bestT = None, None
        for di, _entry in enumerate(defenders):
            dpos, dspeed, _ = _defenderParts(_entry)
            if di in taken:
                continue
            t = interceptTime(dpos, dspeed, carrierPos, carrierVelocity, carrierSpeed)
            if t is None:
                continue                      # cannot catch him; not worth blocking
            if bestT is None or t < bestT:
                best, bestT = di, t
        if best is not None:
            out[bi] = best
            taken.add(best)
    return out


def resolveCarrier(carrier, carrierSpeed, defenders, rng, maxTicks=40,
                   goalLine=100.0, startYards=0.0, blockers=None,
                   elusiveness=80.0, carrierAttrs=None, moves=None, observer=None):
    """Run the ball carrier until he is tackled, scores, or runs out of field.

    `defenders` are (position, speed) pairs. Returns (yardsAfter, ticks, tackler).

    ⚠️ PURSUIT IS AN ANGLE PROBLEM, NOT A FOOTRACE — the whole point of `interceptTime`. A
    slower defender with a good angle catches a faster carrier, which is why a safety over
    the top is worth anything. Modelled as a chase, he would not be.

    ⚠️ THE TACKLE RESOLVES INSIDE THE TICK, NOT AT THE END OF IT. `interceptTime` returns a
    CONTINUOUS time and the first version threw the fraction away, tackling only after the
    carrier had run a whole tick — so every play that was not a housecall returned exactly
    6.3 yards, p25 through p90 identical, and the minimum possible YAC was a full tick's
    run. A defender standing at the catch point has to be able to make it at zero.
    """
    pos = list(carrier)
    speed = float(carrierSpeed)
    blockers = list(blockers or [])
    engaged, held = {}, {}
    for tick in range(1, maxTicks + 1):
        # ⚠️ THE OPEN FIELD WAS INVISIBLE, and it is where a run's yards and a catch's
        # YAC actually come from. The line phase is observed and this was not, so a
        # carry that cleared the front simply STOPPED being drawn -- reported from the
        # viewer as a twelve-yard run whose frames end at turn 3 with nobody having
        # tackled anybody. The tackle was real; it happened where nothing was watching.
        if observer is not None:
            observer(tick, tuple(pos),
                     [(_d[0], _d[1]) for _d in defenders],
                     [(_b[0], _b[2]) for _b in blockers],
                     set(engaged.values()))
        # ⚠️ A BALL CARRIER DOES NOT RUN DEAD STRAIGHT AT TOP SPEED, and modelling him that
        # way is what makes "no intercept solution" so common. His velocity here is a
        # fiction -- always downfield, always full stride -- so the geometry says an
        # equal-speed defender can never cut him off, when on a real field the carrier is
        # cutting, being herded to a sideline and losing ground to every change of
        # direction. Measured, refusing arrival on no-solution ran YAC to 11.88 against a
        # real 4.7. His NET downfield rate is what the pursuit is actually racing.
        step = yardsPerRound(speed) * CARRIER_PATH_EFFICIENCY
        velocity = (step, 0.0)
        # -- blockers take their turn: reach a man, or keep holding the one they have --
        for bi, di in _blockAssignments(blockers, defenders, tuple(pos), velocity,
                                        speed, engaged).items():
            bpos, brating, bspeed = blockers[bi]
            dpos = defenders[di][0]
            gap = distance(bpos, dpos)
            if gap <= BLOCK_ENGAGE_RANGE:
                engaged[bi] = di
                held[di] = 0
                continue
            # He has to GET there. Static blockers only ever engaged a man who happened to
            # start inside the range -- blocks were assigned at 7.6 yards against a 2.6 yard
            # range, so three of them moved 20+ gains 0.5% -> 0.7%.
            move = min(gap, yardsPerRound(bspeed))
            f = (gap - move) / gap if gap else 0.0
            blockers[bi] = ((dpos[0] + (bpos[0] - dpos[0]) * f,
                             dpos[1] + (bpos[1] - dpos[1]) * f), brating, bspeed)
        for bi in list(engaged):
            di = engaged[bi]
            held[di] = held.get(di, 0) + 1
            shed = BLOCK_SHED_AT_PIVOT + (80.0 - blockers[bi][1]) * BLOCK_SHED_SWING
            if held[di] > BLOCK_MAX_TICKS or rng.random() < max(0.05, min(0.95, shed)):
                del engaged[bi]
                held.pop(di, None)
        blocked = set(engaged.values())
        # Who gets there first, and how far into this tick?
        soonest, who = None, None
        for i, entry in enumerate(defenders):
            if i in blocked:
                continue
            dpos, dspeed, _dm = _defenderParts(entry)
            d = distance(dpos, tuple(pos))
            if d <= TACKLE_RADIUS:
                t = 0.0
            else:
                # ⚠️ `interceptTime` ALREADY ANSWERS THIS AND THE ANSWER WAS BEING THROWN
                # AWAY. It solves |C + Vt - P| = st for the earliest t a chaser can reach a
                # point the carrier will also reach -- the correct arrival, accounting for
                # the fact that the carrier is RUNNING AWAY. That result was collapsed into
                # a 0..1 "quality" and arrival was then recomputed as distance over closing
                # rate, which is the formula for catching a man who is standing still.
                #
                # ⚠️ MEASURED, THAT IS WHY THERE IS NO TAIL. A defender 1.5 yards ASTERN of
                # a carrier running away at 8.2 yards a second has no intercept solution at
                # all, and the distance formula had him arriving in 0.06 of a tick: 85% of
                # carries ended on the FIRST tackle attempt for a mean gain of 0.31 yards,
                # 0.0% went past ten, and the fastest man in the league could not outrun
                # somebody directly behind him.
                #
                # ⚠️ NO SOLUTION MEANS HE DOES NOT ARRIVE -- this tick. He still closes
                # through the position update below, so a carrier who slows, cuts, or is
                # slowed by a break is caught on a later tick. That is a footrace resolving
                # over time rather than a tackle granted by proximity.
                it = interceptTime(dpos, dspeed, tuple(pos), velocity, speed)
                if it is None:
                    # ⚠️ NO INTERCEPT MEANS A FOOTRACE, AND A FOOTRACE IS RUN ON THE
                    # DIFFERENCE IN SPEED. This is the term the old formula never had: it
                    # divided the gap by the CHASER's whole speed, as though the man in
                    # front were standing still. Refusing him outright is the opposite
                    # error and measured just as badly -- YAC ran to 11.88 in the isolated
                    # harness against a real 4.7, because the carrier's velocity is modelled
                    # as dead straight and full speed forever, so "cannot intercept" comes
                    # up far more often than it does on a field. He closes at what he
                    # actually gains, and if he gains nothing he does not get there.
                    gain = yardsPerRound(dspeed) - yardsPerRound(speed)
                    if gain <= 1e-6:
                        continue
                    t = (d - TACKLE_RADIUS) / gain
                else:
                    q = pursuitAngleQuality(dpos, dspeed, tuple(pos), velocity, speed)
                    # A poor angle costs him time on top of the geometry: this is the read,
                    # not the physics.
                    t = it / max(0.05, 1.0 - PURSUIT_ANGLE_PENALTY * (1.0 - q))
            if t <= 1.0 and (soonest is None or t < soonest):
                soonest, who = t, i
        if soonest is None:
            pos[0] += step
            for i, entry in enumerate(defenders):
                if i in blocked:
                    continue
                dpos, dspeed, _dm = _defenderParts(entry)
                d = distance(dpos, tuple(pos)) or 1.0
                q = pursuitAngleQuality(dpos, dspeed, tuple(pos), velocity, speed)
                reach = yardsPerRound(dspeed) * (1.0 - PURSUIT_ANGLE_PENALTY * (1.0 - q))
                f = max(0.0, d - reach) / d
                defenders[i] = ((pos[0] + (dpos[0] - pos[0]) * f,
                                 pos[1] + (dpos[1] - pos[1]) * f), dspeed, _dm)
            if pos[0] - startYards >= goalLine:
                return goalLine, tick, None
            continue
        # He is met partway through the tick — he only gains that much ground.
        pos[0] += step * soonest
        if pos[0] - startYards >= goalLine:
            return goalLine, tick, None
        dpos, dspeed, dmeta = _defenderParts(defenders[who])
        shot = tackleQuality(dpos, tuple(pos), velocity, soonest)
        # ⚠️ THE MOVE IS TRIED BEFORE THE TACKLE IS ROLLED, not after it fails. A move that
        # only ever rescues an already-lost rep is a consolation prize; the point of a
        # stiff arm is that the tackle never happens.
        move, moveGain = electMove(carrierAttrs, dmeta, pos[0] - startYards, rng)
        if move is None:
            rating = float(dmeta.get('tackling', dspeed))
            if _tackled(rating, elusiveness, rng, quality=shot):
                return max(0.0, pos[0] - startYards), tick, who
        else:
            pos[0] += moveGain
            if moves is not None:
                moves.append(move)
            if pos[0] - startYards >= goalLine:
                return goalLine, tick, None
        defenders[who] = ((pos[0] - BREAK_YARDS_BOUGHT, dpos[1]), dspeed, dmeta)
        speed *= BREAK_SPEED_COST
    return max(0.0, pos[0] - startYards), maxTicks, None
