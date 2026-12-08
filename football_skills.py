"""Skills: what a player does, chosen from what he sees, with the forecast and the value (`docs/PLAYER_SKILLS_DESIGN.md`).

A skill is an `Objective` like any other, so the engine steps it the usual way: it re-decides every reaction time
(`FieldState._advanceOnce`), reads its own `Picture` (never the truth), and hands back a point to run at. What makes
it a skill rather than a trigger is HOW it decides: it scores its options with `value.expectedYards` -- which is built
on `forecast.reachTime` -- and takes the best, instead of checking a condition and doing a scripted thing.

Built and judged in the Drill Room (`tools/viewer/drills.py`); not used in games yet.

⚠️ NOT `skills.py`. That module is the OWNED-skills catalogue (stiff arm, spin, toe tap...): abilities a player has
learned, spent to rescue a contest he already lost. This one is how every player moves and chooses -- the base football
skills the owner asked for on 2026-10-08. The two meet later: an owned skill is something a base skill can reach for."""
import dataclasses
import math
import os
from typing import Optional

import field_state as FS
import forecast as F
import value as V

# ⚠️ A LINE MUST BE CLEARLY BETTER TO CHANGE TO IT. Value re-reads every reaction time, and two lines a few tenths of a
# yard apart swap places on noise in what he sees -- a man who followed every swap would wobble down the field. A
# yard is "clearly": the value of a line is itself only good to about that (contact is a flat 2.0, the forecast is
# p50 ~0.04 s / p90 ~0.2 s). A choice to be judged in the drill, not a fitted number.
CARRY_SWITCH_YARDS = 1.0
# How long a cut is allowed to take on his grip: the plant speed is `grip x CUT_TURN_SECONDS / angle` (the cut drill,
# grounded in `bdb_route_breaks.py` and `bdb_envelope.py`).
CUT_TURN_SECONDS = 0.6
AIM_YARDS = 30.0                 # how far down his chosen line he aims (the 'pick a line' steering law)
CARRY_HEADINGS = tuple(range(-90, 91, 10))   # finer than value's default: a gap between two linemen is narrow
# ⚠️ HOW MUCH HE TRUSTS THE CALL IS HIS DISCIPLINE (owner, 2026-10-08: *"some backs just dont read as well and stick to
# the called line more than others"*; the design's settled rule -- coaching is a prior on the skill's choice, weighted
# by discipline). To leave the call another line must beat it by `CARRY_SWITCH_YARDS` x (1 + CALL_TRUST_K x his
# discipline share): a yard at discipline 60, three at 100. How WELL he reads is already his instinct -- the error in
# what he sees of each defender (`field_state.readError`) -- so a poor reader can simply not see the better line.
# ⚠️ Starting values, judged in the Drill Room, not fitted.
CALL_TRUST_K = 2.0
# ⚠️ A LINE THROUGH A HOLE IS THE HOLE, NOT THE BEARING (owner, 2026-10-08: on the sweep vs the safety the back cut back
# inside, nearly stopped, then went back outside -- a hesitation). The cutback threaded the backside B gap; planting
# for it moved him half a yard, and the SAME bearing from there ran into the guard, so the line he had picked was
# suddenly blocked and he swapped it. A runner picks the hole and runs at it: the line is anchored at its tightest
# squeeze between bodies within `HOLE_LOOK_YARDS`, where it passes within `HOLE_CLEARANCE` of one, and his line is
# the path through that point, then on along the bearing.
HOLE_LOOK_YARDS = 8.0
HOLE_CLEARANCE = 1.0
HOLE_STEP = 0.25


def holeOn(x, y, heading, obstacles):
    """The tightest point between bodies on the straight line from (x, y) along `heading`, or None if it passes none."""
    h = math.radians(heading)
    ux, uy = math.cos(h), math.sin(h)
    best = None
    d = HOLE_STEP
    while d <= HOLE_LOOK_YARDS + 1e-9:
        px, py = x + ux * d, y + uy * d
        room = min((math.hypot(px - ox, py - oy) - r for ox, oy, r in obstacles), default=None)
        if room is not None and room < HOLE_CLEARANCE and (best is None or room < best[0]):
            best = (room, px, py)
        d += HOLE_STEP
    return None if best is None else (best[1], best[2])


# ⚠️ THE JUKE IS A CHOICE, MADE WITH THE SAME VALUE AS EVERY LINE (owner, 2026-10-09: *"let's make moves like jukes and
# stiff arms Carry choices"*; *"the juke needs to be a quick movement, so its based on the runners agility"*). It was a
# dice roll at contact (`field_state.electMove`): flair to try, the best attribute to pick it, a roll to land it, and a
# burst or a stumble granted. Now it is real motion. A defender re-reads the runner every reaction time (the Tackle
# skill) and aims at what he SEES; a juke shows him a JAB one way -- the runner really plants and steps that way -- for
# one of that defender's reactions, so his next read commits him to it, and then cuts the other way, which costs him a
# whole new reaction. Agility is all of it: his grip sets how much the jab shows in that time and how fast he plants
# back (`gripAt`, the planted cut). Whether the defender bites is the defender's own reading and reaction, not a roll.
# WHEN: only when the man would be on him before he could see an ordinary cut -- his meeting time inside his reaction
# plus the time a cut takes (`CUT_TURN_SECONDS`) -- and with room for the jab before it. Earlier a plain cut does it.
# WHETHER: the juke's line is scored as value scores any line, the defender owing his reaction from the END of the jab
# and the runner spending the jab not going anywhere useful; he takes it only if it beats his best plain line by a
# margin his flair sets (`jukeMargin`: a yard for the showman, three for the man who never tries anything).
CUTBACK_DONE_DEGREES = 15.0      # round onto the juke's real line: within this of it, he reads again
# ⚠️ WITH A MAN IN FRONT HE SETS HIM UP; HE DOES NOT RUN FLAT OUT AT HIM (owner, 2026-10-09: *"build the runner slowing down
# with a defender in front"*). He took his best line at full launch, which on the combine's launch put him at 8-9.6 yd/s
# a second later, and a lone defender got a hand on him 2 of 6 from five yards against the NFL's 63-70%. The tracking
# (`bdb_runner_setup.py`, BDB 2021, eight weeks) says the defender is the cause: at 4.5-6 yd/s an NFL runner in OPEN
# field gains 1.9 yd/s over the next second, and with a lone defender in front 0.4-0.9; at 6-7.5 the open runner still
# gains 1.2 where one with a man in front holds or slows. With a man 2 to 14 yd in front he holds a median 5.1-5.8 yd/s
# (p25 ~4.6, p75 ~6.6) -- whatever the distance. So he holds the speed at which a CUT either way is still his: the
# Carry skill's own planted-cut rule (`grip x CUT_TURN_SECONDS / angle`) for a cut of `SETUP_CUT_DEGREES` -- enough to
# take him off the man's line -- on his own grip. An average back sets up at ~4.9 yd/s and a quick one faster; once
# the man is behind him (out of `SETUP_FRONT_COS`) he opens up. The NFL's 5.1-5.8 is the check, not the target.
SETUP_ENABLED = __import__('os').environ.get('FLOOS_SETUP', '1') not in ('0', 'False')
SETUP_CUT_DEGREES = 45.0         # the cut he keeps in hand: off the man's line, either way
SETUP_YARDS = float(__import__('os').environ.get('FLOOS_SETUP_YARDS', '14.0'))              # a man in front this close sets him up (the tracking: the same speed from 2 to 14 yd)
SETUP_FRONT_COS = 0.5            # in front: within 60 deg of the way he is going (`bdb_runner_setup.py`'s front)
CUTBACK_MIN_AIM_DEGREES = 10.0   # at top speed there is no aim that turns him without braking: the least he aims round
# ⚠️ AND HE PLANS AT THAT SPEED (2026-10-09, the sidestep). The cap was laid on after he chose his line, so he scored
# every line running it at his launch -- 6.4 yd/s two tenths later -- and then ran it at 4.7. Planned that way, he was
# past a man a beat before he really was: a line slipping a defender at arm's length looked clear of his body, and the
# body got there. The plan runs at the speed he will hold while a man is in front of him.
SETUP_IN_PLAN = os.environ.get('FLOOS_SETUP_PLAN', '1') not in ('0', 'False')
# ⚠️ A MAN IN FRONT STOPS HIM SPEEDING UP; IT DOES NOT SLOW HIM DOWN (owner, 2026-10-11). The set-up was a cap at the
# speed a cut is still his (~4.9 yd/s), so a runner already at 6.4 was BRAKED to it -- on the replay scorecard's side
# moments the cap bound in 57% of replays before first contact, 6.4 -> 4.9 yd/s, most of why the side ran a yard short
# after the moment. The NFL's runners with a man in front hold their speed at every speed (`bdb_setup_pressure.py`,
# BDB 2021 weeks 1-4, change over the next 0.5 s: +0.01 / +0.06 / +0.03 at 4.5-6 / 6-7.5 / 7.5+ yd/s), and a man
# closing from the side as well slows them only ~0.2. The "5.1-5.8 yd/s" the set-up was grounded on was where they
# ARE, not a speed they brake to. He may still pick up to his cut speed when slower; faster, he holds.
SETUP_HOLDS = os.environ.get('FLOOS_SETUP_HOLDS', '1') not in ('0', 'False')
# ⚠️ HE TURNS ONTO HIS LINE ONLY AS HARD AS THE NEAREST DEFENDER MAKES HIM (2026-10-11, the head-on defender;
# `bdb_headon_line.py`). Every change of line was taken at the hardest turn his feet allow: on the replay scorecard's
# catch moments the sim's runner turned at 8.1 yd/s^2 sideways (each play's hardest, p50; 3.5 typical) -- his grip --
# where the NFL's turns at 4.8 / 3.7 / 3.5 head on / side / behind (2.1-2.5 typical) and saves the hard cut for
# contact. So head on he swerved 10 / 18 deg in the first 0.25 / 0.5 s where the NFL's bends 3 / 9, and the defender
# reached him 57% against 75%. Now the turn onto his line is spread over the time he has: the time until a defender
# would get his hands on him if he held his course (the value read's own `meetSeconds`), or the read's horizon
# (`value.PATH_SECONDS`) with nobody there -- the gentlest turn that gets him onto it in time. A defender arriving
# leaves little time, and that is a hard cut, planted when even his grip will not do it.
CARRY_BENDS = os.environ.get('FLOOS_CARRY_BENDS', '1') not in ('0', 'False')
# ⚠️ A JUKE IS A REVERSAL OF HIS SIDEWAYS SPEED, NOT A CUT ANGLE. A first rule asked the real cut to be 45 deg off his
# line, and at 7.5 yd/s that cut had to brake to 2.4 first -- slow, costly, and nothing like the tracking, where a juke
# reverses lateral speed by ~1.5-2 yd/s each way at ~5 yd/s and costs half a yard a second (`bdb_juke.py`: lowest speed
# through it p50 4.9 against 5.5 before) -- about 20 deg each way, a quick lean (owner: *"its usually just a head
# fake/quick lean one way"*). So the real line must carry him sideways the other way at least `JUKE_LATERAL_MIN`, the
# measurement's own definition; the angle that takes falls out of his speed.
JUKE_LATERAL_MIN = 1.5           # yd/s across his line, the other way (`bdb_juke.LATERAL_MIN`)


# ⚠️ A DEFENDER ANSWERS A CHANGE AT HIS NEXT LOOK, NOT A WHOLE REACTION LATER (2026-10-09, the sidestep). He re-decides
# every reaction time and holds his last target in between (`field_state`: `sinceDecision >= a.reaction`), so a change
# the runner makes now lands somewhere in that cycle and is answered at his next look -- half a reaction later on
# average, with nothing the runner can see to say which. The forecast charged every new line the whole reaction: a
# defender closing at 5 yd/s from 2.8 yd was frozen to the end in the runner's plan, and in the tackle drill he picked a
# line 20 deg off -- nearly the way he was already moving -- as slipping the man's body, and was wrapped on it 0.3 s
# later, the defender turning onto him inside a tenth. A line taken `seen` ago is owed what is left of that expectation,
# `(r - seen)^2 / 2r` (a uniform phase), nothing once a whole reaction has passed.
REACTION_BY_PHASE = os.environ.get('FLOOS_REACTION_PHASE', '1') not in ('0', 'False')
# ⚠️ HE KNOWS A HAND IS NOT A BODY (the sidestep at contact): with every grab hands-first (`field_state.HANDS_FIRST_ANY_ANGLE`)
# what ends his run is a man's body getting on him, and a line that slips past at arm's length is worth its miss
# (`value.HANDS_ODDS`). Without the honest reaction above it made him worse -- he planned lines a frozen defender could
# not get his body on, and was wrapped on them.
CARRY_KNOWS_HANDS = os.environ.get('FLOOS_CARRY_HANDS', '1') not in ('0', 'False')
# ⚠️ A RUNNER WHO HAS SEEN IT BEFORE KNOWS THE MAN COMING AT HIM WILL BREAK DOWN (owner, 2026-10-10: option 1, the first
# piece of "experience" -- predicting what another man will DO, which the forecast deliberately does not). His forecast
# had every defender at his best: flat out to the exact spot. Forced onto a line 45 deg away from a head-on man 0.6-1.1 s
# out, it put that defender on the line with a median 0.46-0.75 s to spare in every rep -- and the real one got there
# only 44% of the time: he comes at a man face to face at his breakdown (`Tackle._capClosing`) and goes for the body only
# inside `TACKLE_CLOSE_YARDS`, so a cut beats him in a way no line the runner scored could show. So the runner never
# chose the cut. He now reads a face-to-face defender within his reading distance as the Tackle skill runs (`value.
# approachReach`) -- as much of it as his VISION gives him, none at 60 (the plain forecast, the man at his best) to all of
# it at 100. Vision is how much of the field he takes in, and was unused by Carry.
ANTICIPATE_BREAKDOWN = os.environ.get('FLOOS_ANTICIPATE', '1') not in ('0', 'False')


def anticipation(a) -> float:
    """How much of a defender's breakdown a runner reads into his forecast: his vision, none at 60 to all at 100."""
    if not ANTICIPATE_BREAKDOWN:
        return 0.0
    return max(0.0, min(1.0, (FS.experienced(a, getattr(a, 'vision', 80.0)) - 60.0) / 40.0))


def owedReaction(r: float, seen: float = 0.0) -> float:
    """What of his reaction a defender still owes a runner's line taken `seen` seconds ago, as the runner can expect it."""
    if not REACTION_BY_PHASE:
        return max(0.0, r - seen)
    if r <= 0.0 or seen >= r:
        return 0.0
    return (r - seen) ** 2 / (2.0 * r)


def jukeMargin(a) -> float:
    """How much better than his best plain line a juke must look before he tries it: his flair."""
    return CARRY_SWITCH_YARDS * (1.0 + CALL_TRUST_K * (1.0 - FS.flairOf(a)))


def callMargin(a) -> float:
    """How much better than the call another line must look before he leaves it."""
    t = max(0.0, min(1.0, (float(getattr(a, 'discipline', 80.0)) - 60.0) / 40.0))
    return CARRY_SWITCH_YARDS * (1.0 + CALL_TRUST_K * t)


def linesInView(a, headings, look=None):
    """The lines he can see down: within his field of view of where he is looking (`field_state.canSee`'s cone, so
    his `vision` sets how wide it is -- 62 deg either side at 60, 105 at 100).

    ⚠️ HE DOES NOT PLAN INTO WHAT HE CANNOT SEE (owner, 2026-10-08: the sweep vs the safety, a hesitation). A man is only
    in his picture once he is in view, so the backside linemen behind his shoulder did not exist when he chose: the
    cutback through them looked open, he planted for it, turned, saw the guard and went back the way he came. Space he
    has not looked at is unknown, not empty -- he has to turn his head first, and a back with vision has less to turn."""
    if not FS.SIGHT_ENABLED:
        return tuple(headings)
    fx, fy = FS.lookOf(a) if look is None else look
    if math.hypot(fx, fy) < 1e-6:
        return tuple(headings)
    look = math.atan2(fy, fx)
    skill = max(0.0, min(1.0, (float(getattr(a, 'vision', 80.0)) - 60.0) / 40.0))
    half = math.radians(FS.SIGHT_HALF_NARROW + (FS.SIGHT_HALF_WIDE - FS.SIGHT_HALF_NARROW) * skill)
    seen = tuple(h for h in headings if abs(_wrap(math.radians(h) - look)) <= half)
    return seen or (min(headings, key=lambda h: abs(_wrap(math.radians(h) - look))),)


def _wrap(a):
    return (a + math.pi) % (2.0 * math.pi) - math.pi


class Carry(FS.Objective):
    """Run the line worth the most yards, and cut onto it the way a ball carrier does.

    Every reaction time: score every line (`value.expectedYards`) against the defenders he can see, as he sees them;
    keep his line unless another is clearly better (`CARRY_SWITCH_YARDS`); aim far down it (pick a line and run it,
    rather than chase a bearing). A gentle change of line is rounded on his grip; a hard one is PLANTED -- he holds
    his speed down to the speed at which the turn takes `CUT_TURN_SECONDS` on the grip he is willing to use
    (`Actor.chosenSpeed`), and lets it go once he is round.

    ⚠️ FIRST VERSION. Contact is value's flat 2 yards, he runs at every line flat out, he plans against defenders who
    forecast where he CAN be (not what he will do), and nobody blocks for him. Each of those is a later piece."""

    def __init__(self, goalX: float = 110.0, track=None, trackUntilX: float = None, halfWidth: float = None):
        self.goalX = goalX
        self.halfWidth = FS.FIELD_HALF_WIDTH if halfWidth is None else halfWidth   # the sideline, or a drill's cones
        # ⚠️ THE CALL IS COACHING, ON TOP OF THE SKILL: a called run's path to the line (`track`, waypoints, then up the
        # field) is his default until `trackUntilX` -- and he READS while he runs it (owner, 2026-10-08), leaving it the
        # moment another line is clearly better (`CARRY_SWITCH_YARDS`). Followed blind to the line, a sweep back met the
        # linebacker he had been able to see flowing to the edge all along, three yards off, every option already gone.
        self.track = list(track or [])
        self.trackUntilX = trackUntilX
        self.heading = None          # degrees off downfield, the line he is on
        self.since = None            # play-clock seconds he has been on it
        self.callWorth = None        # what the call was worth, the last time he read it
        self.leftCall = None         # when he left it for something better, if he did
        self.worth = None            # what that line was worth when he last looked
        self.hole = None             # the gap his line goes through, if it threads one (`holeOn`)
        self.juke = None             # a juke under way: the fake heading, when the jab ends, the real line
        self.jukes = []              # (clock, defender slot) for every juke he has thrown
        self.lastJuke = None         # (clock, juke's best yards, the bar it had to clear, its heading, how it ends)
        self.cutback = None          # the real line of a juke, held until he is round onto it
        self.pace = None             # a ceiling on his speed set from outside (a drill's pace), if any
        self.slots = []              # the slots of the live defenders, as `_defenders` returned them
        self.lines = []              # every line he compared, the last time
        self.bodies = None           # each live defender's body-on distance, when grabs are hands-first (`_defenders`)
        self.approach = None         # how he reads each live defender coming at him (`_approaches`)

    choosesMoves = True          # the engine's dice moves (`electMove`) are not his: he chooses his own
    bends = True                 # his turns are capped at the bend he chose (`CARRY_BENDS`, `Actor._withinGrip`)

    def _defenders(self, pic):
        """The defenders he can see who can tackle him, as he sees them, and how close each must get to have hands on
        him -- and every other body, as an obstacle."""
        me = pic.viewer.slot
        live, obstacles = [], []
        for s in pic.everyone():
            if s.slot == me:
                continue
            standing = pic.rating(s.slot, 'dummy', 0.0) > 0.5
            if s.side == FS.DEFENSE and not standing and not getattr(s, 'engagedWith', None):
                live.append(s)
            else:
                obstacles.append((s.x, s.y, 2.0 * FS.BODY_RADIUS))
        self.slots = [s.slot for s in live]
        self.bodies = [FS.BODY_ON_YARDS] * len(live) if (FS.HANDS_FIRST_ANY_ANGLE and CARRY_KNOWS_HANDS) else None
        self.approach = self._approaches(pic, live)
        return ([FS.moverOf(s, pic) for s in live],
                [2.0 * FS.BODY_RADIUS + FS.armsOf(pic.rating(s.slot, 'reach', 80.0)) for s in live], obstacles)

    def _approaches(self, pic, live):
        """For each live defender: how the runner reads him coming at him face to face (`value.approachReach`), or None."""
        a = pic.viewer
        share = anticipation(a)
        sp = math.hypot(a.vxs, a.vys)
        if share <= 0.0 or sp < 0.5:
            return None
        out = []
        for d in live:
            dx, dy = d.x - a.x, d.y - a.y
            dd = math.hypot(dx, dy)
            if dd < 1e-6 or dd > READ_YARDS + 2.0 or (dx * a.vxs + dy * a.vys) / (dd * sp) <= TACKLE_HEAD_ON_COS:
                out.append(None)                            # not face to face: he comes as he can
                continue
            dsp = math.hypot(d.vxs, d.vys)
            g = FS.gripAt(pic.rating(d.slot, 'agility', 80.0), dsp)
            cap = g * CUT_TURN_SECONDS / TACKLE_SQUARE_RADIANS          # his breakdown: the Tackle skill's `square`
            out.append((cap, -dx / dd, -dy / dd, TACKLE_CLOSE_YARDS, share))
        return out

    def _take(self, a, line, clock, obstacles):
        self.heading, self.worth, self.since = line.heading, line.yards, clock
        self.hole = holeOn(a.x, a.y, line.heading, obstacles)

    def _jab(self, a):
        """Step the jab: a lean toward the fake at speed -- no plant, the plant is the real cut."""
        h = math.radians(self.juke['fake'])
        a.chosenSpeed = None
        return (a.x + AIM_YARDS * math.cos(h), a.y + AIM_YARDS * math.sin(h))

    def _considerJuke(self, a, pic, me, defs, reaches, obstacles, fld, best, baseline):
        """A juke at the man about to meet him, if one beats his best plain line by his flair's margin."""
        if best.ends not in ('met', 'hands', 'dive') or best.by is None or best.meetSeconds is None:
            return None
        k = best.by
        if k >= len(self.slots) or any(slot == self.slots[k] and pic.clock - t < 1.0 for t, slot in self.jukes):
            return None                                     # not the same man twice in a breath
        d = defs[k]
        jab = d.reaction                                    # one of HIS reactions, as the runner reads him
        # ⚠️ THE WINDOW INCLUDES THE JAB. A juke works because the real cut comes too late for him to answer: the
        # defender owes a reaction plus a cut from the END of the jab, so the move has room while he would meet the
        # runner inside jab + reaction + a cut. Bounded at reaction + a cut alone it was thrown only once the man was
        # nearly on him, and forecast honestly (the lean, then the reversal) the move could never finish there --
        # in the tracking the reversal itself comes at p50 3.6 yd from the defender, p90 7.1 (`bdb_juke.py`). Earlier
        # than that a plain cut does it, and the value comparison below is what says so.
        if not (jab <= best.meetSeconds <= jab + d.reaction + CUT_TURN_SECONDS):
            return None                                     # too late for a jab, or early enough for a plain cut
        cur = math.degrees(math.atan2(a.vys, a.vxs)) if math.hypot(a.vxs, a.vys) > 0.5 else (self.heading or 0.0)
        # ⚠️ THE JAB IS A LEAN, NOT A REVERSAL. Mirrored, a big real cut made a fake 100-110 deg off his line -- nearly
        # backward -- and planting into it stopped him for the whole jab, so the safety walked up and tackled him for
        # 1-3 yards (sweep vs the safety, three times). A jab bends his path toward the fake only as far as his grip can
        # turn him at speed inside the jab (`grip x jab / speed`), without braking: agility is how far the fake goes.
        sp = max(0.5, math.hypot(a.vxs, a.vys))
        bend = math.degrees(FS.gripAt(a.agility, sp) * max(0.05, min(1.0, a.push)) * jab / sp)
        # ⚠️ THE JUKE IS FORECAST AS IT RUNS: the lean, then the reversal from wherever the lean leaves him (owner,
        # 2026-10-09: *"fix the cutback speed"*). It was scored as a man who held his line through the jab and then made
        # a planted cut -- but the jab really carries him ~2 yd/s sideways the wrong way, and the cutback has to cancel
        # that before it goes anywhere, so every juke looked better in the plan than it ran and he threw it with too
        # little room: the man he faked reached him mid-turn in every drill rep. Now the jab is run out on his own legs
        # (`value.path` at the fake heading), and the real line is scored from its end -- unplanted, as the cutback
        # runs -- against the defenders where the jab leaves them, with the yards the jab itself gained added back.
        top, topFake = None, None
        for h in linesInView(a, CARRY_HEADINGS):
            off = _wrap(math.radians(h - cur))
            if abs(sp * math.sin(off)) < JUKE_LATERAL_MIN:
                continue                                    # a juke's real cut carries him sideways the other way
            side = -1.0 if off > 0.0 else 1.0               # the jab goes the other way
            fake = cur + side * bend
            jp = V.path(dataclasses.replace(me, reaction=0.0), fake, seconds=jab)
            (u1, jx1, jy1), (u2, jx2, jy2) = jp[-2], jp[-1]
            jvx, jvy = (jx2 - jx1) / (u2 - u1), (jy2 - jy1) / (u2 - u1)
            jsp = math.hypot(jvx, jvy) or 1e-9
            meCut = dataclasses.replace(me, x=jx2, y=jy2, vx=jvx, vy=jvy, reaction=0.0,
                                        fx=None if me.fx is None else jvx / jsp, fy=None if me.fy is None else jvy / jsp)
            # ⚠️ A FOOLED MAN COMMITS TO A CUT, NOT TO A LEAN (owner, 2026-10-09: *"it should be a cut that will buy more
            # space if it works"*). Scored as a man following the jab's lean -- 13-24 deg off the runner's line -- the
            # fooled defender barely went the wrong way, and every juke the runner weighed in the juke drill scored
            # worse than his plain line (4 yards against 20). A reader commits to a SIDE (the Tackle skill's
            # `_readAndCommit`): he goes to cut off the runner's cut that way. So the fooled man runs, through the jab,
            # at the runner's mirrored cut -- the real one, the other way -- and only then owes a reaction to the real
            # line. That is the space a juke buys.
            mirror = math.radians(cur - math.degrees(off))
            px = a.x + sp * math.cos(mirror) * best.meetSeconds
            py = a.y + sp * math.sin(mirror) * best.meetSeconds
            toward = math.degrees(math.atan2(py - d.y, px - d.x))
            pts = V.path(dataclasses.replace(d, reaction=0.0), toward, seconds=jab)
            (t1, x1, y1), (t2, x2, y2) = pts[-2], pts[-1]
            # everyone where the jab leaves them: the fooled man on his way to the wrong cut, owing a whole reaction
            # to the real one from here; the rest carried on as they were going
            fooled = [dataclasses.replace(o, x=o.x + o.vx * jab, y=o.y + o.vy * jab,
                                          reaction=max(0.0, o.reaction - jab)) for o in defs]
            fooled[k] = dataclasses.replace(d, x=x2, y=y2, vx=(x2 - x1) / (t2 - t1), vy=(y2 - y1) / (t2 - t1),
                                            reaction=d.reaction)
            ln = V.lineValue(meCut, h, fooled, fld, reaches, obstacles=obstacles, bodies=self.bodies)
            ln = dataclasses.replace(ln, yards=ln.yards + (jx2 - me.x),
                                     meetSeconds=None if ln.meetSeconds is None else ln.meetSeconds + jab)
            if top is None or ln.yards > top.yards:
                top, topFake = ln, fake
        # what he weighed, for the viewer and the measurements: the juke's best line against the bar it had to clear
        self.lastJuke = (pic.clock, None if top is None else top.yards, baseline + jukeMargin(a),
                         None if top is None else top.heading, None if top is None else top.ends)
        if top is None or top.yards <= baseline + jukeMargin(a):
            return None
        return {'fake': topFake, 'until': pic.clock + jab, 'line': top, 'on': self.slots[k]}

    def target(self, a, pic, at):
        out = self._target(a, pic, at)
        self._setUp(a, pic)
        return out

    def _setUp(self, a, pic):
        """With a live man in front of him, no faster than the speed he can still cut at (`SETUP_CUT_DEGREES`)."""
        cap = self._setUpCap(a, pic)
        if cap is not None:
            a.chosenSpeed = cap if a.chosenSpeed is None else min(a.chosenSpeed, cap)

    def _setUpCap(self, a, pic):
        """The speed he holds with a live man in front of him, or None."""
        return setUpCap(a, pic, a.agility, a.push)

    def _target(self, a, pic, at):
        a.turnGrip = None                                   # a full turn unless this read chooses a bend
        if self.juke is not None:
            if pic.clock < self.juke['until']:
                return self._jab(a)                         # selling it
            line, self.juke = self.juke['line'], None
            self.track = []
            self.hole = None
            self.heading, self.worth, self.since = line.heading, line.yards, pic.clock
            # ⚠️ THE CUTBACK IS PART OF THE MOVE: he holds it until he is round onto it (owner, 2026-10-09: the drill jukes
            # looked like a plain cut, no fake and no cut back). Re-reading as usual the moment the jab ended, he was
            # already moving the fake way, the fake side's line scored better, and he took it -- the jab became a cut
            # toward the fake and the cutback never happened (tackle drill 12: leaning to +16, real cut -50, ran on to
            # +50). Committed to the real line until his course is within `CUTBACK_DONE_DEGREES` of it.
            self.cutback = line.heading
        if self.cutback is not None:
            h = math.radians(self.cutback)
            sp = math.hypot(a.vxs, a.vys)
            turn = abs(_wrap(h - math.atan2(a.vys, a.vxs))) if sp > 0.5 else 0.0
            if turn > math.radians(CUTBACK_DONE_DEGREES):
                # ⚠️ THE CUTBACK IS NOT PLANTED (owner, 2026-10-09: *"fix the cutback speed"*). It braked for a planted cut
                # -- down to the speed that turns him in `CUT_TURN_SECONDS` -- which spent half his grip shedding speed
                # instead of reversing his sideways motion: 7.75 -> 6.44 yd/s with the lateral coming back at ~5 yd/s2,
                # and the man he faked reached him mid-turn. The tracking's juke keeps its speed and puts the grip into
                # the reversal: lateral back at p50 5.9 yd/s2 (p25 5.4, p75 6.6) while speed along his line holds at 5.7
                # through it and eases to ~4.8 after (`bdb_juke.py`, the move frame by frame) -- what his whole grip
                # sideways gives at speed, nothing spent braking.
                # ⚠️ AND AIMING AT THE REAL LINE BRAKES HIM ANYWAY: the velocity it asks for points 30-40 deg off the
                # way he is going, so its share along his course is LESS than his speed and the difference is braking
                # (measured: 7.5 -> 7.0 yd/s and the lateral back at only ~5 yd/s2 with the plant gone). He aims instead
                # just far enough round that his top speed along his course still covers his speed -- the change asked of
                # his feet is then sideways, and his whole grip goes into it.
                a.chosenSpeed = None
                cur = math.atan2(a.vys, a.vxs)
                side = 1.0 if _wrap(h - cur) > 0.0 else -1.0
                top = a.topSpeed if self.pace is None else min(a.topSpeed, self.pace)
                lean = math.acos(min(1.0, sp / top)) if top > sp else 0.0
                aim = cur + side * min(turn, max(math.radians(CUTBACK_MIN_AIM_DEGREES), lean))
                return (a.x + AIM_YARDS * math.cos(aim), a.y + AIM_YARDS * math.sin(aim))
            self.cutback = None                             # round onto it: he reads again from here
        me = FS.moverOf(a, pic, reaction=0.0)               # he is deciding now: no reaction to hold through
        cap = self._setUpCap(a, pic) if SETUP_IN_PLAN else None
        if cap is not None:
            me = dataclasses.replace(me, top=min(me.top, cap))      # the speed he will run it at (`SETUP_IN_PLAN`)
        defs, reaches, obstacles = self._defenders(pic)
        fld = V.Field(goalX=self.goalX, halfWidth=self.halfWidth)
        fresh = [dataclasses.replace(d, reaction=owedReaction(d.reaction)) for d in defs]
        best, self.lines = V.expectedYards(me, fresh, fld, headings=linesInView(a, CARRY_HEADINGS), reaches=reaches,
                                           obstacles=obstacles, plant=CUT_TURN_SECONDS, bodies=self.bodies,
                                           approach=self.approach)
        if self.track and (self.trackUntilX is None or a.x < self.trackUntilX):
            while len(self.track) > 1 and (a.x - self.track[0][0]) ** 2 + (a.y - self.track[0][1]) ** 2 < 1.0:
                self.track.pop(0)                           # reached that waypoint: on to the next
            call = V.trackValue(me, self.track, fresh, fld, reaches, obstacles=obstacles, plant=CUT_TURN_SECONDS,
                                bodies=self.bodies, approach=self.approach)
            self.callWorth = call.yards
            if best.yards <= call.yards + callMargin(a):
                a.chosenSpeed = None
                return self.track[0]                        # the call is still as good as anything he sees
            self.track = []                                 # off the call: he reads from here
            self.leftCall = pic.clock
            self._take(a, best, pic.clock, obstacles)
        if self.heading is None:
            self._take(a, best, pic.clock, obstacles)
        else:
            # ⚠️ A DEFENDER OWES A REACTION ONLY TO WHAT HE HAS NOT SEEN. The line he is already on has been in front of
            # them since he took it, so what they still owe on it is what is left of their reaction since then -- a new
            # line costs them all of it. Charged in full on every read, his own line looked clear to a defender who had
            # been pursuing it for a quarter of a second and dived on him a step later (the Drill Room, head-on at 8).
            seen = max(0.0, pic.clock - self.since)
            onIt = [dataclasses.replace(d, reaction=owedReaction(d.reaction, seen)) for d in defs]
            if self.hole is not None:
                hx, hy = self.hole
                h0 = math.radians(self.heading)
                if (hx - a.x) * math.cos(h0) + (hy - a.y) * math.sin(h0) < 0.5:
                    self.hole = None                        # through it: on along his line
            if self.hole is not None:
                cur = V.trackValue(me, [self.hole], onIt, fld, reaches, obstacles=obstacles, then=self.heading,
                                   plant=CUT_TURN_SECONDS, bodies=self.bodies, approach=self.approach)
            else:
                cur = V.lineValue(me, self.heading, onIt, fld, reaches, obstacles=obstacles, plant=CUT_TURN_SECONDS,
                                  bodies=self.bodies, approach=self.approach)
            if best.yards > cur.yards + CARRY_SWITCH_YARDS:
                self._take(a, best, pic.clock, obstacles)
            else:
                self.worth = cur.yards
        if not (self.track and (self.trackUntilX is None or a.x < self.trackUntilX)):
            j = self._considerJuke(a, pic, me, defs, reaches, obstacles, fld, best, max(best.yards, self.worth or 0.0))
            if j is not None:
                self.juke = j
                self.jukes.append((pic.clock, j['on']))
                real = getattr(pic, 'field', None)
                if real is not None:
                    real.moveLog = getattr(real, 'moveLog', []) + [(a.slot, j['on'], 'juke')]
                return self._jab(a)
        h = math.radians(self.heading)
        if self.hole is not None:
            h = math.atan2(self.hole[1] - a.y, self.hole[0] - a.x)     # at the hole, whatever the step did to him
        # the cut: how far his line is off the way he is going, and so how fast he can take it
        sp = math.hypot(a.vxs, a.vys)
        turn = abs(_wrap(h - math.atan2(a.vys, a.vxs))) if sp > 0.5 else 0.0
        if CARRY_BENDS and turn > 1e-3:
            # the gentlest turn that has him on his line before a defender could have hands on him on his course
            course = math.degrees(math.atan2(a.vys, a.vxs))
            held = V.lineValue(me, course, fresh, fld, reaches, obstacles=obstacles, bodies=self.bodies,
                               approach=self.approach)
            time = held.meetSeconds if held.meetSeconds is not None else V.PATH_SECONDS
            need = sp * turn / max(1e-3, time)                 # sideways acceleration: speed x turn rate
            if need < FS.gripAt(a.agility, sp) * max(0.05, min(1.0, a.push)):
                a.turnGrip = need
                a.chosenSpeed = None
                if self.hole is not None:
                    return self.hole
                return (a.x + AIM_YARDS * math.cos(h), a.y + AIM_YARDS * math.sin(h))
        if turn > 1e-3:
            plant = FS.gripAt(a.agility, sp) * max(0.05, min(1.0, a.push)) * CUT_TURN_SECONDS / turn
            a.chosenSpeed = plant if plant < sp else None
        else:
            a.chosenSpeed = None
        if self.hole is not None:
            return self.hole
        return (a.x + AIM_YARDS * math.cos(h), a.y + AIM_YARDS * math.sin(h))

    def facing(self, a, field, at):
        return None

    def look(self, a, field, at):
        """⚠️ HIS EYES GO UPFIELD (2026-10-14, the yards after the catch). With no look of his own a receiver who had just
        caught the ball was still looking back at where it came from, so the lines he could weigh were the ones beside
        him: a third of first looks after the catch saw ONE lane, and he ran sideways (10+ yards after the catch 18% ->
        6%). A man with the ball looks where he is going, as far as his neck turns (`HEAD_TURN_DEGREES`)."""
        return (1.0, 0.0)

    def arrive(self, a, field):
        return False

    def intent(self, a, field):
        if self.juke is not None:
            return 'juking'
        if self.cutback is not None:
            return 'cutting back'
        if self.track and (self.trackUntilX is None or a.x < self.trackUntilX):
            return 'running the call'
        if self.heading is None:
            return 'reading'
        return 'cutting' if a.chosenSpeed is not None else 'running his line'


# ── Tackle ────────────────────────────────────────────────────────────────────────────────────────────────────────
TACKLE_CLOSE_YARDS = 3.0                     # inside this he goes to the man himself
AIM_SECONDS_AHEAD = 1.0                      # ready: he aims where his mirroring course puts him in this long
# ⚠️ RUNNING A MAN DOWN, HE ARRIVES AT A SPEED HE CAN TURN ONTO HIM WITH (owner, 2026-10-09: *"in these sideline pursuit
# drills 2 and 4, the defender completely overshoots the runner, gets in front of them and never touches them"*). From
# behind and inside a back on a 5.5 yd/s pace, the chaser came up at 9.6 aimed at the soonest point his body could meet
# the man's course -- AHEAD of him, at that speed -- drew level 1.2 yd off, could not turn in on his grip, and ran on in
# front of him while the back stepped out. Nothing held his speed: the breakdown is for a man coming AT him
# (`_capClosing`). The NFL's pursuers are barely faster than the man at the end: from behind, a second before contact
# 5.9 against 5.6 yd/s, and 6.4 against 5.5 at it (`bdb_contact_break_factors.py`). So when the runner is not coming at
# him he holds to the runner's speed plus what his grip can shed over the gap left before his body is on the man -- the
# braking law the engine already uses to stop on a spot, taken relative to the runner. Loose far off, it binds at the end.
PURSUIT_ARRIVES = True
# ⚠️ FACE TO FACE, A DEFENDER READS THE RUNNER AND COMMITS -- THE GOALKEEPER (owner, 2026-10-09: *"defenders probably
# expect the runner will cut one way or the other. its like in soccer with penalty shots ... the keeper has to be ready
# to move either direction and is reading the runner on which way to commit to"*; *"a runners agility decides how well
# it can sell the fake"*). Out in space he takes the line that leaves the runner's best answer least (the lookahead
# below) -- which covers both sides, so nothing fooled it. A mirror (follow the runner a reaction late) was tried next and
# never engaged: a closing defender was inside three yards by his first decision. Now, with the runner coming at him
# within `READ_YARDS`:
#   * READY: he breaks down and closes on where the runner IS -- not leading him to a side;
#   * THE MOMENT: he commits when the meeting is within his reaction plus a cut's time -- not before;
#   * READ: then the cue is the runner's lateral motion across the line between them, as he sees it (his instinct is
#     the error in that, `field_state.readError`), clear at `READ_CUE` yd/s -- where the tracking calls a man balanced
#     -- scaled by his discipline from half that (jumpy) to half again (patient); with no clear cue he commits to his
#     PRIOR -- the side the runner's best line goes, by the runner's own value, as he sees him;
#   * COMMITTED: he goes to intercept the runner's best line on that side, and may change sides only on a later read,
#     his momentum already going the wrong way.
# A juke is a false cue: the jab's lateral speed (the runner's grip, so his AGILITY sells it) clears the defender's
# threshold and he commits the wrong way. MEASURED (BDB 2021, `bdb_commit.py`, four weeks): from ready, defenders commit
# at a median 3.8 yd from the runner (p25 2.6, p75 5.1), 0.7 s before they meet, and to the wrong side 16% of the time
# -- 26% when they commit only 2-3 yd away. `READ_YARDS` is that measurement's window.
READ_YARDS = 8.0
READ_CUE = 1.0                   # yd/s across: the tracking's "ready" (`bdb_commit.READY_SPEED`)
GUESS_WITHOUT_CUE = False        # with no cue he stays ready rather than guessing a side (`_readAndCommit`)
# ⚠️ COMMITTED, HE PICKS HIS SPOT AT THE SPEED HE WILL RUN TO IT (2026-10-10, the runner's cut). His cut-off point was the
# soonest he could reach the runner's line flat out -- forward, toward the runner -- and then his breakdown held his
# speed toward the runner to square speed (`_capClosing`), so nearly all of that heading was capped: he moved at 2.9
# yd/s to a spot that needed 7.8 and never got there. A runner cutting 45 deg away 0.6-1.1 s out was tackled 16% of
# the time (30 deg: 36%; his own line 76%), the defender reaching within a yard under a quarter of the time -- where the
# NFL's lone head-on defender still reaches a runner who cuts 15-30 deg away 66% of the time and 30-45 deg 53%
# (`bdb_headon_cut.py`). The same mismatch the runner had (`SETUP_IN_PLAN`): he now picks the soonest point he reaches
# running it as he will, flat out across and at his breakdown toward the man. The runner is coming to him, so that point
# is further along the runner's line and more to his side, and the speed goes across -- what the NFL's committed
# defenders do: forward ~2.0 yd/s, across 2.7-3.1 (`bdb_commit.py`).
COMMIT_AT_CAP = os.environ.get('FLOOS_COMMIT_AT_CAP', '1') not in ('0', 'False')
# ⚠️ HE AIMS AT THE RUNNER AS THE RUNNER CAN RUN, NOT AT THE SPEED HE HAPPENS TO HAVE (2026-10-10, side tackles). Both
# the committed cut-off and the last-yards intercept forecast the runner on his CURRENT velocity -- and a runner holding
# his set-up speed with a man in front of him opens up the moment that man is beside him (`Carry._setUp`): traced, 4.6 ->
# 6.0 yd/s across the meeting, the defender's body forecast to arrive in 0.16 s and never arriving, and a hand on an
# ankle from behind torn off. He now aims along the runner's line with the runner's own legs (`value.path`: his launch
# up to his top), the forecast's "where he CAN be" -- the same physics every other read in the skill uses.
AIM_AT_RUNNER_LAUNCH = os.environ.get('FLOOS_AIM_RUNNER_LAUNCH', '1') not in ('0', 'False')


def setUpCap(car, pic, agility, push):
    """The speed a carrier holds with a live man in front of him (`Carry._setUp`), or None -- one definition, read by the
    runner himself and by the defenders forecasting him (`TACKLE_FORECASTS_SETUP`)."""
    if not SETUP_ENABLED:
        return None
    sp = math.hypot(car.vxs, car.vys)
    if sp < 0.5:
        return None
    ex, ey = car.vxs / sp, car.vys / sp
    front = False
    for d in pic.side(FS.DEFENSE):
        if pic.rating(d.slot, 'dummy', 0.0) > 0.5 or getattr(d, 'engagedWith', None):
            continue                                        # the live defenders, as this picture sees them
        dx, dy = d.x - car.x, d.y - car.y
        dd = math.hypot(dx, dy)
        if 1e-6 < dd <= SETUP_YARDS and (dx * ex + dy * ey) / dd >= SETUP_FRONT_COS:
            front = True
            break
    if not front:
        return None
    g = FS.gripAt(agility, sp) * max(0.05, min(1.0, push))
    cut = g * CUT_TURN_SECONDS / math.radians(SETUP_CUT_DEGREES)
    return max(cut, sp) if SETUP_HOLDS else cut


# ⚠️ A DEFENDER FORECASTS THE RUNNER AS THE RUNNER RUNS: HOLDING HIS SPEED WHILE A MAN IS IN FRONT OF HIM (owner, 2026-10-11,
# the NFL Film: *"the way the rest of the defense tries to approach the runner is strange, it looks like they completely
# overshoot the runner and end up sort of orbiting the runner"*; *"if the rest of the defenders approached properly then
# the gain would have been less"*). The launch forecast (`AIM_AT_RUNNER_LAUNCH`) answered a lone defender at the meeting
# -- the runner opens up the moment the man in front of him is beside him -- but it read every runner as about to
# sprint, while the runner's own set-up rule holds his speed as long as ANY man is in front of him (`setUpCap`). Pair #3
# (2018090900 / 1260): a defender was always in front, so the runner held 5.0-5.2 yd/s for 4.8 s (top 10.3), while
# every pursuer led him as if he were sprinting -- aim points 20-30 yd off him, through the spot he never reached, then
# a loop back -- and he gained 21.3 yd where the NFL's gained 4.2. Now the forecast caps him at the speed he will
# hold; with nobody in front of him he is forecast on his own legs as before. The carrier's push is not something a
# defender can see, so he reads it at the safe share every carrier's grip is drawn against (`BALANCE_SAFE_SHARE`).
TACKLE_FORECASTS_SETUP = os.environ.get('FLOOS_TACKLE_FORECASTS_SETUP', '1') not in ('0', 'False')


def runnerMover(car, pic):
    """The carrier as a defender forecasts him: his body, at the speed he will hold with a man in front of him."""
    cm = FS.moverOf(car, pic)
    if TACKLE_FORECASTS_SETUP:
        cap = setUpCap(car, pic, pic.rating(car.slot, 'agility', 80.0), FS.BALANCE_SAFE_SHARE)
        if cap is not None:
            cm = dataclasses.replace(cm, top=min(cm.top, cap))
    return cm


def runnerAlong(cm, heading, cx, cy, vx, vy, seconds=V.PATH_SECONDS):
    """Where the runner is `tt` seconds on, along `heading` (degrees): on his own legs (`AIM_AT_RUNNER_LAUNCH`), or at
    the velocity (vx, vy)."""
    if not AIM_AT_RUNNER_LAUNCH or math.hypot(vx, vy) < 0.5:
        return lambda tt: (cx + vx * tt, cy + vy * tt)       # standing, he has no line to open up along
    pts = V.path(dataclasses.replace(cm, x=cx, y=cy, reaction=0.0), heading, seconds=seconds)

    def at(tt):
        if tt <= 0.0:
            return pts[0][1], pts[0][2]
        for (t1, x1, y1), (t2, x2, y2) in zip(pts, pts[1:]):
            if tt <= t2:
                f = (tt - t1) / max(1e-9, t2 - t1)
                return x1 + (x2 - x1) * f, y1 + (y2 - y1) * f
        (t1, x1, y1), (t2, x2, y2) = pts[-2], pts[-1]
        f = (tt - t2) / max(1e-9, t2 - t1)
        return x2 + (x2 - x1) * f, y2 + (y2 - y1) * f
    return at


def readCue(a) -> float:
    """How clear the runner's lateral motion must be before he commits to it: his discipline, half to one and a half."""
    t = max(0.0, min(1.0, (float(getattr(a, 'discipline', 80.0)) - 60.0) / 40.0))
    return READ_CUE * (0.5 + t)
# ⚠️ BREAK DOWN TO THE SPEED AT WHICH HE CAN TURN SQUARE IN THE TIME THE CARRIER CAN CUT: `grip x CUT_TURN_SECONDS /
# (pi/2)` -- the planted-cut rule, read from the other side of the ball. With a grip of 8 that is ~3.1 yd/s, and the
# tracking measured real head-on tacklers arriving at 3.2 (BDB 2021, `bdb_tackle.py`; the sim's flew in at 6.1). A
# check on the rule, not the number it was fitted to.
TACKLE_SQUARE_RADIANS = math.pi / 2.0
PURSUIT_IN_BOUNDS = os.environ.get('FLOOS_PURSUIT_IN_BOUNDS', '1') not in ('0', 'False')   # (`Tackle._lane`)
PURSUIT_SIDELINE_ROOM = 1.0      # yards inside the boundary a pursuer's point stays
PURSUIT_LANES = os.environ.get('FLOOS_PURSUIT_LANES', '1') not in ('0', 'False')
PURSUIT_WAKE = float(os.environ.get('FLOOS_PURSUIT_WAKE', '3.0'))     # a teammate this close and nearer the runner...
PURSUIT_SPREAD = float(os.environ.get('FLOOS_PURSUIT_SPREAD', '2.0'))  # ...puts him in a lane this much wider each
# ⚠️ THE BREAKDOWN LIMITS HOW FAST HE CLOSES, NOT HOW FAST HE GETS ACROSS (owner, 2026-10-09: start on the defender --
# plain cuts beat him two in three in the juke drill). Capped at square speed in TOTAL, he could not go across with a
# runner angling away at 3-4 yd/s and was left behind him. The tracking (`bdb_leverage.py`, BDB 2021, four weeks, a
# defender in front within 8 yd): his speed ACROSS follows the runner's -- p50 0.4 against a runner going across at
# 0-1 yd/s, 2.2-2.8 at 3-4, 4.0-4.9 at 5+ -- while his CLOSING speed stays at 0.5-3 yd/s whatever the runner does, so his
# total climbs 2.8 -> 5.8. The breakdown is about not overrunning a cut, which is the speed AT him. So it caps the
# component of his course toward the runner (`_capClosing`), and the across part is free.
TACKLE_HEAD_ON_COS = 0.5                     # the carrier is coming at him: his travel within 60 deg of the tackler
TACKLE_FRESH_CATCH_UPFIELD = os.environ.get('FLOOS_FRESH_UPFIELD', '1') not in ('0', 'False')   # (`TackleDice._target`)
TACKLE_FRESH_SPEED = 4.5                     # yd/s: slower than this a carrier is read by where he is going, not his drift
SIDE_HEADINGS = tuple(range(-90, 91, 15))    # the runner's lines he weighs when guessing a side (value's own spread)
PURSUIT_HORIZON = 6.0                        # how far down the carrier's course he looks for the pursuit point
PURSUIT_STEP = 0.1
# the step `forecast.interceptTime` walks the carrier's course in (it narrows the meeting down by halving after)
TACKLE_INTERCEPT_STEP = float(__import__('os').environ.get('FLOOS_INTERCEPT_STEP', '0.1'))


def pursuitPoint(me, cx, cy, vx, vy, reach, halfWidth=FS.FIELD_HALF_WIDTH):
    """Where a man who cannot catch the carrier runs: the point on his course he would be least late to.

    ⚠️ A BEATEN DEFENDER CHASES (owner, 2026-10-08: *"if a defender gets beat, they just seem to run off"*). Once the
    carrier is past him every line leaves the carrier the same yards, and the tie sent him off the end of the list at a
    wide angle from the ball. The NFL's passed defenders keep after it -- losing ~1.2 yd/s on the carrier but back
    within a yard of him before the whistle 52% of the time (BDB 2021, `bdb_repursuit.py`) -- because a carrier who
    cuts, slows or is turned gives the chaser the ground back. So he runs at the point on the carrier's course where
    his arrival trails the carrier's by least: the angle that closes the most if anything slows the man down."""
    best = None
    t = PURSUIT_STEP
    while t <= PURSUIT_HORIZON + 1e-9:
        px, py = cx + vx * t, cy + vy * t
        if abs(py) >= halfWidth:
            py = math.copysign(halfWidth - 0.5, py)     # he goes out there: be at the sideline
        late = F.reachTime(me, px, py, within=reach) - t
        if best is None or late < best[0]:
            best = (late, px, py)
        t += PURSUIT_STEP
    return best[1], best[2]


def _meetOnPath(cpath, dpath, reach, x0, fld):
    """Where a carrier running `cpath` first comes within `reach` of a tackler running `dpath`, as value's yards."""
    for (t, cx, cy), (_t2, dx, dy) in zip(cpath, dpath):
        if cx >= fld.goalX:
            return fld.goalX - x0
        if abs(cy) >= fld.halfWidth:
            return cx - x0
        if math.hypot(cx - dx, cy - dy) <= reach:
            return cx - x0 + V.AFTER_CONTACT_YARDS
    return cpath[-1][1] - x0


class Tackle(FS.Objective):
    """Get his body on the carrier, and arrive able to turn.

    Every reaction time. Face to face with a carrier coming at him (`READ_YARDS`), he breaks down (`Actor.chosenSpeed`),
    reads him and commits to a side (`_readAndCommit`). Otherwise -- and inside `TACKLE_CLOSE_YARDS` whatever the angle --
    he goes to the soonest point his body can meet the carrier running his line as he can (`runnerAlong`), and runs him
    down if there is none. Running a man down, he arrives at a speed he can turn onto him with (`_capArrival`). The
    engine's contest decides the tackle or the dive."""

    def __init__(self, goalX: float = 110.0, halfWidth: float = None):
        self.goalX = goalX
        self.halfWidth = FS.FIELD_HALF_WIDTH if halfWidth is None else halfWidth
        self.heading = None
        self.chasing = False         # no line of his changes what the carrier gets: he is running him down
        self.side = None             # face to face: the side he has committed to (+1 / -1 across), None while ready
        self.committedAt = None      # play clock when he committed
        self.reading = False         # face to face with a runner coming at him (`READ_YARDS`)
        self.closeCap = None         # coming at him: the most he may close at (his breakdown), None to run free

    def _readAndCommit(self, a, pic, car, d, reach):
        """Face to face: ready, read, commit (`READ_YARDS`). Returns where he goes."""
        self.heading, self.chasing, self.reading = None, False, True
        cx, cy = car.x, car.y
        ux, uy = (cx - a.x) / max(1e-6, d), (cy - a.y) / max(1e-6, d)   # from him to the runner
        nx, ny = -uy, ux                                                  # across
        cue = car.vxs * nx + car.vys * ny                                 # the runner's lateral motion, as he sees it
        closing = (a.vxs - car.vxs) * ux + (a.vys - car.vys) * uy
        meet = (d - reach) / closing if closing > 0.1 else 99.0
        react = float(getattr(a, 'reaction', 0.3))
        # ⚠️ HE WAITS FOR THE MOMENT, THEN READS. Committing on the first clear cue, the sim's defender went at a median
        # 7.3 yd and was wrong 3 times in 7 -- a runner drifts across early while he picks his line -- where the NFL's
        # commit at 3.8 yd, 0.7 s before they meet, wrong 16% (`bdb_commit.py`). So he holds until the meeting is within
        # his reaction plus a cut's time, and there goes with the cue if it is clear, his prior if not; after that a
        # clear cue the other way can still turn him, his momentum already committed.
        if meet <= react + CUT_TURN_SECONDS:
            if abs(cue) >= readCue(a):
                side = 1 if cue > 0 else -1
                if self.side != side:
                    self.side, self.committedAt = side, pic.clock  # a clear cue: he goes with it
            elif self.side is None and GUESS_WITHOUT_CUE:
                self.side, self.committedAt = self._priorSide(a, pic, car, nx, ny), pic.clock   # no cue: his guess
            # ⚠️ NO CUE, NO COMMIT (2026-10-09, getting a hand on him). With no lateral motion to read he committed to his
            # PRIOR -- the side of the runner's best line by the runner's own value -- and a runner who reads the man in
            # front of him simply took the other side: head on at five yards he guessed the field side at the first look,
            # the back went to the sideline, and the defender dived from 2.3 yd and missed. A keeper goes either way and
            # commits on the shooter's cue (owner: *"the keeper has to be ready to move either direction and is reading the
            # runner on which way to commit to"*); the NFL's committed defenders are wrong 16% (`bdb_commit.py`), which a
            # coin flip against a reading runner is not. Without a cue he stays READY -- mirroring, closing at his
            # breakdown -- and inside `TACKLE_CLOSE_YARDS` the intercept to the body takes over. A jab is still a cue.
        sp = math.hypot(a.vxs, a.vys)
        g = FS.gripAt(a.agility, sp) * max(0.05, min(1.0, a.push))
        square = g * CUT_TURN_SECONDS / TACKLE_SQUARE_RADIANS
        if self.side is None:
            # ⚠️ READY, HE MIRRORS: closing at his breakdown speed and going across with the runner as he sees him go
            # (the tracking: across p50 0.4 / 2.2-2.8 / 4.0-4.9 against a runner going across at 0-1 / 3-4 / 5+ yd/s,
            # `bdb_leverage.py`). Aimed at where the runner IS, he went across only as fast as the bearing turned, and a
            # runner angling away left him behind before the moment to commit came.
            self.closeCap = square
            vx, vy = ux * square + nx * cue, uy * square + ny * cue
            return (a.x + vx * AIM_SECONDS_AHEAD, a.y + vy * AIM_SECONDS_AHEAD)
        # ⚠️ COMMITTED, HE GETS ACROSS -- HE DOES NOT CHARGE. Driving flat out at the cut-off point he kept closing at
        # 4-5 yd/s, slid past behind the runner and reached with his hands (leverage ~0.2), and plain cuts beat him 8 of
        # 12 in the juke drill. The NFL's committed defenders come forward at a median 2.0 yd/s and go ACROSS at 2.7-3.1
        # (`bdb_commit.py`): the runner can still cut back, so he stays where he can turn with him -- square speed, the
        # same rule as his breakdown -- and with his cut-off point to the side, that speed goes across. Meeting from
        # behind is rare there (13%) and mostly fails (27% made).
        self.closeCap = square
        # committed: intercept the runner's best line on that side
        line = self._bestLineOnSide(a, pic, car, nx, ny, self.side, reach)
        sp = max(0.5, math.hypot(car.vxs, car.vys))
        h = math.radians(line)
        vx, vy = sp * math.cos(h), sp * math.sin(h)
        me = FS.moverOf(a, pic, reaction=0.0)
        at = runnerAlong(runnerMover(car, pic), line, cx, cy, vx, vy)
        t = None
        if COMMIT_AT_CAP:
            t = self._interceptAtCap(me, a.x, a.y, at, square, ux, uy)
        if t is None:
            t = F.interceptTime(me, at, within=2.0 * FS.BODY_RADIUS, horizon=2.0, step=TACKLE_INTERCEPT_STEP)
        t = 0.5 if t is None else t
        return at(t)

    def _interceptAtCap(self, me, ax, ay, at, cap, ux, uy, horizon=2.0, step=0.05):
        """The soonest moment his body can be on the runner's line running to it as he will: his speed toward the man held
        to `cap` the way `_capClosing` holds it (`cap / cos` of his heading off the bearing to the man), flat out across."""
        tt = 0.0
        while tt <= horizon + 1e-9:
            px, py = at(tt)
            dx, dy = px - ax, py - ay
            dn = math.hypot(dx, dy)
            c = (dx * ux + dy * uy) / dn if dn > 1e-6 else 1.0
            top = me.top if c <= cap / max(cap, me.top) else min(me.top, cap / c)
            if F.reachTime(dataclasses.replace(me, top=top), px, py, 2.0 * FS.BODY_RADIUS) <= tt:
                return tt
            tt += step
        return None

    def _sideLines(self, a, pic, car, nx, ny, side):
        cm = FS.moverOf(car, pic)
        out = []
        for h in SIDE_HEADINGS:
            r = math.radians(h)
            if (math.cos(r) * nx + math.sin(r) * ny) * side > 0.0:
                out.append(h)
        return cm, out

    def _bestLineOnSide(self, a, pic, car, nx, ny, side, reach):
        cm, heads = self._sideLines(a, pic, car, nx, ny, side)
        if not heads:
            return math.degrees(math.atan2(car.vys, car.vxs))
        fld = V.Field(goalX=self.goalX, halfWidth=self.halfWidth)
        best, _ = V.expectedYards(dataclasses.replace(cm, reaction=0.0), [FS.moverOf(a, pic)], fld,
                                  headings=heads, reaches=[reach])
        return best.heading

    def _priorSide(self, a, pic, car, nx, ny):
        """His guess with no cue: the side the runner's best line goes, by the runner's own value as he sees him."""
        reach = 2.0 * FS.BODY_RADIUS + FS.armsOf(getattr(a, 'reach', 80.0))
        fld = V.Field(goalX=self.goalX, halfWidth=self.halfWidth)
        cm = dataclasses.replace(FS.moverOf(car, pic), reaction=0.0)
        best, _ = V.expectedYards(cm, [FS.moverOf(a, pic)], fld, headings=SIDE_HEADINGS, reaches=[reach])
        r = math.radians(best.heading)
        return 1 if (math.cos(r) * nx + math.sin(r) * ny) >= 0.0 else -1

    def target(self, a, pic, at):
        self.closeCap = None
        out = self._target(a, pic, at)
        car = pic.carrier()
        if out is not None and car is not None:
            out = self._lane(a, pic, car, out)
            self._capClosing(a, out, car)
            if self.closeCap is None:
                self._capArrival(a, car)
        return out

    def _lane(self, a, pic, car, out):
        """Where he goes, with his teammates and the field in it.

        ⚠️ PURSUIT IS A UNIT (owner, 2026-10-15, seed 20261055: *"the kicking team has 4 players all grouped up together
        going after the returner, which makes it easy for the returner to make one move and outmaneuver all of them"*).
        Each man aimed at the same lead on the runner, so a pack ran one line. Ranked by how near the runner they are,
        the nearest attacks him; a man running in a teammate's wake (`PURSUIT_WAKE`) takes a lane instead -- inside
        shoulder, outside shoulder, alternately and wider each -- so one cut does not beat them all.
        ⚠️ AND NEVER OFF THE FIELD (seed 20261045: *"multiple players overshoot and just run straight out of bounds
        directly in front of the ball carrier"*): his lead on a runner going up the sideline lay past it, and four of
        the coverage ran out of bounds in front of him. His point stays `PURSUIT_SIDELINE_ROOM` inside the line, so
        against a man on the sideline he comes from inside and pins him to it."""
        real = getattr(pic, 'field', pic)
        x, y = out
        if PURSUIT_LANES:
            d = math.hypot(car.x - a.x, car.y - a.y)
            ahead = [m for m in real.side(a.side)
                     if m is not a and m.downFor <= 0.0 and not m.engagedWith and isinstance(FS.liveObjective(m), Tackle)
                     and math.hypot(car.x - m.x, car.y - m.y) < d]
            wake = [m for m in ahead if math.hypot(m.x - a.x, m.y - a.y) <= PURSUIT_WAKE]
            if wake:
                k = len(ahead)
                cs = math.hypot(car.vxs, car.vys)
                if cs > 0.5:
                    ux, uy = car.vxs / cs, car.vys / cs
                else:
                    ux, uy = (car.x - a.x) / max(1e-6, d), (car.y - a.y) / max(1e-6, d)
                nx, ny = -uy, ux                                  # across the runner's line
                inside = -1.0 if (car.y * ny) > 0.0 else 1.0      # toward the middle of the field
                side = inside if k % 2 == 1 else -inside
                off = PURSUIT_SPREAD * ((k + 1) // 2)
                x, y = x + nx * side * off, y + ny * side * off
        if PURSUIT_IN_BOUNDS:
            lo, hi = FS.sidelines(real)
            y = max(lo + PURSUIT_SIDELINE_ROOM, min(hi - PURSUIT_SIDELINE_ROOM, y))
        return (x, y)

    def _capArrival(self, a, car):
        """Running a man down, no faster than he can still come off by braking before his body reaches him: the
        runner's speed plus what his grip sheds over the gap left (`PURSUIT_ARRIVES`)."""
        if not PURSUIT_ARRIVES:
            return
        sp = math.hypot(a.vxs, a.vys)
        g = FS.gripAt(a.agility, sp) * max(0.05, min(1.0, a.push))
        gap = max(0.0, math.hypot(car.x - a.x, car.y - a.y) - 2.0 * FS.BODY_RADIUS)
        cap = math.hypot(car.vxs, car.vys) + math.sqrt(2.0 * g * gap)
        if cap < a.topSpeed:
            a.chosenSpeed = cap if a.chosenSpeed is None else min(a.chosenSpeed, cap)

    def _capClosing(self, a, out, car):
        """His speed toward the runner held to `closeCap` (`_capClosing` rule above): a course straight at him runs
        at the cap, a course across runs free."""
        if self.closeCap is None:
            a.chosenSpeed = None
            return
        tx, ty = out[0] - a.x, out[1] - a.y
        dx, dy = car.x - a.x, car.y - a.y
        tn, dn = math.hypot(tx, ty), math.hypot(dx, dy)
        c = (tx * dx + ty * dy) / (tn * dn) if tn > 1e-6 and dn > 1e-6 else 1.0
        a.chosenSpeed = self.closeCap / c if c > self.closeCap / max(self.closeCap, a.topSpeed) else None

    def _target(self, a, pic, at):
        car = pic.carrier()
        if car is None:
            return None
        cx, cy = car.x, car.y
        d = math.hypot(cx - a.x, cy - a.y)
        reach = 2.0 * FS.BODY_RADIUS + FS.armsOf(getattr(a, 'reach', 80.0))
        sp = math.hypot(a.vxs, a.vys)
        g = FS.gripAt(a.agility, sp) * max(0.05, min(1.0, a.push))
        # coming at him? then arrive able to turn square in the time a cut takes
        cs = math.hypot(car.vxs, car.vys)
        toMe = ((a.x - cx) * car.vxs + (a.y - cy) * car.vys) / max(1e-6, cs * d) if cs > 0.5 and d > 1e-6 else -1.0
        if toMe > TACKLE_HEAD_ON_COS:
            square = g * CUT_TURN_SECONDS / TACKLE_SQUARE_RADIANS
            # ⚠️ SET BY THE TIME HE HAS TO READ, NOT A YARD FROM CONTACT (2026-10-09). Broken down to arrive square a yard
            # short, he was still closing at 6-7 yd/s at the moment he committed, could not move across to the side he
            # read, and arrived beside and behind the runner reaching -- the hands-only leg grab the runner tore off at
            # 5 a second (the juke drill: plain cuts beat him 8 of 12). The NFL's defenders are nearly set when they
            # commit: a median 2.7 yd/s (p25 1.9, p75 3.6; `bdb_commit.py`). So he reaches square speed by the moment of
            # his read -- the distance the two of them close in his reaction plus a cut's time (`_readAndCommit`).
            react = float(getattr(a, 'reaction', 0.3))
            readAt = (cs + square) * (react + CUT_TURN_SECONDS) if d <= READ_YARDS + 2.0 else 1.0
            self.closeCap = math.sqrt(square * square + 2.0 * g * max(0.0, d - reach - readAt))
        if toMe > TACKLE_HEAD_ON_COS and d <= READ_YARDS:
            got = self._readAndCommit(a, pic, car, d, reach)
            if got is not None:
                return got
        else:
            self.reading, self.side = False, None
        if d <= TACKLE_CLOSE_YARDS:
            # ⚠️ THE LAST YARDS ARE AN INTERCEPTION, NOT A LEAD. Aimed a fixed 0.2 s ahead of him, a tackler two yards off
            # a carrier crossing at 8.5 yd/s ended up behind him (the Drill Room, 8 yd at 45 deg): go to the soonest point
            # on his course where hands can get on him (`forecast.interceptTime`), and only lead him if there is none.
            self.heading, self.chasing = None, False
            me = FS.moverOf(a, pic, reaction=0.0)
            # ⚠️ AT HIS BODY, NOT HIS FINGERTIPS (2026-10-09). Aimed to be within arm's reach, a chaser stopped gaining
            # right there -- the gap stopped closing, so he was left reaching for the ankles with his hands only
            # (`field_state.keepsClosing`, `legShare`). He runs through the man; reach is only where he CAN grab.
            at = runnerAlong(runnerMover(car, pic), math.degrees(math.atan2(car.vys, car.vxs)), cx, cy,
                             car.vxs, car.vys)
            t = F.interceptTime(me, at, within=2.0 * FS.BODY_RADIUS, horizon=2.0, step=TACKLE_INTERCEPT_STEP)
            if t is not None:
                return at(t)
            return at(0.4)
        # ⚠️ NO LOOK-AHEAD (owner, 2026-10-11: *"is it possible what we have is overkill and can be simplified?"*). Out
        # in space he used to try `TACKLE_HEADINGS` around the bearing, each scored by the carrier's best answer from
        # where both men would be at his next decision -- a search inside a search that was ~95% of a replay's cost with
        # every defender on the field. Judged on the replay scorecard (sampled, every defender on the field), going to
        # the soonest point his body meets the carrier did as well or better: within a yard head on / side / behind
        # 75 / 75 / 82% -> 69 / 79 / 84% (NFL 78 / 76 / 85), tackled by anyone 94 / 72 / 69 -> 93 / 70 / 67 (NFL 88 / 66 /
        # 66), yards after p50 5.1 / 3.9 / 2.5 -> 5.9 / 4.3 / 2.8 (NFL 5.6 / 5.4 / 3.6), group unchanged -- and the whole
        # sampled scorecard ran in 93 s. The carrier running his line as he can (`runnerAlong`); no point, he pursues.
        self.heading = None
        me = FS.moverOf(a, pic, reaction=0.0)
        at = runnerAlong(runnerMover(car, pic), math.degrees(math.atan2(car.vys, car.vxs)), cx, cy, car.vxs, car.vys)
        t = F.interceptTime(me, at, within=2.0 * FS.BODY_RADIUS, horizon=8.0, step=TACKLE_INTERCEPT_STEP)
        self.chasing = t is None
        if t is not None:
            return at(t)
        return pursuitPoint(me, cx, cy, car.vxs, car.vys, reach, halfWidth=self.halfWidth)

    def facing(self, a, field, at):
        return None

    def arrive(self, a, field):
        return False

    def intent(self, a, field):
        if self.heading is None:
            if self.reading:
                return 'ready' if self.side is None else 'committed'
            return 'running him down' if self.chasing else ('breaking down' if a.chosenSpeed is not None else 'closing')
        return 'taking his angle'


# ── man coverage, the race (owner, 2026-10-13) ───────────────────────────────────────────────────────────────────────
# *"position specific skills are just directions on how to use their attributes and basic movement skills"* and *"start
# with a race to where a ball could arrive"* (`docs/PLAYER_SKILLS_DESIGN.md`, "Skills for the passing game"). A corner in
# man is told who his man is; what he tries to do is be able to get to any ball thrown to that man no later than the man
# can. Every look he takes, he scores where he could run -- each heading, or holding where he is -- by the worst of the
# places a ball could arrive: where his man can be in RACE_TIMES, in every direction he could go. On each, how much
# later the corner would get there than his man (`forecast.reachTime` for both, the corner's with whichever hips are
# sooner). He runs the option that leaves him least late. Cushion, trail, flip and drive are meant to fall out of it;
# nothing in it names a route, a cushion or a technique.
# ⚠️ FIRST VERSION, AND ONLY THE COVER PHASE: once the ball is in the air he plays it (or his man's hands) as `CoverMan`
# does -- the old switches keep running until this works (owner, 2026-10-13). Each look projects him one reaction down
# the option he takes, and his man on as he is going; the race is read from there. The catch-point contest, yards and
# where the passer is are not in it yet.
RACE_TIMES = tuple(float(t) for t in os.environ.get('FLOOS_RACE_TIMES', '0.5,1.0,1.5').split(','))   # s ahead: where a ball could meet his man
RACE_HEADINGS = tuple(range(0, 360, 30))   # the ways his man could go, degrees
COVER_OPTIONS = tuple(range(0, 360, 22))   # the ways he could go (plus holding where he is)
COVER_AIM_YARDS = 15.0              # how far down an option he aims
# ⚠️ WEIGHTED BY YARDS DOWNFIELD (owner, 2026-10-13). Every place counted the same, the worst were the short ones -- his
# man stopping or turning back -- and the best answer was to sit on him: off, 1.96 yd at the throw on a slant (NFL 2.87)
# and the go given up (2.24 at the catch, NFL 1.04). A catch underneath is worth less than one over the top, so his
# lateness to each place counts by its yards past the line of scrimmage.
RACE_BY_YARDS = os.environ.get('FLOOS_RACE_BY_YARDS', '1') not in ('0', 'False')
RACE_YARDS_FLOOR = 1.0             # a catch at or behind the line still counts this much
RACE_IN_FLIGHT = os.environ.get('FLOOS_RACE_IN_FLIGHT', '1') not in ('0', 'False')   # thrown: his man's line only
RACE_TIE_YARDS = 0.01               # weighted seconds: options this close are a tie (`CoverRace._race`)
RACE_BALL_SAMPLES = 12               # points read along the ball's way down
RACE_BALL_HIGH = 2.5                 # yd: above this it is over his man's head, no catch there
RACE_TIE_BY_MEAN = os.environ.get('FLOOS_RACE_TIE_MEAN', '0') not in ('0', 'False')   # equal worst: the lower mean


def _stateAfter(m, heading, seconds, top=None):
    """Where he is, and how fast which way, after running `heading` flat out (or at `top`) for `seconds`
    (`value.path`); his hips stay where they are."""
    mm = m if top is None else dataclasses.replace(m, top=top)
    p = V.path(mm, heading, seconds=seconds)
    (t0, x0, y0), (t1, x1, y1) = p[-2], p[-1]
    dt = max(1e-6, t1 - t0)
    return dataclasses.replace(m, x=x1, y=y1, vx=(x1 - x0) / dt, vy=(y1 - y0) / dt, reaction=0.0)


def racePoints(r, headings=None):
    """Where a ball could meet his man: where the man can be at each of RACE_TIMES, running each of RACE_HEADINGS."""
    pts = []
    for h in (RACE_HEADINGS if headings is None else headings):
        p = V.path(r, float(h), seconds=max(RACE_TIMES))
        for T in RACE_TIMES:
            k = min(range(len(p)), key=lambda i: abs(p[i][0] - T))
            pts.append((p[k][1], p[k][2], T))
    return pts


def raceDeficit(me, pts, within, los=None):
    """The most he is late, over the points: his soonest time there (`reachTime`, hips 'best') less his man's -- each
    weighted by what a catch there is worth, its yards downfield of the line (`RACE_YARDS_FLOOR` at least), when `los` is
    given. Also the hips that got him to the worst one soonest."""
    worst, hips, total = -1e9, 'held', 0.0
    raceDeficit.at = None
    for x, y, T in pts:
        held = F.reachTime(me, x, y, within, hips='held') if me.hasHips else F.reachTime(me, x, y, within)
        opened = F.reachTime(me, x, y, within, hips='open') if me.hasHips else held
        late = min(held, opened) - T
        if los is not None:
            late *= max(RACE_YARDS_FLOOR, x - los)
        total += late
        if late > worst:
            worst, hips = late, ('open' if opened < held else 'held')
            raceDeficit.at = (x, y)                      # the place he is latest to
    return (worst, total / max(1, len(pts))) if RACE_TIE_BY_MEAN else worst, hips


def whereItMeetsHim(a, pic, b, man, mine=1.0):
    """Where a ball thrown to his man meets him, as this defender reads it: along its path as he sees it
    (`perceivedArrival`), the first point on the way down (under RACE_BALL_HIGH) that his man can get to by the time
    the ball is there -- or where it comes down. ([(x, y, seconds from now)] of one point.)"""
    sight = max(0.0, min(1.0, (float(getattr(a, 'vision', 80.0)) - 60.0) / 40.0))
    lx, ly = FS.perceivedArrival(a, b, sight)
    bx, by, _bz = b.pos()
    left = b.seconds
    for k in range(1, RACE_BALL_SAMPLES + 1):
        f = k / RACE_BALL_SAMPLES
        tb = left * f
        if b.posAt(b.flown() + tb)[2] > RACE_BALL_HIGH and k < RACE_BALL_SAMPLES:
            continue                                        # over his head there: no catch yet
        x, y = bx + (lx - bx) * f, by + (ly - by) * f
        if k == RACE_BALL_SAMPLES or F.reachTime(man, x, y, mine) <= tb + 1e-6:
            return [(x, y, tb)]
    return [(lx, ly, left)]


@dataclasses.dataclass
class CoverRace(FS.CoverMan):
    """Man coverage as a direction: be able to get to any ball thrown to his man no later than his man can (above)."""
    option: Optional[float] = None       # the heading he chose, degrees; None = holding where he is
    late: Optional[float] = None         # how late he expected to be at the worst point, when he chose it
    opened: bool = False                 # his hips: open (turn and run) or held (eyes on his man)
    pace: Optional[float] = None         # the speed he chose to run it at (None: flat out)

    def target(self, a, field, at):
        r = field.actors.get(self.mark)
        if r is None:
            r = self._remembered(field)
            if r is None:
                return None
        elif FS.MAN_REMEMBERS and isinstance(field, FS.Picture):
            self.seen = (r.x, r.y, getattr(r, 'vxs', 0.0), getattr(r, 'vys', 0.0), field.clock)
        if not RACE_IN_FLIGHT:
            where = self._playingBall(a, field)
            if where is not None:
                self.phase = 'ball'
                return where
            if self.phase == 'ball':
                self.phase = 'cover'
            hands = self._playsTheHands(a, field, at)
            if hands is not None:
                self.phase = 'hands'
                return hands
        return self._race(a, field, r)

    def _race(self, a, pic, r):
        look = float(getattr(a, 'reaction', 0.3) or 0.3)
        man = FS.moverOf(r, pic, reaction=0.0)
        heading = math.degrees(math.atan2(man.vy, man.vx)) if man.speed > 0.3 else 0.0
        manThen = _stateAfter(man, heading, look)          # he goes on as he is going until the corner looks again
        # ⚠️ ONCE HE KNOWS IT IS THROWN, IT CAN ONLY ARRIVE WHERE HIS MAN IS GOING. Square to the throw he sees it leave;
        # with his back to it he learns it from his man's hands (`handsDue`, which the hands phase above answers). A
        # receiver tracking a ball runs on to it, so the places are his man's own line -- the same race, fewer places.
        pts, flight = None, None
        b = pic.ball
        if RACE_IN_FLIGHT and b is not None and b.to == self.mark and b.seconds > 0.0:
            pts, flight = self._inFlight(a, pic, b, man, manThen, heading)
        if pts is None:
            pts = racePoints(manThen)
            self.phase = 'cover'
        within = 2.0 * FS.BODY_RADIUS + FS.armsOf(float(getattr(a, 'reach', 80.0)))
        me = FS.moverOf(a, pic, reaction=0.0)
        options = [(None, None)] + [(float(h), None) for h in COVER_OPTIONS]
        if flight is not None:
            # in flight he can also run at his man's speed, or straight at the catch
            options += [(float(h), max(0.5, man.speed)) for h in COVER_OPTIONS]
            options += [(math.degrees(math.atan2(y - a.y, x - a.x)), None) for x, y, _T in pts]
        scored = []
        for h, top in options:
            mine = _stateAfter(me, 0.0, look, top=0.0) if h is None else _stateAfter(me, h, look, top=top)
            late, hips = raceDeficit(mine, pts, within, pic.los if RACE_BY_YARDS else None)
            scored.append((late, h, hips, top, raceDeficit.at))
        key = (lambda o: o[0]) if RACE_TIE_BY_MEAN else (lambda o: o[0][0] if isinstance(o[0], tuple) else o[0])
        lo = min(key(o) for o in scored)
        # ⚠️ OPTIONS THAT TIE OVER ONE LOOK DO NOT PLAY OUT ALIKE. Braking to a stop, braking onto his man's speed going
        # the wrong way, and braking to come back all put him in the same place a look from now, so they score the same
        # -- and the first in the list won: a corner running deep past a hitch held, or went on downfield at the
        # receiver's pace, with the catch five yards behind him. Equal now, the one headed for the place he is latest to
        # is the better one after it.
        tied = [o for o in scored if key(o) <= lo + RACE_TIE_YARDS]

        def toward(o):
            if o[1] is None or o[4] is None:
                return math.pi                              # holding heads nowhere
            want = math.atan2(o[4][1] - a.y, o[4][0] - a.x)
            return abs((math.radians(o[1]) - want + math.pi) % (2.0 * math.pi) - math.pi)
        best = min(tied, key=lambda o: (toward(o), o[3] is not None))
        self.late, self.option, hips, top = best[0], best[1], best[2], best[3]
        self.pace = top
        self.opened = hips == 'open'
        self.turned = self.opened        # `CoverMan`'s word for it: turned, he finds a thrown ball only if he sees it
        a.chosenSpeed = 0.0 if self.option is None else self.pace
        if self.option is None:
            # ⚠️ HOLDING IS BRAKING TO A STOP, NOT STANDING ON THE SPOT. Aimed at the ground under him, the body stops him
            # in one step and leaves his running velocity stale (`Actor.moveToward`, a man on his target), so a corner
            # at 4.2 yd/s froze and every look after read him as still going. He aims on along his motion at speed 0, and
            # his grip brakes him (`Actor.chosenSpeed`).
            sp = math.hypot(a.vxs, a.vys)
            if sp > 0.3:
                return (a.x + a.vxs / sp * COVER_AIM_YARDS, a.y + a.vys / sp * COVER_AIM_YARDS)
            return (a.x, a.y)
        rad = math.radians(self.option)
        return (a.x + COVER_AIM_YARDS * math.cos(rad), a.y + COVER_AIM_YARDS * math.sin(rad))

    def _inFlight(self, a, pic, b, man, manThen, heading):
        """The places a ball in the air can meet his man, as far as he knows: ([(x, y, T)], 'ball' | 'hands'), or
        (None, None) if he does not know it is thrown. ⚠️ ONLY WHAT HE CAN KNOW: square, or turned with the vision to
        find it (`COVER_BREAK_SIGHT`), he sees it -- along its path as he reads it (`perceivedArrival`), the first point
        on the way down his man can get to in time is the catch; with his back to it he learns it from his man's head
        (`handsDue`), and then only that it is coming down on his man's line."""
        sight = max(0.0, min(1.0, (float(getattr(a, 'vision', 80.0)) - 60.0) / 40.0))
        real = pic.field if isinstance(pic, FS.Picture) else pic
        if not self.opened or sight >= FS.COVER_BREAK_SIGHT:
            self.phase = 'ball'
            r = real.actors.get(self.mark)
            return whereItMeetsHim(a, pic, b, man, FS.standingCatchReach(r) if r is not None else 1.0), 'ball'
        if self.handsDue(a, real):
            # ⚠️ WHERE HE IS GOING, AT THE SPEED HE IS GOING -- a receiver tracking a ball holds his speed
            # (`ROUTE_TRACKING_HOLDS_SPEED`), and one who has stopped for it is where he stands. Run on along a default
            # heading, a man stopped on a hitch read as going deep and the corner raced away from him.
            self.phase = 'hands'
            return [(manThen.x + manThen.vx * T, manThen.y + manThen.vy * T, T) for T in RACE_TIMES], 'hands'
        return None, None

    def facing(self, a, field, at):
        if self.opened or self.phase != 'cover':
            return None
        mx, my = at(self.mark)
        dx, dy = mx - a.x, my - a.y
        n = math.hypot(dx, dy)
        return (dx / n, dy / n) if n > 1e-6 else None

    def cruise(self, a, field):
        return None

    def arrive(self, a, field):
        return self.phase == 'cover' and self.option is None

    def intent(self, a, field):
        if self.phase != 'cover':
            return FS.CoverMan.intent(self, a, field)
        if self.option is None:
            return 'holding'
        return 'turned and running' if self.opened else 'square to him'


# ── man coverage, simply: follow him, then play the ball (owner, 2026-10-13) ──────────────────────────────────────────
# *"would it be better to just have the corner follow the assigned receiver as best as possible and then play the ball
# once its in the air?"* and *"once we put all 22 players on the field ... everything can happen fast"*. The race
# (`CoverRace`) searched 16 options against dozens of places every look and kept needing a better idea of what he wants.
# This is one movement skill and a little coaching: stay with a moving man -- the soonest point he can be on his man's
# predicted spot (`forecast.interceptTime`), read once a reaction from his own picture -- at the spot his TECHNIQUE puts
# him (coaching: off, a cushion that gives way as his man runs; press, or once his man reaches him, a step behind on
# his hip); his hips whichever gets him there sooner; on the ball once it is up and he sees it (`playTheBall`, every
# defender's). Matching speed, turning with a break and driving on a stop are meant to come out of his reaction and his
# legs, not rules.
FOLLOW_HORIZON = 1.5               # s: how far along his man's path he looks for the meeting
FOLLOW_STEP = 0.1                  # s: and how finely
FOLLOW_ON_HIM = 0.3                # yd: on his spot -- from here he runs at his man's speed
FOLLOW_LEVEL = 0.5                 # yd: his man this close to his depth is up to him -- the hip from here
FOLLOW_MIRROR = 1.0                # off, across the field he mirrors his man (1: all of it)
FOLLOW_HANDS_BESIDE = os.environ.get('FLOOS_FOLLOW_HANDS_BESIDE', '1') not in ('0', 'False')   # (`CoverFollow.target`)
FOLLOW_TURNED_TO_HIP = os.environ.get('FLOOS_FOLLOW_TURNED_TO_HIP', '1') not in ('0', 'False')   # (`CoverFollow._follow`)
FOLLOW_KEEPS_CUSHION = os.environ.get('FLOOS_FOLLOW_KEEPS_CUSHION', '1') not in ('0', 'False')   # (`CoverFollow._spot`)
FOLLOW_HIP_BY_LINE = os.environ.get('FLOOS_FOLLOW_HIP_BY_LINE', '1') not in ('0', 'False')     # (`CoverFollow._spot`)
FOLLOW_BACKPEDAL_SHARE = 0.45      # of his top: the pace players usually run backwards (`bdb_hips.py`, the 90th percentile)
FOLLOW_GAIN = 1.5                  # yd/s more per yard short of his spot, running with him (`MAN_MATCH_GAIN`'s idea)


@dataclasses.dataclass
class CoverFollow(FS.CoverMan):
    """Man coverage: follow his man at his technique's spot, then play the ball (above)."""
    looksLike = 'CoverMan'               # to anybody watching, man coverage (`isJob`)
    side: Optional[float] = None         # which side of his man he trails on, +1 / -1 across his course (latched)
    cushion0: Optional[float] = None     # off: the cushion he lined up with, along the field
    runFrom: Optional[float] = None      # ...and where his man started, along the field
    opened: bool = False

    def target(self, a, field, at):
        r = field.actors.get(self.mark)
        if r is None:
            r = self._remembered(field)
            if r is None:
                return None
        elif FS.MAN_REMEMBERS and isinstance(field, FS.Picture):
            self.seen = (r.x, r.y, getattr(r, 'vxs', 0.0), getattr(r, 'vys', 0.0), field.clock)
        b = field.ball
        if b is not None and b.seconds > 0.0:
            # ⚠️ HE FINDS THE BALL IF IT IS IN FRONT OF HIS EYES, wherever his hips point (`look`): turned and running,
            # a vision-rating bar (`COVER_BREAK_SIGHT`) decided it whatever he looked at, and an average corner on top of
            # a go never found an underthrown ball his head was turned back toward. How well he reads it once he has it
            # is still his vision (`perceivedArrival`).
            # ⚠️ IN PHASE HE LOOKS FOR IT; OUT OF PHASE HE PLAYS THE HANDS (owner, 2026-10-13: option 2). Square he sees it
            # leave. Turned, he finds it only on top of his man -- ahead of him along his man's way -- and with it in
            # front of his eyes (`look`, `seesPoint`): a trailing corner who turned to find every deep ball left his man
            # for a spot he misread (off go 2.36 -> 3.03 at the catch), where on top of a go he never found an
            # underthrown one (rep 25: 5.6 yd off).
            bx, by, _bz = b.pos()
            onTop = (a.x - r.x) * getattr(r, 'vxs', 0.0) + (a.y - r.y) * getattr(r, 'vys', 0.0) > 0.0
            if not self.opened or (onTop and FS.seesPoint(a, (bx, by))):
                # ⚠️ THROWN TO HIS MAN, THE BALL IS PLAYED WHERE IT MEETS HIM, NOT WHERE IT WOULD COME DOWN (owner,
                # 2026-10-13, the Drill Room: *"comeback 18 ... the corner never reacts to it, they just keep running
                # downfield"*): the shared `playTheBall` sent him to the landing, past a man coming back to catch it short.
                # ⚠️ AND HE PLAYS THE BALL AND HIS MAN TOGETHER (owner: *"ideally the corner is playing both the ball and
                # the receiver. so while tracking the ball they should also be staying close to the receiver and
                # continuing to follow"*). He follows his man as his man goes to it -- the same spot, his man's way now
                # the way to the ball -- and goes to the ball itself only once it is a reaction from arriving.
                if b.to == self.mark:
                    real = field.field if isinstance(field, FS.Picture) else field
                    rr = real.actors.get(self.mark)
                    man = FS.moverOf(r, field, reaction=0.0)
                    (wx, wy, _t), = whereItMeetsHim(a, field, b, man,
                                                    FS.standingCatchReach(rr) if rr is not None else 1.0)
                    self.phase = 'ball'
                    if b.seconds <= float(getattr(a, 'reaction', 0.3) or 0.3):
                        a.chosenSpeed = None
                        return (wx, wy)
                    return self._follow(a, field, r, toward=(wx, wy))
                where = FS.playTheBall(a, field)
                if where is not None:
                    self.phase = 'ball'
                    a.chosenSpeed = None
                    return where
            # ⚠️ A BALL HE CANNOT SEE, OR CANNOT BEAT, HE PLAYS THROUGH HIS MAN'S HANDS -- part of playing the ball, the
            # cue a turned corner has: his man's head comes round and his hands come up (`CoverMan._playsTheHands`,
            # `handsDue`). Following on, he ran on past a man sinking to a curl (3.5 yd past him at the catch); left to
            # the landing he could not beat, he flipped between it and following on a square out.
            hands = self._playsTheHands(a, field, at)
            if hands is not None:
                # ⚠️ TO HIS HANDS AT HIS SIDE, NOT THROUGH HIS BACK (owner, 2026-10-13, the Drill Room, deep help 2: *"the
                # covering corner stops very abrubtly"*). Aimed at where his man will be, a corner trailing him ran into
                # his back -- 9.3 yd/s to 1.6 in a step, the contact taking it all. He reaches for the hands on the side he
                # is on: a body's width off his man's line.
                vx, vy = float(getattr(r, 'vxs', 0.0)), float(getattr(r, 'vys', 0.0))
                sp = math.hypot(vx, vy)
                if FOLLOW_HANDS_BESIDE and sp > 0.5:
                    px, py = -vy / sp, vx / sp
                    side = self.side if self.side is not None else (
                        1.0 if (a.x - r.x) * px + (a.y - r.y) * py >= 0.0 else -1.0)
                    hands = (hands[0] + px * side * 2.0 * FS.BODY_RADIUS, hands[1] + py * side * 2.0 * FS.BODY_RADIUS)
                self.phase = 'hands'
                a.chosenSpeed = None
                return hands
        self.phase = 'cover'
        return self._follow(a, field, r)

    def _spot(self, a, mx, my, vx, vy, front, held=None):
        """Where his technique puts him against a man at (mx, my) going (vx, vy) -- `front`: his man is still short of
        him (decided once a look, from where his man IS: `_follow`). Short of him: in front of him down the field by a
        cushion that gives way as his man runs (off: from what he lined up with to `MAN_OFF_SQUEEZE_FLOOR`, at the NFL's
        rate `MAN_OFF_SQUEEZE_SHARE`; press: down to level), mirroring him across the field. Up to him: a step behind on
        his hip (`MAN_TRAIL_YARDS`, `MAN_HIP_YARDS`), on the side he was on when his man got there."""
        if front:
            # ⚠️ PRESS GIVES GROUND TOO, IT JUST STARTS CLOSER AND GIVES IT ALL. Played level beside his man from the
            # snap, the spot was ON THE LINE: the press corner ran two yards forward to meet him there and was run past
            # (2.4 yd behind by 1.6 s on a go).
            press = getattr(a, 'technique', '') == 'press'
            run = max(0.0, mx - self.runFrom)
            floor = 0.0 if press else FS.MAN_OFF_SQUEEZE_FLOOR
            c0 = max(floor, self.cushion0, 1e-3)
            cushion = max(floor, c0 * math.exp(-run / (FS.MAN_OFF_SQUEEZE_SHARE * c0)))
            # ⚠️ A CUSHION IS KEPT AGAINST A MAN RUNNING AT HIM, NOT A MAN WHO HAS STOPPED (owner, 2026-10-13: *"try the
            # off cushion"*). Measured in the yards his man had run, a man sunk to a curl or a hitch still had two yards
            # of it, and the off corner held there while the ball came to him (off curl 3.98 at the catch, NFL 1.98).
            # It shrinks with the share of his speed his man still has -- 1 while he is getting going, 0 stopped.
            cushion *= min(1.0, math.hypot(vx, vy) / max(1e-6, self.peak)) if self.peak > FS.MAN_DECLARED_SPEED else 1.0
            if held is not None:
                # ⚠️ TURNED, THE CUSHION HE HAS IS THE ONE HE KEEPS. A cushion is ground given, never taken back: squeezed
                # under it and turned to run, he sprinted away from his man to rebuild it -- 8.5 yd/s against his man's 6.3
                # just as a comeback braked (off comeback 3.70 at the catch, NFL 1.98: his eight worst reps, all this).
                cushion = min(cushion, held)
            return mx + cushion, a.y + (my - a.y) * FOLLOW_MIRROR
        sp = math.hypot(vx, vy)
        ux, uy = (vx / sp, vy / sp) if sp > 0.5 else (1.0, 0.0)
        px, py = -uy, ux
        # ⚠️ IN HIS WAKE ON A MAN RUNNING ACROSS THE FIELD (from the old corner's `MAN_HIP_BY_LINE`). A body to the side of
        # a dig's line is a yard DOWNFIELD of it, and he ran over the top of the route (press dig 3.05 at the catch, the
        # old corner 1.90, NFL 1.35): the side offset is as much of `MAN_HIP_YARDS` as his man is running down the field.
        hip = FS.MAN_HIP_YARDS * (abs(ux) if FOLLOW_HIP_BY_LINE else 1.0)
        return (mx - ux * FS.MAN_TRAIL_YARDS + px * self.side * hip,
                my - uy * FS.MAN_TRAIL_YARDS + py * self.side * hip)

    def _follow(self, a, pic, r, toward=None):
        mx, my = float(r.x), float(r.y)
        vx, vy = float(getattr(r, 'vxs', 0.0)), float(getattr(r, 'vys', 0.0))
        self.feltV = (vx, vy)                   # his man's motion as he read it now (`FieldState._feelsTheBreak`)
        self.peak = max(self.peak, math.hypot(vx, vy))   # the fastest he has seen him run this route
        if math.hypot(vx, vy) > FS.MAN_DECLARED_SPEED:
            self.heading = (vx / math.hypot(vx, vy), vy / math.hypot(vx, vy))
        if toward is not None:
            # his man going to the ball: at the speed he has, the way to where it meets him
            dx, dy = toward[0] - mx, toward[1] - my
            d = math.hypot(dx, dy)
            sp = math.hypot(vx, vy)
            vx, vy = (dx / d * sp, dy / d * sp) if d > 0.3 else (0.0, 0.0)
        if self.cushion0 is None:
            self.cushion0 = max(1e-3, a.x - mx)
            self.runFrom = mx
            self.runFrom = mx
        # ⚠️ THE PHASE AND THE SIDE ARE READ ONCE A LOOK, FROM WHERE HIS MAN IS -- not inside the spot, which is also asked
        # about his man a moment on: there a man predicted past him latched the trail side and ended the cushion early
        # (press slant: trailing from 1.0 s with his man still 1.3 yd short of him).
        front = self.side is None and a.x > mx + FOLLOW_LEVEL and not (self.opened and FOLLOW_TURNED_TO_HIP)
        if not front and self.side is None:
            sp = math.hypot(vx, vy)
            ux, uy = (vx / sp, vy / sp) if sp > 0.5 else (1.0, 0.0)
            self.side = 1.0 if (a.x - mx) * -uy + (a.y - my) * ux >= 0.0 else -1.0
        # ⚠️ HE AIMS WHERE HIS SPOT WILL BE WHEN HE NEXT LOOKS, NOT A SECOND AND A HALF ON (owner, 2026-10-13, the Drill
        # Room: *"seam 26 the corner seems to get too far away from the receiver then tries to get back and overshoot"*).
        # His man carried on in a straight line for 1.5 s put a release angling wide 4-5 yd wider than it went, and the
        # corner ran out there and back. A reaction on is as far as he can be wrong about.
        look = float(getattr(a, 'reaction', 0.3) or 0.3)
        coming = vx * (a.x - mx) + vy * (a.y - my) > 0.0 and math.hypot(vx, vy) > 0.5   # his man coming at him
        held = max(0.0, a.x - mx) if (front and self.opened and FOLLOW_KEEPS_CUSHION) else None
        tx, ty = self._spot(a, mx + vx * look, my + vy * look, vx, vy, front, held)
        sx, sy = self._spot(a, mx, my, vx, vy, front, held)
        # ⚠️ HE BACKPEDALS AT A PACE HE CAN HOLD, AND TURNS WHEN HE CANNOT (owner, 2026-10-13: *"the corner backpedals for
        # too long and seemingly unnaturally fast. on go route 25 the corner backpedals for 10 yards while still keeping
        # up with the receiver"*). Eyes on his man while his man was in front, he backpedalled at his body's limit -- 60%
        # of his top speed, the NFL's top 1% -- for ten yards. Players USUALLY run backwards at ~45% of their top (the
        # 90th percentile, `bdb_hips.py`); while his spot is moving away from him slower than that he keeps his eyes on
        # his man, and once it is not he turns and runs, and stays turned unless his man comes back at him.
        if front:
            # a man running at him from in front is the threat itself, not a man coming back: he turns once he cannot
            # hold his SPOT at a backpedal -- the spot, not his man: with a cushion giving way the spot moves at a
            # fraction of his man's speed (a tenth, eight yards off), and turned on his man's speed an off corner was
            # running downfield in front of a curl and four yards past it when it was caught
            # ⚠️ AND NOT BEFORE HIS MAN IS ABOUT TO GET ON TOP OF HIM (owner, 2026-10-13, the Drill Room: *"the corner turns
            # from their backpedal with the receiver still mostly in front of them, so they assume the longer route
            # before the receiver even gets past them"*). At curl depth the cushion is at its floor and the spot moves at
            # his man's speed, so he turned two or three yards short of him and was running deep when the curl came back.
            # Square, he keeps his options; he turns once his man would close what is left between them in the time he
            # needs to see it and get his hips round (his reaction, and half a turn at his `turnRateOf`).
            closing = max(0.0, vx) - FOLLOW_BACKPEDAL_SHARE * a.topSpeed
            flip = float(getattr(a, 'reaction', 0.3) or 0.3) + math.pi / FS.turnRateOf(float(getattr(a, 'agility', 80.0)))
            threat = closing > 0.0 and (a.x - mx - FOLLOW_LEVEL) <= closing * flip
            # ⚠️ ACROSS THE FIELD THERE IS NO CUSHION TO WAIT ON (owner, 2026-10-13, the Drill Room, drag 5: *"the corner
            # doesnt line up right on the receiver, it moves closer but is still on the outside and the receiver cuts
            # inside"*). His turn read only a man coming at him down the field, so against a drag crossing away he stayed
            # square, shuffling at his comfortable pace while his man ran across at six or seven. A man getting away from
            # him across the field faster than that, he turns and runs with.
            away = vy * (1.0 if my > a.y else -1.0) if abs(my - a.y) > 1e-6 else abs(vy)
            across = away > FOLLOW_BACKPEDAL_SHARE * a.topSpeed
            self.opened = self.opened or threat or across
        else:
            self.opened = not coming        # trailing: turned and running, squaring up only to a man coming back at him
        # ⚠️ SHORT OF HIS SPOT HE RUNS A LITTLE FASTER THAN HIS MAN, PAST IT A LITTLE SLOWER (owner, 2026-10-13, the Drill
        # Room: *"look at the old and new 19 the only real difference is in the old coverage the corner is able to slow
        # down quicker"*). Paced on how FAR he was from it, never which side, a corner already in front of his man sped
        # up anyway -- 8.1 yd/s against his man's 7 -- and could not stop when the comeback came back to the ball (the
        # old corner, paced against his man, was at 4-5). Signed along his man's way, the spot pulls him both ways.
        sp = math.hypot(vx, vy)
        ux, uy = (vx / sp, vy / sp) if sp > 0.5 else (sx - a.x, sy - a.y)
        un = math.hypot(ux, uy) or 1.0
        gap = ((sx - a.x) * ux + (sy - a.y) * uy) / un
        want = sp + FOLLOW_GAIN * gap
        if not self.opened:
            want = min(want, FOLLOW_BACKPEDAL_SHARE * a.topSpeed)
        a.chosenSpeed = max(0.5, want)
        return (tx, ty)

    def facing(self, a, field, at):
        if self.phase in ('ball', 'hands'):
            # ⚠️ A MAN ATTACKING A POINT FACES IT (owner, 2026-10-13, the Drill Room, rep 13: *"he turns right after the
            # ball comes out"*). His hips left to follow his feet, an off corner still braking out of his backpedal swung
            # round to face down the field -- the way his feet were still going -- with the ball and his man in front of
            # him, and then came forward facing the wrong way.
            t = a.heldTarget
            if t is not None:
                dx, dy = t[0] - a.x, t[1] - a.y
                n = math.hypot(dx, dy)
                if n > 1e-6:
                    return (dx / n, dy / n)
            return None
        if self.opened:
            return None
        mx, my = at(self.mark)
        dx, dy = mx - a.x, my - a.y
        n = math.hypot(dx, dy)
        return (dx / n, dy / n) if n > 1e-6 else None

    def look(self, a, field, at):
        """⚠️ HIS EYES ARE ON HIS MAN, AND ON THE BALL ONCE HE IS PLAYING IT (owner, 2026-10-13, the Drill Room, go 25:
        *"the corner is running ahead of the receiver and as far as I can tell isnt even looking at the receiver or
        back at where the ball is coming from, which makes it easy for the receiver to stop and play the underthrown
        ball"*). With no look of his own his eyes were his hips: turned and running ahead of his man he looked down the
        field, his man and the throw behind him, and saw neither. A follower watches the man he follows, as far as his
        head turns (`HEAD_TURN_DEGREES`); playing the ball, the ball."""
        if self.phase == 'ball' and field.ball is not None:
            bx, by, _bz = field.ball.pos()
            dx, dy = bx - a.x, by - a.y
        else:
            mx, my = at(self.mark)
            dx, dy = mx - a.x, my - a.y
        n = math.hypot(dx, dy)
        return (dx / n, dy / n) if n > 1e-6 else None

    def cruise(self, a, field):
        return None

    def arrive(self, a, field):
        return False

    def intent(self, a, field):
        if self.phase == 'ball':
            return 'playing the ball'
        if self.phase == 'hands':
            return 'playing his hands'
        return 'turned and running' if self.opened else 'square to him'


# ── Cover 1's deep middle (owner, 2026-10-13: *"we can also leave this where it is and build out safety skills"*) ──
# The corner trails his man and leaves the top to the safety (`CoverFollow`, turned to the hip). The safety's direction:
# keep everything in front of him, go where the passer is looking, and get to the ball. The NFL's (BDB 2023, Cover 1,
# `bdb2026_deep_safety.py`): 13.6 yd deep in the middle at the snap, giving ground slowly (18.7 deep at the release,
# 12.8 over the target), 1.4 yd toward the ball's side by the release; on a deep throw 47% already running at the
# landing, the rest breaking 0.5 s after; 8.9 yd from the target when it gets there -- the closest defender 7% of the
# time. Built on the follow corner's pieces: a holdable backpedal (`FOLLOW_BACKPEDAL_SHARE`), the turn when his spot
# outruns it, the passer's eyes (`FS.readsTheEyes`), and the ball where it meets the man it is thrown to
# (`whereItMeetsHim`).
COVER_DEEP = os.environ.get('FLOOS_COVER_DEEP', '0') not in ('0', 'False')   # the drill's safety (`pass_drills`)
# ⚠️ HIS CUSHION GIVES WAY TOO, SLOWER THAN A CORNER'S: the off corner's rule (`MAN_OFF_SQUEEZE_SHARE`, decaying over
# 1.13 x itself of his man's run) at a safety's rate. Fitted to the NFL's go routes (Cover 1): ~15 yd over the receiver
# at the snap (13.5 deep, the receiver 1.3 behind the line), 11.4 at the release 14 yd into the route -- a decay over
# ~51 yd, 3.4 x the cushion. Kept whole, he was 29 yd deep at the release and broke back on the ball from behind it.
DEEP_GIVE_SHARE = 3.4
DEEP_LANE_FLOOR = os.environ.get('FLOOS_DEEP_LANE_FLOOR', '1') not in ('0', 'False')
# ⚠️ THE DEEP MAN'S DROP (owner, 2026-10-14: *"yes take the deep coverage next"*). NFL 2023 (BDB 2026, `deepbail.py` in the
# fitting notes): the deepest defender lines up ~14 yd off (Cover 1/2/3; 12.5 in Cover 4) and keeps giving ground, faster
# as the routes develop -- +0.4 / +1.1 / +2.3 / +4.0 / +5.9 / +8.0 yd at 0.5 / 1.0 / 1.5 / 2.0 / 2.5 / 3.0 s, about
# 0.9 t^2 -- to 19-21 at the median throw. The sim's sat at a cushion over the deepest receiver (short routes: shallow) or a
# lane's fixed 16, so 38% of its 15-20 yd catches had nobody deeper (NFL 4%). Every deep man (single high and the lanes)
# now keeps at least his drop: his depth at the snap plus `DEEP_DROP_ACCEL` t^2 / 2, to `DEEP_DROP_MAX`.
DEEP_DROP = os.environ.get('FLOOS_DEEP_DROP', '1') not in ('0', 'False')
DEEP_DROP_ACCEL = float(os.environ.get('FLOOS_DEEP_DROP_ACCEL', '1.8'))   # yd/s^2 of the drop's growth
DEEP_DROP_MAX = float(os.environ.get('FLOOS_DEEP_DROP_MAX', '22.0'))       # yards past the line, the deepest he goes
DEEP_LANE_MARGIN = 3.0           # yards past the edge of his lane a man is still his (`CoverDeep.laneY`)
DEEP_EYES_SHADE = float(os.environ.get('FLOOS_DEEP_EYES_SHADE', '0.15'))   # of the way to the man he reads the eyes onto
DEEP_BACKPEDAL_SHARE = float(os.environ.get('FLOOS_DEEP_BACKPEDAL_SHARE', '0.45'))   # of his top, giving ground square
DEEP_GATHERS = os.environ.get('FLOOS_DEEP_GATHERS', '1') not in ('0', 'False')   # (`CoverDeep.target`)
# ⚠️ HE PLAYS THE BALL FROM OVER THE TOP (owner, 2026-10-19: *"lets look at deep YAC again"*). On the throw the deep man ran
# to the very point the ball meets the receiver, and got there level or a step behind: on completions 20+ air yards his
# help was -0.2 yd over the receiver at the catch, beaten 52% (NFL 2018, `bdb_deep_help.py`: +0.5, 38%), nobody in front of
# the catcher 44% of the time on 20-30 yd catches (16%), and they gained 9.7 after the catch (6.0). Aimed this far past
# the meeting point, on his own goal line's side, he arrives where theirs does (+0.6, 41%): 20-30 yd catches 8.4, 30+
# 9.1 -> 7.1 (10.5); completion and interceptions unmoved.
DEEP_OVER_TOP = float(os.environ.get('FLOOS_DEEP_OVER_TOP', '1.0'))
DEEP_TURNS_ON_THREAT = os.environ.get('FLOOS_DEEP_TURNS_ON_THREAT', '1') not in ('0', 'False')   # (`CoverDeep.target`)


# ⚠️ A MAN WHO STARTS IN THE BACKFIELD IS PLAYED DOWNHILL, NOT WITH A CUSHION (owner, 2026-10-14: *"yes continue"*, the
# linebacker coverage). The follow corner keeps a cushion that gives way as his man runs down the field; against a back
# six yards deep that cushion came out at eleven yards and was kept, the linebacker mirroring him across the field ten
# yards off (NFL, BDB 2026 man coverage, a back covered by a linebacker: 8.4 yd at 0.5 s closing steadily to 4.0 by
# 2.5, 3.9 at the throw). He reads, then drives on where the back is going -- the dice tackler's lead -- down to about
# the line and not into the backfield (`BACK_HOLD_YARDS`); once the back is out past the line (`BACK_OUT_YARDS`), or the
# ball is in the air, it is ordinary man coverage, his cushion taken from that moment.
BACK_FIELD_YARDS = 2.0           # a man lined up this far behind the line starts in the backfield
BACK_OUT_YARDS = 1.0             # ...and is out once he is this far past it
BACK_HOLD_YARDS = 0.5            # how near the line the defender comes while the back is still behind it...
BACK_HOLD_BLOCKING = 2.0         # ...and while the back is staying in to block
BACK_LEAD_SECONDS = 1.2          # the most he leads him by


@dataclasses.dataclass
class CoverBack(CoverFollow):
    """Man coverage on a man who starts in the backfield: drive on where he is going until he is out, then follow him."""
    looksLike = 'CoverMan'
    out: bool = False

    def target(self, a, field, at):
        r = field.actors.get(self.mark)
        los = getattr(field, 'los', 0.0)
        if self.out or r is None or getattr(field, 'ball', None) is not None:
            return super().target(a, field, at)
        if r.x >= los + BACK_OUT_YARDS:
            self.out = True
            self.cushion0 = self.runFrom = None      # his cushion is taken from here (`_follow`)
            return super().target(a, field, at)
        top = max(1.0, float(getattr(a, 'topSpeed', 8.0)))
        t = min(BACK_LEAD_SECONDS, math.hypot(r.x - a.x, r.y - a.y) / top)
        lx, ly = r.x + r.vxs * t, r.y + r.vys * t
        hold = BACK_HOLD_YARDS if FS.isJob(r, 'RunRoute', 'CheckRelease') and math.hypot(r.vxs, r.vys) > 1.0 \
            else BACK_HOLD_BLOCKING
        return (max(lx, los + hold), ly)

    def intent(self, a, field) -> str:
        return super().intent(a, field) if self.out else 'driving on the back'


@dataclasses.dataclass
class CoverDeep(FS.Objective):
    """Cover 1's deep middle: keep the deepest man in front of him by the room he lined up with, drift to where the
    passer is looking, and go to where the ball meets the man it is thrown to (above)."""
    looksLike = 'DeepHelp'               # to anybody watching, the deep help (`isJob`)
    home: Optional[float] = None         # across the field, where he lined up
    cushion0: Optional[float] = None     # along the field, how far over the deepest man he lined up
    turned: bool = False                 # square (eyes on the passer, backpedalling) or turned and running
    eyed: Optional[str] = None           # the man he read the passer's eyes onto
    runFrom: Optional[float] = None      # along the field, where the deepest man was when he lined up
    keysTheSet: bool = True              # a new look a simple reaction after the passer sets (`FieldState._feelsTheBreak`)
    phase: str = 'deep'
    # ⚠️ A LANE OF HIS OWN (2026-10-14, the two-high safeties): Cover 2's halves, Cover 3's thirds and Cover 4's quarters
    # are the same job over part of the field -- keep the deepest man IN HIS LANE in front of him, go with the passer's
    # eyes onto a man in it, and play the ball. None: the whole field (Cover 1's single-high).
    laneY: Optional[float] = None        # across the field, the middle of his lane
    laneWidth: Optional[float] = None    # ...and how wide it is
    depth0: Optional[float] = None       # his depth past the line when he started (`DEEP_DROP`)

    def intent(self, a, field) -> str:
        return {'ball': 'playing the ball', 'deep': 'keeping it in front', 'eyes': "going with the passer's eyes",
                'run': 'turned, running with the deepest man'}.get(self.phase, self.phase)

    def _inLane(self, y) -> bool:
        return self.laneY is None or abs(y - self.laneY) <= 0.5 * self.laneWidth + DEEP_LANE_MARGIN

    def _deepest(self, field):
        men = [t for t in field.side(FS.OFFENSE) if FS.isJob(t, 'RunRoute') and self._inLane(float(t.y))]
        return max(men, key=lambda t: t.x) if men else None

    def target(self, a, field, at):
        b = field.ball
        if b is not None and b.seconds > 0.0:
            # the throw: square he sees it leave; turned, if it is in front of his eyes (his head is on the passer)
            bx, by, _bz = b.pos()
            if not self.turned or FS.seesPoint(a, (bx, by)):
                r = field.actors.get(b.to) if b.to else None
                if r is not None:
                    real = field.field if isinstance(field, FS.Picture) else field
                    rr = real.actors.get(b.to)
                    (wx, wy, _t), = whereItMeetsHim(a, field, b, FS.moverOf(r, field, reaction=0.0),
                                                    FS.standingCatchReach(rr) if rr is not None else 1.0)
                    self.phase = 'ball'
                    a.chosenSpeed = None
                    return (wx + DEEP_OVER_TOP, wy)
                where = FS.playTheBall(a, field)
                if where is not None:
                    self.phase = 'ball'
                    a.chosenSpeed = None
                    return where
        t = self._deepest(field)
        if self.home is None:
            self.home = a.y if self.laneY is None else self.laneY
        los = getattr(field, 'los', 0.0)
        if self.depth0 is None:
            self.depth0 = a.x - los
        drop = None
        real = field.field if isinstance(field, FS.Picture) else field
        qb = real.get('qb')
        if DEEP_DROP and real.ball is None and real.ballCarrier in (None, 'qb') and qb is not None \
                and isinstance(getattr(qb, 'objective', None), FS.Passer):
            # (a drop for a pass: once the ball is handed off, the passer has gone, or it is in the air, he plays that)
            tt = max(0.0, float(getattr(field, 'clock', 0.0)))
            most = DEEP_DROP_MAX
            if FS.DEEP_FITS_THE_FIELD:
                most = min(most, max(self.depth0, FS.deepRoom(los, FS.DEEP_THROW_ROOM_SHARE)))   # the field he has (`deepRoom`)
            drop = los + min(most, max(self.depth0, 0.0) + 0.5 * DEEP_DROP_ACCEL * tt * tt)
            dropV = DEEP_DROP_ACCEL * tt if drop < los + most else 0.0   # how fast the drop is going back
        if t is None:
            if drop is not None and a.x < drop:
                a.chosenSpeed = max(0.5, min(DEEP_BACKPEDAL_SHARE * a.topSpeed, dropV + (drop - a.x) * FOLLOW_GAIN))
                return (drop + dropV * 0.3, self.home)
            a.chosenSpeed = None
            return (a.x, self.home)
        mx, my = float(t.x), float(t.y)
        vx = float(getattr(t, 'vxs', 0.0))
        if self.cushion0 is None:
            self.cushion0 = max(1e-3, a.x - mx)
            self.runFrom = mx
        # across: the middle, until he reads where the passer is looking -- then that man's side of the field
        eyed = FS.readsTheEyes(a, field)
        if eyed is not None:
            self.eyed = eyed
        e = field.actors.get(self.eyed) if self.eyed else None
        if e is not None and not self._inLane(float(e.y)):
            e = None                                         # eyes on a man in somebody else's lane
        # ⚠️ HE SHADES TOWARD THE EYES, HE DOES NOT GO TO THEM (owner, 2026-10-13: *"make the safety only shade toward the
        # eyes"*). Sent all the way to the man being looked at, he was 5-9 yd across by the release and 6 over the target
        # (NFL Cover 1: 0.5-1.8 across, 8-11 over) -- the deep middle given up to a look. `DEEP_EYES_SHADE` of the way.
        ty = self.home + (float(e.y) - self.home) * DEEP_EYES_SHADE if e is not None else self.home
        # along: the room he lined up with, giving way as the deepest man runs (`DEEP_GIVE_SHARE`), over where that man
        # will be when he next looks
        look = float(getattr(a, 'reaction', 0.3) or 0.3)
        span = DEEP_GIVE_SHARE * self.cushion0
        cushion = self.cushion0 * math.exp(-max(0.0, mx - self.runFrom) / span)
        tx = mx + max(0.0, vx) * look + cushion
        # ⚠️ HE BACKPEDALS AT A PACE HE CAN HOLD, AND TURNS WHEN HIS SPOT RUNS AWAY FROM HIM FASTER -- the corner's
        # square rule (`CoverFollow._follow`), on his own spot: it moves at the deepest man's speed less the cushion he
        # gives up as he comes.
        spotV = max(0.0, vx) * (1.0 - cushion / span)
        if DEEP_TURNS_ON_THREAT:
            # ⚠️ HE STAYS SQUARE UNTIL THE DEEPEST MAN WOULD GET ON TOP OF HIM -- the follow corner's turn
            # (`CoverFollow._follow`): his man closing what is left between them in the time he needs to see it and get
            # his hips round. Turned as soon as his spot outran his backpedal, he was running away at 6.9 yd/s when the
            # ball came out (NFL Cover 1: giving ground at 3.0-3.8) and needed 0.9 s to stop before he could break on it
            # (NFL 0.4-0.55). Square, he gives ground at his backpedal and lets the cushion come down, as theirs does.
            closing = max(0.0, vx) - DEEP_BACKPEDAL_SHARE * a.topSpeed
            flip = look + math.pi / FS.turnRateOf(float(getattr(a, 'agility', 80.0)))
            if not self.turned and closing > 0.0 and (a.x - mx - FOLLOW_LEVEL) <= closing * flip:
                self.turned = True
        elif not self.turned and spotV > DEEP_BACKPEDAL_SHARE * a.topSpeed:
            self.turned = True
        gap = (mx + cushion) - a.x
        want = spotV + FOLLOW_GAIN * gap
        if not self.turned:
            want = min(want, DEEP_BACKPEDAL_SHARE * a.topSpeed)
            # ⚠️ HE GATHERS ON THE PASSER'S SET (owner: *"the gather on the QB's set"*): a simple reaction after he
            # sees him set (`PRESS_KEY_SHARE`, one cue, one response), square, he stops giving ground and sits on his
            # feet, ready to drive on the throw. Turned and running with a deep man he keeps running.
            if DEEP_GATHERS and FS.seesPasserSet(a, field):
                real = field.field if isinstance(field, FS.Picture) else field
                qb = real.get('qb')
                setAt = getattr(getattr(qb, 'objective', None), 'setAt', None)
                if setAt is not None and real.clock - setAt >= FS.PRESS_KEY_SHARE * float(getattr(a, 'reaction', 0.3) or 0.3):
                    want = 0.0
                    tx = a.x
        # going across is not giving ground: the pace covers both, the faster of the two he needs
        want = max(want, min(abs(ty - a.y) * FOLLOW_GAIN, a.topSpeed))
        if drop is not None:
            # never shallower than his drop: he keeps giving ground to it, gathered or not
            if tx < drop:
                tx = drop + dropV * 0.3
                want = max(want, min(DEEP_BACKPEDAL_SHARE * a.topSpeed if not self.turned else a.topSpeed,
                                     dropV + max(0.0, drop - a.x) * FOLLOW_GAIN))
        elif self.laneY is not None and DEEP_LANE_FLOOR:
            floor = FS.DEEP_HELP_DEPTH
            if FS.DEEP_FITS_THE_FIELD:
                floor = min(floor, FS.deepRoom(los, FS.DEEP_THROW_ROOM_SHARE))
            tx = max(tx, los + floor)    # a deep lane is deep (`DEEP_LANE_FLOOR`), in the field there is
        a.chosenSpeed = max(0.5, want)
        self.phase = 'eyes' if e is not None else 'run' if self.turned else 'deep'
        return (tx, ty)

    def facing(self, a, field, at):
        # square, his hips and eyes on the passer; on the ball, toward where he is going
        if self.phase == 'ball':
            # ⚠️ AT THE SPOT HE BREAKS FOR, NOT HIS FEET -- the follow corner's (`CoverFollow.facing`). Left to follow
            # his feet, a safety still giving ground when the ball came out swung his hips round to his own end zone
            # before he could stop, and broke on a post a second after the release (NFL 0.55): square, he plants and
            # drives, the backpedal-and-drive movement (`drills.backpedalDrill`).
            t = a.heldTarget
            if t is None:
                return None
            dx, dy = t[0] - a.x, t[1] - a.y
            n = math.hypot(dx, dy)
            return (dx / n, dy / n) if n > 1e-6 else None
        if self.turned:
            # ⚠️ TURNED, HE OPENS, HE DOES NOT TURN HIS BACK: hips across the field toward the deepest man's side, running
            # down it sideways -- the body's own lateral run (`FS.FACING_LATERAL`, 75% of his top) -- with the passer
            # still in front of his eyes. Turned straight round, the passer was behind him, he never saw the ball leave,
            # and broke on it 1.1-2.0 s after the release (NFL 0.5, and 56% already running at it on a go).
            t = self._deepest(field)
            side = (1.0 if t.y >= a.y else -1.0) if t is not None else 1.0
            return (0.0, side)
        qb = field.get('qb')
        if qb is None:
            return None
        dx, dy = qb.x - a.x, qb.y - a.y
        n = math.hypot(dx, dy)
        return (dx / n, dy / n) if n > 1e-6 else None

    def look(self, a, field, at):
        # turned, his head stays back on the passer as far as it turns (`HEAD_TURN_DEGREES`); on the ball, the ball
        b = field.ball
        if self.phase == 'ball' and b is not None:
            bx, by, _bz = b.pos()
            dx, dy = bx - a.x, by - a.y
        else:
            qb = field.get('qb')
            if qb is None:
                return None
            dx, dy = qb.x - a.x, qb.y - a.y
        n = math.hypot(dx, dy)
        return (dx / n, dy / n) if n > 1e-6 else None

    def cruise(self, a, field):
        return None

    def arrive(self, a, field) -> bool:
        return False


# ⚠️ A CORNER IN A DEEP LANE PLAYS THE MAN IN FRONT OF HIM (owner, 2026-10-20: *"yes, build it"*, medium completions). The
# lane job keeps a man over the DEEPEST receiver in his lane, which is a safety's job; a Cover 3 / Cover 4 corner sat 12.0
# yd deep at the throw with his nearest receiver at 6.4, 6.7 yd from him (NFL 2023, BDB 2026: 10.6, 8.1, 3.8), and zone
# windows at 10-20 air yards were a yard wider than the NFL's (`bdb2026_release_window.py`). The NFL's deep-third and
# quarters corners match the route in front of them: carry him if he goes deep, close on him if he breaks off. So he
# takes the receiver in front of him at the snap -- the one nearest the middle of his lane across -- and plays him with
# the follow corner's technique (`CoverFollow`, fitted to the NFL's man coverage) while that man stays in his lane;
# out of it (a crosser gone inside, or no man at all) he plays the lane (`CoverDeep`).
# ⚠️ BUILT AND OFF. It does what it is for -- zone windows at the release 10-15 / 15-20 / 20+ air yards 4.2 / 4.6 / 4.3
# -> 3.1 / 2.9 / 1.9 yd (NFL 3.1 / 3.2 / 2.4), the corner nearest the target 53% at 2.3 yd (55% at 2.8) -- but the
# league moves with it: completion 62.5 -> 59.0% (64.7), interceptions 2.27 -> 2.94% (2.35), 10-15 air 66.6 -> 62.7
# (55.6) and 15-20 55.7 -> 46.6 (53.2). With the catch at the defender's arrival taken off (`CATCH_HIT_AT_CATCH`,
# `CATCH_FOOTSTEPS` -- they charge again what the contested roll decides) completion is 64.1 but short throws rise
# (0-5 79.5, NFL 73.0) and 10-15 is 68.4. Neither beats what is on; the medium gap is not only the windows.
DEEP_CORNER_MATCH = os.environ.get('FLOOS_DEEP_CORNER_MATCH', '0') not in ('0', 'False')


class CoverDeepMatch(FS.Objective):
    """A corner's deep lane: the man in front of him while he is in the lane, the lane otherwise."""
    looksLike = 'DeepHelp'

    def __init__(self, deep):
        self.deep = deep
        self.follow = None
        self.mark = None
        self._picked = False

    def _pick(self, a, field):
        self._picked = True
        los = getattr(field, 'los', 0.0)
        men = [t for t in field.side(FS.OFFENSE) if t.slot in ('wr1', 'wr2', 'te', 'rb') and t.x >= los - 2.0
               and self.deep._inLane(float(t.y))]
        if men:
            mid = self.deep.laneY if self.deep.laneY is not None else a.y
            self.mark = min(men, key=lambda t: abs(float(t.y) - mid)).slot
            self.follow = CoverFollow(mark=self.mark)

    def current(self, a, field):
        if not self._picked:
            self._pick(a, field)
        if self.follow is not None:
            m = field.actors.get(self.mark)
            if m is not None and FS.isJob(m, 'RunRoute') and self.deep._inLane(float(m.y)):
                return self.follow
        return self.deep

    @property
    def phase(self):
        return getattr(self.follow, 'phase', None) if self.follow is not None and self.follow.phase == 'ball' else self.deep.phase

    @property
    def turned(self):
        return self.deep.turned

    @property
    def eyed(self):
        return self.deep.eyed

    def _inLane(self, y):
        return self.deep._inLane(y)

    def _deepest(self, field):
        return self.deep._deepest(field)

    def intent(self, a, field):
        return self.current(a, field).intent(a, field)

    def target(self, a, field, at):
        return self.current(a, field).target(a, field, at)

    def facing(self, a, field, at):
        return self.current(a, field).facing(a, field, at)

    def look(self, a, field, at):
        return self.current(a, field).look(a, field, at)

    def cruise(self, a, field):
        return self.current(a, field).cruise(a, field)

    def arrive(self, a, field) -> bool:
        return self.current(a, field).arrive(a, field)


# ── Carry and Tackle as a cheap score and a roll (owner, 2026-10-14: *"do carry and tackle as dice"*) ─────────────────
# ⚠️ PHYSICS FOR WHAT YOU SEE, DICE FOR WHAT HE DECIDES. The skills above forecast every defender against every line (a
# Carry look was 22 ms, a Tackle look 1.6 ms -- ~85 ms of a dropback with both on, and production is 2.45x slower than
# the laptop). These keep each skill's shape -- the lines he can see, the call he follows until something is clearly
# better, the speed he can still cut at, a planted cut; the tackler's breakdown, the read of a side, the lead on a man
# he is chasing -- and put a race and a roll where the forecast was.
DICE_LANES = (-75, -50, -25, 0, 25, 50, 75)        # degrees off downfield he weighs
DICE_PLANT_COST = os.environ.get('FLOOS_DICE_PLANT_COST', '0') not in ('0', 'False')   # (`CarryDice`)
# ...and a man who has it off a catch pays it (owner, 2026-10-26: *"receivers cant just be stopping once they catch the ball.
# they need to continue their momentum"*): only him, so the run game -- fitted with its own cuts as they are -- is untouched
CATCH_KEEPS_MOMENTUM = os.environ.get('FLOOS_CATCH_MOMENTUM', '1') not in ('0', 'False')
DICE_LANE_YARDS = (2.0, 4.0, 7.0, 11.0, 16.0)      # where down each lane he asks who gets there first
DICE_LANE_TEMP = 1.5                               # yards of worth that make a lane e times likelier, at vision 80
DICE_LANE_SCORES_WIN = os.environ.get('FLOOS_LANE_SCORES', '1') not in ('0', 'False')   # (`_diceLane`)
DICE_LANE_SCORES = 10.0                            # a lane into the end zone: this over the open field's worth
DICE_LANE_PAST = 20.0                              # a lane nobody reaches is worth this, straight downfield
DICE_LANE_DOWNFIELD = os.environ.get('FLOOS_LANE_DOWNFIELD', '1') not in ('0', 'False')   # ...times its downfield share
DICE_ANGLE_SD = 0.25                               # the spread of a chaser's lead, share of the time to the meeting, at 60
PURSUIT_LEADS_LAUNCH = os.environ.get("FLOOS_PURSUIT_LEADS_LAUNCH", "1") not in ("0", "False")   # ...by the carrier's launch, not his speed now
PURSUIT_TRUE_INTERCEPT = True   # a chaser leads the carrier to the true intercept, by the goal line (`TackleDice._target`)
DICE_READ_RIGHT = 0.75                             # face to face, the chance he takes the side the runner goes, at 80
DICE_PLANTS = os.environ.get('FLOOS_DICE_PLANTS', '1') not in ('0', 'False')   # a hard change of lane is planted
# ⚠️ A CARRIER RUNS AT A PACE UNTIL HE IS IN A RACE (owner, 2026-10-14: *"yes build the carry pace"*). NFL 2018 catches
# with nobody within 5 yd (BDB 2021, `bdb_window.py`): the catcher runs about 5 yd/s for the next two seconds (6.7 off a
# deep ball) -- he does not sprint; the sim's sprinted to 6.4-9.5. He runs at `CARRY_PACE_YPS` while a live defender is
# in front of him within `CARRY_PACE_FRONT_YARDS` -- a man he has to beat -- and flat out once nobody is. ⚠️ MEASURED AND
# LEFT OFF: yards after the catch at 10-15 air 11.9 -> 10.7-11.4 (NFL 3.4) while runs' 20+ fell 2.3 -> 0.5-0.9% (NFL 2.3).
# The long catches are made with NOBODY in front of the catcher (the deep coverage too shallow, and some routes caught
# behind everyone), where a pace has nothing to set up against. Kept, switched off, for after the coverage is fixed.
CARRY_PACE = os.environ.get('FLOOS_CARRY_PACE', '0') not in ('0', 'False')   # OFF: measured, not the yards-after fix (below)
CARRY_PACE_YPS = float(os.environ.get('FLOOS_CARRY_PACE_YPS', '5.0'))
CARRY_PACE_FRONT_YARDS = float(os.environ.get('FLOOS_CARRY_PACE_FRONT', '10.0'))   # a man ahead within this is to beat
# ⚠️ A BLOCKED DEFENDER IS A MAN WHO WILL COME OFF HIS BLOCK, NOT A POST (owner, 2026-10-31, the COL/SND film Q2 8:32: *"the
# ball carrier runs right at a defender being blocked, the defender sheds the block and makes the tackle ... theres lots of
# room along the side line to cut around"*; *"runners should rate lanes with nobody in them higher than ones with a blocked
# defender"*). The lanes counted an engaged man only as a body to miss, so a lane 3.5 yd past a blocked corner read as wide
# open -- worth the same as one with nobody near it -- and the tight end took it; the corner shed half a second later and
# met him. He is raced like any defender, from `CARRY_SHED_SECONDS` later: the median time a block a carrier can see has
# left in it (light games, 78k looks during carries, a third still on at the whistle: 0.5 s, linemen and the open field
# alike). He stays a body in the lane too.
CARRY_SEES_THE_SHED = os.environ.get('FLOOS_CARRY_SHED', '1') not in ('0', 'False')
CARRY_SHED_SECONDS = float(os.environ.get('FLOOS_CARRY_SHED_SECONDS', '0.5'))


def _rng(pic):
    """The play's own dice (`FieldState.rng`), so a seeded play replays; Python's if there is none."""
    r = getattr(getattr(pic, 'field', pic), 'rng', None)
    if r is None:
        import random as r
    return r


# ⚠️ HANDS ARE NOT A BODY, IN THE DICE LANES TOO (owner, 2026-11-02: *"it feels like ball carriers routinely choose paths
# that run straight towards defenders. most punts this happens"*, then *"start with C"*). A lane ended wherever a man could
# get an ARM to it, so a lane straight at him and one slipping past him at arm's length both ended at his reach and scored
# alike -- and running into the coverage, which gains the most ground before that reach, won. Measured over 16 real-league
# games: with the nearest free man 5-8 yd in front the lane went within 15 degrees of him 13% of the time, against 17% for a
# lane picked blind; on designed runs the free tackler was square in the runner's path 60% of the time (NFL 22%,
# `bdb2019_first_contact.py`). The engine holds a man with its body only once the body is on him (`BODY_ON_YARDS`); hands
# alone are an arm, which a runner going by tears out of -- the rule the Carry skill's value already reads
# (`value.HANDS_ODDS`, owner 2026-10-09). So here: his body on the lane is the tackle there; only his hands is a chance at
# `HANDS_ODDS`, and the rest of the lane, past that man, counts for the miss. Slowing the runner instead (the set-up from
# the handoff, the traffic pace) was measured first and left the square hits at ~60% while costing the run game.
DICE_LANE_HANDS = os.environ.get('FLOOS_LANE_HANDS', '1') not in ('0', 'False')
# ...raced every yard: whether his body or only his hands get to a lane is a half-yard question, and the five points
# (`DICE_LANE_YARDS`) put a man 2.0 yd off the lane worth more than one 2.5 yd off. A man beaten for his hands rejoins
# from where he grabbed, and his next contact is his body (`value`'s rule), not another arm.
DICE_LANE_HANDS_YARDS = tuple(float(y) for y in range(1, 17))


def _bodyLater(a, ux, uy, run, s, m, goalX):
    """Does man `m` get his BODY onto the lane at a point past `s` that the runner has not yet gone by him at?"""
    dx, dy, top, react, _reach = m
    along = (dx - a.x) * ux + (dy - a.y) * uy
    for s2 in DICE_LANE_HANDS_YARDS:
        if s2 <= s:
            continue
        if s2 > along + FS.BODY_ON_YARDS or a.x + ux * s2 >= goalX:
            return False
        px, py = a.x + ux * s2, a.y + uy * s2
        if react + max(0.0, math.hypot(px - dx, py - dy) - FS.BODY_ON_YARDS) / max(1.0, top) <= s2 / max(0.5, run):
            return True
    return False


def _diceLane(a, h, live, obstacles, goalX, halfWidth, who=False, past=0.0):
    """Yards down lane `h` (degrees) before somebody he sees gets to it first (and, `who`, that man -- None if nobody
    does). `past`: how far down the lane to start (a man whose hands it got by, `DICE_LANE_HANDS`)."""
    r = math.radians(h)
    ux, uy = math.cos(r), math.sin(r)
    run = max(math.hypot(a.vxs, a.vys), 0.8 * a.topSpeed)
    last = 0.0
    for s in (DICE_LANE_HANDS_YARDS if DICE_LANE_HANDS else DICE_LANE_YARDS):
        if s <= past:
            last = ux * s
            continue
        px, py = a.x + ux * s, a.y + uy * s
        if px >= goalX:
            # ⚠️ IN THE END ZONE BEFORE ANYBODY GETS TO HIM IS THE BEST LANE THERE IS (owner, 2026-10-15, seeds 20261087,
            # 20261079: *"the TE is home free to the endzone, but for some reason slows up and angles towards the
            # sideline"*). Worth only its yards to the goal, a straight run in from the 15 scored 15 while a slant that
            # never reached the line in sixteen yards scored the open field's 20 -- so he planted, turned away and was run
            # down at the 2.
            y = (DICE_LANE_PAST + DICE_LANE_SCORES) if DICE_LANE_SCORES_WIN else goalX - a.x
            return (y, None) if who else y
        if abs(py) >= halfWidth:
            return (max(0.0, px - a.x), None) if who else max(0.0, px - a.x)
        if any((px - ox) ** 2 + (py - oy) ** 2 < rr * rr for ox, oy, rr in obstacles):
            return (max(0.0, last), None) if who else max(0.0, last)
        tr = s / max(0.5, run)
        for m in live:
            dx, dy, top, react, reach = m
            dist = math.hypot(px - dx, py - dy)
            if react + max(0.0, dist - reach) / max(1.0, top) <= tr:
                y = max(0.0, last) + V.AFTER_CONTACT_YARDS
                if DICE_LANE_HANDS and react + max(0.0, dist - FS.BODY_ON_YARDS) / max(1.0, top) > tr:
                    if _bodyLater(a, ux, uy, run, s, m, goalX):
                        continue                    # he gets his body in front of him further on: he waits for that
                    # only his hands get there: an arm, which holds him a fifth of the time -- otherwise the lane goes on,
                    # and that man comes again once he has regathered (`value.HANDS_MISS_*`: in front of him, or beside)
                    ahead = (dx - a.x) * ux + (dy - a.y) * uy > s
                    again = tr + (V.HANDS_MISS_FRONT_SECONDS if ahead else V.HANDS_MISS_BEHIND_SECONDS)
                    gx, gy = px + (dx - px) * reach / max(reach, dist), py + (dy - py) * reach / max(reach, dist)
                    rest = _diceLane(a, h, [o if o is not m else (gx, gy, top, again, FS.BODY_ON_YARDS) for o in live],
                                     obstacles, goalX, halfWidth, past=s)     # and his next contact is his body
                    y = V.HANDS_ODDS * y + (1.0 - V.HANDS_ODDS) * max(y, rest)
                return (y, m) if who else y
        last = px - a.x
    # ⚠️ A LANE NOBODY REACHES IS WORTH ITS GROUND DOWNFIELD, NOT A FLAT 20 (owner, 2026-10-22, film: *"the runner is home
    # free to the endzone but slows down and lets the defenders tackle them"*). Flat, a lane 75 degrees off downfield tied
    # the straight one whenever both were clear, so when a pursuer closed on his lane he re-rolled among the ties, could
    # take the near-sideways one, planted for it (a 100-degree turn at 10 yd/s) and was run down from behind -- the
    # 2026-10-15 fix covered only a runner already within the lanes' reach of the goal line. Worth its downfield share,
    # an open lane straight at the goal stays 20 and the 75-degree one is 5.
    past = DICE_LANE_PAST * max(0.0, ux) if DICE_LANE_DOWNFIELD else DICE_LANE_PAST
    return (past, None) if who else past


class CarryDice(Carry):
    """The Carry skill as a score and a roll (`DICE_LANES`): each look he races the defenders he can see to points down a
    few lanes in his view, and picks one with odds by what each is worth -- surer with vision."""
    looksLike = 'Carry'
    choosesMoves = False         # the engine's moves are his again (`electMove`)

    def _target(self, a, pic, at):
        a.turnGrip = None
        me = pic.viewer
        live, obstacles = [], []
        for s in pic.everyone():
            if s.slot == me.slot:
                continue
            if s.side == FS.DEFENSE and not getattr(s, 'engagedWith', None) and pic.rating(s.slot, 'dummy', 0.0) <= 0.5:
                live.append((s.x, s.y, pic.rating(s.slot, 'topSpeed', 8.0),
                             owedReaction(pic.rating(s.slot, 'reaction', 0.25)),
                             2.0 * FS.BODY_RADIUS + FS.armsOf(pic.rating(s.slot, 'reach', 80.0))))
            elif getattr(s, 'engagedWith', None) or math.hypot(s.vxs, s.vys) < 2.0:
                # ⚠️ A BLOCK IS A WALL; A MAN RUNNING AHEAD OF HIM IS NOT (2026-10-14): a lead blocker going upfield is
                # someone to follow, and counting him as a body standing in the lane shut every lane up behind a screen
                obstacles.append((s.x, s.y, 2.0 * FS.BODY_RADIUS))
                if (CARRY_SEES_THE_SHED and s.side == FS.DEFENSE and getattr(s, 'engagedWith', None)
                        and pic.rating(s.slot, 'dummy', 0.0) <= 0.5):
                    # ...and the man in the block gets off it (`CARRY_SHED_SECONDS`)
                    live.append((s.x, s.y, pic.rating(s.slot, 'topSpeed', 8.0),
                                 owedReaction(pic.rating(s.slot, 'reaction', 0.25)) + CARRY_SHED_SECONDS,
                                 2.0 * FS.BODY_RADIUS + FS.armsOf(pic.rating(s.slot, 'reach', 80.0))))
        # where his eyes can be now: upfield, as far as his neck turns from his hips (`look`) -- he turns his head as he
        # decides, he does not have to wait a step for it
        eyes = FS.headToward(a.fx, a.fy, (1.0, 0.0))
        worth = {h: _diceLane(a, h, live, obstacles, self.goalX, self.halfWidth)
                 for h in linesInView(a, DICE_LANES, look=eyes)}
        if DICE_PLANT_COST or (CATCH_KEEPS_MOMENTUM and getattr(self, 'caught', False)):
            # ⚠️ A LANE HE HAS TO STOP TO TURN ONTO COSTS HIM THE STOP (owner, 2026-10-26, the film: *"the receiver makes the
            # catch on a crossing route and just stops after the catch, why?"*). Every lane was scored as if he were already
            # on it, so a receiver caught running across chose straight upfield -- a 90-degree turn -- and planted for it to
            # a standstill while the man trailing him closed. The plant costs the ground he loses braking to his plant speed
            # and getting back up to speed: (speed - plant)^2 / grip, the `Carry` skill's own `plant` reckoning.
            sp0 = math.hypot(a.vxs, a.vys)
            if sp0 > 0.5:
                g = FS.gripAt(a.agility, sp0) * max(0.05, min(1.0, a.push))
                cur0 = math.atan2(a.vys, a.vxs)
                for h0 in list(worth):
                    turn0 = abs(_wrap(math.radians(h0) - cur0))
                    if turn0 > 1e-3:
                        vp = g * CUT_TURN_SECONDS / turn0
                        if vp < sp0:
                            worth[h0] -= (sp0 - vp) ** 2 / max(1.0, g)
        if self.track and (self.trackUntilX is None or a.x < self.trackUntilX):
            while len(self.track) > 1 and (a.x - self.track[0][0]) ** 2 + (a.y - self.track[0][1]) ** 2 < 1.0:
                self.track.pop(0)
            tx, ty = self.track[0]
            call = _diceLane(a, math.degrees(math.atan2(ty - a.y, tx - a.x)), live, obstacles, self.goalX,
                             self.halfWidth)
            self.callWorth = call
            if max(worth.values()) <= call + callMargin(a):
                a.chosenSpeed = None
                return self.track[0]
            self.track = []
            self.leftCall = pic.clock
        cur = None
        if self.heading is not None:
            cur = _diceLane(a, self.heading, live, obstacles, self.goalX, self.halfWidth)
        best = max(worth.values())
        if cur is None or best > cur + CARRY_SWITCH_YARDS:
            skill = max(0.0, min(1.0, (float(getattr(a, 'vision', 80.0)) - 60.0) / 40.0))
            temp = DICE_LANE_TEMP * (1.5 - skill)
            w = {h: math.exp((y - best) / max(0.1, temp)) for h, y in worth.items()}
            roll = _rng(pic).random() * sum(w.values())
            for h, x in w.items():
                roll -= x
                if roll <= 0.0:
                    break
            self.heading, self.worth, self.since = float(h), worth[h], pic.clock
        else:
            self.worth = cur
        h = math.radians(self.heading)
        sp = math.hypot(a.vxs, a.vys)
        turn = abs(_wrap(h - math.atan2(a.vys, a.vxs))) if sp > 0.5 else 0.0
        cap = None
        if turn > 1e-3 and DICE_PLANTS:
            plant = FS.gripAt(a.agility, sp) * max(0.05, min(1.0, a.push)) * CUT_TURN_SECONDS / turn
            cap = plant if plant < sp else None
        if CARRY_PACE:
            # a man in front of him to beat: he paces; nobody ahead within reach (a chase, or gone): he runs
            ch, sh = math.cos(h), math.sin(h)
            if any(0.0 < (dx - a.x) * ch + (dy - a.y) * sh and math.hypot(dx - a.x, dy - a.y) <= CARRY_PACE_FRONT_YARDS
                   for dx, dy, _t, _r, _re in live):
                cap = min(cap, CARRY_PACE_YPS) if cap is not None else CARRY_PACE_YPS
        a.chosenSpeed = cap
        return (a.x + AIM_YARDS * math.cos(h), a.y + AIM_YARDS * math.sin(h))


PURSUIT_CONTAIN = os.environ.get('FLOOS_PURSUIT_CONTAIN', '1') not in ('0', 'False')
PURSUIT_COMMITS = os.environ.get('FLOOS_PURSUIT_COMMITS', '1') not in ('0', 'False')   # at the man he keeps his line (`TackleDice._target`)
COMMIT_MIN_SPEED = 4.0           # yd/s: running, not shuffling
COMMIT_EXTRA_YARDS = 0.5         # ...within his dive range and this
COMMIT_TURN_COS = math.cos(math.radians(45.0))   # ...and the lead would turn him more than this   # chasers keep him in front (`TackleDice._target`)


def _meetOnLine(a, cx, cy, ux, uy, v0, a0, ctop, top, reach, goalX):
    """Where `a`, at his top speed, first gets his reach on a carrier running from (cx, cy) along (ux, uy), from `v0` on his
    launch to `ctop` -- or, failing that, where the carrier crosses the goal line. (seconds, yards along the line) or None."""
    tt = 0.05
    while tt <= 8.0:
        dd = FS.launchAdvance(v0, a0, ctop, tt)[0]
        px, py = cx + ux * dd, cy + uy * dd
        if math.hypot(px - a.x, py - a.y) <= top * tt + reach:
            return (tt, dd)
        if goalX is not None and ux > 0.1 and px >= goalX:
            return (tt, dd)                   # he cannot catch him in the field: he runs at the goal line
        tt += 0.05
    return None


class TackleDice(Tackle):
    """The Tackle skill as a lead and a roll: he runs at where the runner will be by the time he gets there, with his
    angle's error rolled by his instinct; face to face he breaks down and takes a side -- the right one by the runner's
    cue and his own read."""
    looksLike = 'Tackle'

    def _target(self, a, pic, at):
        car = pic.carrier()
        if car is None:
            return None
        cx, cy = car.x, car.y
        d = math.hypot(cx - a.x, cy - a.y)
        reach = 2.0 * FS.BODY_RADIUS + FS.armsOf(getattr(a, 'reach', 80.0))
        skill = max(0.0, min(1.0, (FS.experienced(a, getattr(a, 'instinct', 80.0)) - 60.0) / 40.0))
        cs = math.hypot(car.vxs, car.vys)
        toMe = ((a.x - cx) * car.vxs + (a.y - cy) * car.vys) / max(1e-6, cs * d) if cs > 0.5 and d > 1e-6 else -1.0
        if TACKLE_FRESH_CATCH_UPFIELD and cs < TACKLE_FRESH_SPEED and d > 1e-6:
            # ⚠️ A MAN JUST OFF A CATCH IS GOING UPFIELD, WHATEVER HE IS DRIFTING (owner, 2026-12-08, game 291 Q2 7:13: *"the
            # safety coming to help took a bad angle which let the receiver slip past and they ran for a touchdown"*). Read
            # off his velocity alone, a hitch caught drifting toward the sideline was going AWAY from the safety in front of
            # him, so the safety came in flat out (8.6 yd/s), the receiver turned up past him and he dove at 1.4 yd and
            # missed: 91 yards. Slow, the carrier is read by the way he will go -- at the goal line -- and a man in front of
            # him breaks down (`closeCap`) and squares up, as for a runner coming at him.
            toMe = max(toMe, (a.x - cx) / d)
        if toMe > TACKLE_HEAD_ON_COS:
            sp = math.hypot(a.vxs, a.vys)
            g = FS.gripAt(a.agility, sp) * max(0.05, min(1.0, a.push))
            square = g * CUT_TURN_SECONDS / TACKLE_SQUARE_RADIANS
            self.closeCap = math.sqrt(square * square + 2.0 * g * max(0.0, d - reach - 1.0))
            if d <= READ_YARDS:
                self.reading, self.heading, self.chasing = True, None, False
                if self.side is None and d <= READ_YARDS * 0.5:
                    ux, uy = (cx - a.x) / max(1e-6, d), (cy - a.y) / max(1e-6, d)
                    cue = car.vxs * -uy + car.vys * ux
                    right = 1 if cue >= 0.0 else -1
                    odds = DICE_READ_RIGHT + 0.2 * (skill - 0.5) + (0.15 if abs(cue) >= readCue(a) else 0.0)
                    self.side = right if _rng(pic).random() < min(0.97, odds) else -right
                    self.committedAt = pic.clock
                # where the two of them meet: closing at his breakdown and the runner's speed toward him
                closing = max(1.0, min(a.topSpeed, self.closeCap) + max(0.0, toMe) * cs)
                tm = max(0.0, d - reach) / closing
                mx, my = cx + car.vxs * tm, cy + car.vys * tm
                if self.side is not None:
                    ux, uy = (cx - a.x) / max(1e-6, d), (cy - a.y) / max(1e-6, d)
                    return (mx - uy * self.side * 0.6, my + ux * self.side * 0.6)
                return (mx, my)
        self.reading, self.side = False, None
        if d <= TACKLE_CLOSE_YARDS:
            self.heading, self.chasing = None, False
            # ⚠️ AT THE MAN, HE KEEPS HIS LINE AND LUNGES (owner, 2026-12-07, game 161's late pick six: *"the players that
            # pursued the ball carrier seemed to slow down as they reached in front of them and then attempted a last
            # ditch dive. it didnt look natural"*). Aiming a step ahead of a runner drawing level with him swung his aim
            # round as the man went by: a 50-110 degree turn in the last two yards, bled off his grip, so he dove at
            # 4-7 yd/s from 9+. Inside his dive range, with the man going across him, he commits: he runs on through
            # where he is going and the contest takes him or his lunge at the closest point (`contestCarrier`).
            sp = math.hypot(a.vxs, a.vys)
            lx, ly = cx + car.vxs * 0.3, cy + car.vys * 0.3
            if PURSUIT_COMMITS and sp >= COMMIT_MIN_SPEED and d <= reach + FS.DIVE_EXTRA_REACH + COMMIT_EXTRA_YARDS:
                wx, wy = lx - a.x, ly - a.y
                wn = math.hypot(wx, wy)
                if wn > 1e-6 and (wx * a.vxs + wy * a.vys) / (wn * sp) < COMMIT_TURN_COS:
                    return (a.x + a.vxs / sp * 3.0, a.y + a.vys / sp * 3.0)
            return (lx, ly)
        top = max(1.0, float(getattr(a, 'topSpeed', 8.0)))
        t = d / top
        for _ in range(2):
            px, py = cx + car.vxs * t, cy + car.vys * t
            t = max(0.0, math.hypot(px - a.x, py - a.y) - reach) / top
        self.chasing = t > 3.0
        if PURSUIT_TRUE_INTERCEPT:
            # ⚠️ HE RUNS AT WHERE HE CAN MEET THE CARRIER, NOT TWO STEPS AHEAD OF HIM (owner, 2026-11-28, a 64-yard
            # catch-and-run: the defender *"never made an attempt to cut the angle"*). The lead above is two steps of a
            # fixed-point guess capped at 3 s: measured on 20+ yard catch-and-runs, chasers ran 14 deg off the carrier's line
            # against an ideal 22 (NFL, BDB 2021: 29 against 30.5). Now the earliest moment his top speed and his reach
            # meet the carrier's path -- |C + V t - A| = top t + reach -- and no later than the carrier's goal line, so a
            # chaser who cannot catch him in the field still runs at the line. His instinct's aiming error stays.
            ax, ay = cx - a.x, cy - a.y
            A = cs * cs - top * top
            B = 2.0 * (ax * car.vxs + ay * car.vys) - 2.0 * top * reach
            C = ax * ax + ay * ay - reach * reach
            ti = None
            if abs(A) < 1e-9:
                ti = -C / B if B < 0.0 else None
            else:
                disc = B * B - 4.0 * A * C
                if disc >= 0.0:
                    r = math.sqrt(disc)
                    ts = sorted(x for x in ((-B - r) / (2.0 * A), (-B + r) / (2.0 * A)) if x > 1e-6)
                    ti = ts[0] if ts else None
            if PURSUIT_LEADS_LAUNCH and cs > 0.5:
                # ⚠️ HE LEADS THE CARRIER BY THE SPEED HIS LEGS WILL STILL ADD (owner, 2026-12-02, game 592's 82-yard screen:
                # *"the defense had 4 players stacked in the middle ... they didnt really move enough"*). The solve above holds
                # the carrier at today's speed, and a man just off a catch is at 2-5 yd/s on his way to 9+: the safeties ran
                # flat across at a point he went straight past, up the sideline. Now the meeting is on his own launch along his
                # line, to his top as they rate him. Real league (2 seeds x 30): points 46.4 -> 43.4, YAC 5.10 -> 4.79 (NFL
                # 4.7), Y/A 7.11 -> 6.66, TDs from 50+ out 0.73 -> 0.58 a game, ypc unchanged (owner: "the drawbacks are fine").
                rate = (lambda n, dflt: float(pic.rating(car.slot, n, dflt))) if hasattr(pic, 'rating') else (
                    lambda n, dflt: float(getattr(car, n, dflt)))
                ctop = max(cs, rate('topSpeed', cs))
                if ctop > cs + 0.3 or PURSUIT_CONTAIN:
                    a0 = FS.launchOf(rate('agility', 80.0), rate('power', 80.0)) * FS.CARRIER_LAUNCH_SHARE
                    lines = [(car.vxs / cs, car.vys / cs, cs)]
                    if PURSUIT_CONTAIN and car.vys * car.vys > 0.01 * cs * cs:
                        # Owner, 2026-12-02: *"the defense needs to be better at containing instead of chasing"*.
                        # A chaser meets the carrier on the line he is running, and off a catch that is usually toward the
                        # sideline: when he turns upfield the chaser is behind him (probe, 20+ yd catch-and-runs: of the
                        # defenders in front at the catch, two in three were run past, mostly 5 yd inside and never within 2).
                        # He takes the deeper of that meeting and the one if the carrier turns straight upfield, at the
                        # speed he has going that way: the ball stays in front of him and the sideline does the rest.
                        # Real league (2 seeds x 30, against 5e63fbcc): points 45.8 -> 43.5, YAC 5.03 -> 4.74 (NFL 4.7),
                        # Y/A 7.04 -> 6.68, pick-sixes 0.28 -> 0.20 a game (NFL 0.10-0.17), runs unchanged.
                        lines.append((1.0, 0.0, max(0.0, car.vxs)))
                    best = None
                    for ux, uy, v0 in lines:
                        m = _meetOnLine(a, cx, cy, ux, uy, v0, a0, ctop, top, reach, self.goalX)
                        if m is not None and (best is None or cx + ux * m[1] > cx + best[0] * best[2]):
                            best = (ux, uy, m[1], m[0], v0)
                    if best is not None:
                        ux, uy, _d, meet, v0 = best
                        t = meet * max(0.2, 1.0 + _rng(pic).gauss(0.0, DICE_ANGLE_SD * (1.0 - skill)))
                        dd = FS.launchAdvance(v0, a0, ctop, t)[0]
                        self.heading = None
                        return (cx + ux * dd, cy + uy * dd)
            tg = (self.goalX - cx) / car.vxs if car.vxs > 0.5 else None
            if ti is None or (tg is not None and ti > tg):
                ti = tg if tg is not None else min(t, 3.0)
            t = max(0.0, ti)
        else:
            t = min(t, 3.0)
        t *= max(0.2, 1.0 + _rng(pic).gauss(0.0, DICE_ANGLE_SD * (1.0 - skill)))
        self.heading = None
        return (cx + car.vxs * t, cy + car.vys * t)


# ── Zone coverage as a skill (owner, 2026-10-14: *"yes continue"*) ───────────────────────────────────────────────────
# ⚠️ A ZONE IS A PLACE THAT BECOMES A MAN, AND WHICH MAN IS A ROLL. The old zone defender stood on his landmark until a
# receiver was inside its circle, then sat on the deepest one -- NFL 2023 against zone (`bdb2026_zone.py`): the target's
# nearest defender 4.3 yd off at the throw, 2.8 at the catch; the engine's 6.3 and 5.1. Here he picks up any receiver whose
# next moment (`ZONE_LOOK`) takes him into or near his area (`ZONE_REACH` radii), chosen by a roll weighted to the
# nearest and kept until that man leaves it; underneath he plays between his man and the passer (`ZONE_UNDER`), deep he
# plays over the top (`ZONE_OVER`), and he never strays more than `ZONE_LEASH` radii from his landmark. On the throw and
# on the passer's eyes, as before (`CoverZone`).
ZONE_LOOK = 0.4                  # seconds ahead a receiver is read into his area
ZONE_REACH = 1.3                 # radii from his landmark a receiver is his
ZONE_LEASH = 1.3                 # radii from his landmark he will go with him
ZONE_UNDER = 1.5                 # yards between his man and the passer, in an underneath zone
ZONE_OVER = 2.0                  # yards over the top, in a deep one
ZONE_DEEP_YARDS = 12.0           # a landmark this deep is a deep zone


ZONE_KEEPS_MOVING = os.environ.get('FLOOS_ZONE_MOVES', '1') not in ('0', 'False')   # (`CoverZoneSkill._settle`)
ZONE_SINK_UNDER = 3.0            # yards under the deepest route near his area he sinks to
ZONE_SINK_MAX = 6.0              # ...and no more than this past his landmark
ZONE_SINK_WIDTH = 4.0            # yards outside his area across the field a route still pulls him
ZONE_EYES_SHARE = 0.6            # how far across his area he works toward the passer's eyes
ZONE_SINK_IDLE = 3.0             # yards past his landmark he gains with nothing pulling him
ZONE_MIRROR_QB = 1.0             # ...and how much of the passer's move across the field he mirrors
ZONE_SETTLE_SPEED = 3.5          # yd/s: how fast he works an empty area


@dataclasses.dataclass
class CoverZoneSkill(FS.CoverZone):
    """Zone coverage: hold the landmark, pick up the man coming into the area by a roll, play him from the zone's side."""
    looksLike = 'CoverZone'

    def _settle(self, a, field, z):
        """⚠️ NOBODY IN HIS AREA, HE KEEPS WORKING (owner, 2026-12-07: *"when the defense is in zone, I often see defenders
        just standing in the open field with nobody near them, not doing anything"*). He held his landmark and stood: with no
        route runner within 10 yards, 44% of the sim's zone defenders were under 1 yd/s between a second after the snap and
        the throw. NFL 2023 (BDB 2026, zone, traditional dropbacks): 8%, median 3.1 yd/s -- and 80% of those moving are
        SINKING, 11% drifting to the nearest receiver, 5% toward the passer. He sinks under the deepest route near his
        area (`ZONE_SINK_UNDER` beneath it, no more than `ZONE_SINK_MAX` past his landmark) and works across toward the man
        the passer's eyes show him, within his area (`ZONE_EYES_SHARE` of its radius)."""
        lx, ly = z.landmark
        deep = lx
        for t in field.side(FS.OFFENSE):
            if FS.isJob(t, 'RunRoute', 'CheckRelease') and abs(t.y - z.y) <= z.radius + ZONE_SINK_WIDTH:
                deep = max(deep, t.x - ZONE_SINK_UNDER)
        # with no route pulling him he still gains depth (`ZONE_SINK_IDLE`): NFL zone defenders with nobody near are sinking
        tx = min(max(deep, lx + ZONE_SINK_IDLE), lx + ZONE_SINK_MAX)
        span = z.radius * ZONE_EYES_SHARE
        e = FS.readsTheEyes(a, field)
        m = field.get(e) if e else None
        if m is not None:
            ty = z.y + max(-span, min(span, m.y - z.y))
        else:
            # ...and with no stare to read he mirrors the passer across the field: where the passer goes, the throw goes
            q = field.get('qb')
            ty = z.y + max(-span, min(span, q.y * ZONE_MIRROR_QB)) if q is not None else ly
        # at a working pace, not a sprint: nobody is threatening him yet (NFL median 2.8-3.1 yd/s); the next job resets it
        a.chosenSpeed = ZONE_SETTLE_SPEED
        return (tx, ty)

    def target(self, a, field, at):
        # ⚠️ HIS OWN PACE, NOT THE LAST JOB'S (owner, 2026-10-27, the SFP/PHI film Q1 10:06: *"the corner lets the receiver go"*).
        # This job sets no speed, so the cap his read-step job left (`_follow`, 0.5 yd/s while he squared up to his man)
        # rode on with him into the zone: a Cover 2 corner walked at half a yard a second for the whole play, the ball
        # in the air included. A zone defender runs as his steering asks.
        a.chosenSpeed = None
        onBall = FS.playTheBall(a, field)
        if onBall is not None:
            return onBall
        chase = FS.chaseBall(a, field)
        if chase is not None:
            return chase
        z = self.zone
        if z is None:
            return None
        eyed = FS.readsTheEyes(a, field)
        if eyed is not None:
            e = field.get(eyed)
            if e is not None and math.hypot(e.x - z.x, e.y - z.y) <= z.radius * FS.EYES_ZONE_REACH:
                self.entered = eyed
                return (e.x + e.vx, e.y + e.vy)
        reach = z.radius * ZONE_REACH
        near = {}
        for t in field.side(FS.OFFENSE):
            if not FS.isJob(t, 'RunRoute', 'CheckRelease'):
                continue
            px, py = t.x + t.vxs * ZONE_LOOK, t.y + t.vys * ZONE_LOOK
            d = math.hypot(px - z.x, py - z.y)
            if d <= reach:
                near[t.slot] = (t, px, py, d)
        if self.entered not in near:
            if FS.ZONE_CARRY and self.entered is not None and not near:
                # he carries a vertical out of his area until it is somebody else's (`field_state.ZONE_CARRY`): sinking under
                # the man he had while nobody else comes in, to `ZONE_CARRY_YARDS` past his zone's depth
                m = field.get(self.entered)
                if (m is not None and z.x < m.x <= z.x + FS.ZONE_CARRY_YARDS + FS.ZONE_CARRY_RELEASE
                        and abs(m.y - z.y) <= z.radius + FS.ZONE_CARRY_WIDTH):
                    return (min(m.x - FS.ZONE_CARRY_UNDER, z.x + FS.ZONE_CARRY_YARDS), m.y)
            self.entered = None
            if near:
                w = {sl: math.exp(-v[3] / max(0.5, z.radius * 0.5)) for sl, v in near.items()}
                roll = _rng(field).random() * sum(w.values())
                for sl, x in w.items():
                    roll -= x
                    if roll <= 0.0:
                        self.entered = sl
                        break
        if self.entered is None:
            return self._settle(a, field, z) if ZONE_KEEPS_MOVING else z.landmark
        t, px, py, _d = near[self.entered]
        qb = field.get('qb')
        if z.x - getattr(field, 'los', 0.0) >= ZONE_DEEP_YARDS or qb is None:
            sx, sy = px + ZONE_OVER, py                          # over the top
        else:
            dx, dy = qb.x - px, qb.y - py                        # between him and the passer
            n = math.hypot(dx, dy) or 1.0
            sx, sy = px + dx / n * ZONE_UNDER, py + dy / n * ZONE_UNDER
            if FS.ZONE_HOLDS_DEPTH:
                # ⚠️ ...AT HIS DEPTH, NOT DOWNHILL AT A MAN COMING UP THE FIELD AT HIM (2026-10-27): under a vertical coming at
                # him the point between the man and the passer is near the line, and a flat corner ran from six yards to
                # two to meet it -- then turned to chase as the man went by. He keeps his depth and lets him come.
                sx = max(sx, z.x - FS.ZONE_HOLD_FORWARD)
        ox, oy = sx - z.x, sy - z.y
        far = math.hypot(ox, oy)
        leash = z.radius * ZONE_LEASH
        if far > leash:
            sx, sy = z.x + ox / far * leash, z.y + oy / far * leash
        return (sx, sy)


# ⚠️ FOR THE DRILLS AND THE SCORECARD (`FLOOS_DICE_DRILLS=1`): they build `Carry` and `Tackle` by name, so this is how
# they train and measure the dice versions the field hands out (`field_state.SKILLS_DICE`).
if __import__('os').environ.get('FLOOS_DICE_DRILLS') == '1':
    Carry, Tackle = CarryDice, TackleDice
