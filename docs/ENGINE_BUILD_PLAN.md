# The initiative engine: what is left to build

A plan, not a log. `docs/INITIATIVE_HANDOFF.md` records what happened and why; this records what
has not happened yet, in the order it should. Written 2026-09-05 after a session that landed the
physics and left the product half-built.

⚠️ **THE GOAL IS NOT MATCHING NFL RATES** (owner, 2026-09-05). It is **animation** — a fan
watching what actually happened — and **legibility** — being able to see that this back is fast
and that one is not. Football at the base level has to feel right, but *where the two conflict,
legibility wins*. `tools/fit.py`'s legibility term exists because of this ruling.

---

## 0. Where it stands

| band | model | real | |
|---|---|---|---|
| loss | 12.1% | 11% | ✓ |
| 0-1 | 11.4% | 9% | ✓ |
| 1-3 | 23.0% | 25% | ✓ |
| 3-7 | 29.6% | 30% | ✓ |
| 7-15 | 18.4% | 18% | ✓ |
| 15-25 | 1.8% | 3% | light |
| 25+ | 3.7% | 4% | ✓ |
| **band error** | **7.7 points** | — | on seeds never fitted |
| ypc | 6.83 | 4.26 | ⚠️ see below |
| completion % | 63.4 | 65 | ✓ |
| INT % | 3.7 | 2.3 | high |
| sack % | 6.2 | 7.0 | ✓ |

⚠️ **YPC READS HIGH AND PART OF THAT IS THE HARNESS.** Every carry starts at the 25, so a
breakaway runs exactly 75 yards: 25+ runs average **73.3** against a real 35-40, contributing
~2.3 ypc where a realistic tail gives ~1.2. Judge the run on the BANDS.

⚠️ **THE PASSING GAME NOW RESOLVES FROM THE FIELD** (`FIELD_ARRIVAL = True`, 2026-09-06), and
it is on because it MEASURES BETTER than the separation-number path it replaces: weighted error
**0.061 against 0.157**, same seeds, same harness. That is the first time a field mechanism has
beaten the model it was written to replace rather than merely matched it.

**Suites: `test_ball_flight` 10/10 green.** The reds are the coverage assertions and the
pocket one, unchanged.
**Nothing is live** — the whole engine sits behind `FLOOS_RESOLVER`; `feature/pocket-checkpoints`
is untouched and green.

---

## Part 1 — the product path ✅ DONE (2026-09-05/06)

`intent()` on 15 of 15 objectives; the recorder wired into `resolveRun` with events; the viewer
plays back a decoded trajectory rather than re-running the sim. **0.72 KB a carry, ~47 MB a
season.**

⚠️ **AND WATCHING IT FOUND FOUR BUGS THAT NO MEASUREMENT HAD.** This is the argument for doing
the product path early rather than last:

| seen | actually was |
|---|---|
| "the back teleports 5 yards in one tick" | `electMove` added its gain straight to `rb.x` — a hurdle was 2-5 yards applied outside the timestep, and double-counted the reward for beating a tackler |
| "no defender closes on him" | true only on housed runs, where nobody *can* — the open house-call defect |
| "they look far apart" | the field was drawn **anisotropically**: a yard downfield was 3.70x a yard sideways |
| "the linemen are too close" | they were not — `BODY_RADIUS` was 1.1, a player **6.6 feet wide**, so bodies touched at the 2.2-yard splits |

⚠️ **THE LAST TWO ONLY BECAME VISIBLE BECAUSE THE DRAWING BECAME HONEST**, and the body size was
load-bearing rather than cosmetic: correcting it took run shape error 0.2318 → 0.1626, sacks
4.62 → 6.22 and pressure 32.4 → 41.1. **An error nothing displays is an error nothing catches.**

---

## Part 2 — finish the actor model  (2.1, 2.2 and half of 2.3 DONE 2026-09-06)

**Built**: `Action` (a name, a who, and SECONDS remaining) with `FieldState.clock`, `.begin()`,
`.busy()` and `_advanceClock` ticking per SLICE; `BallInAir` and `FieldState.throw()`;
`CoverMan` breaking on the throw, gated on vision.

⚠️ **`ballInAir` HAD BEEN A FLAG WITH NO WRITER AND NO READER** — declared on the field,
referenced nowhere in the codebase. A ball in the air existed only on `PlayState`, so no actor
could see a throw and an interception was a lookup crediting whoever was ASSIGNED.

⚠️ **DURATIONS ARE IN SECONDS, NOT TICKS**, and the clock ticks per slice. Expressing a duration
in ticks makes every one of them change meaning when the timestep does — the sampling-invariance
trap this build has paid for four times.

⚠️ **`intent` AND `target` MUST READ ONE DEFINITION.** The first build of the break tested the
ball in both places with different conditions, so the feed narrated "break" while the movement
was still covering — the exact drift `intent` exists to prevent, reintroduced inside the feature
that introduced it. `CoverMan._playingBall` is now the single answer.

Measured: a sharp corner (vision 92) finds a ball thrown back inside him and closes **5.00
yards**; a poor one (70) keeps running and loses **6.19**.

### 2.3b The throw outcome, from the field ✅ (2026-09-06)

`resolveArrival` decides the catch from **where everybody actually got to**, and every ball
outcome — completion, break-up, interception — is now earned by a player reaching a point.

⚠️ **THREE FIXES, AND THE FIRST TWO WERE THE SAME BUG.** An off-target throw cost the offence
nothing: completions 78%, interceptions 0.05%, against a real 65 and 2.3.

1. **The receiver was HANDED the arrival point** by the caller (`flightTargets[receiver] =
   ball.at`) — the "nothing is handed" rule broken in the place it most changes an outcome. It
   is a phase on `RunRoute` now.
2. **And the phase was clairvoyant**, so fixing (1) alone changed nothing: handed the true
   spot at release he arrived **0.00 yards from the ball at the median**. `perceivedArrival`
   makes the read improve as the ball falls. Median now **0.31**.
3. ⚠️ **The miss survives only in HEIGHT** (owner, 2026-09-06). A ball thrown wide is one he
   can RUN TO — that is what tracking is — so horizontal accuracy is absorbed by design. He
   cannot grow. `BallInAir.z` against `reachCeiling` is what makes `accuracy` bite.

⚠️ **AND IT PUT `reach` TO WORK — a core-5 attribute NEITHER ENGINE HAS EVER READ.** Generated
on every player in the league beside speed/power/agility/hands, consumed nowhere. The fifth of
five, silently inert.

⚠️ **ONE VERB FOR ALL FOUR BALL-PLAYING ROLES** (`playTheBall`). Receiver, corner, safety and
zone defender do the same thing when a ball is up; building it per role is how the receiver
ended up with a caller-side override while the corner had a phase.

⚠️ **`hash()` IS SALTED PER PROCESS** and the first misread used it, so the same play resolved
differently every run. Reproducibility is load-bearing here for the reason `trajectory.py`
records — a replay must not re-simulate — and a fit cannot measure a moving target.

**Still to do in Part 2:** `desire` / `observe` remain unimplemented.

## Part 2 (remaining detail) — 2.1, 2.2, 2.3 DONE

Contract in `docs/ACTOR_MODEL.md`. Measured against the code 2026-09-06:

| hook | built | note |
|---|---|---|
| `target` | **15/15** | |
| `intent` | **15/15** | |
| `facing` | 2/15 | `CoverMan`, `CoverZone` — the only two whose hips differ from their feet |
| `pace` | 1/15 | `RunRoute`, and only the ball has a deadline to pace to |
| `desire` | **0/15** | |
| `attempt` | **0/15** | |
| `observe` | **0/15** | |

### 2.1 `Action` with a duration ✅ / 2.2 ball in flight ✅ / 2.3 the ball phases ✅
`Action`, `FieldState.clock/actions/begin/busy`, `BallInAir`, `FieldState.throw`, and
`playTheBall` shared by all four ball-playing roles. Interceptions are earned by whoever got
there, not credited by lookup.

### 2.4 `desire` and `observe` — STILL THE REAL GAP

⚠️ **`arrive` GOT ITS PLUMBING AND ITS FIRST USE WAS WRONG — see `ACTOR_MODEL.md`.** The
parameter exists on `moveToward` and **nothing turns it off**, because turning it off for the
catch measured badly (completions 62.4 → 42.3). What replaced it is `pace`: the objective says
how long it has, not whether to brake. `desire` as a general hook is still unbuilt.

⚠️ **`observe` IS 0/15 AND IT IS THE ONE THAT KEEPS GETTING FAKED.** Every state transition so
far — the corner turning, the receiver tracking, the rusher chasing — is re-derived inside
`target` on every call, because there is no hook that fires ON the change. That works and it is
why nothing has forced the issue; the cost is that `intent` and `target` must each re-test the
same condition, which is a drift this file has now paid for **three** times (the corner's break,
the rusher's chase, and the feed narrating one thing while movement did another).

---

## Part 3 — finish "nothing is handed"

⚠️ **OWNER'S RULE**: *each actor acts independently on its own perception; nothing is handed.*
Done: blockers look for work and read teammates from motion (0.04 doubling per look); the QB
reads his own pocket. Still blind:

### 3.1 `RunRoute` perceives nothing — EXCEPT THE BALL (partial)
He now reads a throw and plays it (`playTheBall` + `pace`). Everything else is still a
**scripted path**: he cannot work back to a scrambling quarterback, cannot see his own leverage,
and cannot sit down in a hole in zone. Still the biggest remaining perception gap and the one
most visible on screen.

### 3.2 Pursuit sees only the ball
`PursueBall`, `LastLine`, `Contain` read `field.ballCarrier` and nothing else — no teammates, no
angles being taken by others, so nine defenders can converge identically. `FillGap` sees one man.

⚠️ **BUILT (`pursuitLeverage`, 2026-09-06) AND IT DOES NOTHING TO THE RUN.** Measured at 5,000
carries an arm: ypc **1.94 → 1.91**, the 7-15 band **1.5% → 1.4%**, stuffs 43.4% → 42.8%, all
inside noise. The mechanism works and its regression passes — the redundant man crosses to the
free side and the third plays the cutback — so this is not a broken build, it is a **wrong
diagnosis**.

⚠️ **BECAUSE THE RUN NEVER REACHES THE SPACE WHERE PURSUIT HAPPENS.** The stuff rate is
**43.4% against a real ~18%**: nearly half of all carries are already dead at or behind the line
of scrimmage, where dividing the field downfield cannot matter. The missing 7-15 band is a
LINE-OF-SCRIMMAGE problem, not a pursuit problem, and every measurement pointing at the second
level was pointing past the actual failure.

⚠️ **RE-MEASURED ON A WORKING RUN GAME (decay 2.8) IT IS NOT NULL — IT IS BACKWARDS.**

| | ypc | stuffs | 7-15 | 25+ | shape err |
|---|---|---|---|---|---|
| leverage OFF | 3.79 | 25.2% | 3.6% | 2.92% | 0.1414 |
| leverage ON | 4.29 | 24.6% | **3.6%** | 3.52% | 0.1324 |

It makes the **defence worse by ~0.5 ypc**, which is the honest consequence of pulling redundant
men off the direct intercept: when the carrier does not cut, they are out of the play. And it
does **nothing for the hollow middle** — 3.6% either way — which was the entire reason it was
built. ⚠️ **The purpose failed on a fair test, not only on the unfair one.**

⚠️ **IT IS KEPT ANYWAY, AND FOR A REASON THAT IS NOT THE FIT.** Committing men to lanes and
being beaten when the back cuts back IS football; nine defenders solving one intercept is not.
Shape error improves (0.1414 → 0.1324) and 25+ moves toward its target, but treating that as the
justification would be fitting on a coincidence — the defensible claim is that the behaviour is
right and it costs what a real leverage error costs.

⚠️ **`RUN_BLOCK_DECAY_PER_TICK` 2.8 WAS SWEPT WITH LEVERAGE ON, so the two are entangled.** With
leverage off the same decay yields 3.79 rather than 4.29. Anything that turns leverage off must
re-sweep the decay, and Part 5 should fit them together rather than in sequence.

### 3.3 Coordination is perceived, never declared
⚠️ **SETTLED, do not re-litigate.** A shared "I have him" flag is a central assignment wearing a
decentralised coat and needs an ordering within the tick that movement does not have. Read intent
off **velocity**. It degrades honestly: at the snap nobody is moving, which is exactly why a
pre-snap CALL is legitimate.

---

## Part 4 — retire what was replaced

### 4.1 `field.resolveCarrier` — DELETED FROM THE PASS PATH ✅ (2026-09-06)

⚠️ **THERE IS NO "RUN MODEL" AND NO "PASS MODEL"** (owner: *"the receiver should use the same
'run the ball' action that the runner does. the rule should be if they have the ball then run
with it (excluding QBs whose objective is to throw the ball first)"*). A carry and a catch
produce the same situation — one man holding the ball with eleven trying to bring him down —
and the engine had two answers. **The seam was not a gap to close, it was a second model to
delete.**

`initiative.carryUntilDown` is now the only carrier loop, and `FieldState.assignCarryObjectives`
is the rule: whoever has it carries it, everybody else reacts. The receiver enters
`CarryTheBall` past its run-only phases (mesh beat, gap read — those are what a HANDOFF is),
which is the shared daylight behaviour that makes it one action rather than two.

⚠️ **AND IT TOOK A SYNTHETIC FIELD TO FEED THE OLD ONE.** `_inStrideSpeed`, `_pursuitFrom` and
`_blockersFrom` existed only to rebuild, out of scalars, a field that was sitting right there.

### 4.1b What the unification exposed: pursuit predicted with the wrong pair

⚠️ **`interceptPoint` WANTS YARDS PER SECOND AND WAS HANDED A PER-SLICE DISPLACEMENT** — about
a quarter of it — so every pursuer aimed a quarter of the way to where the carrier would be.
`moveToward` says so in bold ("ANYTHING THAT PREDICTS FORWARD MUST USE THIS ONE") and **four
sites did it anyway**, `LastLine` among them. Fixed: YAC 15.1 → 12.8, safety tackles on a
completion 184 → 287, completions with no tackler at all 16% → 13%.

### 4.1c ⚠️ YAC IS 12.8 AGAINST AN NFL 4.7, AND THE TARGET MAY SIMPLY NOT TRANSFER

**OWNER CALL, not a bug to chase.** Measured at the moment of the catch, over 500 dropbacks:

| defender | depth p50 | in front of the carrier |
|---|---|---|
| cb1 / cb2 | 11.8 / 11.1 | 55% / 51% |
| s | 18.1 | 75% |
| de (covers the TE) | 0.4 | 33% |
| **lb** | **−1.0** | **0%** |
| dl1-4 | ≈ −1.0 | 0% |

⚠️ **THE LINEBACKER AT THE LINE IS NOT A DEFECT** (owner: *"the 4 linemen are pass rushing.
the linebacker might be as well"*) — **and he is rushing, not covering.** Measured over 45,084
defender-ticks with a ball up, `lb` is `RushPasser` on **100%** of them and covers nobody. ⚠️ An
earlier note here claimed he was covering the running back per the RB→LB mapping; that was
inferred from the mapping rather than checked, and it was wrong. Twice-corrected: it is also not
a missing second level.

⚠️ **THIS TABLE IS PRE-CONVERGE and the depths have moved** — since Part 4.1b the front releases
downfield (dl p50 −1.0 → 1.2-3.1, de → 7.5) and the safety converges (18.1 → 14.4). Re-measure
before quoting it.

⚠️ **IT IS THE 6-A-SIDE STRUCTURE.** Every defender is man-matched to an offensive player and
`DEEP_HELP` is **one man**, so a receiver who beats his corner in the open field has genuinely
almost nobody left — which is what the owner predicted before the measurement (*"there are only
3-4 players that can stop them if the person defending them isn't in position"*). NFL's 4.7
describes an eleven-man defence. **Whether Floosball wants that number is a design question.**

⚠️ **The SHAPE is the thing to watch, not the mean**: median YAC 1.9 against a mean of 12.8 and
a max of 69. Either the corner gets him at once or nobody does. If that reads wrong on screen,
it is the pursuit angles of the three men who ARE free, not the count of men who are not.

### 4.2b ⚠️ A BLOCK IS A PUSH, NOT A PIN — BUILT, HALF-FINISHED, FLAGGED OFF (2026-09-07)

Owner, watching the viewer: *"blockers can't hold a defender — literally a penalty in real
football — they can just push out of the way and block their path"*, and *"the blocked player
should be trying to move to their objective, which is usually the ball carrier"*.

⚠️ **THE ENGINE FROZE ENGAGED PLAYERS SOLID.** `_advanceOnce` opened with `if a.engagedWith is
not None: continue`, so a blocked man did not move at all — measured, the defensive end sat at
his alignment for an entire play while the ball ran past him, and a receiver "blocking" a
safety downfield was pinning him while the carrier jogged by. Both were reported from the
viewer, in those words, before any measurement.

⚠️ **AND `FillGap` PINNED HIM A SECOND TIME**, returning `(los + 1.5, a.y)` — his OWN lateral
position — so even with the freeze lifted he aimed at where he already stood.

Built behind `BLOCK_AS_IMPEDIMENT`: engaged men move; a blocked defender targets the CARRIER;
the blocker interposes between his man and the ball instead of aiming at a gap; `dragOn` +
`_impeding` + `DRAG_ACTIVE` + a new `BLOCK_ENGAGED_DRAG` are what actually stop him. Escape by
agility/power already existed (`edge >= RUN_SHED_ADVANTAGE`) — he simply never reached it.

⚠️ **OFF, BECAUSE IT IS HALF-BUILT AND THE FREEZE WAS LOAD-BEARING FOR THE PASS.** `RunBlock`
got the interpose treatment; `PassBlock`/`ProtectPocket` did not, so a rusher walks past a
blocker still aiming at a spot: **sacks 36.75%, pressure 84.8%**, run band error 79.5. Run
block-hold went 56% (freeze) → 33% (no interpose) → 40-48% (interpose), which is the right
shape — blocks can now be genuinely lost.

⚠️ **THE FINDING TO KEEP EITHER WAY: pass protection worked BECAUSE blocked rushers were
frozen.** Every sack number this project has calibrated rests on a mechanism that is not
football. Finishing this means interpose for the pass blockers and then a joint refit of both
phases, since every run constant was tuned against the freeze.

### 4.2 Three features built and switched off
- **`JAM_ENABLED = False`** — and it is **measurably load-bearing**: press coverage goes −2.70 to
  −2.27 yards of deficit with it on. Off only because enabling it moved the break fixtures at the
  same time. Needs a deliberate fixture pass, then on.
- **`CONTAIN_ENABLED = False`** — correct, and dormant until the run has a perimeter (the ball
  has never travelled wider than 7.2 yards; the corners align at 18).
- **`LastLine`** — probably deletable. 25+ runs sit at 4.7% against a real 4.0% without it.

---

## Where it stands, 2026-09-06 — WHAT IS LEFT TO BUILD

Answering "is the plan complete before we start running things down": **no, three things.**

| | state |
|---|---|
| Part 1 product path | ✅ done |
| Part 2.1-2.3 actions / ball / ball phases | ✅ done |
| **Part 2.4 `desire` + `observe`** | **0/15 — unbuilt** |
| **Part 3.1 `RunRoute` perception** | **partial — reads the ball, nothing else** |
| **Part 3.2 pursuit divides no field** | **unbuilt, and now the live YAC constraint** |
| Part 4.1 one carrier model | ✅ done |
| Part 4.2 jam / contain / LastLine | 3 flags still undecided |
| Part 5 calibration | not started, and must stay last |

⚠️ **3.2 IS BUILT AND MEASURED NULL ON THE RUN** — see 3.2 below. The theory that the missing
middle was a convergence problem is disproved: leverage moved ypc 1.94 → 1.91.

⚠️ **THE RUN'S REAL DEFECT WAS ONE MISCALIBRATED CONSTANT.** `RUN_BLOCK_DECAY_PER_TICK` at 7.0
had the front off its blocks inside a 3-tick play, making 71% of all tackles, with 43% of
carries dead at the line. At 2.8: ypc 1.80 → **4.31**, stuffs 43.2% → **24.1%**. ⚠️ **AND IT
INVALIDATES EVERY NULL RESULT MEASURED BEFORE IT** — pursuit leverage, body radius and the
second-level depth were all tested against a run that was already over. Re-measure them.

⚠️ **AND THE HOLLOW MIDDLE WAS `LAST_LINE_CUSHION = 99.0`, AN OFF SWITCH WEARING A NUMBER.**
The attack test is `(a.x - carrier.x) <= cushion`, always true at 99, so the league's ONE deep
defender charged the ball every tick and never held depth. Measured: of 125 carries gaining 8+,
**88 were never touched by anybody and every one went exactly 75.0 yards**; the yards ran 8.0,
8.1, 8.2, 8.3 ... then nothing until 75. **There was no such thing as a 14-yard run.** It was
never a supply problem — it was a hard boundary at ~10 yards where tackling stopped existing.

⚠️ **IT HAD NEVER BEEN SWEPT, BECAUSE IT COULD NOT BE.** `cushion: float = LAST_LINE_CUSHION` is
a dataclass field default, captured at class definition — the exact trap `fit._checkSettable`
refuses. It is `Optional[float] = None` reading the module global now, so the constant is live.
⚠️ A cushion of **20 measures identically to 99**, so a sweep that does not go below ~15 reads
it as inert.

At cushion 14 / `RUN_BLOCK_DECAY_PER_TICK` 3.8 (fitted TOGETHER, since the charging safety was
acting as an extra tackler at the line):

| | before | after | real |
|---|---|---|---|
| shape error | 0.1343 | **0.0847** | — |
| 7-15 band | 3.4% | **13.8%** | 18% |
| middle (3-15) | 17.1% | **29.3%** | 48% |
| top 4% share of positive yards | 61% | **52%** | — |
| **15-25 band** | 0.0% | **0.0%** | **3%** |
| ypc | 4.34 | 5.24 | 4.26 |
| loss | 24.6% | 29.9% | 11% |

⚠️ **THE CLIFF MOVED, IT DID NOT CLOSE, AND A NEW ARTIFACT APPEARED.** 16-22 yards is still
EMPTY, and there is now a spike at 6-8 (3.7% at 4-6, **12.9%** at 6-8) which is the safety's
arrival depth — a collision that happens the same way every time, the same class of artifact
this file already warns about. One deep man creates a band AT HIS DEPTH and nothing past it.

⚠️ **"NO MECHANISM FOR BEING RUN DOWN FROM BEHIND" WAS WRONG — owner saw it happen and the
data agrees.** Over 3,000 carries the 12+ yardages are 12.1, 12.3 … 14.8, then **42.5, 45.6,
72.1**, 75.0. Those three are backs caught in the open field by pursuit, so `contestCarrier` and
`PursueBall`'s footrace branch both work. ⚠️ The claim came from a probe run BEFORE the cushion
fix and carried forward into a paragraph about the current build without re-running it — the
same error as quoting the wrong block-decay sweep.

⚠️ **FOUND IT: THE PLAN AND THE LEGS WERE TWO MOVEMENT MODELS** (owner: *"are we not using the
same calculation for the runner and the defender using their speed to move through the
field?"*). A defender MOVES through `moveToward`, which accelerates him; he PLANNED through
`field.interceptTime`, which assumed **flat top speed from the first instant**. At speed 85 he
covers **1.42, 3.56, 5.70** yards in his first three rounds against the solver's assumed 6.75
each — he planned 20.25 and delivered 10.68, **ten yards short of his own plan** exactly when
the intercept was due. `interceptWhen` / `interceptSpot` now bisect against `advance`, the same
kinematics he runs, and a defender starting from a walk correctly cannot make a catch he could
make at full stride. Measured: ypc 6.26 → 5.49, 25+ **5.3% → 4.1%** (real 4.0), top-4% share of
positive yards 60% → 53%.

⚠️ **AND IT DISSOLVES THE UNIT TRAP INSTEAD OF PATCHING IT.** The solver takes ACTORS and reads
`vxs`/`currentSpeed` itself, so there is no round-versus-second conversion left. This file had
shipped the carrier's velocity in all three spellings — per slice, per second, per round — each
plausible at the call site and none checkable.

⚠️ **THE OLD SYMPTOM WAS THAT PURSUIT NEEDED ~40 YARDS TO CLOSE.** Catches land at 12-15 (the
safety, 13 of 19) and then not again until 42+. Real football runs a back down at **15-25**, so
the chase is too SLOW to close, not absent. That is a speed-and-angle calibration in pursuit,
not a missing behaviour, and it is why the 15-25 band reads 0.0% while 25+ is roughly on target.

⚠️ **AND `tackledBy` IS SET ON SOME 75.0 CARRIES** ("longest TACKLED carry: 75.0"), so a
touchdown can be credited a tackler — presumably caught in the same slice it crosses. Any probe
splitting on `tackledBy is None` is measuring that bookkeeping too, which is part of why the
untackled count read so high.

---

## The run game, settled 2026-09-06 — TWO BUGS, AND "MORE DEFENDERS" IS THE WRONG LEVER

Both found by the owner watching the sim rather than by any measurement here.

### 1. ⚠️ A BLOCKED DEFENDER MAKES 55% OF ALL TACKLES

The code's own comment says a block that is merely holding "should very nearly remove him".
Measured, a held lineman converts **17% at an even block, drifting to 27%** as `engagedTicks`
grows — so four of them get a roll every tick and the play dies at **−0.6 yards**. Split by
whether the man was engaged:

| | attempts/carry | success |
|---|---|---|
| FREE defender | 0.61 | 72% |
| BLOCKED defender | **2.20** | **24%** |

⚠️ **AND IT INVALIDATED A METRIC.** "1.76 broken tackles a carry, 10x too high" was counting
blocked linemen as tacklers. Filtered to free men it is **0.17 against a real 0.15-0.20** — the
tackle contest was never broken. Same error `CLAUDE.md` already records for `brokenTackles`
("winning the contact at the line is getting through the front, not breaking a tackle").

### 2. ⚠️ THE DRIVE CONSTANT WAS BEING SQUARED, SO THE LINE NEVER MOVED

`push = clamp(edge / SHED_ADVANTAGE, ±DRIVE) * DRIVE` — the ratio was clamped to the RATE and
then multiplied by the rate again, capping a winning blocker at **0.214 yd/tick instead of
0.463** and a typical one at 0.05. Measured over four ticks of blocking the front moved **0.06
to 0.09 yards — under four inches.** ⚠️ That is why driving it "from 0.27 to 1.18 yards a tick"
once measured BYTE-IDENTICAL: the number never reached the field.

⚠️ **AND AN EVEN BLOCK HAD TO GO FORWARD** (owner: *"a real tug of war. on a perfect play the
defenders are pushed back beyond the line and there's a hole"*). `edge` is the DEFENDER's
advantage, so a dead heat moved nobody — a stalemate, when the offence is the side coming off
the ball. With `RUN_DRIVE_BIAS` the loss rate lands at **11.7% against a real 11%** and both
middle bands fill.

### 3. ⚠️ MORE DEFENDERS IS THE WRONG LEVER — TESTED THREE TIMES, INCLUDING UNDER BOTH FIXES

| defence | ypc | loss | 3-7 | 7-15 |
|---|---|---|---|---|
| 9 | 9.82 | **11.8%** | 22.7% | 28.0% |
| 10 (+edge) | 5.14 | **41.4%** | 16.2% | 18.5% |
| 11 | 0.67 | **70.6%** | 4.8% | 1.9% |
| real | 4.26 | 11.0% | 30% | 18% |

Every added defender takes yards off by **stopping runs behind the line**, never by trimming
the top. ⚠️ **THE MECHANISM IS `zip(blockers, rushers)`:** there are FIVE offensive linemen, so
a sixth front defender is unblocked **by construction**, and an unblocked man at the line makes
tackles for loss. **The constraint is BLOCKER count, not defender count.**

⚠️ The mirrored edge DOES fix the left/right asymmetry it was aimed at (C-right 9.69 → 2.17),
which is a real bug — one defensive end aligns to the tight end, so the right side is open from
+3.5 to +16. It cannot be added without a blocker to match it.

### 4. ⚠️ THE 15-25 BAND IS EMPTY BECAUSE A LONG RUN HAS ONLY TWO WAYS TO END

Owner, 2026-09-06: *"in real football, most runs in the 15-25 band seem to be where the runner
bounces out to the sideline and gets pushed out of bounds."* **There was no sideline.**
`field_state.inBounds` was DEFINED AND CALLED BY NOBODY — its own docstring complains that a
receiver could run at y=40 — so a carrier who beat the front could only be tackled or score.
No third terminator, which is exactly the binary distribution measured all session.

`carryUntilDown` checks it now. ⚠️ **AND IT FIRES 0 TIMES IN 600 RUNS, because the carrier
never gets there:** measured, the ball's lateral position is p50 **2.2**, p90 4.6, max 9.3
yards from centre against a sideline at **26.6**. The fix is correct and currently inert; it
becomes live the moment a bounce exists.

⚠️ **AND THE OBVIOUS KNOB FOR THAT IS DEAD CODE.** `DAYLIGHT_LANES` (±3.2) is read only by
`daylightLane`, which **has no callers** — `CarryTheBall` steers through `steerCarrier` now.
Widening it measured BYTE-IDENTICAL across ±3.2 / ±6.4 / ±12.0, which is the flat-sweep signal
this file has now hit three times (`BODY_RADIUS`, the pass-vs-run block decay, this).

### 5. THE SWEEP IS BUILT, AND IT LOSES 80% OF THE TIME

`CarryTheBall(concept='sweep')` — he stretches toward the sideline, reads whether the edge is
there, and turns up when he has won the corner or run out of field. Lead blockers pull to the
perimeter and `Contain` switches on, so the edge is a real contest for the first time. Past the
corner he rejoins the ORDINARY carrier model — no second implementation.

⚠️ **AND IT IS NOT FOOTBALL YET: 77-82% of sweeps lose yardage** in every arm of every sweep,
against a real ~11%. It is off by default (`concept='inside'`) and opt-in.

⚠️ **THE CAUSE IS THAT THE BACK IS TOO SLOW TO THE EDGE, WHICH IS A WHOLE-RUN-GAME DEFECT**
(owner: *"is part of the issue the runner taking too long to get to the line?"*). Measured from
the snap he crosses the line at **2.25s doing 70% of top speed**, and is at **42% a second and
a half in**, where a real back hits the hole at roughly full speed. On a sweep it is **five
ticks (3.75s)** to cross while the corner arrives in three.

⚠️ **AND THE TWO SPEED PENALTIES ARE WEIGHTED BACKWARDS FROM THEIR OWN INTENT** (owner: *"the
thought was that if a runner hits a congested line their speed would go down, but if the gap is
open they'd be able to run through"*). Measured:

| penalty | when | cost |
|---|---|---|
| congestion (`dragOn`) | only in traffic | **6.3%** of stride |
| mesh gather (`MESH_SPEED_KEPT`) | **every handoff, always** | **46%** of speed |

The CONDITIONAL penalty is the one carrying the football meaning — it is what makes blocking
matter and a good hole different from a bad one — and it is nearly inert, while a flat tax that
is identical on a perfectly blocked play and a stuffed one does the work. ⚠️ It is also why the
drive fix felt muted: the reward for good blocking was being paid into a variable nothing read.

⚠️ **BUT REWEIGHTING THEM DIRECTLY DOES NOT WORK.** Raising drag 2.5x moves ypc 9.87 → 11.13;
softening the mesh to 0.90 takes it to 12.60. Both make the offence stronger, because by then
the defence had been gutted (see the warning below). The reweighting has to happen INSIDE a
joint fit, not before one.

⚠️ **SO THE BOUNCE IS A BEHAVIOUR, NOT A CONSTANT**, and the file already said so: *"a sweep or
a toss is a different PLAY, not an emergent bounce."* `steerCarrier` CAN go wide (16 bins over
the forward arc, already sideline-aware) — it does not, because once he clears the front the
straight-ahead lane is clean and running straight is correct. A real bounce is a decision taken
AT the line when the inside is stuffed. That is the run concept work, and it is now the single
open structural item.

---

## ⚠️ WARNING: THE RUN IS OUT OF BALANCE AND IT IS CUMULATIVE (2026-09-06)

With the file's own committed values the run reads **ypc 6.55 against 4.26**, losses 22.1%
against 11%. Every change behind that was defensible in isolation — the drive constant was
genuinely squared, `LAST_LINE_CUSHION` was genuinely an off switch, the intercept solver
genuinely ignored acceleration — and **they are all offence-positive**, so they stack.

⚠️ **DO NOT KEEP CORRECTING FORWARD.** Three constants (`BLOCKED_AT_EVEN`,
`RUN_BLOCK_DECAY_PER_TICK`, `RUN_DRIVE_BIAS`) plus the two speed penalties now interact, and
every one of them was last set against a different build. The next run change should be Part 5,
fitting them together, not another single lever.

---

## Part 5 — calibration, LAST

⚠️ **DO NOT FIT BEFORE PARTS 1-4 LAND.** This build has paid three times for tuning constants
around a mechanism that was about to change: the kinematics fix invalidated every constant, the
reaction clock invalidated them again, and drag plus the shed state invalidated the pass a day
later. One fit, at the end.

### 5.1 The consolidation fit
Run and pass, legibility term live, larger samples. ⚠️ The legibility probe at 120 carries an arm
is **too noisy to read** — it reported all four attributes non-monotonic where 800 carries shows
two. Use ≥500 before believing a monotonicity flag.

### 5.2 The five red assertions
Four in coverage (the comeback carries the defender past by 0.10 yards where football wants 1-3 —
mechanism present, an order of magnitude too weak) and one in the pocket.

### 5.3 SOLVED IN DIAGNOSIS: THE DEFENCE HAS ONE DEPTH LAYER AND NEEDS TWO (2026-09-06)

⚠️ **AT 15 YARDS HE HAS BEATEN EVERYONE, 100% OF THE TIME.** Measured over 2,500 carries at the
staged-fit settings: of the carries reaching 15 yards, **zero defenders are in front of him on
every single one**, and **99% have no intercept solution for anybody on the field**. The nearest
man is 7.3 yards away and behind. ⚠️ So 15-25 was never a pursuit-tuning problem — there is
nobody to tune. Rebuilding the intercept solver was a real fix and could never have touched it.

⚠️ **THE ESCAPE RATE IS ALREADY CORRECT; THE OUTCOME IS NOT.** 15-25 plus 25+ came to **7.4%
against a real 7.0%**, so the right number of backs break free and every one of them scores.

⚠️ **AND ONE DEEP MAN IS A SLIDER BETWEEN THE TWO BANDS, NOT A FIX.** Moving the safety back
populates 15-25 and empties 7-15 in the same motion, because whichever band he stands in is the
band that exists:

| safety depth | 7-15 | 15-25 | 25+ |
|---|---|---|---|
| los+12 | **19.7%** | 0.1% | 8.6% |
| los+18 | 11.0% | 8.8% | 7.1% |
| los+24 | 9.6% | 11.1% | 6.3% |
| los+30 | 9.4% | 1.7% | 16.6% |

⚠️ **THE FIX IS THE ONE THIS SECTION ALREADY PRESCRIBED** — *"a second-level objective that
holds DEPTH rather than a boundary"*. `PursueBall`'s line-of-scrimmage rule is a BOUNDARY: it
correctly stops a linebacker running into the backfield, and it leaves him meeting the ball AT
the line, so he is a front defender wearing a linebacker's name and **nobody occupies 4-8
yards**. The safety was the only player in the model with a depth discipline, which is why he
read as a slider.

Giving the linebacker the same discipline the safety already has (`LastLine` at a shallow
cushion) and pushing the safety back to be a genuine last man:

| | S+12, LB flows | **S+20, LB drops to 8** | real |
|---|---|---|---|
| 3-7 | 24.9% | **28.4%** | 30% |
| 7-15 | 19.7% | **20.9%** | 18% |
| 15-25 | **0.1%** | **4.8%** | 3% |
| 25+ | 8.6% | 1.9% | 4% |

**Every band in the right neighbourhood at once, for the first time.** ⚠️ The residual is an
ordinary fit in the OPPOSITE direction from the session's: losses 4.6% against 11% and ypc 6.19
against 4.26, because `BLOCKED_AT_EVEN` and `RUN_DRIVE_BIAS` were pushed hard to compensate for
a defence with no second level. With the layer in place that compensation comes back out.

### 5.3b The old framing, kept because the reasoning is instructive

⚠️ **THAT CLAIM WAS WRONG AND THE SWEEP DISPROVED IT.** This section said the missing 7-15
band and the low ypc were one fact. They are **separable**: `RUN_BLOCK_DECAY_PER_TICK` 7.0 → 2.8
takes ypc **1.80 → 4.31** and stuffs **43.2% → 24.1%** while the 7-15 band moves only **1.5% →
3.4%**, and even at decay **0.0** — blocks that never break at all — the band reaches just
**5.2% against a real 18%**. Blocking holds the MEAN. The hollow middle is a different missing
behaviour and no amount of blocking reaches it.

**1.6% against a real 18%.** Diagnosed: the defence occupies one plane — every defender inside
3.4 yards of the line at the moment of decision. **Needs a second-level objective that holds
DEPTH rather than a boundary** — fill at 4-6 yards, read, then close. That is the same missing
behaviour as Part 3.2, from the run's side.

---

## Standing rules, so they are not re-derived

⚠️ **A PLAYER'S SIZE DOES NOT DECIDE WHEN HE HITS ANYONE** (measured 2026-09-06). Swept over
5,000 carries an arm, `BODY_RADIUS` at **1.10 / 0.80 / 0.50 / 0.35** gives ypc **1.94 / 1.94 /
1.94 / 1.94**, median 1.1 throughout, 7-15 band flat. It reaches exactly two consumers: the
floor in `dragOn` (`max(DRAG_REACH, 2 * BODY_RADIUS)`, so at any radius <= 0.86 the constant
`DRAG_REACH` governs and body size drops out) and the pocket's bend distances, which are
passing geometry.

⚠️ **EVERY CONTACT RADIUS IS AN INDEPENDENT CONSTANT** — `ENGAGE_RADIUS` 1.2 for a block,
`ARRIVAL_YARDS` 1.536 for a sack, and the tackle contest's own reach. None derives from how big
the man is, so a huge lineman and a small back occupy the same space in every collision the
engine resolves.

⚠️ **SO THE 1.1 -> 0.5 FIX HELPED BY GETTING THE CONSTANT OUT OF THE WAY**, not by making
players smaller: it dropped drag's reach from 2.2 to 1.725. That benefit is fully banked by
~0.86 and there is nothing left below it. If body size is meant to matter, the contact radii
have to read it.

⚠️ **YPC NEEDS n >= 4,000 CARRIES, AND EVERY SMALLER READING IN THIS FILE'S HISTORY IS NOISE**
(2026-09-06). Measured over 12,000 carries the mean converges to **2.02** (2.00 at 4k, 2.03 at
8k, 2.02 at 12k) — but the running mean reads **1.51 at n=250, 2.27 at 500 and 2.55 at 1,000**.
A 250-vs-400 carry comparison spans that whole range, which is how a "regression from 3.79 to
1.66" was reported for two builds whose carries are **byte-identical**.

⚠️ **THE REASON IS THE TAIL: the top 1% of carries hold 37% of all yards.** Median 1.1, 25+
1.6%, and the longest runs are all **exactly 75.0** — that is not a cap, it is the end zone
from the harness's fixed line of scrimmage at the 25. So the mean is a statistic about
touchdowns, and the median plus the 25+ rate are what move honestly at small n.

⚠️ **AND THE HARNESS IMPORT COSTS MINUTES NOW.** `realroster_check` runs **18,000 dropbacks at
module import**; a completion used to resolve with a scalar model and now runs a full field YAC
loop. An individual carry is **1 ms** — anything that looks like a hang is the import.

⚠️ **MEASURE INSIDE THE LEAGUE'S OWN RANGE.** Blocking forced to 40 reports a 3.6x sensitivity
that describes no real matchup; the pool spans 76-89.

⚠️ **RAW DISTANCE IS THE WRONG METRIC FOR COVERAGE** — a corner at his cushion reads identically
to one beaten by the same distance. Three separate measurements were distorted by this. Use
`field_state.openness` (space beyond the cushion), or overrun for a comeback.

⚠️ **CROSS-SECTIONAL MEDIANS OVER A COLLAPSING POPULATION ARE SURVIVORSHIP.** It produced a fake
4.7-yard "quantisation gap" in the run. Measure within a carry.

⚠️ **SAMPLE AT THE RATE THE THING FIRES.** The contest runs per SLICE; the `observer` hook fires
per ROUND. Reading depth from the observer sampled every third event and produced a wrong
diagnosis.

⚠️ **A SHARED CONSTANT CANNOT BE FITTED AGAINST ONE PHASE** (2026-09-07). A run-band fit moved
`DRAG_MAX` **0.171 → 0.635** and took the pass rush with it: **sacks 6.18% → 0.21%**, pressure
40.5% → 26.9%. Drag is read by every moving player, so a rusher fighting through traffic kept a
fraction of his stride and never reached the passer — and nothing in the run objective could
see it. The 7.7-point band error reported that day was **bought with the passing game and is
retracted**; bounded to a pass-safe range the honest figure is **10.1**, with sacks at 5.81%.

⚠️ **AND THE DISCIPLINE EXISTED ALREADY.** Momentum's blast radius was measured across BOTH
phases that same morning, for exactly this reason, and the lesson was written into this file —
then a fitter was built that optimises movement constants and scores only the run. Knowing a
rule and encoding it in the tooling are different things. **Any fit touching drag, speed,
facing or contact must report both phases.**

⚠️ **YPC IS NOT A VALID FIT TARGET IN THIS HARNESS, AND `shapeError` STILL WEIGHTS IT**
(2026-09-06). Every carry starts at the 25, so **any breakaway travels exactly 75 yards to the
end zone**: measured, 25+ runs average **73.3** with distinct values 25, 26, 39, 46, 75, against
a real-football average of 35-40. They contribute **2.35 of 6.15 ypc** where a realistic tail
would contribute ~1.2.

⚠️ **IT INVERTED A COMPARISON.** The blind one-layer fit scored **0.0228** against the staged
two-layer fit's **0.1374** — while the staged distribution is closer on FIVE OF SEVEN BANDS and
totals **14.6 points of absolute band error against the blind fit's 22.9**. The score preferred
an empty 15-25 band because the mean looked right, which is the exact failure the file's own
comment warns about one section up. **Judge a run fit on the bands; use ypc as a tiebreak only,
and expect it to read high while the harness has a fixed line of scrimmage.**

⚠️ **THE FITTER'S VERDICT IS "DID THE HOLDOUT IMPROVE", NOT A TRAIN/HOLDOUT RATIO.** A ratio
rejects a good fit whenever both errors are small.

⚠️ **A CONSTANT USED AS A DATACLASS FIELD DEFAULT CANNOT BE FITTED** — captured at class
definition, so every trial scores identically and it reads as "does not matter".

## Open after the blocking rework (2026-09-08)

The honest blocking model is the default now. Three things are known-open, in the order
they should be taken.

**1. The 15-25 band is empty (0.2% against a real 3%), and the housed band is 7.8% against
4%.** Every carry that reaches fifteen yards finishes there or beyond -- measured 49 of 49,
with zero defenders in front on 100% of them. The carrier runs at 100% of his top speed
and his nearest pursuer at 52%. The safety is the slowest man on the field at that moment
(23% of top), because a receiver has blocked him: on carries going 15+ he had been blocked
on 38 of 40. `blockingScale` has helped (7-15 went 16.9% -> 20.0%) and has not closed it.
⚠️ There is no second deep defender behind the safety, so beating him is the whole play.
That is the next piece of work, and it also blocks `RUN_READ_ENABLED` -- see below.

**2. `RUN_READ_ENABLED` is built and OFF.** Corners currently know it is a run at the snap,
which is perfect information about the thing a defense most has to guess. `ReadRun` fixes
it and the defense cannot yet absorb it: ONE 0.25s slice of delay takes the inside run from
band error 13.7 to 39.7. That is a symptom of (1) -- every defender is load-bearing because
nothing is behind them. Fix pursuit, then turn this on and refit.

**3. Two pass tests regressed when the honest model became the default**, both genuine and
neither yet chased:
- `testADeepDropIsStillMoreDangerous` -- a deep drop now measures LESS dangerous than a
  shallow one (0.0037 against 0.0207). Blockers interpose and drag, so a deeper drop hands
  the protection more room to work, which inverts the relationship.
- `testMostPressureNeverReachesHim` -- disruption and arrival have collapsed together
  (497 against 412 where a gap is wanted). Too much pressure is reaching the passer, even
  though the sack RATE is right (6.2 against a real 7.0).

⚠️ `FLOOS_BLOCK_IMPEDIMENT=0` still runs the frozen model as a control. It is NOT maintained
and its constants predate the blocking geometry, the positional blocking scale and the
tackle floor: it reads better on inside-run bands (8.4 against 13.8) purely because it was
fitted there, and it is the model that pins defenders in place, which the owner rejected.
Do not treat its numbers as a target.


## The defense is a man short, and it is now the blocking item (2026-09-08)

Corners read run instead of knowing it (owner, non-negotiable). That is correct and it cost
a great deal, and chasing the cost led somewhere structural rather than numerical.

**The refit could not recover it.** Twelve knobs, five training seeds, holdout verdict:
band error 62.2 -> 40.9. It refilled the middle (1-3 from 5.1% to 21.2%, 7-15 from 43.0% to
19.6%) and paid for it in football -- losses fell to 3.1% against a real 11, the housed band
went to 16.3% against 4, and ypc landed at 15.46. It reached that by pushing the safety to
21 yards deep. Those constants were NOT applied.

**⚠️ THE DEFENSE FIELDS NINE MEN AGAINST TEN, WITH ONE LINEBACKER.** Real football is eleven
against eleven with three. `DEFENSE_ALIGNMENT` is 4 nameless linemen + DE + LB + 2 CB + S;
`OFFENSE_ALIGNMENT` is 5 nameless linemen + 5 skill players. The offense got its nameless
scenery and the defense only got half of its own.

Measured, adding nameless second-level defenders the same way:

    linebackers   band err    ypc    7-15    25+
    1 (today)         61.6   11.24   42.6    8.2
    2                 48.0    7.57   29.9    3.4
    3                 48.7    5.39   19.4    1.0
    real                --    ~4.3   18.0    4.0

One extra linebacker fixes the tail outright (housed 8.2% -> 3.4%, against a real 4) and
halves ypc. This is the same hole reported from three directions: the tight end crossing the
formation to the only second-level defender there is, the corner being the leading sweep
tackler because he cheats, and the empty 15-25 band.

⚠️ IT IS A DESIGN DECISION, NOT A FIX TO APPLY QUIETLY. The nameless-lineman rule was an
explicit owner call ("no name, no stats, no card, never a fantasy point") and this extends it
to the second level. It changes what a defense IS in this league. Owner call.

⚠️ AND IT DOES NOT CLOSE 15-25, which reads 0.0 with one, two or three linebackers. Whatever
that band is, it is not defender COUNT. One-to-three is also still starved (5-7% against 25),
so runs that should die at the line are living to 3-7 instead.

## Special teams and bodies (2026-10-01 / 02) — status at `dfddbf0`+

Everything below is on `wip/tackle-as-collision` in the engine worktree. The modules carry the full reasoning in their
docstrings; this is the map.

### What is built
- **Punts** (`punt.py`, `test_punt.py`): the punter kicks a ballistic ball (leg = speed, kind = angle, accuracy = error,
  shank, `hang_time`/`knuckleball`); kinds are distance / standard / directional / pooch / coffin. The return team's
  call (safe / edge / heavy / block at the NFL mix), vises riding gunners, coverage running to the landing, the returner's
  fair-catch / field / let call, muffs, untouched-ball rules, blocks as geometry, bad snaps, the punter hurrying for the
  size of the rush. The punt line protects until the kick (measured); a shield man stays on the man he has; a beaten
  protector chases his man.
- **Fake punts** (`punt.resolveFake`): direct snap, punter pass, punter run at the NFL mix; the kicking team plays its
  part from the snap; the return team reads the fake after `FAKE_READ` reaction times. Converted: snap 93% (NFL 78),
  punter run 76% (52), pass 86% (67).
- **Field goals** (`fieldgoal.py`, `test_fieldgoal.py`): a kicked ball with quadratic drag, judged at the posts (good,
  wide L/R, upright, crossbar, short); the arc is higher on short kicks and flattens to the measured long-kick angle near
  the kicker's range; wind through the drag; blocks are geometry against a rusher still coming (`punt.blockedOnTheRise`,
  `punt.blockReach`: layout low, standing reach up to the leap). Extra points are not their own play yet.
- **Bodies** (`field_state.py`): `BODY_RADIUS` 0.35 (was 0.5), measured; `ARM_REACH_*` +0.15 so body+arms is unchanged.
- **Viewer**: Punts and Field goals groups, goalposts, kick details in the chyron; build with `tools/viewer/build.py
  --also "punt:1646,punt:2486,punt:2590,punt:2667,fg:1092,fg:1158,fg:1292,fg:1066,fake@snap:1,...,fake@punter run:3"`.

### Measured references (NFL BDB 2022, `tools/nfl_reference/`)
`bdb_punt*.py`, `bdb_gunners.py`, `bdb_punt_rush*.py` (rush mix, block rate by rush size, operation by rush size,
alignment of a 6+ rush, line still behind the LOS at 2.0 s); `bdb_fg.py` (make/miss by distance, formation, defense
alignment, push at the kick, blockers); `bdb_fg_flight.py` (ground tracks -> drag 0.0145, 30 yd/s along the ground);
`bdb_fg_landing.py` (short kicks' landings -> launch angle 42.5); `bdb_fg_lowkicks.py` (no separate mishit population);
`bdb_fg_kicker.py` (the kicker's approach); `bdb_shoulders.py` (shoulder width 0.70).

### Results now
- Punts: net ~42 (NFL 42); blocks heavy 1.7% / all-out 1.6% / edge 0% (NFL 3.06 / 2.25 / 0.45-1.5). ⚠️ Through the
  block probe below (2,000 a call, other seeds) the same frozen test reads edge 0.05 / heavy 6.15 / all-out 0.85: the
  all-out rush blocks a seventh as often as the five-man one.
- Field goals (300 a distance): 22 98.7% (99.3), 32 92.7 (93.8), 42 85.7 (80.9), 47 78.3 (70.8), 52 70.0 (67.4), 57 58.3
  (54.5); short 0% at 52 (2.1), 14% at 57 (7). Blocks ~0.3-1.3%, mostly off the edge; interior ones now happen (rarely).
- Run harness after the body change: ypc 5.54 -> 7.11, stuffs 18.5 -> 12.7%, 20+ 3.7 -> 5.1% (NFL 4.26 / 18 / 2.5).
  Balance is deferred by the owner.
- **Pass harness after the body change** (`realroster_check.py`, 18,000 dropbacks, same seed, `b7e0022` -> `dfddbf0`):
  sack 11.00 -> 11.29%, pressure 35.47 -> 38.63%, pressure-to-sack 31.0 -> 29.2, completion 67.85 -> 67.43, INT 3.30 ->
  3.13, YAC 5.77 -> 5.85, yds/completion 12.46 -> 12.63 (targets 7.0 / 35 / 20 / 65 / 2.3 / 4.7 / 11.2). Narrower bodies
  slip the line more (+3 pressure, ~9 standard errors); everything else is inside the noise. The gaps to the targets
  were there before the change: balance.

### Extra points, kickoffs, wind, kicks in whole games (2026-10-02)
- **Extra points** (`1b87829`, `fieldgoal.py` `kind='xp'`): a try snapped from the 15; a miss has no spot; a blocked try is
  dead unless the defense returns it (two points) or a safety (one). Defense keeps a man back more often (`XP_DEEP_MIX`).
  600 tries, nothing tuned: good 92.5% (NFL 93.6), wide 3.0/2.8 (2.2/2.2), upright 1.5 (1.3), blocked 0.2 (0.7).
- **Kickoffs** (`73f86cd`, `kickoff.py`, owner: NFL 2018-20 rules, onside physical in the same pass). Measured first:
  `bdb_kickoff.py` (results, kick types, return calls), `bdb_kickoff_track.py` (both units, the front at the catch,
  coverage at the catch), `bdb_kickoff_flight.py` (launch 44.5 yd/s at 43 deg through the FG drag), `bdb_onside_ball.py`
  (13.6 yd/s at 57 deg off straight). Coverage lanes (`punt.CoverKick`), kicker as safety; the front sets up 28 in
  front of the catch, then blocks man for man (`assignReturnBlocks`) with seal blocks on a called lane (`SealBlock`,
  `RETURN_CALLS` middle 49 / right 26 / left 25); the returner kneels or brings it out by his nerve (`KR_BRING_OUT`);
  touchback at the 25, out of bounds untouched at the 40, a ball nobody catches live for both. Onside: the kicking team
  may recover only after ten yards or a receiver's touch (`mayRecover`, hooked into `FS.looseBallStep`).
  Probe (600 / 300): touchback 65.7% (deep 66), landing p50 4.3 deep (5), hang 4.2 (4.0), coverage at the catch 39.8
  (34.3), return p50 19.1 (21), 20+ 36% (60), 40+ 2.1 (4.6); onside kept by the kicking team 20.7% (obvious 8, surprise 14).
- **Kicks in light games** (`0b9b678`): FG, XP, punts and kickoffs all on the physical field (`KICKS_PHYSICAL`); the
  kickoff runs at the game's own onside decision, which no longer rolls. **Wind, a light start**: one per game, fixed to the
  stadium, a day's draw at `FG_WIND_SD`; teams change ends every quarter. FG/XP/kickoff fly through it.
  20 games: FG 90.5% (p50 43 yd), XP 93.5% (93.6), punt net 43.1 (42), kickoffs touchback 61% (61), return p50 19.2 (21),
  start 22.8 (25), onside 1 of 6.
- **Return blocking and the onside kick, reworked from the Film Room** (`09eac0f`, `088b700`, `86d3499`, `27fef7a`).
  Return blockers face the coverage, commit to their man and square up in front of him (`SealBlock` via
  `FS.breakDownSpot`). **The onside kick is the owner's design, not the measured skidder** (owner: *"a straighter onside
  kick ... with the weird bounces"*; tracking cannot see a hop): ~22 deg off straight, half POP-UPS hung for the
  coverage's arrival (`ONSIDE_HOP_APEX` from `timeToCover`) and half BOUNCERS paced so the median untouched ball goes as
  far as the measured kick (18.7 yd); both are `HopBall`s, whose bounces keep their pace and now and then come off a
  point and stand up. A ball kicked up can be caught in the air (`airCatch`; a fumble still cannot). The ten-yard rule
  with no penalties (owner): a kicking-team man at an untouched ball short of ten decides once, on discipline, whether
  to wait; a grab is dead there for the receivers. A receiver's touch is recorded only on a real attempt, and a muff is
  logged, so a legal short recovery reads as one. The skidder stays in `ONSIDE_KICKS` at no weight.
- **The other kickoffs** (`a2acf6d`; `bdb_kick_types.py`, `bdb_kick_choice.py`). The kicking team chooses by the moment,
  at measured shares: a squib to end a half (11.5% in the last 2:00), a pooch when behind late (24% in the last 5:00 of
  the fourth), otherwise deep (`kickoffChoice`). POOCH: 55 deg, aimed to come down 50 out, the speed solved through the
  drag flight; fielded 50 (NFL 52), return 6.8 (13). SQUIB: a line drive through an inner gap of the front line
  (`SquibBall`, truer bounces than the onside hop), paced so its median untouched roll reaches the up-backs; the front
  turns and drops to block, the up-backs and returner field it (`SquibField`); fielded 40 (48), return 4.7 (11), 8% out
  of bounds (NFL none). SAFETY: the free kick from the 20, punted from the hand 46 in 72 (`punt.kickPunt`) or off the
  tee. A kickoff returned for a score is followed by its try and the scorer kicking off (light games).
  30 light games: kickoffs 260 (touchback 60%, return p50 21.5, start 23.9), pooch 7, squib 8, safety 3, onside 7.
- **Muffs by kind of catch** (`bdb_muffs.py`, per ball fielded: punt return 6.35%, fair catch 0 in 1,640, deep kickoff
  1.49%). The punt return's roll, at the measured share for each (`punt.MUFF_SHARE`); a free kick punted from the hand
  takes the punt's. Before: kickoffs 2.9%, fair catches 3.3%. After (400 each): kickoff 1.06%, fair 0, punt return 7.1%.
- **Open here:** returns short of the NFL's 20+ share
  and the pooch/squib returns short (balance); the flat (line-drive deep) kick not built; punts cannot feel wind (no
  drag); covered venues and venue wind wait for the weather engine.

### The body audit (2026-10-02)
All 82 uses of `BODY_RADIUS` read and grouped; each group put back to the old 0.5 alone on the run harness (three seeds
of 3,000 real carries; noise ~0.2 ypc): contact reach (`reachBetween`) -1.05 ypc and most of the 20+ runs; bodies
colliding and seeing (`resolveBodies`, `bodyExtent`, block walls, sight) -0.7; aim points set a body from a man -0.35;
routing round a blocker, alignment, the carrier's block trust and the run shed test ~0 (the shed test is never reached
on runs). All together 5.45, the old 5.54.
The contact-reach part was a side effect: arms count by how hard a man presses, so the 0.15 moved from the body to the
arms was "unchanged" only at full press. Fixed (owner, 2026-10-02): `ARM_REACH_ALWAYS` 0.15 is always out, only the rest
of the arm is extended for somebody (`_armsPressing`, `ARMS_ALWAYS_OUT`). Re-measured:
- Run: ypc 7.05 -> **6.04**, stuffs 13.5 -> 14.7%, 20+ 5.3 -> 3.7% (before the body change 5.54 / 18.5 / 3.7). The
  rest is thinner bodies: the measurement working.
- Pass (18,000, same seed): sack 11.29 -> **9.66** (11.00 before the body change), pressure 38.63 -> **32.21** (35.47),
  completion 68.15, INT 2.86, YAC 5.62. Lands BELOW where it started on pressure and sacks.
- FG interior unchanged (line 0.80 at the kick, seam wins 12%).
Closed from the audit (`5aa32df`): every read of a tackler is `FS.tacklerReach`, two bodies and his arms. Free tacklers
had been read at one body in the slide, the open-field read and the QB's step-up lane. Runs unchanged (5.92 / 6.16 ypc on
two seeds, against 6.18 / 5.81), pass unchanged (sack 9.76, pressure 32.0, completion 68.4). Scrambles fell 11.1 -> 6.1
yards and out of bounds 32.6% -> 5.7%: he had reached the sideline by misjudging the men chasing him. So (`8228dc9`,
owner: build sideline seeking, but not the old beeline) a scrambling QB leans for the nearer sideline among the ways
keeping 90% of his best ground (`QB_DRIFT_SHARE`): 30 games, out of bounds 32.6% (NFL 35), 11.5 yards (median 9).

### FG interior pressure (`dfddbf0`, 2026-10-02)
Two faults, found by tracing a kick: every interior rusher aimed at the kick six yards away, so his sideways drive was
a sliver of his push and stayed face to face with one protector all play; and the interior was the defense's kicker,
quarterback and receivers (rush spots filled in width order, named men first), all special-teams bodies weighing the
default 225. Built:
- Interior rushers attack the seam between the two protectors they line up between (`punt.RushKick.seam`) and press on
  both at once (`FS._resolveSeams`, his whole drive along each shoulder's own line: the wedge; a protector with a seam
  each side splits his legs).
- The FG line holds its width (`Shield.holdsWidth`) and gives ground.
- A seam rusher who wins his rep is through it; the man he beat gives way while he recovers (`_beaten`, written again).
- `Actor.body`: a body weighs what its position does; the heaviest defenders rush inside (`FG_RUSH_BY_WEIGHT`).
At 40 yards (NFL `bdb_fg.py`): line 0.55 -> 0.82 at the kick (NFL ~0.6 -> 0.92); rushers 0.44 beside the nearest
protector (0.49) but 0.53 in front of him (0.18); deepest 0.8 past the line (1.8). A seam splits on ~10% of kicks and
can reach 2 yards deep. Probe: 1 interior block in 400 at 50 yards; seed scan 15 blocks in ~1,550 kicks, 1 interior.
Film Room: `fg:1613` (interior block after a seam split), `fg:240` / `fg:286` (splits reaching 2 yards), `fg:1504`
(edge block). The depth of the push is balance between bodies: deferred.

### Field goal fakes (`48d5c2c`, 2026-10-02)
NFL (`bdb_fg_odd.py`, 2018-20): about ten real fakes in 2,657 field goals, 4th and 1-4; holder passes 6, runs 3; and
none of 386 misses was returned, so a short miss stays dead (not built, by the data). The holder is the quarterback: he
throws to the tight end or back leaking out of the wings (or an end), or keeps it to the thinner edge. The line and
kicker sell the kick; every defender rushes until he reads it (`PU.ReadsTheFake`), at the kick's moment for a pass, as
the holder goes on a run; the rushers outside the end read a releasing wing in one reaction time and take him
(`CoverWing`) -- read late, the wings were wide open and 77% of pass fakes scored. Forced (100 each, 4th and 1-4,
35-50 yd): pass converts or scores 81% (TD 52%), run 17%. Chosen on 4th and <= 4 at `FG_FAKE_RATE` by boldness.
**In light games** (`FAKES_IN_GAMES`): after the play caller sends the punt or FG unit out on the final down, the coach
may fake it by each kind's own rule, his boldness his `aggressiveness`; the fake is played on the field and handed back
as the run or pass it became (`_applyFake`), so the game scores it, and the play text opens "Fake punt!" / "Fake field
goal!". 40 games: 3 fake punts of ~330 (NFL 1.1%), 1 fake FG of ~140 (NFL 0.4%). Forced on every eligible kick
(4 games, 9 fakes): first downs, two scores, a turnover on downs, all taken by the game.

### Outside runs: the edge (2026-10-03, `a9914f7`, `8fe88de`)
NFL reference (`pbp_run_direction.py`, nflverse 2024 designed runs): end runs are 24% of designed runs, 4.91 ypc, p50 4,
p90 12, stuffed 21.9%, 10+ 14.7%, 20+ 3.7%, out of bounds 20.3% (14% even on 1-3 yard gains). Sim sweeps
(`sim_sweep.py`) were 8.06 ypc with the edge lost two times in three: the corner squeezed at his leverage and never
tackled, and the base front had no edge player between the C gaps and the corners. Built: the force player closes on the
ball's outside shoulder once it is through the line inside him (`CONTAIN_SQUEEZES_TO_TACKLE`); each side's edge
defender (`boxEdges`) plays his fit until the ball heads outside the tackle on his side, then contains at the D gap
(`EdgeFit`); `CONTAIN_HOLDS_WIDTH` built and off (worse). Sweeps 5.48 ypc, p50 3.7, p90 12.0, stuffed 15.8%, 10+ 14.5%,
20+ 3.0%; all runs 5.16 ypc, 20+ 2.0%; pass harness unchanged (play-action not measured). Owner: sweeps look right in the
Film Room. Open: out of bounds 6.5% (NFL 20.3) -- with the edge held the back always cuts back, never bounces and is run out.

### The toss sweep (2026-10-03)
NFL reference (BDB 2019, 888 end runs, `bdb2019_end_run_path.py` / `bdb2019_end_run_race.py`): ball at 1.3 s, the back
2.7 wide and running across at 4.8 yd/s; 7.9 wide a second later, 13.1 at two; he crosses the line 13.2 out at 3.2 s,
heading 49 degrees. The sim's sweep was handed off at the inside run's mesh, so the back had it nearly standing and never
made up the width. Built: a sweep is a TOSS (`SWEEP_TOSS`) -- no mesh, the back runs his path from the snap and the
quarterback pitches at `TOSS_AT` to where he will be, a ball in the air (`FieldState._toss` / `_tossArrives`) that can be
off by accuracy and come down live if out of reach or dropped; the back tracks the pitch (`playTheBall`). The corner read
(`edgeIsWon`) measures from where the turn happens, a yard behind the line, and counts defenders out to the linebackers'
depth past it (`SWEEP_EDGE_SECOND_LEVEL`) -- measured from the back he turned up the moment the pitch arrived. Times and
pitch pace designed, not measured. Sweeps: 4.98 ypc, p50 3.1, p90 11.0, stuffed 6.5%, 10+ 12.3%, 20+ 1.4%, out of
bounds **19.5%** (NFL 20.3, was 6.5); width +1.0 s 7.9, +2.0 s 13.8; crosses 16.4 out at 3.1 s, heading 47. All runs 4.62
ypc, stuffs 15.1%, 20+ 1.8% (were 4.76 / 16.6 / 2.1). Open: stuffed 6.5% against 21.9 and 20+ thin -- the toss gets him
outside clean, so a sweep is rarely blown up in the backfield; the 2 % of pitches that come down loose are not compared
to anything yet.

Follow-up (owner, Film Room): **the pitch is only from under center or the pistol**; from the gun the back stands beside
the quarterback on the away side and takes a handoff crossing his face (`backIsBeside`). **The pitch leads him by where
he will be** (`distanceIn`, he is still accelerating) **and is caught where it meets him**, not at its landing spot --
before, the back ran through the spot and the ball came down behind him (4-7% of pitches from under center on the
ground; now 0). The Film Room marks a pitch as a pitch, not a throw. By formation (`sweep_by_form.py`, 100 each): I 5.83
ypc / oob 30%, singleback 6.10 / 27%, pistol 4.08 / 20%, **shotgun 3.59 / 4%**. NFL by formation (`bdb2019_end_run_path.py
nfl 999 SHOTGUN`): gun 5.54 / 27% (handoff 1.1 s, 0.5 wide, 4.6 yd/s across), I 4.71 / 18%, singleback 4.63 / 20%.
**Open, where it paused:** the gun sweep. Its timeline by the clock matches the NFL gun, but the edge holds 56% against 34%
under center. `edge_who.py`: the play-side defensive lineman is free outside the back 20 times in 150 in the gun (2 under
center); `dl5_trace.py` shows one front lining him up at 1.9 wide only against the gun. Under center the stuffs are too
few (4-5% against 27%) and need a look too. Ball-on-the-ground rate is not compared to the NFL yet (the 2019 plays
exclude fumbles; nflverse pbp can give it).

**The reading pace (2026-10-04, owner: "yes build the reading pace").** NFL carrier speed after the handoff
(`bdb2019_back_speed.py`, p50, +0.5 / +1.0 / +1.5 s): end runs 6.2 / 6.5 / 6.4, inside 4.7 / 4.3 / 3.6; the sim ran flat
out, 6.7 / 7.4 / 7.7 and 5.3 / 5.6 / 4.9, while the best moment of a run matched (p90 9.1 against 8.9). The race from
the snap (`bdb2019_lb_race.py`): under center a linebacker is outside and in front of the NFL back 73% of the time two
seconds in, ours 2%; from the gun our back is wider than the NFL's and the linebackers keep pace (edge held 56%).
A sidestep-physics cap was built first and was inert (a yard's sidestep on his grip takes half a second, so it binds
only within ~4 yards of a man). Built instead (`CARRIER_READING_PACE`, `CarryTheBall._readingSpeed`): a patient back
(discipline over flair) presses an inside hole to reach the line when his read is due (`GAP_READ_SECONDS` after the
mesh), and on a sweep lets the man leading to the corner get in front of him. Inside 4.8 / 5.2 / 4.9; end runs 6.8 /
7.3 / 7.5 -- barely moved, because on a toss there is almost never anyone leading him to the corner: the line reaches
in place and nobody pulls. All runs 4.80 ypc, stuffs 15.7%, 20+ 1.9%. Sweeps 4.29 ypc, stuffed 14.3%, out of bounds 13%
(gun 3.90 / 7%).

**Pin and pull (2026-10-04, owner: "yes build the pin and pull"; `SWEEP_PIN_AND_PULL`, `sweepPullPlan`).** The
play-side guard pulls on every sweep; the play-side tackle pulls too when an inline tight end or wing outside him pins
the end (the outermost defender on the line); the rest of the line blocks in order toward the play side (scheme 'pin',
the counter's gap pairing with the pinned end left to the wing). Pullers (`bdb2019_pullers.py`) move across at the NFL
pace -- 3.3-4.3 yd/s against 3.5-3.7 -- and NFL backs pass them too (back 7.2 wide at 2.0 s, pullers 6.2); the NFL
count (76% of end runs) also catches outside-zone reach steps. A patient back now paces on a puller on 47% of sweeps.
By formation: I 7.23 ypc / oob 21%, singleback 6.39 / 24%, pistol 4.68 / 15%, **gun 2.46 / 5%, stuffed 22%**. All
sweeps 4.23 ypc, stuffed 16.3%, oob 13%; all runs 4.56 ypc, stuffs 17.9%, 20+ 2.0%. **Open:** under center the sweep
runs hot and from the gun cold. NFL gun end runs gain 5.54 with the back LESS wide than ours (0.4 at 1.0 s against 2.2)
and face fewer linebackers (one outside and in front of him 81% of the time at 0.5 s, against 96% under center) --
gun personnel is spread in the NFL, while our gun keeps the tight end and wing and the defense picks its front without
reading the formation.

**Pullers do nothing (owner, Film Room, 2026-10-04: *"the pullers dont really seem to do anything ... the runner is
already past the pulling blockers before they ever start blocking someone"*).** Measured (`puller_traffic.py`, 100
sweeps, 190 pullers): 128 never block anyone; the rest block at 1.94 s with the back already wider than them 53 times in
62; traffic slows them only 10% of the time, mostly their own tight end, wing and guard. True NFL pullers
(`bdb2019_pullers.py` with `PULL_MOVED=4`, half of end runs): 4.0-4.3 yd/s across, 4.8 wide at 1.5 s and 7.0 at 2.0,
still a yard behind the line -- and the NFL back is LEVEL with them at 1.5 s and passes at 2.0 too. Four puller rules
were tried and reverted, none better: (1) after the pull, attack the nearest man outside him (the scraping linebacker
is inside him, so no change); (2) the nearest man at any width (1.81 s, 123 never); (3) pull flat to the corner and
turn up on a man within `LEAD_TAKE_RADIUS` (never fired; he ran to the sideline at 7 yd/s under the scrape); (4) turn up
on a man level or outside (fired at the snap, since linebackers align outside the guard); (5) pull to the gap, then the
nearest man with two pullers never sharing one (1.81 s, 133 never). A puller breaking down on a linebacker flowing
away from him at the back's pace never catches him. What differs from the NFL is the back: he is level with his pullers
and then past them, sprinting, where a toss back on a pin-and-pull runs at his puller's hip until the block is made.

**The back times the pitch; the back runs on the puller's hip; the puller runs through his turn and up the alley
(2026-10-04, owner: "yes lets try it" / "make sure the blockers who are pulling are moving correctly"; the NFL is a
guide, not a target to copy everywhere).** (1) The toss is a mesh (`offenseJob`): he takes it behind his play-side
tackle and the quarterback pitches to that spot to land as he gets there, so he gathers into it instead of sprinting
past his blocks. (2) `SWEEP_FOLLOWS_PULLER`: every back runs at his puller's pace once level with his hip
(`_readingSpeed`, `HIP_CLOSING_RATE`), only while the puller is still leading and still outside him -- kept behind a
lineman already inside him he stood at 0.5 yd/s. A patient back stays until the puller is on a man; an impatient one
leaves when the corner is his. (3) `pullTurnY`: pullers turn up outside the pin and the man it pins, not on the D gap.
(4) `PULL_RUNS_THROUGH`: the turn is not a spot he stops on (he slowed 3.7 -> 2.3 yd/s into it). (5) `PULL_TURNS_UP`: a
puller with nobody yet turns up the alley to linebacker depth instead of escorting the stretch sideways. Pullers that
never block 128 -> 96 of 190, blocks at ~1.8 s with the back behind the blocker on 72 of 99. `SWEEP_PULLER_ATTACKS`
(nearest man, never shared) measured worse again with the timed pitch and is off. **Sweeps now run cold**: 3.25 ypc,
stuffed 29.0%, oob 8.0% (by formation: I 5.13 / 13%, singleback 3.62 / 13%, pistol 3.68 / 9%, gun 2.27 / 6%); all runs
4.49 ypc, stuffs 19.7%, 20+ 1.7%. Waiting on the owner's eye in the Film Room before any further change.

**The second puller (owner, Film Room: the sweeps "mechanically look pretty good"; *"the second OL puller always seems
to run into the HB or the TE on the end and isnt really effective at all"*).** By role (`puller_roles.py`): tackle
blocked 65 of 83, guard 30 of 100. Three fixes: `PULL_CLEARS_THE_LINE` (on a sweep he pulls a body behind the deepest
man still between him and his turn, as the back's stretch does; pullers slowed in traffic 9% -> 2% of their ticks), the
second puller never takes the man the first already has, and `PULL_TURN_LEADS` (he starts his turn by his momentum's
drift, `turnDrift`'s rule -- clear of the pin he ran free at 5.5-6 yd/s and could only bend wide behind the line).
Guard 30 -> 50 of 100, tackle 75 of 88; pullers that never block 128 -> 63. Sweeps 3.43 ypc, stuffed 29.7%, 10+ 15.0%,
oob 11.3%; all runs 4.37 ypc, stuffs 20.2%.

**Pursuit leverage (owner, Film Room 2026-10-04, sweeps 9 / 35 / 63: the corner running in step with the back instead of
stopping him; two safeties both racing for the sideline; `dl5` running ahead of the runner and letting him cut back --
*"one of them can try to get to the sideline to block that path but the other has to cover the cutback angle"*).**
`PURSUIT_LEVERAGE` / `outsideHelp`: a pursuer who sees a free teammate, not behind the runner, who meets the runner's
current path sooner than he does (by `PURSUIT_HELP_MARGIN`, a dead heat going to the deeper man) leaves the outside to
him and aims to meet the runner if he turns straight up the field; the outermost man keeps the outside. A flowing
linebacker with that help keeps his lane at the ball, never outside it; with none, and outside the ball, he is the force
and squeezes its outside shoulder. `CONTAIN_TACKLES_IN_REACH`: the force player stops holding his leverage once the
ball is within `FIT_TACKLE_RANGE` of him. `CONTAIN_SQUEEZES_OUTSIDE_THE_BOX` (squeeze from wherever he is once the ball
is outside the box) measured badly -- stuffed 62%, 1.81 ypc -- and is off. Measured (300 sweeps): committed 3.43 ypc /
stuffed 29.7% / 20+ 1.3% / oob 11.3%; leverage 5.22 / 21.0% / 3.7% / 16.3%; with the in-reach tackle 5.48 / 20.0% / 5.0%
/ 14.3% (NFL 4.91 / 21.9% / 3.7% / 20.3%). All runs 5.01 ypc, stuffs 20.2%, 20+ 3.1% (were 4.37 / 20.2% / 1.8%). Seed 35
still runs (18.8): its corner is blocked all play and both safeties now come inside-out, so nobody has the outside.

**Leverage only while closing (owner: "yes build that").** Pass harness on the same 3,000 dropbacks (`tools/pass_quick.py`,
seed 777): leverage off / on -- sacks 10.50 / 9.20, YAC 5.43 / 5.79, yds/completion 11.95 / 12.80. Within
`FIT_TACKLE_RANGE` a pursuer now attacks the man: sweeps 4.45 ypc, stuffed 26.3%, 20+ 3.7%, oob 15.7% (NFL 4.91 / 21.9% /
3.7% / 20.3%); all runs 4.90 ypc, 20+ 2.7%; passing sacks 9.53, YAC 5.88 -- the YAC did NOT come back. `yac_probe.py`
(900 dropbacks a side): 84% of all chase decisions find "help", and the extra yards are mostly on catches made running
ACROSS the field (YAC 3.79 off -> 5.05 on; running up 7.08 -> 7.88). Limiting leverage to a carrier heading for his
NEARER sideline fixed the crossers (3.86) but switched leverage off on sweeps to the wide side of a hash (6.56 ypc, 20+
6.7%) and was reverted. **Open:** what distinguishes the sweep's outside (real) from a crosser's (not) -- likely the
"help" test is too generous (any teammate who could meet the path within six seconds), not the leverage itself.

**Leverage is a run fit (owner: "try the role-based version first"; `PURSUIT_LEVERAGE_RUNS_ONLY`).** Help is only
counted when the carrier is on a run call; a chase after the catch, or after a quarterback out of the pocket, plays the
path. Runs unchanged (sweeps 4.45 / 26.3% / 3.7% / 15.7%; the owner's plays 9 / 35 / 63 at -1.9 / 18.8 / 4.0); passing
back to the no-leverage numbers within noise (same 3,000 dropbacks: sacks 10.10, YAC 5.49, yds/completion 12.07, against
10.50 / 5.43 / 11.95 off). Two tighter help tests were measured on the way and are not used: only a man outside and in
front (`PURSUIT_HELP_OUTSIDE`, off: help 40%, YAC 5.74, but the owner's plays 9 and 63 went back to 17.5 and 10.0), and a
two-second window (`PURSUIT_HELP_HORIZON` 2.0: help 80%, YAC 5.81).

**The edge has layers (owner, Film Room sweep 77: *"the DE and CB1 just keep moving toward the sideline instead of
attacking the runner"*; `CONTAIN_LAYERS`).** The edge defender and the corner were both contain men, so both held outside
the ball at the line and mirrored a back running across six yards deep. With the ball coming his way and a free teammate
further outside him (not behind the ball), a contain man squeezes its outside shoulder; the outer man keeps the edge.
Sweep 77: 20.3 -> -3.0 yards. 300 sweeps: 5.37 ypc, stuffed 28.0%, 20+ 3.7%, oob 13.0% (were 4.45 / 26.3% / 3.7% /
15.7%); all runs 4.80 ypc, stuffs 19.5%, 20+ 2.4%. **Open:** the LAST contain man still holds a yard past the line and
mirrors a back bouncing wide in the backfield until the back outruns him to the sideline (sweep 9: -1.9 -> 19.9, the
corner the last layer). Squeezing from wherever he is crashed (62% stuffed); something between -- closing on the ball's
depth while keeping his outside shoulder -- is the next question.

**The force player closes downhill (owner: "yes model the force player closing downhill"; `CONTAIN_CLOSES_DOWNHILL`).**
The last contain man, with the ball behind the line and coming his way, aims to meet it where it will be with his full
leverage outside it, instead of holding a yard past the line; the tackle stays the in-reach rule's. Owner's plays 9 / 35 /
63 / 77: 0.0 / 16.9 / 1.0 / -6.2. 300 sweeps: 4.51 ypc, stuffed 32.0%, 10+ 17.7%, 20+ 5.7%, oob 13.7% -- both tails
fatter than the NFL's (21.9% / 3.7%): when he wins it is a stuff, when he is beaten the outside is empty. All runs 4.68
ypc, stuffs 21.6%, 20+ 2.9%. Waiting on the owner's eye.

**The hesitant back (owner, Film Room: *"on alot of the sweep stuffs and short gains the runner seems very hesitant ...
that often leads them to allow defenders to get to them through the line"*).** `hesitate.py`: a third of his steps
behind the line were paced on his puller's hip at ~4 yd/s, on stuffs and long runs alike, and on short gains he ran
4.9 yd/s with a free man closing where longer gains ran 6.1. `SWEEP_FOLLOWS_PULLER` is OFF: it was built for a back who
had the pitch too early, and with the pitch timed it only held him at a lineman's pace. 300 sweeps: 5.59 ypc, stuffed
22.7%, 10+ 19.0%, 20+ 5.7%, oob 17.7% (NFL 4.91 / 21.9% / 14.7% / 3.7% / 20.3%); pullers block more (guard 67 of 100,
tackle 67 of 87, never 53 of 187). All runs 5.26 ypc, stuffs 18.9%, 20+ 3.6%. `PATIENCE_ENDS_ON_A_FREE_MAN` (stop
waiting when an unblocked man will be on him before he can make a move) built and OFF -- no help either way.

**Where the back turns up (owner, Film Room: *"it looks like the runner should cut upfield sooner ... in the NFL sweeps
stretch to the sideline because theyre forced there by the defense"*; *"lets consult the NFL play positioning data we
have instead of guessing"*).** `bdb2019_turn.py`, the turn read the same way on both sides (first moment he runs more
downfield than across). NFL: wide p25/p50/p75 4.2 / 11.4 / 16.7, 1.7 behind the line, 1.6 s after the handoff; the
nearest lineman 1.0 inside him and 1.4 downfield, three blocked defenders within six yards; turns inside 7 wide (31%)
come 0.1 s after the handoff with a lineman straight ahead, turns at 7-12 (23%) with one right on his hip and a free man
still outside a third of the time. Sim: 9.8 / 11.9 / 15.5, 2.7 behind the line, nothing inside 7 wide; the nearest
lineman 3.4 inside and 3.0 downfield, one block within six yards; at 7-12 a free man outside only 3% of the time -- he
turned only once the edge was won. Three rules tried: turn when a beat more stretching would not buy more ground
(`SWEEP_TURNS_ON_GROUND`, off: turned at 5.7 wide, stuffed 31.7%, oob 6.3%); turn off a block right in front of him
(`SWEEP_TURNS_OFF_A_BLOCK`, on: with "in front" reaching to the line he turned 4.5 deep at 0.4 s, 57% inside 7 wide; with
"reached it" -- within two reaches -- it rarely fires, because his path holds him three bodies behind his blocks);
`SWEEP_PATH_CLEARS_THE_LINE` off brings his turn depth to the NFL's (1.1) but still one block near him. **Open:** the
NFL back turns up into a crowd of blocks because the whole line flows with the play; pin and pull spreads ours thin.

**Outside zone (owner: "make the line flow with the play like outside zone").** `bdb2019_line_flow.py`: NFL linemen on end
runs all move toward the play, ~2.5-3 yd/s, a yard off the line -- 1.5-2.2 yards by 1.0 s, 4.0-5.2 by 2.0, 5.4-6.7 by 2.5,
the backside men most. And `bdb2019_sweep_flow.py`: NFL down linemen flow at 2.4-3.5 yd/s; ours 0.0-0.5, holding their
gaps. Built: `DL_FLOWS_WITH_THE_BALL` (`FillGap._flow`: once he has read the ball going across behind the line, his
lane keeps its place relative to the ball, as the linebackers' does; DL 0.5 -> 2.6 yd/s by 2.0 s) and
`SWEEP_OUTSIDE_ZONE` (pin and pull OFF for sweeps; every lineman flows with the ball at his place in the line, free or
on a man -- `RunBlock._flow` -- the engaged man aiming at his flowing lane at his man's depth: a locked pair moves
sideways at the average of the two pushes, and pressing into his man he had aimed 0.4 across to his man's 6,
`pair_drift.py`, 0.85 -> 1.9 yd/s). Line by 2.5 s: 5.1 / 5.0 / 5.6 / 5.5 / 4.7 (NFL 5.4 / 5.7 / 6.5 / 6.7 / 6.4). 300
sweeps: 4.42 ypc, stuffed 25.7%, 10+ 14.7%, 20+ 5.0%, oob 10.3%; all runs 4.56 / 21.8% / 2.7%; passing unchanged within
noise. DL flow alone with pin and pull: 4.90 / 24.3% / 16.3% / 5.3% / 15.7%. **Open:** the line starts late -- under a
yard by 1.0 s against 1.5-2.2 -- because it waits to see the ball go across; linemen know the call and take their zone
step at the snap. The back still turns up 3.5 yards from his nearest lineman (NFL 1.0).
Owner (2026-10-04): keep the sweep as outside zone for now. Pin and pull stays in the code, off
(`SWEEP_PIN_AND_PULL`); the option to bring it back is as its own play call (a toss) beside the outside-zone handoff.

**The zone step at the snap (owner: "yes do the zone step at the snap") -- tried, reverted, not solved.** NFL from the snap
(`bdb2019_line_flow.py`, and `LINE=defense` for the down linemen): offensive linemen 1.5-2.2 yards across at 1.0 s while
the defensive linemen in front of them are 0.1-1.4 -- the blocker steps for his man's play-side shoulder BEFORE they meet,
within half a yard of his depth. Ours never get that step: (1) flowing the lane from the snap instead of on seeing the ball
go across changed nothing early and sweeps fell to 3.69 ypc; (2) forming the block at contact rather than at the snap
(as pass protection does) in all three places a run block forms -- `_pairTheLine`'s gap pairing, `_zoneAreas`,
`_engageLeadBlocks` -- left every lineman free at the snap and engaged by 0.6 s, but they still moved only 0.5 yards across
by 1.0 s, and sweeps fell to 3.09; (3) aiming a free zone blocker sideways at his own depth changed nothing, because a
free lineman is not on that branch -- he is climbing to the nearest unclaimed man (`unclaimedThreat`) or going to a
committed one (`_ballSideOf`), both of which take him FORWARD into the man over him (+0.4-0.8 yards downfield at 0.5 s).
**What it needs:** an outside-zone blocker's approach of his own -- a lateral path to his man's play-side shoulder at his
depth -- in place of the climb and the ball-side approach, rather than another flag on top of them.

**The outside-zone blocker approach (owner: "build the outside zone blocker approach. if this doesnt help then lets move
on") -- built, measured, reverted.** His own approach before contact (the man in his play-side area, on the line from his
shoulder to `ZONE_AREA_YARDS` 2.5 toward the play: sideways at his depth to that man's play-side shoulder, leading him;
nobody there, flow at his place in the line), the block forming at contact in `_zoneAreas` and `_engageLeadBlocks`, and
the flow keyed from the snap. **The line moved like the NFL's for the first time** -- across at 1.0 / 2.0 / 2.5 s: 1.1-1.7
/ 3.6-5.3 / 5.8-7.5 (NFL 1.5-2.2 / 4.0-5.2 / 5.4-6.7) -- and the back turned up 1.6 yards from his nearest lineman (NFL 1.0,
was 3.5). **But sweeps fell to 1.89 ypc, stuffed 51.7%**: our down linemen attack the backfield at the snap
(`PENETRATION_DEPTH`) and a blocker stepping sideways instead of firing out lets them in, and the line drifted 1-2 yards
backward where the NFL's holds its depth (+0.5-1.5). Making the zone step pay needs the front's run rush reworked too:
NFL down linemen on an end run read and flow (0.1-1.4 yards across at 1.0 s) rather than charging. Parked (owner: move
on); the sweep stays the committed outside zone (4.42 ypc).

**Pass pressure, 2026-10-05 (owner: "lets revisit pass pressure").** Measured first, the same way on both sides
(`bdb_protection.py` / `sim_protection.py --response`, BDB 2023, 8,533 dropbacks): pressure overall is right (NFL 32%,
sim 30%) but a pressured sim passer is sacked twice as often (36% against 18%) and sooner (0.6 s after first pressure
against 1.5 s). **The passer is not the fault** -- he moves away from the rusher as much as an NFL passer (0.4 yd against
0.1 in the half second after pressure) and throws as quickly (0.3 s). **The rusher is**: an NFL rusher who gets within two
yards usually still has a blocker on him (within 1.5 yd 78% at pressure, 71% 0.3 s later; sim 42% / 38%), and does not
close further (closest in the next 0.5 s p50 1.5 yd; sim 0.9). After a rusher gets past his blocker (half a yard
deeper than him), the NFL blocker is still within 1.5 yd 83/71/55% at +0.3/0.6/1.0 s on the edge and 51/37/26% inside;
sim 19/69/37 and 38/18/21 -- the engine releases a won rep and bars the blocker from him for `SHED_REENGAGE_SECONDS` 0.75.
Inside, a sim rusher who won closes on the passer at 2.1-2.6 yd/s against the NFL's 1.2.
**The ride (a beaten blocker stays on his man) -- built, measured, reverted.** (1) A won rep kept the pair engaged, the
blocker driving across the rusher's line to the passer: sacks 9.5 -> 2.1%, pressure 32 -> 25% (pass_quick) / 30 -> 16%
(protection tool). (2) Driving him past the pocket with his momentum (to a point a pocket's width beside the passer)
instead: no change. (3) The hand fight going on through the ride (`_rushMoveWins` releases him) and the rider's hold
graded by where his hands are (the tackle's own law, `tackleLeverage` x `TACKLE_QUALITY_*`): sacks 2.8%, pressure 17%,
edge rushers who beat their man went on to pressure 9% (NFL 28%), riders still within 1.5 yd 89% a second later (55%).
**Why:** in this engine "engaged" is the whole contact law -- legs along the body and hands across it at
`CONTACT_FRICTION` -- so a rider holds like a square blocker whatever the hand fight says. **What it would need:** the
contact law itself graded by position for a ridden pair (his drive and his hands from behind are not a block's), or a
ride that is proximity without engagement. Owner's call.
**(4) The contact law graded by position (owner: "try grading the block physics by position") -- built, reverted.** The
rider's share of the contact (`resolveContact` shareA, the double team's `braceShare`) graded by `rideQuality`, so his
legs along the contact and his hands across it both scale with where he is: sacks 3.1%, pressure 18%, beaten edge rushers
on to pressure 10% -- no better. **And the data never supported the ride as the cure:** in the NFL a beaten blocker who
stays on his man does not stop him getting home (went on to pressure, edge 28% with him on / 30% off; inside 27% / 22%;
inside closing 1.2 / 1.2 yd/s). **What the data does point at** (`--response`, how each pressure came): NFL pressure is
37% a rusher still in front of his blocker (the pocket coming back), 49% past his blocker, 13% unblocked; sim 24 / 73 /
3. But each KIND converts to a sack about twice as often in the sim -- still in front 36% (NFL 13%), past 34% (20%),
unblocked 15% (24%) -- so the gap is the last two yards, not how the rusher got there: an NFL rusher within two yards
closes to 1.5 at the median over the next half second, the sim's to 0.9, and a sacked NFL passer goes down 1.5 s after
first pressure (sim 0.6). Next measure: the rusher-passer distance after pressure step by step, and how often a rusher
gets within reach without a sack.
**What the pass rush and protection ARE (owner, 2026-10-05: "lets also step back and re-assert what we're trying to
model ... ideally the outcome ends up looking like real football because we've designed the behaviors and physics
properly, and not just adding in factors to make the numbers match").** Three actors, each with a goal:
the RUSHER wants to reach the passer, or his throwing lane, before the ball is out -- beat the man in front of him (a
move, or power through him), take the path his blocker does not cover, and finish (bring the passer down, or hit his
arm); he succeeds by a sack, a hit, a hurry that moves the passer off his spot or makes him throw early, or a batted
ball. The BLOCKER wants the passer's platform to survive as long as the play needs it -- not to win every rep, but to
stay between his man and the passer (inside-out), anchor against power, mirror speed, and when beaten, push the man past
rather than into the passer; he succeeds when the passer throws from a clean spot. The PASSER wants to throw on time:
he feels the pocket and keeps his platform -- steps up, slides, climbs -- and otherwise throws early, throws it away or
escapes; he succeeds by getting the ball out, or at least not taking the sack. Football's numbers are what those three
contests produce, so they are the CHECK, not the target: when a shape is off, the question is which actor's behaviour
or which piece of physics is wrong, and the NFL tracking is how to find it.
**The last two yards, measured** (`--response`, NFL / sim): a rusher within reach (1.0 yd) at any point on 10% / 16% of
dropbacks; once there the passer is sacked 55% / 52% -- the SAME conversion -- but it takes 1.1 s from first reach to the
sack in the NFL against 0.5 s. And getting there is where they differ: after first pressure (2 yd) the NFL rusher's
distance holds near 1.3-1.9 yd (within reach 27-33% of still-live dropbacks), the sim's drops straight to body contact
(0.9 yd at the median from +0.2 s; within reach 50-67%). The NFL's last yard is contested; the sim's is free.
**Who contests it** (owner's hypothesis: "unless a blocker falls down, theyre always applying some force on the rusher";
`lastYard`, NFL / sim, at first pressure): the pressuring rusher has a blocker in arm's reach (1.2 yd) 68% / 20% of the
time; that blocker is between him and the passer 20 / 9%, beside him 42 / 27%, behind him 38 / 65%. In the NFL, a blocker
beside him and in reach stops his closing within 0.2 s (2.3 -> -0.2 yd/s) and one between him and the passer drives him
back (1.3 -> -0.6). In the sim, half to three quarters of the rushers with a blocker in arm's reach are not engaged with
anybody -- the shed released them and `SHED_REENGAGE_SECONDS` keeps the blocker off -- so a man with his hands on him
puts no force on him at all. The data supports the owner's view; the earlier ride failed for a different reason (see
the next decision).
**The tug of war (`PASS_BLOCK_TUG_OF_WAR`, owner: "blocks are basically a tug of war ... most of the time its a battle
and no clear win/lose moment"; "there still needs to be a degree of freedom won by the defender in order for them to
make a sack").** A pass-rush rep never releases the pair: a won move takes the blocker's hands off for his own reaction
(`handsOffUntil`, the contact carries no grip across it for that beat), a blocker whose man is level with or past him
works back to the spot between the man and the passer, and they part only when they come apart. The defender's degree
of freedom for the sack (`_freedByTheBlock`): the blocker's hands are off, or the blocker is no longer between him and
the passer. And (owner: "are we counting scrambles that end with the QB being tackled behind the LOS as sacks? if not
they should be") a scramble ended behind the line is a sack (`initiative.SCRAMBLE_BEHIND_THE_LINE_IS_A_SACK`), and the NFL
tool counts the play-by-play's own sacks the same way. **Measured** (pass_quick, NFL in brackets): sacks 5.7% (7.0),
pressure 27.6 (35), pressure-to-sack 20.5% (20); protection tool, NFL / sim: pressured 32 / 21%, sacked once pressured
19 / 26%, how the pressure came (in front / past / unblocked) 37-49-13 / 35-61-4, a blocker within 1.5 yd of the
pressuring rusher 78 / 92%. **Still open:** at pressure the nearest blocker is BEHIND the rusher 65% of the time (NFL 38%;
beside 24 / 42%) -- the recovery does not get him back alongside -- so the last yard still closes at once (within reach
51-66% from +0.3 s, NFL 27-33%; first reach to sack 0.4 s, NFL 1.1); scrambles have all but vanished (0%, NFL 5%);
`test_pocket.testNoBlockHoldsForever` now fails -- a 70 rush never reaches the passer through a 94 line in its window,
which is a question about whether a dominant line breaks down by itself (owner's call).
**Owner, 2026-10-05: "after enough time protection should break down."** And two more measures (`--response`):
**(1) Once the rusher is level with his blocker** (the engine's `_shoulderPast` geometry, PFF-assigned pairs / each sim
blocker's longest-held man): the NFL blocker stays beside him 91/66/49% (edge) and 96/77/59% (inside) of the time 0.2 /
0.4 / 0.6 s later, going his way at about two thirds of his speed and giving ground toward the passer at 1.5 (edge) / 1.1
(inside) yd/s. The sim's edge is close (beside 89/59/23%); its INSIDE blocker is standing at the moment he is beaten
(-0.1 yd/s toward the passer, NFL +1.1) and falls behind (87/62/33%). Running with his man on his hip, and opening his
hips to do it, were both tried and measured inert -- reverted. The cause is earlier: the sim's interior does not give
ground during the rep at all (guards and centre 2.3-2.9 deep at 3.0 s, NFL 4.1-4.7), the anchor of `PASS_BLOCK_ANCHORS`.
**(2) How a block wears** (`survivalReport`): of the blocks still holding at the start of each second after first
contact, the share where the rusher gets level within it -- NFL edge 19 / 21 / 32 / 36%, inside 12 / 17 / 25 / 32%: a
block gets HARDER to hold the longer it lasts. Sim edge 6 / 25 / 11 / 9%, inside 6 / 34 / 31 / 19%: a spike in the second
second and then the opposite -- a block that has lasted two seconds gets harder to beat, which is why a dominant line
never breaks down. Both are the next behaviour questions: the interior's retreat, and what wears a block.
**The interior giving ground (`PASS_BLOCK_GIVES_GROUND_TO_THE_RING`, built, OFF; owner: "try the interior giving
ground. although I thought we had already modeled that").** It was modeled -- before contact. The pocket ring sets each
blocker about 4.5 yards from the passer, but once he has his hands on his man `PASS_BLOCK_ANCHORS` switches it off and he
holds the spot where he met him (the fix for an engaged centre backing up past his own quarterback). The NFL lineman keeps
his DISTANCE to the passer while engaged (4.2-4.7 yards all dropback). Built: engaged and farther from the passer than the
ring, he gives ground to where his man's line to the passer crosses it, never closer. Measured: guards 2.9 -> 3.6 deep at
3.0 s (NFL 4.7), centre 2.3 -> 3.5 (4.1), the inside blocker retreating at +0.5 yd/s when his man gets level (was -0.1,
NFL +1.1) -- but the pocket closed on the passer (centre 3.9 yards from him at 3.0 s, NFL 4.7) and sacks went 5.7 ->
10.3% (pressure-to-sack 20.5 -> 31.6%). **Why: the NFL line gives ground BECAUSE the passer keeps going back** -- he is 4.7
yards deep at 0.5 s, 6.4 at 1.5 s, 8.3 at 3.0 s; the sim's stops at his called drop (about 7, and 6.0 at the end of the
dropback against the NFL's 7.4), so a ring centred on him closes on him. Off until the passer's depth is modeled with it.
**The passer's drop, measured** (`tools/nfl_reference/bdb_qbdrift.py`, BDB 2023 traditional dropbacks without play
action, 4,741 from the gun / 231 under centre; owner: "yes measure the QB's drift"). From the gun the NFL passer RETREATS
STEADILY: 4.6 yards deep at the snap, 5.5 at 1.0 s, 6.6 at 1.5 s, 7.6 at 2.0 s, 8.1 at 2.5 s; once he has dropped he
sets at a median 2.1 s, 7.7 yards deep (p25 7.0, p75 8.4), and throws a median 0.5 s later having moved no deeper and 0.2
yards sideways (0.4 under pressure, when he steps UP slightly rather than drifting back). His depth AT THE THROW grows with
when the throw comes -- 6.3 / 7.2 / 7.8 / 7.9 yards for throws at 1.5-2.0 / 2.0-2.5 / 2.5-3.0 / 3.0-4.0 s -- and almost
nothing is thrown before 1.5 s (30 of 4,741). The sim's is the called depths: 6.0 yards at 0.5 s and flat, 7.0 from
2.5 s; at the throw 6.0 / 6.0 / 6.0 / 7.0 / 7.0 by the same windows; 17% thrown before 1.5 s (190 of 1,109); and after his
set he slides 1.2 yards sideways (2.4 under pressure) against the NFL's 0.2 (0.4).
**The retreat and the set, built, both OFF (owner: "yes try 1 and 2").** (1) `QB_DROP_TIMED`: a drop takes the same time
from the gun as from under centre -- (D - 1.4) / 3.0 s for a called D -- and from the gun he spends it backing away from
the catch at 1.9 yd/s (the measured paces), at that pace: 5.6/6.9/8.1/9.4 yards for 3/5/7/9. His depth over time came
close (6.8 / 7.3 / 7.5 at 1.5 / 2.0 / 2.5 s, NFL 6.6 / 7.6 / 8.1) but sacks went to 19.6% and pressure to 50%: **his
decisions run on a clock from his SET** (`held`: the read, `PASSER_AWAY_MIN_HELD` before a throwaway), which the sprint to
depth started at ~0.3 s; set at ~2 s, he cannot even throw it away until ~3.2 s. The NFL passer reads during his drop and
is ready as he hits his set. (2) `POCKET_STEP_IS_A_BODY`: a pocket move is one body's width, not a 1.5-yard slide --
sideways after the set 1.2 -> 0.6 yd (NFL 0.2), pressured 2.4 -> 1.9 (0.4) -- but sacks 5.7 -> 9.1%: **the sim's big
slides were hiding the free last yard** (the NFL passer barely moves because the rusher does not get the last yard on
him). **These move together**: the decision clock off the set (he reads during the drop), the retreat, the line giving
ground to the ring (`PASS_BLOCK_GIVES_GROUND_TO_THE_RING`), the small step -- and the last yard, which is still open.

### The pass play, audited (2026-10-05) -- `docs/PASS_PLAY_AUDIT.md`
Owner: *"I feel like we're starting to chase our tail again. maybe this points to a more fundamental issue"* -- *"yes do
the audit"*. Every pass-play rule for the blocker, rusher and passer, with what it does, the symptom it was added for,
what it compensates for and its grounding: `docs/PASS_PLAY_AUDIT.md` (the review copy: diagnosis, merged compensation
chains, defects, what a one-principle-per-player rebuild replaces and keeps, questions) and the full inventories in
`docs/audit/PASS_AUDIT_{BLOCKER,RUSHER,QUARTERBACK}.md`. **No pass-play engine change until the owner has reviewed it.**
Owner, 2026-10-06: *"fix the plain defects first, then rebuild the dropback as a whole. NFL reference is a check that
we're in the ballpark. the eye test should determine if its right."* The rebuild's plan: `docs/DROPBACK_REBUILD.md`.

**The plain defects, fixed (2026-10-06).** (1) Every quarterback's `reaction` is his own (`addActor` set it before his
attributes were written). (2) A rusher is one player: a caller passing `attrs` gets that player's attributes, speed,
`(power + agility) / 2` hands (the run game's definition) and reaction, instead of one rating as power, speed and hands
over another man's profile; `realroster_check.buildPass` passes them (no new draws, every seed is the same play).
(3) The get-off is a head start on a down lineman's FIRST decision, not a zero `reaction` for the whole play.
(4) A won move knocks a double-teamer's hands off too (`resolveGroupContact(clock=)`), and `_holdBlocks` does not draw a
pair back while the hands are off. (5) The protection call chooses who goes unblocked when the front outnumbers the line
(it was `zip` order). (6) The race to his man's path is timed with the speed his hips allow going back (`facingTop`).
(7) Dead: `BLOCK_RATING`, the `bar` local in `_read`; stale comments on the strip and the timed drop fixed.
Measured, same seeds: **pass** (3,000 dropbacks) sacks 5.67 -> 6.00%, pressure 27.6 -> 29.1%, pressure-to-sack 20.5 ->
20.6%, completion 69.3 -> 69.1% -- inside the noise -- and sacks by pass rush poor / mid / elite 4.5 / 5.8 / 6.7 ->
4.0 / 5.4 / 8.6%: the rush rating now reaches the field as a whole player. **Run** (3,000 carries, seed 7) ypc 3.54 ->
4.26, stuffs 25.3 -> 23.9%, 20+ 1.7 -> 2.3%: the get-off, the front no longer seeing the field fresh every 0.05 s.
⚠️ **Found by it, for the rebuild:** sacks by QB presence elite 4.9 -> 9.1%. Not the reaction (same plays, flat 0.325 s:
8.4% against 8.8%); **46-48% of elite-presence dropbacks end in a scramble** (mid 17%, poor 8-10%), because the escape is
his agility against a constant, and the whole-player rush now catches him behind the line. ⚠️ `test_pocket.py` goes from
5 failures to 6: `testNoBlockHoldsForever` now passes, `testABeatenBlockerCannotRecoverHim` and
`testAnEvenFrontHoldsButNotForever` now fail. Its fixture is deterministic (no rng) and the get-off alone moves it
(bisected); at HEAD the same matchup sweep was already not monotonic ([3.1, 3.9, 3.6, 5.5, never]), so these clocks
measure decision-cadence aliasing as much as the matchup. The rebuild replaces them with the reference timeline.

### Open
1. **Punt vs FG block tests: built, OFF, owner's call** (`punt.BLOCK_SEES_IT_LATE`, `PUNT_SHARED_BLOCK_TEST`). The
   shared test's principle: until his reaction time has passed a rusher's hands are where he already put them. Measured
   (edge / heavy / all-out punt; FG 32 / 42 / 52; NFL 0.45-1.5 / 3.06 / 2.25; 0.8 / 1.4 / 1.7):
   committed tests 0.05 / 6.15 / 0.85, 0.67 / 0.33 / 1.33; hands straight up until reaction 0.25 / 5.2 / 6.45, 0 / 0 / 0;
   hands on the expected kick until reaction 0.40 / 23.5 / 14.0, 4.3 / 4.7 / 6.0. How far toward the expected kick a man
   reaches before seeing the real one lies between the last two, and choosing it would be choosing a number for a rate.
2. **FG interior depth**: rushers still half a yard in front of the line rather than level, deepest 0.8 against 1.8.
   Balance (bodies, masses, attributes), deferred.
3. **Edge rush rarely blocks a punt** (0.05% under the committed test; NFL 0.45-1.5%).
4. **Not built**: venue wind and
   punts in wind wait for the weather engine.
5. **Owner's additions (2026-10-02), not started.**
   - **Trick plays on the field: flea flicker, reverse.** The counted game calls them (`floosball_game` trick-play
     selection, the sneak-look), but the physical field has none: a light game's trick call runs as a plain run or
     pass (`light_game._CONCEPT_ON_FIELD` maps unknown concepts to an inside run).
   - **More defensive alignments -- STARTED 2026-10-05.** The goal-line and short-yardage fronts are ON again
     (`STACKED_FRONTS`): re-measured on the same 300 carries, goal-line TDs 50.0% -> 39.1%, short-yardage conversions
     52.6% -> 38.9% (but 2.31 -> 4.21 ypc, the stack beaten with one man deep). **The 3-4 is a team's identity** (owner):
     `FRONTS['base34']` -- three down (ends in the C gaps, the nose shaded on the centre), two outside backers standing
     on the line in the D gaps, two inside backers off the ball over the B gaps -- replaces a 3-4 team's base and
     pass-rush fronts (`SCHEME_FRONTS`, `realroster_check.schemeFront`); the situational fronts still apply. Light games
     read `defensiveScheme` (`light_game.defensiveScheme`). **The scheme belongs to the COACH** (owner, 2026-10-05):
     `Coach.defensiveScheme`, persisted as `coaches.defensive_scheme` (model + inline migration + load/save in
     `teamManager`), and a coach with none stored gets a stable one from his name (`floosball_coach.coachScheme`), so
     half the league runs each and nothing is drawn from the generation stream. A team that hires a 3-4 coach becomes a
     3-4 team. Measured, every defense one
     scheme: runs 4.85 ypc / stuffed 20.9% against the 4-3's 4.61 / 25.2% (the 3-4's own front 5.20 / 17.0%, inside runs
     5.43 against 4.88); passing pressure 27.6% / sacks 8.33% / INT 2.35% against 31.8% / 8.97% / 3.23%. A two-gap nose
     head-up on the centre (`TWO_GAP_NOSE`) was tried and is not used (5.20 -> 6.20 ypc). The engine rewards a man
     reading from off the ball over a man on the line, so a front with five on the line plays the run worse. The Film
     Room plays a 3-4 with `run-34` / `sweep-34` / `pass-34`.
     **The 3-4's backers, 2026-10-05 (owner: "yes make those changes").** It was worse on both sides because its
     outside backers were scenery: the right one rushed every snap, the left one covered the tight end every snap, and
     -- the larger fault -- the left one carried a coverage technique and was walked off the line to six yards (one, on
     press) on half the snaps. Four changes: (1) both outside backers set the edge on a run (`THREE_FOUR_EDGE`,
     `EdgeFit`), and one who is not rushing plays his call rather than charging his gap at the snap; (2) the rush varies
     per snap (`THREE_FOUR_VARIABLE_RUSH`, `variableRush`): three down linemen always, the fourth the weak-side
     outside backer half the time, the strong-side one a quarter, an inside backer the rest -- a design input, not a
     fit; whoever drops takes the coverage job nearest him across the field (`rebalanceCoverage`); (3) protection counts
     every man the front puts on its line (`PROTECTION_COUNTS_THE_LINE`) and a blocker whose man drops is free to help
     (`PASS_BLOCK_RELEASES_A_DROPPER`); (4) a front's line man keeps his spot whatever technique he carries
     (`FRONT_LINE_KEEPS_ITS_SPOT`). ⚠️ The protection count is the FRONT'S line, not "on the line with a gap": a 4-3 end
     pressing the tight end stands at a yard with a fit, and counting him moved the 4-3's sacks ~10% -> 11.4%.
     Measured, every defense one scheme: runs 4.65 ypc / stuffed 25.9% against the 4-3's 4.63 / 25.2% (sweeps 3.19
     against 3.64, inside runs 5.41 against 4.98 -- three down linemen against four); passing (3000 dropbacks each)
     sacks 11.80% / pressure 35.2% / INT 2.83% / completion 68.4% against the 4-3's 9.53 / 30.7 / 2.70 / 68.3. By who
     came: the old call (right outside backer) 9.9% sacks, the strong-side backer 13.6%, an inside backer ~16% -- and
     the sacks are mostly the down ends' (34 of 57), freed by protection sliding to the varied man. `test_three_four.py`.
     **Still open:** the 3-4 gives up the inside run (a two-gap nose, `TWO_GAP_NOSE`, was worse).
     **The goal-line stand, 2026-10-05 (owner: "build 1 and 2").** Measured first, the same way on both sides
     (`tools/nfl_reference/bdb2019_goal_line.py`; NFL = 122 runs snapped inside the 3, 2017 weeks 1-6): the outcomes were
     close (TDs 38% / NFL 42%) but the shape was not -- first contact 1.69 s after the handoff (NFL 0.80) at 1.7 yd/s
     (NFL 4.0), 0.1 yards after it on runs that did not score (1.1), piles of 3+ 22% (52%). The back reached the back of
     his own line and shuffled sideways behind it reading daylight that never opened. ⚠️ The line play is NOT the
     difference in general: on all runs the sim's line men reach the line by 1.5 s as the NFL's do (14% / 23% more than
     a yard in); the goal-line front was the outlier, every man blocked one on one (no free man, where the base front's
     unblocked end penetrates 34% of the time). (1) **The back hits it** (`GOAL_LINE_HITS_IT`, `atTheGoalLine`): inside
     the 3 he has no reading pace and after his read drives at the goal line through his hole. (2) **The stacked fronts'
     down linemen charge their gaps** (`GOAL_LINE_GAP_CHARGE`, `Front.gapCharge`, `FieldState.seamAt`): aligned IN the
     gap and splitting the two blockers either side at the snap -- the field goal's seam rush (`_resolveSeams`) on a run.
     Measured (unpaired, 300 carries): TDs 40% (42), stuffed 47% (41), contact 1.25 s (0.80) at 2.3 yd/s (4.0), piles
     3+ 36% (52). Paired, the same carries: goal line against the stack TD 37.3 -> 35.5% (the back's gain and the
     charge's cancel), against eight in the box 50.0 -> 56.4%; short yardage against the stack converted 38.9 -> 35.8%,
     stuffed 51.6 -> 58.4%. The line still rarely gets in (4% more than a yard by 1.5 s, NFL 17%): the seam moves the
     line about 0.4 yd a second, the same balance the field goal rush has. **Still open: the pile** -- offensive players
     pushing it from behind and more defenders joining it; short-yardage handoffs convert 36% against the NFL's ~65-70%.
     **The quarterback sneak** (owner: "lets work on QB sneaks for short yardages"; `QB_SNEAK`, `qbCarriesTheRun`). The
     field always handed to the back, so a called sneak ran as a back's inside run. Now the quarterback carries from the
     snap, under centre (a sneak called from the gun lines up in the I), drives straight at the gap over his centre's hip
     with no read, and the line blocks it as an inside run. ⚠️ A quarterback with the ball read as a pass all over the
     field -- blockers set (`_isRunPlay`), the front keyed the back, the defense's read (`playTell`), he slid before the
     hit (`slideNow`, `_clockMatters`, `steerCarrier`), idle blockers waited (`downfieldWork`) -- and every one of those
     now asks `qbCarriesTheRun`. Light games play called sneaks on the field and credit the quarterback. NFL reference
     `bdb2019_sneak.py`: only 10 true sneaks in the 2017 sample (90% made it, 2.2 yards, 1.7 after contact; published
     rate ~85%). Sim, 300 sneaks with 1-2 to go: made it 58%, nothing 29%, 0.9 yards after contact, piles 3+ 46% --
     above the sim's own short-yardage handoffs (36%), as it should be, and low for the same reason: nobody moves the
     pile. Film Room kinds `goalline` and `sneak`. `test_goal_line_and_sneak.py`.
     **The push, 2026-10-05 (owner: "ok lets work on the push").** Nobody on offense could move a pile: a held
     carrier's legs fought the tacklers alone, and a back who ran into his own lineman's back stopped there (a body
     transmits no push, by design). Three pieces and a whistle rule, one law -- a man pressing into a teammate's back
     puts his legs (`carrierFight`, the carrier's own law) into what that teammate is driving against:
     (1) `PUSH_THE_PILE`: teammates pressing into a held carrier's back add their legs and weight (`_drivePile`,
     `pressingBehind`), and a free teammate within two strides of a wrapped carrier goes to his back (`pushSpot`);
     (2) `PUSH_THROUGH_A_BLOCK`: on a run, a man pressing into the back of a teammate who has hold of a defender drives
     that block (`FieldState._transmitPushes`) -- the sneaking quarterback into his centre, the fullback into his guard;
     (3) `PILE_BLOCKERS_DRIVE`, the one that mattered: **the pile at the line is the line** -- a tackler who wraps the back
     while a blocker still has him was pinned to the carrier, so the blocker's drive went nowhere; it now goes into the
     pile; (4) `PUSHED_PILE_STAYS_ALIVE`: with a teammate pushing, the whistle waits until the pile stops going forward,
     not until it drops under a walk (the walk rule stands for a man being held, Film Room 1127). Instrumented first:
     (1) and (2) alone barely moved anything -- help reached the pile on 74 of 1,048 pile slices, after the 0.35 s
     stall had already whistled it. Measured, NFL in brackets: goal line TDs 50% (42), stuffed 32% (41), contact to
     whistle 0.75 s (1.2) gaining 1.1 yd (1.4), piles 3+ 41% (52); sneaks made it 66% (~85), gained nothing 11% (10),
     1.6 yards after contact (1.7). Paired against the stacked fronts: goal-line TDs 40.9 -> 47.3%, short-yardage
     conversions 35.3 -> 43.2%. All runs 4.23 ypc / stuffed 23.4% and passing YAC 5.59, inside their noise.
     `test_push.py`. **Checked against the data afterwards** (`tools/nfl_reference/bdb2019_pile.py`; owner: "i'd like
     everything we add to be grounded in the data if we can"): the carrier's gain past his contact spot, NFL +1.4 yd at
     the goal line / +2.0 on 3rd-4th and 1-2, sim +1.3 / +0.9 with the push and +0.3 / +0.4 without it -- the push is
     grounded. **A defensive push is NOT built and the data gives no reason to**: in the NFL the carrier slows by the same
     amount whoever joins the pile (-0.67 yd/s after a defender, -0.63 after a team-mate), so tracking cannot say who
     pushes. What it does show: NFL piles move backward more (18% / 14% of contact time, sim 7-9%) and gather about twice
     the bodies (2.65 defenders and 1.29 offense joining a run, sim 1.22 / 0.37) -- open, and whether a carrier is driven
     back by the first hit or later in the pile is the next measure if it is taken up. ⚠️ The tool's "driven back from his
     farthest point" reads 0% in the sim by construction (the ball is spotted at forward progress at the whistle); use the
     backward share of contact time to compare. Owner, 2026-10-05: "the numbers arent exact NFL numbers but it doesnt need
     to be" -- the goal line and the push are done for now. ⚠️ `test_scramble.py`
     (`testHeRollsOutRatherThanRetreats`) fails on the clean commit too. ⚠️ `test_pocket.py` has 5 failures that predate this (red on the clean commit).
6. **Balance** (deferred): skill swings too far; run ypc 6.04 (4.26), pass sacks 9.7% (7.0), INT 2.9% (2.3).
7. **A whole game in the Film Room (owner, 2026-10-04: "something i'd like to look at eventually").** Not started.
   `light_game.py` already plays whole games through the physical resolver; the viewer records single plays
   (`tools/viewer/export.py`'s tape). The catch is size: ~100 plays fill the 16 MB page today, and a game is ~150 plays
   plus kicks -- so the plays ship as supporting files (16 MB each, 64 MB a version) or at a thinned frame rate, with a
   drive-by-drive index and the scoreboard between snaps.
