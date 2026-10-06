# The pass play, audited (2026-10-05)

Owner, 2026-10-05: *"I feel like we're starting to chase our tail again. maybe this points to a more fundamental issue"* —
then *"yes do the audit"*. This document is the review copy: what the dropback is made of today, which rules exist only to
correct other rules, what is grounded in NFL data and what was set to hit a rate, and what a rebuild on one principle per
player would replace. **No engine change comes from this document until the owner has read it.**

The full inventories — every rule, flag and constant with its file:line, value, the symptom it was added for (with the
numbers its comment quotes), its grounding and its interactions — are in the appendices:

- `docs/audit/PASS_AUDIT_BLOCKER.md` — the pass blocker (linemen, backs and tight ends in protection)
- `docs/audit/PASS_AUDIT_RUSHER.md` — the pass rusher (alignment, get-off, path, the block from his side, the sack)
- `docs/audit/PASS_AUDIT_QUARTERBACK.md` — the passer (drop, set, every clock, the read, pressure, pocket, scramble)

They were written by reading the code and its comments at HEAD `c6c6c99`, read-only. Where a finding is from reading
rather than measuring, it says so.

---

## 1. The diagnosis

**The pass play is a stack of rules each added to fix one measured symptom, with every other rule as it then was, and
checked against aggregate rates (sacks, pressure, throwaways, completion).** The comments are honest about it — most rules
quote the rate they were added to move. The consequence is what the last day of work kept running into: the pieces are
tuned against each other, so correcting any one toward real football exposes the error another piece was covering.

Counted from the inventories, roughly:

| | Rules / flags / constants | Grounded in NFL tracking | Set against an outcome rate | Design choice |
|---|---|---|---|---|
| Blocker | ~45 | ~10 (ring size, split, stagger, depths, contact timing, double-team share) | ~8 | the rest |
| Rusher | ~50 | ~8 (split, stagger, wide alignment, PFF beaten rate, contact timing, doubles) | ~12 (drag, arrival radii, escape roll, strip K, impact) | the rest |
| Quarterback | ~60 | ~8 (gun depth, drop depth, scramble pace, tuck room, timed drop paces) | ~10 (throw bar, read-from-set delay, pocket step, away gate) | the rest |

Many "design" rules were also checked against a rate before they were kept. Eight pass-play flags are OFF but still in
the code (`PASS_RING_ON_LAUNCH`, `TACKLE_MIRRORS_EDGE`, `PASS_SET_GIVES_GROUND`, `PASS_BLOCK_GIVES_GROUND_TO_THE_RING`,
`QB_DROP_TIMED`, `POCKET_STEP_IS_A_BODY`, `STEP_UP_AND_RUN`, `THROW_BY_VALUE`), and about ten more pieces are on but dead
or bypassed under the current defaults (`PASS_SHOULDER_PAST` and the dropback re-engage bar under the tug of war, `_beaten`,
`_impeding`, `_survivesPressure` / `ESCAPE_*`, `QB_WINDUP_SECONDS`, the value-branch constants, the 'stand' outcome,
`DEFAULT_THROW_BAR`, `BLOCK_RATING`). The inventories also list six run-side off flags; they are outside this audit.

## 2. The compensation chains

Rule B exists to correct rule A's side effect. The longest chains, merged across the three inventories:

1. **The projection → anchor → frozen interior chain.** `blockSpot` projects the rusher forward, so an engaged centre backed
   past his own passer → `PASS_BLOCK_ANCHORS` (engaged, aim at where the man is) → that made re-aiming safe, so
   `PASS_MIRROR_BY_FEEL` → the anchored interior never gives ground (2.3-2.9 yards deep at 3.0 s against the NFL's 4.1-4.7) →
   `PASS_BLOCK_GIVES_GROUND_TO_THE_RING` (off: sacks 10.3%, the passer stops at his drop) → `QB_DROP_TIMED` (off: sacks 19.6%,
   his decisions start at his set) → `POCKET_STEP_IS_A_BODY` (off: sacks 9.1%, the big slides were hiding the free last
   yard).
2. **The wall → ring → set-placement chain (blocker).** Blocks at the line made a wall → the 4.5-yard ring → too late for
   tackles → vertical set (launch-point ring for all tried, off) → the ring point sat inside the edge arc → set on his path
   → a diagonal retreat is never square (`PASS_SET_GIVES_GROUND` tried, off) → race to the deepest reachable point → he
   backpedalled into contact → set before contact → the tackle stepped into the end's lane (`TACKLE_MIRRORS_EDGE` tried,
   off) → `EDGE_SET_ON_HIS_LINE` plus its `across` and `lead` patches → the deep kick lost sight of the end →
   `PASS_KEEPS_AN_UNSEEN_MAN`. **Nine rules to say "stay between your man and the passer".**
3. **The contact chain (both sides).** Frozen pairs lifted (sacks 36.75%) → rigid normal constraint → going round became
   free → friction → the arrival impulse ratcheted (sacks 19.88%) → paid once → the pocket caved from the middle → footing
   (capped, or a beaten blocker became a wall) → the tackle's ride was deleted → one-way contact → blocks formed at the snap
   bought depth → engage at contact → rushers ran through set linemen (sacks 30%) → `BLOCK_IMPACT` → a moving blocker lost
   the impact → set before contact. Plus: bodies stalled pairs against the passer → `_intoHisPasser` release.
4. **The shed chain.** A geometric grip shed fired from contact (~14% of reps) → `RUSH_MOVES` at PFF's 4.2% → moves were the
   only exit, so rushers worked past while "engaged" → `PASS_SHOULDER_PAST` → released men plus `SHED_REENGAGE_SECONDS` gave a
   free last yard → the ride (built and reverted four ways) → `PASS_BLOCK_TUG_OF_WAR` → no way to sack → `handsOffUntil` +
   `_freedByTheBlock` → `_holdBlocks` keeps every pair together, so a dominant line never breaks down.
5. **The sack-decision chain.** Arc + protection constant → field arrival → escape roll → the forced throw siphoned sacks →
   escape re-derived → per-round escape gave 71% pressure-to-sack → second-effort penalty → second-rusher sacks 40% →
   `PHYSICAL_SACKS` → the pile alone barely stripped → strip on first contact → over-stripped → `SACK_STRIP_K` re-anchored →
   physical sacks gave 44% pressure-to-sack → `POCKET_MOVES` with 1.5-yard slides standing in for the old 72% escape.
6. **The passer's clock chain.** Sprint drop → set at ~0.3 s → reading from the set let the ball out ~1 s early (sacks 1.8%)
   → first read pushed one read past the set → it read before routes broke → `READ_WAITS_FOR_BREAK` pauses the set clock
   rather than moving the set.
7. **Throwaways.** Throwaways ran 3:1 over sacks → `PASSER_AWAY_MIN_HELD` (no throwaway until 1.2 s after the set) + the
   reckless 'stand' band — and 'stand' turns out to have no consumer on the live path.
8. **The scramble and tuck chain (quarterback).** Five rules in sequence (run-through, drift share, climb, depth cap,
   non-sticky chase), then five more after the tuck (to the edge, turn up, read ground, sideline lean, slide when all ways
   shut), each correcting the one before.

## 3. Defects found while reading (not design debates)

These are wrong regardless of what the rebuild looks like. Marked *unverified* where the auditor read but did not run.

1. **Every quarterback's reaction is the neutral 0.325 s.** `Actor.reaction` is set in `addActor` before the passer's
   attributes are written, and never recomputed, so instinct does not reach the cadence of his escape, pocket-move and slide
   decisions (his read SPEED does use instinct, through a different path).
2. **A rusher is one number pretending to be a player.** His rush rating becomes his `power`, `speed` and `blocking` — so
   his mass, top speed, push, hand-fighting, escape drive and speed-rush ratio all move together — while his agility,
   instinct and tackling come from a separately drawn profile (in the harness, a different random player). His `agility` is
   never written at all.
3. **`FRONT_GETOFF_SHARE = 0` zeroes the down linemen's reaction for everything**, not only the get-off it was meant for: a
   lineman "reads the set" in 0.05 s and re-rolls his move every 0.05 s, and `ReadPlay(fast)` switches him instantly.
4. **Three definitions of "past him"**: `_shoulderPast` (blocker→passer line, threshold 0), the tug-of-war recovery
   (man→passer line, 0.7 yd), `_freedByTheBlock` (rusher→carrier line, 0.35 yd).
5. **Three pressure clocks feed related decisions**: `POCKET_FEEL` 1.6 s (pocket move), `PASSER_PANIC` 1.10 ± 0.55 (the
   want; `chased` uses it without the poise term), `POCKET_PANIC` 0.9 with vision noise (forced throws). The want's pressure
   read has no vision noise; only the forced-throw read does.
6. **`handsOffUntil` is ignored by double-team contact (`resolveGroupContact`) and by `_holdBlocks`**, so a won move against a
   double does nothing.
7. **`ProtectPocket` (backs, tight ends) has neither the anchor nor the tug-of-war recovery**: engaged, it aims at the forward
   projection the anchor was written to remove, re-aimed every slice.
8. *Unverified:* **`_holdBlocks` pulls every mutual pair back to reach after every slice, so the 3.0-yard release in
   `_reformEngagements` can likely never fire for a pass block.** Consistent with "no dominant line ever breaks down".
9. *Unverified:* **under the tug of war the `_handFree` grip roll (~1.0/s at parity) is a far faster route to a free hand
   than a won move (~0.02/s)**, so the sack's degree of freedom comes mostly from a roll, not from the rusher winning
   anything.
10. *Unverified:* **a near-stationary pocket passer is "stalled" from the moment he is wrapped**, so he goes down ~0.35 s after
    any wrap unless he breaks the grip first — part of the 0.4-0.5 s "first reach to sack" against the NFL's 1.1 s.
11. **`RushPasser.desire 'hands'` (give up the rush, get the hands up) is documented as costing the rush and is wired to
    nothing that moves him** — only to his reaction when batting a ball.
12. **`_protectionCallFor` silently drops front men by y-order when the front outnumbers the line** (`zip`).
13. **`timeToSetAt` / `timeToCover` ignore the facing speed cap** that actually limits a retreating pass blocker (45-60% of
    top speed), so the race to the path is judged with legs he does not have.
14. The `QB_DROP_TIMED` comment's depths assume a 4.6-yard gun catch; the engine catches at 5.0. `SACK_STRIP_K`'s comment
    still describes the retired sack roll. Dead code: `BLOCK_RATING`, `DEFAULT_THROW_BAR` in `_read`, the value-branch
    constants, `_survivesPressure` / `ESCAPE_*`, `QB_WINDUP_SECONDS`, the step-up lane check.

## 4. What a rebuild on one principle per player would replace, and what it must keep

**Keep — grounded in the data or in physics, and not compensating for anything:**
the line split (0.69) and the stagger off the ball; the defensive line depth from body geometry; the wide pass-rush
alignment; the 4.5-yard pocket ring as a *dimension*; contact forming at contact, not at the snap; the contact law itself
(rigid normal, one arrival impulse, Coulomb friction riding the transmitted force, footing, one-way drive) and bodies; the
PFF beaten-rep rate as a reference scale; the NFL double-team shares; the protection call as one shared pre-snap decision;
physical sacks; the throwing motion; the timed release to a receiver's break; the drop paces and depth curve; the scramble
pace and tuck room.

**Replace — the special cases that encode "stay between your man and the passer" or "get to the passer" piecemeal:**

| Player | One principle | Replaces |
|---|---|---|
| Blocker | **Keep my body on my man's line to the passer, as far from the passer as the pocket allows; give ground only as he forces it or as the passer moves.** | The set-placement chain (ring point, vertical set, set on his path, race to the deepest point, set before contact, edge set on his line, keeps an unseen man), the anchor and the tug-of-war recovery, `ProtectPocket`'s separate engaged branch. |
| Rusher | **Get to the passer: run the lane my front gives me, beat the man on me by power (the contact law) or by a move that wins position (not a release), and finish with whatever is free.** | Shoulder-past, the shed/re-engage bar, `handsOffUntil` + `_freedByTheBlock` + `_handFree` as three separate gates to the same freedom, the unused 'hands' want. One definition of "past". A rusher as a whole player, not one rating. |
| Passer | **Drop with the play's timing, read as I drop, and throw on time or answer the pressure I feel.** | Every clock that starts at the set (`held`, the read checkpoints, `PASSER_AWAY_MIN_HELD`, the read wait), the three pressure thresholds (one felt time-to-pressure, with his vision in it), the 1.5-yard pocket slide. |

**One clock:** everything keys off time since the snap and the play's timing (the routes' break times), never off derived
states (set, engaged for N seconds) that move whenever something upstream changes.

**One reference to judge against:** an NFL reference dropback built from the BDB 2023 measures already written
(`tools/nfl_reference/bdb_protection.py --response`, `bdb_qbdrift.py`): every half second, where the passer, each blocker
and each rusher are; when pressure arrives; how the last yard goes; how a block wears; then, last, sacks and pressure.

## 5. Questions for the owner before any engine change

1. **Scope.** Rebuild the dropback as a whole (blocker, rusher, passer, on one clock, judged on the reference timeline), or
   take the three players one at a time with the others held at today's behaviour? The audit argues for the whole: every
   one-at-a-time attempt this week was undone by another player's compensation.
2. **The defects in section 3.** Fix the plain ones first (the passer's reaction, the rusher's attributes, the get-off side
   effect, handsOff in doubles, the dead code) as their own commit, measured, before the rebuild — so the rebuild starts from
   a truthful baseline?
3. **Off flags.** Delete the eight pass-play off flags and the dead paths, keeping their history in the build plan, so the
   code that remains is the code that runs?
4. **What "done" looks like.** The reference timeline as the acceptance test, with sacks/pressure as a check rather than a
   target — agreed?
