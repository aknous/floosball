"""The stage: who is standing where, and where they are a beat later.

⚠️ THIS IS THE LAYER `field.py` WAS MISSING. That module holds the physics — how far a man
moves in a tick, where a chaser cuts a carrier off, whether a pursuit angle is any good —
and every function takes positions as ARGUMENTS and returns a result. Nothing owned them.
The composed play in `initiative.py` papered over that by INVENTING defender positions from
gaussians at the moment of the catch, which is why its yards-after-catch numbers moved with
the fixture rather than with the model.

⚠️ ZONE COVERAGE IS THE REASON THIS HAS TO EXIST (owner, in the original brief: "spatial
awareness and field positioning for things like zone coverage"). Man coverage needs only
two players and can be resolved pairwise, which is why everything built so far could avoid
a field. A zone defender guards an AREA — his assignment is a place, and it becomes a person
only when somebody enters it — so there is no pairwise version of the question.

Coordinates, and they are the offense's:
    x  yards downfield from the OFFENSE's own goal line, 0..100. The offense attacks +x.
    y  lateral yards from the middle of the field, negative to the offense's left,
       bounded by ±FIELD_HALF_WIDTH.

⚠️ ONE ORIGIN FOR THE WHOLE PLAY. `field.receiverPosition` already returns (depth, lateral)
relative to the line of scrimmage, so anything placed from it must be offset by the LOS
before it is comparable to anyone else. Two coordinate systems in one play is the
`puntLanding` trap from the punt work, where a return ran the ball backwards.
"""
from dataclasses import dataclass, field as _dcField
from typing import Dict, List, Optional, Tuple

import field as _field

FIELD_HALF_WIDTH = _field.FIELD_HALF_WIDTH

# ── burst, and why speed was not enough ──────────────────────────────────────
# ⚠️ NOTHING MODELLED ACCELERATION ANYWHERE (owner, 2026-08-30: "speed... doesnt really
# describe how long it takes to get to top speed"). Every player moved a fixed
# `yardsPerRound(speed)` from a standing start, so a receiver hit top speed in the first
# tick and a runner reaching open field had nothing left to do — the burst that IS the play
# had no representation.
#
# ⚠️ THERE IS NO ACCELERATION ATTRIBUTE AND ONE IS NOT NEEDED. Burst is leg drive plus
# quickness, so it derives from `power` and `agility`. ⚠️ A BLEND OF THOSE CORRELATES +0.80
# WITH SPEED and would merely rename it; what makes it say something new is that it feeds
# time-to-top-speed as a RATIO — `topSpeed / acceleration` — so the same burst rating means
# a different wind-up for a fast man than a slow one. Measured over the live league that
# yields 1.26s to 1.55s to top speed against a real ~1.2-2.0s.
#
# ⚠️ Fast players are ALSO quicker off the mark here (corr −0.44), and that is the league's
# attribute correlation showing through (speed x agility is +0.774), not a modelling error:
# real generation makes good athletes good at everything.
BURST_FLOOR_YPSS = 4.0       # yards/sec^2 at attribute 60
BURST_CEIL_YPSS = 7.5        # ...and at 100
BURST_AGILITY_WEIGHT = 0.55
BURST_POWER_WEIGHT = 0.45


def burstRating(agility: float, power: float) -> float:
    return BURST_AGILITY_WEIGHT * float(agility) + BURST_POWER_WEIGHT * float(power)


def accelerationOf(agility: float, power: float) -> float:
    """Yards per second squared."""
    b = burstRating(agility, power)
    t = max(0.0, min(1.0, (b - 60.0) / 40.0))
    return BURST_FLOOR_YPSS + (BURST_CEIL_YPSS - BURST_FLOOR_YPSS) * t


# ── turning, and why a comeback works ────────────────────────────────────────
# ⚠️ A PLAYER CANNOT TURN ON A DIME (owner). Before this a receiver running downfield cut
# six yards laterally in one tick at full speed, which means a route break cost him nothing
# — and a break that costs nothing cannot create separation, which is why `coverage.py` has
# a hand-tuned `BREAK_SEPARATION` constant standing in for it. Redirecting sheds speed, and
# AGILITY is what you keep: that is the attribute finally doing the job its name implies.
#
# ⚠️ THE DEFENDER PAYS IT TOO, and that is where the separation comes from. He is reacting
# rather than initiating, so he turns a beat later — the receiver knows where he is going.
TURN_SPEED_KEPT_AT_PIVOT = 0.55   # share of speed kept through a 90-degree cut, at agility 80
TURN_AGILITY_SWING = 0.010
TURN_PIVOT = 80.0
# ⚠️ A TURN COSTS TIME, NOT ONLY SPEED, and without that the penalty is invisible. Cutting
# speed and then accelerating for a FULL tick restores it immediately — acceleration is
# ~4.3 yd/s per tick against a top speed of 8, so a 180-degree reversal left the defender at
# top speed in the same call that charged him for it. Measured, that made a comeback gain
# +4.20 yards for EVERY agility pairing, identical across a 96-v-70 mismatch.
# Planting and redirecting takes real time, and quickness is how little of it you spend.
TURN_SECONDS_AT_PIVOT = 0.30
TURN_SECONDS_AGILITY_SWING = 0.006


def secondsLostToTurn(agility: float, turnRadians: float) -> float:
    import math as _m
    if turnRadians <= 1e-6:
        return 0.0
    base = TURN_SECONDS_AT_PIVOT - (float(agility) - TURN_PIVOT) * TURN_SECONDS_AGILITY_SWING
    base = max(0.05, min(0.55, base))
    return base * min(1.0, abs(turnRadians) / _m.pi)


def speedKeptThroughTurn(agility: float, turnRadians: float) -> float:
    """How much of his speed survives a change of direction."""
    import math as _m
    if turnRadians <= 1e-6:
        return 1.0
    keep = TURN_SPEED_KEPT_AT_PIVOT + (float(agility) - TURN_PIVOT) * TURN_AGILITY_SWING
    keep = max(0.15, min(0.95, keep))
    # A gentle bend costs almost nothing; a hard cut costs the full penalty.
    severity = min(1.0, abs(turnRadians) / _m.pi)
    return 1.0 - (1.0 - keep) * severity
GOAL_LINE = 100.0
OWN_GOAL = 0.0

# ── sides and slots ──────────────────────────────────────────────────────────
OFFENSE = 'offense'
DEFENSE = 'defense'

# ⚠️ FIVE A SIDE (owner). The roster is qb/rb/wr1/wr2/te/k, so a pass play fields five
# offensive players and the defence mirrors them through the sim's own position mapping
# (QB->S, RB->LB, WR->CB, TE->DE) that `floosball_player` already uses to derive defence.
OFFENSE_SLOTS = ('qb', 'rb', 'wr1', 'wr2', 'te')
DEFENSE_SLOTS = ('de', 'lb', 'cb1', 'cb2', 's')


@dataclass
class Actor:
    """One player, and where he is right now."""
    slot: str
    side: str
    x: float
    y: float
    speed: float = 80.0
    assignment: Optional[object] = None      # a slot name, a Zone, or None
    engagedWith: Optional[str] = None        # slot of whoever has him blocked/held
    hasBall: bool = False
    vx: float = 0.0                          # last tick's movement, for anticipation
    vy: float = 0.0
    agility: float = 80.0
    power: float = 80.0
    currentSpeed: float = 0.0                # yards per second, ramps toward top

    @property
    def pos(self) -> Tuple[float, float]:
        return (self.x, self.y)

    @property
    def topSpeed(self) -> float:
        """Yards per second at full stride."""
        return _field.yardsPerRound(self.speed) / _field.ROUND_SECONDS

    def moveToward(self, target: Tuple[float, float], fraction: float = 1.0) -> float:
        """Step toward a point, accelerating and paying for any change of direction.

        ⚠️ HE DOES NOT START AT TOP SPEED and he does not turn for free. Both were true
        before: every actor moved a flat `yardsPerRound(speed)` from a standstill and could
        reverse direction at full stride.
        """
        import math as _m
        dx, dy = target[0] - self.x, target[1] - self.y
        d = (dx * dx + dy * dy) ** 0.5
        if d <= 1e-9:
            self.vx = self.vy = 0.0
            return 0.0
        # What the turn costs: the angle between where he was going and where he now must.
        seconds = _field.ROUND_SECONDS * max(0.0, fraction)
        if self.currentSpeed > 0.1 and (abs(self.vx) > 1e-6 or abs(self.vy) > 1e-6):
            prev = _m.atan2(self.vy, self.vx)
            want = _m.atan2(dy, dx)
            turn = abs((want - prev + _m.pi) % (2 * _m.pi) - _m.pi)
            self.currentSpeed *= speedKeptThroughTurn(self.agility, turn)
            # ⚠️ The plant costs him part of the tick, so there is less of it left to run
            # AND less of it left to re-accelerate in. This is what makes the speed penalty
            # survive long enough to be measured.
            seconds = max(0.0, seconds - secondsLostToTurn(self.agility, turn))
        accel = accelerationOf(self.agility, self.power)
        self.currentSpeed = min(self.topSpeed, self.currentSpeed + accel * seconds)
        step = self.currentSpeed * seconds
        move = min(step, d)
        ox, oy = self.x, self.y
        self.x += dx / d * move
        self.y += dy / d * move
        self.vx, self.vy = self.x - ox, self.y - oy
        return move


@dataclass
class Zone:
    """An area a defender is responsible for, rather than a man.

    ⚠️ A ZONE IS A PLACE THAT BECOMES A PERSON. The defender plays the landmark until
    somebody enters, then plays the man — which is the whole behavioural difference from
    man coverage and the reason this needs a field to exist at all.
    """
    x: float
    y: float
    radius: float = 8.0
    label: str = ''

    def contains(self, pos: Tuple[float, float]) -> bool:
        return _field.distance((self.x, self.y), pos) <= self.radius

    @property
    def landmark(self) -> Tuple[float, float]:
        return (self.x, self.y)


def inBounds(pos: Tuple[float, float]) -> bool:
    """⚠️ Nothing went out of bounds before this layer — `FIELD_HALF_WIDTH` was defined and
    barely used, so a receiver could run the sideline at y = 40."""
    return abs(pos[1]) <= FIELD_HALF_WIDTH and OWN_GOAL <= pos[0] <= GOAL_LINE


def clampToField(pos: Tuple[float, float]) -> Tuple[float, float]:
    return (max(OWN_GOAL, min(GOAL_LINE, pos[0])),
            max(-FIELD_HALF_WIDTH, min(FIELD_HALF_WIDTH, pos[1])))


# ── alignment ────────────────────────────────────────────────────────────────
# ⚠️ NOBODY KNEW WHERE ANYONE STARTED. Every model so far began from a position handed to it
# — a receiver at his break, a rusher at an arc length, a defender at a separation — so a
# play had no beginning. Splits and depths are offsets from the line of scrimmage and the
# middle of the field, so one number moves the whole formation.
# ⚠️ How far off his man a defender plays, DOWNFIELD of him. Not zero: separation is
# measured from this gap, so merging the two bodies makes every throw look uncontested.
MAN_CUSHION_YARDS = 1.5

# ⚠️ HE HEDGES, HE DOES NOT COMMIT. Extrapolating his man's velocity in full made the
# defender over-run every break: a comeback route gained +9.19 yards of separation where
# real football gives 2-4, because he was sprinting to where a receiver running vertical
# WOULD be while the receiver had stopped. That is the man-coverage dilemma made literal —
# anticipating costs you the break, refusing to anticipate costs you the vertical — and the
# honest model is a partial commitment, not a full one.
# ⚠️ It is also what lets AGILITY matter. At full anticipation the over-run dominated
# everything and a 92-agility receiver beat a 74 corner by 1 yard more than an even
# matchup; the recovery is where quickness shows.
ANTICIPATION_FRACTION = 0.45

# ⚠️ A TICK IS TOO COARSE TO RESOLVE A BREAK, and that — not the turn cost — is what made a
# comeback gain nine yards. The defender reads his man's motion at the top of the tick and
# acts on it for the whole 0.75s, so a receiver who plants and reverses gets three quarters
# of a second entirely unopposed. A real defensive back reads a break in about two tenths.
#
# ⚠️ RAISING THE TURN COST DOES NOT FIX IT because BOTH men pay it — it is symmetric and
# creates no advantage. Measured, driving `TURN_SPEED_KEPT_AT_PIVOT` from 0.55 to 0.20 moved
# the break gain only 5.70 -> 4.85, while the anticipation fraction moved it 4.85 -> 8.55
# and traded vertical coverage against it the whole way.
#
# So the tick is split: he commits REACTION_SECONDS to what he last saw, then spends the
# rest of it on the truth. The receiver's advantage is exactly his reaction time, which is
# what it is on a real field.
REACTION_SECONDS = 0.22

OFFENSE_ALIGNMENT = {
    'qb':  (-1.5, 0.0),
    'rb':  (-4.5, 2.0),
    'wr1': (0.0, -18.0),
    'wr2': (0.0, 16.0),
    'te':  (0.0, -6.0),
}
DEFENSE_ALIGNMENT = {
    'de':  (1.5, -5.0),
    'lb':  (4.5, 2.0),
    'cb1': (6.0, -18.0),
    'cb2': (6.0, 16.0),
    's':   (12.0, 0.0),
}

# ⚠️ TECHNIQUE IS WHERE HE STANDS, and it was the missing half of the alignment. Every
# corner started six yards off, so an EVEN matchup held 4.5 yards of separation for the
# whole route and read as blown coverage on every snap — when it was simply a cushion
# nobody had chosen. `coverage.py` already distinguishes press from off and prices the jam
# accordingly; this is the same decision expressed on the field.
CORNER_DEPTH_BY_TECHNIQUE = {'press': 1.0, 'off': 6.0}


class FieldState:
    """Everyone's position, advanced a tick at a time."""

    def __init__(self, lineOfScrimmage: float = 25.0):
        self.los = float(lineOfScrimmage)
        self.tick = 0
        self.actors: Dict[str, Actor] = {}
        self.ballCarrier: Optional[str] = None
        self.ballInAir = False

    # ── setup ──
    def align(self, offenseSpeeds=None, defenseSpeeds=None, techniques=None, attrs=None):
        """Put both sides on the field at their alignment, relative to the LOS.

        `techniques` maps a corner slot to 'press' or 'off' and decides how far off he sets
        up — see `CORNER_DEPTH_BY_TECHNIQUE`.
        """
        offenseSpeeds = offenseSpeeds or {}
        defenseSpeeds = defenseSpeeds or {}
        techniques = techniques or {}
        attrs = attrs or {}
        for slot, (dx, dy) in OFFENSE_ALIGNMENT.items():
            a = attrs.get(slot, {})
            self.actors[slot] = Actor(slot, OFFENSE, self.los + dx, dy,
                                      speed=offenseSpeeds.get(slot, 80.0),
                                      agility=a.get('agility', 80.0),
                                      power=a.get('power', 80.0))
        for slot, (dx, dy) in DEFENSE_ALIGNMENT.items():
            if slot in techniques:
                dx = CORNER_DEPTH_BY_TECHNIQUE.get(techniques[slot], dx)
            a = attrs.get(slot, {})
            self.actors[slot] = Actor(slot, DEFENSE, self.los + dx, dy,
                                      speed=defenseSpeeds.get(slot, 80.0),
                                      agility=a.get('agility', 80.0),
                                      power=a.get('power', 80.0))
        self.ballCarrier = 'qb'
        self.actors['qb'].hasBall = True
        return self

    # ── queries ──
    def side(self, which: str) -> List[Actor]:
        return [a for a in self.actors.values() if a.side == which]

    def get(self, slot: str) -> Optional[Actor]:
        return self.actors.get(slot)

    def nearestTo(self, pos, side=None, exclude=()) -> Optional[Actor]:
        best, bestD = None, None
        for a in self.actors.values():
            if side and a.side != side:
                continue
            if a.slot in exclude:
                continue
            d = _field.distance(a.pos, pos)
            if bestD is None or d < bestD:
                best, bestD = a, d
        return best

    def threatsIn(self, zone: Zone, side: str = OFFENSE) -> List[Actor]:
        """Who has entered this area — the moment a zone stops being a place."""
        return [a for a in self.actors.values()
                if a.side == side and zone.contains(a.pos)]

    def yardsFromLos(self, slot: str) -> float:
        a = self.actors.get(slot)
        return (a.x - self.los) if a else 0.0

    # ── the tick ──
    def advance(self, targets: Dict[str, Tuple[float, float]] = None,
                fractions: Dict[str, float] = None):
        """Move everyone one tick toward wherever they are going.

        ⚠️ SIMULTANEOUS, and this is the turn economy's own rule: movement is free and
        resolves together, only ACTIONS interleave. If movement were taken on a player's
        turn then acting first would also mean MOVING first, so initiative and speed would
        compound and the field would be incoherent.

        ⚠️ AN ENGAGED PLAYER DOES NOT MOVE FREELY. A blocked rusher, a jammed receiver — the
        engagement is what holds him, and letting him drift toward his target anyway is how
        blocking silently stops mattering.
        """
        targets = targets or {}
        fractions = fractions or {}
        # ⚠️ EVERY TARGET IS READ OFF A FROZEN SNAPSHOT, then everyone moves. Mutating in
        # place inside the loop means an actor late in the dict chases where his man ENDED
        # UP this tick rather than where he was — he reads the future. Measured directly on
        # the first build: a corner in man coverage landed on the receiver's exact new
        # coordinates, which is not coverage, it is teleportation.
        before = {s: (a.x, a.y) for s, a in self.actors.items()}
        plan = {}
        for slot, a in self.actors.items():
            if a.engagedWith is not None:
                continue
            t = targets.get(slot) or self._defaultTarget(a, before)
            if t is not None:
                plan[slot] = t
        # ⚠️ THE TICK IS ONE BUDGET. A man defender spends REACTION_SECONDS on what he last
        # saw and the rest on the truth — but it is the SAME tick, not a second one. Giving
        # him a full move and then a corrective move on top handed him roughly 1.7 ticks of
        # travel, and a receiver with an 18-point speed advantage stopped being able to pull
        # away at all: separation pinned at 1.50 whatever the matchup.
        early = REACTION_SECONDS / _field.ROUND_SECONDS
        for slot, t in plan.items():
            a = self.actors[slot]
            share = fractions.get(slot, 1.0)
            if isinstance(a.assignment, str) and slot not in targets:
                share *= early
            a.moveToward(t, share)
            a.x, a.y = clampToField(a.pos)
        # ⚠️ THE LATE READ. Anyone covering a man now sees where that man actually went and
        # spends the rest of his tick on it. Without this the defender is a full tick behind
        # every change of direction, which is a quarter-second of real football stretched to
        # three quarters.
        rest = max(0.0, 1.0 - early)
        if rest > 0:
            for slot, a in self.actors.items():
                if a.engagedWith is not None or slot in targets:
                    continue
                if not isinstance(a.assignment, str) or a.assignment not in self.actors:
                    continue
                mark = self.actors[a.assignment]
                lateX = (mark.x + MAN_CUSHION_YARDS if mark.vx < -0.05
                         else max(a.x, mark.x + MAN_CUSHION_YARDS))
                a.moveToward((lateX, mark.y), rest)
                a.x, a.y = clampToField(a.pos)
        self.tick += 1
        return self

    def _defaultTarget(self, a: Actor, before=None) -> Optional[Tuple[float, float]]:
        """Where he goes if nobody said otherwise."""
        at = (lambda s: before[s]) if before else (lambda s: self.actors[s].pos)
        if isinstance(a.assignment, Zone):
            # ⚠️ THE ZONE BECOMES A MAN once somebody is in it. Until then he plays the spot.
            threats = [t for t in self.side(OFFENSE) if a.assignment.contains(at(t.slot))]
            if threats:
                deepest = max(threats, key=lambda t: at(t.slot)[0])
                dx, dy = at(deepest.slot)
                return (dx + deepest.vx, dy + deepest.vy)
            return a.assignment.landmark
        if isinstance(a.assignment, str):
            if a.assignment not in self.actors:
                return None
            # ⚠️ COVERING IS NOT OCCUPYING, AND IT IS NOT TRAILING EITHER. Steering at his
            # man's exact spot merges the two bodies. Steering BEHIND him — the first fix —
            # sent a corner aligned six yards downfield backwards THROUGH his receiver to
            # get behind him, which is not coverage, it is a collision. A defender in man
            # stays between his man and the end zone: his spot is a cushion DOWNFIELD, and
            # the cushion erodes on its own when the receiver is the faster man.
            mark = self.actors[a.assignment]
            mx, my = at(a.assignment)
            # ⚠️ HE COVERS WHERE THE MAN IS GOING, NOT WHERE HE WAS. Steering at the frozen
            # snapshot means reacting a full tick late, and against a receiver covering six
            # yards a tick that is a six-yard head start every beat — measured, an EVEN
            # matchup produced 4.5 yards of separation and held it, which reads as blown
            # coverage on every snap. Anticipation is the same idea `field.interceptTime`
            # already encodes for pursuit: play the destination.
            # ⚠️ HE NEVER GIVES UP DEPTH HE ALREADY HAS. The cushion is a MINIMUM, not a
            # position to hold: computing it absolutely made a corner aligned six yards off
            # sprint BACKWARDS to 1.5 yards on the first tick, so press and off coverage
            # produced identical separation (4.50 every tick, both techniques) and the
            # alignment meant nothing. Take the deeper of where he is and where the cushion
            # puts him.
            # ⚠️ AT THE SNAP HE HAS NO OBSERVED VELOCITY, so anticipation has nothing to
            # work with and the defender falls a full tick behind on the first beat — which
            # at six yards a tick he never recovers against an equal athlete. A defensive
            # back does not wait to be shown: he plays an expected VERTICAL release and
            # adjusts once the route declares. Without this, press coverage trailed 4.50
            # yards from the snap while off coverage sat glued at 0.04 — the two techniques
            # exactly inverted.
            vx = mark.vx if abs(mark.vx) > 1e-6 else _field.yardsPerRound(mark.speed)
            wantX = mx + vx * ANTICIPATION_FRACTION + MAN_CUSHION_YARDS
            # ⚠️ HOLD DEPTH ONLY WHILE HIS MAN IS RUNNING AWAY. "Never surrender depth" is
            # correct against a vertical release and exactly wrong against a comeback: the
            # receiver reverses and the defender, forbidden from following, stands there.
            # Measured, that pinned the break gain at +8.07 for EVERY agility pairing —
            # identical numbers across a 96-v-70 mismatch, which is the tell that a rule and
            # not a matchup was deciding it.
            if mark.vx < -0.05:
                return (wantX, my + mark.vy * ANTICIPATION_FRACTION)
            return (max(a.x, wantX), my + mark.vy * ANTICIPATION_FRACTION)
        if a.hasBall and a.side == OFFENSE:
            return (GOAL_LINE, a.y)          # a carrier runs for the line
        return None

    def snapshot(self) -> Dict[str, Tuple[float, float]]:
        return {s: (round(a.x, 2), round(a.y, 2)) for s, a in self.actors.items()}
