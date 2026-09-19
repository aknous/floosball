# Initiative engine — handoff

> ⚠️ **WHAT IS LEFT TO BUILD LIVES IN `docs/ENGINE_BUILD_PLAN.md`.** This file records what
> happened and why; that one records what has not happened yet, in the order it should, with the
> measurements that justify each item and the traps already paid for. Start there.

Rewritten at a stop, 2026-09-02. Updated 2026-09-03 (sections 3b, 3d). Branch **`feature/pocket-checkpoints`**, ~100 commits
ahead of `development`. Nothing on `development` or `main`. Working tree clean, all suites
pass.

⚠️ **NOTHING LIVE IS AFFECTED.** The resolver is chosen by `FLOOS_RESOLVER` (default
`legacy`), and `InitiativeResolver.runPlay` delegates to `_legacyRunPlay` regardless. Runs,
kicks and the sneak are still entirely the old engine.

---

## 1. Where it stands

Measured in-engine, 505 fresh-league games, `FLOOS_RESOLVER=initiative`:

| | initiative | legacy | real football |
|---|---|---|---|
| pass yards / team | 260.5 | 193.6 | 240 |
| rush yards / team | 110.1 | 124.7 | 115 |
| first downs | 19.9 | 16.8 | 20 |
| completion % | ~64 | ~61 | 65 |
| interceptions | 1.03 | 0.24 | 0.95 |
| sacks | 2.65 | 2.24 | 2.40 |
| aDOT | 8.2 | 6.0 | 7.8 |
| YAC / catch | 3.77 | 2.94 | 4.70 |
| YAC over 10 yd | 6.8% | — | 13% |
| **passing TD** | **1.39** | **1.06** | **1.60** |
| points / game | 45.9 | 33.3 | 36.0 |

The initiative model is closer to real football on nearly every line. Two are not settled:

⚠️ ~~**PASSING TOUCHDOWNS, ~2.6 against a real 1.6.**~~ **SOLVED, AND IT WAS NEVER A RED-ZONE
PROBLEM.** The resolver was booking the touchdown itself in Group 3, and reaching the end
zone is not scoring: under Contested Scoring the score is PROVISIONAL until the scorer wins
a contest, and the engine books it afterwards. So every banked score was DOUBLE COUNTED and
every stuffed one was a phantom. Now 1.39 a team against a real 1.60 and legacy's 1.06.
⚠️ The red-zone hunt that preceded this found nothing because there was nothing to find:
red-zone completion already runs BELOW the league average (59.3% inside the 10 against ~64%
overall) and long touchdowns are 13.8% of the total against a real 25-30%. The shape was
right the whole time; the counter was lying.

⚠️ **PASSING YARDS, 270 AGAINST A REAL 240 — DOCUMENTED AND CLOSED, NOT A PASSING PROBLEM.**
Split into rate and volume it is not a gap at all:

| per team-game | initiative | legacy | NFL |
|---|---|---|---|
| pass attempts | 35.6 | 40.1 | 35.0 |
| carries | 27.0 | 27.1 | 27.0 |
| yards per attempt | 7.59 | 5.53 | 6.86 |
| yards per carry | 4.36 | 4.55 | 4.26 |
| **yards per play** | **5.30** | 4.53 | **5.48** |
| **plays** | **73.2** | 76.2 | **63.0** |

The play MIX is exact (35.6 attempts, 27.0 carries against 35 and 27) and yards per play is
5.30 against a real 5.48 — the model is slightly CONSERVATIVE per snap. All 43 extra yards
come from running 73.2 plays where football runs 63. At the right play count this arm would
sit at 334 total yards against a real 345.

⚠️ **AND PLAYS-PER-GAME IS PRE-EXISTING AND NOT THIS ENGINE'S TO FIX.** `CLAUDE.md` records
production at 68.5 against a real 63 and says closing it "is a clock/drive-length question,
not a passing-model one". The legacy arm here runs 76.2, so the initiative model is already
an improvement on it. Chasing yardage inside the passing model would mean breaking a
per-play rate that is currently right in order to compensate for a clock that is not.

⚠️ **SCORING, 45.9 — AND THE TARGET IS AN OWNER CALL, NOT A DEFECT.** `CLAUDE.md`'s ~36 is
this project's chosen number; the NFL runs about 43.6. Legacy's 33.3 is below both. Which
one is the target decides how much re-centring is wanted, and that decision is upstream of
any further tuning.

---

## 2. The recurring fault, which is the most useful thing in this document

**Something already decided it, and the new model decided it again by not asking.** Seven
instances, each found by measurement and none by a unit test:

| what | symptom |
|---|---|
| `PASS_PROGRESSIONS` ignored, only its length used | threw long+deep on 29.8% vs prod's 10.5% |
| `getDefensiveScheme`'s blitz never rushed | sacks 2.28% against a real 7% |
| `zoneSeparation` + `field_state.Zone` had no callers | every snap in the league was man coverage |
| `_pairTheLine` tested for `RushPasser` | no run block ever engaged; 1.36 yards a carry |
| `_resolveEngagements` tested for `PassBlock` | run blocks never shed; carry numbers byte-identical across every setting |
| `interceptTime`'s answer discarded for a distance formula | 85% of carries ended on the first tackle for 0.31 yards |
| pursuit list was `(pos, speed)` | a defender's tackling ability was his forty time |

And the sibling fault, **a silent default standing in for an attribute that does not exist**:
`passRush` (every rusher a flat 80), `coverage` (same), `elusiveness` read off a coordinate
tuple (every carrier in the league at 80).

⚠️ **THE RESOLVER READ `.attributes`, NOT `gameAttributes`** — the profile rather than the
deep copy the engine applies league compression, fatigue, morale, disposition and form to.
Every other passing site in `floosball_game.py` reads `gameAttributes`. It is directional:
profile QB accuracy means 76.7 against a compressed 80.7.

**When the harness and the engine disagree, the engine is right.** They disagreed on sacks
(7.17% vs 2.28%), completions (66.3% vs 59.2%) and YAC (4.3 vs 6.9 at the same setting)
— every time it was an adapter fault, never the model.

---

## 3. Next steps, in order

1. **Re-centre the level** once the 36-vs-44 question is settled.
   `field.CARRIER_PATH_EFFICIENCY` is the lever and ⚠️ **it is over-sensitive, which is a
   signal rather than a setting**: 0.55 → 0.70 moves YAC 2.97 → 6.89 and scoring 40.4 →
   58.8. One knob should not carry eighteen points. It compensates for the carrier's
   velocity being modelled as dead straight at full stride forever; the real fix is a
   carrier who is modelled as cutting.
2. **Passing touchdowns / red-zone conversion.** See above.
3. **The run model** (`initiative.resolveRun`, `field_state.assignRunObjectives`). NOW ONE
   MODEL end to end — see 3b for where that landed and 3d for the density question it
   raised. Everything below is the diagnosis as it stood under the two-model split; the
   sampling and binary-input findings still hold, the numbers do not.

   ⚠️ **THE DISTRIBUTION IS TWO SPIKES WITH NOTHING BETWEEN.** Measured over 3,000 carries:
   68% are stopped in the line phase and **88% of those land between 1 and 3 yards**
   (p50 1.9); the other 32% get through and start the open field at **7.15 yards** for a
   p50 of 9.3. Essentially nothing in the league gains 4, 5 or 6 yards, which is most of
   football. Stuffs are 4.5% against a real ~18%; 20+ runs are 0.1% against a real ~2.5%.

   ⚠️ **AND THE OPEN FIELD IS NOT THE PROBLEM.** When a carry reaches `resolveCarrier` it is
   in a BETTER spot than a catch is -- 6.2 free pursuers against 9.0, nearest at 4.1 yards
   against 2.6 -- and gains about 2.6 yards, comparable to a catch's 3.77 over a shorter
   field. The line phase is what swallows the run.

   ⚠️ **THE CAUSE IS SAMPLING, NOT TUNING.** A tick is 0.75s and the back covers four to six
   yards in it, so his position is only ever sampled at the mesh (-2.2), the line (~+2) and
   clear (~+7). Every stopped run is stopped on the mesh-to-line tick -- by the next tick the
   front is behind him -- so a carry is either caught crossing the line or clean away, and
   the handoff at 7 skips the 4-6 band entirely.

   ⚠️ **FOUR THINGS WERE BINARY THAT SHOULD HAVE BEEN GRADED**, all found by asking the
   owner's question -- every player is an actor on the field with a goal and attributes to
   express in pursuing it -- and a frozen pair is a dice roll wearing a position:
   - **A blocked defender could not tackle at all.** `_runContact` skipped engaged men, so a
     lineman either erased a tackler or did nothing. He now tackles at reduced effect,
     scaled by how well he is being handled -- which is where block QUALITY finally reaches
     the run, having previously decided only who was free.
   - **A block could only push along X.** `_driveTheBlocks` moved the pair downfield or
     backfield, never sideways, so a hole could not widen or close. Measured across 2,962
     blocked-throughout ticks, lateral movement was **0.000 yards**. The winner now decides
     the direction: a defender beating his man goes to the BALL, a blocker winning takes him
     where the aiming point says.
   - **`RunBlock.target` was dead code.** `advance` skips engaged actors, so the aiming point
     that drives a man off the hole was computed every snap and never used.
   - **The back ran to a fixed coordinate.** He read the gap once and aimed at `GAPS[gap]`
     forever, so the hole could open in front of him and he would not see it. He now runs to
     daylight continuously, weighted by `instinct` -- which is the owner's point that some
     backs take the assignment and others improvise.
   - **Nothing slowed him down.** His depth at each tick had a standard deviation of 0.02 to
     0.26 yards: every back on every carry was at -2.2, then +1.8, then +7.6. With forward
     progress that deterministic the only thing a carry could vary was WHICH TICK he was
     caught on. Traffic in his lane now costs him stride, using the same `laneClearance` the
     read uses.

   ⚠️ **AND THEY HAD TO BE RE-CENTRED TOGETHER.** Each is individually more correct and the
   aggregate was WORSE -- ypc fell 4.37 -> 2.66 -- because a carry now meets far more contact
   than the break chance was tuned against. `RUN_BREAK_AT_EVEN` 0.42 -> 0.68 restores it.

   | | before | now | real |
   |---|---|---|---|
   | ypc | 4.37 | **4.18** | 4.26 |
   | gains of 4-6 yards | **0.0%** | **13.1%** | ~17% |
   | stuffs | 4.5% | 3.2% | ~18% |
   | 20+ runs | 0.1% | 0.0% | ~2.5% |

   ⚠️ **STILL WRONG: STUFFS AND THE LONG TAIL.** 3.2% against ~18%, and no 20+ runs at all.
   There is also a residual spike at +1 (47%). Both are the same missing thing as before --
   penetration into the backfield before the back arrives, and a clean release into space --
   and neither is a sampling artifact any more.

   ⚠️ **THREE EARLIER FIXES FOR THE SAMPLING WERE ALL WORSE. Do not repeat them:**
   - *Interpolating contact to CLOSEST APPROACH.* It is the deepest point of the pass and can
     fall while the carrier is behind the line: 48% of carries at exactly 0, ypc **1.24**.
   - *Interpolating the through-the-line crossing.* Pins every clean run to the threshold.
   - *Solving FIRST CONTACT properly.* The mathematics is right, but its "already inside
     reach" case fires constantly at the mesh and stops him at his PREVIOUS position:
     stuffs **57%**, p50 **-0.5**.
   The sampling was never the cause; the binary inputs above were.

4. **Kicks** — not started. Its own model.
5. **Group 5 telemetry** — `FLOOS_PLAY_TELEMETRY=/path.jsonl` dumps one row per dropback
   (outcome, coverage call, openness, air, YAC, moves). Off unless set. It is how items 1-3
   were diagnosed; use it before reading code.

---

## 3b. The two movement models are one, for runs — SOLVED, and what it uncovered

⚠️ **DONE.** `field_state.PursueBall` now takes an INTERCEPT ANGLE (`field.interceptPoint`)
instead of running at the carrier's anticipated position, which was the one piece blocking
the unification and the one thing the second model did better. `initiative.resolveRun` is a
single loop from the snap to the whistle calling `field_state.contestCarrier` every tick.
`_runContact`, `_closestApproach` and the whole `RUN_BREAK_*` band are deleted.

⚠️ **`field.resolveCarrier` DOES NOT RETIRE YET.** A completion's yards after the catch still
run through it (`initiative.py:~948`). Porting that too would move a passing model that
measures well onto a run model that does not — do the run numbers first.

⚠️ **THE HANDOFF WAS LOAD-BEARING: IT WAS HIDING TWO FAULTS, ONE EITHER SIDE OF IT.** The
line phase's lenient break chance hid the first; `CARRIER_PATH_EFFICIENCY` hid the second.
Both surfaced the instant one loop owned the carry, and neither is a tuning value:

- **The linebacker was unblocked on 400 of 400 carries and made 60% of every tackle in the
  league.** `LeadBlock` picked the threat nearest the hole — the right question — but each
  blocker picked in dict order, so the receiver split EIGHTEEN YARDS WIDE claimed the backer
  on every snap while the tight end, nine yards nearer, climbed to a corner. `assignLeadBlocks`
  decides it for the unit now. It is the identical fault, and the identical fix, that
  `_pairTheLine` already carries for the front.
- **An honest intercept is too good against a back who is still gathering.** The earliest
  point a linebacker can meet him at the mesh IS the mesh, so he arrived there at full speed:
  contact landed head-on two feet BEHIND the line on 60% of carries, with p25, p50 and p75
  inside a tenth of a yard of each other. A spike that tight is a collision, not a
  distribution. A second-level defender now flows to the ball without crossing the line
  before it does. Stuffs **60.9% → 12.8%**.

**Where the run stands** (`realrun_check.py`, 3,000 real-roster carries):

| | before (two models) | now (one model) | real |
|---|---|---|---|
| ypc | 4.26 | 7.34 | 4.26 |
| stuffs | 4.0% | **12.8%** | ~18% |
| 20+ | 0.1% | 9.1% | ~2.5% |
| 4-6 yard gains | 12.6% | 4.3% | ~17% |

⚠️ **THE MEAN GOT WORSE AND THAT IS NOT A REGRESSION, IT IS THE COMPENSATION LEAVING.** The
old 4.26 was held up by `CARRIER_PATH_EFFICIENCY` 0.55 — the carrier ran at 55% of his stride
downfield, in a model where he never cut. Stuffs are the number that moved toward football,
and they moved because the linebacker is now accounted for where he stands instead of being
priced into a break chance.

⚠️ **NEITHER REMAINING GAP IS REACHABLE BY A KNOB, AND BOTH SWEEPS ARE WORTH NOT REPEATING:**
- `TACKLE_AT_EVEN` 0.84 → 0.20: stuffs fall 61% → 16% and twenty-plus runs rise 9% → **64%**,
  with **p50 at 75 yards** — the whole league scores. The 4-6 band never exceeds 3.2% at any
  setting.
- A carrier stride discount (the `CARRIER_PATH_EFFICIENCY` idea ported here) is a threshold,
  not a gradient: 1.0 → 0.82 takes ypc **7.06 → 0.92** and stuffs **11.6% → 69.5%**. It was
  built, measured and removed rather than shipped at a value that cannot be set. Same
  over-sensitivity the old constant has, same cause.

**Because there is still only ONE EVENT in the model.** ~59% of carries are decided by a
single head-on collision with the one linebacker, now at +0.3 instead of −0.2. Everything
tunable only moves which side of that collision the league falls on, which is why both
sweeps invert the distribution without ever filling its middle.

## 3d. The defense is two men short — and reach, not bodies, is the answer

⚠️ **RAISED BY THE OWNER AND IT MEASURES REAL** (2026-09-03). The field is **10 on 9**:
offense fields qb/rb/wr1/wr2/te plus five nameless linemen, defense fields de/lb/cb1/cb2/s
plus four. Real football is eleven a side and the shortfall is entirely **second level** —
one linebacker and one safety where football has three and two.

⚠️ **NAMED DEFENDERS ARE CAPPED AT FIVE, BY CONSTRUCTION.** `initiative_resolver._DEFENSIVE_SLOT`
is `{cb1←wr1, cb2←wr2, de←te, lb←rb, s←qb}` — the defense IS the other team's offensive
roster, and `_defender()` returns **None** for any slot with no counterpart. The kicker has no
defensive role. So a new defensive body is scenery unless the ROSTER grows, which is the
owner's own observation: they would need a home on offense.

⚠️ **AND THE MAPPING CANNOT STAFF A DEFENSE ANYWAY.** Offenses are receiver-heavy and defenses
are box-heavy, so one-to-one derivation over-produces exactly the group that is already full:

| group | real needs | roster supplies |
|---|---|---|
| CB | 2 | **2 — full** |
| S | 2 | 1 |
| LB | 3 | 1 |
| DL / edge | 4 | 1 |

Corners are the ONLY group the roster fully staffs, which is why the front is already
nameless — the ruling is not just "linemen do not score fantasy points", it is that nothing
else can supply them. A third receiver would add a nickel corner: more of the one group at
strength. **If the roster ever does grow for this, a second BACK buys about six times what a
third receiver does** — measured, a second linebacker takes 10.3% of all run tackles and a
second safety 1.7%.

⚠️ **SO REACH REPLACED BODIES** (owner: *"loosen what is required for a tackle, make it almost
like flag football"*). `CONTEST_RADIUS` 1.2 → **2.6**: nine men covering an eleven-man field
account for more ground. It costs nothing in the metagame, where two extra nameless defenders
took uncredited run tackles from **16.2% to 28.7%** — production that reaches no box score,
no `seasonDefWpa`, no ballot.

| | ypc | stuffs | 20+ | 4-6 | p50 |
|---|---|---|---|---|---|
| 9 men, reach 1.2 | 7.06 | 11.6% | 8.8% | 4.3% | 0.4 |
| 11 men, reach 1.2 | 3.71 | 11.1% | 4.3% | 3.0% | 0.3 |
| 9 men, reach 2.4 | 2.37 | 16.9% | **2.5%** | 5.0% | 0.3 |

⚠️ **REACH IS THE TAILS CONTROL AND ONLY THE TAILS CONTROL.** Across 1.2 → 4.2 it moves stuffs
12.3% → 86.5% and twenty-plus runs 8.8% → 0.1%, landing both on football's numbers at 2.4-2.8
— **while the median sat at 0.3 yards at every single setting.** Bodies and reach do the same
job; neither touches the middle.

## 3e. The missing middle was one collision, and it is smaller but not gone

⚠️ **THE LINEBACKER WAS FREE ON 427 OF 427 TACKLES HE MADE.** 53% of every carry in the league
ended on one collision whose **p10 and p90 were two tenths of a yard apart**. A spike that
tight is a geometry, not a distribution. Three causes, and it needed all three:

- **Tested at the wrong moment.** Lead-block engagement ran at the tick BOUNDARY from inside
  `_pairTheLine`, before anyone had moved — the last site in the file still asking that
  question. Measured over 600 carries: inside the radius at the boundary on **53.4%** of ticks,
  passing inside it during the tick on **79.2%**, and at the decisive tick a mean boundary
  distance of **2.48 yards against a 2.40 radius**. Missing by a tenth of a yard, systematically.
  ⚠️ Moving the test is NOT enough — run before movement it reads the previous tick's segment,
  the same stale answer one turn late, and left him free on 430 of 430. `_engageLeadBlocks` is
  its own pass, after movement.
- **His blocker was aligned somewhere he could not get back from.** Attached at y=-6.0 the
  tight end is nine yards from a backer at (+4.5, +2.0) and a carry is decided 1.5s after the
  snap. ⚠️ **THE OFFENSE HAD ONE ALIGNMENT FOR EVERY PLAY IN FOOTBALL** (owner: *"a formation
  that uses the TE as a lead blocker on up the middle runs"*); he now sets in the backfield and
  leads through the hole.
- ⚠️ **AND `blocking` DID NOT EXIST ON THE FIELD** — see 3f, which is the more important half.

Backer blocked on **46%** of the tackles he makes, against 0 of 427. **ypc 7.34 → 4.54, stuffs
12.8% → 16.2%, 20+ 9.1% → 4.3%, p25 0.3 → 0.9 against a real 1.0, and the median off 0.3 for
the first time, to 1.7.**

⚠️ **STILL SHORT: 4-6 yard gains 6.2% against ~17%, p75 2.2 against 6.0.** The spike is smaller
and has moved downfield; it has not dissolved. That is the next thing.

⚠️ **FOUR NEGATIVES, DO NOT RETRY THEM:**
- **Narrowing the field** so the corners play closer. ypc 7.01 → 5.89 at 55% of full width and
  the 4-6 band got WORSE (4.2% → 1.6%). Corners make 1-4% of tackles; the carry is decided in
  the box, where narrowing changes no geometry.
- **Making the pursuit angle a read** gated on `instinct`, which `field.pursuitAngleQuality`'s
  own docstring proposes. Moved nothing at any floor (1.0 → 0.3) or per-play spread (sd 0 →
  0.45). The angle was never what produced the spike.
- **A carrier stride discount** (porting `CARRIER_PATH_EFFICIENCY` here): 1.0 → 0.82 takes ypc
  **7.06 → 0.92**. A threshold, not a gradient.
- **`TACKLE_AT_EVEN`**: 0.84 → 0.20 takes stuffs 61% → 16% while twenty-plus runs reach **64%**
  with **p50 at 75 yards**. The 4-6 band never exceeds 3.2% at any setting.

## 3f. Mining production — what a coin-flip model can and cannot tell you

⚠️ **IT IS AUTHORITATIVE ABOUT WHAT AND WHO, NEVER ABOUT HOW MUCH** (owner, 2026-09-03: it
"doesn't actually put players on a field and move them, it's just weighted coin flips"). Use
it for design intent — which player has which job, which attribute means what — and never for
a magnitude. Production's "26% of the line contest" is a coefficient fitted inside a gate
cascade with no field in it; in a model where the tight end actually stands somewhere and
blocks somebody, his contribution must FALL OUT of geometry and timing. Dialling it in to
match would import the old model's answer into the model built to replace it.

⚠️ **AND SOME OF ITS ANSWERS MUST BE REFUSED.** `playMakingAbility` is spent in gates 2 and 3
and is deliberately NOT ported: "makes plays" is a fudge standing in for a field, and here
breaking a tackle in space is supposed to emerge from a real carrier beating a real defender.
A coin-flip model NEEDS that attribute; a spatial one borrowing it re-creates what it exists
to remove.

**The sweep.** Production's run resolution consumes `agility`, `power`, `vision`,
`playMakingAbility`, `discipline`, `speed` and `blocking`. The field had all but two — one
ported, one refused. ⚠️ **The pass side has not been swept and should be**, since every one of
these was found by hand and this is the first time anyone looked systematically.

## 3g. `blocking` was a silent default at every layer

⚠️ **RAISED BY THE OWNER** (2026-09-03: *"in the current engine that is in prod, run strength
takes tight end blocking into account, so the tight end is always supposed to be the lead
blocker for the runner"*). It is the standing fault in its purest form: **something already
decided it, and the new model decided it again by not asking.**

`Play.runPlay` takes `blocker = self.offense.rosterDict['te']` **unconditionally on every
carry** (`floosball_game.py:16512`) and feeds his blocking into `linePower` at 0.7 of 2.7 —
**26% of the line-of-scrimmage contest**, which is precisely the moment the initiative run
model was losing. Two consequences:

1. The lead-block formation applies to **every** run. A first pass restricted it to inside gaps
   because the tight end is a kick-out man on the edge — a real football distinction, and not
   the one this sim makes.
2. ⚠️ **THERE WAS NO `blocking` ATTRIBUTE ON THE FIELD AT ALL.** Four separate sites contested a
   block with `(power + agility) / 2`, so every tight end in the league blocked identically.
   Same family as `passRush`, `coverage` and `elusiveness`. They now share one `blockRating`.

⚠️ **IT WAS BROKEN AT EVERY LAYER AND FIXING ONE IS NOT ENOUGH** — the field had no attribute,
`initiative_resolver._fieldAttrs` did not emit one (so a real tight end's rating stopped at the
resolver boundary), and `realrun_check.py` did not pass one, meaning **every run measurement
taken before this was made with a league of identical blockers.**

⚠️ **AND MOVING THE CONTEST ONTO IT SILENTLY BROKE PASS PROTECTION.** `PlayState` expresses
protection as `a.power = a.agility = prot` on the linemen, so the contest stopped seeing it —
the SAME failure recorded in the comment directly above that line, recurring one attribute
later, caught by two suites. Protection writes `blocking` too now. **Any future change to what
a block is made of has to check that line.**

⚠️ **FORCE THE VARIABLE.** Terciles of real tight ends came back NON-MONOTONIC (4.12 / 5.04 /
3.99 ypc) because attributes proxy for one another — the trap `CLAUDE.md` records for coach
`clockManagement` and wins. Forced, 40 against 100 is **3.31 against 4.63**. ⚠️ Stuffs also RISE
with better blocking (13.6% → 17.3%), which reads backwards and is not: blocking the linebacker
moves tackles onto the penetrating line and the deep pursuit, widening the distribution both
ways.

⚠️ **`vision` WAS THE THIRD ONE, AND IT WAS NAMED IN A DOCSTRING OVER CODE THAT IGNORED IT.**
`daylightLane` opens *"VISION IS WHAT HE EXPRESSES HERE"* and read `instinct`. Milder than
`blocking` — vision is `(discipline + instinct + focus) / 3`, so instinct was a third of the
right answer and correlated with the rest — but a docstring naming one attribute over code
reading another is exactly the shape that hides this family. ⚠️ It responds NON-MONOTONICALLY
once forced (sight 0 → 4.53, 0.5 → 4.09, 1.0 → 5.16), which is `daylightLane`'s blend rather
than the attribute, and is unexamined.

## 3h. ⚠️ ONE SEED IS NOT A MEASUREMENT

Across **ten seeds of 3,000 carries** each, `realrun_check.py` has:

| | mean | sd | range |
|---|---|---|---|
| ypc | 4.17 | **0.21** | 3.91 – 4.58 |
| stuffs | 16.3% | 0.90 | 14.7 – 18.5 |
| 4-6 yard | 5.6% | 0.31 | — |

⚠️ **SO A ypc DIFFERENCE UNDER ABOUT 0.4 BETWEEN TWO SINGLE-SEED RUNS IS NOISE**, and several
quoted during this build were exactly that — 4.33, 4.54 and 4.06 were reported as movement and
are one spread of the same number. `CONTEST_RADIUS` was deliberately not re-seated on the back
of them. Average several seeds before believing a mean has moved; `CLAUDE.md` records the same
trap producing a confident +2.09 pts/game for a change that may have done nothing.

⚠️ **HONEST STATE: ypc 4.17 ± 0.21 against a real 4.26 and stuffs 16.3 ± 0.9% against ~18% are
both effectively ON TARGET. The 4-6 yard band at 5.6 ± 0.3% against ~17% is the one gap far
outside the noise, and the only thing left worth chasing.**

## 3i. ⚠️ THE MOVEMENT MODEL COVERS DOUBLE THE CORRECT DISTANCE WHILE ACCELERATING

**This is the biggest open item in the engine and it is NOT fixed. Read this before tuning
anything.** Found 2026-09-03 from the owner's question — *"maybe it's how quickly the runner is
able to move through the line"* — which is exactly what it is.

`Actor.moveToward` computes:

```python
self.currentSpeed = min(self.topSpeed, self.currentSpeed + accel * seconds)
step = self.currentSpeed * seconds                 # the WHOLE tick at the END speed
```

Distance under constant acceleration is `v0*t + 0.5*a*t²`. This is `(v0 + a*t)*t`, i.e.
`v0*t + a*t²` — **the acceleration term counted twice**. At league-average burst
(a = 5.75 yd/s², t = 0.75s) a player starting from rest covers **3.23 yards where physics
gives 1.62. Exactly double.** The SPEED trajectory is correct; only distance is wrong, so
time-to-top-speed (1.39s) is right and nothing looks obviously broken.

⚠️ **IT LANDS HARDEST ON THE RUN**, because `MESH_SPEED_KEPT` (0.35) deliberately puts the back
near a standstill at the handoff — so the tick that decides the carry is the one most
over-counted. Measured, his depth is sampled at **-2.21, +1.87, +8.56, +16.31** against a
defense standing at **1.5 (line), 4.5 (linebacker), 6.0 (corner), 12.0 (safety)**. He clears the
linebacker AND the corner in one step and the safety in the next. **Two of the three levels of
the defense are never a tick he has to survive**, which is the entire cause of the shape below.

⚠️ **AND THAT SHAPE IS THE RUN GAME'S REAL DEFECT.** Over 15,000 carries:

| gain | share |
|---|---|
| loss | 16.3% |
| 0 | 13.6% |
| **1** | **34.0%** |
| **2** | **21.0%** |
| 3 | 2.8% |
| 4 | 4.0% |
| 5-7 | 3.6% |
| 8-14 | 0.8% |
| **15-19** | **0.0%** |
| **20+** | **3.8%** |

A gap at 15-19 with a clump above it is not a tail, it is a **separate event**: **504 of those
575 long carries land at exactly 75 yards**, the length of the drawn field, for a mean gain of
72.1. So a carry is *1-2 yards or a touchdown*.

⚠️ **AND IT MEANS THE ypc IS RIGHT FOR THE WRONG REASON, WHICH FOOLED THIS SESSION.** **66% of
all rushing yards come from 3.8% of carries; excluding them the league averages 1.49 yards a
carry.** The reported 4.17 ± 0.21 against a real 4.26 is the average of a 1.5-yard grind and a
3.4% house-call rate. ⚠️ Do not read the mean as calibration — the same lesson the sack curve
already cost this project ("TUNE AGAINST THE SPREAD, NEVER THE MEAN").

⚠️ **THE ESCAPE IS TOTAL.** On carries reaching 20+, the nearest UNBLOCKED defender sits at 3.83
yards at turn 3 and the gap **grows every single turn thereafter** — 4.45, 4.76, 4.91, 5.11,
5.26, 5.41, 5.61, 5.85 — with all nine defenders free and none closing. Of carries that take
contact and still gain more than two yards, **10% go 20+ and 9% score**: breaking one tackle is
escaping, because the front sits in one plane and a beaten defender is shoved 2.5 yards behind.

### ⚠️ ATTEMPT 2 IS ON `feature/honest-kinematics`, UNFINISHED — read this before a third

**The integration itself is FIXED and PROVEN.** `field_state.advance(v0, accel, top, seconds)`
returns `v0*t + 0.5*a*t**2` with the speed cap taken as part of the integral (reaching top
partway through a step means accelerating for `(top-v0)/accel` of it and cruising for the
rest — clamping and multiplying trades one error for its mirror). Verified against a 1ms
reference integration: **1.000x at every step**, where the old line was 2.00x / 1.23x / 1.00x.
That helper is the piece to keep whatever happens to the rest.

**Two engine bugs were found downstream of it, both real and both fixed on the branch:**

⚠️ **`_fieldRush` DECIDED CONTACT AT THE TICK BOUNDARY.** It asked whether a rusher and a
passer happened to come to rest next to each other, and a rusher covers six yards in a 0.75s
round — so a man who went straight through the passer mid-round was scored as never having
arrived. Measured, that made the radius a knife edge: **sacks 5.19% at 1.7 yards, 6.74% at 1.8,
9.21% at 1.9** — a near-doubling across a fifth of a yard, which is sampling noise wearing a
constant's name. Now uses `closestApproach`, the same swept-path test the lead block already
uses.

⚠️ **AND `test_pocket.timeToPasser` PROBED THE SAME WAY, WHICH INVERTED THE MATCHUP THAT FILE
EXISTS TO PROTECT.** An even front measured **6.75s against 6.00s for a front with a BETTER
line in front of it** — not a constant to tune, a probe asking a different question from the
engine. Fixing the probe removed the inversion outright, and it now reads the live
`ARRIVAL_YARDS` so fixture and constant cannot drift.

**Landed pass rates** at `ARRIVAL_YARDS` 1.65 / `DISRUPT_YARDS` 1.85 / `BLOCK_DECAY_PER_TICK`
11.0: **sack 7.48% (7.0), pressure 36.33% (35), pressure→sack 20.58% (20), YAC 4.62 (4.7)**,
with time-to-first-pressure at a median **3.00s** against a real 2.5-3.0.

⚠️ **SPEC ITEM 3 IS ANSWERED AND THE ANSWER IS NO.** Pressure% is NOT a play-length artifact:
rounds per play measured **6.19 under the old kinematics and 6.12 under the correct ones**, so
the play is the same length and the rusher simply covers less of it. Do not re-measure this.

⚠️ **BUT THE THIRD BAND IS UNREACHABLE, AND NOT BECAUSE OF THE RADII.** Measured directly —
the share of plays where an UNBLOCKED rusher gets within R of the passer:

| R | 1.0 | 1.3 | 1.65 | 2.0 | 2.2 | 2.6 | 3.0 |
|---|---|---|---|---|---|---|---|
| plays | **40.2%** | 43.7% | 47.6% | 52.1% | 54.0% | 68.7% | **100.0%** |

**Forty percent of plays have a free rusher get within one yard, and every play has one within
three.** No pair of radii can carve "never near / near but not home / home" out of that, which
is why `testMostPressureNeverReachesHim` fails at every setting that also lands the rates. The
fix is upstream in PROTECTION, not in a constant. ⚠️ Two sampling rules were tried as a way out
(snapshot for proximity, swept path for contact, on the reasoning that pressure is a STATE and
arrival an EVENT) — it reads well and it fails: a rusher is almost never STANDING beside the
passer, so the snapshot caught nobody the sweep did not and the bands collapsed from the other
side, **13.4% felt against 12.9% reached, a ratio of 1.04**. ⚠️ Arriving must imply disrupting
whatever the sampling; without that the model reported more plays with a rusher getting home
than plays where the passer felt anybody.

**The run improves exactly as predicted, and then needs the deep man.** `MESH_SPEED_KEPT`
0.35 → 0.85 (derivable: the multiplier is "how gathered given how fast he can get going again",
and re-acceleration now covers half the ground, so the old number is twice the penalty it was
tuned to be):

| mesh | ypc | stuffs | 20+ | **4-6 yd** |
|---|---|---|---|---|
| 0.35 | 4.74 | 64.9% | 6.1% | 8.2% |
| 0.60 | 6.52 | 40.2% | 7.7% | 14.0% |
| **0.85** | 8.36 | 28.0% | 9.6% | **16.9%** |
| 1.00 | 9.07 | 26.2% | 10.4% | 19.9% |

⚠️ **THE 4-6 YARD BAND IS FIXED — 5.5% to 16.9% against a real 17%.** That band has been empty
at every setting ever tried, and the cause was always the movement rather than the run model.

⚠️ **`LastLine` IS BUILT AND IS NOT RIGHT YET.** Cushion 14 takes 20+ from 9.6% to 7.3%, but it
**collapses the middle it was supposed to protect** (4-6 yd back to 1.1%) because a safety who
stops cluttering the box gives the carrier full stride through it; at cushion 10 p90 is **75.0**,
i.e. everyone who beats him scores. The interaction is real and unsolved: the deep man is both
the last tackler AND part of the traffic the carrier reads.

### FACING — a player has hips now, and agility finally decides a break

⚠️ **AN ACTOR CARRIED A VELOCITY AND NO ORIENTATION, SO RUNNING BACKWARDS DID NOT EXIST.** A
corner in off coverage glided in reverse at full sprint, a defender who guessed wrong paid an
instantaneous multiplier and was whole again the next step, and **agility could not decide a
route break because there was no hip flip to be slow at** — measured, corner agility 95 / 80 /
65 all gave up an identical 3.87 yards.

**Built**: `Actor.fx/fy`, `facingFactor` (100% forward, **60% lateral, 45% backward**),
`turnRateOf` (a 180° flip takes **0.40s at agility 95 against 0.67s at 65**). Facing caps his
TOP SPEED rather than scaling the step, so acceleration still composes.

⚠️ **IT REPLACES THE INSTANTANEOUS TURN PENALTY RATHER THAN STACKING ON IT.**
`speedKeptThroughTurn` and `secondsLostToTurn` modelled the same physics as a one-off charge;
keeping both charges the same reversal twice. The cost is not a moment — it is every step spent
pointed the wrong way, and it ends when the hips catch up.

⚠️ **AND ON ITS OWN IT SELF-RESOLVED IN ONE TICK, WHICH IS THE HALF THAT MATTERS.** Slaved to
the direction of travel, a defender told to run backwards simply turns round and sprints; the
reversal cost bound for exactly one tick and vanished. Verified at the unit level: the cap does
bind (a reversal tops out at 3.9 = 0.45 × 8.6) and agility does decide recovery (7.1 vs 6.4 on
the next tick) — but nothing held him square.

**So `Objective.facing()` was added.** An objective can request a facing; otherwise hips follow
the feet. `CoverMan` keeps his eyes on his man and **decides when to turn and run** — he holds
his hips while he can afford to, and flips once the receiver is close to outrunning a backpedal.
⚠️ **THAT FLIP IS THE DECISION A DOUBLE MOVE PUNISHES**, and it is the first genuinely two-sided
choice the defence has ever had.

**Result — agility decides a break for the first time:**

| corner agility | separation given up, one tick after the break |
|---|---|
| 95 | **1.09 yd** |
| 80 | 1.15 |
| 65 | **1.21** |

⚠️ **BUT COVERAGE STILL CANNOT BE MEASURED HONESTLY, AND THAT IS NOW THE BLOCKER.** Raw
separation conflates two opposite things: a corner sitting at exactly `MAN_CUSHION_YARDS` is
covering *correctly*, and reads identically to one beaten by the same distance. Every reaction
measurement in this file has been distorted by it — the instinct row above still comes out
inverted (1.50 / 1.15 / 1.15) purely because 1.50 IS the cushion. **Build a real coverage metric
before another reaction pass**: signed depth relative to the ball's approach, or openness at the
catch point, never `hypot`.

### `CoverMan` IS BUILT — AND IT FOUND WHY COVERAGE COULD NEVER BE BEATEN

Man coverage is now a real objective (`CoverMan`) with state, per `docs/ACTOR_MODEL.md`,
replacing the `a.assignment` string plus fallback branch. **The mechanism**: the cushion rides
his MAN'S LINE OF TRAVEL rather than pointing at the end zone, so a receiver running away puts
the defender's aiming point downfield exactly as before — and a receiver who **breaks back flips
it**, forcing a physical reverse that `moveToward` charges a turn for. `heading` is his memory:
a receiver who has stopped tells him nothing, so he keeps playing the last direction he read.

⚠️ **AND IT STILL MEASURES DEAD, BECAUSE NO ROUTE IN THIS ENGINE EVER REVERSES.** `RunRoute`
maps a `'back'` break to **lateral 0.0 and post-break carry 0.0** — so `comeback`, `curl`,
`hitch` and `screen`, four routes whose entire identity is coming back to the ball, are all
implemented as *run to the break point and stop*. Traced over six ticks on a comeback, the
receiver goes 1.1 → 4.3 → 9.8 → 16.3 → 17.0 → 17.0 and the corner's `heading` never leaves
`(1.0, 0.0)`.

⚠️ **SO THE COVERAGE PROBLEM WAS NEVER IN THE COVERAGE.** A defender cannot be beaten by a break
that does not happen, and no reaction model, cushion or leverage rule can produce separation
against a receiver who merely decelerates. Three separate attempts at the reaction mechanism
have now measured flat against this, and this is why.

⚠️ **THE OLD MODEL HID IT BEHIND A CONSTANT.** `coverage.py` carries a hand-tuned
`BREAK_SEPARATION` — the file's own comment says it "stands in for" the turn cost — so the
separation a break should have created was supplied as a number rather than earned on the
field, and nothing downstream ever noticed the route was not moving.

**Next, in order**: give `'back'` a real reversal in `RunRoute` (a comeback runs THROUGH the
break point and returns toward the passer), re-measure `CoverMan` against it, then retire
`BREAK_SEPARATION` once the geometry produces it.

⚠️ **Measurement note**: raw distance is the WRONG metric for coverage — a corner 1.5 yards
DEEPER than his man is textbook, and reads identically to one 1.5 yards beaten. Measure signed
depth (`cb.x - wr.x`) or openness at the catch point, never `hypot`. A first pass reported
reaction as INVERTED on this mistake alone.

### STEP 1 OF DROPPING THE TURN MODEL: reaction is a decision clock, not a bolt-on

⚠️ **TWO CLOCKS WERE RUNNING IN ONE ENGINE AND NEITHER WAS CHOSEN.** Reaction existed ONLY for a
defender in man coverage, as a split between an anticipated move and a corrective "late read"
bolted on after everyone had moved — while a zone defender, a pass rusher, a blocker and the
BALL CARRIER all re-read the field perfectly every slice. Sub-stepping had quietly made
objective decisions continuous for everybody except the one role that was penalised for having
reflexes.

**Now**: `Actor.sinceDecision` / `Actor.heldTarget`. Every player re-decides when
`sinceDecision >= reaction` and runs at a **stale point** in between. That is what reaction time
is — not a discount on speed, but how old your picture was when you committed to it.
`REACTION_FAST` **0.16 → 0.20**, `REACTION_SLOW` **0.32 → 0.45** (a choice reaction, not a simple
one), giving 0.25s of staleness at instinct 100 against 0.50s at 60.

⚠️ **IT IMMEDIATELY EXPOSED TWO REAL BUGS THE LATE READ HAD BEEN HIDING.**

1. ⚠️ **A RECEIVER WHO HAD STOPPED WAS ANTICIPATED AS RUNNING AT FULL SPEED.** The man-coverage
   target fell back to `yardsPerRound(mark.speed)` whenever measured velocity was ~0 — true at
   the snap, and equally true the instant he sits down on a comeback. Measured: the corner's
   aiming point sat **4.4 yards past a stationary receiver** and he sailed straight by. The late
   read happened to drag him back, so it never surfaced.
2. ⚠️ **`vx`/`vy` ARE A DISPLACEMENT PER STEP, NOT A VELOCITY, AND ANTICIPATION USED THEM.** So
   the prediction shrank with the sampling rate — at six slices a defender anticipated a SIXTH
   as far as at one, silently, with no constant changed. `Actor.vxs`/`vys` are the per-second
   pair; anything predicting forward must use them, and everything recovering a previous
   position (`a.x - a.vx`) must not.

⚠️ **AND IT COSTS ANOTHER REBALANCE — the same bill as the kinematics fix, for the same reason.**
Everything downstream was tuned against instant reactions. Measured immediately after, at
`MOVEMENT_SUBSTEPS` 3 with nothing else changed: **sack 7.48% → 1.94%, pressure 36.3% → 11.0%**,
run ypc 4.2 → 7.23 with 25+ at 8.0%. The pass rush is the most sensitive because a rusher
converging on a moving passer is exactly the case a stale target hurts.

⚠️ **COVERAGE NO LONGER RESPONDS TO REACTION AT ALL, AND THAT IS THE REAL OPEN ITEM.** On a
comeback, separation now measures **4.17 yards at instinct 100, 80 and 60 alike**. The old
model's separation came from the late-read SPLIT, not from staleness, so removing it removed the
mechanism. ⚠️ Do not re-add the split — the fix is that a break has to change the defender's
TARGET enough that being late on it costs him, and right now `MAN_CUSHION_YARDS` keeps the aim
point ahead of the receiver whatever he does, so the overrun is the cushion rather than the lag.
That is spec item 4 (coverage and zone), which was already flagged untouched.

**State: `test_field_state` 8 failures, `test_field` 2, `test_initiative` 2.** Substeps left at
**3**, not 6 — the widened reaction still spans 1 slice against 2 there, and moving both at once
lost attribution, which this file has already recorded as a mistake once.

## ⚠️ A SHED DEFENDER RUNS FREE, AND `DRAG_REACH` IS SHORTER THAN A BODY (2026-09-05)

⚠️ **ASKED BY THE OWNER**: *"once a defender becomes disengaged from a blocker, do they have
free run at the runner and aren't impeded or slowed at all?"* Measured, essentially yes:

| | |
|---|---|
| stride a FREE defender keeps | **0.969** |
| free-defender samples with any drag at all | **20.2%** |
| the blocker he just beat, along his path to the ball | median **−0.02 yd** (51% BEHIND him) |
| sheds / re-engagements | 1,210 / 920 |

⚠️ **AND THE REASON IS A CONSTANT THAT HAS BECOME INCOHERENT.** `DRAG_REACH` is **1.725 yards**
while `BODY_RADIUS` is 1.1, so **two players are in contact at 2.2 yards and drag has stopped
mattering half a yard before they touch.** The fitter pulled it there because bodies in general
were costing too much (`DRAG_MAX` went 0.45 → 0.171 in the same fit), and it took the "a beaten
lineman is still in the lane" effect out with them. ⚠️ A body must impede you at least until you
are past it; a reach shorter than contact cannot be right at any tuning.

⚠️ **THE OTHER HALF IS DIRECTIONAL AND IS WORKING AS DESIGNED**: half the time the blocker he
just beat is BEHIND him, and drag deliberately only counts bodies ahead (a symmetric push is the
documented deadlock). So even a correct reach only recovers the half of the cases where the
beaten man is still in front.

⚠️ **WHAT NEITHER CAN EXPRESS IS THE REAL GAP: A BEATEN BLOCK IS TOTAL.** `engagedWith = None`
and the lineman is simply gone -- no grabbing, no riding, no hand on him, no half-beaten state.
Real football's beaten lineman still costs the rusher time. ⚠️ Note this is NOT the same as the
block being permanently lost: **920 of 1,210 sheds re-engage**, so the rep resumes. It is the
free WINDOW between them that is unopposed, and that window is where the whole 3.6x blocking
sensitivity below is generated.

**Two candidate fixes, in order of honesty**: give `DRAG_REACH` a floor at `2 * BODY_RADIUS` so a
body impedes until you are past it; and add a *shedding* state between engaged and free, so
beating a man costs him ground rather than deleting him.

## ⚠️ IT IS THE BLOCKING, AND THE SENSITIVITY IS THE DEFECT (2026-09-05)

⚠️ **ASKED BY THE OWNER**: *"does it have something to do with blockers not clearing a hole for
the runner?"* Yes, and more than that -- blocking does not merely open a hole, it **dominates
the entire run game**. Forced across the league's OWN blocking range (the pool spans 76-89,
p50 81), with nothing else changed:

| blocking | ypc | loss % | 3-7 yd | 7+ yd | defenders engaged at the line |
|---|---|---|---|---|---|
| 76 (p10) | **2.30** | 42.5% | 9.8% | 3.2% | 3.77 of 9 |
| 81 (p50) | 4.99 | 28.8% | 13.6% | 6.0% | 4.32 |
| 89 (p90) | **8.23** | 12.9% | 22.5% | 10.5% | 5.39 |

⚠️ **A THIRTEEN-POINT RATING SPREAD SWINGS ypc BY 3.6x.** Real football's best line against its
worst is roughly 4.8 against 3.7 -- about 30%, not 260%. The whole run distribution is a
function of one attribute.

### Where the sensitivity comes from, and where it does NOT

⚠️ **PAIRING IS NOT THE CAUSE, WHICH RULES OUT THE OBVIOUS ANSWER.** `_pairTheLine` is pure
geometry -- within `ENGAGE_RADIUS * 4` and `_canStillBlock` -- with **no rating gate at all**, so
a poor lineman gets in front of his man exactly as reliably as a good one. Whether a block FORMS
is not the problem.

⚠️ **IT IS THE SHED CLOCK, COMPOUNDING.** Measured, a block holds **2.01 ticks at blocking 76,
2.46 at 81 and 3.17 at 89** -- and the outcome of a rep is binary (the defender is neutralised,
or he is free to make the tackle), so a 1.6x difference in duration compounds into a 3.6x
difference in yards. `BLOCK_DECAY_PER_TICK` hands the rusher **11.4 rating points of edge per
tick**, so a rep is decided in two or three beats and small rating gaps resolve hard.

⚠️ **AND DRAG IS NOT THE CAUSE EITHER, WHICH WAS THE FIRST GUESS.** At the line the carrier keeps
**94.6%** of his stride, and what little he loses comes from **his own linemen** (0.952) rather
than from the defence (0.994). He is not being slowed into contact; he is being reached.

⚠️ **MEASURE THIS INSIDE THE LEAGUE'S OWN RANGE.** A first sweep used blocking 40, where nothing
engages at all (1.02 of 9) and 91% of carries lose yards -- a number from outside the population,
which is the trap `CLAUDE.md` already records costing the sack curve a whole tuning pass.

**So the run game's real defect is not a missing band in the histogram; it is that one attribute
resolves too hard.** The lever is the shed model -- decay rate, and whether a beaten rep should
be as total as it currently is.

## THE HOLLOW MIDDLE, DEFINED (2026-09-05)

The one defect that survived corrected kinematics, real speed and acceleration, facing, the
reaction clock, avoidance, drag and two generalising fits. Measured over 2,000 real carries.

**Half the league dies at the line, and the rest is gone.**

| band | model | real |
|---|---|---|
| loss | 28.8% | 11% |
| 0-1 | 21.8% | 9% |
| 1-3 | 28.6% | 25% |
| **3-7** | **13.8%** | **30%** |
| **7-15** | **1.9%** | **18%** |
| 25+ | 5.1% | 4% |

### ⚠️ CORRECTION: IT IS NOT A QUANTISATION. THAT DIAGNOSIS WAS MEASURED AT THE WRONG RATE.

The first pass sampled depth from the `observer` hook, which fires once a ROUND (0.75s), and
read the resulting −3.53 / −1.86 / +0.93 / +5.62 as a sampling gap the carrier jumped across.
⚠️ **The contest does not run per round, it runs per SLICE** (`advance(onStep=...)`, 0.25s), so
that trace was every THIRD sample of the thing being measured. Re-measured at the rate the
contest actually fires, the depth trace is smooth: −4.39, −4.06, −3.53, −2.79, −2.43, −1.92,
−1.20, −0.60, +0.47, +1.85 — steps of 0.3 to 1.4 yards, no gap to jump.

⚠️ **AND THE APPARENT JUMP AT THE END WAS SURVIVORSHIP.** The medians past slice 9 are taken
over a collapsing population (n 135 → 49), so they track the carries that were ALREADY furthest
along. Comparing cross-sectional medians across different survivors is the same error this file
records elsewhere; measure steps WITHIN a carry.

**The honest measurement is the depth at which the carry ended**, and it has no hole in it:

| depth | share |
|---|---|
| −3 | 4.2% |
| −2 | 12.2% |
| **−1** | **34.1%** |
| 0 | 17.9% |
| +1 | 12.4% |
| +2 | 7.1% |
| +3 | 3.5% |
| +4 | 2.8% |
| +5 and beyond | 1.1% |

⚠️ **A SMOOTH DECAY WITH ITS MODE AT MINUS ONE YARD.** There is no bimodality and no missing
band — tackles happen at every depth. The defect is that the whole distribution sits **too far
back**: 68% of carries are over by the line of scrimmage. "Hollow middle" describes the YARDS
histogram truthfully and describes its cause wrongly, and the cause is simply that the front
gets to him too early and too often.

⚠️ **THE SPATIAL FINDING BELOW STANDS** — it was measured independently and is what puts the
front on him: every defender inside 3.4 yards of the line at the moment of decision, and 59.6%
of tackles made by four down linemen.

⚠️ **OPEN, AND FOUND WHILE CORRECTING THIS**: per-slice depth steps reach **p99 +3.20 and a
maximum of +6.28 yards**, against a kinematic ceiling of 2.4 (0.25s at a 9.6 yd/s top speed).
Something displaces the carrier outside `moveToward` — the runner-move bonus is the first
suspect — and whatever it is, it is not bounded by the timestep.

### The original (wrong) framing, kept because the numbers are still useful

| the carry ends on | share | median gain |
|---|---|---|
| turn 2 | 16.6% | −1.53 |
| **turn 3** | **65.0%** | **+0.98** |
| turn 4 | 13.2% | +5.18 |

And the carrier's depth at each turn: **−3.53, −1.86, +0.93, +5.62, +14.71.**

⚠️ **HE IS NEVER AT +2 OR +3 WHEN ANYBODY CAN REACH HIM.** The gap between turn 3 and turn 4 is
**4.7 yards**, so a carry ends at about +1 or at about +5.6, and the band between them is not
rare — it is unreachable. That is the hollow middle, and it is the same tick-quantisation
signature the very first measurement of this engine found, relocated rather than removed.

### The cause is that the defence occupies ONE PLANE

At the moment the carrier is between +0.5 and +2.0 yards — the instant the carry is decided:

| | median depth |
|---|---|
| de | +1.27 |
| **lb** | **+1.48** |
| s | +2.70 |
| cb2 | +2.90 |
| cb1 | +3.35 |

⚠️ **EVERY DEFENDER IS INSIDE 3.4 YARDS OF THE LINE.** The linebacker is level with the ball. The
safety, who ALIGNS AT +12, has come down to +2.70. There is no layer at +5, +8 or +12, so a
carry has exactly two outcomes: contested in that plane, or clean through all nine of them at
once with nothing behind. Nearest unblocked defender at that moment: **1.87 yards**, against a
`CONTEST_RADIUS` of 2.29 — everybody is in range simultaneously, and then nobody is.

⚠️ **AND THE TACKLE CREDITS PROVE IT.** The four anonymous down linemen make **59.6%** of all
tackles in the league; the linebacker makes **5.7%**. Real football is the other way round.

### Why the previous attempts missed

⚠️ **`LastLine` AND THE TWO-SAFETY EXPERIMENTS BOTH TARGETED THE SAFETY**, and the safety is not
the worst offender — the LINEBACKER at +1.48 is. A second level is missing at 4-6 yards, which
is under the safety's cushion and over the front's. Positioning the deepest man cannot fill it.

⚠️ **`PursueBall`'S LINE-OF-SCRIMMAGE RULE IS WHAT PUTS HIM THERE**, and it was correct when it
was written: it stops a linebacker running himself into the backfield, and its docstring records
the measurement that justified it. But "do not cross the line before the ball" resolves to "wait
AT the line", so the rule that stops him over-committing also flattens him into the front.

**The fix is a second-level objective that holds DEPTH rather than a boundary** — fill at 4-6
yards, read, then close — which is what a linebacker does and what no objective in this engine
currently expresses.

### AVOIDANCE — the carrier steers now, and the band that resisted everything moved

⚠️ **HE PICKED A CORRIDOR AND RAN INTO WHATEVER WAS IN IT.** `daylightLane` chose one of five
offsets within ±3.2 yards and aimed twelve yards through it — a LANE, not a MAN.
`steerCarrier` replaces it with context steering: sixteen candidate headings, an **interest**
map (yards downfield, plus the called hole, plus the heading he already has) and a **danger**
map, mask the shut ways and take the most downfield of what survives.

⚠️ **DANGER IS AN INTERCEPT QUESTION, NOT A DISTANCE ONE** — "can he be at my destination when
I arrive" prices his speed and his angle for free, the same insight that fixed `PursueBall`.
Taken as a **max** across defenders, never a sum: summing makes a crowded field uniformly
dangerous and the mask stops discriminating.

**Three wrong shapes, all measured, all worth not repeating:**

1. ⚠️ **AN ABSOLUTE CUTOFF MADE HIM RUN BACKWARDS — 78% losses.** Football is played entirely
   inside somebody's reach, so at the mesh every direction exceeded any fixed danger bar, the
   mask refused all sixteen at once and the fallback took the *least* dangerous, which is away
   from the defence. The mask has to be **relative** — a back reads which way is *worse*, not
   whether a way is *safe*.
2. ⚠️ **THE WHOLE CIRCLE LETS "AVOID EVERYBODY" BE SATISFIED BY FLEEING.** A carrier does not
   flee. `STEER_MIN_FORWARD` restricts him to a forward arc: **the arc is the objective and the
   steering inside it is the not-in-a-straight-line part.** Avoidance chooses *between* ways
   forward; it never chooses not to go.
3. ⚠️ **A MASK ALONE IS BINARY AND THAT IS NOT AVOIDANCE.** Loose enough to let him play,
   nothing is refused, straight ahead always has the most interest, and he runs into people
   exactly as before — measured, lateral travel moved 1.8 → 2.3 yards. `STEER_DANGER_WEIGHT` is
   what makes him prefer the cleaner of two *open* ways, which is the real behaviour: a crease
   two steps left costs 8% of a yard of straight-line progress, because cos(22.5°) = 0.92.

⚠️ **AND IT IS A REAL DIAL, WHICH IS THE PROOF IT WORKS**: at weight 1.6 he evades so well that
ypc runs to **16.41**. The behaviour is present and tunable, not decorative.

**Fitted (11 parameters, `generalises`: train 0.0886 / holdout 0.1305) and applied:**

| band | before steering | after | real |
|---|---|---|---|
| loss | 39.5% | 27.0% | 11% |
| 0-1 | 5.3% | **9.2%** | **9%** |
| 1-3 | 33.3% | 37.6% | 25% |
| 3-7 | 16.2% | 15.9% | 30% |
| **7-15** | **0.7%** | **4.2%** | **18%** |
| 25+ | 4.8% | 5.8% | 4% |

⚠️ **7-15 YARDS MOVED FOR THE FIRST TIME — 0.7% to 4.2%, a six-fold change on the band that
was flat at every setting of every constant ever tried here.** Still a quarter of where it
should be, but it is no longer a hole that nothing touches. Lateral travel went p50 1.8 → 2.6,
p90 3.7 → 4.4 (real is 8.5 / 21.9, highlight-biased high).

⚠️ **THE FITTER WANTED LESS MOMENTUM (0.30 → 0.049) AND A SHORTER HORIZON (1.6s → 0.97s)** —
i.e. a back who re-reads constantly and commits late. Worth a look when drag lands, since drag
should supply some of the smoothing momentum is standing in for.

### ⚠️ SPEED AND ACCELERATION ARE NOW ANCHORED TO REAL TRACKING — AND IT BROKE EVERYTHING

`SPEED_FLOOR_YPS` **7.0 → 6.0**, `SPEED_CEIL_YPS` **9.0 → 10.8**, `BURST_FLOOR_YPSS`
**4.0 → 2.65**, `BURST_CEIL_YPSS` **7.5 → 4.95**. Resulting curves:

| attribute | top speed | acceleration | rest → top |
|---|---|---|---|
| 73 | 7.56 | 3.40 | 2.23s |
| 82 | 8.64 | 3.92 | 2.21s |
| 90 | 9.60 | 4.38 | 2.19s |
| 100 | 10.80 | 4.95 | 2.18s |

League realized spread **7.56-9.60** where it was 7.75-8.40 — 2.04 yards wide against 0.65.
10.8 is the fastest speed in the tracking sample, so attribute 100 is now a real ceiling.

⚠️ **EVERY TUNED CONSTANT IN THE ENGINE WAS FITTED TO THE WRONG PHYSICS, AND THIS PROVES IT.**
Immediately after the change, with nothing else touched: the run went to **ypc 2.00 with 64.2%
losses**, and the pass rush collapsed to **sack 1.35% / pressure 8.74%** from 7.48 / 36.33,
because a rusher who accelerates at a real rate cannot reach the passer under a clock tuned for
a rusher who accelerated at the human 99th percentile. This is not a regression to fix
one-by-one; it is the bill for every constant that was absorbing the error.

⚠️ **THE FITTER RECOVERED IT, WHICH IS THE POINT OF HAVING BUILT IT.** `tools/fit.py run`
took holdout error **0.4456 → 0.1380** and ypc 2.00 → 4.48, and reported **generalises** (train
0.1104 / holdout 0.1530) rather than the overfit verdict it gave on the previous model. So the
break was constants, not physics — which is exactly the question the tool exists to answer, and
it answered it in ten minutes.

⚠️ **BUT READ WHAT IT DID TO `MESH_SPEED_KEPT`: 0.85 → 0.958.** That is the fitter DELETING the
handoff gather — a real football behaviour, and one this file has a whole paragraph justifying —
to compensate for honest acceleration. It is a signal, not an answer: the mesh model and the
acceleration model are now fighting, because a back who takes the ball gathered and
re-accelerates at a real rate cannot reach the line in time under the current geometry. **Do not
treat 0.958 as settled.**

⚠️ **THE STRUCTURAL HOLES DID NOT MOVE**, which is the same verdict from a third direction:
losses **39.5% against a real 11%**, and **7-15 yards at 0.7% against a real 18%**. No constant
reaches them. Applied as provisional so the branch is measurable rather than broken; they will
all move again when avoidance lands.

### ⚠️ THE REAL SPEED PROFILE THROUGH THE LINE — THE BACK IS AT 70%, NOT 88%

43 rush plays from `ngs_highlights`, ball carrier matched from the play description, snap to
whistle, truncated at `tackle` / `touchdown` / `out_of_bounds`:

| where he is | speed | **% of his own top** |
|---|---|---|
| in the backfield | 4.61 | 49% |
| **at the mesh** | 6.04 | **63%** |
| **crossing the line** | 6.84 | **70%** |
| 1-3 past | 6.51 | 68% |
| 3-5 past | 7.61 | 79% |
| 5-10 past | 8.03 | 83% |
| 10-20 | 8.31 | 85% |
| 20+ | 8.88 | 89% |

**This engine puts him at 88% by turn 2 (at the line) and 97% by turn 3.** A real back does not
reach 89% until he is **twenty yards downfield**. ⚠️ **THE ENGINE RUNS THE LINE PHASE AT OPEN-
FIELD SPEED**, which is why the front resolves in a single instant and why the line contest
cannot be made to matter by tuning anything around it.

⚠️ **AND THE BIAS RUNS THE SAFE WAY.** These are highlight plays — median gain **50 yards**,
first contact at a median of **+24.4 yards** — so this sample is backs who got through CLEAN and
accelerated freely. A typical carry would show LOWER speed at the line, not higher, so 70% is a
ceiling on the real answer and the engine's 88% is understated as an error.

⚠️ **PEAK CARRY SPEED IS 9.72 MEAN / 9.99 MEDIAN yd/s** — above `SPEED_CEIL_YPS` (9.0), which is
the engine's hard ceiling for the fastest player who could ever exist. The ball carrier is the
case where that ceiling binds hardest.

**Lateral travel, the "run has one dimension" question:** median **8.5 yards** while still within
5 yards of the line (p90 21.9), against this engine's **maximum ever reached, 7.2 yards over
1,800 carries** (p50 1.8, p90 3.7). ⚠️ Heavily biased — a 50-yard run cuts across the field — so
do NOT take the magnitude. Take the direction: **the median highlight run exceeds the engine's
absolute maximum**, and `DAYLIGHT_LANES` reaching ±3.2 cannot express any of it.

⚠️ **DISTRIBUTIONS FROM THIS SET ARE UNUSABLE AND THE GAIN COLUMN PROVES IT** — median 50 yards
against a real ~4. Use it for KINEMATICS (how fast, how quickly, what shape a trajectory has),
never for RATES (how often anything happens). Every rate in `RUN_TARGET` must keep coming from
published football averages.

### ⚠️ CHECKED AGAINST REAL NFL TRACKING DATA — TWO CONSTANTS ARE WRONG

Source: **`asonty/ngs_highlights`** (Next Gen Stats highlight plays, 2017-19, TSV, all 22 players
at **10Hz** with x, y, speed, orientation and direction). Public on GitHub, no Kaggle account.
1.37 GB total; a 30-play random sample is 79 MB and plenty. ⚠️ **IT IS HIGHLIGHT DATA**, so big
plays are over-represented and every peak below is biased HIGH — which makes both findings
CONSERVATIVE, since the engine is already above them.

**1. THE SPEED SPREAD IS ABOUT SEVEN TIMES TOO NARROW.** Fastest a player was seen going, per
player-play, skill positions and front seven:

| | p10 | p50 | p90 | max |
|---|---|---|---|---|
| real | 4.46 | 6.72 | **9.13** | **10.75** |
| this engine | 7.75 | 8.10 | 8.40 | **9.00** (hard ceiling) |

⚠️ **THE ENGINE'S FASTEST POSSIBLE PLAYER IS SLOWER THAN THE REAL 90TH PERCENTILE**, and its
SLOWEST possible player (`SPEED_FLOOR_YPS` 7.0 at attribute 60) is faster than the real median.
The whole league lives in a 0.65 yd/s band where reality spans 4.67 between p10 and p90. **This
is the measured cause of "nothing ever catches anybody"** (3j: a stern chase closes at 0.14
yd/s) — it is not the pursuit logic, it is that every player runs at the same speed.

**2. ACCELERATION IS ROUGHLY THE REAL p90, APPLIED CONSTANTLY.** Biggest speed gain any player
achieves in a one-second window, over a whole play:

| group | p50 | p90 | max |
|---|---|---|---|
| RB | 4.19 | 5.47 | 6.93 |
| WR | 5.05 | 5.80 | 6.42 |
| DB | 3.80 | 4.87 | 6.12 |
| OL | 2.40 | 3.11 | 4.26 |

`accelerationOf(82, 82)` is **5.93 yd/s², available at every moment of every play** — above a
real back's p90 *best burst of the day*, sustained. And the engine's FLOOR,
`accelerationOf(60,60) = 4.00`, is a real back's **median peak**. ⚠️ This is the measured cause
of the back being at **88% of top speed the moment he hits the hole**, which is the thing that
makes the line resolve in one instant.

⚠️ **BOTH ERRORS PUSH THE SAME WAY: everybody is fast, and everybody is equally fast.** Which is
exactly the league the measurements keep describing — no second level, no stern chase, and a
carry decided entirely by whether the front touched him.

⚠️ **DO NOT SIMPLY WIDEN THE RANGE.** `LEAGUE_COMPRESSION_MEAN` and the parity remap deliberately
narrow the ATTRIBUTE distribution (73-90, not 60-100), so the mapping and the population have to
move together — widening `SPEED_CEIL_YPS` alone just makes the whole league faster. The honest
target is that the league's REALIZED yd/s spread matches the table above, not that the endpoints
of `yardsPerRound` do.

⚠️ **Measurement notes so this is reproducible**: peak-per-play UNDERSTATES capability for anyone
who did not sprint, so read the p90/max rows and not p50; one sample carried a 23.88 yd/s
tracking glitch, so filter absurd values; and measuring acceleration as "any window where speed
rose" is meaningless (it is mostly jogging) — the one-second-gain statistic above is the clean
one.

### ⚠️ THE FIRST AUTOMATED FIT CAME BACK OVERFITTED, AND THAT IS THE ANSWER

`tools/fit.py run` over seven run constants, trained on seeds (7, 23) and scored on (3, 11, 41)
which it never saw:

```
train error 0.0799   holdout error 0.1552   (OVERFITTED -- do not ship)
```

Holdout **worse than the 0.1066 it started from**. The search found a way to trade bands against
each other on its training seeds and none of it generalised. ⚠️ **The holdout is what makes this
a result rather than a disaster** — a hand-sweep would have reported the 0.0799 and shipped it.

⚠️ **AND THE STRUCTURAL HALF DOES NOT DEPEND ON THE NOISE.** Across every setting the optimiser
tried, **15-25 yards stayed at 0.0% against a real 3%**, and 7-15 moved 4.2% → 5.1% against a
real 18%. Those two bands are unreachable from these constants at any value, which is the same
conclusion the timestep sweep reached from the other direction: **the missing mechanism cannot be
tuned into existence.** The fitted values are also two-thirds pointless — four of seven moved
less than 12%, and the two that moved a lot (`DAYLIGHT_DEVIATION_COST` 0.55 → 1.07,
`DRIVE_YARDS_PER_TICK` 1.10 → 1.70) bought a worse holdout.

⚠️ **CAVEAT, HONESTLY**: 150 carries × 2 train seeds is 300 samples per evaluation, which is a
noisy objective, and differential evolution will exploit noise given the chance. Some of the
overfit is under-sampling. Raise `--carries` before drawing conclusions about any *individual*
parameter; the band-level conclusion above stands regardless, since those bands never moved.

**So do not run another fit until the open field has a mechanism.** The fitter is right and the
model is not ready for it — which is precisely what it was built to tell us.

### ⚠️ THE MODEL IS NOT SAMPLING-INVARIANT, AND EXACTLY ONE PART OF IT IS THE REASON

**Do not pick a timestep by looking at the run distribution.** Swept over `MOVEMENT_SUBSTEPS`
with everything else held (1,500 carries an arm, real rosters, `LastLine` off):

| substeps | slice | ypc | loss | 0-1 | 1-3 | 3-7 | 7-15 | 20+ |
|---|---|---|---|---|---|---|---|---|
| 1 | 0.750s | 8.60 | 28.8 | 31.8 | 2.6 | 24.1 | 2.5 | **10.2** |
| 2 | 0.375s | 5.51 | 14.0 | 38.0 | 19.3 | 21.2 | 2.2 | 5.3 |
| 3 | 0.250s | 3.99 | 17.6 | 35.8 | 20.7 | 19.1 | 3.5 | 3.3 |
| 4 | 0.188s | 3.85 | 19.4 | 36.1 | 18.0 | 18.6 | 4.9 | 3.0 |
| 6 | 0.125s | 3.42 | 19.9 | 36.6 | 17.2 | 18.3 | 5.7 | 2.3 |
| 8 | 0.094s | 2.78 | 23.0 | 35.2 | 15.5 | 19.7 | 5.1 | **1.5** |
| *real* | | *4.26* | *11* | *9* | *25* | *30* | *18* | *4.0* |

⚠️ **IT CONVERGES WHERE IT HAS A MECHANISM AND DRIFTS WHERE IT DOES NOT.** Take the twenty-plus
runs out and the rest of the distribution is **stable at 1.5 to 1.8 ypc across every timestep** —
the line play is genuinely sampling-invariant, which is the payoff of the rates-per-round /
geometry-per-slice discipline. The ENTIRE drift is the escape rate: 20+ falls monotonically
10.2% → 1.5% and shows no sign of settling.

⚠️ **AND IT IS NOT THE CONTEST.** Both obvious suspects were measured and cleared. Tackle
attempts per carry FALL with finer slices (2.97 → 2.44 → 2.28), and on the long runs
specifically they do not trend at all (5.54 / 6.41 / 5.21, n=63/22/14). The carrier's mean speed
moves only 7.63 → 7.36 yd/s and `turnDebt` is fully paid off inside every slice, so the
sampling-invariant turn cost is holding.

⚠️ **THE CAUSE IS THAT THE OPEN FIELD HAS NO MECHANISM AT ALL.** With nothing that can catch a
clear carrier (3j: the league's speeds cluster at 79-82, so a stern chase closes at 0.14 yd/s),
whether he escapes is decided entirely by how far he teleports between looks. Coarse sampling
lets him vanish; fine sampling does not; neither is football. **So the timestep is currently
tuning a subsystem that does not exist**, and 3 substeps looks best only because the curve
happens to cross the real number there on its way down.

⚠️ **ORDER: BUILD THE OPEN FIELD FIRST, THEN RE-DERIVE THE TIMESTEP.** Drag, a real second
layer, and pursuit that can actually close. Picking a slice count now is fitting noise, and the
value will move again the moment any of that lands. Left at 3 because it beats 1 on every axis
and this branch is unfinished — **it is not a settled number.**

### The sub-stepping measurement that started this

The corrected run is still QUANTISED, and the holes sit exactly between tick depths. `MOVEMENT_SUBSTEPS`
already exists; turning it up is worth more than everything else left:

| | ypc | loss | 0-1 | 1-3 | 3-7 | 7-15 | 20+ |
|---|---|---|---|---|---|---|---|
| substeps 1 | 8.33 | 28.6 | 31.6 | **2.8** | 24.4 | **2.9** | **9.8** |
| **substeps 3** | **3.99** | 17.5 | 35.9 | **20.6** | 19.1 | 3.6 | **3.2** |
| substeps 6 | 3.26 | 20.1 | 36.4 | 17.8 | 18.1 | 5.5 | 2.2 |
| *real* | *4.26* | *11* | *9* | *25* | *30* | *18* | *4* |

⚠️ **THE HOUSE CALLS LARGELY SOLVE THEMSELVES — 9.8% to 3.2%** — and the 1-3 yard band, empty at
every setting in this engine's history, fills to 20.6% against a real 25. That is not a tuning
win, it is the sampling: a carry was decided by WHICH TURN the back was contacted on, so the
outcome distribution could only ever hold the few depths a turn boundary lands on.

⚠️ **`LastLine` IS PROBABLY NOT NEEDED AT 3 SLICES** and should be re-evaluated before more work
goes into its cushion — the measurement above has it disabled (cushion 99) and 20+ still lands
at 3.2% against a real 4.0.

**Two residual shapes after sub-stepping**, both worth naming so the next session does not chase
the tail again: **0-1 yards is 35.9% against a real 9%** (the front is a flat wall at `x = +1.0`
and the whole line contest resolves in one instant), and **7-15 yards is 3.6% against 18%** —
still nothing meets a carrier who is through the front but not yet gone.

**Where it stands: `test_field_state` 5 failures, `test_initiative` 2.** Coverage and zone
(spec item 4) are **untouched** — three assertions about separation, off-coverage depth and a
safety leaving an empty zone, plus the two reaction-time and lead-block ones. That is the next
work, and it is genuinely a separate subsystem.

⚠️ **DO NOT MERGE THIS BRANCH TO GET THE KINEMATICS FIX.** The helper is correct and the rest
is a re-tune in progress; landing it half-done puts the engine in a worse place than the honest
bug, which at least has every other constant fitted to it.

### Attempt 1, 2026-09-03, REVERTED — and here is the specification it produced

⚠️ **THE RE-TUNE WAS RUN AND IT IS BIGGER THAN THE RUN GAME.** Everything below is measured;
the next attempt should start from it rather than rediscovering it. **The unit suites are the
specification** — nine failures across three files named four separate subsystems, and each is
a distinct piece of work.

**1. The pass rush — SOLVED, and the fix is derivable rather than fitted.**
`ARRIVAL_YARDS` **1.5 → 1.9**. ⚠️ Re-derived against the engine's OWN body: `BODY_RADIUS` is
1.1, so two players are in contact when their centres are within ~2.2 yards — **1.5 was tighter
than the model's own notion of a body**, and it only ever worked because everyone overshot into
it. ⚠️ `POCKET_FLOOR` is NOT the lever (it saturates below 2.2, no effect) and neither is
`SHED_ADVANTAGE` (18 buys sacks by making everything a pressure: 63.9%). With 1.9 the rates
land: **sack 7.17% / pressure 34.6% / pressure-to-sack 20.7% / YAC 4.75**, all on target and
YAC better than the 4.85 before.

**2. The pocket clock — SOLVED SEPARATELY.** `BLOCK_DECAY_PER_TICK` **7.0 → 13.0** restores
`test_pocket`'s even-front clock to **5.25s** (spec 3.0-6.0); at 7.0 it runs to **9.0s** because
a shedding rusher covers half the ground he used to. ⚠️ **IT DOES NOT RESTORE SACKS ON ITS OWN**
— at decay 13 with the old radius, sacks are still 3.58% and pressure-to-sack 6.8%. The clock
and the arrival radius are independent and both are needed.

**3. ⚠️ PRESSURE % IS UNRESOLVED AND MAY BE A PLAY-LENGTH ARTIFACT.** Holding the design's
`DISRUPT_YARDS` at 2.4 leaves pressure at **45-50% against a real 35%**. Setting it equal to
`ARRIVAL_YARDS` fixes the rate but **breaks `testMostPressureNeverReachesHim`**, which asserts
disruption and arrival are distinct events — that test is the design intent and must not be
overridden. `pressure` counts PLAYS where anyone came within the radius at any round, so slower
movement may simply mean more rounds per play. **Measure rounds-per-play before touching the
radius.**

**4. Man coverage and zone discipline — NOT STARTED.** `test_field_state` fails on three
separate assertions: a faster receiver stops buying separation (1.91 vs 1.99), off coverage
gives up 4.38 yards against a 3.0 bar, and the safety abandons his zone with nobody in it. All
three are movement-distance consequences and none was touched.

**5. The run — needs a structural change, not a constant.** With honest kinematics the back is
finally sampled at all three levels of the defense (-3.02, -0.46, +5.10, +12.39) and the
distribution genuinely improves — the 1-2 yard spike halves (48% → 31%) and the 3-9 band nearly
triples (11% → 30%). ⚠️ But **losses plateau at 25-27% against a real 11% at EVERY combination
of `CONTEST_RADIUS` (1.1-3.4) and `MESH_SPEED_KEPT` (0.35-1.0)** — that floor is the front
penetrating, and neither lever reaches it. ⚠️ `MESH_SPEED_KEPT` **0.35 → 0.85** is nonetheless
required and is derivable: the multiplier is not "how gathered is he" but "how gathered given
how fast he can get going again", and re-acceleration now covers half the ground, so the old
number is twice the penalty it was tuned to be. At 0.35 the back cannot reach the line at all
(losses 63.5%).

**6. ⚠️ AND THE DEEP SAFETY IS THE PIECE THAT ONLY WORKS ONCE KINEMATICS ARE HONEST.** A
`LastLine` objective (pursue, but never surrender depth until the ball comes to your cushion)
measured **byte-identical to no change under the old movement** — everyone overshot regardless.
With correct kinematics it is what **creates the 10-19 yard band, which had been empty at every
setting ever tried**: 0.3% → **8.1%** at a 10-yard cushion, against a real ~9%. Two deep
safeties take house calls 8.89% → **4.76%** and the non-explosive average to **3.58** against a
real ~3.9. ⚠️ House calls still do not reach 0.15%, because one deep defender cannot cover a
53-yard field — **which is the density question in 3d, now with a mechanism rather than a
hunch.**

⚠️ **DO IT IN THIS ORDER**: pass rush radius → pocket clock → rounds-per-play (to settle
pressure%) → coverage and zone → run constants → `LastLine` → the density decision. Landing the
run first was tried and is wasted work: its constants move again once the pocket and coverage
are re-derived.

## 3j. The secondary collapses the line — there is no second layer

⚠️ **ASKED BY THE OWNER** (2026-09-03: *"are they collapsing the line or are they providing a
second layer of cover?"*). Measured: **they collapse it, totally.** Depth past the line of
scrimmage, and how often each is still IN FRONT of the ball:

| | tick 1 | tick 2 | tick 3 | tick 4 |
|---|---|---|---|---|
| lb (aligns +4.5) | +1.3 (100%) | +0.8 (0%) | +0.8 (0%) | +3.6 (0%) |
| s (aligns +12.0) | +8.8 (100%) | **+3.4 (99%)** | +4.6 (**0%**) | +9.4 (0%) |
| cb1 (aligns +6.0) | +5.1 (100%) | +4.5 (99%) | +7.5 (23%) | +12.2 (0%) |
| cb2 (aligns +6.0) | +4.7 (100%) | +3.7 (98%) | +7.0 (28%) | +12.3 (0%) |

The safety comes down **8.6 yards in 1.5 seconds**, and by tick 3 **every defender in the
secondary is behind the ball carrier.** There is nothing between a clean back and the end zone,
which is why 504 of 575 long runs land at exactly 75 yards.

⚠️ **IT IS THE STAMPEDE `FillGap` ALREADY FIXED, LEFT IN PLACE FOR THE SECONDARY.** That
docstring records *"giving every defender `PursueBall` on a run sends all nine at the carrier's
current spot... which is a stampede, not a front"* and solved it for the down linemen. The line
directly under it says *"a corner eighteen yards wide and a safety twelve deep are not gap
players; they pursue"* — true, but **`pursue` is implemented as `converge on the ball now`**,
which for a deep defender is the same mistake one layer back.

⚠️ **A SECOND LAYER FILLS THE MIDDLE AND THAT IS THE BIGGEST MOVE MEASURED ON IT.** Two safeties
split wide with real deep-half responsibility (an 8-yard cushion off the ball):

| | 3-9 yd | 10-19 yd | ypc excl. 20+ | house calls |
|---|---|---|---|---|
| today (1 safety, crashes) | 11.1% | 0.5% | 1.50 | 3.35% |
| 2 safeties, both crash | 19.8% | 0.3% | 1.46 | 3.40% |
| 2 safeties, deep half | **30.4%** | 0.4% | **2.23** | 4.07% |

⚠️ **BUT IT DOES NOT TOUCH THE HOUSE CALLS, AND THE REASON IS ARITHMETIC.** `yardsPerRound` is a
correct curve (7.0 yd/s at rating 60, 9.0 at 100) but **the league clusters at 79-82**: RB 8.09
yd/s, safety 8.04, corner 7.97. A stern chase therefore closes at about **0.1 yd/s — a 1.2%
differential** — so a defender four yards behind needs forty seconds. **Angles are the only
currency in this model**, a collapsed defense has none, and a back who beats the last man is
gone by arithmetic rather than by anything the pursuit does wrong.

⚠️ **POSITIONING ALONE IS INERT — three variants came back BYTE-IDENTICAL** to today ("safety
never trails", "safety holds depth", "whole secondary never trails"), because `PursueBall`'s
intercept point is already ahead of the carrier, so a floor at the ball never binds. Only a real
CUSHION changes anything, and only in the middle of the distribution.

⚠️ **10-19 YARDS STAYS EMPTY AT EVERY SETTING** (0.3-0.5%). "Caught in space after a long gain"
does not exist in this model at all. That, not the house calls, is the sharpest remaining hole.

⚠️ **NOT COMMITTED.** The deep-half change is a real candidate but it interacts with the
kinematics re-tune in 3i — landing it piecemeal against constants fitted for the old movement
is the mistake this session already made once.

## 3k. Sub-stepping — the dial is BUILT, and here is what turning it up needs

⚠️ **THE MODEL SAMPLES ITSELF THREE TIMES COARSER THAN ITS OWN REACTION TIME.** A tick is 0.75s;
`REACTION_SECONDS` says a defender reads in 0.22. A player at full stride covers 6.0 yards in a
tick against defensive levels at 1.5 / 4.5 / 6.0 / 12.0 — he crosses two of them between
samples. `field_state.MOVEMENT_SUBSTEPS` splits the round: at **3** the step is 0.25s and he
moves 2.0 yards. Derived from the file's own constants, not fitted.

⚠️ **IT IS THE SAME DESTINATION AS THE KINEMATICS FIX, WITH A DIAL ON IT.** `moveToward` runs a
slice at its END speed, so the error is `a*t²*(n+1)/2n` — **2.00x at n=1, 1.33x at n=3, 1.25x at
n=4**, converging on correct. Fixing the formula outright is one 2x step that re-bases every
distance constant simultaneously (see 3i). **Prefer the dial.**

**Default is 1 and byte-identical.** Verified on both models against the committed baseline.

### The settings that land the PASS at three slices — measured, just not enabled

| constant | now | at n=3 |
|---|---|---|
| `MOVEMENT_SUBSTEPS` | 1 | **3** |
| `initiative.ARRIVAL_YARDS` | 1.5 | **1.3** |
| `initiative.DISRUPT_YARDS` | 2.4 | **1.6** |
| `BLOCK_DECAY_PER_TICK` | 7.0 | **13.0** |
| `CONTEST_RADIUS` | 2.6 | 2.4 |
| `MESH_SPEED_KEPT` | 0.35 | 0.55 |

Gives **sack 6.88% / pressure 34.4% / pressure-to-sack 20.0%** (targets 7.0 / 35.0 / 20.0) with
the pocket clock at **4.5s** (spec 3.0-6.0), and run ypc 4.15 with the 3-9 yard band **doubled,
10.7% → 21.9%**. ⚠️ `ARRIVAL_YARDS` goes DOWN, which is the tell that this route is right:
sampled at the reaction time a rusher is genuinely tracked into contact, so the radius can be
tighter and still convert — where the discontinuous fix needed it LARGER (1.9) to paper over the
coarseness, and could only hit the rates by collapsing arrival onto disruption.

### ⚠️ WHAT STILL FAILS AT THREE SLICES — and coverage is a REDESIGN, not a re-tune

Two sampling-invariance faults were found and fixed (both identical at one slice, both live):
**the reaction lag was a fraction of a round re-applied per slice**, so a defender's lag shrank
with the sampling rate — 0.07s instead of 0.22s at three slices, which erased the receiver's
advantage on a break; and **a turn's cost was truncated by the timestep**, so a plant costing
more than one slice was only charged one slice, and since a SLOWER man's plant costs MORE (0.36s
at agility 70 against a 0.25s slice) fine sampling forgave exactly the player it should punish.
It is a carried debt now. ⚠️ Scaling the turn cost by the slice is the other wrong answer and was
measured: a comeback turns ONCE, so a third of the price charged once makes the plant free.

⚠️ **COVERAGE STILL FAILS, AND NO CONSTANT FIXES IT.** Swept across every defensible value of the
early/late reaction split at three slices:

| `early` | failing |
|---|---|
| 0.05 — near-continuous read (lag 0.04s) | **2** |
| `REACTION_SECONDS / ROUND_SECONDS` (0.29) | 3 |
| half the slice (0.55) | 4 |
| `REACTION_SECONDS / sliceSeconds` (0.88) | 4 |
| 1.0 — fully lagged | 4 |

**Nothing is green, and the best is a setting that says a defender has no reaction time at all.**
The split is an approximation of a DELAY that only holds while the timestep is much larger than
the reaction time; at 0.25s slices the two are the same size and it stops meaning anything.

⚠️ **THE REAL MODEL IS A DELAYED OBSERVATION** — the defender targets where his man was
`REACTION_SECONDS` ago, read from a short position history. Sampling-invariant by construction,
and it replaces the early/late split entirely. **It is a redesign of coverage's core and needs
re-calibrating at one slice too**, which is why it was not attempted inside a re-tune.

⚠️ **AND ONE SURVIVOR IS NOT A REGRESSION AT ALL.** `testHePlaysAnExpectedVerticalRelease` bars
off-coverage separation at 3.0 after one tick; a corner closing from a standstill covers 2.16
yards honestly where the doubled integration gave him 3.23. **That bar is calibrated to the bug**
and has to be re-derived whichever way the redesign goes. Expect more of these: any assertion
written as an absolute distance-per-tick encodes the old integration.

**Pocket matchup ordering (2)** also still fails — `testTheMatchupIsMonotonic` returns
`[3.0, 4.5, 6.0, 6.75, 9.0]` where sorted order is required, the second-strongest front slower
than the third. Small, but it is an ordering guarantee.

### ⚠️ Structural fixes that came out of it and are LIVE at any setting

- **Pairing is geometry, shedding is a rate** — they were one method. A finer clock let a rusher
  slip his blocker and stay free until the next round: pressure 70.5% at two slices, and **not
  monotonic in the slice count**, which is how you tell a structural fault from a tuning one.
- **A man you just lost is not a man you re-grab this instant.** With pairing per slice a beaten
  blocker got two more chances inside the round, and **the four-man rush stopped reaching the
  passer at all** — 16 rounds, no arrival at any distance — while the sack rate still read 7%
  because it had quietly become blitzes only.
- **Reaching the carrier is an EVENT, not a continuous hazard.** One attempt per encounter.
  ⚠️ Scaling the probability instead is WRONG and was measured: the survival form
  `(1-q)^n = (1-p)` is right for a man in range all round and wrong for one passing through
  once — house calls went 3.2% → 14.7%.
- **`RUN_BLOCK_DECAY_PER_TICK`** — the run keeps its own, for the reason `RUN_SHED_ADVANTAGE`
  already exists. Sharing one rate destroyed the carry (ypc −0.04, 55.6% losses) and re-deriving
  `RUN_SHED_ADVANTAGE` against it **saturated** — still 2.22 at 52.

⚠️ **AND `test_pocket.timeToPasser` MEASURES AT THE TICK BOUNDARY** (`distance(...) < 1.5` after
`advance`), which is the coarse-sampling fault living in the instrument. It happened to agree at
n=1. Anything read from it at a finer setting needs closest-approach first.

## 3l. Decide-do-react — LANDED, and what it cost to find the right shape

⚠️ **THE OWNER'S MODEL IS WHAT THE ENGINE ALREADY DOES** (2026-09-03): every player an actor with
an objective and attributes; plays sliced into ticks; each tick everyone moves and/or acts;
**actions and reactions resolved SEPARATELY — decide, do, then react.** The per-tick order is
`plan targets from a snapshot → everyone moves simultaneously → contact, engagements and
initiative-ordered actions`. Movement is free and simultaneous by design.

⚠️ **AND THE EARLY/LATE SPLIT IS THE DECIDE AND REACT HALVES OF A STEP** — not a hack, which is
what two builds assumed and both were wrong. `early` is the share a man spends committed to what
he planned; the rest he spends on what actually happened. **Where that line falls IS his reaction
time**, which is why making it per-player is the entire change.

**LANDED:**
- **`reactionOf(instinct)`** — 0.16s at 100, 0.32s at 60, 0.24s at the neutral 80 against the old
  flat 0.22. Measured on a comeback: the break gains **+0.75 against a sharp corner, +1.19
  average, +1.67 against a poor one**. `instinct` decided where a defender AIMED and nothing
  about how fast he responded; "he was late" could not happen to one man and not another.
- **Initiative on the contest.** `contestCarrier` looped `field.actors.items()`, so with three
  defenders able to reach the carrier **dict insertion order picked who got the attempt**.
  Ordered by ARRIVAL now (`closestApproach` already returns it), instinct breaking ties.

⚠️ **TWO WRONG SHAPES, BOTH BUILT AND BOTH REVERTED — do not repeat either:**
- **Deleting the split**, on the theory that lag is emergent from a decide-do-react loop. It broke
  man coverage at **EVERY tick length, n=1 through n=4**, one symptom: the defender stranded on a
  break. The late read moves him toward his man's **TRUE current lateral position with no
  anticipation**, after everyone has moved. The decide phase anticipates *because* the react phase
  corrects; remove the correction and the over-anticipation is all that is left.
- **A delayed snapshot per player, on top of the split.** `before` is captured BEFORE anyone
  moves, so the decide phase already reads the current field and all the lag lives in the split.
  A second channel double-charges: every defender became later than he had ever been, **pursuit
  fell apart and house calls went 3.2% to 6.0%** — with every suite still green, which is the
  part worth remembering.

⚠️ **KNOWN SCOPE: MAN COVERAGE ONLY.** The react half is written for a defender with a MAN
assignment, so a zone defender and anyone on an objective (pursuit, the rush) still respond
instantly. That is why a zone fixture cannot tell a sharp safety from a poor one, and it is the
next extension — each needs its own react step before reaction can reach it.

⚠️ **AND SWEEPING CONSTANTS DOES NOT REACH ANY OF THIS.** `ANTICIPATION_SECONDS` (0.34 → 0.05) and
lateral `ANTICIPATION_FRACTION` (0.45 → 0.0) were both swept to zero against the broken build and
neither helps, because what was missing was a PHASE.

## 3m. The defense has no verbs — and the first one

⚠️ **ASKED BY THE OWNER** (2026-09-03: *"what does a corner know how to do?"*). The answer is
three things, and all three are geometry:

| | |
|---|---|
| **man** (`assignment = 'wr1'`) | cushion downfield, anticipate, never surrender depth, correct in the react half |
| **zone** (`assignment = Zone`) | hold the landmark until somebody enters, then play the deepest threat |
| **`PursueBall`** | take an intercept angle on the carrier |

He moves, and events happen around him. ⚠️ **He never ACTS**: the initiative order is `qb`,
`receiver`, `rusher` — **no defensive back appears in it at all**. ⚠️ And he cannot play the
ball: interceptions come from `_COVER_BY_RECEIVER`, a lookup crediting whoever was assigned,
not from anything he does. No jam, no break on the throw, no blitz (`RUSHERS` is front-seven
only), no contain or force on a run, no zone handoff.

**The whole vocabulary is 11 objectives** — offense: `Dropback`, `RunRoute`, `CarryTheBall`,
`PassBlock`, `ProtectPocket`, `RunBlock`, `LeadBlock`; defense: `RushPasser`, `FillGap`,
`DeepHelp`, `PursueBall` — plus a slot string (man) and a `Zone`.

⚠️ **THE GAP BETWEEN WHAT A DEFENDER IS AND WHAT HE CAN DO IS THE WIDEST ON THE FIELD.** He
carries slot, side, velocity, speed, agility, power, tackling, discipline, instinct, creativity,
xFactor, blocking, vision and reaction — and expresses three verbs, none of them an action.

### The jam — BUILT, measured, behind `JAM_ENABLED` (default False)

⚠️ **THE FIELD HAD NEVER KNOWN PRESS FROM OFF.** `align(techniques=)` and
`CORNER_DEPTH_BY_TECHNIQUE` were built and never passed from the live path — the technique
reached `coverage.py`'s separation model and nothing else. Same family as `passRush`, `coverage`,
`blocking` and `vision`. ⚠️ The field was also reading DEFENSIVE attributes off the offense's map;
`align(defAttrs=)` fixes that.

⚠️ **AND THE CURRENCY WAS ALREADY NAMED AND UNUSED**: `field.receiverPosition` takes `jammed`,
documented as "rounds LOST to contact at the line — the currency of the jam", with no caller
ever passing one. Spent as STRIDE here, because on the field a release is physical.

**Measured over a six-tick release:**

| matchup | press | off | press takes |
|---|---|---|---|
| fast WR vs slow CB | 2.50 | 4.52 | **+2.02** |
| even | 0.90 | 1.40 | +0.50 |
| slow WR vs fast CB | 1.50 | 1.24 | **−0.26** |

⚠️ **THAT LAST ROW IS THE POINT.** Press is not strictly better — an elite corner does not need
to reach, and reaching costs him — so it is a CALL rather than a free option. Passing model
untouched: sack 7.07%, pressure 31.2%, completion 70.8%, INT 1.88%, YAC 4.86.

⚠️ **OFF BECAUSE OF FIXTURES, NOT FOOTBALL.** `_run` and `_comeback` both default to
`technique='press'` because it used to set DEPTH and nothing else, so with a real jam the
release dominates what they measure — the break, and whether speed buys separation. They want
re-scoping onto off coverage, where the release is unimpeded and the thing under test is the
thing measured. **That is a deliberate fixture pass; doing it to make a feature go green is how
a suite gets weakened.**

⚠️ **NO LUCK WITHOUT AN RNG** — the contract `_blockRoll` keeps and several fixtures rely on. A
first build rolled module `random` and made every man-coverage test non-reproducible.

### Contain — BUILT, measured, OFF, and the measurement is the finding

⚠️ **THE MODEL HAS NO OUTSIDE RUN TO CONTAIN.** Measured over 1,800 real carries, the ball
carrier's widest point in the entire play:

| p50 | p90 | p99 | max | ever wider than 8 yd |
|---|---|---|---|---|
| 1.8 | 3.7 | 6.7 | **7.2** | **0.0%** |

The corners align at **−18.0 and +16.0**. A force player is therefore ten yards outside the
widest place the ball has ever been, and his leverage can never bind. `DAYLIGHT_LANES` reaches
±3.2 and the widest called gap is ±7.5, so every carry in this league is a north-south
collision at the called hole.

⚠️ **AND SWITCHED ON IT MEASURABLY HURT, WHICH IS THE SAME FACT FROM THE OTHER SIDE.** With no
edge to set, `CONTAIN_LEVERAGE` is just a WORSE PURSUIT ANGLE than the intercept point — he
aims 2.6 yards to the side of a man he was already going to cut off. Over three seeds:

| | ypc | stuffs | 20+ | 4-6 yd |
|---|---|---|---|---|
| off | 4.38 | 16.9% | **4.1%** | 5.5% |
| on | 4.86 | 16.7% | **4.9%** | 5.0% |

It took the only two defenders with any width out of the chase. ⚠️ **`Contain` itself is
correct and pinned** (`SettingTheEdgeIsAJobNobodyHas`, 4 assertions incl. the alignment fact
that keeps it dormant) — it is a job nobody can do yet, not dead code. `CONTAIN_ENABLED=False`.

### ⚠️ THE RUN GAME HAS ONE DIMENSION, AND THAT IS THE REAL BLOCKER

The contain measurement surfaced the thing under 3j. Probing 600 carries by outcome, at the
moment the back first reaches `los+3`:

| | carries reaching los+3 | \|y\| there | nearest defender |
|---|---|---|---|
| 20+ yd | 26 | 1.69 | **3.09** |
| 4-12 yd | 25 | 1.97 | 1.49 |
| under 4 yd | **23 of 548** | 1.83 | 0.82 |

⚠️ **96% OF CARRIES ARE DECIDED AT THE LINE** — only 23 of 548 short runs ever reach three
yards. And the long runs are not bounces: |y| is ~1.7 for every outcome band alike. The back
goes north, gets through or does not, and if he does he owns three yards on the field at a
1.2% speed differential (3j), so nothing ever catches him.

⚠️ **THAT IS WHY THERE IS NO 4-6 YARD BAND AND WHY HALF THE DEFENSE IS SCENERY.** Through the
front or not, with nothing in between; and a corner, a safety and a force player are all
irrelevant to a collision that happens between the tackles every single snap.

⚠️ **THE UNLOCK IS A SECOND RUN CONCEPT, NOT A TUNE.** A sweep or a toss is a different PLAY,
not an emergent bounce — production already carries `RUN_CONCEPTS` (sweep, counter, draw,
sneak) and this model has exactly one run: dive at a gap. Widening `DAYLIGHT_LANES` to make
contain pay would be fitting the CARRIER to justify a DEFENDER, which is the direction this
build has already been burned going.

### Verbs still missing, in rough order of what they would buy

**Break on the throw** (interceptions are a `_COVER_BY_RECEIVER` lookup, not an action), **the
corner blitz**, **zone handoff**. ⚠️ **Contain is done and waiting on the offense** — do not
re-derive it.

## 3c. How to measure it, because the instruments lie in specific ways

- **`realroster_check.py`** (passing) and **`realrun_check.py`** (running) are the rate
  authorities. Run those, not a synthetic harness.
- ⚠️ **`resolveRun({}, {})` GIVES EVERY PLAYER THE DEFAULT 80.** Every run number reported
  before `realrun_check.py` existed was measured that way, and it moves the answer: empty
  rosters give ypc 4.18 with a longest run of 13, real rosters give **4.26** -- football's own
  number -- and a longest of 29. A model that looks like it has no long tail may simply have
  no players in it. Same trap `CLAUDE.md` records for the sack curve.
- ⚠️ **THE OFFLINE HARNESS AND THE ENGINE DISAGREE, AND THE ENGINE IS RIGHT.** They differed
  on sacks (7.17% vs 2.28%), completions (66.3% vs 59.2%) and YAC (4.3 vs 6.9 at one setting).
  Every time it was an adapter fault, never the model. Calibrate against a real run and treat
  the unit suites as a floor.
- **`FLOOS_PLAY_TELEMETRY=/path.jsonl`** dumps one row per dropback -- outcome, coverage call,
  openness, air, YAC, carrier moves, field position. Off unless set. It is how the passing
  diagnoses were made; read it before reading code.
- **`tools/export_resolved.py`** dumps resolved plays as JSON for the viewer, passes AND runs.
  ⚠️ The run observer is handed the FIELD (`observer(field, 'tick')`) where the pass observer
  is handed the STATE, because a carry has no throw to describe.
- ⚠️ **A BOX-SCORE GAP WITH THE WRONG SIGN IS A REAL SIGNAL.** Offensive counters cannot see
  defensive scores or safeties, so a healthy arm UNDER-books its own points; legacy sits at
  -2.7. The initiative arm sat at +5.5, which is how the double-booked touchdowns were found.

---

## 4. Things not to re-derive

- ⚠️ `PASS_DEPTH_MEANS` **is a fit to production's own tier mix**, not a property of
  football. It does not transfer to a model that changes the mix.
- ⚠️ `SHED_ADVANTAGE` is calibrated for a pass rush with four or five ticks. A run block is
  decided in two, hence `RUN_SHED_ADVANTAGE`.
- ⚠️ A tick is 0.75s and a carrier covers ~6 yards in it, so **no contact test at a tick
  boundary catches anybody**. Both the run (`_closestApproach`) and `resolveCarrier` resolve
  inside the tick. Anything new that tests proximity at a boundary will silently never fire.
- ⚠️ The tackle-quality band **must be centred on 1.0**. A band whose midpoint is below it is
  a league-wide defensive nerf wearing a model — measured, 0.55-1.30 cost 6 points a game.
- ⚠️ `runnerMove` is **not** a run-only field. Legacy applies it in the carrier tail shared
  by runs and receptions.
- ⚠️ `THROW_AT_PIVOT` 0.78 is **real football's own league-average on-target rate**, not a
  value fitted to make the table land.

---

## 4b. The viewer

Two published pages, both regenerable -- see `docs/artifacts/README.md` for the URLs and the
update rule.

**Carry Frames** draws a carry turn by turn from the snap to the whistle: the lane the back
is reading, the stride traffic leaves him, which blocks are holding, and where contact lands.
`tools/viz/build.py` rebuilds it from the live engine.

⚠️ IT HAS ALREADY EARNED ITS KEEP TWICE. It showed a twelve-yard run whose frames stopped at
turn 3 with nobody having tackled anybody -- which is how the unobserved open field was
found -- and its play picker, ordered by yards, shows the bimodal distribution before you
click anything: twelve of twenty-four carries gain 0.8 to 1.5 yards and the next gains 5.1.

## 5. Contract

`docs/PLAY_RESOLVER_CONTRACT.md`. Groups 1-4 are built; Group 3b records what the contract
itself missed — the basic box score, the team aggregates and `isSack` were all absent from
it, and a resolver can satisfy every documented field and still produce an empty box score.

---

## 6. The ball, and the three fixes that made `accuracy` matter (2026-09-06)

The throw outcome now resolves **from the field** — `resolveArrival` reads who actually got to
the ball. Getting there took three fixes, and **the first two are the same bug wearing
different clothes**: an off-target throw cost the offence nothing. Completions 78%,
interceptions 0.05%, against a real 65 and 2.3.

1. **The receiver was HANDED the arrival point.** `flightTargets[receiver] = ball.at`, pushed
   in by the caller — the owner's "nothing is handed" rule broken in the one place it most
   changes an outcome, and it left the feed with no `intent` to narrate. Now a phase on
   `RunRoute`, the shape `CoverMan` already had.
2. **And the phase was clairvoyant**, so fixing (1) alone changed nothing. Given the true
   landing spot at release he ran straight to it and arrived **0.00 yards from the ball at the
   median**. `perceivedArrival` makes the read improve as the ball falls — a bomb starts as a
   guess, a slant is read at once. Median at arrival: **0.31 yards**.
3. ⚠️ **The miss survives only in HEIGHT** (owner: *"the QB could overthrow the ball, and
   that's where a receiver's reach attribute can help"*). A ball thrown wide is one he can RUN
   TO — that is what tracking IS, and it is correct football — so horizontal accuracy is
   absorbed **by design**, and any fix that tries to make it stick is fighting the model. He
   cannot grow. `BallInAir.z` against `reachCeiling` is where accuracy bites.

⚠️ **AND IT PUT `reach` TO WORK, A CORE-5 ATTRIBUTE NEITHER ENGINE HAS EVER READ.** Generated
on every player in the league beside speed / power / agility / hands (`floosball_player.py`
:1085) and consumed by nothing, in either the production engine or this one. The fifth of five,
silently inert. An overthrow is exactly the event it answers.

⚠️ **ONE VERB FOR ALL FOUR BALL-PLAYING ROLES** (`field_state.playTheBall`; the receiver, the
corner, the safety and the zone defender). Owner: *"the corner and safety need to do the same
thing."* Building it per role is how the receiver ended up with a caller-side override while
the corner had a phase on its objective — two mechanisms for one behaviour, which is the
`intent`-versus-`target` drift again one layer up. `breakOnBall` is deleted.

### Two traps this laid, both caught by the regression rather than by measurement

⚠️ **`hash()` IS SALTED PER PROCESS.** The misread keyed off `hash((slot, frm, to, x))`, so the
same play resolved differently on every run. Reproducibility is load-bearing here for the
reason `trajectory.py` records — a replay must not re-simulate — and a fit cannot optimise
against a moving target. `zlib.crc32` is stable across processes and versions.

⚠️ **A FIXED PENALTY ON A NARROW BAND IS A STEEP GRADIENT.** The low-ball cost was a flat 0.55
spread over a 0.15-yard window = **3.67 a yard**, against the overthrow's 1.30 — so a ball at
the shoetops was *harder* than one over the helmet, which is the asymmetry backwards and the
opposite of what the comment beside it claimed. Both sides are per-yard now.

⚠️ **The recorder carries the ball, with its height** (`trajectory.payload()['ball']`). It is
not a player and cannot ride the fixed `slots` array — it exists only while a pass is up — and
it is the one thing on the field with a third dimension. An animation drawing 22 dots and no
ball is not showing the play.

---

## 7. Momentum has a direction (2026-09-06)

⚠️ **FOR MOST OF THIS BUILD IT DID NOT.** `currentSpeed` was a scalar and every step went
straight at the target (`self.x += dx / d * move`), so a player could **reverse at a stroke**:
the facing model charged him speed for having his hips wrong, and then he glided backwards at
45% of top gear without ever passing through zero.

⚠️ **THE SYMPTOM WAS THAT THE HARDEST THROW IN FOOTBALL WAS THE EASIEST TO CATCH.** Measured on
a receiver at full stride with a one-second flight: a ball **six yards behind him arrived 0.12
yards away**, while one on the path he was already running arrived **2.25** away. The worse the
throw, the easier the catch — `accuracy` was being rewarded for missing backwards.

Velocity is a vector now. Steering changes it by at most a tick's worth of acceleration, and
the displacement follows the VELOCITY rather than the target. Braking is asymmetric
(`MOMENTUM_DECEL_MULT` 1.60) because athletes stop harder than they launch; without the split a
reversal costs double and every cut in the sim goes soft.

⚠️ **THE RULE IS RELATIVE TO HIS OWN AXES, NOT THE FIELD'S** (owner): *"it really all depends on
receiver momentum vectors ... balls thrown horizontally off target the receiver can track to
more easily."* Measured, receiver at full stride, 1.0s flight, as catch difficulty:

| ball lands | difficulty |
|---|---|
| 6 yd **behind** him | 2.19 — cannot play it |
| 3 yd behind | 1.22 — cannot play it |
| at his feet | 0.20 |
| on the money | 0.00 |
| 3 yd **long** | 0.78 |
| 6 yd long | 1.75 |
| 7 yd **wide**, on time | 1.30 |

Behind costs more than long by the same distance — that is the braking. Wide is cheapest,
because he can redirect while still moving where a ball long is one he is already at top speed
toward and cannot gain on. And the attributes carry it: speed runs an overthrow down (1.88 →
0.71 across the league range), reach saves the high ball, agility the come-back.

### ⚠️ THE TRAILING DEFENDER FALLS OUT OF IT, WITH NO RULE FOR IT

Owner's prediction: *"a ball thrown behind a receiver on a crossing route might end up in the
hands of the trailing defender."* Measured on exactly that fixture (corner trailing 2.5 yards,
0.9s flight) — once the ball lands behind the receiver's own position the corner is closer at
**every** distance, and the gap widens (at 3.9 yards behind: receiver 5.33, corner 2.90).

Nothing was written for it. Both men share `playTheBall`, `catchStretch` and the same physics,
so the corner is simply the man the ball was thrown toward. **That is the argument for one verb
across all four ball-playing roles**, and it is why per-role behaviour would have had to
hard-code this case.

### ⚠️ SCALING `currentSpeed` ALONE IS NOW A SILENT NO-OP

The vector is the state, so `moveToward` recomputes the magnitude from it before a bare
`a.currentSpeed *= 0.8` is ever used. **Three live sites did exactly that** — the ball-carrier's
move burst, the cost of breaking a tackle, and the mesh-point exchange — and every one would
have stopped working without a word. `Actor.scaleSpeed` / `.setSpeed` are the way in, and
`test_momentum` sweeps the file for anyone bypassing them.

### The blast radius, measured

⚠️ **THE FIRST VERSION OF THIS TABLE WAS WRONG ON THE RUN, AND IT WAS MEASURED AT n=320.** It
reported momentum making the run BETTER (ypc 3.39 -> 3.97). Re-measured at **5,000 carries an
arm**, the mean goes the other way:

| | momentum off | momentum on | real |
|---|---|---|---|
| run ypc | 2.33 | **1.94** | 4.26 |
| median carry | 1.4 | **1.1** | — |
| 25+ runs | 1.20% | **1.52%** | 4.0% |
| completion % | 65.9 | 60.6 | 65 |
| INT % | 2.29 | 4.56 | 2.3 |

⚠️ **THE SHAPE CLAIM SURVIVED; THE MEAN CLAIM DID NOT.** Momentum makes the typical carry
SHORTER (median 1.4 -> 1.1) and breakaways MORE common (25+ up a quarter) — a runner who has to
brake before he cuts loses the ordinary yard, and one who keeps his speed through a hole keeps
going. That is the right shape and it is worth having. But it costs ~0.4 of the mean rather
than adding 0.6, and no reading at n=320 could have told the difference: the running mean at
that sample spans 1.5 to 2.6.

⚠️ **AND MOMENTUM IS NOT WHY THE RUN IS LIGHT.** Both arms sit near 2.0 against a 4.26 target,
so a 0.4 effect is not a 2.2 gap. The run has been light for longer than this change, and small
samples flattered it.

⚠️ **This is the "do not fit before the mechanism settles" rule collecting again**, for the
fourth time. The arrival dials are refitted against the new physics.


---

## 8. The quarterback gets a decision (2026-09-06)

⚠️ **HE HAD NONE, AND IT IS MOST OF WHAT THE POSITION IS** (owner: *"the QB also needs to make
a decision on how hard to throw the ball and trajectory. the goal is to hit the receiver in
stride, not make them stop or slow up to catch it"*, and *"that's where arm strength and
accuracy mean something. how hard to throw it, and where to throw it at -- anticipation of the
receiver's route"*). `flightSeconds` derived the time from distance and arm strength alone, so
every throw was a fastball.

The two attributes now split cleanly:

- **`armStrength` — how hard.** `chooseFlight` picks the ball speed that puts it there as the
  RECEIVER arrives (`timeToCover`, the exact inverse of `advance`, so the passer's estimate is
  the physics the receiver then runs). Short throws come out on a line, deep ones are lofted.
  ⚠️ **The arc is not a second dial**, it is whatever is left over. And a weak arm is a
  CONSTRAINT rather than a penalty: measured on a deep out (30 yards of air, 14 of route), an
  arm of 98 hits him in stride and a 62 is **0.55s late** — with no rule saying so.
- **`accuracy` — where.** It was a coin that scattered the ball 1.2-3.4 yards in a RANDOM
  direction. That is not how a quarterback misses: he throws to where the man IS rather than
  where he will be. ⚠️ **THAT MAKES THE MISS SYSTEMATIC, WHICH IS WHAT CONNECTS IT TO THE REST
  OF THE MODEL** — under-anticipation puts the ball BEHIND the receiver, the one miss momentum
  says he cannot run down and the one the trailing defender is standing in. A poor passer now
  throws the interception the coverage model was already built to take.

### ⚠️ THE LEAD AND THE FLIGHT ARE ONE QUESTION, AND SOLVING THEM SEPARATELY WAS THE BUG

The aim point is *"where he will be in `secs`"* and the flight is *"how long to reach that
point"*, so choosing the flight from a lead computed at a PROVISIONAL flight left the
quarterback **leading his man for ~1.2s and throwing a ball that hangs 2.9s**. One refinement
pass closes it: re-lead him for the flight actually chosen, then re-choose.

⚠️ **THAT WAS THE WHOLE INTERCEPTION INFLATION, AND IT LOOKED LIKE A TUNING PROBLEM.** A sweep
of the anticipation floor came back non-monotonic and every arm sat at 3.2-4.4% against a real
2.3, which reads as "the anticipation model is too strong". It was not: with anticipation
switched entirely OFF the rate was still 3.65. **Fixing the inconsistency took it to 2.23** with
anticipation fully on. ⚠️ The tell was the flat arm — a parameter sweep whose worst and best
arms differ by less than its noise is measuring something else.

### ⚠️ AND AN INVENTED CONSTANT COST MORE THAN THE FEATURE GAINED

`BALL_SPEED_LOFTED = 11.0` was made up, and it let a 45-yard throw hang **3.9 seconds**. Hang
time is the defence's currency, so that alone took interceptions **2.36 → 3.65 with the
anticipation model switched entirely OFF** — i.e. the sweep of the anticipation floor was
measuring the wrong thing, and its flattest arm was the tell.

Hang is ballistics: a throw covering `d` maximises it at a 45-degree launch,
`T = sqrt(2) * sqrt(d / g)` — **2.90s at 45 yards**, which is what a real deep ball hangs.
⚠️ Past a point the fastest ball an arm owns is already slower than a 45-degree lob (at 60
yards, 3.60s against 3.35s), so there is no lofting decision left to make and it comes out a
line drive. That falls out of `max(fastest, min(slowest, need))` rather than needing a rule.

---

## 9. STOP POINT, 2026-09-09 — the desire model, and the hole it found

Branch **`feature/honest-kinematics`**, working tree clean, HEAD `55fa93f`. Nothing on
`development` or `main`; production is still entirely `floosball_game.py`.

⚠️ **THE ACTIVE PLAN IS `docs/ACTIONS_AND_SCRIPTS_PLAN.md`, NOT `ENGINE_BUILD_PLAN.md`.** The
owner redirected on 2026-09-08: stop fitting constants to force a distribution, define the
actions and the physics and let the outcome be emergent, steer football through formations and
plays. That plan carries the eight-step build order, the nine verbs, the three kinds of
constant, and the validation rule (does a better player play better). This section is only
where the work stopped.

### Where the build order stands

| step | state |
|---|---|
| 1. `Picture` | **DONE.** Perception is stale, wrong and incomplete; 16 objectives decide from one. |
| 2. `observe` / `desire` / `attempt` | `observe` done, `desire` done, **`attempt` unbuilt.** |
| 3. Attribute-gated intent | **DONE.** Six sites decide rather than execute. |
| 4. Play data | **NOT STARTED.** Survey written into the plan; start from that list. |
| 5. Collapse onto the nine verbs | not started |
| 6. Concepts as lies told to the Picture | not started |
| 7. Retire the outcome dials | not started |
| 8. Delete the distribution fit | not started |

The six sites that now decide: `PursueBall` (ball vs leverage), `CarryTheBall` (downhill vs
cutback), `FillGap` (hold the gap vs chase), `LastLine` (come downhill vs keep the cushion),
`CoverMan` (play the ball vs play the man), `LeadBlock` (stay in front vs go find somebody).

### The league, as it stood at the stop

Holdout: band error ~37, ypc ~4.5 (real 4.3), sacks 5.33 against a real 7.0, pressure 39.2
against 35, completion 69.2 against 65. Defence attributes read instinct +1.70, vision +0.68,
**discipline -0.56**.

### ⚠️ RETRACTED: "THE PASSING GAME HAS NO HARNESS ON THIS PATH" WAS WRONG

**This section used to say the passing game could not be measured on this path, and called it
the largest measurement hole in the project. It is false. Corrected 2026-09-09; the plan's §9d
carries the full post-mortem.**

The claim was that `realroster_check` drives `initiative.resolve`, whose `_coverageJobs` hands
every defender a `Zone`, so `CoverMan` is never built. What `initiative.py:363-371` actually
does is BRANCH: `_coverageJobs` runs only when `zoneCall` is true, `zoneCall` is
`coverageType in ('zone','match')`, the default is `'man'`, and `realroster_check` never sets
it. **The whole measured harness runs man coverage and builds a real `CoverMan` on every rep.**

⚠️ **MEASURED, not merely re-read.** Instrumenting `assignObjectives` over 40 reps of the
harness counts the defensive objectives it really builds: **`RushPasser` 263, `CoverMan` 97,
`DeepHelp` 40, and `CoverZone` ZERO.** `_coverageJobs` is never called on this path.

⚠️ **The failure mode is worth more than the fact.** I read the helper and never read the line
that calls it; then a synthetic probe came back all zeros for an unrelated reason (an
uncatchable throw geometry) and I took that as confirmation rather than as the instrument
failing. **A wrong diagnosis and a broken instrument agreeing with each other is not evidence.**

⚠️ **What survives:** steps 2 and 3 were measured entirely on RUNNING plays, and the corner's
gamble still has no league-scale number behind it. That is a measurement nobody has run, not a
structural repair — an afternoon, not a project. Run the pass harness against `CoverMan.desire`
before trusting anything about it.

### ⚠️ DISCIPLINE'S SIGN IS AN OWNER CALL, AND IT IS PARKED ON PURPOSE

Two entries in the plan (§9c and step 3) record it and both end **"do not tune this sign"**.
A runner's discipline reads negative because the offence cannot yet punish indiscipline —
that needs concepts (step 6), which do not exist. Raising `STEER_CUTBACK_PULL` to 2.5 flips
the defensive reading of discipline from -0.36 to +1.46, and train prefers 0.55 while holdout
preferred 1.2, so the band signal cannot settle it either. It is a question about how two-way
the run game should be, not a constant to solve.

### ⚠️ THE RECURRING FAULT, ON ITS FOURTH AND FIFTH APPEARANCE

Section 2 of this file names it: an attribute measures inert because nothing it touches can be
WRONG, or because it was never connected. Two more this session, both found by building rather
than by fitting:

- `_pursuers` filtered `d is not a` — an Actor compared against a `Seen`, which is never true,
  and a viewer IS in his own Picture. **Every pursuer in the league counted himself as his own
  help** on every leverage decision.
- `creativity` and `xFactor` never reached a defender in either run harness, so every corner
  measured with the identical temperament. Same silence that hid the tight end's `blocking`
  for the life of that file (§3g).

⚠️ And a third of the same family in the objective itself: `CoverMan.desire` was gated under
`not self.turned`, and `turned` was True on every rep of every route by the time a throw
landed. The want was correct and almost never asked.

### Deliberately NOT built, so it is not re-litigated

- **`PassBlock` / `ProtectPocket` / `RunBlock` have no want**, and the reason is in §9b: their
  decision (set and mirror, or strike him at the line) is between two things the block contest
  cannot tell apart, so building the want means building a new outcome model wearing a
  personality. `LeadBlock` got one because the cost of both answers is already measured.
- **A defensive call that sells out on run or pass** — noted in §9b, wants the read layer to be
  real for everybody first, because selling out is a bet and a bet needs uncertainty.

### Standing traps for whoever picks this up

- ⚠️ **Six `test_field_state` failures are PRE-EXISTING** (`ManCoverageIsLeverage` x2,
  `ZoneIsAPlaceThatBecomesAPerson` x2, `ARouteBreakCreatesSeparation::testAndHeRecovers`,
  `TheSecondLevelIsAccountedFor::testPursuitTakesAnAngleRatherThanChasingTheMan`). Verified
  against a worktree at the previous commit: same six, same assertion values to the decimal.
  Everything else is green.
- ⚠️ **`git checkout field_state.py` destroyed uncommitted work twice this session.** Commit
  before measuring.
- ⚠️ **Importing `realrun_check` costs ~2 minutes** (it loads the real player pool), so every
  measurement is a background job. Budget for it.
- ⚠️ **`str.replace()` fails silently.** Assert the match count on every scripted edit.
- ⚠️ Determinism is `zlib.crc32`, never `hash` — that is salted per process.

---

## 10. STOP POINT, 2026-09-09 (evening) — the ball became an object, the QB got a want

Branch **`feature/honest-kinematics`**, HEAD around `f5ad0a9`. Nothing on `development` or
`main` from this work; production is still `floosball_game.py`.

⚠️ **THE GOVERNING RULE WAS RESTATED AND IT IS AN ORDERING** (owner, 2026-09-09): *"I'm looking
for something that looks like football, not a model that produces football-like numbers. Once
it looks like football, then we can tune the numbers."* Written into §7 of
`ACTIONS_AND_SCRIPTS_PLAN.md`. A mechanism that watches right and measures wrong is progress; a
rate falling is never on its own a reason to revert.

### Built today

| | |
|---|---|
| **Formations and fronts are data** | `Formation`, `PRO_SET`/`I_FORM`/`BASE_FRONT`; `OffenseCall` carries `formation`/`stalk`, `DefenseCall` carries `formation`/`technique`/`rush`/`deep`/`second`. Verified identical to the previous commit across 220 actor-states. |
| **The ball is an object** | `BallInAir` carries release point, release height and total flight; `posAt`/`velAt` give position, velocity and height at any instant. No new constant — the parabola falls out of `GRAVITY_YPSS` and the `T` `chooseFlight` already picks. |
| **`ballContact`** | Analytic closest-approach over one tick's window, returning `(slot, seconds, 'catch'\|'deflect')`. |
| **The quarterback has a want** | `Passer` decides hold / escape / throw-it-away off `pocketRead`; `initiative` consults it instead of deciding for him. |
| **Pressure taxes any throw** | not only a forced one. |
| **A quarterback can overthrow** | the lead error was capped at 1.0, so every miss in the league was SHORT. |
| **Routes stop climbing** | `ROUTE_CARRY_SHARE` bounds the forward drift the way `back` routes were already bounded. |
| **Viewer** | ball arc, reach volumes, velocity/acceleration vectors, pass detail. Published at the artifact URL in `tools/viz/build.py`. |

### ⚠️ OPEN AND IMPORTANT — read before doing anything else

1. **`test_initiative` went 2 failures → 5, AND HERE ARE THE FIVE.** The run landed after the
   handoff was first written; these are the actual assertions, so nobody needs to spend sixteen
   minutes rediscovering them.

   | test | what it says |
   |---|---|
   | `testPassRushQualityDiscriminates` | **`flat rush: 0.324 vs 0.264`** — an ELITE rush sacks LESS than a POOR one. **Inverted, not merely flat.** |
   | `testMostPressureNeverReachesHim` | `disruption and arrival have collapsed: 1914 vs 1740` — needs disrupted > reached × 1.3; nearly every disruption now arrives. |
   | `testAnUnblockedBlitzerIsMoreDangerous` | same family. |
   | `testPressureRespondsToProtection` | same family. |
   | `testAnOpenReceiverGainsMoreThanACoveredOne` | `being open buys nothing after the catch` — open 4.58 against covered × 3 = 7.77. |

   ⚠️ **FOUR OF THE FIVE ARE THE PASS RUSH**, which points at one change rather than five: the
   defender-keying fix (9e). `byDefender` maps coverage slots, and **`de` IS A RUSHER in the
   base front** — so the end went from default-80 to real attributes drawn from the TE pool,
   while `dl1`-`dl5` still get nothing. A front where one rusher is real and five are default
   is a plausible way to invert rush quality. **Check that first.**
   ⚠️ The YAC failure is likelier the route bound (`ROUTE_CARRY_SHARE`) or press coverage
   changing where receivers and corners end up at the catch.
   ⚠️ **Deleting `_inStrideSpeed` cannot be the cause of the YAC one** — it had no production
   caller, verified before removal. Do not chase that.
   ⚠️ **Two of the five were ALREADY failing at session start** (`2 failed, 23 passed`), so
   three of these are new and two are not; which two is unknown. Get a baseline by stashing to
   `6ae2cbb` before assuming any single one is today's doing.
2. **The quarterback still cannot run.** The resolver's outcomes are
   `complete/incomplete/interception/sack/throwaway` — there is no scramble, so the `escape`
   want has nowhere to land and `agility` has no payoff on a passing down. Throwing on the run
   does not exist either, and it needs the scramble first.
3. **A ball at his hip stops the receiver dead** (0.7 yd/s, no reversal) — probably violates the
   owner's rule that velocity is preserved through a catch unless an underthrow forces a
   reversal. The `arrive` clamp is pacing him not to overrun the landing spot. ⚠️ Turning
   `arrive` off entirely is recorded as costing completions 62 → 42; this needs the narrow case.
4. **Deep balls peak at 26-37 feet.** `chooseFlight` reaches toward the 45-degree ballistic
   maximum, which is a moon ball. Now visible on the viewer.
5. **Press coverage has never been calibrated** because it never ran until today's keying fix.
6. **Six of ten objectives still cannot see a ball in the air**, and `playTheBall` is still a
   scalar reach test rather than an `interceptSpot` call — the trajectory exists now, so that
   swap is available and `resolveArrival` still uses nearest-to-the-landing-spot.

### ⚠️ THE RECURRING FAULT, five more times

An attribute is read after nobody checked it was plumbed. Today: `defAttrs`/`defenseSpeeds`/
`techniques` keyed by RECEIVER on the whole pass path (no defender had ever had an attribute);
`creativity`/`xFactor` missing from both run harnesses and the pass one; `poise` never on the
`Actor` at all; the viewer's velocity read from the reach-radius indices. **Before writing a
decision against an attribute, check that it arrives.**

### ⚠️ AND TWO WRONG FINDINGS OF MINE, both corrected in the plan

- **§9d** claimed the pass harness never builds `CoverMan`. False — it branches on
  `coverageType`, the default is man, and the harness never sets it. Retracted with a measured
  count (`CoverMan` 97, `CoverZone` 0).
- **§9k** framed 0.83% interceptions as a regression to restore. The owner corrected the frame:
  the old number came from the fitted build being dismantled and **is not a target**.

⚠️ **A clean zero deserves more suspicion than an awkward number.** Every ad-hoc harness this
session counted `'intercepted'` on a result that says `'interception'`, so the column was
structurally zero and two conclusions were drawn from it before the owner questioned the
premise.

---

## 11. 2026-09-10 — the pass rush was "was somebody unblocked"

Triage of the five `test_initiative` failures recorded in §10. **Four of the five are one
subsystem**, as §10 guessed, but not for the reason it guessed: the lead there was `de` being
promoted to a real rusher by the defender-keying fix. That was wrong — `de` covers the tight
end and does not rush in the base call. What was actually there was worse.

### Three faults, all committed (`46cae0b`, plus the drag change)

| | |
|---|---|
| **The caller said four rushers and six men rushed** | `assignObjectives` never set `DefenseCall.rush`, which falls back to `RUSHERS` — every down lineman **plus the end and the linebacker**. `defense['rushers']` only carries ratings for the men the caller named, so the extra two rushed at a default 80. Measured: **6.00 rushers on every snap** where the fixture asked for four. |
| **The man who got home was rebuilt at a flat 80** | `_survivesPressure` reads `rusher.rating`; the call site handed it `_rush.Rusher(_arrived, 80.0, 80.0)` whatever his rating. The one term in the escape roll that prices the RUSH was a constant. |
| **Beating your blocker was worth almost nothing** | `_canStillBlock` refuses a re-block only once the rusher is DEEPER than his man. A pass rusher sheds ~5.5 yards out and gets one round before the next `advance` re-pairs him, which is nowhere near enough to get past anybody — so that guard, whose own docstring records it fixing this exact inversion once before, is unreachable for the pass. Blockers now pay for being beaten (`BEATEN_RECOVERY_SECONDS`) the way rushers already paid for shedding, and a beaten man stops counting as *actively* impeding in `dragOn`. |

⚠️ **THE HEADLINE MEASUREMENT.** Arrivals credited to the four RATED linemen, by rush rating
66 / 80 / 91.2, on the unit fixture:

```
before    22 / 7 / 8       of 640 / 371 / 365 total
after      0 / 4 / 58
```

Every other arrival, before, came from **the one unblocked linebacker — who never varies**.
So the entire pass rush was "was somebody unblocked", rush rating moved nothing, and the
residual it did appear to move was *inverted* because it was noise on twenty-odd events. That
is `testPassRushQualityDiscriminates` and three of its neighbours, in one line.

⚠️ **THE LEVEL COLLAPSED, AND THAT IS THE HONEST CONSEQUENCE.** Removing two phantom
unblocked rushers removes almost all the sacks. **Do not put them back.** The rush is now
monotonic and rating-driven for the first time; what it does not have is a working path from
*won his rep* to *got home*.

### ⚠️ Where that path breaks, and what it is NOT

A rusher who beats his block covers **0.99 yards in his free round** against a top stride of
**6.30** — 15.75% — and **96.6% of what he moves is straight at the passer**, so his direction
is fine. He is simply crawling, and from 5.5 yards he needs about seven clear rounds where a
play lasts six.

Two plausible causes were measured and **ruled out**, so nobody should spend the morning on
them again:

- **NOT drag.** Instrumented inside `dragOn`: `keep` averages **0.822** and **0.0%** of samples
  are at `DRAG_FLOOR`. He keeps four fifths of his stride. Mean bodies in his path 1.63.
- **NOT re-pairing.** `BEATEN_RECOVERY_SECONDS` plus dropping the beaten man's `DRAG_ACTIVE`
  moved closing from 0.83 to **0.96** yards a round. Real, correct, and small.

⚠️ **THE 3x PROBE DISAGREEMENT IS SETTLED: `MOVEMENT_SUBSTEPS` IS 3, NOT 1.** §10 said it
defaults to 1; `field_state.py:4498` sets it to **3**. So every per-`moveToward` number is per
THIRD of a round, and once that is divided out the probes reconcile exactly. Instrumented
inside `moveToward` for free rushers (n=10,580 slices):

| | mean | p10 | p90 |
|---|---|---|---|
| top speed | 8.40 yd/s | | |
| facing-capped ceiling | 6.82 | 3.80 | 8.40 |
| seconds granted in the slice | **0.193** of 0.25 | 0.136 | 0.250 |
| turn debt | **0.000** | | |
| speed entering the slice | **2.49 yd/s** | 0.62 | 4.53 |
| yards moved | 0.544 | 0.165 | 1.068 |

`2.49 × 0.193 + ½ × 3.8 × 0.193² = 0.55` against a measured 0.544. The arithmetic closes.

⚠️ **SO THE ANSWER IS ACCELERATION, AND THE SHAPE OF THE PROBLEM IS GEOMETRIC.** He comes off
a block at **2.5 yd/s against a top speed of 8.4** and gains 3.8 yd/s², so he needs about **one
and a half uninterrupted rounds** just to get going — and he is 5.5 yards away with roughly one
round before the shed clock puts him back on a blocker. Note `share` scales **seconds**, not
speed (`moveToward:1653`), which is worth knowing before touching `dragOn`.

⚠️ **THE OBVIOUS FIX IS ALREADY REFUTED — DO NOT SPEND THE MORNING ON IT.** "Beating a block
means being through the LINE, so no lineman may take him, not just the one he beat" was built
and measured: arrivals by rush rating **0/4/58 → 0/6/41**, and `free%` **did not move at all**
(~20% either way), because `_pairTheLine` sorts by lane and offers him the same blocker
anyway. Reverted; the refutation is recorded in `_canStillBlock`'s own comment.

⚠️ **`free%` HOLDING AT ~20% ACROSS EVERY ARM IS THE REAL NUMBER TO AIM AT.** He wins his rep
one round in five whatever his rating and whoever may re-block him — that comes from
`SHED_ADVANTAGE` (38.0) against `BLOCK_DECAY_PER_TICK` (10.8), i.e. **time held, not rating**,
which is why rush quality is nearly inert even after the plumbing is right. Three candidate
directions, in the order I would try them:

1. ~~**The pocket should be collapsing** — that is what `BLOCK_AS_IMPEDIMENT` models and it
   is off by default.~~ ⚠️ **WRONG, AND IT WAS WRONG WHEN WRITTEN.** `BLOCK_AS_IMPEDIMENT`
   defaults to **TRUE** (`field_state.py:2811`, `'1' != '0'`) and the owner switched it on
   2026-09-08. **Every measurement in this section was already taken under it**, with the
   fitted overrides live (`BLOCK_ENGAGED_DRAG` 7.036, `DRAG_MAX` 0.249, `BLOCK_DECAY_PER_TICK`
   12.07, `SHED_ADVANTAGE` 37.372). I read the `if BLOCK_AS_IMPEDIMENT:` override block and
   inferred the default from it instead of reading the flag — the fault this document exists
   to record, committed inside the document recording it.

   **What survives is the QUESTION, and it now has a sharper answer.** Blocked men do move,
   so the pocket is free to collapse and it does not: measured, a rusher HELD by a block
   closes **−0.20 yards a round at rating 80** and **+0.12 at 91.2** — the blocker is winning
   ground, so the pocket inflates rather than collapsing, and the rusher is no closer at the
   shed than he was at the snap. `_pocketDrift` is deliberately zeroed under this model
   (`_resolveEngagements`, on the reasoning that the rusher already pushes through `dragOn` at
   whatever rate he wins by), so the scripted give is gone and the emergent one is negative.
   **That is the thing to chase.**
2. **Rating should decide the shed, not the clock.** `SHED_ADVANTAGE` 38 against a decay of
   10.8/tick means a shed is ~3.5 ticks for everybody; a 25-point rating gap ought to matter
   more than that.
3. **He should not come off a block at 2.5 yd/s.** Seeding velocity through a shed is the
   cheap version, and it is the most inventive of the three, so try it last.

### ⚠️ A unit test asserted this property and passed throughout

`test_pocket.testABeatenBlockerCannotRecoverHim` has been green the whole time. It asserts the
property at **tick** granularity, where `_shedThisRound` covers it; the failure was at **round**
granularity, one layer up, where nothing did. All 12 of `test_pocket` still pass, including
`testTheMatchupIsMonotonic`.

### ⚠️ The fifth failure is a different subsystem

`testAnOpenReceiverGainsMoreThanACoveredOne` wants open YAC > 3x covered and gets **1.77x**
(4.58 against 2.59). `testTheGradientIsMonotonic` passes, so the direction is right and only
the magnitude is short. This is the carrier model, i.e. §3's known-crude
`CARRIER_PATH_EFFICIENCY` and §10's item 3 (the owner's rule that a receiver keeps his velocity
through a catch unless an underthrow forces a reversal). **Same area, do it together, and do
not tune it as a separate number.**

### ⚠️ Two process traps paid for again

- **A helper loop that edits a file and restores it afterwards will leave it edited** when the
  shell is backgrounded mid-loop. `initiative.py` was left holding a `speed`-only experiment.
  Do variant sweeps by monkeypatching **inside one process**, never by editing the file.
- **A probe that cannot see the thing it asserts will report a clean zero.** My first shed
  probe sampled only on rounds where the rusher was still free, so it recorded "he closes
  0.00 yards" — a number it was structurally incapable of measuring. It nearly went into a
  code comment as a finding. §10's own rule caught it: a clean zero deserves more suspicion
  than an awkward number.


---

## 12. 2026-09-10 — `BLOCK_AS_IMPEDIMENT` was already on, and the rush takes six seconds

⚠️ **THE FLAG DEFAULTS TO TRUE** (`field_state.py:2811`, `_os.environ.get('FLOOS_BLOCK_IMPEDIMENT', '1') != '0'`),
switched on by the owner 2026-09-08. §11's direction 1 said it was off and shelved; that was
wrong, and **every measurement in §11 was already taken under it**, with the fitted overrides
live (`BLOCK_ENGAGED_DRAG` 7.036, `BLOCK_ENGAGED_FLOOR` 0.072, `DRAG_MAX` 0.249,
`BLOCK_DECAY_PER_TICK` 12.07, `SHED_ADVANTAGE` 37.372). I read the `if BLOCK_AS_IMPEDIMENT:`
override block and inferred the default from it rather than reading the flag.

### The frozen control, for the record

`FLOOS_BLOCK_IMPEDIMENT=0`, unit fixture, mean gap from the passer by round:

```
frozen      rush 80   4.6  6.1  5.6  4.9  4.5                       sack 0.0%
            rush 91   4.5  5.7  5.1  4.6  4.1  2.9  2.5             sack 1.0%
impediment  rush 80   4.7  6.5  6.1  5.2  4.4  2.4  1.6  0.8        sack 1.2%
            rush 91   4.7  6.1  5.3  4.4  3.4  1.8  1.1  1.1        sack 22.6%
```

The frozen rush **stalls at four and a half yards and never arrives**. The impediment model is
strictly better and should stay on. (Round 2 grows under both because the passer is still
dropping.)

### ⚠️ What the comparison actually exposed

**The rush reaches the passer at round 6-8, which is 4.5 to 6.0 seconds.** Real football's sack
lands around 2.7s. The whole front closes at roughly **one yard a round** against a top stride
of 6.3.

⚠️ **BECAUSE THE BLOCK IS 93% OF A FREEZE.** `BLOCK_ENGAGED_FLOOR` is **0.072** — a blocked
rusher keeps 7.2% of his stride — so the "blocked men MOVE" model moves them almost not at all,
and the pocket's collapse comes almost entirely from the ~20% of rounds where a rusher is free.
Measured on held rounds he closes **−0.20 yards a round at rating 80** and **+0.12 at 91.2**:
the blocker is winning ground, so while blocks hold the pocket *inflates*.

⚠️ **AND THAT PRODUCES A CLIFF, WHICH IS THE PROPERTY TO FIX FIRST.** Sacks run **1.2% at rush
80 and 22.6% at 91.2** — nineteen-fold across a band real rosters barely span. Arrival time is
landing right where plays end, so a small change in closing speed moves a play across the
boundary. A rate that hypersensitive cannot be tuned; the arrival has to happen well inside the
play, and then rating decides how often rather than whether.

⚠️ `BLOCK_ENGAGED_FLOOR` and `BLOCK_ENGAGED_DRAG` were **co-fitted against the run and the pass
together** — the fitter's own note records that fitting drag on the run alone once took the
sack rate from 6.18% to 0.21%. So this is not a pass-only dial and `test_run` is part of the
verdict.

### ⚠️ `BLOCK_ENGAGED_FLOOR` IS NOT THE LEVER — swept and rejected

500 plays a cell, unit fixture, sack rate by rush rating:

| floor | rush 66 | rush 80 | rush 91.2 | throwaway @80 | mean sack round |
|---|---|---|---|---|---|
| **0.072** (fitted) | 0.0% | 1.2% | 22.6% | 19% | 4.3-5.0 |
| 0.120 | 0.0% | 5.8% | **42.2%** | 12% | 5.4-6.0 |
| 0.180 | 0.2% | 16.0% | 40.8% | **41%** | 5.3-5.8 |
| 0.250 | 4.4% | 6.8% | 30.0% | **67%** | 4.8-6.3 |

Three reasons to stop here rather than pick a value:

1. **The cliff never closes.** At every floor a 66 rush is at or near zero and a 91 rush is
   between 22% and 42%. Raising the floor raises the whole curve; it does not make rating a
   gradient instead of a switch.
2. **It is not monotonic at the top** (42.2 → 40.8 → 30.0), which is the signature of a
   threshold rather than a rate — the arrival is landing where plays end, so a faster rush
   starts converting sacks into throwaways instead.
3. **Throwaways run away with it** — 19% → 67% at floor 0.25. The passer is bailing, not being
   sacked, so the "improvement" is the quarterback giving up on the down.

⚠️ **AND THE ARRIVAL BARELY MOVES.** Mean sack round stays at 4.3-6.3 across a 3.5x change in
the floor. The gap curve compresses a little (floor 0.25 reaches ~1 yard by round 6 rather than
round 8) and the *timing of the sack itself* does not.

### ⚠️ The number that actually needs explaining

**The pass rush travels about one yard a round, against a stride of 6.3** — and that is true on
FREE rounds too (0.96-0.99 measured in §11), not only while blocked. So the front moves at
roughly a sixth of human speed whatever is happening to it, and no engaged-drag setting can
touch the free half of that.

⚠️ **DO NOT REACH FOR `SHED_ADVANTAGE` NEXT WITHOUT READING §11's `free%` FINDING.** He is
already free about one round in five at every rating; making him free more often does not make
him faster, and §11 measured that the free round is limited by acceleration (enters a slice at
2.49 yd/s, granted 0.193s of it, zero turn debt, facing 0.812). **The open question is why a
completely unobstructed rusher covers one yard in a round**, and it is upstream of blocking
entirely.

### Suite state after the day's work: 5 failures → 2

```
was  testPassRushQualityDiscriminates      now PASS
     testMostPressureNeverReachesHim       now PASS
     testAnUnblockedBlitzerIsMoreDangerous now PASS
     testPressureRespondsToProtection      now PASS
     testAnOpenReceiverGainsMoreThanACoveredOne   STILL FAILS (5.65, needs 8.14)
new  testADeepDropIsStillMoreDangerous     FAILS (0.001 against 0.0047)
```

⚠️ **THE FOUR RUSH TESTS PASS, AND AT LEAST TWO OF THEM PASS FOR THE WRONG REASON.**
`testPassRushQualityDiscriminates` wants elite > poor × 1.5 and now gets 22.6% against ~0.0%,
which clears the bar by the poor arm being ZERO rather than by the gradient being healthy.
`testMostPressureNeverReachesHim` wants disruption > arrival × 1.3, and arrivals collapsing
makes that trivially true. **Green here is not evidence the rush is right** — the level is
wrong in a way these assertions cannot see, and §12's one-yard-a-round finding is what to fix.

⚠️ **`testADeepDropIsStillMoreDangerous` IS NEW AND IS A CASUALTY OF THE SAME THING.** It
compares a 7-yard drop's sack rate against a 5-yard drop's and gets **0.001 against 0.0047** —
both arms are noise, because the league-average sack rate is now a tenth of a percent. It will
come back on its own when the rush arrives on time; it is not a separate bug.

⚠️ **THE YAC FAILURE DID NOT MOVE** (4.58/7.77 before, 5.65/8.14 now — a ratio of 1.77 → 1.74),
which is the expected result and worth recording: nothing done to the pass rush should have
touched it, and nothing did. It is the carrier model, per §11.


---

## 13. 2026-09-10 — A BLOCK IS A SLOW CLOCK, NOT A FORCE

⚠️ **OWNER, RESTATING THE RULE AND REJECTING MY APPROACH** (2026-09-10): *"I dont want to keep
adding constants and tuning to get to a real life number. I want to train behavior. offensive
lineman need to block a defender, and the defenders need to do whatever they can to get around
or through the block and pursue their objective. It may be an issue of physics, one side being
too strong, distances or timing not right."*

He is right, and §11-§12 drifted: I added a constant (`BEATEN_RECOVERY_SECONDS`) and swept
another (`BLOCK_ENGAGED_FLOOR`). Investigating the physics instead finds the actual defect, and
it is structural.

### `dragOn` scales SECONDS, and `seconds` gates everything

In `moveToward`:

```python
room    = accel * seconds                   # how much his velocity may CHANGE
step    = sp * seconds                      # how far he moves
allowed = turnRateOf(agility) * seconds     # how fast his hips come round
```

`seconds = ROUND_SECONDS * fraction`, and `fraction` is the drag `keep`. So a blocked man is
not pushed, held or slowed — **he experiences less time.** Measured over 4,804 blocked
rounds at rating 80:

| | measured | what a force would do |
|---|---|---|
| speed while blocked | 1.52 yd/s (top 8.40) | — |
| **change in speed per round** | **+0.431 yd/s** | clearly negative |
| **hips turned per round** | **5.0°** (his own rate allows 270°) | free to work |
| facing off the passer | 6.8° | — |

⚠️ **A BLOCK NEVER SLOWS ANYBODY DOWN.** A blocked rusher's speed *rises* half a yard a second
per round. Nothing in the model opposes his motion; the blocker only takes time off his clock.

⚠️ **AND HE CANNOT WORK HIS HIPS — 5° OF 270°, i.e. 98% FROZEN IN ORIENTATION.** This is the
sharper half. **Getting AROUND a block is impossible by construction**: the only exit is the
`SHED_ADVANTAGE` roll, which is "through", as a die. The owner's sentence — *"do whatever they
can to get around or through"* — describes two behaviours and the engine can express neither
as behaviour. That is why the rush is a sequence of thresholds and why every rate off it comes
out as a cliff.

⚠️ **THIS IS ALSO WHY THE PLAN COULD NOT GIVE BLOCKING A `desire`.** §9b of
`ACTIONS_AND_SCRIPTS_PLAN.md` left `PassBlock`, `ProtectPocket` and `RunBlock` without a want
**on purpose**, reasoning that *"the block contest has no way to tell those apart, so building
the want would mean building the mechanism it decides between."* Exactly so. The deferred item
and today's defect are the same item.

### What a force model would have to say

Not a proposal to build blind — the shape, so it can be argued with first:

- A blocker applies a decelerating force along the line between them, sized by the strength
  differential. **Then "one side being too strong" becomes a measurable claim** rather than a
  `SHED_ADVANTAGE` threshold.
- Drag stops gating `turnRateOf`. A held rusher works his hips at his own rate, so **agility
  buys the arc** and getting around the block exists.
- The shed stops being a roll: he is past the blocker when his own motion has taken him past,
  which `_canStillBlock` already tests positionally and which §11 measured as unreachable
  precisely because he could not move.
- ⚠️ **`SHED_ADVANTAGE`, `BLOCK_DECAY_PER_TICK`, `BLOCK_ENGAGED_DRAG` and `BLOCK_ENGAGED_FLOOR`
  are then candidates for DELETION**, which is steps 7 and 8 of the plan (retire the outcome
  dials; delete the distribution fit) reaching blocking.

⚠️ **DO NOT START THIS BY RE-FITTING.** The four constants above were co-fitted across run and
pass, and the fitter's own note records that fitting drag on the run alone once took the sack
rate from 6.18% to 0.21%. A force model changes what they mean, so the fit is downstream of it,
not a way in.


---

## 15. 2026-09-10 — the quarterback reads a different field than the ball lands on

Investigating a 16.9% throwaway rate (real ~3.5%). Two confirmed defects, one refuted
hypothesis, and the refutation is what found the real one.

### ⚠️ 1. THE QUARTERBACK HAS NO VISION ON THE LIVE PATH

`_seenOpenness` — the whole `READ_BLINDNESS` mechanism, and the only source of "he throws
accurately to the WRONG man" — is called **zero times** in production. `_read` has three
branches; both call sites sit in branches production never reaches:

```python
if not PROGRESSION_READ or not order:   # branch A — uses _seenOpenness
if SEQUENTIAL_READ:                     # branch B — returns TRUE openness, RETURNS HERE
                                        # branch C — uses _seenOpenness, unreachable
```

Both flags are True and `initiative_resolver.py:342` passes `order`, so production is always
branch B. ⚠️ **THE UNIT FIXTURE TAKES BRANCH A** (`test_initiative._play` builds its concept
with no `order`), so anything measured through it is measuring code the league does not run —
which I did, and reported, before checking. That is the third time today.

### ⚠️ 2. THE THROW BAR HAS NEVER BEEN REACHABLE — AND IT IS NOT STALE

`DEFAULT_THROW_BAR` is 46.572 against a true-openness distribution of p50 **19.3**, p90
**39.0**. Measured on the production path, **1.1% of reads clear it**, so essentially every
throw in the league comes through the `forced` branch — pressure, or running out of patience —
and never through a read coming open.

⚠️ **MY HYPOTHESIS WAS THAT THE BAR WENT STALE WHEN THE DEFENDER-KEYING FIX TIGHTENED COVERAGE.
IT IS WRONG, AND THE A/B REFUTES IT:**

| | openness p50 | p90 | clears the bar |
|---|---|---|---|
| pre-fix (defender attrs do not land) | 19.7 | 39.3 | **1.07%** |
| current (defender attrs land) | 19.3 | 39.1 | **1.10%** |

Identical. The bar was inert the day it was fitted and is inert now.

### ⚠️ 3. AND THAT IS BECAUSE THERE ARE TWO MODELS OF HOW OPEN A MAN IS

`_resolveCoverage` computes openness **entirely inside `coverage.py`** — `manSeparation` →
`separationAtCatch` → `opennessFrom`, off the `state.defenders` DICT. **It never reads the
field.** So the quarterback chooses his target from a statistical coverage model while the ball
arrives into actual geometry, and neither knows about the other.

⚠️ **THE SAME A/B PROVES BOTH HALVES AT ONCE.** Removing the field's defender attributes left
openness untouched (the read cannot see them) while moving **completions 23.9% → 52.3%** and
**interceptions 10.3% → 2.2%** (the arrival is nothing but them). Two models, one job, and only
one of them decides anything the passer does.

⚠️ This is the recurring fault in its purest form so far, and it subsumes the other two: a bar
tested against a model disconnected from the field cannot be calibrated, and vision applied to
that model would be vision of a field nobody plays on.

### Where to go

**Do NOT re-fit the bar.** It is not a number that drifted; it is a number measuring the wrong
thing. Two candidate directions, and they compose:

1. **The read should look at the field**, the way `resolveArrival` does — openness becomes
   geometry (who is near him, where they are going) rather than a parallel statistical model.
   That deletes the duplicate and makes vision meaningful, because there is then a real field
   to see wrongly.
2. **"How open is open enough" is a WANT, not a league constant** (§14.1e's rule: constants
   describe bodies). A gunslinger throws into a window a careful passer waits on — `instinct`
   and `_undiscipline`, the machinery `Passer.desire` already uses for hold/escape/away.

⚠️ Note the throwaway rate is NOT the `Passer` want: measured, wants ran **hold 5537 / away
365**, so `away` is 6% of decisions against a 17% throwaway rate. Most throwaways come from the
patience fallthrough, which is what an unreachable bar produces.


---

## 16. ⚠️ `realroster_check.py` RUNS 18,000 PLAYS ON IMPORT

It has **no `if __name__ == "__main__"` guard** — the whole pass measurement sits at module
level. `realrun_check.py` does `import realroster_check as RR` for its `P` roster pool, so
**every run measurement silently runs the pass measurement first**, and a three-seed run
baseline runs the 18,000-play pass harness three extra times.

⚠️ **IT ALSO CORRUPTS A NAIVE CAPTURE.** `realrun_check.py 7 | head -4` returns
`realroster_check`'s banner rather than any run number, because the import's output comes
first. That is how a stage-0 baseline came back with no run data in it.

⚠️ **THE SILVER LINING IS WORTH KEEPING**: one `realrun_check.py` invocation yields BOTH
phases, which is exactly what the force-model staging needs. Until the guard is added, capture
with `grep -E "ypc |sack %|completion %|INT % of att|pressure %|YAC mean"` rather than by line
position, and do not run `realroster_check.py` separately — it is already included.

⚠️ **Adding the guard is a one-line fix and will BREAK that convenience**, so whoever adds it
should give `realrun_check` its own explicit call to the pass measurement, or accept two runs.


---

## 17. FORCE MODEL — STAGE 0 BASELINE (`3c30b84`, seed 7)

The numbers every later stage is measured against. Real rosters, one
`realrun_check.py` invocation (which yields both phases — see §16).

**Pass, 18,000 plays**

| | sim | real |
|---|---|---|
| sack % | **1.47** | 7.0 |
| **pressure %** | **10.83** | **35.0** |
| press → sack | 13.59 | 20 |
| completion % | 68.06 | 65 |
| INT % of attempts | 0.70 | 2.3 |
| YAC mean | 7.88 | 4.7 |
| yards / completion | 22.40 | 11.2 |

⚠️ **PRESSURE AT 10.8% IS THE SHARPEST NUMBER ON THE PAGE**, and it is worse than the sack
rate it explains. The rush does not merely fail to FINISH — it barely arrives. Every passing
number downstream inherits it: no pressure means no forced throws, which is most of why
interceptions sit at 0.70% against a real 2.3%.

**Run, 3,000 carries**

```
ypc  5.08 [4.26]   stuffs 15.1% [18%]   20+ 3.4% [2.5%]   4-6yd 10.1% [17%]
p10 -0.3   p25 0.6   p50 1.9 [3.0]   p75 4.9   p90 7.8 [10.0]   max 76
```

⚠️ **THE RUN IS BIMODAL, AND THAT IS THE SAME DEFECT SEEN FROM THE OTHER SIDE.** ypc is HIGH
(5.08) while the median is LOW (1.9 against a real 3.0): too many stuffed carries and too many
long ones, with the honest 4-6 yard band at **10.1% against a real 17%**. A hollow middle is
exactly what "a blocked man cannot be gone around, only shed by a die roll" produces — either
the die says he is still blocked and the carry dies, or it says he is free and nothing is left
in front of the back.

⚠️ **ONE SEED IS NOT A MEASUREMENT** (`realrun_check`'s own docstring): ypc has a seed-to-seed
sd of 0.21, so a ypc delta under ~0.4 is noise. Take two seeds before believing any stage moved
the run.


---

## 18. FORCE MODEL — STAGE 1 TRIED, MEASURED INERT, REVERTED

**The change**: hips turn on the real clock rather than the drag-reduced one. `dragOn`'s share
scales `seconds`, and `seconds` gates `turnRateOf`, so obstruction was slowing a man's CLOCK
rather than slowing HIM. `moveToward` gained `realSeconds=`; `_advanceOnce` passed
`ROUND_SECONDS * slice_`, on the reasoning that a sub-step genuinely is a fraction of a round
while drag and a jam are obstruction wearing time's clothes.

### ⚠️ MY JUSTIFICATION FOR IT WAS FALSE

§13 measured a blocked rusher turning **5.0 degrees a round where his agility allows 270** and
called him "98% frozen in orientation". **That is a misreading.** `allowed` is a CAP and the
turn taken is `min(allowed, diff)` — he was never hitting it. Measured after freeing it, he
turns **3.6 degrees**, i.e. LESS, and his facing sits **6.0 degrees off the passer** either
way. He was turning as much as he wanted to. Facing follows velocity, and his velocity already
points where `RushPasser.target` steers him.

⚠️ **"DEGREES TURNED" AGAINST "DEGREES ALLOWED" IS NOT A CONSTRAINT MEASUREMENT.** To show a cap
binds, measure how often `diff > allowed`, not the ratio of the two.

### And the bands agree it does nothing

| | baseline | stage 1 |
|---|---|---|
| sack % | 1.47 | **1.43** |
| pressure % | 10.83 | **10.64** |
| INT % of att | 0.70 | 0.67 |
| completion % | 68.06 | 68.20 |
| ypc (seed 7 / 11) | 5.08 / 4.66 | 4.98 / 4.87 |
| stuffs (seed 7 / 11) | 15.1% / 15.2% | **14.5% / 13.6%** |
| 4-6 yd | 10.1% / 11.0% | 10.5% / 11.0% |
| p50 | 1.9 | 1.9 |

⚠️ **BOTH SEEDS AGREE ON THE ONE REAL EFFECT, AND IT IS THE WRONG DIRECTION.** Mean ypc is
unchanged (4.87 -> 4.93, inside the documented 0.42 noise) and the 4-6 band barely moves, but
**stuffs fall 1.1pp on both seeds** — away from the real 18%, which this build is already
short of.

⚠️ **THE PASS HARNESS IS DETERMINISTIC** (`realroster_check` runs at import with its own fixed
seed and ignores the CLI arg — see §16), so those small pass moves are REAL, and they are the
wrong way. ⚠️ **QUALIFIED BY §20 — DETERMINISTIC IS NOT INFINITELY SENSITIVE.** A perturbation
that is provably not a behaviour at all (pure floating-point reordering) still moves the sack
rate **0.04pp**, which is exactly the sack move reported here, so that number was never
evidence. The pressure move (**0.19pp against a 0.01pp floor**) and both run seeds' stuffs
still carry the conclusion; the sack column does not. The run moves sit inside the documented 0.42 seed noise. **Reverted.**

### ⚠️ What this leaves standing, which is the useful part

Getting around a block is **not** blocked by orientation. He steers, he faces where he steers,
and the cap never binds. So the block being a TIME TAX RATHER THAN A FORCE is doing all of the
work — §13's other finding, the one that survives — and that is stages 2-4, exactly where the
plan put the real job.

⚠️ **"Hips are never gated by contact" (§14.2, item 4) is still correct and should be
re-applied AT STAGE 4**, where a force model can justify it, rather than before it on a
measurement that does not support it. The patch is small; do not carry it in the meantime.

⚠️ **SECOND WRONG HYPOTHESIS IN A ROW** (the stale throw bar was the first). Both were killed by
measurement rather than by reasoning, which is the process working — but the pattern is that a
number I have not tried to falsify reads as evidence.

---

## 19. FORCE MODEL — STAGE 2: EVERY PLAYER IS A BODY WITH A MASS AND ONE ACCUMULATOR

§14.4 stage 2, and it is **byte-identical** — `realrun_check.py 7` (which yields both phases,
see §16) produced output character-for-character equal to `3c30b84`'s across **18,000 pass
plays and 3,000 carries**, with the same seed stream reaching the same decisions. That is the
whole deliverable: stages 4-6 are measured against this, so a stage that moved the league by
one ulp would make every later measurement a measurement against a moved baseline.

### What landed

| | where | what it is |
|---|---|---|
| `MASS_BY_SLOT` / `massOf(slot, power)` | beside `accelerationOf` / `turnRateOf` | what a body WEIGHS, in pounds, from the position and the man |
| `Actor.mass` | a derived property | so no `Actor(...)` call site had to be touched |
| `Actor.forceX/forceY` + `applyForce` / `clearForces` | the dataclass | **one** accumulator — forces ADD |
| `Actor._integrateForces(seconds, sp)` | consumed inside `moveToward` | `F = ΣF`, `a = F/m`, `v += a·dt`. The `x += v·dt` half was already the mover. |
| the per-slice clear | top of `_advanceOnce` | contact is GEOMETRY, so it is per slice, not per round |

### ⚠️ FOUR DECISIONS INSIDE IT THAT ARE CLAIMS, NOT PLUMBING

**1. The byte-identity is BY CONSTRUCTION, not by measurement.** `_integrateForces`
short-circuits on `if self.forceX or self.forceY`. `v += 0.0` is already identity in IEEE-754,
so the guard buys no arithmetic — it buys the property being *readable off the code* rather
than trusted from a harness. The harness run then confirms it independently.

**2. The integrator runs AFTER the top-speed cap, and that ordering is a physical claim.**
`cap` is what his LEGS can generate — shrunk further by `facingFactor`, and by `arrive` down to
nearly zero for a man standing on his landmark. A hit is not his legs. Clamping an external
push to it would mean a body cannot be driven backwards faster than it can run forwards, and
**cannot be moved at all while standing still** — which is the pin the block model was rejected
for, arriving by a new route. What bounds a pushed body is the force, not his forty.

**3. Mass is derived from the slot, not stored on the Actor.** Two production sites and every
fixture in the suite construct `Actor(...)`; a stored field would have had to be threaded
through each of them, and the ones that were missed would have weighed the default while
looking correct. ⚠️ That is exactly how `blocking`, `passRush`, `coverage`, `elusiveness`,
`vision` and `poise` each went silently inert on this field — a value that never arrives.

**4. The power term is `dragOn`'s own expression, verbatim.** `0.6 + 0.4 * (power / 80)`.
⚠️ **`dragOn`'s `cost *= 0.6 + 0.4 * (other.power / 80.0)` — the line commented "MASS IS
POWER" — is now the same quantity by two names.** When traffic becomes a force at stage 5 that
line must be DELETED, not left standing as a second, informal mass that can disagree with the
first.

### ⚠️ The pre-momentum mover cannot carry a force, and it says so

`MOMENTUM_ENABLED=False` is a scalar-speed model along the line to the target — there is no
velocity VECTOR to push. That branch now calls `clearForces()` explicitly and drops the push,
rather than letting it accumulate silently into the next slice under a model with nowhere to
put it. The league never takes that branch; it survives only as a control.

### Where the contact forces go at stage 4

Between the per-slice `clearForces()` at the top of `_advanceOnce` and the move loop below it.
⚠️ **NOT up in `advance()` beside `_driveTheBlocks`** — those are RATES and fire once a round
(the "rates per ROUND, geometry per SLICE" rule), and a force computed once a round would be
wiped by the next slice's clear.

### Suite

`test_field_state.py` gains `EveryPlayerIsABody` (7 tests): mass ignores the slot's digits
(`ol1`..`ol5` are one body — looking up the raw slot would drop the whole line to the default
and make it weigh a quarterback, silently), a stronger man at a position is heavier, the same
push on two bodies moves them in **exact** inverse proportion to their mass, forces add, a push
is spent once, an empty accumulator touches nothing, and the field clears forces every slice.

⚠️ **Pre-existing failures are unchanged and were verified against `92eb386` by stashing**:
`test_field_state` 6 (coverage leverage ×2, zone ×2, route-break recovery, pursuit angle) and
`test_initiative` 4 (deep-drop danger, pocket presence, YAC open-vs-covered ×2). Same names,
same counts, both before and after. `test_field` 19, `test_initiative_resolver` 29,
`test_picture` 18, `test_momentum` 17, `test_rush` 19, `test_lead_block` 13 all pass.

### ⚠️ Two process notes for stage 3

- **`test_initiative.py` takes 13 minutes.** Budget for it; do not assume a hung run.
- **A stash-and-rerun is the cheap way to prove a failure is pre-existing** — but only with no
  harness in flight, since the next test file to be collected imports the stashed source.

---

## 20. FORCE MODEL — STAGE 3: HIS LEGS ARE A FORCE, AND THE HARNESS HAS A FLOATING-POINT FLOOR

§14.4 stage 3. `moveToward` still computes the same steering — aim the velocity at `u * cap`,
clamp the change to `room = accel * seconds` (or `accel * MOMENTUM_DECEL_MULT` when braking) —
but it no longer writes that change onto the velocity itself. It hands it to the accumulator as
a force (`F = dv / dt * m`) and `_integrateForces` is the only thing on the field that changes
a velocity.

⚠️ **THE POINT IS NOT THE ARITHMETIC, IT IS THAT PUSHING OFF THE GROUND STOPS BEING A
PRIVILEGED MECHANISM.** `sum(F) / m` and `sum(F / m)` are the same number, so composition was
never in doubt; what the accumulator buys is that a sixth contact model can be ADDED to the sum
instead of arriving in a seventh currency. A man driving with his legs while a blocker drives
him is now one addition — which is what makes "one side being too strong" (the owner's own
sentence) a measurable claim rather than a `SHED_ADVANTAGE` threshold.

### ⚠️ THE HARNESS HAS A FLOATING-POINT FLOOR, AND IT IS NOW MEASURED

| | baseline `3c30b84` | stage 3 |
|---|---|---|
| **run, 3,000 carries** | ypc 5.08 / stuffs 15.1% / p50 1.9 | **byte-identical, every line** |
| sack % | 1.47 | 1.51 |
| pressure % | 10.83 | 10.84 |
| INT % of att | 0.70 | 0.71 |
| YAC mean | 7.88 | 7.92 |
| yds / completion | 22.40 | 22.44 |

⚠️ **EVERY ONE OF THOSE PASS MOVES IS ROUNDING, AND THAT IS PROVABLE RATHER THAN ASSUMED.** The
control flow, the clamps and their order are unchanged; the only difference is that `dv` now
makes the trip `dv → dv/dt·m → /m·dt`, and no such round trip is exact in IEEE-754. A few
comparisons flip, the RNG stream for those plays diverges, and the aggregate moves. **The sack
delta is 7 plays in 18,000 — 0.04%.**

⚠️ **SO §18's "THE PASS HARNESS IS DETERMINISTIC, SO THOSE SMALL PASS MOVES ARE REAL" NEEDS A
FLOOR ON IT.** Deterministic means *reproducible*, not *infinitely sensitive*: a perturbation
too small to be a behaviour at all still moves the sack rate by **0.04pp**. Stage 1's reported
sack move was **−0.04pp — exactly the floor**, i.e. it was never evidence of anything. ⚠️ Stage
1's *conclusion* still stands, because it rested on the other two numbers: pressure moved
**0.19pp against a floor of 0.01pp** (19×), and stuffs moved on both run seeds where a pure
rounding perturbation leaves the run phase byte-identical. **Read a pass delta against the floor
now, not against zero.**

⚠️ **AND THE RUN HARNESS IS THE MORE SENSITIVE INSTRUMENT FOR CONTROL-FLOW CHANGES, NOT THE
LESS.** Three thousand carries survived a rounding perturbation with zero flipped plays. Its
weakness is seed-to-seed spread (ypc sd 0.21), which is a different thing entirely — noise in
the POPULATION rather than in the instrument. Two seeds, always.

### ⚠️ TWO LANDMINES FOR STAGE 4, BOTH ALREADY IN THE CODE

Neither can bite today because nothing pushes. Both bite the moment something does, and both
are the same failure — **a body that cannot be moved** — which is precisely what the frozen
block model was rejected for.

**1. The top-speed cap sits BELOW the integrator and will clamp a contact push.** `cap` is what
his LEGS can hold: `topSpeed * facingFactor`, and `arrive` shrinks it to `d / seconds` — nearly
ZERO for a man standing on his landmark. A receiver who has arrived at his spot therefore
cannot be shoved off it, and a rusher cannot be driven backwards faster than he can run
forwards. ⚠️ **DO NOT simply move the integrator below the cap** — that was stage 2's shape and
it lets his own legs escape the clamp, which is a real behaviour change. The cap is a limit on
what his LEGS may ADD, so the fix has to distinguish the self-driven part; which form it takes
is a measurement, not a guess.

**2. `moveToward` returns early when he is already standing on his target** (`d <= 1e-9`), and
that return happens above the integrator, so his accumulated forces are dropped unspent. The
next slice's `clearForces()` then wipes them. A blocked man whose objective is the spot he
occupies is exactly the case this hits.

### Suite

`test_field_state.py` gains `testHisOwnLegsGoThroughTheSameSum` (8 in `EveryPlayerIsABody`).
⚠️ `testTheIntegratorIsForceOverMass` now measures the integrator DIRECTLY rather than through
`moveToward`, because landmine 1 clamps a push that size — a test written through the mover
would have frozen whichever answer happened to ship. Pre-existing failures unchanged: 6 in
`test_field_state`.

---

## 21. FORCE MODEL — STAGE 4: CONTACT IS A FORCE, AND THE RUSH FINALLY DISCRIMINATES

§14.4 stage 4, the first stage that changes behaviour. `dragOn`'s engaged branch is gone and
`resolveContact` is the one law. It reads two bodies and nothing else — no side, no objective
class, no slot — which is §14.1c's test.

### The law, in three parts, none of which branches on a role

| part | what it says | new constants |
|---|---|---|
| **normal constraint** | along the line between them the pair shares one acceleration, `an = (pa − pb) / (ma + mb)` | **none** |
| **normal impulse** | bodies that grab each other do not bounce: they take a common normal velocity, mass-weighted | **none** (restitution 0) |
| **Coulomb friction** | tangential force carried up to `mu × min(pa, pb)`, then they SLIP | **one** (`CONTACT_FRICTION`) |

where each man's press is `pa = mass × accelerationOf(agility, power) × blockRating / 80`.

⚠️ **AN EVEN CONTEST GIVES `an = 0` AND BOTH MEN STOP DEAD ALONG THE NORMAL.** Nobody has to
win. That is a held block falling out of arithmetic instead of out of `SHED_ADVANTAGE`.

### ⚠️ THE CORRECTION THAT MADE IT WORK: A BRACED MAN IS NOT A STEERING PROBLEM

The first build fed the constraint each man's ACCUMULATED drive — his steering force. It was a
disaster and the reason is worth keeping: **the steering model computes the force needed to
REACH A DESIRED VELOCITY, and an anchoring blocker's desired velocity is zero.** He is standing
on the spot he wants to be on, so his accumulated drive is nearly nothing, while the rusher —
aiming at a passer five yards away — brings his whole burst. Measured, the rusher closed **1.23
yards a round** through a man who was supposedly blocking him.

⚠️ **NO STEERING MODEL CAN EXPRESS BRACING.** A man leaning on another is at full exertion and
moving nowhere; "force needed to reach my desired velocity" says that is zero force. So along
the normal each man's own drive is taken back OFF the sum and replaced with what his legs can
put into the ground. Symmetric, so it is still one law: a body in contact pushes, and the
stronger push decides which way the pair goes.

⚠️ **LEG FORCES ARE EXTERNAL TO THE PAIR AND MUST NOT CANCEL.** The brace is feet against the
ground, so `pa − pb` genuinely accelerates both men — two men leaning on each other really can
travel. The FRICTION term is internal (his hands on the other man) and is applied equal and
opposite. Getting that backwards would let a pair manufacture speed sideways out of nothing.

### ⚠️ "WEAK LATERALLY" AND "ZERO LATERALLY" ARE NOT THE SAME THING

§14.2 asked for resistance "strong along the blocker's axis, weak laterally". A bare normal
constraint is strong along it and **exactly zero** across it, and I shipped that first. Measured
against the model it replaced, it **doubled** a blocked defender's sideways travel — **0.79 →
1.69 yards a round, a full stride** — and took the run's stuff rate to **37% against a real
18%**. Going around a block was not merely possible, it was free.

Coulomb friction is the fix and it is the standard contact model rather than a synthesised
behaviour: stick below `mu × N`, slip above it, and which one happens falls out of the numbers.
⚠️ `blocking` rides it for nothing, because `N = min(pa, pb)` already carries `blockRating`.

### ⚠️ 1.0 YARD IS A TORSO, NOT TWO MEN WITH HANDS ON EACH OTHER

Contact was tested at `2 × BODY_RADIUS`, whose own comment calls it "a three-foot-wide man".
Measured on the run, only **53% of engaged ticks had the two men inside it** — the law was
firing intermittently and a blocked man walked free the rest of the time. Contact is now bodies
plus the arms between them, ⚠️ **which is the first thing in either engine ever to read
`reach`** — a core-5 attribute every player is generated with and nothing consumed. §14.2's own
list of surviving parameters names it. At neutral reach the range is **1.75 yards**.
⚠️ Neither harness passes `reach` yet, so every arm is currently neutral; that is a plumbing
gap, not a reason to write the length as a constant.

### The bands

| | baseline `3c30b84` | stage 4, no friction | **stage 4** | real |
|---|---|---|---|---|
| **sack% by rusher tercile** | 1.19 / 1.53 / **1.70** | 1.90 / 3.43 / 5.04 | **1.82 / 3.16 / 4.42** | — |
| sack % | 1.47 | 3.46 | **3.13** | 7.0 |
| pressure % | 10.83 | 15.19 | **13.21** | 35.0 |
| press → sack | 13.59 | 22.74 | **23.72** | 20.0 |
| completion % | 68.06 | 68.65 | **67.53** | 65.0 |
| INT % of att | 0.70 | 0.79 | **0.76** | 2.3 |
| YAC mean | 7.88 | 8.32 | **7.34** | 4.7 |
| **stuffs** | 15.1 | 37.0 | **18.3** | **18.0** |
| 20+ | 3.4 | 1.6 | **2.0** | 2.5 |
| ypc (seed 7 / 11) | 5.08 / 4.54 | 2.74 | **3.25 / 4.15** | 4.26 |
| 4-6 yd band | 10.1 | 8.3 | **9.0** | 17.0 |
| p50 | 1.9 | 0.8 | **1.6** | 3.0 |

⚠️ **THE HEADLINE IS THE TERCILE ROW, NOT THE SACK RATE.** A rusher's quality used to buy a
**1.43x** spread in sacks; it now buys **2.43x**. The plan warned that the sack RATE at this
point measures a threshold rather than a behaviour, and the tercile spread is the number that
says the rush became a contest.

⚠️ **AND THE QB-PRESENCE COLUMN WAS INVERTED WITHOUT FRICTION AND IS CORRECT WITH IT.** Baseline
1.68 / 1.52 / 1.07, no-friction **3.03 / 3.54 / 3.68 (an elite pocket presence sacked MOST)**,
final 3.22 / 3.15 / 2.97. That inversion is the sharpest single piece of evidence that the
zero-friction version was wrong, and it is not visible in ypc or the sack rate.

⚠️ **WHAT DID NOT IMPROVE: the run's MIDDLE.** Stuffs and the 20+ tail both landed on target and
the median (1.6 against a real 3.0) and the 4-6 band (9.0 against 17.0) did not. The hollow
middle is the oldest open item on this branch and stage 4 did not touch it. **Do not fit it
here** — calibration is stage 8, and §14.4 records that fitting drag on the run alone once took
the sack rate from 6.18% to 0.21%.

### ⚠️ `_driveTheBlocks` WAS SUSPECTED AND IS INNOCENT — MEASURED

The obvious theory for the run regression was that `_driveTheBlocks` (direct position writes on
a running play) was now double-counting against the contact force. **It is not**: removing it
moved ypc **2.74 → 2.87** and stuffs **37.2 → 39.7**, i.e. slightly the WRONG way. The cause was
entirely the missing friction and the too-tight contact range. Do not delete it at stage 5 on
the double-count theory; delete it on its own merits.

### ⚠️ The two landmines from §20 are cleared

`moveToward` no longer drops a standing man's forces (`_driftOnForce`), so a man whose objective
is the spot he occupies can still be pushed off it. The top-speed cap still sits below the
integrator — **but the brace now makes that harmless for a block**, because the contest is
settled in force before anyone integrates. It will matter again for a COLLISION at stage 5.

### The mover is split, and that is the structural change

`moveToward(defer=True)` banks a man's drive and stops; `stride()` finishes once contacts are
resolved. **Accumulate → resolve → integrate**, which is the order any physics engine runs in.
Nobody can integrate until everybody has accumulated, because a contact is decided by what BOTH
men are pushing with. `_place()` is the shared tail (hips, then displacement).

### Suite

Two tests in `test_field_state.py` asserted the model that was deleted and were rewritten:
- `testAndTheStrideCostIsWhereTheBlockLives` → **`testTheManOnHimIsNoLongerDragAtAll`**. It
  required `dragOn` to take 65% of a blocked man's stride, i.e. it pinned the block being a slow
  clock.
- `testEngagementImpedesAPlayerRatherThanPinningHim` → **`testABlockIsAForceBalanceRatherThanAPinOrATax`**.
  ⚠️ **This test has now been wrong in both directions and the pair is instructive**: it first
  asserted a blocked man does not move at all (the pin the owner rejected), was flipped to
  assert he creeps forward through the man on him (the drag model — a block as a fractional tax,
  so he always makes SOME ground however badly he is beaten), and neither is a contest. It now
  pins that head-on into an equal man goes nowhere, into a weaker one goes through, and lateral
  is his own. ⚠️ Writing it cost a sign error worth remembering: **he rushes toward SMALLER x**,
  so progress is a fall in x and the raw delta reports a won rep as a loss.

Pre-existing failures unchanged: `test_field_state` 6, `test_initiative` 4, `test_ball_flight` 1.

---

## 22. STAGE 5a — `_pocketDrift` DELETED, AND THE BRACE BECOMES CONDITIONAL ON INTENT

Two changes. The first is free; the second is the prerequisite for pointing the one contact law
at the whole field, and it was found by trying to.

### 1. `_pocketDrift` is gone, with `POCKET_GIVE_PER_TICK` and `POCKET_FLOOR`

It wrote the pocket collapsing BY HAND — yards of give per tick off a rating difference —
because `advance` used to pin an engaged pair and frozen men cannot walk backwards. They are not
frozen: `resolveContact` gives the pair one shared acceleration, so a rusher who out-presses his
blocker walks them both in and one who is out-pressed goes backwards. **The collapse is the
contest now rather than a scripted consequence of it.**

⚠️ **It was already dead on every path** (runs zeroed it explicitly, `BLOCK_AS_IMPEDIMENT`
zeroed the rest), so the deletion is byte-identical — verified, 1,200 carries identical to the
digit. ⚠️ It does change the frozen `FLOOS_BLOCK_IMPEDIMENT=0` control, which loses its pocket
collapse; that control is explicitly unmaintained and its constants were fitted against physics
that no longer exists.

### 2. ⚠️ AN UNCONDITIONAL BRACE CANNOT BE POINTED AT THE WHOLE FIELD

Stage 4 had both men press at full leg force toward each other whenever they touched. That is
right for two men who are both pressing and **wrong for two who merely touch**: a heavy man
standing beside a light one would accelerate the pair along for no reason at all. Every later
item in stage 5 widens the pair set, so the condition has to exist first.

The condition is **intent**: `pressingInto(m, n)` = how much of his target direction points at
the other body, and his press is scaled by it. §14.1c allows exactly this — role decides where
a man is trying to go and nothing else. ⚠️ **It is INTENT, not his accumulated force**: an
anchoring blocker's steering force is nearly zero, so its direction is whatever rounding leaves
behind.

⚠️ **ARMS ARE EXTENDED FOR SOMEBODY, NOT PERMANENTLY**, so the contact range scales by the same
term: `2·BODY_RADIUS + arms_a·intoB + arms_b·intoA`. A man reaching for you holds you off at
arm's length; a man running past has his arms running too. Without this, two men jogging past
each other at 1.75 yards is a collision.

### ⚠️ THE MEASUREMENT THAT ALMOST SENT ME THE WRONG WAY

Measured on the RUN path over 13,000 pairs, a blocker's intent points at his man with a median
`n·w` of **+0.90** (92% past +0.5). Good. Then the unit fixture failed — the blocker pressed at
**exactly nothing** — and the obvious conclusion was that the gate was wrong.

⚠️ **It was the FIXTURE.** A run blocker drives THROUGH his man; a pass blocker sets BETWEEN his
man and the passer, so hand-placing the blocker already at that spot left `blockSpot` aiming him
BACKWARDS, away from the man he was blocking. Measured on the real pass path: **p50 +0.74, 71.8%
past +0.5, 5.6% away.** Production was fine on both paths the whole time.

⚠️ **THAT IS THE UNIT-FIXTURE-TAKES-A-DIFFERENT-PATH TRAP (§15) FOR THE FOURTH TIME ON THIS
BRANCH.** The rule that keeps paying: *check which path a fixture exercises before believing
what it says about the league.* The test now drives both men with explicit targets, so it
measures the CONTACT LAW rather than `PassBlock`'s aiming — which is what a unit test of a
contact law should do.

⚠️ **AND THE RUN/PASS DIFFERENCE IS REAL AND WORTH KEEPING IN MIND**: the two kinds of blocker
have genuinely different intent geometry, and any future gate written on intent has to be
checked against both paths, not one.

### Bands

| | baseline | stage 4 | **stage 5a** | real |
|---|---|---|---|---|
| sack % | 1.47 | 3.13 | **3.75** | 7.0 |
| pressure % | 10.83 | 13.21 | **15.01** | 35.0 |
| press → sack | 13.59 | 23.72 | **24.99** | 20.0 |
| completion % | 68.06 | 67.53 | **66.86** | 65.0 |
| INT % of att | 0.70 | 0.76 | **0.99** | 2.3 |
| YAC mean | 7.88 | 7.34 | **7.16** | 4.7 |
| ypc | 5.08 | 3.71 | **3.97** | 4.26 |
| stuffs | 15.1 | 18.3 | **17.3** | 18.0 |
| 20+ | 3.4 | 2.0 | **2.5** | 2.5 |
| 4-6 band | 10.1 | 9.0 | **8.9** | 17.0 |
| p50 | 1.9 | 1.6 | **1.6** | 3.0 |
| sack% by rusher | 1.19/1.53/1.70 | 1.82/3.16/4.42 | **2.30/3.40/5.55** | — |
| sack% by QB presence | 1.68/1.52/1.07 | 3.22/3.15/2.97 | **4.06/3.79/3.28** | — |

Every line moved toward football or held. The QB-presence spread widened from 1.08x to 1.24x in
the correct direction, and 20+ runs landed exactly on 2.5.

⚠️ **The run's middle STILL has not moved** (p50 1.6 against 3.0, the 4-6 band 8.9 against 17.0).
Three stages have now left it alone. It is the oldest open item on the branch and it is not a
blocking problem — do not keep expecting a contact change to fix it.

---

## 23. ⚠️ STAGE 5b BLOCKED: TRAFFIC DRAG AND THE TACKLE ARE THE SAME EVENT — TRIED, MEASURED, REVERTED

Item 2 of stage 5 is "delete traffic drag, widen the one contact law to every body". It was
built (`_resolveContacts` over all pairs, `dragOn` deleted) and **reverted**, because it cannot
be landed before item 5. §14.1d said *"settle what physically ends a play before stage 5, not
during it"*; this is the concrete reason, measured.

### The A/B, on the run, 1,200 carries each

| pair set | ypc | stuffs | **4-6 band** | p50 |
|---|---|---|---|---|
| **stage 5a** (engaged pairs only, `dragOn` for the rest) | **3.89** | **17.6%** | **8.4%** | 1.6 |
| every body, carrier included | 1.67 | 31.6% | 8.2% | 0.6 |
| every body, carrier excluded | 3.54 | 11.2% | **14.0%** | 1.9 |
| opposing sides only, carrier included | 3.84 | 11.0% | **13.8%** | 2.0 |
| opposing sides only, carrier excluded | 4.62 | 8.6% | **14.1%** | 2.2 |
| carrier keeps `dragOn`, everyone else on contact | 2.95 | 11.2% | 10.6% | 1.5 |
| *real* | *4.26* | *18.0%* | *17.0%* | *3.0* |

### ⚠️ THE FINDING WORTH KEEPING: THE HOLLOW MIDDLE IS TRAFFIC, NOT BLOCKING

**The 4-6 yard band goes 8.4% → ~14% in EVERY widened variant** (real 17%), and the median
moves 1.6 → 1.9-2.2. That is the first movement on the hollow middle in three stages of blocking
work, and it says plainly where the missing middle comes from: **bodies in the way, resolved as
bodies.** Do not keep expecting a better block contest to produce it — measured, it does not.

### ⚠️ AND WHY IT CANNOT SHIP YET

**A body in the ball carrier's path is a TACKLE, and the contact law cannot tell the two apart.**

- Include the carrier and the rigid constraint **walls him**: every defender who touches him
  stops him dead before `contestCarrier` rolls at all (ypc 1.67, stuffs 31.6%). Contact is doing
  the whole of tackling, with no way to break free.
- Exclude the carrier *and* delete his traffic drag and **nothing obstructs him at all** — he
  runs a crowded box untouched (stuffs 8.6-11.2% against a real 18%).
- Keep `dragOn` alive for the carrier alone and it is two models on one job, and it measures
  worse than either (ypc 2.95, and the 4-6 band gives most of its gain back at 10.6%).

⚠️ **SO THE ORDER IN §14.4 IS WRONG IN ONE PLACE.** It lists `contestCarrier` LAST within stage 5
because it is the riskiest. It is the riskiest, and it is also a **prerequisite** for the item
listed first: traffic drag cannot be deleted while the carrier's own contact has nowhere to go.
⚠️ **Do the tackle FIRST, then traffic, the jam and `_driveTheBlocks` fall out behind it.**

### What the tackle has to answer before this can be retried

§14.1d's ruling stands — the roll may stay, its inputs may not — and this adds a requirement it
did not name: **the contact must slow the carrier without stopping him.** Concretely the same
collision has to produce (a) an impulse that costs him speed and changes his line, and (b) a
separate question of whether the man holds on. The rigid normal constraint is the wrong primitive
for (a) on a moving carrier: it conserves the pair's momentum and therefore parks them together.
A hit is an impulse plus a grip roll, not a constraint.

⚠️ **The staging gate is legitimate, the law is not gated.** `resolveContact` still reads two
bodies and nothing else; what is staged is which pairs are handed to it. Stage 4 handed it
engaged pairs; the next stage hands it everybody, and the carrier is the last one in, not the
first one out.

---

## 24. STOP POINT — THE TACKLE AS A COLLISION: BUILT, MEASURED, PARKED ON `wip/tackle-as-collision`

⚠️ **`feature/honest-kinematics` IS AT `10e12ac` AND IS CLEAN.** The tackle rewrite is on
**`wip/tackle-as-collision`** so it does not have to be written twice. It is structurally right
and its bands are not landed — read this section before picking it up, and do not merge it.

### What is built there, and is worth keeping

| | |
|---|---|
| `collide(tackler, carrier)` | perfectly inelastic momentum exchange along the line between them; returns **(impulse delivered, momentum still sliding ACROSS him)**. The hit lands whether or not the hold does. |
| `tackleOdds` | `hold / (hold + fight)` — hold = impulse × how squarely he arrived × his tackling; fight = the slip momentum × his power |
| deleted | `TACKLE_AT_EVEN`, `TACKLE_SWING`, `BREAK_YARDS_BOUGHT`, `BREAK_SPEED_COST` |
| `reachBetween` | extracted, so the contact range has one definition |

⚠️ **A RATIO, NOT A DIFFERENCE, IS WHAT REMOVES THE ADDITIVE CONSTANT.** Both sides are a
reduced mass times a RELATIVE speed, so they are commensurable, the form is dimensionless and
bounded in [0,1], and it sits at 0.5 at parity without anybody choosing where parity is.

⚠️ **THE WAY OUT OF A TACKLE IS SIDEWAYS, AND THAT IS NOT A STYLE CHOICE.** The inelastic
exchange zeroes the relative NORMAL velocity by construction, so every bit of relative motion
the two men have left is tangential — the carrier sliding across the arms. Comparing the impulse
against the carrier's ABSOLUTE momentum instead (a reduced mass against a full one, a difference
against a total) measured **ypc 12.04 with a p90 of 75 yards**.

⚠️ **`agility` DELIBERATELY LEFT THE CONTEST.** The old `elusive` blended it with power, which
made quickness a way to survive a hit already taken. Quickness is for NOT taking it — `electMove`
and the geometry. Power is what fights out of a hold.

### Every arm measured (1,200 carries; real ypc 4.26 / stuffs 18.0% / 4-6 17.0% / p50 3.0)

| | ypc | stuffs | 4-6 | p50 |
|---|---|---|---|---|
| **stage 5a, old tackle (what is on the branch)** | **3.89** | **17.6%** | 8.4% | 1.6 |
| new tackle, absolute-momentum fight | 12.04 | 8.4% | 9.7% | 2.0 |
| new tackle, slip fight (as parked) | 7.37 | 6.1% | 7.7% | 1.7 |
| …blocked relief 0.50 | 5.29 | 22.2% | 6.5% | 1.1 |
| …blocked relief 0.00 | 4.38 | 29.2% | 5.4% | 0.8 |
| carrier joined `_resolveContacts` | 20.85 | 14.5% | 5.2% | 2.2 |

### ⚠️ THE DIAGNOSIS — AND IT IS NOT A CALIBRATION PROBLEM

**1. The angle is counted twice.** `tackleQuality`'s leverage term measures how squarely the
tackler is in the carrier's path; the closing/slip split of the collision measures the same
thing again. §14.1d said keep `tackleQuality`, written before the collision existed. Its
*control* half (how much of the tick he had left) is not redundant; its *leverage* half now is.
**That is the first thing to test** — it was the next measurement when the session stopped.

**2. Most tackle attempts in this sim are glancing, and the model is correctly reporting it.**
Measured over 1,837 attempts: closing speed p50 **2.55 yd/s** against a carrier speed p50 4.15,
and the tackler is NOT gaining at all on **24.5%** of them. The old expression paid ~0.87 ×
quality regardless; the new one prices the approach. ⚠️ **If defenders take bad angles, the fix
is `PursueBall`, not the odds.** Do not inflate the odds to hide it.

**3. 83.2% of tackle attempts are made by a BLOCKED defender**, and the physics does not yet
separate them — measured, `hold/(hold+fight)` is 0.299 for blocked men and 0.306 for free ones.
Their closing speed does differ (1.73 vs 3.15), and it washes out. So `BLOCKED_TACKLE_RELIEF` is
still load-bearing and still synthetic, and no setting of it works: 0.94 leaves the carrier free
(ypc 6.8), 0.00 lets held men make 29% of carries a stuff.

**4. ⚠️ AND THE CARRIER CANNOT SIMPLY JOIN THE CONTACT SYSTEM — THE RANGES DISAGREE.** Contacts
resolve in `_advanceOnce` **before anyone moves**, at an arm's-length reach; the contest resolves
in `onStep` **after**, on the swept `closestApproach` within `CONTEST_RADIUS` (2.289). A carrier
covers four to six yards in a tick, so detecting his contact at the start-of-slice position is
the knife edge this file warns about everywhere else. Wiring him in gave **ypc 20.85** because
most defenders had no recorded hit at all. **Two ranges and two moments for one event.**

### Three candidate directions, in the order I would try them

1. **Drop the leverage half of `tackleQuality`** (`TACKLE_LEVERAGE_WEIGHT = 0`) so the angle is
   priced once, by the collision. Cheapest test, and it was the next one queued.
2. **Give the contact system a swept test** so the carrier can join it honestly — `closestApproach`
   inside `resolveContact`, or resolve contacts after movement. That is the only way §23's
   traffic work and this both land, and it is the real prize: widening moved the 4-6 band
   **8.4% → 14%** against a real 17%.
3. **Fix the approach, not the odds.** If closing speed stays at p50 2.55 yd/s the tackle is
   honestly weak, and `PursueBall`'s pursuit angle is where that lives.

⚠️ **DO NOT re-fit `BLOCKED_TACKLE_RELIEF` to rescue a form.** It is one of the constants §14.3
expects to delete, and every setting of it was measured above — it is not a free parameter that
happens to be untuned, it is a symptom of the block not yet keeping a held man off the ball.

---

## 25. ⚠️ THE FRONT HAD NO HOLE IN IT, ARITHMETICALLY — AND 97% OF TACKLES FOR LOSS WERE MADE BY BLOCKED LINEMEN

The tackle session's real finding, and it is not about the tackle. Still on
**`wip/tackle-as-collision`**; `feature/honest-kinematics` is untouched.

### What four dead hypotheses bought

All killed by measurement, in order, and each one narrowed it:

| hypothesis | result |
|---|---|
| the angle is double-counted, so drop `tackleQuality`'s leverage half | **dead** — ypc 7.37 → 8.46, worse |
| the gate is too wide, so use arm's reach instead of `CONTEST_RADIUS` | **dead as a fix** — ypc 20.17, stuffs 0.5%. It IS a real two-range defect; it is not the binding one |
| defenders never reach the carrier | **dead** — somebody gets inside arm's reach on 97% of carries |
| the blocker does not mirror his man, so the hole shuts | **dead alone** — mirroring moved lateral flow 1.56 → 1.48 and the 4-6 band 8.4% → 10.2% |

⚠️ **AND ONE OF MY OWN MEASUREMENTS WAS LYING TO ME FOR THE WHOLE SESSION.** `runprobe.py`'s
`touching` column compares against `FS.CONTACT_DISTANCE`, a constant I deleted — so it silently
fell back to 1.0 while the real range is `reachBetween` (1.35-1.75), and every "touching 12-19%"
reading in this session's run probes was measuring the wrong bar. Instrumented properly, **85%
of engaged pair-slices are inside the contact law's reach.** The contact was working the whole
time. ⚠️ A probe that reads a constant by `getattr(..., default)` keeps returning a number after
the constant is gone.

### ⚠️ THE HISTOGRAM IS WHAT FOUND IT, AND PERCENTILES HAD BEEN HIDING IT

| yards | sim | real |
|---|---|---|
| ≤ -1 | **1.3%** | 8.0% |
| [0,2) | **57.3%** | 21.0% |
| 4-6 | 8.4% | 17.0% |
| 10-19 | **0.7%** | 12.0% |
| 20+ | 2.6% | 2.5% |

Three stages of blocking work had been read through `ypc / stuffs / p50 / p90`, and ypc 3.89
against a real 4.26 looks close. The histogram says the sim piles **57% of carries into the
first two yards** and has **almost nothing between 10 and 19**. ⚠️ **Plot the distribution, do
not sample it** — `stuffs 17.6%` (a `y <= 0` count) looked healthy and was hiding both.

### ⚠️ AND THE CAUSE IS GEOMETRY, NOT ODDS

Asking *who* ends each carry, which I had not done:

> **Of every carry that LOSES yardage, 97% is tackled by a BLOCKED defensive lineman.** 56% of
> the 0-2 yard band likewise.

⚠️ **THIS ENGINE HAS FIXED THAT EXACT DEFECT ONCE BEFORE** — the note on `TACKLE_FLOOR` records
*"58.9% of all tackles and 94.6% of tackles FOR LOSS were made by a defender with a blocker on
him"* — and it came back **by a new route**: as geometry rather than as a probability floor, so
the old guard (`BLOCKED_TACKLE_RELIEF`) never saw it.

**The front has no hole in it, and the arithmetic is three lines:**

- the five linemen align **2.2 yards** apart (`DEFENSE_ALIGNMENT`)
- a carrier needs `2 × (BODY_RADIUS + arms)` = **2.75 yards** between two centres to pass
  without entering somebody's reach
- 2.2 < 2.75, so **every gap is covered from both sides and no hole can fit**

So the back could not get through the front without being reachable by a man who was already
blocked — and the branch's healthy-looking 17.6% stuff rate was that, not run defense.

### The fix, and what it does: ONE PAIR OF ARMS

`Actor.armsOn` — whose body his hands are on. A man commits his arms to the one body he is
driving into hardest and within reach of; **for everybody else he is a BODY IN THE WAY, not a
tackler.** A lineman two-hand-fighting a guard cannot also wrap a back going by.

⚠️ **DERIVED EVERY SLICE FROM THE GEOMETRY, NEVER ASSIGNED.** That is §14.1d's fallback for
`engagedWith` arrived at from the other side: it is an observation about contact rather than an
input to it, so a man who comes off a block has his hands back the moment the geometry says so.

**Measured (1,200 carries), with the new tackle and a mirroring blocker:**

| | before | **arms rule** | real |
|---|---|---|---|
| [0,2) | 40.9% | **21.9%** | **21.0%** |
| 4-6 | 8.4% | **15.7%** | **17.0%** |
| p50 | 1.6 | **3.5** | **3.0** |
| stuffs | 17.6% | **0.1%** | 18.0% |
| 10-19 | 0.7% | 2.2% | 12.0% |
| p90 | 6.6 | **75.0** | 10.0 |

⚠️ **THE MIDDLE OF THE DISTRIBUTION IS RIGHT FOR THE FIRST TIME ON THIS BRANCH** — and both
tails are now wrong, which is a different and better problem to have. It is NOT shippable.

### The two remaining holes, named

**1. NOTHING HAPPENS BEHIND THE LINE (stuffs 0.1% against 18%).** With his arms busy a blocked
lineman cannot make the tackle, and nothing replaces him: real stuffs come from **penetration** —
a lineman who BEATS his block and arrives in the backfield free. Shed linemen can tackle under
this rule (they appear in the split), there is just almost no penetration to convert. ⚠️ That is
the shed, which is stage 6, and it is now the thing gating the run's left tail.

**2. 23.4% OF CARRIES GO 7+ YARDS AND 40% OF THOSE ARE NEVER TACKLED AT ALL.** The secondary
cannot run anybody down, which is why p90 is 75 (a touchdown) rather than 10. Pursuit — the
angle a chasing defender takes — is the third direction §24 named and has not been touched.

⚠️ **Do not attack these by re-weighting the tackle.** Fifteen arms of tackle-odds measurement
are recorded in §24 and above; none of them moved the histogram's shape. The shape came from one
geometric rule.

---

## 26. THE OWNER'S TACKLE MODEL, BUILT — AND THE RUN GAME BOTTOMS OUT AT BLOCKER INTENT

Owner, 2026-09-11: *"a solid tackle requires the defender be square to the runner, their body
free to drive through the runner, and arms free to wrap them up. so arms is definitely part of
it. a defender engaged in a block mostly cant do much more than get one arm on the runner, thats
an arm tackle, and the runner with sufficient power should be able to run through it."*

Built on `wip/tackle-as-collision`. Three requirements, each graded:

| requirement | where it lives |
|---|---|
| **square** to the runner | `tackleQuality`'s leverage term — already existed, kept |
| **body free** to drive through | `1 - armsCommit`, from the contact geometry |
| **arms free** to wrap | the same term, floored at `ARM_ONLY_TACKLE` — he always has one arm |
| the runner **runs through** it | `fight` carries his `power`; an arm tackle is a quarter of a hit |

⚠️ **AND IT CORRECTED A REAL ERROR IN WHAT I HAD BUILT.** §25's arms rule was a GATE: arms busy →
torso-only reach → a blocked lineman could not touch the carrier at all. The owner's model is a
GRADE: he gets an arm on him. Gating made him *absent from the gap* rather than *weak in it*, and
that is why stuffs fell to 0.1% — nothing touched the back at the line. One arm reaches as far as
two, so commitment now grades what the contact can DO, never how far it reaches.

⚠️ **THREE FITTED CONSTANTS DELETED FOR ONE PHYSICAL ONE.** `TACKLE_FLOOR` (0.06),
`BLOCKED_TACKLE_RELIEF` (0.94) and `BLOCKED_AT_EVEN` (0.864) were three separate answers to one
question — how much of a tackler is left when a blocker has hold of him — asked as a probability
floor, a relief multiplier and a centring point. `ARM_ONLY_TACKLE` answers it once. The puncher's
chance needs no floor because **the arm IS the puncher's chance**. The whole engaged-relief block
inside `contestCarrier` went with them: it was a second copy of the block contest, living inside
the tackle, re-deriving something the contact law already knows (`armsCommit`).

### ⚠️ A REAL BUG IN THE BLOCK'S FRICTION, FOUND ON THE WAY

`grip = CONTACT_FRICTION * min(pa, pb)`. Coulomb friction is `mu x N`, and N is the normal force
the contact actually transmits (`ma * an - pa`, which the solve above already produces). Using
the smaller of the two PRESSES meant **a man who was not pressing back got almost no friction
applied to him** — which is exactly the man sliding across his blocker's face, since a defender
flowing to the ball aims at the BALL and barely presses into the blocker at all. A blocker's grip
does not depend on his man pushing back. Fixed; it is correct either way, and it is **not** the
lever (see below).

### ⚠️ NO HOLE EVER OPENS. NOT ONCE.

The measurement that ends the run-game investigation, over 400 carries:

| | |
|---|---|
| daylight at the aiming point (nearest front defender), tick 1 / 2 / 3 | **0.56 / 0.21 / 0.18 yards** |
| share of ticks with room for the carrier to fit (1.38 yd) | ⚠️ **0.0%** |
| a blocked defender's travel **toward** the hole | **+0.975 yd/tick**, toward on 78.8% of ticks |

⚠️ **AND IT IS NOT THE DEFENDER SLIPPING PAST HIS BLOCKER — THE PAIR WALKS TO THE BALL
TOGETHER.** Proven two ways. Grip is **provably inert** on it: sweeping `CONTACT_FRICTION` from
0.4 to 3.0 leaves the flow at +0.96..+0.98 and daylight at 0.24 with 0.0% room, which is what
must happen, because friction is INTERNAL to a pair and can redistribute their motion but never
move the pair. And measured directly: **both men travel toward the hole on 73.4% of ticks**
(defender +0.975, blocker +0.876) with their separation growing only +0.297 yd/tick.

**The blocker's intent tracks his man, so his man leads him to the ball.** Nothing in the physics
can stop that, by construction — and nothing should. A blocker who holds a SPOT seals a hole; a
blocker who holds a MAN gets walked out of the play while still technically blocking him.

### ⚠️ SO THE RUN GAME BOTTOMS OUT AT STAGE 7, NOT AT THE CONTACT LAW OR THE TACKLE

That is the session's conclusion and it is now measured rather than argued. Everything the run
band does wrong — the 0-2 pile, the missing 4-6, the fake stuffs, the tackle model's refusal to
land at **any** of the ~20 settings recorded in §24-§26 — follows from a hole that never exists.
And the hole is a question about what a blocker WANTS, which §14.4 put at stage 7 (*"`PassBlock` /
`ProtectPocket` / `RunBlock` get a `desire` — set-and-mirror vs strike"*).

⚠️ **DO NOT attack it by re-weighting the tackle, the friction or the reach.** Those are swept and
recorded: the tackle odds across fifteen arms, `CONTACT_FRICTION` across an 8x range, `ARM_REACH`
across four values, `BLOCKED_TACKLE_RELIEF` across three. **None of them moves the daylight off
0.0%.** One thing will: a blocker whose target is the ground he is defending rather than the man
in front of him.

⚠️ **AND A MIRRORING BLOCKER IS NOT THAT** — it is the opposite, and it was measured: pinning
`RunBlock.target` to the defender's own position made the pair migration slightly WORSE on the
gap (+0.876 is already the real target's behaviour). Seal, not mirror.

---

## 27. ⚠️ RUN BLOCKING AIMS ITS MAN AT THE BALL — AND LEVERAGE IS WON ON THE APPROACH, NOT AFTER CONTACT

Owner, 2026-09-11, two rulings that are NOT the same job and must not be collapsed:

> *"a blockers intent is to MOVE the person they are blocking, they want to move them out of the way."*
>
> *"thats run blocking though. pass blocking is different, its protection, keep them away from the pocket and the QB."*

So **run blocking is DISPLACEMENT and pass protection is INTERPOSITION.** `PassBlock`'s docstring
already says the second ("stay between him and the passer") and measures correctly — a pass
blocker's intent points at his man with a median `n·w` of **+0.74** and blocks hold. ⚠️ **Nothing
in this section applies to pass protection**; applying a displacement aim there would be a
blocker trying to drive a rusher somewhere instead of standing in his way.

### ⚠️ 1. THE LIVE RUN-BLOCK AIM DRIVES HIS MAN AT THE BALL

`RunBlock.target`, live branch:

```python
vx, vy = carrier.x - dx, carrier.y - dy                 # from his man TOWARD THE CARRIER
return (dx + vx / n * DRIVE_YARDS_PER_TICK, dy + vy / n * DRIVE_YARDS_PER_TICK)
```

The away-from-the-gap DRIVE aim still exists — on the branch taken only when there is no carrier
or the frozen model is on, i.e. **never in the league.** ⚠️ And the class docstring still
describes the dead branch: *"The aiming point is through him, away from the gap the back is
running to, which is what a drive block IS."*

⚠️ **IT WAS REPLACED FOR A REASON THAT IS NO LONGER TRUE.** The comment records it: *"once he
works toward the carrier the blocker aiming at a gap falls behind him, and the pair comes
apart... run blocks held 56% of ticks under the freeze and 33% once the defender could move."*
Targeting was being used to keep two men together because the physics could not. **The contact
holds them now** — restoring the drive aim measured blocks held at **78%**, not 33%. The
objection is dead and the aim should come back.

Measured, 700 carries: drive-at-the-ball **ypc 8.88 / stuffs 2.4%** against drive-out-of-the-way
**ypc 4.78 / stuffs 38.6%**. Not landable on its own — it overshoots hard — because of the next
finding.

### ⚠️ 2. A PRESS ONLY PUSHES ALONG THE LINE BETWEEN TWO BODIES, SO POSITION DECIDES DIRECTION

This is the one that explains the run game, and it makes intent almost irrelevant:

| | |
|---|---|
| blocker is on the GAP SIDE of his man (has leverage) | **29% of ticks** |
| which way the press actually moves him (mean) | **−0.27 yards, INTO the hole** |

⚠️ **HE IS ON THE WRONG SIDE 71% OF THE TIME, SO HE DRIVES HIS MAN INTO THE GAP NO MATTER WHAT
THE AIM SAYS.** A contact force acts along the normal between two bodies — that is the whole
reason the block model is parameter-free — and the corollary is that **where a blocker stands is
the only thing that decides which direction he can move anybody.** Writing a better aiming point
cannot fix a man standing on the wrong side.

`blockSpot` is a pure intercept: `interceptSpot(a, d)`, where his man WILL be. **There is no
leverage term anywhere in blocking.** ⚠️ The engine HAS the idea — `MAN_LEVERAGE_YARDS = 1.0`,
*"how far to one side he shades when he has leverage"* — and it exists only for coverage.

### ⚠️ 3. AND LEVERAGE CANNOT BE TAKEN AFTER CONTACT — MEASURED, IT GETS WORSE

Shading the engaged blocker's aim to the gap side drove gap-side leverage **DOWN**, 29% → 24% →
21% → 19% as the shade grew 0.5 → 1.0 → 1.6 yards. The reason is the contact law itself: to get
around to his man's gap side he has to travel laterally past him, and that is exactly the motion
the normal constraint and friction resist. **He is held square by the thing that makes the block
work.**

> **So leverage is won on the APPROACH and is fixed at the moment of contact.** That is "set,
> then strike" in the literal order: the set IS the leverage, and it happens before anybody
> touches anybody.

⚠️ **THAT RELOCATES THE FIX.** It belongs in the pre-engagement aim — `blockSpot` /
`interceptSpot`, and the `fire` / `climb` branches — NOT in the engaged drive, where three
settings of it measured backwards. Stage 7's `desire` is therefore a choice made on the way to
the block, not during it.

### Where this leaves the run game, as a chain

Every link is measured, and only the last one is unbuilt:

1. a blocker arrives square because his aim has no leverage term (gap-side 29%)
2. a press acts along the line between bodies, so he drives his man **into** the hole (−0.27)
3. and the live aim points his man at the ball anyway, compounding it
4. so **no hole ever opens** — daylight 0.18-0.56 yd, room to run **0.0% of ticks** (§26)
5. so the back runs through 2+ engaged linemen's reach on every carry (2.2 < 2.75, §25)
6. so **97% of tackles for loss are made by blocked linemen** (§25) and 57% of carries pile into
   the first two yards (§26)

⚠️ **AND THAT IS WHY ~20 SETTINGS OF THE TACKLE NEVER LANDED** (§24-§26). The tackle was being
asked to fix a distribution whose shape is decided three steps upstream, before anybody is
tackled at all.

---

## 28. LEVERAGE ON THE APPROACH — BUILT, AND THE INTERIOR LINE HAS NO APPROACH

`RunBlock` is now **set, then strike**: `leverage()` shades his aim to the gap side of his man on
the way to him (a body's width, `2 x BODY_RADIUS` — derived, not chosen), and the engaged aim
drives him AWAY from the gap instead of at the ball. `blockSpot` gained an optional `shade` so the
OBJECTIVE decides which side it wants and the intercept solver stays a pure "where will he be".

⚠️ **AND IT IS INERT FOR THE FIVE MEN WHO MATTER.** Measured: **all five offensive linemen are
engaged after ONE tick** (they start 1.0 yard apart against a 4.8-yard pairing radius), so an
interior lineman has no approach in which to take a side. The leverage term only ever reaches the
tight end and back climbing to the second level.

⚠️ **AND THE FRONT IS ALIGNED HEAD-UP, SO NEITHER SIDE HAS LEVERAGE BY CONSTRUCTION.** `OL y` and
`DL y` are the *same five numbers* (−4.5, −2.2, 0, 2.2, 4.5). Real fronts shade — a 1-technique on
the centre's shoulder, a 3-technique on the guard's outside shoulder — and nothing here does.
Shading the front into the gaps takes gap-side leverage **18% → 50%**, which confirms alignment is
the lever for the interior; it also puts the linemen IN the gaps, and stuffs go to 51%.

### Three drive directions, measured (700 carries each)

| aim | ypc | stuffs | [0,2) | 4-6 | gapSide | front driven off the line |
|---|---|---|---|---|---|---|
| toward the ball (the live one) | 8.33 | 2.9% | 49.4% | 7.9% | 41.5% | +1.53 |
| away from the gap | 4.62 | 39.7% | 31.4% | 6.1% | 20.4% | +0.74 |
| away from the ball | 6.38 | 0.4% | 59.9% | 6.1% | 40.9% | +1.69 |
| *real* | *4.26* | *18.0%* | *21.0%* | *17.0%* | — | — |

⚠️ **NONE OF THEM LANDS, AND THEY FAIL THE SAME WAY**: `[0,2)` is 31-60% against a real 21% and
the 4-6 band is 6-8% against 17% in every arm. The away-from-the-gap aim is 74° lateral, so the
front is barely driven backward (+0.74 against +1.5-1.7 for the others) and everything dies at the
line; the two that DO drive it back let the carrier through untouched instead. **The run
distribution is still not solved.**

### ⚠️ FOUR INSTRUMENTATION ARTIFACTS IN ONE SESSION — THE REAL LESSON

Every one of these produced a confident number that was measuring something else. This is now the
dominant risk on this branch, above any modelling question:

1. **`runprobe.py`'s `touching` column read `getattr(FS, 'CONTACT_DISTANCE', 1.0)` after I deleted
   that constant** — silently 1.0 against a true range of 1.35-1.75, reporting 12-19% where the
   real figure is 85%. ⚠️ A `getattr` default keeps returning a number after its constant is gone.
2. **`gapAim` does not exist**, so a probe's `try/except` fell back to the ball carrier's CURRENT
   y — measuring leverage against a moving reference. The "room to run 0.0%" in §26-§27 is that
   artifact; against the real gap it is 38-44%.
3. **The daylight band (`abs(x - los) < 3.0`) empties as the pair is driven downfield**, so a drive
   aim "improves daylight" by pushing the men measured out of the window.
4. **`BASE_FRONT = Formation('base', dict(DEFENSE_ALIGNMENT))` snapshots at import**, so patching
   `DEFENSE_ALIGNMENT` changed nothing — three alignment arms came back byte-identical. ⚠️ That
   tell is the only reason it was caught; identical arms are evidence, which is the lesson
   `test_running_clock.py` already records.

⚠️ **SO: BEFORE TRUSTING ANY PROBE ON THIS BRANCH, PROVE IT CAN MOVE.** Run it against a change
that MUST shift it and confirm it does. Three of the four above would have been caught in one
minute by that check, and two of them reached the handoff as findings.

### Where the run game stands

The causal chain in §27 still holds, and §27's own "0.0% room" figure is corrected to 38-44% by
artifact 2 above — so **the hole is not absent, it is too narrow and too late.** What is
established:

- leverage decides the direction of every block (a press acts along the line between bodies)
- the interior line cannot take leverage: no approach, and head-up alignment
- therefore interior leverage is an **alignment** question, not an objective one
- and no drive direction fixes the distribution on its own

⚠️ **The next thing to try is the one that has not been tried: give the interior line a real
first step.** Either the pairing must not engage until a blocker has taken his side, or the front
must align shaded so a side exists to take. Both are cheap; neither has been measured in
combination with the leverage term.

---

## 29. THE FIRST STEP, BUILT AS A PHASE — AND WHY LEVERAGE ALONE IS NOT ENOUGH

### What made it work: the set is a PHASE, not a branch on engagement

`RunBlock.hasLeverage` — he works to the gap side until he HAS it, then he drives. That one change
is the difference between §28's inert version and a working one:

| | §28 (branch on `engagedWith`) | §29 (phase) |
|---|---|---|
| gap-side leverage, tick 1 / 2 / 3 | — | **32.2% → 43.9% → 52.5%** |
| mean lateral offset by tick 3 | — | **+0.093 yd** (was −0.155 at tick 1) |
| overall gap-side | 18.0% | **35.5%** |
| press direction (− = into the hole) | −0.93 | **−0.37** |

⚠️ **§28 WAS INERT FOR A REASON WORTH REMEMBERING:** all five offensive linemen are **engaged
after one tick** (1.0 yard apart against a 4.8-yard pairing radius), so a shade applied only
while UNENGAGED never reached the interior line. And shading him for the *whole* rep is worse
still — he slides sideways forever and never drives. Engagement is not the phase boundary;
**having the side is.** The set also takes no `+DRIVE` in x: at the snap both men are at rest, the
normal force between them is near zero, and Coulomb friction has almost nothing to resist a
lateral step with. That window *is* the first step.

### ⚠️ CORRECTION TO §25: "NO HOLE CAN FIT" WAS WRONG ARITHMETIC, AND IT WAS MINE

§25 claimed the front has no hole in it because a carrier needs `2 × (BODY_RADIUS + arms)` =
2.75 yards between two centres against a 2.2-yard spacing. **That added the carrier's whole
diameter where the test is centre-to-reach.** A defender reaches 0.875 yards from his own centre,
so between linemen 2.2 apart there is a clear window from 0.875 to 1.325 — **0.45 yards wide,
centred exactly on the B gap at 1.1.** Tight, but real.

Measured at the tick the back crosses the line, 422 carries:

| | |
|---|---|
| lateral gap to the nearest front defender | p10 0.09, **p50 1.04**, p90 3.03 |
| within that man's reach | **47.6%** |
| …and that man was blocked | **99.8%** |

So he threads it about half the time. ⚠️ **That is the fifth arithmetic or instrumentation error
this session** (see §28's list of four) and the first one I published as a headline finding. The
rule stands and should be applied to arithmetic too, not just probes: **prove the number by
measuring it, even when the algebra looks conclusive.**

### ⚠️ AND `ARM_ONLY_TACKLE` IS NOT THE LEVER FOR THE SHAPE — SWEPT

Stuffs are still **99% blocked linemen**, so the obvious suspect was the arm tackle converting too
often (34% at 0.25, which I picked by feel). Swept as sensitivity, not as a fit:

| `ARM_ONLY_TACKLE` | one arm sticks | ypc | stuffs | [0,2) | 4-6 |
|---|---|---|---|---|---|
| 0.25 | 34.0% | 4.87 | 28.3% | 45.1% | 4.3% |
| 0.15 | 23.6% | 5.89 | 25.1% | 45.9% | 4.0% |
| 0.10 | 17.1% | 5.96 | 22.7% | 48.4% | 6.3% |
| 0.05 | 9.3% | 6.27 | 20.6% | 48.6% | 5.3% |
| *real* | — | *4.26* | *18.0%* | *21.0%* | *17.0%* |

⚠️ **It moves carries from `<0` into `[0,2)` and NEVER into 4-6.** `[0,2)` sits at 45-49% and the
4-6 band at 4-6% across the whole range. So the 0-2 pile is not arm tackles converting, and this
constant should be left where anatomy puts it rather than turned to chase a band.

### ⚠️ THE NEXT CAUSE, AND IT IS ARITHMETIC RATHER THAN A GUESS: BLOCKS CANNOT DISPLACE

A block now gets leverage and still moves nobody. The contest, at real measured attributes
(OL `blocking` 80.9, DL from the tight-end pool):

```
OL press 1210    DL press 1136    imbalance 6.5%
shared acceleration  +0.121 yd/s^2
displacement after 1 / 2 / 3 ticks:  +0.034 / +0.136 / +0.307 yards
```

⚠️ **A THIRD OF A YARD OVER THE WHOLE REP.** Two near-identical bodies pressing with
`mass × burst × blocking/80` produce a 6.5% imbalance, and 6.5% of nothing is nothing. Real drive
blocking moves a man a yard or two, and it does so because **the offense comes off the ball
first** — it knows the snap count and the defense is reacting.

⚠️ **AND THAT IS A PHYSICAL QUANTITY THIS ENGINE ALREADY HAS.** Every `Actor` carries a `reaction`
time and `sinceDecision`; the defense simply is not charged one at the snap. ⚠️ **`RUN_DRIVE_BIAS
= 0.172` exists for exactly this** — its comment reads *"the offence is the side coming off the
ball on a run"* — and it is now **unused**, left behind when `_driveTheBlocks`' ratio was
rewritten. Expressing it as a snap-count reaction advantage would delete it rather than restore
it, which is step 7 of the plan done the right way round.

**That is the next thing to build, and it is the first candidate in this whole investigation that
is a MISSING physical effect rather than a misplaced one.**

---

## 30. THE SNAP-COUNT ADVANTAGE — BLOCKING IS FIXED BY EVERY INTERNAL MEASURE, AND THE YARDAGE GOT WORSE

### Built

**The offence knows the snap count; the defence is reacting to the ball moving.** Every actor
started the play with `sinceDecision = 99.0` and no held target, so the `heldTarget is None`
branch forced a decision out of EVERYBODY on tick 1 — the whole defence read the play at the
instant the ball moved. The defence now starts at `sinceDecision = 0.0` holding **the ground it
is standing on**, so it presses nothing until it has read the play.

⚠️ **IT COSTS A REAL `reaction`, NOT A CONSTANT** — `reactionOf(instinct)` is 0.20s at instinct
100 and 0.45s at 60 against a 0.25s slice, so a sharp front loses most of one slice and a slow
one nearly two. ⚠️ **`RUN_DRIVE_BIAS = 0.172` is the fitted version of exactly this** (*"the
offence is the side coming off the ball on a run"*), already unused — this **deletes** it rather
than reinstating it. It is also the first real job `instinct` has had in the front seven.

⚠️ **AND THE HELD TARGET IS LOAD-BEARING**: without it the `is None` branch decides for him
anyway and the delay is silently skipped.

### ⚠️ AND THE SET HAD TO BECOME A REPOSITION RATHER THAN A PRESS

The two interacted badly at first. The set aimed at `dx` — where his man will BE — so the
blocker's drive pointed straight into him; and while the defence is still reacting it is not
pressing back, so **the blocker simply dragged his man sideways, toward the gap side, which is
the hole.** `[0,2)` went to 65.4%. He now slides across at his own depth (`a.x`), so
`pressingInto` reads him as going PAST rather than through.

### The three steps, measured (700 carries each)

| | gapSide | press | daylight | ypc | stuffs | [0,2) | 4-6 | p90 |
|---|---|---|---|---|---|---|---|---|
| leverage as a phase (§29) | 35.5% | −0.37 | 0.73 | 4.87 | 28.3% | 45.1% | 4.3% | 7.6 |
| + snap-count reaction | 48.3% | −0.25 | 0.91 | 3.15 | 13.6% | 65.4% | 4.1% | 4.1 |
| + set as a reposition | **58.2%** | **+0.10** | **1.12** | 3.22 | 22.1% | 58.1% | 2.7% | 3.6 |
| *real* | — | — | — | *4.26* | *18.0%* | *21.0%* | *17.0%* | *10.0* |

⚠️ **THE PRESS IS POSITIVE FOR THE FIRST TIME ON THIS BRANCH.** A block finally moves its man
OUT of the hole rather than into it, leverage is better than a coin flip, daylight is up 53%, and
a blocked defender's drift toward the gap is down from +0.97 to +0.57.

⚠️ **AND EVERY ONE OF THOSE STEPS MADE THE YARDAGE WORSE.** That dissociation is the finding:
three consecutive changes improved every internal blocking measure monotonically while ypc fell
4.87 → 3.22 and `[0,2)` rose 45% → 58%. **Blocking at the line was not what was capping the run.**

### ⚠️ WHERE IT ACTUALLY ENDS NOW: THE SECOND LEVEL

Asking who ends each carry, 1,500 carries, after all three changes:

| band | share | who |
|---|---|---|
| `<0` | 22.7% | dl1-5, **94% of them BLOCKED** |
| `0-2` | 56.1% | ⚠️ **linebacker 42%**, de 19%, then the line |
| `2-6` | 15.6% | linebacker 48%, de 27% |
| `7+` | 5.7% | safety 33%, nobody 35% |

The 0-2 band used to be the front (`de 29% / dl1 18% / dl2 16% / lb 11%`). It is now the
**linebacker**, coming downhill from 4.5 yards and meeting the back at the line. So the run is
capped by the SECOND LEVEL, not the front — and the front's remaining contribution is still an
arm tackle from a man who is blocked (94% of the negative band).

⚠️ **DO NOT KEEP IMPROVING THE LINE.** Three changes in a row proved it is not the constraint.
The two live questions are the lead block on the linebacker (`LeadBlock` / `_engageLeadBlocks`)
and whether a blocked lineman should be making 94% of the tackles for loss at all.

⚠️ **THIS IS NOT A LANDING.** ypc is 3.22 against 4.26 and was 4.87 before this push; it stays on
`wip/tackle-as-collision`. What landed is a *mechanism* that is right for the first time, and a
much sharper statement of what is left.

---

## 31. ⚠️ NO — BLOCKERS ARE NOT MOVING ANYBODY, AND HOLES ARE NOT OPENING. A CORRECTION.

Owner's question, and the honest answer is no to both. ⚠️ **§30 CLAIMED "a block finally moves
its man OUT of the hole". THAT WAS WRONG** — `press +0.10` is the instantaneous DIRECTION of the
contact normal, and I reported a direction as if it were a result. The normal points the right
way on average; the man still ends up closer to the hole than he started.

### Displacement from where he lined up, against a control where blockers STAND STILL

| | as built | blockers do nothing | difference |
|---|---|---|---|
| **PLAY-SIDE** defender, tick 3 | **−0.618 yd** | −0.692 yd | **0.074 yd** |
| play-side, tick 4 | −0.973 | −1.065 | 0.092 |
| backside, tick 3 | −0.304 | −0.687 | 0.383 |
| backside, tick 4 | −1.124 | −2.186 | 1.062 |
| ypc | 3.35 | 2.27 | — |

*(negative = he moved TOWARD the gap. Positive would be driven out of it.)*

⚠️ **AT THE POINT OF ATTACK, BLOCKING IS WORTH SEVEN HUNDREDTHS OF A YARD.** The play-side
lineman ends up 0.6 yards nearer the hole than he started whether anybody blocks him or not.
Everything blocking does is **backside** — it halves pursuit flow — which is why ypc is 3.35
instead of 2.27 and why every internal metric improved while the yardage did not.

### And the hole

| clear corridor at the back's own y as he crosses the line | as built | blockers do nothing |
|---|---|---|
| p50 | 0.85 yd | 0.78 yd |
| inside a defender's reach (0.88 yd) | **50.6%** | 55.9% |

⚠️ **Blocking buys 0.07 yards of corridor and five percentage points of clearance.** No hole is
being opened. The back threads the alignment's own window or he does not.

⚠️ **THE CONTROL IS WHAT MAKES THIS TRUSTWORTHY**, and it is the rule from §28 applied: the probe
moves (ypc 3.35 → 2.27, backside displacement 0.30 → 0.69), so its inability to find play-side
displacement is a fact about the model and not about the instrument.

### ⚠️ WHY: A BRACE IS ONE-DIMENSIONAL, AND BEING WALKED SIDEWAYS IS TANGENTIAL

The contest resolves along the normal between two bodies. A defender flowing to the gap is moving
**tangentially**, and the only thing opposing tangential motion is friction — which is INTERNAL
to the pair, so it can stop them sliding across each other and can never stop the PAIR moving.
The blocker follows his man and both arrive at the hole together.

So a blocker has **no way to plant and refuse to be moved sideways.** `pressingInto` gives him a
press along the normal and nothing else; his legs do not resist being walked laterally. That is a
missing physical effect, not a tuning problem, and it is the same shape as the one the snap-count
work just fixed: a quantity every body obviously has that the model never asks for.

⚠️ **DO NOT REACH FOR `CONTACT_FRICTION`** — swept 0.4 → 3.0 after the `min(pa, pb)` bug was
fixed, and the flow did not move (+0.97 → +0.96), for the structural reason above.

---

## 32. ⚠️ YES — RUNS DEVELOP FAR TOO SLOWLY, AND THE HANDOFF COSTS 57% OF HIS SPEED

Owner, 2026-09-12: *"typical run plays are the runner immediately starting to the line at the
snap and hitting it quick."* He is right, and the mechanism is specific.

### Measured, 500 carries

| tick | time | depth | **speed** | still off the aiming point |
|---|---|---|---|---|
| 1 | 0.75s | −3.20 | **34%** | 3.71 yd |
| 2 | 1.50s | −1.30 | **32%** | 2.61 yd |
| 3 | 2.25s | +0.78 | **22%** | 1.85 yd |
| 4 | 3.00s | +3.22 | 31% | 1.74 yd |

He crosses the line at about **2.0 seconds at 22% of his top speed** (1.8 yd/s of a possible
8.40). Real: the line at 1.3-1.8s at 80-90%.

### ⚠️ NOTHING IS CAPPING HIM — IT IS WHAT GETS SUBTRACTED

Instrumented inside the carrier's own mover, per slice: `facingCap` **0.98**, `arriveCap` 0.92,
drag share **1.00** at the median, `turnDebt` **0.00**. Every ceiling is open. Two hypotheses
died on the way to that:

- **traffic and contact** — with every defender FROZEN at his alignment he is still at 34 / 38 /
  39%, so it is not the defence (ypc goes 3.37 → 25.18 and the speed barely moves).
- **the `arrive` clamp** — `CarryTheBall` has no `arrive` hook so it defaults to True, which is
  the documented braking trap. Forcing it False changed the profile **not at all** (34/32/22
  either way). Worth knowing, since it looked like a certainty.

### ⚠️ THE CAUSE: `MESH_SPEED_KEPT = 0.433`

`CarryTheBall.target` calls `a.scaleSpeed(MESH_SPEED_KEPT)` at the handoff — **he loses 57% of
his speed taking the ball** — commented *"a back takes the ball gathered, not at a sprint"*. He
then has roughly one tick of clean acceleration before he is into contact, which is why he never
gets above 40%.

⚠️ **AND THE FITTER DISAGREED WITH IT.** The fitted-constants block records `MESH_SPEED_KEPT
0.949` — essentially no loss — against a shipped 0.433 chosen by hand.

Measured sensitivity (700 carries):

| `MESH_SPEED_KEPT` | ypc | stuffs | [0,2) | 10-19 | p90 | crosses at |
|---|---|---|---|---|---|---|
| 0.433 (shipped) | 3.22 | 22.1% | 58.1% | 0.3% | 3.6 | +0.76 @ 21% |
| 0.70 | 4.86 | 23.7% | 45.1% | 2.9% | 7.6 | +1.40 @ 29% |
| 0.85 | 4.91 | 22.3% | 45.7% | 2.9% | 7.9 | +1.70 @ 30% |
| 0.949 (the fit) | 6.16 | 18.6% | 41.1% | 4.0% | 9.8 | +1.97 @ 33% |
| *real* | *4.26* | *18.0%* | *21.0%* | *12.0%* | *10.0* | — |

⚠️ **It is worth about three yards of ypc — the largest single lever found in this
investigation**, and `GAP_READ_TICKS` is not a factor (2 → 1 moves ypc 4.91 → 4.86).

### ⚠️ THE FIX SHOULD DELETE THE CONSTANT, NOT RETUNE IT

A back does not lose half his speed because of a multiplier; he is **matching the quarterback's
timing** — he cannot arrive at the mesh before the ball does. That is a PACING problem, and the
mover already solves it for receivers: `pace` exists precisely so a man "throttles to the speed
that puts him there ON TIME and arrives still moving", and it was built because a receiver
"braked to a stop and caught the ball standing still" — the same failure, one position over.

So `CarryTheBall` should get a `pace` hook that times him to the mesh point, and
`MESH_SPEED_KEPT` should go. ⚠️ **Do not simply raise it to 0.949 to land ypc** — that is the
fitted value, it is the number the optimiser wanted for its own reasons, and picking it because
it scores well is exactly the trap this branch exists to get out of.

---

## 33. ⚠️ THE PASS GAME HAS BEEN BROKEN SINCE THE FIRST COMMIT ON THIS BRANCH, AND I NEVER MEASURED IT

The worst process failure of this initiative, found by accident while checking whether deleting
`MESH_SPEED_KEPT` had touched the pass.

| | sack % | pressure % | completion % | INT % | YAC |
|---|---|---|---|---|---|
| **`feature/honest-kinematics`** (reference) | **3.75** | **15.01** | **66.86** | **0.99** | **7.16** |
| `2a258e4` the FIRST WIP commit | 0.20 | 7.40 | 36.51 | 6.72 | 24.44 |
| `b1ba021` round 2 | 0.10 | 7.05 | 39.35 | 7.32 | 21.62 |
| `7220965` the owner's tackle model | 0.30 | 7.80 | 41.67 | 7.33 | 23.58 |
| `2561512` one pair of arms | 0.05 | 7.50 | 36.77 | 7.46 | 20.71 |
| `55fa6db` snap-count advantage | **0.00** | **1.70** | **35.97** | 7.25 | 22.20 |

⚠️ **IT WAS ALREADY BROKEN AT `2a258e4`** — the commit parked at the end of the first tackle
session. §24 recorded that commit's RUN bands in detail and **never ran the pass harness on it**,
and nothing since did either. **Nine commits and two sessions of work sit on top of a pass game
that produces no sacks, 7% pressure and 36% completions.**

### ⚠️ WHY IT WENT UNSEEN, WHICH IS THE LESSON

`realrun_check.py` runs BOTH phases in one invocation — §16 records that as a convenience — and I
stopped using it. Every measurement from §25 onward was the fast run-only probe (`runprobe.py`,
40 seconds against 4.5 minutes), because the run was what was being worked on. **The speed of the
instrument chose the scope of the measurement**, and the half that was not being worked on was
silently free to rot.

⚠️ **THE RULE: A CHANGE TO SHARED PHYSICS IS NEVER A RUN CHANGE OR A PASS CHANGE.** `resolveContact`,
`collide`, `reachBetween`, `pressingInto` and the snap reaction are all shared by both phases.
Run the full harness at every commit that touches them, however slow it is; the fast probe is for
iterating between commits, not for deciding one.

### What is known about the cause

Not yet localized below the commit. The shape says the front, not the catch: **pressure halves
(15.01 → 7.40) and sacks essentially vanish**, so the quarterback is never hurried, holds the
ball, and the patience fallthrough turns throws into throwaways — which is what drags completion
percentage down without anybody touching the catch model. YAC trebling (7.16 → 24.44) is the
tackle rewrite reaching receivers, which is expected and separate.

⚠️ **`2a258e4` IS WHERE TO LOOK, AND THE CANDIDATE IS `reachBetween`.** That commit extracted it
"so the contact range has one definition" — a refactor, and the only thing in it that touches
BLOCKING rather than tackling. If the extraction changed what reach an engaged pair gets, pass
protection got stronger and the rush stopped arriving. Bisect inside the commit before assuming.

### Where this leaves the branch

- `feature/honest-kinematics` is untouched and its pass game is intact (sack 3.75 / pressure 15.01
  / completion 66.86). **Nothing from the WIP branch should be merged until this is found.**
- The RUN findings on WIP stand — they are run-only measurements and the run harness is unaffected
  by the pass break — but the branch as a whole is not viable.
- ⚠️ **Do not "fix" it by reverting the tackle work.** The bands above localize it to one commit;
  find the line.

---

## 34. THE PASS REGRESSION, FOUND AND FIXED — IT WAS A REVERTED EXPERIMENT THAT LEAKED IN

`_resolveContacts` was handing the one contact law **every pair of bodies on the field**. §23
measured exactly that widening and **reverted it on `feature/honest-kinematics`**; the first
commit on this branch carried the widened loop in regardless, and §33 explains why nobody saw it
for nine commits. Restoring engaged-pairs-only is the whole fix.

⚠️ **THE DIAGNOSIS WAS THE CHEAP PART, AND IT CAME FROM READING THE DIFF RATHER THAN THE CODE.**
Four bisect runs localized it to one commit; one `git diff` of that commit against its parent,
with comments stripped, put the widened loop on screen in a dozen lines. **Diff the commit the
bisect names before theorising about the code it contains.**

### Both phases, full harness, 18,000 plays and 3,000 carries

| | broken | **fixed** | `feature` reference | target |
|---|---|---|---|---|
| sack % | 0.02 | **1.90** | 3.75 | 7.0 |
| pressure % | 2.34 | **10.84** | 15.01 | 35.0 |
| press → sack | 0.95 | **17.53** | 24.99 | 20.0 |
| **completion %** | 38.51 | **64.46** | 66.86 | **65.0** |
| **INT % of att** | 8.01 | **2.10** | 0.99 | **2.3** |
| YAC mean | 22.86 | 18.20 | 7.16 | 4.7 |
| yds / completion | 34.49 | 32.28 | 21.96 | 11.2 |
| ypc | — | **4.00** | 3.97 | **4.26** |
| stuffs | — | 37.1% | 17.3% | 18.0% |
| 4-6 band | — | 6.9% | 8.9% | 17.0% |
| p50 / p90 | — | 0.7 / 5.8 | 1.6 / 9.8 | 3.0 / 10.0 |

⚠️ **COMPLETION AND INTERCEPTIONS ARE THE BEST THIS BRANCH HAS PRODUCED, and better than the
reference against target** — 64.46 against a 65.0 target, and **2.10 against 2.3 where the
reference managed 0.99.** The new tackle model and the honest pass rush earn that; it is the
first sign any of this work helps the pass.

⚠️ **AND ypc 4.00 IS THE CLOSEST TO REAL (4.26) THE BRANCH HAS EVER BEEN** — but on a badly
left-shifted distribution (stuffs 37.1% against 18%, p50 0.7 against 3.0), so it is the right
mean over the wrong shape and must not be read as landing.

⚠️ **ONE NUMBER WORTH KEEPING: the back's depth variance at the decisive tick went 0.76 → 1.32**
(sd, turn 3, 3,000 carries). That is the first time anything on this branch widened it, and a
distribution is what it has been missing — see the §1 argument that a clairvoyant defence cannot
produce one.

### The two residuals, both the tackle reaching the pass game

1. **YAC 18.20 against a reference 7.16** and yards/completion 32.28 against 21.96. A receiver
   with the ball is not being brought down — the same "nobody tackles the carrier" hole the run
   has, now visible on the other phase. It is the single worst number on the page.
2. **Sacks and pressure sit below the reference** (1.90 vs 3.75, 10.84 vs 15.01) and the rusher
   tercile spread narrowed to 2.03x from 2.41x. The snap-count reaction, the arms rule and the
   grip all touch the front; none has been measured on the pass individually.

⚠️ **BOTH ARE NOW MEASURABLE AND NEITHER IS A MYSTERY.** The branch is viable again: it is no
longer a run-only experiment sitting on a broken pass game.

---

## 35. STEP 1 AUDITED PROPERLY — THE TRACKER WAS WRONG IN THE ENCOURAGING DIRECTION, AND VELOCITY ERROR IS INERT

### ⚠️ THE PICTURE *IS* THE `field` EVERY OBJECTIVE RECEIVES

`_defaultTarget`:

```python
pic = a.picture if a.picture is not None else self.pictureFor(a)
at  = (lambda s: before[s]) if before else (lambda s: pic.get(s).pos)
return a.objective.target(a, pic, at)
```

So `field.get(...)` inside an objective **is** `Picture.get(...)` — a `Seen` carrying position
error and filtered by sight. `los` / `tick` / `clock` / `ball` are `@property` on `Picture`, which
is why nothing notices. ⚠️ **The tracker's "1 of 16 objectives converted (`PursueBall`)" was wrong
on the count (18), the identity, and the direction: 39 perceived reads are spread across 14 of
them.** Two separate audits of mine mis-measured this — the first by splitting class bodies
badly, the second by counting `field.get(` as a direct read when it is the perception call.

### The three real holes, counted

| hole | size | why it matters |
|---|---|---|
| **`at()` is a truth channel** | **24 calls, 10 objectives** | bound to `before`, the frozen TRUE positions |
| **raw `field.actors`** | **17 reads** | `Contain` 9, `LastLine` 3, `CoverMan` 3 — straight past the Picture |
| **velocity was never wrong** | all of it | built now, see below |
| **intent is never a lie** | all of it | `Seen.job` carries the TRUE job |

⚠️ **`Seen.job`'s own comment reads *"what he APPEARS to be doing — where a lie will live"*. The
slot was cut and nothing was ever put in it, and STEP 6 (draw, counter, play-action, RPO as lies
told to the Picture) is entirely downstream of it.** That is why step 6 reads "not started": it
has no mechanism to be not-started ON.

### Velocity error: built, and measured INERT

`readMotionError` — ⚠️ **derived, not given a constant**: you cannot know a man's velocity better
than you know his position divided by how often you look at him, so its size is `readError`'s own
magnitude over the viewer's `reaction`. That ties the spec's two attributes together exactly as
§1 states them (wrongness from `instinct`, staleness from `reaction`) and costs no new number.
`_errorDraw` gained a `salt` so position and motion are independent draws — a man can have you in
the right place going the wrong way.

| | position only | **+ velocity error** |
|---|---|---|
| sack % / pressure % | 1.90 / 10.84 | 1.67 / 12.24 |
| completion % / INT % | 64.46 / 2.10 | 64.06 / 2.21 |
| YAC | 18.20 | 18.66 |
| ypc / stuffs | 4.00 / 37.1% | 3.95 / 39.6% |
| 4-6 band / p50 / p90 | 6.9% / 0.7 / 5.8 | 5.2% / 0.5 / 5.9 |
| **depth sd, decisive tick** | **1.32** | **1.34** |

⚠️ **EVERYTHING IS INSIDE NOISE, AND THE DEPTH VARIANCE — THE NUMBER I EXPECTED IT TO MOVE — WENT
1.32 → 1.34.** `test_picture` 18/18, no new unit failures. So **the §1-flavoured hypothesis that
"the missing middle may be the missing Picture" is NOT supported by its first piece.**

⚠️ **DO NOT INFLATE `PICTURE_ERROR_YARDS` TO MAKE IT MATTER.** It is inert at an honest magnitude
(measured 0.09-0.20 yd/s of motion error against speeds of 4-8); making it bite by enlarging the
error is fitting a constant to a band. The candidate explanation is the table above: **the two
truth channels are 41 reads against 39 perceived ones**, so corrupting a `Seen` may simply not
reach the decisions that matter. ⚠️ **Close `at()` and `field.actors` FIRST, then re-measure the
velocity error** — it is kept because it is true and free, not because it did anything.

### ⚠️ And a process failure, the same one as §33 one suite over

`test_field_state` went 6 failures → 8 somewhere inside this session's run of commits, and **I did
not run the unit suite between them.** Two of the three new ones are marginal (2.59 against a 2.5
bar; 3.046 against 3.0), the third is not: `testTheTightEndsBlockingActuallyDecidesSomething`
reports **blocking 40 → 6.07 yards and blocking 100 → 3.63** — anti-correlated, which is a real
defect somewhere in the leverage / set-strike / arms work and is NOT the velocity error (all eight
failures reproduce with it stashed). Bisect it the way §34's pass break was bisected.

---

## 36. STEP 1's LAST TRUTH CHANNEL IS CLOSED — AND PERCEPTION IS INERT ON THE BANDS

### The audit, corrected a third time and now exact

⚠️ **`Picture.actors` returns `Dict[str, Seen]`** — perceived and sight-filtered — so §35's "17 raw
`field.actors` reads" were perceived too. And `.real()`, the documented escape hatch (*"FOR
CONTESTS AND MUTATION ONLY, NEVER FOR A DECISION"*), is used **zero times inside any objective**.
The class was in better shape than three of my own audits said.

**That left exactly one truth channel**: the `at` callable, bound to `before` — the frozen TRUE
positions — and read **24 times across 10 objectives**. A blocker could be wrong about where his
man was and then aim at where his man actually was.

### Closed

`at` now reads the Picture. ⚠️ **Nothing is lost from the frozen-snapshot rule**: the Picture is
built once per viewer per tick, before anybody moves, which is the same instant `before` captures
— so it is perceived AND frozen rather than true and frozen.

⚠️ **The residue is a man he cannot see at all**, where 24 call sites do arithmetic on what comes
back and handing them `None` is a change of contract, not of information. **Measured: 13 of 34,074
picture lookups, 0.04%.** Closing it properly means objectives learning to say "I do not know
where he is", which is its own step.

### ⚠️ AND BOTH PERCEPTION STEPS ARE INERT

| | position error only | + velocity error | **+ `at()` perceived** | target |
|---|---|---|---|---|
| sack % | 1.90 | 1.67 | 2.18 | 7.0 |
| pressure % | 10.84 | 12.24 | 11.42 | 35.0 |
| completion % | 64.46 | 64.06 | **66.51** | 65.0 |
| INT % of att | 2.10 | 2.21 | **1.23** | 2.3 |
| YAC | 18.20 | 18.66 | 19.18 | 4.7 |
| ypc | 4.00 | 3.95 | 3.91 | 4.26 |
| 4-6 band | 6.9% | 5.2% | 6.8% | 17.0% |
| **depth sd, decisive tick** | **1.32** | **1.34** | **1.31** | — |

⚠️ **THE DEPTH VARIANCE DID NOT MOVE ACROSS ANY OF IT — 1.32 / 1.34 / 1.31.** That was the number
the whole §1 argument rested on: *a clairvoyant defence cannot produce a distribution, so make it
wrong and a distribution appears.* **Two pieces built, both correct, both inert.** Interceptions
are the only real casualty (2.10 → 1.23 against a 2.3 target).

⚠️ **DO NOT RESCUE IT BY ENLARGING THE ERROR.** Position error averages ~0.17 yards at eight
yards; that is an honest magnitude and making it bite by inflating it is fitting a constant to a
band. The measurement says the decisions are not sensitive at the scale real perception error
has, which is a fact about the decisions.

### ⚠️ WHICH LEAVES THE INTERESTING HOLE AS THE ONLY ONE LEFT

`Seen.job` still carries the TRUE job. Every wrongness §1 asks for is now built **except being
wrong about what somebody is DOING** — and that is the one the missing distribution would most
plausibly come from, because it is the difference between a defender who is slightly off about
where you are and one who thinks you are running when you are throwing.

⚠️ **It is also exactly what STEP 6 needs** (draw, counter, play-action, RPO as lies told to the
Picture). So the two remaining items on steps 1 and 6 are **the same item**, and the case for
perception producing the run's missing middle now rests entirely on it — untested, because the
mechanism does not exist yet.

---

## 37. THE LIE EXISTS: A DRAW IS WORTH A YARD, AND STEP 6 HAS A MECHANISM

`Seen.job`'s comment had said *"where a lie will live"* since the Picture was written, and nothing
had ever been put in it. Now something can be.

| | |
|---|---|
| `Actor.shows` | the job he is SELLING. Empty means he shows his real job — so it is inert by construction and a fake is one assignment |
| `Picture._jobOf` | reports the lie to this viewer, unless he reads through it |
| `seesThrough` | whether he buys it, gated on `instinct` — **20% / 42% / 71%** at instinct 60 / 80 / 100 |
| `ReadRun._tell` | the run/pass diagnosis, which now LOOKS at something |

⚠️ **THE RUN READ WAS A TIMER, NOT A READ.** `runReadSeconds` started counting at the snap
whatever the offence did, so a defender diagnosed every play correctly and the only question was
how fast. Its own docstring names the tell — *"a corner reads run off the LINE: blockers coming
forward"* — and it never looked at one. The clock now measures how long he takes to process what
he actually saw, which is what it was always described as.

### Measured (700 carries each)

| | ypc | p90 | 10-19 | the defence reads it at |
|---|---|---|---|---|
| honest run | 3.97 | 6.4 | 2.7% | 0.61s |
| **draw — the front sells pass protection** | **5.00** | **8.2** | 3.1% | **0.71s** |

⚠️ **AND THE HONEST RUN IS BYTE-IDENTICAL, as is the whole league**: ypc 3.91 / stuffs 38.3% /
20+ 3.6% / 4-6 6.8% before and after, pass inside noise, unit failures unchanged. **A concept is
now one line of play data**, not a subsystem — which is what step 6 asked for.

### ⚠️ THREE BUGS ON THE WAY, AND ALL THREE LOOKED LIKE "THE FEATURE IS INERT"

Each produced a **byte-identical** A/B with the lie sitting on the field:

1. **`seesThrough` rolled per TARGET.** With six blockers selling one story, P(fooled by all six)
   is 0.54⁶ ≈ 2.5% — a fake could never work, and he believed two men telling the same lie were
   telling different ones. It is keyed on the LIE now, not the liar: he reads the play, not each
   man separately, and re-rolls each moment so a fake wears off rather than lasting the down.
2. **`_tell` used `any()`.** One honest-looking lineman diagnosed the whole play. The tell is
   *blockers*, plural — it is a preponderance now.
3. ⚠️ **`facing` was handed the REAL FieldState while `target` got the Picture** — a truth
   channel my §36 audit missed twice, because it is not a *read*, it is an ARGUMENT. `ReadRun`
   resolves through whichever object it is given, and `facing` fires for every actor every slice.
   ⚠️ **And fixing it was not enough**: the snap-count reaction (§30) means a defender does not
   re-decide on the first slice, so `a.picture` was **None** at the snap and every caller that
   falls back to the real field was reading the truth at the exact moment the offence is selling
   him something. A man now always has a picture, whether or not he is re-deciding.

⚠️ **THE LESSON, AND IT IS A GENERAL ONE: A CHANGE THAT MEASURES *BYTE-IDENTICAL* WHEN IT SHOULD
DO SOMETHING IS NOT INERT — IT IS NOT REACHING.** "Inert" is a result with noise in it. Three
times running, identical-to-the-digit meant the code never executed on the path being measured.
Check the wiring before believing the measurement — and §35/§36's *genuinely* inert results are
distinguishable precisely because they moved, slightly, in the way a real-but-small effect does.

### What this leaves

- **Step 6 is unblocked**: counter, play-action and RPO are each a `shows` assignment on different
  men, with no new mechanism. What is missing is the play DATA that sets them.
- ⚠️ **The run's missing middle is still not explained.** A draw is worth a yard, but the honest
  run is unchanged, so the §1 argument — that the missing 4-6 band is missing perception — is
  still untested. It would need concepts in the actual play mix, not a single fake measured alone.

---

## 38. THE SHED IS GEOMETRY — AND IT MAKES PASS PROTECTION UNBEATABLE

Stage 6. Getting off a block was a rating difference against `SHED_ADVANTAGE` plus a per-tick
bonus plus a gaussian: **not something a player did, something that happened to him on a timer.**
It is now a question about where he is — *is the man on me still in my way* — which is the same
question `resolveContact` asks to size a press.

⚠️ **`engagedWith` STOPS BEING AN ASSIGNMENT THAT ENDS BY DICE** and becomes an observation about
two bodies, which is §14.1d's stage 5b arriving on its own terms, like `armsOn` before it.

**Deleted: `RUN_SHED_ADVANTAGE`, `BLOCK_DECAY_PER_TICK`, `BEATEN_RECOVERY_SECONDS`** and, while
tidying, **`CONTEST_RADIUS`**. ⚠️ `SHED_ADVANTAGE`, `RUN_BLOCK_DECAY_PER_TICK`, `BLOCK_ROLL_SD`
and `RUN_DRIVE_BIAS` survive **only inside `_driveTheBlocks`** — stage 5's remaining item. They
die with it, not with the shed. Step 7 is now **16 deleted / 4 left, all in one function.**

### ⚠️ AND IT BREAKS THE PASS RUSH, FOR A REASON WORTH WRITING DOWN

| | die-roll shed | **geometric shed** | reference | target |
|---|---|---|---|---|
| **pressure %** | 11.40 | ⚠️ **3.97** | 15.01 | 35.0 |
| sack % | 2.07 | 1.29 | 3.75 | 7.0 |
| completion % | 66.33 | 66.74 | 66.86 | 65.0 |
| ypc | 3.91 | **4.66** | 3.97 | 4.26 |
| 20+ | 3.6% | 4.6% | — | 2.5% |

> **A pass blocker's entire job is to stay between the rusher and the passer. So under a shed
> that asks "is he in my way", the answer is *yes, by construction, forever* — and the block can
> never be beaten.** The die roll was the only thing that ever let a rusher win.

That is the sharpest thing this stage found: the run and the pass need the same shed to answer
**different questions**, because a run blocker is trying to move you and a pass blocker is trying
to stay in front of you. "In my way" is right for the first and vacuous for the second.

⚠️ **THE CANDIDATE IS ALREADY MEASURED**: §14.2's own wording is *"he is past when his own MOTION
has taken him past"* — the blocker behind him relative to where he is actually going, not where
he wants to go. On the run that variant held blocks nearly twice as long (14.7 ticks against 8.6)
and gave ypc 5.46 / p90 8.7. **Its pressure was never measured** — measure it before choosing.

### On the run it is the best shape the branch has produced

`[0,2)` **29.9% → 21.0% against a real 21.0%**, and the 4-6 band **6.0% → 12.9%** against 17% —
the first real movement on the missing middle in the whole investigation. ⚠️ Those figures are
from the `aim` variant measured alone; with the one-beat guard below it reads `[0,2)` 26.4% and
4-6 8.6%.

⚠️ **ONE GUARD, AND IT COSTS NO CONSTANT**: a man cannot be past somebody he has only just met.
Without it the release fires on the tick the block FORMS — a linebacker's aim is at the ball, so a
blocker arriving from his side is instantly "not in the way" — and the second-level block never
formed at all. ⚠️ `engagedTicks >= 2`, not `>= 1`: the counter is incremented a few lines above,
so `>= 1` is a no-op, and it measured **byte-identical**, which §37 says is the tell.

Unit failures **8 → 7**, the lead-block test recovered.

---

## 39. THE SWEPT CONTACT TEST — BUILT, AND IT IS INERT ON THE PASS BY CONSTRUCTION

§24's candidate direction 2 was *"give the contact system a swept test so the carrier can join it
honestly"*, and the head commit before this one named the front's own version of the same
problem: **every rusher starts the play already in contact, so `resolveContact`'s inelastic
impulse can never fire.** Both are built here. The headline is a negative result, and the reason
it is negative is structural rather than a tuning miss.

### The diagnosis, quantified (5,700 contacts, real rosters)

| | |
|---|---|
| gap between a rusher and his blocker | p50 **1.032** yards |
| reach at which they are in contact | p50 **1.596** |
| closing speed | p50 **−0.067 yd/s** — they drift APART |
| the impulse fires | **8.7%** of in-reach contacts |
| a real collision (closing > 1 yd/s) | **0.7%** |
| deepest mean penetration past the line | **0.38 yards**, against a passer 4.2 deep |

They are born 0.56 yards inside reach and never leave it. The whole rep is a static push, so
`passRush` cannot express itself: measured on the 18,000-play harness, sack% by rusher tercile
was **1.12 / 1.21 / 1.08**.

### ⚠️ AND THE SWEEP DOES NOT FIX IT, BECAUSE THERE IS NOTHING TO SWEEP

`_resolveContacts` iterates **engaged pairs only** (stage 4's staging, §14.1c), and an engaged
pair is by construction already together. Measured over 13,699 contact calls:

| | |
|---|---|
| in reach by the old BOUNDARY test | 13,536 (**98.8%**) |
| in reach by the SWEPT test | 13,698 (100.0%) |
| found ONLY by the sweep | 162 (**1.18%**) |
| contact entry time | p50 **0.000**, p90 **0.000** |

⚠️ **SO THE SWEPT TEST IS PLUMBING FOR STAGE 5, NOT A FIX FOR STAGE 4.** It becomes load-bearing
the moment the pair set widens to traffic, the jam and the carrier — which is exactly what §24
says it unlocks — and it buys nothing before then. Do not expect it to move the pass.

### ⚠️ THREE ARTIFACTS ON THE WAY, EACH OF WHICH LOOKED LIKE A WIN

1. **An unscaled contact force is a free strength multiplier.** A contact detected nine tenths of
   the way through a slice was braced for the WHOLE slice, so a graze cost as much as a meeting.
   With detection widened and nothing scaled, the pass read sack **1.12% → 3.92%** and pressure
   4.96% → 13.60% — the best pass numbers on the branch, and entirely an over-application.
2. **The momentum exchange is an ARRIVAL, not a state.** Predicted velocities make a rusher look
   like he is closing on every sample, so the pair takes a fresh common velocity each slice and
   ratchets into the pocket: sacks **19.88%**, pressure **57.24%** against a 35% target. Gated on
   `when > 0` it is paid once per meeting, which is also what makes it sampling-invariant.
3. **⚠️ AND SCALING BY `closestApproach` IS BACKWARDS.** For a pair already pressing, the nearest
   they get is the END of the slice — so `held = 1 − when` handed two men leaning on each other a
   `held` of ZERO and deleted the brace between them: sacks **44.12%**, pressure **98.32%**.
   Closest approach answers *do they touch*; `contactEntry` answers *from when*. They are
   different questions about the same swept pair and both are needed.

### ⚠️ AND A BROKEN CONTROL ARM, WHICH IS THE ONE THAT NEARLY LANDED

`arriving = when > 0.0`, and `when` is 0.0 on the unswept path — so **with the flag OFF the
impulse never fired at all.** The control then measured a run of ypc 6.08 against the branch's
5.09, and the change's effect would have been read with the sign of a bug in the baseline. The
off arm now reproduces the old model exactly. This is the third time on this branch that a
measurement was taken against an arm that was not the shipped code.

### What it measures, with a true control (2,000 carries x 3 seeds; 2,500 plays)

| | control | **swept** | real |
|---|---|---|---|
| pass sack % | 1.12 | 1.12 | 7.0 |
| pass pressure % | 3.40 | 3.52 | 35.0 |
| **run ypc** | 5.20 | **4.20** | **4.26** |
| run 20+ | 5.2% | **3.7%** | 2.5% |
| run 4-6 band | 6.4% | **8.2%** | 17.0% |
| run stuffs | 38.7% | 38.5% | 18.0% |
| run p90 | 8.1 | 6.9 | 10.0 |

Run figures are the mean of three seeds a side and the arms do not overlap on ypc (control
5.17 / 5.21 / 5.23 against 4.16 / 3.95 / 4.50), which matters because this file records a
single-seed ypc spread of 0.21.

Inert on the pass, four of five run shape measures better, p90 worse. Landed on that basis: it is
the physically honest law (a contact is an event with a duration) and it is the prerequisite §24
names for everything in stage 5.

### ⚠️ THE ONE THING THAT DOES MOVE THE PASS IS RUNWAY, AND IT IS NOT AN ALIGNMENT PREFERENCE

Lateral alignment is **inert**: gap, edge and shaded fronts all land on the head-up number
(sack 1.07 / 1.25 / 0.57 against 1.07). What moves it is how far off the ball the front starts,
because that is the only thing that gives a rusher a collision to have. Under the corrected
contact law, at `MOVEMENT_SUBSTEPS` 3:

| DL x | sack % | pressure % | completion % | INT % |
|---|---|---|---|---|
| 1.0 (shipped) | 1.12 | 3.88 | 68.31 | 1.27 |
| **1.3** | **7.40** | 18.44 | **65.25** | **2.50** |
| 1.6 | 13.28 | 25.40 | 67.83 | 1.76 |
| 2.0 | 3.64 | 13.48 | 67.09 | 1.99 |
| *target* | *7.0* | *35.0* | *65.0* | *2.3* |

⚠️ **1.3 IS DERIVED, NOT FITTED**: two bodies touch at `2 x BODY_RADIUS` = 1.0, and the neutral
zone is the length of the ball, 11 inches = **0.306 yards**. `1.306` is an actual neutral zone,
and that it lands sacks, completions and interceptions on their targets simultaneously is
corroboration rather than a fit. ⚠️ **THE RUN DISAGREES AND IT IS NOT CLOSE**: over three seeds
the run prefers **1.6** on shape (stuffs 29.3% against 1.3's 43.7% and a real 18%, p50 1.4 against
0.3) while 1.3 is the worst of the three on every measure. **Owner call, and it is a football
question, not a tuning one.** Nothing here is landed — the alignment is left at 1.0.

### ⚠️ SAMPLING INVARIANCE IS STILL BROKEN, AND IT IS PRE-EXISTING AND GLOBAL

Pressure collapses as the timestep shrinks, in **both** arms — control sacks 1.12% / 0.96% /
0.12% at `MOVEMENT_SUBSTEPS` 3 / 6 / 12, swept 1.12 / 0.72 / 0.08. So it is not contact detection. Two
candidates were tested and **refuted**: per-slice re-pairing (forcing `_reformEngagements` to run
once a round left sub=12 at 0.12%, unchanged) and the contact law itself. The remaining suspect
is acceleration — c1441ae already measured that a rusher *"needs about one and a half
uninterrupted rounds to get going, and he is 5.5 yards out with roughly one"* — and whatever in
`moveToward`'s cap, turn debt or `arrive` clamp scales with the slice. **This is the next thing
to chase, and until it is fixed every front-side number on this branch is quoted at substeps=3
and means nothing at any other setting.**

### Also fixed here

`realroster_check.py` ran its whole 18,000-play measurement **at module level**, so `realrun_check`
— which imports it purely for the roster pool — and every probe paid about fifteen minutes before
asking a single question. Behind a `__main__` guard: import is now 0.08s. ⚠️ It costs the one
convenience the earlier commit recorded (a single `realrun_check` invocation no longer prints both
phases); run this file directly for the pass numbers.

### Unit suite: 16 failed → 15, and the one apparent regression is pre-existing

`testPressureRespondsToProtection` and `testProtectionMatters` both recover. `test_pocket::
ThePocket::testTheMatchupIsMonotonic` newly fails — and it is **not a new defect**. Sampled
across nine matchups rather than the test's five, the pocket clock is non-monotonic at the
strong-line end in BOTH arms:

```
dl/ol   94/70  90/73  86/76  83/79  80/80  79/83  76/86  73/90  70/94
swept    3.00   3.00   3.00   3.75   3.75   5.25   6.00   5.25   5.25
control  3.75   4.50   5.25   5.25   5.25   6.00   6.75   8.25   7.50
```

⚠️ **The control inverts at 8.25 → 7.50 and the test does not sample that pair.** The change
moves where the inversion lands, onto a point the test does look at. ⚠️ **A five-point monotonic
assertion over a nine-point non-monotonic curve is a test that passes by sampling**, and it
should be widened rather than the model bent to it.

⚠️ Note also that in this fixture (no rng, deterministic) the swept arm is uniformly FASTER to
the passer at every matchup, while on the full harness pressure is unchanged. The fixture's
alignment is not the league's, which is the standing warning about synthetic pocket harnesses.

### ⚠️ ONE MORE HYPOTHESIS TESTED AND REFUTED: THE `arrive` CLAMP

`moveToward` caps a man who is arriving at `d / seconds` — "reach your landmark within THIS
SLICE" — which is not sampling-invariant: a shorter slice permits a HIGHER speed, so a displaced
blocker recovers his spot faster the finer you sample. That predicts the collapse exactly, and on
the pass it delivers: making the deadline a ROUND took the substeps 3 → 12 sack ratio from **14x
to 1.7x** (1.12% → 1.04% at 3, 0.08% → 0.60% at 12).

⚠️ **AND THE RUN REFUSES IT FLATLY.** The same change takes ypc 4.26 → **7.94** over three seeds,
20+ from 3.8% → 9.2% and p90 from 7.2 → 16 — because at substeps 3 a round-long deadline LOWERS
the cap (`d/0.75` against `d/0.25`), so every defender closing on a gap or a landmark arrives
late and the run breaks open. Reverted.

⚠️ **THE UNCOMFORTABLE READING, AND IT IS THE OPEN QUESTION**: `d / seconds` is the correct
no-overshoot speed FOR A SLICE. It is not obviously a bug — it may be that finer sampling is
simply more accurate and the model's true pressure is nearer the substeps-12 figure of 0.1% than
the substeps-3 figure of 1.1%. That would mean the front is far weaker than the headline numbers
on this branch say. **Settle this before tuning anything else on the pass rush.**

---

## 40. SAMPLING INVARIANCE, SETTLED — THE MODEL HAD NO CONTINUUM LIMIT, AND NOW IT DOES

§39 left the uncomfortable question open: pressure collapses as the timestep shrinks, so is the
fine-timestep answer the true one and the front secretly ten times weaker? **No. The question was
ill-posed, and this settles it.**

### ⚠️ `d / seconds` IS A 1/dt TERM, AND A 1/dt TERM HAS NO CONTINUUM LIMIT BY DEFINITION

`moveToward`'s `arrive` clamp read *"be on your landmark by the end of THIS SLICE"*, so the speed
it permits **diverges as the slice shrinks**. For a man half a yard from his spot:

| `MOVEMENT_SUBSTEPS` | permitted speed |
|---|---|
| 3 | 2.0 yd/s |
| 12 | **8.0 yd/s — his full sprint, to cover half a yard** |
| 48 | 32.0 |

### ⚠️ AND REFINING DID NOT CONVERGE THE MODEL, IT ERASED THE MATCHUP

Measured on the deterministic pocket fixture (**no rng anywhere**, so this is not noise), time to
the passer across the matchup range:

```
dl/ol    94/70  86/76  80/80  76/86  70/94
sub 3     3.00   3.00   3.75   6.00   5.25
sub 32    6.00   6.00   6.00   6.00   6.75      <- the matchup has vanished
sub 48    6.00   6.00   6.75   5.25   7.50
```

A blocker who can snap back to his spot arbitrarily fast **cannot be beaten by anybody**, so the
sack rate falling 28.3% → 0.1% under refinement was never the model becoming more accurate. It
was this term going to infinity. ⚠️ **Neither end of that sweep was "the truth" — there was no
truth to be right about.**

### The fix is the braking law, and it costs no constant

The fastest a man may be going at distance `d` and still stop ON the spot is **`sqrt(2 a d)`**,
with `a` the deceleration he already has (`accelerationOf` × `MOMENTUM_DECEL_MULT`). Timestep-free
by construction. It crosses his top speed at about **six yards**, so beyond that it does not bind
and the old behaviour stands; inside a yard it is actually LOOSER than the old clamp at substeps 3
(1.74 against 1.00 at d=0.25), which is why it is not simply "everyone slower".

⚠️ **`pace` KEEPS ITS OWN RULE.** It says when he has to be there — the ball's remaining flight —
which is a fact about the world rather than about the sampling, and the catch timing is built on
it. Only the no-deadline branch changes.

### After: the matchup survives refinement

```
dl/ol    94/70  86/76  80/80  76/86  70/94
sub 3     3.00   3.00   4.50   6.75   6.00
sub 24    3.75   4.50   8.25      -   7.50
sub 48    3.75   3.75   5.25   6.75   9.75      <- perfectly monotone
```

And the aggregate now **settles** instead of sliding: pressure 35.3 / 5.9 / 8.2 / 3.3 / 2.2 / 2.2
at substeps 1 / 2 / 3 / 6 / 12 / 24.

### ⚠️ BUT IT CONVERGES TO A PASS RUSH THAT DOES NOT EXIST, AND THAT IS A MODELLING GAP

Converged pressure at the shipped alignment is **2.2% against a 35% target**. That is not a
numerical artifact any more — it is the honest answer for a front that begins in body contact with
no channel to win: through is a symmetric push contest, and around is geometrically closed (a ~60°
detour, §38's commit). ⚠️ **So §39's two findings are ONE finding.** The numerics were masking the
modelling gap, and the modelling gap is runway.

With the braking law AND the derived neutral zone (x = 1.306 = two body radii + the length of the
ball), 3,000 plays a cell:

| | sack % | pressure % | completion % | INT % | sack% by rush poor/mid/elite |
|---|---|---|---|---|---|
| x=1.0, sub 3 | 1.47 | 8.23 | 64.29 | 2.50 | 1.20 / 1.49 / 1.71 |
| x=1.0, sub 12 | 0.30 | 2.20 | 68.86 | 1.70 | 0.30 / 0.50 / 0.10 |
| **x=1.3, sub 3** | **8.70** | 17.77 | 63.31 | **2.47** | 8.23 / 8.16 / 9.71 |
| **x=1.3, sub 12** | **5.20** | 10.97 | 68.88 | 2.09 | 4.20 / 5.47 / 5.93 |
| *target* | *7.0* | *35.0* | *65.0* | *2.3* | |

⚠️ **THE RATIO IS THE POINT, NOT THE LEVEL.** At x=1.0 the answer moves **4.9x** between substeps
3 and 12 and the rush rating reads as pure noise at 12 (0.30 / 0.50 / 0.10). At x=1.3 it moves
**1.7x** and the rating discriminates at BOTH timesteps. A front with runway is a front whose
answer means something at more than one sampling rate.

### ⚠️ AND THE RUN NO LONGER DISAGREES — §39's CONFLICT WAS AN ARTIFACT OF THE 1/dt TERM

§39 recorded that *"the run disagrees and it is not close"*, with x=1.3 the worst of the three
alignments on every measure (ypc 3.51, stuffs 43.7%). **That was measured before the braking law
and it does not survive it.** Re-measured on the fixed model, 2,000 carries x 3 seeds:

| DL x | ypc | stuffs | 20+ | 4-6 band | p50 | p90 |
|---|---|---|---|---|---|---|
| 1.0 (shipped) | 4.54 | 37.9% | 4.2% | 7.1% | 0.6 | 7.3 |
| **1.3** | **4.50** | **34.6%** | 4.2% | 7.0% | **0.9** | 6.8 |
| 1.6 | 5.74 | 25.5% | 5.2% | 8.9% | 1.7 | 8.1 |
| *real* | *4.26* | *18.0%* | *2.5%* | *17.0%* | *3.0* | *10.0* |

⚠️ **1.3 IS NOW NEUTRAL-TO-BETTER ON THE RUN, NOT WORSE** — the same ypc as today and three points
fewer stuffs — while being the alignment that puts the pass on target. The conflict was the
divergent clamp, and it went with it. ⚠️ **1.6 remains the best SHAPE on the run** (stuffs 25.5%,
p50 1.7, the widest middle) at the cost of a ypc running hot at 5.74, and it is **not derivable
from anything** — a ball is 0.306 yards long, not 0.6. Taking 1.6 would be fitting; taking 1.3 is
measuring a neutral zone.

### What is landed, and what is not

**Landed: the braking law.** It is a correctness fix — a term with no continuum limit is a bug at
any setting — not a tuning change. ⚠️ It costs the run slightly at substeps 3 (3 seeds a side: ypc
4.20 → 4.57 against a real 4.26, 20+ 3.7% → 4.2%, the 4-6 band 8.2% → 7.0%, p90 6.9 → 7.2 toward a
real 10.0). That price is real and is paid deliberately: the run numbers at substeps 3 were never
trustworthy, because they were quoted off a model that had no limit to be quoted against.

**Not landed: the alignment.** Still 1.0. It is the owner's call and it is a football question.

### ⚠️ THE NEXT QUESTION THIS OPENS: WHO SHOULD `arrive` AT ALL — AND THE OBVIOUS ANSWER IS REFUTED

**`CarryTheBall` is the ONLY objective in the file that defines `arrive`.** Every other one —
`RushPasser`, `PursueBall`, `FillGap`, `CoverMan`, `LastLine` — inherits the default `True`, so
every defender in the model is braking to a **dead stop on his target**, and a pass rusher is
braking to a stop on the quarterback. The braking law now charges the full physical price of that
(capped at 4.93 yd/s two yards out), which is where most of the run cost above comes from.

⚠️ **AND SIMPLY TURNING IT OFF FOR CHASERS IS MEASURED WORSE, SO DO NOT RETRY IT.** With
`arrive=False` on `RushPasser`/`PursueBall`/`LastLine`/`Contain`: sacks **1.47% → 0.77%** and the
rush tercile flattens (1.20/1.49/1.71 → 0.40/0.80/1.10). It is the identical overshoot failure
`moveToward` already records for a receiver at the catch point — *"without a clamp he reaches the
spot EARLY and keeps going, so he is FURTHER from the ball at arrival"* — and a chaser oscillates
around his man for the same reason.

⚠️ **So the answer is not a boolean, it is `pace`.** A chaser has neither "stop here" nor "run
through here" as his goal; he has *intercept this man*, which is a DEADLINE, and `pace` is the
mechanism that already expresses one. ⚠️ **Do not instead loosen the braking law** — that is the
1/dt term returning by a side door.

---

## 41. THE NEUTRAL ZONE IS LANDED — 1.306, AND IT IS DERIVED

Owner, 2026-09-18. `LINE_DEPTH = 2 * BODY_RADIUS + BALL_LENGTH` = **1.306**, replacing the five
down linemen's hardcoded `1.0`. §39 and §40 are the working; this is the result.

⚠️ **IT IS WRITTEN AS A DERIVATION, NOT A NUMBER.** Two bodies touch at `2 * BODY_RADIUS` and the
neutral zone is the length of the ball (eleven inches, 0.306 yards). ⚠️ That required moving
`BODY_RADIUS` above `DEFENSE_ALIGNMENT` — a module-level dict needs its inputs defined first —
and the move is **proved inert**: forcing the alignment back to 1.0 reproduces the deterministic
pocket clock exactly, `[3.0, 3.0, 3.0, 9.0, 4.5, 5.25, 6.75, 5.25, 6.0]` either side.

### Both phases (4,000 plays; 2,000 carries x 3 seeds)

| | x=1.0 | **x=1.306** | real / target |
|---|---|---|---|
| sack % | 1.47 | **8.35** | 7.0 |
| pressure % | 8.23 | 17.50 | 35.0 |
| **completion %** | 64.29 | **64.97** | **65.0** |
| INT % | 2.50 | 2.13 | 2.3 |
| run ypc | 4.54 | **4.45** | 4.26 |
| run stuffs | 37.9% | **34.6%** | 18.0% |
| run 20+ | 4.2% | 4.1% | 2.5% |
| run 4-6 band | 7.1% | 7.5% | 17.0% |
| run p50 | 0.6 | **0.9** | 3.0 |

⚠️ **EVERY RUN MEASURE IMPROVES, which §39 predicted the opposite of** — that entry recorded the
run preferring 1.6 and reading worst at 1.3, measured before the braking law. The conflict was the
1/dt clamp and went with it. Nothing here is a trade.

⚠️ **AND IT IS STILL STABLE UNDER REFINEMENT**, which is the property that makes the number mean
anything: sack 8.35% at substeps 3 against **5.62%** at 12, a 1.5x spread, where x=1.0 moved 4.9x
and the rush tercile read as pure noise at the fine end.

### ⚠️ WHAT IS STILL WRONG, AND IT IS NOT THE ALIGNMENT

**Pressure is 17.5% against a 35% target while sacks are ON target at 8.35%.** The rush gets home
or it does nothing — there is no hurry in between, and `press → sack` sits near 48% against a real
20%. That is the next pass-side question and it is a MODELLING one (a rusher who loses his rep
should still be able to make the throw ugly), not an alignment or a timestep one.

**The run's middle is still hollow**: the 4-6 band is 7.5% against a real 17.0% and p50 is 0.9
against 3.0, with stuffs at 34.6% against 18%. Unchanged in character by any of this work —
§23 is still right that it wants bodies in the way resolved as bodies, which is stage 5.

### ⚠️ TWO PASS-RUSH FIXTURES NOW FAIL, AND BOTH WERE PASSING DEGENERATELY

Unit suite 15 failed / 65 passed, unchanged in count: `testMostPressureNeverReachesHim` and
`YardsAfterTheCatch::testTheGradientIsMonotonic` recover, `testPassRushQualityDiscriminates` and
`testPressureRespondsToProtection` break. ⚠️ **Neither break is a regression — they were both
passing on a division by zero.** Traced across alignments (the fixture's own single seed):

| DL x | rush fixture: poor / elite sacks | protection fixture: weak / strong pressure |
|---|---|---|
| 1.0 (old) | **0.0000** / 0.3830 | 0.681 / **0.000** |
| 1.15 | **0.0000** / 0.1573 | 0.475 / **0.000** |
| **1.306** | 0.0000 / 0.0000 | 0.479 / 0.458 |
| 1.6 | 0.0983 / 0.3970 | 0.712 / 0.690 |

⚠️ **AT THE SHIPPING ALIGNMENT, ELITE PROTECTION ALLOWED EXACTLY ZERO PRESSURE OVER 1,500 PLAYS.**
`assertGreater(weak, strong * 1.15)` against a `strong` of 0.000 is satisfied by any positive
number at all — the measured ratio was **681,000,000** — so the test was not checking that
protection responds, it was checking that protection is IMPENETRABLE. The rush fixture is the same
shape from the other side: its `poor` arm reads 0.0000 at three of the four alignments, including
the one that was shipping, so it only ever asserted that `elite` was non-zero.

⚠️ **THEY FAIL NOW BECAUSE THE DEGENERACY IS GONE**, and what they report is real: protection
moves pressure by only **5%** (0.479 against 0.458), which is the same "the rush gets home or does
nothing" gap as the 17.5%-pressure-with-8.35%-sacks split above, seen from the protection side.
⚠️ **DO NOT WEAKEN EITHER ASSERTION TO GET GREEN.** They are now honest failures pointing at a
real hole; the bar is right and the model has not met it yet.

⚠️ And note the fixture is violently alignment-sensitive (elite sacks 0.383 → 0.157 → 0.000 →
0.397 over six tenths of a yard, one seed), so it cannot arbitrate a rate. Its own docstring
already says so: *"THIS FIXTURE IS NOT THE RATE AUTHORITY — `realroster_check.py` is."*

---

## 42. STAGE 5 RETRIED — THE TRAFFIC ITEM IS BLOCKED AGAIN, AND NOW BEHIND STEP 7

§39 removed §24's stated blocker (the carrier's contest and the contact law no longer disagree
about range or moment), so stage 5's traffic item was retried on the current model. `CONTACT_PAIRS`
is the staging switch the plan asks for — it widens **only the pair set**, never the law — and its
default `'engaged'` is proved inert (the deterministic pocket clock is identical to HEAD's).

### ⚠️ §23's HEADLINE CLAIM DOES NOT REPRODUCE

§23 measured the 4-6 band going **8.4% → ~14%** in every widened variant and concluded *"the
hollow middle is traffic, not blocking"*. On today's model (1,500 carries a cell) it does not:

| pair set | ypc | stuffs | **4-6 band** | p50 | p90 |
|---|---|---|---|---|---|
| **engaged** (control) | 4.06 | 36.7% | **6.4%** | 0.8 | 6.4 |
| opposing, no carrier | 6.40 | 23.1% | **4.8%** | 1.8 | 9.8 |
| opposing, no carrier, drag off | 8.18 | 13.8% | **6.9%** | 2.4 | 11.0 |
| all pairs, no carrier | 5.89 | 24.0% | **5.2%** | 1.5 | 9.2 |
| opposing, carrier included | 14.77 | 33.3% | 6.7% | 1.7 | **75.0** |
| *real* | *4.26* | *18.0%* | *17.0%* | *3.0* | *10.0* |

⚠️ **The band does not move, and ypc and the 20+ rate get much worse.** Stuffs and p50 do move
toward real, but they move there by making everything longer, not by filling the middle. ⚠️ **And
including the carrier now EXPLODES rather than walling him** — ypc 14.77 with a p90 of 75 against
§23's ypc 1.67 — because the arrival-gated impulse hands him momentum where the old per-slice
constraint parked him. Same experiment, opposite failure; §23's numbers are not a guide any more.

### ⚠️ THE PASS COLLAPSE REPRODUCES, AND IS DISQUALIFYING ON ITS OWN

| | engaged | opposing, no carrier | target |
|---|---|---|---|
| completion % | 64.74 | **40.88** | 65.0 |
| INT % | 2.11 | **8.68** | 2.3 |
| sack % | 8.20 | 5.32 | 7.0 |

### ⚠️ AND THE CAUSE IS NOW EXACTLY LOCATED: COVERAGE IS BEING RESOLVED AS A BLOCK

Of every contact the widened set resolves on a pass play, **corner-receiver pairs are 19.4%, at a
mean `pressingInto` of 0.86.** That is a corner braced at near-full effort into his receiver on
almost every coverage tick — a permanent legalised jam, which is precisely why receivers cannot
separate and interceptions quadruple.

⚠️ **`pressingInto` READS AIM, AND A COVERAGE DEFENDER'S AIM IS HIS MAN.** This is §23's lesson
one layer out: there it was *a body in the carrier's path is a tackle*, here it is *a body you are
chasing is not a body you are pressing*, and the intent test cannot tell either pair apart.

### ⚠️ THE OBVIOUS GEOMETRIC FIX IS REFUTED — DO NOT REBUILD IT

Require a press to have the man's TARGET beyond the body in front of him (a blocker aims through
his man, a corner aims beside his). It costs no constant — `_pending` already carries the distance.
**It does not rescue the widening** (completion 40.88% → 42.70%) and it **mis-classifies pass
protection**, because a pass blocker's aiming point is a spot SHORT of the rusher: he is
interposing, not displacing, so he reads as not pressing and the rusher walks through him.

⚠️ **THAT IS STEP 7's DISTINCTION ARRIVING FROM THE OTHER SIDE** — *"run blocking is DISPLACEMENT,
pass protection is INTERPOSITION. Do not collapse them"* — and it says the discriminator is the
JOB, not the geometry. **So stage 5's traffic item is blocked behind step 7, not the reverse.**
The §14.4 order has now been wrong twice in the same place: §23 moved `contestCarrier` ahead of
traffic, and this moves step 7 ahead of both.

### ⚠️ ONE LEAD WORTH KEEPING FROM THE REFUTED ARM

On the **engaged** pair set that same change took pressure **16.84% → 29.04%** against a 35%
target, with sacks holding at 7.08% against 7.0 — by far the closest this branch has come to the
pressure number, and a direct hit on the "sacks are right but there are no hurries" gap from §41.
It cost completions (64.74 → 62.24) and interceptions (2.11 → 3.28), so it is not shippable as
written. ⚠️ But it says the hurry is hiding in **how long a pass blocker's brace should hold**,
which is exactly what step 7 is about to define.

---

## 43. STEP 7 — ITS STATED JUSTIFICATION IS STALE, AND THE REAL ITEM IS 5b

Step 7 (`PassBlock`/`ProtectPocket`/`RunBlock` get a `desire`) is recorded in the tracker as *"THE
GATING ITEM FOR THE WHOLE RUN GAME"*, on the evidence that *"daylight at the aiming point is
0.18-0.56 yards and the share of ticks with room for the carrier to fit is **0.0% — no hole ever
opens**"*. **Re-measured on the current model, that is no longer true.**

| | tracker (§26-era) | **now** |
|---|---|---|
| clearance at the aiming point | 0.18-0.56 yd | p50 **0.39**, p90 **3.36**, max 6.05 |
| ticks with room for the carrier | **0.0%** | **35.0%** |

Holes open on a third of the ticks that matter. The set-then-strike phase and the approach
leverage (§29, §30) did their job; **do not start step 7 from the premise that nothing opens.**

### ⚠️ SO WHERE DOES THE HOLLOW MIDDLE COME FROM? THE FRONT ENDS THE PLAY.

Over 800 carries, by who made the tackle:

| ender | share | mean yards | p50 |
|---|---|---|---|
| **defensive line** | **54.5%** | **−0.19** | −0.2 |
| linebacker | 19.8% | +3.58 | 3.2 |
| end | 11.9% | +3.06 | 2.2 |
| nobody (housecall) | 4.4% | +75.0 | — |
| safety / corners | 9.5% | +6 to +24 | — |

⚠️ **THE SECOND LEVEL IS NOT BROKEN — IT IS STARVED.** When a linebacker makes the tackle the
result is p50 **3.2 yards**, which is exactly the band the model is missing. He only gets 19.8% of
the plays, because the defensive line has already ended half of them at the line. The hollow
middle is not a blocking-quality problem and not a traffic problem; it is **who finishes the
carry**.

### ⚠️ AND IT IS THE DEFECT THIS ENGINE ALREADY FIXED ONCE, RETURNED

| | measured now | the file's record of the last time |
|---|---|---|
| tackles made by a man with a blocker on him | **64.4%** | 58.9% |
| **tackles FOR LOSS** by a man with a blocker on him | **92.1%** | 94.6% |
| a blocked man's mean tackle odds | **0.492** | — |
| a free man's mean tackle odds | 0.530 | — |

Being blocked costs a defender **7% of his tackle odds**. `BLOCKED_TACKLE_RELIEF` was deleted on
the grounds that *"being blocked is now priced in `tackleOdds`, as an arm rather than a relief"*.
Measured, that pricing is very nearly inert.

### ⚠️ THE PRICING IS BACKWARDS — AND FIXING IT IS STILL INERT, WHICH IS THE REAL FINDING

`tackleOdds` reads `tackler.armsOn`/`armsCommit`: **where the DEFENDER's own hands are**. But
`armsOn` follows his own intent, and his intent is the ball — so a man working across his
blocker's face reads as *hands free*, and he is precisely the man a block should be holding.
Measured over 783 tackle attempts by an engaged defender: **55.3% hands on his blocker, 35.0% no
hands committed at all, 9.7% hands on the CARRIER** — so on **44.7%** the block priced nothing.

**Being blocked is something done TO you**, so it was rebuilt to read whoever has hands on HIM
(same quantity, same slice, opposite direction; no constant). ⚠️ **Measured over three seeds a
side, it is inert**: tackles for loss by a blocked man **92.2% → 91.0%**, defensive-line share of
tackles 54.5% → 55.4%, with ypc drifting 4.42 → 4.73 and stuffs 35.4% → 37.3%. **Reverted.**

### ⚠️ BECAUSE THE BLOCK IS NOT TOUCHING HIM: `engagedWith` AND `armsOn` DISAGREE

Of the engaged defenders who make a tackle for loss, **64.6% have NOBODY'S HANDS ON THEM AT ALL**
(`heldCommit == 0`). They are `engagedWith` a blocker who is not in contact with them —
`_reformEngagements` pairs at a **4.8-yard acquisition radius** while hands need about **1.5
yards**, so a pair is "engaged" while three yards apart and nothing is holding anybody.

⚠️ **THAT IS STAGE 5b, AND IT IS NOW THE GATE ON EVERYTHING ELSE** — *"retire `engagedWith` as an
ASSIGNMENT, or demote it to a derived observation"*. §38 already moved the SHED to geometry and
said `engagedWith` was becoming an observation; it only ever did so at the release end. It is
still **formed** by an assignment, and that is the half that matters here.

⚠️ **The read-it-from-the-other-side fix will be needed AGAIN once 5b lands** — a defender's own
intent still points at the ball whatever the pairing rule, so `armsOn` will still be the wrong
question. It is inert today only because the block is not there to be felt. Rebuild it then, not
before.

### The order, corrected a third time

§14.4 said traffic → … → step 7. §23 moved the tackle ahead of traffic. §42 moved step 7 ahead of
traffic. **This moves 5b ahead of step 7.** The current chain is:

> **5b (engagement is contact)** → block pricing reads the man being blocked → the front stops
> making 54% of the tackles at the line → the second level gets the carries it already handles
> correctly (p50 3.2) → the 4-6 band fills → *then* step 7's displacement/interposition `desire`,
> and *then* traffic.

---

## 44. STAGE 5b — TRIED IN ITS DIRECT FORM, MEASURED, REFUTED. THE SPLIT IS THE REAL ITEM.

§43 named 5b as the gate: a pair forms at `ENGAGE_RADIUS * 4` (**4.8 yards**) and survives to
`* 2.5` (**3.0**) while hands reach about 1.25-1.5, so a defender is "blocked" with nobody
touching him on 64.6% of the tackles for loss he makes. The direct reading of 5b — **make the
engagement radius the contact radius** — was built and measured.

### ⚠️ FIRST, A MECHANISM WORTH KEEPING: FORM AND RELEASE MUST NOT BE THE SAME DISTANCE

With both at `reachBetween` the run came apart entirely (ypc 8.43, stuffs 10.6%, the 4-6 band
DOWN to 4.3%). A pair sitting on the boundary flickers engaged/not every slice, which resets
`engagedTicks` and starves `_driveTheBlocks` — a per-round rate — of the persistence it runs on.
**Form on contact, hold until they come apart** fixed that and is the right shape for a block.

### The mechanism works exactly as §43 predicted, and it is still not shippable

3 seeds a side on the run, 3,000 plays on the pass:

| | control | **engagement = contact** | real / target |
|---|---|---|---|
| tackles by the defensive line | 53.4% | **39.4%** | — |
| ...at a mean depth of | **−0.22** | **+0.61** | — |
| tackles by a linebacker | 19.6% | **26.0%** | — |
| run p50 | 0.9 | **2.0** | 3.0 |
| run stuffs | 34.8% | **9.4%** | 18.0% |
| run ypc | 4.74 | 5.58 | 4.26 |
| **run 4-6 band** | **6.9%** | **6.9%** | **17.0%** |
| pass pressure % | 16.70 | **62.27** | 35.0 |
| pass sack % | 7.93 | **15.07** | 7.0 |

⚠️ **THE FRONT DOES STOP FINISHING THE PLAY AT THE LINE** — its share falls a third and its mean
depth crosses from behind the line to in front of it, and the second level picks up what it drops.
That is the whole causal chain of §43, confirmed.

⚠️ **AND THE 4-6 BAND DOES NOT MOVE — 6.9% BOTH WAYS.** The distribution shifts right without
filling the middle: mass goes from *stuffed* to *about two yards*, not to four-to-six. So the
chain in §43 is real up to its last link and **wrong at it**. The missing middle is not downstream
of who makes the tackle.

⚠️ **AND THE PASS BREAKS**: pressure **62.27%** against a 35% target. A pass blocker who is only
engaged while touching cannot hold a rusher who has taken a step, and pass protection is
interposition — staying in front — which is precisely the job that does not require contact.
**That is step 7's distinction again, now blocking 5b as well.**

### ⚠️ WHAT 5b ACTUALLY IS: TWO FIELDS, NOT A RADIUS

The plan's own wording is *"retire `engagedWith` as an ASSIGNMENT, **or demote it to a derived
observation**"*, and the measurements say it must be both, because the two halves have different
consumers:

* **`assignment`** — sticky, chosen at acquisition range, is what `_pairTheLine` produces. Read by
  `_driveTheBlocks`, `dragOn`/`_impeding`, `PassBlock.committed`, `_canStillBlock`, the `intent`
  strings and `advance`'s engaged handling. **Pass protection lives here** and is why the radius
  cannot simply tighten.
* **`engagedWith`** — derived, true only while the two are in contact. Read by `tackleOdds`'s
  block pricing, the geometric shed, and `_resolveContacts`' pair set. **The run's tackle problem
  lives here.**

⚠️ It is a ~20-site refactor and the read sites are already enumerated: 12 in `target`, 6 in
`intent`, 6 in `_resolveEngagements`, 5 in `_reformEngagements`, 3 each in `desire`,
`_resolveContacts`, `_pairTheLine` and `_engageLeadBlocks`, and singles across `dragOn`,
`laneClearance`, `gapCongestion`, `edgeIsWon`, `unclaimedThreat`, `steerCarrier`, `pocketRead`,
`_pursuers`, `deflectVolume`, `ballContact`, `_look` and `_advanceOnce`. **Classify every one
before changing any**, because the flag version above changes all of them at once and that is
exactly why it reads as two separate regressions.

⚠️ **AND THE MISSING MIDDLE IS STILL UNEXPLAINED.** Three stages of blocking work, the traffic
widening, the tackle rebuild and now this have all left the 4-6 band between 6% and 9% against a
real 17%. §23's "it is traffic" is refuted (§42) and §43's "it is who finishes the carry" is
refuted here. **Stop attributing it to the front.** The next place to look is the carrier: what
ends a run that is NOT a tackle at the line — the second-level fit, the pursuit angle, and
whether a back who is through the hole is ever caught from behind at four yards rather than
either stopped at one or gone for twenty.

---

## 45. THE SET SHADED A FULL BODY WIDTH, SO THE BLOCKER PARKED EXACTLY ON THE CONTACT BOUNDARY

⚠️ **FOUND BY WATCHING, WHICH IS THE POINT.** Owner, 2026-09-18, on the first stuffed run in the
viewer: *"at the snap, all the linemen immediately move laterally across the LOS, and the
defenders just run right by them."* Four mechanisms had been tried against this run game and
reverted (§42, §43, §44); none of them was this, and no band measurement would have found it.

### Both halves were real, and they have DIFFERENT causes

| | before | after |
|---|---|---|
| lineman lateral drift from his alignment | 1.0-1.4 yd | 0.8-1.3 yd |
| ticks with a lineman past the line of scrimmage | 49% | 47% |
| **defensive linemen who never touch a blocker all play** | **28%** | **22%** |
| **defenders reaching the backfield NEVER TOUCHED by anybody** | **44%** | **26%** |

### ⚠️ THE ARITHMETIC: TANGENT IS NOT OVERLAP

`RunBlock.leverage` returned `2 x BODY_RADIUS` and its comment called that *"getting your body
across his face ... a number chosen by eye here would be the first fitted constant"*. It is the
wrong number and the confident comment is what kept it: two bodies of radius `BODY_RADIUS` whose
CENTRES are `2 x BODY_RADIUS` apart are **exactly tangent**, grazing at one point with zero
overlap — and `reachBetween` at rest is that same `2 x BODY_RADIUS`. So the set steered every
blocker to a point precisely ON the contact boundary and `moveToward`'s arrive-clamp parked him
there. Measured, the pair sat **1.0-1.2 yards apart at every tick** with contact flickering
55-64% and falling to 17% by tick 6.

**Across a man's face means your body is in his path**, which is overlap. Half the tangent
distance puts his centre at the man's shoulder, bodies through each other by half.

### The two faults are separable, and only one costs the contact

Swept both independently, 1,200 carries a cell:

| set shade | never touch a blocker | | strike offset | never touch |
|---|---|---|---|---|
| 1.00 yd (was) | 28% | | 1.60 yd (`GAP_WIDTH`, is) | 28% |
| 0.50 yd (**now**) | 22% | | 1.00 yd | 27% |
| 0.30 yd | **8%** | | 0.50 yd | 27% |
| 0.00 yd | 8% | | 0.00 yd | 27% |

⚠️ **THE STRIKE'S OFFSET IS NOT THE CONTACT PROBLEM AND IS DELIBERATELY LEFT ALONE.** It aims
`+/- GAP_WIDTH` (1.6 yards) from the man — further than anybody can reach — and moves the
YARDAGE (p50 1.0 → 1.8 at zero offset) while leaving never-touch at 27%. ⚠️ And the drift ACROSS
the line is its `+DRIVE_YARDS_PER_TICK`, re-aimed every tick, which is why the shade fix barely
moved that row.

⚠️ **0.30 RECOVERS MORE CONTACT AND IS NOT TAKEN.** `BODY_RADIUS` is derivable — half of tangent
— and 0.30 is a number chosen because it scored well, which is the practice this branch exists to
remove. If the residual 22% matters, find what it is; do not tune this.

### Measured, 3 seeds a side on the run and 3,000 plays on the pass

| | before | **after** | real / target |
|---|---|---|---|
| stuffs | 34.8% | **31.3%** | 18.0% |
| run p50 | 0.9 | **1.17** | 3.0 |
| run 4-6 band | 6.9% | 7.6% | 17.0% |
| tackles by the defensive line | 53.4% | 51.7% | — |
| ...at a mean depth of | −0.22 | **−0.12** | — |
| tackles by a linebacker | 19.6% | **22.0%** | — |
| run ypc | 4.74 | 4.83 | 4.26 |
| pass sack % | 8.35 | 7.47 | 7.0 |
| pass completion % | 64.97 | 63.10 | 65.0 |

⚠️ **EVERY RUN MEASURE MOVES THE RIGHT WAY AND THE 4-6 BAND STILL DOES NOT FILL** (6.9% → 7.6%
against 17%). This is a real defect fixed on its own merits; it is not a claim that the run is
solved, and the missing middle remains unexplained after five attempts.

### ⚠️ THE LESSON, AND IT IS THE ONE §0 ALREADY WROTE DOWN

Five mechanisms have now been tried against the run band by measurement and all five were
reverted or inert. **The only thing that has moved it was a defect somebody SAW** — the same
result §0 records from the first session, where seven structural faults were found by watching
and none by fitting. Watch the viewer before proposing the sixth mechanism.

---

## 46. MEET-THEN-DRIVE IS RIGHT, AND ONCE BLOCKERS BLOCK THE FRONT CANNOT MAKE A PLAY

⚠️ **OWNER REFRAME, 2026-09-18**: *"on a run play (pass blocking is different), o-line should be
going out to meet the defender they're blocking and driving them away from where the runner will
go."* The code did neither. Its first step is a lateral slide **at the blocker's own depth** —
`RunBlock.target` returns `(a.x, ...)` and the comment calls it *"a REPOSITION, NOT A PRESS"* — so
he never goes out to meet anybody; and its second aims at a point `±GAP_WIDTH` (1.6 yards) to the
SIDE of his man, which steers him around rather than through. Built as stated: approach at the
DEFENDER'S depth, then drive along the line **from the hole, through him**.

### It is the biggest movement on blocking this branch has produced

| | current | **meet & drive** | real |
|---|---|---|---|
| defenders never touched by a blocker | 22% | **10%** | — |
| defensive line's share of tackles | 50.4% | **36.2%** | — |
| run p50 | 1.2 | **2.2** | 3.0 |
| **stuffs** | 30.1% | **0.3%** | **18%** |
| ypc | 4.78 | 5.59 | 4.26 |

### ⚠️ AND THE FRONT THEN CANNOT WIN A REP AT ALL. THREE ESCAPES, ALL REFUTED.

Measured under meet-and-drive: the line is engaged **80%** of ticks (was 71%), releases fall
**2.06 → 1.34 per play**, and it is driven about **3 yards off the ball**. Stuffs 0.3-0.6%.

⚠️ **1. A POSITIONAL SHED — REFUTED.** The shed asks `pressingInto(blocker → defender)`, i.e. *is
the blocker still AIMING at him*, which under meet-and-drive is pinned near 1.0 forever — the same
collapse §38 recorded on the pass (*"a shed that asks 'is he in my way' answers yes by
construction"*). Rebuilt positionally on `dragOn`'s own geometry (his BODY ahead of me along my
heading, within `2 * BODY_RADIUS` of my line): **stuffs 0.5%**, unchanged. The blocker genuinely
*is* in the path, so a positional test agrees with the aim test.

⚠️ **2. REAL HANDS — A GENUINE BUG, AND NEARLY INERT.** See below; stuffs 0.4% under meet.

⚠️ **3. A SHOULDER TO WORK — REFUTED.** A blocked defender aims straight at the ball, so with the
blocker directly between them his drive is **entirely normal** and Coulomb friction has no
tangential force to resist: he cannot work across a face he never attacks. (`RushPasser` already
bends around bodies on the pass; `FillGap` does not.) Given the ball-side shoulder to attack:
**stuffs 0.3%**, unchanged.

⚠️ **SO THE MISSING STUFFS ARE NOT A MISSING ESCAPE MECHANISM.** Three candidate answers to the
owner's *"how do they get out of it — a power battle, or agility"* and none of them moves the
number. Both mechanisms are in `resolveContact` already (the normal contest is overpowering; the
Coulomb stick/slip is the swim), and with blockers actually blocking, neither fires.

⚠️ **AND IT MAY BE CORRECT FOOTBALL, WHICH IS THE UNCOMFORTABLE PART.** A real tackle for loss is
usually an UNBLOCKED man or one who penetrates before the block arrives, not a lineman beating a
sustained block — real TFL is ~5-8%, and most of the 18% "stuffed" band is a no-gain run where the
SECOND LEVEL met the back at the line. With five blockers on five linemen the front is accounted
for; the stop has to come from the linebacker arriving on time. He is aligned at **4.5 yards** and
his tackles land at p50 **3.2**.

### What is landed: a defender's hands

`blockRating` reads `blocking`, and **the run path has never written one** — measured over a live
run, the defensive line came back **80.00 with a standard deviation of 0.000** against an
offensive line spanning 73.7-89.0. Every defender in the league fought hands at exactly neutral.
⚠️ **It is the identical fault this branch's head commit fixed for PASS rushers**, whose message
says in terms: *"only the offence was ever repaired."* `initiative.py` writes `blocking` for a
rusher and for a protector; nothing wrote it for the run, so the DEFAULT is where it has to live
or the silence returns with the next harness.

`(power + agility) / 2` is this function's own prior definition — its docstring records four sites
carrying exactly that inline — and it is the owner's two mechanisms. ⚠️ **It buys SPREAD, NOT
LEVEL**: compressed attributes centre on 80, so the average contest barely moves (stuffs 31.3% →
30.0% over 3 seeds, pass untouched at sack 7.43 / completion 63.44) while a strong lineman now
beats a weak one, which is the whole reason an attribute exists.

### ⚠️ MEET-AND-DRIVE IS NOT LANDED, AND THAT IS A HOLD RATHER THAN A REJECTION

It is the right model and it is measurably right on every blocking number. It cannot ship at 0.3%
stuffs against a real 18%, and the thing that would make it shippable is **not** at the line — it
is whether the second level arrives in time. Land it together with that, not before.

---

## 47. THE OFFENSIVE LINE NEVER FIRES OFF THE BALL — SEEN, THEN MEASURED

⚠️ **OWNER, 2026-09-18, FROM THE VIEWER**: *"the o-line doesnt move off the LOS at all, but it
seems like on tick 1 they have hands on a defender. so they mostly stalemate right at the line and
then by tick 2 on a stuff half of the d-line has shed the block and is in the backfield... I'm
guessing the geometry of the players body is making it so that they're immediately touching when
there should be some space between them so the blockers can travel to them."*

Every clause of that is correct, measured over 700 carries:

| | measured |
|---|---|
| ground a blocker covers **before first contact** | **0.13 yd** (p90 0.28) |
| pairs in contact by tick 1 | 59% |
| first shed | p50 tick 3, p90 4 |
| **movement the block generates** | **−0.37 yd** (p10 −1.07) |
| offensive line's x against the LOS, ticks 1-4 | +0.05, −0.10, −0.45, −0.65 |

⚠️ **THE BLOCK PRODUCES NEGATIVE MOVEMENT.** The pair's centre goes BACKWARD. This is not a
stalemate at the line, it is a slow loss, and the offensive line finishes behind where it started.

### ⚠️ AND THE NEUTRAL ZONE WAS DERIVED AGAINST THE WRONG DISTANCE — MY ERROR, §41

§41 set `LINE_DEPTH = 2 * BODY_RADIUS + BALL_LENGTH` = **1.306**, reasoning from where two BODIES
touch. But contact in this engine begins at **arms-extended reach**, `reachBetween`, which measures
**1.54** once both men have an aim. So the front is inside contact range before anybody moves, and
the alignment gap never bought the approach it was supposed to. The same class of error as the one
§41 fixed, one term further out.

⚠️ **AND THE PAIR THEN LIVES ON THE BOUNDARY**: gap 1.48 against reach 1.54 at tick 1, 1.52 against
1.52 at tick 2, 1.48 against 1.45 at tick 3. They are within six hundredths of a yard of the
contact threshold for the whole rep, so the block **engages and disengages** — in contact on only
51-61% of ticks. That is why it holds nothing.

### Three candidate causes tested; two refuted, one partial

⚠️ **NOT THE PRESS.** The blocker presses HARDER than the defender (`pressingInto` 0.85 against
0.59) and the net drive on the pair is **+396 in the offence's favour**. Force one way, displacement
the other — so the force model is not what is losing the rep.

⚠️ **NOT THE `arrive` CAP, although it looked certain.** The clamp is below the blocker's top speed
on **96%** of his engaged steps (p50 cap 5.63 against 8.40), and an engaged blocker moves at
**1.04 yd/s**. But `RunBlock.arrive = False` — letting him run THROUGH his man, which is the
owner's own description — measures **inert**: engaged speed 1.32 → 1.34, block movement −0.37 →
−0.39, his position against the LOS unchanged. Recorded so it is not rebuilt. §40 had already
refuted `arrive=False` for chasers; this refutes it for blockers.

⚠️ **SPACE IS PARTIAL, AND IT DOES FIX THE COLLISION.** Sweeping the front's depth:

| DL depth | travel before contact | closing speed at contact | block movement | stuffs | p50 |
|---|---|---|---|---|---|
| 1.306 (shipped) | 0.13 | **−0.40** | −0.37 | 28.3% | 1.2 |
| 1.6 | 0.12 | −0.08 | −0.43 | 25.2% | 1.7 |
| 1.9 | 0.32 | +0.09 | −0.38 | 22.8% | 1.9 |
| 2.2 | 0.29 | **+0.25** | −0.37 | **15.5%** | **2.1** |

Closing speed crosses from negative to positive — the contact becomes a real collision rather than
a static push, which is the same defect the PASS rush had and the same fix — and the shape improves
throughout. ⚠️ **But block movement does not move at all.** Room lets them meet properly; it does
not make the block win.

### ⚠️ THE PATTERN, AND IT IS NOW THREE FOR THREE

Every structural fault found on this run game has been a quantity sitting **exactly on a
threshold**, because the distances are derived from the same `BODY_RADIUS` that defines the
thresholds:

1. the front aligned at `2 * BODY_RADIUS` = **exactly** the at-rest contact distance (§41);
2. the leverage shade at `2 * BODY_RADIUS` = **exactly** tangent, zero overlap (§45);
3. the engaged pair at gap 1.48 against reach 1.54 — **within 0.06 yards** for the whole rep.

None was findable by measuring bands, and all three were seen. ⚠️ **Check any new distance against
the threshold it will be compared to**, rather than against the body that generated both.

### The space, added — and it is the first real conflict between the two phases

`LINE_DEPTH` is now `2 * BODY_RADIUS + 2 * armsOf(NEUTRAL_RATING) + BALL_LENGTH` = **2.056**,
measured to where contact BEGINS rather than to where bodies touch. ⚠️ `armsOf` and the
`ARM_REACH_*` constants moved up beside `BODY_RADIUS`, because a module-level expression needs its
inputs first; same constants, same function, only the position.

| | 1.306 | **2.056** | real / target |
|---|---|---|---|
| ground covered before first contact | 0.13 yd | **0.34** (p90 0.94) | — |
| pairs in contact at tick 1 | 59% | **13%** | — |
| first contact | tick 1 | **tick 2** | — |
| run stuffs | 30.0% | **21.2%** | 18.0% |
| run p50 | 1.23 | **1.67** | 3.0 |
| run 4-6 band | 7.7% | **9.5%** | 17.0% |
| line's share of tackles | 51.2% | **45.4%** | — |
| ...at a mean depth of | −0.09 | **+0.21** | — |
| linebacker's share | 22.0% | **28.0%** | — |
| run ypc | 4.72 | 5.49 | 4.26 |
| **pass sack %** | **7.43** | **1.97** | **7.0** |
| pass pressure % | 16.57 | 15.30 | 35.0 |
| pass completion % | 63.44 | 65.32 | 65.0 |

⚠️ **THE RUN IMPROVES ON EVERY SHAPE MEASURE AND THE PASS RUSH COLLAPSES.** Sacks fall to a third
of target while PRESSURE barely moves (16.6% → 15.3%), so the rusher still arrives and can no
longer finish: press→sack goes from ~45% to ~13%. He has the same runway and three quarters of a
yard further to travel, and the sack window does not survive it.

⚠️ **AND THE BLOCK STILL LOSES GROUND**: movement −0.37 → −0.42, exactly as the depth sweep
predicted. Room fixes the MEETING (closing speed at contact crosses from −0.40 to positive, so the
inelastic impulse can fire at all) and does nothing about who wins the rep. Those are two separate
faults and only one of them is addressed here.

⚠️ **THIS IS THE FIRST CONFLICT BETWEEN THE PHASES THAT HAS NOT DISSOLVED ON INSPECTION.** §41's
apparent run/pass disagreement turned out to be the `1/dt` clamp and went with it; this one is
real, and it is a genuine statement about the model: **the run wants the front off the ball and
the pass wants it near the quarterback.** Real football puts them in the same place, so something
else is wrong — most likely that the rush's sack window is too tight, given pressure survives the
move and conversion does not. **Owner call, and it should not be settled by splitting the
difference.**

---

## 48. THE BLOCKER GOES AND MEETS HIM — LANDED. AND THE CARRIER RUNS AT A THIRD OF HIS STRIDE.

⚠️ **OWNER, FROM THE VIEWER, AFTER THE SPACE WAS ADDED**: *"it takes 6 ticks before any of the
defenders are even engaged in blocks. they arent attacking defenders off the ball, they seem to
just be hovering near them and slowly retreating. the lineman in the left just slides laterally
leaving the defender lined up in front of them free to the backfield."* And separately: *"the
runner on a run up the middle doesnt hit the LOS until 1.5s after the snap."*

### The set aimed at his OWN depth, so he never advanced. Landed: he goes and meets him.

The set branch returned `(a.x, dy + leverage)` — **his own x** — so a blocker did not move forward
at all before contact, and the shade then walked him sideways off his man. ⚠️ **Widening the
neutral zone made it plainer rather than better**: it bought him a whole extra round of sliding
before he reached anybody, which is exactly what the owner watched. He now approaches at his MAN'S
depth, with the shade only choosing a shoulder, and drives from the hole through him.

| | set (was) | **meet & drive** |
|---|---|---|
| first contact | 1.50s | **0.75s** |
| the line's x, ticks 1-4 | +0.21, +0.16, −0.26, −0.63 | **+0.55, +1.05, +1.47, +2.26** |
| **movement the block generates** | **−0.41** | **+0.42** |
| run p50 | 1.6 | 2.5 |
| line's share of tackles | 46.3% | 32.9% |
| **stuffs** | 21.8% | **0.2%** |
| ypc | 5.66 | 6.55 |

⚠️ **IT IS THE FIRST TIME ON THIS BRANCH A RUN BLOCK HAS DRIVEN ANYBODY**, and it is NOT shippable
alone: once blockers block, the front has no way to win a rep, and §46 measured three candidate
escapes all inert. **It is landed because what it replaces is a VISIBLY wrong objective, and
keeping a wrong objective for a closer stuff rate is the fitting this branch exists to stop.** The
defensive win condition is the next piece and the two ship together.

### ⚠️ AND THE SECOND HALF OF THE REPORT IS A SEPARATE, LARGER FAULT: TRAFFIC EATS TWO THIRDS OF HIM

The carrier crosses the line at **1.75s** (real 1.3-1.8, so the TIME is at the slow end of real and
is not the story). What is the story is his speed:

| time | share of his own top speed |
|---|---|
| 0.75s | 29% |
| 1.50s | 60% |
| **2.25s** | **23%** |
| 3.00s | 33% |
| 4.50s | 91% |

He builds to 60%, **collapses to 23% as he reaches the line**, and only recovers once he is past
everything. Real backs cross at 80-90%.

⚠️ **MEASURED: `dragOn` LEAVES HIM 0.33 OF HIS STRIDE AT THE MEDIAN, ON 100% OF HIS STEPS**, p50
and p90 both 0.33 — pinned near the bottom for the whole play, against a `DRAG_FLOOR` of 0.15. His
own aiming cap binds on 36% of steps and a `pace` deadline on 27%, so drag is the dominant term by
a distance.

⚠️ **AND HE IS CARRYING TWO TRAFFIC MODELS AT ONCE** — `dragOn` (bodies in his path, floor
`DRAG_FLOOR` 0.15) and `trafficFraction` (lane clearance, floor `TRAFFIC_SLOWEST` 0.456). §23
already named this: *"Keep `dragOn` alive for the carrier alone and it is two models on one job,
and it measures worse than either."* It is still true, it is unfixed, and it is most of why the
whole run game reads slow. ⚠️ **Do not simply delete his drag** — §23 measured that too, and with
nothing obstructing him he runs a crowded box untouched (stuffs 8.6-11.2%). The job is to have
ONE model of traffic, not none.

### The front now gets off the ball — and it is a LOOK fix, not an outcome fix

⚠️ **OWNER, FROM THE VIEWER**: *"the defensive line looks flat footed, they seem to stay where
they are and let the o-line charge them. they should be attacking the LOS as well."*

Measured, the front IS attacking — it aims at **x = −4.25**, deep in the backfield — and moves the
other way: +2.14 → +2.25 → +2.32 → **+3.00**, five yards from where it wants to be. Drag is not
holding it (stride 0.78-1.00). Two things are, and only one is fixable here.

⚠️ **§30's SNAP-COUNT ADVANTAGE CONFLATES TWO DIFFERENT READS.** It holds the whole defence for
`reactionOf(instinct)` — 0.20s at instinct 100, **0.45s at 60** against a 0.25s slice, so up to two
frozen slices, which is exactly what reads as flat-footed. But diagnosing run-or-pass from flow is
a **choice** reaction and a lineman going on the movement of a body a yard away is a **simple**
one, and simple reaction time is about half of choice. `SIMPLE_REACTION_SHARE = 0.5` applies to
`DEFENSE_LINE` only. ⚠️ Anything at or below 0.5 measures identically, because the front's reaction
is then inside one slice either way — so 0.5 is the conservative end of a plateau, not a fitted
point.

| | before | **front keys movement** |
|---|---|---|
| DL speed at tick 1 | 0.63 | **1.15** |
| DL x, ticks 1-4 | +2.14, +2.24, +2.31, +2.95 | **+2.05, +2.10, +2.06, +2.54** |
| stuffs | 0.3% | 1.8% |

⚠️ **IT FIXES THE LOOK AND NOT THE OUTCOME.** He gets off the ball, he stops drifting backwards,
and he is still driven the moment the block lands. §46's defensive win condition remains the
gating item and this is not it.

---

## 49. THE FRONT WAS NEVER POINTED AT ANYTHING — AND THAT IS THE DEFENSIVE WIN CONDITION

⚠️ **OWNER, FROM THE VIEWER**: *"the defensive line just seems to be getting pushed around too
easily. and they are still just waiting for the o-lineman to come meet them. there's no clash in
the space between them. some d-lineman will move toward the LOS, but most of them still kind of
hover where they started."*

### They were not hovering. They were running SIDEWAYS.

Per slice, the front's velocity: forward **+0.11 / −0.11 / +0.02** over the first three ticks
against a lateral **1.11 / 2.07 / 2.13**. All of the motion was across, none of it was at the
line. And 100% of down linemen want `gap` — with **their aiming point 2.11 yards off their own
lane**.

⚠️ **BECAUSE THE FRONT ALIGNED HEAD-UP ON THE BLOCKERS AND WAS ASSIGNED TO GAPS.** A down
lineman's job is a GAP; the five aligned at the blockers' own y (−4.5, −2.2, 0, +2.2, +4.5) while
the gaps sit at ±1.10, ±3.35, ±7.5. **Nobody started in the gap he was responsible for**, so every
one of them opened the play travelling laterally to reach it while a blocker charged him.

### ⚠️ AND IT IS THE DEFENSIVE WIN CONDITION §46 COULD NOT FIND

§46 tried three physical escapes from a block — a positional shed, real hands, a shoulder to work
— and **all three measured inert**, with stuffs stuck at 0.2-2.1% against a real 18%. The answer
was not in the physics:

| | head-up | **in-gap** |
|---|---|---|
| forward velocity, ticks 1-3 | +0.11, −0.11, +0.02 | **−0.83, −1.29, −0.60** |
| **run stuffs** | 2.1% | **31.2%** |
| line's share of tackles | 33.8% | 55.3% |
| **pass sack %** | 1.97 | **10.32** (target 7.0) |
| pass pressure % | 15.30 | **22.60** (target 35.0) |
| **sack % by rusher quality** | flat | **6.26 / 10.27 / 14.42** |

⚠️ **THE FRONT COULD NOT WIN BECAUSE IT WAS NEVER POINTED AT ANYTHING.** No change to the contact
law, the shed, the hands or the block was needed; the men were simply aimed sideways. ⚠️ **And
that rusher tercile is the sharpest discrimination this branch has produced** — the pass rush had
the same defect, rushers head-up on blockers with nowhere to go but around.

⚠️ **BOTH PHASES NOW OVERSHOOT** — stuffs 31% against 18%, p50 0.7 against 3.0, sacks 10.3 against
7.0 — which is the same magnitude of wrongness as before in the opposite direction, and is
calibration rather than structure. **For the first time on this branch both sides have a working
mechanism.**

⚠️ **THE STALE COMMENT WAS RIGHT ALL ALONG.** `GAPS` still carried *"the four down linemen at
−3.5, −1.2, 1.2, 3.5 -- so the front is aligned IN the interior gaps by construction"*. True of
the FOUR-man front; the five-man head-up front replaced it on 2026-09-08 and the comment was left
describing a front that no longer existed. `DEFENSE_ALIGNMENT` is now built FROM the gap centres,
so the claim cannot go stale again: the alignment IS the gap.

### Also found here, and not fixed

⚠️ **`_driveTheBlocks` TELEPORTS BODIES.** It writes `d.x += v[0] * mag` directly — no force, no
mass, no contact test — for any pair where `engagedWith` is set, and engagement forms at **4.8
yards**, so a blocker two yards away and touching nobody moves that defender by fiat every round.
The amount is a rating difference plus a dice roll. Deleting it measures nearly inert now (ypc
6.0 → 6.6), so it is a cleanliness item rather than a behaviour one — but it is the last
unconverted mechanism and holds the final four dials. ⚠️ And the front is marked **engaged from
the first slice with nobody's hands on it for a full second**, which is §44's assignment-versus-
contact gap showing up where it does the most visible damage.

---

## 50. WHAT IS LEFT IS AN UNOPTIMISED OFFENCE — OWNER DIRECTION, AND ONE SCHEME IDEA ALREADY REFUTED

⚠️ **OWNER, 2026-09-18, after the front was aligned in its gaps**: *"the shape and physics of what
we have now is better and looks like real players behaving mostly right... what this mostly looks
like now is an unoptimized offense. o-lineman are trying to block defenders who are moving away
from them, so they're never able to contain them. this just calls for blocking schemes and
changing who is assigned to who depending on the direction of the run. also, the running back and
tight end can be in different positions. sometimes the TE can be lined up on the line on the side
the run is going to help seal off the end, sometimes the TE can be in the backfield to be a lead
blocker."*

Measured, the observation holds: **a blocker's man is travelling away from him on 91% of ticks**,
and the lateral separation between a blocker and his assigned man is **1.00 yard**.

### ⚠️ BUT "MOVING AWAY" IS NOT A USABLE METRIC, AND THE OBVIOUS SCHEME IS REFUTED

`_pairTheLine` sorts both sides by `y` and zips them — *block the man in your lane* — which is not
a scheme at all. The obvious replacement is to pair by **threat to the hole**: the blocker nearest
the gap takes the defender nearest the gap. Measured over 1,200 carries a side:

| | lane order (shipped) | nearest-the-hole |
|---|---|---|
| stuffs | 31.3% | **35.0%** |
| p50 | 0.75 | **0.5** |
| 4-6 band | 7.2% | 5.4% |
| line's share of tackles | 55.1% | **65.2%** |
| his man is moving away | 91% | **91%** |

⚠️ **It is worse on every measure**, because it stacks blockers around the hole and frees the
backside. ⚠️ **And the 91% does not move at all**, which retires the metric: every defender is
flowing to the ball, so from *somebody's* point of view he is always leaving. The question is not
whether his man is moving away, it is **whether the blocker ends up between that man and the
ball** — which is a leverage question, not a pairing one.

### What a real scheme needs, none of which exists

1. **Play-side and backside are different jobs.** Play-side linemen reach or down block — get
   across the defender's face to the ball side. Backside linemen cut off pursuit. Today every
   lineman does the same thing.
2. **The assignment is a GAP, not a man** — each blocker is responsible for a gap relative to the
   call, and takes whoever shows in it. That is how a defender who slants away stops being
   "his man" at all.
3. **Formation variety.** `I_FORM` puts the tight end at `(-LEAD_BACK_DEPTH, 0.0)` on EVERY run,
   so he is always a backfield lead blocker. The owner wants him on the line, play-side, to seal
   the edge on some calls — which is also the fix for the edge asymmetry §(gap measurement)
   found, where the D-right gap has no defender within eight yards.
4. **Somebody pulls.** No lineman ever leaves his lane to lead through the hole.

### ⚠️ AND THE NOSE IS A SEPARATE, SMALLER THING

Owner: *"the center of the defensive line doesnt seem to move forward at all."* Correct — measured
forward velocity by lineman: dl1 **+1.38**, dl2 **+1.24**, dl3 **−0.03**, dl4 +0.64, dl5 **+1.46**.
⚠️ He is the one man NOT aligned in a gap (y = 0.0, head-up on the centre) and therefore the one
man squarely covered by a blocker. That is real football — a 0-technique nose is covered and
two-gaps — but a nose who contributes nothing is not, and `GAPS` has no A gap for him to be
assigned to. **Either give him a gap or give him a two-gap job; do not leave him aimed at
nothing.**

### ⚠️ THE SHIFTED FRONT — BUILT AND MEASURED, DELIBERATELY NOT WIRED

⚠️ **OWNER, 2026-09-18**: *"the d-line does usually line up offset from the offensive line, so all
5 can just shift over so they're all in a gap"* and *"the direction that they shift can be a coach
play call if they think the run is going a certain direction."*

That is the answer to the nose, and to more than the nose. **Five men and six gaps cannot be
balanced** — the current front keeps one head-up on the centre, and he is the only lineman with no
forward velocity. A shifted front is five CONSECUTIVE gaps, every man in one, and the only
question is which end it gives up.

`shiftedFront(sign)` and `frontShiftRead(rng, instinct, towardPositiveY)` are built.
⚠️ The read is handed the truth and then gets it **wrong** at a rate instinct sets — a read, not
clairvoyance and not a guess. `skill = (instinct - 60) / 40` is this file's own convention, the
same mapping `seesThrough` uses. ⚠️ `FRONT_READ_EDGE` (0.5) is a genuinely new constant and is
named as one: at neutral the call is a coin flip, which is the only defensible anchor, and this is
how far skill moves you off it (25-75% across the range).

**Measured over 1,500 carries a side:**

| front | ypc | stuffs | 4-6 | p50 | D-line tackles |
|---|---|---|---|---|---|
| reads the side **right** | **3.03** | 7.1% | 5.0% | 1.2 | 68.5% |
| **coin flip** | **4.99** | **19.5%** | 6.3% | 1.3 | 55.8% |
| reads it **wrong** | **6.17** | 34.2% | 8.0% | 1.3 | 50.5% |
| balanced, nose head-up (shipped) | 6.10 | 31.0% | 7.3% | 0.7 | 55.2% |
| *real* | *4.26* | *18.0%* | *17.0%* | *3.0* | — |

⚠️ **THREE YARDS A CARRY BETWEEN A RIGHT READ AND A WRONG ONE** — the largest coaching lever this
model has, and the first real job for a defensive read on a running play. ⚠️ **And a coin flip
alone lands ypc 4.99 and stuffs 19.5% against a real 4.26 and 18.0%**, which no balanced front has
managed.

⚠️ **IT IS NOT WIRED, AND THE REASON IS THE PASS.** Slanting inside `assignRunObjectives` leaves
pass plays on a statically slanted front and took **sacks to 13.56% against a 7.0 target**. The
call has to be made once, pre-snap, for BOTH phases — a defensive formation chosen before the play
is known, which is what a real slant is. Doing it inside the run's own assignment is the same
mistake as a run-only fix to a two-phase model. **Wire it at the call, not at the assignment.**

---

## 51. FOUR DOWN LINEMEN, EACH IN A GAP — AND BOTH PHASES MOVE TOWARD REAL AT ONCE

⚠️ **OWNER, 2026-09-18**: *"what if we went back to 4 down lineman in the gaps instead of 5?
defenses typically have 4 at most anyway."*

It solves the arithmetic rather than working around it. **Five men in six gaps cannot be balanced**
— §49 put four in gaps and left a nose head-up on the centre, and measured he was the only lineman
with no forward velocity at all. **Four men and four interior gaps is balanced, symmetric and has
nobody left over.** It is also exactly what the `GAPS` comment described before 2026-09-08.

The fifth man is not deleted — he was added to fix a man count (the offence fields ten) and that
count still has to hold. He aligns at second-level depth, and `onTheLine` is computed from depth,
so he takes a second-level job on a run by himself.

| | five (nose head-up) | **four in gaps** | real / target |
|---|---|---|---|
| **run ypc** | 6.30 | **4.66** | **4.26** |
| forward velocity, the front | +1.40, +1.25, **−0.03**, +0.61 | **+1.43, +1.62, +1.43, +0.56** | — |
| **pass sack %** | 10.28 | **8.48** | **7.0** |
| **pass pressure %** | 22.80 | **29.72** | **35.0** |
| **pass completion %** | 61.38 | **64.47** | **65.0** |
| **pass INT %** | 3.00 | **2.32** | **2.3** |
| run stuffs | 30.3% | 36.0% | 18.0% |
| run p50 | 0.7 | 0.25 | 3.0 |
| run 4-6 band | 7.9% | 5.0% | 17.0% |

⚠️ **ALL FOUR PASS NUMBERS MOVE TOWARD TARGET AND THE RUN MEAN LANDS**, which nothing else on
this branch has done in one change. ⚠️ **The run SHAPE is the cost and it is not small** — stuffs
36% against 18%, p50 0.25 against 3.0. Four men who can all penetrate beat four who can plus one
who cannot, so the front is now too effective rather than too passive.

⚠️ **THE COUNTER IS A BLOCKING SCHEME, WHICH IS THE OWNER'S OWN NEXT ITEM.** Five blockers against
four linemen leaves a SPARE, and `_pairTheLine` leaves him unpaired rather than doubling or
climbing. A double team is the specific answer to "the front penetrates too easily", and it does
not exist.

### ⚠️ TWO TRAPS IN THE WIRING, BOTH HIT

1. **Renaming him out of `DEFENSE_LINE` removed a pass rusher.** `initiative.resolve` maps the
   pass rush onto those slots, so a four-slot line silently dropped a man and sacks fell **8.48%
   → 3.28%** against a 7.0 target. He keeps the slot name; **where he ALIGNS and whether he
   RUSHES are different questions** and that tuple answers the second.
2. ⚠️ **He therefore also keeps `SIMPLE_REACTION_SHARE`'s fast get-off**, which belongs to a man
   keying the body a yard in front of him and not to one reading a play from depth. Small, and
   named so it is not forgotten.

---

## 52. A BLOCKING SCHEME, DOUBLE TEAMS, AND TWO ALIGNMENT BUGS THE VIEWER FOUND

⚠️ Four changes, all from the owner watching (2026-09-18).

### 1. A blocked lineman was clairvoyant

*"the d-line is always moving in the direction of the running back from tick 1. so instead of
attacking the LOS, they are moving diagonally in the direction of the runner. this seems like
omnipotence."* It was. `FillGap.target`'s engaged branch returned `(carrier.x, carrier.y)` — the
back's **exact coordinates** — so every blocked lineman slid at the ball from the first tick.
Measured: the front's aiming point sat **0.43 yards from the runner's y** and **1.95 yards off its
own gap**. It now holds its lane (`(carrier.x, self.laneY)`); the x stays the carrier's, which is
the half that was right — he penetrates to the ball's depth rather than stopping on the line.

### 2. The I-formation back was offset

*"its strange that the runner is aligned offset the QB as well."* `I_FORM` inherited
`OFFENSE_ALIGNMENT`'s `rb` at y = +2.0 — right for a pro set, wrong for an I. ⚠️ **Between them
these two were the whole left/right asymmetry** measured earlier (runs right gaining 3.5x runs
left): the front's clairvoyant aim took left/right ypc from 3.24 / 5.04 to 3.70 / 3.41, and
centring the back took it to 7.24 / 7.28.

### 3. The scheme: every blocker takes the man on his BACKSIDE

*"they should be trying to push or seal off defenders away from the direction the run is going. so
if the run is going right, then the lineman on the left should be taking the defenders on their
left, since those defenders are more likely to want to shoot to the right."*

⚠️ **That rule means a blocker is ALREADY play-side of the man he takes** — between him and the
hole, with the leverage won before contact rather than fought for after it, which §27 measured is
the only way it can be won. And the spare falls out on the backside by construction.

| | lane order | **seal backside** |
|---|---|---|
| **blocker is between his man and the hole** | **57%** | **90%** |
| p90 | 6.0 | **10.5** (real 10.0) |
| line's share of tackles | 45% | 36% |

⚠️ **The old "is his man moving away" metric is retired** — it read 91% under every scheme, because
every defender flows to the ball and is therefore leaving somebody.

### 4. Double teams, and the one that could not work

⚠️ **A DEFENDER CAN NOW BE BLOCKED BY TWO MEN.** `engagedWith` is a 1:1 assignment, so the helper
points at a defender who is still pointed at his first blocker, and `_resolveContacts` used to
require the pointing to be MUTUAL — the help was invisible. It resolves a one-sided offence →
defence pair now, and that is the whole mechanism.

⚠️ **THE FIRST ASSIGNMENT WAS GEOMETRICALLY IMPOSSIBLE AND MEASURED 0.00.** Sending the spare at
the man nearest the HOLE cannot work: the seal rule puts him on the backside and the play-side man
is about six yards away, outside the pairing radius. A backside tackle cannot double a play-side
three-technique. He helps on the man nearest HIM, which is a cut-off double: **0.99 doubled
defenders per frame**, idle blockers **1.40 → 0.37**.

⚠️ **THAT IS NOT THE PLAY-SIDE COMBO**, and the difference should not be papered over: a real
combo is two ADJACENT play-side blockers on one man with one climbing off to the linebacker. It
needs the pairing to hand two blockers to one defender ON PURPOSE rather than placing a leftover,
and a rule for when the second man comes off. The one-sided contact is the half that makes it
possible.

### Where this leaves both phases

| | now | real / target |
|---|---|---|
| pass sack % | 8.36 | 7.0 |
| pass pressure % | 30.24 | 35.0 |
| pass completion % | 64.86 | 65.0 |
| pass INT % | 2.80 | 2.3 |
| run ypc | 7.2 | 4.26 |
| run stuffs | 12.3% | 18.0% |
| run p90 | 10.5 | 10.0 |
| run 4-6 band | 3.4% | 17.0% |

⚠️ **THE PASS IS ESSENTIALLY LANDED AND THE RUN IS NOW OFFENCE-DOMINANT.** Every change in this
section made the offence better, because every one of them fixed something the offence was doing
wrong. The defence has had one structural fix (the four-man front in gaps) against the offence's
four. **The next work is on the defensive side, not more offence.**

### ⚠️ A DOUBLE TEAM IS NOT A VICE, AND `armsOn` HAD ITS OWN REACH

Two more from the viewer (owner, 2026-09-19): *"some d lineman still seem tentative, some dont
seem to move at all on some plays"* and *"the visualization is still not showing defenders
actually getting 'hands on them' for multiple ticks."*

**1. The frozen linemen were the doubled ones.** Of the linemen who travelled under a yard in a
whole play, **99% were being double teamed** (against 18% of the ones who moved) — and **42.7% of
doubles were SANDWICHES**, one blocker each side pressing inward, two normal forces straight at
each other, cancelling. That pins a man rather than moving him. The helper now has to arrive on
the **same side** as the man already on him, shoulder to shoulder, so the two drive him one way.
Frozen linemen **5.0% → 0.0%**, path length p50 3.05 → 3.62.

⚠️ **AND THAT ALL BUT TURNS THE DOUBLE TEAM OFF, WHICH IS HONEST RATHER THAN DISAPPOINTING.**
Doubles fell from 1,137 instances to 13, because the seal rule puts the spare on the BACKSIDE and
there is rarely a man he can help on from the correct side. He climbs instead — `RunBlock.target`
sends an unengaged blocker to `unclaimedThreat`, which is the second level — and that is the other
real job for a spare. A play-side combo still needs the pairing to hand two ADJACENT blockers one
man on purpose.

**2. `armsOn` AND `reachBetween` WERE TWO DEFINITIONS OF ONE DISTANCE.** `armsOn` used
`2 * BODY_RADIUS + HIS OWN arms` (1.38 at neutral) while `reachBetween` counts BOTH men's (up to
1.76), so an engaged pair sitting at ~1.5 was **inside contact range and outside hands range at
the same time** — living permanently in the band between them.

| | before | after |
|---|---|---|
| share of a lineman's play with hands on him | **14%** | **34%** |
| longest unbroken hands-on stretch | **1 slice** | **3** (p90 6, max 12) |
| hands on at 1.25s / 1.50s | — | 93% / 91% |

⚠️ **This is also the mechanism behind §44's assignment-versus-contact gap** — the 64.6% of
tackles for loss made by an "engaged" man with nobody's hands on him. Those two radii are where
that gap came from.

### Where both phases stand now

| | now | real / target |
|---|---|---|
| pass sack / pressure / completion / INT | 8.36 / 30.4 / 64.9 / 2.80 | 7.0 / 35 / 65 / 2.3 |
| run ypc | **7.7** | 4.26 |
| run stuffs | 9.4% | 18.0% |
| run p90 | 11.0 | 10.0 |
| run 4-6 band | 4.0% | 17.0% |

⚠️ **THE PASS IS LANDED AND THE RUN IS BADLY OFFENCE-DOMINANT.** Every fix in §52 and here made
the offence better, because every one corrected something the offence was doing wrong — the
defence has had one structural fix against the offence's six. ⚠️ **Do not answer this with more
offence.** The defensive side now needs the same treatment: the shifted front (built, §51,
unwired), a play-side combo's counter, and whatever a defensive lineman is supposed to do when two
men have hold of him.

## 53. THE FRONT GOES ON THE SNAP, AND THE REACTION IS THE BALL

Owner, 2026-09-19: *"let's work on the defense then. seems like they need to be better at
attacking and penetrating the line"*, then the ruling that settled it: *"the line shouldnt have a
reaction delay, their goal is to penetrate the backfield on every play, they just shouldnt
immediately know where the ball is going, that knowledge is the reaction delay."*

### 1. One number was doing two opposite jobs, and had both backwards

`SIMPLE_REACTION_SHARE` (0.5) delayed a down lineman's **movement**, while `FillGap.target`
handed a free lineman **`carrier.x`** on the very first slice. So he was slow off the ball and
omniscient once he moved — the exact inversion of football. Split in two:

* **`FRONT_GETOFF_SHARE = 0.0`** — the snap is the cue and the intent was fixed before it, so
  there is no diagnosis to wait for. (`SIMPLE_REACTION_SHARE` stays for the second level, where
  diagnosing run-or-pass from flow genuinely is a choice reaction.)
* **`frontHasReadTheBall(a, field)`** — finding the ball IS the choice reaction, so it gets the
  FULL `reactionOf(instinct)`. Before the read he attacks a fixed spot `PENETRATION_DEPTH` into
  the backfield in his own lane; `desire()` returns `'gap'` and cannot reach for the carrier.

⚠️ The pre-read target is also what makes him drive. `carrier.x` **retreats toward the line** as
the back approaches it, so the closer the ball got the less the front pushed; a fixed backfield
spot is far enough away that the braking law never engages.

| | before | after |
|---|---|---|
| p50 carry | 1.7 | **2.4** (3.0) |
| 4–6 yard band | 4.9% | **7.0%** (17%) |
| front's share of tackles | — | **30%**, the most of any unit |
| penetration (deepest point) | −0.80 | −1.08 |

Stuffs slipped 9.4% → 8.1%. ypc is unchanged, for the reason in §53.3.

### 2. Two things measured and reverted — do not retry them blind

**Tightening `LINE_DEPTH` to `2*BODY_RADIUS + BALL_LENGTH` (1.306).** The motivating argument was
"nobody stands at the snap with his arms out, so the neutral zone is two bodies and a ball" — and
it is wrong, because `x` is a man's **centre** and a lineman in a stance has his head half a yard
in front of his centre. A realistic helmet-to-helmet yard of air IS ~2 yards centre to centre.
Measured, the run barely notices (tackled-carry ypc 4.38 → 4.22, breakaways 6.8% → 6.6%) while
the **pass moves a long way wrong**: sacks 8.36% → **10.71%** against a 7.0 target, pressure
30.4% → **47.8%** against 35. One alignment serves both phases and is priced against both.

**`arrive() → False` on the pursuit objectives.** "You run through a tackle, you do not
decelerate to arrive at one" is a true sentence and it buys **nothing**: ypc 8.23/9.18 →
8.56/9.02, inside noise. The safety's apparent brake (speed 4.91 → 3.08 exactly as the carrier
arrives) is **not the clamp** — it is him reversing direction after being beaten, visible in his
x: 12.0 → 9.8 → 11.9 → 21.2. Reverted rather than ship inert complexity into a hot path where
turning this clamp off has a known-catastrophic history (completions 62.4 → 42.3).

### 3. ⚠️ THE RUN GAME IS ALREADY RIGHT, AND ONE ARTIFACT IS EATING THE HEADLINE

Splitting carries by whether anybody tackled the runner:

* **tackled carries: ypc 4.38** against a real 4.26, **p90 9.1** against 10.
* **6.8% of carries end with NOBODY having tackled him**, at a mean of **exactly 75 yards** —
  the harness always spots the ball 75 out, so every escape is a length-of-field touchdown.

That 6.8% is worth **~5.0 of the 8.6 ypc**, and **67–71% of all rushing yards come from runs over
15**. So the ypc gap is not the line and not the distribution; it is a single tail.

⚠️ **It is not a pursuit-angle failure either.** On those plays a defender got within **1.43
yards (p50)** of the runner — and within contact reach at a tick boundary on **48%** of them —
and did not bring him down. Normal carries close to 0.57. The remaining defensive gap is the
**tackle contest at close range**, which is also where the stuffs deficit lives (8.1% vs 18%).
That is §46's unfinished business, reached from a new direction.

### 4. The hands-on report was a stale artifact, not a bug

Owner, 2026-09-19: *"the visualization is still not showing defenders actually getting 'hands on
them' for multiple ticks."* The `reachBetween` fix for exactly this had already landed; the
published viewer predated it. Measured after: contact holds **2.20 ticks against 2.53 of
engagement (87%)**, 1.69 on/off flips per lineman, **1.9%** never get hands on anybody and
**0.5%** move less than a yard all play. Rebuild the viewer before trusting a look at it.
