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
import os as _os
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
PATH_STEP = float(_os.environ.get('FLOOS_PATH_STEP', '0.125'))   # seconds between a line's points (was 0.0625; 2026-10-13, the cost)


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
    ends: str                    # 'met', 'hands', 'dive', 'blocked', 'sideline', 'goal' or 'clear' (nobody inside PATH_SECONDS)


def path(m: F.Mover, heading: float, seconds: float = PATH_SECONDS, dt: float = PATH_STEP,
         plant: Optional[float] = None) -> List[Tuple[float, float, float]]:
    """Where he is at each step if he commits to running `heading` flat out: his own legs (`forecast._legs`), aimed at
    a point far down that line, after his reaction holds his current line. [(t, x, y), ...]"""
    r = math.radians(heading)
    ux, uy = math.cos(r), math.sin(r)
    x, y, vx, vy, t = m.x, m.y, m.vx, m.vy, 0.0
    share = (lambda a, b: F.launchShare(m, m.fx, m.fy, a, b)) if m.hasHips else None
    out = [(0.0, x, y)]
    # ⚠️ HIS LEGS AT THE ENGINE'S STEP, WHATEVER THE SPACING OF THE POINTS (2026-10-13): integrated at 0.125 s he ran
    # 0.2 yd ahead of where the engine puts him at the same moment; so he moves in `forecast.STEP` and every `k`th is kept
    k = max(1, int(round(dt / F.STEP)))
    h, n = dt / k, 0
    while t < seconds - 1e-9:
        if t >= m.reaction - 1e-9:
            ddx, ddy = F._legs(vx, vy, ux, uy, _cap(m, vx, vy, ux, uy, plant), m.launch, m.gripAt, h, m.top, share)
            vx, vy = vx + ddx, vy + ddy
        x, y, t, n = x + vx * h, y + vy * h, t + h, n + 1
        if n % k == 0:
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
# ⚠️ HANDS ARE NOT A BODY (2026-10-09, the sidestep at contact; `field_state.HANDS_FIRST_ANY_ANGLE`). The engine now
# holds a man with his body only once it is on him (`BODY_ON_YARDS`, 0.9); a defender who can only get his hands there
# holds him with an arm, `ARM_ONLY_TACKLE` of a wrap, which a runner going by tears out of -- and he takes the man with
# his body instead only when it gets there before the man is out of his hands' reach (`bodyBeatsTheHands`). Value read
# every hand in reach as the end of the line, so a runner could not see that a line slipping past a man at arm's length
# was worth anything, and had no reason to choose it -- the sidestep. When the caller passes each defender's body reach
# (`bodies`), the ladder is the engine's: his body on the line is the tackle there; failing that, his hands are a chance
# -- what an arm holds between equal men, in the same ratio form as the dive (`a h / (a h + b)` with h = b, a = 0.25:
# a fifth) -- with the rest of the line, that man beaten, weighted by its miss; failing that, the dive.
HANDS_ODDS = 0.25 / 1.25
# ⚠️ A TORN-OFF HAND IS NOT A MAN ON THE GROUND. A missed dive leaves him lying there, and value took him out of the line;
# a hand the runner tears off does not -- from in front he regathers and comes again (`field_state._loseGrip`:
# `SHED_RECOVERY_SECONDS`), from beside or behind he is pulled off his feet and gets up (`GET_UP_SECONDS`). Taking him out
# as for a dive made every slip look like a clean break, and a runner who knew hands from bodies was tackled MORE (41%
# of the widened sample against 35%): the alley safety whose hand came off ran him down from behind. He rejoins the line
# from where he grabbed, standing, after that long. Pure module: the engine's two numbers, mirrored and pinned by a test.
HANDS_MISS_FRONT_SECONDS = 0.35
HANDS_MISS_BEHIND_SECONDS = 1.0


def approachWithin(d: F.Mover, x: float, y: float, within: float, ap, t: float) -> bool:
    """`approachReach(...) <= t`, with the exact quick no (`forecast.canReachBy`): the anticipated time is never
    sooner than the plain one."""
    if F.plainlyOutOfReach(d, x, y, within, t):
        return False
    t0 = F.reachTime(d, x, y, within)
    if t0 > t:
        return False                                        # the anticipated time is never sooner than the plain one
    return ap is None or approachReach(d, x, y, within, ap, t0=t0) <= t


def approachReach(d: F.Mover, x: float, y: float, within: float, ap, t0: Optional[float] = None) -> float:
    """When a defender can be within `within` of (x, y), anticipating how he comes at a man face to face (`ap`, or None
    for the plain forecast): his speed TOWARD the man held to his breakdown `cap` (the Tackle skill's `_capClosing`:
    `cap / cos` of his heading off the bearing ux, uy), flat out across, until he is within `close` of the spot -- where
    he goes for the body on his launch -- and that anticipation weighted by `share` (the runner's read of it)."""
    t0 = F.reachTime(d, x, y, within) if t0 is None else t0
    if ap is None:
        return t0
    cap, ux, uy, close, share = ap
    if share <= 0.0:
        return t0
    dx, dy = x - d.x, y - d.y
    dn = math.hypot(dx, dy)
    if dn <= close:
        return t0                                           # already in the last yards: he goes for him
    c = (dx * ux + dy * uy) / dn
    top = d.top if c <= cap / max(cap, d.top) else min(d.top, cap / c)
    t1 = F.reachTime(F.Mover(**{**d.__dict__, 'top': top}), x, y, close)
    gap = max(0.0, close - within)
    v0, a = min(top, d.top), max(1e-6, d.launch)
    t2 = (-v0 + math.sqrt(v0 * v0 + 2.0 * a * gap)) / a    # the last yards on his launch (a floor: his top caps it)
    return t0 + share * max(0.0, t1 + t2 - t0)


def trackPath(m: F.Mover, waypoints: Sequence[Tuple[float, float]], then: float = 0.0,
              seconds: float = PATH_SECONDS, dt: float = PATH_STEP,
              plant: Optional[float] = None) -> List[Tuple[float, float, float]]:
    """Where he is at each step if he runs a called path: through each waypoint in turn (moving on within a yard of
    it), then flat out along `then` (degrees off downfield) -- a sweep's arc and its turn up the field."""
    left = list(waypoints)
    x, y, vx, vy, t = m.x, m.y, m.vx, m.vy, 0.0
    share = (lambda a, b: F.launchShare(m, m.fx, m.fy, a, b)) if m.hasHips else None
    out = [(0.0, x, y)]
    k = max(1, int(round(dt / F.STEP)))          # his legs at the engine's step, every `k`th point kept (`path`)
    h, n = dt / k, 0
    while t < seconds - 1e-9:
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
            ddx, ddy = F._legs(vx, vy, ux, uy, _cap(m, vx, vy, ux, uy, plant), m.launch, m.gripAt, h, m.top, share)
            vx, vy = vx + ddx, vy + ddy
        x, y, t, n = x + vx * h, y + vy * h, t + h, n + 1
        if n % k == 0:
            out.append((t, x, y))
    return out


def lineValue(carrier: F.Mover, heading: float, defenders: Sequence[F.Mover], field: Field,
              reaches: Optional[Sequence[float]] = None, diveOdds: Optional[Sequence[float]] = None,
              obstacles: Optional[Sequence[Tuple[float, float, float]]] = None, pts=None,
              plant: Optional[float] = None, bodies: Optional[Sequence[float]] = None, approach=None) -> Line:
    """What one line is worth: the yards before the first defender can get his hands on him, the sideline or the goal
    -- and where a defender can only DIVE at him, the tackle there weighted by the dive's odds, plus the rest of the line
    (that defender on the ground) weighted by its miss. `reaches`: each defender's arm reach (default `TACKLE_REACH`);
    `diveOdds`: each one's half-reach dive odds (default `DIVE_ODDS`); `bodies`: each one's body-on distance -- given,
    a man who can only get his hands on the line is a chance (`HANDS_ODDS`), not the end of it."""
    reaches = list(reaches) if reaches else [TACKLE_REACH] * len(defenders)
    diveOdds = list(diveOdds) if diveOdds else [DIVE_ODDS] * len(defenders)
    pts = pts if pts is not None else path(carrier, heading, plant=plant)
    # each defender's tackle along the line, and the chance before it (hands, or a half-dive), as indexes into `pts`
    hands, dives, odds, kinds, again = [], [], [], [], []
    for k, d in enumerate(defenders):
        dv = None
        ap = approach[k] if approach else None
        h = _firstReach(pts, lambda x, y, _d=d, _r=reaches[k], _ap=ap: approachReach(_d, x, y, _r, _ap),
                        d, reaches[k])
        if h is None:
            # ⚠️ THE DIVE ONLY WHERE HIS HANDS NEVER GET THERE (2026-10-13, the cost): a man who can put his hands on
            # the line does that instead, so his dive is never read -- and it was scanned point by point regardless
            dv = _firstReach(pts, lambda x, y, _d=d, _w=reaches[k] + DIVE_HALF: F.reachTime(_d, x, y, _w),
                             d, reaches[k] + DIVE_HALF)
        met, chance, p, kind = h, (None if h is not None else dv), diveOdds[k], 'dive'
        if bodies and h is not None:
            # his hands are on the line at `h`: his body takes him only if it gets there before the man is out of reach
            met = None
            for i in range(h, len(pts)):
                t, x, y = pts[i]
                if approachWithin(d, x, y, bodies[k], ap, t):
                    met = i
                    break
                if not approachWithin(d, x, y, reaches[k], ap, t):
                    break                                   # out of his hands' reach first
            if met is None:
                chance, p, kind = h, HANDS_ODDS, 'hands'
                again.append(_rejoin(d, pts, h, bodies[k]))
        if len(again) < k + 1:
            again.append(None)
        hands.append(met)
        dives.append(chance)
        odds.append(p)
        kinds.append(kind)
    return _scan(carrier, heading, pts, 0, defenders, hands, dives, odds, set(), field, obstacles or (), kinds,
                 again if bodies else None)


# ⚠️ A LATE MAN IS NOT ASKED AGAIN AT THE NEXT POINT (2026-10-13; owner: *"make carry and tackle cheap"*). Scoring a line
# asked, at every point down it, whether each defender could be there by then -- the full forecast wherever the quick
# bound could not say no, ~1,900 of them a look. A man `late` seconds behind one point cannot be in time for a point
# much further on: the runner gains `dt` of clock a step while closing the gap by at most a step's travel, so he skips
# ahead by `late / (2 dt)` points (`REACH_SKIP_SHARE`), and on a hit walks back to the first point he makes. Not exact:
# a window that opens and shuts inside a skip is missed.
REACH_SKIP = _os.environ.get('FLOOS_REACH_SKIP', '1') not in ('0', 'False')
REACH_SKIP_SHARE = 0.5


def _firstReach(pts, when, d, within) -> Optional[int]:
    """The first index of `pts` (t, x, y) that `d` can be within `within` of by its t, with `when(x, y)` his time there
    (`REACH_SKIP`); None if no point."""
    n = len(pts)
    dt = (pts[1][0] - pts[0][0]) if n > 1 else PATH_STEP
    i, lastMiss = 0, -1
    while i < n:
        t, x, y = pts[i]
        if F.plainlyOutOfReach(d, x, y, within, t):
            lastMiss = i
            i += 1
            continue
        late = when(x, y) - t
        if late > 1e-9:
            lastMiss = i
            i += max(1, int(REACH_SKIP_SHARE * late / dt)) if REACH_SKIP else 1
            continue
        j = i
        while j - 1 > lastMiss:                 # walk back over the points the skip passed
            tb, xb, yb = pts[j - 1]
            if F.plainlyOutOfReach(d, xb, yb, within, tb) or when(xb, yb) > tb + 1e-9:
                break
            j -= 1
        return j
    return None


def _rejoin(d, pts, h, body):
    """Where a man whose hand was torn off at `pts[h]` gets his body on the runner again, as an index, or None."""
    th, xh, yh = pts[h]
    i1 = h + 1 if h + 1 < len(pts) else h
    vx, vy = pts[i1][1] - xh, pts[i1][2] - yh
    ahead = (d.x - xh) * vx + (d.y - yh) * vy > 0.0           # he met him from in front of where he was going
    m = F.Mover(**{**d.__dict__, 'x': xh, 'y': yh, 'vx': 0.0, 'vy': 0.0,
                   'reaction': HANDS_MISS_FRONT_SECONDS if ahead else HANDS_MISS_BEHIND_SECONDS})
    for j in range(h + 1, len(pts)):
        t, x, y = pts[j]
        tp, xp, yp = pts[j - 1]
        # ⚠️ AND HALFWAY BETWEEN (2026-10-13): past a slow runner the regathered man's chance lasts well under a point's
        # spacing (`PATH_STEP`), so it is looked for between the points too -- it is rare, and cheap
        if (F.canReachBy(m, 0.5 * (x + xp), 0.5 * (y + yp), body, 0.5 * (t + tp) - th)) \
                or F.canReachBy(m, x, y, body, t - th):
            return j
    return None


def _scan(carrier, heading, pts, start, defenders, hands, dives, diveOdds, down, field, obstacles=(),
          kinds=None, again=None) -> Line:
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
                if again is not None and kinds and kinds[k] == 'hands' and again[k] is not None:
                    # the hand came off and he comes again: his body is his next contact (`HANDS_MISS_*`)
                    h2, d2 = list(hands), list(dives)
                    h2[k], d2[k] = again[k], None
                    rest = _scan(carrier, heading, pts, i + 1, defenders, h2, d2, diveOdds, down, field, obstacles,
                                 kinds, again)
                else:
                    rest = _scan(carrier, heading, pts, i + 1, defenders, hands, dives, diveOdds, down | {k}, field,
                                 obstacles, kinds, again)
                yards = p * (x - x0 + AFTER_CONTACT_YARDS) + (1.0 - p) * rest.yards
                return Line(heading, yards, (x, y), t, k, kinds[k] if kinds else 'dive')
    t, x, y = pts[-1]
    return Line(heading, x - x0, None, None, None, 'clear')


def trackValue(carrier: F.Mover, waypoints: Sequence[Tuple[float, float]], defenders: Sequence[F.Mover],
               field: Field, reaches=None, diveOdds=None, obstacles=None, then: float = 0.0,
               plant: Optional[float] = None, bodies=None, approach=None) -> Line:
    """What a called path is worth (`trackPath`), by the same rules as a line: the call is scored, not assumed."""
    return lineValue(carrier, then, defenders, field, reaches, diveOdds, obstacles,
                     pts=trackPath(carrier, waypoints, then, plant=plant), bodies=bodies, approach=approach)


def expectedYards(carrier: F.Mover, defenders: Sequence[F.Mover], field: Field = None,
                  headings: Sequence[float] = HEADINGS, reaches: Optional[Sequence[float]] = None,
                  obstacles: Optional[Sequence[Tuple[float, float, float]]] = None,
                  plant: Optional[float] = None, bodies: Optional[Sequence[float]] = None,
                  approach=None) -> Tuple[Line, List[Line]]:
    """The state's value -- its best line -- and every line it compared. `obstacles`: bodies in the way, (x, y,
    centre-to-centre distance at which he runs into them)."""
    field = field or Field()
    lines = [lineValue(carrier, h, defenders, field, reaches, obstacles=obstacles, plant=plant, bodies=bodies,
                       approach=approach) for h in headings]
    return max(lines, key=lambda l: l.yards), lines
