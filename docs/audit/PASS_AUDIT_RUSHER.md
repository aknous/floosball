# Pass-rusher rule inventory: field_state.py + initiative.py (worktree `wip/tackle-as-collision`, HEAD c6c6c99)

This was a read-only pass: no files were edited and the only git commands were `git log -S` lookups. Line numbers are as of HEAD. "Grounding" says whether a rule rests on NFL tracking, was set to hit an outcome rate, or is a design choice. Where the code disagrees with its own comment, I say so.

---

## A. Who rushes, and what a rusher is made of (initiative.py, `PassPlay.__init__` ~l.344-436)

**A1. `RUSH_ORDER = ('dl1','dl4','dl2','dl3','dl5')`** (initiative.py:49)
- **Does:** gives the first two ratings the caller lists to the two outermost line slots, which are the ends.
- **Fixed:** ratings were handed out in `DEFENSE_LINE` order, which put both ends on the left. On real rosters (2026-09-25) the left tackle was beaten by 2.5 s on 24% of reps against 2-5% everywhere else. Introduced 2026-09-25 (commit 8f5db9d).
- **Compensates:** corrects an assignment-order bug. The comment adds that the back's protection side had been "quietly covering for it".
- **Grounding:** a design fix, measured against rep-loss rates.
- **Interacts with:** `PASS_RUSH_FRONT_GAPS` (dl1/dl4 are the D-gap ends) and `passProtection`.

**A2. Rush ratings reach the field: `rushRatings`, `a.power = a.speed = a.blocking = rating`** (initiative.py:349, 402)
- **Does:** one number, the caller's `rating` (the harness passes the player's `passRush`), becomes the rusher's `power`, `speed` and `blocking`.
- **Fixed, in two stages:**
  1. The front aligned at a default 80, so "sacks fell to 0.0% of dropbacks".
  2. `blocking` was never written. Over 5,400 contacts the rusher's hand-fighting term was 80.000 with sd 0.000. The pair's acceleration averaged −0.174, so the pocket expanded. Sacks did not move with rush rating (0.75 / 1.11 / 0.67% across terciles) and sat at 0.7% against a real 7.0%.
- **Compensates:** fixes plumbing on the defense side; the comment calls it the mirror of the same fix on the protection side.
- **Grounding:** plumbing, justified by the sack rate.
- **Side effects of one rating doing everything:**
  - Because `speed = rating`, his top speed comes from his rush rating; the `speed` the caller passes is never read.
  - Because `power = rating`, his mass comes from it too (`massOf`).
  - That same number is his push in `resolveContact`, his `escapeDrive` and `blockHold` terms, and his speed-rush ratio in `_rushMoveWins`.
  - `agility`, `instinct` and `tackling` still come from a separately drawn profile. In `realroster_check.defenseProfiles` that is a different random TE than the one whose `passRush` was used, so each rusher is a composite of two players.
- **Interacts with:** everything in sections F and H.

**A3. Blitzers pulled out of coverage** (initiative.py:350-379)
- **Does:** rushers beyond the down linemen are taken from `lb`, then `de`, and removed from coverage.
- **Fixed:** extra rushers had only overwritten a rating while the man stayed in coverage. A blitz measured 9.2% sacks against 9.6% for a four-man rush. No date.
- **Grounding:** design.
- **Interacts with:** `_namedCoverage`, back pickup (E5), and `unblocked` (A4).

**A4. `a.unblocked = ('blocker' in spec and spec['blocker'] is None)`** (initiative.py:407)
- **Does:** the caller declares a rusher the protection does not account for. `_pairTheLine` and `_protectionCallFor` exclude him.
- **Superseded in part:** `BACK_TAKES_THE_FREE_MAN` makes the back ignore this flag (E5). The comment at field_state l.~16328 calls the flag "a leftover from the rating-based rush". So it still stops the *line* from taking him, but no longer stops the *back*.
- **Grounding:** a legacy design choice.

**A5. Protection rating from per-rusher `blocker` values** (initiative.py:414-433)
- **Does:** with no `offense['protection']`, the line's `blocking/power/agility` is set to the mean of the rushers' `blocker` values. In the harness that is a random RB's blocking.
- **Fixed:** three suites showed a better line produced no fewer sacks. No date.
- **Grounding:** plumbing.

**A6. `rushSlots = frontSlots[:len(rushRatings)]`** (initiative.py:447)
- **Does:** only the men who received ratings rush.
- **Fixed:** with `rush=None` the default `RUSHERS` made 6.00 men rush on every snap while the caller asked for four.
- **Grounding:** plumbing.

**A7. `THREE_FOUR_VARIABLE_RUSH = True` + `variableRush`** (field_state 12833, 12886; `FRONTS['base34'].rushCore/rushFrom`)
- **Does:** in a 3-4, dl1/dl4/dl2 always rush. The fourth rusher is drawn: weak OLB 0.50, strong OLB 0.25, dl5 0.125, lb 0.125. Whoever drops gets the coverage jobs through `rebalanceCoverage`.
- **Fixed:** the right OLB rushed every snap and the left covered the TE every snap. Date 2026-10-05.
- **Grounding:** stated as "a design input ... not a rate anybody fitted".

**A8. `PROTECTION_COUNTS_THE_LINE = True`** (1494, 2026-10-05)
- **Does:** every man the front puts on its line is counted in the protection call, so a 3-4 OLB on the line gets a blocker.
- **Side effect noted in the comment:** a 4-3 end pressing the TE at a yard is excluded, because counting him "took a blocker off a real rusher (4-3 sacks ~10% -> 11.4%)".
- **Grounding:** design, checked against sack rate.

---

## B. Alignment and get-off

**B1. `LINE_SPLIT = 0.69`** (env, field_state:48)
- **Does:** scales all line widths to the NFL spacing (BDB 2023 at the snap: guards 1.55, tackles 3.1, TEs 4.8 from the ball).
- **Measured (2026-09-30), at 1.0 against 0.69:** edge share of pressure 26% vs 48% (NFL 62%), sacks 9% vs 11%.
- **Grounding:** NFL tracking.
- **Interacts with:** every gap and technique Y, the pocket width, and how far the edge rusher starts from the passer.

**B2. `OL_OFF_THE_BALL` (env, on) + `OL_SNAP_DEPTH` (ol3 0.4, guards 1.0, tackles 1.2), `INLINE_END_DEPTH = 1.2`** (11804)
- **Does:** staggers the offensive line off the ball.
- **Fixed:** the whole neutral zone sat in front of the offense, so "every rusher started a yard further from the passer than a real one (DL to QB ~7.0 yards against the NFL's ~5.5)".
- **Grounding:** NFL tracking.
- **Interacts with:** `frontDepthAt`.

**B3. `LINE_DEPTH = 2·BODY_RADIUS + 2·armsOf(80) + BALL_LENGTH`** (≈2.06; 11960) and **`frontDepthAt(y)`** (11964)
- **Does:** a down lineman sets just outside contact reach from the blocker across from him, plus a ball's length. With the stagger he ends up about 0.87-1.07 yards off the ball.
- **Fixed:** an earlier depth sat inside contact range, so the first contact had a closing speed of −0.40 yd/s and no impulse could fire.
- **Explicitly priced on the pass:** tightening it to 1.306 moved sacks 8.36→10.71% and pressure 30.4→47.8%, so it was reverted. "One alignment serves both phases, so it is priced against both." A sweep favored 2.2 and was rejected as fitting.
- **Grounding:** derived from body geometry; the pass rates were used to reject an alternative.

**B4. `FRONT_GETOFF_SHARE = 0.0`** (11932, owner 2026-09-19)
- **Does:** the down linemen (dl1-dl5) are created with `reaction = reactionOf(instinct) × 0` (`addActor(..., reactionScale=…)`, 14046-14052), so the line fires on the snap.
- **Fixed:** "the defensive line looks flat footed". At 0.5 the front's speed at tick 1 went 0.63→1.15 but stuffs only 0.3→1.8%.
- **Grounding:** design (owner).
- **Side effects outside its intent:**
  - `_rushMoveWins` uses `max(0.05, rusher.reaction)`, so a down lineman "reads the set" in 0.05 s and rolls his move every 0.05 s. The hazard is per second, so the rate is cadence-invariant, but the read-the-set delay effectively disappears for DL.
  - `ReadPlay(fast=True)` waits `a.reaction`, which is 0, so a DL switches from posture to `RushPasser` on the first slice that `playTell` says "pass".
  - Blitzing `lb`/`de` are not in `DEFENSE_LINE` and keep their full reaction.

**B5. `PASS_RUSH_FRONT_GAPS` (dl1 D-left, dl2 B-left, dl3 A-right, dl4 D-right) + `WIDE_PASS_RUSH = True` + `FRONTS['passRush']` / `FRONTS['spread']`** (12017-18, 12797-12807)
- **Does:** on a pass guess the ends align in a 9-technique outside where a TE stands, instead of a 5-technique.
- **Fixed:** BDB 2023: the median edge rusher aligns 2.2 yards outside his tackle, and 62% of pressure comes from edge men. The sim's ends were inside the tackle's reach at the snap, so pressure came from the middle. Date 2026-09-29 (commit 02f3d8e, whose title says "(off)"; it is now True).
- **Cost:** a wrong guess leaves the C gap unowned on a run.
- **Grounding:** NFL tracking.
- **Interacts with:** `realroster_check.defenseFront`, which picks `passRush` only on a pass guess and `spread` on 2nd-4th and 7+. `SCHEME_FRONTS` replaces passRush with base34 for a 3-4 team.

**B6. `frontTechniqueY` / `_FRONT_SHADE_ON`, `FRONT_GAP_Y`** (2026-09-23/26)
- **Does:** a lineman aligns on the outside shoulder of the blocker inside his gap.
- **Fixed:** aligning in the gap put DL in running lanes. Aligning head-up made every first step sideways, "2.11 yards off their own lane".
- **Grounding:** design. The measurements in the comment are run measurements.

**B7. `FRONT_LINE_KEEPS_ITS_SPOT = True`** (1496, 2026-10-05)
- **Does:** a coverage technique cannot walk a line man off his spot. It mainly matters for 3-4 OLBs.
- **Grounding:** design.

**B8. `onTheLine = abs(dx) <= SECOND_LEVEL_DEPTH (2.5)`** (stamped once at the snap, 14054)
- **Does:** decides who the line pairs with. A blitzer is never "on the line", so the back takes him.
- **Fixed:** reading this from live position let a blitzing LB knock a down lineman out of the pairing.
- **Grounding:** design.

---

## C. Getting the rush job: the read

**C1. `defenseJob` → `RushPasser(laneY=frontGapY(a.frontGap))`** (13925)
- **Does:** each rusher is given his gap's Y as his lane.

**C2. `ReadPlay` + `playTell`** (13452, 13480; `_wrapReads` 14439)
- **Does:** when the caller passes `expects` (`reads=True`), a down lineman starts in `FillGap` posture. He switches to `passJob = RushPasser` once `playTell` reads a majority of pass-blocking jobs, after `a.reaction`, which is 0 for DL.
- **Fixed:** the defense had been told the play (owner 2026-09-26).
- **In practice:** with reaction 0 and pass-setting blockers at the snap, I believe a DL is effectively a `RushPasser` from the first slice on a true pass. On a draw he can be fooled.
- **Variant:** a stand-up 3-4 edge man who is not rushing gets posture = pass job if the defense expects pass.
- **Grounding:** design.

**C3. `frontHasReadTheBall`** (9419)
- **Does:** gates the DL's knowledge of where the ball is (run fits), using the full `reactionOf(instinct)`.
- **Not on the pass rusher's path:** only `FillGap` / run code reads it.

**C4. `RushPasser.desire()`: `'rush'` vs `'hands'`, with `RUSH_HANDS_MIN_SECONDS = 1.5`, `RUSH_HANDS_PER_SECOND = 0.24`, `RUSH_HANDS_BASE = 0.10`, `RUSH_HANDS_INSTINCT = 0.34`** (2034-2067, 7434-7437)
- **Does:** an engaged rusher whose block has held long enough "gives up on the sack and plays the throw". Threshold 0.5: at instinct 80 that is ≈2.46 s engaged, at 100 ≈1.75 s, at 60 ≈3.17 s.
- **Fixed:** owner 2026-09-09: "hands up is what a rusher does when he has lost". The name with `_SECONDS` dates from 2026-09-22.
- **Grounding:** design. The constants carry no measurement.
- **Code vs comment:** both comments say it "COSTS him the rush", but `RushPasser.target` never reads `desire`. The only consumer is `_preCommitted` (5959), which spares him reaction time when batting a ball. As written it does not slow or redirect the rush.

---

## D. The rush path (unengaged movement)

**D1. `RushPasser.target`, lane-then-passer blend** (2081-2101, owner 2026-09-26)
- **Does:** he aims at `laneY` while near the line, and the aim slides toward the passer's Y as he reaches the passer's depth: `w = 1 − (a.x − qx)/(los − qx)`.
- **Fixed:** "four men converged on one spot and the outside was nobody's"; the lane gives contain by construction.
- **Grounding:** design.

**D2. `chaseBall` in `RushPasser.target`** (2066)
- **Does:** once the ball is thrown, the rusher converges on it.
- **Fixed:** dl1-4 and the LB were still rushing on 100% of 45,084 in-flight ticks.
- **Grounding:** design.

**D3. `routeAround(... ('PassBlock','ProtectPocket'), lane=laneY)`** (1959; owner 2026-09-13; lane side rule 2026-09-26)
- **Does:** bends his goal round the first blocker on his line, on whichever side has more room. If he has a lane, he goes round on his lane's side.
- **Fixed:** "in the way shouldnt mean unbeatable". Tying the side to the lane fixed an end in the C gap going inside his tackle whenever an H-back stood outside.
- **Path vs sack rate (from the comment at 16336-16343):** a looser shed test moved pressure only 3.97→4.89% and *cost* sacks (1.29→0.69%). "What was missing is in `RushPasser.target`: the route."
- **Grounding:** design.

**D4. `_steerAround` with `BODY_COLLISIONS`** (15070)
- **Does:** an unengaged rusher steers round teammates and non-blocking offensive bodies, but not round blockers. That is left to D3 and the block contest, because a "free reflex dodge let the front slip every block before it formed". A body within ~2 yards of his goal (the QB) is his goal and is not steered round.
- **Grounding:** design.

**D5. `BODY_COLLISIONS = True`, `_resolveBodies`, `BLOCKS_ARE_WALLS = True` (`_resolveBlockWalls`)**
- **Does:** every man is a body. Nobody, rusher or QB included, can pass between a blocker and the man he holds.
- **Fixed:** walls: 17% of carries went between a blocker and his man (2026-09-30).
- **Grounding:** design. The walls fix is a run measurement.

**D6. `dragOn`: `DRAG_MAX` (0.212, overridden to 0.249 under `BLOCK_AS_IMPEDIMENT`), `DRAG_ACTIVE = 2.18`, `DRAG_FLOOR = 0.15`, `DRAG_REACH`, `DRAG_WIDTH`** (6584-6600, 7363, 13297)
- **Does:** traffic ahead of a rusher costs him stride.
- **Pass-relevant history in the comments:**
  - Fitting `DRAG_MAX` on the run alone to 0.635 drove sacks 6.18→0.21% and pressure 40.5→26.9%. "Any constant read by both phases has to be scored against both."
  - The engaged man is skipped, so he is not counted twice against `resolveContact`.
  - `_impeding` removes the `DRAG_ACTIVE` multiplier for a blocker the rusher has *beaten*. Before, "a free rusher closed 0.83 yards a round" and could not reach the passer.
- **Grounding:** values fitted. The overrides were jointly fitted against sacks and pressure (7.0 / 35).
- **Observation:** under tug-of-war, `_beaten` is only populated by `SEAM_SPLIT`, so the `_impeding` exception essentially never fires for a normal pass rusher.

---

## E. Forming the block, from the rusher's side

**E1. `_pairTheLine` + `passProtection` / `_protectionCallFor` + `_protectionPairs`** (15867, 1520-1595)
- **Does:** pairs the line to the on-the-line, non-`unblocked` rushers as a unit, from a pre-snap call. The uncovered lineman is whoever leaves the tightest lateral pairing, with ties broken toward the side the extra protectors are not on.
- **Fixed:** greedy nearest-rusher pairing left the edge unblocked ("came home in 1.50s at every strength setting"). Lane-order pairing left the right tackle idle on 100% of four-man rushes. Dates 2026-09-01 and 2026-09-25/26.
- **Grounding:** design.

**E2. `PASS_ENGAGE_AT_CONTACT = True`** (1702, 2026-09-29)
- **Does:** a pass block forms when the swept closest approach is within `reachBetween`, rather than at the snap.
- **Fixed:** NFL tracking puts first contact on edge blocks at a median 1.2 s and inside at 0.8 s (ours was 0.0). Formed at the snap, the hold kept the pair at arm's length, "the retreat bought the rusher depth instead of costing him it".
- **Grounding:** NFL tracking.
- **Required:** `BLOCK_IMPACT` (E3).

**E3. `BLOCK_IMPACT = True`, `_collide`** (1701, 15731, 2026-09-29)
- **Does:** when a block forms, the closing speed is shared by mass in an inelastic collision.
- **Fixed:** "Engaged at contact instead ... a rusher arriving at a run went straight through a set lineman: inside blocks beaten 70% at 1.4s, sacks 30%."
- **Compensates for E2's side effect.**
- **Grounding:** physics, adopted to fix an outcome.

**E4. `ENGAGE_RADIUS = 1.2`** (2026-09-01)
- **Does:** sets the acquisition radii: ×4 = 4.8 yards for initial pairing outside the contact path and for doubles, ×3 = 3.6 for the back, ×2.5 = 3.0 to release a pair that has come apart.

**E5. `BACK_TAKES_THE_FREE_MAN = True`** (1486, 2026-09-29)
- **Does:** a back in protection takes the rusher nearest the passer within 3.6 yards that nobody on the line holds by the call (`claimedByTheLine`). He ignores `unblocked`.
- **Fixed:** "RB totally whiff on picking up blocks". An earlier rule ("a free runner stays free") had stopped a five-man blitz being absorbed, when it had measured fewer sacks than a four-man rush (10.5 vs 12.8%).
- **Compensation chain:** "free runner stays free" corrected the back absorbing blitzes; `BACK_TAKES_THE_FREE_MAN` overrides it.
- **Grounding:** design.

**E6. `PASS_DOUBLE_TEAMS = True`** (1649, 2026-09-29) + `_joinDoubleTeams` + `PassBlock._helpOn/_helpSpot`, and **`DOUBLE_TEAM_ONE_BODY = True`** (`resolveGroupContact`)
- **Does:** an uncovered lineman helps on a teammate's man, shoulder to shoulder from the passer's side. Two blockers press as one body.
- **Fixed:** NFL (BDB 2023 / PFF) doubles 48% of interior and 17% of edge rushers; the sim doubled nobody. Before `DOUBLE_TEAM_ONE_BODY`, the rusher's legs were counted twice.
- **Grounding:** NFL data.
- **From the rusher's side:** his move is contested against the summed `blockHold` of both men, and beating one leaves him with the other.
- **Observation:** `resolveGroupContact` takes no `hands` argument. A won move's `handsOffUntil` (F7) appears not to take friction off a double-teamed rusher, because grouped pairs bypass the `handsOff` branch in `_resolveContacts`.

**E7. `_canStillBlock` + `BEATEN_TOLERANCE = 0.6`** (15616, 13305; 2026-09-01)
- **Does:** a blocker cannot re-take a rusher who is 0.6+ yards deeper than him, or who is in `_beaten`.
- **Fixed:** an "inverted matchup", where the stronger front got home later because every win was restarted.
- **Grounding:** design.

**E8. `SHED_REENGAGE_SECONDS = 0.75`, `_reengage`, `_beaten`** (6559, 2026-09-22)
- **Does:** after a shed, that blocker cannot pick the same man up for 0.75 s.
- **Fixed:** the comment at 13306-13322: "the four RATED linemen produced 7 of 371 arrivals at 80 ... while the single unblocked linebacker produced every other one".
- **Status under tug-of-war:** a pass rusher is not released on a won move, so this now fires only via double-team helper logic, `_intoHisPasser`, and seams.

---

## F. The block contest, from the rusher's side

**F1. `resolveContact`: rigid normal constraint, arrival impulse once, brace replaced by `mass × acceleration × blockRating/80 × pressingInto`**
- **Does:** who gives ground is decided by mass, burst and `blocking` (for the rusher, his rush rating, via A2).
- **Fixed:** the steering model gave an anchoring blocker no force, so the "rusher closed 1.23 yards a round" through him. The impulse is paid once because firing it every slice was a ratchet: "sacks 1.04% -> 19.88% and pressure 57.24%".
- **Grounding:** physics. The gating was justified by the sack rate.

**F2. `SWEPT_CONTACT = True`** (6853)
- **Does:** tests contact along the slice rather than at its boundary.
- **Fixed:** backing a head-up front from x=1.0 to 1.6 took sacks 1.07→8.93%, non-monotonic, and half of that effect was the timestep.
- **Grounding:** numerical correctness.

**F3. `CONTACT_FRICTION = 0.40`** (96)
- **Does:** Coulomb friction across the contact, riding the normal force actually transmitted.
- **Fixed:** a pure normal constraint made going round a block free: lateral travel doubled (0.79→1.69 yards a round), and run stuffs hit 37%.
- **Grounding:** described as "a property of a grip". These are run measurements.
- **Interacts with:** F7, where a won move sets `hands=False` and removes this.

**F4. `CONTACT_FOOTING = True`, `_footing`** (1700, 7058, 2026-09-29)
- **Does:** a push fades with forward speed (the launch law) and a man carried backward brakes on grip, capped by `MOMENTUM_DECEL_MULT`.
- **Fixed:** "the pocket caved from the middle". A rusher carrying a retreating centre at 4 yd/s pushed as hard as from a standstill.
- **Grounding:** physics, applied to fix an outcome.

**F5. `CONTACT_ONE_WAY = True`** (1641, 2026-09-30)
- **Does:** only the part of a man's drive that goes *into* the other is replaced by his brace.
- **Fixed:** "the end covered 1.6 yd/s after contact against the NFL's 3.4 and never turned the corner".
- **Compensates for F1's side effect.**
- **Grounding:** NFL tracking speed.

**F6. `escapeDrive` vs `blockHold`** (7904-7915)
- **Does:** the rusher's `mass × burst × (power+agility)/2/80` against the blocker's `mass × burst × blocking/80`. This ratio drives `_rushMoveWins`, `_handFree` and `_gripFails`.
- **Grounding:** design.

**F7. `RUSH_MOVES = True` + `_rushMoveWins` + `RUSH_BEATEN_PER_REP = 0.042` + `RUSH_REP_SECONDS = 2.0`** (1612, 1698-99, 15762; 2026-09-29)
- **Does:** each re-decision (cadence `max(0.05, rusher.reaction)`, after a read-the-set beat) he rolls a move:
  - per-second rate `−ln(1−0.042)/2.0 ≈ 0.0215 × ratio`;
  - `ratio = escapeDrive/blockHold`, and with doubles the hold is summed;
  - if he is outside his blocker (`|rusher.y| > |blocker.y|`), the ratio is multiplied by `rusher.topSpeed / blocker.topSpeed` (speed rush);
  - an objective's `releaseRate` (punt coverage) overrides the rate.
- **Fixed:** the geometric run-style shed fired from contact for interior rushers aiming at an offset passer: "0.55 sheds a dropback (~14% of reps) at a median 1.7s, against a Big Data Bowl / PFF grade of 4.2%".
- **Grounding:** PFF's beaten-rep share, used "as a reference like the pocket's size". `RUSH_REP_SECONDS` is justified by NFL contact (~0.8 s) and throw (~2.8 s) timing.
- **What a win does now:** under `PASS_BLOCK_TUG_OF_WAR` it no longer releases the rusher. It sets `blocker.handsOffUntil = clock + blocker.reaction`.
- **Observations:**
  - The speed-rush term reads `topSpeed`, which for the rusher comes from his rush rating (A2).
  - For down linemen the cadence is 0.05 s (B4).

**F8. `PASS_SHOULDER_PAST = True` + `_shoulderPast`** (1620, 15798; 2026-09-29)
- **Does:** a rep is lost once the rusher is level with or past his blocker along the blocker-to-passer line.
- **Fixed:** with moves as the only exit, "72 of the 76 pressures by an engaged rusher had him BETWEEN his blocker and the passer, a median 1.2 yards past".
- **Compensates for F7 removing the geometric shed.**
- **Now:** for a non-seam pass rusher, the tug-of-war branch `continue`s before this test, so it is bypassed. Under tug-of-war it applies only to seam rushers. It is also used in `_joinDoubleTeams` (a helper will not join a man already past the blocker). The same idea reappears as `_freedByTheBlock` (H4) and in `PassBlock.target`'s "work back in front" rule.
- **Grounding:** design.

**F9. `PASS_BLOCK_TUG_OF_WAR = True`** (1667; owner 2026-10-05; commit 3886f32)
- **Does:**
  - no release on a won move or shoulder-past;
  - a won move takes the blocker's hands off for his reaction time (`resolveContact(hands=False)`, so no friction);
  - a blocker whose man is level with or past him works back to a spot between the man and the passer (`PassBlock.target` 1316-1325);
  - a free hand for the tackle comes from `_freedByTheBlock` (H4).
- **Fixed:** `bdb_protection.py --response`: the pressuring rusher has a blocker in arm's reach 68% of the time in the NFL against 20% in the sim, and half to three quarters of those were engaged with nobody.
- **Compensates:** replaces the release model built across F7/F8/E8.
- **Grounding:** NFL tracking, plus the owner's description.
- **Interacts with:** H4, H5, E6, and `_reformEngagements` (F11).
- **Note:** after this change, nothing in the pass path sets `_beaten` or `shedding` for a pass rusher.

**F10. Shed-cost constants: `SHED_RECOVERY_SECONDS = 0.35`, `SHED_STRIDE = 0.55` (overridden to 0.729 under `BLOCK_AS_IMPEDIMENT`)** (6560-61, 13298)
- **Where they reach the pass rusher:** only via `contestCarrier` (when the QB beats him with a move), `holdCarrier` (a lost grip) and `_reformEngagements` (ball past him).
- **The 0.729 override:** the comment says fitted for the honest blocking model.

**F11. `_reformEngagements` release rules** (15426)
- **Does:** a pair is released when:
  - distance > 3.0 (`ENGAGE_RADIUS × 2.5`);
  - the carrier is more than `BLOCK_RELEASE_PAST_YARDS` (3.0 under the impediment model) past the defender;
  - **`_intoHisPasser`**: the blocker has been driven into his own QB (within `PASSER_CONTACT_SLACK = 1.05` body widths). The rusher is released and the blocker barred for 0.75 s.
- **`_intoHisPasser` fixed:** with bodies, a blocker driven into the passer stalled the pair a yard short. "Ended in a throwaway every time and a sack never". No explicit date; it arrived with `BODY_COLLISIONS` (~2026-09-24).
- **Compensates for D5's side effect.**
- **Note:** `_holdBlocks` pulls a drifting pair back to reach every slice, so the 3.0-yard test is rarely reached.

**F12. `PASS_BLOCK_ANCHORS`, `PASS_SET_RING`, `PASS_VERTICAL_SET`, `EDGE_SET_ON_HIS_LINE`, `PASS_SET_RACE_TO_PATH`, `PASS_SET_BEFORE_CONTACT`, `PASS_SET_ON_HIS_PATH`, `POCKET_RING_YARDS = 4.5`, `PASS_KEEPS_AN_UNSEEN_MAN`, `PASS_BLOCK_RELEASES_A_DROPPER`, `INLINE_PROTECTORS_IN_CALL`** (all True)
- **What they are:** blocker-side set rules that decide where the rusher is met.
- **Their comments' rusher-side measurements:**
  - the edge got past the tackle 75% of the time at 1.2 s, and the edge won 57% of reps;
  - "52 of 82 free pressures were the left end";
  - "26 of 29 pressures by a never-blocked rusher were the left end";
  - the 3-technique matchup went 29→78 pressures before the "across" fix.
- **Grounding:** `POCKET_RING_YARDS` and the vertical-set depths are BDB 2023.
- **Interacts with:** every rusher arc.

---

## G. Pressure detection (statistics plus the passer's decisions)

**G1. `_fieldRush`, `ARRIVAL_YARDS = 1.536`, `DISRUPT_YARDS = 2.899`** (initiative 138, 1604)
- **Does:** uses swept closest approach.
  - Any `RushPasser` within 2.899 yards sets `pressured` (a stat that latches).
  - An unengaged one within 1.536 yards is an "arrival": `pressures += 1`, and under `PHYSICAL_SACKS` it sets `pressuredNow`.
- **Fixed:**
  - Excluding engaged rushers made pressure "a measure of how many men the assignment rules had left over" (owner 2026-09-22).
  - Dropping the engagement test for both bands made "a sack roll on 78% of dropbacks".
  - The radius was a knife edge at the tick boundary: sacks 5.19 / 6.74 / 9.21% at 1.7 / 1.8 / 1.9. Re-derived at three slices.
- **Grounding:** the radii are "re-derived" against rates. The ARRIVAL/DISRUPT ratio target is 1.3, a design target.
- **Under `PHYSICAL_SACKS`:** this no longer decides sacks.

**G2. `_PerWindow` + `ARRIVAL_WINDOW_SECONDS = 0.75`** (initiative 672)
- **Does:** a rusher counts as an arrival once per 0.75 s window.
- **Status:** labeled TRANSITIONAL. Under `PHYSICAL_SACKS` it only deduplicates the pressure count.

**G3. `pocketThreat` / `pocketRead` / `_pocketClosest`, `POCKET_PANIC_SECONDS = 0.9`, `POCKET_BLIND_SECONDS = 0.8`** (6317-6380)
- **Does:** the passer feels the soonest time-to-contact over all `RushPasser`s, engaged or not. Closing is measured relative to his own motion.
- **Fixed:** "a rusher who had driven his man to within a yard ... produced no clock at all" (2026-09-22). The relative-closing fix: throwaways came from rushers held a body off.
- **Grounding:** design.

---

## H. Finishing: the sack itself

**H1. `PHYSICAL_SACKS` (env, default on)** (initiative 1719; owner 2026-10-01)
- **Does:** a sack is a tackle through `contestCarrier` / `holdCarrier` with the QB as carrier, via `_pocketContest` each step.
- **Fixed:** "40% of sacks were a second rusher a fifth of a second after an escape, and pressured dropbacks ended in a sack 33% of the time against the NFL's 18% (BDB 2023, protection_report)".
- **Compensates:** replaces the roll in I1/I2.
- **Grounding:** NFL rate, plus a design choice.

**H2. `_pocketContest`** (initiative 1722)
- **Does:** each step, if the QB holds the ball, runs `contestCarrier(carrierSlot='qb')`, then `stripOnSack` on the first contact of each rusher, then `holdCarrier`.
- **Also:** `_qbWrapped` means he does not throw. In `_throwingMotion`, the contest runs until the last `QB_ARM_FORWARD_SECONDS` and a wrapped QB's throw becomes `forced`.

**H3. `contestCarrier` applied to the QB** (8057)
- **One attempt per encounter:** `attempted` is cleared when the rusher leaves dive range. Fixed: losses 16.5→40.7% across slice counts.
- **An engaged rusher within upright reach needs a free hand:** either H4, or else a `_handFree` roll at `GRIP_BREAK_RATE × escapeDrive/blockHold` per second.
- **An engaged man cannot dive.** A free man dives only when the gap is opening (`DIVE_ONLY_WHEN_OUTRUN = False`).
- **`GRAB_FROM_BEHIND = True`:** within arm's reach from behind, he wraps rather than dives.
- **The QB gets `electMove`:** stiff arm, spin, hurdle, juke (`MOVE_BASE_CHANCE = 0.05 + MOVE_FLAIR_K × flair`). A beaten rusher gets `shedding = SHED_RECOVERY_SECONDS` and another try (`MOVE_LEAVES_A_SECOND_TRY = True`).
- **Then the wrap:** `collide` (impulse), `gripHold`, `gripShare`, `PILE_JOIN_WRAPS`.
- **Grounding:** physics plus designed constants. These were built for carriers and reused for the QB.

**H4. `_freedByTheBlock`** (8241, owner 2026-10-05)
- **Does:** under tug-of-war, an engaged rusher has a free hand if the blocker's hands are off (F9), or the blocker is no longer between him and the carrier (within `BODY_RADIUS` along the line).
- **Fixed:** "there still needs to be a degree of freedom won by the defender in order for them to make a sack".
- **Compensates:** required because F9 removed the release.
- **Observation:** when this is False, the code falls through to the `_handFree` roll (8226-8229). That roll runs at roughly 1.0/s at parity (`GRIP_BREAK_RATE = 1.0` × ratio≈1). The move-win hazard is roughly 0.0215/s × ratio. So for an engaged rusher within reach of the QB, the hand-free roll is likely the dominant way to a free hand, not the move. This is from reading the code, not a measurement.

**H5. `gripShare` / `ARM_ONLY_TACKLE = 0.25` + `armsOn/armsCommit`** (8005, 7859; owner 2026-09-11)
- **Does:** a man whose hands are committed to someone other than the carrier delivers `free + 0.25 × (1−free)` of a tackle.
- **Fixed:** "blocked linemen made 61% of all tackles by dragging runners down" (a run measurement).
- **Observation:** `armsOn` is recomputed each slice as whichever body he presses into hardest within reach. A rusher pressing into the QB more than into his blocker gets a full grip while still "engaged".
- **Grounding:** a designed constant.

**H6. `gripHold` with `TACKLE_QUALITY_FLOOR = 0.68` / `TACKLE_QUALITY_CEILING = 1.45` and `tackleLeverage`** (7852-53, 7997-8030)
- **Does:** hold = mass × burst × share × tackling/80 × quality(leverage) × (1 + hitShare).
- **Fixed:** replaced `TACKLE_AT_EVEN` and `TACKLE_SWING`.
- **Grounding:** designed (owner's three requirements).
- **Note:** the rusher's `tackling` comes from his profile, not his rush rating.

**H7. `holdCarrier` / `_drivePile` on the QB**
- **Constants:** `GRIP_BREAK_RATE = 1.0`, `PILE_ENABLED`, `PILE_STALL_SECONDS = 0.35`, `TACKLE_DOWN_SPEED = 1.5`, `PILE_STALL_IS_STOPPED`, `PILE_CARRIER/TACKLER/FIGHT_FOOTING`, `PILE_SHARES_FIGHT`, `FALL_TAKES_TIME`, `PILE_BLOCKERS_DRIVE`.
- **Does:** the QB fights each grip, or the pile stalls below a walk for 0.35 s, or a fall hazard (`gripDrive/balance`) takes him down. A blocker still on a wrapping rusher adds his legs to the QB's.
- **Grounding:** designed and run-measured (2026-09-24 to 09-30).
- **Observation:** a pocket passer standing nearly still is "stalled" from the moment he is wrapped (`along <= 0` or speed < 1.5). Unless he breaks the grip first, he is sacked about 0.35 s after a wrap. This follows from the code, not from a measurement.

**H8. `stripOnSack` + `SACK_STRIP_K = 0.062` + `QB_WINDUP_SECONDS = 0.35` / `QB_WINDUP_SECURITY = 0.35` / `QB_ARM_FORWARD_SECONDS = 0.10`** (8748-8790)
- **Does:** the impulse (reduced mass × closing) is weighed against ball security, doubled from the blind side and scaled down for a ball cocked in one hand. It fires on the first contact of each rusher (H2).
- **Calibration:** anchored to BDB 2021: 6.0% of sacks are fumbles. Re-anchored 0.11→0.062 (2026-10-01) when every first contact could strip (10.6% at 0.11). The windup values are "a designed constant, not derived" (2026-09-30).
- **Stale comment:** the comment above `SACK_STRIP_K` still says a sack is "a roll on the rusher's arrival ... not a tackle through the pile", which is no longer true with `PHYSICAL_SACKS` on.
- **Grounding:** NFL rate for K; the windup values are designed.

**H9. `THROW_MOTION = True`, `THROW_MOTION_SECONDS = 0.30`** (initiative 2319, owner 2026-09-30)
- **Does:** the field keeps running while he throws, so a rusher can sack or hit him mid-throw.
- **Fixed:** 9.4% of throws went out with an unblocked rusher arriving within 0.3 s.
- **Grounding:** a measured sim rate, plus design.

**H10. `SCRAMBLE_BEHIND_THE_LINE_IS_A_SACK = True`** (initiative 1501, owner 2026-10-05)
- **Does:** reclassifies a scramble that ends behind the line as a sack, credited to the tackler.
- **Grounding:** NFL scoring rule. Accounting only.

---

## I. Legacy sack decision (present but inactive while `PHYSICAL_SACKS` is on)

**I1. `_survivesPressure` + `_rusherRating`** (initiative 1774, 1676)
- **Constants:** `ESCAPE_PIVOT = 80`, `ESCAPE_AT_PIVOT = 0.719`, `ESCAPE_SWING = 0.019`, `ESCAPE_RUSHER_SWING = 0.005`, `ESCAPE_FLOOR = 0.04`, `ESCAPE_CEILING = 0.96`, `ESCAPE_SECOND_EFFORT = 0.276`, `ESCAPE_SECONDS = 0.236`.
- **Does:** a per-arrival escape roll.
- **History in the comments:**
  - Re-derived after the forced throw: sacks 6.94→3.69%. "The escape is the right dial", rather than shortening the arc.
  - Per-round rather than per-play: pressure→sack had come out at 71%.
  - The second-effort penalty replaced a "brick wall".
  - Tuned "against pressure->sack, NOT against the sack rate".
- **Now:** reached only when `PHYSICAL_SACKS = 0`, in the main loop and in `_throwingMotion`.

**I2.** `stripOnSack` on the legacy path (initiative 1078, 2368) is likewise inert under `PHYSICAL_SACKS`.

---

## Compensation chains (rule B exists to correct rule A's side effect)

1. **Contact-law chain.**
   1. The frozen engaged pair is lifted (`BLOCK_AS_IMPEDIMENT`): sacks 36.75%.
   2. The rigid normal constraint in `resolveContact` follows (F1).
   3. Going round becomes free, so `CONTACT_FRICTION` is added (F3).
   4. The per-slice impulse ratchets (sacks 19.88%), so the arrival is gated to happen once (F1).
   5. The pocket caves from the middle, so `CONTACT_FOOTING` (F4).
   6. The end stalls (1.6 vs 3.4 yd/s), so `CONTACT_ONE_WAY` (F5).
   7. Blocks forming at the snap bought the rusher depth, so `PASS_ENGAGE_AT_CONTACT` (E2).
   8. Rushers then ran through set linemen (70% beaten, sacks 30%), so `BLOCK_IMPACT` / `_collide` (E3).
   9. With bodies, a pair stalled against the passer and produced no sack, so the `_intoHisPasser` release (F11).

2. **Shed / release chain.**
   1. Geometric `pressingInto` shed.
   2. Interior rushers aiming at an offset passer shed from contact (~14% of reps), so `RUSH_MOVES` at PFF's 4.2% (F7).
   3. Moves were then the only exit, leaving rushers past their man but still "engaged", so `PASS_SHOULDER_PAST` (F8).
   4. Released rushers were rarely within a blocker's reach at pressure (20% vs NFL 68%), so `PASS_BLOCK_TUG_OF_WAR` removed release altogether (F9), which bypasses F8 and most of E8.
   5. No release meant no way to make a sack, so `_freedByTheBlock` (H4). The `_handFree` rate roll still sits underneath it as a second, much faster path (see H4).
   - **Alongside:** `_canStillBlock` / `BEATEN_TOLERANCE` (E7) and `SHED_REENGAGE_SECONDS` / `_beaten` (E8) exist to stop the "inverted matchup" re-take. Both are largely unreachable for a non-seam pass rusher under tug-of-war.

3. **Sack-decision chain.**
   1. `rush.py` arc plus a protection constant was replaced by the field's arrival (`_fieldRush`).
   2. Escape roll (I1).
   3. The forced throw siphoned sacks (6.94→3.69), so `ESCAPE_PIVOT` was re-derived.
   4. Per-play reaction gave 71% pressure→sack, so per-round with the `ESCAPE_SECOND_EFFORT` penalty.
   5. Second-rusher sacks then made up 40%, with pressure→sack 33% vs 18%, so `PHYSICAL_SACKS` (H1).
   6. The pile alone stripped 2 of 176, so `stripOnSack` on first contact (H8).
   7. That over-stripped (10.6%), so `SACK_STRIP_K` was re-anchored 0.11→0.062.

4. **Pressure-measurement chain.**
   1. Engaged rushers were excluded from `_fieldRush` and `_pocketClosest`, so pressure meant "unblocked men left over".
   2. Engaged rushers were included in both bands: sack roll on 78% of dropbacks.
   3. Split: disrupt counts any rusher, arrival only a free one (G1). `pocketRead` includes engaged rushers (G3).
   4. Radius knife edge, so `closestApproach` sweeping.

5. **Rating-plumbing chain.**
   1. Default-80 front: 0% sacks.
   2. Write `power` / `speed`.
   3. `blocking` still 80 (sd 0): pocket expanded, sacks 0.7%.
   4. Write `blocking` too (A2).
   - Side effect: one rush rating now sets mass, top speed, push, hands, escape drive and the speed-rush ratio together, while agility and tackling come from a different profile.

6. **Edge chain.**
   1. Both ends on the left, so `RUSH_ORDER` (A1).
   2. Ends inside the tackle's reach, so `WIDE_PASS_RUSH` / `PASS_RUSH_FRONT_GAPS` (B5) and `LINE_SPLIT 0.69` (B1).
   3. The tackle could not meet the wide end, so `PASS_VERTICAL_SET`, `EDGE_SET_ON_HIS_LINE` and `PASS_KEEPS_AN_UNSEEN_MAN` (F12). `TACKLE_MIRRORS_EDGE` was tried and turned off because it opened the interior (sacks 4→9%).

7. **Traffic chain.**
   1. `DRAG_MAX` fitted on runs zeroed sacks, so drag must be scored on both phases.
   2. Drag on the engaged man double-counted `resolveContact`, so he is skipped.
   3. `DRAG_ACTIVE` on a beaten blocker stranded free rushers, so the `_impeding` exception. Under tug-of-war that exception is effectively dead for pass rushers (D6).

8. **Get-off side effect.** `FRONT_GETOFF_SHARE = 0` was set to make the line fire. As a side effect it also sets DL `reaction` to 0. That collapses `_rushMoveWins`' read-the-set delay to 0.05 s and makes `ReadPlay(fast)` switch instantly (B4). This is not a compensation, but it is a rule borrowed for one purpose and acting on another.

9. **Back pickup.** "A free runner stays free" (it stopped the back absorbing a five-man blitz, 10.5 vs 12.8%). It is overridden by `BACK_TAKES_THE_FREE_MAN` (E5), which in turn depends on the protection call (`claimedByTheLine`).

10. **Unwired rule.** `RushPasser.desire 'hands'` (C4) is documented as costing the rush, but only feeds batting reaction time. Nothing compensates for it because it does not reach movement.

---

## Off flags still in code (False / off by default)

- **`PASS_BLOCK_GIVES_GROUND_TO_THE_RING`** (1668). An engaged interior blocker would retreat to the 4.5-yard ring. Built in c5d82a4, off "until the passer keeps dropping". The NFL interior sits 4-5 yards deep at 3.0 s against the sim's 2-3 yards, standing still.
- **`POCKET_STEP_IS_A_BODY`** (1697). Limits the QB's pocket move to one body width (NFL sideways adjust 0.2-0.4 yards against the sim's 1.2-2.4). Off: "the big slides are hiding the free last yard". Commit c6c6c99 says each change "exposes another piece that has to move with it".
- **`QB_DROP_TIMED`** (~1690). A timed retreat to set at about 2.1 s (NFL BDB). Off because the passer's decision clock runs from his set and would start late.
- **`TACKLE_MIRRORS_EDGE`** (1609). The tackle mirrors the end's width. Off: it dragged the tackle wide, interior rushers got through unblocked (62 of 400 pressures), sacks 4→9%.
- **`PASS_SET_GIVES_GROUND`** (1625). Never set in front of where he stands. Off: sacks 11→14%, because the guard retreated on a diagonal and was met from the side.
- **`PASS_RING_ON_LAUNCH`** (~1604). Ring centred on the launch point. Off: interior linemen bolted back and the rusher carried the pair on.
- **`SHED_BY_POSITION`** (6558). Run only. Off because blockers rarely hold the ball side (ypc 3.33→3.09).
- **`STEP_UP_AND_RUN`** (initiative 44). The QB climbs, then runs through a lane. "Built and not yet measured."
- **`DIVE_ONLY_WHEN_OUTRUN`** (~7838). Off: runs got longer (6.09→6.67 ypc).
- **`ENGAGE_AT_REACH`** (2817) and **`BREAKDOWN_ENABLED`** (4618). Run and second level, off.
- **`TWO_GAP_NOSE`**. "Built and not used"; the 3-4 base front went 5.20→6.20 ypc.
- **`CONTACT_PAIRS = 'engaged'`**. A staging switch; the wider pair sets were reverted ("pressure fell 15.01% -> 7.40% and sacks went to zero").
- **Env-controlled but on:** `PHYSICAL_SACKS`, `THROW_MOTION`, `BLOCK_AS_IMPEDIMENT`, `OL_OFF_THE_BALL`, `LINE_SPLIT`, the pile footing flags. Their off states are kept as controls. `FLOOS_BLOCK_IMPEDIMENT=0` is explicitly "NOT maintained".
- **Effectively dormant though on (my reading):**
  - `PASS_SHOULDER_PAST` for non-seam pass rushers, because tug-of-war `continue`s first;
  - `SHED_REENGAGE_SECONDS` and `_beaten` for won pass reps;
  - the whole `_survivesPressure` / `ESCAPE_*` / `_rusherRating` legacy path (with `PHYSICAL_SACKS` on);
  - the `_impeding` beaten-blocker exception for pass rushers.

## Unclear or worth confirming by running it
- Whether `resolveGroupContact` should honor `handsOffUntil` on a doubled rusher (E6).
- The relative weight of the `_handFree` roll against `_freedByTheBlock` in producing sacks (H4).
- How quickly a wrapped, near-stationary pocket QB stalls into a sack via `PILE_STALL_SECONDS` (H7).

I did not measure any of these three.
