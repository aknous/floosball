# The actor model, defined concretely

Specification, not a log. Written 2026-09-04 because the objective contract is the root of
several problems that have each been treated separately: the defence has no verbs, man coverage
is not an objective at all, actions live outside the system entirely, and reaction time stopped
mattering the moment its bolt-on was removed.

## What is wrong now, in one line

**An objective answers exactly one question — "where do I want to be" — and returns a point.**

```python
class Objective:
    def target(self, a, field, at):
        return None
```

That single method is the whole contract, and three consequences follow from it:

⚠️ **THE DEFENCE CANNOT HAVE VERBS, BY CONSTRUCTION.** You cannot express *jam him*, *break on
the ball*, *shed this block* or *force it back inside* as a destination. So the defence expresses
none of them, and handoff §3m's answer to "what does a corner know how to do" — three things,
all geometry — is a property of this interface rather than of the corner.

⚠️ **MAN AND ZONE COVERAGE ARE NOT OBJECTIVES.** They are `a.assignment` (a slot string or a
`Zone`) with `a.objective = None`, resolved by a fallback branch inside `_defaultTarget`. They
have no class, no state, and nothing they remember between ticks — because their "where" was
trivially derivable, so nobody ever wrote them one.

⚠️ **AND THAT IS WHY REACTION TIME STOPPED MATTERING.** A covering defender's target is
`receiver + MAN_CUSHION_YARDS`, which slides along with the receiver and never really changes
direction. A stale copy of a target that barely moves is nearly the same target, so there is
nothing to be late *about* — measured, separation on a comeback came out at **4.17 yards at
instinct 100, 80 and 60 alike**. A real corner's cost of being late is that he is still *turned
the wrong way*. This defender was never turned; he was occupying an offset.

## The rule

**Every actor has an objective.** No exceptions, no `assignment` special cases, no behaviour
living in a resolver's fallback branch. If a player is on the field he has a goal object that
owns his state.

## The contract

```python
class Objective:
    """A persistent goal, and the state needed to pursue it."""

    def intent(self, a, field) -> str:
        """What he is trying to do RIGHT NOW, as a name -- 'trail', 'jam', 'drive', 'press'.

        ⚠️ This is not decoration. It is what the play feed narrates and what the animation
        picks a pose from, and it is the only thing that makes three layers of pre-snap
        decision-making visible to a reader. An objective that cannot say what it is doing
        produces correct statistics and no story."""

    def desire(self, a, field, at) -> Desire | None:
        """Where he wants to be. None means hold."""

    def attempt(self, a, field) -> Action | None:
        """The discrete thing he is trying this instant, if any."""

    def observe(self, a, field, event) -> None:
        """State transitions: the ball is away, the handoff happened, he has been beaten."""
```

### Desire

```python
@dataclass
class Desire:
    point: tuple
    arrive: bool = False     # stop ON it (a landmark) vs run THROUGH it (a lane)
    urgency: float = 1.0     # how much of his stride he will spend getting there
```

⚠️ **`arrive` IS LOAD-BEARING AND HAS BEEN REDISCOVERED TWICE.** `CarryTheBall`'s docstring
records that "a target ON the gap is a point he arrives at and stops on -- so the back pulled up
in the hole every carry", and the held-target work hit the same thing again from the other side.
Reynolds calls these `seek` and `arrive`; naming it in the contract stops it being found a third
time. A zone landmark arrives. A running lane does not.

### Action

```python
@dataclass
class Action:
    name: str
    duration: float               # SECONDS -- this is what replaces initiative
    interruptible: bool = False
    def resolve(self, a, field, rng): ...
```

⚠️ **DURATION IS THE WHOLE POINT, AND IT IS WHAT RETIRES THE TURN ORDER.** Initiative exists in
tabletop games because there is no clock; there is one here. Two actions that overlap in time
both happen, and the one that STARTED earlier resolves earlier — position and a timestamp answer
every question an ordering table was invented to answer, and answer it more honestly.

⚠️ **AND IT PRESERVES THE ONE GOOD THING THE TURN ECONOMY PRODUCED.** While an action is running
the actor cannot start another, so a quarterback who spends 0.4s escaping is not also throwing.
That was `reactionSpent`, a bookkeeping rule; as a duration it is a fact about time.

## Every actor, and what he gets

| | objective | verbs it can attempt |
|---|---|---|
| **QB** | `Dropback` | Throw, Escape, Scramble, Handoff |
| **RB/WR/TE** on a route | `RunRoute` | Catch, Break |
| ball carrier | `CarryTheBall` | StiffArm, Spin, Hurdle, Stretch |
| OL | `PassBlock` / `RunBlock` | Engage, Reach |
| TE/RB blocking | `LeadBlock` / `ProtectPocket` | Engage |
| **CB/S in man** | **`CoverMan`** ← new | **Jam, BreakOnBall, Tackle** |
| **CB/S in zone** | **`CoverZone`** ← new | **Drive, Tackle** |
| DL/edge | `RushPasser` | Shed, Sack |
| DL on a run | `FillGap` | Shed, Tackle |
| edge on a run | `Contain` | Force, Tackle |
| anyone flowing | `PursueBall` | Tackle |
| deep safety | `LastLine` / `DeepHelp` | BreakOnBall, Tackle |

⚠️ **`CoverMan` IS THE ONE THAT UNBLOCKS REACTION TIME**, and it needs state the lookup never
had: which way he is **turned**, his **leverage** (inside or outside — a real decision he holds
and can be beaten on), and whether the route has **declared** yet. Then being late means being
turned the wrong way when the break comes, and reaction pays for itself with no split, no
cushion trick and no bolt-on. The machinery already exists: `moveToward` charges a turn and
`speedKeptThroughTurn` is attribute-scaled.

⚠️ **`Contain` MUST BE WRITTEN AS `interpose`, NOT AS AN OFFSET SEEK.** The existing build
squeezes to a leverage offset and measured as a *worse pursuit angle* — pursuit wearing contain's
name. See `docs/STEERING_NOTES.md`.

## One shared steering arbiter

Every `Desire` goes through the same context-steering step: interest from the desire, danger
from the bodies, mask the shut ways, take the best of the rest.

⚠️ **THIS IS HOW DRAG LANDS UNIFORMLY, AND IT IS THE REASON THE ARBITER MUST BE SHARED.** Today
only the ball carrier steers (`steerCarrier`) and only the ball carrier is slowed by traffic
(`fractions={'rb': ...}`) — every other player on the field moves as though the other twenty-one
were not there. One arbiter means avoidance and drag are properties of *moving*, not favours
granted to one slot.

## Migration order

1. **`CoverMan` and `CoverZone` as real objectives**, replacing the `assignment` branches. Fixes
   the live regression (reaction no longer decides coverage) and is the smallest useful step.
2. **The shared steering arbiter** — move `steerCarrier` up to apply to every `Desire`.
3. **Drag** through that arbiter, for everyone.
4. **Actions with durations**, retiring `reactionSpent` and the initiative order.
5. **One fit**, once — not one per step.

⚠️ **DO NOT DO 5 BEFORE 4.** This build has already paid twice for tuning constants around a
mechanism that was about to change: the kinematics fix invalidated every tuned constant in the
engine, and the reaction clock invalidated them again a day later.


## `arrive` — stand on it, or run through it

⚠️ **REDISCOVERED THREE TIMES NOW** (`CarryTheBall`'s docstring, the held-target work, and the
ball phase), which is why it is written down here rather than in one objective's comment.

An objective wants one of two things from a target, and the movement model cannot guess which:

- **arrive** — stop ON the landmark. A blocker taking a spot, a zone defender at his drop.
- **run through** — the point is on the way to somewhere. A receiver catching in stride.

`Objective.arrive(a, field) -> bool`, default True. The plumbing exists; **nothing turns it
off yet**.

⚠️ **AND THE OBVIOUS FIRST USE OF IT WAS WRONG — MEASURED, NOT ASSUMED.** Braking into the
target looked plainly incorrect for a receiver catching in stride: under momentum the clamp is
a speed limit (`cap = min(cap, d / seconds)`), so it drives his speed to zero exactly as he
reaches the ball. Turning it off for the ball phase took **completions 62.4 → 42.3 and
interceptions 2.07 → 6.46**, and did not even move yards after the catch (2.93 → 2.51, the
thing it was supposed to fix).

⚠️ **THE REASON IS THAT WITHOUT THE CLAMP HE ARRIVES EARLY AND KEEPS GOING**, so he is further
from the ball when it lands than if he had simply waited on the spot. **Catching in stride is a
TIMING problem, not a braking one** — he has to pace himself to be there as the ball is, which
a pure steering behaviour cannot express. Do not reach for `arrive` to solve it.

⚠️ **The YAC deficit has some other cause.** It survived this change untouched, so the
standing-still diagnosis was simply wrong.
