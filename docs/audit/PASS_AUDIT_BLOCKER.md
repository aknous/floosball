# Pass-blocker rule inventory (`field_state.py`, worktree `wip/tackle-as-collision` @ c6c6c99)

Everything below comes from reading the code and its comments. Nothing was edited and nothing was run. Where the code and a comment disagree, or I couldn't confirm something, I say so.

## 0. The order things run in each step (`FieldState.step`, 14665)

1. `_resolveJams`.
2. `_reformEngagements`: `_pairTheLine` → `_joinDoubleTeams` → the release tests.
3. `_resolveEngagements(dt)`: the rush moves, `handsOffUntil`, the back's pickup.
4. `_advanceOnce`:
   - each man re-decides his target on his own reaction clock, except that engaged blockers re-aim every slice (`PASS_MIRROR_BY_FEEL`);
   - `_steerAround`, `dragOn`, `moveToward` (facing cap) — this step only banks forces;
   - `_resolveContacts`: seams → double-team group contact → pair contact → bodies → block walls;
   - `stride`;
   - `_holdBlocks`;
   - `_engageLeadBlocks`.
5. `_advanceClock`, which decays `_beaten`.

Who gets which job (`offenseJob`, 13895): OL slots get `PassBlock`. Every other protector gets `ProtectPocket`. A back on a check-release gets `CheckRelease` wrapping `ProtectPocket`.

---

## A. Who blocks whom (assignment)

**A1. `passProtection` / `_protectionCallFor`** (1521 / 1547), always on
- **What it does:** One protection call per play, made on the real field and cached in `field._protectionCall` (reset each play at 14390). The line and the front are sorted by y and paired in order.
  - When there are spare blockers, every way of leaving `spare` men out is tried. The one with the lowest total lateral distance wins; ties break to the side away from the extra protectors.
  - When the front outnumbers the line there is no handling: `zip` silently drops the highest-y front men from the call.
- **Symptoms fixed:**
  - 2026-09-25: the spare was always the right tackle. On 4-man rushes the right tackle and the H-back were both idle while the left tackle was "beaten 22-29% by 2.5s".
  - Per-man pictures gave different calls, so two linemen took one rusher.
  - 2026-09-26: reading jobs gave an empty call that got cached; the side-only rule slid a guard onto an end.
- **Compensates for:** the greedy and lane pairing it replaced. It also corrects `initiative`, which had put both ends on the left (noted at initiative.py:355).
- **Grounding:** design choice (how a centre makes the call). Cost measured by lateral distance.
- **Interacts with:** `_protectionPairs`, `PassBlock.target` (`called`/`committed`), `_stillHis`, `_helpOn`, `claimedByTheLine`, `_joinDoubleTeams`, ProtectPocket's `mineByCall`.

**A2. `INLINE_PROTECTORS_IN_CALL = True`** (1487)
- **What it does:** A TE or H-back within `INLINE_DEPTH` (1.7) of the line with a protect job joins the call as the outermost blocker. ProtectPocket then sets to its called man (1817).
- **Symptom fixed (2026-09-29):** the wide end stayed the tackle's man, and the tackle could not reach a 9-technique. The man aligned over that end had nobody. The back's pickup had been "papering over" this by grabbing whoever was near.
- **Compensates for:** the call being 5-OL-only.
- **Grounding:** design choice.
- **Interacts with:** ProtectPocket in-call branch. Note that the actual engagement of an in-call TE/HB still goes through the back branch of `_resolveEngagements`, which picks the free rusher nearest the QB inside 3.6 yd. That is not necessarily his called man (`_pairTheLine` only pairs OFFENSE_LINE slots).

**A3. `PROTECTION_COUNTS_THE_LINE = True`** (1494)
- **What it does:** The front in the call also includes men in the defense call's `lineGaps`, so a 3-4 OLB standing on the line is counted.
- **Symptom fixed (2026-10-05):** a 3-4 left OLB was nobody's man. The comment also notes that counting a 4-3 end pressing the TE took a blocker off a real rusher: "4-3 sacks ~10% -> 11.4%".
- **Grounding:** design choice.
- **Interacts with:** A4, `FRONT_LINE_KEEPS_ITS_SPOT`.

**A4. `PASS_BLOCK_RELEASES_A_DROPPER = True`** (1495)
- **What it does:** If his called man is unengaged and doing a coverage job, the blocker treats himself as having no man (→ help or hold his lane).
- **Grounding:** 2026-10-05, same 3-4 work, design choice. Exists because A3 now puts droppers into the call.

**A5. `FRONT_LINE_KEEPS_ITS_SPOT = True`** (1496)
- **What it does:** Defensive alignment only: a front's line man is not walked off his spot by a coverage technique.
- **Relevance:** it keeps A3's line men where the call expects them. Not blocker code itself.

**A6. `PassBlock` commitment logic** (`target`, 1265-1325)
- **Commits to the called man once** (`called`/`committed`). His docstring records the earlier fault: "re-choosing the nearest threat every tick … a back ran to x=+4.3 and back to -3.6".
- **Never chases a linebacker:** the free list is `onTheLine` RushPassers only. Earlier measurement: "the uncovered tackle after a blitzer six yards away".
- **No man → hold his lane** at `(min(a.x, los-0.5), laneY)`. Earlier measurement: "tackle went from y=4.5 to y=0.0 in three ticks".
- **Re-commit picks the free rusher nearest his own home, not nearest the passer.** Symptom, 2026-09-25: "right tackle and the H-back both idle at 0.75s on 100% of four-man rushes".
- **`_stillHis`** (1245): a man a teammate is called on stays claimed until he is deeper than that teammate or the teammate is tied up. Symptom: "the call never survived the first step".
- **Grounding:** all design choices that correct the earlier nearest-threat greedy rule.

**A7. `PASS_KEEPS_AN_UNSEEN_MAN = True`** (1643, used 1280)
- **What it does:** If his committed man drops out of his Picture, he keeps aiming at `heldTarget`.
- **Symptom fixed (2026-09-29):** "26 of 29 pressures by a never-blocked rusher were the left end against the left tackle". The tackle's kick-back took the end out of his view.
- **Compensates for:** the perception system (`Picture`/`canSee`) interacting with the deep vertical set (B3/B4). The set takes the end out of the tackle's field of view.
- **Grounding:** design choice.

**A8. `PASS_DOUBLE_TEAMS = True`** (1649), with `_helpOn` (1193), `_helpSpot` (1214) and `_joinDoubleTeams` (15492)
- **What it does:**
  - An uncovered lineman with no free rusher helps on the nearest on-the-line rusher whom a teammate has, or is called on, within 4.8 yd (`ENGAGE_RADIUS*4`).
  - He sets shoulder-to-shoulder beside the teammate, "never behind him".
  - He joins once in reach (swept), seen, and not `_shoulderPast`. The join is one-sided: the helper points at the man, the man keeps his first blocker. If the man is loose, he becomes the helper's man.
  - In `_resolveEngagements` (16248) the helper makes no rep of his own and comes off only when his job moves on (with a `SHED_REENGAGE_SECONDS` bar).
  - When the primary is beaten (old shed path) the man stays with the helper (16296).
- **Symptom fixed (2026-09-29, owner "lets do the real double team"):** the NFL puts two blockers on "48% of interior rushers and 17% of edge rushers (BDB 2023, PFF)", against 0 in the sim. Also: "155 of 300 dropbacks he wanted to help and never got there", which is why the help targets the called man, not only an engaged one.
- **Grounding:** NFL/PFF share for the existence of doubles. The geometry is design.
- **Interacts with:** A10 `DOUBLE_TEAM_ONE_BODY`, `_rushMoveWins` (hold = summed `blockHold` of all blockers on the man), `_shoulderPast` (blocks joining).

**A9. `_protectionPairs`** (15560)
- **What it does:** Pairs each lineman with his called man unless he is barred (`_reengage`, `_canStillBlock`). Leftover blockers take the nearest un-owned rusher.
- **Symptom fixed:** lane order left the right tackle unengaged "on 100% of snaps".
- **Compensates for:** the original lane-order zip in `_pairTheLine`.

**A10. The `unblocked` flag** (written in initiative.py:405)
- **What it does:** The play spec can declare a rusher unblocked.
  - `_protectionCallFor` and `_pairTheLine` exclude him, so the line never takes him.
  - A back ignores the flag when `BACK_TAKES_THE_FREE_MAN` is on (16335; "Traced (play 7): the blitzer ran past a back two yards away who was forbidden to touch him").
- **Grounding:** leftover from the old rating-based rush, per the comment.

**A11. `BACK_TAKES_THE_FREE_MAN = True`** (1486), with `claimedByTheLine` (1499)
- **What it does:**
  - A back leaves alone any rusher the call gave to a lineman who is still on him (not engaged elsewhere, not `_beaten`, not `_reengage`-barred).
  - The back's engagement loop reads through the `CheckRelease` wrapper (`liveObjective`, 16145).
  - The `unblocked` flag stops binding the back (A10).
- **Symptom fixed (owner, 2026-09-29, "RB totally whiff on picking up blocks"):** with engage-at-contact (E2) the tackles' ends read as free for the first second, so the back grabbed the tackle's end and the blitzer ran past. The wrapper trap: "the blitzer ran past at 1.17 yards".
- **Compensates for:** `PASS_ENGAGE_AT_CONTACT` (E2), which made called-but-not-yet-touched rushers look free.
- **Grounding:** design choice.
- **Interaction with the tug of war:** with `PASS_BLOCK_TUG_OF_WAR` on, `_beaten` and `_reengage` are rarely set on a dropback. A rusher who has positionally beaten his lineman but is still engaged therefore stays claimed, and the back will not pick him up.

**A12. `LINE_SLIDE_ENABLED = True`** (13717)
- **Scope:** run plays only (`_slideTheLine` sits in the run call path, 14538). It is not part of pass protection. Listed only to rule it out.

---

## B. Where an unengaged pass blocker sets (`PassBlock.target` before contact)

The branches are evaluated in this order, and the first one that returns wins:

1. tug-of-war recovery (engaged only);
2. `blockSpot`;
3. vertical-set recentring (`qbPos` → launch point for an edge man);
4. `EDGE_SET_ON_HIS_LINE`;
5. `PASS_SET_RACE_TO_PATH`;
6. `TACKLE_MIRRORS_EDGE` (off);
7. `PASS_SET_ON_HIS_PATH`;
8. the ring;
9. the fixed step toward the passer.

**B1. `blockSpot` / `interceptSpot`** (2949), on under `BLOCK_AS_IMPEDIMENT` (6667, env default on)
- **What it does:** The base aim is where his man will be, from the pursuit solver.
- **Symptom fixed:** aiming at a frozen snapshot. "sacks ran 16.7% against a real 7.0 and run blocks held a third of their ticks."
- **Grounding:** design (reuses the pursuit solver).
- **Side effect:** it projects the rusher FORWARD toward the passer. That is the root that B9/C2 (anchoring) later have to undo.

**B2. Fixed step `BODY_RADIUS*1.3`** (0.455 yd) toward the passer, and the `field.los + 0.5` cap
- **What it does:** The final fallback is the blockSpot point plus a fixed step toward the passer.
- **Symptom fixed:** a 30%-of-distance step "dragged a blocker inside … the tackle sat 2.0 yards inside the edge rusher". The `los` cap: "he never crosses the line".
- **Grounding:** design.

**B3. `PASS_SET_RING = True`** (1598), **`POCKET_RING_YARDS = 4.5`** (1704)
- **What it does:** While his man is outside 4.5 yd of the passer, the blocker sets on the ring between the man and the passer. This is the master gate for B4-B9 and C2.
- **Symptom fixed (2026-09-29, BDB 2023, 2,234 dropbacks):** "every lineman stepped TO his man at the snap and held the line … rusher ended FARTHER from the passer than he started (7.0 -> 10.7)".
- **Grounding:** NFL tracking. "the median lineman stays 4.2-4.7 yards from his quarterback", "not fitted to any outcome".
- **Interacts with:** everything in B, C2, C3, `raceToHisPath` (which uses the ring as its deepest bound).

**B4. `PASS_VERTICAL_SET = True`** (1604, used 1386)
- **What it does:** For an "edge man" (`|man.y| > |a.y| + BODY_RADIUS`), `qbPos` is replaced by the launch point (los − call `dropDepth`). Interior men centre on the passer where he is.
- **Symptom fixed (2026-09-29):** the tackle stepped forward for 0.4s on an under-centre drop. "52 of 82 free pressures were the left end." NFL tackles are "1.5 deep at 0.5s, 2.4 at 1.0s"; centre "0.7 and 1.4".
- **Compensates for:** B3's ring centred on the current passer (slow to start back). It is the partial replacement for `PASS_RING_ON_LAUNCH`, which was tried and turned off.
- **Grounding:** NFL tracking depths.

**B5. `PASS_RING_ON_LAUNCH = False`** (1603)
- **What it would do:** Centre the ring on the launch point for everyone.
- **Why off:** the interior "bolted back … centre 4.5 yards deep in the first second", and the rusher who caught him carried the pair backward. See Off flags.

**B6. `EDGE_SET_ON_HIS_LINE = True`** (1642, branch 1402-1429)
- **What it does:** Against a man outside his lane (`|man.y − laneY| > 2·BODY_RADIUS`, with the man's position LED by the blocker's own `reaction` × the man's velocity), the tackle holds his own alignment width. His depth is where the end's line to the launch point crosses his lane, capped at `a.x`, so he only goes backward. **This also applies while ENGAGED**: "riding him back rather than anchoring", which overrides C2 for the tackles.
- **Symptom fixed (2026-09-30, BDB 2023 edge paths):** "Real tackles stay within ~0.4 yards of their alignment width while retreating 1.5 / 2.4 / 3.7 / 5.0 yards deep at 0.5 / 1.0 / 1.5 / 2.0s". Ours "ran two yards OUT … the end covered 1.4 yards between 1.0 and 2.0s against a real 3.6".
  - The `across` test exists because a shaded 3-technique read as an edge: "that one matchup went 29 -> 78 pressures in 300".
  - The `lead` exists because "the end crossed his lane BEHIND him at 1.35s" (traced, play 4).
- **Compensates for:** `PASS_SET_ON_HIS_PATH` / `raceToHisPath`, which put the tackle in the end's lane (outside), and the ring.
- **Grounding:** NFL tracking.
- **Precedence:** it runs before `PASS_SET_RACE_TO_PATH`, so for most edge men the race branch never gets a say.

**B7. `PASS_SET_RACE_TO_PATH = True`** (1634), with `raceToHisPath` (2850) and `pathOf` (2908)
- **What it does:** He sets at the DEEPEST point on the rusher's path, no deeper than the ring, that he can reach before the rusher. Details:
  - The path is the man's own velocity with the blocker's push removed (`pathOf`), or straight upfield when the man is slower than `BLOCK_PATH_MIN_SPEED` (1.0 yd/s).
  - The spot is shifted 1.3·BODY_RADIUS toward the passer.
  - It is capped at `a.x` (only backward).
  - The rusher's time is judged with the blocker's own legs.
- **Symptom fixed (owner, Film Room 1343/1095):** "OL2 gets in front of DL2 but doesnt seem to engage". The guard "hovered at arm's length (1.3 -> 1.1 yards against a reach of 1.2)". The tackle "backed off 2.2 yards inside the end's line for a whole second".
  - "Deepest, not first": taking the FIRST point gave "pressure 12% against a real 32%, tackles 1.5 yards deep at 3.0s against a real 6.4".
  - The `+BODY_RADIUS*1.3` "toward the passer" offset is from traced 1018 (a counter back inside).
  - The "upfield before moving" default exists because the passer line "pulled a guard inside a 3-technique".
- **Compensates for:** the ring's diagonal retreat (B3), and the `PASS_SET_GIVES_GROUND` failure (see Off flags). The "deepest" choice itself compensates for the first-point version, which re-created the wall.
- **Grounding:** the depth bound is NFL. The rule is design. The deepest-vs-first choice was decided against pressure 12% vs NFL 32% and tackle depth vs 6.4.
- **Not modelled:** `timeToSetAt` and `timeToCover` use `topSpeed` and do not apply `facingFactor`. A pass blocker facing his rusher (`protectorFacing` → `faceWant` set, so `FACING_ONLY_WHEN_HELD` caps him) actually retreats at 45-60% of top speed. Verified in both function bodies; whether `interceptSpot` accounts for facing I did not check.

**B8. `PASS_SET_BEFORE_CONTACT = True`** (1640), with `timeToSetAt` (2821)
- **What it does:** Inside `raceToHisPath`, the first test requires him to be STOPPED at the spot before the rusher arrives (run plus brake, `gripOf`). For an edge man only, an arrival-time race is tried second.
- **Symptom fixed (2026-09-29):** "a centre met a nose tackle while backpedalling at 2.6 yd/s and the collision carried the pair on toward the passer at ~3 yd/s". The edge-only second test exists because for an inside man the arrival race "kept him backpedalling into the collision" (traced, play 14).
- **Compensates for:** `BLOCK_IMPACT` (G2). With the collision shared by mass, a moving blocker loses the impact. It also compensates for B7's arrival-only race.
- **Grounding:** design (kinematics).

**B9. `PASS_SET_ON_HIS_PATH = True`** (1703, branch 1446)
- **What it does:** Fallback when the race returns None: where the man's path crosses the 4.5-yd ring. Only while the blocker is outside the ring.
- **Symptom fixed:** set on the straight passer→man line, "a tackle stood INSIDE the arc … the edge won 57% of reps at 1.8s".
- **Compensates for:** B3's straight-line ring point.
- **Grounding:** design, on top of the NFL ring.

**B10. `PASS_SET_GIVES_GROUND = False`** (1625), `setCap = a.x`
- See Off flags. When off, `setCap` is infinite, so the ring and path-crossing points can be in front of him. Other branches cap at `a.x` themselves (B6, B7).

**B11. `TACKLE_MIRRORS_EDGE = False`** (1609, branch 1434)
- See Off flags.

**B12. `protectorFacing`** (1146), with facing speed costs (`FACING_BACKWARD` 0.45, `FACING_LATERAL` 0.60, `FACING_ONLY_WHEN_HELD = True`)
- **What it does:** A protector faces his man, else the nearest free rusher (never more than ~100° back), else downfield. Because the job holds his hips, moveToward caps speed by `facingFactor`.
- **Symptom fixed (owner, 2026-09-24):** the RB turned his back on the rush to get to his set.
- **Grounding:** design. The facing curve's backpedal/shuffle shares are numbers given in the code without a measurement cited at 212-216.
- **Interacts with:** B7/B8 (see the facing note under B7), `bodyExtent` (a held-hips man is square-shouldered, so he can't squeeze).

**B13. Alignment: `OL_OFF_THE_BALL = True`, `OL_SNAP_DEPTH` (C 0.4, G 1.0, T 1.2), `INLINE_END_DEPTH = 1.2`** (11804-11806); **`LINE_SPLIT = 0.69`** (48)
- **What they do:** Snap depths and splits for the line.
- **Symptoms fixed (2026-09-30, BDB 2023 medians):**
  - Stagger: the neutral zone had sat in front of the offense, so "DL to QB ~7.0 yards against the NFL's ~5.5".
  - Split: "the pocket was 1.4 yards too wide … edge share of pressure 26 / 48% (NFL 62)".
- **Grounding:** NFL tracking.
- **Interacts with:** B6 (`laneY` is the alignment width), `POCKET_EDGE_OUTSIDE`.

---

## C. The engaged pass blocker (`PassBlock.target` once he has his man)

**C1. `PASS_BLOCK_TUG_OF_WAR = True`** (1667; target branch 1327; engagement branch 16265; contact 15039; sack contest 8103/8241)
- **What it does, four parts:**
  1. **No release on a won rep.** `_rushMoveWins` no longer sheds; the `continue` at 16273 skips the shed path, so `PASS_SHOULDER_PAST` and `SHED_REENGAGE_SECONDS` no longer apply to dropback rushers.
  2. **A won move sets `blocker.handsOffUntil = clock + blocker.reaction`.** For that beat, `resolveContact` runs with `hands=False` (no Coulomb friction).
  3. **Recovery.** If the blocker is less than 2·BODY_RADIUS (0.7 yd) in front of his man along the man→passer line, he targets the spot 0.7 yd in front of the man toward the passer.
  4. **`_freedByTheBlock`.** The engaged rusher gets a free hand in the QB tackle contest when the hands are off, OR when the blocker is ≤ BODY_RADIUS in front of him along the rusher→carrier line. Otherwise the old `_handFree` grip roll applies.
- **Symptom fixed (owner, 2026-10-05, "blocks are basically a tug of war"):** at first pressure the rusher has a blocker in arm's reach "68% of the time in the NFL and 20% in the sim", with half to three quarters of those "engaged with nobody".
- **Measured after (commit 3886f32 / build plan):** sacks 5.7% (NFL 7.0), pressure 27.6 (35), pressure-to-sack 20.5% (20).
- **Still open:** the nearest blocker is BEHIND the rusher at pressure 65% (NFL 38%); scrambles ~0%; `test_pocket.testNoBlockHoldsForever` now fails.
- **Compensates for:** the shed/re-engage model (`_rushMoveWins` releasing plus `SHED_REENGAGE_SECONDS`).
  - It is a re-try of "the ride", which the build plan records as built and REVERTED three ways ("sacks 9.5 -> 2.1%" etc.) because "engaged is the whole contact law". `handsOffUntil` and `_freedByTheBlock` are the pieces added this time to give the rusher back the freedom the ride took away.
  - Part 3 (recovery) compensates for the anchor (C2) leaving the blocker standing while his man passes him.
- **Grounding:** NFL tracking for the diagnosis, owner's description for the behaviour. Sacks and pressure were checked after.
- **Interacts with:** C2, C4 `_holdBlocks`, G1 friction, H1 `_freedByTheBlock`, A11, F1.
- **Gaps:**
  - `handsOffUntil` is honoured only in the pairwise `resolveContact` path. Grouped double-team pairs (`resolveGroupContact`, no `hands` argument) keep full friction during a won move.
  - `_holdBlocks` does not check `handsOffUntil`. The pair is still drawn back to reach and shares separating momentum during the "hands off" beat.

**C2. `PASS_BLOCK_ANCHORS = True`** (1611; 1338; `settingUp`, 1393)
- **What it does:** Engaged, his reference becomes where the man IS, not the forward projection, and the ring, race and path branches are switched off. The final aim is the man's body plus a 0.455 yd step toward the passer, so in practice he presses into the man.
- **Symptom fixed (2026-09-29):** `blockSpot` projected the rusher deep, so "an engaged centre aimed behind his own quarterback (-11.5 with the passer at -9) … the pocket caved in from the middle on 90% of pressures". The `settingUp` gate: "a lineman whose man had not yet reached the pocket's edge kept backing toward it with the rusher on him".
- **Compensates for:** B1 `blockSpot` projection, and B3 ring left in force after contact.
- **Grounding:** design.
- **Known side effect (build plan 2026-10-05):** "the sim's interior does not give ground during the rep at all (guards and centre 2.3-2.9 deep at 3.0 s, NFL 4.1-4.7) … inside blocker standing (-0.1 yd/s, NFL +1.1)". C3 (off) was built to correct this.
- **Note:** for an edge man, B6 still returns before the anchor's fall-through, so tackles ride back rather than anchor.

**C3. `PASS_BLOCK_GIVES_GROUND_TO_THE_RING = False`** (1668, 1347)
- See Off flags. Built 2026-10-05 to undo C2's side effect.

**C4. `PASS_MIRROR_BY_FEEL = True`** (6549) and `BLOCK_MIRROR_BY_FEEL = True` (6548), used at 14838
- **What it does:** An engaged PassBlock or ProtectPocket recomputes its target every slice, not only on its reaction clock.
- **Symptom fixed (2026-09-29):** "88 of 120 pressures were rushers still engaged but BESIDE their blocker, having slid round his shoulder between two of his looks".
- **Earlier history:** pass blockers had been excluded because re-aiming at the projection made them chase ("sacks 7.2% -> 8.7%").
- **Compensates for:** the reaction-clock decision model. It is only safe because of C2 (anchor).
- **Grounding:** design.
- **ProtectPocket was not given the anchor (D5)**, so the condition the comment says made re-aiming safe does not hold for backs.

---

## D. `ProtectPocket` (backs, TE/H-back in protection) and `CheckRelease`

**D1. Fields `depth = 1.6`, `lean = 0.45`, `maxDrift = 3.2`** (1724-1726)
- **What they do:** He sets 1.6 yd in front of the passer's launch point, leans 45% toward the nearest free threat, and the lean is capped at 3.2 yd from his home.
- **Symptoms fixed (owner, 2026-09-01, "a back does not chase a man"):** a full depth lean put him "3.7 yards in front of the passer". Damping depth instead "left him too deep to reach a blitzer at all".
- **Grounding:** design. The values are not attributed to a measurement.

**D2. Launch-point depth** (1790)
- **What it does:** `qx = min(qx, los − dropDepth)` from the play call.
- **Symptom fixed:** the back "walked UP to the line while the passer went back".
- **Grounding:** design.

**D3. `_home`: an inline man sets with his tackle; a back sets on the passer's hip** (1744)
- **What it does:**
  - On the line (`INLINE_DEPTH`): `(min(tackle.x, los − EDGE_SET_DEPTH), tackle.y ± POCKET_EDGE_OUTSIDE)`, with `EDGE_SET_DEPTH = 1.5` and `POCKET_EDGE_OUTSIDE = 1.6·LINE_SPLIT`.
  - Otherwise `(qx + 1.6, qy ± POCKET_HIP_YARDS)` (1.5). His side is chosen away from the other protectors.
- **Symptoms fixed (owner, 2026-09-24):** protectors "crowd around the QB … 0.34 yards off the passer's line and 1.07 from each other, engaged on 4% of looks". A fixed-yard edge spot gave "sacks 1.8% -> 7.8%". The side rule: "the left three-technique 21 of 37, the free linebacker 7".
- **Grounding:** design.

**D4. In-call branch (`mineByCall`)** (1817)
- **What it does:** With `INLINE_PROTECTORS_IN_CALL`, the aim is `blockSpot(called man)` plus a 0.455 yd step toward the launch point.
- **Missing pieces:** no ring, race, edge-set or anchor logic.

**D5. Engaged branch** (1801, under `BLOCK_AS_IMPEDIMENT`)
- **What it does:** The aim is `blockSpot(man)` (the forward projection) plus the step toward the passer.
- **Symptom fixed:** a back "standing on his landmark while the rusher he is engaged with walks around him".
- **Missing pieces:** there is no `PASS_BLOCK_ANCHORS` equivalent and no tug-of-war recovery branch. That is the exact projection C2 removed for linemen, and with C4 it is re-aimed every slice.

**D6. Free-rusher lean filter** (1834)
- **What it does:** He leans only toward free, unclaimed RushPassers within `PENETRATION_DEPTH` (5.0) of the line. The nearest is measured from his own spot.
- **Grounding:** design (avoiding "engaging a linebacker who was still behind his own front").

**D7. The back's engagement** (`_resolveEngagements`, 16300-16342)
- **What it does:** The back engages the free rusher nearest the QB inside **`ENGAGE_RADIUS*3.0` = 3.6 yd**, gated by `_canStillBlock` and `_seesToBlock`, not while the ball is in flight, and not one claimed by the line. Then `_collide`.
- **Inconsistency:** linemen engage at arm's reach (E2), the back at 3.6 yd. `_holdBlocks` then pulls the pair to reach.
- **Grounding:** history only ("a five-man blitz … sacked LESS than a four-man rush (10.5% against 12.8%)" — that was the origin of the "free runner stays free" rule now overridden by A11).

**D8. `CheckRelease`** (1868), with `CHECK_RELEASE_WIDTH = 2.5`
- **What it does:** He protects until both (a) his reaction time has passed and the passer is at his drop (`_passerSet`), and (b) no free RushPasser is within `PENETRATION_DEPTH`. Then he releases. Once he has engaged, he stays in.
- **Symptom fixed (2026-09-25):** releasing at 0.44s took "pressure-to-sack 0.17 -> 0.26". No outlet meant "30% of throws forced, 11% thrown away".
- **Grounding:** design, checked against outcome rates.

**D9. `SCRAMBLE_KEEPS_PROTECTION = True`** (4571; 14336)
- **What it does:** An engaged protector keeps his man when the QB tucks it.
- **Symptom fixed (Film Room 1139):** "the instant the quarterback tucked it the whole rush came free"; scramble yards 9.4 -> 10.0.
- **Grounding:** design.

---

## E. Forming the engagement

**E1. `_pairTheLine`, pass branch** (15867)
- **What it does:** OL only. Rushers must be on the line, a RushPasser or FillGap, and not `unblocked`. Nothing pairs once the ball is in the air. Uses `_protectionPairs`. Each pair needs `_canStillBlock`, `_seesToBlock` and no `_reengage` bar.
- **Symptom fixed (docstring):** the earlier greedy pairing left "the EDGE … unblocked on every snap … came home in 1.50s".
- **Grounding:** design.

**E2. `PASS_ENGAGE_AT_CONTACT = True`** (1702; 15978)
- **What it does:** A pass block forms only when the swept closest approach is within `reachBetween`. Before this, 4.8 yd at the snap was enough.
- **Symptom fixed (2026-09-29, NFL tracking):** "first contact on an edge block at a median 1.2s, inside 0.8s -- ours at 0.0". Forming at the snap, "a tackle kicking back to his set pulled his rusher back with him".
- **Compensates for:** `_holdBlocks` (G5), which keeps engaged pairs within reach, combined with the retreating sets of B3-B9.
- **Grounding:** NFL tracking.
- **Side effects it created:** called-but-untouched rushers look free, which A11 then corrects. Contact now happens at speed, which made `BLOCK_IMPACT` (G2) necessary.

**E3. `reachBetween` / `pressingInto` / `ARM_REACH_MIN 0.40` / `ARM_REACH_MAX 0.65` / `ARM_REACH_ALWAYS 0.15` / `ARMS_ALWAYS_OUT = True` / `BODY_RADIUS 0.35`** (6742, 6789, 11906-11916, 1677)
- **What they do:** Reach is two bodies, plus each man's arms in proportion to his press into the other, plus 0.15 always out.
- **Symptom fixed (2026-10-01/02):** narrowing the body from 0.5 to 0.35 cost reach. "run ypc 5.54 -> 7.99", and "-1.05 of the 1.6 ypc" came from arms shrinking off-press.
- **Grounding:** body width is "measured". The arm split is a design choice made to restore body+arms reach.
- **Interacts with:** E2, G5, `_resolveContacts` armsOn, H1.

**E4. `_canStillBlock` with `BEATEN_TOLERANCE = 0.6`** (15624; 13305)
- **What it does:** A blocker cannot engage a rusher more than 0.6 yd deeper (in x) than himself, or one in `_beaten`.
- **Symptom fixed:** "the stronger front reached the passer in 4.50s and the weaker one in 3.75s" (re-take loop). It is measured in x because straight-line distance read a wide edge as already beaten.
- **Grounding:** design.

**E5. `_seesToBlock`** (15600)
- **What it does:** He must see the man (`canSee`), or have him within `SIGHT_NEAR` at closest approach.
- **Origin:** owner, 2026-09-24, "make pick-up require seeing him".
- **Grounding:** design. Interacts with A7.

**E6. `BLOCK_IMPACT = True`** (1701), with `_collide` (15731)
- **What it does:** When a block forms, the closing speed along the normal is shared by mass (inelastic).
- **Symptom fixed (2026-09-29):** once engaged at contact, "a rusher arriving at a run went straight through a set lineman: inside blocks beaten 70% at 1.4s, sacks 30%".
- **Compensates for:** E2 (engaging at speed). `resolveContact`'s own arrival impulse only fires on the swept entry slice.
- **Grounding:** physics.
- **Side effect:** a moving blocker is driven back on impact, which B8 then corrects.

---

## F. Ending (or not ending) the engagement, and the rush rep

**F1. `RUSH_MOVES = True`** (1612), `_rushMoveWins` (15762), `RUSH_BEATEN_PER_REP = 0.042`, `RUSH_REP_SECONDS = 2.0` (1698-1699)
- **What it does:** On each rusher reaction tick after contact (the first tick is spent reading the set), the move succeeds with probability p = 1 − exp(−rate·ratio·reaction).
  - rate = −ln(1 − 0.042) / 2.0.
  - ratio = `escapeDrive(rusher)` / `blockHold` (summed over all blockers on him).
  - ×topSpeed ratio if he is outside the blocker in |y| (speed rush).
  - Under the tug of war a win only sets `handsOffUntil`. Otherwise (seam rushers, kick cover) it is a shed.
- **Symptom fixed (2026-09-29):** the geometric shed rolled from contact, giving "0.55 sheds a dropback (~14% of reps) at a median 1.7s, against … 4.2%".
- **Compensates for:** the geometric grip-roll shed.
- **Grounding:** NFL (PFF) rate, "as a reference like the pocket's size". The rep length comment cites "NFL contact ~0.8s, throw ~2.8s".
- **Build-plan finding:** a sim block gets EASIER to hold after 2 s while the NFL's gets harder ("Sim edge 6 / 25 / 11 / 9% … NFL 19 / 21 / 32 / 36%"). A constant per-reaction hazard has no wear term.

**F2. `PASS_SHOULDER_PAST = True`** (1620), `_shoulderPast` (15798)
- **What it does:** A fact rather than a roll: the rusher has shed once he is level with or past the blocker along the blocker→passer line.
- **Symptom fixed (2026-09-29):** "72 of the 76 pressures by an engaged rusher had him BETWEEN his blocker and the passer".
- **Compensates for:** F1, which made a won move the only way off.
- **Current status:** with `PASS_BLOCK_TUG_OF_WAR` on, this release is skipped for dropback rushers (the `continue` at 16273). It still governs FG seam rushers and kick-cover releases, and `_joinDoubleTeams` uses it to refuse a join. Its role on dropbacks moved to C1 part 3 (recovery) and part 4 (`_freedByTheBlock`). Those use different geometry: a 0.7 yd threshold on the man→QB line, and 0.35 yd on the rusher→carrier line, against 0 on the blocker→passer line.

**F3. `SHED_REENGAGE_SECONDS = 0.75`** (6559), `_reengage`
- **What it does:** Bars a blocker from re-taking a man he just lost.
- **Origin:** `_canStillBlock` / the 13306 note. The positional guard was "nearly unreachable" for the pass rush; "7 of 371 arrivals" came from the four rated linemen.
- **Current status:** on dropbacks it is now set only by `_intoHisPasser` (F4), a helper's drop-off (A8), and screens. The build plan blames it for the pre-tug "free last yard": "half to three quarters … not engaged with anybody". That is why C1 removed it from the rep.

**F4. `_intoHisPasser` release** (15470; `PASSER_CONTACT_SLACK = 1.05`)
- **What it does:** A block whose blocker is pressed against his own passer is ended (and barred for 0.75 s).
- **Symptom fixed:** with bodies, "the pair stalled a yard short … ended in a throwaway every time and a sack never".
- **Compensates for:** `BODY_COLLISIONS` (G6), which stops a blocker against his own QB.
- **Grounding:** design.

**F5. `_reformEngagements` distance release** (`> ENGAGE_RADIUS*2.5` = 3.0 yd), and `BLOCK_RELEASE_PAST_YARDS` (1.0, overridden to 3.0 under `BLOCK_AS_IMPEDIMENT`)
- **What it does:** The C1 comment says `_reformEngagements` "parts them when they come apart".
- **Doubt:** `_holdBlocks` (G5) pulls every mutual pair back to `reachBetween` (~1.0-1.7 yd) after every slice, so as far as I can read, a mutual pass-block pair can never reach 3.0 yd. The distance release would then never fire for primary blocks; one-sided helpers are not held. I did not run anything to confirm this. The build plan's failing `testNoBlockHoldsForever` is consistent with it.
- **The ball-past release** needs the QB 3 yd upfield of the rusher, so it is effectively a scramble rule only.

**F6. `_beaten`** (decayed in `_advanceClock`)
- **Scope:** written only by `SEAM_SPLIT` (FG). It is read by `_canStillBlock`, `claimedByTheLine` and `_givesWay`. Effectively inert on dropbacks.

**F7. `SHED_BY_POSITION = False`, `SHED_RECOVERY_SECONDS`, `SHED_STRIDE`**
- **Scope:** run and release mechanics. They do not touch the dropback rep under the tug of war, except `SHED_RECOVERY` via the ball-past release.

---

## G. Contact physics a pass block runs on

**G1. `resolveContact`** (7074)
- **What it does:** A swept arrival impulse (mass-weighted common normal velocity, paid once, `SWEPT_CONTACT = True`). Then each man's normal drive is replaced by a brace of `mass·acceleration·blockRating/80·pressingInto`, and the pair accelerates by the difference. Then tangential Coulomb friction, `CONTACT_FRICTION · |N|`.
- **Measured origins:**
  - The impulse every slice was "a RATCHET … sacks 1.04% -> 19.88%".
  - The brace is "the correction that made the block work": the rusher "closed 1.23 yards a round".
  - `blocking` was added so the attribute is not inert.
  - Friction rides the transmitted normal force (a bug fix).
- **Grounding:** physics. The one free parameter is `CONTACT_FRICTION = 0.40` (96), described as "a property of a grip rather than a rate of an outcome", with no measurement cited.
- **`hands=False` (C1)** sets friction to 0.

**G2. `CONTACT_FOOTING = True`** (1700), `_footing` (7058)
- **What it does:** A forward push fades as v → top speed. A man carried backward braces at min(grip/drive, `MOMENTUM_DECEL_MULT` 1.6) × his drive, at least 1×.
- **Symptom fixed (2026-09-29):** a rusher carrying a retreating centre at 4 yd/s pushed as hard as from rest, and "the pocket caved from the middle". The 1.6 ratio cap exists because grip alone "let a badly beaten blocker … brace at twice his own drive and become a wall".
- **Compensates for:** the side effect of retreating sets (B) plus the impulse; the cap in turn limits its own side effect.
- **Grounding:** physics. The 1.6 is the engine's braking ratio.

**G3. `CONTACT_ONE_WAY = True`** (1641)
- **What it does:** Only the part of a man's drive INTO the other is replaced by his brace; driving away is his own.
- **Symptom fixed (2026-09-30):** "a tackle riding an end back had his backward drive deleted … the end covered 1.6 yd/s after contact against the NFL's 3.4".
- **Compensates for:** the brace (G1) taken both ways. It enables B6's ride-back.
- **Grounding:** physics, checked against NFL closing speed.

**G4. `DOUBLE_TEAM_ONE_BODY = True`** (1672), `resolveGroupContact` (7269)
- **What it does:** Two or more blockers press as one body against a man who braces once. Their momentum along the line is equalised. In pass protection the line of the block is the FIRST blocker's (the `primary`).
- **Symptoms fixed:** the defender's legs were counted twice. The pair-centre line gave a traced play-14 nose escape. Unequal post-collision speeds "backed straight out of reach".
- **Compensates for:** pairwise resolution of doubles, and `_collide` firing sequentially.
- **Grounding:** physics.
- **No `hands` parameter**, so C1's handsOff does not reach doubles.

**G5. `_holdBlocks`** (15824), with `HOLD_SHARES_MOMENTUM = True` (2818)
- **What it does:** After movement, a mutual pair beyond reach is pulled back to reach (mass-weighted), and the separating normal velocity is shared.
- **Symptoms fixed:** "a 'blocked' man could simply walk round his blocker". Without momentum sharing, a held corner reached "7.8 yd/s while his receiver hung on at 3.5".
- **Grounding:** physics. HOLD_SHARES_MOMENTUM was measured on the run, and its comment says passes were unchanged ("sacks 4.9% -> 5.0%").
- **Interactions:** this is why E2 was needed (formed at the snap, the hold dragged the rusher back with the retreating tackle). It is probably why F5's distance release is unreachable. It ignores `handsOffUntil`.

**G6. `BODY_COLLISIONS = True`** (6932), `resolveBodies`, `BODIES_SLIP = True`, `bodyExtent`, `BLOCKS_ARE_WALLS = True` (11089)
- **What they do:** Unengaged men can't overlap; incidental contact slips rather than carries. A man whose hips are held (a pass blocker) is square-shouldered. Nobody passes between a blocker and his man.
- **Why they exist:** a pass-protecting back walked through his QB. `BLOCKS_ARE_WALLS` was a run fix (Film Room 1410, 17% of carries).
- **Pass blocker effects:** the blocker cannot pass through his own QB, which creates the F4 problem. `_steerAround` skips blockers for defenders (16, ~15117).
- **Grounding:** design/physics.

**G7. `dragOn`** (7349)
- **What it does:** The engaged man is not counted as traffic, to avoid double-charging with `resolveContact`. Other blockers in a rusher's path still cost him (`DRAG_MAX` 0.249 under impediment, `DRAG_ACTIVE` 2.18).
- **Note:** the drag constants were fitted against both phases ("sacks 6.18% -> 0.21%" when fitted on the run alone).

**G8. Strength terms**
- `blockHold = mass·accel·blockRating/80`.
- `escapeDrive = mass·accel·(power+agility)/2/80`.
- `blockRating = blocking × BLOCKING_POSITION_SCALE` (ol 1.00, te/hb 0.93, rb 0.85, wr 0.70, qb 0.62).
- `MASS_BY_SLOT` (ol 315, dl 295, te 250, hb 245, de 250, lb 240, rb 215…).
- **Grounding:** the scale is a design fix for a "blocking carries NO positional signal" finding. Mass "what the positions weigh".
- **Note:** `escapeDrive` is a different function from the defender's brace (which uses `blockRating`), so the rep contest and the push contest weigh different attributes.

**G9. Engagement-wide constants:** `ENGAGE_RADIUS = 1.2` (13026; ×4 pairing/help radius, ×3 back pickup, ×2.5 release distance), `PENETRATION_DEPTH = 5.0`, `SECOND_LEVEL_DEPTH = 2.5` (defines `onTheLine`).

---

## H. Where the blocker meets the sack

**H1. `_freedByTheBlock`** (8241) and `_handFree` (8256), with `GRIP_BREAK_RATE = 1.0`
- **What they do:** In `contestCarrier` against the QB, an engaged rusher in reach may attempt only if freed (C1 part 4) or if he wins the grip roll `GRIP_BREAK_RATE·escapeDrive/blockHold` per second.
- **Origins:** owner, 2026-09-23 (blocked men arm-tackling freely), and 2026-10-05 ("there still needs to be a degree of freedom won by the defender").
- **Grounding:** design.
- **Interacts with:** C1, G5, `PHYSICAL_SACKS` (initiative.py 1714, on: "pressured dropbacks ended in a sack 33% … against the NFL's 18%").

## I. Attribute plumbing (`initiative.py`)
- **OL:** when `offense['protection']` is given (or averaged from per-rusher `blocker`), every OL slot gets `blocking = power = agility = prot` (initiative.py:431). The comment: "writing only power and agility is how protection stopped mattering the FIRST time".
- **Rushers:** `power = speed = blocking = rating` (402). `agility` is NOT written, so it stays at its default. Rusher `escapeDrive` and acceleration therefore use a default agility; I did not check what that default is in every harness.
- **`BLOCK_RATING = 75.156`** (13087) has no reader in `field_state.py` (grep finds only its definition). Looks dead.

## J. FG-only rules that share the pass-rush code
`SEAM_CONTACT`, `SEAM_WEDGE`, `SEAM_SPLIT` (1674-1676; `_resolveSeams`), the `handsIn` / `chestToChest` reach exceptions, and `_beaten`. A `RushPasser` with a `seam` is excluded from the tug of war (16266), so it still sheds via F1/F2.

---

## Compensation chains

1. **The projection → anchor → interior-doesn't-retreat chain**
   - `blockSpot` (B1) projects the rusher forward, so an engaged centre backs past his QB.
   - → `PASS_BLOCK_ANCHORS` (C2): engaged, aim at where the man is.
   - → re-aiming every slice becomes safe, so `PASS_MIRROR_BY_FEEL` (C4) is turned on to stop rushers sliding round between looks.
   - → the anchor makes the interior stand still (2.3-2.9 yd deep vs NFL 4.1-4.7; −0.1 yd/s when beaten vs +1.1).
   - → `PASS_BLOCK_GIVES_GROUND_TO_THE_RING` (C3, OFF) → sacks 5.7 → 10.3%, because the passer stops at his drop.
   - → `QB_DROP_TIMED` (OFF) → sacks 19.6%, because the passer's decision clock runs from his set.
   - → `POCKET_STEP_IS_A_BODY` (OFF) → sacks 9.1%, because the big slides were hiding the free last yard.
   - The build plan states these "move together".
   - Separately, the tug-of-war recovery spot (C1 part 3) exists because the anchored blocker gets passed.

2. **The wall → ring → set-placement chain**
   - Blocks at the line made a wall (rusher 7.0 → 10.7 yd from the passer).
   - → the ring (B3).
   - → ring centred on the passer is too late for tackles → `PASS_VERTICAL_SET` (B4); launch-point centring for everyone (`PASS_RING_ON_LAUNCH`) was tried and is OFF.
   - → the ring's straight-line point is inside the edge arc → `PASS_SET_ON_HIS_PATH` (B9).
   - → the diagonal retreat to the ring is never square → `PASS_SET_GIVES_GROUND` was tried and is OFF (sacks 11 → 14%) → `PASS_SET_RACE_TO_PATH` (B7).
   - → "first reachable point" re-created the wall (pressure 12%) → the "deepest" point.
   - → backpedalling into contact → `PASS_SET_BEFORE_CONTACT` (B8), with the edge-only arrival fallback.
   - → the tackle stepped into the end's lane → `TACKLE_MIRRORS_EDGE` tried and OFF (sacks 4 → 9%) → `EDGE_SET_ON_HIS_LINE` (B6), plus its `across` and `lead` patches.
   - → the deep kick-back loses sight of the end → `PASS_KEEPS_AN_UNSEEN_MAN` (A7).

3. **The engage-at-contact chain**
   - `_holdBlocks` (G5) plus snap engagement dragged the rusher back with the retreating tackle.
   - → `PASS_ENGAGE_AT_CONTACT` (E2).
   - → engagement now happens at speed, so rushers ran through set linemen (sacks 30%) → `BLOCK_IMPACT` (E6).
   - → a moving blocker loses the impact → `PASS_SET_BEFORE_CONTACT` (B8).
   - → impact plus the even brace let a rusher carry a retreating centre → `CONTACT_FOOTING` (G2), with its 1.6 cap to stop a beaten blocker becoming a wall.
   - → the brace deleted the tackle's backward ride → `CONTACT_ONE_WAY` (G3).
   - → called-but-untouched rushers looked free to the back → `BACK_TAKES_THE_FREE_MAN` (A11).

4. **The shed chain**
   - The geometric grip-roll shed fired from contact (~14% of reps).
   - → `RUSH_MOVES` with the PFF 4.2% rate (F1).
   - → the only way off became a won move, and rushers worked round while still "engaged" → `PASS_SHOULDER_PAST` (F2).
   - → released men plus `SHED_REENGAGE_SECONDS` (F3) gave a free last yard (blocker in reach 20% vs NFL 68%).
   - → "the ride" (built and reverted three times) → `PASS_BLOCK_TUG_OF_WAR` (C1), which bypasses F2 and F3 for dropbacks.
   - → to keep sacks possible: `handsOffUntil` and `_freedByTheBlock`.
   - → `_holdBlocks` keeps the pair together → "no dominant line ever breaks down" (`testNoBlockHoldsForever` fails), and blocks get easier to hold after 2 s, against the NFL getting harder.

5. **The double-team chain**
   - Strictly 1-on-1 blocks → `PASS_DOUBLE_TEAMS` (A8).
   - → a defender's legs were counted twice → `DOUBLE_TEAM_ONE_BODY` with the primary's line (G4).
   - → sequential `_collide` left the members at different speeds → velocity equalisation inside G4.
   - → a helper beside the first blocker read as "past" → the helper ignores his own shoulder-past.

6. **The bodies chain**
   - `BODY_COLLISIONS` (G6) stopped a blocker against his own QB, so the pair stalled into throwaways → the `_intoHisPasser` release (F4).

7. **The protection-call chain**
   - Greedy nearest-to-passer pairing left the edge unblocked → lane order.
   - → spare always on the right → the side-away rule.
   - → a guard on an outside end → tightest-pairing cost (A1).
   - → TE/H-back left out → `INLINE_PROTECTORS_IN_CALL` (A2).
   - → the 3-4 OLB → `PROTECTION_COUNTS_THE_LINE` (A3).
   - → droppers in the call → `PASS_BLOCK_RELEASES_A_DROPPER` (A4).

## Off flags still in code

- **`PASS_RING_ON_LAUNCH = False`** (1603): the ring centred on the launch point for all. The interior "bolted back" (centre 4.5 yd deep in the first second) and the rusher carried the pair on. It survives only as the edge-man branch, `PASS_VERTICAL_SET`.
- **`TACKLE_MIRRORS_EDGE = False`** (1609): the tackle mirrors the end's width. The pair drifted to the sideline and the interior gap opened: "62 of 400 pressures by inside rushers nobody blocked, against 5; sacks 4% -> 9%". The branch code is still there (1434).
- **`PASS_SET_GIVES_GROUND = False`** (1625): set spot never in front of him. "Right on the tape" but sacks 11 → 14%, because the diagonal retreat is met from the side. Superseded by `PASS_SET_RACE_TO_PATH`. The `setCap` plumbing remains.
- **`PASS_BLOCK_GIVES_GROUND_TO_THE_RING = False`** (1668): engaged interior gives ground to the ring. Interior depth improved, but sacks 5.7 → 10.3% because the passer stops at his drop. Off "until the passer keeps dropping".
- **`QB_DROP_TIMED = False`** (1690) and **`POCKET_STEP_IS_A_BODY = False`** (1697): passer-side flags in the same chain. Sacks 19.6% and 9.1% respectively.
- **`SHED_BY_POSITION = False`** (6558): run-play positional shed (3.33 → 3.09 ypc).
- **`ENGAGE_AT_REACH = False`** (2817): run `LeadBlock` only (3.80 ypc).
- **Not off, but effectively bypassed on dropbacks by `PASS_BLOCK_TUG_OF_WAR`:** `PASS_SHOULDER_PAST`, the dropback use of `SHED_REENGAGE_SECONDS`, and `_beaten`.
- **Dead constant:** `BLOCK_RATING`, defined with no reader.

## Things I noticed while reading (not fixes; unverified ones marked)

1. ProtectPocket has no anchor or tug-recovery branch. Engaged, it aims at the forward projection (the fault `PASS_BLOCK_ANCHORS` fixed for linemen), and `PASS_MIRROR_BY_FEEL` re-aims that every slice.
2. Three different definitions of "past him" are in use:
   - `_shoulderPast`: blocker→passer line, threshold 0;
   - tug recovery: man→QB line, 0.7 yd;
   - `_freedByTheBlock`: rusher→carrier line, 0.35 yd.
3. `handsOffUntil` is ignored by `resolveGroupContact` (doubles) and by `_holdBlocks`.
4. `timeToSetAt` and `timeToCover` (the race to the path) ignore the facing speed cap that actually limits a retreating pass blocker.
5. `EDGE_SET_ON_HIS_LINE` returns before `PASS_SET_RACE_TO_PATH`, so the race's edge-only fallback rarely runs. It also overrides the anchor for engaged tackles.
6. Linemen engage at arm's reach, while backs engage at 3.6 yd.
7. *(Unverified, not run.)* With `_holdBlocks` re-pulling pairs to reach every slice, the 3.0 yd `_reformEngagements` release looks unreachable for mutual pass blocks.
8. Rusher `agility` is not written by `initiative`, yet it feeds `escapeDrive` and acceleration.
9. When the front outnumbers the line, `_protectionCallFor` drops the extra front men by y order via `zip`.
