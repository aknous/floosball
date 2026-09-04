# Steering behaviours, and what this engine has already reinvented

Reference notes, not a plan. The point of this file is that the movement problems the
initiative engine keeps hitting are a **solved literature** — Craig Reynolds' steering
behaviours (1987 flocking, 1999 "Steering Behaviors For Autonomous Characters") — and several
of them have been re-derived here from scratch, at the cost of a bug each.

## The mapping

| Reynolds behaviour | this engine |
|---|---|
| **seek / arrive** | `Actor.moveToward` |
| **pursuit** (aim at a predicted position) | `PursueBall` + `field.interceptPoint` |
| **offset pursuit** (hold station relative to a mover) | `LeadBlock` |
| **interpose** (get between two things) | `DeepHelp`, `LastLine`, and `Contain` |
| **path following** | `RunRoute` |
| **containment** (stay in a region) | `clampToField` |
| **separation** (push apart from neighbours) | ⚠️ **missing** — this is the drag model |
| **unaligned collision avoidance** | ⚠️ **missing, and it is the important one** |
| **obstacle avoidance** (static) | ⚠️ missing; arguably not needed, nothing here is static |

⚠️ **`PursueBall`'s whole docstring is a rediscovery of `pursuit`.** It records running at the
man closing "at the difference of their speeds", finding that nothing caught anybody, and then
solving |C + Vt − P| = st. That is the textbook derivation, and it cost a measurement pass and a
rewrite to arrive at.

⚠️ **AND FOOTBALL'S "CONTAIN" IS STEERING'S `interpose`** — get between the carrier and the
sideline. The implementation on this branch instead squeezes to a leverage offset, which is why
it measured as a *worse pursuit angle*: it is pursuit wearing contain's name. If contain is ever
switched on, write it as interpose against the sideline, not as an offset seek.

## The one that is actually missing

**Unaligned collision avoidance.** Reynolds' behaviour for agents moving in different
directions that must not run through each other. It is not `separation` — separation is a
static push apart between neighbours, and it produces mush when everyone is moving. Unaligned
collision avoidance is predictive: compute the **time of closest approach** between two moving
agents, and if it falls inside the horizon, steer away from where the collision *will* be.

⚠️ **THE CORE OF IT IS ALREADY WRITTEN HERE AND USED BACKWARDS.** `field_state.closestApproach`
returns exactly `(distance, when)` for two swept segments. Today every caller asks it *did these
two meet* — forensics, after both have moved. Reynolds asks it *will these two meet* and steers
on the answer. Same function, opposite tense, and the second one is the behaviour the model
does not have.

That distinction is worth holding onto: **detection is what we have, avoidance is what we
need**, and adding slices makes the detection finer without ever adding the avoidance.

## Known failure modes, so they are not rediscovered one bug at a time

These are documented consequences of the approach, all of which this engine is walking toward:

1. **Oscillation.** An agent flips between avoiding left and avoiding right on alternate ticks
   and vibrates in place. Fix: hysteresis — commit to a side once chosen, for a minimum time.
   ⚠️ Directly relevant, since `daylightLane` already re-picks a lane every slice.
2. **Deadlock.** Two agents each avoid into the other's new path. Fix: an asymmetric tiebreak
   (always pass on a fixed side), never a symmetric mutual push.
3. **Force summing washes out.** Adding several steering vectors produces a net of roughly zero
   — "avoid left" plus "avoid right" equals "walk into it". This is the classic complaint and
   the reason a naive drag model can make a whole line stand still.
4. **Crowd freeze.** Separation from many neighbours sums large enough to stop movement
   entirely. Fix: cap how many neighbours count, and weight by direction of travel.

⚠️ **FAILURE 3 IS THE ONE THAT WOULD BITE THIS DESIGN HARDEST**, because the plan is to apply
drag from every body at once, in a pile, which is precisely the summing case.

## The modern answer to failure 3: context steering

Andrew Fray, *Game AI Pro 2* (2015) / GDC 2013 — worth reading before building drag.

Instead of summing force vectors, each behaviour writes into two arrays of directional bins:
an **interest** map (how good is heading this way) and a **danger** map (how bad). Then the
agent masks out the dangerous directions and takes the best remaining interest. Nothing is
averaged, so opposing pressures cannot cancel into "stand still" — the agent picks a *third*
direction that neither pressure objected to.

It maps onto football almost too neatly: a ball carrier has **interest** in the hole, the
sideline and the end zone, and **danger** from every unblocked defender. That is `daylightLane`
and `trafficFraction` generalised, and it would replace both with one mechanism that every
player uses rather than a lane read the carrier alone gets.

## What to take, and what not to

- **Take**: the vocabulary, the pursuit/interpose formulations, the four failure modes, and
  context steering as the arbitration model.
- **Do not take a library.** The Python packages are toys; each behaviour is 20-50 lines and
  this engine needs them attribute-scaled anyway, which no library will do.
- **Do not take flocking.** Cohesion and alignment are for herds. A defence converging on a
  ball is not a flock, and `FillGap` exists precisely because treating it as one produced a
  stampede.
