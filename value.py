"""Value: expected yards from here -- the one currency every skill decides with (`docs/PLAYER_SKILLS_DESIGN.md`).

Owner, 2026-10-08: *"gaining yards is the primary objective, with game situation overriding it at times with more
specific objectives"*. This is the yards half; the situation (gain X for the first down, gain X then get out of bounds)
is a goal laid on top of it later.

For a ball carrier and the defenders around him, every line he could run is worth the downfield yards he gains along it
before the first defender can be there to meet him (`forecast.reachTime`, which pays that defender's reaction, hips,
grip and launch), plus what a carrier gains after first contact. A line that reaches the sideline first is worth the
yards there; one that reaches the goal line, the touchdown. The state is worth its best line.

⚠️ WHAT IT ASSUMES, ON PURPOSE:
  * he COMMITS to the line -- a carrier who re-reads every beat does better than any one line says, so this is a floor
    under his choice, which is exactly what a skill compares options with;
  * defenders forecast where he CAN be, not what he will decide (owner: predicting decisions is a future `experience`
    attribute), so each runs his own soonest interception of that line;
  * contact is a fixed `AFTER_CONTACT_YARDS`, measured, not modelled: who wins the contact, and at what angle, is the
    Tackle skill's to answer, and when it does this becomes its expectation.

Pure, like `forecast`: callers build `forecast.Mover`s (`field_state.moverOf`)."""
import math
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import forecast as F

# ⚠️ MEASURED: tackled catches in the NFL gain a mean 2.05 yards after first contact, median 1.4 (BDB 2021,
# `tools/nfl_reference/bdb_after_contact.py`). The mean, because value is an expectation.
AFTER_CONTACT_YARDS = 2.0
# How close a defender must get to have his hands on him: the ENGINE'S reach, not a round number -- two half-bodies and
# the defender's arms (`field_state.reachBetween`), ~1.2 yd. ⚠️ At a round 1.0 the carrier planned lines that the
# defender "just missed" by a yard and was tackled on them at 0.9 (the Drill Room, head-on at 8 yd). A dive reaches a
# yard further (`DIVE_EXTRA_REACH`) at worse odds; that is the Tackle skill's to weigh, not value's.
TACKLE_REACH = 1.2               # default when the caller does not pass each defender's own
HEADINGS = tuple(range(-90, 91, 15))   # degrees off straight downfield (+x); he does not plan to run backwards
PATH_SECONDS = 4.0
PATH_STEP = 0.0625


def _cap(m: F.Mover, vx, vy, ux, uy, plant):
    """The speed he runs at this step toward (ux, uy): flat out, or -- `plant` seconds given -- held down to the speed
    at which the rest of the turn takes `plant` on his grip (the Carry skill's planted cut, `football_skills`).

    ⚠️ VALUE MUST FORECAST THE CUT HE WILL MAKE. Rounded on his grip at speed, a 120 deg cutback looked faster in the
    plan than it ran, so the back took it, planted, found it worse than promised and went back the way he came -- the
    owner's hesitation on the sweep vs the safety (2026-10-08)."""
    if plant is None:
        return m.top
    sp = math.hypot(vx, vy)
    if sp < 0.5:
        return m.top
    turn = abs((math.atan2(uy, ux) - math.atan2(vy, vx) + math.pi) % (2.0 * math.pi) - math.pi)
    if turn < 1e-3:
        return m.top
    held = m.gripAt(sp) * plant / turn
    return held if held < sp else m.top


@dataclass
class Field:
    """The parts of the field value reads: where the goal line is and how wide the field is."""
    goalX: float = 110.0         # x of the goal line he is running at
    halfWidth: float = 26.5      # yards from the middle to a sideline (`field.FIELD_HALF_WIDTH`)


@dataclass
class Line:
    heading: float               # degrees off straight downfield
    yards: float                 # expected downfield yards along it
    meetAt: Optional[Tuple[float, float]]   # where the first defender meets him, if one does
    meetSeconds: Optional[float]
    by: Optional[int]            # index of that defender
    ends: str                    # 'met', 'dive', 'blocked', 'sideline', 'goal' or 'clear' (nobody arrives inside PATH_SECONDS)


def path(m: F.Mover, heading: float, seconds: float = PATH_SECONDS, dt: float = PATH_STEP,
         plant: Optional[float] = None) -> List[Tuple[float, float, float]]:
    """Where he is at each step if he commits to running `heading` flat out: his own legs (`forecast._legs`), aimed at
    a point far down that line, after his reaction holds his current line. [(t, x, y), ...]"""
    r = math.radians(heading)
    ux, uy = math.cos(r), math.sin(r)
    x, y, vx, vy, t = m.x, m.y, m.vx, m.vy, 0.0
    share = (lambda a, b: F.launchShare(m, m.fx, m.fy, a, b)) if m.hasHips else None
    out = [(0.0, x, y)]
    while t < seconds:
        if t >= m.reaction - 1e-9:
            ddx, ddy = F._legs(vx, vy, ux, uy, _cap(m, vx, vy, ux, uy, plant), m.launch, m.gripAt, dt, m.top, share)
            vx, vy = vx + ddx, vy + ddy
        x, y, t = x + vx * dt, y + vy * dt, t + dt
        out.append((t, x, y))
    return out


# ⚠️ A DIVE REACHES FURTHER THAN HANDS, AND IT IS A CHANCE, NOT A CERTAINTY (the Drill Room, head-on at 8 yd: a carrier
# was told a line was clear and was dived on from 1.5 yd). The engine's dive starts up to `DIVE_EXTRA_REACH` (1 yd) past
# arm's reach and holds in proportion to how much of the diver gets there (`field_state.tripOdds`): all of him at arm's
# length, none at the full extra yard. Value reads the middle of that band: a defender who can only get within half a
# dive holds there with the engine's odds at half his body and equal men -- `0.5 h / (0.5 h + b)` with h = b, a third.
# ⚠️ AND A DIVE IS HIS LAST RESORT: a defender who can get his hands on the line does that instead (the engine's own
# rule, `contestCarrier`), so the dive is only the threat of a man who cannot.
DIVE_HALF = 0.5                  # yards past arm's reach: half the dive band
DIVE_ODDS = 1.0 / 3.0            # what a half-reach dive holds between equal men


def trackPath(m: F.Mover, waypoints: Sequence[Tuple[float, float]], then: float = 0.0,
              seconds: float = PATH_SECONDS, dt: float = PATH_STEP,
              plant: Optional[float] = None) -> List[Tuple[float, float, float]]:
    """Where he is at each step if he runs a called path: through each waypoint in turn (moving on within a yard of
    it), then flat out along `then` (degrees off downfield) -- a sweep's arc and its turn up the field."""
    left = list(waypoints)
    x, y, vx, vy, t = m.x, m.y, m.vx, m.vy, 0.0
    share = (lambda a, b: F.launchShare(m, m.fx, m.fy, a, b)) if m.hasHips else None
    out = [(0.0, x, y)]
    while t < seconds:
        while left and (x - left[0][0]) ** 2 + (y - left[0][1]) ** 2 < 1.0:
            left.pop(0)
        if left:
            dx, dy = left[0][0] - x, left[0][1] - y
            n = math.hypot(dx, dy) or 1e-9
            ux, uy = dx / n, dy / n
        else:
            r = math.radians(then)
            ux, uy = math.cos(r), math.sin(r)
        if t >= m.reaction - 1e-9:
            ddx, ddy = F._legs(vx, vy, ux, uy, _cap(m, vx, vy, ux, uy, plant), m.launch, m.gripAt, dt, m.top, share)
            vx, vy = vx + ddx, vy + ddy
        x, y, t = x + vx * dt, y + vy * dt, t + dt
        out.append((t, x, y))
    return out


def lineValue(carrier: F.Mover, heading: float, defenders: Sequence[F.Mover], field: Field,
              reaches: Optional[Sequence[float]] = None, diveOdds: Optional[Sequence[float]] = None,
              obstacles: Optional[Sequence[Tuple[float, float, float]]] = None, pts=None,
              plant: Optional[float] = None) -> Line:
    """What one line is worth: the yards before the first defender can get his hands on him, the sideline or the goal
    -- and where a defender can only DIVE at him, the tackle there weighted by the dive's odds, plus the rest of the line
    (that defender on the ground) weighted by its miss. `reaches`: each defender's arm reach (default `TACKLE_REACH`);
    `diveOdds`: each one's half-reach dive odds (default `DIVE_ODDS`)."""
    reaches = list(reaches) if reaches else [TACKLE_REACH] * len(defenders)
    diveOdds = list(diveOdds) if diveOdds else [DIVE_ODDS] * len(defenders)
    pts = pts if pts is not None else path(carrier, heading, plant=plant)
    # each defender's first hands-on moment and first half-dive moment along the line, as indexes into `pts`
    hands, dives = [], []
    for k, d in enumerate(defenders):
        h = dv = None
        for i, (t, x, y) in enumerate(pts):
            if dv is None and F.reachTime(d, x, y, reaches[k] + DIVE_HALF) <= t:
                dv = i
            if F.reachTime(d, x, y, reaches[k]) <= t:
                h = i
                break
        hands.append(h)
        dives.append(None if h is not None else dv)
    return _scan(carrier, heading, pts, 0, defenders, hands, dives, diveOdds, set(), field, obstacles or ())


def _scan(carrier, heading, pts, start, defenders, hands, dives, diveOdds, down, field, obstacles=()) -> Line:
    x0 = carrier.x
    for i in range(start, len(pts)):
        t, x, y = pts[i]
        if x >= field.goalX:
            return Line(heading, field.goalX - x0, None, None, None, 'goal')
        if abs(y) >= field.halfWidth:
            return Line(heading, x - x0, (x, y), t, None, 'sideline')
        # ⚠️ A BODY IN THE WAY ENDS THE LINE THERE (run drills, owner 2026-10-08): a man standing on it -- a lineman, a
        # dummy -- is not a tackler but he is not air either; the line is worth only the yards up to him
        for ox, oy, orad in obstacles:
            if (x - ox) ** 2 + (y - oy) ** 2 <= orad * orad:
                return Line(heading, x - x0, (x, y), t, None, 'blocked')
        for k in range(len(defenders)):
            if k in down:
                continue
            if hands[k] == i:
                return Line(heading, x - x0 + AFTER_CONTACT_YARDS, (x, y), t, k, 'met')
            if dives[k] == i:
                p = diveOdds[k]
                rest = _scan(carrier, heading, pts, i + 1, defenders, hands, dives, diveOdds, down | {k}, field, obstacles)
                yards = p * (x - x0 + AFTER_CONTACT_YARDS) + (1.0 - p) * rest.yards
                return Line(heading, yards, (x, y), t, k, 'dive')
    t, x, y = pts[-1]
    return Line(heading, x - x0, None, None, None, 'clear')


def trackValue(carrier: F.Mover, waypoints: Sequence[Tuple[float, float]], defenders: Sequence[F.Mover],
               field: Field, reaches=None, diveOdds=None, obstacles=None, then: float = 0.0,
               plant: Optional[float] = None) -> Line:
    """What a called path is worth (`trackPath`), by the same rules as a line: the call is scored, not assumed."""
    return lineValue(carrier, then, defenders, field, reaches, diveOdds, obstacles,
                     pts=trackPath(carrier, waypoints, then, plant=plant))


def expectedYards(carrier: F.Mover, defenders: Sequence[F.Mover], field: Field = None,
                  headings: Sequence[float] = HEADINGS, reaches: Optional[Sequence[float]] = None,
                  obstacles: Optional[Sequence[Tuple[float, float, float]]] = None,
                  plant: Optional[float] = None) -> Tuple[Line, List[Line]]:
    """The state's value -- its best line -- and every line it compared. `obstacles`: bodies in the way, (x, y,
    centre-to-centre distance at which he runs into them)."""
    field = field or Field()
    lines = [lineValue(carrier, h, defenders, field, reaches, obstacles=obstacles, plant=plant) for h in headings]
    return max(lines, key=lambda l: l.yards), lines
