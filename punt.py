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
PUNTER_DEPTH = 14.0              # yards behind the line the punter stands (NFL p50 14.0 at the snap)
SNAP_SECONDS = 0.86              # the long snap's flight
CATCH_TO_KICK_SECONDS = 1.27     # the punter's catch, his steps and the drop to his foot
PUNTER_STEP_YARDS = 1.5          # ...those steps
# ⚠️ BACKED UP, HE STANDS AT THE BACK OF HIS END ZONE (owner, 2026-12-06: a punt from the own 2 had the punter lined up
# behind the end zone, then stepping into it and turning round to kick). Fourteen yards back from the 2 is two yards past
# the end line; he stands this far inside it instead, and his steps go forward from wherever he stands (`Punter.target`).
PUNTER_END_LINE_ROOM = 1.0
PUNTER_DROP_SECONDS = 0.3        # ...and the last of it, the ball held out and dropped to his foot (`Punter.pace`)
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
PUNT_DISTANCE_YTE = int(FS._os.environ.get('FLOOS_PUNT_DISTANCE_YTE', '75'))           # this far from their goal, he just kicks it as far as he can
PUNT_POOCH_ZONE = int(FS._os.environ.get('FLOOS_PUNT_POOCH_ZONE', '10'))             # a full kick that would land inside their 10 is a pooch instead...
PUNT_POOCH_LAND_KEEP = (-0.25, 0.75)   # the share of its forward speed an end-over-end ball keeps as it lands
PUNT_POOCH_TARGET = int(FS._os.environ.get('FLOOS_PUNT_POOCH_TARGET', '11'))           # ...taking something off it to come down at their 11 (2026-10-15; was 13), so the miss
                                 # that carries and the forward bounce both stay out of the end zone
PUNT_COFFIN_TARGET = 6           # the coffin corner: out of bounds this far from their goal
PUNT_COFFIN_ELECT = (0.10, 0.45) # base willingness, and how much flair adds (legacy chooser)
PUNT_DANGER_BURST = 82.0         # a returner this explosive gets kicked away from: a directional punt
PUNT_DIRECTIONAL_NUMBERS = 8.0   # a directional punt is aimed this far inside the sideline: the numbers
PUNT_SIDELINE = FS._os.environ.get('FLOOS_PUNT_SIDELINE', '1') not in ('0', 'False')   # (`choosePunt`)
PUNT_SIDELINE_ODDS = float(FS._os.environ.get('FLOOS_PUNT_SIDELINE_ODDS', '0.3'))     # the roll, an average returner/punter
PUNT_SIDELINE_DANGER = 1.0       # how hard a dangerous returner tilts it (per 20 burst over 80, e-fold)
PUNT_FLATTEN_TO_REACH = FS._os.environ.get('FLOOS_PUNT_FLATTEN', '1') not in ('0', 'False')   # (`kickPunt`)
PUNT_SIDELINE_FULL = FS._os.environ.get('FLOOS_PUNT_SIDELINE_FULL', '1') not in ('0', 'False')   # (`kickPunt`)
PUNT_SIDELINE_INSIDE = float(FS._os.environ.get('FLOOS_PUNT_SIDELINE_INSIDE', '3.0'))  # yards inside the boundary he aims

# ── the return team ─────────────────────────────────────────────────────────────────────────────────────────────────
PR_DEPTH = 40.0                  # how deep the returner sets, from the line
PR_MIN_FROM_GOAL = 10.0          # ...but never deeper than his own 10
PR_CATCH_Z = 1.2                 # he catches it at his chest
PR_DECIDE_SECONDS = 1.2          # he makes his call this long before it comes down
PR_LET_INSIDE = 10.0             # inside his own 10 he lets it go: it may reach the end zone
PR_FAIR_YARDS = (2.0, 6.5)       # coverage this close when it comes down means a fair catch: a bold man, a careful one
PR_FAIR_DICE = FS._os.environ.get('FLOOS_PR_FAIR_DICE', '1') not in ('0', 'False')   # the call is a roll (`Returner`)
PR_FAIR_CUSHION = (float(FS._os.environ.get('FLOOS_PR_FAIR_BOLD', '2.0')),
                   float(FS._os.environ.get('FLOOS_PR_FAIR_CAREFUL', '5.5')))   # yards: even odds, a bold man, a careful one
PR_SIDELINE_LET = FS._os.environ.get('FLOOS_PR_SIDELINE_LET', '1') not in ('0', 'False')   # (`Returner.decide`)
PR_SIDELINE_LET_YARDS = float(FS._os.environ.get('FLOOS_PR_SIDELINE_LET_YD', '6.0'))   # this close to the boundary...
PR_SIDELINE_LET_ODDS = 0.9                     # ...a careful returner lets it go this often (a bold one 40% less)
PR_FAIR_SPREAD = 1.5             # yards: how sharply the odds turn about it
PR_REACH_SLACK = 0.6             # how far off the ball he can be at the catch and still field it, past his standing reach
# a muff: legacy rates (BDB 2022: 2.6% of punts end muffed), on the man's hands and the ball's hang
PR_MUFF_BASE = 0.012
PR_MUFF_HANDS = 0.035            # added at hands 60, nothing at 100
PR_MUFF_HANG = 0.020             # per second of hang past 4.0
PR_MUFF_TRAFFIC = 0.020          # a gunner on him as it comes down...
PR_MUFF_FOCUS = 0.8              # focus 60 muffs 1.8x the figure at 80, focus 100 0.2x (`_muffs`)
PR_READ_ERROR = FS._os.environ.get('FLOOS_PR_READ_ERROR', '1') not in ('0', 'False')   # (`Returner.decide`)
PR_READ_SD = (3.0, 0.5)          # yards of error in the cushion he reads: at vision and instinct 60, and at 100
# ⚠️ THE ROLL ABOVE IS A PUNT RETURN'S, AND NOT EVERY CATCH IS ONE (`bdb_muffs.py`, 2018-20, per ball fielded): a punt the
# returner means to run with is muffed 6.35% of the time; a FAIR CATCH none in 1,640 -- he is set, nobody can hit him,
# there is no run to look to; a deep KICKOFF 1.49% -- end over end, a truer ball than a punt turning over, and the
# coverage still 35 yards off. The muff is a roll here, not hands meeting a ball, so each kind of catch takes the
# punt return's roll at its measured share rather than terms of its own invented to land there.
MUFF_SHARE = {'punt': 1.0, 'fair': 0.0, 'kickoff': 1.49 / 6.35}
MUFF_REBOUND = 0.25              # the share of its speed a muffed punt keeps off his body, rebounding
MUFF_SCATTER = 70.0              # ...turned this many degrees either way off straight back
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

# ── the rush ────────────────────────────────────────────────────────────────────────────────────────────────────────
# ⚠️ THE RETURN TEAM'S CALL, AS THE NFL MAKES IT (BDB 2022, `tools/nfl_reference/bdb_punt_rush.py`): half of all punts
# face no rush, a third one or two men off the edges, one in nine three to five, one in fifteen six or more -- and the
# mix barely moves with field position. A play-call frequency like any other call, not a physics constant. What a rush
# DOES -- whether a man gets home -- is the field's: a shield of bodies, the punter's operation and the ball's flight.
PUNT_RUSH_CALLS = (('safe', 0.50), ('edge', 0.32), ('heavy', 0.11), ('block', 0.07))
PUNT_RUSHERS = {'safe': (), 'edge': ('f1', 'f6'), 'heavy': ('f1', 'f2', 'f5', 'f6', 'f3'),
                'block': ('f1', 'f2', 'f3', 'f4', 'f5', 'f6', 'f7', 'f8')}
BLOCK_POINT_YARDS = 1.0          # the ball leaves his foot about this far in front of him: where a rush aims
RUSH_LANE_SHARE = 0.5            # a rusher keeps this share of his split as his lane in...
RUSH_LANE_WIDTH = 3.0            # ...no wider than this either side of the punter
SEAM_AIM = 1.0                   # a seam rusher aims this far through the gap between his two men (designed)...
SEAM_THROUGH = 0.5               # ...until he is this far past their depth, then goes for the kick (designed)
# ⚠️ THE LINE PROTECTS UNTIL THE KICK, GIVING GROUND -- MEASURED (NFL BDB 2022, `tools/nfl_reference/bdb_punt_line_release.py`,
# 2018): the five men nearest the ball are still BEHIND the line of scrimmage 2.0 s after the snap, a median 2.8 yards
# back against no rush and 4.7 against six or more. A designed release at 0.8 s (written when no rush of any size ever
# got home) sent them downfield while eight men were still coming, and the all-out call blocked 6% of punts. They go
# into coverage at the kick (`_afterKickJobs`).
LINE = ('ls', 'pg1', 'pg2', 'pt1', 'pt2')
PROTECTION = LINE + ('pw1', 'pw2', 'pp')    # the line, the wings and the personal protector
SHIELD_SLIDE_YARDS = 12.0        # a protector picks up a rusher coming within this of his spot: from the snap
SHIELD_ZONE_OVERLAP = 1.0        # a wing helps this far across the middle; past it the man is the other side's
SHIELD_CHASE_YARDS = 3.0         # a man who beats him is still his while he is this close (designed)
# the snap: NFL BDB 2022 marks 7% of punt snaps low, high or wide, and fielding one costs the punter LITTLE -- operation
# p50 2.13 s on a good snap, 2.16 low or wide, 2.23 high (p75 2.31). A first guess of a quarter to six tenths of a second
# put every edge-rush block on a bad snap (12 of 35 blocked against the NFL's ~1.5%); this is the measured cost.
PUNT_BAD_SNAP = 0.066
PUNT_BAD_SNAP_SECONDS = (0.03, 0.18)
# ⚠️ HE HURRIES FOR HOW MANY ARE COMING, NOT FOR HOW CLOSE THE NEAREST IS. NFL BDB 2022 (`bdb_punt_rush.py`): operation p50
# 2.15 s against no rush, 2.14 / 2.11 / 2.11 / 2.12 / 2.10 against one to five, 2.08 against six or more -- about a
# hundredth of a second per man -- and the kick comes up about 4% short (46 yards to 44). It used to key on a rusher
# within four yards of where the punter caught the snap, which no rusher ever is (they are twelve away at the catch),
# so it never fired, and an eight-man rush met the same leisurely 2.13 s as nobody.
PUNT_HURRY_RUSHERS = 7           # a rush this big or bigger hurries him all the way...
PUNT_HURRY_SECONDS = 0.07        # ...which takes this off his operation
PUNT_HURRY_SPEED = 0.96          # ...and this share off the kick
BLOCKED_MAX_SECONDS = 8.0        # a guard on a blocked ball, not a rule


def _share(v, lo=60.0, hi=100.0):
    return max(0.0, min(1.0, (float(v) - lo) / (hi - lo)))


def _lerp(pair, t):
    return pair[0] + (pair[1] - pair[0]) * t


# ── the kick ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def kickSpeed(punter) -> float:
    """How fast his best kick comes off his foot, in yards per second: his leg."""
    return (_lerp((PUNT_SPEED_FLOOR, PUNT_SPEED_CEIL), _share(getattr(punter, 'legStrength', 75.0), 50.0, 100.0))
            * float(getattr(punter, 'distanceMult', 1.0) or 1.0) ** 0.5)   # the day's `puntDistance`: carry goes with v^2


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
    if PUNT_SIDELINE:
        # ⚠️ HE KICKS TO THE SIDELINE ON A ROLL, FROM ANYWHERE (owner, 2026-10-15: *"ok lets continue with punter
        # placement"*). NFL 2018-20 punters put 9-12% of punts out of bounds from every part of the field -- from their own
        # 10 as from midfield -- and get 10-18% downed; the sim kicked away only from a returner past `PUNT_DANGER_BURST`
        # and only from midfield, so 0% went out from inside his own 25 and 81% of those were returned (NFL 61%). He
        # chooses: the more dangerous the returner and the more careful the punter (his discipline against his flair),
        # the likelier he aims a few yards inside the boundary instead of booming it at the man; where it lands -- out,
        # or in near the sideline for the coverage -- is his accuracy (`kickPunt`'s direction error).
        burst = FS.burstRating(returner.agility, returner.power) if returner is not None else 80.0
        care = 0.5 + 0.5 * ((1.0 - FS.recklessOf(punter)) - FS.flairOf(punter))
        odds = PUNT_SIDELINE_ODDS * _m.exp(PUNT_SIDELINE_DANGER * (burst - 80.0) / 20.0) * (0.5 + care)
        if rng.random() < min(0.95, odds):
            edge = hi if toBoundary > 0 else lo
            return 'directional', None, edge - toBoundary * PUNT_SIDELINE_INSIDE
    if yte >= PUNT_DISTANCE_YTE:
        return 'distance', None, 0.0
    if not PUNT_SIDELINE and returner is not None and FS.burstRating(returner.agility, returner.power) >= PUNT_DANGER_BURST:
        edge = hi if toBoundary > 0 else lo
        return 'directional', None, edge - toBoundary * PUNT_DIRECTIONAL_NUMBERS
    return 'standard', None, 0.0


# ⚠️ A BLOCKER CANNOT LAY OUT AND LEAP AT ONCE. The block tests took his full layout sideways (`FS.layoutReach`) AND his
# full leap (`FS.jumpCeiling`) together, so a man diving flat across the ball's path was credited with hands at the top
# of a jump: a field goal rush blocked from 2.2 yards off a ball already two yards up, one kick in seven, where the NFL
# has a defender within 2.5 yards of the ball at the kick on one kick in ten and blocks 1.4%. A man laid out has his
# hands about chest high; going up he reaches no further sideways than he does standing.
BLOCK_LAYOUT_Z = 1.2             # hands at full layout (designed)


def blockReach(a, z):
    """How far off the ball's path he can get a hand on it at height `z`: his layout low, narrowing to his standing
    reach at his standing hand height, that reach up to the top of his leap, and nothing above it."""
    if z > FS.jumpCeiling(a):
        return 0.0
    stand, lay, top = FS.standingCatchReach(a), FS.layoutReach(a), FS.reachCeiling(a)
    if z <= BLOCK_LAYOUT_Z:
        return lay
    if z >= top:
        return stand
    return lay + (stand - lay) * (z - BLOCK_LAYOUT_Z) / max(1e-6, top - BLOCK_LAYOUT_Z)


BLOCK_WINDOW_SECONDS = 0.5       # long enough for any kick to climb past every pair of hands
BLOCK_DT = 0.01
# ⚠️ HE CANNOT REACH FOR A BALL HE HAS NOT SEEN YET (2026-10-02). Both block tests let a rusher put his hands anywhere in
# his whole envelope -- laid out low, a step and a lean to the side, up at the top of his leap -- at whatever instant the
# ball passed, which is perfect foresight of a kick nobody has seen leave the foot. Until his reaction time has passed
# (`FS.reactionOf`: 0.20-0.45 s) his hands are where he already put them: up, over his own body, his leap timed to the
# kick. Only then can he go for where the ball is actually going. A punt reaches a man two or three yards from the
# punter in about a tenth of a second, so it is blocked by hands already in its lane; a field goal passes the rush
# later. One test for both kicks (`PUNT_SHARED_BLOCK_TEST`).
# ⚠️ OFF, AND NOT DECIDED (2026-10-02): measured through one probe, same seeds, 2,000 punts a rush call and 300 kicks a
# distance (edge / heavy / all-out punt; field goal at 32 / 42 / 52; NFL 0.45-1.5 / 3.06 / 2.25 and 0.8 / 1.4 / 1.7):
#   the committed tests (punt frozen `blockedBy`, FG moving)      0.05 / 6.15 / 0.85      0.67 / 0.33 / 1.33
#   shared, hands straight up until reaction                      0.25 / 5.20 / 6.45      0 / 0 / 0
#   shared, hands on the expected kick until reaction             0.40 / 23.5 / 14.0      4.3 / 4.7 / 6.0
# Up over his body is too little for a field goal and on the expected path is near-perfect foresight for both: at a few
# yards the real kick barely strays from the expected one. How far toward the expected kick a man reaches before he has
# seen the real one lies between the two, and picking it would be picking a number to land a rate -- owner's call.
# ⚠️ Note the committed frozen test blocks an all-out rush a seventh as often as a five-man one.
BLOCK_SEES_IT_LATE = False
PUNT_SHARED_BLOCK_TEST = False   # a punt is judged by `blockedOnTheRise`, as a field goal is (False: the frozen `blockedBy`)


# ⚠️ AND WHERE HE PUTS THEM IS WHERE THE KICK IS SUPPOSED TO GO. Hands only straight up over his body blocked no field
# goal at all (0 in 900) while punts doubled: a field goal blocker is three to five yards from the ball as it is struck
# (`bdb_fg.py`), and commits to it the way every blocker does -- to the kick he expects. A field goal is a fixed hold
# aimed at the posts; a punt's drop, kind and direction vary. So before he has seen it his hands go to the expected
# kick's path, as near it as his reach gets them, and the real ball is blocked if it comes through his hands there: how
# far the real kick strays from what he expected is what separates the two, not a rule for each.
BLOCK_HAND_SPAN = 0.3            # yards: the ball through his two hands, spread (designed)


class _NoError:
    """An rng whose every error is zero: the kick as it is meant, which is the one a rusher expects."""
    def gauss(self, mu, sd):
        return mu

    def random(self):
        return 0.5

    def choice(self, seq):
        return seq[0]


def committedReach(a):
    """How far off the ball a man can be and still have it hit his hands before he has seen it: arms up over his body."""
    return FS.BODY_RADIUS + FS.armsOf(getattr(a, 'reach', 80.0))


def _committedHands(r, rx, ry, e):
    """Where his hands are, before he has seen the kick: on the expected path at `e` (x, y, z), or as near it as he
    reaches."""
    top = FS.jumpCeiling(r)
    hz = min(e[2], top)
    dx, dy = e[0] - rx, e[1] - ry
    dh = _m.hypot(dx, dy)
    reach = blockReach(r, hz) if hz < top else FS.standingCatchReach(r)
    if dh <= reach or dh < 1e-9:
        return e[0], e[1], hz
    return rx + dx / dh * reach, ry + dy / dh * reach, hz


def blockedOnTheRise(field, ball, expected=None):
    """Does a rusher get a hand on a kick as it rises: the slot of the first man who does, or None. The field goal's
    test (`fieldgoal.blockedAt`, which rolls each chance since 2026-11-23); a punt keeps its own for now (`blockedBy`).

    ⚠️ IT IS GEOMETRY, AND HE IS STILL COMING. A man who can get a hand on the ball at the height it passes him
    (`blockReach`) has a chance at it, and how often one can is the protection, the operation and the rushers' legs.
    Tested at the instant of the kick, a man was frozen where he stood -- but the ball takes a fifth of a second to climb
    past a man four or five yards out, and an NFL field goal blocker is a median 4.3 yards from the ball as it is struck
    (`bdb_fg.py`, 61 blocks): he carries on at the speed he had."""
    chances = blockChances(field, ball, expected, first=True)
    return chances[0][1] if chances else None


def blockChances(field, ball, expected=None, first=False):
    """Every rusher who can get a hand on the kick as it rises: [(when, slot, squareness)], soonest first. `squareness`
    is how squarely the ball comes at him, 0-1: one less the tightest it passes him over the window, as a share of what
    he can reach at its height -- his reach to the side, and above his standing hands, how far up his leap it is. Through
    his body is near 1; off his fingertips at full stretch, or at the top of his jump, near 0. `first`: only the soonest
    man (no squareness), as the test has always been."""
    # ⚠️ AND HE HAS TO BE IN FRONT OF IT. The ball starts at the foot, low enough for anybody laid out to reach, so a man
    # beside or behind the punter counted as blocking it the instant it was struck: the all-out punt rush blocked 18.6%,
    # with our rushers exactly as near the punter as the NFL's (its blocked punts have a man a median 2.3 yards away).
    # A block is a man the ball is coming AT.
    b0, b1 = ball.posAt(0.0), ball.posAt(min(0.05, ball.total))
    h = _m.hypot(b1[0] - b0[0], b1[1] - b0[1])
    if h < 1e-9:
        return []
    ux, uy = (b1[0] - b0[0]) / h, (b1[1] - b0[1]) / h
    best, out = None, []
    for r in field.actors.values():
        if not isinstance(getattr(r, 'objective', None), RushKick) or r.downFor > 0.0:
            continue
        vx, vy = getattr(r, 'vxs', 0.0), getattr(r, 'vys', 0.0)
        top, stand = FS.jumpCeiling(r), FS.reachCeiling(r)
        t, hitAt, tight = 0.0, None, 1.0
        while t <= min(BLOCK_WINDOW_SECONDS, ball.total) and (not first or best is None or t < best[0]):
            bx, by, bz = ball.posAt(t)
            if bz > top:
                break                                  # past the top of his leap, still climbing
            rx, ry = r.x + vx * t, r.y + vy * t
            if (rx - bx) * ux + (ry - by) * uy < 0.0:
                t += BLOCK_DT
                continue                               # it is already past him, or he is beside the foot
            d = _m.hypot(rx - bx, ry - by)
            if BLOCK_SEES_IT_LATE and t < getattr(r, 'reaction', 0.0):
                if expected is not None:
                    hx, hy, hz = _committedHands(r, rx, ry, expected.posAt(min(t, expected.total)))
                    hit = _m.sqrt((bx - hx) ** 2 + (by - hy) ** 2 + (bz - hz) ** 2) <= BLOCK_HAND_SPAN
                else:
                    hit = d <= min(blockReach(r, bz), committedReach(r))
            else:
                hit = d <= blockReach(r, bz)
            if hit:
                if hitAt is None:
                    hitAt = t
                    if first:
                        break
                reach = blockReach(r, bz)
                leap = max(0.0, (bz - stand) / max(1e-6, top - stand))
                tight = min(tight, max(d / max(1e-6, reach), leap))
            t += BLOCK_DT
        if hitAt is not None:
            out.append((hitAt, r.slot, max(0.0, 1.0 - tight)))
            if first and (best is None or hitAt < best[0]):
                best = (hitAt, r.slot)
    out.sort()
    return out


def blockedBy(field, punter, ball):
    """Does a rusher get a hand on it: the slot of the man who blocks it, or None.

    ⚠️ IT IS GEOMETRY AT THE INSTANT OF THE KICK. The ball leaves his foot rising at the punt's angle; a man in its path
    who can reach it there -- laterally his layout, vertically as high as he can get his hands going up for it
    (`FS.jumpCeiling`) -- blocks it. Nothing rolls a block rate: a rush that gets home blocks the punt, one that does not,
    does not, and how often it gets home is the shield, the operation and the rushers' legs.

    ⚠️ NOT THE FIELD GOAL'S TEST (`blockedOnTheRise`), AND THE DIFFERENCE IS OPEN. A punt is blocked by a man laying out
    across the ball just off the foot; carried forward at his speed, as a field goal blocker is, our rushers 2.8-3.7
    yards out met the punt at the top of their leap a tenth of a second after the foot and the all-out rush blocked one
    punt in five (NFL blocked punts: a man a median 2.3 yards from the punter as he kicks, `bdb_punt_rush_track.py`).
    This frozen test is the one the punt's block rates were measured on. It still lets a man lay out and leap at once
    (`blockReach` says he cannot); reconciling the two is open."""
    vx, vy, vz = ball.velAt(0.0)
    h = _m.hypot(vx, vy)
    if h < 1e-6:
        return None
    ux, uy = vx / h, vy / h
    for r in field.side(FS.OFFENSE):
        if not isinstance(getattr(r, 'objective', None), RushKick) or r.downFor > 0.0:
            continue
        along = (r.x - punter.x) * ux + (r.y - punter.y) * uy
        if along < 0.0 or along > 3.0:
            continue                                   # behind the punter, or too far in front to reach it rising
        side = abs((r.x - punter.x) * -uy + (r.y - punter.y) * ux)
        # ⚠️ HE LAYS OUT FOR IT: a punt blocker leaves his feet, arms out across the ball's path, so his reach is his
        # layout (`FS.layoutReach`, the diving catch's), not what he reaches standing. On his feet only, the rush got
        # as close as the NFL's (4-4.5 yards at the kick) and blocked a tenth as many.
        if side > FS.layoutReach(r):
            continue
        t = along / h
        z = ball.z0 + vz * t - 0.5 * FS.GRAVITY_YPSS * t * t
        if z <= FS.jumpCeiling(r):
            return r.slot
    return None


def _blocked(field, rng, p, blocker, out, los, recorder):
    """The ball is off the rusher's hands and loose behind the line: whoever gets it, gets it."""
    import initiative as I
    rnd = FS.sideRandom(field, 'blocked', round(field.clock, 4)) or rng
    ang = _m.pi * (rnd.random() - 0.5) * 1.2           # mostly back toward the kicking team's goal (+x here)
    sp = 4.0 + 8.0 * rnd.random()
    field.giveBall(None)
    field.looseBall = FS.LooseBall(p.x - BLOCK_POINT_YARDS, p.y, 1.2, sp * _m.cos(ang), sp * _m.sin(ang),
                                   2.0 + 3.0 * rnd.random())
    for a in field.actors.values():
        a.objective, a.assignment = FS.ChaseLooseBall(), None
        a.engagedWith, a.engagedSeconds = None, 0.0
    t0 = field.clock
    end = None
    while end is None and field.clock - t0 < BLOCKED_MAX_SECONDS:
        field.step()
        b = field.looseBall
        if b.x >= FS.GOAL_LINE and not FS.inBounds(b.pos, field):
            end = ('safety', None)
            break
        end = FS.looseBallStep(field, FS.STEP_SECONDS)
    lb = field.looseBall
    field.looseBall = None
    kind_, who = end or ('dead', None)
    a = field.get(who) if who else None
    if kind_ == 'out':
        kind_ = 'safety' if lb.x >= FS.GOAL_LINE else 'out'
    if kind_ == 'safety':
        out.update(outcome='blocked, safety', spotReal=FS.OWN_GOAL, safety=True)
    elif a is not None and a.side == FS.OFFENSE and kind_ == 'scoop':
        # the return team picks it up running: a return, a touchdown if nobody catches him
        field.los = a.x - FS.RUN_THROUGH_YARDS
        field.giveBall(a.slot)
        field.assignCarryObjectives(a.slot, returning=True)
        carried = I.carryUntilDown(field, a.slot, rng, maxSeconds=15.0, recorder=recorder, startX=a.x,
                                   startEvent='recovery')
        out.update(outcome='blocked, returned', returnYards=round(float(carried['yards']), 1),
                   spotReal=carried.get('spotReal'), touchdown=bool(carried.get('touchdown')), recoveredBy=a.slot)
    elif a is not None and a.side == FS.OFFENSE:
        td = lb.x >= FS.GOAL_LINE
        out.update(outcome='blocked, recovered', recoveredBy=a.slot, touchdown=td,
                   spotReal=round(field.realX(min(lb.x, FS.GOAL_LINE)), 1))
    else:
        # the kicking team has it, short of the sticks on fourth down: the return team's ball where it lies
        # (in their own end zone that is a safety)
        if lb.x >= FS.GOAL_LINE:
            out.update(outcome='blocked, safety', spotReal=FS.OWN_GOAL, safety=True)
        else:
            out.update(outcome='blocked, kicking team recovered', recoveredBy=who,
                       spotReal=round(field.realX(lb.x), 1))
    field.moveLog.append((who or blocker, None, 'blocked ' + kind_))
    if out.get('spotReal') is not None:
        out['net'] = round(float(out['spotReal']) - los, 1)
    return out


def kickPunt(field, punter, kind, aimX, aimY, rng, speedShare=1.0):
    """He kicks it. Returns (BallInAir, details), in the return team's frame (`resolvePunt`)."""
    acc = _share(getattr(punter, 'accuracy', 80.0))
    base = kind
    if kind == 'directional' and PUNT_SIDELINE_FULL:
        # ⚠️ A SIDELINE PUNT KEEPS HIS LEG (2026-10-15, owner: *"lets try to close the punt distance gap"*): at the
        # placed kick's steeper 58 degrees and 97% of his speed, a sideline punt from deep went 40 yards against the boom's
        # 52.5 -- and 36% of punts from deep were sideline punts. He kicks the kick he would have kicked, aimed outside.
        base = 'standard'
    angle = PUNT_ANGLE[base] + (PUNT_HANG_TIME_DEGREES if 'hang_time' in (getattr(punter, 'skills', None) or ()) else 0.0)
    vmax = kickSpeed(punter)
    vmax *= speedShare                                # a hurried kick has a little less on it
    if aimX is not None:
        d = _m.hypot(aimX - punter.x, aimY - punter.y)
        if PUNT_FLATTEN_TO_REACH:
            # ⚠️ A PLACED KICK HE CANNOT REACH AT ITS ANGLE HE KICKS FLATTER (2026-10-15, the punt distance gap): a pooch
            # aimed at their 10 from his own 40 is 64 yards from his foot, more than most legs carry at 62 degrees, so it
            # was capped at his leg and came down at the 13.5 on average. He brings it down toward the standard punt's
            # angle until his leg reaches it.
            while angle > PUNT_ANGLE['distance'] and speedFor(d, angle) > vmax:
                angle -= 1.0
        v = min(vmax, speedFor(d, angle))
    else:
        v = vmax * (PUNT_DIRECTIONAL_SPEED if (kind == 'directional' and not PUNT_SIDELINE_FULL) else 1.0)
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
    path = getattr(ball, 'path', None)
    if path:
        # a ball flown through the air (`fieldgoal.KickedBall`, a kickoff): the last time it is above his chest
        prev = None
        for p in path:
            if prev is not None and prev[3] >= PR_CATCH_Z > p[3] and p[3] < prev[3]:
                f = (prev[3] - PR_CATCH_Z) / max(1e-9, prev[3] - p[3])
                return min(ball.total, prev[0] + (p[0] - prev[0]) * f)
            prev = p
        return ball.total
    vz0 = ball._vz0()
    g = FS.GRAVITY_YPSS
    disc = vz0 * vz0 + 2.0 * g * (ball.z0 - PR_CATCH_Z)
    if disc < 0.0:
        return ball.total
    return min(ball.total, (vz0 + _m.sqrt(disc)) / g)


# ── who does what ────────────────────────────────────────────────────────────────────────────────────────────────────
def _blockPoint(field, lookup=None):
    """Where a rush aims and a shield protects: (x, y), or None. A field goal sets the spot it is kicked from
    (`fieldgoal`, `field.kickPoint`); a punt's is a yard in front of the punter."""
    real = getattr(field, 'field', field)
    kp = getattr(real, 'kickPoint', None)
    if kp is not None:
        return kp
    p = (lookup or real).get('p')
    if p is None:
        return None
    return (p.x + _kickUpfield(real) * BLOCK_POINT_YARDS, p.y)


def _kickUpfield(field):
    """Which way along x is upfield for the KICKING team: -x in a punt (the field is turned round for the return team,
    `resolvePunt`), +x on a fake (it is their play, `resolveFake`)."""
    real = getattr(field, 'field', field)
    return -1.0 if getattr(real, 'flipped', False) else 1.0


class Hold(FS.Objective):
    """Hold the spot: a protector before the kick, a man holding up at the line."""
    def __init__(self, name='protect'):
        self.name = name

    def intent(self, a, field):
        return self.name


KICK_INTERIOR_HOLDS_LINE = FS._os.environ.get('FLOOS_KICK_INTERIOR_LINE', '1') not in ('0', 'False')   # (`RushKick.target`)
KICK_INTERIOR_MAX_PAST = 2.4     # yards past the line an interior field goal rusher gets (NFL p90)


class RushKick(FS.Objective):
    """Go and get the punt: to the block point a yard in front of the punter, round whoever is in the way."""
    releases = True                                   # off a protector he works moves, as a pass rusher does
    laneY = None                                      # his own lane in, from where he lined up (`alignPunt`)
    seam = None                                       # a field goal's interior man: the two protectors he splits
    through = False                                   # ...and he has beaten one of them (`FS._resolveEngagements`)
    edge = False                                      # a field goal's man outside the wings: ridden round the edge (`FS.KICK_DICE`)

    def intent(self, a, field):
        return 'rush the punt'

    def arrive(self, a, field):
        """⚠️ HE GOES THROUGH THE BLOCK POINT, HE DOES NOT STAND ON IT (owner, 2026-12-07, game 243 Q4 11:14: *"a defender
        came free into the backfield before the kick and had a great chance to block it and just didnt"*). Braked onto the
        point a yard in front of the hold as onto a spot, a man free early got there 0.3 s before the kick and stood. Free,
        he arrives at speed with his hands up; an interior man held at the line (`KICK_INTERIOR_MAX_PAST`) holds there."""
        return bool(getattr(self, '_atTheLine', False))

    def _seamPoint(self, at):
        pts = [at(s) for s in self.seam]
        if any(p is None for p in pts):
            return None
        return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))

    def seamContact(self, a, field, at=None):
        """The two protectors he is splitting while he is still in their seam, or None: no seam, or through it."""
        if self.seam is None or self.through:
            return None
        if at is None:
            at = lambda s: (field.get(s).pos if field.get(s) is not None else None)
        pt = self._seamPoint(at)
        if pt is None:
            return None
        if (a.x - pt[0]) * -_kickUpfield(field) >= SEAM_THROUGH:
            return None
        return self.seam

    def target(self, a, field, at):
        bp = _blockPoint(field, field)
        if bp is None:
            return None
        # in front of him is -x in this frame. ⚠️ ROUND THE SHIELD, NOT INTO IT: straight at the block point every rusher
        # -- the spare man an overload frees included -- ran into the back of a protector and stayed there, 3.3-4.0 yards
        # from the punter on every call. The pass rush's own route (`routeAround`) steers him round the protection.
        # ⚠️ EACH MAN HAS HIS OWN LANE. All aimed at one spot, eight rushers piled into each other behind the shield and
        # the all-out call blocked fewer punts than three men did. He attacks the block zone from his own side and
        # converges on the point only as he closes, as a pass rusher keeps his gap (`RushPasser.laneY`).
        u = _kickUpfield(field)
        bx, by = bp
        self._atTheLine = False
        # (a man nobody blocked never wins a rep: past his seam he is held at the line the same -- he was the deepest
        # interior rusher on most kicks, a median 3.6 yd past the line against the NFL's 1.6)
        if KICK_INTERIOR_HOLDS_LINE and self.seam is not None and (self.through or self.seamContact(a, field, at) is None):
            # ⚠️ AN INTERIOR MAN WHO WINS COLLAPSES THE LINE, HE DOES NOT RUN FREE AT THE HOLDER (owner, 2026-12-07: *"usually
            # defenders in the middle dont get in that easily. the ball gets tipped at the line over the middle and usually the
            # ones who block it come in from the sides"*). NFL 2020 FGs (`bdb_fg.py`): the deepest interior rusher is a median
            # 1.6 yards past the line at the kick, p90 2.4; the holder is seven back. Through his seam he drives on no deeper
            # than `KICK_INTERIOR_MAX_PAST` past the line and gets his hands up there, at his own width.
            past = (field.los - bx) * u
            if past > KICK_INTERIOR_MAX_PAST:
                self._atTheLine = True
                return (field.los - u * KICK_INTERIOR_MAX_PAST, a.y)
        if self.seamContact(a, field, at) is not None:
            # ⚠️ AN INTERIOR FIELD GOAL RUSHER ATTACKS HIS SEAM, NOT THE KICK (2026-10-02). Aimed at the block point six
            # yards away, his sideways drive was a sliver of his push and the protector's grip ate it: every inside man
            # stayed at the width he lined up at, face to face with one protector, and the line never moved. The NFL's
            # end up IN the seams, half a yard beside the nearest protector and nearly level with him, the line driven
            # back from about 0.6 to 0.9 (`bdb_fg.py`). He drives into the gap between his two men until he is through
            # their depth, and presses on both of them as he does (`FS._resolveSeams`).
            sx, sy = self._seamPoint(at)
            return (sx - u * SEAM_AIM, sy)
        if self.laneY is not None:
            span = max(1.0, abs(bx - field.los))
            w = max(0.0, min(1.0, (a.x - field.los) * -u / span))
            by = self.laneY + (by - self.laneY) * w
        return FS.routeAround(a, field, at, (bx, by), ('PassBlock', 'ProtectPocket'), lane=self.laneY)


class Shield(FS.LeadBlock):
    """Protect the punt: hold the spot, slide to stay between a rusher and the block point, and take him on.

    ⚠️ A BLOCK, NOT A BODY IN THE WAY. With bodies alone a rusher swerved round a standing protector at full speed, and
    the rush was 2.9 yards from the punter as he kicked (NFL 5.2). He names his man (`committed`), the engagement forms
    when they meet (`_engageLeadBlocks`), and the rusher has to win a release off him (`RushKick.releases`)."""
    runDice = False                  # kick protection keeps its own fit, not the run dice (`FS.RUN_DICE`)
    looksLike: str = 'PassBlock'
    # ⚠️ ON A FAKE THE PROTECTION HAS TO SELL IT (owner, 2026-10-01: *"on fake punter runs the whole offense just stays
    # stationary"*). With no rusher in his zone a protector held his spot, so against a return that only jams, the punt
    # team stood still for the whole snap and set. A protector whose rusher never comes punches the man across from him
    # at the line, as a punt line does, and on a fake the man running at the punter is a threat whatever he is doing.
    punch: bool = False
    threats: tuple = ('RushKick',)

    # ⚠️ A FIELD GOAL LINE HOLDS ITS WIDTH (2026-10-02). A punt's shield is a zone in front of a punter fourteen yards
    # back, and slides onto the line between the kick and the man coming; on a field goal line, shoulder to shoulder
    # seven yards in front of the hold, that slide carried the whole interior outward with the rush (the snapper ended
    # three quarters of a yard off the ball) and the seams went with it. Each man seals his own gap: he gives ground,
    # not width (`fieldgoal`).
    holdsWidth: bool = False

    def __init__(self, home, punch=False, threats=('RushKick',), holdsWidth=False):
        super().__init__(gapY=home[1])
        self.home = home
        self.punch = punch
        self.threats = threats
        self.holdsWidth = holdsWidth

    def intent(self, a, field):
        return 'protect'

    def _across(self, a, real, mates):
        """The man across from him at the line, if a teammate has not taken him: who he punches with no rusher."""
        hx, hy = self.home
        best, bestD = None, None
        for r in real.side(FS.DEFENSE if a.side == FS.OFFENSE else FS.OFFENSE):
            if abs(r.x - real.los) > 2.5 or abs(r.y - hy) > FAKE_DRIVE_REACH or getattr(r, 'downFor', 0.0) > 0.0:
                continue
            if any(getattr(m.objective, 'committed', None) == r.slot for m in mates):
                continue
            d = abs(r.y - hy) + 0.3 * abs(r.x - hx)
            if best is None or d < bestD:
                best, bestD = r, d
        return best

    def target(self, a, field, at):
        # ⚠️ HIS OWN PUNTER IS NOT SOMETHING HE HAS TO SEE: he lined up in front of him. Looked up in his picture, the
        # punter was behind him and out of view, the lookup came back empty, and the shield did nothing all play.
        real = getattr(field, 'field', field)
        bp = _blockPoint(real)
        if bp is None:
            return None
        u = _kickUpfield(real)
        bx, by = bp
        hx, hy = self.home
        # ⚠️ THE SHIELD IS A UNIT, NOT THREE MEN EACH TAKING THE NEAREST (owner, 2026-10-01: *"on the blocked punts, the 3
        # players in front of the kicker dont attempt to block any rushers"*). Each took whoever was nearest HIM, so all
        # three named the same rusher while the man who blocked it came off the far edge untouched -- the wing on that
        # side had named a rusher on the other side of the formation. A wing owns his side of the punter and the
        # personal protector the middle; each takes the MOST DANGEROUS man in his zone (nearest the block point, not
        # nearest himself), and a man a closer teammate already has is that teammate's. The call is shared, so reading
        # a teammate's man is not clairvoyance.
        side = 0.0 if abs(hy - by) < 0.5 else (1.0 if hy > by else -1.0)
        mates = [m for m in real.side(a.side) if m is not a and isinstance(getattr(m, 'objective', None), Shield)]
        threat, best = None, None
        # ⚠️ WHAT HE SEES, NOT WHO HE WAS TOLD: he is handed a picture, and a man coming at the punter looks like a
        # rusher (`isJob` reads what a player appears to be doing). Reading the objective found nothing in a picture
        # and the shield stood still while the rush ran past it.
        # ⚠️ A MAN WHO BEATS HIM IS STILL HIS, AND A MAN WHO BEAT A TEAMMATE IS ANYBODY'S. A rusher past a protector's
        # depth was dropped from his reckoning -- so the wing who had the edge man, beaten by a rush move, turned to pick
        # up somebody inside, and the personal protector would not take the edge man either because the beaten wing
        # still "had" him. The widest man on the light side walked to the block point: 23 of the 35 punts an all-out
        # rush blocked. Beaten, a protector chases his man back toward the punt; a man counts as a teammate's only while
        # that teammate is still on him or still between him and the punt.
        # ⚠️ AND A MAN HE HAS HOLD OF IS HIS. Re-choosing every tick, an end locked up with one rusher named another as
        # his man, the wing beside him read the first as nobody's and slid inside onto him, and the edge rusher the wing
        # was there for ran round untouched (a field goal blocked one kick in seven). He stays on the man he is engaged
        # with, and a man engaged with a teammate is that teammate's whoever he names.
        prev = self.committed
        held = real.get(a.engagedWith) if a.engagedWith else None
        rushers = field.side(FS.DEFENSE if a.side == FS.OFFENSE else FS.OFFENSE)
        if held is not None and FS.isJob(held, *self.threats):
            threat, rushers = held, ()
        for r in rushers:
            if not FS.isJob(r, *self.threats):
                continue                              # not rushing
            if (r.x - hx) * -u > 0.5 and not (r.slot == prev and _m.hypot(r.x - a.x, r.y - a.y) <= SHIELD_CHASE_YARDS):
                continue                              # already past my depth, and not the man who just beat me
            if _m.hypot(r.x - hx, r.y - hy) > SHIELD_SLIDE_YARDS:
                continue
            if side and (r.y - by) * side < -SHIELD_ZONE_OVERLAP:
                continue                              # the other wing's side
            mine = _m.hypot(r.x - a.x, r.y - a.y)
            toPunt = _m.hypot(r.x - bx, r.y - by)
            if any(m.engagedWith == r.slot or (getattr(m.objective, 'committed', None) == r.slot
                                                and _m.hypot(r.x - m.x, r.y - m.y) < mine
                                                and _m.hypot(m.x - bx, m.y - by) < toPunt) for m in mates):
                continue                              # a teammate has hold of him, or is nearer him and still in front
            danger = _m.hypot(r.x - bx, r.y - by)
            if best is None or danger < best:
                threat, best = r, danger
        self.committed = threat.slot if threat is not None else None
        if threat is None and self.punch:
            man = real.get(a.engagedWith) if a.engagedWith else self._across(a, real, mates)
            if man is not None:
                self.committed = man.slot
                return (man.x + u * FS.BODY_RADIUS * 1.3, man.y)    # on him, on the punter's side of him
        if threat is None or self.holdsWidth:
            return (hx, hy)
        # on the line from the block point to the rusher, at my own depth from the punter -- or, if he is already inside
        # that, a step in front of him toward the punt: chasing a man who beat him
        dx, dy = threat.x - bx, threat.y - by
        n = _m.hypot(dx, dy)
        if n < 1e-6:
            return (hx, hy)
        depth = _m.hypot(hx - bx, hy - by)
        if n < depth:
            return (threat.x - dx / n * FS.BODY_RADIUS * 1.5, threat.y - dy / n * FS.BODY_RADIUS * 1.5)
        return (bx + dx / n * depth, by + dy / n * depth)


class Punter(FS.Objective):
    """Catch the snap, take his steps; once it is gone he is the last man back.

    ⚠️ HIS STEPS FILL THE OPERATION (owner, 2026-10-28: *"on punts, the kicker gets the ball, takes a step, freezes for a
    beat, and then kicks it"*). He covered his yard and a half in under half a second and stood until the kick, which comes
    `CATCH_TO_KICK_SECONDS` after the catch (NFL BDB 2022). He paces them to finish as he drops the ball to his foot
    (`PUNTER_DROP_SECONDS` before the kick, `field.puntStepsUntil`), as a back paces to the exchange."""
    def intent(self, a, field):
        return 'punt'

    def arrive(self, a, field):
        return True

    def pace(self, a, field):
        real = getattr(field, 'field', field)
        until = getattr(real, 'puntStepsUntil', None)
        if until is None or real.ballCarrier != a.slot:
            return None
        return max(1e-3, until - real.clock)

    def target(self, a, field, at):
        real = getattr(field, 'field', field)
        if real.ballCarrier == a.slot:
            # toward the line, whichever way that is: +x is upfield in the kicking team's frame (a fake), and the
            # field is turned round for a punt (`resolvePunt`)
            back = 1.0 if getattr(real, 'flipped', False) else -1.0
            return (real.los + back * (getattr(real, 'punterDepth', PUNTER_DEPTH) - PUNTER_STEP_YARDS), a.y)
        return None


class HoldUp(FS.LeadBlock):
    """Before the kick: jam the man across from him so the coverage leaves late."""
    runDice = False                  # kick protection keeps its own fit, not the run dice (`FS.RUN_DICE`)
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


PR_SQUARES_UP = FS._os.environ.get('FLOOS_PR_SQUARES_UP', '1') not in ('0', 'False')   # (`Returner.facing`)
PR_SQUARE_YARDS = 3.0            # under the ball: this close to where it comes down, he turns to face it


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
        bold = 0.5 * FS.flairOf(a) + 0.5 * FS.recklessOf(a)
        lo, hi = FS.sidelines(field)
        if PR_SIDELINE_LET and min(cy - lo, hi - cy) < PR_SIDELINE_LET_YARDS:
            # ⚠️ A BALL COMING DOWN ON THE SIDELINE HE USUALLY LETS GO: it bounces out or the coverage downs it -- which is
            # what a punt aimed at the boundary is for (`choosePunt`). Fielded there he has nowhere to run but out. A bold
            # returner goes and gets it anyway more often.
            if field._diceRoll() < PR_SIDELINE_LET_ODDS * (1.0 - 0.6 * bold):
                self.call = 'let'
                return
        if PR_FAIR_DICE:
            # ⚠️ HIS CALL IS A ROLL ON THE CUSHION HE READS (owner, 2026-10-15: *"ok keep going"*, the return game).
            # Read as each man at his top speed straight at the ball, the coverage was always on him once the body ran
            # the combine's speeds -- 1.2 s at ~9.5 yd/s takes eleven yards off -- and he fair-caught 67% of punts (NFL
            # 2018-20 28%), the coverage a median 2.5 yd from him when he did (NFL 3.3; on a return 9.3). He reads each
            # man closing at the pace he is coming, and the bolder he is the tighter a cushion he will field it in.
            near = 99.0
            for d in field.side(FS.DEFENSE):
                if d.downFor > 0.0 or d.engagedWith is not None:
                    continue
                gx, gy = cx - d.x, cy - d.y
                gn = max(1e-6, _m.hypot(gx, gy))
                closing = max(0.0, (d.vxs * gx + d.vys * gy) / gn)
                near = min(near, gn - closing * max(0.0, left))
            # ⚠️ HE READS IT, AND A READ CAN BE WRONG (2026-10-15, the returner's mind; owner: *"go ahead with the
            # returner"*): the cushion he will have is his vision and instinct's judgment, not the field's truth. A poor
            # reader fair-catches with room to run and fields it with a gunner arriving.
            read = 0.5 * (_share(getattr(a, 'vision', 80.0)) + _share(getattr(a, 'instinct', 80.0)))
            rr = FS.sideRandom(field, a.slot, 'cushion read')
            if PR_READ_ERROR and rr is not None:
                near += rr.gauss(0.0, _lerp(PR_READ_SD, read))
            mid = _lerp((PR_FAIR_CUSHION[1], PR_FAIR_CUSHION[0]), bold)
            z = max(-30.0, min(30.0, (near - mid) / PR_FAIR_SPREAD))
            self.call = 'fair' if field._diceRoll() < 1.0 / (1.0 + _m.exp(z)) else 'catch'
            return
        near = 99.0
        for d in field.side(FS.DEFENSE):
            if d.downFor > 0.0 or d.engagedWith is not None:
                continue
            near = min(near, _m.hypot(d.x - cx, d.y - cy) - d.topSpeed * max(0.0, left))
        self.call = 'fair' if near <= _lerp((PR_FAIR_YARDS[1], PR_FAIR_YARDS[0]), bold) else 'catch'

    def facing(self, a, field, at):
        """⚠️ HE FIELDS IT FACING IT (owner, 2026-10-20, the film: *"punt returners face away from the punt as its coming
        to them"*). With no facing of his own his hips followed his feet, so a man who turned and ran back under a punt
        stood waiting for it with his back to it. Running there he still turns and runs -- that costs him nothing -- and
        once he is under it (`PR_SQUARE_YARDS` from where it comes down) he squares up to the ball."""
        real = getattr(field, 'field', field)
        b = real.ball
        if not PR_SQUARES_UP or b is None or b.to != a.slot or self.call == 'let':
            return None
        cx, cy, _ = b.posAt(catchMoment(b))
        if _m.hypot(cx - a.x, cy - a.y) > PR_SQUARE_YARDS:
            return None
        bx, by, _ = b.posAt(b.flown())
        dx, dy = bx - a.x, by - a.y
        n = _m.hypot(dx, dy)
        return (dx / n, dy / n) if n > 0.5 else None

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
            if PUNT_PIN and getattr(real, 'untouchedKick', False):
                return self._pin(a, real)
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


    @staticmethod
    def _pin(a, real):
        """A punt rolling untouched (owner, 2026-10-15: *"does the kicking team know that they should try to stop the ball
        from going into the endzone to pin the receiving team deep?"*). Chasing the ball itself, the coverage ran after a
        ball skidding toward the goal line and never got in front of it. He goes to where it will stop -- cut off short
        of the goal line (`PIN_FROM_GOAL`) -- and lets it come to him there, or goes and downs it once it has stopped
        short of him. In this frame their goal is `OWN_GOAL`, -x."""
        lb = real.looseBall
        sp = _m.hypot(lb.vx, lb.vy)
        if sp > 0.3:
            run = sp * sp / (2.0 * PUNT_ROLL_DECEL)
            sx, sy = lb.x + lb.vx / sp * run, lb.y + lb.vy / sp * run
        else:
            sx, sy = lb.x, lb.y
        floor = FS.OWN_GOAL + PIN_FROM_GOAL
        if sx < floor and lb.vx < 0.0:
            # it will reach the goal line: meet it on its line at the floor, the goal-line side of it
            k = (lb.x - floor) / max(1e-6, -lb.vx)
            sx, sy = floor, lb.y + lb.vy * k
        if lb.x - sx < 0.5 or sp < PIN_SLOW:
            return (lb.x - 0.3, lb.y)                 # it is stopping or has stopped: down it
        return (sx - 0.5, sy)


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
# ⚠️ THE SPREAD PUNT, NOT THE TIGHT ONE. The wings stood up on the line beside the tackles, so nothing stood between an
# edge rusher and the punter but open grass: an edge pressure call blocked one punt in ten (NFL ~1%) and the rushers
# were 2.9 yards from the punter as he kicked (NFL 5.2). The NFL protects with a SHIELD -- the personal protector and
# a wing on each side, shoulder to shoulder about five yards in front of the punter -- across every path to the block
# point; the five on the line release into coverage.
# ⚠️ AND WHERE THEY STAND IS MEASURED, NOT DRAWN (NFL BDB 2022, `tools/nfl_reference/bdb_punt_formation.py`, 2018, at
# the snap): the snapper 0.4 yards off the ball, gunners 17 wide at the line, four linemen at 1.1-1.4 deep with tight
# splits (1.2 and 1.9 from the ball), two wings 3.0-3.3 deep and 2.5 wide, the personal protector 4.9 deep, the
# punter 14.0. A first version put the shield five yards in front of the PUNTER -- nine and a half behind the line --
# which is not where anybody stands, and a direct snap to an up-back that deep never reached the line.
KICK_SPOTS = {'ls': (-0.4, 0.0), 'pg1': (-1.2, -1.2), 'pg2': (-1.2, 1.2), 'pt1': (-1.3, -1.9), 'pt2': (-1.3, 1.9),
              'pw1': (-3.1, -2.5), 'pw2': (-3.1, 2.5), 'pp': (-4.9, 0.0),
              'p': (-PUNTER_DEPTH, 0.0), 'g1': (-0.7, -17.0), 'g2': (-0.7, 17.0)}
RETURN_SPOTS = {'f1': (1.0, -5.0), 'f2': (1.0, -3.0), 'f3': (1.0, -1.0), 'f4': (1.0, 1.0), 'f5': (1.0, 3.0),
                'f6': (1.0, 5.0), 'f7': (4.5, -2.5), 'f8': (4.5, 2.5), 'v1': (1.5, -18.5), 'v2': (1.5, 18.5)}
# ⚠️ A BLOCK CALL PUTS ALL EIGHT ON THE LINE, TIGHT, SHADED TO ONE SIDE -- MEASURED (NFL BDB 2022,
# `tools/nfl_reference/bdb_punt_rush_align.py`, 2018, 265 rushes of six or more): at the snap the rushers are 0.6 deep
# and, from the shaded side's edge in, a median 4.7, 3.2, 2.0, 1.2, -0.1, -1.7, -2.4 and -3.2 yards from the ball. The
# widest man stands where a five-man rush's does (4.7). A designed overload once stood two men 7 and 9 yards wide and the
# eight-man call blocked fewer punts than five (2.2% against 4.8%): a man that wide has the longest way in, and the
# shield took the edges because they were all that was left. Spaced here to a body's width (the medians of each rank
# sit closer than two men can stand).
BLOCK_ALIGN = {'f6': (1.0, 4.7), 'f5': (1.0, 3.5), 'f8': (1.0, 2.3), 'f4': (1.0, 1.2), 'f7': (1.0, 0.0),
               'f3': (1.0, -1.1), 'f2': (1.0, -2.2), 'f1': (1.0, -3.3)}
NAMED = ('qb', 'rb', 'wr1', 'wr2', 'te')


def alignPunt(field, kicking, receiving, kickingFrame=False):
    """Both units on the field. `kicking`/`receiving`: {'attrs': {slot: attrs}, 'speeds': {slot: speed},
    'nameless': [attrs, ...], 'skills': set} with slots qb rb wr1 wr2 te k. Returns {fieldSlot: rosterSlot}.

    `kickingFrame`: set up with the kicking team as the offense attacking +x -- a fake, where the kicking team runs,
    blocks and throws (`resolveFake`). Otherwise the return team's frame, where the return team blocks (`resolvePunt`)."""
    roles = {}
    sx = 1.0 if kickingFrame else -1.0
    kickSide, retSide = (FS.OFFENSE, FS.DEFENSE) if kickingFrame else (FS.DEFENSE, FS.OFFENSE)
    ka, ks = kicking.get('attrs', {}), kicking.get('speeds', {})
    ra, rs = receiving.get('attrs', {}), receiving.get('speeds', {})
    fast = sorted(NAMED, key=lambda s: -float(ks.get(s, 80.0)))
    place = {'p': 'k', 'g1': fast[0], 'g2': fast[1], 'pp': fast[2], 'pw1': fast[3], 'pw2': fast[4]}
    nameless = list(kicking.get('nameless') or [])
    for i, slot in enumerate(('ls', 'pg1', 'pg2', 'pt1', 'pt2')):
        place[slot] = None
    # the punter's depth: his usual, or as deep as his own end zone allows (yards from the line to his end line, less a yard)
    ownYds = (FS.GOAL_LINE - field.los) if not kickingFrame else (field.los - FS.OWN_GOAL)
    field.punterDepth = max(PUNTER_STEP_YARDS + 1.0, min(PUNTER_DEPTH, ownYds + 10.0 - PUNTER_END_LINE_ROOM))
    for slot, (dx, dy) in KICK_SPOTS.items():
        who = place[slot]
        a = ka.get(who, {}) if who else (nameless.pop(0) if nameless else {})
        if slot == 'p':
            dx = -field.punterDepth
        field.addActor(slot, kickSide, field.los + sx * dx, sx * dy, a,
                       ks.get(who, a.get('speed', 80.0)) if who else a.get('speed', 80.0))
        roles[slot] = who
    punter = field.get('p')
    k = ka.get('k', {})
    punter.legStrength = float(k.get('legStrength', 75.0))
    punter.accuracy = float(k.get('accuracy', 80.0))
    punter.skills = set(kicking.get('skills') or ())
    punter.distanceMult = float(kicking.get('distanceMult', 1.0) or 1.0)
    # the returner: the most explosive of the two receivers and the back (the legacy rule)
    ret = max(('wr1', 'wr2', 'rb'), key=lambda s: FS.burstRating(ra.get(s, {}).get('agility', 80.0),
                                                                  ra.get(s, {}).get('power', 80.0)))
    rest = sorted((s for s in NAMED + ('k',) if s != ret), key=lambda s: -float(rs.get(s, 80.0)))
    rplace = {'v1': rest[0], 'v2': rest[1], 'f3': rest[2], 'f4': rest[3], 'f7': rest[4]}
    rnameless = list(receiving.get('nameless') or [])
    spots = dict(RETURN_SPOTS)
    if receiving.get('call') == 'block':
        side = receiving.get('overload', 1.0)
        for slot, (dx, dy) in BLOCK_ALIGN.items():
            spots[slot] = (dx, dy * side)
    for slot, (dx, dy) in spots.items():
        who = rplace.get(slot)
        a = ra.get(who, {}) if who else (rnameless.pop(0) if rnameless else {})
        field.addActor(slot, retSide, field.los + sx * dx, sx * dy, a,
                       rs.get(who, a.get('speed', 80.0)) if who else a.get('speed', 80.0))
        roles[slot] = who
    prX = (min(field.los + PR_DEPTH, FS.GOAL_LINE - PR_MIN_FROM_GOAL) if kickingFrame
           else max(field.los - PR_DEPTH, FS.OWN_GOAL + PR_MIN_FROM_GOAL))
    field.addActor('pr', retSide, prX, 0.0, ra.get(ret, {}), rs.get(ret, 80.0))
    roles['pr'] = ret
    for a in field.actors.values():
        a.fx, a.fy = (1.0, 0.0) if a.side == FS.OFFENSE else (-1.0, 0.0)
    field.returner = 'pr'
    field.roles = roles
    if kickingFrame:
        return roles                              # a fake hands out its own jobs (`resolveFake`)
    # the jobs before the kick
    for slot in ('ls', 'pg1', 'pg2', 'pt1', 'pt2', 'pw1', 'pw2', 'pp'):
        field.get(slot).objective = Hold('protect')
    punter.objective = Punter()
    field.get('g1').objective = CoverKick(-1.0, gunner=True)
    field.get('g2').objective = CoverKick(1.0, gunner=True)
    # the call: who rushes; everybody else in the front jams the man across from him; the vises take the gunners
    rushing = PUNT_RUSHERS.get(receiving.get('call', 'safe'), ())
    for slot in ('ls', 'pg1', 'pg2', 'pt1', 'pt2', 'pw1', 'pw2', 'pp'):
        if rushing:
            field.get(slot).objective = Shield(field.get(slot).pos)
    protectors = [field.get(s) for s in ('ls', 'pg1', 'pg2', 'pt1', 'pt2', 'pw1', 'pw2', 'pp')]
    for slot in ('f1', 'f2', 'f3', 'f4', 'f5', 'f6', 'f7', 'f8'):
        f = field.get(slot)
        if slot in rushing:
            f.objective = RushKick()
            f.objective.laneY = max(-RUSH_LANE_WIDTH, min(RUSH_LANE_WIDTH, f.y * RUSH_LANE_SHARE))
            continue
        man = min(protectors, key=lambda d: abs(d.y - f.y) + 0.3 * abs(d.x - f.x))
        f.objective = HoldUp(man.slot, gapY=f.y)
    field.get('v1').objective = ViseRide('g1')
    field.get('v2').objective = ViseRide('g2')
    if FS.VISE_DICE:
        field.viseRides = {g: v for g, v in (('g1', 'v1'), ('g2', 'v2')) if field.get(g) and field.get(v)}
        field.viseDown = -1.0                         # downfield for the gunner is -x in this frame
    field.get('pr').objective = Returner()
    field.returner = 'pr'
    field.roles = roles
    field.giveBall('ls')
    return roles


# ── the fake ─────────────────────────────────────────────────────────────────────────────────────────────────────────
# ⚠️ NFL BDB 2022 (2018-20, 68 fakes, 1.1% of punts): a direct snap to an up-back who runs it (34%, 4th and a median 3,
# converted 78%), a punter pass -- to a wing or an up-back slipping out, now and then deep to a gunner (41%, a median 5
# to go, converted 67%) -- and a punter run (25%, 4 to go, 52%). Short yardage, around midfield, against a team set up
# for a return. The KIND is a call (the NFL's mix); whether it works is the field's: the return team plays its punt
# jobs until each man sees it for what it is.
FAKE_MAX_YTG = 5                 # a fake is a short-yardage call
FAKE_ZONE = (30.0, 65.0)         # from his own 30 to their 35: not where a failure hands them points
FAKE_RATE = (0.02, 0.10)         # how often a coach fakes in that spot: a careful one, a bold one
FAKE_KINDS = (('snap', 0.34), ('pass', 0.41), ('punter run', 0.25))
FAKE_SNAP_SECONDS = 0.35         # the direct snap to the up-back, five yards closer than the punter
# ⚠️ A HOLD-UP MAN JAMS FOR A BEAT AND BAILS: he turns his back on the line and runs to set up the return, which is the
# hole a fake runs through. Held at the line for 1.2 s he was still standing there when he saw the fake, and the
# up-back ran into him every time.
FAKE_HOLDUP_SECONDS = 0.6
FAKE_DRIVE_REACH = 2.0           # a lineman drives a man this close to across from him, and nobody further
FAKE_SET_SECONDS = 0.9           # the punter sets as if to kick before he throws
# ⚠️ A PUNTER WHO RUNS IT DOES NOT SET FIRST (owner, 2026-10-01: *"the punter pauses after receiving the ball and then
# runs, which is probably where the losses come from"*). He stood for the pass's whole 0.9 s set -- most of a real
# punt's catch-to-kick -- fourteen yards deep while the rush closed, then started from a standstill. He sells it with
# the first step of his kick (`Punter` steps him toward the line) and goes. Designed, not measured.
FAKE_RUN_SELL_SECONDS = 0.3
# ⚠️ THE RETURN TEAM IS NOT LOOKING AT THE BALL. At 1.5 reaction times every man was in pursuit by 0.4 s -- before the
# up-back had taken a step -- and not one direct snap of 30 got back to the line. A hold-up man is jamming the man in
# front of him and watching HIM; the rest are turning to set up the return. Designed, not measured.
# ⚠️ 1.5, FROM THE TRACKING (2026-10-07; `tools/nfl_reference/bdb_fake.py`, BDB 2022, 56 fakes): return men near the play
# commit to the carrier a median 0.9 s after the snap, and on a direct snap the up-back has it at ~0.35-0.4 s -- so the
# return team reacts about 0.5 s after the fake shows, ~1.5 reaction times, not 3. At 3.0 the direct snap converted 96%
# (NFL 78%) and the pass 84% (67%); at 1.5, 76% and 62%. ⚠️ The punter run falls to 30% (NFL 52%) with it: he starts
# fourteen yards deep and is run down behind the line, and NFL punter runs are often taken because he sees open grass,
# which nothing here models -- its own item. ⚠️ The sim's kinematic commit time does not track this delay (1.7-2.6 s
# across 0.5-3.0, against the NFL's 0.8): its return men are held in their punt jobs and blocks.
FAKE_READ = 1.5                  # a defender sees the fake this many of his reaction times after it shows
FAKE_FLAT_DEPTH = 4.0            # a wing leaking out: to the flat this far past the line...
FAKE_FLAT_WIDTH = 9.0            # ...this far outside where he lined up


def chooseFake(kicking, los, ytg, rng):
    """Does the kicking team fake it, and how: a kind, or None."""
    if ytg is None or ytg > FAKE_MAX_YTG or not (FAKE_ZONE[0] <= los <= FAKE_ZONE[1]):
        return None
    bold = max(0.0, min(1.0, float(kicking.get('boldness', 0.5))))
    if rng.random() >= FAKE_RATE[0] + (FAKE_RATE[1] - FAKE_RATE[0]) * bold:
        return None
    roll, acc = rng.random(), 0.0
    for kind, share in FAKE_KINDS:
        acc += share
        if roll < acc:
            return kind
    return 'snap'


class ReadsTheFake(FS.Objective):
    """A return man doing his punt job until he sees it is a fake (`noticeAt`), then reacting to what it is."""
    def __init__(self, before, noticeAt, eligible=('g1', 'g2', 'pw1', 'pw2', 'pp'), then=None):
        self.before = before
        self.noticeAt = noticeAt
        self.eligible = eligible                  # the men he would pick up if nobody has run with it yet
        self.then = then                          # his own job once he reads it, if he has one (`fieldgoal.CoverWing`)
        self._shown = False

    # ⚠️ UNTIL HE READS IT HE IS HIS KICK JOB IN EVERY RESPECT: anything the field asks of a rusher -- the seam he is
    # attacking (`FS._resolveSeams`), whether he is through it -- is his rush's, or the field goal rush stops wedging
    # the instant it is wrapped in a fake
    def __getattr__(self, name):
        if name.startswith('_') or name in ('before', 'noticeAt', 'eligible', 'then'):
            raise AttributeError(name)
        if self.__dict__.get('_shown'):
            raise AttributeError(name)
        return getattr(self.__dict__['before'], name)

    def _seen(self, field):
        real = getattr(field, 'field', field)
        self._shown = self._shown or real.clock >= self.noticeAt
        return self._shown

    # what he looks like he is doing, and how he works off a block, are his punt job's until he reads it: a rusher
    # rushing a fake is still a rusher to the man protecting against him (`Shield`) and still works his moves
    @property
    def looksLike(self):
        return 'PursueBall' if self._shown else (getattr(self.before, 'looksLike', None) or type(self.before).__name__)

    @property
    def releases(self):
        return bool(getattr(self.before, 'releases', False)) and not self._shown

    @property
    def releaseRate(self):
        return None if self._shown else getattr(self.before, 'releaseRate', None)

    def intent(self, a, field):
        return 'fake!' if self._seen(field) else self.before.intent(a, field)

    def target(self, a, field, at):
        if not self._seen(field):
            return self.before.target(a, field, at)
        if self.then is not None:
            return self.then.target(a, field, at)
        real = getattr(field, 'field', field)
        c = real.get(real.ballCarrier) if real.ballCarrier else None
        if c is not None and c.side != a.side:
            if not hasattr(self, '_pursue'):
                self._pursue = FS.PursueBall()
            return self._pursue.target(a, field, at)
        if real.ball is not None:
            return FS.chaseBall(a, field)
        # nobody has run with it yet: pick up the nearest man who could catch it
        eligible = [o for o in real.side(FS.OFFENSE) if o.slot in self.eligible]
        if not eligible:
            return None
        m = min(eligible, key=lambda o: _m.hypot(o.x - a.x, o.y - a.y))
        return (m.x + 0.8, m.y)


class ReturnSetUp(FS.Objective):
    """A return man who thinks it is a punt: jam a beat at the line, then turn and run back to set up the return."""
    def __init__(self, home, until):
        self.home = home
        self.until = until

    def intent(self, a, field):
        return 'hold up'

    def target(self, a, field, at):
        real = getattr(field, 'field', field)
        if real.clock < self.until:
            return self.home
        r = real.get('pr')
        return None if r is None else (r.x - 12.0, self.home[1] * 0.5)


class ShadowGunner(FS.Objective):
    """A vise who thinks it is a punt: a step in front of his gunner and inside him, downfield."""
    def __init__(self, man):
        self.man = man

    def intent(self, a, field):
        return 'vise'

    def target(self, a, field, at):
        g = field.get(self.man)
        if g is None:
            return None
        inside = -1.0 if g.y > 0.0 else 1.0
        return (g.x + VISE_FRONT + 0.25 * max(0.0, getattr(g, 'currentSpeed', 0.0)), g.y + inside * VISE_INSIDE)


class HoleBlock(FS.LeadBlock):
    """On a fake run: take the man across from you and drive him AWAY from the hole the runner is hitting.

    ⚠️ HOLDING A MAN WHERE HE STANDS IS HOLDING HIM IN THE HOLE. With tight splits the B gap filled with engaged pairs and
    the up-back ran into a wall of them. A run block moves its man off the runner's path -- down him inside, kick him out
    -- so the blocker works to the hole side of his man and presses him the other way; the contact does the rest."""
    looksLike: str = 'RunBlock'

    def __init__(self, man, holeY, gapY=0.0):
        super().__init__(gapY=gapY)
        self.stalk = man
        self.committed = man
        self.holeY = holeY

    def intent(self, a, field):
        return 'drive block'

    def target(self, a, field, at):
        d = field.get(self.stalk)
        if d is None:
            return super().target(a, field, at)
        away = 1.0 if d.y >= self.holeY else -1.0
        if a.engagedWith == self.stalk:
            return (d.x + 0.4, d.y + away * 1.2)       # leaning him off the hole
        return (d.x - 0.3, d.y - away * 0.4)           # get to the hole side of him first


class FakeRoute(FS.Objective):
    """A kicking-team man out on a fake pass: to a spot, and on through it."""
    def __init__(self, spot, then):
        self.spot = spot
        self.then = then

    def intent(self, a, field):
        return 'route'

    def target(self, a, field, at):
        # thrown to him, he plays it -- the one verb every receiver and defender uses (`playTheBall`)
        real = getattr(field, 'field', field)
        if real.ball is not None and real.ball.to == a.slot:
            spot = FS.playTheBall(a, field, mine=True)
            if spot is not None:
                return spot
        if _m.hypot(a.x - self.spot[0], a.y - self.spot[1]) > 1.0 and a.x < self.spot[0] - 0.5:
            return self.spot
        return self.then


def _fakeRunBlocks(field, los, gap):
    """A direct snap's blocks, called before the snap: {slot: HoleBlock}.

    ⚠️ THE LINE BLOCKS THE MAN ACROSS FROM IT. Handed the carry's generic escort job, seven blockers with tight splits
    stood in a wall and the up-back wedged behind them at a standstill. The five on the line drive the man across from
    them, one each, and the gap is wherever that leaves room.
    ⚠️ THE WINGS SEAL THE EDGES. As lead blockers they escorted a yard in front of a runner faster than they are and he
    ran into the back of one at full speed; handed a man of their own they crossed the formation after somebody on the
    far side. A wing takes the nearest man on HIS side and drives him outward, off the middle the runner goes through."""
    holeY = FS.GAPS.get(gap, 0.0)
    front = [d for d in field.side(FS.DEFENSE) if d.x < los + 3.0]
    taken, blocks = set(), {}
    for slot in LINE:
        b = field.get(slot)
        pool = [d for d in front if d.slot not in taken and abs(d.y - b.y) <= FAKE_DRIVE_REACH]
        if b is None or not pool:
            continue
        man = min(pool, key=lambda d: abs(d.y - b.y) + 0.3 * abs(d.x - b.x))
        taken.add(man.slot)
        blocks[slot] = HoleBlock(man.slot, holeY, gapY=b.y)
    for slot in ('pw1', 'pw2'):
        b = field.get(slot)
        side = 1.0 if b.y >= 0.0 else -1.0
        pool = [d for d in field.side(FS.DEFENSE) if d.slot not in taken and d.y * side > 0.0 and d.x < los + 6.0]
        if not pool:
            continue
        man = min(pool, key=lambda d: _m.hypot(d.x - b.x, d.y - b.y))
        taken.add(man.slot)
        blocks[slot] = HoleBlock(man.slot, holeY, gapY=b.y)
    return blocks


def resolveFake(kicking, receiving, rng, kind, los=30.0, ytg=3.0, hashY=0.0, recorder=None):
    """A fake punt from snap to whistle, in the kicking team's frame (it is their play)."""
    import initiative as I
    field = FS.FieldState(lineOfScrimmage=los, rng=rng, hashY=hashY)
    field.kickPlay = True
    roles = alignPunt(field, kicking, receiving, kickingFrame=True)
    field.moveLog = []
    out = {'outcome': None, 'roles': roles, 'fake': kind, 'ytg': ytg, 'rushCall': receiving.get('call', 'safe'),
           'puntType': 'fake ' + kind, 'shank': False, 'hang': 0.0, 'gross': 0.0}
    # the return team plays a punt until each man sees what it is
    reveal = (FAKE_SNAP_SECONDS + 0.3 if kind == 'snap' else SNAP_SECONDS + FAKE_RUN_SELL_SECONDS if kind == 'punter run'
              else SNAP_SECONDS + FAKE_SET_SECONDS)
    rushing = PUNT_RUSHERS.get(receiving.get('call', 'safe'), ())
    for slot, a in field.actors.items():
        if a.side != FS.DEFENSE:
            continue
        notice = reveal + FAKE_READ * a.reaction
        if slot in rushing:
            before = RushKick()
            before.laneY = max(-RUSH_LANE_WIDTH, min(RUSH_LANE_WIDTH, a.y * RUSH_LANE_SHARE))
        elif slot in ('v1', 'v2'):
            before = ShadowGunner('g1' if slot == 'v1' else 'g2')
        elif slot == 'pr':
            before = Hold('waiting on it')
        else:
            before = ReturnSetUp(a.pos, FAKE_HOLDUP_SECONDS)
        a.objective = ReadsTheFake(before, notice)
    # ⚠️ THE KICKING TEAM PLAYS ITS PART FROM THE SNAP, NOT FROM THE MOMENT SOMEBODY HAS THE BALL (owner, 2026-10-01:
    # *"nobody on the offense does anything until the person that the snap is going to receives the ball. on fake
    # punter runs the whole offense just stays stationary"*). The protectors were handed a job that holds a spot and
    # the blocks were assigned at the takeoff, so for the 1.9 s of a snap and a set the punt team stood like statues.
    # It is their call: on a punter run or a pass they protect as on a punt -- that is what sells it -- and on a direct
    # snap the line fires off on its run blocks with the snap.
    gap = None
    if kind == 'snap':
        # up the middle, to the less crowded side of the snapper: the edge is where the return team's rushers and its
        # widest men are, and a direct snap that bent out there ran into its own wing's man. Called before the snap,
        # off the look the return team shows.
        gap = min(('B-left', 'B-right'), key=lambda g: sum(1 for d in field.side(FS.DEFENSE)
                                                          if abs(d.y - FS.GAPS.get(g, 0.0)) < 2.5 and d.x < los + 6.0))
        runBlocks = _fakeRunBlocks(field, los, gap)
        for slot, job in runBlocks.items():
            field.get(slot).objective = job
        for slot in PROTECTION:
            if slot not in runBlocks and slot != 'pp':
                field.get(slot).objective = Shield(field.get(slot).pos, punch=True, threats=('RushKick', 'PursueBall'))
        field.get('pp').objective = Hold('take the snap')
    else:
        for slot in PROTECTION:
            field.get(slot).objective = Shield(field.get(slot).pos, punch=True, threats=('RushKick', 'PursueBall'))
    for g in ('g1', 'g2'):
        a = field.get(g)
        a.objective = FakeRoute((a.x + 18.0, a.y), (a.x + 40.0, a.y))
    field.get('p').objective = Punter()
    if kind == 'pass':
        for w in ('pw1', 'pw2'):
            a = field.get(w)
            side = 1.0 if a.y >= 0.0 else -1.0
            a.objective = FakeRoute((los + FAKE_FLAT_DEPTH, a.y + side * FAKE_FLAT_WIDTH),
                                    (los + FAKE_FLAT_DEPTH + 10.0, a.y + side * (FAKE_FLAT_WIDTH + 2.0)))
    field.moveLog.append(('p', None, 'fake ' + kind))
    # the snap: to the up-back on the direct snap, else to the punter
    to = 'pp' if kind == 'snap' else 'p'
    ls, catcher = field.get('ls'), field.get(to)
    field.giveBall(None)
    secs = FAKE_SNAP_SECONDS if kind == 'snap' else SNAP_SECONDS
    field.ball = FS.BallInAir(frm='ls', to=to, at=(catcher.x, catcher.y), seconds=secs, z=1.1,
                              origin=(ls.x, ls.y), z0=0.4, total=secs)
    while field.ball is not None and field.ball.seconds > 1e-9:
        field.step(min(FS.STEP_SECONDS, field.ball.seconds))
    field.ball = None
    field.giveBall(to)
    remaining = 22.5
    if kind in ('snap', 'punter run'):
        if kind == 'punter run':
            setAt = field.clock + FAKE_RUN_SELL_SECONDS
            while field.clock < setAt - 1e-9:
                field.step(min(FS.STEP_SECONDS, setAt - field.clock))
        carrier = field.get(to)
        if kind == 'punter run':
            # the punter takes the edge with fewer return men on it
            gap = 'D-right' if sum(d.y > 0 for d in field.side(FS.DEFENSE)) <= sum(d.y < 0 for d in field.side(FS.DEFENSE)) \
                else 'D-left'
        # ⚠️ THE RETURN TEAM KEEPS ITS READ AND THE BLOCKERS KEEP THEIR MEN. The carry's generic re-aim turned every
        # return man straight into pursuit -- the read delay gone the instant the ball moved -- and turned the line into
        # lead blockers, who escort a few yards in front of the ball: with the punter fourteen yards deep, all seven ran
        # back toward him. So the defense is left as it is, and the kicking team blocks for a runner coming THROUGH it.
        keep = {slot: a.objective for slot, a in field.actors.items() if a.side == FS.DEFENSE}
        field.assignCarryObjectives(to, gap=gap, returning=True)
        for slot, job in keep.items():
            field.get(slot).objective = job
        for slot, a in field.actors.items():
            if a.side != FS.OFFENSE or slot == to:
                continue
            if isinstance(a.objective, FS.ReturnBlock) and a.engagedWith:
                a.objective.stalk = a.engagedWith           # on his man: he stays on him
        if kind == 'snap':
            for slot, job in runBlocks.items():
                field.get(slot).objective = job
            field.get('p').objective = Hold('fake')
        if kind == 'punter run':
            carrier.objective = FS.CarryTheBall(gap=gap, concept='sweep', meshSeconds=0.0, committed=True, tookIt=True)
        else:
            # ⚠️ HE PRESSES THE HOLE FIRST. Entered at the daylight phase -- a catch's entry -- he read open-field lanes
            # in a crowded box from the moment he had it and zigzagged into his own blockers. A back who takes it
            # behind the line presses his called hole, reads it as he gets there, and only then cuts (`CarryTheBall`).
            carrier.objective = FS.CarryTheBall(gap=gap, meshSeconds=field.clock, tookIt=True, committed=False)
        carried = I.carryUntilDown(field, to, rng, maxSeconds=remaining, recorder=recorder, startX=los,
                                   startEvent='handoff')
        gain = float(carried['yards'])
        out.update(gain=round(gain, 1), carrier=to, tackledBy=carried.get('tackledBy'),
                   touchdown=bool(carried.get('touchdown')), spotReal=carried.get('spotReal'),
                   fumble=carried.get('fumble'), possessionLost=bool(carried.get('possessionLost')))
    else:
        # he sets as if to kick, then throws: to the open man past the sticks if there is one
        setAt = field.clock + FAKE_SET_SECONDS
        while field.clock < setAt - 1e-9:
            field.step(min(FS.STEP_SECONDS, setAt - field.clock))
        p = field.get('p')
        p.armStrength = float(kicking.get('attrs', {}).get('k', {}).get('armStrength', 60.0))

        def openness(r):
            return min((_m.hypot(d.x - r.x, d.y - r.y) for d in field.side(FS.DEFENSE)), default=20.0)
        targets = [field.get(s) for s in ('pw1', 'pw2', 'g1', 'g2')]
        to = max(targets, key=lambda r: openness(r) + (2.0 if r.x >= los + ytg else 0.0)).slot
        r = field.get(to)
        aim = (r.x, r.y)
        T = 1.0
        for _ in range(3):
            T = FS.chooseFlight(p, (p.x, p.y), aim, r, field=field)
            aim = (r.x + r.vxs * T, r.y + r.vys * T)
        acc = _share(getattr(p, 'accuracy', 80.0))
        miss = rng.gauss(0.0, 0.6 + 2.0 * (1.0 - acc))
        ang = rng.random() * 2.0 * _m.pi
        aim = (aim[0] + miss * _m.cos(ang), aim[1] + miss * _m.sin(ang))
        field.giveBall(None)
        field.throw('p', to, aim, T, z=FS.THROW_Z_CHEST)
        field.moveLog.append(('p', to, 'fake throw'))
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
            end = field.realX(min(catcher.x, FS.GOAL_LINE))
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
    elif out.get('intercepted'):
        out['outcome'] = 'fake ' + kind + ', intercepted'
    elif converted:
        out['outcome'] = 'fake ' + kind + ', converted'
    else:
        out['outcome'] = 'fake ' + kind + ', stopped'
    out['converted'] = converted
    if out.get('spotReal') is not None:
        out['net'] = round(float(out['spotReal']) - los, 1)
    return out


def _afterKickJobs(field, kickY):
    """The kick is away: the jams let go and the front peels back to wall for the returner; the protectors cover."""
    for slot, a in field.actors.items():
        if a.side == FS.OFFENSE:
            if slot.startswith('f') and slot in ('f1', 'f2', 'f3', 'f4', 'f5', 'f6', 'f7', 'f8'):
                other = field.get(a.engagedWith) if a.engagedWith else None
                if other is not None and other.engagedWith == slot:
                    other.engagedWith = None
                a.engagedWith, a.engagedSeconds = None, 0.0
                a.objective = FS.ReturnBlock(gapY=a.y)
        else:
            if slot == 'p':
                a.objective = PuntSafety()
            elif slot not in ('g1', 'g2') and not isinstance(a.objective, CoverKick):
                a.objective = CoverKick(a.y - kickY)


def _muffs(pr, ball, field, rng, knuckle=False, fair=False, kind='punt') -> bool:
    """Does he muff it: the punt return's roll, at the measured share for this kind of catch (`MUFF_SHARE`)."""
    share = MUFF_SHARE['fair' if fair else kind]
    if share <= 0.0:
        return False
    hands = _share(getattr(pr, 'hands', 80.0))
    # a man on him as it comes down is what rattles a returner who means to run; a fair catch cannot be touched
    traffic = not fair and any(d.downFor <= 0.0 and _m.hypot(d.x - pr.x, d.y - pr.y) <= 2.0
                               for d in field.side(FS.DEFENSE))
    p = (PR_MUFF_BASE + PR_MUFF_HANDS * (1.0 - hands) + PR_MUFF_HANG * max(0.0, ball.total - 4.0)
         + (PR_MUFF_TRAFFIC if traffic else 0.0))
    # his focus on the ball: the measured figure at focus 80, more for a jittery man, less for a focused one
    p *= max(0.2, 1.0 + PR_MUFF_FOCUS * (0.5 - _share(getattr(pr, 'focus', 80.0))) * 2.0)
    # the moment: a big catch he can rise to or tighten up on (`FS.clutchError`)
    nerves, _how = FS.clutchError(pr, getattr(field, 'pressure', 0.0), rng)
    p *= nerves
    return rng.random() < p * share * (PUNT_KNUCKLEBALL_MUFF if knuckle else 1.0)


# ⚠️ A PUNT ON THE GROUND IS ITS OWN BALL (owner, 2026-10-15: *"I remember seeing the ball being really squirrelly when it
# landed"*). On the loose ball's bounce (`FS.LooseBall`: a third of its fall speed back up, any turn to +/-70 degrees,
# even odds) a punt landing at ~23 yd/s downward hopped a median 2.6 yards high -- eight feet -- and a quarter of them
# ended 3-8 yards off their line, while rolling only 2.1 yards on (NFL BDB 2018: 4.3 end over end, 5.9 a spiral). A
# SPIRAL lands on its flank and skids on: a low hop, a small turn. An END-OVER-END ball lands on a point: it checks up,
# hops or skips, and turns more. Either now and then takes a bad hop (`PUNT_BAD_HOP`). The loose ball itself -- fumbles,
# muffs, blocked kicks -- is left as it was fitted.
PUNT_PIN = FS._os.environ.get('FLOOS_PUNT_PIN', '1') not in ('0', 'False')   # (`CoverKick._pin`)
PIN_FROM_GOAL = 2.0              # yards: he cuts a rolling punt off this far from the goal line
PIN_SLOW = 1.5                   # yd/s: rolling slower than this he just goes and downs it
PUNT_BALL = FS._os.environ.get('FLOOS_PUNT_BALL', '1') not in ('0', 'False')
PUNT_REST = {'spiral': (0.15, 0.30), 'end': (0.10, 0.45)}    # share of its fall speed a bounce gives back
PUNT_TURN_SD = {'spiral': 12.0, 'end': 22.0}                 # degrees, sd, a bounce turns it
PUNT_KEEP = {'spiral': (0.70, 0.92), 'end': (0.60, 0.95)}    # share of its ground speed a bounce keeps
PUNT_BAD_HOP = 0.12                                          # ...and now and then one goes anywhere
PUNT_BAD_HOP_TURN = 60.0
PUNT_OUT_WHERE_CROSSED = FS._os.environ.get('FLOOS_PUNT_OUT_CROSSED', '1') not in ('0', 'False')   # (`_sidelineCrossing`)
PUNT_ROLL_DECEL = float(FS._os.environ.get('FLOOS_PUNT_ROLL_DECEL', '3.5'))   # yd/s^2 on the ground


class PuntBall(FS.LooseBall):
    """An untouched punt on the ground: a spiral skids on, an end-over-end ball checks up or skips (`endOver`)."""
    endOver = False

    def advance(self, dt, rnd):
        self.age += dt
        self.prev = (self.x, self.y)               # where it was a step ago: where it crossed the sideline is between
        self.x += self.vx * dt
        self.y += self.vy * dt
        kind = 'end' if self.endOver else 'spiral'
        if self.z > 0.0 or self.vz > 0.0:
            self.z += self.vz * dt - 0.5 * FS.GRAVITY_YPSS * dt * dt
            self.vz -= FS.GRAVITY_YPSS * dt
            if self.z <= 0.0:
                self.z = 0.0
                lo, hi = PUNT_REST[kind]
                up = -self.vz * (lo + (hi - lo) * rnd.random())
                self.vz = up if up > 1.0 else 0.0
                bad = rnd.random() < PUNT_BAD_HOP
                deg = ((rnd.random() * 2.0 - 1.0) * PUNT_BAD_HOP_TURN if bad
                       else max(-45.0, min(45.0, rnd.gauss(0.0, PUNT_TURN_SD[kind]))))
                lo, hi = PUNT_KEEP[kind]
                keep = lo + (hi - lo) * rnd.random()
                t = _m.radians(deg)
                c, s_ = _m.cos(t), _m.sin(t)
                self.vx, self.vy = (self.vx * c - self.vy * s_) * keep, (self.vx * s_ + self.vy * c) * keep
            return
        sp = _m.hypot(self.vx, self.vy)
        if sp > 1e-9:
            k = max(0.0, sp - PUNT_ROLL_DECEL * dt) / sp
            self.vx, self.vy = self.vx * k, self.vy * k


# ⚠️ A PUNT OUT OF BOUNDS IS SPOTTED WHERE IT CROSSED THE SIDELINE (owner, 2026-10-28: *"if it lands out of bounds ... the
# ball gets spotted where it actually crossed out of bounds in the air, not placed laterally from there it came down"*).
# A punt over the sideline in flight flew on to where it would have come down and was spotted level with THAT, past the
# sideline -- yards downfield of where it went out on a ball kicked across the field -- and one bouncing or rolling out
# was spotted where the step ended, a little past the line. Both now take the point where its path crossed it.
def _sidelineCrossing(field, p0, p1):
    """Where the ground path from p0 (in bounds) to p1 (out) crosses a sideline, or None if it never left by a side."""
    lo, hi = FS.sidelines(field)
    y0, y1 = p0[1], p1[1]
    edge = hi if y1 >= hi else lo if y1 <= lo else None
    if edge is None or abs(y1 - y0) < 1e-9:
        return None
    t = max(0.0, min(1.0, (edge - y0) / (y1 - y0)))
    return (p0[0] + (p1[0] - p0[0]) * t, edge)


def _flightOutOfBounds(field, ball):
    """Where an untouched punt first crossed the sideline in the air, or None: its path sampled, then the crossing
    found between the last sample in bounds and the first out."""
    T = max(1e-6, float(ball.total))
    n = max(8, int(T / 0.02))
    prev = ball.posAt(0.0)
    if not FS.inBounds(prev[:2], field):
        return None
    for i in range(1, n + 1):
        cur = ball.posAt(T * i / n)
        lo, hi = FS.sidelines(field)
        if not (lo < cur[1] < hi):
            return _sidelineCrossing(field, prev[:2], cur[:2])
        prev = cur
    return None


def _untouched(field, rng, dt):
    """One step of a punt on the ground that nobody on the return team has touched: (ending, slot) or None."""
    b = field.looseBall
    rnd = FS.sideRandom(field, 'puntroll', round(field.clock, 4))
    b.advance(dt, rnd if rnd is not None else rng)
    if b.x <= FS.OWN_GOAL:
        return ('touchback', None)
    if not FS.inBounds(b.pos, field):
        b.crossedAt = _sidelineCrossing(field, getattr(b, 'prev', b.pos), b.pos)
        return ('out of bounds', None)
    if b.z <= FS.RECOVER_HEIGHT:
        for d in field.side(FS.DEFENSE):
            if d.downFor <= 0.0 and _m.hypot(d.x - b.x, d.y - b.y) <= FS.RECOVER_REACH:
                return ('downed', d.slot)
    if b.z <= 0.0 and _m.hypot(b.vx, b.vy) < 0.3:
        return ('dead', None)
    return None


def resolvePunt(kicking, receiving, rng, los=30.0, hashY=0.0, recorder=None, observer=None, ytg=None, fake='auto'):
    """A punt from snap to whistle. Positions in the result are in the KICKING team's frame.

    `fake`: 'auto' lets the kicking team decide (`chooseFake`); None never fakes; or a kind to force one."""
    import initiative as I
    kind = chooseFake(kicking, los, ytg, rng) if fake == 'auto' else fake
    if kind:
        return resolveFake(kicking, receiving, rng, kind, los=los, ytg=ytg if ytg is not None else 3.0,
                           hashY=hashY, recorder=recorder)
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
    field.kickProtect = lambda: _blockPoint(field)      # the protection is dice until the kick (`FS.KICK_DICE`)
    field.kickDiceBeat = FS.KICK_DICE_BEAT_PUNT
    start = field.clock
    while field.ball is not None and field.ball.seconds > 1e-9:
        field.step(min(FS.STEP_SECONDS, field.ball.seconds))
    field.ball = None
    field.giveBall('p')
    operation = CATCH_TO_KICK_SECONDS
    if rng.random() < PUNT_BAD_SNAP:
        operation += PUNT_BAD_SNAP_SECONDS[0] + (PUNT_BAD_SNAP_SECONDS[1] - PUNT_BAD_SNAP_SECONDS[0]) * rng.random()
        out['badSnap'] = True
        field.moveLog.append(('ls', None, 'bad snap'))
    # he hurries for the rush he can see coming at him as he catches it
    coming = sum(1 for r in field.side(FS.OFFENSE) if isinstance(r.objective, RushKick))
    hurry = min(1.0, coming / PUNT_HURRY_RUSHERS)
    operation -= PUNT_HURRY_SECONDS * hurry
    kickAt = field.clock + operation
    field.puntStepsUntil = kickAt - PUNTER_DROP_SECONDS      # his steps end as he drops it to his foot (`Punter.pace`)
    while field.clock < kickAt - 1e-9:
        field.step(min(FS.STEP_SECONDS, kickAt - field.clock))
    field.kickProtect = None
    # the kick
    kind, aimX, aimY = choosePunt(field, p, field.get('pr'), rng)
    ball, kick = kickPunt(field, p, kind, aimX, aimY, rng, speedShare=1.0 - (1.0 - PUNT_HURRY_SPEED) * hurry)
    if PUNT_SHARED_BLOCK_TEST:
        expected, _x = kickPunt(field, p, 'standard', None, 0.0, _NoError())
        blocker = blockedOnTheRise(field, ball, expected)
    else:
        blocker = blockedBy(field, p, ball)
    if blocker is not None:
        out.update(puntType=kind, shank=False, hang=0.0, gross=0.0, operation=round(field.clock - start, 2),
                   blockedBy=blocker, rushCall=receiving.get('call', 'safe'))
        field.moveLog.append((blocker, 'p', 'blocked punt'))
        return _blocked(field, rng, p, blocker, out, los, recorder)
    out.update(puntType=kind, shank=kick['shank'], hang=round(kick['hang'], 2), gross=round(kick['gross'], 1),
               kickSpeed=round(kick['speed'], 1), operation=round(field.clock - start, 2),
               rushCall=receiving.get('call', 'safe'),
               rushNearest=round(min((_m.hypot(r.x - p.x, r.y - p.y) for r in field.side(FS.OFFENSE)
                                      if r.slot != 'pr'), default=99.0), 1))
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
        # ⚠️ A MUFF IS A COLLISION, NOT A BALL THAT KEEPS FLYING (owner, 2026-10-01: *"the ball bounces away way too far
        # and fast"*). Handed the punt's own forward speed it shot off downfield at 12-14 yards a second. It hits a big
        # man's hands and chest, which take most of it: it caroms back the way it came, or off to the side, at a
        # fraction of its speed (`MUFF_REBOUND`), and drops at his feet (`_fumble` adds the usual squirt).
        rnd = FS.sideRandom(field, 'muff', round(field.clock, 4)) or rng
        turn = _m.radians((rnd.random() * 2.0 - 1.0) * MUFF_SCATTER)
        rx, ry = -bv[0] * MUFF_REBOUND, -bv[1] * MUFF_REBOUND
        c, sn = _m.cos(turn), _m.sin(turn)
        pr.heldV = (rx * c - ry * sn, rx * sn + ry * c)
        FS._fumble(field, pr, [])
        field.moveLog.append(('pr', None, 'muff'))
        carried = I._afterFumble(field, rng, field.los, None, [], None, recorder, None, remaining, True)
        lost = bool(carried.get('possessionLost'))
        out.update(outcome='muffed, lost' if lost else 'muffed, recovered', possessionLost=lost,
                   spotReal=carried.get('spotReal'), touchdown=bool(carried.get('touchdown')),
                   recoveredBy=(carried.get('fumble') or {}).get('recoveredBy'))
    elif PUNT_OUT_WHERE_CROSSED and _flightOutOfBounds(field, b) is not None:
        # over the sideline in the air: out where it crossed (`_flightOutOfBounds`), whatever the stands do with it
        at = _flightOutOfBounds(field, b)
        field.ball = None
        kind_ = 'touchback' if at[0] <= FS.OWN_GOAL else 'out of bounds'
        spot = FS.OWN_GOAL + 20.0 if kind_ == 'touchback' else at[0]
        field.moveLog.append(('pr', None, kind_))
        out.update(outcome=kind_, spotReal=round(field.realX(spot), 1), downedBy=None, returnYards=0.0,
                   outOfBoundsInAir=True)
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
        if PUNT_BALL:
            field.looseBall = PuntBall(b.at[0], b.at[1], 0.01, vx, vy, bv[2])
            field.looseBall.endOver = kind in ('pooch', 'coffin')
        else:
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
            crossed = getattr(lb, 'crossedAt', None) if PUNT_OUT_WHERE_CROSSED else None
            spot = crossed[0] if crossed is not None else FS.clampToField(lb.pos, field=field)[0]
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
            'legStrength': g('leg_strength', 75.0), 'accuracy': g('accuracy'),
            'pressureHandling': float(pl.get('pressure_handling') or 0.0)}


def returnCall(rng):
    """The return team's call, at the NFL's mix (`PUNT_RUSH_CALLS`)."""
    roll, acc = rng.random(), 0.0
    for call, share in PUNT_RUSH_CALLS:
        acc += share
        if roll < acc:
            return call
    return 'safe'


def harnessTeam(rng, P):
    import types
    import skills as SK
    pos = {'qb': 'QB', 'rb': 'RB', 'wr1': 'WR', 'wr2': 'WR', 'te': 'TE', 'k': 'K'}
    attrs, speeds = {}, {}
    kicker = None
    for slot, pool in pos.items():
        pl = rng.choice(P[pool])
        a = _rosterAttrs(pl)
        a['armStrength'] = float(pl.get('arm_strength') or 60.0)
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
    receiving['call'] = returnCall(rng)
    receiving['overload'] = rng.choice((-1.0, 1.0))
    kicking['boldness'] = rng.random()
    kicking['ytg'] = 1.0 + int(12.0 * rng.random() ** 1.3)
    hashY = rng.choice((-1.0, 0.0, 1.0)) * 3.08
    return kicking, receiving, los, hashY
