# Perception, actions, and plays as scripts

**Owner direction, 2026-09-08:**
- *"define the actions each player can take and the physics and let it be what it is, instead of
  trying to come up with constants and variables to fit it into a box, and let the results be
  more emergent."*
- *"we can mess with formations and plays so that receivers and RBs go the right way."*
- *"defenders need to know how to cover, read, pursue, shed blocks, and tackle... the offensive
  players are trying to block, escape pressure, run a route, run the ball to gain yards."*
- *"these plays are scripts the offense is trained to recite."*
- *"players need to be able to actually see/sense the field and all the players on it."*
- *"you're right about needing to use mental attributes that decide intent. this is how players
  can be differentiated besides physical attributes."*

- *"I dont want to keep adding constants and tuning to get to a real life number. I want to
  train behavior. offensive lineman need to block a defender, and the defenders need to do
  whatever they can to get around or through the block and pursue their objective. it needs to
  look like football first... it may be an issue of physics, one side being too strong,
  distances or timing not right."* (2026-09-10)

---

## ⚠️ STEP TRACKER — keep this current, it is the thing that gets lost

Owner, 2026-09-10: *"lets not lose sight of this plan."* Everything below is detail; this table
is the plan. Update it in the same commit that moves a step.

| # | step | state |
|---|---|---|
| 1 | `Picture` — route every read through perception | ✅ **essentially done (§36)** — the Picture IS the `field` every objective receives, `Picture.actors` hands back `Seen`, `.real()` is used zero times in a decision, and `at()` now reads the Picture too (residual leak: a man he cannot see, **0.04%** of lookups). Position AND velocity are both wrong. ✅ **The last hole is closed (§37): a man can now be wrong about what somebody is DOING.** ⚠️ Both built pieces measure INERT on every band; do not enlarge the error to make them bite. |
| 2 | `observe` / `desire` / `attempt` on the contract | **partial** — `observe` done (it is the `Picture`), `desire` on the contract with real customers, **`attempt` unbuilt**. |
| 3 | Attribute-gated intent at every decision site | **partial** — 6 objectives decide (`PursueBall`, `CarryTheBall`, `FillGap`, `LastLine`, `CoverMan`, `LeadBlock`), plus `Passer` and `RushPasser`. ⚠️ **`RunBlock` now decides too** (`leverage` / `hasLeverage` — set then strike, §29) and `CarryTheBall` got `arrive`/`pace` (§32). `PassBlock` / `ProtectPocket` still have no want. |
| 4 | Plays and formations as DATA | ✅ **done** 2026-09-09 — `Formation`, `PRO_SET`/`I_FORM`/`BASE_FRONT`, calls carry `formation`/`stalk`/`technique`/`rush`/`deep`/`second`. Verified identical across 220 actor-states. |
| 5 | Collapse the objectives onto the nine verbs | **surveyed only** — 17 classes, 2,307 lines, mapping written. ⚠️ `shed` and `tackle` have no class at all; settle that before collapsing. ⚠️ **`tackle` is now PARTLY settled** — `collide` + `tackleOdds` are the contest (§26, §29) — and **`shed` is now geometry** (§38), so what stage 5 has left is `_driveTheBlocks` and the 4 dials inside it. ⚠️ **The swept contact test is BUILT (§39)**, and the pair set has now been WIDENED AND MEASURED (§42): the traffic item is blocked again, behind **step 7**. Coverage resolves as a block (corner-receiver pairs are 19.4% of contacts at a mean press of 0.86), so completions fall 64.7% → 40.9% and interceptions go 2.11% → 8.68%; and §23's *"the hollow middle is traffic"* does NOT reproduce (the 4-6 band stays at 4.8-6.9% against a control 6.4%). `CONTACT_PAIRS` is the staging switch and its default is proved inert. |
| 6 | Concepts — draw, counter, play-action, RPO as lies told to the `Picture` | **MECHANISM BUILT (§37)** — `Actor.shows` is the job a man sells, `Picture._jobOf` reports it, `seesThrough` gates it on `instinct` (20/42/71% at 60/80/100), and `ReadRun` now makes a real read instead of running a timer. ⚠️ **A draw measures +1.03 ypc and delays the defence's diagnosis 0.61s → 0.71s, while an honest play is byte-identical.** What is left is the play DATA: counter, play-action and RPO are each a `shows` assignment with no new mechanism. |
| 7 | Retire the outcome dials, one at a time | **IN PROGRESS, 16 deleted / 4 left** (on `wip/tackle-as-collision`; the tracker said 12/8 and was one stage stale — §38 deleted four more and `CONTEST_RADIUS` with them). Gone: `BLOCK_ENGAGED_DRAG`, `BLOCK_ENGAGED_FLOOR`, `POCKET_GIVE_PER_TICK`, `POCKET_FLOOR`, `TACKLE_AT_EVEN`, `TACKLE_SWING`, `BREAK_YARDS_BOUGHT`, `BREAK_SPEED_COST`, `TACKLE_FLOOR`, `BLOCKED_TACKLE_RELIEF`, `BLOCKED_AT_EVEN`, `MESH_SPEED_KEPT`, `RUN_SHED_ADVANTAGE`, `BLOCK_DECAY_PER_TICK`, `BEATEN_RECOVERY_SECONDS`, `CONTEST_RADIUS`. ⚠️ **The 4 survivors all live inside `_driveTheBlocks` and the `_blockRoll` it calls** (`SHED_ADVANTAGE`, `RUN_BLOCK_DECAY_PER_TICK`, `BLOCK_ROLL_SD`, `RUN_DRIVE_BIAS`) — verified by grep, no other live reader — they die with stage 5's remaining item, not with the shed. `SHED_STRIDE` and `SHED_RECOVERY_SECONDS` survive as the COST of coming off a block, which is a duration rather than an outcome. |
| 8 | Delete the distribution fit | **not started** |

⚠️ **STEPS 7 AND 8 ARE THE OWNER'S 2026-09-10 INSTRUCTION, WRITTEN DOWN A MONTH EARLIER.** If a
session is adding a constant rather than removing one, it has drifted off this plan.

---

## 0. Why, and what is NOT wrong

In one session, **seven structural defects were found by watching plays and none by fitting**:
blockers aiming past their man; blocked defenders making 94.6% of all tackles for loss; blocks
held twelve seconds past the whistle; a defensive end engaged on 75% of ticks who made 2 tackles
in 278; the defense fielding nine men against ten; linebackers handed a safety's objective and
retreating off their own alignment; receivers running fourteen yards sideways and never once
blocking a corner.

Over the same session the fitter **repeatedly improved its score by breaking the football** --
pushing the safety to 21 yards deep, collapsing the loss rate to 3.1% against a real 11, trading
the sack rate away to buy run shape. ⚠️ **A distribution target is a thing an optimiser games. A
wrong objective is a thing you can see.**

⚠️ **THE FOUNDATION IS NOT THE PROBLEM AND SHOULD NOT BE REBUILT.** Every one of those seven was
a wrong objective or a missing player. The actor/objective model, honest kinematics, the
momentum vector, sampling invariance (rates per ROUND, geometry per SLICE), one carrier model,
the recorder and the nameless-lineman rule all held up under everything this session did to
them. Keep them.

---

## 1. Perception first, because everything else depends on it

**Measured today: 53 places read another actor's TRUE state directly, against 5 that go through
any perception at all.** There is no general perception layer. What exists is two narrow
retrofits and a timing delay:

- `perceivedArrival` -- where a player thinks the BALL will land, error scaled by `vision`.
- `POCKET_BLIND_SECONDS` -- a passer's blindness to how much time he has.
- `ReadRun` -- the corner's run/pass diagnosis. A delay on one decision, not a picture.

⚠️ **THE REACTION CLOCK IS DECISION CADENCE WEARING THE NAME OF REACTION TIME.**
`sinceDecision >= a.reaction` throttles how OFTEN a player re-decides, but when he does he reads
`before` -- the true positions. He decides less often and **never on wrong information**.

⚠️ **AND THIS IS WHY ATTRIBUTES KEEP GOING INERT.** Both existing perception features were added
*after* an attribute was found to be doing nothing: clairvoyant ball tracking made `accuracy`
inert (a receiver's median distance from the ball at arrival was **0.00 yards**, so a throw
three yards off the mark was caught as cleanly as a perfect one), and a clairvoyant corner made
his own read meaningless. The runner-move work found the same for `creativity`/`xFactor`. **An
attribute goes inert when there is nothing to be wrong about.** If everyone sees perfectly,
`vision` and `instinct` can only ever be tiebreakers on execution.

### The `Picture`

Every actor gets a **Picture**: what he BELIEVES is true. Decisions read the Picture; they never
read `field`.

| the picture is | in proportion to |
|---|---|
| **stale** | his reaction time |
| **wrong** about position and velocity | his instinct |
| **incomplete** -- some players are not in it at all | sight lines, distance, traffic |
| **wrong about intent** -- what he thinks others are doing | instinct, and any lie being told |

⚠️ **THE ONE RULE THAT KEEPS THIS FROM BEING CEREMONY: `observe` MUST BE ABLE TO RETURN
SOMETHING FALSE.** Three hooks that always return the truth are a refactor that buys nothing.
Wrongness is the product. If a change to `observe` cannot make a player do the wrong thing, it
is not finished.

---

## 2. `observe` / `desire` / `attempt`

The objective contract has anticipated these since it was written and they are **0/15 built**.
The build plan already names `observe` as *"the one that keeps getting faked"*, and names the
cost: every state transition is re-derived inside `target` on each call, a drift this engine has
paid for **three** times.

| hook | question | gated by |
|---|---|---|
| `observe` | what do I think is happening? | vision, instinct, reaction |
| `desire` | what do I want to do about it? | **discipline** vs **creativity / xFactor** |
| `attempt` | what do I try, and does it work? | physical attributes |

`target` / `intent` / `facing` / `pace` remain -- they are how an attempt becomes movement.

⚠️ **EVERY DECISION MUST COST SOMETHING WHEN IT IS WRONG**, or there is no decision. The corner
read has this shape already: cover or pursue, and being late is the price. Nothing else does. A
defender who jumps a route must be beatable deep; a blocker who lunges must be beaten inside.

---

## 3. Mental attributes decide INTENT, physical attributes decide OUTCOME

This is the differentiation model. Today attributes gate a genuine *choice* in exactly **one**
place -- `_flair` deciding whether a carrier TRIES a move, built precisely because
`creativity`/`xFactor` were inert.

| attribute | job |
|---|---|
| `vision` | how much of the field is in the Picture at all |
| `instinct` | how WRONG the Picture is, and the quality of the read |
| `reaction` | how STALE it is |
| `discipline` | whether he sticks to the script |
| `creativity` / `xFactor` | willingness to deviate, improvise, gamble |
| `focus` | holding an assignment under a competing temptation |
| physical | whether what he tried actually works |

⚠️ **STRUCTURAL RULE: A DECISION SITE MUST CONSULT A MENTAL ATTRIBUTE.** Not a convention -- make
it hard to write one that does not. A player who chooses identically to every other player is a
stat line, not a character, and *players as characters* is a design pillar.

---

## 4. The verbs

⚠️ **THE ASYMMETRY IS THE POINT.** The offense recites a script it was trained on. The defense
has no script -- it has reads. Everything interesting lives in that gap.

**Offense:** `block` · `escape` · `route` · `carry` · **`throw`**
**Defense:** `cover` (man or zone) · `read` · `pursue` · `shed` · `tackle`

⚠️ **`throw` WAS MISSING FROM THIS LIST, AND THE QUARTERBACK IS THE ONLY POSITION IN THE
ENGINE WITH NO AGENCY** (owner, 2026-09-09: *"what about QB specific verbs? there's dropback,
but escape, throw, throw away"*). Measured, his objective is `Dropback` — **15 lines**, retreat
to the top of the drop and hold — and it is the one objective in the file with **no `desire`**.
Every real decision he makes lives in `initiative.py` as procedural resolver code the actor
engine cannot see:

| decision | where it lives | lines |
|---|---|---|
| where he looks | `initiative._read` | 55 |
| hold, or get out | `initiative._survivesPressure` | 62 |
| the throw itself | `initiative._resolveThrow` | 219 |
| throw it away | an OUTCOME STRING (`st.outcome = 'throwaway'`) | — |

⚠️ **THIS IS THE SAME SHAPE AS EVERY FAULT THIS PLAN EXISTS TO FIX, at the most important
position on the field.** `POSITION_VALUE` pays the quarterback the top multiplier and
`FLOOS_POS_FORCE` measured him at **+2.52 wins**, roughly double a running back — and in the
actor model he stands still. Worse, "throw it away" is not modelled as a CHOICE at all: it is a
value assigned to `st.outcome` when nothing else worked, so a quarterback cannot decide to eat
it, and no attribute can make him better or worse at deciding to.

⚠️ **AND IT EXPLAINS WHY `escape` HAS NOTHING UNDER IT.** The verb was listed from the start
and its only candidate class is that 15-line `Dropback`; the escape is `_survivesPressure`, a
roll in another module. So the offense's five verbs currently map to four classes and two
modules.

**Consequence for step 5:** the collapse cannot just rename existing classes. `throw` and
`escape` have to be BUILT as objectives with `desire` — hold or release, this receiver or the
checkdown, escape or take it, throw it away or force it — before there is anything to collapse
them onto. That is the largest single gap in the actor model and it should probably lead step
5 rather than follow it.

Today's sixteen objective classes collapse onto these. Several are one verb wearing a position's
name: `FillGap`, `LastLine`, `DeepHelp`, `Contain` and `PursueBall` are all **pursue** with
different reads; `PassBlock`, `RunBlock`, `LeadBlock` and `ProtectPocket` are all **block** with
different targets.

---

## 5. Plays are scripts, and they are DATA

    FORMATION   who lines up where
    ASSIGNMENT  per player: the verb, plus its parameter (a route, a gap, a man)
    CONCEPT     what the script is pretending to be

⚠️ **THE ENGINE HARDCODES ALL THREE TODAY.** One offensive alignment (`OFFENSE_ALIGNMENT`), runs
as a gap string plus a `sweep` flag, and who blocks whom living in engine constants --
`_STALK_BY_RECEIVER`, `LEAD_BACK_DEPTH`, `LEAD_BACK_GAP_SHARE`. **Every time the owner has said
"the receiver should do X", the fix has been an edit to the engine.** That is the thing to
invert.

Concepts, in the order they teach the model something: `draw`, `counter`, `play-action`, `RPO`,
`screen`.

⚠️ **A CONCEPT IS A LIE TOLD TO THE DEFENSE'S PICTURE.** A draw is not a run with different
constants; it is a run the defense SEES as a pass for half a second. This is why perception has
to come first -- without a Picture there is nothing for a concept to act on, and play-action can
only be implemented as a fudge factor on somebody's constants.

---

## 6. The 156 constants

- **Anchored** -- top speed, acceleration, gravity, reaction, tick length, body radius.
  Measurable; this project has already caught two wrong against real tracking data. These stay
  and get *checked*, never fitted.
- **Attribute to ability** -- how a rating becomes a capability. Principled and testable by *does
  a better player do better*. These stay.
- **Outcome dials** -- justified only by the histogram: `TACKLE_AT_EVEN`, `BLOCKED_AT_EVEN`,
  `RUN_SHED_ADVANTAGE`, `FORWARD_PROGRESS_YARDS`, `FOLLOW_THE_BLOCK`. Each needs a physical
  meaning or it goes.

⚠️ Expect things to move when the dials come out. Some current behaviour is right only BECAUSE
it was fitted; the heavy 4-7 band is a candidate.

---

## 7. Validation

⚠️ **IT LOOKS LIKE FOOTBALL FIRST; THE NUMBERS ARE TUNED AFTER** (owner, 2026-09-09: *"I'm
looking for something that looks like football, not a model that produces football-like
numbers. once it looks like football, then we can tune the numbers"*). That is an ORDERING, not
a preference, and it decides what to do when the two disagree:

- a mechanism that watches right and measures wrong is **progress**, and the number is tuned later
- a mechanism that measures right and watches wrong is **the thing this plan exists to delete**
- so a rate falling is never on its own a reason to revert a change

⚠️ **THE COST OF IGNORING THE ORDER IS ON RECORD IN 9k.** Interceptions read 2.54% on
2026-09-06 — dead on target, produced by the fitted build the owner had already rejected on
WATCHING it. Treating that number as a thing to restore would have meant re-fitting the model
we are dismantling, and an afternoon of diagnosis was spent before the ordering was restated.

⚠️ **PRACTICALLY: THE HARNESS IS NOT THE PRIMARY INSTRUMENT.** It cannot see a press corner
standing in the wrong place, a receiver drifting parallel to the line, or a tight end crossing
the formation — every one of which was found by watching. Run the viewer first and the harness
to confirm, not the other way round.

Then, once it looks right, ask what can be defended:

1. **Legibility** -- a better blocker beats a worse one; a faster back outruns a slower one.
   `fit.legibilityError` already measures this as a minor term inside the fit and should be the
   main assertion. Measured: the line moves ypc -0.81 -> 9.81 between blocking 40 and 100.
2. **Variance** -- the same play twice does not give the same answer.
3. **Recognisability** -- a sweep looks like a sweep, a draw looks like a draw. The viewer is the
   instrument, and it is the only one that caught any of the seven.
4. **Sanity bounds, not targets** -- ypc in 3-6, sacks in 4-10. Something you notice breaking,
   not something you tune toward.

`bandError` stays as a **report**. It earned that: *"nothing finishes past fifteen yards"* found
the missing linebacker and *"one-to-three is starved"* found the retreating second level. It is
only harmful as an objective.

---

## 8. Build order

1. **`Picture`** -- the perception object, and route the 53 true reads through it. Start with it
   returning the truth, so nothing changes; then make it stale, then wrong, then incomplete.
   **STARTED 2026-09-09 (`98cd66e`).** `Seen`, `Picture`, `field.pictureFor` and `seenBy` are
   in and truthful, and `PursueBall` is the first objective deciding from one. Byte-identical
   -- band error 30.9 and ypc 5.37 either side -- at ~3% cost, every suite green.
   `test_picture.py` proves it can be WRONG: a falsified picture moves the defender's target
   while the field is unmoved.
   ⚠️ **THE FALSIFIABILITY TEST DOUBLES AS THE CONVERSION CHECKLIST.** It failed the first time
   it was pointed at a linebacker, because `LastLine` still reads the field. Fifteen objectives
   to go, and each one is done when that test passes against it.
   ⚠️ **A RATING IS KNOWN; A POSITION IS PERCEIVED**, and the boundary asserted itself on the
   first conversion: `pursuitLeverage` reads `mark.speed` and broke the instant its mark became
   a `Seen`. Ratings resolve to the real actor -- a defender knows #22 is fast because that is
   the scouting report, and does not know exactly where #22 is now.
2. **`observe` / `desire` / `attempt`** on the objective contract. **STARTED 2026-09-09.**
   `observe` is the `Picture` and is done. `desire` is on the contract and has its first real
   customer -- `PursueBall.desire` chooses between the ball and his leverage, gated by
   DISCIPLINE and by help he can actually SEE. `attempt` is unbuilt.
   ⚠️ **AND IT DIAGNOSED A REAL DEFECT RATHER THAN FIXING ONE.** Measured at n=700 with
   intervals, a sharper defence now reads: instinct +0.27 (better), vision +/-0.03 (flat, was
   -0.35 before the want existed), **discipline -0.31 (WORSE)**. Discipline buys leverage, and
   leverage is net-negative: 4.75 ypc with it against 4.53 without, over 1,800 carries. So
   `pursuitLeverage` COSTS the defence about a fifth of a yard a carry, and every attribute
   that increases leverage-taking inherits that. It was built to stop the defence converging
   in a pile and it has never been checked for whether it pays. **That is the next thing**, and
   it is a behaviour question, not a constant.
3. **Attribute-gated intent** at every decision site. **STARTED 2026-09-09.** `PursueBall`
   (ball vs leverage), `CarryTheBall` (downhill vs cutback) and `FillGap` (hold the gap vs
   chase) now decide rather than execute. Measured over 600 carries a side, a sharper defence
   reads: instinct **+1.70 ypc better**, vision **+0.68 better** (it was -0.35 before any of
   this), discipline **-0.56 WORSE**.
   ⚠️ **AND DISCIPLINE'S SIGN IS A DESIGN QUESTION, NOT A BUG.** Gap discipline is only worth
   having if the offence PUNISHES indiscipline. At the current cutback strength it reads -0.36;
   raise `STEER_CUTBACK_PULL` to 2.5 and the same attribute reads **+1.46**. ⚠️ The reversal
   RATE barely moves either way (~2%), so it is not the count of cutbacks -- a more
   daylight-sensitive carrier exploits a vacated gap with partial cuts that a
   "reversed by a yard" metric does not count, which means that metric under-measures the
   thing it was built to measure. Do NOT set the cutback strength to make an attribute's sign
   come out right: train prefers 0.55 and holdout preferred 1.2, so the band signal cannot
   settle it either. It is an owner call about how two-way the run game should be.

   **CONTINUED 2026-09-09.** `LastLine` (come downhill vs keep the cushion), `CoverMan` (play
   the ball vs play the man) and `LeadBlock` (stay in front vs go find somebody) now decide
   too. The last man's is the one with a clean A/B, because setting his extra cushion to zero
   reproduces the old distance rule exactly. Paired over 400 carries a side:

   | attribute on the deep man | old distance rule | with the want |
   |---|---|---|
   | discipline 60 -> 99 | **-0.16 ypc** | **-1.40 ypc** |
   | instinct 60 -> 99 | -0.29 ypc | -0.44 ypc |

   All four of his attributes now read the right way (discipline -1.06, instinct -0.68,
   tackling -1.68, vision -0.48 over 500 carries a side), and an undisciplined safety gives up
   5.87 ypc against a disciplined one's 4.47 -- honest kinematics mean depth spent early cannot
   be bought back, so wanting the wrong thing has a price.
   ⚠️ **`PassBlock`, `ProtectPocket` and `RunBlock` were skipped ON PURPOSE** -- see 9b.
   ⚠️ **The corner's want has NOT been measured at league level** -- and 9d, which claimed it
   could not be, is WRONG and retracted. The pass harness runs man coverage and builds a real
   `CoverMan` on every rep, so this is a measurement nobody has run rather than one nothing
   allows.
4. **Play data** -- lift formation and assignments out of the engine. `_STALK_BY_RECEIVER` and
   friends become the first play's data.
   **SURVEYED 2026-09-09**, so it starts from a list rather than a hunt. What is still engine
   constant and belongs to a play or a formation:
   - `OFFENSE_ALIGNMENT` / `DEFENSE_ALIGNMENT` -- one formation each, for every play in
     football. `OffenseCall.align` already patches the tight end out of it at run time, which
     is the tell: a formation is being expressed as an exception to a constant.
   - `_STALK_BY_RECEIVER` -- who a receiver blocks. Read once, in `offenseJob`.
   - `LEAD_BACK_DEPTH` / `LEAD_BACK_GAP_SHARE` -- the tight end's offset, i.e. formation.
   - `CORNER_DEPTH_BY_TECHNIQUE` -- press or off is a defensive CALL and currently arrives
     through an `align()` keyword rather than through `DefenseCall`.
   - `RUSHERS`, `DEEP_HELP`, `SECOND_LEVEL` -- who rushes and who drops is the FRONT, and
     `DefenseCall.front` exists and is read by nothing.
   What does NOT move, and why: `OFFENSE_LINE` / `DEFENSE_LINE` / `ANONYMOUS` are roster
   facts, not play facts, and `GAPS` / `GAP_ORDER` name the field rather than a call.
   ⚠️ **`DefenseCall.expects` is the line to delete**, and it is already commented as such.

   **BUILT 2026-09-09.** `Formation` is a dataclass; `PRO_SET` / `I_FORM` / `BASE_FRONT` are
   values built from the old constants, so the constants are now the base set's own spots
   rather than the league's only answer. `OffenseCall` carries `formation` and `stalk`;
   `DefenseCall` carries `formation`, `technique`, `rush`, `deep` and `second`. `offenseJob`
   and `defenseJob` read the call instead of the module.
   ⚠️ **VERIFIED IDENTICAL TO THE PREVIOUS COMMIT** across 220 actor-states -- six gaps, two
   concepts, three coverage techniques -- dumping every actor's alignment, front flag,
   technique and objective and diffing against a worktree. A data move must not move the
   league, and a run-harness A/B could not have shown that: the band error's own noise is
   larger than most of what this could break.
   ⚠️ **`towardAim` IS A SHIFT, NOT A SPOT.** The lead blocker's DEPTH belongs to the
   formation; how far he slides toward the hole belongs to the PLAY, because it is derived
   from the gap. Collapsing them either freezes the tight end over the centre or pushes the
   whole set sideways.
   ⚠️ **Two things the diff found, neither fixed here:**
   - **Offensive actors have never carried `onTheLine`.** `FieldState.align` stamps it inside
     its DEFENCE loop alone, so every offensive player sits at the dataclass default. Stamping
     them in `Formation.place` looked like closing an omission and is not: the test is a DEPTH
     threshold built for a defensive front, and at -1.5 it puts the QUARTERBACK in it. The
     offensive front is `OFFENSE_LINE`, a roster fact needing no flag. Inert today -- every
     live reader is defence-side -- so it is left unset rather than filled with a number that
     means something else.
   - **A PRESSING CORNER IS FLAGGED "IN THE FRONT", and it changes the run defence.** Press
     depth is 1.0, `align()` derives `onTheLine` from whatever depth it stood him at, and 1.0
     clears the 2.5-yard test -- so on a run he takes `FillGap` and fills an interior gap from
     the numbers, while `edgeSetters` stops counting him as a force player. Neither is anything
     a corner does. **Reproduced deliberately** so this change stayed a data move; case 6 of
     `test_formations.py` pins it, so removing it is a deliberate act with a failing test in
     front of it. Fix it with the coverage work, not here.
5. **Collapse the objectives onto the nine verbs.**
   **SURVEYED 2026-09-09.** Seventeen classes, 2,307 lines. The mapping:
   - **block** — `PassBlock` 66, `ProtectPocket` 84, `RunBlock` 355, `LeadBlock` 145
   - **pursue** — `PursueBall` 137, `LastLine` 132, `Contain` 85, `FillGap` 74, `DeepHelp` 267
   - **cover** — `CoverMan` 230, `CoverZone` 53
   - **read** — `ReadRun` 91, `ReadStance` 22
   - **route** `RunRoute` 112 · **carry** `CarryTheBall` 261 · **escape** `Dropback` 15
   - **shed** and **tackle** have NO class — they live inside the block contest and
     `contestCarrier`. Two of the nine verbs are not objectives at all, which is worth
     settling before the collapse rather than discovering during it.
   ⚠️ **DO NOT COLLAPSE BY NAME.** The five pursue classes share `interceptSpot` and the
   anticipation constant, and three of them share `pursuitLeverage` — but `FillGap` shares
   NEITHER, and `Contain` has no `desire` at all. Merging them into one class with five modes
   trades five honest classes for one that lies about being a single behaviour; the plan's
   goal is a vocabulary small enough for step 6's concepts to attach to, not a smaller class
   count. Extract what is genuinely shared (the intercept-and-anticipate tail) and leave the
   reads as separate objectives if that is what they are.
   ⚠️ **`RunBlock` at 355 lines is the largest objective in the file** and the natural first
   cut, being mostly gap arithmetic that is not about blocking.
6. **Concepts** -- draw, counter, play-action, RPO, expressed as lies told to the Picture.
7. **Retire the outcome dials**, one at a time, watching legibility and the viewer.
8. **Delete the distribution fit.**

---

## 9. Risks, named

- ⚠️ **Agency can dissolve the script.** Eleven freelancers is the mirror of today's problem, not
  a fix. `discipline` is the brake and must be load-bearing, not decorative.
- ⚠️ **The hooks can become ceremony.** If `observe` cannot return something false, it is three
  methods re-implementing `target`.
- ⚠️ **Removing the dials will move the numbers.** That is the point, and it will still be
  uncomfortable. The bounds in §7 are what to watch, not band error.
- ⚠️ **Perception is expensive.** 53 call sites, and a per-actor Picture on every tick. Build it
  truthful first and measure the cost before making it wrong.

---

## 9c. Why a runner's DISCIPLINE cannot pay yet (2026-09-09)

Owner: *"discipline is staying with your lead blocker, discipline is selling a fake on a
counter or play action, discipline is following the play call, but once the play is happening,
a good runner should be able to read and adjust. a disciplined runner with good instinct should
know when to find a different gap if the assigned one is stuffed."*

Built: the back's patience with his own call is his own. `bestGap` used a flat 0.25 margin and
consulted NO attribute, so every back in the league bailed at exactly the same provocation.
Discipline sets the BAR and instinct decides whether he is RIGHT about it, because the
congestion he counts comes out of his own picture.

Measured over 500 carries a side: **instinct +0.80 ypc** (a smarter back gains more, correct),
**discipline -0.93** (a disciplined back gains less).

⚠️ **AND THAT IS STRUCTURAL, NOT A TUNING MISS.** Every consequence of discipline currently
available to a RUNNER is a downside: it makes him follow a call that is sometimes dead. Its
upsides in the owner's own list are *selling a fake on a counter or play action* -- and those
CONCEPTS DO NOT EXIST YET (step 6). Discipline pays when the script is worth following, and a
script with no deception in it is only worth following when it happens to be right.

⚠️ Scaling the follow-your-blocker bonus by discipline was tried and REVERTED. It is genuinely
half of what discipline means, but that bonus is subtracted from a GAP'S SCORE, so raising it
makes the blocker's gap look better and the back changes gaps to follow him -- measured, a
disciplined back went from leaving his call on 25% of carries to 56%. "Follow your blocker"
fought "follow the call" and won. The trait needs a channel that does not run through the gap
read.

**Do not tune this sign.** Re-measure it after step 6.

---

## 9b. Ideas noted, not built

**A defensive call can SELL OUT on run or pass** (owner, 2026-09-09): guess right and it is an
advantage, guess wrong and it is a disadvantage. `DefenseCall` already has `front` and the
named-and-deletable `expects`, so the shape is there -- a call would bias every defender's
`ReadStance` and his read TIME rather than handing him the answer. ⚠️ It only means anything
once the read layer is real for everybody, because selling out is a bet, and a bet needs
something to be uncertain. Build it after step 1, not during.

**Discipline decides how faithfully the script is executed.** `offenseJob`/`defenseJob` already
receive the actor, so the seam exists; nothing reads an attribute there yet. This is step 3 and
it is where a player stops being a position and starts being a person.

**Two blocking sites were LEFT WITHOUT A WANT ON PURPOSE, and both for the same reason.**
`PassBlock` and `ProtectPocket` have an obvious-sounding decision -- set and mirror, or strike
him at the line -- and the block contest has no way to tell those apart, so building the want
would mean building the mechanism it decides between. That is a new outcome model wearing a
personality, which is the exact trade this plan exists to stop making. `RunBlock` is the same
one layer down: he drives the man off the play-side gap and there is nothing else he could
want. Revisit only if the contest ever grows an aggressive set. `LeadBlock` DID get one,
because the cost of both answers is already measured and written down in its own docstring --
hunting is what sent the tight end across the formation on 300 of 300 carries.

---

## 9k. ⚠️ THE OLD INTERCEPTION NUMBER IS NOT A TARGET TO RESTORE (2026-09-09)

⚠️ **READ THIS BEFORE 9f AND 9g.** Both diagnose 0.45-0.83% interceptions as a structural gap
and treat the shortfall as the thing to explain. The premise needs two corrections, in opposite
directions.

**First: the rate did move, and I moved it.** `initiative.FIELD_ARRIVAL`'s comment records the
field-arrival model measured on 2026-09-06 at **interceptions 2.54 against a real 2.3**. This
morning's harness read **2.75%** before any change of mine and **0.83%** after the
defender-keying fix (9e). So an afternoon of diagnosis got built on a number I had caused an
hour earlier, without checking whether it had ever been different. ⚠️ **Check whether a bad
number was ever a good number before explaining why it is bad.**

**Second, and this is the one that matters: THE OLD NUMBER IS NOT A TARGET** (owner, 2026-09-09:
*"a few days ago we had things tuned right but it didn't look like real football, so I wouldn't
take those previous numbers as anything to go off of"*). 2.54% was produced by the build this
whole plan exists to dismantle — constants fitted until the distribution matched, on a model
that measured correct and watched wrong. **Restoring it would be re-fitting.** The rate is an
output; the question is whether the mechanism underneath it is football.

⚠️ **SO THE KEYING FIX IS NOT A REGRESSION TO REVERT.** It gave every defender, for the first
time, real attributes, real speed and **a real press/off technique** — and press changes where
a corner STANDS, not how good he is: half of them now align at 1.0 yard instead of 6.0, and a
beaten press corner is out of the play entirely. **Press coverage has never run in this engine,
so it has never been calibrated.** That the rate fell when it switched on is information about
press, not evidence the fix was wrong.

⚠️ **WHAT THIS MEANS FOR STEPS 7-8.** They already say retire the outcome dials and delete the
distribution fit. This is the first live case: there is now a number that is FAR from football
and a mechanism that is CLOSER to it than what produced the better number. Take the mechanism.

---

## 9j. THE BALL AS AN OBJECT — BUILT, AND THE THREE RULINGS ON TOP (2026-09-09)

Owner's model, which is better than what was there: *"each receiver essentially has a sphere
around them based on their reach of where the ball has to be for them to catch it... so it's
just based on whether the receiver's route intersects with the ball's path at the right time."*

**Built.** `BallInAir` carries `origin`, `z0` and `total`, so `posAt`/`velAt` give position,
velocity and height at any instant. The parabola is determined by distance, flight time,
`GRAVITY_YPSS` and the two endpoint heights — **no new constant**. Verified on a real throw:
released 1.9 yd up, peaks at 4.98 (about 15 feet) at the midpoint, crosses the line at ~3.8,
lands at 1.2, launch speed 21.6 yd/s.

**`ballContact(field, ball, window)`** solves closest approach analytically over one tick's
window and returns `(slot, seconds, 'catch'|'deflect')`, earliest first.

⚠️ **SOLVED, NOT SAMPLED.** A ball moves **12-18 yards in one tick** against a volume ~4 yards
across, so testing at tick boundaries steps over **72%** of the volumes it passes through.
Sub-stepping does not rescue it: the movement dial's measured n=3 still moves the ball 5 yards
a slice, and a step small enough on average still fails at the extremes that matter — the
hardest throw (24 yd/s) and the smallest defender (a 3.4-yard volume). A quadratic is exact,
free, and cannot break when somebody later changes `MOVEMENT_SUBSTEPS`.

⚠️ **THE WINDOW IS ONE TICK, NOT THE FLIGHT.** Solving to the end would assume everyone carries
on as they are and delete reaction — *"so a corner breaking on the throw was decoration"*, which
this engine has already paid for once. Each tick men see, decide and move; the solve only
resolves the continuous event inside the step they just took.

### The three rulings

1. **First contact wins, and a tip becomes a NEW BALL** (owner). Not an outcome flag — a new
   trajectory that gets this same test, so anyone can come down with it.
2. **BATTING REACH IS NOT CATCHING REACH** (owner). A deflection is one hand at full extension
   with no control; a catch needs two hands and the body under it. `deflectVolume` is
   `DEFLECT_REACH_MULT` (1.35) wider and `DEFLECT_CEILING_ADD` (0.45) higher, and `ballContact`
   solves against the OUTER envelope then reports whether the ball was also inside the inner
   one. ⚠️ This is also the honest source of the **break-up / interception split**, which
   `squareToBall` was carrying alone — facing answers whether he catches what he reaches, reach
   answers whether he could only ever have touched it. One term was doing two jobs.
3. **A DEFENDER CAN PRE-COMMIT** (owner: *"DEs can also anticipate a throw and put a hand up
   before the ball is thrown"*). NOT BUILT — see below.

### ⚠️ GEOMETRIC OVERLAP IS NOT A PLAY ON THE BALL, and the gate is physics

Caught immediately on first run: the pass rusher sits **2.77 yd** from the release with a 2.08
yd volume, and the ball leaves at **1.9 yd** — inside his 2.55 ceiling. He contacts *every
single throw*. If overlap counted, every pass would be batted.

The honest gate is **dwell time against reaction time**, and both already exist:

| | ball speed | dwell in the volume |
|---|---:|---:|
| rusher beside the release | 21.6 yd/s | **0.193s** |
| corner on a 12-yard out | 14.0 | 0.297s |
| safety under a lofted ball | 7.0 | **0.700s** |

against `reactionOf`: **0.20s** at instinct 100, **0.33s** at 80, **0.45s** at 60. A ball
crossing a rusher's volume in 0.19s is unplayable by a man who reads in 0.33s; the same ball
hanging in a safety's for 0.70s is very playable. So tipped balls come out rare and
skill-gated, deep balls come out contestable, `instinct` earns a new job through a constant it
already owns — and a hard throw shortens every defender's window, which is the BENEFIT of arm
strength to set against the overthrow's cost.

### Still to build

- **wire dwell-vs-reaction into `ballContact`** so it returns plays rather than overlaps, then
  replace `resolveArrival`'s nearest-to-the-landing-spot test with it
- **pre-commitment** (ruling 3): a rusher who stops rushing and gets his hands up has an
  effective reaction of ~0 and can play a 0.19s ball. It belongs in the `desire` model — rush or
  get the hands up — and it must COST him pressure when he is wrong, or every rusher does it.
- ⚠️ **THE QUARTERBACK SHOULD SEE THE HANDS AND THROW AWAY FROM THEM** (owner). He currently
  cannot: there is no `Picture` in `initiative.py` at all, and his only misread is a scalar
  wobble on an openness number. This is the same QB-has-no-agency gap as `throw` and `escape`
  having no objective — the lane is a thing he should perceive and decide about.

---

## 9i. THE MOVER IS HONEST; EVERY DECISION ABOUT REACHING A BALL IS NOT (2026-09-09)

Owner: *"at every tick they should have a velocity and acceleration vector, which either help
them or work against them as they try to make a play on the ball."* They do. The MOVER uses
them. Nothing that decides whether a man can GET to a ball does.

**Honest today.** `advance(v0, accel, top, seconds)` is real kinematics (`v0*t + 0.5*a*t**2`,
with a recorded fix for a version that covered double distance). `moveToward` — *"He does not
start at top speed and he does not turn for free."* `speedKeptThroughTurn(agility, turnRadians)`
charges a hard cut. Actors carry `vx/vy` and `vxs/vys`.

**Not honest.** Both places that ask "can he reach the ball" use the same naive scalar:

```python
reach = (yardsPerRound(a.speed) / ROUND_SECONDS) * seconds * BALL_BREAK_REACH
```

`a.speed` is the top-speed ATTRIBUTE. No current velocity, no heading, no turn, no acceleration
from whatever speed he is actually at. A corner sprinting downfield AWAY from the ball is
credited with the same range as a safety standing flat-footed looking at it.

⚠️ **AND THE QUARTERBACK'S AIM IS CLAMPED WITH THE SAME FORMULA** — `_resolveThrow` limits the
lead to *"how far he can genuinely travel in the flight"*, computed exactly this way. ⚠️ **BUT
THAT CLAMP IS NOT THE BINDING CONSTRAINT AND SAYING SO WAS AN OVERSTATEMENT** (corrected on the
owner's challenge): it allows 11.69 yd and the ball is thrown at 6.50, well inside it. The
clamp bites only in the tail — long routes and hard adjustments — and on the defender's break
gate.

⚠️ **THE REAL REASON NOTHING IS UNCATCHABLE IS THE SHAPE OF THE MISS, NOT ITS SIZE.** Every
miss this engine can produce is a SCALING ALONG THE RECEIVER'S OWN LEAD VECTOR — `pull` moves
the ball short or long on the line from where he is to where he is going — plus a small uniform
scatter. So the ball is thrown **16.5 degrees off his running line** and he keeps running onto
it. **A ball thrown across him, or to the wrong shoulder, is not a category that exists.**
Nothing is assumed about whether he CATCHES it (`resolveArrival` still tests the radius and the
height, and he really is run there tick by tick) — what is nearly guaranteed is that he can
REACH it, because the miss almost never points anywhere he is not already headed.

⚠️ **So the trajectory work has a second requirement**: making the reachable set honest is not
enough on its own. The miss must be able to point somewhere he is NOT going, or an honest
reachable lobe will simply contain every ball anyway.

⚠️ **THE CORRECT SOLVER IS 128 LINES BELOW IT IN THE SAME FILE.** `interceptWhen(a, mark,
horizon)` bisects against `advance` and returns the earliest point he can actually reach;
`blockSpot` already uses it, with a comment reading *"A block IS a pursuit problem — the
difference is only where you aim."* It takes a `mark` carrying `vxs/vys`. **It would take the
ball unchanged, if the ball had a velocity.**

### Everything converges on one feature

Give `BallInAir` a real trajectory — release point, release height, total flight — and position,
velocity and height at any instant follow from `GRAVITY_YPSS` and the `T` that `chooseFlight`
already picks. No new constants. Then:

| today | after |
|---|---|
| the reachable set is a CIRCLE around a stationary receiver | a LOBE pointing where he is already going |
| `playTheBall` is a scalar reach test | an `interceptSpot` call, like every other pursuit |
| six objectives cannot see a ball at all | anyone under the path can play it |
| a ball has one height, at arrival | height along the path — tipped at the line becomes testable |
| a strong arm is strictly better | a hard throw that misses is less recoverable |

⚠️ **Measured context for the receiver's ease.** Median flight ~1.3s; he could travel **11.69
yd** (optimistic bound) and the ball lands **6.50 yd** from him — at 55% of his range, and only
**16.5 degrees** off his running line. So most of that distance is ground he was covering
anyway. He finishes **0.28 yd** from the ball against a **2.08 yd** catch radius: not stretching,
standing on it.

---

## 9h. ⚠️ TWO OUTCOME NAMES FOR ONE EVENT, AND IT INVALIDATED MY OWN MEASUREMENTS (2026-09-09)

`field_state.resolveArrival` returns **`'intercepted'`**; `initiative` translates that into the
public result as **`state.outcome = 'interception'`**. Two names for one event, one internal and
one external, differing by three letters.

Every ad-hoc harness written during this investigation counted `'intercepted'` on the PUBLIC
result — a key that is never present — so the interception column was **structurally zero
whatever the engine did**. Two conclusions were drawn from it and both are retracted:

- *"the corner's temperament produces INT 0.00% in all three arms"* — the column was zero
  regardless of temperament
- *"the overthrow produces zero interceptions"* — a broken counter, not a result

⚠️ **THE OWNER CAUGHT IT FROM THE OUTSIDE**, on the grounds that a defender NEVER intercepting
is improbable on its face — which is the right instinct and the one the numbers should have
provoked in me. A measurement that returns a clean zero deserves more suspicion than a
measurement that returns something awkward.

⚠️ **THE ONE HARNESS THAT WAS RIGHT hooked `resolveArrival` DIRECTLY** and read its return
value, which is why `9f`'s pipeline numbers (5 picks in 676 balls, 0.7%) agree with the full
harness's 0.83% while every other probe said 0.00%. Reading the event where it HAPPENS rather
than where it is reported is what saved it.

⚠️ **`realroster_check` uses the right key and has all along**, so the league figures quoted in
9e and 9f are sound; only the ad-hoc probes were wrong.

**Fix the names, not the probes.** One event should have one name. Until then, anything counting
pass outcomes must use `'interception'` on a `resolve()` result and `'intercepted'` on a
`resolveArrival()` tuple, and that distinction is a trap for the next person.

---

## 9g. THE FOUR CAUSES OF AN INTERCEPTION, AND WHICH ONES THIS ENGINE HAS (2026-09-09)

Owner's taxonomy, which is a better frame than the one the measurement started from. Two of
the four **cannot happen at all**, which explains 0.45% against a real 2.3% far better than any
constant does.

| cause | state |
|---|---|
| **underthrown**, the covering defender takes it | modelled — but the receiver TRACKS the ball, so he runs the miss down |
| **overthrown**, a safety takes it | **WAS IMPOSSIBLE** — now built, see below |
| **corner undercuts the route** (mostly zone, QB never saw him) | mechanism exists, fires 3.7% at neutral; zone is never measured; the QB's "didn't see him" is a scalar wobble |
| **tipped at the line** | absent |
| **somebody jumps it along the way** | **STRUCTURALLY IMPOSSIBLE** — the ball has no path |

### The overthrow — BUILT

The lead was scaled by a `pull` capped at 1.0, so the ball always landed BETWEEN where the
receiver was and where he was going: 82% of the way at accuracy 60, 91% at 80, 100% at 100.
**Every miss in the league was short.** `ANTICIPATION_SPREAD` adds an error around that centre
so a poor passer can also sail one past the lead point.
⚠️ **The short BIAS is kept**, because it is a deliberate claim (`ANTICIPATION_FLOOR`'s own
comment: a poor passer's characteristic error is throwing to where the man IS). The floor stays
the CENTRE and the spread is added around it, rather than symmetrising the miss and deleting
the claim.
⚠️ **The spread must shrink FASTER than the bias**, or accuracy buys nothing in frequency. Linear,
the overthrow rate came out FLAT at ~11% from accuracy 60 to 90 — the threshold in sigmas is
`(1-FLOOR)(1-a)/(SPREAD(1-a))` and the `(1-a)` cancels. At `**1.4` it falls
**11.4 / 9.2 / 5.6 / 1.9 / 0%** across 60-100.
⚠️ **The error is drawn ONCE** and reused by the re-lead loop, or he leads his man by one error
and throws by another — the exact lead-and-flight inconsistency that loop exists to close.

### The flight path — NOT BUILT, and HEIGHT is part of it

`BallInAir` carries `at` (where it comes down) and `seconds`. There is no trajectory, so
`resolveArrival` can only ask who is near the arrival point and **nobody can be under the ball
on its way**. That is what makes a tipped ball and a jumped-in-the-lane interception
unreachable rather than merely rare.

⚠️ **HEIGHT HAS TO BE A COMPONENT OF THE PATH** (owner, 2026-09-09). The ball already has a `z`
at ARRIVAL and `reachCeiling`/`catchStretch` already answer whether a man can play a ball at a
given height — but a single arrival height cannot say whether the ball was six feet up as it
crossed the line of scrimmage. Without height along the path, "tipped at the line" has no test
to fail: every ball would be battable by whoever is standing under it, and a lineman would swat
deep balls that sailed ten feet over him. The trajectory and the height are one feature, not
two, and building the path without it would produce exactly the wrong football.

---

## 9f. THE INTERCEPTION DIES AT "WHO GETS THERE", NOT AT THE PICK (2026-09-09)

Interceptions run **0.45% of attempts against a real 2.3%**. Instrumented over 676 balls
actually in the air:

| | |
|---|---:|
| a defender is IN RANGE of the arrival point | **72.3%** |
| a defender is FIRST to it | **4.0%** |
| intercepted | 0.7% |
| receiver's distance to the ball (p50) | **0.28 yd** |
| nearest defender's distance (p50) | **1.51 yd** |
| catch radius | 2.08 yd |

⚠️ **THE PICK ROLL IS NOT THE PROBLEM AND NEITHER IS FACING.** When a defender IS first to the
ball his mean pick chance is **0.296** — over 27 such arrivals that predicts 8.0 interceptions
against 5 observed, which is sampling noise. `squareToBall` runs p50 **0.65**, so the ^1.4
exponent is not eating the rate either. Both were prime suspects and both are exonerated.

⚠️ **THE DEFENDER IS THERE AND NOT CLOSEST.** He is inside the catch radius on nearly three
quarters of throws and wins the race on four percent of them, because the ball lands
essentially ON the receiver — 0.28 yards. Everything upstream is working; the geometry at
arrival is what refuses the interception.

⚠️ **AND THE CAUSE IS A DESIGN DECISION ALREADY WRITTEN DOWN, not a bug.** The targeted
receiver TRACKS the ball (`playTheBall(mine=True)` → `perceivedArrival`), and the file says
why: *"a ball thrown wide is a ball the receiver can run to — that is what tracking is, and it
is correct football... He cannot run UP. Height is where a miss survives the flight."* So
horizontal inaccuracy is absorbed by construction, and a mis-thrown ball does NOT hand the
trailing defender a closer path to it. The systematic-miss model's stated purpose — *"a poor
passer now throws the interception the coverage model was already built to take"* — does not
happen, because the receiver simply runs to the miss.

### Two levers, and it is an owner call which

1. **Corners rarely break on the ball.** `CoverMan.desire` weighs `edge` (yards closer to the
   arrival point than the receiver), and since the ball is aimed AT the receiver that term is
   almost always negative. A neutral corner needs **+0.60 yards** of believed edge, a
   disciplined one **+2.65** — measured, they play the ball **3.7%** and **0.0%** of the time.
   That bar is mine and I made it up; 4% is not football.
2. **The receiver's tracking is perfect enough to erase accuracy.** Scaling his read of the
   arrival point by `vision` already exists in `perceivedArrival`; making a poor tracker
   genuinely fail to run a bad ball down is the other way to let the defender arrive first.

⚠️ **DO NOT REACH FOR `PICK_AT_EVEN`.** It is the roll, the roll is measured correct, and
raising it would buy the target rate by making every rare arrival pay double — the exact
"fit the distribution" move this plan exists to stop.

### Noticed on the way: TWO MISS MODELS ARE LIVE AND THEY STACK

`initiative._resolveThrow` computes the anticipation miss (`anticip`, :1111 — the ball pulled
back toward where the receiver IS) **and** still applies the old random scatter
(`miss * cos(ang)`, 1.2-3.4 yards in a uniform direction) at the final `fld.throw(...)`, :1140.
The comment above the anticipation model says it REPLACED the scatter — *"instead of scattering
harmlessly in a circle"* — and the circle was never deleted. Same family as the `techniques`
keying: a fix that was added without removing what it replaced. ⚠️ It is probably NOT the
interception cause (the receiver tracks the ball wherever it goes, so the circle moves the
meeting point rather than creating separation) but it is stale duplication in the one function
where placement is decided, and `throwQuality` is computed there and read by NOTHING.

---

## 9e. NO DEFENDER HAS EVER HAD ATTRIBUTES ON THE PASS PATH (2026-09-09)

Found by finally running the pass harness against `CoverMan.desire`, which is what §9d wrongly
claimed was impossible. The measurement came back **byte-identical across three temperaments**
— completion, interceptions, sacks, YAC and separation all to the decimal, with the want firing
at the same 4.1% in every arm.

`initiative.resolve` builds its defenders from `defense['coverage']`, a map keyed by **the
receiver each one covers** (`wr1`, `wr2`, `te`). It handed that dict straight to `align()` as
`defAttrs`, `defenseSpeeds` AND `techniques`, while the field's defensive actors are `cb1`,
`cb2`, `s`, `de`, `lb`, `dl1`..`dl5`. **Zero key overlap.** So on every pass measurement this
project has ever taken, every defender played at the dataclass default of 80 — no attribute, no
speed, no technique.

⚠️ **A COMMENT THREE LINES ABOVE IT CLAIMED THE OPPOSITE**, and that is the transferable
lesson: *"THE FIELD NEVER KNEW PRESS FROM OFF ... a decision the scheme makes, with nobody
listening"* — and the fix it describes passed `techniques=` under the wrong key, so nobody was
still listening. **A parameter being THREADED is not the same as a value ARRIVING**, and only a
test that reads the ACTOR can tell those apart. `test_defender_attrs.py` does; reverting the
keying fails 8 of its assertions.

⚠️ **FOURTH INSTANCE OF THE RECURRING FAULT AND BY FAR THE LARGEST.** The others were one
attribute on one side (`defAttrs` dropped on the run path, defensive flair missing from both run
harnesses, the tight end's `blocking`). This one flattened the ENTIRE secondary in EVERY pass
measurement — so the sack curve, the completion rate and the pass-rush terciles in
`realroster_check` were all measured against a secondary of clones.

### What the sweep says now that it can say anything

900 dropbacks an arm, every corner in the league pinned to one temperament:

| corner | plays the ball | comp | INT | YAC |
|---|---|---|---|---|
| bold + undisciplined | **35.1%** | 71.4% | 0.00% | 7.98 |
| neutral | 3.7% | 69.1% | 0.00% | 10.15 |
| safe + disciplined | **0.0%** | 70.1% | 0.00% | 10.50 |

⚠️ **ONLY THE FIRST COLUMN IS TRUSTWORTHY.** It is measured on the decision itself and moves
0 → 35%, so the want is unambiguously live. The outcome columns are NOT paired: a different
decision consumes different randomness, so the arms diverge — and `sack%` (5.22 / 4.67 / 3.56)
proves it, since corner temperament cannot affect the pass rush. Read completion and YAC as
noise until a paired design exists.

⚠️ **INTERCEPTIONS ARE 0.00% IN ALL THREE ARMS, and that is the real finding.** A corner
playing the ball on a third of covered throws never comes down with one. `realroster_check`'s
own header agrees: **INT 0.45% of attempts against a 2.3% target.** So the gamble currently has
no upside to gamble FOR — which makes "play the ball" a dominated choice and the want a
personality with no stake. That is a defect in the catch contest, not in the want, and it
should be settled before `CoverMan` is touched by step 5.

---

## 9d. ~~THE PASSING GAME HAS NO END-TO-END HARNESS~~ — **WRONG, RETRACTED 2026-09-09**

⚠️ **THIS SECTION WAS FALSE AND IT WAS RECORDED AS "the largest measurement hole in the
project", in this plan AND in the handoff.** Read it as a worked example of a bad finding, not
as a finding.

**The claim was:** `realroster_check` drives `initiative.resolve`, whose `_coverageJobs` hands
every defender a `Zone`, so `CoverMan` is never constructed on the only pass path with real
players behind it — two coverage models, one league.

**What is actually there** (`initiative.py:363-371`):

```python
coverage=self._coverageJobs() if self.zoneCall else
         {_COVER_BY_RECEIVER[r['slot']]: r['slot'] for r in self.receivers ...}
```

It BRANCHES. `_coverageJobs` runs only under `zoneCall`, and `zoneCall` is
`coverageType in ('zone', 'match')` with **`'man'` as the default** (`:235`).
`realroster_check` never sets `coverageType` at all — so the entire measured harness runs MAN
coverage, the map is `{cornerSlot: receiverSlot}` strings, and `defenseJob` builds a real
`CoverMan` on every rep. The corner's want has been measurable the whole time.

⚠️ **MEASURED, not merely re-read.** Instrumenting `assignObjectives` over 40 reps of the
harness counts the defensive objectives it really builds: **`RushPasser` 263, `CoverMan` 97,
`DeepHelp` 40, and `CoverZone` ZERO.** `_coverageJobs` is never called on this path.

⚠️ **HOW IT HAPPENED, because the shape matters more than the fact.** I read `_coverageJobs`,
saw it return Zones, and never read the line that calls it. Then a synthetic probe returned all
zeros — for an unrelated reason, an uncatchable throw geometry — and I took that as
confirmation instead of as the instrument failing. A wrong diagnosis plus a broken instrument
agreeing with each other is not evidence; it is the same mistake twice.

⚠️ **What survives.** The observation that steps 2 and 3 were measured entirely on RUNNING
plays is still true, and still worth acting on: nothing has measured the corner's gamble at
league scale, not because it is unreachable but because nobody has run the pass harness against
it. That is an afternoon's measurement, not a structural repair.

⚠️ **What does NOT survive:** "there are two coverage models", "step 4/5's real job", and the
claim that a data refactor is blocked on it. `initiative.resolve` genuinely does have its own
statistical layer over the field, and consolidating that is still worth doing — but it is a
consolidation, not a hole, and the zone path is a real supported call rather than an accident.

---

## 10. Carried over, still open

- 4-7 heavy (41% against a real 30), 7-15 light (10% against 18): the middle is a yard short.
- Nothing finishes between 12 and 25 yards, under every constant combination tried.
- Pass rush soft: 4.8 sacks against a real 7.0, given away by a fit buying run shape.
- `daylightLane` is dead code with no callers and looks exactly like the live read.


---

## 14. THE BLOCK CONTEST AS PHYSICS — plan, 2026-09-10

This is step 3's deferred item (§9b) and the first real bite at step 7. It is **not a new
subsystem**: the behaviour the owner describes is already written in two places and is locked
by one shared line.

### 14.1 What is actually wrong

`dragOn` returns a SHARE, and `moveToward` spends it as TIME:

```python
seconds = ROUND_SECONDS * fraction          # fraction carries the drag share
room    = accel * seconds                   # how much his velocity may CHANGE
step    = sp * seconds                      # how far he moves
allowed = turnRateOf(agility) * seconds     # how fast his hips come round
```

So a blocked man is not pushed, held or slowed — **he experiences less time.** Measured over
4,804 blocked rounds at rating 80:

| | measured | a force would give |
|---|---|---|
| speed while blocked | 1.52 yd/s (top 8.40) | — |
| **change in speed per round** | **+0.431 yd/s** | clearly negative |
| **hips turned per round** | **5.0°** of the 270° his agility allows | free to work |

⚠️ **A BLOCK NEVER SLOWS ANYBODY.** His speed RISES while blocked. Nothing opposes his motion.

⚠️ **AND THE TWO PLACES THAT ALREADY IMPLEMENT "GET AROUND HIM" ARE BOTH DEFEATED BY THAT ONE
LINE.** This is the important part, and it is why the fix may be small:

- **`RushPasser.target` already bends the approach** around obstructing bodies, deliberately,
  with its own measured note about why it offsets the PASSER rather than aiming beside the
  blocker. The intent to get around exists.
- **`dragOn`'s own comment already claims the escape is open**: *"IT IS DIRECTIONAL, so this
  costs him only the way he is trying to GO. He is free to work laterally, try a move, or come
  off the block — which is what stops this being the freeze again under another name."*

He is steering into a bend he is not permitted to turn into. **The design intent is already the
owner's; the mechanism contradicts it.**

### 14.1b ⚠️ THE TARGET IS ONE PHYSICAL MODEL, NOT A BETTER BLOCK CONTEST

Owner, 2026-09-10: *"I just want to make sure the path we're on is to make every player a
physical object that can apply force to others and have force applied to them. and not have
some constants to try to synthesize behavior."*

**§14.2's first draft did not do that** — it made the BLOCK a force and left every other contact
as its own model. Surveyed, there are **six contact models on this field and not one of them is
a force:**

| site | what it outputs | composes with the others? |
|---|---|---|
| `dragOn` | a share of TIME | no |
| `_resolveEngagements` (the shed) | a rating-point DICE ROLL | no |
| `_pocketDrift` | YARDS of give (zeroed under the impediment model) | no |
| `_driveTheBlocks` | direct POSITION WRITES | no |
| `_resolveJams` | `jamShare`, another SHARE | no |
| `contestCarrier` (the tackle) | a PROBABILITY ROLL | no |

⚠️ **AND NO `Actor` HAS MASS.** `power` stands in for it in exactly one line — `dragOn`'s
`cost *= 0.6 + 0.4 * (other.power / 80.0)`, commented *"MASS IS POWER"* — and nowhere else.

So six mechanisms each answer "what happens when two men meet" in a different currency, and a
player who is being blocked AND jammed AND in traffic has three unrelated penalties applied to
him in three unrelated ways. **That is the constants-synthesising-behaviour pattern at its
root**, and fixing blocking alone would leave five of them standing.

### 14.1c ⚠️ THE GOVERNING RULE — ONE SET OF PHYSICAL RULES, FOR EVERYBODY

Owner, 2026-09-10: *"every player should have the same contact modeling and physics, we
shouldnt be having separate physics models for difference concerns. every player follows the
same physical rules."*

⚠️ **THIS IS STRONGER THAN "MAKE THE SIX INTO FORCES", AND THE DIFFERENCE MATTERS.** Converting
each of the six leaves six SITES with better internals. The rule says the sites stop existing:

> **Contact is resolved ONCE, identically, for every player on the field. Role decides only
> WHERE A MAN IS TRYING TO GO (his objective) and WHAT BODY HE HAS (mass, strength, reach,
> turn rate). Nothing else may branch on what he is "doing".**

So there is no block force, no jam force, no tackle force. Two bodies occupying the same space
push on each other, and a "block" is nothing more than **an offensive player whose intent is to
stand between a defender and the passer.** The physics of him being there is the physics of
anyone being there.

⚠️ **THE TEST**: `grep` the contact resolution for `isinstance(..., PassBlock)`, `RunBlock`,
`RushPasser`, `slot in OFFENSE_LINE`, or `side ==`. If the physics branches on any of those, it
is not one model. (Today `dragOn` branches on side and on objective class via `_impeding`, and
`_driveTheBlocks` branches on objective class and side. Both must go.)

### 14.1d ⚠️ TWO THINGS THE RULE MAKES HARD, NAMED NOW RATHER THAN DISCOVERED

**1. What physically ends a play — SETTLED BY THE OWNER, 2026-09-10.** *"tackles and getting
the ball carrier down will need some work, some of it may still need to be weighted dice rolls,
but runner momentum vs the tackler, strength, tackling ability, all those forces have to be
factored in to see if the runner is actually brought down."*

⚠️ **THE ROLL MAY STAY; ITS INPUTS MAY NOT.** That is the whole ruling and it resolves the
tension cleanly — a tackle is a contest and a contest can be stochastic, but **the odds must be
computed from physical quantities the integrator already produces**, not from a tuned
attribute-difference table. The line to hold: *no constant may set the ODDS; constants may only
describe BODIES.*

⚠️ **AND MOMENTUM IS NOT IN THE TACKLE TODAY — AT ALL.** The live expression is

```python
elusive = 0.6 * rb.agility + 0.4 * rb.power
chance  = (TACKLE_AT_EVEN + (a.tackling - elusive) * TACKLE_SWING) * tackleQuality(a, rb, when)
```

Neither man's **mass** and neither man's **velocity** appears. **A carrier at full stride and a
carrier standing still are brought down at the same rate**, and `TACKLE_AT_EVEN` / `TACKLE_SWING`
are two tuned constants doing all the work. `tackleQuality` is the one honest term already
there — it reads the ANGLE of approach against the carrier's own velocity, plus how much of the
tick the tackler had left — and it should survive largely as is.

**What the contest must read after the integrator lands:**

| term | today | after |
|---|---|---|
| carrier momentum | **absent** | `mass × velocity` — a quantity the integrator produces |
| tackler momentum | **absent** | same, and the CLOSING component is what matters |
| collision geometry | `tackleQuality` (angle + control) | keep |
| strength | `rb.power` inside a fitted blend | his body's strength, against the tackler's |
| tackling ability | `a.tackling` inside a fitted blend | the skill term — the one genuinely non-physical input, and it belongs |
| the constants | `TACKLE_AT_EVEN`, `TACKLE_SWING` | **gone** — the odds fall out of the above |

⚠️ **A HIT IS AN IMPULSE BEFORE IT IS A ROLL.** Two bodies meeting exchange momentum whatever
the roll says, so the collision should affect both men's velocity through the ONE contact model
(§14.1c) and the roll then decides only whether the hold sticks. That ordering is what keeps
this from being a bespoke tackle physics: the hit is the same physics as any other contact, and
only **grip** is special.

⚠️ **THE RUN BAND RIDES ENTIRELY ON THIS.** Settle it before stage 5, not during — and expect
`BREAK_SPEED_COST`, `BREAK_YARDS_BOUGHT`, `FORWARD_PROGRESS_YARDS`, `BLOCKED_AT_EVEN` and
`BLOCKED_TACKLE_RELIEF` to be re-derived or deleted along with the two odds constants.

**2. `engagedWith` probably does not survive.** Pairing two men is a bespoke concept — under
one contact model there is no pair, only bodies near each other and the forces between them.
Everything hanging off it goes with it: `engagedTicks`, `blockRoll`, `_pairTheLine`,
`_reformEngagements`, `_canStillBlock`, `_shedThisRound`, `_beaten`. ⚠️ **That is a very large
blast radius** — `engagedWith` is read in at least a dozen places including tackle relief,
pursuit and the play feed — so it is a stage of its own, and it is the point of no return.

⚠️ **A LEGITIMATE FALLBACK IF THE PAIRING TURNS OUT TO BE LOAD-BEARING:** keep `engagedWith` as
a *derived* fact (these two bodies are in sustained contact) rather than an *assigned* one. That
still satisfies the rule — it is an observation about physics, not an input to it — and it keeps
the readers working. Decide this with measurement, not in advance.

### 14.1e ⚠️ WHERE THE DICE ARE ALLOWED — the general rule

Owner, 2026-09-10, on the catch: *"we can't model the physics of everything. but we can model
the receiver running their route and reaching for the ball. the actual catch decision may need
to fall back on a dice roll."* Same shape as the tackle ruling, so it is a RULE, not two
rulings:

> **Physics decides where every body and the ball ARE and how fast they are MOVING. A discrete
> outcome that turns on something the model does not simulate — grip, hands, concentration, the
> ball's rotation — MAY be a weighted roll. The weights must be computed from the physical
> state the model already produced, never from a tuned table.**

Three consequences, and the third is the test:

1. **The roll is the LAST step**, after physics has put everyone where they are. It never
   decides position, only what happens at a position.
2. **No constant may set the odds; constants describe bodies.** (mass, strength, reach, hands,
   tackling, turn rate.)
3. ⚠️ **If you cannot name the physical quantity a term stands for, it is a synthesised
   behaviour.** `TACKLE_AT_EVEN` names nothing. `catchStretch` names how far he had to reach.

⚠️ **THIS IS ALSO WHERE THE RULE STOPS.** Not everything needs a roll: the block shed should be
GEOMETRIC (§14.2, stage 6) because "am I past him" is a question physics can answer completely.
Reach for the dice only when the model genuinely does not simulate the deciding factor.

### 14.1f The catch, measured against that rule

`field_state.resolveArrival` is in **better shape than the tackle** — most of the physics is
already there and only the odds are synthetic.

**Already physical, and should survive:**

| term | what it is |
|---|---|
| `dR` / `dD` | how far each man actually is from the ball's arrival point |
| `catchStretch(r, z, dR)` | how far he must extend, **including the ball's HEIGHT** |
| `canR` / `canD` | the reach-volume test — can he play it at all |
| `squareToBall` | whether he is looking at it, or has his back to the throw |
| `(dR - dD)` | how much one man beat the other to it |

**Synthetic, and to be re-derived:** `PICK_AT_EVEN`, `PICK_SWING`, `PICK_FACING_EXP`,
`DROP_AT_EVEN`, `CONTEST_DROP`, and the bare `0.06` / `0.30` / `0.004` in the same expression.

⚠️ **AND ONE PHYSICAL INPUT IS MISSING ENTIRELY: THE RECEIVER'S VELOCITY RELATIVE TO THE BALL.**
The catch reads DISTANCE (`stretchR`) and never RELATIVE MOTION, so a ball led perfectly into a
receiver's stride and one thrown behind him that he must reverse for are the same catch at the
same odds. That directly contradicts a standing owner ruling — *"a receiver should preserve
their velocity through the catch, unless due to an underthrow they need to reverse course"*
(2026-09-09) — which is a statement ABOUT relative velocity, currently unexpressed in the
outcome.

⚠️ **BALL SPEED IS ALSO AVAILABLE AND UNUSED.** `BallInAir.velAt(t)` exists and is real; a
bullet arriving hot and a soft touch pass are not the same catch. Both terms are free — the
integrator and the trajectory already produce them.

#### The two missing terms, specified (owner, 2026-09-10)

**1. A BALL THROWN BEHIND HIM.** *"it should be difficult to catch a ball thrown behind them
because their momentum is carrying them away from where the ball crosses their path."*

The term is the receiver's **momentum against the direction to the ball**: with `d` the vector
from him to the arrival point and `v` his velocity, a negative `d · v̂` means the ball crosses
behind him, and the cost scales with **how fast he is going** as well as how far behind it is.
A stationary receiver reaching back is a nuisance; one at full stride is being carried away from
it, which is the owner's sentence exactly.

⚠️ **THIS IS NOT `squareToBall`, AND THE DISTINCTION IS THE WHOLE POINT.** Facing is where his
head and shoulders are; momentum is where his legs are taking him. He can turn and look at a
ball he is still running away from. They are different quantities and only the first exists
today — ⚠️ **and it is read ONLY on the interception branch**: the drop expression carries no
facing term at all, so a receiver's own orientation does not currently affect his own catch.

**2. HARD BALLS ARE HARDER TO CATCH, AND THE PENALTY IS AN INTERACTION WITH `hands`.** Owner:
*"balls thrown harder are more difficult to catch and would be prone to more drops for
receivers with a low hands attribute."* So it is **not an additive term** — ball speed × (1 −
hands quality), so elite hands are near immune to a bullet and poor hands are punished by it.
Arrival speed comes from `BallInAir.velAt(t)`, which is real and unread.

⚠️ **AND THIS ONE PAYS FOR ITSELF IN BEHAVIOUR, NOT JUST REALISM.** `chooseFlight` already lets
the quarterback PICK his flight time between the fastest ball his arm owns and the ballistic
slowest, aiming to arrive as the receiver does. Once a hard ball is harder to catch, that choice
becomes a genuine trade — **drive it in to beat the defender, or take something off it so your
man holds on** — decided by who the receiver is. Nobody scripts that; it falls out of two
existing mechanisms being connected. It is the clearest example in the plan of physics
producing a decision instead of a constant naming one.

⚠️ **SO THE CATCH IS A CHEAPER WIN THAN THE TACKLE** and does not depend on the integrator. Both
terms already exist (`velAt` on the ball, velocity on the actor), so it can be done any time
after stage 1, independently, and is the best available way to prove the rule before committing
to the expensive stages.

### 14.2 The shape of the fix — ONE model, blocking as its first consumer

**Every actor is a body: mass, momentum, and a force accumulator.** One integrator:

```
each tick:   F = sum of every force on him this tick
             a = F / mass                 (his own drive is a force too)
             v += a * dt                  (capped by top speed)
             x += v * dt
```

Then a block, a jam, a tackle, a body in traffic and his own legs are **the same code with
different force vectors**, and they compose for free because forces add. The parameters that
remain are **mass, strength, reach, turn rate** — properties of a body, not rates of an outcome.

⚠️ **MASS IS NOT A NEW ATTRIBUTE TO INVENT** — derive it from `power` and position, which is
what `dragOn` already does informally. A lineman is heavy, a corner is not.

⚠️ **HIPS ARE ORIENTATION, NOT FORCE.** `turnRateOf(agility)` stays a body property and is
never gated by contact — that is §14.1's finding and it is independent of the force work.



Not "add a force term". Split what `seconds` conflates, then let the existing behaviour run:

1. **Time is time.** `seconds` becomes the real tick length for everyone. Contact stops buying
   or spending clock.
2. **Contact is a resistive ACCELERATION**, opposing the rusher along the axis to the man on
   him, sized by the strength differential (`blockRating` against his drive). If it exceeds his
   drive he decelerates — that is the pocket holding. If it does not, he works through slowly —
   that is going THROUGH.
3. **Resistance is anisotropic**: strong along the blocker's axis, weak laterally. That is what
   makes going AROUND a real option and what gives `agility` a job it does not have today.
4. **Hips are never gated by contact.** `turnRateOf(agility) * realSeconds`, always.
5. **The shed becomes geometric, not a roll.** He is past when his own motion has taken him
   past — which `_canStillBlock` already tests positionally, and which §11 measured as
   unreachable *precisely because he could not move*.

### 14.3 Constants this is expected to DELETE

Step 7, concretely. Each is an outcome dial standing in for the physics above:

`SHED_ADVANTAGE` · `RUN_SHED_ADVANTAGE` · `BLOCK_DECAY_PER_TICK` · `RUN_BLOCK_DECAY_PER_TICK` ·
`BLOCK_ENGAGED_DRAG` · `BLOCK_ENGAGED_FLOOR` · `blockRoll`/`BLOCK_ROLL_SD` · `SHED_STRIDE` ·
`SHED_RECOVERY_SECONDS` · `BEATEN_RECOVERY_SECONDS` (mine, from §11 — it should not survive
this) · possibly `POCKET_GIVE_PER_TICK` and `_pocketDrift` entirely.

⚠️ **A constant that survives must be a PROPERTY OF A BODY** (mass, strength, reach, turn rate),
not a rate of an outcome. That is the test for whether this landed.

### 14.4 Build order — the integrator first, then the six models onto it

⚠️ **STAGE 0 FIRST, AND DO NOT SKIP IT.** Capture the current run AND pass bands before
touching anything: ypc, stuff rate, 20+ rate, band error, sacks, pressure, completion, YAC.
§12 records that the blocking constants were co-fitted across both phases, and the fitter's own
note says fitting drag on the run alone once took the sack rate from 6.18% to 0.21%.

| stage | change | state / verification |
|---|---|---|
| **0** | Capture the run and pass bands before anything moves. | ✅ **done** `6aebcc1` — §17 of the handoff |
| **1** | **Free the hips** — `turnRateOf` uses real seconds, not dragged seconds. Independent of everything below and may be most of the blocking fix on its own, since the steering already exists. | ⛔ **tried, measured inert, REVERTED** `32630c1`/`92eb386` — §18. The justification was a misread; the cap never binds. Re-apply at stage 4 where a force model can justify it, and **do not carry the patch in the meantime**. |
| **2** | **Mass and a force accumulator on `Actor`**, and an integrator that sums them. Nothing applies a force yet, so his own drive still moves him exactly as now. | ✅ **done** — `massOf`, `Actor.mass`/`applyForce`/`clearForces`/`_integrateForces`. **Byte-identical**: `realrun_check.py 7` output identical to `3c30b84`'s, all 21,000 plays. §19. |
| **3** | **His own legs become a force.** Self-propulsion moves onto the accumulator; top speed stays a cap. | ✅ **done** — **the 3,000-carry run phase is byte-identical**; the pass phase moved by the FLOATING-POINT FLOOR (sack 1.47→1.51, i.e. **7 plays in 18,000**), which is inherent: `dv → dv/dt·m → /m·dt` cannot round-trip exactly. ⚠️ **That floor is now a measured number and §18's "the pass harness is deterministic so small moves are real" needs it** — see §20. |
| **4** | **Contact becomes a force**, starting with the engaged block: a normal force along the axis between them, sized by strength differential, weak laterally. Deletes `dragOn`'s engaged branch. | ✅ **done** — `resolveContact`, one role-free law: rigid normal constraint + inelastic normal impulse + Coulomb friction, with each man BRACING at `mass × burst × blockRating`. `BLOCK_ENGAGED_DRAG` and `BLOCK_ENGAGED_FLOOR` deleted. **The rush finally discriminates**: sack% by rusher tercile 1.19/1.53/1.70 → **1.82/3.16/4.42**; sacks 1.47 → 3.13, pressure 10.83 → 13.21, stuffs 15.1 → **18.3 against a real 18.0**. Run median and the 4-6 band unimproved. §21. |
| **5** | **DELETE the other five**: ⚠️ **`contestCarrier` FIRST**, then traffic drag, the jam, `_driveTheBlocks`. `_pocketDrift` ✅ done. | ⚠️ **STOPPED — THE PASS GAME IS BROKEN AND HAS BEEN SINCE THE FIRST WIP COMMIT (§33): sack 0.00-0.30% against 3.75, pressure 1.7-7.8% against 15.01, completion 36-42% against 66.86.** Nine commits sit on it and nobody measured the pass harness once. **Find that line before anything else on this branch.** The tackle is rebuilt on physics (§26, §29) and the run's timing fixed (§32), but none of it can be judged while the other phase is broken. |
| **5b** | **Retire `engagedWith` as an ASSIGNMENT** (see §14.1d), or demote it to a derived observation. Point of no return. | full suite; feed and viewer still legible |
| **6** | **The shed becomes geometric** — he is past when his motion has taken him past. Deletes the roll and its constants. | §14.3 list should be gone |
| **7** | Now `PassBlock`/`ProtectPocket`/`RunBlock` get a `desire`. ⚠️ **TWO DIFFERENT JOBS (owner, 2026-09-11): run blocking is DISPLACEMENT (*"move them out of the way"*), pass protection is INTERPOSITION (*"keep them away from the pocket and the QB"*). Do not collapse them.** | ⚠️ **THIS IS NOW THE GATING ITEM FOR THE WHOLE RUN GAME, NOT THE LAST POLISH (§26).** Measured over 400 carries: daylight at the aiming point is 0.18-0.56 yards and the share of ticks with room for the carrier to fit is **0.0% — no hole ever opens**, because the engaged PAIR walks to the ball (both men toward the gap on 73.4% of ticks, separation +0.30 yd/tick). A blocker who holds a MAN gets walked out of the play; one who holds a SPOT seals a hole. ⚠️ Friction is provably inert on it (internal to the pair) and so are the tackle odds, the reach and the relief — all swept, none moves the daylight. ⚠️ **AND THE RUN FIX IS A LEVERAGE PROBLEM, NOT AN AIM ONE (§27)**: a press acts along the line between two bodies, so WHERE a blocker stands is the only thing deciding which way he can move anybody — and he is gap-side on **29%** of ticks, driving his man INTO the hole by −0.27 yd. `blockSpot` is a pure intercept with no leverage term (the engine has `MAN_LEVERAGE_YARDS` for coverage only). ⚠️ Leverage CANNOT be taken after contact — shading an engaged blocker measured it getting WORSE, 29% → 19% — so it is won on the APPROACH and the fix belongs in `blockSpot`/`interceptSpot`, not the engaged drive. closes step 3 |
| **8** | Re-measure; re-fit only what is left, if anything. | calibration stays LAST |

⚠️ **STAGE 5 IS THE EXPENSIVE ONE AND `contestCarrier` IS THE RISKIEST ITEM IN IT** — the tackle
is what the whole run band rides on. Do it last within that stage.

⚠️ **STAGES 2 AND 3 MUST BE BYTE-IDENTICAL, AND THAT IS THE POINT.** Introducing the integrator
without changing behaviour is what makes stages 4-6 measurable; if stage 2 moves the league,
the integrator is wrong and every later measurement is against a moved baseline.

⚠️ **JUDGE EACH STAGE BY EYE FIRST, ON THE VIEWER, THEN BY BAND.** The owner's rule is that it
must LOOK like football before the numbers matter, and the current sack rate is a cliff (1.2%
at rush 80, 22.6% at 91.2) — so a sack-rate delta right now measures a threshold, not a
behaviour, and will point the wrong way.

⚠️ **DO NOT RE-FIT BETWEEN STAGES.** A force model changes what the surviving constants MEAN,
so the fit is downstream of the whole sequence.

⚠️ **THIS IS THE LARGEST CHANGE ON THE BRANCH.** It replaces six mechanisms with one. The
staging exists so it can be abandoned at any stage boundary with the league still standing.
