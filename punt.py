"""Punts on the physical field (2026-10-01).

⚠️ THE PUNT WAS NOT PLAYED. Light games put the receiving team on its own 20 (`light_game`), and the legacy engine
resolved a punt as a few random draws -- a distance band off the leg, a placement roll off accuracy, a return-yards
draw. Here the punter kicks a ball: his LEG sets how fast it comes off his foot, the kind of punt sets the angle it is
launched at -- which trades distance for hang time -- and his ACCURACY sets how far the ball strays from what he
meant, in length and in direction, and how often he shanks it (owner, 2026-10-01: *"the kicker actually performing the
punt, with leg strength and accuracy. there should be different kinds of punts, pure distance, high punts trying to
keep it from going into the endzone for a touchback, directional punts"*).

THE PLAY, in one field and one loop:
  * Formation: the long snapper over the ball, a guard and tackle each side of him and a wing outside those, the
    personal protector five yards back, the punter at `PUNTER_DEPTH`, and two gunners split wide. The receiving team
    holds up at the line, puts a vise on each gunner, and has the returner deep (`alignPunt`).
  * The snap is a ball in flight to the punter; he catches it, takes his steps and kicks (`SNAP_SECONDS`,
    `CATCH_TO_KICK_SECONDS`: NFL BDB 2022 operation times).
  * The kick is a `BallInAir` (`kickPunt`). ⚠️ POSSESSION CHANGES WHEN IT IS KICKED: the field turns round
    (`FieldState._rotateForPossession`) with the ball still flying, so everything after it -- coverage chasing, the
    return wall, the return, a muff -- runs on the machinery a turnover return already uses.
  * The returner reads it and makes a call (`Returner`): field it and run, signal for a fair catch, or let it go.
  * A ball nobody touches bounces and rolls by the punt's own rules: a kicking-team man who gets to it downs it, into
    the end zone is a touchback, and a ball at rest is dead where it lies (`_untouched`).

Reference: `tools/nfl_reference/bdb_punt.py` (2018-20, 5,991 punts).
"""
import math as _m
import os as _os

import field_state as FS

PUNTS_PHYSICAL = _os.environ.get('FLOOS_PUNTS_PHYSICAL', '1') not in ('0', 'False')

# ── the operation (NFL BDB 2022: snap p50 0.86 s, operation p50 2.13 s) ─────────────────────────────────────────────
PUNTER_DEPTH = 14.5              # yards behind the line the punter stands
SNAP_SECONDS = 0.86              # the long snap's flight
CATCH_TO_KICK_SECONDS = 1.27     # the punter's catch, his steps and the drop to his foot
PUNTER_STEP_YARDS = 1.5          # ...those steps
PUNT_CONTACT_Z = 0.8             # yards off the ground where the foot meets the ball

# ── the kick ────────────────────────────────────────────────────────────────────────────────────────────────────────
# ⚠️ THE LEG IS LAUNCH SPEED, THE KIND OF PUNT IS LAUNCH ANGLE. A ball's range goes as v^2 sin 2θ and its hang as
# v sin θ, so for one leg a flatter kick goes further and comes down sooner, and a steeper one hangs while coverage
# gets there -- which is the whole trade a punter makes. ⚠️ NO DRAG TERM, AND THE NFL SAYS NONE IS NEEDED: its
# median punt travels 46 yards from the line -- about 60 from the punter's foot -- with 4.4 s of hang, which is a plain
# ballistic kick at ~27 yd/s and ~60 degrees. A first version measured from the punter and carried a 30% drag cut; both
# were wrong together and the kicks came up 14 yards short of the line-of-scrimmage figure (BDB `kickLength`).
PUNT_SPEED_FLOOR = 24.5          # yards per second off the foot at leg strength 50
PUNT_SPEED_CEIL = 30.5           # ...and at 100
# ⚠️ THE POOCH IS SHORT, NOT HIGH (owner, 2026-10-01: *"the high punts dont feel right. they seem to go so high and
# not travel very far"*). It went up at 70 degrees and hung 5.1 s. NFL BDB 2022 says the end-over-end "Aussie" punt --
# the one punters use to keep it out of the end zone, 30% of all punts -- travels 40 yards against a spiral's 48 and
# hangs 4.31 s against 4.46: LESS, not more. What keeps it out is less leg and the coverage getting there to fair-catch
# or down it (39% and 21% of them); it does not even bounce back much more often (24% of its bounces, spirals 21%).
PUNT_ANGLE = {'distance': 52.0, 'standard': 58.0, 'directional': 58.0, 'pooch': 62.0, 'coffin': 60.0}
# ⚠️ HIS SKILLS (`skills.CATALOGUE`, kickers' abilities): `hang_time` puts it UP -- more fair catches and muffs, less
# return -- and `knuckleball` makes it hard to HANDLE without hanging it, so it buys muffs alone.
PUNT_HANG_TIME_DEGREES = 4.0     # how much higher a hang-time punter launches every punt
PUNT_KNUCKLEBALL_MUFF = 1.7      # a knuckleball's muff odds, as a multiple (legacy `PUNT_KNUCKLEBALL_MUFF_MULT`)
PUNT_DIRECTIONAL_SPEED = 0.97    # aiming it at a number costs a little of the leg
# what accuracy controls: how far the contact strays, in speed, in angle and in direction
PUNT_SPEED_ERR = (0.6, 2.2)      # yd/s of speed error, sd: at accuracy 100, and at 60
PUNT_ANGLE_ERR = (1.5, 4.5)      # degrees of launch-angle error, sd
PUNT_DIRECTION_ERR = (2.0, 7.0)  # degrees of direction error, sd
# the shank: the ball comes off the side of his foot (legacy rate, anchored on real sub-30-yard punts)
PUNT_SHANK_BASE = 0.038
PUNT_SHANK_ACC_K = 0.050
PUNT_SHANK_SPEED = (0.50, 0.75)  # the share of his speed a shank keeps
PUNT_SHANK_DIRECTION = 18.0      # degrees of extra direction error, sd

# ── which punt ──────────────────────────────────────────────────────────────────────────────────────────────────────
PUNT_DISTANCE_YTE = 65           # this far from their goal, he just kicks it as far as he can
PUNT_POOCH_ZONE = 10             # a full kick that would land inside their 10 is a pooch instead...
PUNT_POOCH_LAND_KEEP = (-0.25, 0.75)   # the share of its forward speed an end-over-end ball keeps as it lands
PUNT_POOCH_TARGET = 13           # ...taking something off it to come down at their 13: short of the 10, so the miss
                                 # that carries and the forward bounce both stay out of the end zone
PUNT_COFFIN_TARGET = 6           # the coffin corner: out of bounds this far from their goal
PUNT_COFFIN_ELECT = (0.10, 0.45) # base willingness, and how much flair adds (legacy chooser)
PUNT_DANGER_BURST = 82.0         # a returner this explosive gets kicked away from: a directional punt
PUNT_DIRECTIONAL_NUMBERS = 8.0   # a directional punt is aimed this far inside the sideline: the numbers

# ── the return team ─────────────────────────────────────────────────────────────────────────────────────────────────
PR_DEPTH = 40.0                  # how deep the returner sets, from the line
PR_MIN_FROM_GOAL = 10.0          # ...but never deeper than his own 10
PR_CATCH_Z = 1.2                 # he catches it at his chest
PR_DECIDE_SECONDS = 1.2          # he makes his call this long before it comes down
PR_LET_INSIDE = 10.0             # inside his own 10 he lets it go: it may reach the end zone
PR_FAIR_YARDS = (2.0, 6.5)       # coverage this close when it comes down means a fair catch: a bold man, a careful one
PR_REACH_SLACK = 0.6             # how far off the ball he can be at the catch and still field it, past his standing reach
# a muff: legacy rates (BDB 2022: 2.6% of punts end muffed), on the man's hands and the ball's hang
PR_MUFF_BASE = 0.012
PR_MUFF_HANDS = 0.035            # added at hands 60, nothing at 100
PR_MUFF_HANG = 0.020             # per second of hang past 4.0
PR_MUFF_TRAFFIC = 0.020          # a gunner on him as it comes down
# ── coverage ────────────────────────────────────────────────────────────────────────────────────────────────────────
COVER_CUSHION = 3.0              # coverage breaks down this far short of a returner about to catch it
COVER_FAIR_CUSHION = 2.0         # ...and holds off a fair catch by this much
COVER_DOWN_SIDE = 2.0            # a ball nobody will field: get this far past where it lands, on the goal-line side
COVER_UNDER_IT = 3.0             # a returner this close to where it comes down is set under it
COVER_LANE_SQUEEZE = 0.55        # how much of his lane spacing a cover man keeps as he converges
GUNNER_LANE = 1.5                # gunners come down on either shoulder of the returner
GUNNER_STEM = 0.4                # ...keeping this many yards of width per yard still to go: vertical first, then in
# ⚠️ A RELEASE IN SPACE, NOT A REP IN A PHONE BOOTH. The pass rush's contest scale is anchored on linemen beaten 4% of
# reps, which held a gunner on his vise for a median 2.6 s and up to 5 while the pair drifted sideways. A gunner works
# his release down the sideline against one man in space: an even matchup gets off in about this long on average, and
# his escape drive and speed against the vise's hold move it (`FieldState._rushMoveWins`). Designed, not measured.
GUNNER_RELEASE_SECONDS = 1.2
PUNTER_SAFETY_YARDS = 15.0       # the punter trails the coverage as the last man
UNTOUCHED_MAX_SECONDS = 8.0      # a guard on the rolling ball, not a rule


def _share(v, lo=60.0, hi=100.0):
    return max(0.0, min(1.0, (float(v) - lo) / (hi - lo)))


def _lerp(pair, t):
    return pair[0] + (pair[1] - pair[0]) * t


# ── the kick ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def kickSpeed(punter) -> float:
    """How fast his best kick comes off his foot, in yards per second: his leg."""
    return _lerp((PUNT_SPEED_FLOOR, PUNT_SPEED_CEIL), _share(getattr(punter, 'legStrength', 75.0), 50.0, 100.0))


def puntRange(v: float, angle: float) -> float:
    return v * v * _m.sin(2.0 * _m.radians(angle)) / FS.GRAVITY_YPSS


def puntHang(v: float, angle: float) -> float:
    vz = v * _m.sin(_m.radians(angle))
    return (vz + _m.sqrt(vz * vz + 2.0 * FS.GRAVITY_YPSS * PUNT_CONTACT_Z)) / FS.GRAVITY_YPSS


def speedFor(distance: float, angle: float) -> float:
    """The speed that carries a kick `distance` yards at `angle`."""
    return _m.sqrt(max(0.0, distance) * FS.GRAVITY_YPSS / _m.sin(2.0 * _m.radians(angle)))


def choosePunt(field, punter, returner, rng):
    """What kind of punt, and where he aims it: (kind, aimX, aimY), in the return team's frame.

    The field decides most of it: from deep in his own end he kicks it as far as he can; when his full kick would
    carry inside their 10 he pooches it, taking something off it, or -- if it is in his game and in his nature -- goes for
    the coffin corner; and in between he kicks away from a returner worth kicking away from."""
    px = punter.x
    yte = field.los - FS.OWN_GOAL
    # the kick he would otherwise hit from here -- a boomer from deep, a standard one nearer -- and whether it carries
    full = puntRange(kickSpeed(punter), PUNT_ANGLE['distance' if yte >= PUNT_DISTANCE_YTE else 'standard'])
    lo, hi = FS.sidelines(field)
    toBoundary = 1.0 if (getattr(field, 'hashY', 0.0) or 0.0) >= 0.0 else -1.0
    if px - full <= FS.OWN_GOAL + PUNT_POOCH_ZONE:
        if 'coffin_corner' in (getattr(punter, 'skills', None) or ()):
            if rng.random() < PUNT_COFFIN_ELECT[0] + PUNT_COFFIN_ELECT[1] * FS.flairOf(punter):
                edge = hi if toBoundary > 0 else lo
                return 'coffin', FS.OWN_GOAL + PUNT_COFFIN_TARGET, edge + toBoundary * 1.0
        return 'pooch', FS.OWN_GOAL + PUNT_POOCH_TARGET, 0.0
    if yte >= PUNT_DISTANCE_YTE:
        return 'distance', None, 0.0
    if returner is not None and FS.burstRating(returner.agility, returner.power) >= PUNT_DANGER_BURST:
        edge = hi if toBoundary > 0 else lo
        return 'directional', None, edge - toBoundary * PUNT_DIRECTIONAL_NUMBERS
    return 'standard', None, 0.0


def kickPunt(field, punter, kind, aimX, aimY, rng):
    """He kicks it. Returns (BallInAir, details), in the return team's frame (`resolvePunt`)."""
    acc = _share(getattr(punter, 'accuracy', 80.0))
    angle = PUNT_ANGLE[kind] + (PUNT_HANG_TIME_DEGREES if 'hang_time' in (getattr(punter, 'skills', None) or ()) else 0.0)
    vmax = kickSpeed(punter)
    if aimX is not None:
        v = min(vmax, speedFor(_m.hypot(aimX - punter.x, aimY - punter.y), angle))
    else:
        v = vmax * (PUNT_DIRECTIONAL_SPEED if kind == 'directional' else 1.0)
    reach = puntRange(v, angle)
    # toward the return team's goal, which is -x in their frame (`resolvePunt`)
    aimDir = _m.atan2(aimY - punter.y, (aimX - punter.x) if aimX is not None else -reach)
    shank = rng.random() < max(0.004, PUNT_SHANK_BASE - PUNT_SHANK_ACC_K * (acc * 2.0 - 1.0))
    v = max(8.0, v + rng.gauss(0.0, _lerp((PUNT_SPEED_ERR[1], PUNT_SPEED_ERR[0]), acc)))
    angle = angle + rng.gauss(0.0, _lerp((PUNT_ANGLE_ERR[1], PUNT_ANGLE_ERR[0]), acc))
    direction = aimDir + _m.radians(rng.gauss(0.0, _lerp((PUNT_DIRECTION_ERR[1], PUNT_DIRECTION_ERR[0]), acc)))
    if shank:
        v *= PUNT_SHANK_SPEED[0] + (PUNT_SHANK_SPEED[1] - PUNT_SHANK_SPEED[0]) * rng.random()
        direction += _m.radians(rng.gauss(0.0, PUNT_SHANK_DIRECTION))
    dist, hang = puntRange(v, angle), puntHang(v, angle)
    at = (punter.x + dist * _m.cos(direction), punter.y + dist * _m.sin(direction))
    ball = FS.BallInAir(frm=punter.slot, to='pr', at=at, seconds=hang, z=0.0,
                        origin=(punter.x, punter.y), z0=PUNT_CONTACT_Z, total=hang)
    # gross is measured as the NFL measures it: from the line of scrimmage to where it came down
    return ball, {'kind': kind, 'shank': shank, 'gross': field.los - at[0], 'fromFoot': dist, 'hang': hang,
                  'speed': v, 'angle': angle}


def catchMoment(ball) -> float:
    """Seconds after the kick at which it comes down through chest height."""
    vz0 = ball._vz0()
    g = FS.GRAVITY_YPSS
    disc = vz0 * vz0 + 2.0 * g * (ball.z0 - PR_CATCH_Z)
    if disc < 0.0:
        return ball.total
    return min(ball.total, (vz0 + _m.sqrt(disc)) / g)


# ── who does what ────────────────────────────────────────────────────────────────────────────────────────────────────
class Hold(FS.Objective):
    """Hold the spot: a protector before the kick, a man holding up at the line."""
    def __init__(self, name='protect'):
        self.name = name

    def intent(self, a, field):
        return self.name


class Punter(FS.Objective):
    """Catch the snap, take his steps; once it is gone he is the last man back."""
    def intent(self, a, field):
        return 'punt'

    def target(self, a, field, at):
        real = getattr(field, 'field', field)
        if real.ballCarrier == a.slot:
            return (real.los + PUNTER_DEPTH - PUNTER_STEP_YARDS, a.y)
        return None


class HoldUp(FS.LeadBlock):
    """Before the kick: jam the man across from him so the coverage leaves late."""
    looksLike: str = 'LeadBlock'

    def __init__(self, man, gapY=0.0):
        super().__init__(gapY=gapY)
        self.stalk = man

    def intent(self, a, field):
        return 'hold up'


# ⚠️ A VISE RIDES HIS GUNNER, HE DOES NOT HOLD HIM (owner, 2026-10-01: *"the gunners do seem to be held up too long"*).
# Blocked as a lineman blocks -- an engagement that holds the pair where they meet until the gunner wins a release -- the
# gunner stood at the line: 0.5 / 2.2 / 6.7 / 12.9 yards downfield at 1-4 s after the snap. NFL BDB 2022 (2018, 4,161
# gunners): 1.1 / 5.6 / 12.5 / 20.5. And the NFL gunner is past his vise LATER than ours was (median 3.5 s against 1.5) --
# because the vise does not stop him, he runs WITH him: a jam at the line, then a step in front and inside, at his
# speed, giving ground downfield and walling him toward the sideline. So the vise shadows and the contact is the
# bodies' (`BODY_COLLISIONS`): the gunner has to get round him. Once the gunner is by, the vise blocks for the return.
VISE_FRONT = 1.2                 # yards in front of his gunner (downfield) he rides
VISE_INSIDE = 0.8                # ...and this far inside him, walling him to the sideline


class ViseRide(FS.Objective):
    """Jam the gunner and run with him: a step in front and inside, at his speed, until he is by."""
    looksLike: str = 'LeadBlock'

    def __init__(self, man):
        self.man = man
        self.beaten = False

    def intent(self, a, field):
        return 'beaten' if self.beaten else 'vise'

    def target(self, a, field, at):
        g = field.get(self.man)
        if g is None:
            return None
        # downfield for the gunner is -x in this frame (`resolvePunt`); inside is toward the middle of the field
        if g.x < a.x - 1.0:
            self.beaten = True
        inside = -1.0 if g.y > 0.0 else 1.0
        lead = max(0.0, getattr(g, 'currentSpeed', 0.0)) * 0.25     # where he will be a beat from now
        return (g.x - VISE_FRONT - lead, g.y + inside * VISE_INSIDE)


class ViseBlock(FS.ReturnBlock):
    """After the kick: block his gunner all the way down, then whoever comes for the returner."""
    def __init__(self, man, gapY=0.0):
        super().__init__(gapY=gapY)
        self.man = man
        self.stalk = man

    def _eligible(self, a, field, c, hx, hy, p, taken):
        if p is not None and p.slot == self.man and getattr(p, 'downFor', 0.0) <= 0.0 \
                and (p.engagedWith in (None, a.slot)):
            return True
        return super()._eligible(a, field, c, hx, hy, p, taken)


class Returner(FS.Objective):
    """Read the kick and make the call: field it and run, signal a fair catch, or let it go."""
    def __init__(self):
        self.call = None                     # 'catch' | 'fair' | 'let'

    def intent(self, a, field):
        return {'catch': 'fielding it', 'fair': 'fair catch', 'let': 'letting it go'}.get(self.call, 'tracking')

    def decide(self, a, field):
        """His call, once, `PR_DECIDE_SECONDS` before it comes down."""
        b = field.ball
        tc = catchMoment(b)
        left = tc - b.flown()
        cx, cy, _cz = b.posAt(tc)
        # inside his own 10 it may carry into the end zone: let it go
        if cx <= FS.OWN_GOAL + PR_LET_INSIDE:
            self.call = 'let'
            return
        # he cannot get there: it will come down without him
        if _m.hypot(cx - a.x, cy - a.y) - FS.standingCatchReach(a) > a.topSpeed * max(0.0, left) + PR_REACH_SLACK:
            self.call = 'let'
            return
        # how close the coverage will be when it comes down: a bold man fields it tighter, a careful one waves it off
        near = 99.0
        for d in field.side(FS.DEFENSE):
            if d.downFor > 0.0 or d.engagedWith is not None:
                continue
            near = min(near, _m.hypot(d.x - cx, d.y - cy) - d.topSpeed * max(0.0, left))
        bold = 0.5 * FS.flairOf(a) + 0.5 * FS.recklessOf(a)
        self.call = 'fair' if near <= _lerp((PR_FAIR_YARDS[1], PR_FAIR_YARDS[0]), bold) else 'catch'

    def target(self, a, field, at):
        real = getattr(field, 'field', field)
        b = real.ball
        if b is None or b.to != a.slot:
            return None
        tc = catchMoment(b)
        cx, cy, _ = b.posAt(tc)
        if self.call is None and tc - b.flown() <= PR_DECIDE_SECONDS:
            self.decide(a, real)
        if self.call == 'let':
            # out of its way, and out of the coverage's
            side = 1.0 if a.y >= cy else -1.0
            return (cx + 2.0, cy + side * 4.0)
        return (cx, cy)


class CoverKick(FS.Objective):
    """Get down the field in a lane and keep the returner in front of you; down a ball nobody has touched."""
    releases = True                                   # he works moves to get off a block (`_rushMoveWins`)
    releaseRate = 1.0 / GUNNER_RELEASE_SECONDS

    def __init__(self, laneOffset=0.0, gunner=False):
        self.laneOffset = laneOffset
        self.gunner = gunner
        self._pursue = None

    @staticmethod
    def _theirs(a, real):
        c = real.get(real.ballCarrier) if real.ballCarrier else None
        return c is not None and c.side != a.side

    def intent(self, a, field):
        real = getattr(field, 'field', field)
        if self._theirs(a, real):
            return 'pursue'
        if getattr(real, 'looseBall', None) is not None:
            return 'down it' if getattr(real, 'untouchedKick', False) else 'loose ball'
        return 'gunner' if self.gunner else 'cover'

    def target(self, a, field, at):
        real = getattr(field, 'field', field)
        if self._theirs(a, real):
            if self._pursue is None:
                self._pursue = FS.PursueBall()
            return self._pursue.target(a, field, at)
        if getattr(real, 'looseBall', None) is not None:
            return FS.ChaseLooseBall().target(a, field, at)
        b = real.ball
        if b is not None and b.to != 'pr':
            b = None                                  # the snap: the kick is not away yet
        if b is None:
            r = real.get('pr')
            if r is None:
                return None
            if self.gunner:
                wide = max(GUNNER_LANE, min(abs(a.y - r.y), abs(a.x - r.x) * GUNNER_STEM))
                return (r.x + COVER_CUSHION, r.y + _m.copysign(wide, self.laneOffset))
            return (r.x + COVER_CUSHION, r.y + self.laneOffset)
        if b is None:
            return None
        r = real.get('pr')
        job = getattr(r, 'objective', None) if r is not None else None
        call = getattr(job, 'call', None)
        # ⚠️ HE RUNS TO WHERE IT IS COMING DOWN, NOT TO WHERE THE RETURNER IS STANDING. Aimed at the returner until his
        # call, the coverage converged on a man who was not going to field it, and was a median 12.9 yards from a
        # punt as it landed (NFL 4.4): every pooch rolled in untouched. He breaks down on the returner only once the
        # returner is set under it.
        cx, cy, _cz = b.posAt(catchMoment(b))
        under = r is not None and _m.hypot(r.x - cx, r.y - cy) <= COVER_UNDER_IT
        if r is not None and (call in ('catch', 'fair') or (call is None and under)):
            ax, ay = r.x, r.y
            cushion = COVER_FAIR_CUSHION if call == 'fair' else COVER_CUSHION
        elif call is None and b.at[0] > FS.OWN_GOAL + PR_LET_INSIDE:
            ax, ay = b.at
            cushion = COVER_CUSHION
        else:
            # ⚠️ A BALL HE LETS GO IS ONE TO DOWN: get to the goal-line side of where it lands and catch it on the
            # bounce. Breaking down short of it, as for a returner, left every pooch rolling into the end zone.
            ax, ay = b.at
            cushion = -COVER_DOWN_SIDE
            if ax + cushion < FS.OWN_GOAL + 1.0:
                cushion = FS.OWN_GOAL + 1.0 - ax
        if self.gunner:
            # ⚠️ A GUNNER RUNS A STEM, NOT A BEELINE: down the sideline while the ball is far, then bending in. Aimed
            # at the returner from the snap he spent a third of every stride going sideways. He keeps as much of his
            # width as the distance left allows (`GUNNER_STEM`) and ends on the returner's shoulder.
            side = _m.copysign(1.0, self.laneOffset)
            wide = max(GUNNER_LANE, min(abs(a.y - ay), abs(a.x - ax) * GUNNER_STEM))
            lane = side * wide
        else:
            lane = self.laneOffset * COVER_LANE_SQUEEZE * min(1.0, _m.hypot(a.x - ax, a.y - ay) / 25.0)
        # coverage comes from the +x side in this frame: break down between the returner and the line
        return (ax + cushion, ay + lane)


class PuntSafety(FS.Objective):
    """The punter, once it is gone: trail the coverage as the last man, then take an angle on the return."""
    def __init__(self):
        self._pursue = None

    def intent(self, a, field):
        return 'safety'

    def target(self, a, field, at):
        real = getattr(field, 'field', field)
        if real.ballCarrier:
            if self._pursue is None:
                self._pursue = FS.PursueBall()
            return self._pursue.target(a, field, at)
        b = real.ball
        anchor = b.at if b is not None else (getattr(real, 'looseBall', None) and real.looseBall.pos)
        if not anchor:
            return None
        return (anchor[0] + PUNTER_SAFETY_YARDS, anchor[1] * 0.5)


# ── the formation ────────────────────────────────────────────────────────────────────────────────────────────────────
KICK_SPOTS = {'ls': (-0.5, 0.0), 'pg1': (-0.6, -1.3), 'pg2': (-0.6, 1.3), 'pt1': (-0.7, -2.6), 'pt2': (-0.7, 2.6),
              'pw1': (-1.5, -3.8), 'pw2': (-1.5, 3.8), 'pp': (-5.5, 0.7), 'p': (-PUNTER_DEPTH, 0.0),
              'g1': (-0.5, -20.0), 'g2': (-0.5, 20.0)}
RETURN_SPOTS = {'f1': (1.0, -5.0), 'f2': (1.0, -3.0), 'f3': (1.0, -1.0), 'f4': (1.0, 1.0), 'f5': (1.0, 3.0),
                'f6': (1.0, 5.0), 'f7': (4.5, -2.5), 'f8': (4.5, 2.5), 'v1': (1.5, -18.5), 'v2': (1.5, 18.5)}
NAMED = ('qb', 'rb', 'wr1', 'wr2', 'te')


def alignPunt(field, kicking, receiving):
    """Both units on the field. `kicking`/`receiving`: {'attrs': {slot: attrs}, 'speeds': {slot: speed},
    'nameless': [attrs, ...], 'skills': set} with slots qb rb wr1 wr2 te k. Returns {fieldSlot: rosterSlot}."""
    roles = {}
    ka, ks = kicking.get('attrs', {}), kicking.get('speeds', {})
    ra, rs = receiving.get('attrs', {}), receiving.get('speeds', {})
    fast = sorted(NAMED, key=lambda s: -float(ks.get(s, 80.0)))
    place = {'p': 'k', 'g1': fast[0], 'g2': fast[1], 'pp': fast[2], 'pw1': fast[3], 'pw2': fast[4]}
    nameless = list(kicking.get('nameless') or [])
    for i, slot in enumerate(('ls', 'pg1', 'pg2', 'pt1', 'pt2')):
        place[slot] = None
    for slot, (dx, dy) in KICK_SPOTS.items():
        who = place[slot]
        a = ka.get(who, {}) if who else (nameless.pop(0) if nameless else {})
        field.addActor(slot, FS.DEFENSE, field.los - dx, -dy, a,
                       ks.get(who, a.get('speed', 80.0)) if who else a.get('speed', 80.0))
        roles[slot] = who
    punter = field.get('p')
    k = ka.get('k', {})
    punter.legStrength = float(k.get('legStrength', 75.0))
    punter.accuracy = float(k.get('accuracy', 80.0))
    punter.skills = set(kicking.get('skills') or ())
    # the returner: the most explosive of the two receivers and the back (the legacy rule)
    ret = max(('wr1', 'wr2', 'rb'), key=lambda s: FS.burstRating(ra.get(s, {}).get('agility', 80.0),
                                                                  ra.get(s, {}).get('power', 80.0)))
    rest = sorted((s for s in NAMED + ('k',) if s != ret), key=lambda s: -float(rs.get(s, 80.0)))
    rplace = {'v1': rest[0], 'v2': rest[1], 'f3': rest[2], 'f4': rest[3], 'f7': rest[4]}
    rnameless = list(receiving.get('nameless') or [])
    for slot, (dx, dy) in RETURN_SPOTS.items():
        who = rplace.get(slot)
        a = ra.get(who, {}) if who else (rnameless.pop(0) if rnameless else {})
        field.addActor(slot, FS.OFFENSE, field.los - dx, -dy, a,
                       rs.get(who, a.get('speed', 80.0)) if who else a.get('speed', 80.0))
        roles[slot] = who
    prX = max(field.los - PR_DEPTH, FS.OWN_GOAL + PR_MIN_FROM_GOAL)
    field.addActor('pr', FS.OFFENSE, prX, 0.0, ra.get(ret, {}), rs.get(ret, 80.0))
    roles['pr'] = ret
    for a in field.actors.values():
        a.fx, a.fy = (1.0, 0.0) if a.side == FS.OFFENSE else (-1.0, 0.0)
    # the jobs before the kick
    for slot in ('ls', 'pg1', 'pg2', 'pt1', 'pt2', 'pw1', 'pw2', 'pp'):
        field.get(slot).objective = Hold('protect')
    punter.objective = Punter()
    field.get('g1').objective = CoverKick(-1.0, gunner=True)
    field.get('g2').objective = CoverKick(1.0, gunner=True)
    # the front jams the man across from it (the nearest protector); the vises take the gunners
    protectors = [field.get(s) for s in ('ls', 'pg1', 'pg2', 'pt1', 'pt2', 'pw1', 'pw2', 'pp')]
    for slot in ('f1', 'f2', 'f3', 'f4', 'f5', 'f6', 'f7', 'f8'):
        f = field.get(slot)
        man = min(protectors, key=lambda d: abs(d.y - f.y) + 0.3 * abs(d.x - f.x))
        f.objective = HoldUp(man.slot, gapY=f.y)
    field.get('v1').objective = ViseRide('g1')
    field.get('v2').objective = ViseRide('g2')
    field.get('pr').objective = Returner()
    field.returner = 'pr'
    field.roles = roles
    field.giveBall('ls')
    return roles


def _afterKickJobs(field, kickY):
    """The kick is away: the jams let go and the front peels back to wall for the returner; the protectors cover."""
    for slot, a in field.actors.items():
        if a.side == FS.OFFENSE:
            if slot.startswith('f'):
                other = field.get(a.engagedWith) if a.engagedWith else None
                if other is not None and other.engagedWith == slot:
                    other.engagedWith = None
                a.engagedWith, a.engagedSeconds = None, 0.0
                a.objective = FS.ReturnBlock(gapY=a.y)
        else:
            if slot == 'p':
                a.objective = PuntSafety()
            elif slot not in ('g1', 'g2'):
                a.objective = CoverKick(a.y - kickY)


def _muffs(pr, ball, field, rng, knuckle=False, fair=False) -> bool:
    hands = _share(getattr(pr, 'hands', 80.0))
    # a man on him as it comes down is what rattles a returner who means to run; a fair catch cannot be touched
    traffic = not fair and any(d.downFor <= 0.0 and _m.hypot(d.x - pr.x, d.y - pr.y) <= 2.0
                               for d in field.side(FS.DEFENSE))
    p = (PR_MUFF_BASE + PR_MUFF_HANDS * (1.0 - hands) + PR_MUFF_HANG * max(0.0, ball.total - 4.0)
         + (PR_MUFF_TRAFFIC if traffic else 0.0))
    return rng.random() < p * (PUNT_KNUCKLEBALL_MUFF if knuckle else 1.0)


def _untouched(field, rng, dt):
    """One step of a punt on the ground that nobody on the return team has touched: (ending, slot) or None."""
    b = field.looseBall
    rnd = FS.sideRandom(field, 'puntroll', round(field.clock, 4))
    b.advance(dt, rnd if rnd is not None else rng)
    if b.x <= FS.OWN_GOAL:
        return ('touchback', None)
    if not FS.inBounds(b.pos, field):
        return ('out of bounds', None)
    if b.z <= FS.RECOVER_HEIGHT:
        for d in field.side(FS.DEFENSE):
            if d.downFor <= 0.0 and _m.hypot(d.x - b.x, d.y - b.y) <= FS.RECOVER_REACH:
                return ('downed', d.slot)
    if b.z <= 0.0 and _m.hypot(b.vx, b.vy) < 0.3:
        return ('dead', None)
    return None


def resolvePunt(kicking, receiving, rng, los=30.0, hashY=0.0, recorder=None, observer=None):
    """A punt from snap to whistle. Positions in the result are in the KICKING team's frame."""
    import initiative as I
    # ⚠️ IN THE RETURN TEAM'S FRAME FROM THE SNAP. The block engine has the offense take hold and the defense shed:
    # on a punt the side BLOCKING is the return team -- the jams, the vises, the wall -- and the side getting off
    # blocks and running to the ball is the kicking team, so they are the offense and the defense here. Results
    # come back in the kicking team's frame through `realX`, exactly as a turnover return's do.
    field = FS.FieldState(lineOfScrimmage=FS.GOAL_LINE + FS.OWN_GOAL - los, rng=rng, hashY=-hashY)
    field.flipped = True
    field.kickPlay = True
    roles = alignPunt(field, kicking, receiving)
    field.moveLog = []
    out = {'outcome': None, 'roles': roles, 'returner': roles.get('pr')}
    ls, p = field.get('ls'), field.get('p')
    # the snap
    field.giveBall(None)
    field.ball = FS.BallInAir(frm='ls', to='p', at=(p.x, p.y), seconds=SNAP_SECONDS, z=1.1,
                              origin=(ls.x, ls.y), z0=0.4, total=SNAP_SECONDS)
    start = field.clock
    while field.ball is not None and field.ball.seconds > 1e-9:
        field.step(min(FS.STEP_SECONDS, field.ball.seconds))
    field.ball = None
    field.giveBall('p')
    kickAt = field.clock + CATCH_TO_KICK_SECONDS
    while field.clock < kickAt - 1e-9:
        field.step(min(FS.STEP_SECONDS, kickAt - field.clock))
    # the kick
    kind, aimX, aimY = choosePunt(field, p, field.get('pr'), rng)
    ball, kick = kickPunt(field, p, kind, aimX, aimY, rng)
    out.update(puntType=kind, shank=kick['shank'], hang=round(kick['hang'], 2), gross=round(kick['gross'], 1),
               kickSpeed=round(kick['speed'], 1), operation=round(field.clock - start, 2))
    field.moveLog.append(('p', None, 'shank' if kick['shank'] else 'punt ' + kind))
    field.giveBall(None)
    field.ball = ball
    _afterKickJobs(field, p.y)
    landing = ball.at
    out['landingReal'] = round(field.realX(landing[0]), 1)
    # the flight: he fields it, fair-catches it, or it comes down
    pr = field.get('pr')
    tc = catchMoment(ball)
    caught = None
    while field.ball is not None:
        toCatch = tc - field.ball.flown()
        step = FS.STEP_SECONDS if toCatch <= 1e-9 else min(FS.STEP_SECONDS, toCatch)
        step = min(step, max(1e-6, field.ball.seconds))
        field.step(step)
        call = getattr(pr.objective, 'call', None)
        if abs(tc - field.ball.flown()) <= 1e-6 and call in ('catch', 'fair'):
            bx, by, _bz = field.ball.posAt(tc)
            if _m.hypot(pr.x - bx, pr.y - by) <= FS.standingCatchReach(pr) + PR_REACH_SLACK:
                out['coverAtCatch'] = round(min((_m.hypot(d.x - pr.x, d.y - pr.y) for d in field.side(FS.DEFENSE)
                                                 if d.downFor <= 0.0), default=99.0), 1)
                caught = 'muff' if _muffs(pr, field.ball, field, rng, knuckle='knuckleball' in (p.skills or ()),
                                          fair=call == 'fair') else call
                pr.x, pr.y = bx, by
                break
        if field.ball.seconds <= 1e-9:
            break
    b = field.ball
    remaining = 22.5
    if caught in ('catch', 'fair'):
        field.ball = None
        spot = pr.x
        field.moveLog.append(('pr', None, 'fair catch' if caught == 'fair' else 'fields it'))
        if caught == 'fair':
            out.update(outcome='fair catch', spotReal=round(field.realX(spot), 1), returnYards=0.0)
        else:
            field.los = pr.x - FS.RUN_THROUGH_YARDS
            field.giveBall('pr')
            field.assignCarryObjectives('pr', returning=True)
            carried = I.carryUntilDown(field, 'pr', rng, maxSeconds=remaining, recorder=recorder,
                                       startX=pr.x, startEvent='catch')
            out.update(outcome='return', returnYards=round(float(carried['yards']), 1),
                       spotReal=carried.get('spotReal'), tackledBy=carried.get('tackledBy'),
                       touchdown=bool(carried.get('touchdown')),
                       fumble=carried.get('fumble'), possessionLost=bool(carried.get('possessionLost')))
            if carried.get('fumble'):
                out['outcome'] = 'return, fumbled'
    elif caught == 'muff':
        bv = b.velAt(tc)
        field.ball = None
        field.giveBall('pr')
        pr.heldV = (bv[0], bv[1])
        FS._fumble(field, pr, [])
        field.moveLog.append(('pr', None, 'muff'))
        carried = I._afterFumble(field, rng, field.los, None, [], None, recorder, None, remaining, True)
        lost = bool(carried.get('possessionLost'))
        out.update(outcome='muffed, lost' if lost else 'muffed, recovered', possessionLost=lost,
                   spotReal=carried.get('spotReal'), touchdown=bool(carried.get('touchdown')),
                   recoveredBy=(carried.get('fumble') or {}).get('recoveredBy'))
    else:
        # it comes down untouched and goes where it goes
        bv = b.velAt(b.total)
        field.ball = None
        vx, vy = bv[0], bv[1]
        if kind == 'pooch':
            # ⚠️ AN END-OVER-END BALL LANDS ON ITS POINT. A spiral comes down on its side and skids on (the loose
            # ball's own bounce); a pooch turns over in the air and hits nose-first with backspin, so it can check up
            # dead, hop straight up or skip on -- NFL BDB 2022: an Aussie punt's roll after landing is p25 1.1 / p50
            # 4.3 / p75 7.8 yards (spirals 1.7 / 5.9 / 10.5), against a steady 5-8 every time without this.
            keep = PUNT_POOCH_LAND_KEEP[0] + (PUNT_POOCH_LAND_KEEP[1] - PUNT_POOCH_LAND_KEEP[0]) * rng.random()
            vx, vy = vx * keep, vy * keep
        field.looseBall = FS.LooseBall(b.at[0], b.at[1], 0.01, vx, vy, bv[2])
        field.untouchedKick = True
        t0 = field.clock
        end = None
        while end is None and field.clock - t0 < UNTOUCHED_MAX_SECONDS:
            field.step()
            end = _untouched(field, rng, FS.STEP_SECONDS)
        kind_, who = end or ('dead', None)
        lb = field.looseBall
        field.looseBall = None
        field.untouchedKick = False
        if kind_ == 'touchback':
            spot = FS.OWN_GOAL + 20.0
        elif kind_ == 'out of bounds':
            spot = FS.clampToField(lb.pos, field=field)[0]
        else:
            spot = lb.x
        field.moveLog.append((who or 'pr', None, kind_))
        out.update(outcome={'dead': 'downed'}.get(kind_, kind_), spotReal=round(field.realX(spot), 1),
                   downedBy=who, returnYards=0.0)
    if out.get('spotReal') is not None:
        out['net'] = round(float(out['spotReal']) - los, 1)
    return out


# ── the harness: a punt between two real-roster teams ────────────────────────────────────────────────────────────────
def _rosterAttrs(pl):
    g = lambda n, d=80.0: float(pl.get(n, d) or d)
    return {'agility': g('agility'), 'power': g('power'), 'creativity': g('creativity'), 'xFactor': g('x_factor'),
            'discipline': g('discipline'), 'instinct': g('instinct'), 'vision': g('vision', g('instinct')),
            'hands': g('hands'), 'reach': g('reach'), 'focus': g('focus'), 'blocking': g('blocking'),
            'tackling': 0.5 * g('power') + 0.3 * g('speed') + 0.2 * g('discipline'), 'speed': g('speed'),
            'legStrength': g('leg_strength', 75.0), 'accuracy': g('accuracy')}


def harnessTeam(rng, P):
    import types
    import skills as SK
    pos = {'qb': 'QB', 'rb': 'RB', 'wr1': 'WR', 'wr2': 'WR', 'te': 'TE', 'k': 'K'}
    attrs, speeds = {}, {}
    kicker = None
    for slot, pool in pos.items():
        pl = rng.choice(P[pool])
        a = _rosterAttrs(pl)
        attrs[slot], speeds[slot] = a, a['speed']
        if slot == 'k':
            kicker = pl
    nameless = [_rosterAttrs(rng.choice(P['TE'])) for _ in range(5)]
    # his skills as the league assigns them: deterministic in his attributes and his id (`skills.assign`)
    ns = types.SimpleNamespace(accuracy=kicker.get('accuracy', 80), legStrength=kicker.get('leg_strength', 75),
                               agility=kicker.get('agility', 80), power=kicker.get('power', 80))
    sk = set(SK.assign(ns, 'K', float(kicker.get('overall_rating', 70) or 70), int(kicker.get('player_id', 0) or 0)))
    return {'attrs': attrs, 'speeds': speeds, 'nameless': nameless, 'skills': sk}


def harnessPunt(rng):
    """One punt's inputs from the real rosters: (kicking, receiving, los, hashY)."""
    import realroster_check as RC
    kicking, receiving = harnessTeam(rng, RC.P), harnessTeam(rng, RC.P)
    los = 10.0 + 45.0 * rng.random()          # from his own 10 to the opponent's 45
    hashY = rng.choice((-1.0, 0.0, 1.0)) * 3.08
    return kicking, receiving, los, hashY
