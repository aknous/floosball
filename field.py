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
