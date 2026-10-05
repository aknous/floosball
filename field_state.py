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

import math as _m
import os as _os
import types as _types

# ⚠️ HOW WIDE THE LINE STANDS, AS ONE NUMBER (2026-09-29, Big Data Bowl 2023 at the snap, from the
# ball: guards 1.55, tackles 3.1, tight ends 4.8; ours 2.2, 4.5 and 6.0 -- about 40% wider, which
# leaves a yard of daylight between two linemen's bodies where a real line has half that). Every
# lateral position tied to the line scales by it: the offense's line and tight ends, the gaps the
# run game aims at (the midpoints between linemen, so they move with them by construction), the
# front's gaps, and the second-level men over the tight ends. The defensive line is already derived
# from the offense's alignment. 1.0 is the spacing the engine was built and tuned on; the NFL's is
# 3.1 / 4.5. Read from the environment because these are module-level constants and an A/B needs
# two processes.
# ⚠️ THE NFL'S SPACING IS THE DEFAULT NOW (owner, 2026-09-30: *"yes turn on the NFL line split"*), with the
# line staggered off the ball (`OL_OFF_THE_BALL`) and the tackle's vertical set against the edge: at 1.0 the
# pocket was 1.4 yards too wide and every edge rusher started that much further from the passer. 600
# dropbacks, 1.0 / 0.69: edge share of pressure 26 / 48% (NFL 62), pressure 30 / 31%, sacks 9 / 11%; runs
# 6.36 / 5.98 ypc, stuffs 18.8 / 15.6% -- ⚠️ on 500 carries, where ypc carries +/-0.5 of noise from the tail
# alone, so read the stuffs, not the ypc. `FLOOS_LINE_SPLIT=1.0` restores the old spacing.
LINE_SPLIT = float(_os.environ.get('FLOOS_LINE_SPLIT', '0.69'))
from zlib import crc32 as _crc32

import field as _field
import routes as _routes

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
# ⚠️ RE-ANCHORED AGAINST REAL TRACKING DATA (2026-09-04). These were 4.0 and 7.5, putting a
# league-typical player at 5.93 yd/s^2 -- APPLIED CONSTANTLY, at every moment of every play.
# Measured over `ngs_highlights`, the biggest speed gain a real player achieves in any
# one-second window of a whole play is: RB p50 4.19 / p90 5.47 / max 6.93, WR p50 5.05 / p90
# 5.80. So the engine's typical player was accelerating harder than a real back's BEST BURST OF
# THE DAY, permanently, and the engine's FLOOR (4.0) was a real back's MEDIAN PEAK.
#
# ⚠️ A CONSTANT RATE MUST SIT BELOW A MEASURED PEAK, and that is the whole correction. The
# numbers below put a typical player at 3.90 yd/s^2, which reaches his top speed from rest in
# about 2.2s -- real football, against the 1.37s the old values gave.
#
# ⚠️ THIS IS THE MEASURED CAUSE OF THE BACK BEING AT 88% OF TOP SPEED THE MOMENT HE HITS THE
# HOLE. Real tracking has him at 63% at the mesh and 70% crossing the line, and he does not
# reach 89% until twenty yards downfield -- so the engine was running the LINE PHASE at
# OPEN-FIELD speed, which is why the front resolved in a single instant and why nothing tuned
# around the line contest could make it matter.
BURST_FLOOR_YPSS = 2.65      # yards/sec^2 at attribute 60
BURST_CEIL_YPSS = 4.95       # ...and at 100
# The league's neutral attribute. Everything here is read against it, not against a scale of
# its own -- a second neutral point is how two definitions of "average" start to drift.
NEUTRAL_RATING = 80.0
# How much of a contact's push a man can hold ACROSS it rather than through it -- the grip in
# his hands, as a share of what he is braced for. See `resolveContact`.
CONTACT_FRICTION = 0.40
BURST_AGILITY_WEIGHT = 0.55
BURST_POWER_WEIGHT = 0.45


def burstRating(agility: float, power: float) -> float:
    return BURST_AGILITY_WEIGHT * float(agility) + BURST_POWER_WEIGHT * float(power)


# ⚠️ MOMENTUM HAS A DIRECTION, AND FOR MOST OF THIS BUILD IT DID NOT. `currentSpeed` was a
# scalar and every step went straight at the target (`self.x += dx / d * move`), so a player
# could REVERSE AT A STROKE: the facing model charged him speed for having his hips wrong, and
# then he glided backwards at 45% of top gear without ever passing through zero.
#
# ⚠️ IT MADE A BALL BEHIND A RECEIVER THE EASIEST BALL IN FOOTBALL. Measured on a receiver at
# full stride with a one-second flight: a throw SIX YARDS BEHIND him arrived 0.12 yards away,
# while one on the path he was already running arrived 2.25 away -- so the harder the throw was
# to make, the easier it was to catch, and `accuracy` was rewarded for missing backwards.
#
# ⚠️ AND STOPPING IS NOT ACCELERATING IN REVERSE. Real athletes brake harder than they launch
# (~6 yd/s^2 against ~4), which is why the rate is asymmetric rather than one number. Without
# the split a reversal costs twice what it should and every cut in the sim goes soft.
MOMENTUM_ENABLED = True
MOMENTUM_DECEL_MULT = 1.60       # braking, as a multiple of his acceleration (GRIP_ENABLED off only)

# ⚠️ A RUNNER PLANTS A FOOT; A BALL ROLLS (owner, 2026-09-24: *"once they get some speed, they have
# to take a long turn to actually change direction"*, *"they seem to act more like rolling balls
# than bipedal movement"*). Every change of velocity was capped at his LAUNCH rate -- 3.9 yd/s^2
# for an average man -- so a 90-degree cut at 8.4 yd/s took 1.56s and swung him 4.1 yards past
# the turn, and the 5-10-5 shuttle took 6.56s against the combine's ~4.3.
# ⚠️ SPEEDING UP AND REDIRECTING ARE DIFFERENT LIMITS. Gaining speed is limited by power output,
# and that rate is anchored to in-game tracking and is NOT touched here. Braking and turning are
# limited by what a planted cleat can hold -- traction and technique -- which is far higher and is
# exactly what agility is. Measured horizontal deceleration in elite team-sport athletes runs
# roughly 6-9 m/s^2; in yards, 6.5 to 9.5, placed on agility. One grip budget covers all three
# (the friction circle): he cannot brake and cut at full force at once, and his launch is inside it.
GRIP_ENABLED = True
GRIP_FLOOR_YPSS = 6.5            # yards/sec^2 of braking-and-turning at agility 60
GRIP_CEIL_YPSS = 9.5             # ...and at 100


def gripOf(agility: float) -> float:
    """Yards per second squared his planted foot can redirect him by: braking and cutting."""
    t = max(0.0, min(1.0, (float(agility) - 60.0) / 40.0))
    return GRIP_FLOOR_YPSS + (GRIP_CEIL_YPSS - GRIP_FLOOR_YPSS) * t


# ⚠️ A RUNNER LAUNCHES HARD AND FADES; A CONSTANT RATE CANNOT (owner, 2026-09-24: *"look at the
# launch rate from a standstill too"*). Sprint acceleration falls as speed rises -- the standard
# model is `a = a0 * (1 - v / top)` -- so the rate above had to sit below the measured peak
# EVERYWHERE, which put an average man's best one-second gain at 3.9 yd/s: under even a real
# back's MEDIAN best (4.19). He started too slowly and then kept accelerating too hard near top
# speed, and the 5-10-5 took 6.3s.
# ⚠️ SAME ANCHOR, RIGHT SHAPE. From rest at the league's neutral top speed (8.4 yd/s), the best
# one-second gain `top * (1 - exp(-a0 / top))` lands on the tracking distribution the constant was
# fitted to: ~4.6 yd/s (pooled back/receiver median) at burst 80 and ~5.6 (p90) at burst 100,
# which is a0 = 6.95 and 9.2; the floor extends the same line to burst 60. Grip still caps it.
# ⚠️ `accelerationOf` STAYS for what it was also doing -- a man's leg DRIVE into a contact (the
# block, the tackle) -- where no speed is being gained and the fade does not apply.
LAUNCH_ENABLED = True
# ⚠️ RAISED TO THE BACK'S SPEED PROFILE (owner, 2026-09-24: *"raise it to match the back's speed
# profile"*). The one-second-gain anchor above is murky about how a play starts -- a player's best
# second in a game rarely begins from a set stance at full effort -- while real tracking of the
# back's launch from his stance is direct: 63% of top speed at the mesh. For the league's median
# back (burst 80.4, top 8.56 yd/s) starting 2.5 yards short of an I-formation mesh, the fading
# model reaches that at a0 = 10.67, 1.525x the line above, so the whole line scales by that
# (floor 4.7 -> 7.2, ceiling 9.2 -> 14.0). The combine agrees in direction: its 10-yard splits
# need a launch this hard or harder.
LAUNCH_FLOOR_YPSS = 7.2          # launch from a standstill at burst 60
LAUNCH_CEIL_YPSS = 14.0          # ...and at 100


def launchOf(agility: float, power: float) -> float:
    """Yards per second squared off a standstill (a0); it fades to nothing at top speed."""
    t = max(0.0, min(1.0, (burstRating(agility, power) - 60.0) / 40.0))
    return LAUNCH_FLOOR_YPSS + (LAUNCH_CEIL_YPSS - LAUNCH_FLOOR_YPSS) * t


def launchAdvance(v0: float, a0: float, top: float, seconds: float):
    """Distance covered and speed reached over `seconds` under `a = a0 * (1 - v / top)`."""
    top = max(0.1, top)
    v0 = max(0.0, min(top, v0))
    if seconds <= 0.0:
        return 0.0, v0
    k = max(1e-9, a0) / top
    e = _m.exp(-k * seconds)
    return top * seconds - (top - v0) * (1.0 - e) / k, top - (top - v0) * e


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
# ⚠️ A PLAYER HAS HIPS, AND WITHOUT THEM REVERSING IS FREE. Until this an Actor carried a
# velocity and no orientation, so "running backwards" did not exist as a concept: a corner in
# off coverage glided in reverse at full sprint speed, a defender who guessed wrong paid only an
# instantaneous multiplier and was whole again the next step, and AGILITY could not decide a
# route break because there was no hip flip to be slow at. Measured on a comeback, corner
# agility 95 / 80 / 65 all gave up an identical 3.87 yards.
#
# ⚠️ IT REPLACES THE INSTANTANEOUS TURN PENALTY RATHER THAN STACKING ON IT. `speedKeptThroughTurn`
# and `secondsLostToTurn` were modelling the same physics with a one-off charge; keeping both
# charges the same reversal twice. Facing is the honest version -- the cost is not a moment, it
# is every step you spend pointed the wrong way, and it ends when your hips catch up.
FACING_BACKWARD = 0.45           # share of top speed running at his own goal line
FACING_LATERAL = 0.60            # ...and shuffling square
FACING_EXP = 1.9                 # shapes the curve between them (derived, see facingFactor)
FACING_TURN_DEG = 360.0          # degrees a second he can rotate his hips, at agility 80
FACING_TURN_SWING = 6.0          # ...per point of agility either side of it


def facingFactor(cosAngle: float) -> float:
    """How much of his top speed he gets, pointed this far off where he wants to go."""
    t = max(0.0, min(1.0, (cosAngle + 1.0) * 0.5))
    return FACING_BACKWARD + (1.0 - FACING_BACKWARD) * (t ** FACING_EXP)


def turnRateOf(agility: float) -> float:
    """Radians per second his hips come round."""
    deg = FACING_TURN_DEG + (float(agility) - 80.0) * FACING_TURN_SWING
    return max(60.0, deg) * _m.pi / 180.0

# ── mass, and the one force accumulator ──────────────────────────────────────
# ⚠️ NO `Actor` HAS EVER HAD MASS, and `power` stood in for it in exactly ONE line -- `dragOn`'s
# `cost *= 0.6 + 0.4 * (other.power / 80.0)`, commented "MASS IS POWER". Surveyed, there are SIX
# contact models on this field and not one of them is a force: `dragOn` returns a share of TIME,
# `_resolveEngagements` a rating-point dice roll, `_pocketDrift` yards of give, `_driveTheBlocks`
# a direct position write, `_resolveJams` another share, `contestCarrier` a probability. They
# cannot compose, so a man being blocked AND jammed AND in traffic takes three unrelated
# penalties in three unrelated ways. Forces ADD, which is the whole reason to have one.
#
# ⚠️ MASS IS A PROPERTY OF A BODY, WHICH IS THE ONE KIND OF CONSTANT §14.3 ALLOWS TO SURVIVE.
# These are not fitted and they are not outcome rates -- they are what the positions weigh, in
# pounds. Only RATIOS reach the physics (`a = F / m`), so the unit is a scale on force and
# nothing else; pounds because they are legible next to a real roster.
#
# ⚠️ AND THE POWER TERM IS `dragOn`'S OWN EXPRESSION, KEPT VERBATIM ON PURPOSE. It is the same
# quantity by two names today; when traffic becomes a force (stage 5) that line is redundant and
# should be DELETED rather than left standing as a second, informal mass that can disagree.
MASS_BY_SLOT = {
    'ol': 315.0,    # the five nameless linemen
    'dl': 295.0,
    'te': 250.0,
    'hb': 245.0,    # the nameless blocking back -- a fullback or H-back, never a ball handler
    'de': 250.0,    # off the ball over the tight end -- an edge body, not an interior one
    'lb': 240.0,
    'qb': 225.0,
    'rb': 215.0,
    's':  205.0,
    'wr': 200.0,
    'cb': 195.0,
}
MASS_UNKNOWN_SLOT = 225.0        # a league-average body, for a slot the table does not name
MASS_POWER_FLOOR = 0.6           # how much of a body is the POSITION rather than the man,
MASS_POWER_SHARE = 0.4           # and how much is his own power -- `dragOn`'s split


def massOf(slot: str, power: float = 80.0) -> float:
    """What this body weighs, in pounds: the position he plays, and how strong he is.

    ⚠️ THE SLOT NUMBER IS NOT PART OF THE POSITION. `ol1`..`ol5` are five interchangeable
    bodies and `wr1`/`wr2` two receivers, so the digits come off before the lookup -- otherwise
    every numbered slot in the league falls through to the default and the line weighs the same
    as a quarterback, silently.
    """
    key = str(slot or '').rstrip('0123456789')
    return MASS_BY_SLOT.get(key, MASS_UNKNOWN_SLOT) * (
        MASS_POWER_FLOOR + MASS_POWER_SHARE * (float(power) / 80.0))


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


# ── OBJECTIVES ────────────────────────────────────────────────────────────────────
# ⚠️ A PLAYER NEEDS TO KNOW WHAT HE IS TRYING TO DO. `_defaultTarget` used to be a fixed
# ladder — zone, then man, then "anyone carrying the ball runs for the goal line" — and
# everything it did not name STOOD STILL. Two faults fell straight out of that and were
# invisible until the play was drawn: the QUARTERBACK sprinted 20 yards downfield every
# snap, because `align()` hands him the ball and the carrier rule is the only one that
# matched him; and the BACK and the PASS RUSH never moved at all, because nothing in the
# ladder described either.
#
# An objective is what a player is doing on THIS snap. It owns one question — where am I
# trying to be right now — and the field asks it every tick.

class Objective:
    """What a player is trying to do on this snap.

    `target` returns a point to move toward, or None to hold position. Holding is a real
    answer, not a failure: a quarterback who has reached the top of his drop is set, and a
    blocker who is already in the right place should not drift.
    """
    def desire(self, a, pic) -> str:
        """What he WANTS to do about what he believes -- before asking whether he can.

        ⚠️ THIS IS WHERE A PLAYER STOPS BEING A POSITION AND BECOMES A PERSON. Everything else
        here answers "where does his job send him"; this answers "what does HE want to do about
        it", and it is the one place a mental attribute changes the ANSWER rather than the
        quality of the execution. Two men in identical spots with identical pictures should be
        able to want different things.

        ⚠️ AND A WANT MUST BE ABLE TO BE WRONG, or discipline and creativity are decoration --
        the same failure `observe` has now been caught in three times. The cost of wanting the
        wrong thing is the product.
        """
        return ''

    def intent(self, a, field) -> str:
        """What he is trying to do RIGHT NOW, as a short name.

        ⚠️ THIS IS THE PRODUCT, NOT DECORATION. It is what the play feed narrates from and what
        an animation picks a pose from, and without it a recorded trajectory is dots with no
        story -- the documented failure mode of a continuous simulation, which produces correct
        statistics and an unreadable play.

        ⚠️ IT REPORTS STATE THAT ALREADY EXISTS. Every objective with a phase already tracks it
        (`CarryTheBall.committed`, `CoverMan.turned`, `Contain.beaten`, `RunRoute.brokeOn`), so
        this exposes what is there rather than inventing a second source of truth that can
        disagree with the one deciding the movement.
        """
        return type(self).__name__

    def facing(self, a, field, at):
        """Which way he wants his hips pointed, or None to just face where he is going.

        ⚠️ THIS IS WHAT BACKPEDALLING IS, AND WITHOUT IT FACING SELF-RESOLVES IN ONE TICK.
        Slaved to the direction of travel, a defender told to run backwards simply turns round
        and sprints -- measured, the reversal cost bound for exactly one tick and was gone.
        A corner in coverage does not do that: he keeps his eyes on his man and gives up speed
        for it, and the moment he has to TURN AND RUN is a real decision he can be beaten on.
        """
        return None

    def target(self, a, field, at):
        return None


# ⚠️ THE QUARTERBACK IS THE ONLY POSITION IN THIS ENGINE WITH NO AGENCY, and he is the most
# impactful one in it: `FLOOS_POS_FORCE` measures him at +2.52 wins, roughly double a running
# back. His objective was `Dropback` -- fifteen lines, retreat and hold -- and the only one in
# the file with no `desire`. Every real decision he makes lives in `initiative.py` as procedural
# resolver code the actor engine cannot see: where he looks (`_read`), whether he survives the
# rush (`_survivesPressure`), the throw itself (`_resolveThrow`) -- and "throw it away" is not a
# decision at all, it is a value assigned to `st.outcome` when nothing else worked.
#
# ⚠️ SO HE COULD NOT DECIDE TO EAT ONE, and no attribute could make him better or worse at
# deciding to. This is the first half of closing that: the three choices that are purely about
# the POCKET and the CLOCK become his own want. Which receiver to throw to stays in `_read` for
# now -- a progression is genuinely its own problem -- but WHETHER to throw, run, or give up on
# the down is his.
PASSER_PANIC_SECONDS = 1.10      # felt time-to-pressure at which a neutral passer must act
PASSER_POISE_SECONDS = 0.55      # ...moved this much by poise, either way
PASSER_ESCAPE_AGILITY = 0.55     # agility at which he backs himself to run rather than eat it
PASSER_ESCAPE_NERVE = 0.30       # ...and how much self-belief tilts that
PASSER_AWAY_MIN_HELD = 1.20      # he will not throw one away before he has had a real look
# ⚠️ HE MOVES IN THE POCKET (2026-10-01, once sacks became tackles). Holding or standing in, he stood on the
# spot at the top of his drop, so every rusher who got near him found him exactly where he was heading -- the
# old sack roll's 72% escape had been standing in for this, and with the roll gone pressured dropbacks ended in
# a sack 44% of the time against the NFL's 18%, 42% of edge pressure arriving from BEHIND him. A quarterback
# feels the rush and gives ground to it without leaving the pocket: rush coming round the edge, he steps up
# under it and the arc carries the man past behind him; rush coming through the front, he slides away from it.
# He moves on what he sees or feels (`sawItComing`, `SIGHT_NEAR`) -- the blind-side man is the sack -- and in
# short steps, so he is still set to throw (`_set` holds while he is on his pocket spot).
POCKET_MOVES = _os.environ.get('FLOOS_POCKET_MOVES', '1') not in ('0', 'False')
POCKET_FEEL_SECONDS = 1.6        # felt time-to-pressure at which he starts to give ground to it
POCKET_STEP = 1.5                # how far one move takes him: a step up, or a slide
POCKET_FLOOR = 4.0               # the closest to the line he steps up while still in the pocket
POCKET_EDGE_WIDTH = 1.5          # a rusher this far outside him, level or deeper, is coming round the edge
# ⚠️ A SCRAMBLE IS A STATE, NOT A STEP (owner, 2026-09-23: *"QBs should be able to scramble ...
# if the QB is needing to scramble and misses the timing window, the receivers are done with their
# routes and now their new objective is to just get open ... throwing the ball away or tucking and
# running are also viable options, based on the QBs attributes"*). Once he leaves the pocket he
# does not go back to it; he extends the play, and what he does with it is his.
# ⚠️ HE RUNS FROM OUTSIDE THE POCKET, NEVER AS IT COLLAPSES (owner, 2026-09-23: *"its usually
# never a decision made as the pocket collapses. its usually made after the QB has scrambled out
# of the pocket to buy time. if they dont see anyone to throw to and there's daylight in front,
# then running from where they are after scrambling is an option"*). Two gates: he is outside the
# tackle box, and the nearest defender IN FRONT of him is far enough off. The men chasing him from
# the pocket are behind him and do not count; how much room he wants is his speed, agility, nerve.
SCRAMBLE_DAYLIGHT_MIN = 5.0      # yards of room a fast, bold quarterback wants in front of him
SCRAMBLE_DAYLIGHT_MAX = 10.0     # ...and a slow, careful one
SCRAMBLE_DAYLIGHT_CONE = 0.7     # how wide "in front" is: cosine off straight upfield (~45 deg)
SCRAMBLE_PATIENCE_MIN = 1.0      # seconds a disciplined quarterback extends it before throwing away
SCRAMBLE_PATIENCE_MAX = 3.0      # ...and a reckless one, who would rather keep looking
SCRAMBLE_STEP = 5.0              # how far ahead of him the point he runs THROUGH is
SCRAMBLE_DRIFTS = True           # he extends a play at a throwing pace until a rusher is on him (`Passer.pace`)
SCRAMBLE_DRIFT_SHARE = 0.65      # ...a share of his top speed that keeps his feet under him to throw
SCRAMBLE_THROW_DEPTH = 3.0       # ...and he climbs no closer to the line than this while still looking to throw
SCRAMBLE_DRILL_STEP = 3.0        # yards around him a receiver looks for open grass
SCRAMBLE_DRILL_DEPTH = 15.0      # past this depth he works back toward the passer
SCRAMBLE_DRILL_WIDTH_PULL = 0.10 # how much he drifts toward the side the passer is on
# ⚠️ HE KEEPS HIS DEPTH (owner, 2026-09-24: *"when receivers are trying to get open, they should
# maintain a certain amount of depth past the LOS"*). The floor was a yard past the line, so a man
# working back toward his passer could settle on the line and be thrown to behind it. The drill
# works the underneath layer and deeper: nothing closer than the depth of the shallow zones,
# where a throw on the run is worth making.
SCRAMBLE_DRILL_MIN_DEPTH = 5.0


@dataclass
class Passer(Objective):
    """Drop, set, and decide what to do about the rush. The quarterback's own want.

    ⚠️ THE THREE ANSWERS ALL COST SOMETHING, which is what makes it a decision rather than a
    reaction. Holding is how a sack happens. Escaping gives up the throw he had. Throwing it
    away spends the down on purpose. A passer who never panics is sacked; one who always does
    never completes anything.

    ⚠️ HE DECIDES ON WHAT HE FEELS, NOT ON WHAT IS TRUE. `pocketRead` is already vision-scaled
    and already able to be wrong -- a blind passer feels a clean pocket while a free rusher
    closes, and a jumpy one flushes from a pocket that was fine. That is the attribute doing
    work rather than describing him.
    """
    depth: float = 5.0
    held: float = 0.0                        # seconds since he reached the top of the drop
    scrambling: bool = False                 # he has left the pocket, and will not go back
    scrambleAt: Optional[float] = None       # play-clock time he did
    scrambleSide: float = 0.0                # the way he rolled, once chosen
    chased: bool = False                     # a rusher is closing on him on the move, so he runs
    steppingUp: bool = False                 # he left the pocket forward, into a lane, not out to the edge
    eyes: Optional[str] = None               # the receiver he is reading this beat (the read loop sets it)
    shownEyes: Optional[str] = None          # ...and the one his eyes SHOW, which a look-off makes a decoy
    shownSince: float = 0.0                  # play-clock time his eyes settled where they are

    pocketSpot: Optional[Tuple[float, float]] = None   # where he has moved to in the pocket, once he has

    def _set(self, a, field) -> bool:
        return self.pocketSpot is not None or a.x <= field.los - self.depth + 0.5

    def _pocketMove(self, a, field):
        """Give ground to the rush without leaving the pocket: step up under an edge rush, slide from a front
        one. Returns his new spot, or None to stay where he is."""
        t, d = pocketThreat(field, a)
        if d is None or t > POCKET_FEEL_SECONDS:
            return None
        if not (sawItComing(a, d) or _m.hypot(d.x - a.x, d.y - a.y) <= SIGHT_NEAR):
            return None                      # he never knows the man is there
        if self.pocketSpot is not None and _m.hypot(self.pocketSpot[0] - a.x, self.pocketSpot[1] - a.y) > 0.3:
            return None                      # still getting there: one move at a time
        here = self.pocketSpot or (a.x, a.y)
        ry = d.y - a.y
        away = -1.0 if ry > 0.0 else 1.0
        lo, hi = sidelines(field)
        if abs(ry) >= POCKET_EDGE_WIDTH and d.x - a.x <= 1.0:
            # coming round the edge: up into the pocket, under the arc
            tx = min(field.los - POCKET_FLOOR, here[0] + POCKET_STEP)
            ty = here[1] + away * 0.3 * POCKET_STEP
        else:
            # coming through the front: slide away along his depth
            tx, ty = here[0], here[1] + away * POCKET_STEP
        ty = max(lo + 3.0, min(hi - 3.0, ty))
        if _m.hypot(tx - here[0], ty - here[1]) < 0.25:
            return None                      # nowhere left to go: he stands in
        self.pocketSpot = (tx, ty)
        real = getattr(field, 'field', field)
        if hasattr(real, 'actors'):
            real.moveLog = getattr(real, 'moveLog', []) + [
                (a.slot, d.slot, 'step up' if tx > here[0] + 0.1 else 'pocket slide')]
        return self.pocketSpot

    def _toward(self, a, field):
        """Where his eyes want to be: on the ball once it is out, else on the man his eyes show --
        his read, or a decoy he is looking off -- else straight downfield."""
        b = getattr(field, 'ball', None)
        who = b.to if b is not None else (self.shownEyes or self.eyes)
        r = field.get(who) if who else None
        tx, ty = (r.x, r.y) if r is not None else (field.los + 15.0, a.y)
        dx, dy = tx - a.x, ty - a.y
        n = _m.hypot(dx, dy)
        return (dx / n, dy / n) if n > 1e-6 else (1.0, 0.0)

    def look(self, a, field, at):
        """⚠️ HE LOOKED AT HIS OWN BACKFIELD FOR THE WHOLE PLAY (owner, 2026-09-27: *"the QB cannot see
        anyone ... it looks like the QB is looking away from the LOS at all times"*). Facing followed
        his feet, so the drop turned him round and, standing still at the top of it, nothing ever
        turned him back: from 0.75s on his picture held 0 or 1 of 21 players. His eyes are on his
        read -- or downfield before he has one -- as far as his head turns from his hips."""
        return self._toward(a, field)

    def facing(self, a, field, at):
        """His hips follow his feet on the drop and on a scramble; once he is set they square up to
        the man he is reading, which is where a throw comes from."""
        if self.scrambling or not self._set(a, field):
            return None
        return self._toward(a, field)

    def arrive(self, a, field) -> bool:
        """⚠️ A SCRAMBLE IS RUN THROUGH, NOT TO. He braked onto a point two yards off at every
        decision, so the median scrambling quarterback was moving at 2.9 yd/s -- a jog -- with a
        free rusher 1.9 yards away, and no scramble ever outran anybody.
        ⚠️ UNLESS NOBODY IS ON HIM: then he is paced, not braked (`pace`), which needs the arrive
        branch -- that is where `moveToward` reads a pace."""
        if not self.scrambling:
            return True
        return self._drifting()

    def _drifting(self) -> bool:
        return SCRAMBLE_DRIFTS and not self.chased

    def pace(self, a, field):
        """⚠️ HE EXTENDS THE PLAY AT A THROWING PACE, NOT A SPRINT (2026-09-28, measured against 443
        NFL scrambles in the Big Data Bowl tracking). Ours left the pocket flat out and flat across --
        7.6 yd/s, 7.3 of it sideways, at the moment he tucked it -- where a real one is still looking
        to throw: 5.8 yd/s, as much of it up as out. A man who may have to set and throw in one step
        keeps his feet under him, so until somebody is on him he moves at a share of his speed
        (`SCRAMBLE_DRIFT_SHARE`); chased, he runs (`chased`, and `arrive` lets him run through)."""
        if not self.scrambling or not self._drifting() or a.heldTarget is None:
            return None
        d = _m.hypot(a.heldTarget[0] - a.x, a.heldTarget[1] - a.y)
        return max(1e-3, d / max(0.5, SCRAMBLE_DRIFT_SHARE * a.topSpeed))

    def intent(self, a, field) -> str:
        if not self._set(a, field):
            return 'drop'
        want = self.desire(a, field)
        return {'hold': 'set', 'escape': 'escape', 'away': 'away',
                'stand': 'stand in'}.get(want, 'set')

    def desire(self, a, pic, commit: bool = False) -> str:
        """Hold the pocket, leave it, or get rid of the ball.

        `commit` is set only by his own decisions (`target`, the read loop): leaving the pocket is
        a choice he makes, and a caller merely asking what he wants must not make it for him.
        """
        if self.scrambling:
            return 'escape'
        felt = pocketRead(pic, a)
        if felt is None:
            return 'hold'                    # he feels clean, so he works the read
        poise = max(0.0, min(1.0, (float(getattr(a, 'poise', getattr(a, 'focus', 80.0))) - 60.0) / 40.0))
        # a poised passer waits later; a jumpy one bails early
        bar = PASSER_PANIC_SECONDS - PASSER_POISE_SECONDS * (poise - 0.5) * 2.0
        if felt > bar:
            return 'hold'
        # he has to do something. Does he back himself to run?
        agile = max(0.0, min(1.0, (float(getattr(a, 'agility', 80.0)) - 60.0) / 40.0))
        nerve = flairOf(a)
        if agile + PASSER_ESCAPE_NERVE * (nerve - 0.5) >= PASSER_ESCAPE_AGILITY:
            if commit:
                self.scrambling, self.scrambleAt = True, float(pic.clock)
            return 'escape'
        # ⚠️ AND HE WILL NOT THROW ONE AWAY BEFORE HE HAS LOOKED. Panicking into a throwaway on
        # the first beat is not a quarterback, it is a man who did not want the ball.
        # ⚠️ GIVING UP THE DOWN IS DISCIPLINE; HOLDING ON FOR A PLAY IS THE LACK OF IT (owner,
        # 2026-09-24: *"yes to the attributes deciding throwaway or holding too long"*). He used to
        # throw it away the instant the pocket said act, so NO passer ever held it too long and
        # throwaways ran three to one over sacks. Now he spends part of his warning hoping
        # something opens -- a disciplined passer none of it, a reckless one all of it -- and in
        # that window he either forces it into coverage or wears the sack, whichever the rush and
        # the read decide.
        # ⚠️ DISCIPLINE ALONE, NOT MIXED WITH FLAIR. Over the league's quarterbacks the two
        # correlate +0.86 (good players are good at everything), so "flair and low discipline"
        # cancels to a spread of 0.43-0.56 and every passer behaves alike. Discipline alone runs
        # 0.33-0.71 (p10-p90) and is the attribute that actually names restraint.
        # ⚠️ 'stand', NOT 'hold'. Holding is working a clean pocket; standing in is a decision made
        # under pressure, and the two were one word, so nothing could tell a calm passer from one
        # who had chosen to take the hit. Callers that only branch on 'escape' and 'away' treat it
        # as holding, which is exactly what it is on the field.
        if felt > bar * (1.0 - recklessOf(a)):
            return 'stand'
        return 'away' if self.held >= PASSER_AWAY_MIN_HELD else 'stand'

    def target(self, a, field, at):
        want = (self.desire(a, field, commit=True)
                if (self.scrambling or self._set(a, field)) else 'hold')
        if want == 'escape':
            # ⚠️ AWAY FROM THE NEAREST THREAT, NOT TO A SCRIPTED SPOT. Where the pocket is
            # collapsing from is a fact about the field, so the escape lane falls out of it.
            worst, gap = None, 1e9
            for d in (field.side(DEFENSE) if hasattr(field, 'side') else ()):
                if getattr(d, 'engagedWith', None) is not None:
                    continue
                g = _m.hypot(d.x - a.x, d.y - a.y)
                if g < gap:
                    worst, gap = d, g
            if worst is not None:
                # ⚠️ HE ROLLS OUT, HE DOES NOT RETREAT. Fleeing straight away from the nearest
                # threat -- usually the man coming through the middle -- ran him backwards: measured,
                # a heading of ~165 degrees and 9-13 yards deep when he tucked it, so every run had to
                # stop, turn round and go back through the man chasing him. He escapes SIDEWAYS, to
                # the side the threat is not on, or the side with more field when it is dead ahead.
                # ⚠️ ONCE HE HAS CHOSEN A WAY HE KEEPS GOING. Re-choosing off whoever is nearest at
                # each decision had him dithering left and right as the nearest man changed --
                # measured, a median 1.8 yd/s nearly a second into the scramble.
                if not self.scrambleSide:
                    dy = a.y - worst.y
                    if abs(dy) < 0.5:
                        dy = -a.y if abs(a.y) > 0.5 else 1.0
                    self.scrambleSide = 1.0 if dy >= 0.0 else -1.0
                side = self.scrambleSide
                # ⚠️ HE RUNS WHILE A MAN IS COMING, AND EASES OFF ONCE NOBODY IS. The same felt clock
                # that sends him out of the pocket (`PASSER_PANIC_SECONDS`) says when he is being
                # chased; he stops running only when no rusher is closing on him at all, so he does not
                # slow down in front of a man who is still coming. Made sticky at first, which is wrong
                # the other way -- traced, clear of every rusher he still ran flat out along the line.
                felt = pocketRead(field, a)
                if felt is not None and felt <= PASSER_PANIC_SECONDS:
                    self.chased = True
                elif felt is None:
                    self.chased = False
                if self.steppingUp:
                    # ⚠️ STEPPING UP IS STRAIGHT AHEAD, INTO THE POCKET THE EDGE RUSH LEFT HIM (the
                    # resolver sets it; see `initiative`). He is still a passer, so he climbs to a
                    # throwing depth and no further -- and once there, with no lane to run through, he
                    # extends the play to the side like any other scramble.
                    top = field.los - SCRAMBLE_THROW_DEPTH
                    if a.x < top - BODY_RADIUS:
                        return (top, a.y)
                    self.steppingUp = False
                # ⚠️ BEHIND THE LINE AND IN BOUNDS, and never deeper than he already is. He is
                # extending the play to throw; tucking it and running is a separate decision
                # (`initiative._scrambleDecision`), not somewhere his feet drift to.
                # ⚠️ AND HE BENDS TOWARD THE LINE AS HE GOES (2026-09-28): held at his depth he
                # rolled purely sideways, three to five yards deep, so a quarterback who tucked it
                # had to turn a lateral run into a forward one with the rusher who flushed him on his
                # hip -- measured, scrambles that ended in a tackle gained 0.8 yards after 2.4
                # seconds of running. A rollout climbs as it widens, as much ground toward the line
                # as across, which shortens the throw and leaves him moving forward if he runs.
                # ⚠️ AND HE CLIMBS TO A THROWING DEPTH, NOT TO THE LINE (2026-09-28, NFL tracking: a
                # real scrambler tucks it a median 5.1 yards deep, ours 2.1 -- he had climbed until
                # there was nowhere left to go but sideways). Still looking to throw, he keeps room to
                # set his feet and put it over his own line (`SCRAMBLE_THROW_DEPTH`).
                cap = field.los - (SCRAMBLE_THROW_DEPTH if SCRAMBLE_DRIFTS else 1.0)
                tx = (min(cap, a.x + SCRAMBLE_STEP) if SCRAMBLE_CLIMBS
                      else min(a.x, field.los - 1.0))
                lo, hi = sidelines(field)
                ty = max(lo + 2.0, min(hi - 2.0, a.y + side * SCRAMBLE_STEP))
                return (tx, ty)
        if POCKET_MOVES and want in ('hold', 'stand') and self._set(a, field):
            spot = self._pocketMove(a, field)
            if spot is None and self.pocketSpot is not None:
                spot = self.pocketSpot
            if spot is not None:
                return spot if _m.hypot(spot[0] - a.x, spot[1] - a.y) > 0.15 else None
        want_x = field.los - self.depth
        return (want_x, a.y) if a.x > want_x + 0.15 else None


@dataclass
class Dropback(Objective):
    """Retreat to the top of the drop, then hold. The quarterback's default."""
    depth: float = 5.0

    def intent(self, a, field) -> str:
        return 'set' if a.x <= field.los - self.depth + 0.5 else 'drop'

    def target(self, a, field, at):
        want = field.los - self.depth
        # ⚠️ Only ever retreat. Returning the spot unconditionally makes him drift FORWARD
        # to it once pressure has pushed him off it, which is a quarterback stepping into
        # his own sack.
        return (want, a.y) if a.x > want + 0.15 else None


@dataclass
class RunRoute(Objective):
    """Run a route from the tree, breaking once and carrying on.

    ⚠️ THE BREAK IS ONE CUT FROM A FIXED POINT. Offsetting from the receiver's live
    position re-cuts him every tick — the target becomes "one stride sideways from
    wherever you are", he never arrives, and he slides forever. Measured on a slant
    (breaksAt 1, stride 6.1 yards) that ran him from y=16 to y=-16, clean across the
    formation, on a route that gains about three yards inside.

    ⚠️ AND THE CUT IS TOWARD THE MIDDLE, NOT TOWARD A FIXED SIDE. 'in' and 'across' mean
    inside, which is a different direction depending on which hash he lines up on: a dig
    from the left broke further left, away from the field.
    """
    route: str = ''
    stemY: Optional[float] = None
    breakYards: float = 4.0
    brokeOn: Optional[float] = None          # play-clock seconds when he broke
    tracking: bool = False
    drilling: bool = False                   # the passer is scrambling and he has seen it
    window: Optional[Tuple[float, float]] = None   # where a settle route has sat down (`_settleWindow`)

    def isTiming(self) -> bool:
        """A timing route: run with his back to the ball, which is thrown to meet him as he turns.
        A receiver on the scramble drill is off his route, so nothing about him is timed."""
        if self.drilling:
            return False
        spec = _routes.ROUTE_TREE.get(self.route or '') or {}
        return spec.get('eyes') != 'flight'

    def _drillDue(self, a, field) -> bool:
        """Has he seen the passer leave the pocket.

        ⚠️ ONLY IF HE IS LOOKING. A timing receiver still running his stem has his back to the
        quarterback and finishes the route before he can know -- which is exactly why a scramble
        costs the timing. Once his head is round he needs one reaction to take it in.
        """
        if self.drilling:
            return True
        if getattr(field, 'ball', None) is not None:
            return False                      # the ball is already out; the scramble is over
        sa = scrambleAt(field)
        look = self.lookingSince()
        if sa is None or look is None:
            return False
        if field.clock + 1e-9 >= max(look, sa) + reactionOf(getattr(a, 'instinct', 80.0)):
            self.drilling = True
        return self.drilling

    def drillSpot(self, a, field):
        """The open grass near him: as far from any defender as he can get, in throwing range.

        ⚠️ HE WORKS TOWARD THE PASSER'S SIDE AND BACK TOWARD HIM IF HE IS DEEP -- the scramble
        rules every receiver is taught -- because a quarterback on the move throws short and to
        the side he is rolling to. The spot is re-chosen each decision, so he keeps moving as the
        coverage does.
        """
        qb = field.get('qb')
        qy = qb.y if qb is not None else a.y
        foes = [d for d in field.side(DEFENSE) if getattr(d, 'engagedWith', None) is None]

        def score(x, y):
            sep = min((_m.hypot(d.x - x, d.y - y) for d in foes), default=20.0)
            deep = max(0.0, x - (field.los + SCRAMBLE_DRILL_DEPTH))
            return sep - SCRAMBLE_DRILL_WIDTH_PULL * abs(y - qy) - deep
        # staying put is a candidate too, but not below the depth floor
        hold = (max(a.x, field.los + SCRAMBLE_DRILL_MIN_DEPTH), a.y)
        best, bestScore = hold, score(*hold)
        for k in range(8):
            ang = k * _m.pi / 4.0
            x = max(field.los + SCRAMBLE_DRILL_MIN_DEPTH, a.x + SCRAMBLE_DRILL_STEP * _m.cos(ang))
            lo, hi = sidelines(field)
            y = max(lo + 1.5, min(hi - 1.5, a.y + SCRAMBLE_DRILL_STEP * _m.sin(ang)))
            sc = score(x, y)
            if sc > bestScore:
                best, bestScore = (x, y), sc
        return best

    def lookingSince(self):
        """Play-clock time his head comes round to the passer, or None if it has not yet.

        ⚠️ A TIMING ROUTE IS RUN WITH HIS BACK TO THE BALL. He looks for it coming out of the
        break, not before -- a ball thrown on time is already in the air when he turns, and that
        is the point of the route. A route run AWAY from the passer is tracked in flight
        (`routes.TRACKED_IN_FLIGHT`), so he is looking from the snap.
        """
        spec = _routes.ROUTE_TREE.get(self.route or '') or {}
        if spec.get('eyes') == 'flight':
            return 0.0
        return self.brokeOn

    def eyesOnBall(self, a, field) -> bool:
        """Has he found the ball thrown to him.

        ⚠️ ONE REACTION AFTER HE IS BOTH LOOKING AND THE BALL IS UP (owner, 2026-09-23). Until then
        he runs the route, because he does not know it is coming -- and the passer led him along
        that route (`project`), so an on-time ball is where he is going anyway. What finding it
        buys is the CORRECTION: a ball off the mark can only be adjusted to once he has seen it.
        """
        b = field.ball
        if b is None or b.to != a.slot:
            return False
        if self.tracking:
            return True
        look = self.lookingSince()
        if look is None:
            return False
        released = field.clock - b.flown()
        # ⚠️ TWO DIFFERENT CLOCKS. A ball released after he has turned is one he watches leave the
        # hand, and he reacts to the throw. A ball already on its way when he turns is one he was
        # expecting: he only has to pick it up, which a good pair of hands does in a tenth of a
        # second -- and a ball that gets there sooner than that is one nobody could have caught.
        if released >= look:
            found = released + reactionOf(getattr(a, 'instinct', 80.0))
        else:
            found = look + (pickupSeconds(a) if self.isTiming()
                            else reactionOf(getattr(a, 'instinct', 80.0)))
        # ⚠️ AND THE BALL HAS TO BE WHERE HE IS LOOKING (owner, 2026-09-26: *"they need to be seeing
        # the ball to catch it, unless its a timing/anticipation route where they turn towards the
        # QB and the ball is there"*). The clock above says when he COULD have found it; this says
        # whether it is in front of his eyes at all -- his head turned toward it as far as it goes
        # (`HEAD_TURN_DEGREES`) and his field of view around that. A timing ball is there when he
        # turns because the turn brings his head round to it.
        if field.clock + 1e-9 >= found and seesPoint(a, b.posAt(b.flown())[:2]):
            self.tracking = True
        return self.tracking

    def _settleWindow(self, a, field, landmark):
        """Where a settle route sits down: open grass the passer can throw a firm ball into.

        ⚠️ HE SAT DOWN BEHIND THE PILE (owner, 2026-09-26: *"numerous 'check down' throws where the QB
        seems to lob the ball to the RB over a couple defenders"*). A checkdown settled at a fixed
        spot three or four yards past the line and eight to ten wide -- and the line from the
        quarterback to it crosses the line of scrimmage at the edge, where the end and the tackle
        are locked up. A firm ball there goes through them, so every one was floated (measured:
        the binding body on 1363 of 2433 lofted throws to the back was an engaged end, three yards
        short of the catch). Finding the passer's window IS the settle route: he works to where the
        lane is clear, and among those to the grass furthest from a free defender. Only if no spot
        near his landmark is clean does he take the least lofted one.
        """
        qb = field.get('qb')
        if qb is None:
            return landmark
        lo, hi = sidelines(field)
        foes = [d for d in field.side(DEFENSE) if getattr(d, 'engagedWith', None) is None]
        best = None
        for ddx in SETTLE_WINDOW_DEPTHS:
            for ddy in SETTLE_WINDOW_WIDTHS:
                x = max(field.los + SETTLE_MIN_DEPTH, landmark[0] + ddx)
                y = max(lo + 1.5, min(hi - 1.5, landmark[1] + ddy))
                thrown, _t = solveThrow(qb, qb.pos, (x, y), field=field, skip=('qb', a.slot))
                flat, _f = solveThrow(qb, qb.pos, (x, y))
                lift = max(0.0, thrown - flat)
                sep = min((_m.hypot(d.x - x, d.y - y) for d in foes), default=SETTLE_SEP_CAP)
                key = (lift <= SETTLE_FIRM_SLACK, min(sep, SETTLE_SEP_CAP), -lift,
                       -_m.hypot(ddx, ddy))
                if best is None or key > best[0]:
                    best = (key, (x, y))
        return best[1]

    def look(self, a, field, at):
        """His head: on the passer once it has come round (`lookingSince`), on the ball once it is
        in the air, and on the passer while he drills a scramble. Before that, down his path."""
        since = self.lookingSince()
        if not self.drilling and (since is None or field.clock + 1e-9 < since):
            return None
        b = getattr(field, 'ball', None)
        if b is not None:
            bx, by = b.posAt(b.flown())[:2]
        else:
            qb = field.get('qb')
            if qb is None:
                return None
            bx, by = qb.x, qb.y
        dx, dy = bx - a.x, by - a.y
        n = _m.hypot(dx, dy)
        return (dx / n, dy / n) if n > 1e-6 else None

    def facing(self, a, field, at):
        """His hips: down his path, except on a route that stops at the break (hitch, curl,
        comeback, stick, checkdown, screen), where he turns and squares up to the passer."""
        spec = _routes.ROUTE_TREE.get(self.route or '') or {}
        if self.brokeOn is None or self.drilling or spec.get('after') is not None:
            return None
        return self.look(a, field, at)

    def pace(self, a, field):
        """How long he has to get there -- the ball's own flight, once he has seen it."""
        b = field.ball
        if b is not None and b.to == a.slot and b.seconds > 0.0 and self.eyesOnBall(a, field):
            return b.seconds
        return None

    def intent(self, a, field) -> str:
        if self.eyesOnBall(a, field):
            return 'track'
        if self._drillDue(a, field):
            return 'scramble'
        if self.brokeOn is None:
            return 'stem'
        return 'break' if field.clock - self.brokeOn <= ROUTE_BREAK_SECONDS else 'route'

    def target(self, a, field, at):
        # ⚠️ ONCE HE HAS SEEN IT, CATCHING IT IS THE JOB. His objective changes -- it is not a
        # target the caller pushes in from outside, which is how this was first built and is why
        # the receiver and the corner ended up with two mechanisms for one behaviour.
        # ⚠️ AND NOT BEFORE HE HAS SEEN IT. He used to switch the instant the ball left the hand,
        # so every receiver ran a bee-line to the landing spot from the release -- which is right
        # for a go route and wrong for a hitch, where he is turning around to a ball already on
        # its way.
        if self.eyesOnBall(a, field):
            return playTheBall(a, field, mine=True)
        if self._drillDue(a, field):
            return self.drillSpot(a, field)
        spec = _routes.ROUTE_TREE.get(self.route or '')
        if self.stemY is None:
            self.stemY = a.y
        now = field.clock
        spot = self.aim(a.x, a.speed, field.los, now, bounds=sidelines(field), marks=fieldMarks(field), y=a.y)
        # ⚠️ FROM THE RELEASE, NOT THE BREAK: a checkdown is usually thrown before he gets to his
        # landmark (he leaves the backfield late), so a window chosen at the break was never used.
        if SETTLE_IN_WINDOW and (spec or {}).get('settle'):
            self.window = self._settleWindow(a, field, spot)
            return self.window
        return spot

    def aim(self, x: float, speed: float, los: float, now: float, bounds=None, marks=None, y=None):
        """The route's aiming point, kept short of the end line (`marks`, see `_routeDepth`)."""
        self._marks = marks
        tx, ty = self._aimRaw(x, speed, los, now, bounds, y=y)
        end = (marks or {}).get('endLine')
        if end is not None:
            tx = min(tx, end - ROUTE_ENDLINE_ROOM)
        return (tx, ty)

    def _routeDepth(self, spec, los) -> float:
        """How deep this route breaks, with the field's landmarks in it.

        ⚠️ ROUTES DID NOT KNOW WHERE THE FIELD WAS (owner, 2026-09-27, play 1001: *"the receivers are
        pinned to the back of the endzone, because I assume they dont realize they're in the endzone.
        we need to have players be aware of landmarks on the field. first down lines, endzone goal
        lines, back of the endzone"*). A curl is a 17-yard route, so from the 5 both curls ran to the
        end line and stood there with a man on each -- openness 6 of 100, two reads dead before the
        passer looked. The break comes a yard and a half short of the end line; and on 3rd or 4th down
        a route that stops (curl, hitch, stick, comeback) sits past the sticks, not short of them.
        """
        if 'depth' in spec:
            return float(spec['depth'])       # a screen is caught behind the line, wherever the sticks are
        depth = _routes.tierYards(spec['tier'])
        marks = getattr(self, '_marks', None) or {}
        sticks, down = marks.get('sticks'), marks.get('down')
        stops = spec.get('after') is None and spec.get('eyes') != 'flight'
        if sticks is not None and down is not None and down >= 3 and stops:
            depth = max(depth, sticks - los + ROUTE_STICKS_PAST)
        end = marks.get('endLine')
        if end is not None:
            depth = min(depth, max(0.5, end - ROUTE_ENDLINE_ROOM - los))
        return depth

    def _aimRaw(self, x: float, speed: float, los: float, now: float, bounds=None, y=None):
        """Where the route wants him at play-clock `now`, given how deep he has got.

        ⚠️ PURE GEOMETRY OF THE ROUTE, SHARED. `target` asks it for the receiver running the
        route and `project` asks it for the QUARTERBACK imagining him running it, so the ball
        is led along the route the receiver actually runs. Two copies of this -- the old
        round-paced `_routeTarget` in `initiative.py` -- is how the passer came to be leading a
        route nobody was running. Mutates `brokeOn` the moment he reaches his break.
        """
        spec = _routes.ROUTE_TREE.get(self.route or '')
        if spec is None:
            return (los + _routes.DEFAULT_TIER_YARDS, self.stemY)
        if self.window is not None and spec.get('settle'):
            if self.brokeOn is None and x - los >= self._routeDepth(spec, los) - 0.25:
                self.brokeOn = now
            return self.window
        depth = self._routeDepth(spec, los)
        breaksAt = max(1, int(spec.get('breaksAt', 2)))
        # ⚠️ HE RUNS THE STEM AT HIS OWN SPEED, NOT AT THE ROUTE'S. The target used to be
        # `depth * (rnd / breaksAt)` -- a point paced so he arrives exactly on the authored
        # break round -- which throttles him to a speed the route chose and never mentions
        # the player. Measured, a receiver covers 5.62 to 6.56 yards a round; a short route
        # allowed 3.35 (56% of his own pace) and a medium one 4.12, so he visibly crawled
        # the first five yards and then took off once the break released him. Reported from
        # the play viewer, with no defender near him.
        #
        # ⚠️ AND IT MADE SPEED IRRELEVANT ON THE ROUTE. Every receiver in the league reached
        # his break on exactly the same round, because the pace was `depth / breaksAt` for
        # everybody. The `seam` is the tell in the other direction: it demanded 9.00 yards a
        # round, which nobody can run, so that receiver was permanently chasing a point he
        # could never reach.
        #
        # ⚠️ SO THE BREAK IS A PLACE HE ARRIVES AT, NOT A ROUND THAT ARRIVES AT HIM.
        # `breaksAt` is retained for the coverage ladder, which still counts checkpoints --
        # and it is a fair approximation of the same geometry (depth divided by a typical
        # pace lands within a round of every authored value), so the two do not diverge.
        if self.brokeOn is None:
            if 'depth' in spec:
                # ⚠️ A SCREEN'S STEM IS GETTING TO THE SPOT, WHEREVER HE STARTED. Its spot is BEHIND
                # the line and often behind him, so "deep enough" is true at the snap: a back
                # releasing from the line broke at once, turned to the passer and ran nine yards
                # sideways facing backwards (2026-09-28). He breaks on arriving, width and depth.
                far = abs(x - (los + depth)) > SCREEN_ARRIVE_YARDS or (
                    y is not None and abs(y - self.stemY) > SCREEN_ARRIVE_YARDS)
                if far:
                    return (los + depth, self.stemY)
            elif x - los < depth - 0.25:
                return (los + depth, self.stemY)
            self.brokeOn = now
        inside = -1.0 if self.stemY > 0 else 1.0
        brk = spec.get('break')
        after = spec.get('after')
        if after is not None and not spec.get('settle'):
            # ⚠️ PAST THE BREAK HE RUNS THE ROUTE AT HIS OWN SPEED (routes._AFTER): the aiming
            # point sits far down the route's direction, so nothing but his legs sets his pace.
            across, down = after
            side = -inside if brk == 'out' else inside
            n = max(1e-6, (across * across + down * down) ** 0.5)
            tx = los + depth + ROUTE_RUN_ON_YARDS * down / n
            ty = self.stemY + ROUTE_RUN_ON_YARDS * side * across / n
            if bounds is not None:
                ty = max(bounds[0] + ROUTE_SIDELINE_ROOM, min(bounds[1] - ROUTE_SIDELINE_ROOM, ty))
            return (tx, ty)
        lateral = {'out': -inside, 'in': inside, 'across': inside * 1.4,
                   'back': -inside * ROUTE_BACK_LATERAL, 'straight': 0.0}.get(brk, 0.0)
        breakY = self.stemY + lateral * self.breakYards
        beyond = max(0.0, now - self.brokeOn)          # seconds since the break
        # ⚠️ `TIER_YARDS` ALREADY MEANS "WHERE THE BALL IS CAUGHT", so depth gained after
        # the break is on top of a number that already included it. At the old rates a
        # medium route breaking in was caught 13.7 yards downfield against its 8.25 tier,
        # and completions averaged 12.5 air yards against a real ~6.5 — the route mix
        # itself implied 8.3, so the whole gap was routes running past their own depth.
        # A dig works ACROSS the field; it does not keep climbing. `straight` keeps most of
        # it, because a go route genuinely does keep running.
        # ⚠️ A `back` ROUTE HAS TO ACTUALLY COME BACK, AND FOR A LONG TIME IT DID NOT. The
        # table gave it lateral 0.0 and post-break carry 0.0, so `comeback`, `curl`, `hitch`
        # and `screen` -- four routes whose entire identity is returning to the ball -- all
        # resolved as "run to the break point and stand there". Traced on a comeback, the
        # receiver went 1.1, 4.3, 9.8, 16.3, 17.0, 17.0 and simply stopped.
        #
        # ⚠️ THAT IS WHY NO COVERAGE MODEL COULD EVER BE BEATEN. A defender cannot be beaten by
        # a break that does not happen, so three separate builds of the reaction mechanism all
        # measured flat against it -- and `coverage.py`'s hand-tuned `BREAK_SEPARATION`, whose
        # own comment says it "stands in for" the turn cost, supplied as a constant the
        # separation the geometry was supposed to earn. Nothing downstream ever noticed.
        #
        # ⚠️ HE WORKS BACK A BOUNDED DISTANCE AND THEN WAITS. Letting the return grow with
        # `beyond` the way the forward routes do would walk him into his own backfield; a
        # comeback returns about four yards to the ball and sits down in front of the corner.
        # Scaled by depth so a hitch does not retreat as far as a deep comeback does.
        if brk == 'back':
            room = min(ROUTE_BACK_YARDS, depth * ROUTE_BACK_DEPTH_SHARE)
            carry = depth - min(room, beyond * _field.yardsPerSecond(speed) * ROUTE_BACK_RATE)
        else:
            # ⚠️ A ROUTE THAT WORKS ACROSS MUST STOP CLIMBING, AND THIS ONE CLIMBED FOR EVER
            # (owner, 2026-09-09: *"even the check down passes, the RB is catching the ball 10
            # yards past the LOS when it should be a very short pass"*). `beyond` grows every
            # tick with nothing bounding it, so a FLAT route -- tier 3.35 -- walked its aiming
            # point downfield 0.66 yards a tick: 4.04, 4.74, 5.43, 6.12 and on. The passer aims
            # at that point, so the longer he held the ball the deeper the checkdown became.
            #
            # ⚠️ THE `back` BRANCH ABOVE ALREADY HAD THIS BOUND AND THE FORWARD ONE DID NOT --
            # its comment even says letting the return grow with `beyond` "would walk him into
            # his own backfield". The same argument applies going the other way and was only
            # ever made in one direction.
            #
            # ⚠️ `straight` IS DELIBERATELY EXEMPT. A go route genuinely does keep running, and
            # capping it would make a receiver stop at 27 yards and wait to be caught.
            rate = {'straight': 0.55, 'in': 0.16, 'out': 0.11, 'across': 0.11}.get(brk, 0.15)
            gained = beyond * _field.yardsPerSecond(speed) * rate
            if brk != 'straight':
                gained = min(gained, depth * ROUTE_CARRY_SHARE)
            carry = depth + gained
        return (los + carry, breakY)

    def project(self, a, field, seconds: float, dt: float = 0.05):
        """Where the passer expects this receiver to be `seconds` from now.

        ⚠️ HE KNOWS THE ROUTE AND HIS MAN, AND NOTHING ELSE. So a copy of the receiver runs the
        route's own `aim` through the SAME `moveToward` the field moves him with -- acceleration,
        braking, facing, the cost of a cut -- with no defenders and no contact. Re-implementing
        that motion here was tried twice and missed a piece each time: a point mass at top speed
        overshot every early drag and hitch, and adding acceleration still sent a hitch back to
        its landmark in a second when the real receiver has to brake and turn around first (53%
        of hitches landed a yard or more off). One movement model means the passer's picture and
        the receiver's run cannot disagree about physics, only about the defence.
        """
        return self._ghost(a, field, seconds, dt)[0]

    def _ghost(self, a, field, seconds: float, dt: float = 0.05, untilBreak: bool = False):
        """Run a copy of him along the route: ((x, y) after `seconds`, play-clock time he broke)."""
        import copy as _copy
        ghost = _copy.copy(a)
        ghost.clearForces()
        route = RunRoute(route=self.route, stemY=a.y if self.stemY is None else self.stemY,
                         breakYards=self.breakYards, brokeOn=self.brokeOn, window=self.window)
        now = field.clock
        # ⚠️ THE COPY RE-AIMS WHEN THE MAN DOES. A real receiver steers at his held point until his
        # next decision, one reaction apart; a copy re-aiming every 50ms turned the corner up to a
        # reaction EARLY, so the passer timed his release to a break that had not happened yet --
        # measured, 43 timing balls in 1,000 landed before the receiver turned, all of them late
        # by 0.22-0.31s, which is one reaction.
        cadence = max(dt, float(getattr(a, 'reaction', 0.0) or 0.0))
        aimAt = a.heldTarget
        nextLook = max(0.0, cadence - float(getattr(a, 'sinceDecision', cadence)))
        if aimAt is None:
            nextLook = 0.0
        t = 0.0
        while t < seconds - 1e-9:
            if untilBreak and route.brokeOn is not None:
                break
            if t + 1e-9 >= nextLook:
                aimAt = route.aim(ghost.x, ghost.speed, field.los, now + t, bounds=sidelines(field),
                                  marks=fieldMarks(field), y=ghost.y)
                nextLook += cadence
            h = min(dt, seconds - t)
            ghost.moveToward(aimAt, fraction=h / _field.ROUND_SECONDS)
            t += h
        return (ghost.x, ghost.y), route.brokeOn

    def readyAt(self, a, field, horizon: float = 4.0) -> float:
        """Play-clock time he will have turned to the ball: head round, plus his reaction.

        ⚠️ THE PASSER KNOWS HIS ROUTE, SO HE KNOWS THIS. It is the same projection he leads the
        receiver with (`project`), run to the break instead of for a flight, and it is what lets
        him throw on time: release so the ball arrives as the receiver comes round, not before.
        """
        look = self.lookingSince()
        if look is None:
            _pos, look = self._ghost(a, field, horizon, untilBreak=True)
            if look is None:
                look = field.clock + horizon
        return look + reactionOf(getattr(a, 'instinct', 80.0))


def protectorFacing(a, field, at):
    """A pass blocker's eyes: on the man he has, else the nearest free rusher, else downfield.

    ⚠️ HE DOES NOT TURN HIS BACK ON THE RUSH TO GET TO HIS SET (owner, 2026-09-24: *"I often see
    the RB drop back in pass protection but looking away from the LOS where rushers are coming
    from"*). No blocking job said where to look, so his hips followed his feet: a back whose set
    is behind where he aligned turned round and ran to it, facing his own end zone. A protector
    shuffles back square to the line and pays for it in speed (`facingFactor`), which is the real
    cost of a pass set.
    """
    def toward(p):
        dx, dy = p[0] - a.x, p[1] - a.y
        n = (dx * dx + dy * dy) ** 0.5
        return (dx / n, dy / n) if n > 1e-6 else None
    mine = field.get(a.engagedWith) if a.engagedWith else None
    if mine is not None:
        return toward(at(mine.slot))
    free = [r for r in field.side(DEFENSE)
            if isJob(r, 'RushPasser') and r.engagedWith is None]
    if free:
        near = min(free, key=lambda r: _field.distance(at(r.slot), a.pos))
        want = toward(at(near.slot))
        # never square to his own backfield: a rusher already past him is not who he sets against
        if want is not None and want[0] > -0.2:
            return want
    return (1.0, 0.0)


@dataclass
class PassBlock(Objective):
    """Pick a rusher and stay between him and the passer.

    ⚠️ HE COMMITS TO A MAN. Re-choosing the nearest threat every tick makes a blocker
    oscillate — measured, a back ran to x=+4.3 and back to -3.6 over four ticks, chasing
    whichever rusher happened to be closest to the passer that instant, and picked nobody
    up at all. A blocker takes a man and stays with him.

    ⚠️ AND HE NEVER CROSSES THE LINE. The same wander carried him four yards downfield,
    which is not a thing pass protection does; his job is in front of the passer, not past
    the ball.
    """
    protect: str = 'qb'
    committed: Optional[str] = None
    laneY: Optional[float] = None
    called: bool = False
    helping: Optional[str] = None            # the man he is doubling on, with no man of his own

    def _helpOn(self, a, field, at):
        """The team-mate's man he doubles on: the nearest rusher on the line a team-mate has, or has been
        CALLED on, within the reach the run game's spare helps from. The one he is on stays his while it holds.

        ⚠️ CALLED, NOT ONLY ENGAGED. Waiting for a team-mate's block to form meant the uncovered guard stood
        in his lane at the snap, drifted out to help on the edge -- the first block that forms -- and turned
        back to the centre at 1.2s: 155 of 300 dropbacks he wanted to help and never got there."""
        called = set(passProtection(getattr(field, 'field', field)).values())
        near = []
        for r in field.side(DEFENSE):
            if not (isJob(r, 'RushPasser') and r.onTheLine):
                continue
            if r.engagedWith == a.slot:
                continue
            if r.engagedWith is None and r.slot not in called:
                continue
            gap = _field.distance(at(r.slot), a.pos)
            if gap <= ENGAGE_RADIUS * 4.0:
                near.append((r.slot != self.helping, gap, r))
        return min(near, key=lambda t: (t[0], t[1]))[2] if near else None

    def _helpSpot(self, a, field, at, qbPos, man):
        """Shoulder to shoulder with the man already on him: a body toward the passer from the rusher and
        a body across, on the helper's own side. Never behind him -- from the far side two blockers press
        straight at each other and pin the man instead of moving him (the run game's double measured it)."""
        if a.engagedWith == man.slot:
            return at(man.slot)                   # hands on: he anchors into the man, as a set blocker does
        # ⚠️ BESIDE THE TEAM-MATE, WHEREVER HE IS. Anchored on where the man IS, the helper stepped UP to
        # meet a rusher still coming and the rusher ran by him (traced: 1.6 yd/s forward, past him at
        # 0.69s). A double team is standing next to your man's blocker: he is already setting in the
        # man's lane, so the helper sets with him, a body across.
        mx, my = at(man.slot)
        owner = man.engagedWith or next((o for o, m in passProtection(getattr(field, 'field', field)).items()
                                         if m == man.slot and o != a.slot), None)
        lane = at(owner) if owner and field.get(owner) is not None else None
        nx, ny = qbPos[0] - mx, qbPos[1] - my
        n = max(1e-6, _m.hypot(nx, ny))
        nx, ny = nx / n, ny / n
        tx, ty = -ny, nx
        if tx * (a.x - mx) + ty * (a.y - my) < 0.0:
            tx, ty = -tx, -ty
        if lane is not None:
            return (min(lane[0] + tx * 2.0 * BODY_RADIUS, field.los + 0.5), lane[1] + ty * 2.0 * BODY_RADIUS)
        return (min(mx + nx * BODY_RADIUS * 1.3 + tx * 2.0 * BODY_RADIUS, field.los + 0.5),
                my + ny * BODY_RADIUS * 1.3 + ty * 2.0 * BODY_RADIUS)

    def intent(self, a, field) -> str:
        return 'anchor' if a.engagedWith else 'set'

    def facing(self, a, field, at):
        return protectorFacing(a, field, at)

    def _stillHis(self, a, r, field, at, qbPos) -> bool:
        """Is this rusher still the business of the man the call gave him to.

        ⚠️ A MAN A TEAMMATE IS CALLED ON IS CLAIMED -- the run game's rule (`assignedMen`), for the
        same reason. With the call made, the uncovered lineman still took the free rusher nearest
        him at the snap, which was his neighbour's man; contact decided who got him, and the
        neighbour then went looking for someone else, so the call never survived the first step.
        He helps once the rusher is PAST that blocker, or the blocker is tied up with somebody
        else -- both of which he can see.
        """
        call = passProtection(field)
        owner = next((o for o, m in call.items() if m == r.slot), None)
        if owner is None or owner == a.slot:
            return False
        # a teammate is known where he is: read him off the field, not out of this man's picture
        o = getattr(field, 'field', field).get(owner)
        if o is None or getattr(o, 'engagedWith', None) not in (None, r.slot):
            return False
        return _field.distance(at(r.slot), qbPos) >= _field.distance(at(owner), qbPos)

    def target(self, a, field, at):
        qb = field.get(self.protect)
        if qb is None:
            return None
        if self.laneY is None:
            self.laneY = a.y          # his own lane, remembered from the snap
        qbPos = at(self.protect)

        # ⚠️ THE CALL COMES FIRST. At the snap he takes the man the protection gives him, not
        # whoever is nearest the passer -- see `passProtection`.
        if not self.called:
            self.called = True
            self.committed = passProtection(field).get(a.slot)
        # Hold the man unless he is gone or somebody else has him.
        d = field.get(self.committed) if self.committed else None
        if d is None and self.committed and a.heldTarget is not None and PASS_KEEPS_AN_UNSEEN_MAN:
            # ⚠️ A MAN HE CANNOT SEE IS STILL HIS MAN (2026-09-29). A wide end drifted out of the tackle's
            # view as he kicked back, his picture no longer held him, and he dropped the man the call gave
            # him -- then helped inside on the guard's man while the end ran free: 26 of 29 pressures by a
            # never-blocked rusher were the left end against the left tackle. He keeps working to the spot
            # he last chose until he sees him again.
            return a.heldTarget
        if d is None or (d.engagedWith not in (None, a.slot)):
            # ⚠️ A LINEMAN DOES NOT CHASE A LINEBACKER. Committing to any free rusher sent
            # the uncovered tackle after a blitzer six yards away — measured, from y=4.5
            # to y=0.4 and back once the back took him. The second level is the back's
            # work; the line stays on the men it lines up against.
            free = [r for r in field.side(DEFENSE)
                    if isJob(r, 'RushPasser')
                    and r.onTheLine
                    and r.engagedWith in (None, a.slot)
                    and not self._stillHis(a, r, field, at, qbPos)]
            if not free:
                # ⚠️ NOBODY TO BLOCK MEANS HOLD YOUR LANE, NOT WALK TO THE PASSER. Falling
                # back on his LATERAL position sends an uncovered lineman to the middle of
                # the formation — measured, the tackle went from y=4.5 to y=0.0 in three
                # ticks, which is the edge of the pocket simply leaving. He sets where he
                # is and waits for work; a lineman with no man is help, not a spectator
                # and not a migrant.
                self.committed = None
                if PASS_DOUBLE_TEAMS:
                    man = self._helpOn(a, field, at)
                    if man is not None:
                        self.helping = man.slot
                        return self._helpSpot(a, field, at, qbPos, man)
                self.helping = None
                if self.laneY is None:
                    self.laneY = a.y
                return (min(a.x, field.los - 0.5), self.laneY)
            # ⚠️ THE THREAT NEAREST HIS OWN GROUND, NOT NEAREST THE PASSER -- the lesson
            # `ProtectPocket` already paid for. Measured from the passer every spare lineman
            # doubled the same interior man, and a rusher who beat the TACKLE was never the one
            # anyone went to (2026-09-25: the right tackle and the H-back both idle at 0.75s on
            # 100% of four-man rushes while the left tackle blocked alone).
            home = (min(a.x, field.los - 0.5), self.laneY)
            d = min(free, key=lambda r: _field.distance(at(r.slot), home))
            self.committed = d.slot
            self.helping = None                  # a man of his own comes before helping on somebody's

        tx, ty = blockSpot(a, d, at)
        if PASS_SET_RING and PASS_BLOCK_ANCHORS and a.engagedWith == d.slot:
            # ⚠️ WITH HIS HANDS ON HIM HE ANCHORS, HE DOES NOT RUN WITH HIM (2026-09-29). `blockSpot`
            # projects his man forward, which is how to MEET a man in space -- and a rusher running at
            # the passer projects deep, so an engaged centre aimed behind his own quarterback (-11.5
            # with the passer at -9) and backed up alongside the rusher at 6 yd/s: the pocket caved
            # in from the middle on 90% of pressures. Engaged, his reference is where the man IS, so
            # his aim is into the man's body and the contact law makes him hold his ground; he gives
            # it up only by losing the push.
            tx, ty = at(d.slot)
        # ⚠️ A FIXED STEP TOWARD THE PASSER, NOT A FRACTION OF THE WAY THERE. Taking 30%
        # of the distance on BOTH axes drags a blocker inside in proportion to how wide
        # his man is: measured, the tackle sat 2.0 yards inside the edge rusher he was
        # supposed to be blocking, which hands that rusher the whole outside. A lineman
        # mirrors his man and gives ground a body at a time, so the offset has to be a
        # DISTANCE — the same one whether his man is head-up or out at the numbers.
        dx, dy = qbPos[0] - tx, qbPos[1] - ty
        n = max(1e-6, (dx * dx + dy * dy) ** 0.5)
        step = BODY_RADIUS * 1.3
        edgeMan = abs(at(d.slot)[1]) > abs(a.y) + BODY_RADIUS
        if PASS_SET_RING:
            # ⚠️ THE RING IS CENTRED ON THE LAUNCH POINT, NOT ON WHERE THE PASSER IS NOW -- the rule
            # the backs already follow (`ProtectPocket`). Centred on the passer, a tackle only started
            # back once the passer had dropped, and at 1.0s stood on the line where a real one is 2.4
            # yards deep: the edge got past him 75% of the time, at 1.2s. The drop is the play call.
            drop = getattr(getattr(a, 'playCall', None), 'dropDepth', None)
            # ⚠️ A VERTICAL SET FOR THE MAN WITH AN EDGE RUSHER, A SHORT SET INSIDE (2026-09-29). Centred
            # on the passer where he is, a tackle facing a wide end on an under-centre drop stepped
            # FORWARD for the first 0.4s -- the passer was still 1.5 yards back -- and by the time he
            # turned the end was running 6 yd/s to his 3.7 and never met him: 52 of 82 free pressures
            # were the left end. A tackle whose man lines up outside him kicks straight back toward the
            # depth the passer is going to (NFL tackles 1.5 deep at 0.5s, 2.4 at 1.0s); the interior
            # sets short, around the passer where he is (centre 0.7 and 1.4), which is why launch-point
            # centring could not be applied to everyone.
            edgeMan = abs(at(d.slot)[1]) > abs(a.y) + BODY_RADIUS
            if drop is not None and (PASS_RING_ON_LAUNCH or (PASS_VERTICAL_SET and edgeMan)):
                qbPos = (min(qbPos[0], field.los - float(drop)), qbPos[1])
                dx, dy = qbPos[0] - tx, qbPos[1] - ty
                n = max(1e-6, (dx * dx + dy * dy) ** 0.5)
        # ⚠️ THE RING SETS HIM UP; ONCE HE HAS HIS MAN HE HOLDS WHERE HE MET HIM. Left in force after
        # contact, a lineman whose man had not yet reached the pocket's edge kept backing toward it
        # with the rusher on him -- the anchor above never got a say.
        settingUp = not (PASS_BLOCK_ANCHORS and a.engagedWith == d.slot)
        # ⚠️ A PASS SET GIVES GROUND, IT DOES NOT TAKE IT (2026-09-29, Film Room sacks). The ring is
        # centred on the passer, and from a pistol he is only four yards deep, so where the line to a
        # 3-technique crosses it lies ON the line of scrimmage -- in front of the guard, and inside him
        # because his man is shaded out. Held for his first look, that set stepped the guard up and in
        # while the 3-technique came upfield outside him: traced (1343), level at 0.9s, and 11 of the 21
        # sacks by a rusher who got past his man were dl2 past the left guard. He sets from where he
        # stands, backward; meeting his man is what the contact is for.
        setCap = a.x if PASS_SET_GIVES_GROUND else float('inf')
        if PASS_SET_RING and EDGE_SET_ON_HIS_LINE and drop is not None and self.laneY is not None:
            # ⚠️ AGAINST A MAN OUTSIDE HIM, A TACKLE KICKS STRAIGHT BACK AT HIS OWN WIDTH (2026-09-30, BDB 2023
            # edge paths). Real tackles stay within ~0.4 yards of their alignment width while retreating
            # 1.5 / 2.4 / 3.7 / 5.0 yards deep at 0.5 / 1.0 / 1.5 / 2.0s, and the end comes to them -- his
            # width falls 2.1 -> 0.7 as he bends toward the passer. Ours ran two yards OUT to stand in the
            # end's lane, met him head on and stalled the pair: the end covered 1.4 yards between 1.0 and
            # 2.0s against a real 3.6, and never got to bend. He holds the point where the end's line to
            # the launch point crosses his own lane, so he gives ground exactly as the end comes on and is
            # between them the whole way -- and he keeps to it with his hands on the man, riding him back
            # rather than anchoring, while the end is still outside him.
            ex, ey = at(d.slot)
            # ⚠️ OUTSIDE HIM MEANS NOT ACROSS FROM HIM AT ALL: more than a body's width wide of his lane, taken
            # where the man IS. A 3-technique shaded on a guard's outside shoulder is half a yard wide and IS
            # his man across; with the lead below he read as an edge, the guard kick-stepped at his own width
            # while the 3-technique came up the B gap, and that one matchup went 29 -> 78 pressures in 300.
            across = abs(ey - self.laneY) <= 2.0 * BODY_RADIUS
            # where the end WILL be when he next looks: he re-decides on his reaction, and a target read off
            # where the end is now left him a yard and a half behind an end running his arc at 5 yd/s --
            # the end crossed his lane BEHIND him at 1.35s and was past him without a block (traced, play 4)
            lead = max(0.0, getattr(a, 'reaction', 0.0))
            ex, ey = ex + getattr(d, 'vxs', 0.0) * lead, ey + getattr(d, 'vys', 0.0) * lead
            lane = self.laneY
            # (his lane strictly between the man and the passer: a centre's lane IS the passer's width)
            if (not across and abs(ey - lane) > BODY_RADIUS and abs(lane - qbPos[1]) > BODY_RADIUS
                    and (ey - lane) * (lane - qbPos[1]) > 0.0):
                share = (ey - lane) / (ey - qbPos[1])
                sx = ex + (qbPos[0] - ex) * share
                return (min(sx, a.x, field.los + 0.5), lane)
        if PASS_SET_RING and PASS_SET_RACE_TO_PATH and settingUp:
            spot = raceToHisPath(a, d, at, qbPos, edge=edgeMan)
            if spot is not None:
                return (min(spot[0], field.los + 0.5), spot[1])
        if PASS_SET_RING and TACKLE_MIRRORS_EDGE and settingUp and edgeMan:
            # ⚠️ A VERTICAL SET MIRRORS THE EDGE RUSHER: A BODY DEEPER THAN HIM, AT HIS WIDTH, A HALF-MAN
            # INSIDE (2026-09-29). Set on the line from the launch point to his man, a tackle facing a
            # wide end stepped back and INSIDE at the snap -- that line passes inside his own
            # alignment -- and the "cross his path" point then jumped behind the passer and to the far
            # side as the end turned: traced, the left end ran past a tackle who never touched him
            # (22 of 400 dropbacks). A tackle kicks back to stay in front of his man and keeps him on
            # his OUTSIDE shoulder, so the end has to go through him or round him, and his depth
            # follows the end's as the end comes upfield.
            rx, ry = at(d.slot)
            sgn = 1.0 if ry >= 0.0 else -1.0
            return (min(rx - 2.0 * BODY_RADIUS, field.los + 0.5), ry - sgn * BODY_RADIUS)
        if PASS_SET_RING and PASS_SET_ON_HIS_PATH and settingUp and n - step > POCKET_RING_YARDS:
            # ⚠️ HE MEETS HIS MAN ON THE PATH THE MAN IS RUNNING, WHERE IT CROSSES THE POCKET. Set on
            # the straight line from the passer to his man, a tackle stood INSIDE the arc an edge
            # rusher runs -- traced, he moved a yard inside while the end ran past his outside
            # shoulder to the passer's depth, and the edge won 57% of reps at 1.8s. A tackle kicks back
            # AND out, to be square in front of the rusher when he arrives. The path is the man's own
            # run (`pathOf`, the push his blocker gives him taken out), so before he is moving it is
            # simply the line to the passer.
            ux, uy = pathOf(d, qbPos[0], qbPos[1], blocker=a)
            rx, ry = tx - qbPos[0], ty - qbPos[1]
            b = rx * ux + ry * uy
            c = rx * rx + ry * ry - POCKET_RING_YARDS * POCKET_RING_YARDS
            disc = b * b - c
            if disc >= 0.0:
                t = -b - disc ** 0.5
                if t >= 0.0:
                    return (min(tx + ux * t, field.los + 0.5, setCap), ty + uy * t)
        if PASS_SET_RING and settingUp and n - step > POCKET_RING_YARDS:
            # ⚠️ PASS PROTECTION IS A RETREATING BLOCK: THE POCKET IS A RING AROUND THE PASSER, NOT A
            # WALL AT THE LINE (2026-09-29, Big Data Bowl 2023 tracking, 2,234 dropbacks). Every
            # lineman stepped TO his man at the snap and held the line of scrimmage while the passer
            # dropped seven yards behind him -- the edge rush became a stalemate at the line that
            # drifted outside, and the rusher ended FARTHER from the passer than he started (7.0 ->
            # 10.7 yards). Real linemen give ground with the drop: tackles, guards and center alike
            # stay ~4.5 yards from the passer the whole way, the tackles kicking back to 6.4 deep by
            # 3.0s. So while his man is still outside the pocket he sets on its edge, between that man
            # and the passer, and lets him come; once the man reaches it he is in his face as before.
            return (min(qbPos[0] - dx / n * POCKET_RING_YARDS, field.los + 0.5, setCap),
                    qbPos[1] - dy / n * POCKET_RING_YARDS)
        bx, by = tx + dx / n * step, ty + dy / n * step
        return (min(bx, field.los + 0.5), by)


# ⚠️ THE BACK TAKES THE MAN NOBODY HAS (owner, 2026-09-29: *"RB blitz pickup does seem weak. I often
# see the RB totally whiff on picking up blocks"*). His pickup took the free rusher nearest the
# passer within reach, and with pass blocks now engaging at contact the ends the TACKLES were set to
# read as free for the first second -- so the edge protector grabbed the tackle's end at the snap,
# the tackle had nobody, and the back leaned toward a lineman's man while the blitzing linebacker ran
# past him. Protection is a count: the line has the men the call gave it, and the back is there for
# the one left over.
BACK_TAKES_THE_FREE_MAN = True
INLINE_PROTECTORS_IN_CALL = True   # a tight end or H-back set on the line in protection is in the call (`_protectionCallFor`)


def claimedByTheLine(field, other: Optional[str] = None) -> set:
    """The rushers the protection call gave to a blocker who is still on them: not beaten by him, and
    not tied up with somebody else. A back leaves these to the line. `other` is the man asking: his
    own man is not somebody else's."""
    real = getattr(field, 'field', field)
    call = passProtection(real)
    beaten = getattr(real, '_beaten', {})
    clock = getattr(real, 'clock', 0.0)
    reengage = getattr(real, '_reengage', {})
    out = set()
    for owner, man in call.items():
        if owner == other:
            continue
        o = real.get(owner)
        if o is None or getattr(o, 'engagedWith', None) not in (None, man):
            continue
        if beaten.get((owner, man), 0.0) > 0.0 or clock < reengage.get((owner, man), -1.0):
            continue                                 # he has lost this man: the man is loose
        out.add(man)
    return out


def passProtection(field) -> Dict[str, str]:
    """The line's call at the snap: which down lineman each blocker takes.

    ⚠️ THE LINE SLIDES AWAY FROM THE EXTRA BLOCKER. With more linemen than down linemen somebody
    is uncovered, and which side he is left on is the whole protection -- the centre's call puts
    him where nobody else is helping. Every lineman used to take the free rusher nearest the
    PASSER, which left it to geometry: measured on four-man rushes, the line paired off
    left-to-right with the right tackle uncovered beside the H-back -- two spare blockers on one
    side and a left tackle alone on the other, the side 22-29% of reps were lost on by 2.5s.
    Paired in order across the front, with the uncovered men on the side the extra protectors
    are NOT on, each edge has help. Deterministic in the alignment, so every lineman makes the
    same call without having to be told it.

    ⚠️ ONE CALL, MADE ON THE REAL FIELD AND SHARED. Worked out from each lineman's own `Picture`
    it came out different for every man -- a tackle cannot see the far guard or the rusher over
    him -- so two linemen took the same rusher and one nobody. The centre makes it pre-snap
    against a front every man can see and says it out loud; it is cached on the field.
    """
    field = getattr(field, 'field', field)          # a Picture's field is the one the call is made on
    got = getattr(field, '_protectionCall', None)
    if got is not None:
        return got
    field._protectionCall = call = _protectionCallFor(field)
    return call


def _protectionCallFor(field) -> Dict[str, str]:
    line = [field.get(s) for s in OFFENSE_LINE if field.get(s) is not None]
    if INLINE_PROTECTORS_IN_CALL:
        # ⚠️ A TIGHT END OR H-BACK SET ON THE LINE IN PROTECTION IS PART OF THE COUNT (2026-09-29). The
        # call paired the five linemen with the front and left him out, so the wide end stayed the
        # TACKLE's -- who cannot reach a 9-technique in time -- while the man lined up right over that
        # end stood with nobody; the back's pickup used to paper over it by grabbing whoever was near.
        # On the line he is the outermost blocker, and the widest rusher is his.
        line += [m for m in field.side(OFFENSE)
                 if m.slot not in OFFENSE_LINE and abs(m.x - field.los) < INLINE_DEPTH
                 and isJob(m, 'ProtectPocket', 'PassBlock')]
    line = sorted(line, key=lambda m: m.y)
    # ⚠️ THE FRONT BY WHERE IT STANDS, NOT WHAT IT IS DOING (2026-09-26). A reading lineman is
    # attacking his gap at the snap, not yet a `RushPasser`, so reading jobs made the call empty --
    # and cached -- on every snap the defense read.
    front = sorted((d for d in field.side(DEFENSE) if getattr(d, 'onTheLine', False)
                    and (d.slot in DEFENSE_LINE or isJob(d, 'RushPasser'))
                    and not getattr(d, 'unblocked', False)),
                   key=lambda d: d.y)
    if not line or not front:
        return {}
    spare = len(line) - len(front)
    if spare > 0:
        extra = sum(_m.copysign(1.0, m.y) for m in field.side(OFFENSE)
                    if m.slot not in OFFENSE_LINE and abs(m.y) > 0.5
                    and isJob(m, 'ProtectPocket', 'PassBlock'))
        # ⚠️ THE UNCOVERED MAN IS WHOEVER LEAVES THE TIGHTEST PAIRING (2026-09-26). "The side the
        # extra blockers are not on" was the whole rule while all four rushers sat inside the
        # tackles, when every choice cost the same. With ends outside the tackles it slid the line
        # so a GUARD took the end lined up outside his own tackle. Each way of leaving `spare` men
        # out is paired in order and scored by lateral distance; the extra blockers' side only
        # breaks a tie, which is the case the old rule was written for.
        import itertools
        best = None
        for out in itertools.combinations(range(len(line)), spare):
            kept = [m for i, m in enumerate(line) if i not in out]
            cost = sum(abs(m.y - d.y) for m, d in zip(kept, front))
            lean = sum(line[i].y for i in out) * (1.0 if extra > 0 else -1.0 if extra < 0 else 0.0)
            key = (round(cost, 3), lean)
            if best is None or key < best[0]:
                best = (key, kept)
        line = best[1]
    return {m.slot: d.slot for m, d in zip(line, front)}


# ⚠️ THE POCKET'S SIZE: how far from the passer a pass blocker sets while his man is still outside it
# (`PassBlock.target`). Taken from the NFL tracking as a dimension of the structure -- the median
# lineman stays 4.2-4.7 yards from his quarterback at every moment of the dropback -- not fitted to
# any outcome.
PASS_SET_RING = True
# ⚠️ OFF: centred on the launch point, an interior lineman bolted back to it at a run (the centre
# 4.5 yards deep in the first second on a nine-yard drop) and the rusher who caught him carried the
# pair on backwards -- after the collision the two men's legs cancel and their shared momentum is
# never taken off. The NFL's ring follows the passer where he IS, which in shotgun is already 4.5 back.
PASS_RING_ON_LAUNCH = False
PASS_VERTICAL_SET = True 
# ⚠️ TRIED AND OFF (2026-09-29): mirroring the end's WIDTH drags the tackle outward, the end loops
# wider round him and the pair drifts to the sideline (end 3.5 outside the tackle's spot at 2.5s,
# never closing), while the gap the tackle left lets the interior through untouched -- 62 of 400
# pressures by inside rushers nobody blocked, against 5; sacks 4% -> 9%.
TACKLE_MIRRORS_EDGE = False
        # ...except for a blocker whose man lines up outside him: he sets to the launch point
PASS_BLOCK_ANCHORS = True        # an engaged pass blocker anchors on where his man is (`PassBlock.target`)
RUSH_MOVES = True                # a pass rusher sheds with a move each time he re-decides (`_rushMoveWins`)
# ⚠️ A REP IS LOST WHEN HIS SHOULDER IS PAST YOU, AND WITH MOVES ON NOTHING ELSE COULD LOSE ONE (2026-09-29).
# `_rushMoveWins` replaced the geometric shed, so the only way off a pass block was a won move -- and a
# rusher who worked round his man on his feet (the contact law resists along the normal and only rubs
# across it) stayed "engaged" with the blocker hanging on his back: measured, 72 of the 76 pressures by
# an engaged rusher had him BETWEEN his blocker and the passer, a median 1.2 yards past and 0.55 wide.
# Past is read along the line from the blocker to the passer, so an edge rusher still outside his
# tackle -- being ridden wide round the pocket -- is not past him; one who gets under and flattens is.
PASS_SHOULDER_PAST = True
# ⚠️ TRIED AND OFF (2026-09-29): right on the tape -- the guard no longer steps up into a 3-technique
# -- but sacks rose 11% -> 14%, because backing off on the pocket ring is its own mistake: the ring
# point sits ~3 yards deep on his man's path, so he retreats on a diagonal and is met from the side.
# The interior set wants to reach the man's path first, not the ring.
PASS_SET_GIVES_GROUND = False    # a pass set's spot is never in front of where he stands (`PassBlock.target`)
# ⚠️ A PASS BLOCKER SETS IN HIS MAN'S PATH, AT THE FIRST POINT OF IT HE CAN REACH FIRST (owner, Film Room
# 1343 and 1095: *"it just seems like the OL1 and OL2 dont make a decision on how to block. looks like
# OL2 gets in front of DL2 but doesnt seem to engage them"*). The set spot was a point on the pocket
# ring 3+ yards down the man's path, so the blocker retreated on a diagonal toward it and was never
# square in front of his man at his man's depth: traced, the guard hovered at arm's length (1.3 ->
# 1.1 yards against a reach of 1.2) while the 3-technique ran past his outside shoulder, and the
# tackle backed off 2.2 yards inside the end's line for a whole second until the end cut behind him.
# The ring stays as the fallback for a man he cannot beat to his own path.
PASS_SET_RACE_TO_PATH = True
# ⚠️ SET, NOT STILL SETTING, WHEN HE ARRIVES (2026-09-29). Raced on arrival time alone, the deepest spot he
# could beat his man to was one he reached at full speed, so a centre met a nose tackle while backpedalling at
# 2.6 yd/s and the collision carried the pair on toward the passer at ~3 yd/s for a second -- time for the
# rusher to work round him (traced: level with him at 1.9s, the helper behind the man by then). He has to be
# standing there: `timeToSetAt`, which charges the stop as well as the run.
PASS_SET_BEFORE_CONTACT = True
CONTACT_ONE_WAY = True           # an engaged man's drive AWAY from the other is his own (`resolveContact`)
EDGE_SET_ON_HIS_LINE = True      # against a man outside him a tackle kicks back at his own width (`PassBlock.target`)
PASS_KEEPS_AN_UNSEEN_MAN = True  # a pass blocker who loses sight of his man keeps his set (`PassBlock.target`)
# ⚠️ A DOUBLE TEAM IN PASS PROTECTION (owner, 2026-09-29: *"lets do the real double team"*). The NFL puts two
# blockers on 48% of interior rushers and 17% of edge rushers (BDB 2023, PFF's who-blocked-whom); the sim put
# two on nobody, because a pass block was strictly one on one and an uncovered lineman held his lane -- traced
# (1018), the right guard stood still all play beside a centre being driven back. An uncovered lineman with
# no free rusher to take now helps on the nearest team-mate's man (`PassBlock._helpOn`).
PASS_DOUBLE_TEAMS = True
# ⚠️ AND TWO BLOCKERS ON A MAN ARE ONE BODY AGAINST HIM (`resolveGroupContact`). The run game's double team
# was resolved as two separate contacts, and `resolveContact` braces the defender at his full leg force in
# each -- so his legs were counted twice and two blockers were no stronger than one.
DOUBLE_TEAM_ONE_BODY = True
# ...AND A MAN SPLITTING TWO BLOCKERS PRESSES ON BOTH (`_resolveSeams`): a field goal's interior rush.
SEAM_CONTACT = True
SEAM_WEDGE = True                # ...each along its own line: the wedge
SEAM_SPLIT = True                # ...and a man who wins his rep in a seam is through it
ARMS_ALWAYS_OUT = True           # part of a man's arms reaches whatever he is doing (`ARM_REACH_ALWAYS`)
GUN_TAKES_A_DROP = True          # a passer in the gun lands no shorter than a step behind the catch (`offenseJob`)
GUN_DROP_STEP_YARDS = 1.0        # one drop step: the called depths 3/5/7/9 are two steps a rung
RUSH_BEATEN_PER_REP = 0.042      # the NFL's (PFF) share of offensive-line reps beaten: the even-matchup scale
RUSH_REP_SECONDS = 2.0           # ...over a rep this long after contact (NFL contact ~0.8s, throw ~2.8s)
CONTACT_FOOTING = True           # a push fades with speed forward and brakes on grip backward (`_footing`)
BLOCK_IMPACT = True              # a block forming is a collision: closing speed shared by mass (`_collide`)
PASS_ENGAGE_AT_CONTACT = True   # ...and the block itself begins when they meet (`_pairTheLine`)
PASS_SET_ON_HIS_PATH = True     # ...and meets his man where the man's own path crosses the pocket
POCKET_RING_YARDS = 4.5
EDGE_SET_DEPTH = 1.5      # how far an edge protector kick-slides off the line before he holds
POCKET_HIP_YARDS = 1.5    # how far to his side of the passer a back sets
POCKET_EDGE_OUTSIDE = 1.6 * LINE_SPLIT # how far outside his tackle an edge protector sets (a gap's width)


@dataclass
class ProtectPocket(Objective):
    """Stay in front of the passer and block whoever arrives.

    ⚠️ A BACK DOES NOT CHASE A MAN (owner, 2026-09-01). The line blocks the rusher in its
    lane, which is an assignment; a back in protection is scanning — he holds a spot in
    front of the quarterback and takes on whatever comes free. Given a man to commit to he
    left the pocket to go and find him, which is both wrong and self-defeating, since the
    hole he vacates is the one the next rusher uses.

    He leans toward the nearest threat rather than running at it, so he meets a blitz a
    beat early without abandoning the spot he is there to hold.
    """
    protect: str = 'qb'
    depth: float = 1.6
    lean: float = 0.45
    maxDrift: float = 3.2
    # ⚠️ EACH PROTECTOR HAS HIS OWN GROUND (owner, 2026-09-24: *"all the pass protection blockers
    # that are not lineman seem to immediately rush to the QB and crowd around the QBs position
    # instead of posting up near the QB to block rushers"*). They all aimed at ONE point -- 1.6
    # yards in front of the passer, on his line -- so the back, the H-back and a tight end kept in
    # converged on it: by 2.0s they stood 0.34 yards off the passer's line and 1.07 from each
    # other, engaged on 4% of looks. Where he lined up says where he protects: a man ON THE LINE
    # sets on his edge like an extra tackle; a back sets on the passer's hip, to his own side.
    laneY: Optional[float] = None
    edge: Optional[bool] = None
    side: Optional[float] = None

    def intent(self, a, field) -> str:
        return 'anchor' if a.engagedWith else 'protect'

    def facing(self, a, field, at):
        return protectorFacing(a, field, at)

    def _home(self, a, field, qx, qy, at):
        """The ground he holds: his edge if he lined up on the line, the passer's hip if not."""
        if self.laneY is None:
            self.laneY = a.y
            self.edge = abs(a.x - field.los) < INLINE_DEPTH
        if self.edge:
            # ⚠️ HE SETS WITH HIS TACKLE, NOT ON A SPOT. The pocket gives ground as the line does,
            # and a man holding a fixed yard off the line is soon six yards wide and four in
            # front of a passer who has dropped -- out of the pocket entirely (measured: sacks
            # 1.8% -> 7.8% when edge protectors stood there). He takes the tackle's depth and
            # the corner just outside him, so the edge of the pocket moves with the pocket.
            line = [m for m in field.side(OFFENSE) if m.slot in OFFENSE_LINE]
            if line:
                t = min(line, key=lambda m: abs(m.y - self.laneY))
                tx, ty = at(t.slot)
                out = 1.0 if self.laneY >= ty else -1.0
                return (min(tx, field.los - EDGE_SET_DEPTH), ty + out * POCKET_EDGE_OUTSIDE)
            return (field.los - EDGE_SET_DEPTH, self.laneY)
        if self.side is None:
            # ⚠️ A BACK CHECKS THE SIDE WITHOUT HELP. Set to the side he aligned on, he stood on
            # the same hip as the H-back's edge, the other side of the pocket had nobody, and the
            # sacks came from there (the left three-technique 21 of 37, the free linebacker 7).
            # The protection call sends him to the side the extra blocker is not on; his
            # alignment only breaks a tie.
            mine = self.laneY - qy
            count = {1.0: 0, -1.0: 0}
            for m in field.side(OFFENSE):
                if m.slot == a.slot or m.slot in OFFENSE_LINE or not isJob(m, 'ProtectPocket'):
                    continue
                count[1.0 if at(m.slot)[1] >= qy else -1.0] += 1
            if count[1.0] != count[-1.0]:
                self.side = 1.0 if count[1.0] < count[-1.0] else -1.0
            else:
                self.side = (1.0 if mine >= 0.0 else -1.0) if abs(mine) >= 0.5 else 1.0
        return (min(qx + self.depth, field.los - 0.3), qy + self.side * POCKET_HIP_YARDS)

    def target(self, a, field, at):
        qb = field.get(self.protect)
        if qb is None:
            return None
        qx, qy = at(self.protect)
        # ⚠️ HE SETS UP WHERE THE PASSER IS GOING, NOT WHERE HE IS. Targets are read off a
        # frozen snapshot, so on the first tick the quarterback has not dropped yet — the
        # back aimed at the pre-snap spot, walked UP to the line while the passer went
        # back, and the two swapped places. He then spent the play three to four yards in
        # front of the man he is protecting, which is how a lineman who beats his block
        # walks in behind him. A back knows the drop depth: it is the play call.
        # ⚠️ HE KNOWS THE DROP BECAUSE IT IS THE PLAY, not because he looked at the passer.
        # This read `qb.objective.depth` -- one player reaching into another's head for a
        # number that was in the huddle call all along.
        drop = getattr(getattr(a, 'playCall', None), 'dropDepth', None)
        if drop is not None:
            qx = min(qx, field.los - float(drop))
        spot = self._home(a, field, qx, qy, at)
        # ⚠️ ONCE HE HAS A MAN, HE BLOCKS THAT MAN. Holding a SPOT is what protection looks
        # like while contact pins a pair in place; with the pair free to move it is a back
        # standing on his landmark while the rusher he is engaged with walks around him,
        # because nothing in this target ever mentions the man. He interposes like the line
        # does -- between his man and the passer -- and gives ground from there.
        if BLOCK_AS_IMPEDIMENT and a.engagedWith:
            mine = field.get(a.engagedWith)
            if mine is not None:
                mx, my = blockSpot(a, mine, at)
                dx, dy = qx - mx, qy - my
                n = max(1e-6, (dx * dx + dy * dy) ** 0.5)
                step = BODY_RADIUS * 1.3
                return (min(mx + dx / n * step, field.los - 0.3), my + dy / n * step)
        # ⚠️ HE WAITS FOR THEM TO COME TO HIM. Leaning toward any free rusher meant
        # stepping up to meet a blitzer who had not yet crossed the line — reported from
        # the viewer as the back engaging a linebacker who was still behind his own front.
        # A back in protection sets in the pocket and takes on whoever ARRIVES; going out
        # to find them is how the pocket gets a hole in it.
        claimed = claimedByTheLine(field, a.slot) if BACK_TAKES_THE_FREE_MAN else set()
        mineByCall = passProtection(field).get(a.slot) if INLINE_PROTECTORS_IN_CALL else None
        if mineByCall is not None:
            man = field.get(mineByCall)
            if man is not None and man.engagedWith in (None, a.slot):
                # he is in the count: he sets to his man the way the line does
                mx, my = blockSpot(a, man, at)
                dx, dy = qx - mx, qy - my
                n = max(1e-6, (dx * dx + dy * dy) ** 0.5)
                step = BODY_RADIUS * 1.3
                return (min(mx + dx / n * step, field.los - 0.3), my + dy / n * step)
        free = [r for r in field.side(DEFENSE)
                if isJob(r, 'RushPasser') and r.engagedWith is None and r.slot not in claimed
                and r.x <= field.los + PENETRATION_DEPTH]
        if not free:
            return spot
        # ⚠️ THE THREAT NEAREST HIS OWN GROUND, NOT NEAREST THE PASSER. Measured from the passer,
        # every protector picked the same man and went for him together.
        near = min(free, key=lambda r: _field.distance(at(r.slot), spot))
        tx, ty = at(near.slot)
        # ⚠️ HE LEANS, HE DOES NOT LEAVE. Leaning in DEPTH as hard as laterally put him
        # 3.7 yards in front of the passer when his spot is 1.6 — reported as the back
        # wandering off and letting a lineman who beat his man walk in behind him. Stepping
        # UP to meet a rusher is a foot or two; the yards he gives up doing it are the ones
        # the next rusher uses.
        # ⚠️ He steps UP to meet a rusher, and `maxDrift` below is what stops that becoming
        # a wander. Damping the depth lean instead left him too deep to reach a blitzer at
        # all — the back stopped picking one up entirely, which a suite caught.
        want = (spot[0] + (tx - spot[0]) * self.lean,
                spot[1] + (ty - spot[1]) * self.lean)
        # ⚠️ AND HE STAYS IN THE POCKET. A cap on how far the lean can carry him from the
        # passer is what makes "protect the pocket" mean a place rather than a preference:
        # without it a threat wide of the formation drags him out of the picture entirely.
        # the lean is capped from HIS ground, so he meets a man near his post rather than leaving it
        dx, dy = want[0] - spot[0], want[1] - spot[1]
        gap = (dx * dx + dy * dy) ** 0.5
        if gap > self.maxDrift:
            k = self.maxDrift / gap
            want = (spot[0] + dx * k, spot[1] + dy * k)
        return (min(want[0], field.los - 0.3), want[1])


# ⚠️ THE BACK WAS NEVER A RECEIVER, and that is most of why a covered read ended in a forced
# throw or a throwaway (2026-09-25). Every play in `passPlayBook` sets `rb: None`, so he stayed in
# on every dropback, and a passer whose two or three reads were covered had no outlet at all --
# measured on real rosters, 30% of throws were forced and 11% of dropbacks thrown away against a
# real ~3.5%. A back in pass protection is taught to CHECK-RELEASE: block the man who comes, and if
# nobody does, get out into the flat as the checkdown.
CHECK_RELEASE_WIDTH = 2.5        # yards outside the tackle he releases through


@dataclass
class CheckRelease(Objective):
    """Protect until the rush has shown, then release to the flat if nobody came.

    ⚠️ THE ORDER OF HIS JOBS IS FIXED, AND IT IS THE WHOLE TECHNIQUE. He blocks first: a free man
    at the passer is worse than an outlet nobody threw to. He releases only once he has had a
    reaction to see the rush and every rusher he can see is picked up or has not crossed; once he
    has put his hands on a man he stays in for the play, and once he has left he does not come
    back -- a back halfway between the two is neither.
    """
    route: str = 'checkdown'
    protect: Optional[Objective] = None
    runner: Optional[Objective] = None
    current: Optional[Objective] = None
    released: bool = False
    committed: bool = False

    def __post_init__(self):
        if self.protect is None:
            self.protect = ProtectPocket()
        self.current = self.protect

    def _needed(self, a, field) -> bool:
        """Is there a man coming that he is here to pick up -- as he sees it."""
        for r in field.side(DEFENSE):
            if (isJob(r, 'RushPasser') and getattr(r, 'engagedWith', None) is None
                    and r.x <= field.los + PENETRATION_DEPTH):
                return True
        return False

    def _passerSet(self, a, field) -> bool:
        """Has the passer hit the top of his drop -- the moment a back's blitz read ends.

        ⚠️ RELEASING AS SOON AS THE BLOCKS FORMED PUT HIM IN THE FLAT BEFORE THE FIRST READ. He
        left at a median 0.44s, stood there from ~1.2s while the passer did not reach his first
        read until ~1.75s, and was gone for the late rusher shedding at ~2.4s: pressure-to-sack
        went 0.17 -> 0.26. A back checks his blitz keys THROUGH the drop and releases off it,
        which makes him the late read he is meant to be. He knows the depth: it is the call.
        """
        qb = field.get('qb')
        if qb is None:
            return True
        drop = getattr(getattr(a, 'playCall', None), 'dropDepth', None)
        if drop is None:
            return True
        return qb.x <= field.los - float(drop) + 0.5

    def _live(self, a, field):
        if not self.released and not self.committed:
            if a.engagedWith:
                self.committed = True
            elif (field.clock + 1e-9 >= reactionOf(getattr(a, 'instinct', 80.0))
                  and self._passerSet(a, field) and not self._needed(a, field)):
                self.released = True
                box = max(abs(OFFENSE_ALIGNMENT[s][1]) for s in OFFENSE_LINE)
                side = self.protect.side
                if side is None:
                    qb = field.get('qb')
                    side = 1.0 if qb is None or a.y >= qb.y else -1.0
                self.runner = RunRoute(route=self.route,
                                       stemY=side * (box + BODY_RADIUS + CHECK_RELEASE_WIDTH))
        self.current = self.runner if self.released else self.protect
        return self.current

    def intent(self, a, field) -> str:
        # ⚠️ A REPORT, NOT A READ: asking what he is doing must not advance his read. This called
        # `_live` against whatever field it was handed, so the viewer's tape -- asking every step,
        # on the REAL field -- made recorded defenders read the true play on its schedule, and a
        # taped play came out different from the same seed untaped (run 1008: 4.48 against 5.52).
        return (self.current or self.protect).intent(a, field)

    def target(self, a, field, at):
        return self._live(a, field).target(a, field, at)

    def facing(self, a, field, at):
        return self._live(a, field).facing(a, field, at)

    def look(self, a, field, at):
        """Where the job he is actually doing wants his eyes (`Actor.lookWant`)."""
        live = self.current if hasattr(self, 'current') and self.current is not None else liveObjective(a)
        f = getattr(live, 'look', None) if live is not None and live is not self else None
        return f(a, field, at) if f is not None else None

    def arrive(self, a, field) -> bool:
        live = self._live(a, field)
        return live.arrive(a, field) if hasattr(live, 'arrive') else True

    def pace(self, a, field):
        live = self._live(a, field)
        return live.pace(a, field) if hasattr(live, 'pace') else None


def routeAround(a, field, at, goal, blockingJobs=('PassBlock', 'ProtectPocket', 'RunBlock',
                                                  'LeadBlock'), lane=None):
    """Where to aim so the man in front of him is gone round, not run into. The one route.

    ⚠️ IN THE WAY IS NOT UNBEATABLE, AND THIS IS WHAT MAKES THAT TRUE (owner, 2026-09-13: *"in
    the way shouldnt mean unbeatable. the defender needs to find a route around. thats where
    steering and pathing comes into play"*). A block breaks only once he stops pressing INTO his
    blocker (`_shedEngagements`), and he stops only by working round him -- which the pass rush
    could do and nobody else could. A pursuing corner aimed straight through the receiver
    stalking him at the ball, so he pressed into him for the whole play: measured over 800 runs
    the corner was still blocked when the back went past him **321 times out of 324** (owner,
    2026-09-24, *"corner block length"*). Now every defender going for somebody bends round
    whoever stands on his line.

    ⚠️ BEND THE APPROACH, DO NOT AIM BESIDE THE BODY. Steering at a point offset from the blocker
    sends him sideways and sometimes backwards -- measured, the end ran from x=+2.2 to x=-1.8
    while the passer sat at -5.0, going wider and further away every tick because each new tick
    re-offset from a body he had already passed. Offsetting the GOAL keeps every step a step
    toward it, and the bend straightens out on its own as he clears traffic.
    """
    gx, gy = goal
    ax, ay = a.pos
    blockers = [b for b in field.actors.values()
                if b.slot != a.slot and b.side == OFFENSE
                and (isJob(b, *blockingJobs) or b.engagedWith is not None)]
    if not blockers:
        return goal
    dx, dy = gx - ax, gy - ay
    dist = max(1e-6, (dx * dx + dy * dy) ** 0.5)
    ux, uy = dx / dist, dy / dist
    inTheWay = []
    for b in blockers:
        bx, by = at(b.slot)
        along = (bx - ax) * ux + (by - ay) * uy
        if along <= 0 or along > dist:
            continue
        lateral = abs(-(bx - ax) * uy + (by - ay) * ux)
        if lateral < BODY_RADIUS * 2:
            inTheWay.append((along, bx, by))
    if not inTheWay:
        return goal
    inTheWay.sort()
    _along, bx, by = inTheWay[0]
    lateralOf = lambda pt: -(pt[0] - ax) * uy + (pt[1] - ay) * ux
    here = lateralOf((bx, by))
    room = {}
    for sign in (-1.0, 1.0):
        want = here + sign * BODY_RADIUS * 2.4
        room[sign] = min(abs(lateralOf(at(b.slot)) - want) for b in blockers)
    side = max(room, key=room.get)
    if lane is not None:
        # ⚠️ A MAN WITH A GAP GOES ROUND ON HIS GAP'S SIDE (2026-09-26). By room alone an end in the
        # C gap went round his tackle's INSIDE whenever an H-back stood outside -- the extra
        # blocker is there precisely to wall off the edge, so the lane was given up to the one
        # man it exists to beat.
        toLane = lateralOf((ax, lane)) - here
        if abs(toLane) > 1e-6:
            side = 1.0 if toLane > 0 else -1.0
    bend = (here + side * BODY_RADIUS * 2.4)
    return (gx - uy * bend * 0.9, gy + ux * bend * 0.9)


@dataclass
class RushPasser(Objective):
    """Get to the passer, around whatever is in the way.

    ⚠️ THE PATH IS OBSTRUCTED BY THE LINE, AND THAT IS WHERE THE ARC COMES FROM. A rusher
    who beelines at the passer covers about 6.5 yards on a five-step drop and arrives in
    1.5 seconds, every play — `rush.py` prices the same rush at 14.1 yards precisely
    because a real one cannot go straight. Steering around the bodies makes that detour a
    consequence of where the line ends up rather than a constant nobody can see.

    ⚠️ AND IT MAKES THE PUSH MATTER (owner, 2026-09-01). The line of scrimmage is not a
    line, it is wherever the engaged pairs have been shoved to. A defensive front winning
    its blocks drags those bodies backward, which opens lanes BEHIND them for the end and
    the linebacker; a front being driven off the ball leaves them downfield and the second
    level has to run much further around. Nobody scripts either case.
    """
    at_: str = 'qb'
    laneY: Optional[float] = None            # the gap he rushes through, when he owns one
    def desire(self, a, pic) -> str:
        """Keep working the block, or give up on the sack and get a hand in the throw.

        ⚠️ HANDS UP IS WHAT A RUSHER DOES WHEN HE HAS LOST, NOT WON (owner, 2026-09-09:
        *"hands up is usually when they can't get to the QB through their block and they're
        just trying to disrupt the pass"*). A first reading of this had it backwards -- a man
        who has BEATEN his blocker keeps rushing, because he is about to get there. The one
        who converts to disruption is the one the block is holding.

        ⚠️ `engagedSeconds` IS THE STALEMATE CLOCK AND IT ALREADY EXISTS. A block that has held
        for several ticks is a rush that is not going to arrive.

        ⚠️ IT MUST COST HIM THE RUSH, or every lineman does it every snap. Wanting `hands` is
        wanting to STOP pressing toward the passer, so against a quarterback who holds the ball
        he has spent the down.

        ⚠️ AND `instinct` DECIDES, not power -- reading that the ball is about to come out is
        the skill. Whether he could beat the block is a contest he has already lost by the time
        this is asked.
        """
        if getattr(a, 'engagedWith', None) is None:
            return 'rush'
        held = float(getattr(a, 'engagedSeconds', 0.0))
        if held < RUSH_HANDS_MIN_SECONDS:
            return 'rush'
        sharp = max(0.0, min(1.0, (float(getattr(a, 'instinct', 80.0)) - 60.0) / 40.0))
        want = (RUSH_HANDS_BASE + RUSH_HANDS_PER_SECOND * (held - RUSH_HANDS_MIN_SECONDS)
                + RUSH_HANDS_INSTINCT * sharp)
        return 'hands' if want >= 0.5 else 'rush'

    def intent(self, a, field) -> str:
        # ⚠️ ONE DEFINITION WITH `target`. This file has already paid for `intent` and
        # `target` testing the ball differently -- the feed narrated one thing while the
        # movement did another -- and `test_one_carrier` caught it recurring right here.
        if field.ball is not None:
            return 'chase'
        if a.engagedWith:
            return 'engaged'
        return 'shed' if a.shedding > 0.0 else 'rush'

    def target(self, a, field, at):
        # ⚠️ ONCE IT IS OUT OF HIS HANDS THERE IS NOTHING LEFT TO RUSH (owner, 2026-09-06:
        # *"if the ball is out of the QB's hands then players need to try to converge on
        # it"*). Measured over 45,084 defender-ticks with a ball in the air, dl1-4 AND the
        # linebacker were `RushPasser` on **every one of them** -- five men sprinting at a
        # quarterback who had already thrown it, for the whole flight. That is most of the
        # reason a receiver who beat his corner had nobody left: the pursuit had not started.
        chase = chaseBall(a, field)
        if chase is not None:
            return chase
        qb = field.get(self.at_)
        if qb is None:
            return None
        qx, qy = at(self.at_)
        # ⚠️ HE RUSHES HIS LANE, NOT THE MAN (owner, 2026-09-26). Every rusher aimed at the passer
        # from the snap, so four men converged on one spot and the outside was nobody's -- which is
        # also how a quarterback gets out. He works up his gap to the passer's depth and closes on
        # him as he gets there; an end in a C gap therefore keeps contain by construction.
        if self.laneY is not None:
            span = max(1.0, field.los - qx)
            w = max(0.0, min(1.0, 1.0 - (a.x - qx) / span))
            qy = self.laneY + (qy - self.laneY) * w
        return routeAround(a, field, at, (qx, qy), ('PassBlock', 'ProtectPocket'), lane=self.laneY)


TRACK_ERROR = 0.87               # yards of misread per second of flight still to come
TRACK_FLOOR = 0.10               # ...and what is left at the catch point


def perceivedArrival(a, b, sight: float) -> Tuple[float, float]:
    """Where this player THINKS the ball is coming down.

    ⚠️ TRACKING WAS CLAIRVOYANT AND IT MADE `accuracy` INERT A SECOND TIME. Handed the true
    landing spot the instant the ball left the hand, a receiver ran straight to it and arrived
    exactly on it -- measured, his distance from the ball at arrival was **0.00 yards at the
    median**, so a throw three yards off the mark was caught as cleanly as one on the numbers
    and the fix for the first version of this bug had quietly recreated it.

    ⚠️ A BALL IS READ IN FLIGHT, AND THE READ IMPROVES AS IT COMES DOWN. The error is
    proportional to the time still to come, so a bomb starts as a guess and resolves late while
    a slant is read immediately -- which is also what makes deep balls genuinely harder and
    gives `vision` a job on the receiving end, where it previously had none.
    """
    err = TRACK_FLOOR + max(0.0, b.seconds) * TRACK_ERROR * (1.0 - 0.75 * sight)
    if err <= TRACK_FLOOR:
        return b.at
    # ⚠️ DETERMINISTIC PER PLAYER PER BALL, NOT A FRESH DRAW EACH TICK. A re-rolled error is a
    # jitter he chases in circles; a real misread is a WRONG PICTURE that he corrects as the
    # ball falls, which is one direction converging on the truth.
    #
    # ⚠️ AND NOT `hash()`, WHICH IS SALTED PER PROCESS. Python randomises string hashing unless
    # `PYTHONHASHSEED` is set, so the first version of this made the same play resolve
    # differently on every run -- reproducibility is load-bearing here for exactly the reason
    # `trajectory.py` records: a replay must not re-simulate, and a fit cannot measure a moving
    # target. `zlib.crc32` is stable across processes and versions.
    h = (_crc32(f'{a.slot}|{b.frm}|{b.to}|{b.at[0]:.2f}'.encode()) % 1000) / 1000.0
    ang = h * 6.283185307
    return (b.at[0] + err * _m.cos(ang), b.at[1] + err * _m.sin(ang))


def chaseBall(a, field):
    """The ball is out and it is not his to play -- so run at where it is coming down.

    ⚠️ NOBODY CONVERGED UNTIL THE CATCH (owner, 2026-09-06: *"the safety should be converging
    on the ball, and then the other corner, and even the linebacker should be giving chase as
    soon as the ball is out"*). `playTheBall` answers a different question -- CAN I GET THERE
    TO PLAY IT -- and returns None for everyone who cannot, so eight defenders kept running
    their coverage while the ball was in the air and only started for the catch point once it
    had been caught. A flight is one to two and a half seconds and a defender covers nine to
    twenty-two yards in that, so standing still through it is most of the reason a receiver who
    beat his man had nobody left.

    ⚠️ THE BALL CAN ONLY GO TO ONE MAN, which is what makes leaving your own coverage correct
    the moment it is thrown. Before that it is not.

    ⚠️ AND IT IS THE SAME PERCEIVED POINT EVERYBODY ELSE USES, so a defender who reads it badly
    converges badly -- `vision` decides how good the angle is, not whether he takes one.
    """
    b = field.ball
    if b is None or b.seconds <= 0.0:
        return None
    sight = max(0.0, min(1.0, (float(getattr(a, 'vision', 80.0)) - 60.0) / 40.0))
    at = perceivedArrival(a, b, sight)
    if CONVERGE_ON_THE_PATH:
        cut = cutOffAfterCatch(a, field, b, at)
        if cut is not None:
            return cut
    return at


def cutOffAfterCatch(a, field, b, at):
    """Where a defender converging on a throw should run: his angle on the receiver's path AFTER the
    catch -- the receiver reaches the landing spot and keeps going the way he is going.

    ⚠️ THE LANDING SPOT IS WHERE THE RECEIVER WAS (owner, 2026-09-27, play 1009: *"the safety's aim
    point is directly at the receivers current position, when they should be trying to contain and
    aiming to a point in front of the receiver to cut them off"*). `chaseBall` ran every man who
    could not play the ball at the spot it was coming down, so a safety five yards in front of the
    catch came back downhill at 7 yd/s onto it, arrived where the catch had been, and turned to
    chase a receiver already past him. A receiver settled on a hitch or a curl has no path beyond
    the spot, so for him this IS the spot.
    """
    r = field.get(b.to) if hasattr(field, 'get') else None
    if r is None:
        return None
    # ⚠️ THE DECISION IS MADE IN FLIGHT (owner, 2026-09-27: *"can I make this tackle at the point of
    # catch, or am I too far and need to point myself at a cut off point more upfield"*). If he can
    # be at the landing spot when the ball is, he goes there and meets the catch.
    if timeToCover(judgedSelf(a), _field.distance(a.pos, at)) <= b.seconds:
        return at
    import types as _types
    # a stand-in who is at the landing spot when the ball is, running on at the receiver's velocity
    ghost = _types.SimpleNamespace(slot=r.slot, x=at[0] - r.vxs * b.seconds,
                                   y=at[1] - r.vys * b.seconds, vxs=r.vxs, vys=r.vys)
    spot = pursuitSpot(a, ghost, field)
    # ...and a cut-off is never short of the catch: nobody tackles him before he has the ball
    if (spot[0] - at[0]) * r.vxs + (spot[1] - at[1]) * r.vys < 0.0:
        return at
    return spot


def playTheBall(a, field, mine=False):
    """Where this player goes when a ball is up, or None. The one definition everybody uses.

    ⚠️ THE RECEIVER, THE CORNER, THE SAFETY AND THE ZONE DEFENDER ALL DO THE SAME THING (owner,
    2026-09-06). Once the ball is in the air and a man sees it, his objective becomes playing
    it -- he routes to a point where it can be caught or knocked down. Building that separately
    for each role is how the receiver ended up with a target override bolted on by the caller
    while the corner had a phase on his objective, two mechanisms for one behaviour.

    ⚠️ ONLY THE COVERING CORNER COULD PLAY THE BALL, so the contest was dead: the receiver
    homed on the arrival point and nobody else did, which put completions at 78% and
    interceptions at 0.01%. A safety over the top and a zone defender with the throw in front
    of him both break on it -- that is most of what those jobs ARE.

    `mine` is for the man the ball is thrown to: he plays it wherever it is, because it is his.
    Everyone else has to be able to GET there, which is what makes hang time a defender's
    currency and a bomb genuinely risky.
    """
    b = field.ball
    if b is None or b.seconds <= 0.0:
        return None
    sight = max(0.0, min(1.0, (float(getattr(a, 'vision', 80.0)) - 60.0) / 40.0))
    at = perceivedArrival(a, b, sight)
    if mine:
        return at
    reach = _field.yardsPerSecond(a.speed) * b.seconds * BALL_BREAK_REACH
    if _field.distance(a.pos, at) > reach:
        return None
    if sight < BALL_BREAK_SIGHT:
        return None
    # ⚠️ ARRIVING AFTER THE BALL IS ARRIVING WHERE THE RECEIVER WAS (owner, 2026-09-27, play 1009).
    # He broke on the landing spot whenever it was roughly within reach, so a safety five yards in
    # front of the catch came back downhill at 7 yd/s onto the spot -- and the receiver caught it
    # and ran past the place he was aiming. A man who can beat the ball there contests it; one who
    # cannot plays the man, and takes his angle to cut him off after the catch.
    if PLAY_MAN_WHEN_LATE and timeToCover(judgedSelf(a), _field.distance(a.pos, at)) > b.seconds:
        cut = cutOffAfterCatch(a, field, b, at)
        if cut is not None:
            return cut
    return at


@dataclass
class CoverZone(Objective):
    """Hold an area, and play the man once he is in it.

    ⚠️ ZONE WAS THE OTHER HALF OF COVERAGE THAT WAS NOT AN OBJECTIVE. Like man, it lived as
    `a.assignment` with `a.objective = None` and a fallback branch in `_defaultTarget` -- no
    class, no state, nothing remembered. Every actor has an objective now.

    ⚠️ AND IT IS THE ONE ASSIGNMENT WITH A REAL PHASE CHANGE, which is why it wants state
    rather than a lookup: a zone is a PLACE until somebody enters it and a PERSON afterwards,
    and `entered` is the difference. A defender who re-derives that every tick flickers between
    the two whenever a receiver crosses his boundary.
    """
    zone: Optional['Zone'] = None
    entered: Optional[str] = None

    def intent(self, a, field) -> str:
        if playTheBall(a, field) is not None:
            return 'break'
        return 'carry' if self.entered else 'hold'

    def facing(self, a, field, at):
        """⚠️ EYES ON THE PASSER WHILE HE HOLDS -- that is what playing zone looks like, and
        it is why a zone defender is slower to react to a break than a man defender is. Once
        somebody is in his area he plays the man and his hips follow his feet."""
        if self.entered:
            return None
        qb = field.get('qb')
        if qb is None:
            return None
        dx, dy = qb.x - a.x, qb.y - a.y
        n = (dx * dx + dy * dy) ** 0.5
        return (dx / n, dy / n) if n > 1e-6 else None

    def target(self, a, field, at):
        onBall = playTheBall(a, field)
        if onBall is not None:
            return onBall
        chase = chaseBall(a, field)
        if chase is not None:
            return chase
        z = self.zone
        if z is None:
            return None
        # ⚠️ HE BREAKS ON THE PASSER'S EYES: a stare he reads at a man near his area is where the ball
        # is going, so he jumps him instead of waiting for the throw (`readsTheEyes`).
        eyed = readsTheEyes(a, field)
        if eyed is not None:
            e = field.get(eyed)
            if e is not None and _field.distance(at(eyed), (z.x, z.y)) <= z.radius * EYES_ZONE_REACH:
                self.entered = eyed
                ex, ey = at(eyed)
                return (ex + e.vx, ey + e.vy)
        threats = [t for t in field.side(OFFENSE) if z.contains(at(t.slot))]
        if not threats:
            self.entered = None
            return z.landmark
        deepest = max(threats, key=lambda t: at(t.slot)[0])
        self.entered = deepest.slot
        dx, dy = at(deepest.slot)
        return (dx + deepest.vx, dy + deepest.vy)


@dataclass
class DeepHelp(Objective):
    """The last line: play over the top of whoever is most dangerous.

    ⚠️ A SINGLE-HIGH SAFETY READS AND SLIDES, HE DOES NOT STAND ON THE HASH. Held at the
    middle of the field he covers the middle and nothing else, and this league fields ONE
    deep defender across 53 yards. Measured: a slant caught at y=-14 left him 14 yards away
    laterally with the corner beaten, so 8.1% of ALL completions ran untouched to the end
    zone — every one of them gaining the whole field, because once nobody is in front there
    is nothing in the model that ever catches a carrier. Those runs carried 81% of the
    league's yards after the catch.

    ⚠️ HE SLIDES, HE DOES NOT COVER. `LEAN` is deliberately partial: a safety who tracks a
    receiver perfectly is a second corner, and then a deep ball is uncatchable rather than
    contested. He takes an angle that keeps him between the deepest threat and the goal.
    """
    depth: float = 16.0
    lean: float = 0.55
    # ⚠️ TWO DEEP SPLIT THE FIELD. `None` is the single-high safety, who slides to the deepest
    # threat anywhere; with two, each owns the half he aligned over (+1 / -1) and slides within
    # it, so the pair do not both chase the same post and leave the other half empty.
    half: Optional[float] = None
    # ⚠️ A DEEP ZONE IS A LANE, NOT ALWAYS A HALF (2026-09-28, NFL coverages): Cover 3 splits the deep
    # field in thirds and quarters in four, so a corner can play deep help too. `laneY` is the centre
    # of the lane he owns across the field and `laneWidth` how wide it is; set, they replace `half`.
    laneY: Optional[float] = None
    laneWidth: Optional[float] = None
    turned: bool = False
    carrying: Optional[str] = None           # the deepest man in his half, remembered once he has him

    def _inLane(self, y) -> bool:
        if self.laneY is not None:
            return abs(y - self.laneY) <= (self.laneWidth or 53.3) / 2.0
        return self.half is None or y * self.half >= 0.0

    def _home(self) -> float:
        if self.laneY is not None:
            return self.laneY
        return 0.0 if self.half is None else self.half * TWO_HIGH_WIDTH

    def intent(self, a, field) -> str:
        if playTheBall(a, field) is not None:
            return 'break'
        return 'run' if self.turned else 'deep'

    def arrive(self, a, field) -> bool:
        """⚠️ HE DOES NOT STOP ON A POINT THAT IS RUNNING AWAY FROM HIM (2026-09-28, the deep ball).
        His aiming point with a threat in his lane is a cushion over where that man will be, and it
        moves deeper as the man speeds up -- so braking to arrive on it had a single-high safety creep
        at 0-3 yd/s for the first second and a half while the receiver reached 8, and the cushion he
        was meant to keep was gone at the flip (12 -> 5.8 yards, 0.4 at the catch). With nobody in
        his lane his landmark is a place, and he holds it."""
        return not (DEEP_RUNS_THROUGH and self.carrying)

    def look(self, a, field, at):
        """⚠️ HE LOOKS BACK OVER HIS SHOULDER AT THE MAN HE IS CARRYING (owner, 2026-09-27, the deep
        ball). Turned and running with a vertical, his hips point at his own end zone and the receiver
        beside and behind him fell out of his field of view -- his half then read as EMPTY and he went
        back to his landmark and stopped, while the go route ran past him: traced, 16 deep and standing
        still at the release of a ball caught at 24. His head turns back to the man he has, as far as
        it goes (`HEAD_TURN_DEGREES`); before that, his eyes are on the passer (`facing`)."""
        if not self.turned or not self.carrying:
            return None
        t = field.get(self.carrying)
        if t is None:
            return None
        dx, dy = t.x - a.x, t.y - a.y
        n = _m.hypot(dx, dy)
        return (dx / n, dy / n) if n > 1e-6 else None

    def facing(self, a, field, at):
        """⚠️ EYES ON THE PASSER, AND WITHOUT IT THE LAST LINE TURNED HIS BACK ON THE FIELD (owner,
        2026-09-24: *"seems like a training thing, player are too undisciplined"*). No facing was
        ever given to deep help, so his hips followed his feet: dropping to his landmark he turned
        and ran at his own end zone, the receivers climbing behind him fell out of his field of
        view, his half read as empty and he parked on the landmark -- stopped, 16 deep, while a
        post ran past him at full speed. Measured: 23% of completions went 40+ after the catch
        with no defender in front, the nearest safety two to six yards SHALLOWER than the catch.
        A deep safety backpedals with his eyes on the quarterback and keeps everything in front of
        him; once he breaks on the ball, his hips follow his feet.
        """
        if self.turned or playTheBall(a, field) is not None or chaseBall(a, field) is not None:
            return None
        # ⚠️ AND HE FLIPS WHEN A ROUTE THREATENS HIS DEPTH, the same decision a man-coverage corner
        # makes. Backpedalling holds him to `FACING_BACKWARD` of his speed, so a receiver at full
        # stride simply runs past a safety who keeps his eyes in: measured after the eyes were
        # fixed, the 40+ catches still found him level with the catch and losing the race. Once
        # the deepest man in his half is inside his cushion and running faster than he can
        # backpedal, he opens his hips and runs, and that is latched like the corner's.
        for t in field.side(OFFENSE):
            if not isJob(t, 'RunRoute'):
                continue
            tx, ty = at(t.slot)
            if not self._inLane(ty):
                continue
            if DEEP_FLIP_BY_CLOSING:
                # ⚠️ HE OPENS WHEN WAITING WOULD COST HIM HIS CUSHION, NOT AT A FIXED SEVEN YARDS
                # (2026-09-28, the deep ball). A receiver at 8 yd/s closing on a man pedalling at 3 eats
                # seven yards while the safety reacts and gets up to speed -- traced, the cushion went
                # 12 -> 5.8 at the flip and to 0.4 at the catch, a median 2.4 at the throw. This is the
                # man-coverage corner's own rule (`CoverMan.facing`): the ground the receiver gains while
                # he reacts and accelerates to match, against the cushion his job keeps over the deepest
                # man (a quarter of his depth, `target`). No yardage chosen for it.
                have = a.x - tx
                closing = getattr(t, 'vxs', 0.0) - a.topSpeed * FACING_BACKWARD
                if have > 0.0 and closing > 0.0:
                    react = float(getattr(a, 'reaction', REACTION_SECONDS))
                    gain = closing * react + 0.5 * closing * closing / accelerationOf(a.agility, a.power)
                    if have - self.depth * 0.25 <= gain:
                        self.turned = True
                        return None
                continue
            if (a.x - tx) <= DEEP_FLIP_CUSHION and getattr(t, 'vxs', 0.0) > (
                    a.topSpeed * FACING_BACKWARD * COVER_FLIP_MARGIN):
                self.turned = True
                return None
        qb = field.get('qb')
        if qb is None:
            return None
        dx, dy = qb.x - a.x, qb.y - a.y
        n = (dx * dx + dy * dy) ** 0.5
        return (dx / n, dy / n) if n > 1e-6 else None

    def target(self, a, field, at):
        onBall = playTheBall(a, field)
        if onBall is not None:
            return onBall
        chase = chaseBall(a, field)
        if chase is not None:
            return chase
        threats = [t for t in field.side(OFFENSE)
                   if isJob(t, 'RunRoute')]
        want = field.los + self.depth
        home = self._home()
        if self.half is not None or self.laneY is not None:
            threats = [t for t in threats if self._inLane(at(t.slot)[1])]
        if not threats and self.carrying and field.get(self.carrying) is not None:
            threats = [field.get(self.carrying)]     # out of sight is not out of his half
        if not threats:
            return (want, home)
        # The deepest man is the one who can hurt you; ties go to whoever is widest of him,
        # since that is the throw the middle cannot reach.
        deepest = max(threats, key=lambda t: at(t.slot)[0])
        self.carrying = deepest.slot
        eyed = readsTheEyes(a, field)
        lean = self.lean
        if eyed is not None and any(t.slot == eyed for t in threats):
            # he reads the stare and breaks on it: the man being stared at, and all the way over
            deepest = next(t for t in threats if t.slot == eyed)
            lean = 1.0
        dx, dy = at(deepest.slot)
        if DEEP_HELP_LEADS:
            # ⚠️ HE STAYS DEEPER THAN WHERE THE BALL COULD MEET HIM, NOT WHERE HE IS (owner, 2026-09-27:
            # *"keep looking at why deep balls are still easy to catch"*). Four yards over the deepest
            # man's CURRENT spot is under the throw: a vertical receiver at 8 yd/s is ten yards on by
            # the time a deep ball lands. Measured on deep completions, the nearer safety stood 16 deep
            # and flat-footed at the release with the ball headed to 23-28, ten yards from the spot;
            # he broke on it at once and still arrived a median 3.5 yards late. His cushion is over
            # the man's position one throw from now -- the flight of a ball to him, the engine's own
            # `flightSeconds` -- which is also what turns him and runs him (`facing`) in time.
            t = flightSeconds(max(0.5, dx - field.los))
            dx += getattr(deepest, 'vxs', 0.0) * t
            dy += getattr(deepest, 'vys', 0.0) * t
        return (max(want, dx + self.depth * 0.25), home + (dy - home) * lean)


# ⚠️ NINE MEN CONVERGING IS NOT A DEFENCE (owner's Part 3.2). Every pursuer solved the same
# intercept against the same carrier, so they all took the SAME angle -- and the run's missing
# 7-15 yard band and the pass's all-or-nothing YAC are that one defect seen from two sides:
# either the nearest man arrives and it is over (median carry 1.1, median YAC 1.9) or nobody
# does and the carrier has the field (mean YAC 12.8, the top 1% of carries holding 37% of all
# yards). What was missing is not speed or angles, it is DIVIDING THE FIELD.
#
# ⚠️ LEVERAGE IS THE FOOTBALL WORD FOR IT: somebody takes the inside, somebody the outside, and
# somebody plays the cutback. A defender who is not the best man to the ball is worth more
# standing where the ball might GO than adding himself to a pile that already has it covered.
#
# ⚠️ AND IT IS PERCEIVED, NOT DECLARED -- the rule this file already settled for blockers
# (`unclaimedThreat`). Nobody is told which lane is his; he looks at who else is closing, works
# out who owns a side from their own geometry, and takes what is left. It degrades honestly: at
# the snap nobody is moving and everybody reads the same thing, which is exactly when a defence
# really is undifferentiated.
DEEP_HELP_LEADS = True           # a deep safety keeps his cushion over where a throw could meet the man
DEEP_FLIP_CUSHION = 7.0         # a route this close to a safety's depth makes him open and run
# ⚠️ OFF, MEASURED (2026-09-28): the corner's closing rule fires at about the same seven yards at
# typical speeds, and deep catches went 40 -> 49 with the cushion at the catch 0.4 -> -0.2.
DEEP_FLIP_BY_CLOSING = False    # ...or rather: when waiting would cost him his cushion (`DeepHelp.facing`)
# ⚠️ OFF, MEASURED (2026-09-28, 3,000 paired dropbacks): the deep man kept more cushion (0.4 -> 1.6
# yards at the catch) and everything under him opened -- completion 67.3% -> 70.6%, Y/A 9.01 -> 10.30,
# INT 2.6% -> 1.9%.
DEEP_RUNS_THROUGH = False       # a deep man carrying a threat does not brake onto his aiming point (`DeepHelp.arrive`)
GRAB_FROM_BEHIND = True         # a tackler within arm's reach from behind wraps rather than dives (`contestCarrier`)
PURSUIT_LEVERAGE_ENABLED = True
PURSUIT_LEVERAGE_YARDS = 2.6     # how far off the ball's line a leverage angle sits
PURSUIT_TRAIL_YARDS = 2.2        # ...and how far behind it the cutback man plays
DESIRE_LEVERAGE_BASE = 0.35        # how much he wants to trust the structure with nobody in sight
DESIRE_LEVERAGE_PER_HELPER = 0.22  # ...and per team-mate he can actually SEE chasing

PURSUIT_OWNER_MARGIN_SECONDS = 0.1125   # you own a side if you get there this much sooner than the next man


def markAt(mark, t, bounds=None):
    """Where the man being chased will be in `t` seconds, running on as he is going.

    ⚠️ HE CANNOT RUN OFF THE FIELD (2026-09-27, owner, play 1009: the safety should be *"aiming to a
    point in front of the receiver to cut them off"*). Projected straight on, a receiver angling to
    the sideline put every cut-off point past it -- one safety aimed at y 24.6 and the other at 41.6
    with the sideline at 23.4 -- and when he turned up the boundary every aim was wrong. With
    `bounds` he runs his line until a yard inside the sideline, then straight up it at his speed.
    """
    x = mark.x + mark.vxs * t
    y = mark.y + mark.vys * t
    if bounds is None or abs(mark.vys) < 1e-6:
        return (x, y)
    lo, hi = bounds[0] + 1.0, bounds[1] - 1.0
    edge = hi if mark.vys > 0.0 else lo
    if (edge - mark.y) * mark.vys <= 0.0:          # already at or past it: straight up the line
        ts = 0.0
    else:
        ts = (edge - mark.y) / mark.vys
    if ts >= t:
        return (x, y)
    sp = _m.hypot(mark.vxs, mark.vys)
    return (mark.x + mark.vxs * ts + sp * (t - ts), edge)


def interceptWhen(a, mark, horizon=6.0, bounds=None):
    """Seconds until `a` can be at a point `mark` will also be at — or None.

    ⚠️ THE SOLVER AND THE LEGS WERE TWO DIFFERENT MOVEMENT MODELS (owner, 2026-09-06: *"are we
    not using the same calculation for the runner and the defender using their speed to move
    through the field?"*). `field.interceptTime` solves |C + Vt - P| = s·t with **s flat at top
    speed from the first instant**, while `moveToward` accelerates: a defender at speed 85
    covers **1.42, 3.56, 5.70** yards in his first three rounds where the solver assumed 6.75
    every one of them. He planned 20.25 yards and delivered 10.68, so he was **ten yards short
    of his own plan** at exactly the moment the intercept was supposed to happen.

    ⚠️ THAT IS WHY PURSUIT NEEDED ~40 YARDS TO RUN A BACK DOWN. It was not too slow; it was
    aiming at points its own body could not reach, and only once everybody was at terminal
    velocity did plan and execution agree.

    ⚠️ AND IT DISSOLVES THE UNIT TRAP RATHER THAN PATCHING IT. Everything here is SECONDS and
    yards-per-second: `currentSpeed`, `vxs`, `advance`. The old call needed the carrier in
    yards per ROUND while `vx` was per slice and `vxs` per second, and this file has now shipped
    all three spellings — each one plausible at the call site, none of them checkable.

    Bisection rather than a closed form: reachable distance under `advance` is monotonic in `t`,
    so the earliest crossing is well defined, and it costs ~20 evaluations of arithmetic.
    """
    accel = accelerationOf(a.agility, a.power)
    top = max(0.1, a.topSpeed)
    v0 = max(0.0, min(top, a.currentSpeed))
    vx, vy = mark.vxs, mark.vys

    a0 = launchOf(a.agility, a.power)

    def gap(t):
        run = (launchAdvance(v0, a0, top, t)[0] if LAUNCH_ENABLED
               else advance(v0, accel, top, t)[0])
        return run - _field.distance(a.pos, markAt(mark, t, bounds))

    # ⚠️ THE EARLIEST CROSSING, FOUND BY SCANNING FORWARD -- NOT BY ASKING THE END OF THE WINDOW.
    # This returned None whenever `gap(horizon)` was negative, which is exactly the case of a
    # defender IN FRONT of a faster carrier: he can meet him in the next second, and by the end of
    # the window the carrier is long gone. So the one man with position on a breakaway was told
    # there was no angle, fell back to leading the carrier by a beat, and the back ran past him.
    # Measured on 40+ yard runs (owner, 2026-09-24, pursuit): the safety was 5.7 yards ahead and
    # 2.8 off the line of the ball when the back cleared five yards, and never touched him on
    # 64 of 133. Reachable distance is monotonic but the gap is not, so bracket it first.
    step = 0.1
    t = step
    while t <= horizon + 1e-9 and gap(t) < 0.0:
        t += step
    if t > horizon + 1e-9:
        return None                      # he cannot get there at any angle in this window
    lo, hi = t - step, t
    for _ in range(22):
        mid = 0.5 * (lo + hi)
        if gap(mid) < 0.0:
            lo = mid
        else:
            hi = mid
    return hi


def interceptSpot(a, mark, horizon=6.0, bounds=None):
    """Where to run — the earliest point he can actually get to. None when there is none."""
    t = interceptWhen(a, mark, horizon, bounds)
    if t is None:
        return None
    return markAt(mark, t, bounds)


def closestApproachWhen(a, mark, horizon=6.0, bounds=None) -> float:
    """When he can get CLOSEST to the man he is chasing: the moment his reach falls shortest by the
    least. Same kinematics as `interceptWhen`."""
    top = max(0.1, a.topSpeed)
    v0 = max(0.0, min(top, a.currentSpeed))
    a0 = launchOf(a.agility, a.power)
    accel = accelerationOf(a.agility, a.power)
    best, bestGap = 0.0, -1e9
    t = 0.1
    while t <= horizon + 1e-9:
        run = (launchAdvance(v0, a0, top, t)[0] if LAUNCH_ENABLED else advance(v0, accel, top, t)[0])
        g = run - _field.distance(a.pos, markAt(mark, t, bounds))
        if g > bestGap:
            best, bestGap = t, g
        t += 0.1
    return best


def judgedSelf(a):
    """Him as he believes he is: a reckless man rates his own speed higher than it is.

    ⚠️ A PURSUIT ANGLE IS A JUDGMENT, AND JUDGMENT IS AN ATTRIBUTE (owner, 2026-09-27: *"maybe they
    do take too sharp of a pursuit angle and miss entirely, that is a viable outcome"*). Every
    pursuer solved his angle with his true speed, so every one took the ideal line and only speed
    decided the race. `recklessOf` -- the want side of discipline, the trait that already decides
    whether a passer stands in and whether a backer chases flow -- sets how much he overrates
    himself: he believes he can make the catch spot, or takes the cut-off a faster man would, and
    arrives a step late and misses. `PURSUIT_OVERCONFIDENCE` is a NEW constant with no measurement
    behind it, named as one: how much faster than he is a man with no discipline believes he is.
    Deterministic, no rng: it is who he is.
    """
    k = 1.0 + PURSUIT_OVERCONFIDENCE * recklessOf(a)
    if k <= 1.0 + 1e-9:
        return a
    import types as _types
    return _types.SimpleNamespace(pos=a.pos, x=a.x, y=a.y, topSpeed=a.topSpeed * k,
                                  currentSpeed=a.currentSpeed, agility=a.agility, power=a.power,
                                  speed=getattr(a, 'speed', 80.0), discipline=getattr(a, 'discipline', 80.0))


# ⚠️ PURSUIT HAS LEVERAGE: ONE MAN TAKES THE OUTSIDE, EVERYONE ELSE COMES INSIDE-OUT (owner, Film Room 2026-10-04, sweeps 9,
# 35 and 63: *"one of them can try to get to the sideline to block that path but the other has to cover the cutback
# angle"*). Every pursuer aimed at the intercept on the runner's CURRENT heading, so on a sweep heading for the sideline
# a corner, a safety and a scraping linebacker all ran for the same spot by the boundary, each a step outside the
# runner, and he cut up behind all of them. A pursuer who can see a free teammate further outside than himself -- toward
# the side the runner is heading for, not behind him, and able to meet him -- leaves the outside to that man and takes
# the runner's inside shoulder: he aims to meet him if he turns straight up the field. The outermost free man keeps the
# outside; everyone inside him comes inside-out. ⚠️ NOT `SIDELINE_SQUEEZE`, which shaded every
# pursuer inside and gave up the straight line in the middle; this asks first whether the outside is already held.
PURSUIT_LEVERAGE = True
PURSUIT_HELP_MARGIN = 0.2         # seconds sooner than me a teammate must meet his path to have the outside (no flip-flop)
PURSUIT_HELP_HORIZON = 6.0        # ...judged over the same span `pursuitSpot` chases over
# ⚠️ OFF, A TRADE NOT YET DECIDED (owner, 2026-10-04: *"6 seconds also feels like a long period of time"*). Counting only a
# man actually outside the carrier and in front of him: chases finding help 84% -> 40%, YAC 6.32 -> 5.74 (5.39 with no
# leverage), sweeps 4.41 ypc / stuffed 23.7% / 20+ 2.0% / oob 11.7% -- but on the owner's three Film Room plays 9 / 35 /
# 63 it gave back 17.5 / 18.3 / 10.0 yards against -1.9 / 18.8 / 4.0. A two-second window instead (`PURSUIT_HELP_HORIZON`
# 2.0): help 80%, YAC 5.81, sweeps 4.79 / 24.0% / 3.7% / 14.0%.
PURSUIT_HELP_OUTSIDE = False      # ...and only a man actually outside him and in front of him counts
PURSUIT_LEVERAGE_RUNS_ONLY = True # ...and only on a run play: a chase after the catch plays the path


def outsideHelp(a, field, mark) -> bool:
    """Does a free teammate of `a`, not behind the runner, meet the runner's current path sooner than `a` does."""
    if field is None or not hasattr(field, 'side'):
        return False
    real = getattr(field, 'field', field)
    if PURSUIT_LEVERAGE_RUNS_ONLY:
        # ⚠️ LEVERAGE IS A RUN FIT, NOT A CHASE AFTER THE CATCH (owner, 2026-10-04: *"try the role-based version first"*). On a
        # run the defense fits it -- a force man outside, everybody else inside-out. After a catch, or chasing a
        # quarterback out of the pocket, they come out of coverage and rush to the ball, and 84% of those chases had
        # handed the outside to somebody and run at a lane the receiver never took (`yac_probe.py`).
        body = real.get(getattr(mark, 'slot', '')) if hasattr(real, 'get') else None
        call = getattr(body, 'playCall', None) if body is not None else None
        if body is None or body.side != OFFENSE or getattr(call, 'kind', None) != 'run':
            return False
    bounds = sidelines(field)
    me = real.get(a.slot) if hasattr(real, 'get') else None
    tMe = interceptWhen(judgedSelf(me), mark, PURSUIT_HELP_HORIZON, bounds) if me is not None else None
    for d in field.side(DEFENSE):
        if d.slot == a.slot or getattr(d, 'engagedWith', None) is not None or getattr(d, 'downFor', 0.0) > 0.0:
            continue
        if d.x < mark.x - 1.0:
            continue                              # behind him: a chase, not the outside
        if PURSUIT_HELP_OUTSIDE:
            hv = getattr(mark, 'vys', 0.0)
            hs = (1.0 if hv > 0.0 else -1.0) if abs(hv) >= 1.0 else (1.0 if a.y < mark.y else -1.0)
            if (d.y - mark.y) * hs <= 0.0 or d.x < mark.x:
                continue                          # not between him and where he is going
        # ⚠️ THE OUTSIDE IS WHOEVER MEETS HIS PATH FIRST, NOT WHOEVER STANDS WIDEST (Film Room 2026-10-04, sweep 35): with
        # the corner blocked all play the two safeties were level, neither "outside" the other, and both ran for the
        # sideline. The man who meets the runner's current path soonest has the outside; the rest take the cutback.
        # His teammate's legs he knows.
        body = real.get(d.slot) if hasattr(real, 'get') else None
        if body is None:
            continue
        t = interceptWhen(judgedSelf(body), mark, PURSUIT_HELP_HORIZON, bounds)
        if t is None:
            continue
        # a dead heat still needs someone on the cutback: the deeper man keeps the alley over the top
        if tMe is None or t < tMe - PURSUIT_HELP_MARGIN or (t <= tMe + PURSUIT_HELP_MARGIN and d.x > a.x):
            return True
    return False


def pursuitSpot(a, mark, field=None, horizon=6.0):
    """Where a pursuer runs: the earliest intercept, or with none, the point of closest approach.

    ⚠️ THE FALLBACK WAS A DIFFERENT PLACE, SO THE AIM JUMPED (2026-09-27, the catch-and-run tail).
    With no intercept a pursuer led the carrier by a fixed beat (`leadSeconds`), which has nothing
    to do with the intercept point it replaces -- and in the near-tangent case, a defender about as
    fast as the carrier coming from the side, a small change in the carrier's seen velocity flips
    the answer between "I can meet him" and "I cannot", so the aim swapped between two unrelated
    spots and he braked and turned at every swap. Traced on a 48-yard catch-and-run: a safety five
    yards ahead of the catch went 16.5 -> 25.1 -> 18.9 yards downfield in aim and fell to 4.5 yd/s
    while the tight end ran away at 8. Of 205 catches going 20+ after the catch, 149 had a defender
    who could have cut the receiver off within two seconds. The closest approach IS the earliest
    intercept at the moment one barely exists, so the aim is continuous across the boundary.
    Measured on the same 3000 plays: runs 4.30 -> 3.89 ypc (20+ 2.7% -> 2.2%); catch-and-runs
    barely move (YAC 7.86 -> 7.60), because their tail is where the deep man STARTS, not how he
    aims. ⚠️ Projecting the carrier at his full speed instead of his current one (the coached
    "deeper angle") was tried and is WORSE: runs 3.89 -> 5.71 -- a back slowed by traffic is not
    about to be at top speed, and pursuers aimed past him.
    """
    bounds = sidelines(field) if (field is not None and PURSUIT_IN_BOUNDS) else None
    me = a
    a = judgedSelf(a)
    t = interceptWhen(a, mark, horizon, bounds)
    if t is None:
        if PURSUIT_CLOSEST_APPROACH or field is None:
            t = closestApproachWhen(a, mark, horizon, bounds)
        else:
            t = leadSeconds(a, field)
    p = markAt(mark, t, bounds)
    # ⚠️ LEVERAGE SHAPES THE ANGLE WHILE HE CLOSES; IN REACH HE ATTACKS THE MAN (owner, 2026-10-04: *"yes build that"*). Taken
    # all the way in, a pursuer two yards from the carrier still aimed at a lane the carrier never ran -- yards after the
    # catch 5.43 -> 5.79 on the same 3,000 dropbacks, and rushers chasing an escaping quarterback stopped attacking him
    # (sacks 10.5 -> 9.2). Within a linebacker's tackling range (`FIT_TACKLE_RANGE`) he goes at the man.
    if (PURSUIT_LEVERAGE and field is not None
            and _field.distance((me.x, me.y), (mark.x, mark.y)) > FIT_TACKLE_RANGE
            and outsideHelp(me, field, mark)):
        # the outside is held: meet him if he turns straight up the field
        import types as _types
        speed = max(1.0, _m.hypot(getattr(mark, 'vxs', 0.0), getattr(mark, 'vys', 0.0)))
        up = _types.SimpleNamespace(x=mark.x, y=mark.y, pos=(mark.x, mark.y), slot=getattr(mark, 'slot', ''),
                                    vxs=speed, vys=0.0)
        tu = interceptWhen(a, up, horizon, bounds)
        if tu is None:
            tu = closestApproachWhen(a, up, horizon, bounds)
        return markAt(up, tu, bounds)
    if SIDELINE_SQUEEZE and field is not None:
        p = _squeezeToSideline(me, a, mark, field, p, t, horizon)
    return p


def _squeezeToSideline(me, judged, mark, field, p, t, horizon):
    """The sideline as the twelfth defender: take away the inside and let the boundary do the rest.

    ⚠️ RUNS NEVER WENT OUT OF BOUNDS (owner, 2026-09-27; measured 0.5% against the NFL's 7.9%).
    Carriers were caught around the numbers -- sweeps turned up a median 14.5 yards from the
    sideline and drifted 1.3 more -- because every pursuer aimed straight at where he would meet
    the runner, and the runner treats the boundary as a wall. In football pursuit comes from the
    inside out: it takes away the cutback, so the runner's only room is the short side, and that
    ends at the sideline.

    ⚠️ ONLY WHEN THE BOUNDARY CAN FINISH IT. Shading inside everywhere was tried (play 1225) and gave
    up the straight line in the middle of the field -- 40+ runs 0.9% -> 3.5%. So he shades only if
    he is inside the runner AND could still catch him if the runner broke for the sideline instead:
    then taking away the inside costs nothing, because the outside is covered by his own pursuit
    and the line. And only while the meeting is more than a reaction away -- inside that he could
    not answer a cut anyway, so he plays the man, or a leverage offset held all the way in would
    never let him reach the runner.
    """
    if t <= float(getattr(me, 'reaction', REACTION_SECONDS)):
        return p
    lo, hi = sidelines(field)
    sgn = 1.0 if (hi - mark.y) <= (mark.y - lo) else -1.0
    if (mark.y - me.y) * sgn <= 0.0:
        return p                              # he is not inside the runner: he is the contain
    room = (hi - mark.y) if sgn > 0 else (mark.y - lo)
    speed = max(1.0, _m.hypot(getattr(mark, 'vxs', 0.0), getattr(mark, 'vys', 0.0)))
    fwd = max(1.0, room)
    n = _m.hypot(fwd, room) or 1.0
    import types as _types
    bolt = _types.SimpleNamespace(x=mark.x, y=mark.y, pos=(mark.x, mark.y), slot=getattr(mark, 'slot', ''),
                                  vxs=speed * fwd / n, vys=sgn * speed * room / n)
    toGoal = max(0.1, (GOAL_LINE - mark.x) / speed + room / speed)
    if interceptWhen(judged, bolt, min(horizon, toGoal), (lo, hi)) is None:
        return p                              # a bounce outside would beat him: play him straight
    # ⚠️ THE INSIDE SHOULDER, NOT A LANE INSIDE HIM. Leverage is which shoulder the runner lands on,
    # and it has to keep him in reach: shaded by the 2.6-yard leverage angle, a pursuer met a runner
    # who simply kept going straight a stride to the side of him, and runs went 3.74 -> 6.71 ypc.
    # One body radius puts the runner on his outside shoulder and still in his arms.
    return (p[0], p[1] - sgn * BODY_RADIUS)


# ⚠️ A BLOCKER IN SPACE BREAKS DOWN; HE DOES NOT RUN THROUGH HIS MAN (owner, 2026-09-28). Both
# `LeadBlock` branches aimed a body-width PAST the near edge of the defender, so a receiver stalking
# a corner arrived at a full sprint (6-7 yd/s at the moment the block formed) and at whatever angle
# he came in from: 0-3% of receiver-on-corner blocks began square in the corner's path, and the
# corner ran on past his face. A stalk is set up, not run into -- square on the man's path, on the
# ball side, at body contact, arriving under control (`moveToward`'s braking law does that once the
# spot is short of the man rather than inside him), and then held there as the man moves.
#
# ⚠️ WITH `HOLD_SHARES_MOMENTUM` IT IS PHYSICS THAT DOES NOT MOVE THE BOX SCORE, and that is measured,
# not hoped: 1,000 carries 4.87 -> 5.01 ypc (inside the noise), blocks 1,753 -> 1,904 per 400, median
# length unchanged at 0.62s, passes unchanged (sacks 4.9% -> 5.0%). The blocks that still break are
# mostly not breaking on technique -- see `NO_BLOCK_FROM_BEHIND`.
BLOCK_BREAKDOWN = True
# ⚠️ ON WITH THE CORNERS' RUN FITS (`CORNER_RUN_FITS`), AND IT WAS A CLIP BAN FIRST, NOT A TUNE. By the
# defender's hips, 81% of receiver-on-corner blocks were taken at the corner's back: in man he turns
# and runs with the release, and the receiver took hold before he had read run and turned round. A
# stalk waits for that turn -- the break-down spot already holds him between the corner and the ball
# -- and with the corner fitting downhill in his alley the block forms in his face. Measured over 400
# carries: receiver-on-corner blocks square in the corner's path 0% -> 36%, at his back 81% -> 0%.
# Runs 5.12 -> 4.43 ypc and stuffs 20.9% -> 23.5% over 1,500 carries: the clips were yards the
# offense was being given, and they are the structure's to earn back, not the rule's.
NO_BLOCK_FROM_BEHIND = True      # a second-level block is not taken from behind the man (`_behindHim`)
# ⚠️ TRIED AND OFF: engaging a breaking-down blocker at arm's length instead of 2.4 yards formed
# fewer blocks and cost yards (3.80 ypc) with no gain in how long they held.
ENGAGE_AT_REACH = False           # ...and takes hold at arm's length, not from 2.4 yards
HOLD_SHARES_MOMENTUM = True       # a held man carries his blocker along the grip (`_holdBlocks`)


def timeToSetAt(a, px: float, py: float) -> float:
    """How long until he is STANDING at (px, py): there, and stopped. From the speed he already has
    toward it, accelerating as he launches and braking as a planted cleat holds (the engine's own two
    rates) -- a man already running away from the spot first has to stop."""
    acc = max(1e-3, accelerationOf(a.agility, a.power))
    brk = max(1e-3, gripOf(a.agility) if GRIP_ENABLED else acc * MOMENTUM_DECEL_MULT)
    top = max(0.1, a.topSpeed)
    dx, dy = px - a.x, py - a.y
    d = _m.hypot(dx, dy)
    if d < 1e-6:
        return _m.hypot(a.vxs, a.vys) / brk
    ux, uy = dx / d, dy / d
    v0 = a.vxs * ux + a.vys * uy
    t0 = 0.0
    if v0 < 0.0:                                  # going the other way: stop first
        t0 = -v0 / brk
        d += v0 * v0 / (2.0 * brk)
        v0 = 0.0
    if v0 * v0 / (2.0 * brk) >= d:                # cannot stop short of it: stop, then come back
        back = v0 * v0 / (2.0 * brk) - d
        return t0 + v0 / brk + 2.0 * _m.sqrt(back / (acc + brk) * 2.0 * brk / acc) if back > 0 else t0 + v0 / brk
    vp = _m.sqrt((2.0 * acc * brk * d + brk * v0 * v0) / (acc + brk))
    if vp <= top:
        return t0 + (vp - v0) / acc + vp / brk
    d1 = (top * top - v0 * v0) / (2.0 * acc)
    d3 = top * top / (2.0 * brk)
    return t0 + (top - v0) / acc + max(0.0, d - d1 - d3) / top + top / brk


def raceToHisPath(a, d, at, qbPos, step: float = 0.1, edge: bool = False):
    """The DEEPEST point on the rusher's path, no deeper than the pocket, that the blocker still gets
    to before the rusher does -- or None. A set gives as much ground as it can while staying in the
    man's lane.

    ⚠️ THE DEEPEST, NOT THE FIRST (2026-09-29). Taking the first point he could beat the man to,
    even held at or behind his own depth, stood the whole line square at the line of scrimmage:
    pressure fell to 12% against a real 32%, tackles 1.5 yards deep at 3.0s against a real 6.4, and
    the ends drifted 3.7 yards wide round a wall -- the stalemate the pocket ring was built to end.

    Walked out from the rusher toward the passer. The rusher's time is judged with the blocker's own
    legs from the speed the man already has -- a picture carries no ratings -- and his path is
    `pathOf` once he is moving; before that it is straight upfield from where he lined up, which is
    where a lineman gets off, not the straight line to the passer, which pulled a guard inside a
    3-technique who then came up the B gap outside him.
    """
    rx, ry = at(d.slot)
    vx, vy = getattr(d, 'vxs', 0.0), getattr(d, 'vys', 0.0)
    towardQb = qbPos[0] - rx
    if _m.hypot(vx, vy) < BLOCK_PATH_MIN_SPEED:
        ux, uy = (-1.0 if towardQb < 0.0 else 1.0), 0.0
    else:
        ux, uy = pathOf(d, qbPos[0], qbPos[1], blocker=a)
    judge = _types.SimpleNamespace(agility=a.agility, power=a.power, topSpeed=a.topSpeed,
                                  currentSpeed=_m.hypot(vx, vy))
    # the deepest he would go: where the path enters the pocket, or -- for a path wide of it, like a
    # wide end's -- its nearest point to the passer, which is a vertical set in the end's own lane
    qx, qy = qbPos[0] - rx, qbPos[1] - ry
    along = qx * ux + qy * uy
    miss = qx * qx + qy * qy - along * along
    ring = POCKET_RING_YARDS * POCKET_RING_YARDS
    deepest = along - _m.sqrt(ring - miss) if miss < ring else along
    # ⚠️ SET THERE IF HE CAN, ELSE AT LEAST IN THE LANE. Being standing when the man arrives is the
    # better block (`PASS_SET_BEFORE_CONTACT`), but against a wide end a tackle usually cannot be set in
    # the end's lane in time -- and falling straight back to the ring put him INSIDE the end, which is
    # the lane given up. So the stricter test is tried first and the arrival race second.
    # ⚠️ AND THE SECOND TEST IS FOR A MAN LINED UP OUTSIDE HIM ONLY (`edge`). Inside, a centre already
    # backpedalling can never be set in time behind him, so the arrival race kept him backpedalling into
    # the collision -- the glide this whole rule exists to stop (traced, play 14).
    tests = ((True, False) if edge else (True,)) if PASS_SET_BEFORE_CONTACT else (False,)
    for setFirst in tests:
        sGo = deepest
        while sGo >= step:
            px, py = rx + ux * sGo, ry + uy * sGo
            # ...standing a body toward the passer from it, as the meeting spot below does: his man on
            # his outside shoulder, never with the passer's side open (traced, 1018: set ON the path,
            # the guard followed a 3-technique drifting outside, finished outside him, and the counter
            # back inside was past him)
            gx, gy = qbPos[0] - px, qbPos[1] - py
            gn = max(1e-6, _m.hypot(gx, gy))
            px, py = px + gx / gn * BODY_RADIUS * 1.3, py + gy / gn * BODY_RADIUS * 1.3
            mine = timeToSetAt(a, px, py) if setFirst else timeToCover(a, _m.hypot(px - a.x, py - a.y))
            if px <= a.x and mine <= timeToCover(judge, sGo):
                return (px, py)
            sGo -= step
    return None


def pathOf(d, towardX: float, towardY: float, blocker=None):
    """The direction this defender is going: his own run if it is toward the ball, else his line to it.

    ⚠️ HIS VELOCITY, BUT NOT WHEN IT POINTS AWAY FROM THE BALL. A man dropping in coverage is moving
    somewhere he is not trying to go on a run.
    ⚠️ AND NOT THE PART OF IT HIS BLOCKER PUT THERE. Read raw, a corner shoved downfield by his
    receiver "was going" downfield, so the receiver aimed further downfield, shoved him further and
    ran past him -- a feedback loop, traced. The contact law pushes only along the line between the
    two bodies, so the part of his velocity carrying him straight away from the man on him is the
    push; what is left is his own run.
    """
    bx, by = towardX - d.x, towardY - d.y
    bn = _m.hypot(bx, by)
    ball = (bx / bn, by / bn) if bn > 1e-6 else (-1.0, 0.0)
    vx, vy = getattr(d, 'vxs', 0.0), getattr(d, 'vys', 0.0)
    # (only while they are ENGAGED: before contact nobody is pushing him, and a man running straight
    # away from a blocker who has not reached him is simply running away)
    if blocker is not None and getattr(d, 'engagedWith', None) == blocker.slot:
        nx, ny = d.x - blocker.x, d.y - blocker.y
        nn = _m.hypot(nx, ny)
        if nn > 1e-6:
            nx, ny = nx / nn, ny / nn
            away = vx * nx + vy * ny
            if away > 0.0:
                vx, vy = vx - away * nx, vy - away * ny
    vn = _m.hypot(vx, vy)
    if vn < BLOCK_PATH_MIN_SPEED or (vx * ball[0] + vy * ball[1]) <= 0.0:
        return ball
    return (vx / vn, vy / vn)


BLOCK_PATH_MIN_SPEED = 1.0       # yd/s: slower than this a man's run says nothing, so the ball line decides


def breakDownSpot(a, d, towardX: float, towardY: float, lead: float = 0.0):
    """Square in his man's path, on the ball side, at body contact -- where a stalk is set up."""
    mx, my = d.x + d.vxs * lead, d.y + d.vys * lead
    ux, uy = pathOf(d, towardX, towardY, blocker=a)
    return (mx + ux * 2.0 * BODY_RADIUS, my + uy * 2.0 * BODY_RADIUS)


def blockSpot(a, d, at, shade: float = 0.0):
    """Where a blocker aims: where his man WILL be, not where he was, shaded by `shade`.

    ⚠️ A BLOCKER AIMING AT A FROZEN SNAPSHOT IS BEATEN BY CONSTRUCTION. Targets are read off
    the start-of-tick positions, so a blocker who runs at his man's coordinates arrives where
    the man WAS while the man is already a stride past him -- and a blocker who is behind his
    man is not impeding anybody, so `dragOn` stops charging and the block silently releases.
    Measured with the freeze lifted, sacks ran **16.7%** against a real 7.0 and run blocks held
    a third of their ticks; the drag was right, the blocker simply could not stay in front.

    ⚠️ IT IS THE SAME STALE-TARGET FAULT THE PURSUIT SOLVER ALREADY FIXED, so it gets the same
    solver rather than a second one: `interceptWhen` bisects against `advance`, the kinematics
    the legs actually run. A block IS a pursuit problem -- the difference is only where you
    stand once you arrive.

    Falls back to the frozen spot when there is no reachable intercept, which is a blocker who
    has been beaten cleanly and should be aiming at him anyway.
    """
    if not BLOCK_AS_IMPEDIMENT:
        return at(d.slot)                       # shipped path: unchanged, see the flag
    spot = interceptSpot(a, d)
    if spot is None:
        spot = at(d.slot)
    # ⚠️ LEVERAGE IS A PROPERTY OF THE APPROACH AND THE SOLVER MAY NOT CHOOSE IT. Which side of
    # his man a blocker wants is a question about the PLAY -- the gap the back is running to -- so
    # the objective passes it in. `interceptSpot` answers where his man will be and nothing else;
    # shading it in here would make a pass blocker and a run blocker take the same side of a
    # rusher for two entirely different reasons.
    return (spot[0], spot[1] + shade)


@dataclass
class Plaster(Objective):
    """Stay on your man while the quarterback is still behind the line; pursue once he crosses it.

    ⚠️ THE RULE THAT MAKES A SCRAMBLE WORK. A defender in coverage who comes up the moment the
    quarterback starts running has left a receiver open for the throw he can still make -- so he
    stays on his man until the passer is past the line and the throw is gone. Without it every
    man on the field broke for the line the instant the quarterback tucked it, and a passer
    seven yards deep never once outran them (measured: a corner eleven yards away won the race
    83 times in 176).
    """
    cover: Optional[Objective] = None
    after: Optional[Objective] = None
    current: Optional[Objective] = None
    released: bool = False

    def __post_init__(self):
        self.current = self.cover

    def _live(self, a, field):
        if not self.released:
            who = getattr(field, 'ballCarrier', None)
            c = field.get(who) if who else None
            if c is None or c.x >= field.los:
                self.released = True
        self.current = self.after if self.released else self.cover
        return self.current

    def intent(self, a, field) -> str:
        live = self.current or self.cover     # a report, not a read (see `CheckRelease.intent`)
        return live.intent(a, field) if live is not None else 'cover'

    def target(self, a, field, at):
        live = self._live(a, field)
        return live.target(a, field, at) if live is not None else None

    def facing(self, a, field, at):
        live = self._live(a, field)
        return live.facing(a, field, at) if live is not None else None

    def look(self, a, field, at):
        """Where the job he is actually doing wants his eyes (`Actor.lookWant`)."""
        live = self.current if hasattr(self, 'current') and self.current is not None else liveObjective(a)
        f = getattr(live, 'look', None) if live is not None and live is not self else None
        return f(a, field, at) if f is not None else None

    def arrive(self, a, field) -> bool:
        """⚠️ A WRAPPER PASSES `arrive` THROUGH, or the job inside it never gets asked. The step
        reads `arrive` off the OUTER objective, so a pursuer wrapped in a read braked onto his
        angle whatever `PursueBall.arrive` said -- that change measured exactly nothing until
        this was added."""
        live = self._live(a, field)
        return live.arrive(a, field) if live is not None and hasattr(live, 'arrive') else True


def _canHelp(pic, t, carrier, horizon) -> bool:
    """Can teammate `t` (as this viewer sees him) get to the carrier inside `horizon` seconds. His
    speed and burst are off the scouting report (`Picture.rating`); where he is, off the picture."""
    import types as _types
    if horizon <= 0.0:
        return False
    rate = (pic.rating if hasattr(pic, 'rating')
            else (lambda sl, n, d=80.0: float(getattr(pic.get(sl), n, d))))
    body = _types.SimpleNamespace(
        x=t.x, y=t.y, pos=(t.x, t.y), slot=t.slot,
        topSpeed=rate(t.slot, 'topSpeed', 8.0), currentSpeed=_m.hypot(t.vxs, t.vys),
        agility=rate(t.slot, 'agility'), power=rate(t.slot, 'power'))
    return interceptWhen(body, carrier, horizon) is not None


def eyesOnTheBall(a, field):
    """Where a man playing the ball carrier has his eyes: on the carrier, as far as his head turns.

    ⚠️ A RUN DEFENDER RAN WITH HIS HEAD ON HIS HIPS (owner, 2026-09-27, play 1225: *"the safety isnt
    looking at the runner at all, they're looking right at the sideline"*). No run job said where to
    look, so a safety crossing the field to fill the alley stared at the sideline for two seconds
    with the back 60-115 degrees off his line of sight. See ball, get ball.
    """
    if not EYES_ON_THE_BALL:
        return None
    who = getattr(field, 'ballCarrier', None)
    if not who or who == a.slot:
        return None
    c = field.get(who)
    if c is None:
        return None
    dx, dy = c.x - a.x, c.y - a.y
    n = _m.hypot(dx, dy)
    return (dx / n, dy / n) if n > 1e-6 else None


def breakingDown(a, field) -> bool:
    """Is the ball carrier coming straight at him, close enough that he should gather rather than
    run through?

    ⚠️ RUNNING THROUGH IS RIGHT FROM THE SIDE AND WRONG HEAD ON (owner, 2026-09-27, play 1225: *"the
    safety is in a prime position to close in on the runner and make the tackle. but they drift ...
    before starting to pursue"*). A pursuer runs through his angle (`PursueBall.arrive`) because
    braking onto it slowed him the closer he got -- true of a man chasing from the side or behind.
    Facing an oncoming back, a safety running flat out through the meeting point is still going
    sideways when the back cuts, and reversing at speed costs him everything: traced, 9 yards in
    front of the back, he fell from 6.6 to 0.8 yd/s turning back and the back ran by. A tackler
    breaks down: he gathers under control while the carrier closes, stays square, and mirrors the
    cut. When the carrier is coming at him (within 45 degrees) and they meet inside
    `BREAKDOWN_REACTIONS` of his own reaction time, he arrives on his spot instead.
    """
    if not BREAKDOWN_ENABLED:
        return False
    c = field.get(field.ballCarrier) if getattr(field, 'ballCarrier', None) else None
    if c is None or c is a:
        return False
    rx, ry = a.x - c.x, a.y - c.y
    d = _m.hypot(rx, ry)
    if d < 1e-6:
        return False
    cvx, cvy = getattr(c, 'vxs', 0.0), getattr(c, 'vys', 0.0)
    cs = _m.hypot(cvx, cvy)
    if cs < 1.0 or (cvx * rx + cvy * ry) / (cs * d) < _m.cos(_m.radians(45.0)):
        return False                                   # not coming at him
    closing = ((cvx - getattr(a, 'vxs', 0.0)) * rx + (cvy - getattr(a, 'vys', 0.0)) * ry) / d
    if closing <= 0.0:
        return False
    return d / closing <= BREAKDOWN_REACTIONS * float(getattr(a, 'reaction', REACTION_SECONDS))


def liveObjective(a):
    """What he is ACTUALLY doing, looking through the run/pass read.

    ⚠️ A WRAPPER HIDES ITS CONTENTS FROM `isinstance`, AND THIS ENGINE ASKS `isinstance` ABOUT
    OBJECTIVES EVERYWHERE. `ReadRun` holds a coverage job and a run job, so a corner playing
    contain reads as neither: `_pursuers` dropped him out of pursuit leverage and a suite caught
    "nobody is setting an edge against a sweep" -- somebody was, the type test could not see it.
    Anything asking what a player is doing must ask through here.
    """
    o = a.objective
    if isinstance(o, (Plaster, CheckRelease, ReadPlay, DrawBlock)):
        return o.current
    return getattr(o, 'run', None) or o if isinstance(o, ReadRun) else o


def isJob(seen, *names) -> bool:
    """Does this man appear to be doing one of these jobs?

    ⚠️ A NAME, NOT A CLASS. What a watcher perceives is behaviour -- a man in a stance, a man
    running at the passer -- and behaviour is exactly what a fake corrupts. Comparing classes
    would mean reading the real objective off the real actor, which is the clairvoyance being
    removed.
    """
    if seen is None:
        return False
    # ⚠️ IT ANSWERS FOR A `Seen` OR A REAL ACTOR. Contests run on real actors and decisions on
    # perceived ones, and both legitimately ask what a man is doing -- `pocketRead` is a contest
    # and broke the moment this assumed a `Seen`. Deriving the name from the live objective is
    # the same answer either way, which is what makes one test usable on both sides of the line.
    job = getattr(seen, 'job', None)
    if job is None:
        obj = liveObjective(seen)
        job = (getattr(obj, 'looksLike', None) or type(obj).__name__) if obj is not None else ''
    return job in names


def seenBy(a, field, slot):
    """What `a` believes about `slot` -- his Picture if he has one, the truth if he does not.

    ⚠️ THE FALLBACK IS FOR CALLERS OUTSIDE A TICK, not a shortcut. Objectives are exercised
    directly by the suites and by the fitter, where nobody has handed the actor a Picture; a
    decision made INSIDE a tick always has one.
    """
    if not slot:
        return None
    pic = getattr(a, 'picture', None)
    if pic is not None:
        return pic.get(slot)
    other = field.actors.get(slot)
    return None if other is None else Picture(field, a)._look(other)


def _pursuers(field, a):
    """Everyone else on his side actually chasing the ball."""
    # ⚠️ BY SLOT, NOT BY IDENTITY. `Picture.side` returns `Seen`, and a viewer is in his own
    # picture (at zero error, he knows where he is standing), so `d is not a` -- an Actor
    # compared against a Seen -- was never once true and every pursuer counted HIMSELF as his
    # own help. One phantom helper on every leverage decision in the league.
    return [d for d in field.side(a.side)
            if d.slot != a.slot and d.engagedWith is None
            # ⚠️ BY JOB NAME, because these come out of a Picture now. `Seen.job` already
            # reports the LIVE job, so the wrapper problem `liveObjective` exists to solve is
            # handled at the moment of looking rather than at the moment of asking.
            and isJob(d, 'PursueBall', 'LastLine', 'Contain')]


def pursuitLeverage(field, a, mark, p):
    """Where he goes so he is not the ninth man on the same angle. Returns a target.

    ⚠️ THE BEST MAN TO THE BALL IS NOT MOVED. He takes the direct intercept, because leverage
    is what the REDUNDANT defenders are for -- shifting everybody would leave the ball
    uncovered, which is the same mistake one step to the side.
    """
    mx, my = mark.pos
    hx, hy = mark.vxs, mark.vys
    n = _m.hypot(hx, hy)
    if n < 0.5:
        return p                                  # he is not going anywhere yet
    hx, hy = hx / n, hy / n
    lx, ly = -hy, hx                              # left of his line of travel

    def side(d):
        return (d.x - mx) * lx + (d.y - my) * ly

    # ⚠️ A RATING IS KNOWN; A POSITION IS PERCEIVED. `mark` may be a `Seen` now, and a `Seen`
    # deliberately carries no ratings -- a defender does not perceive a number, he perceives a
    # man somewhere doing something. How FAST that man is comes off the scouting report, so it
    # is looked up on the real actor rather than believed.
    # ⚠️ ASK FOR THE RATING RATHER THAN REACHING FOR IT. `Picture.actors` returns `Seen`, so
    # the old fallback -- look the real man up and read `.speed` -- now finds another `Seen` and
    # fails. That failure is the boundary working: a rating has to be requested.
    markSpeed = (field.rating(mark.slot, 'speed') if hasattr(field, 'rating')
                 else getattr(mark, 'speed', 80.0))

    def when(d):
        # ⚠️ HIS RIVALS' SPEED IS A SCOUTING FACT TOO. He is judging whether a team-mate beats
        # him to a spot, which needs how fast that team-mate is -- known, not perceived.
        sp = field.rating(d.slot, 'speed') if hasattr(field, 'rating') else d.speed
        t = _field.interceptTime((d.x, d.y), sp, (mx, my), (hx * n, hy * n), markSpeed)
        return t if t is not None else _field.distance(d.pos, (mx, my)) / max(1.0, _field.yardsPerSecond(sp))

    mine, mineWhen = side(a), when(a)
    others = _pursuers(field, a)
    # ⚠️ HE OWNS HIS SIDE ONLY IF HE IS GENUINELY FIRST TO IT. A near-tie is two men doubling
    # the same lane, which is the pile this exists to break up.
    rivals = [d for d in others
              if (side(d) >= 0) == (mine >= 0) and when(d) < mineWhen - PURSUIT_OWNER_MARGIN_SECONDS]
    if not rivals:
        return p                                  # the lane is his; take the direct line
    far = [d for d in others if (side(d) >= 0) != (mine >= 0)]
    if not far:
        # nobody has the other side -- cross the ball and take it
        off = -PURSUIT_LEVERAGE_YARDS if mine >= 0 else PURSUIT_LEVERAGE_YARDS
        return (p[0] + lx * off, p[1] + ly * off)
    # ⚠️ ONE MAN PLAYS THE CUTBACK, NOT EVERYBODY WHO NOTICES IT IS COVERED. This branch fires
    # when both sides are spoken for, and with sight showing two or three rivals on 97% of looks
    # that is nearly always -- so it became the DEFAULT: measured, 43.2% of every pursuit
    # decision in the league sent a defender BEHIND the ball, against 10.2% taking the far side.
    # Half a defence playing one job is not a structure, it is an evacuation.
    behind = [d for d in others
              if (d.x - mx) * hx + (d.y - my) * hy < 0.0]
    if behind:
        return p                                  # somebody already has it; get on with chasing
    return (mx - hx * PURSUIT_TRAIL_YARDS, my - hy * PURSUIT_TRAIL_YARDS)


@dataclass
class PursueBall(Objective):
    """Take an angle on whoever has it — the earliest point you can both reach.

    ⚠️ RUNNING AT THE MAN IS NOT PURSUIT, and that is what this did. Anticipating his
    velocity by a fraction of a tick still aims at WHERE HE IS, so a defender behind a
    carrier at full stride closes at the difference of their speeds and never arrives,
    however long he chases. Measured on that pursuit with the contest ported onto the field,
    the league either stuffed the back or housed him: stuffs 23-67%, twenty-plus-yard runs
    7-57%, p90 at the full length of the drawn field. Nothing caught anybody in space.

    ⚠️ AND IT IS IN YARDS PER **ROUND**, WHICH IS A THIRD TIME UNIT (fixed 2026-09-06).
    `interceptTime` converts the chaser with `yardsPerRound`, so the carrier's velocity must be
    per round too -- and this file has now handed it all three:

      * `mark.vx`  -- per SLICE, a THIRD of a round. The carrier read as far too slow, so the
        intercept was too easy. That was the original bug.
      * `mark.vxs` -- per SECOND, 1.33x a round. Fixing the first overshot into the second, so
        the carrier read 33% too FAST, the quadratic found no solution far more often, and
        every pursuer dropped into a footrace he could not win. **That is why a defender needed
        ~40 yards to run a back down when football does it in 15-25.**
      * `vxs * ROUND_SECONDS` -- correct.

    ⚠️ THE UNITS ARE INVISIBLE AT THE CALL SITE and all three read plausibly. `moveToward`'s
    own comment warns that `vx`/`vy` are a displacement rather than a velocity; it does not say
    which velocity, and there are two.

    ⚠️ `interceptTime` ALREADY ANSWERS IT and lived in the other movement model, which is
    the one thing that model did better than this one. It solves |C + Vt - P| = st for the
    earliest moment a chaser can reach a point the carrier will ALSO reach, so a slower
    defender with position on the ball catches a faster one — which is why a safety over the
    top is worth anything, and why the pursuit angle is a READ rather than a footrace.

    ⚠️ AND NO SOLUTION IS NOT A BAD ANGLE. When the geometry gives him nothing he is not
    misplaying it; he simply cannot cut the man off, so he runs the best line there is —
    straight at him — and whether he gets there is a footrace, which is the correct question.
    `field.pursuitAngleQuality` records the same distinction one layer down.
    """
    crossed: bool = False            # has the ball reached the line yet
    holding: bool = False            # waiting on the line for the ball, rather than chasing it

    def look(self, a, field, at):
        return eyesOnTheBall(a, field)

    def intent(self, a, field) -> str:
        return 'pursue' if self.crossed else 'flow'

    def arrive(self, a, field) -> bool:
        """⚠️ A PURSUER RUNS THROUGH HIS ANGLE, HE DOES NOT STOP ON IT (owner, 2026-09-24:
        pursuit). The intercept point is where he and the carrier meet, a place he wants to be
        going flat out through -- and braking onto it meant the closer he got the slower he ran.
        Traced on a 75-yard run, a corner 3 yards off the ball ran 6.6 yd/s against his 8.4 top
        speed for a second and a half while the back pulled away at 8.3. The carrier's own
        objective paid this lesson once already (`CarryTheBall.arrive`). Waiting on the line
        for a ball that has not reached it is a spot to hold, and there he does brake -- and so he
        does when the carrier is coming straight at him (`breakingDown`)."""
        return self.holding or breakingDown(a, field)

    def target(self, a, field, at):
        # ⚠️ THE FIRST OBJECTIVE TO DECIDE FROM A PICTURE RATHER THAN FROM THE FIELD. It is
        # byte-identical today because the Picture is truthful, which is the point: the refactor
        # and the behaviour change are separable, and this one has to be provably a no-op before
        # any of it is allowed to be wrong.
        #
        # ⚠️ `interceptSpot` NEEDED NO CHANGE. It reads only x, y, vxs and vys off its mark, and
        # a `Seen` carries all four -- so a defender can solve an intercept against the man he
        # BELIEVES he is chasing, which is exactly where a bad read should cost him.
        mark = seenBy(a, field, field.ballCarrier)
        if mark is None:
            return None
        mx, my = mark.x, mark.y
        p = pursuitSpot(a, mark, field)
        # ⚠️ HE DOES NOT RUN HIMSELF INTO THE BACKFIELD, and that is a coaching rule before
        # it is a model. A second-level defender flows to the ball and meets it AT the line;
        # crossing before the ball does is how a linebacker takes himself out of the play,
        # and shooting a gap on purpose is a blitz, which the front already expresses through
        # `FillGap`.
        #
        # ⚠️ MEASURED, WITHOUT IT THE INTERCEPT IS TOO GOOD. The earliest point a linebacker
        # can meet a back who is still gathering at the mesh is the MESH, so he arrived there
        # at full speed on the tick after the snap: contact landed head-on two feet BEHIND
        # the line on 60% of every carry in the league, at p25, p50 and p75 all within a tenth
        # of a yard of each other. A spike that tight is a collision that happens the same way
        # every time, which is a geometry, not a distribution.
        self.holding = False
        if not self.crossed:
            if a.x >= field.los and mark.x < field.los:
                self.holding = True
                return (max(field.los, p[0]), p[1])
            self.crossed = mark.x >= field.los
        # ⚠️ HE CHOOSES BETWEEN THE BALL AND HIS LEVERAGE, and it is a choice rather than a
        # rule. Leverage was applied unconditionally, so a defender who could see help ALWAYS
        # deferred -- which is why building sight made `vision` come out backwards: seeing more
        # team-mates could only ever make him hang back. Wanting the ball is a want now.
        if not PURSUIT_LEVERAGE_ENABLED or self.desire(a, field) == 'ball':
            return routeAround(a, field, at, p)
        return routeAround(a, field, at, pursuitLeverage(field, a, mark, p))

    def desire(self, a, pic) -> str:
        """Trust the structure, or go and get him.

        ⚠️ DISCIPLINE DECIDES THE ANSWER, NOT THE QUALITY. A disciplined man believes somebody
        else has the other side and takes his leverage; an undisciplined one backs himself and
        attacks the ball. Both are wrong sometimes, which is what makes it a decision --
        leverage with nobody actually there is a free lane, and attacking with help already in
        place is two men in one gap.

        ⚠️ SEEN help, not real help. A man he cannot see cannot reassure him, which is what
        makes `vision` worth having here instead of the handicap it currently is.
        """
        d = max(0.0, min(1.0, (float(getattr(a, 'discipline', 80.0)) - 60.0) / 40.0))
        helpers = len(_pursuers(pic, a)) if hasattr(pic, 'side') else 0
        want = DESIRE_LEVERAGE_BASE + DESIRE_LEVERAGE_PER_HELPER * min(3, helpers)
        return 'leverage' if d >= 1.0 - want else 'ball'


# ⚠️ 99.0 WAS AN OFF SWITCH WEARING A NUMBER, AND IT COST THE RUN ITS ENTIRE MIDDLE. The attack
# test is `(a.x - carrier.x) <= cushion`, so at 99 it is ALWAYS true: the one deep defender in
# this league charged the ball every tick and never held depth behind the play. With no last
# line, anybody who cleared the front was gone -- measured, of 125 carries gaining 8+ yards
# **88 were never touched by any defender and every one of them went exactly 75.0**, the length
# of the field. The yards ran 8.0, 8.1, 8.2, 8.3 ... then nothing at all until 75.
#
# ⚠️ SO THE "HOLLOW MIDDLE" WAS NEVER A SUPPLY PROBLEM. It was a hard boundary at ~10 yards
# where tackling stopped existing. At a real cushion the band fills from carries that used to
# die at the line: 7-15 goes **3.4% -> 13.2%** and shape error 0.1343 -> 0.0847.
#
# ⚠️ AND A CUSHION OF 20 MEASURES IDENTICALLY TO 99 -- both mean "always attack" -- so a sweep
# that does not go below ~15 reads this constant as inert.
# ⚠️ THERE IS A CLIFF JUST ABOVE THIS. At 19 the whole distribution collapses (band error 3.9
# -> 48.7): the test is `(a.x - carrier.x) <= cushion`, so a cushion wide enough to always be
# true is the `= 99.0` off-switch returning under a plausible-looking number. Anything past ~17
# stops being a cushion and becomes "always attack".
LAST_LINE_CUSHION = 14.04    # yards of ball he keeps in front of him before he attacks
# ⚠️ A SAFETY WHO COMES ON HIS READ FILLS THE ALLEY, NOT THE LINE. Coming on the read with his aim
# allowed down to the line of scrimmage, he overran the play: measured, 40+ yard runs rose 8.0%
# -> 10.0%, because the last man met the back at the line and there was no one behind him.
LAST_LINE_FIT_DEPTH = 5.0
LONE_SAFETY_IS_POST = True   # with one deep man he keeps his depth; the rolled-down safety fills (`LastLine._alley`)
LAST_LINE_HOLD = 15.80       # ...and the depth the last man holds while he reads

# ⚠️ THE TRIGGER IS A WANT, NOT A DISTANCE. A pure cushion test makes every deep man in the
# league identical: the ball reaches 14.04 yards and all of them attack on the same tick, so
# the one position whose entire job is a judgement call had no judgement in it. What he is
# really deciding is whether the front has him covered -- and the cost runs both ways, because
# honest kinematics mean a safety who comes downhill early cannot get his depth back if he is
# wrong, and one who never comes is the spectator this class was written to stop being.
#
# ⚠️ IT COUNTS **SEEN** BODIES, which is the whole reason this belongs in the Picture era. A
# safety with poor instinct misreads where his help is standing and a narrow one does not see
# it at all, so the same board produces a different decision for a different man -- and neither
# of them is reading the real field.
LAST_LINE_TRIGGER_EARLY = 6.0      # extra yards of cushion he will give up to come downhill
LAST_LINE_TRIGGER_BASE = 0.92      # how willing he is when nobody is left in front of the ball
LAST_LINE_TRIGGER_PER_BODY = 0.30  # ...and how much each body in front talks him out of it


@dataclass
class LastLine(Objective):
    """The deep man: hold your cushion, and only attack once the ball comes into it.

    ⚠️ THIS MEASURED BYTE-IDENTICAL TO NO CHANGE UNDER THE OLD MOVEMENT and is worth having
    only now. With the acceleration term double-counted every defender overshot his aiming
    point anyway, so a floor on his depth never bound and three separate variants of "the
    safety does not trail the ball" produced the same league to the yard. Honest kinematics
    are what make a cushion a real thing a player can hold.

    ⚠️ AND IT PREDICTED WITH THE WRONG PAIR, WHICH IS WHY THE DEEP HELP NEVER ARRIVED.
    `interceptPoint` wants yards per SECOND and was handed `mark.vx`/`.vy` -- a per-SLICE
    displacement, about a quarter of it -- so every pursuer aimed a quarter of the way to
    where the carrier would be. `moveToward` says so in bold ("ANYTHING THAT PREDICTS FORWARD
    MUST USE THIS ONE"), and four sites did it anyway, this one among them. Measured before
    the fix: over 11,884 completions the safety made **184 tackles, 1.8%**, and no linebacker
    made one at all.

    ⚠️ IT IS THE MIRROR OF `FillGap`, ONE LAYER BACK. That objective exists because giving
    every defender `PursueBall` on a run sends all nine at the ball and calls it a defense;
    the same mistake at the back of the field is a safety who is level with the carrier by
    the third turn, which is what left 504 of 575 long runs finishing at exactly 75 yards.
    """
    # ⚠️ NOT `= LAST_LINE_CUSHION`. A dataclass default is captured at CLASS DEFINITION, so
    # assigning the module global changes nothing -- which is the exact trap
    # `fit._checkSettable` refuses to fit, and it is why this constant had never been swept in
    # the life of the project. `None` means "ask the module", so the global is live.
    cushion: Optional[float] = None
    # ⚠️ HOLD AT A DEPTH, NOT WHERE HE HAPPENS TO BE STANDING. Without this the objective holds
    # `a.x`, so a defender's discipline is decided by his ALIGNMENT -- which is shared with the
    # passing game, so giving the run a second level would have meant moving a pass rusher.
    depth: Optional[float] = None
    attacking: bool = False          # the ball is inside his cushion and he has come for it
    # ⚠️ THE DEEP MAN COMES ON HIS READ, NOT ON A DISTANCE (owner, 2026-09-24, pursuit: *"lets
    # try triggering the safety on his read"*). Holding until the ball was inside a 14-20 yard
    # cushion made him wait about a second past the read he had already made, and then start
    # from a standstill: measured, 3.6 yd/s as the ball crossed the line on the 40+ runs, with
    # nobody else in front of the back. This job only goes live once `ReadRun` hands it over --
    # which IS the read -- so `onRead` attacks from the first moment he has it. The second
    # level keeps its cushion; it is the man filling a gap, not the last one.
    onRead: bool = False
    role: Optional[str] = None       # 'alley' or 'post' once two deep men have split the run

    def look(self, a, field, at):
        return eyesOnTheBall(a, field)

    def facing(self, a, field, at):
        """Square to the ball while he can get where he is going on a shuffle; open up and run when
        he cannot.

        ⚠️ HIS HIPS FOLLOWED HIS FEET (owner, 2026-09-27, play 1225: the back *"changes direction
        (barely) and it takes almost a full second for the safety to redirect"*). With no facing the
        last man opened to the sideline and sprinted across at 8 yd/s to a spot in the back's lane
        with the back still twelve yards off -- so a small cut left him braking from a sprint AND
        swinging his hips round. A safety fills the alley square, shuffling, and opens only when the
        shuffle will not get him there in time: the corner's flip (`CoverMan.facing`), on the run
        side, with the same margin.
        """
        # ⚠️ MIRRORING TOO, NOT ONLY ATTACKING: in 1225 the sprint to the sideline was the cushion
        # phase, matching the back's lateral position at his depth -- which is shuffling in front
        # of the ball, the thing a square stance is for.
        if not LAST_LINE_SQUARE:
            return None
        who = getattr(field, 'ballCarrier', None)
        c = field.get(who) if who else None
        aim = getattr(a, 'heldTarget', None)
        if c is None or aim is None:
            return None
        dx, dy = c.x - a.x, c.y - a.y
        n = _m.hypot(dx, dy)
        if n < 1e-6:
            return None
        react = float(getattr(a, 'reaction', REACTION_SECONDS))
        # how long before the ball is on him: the back's downfield speed against the ground between them
        t = max(react, (a.x - c.x) / max(1.0, getattr(c, 'vxs', 0.0))) if a.x > c.x else react
        need = _m.hypot(aim[0] - a.x, aim[1] - a.y) / t
        if need > a.topSpeed * FACING_LATERAL * COVER_FLIP_MARGIN:
            return None                           # the shuffle will not get him there: he runs
        return (dx / n, dy / n)

    def pace(self, a, field):
        """While he mirrors, how long he has: until the ball reaches his depth.

        ⚠️ HE MIRRORED AT A SPRINT (owner, 2026-09-27, play 1225). Holding his depth he matched the
        back's lateral position at full speed, 8 yd/s across the field to stay level with a back
        twelve yards away who had not picked a lane -- so the back's first cut left him braking
        from a sprint. The mirror is a deadline, like the back's own mesh (`CarryTheBall.pace`):
        be in the lane when the ball gets here, and keep the legs to go either way until then.
        """
        if not LAST_LINE_PACED or self.attacking:
            return None
        who = getattr(field, 'ballCarrier', None)
        c = field.get(who) if who else None
        if c is None:
            return None
        # ⚠️ ONLY WHILE THE BACK STILL HAS SOMEBODY TO GET AROUND (owner, 2026-09-27: *"make it
        # depend on situation"*). Paced everywhere, the mirror lost the straight run (40+ runs 0.9%
        # -> 1.6%); at a sprint everywhere, it lost the cut. What makes a back change lanes is a
        # defender he has to beat first -- so while one is in front of him his lane is still open
        # and the last man stays balanced, and once nobody is, the back runs his line and the last
        # man sprints to meet it.
        if LAST_LINE_PACE_WHILE_HELPED and self.helpInFront(a, field, c) == 0:
            return None
        gap = self.holdAt(a, field) - c.x
        if gap <= 0.0:
            return None
        react = float(getattr(a, 'reaction', REACTION_SECONDS))
        # ⚠️ THE SOONEST THE BALL COULD GET HERE, NOT WHEN IT WOULD AT ITS PRESENT SPEED: a back
        # accelerates out of the line, and a deadline read off his current speed made the mirror
        # late (measured: 40+ runs 0.9% -> 1.5%). He knows how fast the man is off the report.
        rate = (field.rating if hasattr(field, 'rating')
                else (lambda sl, n, d=8.0: float(getattr(field.get(sl), n, d))))
        fastest = max(1.0, getattr(c, 'vxs', 0.0), rate(who, 'topSpeed', 8.0))
        return max(react, gap / fastest)

    def arrive(self, a, field) -> bool:
        """He holds his cushion as a spot, and attacks THROUGH the ball (see `PursueBall.arrive`) --
        unless the ball is coming straight at him, when he breaks down (`breakingDown`)."""
        return not self.attacking or breakingDown(a, field)

    def reach(self) -> float:
        return LAST_LINE_CUSHION if self.cushion is None else self.cushion

    def trigger(self, a, pic) -> float:
        """The cushion he is actually keeping, once he has decided what he wants to do."""
        r = self.reach()
        if self.desire(a, pic) == 'attack':
            return r + LAST_LINE_TRIGGER_EARLY
        # ⚠️ THE POST DOES NOT SPEND HIS DEPTH WHILE HELP IS STILL IN FRONT (owner, 2026-09-24,
        # the missing middle). His cushion was fitted when one safety did both jobs, and from his
        # hold it fired the moment a runner crossed the line -- so the post met him at five to ten
        # yards alongside the alley player and the 10-20 band stayed empty. Until his own read says
        # he is the last man, he gives ground to the fit depth and no further.
        if self.role == 'post':
            return LAST_LINE_FIT_DEPTH
        return r

    def desire(self, a, pic) -> str:
        """Come downhill, or keep the cushion.

        ⚠️ DISCIPLINE IS THE ONE THING THAT KEEPS A LAST MAN BEHIND THE BALL. Everything about
        being a footballer says go and make the tackle; the coaching says you are the last one
        and nobody gets behind you. So discipline holds, and it holds HARDER the more help he
        believes is still in front -- a man who can see the ball has already cleared everybody
        is not being disciplined by staying deep, he is being late.

        ⚠️ AND HE CAN BE WRONG EITHER WAY. Coming early with the front still intact spends the
        depth he cannot buy back, so a cutback or a bounce outside runs through where he was
        standing; staying when he is genuinely the last man is the 75-yard run this class
        exists to prevent.
        """
        d = max(0.0, min(1.0, (float(getattr(a, 'discipline', 80.0)) - 60.0) / 40.0))
        carrier = pic.carrier() if hasattr(pic, 'carrier') else None
        if carrier is None:
            return 'cushion'
        front = self.helpInFront(a, pic, carrier)
        want = LAST_LINE_TRIGGER_BASE - LAST_LINE_TRIGGER_PER_BODY * min(3, front)
        return 'attack' if d <= want else 'cushion'

    def helpInFront(self, a, pic, carrier) -> int:
        """How many teammates are between the ball and him who could make the play first.

        ⚠️ HELP IS A MAN WHO CAN GET TO THE BALL BEFORE THE BALL GETS TO YOU (2026-09-27). Every
        unblocked teammate between the ball and him counted, a corner fifteen yards across the
        field included -- which mattered once his eyes were on the ball (`eyesOnTheBall`): he
        finally saw that corner, counted him, and held his cushion (measured: 19% fewer safeties
        came, and 10+ runs went 4.0% -> 6.0%). The rule had been living off his blindness.
        """
        front = 0
        horizon = (a.x - carrier.x) / max(1.0, getattr(carrier, 'vxs', 0.0)) if a.x > carrier.x else 0.0
        for t in (pic.side(a.side) if hasattr(pic, 'side') else ()):
            if t.slot == a.slot or t.engagedWith is not None:
                continue
            if carrier.x < t.x < a.x:
                if LAST_LINE_REAL_HELP and not _canHelp(pic, t, carrier, horizon):
                    continue
                front += 1
        return front

    def holdAt(self, a, field) -> float:
        return a.x if self.depth is None else max(a.x, field.los + self.depth)

    def _alley(self, a, field, my) -> bool:
        """Is he the one who fills, or the one who stays deep.

        ⚠️ ONE ALLEY, ONE POST (owner, 2026-09-24, the missing middle). Both deep men filled on the
        read, to five yards off the line, so a run through the front was met at five to ten yards
        and a miss there had nobody behind it: the 5-10 band was fat, 20+ was fat, and 10-20 was
        empty. Run defense splits them -- the safety on the ball's side fills the alley, the other
        keeps his depth and is the last line, where the touchdown-saving tackle ten to twenty
        yards downfield comes from. Latched once decided, and both men decide off the same
        positions, so they cannot both take the same job.
        """
        if self.role is None:
            real = getattr(field, 'field', field)
            mates = [m for m in real.side(DEFENSE)
                     if m.slot != a.slot and isinstance(liveObjective(m), LastLine)
                     and liveObjective(m).onRead]
            mine = abs(a.y - my)
            # ⚠️ A LONE DEEP MAN IS THE POST (2026-09-30). With the second safety rolled down into the box
            # (a run read: eight in the box, one high) there is nobody to split with, and `all()` of an
            # empty list is True -- so the ONLY deep man took the alley, filled to five yards, and nobody
            # was left behind the play: traced, the back bounced outside past him at 1.9s and ran 37 yards
            # with the safety chasing from behind. The rolled-down safety is the alley player then.
            if not mates and LONE_SAFETY_IS_POST:
                self.role = 'post'
                return False
            self.role = 'alley' if all(mine < abs(m.y - my) or
                                       (mine == abs(m.y - my) and a.slot < m.slot)
                                       for m in mates) else 'post'
        return self.role == 'alley'

    def intent(self, a, field) -> str:
        who = field.ballCarrier
        m = field.actors.get(who) if who else None
        return 'close' if m is not None and (a.x - m.x) <= self.reach() else 'deep'

    def target(self, a, field, at):
        who = field.ballCarrier
        if not who or who not in field.actors:
            return None
        mark = field.actors[who]
        mx, my = at(who)
        # ⚠️ HE ATTACKS WHEN THE BALL IS HIS PROBLEM, NOT BEFORE. Holding depth for the whole
        # play is not a defender, it is a spectator -- and holding it RELATIVE to a carrier
        # who keeps coming means he retreats forever and never makes a tackle.
        # ⚠️ COMING DOWNHILL IS A COMMITMENT (owner, 2026-09-24, pursuit). The trigger reads how
        # many teammates are in front of the ball, and that count flickers as blocks form -- so
        # the last man attacked, retreated to his cushion and attacked again, turning his hips
        # each time. Traced on a 75-yard run he never got above 4.6 yd/s in the two seconds that
        # mattered. Once he has come, he keeps coming.
        onRead = self.onRead and self._alley(a, field, my)
        if onRead or self.attacking or (a.x - mx) <= self.trigger(a, field):
            self.attacking = True
            p = pursuitSpot(a, mark, field)
            # ⚠️ AND HE DOES NOT CHASE INTO THE BACKFIELD. While the ball is behind the line the
            # carrier is pressing, cutting and meshing, and his velocity projected six seconds on
            # put the aim eighteen yards deep in the offense's backfield one moment and at the
            # sideline the next. The last man fills the lane the ball will come through.
            if mx < field.los:
                p = (max(p[0], field.los + (LAST_LINE_FIT_DEPTH if onRead else 0.0)), p[1])
            # ⚠️ HE KEEPS THE BALL ON HIS OUTSIDE SHOULDER (owner, 2026-09-27, play 1225: the safety
            # *"drift[s] towards the sideline for far too long"*). Aimed at the meeting point itself, he
            # ran along the back's early line toward the boundary -- to y +3.8 when the back was at
            # +3.4 -- and the back cut back inside to +1 and then -3 with the safety still going the
            # other way at 8 yd/s. A last man fitting the run attacks from the inside out, so a
            # cutback runs into him and an outside run is still in front of him: while the carrier is
            # coming at him, his point sits the leverage distance inside the ball's line.
            if LAST_LINE_INSIDE_OUT and mx < a.x:
                inside = -1.0 if my > 1.0 else (1.0 if my < -1.0 else (-1.0 if mark.vys > 0.0 else 1.0))
                p = (p[0], p[1] + inside * PURSUIT_LEVERAGE_YARDS)
            return routeAround(a, field, at, p)
        # Until then he mirrors the ball laterally and gives up no ground -- from the inside, like his
        # attack, so he is not already outside the ball when it cuts back (see above).
        if LAST_LINE_INSIDE_OUT and mx < a.x:
            inside = -1.0 if my > 1.0 else (1.0 if my < -1.0 else (-1.0 if mark.vys > 0.0 else 1.0))
            return (self.holdAt(a, field), my + inside * PURSUIT_LEVERAGE_YARDS)
        return (self.holdAt(a, field), my)


# ⚠️ CONTAIN IS THE SECOND DEFENSIVE VERB, AND IT IS THE ONE THE MEASUREMENTS ASKED FOR.
# Handoff 3j recorded the secondary collapsing the line completely -- by the third turn every
# defensive back is BEHIND the ball, and 504 of 575 long runs finish at exactly 75 yards. That
# is not a pursuit bug, it is a MISSING JOB: `PursueBall` converges on the ball, so when the
# corners converge the outside lanes go clean, `daylightLane` reads them as daylight, the back
# bounces into the space the defense just vacated, and there is nobody left in front of him.
#
# ⚠️ IT WORKS THROUGH THE CARRIER'S READ BEFORE IT WORKS THROUGH A TACKLE. A contain defender
# who holds width is a body in the outside lane, so `laneClearance` prices that cut honestly
# and the back cuts BACK -- which is what forcing the ball inside means. A verb that only ever
# mattered when it made a tackle would be a tackle bonus wearing a name.
CONTAIN_LEVERAGE = 2.6      # yards outside the ball he keeps his shoulder
CONTAIN_CUSHION = 1.2       # yards upfield of the ball he stays, so he is never outrun

# ⚠️ OFF, AND NOT BECAUSE OF FIXTURES THIS TIME -- THE MODEL HAS NO OUTSIDE RUN TO CONTAIN.
# Measured over 1,800 real carries: the ball carrier's widest point in the whole play is p50
# 1.8 yards, p90 3.7, p99 6.7, and a maximum of 7.2 -- he was NEVER once wider than eight
# yards. The corners align at -18.0 and +16.0, so a contain defender is ten yards outside the
# widest place the ball has ever been and his leverage can never bind.
#
# ⚠️ AND TURNED ON IT MEASURABLY HURTS, WHICH IS THE SAME FACT FROM THE OTHER SIDE. With no
# edge to set, `CONTAIN_LEVERAGE` is simply a WORSE PURSUIT ANGLE than the intercept point --
# he aims 2.6 yards to the side of a man he was already going to cut off. Over three seeds it
# took twenty-plus-yard runs from 4.1% to 4.9% and ypc from 4.38 to 4.86, by removing the only
# two defenders with any width from the chase.
#
# ⚠️ THE REAL FINDING IS UNDER IT: THE RUN GAME HAS ONE DIMENSION. `DAYLIGHT_LANES` reaches
# +/-3.2 yards and the widest called gap is +/-7.5, so every carry in this league is a
# north-south collision at the called hole and the entire perimeter is scenery. That is also
# why 96% of carries are decided AT the line (only 23 of 548 short runs ever reach los+3) and
# why there is no 4-6 yard band: through the front or not, with nothing in between.
#
# ⚠️ SO THE UNLOCK IS A SECOND RUN CONCEPT, NOT A TUNE. A sweep or a toss is a different PLAY,
# not an emergent bounce, and production already carries the concepts (`RUN_CONCEPTS`). Widening
# `DAYLIGHT_LANES` to make contain pay would be fitting the carrier to justify the defender.
CONTAIN_ENABLED = False
# ⚠️ THE CORNERS' RUN FIT IS CONTAIN ON EVERY RUN, NOT ONLY ON A SWEEP (2026-09-28). The note above
# measured contain as a worse pursuit angle when every carry was a collision at the called hole; the
# run game has since grown sweeps, counters and a perimeter, and the corners were the one position
# still told simply to chase the ball. His alley is the lane outside the widest front gap (`GAPS`),
# at his leverage -- read off the gaps rather than restated, so it moves if they do.
CONTAIN_LEADS_TO_INTERCEPT = True   # the edge is set where he can meet the ball, not where it was (`Contain`)
CORNER_RUN_FITS = True
# ⚠️ TRIED AND OFF (2026-09-30): leading the ball's drift by his reaction put the corner wider and the back cut
# back inside him into space the pursuit had not reached -- 2,000 carries, sweep 20+ runs 6.2 -> 8.1%, all
# runs 20+ 4.7 -> 5.7%. The edge is lost to cutbacks more than to width.
CONTAIN_LEADS_THE_BALL = False    # the force player keeps leverage on where the ball is heading (`Contain.target`)
# ⚠️ ONCE THE BALL TURNS UP INSIDE HIM, THE FORCE PLAYER MAKES THE TACKLE (owner, 2026-10-03: *"yes lets try those
# fixes"*). He squeezed at a fixed `CONTAIN_LEVERAGE` outside the ball for the whole play, so a back who turned up the
# field inside him was shadowed, never met: traced, a 66-yard sweep ran up the field four yards inside a corner who kept
# exactly his leverage and his cushion all the way, waiting on a pursuit that never came. The leverage is what keeps
# the ball from getting OUTSIDE him; once it is through the line and still inside, there is no outside left to give
# up, and he closes to meet it -- on its outside shoulder (`CONTAIN_SQUEEZE_SHOULDER`), so a cut back outside still
# runs into him rather than past him.
CONTAIN_SQUEEZES_TO_TACKLE = True
# ⚠️ AND HE DOES NOT GIVE UP HIS WIDTH BEFORE THE BALL HAS SHOWN WHERE IT IS GOING (2026-10-03). In the backfield his
# point was the alley outside the widest front gap -- eight yards wide -- so a corner aligned at sixteen came INWARD to
# it while the back was still taking the toss: traced, he was moving in at 2.7 yd/s at 0.9 s, the receiver stalking him
# arrived OUTSIDE him (13.0 wide to his 12.7), and the sweep went round both. A force player comes downhill outside
# in: while the ball is behind the line he holds his own width, and squeezes once it commits (`CONTAIN_SQUEEZES_TO_TACKLE`).
CONTAIN_HOLDS_WIDTH = False
# ⚠️ THE EDGE IS SET AT THE LINE, AND THE FRONT HAD NOBODY THERE (owner, 2026-10-03: *"yes build the edge defenders"*).
# The ends line up in the C gaps (3.6 yards out), the two off-ball men sit over the tight ends (3.5 out, 4.5 deep), the
# corners at 16-18: on a sweep nobody between 5 and 16 yards wide had an outside job. Measured over 200 sweeps, the
# widest man on the line held the edge twice -- inside the back 131 times, blocked 65 -- and an eight-man box gave up
# MORE (8.7-9.2 ypc), because the extra man went inside too. In a real front somebody always owns the outside gap, and
# his job is contain: the first layer of the edge, with the corner the second (`edgeSetters`).
#
# So each side's EDGE DEFENDER (`boxEdges`: the widest man in the box who is not a down lineman, a deep safety or the
# corner) takes `Contain` as his run job, anchored at the outside gap (`EDGE_ALLEY_GAP`) rather than the corner's alley:
# against an inside run he sits on that gap at the line and squeezes once it commits, so he is still a run fitter; on a
# sweep he widens with the ball and keeps it inside him. His PASS job is untouched -- `ReadPlay` gives him this only
# once he reads run, which is also how play-action catches him.
EDGE_DEFENDERS = True
EDGE_ALLEY_GAP = 'D'              # the gap the edge defender owns at the line
# ⚠️ ...BUT ONLY WHEN THE BALL COMES OUTSIDE (2026-10-03). Given contain on EVERY run, the two edge defenders -- two of
# the three off-ball backers -- left their run fits for the outside gap on inside runs too, and the box lost two
# tacklers: all runs (3,000) 5.47 -> 7.12 ypc, stuffs 14.0 -> 7.5%. He plays his run fit until the ball, projected
# `EDGE_READ_AHEAD` seconds on, is outside the tackle on his side (`EDGE_TRIGGER_GAP`), then sets the edge for the rest
# of the play (`EdgeFit`). An inside run never asks him to.
EDGE_TRIGGER_GAP = 'C'
EDGE_READ_AHEAD = 0.5             # seconds of the ball's drift he reads ahead (designed)
# ⚠️ OFF, MEASURED WORSE (400 sweeps, seed 7): 7.55 -> 8.33 ypc. He no longer came inside the back (66 -> 34 of 300)
# but stayed wide and late -- "outside but behind him" 31 -> 59, at 10 yards a carry. The corner is not the first
# layer of the edge: on a sweep the edge is set at the line (the end), and only 2 sweeps in 300 had him holding it.
CONTAIN_SQUEEZE_SHOULDER = 0.5    # yards outside the ball he arrives: his outside arm free, the ball on his inside
# ⚠️ ONCE THE BALL IS IN HIS REACH HE TAKES IT, BEHIND THE LINE OR NOT (owner, Film Room 2026-10-04, sweep 9: *"the corner is
# right in front of the RB, but keeps running toward the sideline in step with the RB when they could be stopping them
# there"*). Holding a yard past the line outside a back bouncing wide behind it, he mirrored him to eighteen yards wide,
# two yards away, and never closed. Within a linebacker's tackling range (`FIT_TACKLE_RANGE`) he stops holding and
# comes at the ball's outside shoulder.
CONTAIN_TACKLES_IN_REACH = True
# ⚠️ THE EDGE HAS LAYERS: THE INSIDE MAN SQUEEZES, THE OUTSIDE MAN CONTAINS (owner, Film Room 2026-10-04, sweep 77: *"the DE
# and CB1 just keep moving toward the sideline instead of attacking the runner"*). The edge defender and the corner were
# both told to keep the ball inside them, so both held outside it at the line and mirrored a back running across six
# yards deep, and neither came at him. With a free teammate further outside him (not behind the ball), a contain man is
# not the last layer: he squeezes its outside shoulder and turns it back in, and the outer man keeps the edge.
CONTAIN_LAYERS = True
CONTAIN_CLOSES_DOWNHILL = True   # the last contain man meets the ball where it will be, leverage outside it (`Contain`)
CONTAIN_LAYER_MARGIN = 1.0        # yards further outside a teammate must be to be the outer layer (no flip-flop)
# ⚠️ OFF, MEASURED WORSE (300 sweeps): squeezing as soon as the ball is outside the box, from wherever he is, sent the
# force player crashing a toss back seven yards deep -- stuffed 29.7% -> 62.0%, 1.81 ypc.
CONTAIN_SQUEEZES_OUTSIDE_THE_BOX = False


@dataclass
class Contain(Objective):
    """Set the edge: keep the ball inside you, and squeeze it back to the pursuit.

    ⚠️ THE WIDE DEFENDERS WERE RUNNING THE SAME OBJECTIVE AS THE FRONT SEVEN. A corner
    eighteen yards outside the ball and a linebacker four yards behind it were both told
    "pursue", which for the corner means abandon the sideline and converge -- so the defense
    answered every carry by emptying the one part of the field the back could still get to.

    ⚠️ HE SQUEEZES, HE DOES NOT CHASE. His point is the ball plus leverage: `CONTAIN_LEVERAGE`
    yards to his own side of it and `CONTAIN_CUSHION` yards upfield. That closes as the carrier
    advances, so the edge tightens through the play rather than sitting at a fixed width, and
    he cannot be beaten to the sideline by anyone he can see.

    ⚠️ AND ONCE HE IS BEATEN HE IS BEATEN. If the ball gets genuinely outside his shoulder the
    edge is gone and there is nothing left to contain, so he turns and runs the best angle he
    has -- which is `PursueBall`, and which is why that is the fallback rather than a second
    implementation of it. The flag is sticky on purpose: recovering the edge after losing it is
    a thing this model should not let a defender do for free.
    """
    leverage: float = CONTAIN_LEVERAGE
    cushion: float = CONTAIN_CUSHION
    beaten: bool = False
    alley: Optional[float] = None    # how wide he holds while the ball is in the backfield (default: the corner's)

    def intent(self, a, field) -> str:
        return 'pursue' if self.beaten else 'contain'

    def _outerLayer(self, a, field, mark, sgn) -> bool:
        """Is a free teammate further outside than him, and not behind the ball -- the outer layer of the edge (`CONTAIN_LAYERS`)."""
        mine = a.y * sgn
        for d in field.side(DEFENSE):
            if d.slot == a.slot or getattr(d, 'engagedWith', None) is not None or getattr(d, 'downFor', 0.0) > 0.0:
                continue
            if d.y * sgn > mine + CONTAIN_LAYER_MARGIN and d.y * sgn > mark.y * sgn and d.x > mark.x - 1.0:
                return True
        return False

    def target(self, a, field, at):
        who = field.ballCarrier
        if not who or who not in field.actors:
            return None
        mark = field.actors[who]
        mx, my = at(who)
        sgn = 1.0 if a.y >= 0.0 else -1.0
        if self.beaten or (my - a.y) * sgn > 0.0:
            self.beaten = True
            p = pursuitSpot(a, mark, field)
            return p
        # ⚠️ OUTSIDE WHERE THE BALL IS GOING, NOT WHERE IT IS (2026-09-30), the tackle's lesson against the edge
        # (`EDGE_SET_ON_HIS_LINE`). He re-aims on his reaction, and a sweep drifting wide at 3-4 yd/s left his
        # squeeze a step inside it: traced (run 39), he came down into his alley at -7.8 while the back was
        # still bouncing out to -9, the ball got outside his shoulder at 3.19s and the edge was gone. Only the
        # ball's drift toward HIS side counts -- a ball cutting back inside is the pursuit's problem.
        drift = getattr(mark, 'vys', 0.0) * max(0.0, getattr(a, 'reaction', 0.0)) if CONTAIN_LEADS_THE_BALL else 0.0
        if CONTAIN_LEADS_TO_INTERCEPT:
            # ⚠️ HE SETS THE EDGE WHERE HE CAN MEET THE BALL, NOT A STEP INSIDE WHERE IT WAS (owner, 2026-09-30, Film Room
            # 1028: *"the corner is making a bee line to the LOS to intercept, but takes a weird angle and doesnt get
            # anywhere close to the runner"*). His point was the ball as he last saw it plus his leverage, and a sweep
            # going across at eight yards a second is two yards past that by the time he gets there -- so he came down
            # inside the runner's path and the runner bounced outside him. The stalk had the same fault and the same
            # answer: lead the man by the time it takes to meet him (`interceptWhen`). Only drift toward HIS side.
            t = interceptWhen(a, mark, horizon=STALK_LEAD_HORIZON)
            if t is not None:
                drift = getattr(mark, 'vys', 0.0) * t
        los = getattr(field, 'los', None)
        outsideBox = CONTAIN_SQUEEZES_OUTSIDE_THE_BOX and sgn * my > max(abs(g) for g in GAPS.values())
        inReach = CONTAIN_TACKLES_IN_REACH and _field.distance(a.pos, (mx, my)) <= FIT_TACKLE_RANGE
        layered = (CONTAIN_LAYERS and getattr(mark, 'vys', 0.0) * sgn >= FLOW_READ_SPEED     # the ball coming his way
                   and self._outerLayer(a, field, mark, sgn))
        if CONTAIN_SQUEEZES_TO_TACKLE and los is not None and (mx >= los or outsideBox or inReach or layered):
            # through the line and still inside him: meet it on its outside shoulder
            px, py = pursuitSpot(a, mark, field)
            lo, hi = sidelines(field)
            py = sgn * max(sgn * py, sgn * my) + sgn * CONTAIN_SQUEEZE_SHOULDER
            return (px, max(lo + 0.5, min(hi - 0.5, py)))
        if (CONTAIN_CLOSES_DOWNHILL and los is not None and mx < los - 0.5
                and getattr(mark, 'vys', 0.0) * sgn >= FLOW_READ_SPEED):
            # ⚠️ THE LAST MAN ON THE EDGE CLOSES DOWNHILL, OUTSIDE IN (owner, 2026-10-04: *"yes model the force player closing
            # downhill"*; Film Room sweep 9). Held a yard past the line and matching the ball across, he mirrored a back
            # bouncing wide six yards deep until the back outran him to the sideline. He goes to meet the ball where it
            # will be, his full leverage outside it, so the outside closes and the back has to turn up inside him; the
            # tackle is still the in-reach rule's (`CONTAIN_TACKLES_IN_REACH`). ⚠️ NOT THE SQUEEZE: aimed half a yard off
            # the ball from wherever he was, he crashed the backfield (`CONTAIN_SQUEEZES_OUTSIDE_THE_BOX`, 62% stuffed).
            t = interceptWhen(a, mark, horizon=STALK_LEAD_HORIZON)
            if t is None:
                t = closestApproachWhen(a, mark, STALK_LEAD_HORIZON)
            px, py = markAt(mark, t, sidelines(field))
            lo, hi = sidelines(field)
            y = sgn * max(sgn * py, sgn * my) + sgn * self.leverage
            return (min(px + self.cushion, los + self.cushion), max(lo + 1.0, min(hi - 1.0, y)))
        y = my + max(0.0, sgn * drift) * sgn + sgn * self.leverage
        if CORNER_RUN_FITS and los is not None:
            # ⚠️ HE FITS OUTSIDE-IN, AND WHILE THE BALL IS IN THE BACKFIELD HE HOLDS THE ALLEY (owner,
            # 2026-09-28: *"give corners their run fits"*). Squeezing on "the ball plus leverage" from
            # the snap sent a corner eighteen yards wide on a straight diagonal to an inside run --
            # the pursuit angle `Contain` was meant to replace, shifted a few yards -- and it beat his
            # stalking receiver to the crossing point: 80% of receiver-on-corner blocks were taken
            # at the corner's back. A force player owns the lane outside the widest gap. He comes
            # DOWNHILL in it, keeping the ball on his inside shoulder, and squeezes only once the
            # ball has committed to a hole at the line -- which is what puts him in front of the
            # man stalking him rather than past him.
            if mx < los - 0.5:
                alley = self.alley if self.alley is not None else max(abs(g) for g in GAPS.values()) + self.leverage
                y = sgn * max(sgn * y, alley, sgn * a.y if CONTAIN_HOLDS_WIDTH else 0.0)
            mx = max(mx, los)
        lo, hi = sidelines(field)
        y = max(lo + 1.0, min(hi - 1.0, y))
        return (mx + self.cushion, y)


@dataclass
class EdgeFit(Objective):
    """An edge defender's run job: his ordinary fit (`inner`) until the ball comes outside the tackle on his side, then
    contain (`edge`) for the rest of the play (`EDGE_DEFENDERS`)."""
    inner: Optional[Objective] = None
    edge: Optional[Objective] = None
    setting: bool = False

    def _live(self, a, field):
        if not self.setting:
            who = field.ballCarrier
            mark = field.actors.get(who) if who else None
            if mark is not None and mark.side == OFFENSE:
                sgn = 1.0 if a.y >= 0.0 else -1.0
                ahead = mark.y + getattr(mark, 'vys', 0.0) * EDGE_READ_AHEAD
                if sgn * ahead > abs(frontGapY(EDGE_TRIGGER_GAP + '-right')):
                    self.setting = True
        return self.edge if self.setting else self.inner

    def intent(self, a, field):
        live = self.edge if self.setting else self.inner
        return live.intent(a, field) if live is not None else 'read'

    def target(self, a, field, at):
        live = self._live(a, field)
        return live.target(a, field, at) if live is not None else None

    def facing(self, a, field, at):
        live = self._live(a, field)
        return live.facing(a, field, at) if live is not None and hasattr(live, 'facing') else None

    def look(self, a, field, at):
        live = self.edge if self.setting else self.inner
        f = getattr(live, 'look', None) if live is not None else None
        return f(a, field, at) if f is not None else None

    def __getattr__(self, name):
        if name.startswith('_') or name in ('inner', 'edge', 'setting'):
            raise AttributeError(name)
        live = self.__dict__.get('edge') if self.__dict__.get('setting') else self.__dict__.get('inner')
        if live is None:
            raise AttributeError(name)
        return getattr(live, name)


def advance(v0: float, accel: float, top: float, seconds: float):
    """Distance covered and the speed reached, over `seconds` of acceleration up to `top`.

    ⚠️ THE MODEL COVERED DOUBLE THE CORRECT DISTANCE WHILE ACCELERATING, FROM ONE LINE.
    `moveToward` computed the end-of-step speed and then applied it across the WHOLE step:

        currentSpeed = min(top, currentSpeed + accel * seconds)
        step = currentSpeed * seconds

    Distance under constant acceleration is `v0*t + 0.5*a*t**2`; that is `(v0 + a*t)*t`, i.e.
    `v0*t + a*t**2` -- the acceleration term counted TWICE. Measured against a 1ms reference
    integration at league-average burst, a player starting from rest covered **3.33 yards
    where physics gives 1.67, exactly double**, and 1.23x on the second step. ⚠️ ONLY THE
    DISTANCE WAS WRONG. The SPEED trajectory was always right, so time-to-top-speed measured
    at a correct 1.37s and nothing looked broken -- which is how this survived every tuning
    pass in the engine's history.

    ⚠️ THE ERROR IS A PERMANENT HEAD START, NOT A WOBBLE. By the second turn the runner was
    2.8 yards further downfield than he could be, and since both are at top speed from there
    the gap never closes. Against a defense standing at 1.5 / 4.5 / 6.0 / 12.0 he cleared the
    linebacker AND the corner in one step: two of the three levels were never a tick he had
    to survive, which is the whole cause of the run game's 1-yard-or-a-touchdown shape.

    ⚠️ THE CAP IS PART OF THE INTEGRAL, NOT A CLAMP ON TOP OF IT. Reaching top speed partway
    through a step means accelerating for `(top - v0) / accel` of it and cruising for the
    rest; clamping the speed and multiplying would under-count that step instead, trading one
    error for its mirror.
    """
    seconds = max(0.0, seconds)
    if seconds <= 0.0:
        return 0.0, v0
    if accel <= 0.0 or v0 >= top:
        v = min(top, max(v0, 0.0))
        return v * seconds, v
    tc = (top - v0) / accel
    if tc >= seconds:
        return v0 * seconds + 0.5 * accel * seconds * seconds, v0 + accel * seconds
    return v0 * tc + 0.5 * accel * tc * tc + top * (seconds - tc), top


# ⚠️ NOBODY HOLDS TOP SPEED, AND THE SIM'S RUNNERS DID (owner, 2026-09-30: *"real runners dont just stay at
# their top speed the entire time, they probably have burst and then slowly decelerate"*). Measured (BDB 2022
# returns of 30+ yards, BDB 2021 catches with 20+ after): a carrier peaks 2.5-3.5s into the carry and then runs
# at 85-92% of that peak. Ours kept accelerating for seven seconds and held 98-100% of his rated top -- so a
# defender he had passed, re-accelerating from ~70% after turning, could never close, and could only lunge.
# The critical-speed model: every man can hold `CRITICAL_SPEED_SHARE` of his top indefinitely, and has a
# reserve of `SPRINT_RESERVE_YARDS` to spend above it. Running above that speed drains it, and his top slides
# toward the critical speed as it empties -- a time constant near 1.8s at a 9 yd/s top, the NFL fade.
# ⚠️ IT ONLY DRAINS WITHIN A PLAY: the reserve refills over minutes, not seconds, and every play builds fresh
# actors. And it applies to EVERYBODY -- a pursuer who has been jogging is fresher than a back who has been
# sprinting, which is how a runner gets caught from behind.
SPRINT_FATIGUE = True
CRITICAL_SPEED_SHARE = 0.88      # the share of his top a man can hold (NFL long carries plateau at 85-92% of peak)
CARRIER_EASES_WHEN_CLEAR = True  # a carrier who believes he is clear stops sprinting, as much as his discipline lets him (`CarryTheBall._homeFree`)
SPRINT_RESERVE_YARDS = 2.0       # yards he can run above that before it is spent (~2s at 1.1 yd/s above it)


@dataclass
class Actor:
    """One player, and where he is right now."""
    slot: str
    side: str
    x: float
    y: float
    speed: float = 80.0
    sprintReserve: float = SPRINT_RESERVE_YARDS   # yards above his critical speed still in his legs (`topSpeed`)
    assignment: Optional[object] = None      # a slot name, a Zone, or None
    objective: Optional[object] = None       # an Objective; outranks `assignment`
    engagedWith: Optional[str] = None        # slot of whoever has him blocked/held
    engagedSeconds: float = 0.0              # how long this block has been held
    # ⚠️ AN ACTOR CARRIED SPEED, AGILITY AND POWER AND NOTHING ELSE, which is why a run's
    # break-tackle contest was flair-blind and its defenders had no way to bring a man
    # down but their forty time. `creativity` and `xFactor` decide whether a carrier TRIES
    # a move and `tackling`/`discipline` decide whether it is resisted; without them on the
    # field the move model reaches the passing game and silently no-ops on every carry.
    creativity: float = 80.0
    xFactor: float = 80.0
    tackling: float = 80.0
    discipline: float = 80.0
    instinct: float = 80.0
    unblocked: bool = False                  # nobody is assigned to him — a free runner
    onTheLine: bool = False                  # did he ALIGN in the front
    # ⚠️ WHAT HE WEIGHS IS HIS POSITION, AND A SPECIAL-TEAMS SLOT NAMES NONE (2026-10-02). `ls`, `lg1`, `d3` are not in
    # `MASS_BY_SLOT`, so every man on a field goal weighed the default 225: the snapper and the guards, and the defense's
    # kicker rushing up the middle. A formation that knows who is where says so here; empty, it is his slot.
    body: str = ''
    hasBall: bool = False
    vx: float = 0.0                          # last tick's movement, for anticipation
    vy: float = 0.0
    agility: float = 80.0
    power: float = 80.0
    # ⚠️ `blocking` IS AN ATTRIBUTE AND IT DID NOT EXIST HERE, which is the silent-default
    # fault that already cost this engine `passRush`, `coverage` and `elusiveness`. Four
    # separate sites contested a block with `(power + agility) / 2`, so a great blocking
    # tight end and a poor one were the same man. Production weights this attribute at
    # **0.7 of 2.7 -- 26% of the line-of-scrimmage contest** on EVERY run
    # (`floosball_game.py:16512`, `linePower`), which is exactly the moment the run model
    # here was losing.
    blocking: float = 80.0
    # ⚠️ `vision` IS WHAT A BACK READS A HOLE WITH, and `daylightLane`'s own docstring said so
    # while its code read `instinct`. Not a flat default like `blocking` was -- vision is
    # `(discipline + instinct + focus) / 3`, so instinct was a third of the right answer and
    # correlated with the rest -- but production runs the gap read off `vision` explicitly
    # ("RB selects gap based on vision and discipline", `floosball_game.py` STAGE 2), and a
    # docstring naming one attribute over code reading another is the shape that hides these.
    vision: float = 80.0
    hands: float = 80.0                      # catching it
    # ⚠️ `reach` IS A CORE-5 ATTRIBUTE THAT NEITHER ENGINE HAS EVER READ. Every player is
    # generated with one (`floosball_player.py:1085`, alongside speed/power/agility/hands) and
    # nothing anywhere consumes it -- the fifth of five, silently inert. It is what answers a
    # ball thrown over a receiver's head, which is the one miss he cannot run to.
    reach: float = 80.0
    ballSkills: float = 80.0                 # playing it in the air
    armStrength: float = 80.0
    # ⚠️ `poise` DECIDES HOW LATE A PASSER CAN WAIT, AND IT WAS NOT ON THE FIELD AT ALL. It is a
    # key on `initiative`'s quarterback dict (focus and discipline, blended) and never reached an
    # Actor -- so `Passer.desire` would have read the default for every quarterback in the
    # league and they would all have panicked in unison. Fourth attribute this session found
    # reading a value that never arrives; the pattern is that a DECISION is written against an
    # attribute nobody checked was plumbed.
    poise: float = 80.0                # how hard he can throw it
    currentSpeed: float = 0.0                # yards per second, ramps toward top
    turnDebt: float = 0.0
    # ⚠️ HOW STALE HIS PICTURE OF THE FIELD IS, IN SECONDS. One rule replacing two: reaction
    # used to exist only for a defender in MAN coverage, as a split between an anticipated move
    # and a corrective "late read" bolted on after everyone had moved -- so a zone defender, a
    # pass rusher, a blocker and the BALL CARRIER all re-read the field perfectly every slice
    # while a corner alone was penalised for having human reflexes.
    sinceDecision: float = 99.0
    # ⚠️ SET BY THE FIELD AT THE MOMENT HE DECIDES, not carried between ticks. It is what he
    # believes RIGHT NOW; holding a stale one here would be a second, invisible staleness model
    # fighting the one in `Picture`.
    picture: Optional['Picture'] = None
    heldTarget: Optional[Tuple[float, float]] = None
    shedding: float = 0.0                    # seconds still spent getting off a block
    wrapping: Optional[str] = None           # the carrier he has hold of
    gripHold: float = 0.0                    # the braking force of that hold (`gripHold`)
    gripMass: float = 0.0                    # how much of his body hangs on the carrier
    gripDrive: float = 0.0                   # his legs driving the pile back, without the hit
    gripOffset: Optional[Tuple[float, float]] = None   # where on the carrier he is hanging
    downFor: float = 0.0                     # seconds still on the ground
    heldV: Optional[Tuple[float, float]] = None        # a held carrier's velocity, step to step
    pileBest: Optional[float] = None                   # farthest downfield he got while held (forward progress)
    pileStall: float = 0.0                             # seconds the pile has not moved forward
    ballStretch: float = 0.0                           # yards he is reaching the ball out past his body (`stretchFor`)
    faceWant: Optional[Tuple[float, float]] = None   # a facing his objective asked for
    # ⚠️ WHERE HE IS LOOKING IS NOT WHERE HIS HIPS POINT (owner, 2026-09-26: *"the receivers arent
    # looking towards the QB when they make their catch"*). One direction did both jobs, so a
    # receiver running a go route faced downfield with the ball dropping over his shoulder. The hips
    # stay on his path -- turning them costs speed (`facingFactor`) -- and the head turns within
    # `HEAD_TURN_DEGREES` of them to find the passer and track the ball. `None` is "with the hips".
    lookWant: Optional[Tuple[float, float]] = None
    lx: Optional[float] = None
    ly: Optional[float] = None
    fx: float = 1.0                          # the way his hips are pointed, a unit vector
    fy: float = 0.0
    vxs: float = 0.0                         # velocity in yards per SECOND (see `moveToward`)
    vys: float = 0.0                    # seconds still owed to a plant in progress
    reaction: float = 0.22                   # how old his picture of the field is
    technique: str = ''                      # 'press' or 'off', for a corner
    jamShare: float = 1.0                    # stride left after contact at the line
    # ⚠️ ONE ACCUMULATOR, WHICH IS THE WHOLE POINT -- forces ADD, so a man blocked and jammed
    # and in traffic is one sum rather than three penalties in three currencies. Cleared at the
    # top of every slice (contact is geometry, and geometry is per slice) and consumed by
    # `moveToward`'s integrator. Pound-yards per second squared; see `massOf` on the unit.
    forceX: float = 0.0
    forceY: float = 0.0
    # where he is currently driving, as a unit vector -- see `pressingInto`
    aimx: float = 0.0
    aimy: float = 0.0
    # ⚠️ WHAT HE IS SELLING, WHICH NEED NOT BE WHAT HE IS DOING. Empty means he shows his real
    # job, which is every player on every play until a concept says otherwise -- so this is inert
    # by construction and a fake is one assignment. It is the slot `Seen.job`'s own comment has
    # been reserving ("where a lie will live") since the Picture was written.
    shows: str = ''
    frontGap: str = ''                       # the gap a down lineman owns this snap ('C-left')
    # ⚠️ WHOSE BODY HIS HANDS ARE ON, AND HOW HARD. One pair of arms and one body: a man already
    # driving into somebody has neither free for anybody else. Derived fresh every slice from the
    # geometry, never assigned, so it is an observation about contact rather than an input to it
    # (§14.1d's fallback for `engagedWith`, arrived at from the other side).
    armsOn: str = ''
    armsCommit: float = 0.0          # 0 = his own man, 1 = fully into somebody else
    # what `moveToward(defer=True)` worked out and `stride()` still has to spend
    _pending: Optional[tuple] = None

    @property
    def pos(self) -> Tuple[float, float]:
        return (self.x, self.y)

    @property
    def mass(self) -> float:
        """What he weighs, in pounds -- a property of his BODY, never a rate of an outcome.

        ⚠️ DERIVED RATHER THAN STORED so that every `Actor(...)` already written -- two
        production sites and every fixture in the suite -- gets a truthful mass without being
        touched. A field would have had to be threaded through each of them, and the ones that
        were missed would have weighed the default while looking correct.
        """
        return massOf(self.body or self.slot, self.power)

    def applyForce(self, fx: float, fy: float) -> None:
        """Add a push to this slice's sum. Whoever is pushing does not care who else is."""
        self.forceX += fx
        self.forceY += fy

    def clearForces(self) -> None:
        self.forceX = self.forceY = 0.0

    def _integrateForces(self, seconds: float) -> float:
        """`F = sum(F)`, `a = F / m`, `v += a * dt`, and hand back his new speed.

        The `x += v * dt` half is the step below -- the mover's displacement has always
        followed his velocity, so it was already the second half of this.

        ⚠️ THIS IS THE ONLY THING THAT CHANGES A VELOCITY. His own legs are a force in the sum
        like anything else, so a man being driven by a blocker and driving with his legs is one
        addition rather than two mechanisms taking turns. That is the whole reason for an
        accumulator: `sum(F) / m` and `sum(F / m)` are the same number, but only the first has
        somewhere for a sixth contact model to be added without a seventh currency.

        ⚠️ OPEN, AND STAGE 4 MUST ANSWER IT: THE TOP-SPEED CAP SITS BELOW THIS AND WILL CLAMP A
        CONTACT PUSH. `cap` is what his LEGS can hold -- `topSpeed * facingFactor`, and `arrive`
        shrinks it to nearly ZERO for a man standing on his landmark. So as written, a receiver
        who has arrived cannot be moved by a collision at all, which is the pin the block model
        was rejected for arriving by a new route. It is harmless today (nothing pushes) and it
        must not be guessed at now: the cap is a limit on what his legs may ADD, so the fix is
        to apply it to the self-driven part, and which form that takes is a measurement.
        """
        if self.forceX or self.forceY:
            m = self.mass
            self.vxs += self.forceX / m * seconds
            self.vys += self.forceY / m * seconds
            self.forceX = self.forceY = 0.0
        return _m.hypot(self.vxs, self.vys)

    @property
    def ratedTop(self) -> float:
        """Yards per second at full stride when fresh -- what his speed rating says."""
        return _field.yardsPerSecond(self.speed)

    @property
    def topSpeed(self) -> float:
        """Yards per second at full stride now: his rated top, fading toward his critical speed as he
        spends his sprint reserve (`SPRINT_FATIGUE`)."""
        top = _field.yardsPerSecond(self.speed)
        if not SPRINT_FATIGUE:
            return top
        cs = top * CRITICAL_SPEED_SHARE
        left = getattr(self, 'sprintReserve', SPRINT_RESERVE_YARDS)
        return cs + (top - cs) * max(0.0, min(1.0, left / max(1e-6, SPRINT_RESERVE_YARDS)))

    def _spendSprint(self, seconds: float) -> None:
        """Running above his critical speed spends the reserve; nothing refills it within a play."""
        if not SPRINT_FATIGUE or seconds <= 0.0:
            return
        over = self.currentSpeed - _field.yardsPerSecond(self.speed) * CRITICAL_SPEED_SHARE
        if over > 0.0:
            self.sprintReserve = max(0.0, getattr(self, 'sprintReserve', SPRINT_RESERVE_YARDS) - over * seconds)

    def scaleSpeed(self, factor: float) -> None:
        """Multiply how fast he is going, keeping his direction of travel.

        ⚠️ SCALING `currentSpeed` ALONE IS A SILENT NO-OP UNDER MOMENTUM. The velocity VECTOR
        is the state now, and `moveToward` recomputes the magnitude from it on the next step --
        so a bare `a.currentSpeed *= 0.8` is overwritten before it is ever used. Three live
        sites did exactly that (the ball-carrier's move burst, the cost of breaking a tackle,
        and the mesh-point exchange), and every one would have stopped working without a word.
        """
        self.currentSpeed *= factor
        self.vxs *= factor
        self.vys *= factor

    def setSpeed(self, value: float) -> None:
        """Put him at this speed along the way he is already going."""
        now = _m.hypot(self.vxs, self.vys)
        if now > 1e-9:
            self.vxs, self.vys = self.vxs / now * value, self.vys / now * value
        elif self.currentSpeed > 1e-9:
            self.vxs, self.vys = self.fx * value, self.fy * value
        self.currentSpeed = value

    def moveToward(self, target: Tuple[float, float], fraction: float = 1.0,
                   arrive: bool = True, pace: float = None, defer: bool = False) -> float:
        """Step toward a point, accelerating and paying for any change of direction.

        ⚠️ HE DOES NOT START AT TOP SPEED and he does not turn for free. Both were true
        before: every actor moved a flat `yardsPerRound(speed)` from a standstill and could
        reverse direction at full stride.

        ⚠️ `defer` SPLITS THE TICK IN TWO, AND IT IS WHAT MAKES CONTACT RESOLVABLE AT ALL. A
        contact between two bodies is decided by what BOTH of them are pushing with, so nobody
        can integrate until everybody has accumulated. With `defer` he works out his drive,
        banks it on the accumulator and stops; `stride()` finishes the step once the contacts
        between everyone have been resolved. That is accumulate -> resolve -> integrate, which
        is the order any physics engine runs in and the order §14.2's integrator implies.
        """
        import math as _m
        dx, dy = target[0] - self.x, target[1] - self.y
        d = (dx * dx + dy * dy) ** 0.5
        if d <= 1e-9:
            # ⚠️ HE IS STANDING ON HIS TARGET, WHICH IS NOT THE SAME AS BEING IMMOVABLE. His
            # legs do nothing, but a force already on him still has to spend itself or a man
            # whose objective is the spot he occupies can never be pushed off it -- which is
            # the pin the frozen block model was rejected for, arriving by a new route.
            self.vx = self.vy = 0.0
            self.turnInPlace(_field.ROUND_SECONDS * max(0.0, fraction))
            if defer:
                self._pending = None
                return 0.0
            return self._driftOnForce(_field.ROUND_SECONDS * max(0.0, fraction))
        # What the turn costs: the angle between where he was going and where he now must.
        seconds = _field.ROUND_SECONDS * max(0.0, fraction)
        ux, uy = dx / d, dy / d
        # ⚠️ FACING SCALES THE CEILING, NOT THE STEP. Capping his TOP SPEED while his hips are
        # wrong means acceleration still behaves -- he is not teleported slower, he simply
        # cannot get going until he is turned -- and it composes with `advance` instead of
        # fighting it.
        # ⚠️ ONLY WHEN HIS JOB HOLDS HIS HIPS SOMEWHERE (owner, 2026-09-28: outside runs, *"the defensive
        # pursuit not forcing the runner wide"* -- it was the runner). Facing is what a backpedal, a
        # shuffle and a quarterback's drop cost: hips held one way, feet going another. A man whose hips
        # simply follow his feet turns them WITH him through a curve, and what limits that turn is his
        # footing (`_withinGrip`). Charged against the direction he newly WANTS, a sweep back re-aimed
        # ninety degrees at the corner had his top speed cut to 60% in one step -- and his hips, which
        # follow his velocity, came round only as fast as that throttled velocity turned: measured
        # 7.5 -> 4.2 -> 2.4 yd/s through the turn-up and a full second to get going again, while the
        # four defenders inside him arrived.
        held = self.faceWant is not None or not FACING_ONLY_WHEN_HELD
        cap = self.topSpeed * facingFactor(self.fx * ux + self.fy * uy) if held else self.topSpeed
        if False:
            prev = _m.atan2(self.vy, self.vx)
            want = _m.atan2(dy, dx)
            turn = abs((want - prev + _m.pi) % (2 * _m.pi) - _m.pi)
            # The speed cost is charged on the PLANT, which is one slice: after it his
            # velocity already points the new way, so later slices see a small angle and pay
            # almost nothing. That makes it sampling-invariant without any scaling.
            self.currentSpeed *= speedKeptThroughTurn(self.agility, turn)
            # ⚠️ The plant costs him part of the tick, so there is less of it left to run
            # AND less of it left to re-accelerate in. This is what makes the speed penalty
            # survive long enough to be measured.
            self.turnDebt += secondsLostToTurn(self.agility, turn)
        # ⚠️ A TURN COSTS REAL TIME AND MUST NOT BE TRUNCATED BY THE TIMESTEP. Subtracting it
        # from the step and clamping at zero means a plant costing more than one slice is only
        # ever charged one slice -- and since a SLOWER man's plant costs MORE (0.36s at agility
        # 70 against a 0.25s slice), fine sampling forgave exactly the player it should punish.
        # Measured, that collapsed the agility difference on a comeback to nothing: a quick
        # receiver gained 2.58 where a slow one gained 2.71.
        #
        # ⚠️ SCALING THE COST BY THE SLICE IS THE OTHER WRONG ANSWER and was tried: a comeback
        # turns ONCE, so a third of the price is charged once and the plant becomes free.
        # Carried as a debt it is sampling-invariant -- at one slice it is arithmetically the
        # old expression, because the whole cost always fits inside a 0.75s round.
        pay = min(seconds, self.turnDebt)
        seconds -= pay
        self.turnDebt -= pay
        accel = accelerationOf(self.agility, self.power)
        if self.currentSpeed > cap:
            self.currentSpeed = cap          # he cannot hold sprint speed sideways or backwards
        if MOMENTUM_ENABLED and seconds > 0.0:
            # ⚠️ THE DISPLACEMENT FOLLOWS HIS VELOCITY, NOT THE TARGET. That one line is the
            # whole difference: steering changes the velocity VECTOR by at most a tick's worth
            # of acceleration, so turning through a large angle costs him ground and reversing
            # costs him the time to stop first.
            #
            # ⚠️ THE ARRIVE CLAMP IS EXPRESSED AS A SPEED, not as a shortened step. `min(step,
            # d)` reproduced exactly, but as a limit the steering can see -- clamping the
            # displacement afterwards would let him carry velocity he never had room to use and
            # jitter around a landmark he is standing on.
            # ⚠️ `arrive` IS THE DIFFERENCE BETWEEN STANDING ON A LANDMARK AND RUNNING
            # THROUGH A POINT, rediscovered three times (`CarryTheBall`'s docstring, the
            # held-target work, the ball phase).
            #
            # ⚠️ AND TURNING IT OFF IS NOT THE ANSWER -- MEASURED. Letting a receiver run
            # through the catch point took completions 62.4 -> 42.3 and interceptions
            # 2.07 -> 6.46, because without a clamp he reaches the spot EARLY and keeps going,
            # so he is FURTHER from the ball at arrival than if he had waited.
            #
            # ⚠️ THE CLAMP'S FAULT WAS ITS DEADLINE, NOT ITS EXISTENCE. `d / seconds` paces him
            # to arrive within THIS TICK, which for a man already on the spot means a required
            # speed of nearly zero -- so he braked to a stop and caught the ball standing
            # still. `pace` is how long he actually has (the ball's remaining flight), so he
            # throttles to the speed that puts him there ON TIME and arrives still moving.
            # Owner, 2026-09-06: *"receivers need to preserve momentum as best they can, run
            # through the catch and then head upfield."* That is a TIMING problem, and the ball
            # is what makes it expressible -- it is the only target on the field that says when
            # it will be there.
            if arrive:
                # ⚠️ `d / seconds` HAS NO CONTINUUM LIMIT, AND THAT IS WHY NOTHING ON THIS
                # BRANCH CONVERGED. It reads "be there by the end of THIS SLICE", so the speed
                # it permits DIVERGES as the slice shrinks: at `MOVEMENT_SUBSTEPS` 3 a man half
                # a yard from his landmark may travel 2.0 yd/s, at 12 he may travel 8.0 -- his
                # full sprint, to cover half a yard -- and at 48, 32.0. A term that scales as
                # 1/dt is a numerical artifact by definition.
                #
                # ⚠️ MEASURED, WITH NO RNG ANYWHERE: refining the timestep did not converge the
                # deterministic pocket clock, it ERASED THE MATCHUP. At substeps 32 a 94-rated
                # rush against a 70 line and a 70 against a 94 both reached the passer in 6.00s,
                # because a blocker who can snap back to his spot arbitrarily fast cannot be
                # beaten by anybody. So the sack rate falling 28.3% -> 0.1% under refinement was
                # never the model getting more accurate; it was this term going to infinity.
                #
                # ⚠️ SO NEITHER END OF THAT SWEEP WAS "THE TRUTH" -- the model had no continuum
                # limit to be right about. §39 left that open and it is settled here: the pass
                # rush is not secretly ten times weaker, it was ill-posed.
                #
                # ⚠️ THE BRAKING LAW IS THE EXACT ANSWER AND COSTS NO CONSTANT. The fastest a
                # man may be going at distance `d` and still stop ON the spot is `sqrt(2 a d)`,
                # with `a` the deceleration he already has. It is timestep-free by construction,
                # and it crosses his top speed at about six yards, so beyond that it does not
                # bind and the old behaviour stands.
                #
                # ⚠️ `pace` IS A REAL DEADLINE AND KEEPS ITS OWN RULE. It says when he has to be
                # there -- the ball's remaining flight -- which is a fact about the world rather
                # than about the sampling, and the catch timing is built on it.
                if pace:
                    cap = min(cap, d / max(seconds, pace))
                else:
                    brake = gripOf(self.agility) if GRIP_ENABLED else accel * MOMENTUM_DECEL_MULT
                    cap = min(cap, (2.0 * brake * d) ** 0.5)
            dvx, dvy = ux * cap - self.vxs, uy * cap - self.vys
            n = _m.hypot(dvx, dvy)
            if n > 1e-9:
                # ⚠️ ONLY WITH HIS FEET FREE. A man hand-fighting a block is already spending his
                # legs on the press (`resolveContact` charges it), so a planted-foot cut on top of
                # that is the same feet twice: given grip while engaged, the front slid along its
                # blockers to the ball and tackles for loss by ENGAGED men doubled (46 -> 100).
                if GRIP_ENABLED and not self.engagedWith and not self.wrapping:
                    dvx, dvy = self._withinGrip(dvx, dvy, accel, seconds)
                else:
                    fighting = (dvx * self.vxs + dvy * self.vys) < 0.0
                    room = (accel * MOMENTUM_DECEL_MULT if fighting else accel) * seconds
                    if n > room:
                        dvx, dvy = dvx / n * room, dvy / n * room
                # ⚠️ HIS LEGS ARE A FORCE, AND `room` IS WHAT THEY CAN GENERATE. `accel` is his
                # burst -- an acceleration, so `F = m * a` -- and the clamp above is that limit
                # spelt in velocity. Pushing off the ground is not a privileged mechanism; it
                # goes in the same sum as the man with hands on him, which is what lets one
                # side be too strong (§14.1's owner sentence) rather than one side spending the
                # other's clock.
                self.applyForce(dvx / seconds * self.mass, dvy / seconds * self.mass)
            self.aimx, self.aimy = ux, uy
            self._pending = (seconds, cap, ux, uy, d, arrive)
            if defer:
                return 0.0                    # `stride()` finishes him once contact is resolved
            return self.stride()
        # ⚠️ THE PRE-MOMENTUM MOVER CANNOT CARRY A FORCE, because it has no velocity VECTOR to
        # push -- speed is a scalar along the line to the target. It survives only as the
        # `MOMENTUM_ENABLED=False` control and the league never takes it, so a force is DROPPED
        # here loudly (cleared) rather than silently accumulating into the next slice under a
        # model with nowhere to put it.
        self.clearForces()
        self._pending = None
        step, self.currentSpeed = advance(self.currentSpeed, accel, cap, seconds)
        return self._place(step, ux, uy, d, arrive, seconds, fraction)

    def _withinGrip(self, dvx, dvy, accel, seconds):
        """The change of velocity his legs can make this step: launch along, grip for the rest.

        Split against the way he is already going: the part that adds speed is limited by his
        launch (`accelerationOf`), the part that sheds it and the part that turns him by his grip
        (`gripOf`), and the whole by the grip -- a foot in the ground has one budget.
        """
        sp = _m.hypot(self.vxs, self.vys)
        grip = gripOf(self.agility) * seconds
        if LAUNCH_ENABLED:
            # launch fades with speed: hard off the mark, nothing left at top gear
            accel = launchOf(self.agility, self.power) * max(0.0, 1.0 - sp / max(0.1, self.topSpeed))
        if sp < 1e-6:
            n = _m.hypot(dvx, dvy)
            room = accel * seconds
            return (dvx / n * room, dvy / n * room) if n > room else (dvx, dvy)
        ex, ey = self.vxs / sp, self.vys / sp
        along = dvx * ex + dvy * ey
        px, py = dvx - along * ex, dvy - along * ey
        along = min(along, accel * seconds) if along > 0.0 else max(along, -grip)
        pn = _m.hypot(px, py)
        if pn > grip:
            px, py = px / pn * grip, py / pn * grip
        rx, ry = along * ex + px, along * ey + py
        n = _m.hypot(rx, ry)
        # ⚠️ ONE FOOT, ONE BUDGET -- AND IT IS THE BIGGER OF THE TWO. Off a standstill the launch
        # can exceed the grip (a sprint start drives harder than a cut can redirect), and clipping
        # it to the grip would undo the launch; turning and braking stay inside the grip above.
        budget = max(grip, accel * seconds)
        if n > budget:
            rx, ry = rx / n * budget, ry / n * budget
        return rx, ry

    def stride(self) -> float:
        """Finish a deferred step: integrate every force on him, then move.

        ⚠️ THE SECOND HALF OF A TICK, AND IT EXISTS SO CONTACT CAN SIT BETWEEN THE HALVES. What
        a contact does to two men depends on what BOTH are pushing with, so nobody may integrate
        until everybody has accumulated. Called with no deferred step it is a no-op, which is
        what makes the undeferred `moveToward` path exactly what it was.
        """
        pend = self._pending
        if pend is None:
            return 0.0
        self._pending = None
        seconds, cap, ux, uy, d, arrive = pend
        sp = self._integrateForces(seconds)
        if sp > cap and sp > 1e-9:
            self.vxs, self.vys = self.vxs / sp * cap, self.vys / sp * cap
            sp = cap
        self.currentSpeed = sp
        step = sp * seconds
        ux, uy = (self.vxs / sp, self.vys / sp) if sp > 1e-9 else (ux, uy)
        return self._place(step, ux, uy, d, arrive, seconds)

    def _driftOnForce(self, seconds: float) -> float:
        """He is standing on his target, so only somebody else can move him.

        ⚠️ THE EARLY RETURN USED TO DROP HIS FORCES UNSPENT, and a man whose objective is the
        spot he occupies is exactly the man a blocker is trying to move. Left alone that is the
        frozen block model returning by a side door: immovable, and silently so.
        """
        if not (self.forceX or self.forceY):
            return 0.0
        sp = self._integrateForces(seconds)
        if sp <= 1e-9 or seconds <= 0.0:
            return 0.0
        move = sp * seconds
        ox, oy = self.x, self.y
        self.x += self.vxs / sp * move
        self.y += self.vys / sp * move
        self.vx, self.vy = self.x - ox, self.y - oy
        return move

    def turnInPlace(self, seconds: float) -> None:
        """A man standing still still turns: his hips toward what his job wants, at his agility's
        rate, and his head with them. ⚠️ Facing only ever turned while he moved, so a quarterback
        who stopped at the top of his drop faced his own backfield for the rest of the play."""
        if self.faceWant is not None:
            fa = _m.atan2(self.fy, self.fx)
            wa = _m.atan2(self.faceWant[1], self.faceWant[0])
            diff = (wa - fa + _m.pi) % (2 * _m.pi) - _m.pi
            allowed = turnRateOf(self.agility) * seconds
            fa += max(-allowed, min(allowed, diff))
            self.fx, self.fy = _m.cos(fa), _m.sin(fa)
        self.lx, self.ly = headToward(self.fx, self.fy, self.lookWant)

    def _place(self, step, ux, uy, d, arrive, seconds, fraction=None) -> float:
        """Hips round, then the displacement. Shared by both movers."""
        self._spendSprint(seconds)
        # His hips come round toward where he WANTS them, at a rate his agility sets -- which
        # is where he is going unless his objective asked for something else.
        fa = _m.atan2(self.fy, self.fx)
        wx, wy = (self.faceWant or (ux, uy))
        wa = _m.atan2(wy, wx)
        diff = (wa - fa + _m.pi) % (2 * _m.pi) - _m.pi
        allowed = turnRateOf(self.agility) * seconds
        fa += max(-allowed, min(allowed, diff))
        self.fx, self.fy = _m.cos(fa), _m.sin(fa)
        self.lx, self.ly = headToward(self.fx, self.fy, self.lookWant)
        move = step if (MOMENTUM_ENABLED and not arrive) else min(step, d)
        ox, oy = self.x, self.y
        self.x += ux * move
        self.y += uy * move
        self.vx, self.vy = self.x - ox, self.y - oy
        # ⚠️ `vx`/`vy` ARE A DISPLACEMENT PER STEP, NOT A VELOCITY, and half the file depends on
        # that -- `(a.x - a.vx, a.y - a.vy)` is how every swept-path check recovers where a man
        # WAS. So the per-second velocity is a separate pair rather than a change of units.
        #
        # ⚠️ AND ANYTHING THAT PREDICTS FORWARD MUST USE THIS ONE. Anticipating by a per-STEP
        # displacement makes the prediction shrink with the sampling rate: at six slices a
        # defender anticipated a sixth as far as he did at one, silently, with no constant
        # changed -- which is the same sampling-invariance trap the tackle roll and the turn
        # cost each cost this build a measurement pass.
        if not MOMENTUM_ENABLED:
            elapsed = _field.ROUND_SECONDS * max(1e-9, fraction)
            self.vxs, self.vys = (self.x - ox) / elapsed, (self.y - oy) / elapsed
        return move


# ── what a player believes ───────────────────────────────────────────────────
# ⚠️ PERCEPTION IS THE SUBSTRATE, AND IT DOES NOT EXIST YET. Measured 2026-09-08: **53 places
# read another actor's TRUE state directly, against 5 that go through any perception at all** --
# `perceivedArrival` for the ball, `POCKET_BLIND_SECONDS` for a passer's clock, and `ReadRun`,
# which is a delay on one decision rather than a picture. Everyone else knows where all twenty
# players are, exactly, every tick.
#
# ⚠️ AND THE REACTION CLOCK IS DECISION CADENCE WEARING THE NAME OF REACTION TIME.
# `sinceDecision >= a.reaction` throttles how OFTEN a man re-decides; when he does, he reads the
# true positions. He decides less often and never on wrong information.
#
# ⚠️ THIS IS WHY ATTRIBUTES KEEP GOING INERT. Both existing perception features were added AFTER
# an attribute was found to be doing nothing: clairvoyant tracking made `accuracy` inert (median
# distance from the ball at arrival **0.00 yards**, so a throw three yards off the mark was
# caught as cleanly as a perfect one) and a clairvoyant corner made his own read meaningless. An
# attribute goes inert when there is nothing to be WRONG about; with perfect sight, `vision` and
# `instinct` can only ever be tiebreakers on execution.
#
# ⚠️ PERCEPTION IS FOR DECISIONS, NEVER FOR CONTESTS. What a player BELIEVES decides where he
# goes and what he tries. Whether a block holds, whether a tackle is made, how far a ball
# travels -- those are the world, and they read the real actors. Routing a contest through a
# Picture would make two men resolve the same collision differently, which is not perception,
# it is a bug with a philosophy.
# ⚠️ WRONGNESS IS THE PRODUCT. A picture that is merely STALE still tells the truth about a
# past moment, and a player acting on a true past is only slightly handicapped. What makes
# `instinct` an attribute rather than a tiebreaker is that two men looking at the same field
# come away believing different things -- and one of them is more nearly right.
PICTURE_ERROR_ENABLED = True
PICTURE_ERROR_YARDS = 0.55       # how far off a poor read is, at the reference distance
PICTURE_ERROR_REFERENCE = 10.0   # ...and what that distance is
PICTURE_ERROR_FLOOR = 0.12       # even a brilliant read is not a measurement
# ⚠️ HOW OFTEN A FAKE IS READ, by the same attribute that decides how wrong a picture is. These
# are the two ends of `instinct`, not a tuning pair -- a fake nobody ever reads is a cheat and one
# everybody reads is decoration, so both ends have to be real.
FAKE_SEEN_THROUGH_SLOW = 0.20    # at instinct 60
FAKE_SEEN_THROUGH_SHARP = 0.75   # ...and at 100


# ⚠️ THE THIRD KIND OF WRONG: NOT SEEING HIM AT ALL. Stale and inexact still mean he has an
# opinion about everybody. What a defender actually misses is the blocker arriving from outside
# his view -- and a blindside block is not a small error in a position, it is a man who was
# never in the picture. `vision` decides how wide he is aware.
SIGHT_ENABLED = True
SETTLE_IN_WINDOW = True          # a settle route sits down in the passer's window (`RunRoute._settleWindow`)
SETTLE_WINDOW_DEPTHS = (-1.5, 0.0, 1.5, 3.0)        # spots he considers around his landmark, yards
SETTLE_WINDOW_WIDTHS = (-4.0, -2.0, 0.0, 2.0, 4.0)
SETTLE_MIN_DEPTH = 1.0           # never behind the line: a ball caught there is a loss
SETTLE_FIRM_SLACK = 0.05         # seconds of loft that still reads as a firm throw
SETTLE_SEP_CAP = 6.0             # beyond this, more room from a defender is not worth walking for
QB_EYES_READ = True              # defenders read the passer's eyes (`readsTheEyes`)
# ⚠️ A CORNER IN MAN DOES NOT READ THE PASSER (owner, 2026-09-27: *"corners who are covering receivers
# cant spy the QB, but safeties can"*). His eyes are on his man; the eyes are read by the men who
# are not on a man -- the safeties and the zone defenders (`readsTheEyes`).
EYES_ZONE_REACH = 1.5            # a zone defender breaks on a stare at a man within this many zone radii
QB_LOOKOFF_MAX = 0.5             # the most skilled passer looks off on this share of his reads (`Passer`)
# The pile rules (plays 1127, 1178), stacked over 2,000 paired runs: 3.92 -> 3.95 -> 3.73 -> 3.54 ypc,
# 40+ runs 1.5% -> 1.1%. Each is argued on its own mechanics, not chosen for the number.
# ⚠️ ON, SITUATIONAL (owner, 2026-09-27: *"make it depend on situation"*). Paced everywhere it lost the
# straight run -- 2,000 paired runs, 3.45 -> 3.91 ypc and 40+ runs 0.9% -> 1.6% -- and at a sprint
# everywhere it loses the cut (play 1225, 66 yards). It paces only while the back still has help in
# front of him to beat: 3.45 -> 3.74 ypc, but paired that is +0.30 +/- 0.16 (t 1.8), +0.07 +/- 0.05
# capped at 20 yards, and 17 plays became 40+ against 9 that stopped being -- a handful of long runs
# decided in the tackle contest with the safety within a yard of the back either way. 1225 is a
# 12-yard tackle by the safety who used to be beaten.
# ⚠️ OFF, MEASURED (2026-09-27, 1,000 paired runs): at the 2.6-yard leverage angle 3.74 -> 6.71 ypc
# (a runner going straight met a pursuer a stride to his side); at the inside shoulder 3.74 -> 3.90
# ypc and out of bounds 0.3% -> 0.4%, i.e. nothing. Runs are caught 10-15 yards from the boundary,
# so there is no sideline near enough for leverage to use -- what keeps runs off the sideline is
# upstream of the pursuit (see the note on `_squeezeToSideline`).
STICKS_FIRST = True              # a carrier reaches the first-down marker before going out or sliding, if he can
# ⚠️ OFF, MEASURED (2026-09-28, 75 scrambles): tackled scrambles -1.1 yards against 0.8 with the
# stretch; a lateral run turned upfield at the tuck is caught from behind (25 of 42 tackles).
# ⚠️ ON AGAIN, SAME DAY (owner, Film Room play 1049: *"they had plenty of open space in front to run
# and gain yards. instead they just stretched to the sideline"*). The tuck ITSELF is the daylight
# read -- `_scrambleDecision` only lets him run once he is outside the tackles with room in front --
# and then the sweep sent him flat along the line to fifteen yards wide before turning up, sliding at
# 1.5 yards with nobody in his lane when he tucked it. Re-measured over 102 paired scrambles on the
# engine as it now stands, the earlier finding does not hold: mean 6.3 -> 8.7 yards, median 4.7 ->
# 7.9, lost yardage 14% -> 10%. Out of bounds falls 32% -> 14% (NFL ~35%): he runs into the space
# rather than to the boundary, and that is what the tuck said to do.
# ⚠️ AND "UP" IS NOT ALWAYS RIGHT EITHER (owner, 1083 / 1139, the same day: *"ideal situations to
# break to the sideline instead of cutting upfield"*). Turning up is a direction, not a read; the read
# is `_steerForGround` -- the ground he makes before anybody can meet him, with the sideline ending the
# path -- which chooses straight up into an open lane (1049) and an angle to the boundary with the
# defense in front of him (1083). Over the same 102 scrambles: mean 8.7 -> 9.4, median 7.9 -> 9.3,
# out of bounds 14% -> 18%. `SCRAMBLE_KEEPS_PROTECTION` then 9.4 -> 10.0; lost yardage 9% -> 14% is
# the linemen who had already lost their man before the tuck (1139: the quarterback runs into his own
# guard, who is stepping back to protect him -- not yet fixed).
SCRAMBLE_KEEPS_PROTECTION = True  # an engaged protector keeps his man when the quarterback tucks it (`assignCarryObjectives`)
QB_TUCK_READS_GROUND = True      # ...and from the tuck reads the ground like any carrier in space (`steerCarrier`)
QB_TUCK_TURNS_UP = True          # ...and turns upfield at the tuck rather than stretching wider first
# ⚠️ ON (2026-09-28, 2,000 runs + 3,000 dropbacks paired): runs 3.74 -> 4.48 ypc (median 2.4 -> 2.9,
# stuffed 19.8% -> 17.6%, out of bounds 0.4% -> 1.7%, sweeps 1.1% -> 5.7%); passing 8.45 -> 8.26 Y/A,
# sacks 6.1% -> 6.4%; scrambles 4.4 -> 6.6 yds, median 1.6 -> 5.1, out of bounds 12% -> 28%.
FACING_ONLY_WHEN_HELD = True     # facing caps speed only when the job holds the hips (`Actor.moveToward`)
SCRAMBLE_CLIMBS = True           # a rolling-out passer bends toward the line as he widens (`Passer.target`)
QB_SCRAMBLE_TO_EDGE = True       # a scrambling quarterback breaks for the edge with the most room
QB_PROTECTS_HIMSELF = True       # a scrambling quarterback takes the boundary or slides (`slideNow`)
# ⚠️ HE LEANS FOR THE SIDELINE WHILE IT COSTS HIM NOTHING (owner, 2026-10-02: *"build the sideline seeking. however this
# did cause an issue before where the QB would just go right to the sideline even when there was room in front of them
# to run"*). Read at the true reach (`tacklerReach`), a quarterback running straight up the middle was met there, slid,
# and stepped out of bounds on 6% of scrambles (NFL 35): the open-field read scores ground only, which is straight up
# the field, and from the middle no boundary is in reach once they close. The earlier fix -- angle for the sideline
# whenever he can be caught -- ran him sideways with room in front of him. So the ground still decides: among the ways
# that give up no more than `QB_DRIFT_SHARE` of the best ground he can make, he takes the one leaning toward the nearer
# sideline. With room in front he still runs up the field, a little outside, and when they close the boundary is near
# enough that `clockOutAim` / `slideNow` find it reachable. Designed, not measured.
QB_DRIFT_SHARE = 0.9
SIDELINE_SQUEEZE = False         # a pursuer inside the runner takes away the cutback when the boundary can finish it
CLOCK_OUT_ENABLED = True         # a carrier gets out of bounds when the game wants the clock stopped (`clockOutAim`)
LAST_LINE_PACED = True           # the last man mirrors the ball at the pace it sets, not at a sprint
LAST_LINE_PACE_WHILE_HELPED = True   # ...and only while the back still has help in front of him to beat
LAST_LINE_REAL_HELP = True       # the last man counts as help only teammates who can reach the ball first
# ⚠️ OFF, MEASURED (2026-09-27, 2,000 paired runs with eyes + real help): 20+ runs 1.6% -> 1.9%, 40+
# 0.9% -> 1.1%. Square is right for redirecting on a cut (play 1225) and wrong for the lateral chase that
# takes away the outside -- the shuffle caps him near 70% of top speed across the field. The rule for
# when to open is the corner's; the run side may need its own.
LAST_LINE_SQUARE = False         # the last man stays square to the ball while a shuffle gets him there
EYES_ON_THE_BALL = True          # run defenders look at the ball carrier (`eyesOnTheBall`)
PILE_STALL_BELOW_WALK = True     # forward progress is stopped when the pile is held under a walk
# ⚠️ UNDER A WALK MEANS HIS SPEED, NOT HIS DOWNFIELD SPEED (2026-09-30, tackle speed). The stall read `vx`, so a receiver
# caught on a crossing route, a hitch or a comeback -- moving hard across the field or back toward the ball -- was
# "held under a walk" the instant anyone grabbed him: 68% of tackled catches ended on the stall a median 0.31 s after
# the wrap, 0.2 yards on, with the carrier at 3.7 yd/s. Stopped is held under a walk, or driven back against the
# way his legs are driving.
PILE_STALL_IS_STOPPED = _os.environ.get('FLOOS_STALL_IS_STOPPED', '1') not in ('0', 'False')
PILE_SHARES_FIGHT = True         # a carrier held by several men fights each grip with what the others leave him
PILE_JOIN_WRAPS = True           # a tackler reaching a carrier someone already holds wraps rather than dives
# ⚠️ BOTH OFF, MEASURED (2026-09-27, 2,000 paired runs, base 3.92 ypc / 20+ 2.0%). Written for play
# 1225, where a safety mirrored the back's early lateral line and could not recover when he cut back.
# INSIDE-OUT gives the runner the EDGE: 5.69 ypc, 20+ runs 6.0% -- the last man has no contain outside
# him, so conceding the outside is conceding the play. BREAKDOWN costs a little and buys nothing
# (4.09 / 2.2%): the tackle model has no term for arriving under control, so gathering is pure lost
# closing speed. It would earn its place once contact rewards a square, balanced tackler.
LAST_LINE_INSIDE_OUT = False     # the last man attacks the ball from inside out (`LastLine.target`)
BREAKDOWN_ENABLED = False        # a tackler facing an oncoming carrier gathers instead of running through (`breakingDown`)
BREAKDOWN_REACTIONS = 2.0        # ...once they would meet within this many of his reaction times
HEAD_TURN_DEGREES = 110.0        # how far his eyes can get from his hips: the neck's ~80 and the eyes' ~30
SIGHT_NEAR = 3.2                 # this close and you feel him, whichever way you are facing
SIGHT_HALF_NARROW = 62.0         # half-angle of awareness at vision 60, in degrees
SIGHT_HALF_WIDE = 105.0          # ...and at vision 100
# ⚠️ THE FOURTH KIND OF WRONG: SEEING HIM THROUGH SOMEBODY ELSE. `canSee` gates the field of
# view and `readError` grows with distance, so a man in front of you was read perfectly no
# matter how many bodies stood between. Env-gated purely so the control arm is one variable --
# see `hiddenBy`. Default on.
# ⚠️ TWO DIFFERENT CLAIMS ABOUT WHAT A BODY IN THE WAY DOES, and they are measured
# separately because only one of them can be the honest one.
#   '1' -- it is EXTRA DISTANCE: he reads a hidden man like a far-away one. Cheap, and
#          measured almost inert -- a defender's sightline carries 0.54 yards of body on
#          average, which through `PICTURE_ERROR_YARDS` over `PICTURE_ERROR_REFERENCE` buys
#          0.03 yards of error against a 0.12 floor.
#   '2' -- it is VISIBILITY: you do not see a man worse through somebody, you fail to see
#          the part of him that is behind them. His own width is `2 * BODY_RADIUS`, so the
#          covered fraction IS the odds he is not in the picture at all -- no constant, and
#          it re-rolls each moment, so a screened man is GLIMPSED rather than tracked.
#          This is the claim `canSee` already makes for the field of view.
# ⚠️ DEFAULT OFF PENDING AN OWNER CALL, not because it failed. Arm '2' is measurably RIGHT on
# coverage -- interceptions 1.04% -> 1.99% against a 2.3% target and completions 66.98% -> 65.30%
# against 65% -- which is the clairvoyance the owner suspected. It also takes the run from ypc
# 5.01 to 2.63, because blinding everybody helps the DEFENCE: the offence depends on sight more
# than the defence does. That is a real result and a big one, and it should be switched on
# deliberately rather than ride in under a pass-rush change.
SIGHT_OCCLUSION = _os.environ.get('FLOOS_SIGHT_OCCLUSION', '0')
SIGHT_OCCLUSION_ENABLED = SIGHT_OCCLUSION != '0'


def lookOf(a) -> Tuple[float, float]:
    """Where his eyes are pointed: his head if he has turned it, else his hips."""
    lx, ly = getattr(a, 'lx', None), getattr(a, 'ly', None)
    if lx is not None and ly is not None:
        return lx, ly
    return getattr(a, 'fx', 1.0), getattr(a, 'fy', 0.0)


def headToward(fx, fy, want) -> Tuple[float, float]:
    """His head turned toward `want`, as far as it goes from hips pointed (fx, fy)."""
    if want is None:
        return fx, fy
    fa, wa = _m.atan2(fy, fx), _m.atan2(want[1], want[0])
    diff = (wa - fa + _m.pi) % (2 * _m.pi) - _m.pi
    lim = _m.radians(HEAD_TURN_DEGREES)
    a = fa + max(-lim, min(lim, diff))
    return _m.cos(a), _m.sin(a)


def seesPoint(viewer, point) -> bool:
    """Is this spot inside his field of view, from where his head is pointed. No 'feel' radius: a
    ball is not a body brushing past him."""
    if not SIGHT_ENABLED:
        return True
    dx, dy = point[0] - viewer.x, point[1] - viewer.y
    far = _m.hypot(dx, dy)
    fx, fy = lookOf(viewer)
    n = _m.hypot(fx, fy)
    if far < 1e-6 or n < 1e-6:
        return True
    skill = max(0.0, min(1.0, (float(getattr(viewer, 'vision', 80.0)) - 60.0) / 40.0))
    half = SIGHT_HALF_NARROW + (SIGHT_HALF_WIDE - SIGHT_HALF_NARROW) * skill
    return (dx * fx + dy * fy) / (far * n) >= _m.cos(_m.radians(half))


def canSee(viewer, target) -> bool:
    """Is this man in that man's picture at all.

    ⚠️ THE BALL IS ALWAYS IN IT. Twenty-two people are watching the ball; a defender who lost
    the CARRIER is not playing football, he is unconscious. What he misses is everybody else --
    which is exactly the blocker he never saw.
    """
    if not SIGHT_ENABLED or target is viewer:
        return True
    far = _field.distance((viewer.x, viewer.y), (target.x, target.y))
    if far <= SIGHT_NEAR:
        return True
    fx, fy = lookOf(viewer)
    n = _m.hypot(fx, fy)
    if n < 1e-6 or far < 1e-6:
        return True
    dot = ((target.x - viewer.x) * fx + (target.y - viewer.y) * fy) / (far * n)
    skill = max(0.0, min(1.0, (float(getattr(viewer, 'vision', 80.0)) - 60.0) / 40.0))
    half = SIGHT_HALF_NARROW + (SIGHT_HALF_WIDE - SIGHT_HALF_NARROW) * skill
    return dot >= _m.cos(_m.radians(half))


def hiddenBy(field, viewer, target) -> float:
    """Yards of other men's bodies standing on the line between these two.

    ⚠️ A PLAYER COULD SEE STRAIGHT THROUGH A PLAYER, and that is a candidate for the defence
    reading like it is clairvoyant (owner, 2026-09-13: *"if players are able to see through
    other players, that could also explain why the defense seems clairvoyant"*). `canSee` gates
    the FIELD OF VIEW -- a man behind you is not in your picture -- and `readError` grows with
    distance and shrinks with `instinct`, but nothing anywhere asked whether somebody was
    standing in the way. So a safety read the back through six linemen exactly as well as he
    read him in open grass, and a linebacker's run key was taken off bodies he has no business
    seeing yet.

    ⚠️ IT IS THE CHORD, NOT A COUNT. How much a man hides depends on how squarely he sits on
    the sightline: dead centre he hides his whole diameter, at the edge of his shoulder he hides
    almost nothing. That is `2*sqrt(r^2 - perp^2)` and it is exact -- no dial, no table, and it
    falls off smoothly so a body drifting off the line stops mattering gradually.

    ⚠️ AND IT COSTS NO CONSTANT because it is spent through the term that already exists:
    `readError` is a function of how far away a man is, and seeing him past two feet of
    somebody else's back is seeing him from further away. Giving occlusion its own multiplier
    would be a new dial for a cause the distance term already prices.
    """
    if field is None or not SIGHT_OCCLUSION_ENABLED:
        return 0.0
    dx, dy = target.x - viewer.x, target.y - viewer.y
    far2 = dx * dx + dy * dy
    if far2 < 1e-9:
        return 0.0
    far = far2 ** 0.5
    ux, uy = dx / far, dy / far
    r2 = BODY_RADIUS * BODY_RADIUS
    hid = 0.0
    for c in field.actors.values():
        if c is viewer or c is target:
            continue
        cx, cy = c.x - viewer.x, c.y - viewer.y
        along = cx * ux + cy * uy
        if along <= 0.0 or along >= far:
            continue
        across = cx * uy - cy * ux
        perp2 = across * across
        if perp2 >= r2:
            continue
        hid += 2.0 * (r2 - perp2) ** 0.5
    return hid


def inHands(viewer, target) -> bool:
    """Is he touching that man -- engaged with him, or has an arm on him.

    ⚠️ A MAN IN YOUR HANDS IS FELT, NOT SEEN. Every perception error here is VISUAL, and a
    blocker does not need eyes to know where the rusher he is holding is. Charging him the same
    visual floor as a man twenty yards away collapsed pass protection the moment that error
    stopped being fresh noise every step: with the error persistent for a reaction time, errors
    on the OFFENSE alone took pressure 49% -> 98% and interceptions 2.6% -> 6.7% -- blocks
    decided by a misjudgment of a tenth of a yard about a man he had his hands on.
    """
    ts = getattr(target, 'slot', None)
    return ts is not None and (getattr(viewer, 'engagedWith', None) == ts
                               or getattr(viewer, 'armsOn', '') == ts)


def readError(viewer, target, at: float, hidden: float = 0.0) -> Tuple[float, float]:
    """How wrong this man is about that man, right now.

    ⚠️ DETERMINISTIC PER (VIEWER, TARGET, MOMENT), and that is not tidiness. A picture is asked
    the same question several times inside one decision -- `interceptSpot` alone reads a mark
    repeatedly -- and a fresh draw each time would put one player in several places at once
    while a single defender was deciding. He is wrong in ONE specific way until he looks again.

    ⚠️ AND IT USES `crc32`, NOT `hash`. Python salts `hash` per process, so a replay would not
    reproduce -- this engine has already shipped that bug once.
    """
    if not PICTURE_ERROR_ENABLED or inHands(viewer, target):
        return (0.0, 0.0)
    skill = max(0.0, min(1.0, (float(getattr(viewer, 'instinct', 80.0)) - 60.0) / 40.0))
    # ⚠️ BODIES IN THE WAY COUNT AS DISTANCE. See `hiddenBy` -- this is where occlusion is
    # spent, so it needs no multiplier of its own.
    far = _field.distance((viewer.x, viewer.y), (target.x, target.y)) + hidden
    size = (PICTURE_ERROR_FLOOR
            + PICTURE_ERROR_YARDS * (1.0 - skill) * (far / PICTURE_ERROR_REFERENCE))
    # ⚠️ THE SEED MUST CARRY THE SITUATION, NOT JUST THE SLOTS. Keyed on slot names and the
    # clock alone, every linebacker in the league misreads every back the same way on every
    # snap -- a fixed bias wearing the costume of an error. Two pass-rush suites caught it as a
    # non-monotonic matchup: the same arbitrary offset applied to all five fronts, so it could
    # flip one and there was no averaging to wash it out. Where the two men are standing makes
    # it a property of the moment.
    return _errorDraw(viewer, target, at, size, salt='p')


_SLOT_IDS: Dict[str, int] = {}


def _slotId(name: str) -> int:
    """A stable integer for a slot or salt -- crc32, cached, so it is the same in every process."""
    got = _SLOT_IDS.get(name)
    if got is None:
        got = _SLOT_IDS[name] = _crc32(name.encode())
    return got


def _mixSeed(*parts: int) -> int:
    """Fold integers into one well-mixed 64-bit value (splitmix64's finaliser, applied per part).

    ⚠️ DETERMINISTIC ACROSS PROCESSES, like the crc32 of a formatted string it replaces -- and
    about five times cheaper. The string version was the single most expensive function in the
    engine: 4.7M draws per 600 plays, each formatting eight numbers.
    """
    h = 0x9E3779B97F4A7C15
    for p in parts:
        h = (h ^ (p & 0xFFFFFFFFFFFFFFFF)) * 0xBF58476D1CE4E5B9 & 0xFFFFFFFFFFFFFFFF
        h = (h ^ (h >> 27)) * 0x94D049BB133111EB & 0xFFFFFFFFFFFFFFFF
        h ^= h >> 31
    return h


def _knot(viewer, at: float) -> Tuple[int, float]:
    """Which look this moment belongs to, and how far into it: (index, 0..1).

    A look lasts the viewer's own reaction time -- how long his picture of the field is held
    before he refreshes it -- so a misjudgment persists for exactly as long as he is not looking.
    """
    tau = reactionOf(float(getattr(viewer, 'instinct', 80.0)))
    u = max(0.0, at) / tau
    k = int(u)
    return k, u - k


def _gauss2(*parts: int) -> Tuple[float, float]:
    """Two independent standard normals from one hash (Box-Muller)."""
    h = _mixSeed(*parts)
    u1 = ((h & 0xFFFFFFFF) + 1.0) / 4294967297.0
    u2 = ((h >> 32) & 0xFFFFFFFF) / 4294967296.0
    r = _m.sqrt(-2.0 * _m.log(u1))
    return r * _m.cos(6.28318530718 * u2), r * _m.sin(6.28318530718 * u2)


# Mean length of a 2-D normal vector with unit sigma: sqrt(pi/2). Scaling by 1/this makes the
# mean error `size / 2`, the mean of the uniform-magnitude draw this replaced.
_RAYLEIGH_MEAN = 1.2533141373155


def _errorDraw(viewer, target, at: float, size: float, salt: str):
    """How wrong this viewer is about that target at this moment, as a vector of this scale.

    ⚠️ THE ERROR DRIFTS; IT IS NOT RE-ROLLED EVERY LOOK. It used to be a fresh independent draw
    per (viewer, target, MOMENT), so a man who looked more often averaged more of it away -- and
    the front re-decides every physics step, so shrinking the step quietly made linemen more
    accurate (stage 4 measured sacks and picks still moving between 0.0625s and 0.03125s). Now
    each pair has one random vector per LOOK (`_knot`, the viewer's reaction time) and the error
    blends smoothly from one to the next with cos/sin weights, which keep its spread constant at
    every moment. How often the field is sampled no longer changes how wrong anybody is.

    ⚠️ `salt` KEEPS TWO READS INDEPENDENT -- position and motion are misjudged separately.
    ⚠️ Still deterministic across processes: integers through `_mixSeed`, never `hash()`.
    """
    k, f = _knot(viewer, at)
    ids = (_slotId(salt), _slotId(viewer.slot), _slotId(target.slot))
    a0, b0 = _gauss2(*ids, k)
    a1, b1 = _gauss2(*ids, k + 1)
    w0, w1 = _m.cos(1.5707963268 * f), _m.sin(1.5707963268 * f)
    sigma = 0.5 * size / _RAYLEIGH_MEAN
    return ((w0 * a0 + w1 * a1) * sigma, (w0 * b0 + w1 * b1) * sigma)


def readsTheEyes(a, field) -> Optional[str]:
    """The receiver a defender believes the passer is about to throw to, off his eyes -- or None.

    ⚠️ THE PASSER'S EYES ARE REAL NOW, SO THEY CAN BE READ (owner, 2026-09-27: *"if the QB is now
    actually looking at their targets, corners should be able to read where they are looking and
    anticipate throws better, still gated by player attributes. maybe also more skilled QBs can be
    better at disguising their reads"*). His head points at a receiver (`Passer.shownEyes`); a man
    who can see him and has watched the same stare for his own reaction time reads it, on the scale
    that decides whether he buys a fake (`seesThrough`, instinct). A stare he reads is where he
    breaks. A LOOK-OFF is a fake: a man who reads the eyes goes to the decoy unless he sees through
    it, and then he reads nothing -- he knows the eyes are lying, not where the ball is going.
    """
    if not QB_EYES_READ:
        return None
    real = getattr(field, 'field', field)
    qb = real.get('qb') if hasattr(real, 'get') else None
    job = getattr(qb, 'objective', None)
    if qb is None or not isinstance(job, Passer) or getattr(real, 'ball', None) is not None:
        return None
    shown = job.shownEyes or job.eyes
    if not shown or not canSee(a, qb):
        return None
    if real.clock - job.shownSince < float(getattr(a, 'reaction', REACTION_SECONDS)):
        return None
    skill = max(0.0, min(1.0, (float(getattr(a, 'instinct', 80.0)) - 60.0) / 40.0))
    odds = FAKE_SEEN_THROUGH_SLOW + (FAKE_SEEN_THROUGH_SHARP - FAKE_SEEN_THROUGH_SLOW) * skill
    k, _f = _knot(a, real.clock)
    roll = (_mixSeed(_slotId('eyes'), _slotId(a.slot), _slotId(shown), k) % 1000) / 1000.0
    lookingOff = job.eyes is not None and shown != job.eyes
    if lookingOff:
        return None if roll < odds else shown           # sees through the look-off, or bites on it
    return shown if roll < odds else None


def seesThrough(viewer, target, at: float) -> bool:
    """Does this man read the fake, or buy it.

    ⚠️ A LIE MUST BE BEATABLE OR IT IS A CHEAT, AND BUYING IT MUST COST SOMETHING OR IT IS
    DECORATION. `instinct` is the attribute -- the same one that decides how wrong his picture
    is about position -- so a sharp defender is both more precise and harder to fool, which is
    what the attribute already means everywhere else in this file.

    ⚠️ DETERMINISTIC PER (VIEWER, TARGET, MOMENT), like `readError` and for the same reason: a
    picture is asked the same question several times inside one decision, and a fresh roll each
    time would have a defender believing the fake and seeing through it in the same breath.
    """
    skill = max(0.0, min(1.0, (float(getattr(viewer, 'instinct', 80.0)) - 60.0) / 40.0))
    odds = FAKE_SEEN_THROUGH_SLOW + (FAKE_SEEN_THROUGH_SHARP - FAKE_SEEN_THROUGH_SLOW) * skill
    # ⚠️ HE READS THE PLAY, NOT EACH MAN SEPARATELY, so the seed carries the LIE and not the
    # liar. Rolled per target he would read one lineman of six correctly almost every snap
    # (P(all six fooled) = 0.54^6 ~ 2.5% at instinct 80) and a fake could never work; it also
    # made him believe two men selling the same story were selling different ones. He re-rolls
    # each moment, which is how a fake wears off rather than lasting the down.
    # ⚠️ ONE VERDICT PER LOOK, not per moment: re-rolled every step, a defender who re-decides
    # every step got a fresh chance to see through the fake each time, so a finer clock made
    # fakes weaker. He buys it or reads it for as long as his picture is held.
    k, _f = _knot(viewer, at)
    h = _mixSeed(_slotId('s'), _slotId(viewer.slot), _slotId(getattr(target, 'shows', '') or ''), k)
    return (h % 1000) / 1000.0 < odds


def glimpses(viewer, target, at: float, hidden: float) -> bool:
    """Can he pick this man out of the traffic at all, this moment.

    ⚠️ THE COVERED FRACTION IS THE ODDS, so this costs no constant. A man is `2 * BODY_RADIUS`
    wide; `hiddenBy` says how much of that line is somebody else's back. Fully covered is not
    "seen badly", it is not seen -- which is the same claim `canSee` already makes about a man
    outside the field of view, applied to a man behind one.

    ⚠️ RE-ROLLED EACH LOOK (`_knot`), like `seesThrough` and for the same reason: a screened man is
    GLIMPSED between bodies rather than either tracked or invisible for the down. A frozen roll
    would make one lineman permanently blind to one receiver.
    """
    covered = min(1.0, hidden / (2.0 * BODY_RADIUS))
    if covered <= 0.0:
        return True
    k, _f = _knot(viewer, at)
    h = _mixSeed(_slotId('g'), _slotId(viewer.slot), _slotId(target.slot), k)
    return (h % 1000) / 1000.0 >= covered


def readMotionError(viewer, target, at: float, hidden: float = 0.0,
                    positionError: Optional[Tuple[float, float]] = None) -> Tuple[float, float]:
    """How wrong this man is about where that man is GOING, in yards per second.

    ⚠️ §1 ASKS FOR A PICTURE THAT IS "WRONG ABOUT POSITION AND VELOCITY" AND ONLY POSITION WAS
    EVER WRONG. `_look` copied `vxs`/`vys` across exactly, so a defender was fuzzy about where
    you are and PERFECT about where you were going -- and velocity is what every anticipation in
    the engine is built on (`interceptSpot`, the pursuit angle, `blockSpot`). A man who is never
    wrong about motion takes the same angle on every snap, which is a geometry rather than a
    distribution.

    ⚠️ IT IS DERIVED FROM THE POSITION ERROR, NOT GIVEN A CONSTANT OF ITS OWN: **you cannot know
    a man's velocity better than you know his position, divided by how often you look at him.**
    So the size is `readError`'s own magnitude over the viewer's `reaction` -- which ties the two
    attributes together exactly as the spec does (wrongness from `instinct`, staleness from
    `reaction`) and makes a man who is both inexact and slow badly wrong about motion, while
    costing no new number.
    """
    if not PICTURE_ERROR_ENABLED or inHands(viewer, target):
        return (0.0, 0.0)
    ex, ey = positionError if positionError is not None else readError(viewer, target, at, hidden)
    # ⚠️ HOW OFTEN HE LOOKS IS HIS INSTINCT, NOT HIS `reaction` FIELD. The front's `reaction` is
    # zeroed by the owner's no-delay ruling -- a rule about getting OFF THE BALL -- and dividing by
    # it (floored at a millisecond) handed every down lineman a velocity read wrong by a median
    # 50 yards a SECOND (p90 180) while everyone else was wrong by 0.2. Perception comes from the
    # same instinct curve for everybody; only when a lineman MOVES is exempt from it.
    look = reactionOf(float(getattr(viewer, 'instinct', 80.0)))
    return _errorDraw(viewer, target, at, _m.hypot(ex, ey) / look, salt='v')


@dataclass
class Seen:
    """One player as somebody else believes him to be.

    Carries POSITION, MOTION and STATE -- not ratings. A defender does not perceive a number;
    he perceives a man standing somewhere doing something.
    """
    slot: str
    side: str
    x: float
    y: float
    vxs: float
    vys: float
    # ⚠️ PER-SLICE VELOCITY TOO, because several decisions anticipate a man a slice ahead. It is
    # the same motion expressed in the engine's step rather than in seconds; a watcher perceives
    # movement, not the timestep it was sampled at, so both are here rather than making callers
    # convert and get it wrong -- this file has already shipped `vx`, `vxs` and `vxs *
    # ROUND_SECONDS` as three spellings of one idea.
    vx: float = 0.0
    vy: float = 0.0
    engagedWith: Optional[str] = None
    onTheLine: bool = False
    unblocked: bool = False
    job: str = ''                  # what he APPEARS to be doing -- where a lie will live
    hasBall: bool = False

    @property
    def pos(self) -> Tuple[float, float]:
        return (self.x, self.y)


class Picture:
    """What one player believes about the field right now.

    ⚠️ IT RETURNS THE TRUTH TODAY, ON PURPOSE. Built truthful first so the refactor and the
    behaviour change are separable: routing every decision through here must be provably a
    no-op before any of it is allowed to be wrong. Staleness, error and gaps come after, one at
    a time, each measured.

    ⚠️ THE TEST OF WHETHER THIS IS FINISHED: a change to `Picture` must be able to make a player
    do the WRONG thing. If it cannot, this is three methods re-implementing `field` and it has
    bought nothing.
    """

    __slots__ = ('field', 'viewer', 'at', '_seen', '_all')

    _UNSEEN = object()

    def __init__(self, field, viewer):
        self.field = field
        self.viewer = viewer
        self.at = field.clock
        # ⚠️ LAZY: a man is perceived the first time a decision asks about him, then held for
        # the rest of this look. Building every man up front was half the engine's time, and a
        # picture is rebuilt every time its owner re-decides -- the front does that every step.
        # The answers are the same ones the eager build gave: perception is deterministic per
        # (viewer, target, moment), so WHEN it is computed cannot change WHAT it is.
        self._seen: Dict[str, object] = {}
        self._all = False

    def _perceive(self, k: str):
        got = self._seen.get(k, None)
        if got is not None:
            return None if got is Picture._UNSEEN else got
        v = self.field.actors.get(k)
        if v is None:
            return None
        viewer = self.viewer
        if k == self.field.ballCarrier or v is viewer:
            out = self._look(v, 0.0)
        elif not canSee(viewer, v):
            out = None
        else:
            hid = hiddenBy(self.field, viewer, v)
            if SIGHT_OCCLUSION == '2':
                if not glimpses(viewer, v, self.at, hid):
                    out = None
                else:
                    out = self._look(v, 0.0)       # visibility is the whole charge in this arm
            else:
                out = self._look(v, hid)
        self._seen[k] = Picture._UNSEEN if out is None else out
        return out

    def _everyone(self):
        if not self._all:
            for k in self.field.actors:
                self._perceive(k)
            self._all = True
        return [v for v in self._seen.values() if v is not Picture._UNSEEN]

    def _look(self, a, hid: float = 0.0) -> Seen:
        # ⚠️ HE IS NOT WRONG ABOUT HIMSELF. A man knows where his own feet are; putting error on
        # that would be modelling vertigo, and it would make every objective's own-position
        # arithmetic noise.
        # ⚠️ THE OCCLUSION IS PASSED IN, not recomputed: position and motion are the same
        # sightline, and reading it twice would let them disagree about who is in the way.
        mine = a is self.viewer
        ex, ey = (0.0, 0.0) if mine else readError(self.viewer, a, self.at, hid)
        # ⚠️ HE IS NOT WRONG ABOUT HIS OWN MOTION EITHER, for the same reason he is not wrong
        # about his own feet -- that would be vertigo, not perception.
        dvx, dvy = (0.0, 0.0) if mine else readMotionError(self.viewer, a, self.at, hid,
                                                            positionError=(ex, ey))
        return Seen(slot=a.slot, side=a.side, x=a.x + ex, y=a.y + ey,
                    vxs=a.vxs + dvx, vys=a.vys + dvy,
                    vx=a.vx, vy=a.vy,
                    engagedWith=a.engagedWith, onTheLine=a.onTheLine,
                    # ⚠️ THE LIVE JOB, NOT THE WRAPPER. A corner inside `ReadRun` is
                    # covering or pursuing; 'ReadRun' is not a thing anybody can watch him
                    # do, and reporting it would hide him from every job test on the field.
                    unblocked=a.unblocked,
                    job=self._jobOf(a),
                    hasBall=(self.field.ballCarrier == a.slot))

    def _jobOf(self, a) -> str:
        """What this viewer believes that man is doing.

        ⚠️ THIS IS THE ONLY KIND OF WRONGNESS §1 ASKS FOR THAT WAS NEVER BUILT. Position and
        velocity error make a defender a few inches off and -- measured, §36 -- change nothing he
        DECIDES. Being wrong about what a man is DOING changes the decision itself: he does not
        misjudge the quarterback by eight inches, he believes the quarterback handed it off.

        ⚠️ AND IT IS WHERE EVERY CONCEPT LIVES (step 6). A draw, a counter, play-action and an
        RPO are the same mechanism wearing different names -- men showing one job while doing
        another -- so they are one line of play data each rather than four subsystems.
        """
        if a.objective is None:
            return ''
        # ⚠️ `looksLike`: a job whose kind a watcher reads as another's (a retreating set is pass
        # protection to anybody looking, whatever it is for) -- not a disguise, so no `seesThrough`
        live = liveObjective(a)
        real = getattr(live, 'looksLike', None) or type(live).__name__
        sold = getattr(a, 'shows', '')
        if not sold or sold == real or a is self.viewer:
            return real
        return real if seesThrough(self.viewer, a, self.at) else sold

    def get(self, slot: str) -> Optional[Seen]:
        return self._perceive(slot)

    def side(self, which: str) -> List[Seen]:
        return [s for s in self._everyone() if s.side == which]

    def everyone(self) -> List[Seen]:
        return self._everyone()

    def carrier(self) -> Optional[Seen]:
        who = self.field.ballCarrier
        return self.get(who) if who else None

    # ── world facts, which everybody knows ──────────────────────────────────
    # ⚠️ THE LINE OF SCRIMMAGE IS NOT A PERCEPTION. Neither is the clock or where the sideline
    # is: every player knows those, and modelling doubt about them would be modelling amnesia.
    # What is perceived is where the other twenty MEN are and what they are doing.
    @property
    def los(self):
        return self.field.los

    @property
    def tick(self):
        return self.field.tick

    @property
    def sliceSeconds(self):
        return self.field.sliceSeconds

    @property
    def clock(self):
        return self.field.clock

    @property
    def ball(self):
        return self.field.ball

    @property
    def ballCarrier(self):
        return self.field.ballCarrier

    @property
    def actors(self) -> Dict[str, Seen]:
        # ⚠️ ONLY WHO HE CAN SEE. Built from every slot on the field this handed back `None` for
        # anybody outside his view, so a caller iterating it met a man who was not there -- and
        # `.slot` on nothing is the crash that found it. His picture contains what is in it.
        self._everyone()
        return {k: v for k, v in self._seen.items() if v is not Picture._UNSEEN}

    def rating(self, slot: str, name: str, default: float = 80.0) -> float:
        """A number off the scouting report.

        ⚠️ EXPLICIT ON PURPOSE. `Seen` carries no ratings, so a decision that wants one has to
        ASK -- which makes "he knows #22 is fast" a visible, deliberate act rather than
        something that leaks in because the real actor happened to be reachable.
        """
        a = self.field.actors.get(slot)
        return float(getattr(a, name, default)) if a is not None else default

    def real(self, slot: str):
        """The actual actor. ⚠️ FOR CONTESTS AND MUTATION ONLY, NEVER FOR A DECISION.

        Resolving a block, a tackle or a ball flight is the WORLD happening, and the world does
        not consult anybody's opinion -- two men must resolve the same collision identically.
        Anything reading this to decide where to GO has defeated the point of the class.
        """
        return self.field.actors.get(slot)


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


HASH_Y = 3.08                    # an NFL hash, yards off the middle of the field
ENDZONE_DEPTH = 10.0             # goal line to end line


ROUTE_ENDLINE_ROOM = 1.5         # a route breaks this far short of the end line: a foot and a stretch in bounds
ROUTE_STICKS_PAST = 1.0          # ...and on 3rd/4th down a route that stops sits this far past the sticks


def fieldMarks(field) -> Dict[str, Optional[float]]:
    """The landmarks a player runs to: the end line, the first-down line, and the down."""
    real = getattr(field, 'field', field)
    return {'endLine': GOAL_LINE + ENDZONE_DEPTH,
            'sticks': getattr(real, 'firstDownX', None), 'down': getattr(real, 'down', None)}


def sidelines(field=None) -> Tuple[float, float]:
    """The two sidelines in the engine's frame, where the ball is always at y = 0.

    ⚠️ A HASH SNAP MOVES THE SIDELINES, NOT THE PLAY (owner, 2026-09-24: *"add situation sampling
    to the harness"*). Every formation, gap and mesh is laid out around the ball, so shifting the
    ball would mean shifting all of them; the sidelines are two numbers. On the left hash the near
    (boundary) sideline is three yards closer and the far one three yards further.
    """
    real = getattr(field, 'field', field)
    h = float(getattr(real, 'hashY', 0.0) or 0.0)
    return (-FIELD_HALF_WIDTH - h, FIELD_HALF_WIDTH - h)


def inBounds(pos: Tuple[float, float], field=None) -> bool:
    """⚠️ Nothing went out of bounds before this layer — `FIELD_HALF_WIDTH` was defined and
    barely used, so a receiver could run the sideline at y = 40.
    ⚠️ THE SIDELINE ITSELF IS OUT OF BOUNDS, as in the rulebook: touching it ends the play.
    ⚠️ THE END ZONES ARE IN BOUNDS. Bounded by the goal lines, nobody could stand in one -- a
    red-zone route was clamped to the goal line -- which only never showed because every
    measured snap came from midfield."""
    lo, hi = sidelines(field)
    return (lo < pos[1] < hi
            and OWN_GOAL - ENDZONE_DEPTH <= pos[0] <= GOAL_LINE + ENDZONE_DEPTH)


# ⚠️ THERE IS GROUND PAST THE SIDELINE, AND WITHOUT IT NOBODY COULD GO OUT OF BOUNDS (owner,
# 2026-09-24). Every body was clamped to the field on every step, so a man's distance from the
# middle stopped at exactly the sideline -- which `inBounds` counted as in -- and a carrier who
# chose to get out simply ran along the line: of 61 who decided to step out, about 10 were ruled
# out. Bodies may now stand on the apron; the play still ends the moment the carrier touches it,
# and the ball is spotted at the sideline.
SIDELINE_APRON = 4.0             # yards of ground beyond the sideline a body can run onto


def clampToField(pos: Tuple[float, float], apron: float = 0.0, field=None,
                 endzones: bool = False) -> Tuple[float, float]:
    lo, hi = sidelines(field)
    back, front = ((OWN_GOAL - ENDZONE_DEPTH, GOAL_LINE + ENDZONE_DEPTH) if endzones
                   else (OWN_GOAL, GOAL_LINE))
    return (max(back, min(front, pos[0])), max(lo - apron, min(hi + apron, pos[1])))


# ── alignment ────────────────────────────────────────────────────────────────
# ⚠️ NOBODY KNEW WHERE ANYONE STARTED. Every model so far began from a position handed to it
# — a receiver at his break, a rusher at an arc length, a defender at a separation — so a
# play had no beginning. Splits and depths are offsets from the line of scrimmage and the
# middle of the field, so one number moves the whole formation.
# ⚠️ How far off his man a defender plays, DOWNFIELD of him. Not zero: separation is
# measured from this gap, so merging the two bodies makes every throw look uncontested.
MAN_CUSHION_YARDS = 1.5
MAN_CUSHION_REMEMBERED = True     # A/B switch for the remembered cushion (2026-09-25)
MAN_BREAK_COS = 0.5               # a change of direction sharper than 60 degrees is a break

# ⚠️ HE HEDGES, HE DOES NOT COMMIT. Extrapolating his man's velocity in full made the
# defender over-run every break: a comeback route gained +9.19 yards of separation where
# real football gives 2-4, because he was sprinting to where a receiver running vertical
# WOULD be while the receiver had stopped. That is the man-coverage dilemma made literal —
# anticipating costs you the break, refusing to anticipate costs you the vertical — and the
# honest model is a partial commitment, not a full one.
# ⚠️ It is also what lets AGILITY matter. At full anticipation the over-run dominated
# everything and a 92-agility receiver beat a 74 corner by 1 yard more than an even
# matchup; the recovery is where quickness shows.
#
# ⚠️ THE LEAD IS HIS OWN REACTION TIME, AND `ANTICIPATION_FRACTION` IS DELETED (2026-09-22).
# He re-decides every `a.reaction` seconds and runs at a stale point in between, so the honest
# lead is where his man will be when he next looks: velocity x reaction. One constant had
# been producing three leads -- 0.34s (x ROUND_SECONDS), 0.45s (a per-second velocity times a
# bare fraction) and ~0.11s (a per-SLICE displacement, which also shrank with the step). This
# is one rule, in seconds, and it makes anticipation an attribute: a sharp reader commits
# tighter than a slow one. It keeps the hedge -- 0.20-0.45s is well short of a full lead.
#
# ⚠️ BUT NEVER SHORTER THAN THE FASTEST REACTION THERE IS (`REACTION_FAST`). A decision takes that
# long to act on even for a man who re-decides constantly. It was floored at the STEP, which is
# step-dependent by construction; measured, swapping the one for the other moved nothing at 0.25s,
# so this is the same football with a floor that does not move when the clock does. The front re-decides every slice (reaction 0, the
# owner's no-delay ruling), so reaction alone gave a down lineman NO lead at all: he chased the
# carrier's current spot, and measured on real rosters that made line blocking irrelevant to the
# run game -- ypc 5.84 / 5.59 / 5.60 behind a 60 / 80 / 100 line.


PURSUIT_CLOSEST_APPROACH = True  # with no intercept a pursuer runs to his closest approach (`pursuitSpot`)
PURSUIT_IN_BOUNDS = True         # ...and projects the carrier inside the sidelines (`markAt`)
PURSUIT_OVERCONFIDENCE = 0.15    # how much faster than he is a man with no discipline believes he is (`judgedSelf`)
CONVERGE_ON_THE_PATH = True      # a man converging on a throw takes his angle on the receiver's path after the catch
PLAY_MAN_WHEN_LATE = True        # a defender who cannot beat the ball there takes his angle on the man (`playTheBall`)


def leadSeconds(a, field) -> float:
    """How far ahead he leads a moving man: until he next decides."""
    return max(float(getattr(a, 'reaction', 0.0)), REACTION_FAST)


# ⚠️ A BLOCKER IN SPACE HAS TO MEET HIS MAN WHERE HE IS GOING, NOT WHERE HE WILL BE IN A BEAT (2026-09-30, Film Room
# 1076). The stalk led its man by a reaction time, so a corner fitting downhill at five yards a second slipped under a
# receiver aiming a fifth of a second ahead of him: they passed 1.2 yards apart and no block formed, and the corner
# made the tackle. The pursuit solver already answers "where can I meet a moving man" (`interceptWhen`); a blocker
# getting in front of a defender is that question, so he leads him by it.
STALK_LEADS_TO_INTERCEPT = True
STALK_LEAD_HORIZON = 2.0         # seconds ahead a blocker will plan to meet his man


def _blockLead(a, d, field) -> float:
    """How far ahead a blocker leads his man before contact (`breakDownSpot`)."""
    if a.engagedWith == d.slot:
        return 0.0
    if STALK_LEADS_TO_INTERCEPT:
        t = interceptWhen(a, d, horizon=STALK_LEAD_HORIZON)
        if t is not None:
            return t
    return leadSeconds(a, field)


ROUTE_BACK_YARDS = 4.0           # how far a comeback works back toward the passer
ROUTE_BACK_DEPTH_SHARE = 0.35    # ...scaled by the route's own depth, so a hitch returns less
ROUTE_BREAK_SECONDS = 0.75       # how long the cut itself reads as a break, before he is running the route
ROUTE_BACK_RATE = 0.55           # how quickly he covers that ground once he has turned
# ⚠️ HOW FAR PAST HIS OWN DEPTH A BREAKING ROUTE MAY DRIFT, as a share of that depth. A flat
# route is three yards and works to the sideline; a dig is seventeen and works across. Neither
# keeps climbing, and both used to. Scaled by depth rather than fixed, so it means the same
# thing to a screen and to a comeback.
ROUTE_CARRY_SHARE = 0.45
ROUTE_RUN_ON_YARDS = 40.0       # how far down a running route's direction he aims -- far enough never to arrive
ROUTE_SIDELINE_ROOM = 1.5       # and he stays this far inside the sideline
ROUTE_BACK_LATERAL = 0.40        # and he works back toward the boundary, not straight down it
# ⚠️ RAW DISTANCE IS THE WRONG METRIC FOR COVERAGE, AND IT DISTORTED EVERY REACTION
# MEASUREMENT IN THIS BUILD. A corner sitting at exactly `MAN_CUSHION_YARDS` is covering
# CORRECTLY; one beaten by the same distance reads identically to `hypot`. Measured on a
# comeback, that made a quick corner look WORSE than a slow one (1.50 against 1.15) purely
# because 1.50 IS the cushion, and three separate passes at the reaction model were judged
# against it.
#
# ⚠️ A THROWING-LANE WEIGHTING WAS TRIED FIRST AND IS WRONG FOR DEEP ROUTES. Scoring a
# defender by whether he sits between his man and the passer says a corner playing OVER THE TOP
# of a go route is beaten, when that is exactly what covering a go route looks like: measured,
# it reported 4.21 yards of openness on a route nobody was open on. Where a defender should
# stand depends on where the ball is going, and without modelling the throw there is no honest
# way to say.
#
# ⚠️ SO OPENNESS IS SPACE HE WAS NOT ENTITLED TO. A defender is allowed his cushion; anything
# beyond it is separation the receiver created. That needs no throw, no lane and no side, it is
# zero when coverage is correct at any depth, and it grows only when a man actually gets away.
# ── ball flight ─────────────────────────────────────────────────────────────
# ⚠️ `armStrength` EXISTED AS A PLAYER ATTRIBUTE AND WAS USED NOWHERE IN THE ENGINE. A throw
# had a flight time derived from its distance alone, so a cannon and a noodle delivered the
# same ball, and the one attribute a quarterback is scouted on did nothing.
#
# ⚠️ TIME OF FLIGHT IS THE HALF OF BALL PHYSICS THAT MATTERS, and simulating an arc would be
# the wrong half. What the model needs from a pass is HOW LONG everyone has to react and WHERE
# it comes down; the height it reaches changes neither. The arc is drawn, not simulated -- a
# parabola between release and arrival is a rendering detail, and treating it as physics would
# buy launch angles and gravity for no decision anybody makes.
#
# ⚠️ AND HANG TIME IS THE DEFENDER'S CURRENCY. A deep ball is risky BECAUSE it hangs -- the
# extra seconds are what let a safety get over the top -- so flight time falling out of
# distance and arm strength is what makes a bomb dangerous without a rule saying so.
BALL_SPEED_FLOOR = 16.0          # yards per second at armStrength 60
BALL_SPEED_CEIL = 24.0           # ...and at 100
BALL_ARC_PENALTY = 0.010         # extra seconds per yard, for the loft a deep ball needs
# ⚠️ THE ARC IS NOT A SEPARATE DECISION, IT IS WHAT IS LEFT OVER. A quarterback who needs the
# ball to take longer throws it higher; there is no second dial.
#
# ⚠️ AND HOW LONG IT CAN HANG IS BALLISTICS, NOT A CONSTANT. The first version invented a
# "lofted ball speed" of 11 yd/s, which let a 45-yard throw hang **3.9 seconds** -- and hang
# time is the defence's currency, so that alone took interceptions from 2.36 to 3.65 with the
# anticipation model switched entirely off. A ball thrown to cover distance `d` maximises its
# hang at a 45-degree launch, where T = sqrt(2) * sqrt(d / g); at 45 yards that is 2.9s, which
# is what a real deep ball hangs. Past that he is not lofting it, he is punting it.
GRAVITY_YPSS = 10.72             # 9.8 m/s^2 in yards


def maxHangSeconds(d: float) -> float:
    """The longest a throw covering `d` yards can stay up -- a 45-degree launch."""
    return _m.sqrt(2.0) * _m.sqrt(max(0.5, d) / GRAVITY_YPSS)
# ⚠️ HOW FAR A MAN CAN GET HIS HANDS IS `reach`, NOT A LEAGUE CONSTANT (owner, 2026-09-06:
# "these outcomes should all be emergent from the physics we're implementing, not something we
# have to hard code"). A single `CATCH_RADIUS` said every player in the league has the same
# catching envelope, which is the same claim the height model had just finished disproving --
# and it left `reach` doing one job where the attribute plainly does two: how HIGH he can play
# a ball, and how far he can extend for one.
CATCH_RADIUS_FLOOR = 1.70        # yards of lateral extension at reach 60
CATCH_RADIUS_CEIL = 2.45         # ...and at reach 100
THROW_Z_CHEST = 1.2              # where a ball on the numbers arrives, in yards
# ⚠️ HE DOES NOT RELEASE IT AT CHEST HEIGHT. A throw leaves above the shoulder, and the
# difference is the whole reason a ball can be high at the line and catchable at the numbers.
# ⚠️ AND NOT AT THE SHOULDER EITHER: 1.9 yards is 5'8", about a 6'3" passer's shoulder, which put
# the release below his own linemen's helmets plus clearance. An overhand throw leaves above the
# head, around seven feet (2026-09-27). Measured alone it barely moves the pass game (INT 3.0% ->
# 2.6%); the checkdown lob it was suspected of was the settle spot (`RunRoute._settleWindow`).
THROW_Z_RELEASE = 2.3            # where the ball leaves his hand
# ⚠️ A BLOCKER DOES NOT PUT HIS HANDS UP. Teammates in the lane were charged the same RAISED reach
# as a rusher trying to bat the ball (2.8 yards at the median), and the one most often in the way
# was his own back, standing 1.2 yards in front of him in protection -- so the flattest ball that
# cleared him left at 37 degrees and a curl hung for 2.0s against a real 0.6-0.8 (owner,
# 2026-09-23, from the viewer). A man in a pass set is bent at the knee with his hands on
# somebody: the ball has to clear the top of his helmet, about 5'8".
BLOCKER_HEIGHT = 1.9
THROW_Z_MISS = 1.35              # how far off in height a miss goes, before the draw


def distanceIn(a, seconds: float) -> float:
    """How far this player gets in `seconds` going flat out from the speed he is at: the inverse of `timeToCover`."""
    v0 = max(0.0, float(getattr(a, 'currentSpeed', 0.0)))
    top = max(0.1, a.topSpeed)
    if LAUNCH_ENABLED:
        return launchAdvance(v0, launchOf(a.agility, a.power), top, seconds)[0]
    return advance(v0, accelerationOf(a.agility, a.power), top, seconds)[0]


def timeToCover(a, d: float) -> float:
    """How long this player needs to cover `d` yards from where he is, at the speed he is
    already going. The exact inverse of `advance`, so the two cannot drift."""
    d = max(0.0, d)
    if d <= 1e-9:
        return 0.0
    v0 = max(0.0, float(getattr(a, 'currentSpeed', 0.0)))
    top = max(0.1, a.topSpeed)
    if LAUNCH_ENABLED:
        a0 = launchOf(a.agility, a.power)
        lo, hi = 0.0, d / max(0.1, v0 if v0 > 0.5 else 0.5) + 5.0
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            if launchAdvance(v0, a0, top, mid)[0] >= d:
                hi = mid
            else:
                lo = mid
        return hi
    acc = accelerationOf(a.agility, a.power)
    if v0 >= top or acc <= 0.0:
        return d / top
    tc = (top - v0) / acc                      # time to reach top speed
    dc = v0 * tc + 0.5 * acc * tc * tc         # ...and the ground it takes
    if d <= dc:
        return (-v0 + _m.sqrt(max(0.0, v0 * v0 + 2.0 * acc * d))) / acc
    return tc + (d - dc) / top


def chooseFlight(passer, frm, aim, receiver, field=None, skip=()) -> float:
    """How hard the quarterback throws it, in seconds of flight.

    ⚠️ HE HAD NO CHOICE AT ALL, and that is a decision the position is mostly made of (owner,
    2026-09-06: *"the QB also needs to make a decision on how hard to throw the ball and
    trajectory. the goal is to hit the receiver in stride, not make them stop or slow up to
    catch it."*). `flightSeconds` derived the time from distance and arm strength alone, so
    every throw was a fastball and `armStrength` set a rate rather than an option.

    ⚠️ THE TARGET IS THE RECEIVER'S CLOCK, NOT THE BALL'S. He aims to have it arrive as the man
    does -- so the ball speed follows from how long the RECEIVER needs, and the arc is whatever
    is left over. Throwing it as hard as possible is only right when the receiver is already
    late; any softer and he has to slow up, which is exactly the ball the pacing model now
    makes him pay for.

    ⚠️ AND A WEAK ARM IS A REAL CONSTRAINT RATHER THAN A PENALTY. If the fastest ball he owns
    still arrives after the receiver, the throw is simply late and the defence gets the extra
    time -- which is what a deep out costs a quarterback who cannot make it, without a rule
    saying so.
    """
    dist = _field.distance(frm, aim)
    # ⚠️ THE ARC IS DECIDED BY WHAT IS IN THE WAY, not by how long the receiver needs. Timing
    # only ever RAISED the arc when the man was late, and he never was: measured, the receiver
    # had a median 1.59 yards left to run at release, so this branch returned the flattest ball
    # on 100.0% of throws. Traffic is the thing that actually forces air under it.
    fastest, _th = solveThrow(passer, frm, aim, field=field, skip=skip)
    slowest = maxHangSeconds(dist)
    if receiver is None:
        return fastest
    need = timeToCover(receiver, _field.distance(receiver.pos, aim))
    return max(fastest, min(slowest, need))


# ⚠️ A THROW IS A PROJECTILE, AND THE QUARTERBACK CHOOSES ITS ANGLE (owner, 2026-09-10:
# *"the QB has to decide how to throw the ball. they have to see what they need to throw the ball
# over (defenders, their own teammates). then when deciding how to throw it (zip it in, arc it),
# they have to reconcile where to throw it based on the expected speed and arc of the ball and
# the receivers speed and path"*).
#
# ⚠️ HE HAD NO CHOICE AT ALL. Measured over 4,046 throws, **100.0% left as hard as his arm
# allows** -- not one lofted, not one in between -- because `chooseFlight` aims at where the
# receiver already is (median **1.59 yards** away), so the man needed ~0.2s and the "how hard"
# clamp always returned the fastest ball. The decision existed and had never once bound.
#
# ⚠️ FIXED SPEED MEANS TWO ANGLES REACH A TARGET AND EVERYTHING BETWEEN NEEDS LESS ARM. To carry
# `d` the ball needs `v^2 sin(2t) = g d`, so the flattest throw that gets there uses his WHOLE
# arm and every steeper one up to 45 degrees needs less of it. That band -- flattest to 45 -- is
# the entire vocabulary of zip versus touch, and it falls out of ballistics rather than a dial.
BALL_RELEASE_FLOOR = 20.0        # yards per second off the hand at armStrength 60
BALL_RELEASE_CEIL = 27.0         # ...and at 100 (max range v^2/g: 37 yd to 68 yd)
THROW_LANE_HALF_WIDTH = 1.0      # yards either side of the line that counts as "in the way"
THROW_CLEARANCE = 0.25           # yards of daylight over a raised hand
THROW_ANGLE_STEP = 0.0175        # ~1 degree, the granularity he picks his arc at


def releaseSpeed(armStrength: float = 80.0) -> float:
    """How fast the ball leaves his hand, flat out."""
    a = max(0.0, min(100.0, float(armStrength)))
    return BALL_RELEASE_FLOOR + (a - 60.0) * (BALL_RELEASE_CEIL - BALL_RELEASE_FLOOR) / 40.0


def speedForAngle(d: float, theta: float, dz: float = 0.0) -> Optional[float]:
    """Release speed needed to carry `d` yards at this launch angle, arriving `dz` higher."""
    c = _m.cos(theta)
    denom = 2.0 * c * c * (d * _m.tan(theta) - dz)
    if denom <= 1e-9:
        return None
    return _m.sqrt(GRAVITY_YPSS * d * d / denom)


def flattestAngle(d: float, v: float, dz: float = 0.0) -> Optional[float]:
    """The lowest launch angle that still gets there with the arm he has. None if he cannot."""
    th = 0.0
    while th < _m.pi / 4.0:
        need = speedForAngle(d, th, dz)
        if need is not None and need <= v:
            return th
        th += THROW_ANGLE_STEP
    need = speedForAngle(d, _m.pi / 4.0, dz)
    return _m.pi / 4.0 if (need is not None and need <= v) else None


def flightAt(d: float, theta: float, dz: float = 0.0) -> float:
    """How long a throw covering `d` yards is up, launched at this angle."""
    v = speedForAngle(d, theta, dz)
    if v is None:
        return maxHangSeconds(d)
    return d / max(1e-6, v * _m.cos(theta))


def ballHeightAt(x: float, d: float, theta: float, z0: float, dz: float = 0.0) -> float:
    """How high the ball is `x` yards downrange, on the throw that covers `d` at `theta`."""
    v = speedForAngle(d, theta, dz)
    if v is None:
        return z0
    c = v * _m.cos(theta)
    return z0 + x * _m.tan(theta) - GRAVITY_YPSS * x * x / (2.0 * max(1e-6, c * c))


def laneObstacles(field, frm, aim, skip=()) -> List[Tuple[float, float]]:
    """Everyone the ball has to get over, as (yards downrange, height he can reach).

    ⚠️ HIS OWN TEAMMATES COUNT (owner). The five men blocking for him are standing directly in
    the throwing lane with their hands up; a quarterback throws OVER his own line before he
    throws over anybody else's, and it is why a short throw is not a flat one.
    """
    ax, ay = frm
    dx, dy = aim[0] - ax, aim[1] - ay
    d = _m.hypot(dx, dy)
    if d < 1e-6:
        return []
    ux, uy = dx / d, dy / d
    passer = field.get(skip[0]) if skip else None
    mine = passer.side if passer is not None else OFFENSE
    out = []
    for a in field.actors.values():
        if a.slot in skip:
            continue
        ox, oy = a.x - ax, a.y - ay
        along = ox * ux + oy * uy
        if along <= 0.3 or along >= d:
            continue                          # behind him, or past the target
        if abs(-ox * uy + oy * ux) > THROW_LANE_HALF_WIDTH:
            continue                          # not on the line
        # ⚠️ A DEFENDER ON THE CATCH POINT IS COVERAGE, NOT TRAFFIC (owner, 2026-09-27, play 1003: a
        # screen *"hangs in the air for so long"*). The corner standing a yard in front of the catch
        # was charged his raised reach like a lineman at the line of scrimmage -- a hand at three
        # yards a yard short of a ball arriving at the chest cannot be cleared, so the solver ran to
        # 45 degrees and threw a two-second lob to a man two yards downfield. The ball is lifted over
        # the men in front of the passer; one at the receiver is in the catch, which
        # `resolveArrival` decides.
        if a.side != mine and along >= d - catchRadius(a):
            continue
        # ⚠️ AN ENGAGED RUSHER'S HANDS ARE ON HIS BLOCKER, TOO (owner, 2026-09-26: *"numerous check
        # down throws where the QB seems to lob the ball to the RB over a couple defenders"*). Every
        # defender in the lane was charged his full raised reach -- ~2.8 yards -- whether or not a
        # man was holding him, and the pass-protection pile is exactly what a checkdown's lane runs
        # through: measured, 72% of throws to the back were lifted over it and the flight doubled
        # (0.49s flat out, 0.99s thrown). A free rusher can get his hands up and bat it; a blocked
        # one is the same bent-over body as the man blocking him.
        top = BLOCKER_HEIGHT if (a.side == mine or getattr(a, 'engagedWith', None)) else reachCeiling(a)
        out.append((along, top + THROW_CLEARANCE))
    return out


def solveThrow(passer, frm, aim, field=None, skip=(), z0=None, z1=THROW_Z_CHEST):
    """How to throw it: the flattest ball that gets there AND clears the traffic.

    Returns `(seconds, theta)`. ⚠️ The angle is the decision -- he zips it when the lane is
    clear and puts air under it when it is not, and neither is a constant.
    """
    z0 = THROW_Z_RELEASE if z0 is None else z0
    d = max(0.5, _field.distance(frm, aim))
    dz = float(z1) - float(z0)
    v = releaseSpeed(getattr(passer, 'armStrength', 80.0))
    th = flattestAngle(d, v, dz)
    if th is None:
        return (maxHangSeconds(d), _m.pi / 4.0)      # out of range; he heaves it
    bodies = laneObstacles(field, frm, aim, skip) if field is not None else []
    if bodies:
        top = _m.pi / 4.0
        while th <= top:
            if all(ballHeightAt(x, d, th, z0, dz) >= h for x, h in bodies):
                break
            th += THROW_ANGLE_STEP
        th = min(th, top)
    return (flightAt(d, th, dz), th)


def flightSeconds(airYards: float, armStrength: float = 80.0) -> float:
    """How long the ball is up on the FLATTEST throw that still gets there.

    ⚠️ THE ARC IS GEOMETRY NOW, NOT A PER-YARD FUDGE. This was `d / speed + d *
    BALL_ARC_PENALTY`, and because the loft term was PROPORTIONAL TO DISTANCE the distance
    cancelled out of `d / T` entirely: measured, a 6-yard flick and a 50-yard bomb both left the
    hand at **16.67 yd/s** at arm 80, and the effective speed was identical at every range in
    the league. A screen and a deep post cannot be the same throw.
    """
    v = releaseSpeed(armStrength)
    th = flattestAngle(max(0.5, float(airYards)), v)
    if th is None:                       # beyond his arm: the best he owns is 45 degrees
        th = _m.pi / 4.0
    return flightAt(max(0.5, float(airYards)), th)


# ⚠️ THE BAND IS NOT SYMMETRIC. A ball at the ankles is caught far more often than one the same
# distance over the helmet -- a receiver can bend, dive and scoop, and he cannot jump another
# foot. So the low side is forgiving and the high side is a wall, and `reach` moves the wall.
# ⚠️ BOTH SIDES ARE PER YARD, and the first version made the low side a FLAT cost spread over a
# 0.15-yard window -- so it worked out at 3.67 a yard against the high side's 1.30, i.e. a ball
# at the shoetops was HARDER than one over the helmet. That is the asymmetry backwards, and it
# is the shape a fixed penalty on a narrow band always produces.
REACH_LOW = 0.55                 # knee height; below this he is digging it out
REACH_HIGH_FLOOR = 2.15          # highest catchable point at reach 60 (~6'5" of extension)
REACH_HIGH_CEIL = 2.95           # ...and at reach 100
# ⚠️ AND IT WAS THE FIT THAT PUT THIS THE WRONG WAY ROUND THE SECOND TIME. `STRETCH_HIGH` was
# a fitted parameter and `STRETCH_LOW` was not, so the optimiser -- which only wants
# completions up and knows nothing about bodies -- pulled the high side to 0.456 and left the
# low side sitting at a guess of 0.60, re-inverting the asymmetry it had just been corrected
# for. `test_ball_flight` caught it. An unfitted constant sharing a comparison with a fitted
# one is a claim the fitter is free to break.
STRETCH_LOW = 0.30               # drop added per yard below the knee
STRETCH_HIGH = 0.456              # ...and per yard over his ceiling -- steeper, because he can
                                 # bend and dive and he cannot jump another foot
STRETCH_WIDE = 0.16             # ...and per yard past the easy part of his envelope
CATCH_EASY_SHARE = 0.30          # the share of his envelope that costs him nothing


def catchRadius(a) -> float:
    """How far from the ball he can still play it -- his arms, plus a dive."""
    r = max(60.0, min(100.0, float(getattr(a, 'reach', 80.0))))
    return CATCH_RADIUS_FLOOR + (r - 60.0) * (CATCH_RADIUS_CEIL - CATCH_RADIUS_FLOOR) / 40.0


# ⚠️ LEAVING HIS FEET IS A DECISION, AND IT COSTS HIM (owner, 2026-10-01: *"diving catches"*). `catchRadius` was always
# "his arms, plus a dive", but the dive was free: a man who played a ball two yards off landed on his feet, ran on with
# it, and a corner who laid out at a ball he did not get was still up to make the tackle. Past what he reaches standing
# -- his body, his arms, a step (`standingCatchReach`) -- the ball is a dive, and a man who dives lands on the ground
# (`DIVE_GROUND_SECONDS`) whether he came up with it or not. So a diving catch gains nothing after it until he is up --
# and he is down the moment a defender touches him there (`touchedOnTheGround`) -- and a defender who lays out and
# misses is out of the play. The receiver CHOOSES too (owner, 2026-10-01: *"this needs to be gated by the receiver's
# mental makeup"*), see `receiverDives`. The defender CHOOSES: with help
# behind him he plays the ball; as the last man back, playing the ball and missing it is a touchdown, so he stays up
# for the tackle unless his flair outweighs his discipline. A ball in the end zone is always worth the dive.
DIVING_CATCH = _os.environ.get('FLOOS_DIVING_CATCH', '1') not in ('0', 'False')
STANDING_CATCH_STEP = 0.3        # yards a man gets to a ball with a lean and a step, without leaving his feet
DIVE_GROUND_SECONDS = 1.0        # a full layout: on the ground, then up and moving again (`GET_UP_SECONDS`)
DIVE_HELP_YARDS = 10.0           # a teammate this close across, and at or past the receiver's depth, is help behind him


def standingCatchReach(a) -> float:
    """How far from the ball he can play it without leaving his feet: his body, his arms, a step."""
    return BODY_RADIUS + armsOf(getattr(a, 'reach', 80.0)) + STANDING_CATCH_STEP


# ⚠️ AND IT IS A HIGH-SKILL PLAY, SO HIS BODY DECIDES WHAT HIS MIND IS WILLING TO TRY (owner, 2026-10-01: *"also
# probably physical skills too"*). `catchRadius` is the most any man's arms and a dive reach; how much of the band past
# his standing reach HE covers is his launch and body control (`agility`) -- a stiff mover gets `DIVE_RANGE_FLOOR` of it,
# the best athlete all of it (`layoutReach`). And coming down with it is body control again: the further out he laid,
# the more a stiff landing costs him the ball (`DIVE_CONTROL_COST`), on top of the stretch and the hands the catch
# already charges.
DIVE_RANGE_FLOOR = 0.6           # the share of the dive band a man with no agility to speak of covers
DIVE_CONTROL_COST = 0.15         # drop added at full layout for a man with no body control, scaled by how far he went
DIVE_EFFORT_FLOOR = 0.35         # how far into his layout range any receiver goes for a ball, whoever he is
DIVE_HIT_YARDS = 2.0             # a defender this close to the ball will hit him as he lands


def _agilityShare(a) -> float:
    return max(0.0, min(1.0, (float(getattr(a, 'agility', 80.0)) - 60.0) / 40.0))


def layoutReach(a) -> float:
    """How far from the ball he can still play it, laid out: standing reach plus his share of the dive band."""
    stand = standingCatchReach(a)
    band = max(0.0, catchRadius(a) - stand)
    return stand + band * (DIVE_RANGE_FLOOR + (1.0 - DIVE_RANGE_FLOOR) * _agilityShare(a))


def diveLandingCost(a, share: float) -> float:
    """Extra drop for coming down with a ball he laid out `share` of the way for: a stiff landing loses it."""
    return DIVE_CONTROL_COST * max(0.0, min(1.0, share)) * (1.0 - _agilityShare(a))


JUMP_NERVE = 0.3                 # the nerve (poise 72) it takes to go up for a ball with a defender there to hit him


def receiverGoesUp(r, hitComing: bool) -> bool:
    """Does he go up for a high ball: always, unless a defender will hit him in the air and he lacks the nerve."""
    if not hitComing:
        return True
    return max(0.0, min(1.0, (float(getattr(r, 'poise', 80.0)) - 60.0) / 40.0)) >= JUMP_NERVE


def receiverDives(r, share: float, hitComing: bool) -> bool:
    """Does the receiver lay out for a ball `share` of the way from his standing reach to the end of his dive.

    ⚠️ HIS MAKEUP DECIDES IT. His appetite for the play is his flair (creativity, xFactor) and his nerve (poise), half
    each; the dive just past his arms everybody makes (`DIVE_EFFORT_FLOOR`), and the further out the ball is, the more
    of an appetite it takes. With a defender on the ball he lands laid out and defenceless in front of a hit, and then
    it is nerve alone that sends him -- the man without it pulls up short of the ball."""
    nerve = max(0.0, min(1.0, (float(getattr(r, 'poise', 80.0)) - 60.0) / 40.0))
    appetite = nerve if hitComing else 0.5 * flairOf(r) + 0.5 * nerve
    return share <= DIVE_EFFORT_FLOOR + (1.0 - DIVE_EFFORT_FLOOR) * appetite


def defenderDives(field, d, r) -> bool:
    """Does this defender lay out for a ball he cannot reach standing, with `r` the man it was thrown to."""
    if r is None or r.x >= GOAL_LINE:
        return True                           # nothing to save behind the ball: play it
    help_ = any(m is not d and m.downFor <= 0.0 and m.x >= r.x - 1.0 and abs(m.y - r.y) <= DIVE_HELP_YARDS
                for m in field.side(DEFENSE))
    if help_:
        return True
    return flairOf(d) > 1.0 - recklessOf(d)   # the last man back: only the bold gamble the touchdown


def _landDive(field, a, at):
    """He left his feet for the ball at `at`: he lays out toward it and lands on the ground."""
    dx, dy = at[0] - a.x, at[1] - a.y
    d = _m.hypot(dx, dy)
    if d > BODY_RADIUS:
        a.x, a.y = at[0] - dx / d * BODY_RADIUS, at[1] - dy / d * BODY_RADIUS
    a.downFor = max(a.downFor, DIVE_GROUND_SECONDS)
    a.setSpeed(0.0)
    field.moveLog = getattr(field, 'moveLog', []) + [(a.slot, None, 'dive for ball')]


def touchedOnTheGround(field, rb, before):
    """A carrier on the ground is down where a defender touches him: who did, or None."""
    was = before.get(rb.slot, rb.pos)
    for a in field.side(DEFENSE):
        if a.downFor > 0.0:
            continue
        near, _when = closestApproach(was, rb.pos, before.get(a.slot, a.pos), a.pos)
        if near <= reachBetween(a, rb):
            return a.slot
    return None


def reachCeiling(a) -> float:
    """The highest ball this player can come down with, in yards."""
    r = max(60.0, min(100.0, float(getattr(a, 'reach', 80.0))))
    return REACH_HIGH_FLOOR + (r - 60.0) * (REACH_HIGH_CEIL - REACH_HIGH_FLOOR) / 40.0


# ⚠️ HE CAN GO UP FOR IT (owner, 2026-10-01: *"jumping for passes"*). `reachCeiling` is how high his hands get standing,
# and a ball over it was simply harder to catch -- there was no jump, so a 40-inch leaper and a man who cannot dunk
# played a high ball identically, and nobody won one at the top. Going up adds his vertical (`leapOf`, from his burst:
# the same agility and power that launch him) -- but only if he times it, rising to meet the ball rather than coming
# down past it, which is reading the ball in the air (`ballSkills`). Above what his jump reaches the ball is a stretch
# as before (`STRETCH_HIGH`). Both men use the same ceiling, so a ball between a receiver and a defender goes to whoever
# gets his hands highest and closest -- the contest at the top falls out of the existing one. He lands having given up
# his stride (`JUMP_KEEPS_SPEED`), and with a defender on the ball, going up means taking the hit in the air, so it is
# nerve that sends him (`receiverGoesUp`). ⚠️ `catchVolume` -- the ball PATH test (tipped balls, a man in the
# lane) -- still uses the standing ceiling: a lineman going up to bat a ball is its own piece of work.
JUMP_FOR_BALL = _os.environ.get('FLOOS_JUMP_FOR_BALL', '1') not in ('0', 'False')
LEAP_FLOOR = 0.6                 # yards of vertical at burst 60 (about 22 inches)
LEAP_CEIL = 1.1                  # ...and at 100 (about 40)
LEAP_TIMING_FLOOR = 0.6          # the share of his leap a man who cannot read the ball's flight gets at the top
JUMP_KEEPS_SPEED = 0.4           # the share of his speed he lands with: the gather and the landing take the rest


def leapOf(a) -> float:
    """How much higher his hands get when he goes up for it and times it, in yards."""
    t = max(0.0, min(1.0, (burstRating(getattr(a, 'agility', 80.0), getattr(a, 'power', 80.0)) - 60.0) / 40.0))
    timing = max(0.0, min(1.0, (float(getattr(a, 'ballSkills', getattr(a, 'hands', 80.0))) - 60.0) / 40.0))
    return (LEAP_FLOOR + (LEAP_CEIL - LEAP_FLOOR) * t) * (LEAP_TIMING_FLOOR + (1.0 - LEAP_TIMING_FLOOR) * timing)


def jumpLandingCost(a, z: float) -> float:
    """Extra drop for a ball taken at the top of his jump: the higher into his leap, the more a man without body control
    loses it coming down -- the dive's rule (`diveLandingCost`), on the vertical."""
    leap = leapOf(a)
    if leap <= 1e-6:
        return 0.0
    return diveLandingCost(a, (z - reachCeiling(a)) / leap)


def jumpCeiling(a) -> float:
    """The highest ball he can come down with when he goes up for it."""
    return reachCeiling(a) + (leapOf(a) if JUMP_FOR_BALL else 0.0)


def catchStretch(a, z: float, gap: float, jump: bool = True) -> float:
    """How much harder this ball is than one on the numbers. 0.0 is right at him.

    ⚠️ IT IS THE SAME FUNCTION FOR THE RECEIVER AND THE DEFENDER, which is what makes an
    overthrow a genuinely two-sided event -- a ball nobody can reach is incomplete rather than
    intercepted, and a tall corner really does take one away from a short receiver.
    `jump`: he goes up for it (`jumpCeiling`); False is what he reaches standing.
    """
    out = max(0.0, gap - catchRadius(a) * CATCH_EASY_SHARE) * STRETCH_WIDE
    top = jumpCeiling(a) if jump else reachCeiling(a)
    if z > top:
        out += (z - top) * STRETCH_HIGH
    elif z < REACH_LOW:
        out += (REACH_LOW - z) * STRETCH_LOW
    return out


# ⚠️ TWO PHYSICAL TERMS THE CATCH NEVER READ, AND BOTH ARE ALREADY ON THE FIELD.
# Owner, 2026-09-10: *"it should be difficult to catch a ball thrown behind them because their
# momentum is carrying them away from where the ball crosses their path"* and *"balls thrown
# harder are more difficult to catch and would be prone to more drops for receivers with a low
# hands attribute."*
#
# ⚠️ THE CATCH READ DISTANCE AND NEVER RELATIVE MOTION. `catchStretch` says how far he had to
# reach; nothing said which way he was going when he got there, so a ball led into his stride
# and one he had to reverse for were the same catch at the same odds.
#
# ⚠️ AND THE HARD-BALL PENALTY IS AN INTERACTION WITH `hands`, NOT AN ADDITIVE TERM (owner).
# Additive would tax every receiver equally, which is the opposite of the point: elite hands are
# very nearly immune to a bullet and poor hands are what a bullet finds out.
#
# ⚠️ THESE NAME PHYSICAL QUANTITIES, WHICH IS THE TEST §14.1e SETS. A speed, and a rate per
# yard-per-second of it. `DROP_AT_EVEN` names nothing, which is why it is still a candidate for
# removal rather than a model.
# ⚠️ THE CLEAN SPEED IS THE LEAGUE'S OWN BALL, and at 17 it was a soft toss. The passer throws
# almost every ball as flat as his arm allows (`chooseFlight`), so arrivals sit at his RELEASE
# speed, 20-27 yd/s -- and a 17 yd/s bar charged every throw in the league as a bullet. Measured
# on real rosters, 2026-09-25: a median 23.1 yd/s arrival added +0.087 to EVERY catch, and an
# uncovered receiver with the ball on the numbers dropped 26% of them against a real ~5%. An
# average pair of hands catches an average arm's fastball; what finds out poor hands is a
# stronger arm than that, so the bar is derived from the average arm rather than chosen.
CATCH_CLEAN_SPEED = releaseSpeed(80.0)   # arrival speed (yd/s) an average pair of hands handles cleanly
CATCH_HARD_PER_YDS = 0.030       # ...drop added per yd/s past it, at the WORST hands
CATCH_AWAY_PER_YDS = 0.060       # drop added per yd/s of his own velocity carrying him off it


def catchDifficulty(a, at, ballSpeed: float, skill: float) -> float:
    """How much harder the PHYSICS makes securing this ball, 0 upward.

    ⚠️ ONE FUNCTION FOR BOTH MEN. A receiver catching and a defender picking it off are the same
    physical act — get a body to a moving ball and hold on — so the physics is shared and only
    the BODY differs, which is `skill` (`hands` for one, `ballSkills` for the other). That is
    §14.1c's rule applied where it is cheapest to apply: role decides what body he has, never
    what physics he gets.
    """
    dx, dy = at[0] - a.x, at[1] - a.y
    n = _m.hypot(dx, dy)
    # The component of his own velocity pointing AWAY from where the ball is arriving. Zero if
    # he is moving toward it or standing still; large if he is being carried off it.
    # ⚠️ ONLY ONCE THE BALL IS OFF HIS BODY. A ball inside his own frame is caught against it in
    # stride, and the DIRECTION to a point a few inches from his centre is noise -- so the best
    # throws in the league were charged as balls behind him. Measured on real rosters,
    # 2026-09-25: balls arriving within 0.25 yards of him carried the LARGEST "behind" cost of any
    # band (0.076, charged on 44% of them) against 0.008 for balls one to two yards off. Reaching
    # back begins at the edge of his body and is fully against his momentum a body's width past it.
    reach = max(0.0, min(1.0, (n - BODY_RADIUS) / BODY_RADIUS))
    away = 0.0 if n < 1e-6 else max(0.0, -((a.vxs * dx + a.vys * dy) / n)) * reach
    q = max(0.0, min(1.0, (float(skill) - 60.0) / 40.0))
    hard = max(0.0, float(ballSpeed) - CATCH_CLEAN_SPEED) * (1.0 - q)
    return CATCH_AWAY_PER_YDS * away + CATCH_HARD_PER_YDS * hard


PICK_AT_EVEN = 0.550              # a defender first to the ball, at even skill
PICK_SWING = 0.006
PICK_FACING_EXP = 1.40           # how hard being turned away costs him the catch
DROP_AT_EVEN = 0.06              # a clean catch he still puts on the floor
CONTEST_DROP = 0.220              # ...and one with a body on him
CONTEST_BY_REACH = True          # ...scaled by how much of the defender's reach the ball sits in
CONTEST_REACH_SCALE = 0.455      # ...sized so the mean over 688 measured contested catches stays 0.22


def squareToBall(a, at, incoming=None) -> float:
    """How square he is to the ball, 0 (back turned) to 1 (looking right at it).

    ⚠️ WHETHER A DEFENDER PICKS IT OR BATS IT IS A FACT ABOUT HIS HIPS, NOT A CONSTANT (owner,
    2026-09-06: "these outcomes should all be emergent from the physics we're implementing").
    `PICK_AT_EVEN` alone said a corner sprinting downfield with his back to the throw
    intercepts as often as a safety sitting on it facing the quarterback -- which is most of
    the difference between the two plays, and it is already in the model as `fx`/`fy`.

    ⚠️ AND IT IS WHY A DEFLECTION EXISTS AT ALL. A man who cannot see the ball can still get a
    hand to it; catching it needs him turned. That is the break-up / interception split falling
    out of the same geometry that decided he was there.
    """
    # ⚠️ SQUARE TO THE BALL, NOT TO THE SPOT (2026-09-25). This measured his facing toward the
    # ARRIVAL POINT, so a corner sprinting downfield to where a deep ball comes down read as fully
    # square to it -- with the throw arriving over his back, the exact case this docstring says
    # scores zero. Measured on deep interceptions: a median squareness of 0.94, including 16 of
    # 49 by corners who had turned and run. Given the direction the ball is coming FROM, he is
    # square when he faces up its flight path, which is what seeing it means.
    if incoming is not None:
        n = _m.hypot(incoming[0], incoming[1])
        if n > 1e-6:
            return max(0.0, min(1.0, (a.fx * incoming[0] + a.fy * incoming[1]) / n * 0.5 + 0.5))
    dx, dy = at[0] - a.x, at[1] - a.y
    n = _m.hypot(dx, dy)
    if n < 1e-6:
        return 1.0
    return max(0.0, min(1.0, (a.fx * dx + a.fy * dy) / n * 0.5 + 0.5))


# ⚠️ BATTING A BALL DOWN IS NOT CATCHING IT, AND THE ENVELOPE IS SMALLER, NOT BIGGER (owner,
# 2026-09-09: *"the reach for a player trying to bat the ball should be LESS than a receiver.
# they can only bat balls out of the air, they're being blocked, and they can't aim, they're
# just trying to get a hand up and hope to bat it"*).
#
# ⚠️ A FIRST PASS HAD THIS BACKWARDS, reasoning from abstract reach: one hand at full extension
# does cover more ground than a two-handed catch. That is true of a free man playing a ball he
# can see -- and it is not the situation a lineman is in. He is ENGAGED, so he cannot move
# laterally at all; he is reacting to a ball released beside him, so he cannot aim; and he has
# no chance of controlling it. What he can do is get an arm up, which is why the CEILING is the
# one dimension that survives.
#
# So the envelope is conditioned on the situation rather than being a fixed multiple:
#   free and playing the ball  -> a little wider than his catch radius (one hand extended)
#   engaged with a blocker     -> a fraction of it laterally, nearly all of it vertically
#
# ⚠️ IT IS ALSO THE HONEST SOURCE OF THE BREAK-UP / INTERCEPTION SPLIT, which `squareToBall`
# carries on its own today. Facing answers whether he catches what he reaches; reach answers
# whether he could only ever have touched it. One term was doing two jobs.
DEFLECT_REACH_MULT = 1.15        # a free man's one-handed extension, over his catching radius
DEFLECT_CEILING_ADD = 0.45       # ...and how much higher fingertips go than a controlled catch
DEFLECT_ENGAGED_REACH = 0.45     # what a BLOCKED man keeps laterally -- he cannot step
DEFLECT_ENGAGED_CEILING = 0.80   # ...but an arm still goes up, which is the whole play


def _preCommitted(a, field) -> bool:
    """Was his hand already up when the ball came out, so he owes no reaction time."""
    obj = liveObjective(a)
    if obj is None or not hasattr(obj, 'desire'):
        return False
    try:
        return obj.desire(a, field) == 'hands'
    except Exception:
        return False


def catchVolume(a) -> Tuple[float, float, float]:
    """His CATCH envelope: (lateral radius, top of his reach, bottom). An ellipsoid.

    ⚠️ IT ALREADY EXISTED IN PIECES. `catchRadius` gives the lateral extension and
    `reachCeiling`/`REACH_LOW` the vertical band; nothing had ever put them together as one
    volume because nothing had a ball PATH to test a volume against.
    """
    return (catchRadius(a), reachCeiling(a), REACH_LOW)


def deflectVolume(a) -> Tuple[float, float, float]:
    """Everything he can get a HAND to -- catchable or not, and smaller when he is blocked."""
    rad, high, low = catchVolume(a)
    rad *= DEFLECT_REACH_MULT
    high += DEFLECT_CEILING_ADD
    if getattr(a, 'engagedWith', None) is not None:
        # a blocked man cannot step to the ball; the arm is all he has
        rad *= DEFLECT_ENGAGED_REACH
        high = catchVolume(a)[1] + DEFLECT_CEILING_ADD * DEFLECT_ENGAGED_CEILING
        low = catchVolume(a)[2]
    return (rad, high, max(0.0, low - 0.20))


def resolveArrival(field, rng):
    """Who comes down with it -- and a catch made out of bounds is no catch.

    ⚠️ NOTHING ASKED WHERE HIS FEET WERE (owner, Film Room play 1203: *"clearly lands out of bounds,
    but its ruled an interception"*). The corner who picked it off was standing a yard past the
    sideline on the apron, and the arrival read only who got to the ball. A ball touched by a man
    out of bounds is dead: incomplete, whichever side he plays for. It is judged on where the man
    who came down with it stands, not on the ball -- a receiver with his feet in can catch one
    over the sideline. Applied after the contest, so every other catch draws exactly what it did.
    """
    out = _resolveArrival(field, rng)
    if CATCH_NEEDS_FEET_IN and out[0] in ('intercepted', 'complete') and out[1]:
        who = field.get(out[1])
        if who is not None and not inBounds(who.pos, field):
            field.catchNote = {'kind': 'feet out', 'by': out[1]}
            _landDives(field)
            return ('incomplete', out[1], out[2], out[3])
    field.catchNote = catchNote(field, out)
    _landDives(field)
    return out


def _landDives(field):
    b = getattr(field, 'ball', None)
    dove = set()
    for slot in getattr(field, '_arrivalDives', (None, None)):
        a = field.get(slot) if slot else None
        if a is not None and b is not None:
            _landDive(field, a, b.at)
            dove.add(slot)
    # a man who went up comes down having given up his stride
    for slot in getattr(field, '_arrivalJumps', (None, None)):
        a = field.get(slot) if slot else None
        if a is not None and slot not in dove:
            a.setSpeed(a.currentSpeed * JUMP_KEEPS_SPEED)
            field.moveLog = getattr(field, 'moveLog', []) + [(slot, None, 'goes up')]
    field._arrivalDives = (None, None)
    field._arrivalJumps = (None, None)


# How a ball was played, in words, for the Film Room (`field.catchNote`). Read off the same geometry the catch was
# decided on; nothing here changes an outcome. A ball is taken HIGH over the helmet, LOW below the knee, DIVING when he
# had to leave his feet for it -- further than his arms reach from where he stood.
HIGH_POINT_Z = 2.0               # yards: above the helmet, he went up for it


def catchNote(field, out):
    kind, who, dR, dD = out
    b = getattr(field, 'ball', None)
    if b is None:
        return None
    z = float(getattr(b, 'z', 1.2))

    def how(a, gap):
        tags = []
        if a is not None and gap > standingCatchReach(a):
            tags.append('diving')
        if a is not None and JUMP_FOR_BALL and z > reachCeiling(a):
            tags.append('leaping')
        elif z > HIGH_POINT_Z:
            tags.append('high')
        elif z < REACH_LOW:
            tags.append('low')
        return tags

    if kind == 'complete':
        r = field.get(who)
        tags = how(r, dR)
        near = min((_field.distance(d.pos, b.at) for d in field.side(DEFENSE)), default=99.0)
        if near <= CATCH_RADIUS_FLOOR:
            tags.append('contested')
        return {'kind': 'catch how', 'by': who, 'how': ' '.join(tags)} if tags else None
    if kind == 'intercepted':
        tags = how(field.get(who), dD)
        return {'kind': 'pick how', 'by': who, 'how': ' '.join(tags)} if tags else None
    if who is not None:
        return {'kind': 'broken up', 'by': who, 'on': b.to}
    r = field.get(b.to)
    if r is not None and dR <= catchRadius(r) and catchStretch(r, z, dR) < 1.0:
        return {'kind': 'dropped', 'by': b.to}
    return {'kind': 'off target', 'by': b.to}


CATCH_NEEDS_FEET_IN = True


def _resolveArrival(field, rng):
    """Who comes down with it, decided by where everybody actually got to.

    Returns (outcome, whoSlot, receiverGap, defenderGap).

    ⚠️ THE OUTCOME USED TO BE DECIDED BEFORE THE BALL WAS THROWN. `_resolveThrow` computed it
    from a separation NUMBER and then advanced the field for the duration of the flight purely
    so the viewer had something to draw -- so a corner breaking on the throw was decoration, and
    an interception was credited to whoever was assigned rather than to anyone who got there.
    Now the flight happens first and the arrival reads the field.

    ⚠️ ARRIVING IS STILL NOT INTERCEPTING. The receiver contests: a defender first to the ball
    takes it at `PICK_AT_EVEN`, not automatically, which is the same lesson the pass rush
    learned one layer earlier and the reason that constant is well under a half.
    """
    field._arrivalDives = (None, None)
    field._arrivalJumps = (None, None)
    b = field.ball
    if b is None:
        return ('incomplete', None, 99.0, 99.0)
    r = field.get(b.to)
    if r is None:
        return ('incomplete', None, 99.0, 99.0)
    dR = _field.distance(r.pos, b.at)
    best, dD = None, 1e9
    for d in field.side(DEFENSE):
        gap = _field.distance(d.pos, b.at)
        if gap < dD:
            best, dD = d, gap
    z = float(getattr(b, 'z', 1.2))
    # ⚠️ HOW FAST IT IS TRAVELLING WHEN IT REACHES HIM -- the full 3D speed, so a ball dropping
    # steeply out of a high arc is priced as well as a flat bullet. `armStrength` reaches this
    # through `chooseFlight`, which picks the flight TIME, so a hard ball and a soft one are
    # already a quarterback's choice; until now nothing downstream could tell them apart.
    _bv = b.vel()
    ballSpeed = _m.sqrt(_bv[0] * _bv[0] + _bv[1] * _bv[1] + _bv[2] * _bv[2])
    # ⚠️ REACHING IS PART OF GETTING THERE. Being inside the catch radius is not the same as
    # being able to play the ball -- an overthrow lands in a cylinder both men are standing in
    # and neither can touch, which is exactly the play a fan sees as sailing over everyone.
    hitComing = best is not None and dD <= DIVE_HIT_YARDS
    jumpR = JUMP_FOR_BALL and z > reachCeiling(r)
    if jumpR and not receiverGoesUp(r, hitComing):
        jumpR = False                         # he will not go up into the hit: he plays it from the ground
        field.moveLog = getattr(field, 'moveLog', []) + [(r.slot, best.slot, 'stays down')]
    jumpD = JUMP_FOR_BALL and best is not None and z > reachCeiling(best)
    stretchR = catchStretch(r, z, dR, jump=jumpR)
    stretchD = catchStretch(best, z, dD, jump=jumpD) if best is not None else 99.0
    # ⚠️ AND HE HAS TO HAVE SEEN IT. A timing ball that arrives before he has turned to it hits
    # him in the back, however well it was thrown; only the man a ball is thrown to can be
    # unaware of it, since every other player's objective plays it only once he has seen it.
    job = liveObjective(r)
    seen = job.eyesOnBall(r, field) if isinstance(job, RunRoute) else True
    reachR = layoutReach(r) if DIVING_CATCH else catchRadius(r)
    reachD = (layoutReach(best) if DIVING_CATCH else catchRadius(best)) if best is not None else 0.0
    canR = seen and dR <= reachR and stretchR < 1.0
    canD = best is not None and dD <= reachD and stretchD < 1.0
    diveR = DIVING_CATCH and canR and dR > standingCatchReach(r)
    shareR = 0.0
    if diveR:
        stand = standingCatchReach(r)
        share = shareR = (dR - stand) / max(1e-6, reachR - stand)
        if not receiverDives(r, share, best is not None and dD <= DIVE_HIT_YARDS):
            canR, diveR = False, False        # he pulls up short of it
            field.moveLog = getattr(field, 'moveLog', []) + [(r.slot, best.slot if best else None, 'pulls up')]
    diveD = DIVING_CATCH and canD and dD > standingCatchReach(best)
    if diveD and not defenderDives(field, best, r):
        canD, diveD = False, False            # he stays on his feet for the tackle and lets the ball go
    field._arrivalDives = (r.slot if diveR else None, best.slot if diveD else None)
    field._arrivalJumps = (r.slot if (jumpR and canR) else None, best.slot if (jumpD and canD) else None)
    if not canR and not canD:
        return ('incomplete', None, dR, dD)     # nobody could play it; the ball hits the grass
    if canD and (not canR or (dD + stretchD) < (dR + stretchR)):
        edge = (best.ballSkills - r.hands) * PICK_SWING
        # ⚠️ HOW MUCH he beat him to it matters, not merely that he did.
        edge += (dR - dD) * 0.06 - stretchD * 0.30
        # ...and whether he is looking at it. A man running with his back to the throw gets a
        # hand to it; he does not come down with it.
        chance = (PICK_AT_EVEN + edge) * squareToBall(best, b.at, (-_bv[0], -_bv[1])) ** PICK_FACING_EXP
        # ⚠️ THE SAME PHYSICS AS THE RECEIVER'S. A defender running away from the ball, or one
        # meeting a bullet with poor ball skills, does not come down with it either.
        chance -= catchDifficulty(best, b.at, ballSpeed, best.ballSkills)
        if jumpD:
            chance -= jumpLandingCost(best, z)
        if diveD:
            standD = standingCatchReach(best)
            chance -= diveLandingCost(best, (dD - standD) / max(1e-6, reachD - standD))
        if rng.random() < max(0.02, min(0.85, chance)):
            return ('intercepted', best.slot, dR, dD)
        return ('incomplete', best.slot, dR, dD)   # broken up
    if not canR:
        return ('incomplete', None, dR, dD)
    contested = canD
    if CONTEST_BY_REACH and contested:
        # ⚠️ HOW CLOSE HE IS DECIDES HOW MUCH HE DISRUPTS IT (owner, 2026-09-27: *"keep looking at why
        # deep balls are still easy to catch"*). Every contested catch paid a flat 22% whether the
        # defender was draped on him or at the very edge of his reach, and deep coverage is the tight
        # kind: at the contested catches measured, the defender stood 1.13 yards off a deep ball and
        # 1.41 off a short one. The share of his reach the ball sits inside is what his hands can
        # get to. He plays the hands, so facing does not enter: he does not need to see the ball to
        # knock it out, only to catch it (the interception above). Scaled so the MEAN over the
        # contested catches measured stays the flat 22% (`CONTEST_REACH_SCALE`).
        share = max(0.0, min(1.0, (catchRadius(best) - dD) / max(1e-6, catchRadius(best))))
        drop = DROP_AT_EVEN + CONTEST_REACH_SCALE * share - (r.hands - 80.0) * 0.004
    else:
        drop = (CONTEST_DROP if contested else DROP_AT_EVEN) - (r.hands - 80.0) * 0.004
    drop += stretchR
    if diveR:
        drop += diveLandingCost(r, shareR)
    if jumpR:
        drop += jumpLandingCost(r, z)
    drop += catchDifficulty(r, b.at, ballSpeed, r.hands)
    if rng.random() < max(0.01, min(0.95, drop)):
        return ('incomplete', best.slot if contested else None, dR, dD)
    return ('complete', b.to, dR, dD)


# ── actions take time, and the ball is a thing on the field ─────────────────
# ⚠️ ACTIONS RESOLVED INSTANTLY, WHICH IS WHAT THE TURN ORDER USED TO PAPER OVER. A tackle, a
# catch, a jam and a throw all happened in zero time; the only thing that took any was the
# quarterback's escape, hand-rolled as a round counter on `PlayState`. Duration is what retires
# an initiative table honestly -- two overlapping actions both happen and the earlier one
# resolves earlier, and a man mid-action cannot start another.
@dataclass
class Action:
    """Something a player is doing that takes time."""
    name: str
    who: str
    seconds: float                          # remaining
    on: Optional[str] = None                # who it is being done to

    def spend(self, dt: float) -> bool:
        """Advance it. True when it completes on this step."""
        self.seconds -= dt
        return self.seconds <= 0.0


# ⚠️ `ballInAir` WAS A FLAG WITH NO WRITER AND NO READER -- declared on the field and referenced
# nowhere in the codebase. A ball in the air only ever existed on `PlayState`, so no actor could
# see a throw: a corner could not break on it, and an interception was a lookup crediting
# whoever happened to be assigned rather than anything a defender did.
@dataclass
class BallInAir:
    """A pass in flight, as something on the field that players can react to."""
    frm: str
    to: str
    at: Tuple[float, float]                 # where it will come down
    seconds: float                          # until it arrives
    # ⚠️ A BALL HAS A HEIGHT, AND WITHOUT ONE `accuracy` DID NOTHING AT ALL (owner, 2026-09-06:
    # "the QB could overthrow the ball, and that's where a receiver's reach attribute can
    # help"). The arrival point already contained the miss, so a receiver tracking it simply
    # ran to the wrong spot and caught it there -- a badly thrown ball cost the offence not one
    # yard.
    #
    # ⚠️ THE FIX IS NOT A DIFFICULTY SCALAR, IT IS THE THIRD DIMENSION. A lateral miss is one a
    # receiver CAN chase, given flight time -- that is what tracking is, and it is correct. A
    # miss in HEIGHT is the one he cannot, because he cannot grow. So the horizontal error
    # stays in `at` where he can work for it, the vertical error lives here, and `reach` is
    # what decides how much of it he covers.
    z: float = 1.2                          # yards off the ground at arrival; chest is ~1.2
    contested: List[str] = None
    # ── the path, so the ball is an object in flight and not a timer ─────────
    # ⚠️ A BALL WITH NO PATH CANNOT BE PLAYED BY ANYBODY WHO IS NOT AT THE END OF IT (owner,
    # 2026-09-09). `at` + `seconds` is a destination and a countdown: it says where the ball
    # WILL be and nothing about where it IS, so `resolveArrival` could only ever ask who is
    # nearest the landing spot. A tipped ball at the line, a linebacker jumping a route, and a
    # safety under an overthrow are all the same missing fact -- nobody can be UNDER the ball.
    #
    # ⚠️ AND HEIGHT IS PART OF THE PATH, NOT A PROPERTY OF THE ARRIVAL (owner). A single
    # arrival height cannot say whether the ball was six feet up as it crossed the line. Without
    # it "tipped at the line" has no test to fail: every ball would be battable by whoever stood
    # under it, and a lineman would swat deep balls that sailed ten feet over his head. Measured
    # on the real numbers, a quick out crosses the line at 1.92 yd and a deep post at 4.30.
    #
    # ⚠️ NONE OF THIS NEEDS A NEW CONSTANT. `GRAVITY_YPSS` is here, `maxHangSeconds` is a real
    # 45-degree ballistic bound, and `chooseFlight` already picks the T that separates a line
    # drive from a lofted ball. Distance, time, gravity and two endpoint heights determine the
    # parabola completely.
    origin: Tuple[float, float] = (0.0, 0.0)   # where it was released
    z0: float = THROW_Z_RELEASE                # ...and how high
    total: float = 0.0                         # the whole flight; `seconds` counts DOWN from it

    def __post_init__(self):
        if self.contested is None:
            self.contested = []
        if self.total <= 0.0:
            self.total = max(1e-6, float(self.seconds))

    def flown(self) -> float:
        """Seconds since release."""
        return max(0.0, min(self.total, self.total - self.seconds))

    def _vz0(self) -> float:
        """Launch vertical speed, from the two endpoint heights and the flight time."""
        T = max(1e-6, self.total)
        return (self.z - self.z0 + 0.5 * GRAVITY_YPSS * T * T) / T

    def posAt(self, t: float) -> Tuple[float, float, float]:
        """(x, y, z) `t` seconds after release. Horizontal is linear; vertical is the arc."""
        T = max(1e-6, self.total)
        t = max(0.0, min(T, float(t)))
        f = t / T
        return (self.origin[0] + (self.at[0] - self.origin[0]) * f,
                self.origin[1] + (self.at[1] - self.origin[1]) * f,
                self.z0 + self._vz0() * t - 0.5 * GRAVITY_YPSS * t * t)

    def velAt(self, t: float) -> Tuple[float, float, float]:
        """(vx, vy, vz) in yards per second. Horizontal is constant -- no drag is modelled."""
        T = max(1e-6, self.total)
        t = max(0.0, min(T, float(t)))
        return ((self.at[0] - self.origin[0]) / T,
                (self.at[1] - self.origin[1]) / T,
                self._vz0() - GRAVITY_YPSS * t)

    def pos(self) -> Tuple[float, float, float]:
        """Where it is right now."""
        return self.posAt(self.flown())

    def vel(self) -> Tuple[float, float, float]:
        """How fast, right now. ⚠️ Horizontal speed is `distance / T`, so ARM STRENGTH reaches
        it through `chooseFlight`: a harder throw is a shorter T and a faster ball."""
        return self.velAt(self.flown())


# ── the passer reads his own pocket ─────────────────────────────────────────
# ⚠️ A QUARTERBACK WAS TOLD WHETHER HE WAS UNDER PRESSURE. `_fieldRush` computed a boolean
# centrally and `st.pressuredNow` handed it to him, so the man whose whole job is feeling the
# rush was the one actor who never looked at it -- and every passer in the league felt pressure
# at exactly the same instant, however calm or oblivious he was.
#
# ⚠️ WHAT HAPPENS IS PHYSICS; WHAT HE DOES ABOUT IT IS PERCEPTION. `_fieldRush` still decides
# whether a rusher actually got home, because that is the world and not an opinion. This decides
# whether he FEELS it, which is his, and the two can legitimately disagree -- a passer who does
# not see it coming is exactly what a blindside sack is.
#
# ⚠️ HE FEELS TIME, NOT DISTANCE. A rusher eight yards away closing fast is more frightening
# than one at four who has been stood up, and a model that reads distance cannot tell them
# apart. Closing rate is the whole difference between a pocket that is collapsing and one that
# is merely occupied.
POCKET_PANIC_SECONDS = 0.9       # inside this, he feels he has to do something
POCKET_BLIND_SECONDS = 0.8       # seconds he can misjudge that by, at vision 60


def pocketThreat(field, qb):
    """The rusher closing on him soonest, and in how many seconds: (t, defender), or (None, None)."""
    t, who = _pocketClosest(field, qb)
    return t, who


def pocketRead(field, qb, rng=None):
    """How long the passer THINKS he has, in seconds. None means he feels clean."""
    best, _who = _pocketClosest(field, qb)
    if best is None:
        return None
    v = float(getattr(qb, 'vision', 80.0))
    sight = max(0.0, min(1.0, (v - 60.0) / 40.0))
    spread = POCKET_BLIND_SECONDS * (1.0 - sight)
    if rng is not None and spread > 1e-6:
        best = max(0.0, best + rng.gauss(0.0, spread))
    return best


def _pocketClosest(field, qb):
    import math as _m
    best, who = None, None
    for d in field.side(DEFENSE):
        # ⚠️ HE FEELS A COLLAPSING POCKET, NOT ONLY A FREE MAN (owner, 2026-09-22: *"what is the
        # win condition of pass rushers - pressure. pushing their blocker back, collapsing the
        # pocket, forcing the QB to make a decision"*). This skipped anybody with a blocker on
        # him, so a rusher who had driven his man to within a yard of the passer produced no
        # clock at all -- and `best is None` means "he feels clean", so the quarterback stood
        # calmly in a pocket that had already caved in.
        #
        # ⚠️ THIS IS THE HALF THAT REACHES HIM. The same exclusion in `_fieldRush` only decides
        # whether a PRESSURE is recorded, which is a reported stat; removing it there measured
        # byte-identical on every outcome. The decision is made here, off `t = gap / closing`,
        # so this is where a blocked rusher has to show up or the pressure means nothing.
        #
        # ⚠️ AND BEING BLOCKED STILL MATTERS, because the geometry carries it: a blocker doing
        # his job holds his man out at 4.6 yards (measured p50) and the clock stays long, while
        # one being driven back brings him to 2.2 by the sixth round and the clock runs down.
        # The block is priced by where it puts the rusher, which is what a block IS.
        if not isJob(d, 'RushPasser'):
            continue
        dx, dy = qb.x - d.x, qb.y - d.y
        gap = _m.hypot(dx, dy)
        if gap < 1e-6:
            return 0.0, d
        # ⚠️ CLOSING IS RELATIVE: HOW FAST THE GAP SHRINKS, NOT HOW FAST HE RUNS AT ME. This read
        # the rusher's velocity alone, so a quarterback dropping away from a rush that was only
        # keeping pace felt it coming at full speed. Measured once bodies stopped men passing
        # through each other: the throwaway came, overwhelmingly, from rushers held a blocker's
        # body off him -- median 2.3 yards, engaged or walled -- read as closing at 3.2 yards a
        # second. A man the same distance away and moving with him is not getting any closer.
        qvx, qvy = getattr(qb, 'vxs', 0.0), getattr(qb, 'vys', 0.0)
        closing = ((d.vxs - qvx) * dx + (d.vys - qvy) * dy) / gap   # yards per second of gap lost
        if closing <= 0.2:
            continue                                     # not actually coming
        t = gap / closing
        if best is None or t < best:
            best, who = t, d
    return best, who


# ── a blocker looks for work, and reads what his teammates are doing ─────────
# ⚠️ AN UNENGAGED BLOCKER STOOD IN HIS LANE. `RunBlock.target` returned `(los + 0.8, laneY)`
# when he had nobody -- he did not look, so a rusher who came free was free for the rest of the
# play unless he happened to run into somebody. That is the single largest piece of "nothing is
# handed to the actor" still outstanding: every other objective at least reads the man it was
# given, and this one read nothing at all.
#
# ⚠️ A TEAMMATE'S CLAIM IS READ FROM HIS MOTION, NEVER DECLARED. A shared "I have got him" flag
# would be a central assignment wearing a decentralised coat, and it needs an order within the
# tick, which movement does not have. Reading intent off velocity is what players actually do,
# it needs no coordination channel, and it degrades honestly: at the snap nobody is moving yet,
# so nobody can infer anything -- which is exactly why a real protection CALL exists and why
# `_pairTheLine` keeping the pre-snap pairing is legitimate rather than a cheat.
#
# ⚠️ AND "MUCH CLOSER" COUNTS EVEN AT A STANDSTILL, or two blockers beside a stationary rusher
# both take him: neither is moving, so neither can read the other, and the tie is broken by
# nothing. Distance is the tiebreak the geometry already provides.
BLOCK_SEARCH_YARDS = 7.0         # how far a free blocker looks for somebody to hit
BLOCK_CLAIM_COS = 0.30           # how squarely a teammate must be heading at a man to own him
BLOCK_CLAIM_CLOSER = 0.60        # ...or simply be this much nearer, moving or not


def inTheBox(field, d) -> bool:
    """Is he a second-level reader a climbing lineman can get to: a linebacker, not the deep man.

    ⚠️ THE LINEBACKER WAS UNBLOCKABLE BY CONSTRUCTION. `unclaimedThreat` offered a climber only
    the front's jobs, and the second level's is `LastLine`, so a guard who had finished his man
    and climbed walked past the one defender a climb exists for.
    ⚠️ BY THE DEPTH HE IS PLAYING AT, NOT BY HIS CALL. The lineman sees a man reading the run;
    whether that man is the linebacker or the deep safety is not written on him, it is where he
    stands. The line is halfway between the two holds (`SECOND_LEVEL_HOLD`, `LAST_LINE_HOLD`).
    The deep man sits out of every lineman's reach until he comes down, and letting a lineman
    chase him there measured a run game of 14.7 yards a carry.
    """
    if not isJob(d, 'LastLine'):
        return False
    return (d.x - field.los) < BOX_DEPTH


def assignedMen(field, blocker) -> set:
    """The defenders a teammate of this blocker is assigned to by the call: a man or a stalk."""
    real = getattr(field, 'field', field)
    out = set()
    for m in (real.side(blocker.side) if hasattr(real, 'side') else ()):
        if m.slot == blocker.slot:
            continue
        job = liveObjective(m)
        for key in ('man', 'stalk'):
            v = getattr(job, key, None) if isinstance(job, (RunBlock, LeadBlock)) else None
            if v:
                out.add(v)
    return out


def unclaimedThreat(field, blocker):
    """The man this blocker picks up, decided by looking rather than by being told."""
    import math as _m
    best, bestD = None, None
    mates = [m for m in field.side(blocker.side)
             if m is not blocker and m.engagedWith is None
             and isJob(m, 'RunBlock', 'PassBlock', 'LeadBlock', 'ProtectPocket')]
    # ⚠️ A MAN A TEAMMATE IS ASSIGNED TO IS CLAIMED (owner, 2026-09-24, the missing middle). The
    # claim test only asked who was already heading at a man, so the climbing tackle beat the
    # blocking back to the linebacker over him -- two blockers on one man -- and the off-ball
    # linebacker the climb exists for went free: measured, he made the first contact unblocked on
    # 203 of 941 runs that died short. Who has whom is the call, known to every blocker in the
    # huddle (the same source `INLINE_MAN` is).
    assigned = assignedMen(field, blocker)
    for d in field.side(DEFENSE):
        if d.engagedWith is not None or d.slot in assigned:
            continue
        if not (isJob(d, 'RushPasser', 'FillGap', 'PursueBall', 'Contain') or inTheBox(field, d)):
            continue
        dist = _field.distance(blocker.pos, d.pos)
        if dist > BLOCK_SEARCH_YARDS:
            continue
        taken = False
        for m in mates:
            md = _field.distance(m.pos, d.pos)
            if md >= dist:
                continue
            if md < dist * BLOCK_CLAIM_CLOSER:
                taken = True
                break
            dx, dy = d.x - m.x, d.y - m.y
            n = _m.hypot(dx, dy)
            sp = _m.hypot(m.vxs, m.vys)
            if n > 1e-6 and sp > 0.5 and (m.vxs * dx + m.vys * dy) / (n * sp) > BLOCK_CLAIM_COS:
                taken = True
                break
        if taken:
            continue
        # ⚠️ HE BLOCKS THE MAN THREATENING THE BALL, NOT THE NEAREST MAN. Ranking by distance
        # to HIMSELF sends him at whoever happens to be beside him -- including defenders
        # running away from the play -- and he leaves the lane to do it. Measured, that cost
        # ypc 4.87 to 3.52 while blocking nobody who mattered. A lineman who has lost his man
        # looks for the one who is about to make the tackle.
        who = field.ballCarrier
        mark = field.actors.get(who) if who else None
        threat = _field.distance(d.pos, mark.pos) if mark is not None else dist
        if bestD is None or threat < bestD:
            best, bestD = d, threat
    return best


# ⚠️ A BLOCKER WITH NOTHING TO DO AT THE LINE GOES AND FINDS SOMETHING (owner, 2026-09-30: *"blockers just need to
# find ways to be productive. get downfield and get in between defenders and the path of the runner if they cant find
# anyone to block at the line"*). A lineman whose man was gone and who saw nobody within reach went to a spot just past
# the line in his own lane and stood there for the rest of the play; a receiver whose corner had been blocked by
# somebody else kept walling a man who was already walled. Once the ball is handed off, a blocker with no work takes
# the defender who will get to the runner soonest that he can get to first -- not one already behind the runner (a
# clip), not one a teammate has -- and gets between him and the ball (`breakDownSpot`, led by `_blockLead`). With nobody
# like that he runs ahead of the ball, off its lane, so the next man to show is in front of him.
DOWNFIELD_WORK = True
DOWNFIELD_THREAT_YARDS = 15.0    # a man further from the runner than this is not yet his problem


def _teammatesMen(field, a) -> set:
    """Defenders a teammate already has: by the call (`assignedMen`) or by his own choice (`committed`)."""
    real = getattr(field, 'field', field)
    out = set(assignedMen(field, a))
    for m in (real.side(a.side) if hasattr(real, 'side') else ()):
        if m.slot == a.slot:
            continue
        job = liveObjective(m)
        c = getattr(job, 'committed', None) if isinstance(job, (RunBlock, LeadBlock)) else None
        if isinstance(c, str):
            out.add(c)
        if m.engagedWith:
            out.add(m.engagedWith)
    return out


def downfieldWork(a, field, mine=None, escort=True):
    """(where to go, whose man) for a run blocker with no work at the line, or None before the ball is handed off."""
    c = field.get(field.ballCarrier) if field.ballCarrier else None
    if c is None or c.slot == a.slot or c.slot == 'qb':
        return None
    hx, hy = carrierHeading(field, c, getattr(a, 'playCall', None))
    taken = _teammatesMen(field, a)
    best = None
    for d in field.side(DEFENSE):
        if d is c or getattr(d, 'downFor', 0.0) > 0.0 or d.engagedWith not in (None, a.slot):
            continue
        if d.slot in taken and d.slot != mine:
            continue
        if (d.x - c.x) * hx + (d.y - c.y) * hy < -RETURN_CLIP_YARDS:
            continue                              # behind the runner: blocking him would be a clip
        toBall = _field.distance(d.pos, c.pos)
        if toBall > DOWNFIELD_THREAT_YARDS or _field.distance(d.pos, a.pos) > toBall + 3.0:
            continue
        score = toBall + 0.5 * _field.distance(d.pos, a.pos)
        if best is None or score < best[0]:
            best = (score, d)
    if best is not None:
        d = best[1]
        return breakDownSpot(a, d, c.x, c.y, _blockLead(a, d, field)), d.slot
    if not escort:
        return None
    side = 1.0 if (a.x - c.x) * -hy + (a.y - c.y) * hx >= 0.0 else -1.0
    ahead = (a.x - c.x) * hx + (a.y - c.y) * hy
    off = LEAD_ESCORT_SIDE + 0.5 * max(0.0, LEAD_ESCORT_AHEAD - ahead)
    return (c.x + hx * LEAD_ESCORT_AHEAD - hy * side * off, c.y + hy * LEAD_ESCORT_AHEAD + hx * side * off), None


BLOCK_RELEASE_PAST_YARDS = 1.0   # how far the ball must be past a blocked man to free him
BLOCK_MIRROR_BY_FEEL = True 
PASS_MIRROR_BY_FEEL = True       # ...and an engaged pass blocker too (he anchors on where his man is)
     # an engaged blocker re-aims every slice (he feels his man move)
RUN_BLOCK_BALLSIDE = True        # an engaged run blocker drives his man away from the ball
# ⚠️ OFF, AND THE REASON IS A FINDING ABOUT THE BLOCKERS, NOT THE TEST (2026-09-24). Measured over
# 1,600 carries each: the positional shed test alone took the run game 3.33 -> 3.09 ypc and stuffs
# 20.7% -> 26.8%, because blockers mostly are NOT between their man and the ball -- they arrive from
# the side and cannot get across a man's face fast enough. Scoring coverage by position just charges
# them for it. The drive toward the ball side (`RUN_BLOCK_BALLSIDE`) is what helped (3.45 ypc,
# 10-20 2.4% -> 3.2%); turn this back on once blockers can take and hold the ball side.
SHED_BY_POSITION = False         # a block sheds only once the blocker is off his man's path (`_stillCovers`)
SHED_REENGAGE_SECONDS = 0.75     # a man who just beat his blocker cannot be picked straight back up by him
SHED_RECOVERY_SECONDS = 0.35     # how long getting off a block keeps costing him
SHED_STRIDE = 0.55               # share of his stride while he is still coming off it


# ── drag: a body in the way costs you ground ────────────────────────────────
# ⚠️ EVERY PLAYER MOVED AS THOUGH THE OTHER TWENTY-ONE WERE NOT THERE. Only the ball carrier
# was ever slowed by traffic (`trafficFraction`, passed as `fractions={'rb': ...}`); the five
# linemen and four rushers who are supposed to BE the obstacle passed straight through each
# other. That is why the line resolved in a single instant and why the run distribution piled
# up at 0-1 yards with nothing in between -- there was no line, only a row of dots.
#
# ⚠️ DIRECTIONAL, AND THAT IS NOT A DETAIL. Drag applies only to bodies AHEAD of where he is
# going, never behind or beside. A symmetric push is the documented deadlock: two men near each
# other both freeze, and a beaten defender can never disengage. See `docs/STEERING_NOTES.md`.
#
# ⚠️ A PRODUCT, NOT A SUM. Costs compose multiplicatively so a crowd is worse than one man
# while the result stays bounded in (0, 1] -- summing lets a pile drive the fraction negative
# and a player run backwards out of a scrum.
#
# ⚠️ AND SOMEBODY WHOSE JOB IS TO IMPEDE YOU COSTS MORE. A blocker is not scenery that happens
# to be in the way; being in the way IS his objective, and `DRAG_ACTIVE` is the difference
# between a body and a block.
DRAG_ENABLED = True
DRAG_REACH = 1.725                 # yards ahead of him a body still costs anything
DRAG_WIDTH = 1.465                 # ...and how far off his line it has to be to stop mattering
# ⚠️ DRAG IS SHARED BY EVERY PLAYER, SO IT CANNOT BE FITTED ON THE RUN ALONE. A run-band fit
# moved this to 0.635 and took the PASS RUSH with it: sacks **6.18% -> 0.21%** and pressure
# 40.5% -> 26.9%, because a rusher fighting through traffic keeps a fraction of his stride and
# never reaches the passer. Nothing in the run objective could see that. Any constant read by
# both phases has to be scored against both.
DRAG_MAX = 0.212                  # most one body directly in his path can take
DRAG_ACTIVE = 2.18                # multiplier for someone actively trying to impede him
DRAG_FLOOR = 0.15                # he is never fully pinned by traffic alone
# ⚠️ A BLOCK IMPEDES, IT DOES NOT PIN. Off restores the old freeze, where an engaged player did
# not move at all -- kept only as an A/B arm, because the freeze is not a model of anything.
# ⚠️ OFF: THE MODEL IS RIGHT AND THE IMPLEMENTATION IS HALF-BUILT. Turning the freeze off
# breaks PASS PROTECTION, which the freeze was silently holding together: measured with it on,
# sacks **36.75%** and pressure **84.8%** against a real 7.0 and 35, plus run band error 79.5.
# `RunBlock` got the interpose treatment and `PassBlock`/`ProtectPocket` did not, so a rusher
# walks past a blocker still aiming at a spot. Finish those, then refit -- and refit BOTH
# phases, since every run constant here was tuned against the frozen model.
# ⚠️ A BLOCK IS A PUSH AND AN IMPEDIMENT, NOT A PIN (owner, 2026-09-07: *"blockers can't hold a
# defender... they can just push out of the way and block their path"*, and *"the blocked player
# should be trying to move to their objective"*). The model behind this flag is that one: the
# engaged pair both keep moving, the blocked man works toward the ball carrier, the blocker
# interposes, and `dragOn` does the work -- a man with hands on you costs you ~85% of your
# stride, and a man you have BEATEN costs you ~3%.
#
# ⚠️ IT IS OFF BECAUSE IT DOES NOT YET BEAT THE FREEZE ON DATA IT HAS NOT SEEN, AND THAT IS THE
# ONLY reason. Fitted jointly over run bands and pass rates it reached band error 11.4 with
# sacks 6.00 (real 7.0), pressure 36.0 (35) and completion 64.9 (65) -- better than the freeze on
# every one of those. On HOLDOUT seeds it read **17.7 against the freeze's 8.7**: the fit was
# overfitted to two training seeds, not a real gain. Two joint fits are recorded in the session;
# the constants they produced are NOT in this file, because they are wrong for the frozen model
# and applying them with the flag off measured 31.8.
#
# ⚠️ AND THE FREEZE IS LOAD-BEARING FOR PASS PROTECTION, WHICH IS THE FINDING WORTH KEEPING.
# Lifting it with nothing in its place put sacks at 36.75%; wiring the engaged drag brought that
# to 16.7%, aiming blockers at where their man WILL be to 12.9%, and refitting the pass-block
# knobs (`BLOCK_DECAY_PER_TICK`, `SHED_*`) to 6.00. So protection has been working PARTLY because
# a blocked rusher could not move, and any future attempt has to refit those knobs too -- they
# were every one of them tuned against a frozen man.
#
# ⚠️ SECOND ATTEMPT, 2026-09-07, WITH THE TWO PASS-SIDE FAULTS FIXED AND A HONEST FIT. Two
# structural bugs were found on the protection side, both invisible under the freeze:
# `_pocketDrift` DOUBLE COUNTS (it hand-writes the collapse because `advance` pins the pair, so
# with them free to move the rusher advances twice -- gating it took unfitted sacks 13.0 -> 9.79),
# and `ProtectPocket` never mentioned the man it was engaged with, so a back held his landmark
# while his rusher walked around him. Fitted over 18 knobs and FIVE training seeds:
#
#             band err    sack    pressure   completion      (real: 7.0 / 35 / 65)
#   freeze         8.7    5.28        38.5         62.6      <- shipped
#   impediment    13.5    6.53        41.5         63.6
#
# ⚠️ IT IS BETTER AT THE PASS RUSH AND WORSE AT THE RUN, WHICH IS WHY IT IS STILL OFF. Sacks and
# completion both moved toward real; the run distribution did not -- 1-3 yard carries came in at
# 20.7% against 25 and 7-15 at 22.2% against 18, i.e. too many medium runs and too few short
# ones. That is a tuning gap rather than a structural one, and it is the ONLY thing left.
#
# ⚠️ FIVE SEEDS LARGELY CURED THE OVERFIT, so do not go back to two: the train/holdout gap fell
# from 11.4/17.7 to 10.3/13.5. The fitted constants are deliberately NOT applied -- they are
# wrong for the frozen model (measured 31.8 with the flag off) -- but they are recorded here so
# the next attempt starts from them rather than from the frozen values:
#   BLOCK_ENGAGED_DRAG 8.282  BLOCK_ENGAGED_FLOOR 0.025  DRAG_MAX 0.181  DRAG_ACTIVE 2.623
#   RUN_DRIVE_BIAS 1.148  BLOCKED_AT_EVEN 0.994  RUN_BLOCK_DECAY_PER_TICK 6.662
#   RUN_SHED_ADVANTAGE 28.205  MESH_SPEED_KEPT 0.949  SECOND_LEVEL_CUSHION 7.812
#   SECOND_LEVEL_HOLD 9.083  TACKLE_AT_EVEN 0.891  LAST_LINE_CUSHION 12.149
#   LAST_LINE_HOLD 23.008  BLOCK_DECAY_PER_TICK 11.799  SHED_ADVANTAGE 36.408
#   SHED_STRIDE 0.368  SHED_RECOVERY_SECONDS 0.629
#
# ⚠️ AND THE FIT IS EXPENSIVE FOR WHAT IT DECIDES -- 18 knobs at `popsize=5` with `init='sobol'`
# rounds the population UP TO A POWER OF TWO (90 -> 128), so the budget was ~1,150 evaluations
# and over two hours. Fit fewer knobs, or expect the bill.
# ⚠️ THE FLAG GATES TARGETING AS WELL AS MOTION, deliberately: `blockSpot` and the ball-following
# hole in `assignLeadBlocks` change where blockers aim under BOTH models, and the shipped
# constants were fitted for the old aim -- ungated they regressed the frozen model from 8.7 to
# 17.7. With them gated the frozen path is byte-identical to what it was.
# ⚠️ THE HONEST MODEL IS THE MODEL NOW (owner, 2026-09-08: *"why are we still using the frozen
# block model?"*). It was kept as the default while it lost on the run bands, on the reasoning
# that it was "what ships" -- which was wrong: NOTHING ships from this branch, production runs
# the legacy engine, and the frozen model is the one the owner rejected outright ("blockers
# can't hold a defender, literally a penalty in real football"). Carrying both doubled every
# measurement and forced every correctness fix to be gated.
#
# Set FLOOS_BLOCK_IMPEDIMENT=0 to get the frozen model back for a comparison. It is kept only
# as a control and it is NOT maintained: its constants were fitted before the blocking geometry,
# the positional blocking scale and the tackle floor were fixed.
BLOCK_AS_IMPEDIMENT = _os.environ.get('FLOOS_BLOCK_IMPEDIMENT', '1') != '0'
# ⚠️ THE SHED IS GEOMETRY NOW, so `RUN_SHED_ADVANTAGE`, `BLOCK_DECAY_PER_TICK` and
# `BEATEN_RECOVERY_SECONDS` ARE DELETED with it, and `CONTEST_RADIUS` (the fitted 2.289-yard
# tackle range, replaced by arm's reach) went with the tackle. A man is off a block when the
# blocker is no longer in his way -- not when a rating difference plus a per-tick bonus plus a
# gaussian clears a threshold. ⚠️ `SHED_ADVANTAGE`, `RUN_BLOCK_DECAY_PER_TICK`, `BLOCK_ROLL_SD`
# and `RUN_DRIVE_BIAS` SURVIVE, and only inside `_driveTheBlocks` -- the direct position write
# that is stage 5's remaining item. They die with it, not with the shed.
#
# ⚠️ `BLOCK_ENGAGED_DRAG` AND `BLOCK_ENGAGED_FLOOR` ARE DELETED (§14.3, stage 4). They were the
# two dials that made a block a slow clock: one said a man with hands on you is 3.4x harder to
# run THROUGH than a bystander, the other said he can take all but 6.5% of your stride. Neither
# named a physical quantity -- they named an outcome, and what they actually did was spend the
# rusher's tick rather than push him. `resolveContact` replaces both with the rigid normal
# constraint, which takes no parameter at all.


def _impeding(a, other, field=None) -> bool:
    """Is this man's JOB to be in that man's way, right now.

    ⚠️ A MAN YOU HAVE JUST BEATEN IS NOT STILL BLOCKING YOU. He is still a BODY -- base drag
    stands, because you are standing inside him -- but the `DRAG_ACTIVE` multiplier is for
    somebody doing the job, and the whole meaning of a shed is that he is not doing it any
    more. Left in, winning your rep bought nothing: measured, a free rusher closed **0.83
    yards a round** against a stride of roughly six, sitting on `DRAG_FLOOR` almost every
    round, so he needed about seven clear rounds to cover the five and a half yards he sheds
    at and a play lasts six.
    """
    o = other.objective
    if o is None:
        return False
    if other.side == a.side:
        return False
    if not isinstance(o, (RunBlock, PassBlock, LeadBlock, ProtectPocket)):
        return False
    if field is not None and getattr(field, '_beaten', {}).get((other.slot, a.slot), 0.0) > 0.0:
        return False
    return True


# ── contact: two bodies do not pass through each other ───────────────────────
# ⚠️ THIS IS THE ONE CONTACT LAW, AND IT TAKES NO PARAMETER AT ALL. It is the rigid normal
# constraint: along the line between two bodies that are being pressed together, they move as
# ONE body of their combined mass under the sum of what they are pushing with. Everything else
# falls out of that.
#
#   n            the unit vector from one body to the other -- the contact normal
#   fa, fb       what each man's forces are doing along it, this slice
#   an           (fa + fb) / (ma + mb)      the acceleration they must share
#   the contact  ma*an - fa   on one,   mb*an - fb   on the other
#
# Those two are equal and opposite by construction, so it is Newton's third law rather than a
# rule about blocking. ⚠️ **NO CONSTANT SETS THE OUTCOME**: who gives ground is decided by mass
# and by how hard each man's legs push, both of which are properties of a body.
#
# ⚠️ AND THIS IS WHY A HELD BLOCK STOPS BEING A DICE ROLL. Two evenly-matched men produce
# `an ~ 0` -- both stop dead ALONG THE NORMAL, which is what a stalemate at the point of contact
# actually is. Nobody had to win. A stronger blocker gives a NEGATIVE shared acceleration and
# drives the pair backwards; a stronger rusher walks the pocket in, which is `_pocketDrift`
# without `_pocketDrift`.
#
# ⚠️ AND GOING AROUND IS FREE, WITHOUT AN ANISOTROPY CONSTANT. The constraint is expressed
# ALONG THE NORMAL and touches nothing else, so the rusher's lateral drive is untouched: he can
# work across the blocker's face at his full leg force while being stopped dead through him.
# §14.2 asked for resistance that is "strong along the blocker's axis, weak laterally" -- a
# normal force is that by definition, not by tuning.
#
# ⚠️ IT DOES NOT KILL THE RELATIVE NORMAL VELOCITY. A true rigid contact also removes the
# closing speed as an IMPULSE; this only removes the closing ACCELERATION. For a block that is
# right (the two are already nearly at rest against each other -- measured p50 0.77 yards apart
# at 0.63 and 0.50 yd/s) and for a COLLISION it is not, which is §14.1d's "a hit is an impulse
# before it is a roll" and belongs with the tackle at stage 5.
# ⚠️ `CONTACT_DISTANCE` IS DEFINED WITH `BODY_RADIUS`, further down the file, because it IS
# `BODY_RADIUS` -- two men touch when their centres are two radii apart, and stating it twice
# is how two definitions of one distance start to drift. Python resolves it at call time.
def pressingInto(m, nx: float, ny: float) -> float:
    """How much of this man's intent points the way `(nx, ny)` does. 0 means across it or away.

    ⚠️ THIS IS WHAT MAKES ONE CONTACT LAW SAFE TO POINT AT THE WHOLE FIELD. Stage 4 had both
    men brace at full leg force unconditionally, which is right for two men who are both
    pressing and WRONG for two who merely touch -- a heavy man standing beside a light one
    would push the pair along for no reason at all. Intent is the condition: a man drives into
    what he is trying to get to, and past everything else.

    ⚠️ MEASURED BEFORE IT WAS BUILT, over 13,000 engaged pairs on real rosters: a BLOCKER's
    intent points at the man he is on with a median `n . w` of **+0.90**, and 92% of the time
    it is past +0.5. The rusher reads +0.81 and 77%, with **13.4% pointing AWAY** -- those are
    the men who have worked past their blocker, and their press falling off is the shed
    starting to be geometric on its own.

    ⚠️ IT IS INTENT, NOT HIS FORCE. An anchoring blocker's steering force is nearly zero (he is
    standing where he wants to be), so its DIRECTION is whatever rounding leaves behind. His
    target is what says where he is driving. §14.1c allows exactly this: role decides where a
    man is trying to go, and nothing else.

    ⚠️ IT READS `aimx`/`aimy`, NOT `_pending`. `_pending` is consumed by `stride()` and gone, so
    anything asking this question AFTER movement -- `contestCarrier` runs on `onStep`, at the end
    of the slice -- would silently read zero and conclude that nobody on the field is reaching
    for anybody. A man's intent outlives the step that acted on it.
    """
    return max(0.0, nx * float(getattr(m, 'aimx', 0.0)) + ny * float(getattr(m, 'aimy', 0.0)))


def _armsPressing(m, into: float) -> float:
    """How far past his body his hands are toward a man he presses into by `into` (0..1): the part of his arms that is
    always out (`ARM_REACH_ALWAYS`), and the rest extended in proportion to the press."""
    full = armsOf(getattr(m, 'reach', 80.0))
    keep = min(ARM_REACH_ALWAYS, full) if ARMS_ALWAYS_OUT else 0.0
    return keep + (full - keep) * into


def tacklerReach(d) -> float:
    """How far from a carrier's centre a defender has his hands on him: two bodies and his arms -- the contact law's
    distance (`reachBetween`) for a man pressing in on a carrier who is not pressing back.

    ⚠️ ONE DEFINITION FOR EVERY READ OF A TACKLER (body audit, 2026-10-02). A blocked man and an engaged one were read at
    two bodies plus arms, a free one at ONE body plus arms -- a third of a yard short of where contact actually starts --
    in the slide (`slideNow`), the open-field read (`_steerForGround`) and the quarterback's step-up lane
    (`initiative._groundStraightUp`): the man who could tackle him was the one he judged furthest off."""
    return 2.0 * BODY_RADIUS + armsOf(getattr(d, 'reach', 80.0))


def reachBetween(a, b, nx=None, ny=None, intoB=None, intoA=None) -> float:
    """How close two men have to be for one to have hands on the other.

    ⚠️ ARMS ARE EXTENDED FOR SOMEBODY, NOT PERMANENTLY. A man reaching for you can hold you off
    at arm's length; a man running past you has his arms running too, and his torso is the only
    place he is in your way. Reading the full reach for both would make two men jogging past
    each other at 1.75 yards a collision. ⚠️ Except the part that is always out (`ARM_REACH_ALWAYS`,
    elbows and hands at his sides): it lived in the body until the body was measured, and leaving
    it to the press took reach off every man not driving straight into another (`_armsPressing`).

    ⚠️ ONE ARM REACHES AS FAR AS TWO, so commitment does NOT shorten this -- it grades what the
    contact can DO (`gripHold`). An earlier build gated reach on `armsOn` and that was wrong
    for the reason the owner gives: *"a defender engaged in a block mostly cant do much more than
    get one arm on the runner, thats an arm tackle, and the runner with sufficient power should be
    able to run through it."* He is not absent from the gap, he is weak in it. Gating the reach
    made him absent -- measured, stuff rate 17.6% -> **0.1%**, because nothing touched the back at
    the line at all.

    ⚠️ AND THE FRONT STILL HAS NO HOLE IN IT ARITHMETICALLY, which is why that matters: the
    linemen align 2.2 yards apart and a carrier needs `2 x (BODY_RADIUS + arms)` = **2.75 yards**
    between two centres to pass without entering somebody's reach. He is going to be reached. The
    question is only whether the man reaching him has anything behind it.
    """
    if nx is None:
        dx, dy = b.x - a.x, b.y - a.y
        d = (dx * dx + dy * dy) ** 0.5
        if d < 1e-9:
            return 2.0 * BODY_RADIUS
        nx, ny = dx / d, dy / d
    if intoB is None:
        intoB, intoA = pressingInto(a, nx, ny), pressingInto(b, -nx, -ny)
    # ⚠️ TWO OPT-IN EXCEPTIONS, FOR A FIELD GOAL LINE (`fieldgoal`), AND NOTHING ELSE SETS THEM. NFL tracking puts a field
    # goal's interior rusher a median 0.71 yards from the nearest protector at the kick (`bdb_fg.py`), chest to chest at
    # his shoulder -- inside this law's one-yard disc plus two arms, where every pair stalled a yard in front of the line.
    # `handsIn`: a man sealing his gap does not punch out, so his arms add nothing. `chestToChest`: two men squared up to
    # each other meet across the depth of their bodies (`bodyExtent`), not the width of their shoulders.
    armsA = 0.0 if getattr(a, 'handsIn', False) else _armsPressing(a, intoB)
    armsB = 0.0 if getattr(b, 'handsIn', False) else _armsPressing(b, intoA)
    if getattr(a, 'chestToChest', False) and getattr(b, 'chestToChest', False):
        return bodyExtent(a, nx, ny) + bodyExtent(b, -nx, -ny) + armsA + armsB
    return 2.0 * BODY_RADIUS + armsA + armsB


# ⚠️ CONTACT WAS A POSITION TEST AT A SLICE BOUNDARY, SO WHETHER TWO MEN COLLIDED DEPENDED ON
# THE SAMPLING GRID RATHER THAN ON THEIR MOTION. A slice is 0.25s and the band between two
# touching bodies (`2 * BODY_RADIUS`, 1.0 yards) and the far edge of reach (~1.6) is about SIX
# TENTHS OF A YARD wide -- so anybody travelling faster than 2.4 yd/s steps clean over it
# between one sample and the next and is never recorded as having hit anybody.
#
# ⚠️ MEASURED, AND IT WAS NOT A ROUNDING ERROR: backing the SAME head-up front off the ball
# from x=1.0 to x=1.6 took sacks 1.07% -> 8.93%, and the response was not monotonic -- it
# peaked near 1.5 and COLLAPSED BACK to ~1% at x=1.8-2.0, which no physical account of a
# neutral zone predicts. Raising `MOVEMENT_SUBSTEPS` 3 -> 12 then moved the x=1.6 arm 8.93% ->
# 4.28%, i.e. about half the apparent effect of the alignment was the timestep. A constant
# chosen on that curve would have been fitted to the grid.
#
# ⚠️ IT IS THE SAME FIX `closestApproach` ALREADY IS FOR THE TACKLE, arrived at from the other
# side: the carrier contest has swept its contact since it was written precisely because "a
# tick is 0.75s and a carrier covers four to six yards in it". The front had the identical
# problem at a quarter of the distance and nobody had asked.
#
# ⚠️ AND IT IS WHAT §24 NAMED AS THE PREREQUISITE for both the traffic work and the carrier
# joining the contact system: "two ranges and two moments for one event". This makes them one
# moment. The pair set is still staged (engaged pairs only) -- that is stage 5 and unchanged.
SWEPT_CONTACT = True             # test contact along the slice, not at its boundary
# ⚠️ STAGE 5's STAGING SWITCH -- which PAIRS are handed to the one contact law, never what the
# law does. 'engaged' reproduces stage 4 exactly.
#   engaged             just the blocks (stage 4)
#   opposing-nocarrier  every cross-side pair except the ball carrier's
#   opposing            ...including his
#   all-nocarrier       every pair of bodies except the ball carrier's
CONTACT_PAIRS = 'engaged'


def contactEntry(a0, a1, b0, b1, radius: float) -> float:
    """When during the slice these two first come within `radius`. 0.0 if they start inside it.

    ⚠️ THIS IS NOT `closestApproach`, AND THE DIFFERENCE IS THE WHOLE OF THE TIME-SCALING. For a
    pair that is ALREADY pressing, the nearest they get is at the END of the slice -- so sizing
    the contact's duration off closest approach hands two men leaning on each other a `held` of
    ZERO and deletes the brace holding them apart. Measured with that mistake in: sacks 1.12% ->
    44.12% and pressure to 98.32%, the rusher walking through an unresisting blocker.

    ⚠️ CLOSEST APPROACH ANSWERS "DO THEY TOUCH"; THIS ANSWERS "FROM WHEN". Both are needed and
    they are different questions about the same swept pair.
    """
    px, py = a0[0] - b0[0], a0[1] - b0[1]
    vx = (a1[0] - a0[0]) - (b1[0] - b0[0])
    vy = (a1[1] - a0[1]) - (b1[1] - b0[1])
    pp = px * px + py * py
    rr = radius * radius
    if pp <= rr:
        return 0.0                               # already in contact when the slice opened
    vv = vx * vx + vy * vy
    if vv <= 1e-12:
        return 1.0                               # not moving relative to each other, never meet
    pv = px * vx + py * vy
    disc = pv * pv - vv * (pp - rr)
    if disc < 0.0:
        return 1.0
    t = (-pv - disc ** 0.5) / vv
    return min(1.0, max(0.0, t))


def unopposedStep(m):
    """Where this man would END the slice, and how fast, if nobody touched him.

    ⚠️ THE PREDICTION HAS TO INCLUDE THE FORCES HE HAS ALREADY BANKED, or it is last slice's
    velocity and systematically under-reads a man accelerating off the ball -- which is exactly
    the man this exists to catch. `_pending` is set by `moveToward(defer=True)` and consumed by
    `stride()`, so between those two calls this reproduces what `stride` is about to do without
    touching a thing.

    ⚠️ IT IS UNOPPOSED ON PURPOSE. "Will these two collide" is a question about what each man is
    TRYING to do; resolving the contact is what then stops him doing it. Predicting the already-
    constrained path would ask whether two men who have stopped are about to meet, which is the
    question the boundary test was failing at.
    """
    pend = getattr(m, '_pending', None)
    if pend is None:
        return m.pos, m.vxs, m.vys
    seconds, cap, ux, uy, d, arrive = pend
    mass = m.mass
    vx = m.vxs + m.forceX / mass * seconds
    vy = m.vys + m.forceY / mass * seconds
    sp = (vx * vx + vy * vy) ** 0.5
    if sp > cap and sp > 1e-9:
        vx, vy = vx / sp * cap, vy / sp * cap
        sp = cap
    step = sp * seconds
    if not (MOMENTUM_ENABLED and not arrive):
        step = min(step, d)
    if sp > 1e-9:
        ux, uy = vx / sp, vy / sp
    return (m.x + ux * step, m.y + uy * step), vx, vy


# ⚠️ EVERY MAN TAKES UP SPACE (owner, 2026-09-24: *"there's also the issue of players being able
# to phase through teammates. every player should take up space and collide with every other
# player regardless of team"*). The contact law settled ENGAGED pairs only, so a back ran through
# his own guard, a pass-protecting back walked through his quarterback, and a rusher who had
# beaten his block passed through the next blocker he met. `True` gives every unengaged pair a
# body; `False` is the old field exactly.
BODY_COLLISIONS = True
AVOID_LOOKAHEAD = 3.0     # yards ahead a man looks for a body in his way, at least...
AVOID_LOOKAHEAD_SECONDS = 1.5   # ...or this long at the speed he is going, whichever is further
AVOID_GOAL_YARDS = 1.5    # a body this near his goal IS his goal, and is not gone round
AVOID_CLEARANCE = 1.1     # how wide of the body's centre he aims, in body widths
AVOID_LEAD = 2.0          # how hard he asks for the sideways move, against the time he has to make it
PASSER_CONTACT_SLACK = 1.05  # a blocker this close (in body widths) is up against his passer
AVOID_EASE_YARDS = 3.0    # he aims round a body no closer than this, so he eases past rather than cuts
# ⚠️ A MAN WHO IS NOT TRYING TO HIT YOU DOES NOT CARRY YOU (owner, 2026-09-28: *"I see that alot where
# players sort of bulldoze other players in their way even if they arent trying to. player bodies
# seem to enforce the full radius, whereas real player bodies are able to slip by in small gaps"*).
# Two parts, both about the BODY, not about any rate. (1) SLIP, DON'T CARRY: in incidental contact
# each man loses only his own speed into the other; the old law shared the closing speed mass-weighted,
# so a lineman walking into a rusher who was not bracing carried him along, and a back leaking out
# carried whoever he met. (2) A BODY IS NOT A DISC (`bodyExtent`): wide across the shoulders, shallow
# chest to back, and the HIPS say which is which (owner: *"it should probably depend on the players
# hips as well, real players are usually able to orient their body sort of parallel to their movement
# to squeeze through"*). Blocks and tackles are not incidental and keep the full body
# (`resolveContact`, the tackle contest). `False` is the old law exactly.
BODIES_SLIP = True
BODY_DEPTH = 0.25         # half a man's depth chest to back, in pads (`BODY_RADIUS` is half his shoulders)
SQUEEZE_MIN_SPEED = 1.0   # yards a second: moving at least this fast, a man free to turn can squeeze


def bodyExtent(m, nx: float, ny: float) -> float:
    """How far his body reaches toward unit direction (nx, ny): an ellipse, `BODY_RADIUS` across the
    shoulders and `BODY_DEPTH` chest to back.

    ⚠️ HIS HIPS SET HIS SHOULDERS, UNLESS HE CAN TURN THEM. A man whose job holds his hips -- a pass
    blocker squared to his rusher, a backpedalling corner, a receiver turned to the ball -- presents
    what his hips give him (`faceWant`, the same test `FACING_ONLY_WHEN_HELD` uses for speed). A man
    moving and free of that squeezes: he turns a shoulder into his path, so beside his path he is only
    as wide as he is deep, and he slips a gap a squared man could not.
    """
    speed = (m.vxs * m.vxs + m.vys * m.vys) ** 0.5
    if getattr(m, 'faceWant', None) is None and speed >= SQUEEZE_MIN_SPEED:
        sx, sy = m.vxs / speed, m.vys / speed          # shoulders turned into line with his path
    else:
        sx, sy = -m.fy, m.fx                           # shoulders square to his hips
    c = nx * sx + ny * sy
    c2 = min(1.0, c * c)
    return (BODY_RADIUS * BODY_RADIUS * c2 + BODY_DEPTH * BODY_DEPTH * (1.0 - c2)) ** 0.5


def resolveBodies(a, b, yields=None) -> None:
    """Two bodies that are not blocking each other still cannot occupy the same ground.

    ⚠️ NOT THE CONTACT LAW, AND THAT IS THE POINT. `resolveContact` is a braced press: legs driven
    into the other man at full exertion, hands holding him laterally, reach out to the arms. Handed
    every pair it was measured and reverted (pressure 15% -> 7%, sacks to zero) because receivers
    and corners, rushers and unengaged blockers all started SHOVING each other. A man running past
    a teammate is not trying to move him. So this is the part of a collision that is geometry and
    nothing else: the closing speed along the line between the two dies (mass-weighted, no bounce),
    and neither may drive further into the other. Nobody gains a push, nobody loses one.

    ⚠️ ACROSS THE CONTACT HE IS FREE, which is what lets a man slide off a body rather than stick
    to it. A back running into his guard's back stops going THROUGH him and keeps whatever part of
    his run goes around him.

    ⚠️ SWEPT, like the contact law. A man at speed covers half a yard a slice against a one-yard
    body, so a boundary test lets him step clean through.
    """
    aEnd, avx, avy = unopposedStep(a)
    bEnd, bvx, bvy = unopposedStep(b)
    touch = 2.0 * BODY_RADIUS
    d, near = closestApproach(a.pos, aEnd, b.pos, bEnd)
    if d > touch:
        return
    if BODIES_SLIP:
        # the two bodies measured along the line between them at their nearest, each by his hips
        cx = (b.x + (bEnd[0] - b.x) * near) - (a.x + (aEnd[0] - a.x) * near)
        cy = (b.y + (bEnd[1] - b.y) * near) - (a.y + (aEnd[1] - a.y) * near)
        cd = (cx * cx + cy * cy) ** 0.5
        if cd > 1e-9:
            touch = bodyExtent(a, cx / cd, cy / cd) + bodyExtent(b, cx / cd, cy / cd)
            if d > touch:
                return
    when = contactEntry(a.pos, aEnd, b.pos, bEnd, touch)
    hx = (b.x + (bEnd[0] - b.x) * when) - (a.x + (aEnd[0] - a.x) * when)
    hy = (b.y + (bEnd[1] - b.y) * when) - (a.y + (aEnd[1] - a.y) * when)
    hd = (hx * hx + hy * hy) ** 0.5
    if hd < 1e-9:
        hx, hy = b.x - a.x, b.y - a.y
        hd = (hx * hx + hy * hy) ** 0.5
        if hd < 1e-9:
            return
    nx, ny = hx / hd, hy / hd
    ma, mb = a.mass, b.mass
    # ⚠️ A MAN WHO MUST GIVE WAY TAKES THE WHOLE COLLISION: the other is, to him, immovable.
    if yields is a:
        mb = ma * 1e6
    elif yields is b:
        ma = mb * 1e6
    pan = avx * nx + avy * ny
    pbn = bvx * nx + bvy * ny
    if BODIES_SLIP and pbn < pan:
        # each man stops going INTO the other and keeps everything else; nobody is carried. A man
        # with the right of way (`yields`) is not stopped at all -- the other gives way to him.
        van = a.vxs * nx + a.vys * ny
        vbn = b.vxs * nx + b.vys * ny
        if van > 0.0 and yields is not b:
            a.vxs -= van * nx
            a.vys -= van * ny
        if vbn < 0.0 and yields is not a:
            b.vxs -= vbn * nx
            b.vys -= vbn * ny
    elif pbn < pan:                              # closing on each other
        common = (ma * pan + mb * pbn) / (ma + mb)
        van = a.vxs * nx + a.vys * ny
        vbn = b.vxs * nx + b.vys * ny
        a.vxs += (common - van) * nx
        a.vys += (common - van) * ny
        b.vxs += (common - vbn) * nx
        b.vys += (common - vbn) * ny
    held = 1.0 - min(1.0, max(0.0, when))
    if held <= 1e-9:
        return
    # only the part of each man's drive that goes INTO the other; walking away is his own business
    fa = a.forceX * nx + a.forceY * ny
    if fa > 0.0 and yields is not b:
        a.applyForce(-fa * nx * held, -fa * ny * held)
    fb = b.forceX * nx + b.forceY * ny
    if fb < 0.0 and yields is not a:
        b.applyForce(-fb * nx * held, -fb * ny * held)


def _footing(m, nx: float, ny: float) -> float:
    """What share of his standing drive a man can put into a push along (nx, ny), given how he is
    already moving along it: fading toward nothing at top speed going forward, and his grip
    against his drive when he is being carried backward."""
    v = m.vxs * nx + m.vys * ny
    if v >= 0.0:
        return max(0.0, 1.0 - v / max(0.1, m.topSpeed))
    # braking is stronger than driving -- by the ratio the engine's own braking already uses
    # (`MOMENTUM_DECEL_MULT`) -- and no stronger than a planted foot can hold (`gripOf`). A ratio
    # rather than the grip alone: grip is a CEILING on what his feet can take, and treating it as
    # the force let a badly beaten blocker, once he started going backwards, brace at twice his own
    # drive and become a wall (`testABlockIsAForceBalanceRatherThanAPinOrATax` caught it).
    drive = accelerationOf(m.agility, m.power)
    return max(1.0, min(MOMENTUM_DECEL_MULT, gripOf(m.agility) / max(1e-6, drive)))


def resolveContact(a, b, shareA=1.0, shareB=1.0) -> None:
    """Stop these two bodies driving through each other, along the line between them. `shareA`/`shareB`: the share of
    each man's legs this contact gets, when he is pressing into more than one man at once (`_resolveSeams`)."""
    if SWEPT_CONTACT:
        aEnd, avx, avy = unopposedStep(a)
        bEnd, bvx, bvy = unopposedStep(b)
        d, near = closestApproach(a.pos, aEnd, b.pos, bEnd)
        # ⚠️ THE NORMAL IS TAKEN WHERE THEY MEET, NOT WHERE THEY STARTED. Two men closing at an
        # angle are square to a different line by the time they arrive, and using the start-of-
        # slice line to size a press is the same boundary assumption one level down.
        # ⚠️ THE RADIUS IS SIZED AT CLOSEST APPROACH AND THE MOMENT IS SOLVED AGAINST IT. Reach
        # depends on the normal and the normal depends on where they are, so this is circular at
        # the third decimal; it is broken by sizing once, at the instant the pair is nearest,
        # which is the geometry the reach test is about to be judged on anyway.
        ax = a.x + (aEnd[0] - a.x) * near
        ay = a.y + (aEnd[1] - a.y) * near
        bx = b.x + (bEnd[0] - b.x) * near
        by = b.y + (bEnd[1] - b.y) * near
        dx, dy = bx - ax, by - ay
    else:
        dx, dy = b.x - a.x, b.y - a.y
        d = (dx * dx + dy * dy) ** 0.5
        when = 0.0
        avx, avy, bvx, bvy = a.vxs, a.vys, b.vxs, b.vys
    if d < 1e-9:
        return
    nx, ny = dx / d, dy / d
    intoB = pressingInto(a, nx, ny)              # a driving at b
    intoA = pressingInto(b, -nx, -ny)            # ...and b at a
    reach = reachBetween(a, b, nx, ny, intoB, intoA)
    if d > reach:
        return                                   # out of reach; there is nothing to resolve
    ma, mb = a.mass, b.mass
    # ⚠️ AN ARRIVAL, NOT A STATE. A perfectly inelastic collision happens ONCE, when two men who
    # were apart meet; from then on they are a constraint, and the brace below is what expresses
    # it. Firing the exchange every slice instead is a RATCHET -- the rusher's legs make him
    # look like he is closing on every single sample, so the pair takes a fresh common velocity
    # toward the passer each time and the pocket folds for free. Measured with the swept test
    # and no gate: sacks 1.04% -> 19.88% and pressure to 57.24% against a 35% target, with the
    # collapse arriving faster the coarser the timestep.
    #
    # ⚠️ AND IT IS WHAT MAKES THE EXCHANGE SAMPLING-INVARIANT. A pair arrives once however finely
    # the slice is cut, so the impulse is paid once; the sustained push is a FORCE and is already
    # charged per second. That is this file's own rates-per-round / geometry-per-slice split,
    # applied to the one quantity that is neither.
    if SWEPT_CONTACT:
        when = contactEntry(a.pos, aEnd, b.pos, bEnd, reach)
        # the normal belongs at the moment they MEET, which is where the press is delivered
        hx = (a.x + (aEnd[0] - a.x) * when) - (b.x + (bEnd[0] - b.x) * when)
        hy = (a.y + (aEnd[1] - a.y) * when) - (b.y + (bEnd[1] - b.y) * when)
        hd = (hx * hx + hy * hy) ** 0.5
        if hd > 1e-9:
            nx, ny = -hx / hd, -hy / hd
    # ⚠️ THE OFF ARM MUST REPRODUCE THE OLD MODEL EXACTLY. `when` is 0.0 on the unswept path,
    # so a bare `when > 0.0` silently DELETED the impulse whenever the flag was off -- the
    # control arm then measured a run of ypc 6.08 against the real branch's 5.09 and would have
    # been read as the change's own effect, backwards.
    arriving = (when > 0.0) if SWEPT_CONTACT else True
    # ⚠️ A CONTACT KILLS THE CLOSING SPEED AS WELL AS THE CLOSING ACCELERATION, and without
    # this half the two men drift apart and the "contact" starts acting at a distance. The
    # constraint below removes only the relative normal ACCELERATION, so whatever relative
    # normal VELOCITY they already had survives it -- measured, engaged pairs opened from 0.77
    # to 1.13 yards apart and only 6% were still touching. Bodies that grab each other do not
    # bounce, so the two take a common normal velocity, weighted by mass. That is conservation
    # of momentum with no restitution term, and restitution is the constant this does not need.
    #
    # ⚠️ AN IMPULSE IS NOT A FORCE AND MUST NOT GO THROUGH THE ACCUMULATOR. `J = m * dv` acts
    # instantaneously; a force acts over `dt`. Routing it through the force sum would divide it
    # by a `dt` that is not the same for both men (a turn debt shortens one man's slice) and
    # would then be clamped by his top speed, which is the stage-4 landmine. It is the same law
    # at a different time scale, and it is the only other writer of a velocity.
    # ⚠️ THE CLOSING SPEED IS THE ONE HE ARRIVES AT, NOT THE ONE HE SET OFF WITH. Under the
    # swept test `avx/avy` already carry the forces this slice has banked, so a rusher
    # accelerating out of his stance is closing even though his start-of-slice velocity was
    # zero -- and it was that zero, read at the boundary, that made a bull rush unreachable.
    # ⚠️ THE CORRECTION IS STILL APPLIED TO HIS CURRENT `vxs`, because the brace below removes
    # the normal part of his force before `stride` integrates it: nothing re-adds normal drive
    # after this, so setting the normal component here is what he finishes the slice with.
    pan = avx * nx + avy * ny
    pbn = bvx * nx + bvy * ny
    van = a.vxs * nx + a.vys * ny
    vbn = b.vxs * nx + b.vys * ny
    if arriving and pbn < pan:                   # meeting, and closing on each other
        common = (ma * pan + mb * pbn) / (ma + mb)
        a.vxs += (common - van) * nx
        a.vys += (common - van) * ny
        b.vxs += (common - vbn) * nx
        b.vys += (common - vbn) * ny
    # ⚠️ ALONG THE NORMAL, HIS LEGS GO INTO THE MAN, NOT INTO RUNNING. Take the normal part of
    # each man's own drive back off the sum and replace it with what he can BRACE with.
    #
    # ⚠️ THIS IS THE CORRECTION THAT MADE THE BLOCK WORK, and the fault it fixes is subtle: the
    # steering model computes the force needed to REACH A DESIRED VELOCITY, and an anchoring
    # blocker's desired velocity is nearly zero -- he is standing on the spot he wants. So his
    # accumulated drive was almost nothing while the rusher, aiming at a passer five yards away,
    # brought his whole burst. Measured, the rusher then closed **1.23 yards a round** through a
    # man who was supposedly blocking him. A braced man is at FULL exertion and moving nowhere;
    # that is what bracing IS, and no steering model can express it.
    # ⚠️ A CONTACT ONLY ACTS FOR THE PART OF THE SLICE THAT IS LEFT AFTER IT HAPPENS. The brace
    # and the pair drive are FORCES, so a pair that meets nine tenths of the way through a slice
    # must be braced for a tenth of it -- charging the whole slice is the boundary assumption
    # again, this time at the other end, and it is what makes a graze cost as much as a meeting.
    # The impulse above is deliberately NOT scaled: it is instantaneous, and it is paid once.
    # ⚠️ AND IT IS WHAT LETS THE ANSWER CONVERGE. Without it a coarser slice both finds more
    # contacts AND over-applies every one of them, so the two errors compound in the same
    # direction rather than cancelling.
    held = (1.0 - min(1.0, max(0.0, when))) if SWEPT_CONTACT else 1.0
    if held <= 1e-9:
        return
    fa = a.forceX * nx + a.forceY * ny
    fb = b.forceX * nx + b.forceY * ny
    # ⚠️ A CONTACT CAN PUSH, IT CANNOT PULL (2026-09-30), the rule the body collisions already follow. Taking
    # off BOTH directions of a man's drive along the line meant a blocker giving ground on his own legs
    # could not: a tackle riding an end back had his backward drive deleted, the end had to shove his
    # whole weight, and the pair stalled -- measured, the end covered 1.6 yd/s after contact against the
    # NFL's 3.4 and never turned the corner. Only the part of a man's drive that goes INTO the other is
    # replaced by his brace; walking away is his own business.
    if not CONTACT_ONE_WAY or fa > 0.0:
        a.applyForce(-fa * nx * held, -fa * ny * held)
    if not CONTACT_ONE_WAY or fb < 0.0:
        b.applyForce(-fb * nx * held, -fb * ny * held)
    # ⚠️ AND IT IS SYMMETRIC, WHICH IS WHAT KEEPS IT ONE LAW. Both men press into each other at
    # what their legs can put into the ground -- `F = m * a` off the burst they already own. No
    # branch on who is "the blocker": a body in contact pushes, and the stronger push decides
    # which way the pair goes. An even contest gives `an = 0` and both stop dead along the
    # normal, which is a held block that nobody had to win.
    # ⚠️ AND `blocking` IS HOW MUCH OF THAT DRIVE HE LANDS. Hands inside and hips under put a
    # man's legs into the other man; hands outside put them into the air. Without this term the
    # contest is mass and burst alone and `blocking` -- 26% of the legacy line contest, and an
    # attribute both run harnesses go out of their way to feed -- decides nothing that happens
    # at the point of contact. That is the silent-inert failure this file has already paid for
    # with `passRush`, `coverage`, `elusiveness`, `vision` and `poise`.
    #
    # ⚠️ SYMMETRIC, AND `blockRating` IS THE ONE DEFINITION. A defender's own hands are the same
    # question asked from the other side; his positional scale is 1.0 and his attribute defaults
    # to 80, so today he sits at neutral and the plumbing gap is his, not this law's.
    pa = ma * accelerationOf(a.agility, a.power) * blockRating(a) / NEUTRAL_RATING * intoB * shareA
    pb = mb * accelerationOf(b.agility, b.power) * blockRating(b) / NEUTRAL_RATING * intoA * shareB
    if CONTACT_FOOTING:
        # ⚠️ FOOTING: HOW HARD A MAN CAN PUSH DEPENDS ON WHICH WAY HE IS ALREADY MOVING (2026-09-29).
        # The press was his standing drive whatever the pair was doing, so a rusher who had caught a
        # retreating centre and was carrying the pair back at 4 yd/s pushed exactly as hard as from a
        # standstill, the centre bracing against it pushed no harder than from rest, the two cancelled
        # and the pair slid on toward the passer for as long as the play lasted -- the pocket caved
        # from the middle. Two facts this file already uses elsewhere: a man driving forward fades as
        # he nears his top speed (the launch model, `a0 * (1 - v / top)`), and a man being carried
        # the wrong way brakes on a planted foot, which holds what his grip can (`gripOf`) -- more
        # than his drive, because braking is stronger than launching.
        pa *= _footing(a, nx, ny)
        pb *= _footing(b, -nx, -ny)
    an = (pa - pb) / (ma + mb)
    # ⚠️ THE PAIR'S ACCELERATION IS NOT ZERO AND MUST NOT BE. These are LEG forces against the
    # ground, so they are external to the pair -- unlike the contact itself, which is internal
    # and cancels. Two men leaning on each other really can travel.
    a.applyForce(ma * an * nx * held, ma * an * ny * held)
    b.applyForce(mb * an * nx * held, mb * an * ny * held)
    # ⚠️ AND ACROSS THE CONTACT, HANDS STILL HOLD -- WEAKLY. §14.2 asked for resistance "strong
    # along the blocker's axis, weak laterally"; a bare normal constraint is strong along it and
    # **ZERO** laterally, which is not the same thing and is not football. Measured, it doubled
    # a blocked defender's sideways travel against the model it replaced (0.79 -> 1.69 yards a
    # round, a full stride) and took the run's stuff rate to 37% against a real 18%: going
    # around a block was not merely possible, it was FREE.
    #
    # ⚠️ THIS IS COULOMB FRICTION, WHICH IS THE STANDARD CONTACT MODEL AND NOT A SYNTHESISED
    # BEHAVIOUR: tangential force is carried up to `mu` times the normal force, and above that
    # the two men SLIP across each other. Stick and slip are the two halves of getting around a
    # block, and which one happens falls out of the numbers rather than being chosen.
    #
    # ⚠️ `mu` IS THE ONE GENUINELY NEW DIMENSIONLESS NUMBER IN STAGE 4, and it is a property of
    # a grip rather than a rate of an outcome. `blocking` rides it for free: the normal force it
    # scales is `min(pa, pb)`, which already carries `blockRating`, so a lineman with his hands
    # inside holds a man across his face harder without a second term for it.
    tx, ty = -ny, nx
    # ⚠️ FRICTION RIDES THE NORMAL FORCE ACTUALLY TRANSMITTED, NOT `min(pa, pb)`, AND THAT WAS A
    # REAL BUG. Coulomb friction is `mu x N`, and N is what the contact carries -- `ma * an - pa`
    # by construction above. Using the smaller of the two PRESSES instead meant a man who was not
    # pressing BACK got almost no friction applied to him, which is exactly the man sliding across
    # his blocker's face: a defender flowing laterally toward the ball aims at the BALL, so his
    # press into the blocker is small, so `min(pa, pb)` was small, so the hands he was supposedly
    # fighting held nothing. A blocker's grip does not depend on his man pushing back.
    grip = CONTACT_FRICTION * abs(ma * an - pa)
    ta = a.forceX * tx + a.forceY * ty
    tb = b.forceX * tx + b.forceY * ty
    at = (ta + tb) / (ma + mb)                   # what they would do if the hands held
    need = ma * at - ta
    if abs(need) > grip:
        need = grip if need > 0.0 else -grip     # the hands slip, and he works across his face
    # ⚠️ EQUAL AND OPPOSITE, unlike the brace above. Friction is INTERNAL to the pair -- it is
    # one man's hands on another, not either man's feet on the ground -- so it can redirect the
    # pair but never accelerate it. Getting that backwards would let two men in contact
    # manufacture speed sideways out of nothing.
    a.applyForce(need * tx * held, need * ty * held)
    b.applyForce(-need * tx * held, -need * ty * held)


def resolveGroupContact(man, blockers, primary=None, braceShare=None) -> None:
    """A double team: the blockers on one man press against him as ONE body of their combined mass.

    The contact law above, with one side made of several men. Along the line from the blockers' centre of
    mass to the man, each blocker braces through his own hands and footing, into him along his own line
    (so a man pushing across rather than into him adds little), and the man braces ONCE -- against two
    separate contacts his legs were counted twice. Across it the hands hold as one grip, shared by mass.
    No arrival impulse here: a helper joining is a collision, paid once when he takes hold (`_collide`).

    `braceShare` ({slot: share}) splits one blocker's legs across several groups he is bracing in at once -- a field
    goal protector with a rusher in the seam either side of him (`_resolveSeams`).
    """
    live = []
    for b in blockers:
        dx, dy = man.x - b.x, man.y - b.y
        dist = (dx * dx + dy * dy) ** 0.5
        if dist < 1e-9:
            continue
        nx, ny = dx / dist, dy / dist
        if dist <= reachBetween(b, man, nx, ny, pressingInto(b, nx, ny), pressingInto(man, -nx, -ny)):
            live.append((b, nx, ny))
    if len(live) < 2:
        for b, _nx, _ny in live:
            resolveContact(b, man)
        return
    mg = sum(b.mass for b, _x, _y in live)
    gx = sum(b.mass * b.x for b, _x, _y in live) / mg
    gy = sum(b.mass * b.y for b, _x, _y in live) / mg
    if primary is not None and any(b is primary for b, _x, _y in live):
        # ⚠️ IN PASS PROTECTION THE LINE OF THE BLOCK IS THE FIRST BLOCKER'S. The helper joins HIS block
        # from the side -- his weight and his hands, not a new direction. Pushing along the line from
        # the pair's centre instead tilted it sideways, so the double shoved the nose toward the open
        # side and he came round the centre's other shoulder (traced, play 14: both blockers ended on
        # one side of him). A run double does want to drive a man one way, so it keeps the centre.
        gx, gy = primary.x, primary.y
    dx, dy = man.x - gx, man.y - gy
    dist = (dx * dx + dy * dy) ** 0.5
    if dist < 1e-9:
        return
    nx, ny = dx / dist, dy / dist
    md = man.mass
    # ⚠️ MEN WHO HAVE HOLD OF EACH OTHER MOVE TOGETHER ALONG THE BLOCK. The pairwise collisions that form
    # a double are sequential -- the first blocker shares the rusher's momentum, then the helper does --
    # so they leave the group at DIFFERENT speeds along the line, and equal accelerations keep that gap:
    # traced (play 14), the centre kept the -2.5 yd/s his own hit gave him while the rusher slowed to
    # -1.7, and backed straight out of reach, so the double quietly became the helper alone. Momentum is
    # shared, not created: every member takes the group's momentum-weighted speed along the line. Safe
    # here where it would ratchet in `resolveContact`, because the legs along it are already replaced by
    # the brace below.
    vcom = (sum(b.mass * (b.vxs * nx + b.vys * ny) for b, _x, _y in live)
            + md * (man.vxs * nx + man.vys * ny)) / (mg + md)
    for body in [b for b, _x, _y in live] + [man]:
        vn = body.vxs * nx + body.vys * ny
        body.vxs += (vcom - vn) * nx
        body.vys += (vcom - vn) * ny
    # along the normal his legs go into the men, not into running (as in `resolveContact`)
    fd = man.forceX * nx + man.forceY * ny       # n runs from the blockers to the man
    if not CONTACT_ONE_WAY or fd < 0.0:
        man.applyForce(-fd * nx, -fd * ny)
    for b, _bx, _by in live:
        fb = b.forceX * nx + b.forceY * ny
        if not CONTACT_ONE_WAY or fb > 0.0:
            b.applyForce(-fb * nx, -fb * ny)
    pg = 0.0
    for b, bx, by in live:
        press = (b.mass * accelerationOf(b.agility, b.power) * blockRating(b) / NEUTRAL_RATING
                 * pressingInto(b, bx, by) * max(0.0, bx * nx + by * ny))
        if CONTACT_FOOTING:
            press *= _footing(b, bx, by)
        if braceShare:
            press *= braceShare.get(b.slot, 1.0)
        pg += press
    pd = md * accelerationOf(man.agility, man.power) * blockRating(man) / NEUTRAL_RATING * pressingInto(man, -nx, -ny)
    if CONTACT_FOOTING:
        pd *= _footing(man, -nx, -ny)
    an = (pg - pd) / (mg + md)
    for b, _bx, _by in live:
        b.applyForce(b.mass * an * nx, b.mass * an * ny)
    man.applyForce(md * an * nx, md * an * ny)
    # across it, one grip: Coulomb friction on the normal force the pair actually carries
    tx, ty = -ny, nx
    grip = CONTACT_FRICTION * abs(mg * an - pg)
    tg = sum(b.forceX * tx + b.forceY * ty for b, _x, _y in live)
    tm = man.forceX * tx + man.forceY * ty
    at = (tg + tm) / (mg + md)
    need = mg * at - tg
    if abs(need) > grip:
        need = grip if need > 0.0 else -grip
    for b, _bx, _by in live:
        share = b.mass / mg
        b.applyForce(need * share * tx, need * share * ty)
    man.applyForce(-need * tx, -need * ty)


def dragOn(field, a, heading) -> float:
    """Share of his stride he keeps, given the bodies in front of him. 1.0 is clear."""
    if not DRAG_ENABLED:
        return 1.0
    ux, uy = heading
    n = (ux * ux + uy * uy) ** 0.5
    if n < 1e-9:
        return 1.0
    ux, uy = ux / n, uy / n
    # ⚠️ A BODY IMPEDES YOU UNTIL YOU ARE PAST IT, AND THIS IS A CORRECTNESS FLOOR RATHER THAN
    # A TUNING CHOICE. `DRAG_REACH` was fitted to 1.725 while `BODY_RADIUS` is 1.1 -- so two
    # players are in CONTACT at 2.2 yards and drag had stopped mattering half a yard before
    # they touched. Measured, a defender who had just beaten his block kept 96.9% of his stride
    # and 79.8% of free-defender samples had no drag on them at all. The fitter is allowed to
    # decide how MUCH a body costs; it is not allowed to decide that a body you are standing
    # inside of is not there.
    reach = max(DRAG_REACH, 2.0 * BODY_RADIUS)
    keep = 1.0
    for other in field.actors.values():
        if other is a:
            continue
        # ⚠️ THE MAN WITH HANDS ON YOU IS NOT TRAFFIC, HE IS A CONTACT. `BLOCK_ENGAGED_DRAG` and
        # `BLOCK_ENGAGED_FLOOR` used to be applied here, and what they did was take TIME off his
        # clock -- measured over 4,804 blocked rounds, a blocked rusher's speed ROSE 0.431 yd/s
        # a round, because nothing in the model opposed his motion. `resolveContact` opposes it,
        # so charging him drag for the same body as well would be the double count `_pocketDrift`
        # already is under this model.
        if BLOCK_AS_IMPEDIMENT and a.engagedWith == other.slot:
            continue
        # ⚠️ A MAN HANGING ON YOU IS NOT TRAFFIC IN FRONT OF YOU. `holdCarrier` already charges
        # his mass and his grip; counting him here as a body in the carrier's path as well braked
        # him twice, and a back being dragged lost stride every step (4.9 -> 4.0 -> 3.7 -> 3.4)
        # when his legs should have been driving.
        if getattr(other, 'wrapping', None) == a.slot:
            continue
        dx, dy = other.x - a.x, other.y - a.y
        along = dx * ux + dy * uy
        if along <= 0.0 or along > reach:
            continue                               # behind him, or too far to matter yet
        off = abs(-dx * uy + dy * ux)
        if off > DRAG_WIDTH:
            continue                               # not on his line
        near = (1.0 - along / reach) * (1.0 - off / DRAG_WIDTH)
        cost = DRAG_MAX * near
        # ⚠️ MASS IS POWER. A back squeezes past a corner far more easily than past a tackle,
        # and without this a hole is worth the same whoever is standing in it.
        cost *= 0.6 + 0.4 * (float(other.power) / 80.0)
        if _impeding(a, other, field):
            cost *= DRAG_ACTIVE
        keep *= max(0.0, 1.0 - min(0.985, cost))
    # ⚠️ `DRAG_FLOOR` IS ABOUT TRAFFIC, and traffic is all that is left here -- the engaged man
    # is skipped above and settled as a force. "Never fully pinned" is right for running through
    # a crowd; it was wrong for a man with his hands on you, which is why this used to carry a
    # second, much lower floor for that case.
    return max(DRAG_FLOOR, keep)


def openness(field, receiver: str, defender: str, cushion: float = None) -> Optional[float]:
    """Yards of space beyond the cushion a defender is entitled to. Zero means covered."""
    r = field.get(receiver)
    d = field.get(defender)
    if r is None or d is None:
        return None
    gap = ((d.x - r.x) ** 2 + (d.y - r.y) ** 2) ** 0.5
    return max(0.0, gap - (MAN_CUSHION_YARDS if cushion is None else cushion))


# ⚠️ WHEN A RUSHER GIVES UP ON THE SACK AND PLAYS THE THROW. He is engaged and the block is
# holding, so the rush is not going to arrive -- the value left in the down is an arm in the
# throwing lane. Gated on `engagedTicks` (the stalemate is already measured), decided by
# `instinct` (reading that the ball is coming), and it COSTS him the rush.
RUSH_HANDS_MIN_SECONDS = 1.5     # how long a block must hold before he calls the rush lost
RUSH_HANDS_PER_SECOND = 0.24     # ...and how much each further second pushes him to give up
RUSH_HANDS_BASE = 0.10
RUSH_HANDS_INSTINCT = 0.34       # how much reading the throw moves it

BALL_BREAK_REACH = 1.15          # how far past his own legs a defender will break
BALL_BREAK_SIGHT = 0.20          # sight needed to find a ball he is not already covering
COVER_BREAK_SIGHT = 0.55         # a turned corner needs this much sight to find the ball
COVER_FLIP_MARGIN = 0.70         # how close to outrunning his backpedal before he turns
MAN_LEVERAGE_YARDS = 1.0         # how far to one side he shades when he has leverage
MAN_DECLARED_SPEED = 1.5         # yd/s below which a receiver has not told him anything yet
PRESS_OPENS_ON_RELEASE = True    # a press corner opens on a vertical release (`CoverMan.facing`)
PRESS_KEY_SHARE = 0.5            # a press corner's first read, as a share of his reaction (simple vs choice)
MAN_LEADS_WHEN_TURNED = True     # a turned man-coverage defender aims where his man will be (`CoverMan.target`)


@dataclass
class CoverMan(Objective):
    """Cover a man: mirror his route, play the ball when it comes, tackle him if he catches it.

    ⚠️ MAN COVERAGE WAS NOT AN OBJECTIVE AT ALL. It was `a.assignment = 'wr1'` with
    `a.objective = None`, resolved by a fallback branch in `_defaultTarget` -- no class, no
    state, nothing remembered between ticks, because its "where" was trivially derivable so
    nobody ever wrote it one. Every other role on the field is an actor with intent; the corner
    was a lookup.

    ⚠️ AND THE OLD AIMING POINT COULD NOT BE BEATEN BY A ROUTE. It was `receiver +
    MAN_CUSHION_YARDS` measured TOWARD THE END ZONE, so it slid along with him and never
    changed direction. Reaction time therefore bought nothing: a stale copy of a target that
    barely moves is nearly the same target, and measured on a comeback, separation came out at
    **4.17 yards at instinct 100, 80 and 60 alike**.

    ⚠️ THE FIX IS THAT THE CUSHION RIDES HIS LINE OF TRAVEL, NOT THE FIELD. He plays a point
    `cushion` yards along WHERE HIS MAN IS GOING, offset by his leverage. A receiver running
    away puts that point downfield, exactly as before. A receiver who breaks back FLIPS it --
    so the defender has to physically reverse, `moveToward` charges him the turn, and a stale
    read means he is still running the old way when the break happens. That is what being late
    costs, and it is why the separation on a break is now a consequence rather than a constant.

    ⚠️ `heading` IS HIS MEMORY AND IT IS THE POINT OF HAVING STATE. A receiver who has stopped
    tells him nothing, so he keeps playing the last direction he read rather than snapping to a
    default -- which is also what stops a stationary receiver being anticipated as running at
    full speed, the bug the old lookup hid behind its late read.
    """
    mark: str = ''
    leverage: float = 0.0            # -1 shading inside, +1 outside, 0 square
    cushion: float = MAN_CUSHION_YARDS
    phase: str = 'cover'
    heading: Tuple[float, float] = (1.0, 0.0)
    turned: bool = False             # has he given up his eyes and turned to run
    hold: Optional[float] = None     # the cushion he is playing -- remembered, not re-read
    holdHeading: Optional[Tuple[float, float]] = None

    def intent(self, a, field) -> str:
        if self._playingBall(a, field) is not None:
            return 'break'
        if field.ballCarrier == self.mark:
            return 'tackle'
        return 'run' if self.turned else self.phase

    def _playingBall(self, a, field):
        """Where the ball will land, if he has seen it. None if he is still covering.

        ⚠️ ONE DEFINITION, BECAUSE `intent` AND `target` MUST NOT DISAGREE. The first build
        tested the ball in both places with different conditions -- `intent` said "break" while
        `target` was still covering -- so the feed narrated a play the movement was not making.
        That is exactly the drift `intent` exists to avoid, reintroduced in the method that
        introduced it.
        """
        b = field.ball
        if b is None:
            return None
        if b.to == self.mark:
            # ⚠️ THE WANT SITS ABOVE THE `turned` SPLIT, AND UNDER IT IT WAS NEARLY DEAD. By
            # the time a throw arrives the corner has almost always turned and run -- measured
            # on a comeback, a curl, a dig and a go, `turned` was True on every single rep --
            # so gating only the square case gated a branch that hardly ever runs. A man
            # sprinting downfield has the same choice anybody has: look for the ball, or play
            # through his hands and tackle him where he catches it.
            if self.desire(a, field) != 'ball':
                return None                   # he plays the body, not the ball
            if not self.turned:
                return b.at                   # square to the throw: he can go and get it
            return playTheBall(a, field)      # turned: only if he finds it at all
        onBall = playTheBall(a, field)        # somebody else's ball -- he has to GET there
        return onBall if onBall is not None else chaseBall(a, field)

    def facing(self, a, field, at):
        """Eyes on his man -- until his man is running away faster than he can backpedal.

        ⚠️ THE FLIP IS THE DECISION, AND IT IS THE ONE A DOUBLE MOVE PUNISHES. Backpedalling
        keeps him square to the route so a break costs him nothing but a step; turning and
        running lets him keep up vertically and means a break-back leaves him facing the wrong
        way entirely. He holds his hips as long as he can afford to.
        """
        r = field.actors.get(self.mark)
        if r is None:
            return None
        if self.turned:
            return None                       # he has committed; hips follow his feet
        mx, my = at(self.mark)
        dx, dy = mx - a.x, my - a.y
        n = (dx * dx + dy * dy) ** 0.5
        # ⚠️ HE OPENS HIS HIPS WHEN THE MAN IS ABOUT TO GET ON TOP OF HIM, NOT AT THE RELEASE.
        # He used to turn the moment his man's downfield speed beat a backpedal -- a few tenths
        # into any route -- so backpedal technique never existed. He turns once the ground the
        # receiver gains while he reacts and accelerates to match would eat the rest of his
        # cushion: derived from his reaction and his burst, with no yardage chosen for it.
        if not MAN_CUSHION_REMEMBERED:
            if getattr(r, 'vxs', 0.0) > a.topSpeed * FACING_BACKWARD * COVER_FLIP_MARGIN:
                self.turned = True
                return None
            return (dx / n, dy / n) if n > 1e-6 else None
        ux, uy = self.heading
        have = (a.x - mx) * ux + (a.y - my) * uy
        vR = getattr(r, 'vxs', 0.0) * ux + getattr(r, 'vys', 0.0) * uy
        # ⚠️ A PRESS CORNER HAS NO CUSHION TO BACKPEDAL FOR (2026-09-28). The rule below turns a man
        # once his receiver outruns his backpedal, which is right for an OFF corner protecting his
        # depth. Lined up inside his cushion, it made the press corner backpedal facing the
        # quarterback until the receiver was level and at five yards a second, and then chase from a
        # standstill: four yards lost on a straight go against an equal athlete. Hidden until bodies
        # stopped carrying each other -- the receiver used to run into him and push him downfield
        # for two seconds. A press corner opens and runs as soon as the release is vertical; he
        # mirrors an inside or outside release rather than open on a slant.
        rvx, rvy = getattr(r, 'vxs', 0.0), getattr(r, 'vys', 0.0)
        if (PRESS_OPENS_ON_RELEASE and have < self.cushion - 1e-6
                and rvx >= MAN_DECLARED_SPEED and rvx > abs(rvy)):
            self.turned = True
            self.hold = self.cushion
            return None
        closing = vR - a.topSpeed * FACING_BACKWARD
        if have > 0.0 and closing > 0.0:
            react = float(getattr(a, 'reaction', REACTION_SECONDS))
            gain = closing * react + 0.5 * closing * closing / accelerationOf(a.agility, a.power)
            if have - self.cushion <= gain:
                self.turned = True
                self.hold = max(self.cushion, have)     # he runs with what he has left
                return None
        return (dx / n, dy / n) if n > 1e-6 else None

    def desire(self, a, pic) -> str:
        """Go for the ball, or play the man who is about to catch it.

        ⚠️ THIS IS THE DEFENSIVE BACK'S WHOLE PERSONALITY IN ONE ANSWER. Flair is what makes
        him reach for the interception; discipline is the coaching that says get him on the
        ground and live to play the next snap. A corner with both is rare and plays the ball
        when he is genuinely in position; a corner with neither concedes catches all afternoon
        and is never beaten badly.

        ⚠️ IT IS DELIBERATELY NOT GATED ON WHETHER HE CAN ACTUALLY GET THERE. That test exists
        one branch down for a defender breaking on somebody ELSE'S ball, where it is a physical
        question; here it is a judgement, and a judgement that can only be made when it is
        already correct is not one.
        """
        b = pic.ball
        if b is None:
            return 'man'
        sight = max(0.0, min(1.0, (float(getattr(a, 'vision', 80.0)) - 60.0) / 40.0))
        spot = perceivedArrival(a, b, sight)
        r = pic.get(self.mark) if hasattr(pic, 'get') else pic.actors.get(self.mark)
        if r is None:
            return 'man'
        # ⚠️ HIS EDGE IS THE ONE HE BELIEVES HE HAS. Both distances are measured off the
        # Picture and the arrival point is his own read of it, so a corner can talk himself
        # into a ball he was never getting -- which is the whole reason this is a want and not
        # a comparison the engine makes for him.
        edge = _field.distance((r.x, r.y), spot) - _field.distance(a.pos, spot)
        want = (COVER_GAMBLE_BASE + COVER_GAMBLE_FLAIR * flairOf(a)
                - COVER_GAMBLE_DISCIPLINE * max(0.0, min(1.0,
                    (float(getattr(a, 'discipline', 80.0)) - 60.0) / 40.0))
                + COVER_GAMBLE_PER_YARD * edge)
        return 'ball' if want >= 0.5 else 'man'

    def target(self, a, field, at):
        r = field.actors.get(self.mark)
        if r is None:
            return None
        # ⚠️ HE BREAKS ON THE BALL, WHICH IS THE VERB HE HAS NEVER HAD. Until the field carried
        # a ball in flight there was nothing for a defender to react to: an interception was a
        # `_COVER_BY_RECEIVER` lookup crediting whoever happened to be ASSIGNED, not something
        # anybody did. He now runs at where it will come down.
        #
        # ⚠️ AND ONLY IF HE SEES IT. `vision` decides whether a corner who has TURNED AND RUN
        # finds the ball at all -- a man sprinting with his back to the quarterback is exactly
        # the one who does not, and making the break automatic would hand every defender a free
        # play on it. A corner still square to the throw always sees it.
        where = self._playingBall(a, field)
        if where is not None:
            self.phase = 'ball'
            return where
        if self.phase == 'ball':
            self.phase = 'cover'
        mx, my = at(self.mark)
        vx, vy = getattr(r, 'vxs', 0.0), getattr(r, 'vys', 0.0)
        n = (vx * vx + vy * vy) ** 0.5
        if n >= MAN_DECLARED_SPEED:
            self.heading = (vx / n, vy / n)
        ux, uy = self.heading
        px, py = -uy, ux                        # perpendicular, for leverage
        lev = self.leverage * MAN_LEVERAGE_YARDS
        # ⚠️ THE CUSHION IS A MINIMUM HE KEEPS, NOT A POSITION HE OCCUPIES, and treating it as
        # a position is what made an off corner drive FORWARD into his own receiver. Aligned
        # six yards off, his aiming point sat 1.5 yards along the man's line of travel -- which
        # is four and a half yards BEHIND where he already stood -- so he closed to press depth
        # on the first beat and then had nothing left when the man ran past him. Measured, he
        # finished a vertical release 2.2 yards BEHIND his man, which is the one thing coverage
        # may never do.
        #
        # ⚠️ SO HE ONLY EVER GIVES GROUND, NEVER TAKES IT. When he has more than his cushion he
        # mirrors laterally and holds his depth; when the man eats into it he retreats to
        # restore it. That is the whole difference between press and off, and it is why the
        # two techniques stopped being distinguishable when this was absolute.
        have = (a.x - mx) * ux + (a.y - my) * uy
        # ⚠️ THE CUSHION IS REMEMBERED, NOT RE-READ EVERY STEP (2026-09-25). `keep` used to be
        # `max(cushion, have)` with `have` his CURRENT gap -- so every step's aiming point was the
        # spot he already stood on, he gave no ground at all, and the receiver simply ran at him
        # until the 1.5-yard floor. Measured on real rosters against off coverage: every short
        # route went 4.7 -> 2.0 -> 1.4 -> 1.1 yards of separation by 2.0s, so a hitch or a quick
        # out broke with the corner already on top of it. He now keeps the cushion he ALIGNED
        # with; what stops that being perfect coverage is his legs -- a backpedal runs at
        # `FACING_BACKWARD` of his speed, so the receiver eats into it until he opens his hips
        # (`facing`), and from then on he runs with whatever he has left.
        if not MAN_CUSHION_REMEMBERED:
            self.hold = have
        elif self.hold is None:
            self.hold, self.holdHeading = max(self.cushion, have), (ux, uy)
        elif self.holdHeading is not None and (ux * self.holdHeading[0]
                                               + uy * self.holdHeading[1]) < MAN_BREAK_COS:
            # he broke: the cushion was against the old line, and on the new one he drives
            self.hold, self.holdHeading = self.cushion, (ux, uy)
        keep = max(self.cushion, self.hold)
        # ⚠️ RUNNING WITH HIM, HE AIMS WHERE HIS MAN WILL BE WHEN HE NEXT LOOKS (2026-09-28). The
        # point sat a cushion ahead of where the receiver WAS, and he re-aims only once a reaction:
        # at eight yards a second that point is two and a half yards behind the receiver by the next
        # look, so the corner closed on it and braked, and a turned press corner accelerated at half
        # the rate of the man he was covering. A blocker already leads his man for the same reason
        # (`leadSeconds`). Square and mirroring he does not: leading there pulls him off every break.
        if MAN_LEADS_WHEN_TURNED and self.turned:
            lead = leadSeconds(a, field)
            mx, my = mx + vx * lead, my + vy * lead
        tx = mx + ux * keep + px * lev
        ty = my + uy * keep + py * lev
        # ⚠️ A `max(a.x, tx)` DEPTH FLOOR WAS TRIED HERE AND IS WRONG. The legacy lookup
        # carried one and `CoverMan` deliberately does not: at the snap an off corner is
        # already SIX YARDS DOWNFIELD of his receiver, so a floor at his own x pins him where
        # he stands and he never closes at all -- measured, off-coverage separation went 3.86
        # back to 4.93 with it in. Depth is kept by the cushion riding the man's line of
        # travel, not by refusing to move.
        return (tx, ty)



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
REACTION_SECONDS = 0.22          # the league-average read, kept as the neutral point

# ⚠️ BREAKING ON THE BALL WAS AUTOMATIC, WHICH MADE EVERY CORNER IN THE LEAGUE A GAMBLER. The
# moment a throw went to his man, `_playingBall` handed back the arrival point and he left the
# receiver for it -- so the one play a defensive back is famous for choosing was not a choice.
#
# ⚠️ AND THE COST IS ALREADY BUILT, WHICH IS WHY THIS IS WORTH GATING RATHER THAN INVENTING.
# The arrival point he runs to is `perceivedArrival`, scaled by his own sight; a man who
# misjudges it is standing somewhere the ball is not WHEN HIS RECEIVER CATCHES IT, and the
# catch hands straight to the carrier phase with him out of position. Playing the body concedes
# the completion and collects the tackle. Neither is right, which is the point.
COVER_GAMBLE_BASE = 0.34          # how often a neutral corner goes for the ball itself
COVER_GAMBLE_FLAIR = 0.46         # ...and how much creativity and xFactor add to it
COVER_GAMBLE_DISCIPLINE = 0.38    # ...against how much coaching talks him out of it
COVER_GAMBLE_PER_YARD = 0.20      # ...and per yard he believes he has on his man to the ball

# ⚠️ REACTION IS AN ATTRIBUTE AND IT USED TO BE A CONSTANT EVERY PLAYER SHARED. `instinct`
# decided where a defender AIMED and nothing about how fast he responded, so "he was late" --
# the most legible mistake a big play can be made of -- could not happen to one man and not
# another. A sharp defender reads a field 0.16s old and a poor one 0.32s.
REACTION_FAST = 0.20             # at instinct 100
REACTION_SLOW = 0.45             # at instinct 60
# ⚠️ A TIMING RECEIVER DOES NOT REACT TO THE THROW, HE TURNS INTO IT (owner, 2026-09-23: *"they
# should be anticipating that the ball will be there on those timing routes. there is a point where
# they cant react in time, but that should be attribute gated"*). He needs only enough of the ball's
# last flight to put his hands on it: the visual-motor floor of a trained catch, about a tenth of a
# second for the best hands in the league and three tenths for the worst. Gated on `hands` and
# `instinct` together -- one is catching, the other is expecting it.
PICKUP_FAST = 0.10               # at hands + instinct 100
PICKUP_SLOW = 0.30               # at 60


def pickupSeconds(a) -> float:
    """How much of a ball he must see after turning to get his hands to it, in seconds."""
    q = (float(getattr(a, 'hands', 80.0)) + float(getattr(a, 'instinct', 80.0))) / 2.0
    t = max(0.0, min(1.0, (q - 60.0) / 40.0))
    return PICKUP_SLOW + (PICKUP_FAST - PICKUP_SLOW) * t


def flairOf(a) -> float:
    """How willing this man is to try something, 0..1 -- creativity and xFactor together.

    ⚠️ ONE DEFINITION, BECAUSE THE LEGACY ENGINE PAID FOR HAVING TWO. `CLAUDE.md` records
    `flairOf` being pulled up to module level there precisely so the punter and the ball
    carrier stopped each carrying their own copy of it. This engine was one site away from the
    same split the moment a defender got a want of his own.
    """
    return max(0.0, min(1.0, ((float(getattr(a, 'creativity', 80.0))
                               + float(getattr(a, 'xFactor', 80.0))) / 2.0 - 60.0) / 40.0))


def recklessOf(a) -> float:
    """How far past sense he will push a play, 0..1 -- the want side of discipline."""
    return 1.0 - max(0.0, min(1.0, (float(getattr(a, 'discipline', 80.0)) - 60.0) / 40.0))


def sideRandom(field, *key):
    """A private stream for one decision, stable per play and per key, that never touches the play's
    own rng (see `FieldState._sideSeed`). None on a field with no rng: the caller's deterministic
    fallback applies, as everywhere else."""
    seed = getattr(field, '_sideSeed', None)
    if seed is None:
        return None
    import random as _r
    h = seed
    for k in key:
        for ch in str(k):
            h = (h * 1000003) ^ ord(ch)
    return _r.Random(h & 0xFFFFFFFFFFFF)


def reactionOf(instinct: float) -> float:
    """How stale this player's picture of the field is, in seconds."""
    t = max(0.0, min(1.0, (float(instinct) - 60.0) / 40.0))
    return REACTION_SLOW + (REACTION_FAST - REACTION_SLOW) * t


# ── the contest, where a carry actually ends ─────────────────────────────────
# ⚠️ THIS OWNS THE WHOLE CARRY. `initiative.resolveRun` runs one loop from the snap to the
# whistle and calls `contestCarrier` on every tick of it, so there is no longer a line phase
# with its own contact model and an open field with another one. The missing piece that
# blocked this was pursuit -- see `PursueBall`, which now takes an angle instead of chasing
# the man.
#
# ⚠️ THE CATCH IS STILL HANDED OFF. `field.resolveCarrier` remains, because a completion's
# yards after the catch still run through it, and porting that too would move a passing
# model that currently measures well onto a run model that does not. The run half first.

# ⚠️ THIS LIVED IN A SECOND, POORER WORLD. `field.resolveCarrier` finished every play after
# the carrier cleared the line, and in that world a defender is a `(pos, speed)` tuple, a
# blocker is `(pos, rating, speed)`, and the carrier is a coordinate pair plus two scalars.
# Every bug found in it came from that impoverishment: a defender's tackling ability was his
# FORTY TIME because the pursuit list had no tackling; every carrier in the league broke
# tackles at exactly 80 because `elusiveness` was read off a coordinate tuple. None of those
# are expressible here, because here an actor IS a player.
#
# ⚠️ AND THE HANDOFF WAS VISIBLE IN THE PLAY. The viewer showed a turn at the boundary that
# gained nothing -- the carrier passed across at the position he already occupied -- and that
# boundary was one of the two sample points the run's bimodal distribution was made of.
# ⚠️ REACH STANDS IN FOR THE TWO MEN WHO ARE NOT ON THE FIELD (owner, 2026-09-03: "loosen
# what is required for a tackle, make it almost like flag football"). Floosball fields nine
# defenders on a field sized for eleven -- one linebacker and one safety where football has
# three and two -- so a defender here has to account for more ground than a real one does.
# Widening what counts as a tackle is the same compensation as adding bodies, applied to
# space instead of personnel, and it costs nothing in the metagame: an added defender would
# be nameless scenery whose tackles credit nobody, and measured, two of them took the
# uncredited share of run tackles from 16.2% to 28.7%.
#
# ⚠️ IT IS THE TAILS CONTROL AND ONLY THE TAILS CONTROL. Measured across 1.2 to 4.2, it moves
# stuffs 12.3% -> 86.5% and twenty-plus runs 8.8% -> 0.1%, and at 2.4-2.8 both land on
# football's own numbers -- while the MEDIAN sat at 0.3 yards at every single setting. Reach
# decides how carries end, not how the middle of the distribution is shaped; that was the
# lead block, and the two are independent.
#
# ⚠️ NARROWING THE FIELD IS THE SAME IDEA AND DOES NOT WORK. Pulling the perimeter in to 55%
# of its width moved ypc 7.01 -> 5.89 and made the 4-6 band WORSE (4.2% -> 1.6%), because the
# corners were never in the run: they make 1-4% of tackles at full width and the carry is
# decided in the box, where narrowing changes no geometry at all.
# ⚠️ A TACKLED RUNNER FALLS FORWARD, and deleting the post-whistle drift deleted that too. The
# drift was a bug -- the play ran on for the rest of the tick -- but it was accidentally
# modelling forward progress, and removing it took the loss rate from 11.4% to 24%. Contact is
# not a wall: he is carried down, and the ball ends up ahead of where he was first touched.
# ⚠️ 0.5, CHOSEN ON A TRAIN SWEEP AND NOT BY THE FITTER. A five-knob fit picked 1.147 and
# overcorrected badly: losses collapsed to 7.6% against a real 11 and the nought-to-one band
# ballooned to 19.0% against 9, with holdout band error going 22.2 -> 23.6. Its composite score
# improved anyway, because the sweep term in that score paid for the run bands it broke -- which
# is the scoring-function trap this project has now hit twice. At 0.5 the loss rate lands at
# 11.9% against 11, which is the number this constant exists to fix.
FORWARD_PROGRESS_YARDS = 0.5     # yards a tackled runner is carried before he is down
# ⚠️ THE TACKLE AS CONTACT OVER TIME (owner, 2026-09-23). A man held below a walking pace cannot keep
# his feet: that is when he is down, so how long it takes comes from the contact, not a timer.
TACKLE_DOWN_SPEED = 1.5          # yards per second -- a walk
# ⚠️ TRIED AND OFF (2026-09-30). Dives near the line are mostly men who have just been passed, moving at ~30% of
# their top; the pursuit solver said half could catch the runner on their feet within two seconds, so this held
# them back. It cut dives within five yards of the line 378 -> 130 and misses 0.61 -> 0.46 a carry -- and made
# runs LONGER (2,000 carries: 6.09 -> 6.67 ypc, 20+ 4.7 -> 5.2%), because the men who kept running did not get
# there: 30 of 264 made a play, the rest fell a median 0.86 yards FURTHER behind in the next second. The solver
# charges nothing for turning his hips round or for bodies in the way, so it flatters a man who was just beaten.
# A lunge at the ankles of a back going past you is ordinary football; what is short is the chase after it.
MISSED_LUNGE_BY_STRETCH = True   # a missed lunge puts him down for as long as he laid out (`contestCarrier`)
DIVE_ONLY_WHEN_OUTRUN = False    # a defender lays out only when running will not catch the carrier (`contestCarrier`)
MOVE_LEAVES_A_SECOND_TRY = True  # a tackler beaten by a move regathers, then may try again in reach (`contestCarrier`)
DIVE_BY_REACH = True             # a dive's hold is the share of him that reaches (`tripOdds`)
DIVE_EXTRA_REACH = 1.0           # a laid-out dive adds roughly his body past his arms
GET_UP_SECONDS = 1.0             # off the ground and moving again
# ⚠️ THE ONE RATE THIS NEEDS: how often a grip fails per second when the carrier's fight equals the
# tackler's hold. At 1.0 an even grip lasts a second on average -- about as long as a side wrap takes
# to drag a man down, so an even matchup is a genuine contest rather than a formality.
GRIP_BREAK_RATE = 1.0
TACKLE_CONTACT_YARDS = 0.9       # how close two men are once one has hold of the other
# ⚠️ `TACKLE_AT_EVEN` AND `TACKLE_SWING` ARE DELETED (§14.1d). They were the two tuned numbers
# doing all of the work in a contest that contained neither man's mass nor either man's
# velocity. `tackleOdds` computes the odds from the collision instead.
TACKLE_QUALITY_FLOOR = 0.68      # a dive from behind with nothing left
TACKLE_QUALITY_CEILING = 1.45    # squared up, set, in his path
# ⚠️ `TACKLE_FLOOR`, `BLOCKED_TACKLE_RELIEF` AND `BLOCKED_AT_EVEN` ARE DELETED, and one number
# replaces all three. They were three fitted answers to one physical question -- how much of a
# tackler is left when a blocker has hold of him -- asked as a probability floor, a relief
# multiplier and a centring point. The answer is an ARM: he can get one on the runner and he has
# no body behind it. The puncher's chance needs no floor because the arm IS the puncher's chance.
ARM_ONLY_TACKLE = 0.25           # share of a full tackle a man reduced to one arm delivers
# ⚠️ `BREAK_YARDS_BOUGHT` AND `BREAK_SPEED_COST` ARE DELETED with them -- a flat 2.5-yard
# teleport for the beaten tackler and a flat 5% off the carrier, both now paid by the impulse
# the collision actually delivered.


# ⚠️ A RECEIVER IS NOT A GUARD, AND THE ATTRIBUTE SAYS HE IS. `blocking` exists on every
# production player and carries NO positional signal: measured over the real rosters, QB 80.9,
# RB 80.9, WR 80.1, TE 80.8, every one of them spanning 75-89. A quarterback blocks as well as
# a tight end, so a wide receiver pins a safety exactly as well as a guard does.
#
# ⚠️ IT IS THE EMPTY 15-25 BAND. A safety needs a shed edge of `RUN_SHED_ADVANTAGE` to come off
# a block and got **0.0** against a receiver, so he never came off: on carries that went fifteen
# yards or more he had been blocked on **38 of 40 (95%)**, and at the fifteen-yard mark he was
# the SLOWEST man on the field at 23% of his top speed. The last line of defense was being
# deleted by a receiver, which is why nothing existed between a fifteen-yard gain and a score.
#
# ⚠️ A SCALE, NOT A REPLACEMENT, so the attribute still does its job. A good-blocking receiver
# stays better than a poor one and the spread survives; what changes is that his POSITION now
# means something, which is the part the rating never carried. Fix this in player generation
# and the scale becomes 1.0 everywhere.
BLOCKING_POSITION_SCALE = {
    'ol': 1.00,      # the nameless line, and the reference every other rung is read against
    'te': 0.93,      # blocks for a living, but in space rather than in a phone booth
    'hb': 0.93,      # the blocking back: the tight end's body doing the tight end's blocking
    'rb': 0.85,      # asked to do it, not built for it
    'wr': 0.70,      # a real receiver blocking a real safety loses, and should
    'qb': 0.62,
}


def blockingScale(slot: str) -> float:
    # ⚠️ IT RIDES WITH THE HONEST MODEL, like the rest of its tuning. The frozen model's
    # constants were fitted with every receiver blocking at 80, so making the position matter
    # takes it from band error 7.4 to 16.9 -- correct physics against numbers chosen for the
    # other physics. It is not gated because it is doubtful; it is gated because it is untuned
    # there, and the frozen model is what ships.
    if not BLOCK_AS_IMPEDIMENT:
        return 1.0
    for key, val in BLOCKING_POSITION_SCALE.items():
        if slot.startswith(key):
            return val
    return 1.0


def blockHold(a) -> float:
    """How hard a blocker's hands hold a man trying to get past him: mass x burst x blocking."""
    return a.mass * accelerationOf(a.agility, a.power) * blockRating(a) / NEUTRAL_RATING


def escapeDrive(a) -> float:
    """What a defender drives with to get off a block: mass x burst x (power + agility) / 2.
    ⚠️ Both halves, deliberately: strength to rip the hands off, quickness to get round them."""
    return (a.mass * accelerationOf(a.agility, a.power)
            * (float(a.power) + float(a.agility)) / 2.0 / NEUTRAL_RATING)


def blockRating(a) -> float:
    """What this man is worth as a blocker.

    ⚠️ ONE DEFINITION. Four sites carried `(power + agility) / 2` inline -- the pocket give,
    the drive, the shed and the carrier contest -- which is the shape that let four copies of
    `fgMakeProbability` drift apart before it. They are all asking the same question.
    """
    return (float(getattr(a, 'blocking', 80.0) or 80.0)
            * blockingScale(getattr(a, 'slot', '') or ''))


def closestApproach(a0, a1, b0, b1):
    """Nearest two moving points get to each other DURING the tick, and when.

    ⚠️ A TICK IS 0.75s AND A CARRIER COVERS FOUR TO SIX YARDS IN IT, so testing the distance
    at the tick BOUNDARY asks whether two men happened to stop next to each other. That is
    almost never true, and it is a knife edge when it is.
    """
    px, py = a0[0] - b0[0], a0[1] - b0[1]
    vx = (a1[0] - a0[0]) - (b1[0] - b0[0])
    vy = (a1[1] - a0[1]) - (b1[1] - b0[1])
    vv = vx * vx + vy * vy
    t = 0.0 if vv <= 1e-12 else max(0.0, min(1.0, -(px * vx + py * vy) / vv))
    return (((px + vx * t) ** 2 + (py + vy * t) ** 2) ** 0.5, t)


# ⚠️ A HIT IS AN IMPULSE BEFORE IT IS A ROLL (§14.1d). Two bodies meeting exchange momentum
# whatever the grip then decides, and the old tackle had NEITHER man's mass nor velocity in it
# anywhere -- `elusive = 0.6*agility + 0.4*power` against `a.tackling`, scaled by two tuned
# constants. **A carrier at full stride and a carrier standing still were brought down at the
# same rate.**
#
# ⚠️ AND THE COLLISION IS NOT THE RIGID CONSTRAINT `resolveContact` USES. That one removes the
# closing ACCELERATION and parks two men together, which is what a sustained block is and is
# exactly wrong for a carrier: measured (§23), handing the ball carrier to the block law WALLS
# him -- every defender who touches him stops him dead, ypc 1.67 against a real 4.26. A hit
# removes the closing SPEED once, costs him the momentum it took, and lets him run on. Whether
# anybody is still holding him afterwards is the one thing physics here does not simulate, and
# is therefore the one thing left to a roll.
def collide(tackler, carrier) -> float:
    """Exchange momentum along the line between them.

    Returns `(impulse delivered, momentum still sliding across him)`.

    Perfectly inelastic along the normal, like every other contact in this file -- bodies that
    hit each other do not bounce, and restitution is the constant this does not need.
    """
    dx, dy = carrier.x - tackler.x, carrier.y - tackler.y
    d = (dx * dx + dy * dy) ** 0.5
    if d < 1e-9:
        return (0.0, 0.0)
    nx, ny = dx / d, dy / d
    vd = tackler.vxs * nx + tackler.vys * ny
    vc = carrier.vxs * nx + carrier.vys * ny
    # ⚠️ CLOSING, NOT MERELY NEAR. A defender running alongside at the carrier's own speed is
    # not hitting him; he is escorting him. There is no impulse to deliver and no tackle to
    # make, which is a physical statement rather than a range check -- measured, 24.5% of the
    # attempts the old model rolled on had the tackler NOT gaining on the man at all.
    closing = vd - vc
    if closing <= 0.0:
        return (0.0, 0.0)
    md, mc = tackler.mass, carrier.mass
    common = (md * vd + mc * vc) / (md + mc)
    tackler.vxs += (common - vd) * nx
    tackler.vys += (common - vd) * ny
    carrier.vxs += (common - vc) * nx
    carrier.vys += (common - vc) * ny
    tackler.currentSpeed = _m.hypot(tackler.vxs, tackler.vys)
    carrier.currentSpeed = _m.hypot(carrier.vxs, carrier.vys)
    reduced = md * mc / (md + mc)
    # ⚠️ AND THE WAY OUT IS SIDEWAYS, WHICH IS WHY THIS RETURNS TWO NUMBERS. The exchange zeroes
    # the relative NORMAL velocity by construction, so every bit of relative motion the two men
    # have left is TANGENTIAL -- the carrier sliding across the arms rather than driving through
    # them. That is the quantity a grip has to hold, and comparing the impulse against the
    # carrier's ABSOLUTE momentum instead (a reduced mass against a full one, a difference
    # against a total) measured the tackle far too weak: ypc **12.04**, p90 75 yards.
    tx, ty = -ny, nx
    slip = abs((carrier.vxs - tackler.vxs) * tx + (carrier.vys - tackler.vys) * ty)
    return (reduced * closing, reduced * slip)


def tackleLeverage(defender, carrier) -> float:
    """0..1: how squarely he meets the man -- 1 in his path, 0.5 alongside, 0 directly behind."""
    dx, dy = defender.x - carrier.x, defender.y - carrier.y
    vx, vy = carrier.vxs, carrier.vys
    n = (dx * dx + dy * dy) ** 0.5
    vn = (vx * vx + vy * vy) ** 0.5
    align = 0.0 if (n < 1e-6 or vn < 1e-6) else (dx * vx + dy * vy) / (n * vn)
    return 0.5 + 0.5 * max(-1.0, min(1.0, align))


def gripShare(tackler, carrier) -> float:
    """How much of him is on the carrier: 1 with body and arms free, `ARM_ONLY_TACKLE` when a
    blocker still has him and he can only get an arm out."""
    free = 1.0 - max(0.0, min(1.0, float(getattr(tackler, 'armsCommit', 0.0))
                              if getattr(tackler, 'armsOn', '') not in ('', carrier.slot) else 0.0))
    return free + ARM_ONLY_TACKLE * (1.0 - free)


def gripHold(tackler, carrier, leverage: float, hitShare: float = 0.0) -> float:
    """The braking force his wrap puts on the carrier, in the units `mass x burst` speaks.

    ⚠️ WHAT THE OLD SINGLE ROLL CALLED `hold`, KEPT AS A FORCE. Three things a solid tackle needs
    (owner, 2026-09-11): square to the runner, body free to drive, arms free to wrap. Square is
    `leverage`; body and arms are `armsCommit` -- a man still engaged with a blocker gets one arm on
    him, `ARM_ONLY_TACKLE` of a full one. The hit adds by how much of the carrier's motion it took.
    ⚠️ `tackleQuality`'s other half, "how much of the tick he had left", is gone with the tick.
    """
    committed = gripShare(tackler, carrier)
    quality = TACKLE_QUALITY_FLOOR + (TACKLE_QUALITY_CEILING - TACKLE_QUALITY_FLOOR) * leverage
    return (tackler.mass * accelerationOf(tackler.agility, tackler.power) * committed
            * (float(tackler.tackling) / NEUTRAL_RATING) * quality * (1.0 + hitShare))


def carrierFight(carrier) -> float:
    """What his legs drive against a grip: mass x burst x strength. ⚠️ Not agility -- quickness
    is for not taking the hit (`electMove`, the angle); power fights out of it."""
    return (carrier.mass * accelerationOf(carrier.agility, carrier.power)
            * (float(carrier.power) / NEUTRAL_RATING))


def carrierBalance(carrier) -> float:
    """What keeps him on his feet under a tackler: mass x burst x agility."""
    return (carrier.mass * accelerationOf(carrier.agility, carrier.power)
            * (float(carrier.agility) / NEUTRAL_RATING))


def tripOdds(tackler, carrier, leverage: float, reachShare: float = 1.0) -> float:
    """A dive at the legs: his whole body against the carrier's balance. The same ratio form as the
    grip -- bounded 0..1, even at parity, no constant saying where parity is.

    ⚠️ ONLY THE PART OF HIM THAT GETS THERE (owner, Film Room 1003: *"how the DE makes the tackle ...
    they seem too far behind the ball carrier"*). The dive was graded as his whole body at any reach,
    so a man laid out at full stretch from 2.2 yards behind a receiver running away at his own speed
    tripped him on a coin flip -- fingertips on a heel count the same as a shoulder through the
    knees. `reachShare` is how much of him arrives: all of it within arm's reach, nothing at the full
    `DIVE_EXTRA_REACH`, a straight line between."""
    hold = gripHold(tackler, carrier, leverage) * max(0.0, min(1.0, reachShare))
    balance = carrierBalance(carrier)
    return hold / max(1e-9, hold + balance)

def contestCarrier(field, rng, before, carrierSlot=None, attempted=None):
    """Every defender who can reach the ball this tick gets his shot at it.

    Returns `(tacklerSlot | None, moveName | None, when)`.

    ⚠️ ONE MODEL FROM THE SNAP TO THE WHISTLE. There is no phase boundary and no handoff:
    the same actors, objectives and engagements that decide whether a hole opens also decide
    who runs the carrier down twenty yards later.
    """
    who = carrierSlot or field.ballCarrier
    rb = field.get(who) if who else None
    if rb is None:
        return (None, None, 0.0)
    rbWas = before.get(who, rb.pos)
    # ⚠️ REACHING THE CARRIER IS AN EVENT, NOT A CONTINUOUS HAZARD, and that distinction only
    # matters once movement is sampled finely. A defender who is in range for three quarters of
    # a second makes ONE tackle attempt; asking him again every slice gives him three, and the
    # defense gets stronger purely because the clock was read more precisely -- measured,
    # losses climbed 16.5% to 40.7% across one to four slices while every other number improved.
    #
    # ⚠️ SCALING THE PROBABILITY INSTEAD IS WRONG AND WAS TRIED. The survival form
    # (1-q)^n == (1-p) is right for a man who stays in range the whole round and badly wrong for
    # one who passes through it once -- which is most of them -- so it weakened every transient
    # contact and house calls went 3.2% to 14.7%. He is skipped until he has actually left.
    attempted = attempted if attempted is not None else set()
    for slot, a in field.actors.items():
        if a.side != DEFENSE:
            continue
        if a.wrapping or a.downFor > 0.0 or a.shedding > 0.0:
            continue                          # already on him, on the ground, or regathering
        near, when = closestApproach(rbWas, rb.pos, before.get(slot, a.pos), a.pos)
        upright = reachBetween(a, rb)
        if near > upright + DIVE_EXTRA_REACH:
            attempted.discard(slot)          # he is off the ball; a fresh approach is a fresh shot
            continue
        if slot in attempted:
            continue                          # same encounter, already had his go
        if a.engagedWith is not None and near <= upright:
            # ⚠️ A BLOCKED MAN HAS TO GET A HAND FREE BEFORE HE CAN MAKE A PLAY (owner, 2026-09-23).
            # The hold kept his body where it was but never his hands, so a defender still engaged
            # arm-tackled any back passing within reach and the block was never consulted --
            # measured, engaged defenders were most of the tacklers and blocking skill moved no
            # yards (60/80/100 line: 4.80 / 4.01 / 4.46). It is the shed's contest, at the moment it
            # matters: every step the back is in reach he tries, at `GRIP_BREAK_RATE` x his drive
            # / his blocker's hold per second, so a longer pass-by gives him longer.
            blocker = field.get(a.engagedWith)
            if blocker is not None and not _handFree(field, rng, a, blocker):
                continue                      # tied up this step; he tries again while in reach
        if near > upright:
            # ⚠️ A DIVE IS THE LAST RESORT, NOT THE FIRST REACH. Dive range is his arms plus a yard,
            # so a man closing on the carrier enters it a step BEFORE he gets his hands on him --
            # and diving there meant every tackle in the league was a dive (617 dives, 0 wraps
            # over 300 carries). He lays out only when the gap is OPENING, i.e. he will not get
            # any closer; while it is closing he keeps running and wraps when he arrives. A man
            # engaged with a blocker cannot lay out at all: his body is somebody else's.
            sx, sy = rb.x - a.x, rb.y - a.y
            opening = sx * (rb.vxs - a.vxs) + sy * (rb.vys - a.vys) > 0.0
            if not opening or a.engagedWith is not None:
                continue
            if DIVE_ONLY_WHEN_OUTRUN:
                # ⚠️ OPENING NOW IS NOT OUT OF REACH (2026-09-30). "The gap is opening" read this instant's
                # velocities, and near the line the diver was moving at ~30% of his top -- just off a block or
                # turned round -- so the gap was opening only because he had not got going. Measured: 0.36 dives
                # a carry, three in four missing, and of those within five yards of the line half could have
                # caught the runner on their feet inside two seconds (76% of those behind the line). A miss
                # puts him on the ground and out of the chase. He lays out only when running will not get him
                # there before the runner reaches the end zone -- the engine's own pursuit solver, with his real
                # launch, over the time the play has left.
                rbSpeed = max(1.0, _m.hypot(rb.vxs, rb.vys))
                left = max(0.0, GOAL_LINE - rb.x) / rbSpeed
                if left > 0.0 and interceptWhen(a, rb, horizon=min(6.0, left)) is not None:
                    continue
        attempted.add(slot)
        held = PILE_JOIN_WRAPS and any(d is not a and d.wrapping == rb.slot for d in field.side(DEFENSE))
        # He tries something before contact -- a move that only rescues an already-lost rep is a
        # consolation prize. ⚠️ NOT WHILE SOMEBODY HAS HIM: a man being held cannot cut, spin or
        # hurdle, and the jukes that let a wrapped runner shake the next tackler were free escapes.
        move, burst = (None, 0.0) if held else electMove(rb, a, rng, lev=tackleLeverage(a, rb),
                                                          dive=(near > upright))
        if move is not None:
            rb.setSpeed(min(rb.topSpeed, rb.currentSpeed * burst))
            if move == 'juke':
                # he bit on it: the cut left him lunging at air, and he has to gather himself
                a.shedding = max(a.shedding, SHED_RECOVERY_SECONDS)
            elif MOVE_LEAVES_A_SECOND_TRY:
                # ⚠️ A BEATEN TACKLER IS OUT OF POSITION, NOT OUT OF THE PLAY (2026-09-30). A spin, hurdle or
                # stiff arm took his one attempt for the encounter and left him on the runner's hip for as long
                # as they stayed in reach -- traced (run 137), both safeties beaten by spins at 3.3 and 3.8s
                # stayed within 0.3 yards of the back and never grabbed again. He gathers himself as a juked
                # man does, and then, if he is still there, he gets another go.
                a.shedding = max(a.shedding, SHED_RECOVERY_SECONDS)
            if MOVE_LEAVES_A_SECOND_TRY:
                attempted.discard(slot)
            # the viewer's log reads this: a move was invisible on the tape, so a runner who beat
            # a tackler looked like a man the tackler simply let go (owner, 2026-09-27)
            field.moveLog = getattr(field, 'moveLog', []) + [(rb.slot, a.slot, move)]
            return (None, move, when)
        # Both men back to the moment of contact: the tackle happens where they met, not where the
        # rest of the step would have carried them (the viewer showed the tackler past his man).
        rb.x = rbWas[0] + (rb.x - rbWas[0]) * when
        rb.y = rbWas[1] + (rb.y - rbWas[1]) * when
        aWas = before.get(slot, a.pos)
        a.x = aWas[0] + (a.x - aWas[0]) * when
        a.y = aWas[1] + (a.y - aWas[1]) * when
        lev = tackleLeverage(a, rb)
        # ⚠️ A MAN ALREADY HELD IS WRAPPED FROM ANY SIDE (owner, 2026-09-27, play 1178: *"the other safety
        # attempts a tackle while the first safety and the runner are tangled up. seems like the runner
        # should be easier to take down in that situation"*). From behind his line a tackler dives for
        # the legs -- right against a runner in the open field, who is getting away -- and a miss leaves
        # him on the ground: traced, both safeties arriving at a pile dove, missed and lay there beside
        # it. A carrier someone is holding is not evading anybody, so a man reaching him joins the wrap.
        # ⚠️ WITHIN ARM'S REACH FROM BEHIND, HE GRABS (2026-09-28, yards after the catch). Every man
        # arriving from behind the carrier dove at the legs, however close he got -- which is the
        # trailing coverage man on nearly every catch. Measured on catches thrown 5-14 yards: the first
        # defender reached the receiver 0.56 s and 1.1 yards after the catch, and 36% of those first
        # contacts were a missed dive that left him on the ground; the catches that went 10+ gained 14
        # yards AFTER that first contact. A man who has caught his runner takes hold of him -- a wrap
        # from behind, which `gripHold` already grades weaker by angle and the runner can break or drag
        # -- and the dive stays what the owner asked it to be, the laid-out lunge at a man he cannot
        # otherwise reach.
        behindDive = lev < 0.5 and a.engagedWith is None and not (GRAB_FROM_BEHIND and near <= upright)
        if (near > upright and not held) or (behindDive and not held):
            # ⚠️ HE GOES FOR THE LEGS WHEN HE CANNOT SQUARE UP (owner, 2026-09-23: *"trip up tackles
            # as well where the tackler dives for the legs"*): from behind the carrier's line
            # (leverage under a half IS "behind him"), or when only a laid-out body reaches him.
            # One trip, decided on the spot; missing it leaves him on the ground.
            share = 1.0
            if DIVE_BY_REACH and near > upright:
                share = 1.0 - (near - upright) / DIVE_EXTRA_REACH
            if rng.random() < tripOdds(a, rb, lev, share):
                field.moveLog = getattr(field, 'moveLog', []) + [
                    (rb.slot, a.slot, 'diving tackle' if near > upright else 'trip tackle')]
                _bringDown(field, a, rb)
                return (slot, None, when)
            if MISSED_LUNGE_BY_STRETCH:
                # ⚠️ HOW FAR HE LAID OUT IS HOW LONG HE IS DOWN (2026-09-30, re-pursuit). Every miss beyond arm's
                # reach cost a full second on the ground, so a man who reached one step for a back going past him
                # was out of the chase exactly like one who laid out full length: half a second after being passed
                # after a catch, 41% of the sim's passed defenders were on the ground, and those came back to the
                # ball 9% of the time against 42% for the ones still up. A short lunge is a stumble -- the beat a
                # beaten tackler takes and the part of his speed that went into the reach; a full-stretch dive is
                # the second on the ground. `share` is the same measure `tripOdds` grades the dive on.
                laid = max(0.0, min(1.0, 1.0 - share))
                a.downFor = GET_UP_SECONDS * laid
                a.shedding = max(a.shedding, SHED_RECOVERY_SECONDS)
                a.setSpeed(a.currentSpeed * (1.0 - laid))
            else:
                a.downFor = GET_UP_SECONDS
                a.setSpeed(0.0)
            field.moveLog = getattr(field, 'moveLog', []) + [(rb.slot, a.slot, 'missed dive')]
            continue
        # ⚠️ A WRAP IS NOT A TACKLE YET. The collision takes what it takes -- head on, most of his
        # speed; from the side, little of it -- and then the tackler hangs on, and `holdCarrier`
        # decides over time whether he goes down or gets out of it (owner, 2026-09-23: *"head on
        # collisions probably resolve the fastest. if the tackle is approaching from the side,
        # that would take longer to slow the runner down"*).
        impulse, slip = collide(a, rb)
        hitShare = 0.0 if (impulse + slip) <= 0.0 else impulse / (impulse + slip)
        a.wrapping = rb.slot
        a.bracedFor = sawItComing(rb, a)          # a man he saw coming meets two hands on the ball (`fumbleHazard`)
        a.gripHold = gripHold(a, rb, lev, hitShare)
        # ⚠️ THE HIT IS PAID ONCE. The collision already took the carrier's momentum; what a tackler
        # drives the pile back with afterwards is his legs, not the impact again. Counting the hit in
        # the sustained push drove nearly every pile backward at once. The hit stays in `gripHold`,
        # which is what takes the runner's legs -- a big hit knocks a man off his feet sooner.
        a.gripDrive = gripHold(a, rb, lev, 0.0)
        # ⚠️ ONLY THE PART OF HIM THAT IS ON THE CARRIER LOADS HIM. A man a blocker still has gets an
        # arm out -- his grip was already scaled for it, but his whole body was being hung on the
        # back, so blocked linemen made 61% of all tackles by dragging runners down. An arm tackle
        # is something a strong runner goes through (owner, 2026-09-11).
        a.gripMass = a.mass * gripShare(a, rb)
        dx, dy = a.x - rb.x, a.y - rb.y
        dd = _m.hypot(dx, dy) or 1.0
        a.gripOffset = (dx / dd * TACKLE_CONTACT_YARDS, dy / dd * TACKLE_CONTACT_YARDS)
        a.x, a.y = rb.x + a.gripOffset[0], rb.y + a.gripOffset[1]
        rb.heldV = (rb.vxs, rb.vys)
        if not PILE_ENABLED and _m.hypot(rb.vxs, rb.vys) < TACKLE_DOWN_SPEED:
            _bringDown(field, a, rb)          # the hit alone stopped him: head on
            return (slot, None, when)
    return (None, None, 0.0)


def _handFree(field, rng, defender, blocker) -> bool:
    """Does a blocked man get a hand free this step to reach for a passing carrier."""
    rate = GRIP_BREAK_RATE * escapeDrive(defender) / max(1e-6, blockHold(blocker))
    if rng is None:
        return rate > GRIP_BREAK_RATE
    return rng.random() < 1.0 - _m.exp(-rate * field.sliceSeconds)


def _bringDown(field, tackler, carrier):
    """He is down. Both stop where they are, and he lands reaching forward -- the topple of a body going
    down, a reach ahead of his feet (his momentum, where a fall is modelled, is the pile's `FALL_TAKES_TIME`)."""
    push = FORWARD_PROGRESS_YARDS * (0.5 + 0.5 * max(0.0, min(2.0,
           (carrier.power + 20.0) / max(1.0, tackler.tackling + 20.0))))
    if BALL_STRETCH and carrier.ballStretch == 0.0:
        carrier.ballStretch = stretchFor(field, carrier, carrier.x + push)
    carrier.x += push + max(0.0, carrier.ballStretch)     # a negative stretch is "decided, and no"
    if carrier.ballStretch > 0.0:
        field.moveLog = getattr(field, 'moveLog', []) + [(carrier.slot, None, 'stretch')]
    for m in (tackler, carrier):
        m.setSpeed(0.0)


# ⚠️ HE REACHES THE BALL FOR THE LINE (owner, 2026-09-30: *"diving for first downs and goal lines"*). Going down, a
# carrier lands with his shoulders a reach ahead of his feet (`_bringDown`) and the ball tucked against them; with the
# marker or the goal line just beyond that, he pushes the ball out at arm's length, and the spot is where the ball is.
# It costs him the ball: held out in one hand while the pile is still on him, it keeps the same share of his
# security a quarterback's windup does (`QB_WINDUP_SECURITY`) -- the same one-handed hold away from the body.
# WHETHER he does is his: for the goal line everybody does, for the marker on the last two downs everybody does, and
# on an early down only a man whose flair outweighs his discipline risks the ball for a yard the next snap could get.
BALL_STRETCH = _os.environ.get('FLOOS_BALL_STRETCH', '1') not in ('0', 'False')
BALL_STRETCH_MIN = 0.65          # yards past the tucked ball a man reaches it, at reach 60 -- an arm, give or take
BALL_STRETCH_MAX = 0.85          # ...and at 100


def stretchReach(a) -> float:
    """How far past his body a man can push the ball out going down, in yards."""
    t = max(0.0, min(1.0, (float(getattr(a, 'reach', 80.0)) - 60.0) / 40.0))
    return BALL_STRETCH_MIN + (BALL_STRETCH_MAX - BALL_STRETCH_MIN) * t


def stretchFor(field, a, landing: float) -> float:
    """Does he reach the ball out going down, landing at `landing`: the yards he pushes it, or 0."""
    if not BALL_STRETCH:
        return 0.0
    real = getattr(field, 'field', field)
    arm = stretchReach(a)
    if landing < GOAL_LINE <= landing + arm:
        return arm                            # the goal line: everybody reaches
    mark = getattr(real, 'firstDownX', None)
    if mark is None or not (landing < mark <= landing + arm):
        return 0.0
    if int(getattr(real, 'down', 1) or 1) >= 3:
        return arm                            # the drive rides on it
    discipline = 1.0 - recklessOf(a)
    return arm if flairOf(a) > discipline else 0.0


# ⚠️ THE SIDELINE IS A DECISION, AND A DEFENDER'S LEVERAGE FORCES IT (owner, 2026-09-24: *"one
# thing that isnt really modeled is going out of bounds"*, *"theres also defenders forcing receivers
# out of bounds"*). The carrier's steering refuses any way within a yard of the sideline, so a man
# pinned there had no choice to make: measured, NO run and 3 of 518 catches ended out of bounds
# while 12% of catches finished within three yards of it. Near the sideline, with a defender who
# has the inside of him closing, a carrier either gets out or lowers his shoulder -- and which is
# the size of the collision he is looking at: his leg drive against the tackle coming.
SIDELINE_ZONE = 3.0              # this close to the sideline, stepping out is on the table
SIDELINE_THREAT_YARDS = 3.5      # ...when a defender with the inside of him is this close


def _clockMatters(field, a=None) -> bool:
    """Does this carrier want the play over rather than the extra yard: the clock (the game's
    judgment) or a quarterback protecting himself (`slideNow`)."""
    if a is not None and QB_PROTECTS_HIMSELF and getattr(a, 'slot', None) == 'qb':
        return True
    return CLOCK_OUT_ENABLED and bool(getattr(getattr(field, 'field', field), 'clockOut', False))


def slideNow(field, a) -> bool:
    """A quarterback gives himself up: past the line, with an unblocked man about to hit him.

    ⚠️ A QUARTERBACK DOES NOT FIGHT FOR THE YARD (owner, 2026-09-27; NFL 2024: scrambles end out of
    bounds 35.2% of the time, ours 1.6%). Ours carried the ball exactly like a back, into every hit.
    A quarterback who tucks it takes the boundary if he can get there (`clockOutAim`, always on for
    him) and otherwise slides before the hit lands: the ball is dead where he goes down, and nobody
    gets to tackle, strip or drive him. He slides when the first man who can reach him on the line
    he is running would do so within his reaction time -- later than that he still has a choice,
    sooner he no longer does. Behind the line he is still trying to get back to it.
    """
    if not QB_PROTECTS_HIMSELF or getattr(a, 'slot', None) != 'qb' or a.x <= field.los:
        return False
    if sticksFirst(field, a) is not None:
        return False                          # the marker is closer than the hit: get there first
    # ⚠️ WHEN EVERY WAY FORWARD IS SHUT, NOT WHEN ONE IS (measured: triggered on the line he was
    # running, he slid on half his scrambles a median 0.3 yards past the line and scramble yards fell
    # 4.0 -> 1.0 -- somebody is always about to meet the way he happens to be heading). He runs away
    # from the man first; he gives himself up when no direction forward buys him more than a reaction
    # of free running, and a direction that reaches the sideline first is a way out, not a hit.
    import math as _mm
    vc = max(1.0, _field.yardsPerSecond(float(getattr(a, 'speed', 80.0))))
    react = float(getattr(a, 'reaction', REACTION_SECONDS))
    lo, hi = sidelines(field)
    men = []
    for d in field.side(DEFENSE):
        if d.engagedWith is not None or d.downFor > 0.0 or d.wrapping:
            continue
        men.append((d.x, d.y, _field.yardsPerSecond(float(getattr(d, 'speed', 80.0))), tacklerReach(d)))
    if not men:
        return False
    for i in range(STEER_BINS):
        th = 2.0 * _mm.pi * i / STEER_BINS
        ux, uy = _mm.cos(th), _mm.sin(th)
        if ux < STEER_MIN_FORWARD:
            continue
        out = None
        if uy > 1e-9:
            out = (hi - a.y) / (vc * uy)
        elif uy < -1e-9:
            out = (a.y - lo) / (vc * -uy)
        free = min((tc for tc in (_contactTime(a.x - x, a.y - y, ux, uy, vc, vd, r)
                                  for x, y, vd, r in men) if tc is not None), default=None)
        if free is None or free > react or (out is not None and out < free):
            return False                      # this way is open, or leaves the field first
    return True


def _cutOffBefore(field, a, aim, horizon) -> bool:
    """Could an unblocked defender get to him within `horizon` seconds while he runs toward `aim`.

    ⚠️ AT THE SPEED HE HAS, NOT HIS TOP SPEED: a man who turns for the boundary does not arrive on
    the new line at a sprint, and pricing him there sent carriers for sidelines they never reached
    (measured: an 82-yard run turned, predicted clear, tackled 5 yards past the line)."""
    import types as _types
    top = max(1.0, min(float(getattr(a, 'topSpeed', 8.0)), float(getattr(a, 'currentSpeed', 0.0))))
    dx, dy = aim[0] - a.x, aim[1] - a.y
    n = _m.hypot(dx, dy) or 1.0
    mark = _types.SimpleNamespace(x=a.x, y=a.y, pos=(a.x, a.y), vxs=dx / n * top, vys=dy / n * top,
                                  slot=a.slot)
    real = getattr(field, 'field', field)
    for d in field.side(DEFENSE):
        if getattr(d, 'downFor', 0.0) > 0.0 or getattr(d, 'engagedWith', None):
            continue
        them = real.get(d.slot) if hasattr(real, 'get') else None
        if them is None:
            continue
        body = _types.SimpleNamespace(x=d.x, y=d.y, pos=(d.x, d.y), slot=d.slot,
                                      topSpeed=them.topSpeed, currentSpeed=_m.hypot(d.vxs, d.vys),
                                      agility=them.agility, power=them.power)
        if interceptWhen(body, mark, horizon) is not None:
            return True
    return False


def _canBeRunDown(field, a) -> bool:
    """Could an unblocked defender get to him before he reaches the goal line."""
    top = max(1.0, float(getattr(a, 'topSpeed', 8.0)))
    return _cutOffBefore(field, a, (GOAL_LINE, a.y), max(0.1, (GOAL_LINE - a.x) / top))


def sticksFirst(field, a, toward=None):
    """Where he goes to move the chains before he gives the play up, or None.

    ⚠️ HE MOVES THE CHAINS BEFORE HE GOES OUT (owner, 2026-09-27: *"do QB's try to reach the first
    down marker before going out? or any other ball carrier"*). Every exit ignored the marker: a
    carrier stepping out, angling out for the clock, or a quarterback sliding did it two yards short
    of the sticks as readily as past them -- and short of them it costs the down, on fourth down the
    ball. Short of the marker, he gets there first if he can do it before anybody reaches him: to the
    point just past it on the line he is taking (`toward`, a sideline or straight on), priced by the
    same pursuit test the exits use. Past it, or out of reach, nothing changes.
    """
    if not STICKS_FIRST:
        return None
    mark = getattr(getattr(field, 'field', field), 'firstDownX', None)
    if mark is None or a.x >= mark:
        return None
    x = mark + 0.5
    y = a.y if toward is None else toward
    top = max(1.0, min(float(getattr(a, 'topSpeed', 8.0)), float(getattr(a, 'currentSpeed', 0.0))))
    if _cutOffBefore(field, a, (x, y), _m.hypot(x - a.x, y - a.y) / top):
        return None
    return (x, y)


def clockOutAim(field, a, committed=False):
    """Where a carrier goes when the clock matters: to the boundary while still gaining, or None.

    ⚠️ ONLY WHEN HE CAN GET THERE (2026-09-27, light games). Measured first as "angle for the
    sideline whenever you can be caught": half the carries turned for it from the middle of the
    field, fifteen to twenty-six yards away, and ran sideways into a tackle four to eight yards
    later -- one in fifty reached the boundary, and the run game lost a yard and a half a carry.
    A back between the tackles in a two-minute drill takes what is in front of him; he goes for
    the sideline when nobody can cut him off on the way. And a man nobody can catch before the
    goal line scores rather than stepping out -- a touchdown stops the clock too.

    The path is as much ground forward as across: he wants the yard AND the stoppage, and it is
    the steepest cut that does not give up forward progress to get there.
    """
    if not _clockMatters(field, a) or a.x < field.los + RUN_THROUGH_YARDS:
        return None
    lo, hi = sidelines(field)
    side = 1.0 if (hi - a.y) <= (a.y - lo) else -1.0
    edge = (hi - a.y) if side > 0 else (a.y - lo)
    aim = (a.x + max(1.0, edge), hi if side > 0 else lo)
    # to the boundary at or past the marker when he can get there uncut (`sticksFirst`)
    mark = getattr(getattr(field, 'field', field), 'firstDownX', None)
    reachesChains = False
    if mark is not None and aim[0] < mark:
        chains = sticksFirst(field, a, toward=aim[1] - side * 0.5)
        if chains is not None:
            aim, reachesChains = chains, True
    top = max(1.0, float(getattr(a, 'topSpeed', 8.0)))
    toSideline = _m.hypot(aim[0] - a.x, aim[1] - a.y) / top
    exitY = aim[1] if reachesChains else ((hi + 2.0) if side > 0 else (lo - 2.0))
    if committed:
        return (aim[0], exitY)
    # ⚠️ NOT WHILE HE IS STILL CLEAR (measured: breakaways of 82, 70 and 47 yards turned for the
    # boundary the moment anybody could catch him somewhere downfield, and were tackled for 5, 6
    # and 25). He takes the ground while it is free and turns for the sideline when running
    # straight on would get him caught before he could still get there.
    toGoal = max(0.1, (GOAL_LINE - a.x) / top)
    if not _cutOffBefore(field, a, (GOAL_LINE, a.y), min(toGoal, toSideline)):
        return None
    if _cutOffBefore(field, a, aim, toSideline):
        return None                           # he would not make it: take what is in front of him
    return (aim[0], exitY)


def stepOutOfBounds(field, a):
    """Where he goes if he takes the sideline rather than the hit, or None to keep running."""
    lo, hi = sidelines(field)
    side = 1.0 if (hi - a.y) <= (a.y - lo) else -1.0
    edge = (hi - a.y) if side > 0 else (a.y - lo)
    if edge > SIDELINE_ZONE:
        return None
    # ⚠️ WHEN THE CLOCK MATTERS HE TAKES IT WHETHER OR NOT THE HIT WOULD WIN (2026-09-27): the
    # stoppage is worth more to his team than the yard or two he might fight for.
    line = hi if side > 0 else lo
    past = (hi + 2.0) if side > 0 else (lo - 2.0)
    # ⚠️ TO THE MARKER INSIDE THE LINE, THEN OUT: aimed at the point past the marker BEYOND the
    # sideline, his path crossed the line before it reached the marker and he went out short anyway
    # (measured: seven of the 25 exits that stopped within three yards of the sticks). Once he is
    # past the marker `sticksFirst` stops answering and the ordinary exit takes him out.
    inside = line - side * 0.5
    if _clockMatters(field, a) and _canBeRunDown(field, a):
        chains = sticksFirst(field, a, toward=inside)
        return chains if chains is not None else (a.x + 1.0, past)
    real = getattr(field, 'field', field)
    threat = None
    for d in field.side(DEFENSE):
        if getattr(d, 'downFor', 0.0) > 0.0 or getattr(d, 'engagedWith', None):
            continue
        if side * (d.y - a.y) > 0.5 or d.x < a.x - 1.0:
            continue                          # no inside leverage, or already beaten
        dist = _m.hypot(d.x - a.x, d.y - a.y)
        if dist <= SIDELINE_THREAT_YARDS and (threat is None or dist < threat[0]):
            threat = (dist, d)
    if threat is None:
        return None
    them = real.get(threat[1].slot) if hasattr(real, 'get') else None
    if them is not None:
        # he fights if his legs beat the tackle squared up at him; otherwise he gets out
        coming = gripHold(them, a, 1.0)
        if carrierFight(a) >= coming:
            return None
    chains = sticksFirst(field, a, toward=inside)
    return chains if chains is not None else (a.x + 1.0, past)


# ⚠️ THE TACKLE IS A STRUGGLE, NOT A MOMENT (owner, 2026-09-24: *"lets work on the tackle as a real
# contest"*). Measured before this: a wrap ended in a median 0.06s -- one step -- and the runner
# dragged his tackler 0.0 yards at the median, 0.75 at p90. The hit alone stopped him (23% of
# downs), a speed below a walk counted as down (19%), and tacklers could only SLOW a runner,
# never drive him back, so the part of a run that happens after contact -- more than half of a
# real back's yards -- did not exist.
# ⚠️ SO THE PILE IS FORCES. His legs drive forward along the way he is going; every man on him
# drives back with his hold, which is already graded by angle, tackling, grip and whether a
# blocker still has him (`gripHold`). The pile accelerates on the difference, against everybody's
# mass: a strong back carries an arm tackle, a square hit drives him backward.
# ⚠️ BEING STOPPED IS NOT BEING DOWN. He is down when his legs are taken (the balance hazard below,
# unchanged) or when his FORWARD PROGRESS is stopped: the pile stalled or going backward for as long
# as an official takes to see it. And the ball is spotted at his forward progress -- the farthest
# point he reached -- which is the rule, so being driven back after contact costs him nothing.
PILE_ENABLED = True
PILE_STALL_SECONDS = 0.35        # how long a stalled pile lasts before the whistle (an official's look)
# ⚠️ A HELD RUNNER'S LEGS OBEY THE SAME LAUNCH LAW AS A FREE ONE (2026-09-30, broken safety wraps). The pile gave
# the carrier his full standing drive at any speed, so a back at 5.8 yd/s with a 206-lb safety wrapped round him
# lost almost nothing: measured on the wraps he broke, 5.8 yd/s at the wrap, 5.4 when the grip gave 0.31 s later,
# 0.7 yards dragged -- a man in stride carried the tackler as though he were standing still. Free running already
# says a man near his top speed has little push to spare (`a0 * (1 - v / top)`), and blocks already say it through
# `_footing`; the pile was the one contact that did not.
PILE_CARRIER_FOOTING = _os.environ.get('FLOOS_PILE_FOOTING', '1') not in ('0', 'False')
# ⚠️ AND A TACKLER BEING DRAGGED BRAKES ON A PLANTED FOOT, the other half of the same law: a man carried the way
# he is pushing against brakes harder than he launches (`_footing`), which blocks already use and the pile did not.
PILE_TACKLER_FOOTING = _os.environ.get('FLOOS_PILE_TACKLER_FOOTING', '1') not in ('0', 'False')
# ⚠️ AND THE LEGS THAT TEAR OUT OF A GRIP ARE THE SAME LEGS. `carrierFight` is what his legs drive against a grip;
# a man spending them on holding his speed has not got them for tearing free, so the break rate reads the same
# footing the pile does. He breaks tackles once he has been slowed and can plant and drive, not in full stride.
PILE_FIGHT_FOOTING = _os.environ.get('FLOOS_PILE_FIGHT_FOOTING', '1') not in ('0', 'False')
# ⚠️ GOING DOWN TAKES TIME (2026-09-30, tackle speed). When the pile took his legs the whistle blew that instant and
# a flat half-yard stood in for the fall, so a wrapped receiver was stopped dead: on tackled catches the sim carrier
# went 4.1 -> 1.9 -> 0.0 yd/s over 0.4 s after first contact against the NFL's 4.5 -> 3.9 -> 3.2 over 0.8 s, and 9% of
# wraps were over inside the first 0.05 s. A man whose legs are gone still has to reach the ground: his centre of mass
# drops about a metre, which takes sqrt(2h/g) -- and he travels on his momentum the whole way, legs no longer driving,
# the tacklers still dragging, no grip to break. He lands with the same forward reach every tackle gets (`_bringDown`).
FALL_TAKES_TIME = _os.environ.get('FLOOS_FALL_TAKES_TIME', '1') not in ('0', 'False')
CENTER_OF_MASS_YARDS = 1.1       # about a metre up on a standing man
GRAVITY_YPSS = 10.73             # 9.81 m/s^2 in yards
FALL_SECONDS = (2.0 * CENTER_OF_MASS_YARDS / GRAVITY_YPSS) ** 0.5


# ── the loose ball ───────────────────────────────────────────────────────────
# ⚠️ THE PHYSICAL FIELD HAD NO FUMBLES AT ALL (2026-09-30, owner: *"forced fumbles, recoveries, and running after the
# recovery if possible"*). The legacy engine rolled them inside its own run and pass resolvers, which light games skip,
# so a game under physics never lost the ball on the ground. NFL BDB 2021, 17 weeks (tools/nfl_reference/bdb_fumble.py):
# 1.16% of completions end in a fumble after the catch and 6.0% of sacks; the defense recovers 60-65%; the loose ball
# travels a median 2.6 yards (p75 5.7) over 1.5 s; two players are within 3 yards as it comes out; and the recoverer
# goes nowhere 60% of the time -- he falls on it -- but 14% of recoveries are run back 10+ yards.
#
# ⚠️ ONE RATE, AND IT IS ANCHORED, NOT DERIVED. How often a man's grip on the ball loses to the forces on him has no
# first-principles value, so `FUMBLE_RATE` is set to the NFL's order of magnitude (about 1% of touches) and stated as
# such. Everything else is the contact that already exists: the same holds that take his legs (`gripHold`, hit
# included) pull at the ball, against his `ballSecurity` -- arm strength and discipline, the pair the legacy fumble
# check used -- so a big hit, a gang tackle and a loose carrier all fumble more, and a long tackle has longer to.
FUMBLES_ENABLED = _os.environ.get('FLOOS_FUMBLES', '1') not in ('0', 'False')
# Set against the NFL's 1.16% of completions: at 0.012 the static harness fumbled 2.13% of catches (1.85% of carries),
# so it is scaled by that ratio -- the one number here chosen to meet a rate, because the rate is all there is to know.
FUMBLE_RATE = 0.0065             # per second of contact when the pull on the ball equals his security
LOOSE_BALL_Z = 1.0               # carried at the chest when it comes out
LOOSE_BALL_POP = (1.0, 4.0)      # yd/s it squirts out at, on top of his momentum, any direction
BALL_RESTITUTION = 0.35          # a football off grass keeps about a third of its vertical speed
BALL_BOUNCE_SCATTER = 70.0       # degrees a bounce can turn it -- a prolate ball does not bounce true
BALL_BOUNCE_KEEP = (0.45, 0.85)  # share of its ground speed a bounce keeps
BALL_SKID_DECEL = 3.5            # yd/s^2 a ball sliding on grass loses
RECOVER_REACH = 0.8              # a ball this close, near the ground, is one he can get his hands on
RECOVER_HEIGHT = 0.45            # ...and this low: a man bending or diving gets his hands under his knees, not his chest
RECOVER_TRY_SECONDS = 0.25       # a man who fumbles it gets another go after this long
RECOVER_ROOM = 2.5               # no opponent this close: he scoops it and runs; otherwise he falls on it
AIR_CATCH_LIMIT = 1.6            # nobody plays a ball in the air from further than this (`standingCatchReach` decides)
AIR_CATCH_BASE = 0.35            # a ball off the turf caught clean in the air by hands of 40 ... (designed)
AIR_CATCH_HANDS = 0.45           # ...plus this much more at hands 100
AIR_CATCH_CROWD = 0.20           # ...less this with an opponent on him going for it too


@dataclass
class LooseBall:
    """A ball nobody has: projectile while it is in the air, erratic off every bounce, a skid on the ground."""
    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    age: float = 0.0
    tried: Dict[str, float] = _dcField(default_factory=dict)

    @property
    def pos(self) -> Tuple[float, float]:
        return (self.x, self.y)

    def advance(self, dt: float, rnd) -> None:
        self.age += dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        if self.z > 0.0 or self.vz > 0.0:
            self.z += self.vz * dt - 0.5 * GRAVITY_YPSS * dt * dt
            self.vz -= GRAVITY_YPSS * dt
            if self.z <= 0.0:
                self.z = 0.0
                up = -self.vz * BALL_RESTITUTION
                self.vz = up if up > 1.0 else 0.0
                turn = _m.radians((rnd.random() * 2.0 - 1.0) * BALL_BOUNCE_SCATTER)
                keep = BALL_BOUNCE_KEEP[0] + (BALL_BOUNCE_KEEP[1] - BALL_BOUNCE_KEEP[0]) * rnd.random()
                c, s = _m.cos(turn), _m.sin(turn)
                self.vx, self.vy = (self.vx * c - self.vy * s) * keep, (self.vx * s + self.vy * c) * keep
            return
        sp = _m.hypot(self.vx, self.vy)
        if sp > 1e-9:
            k = max(0.0, sp - BALL_SKID_DECEL * dt) / sp
            self.vx, self.vy = self.vx * k, self.vy * k


def ballSecurity(carrier) -> float:
    """How hard he holds the ball, in the units a hold is (`gripHold`): mass x burst x the arm and the habit --
    strength to keep it, discipline to carry it high and tight (the pair the legacy fumble check read)."""
    habit = (float(carrier.power) * 0.8 + float(carrier.discipline) * 1.2) / 2.0
    return carrier.mass * accelerationOf(carrier.agility, carrier.power) * habit / NEUTRAL_RATING


# ⚠️ BALL SECURITY IN TRAFFIC (owner, 2026-09-30: *"lets just add ball security in traffic"*). A back who sees the hit
# coming covers the ball -- two hands, the point tucked -- and a two-handed carry is about twice the grip of one. Whether
# he gets there is two things this engine already has: SEEING the man (he was inside his field of view at contact, which
# `vision` widens; a hit from behind or outside it is a blind-side hit and finds one hand on the ball) and DOING it --
# discipline is how high and tight he carries it, so it scales how much of the second hand he gets on. The bonus is per
# tackler, so a gang tackle where one man came from his blind side still finds the ball loose to that one.
BALL_TUCK = True
BALL_TUCK_GAIN = 1.0             # a covered ball at full discipline: twice the security of a one-handed carry


def sawItComing(carrier, tackler) -> bool:
    """Was the tackler inside the carrier's field of view as he hit him (`canSee` without the 'feel him' radius)."""
    fx, fy = lookOf(carrier)
    dx, dy = tackler.x - carrier.x, tackler.y - carrier.y
    d, n = _m.hypot(dx, dy), _m.hypot(fx, fy)
    if d < 1e-6 or n < 1e-6:
        return True
    skill = max(0.0, min(1.0, (float(getattr(carrier, 'vision', 80.0)) - 60.0) / 40.0))
    half = SIGHT_HALF_NARROW + (SIGHT_HALF_WIDE - SIGHT_HALF_NARROW) * skill
    return (dx * fx + dy * fy) / (d * n) >= _m.cos(_m.radians(half))


def tuckFactor(carrier) -> float:
    """How much a covered ball multiplies his security: discipline is how much of the second hand gets on it."""
    disc = max(0.0, min(1.0, (float(getattr(carrier, 'discipline', 80.0)) - 60.0) / 40.0))
    return 1.0 + BALL_TUCK_GAIN * disc


def fumbleHazard(rb, holders) -> float:
    """Per second: how fast the ball comes out of his arms with these men on him."""
    oneHand = getattr(rb, 'windup', False) or getattr(rb, 'ballStretch', 0.0) > 0.0
    sec = max(1e-6, ballSecurity(rb) * (QB_WINDUP_SECURITY if oneHand else 1.0))
    if not BALL_TUCK:
        return FUMBLE_RATE * sum(a.gripHold for a in holders) / sec
    # ⚠️ A PASSER DOES NOT TUCK IT (2026-10-01). Still looking to throw, he holds the ball up in both hands, ready
    # to let it go -- covering it would mean giving up the throw. Given the runner's tuck, a quarterback who saw the
    # hit coming locked it away, and strip-sacks ran 2 of 176 sacks against the NFL's ~6%. Once he has tucked it to
    # run he is no longer a Passer and the tuck is his again.
    if isinstance(liveObjective(rb), Passer) and not getattr(liveObjective(rb), 'scrambling', False):
        return FUMBLE_RATE * sum(a.gripHold for a in holders) / sec
    tucked = sec * tuckFactor(rb)
    return FUMBLE_RATE * sum(a.gripHold / (tucked if getattr(a, 'bracedFor', False) else sec) for a in holders)


def _fumbleNow(field, rb, holders, dt) -> bool:
    rnd = sideRandom(field, rb.slot, 'fumble', round(field.clock, 4))
    if rnd is None:
        return False
    return rnd.random() < 1.0 - _m.exp(-fumbleHazard(rb, holders) * dt)


@dataclass
class ChaseLooseBall(Objective):
    """Get to the ball: where it will be by the time he can be there."""

    def intent(self, a, field) -> str:
        return 'loose ball'

    def look(self, a, field, at):
        b = getattr(field, 'looseBall', None)
        return None if b is None else (b.x - a.x, b.y - a.y)

    def target(self, a, field, at):
        real = getattr(field, 'field', field)
        b = getattr(real, 'looseBall', None)
        if b is None:
            return None
        t = _m.hypot(b.x - a.x, b.y - a.y) / max(1.0, a.topSpeed)
        sp = _m.hypot(b.vx, b.vy)
        roll = min(t, sp / BALL_SKID_DECEL) if sp > 1e-6 else 0.0   # it stops before long
        k = roll - 0.5 * BALL_SKID_DECEL * roll * roll / max(1e-6, sp) if sp > 1e-6 else 0.0
        return (b.x + b.vx * k, b.y + b.vy * k)


def _fumble(field, rb, holders) -> None:
    """The ball is out: everybody on the field goes for it."""
    rnd = sideRandom(field, rb.slot, 'pop', round(field.clock, 4))
    ang = rnd.random() * 2.0 * _m.pi
    pop = LOOSE_BALL_POP[0] + (LOOSE_BALL_POP[1] - LOOSE_BALL_POP[0]) * rnd.random()
    vx, vy = rb.heldV if rb.heldV is not None else (rb.vxs, rb.vys)
    field.looseBall = LooseBall(rb.x, rb.y, LOOSE_BALL_Z, vx + pop * _m.cos(ang), vy + pop * _m.sin(ang),
                                vz=rnd.random() * 2.0)
    field.fumble = {'by': rb.slot, 'forcedBy': holders[0].slot if holders else None, 'x': rb.x, 'y': rb.y,
                    'side': rb.side, 'clock': field.clock,
                    'near': sum(1 for a in field.actors.values() if a.slot != rb.slot and _m.hypot(a.x - rb.x, a.y - rb.y) <= 3.0),
                    'nearOther': sum(1 for a in field.actors.values() if a.side != rb.side and _m.hypot(a.x - rb.x, a.y - rb.y) <= 3.0)}
    for a in holders:
        a.wrapping, a.gripHold, a.gripDrive, a.gripMass, a.gripOffset = None, 0.0, 0.0, 0.0, None
    falling = getattr(rb, 'fallLeft', None)
    if falling is not None:
        rb.downFor = max(rb.downFor, falling)     # he was going down; he still is
        rb.fallLeft = None
    rb.heldV, rb.pileBest, rb.pileStall, rb.ballStretch = None, None, 0.0, 0.0
    field.giveBall(None)
    for a in field.actors.values():
        a.objective, a.assignment = ChaseLooseBall(), None
        a.engagedWith, a.engagedSeconds = None, 0.0


# ⚠️ THE STRIP-SACK. A sack on this field is a roll on the rusher's arrival (`initiative._survivesPressure`), not a
# tackle through the pile, so the pile's fumble hazard never sees the quarterback. The hit does: how hard the rusher
# arrives (reduced mass x closing speed, the impulse `collide` would deliver) against the quarterback's hold on the
# ball, doubled when he never saw the man coming -- arriving outside where he is looking, the blind side. NFL BDB 2021:
# 6.0% of sacks end in a fumble. Like `FUMBLE_RATE`, the constant is anchored to that rate, not derived.
# Anchored on 60 light games, the larger sample: at 0.17 they stripped 9.2% of sacks (39 of 423), so it is scaled
# by that ratio (the static harness's 3.6% at 0.10 rested on ten strips).
SACK_STRIP_K = 0.062             # set against 6.0% of sacks (see `stripOnSack`); re-anchored 0.11 -> 0.062 when every first contact on the passer could strip, not only a sack (physical sacks, 2026-10-01: 10.6% at 0.11)


# ⚠️ HIT AS HE WINDS UP (owner, 2026-09-30: *"see if we can model fumbles on sacks if the QB is about to throw"*). Cocked
# to throw, the ball is in one hand and away from his body -- the classic strip-sack -- and a one-handed hold at arm's
# length keeps about a third of a carried ball's security. A designed constant, not derived. Once his arm is going
# FORWARD it is a pass by rule, not a fumble, and the resolver throws it away incomplete (`initiative`).
QB_WINDUP_SECONDS = 0.35         # the last of his hold before release: the ball is cocked, one hand
QB_WINDUP_SECURITY = 0.35        # ...and that hold keeps this share of his security
QB_ARM_FORWARD_SECONDS = 0.10    # the last of the windup: his arm is coming forward, and it is a pass


def stripOnSack(field, qb, rusher, windup=False) -> bool:
    """Does the sack knock the ball out? If so the loose ball is on the field (`_fumble`) and True comes back.
    `windup`: he was cocked to throw, the ball in one hand (`QB_WINDUP_SECURITY`)."""
    if not FUMBLES_ENABLED or qb is None or rusher is None:
        return False
    rnd = sideRandom(field, qb.slot, 'strip', round(field.clock, 4))
    if rnd is None:
        return False
    dx, dy = qb.x - rusher.x, qb.y - rusher.y
    d = _m.hypot(dx, dy) or 1e-6
    closing = max(0.0, ((rusher.vxs - qb.vxs) * dx + (rusher.vys - qb.vys) * dy) / d)
    hit = rusher.mass * qb.mass / (rusher.mass + qb.mass) * max(closing, 1.0)
    lx, ly = lookOf(qb)
    blind = (lx * -dx + ly * -dy) / d < 0.0          # he is coming from behind the way the quarterback is looking
    security = ballSecurity(qb) * (QB_WINDUP_SECURITY if windup else 1.0)
    lam = SACK_STRIP_K * hit * (2.0 if blind else 1.0) / max(1e-6, security)
    if rnd.random() >= 1.0 - _m.exp(-lam):
        return False
    qb.heldV = (qb.vxs, qb.vys)
    _fumble(field, qb, [rusher])
    field.fumble['blind'] = blind
    field.fumble['windup'] = bool(windup)
    return True


def looseBallStep(field, dt):
    """Move the loose ball one slice and give whoever reaches it his go at it.

    Returns None while it is loose, ('out', None) when it leaves the field, or ('fell' | 'scoop', slot) when
    somebody has it. ⚠️ FALLING ON IT IS THE SAFE PLAY AND THE USUAL ONE: with an opponent close he goes down on it
    and the play is over; only with room around him does he try to pick it up on the run -- the harder grab -- and
    keep going. A miss either way squirts it on."""
    b = getattr(field, 'looseBall', None)
    if b is None:
        return None
    rnd = sideRandom(field, 'loose', round(field.clock, 4))
    if rnd is None:
        import random as _r
        rnd = _r.Random(int(field.clock * 1000))
    b.advance(dt, rnd)
    if not inBounds(b.pos, field):
        return ('out', None)
    # ⚠️ IT HAS TO COME DOWN, AND HE HAS TO SEE IT. Recoverable from the instant it popped out at chest height, the
    # nearest man had it in a median 0.2 s and 0.8 yards against the NFL's 1.5 s and 2.6: a ball squirting out of a
    # pile is not in anybody's hands until it is down where hands can get under it, and nobody goes for a ball
    # before his reaction time has told him it is out.
    # ⚠️ A BALL THAT WAS KICKED UP CAN BE CAUGHT UP (`airCatch`, the onside hop): a fumble is played off the ground,
    # but an onside kick driven into the turf comes up head-high, and the hands team catches it there or not at all
    high = b.z > RECOVER_HEIGHT
    if high and not getattr(b, 'airCatch', False):
        return None
    near = sorted((_m.hypot(a.x - b.x, a.y - b.y), a.slot) for a in field.actors.values() if a.downFor <= 0.0)
    # who may touch it: a kickoff's kicking team only once it has gone ten yards, or a receiver has (`kickoff`)
    allowed = getattr(field, 'mayRecover', None)
    for d, slot in near:
        a = field.actors[slot]
        if d > (AIR_CATCH_LIMIT if high else RECOVER_REACH):
            break
        if high and (d > standingCatchReach(a) or b.z > reachCeiling(a)):
            continue                                    # out of his reach, or over his hands
        if b.age < a.reaction:
            continue
        if field.clock - b.tried.get(slot, -99.0) < RECOVER_TRY_SECONDS:
            continue
        # ⚠️ ASKED ONLY WHEN HE REALLY GETS HIS HANDS ON IT: asking is what records a receiver's touch (`kickoff.
        # mayRecover`), and asked before the retry wait, a receiver merely standing near it freed it for the kicking team
        ok = allowed(a) if allowed is not None else True
        if ok == 'early':                               # a kicking-team hand on it too soon: dead where he touched it
            return ('early', slot)
        if not ok:
            continue
        b.tried[slot] = field.clock
        crowded = any(o.side != a.side and o.downFor <= 0.0 and _m.hypot(o.x - b.x, o.y - b.y) <= RECOVER_ROOM
                      for o in field.actors.values())
        hands = max(0.0, min(1.0, (float(a.hands) - 40.0) / 60.0))
        if high:
            # in the air: he catches it clean, or it comes off his hands and pops somewhere new. Caught in a crowd he
            # secures it and goes down with it; with room, he has it on the run
            if rnd.random() < AIR_CATCH_BASE + AIR_CATCH_HANDS * hands - (AIR_CATCH_CROWD if crowded else 0.0):
                if crowded:
                    a.downFor = max(a.downFor, GET_UP_SECONDS)
                    a.setSpeed(0.0)
                    b.x, b.y = a.x, a.y
                    return ('fell', slot)
                return ('scoop', slot)
            kick = 1.0 + 2.5 * rnd.random()
            ang = rnd.random() * 2.0 * _m.pi
            b.vx, b.vy = b.vx * 0.5 + kick * _m.cos(ang), b.vy * 0.5 + kick * _m.sin(ang)
            b.vz = max(b.vz, 1.0 + 2.0 * rnd.random())
            if getattr(field, 'kickPlay', False) and getattr(field, 'moveLog', None) is not None:
                field.moveLog.append((slot, None, 'loose ball muffed'))
            continue
        if crowded:
            if rnd.random() < 0.45 + 0.35 * hands:      # down on it
                a.downFor = max(a.downFor, GET_UP_SECONDS)
                a.setSpeed(0.0)
                b.x, b.y = a.x, a.y
                return ('fell', slot)
            a.downFor = max(a.downFor, GET_UP_SECONDS)    # dove and it squirted out from under him
            a.setSpeed(0.0)
            if getattr(field, 'kickPlay', False) and getattr(field, 'moveLog', None) is not None:
                field.moveLog.append((slot, None, 'loose ball muffed'))
        elif rnd.random() < 0.25 + 0.45 * hands:        # scooped on the run
            return ('scoop', slot)
        kick = 1.5 + 2.5 * rnd.random()
        ang = rnd.random() * 2.0 * _m.pi
        b.vx, b.vy = b.vx + kick * _m.cos(ang), b.vy + kick * _m.sin(ang)
        b.vz = max(b.vz, 0.5 * rnd.random())
    return None


def _drivePile(field, rng, rb, holders, before, dt):
    """One step of a runner being tackled: legs against holds, until he is down."""
    prev = before.get(rb.slot, rb.pos)
    if rb.pileBest is None:
        rb.pileBest = prev[0]
    vPrev = rb.heldV if rb.heldV is not None else (rb.vxs, rb.vys)
    # the way he is driving: where his legs were taking him, else the way he was going, else upfield
    hx, hy = getattr(rb, 'aimx', 0.0), getattr(rb, 'aimy', 0.0)
    hn = _m.hypot(hx, hy)
    if hn < 1e-6:
        hx, hy, hn = vPrev[0], vPrev[1], _m.hypot(*vPrev)
    if hn < 1e-6:
        hx, hy, hn = 1.0, 0.0, 1.0
    hx, hy = hx / hn, hy / hn
    total = rb.mass + sum(a.gripMass for a in holders)
    falling = getattr(rb, 'fallLeft', None)
    legs = 0.0 if falling is not None else carrierFight(rb)
    if PILE_CARRIER_FOOTING and falling is None:
        saved = (rb.vxs, rb.vys)
        rb.vxs, rb.vys = vPrev
        legs *= _footing(rb, hx, hy)          # his push along the way he is driving, at the speed he is going
        rb.vxs, rb.vys = saved
    brakes = 0.0
    for a in holders:
        f = 1.0
        if PILE_TACKLER_FOOTING:
            saved = (a.vxs, a.vys)
            a.vxs, a.vys = vPrev
            f = _footing(a, -hx, -hy)         # carried along the way he is pulling against
            a.vxs, a.vys = saved
        brakes += a.gripDrive * f
    drive = legs - brakes
    along = vPrev[0] * hx + vPrev[1] * hy + drive / total * dt
    # ⚠️ A TACKLER PUSHES THE WAY HE HIT (owner, 2026-09-24: *"theres also defenders forcing
    # receivers out of bounds"*). Only the part of his drive against the runner's heading was ever
    # applied, so a man hit from the inside at the sideline could not be driven out -- measured, NO
    # run and 3 of 518 catches ended out of bounds. His legs drive from where he hit: from in front
    # that is back, from the inside it is also sideways. A man on his back is dragging, not pushing,
    # and adds nothing across him.
    across = 0.0
    for a in holders:
        if a.gripOffset is None:
            continue
        gx, gy = a.gripOffset
        gn = _m.hypot(gx, gy)
        if gn < 1e-9 or (gx * hx + gy * hy) < -0.25 * gn:
            continue                          # behind him: he drags, he does not shove
        across += a.gripDrive * (-(-gx * hy + gy * hx) / gn)
    # ⚠️ ACROSS HIS HEADING THE PILE KEEPS ITS MOMENTUM. This damped the sideways velocity away as
    # "the pile's weight", which is not physics -- the tacklers move with him, so the pile carries
    # what the hit gave it. The shove adds to it; his footwork (`carrierBalance`) fights it, and can
    # stop the drift but never reverse it.
    side = -vPrev[0] * hy + vPrev[1] * hx
    side += across / total * dt
    hold = (0.0 if falling is not None else carrierBalance(rb)) / total * dt
    side = (side - hold) if side > hold else ((side + hold) if side < -hold else 0.0)
    vx, vy = along * hx - side * hy, along * hy + side * hx
    rb.x, rb.y = prev[0] + vx * dt, prev[1] + vy * dt
    rb.vxs, rb.vys = vx, vy
    rb.vx, rb.vy = vx * dt, vy * dt
    rb.currentSpeed = _m.hypot(vx, vy)
    rb.heldV = (vx, vy)
    for a in holders:
        a.x, a.y = rb.x + a.gripOffset[0], rb.y + a.gripOffset[1]
        a.vxs, a.vys, a.currentSpeed = vx, vy, rb.currentSpeed
    if rb.x > rb.pileBest:
        rb.pileBest = rb.x
    # ⚠️ STOPPED MEANS HELD TO LESS THAN A WALK, NOT PUSHED BACKWARDS (owner, 2026-09-27, play 1127:
    # four men on the runner and he still got out). The stall only counted while the pile went
    # BACKWARDS, so a man inching forward at a third of a yard a second under four tacklers was
    # "making progress" every step and the whistle never came -- the pile lasted until enough grips
    # had failed to let him go. `TACKLE_DOWN_SPEED` is already this engine's line for a held runner.
    if PILE_STALL_IS_STOPPED:
        stalled = along <= 0.0 or _m.hypot(vx, vy) < TACKLE_DOWN_SPEED   # pushed back against where his legs drive
    else:
        stalled = vx < TACKLE_DOWN_SPEED if PILE_STALL_BELOW_WALK else vx <= 0.0
    rb.pileStall = rb.pileStall + dt if stalled else 0.0
    first = holders[0]
    if rb.pileStall >= PILE_STALL_SECONDS:
        rb.x = rb.pileBest                    # forward progress: the spot is the farthest he got
        if BALL_STRETCH:
            # held up, he can still push the ball out over the line before the whistle
            reach = stretchFor(field, rb, rb.x)
            if reach > 0.0:
                rb.x += reach
                field.moveLog = getattr(field, 'moveLog', []) + [(rb.slot, None, 'stretch')]
        for m in [rb] + holders:
            m.setSpeed(0.0)
        return first.slot
    # ⚠️ HIS LEGS GO TO THE SUSTAINED HOLD, NOT THE HIT AGAIN. Reading `gripHold` here charged the
    # impact on every step the tackle lasted: the hold ran 2.5x his balance at the median and a
    # wrap ended in 0.12s. The hit took his momentum once, in the collision; what keeps working on
    # his legs afterwards is the tackler's drive and grip.
    if FUMBLES_ENABLED and _fumbleNow(field, rb, holders, dt):
        _fumble(field, rb, holders)
        return None
    if falling is not None:
        rb.fallLeft = falling - dt
        if rb.fallLeft > 1e-9:
            return None
        rb.x = max(rb.x, rb.pileBest)        # down: the spot is the farthest he got
        rb.fallLeft = None
        by = getattr(rb, 'fallBy', None)
        tackler = field.get(by) if by is not None and field.get(by) is not None else first
        # ⚠️ AND HE LANDS REACHING FORWARD. The fall above is his momentum; the topple is geometry -- a man going
        # down pitches his shoulders and the ball a body's reach ahead of his feet, which is what `_bringDown`'s
        # forward push is on every other tackle path. Leaving it off this one cost every direction of tackle the
        # same ~0.7 yard against the NFL (tracked at the shoulder pads).
        _bringDown(field, tackler, rb)
        for m in holders:
            m.setSpeed(0.0)
        return tackler.slot
    lam = GRIP_BREAK_RATE * sum(a.gripDrive for a in holders) / max(1e-6, carrierBalance(rb))
    if rng is not None and rng.random() < 1.0 - _m.exp(-lam * dt):
        if FALL_TAKES_TIME:
            rb.fallLeft, rb.fallBy = FALL_SECONDS, first.slot
            if BALL_STRETCH:
                # where he will land: on his momentum through the fall, plus the topple (`_bringDown`)
                carried = max(0.0, rb.vxs) * FALL_SECONDS
                rb.ballStretch = stretchFor(field, rb, max(rb.x, rb.pileBest) + carried + FORWARD_PROGRESS_YARDS) or -1.0
            return None
        rb.x = max(rb.x, rb.pileBest)
        _bringDown(field, first, rb)
        return first.slot
    return None


def gripBreakRate(rb, a, holders) -> float:
    """Per second, how fast the carrier tears out of `a`'s arms while `holders` all have him.

    ⚠️ HE HAS ONE PAIR OF LEGS (owner, 2026-09-27, plays 1127 and 1178: a second and third tackler
    wrapped a back already held and they all lost him). Each grip was fought with his WHOLE strength,
    as though the others were not on him, so a second tackler added a second chance to lose him and
    almost nothing to holding him. What he can put into this man's arms is what the others leave
    him -- the same ratio form as the trip, no constant saying where parity is: alone, full strength.
    """
    fight = carrierFight(rb)
    if PILE_FIGHT_FOOTING:
        vx, vy = getattr(rb, 'vxs', 0.0), getattr(rb, 'vys', 0.0)
        sp = _m.hypot(vx, vy)
        if sp > 1e-6:
            fight *= _footing(rb, vx / sp, vy / sp)
    others = sum(h.gripDrive for h in holders if h is not a) if PILE_SHARES_FIGHT else 0.0
    mine = fight * fight / (fight + others) if others > 0.0 else fight
    return GRIP_BREAK_RATE * mine / max(1e-6, a.gripHold)


def holdCarrier(field, rng, carrierSlot, before, dt):
    """Every tackler hanging on the carrier, for one step. Returns who brought him down, or None.

    ⚠️ THE TACKLE IS MOMENTUM BEING SPENT, NOT A TIMER. Wrapped men are carried: their mass goes on
    his, so his leg drive has to move all of them, and each brakes him with his grip. He is down
    when he can no longer keep his feet moving -- held below `TACKLE_DOWN_SPEED`. So how long a
    tackle takes falls out of the contact: a head-on hit that took his speed ends it at once, a
    wrap from the side that took little of it has to drag him down, a big back carries a corner.

    ⚠️ A GRIP CAN FAIL, AND FAILING COSTS THE TACKLER (owner: *"the tackler loses grip, stability,
    momentum. the runner is still moving whereas the tackler may be on the ground"*). The odds come
    from the same hold-against-fight ratio the old single roll used, as a RATE per second, so they
    do not depend on the step. Lost from behind or the side, he is dragged off his feet; lost from
    in front, he stays up but has to regather.
    """
    rb = field.get(carrierSlot)
    if rb is None:
        return None
    holders = [a for a in field.side(DEFENSE) if a.wrapping == carrierSlot]
    if not holders:
        rb.heldV = None
        rb.pileBest, rb.pileStall = None, 0.0
        return None
    rates = {a.slot: gripBreakRate(rb, a, holders) for a in holders}
    falling = getattr(rb, 'fallLeft', None) is not None      # legs gone: nothing to tear free with
    for a in ([] if falling else list(holders)):
        lam = rates[a.slot]
        if rng is not None and rng.random() < 1.0 - _m.exp(-lam * dt):
            ahead = 1.0
            if a.gripOffset is not None and rb.heldV is not None:
                ahead = a.gripOffset[0] * rb.heldV[0] + a.gripOffset[1] * rb.heldV[1]
            a.wrapping, a.gripHold = None, 0.0
            a.setSpeed(0.0)                  # his momentum went into the man he lost
            if ahead <= 0.0:
                a.downFor = GET_UP_SECONDS
            else:
                a.shedding = max(a.shedding, SHED_RECOVERY_SECONDS)
            holders.remove(a)
    if not holders:
        rb.heldV = None
        rb.pileBest, rb.pileStall = None, 0.0
        return None
    if PILE_ENABLED:
        return _drivePile(field, rng, rb, holders, before, dt)
    prev = before.get(carrierSlot, rb.pos)
    vPrev = rb.heldV if rb.heldV is not None else (rb.vxs, rb.vys)
    vStride = ((rb.x - prev[0]) / dt, (rb.y - prev[1]) / dt)
    total = rb.mass + sum(a.gripMass for a in holders)
    load = rb.mass / total
    vx = vPrev[0] + (vStride[0] - vPrev[0]) * load
    vy = vPrev[1] + (vStride[1] - vPrev[1]) * load
    sp = _m.hypot(vx, vy)
    brake = sum(a.gripHold for a in holders) / total * dt
    if sp > 1e-9:
        k = max(0.0, sp - brake) / sp
        vx, vy = vx * k, vy * k
    rb.x, rb.y = prev[0] + vx * dt, prev[1] + vy * dt
    rb.vxs, rb.vys = vx, vy
    rb.vx, rb.vy = vx * dt, vy * dt
    rb.currentSpeed = _m.hypot(vx, vy)
    rb.heldV = (vx, vy)
    for a in holders:
        a.x, a.y = rb.x + a.gripOffset[0], rb.y + a.gripOffset[1]
        a.vxs, a.vys, a.currentSpeed = vx, vy, rb.currentSpeed
    if rb.currentSpeed < TACKLE_DOWN_SPEED:
        first = holders[0]
        _bringDown(field, first, rb)
        return first.slot
    # ⚠️ HE HAS TO KEEP HIS FEET, NOT ONLY HIS SPEED. A held man goes down when his momentum is
    # spent OR when the weight on him takes his legs -- and the second is how most tackles end.
    # Speed alone let a back whose legs matched a weak grip run on at 6.6 yd/s with a corner
    # hanging off him until the grip gave out, and a quarter of all wraps neither broke nor
    # finished. It is the grip contest's other face, at the same rate: the grip fails at
    # `fight / hold`, he falls at `hold / balance`, so at parity either is as likely.
    lam = GRIP_BREAK_RATE * sum(a.gripHold for a in holders) / max(1e-6, carrierBalance(rb))
    if rng is not None and rng.random() < 1.0 - _m.exp(-lam * dt):
        first = holders[0]
        _bringDown(field, first, rb)
        return first.slot
    return None


# ⚠️ A MOVE BUYS MOMENTUM, NOT YARDS, AND GRANTING YARDS TELEPORTED HIM. `gain` used to be a
# distance added straight to `rb.x` -- a hurdle was two to five yards applied in an instant, on
# top of whatever he had already travelled that slice -- so a carrier could cover five yards in
# a 0.25s step against a kinematic ceiling of 2.4. Reported from the viewer as the back
# jumping downfield mid-play, and it is the source of the p99 +3.20 / max +6.28 per-slice steps
# recorded in the handoff as unexplained.
#
# ⚠️ AND IT WAS DOUBLE-COUNTING THE REWARD. The prize for beating a tackler is NOT BEING
# TACKLED; the yards come from continuing to run, which the movement model already produces.
# Paying yards on top charged the defence twice for one lost rep.
#
# ⚠️ SO IT IS A BURST THROUGH CONTACT. He keeps his feet and powers on rather than being slowed
# to a stop -- a multiplier on his current speed, capped at what he can actually run, which the
# timestep then turns into distance like everything else. A move can no longer produce a
# displacement the clock does not allow.
CARRIER_MOVES = {
    'stiff arm': {'attrs': ('power',),            'burst': (1.10, 1.25), 'risk': 0.6},
    'spin':      {'attrs': ('agility',),          'burst': (1.10, 1.35), 'risk': 0.9},
    'hurdle':    {'attrs': ('agility', 'speed'),  'burst': (1.20, 1.50), 'risk': 1.5},
    # ⚠️ A JUKE COSTS SPEED; IT BUYS A MISS. The others keep his feet through contact; a juke is a
    # hard cut at the last moment that leaves the tackler lunging at air -- so he comes out of it
    # slower, and the tackler has to gather himself (`contestCarrier`).
    'juke':      {'attrs': ('agility', 'vision'), 'burst': (0.75, 0.92), 'risk': 1.0},
}
# ⚠️ WHICH MOVE IS THE TACKLE HE IS LOOKING AT (owner, 2026-09-24: *"are runners using any moves
# like stiff arms, spin moves, cut backs, hurdles"*). A runner always used the move his best
# attribute suited, whatever the tackler was doing -- a given back threw the same move every time.
# The situation picks the candidates and his attributes pick among them: a man diving at his legs
# is hurdled; one arriving from the side is stiff-armed; one meeting him front-on is spun off or,
# squared up in space, juked.
MOVE_FITS = {
    'hurdle':    lambda lev, dive: dive,
    'stiff arm': lambda lev, dive: not dive and 0.25 <= lev <= 0.75,
    'spin':      lambda lev, dive: not dive and lev >= 0.5,
    'juke':      lambda lev, dive: not dive and lev >= 0.75,
}
MOVE_BASE_CHANCE = 0.05
MOVE_FLAIR_K = 0.18
MOVE_BASE_SUCCESS = 0.42
MOVE_SWING = 0.0115
MOVE_DEF_TACKLING_W = 0.6
MOVE_DEF_DISCIPLINE_W = 0.4
MOVE_DISCIPLINE_RISK_K = 0.06


def electMove(carrier, defender, rng, lev=None, dive=False):
    """Which move he tries and whether it lands, or `(None, 0.0)`.

    ⚠️ WILLINGNESS, ABILITY AND RISK ARE THREE DIFFERENT THINGS. Flair (creativity plus
    xFactor) decides whether he TRIES; the move's own attribute decides whether it WORKS;
    a disciplined defender resists in proportion to how audacious it was. Flair deliberately
    never touches whether it works -- that would make it a yardage buff, not a personality.
    """
    flair = flairOf(carrier)
    if rng.random() >= MOVE_BASE_CHANCE + MOVE_FLAIR_K * flair:
        return (None, 0.0)
    best, bestVal = None, -1e9
    for name, spec in CARRIER_MOVES.items():
        if lev is not None and not MOVE_FITS[name](lev, dive):
            continue                          # not a move for the tackle he is looking at
        val = sum(float(getattr(carrier, at, 80.0)) for at in spec['attrs']) / len(spec['attrs'])
        if val > bestVal:
            best, bestVal = name, val
    if best is None:
        return (None, 0.0)                    # from behind: there is nothing to do but run
    spec = CARRIER_MOVES[best]
    resist = defender.tackling * MOVE_DEF_TACKLING_W + defender.discipline * MOVE_DEF_DISCIPLINE_W
    extra = ((defender.discipline - 80.0) / 20.0) * MOVE_DISCIPLINE_RISK_K * spec['risk']
    hit = max(0.12, min(0.88, MOVE_BASE_SUCCESS + (bestVal - resist) * MOVE_SWING - extra))
    if rng.random() >= hit:
        return (None, 0.0)
    lo, hi = spec['burst']
    return (best, lo + rng.random() * (hi - lo))



# ── the run ─────────────────────────────────────────────────────────────────
# ⚠️ A RUN BLOCK IS NOT A PASS BLOCK WITH A DIFFERENT TARGET. Pass protection is a SHIELD:
# stay between your man and the passer, never cross the line, and winning means nothing
# happened. Run blocking is DISPLACEMENT: you drive your man off a spot, and the yards come
# from where he is no longer standing. Modelling a run with `PassBlock` would make a great
# line and a poor one produce the same hole, because holding your ground is a pass-blocking
# win and a run-blocking failure.
#
# ⚠️ AND THE GAPS ARE WHERE THE LINEMEN ARE NOT. The offense aligns at y = -4.5, -2.2, 0,
# 2.2, 4.5, so the free ground is between them and outside the tackles.
#
# ⚠️ THIS COMMENT DESCRIBED A FRONT THAT STOPPED EXISTING IN 2026-09-08 AND WAS RIGHT ANYWAY.
# It read "the four down linemen at -3.5, -1.2, 1.2, 3.5 -- so the front is aligned IN the
# interior gaps by construction". The five-man head-up front replaced that and put every
# lineman on a BLOCKER instead of in a gap, so nobody started in the gap he was assigned to and
# every one of them opened the play running sideways. `DEFENSE_ALIGNMENT` is built from these
# gap centres now, so the claim is true again and cannot go stale: the alignment IS the gap.
GAPS = {
    'D-left':  -7.5 * LINE_SPLIT,
    'C-left':  -3.35 * LINE_SPLIT,
    'B-left':  -1.10 * LINE_SPLIT,
    'B-right':  1.10 * LINE_SPLIT,
    'C-right':  3.35 * LINE_SPLIT,
    'D-right':  7.5 * LINE_SPLIT,
}
GAP_ORDER = ('D-left', 'C-left', 'B-left', 'B-right', 'C-right', 'D-right')
GAP_WIDTH = 1.6 * LINE_SPLIT     # how close a defender has to be to be IN the gap
GAP_READ_SECONDS = 0.75          # how long the back reads the line after the mesh before he commits
RUN_AIM_DEPTH = 12.0             # he runs THROUGH the hole, not to it
MESH_DEPTH = 4.0                 # how far behind the line the handoff happens
MESH_SECONDS = 0.75              # play clock at which the back reaches the mesh
# ⚠️ THE BALL STARTS IN THE QUARTERBACK'S HANDS ON A RUN TOO (owner, 2026-09-23, from the viewer:
# *"the RB starts with the ball. the QB doesnt drop back to hand the ball off"*). The back was
# handed possession at the play call, so for the whole mesh the quarterback was a spectator and
# the back ran to the mesh point already holding it. The exchange is now a physical event: the
# quarterback steps to the back's mesh point, and the ball changes hands when the two are within
# arm's reach (`FieldState._exchange`).
HANDOFF_REACH = 1.0              # yards: close enough to put the ball in his gut
HANDOFF_SIDE = 0.7               # the QB stands this far off the back's path, away from the hole
HANDOFF_ABORT_SECONDS = 1.0      # past the mesh with the ball still his, the QB keeps it and runs
# ⚠️ A SWEEP IS A TOSS (owner, 2026-10-03: *"let's do the toss sweep"*; `bdb2019_end_run_path.py`). The sweep was handed
# off at the inside run's mesh, so the back took the ball nearly standing -- 1.0 yard wide at 0.75 s, moving across at
# 2.4 yd/s, where the NFL back has it 2.7 wide running across at 4.8 -- and he never made up the width (he crossed the line
# 9.3 out against 13.2). Moving the exchange did not help: he still paced himself into it (`SWEEP_QB_OPENS`). On a toss
# the back runs his flat path to the edge from the snap and the quarterback pitches the ball to where he will be, so he
# has it at full stride. The pitch is a ball in the air (`FieldState._toss`): leading him by its flight, a little off by
# the quarterback's accuracy, caught if it comes down within his reach, and on the ground -- a live ball -- if it does
# not or if he drops it. The times and the pace of the pitch are designed, not measured.
SWEEP_TOSS = True
TOSS_AT = 0.35                   # seconds after the snap the quarterback has it turned and pitches
TOSS_SPEED = 9.0                 # yd/s: a soft pitch, not a throw
TOSS_Z = 1.1                     # it arrives about chest high
TOSS_RELEASE_Z = 1.0             # ...from about the quarterback's waist
TOSS_MISS = (0.6, 0.15)          # yards off where he meant it, sd: at accuracy 60, and at 100
TOSS_DROP = (0.04, 0.005)        # chance he drops a ball he can reach: at hands 60, and at 100
SWEEP_TURN_FROM_LINE = 1.0       # the turn up the field happens about a yard behind the line (`SWEEP_AIM_DEPTH`)
SWEEP_EDGE_SECOND_LEVEL = 5.0    # yards past the turn the corner reaches: the linebackers' depth (`DEFENSE_ALIGNMENT`)
# ⚠️ OFF (2026-09-26). Gap fits are what make a counter's fake bite -- with them a backer's fit moves
# toward the fake flow on 0.96 of every counter against zero on power -- but in this engine a backer
# who fills at the line is blocked by the climbing linemen and never sheds, so the run defense falls
# apart: 2.75 ypc shadowing the ball (`LastLine`), ~5.0 with gap fits, against a real ~4.3. The
# shedding and scraping over the top that real backers do is the missing half; until it exists,
# `LastLine` stays the run job.
LB_GAP_FITS = True
LB_SHED_ENABLED = True           # a backer works round his blocker on the ball side (FitGap)
FLOW_OVERRUN = True              # with the trait: a reckless backer the flow comes at overruns his gap
FLOW_COMMIT_BY_TRAIT = False     # how far a backer chases the flow is his own discipline (FitGap._fit; OFF, see there)
COUNTER_TACKLE_PULLS = False      # the counter trey: the backside tackle pulls and wraps too
# ⚠️ A SWEEP IS PIN AND PULL (owner, 2026-10-04: *"yes build the pin and pull"*). The line reached in place on a sweep,
# the wing and tight end engaged at once, and nobody went with the ball -- so the back had nobody to run behind, a
# patient back had nobody to wait for (`CARRIER_READING_PACE`), and from the gun the linebackers beat him to the edge
# unescorted. On a real toss the play-side guard pulls and leads to the corner, and the tackle beside him pulls too
# when there is a tight end or wing outside him to pin the end; whoever is left on the line blocks toward the play
# side so the men the pullers left are somebody's (`sweepPullPlan`, scheme 'pin' in `_pairTheLine`).
# ⚠️ OFF FOR OUTSIDE ZONE (owner, 2026-10-04: *"make the line flow with the play like outside zone"*; `SWEEP_OUTSIDE_ZONE`).
SWEEP_PIN_AND_PULL = False
# ⚠️ A SWEEP IS OUTSIDE ZONE: THE WHOLE LINE FLOWS WITH THE PLAY (`bdb2019_line_flow.py`). On NFL end runs every lineman moves
# toward the play at ~2.5-3 yd/s, a yard off the line -- play-side tackle 1.5 / 4.0 / 5.4 yards across at 1.0 / 2.0 / 2.5 s,
# the backside men MORE (6.4-6.7 by 2.5 s, cutting off the pursuit) -- so the back turns up into a crowd of blocks (three
# or four within six yards, `bdb2019_turn.py`). Pin and pull sent two men and left the rest blocking down; plain zone
# barely moved and its backside did not move at all. On a sweep each lineman flows with the ball while he has nobody
# (keeping his place in the line relative to it, as the front does, `FillGap._flow`) and, once on a man, runs him the way
# the play is going ("take him where he wants to go") instead of driving him back inside; the back cuts off it.
SWEEP_OUTSIDE_ZONE = True
# ⚠️ A PULLER BLOCKS A MAN, HE DOES NOT ESCORT THE BALL (owner, 2026-10-04, Film Room: *"the pullers dont really seem to
# do anything"*). Once round the pin he became a lead blocker, whose man on a sweep is somebody already near the ball,
# so with the ball deep and inside he escorted it: 128 of 190 never blocked (`puller_traffic.py`). His man is the
# nearest free defender on the play side at or above the linebackers' depth -- the end or force, or the linebacker
# scraping over the top -- and two pullers never take the same man.
SWEEP_PULLER_ATTACKS = False   # measured worse with the timed pitch: 147 of 190 never blocked
# ⚠️ THE BACK RUNS ON HIS PULLER'S HIP (owner, 2026-10-04: *"yes build it"*). Pullers did nothing because the back ran
# away from them: 128 of 190 never blocked anybody, the rest blocked at 1.94 s with the back already past them 53 times
# in 62 (`puller_traffic.py`), and five rules for the puller himself changed nothing -- a lineman cannot catch a
# linebacker flowing at the back's sprint. The NFL back is level with his pullers at 1.5 s (`bdb2019_pullers.py`); a
# pin-and-pull toss is designed for him to stay on the puller's hip until the block is made. So every back does that
# while a puller is still free in front of him. Who he is decides when he leaves: a patient back (discipline over flair)
# stays until his puller is on a man and then cuts off the block; an impatient one breaks off the moment he has the
# corner (`edgeIsWon`).
# ⚠️ OFF (owner, Film Room 2026-10-04: the runner *"seems very hesitant"* on stuffs and short gains). Built when the back had
# the pitch too early and outran his pullers; with the pitch timed (`offenseJob`) and the pullers running through their
# turn, it only held him at a lineman's ~4 yd/s for a third of his steps behind the line. 300 sweeps on / off: 4.51 / 5.59
# ypc, stuffed 32.0% / 22.7% (NFL 21.9), oob 13.7% / 17.7% (20.3); pullers block more without it (guard 50 -> 67 of 100).
# NFL backs are level with their pullers at 1.5 s and past them at 2.0 at ~6.4 yd/s against 4.3 -- not on their pace.
SWEEP_FOLLOWS_PULLER = False
# ⚠️ PATIENCE ENDS WHEN A MAN COMES FREE (owner, Film Room 2026-10-04: *"on alot of the sweep stuffs and short gains the runner
# seems very hesitant ... that often leads them to allow defenders to get to them through the line"*). Waiting on a puller's
# hip or reading at the speed of the play is right while the blocks are forming; it is wrong with an unblocked defender
# closing who will be on him before he can make a move -- his reaction plus a sidestep out of that man's reach on his grip
# (`CarryTheBall._comingFree`). Then he stops waiting and goes. Measured before: a third of his backfield steps paced on the
# hip at ~4 yd/s, on stuffs and long runs alike.
# ⚠️ OFF, MEASURED NO HELP: with the hip on, stuffed 32.0% -> 38.0%; with it off, 5.59 -> 5.96 ypc, stuffed 22.7% -> 24.0%.
PATIENCE_ENDS_ON_A_FREE_MAN = False
HIP_CLOSING_RATE = 2.0           # yd/s he gives up per yard he has run past the hip, so he settles back onto it
COUNTER_FULLBACK_FLOWS = False    # see offenseJob: measured, it cost the counter its lead blocker
FIT_TACKLE_RANGE = 3.0           # yards: close enough that he stops holding his gap and goes for the ball
FLOW_READ_SPEED = 1.0            # yd/s of backfield lateral motion that reads as flow
# ⚠️ A LINEBACKER SCRAPES WITH THE BALL, HE DOES NOT WAIT AT ONE GAP FOR IT (owner, 2026-10-03: *"yes start with the
# linebackers"*; `bdb2019_sweep_flow.py`). NFL linebackers on an end run are moving toward its sideline at 3.1 yd/s AT THE
# HANDOFF and 4.0 by two seconds; ours were at 0.0, reaching 3 only after 1.5 s. His fit shifted ONE gap, once, and he
# attacked downhill to it -- so on a sweep he arrived at a gap the ball had left, nothing raced the back to the corner,
# and the back turned up into open field. Now, while the ball is behind the line and going ACROSS, his gap goes with
# it: he keeps the place in the front he had when he read it (his gap's offset from the ball), leads the ball by
# `FLOW_LEAD` seconds, and holds his depth rather than charging the line (`FLOW_DOWNHILL` a step at most). Once the ball
# turns up or reaches the line, he fits and pursues as before. An inside run is not going across, so nothing changes.
FLOW_FIT_TRACKS_BALL = True
READ_SHUFFLES_WITH_FLOW = True    # ...and while he reads, he shuffles with the backfield's flow (`ReadStance.flows`)
FLOW_LEAD = 0.5                  # seconds of the ball's lateral run he leads it by (designed)
FLOW_DOWNHILL = 1.0              # yards per look he gives up toward the line while he flows (designed)
FLOW_HOLD_DEPTH = 1.0            # ...and never nearer the line than this while the ball is still across
DL_FLOWS_WITH_THE_BALL = True    # the down linemen's gaps go with a ball going across too (`FillGap._flow`)
HINGE_REACH = 2.5                # how far along the line a backside end can hinge on a man
PULL_DEPTH = 1.5                 # a pulling lineman runs this far behind the line, clear of his own men's heels
PULL_TURN_WIDTH = 1.0            # ...until he is this close to the hole, then turns up
PULL_RUNS_THROUGH = True         # ...keeping his speed through the turn (`LeadBlock.arrive`)
PULL_TURNS_UP = True             # ...and up the alley when nobody has shown yet (`LeadBlock.target`)
PULL_CLEARS_THE_LINE = True      # ...and on a sweep a body behind the bodies in his way (`LeadBlock._pullDepth`)
PULL_TURN_LEADS = True           # ...and he starts his turn early by his momentum's drift (`LeadBlock.target`)
HANDOFF_FAKE_DEPTH = 5.0         # after the exchange he carries out the fake, retreating to here
# ⚠️ RE-DERIVED AT THREE SLICES. The multiplier is not "how gathered is he" but "how gathered
# given how fast he can get going again", and finer sampling costs him ground while
# re-accelerating -- so the same number is a stiffer penalty than it was tuned to be.
# ⚠️ `MESH_SPEED_KEPT` IS DELETED. It multiplied 57% off the carrier's speed at the handoff --
# measured, he crossed the line at 2.0s at **22% of his top speed** against a real 1.3-1.8s at
# 80-90%, and it was worth about three yards of ypc. It stood in for a real constraint (he cannot
# reach the mesh before the quarterback does), and that constraint is a DEADLINE: it belongs in
# `CarryTheBall.pace`, not in a multiplier applied after the fact. ⚠️ The fitter wanted 0.949 for
# it -- essentially no loss -- against a 0.433 chosen by hand. That disagreement was the tell.
RUN_THROUGH_YARDS = 3.0          # past the line of scrimmage counts as through it

# ⚠️ THE OFFENSE HAD ONE ALIGNMENT FOR EVERY PLAY IN FOOTBALL (owner, 2026-09-03: "maybe we
# can have a formation that uses the TE as a lead blocker on up the middle runs"). A tight
# end attached at y=-6.0 is nine yards from a linebacker aligned at (+4.5, +2.0), and a carry
# is decided 1.5 seconds after the snap -- so on an inside run he could not arrive, whatever
# he was assigned to do. He is now offset into the backfield ahead of the ball and leads
# through the hole, which is what a lead blocker IS and is the reason the position exists.
#
# ⚠️ EVERY RUN, NOT JUST INSIDE ONES -- because production already decided this and the new
# model decided it again by not asking, which is this engine's standing fault. `Play.runPlay`
# takes `blocker = self.offense.rosterDict['te']` UNCONDITIONALLY on every carry and feeds his
# blocking into `linePower` at 0.7 of 2.7, so the tight end is the runner's lead blocker in
# the live game whatever direction the play goes. A first pass here restricted it to inside
# gaps on the reasoning that he is a kick-out man on the edge; that is a real football
# distinction, but it is not the one the sim has been making, and inventing a second answer is
# how the two engines diverge.
#
# ⚠️ IT DOES NOT TELEGRAPH, AND ON A REAL FIELD IT WOULD. A defense reads formation and this
# one cannot, so the offense gets the alignment without paying the tell. That is a known
# simplification, not an oversight -- if the defense ever reads formation, this is the first
# thing it should read.
LEAD_BACK_DEPTH = 2.2            # how far behind the line he sets, ahead of the carrier
# ⚠️ AN I TAILBACK STANDS DEEP SO THE MESH CAN BE (owner, 2026-09-23: *"lets see what it looks
# like with a deeper handoff"*). At 4.5 the back was barely behind a mesh 2.2 off the ball, which
# left the quarterback a half-yard step to make the exchange.
I_BACK_DEPTH = 6.5
# ⚠️ WHERE THE QUARTERBACK AND THE BACK START IS THE FORMATION (owner, 2026-09-23: *"there should be
# multiple formations where the RB lines up, including shotgun"*). The mesh is derived from these
# two spots (`meshFor`), so a new backfield needs spots, not a new handoff.
PISTOL_QB_DEPTH = 4.0            # the pistol: QB short of shotgun depth, back straight behind him
PISTOL_BACK_DEPTH = 7.0
GUN_QB_DEPTH = 5.0               # shotgun: the QB takes the snap at depth
GUN_BACK_OFFSET = 1.5            # ...with the back BESIDE him, not behind
GUN_MESH_AHEAD = 0.6             # the back crosses the QB's face this far in front of him
# ⚠️ ON A SWEEP THE BALL IS GIVEN ON THE WAY TO THE EDGE (2026-10-03, `bdb2019_end_run_path.py`). The sweep met at the
# inside run's mesh -- a quarter of the way to the hole, a yard outside the ball at 0.75 s -- and the back left it nearly
# standing: half a second later he was 2.0 yards wide where the NFL back is 5.2, and the deficit never closed (he
# crossed the line 9.3 out against 13.2; depth matched the NFL's the whole way). The NFL back takes it 2.7 yards wide at
# 1.3 s, already running across. The quarterback opens to the play side and gives it out there, so the back is on his
# path to the edge when he has it; the later exchange falls out of the quarterback's walk (`meshAt`). Designed.
SWEEP_QB_OPENS = 0.0              # yards the quarterback opens toward the play side to give a sweep (0 = off)
# ⚠️ OFF, MEASURED WORSE (400 sweeps): at 2.0 the exchange came 2.2 wide at 0.88 s, but he still left it nearly standing
# (+1.6 yards in the next half second, the NFL's +2.5) and the extra time let the flowing linebackers arrive: 4.36 ->
# 3.18 ypc, out of bounds 7.0 -> 1.2%. The width is not WHERE he takes it, it is the speed he takes it at.
LEAD_BACK_GAP_SHARE = 0.5        # how far toward the hole he offsets before the snap



GAP_INTEGRITY_WIDTH = 3.4        # how far off his lane the ball can be before he leaves it
GAP_INTEGRITY_SPENT = 1.5        # ...and how far past him it has to get before holding is moot


def frontHasReadTheBall(a, field) -> bool:
    """Has a down lineman found the ball yet?

    ⚠️ THIS IS THE FRONT'S ONLY REACTION, AND IT USED TO BE THE WRONG ONE (owner, 2026-09-19:
    *"the line shouldnt have a reaction delay, their goal is to penetrate the backfield on every
    play, they just shouldnt immediately know where the ball is going, that knowledge is the
    reaction delay"*). `SIMPLE_REACTION_SHARE` delayed a lineman's MOVEMENT and then handed him
    `carrier.x` on the very first slice -- so he was slow off the ball and omniscient once he
    moved, which is backwards on both halves. Getting off the ball needs no diagnosis; finding
    the ball is the choice reaction, so it gets the FULL `reactionOf`, not half of it.

    ⚠️ IT IS ALSO WHAT MAKES HIM PENETRATE. Before the read his aiming point is a fixed spot
    `PENETRATION_DEPTH` into the backfield, which is far enough away that the braking law never
    engages; aiming at `carrier.x` gave him a target that RETREATS toward the line as the back
    approaches it, so the closer the ball got the less he drove. Measured, a blocker covered
    ~3x the ground a lineman did before they met, at every alignment depth tried.
    """
    return float(getattr(field, 'clock', 0.0)) >= reactionOf(float(getattr(a, 'instinct', 80.0)))


@dataclass
class FillGap(Objective):
    """Attack the gap in front of you and hold it.

    ⚠️ THE FRONT DOES NOT CHASE THE BALL. Giving every defender `PursueBall` on a run sends
    all nine at the carrier's current spot -- measured, the entire defense converged inside
    a yard of each other at y=+7.4 while the offensive line followed them there, which is a
    stampede, not a front. A down lineman's job is the gap he lines up in; the ball comes to
    him. Only the second level and the perimeter flow.
    """
    laneY: Optional[float] = None
    flowOffset: Optional[float] = None   # his lane's place relative to the ball when it started across (`DL_FLOWS_WITH_THE_BALL`)

    def intent(self, a, field) -> str:
        if a.engagedWith:
            return 'engaged'
        return 'shed' if a.shedding > 0.0 else 'fill'

    def _flow(self, a, field):
        """⚠️ THE FRONT FLOWS WITH A BALL GOING ACROSS (owner, 2026-10-04: *"make the line flow with the play like outside
        zone"*; `bdb2019_sweep_flow.py`). NFL down linemen move toward an end run's sideline at 2.4 yd/s at the handoff and
        3.5 by two seconds; ours at 0.0-0.5, each holding the gap he lined up in while the ball went round him -- and with
        nothing in front of it moving, the offensive line had nothing to flow with. Once he has found the ball (his read,
        `frontHasReadTheBall`) and it is going across behind the line, his gap goes with it: he keeps his place in the
        front relative to the ball, leading it as the linebackers do (`FLOW_LEAD`). An inside run is not going across."""
        if not DL_FLOWS_WITH_THE_BALL or not frontHasReadTheBall(a, field):
            return
        c = field.ballCarrier
        key = field.get('rb') if c == 'qb' and field.get('rb') is not None else (field.get(c) if c else None)
        if key is None or getattr(key, 'side', OFFENSE) != OFFENSE or key.x >= field.los - 0.5:
            return
        vy = getattr(key, 'vys', 0.0)
        if abs(vy) < FLOW_READ_SPEED or abs(getattr(key, 'vxs', 0.0)) >= abs(vy):
            return
        if self.flowOffset is None:
            self.flowOffset = (self.laneY if self.laneY is not None else a.y) - key.y
        self.laneY = key.y + vy * FLOW_LEAD + self.flowOffset

    def target(self, a, field, at):
        # ⚠️ A DEFENDER WHO IS BLOCKED HOLDS HIS GAP; ONE WHO IS FREE IS IN THE BACKFIELD.
        # Holding the same spot either way means beating a block buys nothing and no carry
        # can ever lose yardage -- measured, stuffs sat at exactly 0.0% because the front
        # never crossed the line of scrimmage whatever happened to it, so the worst possible
        # carry was still a one-yard gain. Penetration IS the stuff.
        self._flow(a, field)
        if a.engagedWith is not None and not BLOCK_AS_IMPEDIMENT:
            return (field.los + 1.5, a.y)
        if a.engagedWith is not None:
            # ⚠️ HE IS BLOCKED, NOT PARKED. This used to hold his OWN lateral position
            # (`a.y`), so a blocked lineman aimed at where he already stood and never tried to
            # go anywhere -- reported from the viewer as the defensive end doing nothing on any
            # run play, and measured, he sat at his alignment for five straight ticks while the
            # ball ran past him. Holding a gap means holding it against the BALL, so he works
            # toward the play and the blocker's body is what stops him getting there.
            #
            # ⚠️ THE CONTACT HAS TO DO THE WORK NOW, not the objective. `resolveContact` stops
            # him driving through the man on him, so he leans toward the ball and gets nowhere
            # while the block holds -- which is what a block looks like.
            # ⚠️ HE AIMS AT HIS OBJECTIVE, WHICH IS THE BALL (owner, 2026-09-07). A first
            # pass clamped how far he could lean toward it, which is an artificial limit on
            # what he WANTS -- the block is supposed to be the only thing stopping him, and
            # capping his intent hides whether the impediment is doing any work.
            carrier = field.get(field.ballCarrier) if field.ballCarrier else None
            if carrier is None or not frontHasReadTheBall(a, field):
                return (field.los - PENETRATION_DEPTH,
                        self.laneY if self.laneY is not None else a.y)
            # ⚠️ HE HOLDS HIS GAP WHILE HE IS BLOCKED; HE DOES NOT LEAN AT THE BALL. Aiming at the
            # carrier's exact coordinates made every engaged lineman slide diagonally toward the
            # back from the first tick -- measured, the front's aiming point sat **0.43 yards**
            # from the runner's y and **1.95 yards off its own gap**. Reported from the viewer
            # (owner, 2026-09-18): *"the d-line is always moving in the direction of the running
            # back from tick 1. so instead of attacking the LOS, they are moving diagonally in the
            # direction of the runner. this seems like omnipotence."* It is: a blocked lineman
            # cannot see where the ball is, and this class's own docstring says so -- *"a down
            # lineman's job is the gap he lines up in; the ball comes to him."*
            #
            # ⚠️ AND IT WAS MOST OF THE LEFT/RIGHT ASYMMETRY. With the front sliding at the back,
            # runs right gained 5.04 against 3.24 left; holding the gap makes it 3.41 against
            # 3.70. Measured alongside: stuffs 37.7% -> 23.0% toward a real 18%, and p50 0.2 ->
            # 1.2 toward a real 3.0.
            #
            # ⚠️ THE x IS STILL THE CARRIER'S, which is the half that is right: he penetrates to
            # the depth the ball is at rather than stopping on the line. Only the LATERAL half
            # was clairvoyant.
            return (carrier.x, self.laneY if self.laneY is not None else a.y)
        carrier = field.get(field.ballCarrier) if field.ballCarrier else None
        if carrier is None or not frontHasReadTheBall(a, field):
            return (field.los - PENETRATION_DEPTH,
                    self.laneY if self.laneY is not None else a.y)
        # ⚠️ THE CLASS SAID ONE THING AND DID ANOTHER. Its own docstring is "a down lineman's
        # job is the gap he lines up in; the ball comes to him" -- and a free lineman ran
        # straight at the carrier, which is the stampede the class exists to prevent. Whether
        # he holds is now a DECISION, and it is the one virtue a defensive lineman actually has.
        if self.desire(a, field) == 'gap':
            return (carrier.x, self.laneY if self.laneY is not None else a.y)
        return (carrier.x, carrier.y)

    def desire(self, a, pic) -> str:
        """Hold the gap, or go and get him.

        ⚠️ BOTH ARE WRONG SOMETIMES, WHICH IS WHAT MAKES IT A DECISION -- and the cutback is
        what gives it teeth. Holding when the ball has genuinely gone elsewhere takes him out
        of the play; chasing VACATES the lane he was standing in, which is now a real cost
        rather than a theoretical one, because a back who sees more daylight on the backside
        will take it.
        """
        d = max(0.0, min(1.0, (float(getattr(a, 'discipline', 80.0)) - 60.0) / 40.0))
        carrier = pic.carrier() if hasattr(pic, 'carrier') else None
        if carrier is None or not frontHasReadTheBall(a, pic):
            return 'gap'
        # once the ball has clearly committed past him, gap integrity is spent and he chases
        if carrier.x > a.x + GAP_INTEGRITY_SPENT:
            return 'ball'
        wide = abs(carrier.y - (self.laneY if self.laneY is not None else a.y))
        return 'gap' if wide <= GAP_INTEGRITY_WIDTH * (0.4 + 1.2 * d) else 'ball'


@dataclass
class FitGap(FillGap):
    """A linebacker's run fit: his gap, adjusted once by the backfield's flow, filled downhill.

    ⚠️ THE SECOND LEVEL SHADOWED THE BALL, SO THERE WAS NOTHING FOR A FAKE TO MOVE (2026-09-26).
    `LastLine` held a depth, tracked the carrier laterally and attacked when he came close -- it never
    committed to anything, which is why a counter's jab bought nothing: measured, counters reached
    the line 0.3s later than the same play run straight and met the linebackers unblocked and
    waiting (the `lb` free beside him on 156 of 813). A real backer READS FLOW: flow to his gap, he
    fills it; flow away, he scrapes one gap toward it. On a normal run that is the playside backer in
    the hole and the backside one on the cutback; on a counter it is the whole trick.
    """
    home: str = ''
    fitted: bool = False
    offset: Optional[float] = None   # his gap's place relative to the ball when he read it (`FLOW_FIT_TRACKS_BALL`)

    def _fit(self, a, field):
        if self.fitted or not self.home:
            return
        self.fitted = True
        # the backfield's flow as he sees it: the ball if the back has it, else the back himself
        c = getattr(field, 'ballCarrier', None)
        who = c if c and c != 'qb' else 'rb'
        back = field.get(who)
        if back is None:
            return
        vy = getattr(back, 'vys', 0.0)
        if abs(vy) < FLOW_READ_SPEED:
            return
        flow = 1.0 if vy > 0 else -1.0
        mine = frontGapY(self.home)
        # ⚠️ HOW HARD HE COMMITS TO THE FLOW IS HIS OWN CALL, AND IT IS OFF (owner, 2026-09-26:
        # *"linebackers commit harder to flow"*; `FLOW_COMMIT_BY_TRAIT`). A reckless backer
        # (`recklessOf`) facing flow away goes OVER THE TOP -- to the first gap past the ball -- and
        # facing flow toward him overruns one gap (`FLOW_OVERRUN`). ⚠️ NOT "ONE MORE GAP": on a
        # counter a play-side backer stepping two gaps toward the fake is still on the play side of
        # the ball, i.e. deeper in the lane the counter crosses, so the harder he "bit" the better he
        # defended it (measured counters 3.17 -> 2.38). ⚠️ OVER THE TOP DOES NOT PAY EITHER, and the
        # reason is the counter, not the backer: the back drifts on to the fake side after the
        # handoff (19% of counters die behind the line there, 1% of power) and the pulling guard
        # blocks nobody on 67% of them, first contact 2.47s against the back at the line at 2.1s. So
        # a backer who bites meets the ball where it actually is. Measured on 6000 paired carries:
        # counter 3.17 -> 2.76, draw 3.50 -> 3.61, sweep 3.08 -> 3.59, power flat. Revisit once the
        # counter gets its lead blocker to the hole first.
        chase = recklessOf(a)
        extra = 0
        if FLOW_COMMIT_BY_TRAIT:
            real = getattr(field, 'field', field)
            rng = sideRandom(real, a.slot, 'flow')
            extra = 1 if (rng.random() < chase if rng is not None else chase > 0.5) else 0
        step = 1 if flow > 0 else -1
        i = FRONT_GAP_LADDER.index(self.home)
        last = len(FRONT_GAP_LADDER) - 1
        if (mine - back.y) * flow < 0.0:                  # his gap is behind the flow: scrape
            i += step
            if extra:                                     # over the top: the first gap past the ball
                while 0 <= i <= last and (frontGapY(FRONT_GAP_LADDER[i]) - back.y) * flow <= 0.0:
                    i += step
        elif FLOW_OVERRUN:                                # the flow is coming to him
            i += step * extra
        i = max(0, min(last, i))
        self.laneY = frontGapY(FRONT_GAP_LADDER[i])

    def desire(self, a, pic) -> str:
        """Hold the gap while the ball is in the backfield; once it has chosen a hole, go get it.

        ⚠️ `FillGap`'s rule held a lineman in his lane whenever the ball was within ~3.4 yards of it
        -- right for a man in a block, and for a free linebacker it meant standing three yards from
        the carrier waiting for him to pass (measured 5.0 ypc and sweeps at 5.7). His gap matters
        while the ball could still go anywhere; at the line the back has picked his hole.
        """
        c = pic.carrier() if hasattr(pic, 'carrier') else None
        if c is None:
            return 'gap'
        if c.x >= pic.los - 0.5 or _field.distance(a.pos, c.pos) <= FIT_TACKLE_RANGE:
            return 'ball'
        return FillGap.desire(self, a, pic)

    def target(self, a, field, at):
        """Fill the gap AT THE LINE and chase with an angle.

        ⚠️ NOT FILLGAP'S TARGETS, WHICH ARE A LINEMAN'S (measured: runs 2.75 -> 5.58 ypc when a
        backer used them). A down lineman penetrates -- before his read he aims five yards into the
        backfield -- and once he chases, he runs at the carrier's current spot. A linebacker who does
        that overruns the play through his gap and then trails a back he cannot catch. He meets the
        ball at the line of scrimmage in his gap, and pursues with the same intercept `LastLine`
        takes.
        """
        self._fit(a, field)
        c = field.ballCarrier
        carrier = field.get(c) if c else None
        if carrier is None:
            return (field.los + 0.5, self.laneY)
        # before the handoff the flow is the BACK's, as `_fit` reads it: the quarterback is not going anywhere yet
        key = field.get('rb') if c == 'qb' and field.get('rb') is not None else carrier
        if (FLOW_FIT_TRACKS_BALL and self.laneY is not None and key.side == OFFENSE
                and key.x < field.los - 0.5):
            if self.offset is None:
                self.offset = self.laneY - key.y
            vy = getattr(key, 'vys', 0.0)
            if abs(vy) >= FLOW_READ_SPEED and abs(getattr(key, 'vxs', 0.0)) < abs(vy):
                # the ball is going across: his gap goes with it, and he goes with it at his depth
                off = self.offset
                help_ = PURSUIT_LEVERAGE and outsideHelp(a, field, key)
                flowSgn = 1.0 if vy > 0.0 else -1.0
                if (PURSUIT_LEVERAGE and not help_ and (a.y - key.y) * flowSgn > 0.0
                        and _field.distance(a.pos, key.pos) > FIT_TACKLE_RANGE):
                    # ⚠️ AND WITH NOBODY OUTSIDE HIM HE IS THE FORCE, so he squeezes like one (Film Room 2026-10-04, sweep 63:
                    # *"DL5 should be trying to attack the runner"*): flowing at his depth three yards ahead of the ball,
                    # he let it cut up inside him. He comes at its outside shoulder (`Contain`'s squeeze).
                    px, py = pursuitSpot(a, key, field)
                    lo, hi = sidelines(field)
                    py = flowSgn * max(flowSgn * py, flowSgn * key.y) + flowSgn * CONTAIN_SQUEEZE_SHOULDER
                    return routeAround(a, field, at, (px, max(lo + 0.5, min(hi - 0.5, py))),
                                       ('RunBlock', 'LeadBlock'), lane=key.y) if LB_SHED_ENABLED else (px, py)
                if help_:
                    # ⚠️ INSIDE-OUT WHEN THE OUTSIDE IS HELD (Film Room 2026-10-04, sweep 63: *"DL5 heads straight for the
                    # sideline ahead of the runner and lets the runner cut back"*): keeping his gap's place in the front
                    # put him yards outside the ball; with a man outside it, his lane is the ball's own
                    flow = 1.0 if vy > 0.0 else -1.0
                    off = min(off * flow, 0.0) * flow
                self.laneY = key.y + vy * FLOW_LEAD + off
                if _field.distance(a.pos, key.pos) > FIT_TACKLE_RANGE:
                    goal = (max(field.los + FLOW_HOLD_DEPTH, a.x - FLOW_DOWNHILL), self.laneY)
                    if not LB_SHED_ENABLED:
                        return FillGap.target(self, a, field, at) if a.engagedWith is not None else goal
                    return routeAround(a, field, at, goal, ('RunBlock', 'LeadBlock'), lane=key.y)
        if self.desire(a, field) == 'gap':
            goal = (max(field.los - 0.5, carrier.x), self.laneY)
        else:
            goal = pursuitSpot(a, carrier, field)
        # ⚠️ HE GOES ROUND A BLOCKER ON THE BALL SIDE, AND THAT IS HOW HE SHEDS (2026-09-26). Aimed
        # straight at his gap, an engaged backer pressed INTO the man standing in it for the rest of
        # the play -- a block breaks only while the defender is working past his blocker
        # (`pressingInto`), so he never even got the chance. Unengaged, the same bend is scraping
        # over the top of a climbing lineman instead of running into him.
        if not LB_SHED_ENABLED:
            return FillGap.target(self, a, field, at) if a.engagedWith is not None else goal
        return routeAround(a, field, at, goal, ('RunBlock', 'LeadBlock'), lane=carrier.y)


@dataclass
class RunBlock(Objective):
    """Drive your man off the play-side gap.

    ⚠️ HE AIMS PAST THE DEFENDER, NOT AT HIM. A target ON the man is a stalemate by
    construction -- `moveToward` stops on arrival -- so the block never moves anybody and a
    dominant line reads identically to a beaten one. The aiming point is through him, away
    from the gap the back is running to, which is what a drive block IS.

    ⚠️ AND IT IS TWO PHASES IN THIS ORDER: **SET, THEN STRIKE.** On the approach he shades to the
    gap side of his man (`leverage`), because a press acts only along the line between two bodies
    and that is the only way to end up able to move him AWAY from the hole. Once he is on him, he
    drives. The other order cannot work -- leverage taken after contact measures backwards.

    ⚠️ THIS IS DISPLACEMENT, AND PASS PROTECTION IS NOT (owner, 2026-09-11: *"pass blocking is
    different, its protection, keep them away from the pocket and the QB"*). `PassBlock` stays
    interposition and must not borrow any of this.
    """
    gapY: float = 0.0
    committed: Optional[str] = None
    laneY: Optional[float] = None
    # ⚠️ AN INLINE TIGHT END HAS A MAN, AND IT IS THE END. The line's zone areas pair linemen with
    # the down front, and the end sets off the ball as a second-level reader -- so a tight end
    # left to find somebody himself found nobody on 256 of 453 runs. The league's own position
    # mapping already names his man (`_MARK_BY_DEFENDER`: the end covers the tight end), the
    # same way each receiver stalks his corner (`BASE_STALK`).
    man: Optional[str] = None
    # ⚠️ 'gap' IS A DOWN-BLOCKING SCHEME (the counter): the line blocks toward the BACKSIDE so the
    # man over a pulling guard is somebody's. 'zone' is the default and blocks the play-side area.
    scheme: str = 'zone'

    def intent(self, a, field) -> str:
        if a.engagedWith:
            return 'drive'
        return 'climb' if unclaimedThreat(field, a) is not None else 'fire'

    flowOffset: Optional[float] = None   # his lane's place relative to the ball (`SWEEP_OUTSIDE_ZONE`)

    def _flow(self, a, field):
        """His lane goes with a ball going across behind the line, as the front's does (`FillGap._flow`)."""
        c = field.ballCarrier
        key = field.get('rb') if c in (None, 'qb') and field.get('rb') is not None else (field.get(c) if c else None)
        if key is None or key.x >= field.los - 0.5:
            return
        vy = getattr(key, 'vys', 0.0)
        if abs(vy) < FLOW_READ_SPEED or abs(getattr(key, 'vxs', 0.0)) >= abs(vy):
            return
        if self.flowOffset is None:
            self.flowOffset = (self.laneY if self.laneY is not None else a.y) - key.y
        self.laneY = key.y + vy * FLOW_LEAD + self.flowOffset

    def leverage(self, y: float) -> float:
        """Which way, and how far, he shades to get his body between his man and the hole.

        ⚠️ A PRESS PUSHES ONLY ALONG THE LINE BETWEEN TWO BODIES, so where a blocker STANDS is the
        only thing deciding which way he can move anybody. Measured before this existed, he was on
        the gap side of his man on **29% of ticks** and drove him **INTO** the hole by 0.27 yards a
        tick. No aiming point can fix a man standing on the wrong side.

        ⚠️ HALF A BODY, AND THE FULL BODY WAS AN ARITHMETIC ERROR WITH A CONFIDENT COMMENT ON IT.
        This read `2 x BODY_RADIUS` and called that "getting your body across his face". It is
        not: two bodies of radius `BODY_RADIUS` whose CENTRES are `2 x BODY_RADIUS` apart are
        exactly TANGENT -- grazing at a single point with zero overlap -- and `reachBetween` at
        rest is that same `2 x BODY_RADIUS`, so the set parked every blocker precisely ON the
        contact boundary. Across a man's face means your body is IN HIS PATH, which is overlap.
        Half the tangent distance puts his centre at the man's shoulder and the two bodies
        through each other by half, which is the thing the phrase describes.

        ⚠️ FOUND BY WATCHING, NOT BY MEASURING (owner, 2026-09-18: *"at the snap, all the
        linemen immediately move laterally across the LOS, and the defenders just run right by
        them"*). Both halves were real: linemen drift **1.0-1.4 yards** off their alignment and
        sit past the line on **49%** of ticks, **28% of defensive linemen never get a hand on a
        blocker all play**, and **44% of the defenders who reach the backfield were never touched
        by anybody**. Measured, shrinking this offset is what recovers the contact -- never-touch
        **28% -> 8%** as it comes in -- and no change to the block CONTEST moves it at all, which
        is the fourth mechanism this run game has refused.

        ⚠️ THE STRIKE'S OWN OFFSET IS A SEPARATE DIAL AND IS DELIBERATELY NOT TOUCHED HERE. It
        aims `+/- GAP_WIDTH` (1.6 yards) from the man, further than anybody can reach, and
        measured it moves the YARDAGE (p50 1.0 -> 1.8 at zero) while leaving never-touch at 27%.
        Two faults, one symptom; this fixes the one that costs the contact.
        """
        # ⚠️ ZONE: THE PLAY-SIDE SHOULDER, WHEREVER THE HOLE IS (owner, 2026-09-23: *"lets go with
        # zone first"*). He takes the man in his area and works to the side the play is going; the
        # back reads where the defender ends up and cuts off it. Shading relative to the called
        # gap was gap-scheme logic wearing a zone assignment.
        return self.playSign() * BODY_RADIUS

    def playSign(self) -> float:
        """+1 when the play goes to positive y, -1 when it goes the other way."""
        return 1.0 if self.gapY >= 0.0 else -1.0

    def _ballSideOf(self, a, d, field, at):
        """Where a blocker going to a man aims: the ball side of him, at the point they touch.

        ⚠️ TAKE AWAY HIS PATH TO THE BALL (owner, 2026-09-24: *"lets keep going"*, the climb). The
        approach shaded a fixed half-body toward the called gap, whichever side of the man the ball
        would actually be, so a tight end or H-back arriving from outside met his linebacker on
        the far side of the ball -- and nothing afterwards can get a man across another's face:
        second-level blocks broke 0.6s in, and a shed rule keyed on position measured WORSE because
        the blockers were never there. He aims at the spot on the man's line to the ball, a body's
        width short of him, so the block forms with him already in the way. The ball is the called
        hole at the line until the back is through it, then the back.
        """
        spot = blockSpot(a, d, at)
        c = field.get(field.ballCarrier) if field.ballCarrier else None
        if c is not None and c.slot != a.slot and at(c.slot)[0] >= field.los:
            bx, by = at(c.slot)
        else:
            bx, by = field.los, self.gapY
        vx, vy = bx - spot[0], by - spot[1]
        n = _m.hypot(vx, vy)
        if n < 1e-6:
            return spot
        reach = min(n, 2.0 * BODY_RADIUS)
        return (spot[0] + vx / n * reach, spot[1] + vy / n * reach)

    def hasLeverage(self, a, y: float) -> bool:
        """Is he already between his man and the hole.

        ⚠️ THE SET IS A PHASE, NOT A BRANCH ON WHETHER HE IS ENGAGED, and getting that wrong made
        the first attempt inert. All five offensive linemen are **engaged after ONE tick** -- they
        line up 1.0 yard apart against a 4.8 yard pairing radius, so they are in contact before
        anybody has moved -- so a shade applied only while UNENGAGED never reached the interior
        line at all. And shading him for the whole rep measured worse still: he slides sideways
        forever and never drives. He works to the side until he HAS it, then he strikes.
        """
        return (a.y - y) * self.playSign() > 0.0

    def target(self, a, field, at):
        if self.laneY is None:
            self.laneY = a.y
        # ⚠️ HE DOES NOT PICK HIS OWN MAN. `_pairTheLine` assigns the whole front at once
        # for the same reason it does in protection: greedy per-lineman choice put two
        # blockers on one defender and left the edge free. He drives whoever he is engaged
        # with, and if nobody has him he sets in his lane.
        d = field.get(a.engagedWith) if a.engagedWith else None
        if d is None and self.man is not None:
            mine = field.get(self.man)
            if mine is not None and getattr(mine, 'engagedWith', None) is None:
                self.committed = self.man
                return self._ballSideOf(a, mine, field, at)
        if d is None:
            # ⚠️ HE LOOKS FOR WORK RATHER THAN STANDING IN HIS LANE.
            free = unclaimedThreat(field, a)
            # ⚠️ HE COMMITS TO THE MAN HE CLIMBS TO, so the block can form (`_engageLeadBlocks`).
            self.committed = free.slot if free is not None else None
            if free is not None:
                # ⚠️ THROUGH HIM AND AWAY FROM THE HOLE, exactly as an engaged block aims. A
                # target ON the man is a stalemate by construction -- `moveToward` stops on
                # arrival -- and returning his coordinates directly reintroduced the bug this
                # class's own docstring warns about: measured, blockers left their lane to
                # stand next to somebody and ypc fell 4.87 to 3.23.
                # ⚠️ THE SET, AND IT CANNOT BE DONE LATER. He shades to the GAP side of his man
                # on the way to him, so that when he arrives the line between them points AWAY
                # from the hole and his press can move him there. Shading an already-ENGAGED
                # blocker measured leverage going backwards -- 29% -> 24% -> 21% -> 19% as the
                # shade grew -- because crossing his man's face is exactly the lateral motion the
                # normal constraint and friction exist to resist. He is held square by the thing
                # that makes the block work, so the set happens while nobody is touching him.
                return self._ballSideOf(a, free, field, at)
            work = downfieldWork(a, field, mine=self.committed) if DOWNFIELD_WORK else None
            if work is not None:
                spot, self.committed = work
                return spot
            if self.scheme == 'outside':
                self._flow(a, field)
            return (field.los + 0.8, self.laneY)
        dx, dy = blockSpot(a, d, at)
        # ⚠️ HE GOES OUT AND MEETS HIM (owner, 2026-09-18: *"o-line should be going out to meet the
        # defender they're blocking and driving them away from where the runner will go"*, and then
        # from the viewer: *"they arent attacking defenders off the ball, they seem to just be
        # hovering near them and slowly retreating. the lineman on the left just slides laterally
        # leaving the defender lined up in front of them free to the backfield"*).
        #
        # ⚠️ THE SET AIMED AT `a.x` -- HIS OWN DEPTH -- so he never advanced at all before contact,
        # and the shade then walked him sideways off his man. Widening the neutral zone made it
        # plainer rather than better: it bought him a whole extra round of sliding before he
        # reached anybody. Measured against this: first contact 1.50s -> **0.75s**, the line's
        # position over the first four ticks +0.21/+0.16/-0.26/-0.63 -> **+0.55/+1.05/+1.47/+2.26**
        # (it advances instead of retreating), and the movement the block generates
        # **-0.41 -> +0.42** -- the first time on this branch that a run block has driven anybody.
        #
        # ⚠️ THE APPROACH IS AT HIS MAN'S DEPTH AND THE SHADE ONLY PICKS A SHOULDER. It is not a
        # destination beside him; `leverage` says WHICH side to arrive on, and arriving is the
        # point. §29's warning that aiming at his depth "DRAGS his man sideways" was measured with
        # the shade at a full body width, where the aiming point really was out in space.
        #
        # ⚠️ AND IT IS NOT SHIPPABLE ON ITS OWN -- stuffs fall to 0.2% against a real 18% and ypc
        # runs to 6.55, because once blockers block, the front has no way to win a rep (§46 tried
        # three and all three measured inert). It is landed because the thing it replaces is a
        # VISIBLY wrong objective, and keeping a wrong objective for a closer stuff rate is the
        # fitting this branch exists to stop. The defensive win condition is the next piece.
        if self.scheme == 'outside':
            # ⚠️ ...AND WHETHER HE IS TOUCHING HIM OR CLOSING ON HIM: an engaged pair sits at the edge of contact much of
            # the time, and the approach below aimed him at his man's shoulder before the flow was ever read (`oz_dbg.py`:
            # 2,118 of 3,492 engaged looks never flowed).
            self._flow(a, field)
            if self.flowOffset is not None:
                return (dx, self.laneY)
        if ((a.x - d.x) ** 2 + (a.y - d.y) ** 2) ** 0.5 > reachBetween(a, d):
            return (dx, dy + self.leverage(dy))
        # ⚠️ THEN DRIVE HIM, ALONG THE LINE FROM THE HOLE THROUGH HIM -- one direction out of the
        # geometry rather than a forward number and a sideways number chosen separately. The old
        # pair was `+DRIVE_YARDS_PER_TICK` against `+/- GAP_WIDTH`, i.e. 0.463 against 1.6, a push
        # 74 degrees off straight ahead, which steers a blocker AROUND his man rather than through.
        # ⚠️ ZONE: PRESS STRAIGHT THROUGH HIM FROM WHERE YOU ARE. No direction is prescribed: with
        # the play-side shoulder won, the line between them points to the back side and the contact
        # law carries him away from the play; without it he goes where he wants, and the back
        # reads that and cuts off it -- "take him where he wants to go". Driving along a line from
        # a fixed hole point was gap-scheme logic.
        ux, uy = dx - a.x, dy - a.y
        # ⚠️ HE DRIVES HIS MAN AWAY FROM THE BALL, AND THAT KEEPS HIM IN FRONT OF HIM (owner,
        # 2026-09-24: *"work on the blocker positioning"*). Driving along whatever line he happened
        # to be on let a man slide along his face toward the ball while the push went somewhere
        # else. Aimed through the man from the ball's side, the drive walks the blocker round to
        # that side as the contact holds his body, and a defender going for the ball is then going
        # straight into him.
        c = field.get(field.ballCarrier) if field.ballCarrier else None
        if self.scheme == 'outside':
            # ⚠️ HE RUNS WITH HIM, AT HIS PLACE IN THE FLOWING LINE (`SWEEP_OUTSIDE_ZONE`). Pressing into his man with a
            # little drift, he aimed 0.4 yards across while his man aimed six, and a pair locked in contact goes sideways
            # at the average of the two men's pushes -- measured 0.85 yd/s against 3.1 for a free lineman (`pair_drift.py`).
            # He aims at his flowing lane, at his man's depth: both push the same way and the pair runs.
            self._flow(a, field)
            if self.flowOffset is not None:
                return (dx, self.laneY)
            ux, uy = 0.35, self.playSign()
        elif RUN_BLOCK_BALLSIDE and c is not None and c.slot != a.slot:
            cx, cy = at(c.slot)
            bx, by = dx - cx, dy - cy
            if bx * bx + by * by > 1e-6:
                ux, uy = bx, by
        far = (ux * ux + uy * uy) ** 0.5
        if far < 1e-6:
            ux, uy, far = 1.0, -self.playSign(), 2.0 ** 0.5
        return (dx + ux / far * GAP_WIDTH, dy + uy / far * GAP_WIDTH)
        # ⚠️ BELOW IS THE OLD SET-THEN-STRIKE, KEPT FOR ITS RECORD AND UNREACHABLE. Its comments
        # carry three measured findings that still hold; its behaviour is what the owner watched
        # and rejected twice.
        # ⚠️ THE SET: HIS FIRST STEP IS LATERAL, TO GET HIS BODY ACROSS HIS MAN'S FACE. There is
        # deliberately no `+DRIVE` in x here -- he is not driving yet, he is winning the side. At
        # the snap he can: both men are at rest, so the normal force between them is near zero and
        # Coulomb friction (`mu x N`) has almost nothing to resist a lateral step with. That window
        # IS the first step, and it closes as soon as the contest loads up.
            # ⚠️ THE SET IS A REPOSITION, NOT A PRESS, AND AIMING AT HIS MAN'S DEPTH MAKES IT ONE.
            # `dx` is where the defender will BE, so a target there points the blocker's drive
            # straight into him -- and while the defence is still reacting to the snap it is not
            # pressing back, so the blocker simply DRAGS his man sideways. Toward the gap side,
            # which is the hole. Measured, that took `[0,2)` to 65.4%. He slides across at his own
            # depth instead, so `pressingInto` reads him as going PAST rather than through.
        # ⚠️ THE STRIKE: HE DRIVES HIS MAN OUT OF THE WAY (owner, 2026-09-11: *"a blockers intent
        # is to MOVE the person they are blocking, they want to move them out of the way"*). This
        # used to aim past the defender TOWARD THE CARRIER -- it drove his man AT the ball, which
        # is the opposite of blocking him -- while the away-from-the-gap aim survived only on the
        # dead `carrier is None` branch and the class docstring described THAT as if it were live.
        #
        # ⚠️ IT WAS REPLACED FOR A REASON THAT IS NO LONGER TRUE. The note read *"run blocks held
        # 56% of ticks under the freeze and 33% once the defender could move"* -- so TARGETING was
        # being used to hold two men together because the physics could not. `resolveContact`
        # holds them now; measured with this aim restored, blocks hold **78%** of ticks.



DAYLIGHT_CORRIDOR = 2.392                        # how wide a lane is when asking who is in it
DAYLIGHT_REACH = 12.0                          # how far ahead he bothers looking
TRAFFIC_SLOWEST = 0.456                         # share of his stride left with a man in his face
TRAFFIC_REACH = 3.177                            # how close a body has to be to cost him speed


def laneClearance(field, carrier, laneY: float) -> float:
    """How far ahead this lane is clear of anybody who could make the tackle.

    ⚠️ A BLOCKED MAN IS NOT IN THE HOLE. That is the entire value of a block, and counting
    him would make the clearest lane the one nobody bothered to block.
    """
    best = DAYLIGHT_REACH
    for d in field.side(DEFENSE):
        if d.engagedWith is not None:
            continue
        ahead = d.x - carrier.x
        if ahead < -0.5 or ahead > DAYLIGHT_REACH:
            continue
        if abs(d.y - laneY) <= DAYLIGHT_CORRIDOR:
            best = min(best, max(0.0, ahead))
    return best


# ⚠️ A TUNING KNOB THE PENDING REFIT SHOULD OWN, not a settled number. In DEFENDERS, the unit
# `gapCongestion` counts in. Measured: 0.6 leaves the back running behind an engaged blocker on
# 58% of ticks (unchanged), 1.5 takes it to 69% and costs yardage shape. Which is right cannot
# be decided while the run distribution is un-refitted after the post-whistle yardage fix.
FOLLOW_THE_BLOCK = 1.2           # in DEFENDERS, the unit `gapCongestion` counts in
FOLLOW_THE_BLOCK_LANE = 2.6      # how close his block has to be to count as being in this lane


def leadBlockBonus(field, carrier, laneY: float, trust: float = 1.0) -> float:
    """What it is worth to run where your lead blocker is working.

    ⚠️ HE HAD NO REASON TO FOLLOW ANYBODY (owner, 2026-09-08: *"the tight end needs to hit the
    same gap that the runner is going to hit, and the runner needs to follow the tight end
    through it"*). The lead blocker aims at his man and the carrier reads daylight, and nothing
    connected the two -- measured, they ran more than three yards apart laterally on a tenth of
    all carries, which is more than a gap. Two men solving the same play separately.

    ⚠️ IT IS A PREFERENCE, NOT A RAIL. `laneClearance` already ignores blocked defenders, so a
    sealed lane reads as open on its own merits; this only says that ALL ELSE EQUAL you run
    behind your blocker. Forcing him into the blocker's lane would make the back a passenger and
    delete the vision attribute, which is the one thing this read exists to express.
    """
    best = 0.0
    for b in field.side(OFFENSE):
        if b is carrier or not isJob(b, 'LeadBlock', 'RunBlock'):
            continue
        if b.x < carrier.x - 1.0:            # behind the ball: he is not leading anybody
            continue
        if abs(b.y - laneY) <= FOLLOW_THE_BLOCK_LANE:
            # a block he has actually MADE is worth more than one he is running toward
            best = max(best, FOLLOW_THE_BLOCK if b.engagedWith else FOLLOW_THE_BLOCK * 0.45)
    # ⚠️ SCALING THIS BY THE BACK'S DISCIPLINE WAS TRIED AND REVERTED. "Stay with your lead
    # blocker" is genuinely half of what discipline means, but the bonus is SUBTRACTED FROM A
    # GAP'S SCORE -- so making it bigger makes the blocker's gap look better and the back
    # CHANGES GAPS to follow him. Measured, a disciplined back went from leaving the call on
    # 25% of carries to 56%: "follow your blocker" fought "follow the call" and won. The trait
    # needs a channel that does not run through the gap read.
    return best * trust


STEER_BINS = 16                  # candidate directions
STEER_LOOKAHEAD = 1.425            # seconds of intent he steers on
STEER_DANGER_MARGIN = 2.6        # yards of a defender's spare closing that makes a way shut
STEER_DANGER_CUTOFF = 0.744       # above this, a direction is refused outright
STEER_MOMENTUM = 0.06            # how much he favours the way he is already going
STEER_MIN_FORWARD = -0.15        # he will run sideways to find a crease, never backwards
STEER_DANGER_WEIGHT = 0.443        # how much he trades straight-line progress for a cleaner way
# ⚠️ A CUTBACK WAS ARITHMETICALLY IMPOSSIBLE, NOT MERELY RARE. `interest` is dominated by the
# DOWNFIELD component, so turning square costs about 1.0 of it while danger could subtract at
# most `STEER_DANGER_WEIGHT` -- 0.443. No amount of traffic could ever buy a lateral cut, and
# measured over 153 carries the back reversed direction on **0%** of them, p50 and p90 both
# 0.00 yards. Meanwhile 43% of every pursuit decision in the league was a defender dropping
# behind the ball to cover the cutback that could not happen.
STEER_CUTBACK_TRADE = 3.2        # how much more he will give up when he WANTS to cut back
STEER_CUTBACK_MIN_FORWARD = -0.75  # ...and how far back he will turn to do it
CUTBACK_DAYLIGHT_EDGE = 2.5      # yards of extra room the backside needs before he wants it
STEER_CUTBACK_PULL = 0.55        # how hard the open side pulls once he has decided
CUTBACK_LOOK_AHEAD = 9.0         # how far up each side he compares
CUTBACK_LANE_WIDTH = 5.0         # how wide a side is when he asks who is in it
STEER_BY_CONTACT = True          # at and past the line he takes the most ground before contact (`_steerForGround`)
STEER_KEEP_SHARE = 0.9           # ...and keeps his heading while it is worth this share of the best
STEER_GAP_PULL = 0.55            # how much the called hole pulls, before he has cleared the line


# ⚠️ HE FOLLOWS HIS BLOCKERS (owner, 2026-09-28: *"receivers should turn upfield looking for daylight
# and avoiding defenders, ideally also trying to follow the blockers in front of them"*). The steering
# already treated a man IN a block as a body rather than a pursuer, but a block ABOUT to happen was
# invisible: the defender a lead blocker is running at still read as a free man closing at full speed,
# so the lane the blocker was clearing read as shut and the carrier ran away from his own help. A
# block that will land first is one he can run behind -- trusting it is what following a blocker IS.
FOLLOW_BLOCKERS = True


# ⚠️ OFF (2026-09-28): following happens as intended (the back in his lead blocker's wake on 43% of
# the steps before the block, from 21%) and it COSTS yards -- 800 runs, ypc 5.05 -> 4.37 paced and
# 4.45 unpaced, stuffs 18.0 -> 21.5%; screens unchanged. Following pays only while the block holds, and
# second-level blocks here break ~0.6s after they form, so a back led by his blocker is led to a man
# about to come free. Re-measure once blocks hold.
FOLLOW_WAKE = False            # a carrier follows a lead blocker who has not made his block yet (`followPoint`)
FOLLOW_PACES = True            # ...and settles behind him rather than running at his own speed
FOLLOW_WAKE_GAP = 1.5          # how far behind his lead blocker a carrier runs: a step off his heels
FOLLOW_WAKE_RANGE = 6.0        # a blocker further ahead than this is not leading him yet
FOLLOW_WAKE_WIDTH = 3.0        # ...nor one this far across


def followPoint(field, carrier):
    """Where he runs while a lead blocker is still clearing the way for him, or None.

    ⚠️ PRESS HIS HEELS, THEN SET UP THE CUT (owner, 2026-09-28: *"ideally also trying to follow the
    blockers in front of them"*). While the blocker in front of him is still looking for his man, he
    sits a step off the blocker's heels -- where the blocker WILL be when he next looks -- and paces
    there (`CarryTheBall.arrive`), rather than running up his back. Once the blocker has picked his man
    and before he hits him, he moves to the blocker's hip on the side AWAY from that man, so the cut
    is there the moment the block lands. Once the block is made this returns None and the ordinary
    steering takes him past it; the body reflex goes round the blocker away from his man
    (`_steerAround`).
    ⚠️ THE FIRST VERSION HELD THE HEELS INTO THE COLLISION: a screen's wall runs AT the man coming for
    the ball, and a back a step behind it ran into both (gain per completion 1.6 -> 0.8). The hand-off
    at the commit is the whole difference.
    """
    if not (FOLLOW_BLOCKERS and FOLLOW_WAKE):
        return None
    real = getattr(field, 'field', field)
    best = None
    for m in (real.side(OFFENSE) if hasattr(real, 'side') else ()):
        if m.slot == carrier.slot or m.engagedWith is not None:
            continue
        job = liveObjective(m)
        if not isinstance(job, LeadBlock):
            continue
        b = field.get(m.slot)
        if b is None:
            continue
        ahead = b.x - carrier.x
        if not (0.5 <= ahead <= FOLLOW_WAKE_RANGE) or abs(b.y - carrier.y) > FOLLOW_WAKE_WIDTH:
            continue
        if best is None or ahead < best[0]:
            best = (ahead, b, job)
    if best is None:
        return None
    _ahead, b, job = best
    lead = leadSeconds(carrier, field)
    bx = b.x + getattr(b, 'vxs', 0.0) * lead
    by = b.y + getattr(b, 'vys', 0.0) * lead
    man = getattr(job, 'committed', None) or getattr(job, 'stalk', None)
    d = field.get(man) if man else None
    if d is not None and getattr(d, 'engagedWith', None) is None:
        side = 1.0 if by >= d.y else -1.0
        tx, ty = bx - 0.5, by + side * 2.0 * BODY_RADIUS
    else:
        tx, ty = bx - FOLLOW_WAKE_GAP, by
    # never behind himself: on his blocker's heels already, he waits rather than backs up
    return (max(tx, carrier.x + 0.1), ty)


def aboutToBeBlocked(field, carrier) -> dict:
    """{defender slot: trust} for the men a teammate will reach before they can reach the carrier.

    ⚠️ THE BLOCKER'S MAN, NOT ANY MAN NEAR HIM: whom a blocker is going for is his assignment
    (`committed`, a stalk, a man), the same reading `assignedMen` uses to keep two blockers off one
    defender. ⚠️ AND ONLY IF HE GETS THERE FIRST: a blocker chasing a man already past him is not a
    block anybody can run behind. ⚠️ `trust` IS THE CARRIER'S VISION: a back who reads blocks sees the
    lane coming; a poor reader still sees a free man closing on him.
    """
    if not FOLLOW_BLOCKERS:
        return {}
    real = getattr(field, 'field', field)
    sight = max(0.0, min(1.0, (float(getattr(carrier, 'vision', 80.0)) - 60.0) / 40.0))
    out = {}
    for m in (real.side(OFFENSE) if hasattr(real, 'side') else ()):
        if m.slot == carrier.slot or m.engagedWith is not None:
            continue
        job = liveObjective(m)
        if not isinstance(job, (LeadBlock, RunBlock)):
            continue
        man = getattr(job, 'committed', None) or getattr(job, 'stalk', None) or getattr(job, 'man', None)
        d = field.get(man) if man else None
        b = field.get(m.slot)
        if d is None or b is None or getattr(d, 'engagedWith', None) is not None:
            continue
        rate = (lambda slot, key, dflt: field.rating(slot, key) if hasattr(field, 'rating') else dflt)
        vb = max(1.0, _field.yardsPerSecond(rate(m.slot, 'speed', getattr(m, 'speed', 80.0))))
        vd = max(1.0, _field.yardsPerSecond(rate(d.slot, 'speed', getattr(d, 'speed', 80.0))))
        toMan = max(0.0, _field.distance(b.pos, d.pos) - ENGAGE_RADIUS)
        toBall = max(0.0, _field.distance(d.pos, carrier.pos) - 2.0 * BODY_RADIUS)
        if toMan / vb < toBall / vd:
            out[d.slot] = max(out.get(d.slot, 0.0), sight)
    return out


def steerCarrier(field, carrier, calledGapY=None, prefer=None):
    """The direction he actually runs: most downfield of the ways that are not shut.

    Returns a unit heading. ⚠️ `vision` scales HOW FAR AHEAD he reads, not how well he runs --
    a poor reader is not slower, he is later, and he commits into traffic a better one saw.
    """
    import math as _m
    sight = max(0.0, min(1.0, (float(getattr(carrier, 'vision', 80.0)) - 60.0) / 40.0))
    horizon = STEER_LOOKAHEAD * (0.55 + 0.45 * sight)
    mine = max(0.5, carrier.currentSpeed) * horizon
    sideLo, sideHi = sidelines(field)

    threats = []
    blockedSoon = aboutToBeBlocked(field, carrier)
    for d in field.side(DEFENSE):
        if d.slot in blockedSoon:
            # a block he trusts to land: that man is the body in front of his blocker, not a pursuer
            held = tacklerReach(d)
            sp = field.rating(d.slot, 'speed') if hasattr(field, 'rating') else d.speed
            free = _field.yardsPerSecond(sp) * horizon
            threats.append((d.x, d.y, held + (free - held) * (1.0 - blockedSoon[d.slot])))
            continue
        if d.engagedWith is not None:
            # ⚠️ A BLOCKED MAN IS NOT A PURSUER, BUT HE IS NOT ABSENT EITHER. He was skipped here
            # outright, so the back steered straight into blocked pairs he could not see -- and
            # measured, blocked down linemen were the largest single group of tacklers, met
            # head on or with an arm by a back who never tried to go round them. He cannot
            # close on the back, so his reach is his body and his arms, not his speed.
            threats.append((d.x, d.y, tacklerReach(d)))
            continue
        # ⚠️ HOW FAST THAT MAN IS COMES OFF THE SCOUTING REPORT, not off his body. `Seen`
        # carries no ratings, so the carrier ASKS -- which is a back who knows the corner
        # over there is quick, and does not know exactly where he is.
        sp = field.rating(d.slot, 'speed') if hasattr(field, 'rating') else d.speed
        threats.append((d.x, d.y, _field.yardsPerSecond(sp) * horizon))

    cx, cy = carrier.x, carrier.y
    # ⚠️ A QUARTERBACK WHO HAS TUCKED IT IS IN SPACE ALREADY (owner, Film Room 1083 / 1139: *"ideal
    # situations to break to the sideline instead of cutting upfield"*). The danger bins are the
    # backfield's read -- traffic at the mesh, a called hole -- and he has neither: he has escaped the
    # pocket and is outside the tackles. So he makes the open-field read from the tuck, the ground
    # he gains before anybody can meet him, with the sideline ending the path: straight up when the
    # lane is open, an angle to the boundary when the defense is in front of him.
    inSpace = QB_TUCK_READS_GROUND and getattr(carrier, 'slot', '') == 'qb'
    if SWEEP_TURN_READS_GROUND:
        job = getattr(carrier, 'objective', None)
        inSpace = inSpace or (getattr(job, 'concept', None) == 'sweep' and getattr(job, 'turnedUp', False))
    if STEER_BY_CONTACT and (cx >= field.los or inSpace):
        return _steerForGround(field, carrier, horizon, sideLo, sideHi, prefer)
    # ⚠️ WANTING TO CUT BACK IS A DECISION, NOT A FALLBACK. It comes off the carrier's own
    # objective so `vision` decides whether he SEES the backside and `creativity` whether he
    # will take it -- two backs behind the same blocking should not run the same play.
    obj = getattr(carrier, 'objective', None)
    want = obj.desire(carrier, field) if hasattr(obj, 'desire') else ''
    backside = 0.0
    if want == 'cutback':
        backside = -1.0 if carrier.vy > 0 else 1.0
    hx, hy = (carrier.vx, carrier.vy)
    n = (hx * hx + hy * hy) ** 0.5
    hx, hy = (hx / n, hy / n) if n > 1e-6 else (1.0, 0.0)

    bins = []
    for i in range(STEER_BINS):
        th = 2.0 * _m.pi * i / STEER_BINS
        ux, uy = _m.cos(th), _m.sin(th)
        # ⚠️ HE IS TRYING TO GAIN YARDS. Offering him the whole circle makes "avoid everybody"
        # satisfiable by running AWAY, and it is: the first build refused every forward
        # direction at the mesh and took the safest, which is backwards, for 78% losses. A
        # carrier does not flee. The arc is the objective and the steering inside it is the
        # not-in-a-straight-line part -- avoidance chooses BETWEEN ways forward, it never
        # chooses not to go.
        if ux < (STEER_CUTBACK_MIN_FORWARD if want == 'cutback' else STEER_MIN_FORWARD):
            continue
        ex, ey = cx + ux * mine, cy + uy * mine
        if not (sideLo + 1.0 <= ey <= sideHi - 1.0):
            continue
        # ⚠️ MAX, NOT SUM. Adding every defender's danger makes a crowded field uniformly
        # dangerous and the mask stops discriminating; the worst man in a direction is what
        # shuts it.
        danger = 0.0
        for tx, ty, reach in threats:
            slack = reach - ((ex - tx) ** 2 + (ey - ty) ** 2) ** 0.5
            danger = max(danger, 1.0 / (1.0 + _m.exp(-slack / STEER_DANGER_MARGIN)))
        # Interest: yards gained downfield, plus the called hole while he is still behind it,
        # plus a bias to keep the heading he has -- which is what stops him vibrating between
        # two equally good cuts, the documented oscillation failure.
        # ⚠️ VISION IS THE QUALITY OF THE READ, NOT JUST ITS RANGE, and scaling only the
        # lookahead made it the weakest attribute in the game: forced across the league's own
        # 73-90 range it moved ypc 6.38 to 7.15, a 1.12x spread where speed and agility both
        # move 1.4x. A back who cannot read is not short-sighted, he is INDIFFERENT -- every
        # lane looks about the same to him, so he takes the one he was given.
        #
        # ⚠️ FLATTENING TOWARD 0.5 RATHER THAN ADDING NOISE. It needs no rng (which
        # `steerCarrier` does not have and should not need), it is deterministic and therefore
        # replayable, and it says the right thing: poor vision does not make a back see a
        # phantom defender, it makes him unable to tell a crease from a wall.
        interest = ux + STEER_MOMENTUM * (ux * hx + uy * hy)
        if want == 'cutback' and uy * backside > 0.0:
            interest += STEER_CUTBACK_PULL * uy * backside
        if calledGapY is not None and carrier.x < field.los:
            want = 1.0 if calledGapY > cy else -1.0
            interest += STEER_GAP_PULL * uy * want * min(1.0, abs(calledGapY - cy) / 3.0)
        bins.append((ux, uy, danger, interest))

    # ⚠️ THE MASK HAS TO BE RELATIVE, AND AN ABSOLUTE ONE IS WHY THE FIRST BUILD RAN BACKWARDS.
    # At the mesh every defender is within reach of every destination, so an absolute cutoff
    # refused all sixteen directions at once, the fallback took the least dangerous -- which is
    # AWAY from the defence -- and the league ran 78% losses. Football is played entirely inside
    # somebody's reach; what a back reads is which way is WORSE, not whether a way is safe.
    if not bins:
        return (1.0, 0.0)
    lo = min(b[2] for b in bins)
    hi = max(b[2] for b in bins)
    # ⚠️ WHEN EVERY WAY IS SHUT HE GETS VERTICAL (owner, 2026-09-24, from the viewer: *"the TE
    # catches the ball but just keeps running laterally towards the sideline instead of turning up
    # field"*). Danger is scored RELATIVE to the other directions, so with a defender closing from
    # the front the least-bad way still read as clean -- and the least-bad way was sideways, so he
    # ran from contact across the field instead of taking the yards that were there. A runner with
    # no escape lowers his pads and gains what he can.
    if lo >= STEER_DANGER_CUTOFF:
        ux, uy, _d, _i = max(bins, key=lambda b: b[3])
        return (ux, uy)
    span = max(1e-6, hi - lo)
    if prefer is not None:
        # ⚠️ HE HOLDS HIS LANE WHILE IT IS OPEN (owner, 2026-09-23). Choosing the best of the
        # bins at every decision re-weaved him every reaction time -- measured, his heading and
        # his velocity were 10-30 degrees apart from the handoff on, and the acceleration went
        # into turning: he reached the line at ~50% of top speed against a real ~70%. So the way
        # he has chosen wins whenever it is not SHUT, judged by the same danger scale as every
        # other way; only a shut lane sends him looking.
        px, py = prefer
        ex, ey = cx + px * mine, cy + py * mine
        dP = 0.0
        for tx, ty, reach in threats:
            slack = reach - ((ex - tx) ** 2 + (ey - ty) ** 2) ** 0.5
            dP = max(dP, 1.0 / (1.0 + _m.exp(-slack / STEER_DANGER_MARGIN)))
        relP = 0.5 + ((dP - lo) / span - 0.5) * sight
        if relP < STEER_DANGER_CUTOFF and sideLo + 1.0 <= ey <= sideHi - 1.0:
            return prefer
    best, bestScore = None, -1e9
    safest, leastDanger = None, 1e9
    for ux, uy, danger, interest in bins:
        # ⚠️ VISION IS THE QUALITY OF THE READ, AND IT HAS TO BE APPLIED AFTER THE NORMALISE.
        # Flattening the raw danger first is a NO-OP -- the relative mask re-expands whatever
        # range it is given, so compressing toward 0.5 and then rescaling to [0,1] returns
        # exactly what it started with. Measured, the carrier's vision spread stayed at 1.12x
        # with the flatten in the wrong place, which is indistinguishable from the attribute
        # not mattering.
        #
        # ⚠️ AND FLATTENING IS THE RIGHT SHAPE, NOT NOISE. A back who cannot read is not
        # short-sighted, he is INDIFFERENT: every lane looks about the same, so nothing is
        # refused and he takes the most downfield one, which is straight ahead. It needs no
        # rng, so it stays deterministic and replayable.
        rel = (danger - lo) / span
        rel = 0.5 + (rel - 0.5) * sight
        if danger < leastDanger:
            safest, leastDanger = (ux, uy), danger
        # ⚠️ THE MASK ALONE IS BINARY, AND THAT IS NOT AVOIDANCE. With a cutoff loose enough
        # to let him play (0.90), nothing is refused, straight ahead always has the most
        # interest, and he runs into people exactly as before -- measured, lateral travel moved
        # 1.8 to 2.3 yards against a real 8.5. The mask refuses what is SHUT; the weight is what
        # makes him prefer the cleaner of two ways that are both open, which is the actual
        # behaviour: a crease two steps to the left is worth 8% of a yard of straight-line
        # progress, because cos(22.5 degrees) is 0.92.
        weight = STEER_DANGER_WEIGHT * (STEER_CUTBACK_TRADE if want == 'cutback' else 1.0)
        if rel < STEER_DANGER_CUTOFF and interest - weight * rel > bestScore:
            best, bestScore = (ux, uy), interest - weight * rel
    return best or safest or (1.0, 0.0)


def _contactTime(wx, wy, ux, uy, vc, vd, r):
    """When a defender can first meet a carrier running straight along (ux, uy) at vc, or None.

    (wx, wy) is carrier minus defender. He meets him where the carrier's position after t seconds
    is within the defender's reach `r` plus the ground he covers, vd * t: solve
    |w + u*vc*t| = r + vd*t for the smallest t >= 0.
    """
    ww = wx * wx + wy * wy
    if ww <= r * r:
        return 0.0
    wu = wx * ux + wy * uy
    a = vc * vc - vd * vd
    b = 2.0 * (vc * wu - r * vd)
    c = ww - r * r
    if abs(a) < 1e-9:
        return (-c / b) if b < 0.0 else None
    disc = b * b - 4.0 * a * c
    if disc < 0.0:
        return None
    sq = disc ** 0.5
    roots = sorted(((-b - sq) / (2.0 * a), (-b + sq) / (2.0 * a)))
    for t in roots:
        if t >= 0.0:
            return t
    return None


def _groundModel(field, carrier):
    """(men, his speed): every defender as he reads them for the open-field read -- position, closing speed, reach."""
    top = carrier.speed if not hasattr(field, 'rating') else field.rating(carrier.slot, 'speed')
    vc = max(1.0, _field.yardsPerSecond(top if top is not None else 80.0))
    men = []
    blockedSoon = aboutToBeBlocked(field, carrier)
    for d in field.side(DEFENSE):
        if d.engagedWith is not None:
            men.append((d.x, d.y, 0.0, tacklerReach(d)))
            continue
        sp = field.rating(d.slot, 'speed') if hasattr(field, 'rating') else d.speed
        if d.slot in blockedSoon:
            # a block he trusts to land closes that man down: his speed goes, his body stays
            trust = blockedSoon[d.slot]
            men.append((d.x, d.y, _field.yardsPerSecond(sp) * (1.0 - trust), tacklerReach(d)))
            continue
        men.append((d.x, d.y, _field.yardsPerSecond(sp), tacklerReach(d)))
    return men, vc


def _groundAlong(men, vc, cx, cy, ux, uy, horizon, sideLo, sideHi):
    """Yards downfield he makes going (ux, uy) from (cx, cy) before the first contact, the sideline, or his horizon."""
    t = horizon
    if uy > 1e-9:
        t = min(t, max(0.0, (sideHi - 1.0 - cy)) / (vc * uy))
    elif uy < -1e-9:
        t = min(t, max(0.0, (cy - (sideLo + 1.0))) / (vc * -uy))
    for tx, ty, vd, r in men:
        tc = _contactTime(cx - tx, cy - ty, ux, uy, vc, vd, r)
        if tc is not None and tc < t:
            t = tc
    return ux * vc * t


def bestGround(field, carrier, at=None) -> float:
    """The most ground he can make from `at` (default where he is) on any way forward -- the open-field read's score."""
    import math as _m
    sight = max(0.0, min(1.0, (float(getattr(carrier, 'vision', 80.0)) - 60.0) / 40.0))
    horizon = STEER_LOOKAHEAD * (0.55 + 0.45 * sight)
    lo, hi = sidelines(field)
    men, vc = _groundModel(field, carrier)
    cx, cy = at if at is not None else (carrier.x, carrier.y)
    best = 0.0
    for i in range(STEER_BINS):
        th = 2.0 * _m.pi * i / STEER_BINS
        ux, uy = _m.cos(th), _m.sin(th)
        if ux < STEER_MIN_FORWARD:
            continue
        best = max(best, _groundAlong(men, vc, cx, cy, ux, uy, horizon, lo, hi))
    return best


def _steerForGround(field, carrier, horizon, sideLo, sideHi, prefer):
    """Past the line he runs the way that gains the most ground before anybody can meet him.

    ⚠️ THE SAFEST WAY IS NOT THE BEST WAY (owner, 2026-09-26, play 1034: *"the runner gets to the
    second level and runs towards the sideline when they could have cut upfield way sooner"*). The
    danger mask scored a direction by whether a defender could reach its ENDPOINT, and credited
    progress only as "how forward is it" -- so a clean path along the sideline beat a contested one
    up the field, and holding his lane kept him on it, because running away from everybody is
    rarely shut. Measured on that play: 3 yards downfield for 14 across over 1.75 seconds, aiming
    at points past the sideline. What a back wants is GROUND: straight at a closing safety buys
    little before the hit, a flat line to the sideline buys little because it is mostly sideways,
    and the best way is usually an angle up the field between them.

    Every direction is scored as the yards downfield he makes before the first contact on it: an
    unblocked defender closes at his speed, a blocked one is a body and arms in the way, and the
    sideline ends the path. Looking no further than his horizon, which is what `vision` sets.
    """
    import math as _m
    cx, cy = carrier.x, carrier.y
    men, vc = _groundModel(field, carrier)

    def ground(ux, uy):
        return _groundAlong(men, vc, cx, cy, ux, uy, horizon, sideLo, sideHi)

    best, bestG = (1.0, 0.0), -1e9
    scored = []
    for i in range(STEER_BINS):
        th = 2.0 * _m.pi * i / STEER_BINS
        ux, uy = _m.cos(th), _m.sin(th)
        if ux < STEER_MIN_FORWARD:
            continue
        g = ground(ux, uy)
        scored.append((ux, uy, g))
        if g > bestG:
            best, bestG = (ux, uy), g
    if QB_PROTECTS_HIMSELF and getattr(carrier, 'slot', '') == 'qb' and bestG > 0.0:
        # a quarterback leans for the nearer sideline among the ways nearly as good (`QB_DRIFT_SHARE`)
        out = 1.0 if (sideHi - cy) <= (cy - sideLo) else -1.0
        near = [(ux, uy, g) for ux, uy, g in scored if g >= QB_DRIFT_SHARE * bestG]
        ux, uy, _g = max(near, key=lambda c: (c[1] * out, c[2]))
        best = (ux, uy)
    # he holds the way he has chosen while it is nearly as good -- choosing afresh every reaction
    # re-weaves him and spends his acceleration on turning (`steerCarrier`'s own note on `prefer`)
    if prefer is not None and bestG > 0.0:
        px, py = prefer
        if px >= STEER_MIN_FORWARD and ground(px, py) >= STEER_KEEP_SHARE * bestG:
            return prefer
    return best


def trafficFraction(field, carrier) -> float:
    """How much of his stride the carrier actually gets, given what is in front of him.

    ⚠️ NOTHING WAS SLOWING HIM DOWN, AND THAT IS WHAT QUANTISED THE RUN GAME. Measured over
    200 carries, his depth at each tick had a standard deviation of 0.02 to 0.26 yards --
    every back on every carry was at -2.2, then +1.8, then +7.6. With his forward progress
    that deterministic the only thing a carry can vary is WHICH TICK he is caught on, so the
    league could only produce those few depths: 88% of stopped runs between 1 and 3 yards,
    the rest starting the open field at 7.6, and nothing whatsoever gaining 4, 5 or 6.
    Neither blocking nor the lane read could break that, because neither touches his X.

    ⚠️ AND IT IS THE SAME MEASUREMENT THE READ ALREADY MAKES. Squeezing through a crowded
    lane is slower than running in space -- so `laneClearance` answers both "where should I
    go" and "how fast can I get there", which is one physical fact serving two questions
    rather than two knobs pretending to be physics.
    """
    # ⚠️ TRAFFIC IS WHAT IS CLOSE, NOT WHAT IS ON THE FIELD. Scoring it over the full
    # sight-line reach slows him from the SNAP -- the whole front is within twelve yards of
    # a back standing at the mesh -- and a carrier who never reaches full stride is caught
    # behind the line: measured, ypc went to -0.12 with 70% stuffs. He is slowed by bodies
    # he is running INTO, which is a much shorter distance than the one he reads.
    clear = laneClearance(field, carrier, carrier.y)
    t = max(0.0, min(1.0, clear / TRAFFIC_REACH))
    return TRAFFIC_SLOWEST + (1.0 - TRAFFIC_SLOWEST) * t


LEAD_BLOCK_LOOKAHEAD = 1.0       # seconds ahead of the carrier a lead blocker works
LEAD_BLOCK_CORRIDOR = 9.0        # how wide "in the way of the ball" is
LEAD_AHEAD_YARDS = 2.8           # how far in front of the ball a lead blocker runs
LEAD_TAKE_RADIUS = 4.5           # how close a man has to be to his path before he takes him

# ⚠️ HOW WIDE HE LOOKS IS THE BLOCKER'S OWN DECISION, and the project has already measured
# both ways of getting it wrong. Hunting is what sent the tight end across the formation to
# take the linebacker on 300 of 300 carries -- he solved an assignment problem instead of
# running in front of the ball. Waiting is the mirror: a man who only takes what is already on
# the path lets a defender arrive from outside it and never touches him.
#
# ⚠️ SO DISCIPLINE HOLDS THE PATH AND FLAIR GOES LOOKING, and a lead blocker who has neither
# runs in front of nobody. This is the same three-part model the carrier's moves use, one job
# to the side: willingness decides whether he leaves the path, the block contest decides
# whether it was worth it.
LEAD_HUNT_RADIUS = 8.5           # ...and how wide he looks when he has decided to go find one
LEAD_BLOCK_OFF_WEIGHT = 1.6      # yards off the path are worth this many yards up it
LEAD_PATH_DEPTH = 12.0           # how far up the runner's path he looks: the second level and the safeties' depth
LEAD_ESCORT_AHEAD = 4.5          # with nobody on the path, how far in front of the ball he runs
LEAD_ESCORT_SIDE = 1.0           # ...and how far off its lane, so he is not in the runner's way


def carrierHeading(pic, carrier, call=None):
    """Where the ball is going, as a unit vector.

    ⚠️ A LEAD BLOCKER LEADS THE RUNNER, so the only thing that defines "in the way" is the
    runner's own path -- and on a sweep that path is nothing like the called gap. Reading it
    off the CALL rather than off his velocity is what makes it usable at the snap, when he has
    barely moved and his velocity says nothing about where he is headed.

    ⚠️ AND IT COMES FROM THE BLOCKER'S OWN SCRIPT, NOT FROM THE CARRIER'S HEAD. This used to
    read `carrier.objective` -- one player reaching into another to find out where he meant to
    go. A blocker knows where the ball is going because HE WAS IN THE HUDDLE; that is what a
    play call IS. A defender has no call to read, so he falls back to the carrier's motion,
    which is exactly the asymmetry the whole design rests on.
    """
    aim = (carrier.x + 10.0, carrier.y)
    if call is not None and getattr(call, 'kind', None) == 'run':
        gapY = GAPS.get(call.gap, 0.0)
        # ⚠️ THE CALL SAYS WHERE A SWEEP IS GOING UNTIL HE CAN SEE IT HAS TURNED (Film Room 1029). Read off the call to
        # the landmark fifteen yards wide, the lead kept running for the sideline after the runner had turned upfield
        # at eight; once the runner is going upfield more than across -- or is through the line -- his motion says it.
        turned = SWEEP_LEAD_TO_CORNER and ((carrier.vxs > abs(carrier.vys) and _m.hypot(carrier.vxs, carrier.vys) > 1.0)
                                           or carrier.x >= pic.los + RUN_THROUGH_YARDS)
        if turned and call.concept == 'sweep':
            aim = (carrier.x + carrier.vxs, carrier.y + carrier.vys)
        elif call.concept == 'sweep' and abs(carrier.y) < SWEEP_AIM_WIDTH - 1.0:
            sgn = 1.0 if gapY >= 0.0 else -1.0
            aim = (pic.los + SWEEP_AIM_DEPTH, sgn * SWEEP_AIM_WIDTH)
        else:
            aim = (carrier.x + 10.0, gapY)
    elif abs(carrier.vxs) + abs(carrier.vys) > 0.5:
        aim = (carrier.x + carrier.vxs, carrier.y + carrier.vys)
    dx, dy = aim[0] - carrier.x, aim[1] - carrier.y
    n = _m.hypot(dx, dy)
    return (dx / n, dy / n) if n > 1e-6 else (1.0, 0.0)


def inTheWay(field, carrier, r, call=None):
    """(how far up the path he stands, how far off it) -- or None if he is not on it."""
    hx, hy = carrierHeading(field, carrier, call)
    ax, ay = r.x - carrier.x, r.y - carrier.y
    along = ax * hx + ay * hy
    off = abs(-ax * hy + ay * hx)
    if along < 0.0 or off > LEAD_BLOCK_CORRIDOR:
        return None
    return (along, off)


# Who a receiver walls off on a run: the man covering him, which is the coverage map's pairing.
BASE_STALK = {'wr1': 'cb1', 'wr2': 'cb2'}   # the base set's own crack/stalk rules
# ⚠️ WIDENED WITH THE STAGGER (`OL_OFF_THE_BALL`): a tackle now sets 1.2 behind the ball, which is still on the
# line; the shallowest back is the I's lead back at 2.2 (`LEAD_BACK_DEPTH`), so the cut sits between them.
INLINE_DEPTH = 1.7               # a blocker set within this of the ball is on the line, not behind it
# The other half of the same pairing: who each named defender is responsible for until he reads
# otherwise. The safety is deliberately absent -- his man is the quarterback, who never releases,
# which is what makes him the free one.
_MARK_BY_DEFENDER = {'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te', 'lb': 'rb'}
@dataclass
class LeadBlock(Objective):
    """Block the second level: whoever is coming to fill, not who is on the line.

    ⚠️ SOMEBODY HAS TO ACCOUNT FOR THE LINEBACKER OR THE RUN GAME IS FIVE ON SIX. The
    offensive line pairs against the five men on the line, which leaves the second level
    unblocked by construction -- measured, the entire front engaged cleanly and an unblocked
    backer standing 2.9 yards from the handoff stuffed 82.9% of carries on his own. The
    tight end and the receivers are the men who are free to take him, which is what they do
    on a real running play.

    ⚠️ HE PICKS HIS OWN MAN. This used to be decided FOR THE UNIT by `assignLeadBlocks`, a
    coordinator that reached into other players and set their assignments -- which is not
    something one man can do to another, and which measured **0 calls over 240 carries** by the
    time it was deleted: the lead blocker had already started choosing for himself. It was also
    the one thing stopping objectives deciding off a `Picture`, since a decision must not mutate
    anybody else.
    """
    gapY: float = 0.0
    committed: Optional[str] = None
    # ⚠️ A RECEIVER DOES NOT LEAD THE BALL, HE STALKS THE MAN OVER HIM (owner, 2026-09-08:
    # *"the receivers just seem to run parallel to the LOS at the start of the play instead of
    # running downfield and trying to block and clear out the corners"*). Leading the ball is
    # right for a back or a tight end who starts NEXT to it; for a man split eighteen yards wide
    # it points him at the middle of the field, so he runs across the formation instead of at
    # his corner. Measured over the first three ticks of a run, receivers travelled 14.0 and
    # 12.7 yards LATERALLY against 2.7 and 3.1 downfield, and blocked the linebacker 32 times
    # and a corner NEVER. `stalk` pins him to his own man, which is the same WR-CB pairing the
    # coverage map already uses.
    stalk: Optional[str] = None
    # ⚠️ A PULLING LINEMAN RUNS FLAT BEHIND THE LINE FIRST (2026-09-26, the counter). Sent straight
    # at the hole like a back, a guard pulling across went FORWARD into the defense from where he
    # stood and stalled a yard and a half past the line. He opens, runs behind his own line's
    # heels to the hole, and only then turns up and leads.
    pull: bool = False
    pulled: bool = False

    def intent(self, a, field) -> str:
        if self.pull and not self.pulled and not a.engagedWith:
            return 'pull'
        return 'seal' if a.engagedWith else ('stalk' if self.stalk else 'lead')

    def arrive(self, a, field) -> bool:
        """⚠️ A PULLER RUNS THROUGH HIS TURN, HE DOES NOT STOP ON IT (owner, 2026-10-04: *"we need to make sure the
        blockers who are pulling are moving correctly as well"*). The turn-up point was a spot he arrived at, so the
        braking law slowed him into it -- 3.7 yd/s pulling, 2.3 at the turn (`puller_one.py`) -- and he came upfield at
        a walk. He keeps his speed through it and bends upfield."""
        return not (self.pull and not self.pulled and PULL_RUNS_THROUGH)

    def _pullDepth(self, a, field) -> float:
        """How deep he pulls: `PULL_DEPTH` behind the line, or a body behind the deepest man still between him and his
        turn on a sweep (`PULL_CLEARS_THE_LINE`).

        ⚠️ THE SECOND PULLER RAN INTO HIS OWN PIN (owner, Film Room 2026-10-04: *"the second OL puller always seems to run
        into the HB or the TE on the end and isnt really effective at all"*). The wing's block on the end is driven back
        toward the depth he pulls at, and the guard, a step behind the tackle, met it head on. The back's stretch already
        keeps clear of the same bodies this way (`SWEEP_PATH_CLEARS_THE_LINE`); a man pulling with him -- the other
        puller -- is not in his way."""
        depth = field.los - PULL_DEPTH
        call = getattr(a, 'playCall', None)
        if not (PULL_CLEARS_THE_LINE and call is not None and getattr(call, 'concept', None) == 'sweep'):
            return depth
        sgn = 1.0 if self.gapY >= a.y else -1.0
        real = getattr(field, 'field', field)
        pulling = {m.slot for m in real.side(a.side)
                   if isinstance(liveObjective(m), LeadBlock) and liveObjective(m).pull}
        everyone = field.everyone() if hasattr(field, 'everyone') else list(getattr(field, 'actors', {}).values())
        inWay = [m for m in everyone if m.slot != a.slot and m.slot not in pulling
                 and (m.slot in _FRONT_BODIES or m.slot in INLINE_MAN)
                 and (m.y - a.y) * sgn > -BODY_RADIUS and (self.gapY - m.y) * sgn > -2.0 * BODY_RADIUS
                 and abs(m.x - field.los) < 3.0]
        if inWay:
            depth = min(depth, min(m.x for m in inWay) - 3.0 * BODY_RADIUS)
        return depth

    def _otherPullersMen(self, a, field) -> set:
        """The men another pulling lineman has already taken."""
        real = getattr(field, 'field', field)
        out = set()
        for m in real.side(a.side):
            j = liveObjective(m)
            if m.slot != a.slot and isinstance(j, LeadBlock) and j.pull and j.committed:
                out.add(j.committed)
        return out

    def desire(self, a, pic) -> str:
        """Stay in front of the ball, or go and find somebody to hit.

        ⚠️ A STALKING RECEIVER HAS NO DECISION TO MAKE. His man is the one over him and that
        is the whole assignment, so the want belongs to the man leading the ball -- the one
        with a path to stay on and a temptation to leave it.
        """
        if self.stalk:
            return 'path'
        d = max(0.0, min(1.0, (float(getattr(a, 'discipline', 80.0)) - 60.0) / 40.0))
        return 'hunt' if flairOf(a) > d else 'path'

    def target(self, a, field, at):
        # ⚠️ HE RUNS THE RUNNER'S PATH AND CLEARS IT, HE DOES NOT HUNT (owner, 2026-09-08:
        # *"lead blocking should mean run the same direction the runner is going and clear out
        # any unblocked defenders on that path, not make a bee line for the only unblocked
        # player"*). Committing to a man and running at him is what made the tight end cross the
        # formation on every left-side run: he took the LINEBACKER on 300 of 300 carries, because
        # the linebacker aligns at y=+2.0 whichever way the play goes and was the only candidate
        # inside the corridor. A lead blocker is not solving an assignment problem; he is running
        # in front of the ball, and the man he blocks is whoever turns up there.
        if self.pull and not self.pulled and not a.engagedWith:
            # ⚠️ HE STARTS HIS TURN BY WHERE HIS MOMENTUM WILL CARRY HIM (`turnDrift`, as the back's sweep does). The second
            # puller, clear of the pin and running free at 5.5-6 yd/s, reached his turn and could only bend wide on his
            # grip: he drifted outside behind the line until 2.2 s and blocked nobody (`puller_one.py`).
            early = (_m.hypot(a.vxs, a.vys) ** 2 / (2.0 * max(1e-6, gripOf(a.agility)))) if PULL_TURN_LEADS else 0.0
            if abs(a.y - self.gapY) > PULL_TURN_WIDTH + early:
                return (self._pullDepth(a, field), self.gapY)
            self.pulled = True
        carrier = field.get(field.ballCarrier) if field.ballCarrier else None
        if self.stalk:
            d = field.get(self.stalk)
            if (DOWNFIELD_WORK and d is not None and carrier is not None and carrier is not a
                    and (d.engagedWith not in (None, a.slot) or getattr(d, 'downFor', 0.0) > 0.0)):
                d = None                          # somebody else has walled him, or he is down: find other work
            if d is not None:
                self.committed = self.stalk
                if carrier is None or carrier is a:
                    return (d.x, d.y)
                if BLOCK_BREAKDOWN:
                    return breakDownSpot(a, d, carrier.x, carrier.y, _blockLead(a, d, field))
                # get between him and the ball, which is what walling a corner off IS
                vx, vy = carrier.x - d.x, carrier.y - d.y
                n = _m.hypot(vx, vy)
                step = BODY_RADIUS * 1.3
                return (d.x + vx / n * step, d.y + vy / n * step) if n > 1e-6 else (d.x, d.y)
        if carrier is not None and carrier is not a:
            call = getattr(a, 'playCall', None)
            hx, hy = carrierHeading(field, carrier, call)
            # (once the runner is going upfield more than across he has turned the corner -- seen in his motion, not
            # read from his head -- and the lead is the ordinary one again, in front of him: 1029)
            turned = carrier.vxs > abs(carrier.vys) and _m.hypot(carrier.vxs, carrier.vys) > 1.0
            sweepLead = (SWEEP_LEAD_TO_CORNER and call is not None and getattr(call, 'kind', None) == 'run'
                         and getattr(call, 'concept', None) == 'sweep' and carrier.x < field.los + RUN_THROUGH_YARDS
                         and not turned)
            sgn = 1.0 if (call is not None and GAPS.get(getattr(call, 'gap', ''), 0.0) >= 0.0) else -1.0
            # a man a teammate is assigned to (the receiver stalking his corner) is not his to hunt
            taken = assignedMen(field, a)
            wide = LEAD_HUNT_RADIUS if self.desire(a, field) == 'hunt' else LEAD_TAKE_RADIUS

            def eligible(r):
                if r is None or r is carrier or getattr(r, 'downFor', 0.0) > 0.0:
                    return None
                if r.engagedWith not in (None, a.slot) or (r.slot in taken and r.slot != self.committed):
                    return None
                toBall = _field.distance(r.pos, carrier.pos)
                if _field.distance(r.pos, a.pos) > toBall + 3.0:
                    return None                   # he gets to the ball before I get to him
                if sweepLead:
                    # ⚠️ ON A SWEEP HIS MAN IS WHOEVER IS COMING FOR THE RUNNER (1076), on the side the play is going
                    # -- the far side of the BALL is the backside (1029) -- and not one already behind the play.
                    if r.x < carrier.x - SWEEP_GIVE_UP_YARDS or r.y * sgn < -GAP_WIDTH:
                        return None
                    if self.pull and r.slot in self._otherPullersMen(a, field):
                        # ⚠️ THE SECOND PULLER TAKES THE NEXT MAN (owner, Film Room 2026-10-04: the second puller *"isnt
                        # really effective at all"*). He went for the man the first puller already had -- the end -- and
                        # once that block was made had nobody: the guard blocked on 30 of 100 sweeps, the tackle 65 of 83.
                        return None
                    if self.pull and SWEEP_PULLER_ATTACKS:
                        if r.x - field.los > SWEEP_EDGE_SECOND_LEVEL:
                            return None
                        return _field.distance(r.pos, a.pos)
                    if toBall > 1.5 * LEAD_HUNT_RADIUS:
                        return None
                    return _field.distance(r.pos, a.pos) + 0.5 * toBall
                # ⚠️ OTHERWISE HE CLEARS THE RUNNER'S PATH, AND THE PATH GOES TO THE SECOND LEVEL (Film Room 1006: *"the
                # HB also just kind of looks around for someone to block and never gets to the second level to engage
                # a linebacker"*). He took only a man within a few yards of a spot 2.8 yards ahead of the ball, so the
                # linebacker filling five yards downfield was never his, and with nobody that close he stood in the
                # runner's lap. His man is the FIRST one on the runner's path, out to the safeties -- still on the
                # path, not anywhere on the field, which is the 300-of-300 trap (owner, 2026-09-08).
                ax, ay = r.x - carrier.x, r.y - carrier.y
                along = ax * hx + ay * hy
                off = abs(-ax * hy + ay * hx)
                if along < -BODY_RADIUS or along > LEAD_PATH_DEPTH or off > wide:
                    return None
                return along + LEAD_BLOCK_OFF_WEIGHT * off

            near = None
            cur = field.get(self.committed) if self.committed else None
            if cur is not None and eligible(cur) is not None:
                near = cur                        # he stays on his man while his man is still the job
            else:
                best = None
                for r in field.side(DEFENSE):
                    sc = eligible(r)
                    if sc is not None and (best is None or sc < best[0]):
                        best = (sc, r)
                near = best[1] if best is not None else None
            if near is None and DOWNFIELD_WORK and not sweepLead:
                work = downfieldWork(a, field, mine=self.committed, escort=False)
                if work is not None and work[1] is not None:
                    near = field.get(work[1])
            if near is None:
                # ⚠️ NOBODY YET: HE GOES AHEAD OF THE BALL, OFF ITS LANE, AND KEEPS CLIMBING (1006, 1029). Holding a
                # spot 2.8 yards in front of the runner put him in the runner's way, and on a sweep the corner spot
                # slid to the sideline with nobody there. He escorts a few yards ahead, a yard off the lane -- on a
                # sweep, upfield of it -- so the first man to show is in front of him.
                self.committed = None
                if sweepLead and self.pull and PULL_TURNS_UP:
                    # ⚠️ A PULLER WITH NOBODY YET TURNS UP THE ALLEY (owner, 2026-10-04: *"make sure the blockers who are
                    # pulling are moving correctly"*). Escorting the stretch he ran sideways two yards behind the line out
                    # to ten wide and never went upfield (`puller_one.py`). He turns up through the hole he pulled to,
                    # to the linebackers' depth, and the men flowing to the corner meet him there.
                    return (field.los + SWEEP_EDGE_SECOND_LEVEL, a.y + sgn * BODY_RADIUS)
                if sweepLead:
                    px, py = (-hy, hx) if -hy >= 0.0 else (hy, -hx)          # the upfield side of the stretch
                else:
                    side = 1.0 if (a.x - carrier.x) * -hy + (a.y - carrier.y) * hx >= 0.0 else -1.0
                    px, py = -hy * side, hx * side
                # ⚠️ AND A LEAD WHO IS BEING CAUGHT GETS OUT OF THE LANE (1029: the runner ran him down and the two
                # overlapped for half a second). The closer the runner is behind him, the further off the lane he goes.
                ahead = (a.x - carrier.x) * hx + (a.y - carrier.y) * hy
                sideOff = LEAD_ESCORT_SIDE + 0.5 * max(0.0, LEAD_ESCORT_AHEAD - ahead)
                return (carrier.x + hx * LEAD_ESCORT_AHEAD + px * sideOff,
                        carrier.y + hy * LEAD_ESCORT_AHEAD + py * sideOff)
            self.committed = near.slot
            d = near
        else:
            d = field.get(self.committed) if self.committed else None
            if d is None or d.engagedWith not in (None, a.slot):
                return (field.los + 3.0, a.y)
        # ⚠️ HE LEADS HIS MAN. Targeting the frozen snapshot chases where the defender WAS,
        # and a second-level defender is himself moving to the ball -- so the blocker closes
        # and never arrives. Measured, the tight end went 9.18 yards to 3.60 and stalled
        # there against a 2.4-yard engage radius, so the LINEBACKER WAS FREE ON EVERY TURN OF
        # EVERY CARRY and made 60% of all tackles at a mean depth of 0.75 yards. `PursueBall`
        # already anticipates for exactly this reason; a blocker needs it more, because he
        # has to get THERE rather than merely near.
        dx, dy = at(d.slot)
        dx += d.vxs * leadSeconds(a, field)
        dy += d.vys * leadSeconds(a, field)
        # ⚠️ HE GETS BETWEEN HIS MAN AND THE BALL. Aiming a body PAST him and away from the
        # hole is a DRIVE aim, and it only works on a man who is coming at the hole: on a sweep
        # the corner runs downhill INSIDE while this sent the receiver outside and four yards
        # beyond him, so the two crossed without meeting. Reported as the receivers blowing
        # right by the corners, and measured -- the force defender was blocked on 0% of sweeps
        # while making 91% of the tackles. A block is standing in his path, which is a point
        # BETWEEN him and the ball, not a point behind him.
        carrier = field.get(field.ballCarrier) if field.ballCarrier else None
        if carrier is not None and carrier is not a and BLOCK_AS_IMPEDIMENT and BLOCK_BREAKDOWN:
            return breakDownSpot(a, d, carrier.x, carrier.y, _blockLead(a, d, field))
        if carrier is not None and carrier is not a and BLOCK_AS_IMPEDIMENT:
            vx, vy = carrier.x - dx, carrier.y - dy
            n = _m.hypot(vx, vy)
            if n > 1e-6:
                step = BODY_RADIUS * 1.3
                return (dx + vx / n * step, dy + vy / n * step)
        away = 1.0 if dy >= self.gapY else -1.0
        return (dx + 0.5, dy + away * GAP_WIDTH)


# ⚠️ ON A RETURN EVERYBODY ELSE TURNS AND BLOCKS (owner, 2026-09-30, Film Room 1049: *"everyone just rushes at the
# person with the ball... everyone else on defense needs to turn upfield and try to block"*). After a turnover the
# returner's teammates were handed `LeadBlock`, a run play's lead blocker, whose answer to an empty path is to run a
# few yards in front of the ball -- so all ten converged on the man with it. A return block is a stalk on a man of
# his own choosing: somebody coming for the returner whom he can get to before that man gets there, not already
# taken by a teammate, and not behind the returner (blocking a man from behind is a clip). He sets up between that
# man and the ball (`breakDownSpot`, as a receiver's stalk does). With nobody left to take he runs upfield on his own
# side of the ball, as the convoy.
RETURN_THREAT_YARDS = 25.0       # a man this far from the returner is not yet a threat worth leaving the convoy for
RETURN_CLIP_YARDS = 1.0          # ...and one this far behind the returner can only be blocked from behind
RETURN_ESCORT_AHEAD = 6.0        # the convoy runs this far in front of the ball
RETURN_ESCORT_WIDE = 3.0         # ...and this far to his own side of it


@dataclass
class ReturnBlock(LeadBlock):
    """Pick a man coming for the returner and get between him and the ball; otherwise lead the return."""
    looksLike: str = 'LeadBlock'

    def intent(self, a, field) -> str:
        return 'seal' if a.engagedWith else ('block' if self.stalk else 'escort')

    def desire(self, a, pic) -> str:
        return 'path'

    def _eligible(self, a, field, c, hx, hy, p, taken) -> bool:
        if p is None or p is c or getattr(p, 'downFor', 0.0) > 0.0:
            return False
        if p.engagedWith not in (None, a.slot) or (p.slot in taken and p.slot != self.stalk):
            return False
        if (p.x - c.x) * hx + (p.y - c.y) * hy < -RETURN_CLIP_YARDS:
            return False                          # behind the returner: past him already
        toBall = _m.hypot(p.x - c.x, p.y - c.y)
        return toBall <= RETURN_THREAT_YARDS and _m.hypot(p.x - a.x, p.y - a.y) <= toBall + 3.0

    def target(self, a, field, at):
        c = field.get(field.ballCarrier) if field.ballCarrier else None
        if c is None:
            # ⚠️ A KICK IS STILL IN THE AIR (`punt`): nobody has it yet, and the man they are blocking for is the returner
            r = getattr(getattr(field, 'field', field), 'returner', None)
            c = field.get(r) if r and r != a.slot else None
        if c is None or c is a:
            return super().target(a, field, at)
        hx, hy = carrierHeading(field, c, None)
        taken = assignedMen(field, a)
        cur = field.get(self.stalk) if self.stalk else None
        if not self._eligible(a, field, c, hx, hy, cur, taken):
            best, bestScore = None, None
            for p in field.side(DEFENSE):
                if not self._eligible(a, field, c, hx, hy, p, taken):
                    continue
                score = _m.hypot(p.x - a.x, p.y - a.y) + 0.5 * _m.hypot(p.x - c.x, p.y - c.y)
                if bestScore is None or score < bestScore:
                    best, bestScore = p, score
            self.stalk = best.slot if best is not None else None
        if self.stalk:
            return super().target(a, field, at)
        side = 1.0 if (a.x - c.x) * -hy + (a.y - c.y) * hx >= 0.0 else -1.0
        return (c.x + hx * RETURN_ESCORT_AHEAD - hy * side * RETURN_ESCORT_WIDE,
                c.y + hy * RETURN_ESCORT_AHEAD + hx * side * RETURN_ESCORT_WIDE)


# ⚠️ A SWEEP IS A DIFFERENT PLAY, NOT AN EMERGENT BOUNCE (owner, 2026-09-06, and this file
# said so before he did: "a sweep or a toss is a different PLAY... widening `DAYLIGHT_LANES` to
# make contain pay would be fitting the carrier to justify the defender").
#
# ⚠️ AND IT IS WHAT THE PERIMETER IS FOR. Every carry in this league was a north-south collision
# at the called hole -- the ball never travelled wider than 9.3 yards from centre against a
# sideline at 26.6, so `Contain` had nothing to contain and `inBounds` never fired. The run
# game had ONE DIMENSION; this is the second.
#
# ⚠️ THE READ IS "IS THE EDGE THERE", NOT A TIMER. He stretches the play until either he has
# won the corner -- nobody left outside him -- or somebody has clearly beaten him to it, and
# then he turns up. A sweep that always turns at the same depth is a scripted path, which is
# the thing this engine keeps replacing.
SWEEP_AIM_WIDTH = 15.0           # how wide he stretches it before turning up
SWEEP_AIM_DEPTH = -1.0           # ...and how deep, relative to the line: he loses ground first
SWEEP_GIVE_UP_YARDS = 2.5        # beaten this far to the outside and he cuts it back up


# ⚠️ THREE SWEEP FIXES (owner, 2026-09-30, Film Room 1007/1018/1028/1038/1076/1146/1410: *"the HB gets lost and gets in
# the way of the runner and doesnt block anyone... the runner sometimes runs into their own blockers... when the
# runner gets to the edge, they seem to hesitate and take a long time to actually turn upfield when theres clear room
# in front of them"*). Traced on 1076:
#   * the lead back aimed 2.8 yards ahead of the runner along his heading -- and while the runner stretches sideways
#     behind the line that spot is BESIDE him at his own depth, so the back stepped across his path (the runner fell to
#     1.1 yd/s) and, with nobody near a spot behind the line, never took anyone;
#   * the edge read counted every unblocked man wider than the runner however deep he was, so a corner fifteen yards
#     downfield kept him stretching along the line of scrimmage to ten yards wide;
#   * and once he turned up his lane was still the called gap, five yards inside him, so he steered diagonally back at
#     his own line until he was through it.
SWEEP_LEAD_TO_CORNER = True      # the lead back leads to the corner and takes the man who shows there (`LeadBlock`)
SWEEP_EDGE_AT_THE_CORNER = True  # only a man near enough the line to squeeze the turn sets the edge (`edgeIsWon`)
SWEEP_TURN_KEEPS_LANE = True     # turned up, his lane is where he turned (`CarryTheBall`)
SWEEP_GOES_WITH_THE_BALL = True  # a sweep back who has the ball does not finish the walk to the mesh landmark
SWEEP_PATH_CLEARS_THE_LINE = True  # the stretch runs behind his own blocks, not along their backs
SWEEP_FOLLOWS_THE_LEAD = True    # a patient back stays on his leading blocker's hip until the block is made
# ⚠️ HE BENDS THE CORNER, HE DOES NOT SQUARE UP TO IT (2026-10-03, `bdb2019_end_run_race.py`). Turned up, he ran his lane
# straight at the line and only read the field once through it, so he crossed it 4 yards further inside than an NFL back
# at 23 degrees off upfield against the NFL's 49 -- and the NFL back holds that diagonal for two seconds, racing the
# pursuit for the sideline. Once he has turned the corner he reads the ground at once (`_steerForGround`), as a
# quarterback out of the pocket does: the bend is whatever the defense in front of him leaves.
SWEEP_TURN_READS_GROUND = True
SWEEP_TURNS_ON_GROUND = False     # ...and he turns up when stretching further would not buy him more ground (`CarryTheBall`)
SWEEP_TURNS_OFF_A_BLOCK = True    # ...he turns up off a block right in front of him (`CarryTheBall`)
# ⚠️ FIRST TRIED BEFORE THE DEFENSE FLOWED, AND IT DID NOTHING (400 sweeps): crossing heading 23 -> 24, ypc 5.48 -> 5.97.
# Free to read the field, he still found the ground straight up it -- nothing in front of him was racing to the corner,
# so the bend bought nothing.
# ⚠️ ON AGAIN ONCE THE DEFENSE FLOWED (2026-10-03): with linebackers racing to the corner (`FLOW_FIT_TRACKS_BALL`,
# `READ_SHUFFLES_WITH_FLOW`) the ground read bends him outward as the NFL back does -- 39-54 degrees after the line
# against the NFL's 49-42, the nearest pursuers inside and in front at 4.5 yd/s (NFL 5.0).
# ⚠️ A REACH NOT YET WON IS STILL THE EDGE (2026-10-03). The edge read skipped every engaged defender, so a back whose
# edge defender was on the tight end read the corner as his and turned up 9.6 yards outside the ball at 2.7 s, where
# the NFL back is 13.2 yards out at 3.2 s. Which side the blocker is on decides it: sealed OUTSIDE by a man inside him
# (a kick-out, the receiver walling off the corner) the lane is inside the block and he turns up into it; pinned by a
# man level with or outside him, the pair is in the way and the corner is outside the blocker (`edgeIsWon`).
SWEEP_BLOCKED_EDGE_COUNTS = True
SWEEP_LEAD_WAIT_YARDS = 5.0      # ...a teammate this close ahead toward the corner, still running outside
SWEEP_LEAD_PACE = 0.4            # ...at this share of the runner's top speed or better: a lead, not a man walking to a block
# ⚠️ A PATIENT BACK RUNS AT THE SPEED OF THE PLAY (owner, 2026-10-04: *"yes build the reading pace"*;
# `bdb2019_back_speed.py`). NFL backs run a carry well under their top speed until they have chosen -- 6.2-6.5 yd/s on an
# end run and 4.3-4.7 inside, a second after the handoff -- where ours ran flat out (7.4-7.7 and 5.3-5.6); on their best
# moment the two match (p90 9.1 against 8.9). Flat out, a toss back outran his own blocks and the linebackers to the
# corner (a linebacker outside and in front of him two seconds in: 2%, NFL 73%) and an inside back hit the line before
# the read was due.
# ⚠️ IT IS NOT THE SPEED HE CAN STILL CUT FROM, which was built first and measured inert: on his grip a yard's sidestep
# takes half a second, so that cap only bites within about four yards of a man (21-52 yd/s elsewhere). What he waits
# for is the BLOCKS. Inside, he presses the hole to reach the line when his read is due (`GAP_READ_SECONDS` after the
# mesh), not before the line has blocked anybody; on a sweep he lets the man leading to the corner get out in front of
# him (`_sweepLead` takes over once he is). Only a patient back does it -- discipline over flair, the same split
# `_sweepLead` reads -- and once he has chosen (committed, or turned up) he opens up.
CARRIER_READING_PACE = True
# ⚠️ A BLOCK IS ONE SOLID THING (owner, 2026-09-30, Film Room 1410: *"the runner runs between a blocker and the
# defender being blocked"*). Each man was a body and the space between them was air, so with the pair 1.7 yards apart
# centre to centre a runner fit through the gap their arms were filling -- 17% of 400 carries went between a blocker and
# his man at least once. The stretch between two engaged men is a wall: anybody else stops going INTO it and keeps
# whatever part of his run goes along it, the same slip `resolveBodies` gives a body.
BLOCKS_ARE_WALLS = True
# the bodies that make up the line of scrimmage: both lines and the two ends (`onTheLine` is stamped on the defense only)
_FRONT_BODIES = frozenset(('ol1', 'ol2', 'ol3', 'ol4', 'ol5', 'dl1', 'dl2', 'dl3', 'dl4', 'dl5', 'te', 'de'))


def turnDrift(a, sgn) -> float:
    """How far his momentum across the field carries him outward while he turns upfield."""
    lateral = max(0.0, a.vys * sgn)
    return lateral * lateral / (2.0 * max(1e-6, gripOf(a.agility)))


def edgeIsWon(field, a, sgn) -> float:
    """How much of the corner he has: >0 he is outside everyone, <0 somebody is outside him.

    ⚠️ A MAN DEEPER THAN HIS TURN IS NOT SETTING THE EDGE. Turning upfield from a sideways run takes him about one
    turning radius -- his speed squared over what his planted foot can redirect him by (`gripOf`) -- so a defender
    further downfield than that is not squeezing the corner, he is in the alley, and the runner meets him in the open
    field after the turn like anybody else."""
    worst = 99.0
    deep = None
    if SWEEP_EDGE_AT_THE_CORNER:
        deep = max(2.0 * BODY_RADIUS, a.currentSpeed ** 2 / max(1e-6, gripOf(a.agility)))
        # ⚠️ AND THE CORNER IS OUTSIDE THE END OF THE LINE. Counting only the men near enough to squeeze him, a runner
        # whose whole front was engaged read the edge as his at two yards wide -- inside his own tackle -- and turned up
        # into the line's blocks. The corner is outside the last bodies that aligned in the front, on his side.
        everyone = field.everyone() if hasattr(field, 'everyone') else list(getattr(field, 'actors', {}).values())
        end = max(((m.y * sgn) for m in everyone if m.slot in _FRONT_BODIES
                   and abs(m.y) < SWEEP_AIM_WIDTH - 1.0 and abs(m.x - field.los) < 3.0 and m.slot != a.slot),
                  default=0.0)
        # ⚠️ HE STARTS THE TURN BEFORE THE CORNER, by as far as his momentum across the field will carry him while he
        # turns (Film Room 1410: turning only once he was outside, he swung three yards wider and fell from 7.5 to 2.0
        # yd/s before he was going upfield). That is his sideways speed squared over twice what his planted foot can
        # take off it (`gripOf`).
        drift = turnDrift(a, sgn)
        if a.y * sgn + drift < end + BODY_RADIUS:
            return a.y * sgn + drift - end - BODY_RADIUS
    for d in field.side(DEFENSE):
        dy = d.y
        if d.engagedWith is not None:
            b = field.get(d.engagedWith) if hasattr(field, 'get') else None
            # sealed outside by a man inside him (a kick-out, a receiver walling off the corner): the lane is inside
            # that block and he turns up into it. Pinned by a man level with him or outside him (a reach not yet won),
            # the pair is in the way and the corner is outside the BLOCKER.
            if not SWEEP_BLOCKED_EDGE_COUNTS or b is None or (d.y - b.y) * sgn > 0.0:
                continue                      # a sealed man cannot set an edge
            dy = d.y if (d.y - b.y) * sgn >= 0.0 else b.y
        if d.x < a.x - SWEEP_GIVE_UP_YARDS:
            continue                          # behind the play; he is chasing, not containing
        # ⚠️ THE TURN IS AT THE LINE, SO THE CORNER IS MEASURED FROM THERE WHILE HE IS DEEP (2026-10-03). Measured from
        # the back, a toss caught 6.4 yards behind the line put the whole defense further ahead of him than his turn,
        # read the corner as his the moment he had the ball, and turned him up from the backfield.
        ref = max(a.x, field.los - SWEEP_TURN_FROM_LINE) if SWEEP_TOSS else a.x
        # ⚠️ ...AND THE CORNER REACHES THE SECOND LEVEL (2026-10-03). The edge defenders line up four and a half yards off
        # the ball, outside a turning-radius window, so a back with the toss read nobody at the corner and turned up from
        # the backfield while those men were flowing to it. A man outside him anywhere up to the linebackers' depth is in
        # his way to the corner; the alley starts past them (`SWEEP_EDGE_SECOND_LEVEL`).
        window = deep + (SWEEP_EDGE_SECOND_LEVEL if SWEEP_TOSS else 0.0) if deep is not None else None
        if window is not None and d.x - ref > window:
            continue                          # downfield of the turn: the alley, not the corner
        worst = min(worst, (a.y - dy) * sgn)
    return worst


@dataclass
class CarryTheBall(Objective):
    """Aim at the called gap, and cut if it is not there.

    ⚠️ THE READ IS THE RUN. A back who runs at his called hole whatever happens is a
    yardage draw with extra steps; what makes a carry a carry is that the hole he was given
    can close and a better one can open beside it. He commits after `GAP_READ_SECONDS` --
    before that he is still pressing the line and can still cut.
    """
    gap: str = 'B-right'
    committed: bool = False
    meshSeconds: float = MESH_SECONDS  # play clock at which he reaches the mesh
    tookIt: bool = False
    concept: str = 'inside'          # 'inside' or 'sweep'
    turnedUp: bool = False           # the sweep has stopped stretching
    mesh: Optional[Tuple[float, float]] = None   # the called landmark, fixed at the snap
    goingOut: bool = False           # the clock matters and he has turned for the boundary
    following: bool = False          # he is running behind a lead blocker (`followPoint`)
    onHip: Optional[str] = None      # the puller whose hip he is running on (`SWEEP_FOLLOWS_PULLER`)
    # ⚠️ A MAN WHO CAUGHT IT HAS NO CALLED HOLE; HIS LANE IS WHERE HE IS (2026-09-28, Film Room play
    # 1003). Handed the formation's nearest gap, a receiver who caught a screen nineteen yards wide was
    # given `D-left` eleven yards inside him and ran laterally into the defensive end. The gaps span
    # the line; nobody caught outside it has one. None is a handoff: the called gap is the lane.
    laneY: Optional[float] = None
    easing: bool = False             # he believes he is clear and has stopped spending his sprint (`_homeFree`)

    def intent(self, a, field) -> str:
        if field.clock < self.meshSeconds:
            return 'set' if self._drawSet(a, field) else 'mesh'
        if self.concept == 'sweep' and not self.turnedUp:
            return 'stretch'
        if not self.committed:
            return 'press'
        return 'free' if a.x - field.los >= RUN_THROUGH_YARDS else 'cut'

    def desire(self, a, pic) -> str:
        """Keep going, or cut back to the side with more daylight.

        ⚠️ HE COMPARES THE TWO SIDES, WHICH IS WHAT "MORE DAYLIGHT" MEANS (owner, 2026-09-09).
        Not "is the front side bad" -- a back does not stop because it is crowded, he goes the
        other way because it is emptier. So it is a comparison, and it needs a real margin
        (`CUTBACK_DAYLIGHT_EDGE`) or he would weave on noise.

        ⚠️ `vision` DECIDES WHETHER HE SEES IT AND `creativity` WHETHER HE TAKES IT. The
        unblocked men he counts come out of his own picture, so a back who cannot see the
        backside cannot want it -- which is the attribute doing work in the geometry rather
        than in a dice roll, the same shape as the runner-move model.
        """
        if not hasattr(pic, 'side') or a.currentSpeed < 1.0:
            return ''
        room = {1.0: 0.0, -1.0: 0.0}
        for sgn in room:
            clear = CUTBACK_LOOK_AHEAD
            for d in pic.side(DEFENSE):
                if d.engagedWith is not None:
                    continue
                ahead = d.x - a.x
                if ahead < -1.0 or ahead > CUTBACK_LOOK_AHEAD:
                    continue
                if (d.y - a.y) * sgn > 0.0 and abs(d.y - a.y) <= CUTBACK_LANE_WIDTH:
                    clear = min(clear, max(0.0, ahead))
            room[sgn] = clear
        going = 1.0 if a.vy >= 0.0 else -1.0
        gain = room[-going] - room[going]
        if gain < CUTBACK_DAYLIGHT_EDGE:
            return ''
        bold = max(0.0, min(1.0, (float(getattr(a, 'creativity', 80.0)) - 60.0) / 40.0))
        return 'cutback' if gain >= CUTBACK_DAYLIGHT_EDGE * (1.6 - 0.6 * bold) else ''

    def _drawSet(self, a, field) -> bool:
        """On a draw, is he still in his protection set? He holds it until the last moment he can
        leave and still reach the exchange on time at full effort.

        ⚠️ HE CREPT TO THE BALL AND TOOK IT STANDING (owner, 2026-09-26: *"the QB gives the ball to the
        RB immediately and the RB just stands there for almost a second before running"*). The draw's
        exchange sits about a yard and a half from where he lines up, and `pace` spread that over the
        whole drop -- under 2 yd/s for a second -- so he took the ball barely moving and needed most
        of another second to get going. A draw back sets like a protector, which is the lie, and
        leaves late enough to hit the exchange at speed. `timeToCover` is the engine's own inverse of
        how he moves, so the moment he goes is his, not a constant.
        """
        if self.concept != 'draw' or self.tookIt:
            return False
        at = self.meshAt(field)
        mx, my = self.meshPoint(a, field)
        need = timeToCover(a, _field.distance(a.pos, (mx, my)))
        return at - field.clock > need + getattr(field, 'sliceSeconds', 0.0)

    def meshPoint(self, a, field):
        return self.mesh if self.mesh is not None else meshPoint(field.los, a.y, self.gap)

    def arrive(self, a, field) -> bool:
        """He TIMES the mesh point and RUNS THROUGH everything after it.

        ⚠️ THE TWO HALVES ARE OPPOSITE AND BOTH MATTER. Before the handoff the mesh is a landmark
        he has to be at when the ball is -- that is `arrive=True`, and it is what lets `pace`
        throttle him. After it every aiming point is a place he is running THROUGH, and stopping
        on one is the trap `moveToward`'s docstring says has been rediscovered three times.
        ⚠️ Measured, that second half ALONE is inert (the speed profile is 34/32/22 either way).
        It is here because it is true, not because it moves a number -- and saying so stops it
        being rediscovered a fourth time.
        """
        # ⚠️ AND BEHIND A LEAD BLOCKER HE ARRIVES, he does not run through: pacing a step off the
        # blocker's heels is the point, and running through that spot is running up his back.
        withBall = SWEEP_GOES_WITH_THE_BALL and self.concept == 'sweep' and field.ballCarrier == a.slot
        # ⚠️ AND WHILE HE IS READING AT THE SPEED OF THE PLAY (`CARRIER_READING_PACE`): `pace` only throttles a man
        # who is arriving, so without this the reading pace was computed and ignored -- measured byte-identical.
        read = self._readingSpeed(a, field)
        return ((field.clock < self.meshAt(field) and not withBall) or (self.following and FOLLOW_PACES)
                or self.easing or (read is not None and read < a.topSpeed - 1e-6))

    def _homeFree(self, a, pic) -> bool:
        """Does he believe he has broken free of the whole defense: past the front, nobody he can see level
        with him or ahead of him, and nobody close enough to feel. A man behind him is not in his picture,
        which is the whole point -- he cannot see the pursuit that runs him down.

        ⚠️ LEVEL OR AHEAD, AT ANY WIDTH (owner, 2026-09-30, Film Room 1122/1305/1359/1502: *"the runner is
        easing up with the safety basically level or in front of them with a clear line to intercept"*). The
        first test asked whether a defender could reach the runner's line at the point ABEAM of himself, so a
        safety level and six yards across read as too late -- when his angle is to a point downfield, which the
        test never considered. Broken free means everybody is behind him.
        ⚠️ BEHIND HIM ON THE FIELD, NOT BEHIND HIS HEADING, AND READ OFF WHERE THEY ARE. Measured along his
        heading, a back angling for the sideline counted a safety downfield of him as 'behind' (1502); read
        through his picture, a safety level and four yards inside dropped out of a vision-72 field of view
        (1122). Which men he has already run past is something he knows, not something he has to see again:
        the owner's rule is that he has ACTUALLY broken free. The pursuit coming from behind is what he cannot
        know about, and this rule does not count it."""
        real = getattr(pic, 'field', pic)
        if not hasattr(real, 'side') or a.x - real.los < RUN_THROUGH_YARDS:
            return False
        if any(getattr(d, 'wrapping', None) == a.slot for d in real.side(DEFENSE)):
            return False                                   # somebody has hold of him: he is being tackled
        for d in real.side(DEFENSE):
            if getattr(d, 'downFor', 0.0) > 0.0:
                continue                                   # on the ground: out of the play for now
            if d.x - a.x > -2.0 * BODY_RADIUS or _m.hypot(d.x - a.x, d.y - a.y) <= SIGHT_NEAR:
                return False
        return True

    def _easedSpeed(self, a) -> float:
        """How fast he runs once he thinks he is clear: discipline keeps him sprinting, and the least
        disciplined stops spending the reserve at all and runs at his critical speed (`SPRINT_FATIGUE`)."""
        top = a.ratedTop
        cs = top * CRITICAL_SPEED_SHARE
        d = max(0.0, min(1.0, (float(getattr(a, 'discipline', 80.0)) - 60.0) / 40.0))
        return cs + (top - cs) * d

    def meshAt(self, field) -> float:
        """When the exchange can happen: the called moment, or when his quarterback gets there.

        ⚠️ HE IS WAITING FOR THE QUARTERBACK, AND THE DEADLINE WAS A CONSTANT (owner, 2026-09-24,
        found raising the launch to the back's speed profile). With a real launch the back reached
        the mesh at ~0.8s while the quarterback, dropping with his hips still coming round, needed
        ~1.05s to reach his spot -- so the back ran past his hands and one real run in forty was
        never handed off. A handoff is rehearsed between the two of them: he times it to his
        quarterback, not to a clock. That is his TEAMMATE'S timing, known from practice, which is
        why it reads the real field rather than a picture of the defense.
        """
        real = getattr(field, 'field', field)
        qb = real.get('qb') if hasattr(real, 'get') else None
        job = liveObjective(qb) if qb is not None else None
        if not isinstance(job, HandOff) or real.ballCarrier != 'qb':
            return self.meshSeconds
        spot = job.spot(real)
        if spot is None:
            return self.meshSeconds
        gap = _field.distance(qb.pos, spot)
        if gap <= HANDOFF_REACH * 0.5:
            return self.meshSeconds
        return max(self.meshSeconds, real.clock + timeToCover(qb, gap))

    def pace(self, a, field):
        """How long he has to reach the mesh. He cannot get there before the ball does.

        ⚠️ THIS REPLACES `MESH_SPEED_KEPT`, AND THE DIFFERENCE IS A DEADLINE AGAINST A
        MULTIPLIER. The old model let him accelerate flat out at the landmark and then cut 57%
        off his speed for arriving -- so the fastest thing he did all play was thrown away, and
        he crossed the line at 22% of top speed. He is not gathering, he is WAITING FOR THE
        QUARTERBACK: the exchange happens when the quarterback has turned, and no amount of leg
        speed moves that moment. So he throttles to the pace that puts him there on time and
        arrives STILL MOVING.

        ⚠️ IT IS THE SAME HOOK, FOR THE SAME REASON, AS THE RECEIVER'S. `pace` exists because a
        receiver "braked to a stop and caught the ball standing still". This is that failure one
        position over, and it had a constant bolted on instead of the hook.
        """
        at = self.meshAt(field)
        if field.clock >= at:
            read = self._readingSpeed(a, field)
            if read is not None and read < a.topSpeed - 1e-6 and a.heldTarget is not None:
                d = _m.hypot(a.heldTarget[0] - a.x, a.heldTarget[1] - a.y)
                return max(1e-3, d / max(0.5, read))
            if self.easing and a.heldTarget is not None:
                # ⚠️ HE EASES UP WHEN HE THINKS HE IS HOME FREE (owner, 2026-09-30: *"I can see less
                # disciplined players slowing up early because they think they're home free and getting
                # caught from behind"*). Paced at his eased speed toward his aiming point, which runs on
                # ahead of him, so he coasts rather than stops.
                eased = self._easedSpeed(a)
                if eased < a.topSpeed - 1e-6:
                    d = _m.hypot(a.heldTarget[0] - a.x, a.heldTarget[1] - a.y)
                    return max(1e-3, d / max(0.5, eased))
            return None
        return max(1e-3, at - field.clock)

    def target(self, a, field, at):
        self.easing = False
        # ⚠️ A PITCH IN THE AIR TO HIM IS A BALL HE PLAYS (`SWEEP_TOSS`), as every receiver does (`playTheBall`): left on
        # his path while it came, he kept accelerating past the spot it was led to and 9% of pitches came down just out
        # of his reach.
        real = getattr(field, 'field', field)
        if getattr(real, 'tossInFlight', None) == a.slot and real.ball is not None:
            spot = playTheBall(a, field, mine=True)
            if spot is not None:
                return spot
        # ⚠️ THE HANDOFF COSTS A BEAT, AND WITHOUT IT THE BACK TELEPORTS THROUGH THE FRONT.
        # Measured from the snap: tick 1 carried him to x=-1.28 and tick 2 to x=+4.70 --
        # from BEHIND the line to PAST it in one step, across a front sitting at x=+1.0. A
        # tick is 0.75s and he covers six yards in it, so at no tick boundary was any
        # defender inside the 1.2-yard tackle radius, `_runContact` never fired once in 500
        # carries, and the line phase was a clock rather than a contest.
        #
        # ⚠️ IT IS NOT A DELAY BOLTED ON TO FIX THE GEOMETRY -- it is what a handoff is. He
        # steps to the mesh point, which is BEHIND the line and toward the quarterback, and
        # only has the ball at the end of it. `moveToward` leaves him near-stationary there,
        # so the run at the hole is an ACCELERATION from the mesh: about three yards in the
        # next tick, which puts him AT the front instead of past it, where the men blocking
        # for him are the ones deciding whether he gets through.
        # ⚠️ ON A SWEEP, ONCE HE HAS IT HE GOES (owner, 2026-09-30, Film Room 1007: *"the runner pauses weirdly after
        # getting the ball"*). From the gun the exchange came at 0.31 s and he kept running to the mesh landmark until
        # its 0.75 s -- a spot less than a yard in front of his quarterback, so he ran into him and was held there. On
        # an inside run the step to the mesh is what times him to the line; a sweep has no line to time, only width.
        withBall = SWEEP_GOES_WITH_THE_BALL and self.concept == 'sweep' and field.ballCarrier == a.slot
        if field.clock < self.meshAt(field) and not withBall:
            if self._drawSet(a, field):
                return (a.x, a.y)
            return self.meshPoint(a, field)
        self.tookIt = True
        # ⚠️ HE READS ONCE AND COMMITS. Re-reading every tick is not a read, it is a drift:
        # each tick moved him one gap, so over two read ticks a called B-right run came out
        # at C-LEFT, three gaps away and on the other side of the center. A back presses,
        # picks, and goes.
        #
        # ⚠️ AND HE READS AFTER THE BLOCKS FORM, NOT AT THE SNAP. At tick zero nobody is
        # engaged, so every defender counts as filling and every interior gap reads stuffed
        # -- measured at the snap, B-right scored 3.00 and C-right 2.50 while the edge
        # scored 0.00, so EVERY called run cut outside. The hole is a fact about who is
        # blocked, which is not knowable until somebody blocks him.
        # ⚠️ THE SWEEP STRETCHES FIRST AND READS THE EDGE, then rejoins the ordinary carrier
        # steering -- so everything past the corner (daylight, moves, the tail) is the SAME
        # model a downhill run uses. A second carrier implementation is what this engine spent
        # the day deleting.
        if self.concept == 'sweep' and not self.turnedUp:
            sgn = 1.0 if GAPS.get(self.gap, 0.0) >= 0.0 else -1.0
            edge = edgeIsWon(field, a, sgn)
            self.following = False
            puller = self._pullerToFollow(a, field, sgn) if SWEEP_FOLLOWS_PULLER else None
            if puller is not None and PATIENCE_ENDS_ON_A_FREE_MAN and self._comingFree(a, field):
                puller = None                     # no waiting on a block with a man coming free at him
            self.onHip = None
            if puller is not None and abs(a.y) < SWEEP_AIM_WIDTH - 1.0:
                disc = max(0.0, min(1.0, (float(getattr(a, 'discipline', 80.0)) - 60.0) / 40.0))
                if flairOf(a) <= disc or edge <= 0.0:
                    # ⚠️ HE KEEPS HIS OWN PATH AND MATCHES THE PULLER'S PACE (`_readingSpeed`). Aimed at the puller's
                    # hip from six yards deep he ran straight at the line, and the pullers, escorting him, waited on
                    # him: both stalled. The hip is a pace, not a point.
                    self.onHip = puller.slot
                    edge = min(edge, 0.0)          # not turning up yet: his puller has not made his block
            # ⚠️ HE GIVES UP ON HIS OWN WIDTH, NOT ON THE DEFENDER'S. The first build turned him
            # up whenever anybody was outside him -- but a corner ALIGNED fourteen yards wide is
            # not beating him to the corner, that is just where corners stand, so the sweep
            # turned up on the second tick having stretched five yards. He runs until he has the
            # edge, or until there is no more room to run to.
            lead = self._sweepLead(a, field, sgn) if (SWEEP_FOLLOWS_THE_LEAD and edge > 0.0) else None
            if lead is not None and abs(a.y) < SWEEP_AIM_WIDTH - 1.0:
                # ⚠️ A PATIENT BACK STAYS ON HIS BLOCKER'S HIP UNTIL THE BLOCK IS MADE (owner, 2026-09-30, Film Room
                # 1050: *"the runner cuts it up field a bit early when they could follow their HB more towards the
                # outside... I could see it happening under certain mental makeups"*). The edge read only asks whether
                # the corner is his; a sweep's real read is the man leading him -- he cuts off that block once it is
                # made. Whether he waits for it is who he is: discipline holds him on the hip, flair takes the first
                # crease (the lead blocker's own hunt-or-path split, from the other side of the ball).
                return (lead.x - 1.0, lead.y - sgn * 1.0)
            crease = False
            real = getattr(field, 'field', field)
            if SWEEP_TURNS_OFF_A_BLOCK and field.ballCarrier == a.slot and not getattr(real, 'tossInFlight', None):
                # ⚠️ HE TURNS UP OFF HIS BLOCKS (owner, Film Room 2026-10-04: *"if the RB tries to follow the pulling blockers,
                # they would probably end up with more yards than stretching out"*; `bdb2019_turn.py`). NFL backs turn up
                # with a lineman right in front of or beside them -- across p50 +0.1 / -0.2, downfield +3.0 / +0.8 for the
                # turns inside 12 yards wide, three or four blocks within six yards -- and a third of them with a free man
                # still outside: they cut off a block, they do not wait to be outside everybody. Ours turned only once the
                # edge was won, three to five yards from any lineman. So when a teammate's block sits right in front of
                # him -- engaged, between him and the line, within a tackler's reach of his path -- he turns up and his
                # open-field read takes the side of it that is open.
                for m in field.side(OFFENSE):
                    if m.slot == a.slot or getattr(m, 'engagedWith', None) is None:
                        continue
                    dx = m.x - a.x
                    # (he has to have REACHED the block: within two reaches of it, not four yards behind a block at the line)
                    if (0.0 < dx and m.x <= field.los + RUN_THROUGH_YARDS and abs(m.y - a.y) <= tacklerReach(m)
                            and _field.distance(m.pos, a.pos) <= 2.0 * tacklerReach(m)):
                        crease = True
                        break
            if (SWEEP_TURNS_ON_GROUND and field.ballCarrier == a.slot and not getattr(real, 'tossInFlight', None)
                    and _m.hypot(a.vxs, a.vys) > 1.0):
                # ⚠️ HE STRETCHES ONLY WHILE GOING WIDER BUYS HIM SOMETHING (owner, Film Room 2026-10-04: *"it looks like the
                # runner should cut upfield sooner ... if the RB tries to follow the pulling blockers, they would probably
                # end up with more yards than stretching out. I feel like in the NFL sweeps stretch to the sideline because
                # theyre forced there by the defense"*). He ran to the corner until he was outside everybody, past creases
                # his own blocks had opened. Now he makes the open-field read as he goes -- the ground he can gain upfield
                # (`bestGround`) -- and turns up as soon as a beat more of stretching would not give him more of it.
                react = float(getattr(a, 'reaction', REACTION_SECONDS))
                later = (a.x + a.vxs * react, a.y + a.vys * react)
                crease = bestGround(field, a) >= bestGround(field, a, at=later)
            if edge > 0.0 or crease or abs(a.y) >= SWEEP_AIM_WIDTH - 1.0:
                self.turnedUp = True          # won the corner, found his crease, or ran out of field
                if SWEEP_TURN_KEEPS_LANE:
                    # the edge read WAS the read: his lane is where he turns to -- where his momentum takes him while
                    # he turns -- not the gap five yards inside him
                    self.laneY, self.committed = a.y + sgn * turnDrift(a, sgn), True
            else:
                aimX = field.los + SWEEP_AIM_DEPTH
                if SWEEP_PATH_CLEARS_THE_LINE:
                    # ⚠️ HIS PATH GOES BEHIND HIS BLOCKS, NOT THROUGH THEM (Film Room 1028/1410: *"the runner sometimes
                    # runs into their own blockers"*). A yard behind the ball was the stretch's depth when the line set
                    # on the ball; set 1.2 off it, and pushed back further once engaged, the blocks sit right on that
                    # path -- traced on 1028, he ran into his tackle's block at 6.7 yd/s and stopped. He keeps a body's
                    # width behind the deepest man still between him and the corner, and rounds it once he is outside.
                    everyone = field.everyone() if hasattr(field, 'everyone') else list(field.actors.values())
                    reach = a.y + sgn * turnDrift(a, sgn)
                    inWay = [m for m in everyone if m.slot in _FRONT_BODIES and m.slot != a.slot
                             and (m.y - reach) * sgn > -BODY_RADIUS and abs(m.y) < SWEEP_AIM_WIDTH - 1.0
                             and abs(m.x - field.los) < 3.0]
                    if inWay:
                        # ⚠️ AND THE WAYPOINT IS THE END OF THE LINE, NOT THE FAR LANDMARK: "a body behind them" means
                        # nothing aimed at a point thirteen yards away, which he runs at nearly flat at his own depth.
                        # ⚠️ AND HE DOES NOT CLIMB TOWARD THE LINE BEFORE HE IS OUTSIDE IT: already deeper than the
                        # waypoint, he climbed to it and his momentum ran him into the tackle as he turned (1028).
                        aimX = min(aimX, a.x, min(m.x for m in inWay) - 3.0 * BODY_RADIUS)
                        return (aimX, sgn * (max(m.y * sgn for m in inWay) + 3.0 * BODY_RADIUS))
                return (aimX, sgn * SWEEP_AIM_WIDTH)
        if not self.committed and field.clock >= self.meshSeconds + GAP_READ_SECONDS:
            # ⚠️ HIS OWN PATIENCE WITH THE CALL. Following the play is discipline; knowing
            # when it is dead is instinct, and instinct is already in the counting because the
            # congestion comes out of HIS picture.
            self.gap = chooseLane(field, a, self.gap)
            self.committed = True
        spot = followPoint(field, a)
        self.following = spot is not None
        if spot is not None:
            return spot
        if not self.committed:
            # ⚠️ HE PRESSES THE CALLED HOLE. Before the read he runs straight through his gap --
            # that is what pressing is, and it is what brings him to the line at speed.
            return (field.los + RUN_THROUGH_YARDS, GAPS.get(self.gap, a.y))
        # ⚠️ AIM THROUGH THE HOLE, NOT AT IT. A target ON the gap is a point he arrives at
        # and stops on -- `moveToward` zeroes his velocity there -- so the back pulled up in
        # the hole every carry and the line phase ended with him standing still. He runs
        # THROUGH it; where he ends up is the carrier model's business, not the aiming
        # point's.
        # ⚠️ HE RUNS TO DAYLIGHT, NOT TO A COORDINATE. Reading the gap ONCE and then aiming
        # at `GAPS[gap]` for the rest of the play makes the back the only thing on the field
        # that is not an actor: the hole can open or close in front of him and he does not
        # see it. Measured, that is why blocking could not matter -- driving the front
        # sideways from 0.27 to 1.18 yards a tick left the carry distribution BYTE-IDENTICAL
        # (p25/p50/p75 stuck at 1.7/2.1/8.5 at every setting), because nothing he did
        # depended on where anyone was.
        #
        # A back presses the line and cuts to the clearest lane available NOW. That is a
        # goal pursued through the physical situation, and it is what makes the five men in
        # front of him worth anything.
        # ⚠️ AND THE AIMING POINT HAS TO TRAVEL WITH HIM. A fixed point at `los + 12` is
        # behind a carrier who has run fifteen yards, so `moveToward` would turn him around
        # the moment he cleared the front -- harmless only while a second model took the
        # play off his hands there. With one model from the snap to the whistle he keeps
        # running at daylight ahead of HIMSELF, and the hole he is reading is simply the
        # next one.
        out = stepOutOfBounds(field, a)
        if out is not None:
            return out
        # ⚠️ ONCE HE HAS TURNED FOR THE BOUNDARY HE GOES: deciding again every beat let him turn
        # and turn back, paying for both cuts and reaching neither the sideline nor the yards.
        out = clockOutAim(field, a, committed=self.goingOut)
        if out is not None:
            self.goingOut = True
            return out
        ux, uy = steerCarrier(field, a, self._laneAt(a), prefer=self._lane(a, field))
        self.easing = CARRIER_EASES_WHEN_CLEAR and self._homeFree(a, field)
        return (a.x + ux * RUN_AIM_DEPTH, a.y + uy * RUN_AIM_DEPTH)

    def _comingFree(self, a, field) -> bool:
        """Is an unblocked defender closing on him who will be on him before he can make a move -- his own reaction plus
        a sidestep out of that man's reach on his grip (`PATIENCE_ENDS_ON_A_FREE_MAN`)?"""
        g = gripOf(a.agility)
        react = float(getattr(a, 'reaction', REACTION_SECONDS))
        for d in field.side(DEFENSE):
            if getattr(d, 'engagedWith', None) is not None or getattr(d, 'downFor', 0.0) > 0.0:
                continue
            rx, ry = d.x - a.x, d.y - a.y
            dist = _m.hypot(rx, ry)
            if dist < 1e-6:
                return True
            closing = -((d.vxs - a.vxs) * rx + (d.vys - a.vys) * ry) / dist
            if closing <= 0.5:
                continue
            reach = tacklerReach(d)
            if (dist - reach) / closing <= react + _m.sqrt(2.0 * reach / g):
                return True
        return False

    def _readingSpeed(self, a, field):
        """While a patient back is still reading, the speed of the play: reach the line as the read comes due, or let the
        man leading the sweep get in front. None when he goes at his own pace (`CARRIER_READING_PACE`)."""
        if not CARRIER_READING_PACE or field.ballCarrier != a.slot or getattr(field, 'tossInFlight', None):
            return None
        if PATIENCE_ENDS_ON_A_FREE_MAN and self._comingFree(a, field):
            return None                           # somebody is coming free: he goes now
        if self.concept == 'sweep' and not self.turnedUp and self.onHip is not None:
            # on his puller's hip: no further across than a yard inside him, and at his pace there
            real = getattr(field, 'field', field)
            m = real.get(self.onHip)
            if m is not None:
                sgn = 1.0 if GAPS.get(self.gap, 0.0) >= 0.0 else -1.0
                ahead = (a.y - (m.y - sgn * 1.0)) * sgn
                if ahead > 0.0:
                    return max(0.5, _m.hypot(m.vxs, m.vys) - HIP_CLOSING_RATE * ahead)
                return None
        disc = max(0.0, min(1.0, (float(getattr(a, 'discipline', 80.0)) - 60.0) / 40.0))
        if flairOf(a) > disc:
            return None                           # he takes the first crease
        if self.concept == 'sweep':
            if self.turnedUp:
                return None
            sgn = 1.0 if GAPS.get(self.gap, 0.0) >= 0.0 else -1.0
            best = None
            for m in field.side(OFFENSE):
                if m.slot == a.slot or m.slot == 'qb' or m.engagedWith is not None:
                    continue
                out = (m.y - a.y) * sgn
                if not (-SWEEP_LEAD_WAIT_YARDS < out < 0.5) or m.x - a.x > SWEEP_LEAD_WAIT_YARDS or m.x < a.x - 1.0:
                    continue
                if getattr(m, 'vys', 0.0) * sgn < SWEEP_LEAD_PACE * a.ratedTop:
                    continue                      # not leading to the corner
                if best is None or out > (best.y - a.y) * sgn:
                    best = m
            return _m.hypot(best.vxs, best.vys) if best is not None else None
        if self.committed or a.x >= field.los:
            return None
        left = self.meshSeconds + GAP_READ_SECONDS - field.clock
        if left <= 0.0:
            return None
        return (field.los - a.x) / left

    def _pullerToFollow(self, a, field, sgn):
        """The nearest pulling lineman still free -- not yet on a man -- who is not behind him toward the play side;
        None once every puller has made his block or there are none (`SWEEP_FOLLOWS_PULLER`)."""
        # (his own puller's assignment he knows from the huddle, so it is read off the real field, as `meshAt` reads his
        # quarterback's timing)
        real = getattr(field, 'field', field)
        best = None
        for m in real.side(OFFENSE):
            j = liveObjective(m)
            if not (isinstance(j, LeadBlock) and j.pull) or m.engagedWith is not None or m.downFor > 0.0:
                continue
            if (m.y - a.y) * sgn < 0.0:
                # ⚠️ ALREADY INSIDE HIM: he does not stop to let a lineman back in front (`puller_one.py`: caught past
                # his puller, he stood behind the line at 0.5 yd/s waiting for him).
                continue
            if m.vys * sgn < SWEEP_LEAD_PACE * a.ratedTop and (m.x > field.los - PULL_DEPTH or m.vys * sgn < 0.5):
                # ⚠️ NOT LEADING ANY MORE: turned up, or settling on a man. Kept on the hip of a puller who had stopped
                # to wait for his linebacker, the back stood behind the line at 0.5 yd/s for a second (`puller_one.py`).
                # Still pulling flat and gathering speed off the snap, he is leading.
                continue
            d = _field.distance(m.pos, a.pos)
            if best is None or d < best[0]:
                best = (d, m)
        return best[1] if best is not None else None

    def _sweepLead(self, a, field, sgn):
        """A teammate still leading this sweep outside him -- ahead toward the corner, not yet on a man -- if he is the
        kind of back who waits for the block; else None."""
        disc = max(0.0, min(1.0, (float(getattr(a, 'discipline', 80.0)) - 60.0) / 40.0))
        if flairOf(a) > disc:
            return None                           # he takes the first crease
        best = None
        for m in field.side(OFFENSE):
            if m.slot == a.slot or m.slot == 'qb' or m.engagedWith is not None:
                continue
            out = (m.y - a.y) * sgn
            if not (0.5 <= out <= SWEEP_LEAD_WAIT_YARDS) or m.x - a.x > SWEEP_LEAD_WAIT_YARDS or m.x < a.x - 1.0:
                continue
            if getattr(m, 'vys', 0.0) * sgn < SWEEP_LEAD_PACE * a.ratedTop:
                # ⚠️ NOT LEADING: SET, TURNED UP, OR AMBLING TO A BLOCK. Followed at any pace, a patient back on 1050
                # throttled down behind a wing climbing at 1.6-3.6 yd/s and gained 5.9 where the early cut went for 35.
                continue
            if best is None or out < (best.y - a.y) * sgn:
                best = m
        return best

    def _laneAt(self, a):
        """Across the field, where his lane is: the called gap, or his own ground if he caught it."""
        return self.laneY if self.laneY is not None else GAPS.get(self.gap, a.y)

    def _lane(self, a, field):
        """The way he has chosen: at his lane until he is through the line, then straight on
        the way he is going."""
        if a.x < field.los + RUN_THROUGH_YARDS:
            dx, dy = field.los + RUN_THROUGH_YARDS - a.x, self._laneAt(a) - a.y
        else:
            dx, dy = a.vxs, a.vys
        n = _m.hypot(dx, dy)
        return (dx / n, dy / n) if n > 1e-6 else None


def _isRunPlay(field) -> bool:
    """Is somebody carrying the ball — i.e. is this a drive-block rather than a pass set."""
    who = getattr(field, 'ballCarrier', None)
    return bool(who) and who != 'qb'


def nearestGap(a) -> str:
    """The lane a carrier is already running in -- for a man who was never given one."""
    if a is None:
        return GAP_ORDER[len(GAP_ORDER) // 2]
    return min(GAP_ORDER, key=lambda g: abs(GAPS.get(g, 0.0) - a.y))


def gapCongestion(field, gapName) -> float:
    """How shut this gap is, in defenders: the unblocked men who will fill it, plus the blocked
    pairs standing in it.

    ⚠️ A BLOCKED MAN IS STILL A BODY IN THE HOLE. He was skipped as "not in the hole", so a lane
    with a blocked pair standing in it read as open and the back ran into them. A pair counts by
    how much of the lane its bodies actually occupy: a whole defender where one of them is square
    in it, fading to nothing once both are a body and an arm clear of its centre. Unblocked men
    keep their old weighting -- they are mobile and will fill.
    """
    y = GAPS.get(gapName, 0.0)
    n = 0.0
    clear = 2.0 * BODY_RADIUS + 2.0 * armsOf(NEUTRAL_RATING)
    for r in field.side(DEFENSE):
        if r.engagedWith is not None:
            if abs(r.x - field.los) > 3.0:
                continue                          # not at the line he is running through
            mate = field.get(r.engagedWith)
            nearest = min(abs(m.y - y) for m in (r, mate) if m is not None)
            n += max(0.0, min(1.0, (clear - nearest) / clear))
            continue
        if r.x > field.los + 6.0:
            continue                              # he is playing the pass, not the gap
        # ⚠️ THE WIDE RING WAS WIDER THAN THE GAPS ARE APART. Interior gaps sit 2.25 yards
        # apart and the ring reached 3.2, so every gap counted its neighbours' defenders and
        # the interior could never read clean however well it was blocked.
        d = abs(r.y - y)
        if d <= GAP_WIDTH:
            n += 1.0
        elif d <= GAP_WIDTH * 1.35:
            n += 0.5                              # close enough to fill it
    return n


GAP_CHANGE_MARGIN = 0.25         # defenders of daylight a neighbour must be better by
GAP_CHANGE_DISCIPLINE = 1.4      # how much a disciplined back raises that bar


def chooseLane(field, carrier, called: str) -> str:
    """The lane he takes at the read: his called gap, or a bounce to a freer one.

    ⚠️ THE MIND DECIDES THE BOUNCE (owner, 2026-09-23: *"bouncing to a free lane if their
    assigned gap is closed, gated by the runners mental attributes"*). Three attributes, three
    jobs:
      * DISCIPLINE sets the bar -- how much cleaner another lane must look before he leaves the
        call (`GAP_CHANGE_MARGIN`, raised by `GAP_CHANGE_DISCIPLINE`, as `bestGap` had it).
      * FLAIR (creativity + xFactor) sets how FAR he will go: a low-flair back slides one gap,
        a high-flair one will bounce to the edge or take it all the way back (1-3 gaps).
      * INSTINCT and VISION decide whether he is RIGHT, because the congestion he counts comes
        out of his own picture -- a poor reader bounces into a closed lane.
    ⚠️ EACH GAP FURTHER COSTS ANOTHER BAR OF DAYLIGHT. Getting there takes time the defense
    uses, so a lane two gaps away has to be twice as much better as one next door. That is the
    bar applied per gap travelled, not a second constant.
    """
    i = GAP_ORDER.index(called) if called in GAP_ORDER else 3
    disc = max(0.0, min(1.0, (float(getattr(carrier, 'discipline', 80.0)) - 60.0) / 40.0))
    bar = GAP_CHANGE_MARGIN * (1.0 + GAP_CHANGE_DISCIPLINE * disc)
    reach = 1 + int(round(2.0 * flairOf(carrier)))
    score = lambda g: (gapCongestion(field, g)
                       - leadBlockBonus(field, carrier, GAPS.get(g, 0.0), 1.0))
    base = score(called)
    best, bestGain = called, 0.0
    for j in range(max(0, i - reach), min(len(GAP_ORDER), i + reach + 1)):
        if j == i:
            continue
        gain = base - score(GAP_ORDER[j]) - bar * abs(j - i)
        if gain > bestGain:
            best, bestGain = GAP_ORDER[j], gain
    return best


def bestGap(field, called, patience: float = 1.0, trust: float = 1.0):
    """The called gap unless a neighbour is clearly cleaner.

    ⚠️ HOW MUCH BETTER "CLEANER" HAS TO BE IS A CHARACTER TRAIT (owner, 2026-09-09:
    *"discipline is following the play call, but once the play is happening, a good runner
    should be able to read and adjust... a disciplined runner with good instinct should know
    when to find a different gap if the assigned one is stuffed"*). It was a flat 0.25 and
    consulted no attribute at all, so every back in the league bailed on his call at exactly
    the same provocation.

    ⚠️ DISCIPLINE AND INSTINCT ARE NOT OPPOSITES HERE, WHICH IS THE WHOLE POINT. Discipline
    sets the BAR -- how wrong the call has to look before he leaves it -- and instinct decides
    whether he is RIGHT about that, because the congestion he counts comes out of his own
    picture and a poor reader miscounts it. A disciplined back with no instinct runs into a
    stuffed hole patiently; an instinctive one with no discipline abandons a good call on a
    whisper. The back you want has both.

    ⚠️ HE DOES NOT TAKE THE BEST HOLE ON THE FIELD. A back cuts to what is NEXT TO him; a
    called run to the right does not become a run to the left because the backside is empty,
    and letting it would make the play call meaningless.
    """
    carrier = field.get(field.ballCarrier) if field.ballCarrier else None
    i = GAP_ORDER.index(called) if called in GAP_ORDER else 3
    score = lambda g: (gapCongestion(field, g)
                       - (leadBlockBonus(field, carrier, GAPS.get(g, 0.0), trust)
                          if carrier else 0.0))
    best, bestN = called, score(called)
    for j in (i - 1, i + 1):
        if 0 <= j < len(GAP_ORDER):
            n = score(GAP_ORDER[j])
            if n < bestN - GAP_CHANGE_MARGIN * patience:   # a real difference, not a tie
                best, bestN = GAP_ORDER[j], n
    return best


# ⚠️ THE LINE STANDS OFF THE BALL, STAGGERED (owner, 2026-09-30: *"our whole o-line lines up right on the LOS,
# whereas in NFL they are often staggered behind the LOS"*). Measured at the snap (BDB 2023, 2,234 dropbacks,
# depth behind the ball, medians): centre 0.4 -- his hand is on it -- guards 1.0, tackles 1.2, the tackles the
# deepest for their kick-step against the edge. The neutral zone sits BETWEEN the two lines, around the ball;
# the sim had put all of it in front of the offence, so every rusher started a yard further from the passer
# than a real one (DL to QB ~7.0 yards against the NFL's ~5.5). The down linemen keep their spacing from the
# man across from them (`frontDepthAt`), which lands them where the NFL's are (0.9-1.0 off the ball).
# ⚠️ IT DID NOT RAISE THE RUN GAME, though a first read said so (5.76 -> 6.98 ypc). That was 500 carries, where
# ypc carries +/-0.5 from the tail alone -- 20+ yard runs 3.8% in one arm and 6.4% in the other. On 2,000 the
# same code read 6.40 +/- 0.27 against 6.72 +/- 0.29 with identical medians, and at the NFL split the stagger
# gives 6.26 -> 5.98 with stuffs 11.7 -> 16.2% (inside zone 3.7 -> 9.5%): the front a yard closer to the back.
OL_OFF_THE_BALL = _os.environ.get('FLOOS_OL_STAGGER', '1') not in ('0', 'False')   # read at import: alignment is module data
OL_SNAP_DEPTH = {'ol3': 0.4, 'ol2': 1.0, 'ol4': 1.0, 'ol1': 1.2, 'ol5': 1.2}
INLINE_END_DEPTH = 1.2           # a tight end or H-back on the line sets with the tackle beside him


def _olX(slot: str) -> float:
    return -OL_SNAP_DEPTH[slot] if OL_OFF_THE_BALL else 0.0


def _inlineX() -> float:
    return -INLINE_END_DEPTH if OL_OFF_THE_BALL else 0.0


OFFENSE_ALIGNMENT = {
    'qb':  (-1.5, 0.0),
    'rb':  (-4.5, 2.0),
    'wr1': (0.0, -18.0),
    'wr2': (0.0, 16.0),
    'te':  (_inlineX(), -6.0 * LINE_SPLIT),
    # ⚠️ THE LINE IS NAMELESS ON PURPOSE (owner, 2026-09-01). Floosball rosters are six
    # named players and the whole metagame is fantasy, which linemen do not produce. So
    # they are scenery with physics: no name, no stats, no card, never a fantasy point.
    # What they ARE is the barrier between the rush and the passer, which the sim has
    # never had — protection came only from whichever of the TE and RB stayed in to block,
    # so a play sending both out had `blockingModifier = 0` and nothing between them.
    'ol1': (_olX('ol1'), -4.5 * LINE_SPLIT),
    'ol2': (_olX('ol2'), -2.2 * LINE_SPLIT),
    'ol3': (_olX('ol3'), 0.0),
    'ol4': (_olX('ol4'), 2.2 * LINE_SPLIT),
    'ol5': (_olX('ol5'), 4.5 * LINE_SPLIT),
    # ⚠️ THE ELEVENTH MAN IS A BLOCKER AND NOTHING ELSE (owner, 2026-09-24: *"for adding a player
    # to offense, it should always only be a blocker, never a skill player that can catch passes
    # or run the ball"*). Nameless like the line, for the same reason: no name, no stats, no card.
    # In the base set he is a second tight end on the line, mirroring `te` -- a balanced front,
    # and the linebacker over him (+5) is his man the way the end over `te` (-5) is `te`'s.
    'hb': (_inlineX(), 6.0 * LINE_SPLIT),
}
# ⚠️ FIVE NAMELESS LINEMEN, AND THE END PLAYS OFF THE BALL (owner, 2026-09-08: *"what if
# instead of a defensive end on the line, we move that player to the linebacker level and just
# have 5 nameless defensive lineman"*, *"because right now the DE does almost nothing but get
# blocked"*). He was right on the evidence: measured over 300 carries the end was ENGAGED on
# 75% of ticks and made **2 tackles out of 278**, so a named player with real attributes was
# scenery while four nameless ones did his job.
#
# ⚠️ IT ALSO FIXES THE MAN COUNT. The offense fields ten and the defense fielded NINE, because
# the offense got five nameless linemen and the defense only four. Five against five leaves the
# named end free to play the second level, which is where his man is: `_COVER_BY_RECEIVER` maps
# the TIGHT END to him, and he could not cover anybody from a three-point stance.
#
# ⚠️ AND IT IS THE OWNER'S OWN MATCHUP GRID, arrived at from the other side -- S on the QB, the
# corners on the receivers, the end and the linebacker on the tight end and the back, covering
# them when they release and rushing when they stay in.
# ⚠️ IT ONLY BECAME VISIBLE ONCE THE DRAWING WAS HONEST. Bodies used to be drawn at a fixed
# pixel size that had nothing to do with the constant, so a wrong body size could not be seen;
# it surfaced the moment the viewer started rendering them at their stated radius. An error
# nothing displays is an error nothing catches.
#
# ⚠️ AND IT IS LOAD-BEARING, so this is not only cosmetic. `dragOn` floors its reach at
# `2 * BODY_RADIUS` on the principle that a body impedes you until you are past it, and the
# pocket's bend distances are multiples of it. At 1.1 the floor was 2.2 and governed; at a real
# body it is 1.0 and `DRAG_REACH` governs instead, which is the right way round -- drag should
# reach a little PAST contact rather than being defined by it.
#
# ⚠️ 0.35, MEASURED (owner, 2026-10-01: *"lets try the narrower shoulders across the engine"*). NFL BDB 2022
# (`tools/nfl_reference/bdb_shoulders.py`, 2,088 field goal and extra point snaps): a kicking line sets shoulder to shoulder
# with tight splits, and the tightest pair of adjacent linemen on each snap stands a median 0.71 yards apart chip to chip
# (p25 0.63), adjacent linemen at large p10 0.70 -- two men whose shoulders touch are about 0.7 yards apart, so half a man
# across the shoulders is 0.35. It was 0.5, "generous for arms" -- a three-foot man -- and at a field goal line's 0.9-yard
# splits that closed every seam: the NFL's interior rushers end up IN the seams, half a yard beside the nearest protector
# at his depth (`bdb_fg.py`), where ours could not fit.
BODY_RADIUS = 0.35

# ⚠️ THE FRONT DOES NOT START IN CONTACT, AND IT USED TO. Two bodies touch at `2 * BODY_RADIUS`
# = 1.0 yards, and the five down linemen aligned at EXACTLY 1.0 -- so every rusher began the
# play already inside his blocker, with no snap, no collision and no getting off the ball.
# Measured on real rosters: the pair sat 0.56 yards inside reach for the whole rep, closing
# speed p50 **-0.067 yd/s** (they drift APART), and a genuine collision happened on **0.7%** of
# contacts. `passRush` could not express itself -- sack% by rusher tercile read 1.12 / 1.21 /
# 1.08, which is no discrimination at all.
#
# ⚠️ THE NEUTRAL ZONE IS THE LENGTH OF THE BALL, and that is where this number comes from rather
# than from a fit. Eleven inches is 0.306 yards; a lineman's body touches at 1.0; so he aligns at
# **1.306**. ⚠️ Lateral alignment is INERT by comparison -- gap, edge and shaded fronts all landed
# on the head-up number (sack 1.07 / 1.25 / 0.57 against 1.07) -- so it is RUNWAY that was
# missing, not a better front.
#
# ⚠️ IT LANDS THREE TARGETS AT ONCE, WHICH IS CORROBORATION RATHER THAN A FIT: sack 8.70% against
# 7.0, interceptions 2.47% against 2.3 and completions 63.31% against 65.0, from 1.47% / 2.50% /
# 64.29% at the old alignment. The run is neutral-to-better (ypc 4.50 against 4.54, stuffs 34.6%
# against 37.9%, over three seeds).
#
# ⚠️ 1.6 MEASURED BETTER ON RUN SHAPE AND IS DELIBERATELY NOT TAKEN (owner, 2026-09-18). It gives
# stuffs 25.5% and p50 1.7 against a real 18% and 3.0 -- genuinely closer -- but a ball is 0.306
# yards long, not 0.6, so there is nothing to derive it from. Taking it would be fitting the
# alignment to the outcome, which is the practice this whole branch exists to remove.
# ⚠️ ARMS LIVE HERE, WITH THE BODY, because `LINE_DEPTH` below derives from both and a
# module-level expression needs its inputs first. Same constants, same function; only the
# position moved.
# ⚠️ 0.15 MOVED HERE FROM THE BODY (2026-10-01). `BODY_RADIUS` was 0.5, "generous for arms" -- part of every man's reach
# lived in his body -- and narrowing the body to its measured 0.35 without moving that part took 0.15 off every hand on
# the field: run ypc 5.54 -> 7.99 and 20-yard runs doubled on the same seed, tacklers and blockers simply reaching less.
# A narrower man does not have shorter arms. Body plus arms is unchanged, and so is `LINE_DEPTH`, which derives from both.
ARM_REACH_MIN = 0.40             # yards of working reach at 60 -- arms bent, hands inside
ARM_REACH_MAX = 0.65             # ...and at 100
# ⚠️ ...BUT ONLY AT FULL PRESS, UNTIL THIS (2026-10-02). `reachBetween` gives each man his arms in proportion to how hard
# he presses into the other, and the 0.15 that came out of the body went in with them -- so it was "unchanged" only for
# a man driving straight in. A tackler reaching across a back's path, a blocker not driving into his man, lost up to
# 0.3 of reach between the two of them. Audited on the run harness (three seeds of 3,000 real carries): that alone was
# -1.05 of the 1.6 ypc the narrower body added and most of the long runs; the rest is bodies colliding and seeing past
# each other less (-0.7, `resolveBodies`, `bodyExtent`, sight) and blockers setting a narrower body from their man
# (-0.35), which is the measurement working. The 0.15 is his always: elbows and hands out at his sides whatever he is
# doing, as it was when it lived in his body. Only the rest of his arm is extended for somebody.
ARM_REACH_ALWAYS = 0.15
MAX_REACH_SQ = (2.0 * BODY_RADIUS + 2.0 * ARM_REACH_MAX) ** 2   # the furthest any contact reaches


def armsOf(reach: float) -> float:
    """How far past his own body a man can hold somebody, in yards."""
    t = max(0.0, min(1.0, (float(reach) - 60.0) / 40.0))
    return ARM_REACH_MIN + (ARM_REACH_MAX - ARM_REACH_MIN) * t

# ⚠️ THE FRONT HAS NO REACTION DELAY, AND THE DELAY IS ON THE BALL INSTEAD (owner,
# 2026-09-19: *"the line shouldnt have a reaction delay, their goal is to penetrate the
# backfield on every play, they just shouldnt immediately know where the ball is going, that
# knowledge is the reaction delay"*). Two different things were being run through one number.
# Firing off the ball needs no diagnosis -- the snap is the cue and the intent was fixed before
# it -- so `FRONT_GETOFF_SHARE` is 0.0 and a down lineman re-decides every slice. Finding the
# BALL is the choice reaction, and `frontHasReadTheBall` is what gates it.
FRONT_GETOFF_SHARE = 0.0         # a down lineman goes on the snap, not on a diagnosis
SIMPLE_REACTION_SHARE = 0.5      # kept for the second level: keying movement vs diagnosing a play
BALL_LENGTH = 0.306              # yards -- eleven inches of ball, the neutral zone between lines
# ⚠️ MEASURED TO WHERE CONTACT BEGINS, NOT TO WHERE BODIES TOUCH -- and the first version of this
# got that wrong. It read `2 * BODY_RADIUS + BALL_LENGTH` = 1.306, reasoning from two touching
# bodies; but contact in this engine starts at `reachBetween`, which is `2 * BODY_RADIUS` PLUS
# BOTH MEN'S ARMS, and measures ~1.54 once each has an aim. So the front was inside contact range
# before anybody had moved and the gap bought no approach at all.
#
# ⚠️ MEASURED, THAT IS THE DIFFERENCE BETWEEN A COLLISION AND A SHOVE. A blocker covered **0.13
# yards** before first contact and closing speed at contact was **-0.40 yd/s** -- the two men were
# drifting APART as they met, so `resolveContact`'s inelastic impulse could never fire and the rep
# was a static push from a standstill. That is the identical defect the PASS rush was found to
# have, on the other side of the ball. With the zone measured properly, closing speed at contact
# comes out **positive** and the hit is a hit.
#
# ⚠️ AND IT IS STILL A DERIVATION RATHER THAN THE SWEEP'S BEST NUMBER. A sweep of the front's
# depth read best around 2.2 (stuffs 15.5%, p50 2.1); this expression lands at 2.07 on its own,
# and taking 2.2 because it scored better is the practice this branch exists to remove.
# ⚠️ TIGHTENING THIS TO `2*BODY_RADIUS + BALL_LENGTH` (1.306) WAS TRIED AND REVERTED, and the
# reasoning that motivated it was wrong in a way worth recording: "nobody stands at the snap with
# his arms out, so the neutral zone is two bodies and a ball". But `x` is a man's CENTRE, and a
# lineman in a stance has his head a good half-yard in front of his centre -- so a realistic
# helmet-to-helmet yard of air IS about two yards centre to centre, which is what the arms term
# happens to buy. Measured, the run barely notices (tackled-carry ypc 4.38 -> 4.22, breakaways
# 6.8% -> 6.6%) because the front already penetrates either way, while the PASS moves a long way
# in the wrong direction: sacks 8.36% -> 10.71% against a 7.0 target and pressure 30.4% -> 47.8%
# against 35. One alignment serves both phases, so it is priced against both.
LINE_DEPTH = (2.0 * BODY_RADIUS + 2.0 * armsOf(NEUTRAL_RATING)
              + BALL_LENGTH)     # where a down lineman aligns: out of reach, by a ball's length


def frontDepthAt(y: float) -> float:
    """How far off the ball a down lineman sets at width `y`: `LINE_DEPTH` from the blocker across from him.
    With the line off the ball (`OL_OFF_THE_BALL`) that is closer to the ball -- ~1.07 over a guard, ~0.87
    over a tackle, as the NFL's are -- while the spacing between the two men is the one derived above."""
    if not OL_OFF_THE_BALL:
        return LINE_DEPTH
    line = [OFFENSE_ALIGNMENT[s] for s in ('ol1', 'ol2', 'ol3', 'ol4', 'ol5', 'te', 'hb')]
    across = min(line, key=lambda xy: abs(xy[1] - y))
    return LINE_DEPTH + across[0]


# ⚠️ WHICH WAY THE FRONT SHIFTS IS A CALL (owner, 2026-09-18: *"the direction that they shift
# can be a coach play call if they think the run is going a certain direction"*), and it is worth
# a great deal: measured over 1,500 carries a side, a front that guesses the run's side correctly
# gives up **ypc 3.03**, a coin flip **4.99** and a front slanted the wrong way **6.17**. Three
# yards a carry between a right read and a wrong one, which is the largest coaching lever this
# model has. ⚠️ A coin flip also lands stuffs at **19.5% against a real 18%** and ypc within 0.7
# of real, which no balanced front has managed.
FRONT_READ_EDGE = 0.5            # how far a read can move the call off a coin flip


def techniqueY(gapName: str) -> float:
    """Where the down lineman responsible for this gap lines up: SHADED, not in it.

    ⚠️ A FRONT ALIGNS ON BLOCKERS' SHOULDERS BY TECHNIQUE, NOT IN THE HOLES (owner, 2026-09-23).
    He sits on the OUTSIDE shoulder of the innermost blocker bordering his gap -- the 1-technique
    on the centre, the 3 on the guard, the 5 on the tackle -- one body radius off that man's
    centre, so his shoulder is on the blocker's shoulder. His gap is still his to fill; he attacks
    it from there. Lining him up at the gap's centre put every down lineman IN a running lane at
    the snap: measured, 1.6 blocked defenders stood in the back's lane when he reached the line,
    on 86% of carries.
    """
    gy = GAPS[gapName]
    sgn = 1.0 if gy >= 0.0 else -1.0
    inside = [OFFENSE_ALIGNMENT[s][1] for s in ('ol1', 'ol2', 'ol3', 'ol4', 'ol5')
              if OFFENSE_ALIGNMENT[s][1] * sgn >= 0.0 and abs(OFFENSE_ALIGNMENT[s][1]) < abs(gy)]
    anchor = max(inside, key=abs) if inside else 0.0
    return anchor + sgn * BODY_RADIUS


# ⚠️ THE FRONT OWNS GAPS IN FOOTBALL'S NAMES, AND EACH LINEMAN'S GAP IS HIS JOB (owner, 2026-09-26:
# *"make the linemen line up depending on their gap"*, and *"d linemen should have paths they are
# trying to take to the backfield instead of all aiming at the ball carrier"*). The base front put
# all four down linemen in the four INTERIOR gaps -- two 3-techniques on the guards and two
# 1-techniques on the centre -- so nobody on the line owned anything outside the tackles, every
# lane a lineman held was in the middle, and on a pass all four rushed at one man. This is a real
# 4-3 over: the ends in the C gaps outside the tackles (5-technique), a 3-technique in one B gap and
# a 1-technique in the other side's A gap. The second level owns what is left. ⚠️ `GAPS` is the
# OFFENCE's table and its names run one off football's ('B' is the A gap), so the front keeps its
# own and the offence's is untouched.
FRONT_GAP_LADDER = ('D-left', 'C-left', 'B-left', 'A-left', 'A-right', 'B-right', 'C-right', 'D-right')
FRONT_GAP_Y = {k: v * LINE_SPLIT for k, v in {'A': 1.1, 'B': 3.35, 'C': 5.25, 'D': 7.5}.items()}
BASE_FRONT_GAPS = {'dl1': 'C-left', 'dl2': 'B-left', 'dl3': 'A-right', 'dl4': 'C-right'}
WIDE_PASS_RUSH = True            # a front expecting a pass aligns its ends wide (`FRONTS['passRush']`)
PASS_RUSH_FRONT_GAPS = {'dl1': 'D-left', 'dl2': 'B-left', 'dl3': 'A-right', 'dl4': 'D-right'}
# who a lineman in each gap shades: the inside blocker bordering it (centre, guard, tackle, end)
_FRONT_SHADE_ON = {'A': 'ol3', 'B': 'ol4', 'C': 'ol5', 'D': 'hb'}


# ⚠️ A TWO-GAP NOSE OWNS BOTH A GAPS FROM HEAD-UP ON THE CENTRE (owner, 2026-10-05, the 3-4). Seven men in a box of eight
# gaps leave one unowned; in the 4-3 that is a D gap, which the edge rules cover, and in a one-gap 3-4 it was an A gap --
# inside runs 5.43 ypc against the 4-3's 4.88. The 3-4's answer is the nose: lined up on the centre, his lane is the
# middle of the line, and the inside backers take the B gaps.
# ⚠️ BUILT AND NOT USED: head-up, the nose was moved off the ball by whichever blocker took him and both A gaps opened --
# the 3-4's base front 5.20 -> 6.20 ypc. The 3-4 plays a shaded nose (`FRONTS['base34']`).
TWO_GAP_NOSE = 'A-0'


def frontGapY(gap: str) -> float:
    """Where a front gap is, by football's name ('C-left')."""
    if gap == TWO_GAP_NOSE:
        return 0.0
    letter, side = gap.split('-')
    return FRONT_GAP_Y[letter] * (-1.0 if side == 'left' else 1.0)


def frontTechniqueY(gap: str) -> float:
    """Where the lineman who owns this gap lines up: on the outside shoulder of the blocker inside
    it -- the same rule as `techniqueY`, for the front's own gaps."""
    if gap == TWO_GAP_NOSE:
        return 0.0                                # head-up on the centre
    letter, side = gap.split('-')
    sgn = -1.0 if side == 'left' else 1.0
    anchor = abs(OFFENSE_ALIGNMENT[_FRONT_SHADE_ON[letter]][1])
    return sgn * anchor + sgn * BODY_RADIUS


def shiftedFrontGaps(sign: int, base: Optional[dict] = None) -> dict:
    """Each down lineman's gap, slanted `sign` gaps along the ladder (0 is the front as called)."""
    out = {}
    for slot, gap in (BASE_FRONT_GAPS if base is None else base).items():
        if gap not in FRONT_GAP_LADDER:
            out[slot] = gap                       # the two-gap nose stays on the centre
            continue
        i = FRONT_GAP_LADDER.index(gap) + int(sign)
        out[slot] = FRONT_GAP_LADDER[max(0, min(len(FRONT_GAP_LADDER) - 1, i))]
    return out


def shiftedFront(sign: int) -> dict:
    """The four down linemen, each in a gap, slanted toward `sign`.

    ⚠️ FOUR MEN, SIX GAPS -- so a front is four CONSECUTIVE gaps and the question is which edge
    it gives up. Slanting toward the offence's right abandons its left edge and vice versa,
    which is what makes the call a real bet rather than a free choice.

    ⚠️ IT USED TO DEAL FIVE, AND WIRING IT WAS SILENTLY ADDING A PASS RUSHER. Written when the
    front was five down linemen in gaps, it placed `dl5` at `LINE_DEPTH` -- but `dl5` has been
    an OFF-BALL player since 2026-09-08, and he is the A-gap man the balance rests on. So an
    earlier attempt to wire this measured sacks at **13.56%** against a 7.0 target, and the
    cause was never the slant: it was a fifth body walking up onto the line every snap.

    ⚠️ AND AT FOUR MEN `sign == 0` REALLY IS BALANCED, unlike the five-man case this replaces.
    Six gaps minus four men leaves three windows, and the middle one is symmetric -- it is the
    base alignment exactly, so a defence that does not slant is byte-identical to one that
    cannot.
    """
    # ⚠️ NOW ALONG THE FRONT'S OWN GAP LADDER (2026-09-26): a slant moves every man one gap toward
    # `sign`, and the base front is `sign == 0` exactly.
    return {slot: (frontDepthAt(frontTechniqueY(g)), frontTechniqueY(g)) for slot, g in shiftedFrontGaps(sign).items()}


def frontShiftRead(rng, instinct: float, towardPositiveY: bool) -> int:
    """Which way the front slants: a read, not a guess and not clairvoyance.

    ⚠️ AT NEUTRAL IT IS A COIN FLIP, WHICH IS THE ONLY DEFENSIBLE ANCHOR -- with no information
    you are right half the time. `FRONT_READ_EDGE` is how far skill moves you off that, and it
    is a genuinely new constant rather than a derivation; it is named so, and at 0.5 it spans
    25-75% across the attribute range.

    ⚠️ `skill` USES THIS FILE'S OWN CONVENTION, `(instinct - 60) / 40` clamped, the same mapping
    `seesThrough` uses to decide whether a man buys a fake -- which is the same question asked
    about a different thing, so it should not get a second scale.
    """
    skill = max(0.0, min(1.0, (float(instinct) - 60.0) / 40.0))
    odds = 0.5 + (skill - 0.5) * FRONT_READ_EDGE
    good = (rng.random() < odds) if rng is not None else odds >= 0.5
    toward = 1 if towardPositiveY else -1
    return toward if good else -toward


TWO_HIGH_WIDTH = 8.0     # yards off the middle each of two deep safeties aligns
DEFENSE_ALIGNMENT = {
    'de':  (4.5, -5.0 * LINE_SPLIT),        # off the ball now, over the tight end
    # ⚠️ THE SECOND LEVEL WAS ENTIRELY ON ONE SIDE, AND NOTHING JUSTIFIED IT. The three
    # off-ball front players sat at `de` -5.0, `dl5` -2.0 and `lb` +2.0 -- a span of -5 to +2
    # with NOTHING right of +2.0, while the gaps run out to +/-7.5. Measured over 3,000 carries
    # that is visible straight down the gap table: C-LEFT stuffed **22.0%** of runs (the end is
    # there) against C-RIGHT's **5.6%**, and C-right gave up **10.58 yards a carry** against
    # C-left's 5.36. The interior was never the problem -- the B gaps already run 4.3-5.3 yards
    # with 2.06 defenders at the hole, which is real football.
    #
    # ⚠️ `de` IS ANCHORED AND `lb` IS THE MIRROR. The end aligns at -5.0 because the tight end
    # is at -6.0, which is a real alignment tied to the offence's formation; so the balance is
    # struck by mirroring HIM rather than by choosing a width. `dl5` does NOT move -- see the
    # note on his own line; there is no A gap to put him in and he is a pass rusher.
    #
    # ⚠️ MEASURED: ypc **8.85 -> 6.99**, p90 **11.5 -> 9.2** (real 10), 25+ runs 8.3% -> 6.3%,
    # and C-right 9.46 -> 5.42, which now matches B-right. ⚠️ A wider spread (-7.5/0/+7.5) is
    # gap-sound on paper and scores BETTER on shape (p50 3.1, 4-6 band 13.0%) but leaks the B
    # gaps by three yards each, because the A-gap man is then the only interior help; and the
    # classic stacked look (-3.35/0/+3.35) is the WORST of the lot (ypc 9.26) since no down
    # lineman is outside +/-3.35 and the edge is left to nobody. How wide the front should sit
    # is the front-SHIFT question, not the balance question.
    'lb':  (4.5, 5.0 * LINE_SPLIT),
    'cb1': (6.0, -18.0),
    'cb2': (6.0, 16.0),
    # ⚠️ TWO DEEP NOW (owner, 2026-09-24: eleven a side). The second safety is nameless, like the
    # front: the named defenders are still the five the roster maps onto, and he is scenery with
    # physics. Two-high puts each over a half, between the hash and the numbers.
    's':   (12.0, -TWO_HIGH_WIDTH),
    's2':  (12.0, TWO_HIGH_WIDTH),
    # ⚠️ ALIGNED IN THE GAPS THEY ARE RESPONSIBLE FOR, NOT HEAD-UP ON THE BLOCKERS. A down
    # lineman's job is a GAP (`FillGap`), and the front used to align at the blockers' own
    # y (-4.5, -2.2, 0, +2.2, +4.5) while the gaps sit at +/-1.10, +/-3.35, +/-7.5 -- so
    # NOBODY started in the gap he was assigned to, and every lineman's first move was
    # SIDEWAYS to reach it while the blocker charged him. Measured: 100% of down linemen want
    # `gap`, and their aiming point was **2.11 yards off their own lane**.
    #
    # ⚠️ REPORTED FROM THE VIEWER (owner, 2026-09-18): *"the defensive line just seems to be
    # getting pushed around too easily. and they are still just waiting for the o-lineman to
    # come meet them. there's no clash in the space between them... most of them still kind of
    # hover where they started."* They were not hovering, they were sliding: measured, forward
    # velocity +0.11/-0.11/+0.02 over the first three ticks against a lateral 1.11/2.07/2.13.
    #
    # ⚠️ AND IT RESTORES THE DEFENSIVE WIN CONDITION THAT NOTHING ELSE COULD. §46 tried three
    # physical escapes from a block (a positional shed, real hands, a shoulder to work) and all
    # three measured inert; stuffs sat at 0.2-2.1% against a real 18%. Aligning the front in its
    # gaps takes forward velocity to **-0.83/-1.29/-0.60** and stuffs to **31%**, with no change
    # to the physics at all. The front could not win because it was never pointed at anything.
    #
    # ⚠️ IT NOW OVERSHOOTS -- 31% against a real 18%, p50 0.7 against 3.0 -- which is the same
    # magnitude of wrongness as before in the opposite direction, and is a calibration question
    # rather than a structural one. Both sides finally have a working mechanism.
    #
    # ⚠️ AND THE STALE COMMENT AT `GAPS` WAS RIGHT ALL ALONG: it still reads "the four down
    # linemen at -3.5, -1.2, 1.2, 3.5 -- so the front is aligned IN the interior gaps by
    # construction". That was true of the FOUR-man front; the five-man head-up front broke it
    # in 2026-09-08 and the comment was left describing a front that no longer existed.
    # ⚠️ FOUR DOWN LINEMEN, EACH IN AN INTERIOR GAP (owner, 2026-09-18: *"what if we went back
    # to 4 down lineman in the gaps instead of 5? defenses typically have 4 at most anyway"*).
    # Four men and four interior gaps is BALANCED and symmetric with nobody left over, which
    # five never was: five in six gaps forced one man head-up on the centre, and measured he was
    # the only lineman with no forward velocity at all (+1.40, +1.25, **-0.03**, +0.61).
    #
    # ⚠️ IT IS ALSO WHAT THE `GAPS` COMMENT DESCRIBED BEFORE 2026-09-08, when the front was four
    # at -3.5, -1.2, +1.2, +3.5. The five-man front was added to fix a MAN COUNT (the offence
    # fields ten and the defence fielded nine); the man is kept, he is simply not a lineman.
    #
    # ⚠️ MEASURED, IT MOVES BOTH PHASES TOWARD REAL AT ONCE, which nothing else on this branch
    # has done: run ypc **6.30 -> 4.14** against a real 4.26 with every lineman now carrying
    # forward velocity (+1.43, +1.62, +1.43, +0.56), and on the pass sack 10.28% -> **8.48%**
    # (target 7.0), pressure 22.80% -> **29.72%** (35.0), completion 61.38% -> **64.47%** (65.0)
    # and interceptions 3.00% -> **2.32%** (2.3).
    #
    # ⚠️ THE SHAPE IS THE COST AND IT IS NOT SMALL: stuffs 30.3% -> 37.7% against a real 18%,
    # p50 0.7 -> 0.2, the 4-6 band 7.9% -> 4.8%. Four men who can all penetrate beat four who can
    # plus one who cannot, so the front is now too effective rather than too passive. ⚠️ The
    # counter is a BLOCKING SCHEME, which is the owner's own next item: five blockers against
    # four linemen leaves a spare, and `_pairTheLine` simply leaves him unpaired instead of
    # doubling or climbing.
    # ⚠️ BY GAP NOW (2026-09-26, `BASE_FRONT_GAPS`): the ends outside the tackles, a 3-technique
    # and a 1-technique inside. The history above is of the all-interior front this replaces.
    'dl1': (frontDepthAt(frontTechniqueY(BASE_FRONT_GAPS['dl1'])), frontTechniqueY(BASE_FRONT_GAPS['dl1'])),   # 5-technique, C gap
    'dl2': (frontDepthAt(frontTechniqueY(BASE_FRONT_GAPS['dl2'])), frontTechniqueY(BASE_FRONT_GAPS['dl2'])),   # 3-technique, B gap
    'dl3': (frontDepthAt(frontTechniqueY(BASE_FRONT_GAPS['dl3'])), frontTechniqueY(BASE_FRONT_GAPS['dl3'])),   # 1-technique, A gap
    'dl4': (frontDepthAt(frontTechniqueY(BASE_FRONT_GAPS['dl4'])), frontTechniqueY(BASE_FRONT_GAPS['dl4'])),   # 5-technique, C gap
    # ⚠️ THE FIFTH MAN COMES OFF THE BALL RATHER THAN BEING DELETED. He was added in 2026-09-08
    # to fix a man count (the offence fields ten and the defence fielded nine) and that count
    # still has to hold; he is simply not a lineman. `onTheLine` is computed from alignment
    # depth, so standing here gives him a second-level job on a run by itself.
    # ⚠️ HE KEEPS THE SLOT NAME, and that is deliberate rather than untidy -- `initiative.resolve`
    # maps the pass rush onto these slots, so renaming him out of `DEFENSE_LINE` silently removed
    # a rusher and took sacks 8.48% -> 3.28%. ⚠️ The cost is that he also keeps
    # `SIMPLE_REACTION_SHARE`'s fast get-off, which belongs to a man keying the body in front of
    # him and not to one reading a play from depth. Small, and named so it is not forgotten.
    # ⚠️ NOT HEAD-UP ON THE CENTRE, AND THERE IS NO A GAP TO PUT HIM IN. A first version of the
    # balance moved him to 0.0 reasoning that the four down linemen leave the middle open -- they
    # do not: they sit at +/-1.10, which is either side of the centre already, so y=0.0 is a nose
    # squared up on a blocker with no gap to attack. `shiftedFront`'s own docstring warns about
    # exactly that. ⚠️ AND HE IS A PASS RUSHER (`DEFENSE_LINE`), so it cost the whole pass rush:
    # measured over 4,000 dropbacks, sacks **8.20% -> 5.30%** and pressure 29.18% -> 24.68%,
    # against a 7.0 target. Moving the LINEBACKER, which is the balance that was actually wanted,
    # costs 8.70% -> 8.20% -- nothing. Keep him off-centre.
    'dl5': (4.5, -2.0),          # off the ball, off the centre's outside shoulder
}



def scrambleAt(field) -> Optional[float]:
    """Play-clock time the quarterback left the pocket, or None.

    A picture carries the field it was taken from; whether he has SEEN it is the caller's
    business (`RunRoute._drillDue` gates it on the receiver looking).
    """
    real = getattr(field, 'field', field)
    qb = real.get('qb') if hasattr(real, 'get') else None
    job = liveObjective(qb) if qb is not None else None
    return job.scrambleAt if isinstance(job, Passer) and job.scrambling else None


def mirrorGap(gap: str) -> str:
    """The same gap on the other side of the ball."""
    name, side = gap.split('-')
    return f"{name}-{'left' if side == 'right' else 'right'}"


def counterPuller(gap: str) -> str:
    """The guard on the BACKSIDE of a counter to `gap` -- the one who pulls across."""
    return 'ol2' if GAPS.get(gap, 0.0) >= 0.0 else 'ol4'


def counterPullers(gap: str) -> Tuple[str, ...]:
    """Who pulls on a counter to `gap`: the backside guard, and the backside tackle if
    `COUNTER_TACKLE_PULLS` (the counter trey)."""
    right = GAPS.get(gap, 0.0) >= 0.0
    return (('ol2', 'ol1') if right else ('ol4', 'ol5')) if COUNTER_TACKLE_PULLS else (counterPuller(gap),)


def sweepPullPlan(field, gap):
    """(pullers, pinner, pinMan) for a pin-and-pull sweep to `gap`, read from where everybody lined up at the snap.

    The play-side guard pulls. The play-side tackle pulls with him only if an inline tight end or wing outside him can
    pin the end -- the outermost defender on the line on that side -- or the end would be nobody's."""
    right = GAPS.get(gap, 0.0) >= 0.0
    sgn = 1.0 if right else -1.0
    guard, tackle = ('ol4', 'ol5') if right else ('ol2', 'ol1')
    t = field.get(tackle)
    pinner = pinMan = None
    if t is not None:
        wings = [m for m in field.side(OFFENSE) if m.slot in INLINE_MAN and abs(m.x - field.los) < INLINE_DEPTH
                 and (m.y - t.y) * sgn > 0.0]
        ends = [d for d in field.side(DEFENSE) if d.slot in DEFENSE_LINE and d.onTheLine and d.y * sgn > 0.0]
        if wings and ends:
            pinner = min(wings, key=lambda m: abs(m.y - t.y)).slot
            pinMan = max(ends, key=lambda d: d.y * sgn).slot
    return ((guard, tackle) if pinner else (guard,)), pinner, pinMan


def pullTurnY(field, gap):
    """Where a sweep's pullers turn up: outside the last bodies on the line on the play side -- the pin and the man it
    pins -- and never inside the called gap.

    ⚠️ TURNED UP AT THE D GAP HE TURNED INTO HIS OWN PIN (owner, Film Room 2026-10-04: *"often it seems they get stuck in
    traffic trying to get to the corner"*): the wing's block on the end sits five yards wide, right on that gap, and the
    puller met it at 1.5-3 yd/s."""
    gapY = GAPS.get(gap, 0.0)
    sgn = 1.0 if gapY >= 0.0 else -1.0
    out = abs(gapY)
    for m in field.everyone() if hasattr(field, 'everyone') else list(field.actors.values()):
        onLine = (m.slot in INLINE_MAN or m.slot in OFFENSE_LINE or (m.slot in DEFENSE_LINE and m.onTheLine))
        if onLine and m.y * sgn > 0.0 and abs(m.x - field.los) < INLINE_DEPTH:
            out = max(out, abs(m.y) + 3.0 * BODY_RADIUS)
    return sgn * out


def backIsBeside(qb, back):
    """A back lined up beside the quarterback (the gun) rather than behind him (I, singleback, pistol)."""
    return abs(back[1] - qb[1]) > abs(back[0] - qb[0])


def meshFor(los, qb, back, gap):
    """(mesh, stand): where the back takes the ball and where the quarterback gives it from.

    ⚠️ DERIVED FROM WHERE THE TWO MEN LINE UP, so every formation gets a handoff for free.
    A back BEHIND the quarterback (I, singleback, pistol) meets him on the line to the hole, at
    least `MESH_DEPTH` off the ball -- an under-centre quarterback has to drop to get there, a
    pistol one is nearly on it. A back BESIDE him (shotgun) crosses the quarterback's face, and
    the quarterback, already at depth, only has to extend the ball.
    """
    gapY = GAPS.get(gap, 0.0)
    sgn = 1.0 if gapY >= 0.0 else -1.0
    beside = backIsBeside(qb, back)
    if beside:
        mesh = (qb[0] + GUN_MESH_AHEAD, qb[1] + (gapY - qb[1]) * 0.25)
        return mesh, (qb[0], mesh[1] - HANDOFF_SIDE * sgn)
    depth = max(MESH_DEPTH, los - qb[0] + GUN_MESH_AHEAD)
    mesh = (los - depth, back[1] + (gapY - back[1]) * 0.25)
    return mesh, (mesh[0] + 0.2, mesh[1] - HANDOFF_SIDE * sgn)


def meshPoint(los, backY, gap):
    """Where the back takes the ball: behind the line, a quarter of the way toward his hole.

    ⚠️ ONE DEFINITION, READ BY BOTH MEN. The back runs to it and the quarterback stands beside it,
    and each works it out from the call and where he sees the back -- so they meet by construction
    rather than by two copies of the geometry agreeing.
    """
    return (los - MESH_DEPTH, backY + (GAPS.get(gap, 0.0) - backY) * 0.25)


SCREEN_DRIFT_YARDS = 1.5          # how far a screen target drifts outside after stepping back
SCREEN_RELEASE_SECONDS = 1.0      # the one-count the line and the back hold the rush on a back screen
SCREEN_RB_DEPTH = -3.5            # where a back screen is caught, yards from the line: behind the scrum
SCREEN_ARRIVE_YARDS = 1.0         # a screen man has reached his spot within this, depth and width
SCREEN_QB_DRIFT = 3.0             # yards a passer retreats past his drop on a back screen
SCREEN_WING = True                # the tight end lines up beside the receiver on a receiver screen
BACKFIELD_DEPTH = 1.0             # a man this far behind the line is in the backfield (`_givesWay`)
SCREEN_WING_WIDTH = 2.0           # ...this far inside him
SCREEN_WING_DEPTH = 1.0           # ...and this far off the ball


SCREEN_POST_DEPTH = 1.0           # where a back screen's convoy sets up, yards past the line
SCREEN_POST_SPACING = 2.5         # yards between the men in that convoy
SCREEN_WALL_REACH = 8.0           # a defender this near the catch is coming at it (`ScreenBlock._threat`)
SCREEN_RELEASE_DEPTH = 1.5        # how far behind the line a screen blocker gets out, clear of the rush
SCREEN_CLIMB_YARDS = 3.0          # a convoy man with nobody to block keeps this far upfield of himself
CATCH_OWN_LANE = True             # a man who caught it runs his own lane, not the nearest run gap


def screenReleased(a, clock: Optional[float] = None) -> bool:
    """Has he let his man go for the screen. The field reads this to end his block
    (`FieldState._reformEngagements`) and to keep him out of the pairings (`_pairTheLine`, the back's
    pickup in `_resolveEngagements`).

    ⚠️ THE COUNT RELEASES HIM, NOT HIS NEXT DECISION (2026-09-28). A set-then-release blocker turns
    into his wall job when he next decides, and an engaged man does not decide -- so a tight end still
    in protection at the count picked up the rusher his tackle had just let go and held him for 1.3s,
    the rush the play invites stopped dead on the man who was meant to be leading the back. Once the
    clock is past his count the field treats him as gone, whether or not he has turned yet."""
    o = getattr(a, 'objective', None)
    if isinstance(o, ScreenBlock) or (isinstance(o, ScreenRelease) and o.released):
        return True
    return isinstance(o, _ScreenHold) and clock is not None and clock + 1e-9 >= o.releaseAt


def screenPost(spot, side, rank, n):
    """Where the `rank`th man of a back screen's convoy sets up: in front of the catch, the nearest
    blocker outermost, the rest spaced back toward the ball."""
    sx, sy = spot
    return (SCREEN_POST_DEPTH, sy + side * (1.0 - SCREEN_POST_SPACING * rank))


@dataclass
class ScreenBlock(LeadBlock):
    """Wall off the screen.

    ⚠️ THE TIMING IS THE PLAY (owner, 2026-09-28: *"RB screens where some lineman and the TE pull off
    the line letting the rush come through and then dumping the ball off to the RB"*). On a back
    screen the line pass-sets for a beat (`ScreenSetLine`) so the rush believes it has beaten a pass
    protection, then lets its men GO and gets out in front of the catch -- the convoy, one post each
    (`screenPost`) -- and leads the back once he has it. On a receiver screen there is no hold: the
    blocker goes at the snap to the man over the catch and walls him off.

    ⚠️ HIS MAN IS LET GO BY THE FIELD, NOT BY HIM. An objective decides off a `Picture` and must not
    change anybody else (`LeadBlock`), so being a `ScreenBlock` IS the release (`screenReleased`) and
    `_reformEngagements` ends the block and keeps the line from pairing him again.

    ⚠️ A LEADBLOCK, NOT A WRAPPER ROUND ONE. The engine asks `isinstance(a.objective, LeadBlock)` in
    the places that matter -- who may engage a man at the second level, whose block sheds and ages --
    and a wrapper answers no to all of them, so a wall built as one could not block anybody.

    ⚠️ ON A RECEIVER SCREEN HIS MAN IS HIS RANK IN THE CALL, NOT A READ OF HIS TEAMMATES. Screen
    blocking is a rule learned before the snap -- the first man out takes the nearest threat to the
    catch, the second the next -- so he counts the defenders nearest the catch and takes number
    `rank`. The rush is nobody's: those are the men the play is letting in.

    ⚠️ BEFORE THE CATCH THE WALL GOES UP BETWEEN HIS MAN AND THE CATCHER, NOT THE PASSER. `LeadBlock`
    walls a man off from whoever has the ball, and until the throw that is the quarterback -- so a
    tight end sent to wall the corner off a now screen ran straight upfield between the corner and
    the backfield, eleven yards inside the play.
    """
    catcher: str = 'wr1'                           # who the screen is thrown to
    spot: Optional[Tuple[float, float]] = None     # (yards from the line, y) where the ball is caught
    post: Optional[Tuple[float, float]] = None     # (yards from the line, y) his convoy post, back screen
    rank: int = 0
    looksLike: str = 'LeadBlock'
    chosen: bool = False

    def _catchPoint(self, a, field):
        if self.spot is not None:
            return (field.los + self.spot[0], self.spot[1])
        t = field.get(self.catcher)
        return t.pos if t is not None else a.pos

    def _choose(self, a, field):
        self.chosen = True
        where = self._catchPoint(a, field)
        free = sorted((d for d in field.side(DEFENSE)
                       if d.x >= field.los - 0.5 and not getattr(d, 'engagedWith', None)
                       and not isJob(d, 'RushPasser')),
                      key=lambda d: _field.distance(d.pos, where))
        if free:
            self.stalk = free[min(self.rank, len(free) - 1)].slot

    def _threat(self, a, field):
        """On a back screen: the man coming at the catch that is his to take, if anybody is yet.

        ⚠️ THE CONVOY BLOCKS WHOEVER COMES, NOT A SPOT. Standing on his post until the catch, the
        wall watched a linebacker in man coverage follow the back underneath it into the backfield,
        and the passer, seeing the back covered, held the ball. Anybody but the rush (the rush is the
        play) inside `SCREEN_WALL_REACH` of the catch is a threat, and he takes the one at his rank."""
        where = self._catchPoint(a, field)
        near = sorted((d for d in field.side(DEFENSE)
                       if not getattr(d, 'engagedWith', None) and not isJob(d, 'RushPasser')
                       and _field.distance(d.pos, where) <= SCREEN_WALL_REACH),
                      key=lambda d: _field.distance(d.pos, where))
        # fewer threats than blockers: the spare man holds his post for the next one through, rather
        # than doubling a teammate's man (which put two linemen on one backer)
        return near[self.rank].slot if self.rank < len(near) else None

    def target(self, a, field, at):
        # ⚠️ ENGAGED OR NOT, BEFORE THE CATCH HE WALLS HIS MAN OFF FROM THE CATCHER. This held only
        # while he was free; once his hands were on the corner it fell through to `LeadBlock`, which
        # walls a man off from the ball, and before the throw the ball is the passer's -- so he
        # stepped inside toward the quarterback and a man-coverage corner slid outside him after the
        # receiver: engaged at 0.31s, lost at 0.56s, the corner making the tackle at the catch.
        if field.ballCarrier != self.catcher and a.engagedWith:
            self.stalk = self.committed = a.engagedWith
        if field.ballCarrier != self.catcher:
            if self.post is not None and not self.stalk:
                man = self._threat(a, field)
                if man is None:
                    # ⚠️ HE GETS OUT BEHIND THE LINE, THEN CLIMBS (2026-09-28). Walking straight to his
                    # post took the lineman upfield across the face of the rusher he had just let go:
                    # the two bodies met and the rusher crawled at 1.5 yards a second for a second, so
                    # the rush the play invites was still at the line when the back caught it and ran
                    # him down from the front. Like a pull (`LeadBlock.pull`), he goes flat behind his
                    # own line until he is level with his post, which opens the inside for the rush.
                    py = self.post[1]
                    if not self.pulled and abs(a.y - py) > PULL_TURN_WIDTH:
                        return (field.los - SCREEN_RELEASE_DEPTH, py)
                    self.pulled = True
                    return (field.los + self.post[0], py)
                self.stalk = man
            if not self.chosen and self.post is None:
                self._choose(a, field)
            d = field.get(self.stalk) if self.stalk else None
            if d is not None:
                self.committed = self.stalk
                cx, cy = self._catchPoint(a, field)
                vx, vy = cx - d.x, cy - d.y
                n = _m.hypot(vx, vy)
                if n <= 1e-6:
                    return (d.x, d.y)
                step = min(n * 0.5, BODY_RADIUS * 1.3)
                return (d.x + vx / n * step, d.y + vy / n * step)
        # ⚠️ AFTER THE CATCH THE CONVOY BLOCKS FROM WHERE IT IS (owner, 2026-09-28: *"as soon as the RB
        # catches it, the blockers immediately turn around and run towards the RB instead of hunting
        # for defenders to block"*). A wall man with no man yet fell to `LeadBlock`'s lead-the-ball
        # branch, which aims just ahead of the carrier -- right for a lead blocker who starts beside
        # the back, and on a screen, where the wall is already five yards in front of the catch, a
        # run straight back to him. A man in front of the ball takes the nearest free defender in
        # front of it (not one a teammate has, `assignedMen`) and walls him off; with nobody there
        # he keeps climbing ahead of the ball.
        c = field.get(self.catcher) if field.ballCarrier == self.catcher else None
        if c is not None and not self.stalk and not a.engagedWith and a.x > c.x:
            taken = assignedMen(field, a)
            ahead = [d for d in field.side(DEFENSE)
                     if not getattr(d, 'engagedWith', None) and d.slot not in taken
                     and d.x >= c.x - 0.5]
            if not ahead:
                return (a.x + SCREEN_CLIMB_YARDS, a.y)
            self.stalk = self.committed = min(ahead, key=lambda d: _field.distance(d.pos, a.pos)).slot
        return LeadBlock.target(self, a, field, at)


class _ScreenHold:
    """Hold the base job until `releaseAt`, then become `block`. ⚠️ HE CHANGES ONLY HIMSELF, and a
    real `PassBlock`/`ProtectPocket` until then, so every protection rule applies to the set."""

    def target(self, a, field, at):
        if field.clock + 1e-9 >= self.releaseAt and self.block is not None \
                and getattr(a, 'objective', None) is self:
            a.objective = self.block
            return self.block.target(a, field, at)
        return super().target(a, field, at)


@dataclass
class ScreenSetLine(_ScreenHold, PassBlock):
    """A lineman on a back screen: a real pass set, then out in front (`ScreenBlock`)."""
    releaseAt: float = SCREEN_RELEASE_SECONDS
    block: Optional[Objective] = None
    looksLike: str = 'PassBlock'


@dataclass
class ScreenSetBack(_ScreenHold, ProtectPocket):
    """A tight end or back on a back screen: in protection, then out in front (`ScreenBlock`)."""
    releaseAt: float = SCREEN_RELEASE_SECONDS
    block: Optional[Objective] = None
    looksLike: str = 'ProtectPocket'


@dataclass
class ScreenRelease(CheckRelease):
    """The back on a screen: block for a count whatever comes, then slip out to his spot behind
    the line on the screen side and turn to the passer.

    ⚠️ HE GOES WHETHER OR NOT THE RUSH IS PICKED UP, which is the one thing a check-release never
    does. The rush coming through is the point of the play: the passer lets it come and puts the
    ball over it."""
    at: float = SCREEN_RELEASE_SECONDS
    side: float = -1.0

    def _live(self, a, field):
        # ⚠️ A BLITZER IN HIS HANDS KEEPS HIM IN (2026-09-28). The rush the screen invites is the
        # line's; a free man coming at the passer is still his, and letting go of him to run the
        # screen measured as a sack on 11% of back screens, 16 of 19 by that one man. With his
        # hands on him at the count he stays in, as a check-release does, and the play goes elsewhere.
        # ⚠️ NOT A BLITZ READ. Reading a blitzer before the count and staying in was tried: he stayed in
        # on 28% of back screens and the sacks did not move, because the man sacking is the free runner
        # the protection never accounted for (`Actor.unblocked`), whom nobody can pick up. Against him
        # the screen is the answer -- the ball goes over him -- so the back goes.
        if not self.released and not self.committed and a.engagedWith:
            self.committed = True
        if not self.released and not self.committed and field.clock + 1e-9 >= self.at:
            self.released = True
            box = max(abs(OFFENSE_ALIGNMENT[s][1]) for s in OFFENSE_LINE)
            self.runner = RunRoute(route=self.route, breakYards=SCREEN_DRIFT_YARDS,
                                   stemY=self.side * (box + BODY_RADIUS + CHECK_RELEASE_WIDTH))
        self.current = self.runner if self.released else self.protect
        return self.current


# ⚠️ A DRAW IS A PASS UNTIL THE HANDOFF, AND THAT IS WHAT FOOLS ANYONE (owner, 2026-09-26: *"the
# draws and counters need to be worked on. misdirection and fooling the defense may help"*). The
# field had no draw at all -- the concept carried its gap mix and ran as `inside`, a run from the
# snap that no defender could mistake. Now the quarterback drops as deep as a pass would take him,
# the back sets beside him SHOWING pass protection, and the line really does pass-set (`DrawBlock`)
# -- so a defender reading the blockers reads pass, rushes and drops, and has to re-read the
# handoff one reaction later with the rush already upfield of the ball.
@dataclass
class DrawBlock(Objective):
    """Pass-set until the ball is handed off, then block the run from wherever that leaves you."""
    first: Optional[Objective] = None
    then: Optional[Objective] = None
    carrier: str = 'rb'
    current: Optional[Objective] = None

    def __post_init__(self):
        self.current = self.first

    def _live(self, a, field):
        handed = getattr(field, 'ballCarrier', None) == self.carrier
        self.current = self.then if handed else self.first
        return self.current

    def intent(self, a, field) -> str:
        return (self.current or self.first).intent(a, field)   # a report, not a read (`CheckRelease.intent`)

    def target(self, a, field, at):
        return self._live(a, field).target(a, field, at)

    def facing(self, a, field, at):
        return self._live(a, field).facing(a, field, at)

    def look(self, a, field, at):
        """Where the job he is actually doing wants his eyes (`Actor.lookWant`)."""
        live = self.current if hasattr(self, 'current') and self.current is not None else liveObjective(a)
        f = getattr(live, 'look', None) if live is not None and live is not self else None
        return f(a, field, at) if f is not None else None

    def arrive(self, a, field) -> bool:
        live = self._live(a, field)
        return live.arrive(a, field) if hasattr(live, 'arrive') else True

    def desire(self, a, pic) -> str:
        live = self.current
        return live.desire(a, pic) if live is not None and hasattr(live, 'desire') else ''


@dataclass
class HandOff(Objective):
    """The quarterback's job on a run: meet the back at the mesh, give him the ball, sell the fake.

    ⚠️ HE STANDS BESIDE THE BACK'S PATH, NOT ON IT. The back reads the same mesh point
    (`CarryTheBall.meshPoint`) and runs through it toward his hole, so a quarterback standing ON
    the point is standing in the way. He takes it from the far side of the hole, which is where a
    handoff is made from.

    ⚠️ THE EXCHANGE IS NOT HIS DECISION, it is a fact about where the two men are, so it lives on
    the field (`FieldState._exchange`) rather than here.
    """
    carrier: str = 'rb'
    gap: str = 'B-right'
    meshSeconds: float = MESH_SECONDS
    mesh: Optional[Tuple[float, float]] = None
    stand: Optional[Tuple[float, float]] = None     # where he gives it from (`meshFor`)
    toss: bool = False                               # a sweep: he pitches it rather than handing it over (`SWEEP_TOSS`)

    def spot(self, field):
        if self.stand is not None:
            return self.stand
        # ⚠️ A LANDMARK FROM THE CALL, NOT A READ OF THE BACK. He cannot see a back seven yards
        # behind him, and working the mesh out from where he SAW him left him standing still
        # until the back came into view -- measured, no first step until 0.94s, and two runs in
        # three never exchanged at all. A quarterback goes to the spot the play puts him on.
        if self.mesh is None:
            return None
        mx, my = self.mesh
        sgn = 1.0 if GAPS.get(self.gap, 0.0) >= 0.0 else -1.0
        return (mx + 0.2, my - HANDOFF_SIDE * sgn)

    def intent(self, a, field) -> str:
        return 'mesh' if field.ballCarrier == a.slot else 'fake'

    def arrive(self, a, field) -> bool:
        return field.ballCarrier == a.slot

    def target(self, a, field, at):
        if field.ballCarrier == a.slot:
            return self.spot(field)
        # ⚠️ THE FAKE ONLY EVER RETREATS, for the same reason `Dropback` does: returning the spot
        # unconditionally walks him back into the pile he just handed off in front of.
        want = field.los - HANDOFF_FAKE_DEPTH
        return (want, a.y) if a.x > want + 0.15 else None

@dataclass
class Formation:
    """Where a side lines up, as DATA rather than a constant with exceptions carved out of it.

    ⚠️ THE ENGINE HAD ONE FORMATION FOR EVERY PLAY IN FOOTBALL, and the tell was that the run
    call reached in and moved the tight end at snap time -- a second formation expressed as a
    patch on the first. `OFFENSE_ALIGNMENT` is now the `PRO_SET`'s own spots rather than the
    league's only answer, and a call names the set it is running from.

    ⚠️ `towardAim` IS A SHIFT, NOT A SPOT, and that distinction is the reason this is not just
    a dict. A lead blocker's DEPTH is a property of the formation; how far he slides toward the
    hole is a property of the PLAY, because it is derived from the gap. Football calls the
    first an alignment and the second a shift, and collapsing them would either freeze the
    tight end over the centre or push the whole set sideways.
    """
    name: str
    spots: Dict[str, Tuple[float, float]] = _dcField(default_factory=dict)
    towardAim: Tuple[str, ...] = ()        # slots that slide toward the play's aiming point
    aimShare: float = 0.0                  # ...and how far, as a share of it
    # ⚠️ A SHOTGUN BACK SETS ON THE SIDE AWAY FROM THE PLAY, so he crosses the quarterback's face
    # to take the ball -- the mesh a zone read is built on. His spot's width is the formation;
    # which side is the play.
    awayFromAim: Tuple[str, ...] = ()

    def place(self, field, side: str, aimY: float = 0.0) -> None:
        """Stand this side up. Only slots the formation names are moved."""
        for slot, (dx, dy) in self.spots.items():
            a = field.get(slot)
            if a is None or a.side != side:
                continue
            a.x = field.los + dx
            a.y = dy + (aimY * self.aimShare if slot in self.towardAim else 0.0)
            if slot in self.awayFromAim:
                a.y = -_m.copysign(abs(dy), aimY) if aimY else abs(dy)
            # ⚠️ THE FRONT IS AN ALIGNMENT FACT, SO A FORMATION THAT MOVES A MAN RESTAMPS IT --
            # BUT ONLY ON THE DEFENSIVE SIDE, WHICH IS THE ONLY SIDE THAT HAS EVER CARRIED IT.
            # `FieldState.align` stamps `onTheLine` inside its DEFENCE loop alone, so every
            # offensive actor sits at the dataclass default and always has. Stamping them here
            # looked like fixing an omission and is not: the test is a DEPTH threshold built
            # for a defensive front, and at -1.5 it puts the QUARTERBACK in it. The offensive
            # front is `OFFENSE_LINE`, a roster fact that needs no flag. Leaving it unset is a
            # gap; filling it with a number that means something else is a lie.
            if side == DEFENSE:
                a.onTheLine = abs(dx) <= SECOND_LEVEL_DEPTH


# ⚠️ TWO SETS, WHICH IS ONE MORE THAN THIS ENGINE HAS EVER HAD. The pro set is the base
# alignment; the I is the same thing with the tight end off the ball ahead of the carrier,
# which is what `OffenseCall.align` used to do by hand on every run.
PRO_SET = Formation('pro', dict(OFFENSE_ALIGNMENT))
# ⚠️ AN I BACK STANDS BEHIND THE QUARTERBACK, WHICH IS WHAT MAKES IT AN I. `OFFENSE_ALIGNMENT`
# offsets him to y = +2.0 -- right for a pro set, wrong for this -- and the formation inherited it,
# so every run in the model was taken from an offset back. Owner, 2026-09-18: *"its strange that
# the runner is aligned offset the QB as well."*
# ⚠️ IT IS THE REST OF THE LEFT/RIGHT ASYMMETRY. An offset back is nearer one side, so a run that
# way is shorter and a run the other way crosses the formation: measured, left/right ypc was
# 3.24 / 5.04 and becomes 7.24 / 7.28 with him centred. (The other half was the front's
# clairvoyant aim, above.)
# ⚠️ THE FULLBACK IS THE BLOCKING BACK NOW, AND THE TIGHT END GOES BACK ON THE LINE. With ten a
# side the I had to borrow the tight end to have a lead blocker at all, which took him off the
# end he blocks; the eleventh man is exactly that lead blocker.
I_FORM = Formation('i', {**OFFENSE_ALIGNMENT, 'hb': (-LEAD_BACK_DEPTH, 0.0),
                         'rb': (-I_BACK_DEPTH, 0.0)},
                   towardAim=('hb',), aimShare=LEAD_BACK_GAP_SHARE)
# The I without a lead back: the tight end stays on the line and blocks there.
SINGLEBACK = Formation('singleback', {**OFFENSE_ALIGNMENT, 'rb': (-I_BACK_DEPTH, 0.0)})
PISTOL = Formation('pistol', {**OFFENSE_ALIGNMENT, 'qb': (-PISTOL_QB_DEPTH, 0.0),
                              'rb': (-PISTOL_BACK_DEPTH, 0.0)})
SHOTGUN = Formation('shotgun', {**OFFENSE_ALIGNMENT, 'qb': (-GUN_QB_DEPTH, 0.0),
                                'rb': (-GUN_QB_DEPTH, GUN_BACK_OFFSET)},
                    awayFromAim=('rb',))
FORMATIONS = {f.name: f for f in (PRO_SET, I_FORM, SINGLEBACK, PISTOL, SHOTGUN)}
RUN_FORMATIONS = ('i', 'singleback', 'pistol', 'shotgun')
PASS_FORMATIONS = ('pro', 'singleback', 'pistol', 'shotgun')
# ⚠️ A DROPBACK IS THROWN FROM THE GUN (2026-09-29, Big Data Bowl 2023: the median passer lines up
# 4.5 yards deep at the snap; ours 1.5 on half of all dropbacks, and every pass in the light games,
# which name no formation and fell to the pro set). A quarterback throws from the gun because it
# hands him his depth and his view of the rush at the snap; under centre is for play action, where
# the fake needs the back behind him -- and the physical engine has no play action yet. So a
# dropback with no named set comes from the gun, and the harness draws its pass sets from these.
PASS_FROM_THE_GUN = True
DROPBACK_FORMATIONS = ('shotgun', 'pistol')


def formationNamed(f):
    """A Formation, or its name, or None for the call's default."""
    return FORMATIONS[f] if isinstance(f, str) else f
BASE_FRONT = Formation('base', dict(DEFENSE_ALIGNMENT))


# ── the defense's fronts ─────────────────────────────────────────────────────
# ⚠️ ONE FRONT FOR EVERY DOWN IN FOOTBALL (owner, 2026-09-26: *"different defensive formations.
# like goal line and short distance to 1st line stacking, or crowding the box to stop the run vs
# spreading out to defend the pass"*). Every snap was the same 4-3 with two deep safeties: seven in
# the box on 3rd and 1 and on 3rd and 15 alike. A front is WHO stands where and what each man is
# for -- the line's gaps, the second level's fits, who plays deep -- and the defense picks it from
# the situation, never from the offense's call.
@dataclass
class Front:
    name: str
    line: Dict[str, str]                       # men on the line -> the gap each owns
    spots: Dict[str, Tuple[float, float]]      # everyone else, (depth, y)
    deep: Tuple[str, ...] = ('s', 's2')
    second: Tuple[str, ...] = ('lb', 'de', 'dl5')
    fits: Dict[str, str] = _dcField(default_factory=dict)   # a second-level man's gap, when the front names it
    technique: Dict[str, str] = _dcField(default_factory=dict)
    # ⚠️ A STACKED FRONT DOES NOT SLANT. Six men on the line and every gap spoken for: moving them
    # all one over hands the edge away and leaves a named fit with nothing to fit (measured on the
    # first build -- a safety's D gap slid onto a lineman and he had no job).
    slants: bool = True

    def formation(self) -> Formation:
        spots = dict(self.spots)
        for slot, gap in self.line.items():
            spots[slot] = (frontDepthAt(frontTechniqueY(gap)), frontTechniqueY(gap))
        return Formation(self.name, spots)


_OFF_BALL = {k: v for k, v in DEFENSE_ALIGNMENT.items() if k not in BASE_FRONT_GAPS}
FRONTS = {
    # the 4-3 with two deep: seven in the box
    'base': Front('base', dict(BASE_FRONT_GAPS), dict(_OFF_BALL)),
    # ⚠️ EIGHT IN THE BOX: one safety walks down into the open B gap and the other plays the middle
    # alone. He fits a gap like a backer on a run and drops to a hook on a pass -- a robber -- which
    # is what leaves one man deep over the whole field.
    'box': Front('box', dict(BASE_FRONT_GAPS),
                 {**_OFF_BALL, 's': (13.0, 0.0), 's2': (6.0, frontGapY('B-right'))},
                 deep=('s',), second=('lb', 'de', 'dl5', 's2')),
    # ⚠️ GOAL LINE: six on the line, the four down men pinched into the A and B gaps and the two
    # outside backers walked up into the C gaps; one backer behind them and both safeties down on
    # the D gaps; the corners pressed. Nobody deep -- the end zone is the back of the defense.
    'goalLine': Front('goalLine',
                      {'dl1': 'B-left', 'dl2': 'A-left', 'dl3': 'A-right', 'dl4': 'B-right',
                       'de': 'C-left', 'lb': 'C-right'},
                      {'dl5': (3.0, 0.0), 's': (4.0, -6.5), 's2': (4.0, 6.5),
                       'cb1': DEFENSE_ALIGNMENT['cb1'], 'cb2': DEFENSE_ALIGNMENT['cb2']},
                      deep=(), second=('dl5', 's', 's2'),
                      fits={'s': 'D-left', 's2': 'D-right'},
                      technique={'cb1': 'press', 'cb2': 'press'}, slants=False),
    # ⚠️ SHORT YARDAGE: the goal-line front away from the goal line, so one safety stays deep in the
    # middle -- the ball can still go over the top of eight men here, and cannot at the one.
    'shortYardage': Front('shortYardage',
                          {'dl1': 'B-left', 'dl2': 'A-left', 'dl3': 'A-right', 'dl4': 'B-right',
                           'de': 'C-left', 'lb': 'C-right'},
                          {'dl5': (3.5, 0.0), 's': (11.0, 0.0), 's2': (5.0, 6.5),
                           'cb1': DEFENSE_ALIGNMENT['cb1'], 'cb2': DEFENSE_ALIGNMENT['cb2']},
                          deep=('s',), second=('dl5', 's2'),
                          fits={'s2': 'D-right'},
                          technique={'cb1': 'press', 'cb2': 'press'}, slants=False),
    # ⚠️ SPREAD: a passing down. The outside backers widen and deepen toward the flats, the middle
    # backer sits deeper and the safeties deeper still. Five in the box -- the run is there to take,
    # which is the price of having everyone in position to cover.
    'spread': Front('spread', dict(PASS_RUSH_FRONT_GAPS if WIDE_PASS_RUSH else BASE_FRONT_GAPS),
                    {**_OFF_BALL, 'de': (6.5, -8.0), 'lb': (6.5, 8.0), 'dl5': (6.0, 0.0),
                     's': (15.0, -10.0), 's2': (15.0, 10.0)}),
    # ⚠️ A PASS GUESS PUTS THE ENDS WIDE (2026-09-29, Big Data Bowl 2023: across all dropbacks the
    # median edge rusher lines up 2.2 yards outside his tackle, and 62% of pressure comes from those
    # men). Every front aligned its ends as run-down 5-techniques on the tackle's outside shoulder,
    # half a yard outside him and inside his reach at the snap, so the edge rush was a block from
    # the first step and pressure came from the middle. On a pass guess they align in a 9-technique,
    # outside where a tight end stands -- the D-gap technique the front already computes -- and a
    # wrong guess costs them: nobody owns the C gap on a run.
    'passRush': Front('passRush', dict(PASS_RUSH_FRONT_GAPS), dict(_OFF_BALL)),
    # ⚠️ THE 3-4 IS A TEAM'S IDENTITY, NOT A CALL (owner, 2026-10-05: *"lets work on defensive alignments"*, the 3-4 *"team
    # identity"*). A 3-4 team plays it on the downs a 4-3 team plays its base and its pass-rush front; the situational
    # fronts (box, goal line, short yardage, spread) take over where they apply, as for anybody (`defenseFront`). The odd
    # front: three down linemen -- the ends outside the tackles (5-technique, the C gaps) and the nose shaded on the
    # centre -- and two outside backers standing on the line in the D gaps, the edge; two inside backers off the ball over
    # the B gaps, two deep. Five men on the line where the 4-3 has four, the edge owned by a man on it rather than by an
    # end aligned off the ball (`de`). The `de` slot is the left outside backer: walked up onto the line as the goal-line
    # front walks him, he fills his gap on a run and keeps his coverage on a pass, so a 3-4 rushes four and drops the
    # other edge, as it does.
    'base34': Front('base34',
                    {'de': 'D-left', 'dl1': 'C-left', 'dl2': 'A-left', 'dl4': 'C-right', 'dl3': 'D-right'},
                    {'dl5': (DEFENSE_ALIGNMENT['lb'][0], frontGapY('B-left')),
                     'lb': (DEFENSE_ALIGNMENT['lb'][0], frontGapY('B-right')),
                     'cb1': DEFENSE_ALIGNMENT['cb1'], 'cb2': DEFENSE_ALIGNMENT['cb2'],
                     's': DEFENSE_ALIGNMENT['s'], 's2': DEFENSE_ALIGNMENT['s2']},
                    second=('dl5', 'lb')),
}
# which fronts a team's base scheme replaces, and with what (`defenseFront`'s scheme)
SCHEME_FRONTS = {'34': {'base': 'base34', 'passRush': 'base34'}}


def defenseCallFor(front: Optional[str], **kw) -> 'DefenseCall':
    """The defensive call with its front's alignment and roles stamped in. `None` is the old call."""
    f = FRONTS.get(front) if front else None
    if f is None:
        return DefenseCall(**kw)
    if not f.slants:
        kw['shift'] = 0
    return DefenseCall(front=f.name, formation=f.formation(), deep=f.deep, second=f.second,
                       lineGaps=dict(f.line), fits=dict(f.fits),
                       technique={**f.technique, **kw.pop('technique', {})}, **kw)


# Nameless by design — used to keep them out of anything that reports on players.
OFFENSE_LINE = ('ol1', 'ol2', 'ol3', 'ol4', 'ol5')
# ⚠️ FIVE SLOTS, FOUR OF THEM ON THE BALL. `dl5` aligns at second-level depth (see
# `DEFENSE_ALIGNMENT`) and `onTheLine` is computed from that depth, so he takes a second-level
# job on a run while staying in every downstream list -- the rush pool, the anonymity, the
# get-off. ⚠️ SHRINKING THIS TUPLE INSTEAD TOOK A MAN OUT OF THE PASS RUSH: `initiative.resolve`
# maps its own rushers onto these slots, so a four-slot line dropped a rusher and sacks fell
# **8.48% -> 3.28%** against a 7.0 target. Where he ALIGNS and whether he RUSHES are different
# questions; this tuple answers the second.
DEFENSE_LINE = ('dl1', 'dl2', 'dl3', 'dl4', 'dl5')
# ⚠️ THE ELEVENTH ON EACH SIDE IS NAMELESS TOO: a blocking back who never touches the ball, and
# a second safety. Nothing that reports on players may count either.
BLOCKING_BACKS = ('hb',)
EXTRA_DEEP = ('s2',)
ANONYMOUS = frozenset(OFFENSE_LINE + DEFENSE_LINE + BLOCKING_BACKS + EXTRA_DEEP)

# ⚠️ TECHNIQUE IS WHERE HE STANDS, and it was the missing half of the alignment. Every
# corner started six yards off, so an EVEN matchup held 4.5 yards of separation for the
# whole route and read as blown coverage on every snap — when it was simply a cushion
# nobody had chosen. `coverage.py` already distinguishes press from off and prices the jam
# accordingly; this is the same decision expressed on the field.
CORNER_DEPTH_BY_TECHNIQUE = {'press': 1.0, 'off': 6.0}

# ⚠️ THE FIRST THING THE DEFENSE CAN DO RATHER THAN HAVE DONE TO IT. A corner knew three
# things -- play a man, hold a zone, pursue the ball -- and all three are geometry: he moved,
# and events happened around him. He never ACTED. Press was alignment depth and nothing else,
# so "we are jamming" cost the receiver nothing and risked the corner nothing.
#
# ⚠️ AND THE CURRENCY WAS ALREADY NAMED AND UNUSED. `field.receiverPosition` takes `jammed`,
# documented as "rounds LOST to contact at the line -- the currency of the jam", and no caller
# has ever passed one. This spends it as stride rather than rounds, because on the field a
# release is physical.
#
# ⚠️ IT HAS TO COST HIM SOMETHING OR EVERY CORNER PRESSES EVERY SNAP. A jam that lands takes
# the receiver's release; one that misses leaves the corner flat-footed with his man past him,
# which is the trade that makes press a CALL instead of a free option.
# ⚠️ ON SINCE 2026-09-28. It was off for the fixtures below, and while it was off the ONLY thing a
# press corner did at the line was stand in the receiver's way: the old body law had the receiver run
# into him and push him downfield for two seconds, which read as tight coverage. Once bodies slipped
# past each other instead of carrying one another, press cost the receiver nothing at all and an
# equal corner trailed a straight go by four yards. The fixtures were re-scoped onto off coverage.
# ⚠️ (history) OFF BY DEFAULT, AND THE REASON IS THE FIXTURES RATHER THAN THE FOOTBALL. Measured over a
# six-tick release the jam behaves: press takes **2.02 yards** from a fast receiver against a
# slow corner, **0.50** on an even matchup, and is **0.26 WORSE** against a slow receiver -- an
# elite corner does not need to reach, and reaching costs him. That last row is the point: press
# is not strictly better, so it is a CALL. The passing model is untouched (sack 7.07%, pressure
# 31.2%, completion 70.8%, INT 1.88%, YAC 4.86).
#
# ⚠️ WHAT IT BREAKS IS THREE MAN-COVERAGE FIXTURES THAT USED PRESS AS SCENERY. `_run` and
# `_comeback` both default to `technique='press'` because it set the corner's DEPTH and nothing
# else; with a real jam the release now dominates what they are trying to measure -- the break,
# and whether speed buys separation. They need re-scoping onto off coverage, where the release
# is unimpeded and the thing under test is the thing being measured. That is a fixture pass, and
# doing it under time pressure is how a suite gets quietly weakened to fit a feature.
JAM_ENABLED = True

JAM_RANGE = 2.0                  # how close he has to be to get hands on
JAM_WINDOW_SECONDS = 1.5         # the release is over quickly
JAM_AT_EVEN = 0.50               # an even matchup at the line
JAM_SWING = 0.012                # per point of corner strength over the receiver's release
JAM_STRIDE_TAKEN = 0.45          # share of his stride a jammed receiver loses
JAM_WHIFF_COST = 0.30            # share the corner loses when he reaches and misses

# Who comes after the passer when no coverage names them. Front-seven slots only: an
# unassigned CORNER is a coverage bust, not a blitzer, and defaults to pursuit.
RUSHERS = ('de', 'lb') + DEFENSE_LINE
# Who drops into deep help when the scheme does not say otherwise.
DEEP_HELP = ('s', 's2')

# How close a blocker has to get before he has hold of a rusher. Players are still POINTS
# — two can stand on the same coordinate — so contact needs a radius to mean anything.
# ⚠️ THE MODEL SAMPLES ITSELF THREE TIMES COARSER THAN ITS OWN REACTION TIME. A tick is 0.75s
# and `REACTION_SECONDS` says a defender reads in 0.22 -- so movement resolves in chunks 3.4x
# longer than the fastest decision the engine claims to model, and a player at full stride
# covers 6.0 yards in one, against defensive levels sitting 1.5 to 6.0 yards apart. He crosses
# two of them between samples, which is why a carry was decided at one point and why the
# 10-19 yard band was empty at every setting ever tried.
#
# ⚠️ SUB-STEPPING IS A DIAL, NOT A SWITCH, and that is why it is the safe way in. Movement and
# every per-tick DECISION (where a defender is running, where the back sees daylight, whether a
# block has been reached, whether anybody has the carrier) resolve `MOVEMENT_SUBSTEPS` times a
# round, while everything expressed as a per-tick RATE still fires once. At 1 it is byte-for-byte
# the old engine.
#
# ⚠️ IT ALSO WALKS THE INTEGRATION ERROR DOWN INSTEAD OF JUMPING IT. `moveToward` runs a whole
# slice at its END speed, so distance under acceleration is `a*t^2` where physics gives
# `0.5*a*t^2`; sub-stepping makes that `a*t^2*(n+1)/2n`, i.e. 2.00x at n=1, 1.33x at n=3, 1.25x
# at n=4, converging on correct. Fixing the formula outright is a single 2x step that re-bases
# every distance constant at once -- measured, it broke the pocket clock, man coverage, zone
# discipline and the disrupt/arrival split simultaneously. This approaches the same answer
# gradually, which is tunable.
# ⚠️ 0.0625s, SET BY MEASUREMENT (stage 4, owner 2026-09-22). `tools/step_invariance.py` showed
# the run game, completion, throwaways and YAC converged by here and still moving at 0.25s, the
# old default, where a reaction was quantised up to the next quarter second. ~73ms a pass play.
MOVEMENT_SUBSTEPS = 12
STEP_SECONDS = 0.75 / MOVEMENT_SUBSTEPS   # the physics step, in seconds

ENGAGE_RADIUS = 1.2

# ⚠️ A BLOCK IS A CONTEST, NOT A WALL -- and `POCKET_GIVE_PER_TICK` / `POCKET_FLOOR` are DELETED
# because that is now literally true rather than something the engine had to be told. They wrote
# the collapse by hand (yards of give per tick, plus a floor so the pair did not squeeze THROUGH
# the passer) back when `advance` pinned an engaged pair and frozen men could not walk backwards.
# `resolveContact` gives the pair one shared acceleration, so who gives ground is the contest.
# How near the line a rusher must be before a back treats him as a threat worth stepping
# toward. ⚠️ Sized against a blitzer's actual closing speed, not by eye: at 1.0 he had to
# be PAST the line, and a linebacker covers six yards in a tick, so he went from behind
# his own front to standing on the passer between two ticks and the back never once got
# to him. 5.0 meets him on the second tick, and the back still never comes closer than
# 1.8 yards behind the line — setting, rather than going out to find him.
PENETRATION_DEPTH = 5.0
# ⚠️ CALIBRATED AGAINST TIME-TO-PRESSURE, NOT PICKED. With BLOCK_DECAY_PER_TICK an even
# matchup sheds after SHED_ADVANTAGE / decay ticks and reaches the passer one tick later,
# so this number IS the even-strength pressure clock: 40 put it at 3.75s and produced
# pressure on 0% of dropbacks inside the ~3s a quarterback has. 33 lands the even matchup
# at 3.00s, which is where real football sits.
# ⚠️ AND NO BLOCK HOLDS FOREVER. With a real line there are six blockers for six rushers,
# so at even strength every rusher is held and the passer is NEVER touched — measured, not
# one arm got home in ten ticks at any strength setting. Protection breaks down with time,
# which is the whole reason a quarterback has a clock in his head; each tick a block is
# held adds to what it gives up.
#
# ⚠️ AN ABSOLUTE GAIN, NOT A FRACTION OF THE THRESHOLD. Expressed as a share of
# SHED_ADVANTAGE the threshold CANCELS for an even matchup — time to shed comes out as
# 1/fraction whatever the threshold is — so the two could not be tuned apart, and an even
# front took 5.25s to reach the passer against a real 2.5-3.0s. Separated, the threshold
# sets how much raw talent matters and this sets how fast protection decays.
# ⚠️ RE-DERIVED AT THREE SLICES. Protection decay is a per-ROUND rate and fires once however
# finely movement is sampled, but the ground a shedding rusher covers afterwards is not -- so
# the same decay left the even-strength clock at 9.75s against a 3.0-6.0 spec. 13.0 puts it at
# 4.5s and lands the pass rates together: sack 6.88%, pressure 34.4%, pressure-to-sack 20.0%.
# ⚠️ AND THE RUN KEEPS ITS OWN, for the same reason `RUN_SHED_ADVANTAGE` already exists: a run
# block is decided in two ticks and pass protection is a hold over five, so one decay rate
# cannot serve both. Raising the pass clock to 13 and letting the run share it made the front
# come free instantly and destroyed the carry -- ypc -0.04 with 55.6% losses, and re-deriving
# `RUN_SHED_ADVANTAGE` against it SATURATED (still 2.22 ypc at 52). Two rates, one for each
# question.
# ⚠️ THE RUN'S BLOCKS BROKE 2.5x TOO FAST, AND IT SUPPRESSED EVERY OTHER RUN MEASUREMENT
# (swept 2026-09-06, 3,000 carries an arm). At 7.0 the front came off its blocks inside a
# 3-tick play, made **71% of all tackles**, and left **43% of carries dead at or behind the
# line** against a real ~18%: ypc 1.80. The sweep is monotonic and steep -- 21.0 gives ypc
# **-0.34**, 2.8 gives **4.31**, 0.0 gives 5.36 -- so this one number was holding the run
# game shut.
#
# ⚠️ AND IT IS WHY THREE OTHER INVESTIGATIONS CAME BACK NULL. Pursuit leverage, body radius
# and the second-level depth were all measured against a run that was already over: nothing
# downfield can matter when the play dies at the snap. Re-measure anything that read as
# inert before this.
#
# ⚠️ IT DOES NOT FIX THE MISSING MIDDLE, and that is the useful half. Even at decay 0.0 the
# 7-15 yard band reaches **5.2% against a real 18%** — so the low ypc and the hollow middle
# are SEPARATE problems, not one fact seen twice as this file previously claimed. Blocking
# holds the mean; something else is missing from the shape.
# ⚠️ 11 BROKE EVERY BLOCK INSIDE THREE TICKS, so somebody was always free before the ball
# came out and the passer was pressured on essentially every dropback — 98-100% at every
# protection level, which made protection look inert when it was simply always losing.
# Real protection frequently holds for the whole drop. At 7 the pressure rate finally
# responds: 99% at a poor line, 66% at an average one, 12% at a good one.
BLOCK_RATING = 75.156              # a nameless lineman, league average

# How wide a body is for the purpose of getting past it. Two bodies closer than this leave
# no lane between them.
# ⚠️ IT WAS 1.1, WHICH IS A PLAYER SIX AND A HALF FEET WIDE. The offensive line aligns on
# 2.2-yard splits, so at that radius every lineman's body exactly TOUCHED his neighbour's and
# the front drew as one fused mass -- reported from the viewer as the linemen looking too close
# together, which they were not: the men were the wrong size, not the spacing.
#
# ⚠️ `BODY_RADIUS` NOW LIVES ABOVE `DEFENSE_ALIGNMENT`, because the front's depth off the ball
# is DERIVED from it (`LINE_DEPTH`) and a module-level dict needs it defined first. It is the
# same constant and the same comment; only its position moved.
# ⚠️ TWO ENGAGED MEN ARE NOT TORSO TO TORSO, THEY ARE HANDS ON EACH OTHER, and reading contact
# at two body radii (1.0 yard, which the note above calls a three-foot-wide man) meant the
# contact was simply NOT RUNNING for half the block: measured on the run, only **53% of engaged
# ticks had the two men inside it**, so the law fired intermittently and a blocked man walked
# free the rest of the time. Bodies plus the arms between them is the honest distance.
#
# ⚠️ AND IT IS WHAT FINALLY READS `reach`. It is a core-5 attribute -- every player is generated
# with one -- and until now NOTHING in either engine consumed it. How far a man can hold another
# off is exactly what it means, and it is on §14.2's list of parameters allowed to survive
# (mass, strength, reach, turn rate) because it describes a body rather than an outcome.
# ⚠️ Neither harness passes `reach` yet, so every arm is currently the neutral 0.375; that is a
# plumbing gap to close, not a reason to write the length as a constant instead.




# ⚠️ THE DEFENCE HAD ONE DEPTH LAYER AND NEEDS TWO (2026-09-06). `PursueBall`'s
# line-of-scrimmage rule is a BOUNDARY -- right that it stops a linebacker running himself into
# the backfield, wrong that it leaves him meeting the ball AT the line, so he was a front
# defender wearing a linebacker's name and NOBODY occupied 4-8 yards. The safety was the only
# player in the model with a depth discipline, which is why moving him read as a SLIDER between
# the 7-15 and 15-25 bands rather than a fix: whichever band he stood in was the band that
# existed. Measured, of carries reaching 15 yards, **zero defenders were in front of the ball on
# 100% of them.**
# ⚠️ `dl5` READS TOO. He aligns at the same depth as the end and the linebacker, and the alignment
# comment says that depth gives him "a second-level job on a run by itself" -- but `defenseJob`
# hands the read only to this tuple, so he fell through to `PursueBall` and fired at the ball from
# the snap: a run blitz on every down from the one man built to read. Measured at eleven a side,
# with the blocking back taking the linebacker, he was the league's leading tackler (21.5%, at a
# median -0.2 yards) and runs toward him died (B-left 0.64 yards a carry, C-left 0.98). Reading,
# the I runs 2.84 -> 4.58 with stuffs 19% -> 9%.
PASS_HOOK_DEPTH = 8.0      # a hook/curl drop sits 8-10 yards deep; the near edge of that
PASS_HOOK_RADIUS = 6.0     # the pass harness's own zone radius (`initiative.ZONE_RADIUS`)
SECOND_LEVEL = ('lb', 'de', 'dl5')   # who fills at depth, reads, then closes
SECOND_LEVEL_CUSHION = 5.14       # how much ball he keeps in front before he attacks
# ⚠️ A LINEBACKER DOES NOT RETREAT, AND THIS MADE HIM (owner, 2026-09-08: *"the DE and LB
# retreat 4-5 yards and kind of hover around 7-8 yards from the LOS"*, and *"the runs feel very
# slow to develop"*). Both are in `SECOND_LEVEL`, which hands them `LastLine` -- a SAFETY
# objective, whose `holdAt` is `max(x, los + depth)`. At 7.43 it literally backed them off their
# 4.5-yard alignment to 7-8 yards and parked them there while the carrier came to them.
# Measured by tick, DE 5.1 -> 6.5 -> 7.2 and LB 5.9 -> 7.9 -> 7.9 with the ball still behind the
# line. That is not a read, it is a retreat, and it cost a third of the run distribution: the
# one-to-three band read 6.1% against a real 25.
#
# ⚠️ BELOW ~4.5 THE CONSTANT STOPS DOING ANYTHING, because `holdAt` falls back to his own x and
# he attacks from the snap -- 4.5, 3.5 and 2.0 all measure byte-identical at 68.4. The useful
# range is narrow and it is between his alignment and a step behind it.
SECOND_LEVEL_HOLD = 5.47          # ...and the depth he holds while he reads
BOX_DEPTH = (SECOND_LEVEL_HOLD + LAST_LINE_HOLD) / 2.0   # deeper than this he is the deep man, out of a climber's reach

# ⚠️ A CORNER DOES NOT KNOW IT IS A RUN (owner, 2026-09-08: *"corners are supposed to cover
# their receivers because they have to assume its a pass play every play... so what's happening
# is the corners immediately break to the runner"*). `assignRunObjectives` handed every off-ball
# defender a run job AT THE SNAP, which is perfect information about the one thing a defense
# most has to guess. He covers until he READS run, and reading takes time.
# ⚠️ ON, BECAUSE IT IS WHAT HAPPENS (owner, 2026-09-08, asked three times: *"the objective of
# the corners should always be cover the receiver until they see that theres a runner to
# persue"*, and *"in an actual game, corners wont know that the play is a run right away"*).
# It was off for two sessions on my judgement that the defense could not afford it, which is
# the wrong test: the corner reading late is CORRECT, and a model that needs him clairvoyant to
# hold its numbers is telling you where its real fault is.
#
# ⚠️ AND IT IS EXPENSIVE, SO THE NUMBERS BELOW IT ARE NOT A TARGET UNTIL THE SECOND LEVEL EXISTS.
# Measured on switching it on: inside band error 26.0 -> 71.8, ypc 8.14 -> 13.89, and sweeps
# +5.86 -> +24.91 yards. The reason is the hole this engine already knows about -- past the
# safety there is no second wave, so every defender is load-bearing and a corner arriving a beat
# late is the whole play. He is the leading sweep tackler (83 of 200) precisely BECAUSE he
# cheats; take the cheat away and 13 of 200.
RUN_READ_ENABLED = True
RUN_READ_FAST = 0.30             # seconds to diagnose, at instinct 100
RUN_READ_SLOW = 0.70             # ...and at instinct 60
RUN_READ_PER_YARD = 0.012        # farther from the ball, later you see it through the traffic


def runReadSeconds(a, ballY: float) -> float:
    """How long this defender takes to know it is a run.

    ⚠️ INSTINCT IS THE ATTRIBUTE AND WIDTH IS THE SITUATION. A corner at the numbers is reading
    the play through the whole formation, which is why he is late to a run by alignment rather
    than by ability -- and it is what makes press-wide corners a real cost rather than a free
    extra defender in the box.
    """
    t = max(0.0, min(1.0, (float(a.instinct) - 60.0) / 40.0))
    return (RUN_READ_SLOW + (RUN_READ_FAST - RUN_READ_SLOW) * t
            + abs(a.y - ballY) * RUN_READ_PER_YARD)


@dataclass
class ReadRun(Objective):
    """Play the pass until you see the run, then go.

    ⚠️ IT IS TWO OBJECTIVES, NOT A DELAY. A defender who simply stood still for a beat is not
    covering anybody -- the receiver he is responsible for would run free, which is the same
    perfect-information error pointed the other way. He does his COVERAGE job until he reads it,
    and the cost of being wrong is that he was somewhere else while the ball went the other way.
    """
    cover: Optional[Objective] = None
    run: Optional[Objective] = None
    readAt: Optional[float] = None
    ballY: float = 0.0

    def _live(self, a, field):
        if self.readAt is None and self._tell(a, field):
            # ⚠️ THE CLOCK STARTS AT THE SNAP, NOT THE HANDOFF. A corner reads run off the
            # LINE -- blockers coming forward is the tell, and it is there before the back has
            # the ball. Started at the handoff (~1.5s) his read landed near 2.8s, after most
            # carries are over: measured, ypc 22.2 and a band error of 80.9, with the corners
            # simply absent. What he is late by is a beat, not a phase of the play.
            if True:
                # ⚠️ SECONDS OFF `field.clock`, NOT TICKS. The file's own rule: a duration in
                # ticks changes meaning whenever the timestep does, and this one is sampled
                # three times a round.
                self.readAt = field.clock + runReadSeconds(a, self.ballY)
        if self.readAt is not None and field.clock >= self.readAt:
            return self.run
        return self.cover

    def _tell(self, a, field) -> bool:
        """Has he SEEN anything that says run yet.

        ⚠️ THE READ WAS A TIMER, NOT A READ. `runReadSeconds` started counting at the snap
        whatever the offence did, so a defender diagnosed the play correctly on every snap and
        the only question was how fast. His own docstring names the tell -- *"a corner reads run
        off the LINE: blockers coming forward"* -- and never looked at one.

        ⚠️ SO THIS IS WHERE A FAKE FINALLY COSTS SOMETHING. He asks his PICTURE what the men in
        front of him appear to be doing, and a lineman selling pass protection on a draw is not a
        tell. The clock he already had then measures how long he takes to process what he saw,
        which is what it was always supposed to be.

        ⚠️ IF HE CAN SEE NO BLOCKER AT ALL he has no tell and keeps covering -- that is the
        honest answer and it is the case a wide corner is in, which is exactly why he is late to
        a run by alignment rather than by ability.
        """
        # ⚠️ A PREPONDERANCE, NOT `any`. The tell is *blockers*, plural -- coming forward
        # together is what a run looks like. Written as `any` one honest-looking lineman
        # diagnosed the play, so a fake that fooled five of six changed nothing at all.
        try:
            front = [m for m in field.side(OFFENSE)
                     if isJob(m, 'RunBlock', 'LeadBlock', 'PassBlock', 'ProtectPocket')]
        except Exception:
            return True
        if not front:
            return False
        run = sum(1 for m in front if isJob(m, 'RunBlock', 'LeadBlock'))
        return run * 2 > len(front)

    def intent(self, a, field) -> str:
        # a report, not a read (see `CheckRelease.intent`)
        live = self.run if self.readAt is not None and field.clock >= self.readAt else self.cover
        return live.intent(a, field) if live is not None else 'read'

    def target(self, a, field, at):
        live = self._live(a, field)
        return live.target(a, field, at) if live is not None else None

    def facing(self, a, field, at):
        live = self._live(a, field)
        return live.facing(a, field, at) if live is not None else None

    def pace(self, a, field):
        live = self._live(a, field)
        return live.pace(a, field) if live is not None and hasattr(live, 'pace') else None

    def look(self, a, field, at):
        """Where the job he is actually doing wants his eyes (`Actor.lookWant`)."""
        live = self.current if hasattr(self, 'current') and self.current is not None else liveObjective(a)
        f = getattr(live, 'look', None) if live is not None and live is not self else None
        return f(a, field, at) if f is not None else None

    def arrive(self, a, field) -> bool:
        """⚠️ A WRAPPER PASSES `arrive` THROUGH, or the job inside it never gets asked. The step
        reads `arrive` off the OUTER objective, so a pursuer wrapped in a read braked onto his
        angle whatever `PursueBall.arrive` said -- that change measured exactly nothing until
        this was added."""
        live = self._live(a, field)
        return live.arrive(a, field) if live is not None and hasattr(live, 'arrive') else True

# ⚠️ THE HONEST BLOCKING MODEL CARRIES ITS OWN TUNING, because most of these constants are
# SHARED with the frozen model and the frozen model is what ships. Writing the fitted values in
# directly would silently retune the shipped model to numbers chosen for a different physics --
# measured, the honest set scores 31.8 under the freeze against its own 14.0. Fitted over five
# training seeds with the sweep in the score; the verdict was taken on holdout seeds the fit
# never saw. Set FLOOS_BLOCK_IMPEDIMENT=1 to run it.
#
# ⚠️ `BLOCKED_AT_EVEN` MOVES FURTHEST (0.864 -> 0.981) AND THAT IS THE FINDING. Under the freeze
# a blocked man was almost never inside tackle range, so how completely a block removes him
# barely mattered; once blocked men MOVE it decides the run game.
if BLOCK_AS_IMPEDIMENT:
    BLOCK_RELEASE_PAST_YARDS = 3.0
    # (the fitted `BLOCKED_TACKLE_RELIEF` 0.953 / `BLOCKED_AT_EVEN` 0.965 went with the dials)
    SECOND_LEVEL_CUSHION = 7.486
    SECOND_LEVEL_HOLD = 6.0
    LAST_LINE_CUSHION = 12.628          # 14 beat the fitted 9.3 on TRAIN as well as on holdout
    LAST_LINE_HOLD = 12.458
    # ⚠️ DRAG IS SHARED BY BOTH PHASES and was fitted against BOTH. Fitting it on the run alone
    # zeroed the sack rate once already in this project (6.18% -> 0.21%).
    # (the fitted `BLOCK_ENGAGED_DRAG` 7.036 / `BLOCK_ENGAGED_FLOOR` 0.072 went with the dials)
    DRAG_MAX = 0.249
    SHED_STRIDE = 0.729

# Past this far off the ball a rusher is second level, and the line does not account for
# him — the back does.
SECOND_LEVEL_DEPTH = 2.5

# How far a rusher must get past a blocker before that blocker can no longer recover him.
BEATEN_TOLERANCE = 0.6
# ⚠️ BEING BEATEN COSTS THE BLOCKER TIME, WHICH IS THE MIRROR OF `SHED_RECOVERY_SECONDS`.
# `_canStillBlock` already refuses to let a beaten man re-take his rusher -- and it decides
# that POSITIONALLY, on whether the rusher has got PAST him. A pass rusher sheds around five
# and a half yards from the passer and gets one round of movement before the top of the next
# `advance` re-pairs him, which is not enough to get past anybody, so for the pass rush that
# test is very nearly unreachable and the guard its docstring describes never fires.
#
# ⚠️ SO BEATING YOUR MAN WAS WORTH ALMOST NOTHING, AND THE WHOLE PASS RUSH WAS "WAS SOMEBODY
# UNBLOCKED". Measured on the unit fixture at three rush ratings, the four RATED linemen
# produced **7 of 371 arrivals** at 80 (22 of 640 at 66, 8 of 365 at 91) while the single
# unblocked linebacker produced every other one. A rush rating therefore could not move the
# sack rate -- which is `testPassRushQualityDiscriminates` and three of its neighbours -- and
# the residual it did move was inverted, because it was noise on twenty-odd events.
#
# ⚠️ IT IS THE INVERTED MATCHUP `_canStillBlock`'s OWN DOCSTRING RECORDS, RETURNED BY A
# DIFFERENT ROUTE. That note fixed a rusher being re-taken on the next TICK; this is the same
# man being re-taken at the top of the next ROUND, which the positional test cannot see.

# ⚠️ A BLOCK IS A CONTEST, AND CONTESTS ARE ROLLED. Resolved from ratings alone the shed
# time is a step function of the matchup, so with the passer's read on a fixed schedule
# the two never overlap: measured, an even front shed on round 3 and reached the passer on
# round 4, the throw went on round 3, and the sack rate was 0.0% at EVERY front rating
# from 68 to 88. Real protection slips, stunts and blows assignments. The roll is per
# engagement, drawn once when the block forms, so a pair does not shimmer between winning
# and losing tick to tick.

# ⚠️ THE SAFETY PLAYS DEEP HELP (owner, 2026-09-01), which is why he aligns twelve yards
# off and why he must not be handed a man. He is the last line: a zone deep enough that
# anything getting behind everyone else is still in front of him. Left unassigned he fell
# through to pursuit and chased the ball like a linebacker.
DEEP_HELP_DEPTH = 16.0
DEEP_HELP_RADIUS = 14.0


# ── the script, and reading it ───────────────────────────────────────────────
# ⚠️ A PLAY IS DATA, NOT CODE. It used to be a gap string, a concept flag and a pile of engine
# constants -- `_STALK_BY_RECEIVER`, `LEAD_BACK_DEPTH`, `LEAD_BACK_GAP_SHARE` -- so every time
# the owner said "the receiver should do X" the fix was an edit to the engine.
#
# ⚠️ THOSE THREE ARE NOW THE BASE SET'S OWN VALUES rather than the league's only answer:
# `BASE_STALK` is the default of `OffenseCall.stalk`, and the two lead-blocker numbers are
# `I_FORM`'s depth and shift. The same move on the defensive side turned `RUSHERS`,
# `DEEP_HELP`, `SECOND_LEVEL` and `CORNER_DEPTH_BY_TECHNIQUE` into defaults of `DefenseCall`.
# What is left in the module is the BASE call, which is what a constant should be.
@dataclass
class OffenseCall:
    """What the huddle said. The offense recites this; the defense never sees it."""
    kind: str = 'run'                      # 'run' | 'pass'
    concept: str = 'inside'
    gap: str = 'B-right'
    carrier: str = 'rb'
    routes: Dict[str, str] = _dcField(default_factory=dict)
    dropDepth: float = 5.0
    # ⚠️ THE FORMATION IS PART OF THE CALL, and until now it was a constant the call patched.
    # `None` means the base set, so an existing caller keeps the alignment it had.
    formation: Optional[Formation] = None
    # ⚠️ WHO A RECEIVER BLOCKS IS THE PLAY'S BUSINESS, not the engine's. This was
    # `_STALK_BY_RECEIVER`, a module constant read once inside `offenseJob` -- so "the split
    # end cracks down instead of stalking" was an edit to the engine rather than a new play.
    stalk: Dict[str, str] = _dcField(default_factory=lambda: dict(BASE_STALK))
    # ⚠️ A BACK WHO CHECK-RELEASES (`CheckRelease`) blocks first and runs `routes[slot]` only if
    # nobody comes. Empty means every back stays in, which is what every existing caller had.
    checkRelease: Tuple[str, ...] = ()
    # ⚠️ A SCREEN IS A CALL, NOT A ROUTE (2026-09-28): who catches it, who blocks for him and when
    # the blockers let their men go. The caller names the kind ('wr' | 'rb'); `align` works out the
    # rest from where the formation put everybody (`screenCall`). None is every other pass.
    screen: Optional[object] = None

    def aimY(self) -> float:
        gapY = GAPS.get(self.gap, 0.0)
        return (_m.copysign(SWEEP_AIM_WIDTH * 0.6, gapY or 1.0)
                if self.concept == 'sweep' else gapY)

    def set(self) -> Formation:
        """The formation this call is run from. A run defaults to the I, a pass to the pro set."""
        if self.formation is not None:
            return self.formation
        return I_FORM if self.kind == 'run' else PRO_SET

    def align(self, field):
        """Formation is part of the call -- where a man STARTS is the script talking."""
        self.set().place(field, OFFENSE, self.aimY())
        if isinstance(self.screen, str):
            self.screen = screenCall(field, self.screen, self.routes)


def screenCall(field, kind, routes):
    """Who catches the screen, which side it goes to, who walls it off and when they let go.

    ⚠️ TWO SCREENS, BOTH CAUGHT BEHIND THE LINE (owner, 2026-09-28: *"the wide receiver steps back and
    the QB immediately throws to them. they need another receiver on that side to block for them,
    maybe the TE"* and *"RB screens where some lineman and the TE pull off the line letting the rush
    come through and then dumping the ball off to the RB"*).

    ⚠️ THE SIDE AND THE BLOCKERS COME OFF THE ALIGNMENT, not a fixed list, because the formation is
    part of the call and moves the tight end: a wall on the wrong side of the ball is a man running
    across the formation. A receiver screen goes to whoever runs `nowScreen` and is walled by the men
    on his side who are not running a route (the tight end, if nobody is); a back screen goes toward
    the tight end, and the guard, the tackle and the end on that side release. The nearest blocker
    to the catch takes the nearest threat (`ScreenBlock.rank`).
    """
    qb = field.get('qb')
    qy = qb.y if qb is not None else 0.0
    running = {sl for sl, r in (routes or {}).items() if r}
    box = max(abs(OFFENSE_ALIGNMENT[sl][1]) for sl in OFFENSE_LINE)
    if kind == 'rb':
        te = field.get('te')
        side = -1.0 if te is None or te.y <= qy else 1.0
        line = [sl for sl in OFFENSE_LINE
                if field.get(sl) is not None and (field.get(sl).y - qy) * side > 1.0]
        blockers = list(line)
        if te is not None and 'te' not in running and (te.y - qy) * side > 0.0:
            blockers.append('te')
        spot = (SCREEN_RB_DEPTH, side * (box + BODY_RADIUS + CHECK_RELEASE_WIDTH + SCREEN_DRIFT_YARDS))
        target, releaseAt = 'rb', SCREEN_RELEASE_SECONDS
        where = (field.los + spot[0], spot[1])
    else:
        target = next((sl for sl in ('wr1', 'wr2', 'te') if (routes or {}).get(sl) == 'nowScreen'), 'wr1')
        t = field.get(target)
        side = 1.0 if t is None or t.y >= qy else -1.0
        # ⚠️ THE BLOCKER LINES UP BESIDE HIM (owner, 2026-09-28: *"have another player, maybe the TE
        # line up right next to the receiver who the screen is going to to act as a blocker"*). From
        # the formation's own spot the tight end was twelve yards inside and still crossing when the
        # ball arrived; a screen is called with its blocker already there. He sets as a wing just
        # inside the receiver and a step off the ball, which puts him in front of the corner at the snap.
        te = field.get('te')
        if SCREEN_WING and t is not None and te is not None and 'te' not in running and target != 'te':
            te.x = field.los - SCREEN_WING_DEPTH
            te.y = t.y - side * SCREEN_WING_WIDTH
        blockers = [sl for sl in ('te', 'wr1', 'wr2') if sl != target and sl not in running
                    and field.get(sl) is not None and (field.get(sl).y - qy) * side > 0.0]
        if not blockers and 'te' not in running and field.get('te') is not None:
            blockers = ['te']
        # ⚠️ THE CATCH IS A SPOT IN THE CALL, NOT A MAN THE BLOCKER HAS TO FIND. A tight end facing
        # downfield cannot see a receiver twelve yards to his side, and working the catch out from
        # his picture sent him after the end in front of him instead of the corner over the screen.
        # He knows where his receiver lined up and where the screen is caught: that is the play.
        ty = t.y if t is not None else qy + side * 18.0
        spot, releaseAt = (-1.0, ty + side * SCREEN_DRIFT_YARDS), 0.0
        where = (field.los + spot[0], spot[1])
    blockers.sort(key=lambda sl: _field.distance(field.get(sl).pos, where))
    return {'kind': kind, 'target': target, 'side': side, 'blockers': tuple(blockers),
            'releaseAt': releaseAt, 'spot': spot}



def playTell(a, field) -> Optional[str]:
    """What the play looks like from where he stands: 'run', 'pass', or nothing yet.

    ⚠️ HE READS WHAT HE CAN SEE, AND A FAKE IS WHAT HE SEES. The blockers are read through his
    picture, so a line SHOWING pass protection on a draw reads as pass (`shows`, `seesThrough`);
    the handoff itself is the one thing nobody can disguise once it has happened.
    """
    c = getattr(field, 'ballCarrier', None)
    if c and c != 'qb':
        car = field.get(c)
        if car is not None and getattr(car, 'side', OFFENSE) == OFFENSE:
            return 'run'
    try:
        front = [m for m in field.side(OFFENSE)
                 if isJob(m, 'RunBlock', 'LeadBlock', 'PassBlock', 'ProtectPocket')]
    except Exception:
        return None
    if not front:
        return None
    run = sum(1 for m in front if isJob(m, 'RunBlock', 'LeadBlock'))
    if run * 2 > len(front):
        return 'run'
    if (len(front) - run) * 2 > len(front):
        return 'pass'
    return None


@dataclass
class ReadPlay(Objective):
    """Play the call until you read the play, then play the play -- and change your mind if it lies.

    ⚠️ THE DEFENSE WAS TOLD THE PLAY (owner, 2026-09-26: *"misdirection and fooling the defense may
    help"*). `DefenseCall(expects='run')` was written by the function that builds the OFFENCE's run
    call, on every run, so no defender on a run ever had anything to read and a draw or a counter
    had nobody to fool. The defense now makes its own call (`expects`, a guess from the situation)
    and every defender carries a pass job and a run job: he starts in the POSTURE his call gives him,
    reads the play (`playTell`), and after his reaction plays the job that matches -- and if the
    play changes what it shows (a draw's handoff after a pass set) he re-reads it one reaction later.
    """
    passJob: Optional[Objective] = None
    runJob: Optional[Objective] = None
    posture: Optional[Objective] = None
    fast: bool = False                       # a down lineman keys the man in front of him
    readAs: Optional[str] = None
    pending: Optional[Tuple[str, float]] = None
    current: Optional[Objective] = None

    def __post_init__(self):
        self.current = self.posture

    def _live(self, a, field):
        tell = playTell(a, field)
        if tell is not None and tell != self.readAs:
            if self.pending is None or self.pending[0] != tell:
                c = getattr(field, 'ballCarrier', None)
                car = field.get(c) if c else None
                ballY = car.y if car is not None else 0.0
                wait = (float(getattr(a, 'reaction', REACTION_SECONDS)) if self.fast
                        else runReadSeconds(a, ballY))
                self.pending = (tell, field.clock + wait)
        elif tell == self.readAs:
            self.pending = None
        if self.pending is not None and field.clock + 1e-9 >= self.pending[1]:
            self.readAs, self.pending = self.pending[0], None
        self.current = (self.runJob if self.readAs == 'run' else
                        self.passJob if self.readAs == 'pass' else self.posture)
        return self.current

    def intent(self, a, field) -> str:
        live = self.current                   # a report, not a read (see `CheckRelease.intent`)
        return live.intent(a, field) if live is not None else 'read'

    def target(self, a, field, at):
        live = self._live(a, field)
        return live.target(a, field, at) if live is not None else None

    def facing(self, a, field, at):
        live = self._live(a, field)
        return live.facing(a, field, at) if live is not None else None

    def pace(self, a, field):
        live = self._live(a, field)
        return live.pace(a, field) if live is not None and hasattr(live, 'pace') else None

    def look(self, a, field, at):
        """Where the job he is actually doing wants his eyes (`Actor.lookWant`)."""
        live = self.current if hasattr(self, 'current') and self.current is not None else liveObjective(a)
        f = getattr(live, 'look', None) if live is not None and live is not self else None
        return f(a, field, at) if f is not None else None

    def arrive(self, a, field) -> bool:
        live = self._live(a, field)
        return live.arrive(a, field) if live is not None and hasattr(live, 'arrive') else True

    def desire(self, a, pic) -> str:
        live = self.current
        return live.desire(a, pic) if live is not None and hasattr(live, 'desire') else 'read'


@dataclass
class ReadStance(Objective):
    """What a second-level defender does while he is still working out what the play is.

    ⚠️ HE DOES NOT CHASE ANYBODY, AND WRAPPING HIM IN MAN COVERAGE MADE HIM FASTER TO THE BALL
    RATHER THAN SLOWER. The linebacker's man is the running BACK, so "cover your man" on a carry
    is "run at the ball carrier" -- measured, giving him `CoverMan` for his read window dropped
    league ypc 5.37 to 3.34 and pushed tackles for loss to 22.9%. The read is supposed to cost
    the defense a beat; it handed them a head start.

    A man who has not diagnosed the play yet holds his depth and stays square. He is not
    committing forward, because it might be a pass; he is not dropping, because it might be a
    run. That indecision is the whole product.
    """
    depth: float = 0.0

    def intent(self, a, field) -> str:
        return 'read'

    # ⚠️ ...BUT HE SHUFFLES WITH THE FLOW WHILE HE READS (2026-10-03, `bdb2019_lb_start.py`). NFL linebackers are moving
    # toward an end run's sideline 0.4 s after the snap -- before the handoff, which on an end run comes at 1.3 s --
    # and at 2 yd/s by 0.8 s: they do not wait to know whether it is a run to move with the backfield, they shuffle
    # with it at their depth while they read. Ours stood still until the read (0.6 s) and were at 0.2 yd/s at 0.7 s.
    # He mirrors the back's run across the field, never toward him -- the trap above was a man RUNNING AT the back --
    # and a back going nowhere leaves him where he is. It is also what play-action is supposed to catch.
    flows: bool = False

    def target(self, a, field, at):
        if not self.depth:
            return None
        if self.flows and READ_SHUFFLES_WITH_FLOW:
            back = field.get('rb')
            vy = getattr(back, 'vys', 0.0) if back is not None else 0.0
            if back is not None and back.x < field.los and abs(vy) >= FLOW_READ_SPEED:
                return (field.los + self.depth, a.y + vy * FLOW_LEAD)
        return (field.los + self.depth, a.y)


@dataclass
class DefenseCall:
    """What the defense called. It contains no knowledge of the offense's script."""
    coverage: Dict[str, object] = _dcField(default_factory=dict)
    # ⚠️ A LABEL, NOT A LEVER -- nothing has ever read this, and the roles it sounds like it
    # controls are the three tuples below. Naming a front here does NOT change who rushes;
    # set `rush`/`deep`/`second` for that. Kept because a call should be able to say what it
    # is, and because a `FRONTS` table keyed on it is the obvious next step once a second real
    # front exists to put in one.
    front: str = 'base'
    # ⚠️ THE CHEAT, NAMED. A defense does not know whether it is a run until it READS one,
    # and this field is that knowledge handed over. It is not new -- the old coordinator gave
    # every defender a run job straight off the play call -- but it was invisible in there, and
    # here it is one field with a comment on it. `ReadRun` already removes it for the corners;
    # removing it for everybody is the expensive step the plan schedules, and this is the line
    # to delete when that happens.
    expects: str = 'pass'
    # ⚠️ WHEN TRUE, `expects` IS THE DEFENSE'S OWN GUESS AND EVERY DEFENDER READS (`ReadPlay`). The
    # harness sets it; a fixture that leaves it off keeps the old told-the-play behaviour.
    reads: bool = False
    # ⚠️ WHICH WAY THE FRONT SLANTS, AND IT LIVES ON THE DEFENSIVE CALL SO THE OFFENCE CANNOT
    # SEE IT (owner, 2026-09-18: *"the direction that they shift can be a coach play call if
    # they think the run is going a certain direction"*). 0 is the base alignment and
    # `shiftedFront(0)` reproduces it exactly, so a call that does not slant is byte-identical
    # to one that cannot -- which is what makes the PASS provably unaffected: the pass path
    # never sets this.
    shift: int = 0
    contain: bool = False
    # ⚠️ THE FRONT IS THE DEFENSE'S FORMATION and `front` was a string nothing read. `None`
    # keeps the base alignment, so an existing caller is unmoved.
    formation: Optional[Formation] = None
    # ⚠️ PRESS OR OFF IS A CALL, AND IT ARRIVED THROUGH A SETUP KEYWORD. `FieldState.align`
    # takes `techniques=` and stamps the corner's depth from it -- which means the one genuinely
    # tactical decision the secondary makes was a property of how the test rig was built rather
    # than of what the defense called. Anything set here wins over that keyword.
    technique: Dict[str, str] = _dcField(default_factory=dict)
    # ⚠️ WHO RUSHES, WHO DROPS AND WHO READS IS THE FRONT, and all three were module tuples the
    # job reader consulted directly -- so `front` above was a string nothing has ever read while
    # the actual front was hardcoded three lines further down. `None` means the base roles.
    rush: Optional[Tuple[str, ...]] = None
    deep: Optional[Tuple[str, ...]] = None
    second: Optional[Tuple[str, ...]] = None
    # the front's gaps for the men on the line, and any second-level fits it names (`FRONTS`)
    lineGaps: Optional[Dict[str, str]] = None
    fits: Dict[str, str] = _dcField(default_factory=dict)
    # ⚠️ A NAMED COVERAGE'S DEEP LANES (2026-09-28): {slot: (laneY, laneWidth)}. On a pass a man
    # here plays `DeepHelp` over that lane -- a deep third, a quarter, the single-high middle --
    # whoever he is, a corner included. The RUN jobs never read it: a Cover 3 corner still plays
    # the run from where he stands.
    deepLanes: Dict[str, Tuple[float, float]] = _dcField(default_factory=dict)

    def rushers(self) -> Tuple[str, ...]:
        return RUSHERS if self.rush is None else self.rush

    def deepHelp(self) -> Tuple[str, ...]:
        return DEEP_HELP if self.deep is None else self.deep

    def secondLevel(self) -> Tuple[str, ...]:
        return SECOND_LEVEL if self.second is None else self.second

    def set(self) -> Formation:
        return self.formation if self.formation is not None else BASE_FRONT

    def align(self, field):
        """Stand the defense up, then walk the corners to their technique.

        ⚠️ RE-APPLY THE TECHNIQUE A MAN IS ALREADY CARRYING, or standing the front up UNDOES
        it. `FieldState.align(techniques=...)` stamps both the depth and `a.technique` at
        setup, and the base front puts every corner at off depth -- so placing the formation
        walked a press corner back to six yards while leaving him labelled 'press'. Caught
        by construction rather than by a suite: no fixture reaches press through the call yet,
        which is exactly the sort of gap a formation change slides through.
        """
        self.set().place(field, DEFENSE)
        # ⚠️ THE SLANT IS APPLIED AFTER THE FORMATION, NOT INSTEAD OF IT. Only the men on the line
        # move; the second level keeps where it was placed, because a slant is a front call and not
        # a re-alignment of the whole defence. For the base front the line's gap spots ARE its
        # formation spots, so this is byte-identical there.
        fronts = shiftedFrontGaps(int(self.shift), self.lineGaps)
        for slot, gap in fronts.items():
            a = field.get(slot)
            if a is not None:
                if self.shift:
                    a.x, a.y = field.los + frontDepthAt(frontTechniqueY(gap)), frontTechniqueY(gap)
                a.frontGap = gap
        # ⚠️ THE SECOND LEVEL OWNS WHAT THE FRONT LEAVES (2026-09-26): each off-ball backer takes the
        # nearest gap no down lineman owns, so a run has a man for every gap and a slant moves both.
        # A front that names a man's fit (`Front.fits`) gives him that gap, slanted with the line.
        open_ = [g for g in FRONT_GAP_LADDER if g not in fronts.values()]
        for slot, gap in shiftedFrontGaps(int(self.shift), self.fits).items():
            a = field.get(slot)
            if a is not None and gap in open_:
                a.frontGap = gap
                open_.remove(gap)
        for slot in sorted(self.secondLevel(), key=lambda s: abs(field.get(s).y) if field.get(s) else 99):
            a = field.get(slot)
            if a is None or not open_ or slot in self.fits:
                continue
            g = min(open_, key=lambda g: abs(frontGapY(g) - a.y))
            a.frontGap = g
            open_.remove(g)
        called = self.technique or {}
        for a in field.side(DEFENSE):
            # the call wins over the technique he lined up carrying
            how = called.get(a.slot) or getattr(a, 'technique', '')
            depth = CORNER_DEPTH_BY_TECHNIQUE.get(str(how))
            if depth is not None:
                a.x = field.los + depth
                a.technique = str(how)
                # ⚠️ AND A PRESSING CORNER IS FLAGGED "IN THE FRONT", WHICH IS AN ARTIFACT THIS
                # REFACTOR DELIBERATELY PRESERVES. `align()` derives `onTheLine` from whatever
                # depth it stood him at, and press depth (1.0) clears the 2.5-yard front test --
                # so on a run he takes `FillGap` and fills an interior gap from the numbers, and
                # `edgeSetters` stops counting him as a force player. Neither is anything a
                # corner does. Reproducing it keeps this change a data move rather than a
                # silent edit to the run defence; see the plan for the fix.
                a.onTheLine = abs(depth) <= SECOND_LEVEL_DEPTH


LINE_SLIDE_ENABLED = True       # the line identifies the linebacker and slides to him (`_slideTheLine`)

# ⚠️ AN INLINE BLOCKER'S MAN IS THE SECOND-LEVEL DEFENDER ALIGNED OVER HIM. For the tight end
# that is the end (the league's position mapping says the same: the end covers the tight end);
# for the blocking back on the other side it is the linebacker.
INLINE_MAN = {'te': 'de', 'hb': 'lb'}


def offenseJob(a, call, field):
    """What this player takes his job to be. ⚠️ HE READS THE CALL; NOBODY TELLS HIM."""
    if call.kind == 'run':
        back = field.get(call.carrier) if field is not None else None
        qb = field.get('qb') if field is not None else None
        mesh = stand = None
        draw = call.concept == 'draw'
        meshSecs = MESH_SECONDS
        counter = call.concept == 'counter'
        if back is not None and qb is not None:
            # ⚠️ A COUNTER MESHES ON THE WRONG SIDE (owner, 2026-09-26, misdirection): the back's
            # first steps and the exchange go toward the mirror of his hole, so the backfield SHOWS
            # the other way, and he cuts back to the real gap once he has it.
            # ⚠️ THE TIMING IS KNOWN WRONG AND TWO FIXES FAILED (2026-09-26, same 6000 plays). The
            # back drifts on to the fake side after the exchange (19% of counters die behind the
            # line there, 1% of power) and the pulling guard's first contact is at 2.5s against the
            # back at the line at 2.1s. (1) A 45-degree jab step then an exchange on the play side
            # 0.3s later: fake-side deaths 19% -> 0%, but the jab sells nothing (backers read the
            # back as standing still) and counters fell 3.17 -> 2.60. (2) The back riding the
            # puller's hip until he turns up: the guard reaches his man no sooner, the wait only
            # gives the defense time, 2.14 (1.77 with the jab). A ~9 yard pull at lineman speed is
            # about two seconds; the counter needs a shorter pull or a different scheme, not a
            # later back.
            mesh, stand = meshFor(field.los, qb.pos, back.pos,
                                  mirrorGap(call.gap) if counter else call.gap)
            if call.concept == 'sweep' and SWEEP_QB_OPENS:
                # the quarterback opens to the play side and gives it on the back's path to the edge (`SWEEP_QB_OPENS`)
                sgn = 1.0 if GAPS.get(call.gap, 0.0) >= 0.0 else -1.0
                mesh = (mesh[0], qb.y + sgn * (SWEEP_QB_OPENS + HANDOFF_SIDE))
                stand = (mesh[0] + 0.2, qb.y + sgn * SWEEP_QB_OPENS)
            if draw:
                # the exchange happens where a pass drop would have taken him, and as late
                depth = max(float(call.dropDepth), field.los - qb.x)
                sgn = 1.0 if GAPS.get(call.gap, 0.0) >= 0.0 else -1.0
                mesh = (field.los - depth, qb.y + sgn * HANDOFF_SIDE)
                stand = (mesh[0] + 0.2, qb.y)
                meshSecs = MESH_SECONDS * depth / MESH_DEPTH
        # ⚠️ ONLY FROM BEHIND HIM (owner, 2026-10-03, Film Room sweep 5): from the gun the back stands BESIDE the
        # quarterback, on the side away from the play (`SHOTGUN`'s `awayFromAim`), so he crosses the quarterback's face
        # on his way out and takes a handoff on the move; a pitch there, across a yard and a half, looks wrong.
        toss = (SWEEP_TOSS and call.concept == 'sweep' and qb is not None and back is not None
                and not backIsBeside(qb.pos, back.pos))
        if toss:
            # ⚠️ THE PITCH IS A MESH TOO, AND HE TIMES IT (owner, 2026-10-04: *"yes lets try it"*). Sprinting from the snap
            # to a pitch led wherever he would be, he had the ball a yard and a half wider than an NFL back at the same
            # moment, already past his pullers before the play had formed -- and the reading pace, the hip and the puller
            # rules were all compensating for that. A toss is rehearsed like a handoff: he takes it behind his play-side
            # tackle, and the quarterback pitches to that spot to land as he gets there, so he opens and gathers into
            # it (`pace`) rather than outrunning it.
            stand = (qb.x - 0.5, qb.y)
            right = GAPS.get(call.gap, 0.0) >= 0.0
            tackle = field.get('ol5' if right else 'ol1')
            mesh = (back.x, tackle.y if tackle is not None else back.y + (3.0 if right else -3.0))
            meshSecs = TOSS_AT + _field.distance(stand, mesh) / TOSS_SPEED
        if a.slot == call.carrier:
            if draw:
                a.shows = 'ProtectPocket'          # he sets like a protector until he has it
            return CarryTheBall(gap=call.gap, concept=call.concept, mesh=mesh, meshSeconds=meshSecs)
        if a.slot == 'qb':
            return HandOff(carrier=call.carrier, gap=call.gap, mesh=mesh, stand=stand,
                           meshSeconds=meshSecs, toss=toss)
        pinPull = (SWEEP_PIN_AND_PULL and call.concept == 'sweep' and field is not None
                   and not draw and not counter)
        plan = sweepPullPlan(field, call.gap) if pinPull else None
        if a.slot in OFFENSE_LINE:
            if SWEEP_OUTSIDE_ZONE and call.concept == 'sweep' and not draw and not counter and plan is None:
                return RunBlock(gapY=GAPS.get(call.gap, 0.0), laneY=a.y, scheme='outside')
            if plan is not None:
                if a.slot in plan[0]:
                    return LeadBlock(gapY=pullTurnY(field, call.gap), pull=True)
                return RunBlock(gapY=GAPS.get(call.gap, 0.0), laneY=a.y, scheme='pin')
            if counter and a.slot in counterPullers(call.gap):
                # ⚠️ THE BACKSIDE GUARD AND TACKLE PULL (counter trey): the guard kicks out, the
                # tackle wraps up through the hole to the linebacker. With only the guard, the backers
                # bit on the fake and were still free beside the back when he got to the line --
                # `de` 177, `dl5` 148, `lb` 124 of 813 counters (2026-09-26).
                return LeadBlock(gapY=GAPS.get(call.gap, 0.0), pull=True)
            run = RunBlock(gapY=GAPS.get(call.gap, 0.0), laneY=a.y,
                           scheme='gap' if counter else 'zone')
            return DrawBlock(first=PassBlock(), then=run, carrier=call.carrier) if draw else run
        # ⚠️ A BLOCKER ON THE BALL BLOCKS FROM WHERE HE STANDS (owner, 2026-09-24, from the viewer:
        # *"it looks like the TE is always assigned to lead block, even when they are lined up on
        # the line. this seems to cause them to try a pull block, but they never seem to get
        # there"*). Every non-lineman got `LeadBlock`, which runs in front of the ball to the hole
        # -- right for the I's tight end, who sets in the backfield, and a pull across the whole
        # formation for one lined up beside the tackle. On the line he is a lineman: he drives
        # the man in front of him. Receivers are on the line too, but they have their own job.
        stalk = (call.stalk or {}).get(a.slot)
        # ⚠️ ONLY THE MEN WITH AN INLINE MAN. A receiver is on the line too, and the first version
        # of this rule turned an unnamed receiver into a drive blocker; he leads the ball instead.
        if (stalk is None and a.slot in INLINE_MAN and field is not None
                and abs(a.x - field.los) < INLINE_DEPTH):
            man = INLINE_MAN.get(a.slot)
            if plan is not None and a.slot == plan[1]:
                man = plan[2]                     # he pins the end down, so the tackle inside him can pull
            if counter and field is not None and a.y * GAPS.get(call.gap, 0.0) < 0.0:
                # ⚠️ THE BACKSIDE END IS HIS ON A COUNTER (2026-09-26): he hinges on the man over him
                # instead of climbing, because the line's gap scheme leaves that end to him -- left
                # to nobody, the end read run and chased the cutback down (counter 1.99 ypc).
                ends = [d for d in field.side(DEFENSE) if d.slot in DEFENSE_LINE and d.onTheLine
                        and abs(d.y - a.y) <= HINGE_REACH]
                if ends:
                    man = min(ends, key=lambda d: abs(d.y - a.y)).slot
            run = RunBlock(gapY=GAPS.get(call.gap, 0.0), laneY=a.y, man=man)
            return DrawBlock(first=ProtectPocket(), then=run, carrier=call.carrier) if draw else run
        if counter and stalk is None and COUNTER_FULLBACK_FLOWS:
            # ⚠️ THE FULLBACK FLOWS WITH THE FAKE AND TAKES THE BACKSIDE END (2026-09-26): the
            # classic counter's backfield action, two men showing the wrong way, and the man it
            # blocks is the one the line's gap scheme leaves.
            return LeadBlock(gapY=GAPS.get(mirrorGap(call.gap), 0.0))
        return LeadBlock(gapY=call.aimY(), stalk=stalk)
    if a.slot == 'qb':
        # ⚠️ HE GETS A WANT NOW. `Dropback` survives for the RUN, where his job really is to
        # carry out a fake and get out of the way; on a pass he is `Passer`, which decides
        # between holding the pocket, leaving it and giving up on the down.
        # ⚠️ ON A BACK SCREEN HE KEEPS RETREATING after the drop (2026-09-28), which is the other
        # half of letting the rush in: it pulls the rush upfield past the back before the ball goes
        # over it. From the drop alone he stood four yards behind the catch, the rush the line let
        # go arrived at the catch as the ball did, and he threw it to the back on 30% of calls.
        drift = SCREEN_QB_DRIFT if isinstance(call.screen, dict) and call.screen.get('kind') == 'rb' else 0.0
        depth = call.dropDepth
        if GUN_TAKES_A_DROP and field is not None:
            # ⚠️ FROM THE GUN HE STILL TAKES HIS DROP (2026-09-29, BDB 2023 traditional dropbacks). The
            # called depths are where an under-centre drop lands, and the shotgun snap already puts him
            # five yards deep -- so a quick call (3) walked him FORWARD to 4.2 and a 5 left him where he
            # caught it: the pocket did not cave in on the passer, he never stepped away from it. A real
            # one lands where the call says, but never short of a step behind the catch: quick throws
            # from the gun leave from 6.2 yards (caught at 4.6). The step is the call ladder's own
            # spacing -- 3/5/7/9 yards are two steps a rung.
            caught = field.los - a.x
            depth = max(depth, caught + GUN_DROP_STEP_YARDS)
        return Passer(depth=depth + drift)
    scr = call.screen
    if isinstance(scr, dict):
        target, side = scr['target'], float(scr.get('side', 1.0))
        at = float(scr.get('releaseAt', 0.0))
        if a.slot == target:
            if scr['kind'] == 'rb':
                # he sets on the passer's hip to the screen side, and meets a blitzer like any back
                return ScreenRelease(route='rbScreen', at=at, side=side,
                                     protect=ProtectPocket(side=side))
            return RunRoute(route=call.routes.get(a.slot) or 'nowScreen', stemY=a.y,
                            breakYards=SCREEN_DRIFT_YARDS)
        blockers = tuple(scr.get('blockers', ()))
        if a.slot in blockers:
            rank = blockers.index(a.slot)
            spot = scr.get('spot')
            post = (screenPost(spot, side, rank, len(blockers))
                    if scr['kind'] == 'rb' and spot is not None else None)
            block = ScreenBlock(gapY=(spot[1] if spot else a.y), catcher=target, spot=spot,
                                post=post, rank=rank)
            if at <= 0.0:
                return block
            if a.slot in OFFENSE_LINE:
                return ScreenSetLine(releaseAt=at, block=block)
            return ScreenSetBack(releaseAt=at, block=block)
    if a.slot in call.checkRelease and a.slot not in BLOCKING_BACKS:
        return CheckRelease(route=call.routes.get(a.slot) or 'checkdown')
    if a.slot in call.routes and a.slot not in BLOCKING_BACKS:
        return RunRoute(route=call.routes[a.slot], stemY=a.y)
    return PassBlock() if a.slot in OFFENSE_LINE else ProtectPocket()


def defenseJob(a, call, field):
    """⚠️ HE CANNOT SEE THE OFFENSE'S CALL, which is the point of the split. What he does comes
    from his own call and his own alignment -- and, once `ReadRun` is wrapped around it, from
    what he works out for himself after the snap."""
    if call.expects == 'run':
        if a.slot in call.deepHelp():
            return LastLine(depth=LAST_LINE_HOLD, onRead=True)
        if a.slot in call.secondLevel():
            if LB_GAP_FITS and call.reads and a.frontGap:
                return FitGap(laneY=frontGapY(a.frontGap), home=a.frontGap)
            return LastLine(cushion=SECOND_LEVEL_CUSHION, depth=SECOND_LEVEL_HOLD)
        if a.onTheLine:
            return FillGap(laneY=frontGapY(a.frontGap) if a.frontGap else a.y)
        return PursueBall()
    job = call.coverage.get(a.slot)
    if isinstance(job, Zone):
        return CoverZone(zone=job)
    if isinstance(job, str):
        return CoverMan(mark=job)
    lane = (call.deepLanes or {}).get(a.slot)
    if lane is not None:
        return DeepHelp(depth=DEEP_HELP_DEPTH, laneY=lane[0], laneWidth=lane[1])
    if a.slot in call.deepHelp():
        deep = call.deepHelp()
        half = (_m.copysign(1.0, a.y) if a.y else 1.0) if len(deep) > 1 else None
        return DeepHelp(depth=DEEP_HELP_DEPTH, half=half)
    if a.slot in call.rushers():
        return RushPasser(laneY=frontGapY(a.frontGap) if a.frontGap else None)
    return PursueBall()



class FieldState:
    """Everyone's position, advanced a tick at a time."""

    _hits: Dict[str, Tuple[float, float]] = {}

    def __init__(self, lineOfScrimmage: float = 25.0, rng=None, hashY: float = 0.0):
        # Optional: without one the field is fully deterministic, which is what the unit
        # suites rely on. A play passes its own so protection can break early or hold.
        self.rng = rng
        # A second stream for one-off personal decisions, seeded off the play's rng WITHOUT drawing
        # from it: a decision added here must not re-deal the rest of the play. ⚠️ Measured, one
        # extra draw from `rng` mid-play moved counter ypc 3.34 -> 1.99 and sweeps 3.53 -> 4.01 over
        # the same 3000 plays with nothing else changed -- the re-deal swamps the effect.
        self._sideSeed = hash(tuple(rng.getstate()[1][:8])) if rng is not None and hasattr(rng, 'getstate') else None
        self.los = float(lineOfScrimmage)
        self.tick = 0
        self.sliceSeconds = _field.ROUND_SECONDS / MOVEMENT_SUBSTEPS
        # (blockerSlot, rusherSlot) -> seconds this blocker is still recovering from being beaten
        self._beaten: Dict[Tuple[str, str], float] = {}
        self._jams: Dict[Tuple[str, str], bool] = {}
        self._reengage: Dict[Tuple[str, str], float] = {}
        self._pictures: Dict[str, 'Picture'] = {}
        self.actors: Dict[str, Actor] = {}
        self.ballCarrier: Optional[str] = None
        # ⚠️ SECONDS, NOT TICKS. Durations are a property of the world; expressing them in
        # ticks makes every one of them change meaning when the timestep does, which is the
        # sampling-invariance trap this file has paid for four times.
        self.clock = 0.0
        self.actions: List[Action] = []
        self.ball: Optional[BallInAir] = None
        # ⚠️ WHERE THE BALL SITS ACROSS THE FIELD, as the real field's y of the snap (a hash is
        # +/-HASH_Y). The engine keeps the ball at y=0 -- formations, gaps and the mesh are all laid
        # out around it -- so a hash snap moves the SIDELINES instead (`sidelines`).
        self.hashY = float(hashY)

    # ── setup ──
    def addActor(self, slot, side, x, y, a=None, speed=80.0, blockingDefault=80.0, reactionScale=1.0):
        """Put one player on the field from his attributes, the way `align` does -- the one place an attribute dict
        becomes an Actor, so a formation built elsewhere (`punt.alignPunt`) cannot wire a player differently."""
        a = a or {}
        self.actors[slot] = Actor(slot, side, x, y,
                                  speed=speed,
                                  agility=a.get('agility', 80.0),
                                  power=a.get('power', 80.0),
                                  creativity=a.get('creativity', 80.0),
                                  xFactor=a.get('xFactor', 80.0),
                                  tackling=a.get('tackling', a.get('power', 80.0)),
                                  discipline=a.get('discipline', 80.0),
                                  instinct=a.get('instinct', 80.0),
                                  blocking=a.get('blocking', blockingDefault),
                                  vision=a.get('vision', a.get('instinct', 80.0)),
                                  hands=a.get('hands', 80.0),
                                  ballSkills=a.get('ballSkills', a.get('hands', 80.0)),
                                  reach=a.get('reach', 80.0),
                                  armStrength=a.get('armStrength', 80.0),
                                  poise=a.get('poise', a.get('focus', 80.0)),
                                  reaction=reactionOf(a.get('instinct', 80.0)) * reactionScale)
        return self.actors[slot]

    def align(self, offenseSpeeds=None, defenseSpeeds=None, techniques=None, attrs=None,
              defAttrs=None):
        """Put both sides on the field at their alignment, relative to the LOS.

        `techniques` maps a corner slot to 'press' or 'off' and decides how far off he sets
        up — see `CORNER_DEPTH_BY_TECHNIQUE`.
        """
        offenseSpeeds = offenseSpeeds or {}
        defenseSpeeds = defenseSpeeds or {}
        techniques = techniques or {}
        attrs = attrs or {}
        for slot, (dx, dy) in OFFENSE_ALIGNMENT.items():
            self.addActor(slot, OFFENSE, self.los + dx, dy, attrs.get(slot, {}), offenseSpeeds.get(slot, 80.0))
        defAttrs = defAttrs or {}
        # ⚠️ NO DEFENDER IN THE RUN GAME HAS EVER HAD A HAND-FIGHTING RATING. `blockRating` reads
        # `blocking`, and the run path never writes one -- measured over a live run, the defensive
        # line came back **80.00 with a standard deviation of 0.000** against an offensive line
        # spanning 73.7-89.0. Every defender in the league fought hands at exactly neutral.
        #
        # ⚠️ IT IS THE IDENTICAL FAULT THIS BRANCH'S HEAD COMMIT FIXED FOR PASS RUSHERS, whose
        # message says in terms: *"only the offence was ever repaired."* `initiative.py` writes
        # `blocking` onto a rusher and onto a protector; nothing wrote it for the run, so the
        # default is where it has to live or the silence simply returns with the next harness.
        #
        # ⚠️ `(power + agility) / 2` IS THIS FUNCTION'S OWN PRIOR DEFINITION -- `blockRating`'s
        # docstring records four sites carrying exactly that inline before they were unified --
        # and it is the owner's two mechanisms (2026-09-18: *"a power battle, or agility"*).
        #
        # ⚠️ IT BUYS SPREAD, NOT LEVEL. Compressed attributes centre on 80, so the average
        # contest barely moves (measured, stuffs 31.1% -> 30.0%); what it buys is a strong
        # lineman beating a weak one, which is the whole reason an attribute exists.
        _hands = lambda a: (float(a.get('power', 80.0)) + float(a.get('agility', 80.0))) / 2.0
        # ⚠️ A DOWN LINEMAN KEYS THE MAN IN FRONT OF HIM; A LINEBACKER READS THE PLAY. §30 gave
        # the offence a snap-count advantage -- correct, the offence knows the count -- by making
        # the whole defence hold its ground for `reactionOf(instinct)`, which is 0.20s at instinct
        # 100 and **0.45s at 60** against a 0.25s slice. Reported from the viewer (owner,
        # 2026-09-18): *"the defensive line looks flat footed, they seem to stay where they are
        # and let the o-line charge them. they should be attacking the LOS as well."*
        #
        # ⚠️ IT CONFLATES TWO DIFFERENT READS, and halving the number did not separate them --
        # it only made the wrong one smaller. The share went to **0.0** (owner, 2026-09-19: *"the
        # line shouldnt have a reaction delay, their goal is to penetrate the backfield on every
        # play"*), because firing off the ball requires no diagnosis at all: the snap is the cue
        # and the intent was fixed before it. What a down lineman genuinely has to work out is
        # where the BALL went, and that is a choice reaction carrying the FULL `reactionOf` --
        # see `frontHasReadTheBall`, which gates his access to the carrier rather than his legs.
        #
        # ⚠️ NOTE WHAT `reaction` ACTUALLY DOES HERE: it throttles how often a man RE-DECIDES
        # (`sinceDecision >= a.reaction`), not when he starts moving. So this was never a get-off
        # delay in the first place -- it worked by making him hold his SNAP target longer, and
        # that target happened to be deep because the carrier starts in the backfield. The
        # stability it was accidentally providing is now stated on purpose by the read gate.
        #
        # ⚠️ AT 0.5 THIS FIXED THE LOOK AND NOT THE OUTCOME (front speed at tick 1 0.63 -> 1.15,
        # stuffs 0.3% -> 1.8%). At 0.0 with the read gate the front's SHAPE moves properly:
        # p50 carry 1.7 -> 2.4 against a real 3.0 and the 4-6 yard band 4.9% -> 7.0%, with the
        # front taking **30% of all tackles**, more than any other unit.
        _getOff = lambda slot: (FRONT_GETOFF_SHARE if slot in DEFENSE_LINE else 1.0)
        for slot, (dx, dy) in DEFENSE_ALIGNMENT.items():
            if slot in techniques:
                dx = CORNER_DEPTH_BY_TECHNIQUE.get(techniques[slot], dx)
            a = defAttrs.get(slot) or attrs.get(slot, {})
            self.addActor(slot, DEFENSE, self.los + dx, dy, a, defenseSpeeds.get(slot, 80.0),
                          blockingDefault=_hands(a), reactionScale=_getOff(slot))
            # ⚠️ WHO IS IN THE FRONT IS AN ALIGNMENT FACT, decided once at the snap. Read
            # from live position instead, a blitzing linebacker becomes "on the line" the
            # moment he crosses into the band — and the line's lane pairing then absorbs
            # him and drops a down lineman off the board, which is the same fault that
            # left the edge unblocked, arriving by a different route. Measured, the back
            # then blocked a shed tackle while the blitzer ran clean past the passer.
            self.actors[slot].onTheLine = abs(dx) <= SECOND_LEVEL_DEPTH
            self.actors[slot].technique = str(techniques.get(slot, '') or '')
        # ⚠️ EVERYBODY STARTS POINTED AT SOMEBODY. The offence faces the end zone it is
        # attacking; the defence faces the ball. Without this every actor defaults to facing
        # downfield, which hands the whole defence a free 180 at the snap.
        for a in self.actors.values():
            a.fx, a.fy = (1.0, 0.0) if a.side == OFFENSE else (-1.0, 0.0)
        # ⚠️ THE OFFENCE KNOWS THE SNAP COUNT AND THE DEFENCE IS REACTING TO THE BALL MOVING.
        # Every actor started the play with `sinceDecision = 99.0` and no held target, so the
        # `heldTarget is None` branch forced a decision out of EVERYBODY on the first tick -- the
        # whole defence read the play at the exact instant the ball moved. That is the one
        # advantage football's offence actually has, and the engine was giving it away.
        #
        # ⚠️ IT COSTS THE DEFENCE A REAL `reaction`, NOT A CONSTANT. `reactionOf(instinct)` is
        # 0.20s at instinct 100 and 0.45s at 60, against a 0.25s slice -- so a sharp front loses
        # most of one slice and a slow one loses nearly two. ⚠️ **`RUN_DRIVE_BIAS = 0.172` exists
        # for exactly this** (*"the offence is the side coming off the ball on a run"*) and is
        # already unused; this is the physical version of it and DELETES it rather than
        # reinstating it. It is also the first real job `instinct` has had in the front seven.
        #
        # ⚠️ HE HOLDS HIS STANCE, HE DOES NOT GET A FREE TARGET. The held target is the ground he
        # is standing on, so he presses nothing until he has read the play -- and under the force
        # model a man who is not pressing contributes nothing to the contest, which is exactly
        # what "coming off the ball first" has to mean. Without the held target the `is None`
        # branch decides for him anyway and the delay is silently skipped.
        for a in self.actors.values():
            if a.side == DEFENSE:
                a.sinceDecision = 0.0
                a.heldTarget = a.pos
                # ⚠️ A PRESS CORNER KEYS HIS MAN, HE DOES NOT READ THE PLAY (2026-09-28). His first
                # move is to mirror the receiver at arm's length -- one cue, one response, a SIMPLE
                # reaction -- where `reaction` is the choice reaction of reading a play. A simple
                # reaction runs about half a choice one, so he gets off at half his reaction time:
                # instinct still decides it (0.10s at 100, 0.23s at 60). Without it an equal corner
                # gave a receiver who knew the snap count a two-and-a-half-yard head start.
                if PRESS_KEY_SHARE < 1.0 and a.technique == 'press':
                    a.sinceDecision = a.reaction * (1.0 - PRESS_KEY_SHARE)
        self.giveBall('qb')
        return self

    def giveBall(self, slot):
        """THE one change of possession: the carrier, both `hasBall` flags, and a fresh look.

        ⚠️ THE NEW CARRIER RE-DECIDES AT ONCE (owner, 2026-09-23, from the viewer: a tight end
        *"caught it and stopped briefly before continuing"*). Between decisions a man steers at the
        point he last chose, and a receiver's last choice was where the ball would land -- which
        he has run through by the time he catches it. So for the rest of his reaction time he
        steered BACKWARDS, and the backwards speed cap in `moveToward` took him from 6.8 to 3.5
        yd/s in one step. Reaction time is for reading what somebody ELSE did; nobody has to
        react to the ball arriving in his own hands.

        ⚠️ `hasBall` WAS SET ON THE QUARTERBACK AT THE SNAP AND NEVER CLEARED, so after any catch
        or throw the flag said the passer still had it. Every possession change goes through here
        so the two cannot disagree.
        """
        old = self.actors.get(self.ballCarrier) if self.ballCarrier else None
        if old is not None:
            old.hasBall = False
        self.ballCarrier = slot
        new = self.actors.get(slot) if slot else None
        if new is not None:
            new.hasBall = True
            new.heldTarget = None
            # nobody can disguise having the ball: whatever he was showing ends when he takes it
            new.shows = ''

    def _exchange(self):
        """The handoff, when the quarterback and his back are close enough to make it.

        ⚠️ NOT WHILE HE IS BEING TACKLED. A defender wrapping the quarterback holds the man with
        the ball, and passing it on would leave the tackler hanging on somebody who no longer has
        it. He either goes down with it -- a loss at the mesh, which is what penetration there is
        -- or the grip breaks and the exchange happens a step later.
        """
        if getattr(self, 'tossInFlight', None):
            self._tossArrives()
            return
        q = self.actors.get(self.ballCarrier) if self.ballCarrier else None
        job = liveObjective(q) if q is not None else None
        if not isinstance(job, HandOff) or q.downFor > 0.0:
            return
        if any(d.wrapping == q.slot for d in self.actors.values()):
            return
        if job.toss:
            if self.clock + 1e-9 >= TOSS_AT:
                self._toss(q, job)
            return
        b = self.actors.get(job.carrier)
        if (b is not None and b.downFor <= 0.0
                and _field.distance(q.pos, b.pos) <= HANDOFF_REACH):
            self.giveBall(job.carrier)
            return
        # ⚠️ A MESH THAT NEVER HAPPENS IS A QUARTERBACK WITH THE BALL. Holding it at the mesh
        # point until somebody arrives is not a play; he keeps it and runs.
        if self.clock >= job.meshSeconds + HANDOFF_ABORT_SECONDS:
            q.objective = CarryTheBall(gap=job.gap, meshSeconds=0.0, committed=True, tookIt=True)
            q.heldTarget = None

    def _toss(self, q, job):
        """The quarterback pitches the sweep: a soft ball to where the back will be when it gets there."""
        b = self.actors.get(job.carrier)
        if b is None or b.downFor > 0.0:
            return
        # ⚠️ LEAD HIM BY WHERE HE WILL BE, NOT BY HIS SPEED NOW (Film Room, 2026-10-03). He is still building speed
        # when the ball goes -- about 4 yd/s at the pitch, 6 by the catch -- so a lead off his present velocity
        # put the ball a yard and a half behind him (`toss_trace.py`). The quarterback knows the path; he pitches to
        # the ground the back will have covered by then, along the line he is running.
        v = _m.hypot(b.vxs, b.vys)
        ux, uy = (b.vxs / v, b.vys / v) if v > 0.1 else (0.0, 0.0)
        T = 0.4
        for _ in range(4):                                    # lead him by the flight, and the flight by the lead
            d = distanceIn(b, T)
            aim = (b.x + ux * d, b.y + uy * d)
            T = max(0.2, _field.distance(q.pos, aim) / TOSS_SPEED)
        bj = liveObjective(b)
        if isinstance(bj, CarryTheBall) and bj.mesh is not None and bj.meshSeconds > self.clock + 0.2:
            aim, T = bj.mesh, bj.meshSeconds - self.clock    # the rehearsed spot, landing as he gets there
        acc = max(0.0, min(1.0, (float(getattr(q, 'accuracy', 80.0)) - 60.0) / 40.0))
        rnd = sideRandom(self, 'toss')
        if rnd is not None:
            miss = TOSS_MISS[0] + (TOSS_MISS[1] - TOSS_MISS[0]) * acc
            ang = rnd.random() * 2.0 * _m.pi
            r = abs(rnd.gauss(0.0, miss))
            aim = (aim[0] + r * _m.cos(ang), aim[1] + r * _m.sin(ang))
        self.giveBall(None)
        self.ball = BallInAir(frm=q.slot, to=job.carrier, at=aim, seconds=T, z=TOSS_Z, origin=q.pos,
                              z0=TOSS_RELEASE_Z, total=T)
        self.tossInFlight = job.carrier
        self.moveLog = getattr(self, 'moveLog', []) + [(q.slot, job.carrier, 'toss')]

    def _tossArrives(self):
        """The pitch reaches him: in his hands if it comes within his reach and he holds on, else on the ground and live.

        ⚠️ HE CATCHES IT WHERE IT MEETS HIM, NOT WHERE IT WOULD HAVE LANDED (owner, 2026-10-03, Film Room). Tested only
        at the landing instant, a back who outran the lead was half a yard past the spot when the ball got there, so a
        pitch that went straight through his hands a tenth of a second earlier came down behind him: 4% of pitches from
        under center (`toss_trace.py`). A pitch is chest high the whole way, so any moment it is within his standing
        reach is a moment he can take it."""
        ball = self.ball
        if ball is None:
            self.tossInFlight = None
            return
        who = self.tossInFlight
        b = self.actors.get(who)
        landed = ball.seconds <= 1e-9
        bx, by, _bz = ball.pos()
        near = (b is not None and b.downFor <= 0.0
                and _field.distance(b.pos, (bx, by)) <= standingCatchReach(b) + (0.3 if landed else 0.0))
        if not near and not landed:
            return
        self.tossInFlight = None
        self.ball = None
        rnd = sideRandom(self, 'tosscatch')
        hands = max(0.0, min(1.0, (float(getattr(b, 'hands', 80.0)) - 60.0) / 40.0)) if b is not None else 0.0
        drop = TOSS_DROP[0] + (TOSS_DROP[1] - TOSS_DROP[0]) * hands
        if near and not (rnd is not None and rnd.random() < drop):
            self.giveBall(who)
            return
        # on the ground: a live ball, played as any fumble is (`initiative._afterFumble`)
        vx, vy, _vz = ball.vel()
        self.looseBall = LooseBall(bx, by, 0.3, 0.5 * vx, 0.5 * vy, vz=1.0)
        self.fumble = {'by': who, 'forcedBy': None, 'x': bx, 'y': by, 'side': OFFENSE,
                       'clock': self.clock, 'near': 0, 'nearOther': 0, 'toss': True}
        self.moveLog = getattr(self, 'moveLog', []) + [(who, None, 'toss on the ground')]

    def changePossession(self, carrier):
        """The other team has the ball: turn the field round so they attack +x, and give it to `carrier`.

        ⚠️ ROTATE THE FIELD, DO NOT TEACH THE ENGINE A SECOND DIRECTION (2026-09-30, turnover returns). Every carry,
        pursuit, leverage and pile rule is written for an offense going toward `GOAL_LINE`, and the defense is the
        side that tackles. A returner is exactly that situation with the teams swapped, so instead of threading an
        attack direction through hundreds of `+x` assumptions the field is rotated 180 degrees about midfield --
        x -> 100 - x, y -> -y, every velocity, facing and aim reversed -- and the side labels swap. A rotation, not
        a mirror, so left stays left. `flipped` records it; anything reporting a position back (the result, the
        Film Room recorder) turns it back with `realX` / `realY`.

        ⚠️ HE HAS NO LINE TO GET THROUGH. The carry's phases read yards past the line of scrimmage; a returner is
        in the open the moment he has it, so the line is put just behind him.
        """
        mid = (OWN_GOAL + GOAL_LINE) / 2.0
        self._rotateForPossession()
        c = self.actors.get(carrier)
        self.los = (c.x if c is not None else 2.0 * mid - self.los) - RUN_THROUGH_YARDS
        self.giveBall(carrier)
        self.assignCarryObjectives(carrier, returning=True)
        return self

    def _rotateForPossession(self):
        """Turn the field round 180 degrees about midfield and swap the side labels (`changePossession`). A ball in
        the air turns with it -- a punt changes possession while it is still flying (`punt.resolvePunt`)."""
        mid = (OWN_GOAL + GOAL_LINE) / 2.0
        rot = lambda p: None if p is None else (2.0 * mid - p[0], -p[1])
        neg = lambda v: None if v is None else (-v[0], -v[1])
        b = getattr(self, 'ball', None)
        if b is not None:
            b.at, b.origin = rot(b.at), rot(b.origin)
        lb = getattr(self, 'looseBall', None)
        if lb is not None:
            lb.x, lb.y, lb.vx, lb.vy = 2.0 * mid - lb.x, -lb.y, -lb.vx, -lb.vy
        for a in self.actors.values():
            a.x, a.y = 2.0 * mid - a.x, -a.y
            a.vx, a.vy, a.vxs, a.vys = -a.vx, -a.vy, -a.vxs, -a.vys
            a.fx, a.fy = -a.fx, -a.fy
            a.aimx, a.aimy = -a.aimx, -a.aimy
            a.forceX = a.forceY = 0.0
            if a.lx is not None:
                a.lx, a.ly = -a.lx, -a.ly
            a.faceWant, a.lookWant = neg(a.faceWant), neg(a.lookWant)
            a.heldTarget = rot(a.heldTarget)
            a.side = DEFENSE if a.side == OFFENSE else OFFENSE
            # whatever he was doing to or with anybody ends with the play he was doing it in
            a.engagedWith, a.engagedSeconds = None, 0.0
            a.wrapping, a.gripHold, a.gripMass, a.gripDrive, a.gripOffset = None, 0.0, 0.0, 0.0, None
            a.heldV, a.pileBest, a.pileStall = None, None, 0.0
            a.assignment, a._pending, a.picture = None, None, None
            a.armsOn, a.armsCommit, a.shows = '', 0.0, ''
            a.sinceDecision = 99.0
            if hasattr(a, 'fallLeft'):
                a.fallLeft = None
        self.hashY = -self.hashY
        self.flipped = not getattr(self, 'flipped', False)
        self._pictures = {}
        self._beaten, self._jams, self._reengage = {}, {}, {}
        for k in ('down', 'firstDownX'):
            if hasattr(self, k):
                delattr(self, k)
        self.clockOut = False

    def realX(self, x: float) -> float:
        """An x in this frame, in the original offense's frame (`changePossession`)."""
        return GOAL_LINE + OWN_GOAL - x if getattr(self, 'flipped', False) else x

    def realY(self, y: float) -> float:
        return -y if getattr(self, 'flipped', False) else y

    def assignCarryObjectives(self, carrier, gap=None, plaster=False, returning=False):
        """Whoever has the ball runs with it, and everybody else reacts to that.

        ⚠️ THERE IS NO "RUN MODEL" AND NO "PASS MODEL" (owner, 2026-09-06): *"the receiver
        should use the same 'run the ball' action that the runner does. the rule should be if
        they have the ball then run with it."* A carry and a catch produced the same situation
        -- one man holding the ball with eleven trying to bring him down -- and the engine had
        two answers for it, so yards after the catch were decided by a model the run game had
        already replaced. The seam was not a gap to close, it was a second model to delete.

        ⚠️ THE QUARTERBACK IS THE ONE EXCEPTION, and only until he throws it. His objective is
        to pass; if he still has the ball at the end of that he is a carrier like anyone else,
        which is what a scramble already is.

        ⚠️ THIS RE-AIMS, IT DOES NOT RE-ALIGN. `assignRunObjectives` moves the tight end into
        the backfield because it is called before the snap. Called at the catch, everybody is
        already where the play has carried them and moving them would teleport the field.
        """
        called = gap if gap is not None else nearestGap(self.get(carrier))
        for slot, a in self.actors.items():
            if a.side == OFFENSE:
                if slot == carrier:
                    # ⚠️ HE ENTERS PAST THE RUN-ONLY PHASES. `CarryTheBall` opens with a mesh
                    # beat and a gap read, which are what a HANDOFF is; a receiver who has just
                    # caught it has neither a mesh point nor a called hole. Same objective,
                    # entered at the daylight phase -- which is the shared behaviour and the
                    # whole reason this is one action rather than two.
                    if plaster and QB_SCRAMBLE_TO_EDGE and a.x < self.los:
                        # ⚠️ A SCRAMBLE ESCAPES TO THE OUTSIDE FIRST (owner, 2026-09-27; NFL 2024
                        # scrambles end out of bounds 35% of the time, ours 1.6%, gaining a median
                        # 2.2 yards). Handed the nearest gap, the quarterback ran from seven yards
                        # deep straight up the middle into the rush. He gets outside the tackles on
                        # the side with the most room -- the side whose nearest free defender is
                        # farthest from him -- and turns up once the edge is his or he runs out of
                        # width: the sweep's own movement, entered from the pocket.
                        a.objective = CarryTheBall(gap=self._scrambleSide(a), concept='sweep',
                                                   meshSeconds=0.0, committed=True, tookIt=True,
                                                   turnedUp=QB_TUCK_TURNS_UP)
                    else:
                        a.objective = CarryTheBall(gap=called, meshSeconds=0.0,
                                                   committed=True, tookIt=True,
                                                   laneY=(a.y if gap is None and CATCH_OWN_LANE else None))
                elif (plaster and SCRAMBLE_KEEPS_PROTECTION and a.engagedWith is not None
                      and isinstance(liveObjective(a), (PassBlock, ProtectPocket))):
                    # ⚠️ A SCRAMBLE DOES NOT DISSOLVE THE PROTECTION (owner, Film Room 1139). Re-aimed as a
                    # lead blocker with nobody to lead, a lineman walked off the man he had -- so the
                    # instant the quarterback tucked it the whole rush came free, and he ran into his own
                    # guard four yards behind the line with the end the guard had dropped arriving to
                    # make the tackle. The line keeps blocking whoever it has; staying between his man
                    # and the quarterback is still the job while the quarterback is behind him.
                    continue
                elif not isinstance(a.objective, ScreenBlock):
                    # ⚠️ A SCREEN'S WALL KEEPS ITS JOB, AND ITS MAN, THROUGH THE CATCH (2026-09-28):
                    # re-aimed here as a fresh lead blocker it forgot whom it was blocking and ran
                    # back to the ball (`ScreenBlock.target` knows what to do once it is caught)
                    a.objective = ReturnBlock(gapY=a.y) if returning else LeadBlock(gapY=a.y)
            else:
                after = LastLine(onRead=True) if slot in DEEP_HELP else PursueBall()
                job = liveObjective(a)
                if plaster and isinstance(job, (CoverMan, CoverZone, DeepHelp)):
                    # ⚠️ A QUARTERBACK BEHIND THE LINE CAN STILL THROW IT, so coverage holds.
                    a.objective = Plaster(cover=a.objective, after=after)
                    continue
                a.assignment = None
                a.objective = after
        self.giveBall(carrier)
        return self

    def _scrambleSide(self, q) -> str:
        """The edge a flushed quarterback breaks for: away from the nearest free man."""
        room = {}
        for sgn in (1.0, -1.0):
            near = min((_m.hypot(d.x - q.x, d.y - q.y) for d in self.side(DEFENSE)
                        if d.engagedWith is None and d.downFor <= 0.0 and (d.y - q.y) * sgn >= 0.0),
                       default=99.0)
            room[sgn] = near
        sgn = 1.0 if (room[1.0], q.y) >= (room[-1.0], -q.y) else -1.0
        return 'D-right' if sgn > 0 else 'D-left'

    # ── the play call, and each man reading it for himself ──────────────────
    def callPlay(self, offense=None, defense=None):
        """Give the script, then get out of the way.

        ⚠️ NOBODY IS ASSIGNED ANY MORE (owner, 2026-09-09: *"all players derive their objective
        based on the play call and their own mental attributes... after the play call is given,
        all players are decentralized, independent actors. they have the script they should
        follow and how well they follow it depends entirely on the individual"*). This used to
        be a god-function that walked the roster and set twenty objectives from one place. It
        now hands out the CALL and each man works out his own job.

        ⚠️ AND EACH SIDE SEES ONLY ITS OWN CALL, which is the enforcement rather than a
        convention. `offenseJob` is handed the offensive script and `defenseJob` the defensive
        one, so a defender CANNOT read the gap, the concept or the routes -- the clairvoyance
        that has bitten this engine twice (a receiver handed the true landing spot, a corner
        handed the run/pass answer) cannot be written here by accident.
        """
        self._protectionCall = None           # a new play gets a new protection call
        if offense is not None:
            offense.align(self)
        if defense is not None:
            defense.align(self)
        for a in self.actors.values():
            a.playCall = offense if a.side == OFFENSE else defense
            if a.side == OFFENSE and offense is not None:
                a.objective = offenseJob(a, offense, self)
            elif a.side == DEFENSE and defense is not None:
                a.assignment = defense.coverage.get(a.slot) if defense.coverage else None
                a.objective = defenseJob(a, defense, self)
        if defense is not None and defense.contain:
            for slot in self.edgeSetters():
                self.actors[slot].objective = Contain()
        if defense is not None and defense.reads:
            self._wrapReads(offense, defense)
        elif defense is not None and defense.expects == 'run' and RUN_READ_ENABLED:
            # ⚠️ THE LINE DOES NOT READ, AND THE NAMED PLAYERS DO (owner, 2026-09-09: *"the line
            # is always trying to get to the backfield regardless of the play, but the named
            # players have to make reads and react"*). A down lineman is a yard from the ball --
            # he is not guessing about anything, he is attacking a gap. Everybody behind him is
            # guessing, and until now only the two corners were: the end, the linebacker and the
            # safety were handed the answer off the play call.
            ballY = GAPS.get(offense.gap, 0.0) if offense else 0.0
            for d in self.side(DEFENSE):
                if d.onTheLine or d.slot in ANONYMOUS:
                    continue
                mark = _MARK_BY_DEFENDER.get(d.slot)
                if mark is not None:
                    d.assignment = mark
                # ⚠️ THE SECOND LEVEL HOLDS; THE SECONDARY COVERS. A corner's man is a receiver
                # running away from the ball, so covering him genuinely delays him. A
                # linebacker's man is the BACK, so covering him is chasing the carrier -- see
                # `ReadStance`, and the 5.37 -> 3.34 ypc that proved it.
                if d.slot in defense.secondLevel():
                    cover = ReadStance(depth=d.x - self.los)
                elif mark is not None and self.get(mark) is not None:
                    cover = CoverMan(mark=mark)
                else:
                    cover = ReadStance(depth=d.x - self.los)
                d.objective = ReadRun(cover=cover, run=d.objective, ballY=ballY)
        return self

    def _wrapReads(self, offense, defense):
        """Every defender gets a pass job, a run job and the posture of his call (`ReadPlay`).

        Both jobs come from `defenseJob` itself, reading the defense's call once as a pass call
        and once as a run call, so everything it already decides -- lanes, coverage, deep help,
        contain -- carries over unchanged; only WHICH of them he is doing is left to his read.
        """
        import dataclasses as _dc
        passCall = _dc.replace(defense, expects='pass')
        runCall = _dc.replace(defense, expects='run')
        edges = set(self.edgeSetters()) if (defense.contain or CORNER_RUN_FITS) else set()
        box = set(self.boxEdges(defense)) if EDGE_DEFENDERS else set()
        edgeAlley = abs(frontGapY(EDGE_ALLEY_GAP + '-right'))
        for d in self.side(DEFENSE):
            passJob = defenseJob(d, passCall, self)
            if d.slot in edges:
                runJob = Contain()
            elif d.slot in box:
                runJob = EdgeFit(inner=defenseJob(d, runCall, self), edge=Contain(alley=edgeAlley))
            else:
                runJob = defenseJob(d, runCall, self)
            if isinstance(passJob, PursueBall) and not (d.slot in DEFENSE_LINE and d.onTheLine):
                # ⚠️ A MAN WITH NO PASS ASSIGNMENT DROPS, HE DOES NOT CHASE THE BALL. `defenseJob`
                # falls back to `PursueBall`, so on a pass call the off-ball lineman had no zone and
                # ran at the ball from the snap -- on a run, an unblocked free tackler the offence
                # never saw coming, which made a pass-expecting defense stop the run BETTER than a
                # run-expecting one (measured 2.77 against 3.12 ypc). He drops to a hook.
                passJob = CoverZone(zone=Zone(x=self.los + PASS_HOOK_DEPTH, y=d.y,
                                              radius=PASS_HOOK_RADIUS, label='hook'))
            mark = _MARK_BY_DEFENDER.get(d.slot)
            if d.onTheLine and d.frontGap and (d.slot in DEFENSE_LINE or d.slot in (defense.lineGaps or {})):
                # a down lineman attacks his gap on every snap and turns it into a rush or a fit --
                # and so does a backer the front walked up onto the line (goal line)
                d.objective = ReadPlay(passJob=passJob, runJob=runJob,
                                       posture=FillGap(laneY=frontGapY(d.frontGap)), fast=True)
                continue
            if defense.expects == 'pass':
                posture = passJob
                # ⚠️ A MAN ON A BACK READS THE BACK. He cannot cover a man who has not declared, and
                # mirroring him meant a linebacker in man on the back ran straight at the carrier
                # the instant his man took the handoff -- the trap `ReadStance` was written for
                # (ypc 5.37 -> 3.34 once before). He holds and reads: out, he covers; in, he holds;
                # the ball, he fills.
                if isinstance(passJob, CoverMan) and passJob.mark in ('rb', 'hb'):
                    # (no flow shuffle here: on a pass call a back stepping across to protect would drag him with
                    # him -- measured, sacks 9.40 -> 10.38% over 18,000 dropbacks with it on)
                    posture = ReadStance(depth=d.x - self.los)
            elif d.slot in defense.secondLevel():
                posture = ReadStance(depth=d.x - self.los, flows=True)     # hold and read, with the flow
            elif d.slot in defense.deepHelp():
                posture = runJob
            elif mark is not None and self.get(mark) is not None:
                posture = CoverMan(mark=mark)
            else:
                posture = ReadStance(depth=d.x - self.los)
            if mark is not None:
                d.assignment = mark
            d.objective = ReadPlay(passJob=passJob, runJob=runJob, posture=posture)

    def assignRunObjectives(self, gap='B-right', carrier='rb', concept='inside', formation=None,
                            expects=None, coverage=None, rush=None, front=None):
        """Call a run. ⚠️ A THIN CALLER NOW -- it builds the script and `callPlay` hands it out,
        so the per-position logic lives in `offenseJob`/`defenseJob` where each player reads it
        for himself."""
        # ⚠️ THE SLANT IS A READ, AND THE READER IS THE LINEBACKER. He is the man who declares
        # the front in real football, and he is the only off-ball defender whose instinct is not
        # already spoken for. `frontShiftRead` takes the truth and gets it wrong in proportion to
        # how dull he is -- a coin flip at neutral, which is the only defensible anchor -- so
        # this is the same acknowledged level of cheating `expects` already carries, with error
        # put back on top of it.
        #
        # ⚠️ RUNS ONLY. A slant is a bet about where the ball is going on the ground; there is
        # no run to slant at on a dropback, and the pass path leaves `shift` at its default.
        reader = self.get('lb')
        # ⚠️ HE READS THE BACKFIELD'S FLOW, WHICH IS WHAT A COUNTER LIES ABOUT (2026-09-26)
        toward = GAPS.get(mirrorGap(gap) if concept == 'counter' else gap, 0.0) > 0.0
        shift = frontShiftRead(self.rng, getattr(reader, 'instinct', NEUTRAL_RATING)
                               if reader is not None else NEUTRAL_RATING, toward)
        self.callPlay(offense=OffenseCall(kind='run', concept=concept, gap=gap, carrier=carrier,
                                          formation=formationNamed(formation)),
                      defense=defenseCallFor(front, expects=expects or 'run', reads=expects is not None,
                                          shift=shift,
                                          coverage=dict(coverage or {}),
                                          rush=(tuple(rush) if rush is not None else None),
                                          contain=(CONTAIN_ENABLED or CORNER_RUN_FITS or concept == 'sweep')))
        if LINE_SLIDE_ENABLED:
            self._slideTheLine()
        return self

    def _slideTheLine(self):
        """The line identifies the linebacker and slides to him: a man for every lineman.

        ⚠️ THE CLIMB COULD NOT GET THERE (owner, 2026-09-24, the missing middle). The four down
        linemen sit in the interior gaps, so area pairing always left an END tackle uncovered, and
        the off-ball linebacker who is nobody's man lines up inside -- six and a half yards from
        that tackle. He read, filled and made the first contact UNBLOCKED on 184 of 919 runs that
        died short even after assignments were respected. A real line settles this before the snap:
        it identifies the linebacker and every man slides one over, so the guard nearest him climbs
        and each lineman takes the next man along -- nobody moves more than a position.
        ⚠️ ONLY WHEN THE COUNT FITS: five linemen against the down front plus exactly one
        linebacker who is nobody else's man (the end and the backer over the H-back belong to the
        tight end and the H-back). Any other front keeps the area pairing.
        """
        line = sorted((a for a in self.side(OFFENSE) if a.slot in OFFENSE_LINE
                       and isinstance(liveObjective(a), RunBlock)), key=lambda a: a.y)
        taken = set(INLINE_MAN.values())
        # ⚠️ BY ALIGNMENT, NOT BY JOB (2026-09-26): the line identifies the front before the snap
        # from where men STAND. Reading their jobs worked while the defense was told the play; once
        # it reads (`ReadPlay`) a linebacker's live job is his posture, and the count broke.
        front = [d for d in self.side(DEFENSE) if d.slot in DEFENSE_LINE and d.onTheLine]
        loose = [d for d in self.side(DEFENSE)
                 if d.slot in SECOND_LEVEL and d.slot not in taken]
        if len(loose) != 1 or len(front) + 1 != len(line):
            return
        targets = sorted(front + loose, key=lambda d: d.y)
        for o, d in zip(line, targets):
            job = liveObjective(o)
            if isinstance(job, RunBlock):
                job.man = d.slot

    def edgeSetters(self):
        """The widest off-ball defender to each side of the ball -- the force players.

        ⚠️ IT IS A POSITION, NOT A SLOT LIST. Naming the corners would make contain a fact
        about this roster rather than about the alignment, and the front is deliberately left
        out: a down lineman already has a gap, and taking one of them off it to set an edge is
        how a four-man front becomes a three-man front.
        """
        out = []
        for sgn in (-1.0, 1.0):
            wide = [a for a in self.side(DEFENSE)
                    if not a.onTheLine and a.y * sgn > 0.0]
            if wide:
                out.append(max(wide, key=lambda a: abs(a.y)).slot)
        return out

    def boxEdges(self, defense):
        """The edge defender to each side: the widest man in the box who is not a down lineman, a deep safety or a
        force player (`edgeSetters`). The first layer of the edge (`EDGE_DEFENDERS`)."""
        skip = set(self.edgeSetters()) | set(defense.deepHelp()) | set(DEFENSE_LINE)
        out = []
        for sgn in (-1.0, 1.0):
            men = [a for a in self.side(DEFENSE) if a.slot not in skip and a.slot not in EXTRA_DEEP
                   and a.y * sgn > 0.0]
            if men:
                out.append(max(men, key=lambda a: abs(a.y)).slot)
        return out

    def assignObjectives(self, routes=None, coverage=None, dropDepth=5.0, rush=None,
                         formation=None, checkRelease=(), expects=None, front=None, deepLanes=None,
                         screen=None):
        """Call a pass. ⚠️ A THIN CALLER NOW, like its running counterpart -- `callPlay` hands
        out the script and each man reads his own job from it.

        ⚠️ THE QUARTERBACK'S DROP IS PART OF THE CALL, not something a back observes. He knows
        the depth because it is the play; reading it off the passer's objective was one player
        reaching into another's head, which is the class of thing this rewrite exists to end.
        """
        # ⚠️ THE FRONT THE CALLER DESCRIBED HAS TO BE THE FRONT THAT PLAYS. `rush=None` falls
        # back to `RUSHERS`, which is EVERY down lineman plus the end and the linebacker --
        # so a caller asking for a four-man rush got a SIX-man one, two of whom carried no
        # rating because the caller only had four to give. Measured on the unit fixture: six
        # rushers on every snap against five blockers, one permanently unblocked, and rush
        # quality diluted by a third before any contest was run. Same fault as `passRush` and
        # `coverage`: the caller states a fact and nothing downstream reads it.
        self.callPlay(offense=OffenseCall(kind='pass', routes=dict(routes or {}),
                                          dropDepth=dropDepth, formation=formationNamed(formation or (DROPBACK_FORMATIONS[0] if PASS_FROM_THE_GUN else None)),
                                          checkRelease=tuple(checkRelease or ()), screen=screen),
                      defense=defenseCallFor(front, coverage=dict(coverage or {}),
                                             rush=(tuple(rush) if rush is not None else None),
                                             expects=expects or 'pass', reads=expects is not None,
                                             deepLanes=dict(deepLanes or {})))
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

    # ── the clock ──
    def step(self, dt: float = None, targets: Dict[str, Tuple[float, float]] = None,
             fractions: Dict[str, float] = None, onStep=None):
        """Advance the whole field by one physics step of `dt` seconds (default `STEP_SECONDS`).

        ⚠️ SIMULTANEOUS: movement is free and resolves together, so acting first never also means
        moving first. ⚠️ AN ENGAGED PLAYER DOES NOT MOVE FREELY -- the engagement holds him.

        ⚠️ EVERY CONTEST FIRES EVERY STEP, AS A RATE OVER THE STEP. Shedding, the block clock and
        the drive are charged for the time that actually passed, so the step can shrink without
        the rates changing; events -- a block forming, a jam landing -- happen once, whenever
        they happen. ⚠️ ORDER IS LOAD-BEARING: pair up, age the blocks, move -- run blocks are moved by the contact law like every other contact. Pairing
        after the drive delays every block by a step -- measured once as the run's front not
        penetrating at all while the pass rush ran to a 25% sack rate.
        """
        dt = STEP_SECONDS if dt is None else float(dt)
        self._resolveJams()
        self._reformEngagements()
        self._resolveEngagements(dt)
        self._advanceOnce(targets or {}, fractions or {}, dt / _field.ROUND_SECONDS, onStep)
        self._advanceClock(dt)
        self.tick += 1
        return self

    def advance(self, targets: Dict[str, Tuple[float, float]] = None,
                fractions: Dict[str, float] = None,
                subSteps: int = None, onStep=None):
        """Advance 0.75 seconds as a run of `step`s. ⚠️ A CONVENIENCE FOR FIXTURES, not the clock:
        the play loops step the field themselves, on seconds."""
        n = max(1, int(MOVEMENT_SUBSTEPS if subSteps is None else subSteps))
        for _ in range(n):
            self.step(_field.ROUND_SECONDS / n, targets, fractions, onStep)
        return self

    def _advanceClock(self, dt: float) -> List[Action]:
        """Spend `dt` on the clock, the ball and every action in flight.

        ⚠️ PER SLICE, NOT PER ROUND. A duration is a real quantity and a round is a bookkeeping
        unit; charging them per round makes every action's length change when the timestep does.
        Returns the actions that completed, so a caller can resolve them.
        """
        self.clock += dt
        for pair in list(getattr(self, '_beaten', ())):
            left = self._beaten[pair] - dt
            if left <= 0.0:
                del self._beaten[pair]
            else:
                self._beaten[pair] = left
        done = []
        for act in list(self.actions):
            if act.spend(dt):
                self.actions.remove(act)
                done.append(act)
        if self.ball is not None:
            self.ball.seconds -= dt
        return done

    def busy(self, slot: str) -> bool:
        """Is this man mid-action. ⚠️ This is the action economy -- not a flag reset each round,
        but a fact about whether the thing he started has finished."""
        return any(a.who == slot for a in self.actions)

    def begin(self, name: str, who: str, seconds: float, on: str = None) -> Optional[Action]:
        """Start an action, unless he is already doing something."""
        if self.busy(who):
            return None
        act = Action(name=name, who=who, seconds=seconds, on=on)
        self.actions.append(act)
        return act

    def throw(self, frm: str, to: str, at: Tuple[float, float], seconds: float,
              z: float = 1.2) -> None:
        """Put the ball in the air, where everyone can see it."""
        # ⚠️ THE RELEASE POINT IS PART OF THE BALL. Without it the path has one end, and a ball
        # with one end is the timer this class used to be. It comes off the passer if he is on
        # the field; the fallback keeps a rig that throws without one working.
        p = self.get(frm)
        origin = (p.x, p.y) if p is not None else (self.los, at[1])
        self.ball = BallInAir(frm=frm, to=to, at=at, seconds=seconds, z=z,
                              origin=origin, z0=THROW_Z_RELEASE, total=max(1e-6, float(seconds)))
        # ⚠️ AND THE BLOCKS ALREADY HOLDING LET GO. Refusing to form NEW ones is only half of
        # it -- a block struck at the snap would otherwise hold through the entire flight,
        # which is the case that was actually pinning the front.
        # ⚠️ EXCEPT A SCREEN'S WALL (2026-09-28). That block is not protecting the throw, it is what
        # the throw is for: released at the ball's release, the corner the end had walled off got the
        # whole flight to run the receiver down.
        wall = {a.slot for a in self.actors.values() if isinstance(a.objective, ScreenBlock)}
        for a in self.actors.values():
            if a.engagedWith is not None and a.slot not in wall and a.engagedWith not in wall:
                a.engagedWith = None
                a.engagedSeconds = 0.0
        self.giveBall(None)

    def pictureFor(self, a) -> 'Picture':
        """What this player believes, for this tick.

        ⚠️ ONE PER VIEWER PER TICK. Two men do not share a picture -- that is the whole point --
        and rebuilding it inside a single decision would let one actor read two different
        answers about the same opponent.
        """
        cache = self._pictures
        got = cache.get(a.slot)
        if got is None:
            got = Picture(self, a)
            cache[a.slot] = got
        return got

    def _advanceOnce(self, targets, fractions, slice_, onStep):
        """One slice: DECIDE from what each man can see, DO, then REACT to what happened."""
        self.sliceSeconds = _field.ROUND_SECONDS * max(1e-6, slice_)
        # ⚠️ EVERY TARGET IS READ OFF A FROZEN SNAPSHOT, then everyone moves. Mutating in
        # place inside the loop means an actor late in the dict chases where his man ENDED
        # UP this tick rather than where he was — he reads the future. Measured directly on
        # the first build: a corner in man coverage landed on the receiver's exact new
        # coordinates, which is not coverage, it is teleportation.
        before = {s: (a.x, a.y) for s, a in self.actors.items()}
        self._pictures = {}                 # everyone looks afresh at the top of the slice
        # ⚠️ FORCES ARE SUMMED FRESH EVERY SLICE, and that is not bookkeeping -- contact is
        # GEOMETRY, and geometry changes between slices, so a force carried over is a push from
        # a collision that has already ended. `moveToward` consumes and clears each man's own;
        # this catches anyone who does not move at all this slice.
        #
        # ⚠️ CONTACT FORCES BELONG BETWEEN THIS CLEAR AND THE MOVE LOOP BELOW, not up in
        # `advance` beside `_driveTheBlocks` -- those are RATES and fire once a round, and a
        # force computed once a round would be wiped by the next slice's clear. That is the
        # sampling-invariance split this file has already paid for four times.
        for _a in self.actors.values():
            _a.clearForces()
        # ⚠️ WHAT HIT THE BALL CARRIER THIS SLICE, recorded by the contact system and read by
        # `contestCarrier` at the end of it. One physics, one place: the grip roll no longer
        # runs its own collision, it reads the one that actually happened.
        self._hits = {}
        plan = {}
        step = _field.ROUND_SECONDS * max(1e-6, slice_)
        for slot, a in self.actors.items():
            # ⚠️ A BLOCK IS A PUSH AND AN IMPEDIMENT, NOT A PIN (owner, 2026-09-07: *"blockers
            # can't hold a defender -- literally a penalty in real football -- they can just
            # push out of the way and block their path"*). This used to `continue`, so an
            # engaged man did not move AT ALL: measured, the defensive end sat at his
            # alignment for an entire play while the ball ran past him, and a receiver who
            # "blocked" a safety downfield was pinning him in place while the carrier jogged
            # by. Both were reported from the viewer as exactly that.
            #
            # ⚠️ AND THE PHYSICS FOR IT WAS ALREADY HERE. `dragOn` charges a body in your path,
            # `_impeding` knows whose JOB that is, `DRAG_ACTIVE` makes a blocker cost more than
            # a bystander, and `DRAG_FLOOR` says nobody is ever fully stopped by traffic. The
            # freeze was an older mechanism short-circuiting all of it.
            if a.engagedWith is not None and not BLOCK_AS_IMPEDIMENT:
                continue
            # ⚠️ A MAN ON THE GROUND DOES NOT MOVE, AND A MAN HANGING ON THE CARRIER GOES WHERE THE
            # CARRIER GOES -- `holdCarrier` carries him. Neither is steering himself this step.
            if a.downFor > 0.0:
                a.downFor = max(0.0, a.downFor - step)
                a.setSpeed(0.0)
                continue
            if a.wrapping:
                continue
            a.sinceDecision += step
            # ⚠️ A MAN ALWAYS HAS A PICTURE, EVEN BEFORE HIS FIRST DECISION. It used to be built
            # only when he re-decides, which was fine until the snap-count reaction (§30) made
            # the defence hold its stance through the first slice -- from then on a defender
            # entered the play with `picture = None`, and every caller that falls back to the
            # real field on a missing picture was quietly reading the TRUTH at the one moment
            # the offence is selling him something. Measured: a draw was byte-identical.
            if a.picture is None:
                a.picture = Picture(self, a)
            if a.heldTarget is None or a.sinceDecision >= a.reaction:
                # ⚠️ A NEW LOOK, AND HE KEEPS IT UNTIL HE LOOKS AGAIN. Between decisions his
                # picture is genuinely old -- that is what a reaction time IS, and it is the
                # difference between deciding less often and deciding on stale information.
                a.picture = Picture(self, a)
                a.heldTarget = self._defaultTarget(a, before)
                a.sinceDecision = 0.0
            elif BLOCK_MIRROR_BY_FEEL and a.engagedWith and isinstance(
                    liveObjective(a), (RunBlock, LeadBlock)
                    + ((PassBlock, ProtectPocket) if PASS_MIRROR_BY_FEEL else ())):
                # ⚠️ PASS BLOCKERS MIRROR TOO, NOW THAT AN ENGAGED ONE ANCHORS (2026-09-29). They were
                # left out because re-aiming every slice made a pass blocker CHASE -- his reference was
                # the rusher's forward projection, so each re-aim pulled him deeper. Engaged, he now
                # aims where his man IS (`PASS_BLOCK_ANCHORS`), so feeling him move keeps him in front
                # instead: without it 88 of 120 pressures were rushers still engaged but BESIDE their
                # blocker, having slid round his shoulder between two of his looks.
                # (run blocks only: a pass blocker already aims at his man's PREDICTED spot, and
                # re-aiming every slice made him chase -- sacks 7.2% -> 8.7%.)
                # ⚠️ A BLOCKER WITH HIS HANDS ON A MAN FEELS HIM MOVE (owner, 2026-09-24: *"work on
                # the blocker positioning"*). Re-aiming only at his reaction time -- a decision made
                # by SEEING -- let a linebacker slide to the blocker's edge between two looks: the
                # second-level blocks broke 0.56s in whatever the shed rule said. Mirroring through
                # the contact is a reflex, like going round a body, so his aim follows his man every
                # slice; the picture he decides everything else from is still the one he last took.
                a.heldTarget = self._defaultTarget(a, before)
            t = targets.get(slot) or a.heldTarget
            if t is not None:
                plan[slot] = self._steerAround(a, t) if BODY_COLLISIONS else t
        # ⚠️ EVERY PLAYER RE-DECIDES ON HIS OWN CLOCK, AND BETWEEN DECISIONS HE RUNS AT A
        # STALE POINT. That is what reaction time IS -- not a discount on his speed, but how
        # old his picture was when he committed to it. A quick player re-reads most slices; a
        # slow one is still running at where his man WAS two slices ago, and the receiver's
        # advantage on a break is exactly that gap.
        #
        # ⚠️ THIS REPLACES A BOLT-ON THAT ONLY EVER APPLIED TO MAN COVERAGE. The old model gave
        # a man defender a partial move toward what he decided and then a second corrective
        # move toward the truth, which is two moves in one tick -- and left everybody else in
        # the league reacting instantly. Two clocks ran in one engine and neither was chosen.
        #
        # ⚠️ THE DECISION IS HELD AS A POINT, WHICH IS WHY STALENESS COSTS ANYTHING. Re-running
        # the objective on a delayed snapshot instead would double-charge the lag: `before` is
        # already captured before anyone moves, so the decide phase reads the current field and
        # all of the latency has to live in how OFTEN he reads it, not in what he reads.
        sliceSeconds = _field.ROUND_SECONDS * max(1e-6, slice_)
        atBefore = lambda sl: before.get(sl, self.actors[sl].pos)
        for slot, a in self.actors.items():
            if slot in plan or a.objective is None or a.downFor > 0.0:
                continue
            # ⚠️ NO TARGET IS NOT NO JOB: a man told to stay where he is still decides where to face
            a.faceWant = a.objective.facing(a, a.picture or self, atBefore)
            look = getattr(a.objective, 'look', None)
            a.lookWant = look(a, a.picture or self, atBefore) if look is not None else None
            a.turnInPlace(_field.ROUND_SECONDS * max(1e-6, slice_))
        for slot, t in plan.items():
            a = self.actors[slot]
            # ⚠️ `facing` WAS HANDED THE REAL FIELD WHILE `target` GOT THE PICTURE, and that is
            # a truth channel my own audit missed twice because it is not a read, it is an
            # ARGUMENT. It matters because `ReadRun` resolves its run/pass diagnosis through
            # whichever object it is given: the facing call fires for every actor every slice,
            # so the read was always made against the truth and a fake could never reach it.
            # Measured, a draw was byte-identical with the lie sitting on the field.
            a.faceWant = (a.objective.facing(a, a.picture or self, atBefore)
                          if a.objective is not None else None)
            look = getattr(a.objective, 'look', None) if a.objective is not None else None
            a.lookWant = look(a, a.picture or self, atBefore) if look is not None else None
            # ⚠️ DRAG IS A PROPERTY OF MOVING, NOT A FAVOUR GRANTED TO ONE SLOT. `fractions`
            # stays as an explicit override so a caller can still pin a single player, but
            # nobody has to opt in to being obstructed by the other twenty-one.
            share = fractions.get(slot)
            if share is None:
                share = dragOn(self, a, (t[0] - a.x, t[1] - a.y))
            if a.shedding > 0.0:
                share *= SHED_STRIDE
                a.shedding = max(0.0, a.shedding - step)
            wantArrive, wantPace = True, None
            if a.objective is not None:
                if hasattr(a.objective, 'arrive'):
                    try:
                        wantArrive = a.objective.arrive(a, self)
                    except Exception:
                        wantArrive = True
                if hasattr(a.objective, 'pace'):
                    try:
                        wantPace = a.objective.pace(a, self)
                    except Exception:
                        wantPace = None
            a.moveToward(t, share * slice_ * a.jamShare, arrive=wantArrive, pace=wantPace,
                         defer=True)
        # ⚠️ ACCUMULATE -> RESOLVE -> INTEGRATE, and the middle step is the whole of stage 4.
        # What a contact does to two men depends on what BOTH are pushing with, so the drive
        # loop above only BANKS each man's legs; nobody's velocity has moved yet. Contacts are
        # settled against that complete picture, and only then does anyone take his step.
        self._resolveContacts()
        for _slot, a in self.actors.items():
            if a._pending is not None:
                a.stride()
            elif a.forceX or a.forceY:
                # standing on his target, but somebody is pushing him off it
                a._driftOnForce(sliceSeconds)
            else:
                continue
            a.x, a.y = clampToField(a.pos, SIDELINE_APRON, field=self, endzones=True)
        self._holdBlocks()
        self._engageLeadBlocks()
        self._exchange()
        if onStep is not None:
            onStep(before, slice_)


    def _resolveContacts(self):
        """Settle every pair of bodies in sustained contact, with the one contact law.

        ⚠️ THE LAW IS ROLE-FREE; WHAT IS STAGED IS THE PAIR SET. `resolveContact` reads two
        bodies and nothing else -- no side, no objective class, no slot -- which is §14.1c's
        test. This selects only pairs that are already ENGAGED, because stage 4 is the block;
        stage 5 widens the same law onto traffic, the jam and the tackle by widening THIS, and
        stage 5b can then let contact be what DEFINES an engagement rather than the reverse.

        ⚠️ AN ENGAGEMENT REALLY IS CONTACT, MEASURED: over 2,192 engaged pairs on the real pass
        path the two men were **0.77 yards apart at the median and inside two body radii 94% of
        the time**, with the blocker on the rusher's line to the passer on **99.2%**. The 4.8
        yard pairing radius is an ACQUISITION reach, not how far apart they then stand.
        """
        carrier = self.ballCarrier
        bodies = list(self.actors.values())
        # ⚠️ WHOSE ARMS ARE ON WHOM, DERIVED AND NOT ASSIGNED. Each man commits his hands to the
        # one body he is driving into hardest and within reach of; everyone else gets his torso.
        # It is recomputed from scratch every slice, so a man who comes off a block has his
        # hands back the moment the geometry says so -- which is what makes this an observation
        # about contact rather than a second `engagedWith`.
        for m in bodies:
            m.armsOn = ''
        # ⚠️ ONE DEFINITION OF REACH. This used `2 * BODY_RADIUS + HIS OWN arms` (1.38 at neutral)
        # while `reachBetween` counts BOTH men's (up to 1.76), so an engaged pair sitting at ~1.5
        # was inside contact range and outside HANDS range at the same time -- living permanently
        # in the band between two definitions of the same distance.
        #
        # ⚠️ MEASURED, THAT IS WHY NOBODY EVER HAD HOLD OF ANYBODY: hands were on a defensive
        # lineman for **14% of his play**, in unbroken stretches of **one slice** at the median,
        # and not at all for the first half second. Reported from the viewer (owner, 2026-09-19):
        # *"the visualization is still not showing defenders actually getting 'hands on them' for
        # multiple ticks."* ⚠️ It is also the mechanism behind §44's assignment-versus-contact
        # gap, which measured 64.6% of tackles for loss being made by an "engaged" man with
        # nobody's hands on him -- the two radii are where that gap came from.
        for m in bodies:
            best, bestInto = '', 0.0
            for other in bodies:
                if other is m:
                    continue
                dx, dy = other.x - m.x, other.y - m.y
                d2 = dx * dx + dy * dy
                # ⚠️ NOBODY REACHES FURTHER THAN TWO BODIES AND TWO FULL ARMS, so a pair beyond it
                # is skipped before `reachBetween` is asked. Exact, not an approximation -- it was
                # a third of the whole engine's time, checking every pair on the field every step.
                if d2 > MAX_REACH_SQ or d2 < 1e-18:
                    continue
                far = d2 ** 0.5
                if far > reachBetween(m, other):
                    continue
                into = pressingInto(m, dx / far, dy / far)
                if into > bestInto:
                    best, bestInto = other.slot, into
            m.armsOn, m.armsCommit = best, bestInto
        # ⚠️ ENGAGED PAIRS ONLY, AND THE WIDER LOOP THAT WAS HERE IS A REVERTED EXPERIMENT THAT
        # LEAKED IN. §23 measured handing the one contact law EVERY pair of bodies and reverted
        # it on `feature/honest-kinematics`; the first commit on this branch carried the widened
        # loop anyway, and it was never noticed because every measurement afterwards was run-only
        # (§33). On the pass it is catastrophic: receivers and corners, blockers and rushers all
        # press each other, so **pressure fell 15.01% -> 7.40% and sacks went to zero**.
        #
        # ⚠️ THE PAIR SET IS THE STAGED PART; THE LAW IS NOT (§14.1c). `resolveContact` reads two
        # bodies and nothing else. Widening this is stage 5, it needs the carrier's contact
        # semantics settled first, and it must be measured on BOTH phases when it happens.
        seen = set()
        grouped = set()
        seamed = self._resolveSeams(bodies) if SEAM_CONTACT else set()
        self._seamPairs = seamed
        if DOUBLE_TEAM_ONE_BODY:
            on = {}
            for a in bodies:
                if a.side == OFFENSE and a.engagedWith is not None:
                    on.setdefault(a.engagedWith, []).append(a)
            for manSlot, blockers in on.items():
                man = self.actors.get(manSlot)
                if man is None or man.side != DEFENSE or len(blockers) < 2:
                    continue
                first = self.actors.get(man.engagedWith) if not _isRunPlay(self) else None
                resolveGroupContact(man, blockers, first)
                grouped.add(manSlot)
                grouped.update(b.slot for b in blockers)
        for slot, a in self.actors.items():
            other = a.engagedWith
            if other is None or other in seen or slot in grouped:
                continue
            b = self.actors.get(other)
            if b is None:
                continue
            if (slot, other) in seamed:
                continue                              # pressed as a seam (`_resolveSeams`)
            # ⚠️ A ONE-SIDED PAIR IS A DOUBLE TEAM, NOT AN ERROR. This used to require the pointing
            # to be MUTUAL, which is right for a block and wrong for a second man helping on it --
            # the helper points at a defender who is still pointed at his first blocker, so the
            # contact between them was never resolved and the help was invisible.
            if b.engagedWith != slot and not (a.side == OFFENSE and b.side == DEFENSE):
                continue
            seen.add(slot)
            resolveContact(a, b)
        # ⚠️ STAGE 5: THE PAIR SET WIDENS, AND ONLY THE PAIR SET. `resolveContact` still reads
        # two bodies and nothing else (§14.1c), which is what makes this a staging flag rather
        # than a second contact model. `'engaged'` is the stage-4 behaviour exactly.
        #
        # ⚠️ THE BALL CARRIER IS HANDLED SEPARATELY AND THAT IS THE WHOLE LESSON OF §23. A body
        # in his path is a TACKLE, and the rigid constraint cannot express one: include him and
        # every defender who touches him stops him dead before `contestCarrier` rolls at all
        # (measured then: ypc 1.67, stuffs 31.6%). His contact is an IMPULSE plus a grip roll,
        # which is what `collide` + `tackleOdds` already are.
        if CONTACT_PAIRS != 'engaged':
            carrier = self.ballCarrier
            bods = [m for m in bodies
                    if not (CONTACT_PAIRS.endswith('-nocarrier') and m.slot == carrier)]
            opposing = CONTACT_PAIRS.startswith('opposing')
            for i, m in enumerate(bods):
                for other in bods[i + 1:]:
                    if m.engagedWith == other.slot and other.engagedWith == m.slot:
                        continue                      # already settled above, once
                    if opposing and m.side == other.side:
                        continue
                    resolveContact(m, other)
        if BODY_COLLISIONS and CONTACT_PAIRS == 'engaged':
            self._resolveBodies(bodies, carrier)
            if BLOCKS_ARE_WALLS:
                self._resolveBlockWalls(bodies)

    def _steerAround(self, a, goal):
        """Aim him round the body in front of him instead of into it.

        ⚠️ A BODY WITHOUT AVOIDANCE IS A WALL NOBODY SEES. Given bodies alone, every route, drop
        and pursuit angle still aimed straight through whoever stood on it, so men ran into each
        other and stopped: sacks 4.4% -> 16.1% (a quarterback backing into his own pocket),
        completions 49% -> 26%, throwaways tripled (receivers pinned on defenders' bodies). Real
        players go round people; the body is what catches the ones who do not.

        ⚠️ A REFLEX, NOT A READ, so it runs every slice against where bodies ARE rather than at
        his reaction clock -- but only against bodies AHEAD of him, which is what he can see.
        ⚠️ NOT THE MAN HE IS GOING FOR. A body within a couple of yards of his goal is his goal:
        the tackler's carrier, the blocker's man, the corner's receiver. Going round those is the
        opposite of the job. Nor the man he is locked up with, nor a man on the ground.
        ⚠️ ONLY AN OPPONENT CAN BE HIS GOAL. The protecting back sets a step in front of his
        quarterback, so reading "near my goal" for teammates too sent him straight through the
        passer on every drop -- 0.8 collisions a play, 0.5 yards off the drop at 1.5s.
        ⚠️ NOR A DEFENDER ROUND A BLOCKER. Getting past a block is the block contest (the shed,
        `routeAround` for the men whose jobs already bend round the line), and it is attribute-
        gated; a free reflex dodge let the front slip every block before it formed (run game
        4.61 -> 3.74 yards, stuffs 26% -> 32%).
        ⚠️ THE RUNNER DOES NOT STEER HERE AT ALL (a passer in his pocket still does; he is
        not reading lanes, and without it he backed into his own line: sacks 5% -> 10%). Round defenders is his running (`CarryTheBall`,
        the moves, the tackle contest); round his own blockers is reading them, and a reflex that
        takes the short way round his guard takes him into the man his guard is holding. Measured,
        it alone cost the run 4.87 -> 3.46 yards a carry. The body still stops him going THROUGH a
        blocker; which side he takes is his lane read.
        ⚠️ HEADING, NOT A WAYPOINT. He aims past the body's shoulder at the same distance as his
        goal, so every step still closes on it and `arrive` still slows him where it did.
        """
        if a.engagedWith or a.wrapping:
            return goal
        # ⚠️ THE RUNNER GOES ROUND HIS OWN MEN, AND READS WHICH SIDE (owner, 2026-09-24, while
        # matching the back's speed profile). Left out of this reflex he ran up his fullback's back
        # and his linemen's -- the largest speed loss between the handoff and the line, 160 contacts
        # with the fullback in 300 carries. Defenders stay his lane read and the tackle contest.
        runner = isinstance(liveObjective(a), CarryTheBall)
        gx, gy = goal
        dx, dy = gx - a.x, gy - a.y
        dist = (dx * dx + dy * dy) ** 0.5
        if dist < 0.5:
            return goal
        ux, uy = dx / dist, dy / dist
        # ⚠️ HE LOOKS A TIME AHEAD, NOT A DISTANCE. At a sprint four yards is under a second,
        # which is not long enough to get a body's width across -- measured, a receiver steering
        # round a standing corner still ran into him at 5.7 yards a second.
        look = min(dist, max(AVOID_LOOKAHEAD, a.currentSpeed * AVOID_LOOKAHEAD_SECONDS))
        best = None
        for b in self.actors.values():
            if b is a or b.downFor > 0.0:
                continue
            if runner and b.side != a.side:
                continue
            if (a.side == DEFENSE and b.side == OFFENSE
                    and isJob(b, 'RunBlock', 'LeadBlock', 'PassBlock', 'ProtectPocket')):
                continue
            if b.slot == a.engagedWith or self._meshPair(a, b):
                continue
            bx, by = b.x - a.x, b.y - a.y
            along = bx * ux + by * uy
            if along <= 0.0 or along > look:
                continue
            if b.side != a.side and (b.x - gx) ** 2 + (b.y - gy) ** 2 < AVOID_GOAL_YARDS ** 2:
                continue
            lateral = -bx * uy + by * ux
            if abs(lateral) >= 2.0 * BODY_RADIUS:
                continue
            if best is None or along < best[0]:
                best = (along, lateral, b)
        if best is None:
            return goal
        along, lateral, body = best
        # the short way round: the side of the path he is already off to
        side = -1.0 if lateral > 0.0 else 1.0
        # ⚠️ A RUNNER CUTS OFF THE BLOCK: round his blocker on the side AWAY from the man he is
        # blocking. The short way round took the back straight into that defender, which is why
        # an earlier version of this reflex cost the run game 1.4 yards a carry.
        held = self.actors.get(body.engagedWith) if (runner and body.engagedWith) else None
        if held is not None:
            heldLat = -(held.x - a.x) * uy + (held.y - a.y) * ux
            side = -1.0 if heldLat > lateral else 1.0
        off = lateral + side * 2.0 * BODY_RADIUS * AVOID_CLEARANCE
        # ⚠️ HE EASES ROUND, HE DOES NOT CUT ROUND. Aiming at the body's shoulder makes the turn
        # sharper the closer he gets (48 degrees at a yard), and a man turning that hard at speed
        # swings two or three yards wide and bleeds his stride: measured, a receiver sprinting
        # past a standing corner lost 4 yards in five ticks. He aims beside it no closer than
        # `AVOID_EASE_YARDS` ahead; if that does not quite clear it, the body takes the graze.
        reachAt = max(along, AVOID_EASE_YARDS)
        # ⚠️ AND HE ASKS FOR THE MOVE EARLY. A man at speed cannot shift sideways quickly, so a
        # heading aimed exactly at the shoulder always arrives late: measured, he was turned only
        # ten degrees by the time he reached the corner and ran into him anyway. Asking for the
        # lateral move `AVOID_LEAD` times over gets it done in the time he has; as he clears the
        # body it leaves the lane and the ask goes with it.
        lead = off * AVOID_LEAD
        wx, wy = reachAt * ux - lead * uy, reachAt * uy + lead * ux
        n = (wx * wx + wy * wy) ** 0.5
        return (a.x + wx / n * dist, a.y + wy / n * dist)

    @staticmethod
    def _meshPair(m, other) -> bool:
        """Is this the quarterback and the back he is handing to.

        ⚠️ THE MESH IS A BRUSH BY DESIGN. He stands `HANDOFF_SIDE` (0.7) off the back's path
        against a one-yard body, because a handoff is made hip to hip. Given bodies, the back
        ran into him at the exchange and the run game fell to 0.85 yards a carry with 63% behind
        the line; with this pair alone exempted it measured exactly the no-bodies league.
        """
        for q, b in ((m, other), (other, m)):
            job = liveObjective(q)
            if isinstance(job, HandOff) and job.carrier == b.slot:
                return True
        return False

    def _givesWay(self, m, other):
        """Which of these two must not impede the other, if either.

        ⚠️ PAST FIVE YARDS A DEFENDER MAY NOT IMPEDE A RECEIVER, and that is a rule of the game,
        not a tuning choice. Given bodies, a man-coverage corner steering at his receiver ran into
        him every step and the collision dragged the receiver: wideouts were **9.6 -> 6.3 yards**
        downfield at 2.5s and throwaways tripled. A real corner who did that would draw a flag on
        every snap. ⚠️ INSIDE FIVE YARDS TOO, because the legal contact there already has an owner:
        the jam (`_resolveJams`), which is a contest the receiver can win on his release. An even
        body at the line was a second jam with no attributes in it -- measured, it held wideouts
        0.3 yards shallower at 1.0s with the rule applied only past five. Once the ball is in the
        air both men may play it, and the bodies are even again.
        """
        beaten = getattr(self, '_beaten', None)
        if beaten:
            # a blocker beaten by a man's move gives way to him while he recovers (a field goal seam, `_resolveEngagements`)
            if beaten.get((m.slot, other.slot), 0.0) > 0.0:
                return m
            if beaten.get((other.slot, m.slot), 0.0) > 0.0:
                return other
        if self.ball is not None:
            return None
        for r, d in ((m, other), (other, m)):
            # ⚠️ A RULE ABOUT COVERAGE, SO NOT IN THE BACKFIELD (2026-09-28). A back leaking out on
            # a screen was running a route too, so every rusher crossing his path gave way to him
            # and he carried them with him -- reported from the Film Room as the back pushing
            # defenders by running into them. Behind the line nobody gives way.
            if (r.side == OFFENSE and d.side == DEFENSE and isJob(r, 'RunRoute')
                    and r.x >= self.los - BACKFIELD_DEPTH):
                return d
        return None

    @staticmethod
    def _screenLetGo(m, other, clock) -> bool:
        """A screen blocker who has released, and a rusher: a brush by design, like the mesh.

        ⚠️ LETTING A MAN GO IS STEPPING OUT OF HIS WAY (owner, 2026-09-28: *"it seems like the
        offensive line pushes the dline laterally"*). At the release the lineman and the rusher he
        was holding are still body to body; the rusher does not steer round blockers (that is the
        block contest's job) and the lineman is running sideways behind the line, so the contact law
        had them shove each other along it -- the rush the play invites crawled at 1.5 yards a
        second, pushed toward the catch. They are two men both trying not to touch."""
        for a, b in ((m, other), (other, m)):
            if a.side == OFFENSE and screenReleased(a, clock) and isJob(b, 'RushPasser'):
                return True
        return False

    def _resolveSeams(self, bodies):
        """A man driving into the seam between two blockers presses on both (`resolveGroupContact`). Returns the
        (slot, slot) pairs it settled, both ways round, for the pair and body passes to leave alone.

        ⚠️ A SEAM IS A DOUBLE TEAM TURNED ROUND (2026-10-02). A field goal's interior rusher splits two protectors standing
        shoulder to shoulder, and engaged with one of them, his drive into the gap went across that man's face while his
        contact with the other was a body -- which by design transmits no push (`resolveBodies`). He stopped in the seam
        and the line never moved. NFL tracking has the line driven back from about 0.6 at the snap to 0.92 at the kick
        with the rushers level in the seams (`bdb_fg.py`). Against the two of them he is one man against one body of
        their combined mass, and a protector with a seam either side of him splits his legs between the two.

        Only a man whose job names a seam and who is still in it (`seamContact`) is grouped: today, a field goal rush.
        """
        groups = []
        for m in bodies:
            if m.downFor > 0.0:
                continue
            fn = getattr(liveObjective(m), 'seamContact', None)
            pair = fn(m, self) if fn is not None else None
            if not pair:
                continue
            men = [self.actors.get(s) for s in pair]
            if any(p is None or p.downFor > 0.0 for p in men):
                continue
            groups.append((m, men))
        if not groups:
            return set()
        count = {}
        for _m_, men in groups:
            for p in men:
                count[p.slot] = count.get(p.slot, 0) + 1
        share = {s: 1.0 / n for s, n in count.items()}
        done = set()
        for m, men in groups:
            if SEAM_WEDGE:
                # ⚠️ HIS WHOLE DRIVE ON EACH SHOULDER, ALONG ITS OWN LINE: driving straight into a seam at 45 degrees each
                # contact carries his drive times cos 45 and the two add back up to all of it. Splitting it as well
                # counted half his legs and the line never moved.
                for p in men:
                    resolveContact(m, p, 1.0, share[p.slot])
            else:
                resolveGroupContact(m, men, None, share)
            for p in men:
                done.add((m.slot, p.slot))
                done.add((p.slot, m.slot))
        return done

    def _resolveBlockWalls(self, bodies):
        """Nobody goes between a blocker and the man he has hold of (`BLOCKS_ARE_WALLS`)."""
        pairs = []
        for m in bodies:
            d = self.actors.get(m.engagedWith) if m.side == OFFENSE and m.engagedWith else None
            if d is not None and d.downFor <= 0.0 and m.downFor <= 0.0:
                pairs.append((m, d))
        if not pairs:
            return
        touch = 2.0 * BODY_RADIUS
        for p in bodies:
            if p.downFor > 0.0:
                continue
            end, _vx, _vy = unopposedStep(p)
            for a, b in pairs:
                if p is a or p is b or p.wrapping in (a.slot, b.slot):
                    continue
                sx, sy = b.x - a.x, b.y - a.y
                sl = _m.hypot(sx, sy)
                if sl < 1e-6:
                    continue
                ux, uy = sx / sl, sy / sl
                # where along the block his step ends, and how far off it: only the stretch BETWEEN the two men --
                # the men themselves are bodies, which `_resolveBodies` already keeps him out of
                t = (end[0] - a.x) * ux + (end[1] - a.y) * uy
                if t <= 0.0 or t >= sl:
                    continue
                nx, ny = -uy, ux
                side0 = (p.x - a.x) * nx + (p.y - a.y) * ny
                side1 = (end[0] - a.x) * nx + (end[1] - a.y) * ny
                if abs(side1) >= touch and side0 * side1 > 0.0:
                    continue                      # stays clear of it
                if side0 < 0.0:
                    nx, ny = -nx, -ny             # the normal points back to the side he is on
                vn = p.vxs * nx + p.vys * ny
                if vn < 0.0:
                    p.vxs -= vn * nx
                    p.vys -= vn * ny
                    p.currentSpeed = _m.hypot(p.vxs, p.vys)
                fn = p.forceX * nx + p.forceY * ny
                if fn < 0.0:
                    p.applyForce(-fn * nx, -fn * ny)

    def _resolveBodies(self, bodies, carrier):
        """Every pair not already in a block gets a body (`resolveBodies`).

        ⚠️ THE CARRIER AGAINST A DEFENDER IS THE TACKLE, NOT A BODY. His contact with the man
        trying to bring him down is an impulse and a grip roll (`collide`, `tackleOdds`), and a
        rigid body in his path stops him dead before that roll is asked (section 23: ypc 1.67).
        Against his own blockers he is an ordinary body -- he can run up a guard's back.
        ⚠️ A MAN ON THE GROUND IS STILL THERE, but he is not in anybody's way at shoulder height;
        players step over a pile rather than stopping at it, so he is left out.
        """
        reach = (2.0 * BODY_RADIUS + 1.0) ** 2
        for i, m in enumerate(bodies):
            if m.downFor > 0.0:
                continue
            for other in bodies[i + 1:]:
                if other.downFor > 0.0:
                    continue
                if m.engagedWith == other.slot or other.engagedWith == m.slot:
                    continue
                if (m.slot, other.slot) in getattr(self, '_seamPairs', ()):
                    continue
                if m.wrapping == other.slot or other.wrapping == m.slot:
                    continue
                if m.side != other.side and carrier in (m.slot, other.slot):
                    continue
                if self._meshPair(m, other) or self._screenLetGo(m, other, self.clock):
                    continue
                dx, dy = other.x - m.x, other.y - m.y
                if dx * dx + dy * dy > reach:
                    continue
                resolveBodies(m, other, self._givesWay(m, other))

    def _resolveJams(self):
        """A press corner puts hands on his man at the release. The defense's first verb.

        ⚠️ TWO-SIDED ON PURPOSE. He wins and the receiver loses his release; he misses and he
        is flat-footed while his man runs past. Without the second half, press is strictly
        better than off and the technique stops being a decision.
        """
        for a in self.actors.values():
            a.jamShare = 1.0
        if not JAM_ENABLED or self.clock >= JAM_WINDOW_SECONDS:
            return
        for slot, d in self.actors.items():
            if d.side != DEFENSE or d.technique != 'press':
                continue
            mark = self.actors.get(d.assignment) if isinstance(d.assignment, str) else None
            if mark is None or _field.distance(d.pos, mark.pos) > JAM_RANGE:
                continue
            # Strength and control against the receiver's ability to get off the line.
            edge = (d.power * 0.6 + d.discipline * 0.4) - (mark.agility * 0.6 + mark.power * 0.4)
            odds = max(0.15, min(0.85, JAM_AT_EVEN + edge * JAM_SWING))
            # ⚠️ NO RNG MEANS NO LUCK, NOT UNSEEDED LUCK -- the same contract `_blockRoll`
            # keeps ("zero without an rng"), which is what several fixtures rely on to be
            # deterministic. Rolling module `random` here made every man-coverage test
            # non-reproducible and press read looser than off on some runs and tighter on
            # others. Without an rng the stronger man simply wins.
            # ⚠️ ONE ROLL PER MATCHUP, NOT PER STEP. The jam is an EVENT -- hands go on at the
            # release or they do not -- and once contests fire every step, rolling here each
            # time would give a press corner three tries a round, and more the finer the step.
            key = (d.slot, mark.slot)
            landed = self._jams.get(key)
            if landed is None:
                landed = (rng.random() < odds) if (rng := self.rng) is not None else odds >= 0.5
                self._jams[key] = landed
            if landed:
                mark.jamShare = 1.0 - JAM_STRIDE_TAKEN
            else:
                d.jamShare = 1.0 - JAM_WHIFF_COST

    def _reformEngagements(self):
        """Who has REACHED whom, and who has been lost — geometry, so it runs every slice.

        ⚠️ PAIRING IS NOT A RATE AND SPLITTING THEM APART IS WHAT MAKES SUB-STEPPING SAFE.
        This used to sit inside `_resolveEngagements` beside the shed clock and the pocket
        drift, which ARE rates and must fire once a round however finely movement is sampled.
        Left together, a finer timestep let a rusher slip his blocker and stay free until the
        next round re-paired him -- measured, pressure went to 70.5% at two slices and the
        response was not even monotonic in the slice count, which is the signature of a
        structural fault rather than a tuning one.
        """
        self._pairTheLine()
        if PASS_DOUBLE_TEAMS:
            self._joinDoubleTeams()
        carrier = self.actors.get(self.ballCarrier) if self.ballCarrier else None
        for a in self.actors.values():
            if a.engagedWith is None:
                continue
            other = self.actors.get(a.engagedWith)
            gone = other is None or _field.distance(a.pos, other.pos) > ENGAGE_RADIUS * 2.5
            # ⚠️ A BLOCK ENDS WHEN THE BALL GOES PAST IT, AND NOTHING ENDED IT (owner, 2026-09-07:
            # *"blockers can't hold a defender -- literally a penalty in real football -- they can
            # just push out of the way and block their path"*). Release was distance-only, so a
            # blocker who stayed within three yards rode his man for the whole snap: measured,
            # **25.3% of blocked-defender ticks had the ball already PAST the defender**, and a
            # block ran as long as 16 ticks -- twelve seconds of holding somebody behind the play.
            #
            # ⚠️ IT IS PART OF THE HOLLOW MIDDLE OF THE RUN GAME. A defender beaten at the line was
            # deleted for the rest of the down instead of turning to chase, so a carry through the
            # front met nobody. There is no path left to block once the ball is behind you.
            # (the carrier has to be the OTHER team's: a punt shield is the defense in its frame, blocking for its own
            # punter, and he stands behind it the whole time -- `punt.Shield`)
            if (not gone and carrier is not None and BLOCK_AS_IMPEDIMENT
                    and a.side == DEFENSE and carrier is not a and carrier.side != a.side
                    and carrier.x > a.x + BLOCK_RELEASE_PAST_YARDS):
                gone = True
                # ⚠️ TURNING AND CHASING COSTS A BEAT, or being blocked becomes FREE once the ball
                # is by, which is the mirror of the bug being fixed.
                a.shedding = max(a.shedding, SHED_RECOVERY_SECONDS)
            # ⚠️ A BLOCK DRIVEN INTO THE PASSER IS A BEATEN BLOCK. The blocker has given up all the
            # ground there is and is anchored on his own quarterback. Before bodies this happened by
            # accident -- the blocker was shoved THROUGH the passer, the rusher stopped pressing into
            # him and the grip roll let him go on top of the quarterback. With bodies the blocker
            # stops against the passer, the rusher keeps pressing into a man who cannot give, and
            # the pair stalled a yard short for as long as the passer held it: the collapse he
            # felt (blocker driven back at 2.6 yards a second, median 3.5s into the play) ended
            # in a throwaway every time and a sack never.
            if (not gone and BODY_COLLISIONS and a.side == DEFENSE and other is not None
                    and isJob(a, 'RushPasser') and self._intoHisPasser(other)):
                gone = True
                self._reengage[(other.slot, a.slot)] = self.clock + SHED_REENGAGE_SECONDS
            # ⚠️ A SCREEN BLOCKER LETS HIS MAN GO (`ScreenBlock`): the rush is meant to come through,
            # and he may not pick that man up again on his way out to the second level.
            # ⚠️ THE RUSH ONLY. This first ended EVERY engagement a released man had, every step, so the
            # wall could never hold the man it went out to block: measured, the end formed his block on
            # the corner and lost it on the very next step, and the corner made the tackle at the catch.
            if (not gone and a.side == OFFENSE and other is not None
                    and screenReleased(a, self.clock) and isJob(other, 'RushPasser')):
                gone = True
                if other is not None:
                    self._reengage[(a.slot, other.slot)] = self.clock + 99.0
            if gone:
                if other is not None and other.engagedWith == a.slot:
                    other.engagedWith = None
                a.engagedWith = None

    def _joinDoubleTeams(self):
        """A helping lineman takes hold of the man he is doubling on once he reaches him -- swept over the
        step, as a pass block begins, and only from the passer's side of him. If the man is loose by then,
        he is simply this lineman's man now."""
        if self.ball is not None:
            return
        for b in self.actors.values():
            if b.slot not in OFFENSE_LINE or b.engagedWith is not None:
                continue
            job = liveObjective(b)
            if not isinstance(job, PassBlock) or not job.helping:
                continue
            man = self.actors.get(job.helping)
            if man is None or not isJob(man, 'RushPasser'):
                continue
            if self.clock < self._reengage.get((b.slot, man.slot), -1.0) or not self._canStillBlock(b, man):
                continue
            gap, _w = closestApproach((b.x - b.vx, b.y - b.vy), b.pos, (man.x - man.vx, man.y - man.vy), man.pos)
            if gap > reachBetween(b, man) or not self._seesToBlock(b, man, gap):
                continue
            if self._shoulderPast(b, man):
                continue                          # he is already by this blocker: nothing to double
            if man.engagedWith is None:
                # the man is loose: his if the blocker called on him has lost him, otherwise he waits on
                # the hip -- getting there first is not taking a team-mate's man off him
                owner = next((o for o, m in passProtection(self).items() if m == man.slot), None)
                ob = self.actors.get(owner) if owner else None
                if (ob is not None and ob is not b and ob.engagedWith in (None, man.slot)
                        and self.clock >= self._reengage.get((ob.slot, man.slot), -1.0)
                        and self._canStillBlock(ob, man)):
                    continue
                b.engagedWith, man.engagedWith = man.slot, b.slot
                job.committed, job.helping = man.slot, None
            else:
                b.engagedWith = man.slot          # one-sided: the man keeps the blocker who has him
            self._collide(b, man)
            b.engagedSeconds = 0.0

    def _gapSchemePairs(self, line, front, playSide):
        """(blockers, rushers) for a gap scheme: in order across the line, any leftover defender at
        the far BACKSIDE, which the backside tight end hinges on (`offenseJob`).

        ⚠️ MEASURED AGAINST A "TIGHTEST PAIRING" AND KEPT (2026-09-26): on the same 813 counters the
        tightest pairing gave 2.95 ypc and plain order 3.27 once the backside end was hinged; without
        the hinge the tightest pairing fell to 1.99, because the end it chose to leave read run and ran
        the cutback down.
        """
        extra = max(0, len(front) - len(line))
        if extra:
            front = front[extra:] if playSide >= 0.0 else front[:len(front) - extra]
        # ⚠️ AND THE SPARE LINEMAN IS WHOEVER LEAVES THE TIGHTEST PAIRING, not whoever `zip` drops
        # off the end: that sent the playside guard at an end 2.8 yards outside him while the tackle
        # lined up over that end stood idle. The spare climbs to the second level.
        if len(line) > len(front):
            import itertools
            best = None
            for kept in itertools.combinations(line, len(front)):
                cost = sum(abs(m.y - d.y) for m, d in zip(kept, front))
                if best is None or cost < best[0]:
                    best = (cost, list(kept))
            line = best[1]
        return line, front

    def _protectionPairs(self, blockers, rushers):
        """Pass protection's pairing: each lineman on the man the call gave him, then the rest.

        ⚠️ LANE ORDER LEFT THE SPARE WHEREVER THE SORT ENDED, which on a pass was always the
        right end. The run branch places its spare on purpose (the backside, where a cut-off
        belongs); the pass branch zipped the line against the front and never did -- measured on
        four-man rushes, the right tackle was unengaged at 0.75s on 100% of snaps, standing beside
        an H-back who was also free, while the left tackle blocked alone. `passProtection` puts the
        uncovered man on the side the extra protectors are not on.

        ⚠️ A CALL THAT CANNOT BE HONOURED FREES BOTH MEN. A blocker who has just been beaten does
        not get his man back (`_canStillBlock`, `_reengage`), and his man must then be available to
        whoever is free -- otherwise the call would protect a rusher from being picked up at all.
        """
        call = passProtection(self)
        byR = {r.slot: r for r in rushers}
        pairs, usedB, usedR = [], set(), set()
        for b in blockers:
            r = byR.get(call.get(b.slot))
            if r is None or r.slot in usedR:
                continue
            if (self.clock < self._reengage.get((b.slot, r.slot), -1.0)
                    or not self._canStillBlock(b, r)):
                continue
            pairs.append((b, r)); usedB.add(b.slot); usedR.add(r.slot)
        # a rusher whose called blocker is still free and able to take him stays his
        owned = {call[b.slot] for b in blockers if b.slot in call and b.slot not in usedB
                 and call[b.slot] in byR and self._canStillBlock(b, byR[call[b.slot]])
                 and self.clock >= self._reengage.get((b.slot, call[b.slot]), -1.0)}
        restR = [r for r in rushers if r.slot not in usedR and r.slot not in owned]
        for b in blockers:
            if b.slot in usedB or not restR:
                continue
            r = min(restR, key=lambda r: _field.distance(b.pos, r.pos))
            pairs.append((b, r)); usedB.add(b.slot); restR.remove(r)
        return pairs

    def _intoHisPasser(self, blocker) -> bool:
        """Is this blocker pressed up against the quarterback he is protecting."""
        qb = self.actors.get(self.ballCarrier) if self.ballCarrier else None
        if qb is None or qb.side != blocker.side or not isinstance(liveObjective(qb), Passer):
            return False
        return _field.distance(blocker.pos, qb.pos) <= 2.0 * BODY_RADIUS * PASSER_CONTACT_SLACK

    def _seesToBlock(self, blocker, man, closest: Optional[float] = None) -> bool:
        """Can he see (or feel) the man he is about to take hold of.

        ⚠️ A BLOCK FORMED ON TRUE POSITIONS, WHICHEVER WAY HE WAS LOOKING (owner, 2026-09-24:
        *"make pick-up require seeing him"*). Every pairing tested distance on the real field, so a
        protector facing his own backfield still picked up a rusher he had no way to see. It is
        the same field of view his picture is built from (`canSee`): inside `SIGHT_NEAR` he feels
        a man whichever way he faces, beyond it the man has to be in front of him.
        ⚠️ AND IT IS ASKED AT CONTACT, NOT AT THE END OF THE STEP. A climber who passes through
        his man inside one step ends it yards past him and facing away; if they touched, he felt
        him. Where the caller has the closest approach it is used, for the same reason the
        engagement itself is swept.
        """
        if closest is not None and closest <= SIGHT_NEAR:
            return True
        return canSee(blocker, man)

    def _canStillBlock(self, blocker, rusher):
        """True while the blocker is still between this rusher and the passer.

        ⚠️ A BEATEN BLOCKER DOES NOT GET HIM BACK. Without this a rusher who sheds is
        re-engaged on the very next tick by the same man — measured, a front with a
        ten-point edge shed all four blocks at tick 3, stood 1.8 to 3.2 yards from the
        passer, and was fully re-blocked at tick 4. The visible effect was an INVERTED
        matchup: the stronger front reached the passer in 4.50s and the weaker one in
        3.75s, because every time the good front won it was made to start over.

        ⚠️ MEASURED IN DEPTH, NOT STRAIGHT-LINE DISTANCE. Distance to the passer says a
        tackle aligned four yards wide is "further from the quarterback" than an interior
        rusher, so at the snap it reads as already beaten and the edge goes unblocked from
        the first tick — measured, the whole rush came free at 1.50s on every matchup.
        Getting past a man is about how deep he is, which is the x axis.
        """
        # ⚠️ KEYED BY PAIR, AND WIDENING IT TO THE RUSHER WAS TRIED AND MEASURED WORSE. The idea
        # that beating a block means being through the LINE -- so no lineman may take him, not
        # just the one he beat -- is the obvious next thought and it buys nothing: arrivals by
        # rush rating went 0/4/58 to 0/6/41, and `free%` did not move at all (~20% either way),
        # because `_pairTheLine` sorts by lane and offers him the same blocker again anyway.
        if getattr(self, '_beaten', {}).get((blocker.slot, rusher.slot), 0.0) > 0.0:
            return False
        qb = self.actors.get('qb')
        if qb is None:
            return True
        # The rush travels toward the passer, who is behind the line, so a smaller x is
        # deeper into the backfield.
        return rusher.x >= blocker.x - BEATEN_TOLERANCE

    def _zoneAreas(self, rushers, playSide: float):
        """Inside-zone assignments: each lineman takes the down lineman in his AREA -- his own
        body and the gap on his play side -- working from the play side back. Returns the
        uncovered men, who double the covered man beside them and climb.

        ⚠️ WHY AREAS, NOT LATERAL ORDER. Pairing both lines in lateral order ignores where the play
        is going, so a blocker could draw a man on the far side of the hole from him; measured, two
        thirds of the blocked defenders standing in the back's lane had their blocker on the wrong
        side, where a press can only push them INTO the hole.
        """
        sgn = 1.0 if playSide >= 0.0 else -1.0
        # a lineman who is pulling is not in the area scheme -- he is on his way somewhere else
        line = sorted((a for a in self.actors.values() if a.slot in OFFENSE_LINE
                       and isinstance(liveObjective(a), RunBlock)),
                      key=lambda a: -sgn * a.y)
        taken = {a.engagedWith for a in line if a.engagedWith}
        spare = []
        for k, b in enumerate(line):
            if getattr(liveObjective(b), 'man', None):
                continue                      # the slide gave him his man before the snap
            if b.engagedWith is not None:
                continue
            nxt = line[k - 1].y if k > 0 else b.y + sgn * 2.0 * GAP_WIDTH
            lo, hi = sorted((b.y - sgn * BODY_RADIUS, nxt))
            mine = [d for d in rushers if d.slot not in taken and lo <= d.y <= hi]
            if not mine:
                spare.append(b)
                continue
            d = min(mine, key=lambda d: abs(d.y - b.y))
            if self.clock < self._reengage.get((b.slot, d.slot), -1.0):
                continue                      # he just beat this man; not straight back on him
            if (_field.distance(b.pos, d.pos) <= ENGAGE_RADIUS * 4.0
                    and self._canStillBlock(b, d) and self._seesToBlock(b, d)):
                b.engagedWith, d.engagedWith = d.slot, b.slot
                self._collide(b, d)
                taken.add(d.slot)
        return spare

    def _stillCovers(self, blocker, defender) -> bool:
        """Is the blocker still between his man and where his man is going.

        ⚠️ A MAN WORKING ALONG A BLOCKER'S FACE HAS NOT BEATEN HIM (owner, 2026-09-24: *"work on the
        blocker positioning"*). The grip roll started whenever the defender stopped driving INTO
        his blocker -- and a linebacker sliding sideways toward the ball is not driving into
        anybody, so every step he spent sliding counted as an escape attempt while the blocker was
        still square in his path. Second-level blocks broke in 0.62s at the median (corners 0.5s)
        against 1.94s for the down linemen. What earns the hand fight is getting to the blocker's
        EDGE -- the half-man position -- so the test is where the blocker is, not which way the
        defender is leaning: still in front of him, and close enough to the line to the ball that
        the man's straight path would run into his body.
        """
        # ⚠️ THE BALL, NOT HIS AIM. Measured against where the defender was aiming, a zone blocker
        # who correctly took the playside shoulder read as beaten every time his man aimed at the
        # backside gap -- the down line shed 3.85 times a carry instead of 1.42. A man escaping to
        # where the ball is not has escaped nothing; what matters is the line to the ball.
        c = self.actors.get(self.ballCarrier) if self.ballCarrier else None
        goal = c.pos if c is not None else defender.heldTarget
        if goal is None:
            return False
        gx, gy = goal[0] - defender.x, goal[1] - defender.y
        gn = _m.hypot(gx, gy)
        if gn < 1e-6:
            return False
        ux, uy = gx / gn, gy / gn
        bx, by = blocker.x - defender.x, blocker.y - defender.y
        along = bx * ux + by * uy
        across = abs(-bx * uy + by * ux)
        # in the way = his straight path to the ball would run into the blocker's body
        return along > 0.0 and across < 2.0 * BODY_RADIUS

    def _behindHim(self, blocker, defender) -> bool:
        """Is the blocker at his man's back -- where a block is a clip.

        ⚠️ A BLOCK FORMED FROM WHEREVER THE BLOCKER HAPPENED TO BE (2026-09-28). The pairing radius is
        2.4 yards and asked nothing about side, so a receiver who had been run past took hold of the
        corner from behind and was towed along until the grip went. That is a clip, not a block: from
        behind he has nothing to block with, so he keeps chasing, and picks the man up only once he
        has got round to his side or front.
        ⚠️ HIS BACK IS WHERE HIS HIPS SAY, NOT WHERE HE IS RUNNING. Judged against his direction of
        travel this refused HALF of every second-level block, because a linebacker scraping across is
        travelling sideways and a lead back meeting him from the inside is "behind" that -- while he
        is square to the back and being blocked from the front, legally.
        """
        return (blocker.x - defender.x) * defender.fx + (blocker.y - defender.y) * defender.fy < 0.0

    def _collide(self, a, b):
        """Two men meeting as a block forms: along the line between them they leave at one speed.

        ⚠️ A HIT IS AN IMPULSE BEFORE IT IS A ROLL (the contact law's own open item, 2026-09-29). The
        contact law stops two engaged men pressing THROUGH each other, but takes nothing off the
        speed one of them arrived with -- harmless while every block formed at the snap, when nobody
        was moving. Engaged at contact instead (the NFL's pass blocks first touch at 0.8-1.2s), a
        rusher arriving at a run went straight through a set lineman: inside blocks beaten 70% at
        1.4s, sacks 30%. So the closing speed is shared by mass, an inelastic collision: a rusher who
        runs into a set tackle is stopped by him and moves him a little, and one who runs into a man
        backing away is barely slowed. Across the line between them nothing changes, so a man working
        round his blocker keeps his feet.
        """
        if not BLOCK_IMPACT:
            return
        nx, ny = b.x - a.x, b.y - a.y
        n = _m.hypot(nx, ny)
        if n < 1e-6:
            return
        nx, ny = nx / n, ny / n
        closing = (a.vxs - b.vxs) * nx + (a.vys - b.vys) * ny
        if closing <= 0.0:
            return                                # already coming apart: nothing to absorb
        ma, mb = a.mass, b.mass
        a.vxs -= nx * closing * mb / (ma + mb)
        a.vys -= ny * closing * mb / (ma + mb)
        b.vxs += nx * closing * ma / (ma + mb)
        b.vys += ny * closing * ma / (ma + mb)
        a.currentSpeed = _m.hypot(a.vxs, a.vys)
        b.currentSpeed = _m.hypot(b.vxs, b.vys)

    def _rushMoveWins(self, blocker, rusher, hold: Optional[float] = None) -> bool:
        """A pass rusher's move: does this one beat the man on him.

        ⚠️ A RUSHER WINS WITH A MOVE, NOT BY BEING OFF TO ONE SIDE (2026-09-29). The pass rush shed on
        the same geometric trigger as a run block -- the grip rolled whenever the rusher was not
        pressing INTO his blocker -- and an interior rusher aims at a passer who is off to one side
        of his man, so the roll ran from the moment of contact: measured with the pocket rules on,
        0.55 sheds a dropback (~14% of reps) at a median 1.7s, against a Big Data Bowl / PFF grade
        of 4.2% of offensive-line reps beaten. A rusher reads the set, then works a move each time
        he re-decides (`reaction`): a SPEED rush for the outside shoulder when he lines up outside
        his man (his speed against the blocker's), otherwise a swim or rip -- and the contest is the
        same rate law as a tackler's grip (his escape drive against the blocker's hold). The bull
        rush needs no move: it is the push, which the contact law and footing already decide.
        ⚠️ THE EVEN-MATCHUP SCALE IS THE NFL'S, AS A REFERENCE LIKE THE POCKET'S SIZE: an even blocker
        is beaten on `RUSH_BEATEN_PER_REP` of reps over a rep of `RUSH_REP_SECONDS` after contact.
        """
        t = self.clock
        start = getattr(rusher, '_moveAt', None)
        if start is None or getattr(rusher, '_moveOn', None) != blocker.slot:
            rusher._moveOn = blocker.slot
            rusher._moveAt = t + max(0.05, rusher.reaction)          # he reads the set first
            return False
        if t < start:
            return False
        rusher._moveAt = t + max(0.05, rusher.reaction)
        ratio = escapeDrive(rusher) / max(1e-6, blockHold(blocker) if hold is None else hold)
        if abs(rusher.y) > abs(blocker.y):                             # outside him: a speed rush
            ratio *= rusher.topSpeed / max(0.1, blocker.topSpeed)
        rate = -_m.log(1.0 - RUSH_BEATEN_PER_REP) / RUSH_REP_SECONDS
        # a release in space has its own scale (`punt.GUNNER_RELEASE_SECONDS`): a lineman's rep is a phone booth
        rate = getattr(liveObjective(rusher), 'releaseRate', None) or rate
        p = 1.0 - _m.exp(-rate * ratio * max(0.05, rusher.reaction))
        if self.rng is None:
            return False
        return self.rng.random() < p

    def _shoulderPast(self, blocker, rusher) -> bool:
        """Is the rusher level with his blocker or past him, on the way to the passer.

        ⚠️ NOT "OFF TO ONE SIDE", WHICH IS WHAT `_rushMoveWins` REPLACED. That rolled a grip whenever the
        rusher was not pressing into his man, so an interior rusher aiming at a passer beside his
        blocker was shedding from the moment of contact. This is a fact, not a roll, and it only
        becomes true once the blocker is no longer between them at all: hips even, measured along the
        line from the blocker to where the rusher is going. Nothing to roll -- a man who is beside and
        past you is not somebody your hands can hold.
        """
        target = self.actors.get(self.ballCarrier) if self.ballCarrier else self.actors.get('qb')
        if target is None:
            return False
        ux, uy = target.x - blocker.x, target.y - blocker.y
        span = _m.hypot(ux, uy)
        if span < 1e-9:
            return True
        return (rusher.x - blocker.x) * ux + (rusher.y - blocker.y) * uy >= 0.0

    def _gripFails(self, blocker, defender, dt: float) -> bool:
        """Does the blocker's grip fail this step while his man works to get past him."""
        rate = GRIP_BREAK_RATE * escapeDrive(defender) / max(1e-6, blockHold(blocker))
        if self.rng is None:
            return rate > GRIP_BREAK_RATE    # no luck without an rng: the stronger side wins
        return self.rng.random() < 1.0 - _m.exp(-rate * dt)

    def _holdBlocks(self):
        """Hands on him: an engaged pair cannot come apart while the grip holds.

        ⚠️ AN ENGAGEMENT WAS A FLAG, NOT A HOLD. The contact law only stops two bodies driving
        THROUGH each other, so a "blocked" man could simply walk round his blocker while still
        flagged as blocked. After everyone has moved, a pair that has drifted beyond reach is
        drawn back to it, the correction shared by mass. The only way out is `_gripFails`.
        """
        for b in self.actors.values():
            if b.side != OFFENSE or not b.engagedWith:
                continue
            d = self.actors.get(b.engagedWith)
            if d is None or d.engagedWith != b.slot:
                continue
            dx, dy = d.x - b.x, d.y - b.y
            far = _m.hypot(dx, dy)
            reach = reachBetween(b, d)
            if far <= reach or far < 1e-9:
                continue
            excess = far - reach
            share = b.mass / (b.mass + d.mass)
            ux, uy = dx / far, dy / far
            d.x -= ux * excess * share
            d.y -= uy * excess * share
            b.x += ux * excess * (1.0 - share)
            b.y += uy * excess * (1.0 - share)
            # ⚠️ THE GRIP MOVED THEM AND LEFT THEIR MOMENTUM ALONE (2026-09-28). Drawn back to reach
            # every slice, a held corner kept his own velocity, so his legs went on accelerating him
            # as a free man and the correction merely towed the blocker along: traced, a "blocked"
            # corner reached 7.8 yd/s while his receiver hung on at 3.5. A grip is a contact, and a
            # contact shares momentum: along the line between them the two leave it at one speed,
            # the momentum-weighted one, so running away from a man who has hold of you means
            # carrying him. Across that line nothing changes -- going round him is still his feet.
            if HOLD_SHARES_MOMENTUM:
                rel = (d.vxs - b.vxs) * ux + (d.vys - b.vys) * uy
                if rel > 0.0:
                    d.vxs -= ux * rel * share
                    d.vys -= uy * rel * share
                    b.vxs += ux * rel * (1.0 - share)
                    b.vys += uy * rel * (1.0 - share)
                    d.currentSpeed = _m.hypot(d.vxs, d.vys)
                    b.currentSpeed = _m.hypot(b.vxs, b.vys)

    def _pairTheLine(self):
        """Match free linemen to free rushers across the whole front at once.

        ⚠️ THE LINE IS ASSIGNED AS A UNIT, NOT ONE MAN AT A TIME. Letting each lineman
        grab his own nearest rusher is greedy and gets the front backwards: the inside
        four all claimed the four down linemen first, so the EDGE was unblocked on every
        snap and the backside tackle blocked nobody — measured, the end came home in 1.50s
        at every strength setting, the same broken number the model produced before a line
        existed at all. Sorting both sides by lane and pairing in order gives the tackle
        the edge rusher, which is what a protection call actually does.
        """
        blockers = sorted((a for a in self.actors.values()
                           if a.slot in OFFENSE_LINE and a.engagedWith is None
                           and not screenReleased(a, self.clock)),
                          key=lambda a: a.y)
        # ⚠️ ONLY THE MEN ON THE LINE. A blitzing linebacker starts several yards deep, so
        # including him in the lane sort slots him between two down linemen and displaces
        # one of them off the board entirely — measured, the backside tackle blocked
        # nobody while a tackle and the blitzer both came free. A back picks up the second
        # level; that is what a back is for.
        # ⚠️ BEING ON THE LINE IS THE CRITERION, NOT WHAT HE IS TRYING TO DO. Testing for
        # `RushPasser` meant the pairing simply did not run on a RUNNING play -- the front
        # holds gaps there rather than rushing a passer -- so no block ever engaged, every
        # defender was free, and a carry averaged 1.36 yards with no stuffs and no long
        # runs. A block is a block.
        # ⚠️ A BLOCK PROTECTS SOMETHING, AND ONCE THE BALL IS AWAY THERE IS NOTHING BEHIND
        # IT. Measured with a ball in the air, dl1-4 were engaged **76% of the flight** and
        # the linebacker 63%, moving 1.4-2.5 yards a tick against 8.8 for the free men -- so
        # the rushers WERE trying to converge and were simply being held for the whole throw
        # by linemen protecting a quarterback who no longer had it.
        if self.ball is not None:
            return
        rushers = sorted((d for d in self.side(DEFENSE)
                          if d.engagedWith is None
                          and isinstance(liveObjective(d), (RushPasser, FillGap))
                          and d.onTheLine and not d.unblocked),
                         key=lambda d: d.y)
        if not blockers or not rushers:
            return
        # ⚠️ A SCHEME IS WHICH MAN YOU TAKE, AND LANE ORDER IS NOT ONE (owner, 2026-09-18: *"when
        # I say blocking schemes, I mean which defender a lineman takes. they should be trying to
        # push or seal off defenders away from the direction the run is going. so if the run is
        # going right, then the lineman on the left should be taking the defenders on their left,
        # since those defenders are more likely to want to shoot to the right"*).
        #
        # ⚠️ EVERY BLOCKER TAKES THE MAN ON HIS BACKSIDE, which means he is ALREADY play-side of
        # him -- between that defender and the hole, with the leverage won before contact rather
        # than fought for after it. §27 measured that leverage cannot be taken after contact.
        #
        # ⚠️ AND THE SPARE FALLS OUT ON THE BACKSIDE BY CONSTRUCTION. Five blockers against four
        # linemen leaves one over, and shifting the pairing one slot play-side puts him on the
        # side away from the run -- which is where a cut-off or a double team belongs. Lane order
        # left him wherever the sort happened to end.
        #
        # ⚠️ MEASURED on the metric that actually means something: a blocker is between his man
        # and the hole on **57% -> 92%** of ticks, and the explosive tail lands (p90 6.0 -> 10.6
        # against a real 10.0). ⚠️ The earlier "is his man moving away from him" metric is
        # retired -- it read 91% under every scheme, because every defender flows to the ball and
        # is therefore leaving somebody.
        playSide = next((b.objective.gapY for b in blockers
                         if isinstance(b.objective, RunBlock)), None)
        # ⚠️ THE SPARE IS TAKEN BEFORE THE SLICE, NOT AFTER IT. Computing it from the already-
        # sliced list gave an EMPTY spare on a run right (the slice had made the lists equal) and
        # the play-side man on a run left -- so the double team never fired once: measured 0.00
        # doubled defenders per frame against 1.35 idle blockers.
        spare = []
        if playSide is not None:
            # ⚠️ AN UNCOVERED ZONE LINEMAN CLIMBS; he does not park on a double team. The spare list
            # stays empty on a run, so `RunBlock.target` sends him to the second level.
            # ⚠️ A GAP SCHEME BLOCKS DOWN (2026-09-26, the counter). Zone areas give each lineman
            # the man on his PLAY side; with a guard pulling, the man over him was nobody's and ran
            # the play down from behind -- measured, backside linemen made 196 counter tackles
            # against 91 for the same play run as an inside zone, and 32% were stuffed.
            downBlock = any(getattr(liveObjective(b), 'scheme', 'zone') in ('gap', 'pin') for b in blockers)
            if any(getattr(liveObjective(b), 'scheme', 'zone') == 'pin' for b in blockers):
                # ⚠️ THE PINNED END IS THE WING'S (`SWEEP_PIN_AND_PULL`): left in the line's order, the centre went five
                # yards to him while the man over the pulled guard was nobody's.
                pinned = {getattr(liveObjective(m), 'man', None) for m in self.side(OFFENSE)
                          if m.slot not in OFFENSE_LINE and isinstance(liveObjective(m), RunBlock)}
                rushers = [r for r in rushers if r.slot not in pinned]
            if downBlock and rushers:
                # ⚠️ IN ORDER ACROSS THE LINE, so every man takes the next one along and the man
                # over a pulling guard is his neighbour's; a defender left over is at the far
                # BACKSIDE, which is the end a counter leaves on purpose (the fake holds him).
                blockers, rushers = self._gapSchemePairs(
                    sorted((b for b in blockers if isinstance(liveObjective(b), RunBlock)),
                           key=lambda b: b.y), rushers, playSide)
                # ⚠️ A GAP SCHEME IS AN ASSIGNMENT, SO EACH MAN KNOWS HIS MAN FROM THE CALL
                # (2026-09-26). Paired only when already within reach, a centre blocking BACK on a
                # 3-technique 2.7 yards away never got to him -- he climbed instead -- and with two
                # linemen pulling that man made 136 of the counter's tackles. The first pairing names
                # the man; `RunBlock` goes to a named man (`man`) the way an inline end does.
                for b, r in zip(blockers, rushers):
                    job = liveObjective(b)
                    if getattr(job, 'man', None) is None:
                        job.man = r.slot
            else:
                self._zoneAreas(rushers, playSide)
                blockers = []
        if playSide is not None and len(blockers) > len(rushers):
            used = (blockers[len(blockers) - len(rushers):] if playSide >= 0.0
                    else blockers[:len(rushers)])
            spare = [b for b in blockers if b not in used]
            blockers = used
        pairs = (self._protectionPairs(blockers, rushers) if playSide is None
                 else list(zip(blockers, rushers)))
        for b, r in pairs:
            if self.clock < self._reengage.get((b.slot, r.slot), -1.0):
                continue                      # he just beat this man; not straight back on him
            reach = ENGAGE_RADIUS * 4.0
            gap = _field.distance(b.pos, r.pos)
            if PASS_SET_RING and PASS_ENGAGE_AT_CONTACT and playSide is None:
                # ⚠️ A PASS BLOCK BEGINS WHEN THEY MEET, NOT AT THE SNAP (2026-09-29, NFL tracking:
                # first contact on an edge block at a median 1.2s, inside 0.8s -- ours at 0.0). The
                # call already says who takes whom (`passProtection`); the ENGAGEMENT is the hands.
                # Formed at the snap from 1.6 yards apart, the hold kept the pair within arm's
                # length from the first step, so a tackle kicking back to his set pulled his rusher
                # back with him -- the retreat bought the rusher depth instead of costing him it.
                # Swept over the step, so a fast rusher cannot pass through between two looks.
                reach = reachBetween(b, r)
                gap, _when = closestApproach((b.x - b.vx, b.y - b.vy), b.pos, (r.x - r.vx, r.y - r.vy), r.pos)
            if (gap <= reach
                    and self._canStillBlock(b, r) and self._seesToBlock(b, r)):
                b.engagedWith, r.engagedWith = r.slot, b.slot
                self._collide(b, r)
        # ⚠️ THE SPARE DOUBLE TEAMS (owner, 2026-09-18: *"lets add double teams"*). Five blockers
        # against four linemen leaves one over, and the seal rule above puts him on the BACKSIDE;
        # he helps on the man nearest the hole, which is the one about to make the tackle.
        #
        # ⚠️ A DOUBLE TEAM IS ONE-SIDED ON PURPOSE. `engagedWith` is a 1:1 assignment and the
        # defender keeps the blocker who took him first -- the helper points at him without being
        # pointed back at, which is what `_resolveContacts` has to be taught to read. Making it
        # mutual instead would silently STEAL the man from his first blocker and leave that one
        # free, which is a swap rather than a double.
        # ⚠️ HE HELPS ON THE MAN NEAREST HIM, NOT THE MAN NEAREST THE HOLE. Sending the spare at
        # the play-side defender is geometrically impossible and measured exactly that -- **0.00
        # doubled defenders per frame** -- because the seal rule puts him on the BACKSIDE and the
        # play-side man is about six yards away, outside the pairing radius. A backside tackle
        # cannot double a play-side three-technique; he cuts off the man next to him.
        #
        # ⚠️ SO THIS IS A CUT-OFF DOUBLE, NOT A PLAY-SIDE COMBO. The real combo -- two ADJACENT
        # play-side blockers on one man, one of them climbing off it to the linebacker -- is a
        # different structure: it needs the pairing to hand two blockers to one defender on
        # purpose rather than to place a leftover, and it needs a rule for WHEN the second man
        # comes off. The one-sided contact below is the half that makes either possible.
        # ⚠️ A DOUBLE TEAM IS SHOULDER TO SHOULDER, NOT A VICE. The helper has to arrive on the
        # SAME side of the defender as the man already on him, so the two drive him one way.
        # Joining from the far side puts two normal forces straight at each other, they cancel,
        # and the defender is PINNED rather than moved -- measured, **42.7% of doubles were
        # sandwiches**, and of the linemen who travelled under a yard in a whole play **99% were
        # being doubled**. Reported from the viewer (owner, 2026-09-19): *"some d lineman still
        # seem tentative, some dont seem to move at all on some plays."*
        #
        # ⚠️ IF THERE IS NO MAN HE CAN HELP ON FROM THE RIGHT SIDE HE TAKES NOBODY, and that is
        # not a wasted blocker: `RunBlock.target` sends an unengaged man to `unclaimedThreat`,
        # which is him climbing to the second level -- the other real job for a spare.
        for b in spare:
            if b.engagedWith is not None:
                continue
            sameSide = []
            for d in rushers:
                held = [o for o in self.actors.values()
                        if o.side == OFFENSE and o.engagedWith == d.slot]
                if not held:
                    continue
                if all((o.y > d.y) == (b.y > d.y) for o in held):
                    sameSide.append(d)
            if not sameSide:
                continue
            near = min(sameSide, key=lambda d: _field.distance(b.pos, d.pos))
            if (_field.distance(b.pos, near.pos) <= ENGAGE_RADIUS * 4.0
                    and self._seesToBlock(b, near)):
                # ⚠️ ONLY HIS OWN CLOCK. This reset `r.engagedSeconds` too -- `r` being whichever
                # defender the pairing loop above happened to end on, so joining a double quietly
                # restarted an unrelated block's clock.
                b.engagedWith = near.slot
                b.engagedSeconds = 0.0

    def _engageLeadBlocks(self):
        """A climbing blocker takes hold of his man, tested AFTER everyone has moved.

        ⚠️ IT RAN BEFORE MOVEMENT AND ASKED THE WRONG QUESTION AT THE WRONG MOMENT. A tick is
        0.75s and a blocker climbing to the second level covers four yards in it, so testing
        whether the two happened to END a tick within reach of each other is the knife edge
        this file warns about everywhere else -- and it was the last place still doing it.
        Measured over 600 carries, the tight end was inside the radius at the BOUNDARY on
        53.4% of ticks and passed inside it DURING the tick on 79.2%; at the tick the play is
        decided his mean boundary distance was 2.48 yards against a 2.40 radius, so he was
        missing by a tenth of a yard, systematically, on every carry in the league.

        ⚠️ AND IT IS WHY THE LINEBACKER WAS FREE ON 427 OF 427 TACKLES HE MADE. With no
        second-level block ever forming, 53% of all carries ended on one collision whose p10
        and p90 were two tenths of a yard apart -- a spike that tight is a geometry, not a
        distribution, and it is the whole of the missing middle of the run game.

        ⚠️ AFTER MOVEMENT, NOT BEFORE. `vx`/`vy` are the step just taken, so run here the
        segment is this tick's; run from `_resolveEngagements` it is the previous tick's,
        which is the same stale answer one turn late. Measured, that ordering alone left the
        backer free on 430 of 430.
        """
        # ⚠️ THE SAME RULE AT THE SECOND LEVEL. A back picking up the blitz is protecting the
        # throw; once it is gone he has nothing to protect, and leaving this ungated pinned
        # the linebacker for the whole flight after the front had already been freed.
        # ⚠️ EXCEPT A SCREEN'S WALL (2026-09-28): the throw is what it is blocking for, and a backer in
        # man on the back ran straight through the convoy during the flight and made the tackle.
        # ⚠️ A KICK IS NOT A PASS (`punt`): the return team blocks for the whole of its hang, which is when the gunners
        # are being held up and the wall is formed -- a pass's rule that nobody new takes hold while it flies would
        # leave the coverage untouched from the snap to the catch.
        inFlight = self.ball is not None and not getattr(self, 'kickPlay', False)
        for b in list(self.actors.values()):
            if inFlight and not isinstance(b.objective, ScreenBlock):
                continue
            # ⚠️ A CLIMBING LINEMAN ENGAGES THE SAME WAY THE LEAD BLOCKER DOES. Only `LeadBlock` could
            # engage an off-ball man, so a zone lineman sent to the second level steered to his
            # linebacker and ran alongside him: measured, the three second-level defenders made
            # ~60% of all tackles without ever being blocked, `dl5` alone 30%.
            if not isinstance(b.objective, (LeadBlock, RunBlock)) or b.engagedWith is not None:
                continue
            d = self.actors.get(b.objective.committed or '')
            if d is None or d.engagedWith is not None:
                continue
            # ⚠️ A SHED MAN IS NOT RE-GRABBED ON THE NEXT TICK. The line pairing honors
            # `_reengage` and this did not, so a corner who beat his stalk block was handed
            # straight back to the same receiver: 445 sheds measured inside the resolver, 35
            # that survived to the end of a step. Having got off, he gets his window.
            if self.clock < self._reengage.get((b.slot, d.slot), -1.0):
                continue
            near, _when = closestApproach((b.x - b.vx, b.y - b.vy), b.pos,
                                          (d.x - d.vx, d.y - d.vy), d.pos)
            if NO_BLOCK_FROM_BEHIND and _isRunPlay(self) and self._behindHim(b, d):
                continue
            # ⚠️ A BLOCKER WHO BREAKS DOWN TAKES HOLD AT ARM'S LENGTH (2026-09-28). The 2.4-yard radius
            # was sized for 0.75s ticks that jumped a climber past his man; the swept closest approach
            # already catches that, and a block taken from 2.4 yards snapped the pair a yard together
            # before the blocker had set his feet -- he was still at a sprint when it formed.
            reach = (reachBetween(b, d) if BLOCK_BREAKDOWN and ENGAGE_AT_REACH
                     and isinstance(b.objective, LeadBlock) and _isRunPlay(self)
                     else ENGAGE_RADIUS * 2.0)
            if near <= reach and self._seesToBlock(b, d, near):
                b.engagedWith, d.engagedWith = d.slot, b.slot
                self._collide(b, d)
                b.engagedSeconds = d.engagedSeconds = 0.0

    def _unit(self, fromPos, toPos):
        dx, dy = toPos[0] - fromPos[0], toPos[1] - fromPos[1]
        n = (dx * dx + dy * dy) ** 0.5
        return (dx / n, dy / n) if n > 1e-6 else None

    def _resolveEngagements(self, dt: float):
        """Blockers pick up rushers they have reached, and let go of ones they have lost.

        ⚠️ WITHOUT THIS EVERY RUSHER ENDS THE PLAY STANDING ON THE QUARTERBACK. Players
        are points, so a rush objective that says "go to the passer" is satisfied exactly,
        and the back, the end and the linebacker all converge on one coordinate and sit
        there. Drawn, that reads as four men occupying the same body.

        ⚠️ IT IS A HOLD, NOT AN OUTCOME. `advance` freezes an engaged pair where they meet,
        which is a stalemate at the point of contact — it does NOT decide whether the rush
        gets home. That is `rush.py`'s question and it already answers it. Deciding it here
        would put two models on one job, and the arriving-is-not-the-outcome trap has cost
        this build five separate bugs already.
        """
        qb = self.actors.get('qb')
        for a in self.actors.values():
            # ⚠️ A RUN BLOCK IS AN ENGAGEMENT TOO, and leaving it out of this loop meant a
            # run block was never re-evaluated at ALL: never shed, never released, never
            # aged. Measured over 300 carries, ZERO front defenders came free at any point
            # and the carry numbers were byte-identical across every drive and separation
            # setting, because the only thing that could have changed them -- somebody
            # getting off a block -- was unreachable code. This is the same fault as
            # `_pairTheLine` testing for `RushPasser`: the pass game's vocabulary standing
            # in for the concept.
            # ⚠️ THROUGH HIS WRAPPER (owner, 2026-09-29: *"I often see the RB totally whiff on picking
            # up blocks"*). A back who can check-release carries `CheckRelease` around his
            # `ProtectPocket`, and this read the wrapper, so he was skipped here -- his steering took
            # him to a blitzer and he could never put a hand on him: traced, the blitzer ran past at
            # 1.17 yards and hit the passer. The same wrapper trap the screen blockers were built
            # round (`ScreenBlock` subclasses `LeadBlock` for exactly this reason).
            job = liveObjective(a) if BACK_TAKES_THE_FREE_MAN else a.objective
            if not isinstance(job, (PassBlock, ProtectPocket, RunBlock, LeadBlock)):
                continue
            _isRun = isinstance(job, (RunBlock, LeadBlock))
            if a.engagedWith is not None:
                other = self.actors.get(a.engagedWith)
                if other is not None:
                    # ⚠️ THE PAIR GIVES GROUND, IT DOES NOT STAND STILL. Both move toward
                    # the passer together at the loser's rate — that is a pocket
                    # collapsing rather than a wall holding. A rusher who is winning
                    # outright works free and finishes on his own.
                    # ⚠️ `_pocketDrift` IS DELETED (§14.3, stage 5). It wrote the pocket
                    # collapsing BY HAND -- yards of give per tick, off a rating difference --
                    # because `advance` used to pin an engaged pair and frozen men cannot walk
                    # backwards. They are not frozen now: `resolveContact` gives the pair one
                    # shared acceleration along the line between them, so a rusher who
                    # out-presses his blocker walks them BOTH toward the passer and one who is
                    # out-pressed goes backwards. The collapse is the contest rather than a
                    # scripted consequence of it, and its two constants (`POCKET_GIVE_PER_TICK`,
                    # `POCKET_FLOOR`) went with it.
                    #
                    # ⚠️ IT WAS ALREADY DEAD AND THAT IS WHY THIS IS FREE. Every path zeroed it
                    # -- runs explicitly, and `BLOCK_AS_IMPEDIMENT` (on since before this
                    # branch) zeroed the rest -- so this deletion is byte-identical under the
                    # shipping model. ⚠️ It does change the frozen `FLOOS_BLOCK_IMPEDIMENT=0`
                    # control, which loses its pocket collapse; that control is explicitly not
                    # maintained and its constants were fitted against physics that is gone.
                    a.engagedSeconds += dt
                    other.engagedSeconds = a.engagedSeconds
                    # ⚠️ THE SHED IS GEOMETRY NOW, NOT A DIE. It was a rating difference against
                    # `SHED_ADVANTAGE` with a per-tick decay and a gaussian roll -- so getting off
                    # a block was not something a player DID, it was something that happened to
                    # him on a timer, and §14.1e says plainly that "am I past him" is a question
                    # physics can answer completely.
                    #
                    # ⚠️ AND THE WORKING IS ALREADY HAPPENING, which is what makes this a deletion
                    # rather than a new mechanism. The contact law resists a rusher along the
                    # normal and only rubs at him across it (`CONTACT_FRICTION`), so he has been
                    # working across his man's face the whole rep at a rate his own drive and the
                    # blocker's grip decide. This just stops pretending the moment he arrives is
                    # a coin flip: **he is off the block when the blocker is no longer between
                    # him and where he is going.**
                    #
                    # ⚠️ `pressingInto` IS THE TEST AND IT IS THE SAME ONE THE CONTACT USES, so a
                    # block cannot end while it is still doing anything. Zero means the man in
                    # front of him is no longer in front of him.
                    # ⚠️ A BLOCK ENDS WHEN THE BLOCKER IS NO LONGER IN THE WAY, and that is
                    # the same question `resolveContact` asks to size a press. `engagedWith`
                    # stops being an assignment that ends by dice and becomes an observation
                    # about two bodies, which is §14.1d's stage 5b arriving on its own terms.
                    #
                    # ⚠️ TWO DEFINITIONS OF "PAST HIM" WERE MEASURED AND NEITHER WON ON ITS
                    # MERITS: by AIM (the blocker is outside 90 degrees of where he wants to go)
                    # gave the best middle -- `[0,2)` 21.0% against a real 21.0%, the 4-6 band
                    # 12.9% -- and the worst tail (p90 4.7); by MOTION (§14.2's wording) held
                    # blocks nearly twice as long, 14.7 ticks against 8.6, and gave p90 8.7 with
                    # a 8.3% middle. Picking between them on the bands would have been fitting.
                    # This picks neither: it asks the SAME question the contact law asks
                    # about the magnitude of a press -- is this man in his way -- and leaves the
                    # "are they still together" half where it already lived.
                    # ⚠️ "IN THE WAY" IS NOT THE SAME CLAIM AS "UNBEATABLE" (owner, 2026-09-13:
                    # *"in the way shouldnt mean unbeatable. the defender needs to find a route
                    # around. thats where steering and pathing comes into play"*). A two-term
                    # version of this test was tried first -- ahead of me AND within reach of my
                    # path -- on the theory that the test was too strong. It is not: measured, it
                    # moved pressure only 3.97% -> 4.89%, COST sacks (1.29% -> 0.69%) and took the
                    # run's 4-6 band from 12.9% to 6.6%. The test was never the fault. What was
                    # missing is in `RushPasser.target`: the route.
                    dx, dy = a.x - other.x, a.y - other.y
                    far = (dx * dx + dy * dy) ** 0.5
                    inTheWay = (pressingInto(other, dx / far, dy / far) if far > 1e-9 else 1.0)
                    if SHED_BY_POSITION and _isRunPlay(self):
                        inTheWay = 1.0 if self._stillCovers(a, other) else 0.0
                    # ⚠️ NO DISTANCE TEST HERE: `_reformEngagements` already releases a pair
                    # that has come apart, and adding a second, tighter one made two rules own
                    # one release -- the exact duplication this work keeps deleting. Measured, it
                    # also read worst of the four (stuffs 49.1%). This owns "is he still in the
                    # way"; that owns "are they still together".
                    # ⚠️ AND HE CANNOT BE PAST A MAN HE HAS ONLY JUST MET. Without this the
                    # release fires on the tick the block FORMS -- `_engageLeadBlocks` pairs a
                    # climbing blocker on closest approach, and a linebacker's aim is at the
                    # BALL, so a blocker arriving from his side is instantly "not in the way".
                    # Measured, the second-level block then never formed at all: the suite's
                    # "no lead block ever forms on the linebacker" caught it. Getting past
                    # somebody takes a beat, and `engagedTicks` is that beat -- no constant.
                    # ⚠️ `>= 2`, NOT `>= 1`: the counter is incremented a few lines above, so it
                    # already reads 1 on the tick the block forms and a `>= 1` guard is a no-op.
                    # Measured as byte-identical, which is the tell (§37).
                    # ⚠️ A SHED IS HIS HANDS FAILING, NOT A CLOCK AND A GEOMETRY (owner,
                    # 2026-09-23). This released him the moment he had been engaged 1.5s and
                    # stopped pressing into his man -- which happens whenever the ball is off to
                    # one side -- so a 60 blocker and a 100 blocker lost the man at the same
                    # instant and blocking skill could not move a yard (3.77 / 3.88 / 3.84). Now,
                    # while he is trying to get PAST (not pressing into him), the blocker's grip
                    # fails at the same rate law as a tackler's: `GRIP_BREAK_RATE` x his drive /
                    # the blocker's hold, per second. A bull rush is not an escape; the contact
                    # law decides who gives ground there.
                    # ⚠️ A COVER MAN ON A KICK IS A RUSHER WORKING A RELEASE (`punt.CoverKick.releases`): he is trying
                    # to get past the man on him to a ball behind him, so he works moves the way a pass rusher does --
                    # under the run rule he only rolls when not pressing INTO his blocker, and a gunner aimed at the
                    # returner behind his vise pressed into him all the way down the field.
                    passRush = RUSH_MOVES and ((isinstance(liveObjective(other), RushPasser) and not _isRunPlay(self))
                                               or getattr(liveObjective(other), 'releases', False))
                    if passRush and PASS_DOUBLE_TEAMS and other.engagedWith != a.slot:
                        # ⚠️ A HELPER ON A DOUBLE (`_joinDoubleTeams`). If the man has come loose from
                        # his first blocker he is this one's man now; otherwise the helper comes off
                        # only when his job moves on, and makes no rep of his own -- the move is
                        # contested against both men's hands, on the first blocker.
                        # ⚠️ NOT ON HIS OWN SHOULDER-PAST: a helper stands BESIDE the first blocker, so
                        # the man merely working toward the other side of the double read as past him,
                        # and he let go at 0.25s (traced). Past the first blocker, the man is his.
                        if other.engagedWith is None:
                            other.engagedWith = a.slot
                            if isinstance(job, PassBlock):
                                job.committed, job.helping = other.slot, None
                        elif isinstance(job, PassBlock) and job.helping != other.slot:
                            a.engagedWith = None
                            a.engagedSeconds = 0.0
                            self._reengage[(a.slot, other.slot)] = self.clock + SHED_REENGAGE_SECONDS
                        continue
                    if passRush:
                        hold = None
                        if PASS_DOUBLE_TEAMS:
                            hold = sum(blockHold(o) for o in self.side(OFFENSE) if o.engagedWith == other.slot)
                        shed = ((PASS_SHOULDER_PAST and self._shoulderPast(a, other))
                                or self._rushMoveWins(a, other, hold))
                    else:
                        shed = inTheWay <= 0.0 and self._gripFails(a, other, dt)
                    if shed:
                        other.engagedWith = None
                        a.engagedWith = None
                        other.engagedSeconds = a.engagedSeconds = 0.0
                        self._reengage[(a.slot, other.slot)] = self.clock + SHED_REENGAGE_SECONDS
                        seamJob = liveObjective(other)
                        if SEAM_SPLIT and getattr(seamJob, 'seam', None) is not None:
                            # ⚠️ A SEAM RUSHER WHO WINS HIS REP IS THROUGH IT (2026-10-02). A swim or a rip takes the
                            # beaten man's shoulder out of the gap; without that a win changed nothing, because a seam
                            # is narrower than a man even turned sideways and an unengaged body moves nobody. The man he
                            # beat gives way to him while he recovers (`_givesWay`); the protector on the other side of
                            # the seam still holds.
                            seamJob.through = True
                            self._beaten[(a.slot, other.slot)] = SHED_REENGAGE_SECONDS
                        if passRush and PASS_DOUBLE_TEAMS:
                            # beating one of two blockers leaves him with the other
                            helper = next((o for o in self.side(OFFENSE) if o.engagedWith == other.slot), None)
                            if helper is not None:
                                other.engagedWith = helper.slot
                                hj = liveObjective(helper)
                                if isinstance(hj, PassBlock):
                                    hj.committed, hj.helping = other.slot, None
                    continue
            # ⚠️ A LINE BLOCKS BY LANE — you take the man over you. Taking the rusher
            # nearest the PASSER instead left the EDGE unblocked on every single snap,
            # because the end lines up furthest from the quarterback and every lineman
            # therefore preferred somebody else: measured, he came home in 1.50s at every
            # strength setting, which is the same broken number the model had before the
            # line existed. Taking the nearest body has the mirror fault, five linemen
            # converging on one end. Lateral proximity is what a lane is.
            if a.slot in OFFENSE_LINE:
                continue           # the line is paired below, as a unit
            # A back is not in the line. He picks up whoever is closest to the passer,
            # which is what "extra protection" means.
            # ⚠️ A FREE RUNNER STAYS FREE. When the caller says nobody is assigned to a
            # rusher, the protection has not accounted for him and picking him up anyway
            # is the offense solving a problem it does not know it has — measured, a
            # five-man blitz was absorbed entirely and sacked LESS than a four-man rush
            # (10.5% against 12.8%), because the back mopped up the extra man for free.
            # ⚠️ THE THIRD ENGAGEMENT SITE, and the one that kept the linebacker pinned
            # after the other two were gated. Freeing the front is not enough while a back
            # can still pick a rusher up on the very next tick.
            if self.ball is not None or screenReleased(a, self.clock):
                continue
            claimed = claimedByTheLine(self, a.slot) if BACK_TAKES_THE_FREE_MAN else set()
            # ⚠️ AND `unblocked` IS NOT HIS TO HONOUR ANY MORE. It is the play setup declaring, before
            # the snap, that the protection will not account for a blitzer -- a leftover from the
            # rating-based rush, where that had to be decided in advance. On the field it is the
            # count that decides: a back in protection takes the man nobody on the line has, and a
            # blitz beats him only if he has released or cannot get there. Traced (play 7): the
            # blitzer ran past a back two yards away who was forbidden to touch him.
            free = [d for d in self.side(DEFENSE)
                    if d.engagedWith is None and isinstance(liveObjective(d), RushPasser)
                    and (BACK_TAKES_THE_FREE_MAN or not d.unblocked) and d.slot not in claimed
                    and _field.distance(a.pos, d.pos) <= ENGAGE_RADIUS * 3.0
                    and self._canStillBlock(a, d) and self._seesToBlock(a, d)]
            if not free or qb is None:
                continue
            near = min(free, key=lambda d: _field.distance(d.pos, qb.pos))
            a.engagedWith, near.engagedWith = near.slot, a.slot
            self._collide(a, near)
            a.engagedSeconds = near.engagedSeconds = 0.0

    def _defaultTarget(self, a: Actor, before=None) -> Optional[Tuple[float, float]]:
        """Where he goes if nobody said otherwise."""
        # ⚠️ A DECISION IS HANDED A PICTURE, NOT THE FIELD. `Picture.get` returns a `Seen` --
        # no ratings, no methods, nothing to mutate -- so an objective that reaches for the
        # truth to decide where to go fails loudly instead of quietly reading something nobody
        # could know. The world stays reachable for CONTESTS through `pic.real()`, which says
        # what it is doing in its name.
        pic = a.picture if a.picture is not None else self.pictureFor(a)
        # ⚠️ `at` WAS THE LAST TRUTH CHANNEL INTO A DECISION, AND IT WAS THE BUSIEST ONE: bound
        # to `before`, the frozen TRUE positions, and read **24 times across 10 objectives**
        # while everything around it had gone through the Picture. A blocker could be wrong
        # about where his man was and then aim at where his man actually was.
        #
        # ⚠️ THE PICTURE IS ALREADY FROZEN, so this loses nothing the snapshot rule was for: it
        # is built once per viewer per tick, before anybody moves, which is the same instant
        # `before` captures. Perceived AND frozen, rather than true and frozen.
        #
        # ⚠️ THE FALLBACK IS FOR A MAN HE CANNOT SEE AT ALL, and it is the one place this still
        # leaks: `Picture` drops anybody outside his view (`canSee`), and 24 call sites do
        # arithmetic on what comes back, so handing them `None` is a change of contract rather
        # than a change of information. Measured before shipping so the residue is a number and
        # not a hope -- see the handoff. Closing it properly means the objectives learning to
        # say "I do not know where he is", which is its own step.
        def at(slot, _pic=pic, _before=before):
            got = _pic.get(slot)
            if got is not None:
                return got.pos
            return _before[slot] if _before and slot in _before else _pic.field.actors[slot].pos
        # ⚠️ THE OBJECTIVE OUTRANKS EVERYTHING BELOW, INCLUDING THE CARRIER RULE. That
        # rule reads "anyone holding the ball runs at the goal line", which is right for a
        # ball carrier and catastrophic for a quarterback in a dropback — `align()` hands
        # him the ball, so he matched it on every snap and sprinted 20 yards downfield.
        if a.objective is not None:
            return a.objective.target(a, pic, at)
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
            # ⚠️ A RECEIVER WHO HAS STOPPED WAS ANTICIPATED AS RUNNING AT FULL SPEED. The
            # fallback substituted `yardsPerRound(mark.speed)` whenever his measured velocity
            # was ~0 -- which is true at the snap, and equally true the instant he sits down on
            # a comeback. Measured on a comeback, the corner's aiming point sat 4.4 yards PAST
            # a stationary receiver and he sailed straight by; the old "late read" happened to
            # drag him back, so the bug lived behind it and surfaced the moment reaction became
            # a decision clock. Anticipate what he is ACTUALLY doing.
            wantX = mx + mark.vxs * leadSeconds(a, self) + MAN_CUSHION_YARDS
            # ⚠️ HOLD DEPTH ONLY WHILE HIS MAN IS RUNNING AWAY. "Never surrender depth" is
            # correct against a vertical release and exactly wrong against a comeback: the
            # receiver reverses and the defender, forbidden from following, stands there.
            # Measured, that pinned the break gain at +8.07 for EVERY agility pairing —
            # identical numbers across a 96-v-70 mismatch, which is the tell that a rule and
            # not a matchup was deciding it.
            if mark.vx < -0.05:
                return (wantX, my + mark.vys * leadSeconds(a, self))
            return (max(a.x, wantX), my + mark.vys * leadSeconds(a, self))
        if a.hasBall and a.side == OFFENSE:
            return (GOAL_LINE, a.y)          # a carrier runs for the line
        return None

    def snapshot(self) -> Dict[str, Tuple[float, float]]:
        return {s: (round(a.x, 2), round(a.y, 2)) for s, a in self.actors.items()}
