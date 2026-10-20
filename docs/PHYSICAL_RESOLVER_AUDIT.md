# The physical resolver in the live game: audit (2026-10-20)

Owner, 2026-10-20: *"ok, lets do the audit, we do need to work out how glitches and powers work with the new model"*.

The live game resolves every snap through `play_resolver.dispatch` (`Play.passPlay` / `Play.runPlay`, floosball_game.py
17112 / 17142); the default is the legacy resolver (`_legacyPassPlay` 19179-20640, `_legacyRunPlay` 17145-17694). The
physics engine plays games only through the light-game harness (`light_game.PhysicalResolver` plus `_install` /
`_installKicks`, which patch the game's kicks, returns and play duration). Anything the legacy resolver does INSIDE those
two functions is lost when the physical one replaces it; anything in the `playGame` loop around the dispatch is kept.

Measured with `play_resolver.AUDIT` and a stat-key census over 6 light games each arm (legacy vs physical, same setup).

## A. The field is not the two teams

`PhysicalResolver` builds every snap from `realroster_check.buildPass` / `realrun_check.carry`: players drawn at random
from the league pool (`RC.P`), the teams' rosters used only to credit the result afterwards. Kicks the same
(`punt.harnessTeam`). So no player's `gameAttributes` (compression, fatigue, form, funding, disposition, rallies), mental
state, weather or awakened state reaches the physical outcome, and the light-game numbers are league-average lineups.
**Needed:** build the field from the offense's five skill players and the defense's same players' defensive side
(QB->S, RB->LB, WR->CB, TE->DE), plus the unnamed linemen and backups, all from `gameAttributes`.

## B. Stats: almost none are credited

Nonzero stat keys over 6 games: legacy 68 player keys / 11 team aggregates, physical 21 / 6. Physical credits only
touchdowns (the loop does that) and kicking. Missing:
- passing: att, comp, yards, ints, longest, 20+, sacked, throws, throwQualitySum, good/badThrows, airYardsSum, missedPass
- rushing: carries, yards, longest, 20+, fumblesLost, brokenTackles, tackleAttempts, moveAttempts, stuffs,
  gapQualitySum, yardsAfterContact
- receiving: targets, receptions, yards, yac, longest, 20+, drops, fumbles, contestedTargets/Catches, bailouts
- defense: tackles, tfl, sacks, ints, passBreakups, forcedFumbles
- team (`gameDefenseStats`): runYardsAlwd, passYardsAlwd, totalYardsAlwd, sacks, ints, fumRec
- halftime tallies (HalfRunPlays/Yards, HalfWr1/2Yards)

Everything downstream reads these: the box score, fantasy points, cards, awards, records, WPA attribution.
**Needed:** credit every key from the physical result (who threw, caught, carried, tackled, sacked, broke up, forced).

## C. Attribution fields never written

`tackledBy`, `sackedBy`, `passBlockers`, `passIsDropped` (and the `blitzedBy` capture). Consequences: defensive WPA
only credits turnovers, the receiver's drop share never applies, glitches can only land on a defender on a turnover,
the personality trigger has no sacker, the play text has no tackle clause.

## D. Glitches (anomalies)

- **Cosmetic glitches (kept):** `_maybeFireAnomalies` (10127 -> 16162) runs after the play: glitch text, the glitched
  player, an AnomalyEvent row. Works under physics once C is fixed (it picks from runner / receiver / passer / tackler /
  sacker / interceptor / forcer).
- **The outcome glitch, L3 (kept, but wrong under physics):** `_maybeApplyL3Glitch` (10747 -> 16350) rewrites
  `p.yardage` after the play (surge or stumble). Under physics the film would show one play and the score another.

## E. Awakened powers

- **Kept:** the power assigned at load (`_loadAnomalyAttention`), the play-call bias toward an awakened player
  (`_applyAwakenedMods` 5007), the charge meter (`_accumulateAwakenedCharge` 13089, from the play result), the kicker's fire
  (`fieldGoalTry` -- but the light-game kick install replaces that too).
- **Lost:** every non-kick fire -- `_awakenedTryFire` for run / strip (17416, 17422), scramble (17922), throw / catch /
  pick (19889-19894); the forced outcomes (`_awakenedForcedGain`, the forced strip, the catch forced to 100 / 0, the INT
  credited to the awakened defender); the openness bonus that makes the passer look at an awakened receiver.
  **Consequence:** meters fill to fully charged and never discharge.

## F. Weather inside resolution

Kept (outside): deepPassChance and visibility in play calling, paceMod, and -- under the legacy kicks only -- fgAccuracy,
puntDistance, returnYards. **Lost:** footing (run yards, YAC), passAccuracy x visibility (the catch), sackRate,
fumbleRate (`_wxFumbleAdjust`), visibility on the tackler. Under the light-game kick install the kick keys go too.

## G. Mental state, pressure, clutch

Kept: momentum events, game pressure, rallies -- all of which WRITE confidence / determination. **Lost:** everything that
READS them in resolution (`_confidenceState`, `_determinationState`, `_undiscipline`, `_defenderMentalMod`, the pressure
modifiers on runner / passer / receiver, the choke INT / drop / fumble boosts, in-play confidence updates). Clutch and
choke tagging (`_evaluateClutchChoke`) needs `keyPressureMod` etc., set only inside, so it never fires. The physics engine
has its own nerve (`FS.nerveOf` / `clutchError`, fed the game's pressure).

## H. The defense's call and the pre-snap read

Kept: audibles, disguise, no-huddle, RPO / trick / sneak-look selection. **Lost:** `_applyPreSnapRead` (the run/pass
commit and its multipliers), `getDefensiveScheme` (runDefMult, passDefMult, passRushMult, coverageType, blitzPackage --
including the pre-rolled scheme), the lead ease-off, the blitzer capture. The physical resolver takes only the coach's
front (`RC.schemeFront`) and calls its own coverage at league rates (`pickCoverage`).

## I. Play variants

Kept: hoop shots (never reach the resolver), the two-point wrapper (only its run/pass call is swapped). Replicated by
physics: the QB sneak, reverse / end-around, scramble, strip-sack and pick returns. **Lost:** play-action and RPO
effects, trick plays, the pass and run concepts' matchup edges, the RB checkdown, the darts hold-up cap
(`_holdUpShortCap`; physics only clamps to the end zone), skill saves (`isCraftPlay`). Unverified: the Hail Mary (the
tier defaults to 'short'), a two-point try's distance, how `initiative` uses the pressure it is passed.

## J. Narration inputs

`formatPlayText` is kept but its inputs from resolution are not: `insights` pass / run / defense / preSnapRead (throw
quality, openness, protection), runnerMove, the stretch notes, scrambleReason, checkdownReason, the diving catch,
sneakConverted, paWorked, conceptEdge, trickWorked, blitzedBy, tackledBy, sackedBy, heldUpShort, awakenedFire. Under
physics the text falls back to generic lines. The physics engine knows all of these (it has the film); they have to be
written back.

## K. Kicks and returns

The light-game install replaces field goals, punts, kickoffs and defensive returns, which drops weather (fgAccuracy,
puntDistance, returnYards), the awakened kicker, and the legacy punt-return stats path (returner stats are re-credited
for punts; check kickoffs).

## Not in this audit

Running physics off the event loop (a worker process computing the next play in the gap); base attributes going live;
recalibrating fantasy, cards, Floobits, awards and records on the new stat distributions; the film reaching the client.

## Decided (owner, 2026-10-20)

- **Powers are a physical boost.** A charged power that fires changes the physics play itself -- the runner surges, his
  first hit strips the ball, the throw has no release error and a perfect lead, the catch is held whenever he gets a hand
  on it, the defender reads the throw at once -- so the film shows it. It nearly always works; a pick still needs the
  defender to reach the ball. A moment that never comes does not spend the charge.
- **The L3 glitch is a real event.** Rolled before the snap; the glitched player really bursts or stumbles at a moment
  in the play. No yardage edit after it.
- **Order:** real rosters and stats first (A, B, C), then glitches and powers (D, E), then weather, mental state, the
  defense's call, variants, narration and kicks.

## Done: A, B, C (2026-10-20)

- **The two teams play the snap** (`live_field.picker`, `light_game.LIVE_ROSTERS`): every builder draw goes through
  `realroster_check.draw`, which the live game answers with its own men from `gameAttributes` -- the offense's five, the
  defense's same five on their other side, the league's average man where nobody is named. With no picker the draws are
  exactly the old ones (fixed-seed fingerprint unchanged). 80 light games a side, the same teams: the higher-rated team
  won 51% with random draws -- team quality decided nothing -- and 77% with the teams' own players. Watch it against
  legacy on a real league (parity), and the blowout passing games it allows (one team 586 yd on 35 attempts).
- **The play is credited** (`live_credit`, `light_game.CREDIT_STATS`): through the legacy resolver's own calls and keys.
  Six games: 63 of the legacy's 68 player keys (left: kicking longest -- the kicks step; receiving fumbles -- rare;
  gapQualitySum -- the physics has no gap quality), all 11 team aggregates. Per game the books balance: pass yards =
  yards allowed = receiving yards, completions = receptions, rush yards = run yards allowed. Tackle attempts and broken
  tackles are the men who got a hold on the carrier (`carryUntilDown`'s `wrappedBy`).
- ⚠️ **Unnamed defenders get no line.** Most sacks (dl1-dl5) and many run tackles land on men with no roster player, so they
  count for the team only; legacy always named a player. A design question for the defensive stats, fantasy and awards.
- **Decided (owner, 2026-10-20):** *"dont worry about stats for unnamed defenders, just keep the stats for the actual named
  players"* -- what an unnamed defender does counts for the team only.

## Done: D, E -- powers and the outcome glitch on the field (2026-10-20)

`live_powers.arm` before the snap (the game's own readiness and defender gate; the legacy glitch gates, rolled per
offensive man who could carry), the field plays them (`field_state.powerArmed` and friends), `live_powers.settle` after
it spends what fired through `Game._awakenedTryFire` -- the meter, the beats and the narration are the game's. Nothing
armed is byte-identical to before (fixed-seed fingerprint). Tested on the same 600 seeded plays, armed against unarmed:
- **run**: the carrier surges -- 1.15 of his speed, through his first 4 tackle attempts (`POWER_SURGE_BREAKS`; the tackler
  lunges at air), holds slip, no fumble, no slide. Mean 3.9 -> 26.1 yd, 10+ on 72% (legacy forced ~22, always). With
  speed and slippery holds alone the first collision still stopped him (median 3.5 -> 4.2); 5 breaks: mean 32, 10+ 84%.
- **scramble**: the same surge from the tuck; 11.1 -> 21.1 yd.
- **throw**: no carry or release error, the target holds it and surges: completion 69 -> 94%, 30 yd a completion.
- **catch**: held whenever he can reach it, then he surges: 88%, 30 yd a completion.
- **pick**: he reads the throw as it leaves the hand, and catches it if he can reach it: one armed corner fires on 4.6%
  of throws (a safety 1.1%), interceptions 2.6 -> 6.7%; otherwise the charge waits.
- **strip**: his first hold knocks it out: fumbles 0.7 -> 50% of runs (it fires on his tackles).
- **glitch surge**: a burst (1.3 x speed for 1 s, one tackle beaten) a moment into his carry: +1.7 yd a carry (legacy
  +3-12 on the yardage). **Stumble**: a stagger, only past the line and short of the marker: -0.4 yd.
A power is spent only if its play made it (a perfect ball nobody reached spends nothing). Four light games with stand-in
awakened players: 91 fires, 30 glitches, fired throws / runs / catches 28-31 yd, the narration and the books unchanged.

## Done: F -- weather on the field (2026-10-20)

The game hands the field its five in-play keys for the snap (`light_game._weather` -> `initiative` -> `field_state.wx`);
each acts on the physics it describes, as a power of the key sized against the legacy effect (2,000 seeded runs and
passes): fumbleRate x the fumble hazard (^1: 1.30 -> run fumbles +25%); sackRate x the rushers' beat odds (^2: 1.25 ->
sacks +22%, legacy +25%); passAccuracy x visibility^0.5 dividing the throw's carry and release error (^3: accuracy 0.85
-> completion -13%, legacy ~-15%); footing x everyone's top speed (^1.5: 0.85 / 1.15 -> run yards -12 / +13%, legacy
-15 / +15%); visibility dividing the holds' grip (^3: 0.85 -> catches -6%, run yards +4%). Footing slows the pursuit as
much as the carrier, so yards after the catch barely move with it, where legacy moved them with the run. No weather is
byte-identical to before. Kick weather (fgAccuracy, puntDistance, returnYards) is the kicks step (K).

## Done: G -- mental state (2026-10-20)

- **Confidence on the field** (`live_field.execution`): a player's skills (agility, power, accuracy, hands, instinct,
  focus, vision, route running, blocking -- not his speed or size) play at the legacy resolver's execution shift,
  `Game._confExecution`: confidence x `MENTAL_EXEC_GAIN` (+-3 at full), less the frozen penalty for a low, undisciplined
  man (to -5). Determination already reaches the field through xFactor, and game pressure through the field's own nerve.
- **Clutch and choke tags** (`live_credit.stampPressure`): the play carries the game pressure and the passer's,
  receiver's or runner's pressure modifiers the tag reads, as the legacy resolver set them. Six games each: physical 1
  clutch, 1 choke; legacy 1, 0.
- Not carried: legacy's in-play confidence nudges inside its resolver and the gunslinger's turnover tax. Momentum
  events in the loop still move confidence after every play.

## Done: H -- the defense's call (2026-10-20)

`live_call`: the scheme the legacy resolver read inside its own code (`gameplan.getDefensiveScheme`; the pre-rolled one
when the play caller left it) now makes the field's call. Coverage: man -> Cover 1 / Cover 2 man, zone -> Cover 3 / 4 / 2
at their league shares within the family, match -> Cover 4. Blitz: a blitz package sends the fifth rusher, where the field
flipped a 25% coin. Run or pass: the field's guess from the situation, tilted by the plan's run-stop focus ((focus - 0.5) x
0.5). The rating multipliers have no place on a field of players; the call is what they stood for. 24 light games, the
same seeds, without and with: sacks 6.8 -> 5.6% (fewer blitzes), completion 61.9 -> 63.4%, picks 1.7 -> 1.5%, ypc 4.7.
Also fixed: the clutch tag reads `selectedTarget` as the legacy target entry (the man, his openness, his defender); the
physical play now writes that shape -- with the pressure inputs stamped (G) the tag reached it and raised.

## Done: I -- play variants (2026-10-20)

- **RPOs and trick plays** (`live_call.fooled`): the legacy resolver applied a correct RPO read or a trick's fake as a
  bonus (open receivers, a light box). On the field that is the defense expecting the other play: a fooled snap sets the
  field's guess to the wrong one. About 3% of snaps (8 games: 24 runs, 10 passes).
- **The Hail Mary** plays as Four Verts thrown deep (its playbook entry names no routes, so the field had played a random
  short concept): heaves 45-52 air yards.
- **Darts' hold-up** (`Play._holdUpShortCap`): a completion or a run that would bust the target is held at the 1 before
  the result is read. Post-play, as the legacy resolver did it; the film still shows him crossing.
- Already the field's: play-action (the playbook's `playAction` concepts), the QB sneak, the end-around, the check-release
  back. Two-point tries play from the try's distance (`_simulateConversionPlay` sets it). Hoop shots never reach a resolver.

## Done: J -- narration (2026-10-20)

`live_credit.narrate`: the inputs the play-by-play reads, from the field's own result -- the throw's quality, the target's
openness on the legacy scale (the defender's margin to the ball at the arrival: 1.5 yd reads 45 "covered", 4 yd 60 "wide
open"; `initiative` now keeps it on every arrival), pressure on a throwaway, the runner's move (stiff arm, spin, hurdle)
and a diving catch. With the tackler, sacker and interceptor already written (C), physical plays read "lasers one to the
TE for 18 yards", "nearly connect, broken up at the catch point", "stiff-arms the QB away". Not carried: the stretch for
the marker (the field's ball stretch is not reported out yet).

## Done: K -- kicks (2026-10-20)

- **The teams kick** (`live_field.teamUnit`, `light_game._kickTeams`): field goals, extra points, punts, kickoffs and fakes
  were played by league men drawn at random, the kicker's own leg and accuracy never reaching his kick. Each unit is now
  the team's six from their in-game attributes, five unnamed bodies at the league's average, and its own kicker's skills.
  ⚠️ Six synthetic-league games: kickoff touchbacks 85% (were 58%, NFL 61%), field goals 95% good -- possibly the test
  league's high-rated kickers; check against a real league (parity).
- **The kicker's power** (the legacy rule: only on a kick that would miss, never a block): he re-kicks it with no error
  and 1.15 of his leg's speed (`fieldgoal.FG_POWER_SPEED`); good 98% at 35, 50 and 60 yd (plain 90 / 73 / 41%).
- **His longest kick** is booked (`kicking.longest`, the last legacy key the field left unwritten).
- **Kick weather, mechanism only** (owner, 2026-10-20: weather is inert in the live sim for now): `fgAccuracy` divides
  the strike's error (0.9 / 1.1 -> 50 yd 65 / 81%, plain 73%), `puntDistance` scales the punt's speed by its root (0.9 /
  1.1 -> gross 39.8 / 48.9, plain 44.8). `returnYards` is not carried.

## Parity: the real league under each resolver (2026-10-20)

`tools/parity_check.py`: the league's own teams from a copy of the database, the same 160 matchups and seeds per resolver.

| | physical | legacy |
|---|---|---|
| points a game | 47.0 | 35.0 |
| one-score games (<= 8) | 30% | 37% |
| higher-rated team won | 71% | 80% |
| ...rating gap 4+ | 87% | 89% |
| pass / rush yds a team-game | 260 / 125 | 203 / 121 |
| sacks / picks a team-game | 1.95 / 0.78 | 2.88 / 0.73 |
| FG made | 83.5% | 82.8% |
| fantasy points QB / RB / WR1 / WR2 / TE / K | 17.0 / 19.5 / 14.7 / 7.6 / 7.5 / 7.1 | 10.4 / 17.4 / 12.6 / 5.3 / 3.6 / 7.6 |

The 77% favourite rate in light games was the synthetic league; on the real one the physical resolver is LESS predictable
than legacy (71% against 80%). It scores twelve points more (the NFL's 45.2), passing carries most of it, and fantasy
points move with it: QB +64%, TE +111%, WR2 +42%, RB +12%, K flat -- the cards, the Floobit curve and the awards were
tuned on legacy's. (The loader reads no team Elo: every team 1500.)

**Scoring decided (owner, 2026-10-20).** The physical resolver's extra ten points are passing efficiency, not volume:
80 games each, physical 7.05 yd an attempt at 60.7% against legacy's 4.96 at 54.2% (NFL 7.1, 64.7), the same plays a
game (153), physical even throwing less (36.6 attempts a team against 39.9). Asked to bring scoring toward ~35, then
told the physics already runs near NFL snap counts (133.5 from scrimmage, NFL ~126) so ~35 would take ~100-105 snaps or
legacy-like passing, the owner chose *"Accept ~42"*: snaps to the NFL's, passing left NFL-like, the economy recalibrated.
`PHYSICAL_DEAD_BALL_SECONDS` 4 -> 8: 124.0 snaps from scrimmage, 43.0 points (40 games, se 1.8).

**Step 1 of going live (2026-10-20): the resolver is in the engine behind a per-game switch.** `physical_resolver.py`
holds the resolver and every hook (moved out of `light_game.py`, which keeps only the harness). `Game._choosePhysical`
reads `constants.physicalResolverEnabled()` at kickoff -- env `FLOOS_PHYSICAL_RESOLVER`, else the
`physical_resolver_enabled` app setting (admin `PUT /api/admin/app-settings`), else off -- and a physical game carries
its own resolver and dead-ball seconds; the hooks fall through for a legacy game. Checked: four real-league games at once
on one loop, two of each, routed every snap and field goal to their own engine (physical 127/134 snaps, legacy 121/135,
none crossed); the switch reads absent/true/false and the env override; seam, bootleg, last-snap, no-huddle,
available-plays, fakes and initiative tests pass (`test_resolver_seam` fails the same 4 at HEAD: its stub `Play` has no
`game`). A physical game reads only `data/nfl_{dropback,run}_situations.json` (tracked, shipped). Legacy determinism could
not be fingerprinted -- whole games do not replay even at HEAD -- so legacy parity rests on the switch-off path: no import
of the physics, the active resolver, the league's `DEAD_BALL_ADMIN_SECONDS`, no hooks. Next: the worker process (a
physical snap is ~85 ms on the API's event loop), then base attributes, then the economy refit.

**Step 2 (2026-10-20): the field runs off the event loop** (`physics_worker.py`). Every field simulation (snap, kick, fake)
goes through `physics_worker.onField`; a physical game's coroutine runs under `physics_worker.drive`, in a greenlet, so the
synchronous resolver can hand the field to a worker process and wait without blocking the loop -- no call site changed.
Measured: snaps are 84% of a physical game's CPU, kicks 54-90 ms each, so both go to the worker. Inline and worker give
the same plays (two seeded light games: inline, 1 worker and 4 workers byte-identical; 281 of 281 field calls went to the
worker; the physics mutates none of its inputs). Eight real-league games at once with no delays: the loop's heartbeat
went from blocked 1.7 s at a stretch (inline) to p50 1 ms / max 169 ms (once) with a worker, and two workers halved the
wall time. In `run_api.py --fresh --timing=fast` with the switch on: 16 physical games at once, `/health` p50 1 ms / max
13 ms over 240 requests, API ~195 MB + worker ~180 MB, three weeks played and saved (32 games, 43.7 points a game, box
scores and player stat rows), no errors. Also fixed: a live physical punt rolled the legacy punt block too.
Still to do before production: `fly.toml` to 2 cpus (owner's 2-core plan), base attributes, the economy refit.
