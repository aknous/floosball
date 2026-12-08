"""Field goals and extra points on the physical field (2026-10-01).

⚠️ THE KICK WAS A CURVE. The legacy engine resolved a field goal as one roll against `fgMakeProbability` -- a logistic in
distance, nudged by accuracy and spare leg -- and light games handed it straight back to that. Here the kicker kicks a
ball: his LEG sets how fast it leaves his foot, his ACCURACY how far it strays from the middle of the uprights, and the
AIR takes speed off it the whole way. Whether it is good is geometry at the goalposts -- between the uprights and over
the bar -- and a miss is wide left, wide right, off an upright or short because of where the ball actually went.

THE PLAY, in one field and one loop, in the kicking team's frame (+x is toward the posts):
  * Formation (measured): the snapper, guards, tackles and ends shoulder to shoulder, a wing outside each end, the
    holder kneeling seven yards back and the kicker 10.6 back and two yards to his side. The defense puts ten men on the
    line, and keeps none, one or two deep against a fake (`alignFieldGoal`).
  * The snap is a ball in flight to the hold; the kick comes `FG_OPERATION_SECONDS` after the snap. The defense rushes
    the spot (`punt.RushKick`, aimed at `field.kickPoint`); the protection is the punt's shield (`punt.Shield`).
  * The kick (`kickFieldGoal`): a ball with air drag, integrated, carried on the field as a `KickedBall` so the viewer
    draws the real flight. It is blocked if a rusher can get a hand on it as it rises (`blockedAt`) -- geometry, as a
    punt block is -- and otherwise it is good or not at the plane of the posts (`judgeKick`).
  * A blocked kick is a loose ball behind the line: the defense can scoop it and run (`_blockedKick`).

THE INTERIOR (2026-10-02): blocks up the middle are interior pressure plus getting hands up (owner). The inside men
attack the seams between protectors rather than the kick (`punt.RushKick.seam`) and press on both men of their seam at
once (`FS._resolveSeams`); the line holds its width and gives ground (`punt.Shield.holdsWidth`); a man who wins his rep
in a seam is through it, the man he beat giving way while he recovers; the defense's heaviest men rush inside and
every body weighs what its position does (`FG_RUSH_BY_WEIGHT`). Measured at 40 yards against the NFL (`bdb_fg.py`):
the line goes from 0.55 behind the line at the snap to 0.82 at the kick (NFL about 0.6 to 0.92), the inside rushers sit
0.44 beside the nearest protector (0.49) but still half a yard in front of him (0.18), and the deepest is 0.8 past the
line (1.8): the push is there, its depth is the balance between bodies, which is deferred. A seam is split on about one
kick in ten and the odd split blocks one.

⚠️ WHAT IS NOT MODELLED YET: fakes, a short miss returned from the field of play, the venue's real wind (an unknown
day's is drawn, `FG_WIND_SD`), a hook that misses one way more than the other (the kick curves, `FG_HOOK`, but every
kicker allows for his own; the NFL misses right a little more often than left). A miss gives the
ball back at the spot of the kick; the game applies the rule for a spot inside the 20.

Reference: `tools/nfl_reference/bdb_fg.py` (2018-20: 2,657 field goals, 3,488 extra points).
"""
import math as _m
from dataclasses import dataclass, field as _dcfield
from typing import List, Optional, Tuple

import field_state as FS
import punt as PU

# ── the operation (NFL BDB 2022, `bdb_fg.py`) ───────────────────────────────────────────────────────────────────────
HOLD_DEPTH = 7.0                 # the ball is spotted this far behind the line: a field goal is the line plus 17
FG_SNAP_SECONDS = 0.40           # the snap to the hold (designed: half the punt's 0.86 s over half its distance)
FG_OPERATION_SECONDS = 1.40      # snap to kick (NFL p10 1.3, p50 1.5 at tracking's 0.1 s)
FG_CONTACT_Z = 0.3               # the ball's height on the hold
# ⚠️ HE IS MOVING BEFORE THE HOLDER HAS IT (owner, 2026-10-01: *"usually the kicker starts moving toward the ball slightly
# before then"*). NFL BDB 2022 (`bdb_fg_kicker.py`, 2,077 kicks): the kicker is at 0.1 yd/s 0.2 s after the snap, 0.3 as the
# snap arrives (0.4 s), 1.1 by 0.6 s, peaking at a controlled 3 yd/s, and his body is a median 1.9 yards from the ball as
# it is struck (his leg covers the rest). He started at 0.55 s, after the catch.
FG_APPROACH_SECONDS = 0.3        # the kicker starts his steps this long after the snap
KICKER_DEPTH = 10.6              # where the kicker stands (NFL p50 10.6 deep, 2.0 to the side)
KICKER_WIDTH = 2.0
HOLDER_DEPTH = 8.0               # the holder kneels here (p50 8.0 deep, 0.5 to the side)
HOLDER_WIDTH = 0.5
# the line, measured at the snap: depth behind the ball and width from it (snapper, guards, tackles, ends, wings)
FG_SPOTS = {'ls': (-0.2, 0.0), 'lg1': (-0.55, -0.9), 'lg2': (-0.55, 0.9), 'lt1': (-0.75, -1.65), 'lt2': (-0.75, 1.65),
            'le1': (-1.05, -2.45), 'le2': (-1.05, 2.45), 'lw1': (-2.2, -2.9), 'lw2': (-2.2, 2.9)}
PROTECTION = tuple(FG_SPOTS)
FG_WINGS_TAKE_EDGE = FS._os.environ.get('FLOOS_FG_WINGS_TAKE_EDGE', '0') not in ('0', 'False')
# the defense, measured at the snap: ten on the line 0.8 deep, a median 0.7, 1.1, 1.5, 2.0, 2.6, 3.2, 3.7, 4.3, 4.8 and
# 5.3 yards from the ball by width rank -- about five each side -- and an eleventh at 5.5 when nobody is back
FG_DEFENSE_DEPTH = 0.8
FG_DEFENSE_WIDTHS = (-0.7, 1.1, -1.5, 2.0, -2.6, 3.2, -3.7, 4.3, -4.8, 5.3)
FG_DEFENSE_SPARE = -5.8
# how many stay back against a fake (NFL: none 46%, one 44%, two 10%), and where (designed)
FG_DEEP_MIX = ((0, 0.46), (1, 0.44), (2, 0.10))
FG_DEEP_DEPTH = 9.0
# ⚠️ AN EXTRA POINT IS ITS OWN PLAY (2026-10-02). It is snapped from the 15 -- a 32-yard kick here -- and it is a TRY, not a
# down: a miss gives nobody the ball, and a blocked kick is dead the moment the kicking team has it or it is downed. The
# defense can still score off it: a blocked try returned to the other end zone is two points to them, and a safety on a
# try one (NFL rule 11-3). Its defense keeps a man back a little more often than a field goal's (NFL `bdb_fg.py`, 1,175
# tries: none 37%, one 52%, two 10%, three 1%): a fake on a try only has to make two yards.
XP_LINE_TO_GOAL = 15.0
XP_DEEP_MIX = ((0, 0.37), (1, 0.52), (2, 0.11))
XP_DEFENSE_RETURN_POINTS = 2
XP_DEFENSE_SAFETY_POINTS = 1
FG_DEEP_WIDTH = 6.0

# ── the kick ────────────────────────────────────────────────────────────────────────────────────────────────────────
# ⚠️ THE KICK IS MEASURED, NOT ANCHORED -- three things in the 2D tracking pin it (NFL BDB 2022, 2018-20):
#  * THE GROUND TRACK (`bdb_fg_flight.py`): every made kick's distance from the hold, each tenth of a second, to the posts.
#    Fitted for launch speed, angle, drag and the moment of contact, it matches the median tracks to 0.4 yards and pins the
#    drag at 0.013-0.016 per yard and the ground speed off the foot at about 30 yd/s -- but every launch angle from 20 to
#    46 degrees fits it equally well.
#  * THE LANDINGS (`bdb_fg_landing.py`): a kick that falls short comes down on the field, and its distance and time in
#    the air, at that drag, fix its angle. Fourteen of sixteen give a median of 42.5 degrees (middle half 39-46.5), and
#    the answer barely moves with the drag (44 at 0.012, 41.5 at 0.017). Their ground speed off the foot is 27 yd/s,
#    a little under the 30 of the made kicks -- they fell short.
#  * Together, a typical kick leaves at 30 yd/s along the ground and 42 degrees up: 40.6 yd/s (83 mph), peaking about
#    sixty feet up, clearing the bar from 62 yards, reaching 25 / 33 / 45 / 55 yards in 1.14 / 1.58 / 2.35 / 3.11 s
#    (NFL 1.2 / 1.6 / 2.3 / 3.0 at tracking's tenth of a second).
# ⚠️ AN EARLIER VERSION USED 23 YD/S, DRAG 0.008 AND 40 DEGREES ANCHORED ON RANGE: the speed was averaged from the kick
# event's frame, which comes about 0.09 s BEFORE the foot meets the ball, so the first tenth of a second (0.9 yards) dragged
# it down, and the drag and the angle were fitted around the error. A punt gets away without drag: it is slower and
# higher, and its numbers were matched without one (`punt`).
FG_DRAG = 0.0145                 # per yard: deceleration = FG_DRAG * speed^2, along the ball's motion
# ⚠️ THE ARC IS LOWER (owner, 2026-11-23: *"agreed on field goal kick height. it always felt way too high to me"*). At 48
# degrees short and 42 long, made kicks crossed the posts at a median 62 / 71 / 61 / 37 ft at 18-29 / 30-39 / 40-49 /
# 50+; now 47 / 55 / 49 / 33. Against the median ground tracks (`bdb_fg_flight.py`, 2018-20, the kick event 0.09 s before
# the foot meets the ball), a 50-yard kick at this leg is matched best at 39 degrees: 42 runs a yard behind them by two
# seconds, 36 nearly two ahead. So the tracks hold a long kick near 38-40, and a lower arc than this costs range or the
# tracks. The physics agrees: at the measured drag a full kick that clears the bar from about 60 yards is in the air
# long enough to peak near 50 ft, which is where a mid-range kick crosses -- many over the NFL's old 40-ft upright tops,
# which is why the uprights were raised to 45 in 2014. The landings (`bdb_fg_landing.py`, 42.5) are kicks that FELL
# SHORT, struck steep or soft, so an upper bound. What held the short arc at 48 was the block test, which counted every
# hand that could reach the ball as a block (`blockedAt`). The owner's rule stands (*"longer kicks would be lower than
# short kicks"*): 40 easing to 38 from 55% of his range.
FG_ANGLE = 38.0                  # his arc at the end of his range
FG_ANGLE_SHORT = 40.0            # his arc when the distance is no object
FG_FLATTEN_FROM = 0.55           # ...flattening from this share of his range to the long-kick angle at all of it
# the leg: launch speed, anchored so the league's median leg (77) leaves at 40.4 yd/s (the tracks at this arc, and the
# range to make 62% from 50+ as the NFL does); each point is 0.1 yd/s (designed)
FG_SPEED_AT_77 = 40.4
FG_SPEED_PER_LEG = 0.1
FG_LONG_RANGE_SPEED = 2.5        # `long_range`: about the four yards of range the legacy engine gave it
# accuracy: how far the contact strays. ⚠️ DIRECTION IS ANCHORED ON THE NFL'S WIDE MISSES: for a ball that strays off
# the middle of 6.17-yard uprights, wide misses of 0.4 / 3.5 / 14 / 25% at 22 / 32 / 42 / 52 yards each need an error of
# about 2.8 degrees for the median kicker -- the same number at every distance, which is what says the model is right.
# The league's kickers run accuracy 71-91 (median 82).
# ⚠️ SHARED WITH THE SPIN SINCE 2026-11-23: a strike's sideways miss is now its line (this) and its spin (`FG_HOOK_ERR`),
# whose drift grows with the square of the flight time, so the line's share came down (4.0, 1.8 before) to hold the
# make rate by distance (`FG_HOOK_ERR`), refitted with the lower arc.
FG_DIRECTION_ERR = (2.8, 1.19)   # degrees, sd: at accuracy 60, and at 100 (x0.85 with the curve's shape, `FG_SPIN_SHAPE`)
FG_SPEED_ERR = (1.8, 0.6)        # yd/s, sd (designed; x1.5 with the curve's shape, `FG_SPIN_SHAPE`)
# ⚠️ THE ANGLE STRAYS MORE THAN THE FIRST GUESS: the sixteen landings spread a middle half from 39 to 46.5 degrees,
# about 5.5 either way, which takes in kicker-to-kicker differences and the measurement as well as the kick. Sized
# inside that: about 4 for the league's median kicker. It is what puts the odd kick low enough to block.
FG_ANGLE_ERR = (5.0, 3.0)        # degrees, sd: at accuracy 60, and at 100
FG_DT = 0.01                     # integration step, seconds
# ⚠️ THE WIND: WHY A LONG KICK MISSES MORE THAN ITS ANGLE SAYS. An error in direction carries a ball off the middle in
# proportion to the distance, and that alone reproduces the NFL's wide misses to 37 yards -- then falls behind: 14% wide
# at 42 yards where the NFL is 17%, 23% at 52 against 29%. A crosswind pushes through the drag, and its drift grows with
# the SQUARE of the flight time, so it barely touches a 1.5-second kick and has real weight on a 3-second one. Its
# strength is anchored on those long-range misses (NFL games include domes and open stadiums): about 1.8 mph either
# way on each axis -- the air pushes as hard as it drags, so the measured drag (0.0145) needs half the wind the first
# version's 0.008 did. A game with weather passes the venue's wind in (`kicking['wind']`).
FG_WIND_SD = 0.9                 # yd/s on each horizontal axis, sd (the game's day-wind and kickoffs share it)
# ⚠️ THE KICK CURVES (owner, 2026-11-23: *"real field goal kicks have curves to them, ours just go straight"*). A soccer-
# style strike puts sidespin on the ball, and the spin pushes it sideways the whole way (the Magnus force, across its
# motion). Each kicker has his usual curve -- which way and how much -- fixed by his name so a man curves the same way
# every week. He KNOWS it and aims off the middle for it -- the kick starts out a little to one side and comes back -- so
# his usual curve shapes the flight and leaves where it is aimed alone; what misses is the strike (below).
# ⚠️ THE ALLOWANCE GOES WITH THE STRIKE HE ACTUALLY MAKES (its speed and angle), not the one he meant: allowing for the
# intended strike, a soft kick hangs longer and curves past its line, and that took 2-3 points off the make rate at
# 45-55 yards (2,000 kicks each through the whole play) and pushed the misses to the hook side -- a new error the
# NFL-anchored direction error already accounts for. The spin and the line it starts on are one strike, and he hits a
# curving kick a touch harder for its carry (`aimForHook`). Measured kick for kick (20,000 each, the same draws,
# `kickFieldGoal` alone): the same make rate at 25 / 35 / 45 yards, 0.7 points lower at 55 (a few more just short of the
# bar).
# ⚠️ SIZED ON THE NFL'S OWN BALL TRACKS, NOT BY EYE (owner, 2026-11-23: *"the curvature seems a bit aggressive. almost
# seems like golf ball physics"*). It was first sized to be seen, 1.1-3.3 yd/s^2 and 85% drawing left, and bowed a 40-yarder
# 1.3 yd off its line. The tracking follows the ball side to side too (`tools/nfl_reference/bdb_fg_curve.py`, 5,463 made
# kicks, 2018-20): by kicker, the usual sideways push is a median 0.35 yd/s^2 (0.84 at most of nine in ten), only 17 of 46
# kickers curve it to their left, and the kick-to-kick spread is bigger than any man's habit. A made kick bows a median
# 0.30 / 0.49 / 0.59 yd off the straight line at 30-39 / 40-49 / 50+ (90th centile 0.67 / 1.06 / 1.26); measured the same
# way the sim's bow 0.17 / 0.34 / 0.50 (0.43 / 0.80 / 1.16), a little under, the rest being the strike's spread
# (`FG_HOOK_ERR`, fitted to make rates).
FG_HOOK_ENABLED = FS._os.environ.get('FLOOS_FG_HOOK', '1') not in ('0', 'False')
FG_HOOK = (0.05, 0.8)            # yd/s^2 across the ball's motion: the least and most a kicker puts on it
FG_DRAWS = 0.37                  # the share of kickers whose usual curve is to their left (NFL 17 of 46)
# ⚠️ AND HOW WELL HE CONTROLS IT IS HIS ACCURACY (owner, 2026-11-23: *"wouldnt this be tied to accuracy as well? how well
# a kicker can control the curvature? and bad kicks would result in more severe curves that would hook or slice
# aggressively"*). Each strike's spin strays from his usual by an error sized like his others (accuracy, then the moment's
# nerves); he aims for his usual curve, so too much spin hooks past the line and too little, or the other way, slices off
# it -- and since a spin's drift grows with the square of the time in the air, a long kick's mishit bends far further
# than a short one's. The spin took over part of the sideways miss the direction error carried; the wind stays, since it
# is the game's real day-wind and the kickoff's too. Re-fitted against the made rate by distance with the lower arc
# (`FG_ANGLE`; the numbers at `FG_BLOCK_STRAIN`). A spin error alone, with nothing re-fitted, took 10-12 points off every
# kick from 30 yards out.
FG_HOOK_ERR = (1.0, 0.36)        # yd/s^2, sd: how far a strike's spin strays from his usual, at accuracy 60 and 100
# ⚠️ THE CURVE IS IN THE FIRST PART OF THE FLIGHT (owner, 2026-12-07: *"field goal kicks have too much late curve. I just saw
# one where it curved massively after it was already through the uprights ... my assumption is that kicks would curve more
# early in its trajectory and less or not at all at the end"*). The push was the same sideways acceleration all the way,
# and how sharply a path bends is that push over the speed squared, so it bent hardest where the ball is slowest, coming
# down past the posts: a 25-yard kick at a 40 yd/s strike bowed 0.10 yd to the posts and bent 2.19 more after them. A
# spinning ball's sideways (Magnus) force goes with its speed, and the spin itself dies away, so the push is now `hook`
# x its speed over the strike's x e^(-t / FG_SPIN_DECAY_SECS), scaled by FG_HOOK_SHAPE so a 40-yard kick bows the same at
# the posts as the constant push it replaces (the push the NFL tracks were fitted as, `bdb_fg_curve.py`, which stop at
# the posts). After the posts, at 25 / 30 / 40 / 50 yards: 2.19 / 1.83 / 1.09 / 0.46 yd -> 0.75 / 0.50 / 0.20 / 0.06; the
# bow at the posts 0.10 / 0.16 / 0.33 / 0.62 -> 0.16 / 0.21 / 0.33 / 0.46 (NFL made kicks 0.30 at 30-39, 0.49 at 40-49,
# 0.59 at 50+). The spin decay is a shape choice, not a measurement: no tracking past the posts to fit it to.
# ⚠️ AND THE MISSES WERE RE-FITTED WITH IT. A mishit's spin now carries a short kick further off its line by the posts
# and a long one less (the push no longer grows with the square of the time), so with nothing else moved the make rate
# fell 1-4 points at 25-52 yards. `FG_DIRECTION_ERR` x0.85 and `FG_SPEED_ERR` x1.5 (`FG_HOOK_ERR` as it was) put it back:
# 6,000 kicks a distance, kickers at accuracy 60-98 and leg 65-95, the same draws -- old 98.8 / 92.3 / 79.5 / 69.3 / 52.6%
# at 25 / 35 / 45 / 52 / 58 yards, now 98.7 / 91.5 / 78.9 / 70.9 / 54.1%; misses wide 80 -> 78%, short 13 -> 15%.
# `FLOOS_FG_SPIN_SHAPE=0` restores the constant push (with the re-fitted errors).
FG_SPIN_SHAPE = FS._os.environ.get('FLOOS_FG_SPIN_SHAPE', '1') not in ('0', 'False')
FG_SPIN_DECAY_SECS = 1.2
FG_HOOK_SHAPE = 3.16

# ── the posts ───────────────────────────────────────────────────────────────────────────────────────────────────────
POSTS_BEHIND_GOAL = 10.0         # the posts stand on the end line
UPRIGHT_HALF = 6.167 / 2.0       # 18 ft 6 in between the uprights
CROSSBAR = 10.0 / 3.0            # 10 ft
POST_HIT = 0.15                  # a ball this close to an upright hits it (ball half-length and post radius)
BAR_HIT = 0.10                   # ...or to the bar

# ── the block ───────────────────────────────────────────────────────────────────────────────────────────────────────
BLOCK_POINT_AHEAD = 1.0          # the rush aims a yard in front of the hold: where the ball is rising past his hands
FG_SEAM_RUSH = True              # the inside men attack the seams (`punt.RushKick.seam`)
FG_RUSH_BY_WEIGHT = True         # bodies weigh what their position does; the heaviest rush inside (`alignFieldGoal`)
FG_EDGE_ARC = FS._os.environ.get('FLOOS_FG_EDGE_ARC', '1') not in ('0', 'False')   # the men outside the wings arc (`resolveFieldGoal`)
# what each named man weighs as: his own position on offense, his mapped one on defense (QB->S, RB->LB, WR->CB, TE->DE);
# the nameless men are linemen
_OFFENSE_BODY = {'qb': 'qb', 'rb': 'rb', 'wr1': 'wr', 'wr2': 'wr', 'te': 'te', 'k': ''}
_DEFENSE_BODY = {'qb': 's', 'rb': 'lb', 'wr1': 'cb', 'wr2': 'cb', 'te': 'de', 'k': ''}
BLOCKED_MAX_SECONDS = 8.0        # a guard on a blocked ball, not a rule


def _share(v, lo=60.0, hi=100.0):
    return max(0.0, min(1.0, (float(v) - lo) / (hi - lo)))


def _lerp(pair, t):
    return pair[0] + (pair[1] - pair[0]) * t


# ── the ball ────────────────────────────────────────────────────────────────────────────────────────────────────────
@dataclass
class KickedBall(FS.BallInAir):
    """A kicked ball whose flight is the integrated drag path, not the parabola `BallInAir` draws."""
    path: List[Tuple[float, float, float, float]] = None      # (t, x, y, z) from the kick

    def _sample(self, t):
        p = self.path
        t = max(0.0, min(p[-1][0], float(t)))
        lo, hi = 0, len(p) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if p[mid][0] <= t:
                lo = mid
            else:
                hi = mid
        a, b = p[lo], p[hi]
        f = 0.0 if b[0] <= a[0] else (t - a[0]) / (b[0] - a[0])
        return a, b, f

    def posAt(self, t):
        a, b, f = self._sample(t)
        return (a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f, a[3] + (b[3] - a[3]) * f)

    def velAt(self, t):
        a, b, _f = self._sample(t)
        dt = max(1e-6, b[0] - a[0])
        return ((b[1] - a[1]) / dt, (b[2] - a[2]) / dt, (b[3] - a[3]) / dt)


def kickSpeed(kicker) -> float:
    """How fast his kick leaves his foot, yd/s: his leg (and `long_range`)."""
    v = FG_SPEED_AT_77 + FG_SPEED_PER_LEG * (float(getattr(kicker, 'legStrength', 77.0)) - 77.0)
    if 'long_range' in (getattr(kicker, 'skills', None) or ()):
        v += FG_LONG_RANGE_SPEED
    return v


def flight(x0, y0, speed, angle, direction, until=8.0, wind=(0.0, 0.0), hook=0.0):
    """The kicked ball's path with drag through the air it is moving in: [(t, x, y, z)] until it lands or `until`
    seconds. `wind` is (x, y) in yd/s; `hook` the sidespin's push across its motion, yd/s^2, + to its left."""
    a, d = _m.radians(angle), direction
    vh = speed * _m.cos(a)
    vx, vy, vz = vh * _m.cos(d), vh * _m.sin(d), speed * _m.sin(a)
    x, y, z, t = x0, y0, FG_CONTACT_Z, 0.0
    out = [(0.0, x, y, z)]
    g, k, dt = FS.GRAVITY_YPSS, FG_DRAG, FG_DT
    wx, wy = wind
    while t < until:
        rx, ry = vx - wx, vy - wy
        s = _m.sqrt(rx * rx + ry * ry + vz * vz)
        if hook:
            h = _m.sqrt(vx * vx + vy * vy) or 1.0
            # with its speed through the air and its dying spin (`FG_SPIN_DECAY_SECS`), or the old constant push
            push = (hook * FG_HOOK_SHAPE * (s / max(1e-6, speed)) * _m.exp(-t / FG_SPIN_DECAY_SECS)) if FG_SPIN_SHAPE else hook
            vx, vy = vx - push * vy / h * dt, vy + push * vx / h * dt
        vx -= k * s * rx * dt
        vy -= k * s * ry * dt
        vz -= (g + k * s * vz) * dt
        x, y, z, t = x + vx * dt, y + vy * dt, z + vz * dt, t + dt
        out.append((t, x, y, z))
        if z <= 0.0:
            break
    return out


def judgeKick(path, postsX, postsY=0.0):
    """At the plane of the posts: ('good' | 'wide left' | 'wide right' | 'short' | 'upright' | 'crossbar', y, z), with
    `y` from the middle of the uprights."""
    prev = path[0]
    for p in path[1:]:
        if p[1] >= postsX:
            f = (postsX - prev[1]) / max(1e-9, p[1] - prev[1])
            y = prev[2] + (p[2] - prev[2]) * f - postsY
            z = prev[3] + (p[3] - prev[3]) * f
            lat = abs(y)
            if abs(lat - UPRIGHT_HALF) <= POST_HIT and z >= CROSSBAR:
                # off the upright: in if its middle was inside, out if not
                return ('good' if lat < UPRIGHT_HALF else 'upright'), y, z
            if z < CROSSBAR:
                if lat < UPRIGHT_HALF and CROSSBAR - z <= BAR_HIT:
                    return 'crossbar', y, z
                return 'short', y, z
            if lat < UPRIGHT_HALF:
                return 'good', y, z
            return ('wide left' if y > 0.0 else 'wide right'), y, z
        prev = p
    return 'short', path[-1][2] - postsY, path[-1][3]


# ⚠️ THE KICK'S WEATHER AND THE KICKER'S POWER (2026-10-20, `docs/PHYSICAL_RESOLVER_AUDIT.md` K): the legacy kick
# multiplied its make chance by the day's `fgAccuracy` and let a charged kicker's power make a kick that would miss. Here
# the weather divides the strike's error (`FG_WEATHER_EXP`, sized like the throw's) and the power strikes it with no
# error and `FG_POWER_SPEED` of his leg's speed -- the game re-kicks a miss with it (`light_game.fieldGoalTry`).
FG_WEATHER_EXP = 2.0
FG_POWER_SPEED = 1.15


def kickerHook(kicker) -> float:
    """His usual sidespin's push, yd/s^2, + to the ball's left (`FG_HOOK`, `FG_DRAWS`). Fixed by his name (md5, not
    `hash()`, which changes with every process)."""
    if not FG_HOOK_ENABLED:
        return 0.0
    import hashlib
    b = hashlib.md5(str(getattr(kicker, 'name', '') or getattr(kicker, 'slot', '')).encode()).digest()
    side = 1.0 if b[0] / 255.0 < FG_DRAWS else -1.0
    return side * _lerp(FG_HOOK, b[1] / 255.0)


def aimForHook(holdX, holdY, postsX, postsY, speed, angle, hook):
    """His allowance for his curve: (radians off the middle, yd/s more on the strike). The line: where a true strike
    with his spin and no wind crosses the posts, turned into an angle and taken off -- twice, since turning the whole
    kick turns its bend as well and one step leaves it a fifth of a yard off. The carry: a ball started off the line and
    bent back covers the distance slower and comes down sooner (a third of a yard at 55 yards, a point of make rate in
    short kicks), so he hits it as much harder as gives it the height the straight kick had there, and finds the line
    again for that strike (harder hangs less and bends less)."""
    if not hook:
        return 0.0, 0.0
    aim, d = _m.atan2(postsY - holdY, postsX - holdX), postsX - holdX

    def cross(v, a):
        _verdict, y, z = judgeKick(flight(holdX, holdY, v, angle, aim + a, hook=hook), postsX, postsY)
        return y, z

    def line(v, a=0.0):
        for _ in range(2):
            a -= _m.atan2(cross(v, a)[0], d)
        return a
    allow = line(speed)
    z1 = cross(speed, allow)[1]
    _v, _y, z0 = judgeKick(flight(holdX, holdY, speed, angle, aim), postsX, postsY)
    _v, _y, zf = judgeKick(flight(holdX, holdY, speed + 1.0, angle, aim), postsX, postsY)
    more = max(0.0, min(1.0, (z0 - z1) / (zf - z0) if zf - z0 > 1e-3 else 0.0))
    return (line(speed + more, allow) if more else allow), more


def kickFieldGoal(field, kicker, holdX, holdY, rng, wind=None):
    """He kicks it: (KickedBall, details). Aimed at the middle of the uprights from where it is held. `wind`: (x, y)
    yd/s, or None for an unknown day's (`FG_WIND_SD`).

    ⚠️ THE POSTS ARE IN THE MIDDLE OF THE FIELD AND THE BALL IS AT y = 0: the engine keeps every play centred on the
    ball and moves the sidelines for a hash snap (`FS.sidelines`), so from a hash the uprights are at -hashY."""
    acc = _share(getattr(kicker, 'accuracy', 80.0))
    postsX = FS.GOAL_LINE + POSTS_BEHIND_GOAL
    postsY = -float(getattr(field, 'hashY', 0.0) or 0.0)
    # the moment: a big kick widens a choker's miss and tightens an ice-cold man's (`FS.clutchError`)
    nerves, clutch = FS.clutchError(kicker, getattr(field, 'pressure', 0.0), rng)
    # the weather divides his error (`fgAccuracy`, as the throw's); an awakened kicker's power strikes it true and long
    nerves /= max(0.1, float(getattr(field, 'kickAccuracy', 1.0) or 1.0)) ** FG_WEATHER_EXP
    perfect = bool(getattr(field, 'kickPerfect', False))
    if perfect:
        nerves = 0.0
    speed = kickSpeed(kicker) * (FG_POWER_SPEED if perfect else 1.0) + rng.gauss(0.0, _lerp(FG_SPEED_ERR, acc) * nerves)
    angle = launchAngle(kicker, postsX - holdX) + rng.gauss(0.0, _lerp(FG_ANGLE_ERR, acc) * nerves)
    aim = _m.atan2(postsY - holdY, postsX - holdX)
    hook = kickerHook(kicker)
    allow, carry = aimForHook(holdX, holdY, postsX, postsY, speed, angle, hook)
    speed += carry
    # the spin he actually puts on it: his usual, off by as much as his accuracy and the moment allow -- aimed for the
    # usual, so a strike with too much hooks past the line and one with too little (or the other way) slices off it
    spun = hook + (rng.gauss(0.0, _lerp(FG_HOOK_ERR, acc) * nerves) if hook else 0.0)
    direction = aim + allow + _m.radians(rng.gauss(0.0, _lerp(FG_DIRECTION_ERR, acc) * nerves))
    field.clutch = clutch
    if wind is None:
        wind = (rng.gauss(0.0, FG_WIND_SD), rng.gauss(0.0, FG_WIND_SD))
    path = flight(holdX, holdY, speed, angle, direction, wind=wind, hook=spun)
    verdict, y, z = judgeKick(path, postsX, postsY)
    # the ball on the field: to the posts, or to where it comes down short of them
    end = next((p for p in path if p[1] >= postsX), path[-1])
    shown = [p for p in path if p[0] <= end[0]]
    ball = KickedBall(frm=kicker.slot, to='posts', at=(end[1], end[2]), seconds=end[0], z=max(0.0, end[3]),
                      origin=(holdX, holdY), z0=FG_CONTACT_Z, total=end[0], path=shown)
    return ball, {'verdict': verdict, 'speed': round(speed, 2), 'angle': round(angle, 2),
                  'direction': round(_m.degrees(direction - aim - allow), 2), 'hook': round(spun, 2),
                  'atPostsY': round(y, 2), 'atPostsZ': round(z, 2),
                  'distance': round(postsX - holdX, 1), 'flight': round(end[0], 2),
                  'wind': (round(wind[0], 2), round(wind[1], 2))}


# ⚠️ A HAND ON THE BALL IS NOT ALWAYS A BLOCK (owner, 2026-11-23: *"feel free to use dice rolls to fit the outcome if
# needed"*, lowering the kick's arc). The geometry made every chance a block: a man who split his seam and stood at the
# ball blocked 100% of the time, and a lineman at the top of his leap with a fingertip under a ball going over him
# blocked it dead. Now each man with a chance rolls, soonest first: `FG_BLOCK_CLEAN` of a squarely met ball is killed,
# less as it comes off his fingertips (`punt.blockChances` squareness, full odds from `FG_BLOCK_SQUARE` up). Fitted
# against the NFL's block rate by distance (`FG_ANGLE_SHORT`).
FG_BLOCK_DICE = True
FG_BLOCK_CLEAN = 0.04            # the chance a squarely met kick is blocked (2026-12-08 refit after the seam rework, below)
FG_BLOCK_SQUARE = 1.0            # squareness from which the full chance applies; under it, in proportion
# ⚠️ A LONG KICK IS BLOCKED MORE THAN ITS FLIGHT EXPLAINS. The NFL blocks 0.4 / 0.7 / 2.0 / 2.6% at 18-29 / 30-39 / 40-49
# / 50+, a rise of six and a half times, but its ground tracks say a long kick is not much flatter than a short one (see
# `FG_ANGLE`), so the chances at the line barely rise. What the tracking cannot see -- the all-out rush a long try draws, a
# kicker straining at the end of his leg -- is a dice term: every roll, at the foot or at the line, is multiplied by
# `FG_BLOCK_STRAIN`, 1 up to the first share of his range, rising to the last value at the second and held there. Fitted
# (3,000 kicks a band through the whole play): blocked 0.5 / 0.7 / 1.7 / 2.3%, made 98.8 / 91.8 / 78.0 / 61.6 (NFL 97.8
# / 92.9 / 76.0 / 61.9).
# ⚠️ REFIT 2026-12-07 (owner, game 243: a free rusher stood at the hold and did not block it). The rush changed under the
# old fit (a free man runs through the block point, `punt.RushKick.arrive`; interior men hold at the line, `KICK_INTERIOR_
# MAX_PAST`; the edge ride is the matchup, `FS._kickArcWidth`), and the old fit had gone stale anyway: the harness
# (`harnessFieldGoal`, real rosters) blocked 1.3 / 3.5 / 3.7 / 4.5% by band. Fitted on 10,000 harness kicks (every chance
# recorded, the odds searched offline): blocked 0.42 / 0.70 / 2.09 / 2.70% (NFL 0.4 / 0.7 / 2.0 / 2.6). A man at the foot
# blocks 12% of a short kick and ~70% at the end of the kicker's range; on game 243's 39-yarder, ~27%. Higher odds there
# need fewer men reaching the foot (a rusher is there on ~2.4% of kicks), not a bigger roll.
# ⚠️ REFIT AGAIN 2026-12-08, AFTER THE SEAM REWORK (`FS.KICK_SEAM_REWORK`): interior men now reach the NFL's depth, so a
# chance at the line comes on 25-37% of kicks (it was ~7%), most of them fingertips. 10,000 harness kicks, offline search,
# then a step up after the rushers were set beside their protectors: on 6,000 fresh kicks blocked 0.3/0.6/1.5/2.3%, made
# 97.9/90.7/77.8/60.9 (NFL 0.4/0.7/2.0/2.6 blocked; 97.8/92.9/76.0/61.9 made).
FG_BLOCK_STRAIN = (0.55, 0.75, 4.5)
# ⚠️ AND A MAN AT THE FOOT IS HIS OWN ROLL. A rusher who has split his seam and stands at the ball as it is struck --
# within `FG_BLOCK_FOOT_SECONDS` of the kick -- had a chance on 1.2% of kicks at every distance and blocked them all,
# where the NFL's blockers are a median 4.2 yards from the ball at the kick and only 5 of 61 within 2.5 (`bdb_fg.py`,
# 2018-20): he is on top of the holder, and the kick is got off around him or goes off his body (designed, fitted).
FG_BLOCK_FOOT_SECONDS = 0.05
FG_BLOCK_AT_FOOT = 0.12          # (2026-12-08 refit, below; was 0.10)


def blockStrain(share) -> float:
    """How much more a chance at the line becomes a block on a kick using `share` of his range (`FG_BLOCK_STRAIN`)."""
    lo, hi, most = FG_BLOCK_STRAIN
    return 1.0 + (most - 1.0) * max(0.0, min(1.0, (share - lo) / (hi - lo)))


def blockedAt(field, ball, holdX=None, holdY=None, rng=None, share=0.0):
    """Does a rusher get a hand on it as it rises: the slot of the man who blocks it, or None. The punt's test
    (`punt.blockChances`): a man who can get a hand on it at the height it is passing him, still coming -- and until
    he has seen it, his hands where the kick is supposed to go (`expectedKick`). With an `rng`, each chance is rolled
    (`FG_BLOCK_DICE`), `share` being how much of the kicker's range the kick uses; without one, every chance is a block,
    as the geometry alone."""
    k = field.get('k')
    expected = expectedKick(field, k, holdX, holdY) if (k is not None and holdX is not None) else None
    if rng is None or not FG_BLOCK_DICE:
        return PU.blockedOnTheRise(field, ball, expected)
    for t, slot, square in PU.blockChances(field, ball, expected):
        odds = FG_BLOCK_AT_FOOT if t <= FG_BLOCK_FOOT_SECONDS else FG_BLOCK_CLEAN * min(1.0, square / FG_BLOCK_SQUARE)
        odds = min(1.0, odds * blockStrain(share))
        if rng.random() < odds:
            return slot
    return None


def expectedKick(field, kicker, holdX, holdY):
    """The kick as it is meant: his leg, his arc for the distance, straight at the middle of the posts, on a still day.
    What a rusher commits his hands to before he has seen the real one."""
    postsX = FS.GOAL_LINE + POSTS_BEHIND_GOAL
    postsY = -float(getattr(field, 'hashY', 0.0) or 0.0)
    path = flight(holdX, holdY, kickSpeed(kicker), launchAngle(kicker, postsX - holdX),
                  _m.atan2(postsY - holdY, postsX - holdX), until=1.0)
    return KickedBall(frm=kicker.slot, to='posts', at=(path[-1][1], path[-1][2]), seconds=path[-1][0], z=path[-1][3],
                      origin=(holdX, holdY), z0=FG_CONTACT_Z, total=path[-1][0], path=path)


# ── who does what ───────────────────────────────────────────────────────────────────────────────────────────────────
class KickerApproach(FS.Objective):
    """The kicker: set, then his steps to the ball as the hold goes down."""
    def __init__(self, home, ball, startAt):
        self.home = home
        self.ball = ball
        self.startAt = startAt

    def intent(self, a, field):
        real = getattr(field, 'field', field)
        return 'approach' if real.clock >= self.startAt else 'set'

    def target(self, a, field, at):
        real = getattr(field, 'field', field)
        if real.clock < self.startAt:
            return self.home
        return self.ball


def _seamOf(field, y):
    """The two protectors a man lined up at width `y` splits: the adjacent pair either side of him along the line (the
    wings included, for the gap outside the end), or None outside the wings -- the edge, which goes for the kick."""
    line = sorted((field.get(s) for s in PROTECTION), key=lambda m: m.y)
    for lo, hi in zip(line, line[1:]):
        if lo.y <= y <= hi.y:
            return (lo.slot, hi.slot)
    return None


def alignFieldGoal(field, kicking, defending, rng, kickerSide=None, kind='fg'):
    """Both units on the field, in the kicking team's frame. `kicking`/`defending` as `punt.alignPunt` takes them.
    Returns {fieldSlot: rosterSlot}."""
    roles = {}
    ka, ks = kicking.get('attrs', {}), kicking.get('speeds', {})
    da, ds = defending.get('attrs', {}), defending.get('speeds', {})
    side = kickerSide if kickerSide is not None else rng.choice((-1.0, 1.0))
    # the named men: the kicker kicks, the quarterback holds, the tight end and the back are the wings, the receivers
    # are the ends; five more fill the interior line
    place = {'k': 'k', 'h': 'qb', 'lw1': 'te', 'lw2': 'rb', 'le1': 'wr1', 'le2': 'wr2'}
    nameless = list(kicking.get('nameless') or [])
    spots = dict(FG_SPOTS)
    spots['h'] = (-HOLDER_DEPTH, -side * HOLDER_WIDTH)
    spots['k'] = (-KICKER_DEPTH, side * KICKER_WIDTH)
    for slot, (dx, dy) in spots.items():
        who = place.get(slot)
        a = ka.get(who, {}) if who else (nameless.pop(0) if nameless else {})
        man = field.addActor(slot, FS.OFFENSE, field.los + dx, dy, a,
                             ks.get(who, a.get('speed', 80.0)) if who else a.get('speed', 80.0))
        if FG_RUSH_BY_WEIGHT:
            man.body = 'ol' if who is None else _OFFENSE_BODY.get(who, '')
        roles[slot] = who
    kicker = field.get('k')
    kd = ka.get('k', {})
    kicker.legStrength = float(kd.get('legStrength', 77.0))
    kicker.accuracy = float(kd.get('accuracy', 82.0))
    kicker.skills = set(kicking.get('skills') or ())
    # the defense: ten on the line, the rest back against a fake
    roll, acc, deep = rng.random(), 0.0, 0
    for n, share in (XP_DEEP_MIX if kind == 'xp' else FG_DEEP_MIX):
        acc += share
        if roll < acc:
            deep = n
            break
    named = sorted(('qb', 'rb', 'wr1', 'wr2', 'te', 'k'), key=lambda s: -float(ds.get(s, 80.0)))
    dnameless = list(defending.get('nameless') or [])
    dspots = [('d%d' % (i + 1), (FG_DEFENSE_DEPTH, w)) for i, w in enumerate(FG_DEFENSE_WIDTHS)]
    if deep == 0:
        dspots.append(('d11', (FG_DEFENSE_DEPTH, FG_DEFENSE_SPARE)))
    else:
        dspots = dspots[:11 - deep]
        dspots += [('s%d' % (i + 1), (FG_DEEP_DEPTH, FG_DEEP_WIDTH * (1 if i == 0 else -1) * (0 if deep == 1 else 1)))
                   for i in range(deep)]
    # the fastest named men stay back; the rest rush
    man_ = lambda who: (who, da.get(who, {}), _DEFENSE_BODY.get(who, 'dl'))
    dplace = {}
    for slot, _sp in dspots:
        if slot.startswith('s') and named:
            dplace[slot] = man_(named.pop(0))
    rushers = [man_(who) for who in named] + [(None, a, 'dl') for a in dnameless]
    if FG_RUSH_BY_WEIGHT:
        # ⚠️ BIG MEN INSIDE, FAST MEN OUTSIDE (2026-10-02). The rush spots were filled in width order with the named men
        # first, so the defense's interior was its kicker, quarterback and receivers while the five nameless linemen
        # stood on the edges. A field goal block unit puts its weight over the ball and its speed at the ends: the
        # heaviest go to the spots nearest the ball (`FG_DEFENSE_WIDTHS` is in width order).
        rushers.sort(key=lambda r: -FS.massOf(r[2], r[1].get('power', 80.0)))
    for slot, _sp in dspots:
        if not slot.startswith('s') and rushers:
            dplace[slot] = rushers.pop(0)
    for slot, (dx, dy) in dspots:
        who, a, body = dplace.get(slot, (None, {}, 'dl'))
        man = field.addActor(slot, FS.DEFENSE, field.los + dx, dy, a,
                             ds.get(who, a.get('speed', 80.0)) if who else a.get('speed', 80.0))
        if FG_RUSH_BY_WEIGHT:
            man.body = body
        roles[slot] = who
    for a in field.actors.values():
        a.fx, a.fy = (1.0, 0.0) if a.side == FS.OFFENSE else (-1.0, 0.0)
    field.roles = roles
    return roles


def resolveFieldGoal(kicking, defending, rng, los=30.0, hashY=0.0, kind='fg', recorder=None, observer=None, fake=None,
                     ytg=None):
    """A field goal (or extra point) from snap to whistle. `los` is in the kicking team's frame (yards from its own
    goal). Returns {'outcome', 'points', 'distance', 'verdict', ...}. `fake`: None kicks it; 'auto' lets the kicking team
    decide on 4th and `ytg` (`chooseFake`); or 'pass' / 'run' to force one (`resolveFake`)."""
    if kind == 'fg':
        k_ = chooseFake(kicking, ytg, rng) if fake == 'auto' else fake
        if k_ in FG_FAKE_KINDS_ALL:
            return resolveFake(kicking, defending, rng, k_, los=los, ytg=ytg if ytg is not None else 3.0,
                               hashY=hashY, recorder=recorder)
    field = FS.FieldState(lineOfScrimmage=los, rng=rng, hashY=hashY)
    field.pressure = float(kicking.get('pressure', 0.0) or 0.0)    # the game's pressure on this kick, 0-1
    field.kickAccuracy = float(kicking.get('accuracyMult', 1.0) or 1.0)   # the day's weather on the kick (`fgAccuracy`)
    field.kickPerfect = bool(kicking.get('perfect'))                       # an awakened kicker's power (`kickFieldGoal`)
    field.kickPlay = True
    roles = alignFieldGoal(field, kicking, defending, rng, kind=kind)
    field.moveLog = []
    holdX, holdY = los - HOLD_DEPTH, 0.0                     # the ball is at y = 0 (`FS.sidelines`)
    field.kickPoint = (holdX + BLOCK_POINT_AHEAD, holdY)
    out = {'outcome': None, 'roles': roles, 'kind': kind, 'puntType': kind}
    # the jobs: the line protects the spot, the holder holds, the kicker sets and steps; the defense rushes the spot
    for slot in PROTECTION:
        # ⚠️ A WING TAKES THE EDGE (2026-10-15): holding his spot like the interior, he let the man lined up outside him
        # run round him, and that one man blocked 2.2% of all kicks (NFL 1.4% blocked in all). He steps out onto the
        # line between the kick and the man coming, as a punt's shield does.
        field.get(slot).objective = PU.Shield(field.get(slot).pos,
                                              holdsWidth=FG_SEAM_RUSH and not (FG_WINGS_TAKE_EDGE and slot in ('lw1', 'lw2')))
    # ⚠️ A FIELD GOAL LINE IS CHEST TO CHEST (`FS.reachBetween`). NFL tracking has each interior rusher a median 0.71 yards
    # from the nearest protector at the kick (`bdb_fg.py`), and level with him: worked onto his body and into his seam.
    # Blocked at arm's length off a one-yard disc, every pair stalled a yard in front of the line and no block ever came
    # up the middle. The protection seals its gaps hands in, and the two lines meet across the depth of their bodies.
    for slot in PROTECTION:
        a = field.get(slot)
        a.handsIn, a.chestToChest = True, True
    for a in field.side(FS.DEFENSE):
        if not a.slot.startswith('s'):
            a.chestToChest = True
    field.get('h').objective = PU.Hold('hold')
    k = field.get('k')
    k.objective = KickerApproach(k.pos, (holdX - 0.6, holdY + (0.4 if k.y > holdY else -0.4)), FG_APPROACH_SECONDS)
    for a in field.side(FS.DEFENSE):
        if a.slot.startswith('s'):
            a.objective = PU.Hold('stay home')
        else:
            a.objective = PU.RushKick()
            a.objective.laneY = holdY + max(-PU.RUSH_LANE_WIDTH, min(PU.RUSH_LANE_WIDTH,
                                                                     (a.y - holdY) * PU.RUSH_LANE_SHARE))
            if FG_SEAM_RUSH:
                a.objective.seam = _seamOf(field, a.y)
            # ⚠️ THE EDGE IS RIDDEN ROUND, NOT STOPPED (owner, 2026-12-04: *"the edge rushers never even get past the LOS,
            # even with nobody directly in front of them"*). Held by the kick's dice like the interior, a man outside the
            # wings was caught a yard and a half off the wing and crept in at half a yard a second: at the kick the
            # outermost was a median 1.7 yards past the line and the next man 0.7 (NFL BDB 2018: 3.1 and 1.8, still 4.3
            # and 3.4 yards wide, 1.6 from the nearest protector). Freed instead, he ran straight at the ball and blocked
            # one kick in ten. The wing rides him upfield and outside, as a tackle rides a pass rusher's arc
            # (`FS.DICE_EDGE_ARC`), and he turns in only level with the kick, too late for it.
            a.objective.edge = FG_EDGE_ARC and _seamOf(field, a.y) is None
    # the snap
    ls = field.get('ls')
    field.giveBall(None)
    field.ball = FS.BallInAir(frm='ls', to='h', at=(holdX, holdY), seconds=FG_SNAP_SECONDS, z=FG_CONTACT_Z,
                              origin=(ls.x, ls.y), z0=0.4, total=FG_SNAP_SECONDS)
    field.kickProtect = lambda: PU._blockPoint(field)   # the protection is dice until the kick (`FS.KICK_DICE`)
    field.kickDiceBeat = FS.KICK_DICE_BEAT_FG
    start = field.clock
    while field.ball is not None and field.ball.seconds > 1e-9:
        field.step(min(FS.STEP_SECONDS, field.ball.seconds))
    field.ball = None
    field.giveBall('h')
    field.holdSpot = (holdX, holdY, FG_CONTACT_Z)    # the ball on the hold, for the film (`export.Tape.capture`)
    kickAt = start + FG_OPERATION_SECONDS
    while field.clock < kickAt - 1e-9:
        field.step(min(FS.STEP_SECONDS, kickAt - field.clock))
    field.kickProtect = None
    field.holdSpot = None
    # the kick
    near = min((_m.hypot(d.x - holdX, d.y - holdY) for d in field.side(FS.DEFENSE)), default=99.0)
    # the push, as `bdb_fg.py` measures it: the interior line's depth behind the line, the deepest rusher past it
    interior = [field.get(s) for s in ('ls', 'lg1', 'lg2', 'lt1', 'lt2')]
    out['lineBack'] = round(sorted(los - a.x for a in interior)[2], 2)
    out['rushPast'] = round(max((los - d.x for d in field.side(FS.DEFENSE) if not d.slot.startswith('s')),
                                default=-9.0), 2)
    # the six lined up nearest the ball, as `bdb_fg.py` takes them (NFL: a median 0.95 past the line, the deepest 1.8)
    inside = sorted((d for d in field.side(FS.DEFENSE) if not d.slot.startswith('s')),
                    key=lambda d: abs(FG_DEFENSE_WIDTHS[int(d.slot[1:]) - 1]) if d.slot[1:].isdigit()
                    and int(d.slot[1:]) <= len(FG_DEFENSE_WIDTHS) else 99.0)[:6]
    out['interiorPast'] = [round(los - d.x, 2) for d in inside]
    # ...and each against the nearest of the interior line: how far past him (+ = deeper into the backfield), to his side
    vs = [min(interior, key=lambda m: _m.hypot(m.x - d.x, m.y - d.y)) for d in inside]
    out['vsDepth'] = [round(m.x - d.x, 2) for m, d in zip(vs, inside)]
    out['vsSide'] = [round(abs(m.y - d.y), 2) for m, d in zip(vs, inside)]
    out['seamWins'] = sum(1 for d in field.side(FS.DEFENSE) if getattr(d.objective, 'through', False))
    ball, kick = kickFieldGoal(field, k, holdX, holdY, rng, wind=kicking.get('wind'))
    out.update(kick, rushNearest=round(near, 2), operation=round(field.clock - start, 2))
    out['clutch'] = getattr(field, 'clutch', None)
    blocker = blockedAt(field, ball, holdX, holdY, rng=rng, share=kick['distance'] / max(1.0, kickRange(k)))
    field.moveLog.append(('k', None, kind + ' kick'))
    if blocker is not None:
        field.moveLog.append((blocker, 'k', 'blocked kick'))
        out['blockedBy'] = blocker
        out = _blockedKick(field, rng, holdX, holdY, out, los, recorder)
        return _tryOver(out) if kind == 'xp' else out
    field.giveBall(None)
    field.ball = ball
    verdict = kick['verdict']
    while field.ball is not None and field.ball.seconds > 1e-9:
        if field.ball.seconds <= FS.STEP_SECONDS + 1e-9:
            field.moveLog.append(('k', None, 'kick ' + verdict))   # as it reaches the posts (or comes down short)
        field.step(min(FS.STEP_SECONDS, field.ball.seconds))
    field.ball = None
    good = verdict == 'good'
    out['outcome'] = ('good' if good else 'no good, ' + verdict)
    out['points'] = (3 if kind == 'fg' else 1) if good else 0
    if kind == 'fg':
        out['spotReal'] = round(field.realX(holdX), 1)      # a miss: the ball at the spot of the kick
    return out


# ── the fake ─────────────────────────────────────────────────────────────────────────────────────────────────────────
# ⚠️ NFL BDB 2022 (`bdb_fg_odd.py`, 2018-20): about ten real fakes in 2,657 field goal snaps (0.4%; the rest of its
# "non-special-teams" plays are aborted snaps), on 4th and 1 to 4 bar one. The holder throws (6: to the tight end or a
# wing, short) or runs (3). Here the holder is the quarterback (`alignFieldGoal`), which is what makes it a real threat:
# he throws to the tight end or the back leaking out of the wings, or an end slipping off the line, or keeps it. The KIND
# is a call; whether it works is the field's -- the defense rushes the kick until each man reads it.
FG_FAKE_MAX_YTG = 4              # a fake is a short-yardage call
FG_FAKE_RATE = (0.002, 0.02)     # how often a coach fakes on 4th and short: a careful one, a bold one (designed)
FG_FAKE_KINDS = (('pass', 0.65), ('run', 0.35))
FG_FAKE_KINDS_ALL = tuple(k for k, _s in FG_FAKE_KINDS)
FG_FAKE_RUN_SELL = 0.3           # the holder rises off the hold and goes (as the punter does, `PU.FAKE_RUN_SELL_SECONDS`)
FG_FAKE_TARGETS = ('lw1', 'lw2', 'le1', 'le2')


def chooseFake(kicking, ytg, rng):
    """Does the kicking team fake this field goal, and how: a kind, or None."""
    if ytg is None or ytg > FG_FAKE_MAX_YTG:
        return None
    bold = max(0.0, min(1.0, float(kicking.get('boldness', 0.5))))
    if rng.random() >= FG_FAKE_RATE[0] + (FG_FAKE_RATE[1] - FG_FAKE_RATE[0]) * bold:
        return None
    roll, acc = rng.random(), 0.0
    for kind, share in FG_FAKE_KINDS:
        acc += share
        if roll < acc:
            return kind
    return FG_FAKE_KINDS[-1][0]


class CoverWing(FS.Objective):
    """The edge man who saw the wing leave: get in front of him, play the ball if it comes, tackle him if he has it."""
    def __init__(self, wing):
        self.wing = wing

    def intent(self, a, field):
        return 'the wing'

    def target(self, a, field, at):
        real = getattr(field, 'field', field)
        if real.ball is not None:
            return FS.chaseBall(a, field)
        c = real.get(real.ballCarrier) if real.ballCarrier else None
        if c is not None and c.slot != 'h':
            if not hasattr(self, '_pursue'):
                self._pursue = FS.PursueBall()
            return self._pursue.target(a, field, at)
        w = real.get(self.wing)
        return None if w is None else (w.x + 1.0, w.y)       # between him and the goal


def _runEdge(field):
    """The edge with fewer of them on it."""
    right = sum(d.y > 0 for d in field.side(FS.DEFENSE))
    left = sum(d.y < 0 for d in field.side(FS.DEFENSE))
    return 'D-right' if right <= left else 'D-left'


def resolveFake(kicking, defending, rng, kind, los=30.0, ytg=3.0, hashY=0.0, recorder=None):
    """A fake field goal from snap to whistle, in the kicking team's frame: the holder throws ('pass') or keeps it ('run')."""
    import initiative as I
    field = FS.FieldState(lineOfScrimmage=los, rng=rng, hashY=hashY)
    field.kickPlay = True
    roles = alignFieldGoal(field, kicking, defending, rng)
    field.moveLog = []
    holdX, holdY = los - HOLD_DEPTH, 0.0
    field.kickPoint = (holdX + BLOCK_POINT_AHEAD, holdY)
    out = {'outcome': None, 'roles': roles, 'kind': 'fg', 'puntType': 'fake fg ' + kind, 'fake': kind, 'ytg': ytg,
           'points': 0, 'distance': round(FS.GOAL_LINE - holdX, 1)}
    # the kicking team sells the kick from the snap: the line protects as on a kick, the kicker takes his steps
    for slot in PROTECTION:
        a = field.get(slot)
        a.objective = PU.Shield(a.pos, holdsWidth=FG_SEAM_RUSH, punch=True, threats=('RushKick', 'PursueBall'))
        a.handsIn, a.chestToChest = True, True
    k = field.get('k')
    k.objective = KickerApproach(k.pos, (holdX - 0.6, holdY + (0.4 if k.y > holdY else -0.4)), FG_APPROACH_SECONDS)
    field.get('h').objective = PU.Hold('hold')
    if kind == 'pass':
        for w in ('lw1', 'lw2'):
            a = field.get(w)
            side = 1.0 if a.y >= 0.0 else -1.0
            a.objective = PU.FakeRoute((los + PU.FAKE_FLAT_DEPTH, a.y + side * PU.FAKE_FLAT_WIDTH),
                                       (los + PU.FAKE_FLAT_DEPTH + 10.0, a.y + side * (PU.FAKE_FLAT_WIDTH + 2.0)))
    # the defense rushes the kick until each man sees it: for a pass, when the kick should have come; for a run, as
    # the holder rises and goes
    reveal = FG_OPERATION_SECONDS if kind == 'pass' else FG_SNAP_SECONDS + FG_FAKE_RUN_SELL
    # ⚠️ ...EXCEPT THE MAN ACROSS FROM A WING WHO LEAVES (2026-10-02). Read only when the kick did not come (1.4 s), the
    # wings were three yards into the flat with nobody looking at them, and two pass fakes in three went for six. A wing
    # who releases instead of blocking IS the fake to the rushers outside the end, whom he runs past: they read it off
    # the release.
    releasing = ('lw1', 'lw2') if kind == 'pass' else ()
    for a in field.side(FS.DEFENSE):
        if a.slot.startswith('s'):
            before = PU.Hold('stay home')
        else:
            before = PU.RushKick()
            before.laneY = holdY + max(-PU.RUSH_LANE_WIDTH, min(PU.RUSH_LANE_WIDTH, (a.y - holdY) * PU.RUSH_LANE_SHARE))
            if FG_SEAM_RUSH:
                before.seam = _seamOf(field, a.y)
            a.chestToChest = True
        # outside the end on a releasing wing's side: the wing runs right past him
        wing = next((w for w in releasing if field.get(w).y * a.y > 0.0), None)
        end = field.get('le1' if a.y < 0.0 else 'le2')
        # ...and it happens in front of his eyes: one reaction time, not the punt return's three, whose men are turned
        # to set up the return and not looking at the ball (`PU.FAKE_READ`)
        sees = wing is not None and abs(a.y) > abs(end.y)
        a.objective = PU.ReadsTheFake(before, a.reaction if sees else reveal + PU.FAKE_READ * a.reaction,
                                      eligible=FG_FAKE_TARGETS + ('h',), then=CoverWing(wing) if sees else None)
    field.moveLog.append(('h', None, 'fake fg ' + kind))
    # the snap to the hold
    ls = field.get('ls')
    field.giveBall(None)
    field.ball = FS.BallInAir(frm='ls', to='h', at=(holdX, holdY), seconds=FG_SNAP_SECONDS, z=FG_CONTACT_Z,
                              origin=(ls.x, ls.y), z0=0.4, total=FG_SNAP_SECONDS)
    while field.ball is not None and field.ball.seconds > 1e-9:
        field.step(min(FS.STEP_SECONDS, field.ball.seconds))
    field.ball = None
    field.giveBall('h')
    h = field.get('h')
    remaining = 22.5
    if kind == 'run':
        setAt = field.clock + FG_FAKE_RUN_SELL
        while field.clock < setAt - 1e-9:
            field.step(min(FS.STEP_SECONDS, setAt - field.clock))
        # he takes the edge with fewer men on it; the defense keeps its read, the line keeps its men
        gap = _runEdge(field)
        keep = {slot: a.objective for slot, a in field.actors.items() if a.side == FS.DEFENSE}
        field.assignCarryObjectives('h', gap=gap, returning=True)
        for slot, job in keep.items():
            field.get(slot).objective = job
        for slot, a in field.actors.items():
            if a.side == FS.OFFENSE and slot != 'h' and isinstance(a.objective, FS.ReturnBlock) and a.engagedWith:
                a.objective.stalk = a.engagedWith           # on his man: he stays on him
        h.objective = FS.CarryTheBall(gap=gap, concept='sweep', meshSeconds=0.0, committed=True, tookIt=True)
        carried = I.carryUntilDown(field, 'h', rng, maxSeconds=remaining, recorder=recorder, startX=los,
                                   startEvent='handoff')
        out.update(gain=round(float(carried['yards']), 1), carrier='h', tackledBy=carried.get('tackledBy'),
                   touchdown=bool(carried.get('touchdown')), spotReal=carried.get('spotReal'),
                   fumble=carried.get('fumble'), possessionLost=bool(carried.get('possessionLost')))
    else:
        # he rises as the kick should come and throws: to the open man past the sticks if there is one
        throwAt = field.clock + (FG_OPERATION_SECONDS - FG_SNAP_SECONDS)
        h.objective = PU.Hold('fake')
        while field.clock < throwAt - 1e-9:
            field.step(min(FS.STEP_SECONDS, throwAt - field.clock))

        def openness(r):
            return min((_m.hypot(d.x - r.x, d.y - r.y) for d in field.side(FS.DEFENSE)), default=20.0)
        targets = [field.get(s) for s in FG_FAKE_TARGETS]
        to = max(targets, key=lambda r: openness(r) + (2.0 if r.x >= los + ytg else 0.0)).slot
        r = field.get(to)
        aim = (r.x, r.y)
        T = 1.0
        for _ in range(3):
            T = FS.chooseFlight(h, (h.x, h.y), aim, r, field=field)
            aim = (r.x + r.vxs * T, r.y + r.vys * T)
        acc = _share(getattr(h, 'accuracy', 80.0))
        miss = rng.gauss(0.0, 0.6 + 2.0 * (1.0 - acc))
        ang = rng.random() * 2.0 * _m.pi
        aim = (aim[0] + miss * _m.cos(ang), aim[1] + miss * _m.sin(ang))
        field.giveBall(None)
        field.throw('h', to, aim, T, z=FS.THROW_Z_CHEST)
        field.moveLog.append(('h', to, 'fake throw'))
        while field.ball is not None and field.ball.seconds > 1e-9:
            field.step(min(FS.STEP_SECONDS, field.ball.seconds))
        result, who, _dR, _dD = FS.resolveArrival(field, rng)
        field.ball = None
        out['target'] = to
        if result == 'complete':
            catcher = field.get(to)
            field.assignCarryObjectives(to)
            carried = I.carryUntilDown(field, to, rng, maxSeconds=remaining, recorder=recorder, startX=catcher.x,
                                       startEvent='catch')
            out.update(caught=True, tackledBy=carried.get('tackledBy'), touchdown=bool(carried.get('touchdown')),
                       spotReal=carried.get('spotReal'), fumble=carried.get('fumble'),
                       possessionLost=bool(carried.get('possessionLost')))
            out['gain'] = round(float(out['spotReal']) - los, 1) if out.get('spotReal') is not None else 0.0
        elif result == 'intercepted' and who:
            info = I.runItBack(field, who, rng, startEvent='interception')
            out.update(intercepted=who, possessionLost=True, gain=0.0, spotReal=(info or {}).get('spotReal'),
                       touchdown=bool((info or {}).get('touchdown')))
        else:
            out.update(caught=False, gain=0.0, spotReal=los)
    gain = float(out.get('gain') or 0.0)
    converted = gain >= ytg and not out.get('possessionLost')
    if out.get('touchdown') and not out.get('possessionLost'):
        out['outcome'] = 'fake ' + kind + ', touchdown'
        out['points'] = 6
    elif out.get('intercepted'):
        out['outcome'] = 'fake ' + kind + ', intercepted'
    elif converted:
        out['outcome'] = 'fake ' + kind + ', converted'
    else:
        out['outcome'] = 'fake ' + kind + ', stopped'
    out['converted'] = converted
    return out


def _tryOver(out):
    """A blocked extra point, read as a try: dead wherever it ended, unless the defense scored off it."""
    o = out.get('outcome') or ''
    out.pop('spotReal', None)
    out['points'] = 0
    if o == 'blocked, returned' and out.get('touchdown'):
        out.update(outcome='blocked, returned for two', defensePoints=XP_DEFENSE_RETURN_POINTS)
    elif o == 'blocked, safety':
        out.update(outcome='blocked, safety on the try', defensePoints=XP_DEFENSE_SAFETY_POINTS)
    else:
        out.update(outcome='blocked, try over', defensePoints=0, touchdown=False)
    return out


def _blockedKick(field, rng, holdX, holdY, out, los, recorder):
    """Off a rusher's hands and loose behind the line: whoever gets it, gets it."""
    import initiative as I
    rnd = FS.sideRandom(field, 'blocked', round(field.clock, 4)) or rng
    ang = _m.pi + _m.pi * (rnd.random() - 0.5) * 1.2       # mostly back toward the kicking team's goal (-x)
    sp = 4.0 + 8.0 * rnd.random()
    field.giveBall(None)
    field.ball = None
    field.looseBall = FS.LooseBall(holdX + BLOCK_POINT_AHEAD, holdY, 1.2, sp * _m.cos(ang), sp * _m.sin(ang),
                                   2.0 + 3.0 * rnd.random())
    for a in field.actors.values():
        a.objective, a.assignment = FS.ChaseLooseBall(), None
        a.engagedWith, a.engagedSeconds = None, 0.0
    t0, end = field.clock, None
    while end is None and field.clock - t0 < BLOCKED_MAX_SECONDS:
        field.step()
        end = FS.looseBallStep(field, FS.STEP_SECONDS)
    lb = field.looseBall
    field.looseBall = None
    kind_, who = end or ('dead', None)
    a = field.get(who) if who else None
    spot = round(field.realX(lb.x), 1)
    out['points'] = 0
    if lb.x <= FS.OWN_GOAL and (kind_ == 'out' or (a is not None and a.side == FS.OFFENSE)):
        out.update(outcome='blocked, safety', safety=True, spotReal=FS.OWN_GOAL)
    elif a is not None and a.side == FS.DEFENSE and kind_ == 'scoop':
        info = I.runItBack(field, a.slot, rng, startEvent='recovery', recorder=recorder)
        out.update(outcome='blocked, returned', recoveredBy=a.slot, spotReal=(info or {}).get('spotX'),
                   touchdown=bool((info or {}).get('touchdown')), returnYards=(info or {}).get('yards'))
    elif a is not None and a.side == FS.DEFENSE:
        out.update(outcome='blocked, recovered', recoveredBy=a.slot, spotReal=spot)
    elif a is not None:
        out.update(outcome='blocked, kicking team recovered', recoveredBy=a.slot, spotReal=spot)
    else:
        out.update(outcome='blocked, ' + kind_, spotReal=spot)
    field.moveLog.append((who or out.get('blockedBy'), None, 'blocked ' + kind_))
    return out


# ── harness ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def launchAngle(kicker, distance) -> float:
    """The arc he means to put on it: high when the distance is well inside his range, flattening to the long-kick
    angle as he gets to the end of it."""
    share = distance / max(1.0, kickRange(kicker))
    w = max(0.0, min(1.0, (share - FG_FLATTEN_FROM) / (1.0 - FG_FLATTEN_FROM)))
    return FG_ANGLE_SHORT + (FG_ANGLE - FG_ANGLE_SHORT) * w


def kickRange(kicker) -> float:
    """The longest field goal his kick clears the bar from, on a still day, struck true."""
    path = flight(0.0, 0.0, kickSpeed(kicker), FG_ANGLE, 0.0)
    return max((p[1] for p in path if p[3] >= CROSSBAR), default=0.0)


def harnessExtraPoint(rng):
    """One extra point's inputs from the real rosters: (kicking, defending, los, hashY), snapped from the 15."""
    import realroster_check as RC
    kicking, defending = PU.harnessTeam(rng, RC.P), PU.harnessTeam(rng, RC.P)
    return kicking, defending, FS.GOAL_LINE - XP_LINE_TO_GOAL, 0.0


def harnessFieldGoal(rng, distance=None, inRange=False):
    """One kick's inputs from the real rosters: (kicking, defending, los, hashY). `distance` is the kick's (the line
    plus 17); left None, a field goal from 20 to 59 yards."""
    import realroster_check as RC
    import types
    d = distance if distance is not None else 20.0 + 40.0 * rng.random()
    for _ in range(200):
        kicking = PU.harnessTeam(rng, RC.P)
        kd = kicking['attrs']['k']
        k = types.SimpleNamespace(legStrength=kd.get('legStrength', 77.0), skills=kicking.get('skills'))
        # `inRange`: as a coach would, send out only a kicker whose leg reaches it
        if not inRange or kickRange(k) >= d:
            break
    defending = PU.harnessTeam(rng, RC.P)
    los = FS.GOAL_LINE - (d - HOLD_DEPTH - POSTS_BEHIND_GOAL)
    hashY = rng.choice((-1.0, 0.0, 1.0)) * 3.08
    return kicking, defending, los, hashY
