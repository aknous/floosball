# The play resolver contract

What a play resolution must produce for the rest of the game to keep working — written so a
NEW resolver (the initiative model) can be dropped in beside the current one rather than
grown out of it.

> ⚠️ **This is a scoping document first and a spec second.** It exists to answer "is this
> weeks or months" before anyone is committed. Read the Cost section before the field tables.

## The boundary

`floosball_game.py` is **19,782 lines / 294 methods**, and play *resolution* is a small
fraction of it:

| area | approx lines | in scope? |
|---|---|---|
| `passPlay` + `runPlay` | ~2,000 | **replaced** |
| punt / FG resolution | ~400 | **replaced** |
| play CALLING (`playCaller`, `_fourthDownCaller`, situational/matchup/coach mods) | ~1,800 | kept |
| win probability + WPA attribution | ~2,000 | kept |
| play-by-play text | ~620 | kept (reads the contract) |
| broadcast + stats snapshots | ~630 | kept (reads the contract) |
| clock, drives, scoring, ~280 other methods | the rest | kept |

⚠️ **The engine is not the league.** Play-calling, clock, drives, scoring, stats plumbing,
card effects and achievements are the GAME and are mostly good. Replacing resolution is a
tractable piece; replacing `floosball_game.py` is not the same job and should not be
confused with it.

## The contract, in one sentence

> Given game state, the play called, and the personnel on the field, return what happened —
> yards, the event sequence, who did what to whom, and the time consumed.

Today that is expressed by **mutating 60 fields on the `Play` object**. A new resolver must
populate the same surface (or an adapter must map onto it), or the consumers below fail
silently — which is the specific risk: nothing raises, the numbers just go wrong.

## Group 1 — outcome (the play cannot be scored without these)

`yardage`, `playType`, `playResult`, `isPassCompletion`, `isInterception`, `passIsDropped`,
`isFumble`, `isFumbleLost`, `isFgGood`, `isFgBlocked`, `sneakConverted`

⚠️ `playResult` and `playType` are read by **`api/main.py`**, not just internally — they
reach the client.

## Group 2 — attribution (who gets the credit, and the blame)

`receiver`, `runner`, `kicker`, `tackledBy`, `interceptedBy`, `forcedFumbleBy`,
`passBlockers`, `selectedTarget`, `clutchPlayerName`

⚠️ This group feeds **WPA attribution**, which feeds **MVP and All-Pro**. A resolver that
returns "8 yards" without naming who made the tackle silently empties the defensive half of
the value metric — and `CLAUDE.md` records that the defensive WPA is attributed to the
individual playmaker, not split across the unit, precisely so the ballot does not cluster.

## Group 3 — the 25 stat keys written during resolution

`throws`, `throwQualitySum`, `badThrows`, `goodThrows`, `airYardsSum`, `sacked`,
`yardsAfterContact`, `brokenTackles`, `moveAttempts`, `tackleAttempts`, `stuffs`,
`gapQualitySum`, `contestedTargets`, `contestedCatches`, `bailouts`, `punts`, `puntYards`,
`puntsInside20`, `puntsInside10`, `puntTouchbacks`, `puntReturns`, `puntReturnYards`,
`puntReturnTds`, `fairCatches`, `muffs`

⚠️ **These are league history.** The production league has 15+ seasons and the design pillars
forbid wiping records, so a new resolver must keep writing every one of these with the same
meaning. `CLAUDE.md` records two traps here: a metric must be added to the dataclass AND
emitted in `to_legacy_dict()` or it silently never appears, and **a target is booked at
RELEASE, not by outcome** — a rule a fresh resolver will get wrong by default.

## Group 3b — what the contract MISSED, found by running it

⚠️ **The 25 keys above are all ADVANCED metrics.** Three whole categories the engine needs
were absent from this document, and each was found by running the A/B rather than by any
test — a resolver can satisfy every field listed above and still produce an empty box
score.

**The basic box score.** `addPassAttempt`, `addCompletion`, `addPassYards`, `addPassTd`,
`addInterception`, `addMissedPass`, `addRcvPassTarget`, `addReception`, `addReceiveYards`,
`addReceiveTd`, `addYAC` — their own `Player` methods, not `addAdvanced`. Measured: a
resolver booking every advanced key correctly produced **0.0 pass yards a game**, because
team pass yards sum out of `gameStatsDict['passing']['yards']`.

**The team aggregates.** `gameDefenseStats['sacks' | 'ints' | 'passYardsAlwd' |
'totalYardsAlwd' | 'fumRec']`. These are what the games table sums into `home_sacks` and
`home_pass_yards`. Listed as `play_resolver.TEAM_STAT_KEYS`.

**`isSack`.** Not in Group 1 above and it belongs there: the team sack column, the play
text and the per-tier passing aggregates all key off it, so a resolver that omits it books
a sack as an ordinary incompletion — measured at **0.00 sacks a game**.

⚠️ **And a stat key is dropped SILENTLY, twice over.** `StatTracker.add_stat` tests
`subcategory in self.game_stats_dict[category]` and does nothing otherwise, and
`Player.addAdvanced` wraps the call in a bare except. Use `play_resolver.unknownStatKeys()`
— a typo'd key is invisible for a season otherwise.

## Group 4 — narrative and display

`craftPlayerName`, `craftSkill`, `craftPerformers`, `isCraftPlay`, `runnerMove`,
`_stretchNote`, `awakenedFire`, `targetSideline`, `passType`, `intendedPassTier`,
`runConcept`, `playAction`, `paWorked`

⚠️ `isCraftPlay` / `craftSkill` / `craftPerformers` cross into **`api/main.py`**. The rest
feed `formatPlayText` (~620 lines) and the live feed. This group is why a resolver returning
only numbers produces a game nobody can watch.

## Group 5 — insight / telemetry (`insights['pass']`, `insights['run']`)

`rushDifferential`, `blockingModifier`, `qbPressureMod`, `rcvPressureMod`, `keyPressureMod`,
`gamePressure`, `throwQualityValue`, `conceptEdge`, `conceptTelegraphed`, `passConceptHit`,
`_pocketSequence`, `_pocketDecision`, `_gateOutcome`, `_wasContested`, `_diveCatch`,
`_diveAttempt`, `_contactYards`, `_preRolledScheme`, `_awakenedDefender`, `_isHailMaryPlay`,
`_paOpennessBonus`, `_passConceptOpennessBonus`, `_rpoRunRelief`, `_trickRunRelief`,
`_trickSackMult`

⚠️ Internal to `floosball_game.py` today, and this is the **only group a new resolver may
freely redesign** — it is how the current model explains itself, and the initiative model
explains itself differently (turn order, held reactions, who acted when). Do not port it
field-for-field; port the *job*, which is being able to answer "why did that happen".

## What layers ON TOP, unchanged

The player-skill work predates the initiative model and **does not need reworking** — it
composes cleanly, because it was already built as the right shape:

- **owned skills** (`skills.py`, 21 of them, quality decides how many and identity decides
  which) — the plan already states *skills are REACTIONS, not actions*, which is exactly the
  turn economy's held action. They are a natural fit rather than a port.
- **archetypes** (`archetypes.py`) — who a player is, derived from attribute contrast; it
  biases decisions and is indifferent to how those decisions are resolved.
- **the Craft marker** (Part II) — fires on a landed post-loss save, which is a skill
  outcome, not a resolution detail.
- **route tree, concept playbook, coverage-vs-concept** — these describe the PLAY, not its
  resolution, and the initiative model already consumes them.

## Cost, honestly

**Cheap:** the resolution itself. Most of the passing model exists offline and is measured
against real rosters — sacks 7.51%, pressure 36.3%, completions 63.1%, INT 2.50%.

**Expensive, and the real work:**
1. **Groups 1-4 are ~35 fields of contract** that must be right or features break with no
   error. Stats and attribution are the dangerous ones because the failure is a wrong number
   in league history, not a crash.
2. **Runs and kicks do not exist yet** — designed in the initiative plan, never built. That
   is a second and third model, not a port of the first.
3. **Play-by-play text** is 620 lines keyed to the current field set.
4. **The calibrations in `CLAUDE.md` will be rediscovered.** `_rnd()` truncation, the sack
   clock, three separate depth inversions, targets booked at release. Each was found by
   measurement, and a new resolver starts without them.

**Not in scope and should stay that way:** play-calling, clock management, win probability,
scoring, drives. Those are ~6,000 lines that work.

## Suggested order

1. **Freeze this contract** — agree groups 1-4 field by field.
2. **A resolver interface** both models satisfy, with the current `passPlay` behind it
   unchanged. Prove the seam with the old model still running.
3. **Initiative passing** behind the same interface, A/B against the control arm.
4. **Runs**, then **kicks** — each is its own model.
5. Retire the old resolver only once all three measure at least as well.

⚠️ Step 2 is the one that de-risks everything after it, and it ships no behavior change at
all. Do it first even though it looks like the least valuable step.
