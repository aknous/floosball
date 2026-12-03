"""Kickoffs on the physical field (2026-10-02): the traditional kickoff (owner: NFL 2018-20 rules), and the onside kick.

THE PLAY, in the RETURN team's frame -- as a punt is played (`punt.resolvePunt`): the return team is the offense and does
the blocking, the kicking team is the defense and gets off blocks to the ball. The tee is at the kicking team's 35, which
is x = 65 here; the return team's goal is x = 0. Results come back as where the next snap is and who has it.

  * Formation (measured, NFL BDB 2022 `bdb_kickoff_track.py`, 2018, deep kicks): ten of the kicking team in a line 1.2
    yards behind the tee, five a side at 4.5, 8.6, 12.7, 17.5 and 21.5 yards wide, all but standing (1.7 behind it one
    second before the kick); the kicker at the tee. The return team's front five 14-15 yards off the tee, three more at
    18-24, two up-backs at 45-47 and the returner 66 deep -- a yard into his end zone (PFF formation 8-0-2 on 92%).
  * The kick (`kickDeep`): the field goal's ball (`fieldgoal.flight`, its measured drag) at the kickoff's own measured
    launch (`bdb_kickoff_flight.py`): 44.5 yd/s at 43 degrees for the league's median leg, landing 69 yards out after
    4.1 s (NFL 71 and 4.0) -- four yards a second more than a field goal leaves with, the tee and the run-up. His leg sets
    the speed as it does a field goal's, his accuracy how far it strays; about a quarter are aimed at the numbers.
  * The coverage runs its lanes to where it is coming down (`punt.CoverKick`); the kicker trails as the last man.
  * The front eight retreat to set up about 28 yards in front of where it will be caught (NFL p50 28.1 at the catch) and
    block for the return once he has it (`FS.ReturnBlock`); the up-backs hold in front of him.
  * The returner fields what he can get to. In his end zone he kneels or brings it out: NFL deep kicks caught five or
    more yards deep came out 1.9% of the time, 0-5 deep 37%, in the field of play 97% -- how deep he will bring one out
    from is his nerve (`KR_BRING_OUT`). Muffs are the punt's (`punt._muffs`).
  * A ball nobody catches: into the end zone is a touchback; out of bounds untouched puts it at the receiving 40; on the
    field it is live for both teams (a free kick) and whoever comes up with it has it.
  * Touchback at the 25 (2018-20). The return is the carry every return runs (`initiative.carryUntilDown`).

THE ONSIDE KICK (`resolveOnside`): a ball kicked skidding along the turf toward one side, the hands team eight-deep at 11 yards
(measured, 51 kicks), both units going for it. The kicking team may not touch it until it has gone ten yards, unless a
receiver touched it first; whoever comes up with it has it, and the kicking team cannot advance it. NFL 2018-20: the
kicking team recovered 8% of obvious onside kicks and 14% of surprise ones. Nothing here rolls that: the ball and the
two units race, and the kicking team wins when the ball takes long enough to reach ten yards for its men to be there.

⚠️ NOT MODELLED: flat kicks; squib, pooch, the safety free kick and the surprise onside (`kickoffChoice`) are now built,
penalties, and fair catches (5 in 7,843).

Reference: `tools/nfl_reference/bdb_kickoff.py`, `bdb_kickoff_track.py`, `bdb_kickoff_flight.py`, `bdb_onside_ball.py`.
"""
import math as _m
import random as _random

import field_state as FS
import fieldgoal as FG
import punt as PU

KICKOFF_ENABLED = True
# ── the spot and the rules (NFL 2018-20) ─────────────────────────────────────────────────────────────────────────────
KICKOFF_FROM = 35.0              # the kicking team's own 35
KICKOFF_TOUCHBACK = 25.0         # a touchback: the receiving team's 25
KICKOFF_OOB_SPOT = 40.0          # out of bounds untouched: the receiving team's 40
ONSIDE_YARDS = 10.0              # the kicking team may not touch it until it has gone this far (unless a receiver has)
# ⚠️ A KICKER WHO TOUCHES IT SHORT HAS DOWNED IT FOR THEM (owner, 2026-10-02: *"there are no penalties, so if a player on
# the kicking team touches the ball too early then its downed there and thats where the receiving team takes
# possession"*). Nothing stops a kicking-team man going for a ball short of ten -- his discipline does: the first time he
# could get his hands on one, he either waits for it to cross or grabs it, and a grab ends the play at that spot.
ONSIDE_EARLY_GRAB = 0.5           # chance he grabs too early at discipline 60, falling to none at 100 (designed)
RETURN_SECONDS = 22.5            # a guard on the return, not a rule
UNTOUCHED_SECONDS = 8.0          # ...and on a ball nobody has caught

# ── the kick (`bdb_kickoff_flight.py`, 2018: 2,305 deep kicks) ──────────────────────────────────────────────────────
KICKOFF_SPEED_AT_77 = 44.5       # yd/s off the tee for the league's median leg (77); a field goal's is 40.6
KICKOFF_ANGLE = 43.0             # degrees
KICKOFF_DIRECTIONAL = 0.25       # the share aimed at the numbers rather than the middle (PFF: C 75%, L 15%, R 10%)
KICKOFF_NUMBERS = 12.0           # ...this far off the middle where it comes down (NFL catch width p10/p90 -13 / +14)
KICKOFF_TEE_Z = 0.3

# ── the other kicks (`bdb_kick_types.py`, `bdb_kick_choice.py`, 2018-20) ─────────────────────────────────────────────
# From the 35: deep 6,918; on a line ("flat") 319, a deep kick kept low (not built); pooch 224, high and short (fielded
# 52 yards out, returned 13, touchback 3%); squib 134, along the ground (fielded 48 out on the bounce, returned 11).
# After a safety the free kick is from the kicking team's own 20: punted from the hand 46 times in 72 (56 yards), off
# the tee 26 (72).
SAFETY_KICK_FROM = 20.0
SAFETY_PUNT_SHARE = 46.0 / 72.0   # measured: how a free kick after a safety is kicked, from the hand or off the tee
POOCH_ANGLE = 55.0                # degrees: hung up, so the coverage is under it when it comes down (designed)
POOCH_AIM = 50.0                  # yards from the tee he means it to come down: past the up-backs, in front of the
#                                   returner (designed; the NFL's are fielded a median 52 out)
# He squibs it to the up-backs (`RETURN_UPBACKS`, about 46 yards out): paced so the middle of his squibs, untouched,
# is still rolling when it reaches them -- 22 yd/s comes to rest a median 42 yards from the tee, 23 about 46.
SQUIB_SPEED = 23.0                # yd/s off the tee, kept low so it skips and bounces
SQUIB_ANGLE = 10.0                # degrees
SQUIB_FIELDERS = 2                # the up-backs and returner nearest it go and get it ...
SQUIB_TURN = 15.0                 # degrees a squib's bounce can turn it (designed; an onside kick's 40)
SQUIB_TUMBLE_TURN = 10.0          # ...and a skip off the turf (the onside kick's 30)
SQUIB_DROP = 12.0                 # ...and the front line turns and drops this far to block in front of them (designed)
# ⚠️ THE CHOICE IS THE MOMENT'S (measured shares by situation, `bdb_kick_choice.py`): the squib is the end of a half --
# take the return away when one return is all the half has left; the pooch is a team behind late -- keep it out of the
# returner's hands and short of the touchback, for the field and a chance at a muff. Otherwise it is kicked deep.
# ⚠️ THE SURPRISE ONSIDE KICK (2026-10-15): NFL 2018-20 kicking teams recovered 8% of obvious onside kicks and 14% of
# surprise ones, and a surprise came a few times a season league-wide. A bold coach calls it now and then at any point
# of a game (`kickoffChoice`); the return team, set for a deep kick, has to read it (`LateRead`).
SURPRISE_ONSIDE = FS._os.environ.get('FLOOS_SURPRISE_ONSIDE', '1') not in ('0', 'False')
SURPRISE_ONSIDE_RATE = (0.0, 0.012)   # a kickoff's chance: the most careful coach, the boldest (x boldness^2)
SURPRISE_READ_SECONDS = (0.1, 0.4)   # how long a return man takes to read it: instinct 100, instinct 60
KICK_CHOICE = {'half ending': (('squib', 0.115), ('pooch', 0.03)),      # the last 2:00 of the second or fourth quarter
               'behind late': (('pooch', 0.24), ('squib', 0.09)),       # the last 5:00 of the fourth, behind
               'other': (('pooch', 0.02), ('squib', 0.005))}

# ── who stands where (`bdb_kickoff_track.py`), as (yards in front of the tee toward the return team, width) ──────────
COVER_DEPTH = -1.2               # the coverage line, behind the tee
COVER_WIDTHS = (-21.5, -17.5, -12.7, -8.6, -4.5, 4.5, 8.6, 12.7, 17.5, 21.5)
RETURN_FRONT = ((14.0, -19.0), (14.5, -9.5), (14.5, 0.0), (14.5, 9.5), (14.0, 19.0), (18.1, -5.0), (23.6, -12.4),
                (23.6, 12.4))
RETURN_UPBACKS = ((45.3, -11.8), (47.3, 11.8))
RETURN_DEEP = 66.0
# the onside kick (51 kicks, 2019): the hands team eight across at 11, two wide at 16-17, a safety at 37; width + is
# toward the side it is kicked to
HANDS_TEAM = ((11.0, -18.0), (11.0, -12.0), (11.0, -6.0), (11.0, -1.5), (11.0, 3.0), (11.0, 7.0), (11.0, 11.0),
              (11.0, 15.0))
HANDS_WIDE = ((16.0, 18.7), (17.0, -14.8))
HANDS_SAFETY = (37.4, 3.0)
ONSIDE_COVER_WIDTHS = (-20.3, -17.0, -11.9, -7.0, -4.4, 6.7, 10.9, 17.5, 20.6, 23.1)

# ── the return ──────────────────────────────────────────────────────────────────────────────────────────────────────
KO_SET_DEPTH = 28.0              # the front sets up this far in front of the catch (NFL front eight at the catch, p50)
KO_SET_SQUEEZE = 0.7             # ...keeping this share of its width (designed)
KO_TURN_YARDS = 4.0              # ...and turns to face the coverage this close to his spot (designed)
KO_SET_IN_FRONT = FS._os.environ.get('FLOOS_KO_SET_IN_FRONT', '1') not in ('0', 'False')   # the front never sets up past the coverage (`KickoffSet.target`)
KO_SET_CUSHION = 3.0             # yards in front of the coverage's leading man the front keeps (designed)
KO_SET_MIN_DEPTH = 5.0           # ...and never closer to the catch than this (designed)
# ⚠️ HOW DEEP IN HIS END ZONE HE WILL BRING ONE OUT IS HIS NERVE, NOT A RATE. NFL 2018-20: from five or more deep 1.9%
# came out, from 0-5 deep 37%, from the field of play nearly all. A careful returner takes a knee on anything in the
# end zone; the boldest brings it out from four yards deep. Designed, inside what the NFL shows.
KR_BRING_OUT = (0.0, 4.0)        # yards deep: the most careful, the boldest
# ⚠️ A RETURN IS A CALLED PLAY (PFF, 2,921 NFL kickoff returns 2018-20: middle 49%, right 26%, left 25%, and the
# returner ran the side called on 86% of them). He runs his lane up to his wall and reads it from there; his blockers
# take their men's lane-side shoulders and drive them away from it (`SealBlock`). Stood between their man and the ball
# instead, as a punt's return blocks do, every blocked pair sat on the returner's path and every return stopped in it.
RETURN_CALLS = (('middle', 0.49, 0.0), ('right', 0.26, 1.0), ('left', 0.25, -1.0))
RETURN_LANE_WIDE = 9.0           # a side return's lane: this far off the middle (designed: outside the hash)

# ── the onside kick's ball (`bdb_onside_ball.py`) ───────────────────────────────────────────────────────────────────
# ⚠️ MEASURED, 165 kicks 2018-20: it leaves the tee at 57-58 degrees off straight toward the kick side (middle half 47-64) -- far wider than it looks from the stands, which see where it is caught, not where it
# went -- and its ground track (13.5 yards from the tee at 1.0 s, 21.9 at 2.4 s) is the loose ball's own skid
# (`FS.BALL_SKID_DECEL`) -- so it is kicked along the turf and skids, it does not bounce.
# ⚠️ IT WAS GIVEN A HOP, AND THE FIRST BOUNCE KILLED IT (owner, 2026-10-02: *"the onside kick doesnt seem like it travels
# the amount of yards it needs to to be a legal kick"*). The loose ball's bounce is a fumble's -- it keeps 45-85% of its
# ground speed and turns up to 70 degrees at random -- so a kick launched off the tee with a hop lost a third of its pace
# and its direction on landing: it came to rest a median 6.7 yards downfield (NFL 11) and 24% passed ten.
# ⚠️ AND THE FIRST SPEED WAS READ TOO LOW: taken over the first 0.3 s from the kick EVENT, which (as on a field goal,
# `bdb_fg_flight.py`) comes before the foot meets the ball. From 0.2-0.5 s: p50 14.8 yd/s (middle half 10.9-17.2) at a
# moment about a quarter second into the skid, so 15.7 off the foot.
ONSIDE_SPEED = (15.7, 4.7)       # yd/s off the tee, and its spread (NFL; the kick is aimed, see `ONSIDE_AIM_YARDS`)
ONSIDE_HEADING = (58.0, 12.0)    # degrees off straight, toward the side it is kicked to
# ⚠️ HE KICKS IT FAR ENOUGH ON PURPOSE (owner, 2026-10-02: *"there are still some onside kicks that dont make it 10
# yards"*). Drawn from the NFL's spread of speeds, a tenth of kicks left the tee under 7 yd/s and could never reach ten
# yards downfield at a 58-degree heading -- balls the 2D tracking sees as slow are probably hops whose height it cannot
# see. Nobody means to kick an onside kick short. He picks the pace that would skid it to where the measured median kick
# goes untouched (15.7 yd/s at 58 degrees through `FS.BALL_SKID_DECEL`: 18.7 yards downfield; the hands team, at 11,
# usually has it before then) and misses that pace by his accuracy, as a field goal misses its line.
ONSIDE_AIM_YARDS = ONSIDE_SPEED[0] ** 2 / (2.0 * FS.BALL_SKID_DECEL) * _m.cos(_m.radians(ONSIDE_HEADING[0]))
ONSIDE_PACE_ERR = (0.18, 0.08)   # sd of his pace as a share of what he meant: at accuracy 60, and at 100 (designed)
# ⚠️ THE HOP KICK (owner, 2026-10-02: *"can we try a straighter onside kick, one that doesnt have such a severe angle, but
# make it have the weird bounces that onside kicks are known for?"*). An owner design, not a measurement: tracking is flat
# and cannot see a hop at all, so the 58 degrees above describes the skidder it could see. Here the kicker tops the ball
# into the turf a few degrees off straight; it comes up head-high, lands near the hands team's front line and then
# tumbles -- a prolate ball rolling end over end, which kicks up off its points without warning. Its bounces are its
# own (`HopBall`), not a fumble's: a fumble's bounce throws away most of the pace, which is the opposite of what a ball
# kicked along the ground does. The skidder stays in `ONSIDE_KICKS`, at no weight, for comparison.
# Two hops, half the time each: the POP-UP (hung for his men, below) and the BOUNCER (topped low and hard so it goes end
# over end along the turf -- where the bounces live; a pop-up is mostly caught before it lands). The skidder weighs 0.
ONSIDE_KICKS = (('pop', 0.5), ('bouncer', 0.5), ('skid', 0.0))
# ⚠️ THE BOUNCER IS AIMED WHERE THE MEASURED KICK GOES (owner, 2026-10-02: *"the ball needs to go 10 yards"*). A round
# 9.5 yd/s left 11% of bouncers dying short of ten untouched: the point bounces that make it a bouncer take pace with
# them. He kicks it so the middle of his bouncers carries as far as the middle of the NFL's untouched onside kicks
# (`ONSIDE_AIM_YARDS`, 18.7 downfield); measured, 11.8 yd/s takes it 18.6, and 4% still die short -- a mishit, which the
# receiving team picks up at its leisure.
ONSIDE_BOUNCER_SPEED = 11.8       # yd/s along the ground
ONSIDE_BOUNCER_APEX = (0.9, 0.2)  # yards: its first hop, about knee to waist high (designed)
ONSIDE_HOP_HEADING = (22.0, 7.0)  # degrees off straight toward the kick side (designed)
# ⚠️ HE HANGS IT FOR HIS OWN MEN, NOT AT A HEIGHT. A hop given a fixed 2.5 yards came down in 1.4 s with the nearest
# kicker still 8 yards off, and the hands team caught 9 in 10 in the air uncontested: a pop-up is only an onside kick if
# the kicking team gets there as it comes down. So he picks the hang his fastest man to the landing needs (his reaction
# plus `FS.timeToCover`) -- a hop of a little over four yards from a standing start -- and misses it by his accuracy.
ONSIDE_HOP_APEX = (1.5, 5.0)      # yards: the lowest and highest hop he will try to put up
ONSIDE_HOP_CARRY = 12.0           # yards along its line to the first landing, past the ten when he hits it right (designed)
HOP_REST = (0.25, 0.65)           # share of its fall speed a bounce gives back -- a point or a flank, nobody knows which
HOP_TURN = 40.0                   # degrees a bounce can turn it
HOP_KEEP = (0.55, 0.95)           # share of its ground speed a bounce keeps: it was kicked along, not dropped
HOP_TUMBLE_SPEED = 3.0            # yd/s: rolling faster than this it is going end over end ...
HOP_TUMBLE_RATE = 1.5             # ...and kicks up off a point this often a second
HOP_TUMBLE_POP = (1.5, 3.5)       # yd/s up when it does (a hand to a knee high)
HOP_TUMBLE_TURN = 30.0            # degrees it can go off line when it kicks up
# ⚠️ AND NOW AND THEN IT LANDS ON A POINT. A ball tumbling end over end that comes down on its nose stands up and takes
# its pace with it: ground speed turned into height, the hop that sails over a man set to field it at his knees. Without
# it the bounces above die away -- the later hops ran a median 0.3 yards and never higher than half a yard.
HOP_POINT_CHANCE = 0.3            # share of bounces (and tumbles) that come off a point (designed)
HOP_POINT_LIFT = (0.25, 0.6)      # share of its ground speed turned upward when one does


class HopBall(FS.LooseBall):
    """An onside kick driven into the turf: a big first hop, then a tumbling ball that bounces where it likes. Caught in
    the air by whoever has hands up to it (`FS.looseBallStep`'s `airCatch`)."""
    airCatch = True
    turn, tumbleTurn = HOP_TURN, HOP_TUMBLE_TURN     # how far a bounce can send it off line

    def advance(self, dt, rnd):
        self.age += dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        if self.z > 0.0 or self.vz > 0.0:
            self.z += self.vz * dt - 0.5 * FS.GRAVITY_YPSS * dt * dt
            self.vz -= FS.GRAVITY_YPSS * dt
            if self.z <= 0.0:
                self.z = 0.0
                up = -self.vz * (HOP_REST[0] + (HOP_REST[1] - HOP_REST[0]) * rnd.random())
                self.vz = up if up > 0.8 else 0.0
                self._turn(rnd, self.turn, HOP_KEEP[0] + (HOP_KEEP[1] - HOP_KEEP[0]) * rnd.random())
                self._point(rnd)
            return
        sp = _m.hypot(self.vx, self.vy)
        if sp > 1e-9:
            k = max(0.0, sp - FS.BALL_SKID_DECEL * dt) / sp
            self.vx, self.vy = self.vx * k, self.vy * k
        if sp > HOP_TUMBLE_SPEED and rnd.random() < HOP_TUMBLE_RATE * dt:
            self.vz = HOP_TUMBLE_POP[0] + (HOP_TUMBLE_POP[1] - HOP_TUMBLE_POP[0]) * rnd.random()
            self.z = 0.001
            self._turn(rnd, self.tumbleTurn, 1.0)
            self._point(rnd)

    def _point(self, rnd):
        if rnd.random() >= HOP_POINT_CHANCE:
            return
        sp = _m.hypot(self.vx, self.vy)
        lift = HOP_POINT_LIFT[0] + (HOP_POINT_LIFT[1] - HOP_POINT_LIFT[0]) * rnd.random()
        self.vz = max(self.vz, 0.0) + lift * sp
        self.z = max(self.z, 0.001)
        k = _m.sqrt(max(0.0, 1.0 - lift * lift))          # the pace that went up is not going forward
        self.vx, self.vy = self.vx * k, self.vy * k

    def _turn(self, rnd, deg, keep):
        t = _m.radians((rnd.random() * 2.0 - 1.0) * deg)
        c, s_ = _m.cos(t), _m.sin(t)
        self.vx, self.vy = (self.vx * c - self.vy * s_) * keep, (self.vx * s_ + self.vy * c) * keep


def _share(v, lo=60.0, hi=100.0):
    return max(0.0, min(1.0, (float(v) - lo) / (hi - lo)))


def kickoffSpeed(kicker) -> float:
    """How fast his kickoff leaves the tee, yd/s: his leg, as a field goal's (`fieldgoal.kickSpeed`)."""
    return FG.kickSpeed(kicker) - FG.FG_SPEED_AT_77 + KICKOFF_SPEED_AT_77


# ── the ball ────────────────────────────────────────────────────────────────────────────────────────────────────────
def kickoffChoice(quarter, secsLeft, lead, rng, boldness=None):
    """How a team kicks off at this moment of the game: 'deep', 'pooch', 'squib' (`KICK_CHOICE`) or -- a bold coach's
    call, any time but the obvious onside moments -- 'surprise' (`SURPRISE_ONSIDE_RATE`). `boldness` 0..1, the coach's
    aggressiveness; None, no surprise."""
    if (SURPRISE_ONSIDE and boldness is not None and quarter <= 4
            and rng.random() < SURPRISE_ONSIDE_RATE[0] + (SURPRISE_ONSIDE_RATE[1] - SURPRISE_ONSIDE_RATE[0]) * boldness ** 2):
        return 'surprise'
    if quarter == 4 and secsLeft <= 300 and lead < 0:
        when = 'behind late'
    elif quarter in (2, 4) and secsLeft <= 120:
        when = 'half ending'
    else:
        when = 'other'
    r = rng.random()
    for kind, share in KICK_CHOICE[when]:
        if r < share:
            return kind
        r -= share
    return 'deep'


def _speedForCarry(carry, angle):
    """The speed off the tee that carries a kick `carry` yards at `angle` through still air (`FG.flight`'s drag)."""
    lo, hi = 5.0, 60.0
    for _ in range(30):
        mid = 0.5 * (lo + hi)
        last = FG.flight(0.0, 0.0, mid, angle, 0.0, until=8.0)[-1]
        lo, hi = (mid, hi) if last[1] < carry else (lo, mid)
    return 0.5 * (lo + hi)


def kickDeep(field, kicker, teeX, rng, wind=None, angle=None, carry=None):
    """He kicks it deep: (KickedBall, details). In the return team's frame: the kick goes toward -x. `angle` / `carry`:
    a pooch, hung higher and meant to come down `carry` yards out (its speed the one that carries it there in still air)."""
    acc = _share(getattr(kicker, 'accuracy', 80.0))
    meant = _speedForCarry(carry, angle) if carry is not None else kickoffSpeed(kicker)
    speed = min(meant, kickoffSpeed(kicker)) + rng.gauss(0.0, FG._lerp(FG.FG_SPEED_ERR, acc))
    angle = (KICKOFF_ANGLE if angle is None else angle) + rng.gauss(0.0, FG._lerp(FG.FG_ANGLE_ERR, acc))
    aimY = 0.0
    if carry is None and rng.random() < KICKOFF_DIRECTIONAL:
        aimY = KICKOFF_NUMBERS * (1.0 if rng.random() < 0.5 else -1.0)
    # aimed at where it comes down: straight at the middle, or angled toward the numbers over its carry
    reach = 70.0 if carry is None else carry
    aim = _m.atan2(aimY, -reach)
    direction = aim + _m.radians(rng.gauss(0.0, FG._lerp(FG.FG_DIRECTION_ERR, acc)))
    if wind is None:
        wind = (rng.gauss(0.0, FG.FG_WIND_SD), rng.gauss(0.0, FG.FG_WIND_SD))
    path = FG.flight(teeX, 0.0, speed, angle, direction, until=8.0, wind=wind)
    last = path[-1]
    ball = FG.KickedBall(frm='k', to='pr', at=(last[1], last[2]), seconds=last[0], z=0.0, origin=(teeX, 0.0),
                         z0=KICKOFF_TEE_Z, total=last[0], path=path)
    return ball, {'speed': round(speed, 2), 'angle': round(angle, 2), 'hang': round(last[0], 2),
                  'aimY': aimY, 'wind': (round(wind[0], 2), round(wind[1], 2))}


# ── who does what ────────────────────────────────────────────────────────────────────────────────────────────────────
class KickoffSet(FS.Objective):
    """The return team before the catch: drop back and set up in front of where it is coming down, facing the coverage."""
    def __init__(self, depth, width):
        self.depth = depth                    # yards in front of the catch he sets up
        self.width = width                    # his width at the kick

    def intent(self, a, field):
        return 'set up'

    def target(self, a, field, at):
        real = getattr(field, 'field', field)
        b = real.ball
        if b is None:
            return None
        cx, cy, _cz = b.posAt(PU.catchMoment(b))
        x = cx + self.depth
        if KO_SET_IN_FRONT:
            # ⚠️ NEVER UPFIELD OF THE COVERAGE (owner, 2026-12-02: *"on some kickoffs, the receiving team doesnt block anyone
            # and the entire kicking team swarms the ball carrier"*). On a pooch the ball hangs 5-6 s and comes down short,
            # so the coverage is 15 yards off at the catch (a deep kick: 31), and a spot 28 in front of the catch is where
            # the front already stood: the coverage ran past it, and at the catch every blocker's man was between him and
            # the ball (harness, 600 pooch kicks: blockers engaged p50 2, 3 or fewer on 79%). He keeps the coverage in
            # front of him: his spot gives ground ahead of its leading man, never closer to the catch than he can block.
            cov = [d.x for d in real.side(FS.DEFENSE) if d.slot != 'k' and d.downFor <= 0.0]
            if cov:
                x = max(cx + KO_SET_MIN_DEPTH, min(x, min(cov) - KO_SET_CUSHION))
        return (x, cy + self.width * KO_SET_SQUEEZE)

    # ⚠️ HE TURNS ROUND AT HIS SPOT AND FACES THE COVERAGE (owner, 2026-10-02: *"the entire receiving team rushes towards
    # the ball carrier instead of trying to block"*). Running back to set up, his hips and eyes went with his feet, so at
    # the catch the coverage was behind him: a blocker acts on what he sees, he could not see the man he was given, and
    # with nobody to block the return block sent him to escort the returner -- all ten of them. He runs back, then squares
    # up to the men coming down the field and keeps his eyes on them.
    def _set(self, a, field, at):
        t = self.target(a, field, at)
        return t is not None and _m.hypot(a.x - t[0], a.y - t[1]) <= KO_TURN_YARDS

    def facing(self, a, field, at):
        return (1.0, 0.0) if self._set(a, field, at) else None

    def look(self, a, field, at):
        return (1.0, 0.0)


class KickReturner(PU.Returner):
    """The kickoff returner: field whatever he can get to; whether he brings it out of his end zone is decided once he
    has it (`bringsItOut`). There is no fair catch."""
    def decide(self, a, field):
        b = field.ball
        tc = PU.catchMoment(b)
        left = tc - b.flown()
        cx, cy, _cz = b.posAt(tc)
        far = _m.hypot(cx - a.x, cy - a.y) - FS.standingCatchReach(a)
        self.call = 'let' if far > a.topSpeed * max(0.0, left) + PU.PR_REACH_SLACK else 'catch'


class SquibField(FS.Objective):
    """The return team on a squib: the men it is coming to go and get it (`SQUIB_FIELDERS`, the quickest there); the
    rest hold where they stand, squared up to the coverage, to block once somebody has it."""
    def __init__(self, x, y):
        self.home = (x, y)

    def _fielding(self, a, field):
        real = getattr(field, 'field', field)
        b = getattr(real, 'looseBall', None)
        if b is None:
            return False
        # the men behind the front line: a squib is kicked past the front, which turns to block for whoever fields it
        ours = sorted((o for o in real.side(FS.OFFENSE) if not o.slot.startswith('f')),
                      key=lambda o: _m.hypot(o.x - b.x, o.y - b.y) / max(1.0, o.topSpeed))
        return any(o.slot == a.slot for o in ours[:SQUIB_FIELDERS])

    def intent(self, a, field):
        return 'field it' if self._fielding(a, field) else 'set up'

    def target(self, a, field, at):
        if self._fielding(a, field):
            return FS.ChaseLooseBall().target(a, field, at)
        return self.home

    def facing(self, a, field, at):
        return None if self._fielding(a, field) else (1.0, 0.0)

    def look(self, a, field, at):
        return FS.ChaseLooseBall().look(a, field, at) if self._fielding(a, field) else (1.0, 0.0)


class SealBlock(PU.ViseBlock):
    """A kickoff return block: take your man's shoulder on the side the return is going, and drive him off it."""
    def __init__(self, man, laneY, gapY=0.0):
        super().__init__(man, gapY=gapY)
        self.laneY = laneY

    def intent(self, a, field):
        return 'seal' if a.engagedWith else 'to his man'

    def _toward(self, a, field):
        d = field.get(self.stalk) if self.stalk else None
        if d is None:
            return (1.0, 0.0)                       # upfield, where his man is coming from
        dx, dy = d.x - a.x, d.y - a.y
        n = _m.hypot(dx, dy)
        return (dx / n, dy / n) if n > 1e-6 else (1.0, 0.0)

    def facing(self, a, field, at):
        return self._toward(a, field)

    def look(self, a, field, at):
        return self._toward(a, field)

    def target(self, a, field, at):
        d = field.get(self.stalk) if self.stalk else None
        if d is None or getattr(d, 'downFor', 0.0) > 0.0 or d.engagedWith not in (None, a.slot):
            return super().target(a, field, at)
        side = 1.0 if self.laneY >= d.y else -1.0
        self.committed = self.stalk                  # the block forms on the man he names (`FS._engageLeadBlocks`)
        # ⚠️ IN FRONT OF HIM, HEAD ON THE LANE SIDE -- NOT BESIDE HIM (owner, 2026-10-02: *"the receiving team seems to have
        # trouble engaging in blocks and the kicking team just gets right through"*). Set at his lane-side shoulder, the
        # blocker stood beside a man running at the returner, who ran on past him: the blocks formed and came apart
        # inside a second (p50 0.94 s, 5.6 a return), not one of them lost to a move. He squares up on the man's line to
        # the ball (`FS.breakDownSpot`, the stalk block's set) and shades it a half-body toward the lane, so the man has
        # to go through him or round his outside.
        c = field.get(field.ballCarrier) if field.ballCarrier else None
        if c is None:
            return (d.x - FS.BODY_RADIUS, d.y + side * FS.BODY_RADIUS)
        x, y = FS.breakDownSpot(a, d, c.x, c.y, FS._blockLead(a, d, field))
        return (x, y + side * FS.BODY_RADIUS)


def returnCall(rng):
    """The return team's call, at the NFL's mix: (name, laneY) in the return team's frame."""
    roll, acc = rng.random(), 0.0
    for name, share, side in RETURN_CALLS:
        acc += share
        if roll < acc:
            return name, side * RETURN_LANE_WIDE
    return 'middle', 0.0


def assignReturnBlocks(field):
    """Each return blocker takes the cover man across from him, counted from the outside in; the kicker, trailing as the
    last man, is left to the returner.

    ⚠️ A KICKOFF RETURN IS BLOCKED MAN FOR MAN, AND THE PUNT'S RETURN BLOCK CANNOT SEE THAT FAR (2026-10-02). `ReturnBlock`
    takes whoever is coming at the returner from close by, which is a punt return: the coverage is on him as he catches
    it. On a kickoff the coverage is 30-40 yards away at the catch (NFL p50 34) and the blockers set up between, so not one
    cover man counted as a threat, the front stood in a line, and the coverage ran through it: every return stopped at 13-18
    yards. The punt's vise block (`punt.ViseBlock`) blocks a named man all the way down and anybody else after him."""
    # the front takes the men across from it, in order across the field; the up-backs, deep with the returner, take the
    # two widest -- the men who come down outside everybody and are last to arrive
    carrier = field.ballCarrier                      # on a squib, whoever fielded it: he carries, he does not block
    front = sorted((a for a in field.side(FS.OFFENSE) if a.slot.startswith('f') and a.slot != carrier), key=lambda a: a.y)
    backs = sorted((a for a in field.side(FS.OFFENSE) if a.slot.startswith('u') and a.slot != carrier), key=lambda a: a.y)
    cover = sorted((d for d in field.side(FS.DEFENSE) if d.slot != 'k'), key=lambda d: d.y)
    wide = [cover[0], cover[-1]] if len(cover) >= 2 else []
    inside = [d for d in cover if d not in wide]
    lane = getattr(field, 'returnLane', 0.0)
    for a, d in zip(front, inside):
        a.objective = SealBlock(d.slot, lane, gapY=a.y)
    for a, d in zip(backs, wide):
        a.objective = SealBlock(d.slot, lane, gapY=a.y)
    field.containSlots = tuple(d.slot for d in wide)


def bringsItOut(returner, depth) -> bool:
    """Caught `depth` yards deep in his end zone (0 or less: in the field of play): does he run it out."""
    if depth <= 0.0:
        return True
    bold = 0.5 * FS.flairOf(returner) + 0.5 * FS.recklessOf(returner)
    return depth <= KR_BRING_OUT[0] + (KR_BRING_OUT[1] - KR_BRING_OUT[0]) * bold


# ── the formation ────────────────────────────────────────────────────────────────────────────────────────────────────
NAMED = ('qb', 'rb', 'wr1', 'wr2', 'te')


def alignKickoff(field, kicking, receiving, teeX, onside=False, side=1.0):
    """Both units at the kick, in the return team's frame (the kick goes -x). Returns {fieldSlot: rosterSlot}.
    `side`: +1 or -1, the side an onside kick goes to."""
    roles = {}
    ka, ks = kicking.get('attrs', {}), kicking.get('speeds', {})
    ra, rs = receiving.get('attrs', {}), receiving.get('speeds', {})
    # the kicking team: the kicker at the tee, the fastest outside, the rest in from them
    fast = sorted(NAMED, key=lambda s: -float(ks.get(s, 80.0)))
    widths = ONSIDE_COVER_WIDTHS if onside else COVER_WIDTHS
    order = sorted(range(len(widths)), key=lambda i: -abs(widths[i]))       # outside lanes first
    nameless = list(kicking.get('nameless') or [])
    who = {}
    for n, i in enumerate(order):
        who[i] = fast[n] if n < len(fast) else None
    for i, w in enumerate(widths):
        slot = 'c%d' % (i + 1)
        r = who[i]
        a = ka.get(r, {}) if r else (nameless.pop(0) if nameless else {})
        man = field.addActor(slot, FS.DEFENSE, teeX - COVER_DEPTH, w * (side if onside else 1.0), a,
                             ks.get(r, a.get('speed', 80.0)) if r else a.get('speed', 80.0))
        man.body = PU_BODY.get(r, 'lb') if r else 'lb'
        roles[slot] = r
    k = field.addActor('k', FS.DEFENSE, teeX + 0.5, 0.0, ka.get('k', {}), ks.get('k', 80.0))
    kd = ka.get('k', {})
    k.legStrength = float(kd.get('legStrength', 77.0))
    k.accuracy = float(kd.get('accuracy', 82.0))
    k.skills = set(kicking.get('skills') or ())
    roles['k'] = 'k'
    # the return team: the returner is the most explosive of the receivers and the back (as on a punt); the hands team on
    # an onside kick is the surest hands
    rnameless = list(receiving.get('nameless') or [])
    if onside:
        spots = [('h%d' % (i + 1), d, w * side) for i, (d, w) in enumerate(HANDS_TEAM)]
        spots += [('h%d' % (len(HANDS_TEAM) + i + 1), d, w * side) for i, (d, w) in enumerate(HANDS_WIDE)]
        spots.append(('pr', HANDS_SAFETY[0], HANDS_SAFETY[1] * side))
        hands = sorted(NAMED + ('k',), key=lambda s: -float(ra.get(s, {}).get('hands', 80.0)))
        place = {'h%d' % (i + 3): s for i, s in enumerate(hands[:6])}
        place['pr'] = None
    else:
        ret = max(('wr1', 'wr2', 'rb'), key=lambda s: FS.burstRating(ra.get(s, {}).get('agility', 80.0),
                                                                      ra.get(s, {}).get('power', 80.0)))
        rest = sorted((s for s in NAMED + ('k',) if s != ret), key=lambda s: -float(rs.get(s, 80.0)))
        spots = [('f%d' % (i + 1), d, w) for i, (d, w) in enumerate(RETURN_FRONT)]
        spots += [('u%d' % (i + 1), d, w) for i, (d, w) in enumerate(RETURN_UPBACKS)]
        spots.append(('pr', RETURN_DEEP, 0.0))
        place = {'u1': rest[0], 'u2': rest[1], 'f3': rest[2], 'f6': rest[3], 'f7': rest[4], 'pr': ret}
    for slot, d, w in spots:
        r = place.get(slot)
        if onside and slot == 'pr':
            r = next((s for s in ('rb', 'wr1', 'wr2') if s not in place.values()), 'rb')
        a = ra.get(r, {}) if r else (rnameless.pop(0) if rnameless else {})
        man = field.addActor(slot, FS.OFFENSE, teeX - d, w, a, rs.get(r, a.get('speed', 80.0)) if r else a.get('speed', 80.0))
        man.body = PU_BODY.get(r, 'lb') if r else 'lb'
        roles[slot] = r
    for a in field.actors.values():
        a.fx, a.fy = (1.0, 0.0) if a.side == FS.OFFENSE else (-1.0, 0.0)
    field.returner = 'pr'
    field.roles = roles
    return roles


# what a named man weighs as on a kickoff unit: his own position (the nameless men are linebacker-sized cover men)
PU_BODY = {'qb': 'qb', 'rb': 'rb', 'wr1': 'wr', 'wr2': 'wr', 'te': 'te', 'k': ''}


# ── the play ─────────────────────────────────────────────────────────────────────────────────────────────────────────
# ⚠️ THE KICKER RUNS UP TO IT (owner, 2026-10-28: *"on kickoffs, the kicker should do a running kick"*). The play started at
# the kick with him standing at the tee, so the film showed a man kicking from a standstill. He now starts
# `RUNUP_BACK` behind the tee and `RUNUP_WIDE` to the side, the soccer-style angle, and runs through the ball: the kick is
# the moment he reaches it. The coverage line walks up its last half yard as he comes (NFL BDB 2022: 1.7 behind the tee a
# second before the kick, 1.2 at it -- the 2018 rules took away the running start, so it is a walk). The return team
# holds. None of it is game time: the clock starts when the receiving team touches the ball (`_result`).
KICKOFF_RUNUP = FS._os.environ.get('FLOOS_KICKOFF_RUNUP', '1') not in ('0', 'False')
RUNUP_BACK = 7.0                 # yards behind the tee he starts his run
RUNUP_WIDE = 2.5                 # ...and to the side
RUNUP_THROUGH = 2.0              # ...aimed this far past the tee: he runs through the ball, he does not stop on it
RUNUP_MAX_SECONDS = 2.5
COVER_WALK_UP = 0.5              # yards the coverage line walks up while he comes


class RunUp(FS.Objective):
    """The kicker's approach: run through the ball (`_runUp`)."""
    def __init__(self, through):
        self.through = through

    def intent(self, a, field):
        return 'run up'

    def arrive(self, a, field):
        return False

    def target(self, a, field, at):
        return self.through


class WalkUp(FS.Objective):
    """The coverage line: walk up to the line as the kicker comes, by the kick (`_runUp`)."""
    def __init__(self, spot, until):
        self.spot, self.until = spot, until

    def intent(self, a, field):
        return 'set'

    def arrive(self, a, field):
        return True

    def pace(self, a, field):
        real = getattr(field, 'field', field)
        return max(1e-3, self.until - real.clock)

    def target(self, a, field, at):
        return self.spot


def _runUp(field, k, tee):
    """Play the kicker's approach before the kick (`KICKOFF_RUNUP`); the kick is the moment he reaches the tee."""
    if not KICKOFF_RUNUP or k is None:
        return
    spot = (k.x, k.y)
    k.x, k.y = spot[0] + RUNUP_BACK, spot[1] - RUNUP_WIDE
    dx, dy = spot[0] - k.x, spot[1] - k.y
    n = _m.hypot(dx, dy)
    k.objective = RunUp((spot[0] + dx / n * RUNUP_THROUGH, spot[1] + dy / n * RUNUP_THROUGH))
    until = field.clock + FS.timeToCover(k, n)
    for a in field.side(FS.DEFENSE):
        if a is not k:
            line = (a.x, a.y)
            a.x += COVER_WALK_UP
            a.objective = WalkUp(line, until)
    for a in field.side(FS.OFFENSE):
        if a.objective is None:
            a.objective = PU.Hold('set')          # the return team holds where it is set until the kick
    t0 = field.clock
    while _m.hypot(k.x - spot[0], k.y - spot[1]) > 0.35 and field.clock - t0 < RUNUP_MAX_SECONDS:
        field.step(FS.STEP_SECONDS)
        if (k.x - spot[0]) * dx + (k.y - spot[1]) * dy > 0.0:
            break                                  # he has reached the ball
    field.moveLog.append(('k', None, 'run up'))


def _field(rng, hashY=0.0, fromYard=KICKOFF_FROM):
    tee = FS.GOAL_LINE + FS.OWN_GOAL - fromYard
    field = FS.FieldState(lineOfScrimmage=tee, rng=rng, hashY=-hashY)
    field.flipped = True
    field.kickPlay = True
    field.moveLog = []
    return field, tee


def _result(field, out, x, possession):
    """Where the next snap is: `x` in this (the return team's) frame, and who has it. `seconds` is the game clock the play
    used: it starts when the receiving team touches the ball (a touchback uses none), or at the kick on an onside kick."""
    started = getattr(field, 'clockFrom', None)
    out['seconds'] = round(max(0.0, field.clock - started), 1) if started is not None else 0.0
    out['possession'] = possession
    out['startYardLine'] = round(x if possession == 'receiving' else FS.GOAL_LINE + FS.OWN_GOAL - x, 1)
    out['spotReal'] = round(field.realX(x), 1)        # in the kicking team's frame, as a punt reports it
    return out


def resolveKickoff(kicking, receiving, rng, hashY=0.0, onside=False, recorder=None, observer=None, kind=None,
                   safety=False):
    """A kickoff from the kick to the whistle. `kicking`/`receiving` as `punt.alignPunt` takes them. `kind`: 'deep' (the
    default), 'pooch', 'squib' or 'onside' (`kickoffChoice`); `safety`: the free kick after a safety, from the kicking
    team's 20, punted from the hand or kicked off the tee. Returns {'outcome', 'possession' ('receiving' | 'kicking'),
    'startYardLine' (from the possessing team's own goal), 'touchdown', 'returnYards', ...}."""
    kind = kind or ('onside' if onside else 'deep')
    if kind == 'onside':
        return resolveOnside(kicking, receiving, rng, hashY=hashY, recorder=recorder)
    if kind == 'surprise':
        return resolveOnside(kicking, receiving, rng, hashY=hashY, recorder=recorder, surprise=True)
    import initiative as I
    field, tee = _field(rng, hashY, SAFETY_KICK_FROM if safety else KICKOFF_FROM)
    roles = alignKickoff(field, kicking, receiving, tee)
    call, lane = returnCall(rng)
    field.returnLane = lane
    out = {'outcome': None, 'kind': 'kickoff', 'style': kind, 'safety': safety, 'roles': roles,
           'returner': roles.get('pr'), 'returnCall': call}
    k, pr = field.get('k'), field.get('pr')
    fromHand = safety and rng.random() < SAFETY_PUNT_SHARE
    if not fromHand:
        _runUp(field, k, tee)
    if kind == 'squib':
        return _squib(field, rng, k, tee, out, recorder)
    if fromHand:
        # from the hand, as a punt: no tee, no snap (`punt.kickPunt`, his longest punt)
        ball, kick = PU.kickPunt(field, k, 'distance', None, 0.0, rng)
        kick = {'speed': round(kick['speed'], 2), 'angle': round(kick['angle'], 2), 'hang': round(kick['hang'], 2),
                'shank': kick['shank']}
        out['style'] = 'punt'
    elif kind == 'pooch':
        ball, kick = kickDeep(field, k, tee, rng, wind=kicking.get('wind'), angle=POOCH_ANGLE, carry=POOCH_AIM)
    else:
        ball, kick = kickDeep(field, k, tee, rng, wind=kicking.get('wind'))
    out.update(kick)
    out['landingReal'] = round(field.realX(ball.at[0]), 1)
    field.moveLog.append(('k', None, 'kickoff'))
    field.giveBall(None)
    field.ball = ball
    # the jobs once it is away
    for slot, a in field.actors.items():
        if a.side == FS.DEFENSE:
            a.objective = PU.PuntSafety() if slot == 'k' else PU.CoverKick(a.y)
        elif slot == 'pr':
            a.objective = KickReturner()
        elif slot.startswith('u'):
            a.objective = KickoffSet(abs(a.x - pr.x), a.y)
        else:
            a.objective = KickoffSet(KO_SET_DEPTH, a.y)
    tc = PU.catchMoment(ball)
    caught = None
    catchX = None
    while field.ball is not None:
        toCatch = tc - field.ball.flown()
        step = FS.STEP_SECONDS if toCatch <= 1e-9 else min(FS.STEP_SECONDS, toCatch)
        step = min(step, max(1e-6, field.ball.seconds))
        field.step(step)
        call = getattr(pr.objective, 'call', None)
        if abs(tc - field.ball.flown()) <= 1e-6 and call == 'catch':
            bx, by, _bz = field.ball.posAt(tc)
            if FS.inBounds((bx, by), field) and _m.hypot(pr.x - bx, pr.y - by) <= FS.standingCatchReach(pr) + PU.PR_REACH_SLACK:
                out['coverAtCatch'] = round(min((_m.hypot(d.x - bx, d.y - by) for d in field.side(FS.DEFENSE)
                                                 if d.downFor <= 0.0), default=99.0), 1)
                kind_ = 'punt' if out.get('style') == 'punt' else 'kickoff'   # a free kick punted from the hand flies as a punt
                caught = 'muff' if PU._muffs(pr, field.ball, field, rng, kind=kind_) else 'catch'
                pr.x, pr.y = bx, by
                catchX = bx
                field.clockFrom = field.clock
                break
        if field.ball.seconds <= 1e-9:
            break
    b = field.ball
    if caught == 'catch':
        field.ball = None
        depth = FS.OWN_GOAL - pr.x
        out['caughtAt'] = round(pr.x, 1)
        if not bringsItOut(pr, depth):
            field.moveLog.append(('pr', None, 'kneels: touchback'))
            out.update(outcome='touchback', returnYards=0.0, touchdown=False)
            return _result(field, out, FS.OWN_GOAL + KICKOFF_TOUCHBACK, 'receiving')
        field.moveLog.append(('pr', None, 'fields it'))
        # he runs his lane to his wall, then reads it (`CarryTheBall._lane`: at his lane until he is through the line)
        field.los = pr.x + KO_SET_DEPTH - FS.RUN_THROUGH_YARDS
        field.giveBall('pr')
        field.assignCarryObjectives('pr', returning=True)
        pr.objective.laneY = lane
        assignReturnBlocks(field)
        carried = I.carryUntilDown(field, 'pr', rng, maxSeconds=RETURN_SECONDS, recorder=recorder,
                                   startX=pr.x, startEvent='catch')
        x = FS.GOAL_LINE + FS.OWN_GOAL - float(carried['spotReal']) if carried.get('spotReal') is not None else pr.x
        lost = bool(carried.get('possessionLost'))
        out.update(outcome='return, fumbled' if carried.get('fumble') else 'return',
                   returnYards=round(x - catchX if not lost else float(carried.get('yards') or 0.0), 1),
                   tackledBy=carried.get('tackledBy'), touchdown=bool(carried.get('touchdown')),
                   fumble=carried.get('fumble'), possessionLost=lost)
        if not lost and x <= FS.OWN_GOAL:
            # down in his own end zone after taking it out: the kick put it there, so it is a touchback, not a safety
            out['outcome'] = 'return, touchback'
            return _result(field, out, FS.OWN_GOAL + KICKOFF_TOUCHBACK, 'receiving')
        return _result(field, out, x, 'kicking' if lost else 'receiving')
    if caught == 'muff':
        bv = b.velAt(tc)
        field.ball = None
        field.giveBall('pr')
        rnd = FS.sideRandom(field, 'muff', round(field.clock, 4)) or rng
        turn = _m.radians((rnd.random() * 2.0 - 1.0) * PU.MUFF_SCATTER)
        rx, ry = -bv[0] * PU.MUFF_REBOUND, -bv[1] * PU.MUFF_REBOUND
        c, sn = _m.cos(turn), _m.sin(turn)
        pr.heldV = (rx * c - ry * sn, rx * sn + ry * c)
        FS._fumble(field, pr, [])
        field.moveLog.append(('pr', None, 'muff'))
        carried = I._afterFumble(field, rng, field.los, None, [], None, recorder, None, RETURN_SECONDS, True)
        lost = bool(carried.get('possessionLost'))
        x = FS.GOAL_LINE + FS.OWN_GOAL - float(carried['spotReal']) if carried.get('spotReal') is not None else pr.x
        out.update(outcome='muffed, lost' if lost else 'muffed, recovered', possessionLost=lost,
                   touchdown=bool(carried.get('touchdown')),
                   recoveredBy=(carried.get('fumble') or {}).get('recoveredBy'))
        if not lost and x <= FS.OWN_GOAL:
            return _result(field, out, FS.OWN_GOAL + KICKOFF_TOUCHBACK, 'receiving')
        return _result(field, out, x, 'kicking' if lost else 'receiving')
    # nobody caught it
    field.ball = None
    if b.at[0] <= FS.OWN_GOAL:
        field.moveLog.append(('pr', None, 'touchback'))
        out.update(outcome='touchback', returnYards=0.0, touchdown=False)
        return _result(field, out, FS.OWN_GOAL + KICKOFF_TOUCHBACK, 'receiving')
    if not FS.inBounds(b.at, field):
        field.moveLog.append(('k', None, 'kickoff out of bounds'))
        out.update(outcome='out of bounds', returnYards=0.0, touchdown=False)
        return _result(field, out, FS.OWN_GOAL + KICKOFF_OOB_SPOT, 'receiving')
    return _liveBall(field, rng, b, out, recorder)


def mayRecover(field, a, tee, state):
    """May this man take hold of a free kick: a receiver always (and once one has, anybody); the kicking team once it
    has gone `ONSIDE_YARDS` from the tee. Short of that, True / False / 'early' -- he grabbed it anyway, and it is dead."""
    if a.side == FS.OFFENSE:
        state['touched'] = True
        state.setdefault('touchedBy', a.slot)
        return True
    if state['touched'] or tee - field.looseBall.x >= ONSIDE_YARDS:
        return True
    # short of ten and nobody has touched it: he decides once whether he can wait
    held = state.setdefault('waited', set())
    if a.slot in held:
        return False
    disc = max(0.0, min(1.0, (float(getattr(a, 'discipline', 80.0)) - 60.0) / 40.0))
    rnd = field.rng if field.rng is not None else __import__('random')
    if rnd.random() < ONSIDE_EARLY_GRAB * (1.0 - disc):
        return 'early'
    held.add(a.slot)
    return False


class LateRead(FS.Objective):
    """A return man set for a deep kick when it is kicked onside: he keeps going back to set up until he has read it
    (his instinct, `SURPRISE_READ_SECONDS`), then goes for the ball."""
    def __init__(self, until):
        self.until = until
        self.chase = FS.ChaseLooseBall()

    def intent(self, a, field):
        return 'setting up' if getattr(field, 'clock', 0.0) < self.until else self.chase.intent(a, field)

    def target(self, a, field, at):
        real = getattr(field, 'field', field)
        if real.clock < self.until:
            return (a.x - 3.0, a.y)                   # back toward his own goal (-x), where the return sets up
        return self.chase.target(a, field, at)


def _liveBall(field, rng, b, out, recorder, onside=False, tee=None, squib=False, surprise=False):
    """A kickoff on the ground that nobody has: live for both teams. The kicking team may recover it (but not advance it)
    once it has gone `ONSIDE_YARDS`, or once a receiver has touched it."""
    import initiative as I
    bv = b.velAt(b.total) if hasattr(b, 'velAt') else (b.vx, b.vy, b.vz)
    if isinstance(b, FS.LooseBall):
        field.looseBall = b
    else:
        field.looseBall = FS.LooseBall(b.at[0], b.at[1], 0.01, bv[0], bv[1], bv[2])
    tee = tee if tee is not None else field.los
    state = {'touched': False}
    field.mayRecover = lambda a: mayRecover(field, a, tee, state)
    if onside or squib:
        field.clockFrom = field.clock                 # kicked along the ground: live from the foot
    elif getattr(field, 'clockFrom', None) is None and b.at[0] > FS.OWN_GOAL:
        field.clockFrom = field.clock                 # it came down in the field of play: live, and the clock with it
    for a in field.actors.values():
        if squib and a.side == FS.OFFENSE:
            a.objective = SquibField(a.x - (SQUIB_DROP if a.slot.startswith('f') else 0.0), a.y)
        elif surprise and a.side == FS.OFFENSE:
            # ⚠️ A SURPRISE IS A READ (owner, 2026-10-15: *"yes keep going"*, the kicking plays): the return team was
            # turning to set up, and each man has to see it before he comes back for it
            inst = _share(getattr(a, 'instinct', 80.0))
            a.objective = LateRead(field.clock + SURPRISE_READ_SECONDS[0]
                                   + (SURPRISE_READ_SECONDS[1] - SURPRISE_READ_SECONDS[0]) * (1.0 - inst))
        else:
            a.objective = FS.ChaseLooseBall()
        a.assignment = None
        a.engagedWith, a.engagedSeconds = None, 0.0
    t0, end = field.clock, None
    while end is None and field.clock - t0 < UNTOUCHED_SECONDS:
        field.step()
        end = FS.looseBallStep(field, FS.STEP_SECONDS)
        if end is None and field.looseBall.x <= FS.OWN_GOAL and not state['touched']:
            end = ('touchback', None)
    lb = field.looseBall
    field.looseBall = None
    field.mayRecover = None
    kind_, who = end or ('dead', None)
    a = field.get(who) if who else None
    field.moveLog.append((who or 'k', None, 'kickoff ' + kind_))
    out.update(returnYards=0.0, touchdown=False, recoveredBy=who, receiverTouchedFirst=state.get('touchedBy'))
    if kind_ == 'touchback':
        out['outcome'] = 'touchback'
        return _result(field, out, FS.OWN_GOAL + KICKOFF_TOUCHBACK, 'receiving')
    if kind_ == 'early':
        out['outcome'] = 'onside, touched short of ten' if onside else 'touched short of ten'
        return _result(field, out, lb.x, 'receiving')
    if kind_ == 'out':
        # untouched out of bounds: the receiving 40 (or where it went out, if that is better for them); touched, the spot
        x = FS.clampToField(lb.pos, field=field)[0]
        if not state['touched']:
            x = max(x, FS.OWN_GOAL + KICKOFF_OOB_SPOT)
        out['outcome'] = 'onside, out of bounds' if onside else 'out of bounds'
        return _result(field, out, x, 'receiving')
    if a is not None and a.side == FS.DEFENSE:
        out['outcome'] = 'onside, recovered by the kicking team' if onside else 'kicking team recovery'
        return _result(field, out, lb.x, 'kicking')
    if a is not None and kind_ == 'scoop':
        field.los = a.x - FS.RUN_THROUGH_YARDS
        field.giveBall(a.slot)
        field.assignCarryObjectives(a.slot, returning=True)
        if not onside:
            # a kick fielded on the ground is returned as any kickoff is: his lane, and a man for every blocker
            a.objective.laneY = getattr(field, 'returnLane', 0.0)
            assignReturnBlocks(field)
        carried = I.carryUntilDown(field, a.slot, rng, maxSeconds=RETURN_SECONDS, recorder=recorder,
                                   startX=a.x, startEvent='recovery')
        x = FS.GOAL_LINE + FS.OWN_GOAL - float(carried['spotReal']) if carried.get('spotReal') is not None else a.x
        out.update(outcome='onside, receiving team' if onside else 'return', returnYards=round(x - lb.x, 1),
                   touchdown=bool(carried.get('touchdown')), tackledBy=carried.get('tackledBy'))
        if x <= FS.OWN_GOAL:
            return _result(field, out, FS.OWN_GOAL + KICKOFF_TOUCHBACK, 'receiving')
        return _result(field, out, x, 'kicking' if carried.get('possessionLost') else 'receiving')
    out['outcome'] = 'onside, receiving team' if onside else 'downed'
    return _result(field, out, lb.x, 'receiving')


def resolveOnside(kicking, receiving, rng, hashY=0.0, recorder=None, surprise=False):
    """An onside kick: a bouncing ball toward one side, both units going for it. `surprise`: from the ordinary kickoff
    formation, against a return team set for a deep kick (`LateRead`)."""
    field, tee = _field(rng, hashY)
    side = 1.0 if rng.random() < 0.5 else -1.0
    roles = alignKickoff(field, kicking, receiving, tee, onside=not surprise, side=side)
    out = {'outcome': None, 'kind': 'surprise onside' if surprise else 'onside', 'roles': roles, 'side': side}
    k = field.get('k')
    _runUp(field, k, tee)
    acc = _share(getattr(k, 'accuracy', 80.0))
    err = 1.0 + rng.gauss(0.0, ONSIDE_PACE_ERR[0] + (ONSIDE_PACE_ERR[1] - ONSIDE_PACE_ERR[0]) * acc)
    r, style = rng.random() * sum(w for _k, w in ONSIDE_KICKS), ONSIDE_KICKS[-1][0]
    for k_, w in ONSIDE_KICKS:
        if r < w:
            style = k_
            break
        r -= w
    if style == 'bouncer':
        hd = _m.radians(max(0.0, min(45.0, rng.gauss(ONSIDE_HOP_HEADING[0], ONSIDE_HOP_HEADING[1]))))
        apex = max(0.4, min(1.5, rng.gauss(ONSIDE_BOUNCER_APEX[0], ONSIDE_BOUNCER_APEX[1])))
        sp = max(4.0, ONSIDE_BOUNCER_SPEED * err)
        ball = HopBall(tee, 0.0, 0.0, -sp * _m.cos(hd), side * sp * _m.sin(hd),
                       _m.sqrt(2.0 * FS.GRAVITY_YPSS * apex))
        out.update(apex=round(apex, 2))
    elif style == 'pop':
        hd = _m.radians(max(0.0, min(45.0, rng.gauss(ONSIDE_HOP_HEADING[0], ONSIDE_HOP_HEADING[1]))))
        land = (tee - ONSIDE_HOP_CARRY * _m.cos(hd), side * ONSIDE_HOP_CARRY * _m.sin(hd))
        hang = min(a.reaction + FS.timeToCover(a, _m.hypot(a.x - land[0], a.y - land[1]))
                   for a in field.side(FS.DEFENSE))
        hang *= 1.0 + rng.gauss(0.0, ONSIDE_PACE_ERR[0] + (ONSIDE_PACE_ERR[1] - ONSIDE_PACE_ERR[0]) * acc)
        apex = max(ONSIDE_HOP_APEX[0], min(ONSIDE_HOP_APEX[1], FS.GRAVITY_YPSS * hang * hang / 8.0))
        vz = _m.sqrt(2.0 * FS.GRAVITY_YPSS * apex)
        sp = max(3.0, ONSIDE_HOP_CARRY * err / (2.0 * vz / FS.GRAVITY_YPSS))
        ball = HopBall(tee, 0.0, 0.0, -sp * _m.cos(hd), side * sp * _m.sin(hd), vz)
        out.update(apex=round(apex, 2))
    else:
        hd = _m.radians(max(0.0, min(80.0, rng.gauss(ONSIDE_HEADING[0], ONSIDE_HEADING[1]))))
        meant = _m.sqrt(2.0 * FS.BALL_SKID_DECEL * ONSIDE_AIM_YARDS / max(0.2, _m.cos(hd)))
        sp = max(4.0, meant * err)
        ball = FS.LooseBall(tee, 0.0, 0.0, -sp * _m.cos(hd), side * sp * _m.sin(hd), 0.0)
    out.update(speed=round(sp, 2), heading=round(_m.degrees(hd), 1), style=style)
    field.moveLog.append(('k', None, 'surprise onside kick' if surprise else 'onside kick'))
    field.giveBall(None)
    return _liveBall(field, rng, ball, out, recorder, onside=True, tee=tee, surprise=surprise)


class SquibBall(HopBall):
    """A squib: struck through its middle on a line, so it skips and skids more nearly true than an onside kick tumbling
    end over end -- the same bounces, held closer to its line (`SQUIB_TURN`). At the onside kick's turns, a squib's 45
    yards of bouncing walked a fifth of them out of bounds; the NFL's 134 squibs had none go out untouched."""
    turn, tumbleTurn = SQUIB_TURN, SQUIB_TUMBLE_TURN


def _squib(field, rng, k, tee, out, recorder):
    """A squib: driven low off the tee so it skips and bounces into the return team (`HopBall`), live for both teams
    once it has gone ten yards (`mayRecover`)."""
    acc = _share(getattr(k, 'accuracy', 80.0))
    sp = SQUIB_SPEED * (1.0 + rng.gauss(0.0, ONSIDE_PACE_ERR[0] + (ONSIDE_PACE_ERR[1] - ONSIDE_PACE_ERR[0]) * acc))
    ang = _m.radians(max(2.0, SQUIB_ANGLE + rng.gauss(0.0, FG._lerp(FG.FG_ANGLE_ERR, acc))))
    # ⚠️ THROUGH A GAP IN THE FRONT LINE: kicked straight down the middle, the middle front man had it in his hands
    # 0.7 s after the kick, 15 yards out, half the time -- before he had turned to drop. He aims between two of them.
    line = [a for a in field.side(FS.OFFENSE) if a.slot.startswith('f') and tee - a.x < 16.0]
    front = sorted(a.y for a in line)
    # the two gaps either side of the middle man: the outer two point it at the sideline, and a third of squibs aimed
    # there bounced out of bounds
    gaps = sorted(((front[i] + front[i + 1]) / 2.0 for i in range(len(front) - 1)), key=abs)[:2] or [0.0]
    gap = gaps[int(rng.random() * len(gaps))]
    depth = tee - max((a.x for a in line), default=tee - 14.5)
    dirn = _m.atan2(gap, depth) + _m.radians(rng.gauss(0.0, FG._lerp(FG.FG_DIRECTION_ERR, acc)))
    out['aimY'] = round(gap, 1)
    h = sp * _m.cos(ang)
    ball = SquibBall(tee, 0.0, KICKOFF_TEE_Z, -h * _m.cos(dirn), h * _m.sin(dirn), sp * _m.sin(ang))
    out.update(speed=round(sp, 2), angle=round(_m.degrees(ang), 1))
    field.moveLog.append(('k', None, 'kickoff'))
    field.giveBall(None)
    return _liveBall(field, rng, ball, out, recorder, tee=tee, squib=True)


# ── harness ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def harnessKickoff(rng):
    """One kickoff's inputs from the real rosters: (kicking, receiving)."""
    import realroster_check as RC
    return PU.harnessTeam(rng, RC.P), PU.harnessTeam(rng, RC.P)
