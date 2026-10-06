# Quarterback-on-a-dropback rule inventory

Worktree: `/Users/andrew/Projects/floosball-engine/floosball`. Files: `field_state.py` (FS), `initiative.py` (INIT). I also used `docs/ENGINE_BUILD_PLAN.md` (around lines 1150-1240) and `initiative_resolver.py`. I edited nothing.

## How the code is built (read this first)

There are two decision-makers, and they run on different clocks and see different worlds.

- **The QB's own objective, `FS.Passer`.** It re-decides on the actor's reaction cadence (`sinceDecision >= a.reaction`, FS:14831). It is handed his **Picture**: perceived, stale, and limited by his field of view. `Passer.target` calls `desire(commit=True)`, so this path can commit him to a scramble by itself. It also runs pocket moves.
- **The resolver loop, `INIT.resolve`** (INIT:1001-1299). It runs every physics step (0.0625 s = 0.75/12). It reads the **true field**. It owns the reads, the throw, the throwaway, the timed release, the scramble decisions and the tuck. It asks the objective for its "want" through `_passerWant` → `desire(commit=True)`, against the true field.

**Live defaults that change which code runs:**

| Default | Effect |
|---|---|
| `PHYSICAL_SACKS` on | Sacks are tackles. The old sack roll is dead. |
| `THROW_MOTION` on | A throw takes 0.30 s to get off. |
| `THROW_BY_VALUE` off | Every throw decision goes through the **window-bar** branch. The value branch is dead. |

---

## A. Snap and formation depth

**`PASS_FROM_THE_GUN` = True; `DROPBACK_FORMATIONS` = ('shotgun', 'pistol')** — FS:12713-12714
- **Does:** a dropback with no named formation lines up in shotgun (FS:14629). The `realroster_check` harness draws gun or pistol.
- **Why:** 2026-09-29. BDB 2023 has the median passer 4.5 yd deep at the snap. Ours was at 1.5 on half of dropbacks, and on every light-game pass (they fell back to the pro set).
- **Basis:** NFL tracking for the depth. The comment adds a design reason: there is no play action yet.
- **Interacts with:** `GUN_TAKES_A_DROP`, `QB_DROP_TIMED`, and the `caught` depth used in `offenseJob`.

**`GUN_QB_DEPTH` = 5.0; `PISTOL_QB_DEPTH` = 4.0** — FS:9396-9398. Under centre, `OFFENSE_ALIGNMENT['qb']` = -1.5 (FS:11818).
- **Does:** sets where he takes the snap.
- **Why:** 2026-09-23. The owner wanted multiple formations, including shotgun.
- **Basis:** a design value. It is not the NFL's 4.5-4.6 cited elsewhere in the same file.
- **No snap flight is modeled.** `align` ends with `giveBall('qb')`, so he holds the ball at t=0.
- **Interacts with:** `offenseJob` ('qb'), which computes `caught = los - a.x`.

**`UNDER_CENTRE_SNAP_DEPTH` = 1.4** — FS:1693
- **Does:** used only by `QB_DROP_TIMED` (off).
- **Basis:** NFL tracking. The engine actually aligns under centre at 1.5.

**The offense job for 'qb'** — FS:~13838-13866
- **Does:** on a pass he gets `Passer(depth=..., dropPace=...)`. `Dropback` (FS:697) is used only on runs: retreat-only, no decisions.

**`SCREEN_QB_DRIFT` = 3.0** — FS:12319, used FS:13846
- **Does:** on a running-back screen, adds 3 yd to the drop depth.
- **Why:** 2026-09-28. He stood 4 yd behind the catch, the released rush arrived at the catch with the ball, and he threw to the back on 30% of calls.
- **Basis:** fixes an outcome.

## B. The drop

**`GUN_TAKES_A_DROP` = True; `GUN_DROP_STEP_YARDS` = 1.0** — FS:1678-1679, used FS:13848-13857
- **Does:** depth = max(called drop, caught + 1.0). From the gun at 5.0 that makes calls 3 and 5 both 6.0, call 7 = 7, call 9 = 9. Pistol: max(D, 5.0). Under centre: unchanged.
- **Why:** 2026-09-29, BDB 2023. A quick call (3) used to walk him **forward** from the gun, and a 5 left him where he caught it. The NFL's quick throws leave from 6.2 yd (caught at 4.6).
- **Basis:** NFL tracking. The 1 yd is the "two steps a rung" spacing of the call ladder.
- **Interacts with:** `_set`, which counts him set within 0.5 yd of depth. On a quick call from the gun he therefore moves only 0.5 yd and sets at about 0.3 s (build plan's figure). This is what starts the read clock early (section C).
- **Overridden** by `QB_DROP_TIMED` when that is on.

**Drop depth from the play call** — `initiative_resolver._dropbackDepth`, line 371
- **Does:** maps `QbDropback` steps {0, 2, 4, 6} to yards {3, 5, 7, 9}. Default 5.
- **Basis:** design.

**Drop pace (default)** — `Passer.target` returns `(los - depth, a.y)` while `a.x > want + 0.15` (FS:694-695); `pace()` returns None.
- **Does:** he sprints to the spot and brakes onto it ("as fast as he can"). It is retreat-only: the target is never in front of him unless a pocket move set one.
- **Build plan's measured gap:** the sim sits at 6.0 yd at 0.5 s and flat. The NFL retreats steadily: 4.6 at the snap, 5.5 at 1.0 s, 6.6 at 1.5 s, 7.6 at 2.0 s, then sets at a median 2.1 s and 7.7 yd. 17% of sim throws come before 1.5 s, against 30 of 4,741 in the NFL.

**`QB_DROP_TIMED` = False; `UNDER_CENTRE_DROP_PACE` = 3.0; `GUN_DROP_PACE` = 1.9** — FS:1690-1692, used FS:559-563 and 13859-13865
- **Does:** a drop takes the same time from the gun as from under centre: seconds = (D − 1.4)/3.0. From the gun he backs away from the catch at 1.9 yd/s for that time, and `Passer.pace` paces him until he is set. This **replaces** the `GUN_TAKES_A_DROP` depth.
- **Why:** 2026-10-05, owner "try 1 and 2". It reproduces the NFL depth curve.
- **Basis:** NFL tracking. The paces are the measured median drop speeds.
- **Discrepancy:** the comment's resulting depths (5.6/6.9/8.1/9.4) assume a 4.6 yd catch. The engine catches at 5.0, so it would give about 6.0/7.3/8.5/9.8.
- **Why it is off:** sacks went to 19.6% and pressure to 50%. "His decisions run on a clock from his SET." See section C.

## C. The set and every clock

**`Passer._set`** — FS:479-480
- **Definition:** `pocketSpot is not None or a.x <= los - depth + 0.5`.
- **Once true, stays true** after any pocket move, because `pocketSpot` is never cleared.
- **What it gates:**
  - (a) the resolver's `setAt`;
  - (b) `Passer.target`: before the set his want is forced to 'hold', so there is no escape commit and no pocket move;
  - (c) `Passer.facing`: hips follow his feet until set, then square to his read (which also caps his speed, through `FACING_ONLY_WHEN_HELD`, FS:4235);
  - (d) `Passer.pace` under the timed drop;
  - (e) `intent`.
- **Basis:** design.

**`setAt` / `held`** — INIT:1121-1125
- **Does:** `setAt` is the first step at which `_set` is true. `held = now − setAt` is written into `Passer.held` every step.
- **Before the set, the resolver does nothing but:**
  - run the physics;
  - detect arrivals;
  - check whether he is wrapped;
  - service a pending timed hold (impossible before the first read);
  - run the scramble branch (unreachable, since scrambling can only be committed after the set).
- So: **no read, no throw, no throwaway, no escape, no pocket move, and no eyes on a receiver** (`eyes` stays None, so the defense's `readsTheEyes` has nothing to read). The only way a dropback can end before the set is a physical sack.

**Decisions that run on the set clock.** This is the list the `QB_DROP_TIMED` experiment broke.

1. **Every read checkpoint.** `readCheckpoint = floor((held − waited)/readSecs)` (INIT:1192). The first read lands at held = 1 × readSecs. It decides who gets the ball, sets `eyes`/`shownEyes` (look-off), the throw, and the window-branch throwaway. Comment: "deciding at the set point had him letting it go about a second early — sacks fell 12.5% → 1.8% and pressure 51% → 24%" (2026-09-22, fb57e83). Chosen against outcome rates.
2. **Patience.** `forced = pressuredNow or readCheckpoint >= _patience` (INIT:1219). With 3 reads he is forced at held ≈ 3 × readSecs + waited. The end-of-patience throwaway is at readCheckpoint ≥ patience + 1 (INIT:1247), and only fires if he has no candidate at all.
3. **`PASSER_AWAY_MIN_HELD` = 1.20** (FS:405, used FS:618). No 'away' (throwaway want) until held ≥ 1.2. Without it he would panic into a throwaway on the first beat. Added 2026-09-09 (8a321ed). Design.
4. **The `pressuredNow` refresh.** It is recomputed from `pocketRead` only at read checkpoints (INIT:1195-1196), so this cadence is also on the set clock. Between checkpoints it can only be latched True by an arrival.
5. **The read-wait accrual.** The `waited` term only advances once the next checkpoint is due (`nxt >= 1`).

**Clocks that run off something other than the set.**

| Clock | Source | Gates |
|---|---|---|
| Play clock (snap) | `field.clock` | Route stems and breaks (`RunRoute.brokeOn`, `readyAt`); the timed-release time; `READ_WAIT_MAX`, whose timer starts on first ask (`_readWaitStart.setdefault`); `ARRIVAL_WINDOW_SECONDS` 0.75 (`_PerWindow`: a rusher's arrival re-arms each 0.75 s window of play clock); `scrambleAt`. |
| QB reaction cadence | `a.reaction` | How often `Passer.target` re-decides: escape commit, pocket move, scramble direction and the `chased` flag. Also `slideNow`'s time-to-hit threshold and the `STEP_UP_AND_RUN` lane-look cadence (off). |
| `readSecs = READ_SECONDS × reactionOf(instinct)/reactionOf(80)` | `READ_SECONDS` = 0.75 (INIT:43, 2026-09-22) | Length of one read: about 1.04 s at instinct 60, 0.75 at 80, 0.61 at 90, 0.46 at 100. 0.75 was the old round length, kept as the neutral value. Design. Also sets the scramble decision beat (below). |
| Scramble clock | `beat = floor((now − scrambleAt)/readSecs)` | First on-the-move decision one read after leaving the pocket (INIT:1159-1166). `SCRAMBLE_PATIENCE` is measured from `scrambleAt`. |
| Timed release | `_onTimeRelease` = clock + arrive − flight | `arrive = max(receiver readyAt − now, motion + flight)`. `readyAt` = his break (or a ghost projection to it) + the receiver's `reactionOf(instinct)`. The release is re-timed every step while held (INIT:1121-1127). The throw motion starts at release − 0.30 s. |
| Throw motion | `THROW_MOTION_SECONDS` = 0.30 | Field runs with the ball in his hand. `windup` is True until the last 0.10 s. |
| Defensive eye-reading | `shownSince` + defender reaction | When a safety or zone defender can break on his stare (FS:4893). |
| Receiver scramble drill | max(when he is looking, `scrambleAt`) + receiver reaction | When receivers switch to the drill (FS:757). |

**Finding: the QB's `reaction` is never his own.** `Actor.reaction` is set once, in `addActor` (FS:13986), from the attrs dict. `PlayState` aligns with receiver attrs only, then writes the QB's attributes (instinct included) with `setattr` (INIT:~370). `reaction` is not recomputed. So on the initiative pass path **every QB's reaction is reactionOf(80) = 0.325 s**. That is the cadence of his escape, pocket-move and slide decisions. His read speed does use his real instinct, because `readSecondsFor` reads the `st.qb` dict.

**What the timed-drop experiment changed, per the build plan.** Under the default the set comes about 0.3 s after the snap on a 3/5 call from the gun. Under `QB_DROP_TIMED` it comes about 1.5-2 s after.

- **First read:** moves from about 1.05 s to about 2.3-2.75 s.
- **Throwaway:** impossible before about 3.2 s (set + 1.2).
- **Forced throw (3 reads):** about 4.25 s.
- **Escape and pocket moves:** impossible during the whole retreat (want forced to 'hold').
- **Eyes:** none during the drop.
- **Meanwhile on the play clock:** routes break, timed receivers' windows pass (so the release becomes "throw now" when he finally reads), and rushers arrive.
- **The build plan's conclusion:** "The NFL passer reads during his drop and is ready as he hits his set."

## D. Perceiving pressure

**`pocketRead` / `pocketThreat` / `_pocketClosest`** — FS:6321-6380
- **Does:** time-to-pressure = gap / closing for the soonest-arriving `RushPasser`.
  - Blocked rushers are included. Owner, 2026-09-22: a pocket caved in by a driven-back blocker used to feel clean.
  - Closing is **relative** velocity, net of the QB's own movement. Before that, throwaways came from rushers held at a median 2.3 yd, read as closing at 3.2 yd/s.
  - A rusher closing at ≤ 0.2 yd/s is ignored.
- **Added:** 2026-09-05 (374478a).
- **Basis:** design, corrected against throwaway and sack symptoms.

**`POCKET_PANIC_SECONDS` = 0.9; `POCKET_BLIND_SECONDS` = 0.8** — FS:6317-6318
- **Does:** at each read checkpoint, `pressuredNow = felt <= 0.9`. `felt` is `pocketRead` with Gaussian noise whose sd is 0.8 × (1 − vision skill).
- **`pressuredNow` gates:**
  - forced throws (window branch);
  - suspension of `READ_WAITS_FOR_BREAK`;
  - the throw-quality duress penalty (`onTargetChance(pressured=...)`).
- **Basis:** design (2026-09-05).
- **This is the only place `POCKET_BLIND_SECONDS` noise applies.** `Passer.desire` calls `pocketRead` with no rng, so its vision error comes only from the Picture (field of view, read error).

**Arrival latch, `ARRIVAL_YARDS` = 1.536 / `DISRUPT_YARDS` = 2.899** — INIT:138, 145; `_fieldRush` INIT:1604
- **Does:** an **unengaged** rusher whose swept path (`closestApproach`) comes within 1.536 yd "arrives". Under physical sacks that sets `pressuredNow = True` and `pressures += 1`, once per rusher per 0.75 s window. Coming within 2.899 yd (engaged or not) sets only the `pressured` stat.
- **Basis:** fitted to sack and pressure rates in the pre-physical era. The comments describe re-derivations at different sampling rates.
- **Interacts with:** `PASS_BLOCK_TUG_OF_WAR` (pairs rarely release, so arrivals are rarer).

**`_pressureFromTheEdge`** — INIT:1446. Used only by `STEP_UP_AND_RUN` (off).

**`sawItComing`** — FS:8652
- **Does:** checks whether the rusher is inside his look-direction half-angle (62° at vision 60, 105° at vision 100). Used by the pocket move and the strip-sack's "blind" doubling (the strip-sack test itself computes blind side from look direction).

## E. His want: `Passer.desire` (FS:576-618)

Added 2026-09-09 (8a321ed), "the quarterback gets a want".

**Inputs:** felt time-to-pressure (`pocketRead`, no noise) on whatever field he is handed. That is the Picture via `target`, and the true field via `_passerWant`.

**Ladder:**

1. Already scrambling → 'escape'.
2. Nothing coming → 'hold'.
3. **`PASSER_PANIC_SECONDS` 1.10 ± `PASSER_POISE_SECONDS` 0.55.** bar = 1.10 − 0.55 × (2 × poise skill − 1), so 1.65 s at poise 60 down to 0.55 s at poise 100. felt > bar → 'hold'. Design.
4. **Escape.** Taken if (agility − 60)/40 + `PASSER_ESCAPE_NERVE` 0.30 × (flair − 0.5) ≥ `PASSER_ESCAPE_AGILITY` 0.55; at neutral flair that means agility ≥ 82. With `commit`, it sets `scrambling` and `scrambleAt`. Design.
5. **'stand' band.** felt > bar × (1 − `recklessOf`) → 'stand' (keep hoping something opens). Below that → 'away' if held ≥ 1.2, otherwise 'stand'.
   - **Why:** 2026-09-24, owner "attributes deciding throwaway or holding too long". He used to throw it away the instant the pocket said act, so throwaways ran 3:1 over sacks.
   - Discipline alone is used, because over league QBs discipline and flair correlate +0.86.
   - **Exists to limit** the `PASSER_AWAY` throwaway flood.

**`recklessOf` = 1 − discipline skill; `flairOf` = mean of creativity and xFactor, scaled** — FS:7738-7752. Shared helpers.

**Finding: 'stand' has no consumer on the live path.** It is only distinguished in the value branch (INIT:1288, `if _want == 'stand': continue`), which is dead with `THROW_BY_VALUE` off. In the live window branch 'stand' behaves exactly like 'hold'. Under pressure, `forced` comes from `pressuredNow`, not from the want.

**`_passerWant` call sites (INIT:1690):**
- every step while waiting on a timed hold (INIT:1099);
- at each read checkpoint (INIT:1234).

Both pass `commit=True`. Separately, `Passer.target` commits on the QB's reaction cadence using his Picture. **Escape can therefore be committed between read checkpoints by the objective.** A throwaway can only be executed by the resolver.

## F. Pocket movement

**`POCKET_MOVES` = on (env `FLOOS_POCKET_MOVES`); `POCKET_FEEL_SECONDS` 1.6; `POCKET_STEP` 1.5; `POCKET_FLOOR` 4.0; `POCKET_EDGE_WIDTH` 1.5** — FS:414-418, `_pocketMove` FS:482-509, used in `target` FS:687-692
- **Does:** while set and wanting 'hold' or 'stand', he moves when the soonest threat is ≤ 1.6 s away and he either saw it (`sawItComing`) or it is within `SIGHT_NEAR` 3.2 yd.
  - A rusher at least 1.5 yd wide and level or deeper (d.x − a.x ≤ 1.0) is an edge rush: he steps **up** one step, never closer than 4.0 yd to the line, drifting 0.45 yd away.
  - Otherwise he **slides** one step sideways, away from the rusher.
  - One move at a time (he must be within 0.3 yd of the last spot). Sidelines are clamped at 3 yd.
- **Why:** 2026-10-01 (a781cb2), when sacks became tackles. Pressured dropbacks ended in sacks 44% of the time against the NFL's 18%, and 42% of edge pressure arrived from behind him. "The old sack roll's 72% escape had been standing in for this."
- **Compensates for:** the side effect of `PHYSICAL_SACKS`.
- **Basis:** outcome-driven. The step size is a design choice.
- **Measured (build plan):** after the set he slides 1.2 yd sideways (2.4 under pressure), against the NFL's 0.2 (0.4).

**`POCKET_STEP_IS_A_BODY` = False** — FS:1697
- **Does:** step = 2 × `BODY_RADIUS` instead of 1.5.
- **Why:** 2026-10-05. It gives NFL-like footwork (sideways 0.6, pressured 1.9).
- **Why it is off:** sacks went 5.7% → 9.1%. "The big slides were hiding the free last yard." So `POCKET_STEP` = 1.5 is currently **compensating for the defect that a rusher gets the last yard on the passer for free.**

## G. The read, the progression, and when he throws

**Order and patience** — `_progression` INIT:2136; `_patience` INIT:2124 (2026-09-25); resolver INIT:367
- **Does:** reads in authored order. Unnamed receivers (the back) come last. On a sideline call, routes that break outside come first. Patience = progression length, else 3.
- **Why the checkdown is not an extra beat:** counting the back as a read tripled sacks on four-man rushes (33 → 105 of 1,200).

**`_read`** — INIT:2266
- **Does:** one receiver per beat. The answer is `_seenOpenness`: the real window plus N(0, `READ_BLINDNESS` 45 × (1 − vision skill)) (INIT:1825). It is stored in `looks` and sets `eyes`/`shownEyes`.
- **`DEFAULT_THROW_BAR` (46.572)** is assigned to a local `bar` in `_read` and never used. Dead.

**`_fieldOpenness`** — INIT:1902
- **Does:** the openness of the **window where the ball would arrive**. It uses `_timedCatch` (motion included) and `_closestBy`, which ghost-runs each defender: he carries on for his reaction, a man-coverage defender follows his man (`_manGoal`), then he runs at the spot.
- **Why:** before this, 144 of 170 interceptions were the safety, and the read had correlation +0.014 with separation at arrival.
- **Basis:** design, corrected against interception symptoms.

**`READ_WAITS_FOR_BREAK` = True; `READ_WAIT_MAX` = 1.0** — INIT:2204-2205, 1186-1191, `_hasShownRoute` INIT:2240
- **Does:** while the man he is about to read has not reached his break, the read clock stops (`waited` accrues), for at most 1.0 s per receiver on the play clock. Routes read in flight count as shown from the snap; a screen back counts as shown once released.
- **Suspended while `pressuredNow`.**
- **Why:** 2026-09-27, play 1005. "On a quick drop he set almost at once, so his first read landed at 0.81 s on a stick route 2.5 yd off the ball."
- **Compensates for:** the set coming too early relative to the routes (`GUN_TAKES_A_DROP` + sprint drop + read-from-set).
- **Basis:** design.

**`_lookOff`, `QB_LOOKOFF_MAX` = 0.5** — INIT:2208; FS:4537
- **Does:** on a share of reads (0.5 × skill, from instinct and vision) his eyes show the receiver furthest across from his real read. Defenders read the shown eyes through `readsTheEyes`, gated by `QB_EYES_READ` (True).
- **Why:** 2026-09-27. Design, explicitly "no measurement behind it".

**The window bar (live branch)** — `_windowHeTakes` INIT:1991
- **Does:** bar = `WINDOW_AT_NEUTRAL` 34 ± `WINDOW_DISCIPLINE_SWING` 8, by discipline (26-42). A fixture's `throwBar` overrides it.
- **Basis:** swept against the throwaway rate (the comment at INIT:1849-1852 says so). Replaced the unreachable `DEFAULT_THROW_BAR` (1.1% of reads cleared it).

**Window-branch decision at each read** — INIT:1217-1249
- 'away' with the read below the bar → fall back to the best look so far (`_bestLookSoFar`, including the outlet) → otherwise **throwaway**. This is the measured fix where 155 of 160 throwaways came first with an open back underneath (2026-09-25).
- 'escape' with the read below the bar → skip the beat (the scramble takes over).
- Below the bar and forced → best look so far.
- Throw if seen ≥ bar or forced. If the receiver is on a timed route whose release is in the future, `hold` it.
- readCheckpoint ≥ patience + 1 with no candidate → throwaway.

**`_bestLookSoFar`** — INIT:2157
- **Does:** chooses on remembered impressions of the reads made so far, not on fresh looks (avoids the winner's curse). The checkdown/outlet (`checkRelease`) is always a candidate.
- **Why:** 63% of forced throws went to someone other than the most open man (2026-09-25).

**Value branch (dead)** — `THROW_BY_VALUE` = False (INIT:1863)
- Also dead with it: `THROW_OUTCOMES`, `TURNOVER_YARDS` 47, `THROW_HOLD_VALUE` 6.4, `THROW_HOLD_POINTS` 1.22, `THROW_WINDOW_PRIOR`, `THROW_VALUE_IN_POINTS`, `_throwValue`, `_worthThrowing`, `expectedPoints`, and the 'stand' branch.
- **Why off:** 2026-09-26. Maximising yards threw deep on nearly every snap. It was re-tried in points on 2026-09-27, but the flag is still off.
- The value scores are also used in `_bestLookSoFar` and `_scrambleDecision` only when not by-window, so they are inert there too.

## H. Timing-route release and the throwing motion

**`_onTimeRelease`** — INIT:1528
- **Does:** for a `RunRoute` receiver, releases at clock + arrive − flight, so the ball lands as he turns (`RunRoute.readyAt`, FS:1131: break + receiver reaction).
- **Why:** before it existed, 18% of timing throws landed before the receiver could have seen them.
- **The hold loop** (INIT:1093-1130):
  - re-times the release every step (a slowed receiver's turn slid 0.34 s);
  - asks `_passerWant` every step;
  - 'escape' → abandon the hold;
  - 'away' → an open outlet gets a dump-off, otherwise throwaway. "He does not let the held ball go early" (owner, 2026-09-23).
- **Interacts with:** the play clock. If the set is late, the release is already past and he throws immediately.

**`_timedCatch` and `LEAD_SOLVE_PASSES` 8 / `LEAD_SOLVE_YARDS` 0.1** — INIT:1547-1601
- **Does:** solves the catch point and flight together, including a `motion` term so the read judges the window at arrival.
- **Why:** without the motion term the window was judged as if the ball left now, and completions rose 64.4 → 69.6.
- **Compensates for:** `THROW_MOTION`.

**`THROW_MOTION` = on, `THROW_MOTION_SECONDS` = 0.30** — INIT:2319-2320, `_throwingMotion` INIT:2323
- **Does:** after the decision the field runs 0.30 s with the ball in his hand. A timed throw starts its motion 0.30 s before release (INIT:1125).
  - Under physical sacks the pocket contest runs until the last `QB_ARM_FORWARD_SECONDS` 0.10.
  - If he is wrapped during the motion, the throw is `forced` and under duress.
- **Why:** 2026-09-30 (d2fd468). 9.4% of throws went out with an unblocked rusher arriving within 0.3 s, and nobody was ever hit mid-throw.
- **Basis:** design duration.

**`QB_WINDUP_SECONDS` 0.35 / `QB_WINDUP_SECURITY` 0.35 / `QB_ARM_FORWARD_SECONDS` 0.10** — FS:8755-8757
- **`QB_WINDUP_SECURITY` (live):** a one-handed hold during the windup keeps 35% of ball security in `stripOnSack` and `fumbleHazard`.
- **`QB_ARM_FORWARD_SECONDS` (live):** is the cut-off in `_throwingMotion`.
- **`QB_WINDUP_SECONDS` (dead):** used only in the non-physical branch of `resolve`, which also requires `not THROW_MOTION` (INIT:1072-1076).
- **Basis:** designed constants (2026-09-30).

## I. Throwaways (all paths)

1. Window branch: want 'away' (held ≥ 1.2), no outlet or best look clears the bar (INIT:1243).
2. Hold loop: want 'away', no open outlet (INIT:1117).
3. Patience + 1 with no candidate (INIT:1247).
4. Scramble patience expires and the window rule is in force (INIT:1366-1370). With `_byWindow` true he never takes the forced on-the-run throw that branch offers, so it is always a throwaway.
5. The loop runs out at `maxSeconds` 30 (a runaway guard).

`PASSER_AWAY_MIN_HELD` gates paths 1-2. Paths 3-4 are not gated by it.

## J. Sacks and pressure on the QB (physical)

**`PHYSICAL_SACKS` = on (env)** — INIT:1719; `_pocketContest`, `_qbWrapped`, `_finishSack` INIT:1722-1771
- **Does:** the QB is a ball carrier in the pile (`contestCarrier`, `holdCarrier`). This runs every step from the snap, **including before the set**. While anyone is wrapping him he makes no decision at all (INIT:1087). Strip-sack happens on first contact (`stripOnSack`, `SACK_STRIP_K` 0.062, doubled from the blind side).
- **Why:** 2026-10-01. Under the old roll, 40% of sacks were a second rusher 0.2 s after an escape, and pressure-to-sack was 33% against the NFL's 18%.
- **Makes dead:** `_survivesPressure`, `ESCAPE_PIVOT` 80, `ESCAPE_AT_PIVOT` 0.719, `ESCAPE_SWING` 0.019, `ESCAPE_RUSHER_SWING` 0.005, `ESCAPE_FLOOR`/`CEILING`, `ESCAPE_SECOND_EFFORT` 0.276, `ESCAPE_SECONDS` / `busy()` (only set in `_survivesPressure`), and the arm-forward/windup branch in `resolve`.
- **Prior compensation chain (now inert):** `ESCAPE_*` was re-derived after the forced throw cut sacks 6.94% → 3.69%.

**`fumbleHazard`, passer does not tuck** — FS:8676-8681
- **Does:** a `Passer` who is not scrambling gets no tuck bonus.
- **Why:** strip-sacks ran 2 of 176 against about 6%. `SACK_STRIP_K` was re-anchored 0.11 → 0.062 once every first contact could strip (10.6% at 0.11).
- **Unclear:** the comment says the tuck returns "once he has tucked it to run". The condition actually restores it as soon as he is scrambling, while he is still a `Passer`.

**`PASSER_CONTACT_SLACK` = 1.05 / `_intoHisPasser`** — FS:6938, 15592, used FS:15474
- **Does:** a rusher whose blocker is pressed against the passer (within 1.05 body widths) is released from the block.
- **Why:** with bodies, a pair stalled against the passer and always ended in a throwaway, never a sack.
- **Interacts with:** QB depth and pocket movement. A QB who stops near his line triggers it more.

## K. Escape and scramble

**Commit:** `desire` 'escape' (section E). The direction is chosen in `Passer.target` (FS:620-686).
- **`scrambleSide`** is chosen once: away from the nearest unengaged defender, or toward more field when that man is dead ahead. Why: rechoosing each decision gave a median 1.8 yd/s dither.
- **`chased`:** felt ≤ `PASSER_PANIC_SECONDS` (no poise term) → run flat out; nothing coming → drift. It is deliberately not sticky.

**`SCRAMBLE_DRIFTS` True; `SCRAMBLE_DRIFT_SHARE` 0.65** — FS:436-437; `pace`, `arrive` FS:538-569
- **Does:** unchased, he moves at 0.65 × top speed. Chased, he runs through the point rather than braking onto it.
- **Why:** 2026-09-28, 443 BDB scrambles. Ours left the pocket at 7.6 yd/s (7.3 of it sideways), the NFL at 5.8. The run-through fix came first: he was braking to a 2.9 yd/s jog.
- **Basis:** NFL tracking.

**`SCRAMBLE_CLIMBS` True; `SCRAMBLE_STEP` 5.0; `SCRAMBLE_THROW_DEPTH` 3.0** — FS:435, 438, 4578
- **Does:** each decision he aims 5 yd ahead, as much toward the line as across, capped 3 yd behind the line while still a passer.
- **Why:** a pure lateral roll gained 0.8 yd after 2.4 s of running (`SCRAMBLE_CLIMBS`). Then the climb overshot: tucked at 2.1 yd deep against the NFL's 5.1, so the cap was added.
- **Compensation chain:** the cap limits the climb.

**`STEP_UP_AND_RUN` = False; `STEP_UP_LANE_DEGREES` 30** — INIT:44-45, 1150-1157 and 1140-1158
- **Does:** climb into the pocket, then run through a lane (`_pocketAheadClear`, `_laneThroughTheLine`, `_groundStraightUp`).
- **Why:** half of NFL scrambles are tucked inside the tackles.
- **Why off:** "built and not yet measured". Earlier iterations measured median −0.6 yd, 40% sacked, and 11 of 13 step-ups sacked.
- **Note:** the lane check (INIT:1145-1149) runs only if `steppingUp` is set, which only `STEP_UP_AND_RUN` does, so it is dead.

**`_scrambleDecision`** — INIT:1328, on the scramble beat clock
- **Does:** on each beat, in order:
  - throws to the best on-the-run-throwable man (`_throwableOnTheRun`: not behind the line, not more than `SCRAMBLE_ACROSS_YARDS` 5.0 back across his momentum) if he clears the bar;
  - tucks if outside the box and `_daylight` ≥ `_runBar`;
  - throws it away once the scramble patience has run out;
  - otherwise keeps going.
- **`SCRAMBLE_PATIENCE_MIN` 1.0 / `MAX` 3.0:** 1.0 s at discipline 100, 3.0 s at 60. Owner 2026-09-23. Design.
- **`SCRAMBLE_ACROSS_YARDS`:** owner, play 1012 (2026-09-24).

**Tuck gates**
- **`_outsideTheBox`:** outside the tackles' alignment plus a body radius. Owner rule: run only after leaving the pocket.
- **`_daylight` + `SCRAMBLE_DAYLIGHT_CONE` 0.7:** nearest defender in a cone of about 45° in front of him.
- **`TUCK_COUNTS_BLOCKED` True:** blocked men count as bodies. Why: at the tuck ours had 4.0 yd of room, the NFL 8.1 (BDB).
- **`_runBar`:** 10 − 5 × (0.6 × mobility + 0.4 × flair), using `SCRAMBLE_DAYLIGHT_MIN` 5 / `MAX` 10. Design.

**Receiver scramble drill** (`SCRAMBLE_DRILL_*`, `RunRoute._drillDue`)
- Triggered by `scrambleAt` plus the receiver's reaction, once he is looking.
- `SCRAMBLE_DRILL_MIN_DEPTH` 5.0 was added 2026-09-24 (owner).
- This is receiver behavior that depends on the QB's scramble clock.

## L. Tuck-and-run, sliding, protecting himself

**`_tuckAndRun`** — INIT:1504
- **Does:** `assignCarryObjectives('qb', plaster=True)` then `carryUntilDown`.

**`SCRAMBLE_BEHIND_THE_LINE_IS_A_SACK` = True** — INIT:1501
- **Does:** a tucked run that ends behind the line is relabeled a sack. Play unchanged.
- **Why:** owner, 2026-10-05, NFL scoring. Came alongside the tug-of-war, after which scrambles had fallen to about 0% (NFL 5%).

**`QB_SCRAMBLE_TO_EDGE` True** — FS:4579, used FS:14321
- **Does:** a tucked QB behind the line becomes a sweep-concept carrier toward the side with the most room.
- **Why:** NFL 2024 scrambles end out of bounds 35%, ours 1.6%. He was running up the middle into the rush.

**`QB_TUCK_TURNS_UP` True; `QB_TUCK_READS_GROUND` True** — FS:4572-4573
- **Does:** he turns upfield and does the open-field ground read (`_steerForGround`) right from the tuck.
- **History:**
  - Off on 2026-09-28: −1.1 vs 0.8 yd, caught from behind.
  - Back on the same day (owner, play 1049): mean 6.3 → 8.7 → 9.4 yd.
- **Compensation chain:** this **limits** `QB_SCRAMBLE_TO_EDGE`'s flat sideline run.

**`QB_DRIFT_SHARE` 0.9** — FS:4590, used FS:10464
- **Does:** among headings giving at least 90% of the best ground, he leans to the nearer sideline.
- **Why:** 2026-10-02, out of bounds 6% vs the NFL's 35%.
- **Compensation chain:** re-adds the sideline lean that the turn-up and ground-read rules removed. Comment: "Designed, not measured".

**`SCRAMBLE_KEEPS_PROTECTION` True** — FS:4571, used FS:14336
- **Does:** an engaged protector keeps his man after the tuck.
- **Why:** owner, Film Room 1139. The rush came free the moment he tucked it.

**`QB_PROTECTS_HIMSELF` True; `slideNow`** — FS:4580, 8332
- **Does:** past the line he slides when every forward heading meets an unblocked man within his reaction time (`STEER_BINS`). A heading that reaches the sideline first counts as open. `clockOutAim` is always on for him (`_clockMatters`). Off on a sneak (`qbCarriesTheRun`).
- **Why:** owner 2026-09-27, NFL out-of-bounds 35.2% vs ours 1.6%.
- **Trigger refined:** firing on the single line he was running made him slide on half his scrambles at +0.3 yd (scramble yards 4.0 → 1.0), so it now requires every way forward to be shut.
- **Interacts with:** the fixed 0.325 s QB reaction (section C).

**`STICKS_FIRST` True; `sticksFirst`** — FS:~8420
- **Does:** he reaches the first-down marker before sliding or stepping out, if he can.
- **Why:** owner, 2026-09-27.

## M. Protection rules that are explicitly coupled to the QB's position

These are protection rules, not QB rules, but each was set for where the QB stands.

| Rule | State | Coupling |
|---|---|---|
| `PASS_SET_RING` | True | Blockers set 4.5 yd (`POCKET_RING_YARDS`) from where the passer is (NFL 4.2-4.7). |
| `PASS_RING_ON_LAUNCH` | False | The ring centred on the launch point dragged the centre 4.5 yd deep. |
| `PASS_BLOCK_GIVES_GROUND_TO_THE_RING` | False | Off because the passer stops at his drop and the ring closes on him (sacks 5.7 → 10.3%). The build plan says this, `QB_DROP_TIMED`, the set clock and `POCKET_STEP_IS_A_BODY` "move together". |
| `PASS_BLOCK_ANCHORS` | True | An engaged blocker holds where he met his man. Fix for a centre backing up past his own QB. |
| `PASS_BLOCK_TUG_OF_WAR` | True | Changes arrival frequency, and therefore `pressuredNow`. |

---

## Compensation chains (rule B exists to correct rule A's side effect)

1. **Sprint drop → set at about 0.3 s → `READ_WAITS_FOR_BREAK` + `READ_WAIT_MAX`.** The early set had him reading before routes broke. The wait pauses the set clock rather than moving the set.
2. **Read clock from the set → (one read after the set) → `QB_DROP_TIMED` off.** Deciding at the set dropped sacks 12.5% → 1.8%, so the first read was delayed one read beyond the set. With a 2 s retreat that delay stacks on a late set (sacks 19.6%), so the realistic drop is off.
3. **`QB_DROP_TIMED` off ↔ `PASS_BLOCK_GIVES_GROUND_TO_THE_RING` off.** Blockers can't retreat because the QB doesn't keep going back, and the QB can't keep going back because his decisions start at the set.
4. **`PHYSICAL_SACKS` → `POCKET_MOVES` (1.5 yd steps) → `POCKET_STEP_IS_A_BODY` off.** Physical sacks gave 44% pressure-to-sack; big pocket slides stood in for the old 72% escape roll. NFL-size steps expose the free last yard (sacks 5.7 → 9.1%), so the 1.5 yd step stays as cover.
5. **The forced throw siphoned sacks (6.94 → 3.69%) → `ESCAPE_*` re-derived.** Now superseded by `PHYSICAL_SACKS`.
6. **Throwaways 3:1 over sacks → `PASSER_AWAY_MIN_HELD` plus the reckless 'stand' band.** In the live window branch 'stand' is indistinguishable from 'hold', so only the 1.2 s gate and the discipline band actually bite.
7. **`_patience`: the checkdown is not an extra beat.** Counting it tripled sacks. It is reachable instead through `_bestLookSoFar` and the outlet-always-visible rule.
8. **`THROW_MOTION` → the `_timedCatch` motion term.** The window has to be judged at arrival, or completions inflate (64.4 → 69.6).
9. **`_pocketClosest` changes.** Blocked rushers were included so a caved pocket is felt. Closing was made relative because counting blocked rushers had produced throwaways from held rushers.
10. **`WINDOW_AT_NEUTRAL` swept against throwaway rate → `THROW_BY_VALUE` built to replace it → off.** It threw deep on every snap, so the swept bar is still live.
11. **Scramble motion.** Run-through `arrive` (was a jog) → `SCRAMBLE_DRIFTS` (was too fast and too lateral) → `SCRAMBLE_CLIMBS` (lateral gained nothing) → `SCRAMBLE_THROW_DEPTH` cap (climbed too far) → `chased` made non-sticky (ran flat out with nobody near).
12. **After the tuck.** `QB_SCRAMBLE_TO_EDGE` (up the middle) → `QB_TUCK_TURNS_UP` and `QB_TUCK_READS_GROUND` (it ran flat to the sideline) → `QB_DRIFT_SHARE` (now too few out-of-bounds) → `slideNow` "all ways shut" (it slid too early) → `SCRAMBLE_KEEPS_PROTECTION` (the rush freed at the tuck).
13. **`TUCK_COUNTS_BLOCKED`** limits tucks into blocked bodies (room 4.0 vs NFL 8.1).
14. **Passer-doesn't-tuck** raised strips → `SACK_STRIP_K` re-anchored 0.11 → 0.062.
15. **`PASS_BLOCK_TUG_OF_WAR`** made scrambles vanish → `SCRAMBLE_BEHIND_THE_LINE_IS_A_SACK` (relabeling only).
16. **`_intoHisPasser` (`PASSER_CONTACT_SLACK`)** exists because bodies stalled pairs against a QB who stands still near his set point.

## Off flags still in code (QB-relevant)

| Flag | Why off |
|---|---|
| `QB_DROP_TIMED` (FS:1690) | The decision clock runs from the set; sacks 19.6%, pressure 50%. |
| `POCKET_STEP_IS_A_BODY` (FS:1697) | Big slides hide the free last yard; sacks 5.7 → 9.1%. |
| `STEP_UP_AND_RUN` (INIT:45) | Built, not measured. Earlier versions lost yards or were sacked 40% (11 of 13). |
| `THROW_BY_VALUE` (INIT:1863) | Yards-maximising passer threw deep every snap. Points version built but the flag is still off. |
| `PASS_BLOCK_GIVES_GROUND_TO_THE_RING` (FS:1668) | QB stops at his drop; sacks 10.3%. |
| `PASS_RING_ON_LAUNCH` (FS:~1603) | Centre bolted 4.5 yd deep. |
| `SWEEP_QB_OPENS` = 0.0 (FS:9407) | Run play only; measured worse. |

**Dead or inert under current defaults (not flags, but worth knowing):**
- `_survivesPressure` and all `ESCAPE_*`, `ESCAPE_SECONDS`/`busy` (because `PHYSICAL_SACKS` is on).
- `QB_WINDUP_SECONDS` and the arm-forward branch in `resolve` (needs both physical sacks and throw motion off).
- The value-branch constants (`THROW_OUTCOMES`, `TURNOVER_YARDS`, `THROW_HOLD_VALUE`/`POINTS`, `THROW_WINDOW_PRIOR`).
- The 'stand' outcome.
- The `DEFAULT_THROW_BAR` local in `_read`.
- The step-up lane check (needs `steppingUp`).

## Things I found unclear or inconsistent (reported, not fixed)

- **Fixed QB reaction:** on the initiative pass path every QB's `Actor.reaction` is 0.325 s, whatever his instinct. `addActor` sets it before his attributes are written.
- **Vision does not reach the want's pressure read:** `desire` uses `pocketRead` with no noise, so `POCKET_BLIND_SECONDS` never touches it. Its perception error comes only from the Picture, and only on the objective path; the resolver's `_passerWant` reads the true field.
- **Three different pressure thresholds feed related decisions:**
  - `POCKET_FEEL` 1.6 s (pocket move);
  - `PASSER_PANIC` 1.10 ± 0.55 (want; and, without the poise term, `chased`);
  - `POCKET_PANIC` 0.9 with noise (`pressuredNow`, forced throws).
- **Timed-drop depths:** the comment's numbers assume a 4.6 yd gun catch; the engine catches at 5.0.
- **Fumble tuck:** the `fumbleHazard` comment says the tuck returns after the tuck-and-run, but the code restores it as soon as he is scrambling.
- **'away' can pull him backward:** while wanting 'away', `Passer.target` skips the pocket move and returns the drop spot. A QB who had stepped up would retreat back to depth. In practice the resolver usually ends the play first, but the two can disagree for a step.
