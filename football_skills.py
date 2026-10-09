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


def callMargin(a) -> float:
    """How much better than the call another line must look before he leaves it."""
    t = max(0.0, min(1.0, (float(getattr(a, 'discipline', 80.0)) - 60.0) / 40.0))
    return CARRY_SWITCH_YARDS * (1.0 + CALL_TRUST_K * t)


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

    def __init__(self, goalX: float = 110.0, track=None, trackUntilX: float = None):
        self.goalX = goalX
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
        self.lines = []              # every line he compared, the last time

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
        return ([FS.moverOf(s, pic) for s in live],
                [2.0 * FS.BODY_RADIUS + FS.armsOf(pic.rating(s.slot, 'reach', 80.0)) for s in live], obstacles)

    def target(self, a, pic, at):
        me = FS.moverOf(a, pic, reaction=0.0)               # he is deciding now: no reaction to hold through
        defs, reaches, obstacles = self._defenders(pic)
        fld = V.Field(goalX=self.goalX, halfWidth=FS.FIELD_HALF_WIDTH)
        best, self.lines = V.expectedYards(me, defs, fld, headings=CARRY_HEADINGS, reaches=reaches, obstacles=obstacles)
        if self.track and (self.trackUntilX is None or a.x < self.trackUntilX):
            while len(self.track) > 1 and (a.x - self.track[0][0]) ** 2 + (a.y - self.track[0][1]) ** 2 < 1.0:
                self.track.pop(0)                           # reached that waypoint: on to the next
            call = V.trackValue(me, self.track, defs, fld, reaches, obstacles=obstacles)
            self.callWorth = call.yards
            if best.yards <= call.yards + callMargin(a):
                a.chosenSpeed = None
                return self.track[0]                        # the call is still as good as anything he sees
            self.track = []                                 # off the call: he reads from here
            self.leftCall = pic.clock
            self.heading, self.worth, self.since = best.heading, best.yards, pic.clock
        if self.heading is None:
            self.heading, self.worth, self.since = best.heading, best.yards, pic.clock
        else:
            # ⚠️ A DEFENDER OWES A REACTION ONLY TO WHAT HE HAS NOT SEEN. The line he is already on has been in front of
            # them since he took it, so what they still owe on it is what is left of their reaction since then -- a new
            # line costs them all of it. Charged in full on every read, his own line looked clear to a defender who had
            # been pursuing it for a quarter of a second and dived on him a step later (the Drill Room, head-on at 8).
            seen = max(0.0, pic.clock - self.since)
            onIt = [dataclasses.replace(d, reaction=max(0.0, d.reaction - seen)) for d in defs]
            cur = V.lineValue(me, self.heading, onIt, fld, reaches, obstacles=obstacles)
            if best.yards > cur.yards + CARRY_SWITCH_YARDS:
                self.heading, self.worth, self.since = best.heading, best.yards, pic.clock
            else:
                self.worth = cur.yards
        h = math.radians(self.heading)
        # the cut: how far his line is off the way he is going, and so how fast he can take it
        sp = math.hypot(a.vxs, a.vys)
        turn = abs(_wrap(h - math.atan2(a.vys, a.vxs))) if sp > 0.5 else 0.0
        if turn > 1e-3:
            plant = FS.gripAt(a.agility, sp) * max(0.05, min(1.0, a.push)) * CUT_TURN_SECONDS / turn
            a.chosenSpeed = plant if plant < sp else None
        else:
            a.chosenSpeed = None
        return (a.x + AIM_YARDS * math.cos(h), a.y + AIM_YARDS * math.sin(h))

    def facing(self, a, field, at):
        return None

    def arrive(self, a, field):
        return False

    def intent(self, a, field):
        if self.track and (self.trackUntilX is None or a.x < self.trackUntilX):
            return 'running the call'
        if self.heading is None:
            return 'reading'
        return 'cutting' if a.chosenSpeed is not None else 'running his line'


# ── Tackle ────────────────────────────────────────────────────────────────────────────────────────────────────────
TACKLE_HEADINGS = tuple(range(-75, 76, 15))   # his lines, degrees either side of the bearing to the carrier
TACKLE_CLOSE_YARDS = 3.0                     # inside this he goes to the man himself
# ⚠️ BREAK DOWN TO THE SPEED AT WHICH HE CAN TURN SQUARE IN THE TIME THE CARRIER CAN CUT: `grip x CUT_TURN_SECONDS /
# (pi/2)` -- the planted-cut rule, read from the other side of the ball. With a grip of 8 that is ~3.1 yd/s, and the
# tracking measured real head-on tacklers arriving at 3.2 (BDB 2021, `bdb_tackle.py`; the sim's flew in at 6.1). A
# check on the rule, not the number it was fitted to.
TACKLE_SQUARE_RADIANS = math.pi / 2.0
TACKLE_HEAD_ON_COS = 0.5                     # the carrier is coming at him: his travel within 60 deg of the tackler
STEP_AHEAD_MIN = 0.15                        # the shortest decision interval he looks ahead by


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
    """Take the line that leaves the carrier the fewest yards, and arrive able to turn.

    Every reaction time: for each line he could run (`TACKLE_HEADINGS` around the bearing to the carrier), where both
    men will be when he next decides, and what the carrier's best line is worth from there against him pursuing as soon
    as he can (`value.expectedYards`) -- and he takes the line that leaves the carrier least. Leverage is not a rule here: a line that keeps him between the carrier and open grass is
    simply the one the carrier can do least against. Coming at a carrier who is coming at him, he breaks down
    (`Actor.chosenSpeed`) so he can still turn with a cut; from behind or the side he runs. Inside
    `TACKLE_CLOSE_YARDS` he goes to the man, and the engine's contest decides the tackle or the dive.

    ⚠️ FIRST VERSION. He looks one decision ahead, assumes the carrier holds his course until then, and plans against
    where the carrier CAN go, not where he will (experience, later)."""

    def __init__(self, goalX: float = 110.0):
        self.goalX = goalX
        self.heading = None
        self.worth = None            # the carrier's best answer to his line, in yards

    def target(self, a, pic, at):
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
            a.chosenSpeed = math.sqrt(square * square + 2.0 * g * max(0.0, d - reach - 1.0))
        else:
            a.chosenSpeed = None
        if d <= TACKLE_CLOSE_YARDS:
            # ⚠️ THE LAST YARDS ARE AN INTERCEPTION, NOT A LEAD. Aimed a fixed 0.2 s ahead of him, a tackler two yards off
            # a carrier crossing at 8.5 yd/s ended up behind him (the Drill Room, 8 yd at 45 deg): go to the soonest point
            # on his course where hands can get on him (`forecast.interceptTime`), and only lead him if there is none.
            self.heading = None
            me = FS.moverOf(a, pic, reaction=0.0)
            t = F.interceptTime(me, lambda tt: (cx + car.vxs * tt, cy + car.vys * tt), within=reach, horizon=2.0)
            if t is not None:
                return (cx + car.vxs * t, cy + car.vys * t)
            return (cx + car.vxs * 0.4, cy + car.vys * 0.4)
        fld = V.Field(goalX=self.goalX, halfWidth=FS.FIELD_HALF_WIDTH)
        cm = FS.moverOf(car, pic)
        me = FS.moverOf(a, pic, reaction=0.0)
        if a.chosenSpeed is not None:
            me = dataclasses.replace(me, top=min(me.top, a.chosenSpeed))
        # ⚠️ ONE DECISION AHEAD, AGAINST A PURSUER WHO RE-AIMS. Scored as a fixed path he never left, every line he could
        # take looked the same -- the carrier simply runs away from a man who will not adjust -- and the tie sent him
        # off the first line on the list, away from the play (the Drill Room, 8 yd at 45 deg). He re-decides every
        # reaction time, so each line is worth what the carrier's best answer is worth from where they will both be
        # when he next decides, against him pursuing as soon as he can (`value.expectedYards`, the carrier's own read).
        T = max(STEP_AHEAD_MIN, float(getattr(a, 'reaction', 0.3)))
        carNext = dataclasses.replace(cm, x=cm.x + cm.vx * T, y=cm.y + cm.vy * T, reaction=0.0)
        bearing = math.degrees(math.atan2(cy - a.y, cx - a.x))
        best = None
        for off in TACKLE_HEADINGS:
            pts = V.path(me, bearing + off, seconds=T)
            (t1, x1, y1), (t2, x2, y2) = pts[-2], pts[-1]
            meNext = dataclasses.replace(me, x=x2, y=y2, vx=(x2 - x1) / (t2 - t1), vy=(y2 - y1) / (t2 - t1), reaction=0.0)
            line = V.expectedYards(carNext, [meNext], fld, reaches=[reach])[0]
            if best is None or line.yards < best[0] - 1e-6:
                best = (line.yards, bearing + off, line.ends)
        self.worth, self.heading, ends = best
        if ends in ('clear', 'goal'):
            # ⚠️ EVERY LINE IS AN ESCAPE, SO THE JOB IS TO MAKE UP GROUND. Value cannot rank lines the carrier gets clear
            # on whatever he does -- they tie -- and a tie picked a heading off the end of the list. A man who cannot cut
            # him off runs him down: the soonest point on his course he can reach (`forecast.interceptTime`).
            t = F.interceptTime(me, lambda tt: (cx + car.vxs * tt, cy + car.vys * tt), within=reach, horizon=8.0)
            if t is not None:
                self.heading = None
                return (cx + car.vxs * t, cy + car.vys * t)
        h = math.radians(self.heading)
        return (a.x + AIM_YARDS * math.cos(h), a.y + AIM_YARDS * math.sin(h))

    def facing(self, a, field, at):
        return None

    def arrive(self, a, field):
        return False

    def intent(self, a, field):
        if self.heading is None:
            return 'running him down' if (self.worth or 0.0) > 20.0 else 'closing'
        return 'breaking down' if a.chosenSpeed is not None else 'taking his angle'
