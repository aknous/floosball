# Initiative-order play resolution

**Owner, 2026-08-30.** Every play is broken into checkpoints, as passing already is, but it
runs like initiative order: **every player on the field decides at every checkpoint**. On
his turn a player either takes an ACTION — which is where skill moves live, for all
positions — or DEFERS it as a reaction, firing only when another player triggers it. Needs
a turn order, and needs spatial awareness so zone coverage has somewhere to happen.

---

## Why this is worth taking seriously rather than filing

It is not a refactor of the passing model. It dissolves four separate open problems that
have each resisted being fixed on their own terms, and it does so as a consequence of the
architecture rather than by adding machinery for each.

### 1. It fixes the sack, which cannot currently be fixed

⚠️ **THIS IS THE STRONGEST ARGUMENT AND IT IS CONCRETE.** `passPlay` decides the sack with
`max(self._pocketSequence) is COLLAPSING` — "was the pocket ever collapsing" — overriding
the decision walk's own verdict. Measured: the walk says SACK on **0.05%** of dropbacks
while `_resolveSack` runs on **4.85%**.

Making the walk the authority was tried and reverted (see the QB plan). It fails because
there is no model of an individual rusher beating an individual blocker over time — so the
sack has to be conjured from a pocket-state abstraction, and every attempt to derive a
realistic rate from it breaks something else: the collapse branch is unreachable behind the
throw test; five out-rates compound so only ~20% of collapses can ever sack; raising the
collapse rate fails the pocket model's own shape tests at 51-69% pressure against a
plausible ~35%.

**Under initiative there is nothing to conjure.** Rushers and blockers take turns. A rusher
who wins his rep advances; a sack is what happens when one reaches the quarterback before
he throws. The rate falls out of the reps, which is the only place it was ever going to
come from honestly.

### 2. It gives the defense somewhere to exist (Part III)

Defenders have no flair today — `_flair()` is called four times in the whole engine and
every subject is offensive. They are the thing flair is used AGAINST and never a thing that
has any. A turn per defender is, by construction, the place a defensive skill goes: jumping
a route, the strip at the tackle, the gambling break on the ball.

### 3. Zone coverage becomes real (owner's own point)

Coverage today is a per-slot assignment with a man/zone/match multiplier. ⚠️ A ZONE
DEFENDER'S WHOLE BEHAVIOUR IS A HELD ACTION — he does not cover a man, he waits in an area
and reacts when someone enters it. That is exactly the defer/reaction mechanic, and it is
not expressible in the current model at all. Man coverage is the opposite: act every
checkpoint, mirror your man.

### 4. It absorbs Parts IV and VI

- **Part IV** (eight attributes with no job): initiative ORDER is a job for `instinct` and
  `focus` — who reads it first and gets to act first.
- **Part VI** (the player still chooses; "the difference between a completely locked in
  player and one who has checked out"): **act-or-defer IS that choice**, promoted from a
  hidden roll to the central verb of the system.

---

## The design

### Turn order

⚠️ **REAL FOOTBALL IS SIMULTANEOUS, so initiative is an abstraction and must be justified
rather than borrowed.** The defensible version is not a free-for-all roll: order is mostly
fixed by ROLE, with attribute-driven variance for who acts first *within* a phase.

    rush        → who gets off the ball
    protection  → reacts to the rush
    routes      → receivers work their stems
    coverage    → reacts to the routes
    ball        → the quarterback decides last, on what he can see

Within a phase, `instinct` and `focus` decide who moves first. ⚠️ **A player who acts LATER
sees more** — that is the cost of being slow and the reward for being decisive, and it is
what stops initiative being a flat "high instinct wins".

### Action or reaction

The verb of the system. On his turn a player either ACTS — engage, break, throw, jump a
route, spend a skill — or HOLDS, declaring a trigger: *when a receiver enters my zone*,
*when the quarterback's eyes come to my side*, *when the back crosses my face*.

⚠️ **A HELD ACTION THAT NEVER TRIGGERS IS A WASTED TURN, and that is the point.** It is
what makes a disguise cost something, what makes play-action work, and what a bite on a
false trigger actually is. Without a cost, everyone holds everything.

### Spatial awareness

The smallest model that carries zone coverage, not a full field simulation.

⚠️ **HALF THE DATA ALREADY EXISTS.** `routes.ROUTE_TREE` gives depth (via tier) and timing
(`breaksAt`), so a receiver's DEPTH at each checkpoint is already derivable. What is missing
is lateral: the owner's own route reference lists a direction for every route — inside,
sideline, or horizontal — and that was not captured when the tree was built.

    position = (depth from the line, lateral third: left / middle / right)

That is enough for: is a receiver in my zone, can I reach this throw, who is nearest the
carrier. ⚠️ **RESIST A CONTINUOUS FIELD.** The shelved field-graphic plan is a rendering
project; this needs only enough space to answer contest questions, and a coarse grid keeps
the decisions legible and the tuning tractable.

---

## What it costs, honestly

### Performance is NOT the constraint — measured

    0.45 ms per play, 0.07 s per game, a full 28-week season in 0.5 min
    at 10x per-play cost: 5.4 min      at 30x: 16.2 min

⚠️ **AND THE ESTIMATE IS HALF WHAT THE FIRST DRAFT ASSUMED**, because it is five a side and
not eleven: ten players x four checkpoints is ~40 decisions where there are now ~5, so ~10x
rather than ~20x. **A full season in about five and a half minutes offline**, and in
production games run on a real-time schedule where per-play cost is irrelevant. The cost
lands entirely on the offline tuning harnesses.

### Recalibration IS the constraint

⚠️ **EVERYTHING MEASURED AGAINST THE CURRENT RESOLUTION BECOMES UNMOORED.** In one session
alone that is the throw bar, the pocket degrade curve, separation by tier, the YAC gates,
the play-caller depth mix, the forced-throw penalty and the collapse rates — each derived
from measurement against the current model, several of them having moved three or four
times because a change upstream invalidated them.

This is the real price and it should not be underestimated. The mitigation is the one this
codebase already uses: **build it behind a flag and A/B it**, exactly as
`POCKET_CHECKPOINTS_ENABLED` did. The current resolution stays the control arm until the
new one measures at least as well on the rates that are already pinned.

### It is FIVE a side, not eleven — and that changes the shape of the problem

⚠️ **A FIRST DRAFT OF THIS PLAN WORRIED ABOUT 22 PLAYERS AND WAS WRONG** (owner, 2026-08-30:
"there's only 5 players on each side, we're not modeling a full 11 positions"). The roster
is `qb, rb, wr1, wr2, te, k`, and the defense is DERIVED from the same five —
QB→S, RB→LB, WR→CB, TE→DE, with the kicker not playing defense at all.

**Ten players, and at most four checkpoints: forty decision points, not eighty-eight.**

That is not merely smaller, it is a different problem. ⚠️ **THERE IS NO PLAYER DOING
NOTHING.** The draft's caution — most of the field is a backside receiver on a clear-out or
a guard with nobody over him, so the default must be "continue your assignment" — is an
eleven-man concern and does not apply. With five a side every player is involved on every
snap, so **every one of them can have a real turn**, which is what makes the design
tractable rather than aspirational.

The legibility concern survives in a different form: the constraint is not how many
DECISIONS are taken but how many are NARRATED. Forty decisions a play must not become forty
lines in the feed — the same rule the pre-snap commentary already lives under (at most one
line per snap, and only on a state CHANGE or a decision).

⚠️ And it makes the pass-rush slice genuinely small: a base rush is ONE defender (the DE,
from the tight end) against the line, with blitz packages adding the LB or S, and the RB and
TE staying in to block when they are not running a route — which the playbook already
encodes as `te: None`. One to three rushers against one to three blockers is a contest that
can be built and measured in isolation.

---

## Open questions, before any of this is built

1. **Does initiative apply to run plays too?** The run gates are already a three-stage
   contest and would fold in naturally — but that doubles the surface being rewritten.
2. **How many checkpoints for a run?** The pass model derives them from the drop; a run has
   no equivalent, and the three gates may already be the answer.
3. **What triggers exist?** The trigger vocabulary is the whole expressiveness of the held
   action, and too rich a set is unmeasurable while too thin a set makes zone trivial.
4. ~~Does the quarterback still walk his progression?~~ **SETTLED (owner): it survives and
   folds in.** Initiative absorbs the progression rather than replacing it — the read order
   is what the quarterback is doing on HIS turn, and the checkpoints it already walks are
   the same checkpoints everyone else is now acting on.
5. **Where does the existing skill catalogue attach?** 21 skills exist with owners and a
   save mechanic. They should become ACTIONS, which is a clean mapping — but the post-loss
   save ("lose the rep, then spend the skill") may need rethinking when a rep is a turn.

## Suggested build order, if it goes ahead

1. **Spatial first, alone, behind no flag.** Add lateral direction to `ROUTE_TREE` and a
   coarse position for every player at each checkpoint. Nothing consumes it yet. It is
   independently useful — zone coverage and the field graphic both want it — and it is the
   only part with no calibration risk.
2. **Initiative for the PASS RUSH only.** The narrowest slice that fixes the sack, which is
   the concrete open defect. Rushers and blockers take turns; a sack is a rusher arriving.
   A/B against the current sack rate.
3. **Coverage as held actions.** Zone becomes real. Defensive skills get their home.
4. **Everything else**, only once 2 and 3 measure at least as well as the control.
