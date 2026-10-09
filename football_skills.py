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

    def __init__(self, goalX: float = 110.0):
        self.goalX = goalX
        self.heading = None          # degrees off downfield, the line he is on
        self.since = None            # play-clock seconds he has been on it
        self.worth = None            # what that line was worth when he last looked
        self.lines = []              # every line he compared, the last time

    def _defenders(self, pic):
        """The defenders he can see, as he sees them, and how close each must get to have hands on him."""
        seen = [s for s in pic.side(FS.DEFENSE) if not getattr(s, 'engagedWith', None)]
        return ([FS.moverOf(s, pic) for s in seen],
                [2.0 * FS.BODY_RADIUS + FS.armsOf(pic.rating(s.slot, 'reach', 80.0)) for s in seen])

    def target(self, a, pic, at):
        me = FS.moverOf(a, pic, reaction=0.0)               # he is deciding now: no reaction to hold through
        defs, reaches = self._defenders(pic)
        fld = V.Field(goalX=self.goalX, halfWidth=FS.FIELD_HALF_WIDTH)
        best, self.lines = V.expectedYards(me, defs, fld, reaches=reaches)
        if self.heading is None:
            self.heading, self.worth, self.since = best.heading, best.yards, pic.clock
        else:
            # ⚠️ A DEFENDER OWES A REACTION ONLY TO WHAT HE HAS NOT SEEN. The line he is already on has been in front of
            # them since he took it, so what they still owe on it is what is left of their reaction since then -- a new
            # line costs them all of it. Charged in full on every read, his own line looked clear to a defender who had
            # been pursuing it for a quarter of a second and dived on him a step later (the Drill Room, head-on at 8).
            seen = max(0.0, pic.clock - self.since)
            onIt = [dataclasses.replace(d, reaction=max(0.0, d.reaction - seen)) for d in defs]
            cur = V.lineValue(me, self.heading, onIt, fld, reaches)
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
        if self.heading is None:
            return 'reading'
        return 'cutting' if a.chosenSpeed is not None else 'running his line'
