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
SPEED_FLOOR_YPS = 7.0       # yards per second at attribute 60
SPEED_CEIL_YPS = 9.0        # ...and at 100


def yardsPerRound(speed: float) -> float:
    """How far this player moves in one round. Movement is FREE — everyone moves."""
    s = max(0.0, min(100.0, float(speed)))
    yps = SPEED_FLOOR_YPS + (s - 60.0) * (SPEED_CEIL_YPS - SPEED_FLOOR_YPS) / 40.0
    return max(0.0, yps) * ROUND_SECONDS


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
    if t is None:
        return 0.0
    return max(0.0, min(1.0, 1.0 / (1.0 + t / 4.0)))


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
# ⚠️ ARRIVING IS NOT TACKLING — the third time this exact mistake has shown up in this
# model. A rusher arriving was not a sack; a defender arriving at the catch point was not an
# interception; a pursuer arriving is not a tackle. Without the contest `resolveCarrier` is
# fully DETERMINISTIC — same positions, same yards, every single time — so YAC has no
# variance at all and there is no such thing as a broken tackle or a housecall.
TACKLE_PIVOT = 80.0
TACKLE_AT_PIVOT = 0.84
TACKLE_SWING = 0.011
BREAK_YARDS_BOUGHT = 2.5     # ground he gains shaking one off
# ⚠️ BEING HIT COSTS MOMENTUM, and without it the play is BIMODAL: break one tackle and
# nothing behind you can ever catch you again, so a broken tackle WAS a touchdown and 17.6%
# of receptions went the distance against a real ~2-3%. There was no middle outcome at all
# — p50 6.3 yards and p90 = max = 97. A carrier who has been hit is slower, which is what
# lets the pursuit rally.
BREAK_SPEED_COST = 0.95

# ⚠️ KNOWN GAP, MEASURED AND LEFT: THE YAC TAIL IS TOO THIN AND NO CONSTANT HERE WILL FIX IT.
# The body is right — mean 4.52 against a real ~4.5, p50 3.6 against ~3, 12.7% stuffed at or
# near the catch — but only 0.7% of receptions gain 20+ where real football has ~8%, and the
# whole lever sweep tops out at 1.3% with tackling at its softest and the momentum cost
# removed entirely. The cause is not tuning: the carrier is running against five defenders
# and NOBODY IS BLOCKING FOR HIM. There are five offensive players too, and after the catch
# the other four are blocking — that is where a house call comes from. Adding downfield
# blockers is the fix; softening the tackle contest only inflates the middle of the
# distribution, which is already correct.


def _tackled(defenderRating, carrier, defenders, i, rng) -> bool:
    """Does he bring him down, or does the carrier shake him off?"""
    elusive = getattr(carrier, 'elusiveness', None)
    if elusive is None:
        elusive = 80.0
    chance = TACKLE_AT_PIVOT + (defenderRating - TACKLE_PIVOT) * TACKLE_SWING \
        - (elusive - TACKLE_PIVOT) * TACKLE_SWING
    return rng.random() < max(0.25, min(0.97, chance))


def resolveCarrier(carrier, carrierSpeed, defenders, rng, maxTicks=40,
                   goalLine=100.0, startYards=0.0):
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
    for tick in range(1, maxTicks + 1):
        step = yardsPerRound(speed)
        velocity = (step, 0.0)
        # Who gets there first, and how far into this tick?
        soonest, who = None, None
        for i, (dpos, dspeed) in enumerate(defenders):
            d = distance(dpos, tuple(pos))
            q = pursuitAngleQuality(dpos, dspeed, tuple(pos), velocity, speed)
            reach = yardsPerRound(dspeed) * (1.0 - PURSUIT_ANGLE_PENALTY * (1.0 - q))
            if d <= TACKLE_RADIUS:
                t = 0.0
            elif reach <= 0:
                continue
            else:
                t = (d - TACKLE_RADIUS) / reach          # ticks until he is on him
            if t <= 1.0 and (soonest is None or t < soonest):
                soonest, who = t, i
        if soonest is None:
            pos[0] += step
            for i, (dpos, dspeed) in enumerate(defenders):
                d = distance(dpos, tuple(pos)) or 1.0
                q = pursuitAngleQuality(dpos, dspeed, tuple(pos), velocity, speed)
                reach = yardsPerRound(dspeed) * (1.0 - PURSUIT_ANGLE_PENALTY * (1.0 - q))
                f = max(0.0, d - reach) / d
                defenders[i] = ((pos[0] + (dpos[0] - pos[0]) * f,
                                 pos[1] + (dpos[1] - pos[1]) * f), dspeed)
            if pos[0] - startYards >= goalLine:
                return goalLine, tick, None
            continue
        # He is met partway through the tick — he only gains that much ground.
        pos[0] += step * soonest
        if pos[0] - startYards >= goalLine:
            return goalLine, tick, None
        dpos, dspeed = defenders[who]
        if _tackled(dspeed, carrier, defenders, who, rng):
            return max(0.0, pos[0] - startYards), tick, who
        defenders[who] = ((pos[0] - BREAK_YARDS_BOUGHT, dpos[1]), dspeed)
        speed *= BREAK_SPEED_COST
    return max(0.0, pos[0] - startYards), maxTicks, None
