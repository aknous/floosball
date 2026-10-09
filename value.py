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
TACKLE_REACH = 1.0               # yards: a defender this close can get his hands on him (an arm, two half-bodies)
HEADINGS = tuple(range(-90, 91, 15))   # degrees off straight downfield (+x); he does not plan to run backwards
PATH_SECONDS = 4.0
PATH_STEP = 0.0625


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
    ends: str                    # 'met', 'sideline', 'goal' or 'clear' (nobody arrives inside PATH_SECONDS)


def path(m: F.Mover, heading: float, seconds: float = PATH_SECONDS, dt: float = PATH_STEP) -> List[Tuple[float, float, float]]:
    """Where he is at each step if he commits to running `heading` flat out: his own legs (`forecast._legs`), aimed at
    a point far down that line, after his reaction holds his current line. [(t, x, y), ...]"""
    r = math.radians(heading)
    ux, uy = math.cos(r), math.sin(r)
    x, y, vx, vy, t = m.x, m.y, m.vx, m.vy, 0.0
    share = (lambda a, b: F.launchShare(m, m.fx, m.fy, a, b)) if m.hasHips else None
    out = [(0.0, x, y)]
    while t < seconds:
        if t >= m.reaction - 1e-9:
            ddx, ddy = F._legs(vx, vy, ux, uy, m.top, m.launch, m.gripAt, dt, m.top, share)
            vx, vy = vx + ddx, vy + ddy
        x, y, t = x + vx * dt, y + vy * dt, t + dt
        out.append((t, x, y))
    return out


def lineValue(carrier: F.Mover, heading: float, defenders: Sequence[F.Mover], field: Field) -> Line:
    """What one line is worth: the yards before the first defender can meet him, the sideline or the goal."""
    pts = path(carrier, heading)
    x0 = carrier.x
    for t, x, y in pts:
        if x >= field.goalX:
            return Line(heading, field.goalX - x0, None, None, None, 'goal')
        if abs(y) >= field.halfWidth:
            return Line(heading, x - x0, (x, y), t, None, 'sideline')
        for k, d in enumerate(defenders):
            if F.reachTime(d, x, y, TACKLE_REACH) <= t:
                return Line(heading, x - x0 + AFTER_CONTACT_YARDS, (x, y), t, k, 'met')
    t, x, y = pts[-1]
    return Line(heading, x - x0, None, None, None, 'clear')


def expectedYards(carrier: F.Mover, defenders: Sequence[F.Mover], field: Field = None,
                  headings: Sequence[float] = HEADINGS) -> Tuple[Line, List[Line]]:
    """The state's value -- its best line -- and every line it compared."""
    field = field or Field()
    lines = [lineValue(carrier, h, defenders, field) for h in headings]
    return max(lines, key=lambda l: l.yards), lines
