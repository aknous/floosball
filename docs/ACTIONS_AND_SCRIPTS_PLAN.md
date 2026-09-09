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

Stop asking "does the histogram match the NFL." Ask what can be defended:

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
