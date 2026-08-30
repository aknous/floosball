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

## Rounds do not end at the throw — they end when the PLAY ends

⚠️ **THERE IS NO CAP ON ROUNDS** (owner, 2026-08-30: "there can't be a cap on rounds, it has
to keep going once a receiver catches the ball"; "rounds end when the play is over"). The
first draft inherited the passing model's bound — one to four checkpoints, set by the drop —
and that bound only ever described the time before the throw. A caught ball is not the end
of a play; it is the moment the receiver becomes a ball carrier and everyone on the field
gets a new problem.

**Rounds continue while the ball is live and stop when the play does** — tackled, out of
bounds, scored, or turned over.

### ⚠️ This UNIFIES three models that are currently separate and differently shaped

| today | what it is |
|---|---|
| pass checkpoints (1-4, from the drop) | the only real turn structure, and it stops at the throw |
| the carrier tail (`_runnerMove`, `_stretchForFirst`) | bolted on AFTER the catch, ad hoc, no opponent turns |
| the run gates (`_resolveRunGates`, exactly 3) | proto-initiative already — line, second level, open field |

All three become **one loop**. The run gates are the strongest evidence the idea is right:
they are already a checkpoint model with carrier momentum carried between stages, built
independently, and arriving at the same shape. Generalising them means removing the three
and letting the carrier survive as many rounds as he survives.

### ⚠️ AND IT IS THE HONEST FIX FOR THE YAC GAP

Measured this session: **YAC is 2.64 a catch against a real-world ~5.6**, and it is the
entire yards-per-catch deficit — air yards per completion are already slightly ABOVE the
NFL. `constants.py` records that raising YAC globally overshoots (262-282 passing yards,
43-47 points) and concludes the fix needs pass VOLUME to fall.

There is a third explanation neither of those considered: **YAC is a CAPPED DRAW.**
`YAC_TIER_CAPS` sets per-tier ceilings on the pass, break-fail and housecall bands, so
yards after the catch are sampled from a bounded distribution rather than earned. Nobody
pursues; there is no defender to beat, only a ceiling not to exceed.

Under unbounded rounds there is nothing to cap. A receiver who catches it in space keeps
going until someone catches him, and the yards are whatever the rounds produced. ⚠️ Long
runs have the same defect for the same reason — a 60-yard run is currently ONE draw at gate
3 rather than a sequence of beaten pursuers — so both the YAC share and the explosive tail
would come from the same change.

### The safety valve

⚠️ Unbounded means a runaway loop is possible, so it needs a **guard, not a design cap** —
the distinction matters, because a cap that binds in normal play is the thing the owner
ruled out. The sim has the precedent: the free-agency draft's 100-round valve exists to stop
a spin, not to limit the draft. A round limit far above any real play, logged when hit,
is the shape.

### Rounds should drive the clock

Play duration is computed separately today. If a play IS its rounds, the duration falls out
of how many it took — which is both simpler and truer, and it makes a long carrier run cost
the clock what it should.

## The design

### Turn order: INTERLEAVED

**Owner, 2026-08-30.** All ten players sit in ONE order, regardless of side — a quick corner
may act before a slow guard. The draft's phase order (rush, protection, routes, coverage,
ball) is discarded: it was a sensible football sequence but it makes the two sides resolve
as blocks, which is not initiative.

⚠️ **THIS IS WHAT GIVES `instinct` AND `focus` A REAL JOB**, which Part IV has been looking
for — they decide where you sit in the order, and the order decides what you know when you
choose.

⚠️ **AND ACTING FIRST IS NOT SIMPLY BETTER, which is what makes the order interesting rather
than a second rating.** It cuts both ways by role:

- **Initiating** — a rusher, a receiver off the line — acting first is good. You get where
  you are going before anyone can adjust to it.
- **Reacting** — a coverage defender, a linebacker reading run or pass — acting first is
  BAD. You must commit before the play has told you anything.

⚠️ **AND THE HELD ACTION IS WHAT RESOLVES THAT TENSION.** A player early in the order may
HOLD, converting his disadvantage into an advantage: he keeps his action and spends it when
a trigger tells him what is happening. A player late in the order already has the
information and does not need to. **So high initiative buys a CHOICE, not an outcome** —
which is a far better thing for an attribute to buy.

### Two implementation notes this forces

⚠️ **THE ORDER IS ROLLED PER PLAY AND HELD FOR IT**, not re-rolled each round. D&D's rule,
and for the same reason: a player's place in the order should be a fact about the play, not
a per-round lottery. A sharp reader usually goes early; sometimes he does not.

⚠️ **MOVEMENT RESOLVES SIMULTANEOUSLY AT THE TOP OF THE ROUND; ONLY ACTIONS INTERLEAVE.**
This is a deliberate divergence from D&D, where movement happens on your turn. If movement
were on-turn, acting first would also mean MOVING first — so speed and initiative would
compound, and a fast player with a high roll would reach his spot before a defender had
moved at all. Geometry has to update together or the field is incoherent. Recommended rather
than settled; it is an implementation detail with a real consequence.

### Action or reaction

The verb of the system. On his turn a player either ACTS — engage, break, throw, jump a
route, spend a skill — or HOLDS, declaring a trigger: *when a receiver enters my zone*,
*when the quarterback's eyes come to my side*, *when the back crosses my face*.

⚠️ **A HELD ACTION THAT NEVER TRIGGERS IS A WASTED TURN, and that is the point.** It is
what makes a disguise cost something, what makes play-action work, and what a bite on a
false trigger actually is. Without a cost, everyone holds everything.

### Speed IS movement, and it makes the timing derivable

⚠️ **Owner, 2026-08-30: "attributes like speed map directly onto the spatial aspect. Speed
determines how far a player can move per turn."** This is what makes the spatial model earn
its place rather than being bookkeeping — and it has a consequence worth checking before
anything is built, so it was checked.

**Anchor:** a seven-step drop is ~3 seconds and yields four checkpoints, so a round is
~0.75s. An NFL receiver runs ~9 yd/s at speed, a slow one ~7.5 — so **~6.75 yards a round**
for a fast player and ~5.6 for a slow one. ⚠️ That anchor is a starting point to validate,
not a measurement.

**Tested against the hand-authored route tree — path length divided by yards-per-round,
against the `breaksAt` that was authored by hand from a football reference:**

    19 routes, 14 where speed-derived timing MATCHES the authored break (74%)
    and not one of the five misses is off by more than a single round.

Two independent methods — one hand-authored from a route reference, one derived from
distance and speed — agreeing on three-quarters of a nineteen-route tree is the strongest
evidence yet that the spatial model is describing something real.

⚠️ **SO `breaksAt` SHOULD BECOME DERIVED, AND PER-PLAYER.** The authored table cannot express
the thing that matters most: a FAST receiver reaches his break sooner than a slow one, on
the same route. Under movement-per-round that is automatic, and `speed` stops being a
modifier on a yardage draw and becomes the thing it actually is.

⚠️ **PATH LENGTH IS NOT DEPTH**, and this is where the owner's route reference pays off a
second time. A comeback runs deeper than the point it is caught at; a drag runs mostly
sideways; a screen runs nowhere. The reference lists a DIRECTION for every route — inside,
sideline, horizontal — which is exactly the missing term, and it was not captured when the
tree was built.

⚠️ **AND THE FIVE MISSES ARE ALL ONE FAMILY: routes with a STOP or a double move.** Hitch and
comeback both come back to the ball and both derive one round FAST; wheel and post-corner
both change direction twice and derive one round SLOW. That says path length alone is not
enough — a turn costs time — which is a refinement the model needs and which the misses
located precisely. (`seam` misses for a different reason: it never breaks at all, it is a
race, so "break" is the wrong concept for it and for `go`.)

### ⚠️ And separation stops being a rating contest

If both players move by speed each round, openness is EMERGENT DISTANCE — the receiver got
further than the defender could close — rather than a computed contest between
`routeRunning` and a coverage rating.

That would replace `calculateReceiverOpenness` and, notably, the `SEPARATION_BY_TIER` table
added this session to stop deep passes completing at 61.7%. **That table is a hand-tuned
stand-in for geometry**: a deep route is harder to complete because the defender has more
rounds to close, which is a fact about distance and time and does not want a per-tier
constant at all.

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

## ⚠️ THE BIGGEST RISK: a footrace model cannot close a gap

**Owner, 2026-08-30: "I have a feeling it will create more big plays just because nobody
can close the gap fast enough."** Measured against the real league, and it is correct — but
the failure is worse and more interesting than extra big plays.

    in-game speed spans 71-91   (compression pulls it in from a raw 55-100)
    fastest realistic closing speed:        0.518 yards per round
    rounds to close a 3-yard gap:           6      (a play is ~4-8 rounds)
    if the CARRIER is the faster man:       it never closes at all

⚠️ **SO THE REAL FAILURE IS THAT SEPARATION BECOMES STATIC.** A gap that exists at round two
still exists at round eight, essentially unchanged. That is not merely "more big plays" — it
is **the same defect the owner identified in the route model, reappearing in spatial form**:
the outcome is decided at the moment of separation and the rounds that follow change
nothing. Uncapping YAC without solving this replaces one bounded draw with one unbounded
one.

### Why real football does not have this problem: pursuit is INTERCEPTION, not a footrace

A defender does not run at where the carrier IS. He runs at where the carrier WILL BE, and
cutting the corner closes ground far faster than the difference in top speeds ever could. A
slower defender routinely catches a faster carrier by taking a better angle — and a carrier
who breaks a long run has usually beaten the ANGLE, not the speed.

**So the closing model must be geometric, and `speed` must not be the only term in it.**
The angle is where `instinct` and `vision` belong — reading where to go — which also gives
two more of Part IV's inert attributes a real job.

Three consequences, each of which stops a break being an automatic score:

- **The nearest defender is not always the tackler.** With five a side, a second defender
  with a better angle matters more than the closest one with a bad one.
- **A tackle is an INTERSECTION, not a catch-up.** The question is never "can he run him
  down", it is "can he get to a point on the path in time".
- **A missed angle is a real, legible mistake** — and the thing a big play should be made of.

### ⚠️ AND MAN COVERAGE DOES NOT START AS A FOOTRACE — it starts with contact

**Owner, 2026-08-30: "man on man coverage isn't immediately a foot race, there's always some
contact in the first 5 yards."** Checked: there is **no press, jam or release concept
anywhere in the engine**. Coverage is MAN / ZONE / MATCH with no physical contest at the
line at all, so the first thing that happens in real man coverage is the one thing the sim
has never modelled.

⚠️ **THIS IS MOST OF THE ANSWER TO THE CLOSING PROBLEM.** A defender does not stay with a
faster receiver by running with him — he never could, per the measurement above. He stays
with him by **disrupting the release**. Contact in the first five yards is how a slower man
covers a quicker one, and its absence is why the model above collapses into a footrace
nobody can win.

### ⚠️ The currency of the jam is TIME, not speed

This is the part that makes it fit the initiative model exactly. A won jam should NOT reduce
the receiver's speed — it should cost him a **ROUND**. His break slips by one, and the
quarterback's progression arrives at that read before the receiver does.

That is precisely how coverage works in real football: the throw is on time and the receiver
is not. And it is the same unit the whole system already trades in, so it needs no velocity
model, no acceleration curve, and no second set of numbers.

### Press versus off becomes a real choice with a real trade

The current model cannot express it at all. Under a jam it falls out:

- **PRESS** — contest the release. Win and his timing is broken. ⚠️ **Lose and he is behind
  you, and the footrace problem now applies FROM A LOSING START — which is correct**, and is
  exactly what a beaten press looks like.
- **OFF** — concede the quick throw, keep everything in front, never risk the double move.

That is a genuine risk/reward the defense currently has no way to take, and it deepens the
man/zone distinction well past the openness multipliers in `routes.coverageEdge`. ⚠️ **A
zone defender does not jam** — he has an area, not a man — which is a third real difference
between the coverages rather than a fourth multiplier.

### Where it puts attributes and skills

`power` on both sides of the line of scrimmage, and `discipline` for the defender staying
square — the same pairing that already resists a runner move, reused rather than invented.

⚠️ **AND IT IS THE NATURAL HOME OF `stutter_step`.** That skill currently rescues a lost beat
anywhere in a route, which is vague; **beating the jam IS a release move**, and it is the
single most specific thing it could attach to. The same refinement the other skills got when
they were given situations of their own — `jump_cut` at gate one, `toe_tap` at the sideline.

### ⚠️ A spatial model is far MORE sensitive to league compression than the current one

`LEAGUE_COMPRESSION_FACTOR` at 0.45 pulls speed from a raw 55-100 into an in-game 71-91.
Under the present model that flattening is mild, because speed feeds bounded yardage draws.
Under a spatial model it is the difference between a chase that resolves and one that
cannot: on RAW attributes the same pursuit closes at 1.151 yards a round and catches him in
3, against 0.518 and 6 after compression.

**Any spatial work must be measured at the compressed values**, and compression may need
re-deriving for movement specifically — the dial was tuned for a sim where speed never had
to close a distance.

### ⚠️ AND THE YAC UNCAP MUST BE MEASURED WITH THE SPATIAL MODEL, NOT BEFORE IT

These two changes interact and each looks safe alone. `YAC_TIER_CAPS` is currently the only
thing bounding yards after the catch; removing it is right, but it is the SUPPRESSOR that
has been hiding the absence of pursuit. Uncapping first, or in a separate arm, would show a
big-play explosion and invite exactly the wrong fix — putting the cap back.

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

## The sack is not a mechanic — it is an outcome

**Owner, 2026-08-30: the sack model is built INTO the initiative model.** Right, and it is
worth stating as a deletion rather than a feature, because that is what makes it credible.

A rusher who wins his rep advances. **A sack is what happens when one reaches the
quarterback before the ball is out.** Nothing computes it, nothing rolls for it, and no
constant sets its rate.

⚠️ **WHAT THAT DELETES**, all of which exists today to approximate a contest that would now
be simulated:

| gone | what it was |
|---|---|
| `calculateSackProbability` | a logistic over a raw attribute differential |
| `SACK_BASE_RATE`, `SACK_PROB_CAP`, `SACK_CURVE_STEEPNESS` | its tuning surface, retuned at least twice |
| the `wouldBeSacked` override in `passPlay` | the leftover partial flip that discards the walk's verdict |
| `pocket.DEGRADE_*` and `CHECKPOINTS_BY_DEPTH` | a pocket-state abstraction standing in for reps |

⚠️ **AND THE THINGS THAT WERE HAND-WIRED BECOME AUTOMATIC.** `dropbackDepth` currently feeds
the sack through a `(depth - 1) * 2` term bolted onto the rush differential; under
initiative a deeper drop simply means more rounds before the throw, so more chances for a
rusher to arrive. Same for the tight end staying in to block — `te: None` stops being a
number in a protection rating and becomes a body taking a turn.

⚠️ **This is the strongest single argument for the whole design** and also its most testable
claim: if a rusher-versus-blocker turn loop cannot produce a realistic sack rate, the design
is wrong, and it can be found out in step two before anything else is committed.

## Skills are REACTIONS, not actions — and that is what saves the calibration

⚠️ **THE OPEN QUESTION WAS WHETHER THE POST-LOSS SAVE SURVIVES WHEN A REP IS A TURN.** It
does, and the action/reaction verb is exactly the right home for it.

The current model's load-bearing property is that a skill fires only on a rep the player was
LOSING — measured, converting the runner move from a pre-emptive bonus to a post-loss save
is what kept it from inflating the baseline, because a carrier who was going to win the
contest anyway collects a bonus he did not need. It also makes every skill use worth
marking, which is what `Craft` is built on.

⚠️ **SO A SKILL MUST NOT BE AN ACTION.** If a player chooses "stiff arm" on his turn before
the contest resolves, that is a pre-emptive bonus again, and the exact inflation the
post-loss model was built to remove comes straight back.

**A skill is a HELD REACTION whose trigger is losing the rep.** He acts normally, the
contest resolves against him, and the skill fires. That preserves the property exactly, it
needs no special case, and it means the 21 owned skills map onto the reaction half of the
system rather than the action half.

Two rules carry over unchanged and should not be re-derived:
- **One reaction per play**, which is the "one attempt per route" rule already measured —
  a receiver does not stutter-step at every checkpoint, and giving him an attempt per beat
  took a rare act to 7.84 a game.
- **The save's chance scales with how badly the rep was lost.** A stiff arm rescues a rep
  lost narrowly and not one lost comprehensively.

## Kicks are turns too — and the block is the sack all over again

**Owner, 2026-08-30: "for punt and FG plays, definitely needs turns for things like blocks.
I'd think the actual kick would be turn 2."** ⚠️ **THE DRAFT HAD THIS BACKWARDS**, reasoning
from "a kicker faces no contest" to "the kicker sits outside the system". He faces no
contest on the KICK; the play around him is nothing but contest.

    turn 1   the snap. Rushers move and act; protectors block.
    turn 2   the kick. A rusher who got through by now BLOCKS it.

⚠️ **AND THIS IS THE SAME DEFECT AS THE SACK, IN A THIRD PLACE.** Blocked kicks already
exist — and they are FLAT CONSTANTS: `FG_BLOCK_CHANCE = 0.25%` and `PUNT_BLOCK_CHANCE = 0.1%`
of attempts, with no reference to who is rushing, who is protecting, or how fast the
operation is. A dice roll standing in for a contest that is not simulated.

Under initiative it stops being a rate and becomes an outcome, exactly as the sack does.

⚠️ **AND IT EXPLAINS WHY BLOCKS ARE RARE WITHOUT MAKING THEM RARE.** The current model has to
SET rarity with a small number. The turn model produces it: **protection only has to hold
for one round.** Blocks are rare because the window is short, not because a die is loaded —
and a slow operation, a beaten protector or an extra rusher all move it for reasons a viewer
can see.

⚠️ **The FG-versus-punt difference also stops being hand-set.** Those two constants differ by
2.5x today and nothing in the code says why; under the model it comes out of the operation —
a field goal has a hold and a punt does not, so the two have different windows. That is a
fact about the play rather than a pair of tuned numbers.

It also gives special teams a real personnel decision — how many rush against how many stay
in to protect — which is the same trade the pass rush makes and which the sim currently
cannot express at all.

⚠️ **The kicker takes exactly ONE action: the kick, on turn 2.** Consistent with the
established finding that a kicker's skills are ABILITIES rather than saves ("there isn't
really a contest for their plays, they just do them or they don't") — his action is the
kick, and its quality is his attributes.

### ⚠️ A pattern worth naming: four flat stand-ins for one missing thing

| today | what it stands in for |
|---|---|
| `calculateSackProbability`, a logistic over an attribute differential | a rusher beating a blocker |
| `FG_BLOCK_CHANCE` / `PUNT_BLOCK_CHANCE`, flat percentages | the same rusher, on a kick |
| `YAC_TIER_CAPS`, a bounded draw | a pursuer failing to make the tackle |
| `RUN_CONCEPTS[*].deception` + `PRESNAP_CONCEPT_DISGUISE` | how long the exchange takes |

Four different-looking constants, one missing thing: **nobody is contesting anything over
time.** (The fourth is the same absence seen from the other side — it stands in for missing
TIME rather than a missing contest.) That is the case for the whole design in one table, and
it is why the model keeps absorbing hand-tuned numbers rather than adding to them.

## A run's exchange time varies by concept — and `deception` already IS that time

**Owner, 2026-08-30: "for runs, they can vary. How quickly does the runner get the ball?
There are different run play types."** Right, and the exchange is to a run exactly what
`breaksAt` is to a route: the round on which the carrier becomes live.

⚠️ **AND THE SIM ALREADY ENCODES IT, UNDER A NAME THAT HIDES WHAT IT IS.** `RUN_CONCEPTS`
carries a `deception` value per concept, and sorted by it the concepts come out in exactly
the order of how long the exchange takes:

| concept | deception | what the exchange actually is |
|---|---|---|
| sneak | 0.00 | instant — he already has it |
| power | 0.10 | immediate handoff at the line |
| sweep | 0.40 | a pitch, then get outside |
| counter | 0.70 | a false step, then back |
| draw | 0.80 | the quarterback drops back FIRST, then hands it |

**Monotonic, across five independently authored concepts.** The same validation the route
tree gave: a hand-tuned constant and a physical quantity agreeing without being made to.

⚠️ **BECAUSE DECEPTION AND EXCHANGE TIME ARE THE SAME THING.** A run is deceptive precisely
BECAUSE it takes longer to develop and looks like something else while it does. `deception`
is not a property of the play that happens to correlate with its timing — it IS its timing,
measured on the wrong axis.

⚠️ **SO THE DISGUISE STOPS BEING A PENALTY AND BECOMES THE TRUTH.** `PRESNAP_CONCEPT_DISGUISE
= {'draw': 0.24}` currently docks the defense's read when a draw is called. Under initiative
there is nothing to dock: the quarterback really does drop back, the defense's pass read is
**CORRECT** for those rounds, and it is wrong only later. The defense is not fooled by a
modifier, it is fooled by the play.

That is a fourth stand-in, and of a different kind from the other three — those substitute
for a missing CONTEST, this one substitutes for missing TIME.

### What it means for the first round

A run does not have one answer; it has five. `sneak` and `power` put the carrier live
immediately, which is what the existing three gates already assume. `draw` gives the defense
two rounds of a pass look before a carrier exists at all — which is also why a draw beats a
hard rush, arrived at without a `blitz: 0.45` edge term to say so.

## The trigger vocabulary

The expressiveness of the whole system, and the thing most likely to sprawl. ⚠️ **A TRIGGER
MUST BE OBSERVABLE BY THAT PLAYER** — this is the rule that keeps it honest and it is what
makes deception work at all. A defender cannot hold on something he cannot see, and a
play-action bite is a trigger firing on a false observation rather than a penalty applied to
a rating.

| trigger | who holds it | what it is |
|---|---|---|
| a receiver enters my area | zone defender | zone coverage, entire |
| the ball is thrown | everyone | the play changes phase |
| my man breaks | man defender | jumping the route |
| the carrier crosses my face | pursuit | the tackle attempt |
| the quarterback leaves the pocket | spy | containment |
| my blocker disengages | rusher | the second effort to the passer |
| **I lose my rep** | anyone with a skill | the post-loss save, above |

⚠️ **A HELD ACTION THAT NEVER TRIGGERS IS A WASTED TURN**, which is what makes a disguise
cost something. Without that, holding is free and everyone holds everything.

## The ball in the air is rounds too

⚠️ **AND THIS IS WHERE THE DEEP-BALL DIFFICULTY COMES FROM, FOR FREE.** A throw is the
quarterback's action; the catch is a contest resolved on the round the ball ARRIVES. Air
time is distance over ball speed, so a deep ball hangs for more rounds — **during which the
defender is still taking turns and closing.**

That is the honest version of the `SEPARATION_BY_TIER` table added this session to stop deep
passes completing at 61.7%. A deep throw is harder because the ball is in the air longer and
the coverage gets more turns, which is a fact about distance and time. The table is a
hand-tuned constant standing in for exactly that, and it goes.

## Open questions, before any of this is built

1. ~~Does initiative apply to run plays too?~~ **SETTLED (owner): yes.** And the run gates
   are the best evidence for the whole idea — a three-stage contest with carrier momentum
   carried between stages, built independently and arriving at the same shape.
2. ~~How many checkpoints for a run?~~ **SETTLED: unbounded, like everything else.** The
   three gates are replaced by "as many rounds as the carrier survives", which is also what
   removes the capped-draw defect behind both the YAC gap and the explosive-run tail.
3. ~~What triggers exist?~~ **DRAFTED above.** Seven, with the rule that a trigger must be
   OBSERVABLE by the player holding it — which is also what makes deception a real mechanic
   rather than a rating penalty.
4. ~~Does the quarterback still walk his progression?~~ **SETTLED (owner): it survives and
   folds in.** Initiative absorbs the progression rather than replacing it — the read order
   is what the quarterback is doing on HIS turn, and the checkpoints it already walks are
   the same checkpoints everyone else is now acting on.
5. ~~Where does the existing skill catalogue attach?~~ **SETTLED above: they are
   REACTIONS, not actions**, triggered by losing the rep. Making them actions would
   reintroduce the pre-emptive bonus the post-loss model was built to remove.

## The turn economy

**Owner, 2026-08-30: "like in DnD, movement is free, and an action on top of that. One
action per turn."** Settled, and it is a better answer than the draft's — which had tried to
split "continuing your assignment" from "doing something else" and would have needed a rule
for every assignment.

    MOVEMENT   free, every round, always      -> where you are
    ACTION     one per turn                   -> what you are trying to do
    REACTION   held, fires on a trigger       -> the post-loss skill save, zone coverage

⚠️ **THREE SEPARATE RESOURCES, AND THE SEPARATION IS WHAT MAKES IT WORK.** Movement is
position and always happens; the action is intent; the reaction is a held intent. A player
who spends his action still has his reaction, so holding a skill costs him nothing he was
using — which is what lets the post-loss save coexist with a player who is also doing his
job.

Concretely, a rusher MOVES toward the quarterback for free and spends his ACTION on the
rip or the swim; a receiver MOVES along his route for free and spends his action on the
release or the break; a zone defender MOVES to his area for free and HOLDS his action for
whoever enters it.

⚠️ **AND MOVEMENT BEING FREE IS WHAT KEEPS PURSUIT HONEST.** Nobody can decline to close —
a defender always moves toward his target, every round, so the open question is never
whether he pursues but what ANGLE he takes. That is exactly where the closing-speed risk
above has to be solved, and it removes the degenerate case of a defender who simply stops.

⚠️ **ONE DIVERGENCE FROM D&D, AND IT IS MEASURED RATHER THAN STYLISTIC.** A reaction there is
once per ROUND; a SKILL reaction here is once per PLAY. Per-round skill reactions were built
and measured in the current model and are wrong: a receiver given an attempt at every
checkpoint used the stutter step **7.84 times a game**, one play in six, which is the
wallpaper Part II exists to avoid. Non-skill reactions — a zone defender triggering on a
receiver entering his area — are per-round as normal.

### Still genuinely open
- ⚠️ ~~How does the run's first round work?~~ **SETTLED (owner): it VARIES by run concept.**
  See below — and the concepts already encode it under another name.
- ⚠️ ~~Does the kicker ever take a turn?~~ **SETTLED (owner): kicks are IN, and the kick
  itself is turn 2.** See below — the draft had this backwards.
- ⚠️ ~~Do the two sides ALTERNATE, or does each resolve as a block?~~ **SETTLED (owner):
  INTERLEAVED.** See below.

## Suggested build order, if it goes ahead

1. ~~Spatial first, alone, behind no flag.~~ ✅ **BUILT** — `field.py`, `test_field.py`, and
   `break` added to every entry in `ROUTE_TREE`. Nothing consumes it yet, so the engine is
   untouched and all suites pass.

   **⚠️ THE PURSUIT CLAIM IS VALIDATED, WHICH WAS THE POINT OF DOING IT FIRST.** Measured on
   the model as built:

   | chase | result |
   |---|---|
   | slower man directly behind a faster carrier | never catches him — the footrace risk is REAL |
   | slower man with POSITION (15 deep, 10 wide) | intercepts |
   | a normal alignment (LB 5, CB 7, S 12 deep) vs an ELITE back | all three hold angles |
   | faster defender 2 yards behind | catches him in 6.7 rounds |
   | faster defender 8 yards behind | 26.7 rounds — never, in a real play |

   ⚠️ **AND THE ANSWER TO THE BIG-PLAY WORRY IS THE ALIGNMENT, not the geometry.** Defenders
   start DOWNFIELD, so they hold angles by default; a big play is beating the last man's
   ANGLE rather than outrunning the field, which is both the football answer and a legible
   one. An unblocked safety at 12 yards intercepts a breakaway back in under a round, which
   is why an ordinary run is an ordinary gain.

   ⚠️ **Two decisions changed while building.** Positions are CONTINUOUS YARDS, not the
   coarse left/middle/right thirds this plan first specified — thirds cannot express an
   ANGLE, and the angle is the entire fix; two floats are not a rendering engine. And
   `BREAK_LATERAL_YARDS` is signed relative to the receiver's OWN side, which a first pass
   got wrong: `across` was positive and sent a drag from the right hash to lateral 23,
   running him off the field instead of across it.
2. ~~Initiative for the PASS RUSH only.~~ ✅ **BUILT** — `rush.py`, `test_rush.py`, consumed
   by nothing. **The design's most falsifiable claim holds: a turn loop produces a realistic
   sack rate with no `calculateSackProbability` and no pocket-state abstraction.**

   Driven by the sim's own harvested inputs over 2,456 dropbacks:

   | | arc 11 (landed) | arc 9 | the sim today | real football |
   |---|---|---|---|---|
   | sacks | 4.76% | 6.47% | 4.36% | ~7% |
   | pressure | 39.3% | 39.0% | **no concept** | ~35% |
   | pressure → sack | 12% | 17% | n/a | ~20% |
   | by rush quality | 3.6/4.3/6.8 | 4.6/5.4/10.4 | flat | — |

   ⚠️ **LANDED ON THE SIM'S OWN RATE DELIBERATELY** — the point of this step is to prove the
   MECHANISM, not to rebalance, so the sack rate is unchanged and only its CAUSE differs.
   One physically meaningful constant produces real-football numbers instead; that is a
   balance decision and it is the owner's.

   ⚠️ **THREE FAULTS FOUND WHILE BUILDING, all recorded in the module and pinned by tests.**
   An engaged rusher spending his whole round on the rep meant every sack came from an
   unblocked blitzer and an elite rush sacked LESS than a poor one. The rep chance centred
   on an even matchup rather than the measured -17 differential, so nearly every real rep sat
   against the clamp and the rep constant could be moved 0.14 → 0.26 with no effect at all.
   And **the depth inverted twice** — first by leaving the drop out of the timing, then by
   making the rusher's arc a MULTIPLE of the distance instead of a fixed detour.
3. ~~Coverage as held actions.~~ ✅ **BUILT** — `coverage.py`, `test_coverage.py`, consumed
   by nothing. The jam, the mirror, press-versus-off, the zone's held action, and the ball
   in the air.

   **⚠️ THE CLAIM IT HAD TO EARN: that the depth gradient falls out of geometry rather than
   from `routes.SEPARATION_BY_TIER`, a table hand-tuned to stop deep passes completing at
   61.7%.** Over 8,000 sampled routes at real attribute spreads:

   | band | this model | engine native | the hand-tuned table |
   |---|---|---|---|
   | short | 65.9 | 59.4 | 59.5 |
   | medium | 61.9 | 59.5 | 57.4 |
   | long | 56.6 | 58.5 | 52.3 |
   | deep | **48.6** | **61.4** | 49.9 |
   | league mean | 58.5 | 59.4 | — |

   It reproduces the table it would replace, at the right league mean, from distance and
   time. The engine's NATIVE column is the defect: flat, with the deep band the MOST open.

   ⚠️ **AND THE GRADIENT DOES NOT COME FROM COVERAGE.** A first version measured at each
   route's own break and came out FLAT (88.4 / 88.3 / 87.0 / 87.9) — the mirror is
   SYMMETRIC, so a quicker receiver pulls away, a better defender claws back, and neither
   wins on average. **There is no depth effect in coverage alone.** The asymmetry is the
   BALL FLIGHT: a deep ball hangs nearly two rounds while the defender keeps taking turns,
   and a screen does not. The mechanism lives in `separationAtCatch`, not in the coverage.

4. **Everything else**, only once 2 and 3 measure at least as well as the control.

---

# BUILD LOG — steps 1 to 4a (2026-08-27 to 08-30)

Five modules built, **consumed by nothing**. `floosball_game.py` is untouched. Everything
below is reversible by deleting five files.

| module | what it owns | tests |
|---|---|---|
| `field.py` | positions, pursuit by angle, the carrier after the catch, blocking | 19 |
| `rush.py` | the pass rush as turns, the drop, protection reps | 12 |
| `coverage.py` | the jam, man separation, ball flight, the catch contest | 17 |
| `initiative.py` | the composed play: order, turns, the QB's read and reactions | 23 |
| `archetypes.py` | QB style from attribute contrast | 8 |

## What one composed play now does

snap → drop (derived from backpedal speed) → rushers take turns against protection →
receivers develop routes against man coverage → the quarterback reads on HIS turn →
throws clean, or is forced, or escapes, or is sacked → the ball is airborne for **at least
one tick** → the defender's held reaction is *break on the ball* → catch, breakup or
interception → the receiver becomes a carrier → the whole defence pursues by angle while
teammates block → tackled, or he scores.

## Measured, 16,000 dropbacks, on a seed not used for tuning

| | model | real | sim today |
|---|---|---|---|
| sack % of dropbacks | 6.04 | ~7 | 4.36 |
| pressure % | 32.27 | ~35 | **no concept** |
| pressure → sack | 18.73 | ~20 | n/a |
| completion % | 64.50 | ~65 | 73.5 |
| INT % of attempts | 2.25 | ~2.3 | 0.45 |
| YAC mean | 3.62 | ~4.7 | table lookup |
| yards/completion | 12.79 | ~11.2 | — |

Five at once. The model this replaces cannot do that — it has no notion of pressure, so the
*relationship* between pressure and sacks cannot be right or wrong there, only absent.

It also discriminates where the current model is flat: sack rate by pass rush
(3.25 / 6.78 / 9.97) **and by quarterback pocket presence** (8.78 / 6.91 / 3.41), the
second of which the sim has no concept of at all.

## ⚠️ THE LESSON THAT REPEATED FOUR TIMES

> **Arriving is not the outcome.**

- a rusher arriving was not a sack — it is a *pressure*, and he gets a reaction
- a defender arriving at the catch point was not an interception — the receiver contests
- a pursuer arriving was not a tackle — without the contest, YAC is fully deterministic
- a blocker arriving was not a block — he holds, and the defender works off it

Every one produced a plausible model that measured 5-10x wrong, and every one was invisible
in the module's own suite. **Expect it again** wherever a body reaches a place.

## ⚠️ COMPOSITION IS WHERE THE BUGS LIVE

Each module passed its own suite before AND after composition. Every defect above lived in
the seams. Specifically:

- `rush.py` was calibrated with **one** rusher standing in for the whole rush; four
  independent arrivals compounded to 49.5% "sacks"
- the drop was hand-set at 0.5 rounds/yard — 2x too slow — while the spatial model already
  knew backpedal speed
- the rusher's path was `depth + arc`, a **sum**, which brought the depth inversion back
  wearing a third cause; the arc is lateral, so they are perpendicular legs
- the pursuit was fed **one defender per receiver**, so a two-receiver concept was chased
  by two men while five stood on the field

## ⚠️ THE FIVE NUMBERS ARE INTERLOCKED — expect to re-derive the SET

Each of the last four fixes moved a number a previous one had settled:

- the forced throw took sacks **6.94% → 3.69%** with nothing in the pass rush changed
- calibrating separation to reality took completions to **58%** and doubled sacks, because
  the throw bar's *meaning* changed underneath it

⚠️ **Tune the term the new layer competes with, not the nearest dial.** When the forced
throw ate the sacks, shortening the rusher's arc buys them back and runs pressure to 57% —
pricing the whole rush off one number again, the exact failure this model removes. The
escape chance was the right lever because it is what the forced throw actually competes with.

## ⚠️ WIRING NEEDS AN OPENNESS REMAP, NOT A SUBSTITUTION

`coverage.opennessFrom` was calibrated against the engine's 0-100 scale and now targets
**real separation at the catch (~2.7 yards)**. The two no longer speak the same units.
Anything comparing them — **a throw bar above all** — must be re-expressed. This already
bit once inside the model: the bar stayed at 52 through the recalibration and completions
fell to 58% while sacks doubled.

## What wiring actually deletes

`calculateSackProbability` + `SACK_BASE_RATE`/`SACK_PROB_CAP`/`SACK_CURVE_STEEPNESS`,
the `wouldBeSacked` override, `pocket.DEGRADE_*`, `CHECKPOINTS_BY_DEPTH`,
`FG_BLOCK_CHANCE`/`PUNT_BLOCK_CHANCE`, `YAC_TIER_CAPS`, `routes.SEPARATION_BY_TIER`,
`PRESNAP_CONCEPT_DISGUISE`, and the three-term interception model. Roughly a dozen
hand-tuned constants standing in for contests that are now simulated.

## Open, in priority order

1. **The engine wiring itself** — behind a flag, following `POCKET_CHECKPOINTS_ENABLED`,
   A/B against the control arm. The first irreversible step.
2. **YAC is light** — mean 3.62 against ~4.7, and 20+ YAC 0.63% against ~2.5%. Five
   converging defenders and no eleven-man field to spring through.
3. **Runs, kicks and blocks** are designed here but unbuilt. The block is the sack again,
   which is now a solved shape.
4. **Legibility** — ~40 decisions a play and no work done on what a viewer sees. The
   pre-snap commentary rule (report what the QB SEES, let the play text reveal the truth)
   is specced and unbuilt.
5. **Defensive disguise** — build LAST, against an audible system already measured against
   honest looks, or the two miscalibrations mask each other.
