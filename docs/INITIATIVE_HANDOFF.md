# Initiative engine — handoff

Written at a deliberate stop, 2026-08-30. **Not shipping for next season** (owner) — synthetic
cards are the next-season priority and need testing first. This is where to pick it up.

Branch **`feature/pocket-checkpoints`**, 63 commits ahead of `next-season`. Nothing on
`development`. Working tree clean, all suites pass.

---

## 1. The state in one table

| module | lines | tests | consumed by |
|---|---|---|---|
| `field.py` | 334 | 19 | `rush`, `field_state`, `initiative` |
| `field_state.py` | 458 | 21 | **nothing** |
| `rush.py` | 356 | 19 | `initiative`, **and the engine** |
| `coverage.py` | 466 | 21 | `initiative`, **and the engine** |
| `initiative.py` | 365 | 23 | nothing (offline composed play) |
| `archetypes.py` | 108 | 8 | the engine (live) |
| `skills.py` | 303 | — | the engine (live) |

⚠️ **THE ENGINE IS UNCHANGED WITH THE FLAGS OFF.** Three touch points in
`floosball_game.py` (lines ~18526, ~18643, ~19231), each a `try/except` around a constant
read. All three default **False**, and none consumes randomness while off — so `git diff`
against the old behaviour is provably empty, not approximately.

```
INITIATIVE_RUSH_ENABLED          = False   # works, improves sacks
INITIATIVE_INTERCEPTIONS_ENABLED = False   # works, improves INTs
INITIATIVE_COVERAGE_ENABLED      = False   # A REGRESSION, leave off
```

## 2. The shipping decision, if it is ever wanted

Measured over 80 games a config against one seed:

| config | sack | throwaway | comp | INT | pts |
|---|---|---|---|---|---|
| real football | 7.0 | 4.0 | 65.0 | 2.30 | 36.0 |
| control | 5.07 | 4.58 | 71.13 | 0.41 | 35.80 |
| rush | 6.60 | 4.09 | 71.55 | 0.48 | 35.61 |
| **rush + INT** | 6.78 | 4.68 | 72.01 | **1.25** | 35.75 |
| + coverage | 6.03 | **2.77** | 70.55 | 0.94 | 39.42 |

`rush + INT` is a genuine gain on two numbers with nothing else moving. ⚠️ It is also a
**hybrid** — initiative results translated into the old engine's shapes — so in the
new-engine plan it is a branch that does not lead anywhere. Ship it once and freeze it, or
leave it off; do not keep investing in it.

## 3. Pick up HERE

**`initiative.py` still invents positions from `rng.gauss` in four places** (lines ~340,
~348, ~355) — where defenders are at the catch, where help is, where blockers are. That was
a placeholder for a field that did not exist. `field_state.py` now exists and is consumed by
nothing.

⚠️ **Until that is fixed every number the composed play produces is partly a property of the
fixture, not the model.** It has already bitten once: the YAC shortfall recorded as a model
gap may simply be invented pursuit geometry.

So step one is **coherence, not features**: re-found `initiative.py` on `field_state`, no new
behaviour, then re-measure everything.

### And it puts a question to nine constants

Each exists BECAUSE there was no field. Each must now answer: does the geometry produce this?

| constant | stands in for | field can produce it? |
|---|---|---|
| `coverage.BREAK_SEPARATION` 1.9 | a break creating space | **yes** — turning cost |
| `coverage.BREAK_READ_RECOVERY` 0.75 | the defender reacting late | **yes** — `REACTION_SECONDS` |
| `coverage.MIRROR_SWING` 0.055 | quickness beating coverage | **yes** — speed + turn cost |
| `routes.SEPARATION_BY_TIER` | deep routes being harder to cover | **yes** — time and distance |
| `rush.RUSH_ARC_YARDS` 12.5 | a rusher's detour | **partly** — needs obstruction |
| `coverage.JAM_*` (4) | contact in the first five yards | **partly** — needs collision |
| `coverage.SEPARATION_SCALE` 0.65 | a pure calibration fudge | should disappear |

If the geometry reproduces them they go. If it does not, that names the physics still
missing, which is worth more than the constant.

### Then, in order

2. **Collision and obstruction.** Players are still POINTS — two can occupy the same
   coordinate (measured: 0.000 yards apart). This is the last physics gap and it is what
   `RUSH_ARC_YARDS` and the jam constants stand in for. Blocking becomes a body in a lane
   rather than an `engagedWith` flag somebody has to set.
3. **Zone coverage in a resolved play.** It works in `field_state` and has never run inside
   a play. It also cannot be retrofitted to the old engine at all, so it is the cleanest
   demonstration of why a new one exists.
4. **Runs, then kicks.** Neither exists. Each is its own model, not a port of passing.
5. **Legibility.** ~40 decisions a play and no work on what a viewer sees. The reveal rule
   is specced in the plan and unbuilt.

## 4. Traps that WILL bite again

⚠️ **ARRIVING IS NOT THE OUTCOME.** Five times so far: a rusher arriving was not a sack, a
defender arriving at the catch point was not an interception, a pursuer arriving was not a
tackle, a blocker arriving was not a block, a rusher arriving did not collapse the pocket.
Every one produced a plausible model measuring 5-10x wrong, and every one was invisible in
its own module's suite. Expect it wherever a body reaches a place.

⚠️ **COMPOSITION IS WHERE THE BUGS LIVE.** Every module passed its own tests before AND
after each of those faults. Validate models TOGETHER before wiring anything.

⚠️ **THE NUMBERS ARE INTERLOCKED — re-derive the SET.** The forced throw took sacks 6.94% ->
3.69% with nothing in the pass rush changed. Calibrating separation dropped completions to
58% and doubled sacks because the throw bar's MEANING moved underneath it. Tune the term the
new layer competes with, not the nearest dial: when the forced throw ate the sacks,
shortening the rusher's arc bought them back and ran pressure to 57%.

⚠️ **SYNTHETIC ATTRIBUTES LIE.** Everything was first tuned against independent gaussians
spanning 55-99. Real compressed attributes are mean 80.6, sd 4.25, range 66-91 — three times
narrower — and they CORRELATE (mean |r| 0.258, speed x agility +0.774). Re-deriving on real
rosters moved the rusher arc 14.0 -> 12.5 and the escape 0.72 -> 0.64.
**`realroster_check.py` is the rate authority.** The synthetic suite asserts SHAPE only.

⚠️ **AND THE ENGINE LIES ABOUT THE HARNESS.** An offline proxy fed real attributes read
18.6% collapsed pockets where the engine read 9.0% for the identical setting — the engine
passes an `effectivePassRush` carrying modifiers the proxy knew nothing about. Anything
calibrating an engine-facing constant has to run the sim.

⚠️ **TWO COLUMNS ARE NOT ON THE ATTRIBUTE SCALE.** `pressure_handling` (mean -0.3, range
-10..+10) and `defensive_talent` (mean -2.8, -15..+10) are SIGNED MODIFIERS. `accuracy` and
`arm_strength` are QB-only and read 0 for everyone else; `leg_strength` is kicker-only.
Defensive attributes are DERIVED (`floosball_player.py:1167+`), not stored.

⚠️ **CHECK WHICH SIDE OF THE CATCH A STATISTIC IS COUNTED FROM.** "~8% of plays gain 20+" is
RECEPTIONS including air yards; 20+ AFTER the catch is ~2-3%. Comparing YAC against a
receptions figure made a model roughly 2x light look 6x light and sent a whole lever sweep
after a number that was never the target.

⚠️ **APPENDING A TEST CLASS BELOW `unittest.main()` MEANS IT NEVER RUNS.** Done three times
in one session, caught each time only by an impossible runtime (`Ran 13 tests in 0.000s`). A
test that silently does not run reads as coverage.

## 5. Known gaps, measured and left

- **Man coverage rests too tight.** An even matchup settles at 0.20 yards where real covered
  separation is 1-3. The depth rule and the late read interact; removing the `max()` from the
  corrective move was tried and is WORSE. ⚠️ The MATCHUPS are right (a faster receiver pulls
  away 0.33 -> 3.48, a faster corner stays attached) — it is the resting value that is wrong.
- **YAC light**: mean 3.30 against ~4.7, 20+ YAC 0.63% against ~2.5%. May be fixture, see §3.
- **Completions 71% against a real 65%**, and the rest of the INT gap. Both sit behind
  `calculateCatchProbability`, which owns what happens to the ball. ⚠️ Openness and catch are
  ONE system: wiring openness alone changes which receiver is selected and almost nothing
  about the outcome, which is why the coverage wire regressed.

## 6. Reference documents

- `docs/INITIATIVE_PLAY_RESOLUTION_PLAN.md` — the design, plus a build log of steps 1-4a
- `docs/PLAY_RESOLVER_CONTRACT.md` — the 60 fields a new resolver must satisfy, grouped by
  what breaks. Read before replacing anything in `floosball_game.py`.
- `docs/QB_PRESSURE_AND_PLAYMAKING_PLAN.md` — the earlier plan; Parts I, II, III and V are
  LIVE in the engine and layer onto the initiative model unchanged (skills were already
  built as REACTIONS, which is the turn economy's held action).
- `realroster_check.py` — the rate authority. Run it before trusting any number.

## 7. What NOT to do

- Do not tune an engine-facing constant in an offline harness (§4).
- Do not wire `INITIATIVE_COVERAGE_ENABLED` on; it is a measured regression.
- Do not add a fourth adapter into the old engine. Two hit their ceiling for the same
  reason — an adapter has to squeeze a turn-based result into a shape that assumes turns do
  not exist.
- Do not replace `floosball_game.py`. Play RESOLUTION is ~2,400 of its 19,782 lines;
  play-calling, clock, win probability, scoring and drives are ~6,000 lines that work.
