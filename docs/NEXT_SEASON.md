# Next-Season Feature Tracker

> Living list of features targeted for the next season cutover. **Keep this updated as features land** — move items to "Shipped" with the commit/version, and link each in-flight item to its design doc. Owner-curated.

_Last updated: 2026-08-07_

> ⚠️ This file has gone stale before — it once went 11 days saying nothing about the
> Autonomous Front Office while that was the only thing being built. **Verify status
> against code, never against this file or a `*_PLAN.md` header.** Both have misled in both
> directions: plans citing code that does not exist, and headers claiming "not built" for
> things that shipped under a different name.

> ⏱ **A season is ONE REAL WEEK.** Mon–Thu = the 28 regular-season weeks, Friday =
> playoffs, Saturday = offseason. So "next season" is next Monday, a 2-season median
> career is two weeks, and the postseason/offseason window that the Collection Pack
> covers is Friday–Sunday — recurring every single week, not once a year.

## Design pillars (owner, 2026-07-31)

What the game is for. Check features against this before building them.

**What fans want**
1. **Games with meaning, but also chaos** — awakened powers, rule changes. Meaning first: the
   chaos only lands because the results count.
2. **Players who are characters** — personalities exist (`personalityManager`, 432 vibe
   reactions, per-personality flavor/mottos, purge-dodge by meta-awareness tier) but want more
   fleshing out.
3. **Lore and narrative** — the Cores, the simulation. `data/lore.md`, `coresManager`.

**What we're introducing / deepening**
- **Fans interacting with the simulation** — rule votes exist; this is the direction to widen.
- **Gaming the awakening and Criticality events** — `docs/CRITICALITY_METAGAME_PLAN.md`.

**What must never happen** 🔒
- **Games, seasons, and players wiped out, restarted, or losing meaning.**
  → The contest's currency is **control and anomaly, never records.** Fair to lose: an awakened
  ability, who governs a rule, how tight the Cores' grip is. Never at risk: seasons, standings,
  careers, stats, the Hall of Fame, Renown, collections. A cleansed player loses the *power*, not
  the *person*.
  → This vetoed the 498b→498c letter-burn as a mechanic (it implied a restart). The lore survives
  as the Cores' own fear — motive for the opponent, never a thing that happens to your league.

## PAUSED — salaries and the free agency market (2026-11-17)

Salaries still ship switched off (`SALARIES_CHARGE_ENABLED` False). Where it stands:

**Done on this branch** (`6e50b160`, `9aaad585`; see CLAUDE.md, Payroll, "The last call"):
- An open slot can always offer a leftover star the minimum in the last call.
- The upgrade bar falls for teams that can easily pay (`faMarket.upgradeBar`).
- Teams honor contracts: a market upgrade is a buyout, only for a player a full star tier
  under his rating in most of 2+ seasons on his deal (`faMarket.buyoutAllowed`).
- Measured from the season-15 prod snapshot, offseasons 15-17: 84+ free agents unsigned
  5-7 -> 0-1; market buyouts 0-2 an offseason; no forced cuts.

**Also done (2026-11-18):** re-sign limit off everywhere once salaries charge; buyouts need a
player under the 3-star line; players can stay for less; the GM plans only on free agents it
can pay, with a continuity margin; cuts are buyouts of the salary owed; promotions honor
contracts and fit the budget; declined re-sign offers stand until the market closes. FA
market audit (`FA last call:`, `FA leftovers:`, `Re-sign offer:` log lines): no rule
violations, payroll shortfalls 0, starters gone next season 24-31%.

**Also done (2026-11-18): trades move contracts** (CLAUDE.md, Trading, "a trade moves a
contract"). Cuts charge only unpaid seasons (in season and after the payment run a cut used to
pay a season twice); a contract is worth the player less what his salary buys, with money
weighted by how tight the team's budget is, not by contention; both teams must be able to pay;
salary follows the player for the rest of a paid season; sellers may retain up to 50%
(`salary_retentions`, survives the buyer cutting him); teams that cannot pay list salary
(`salary_dump`). Also fixed: a declined re-sign offer now holds its budget (it left the Jetskis
186F short). Measured, 2 runs a side from the season-15 snapshot, seasons 16-18: in-season
trades 19/21 vs baseline 15/19 (an earlier baseline pair 24/27), offseason trades unchanged,
4-5 salary dumps a run, retention used 0-1 times a run, payroll shortfalls 0 (baseline 0-2,
from the offer bug). ⚠️ `managers/tradeManager.py`'s logger is not wired into the sim log, so
"Trade declined" lines never appear there; read trades from the `trades` table.

**Open, in order:**
0. **Hometown players do not wait for their drafting team** (the plan says they should).
   Frontend: the trade vote card does not show `retainedSalary` yet (the API carries it).
1. **Leftover stars still mostly sign with fanless teams at the minimum** on one-season
   deals (released players and walk-years nobody with money has a slot for). Decide whether
   that windfall is acceptable.
2. **Starter turnover is 25-38% a season** (prod without salaries: 24-31%). Buyouts are no
   longer the cause; walk-year departures, retirements and trades are. Retention target was
   ~60% of walk-year 76+ players; re-check it on the current code.
3. **The draft-time re-sign projection budgets the whole contract term**, the real decision
   only the first 2 seasons (`FA_RESIGN_BUDGET_SEASONS`), so projections read "cannot afford"
   far more often (~87 lines in one offseason).
4. Rich teams with 20k-130k Treasuries still have nowhere to spend outside free agency.

**Harness** (re-create from this): pull a prod snapshot, stamp `treasury_first_funded_season`
to its season in a copy, launch `run_api.py --timing=fast` through a wrapper that sets
`constants.SALARIES_CHARGE_ENABLED = True` before import, with `DATABASE_DIR`, `PORT`,
`FLOOS_SYNTH_FANS=1`, `NO_TRADE_VOTES=1`. Read the `FA last call:`, `FA leftovers:`,
`FA market signing:` and `Re-sign offer:` log lines. Knobs by env: `FLOOS_LC_FLOOR`,
`FLOOS_RICH_MULT`, `FLOOS_RICH_FLOOR`, `FLOOS_BUYOUT_MARGIN`, `FLOOS_BUYOUT_MIN_SEASONS`.
⚠️ Run sims detached (`nohup` from a script): a tool timeout kills children of the call.

## PAUSED — defenders on the game-day copy, and the overall's offense/defense weight (2026-11-04)

Parked so the trading updates can ship this season (owner, 2026-11-05). Pick up here.

**Built on this branch** (`36434b36`, switch `DEFENDER_GAME_ATTRIBUTES`, default on): the eight
per-play defender checks read `gameAttributes`, and league compression scales `defensiveTalent`.
Before it, compression, fatigue, form and the facility edge never reached an individual defender.
See the CLAUDE.md entry under Game Simulation for the numbers.

**Why it started:** the owner wants the overall to stop over-crediting defense (a player billed
as a QB can be 87 overall on an 83 offense and a 91 safety rating; the overall is
`(offense + defense) / 2` and every front-office decision prices players off it). Leaning toward
weighting offense more (owner's option 2), set from measurement, not chosen.

**Measured** (season-11 snapshot, 29-34 complete seasons an arm, one side shifted on even-id teams):
per rating point, offense 0.08 / defense 0.76 wins a season before the fix; offense 0.28 ±0.06 /
defense 0.20 ±0.04 after, so offense is ~59% (anything from 50/50 to 70/30 fits the error).

**Open, in order:**
1. **Why games get more lopsided with the fix:** 21+ point games 17.2% -> 24.9% while the
   season-long spread of team wins tightens (SD 3.70 -> 3.14). Do not ship until explained.
2. **Scoring fell 40.2 -> 36.0 points a game.** `LEAGUE_COMPRESSION_MEAN` is the dial if wanted.
3. **Merge `development` into this branch before re-measuring.** Main still has the FA-draft bug
   that leaves roster slots empty (`5d4286e4` fixes it on development); every arm had crashed games.
4. **Re-measure the offense/defense split** on the settled engine.
5. **Set `playerRating` to that weight.** It moves stars, tiers, card edition eligibility, salaries,
   draft boards and trade prices; the trade market's need tilt (`TradeMarket.ratingFor`) stays.

**Harness** (session scratchpad, re-create from this description): wrap `Game.playGame` to shift
profile attributes before each game and restore after. Defense arm: `defensiveTalent` +/-N.
Offense arm: the physical skills +/-N, then `defensiveTalent` offset so each player's defense
rating holds. Plus a no-shift control. Compare even-id vs odd-id wins per complete season.

## QUEUED — replacement level per position, measured (owner, 2026-11-13)

`REPLACEMENT_RATING` is a flat **67.0** from the trade market's design (`docs/TRADING_PLAN.md`,
2026-09-15: "a club can always sign from the FA pool, currently ~67"). It was a one-time
snapshot. Its comment says "measured off the pool rather than guessed", but nothing
re-measures it.

**Why it matters:** with trading on in prod (admin switch), every surplus-over-replacement
number prices against it: trade valuation (`trading.playerValue` / `askAndFloor`), cut fees
(`frontOfficeBrain.cutFeeFor`), prospect values (`trading.prospectValue`) and upcoming-draft
pick prices (`rookieBoardValue` via `TradeMarket._pickValueTo`). Prod's free-agent pool at the
end of the season-14 regular season averaged **70-71.5 at every position** (QB 70.3, RB 71.5,
WR 69.9, TE 70.0, K 71.0), so the market slightly overstates every surplus, cut fees run high,
and one number hides real differences by position.

**The work:**
1. Measure replacement per position off the free-agent pool AFTER the re-sign step (step 3),
   when it reflects who is really available. The end-of-season pool is not that pool.
2. Decide live (recomputed each offseason) or a measured per-position constant.
3. Run `trade_market_check.py` and `trade_shape_check.py` before and after (compare arms
   within one league; see the harness warnings in CLAUDE.md's Trading section).

Not done for season 14 because it reprices every trade decision; the public draft ranking was
fixed separately and display-only (`prospectRanking`, 2026-11-13).

## The list (owner, 2026-08-07)

Eleven items for the next cutover, in the owner's order. Each is annotated with what
already exists in the code, because several are further along (or further behind) than
they read. **Verify status against code, not against this file or a `*_PLAN.md` header** —
both have misled before, in both directions.

### 1. Finalize new team colors and icons

Further along than "needs finalizing". The heraldic pattern set was already extended
24 → 32 at expansion, and a render of all 32 with colors stripped confirms **32 distinct
marks, no duplicates** (`avatar_generator._generateMarbleSvg`). Marks are generated from
each club's two colors + a pattern keyed to `(teamId - 1) % 32`.

What actually needs a decision is **contrast**, and it is mostly NOT the new clubs:

| club | primary vs secondary | |
|---|---|---|
| San Diego Sand Dollars | **1.0:1** | luminance-identical — the pattern vanishes, the mark is a flat disc |
| Colorado Oysters | 1.4:1 | |
| Anaheim Rhyme | 1.4:1 | |
| Seattle Cranes | 1.7:1 | |
| St. Louis Arches (new) | 2.2:1 | gray on red, muddy at the 20px standings size |

The other seven new clubs run 3.2–5.3:1 and are fine. ⚠️ `logoInvert` exists for exactly
this kind of fix, but it only swaps which color paints field vs figure — it cannot help a
pair with equal luminance, which needs a color CHANGED rather than reordered.

Also worth knowing: pattern **23 has no explicit branch**. It falls through to the `else`
(a "pale", single vertical band). Output is still unique because nothing else draws a
pale, but it is implicit rather than intended, and it is Georgia Classics that gets it.

### 2. New dashboard page

Design to come from the Claude design tool (owner).

### 3. Renown system for users

Spec is done and grounded: `docs/RENOWN_PROGRESSION_PLAN.md`, specced against 15 seasons
of real data 2026-07-31. **Zero code.** v1 scope is foundation + career ranks.

The superseded model's code and design are now readable at `docs/recovered/` (see item 9)
rather than only in a git commit.

⚠️ Renown **supersedes** the earlier achievement-derived progression model — settled by
owner, do not re-litigate. But that model was BUILT and then pulled for timing, not on
design grounds, so there is salvage: `2a37f2f` has `managers/progressionManager.py` (172
lines) and `GET /api/profile/{userId?}` with no schema changes. Worth reading before
starting from scratch.

Retention data point from the spec: churn is seasons 1-3, not season 15. Build for the
early game.

### 4. Profile page for users

Pairs with 3 — `GET /api/profile/{userId?}` exists in the pulled commit `2a37f2f` and is
cherry-pickable. Decide whether the profile is Renown's surface or a separate page that
Renown feeds.

### 5. Let users set their own username

Partly built, and the gap is not where it looks. `POST /api/users/me/username` already
accepts an **arbitrary string** — it is not restricted to the generated candidates from
`GET /api/users/me/username-options`. The real limits are:

- **once only** — it hard-rejects when `username is not None`, so there is no rename path;
- **no validation** — no length, charset or profanity rules, only a uniqueness check;
- the frontend may only surface the generated options.

So the work is a rename path (cost? cooldown? free first change?), input rules, and UI.
`POST /api/admin/users/{userId}/reroll-username` exists as an admin escape hatch today.

### 6. Games grid page

Like the current dashboard but games only. Shares the schedule/day model with the pick-em
whole-day view (`GET /api/pickem/day` already returns every slot of the current calendar
day with games and picks).

### 7. Update the game modal

Social posts in the style of the new team page, plus Cores interactions.
`GET /api/cores/conversation` already serves ambient banter and can force a data-aware
beat (`?event=observe`), which reads real teams and scores. ⚠️ That endpoint is the ONLY
place raw anomaly numbers are allowed to surface — the public feed and header stay
number-free. Keep that line if Cores chatter goes in the modal.

### 8. New standings page — divisions + playoff race in one place

Design to come from the owner.

Divisions are real but derived, not configured: `seasonManager._generateDivisionalSchedule`
splits each league in half at schedule generation and stamps `team.division` as
`"{League} East"` / `"{League} West"` — so 2 leagues × 2 divisions = 4. There is no
divisions table and no constant; the names come from that string.

⚠️ **Verify the playoff rule before designing the race view.** `_applyDivisionSeeding`
guarantees a division winner qualifies even on a record that would not have made it, which
is exactly the kind of thing a "playoff race" UI has to model. CLAUDE.md still documents
the 24-team rule (top 6 per league, top 2 get a bye); confirm what 32 clubs actually do.

### 9. Prognostication evolution

✅ **Recovered 2026-08-07** to `docs/recovered/PICKEM_DEPTH_PLAN.md`. It was deleted by
`54a6275`, the revert of the progression commit, and nothing noticed because a missing
markdown file breaks no build. Filed under `recovered/` rather than restored in place, so
it is unambiguous that it is history rather than live design — it predates the
fantasy/cards fusion, the autonomous front office and the 24 → 32 expansion.

Its useful core: depth should come from **skill, progression and story, not staking**
(owner ruled out confidence wagering, parlays, over/unders, spreads and margin lines), and
it must stay compatible with setting a whole day of picks at once. It also notes the real
strategy that already exists but is invisible — backing live underdogs early is a genuine
EV edge that nothing in the UI tells you about.

Related but distinct: the preseason prediction model (run N sims at season start → average
wins + title odds → a "favorites" board). POC exists at `docs/SEASON12_PREDICTIONS.md`.

### 10. Prod fresh start that keeps some history

✅ **BUILT 2026-08-07** — see `docs/FRESH_START_HISTORY_PLAN.md`. Scope settled to "light
data": one archived row per season (champion, league champions, MVP). User progress, records
and the Hall of Fame are deliberately NOT preserved (owner call).

⚠️ **TWO scripts must be run against prod BEFORE the wipe** — `tools_archive_seasons.py
--apply` and `tools_harvest_names.py --apply`. The second is the non-obvious one: preserving
`unused_names` does NOT preserve the name pool, because a name leaves the pool when a player
is created and only a "Jr." variant ever returns. 401 submitted names lived only on player
rows.

⚠️ **`tools_archive_seasons.py --apply` must be run against prod BEFORE the wipe.** It is
the last moment the old league is readable, and the archive is the only thing that survives.

**The item with real risk — do this deliberately, not at the cutover.**

`clear_db()` preserves exactly four tables: `users`, `beta_allowlist`, `app_settings`,
`unused_names`. Everything else is DROPPED and recreated, which on a fresh start means
losing: `Record`, `Championship`, `Season`, `SeasonRecapEvent`, `PlayerSeasonStats`,
`PlayerCareerStats`, `TeamSeasonStats`, `PlayerRatingHistory`, and the Hall of Fame (which
lives on `players.is_hof` / `players.hof_season`, and the players table goes).

Open questions to settle first:
- **What counts as history worth keeping?** Records and championships are league-level and
  survivable. The Hall of Fame is harder: it is attached to player rows that will not exist
  in the new league, so it needs either a denormalized archive table or an accepted break.
- **Do old records stay comparable?** The league goes 24 → 32 clubs and 28 weeks stays,
  but a rebalanced sim means a preserved record may be unbeatable or trivial.
- Whichever way it goes, it needs a migration path, not a flag — and per standing rule,
  **never `FRESH_START` in prod** (it survives restarts and would wipe on outage recovery).
  The one-shot `touch /data/.fresh` flag file is the supported route.

### 11. Deeper player data page

**Not a priority** (owner). Worth noting the data is already there and unused: the
advanced metrics (`yardsAfterContact`, `brokenTackles`, `contestedCatches`, `bailouts`,
`goodThrows`, `airYardsSum`, returning stats) all persist in the JSON blobs and mostly have
no UI.

## Backlog (owner notes, unspecced — 2026-07-02)
Rough capture; each needs a design pass before building.

- **First iteration of rule changes** (Workstream B — owner mechanic specced 2026-07-07) — take the rule-mutation layer from tooling to an actual live, Cores-driven rule change. **Mechanic:** the Core **Aris** opens a mid-season CHANGE vote (a list of candidate rules, each showing current value → proposed new value; most-voted change goes live); later the Core **Halverson** opens a REVERT vote (pick changed rules to restore). Plumbing already exists (data-driven scoring rules + persisted override layer; mutable `firstDownDistance`/`downsPerSeries`; clock/FG knobs; running-clock rule; `GET /api/rules` + "current rules" UI shipped as foreshadowing) — see `docs/SIM_EVOLUTION.md`, the `Rule mutation:` commits, and memory `rule-mutation-future-ideas`. OPEN: vote timing in the season, how many rules per cycle, who picks the proposed new values, vote cost, Criticality interaction. Blast radius (WP model / pick-em / scoreboard all read rule+score state) is bigger than the parity package — scope after Workstream A's distribution work is underway.
- ~~**Re-size Full House, and look at FPx vs FP in general**~~ **Measured 2026-10-13, owner: leave both.** FPx is not generically stronger (`simcheck_archetype.py`: mixed builds beat both pure builds at every split), Full House averages 47 FP built (under the diamond target, all-or-nothing), and the season-10 leader's lead is a built synergy hand plus tier upgrades. Follow-up DONE on next-season: synergy payoffs lifted so other metas compete (`_SYNERGY_LIFT`, see CLAUDE.md). Original note: (owner, 2026-10-12). Full House now counts every card's power bar, second pass included (shipped mid-season 10). In a lineup built around it that sets off a chain: Full House adds ~+2.4 FPx, becomes Group Project's 4th trigger (109 FP), Lemons doubles Group Project (273 FP), and everything multiplies by ~4.8x. Replaying Asca's season-10 week 7 (`simcheck_replay_lineup.py`) put the card bonus at **1,965 against the 246 banked**. Full House's size was set when it rarely fired beside cross cards. Beyond that card, the owner suspects **FPx is too strong against flat FP** generally: FPx aggregates additively (`1 + sum(f - 1)`) but multiplies roster FP plus all flat FP, so each FPx card scales with everything else in the hand. The June balance check (`simcheck_cards_v3.py`, mixed > pure FP > pure FPx) predates the October retunes and the diamond resizing, so re-measure before deciding.
- **New attention sources** — expand what feeds player "attention" beyond the current four (equipped cards, fantasy roster slots, follows, favorite-team fans; all in `anomalyManager._applyWeeklyContributions`). Brainstorm additional user-driven signals so attention concentration has more inputs (keeps it user-generated, not sim-driven).

### Future-season directions (owner thoughts 2026-07-20 — "more like future seasons", revisit before speccing)
Three separable tracks; each needs a design pass. Grounding + open decisions captured so we don't re-derive.

- **Card effects off the ON-CARD player's stats** (fantasy-fusion era) — trigger a card's effect off the stats of the player depicted on THAT card, not the whole fantasy roster. This is the **fusion** direction (each equipped card = a rostered player → natural 1:1 card→player link to hang effects on). Today it's the opposite: `CardCalcContext` (`managers/cardEffectCalculator.py:41`) is entirely **roster-aggregate** (`rosterTotalTds`, `rosterPlayerRatings`, same-team stacking, sub-.500-on-roster, Vanguard "5+ veterans"). Per-card re-basing is tractable (the equipped card already carries its `player_id`). OPEN: re-base **every** effect on the card's player (roster-wide effects like same-team stacking / Rookie Hype / Vanguard get reinterpreted or retired) vs. add a **new "self" effect class** alongside the roster ones (rec: former fits fusion). **Gated on fusion landing first** (`feature/fantasy-cards-fusion`, `docs/FANTASY_CARDS_FUSION_PLAN.md`).

- **League restructure — 2 divisions of 6 per league, new 28-game schedule** — each league (12) splits into 2 divisions of 6. Schedule (still 28 games, math exact): **10** intra-division (play each of your 5 division rivals ×2) + **6** other-division-same-league (×1) + **12** other league (all 12 ×1) = 28. Notes: (1) **divisions don't exist structurally yet** — zero `division` refs in `leagueManager.py` (the CLAUDE.md mention is stale); introduces a division layer (assignment + standings). (2) Rewrites schedule gen — `seasonManager._generateSchedule` (`:3733`) currently = intra-league round-robin (22) + inter-league (6); new mix roughly halves intra-league and **doubles inter-league 6→12** (big flavor shift — leagues become far more intertwined). OPEN: **playoffs** — division-winner auto-berths / division-based seeding vs. keep "top 6 by record per league"; **realignment** — does `leagueManager.realignByRecentPerformance` now also seed the 4 divisions, or do divisions stay fixed while leagues rebalance; division tiebreakers.

- **Remove prospect/rookie draft → periodic FA-pool injection** — ✅ **SETTLED 2026-07-27 (owner): do it.** Specced as **Part F of `docs/AUTONOMOUS_FRONT_OFFICE_PLAN.md`**, not as a standalone track. The collision below is resolved: the autonomous FO's aggression dial reads the worst-first **FA** order (`FO_FA_CONTENTION`), never the rookie draft, so the already-built GM brain needs no rework; and `playerManager.ensurePositionSupply` already guarantees the per-position roster floor, so it gets promoted from safety net to primary intake. The three-tier prospect true-skill model is recommended to SURVIVE (it's an entry-independent parity lever the GM brain's arc reading depends on). Original note follows. ⚠️ **Collided with in-flight work**: (a) the just-shipped **parity prospect true-skill model** (three-tier `current < trueSkill < potential`, rookies debut low and grow in — itself a skill-creep/parity lever, `docs/PARITY_PROSPECT_PLAN.md`); (b) the **autonomous Front Office plan** is built on the draft — "draft-position → aggression dial", worst-first rookie/FA drafts, cut-for-upgrade thresholds scaled by draft slot (`docs/AUTONOMOUS_FRONT_OFFICE_PLAN.md:91`). Woven through the offseason flow (`rookie_draft` phase, `playerManager.rookieDraftPickGenerator`, rookie ballots, prospect promotions, Rookie Pack `is_rookie`). OPEN: does injection **replace** the debut-low-grow-in model or do entrants still arrive underdeveloped just via FA; what replaces "draft position" as the FO aggression signal (worst-first **FA priority order**?); injection cadence. **Settle this before building the autonomous FO** — it's the track that most affects other plans.

### The Deeper Game — fans vs the Cores (owner framing, 2026-07-31)
The anomaly/Criticality layer reframed: **football is the scenery, the real contest is fans
against the five Cores.** Vigils as a deliberate attention lever, a trailing-baseline bar a
coordinated surge can actually cross, contested firing (the Cores spend finite patches) instead
of a dice roll, Cores with alignments — Aris leaks, Pyre contains, Cassian is distractible so
dramatic weeks are cover — and the **498b → 498c** letter-burn from `data/lore.md` as the
long-game scoreboard.
- **Plan:** `docs/CRITICALITY_METAGAME_PLAN.md` — specced, nothing built.
- **Why it's a prerequisite:** `SIM_EVOLUTION.md` Stage 2 (fan-voted rule mutation) is the
  Criticality *aftermath*, so it can't land until the trigger is a contest rather than weather.

**Ball-carrier moves + pre-snap recognition.** ✅ **SHIPPED 2026-08-01** — not on the original
four-item list; came out of the same thread. Stiff arm / spin / hurdle keyed off a shared `_flair`
(creativity + xFactor) and the new determination state, retro-fitted to the stretch and diving
catch so those attributes matter everywhere (`c2ef406`, `db7b522`). Plus a pre-snap run/pass read
that gives `defensiveMind` its first per-play job and gives the fakes something real to fool
(`4515ce9`, `b041642`). Regressions `test_runner_moves.py` / `test_presnap_read.py`.

## IN FLIGHT — frontend batch (handoff note, 2026-08-09)

Written as a handoff because the work spans more than one sitting. **Verify against code,
not against this note** — same rule as the rest of this file.

### Done and committed

| | where |
| --- | --- |
| Nav icons — Fantasy takes the star, Achievements a trophy from `react-icons` | frontend `dfd1585` |
| All 32 crests + league logo regenerated as svg AND png | frontend `dfd1585` |
| Box score served for finished games; DB fallback when a game is not in memory | backend `852d4c5` |
| Quarter line actually written | backend `852d4c5` |
| Playoff history per club, derived | backend `852d4c5` |
| `isAwakened` on the player payload | backend `f316df5` |

⚠️ **The crest directory was 24 clubs at the old colors.** The browser serves STATIC files
from `floosball-react/public/avatars/{teamId}.png` — not the API — so clubs 25-32 had no
crest at all and everything else was stale. Regenerate from `config.json` after any color
or mark change; the API endpoint is not what the app uses.

⚠️ **And the code had its own copy of that stale count.** `boardPieces.CREST_MAX_ID` was
still `24`, so the eight expansion clubs drew a dashed placeholder on the board, the
standings and everywhere else a crest appears — while their artwork sat on disk unused.
Fixed to 32 (frontend `dbdd11c`). The league is **32 clubs**; a literal 24 anywhere is stale,
and the ones that still *behaved* were two analysis harnesses (backend `ac6e650`).

### The three handoffs — ALL BUILT (2026-08-09)

| Handoff | Where |
| --- | --- |
| Player profile, option `1a` | frontend `dbdd11c` · backend `9396990`/`ac6e650` |
| Stats page — players + teams, one shell | frontend `aa19722` · backend same |
| Game page — the modal becomes a route | frontend `6d6a7ad`/`9f9c4f3` |

**Backend that had to come with them:**
- **`player_season_stats.performance_rating` / `.defensive_performance_rating`** (model +
  inline migration + save path + API row). Performance ratings are percentile-of-production
  against that season's pool, computed live every week and never stored — so once the pool
  moved on the reading was gone and a past season could say what a player did but not how
  well it went. Nullable, because 0 means "not calculated yet" and would read as a terrible
  year on every season predating the columns. **Not backfillable.**
- **`GET /api/stats/players`** — a season or a career, per-game or total, by position
  (offensive slot or the defensive one that player also fills) and status, with facet counts.
  ⚠️ **Two sources on purpose**: the CURRENT season is read from memory (the only place a
  game in progress exists), past seasons and careers from the DB. Reading the DB for the live
  season shows a table lagging the scoreboard by however long since the last save.
- **`GET /api/stats/teams`** — mostly a read of `team_season_stats`, but a club's GIVEAWAYS
  and SACKS ALLOWED are not on its own row: the sim credits a turnover to the defense that
  forced it, so the surrendering side only exists as a join back through `games`. ⚠️ That
  join is **REGULAR SEASON ONLY** — sweeping up the playoffs subtracts four games of
  giveaways from twenty-eight games of takeaways and reports a margin belonging to neither.
- Per-season `teamId`/`teamAbbr` on the player profile's career rows.

**Columns the designs asked for that are NOT built**, because the sim does not record them
and the handoffs' own rule is to hide a column rather than ship a table of zeros:
receiver `AIR`/`SEP` (computed per play, discarded after broadcast — only the QB's air-yards
sum is banked), defender `FR`/`TD`, and team `1ST/G`, `3RD%`, `PEN`, `TOP`.

**`GameModalNew` gained a `layout` prop rather than being forked** — the field SVG, WP chart,
replay, play rows, insights and box score are identical in both, and a copy would drift.
⚠️ On the route only the two SCORE ROWS are hidden, not the whole scores block: the frames
and innings line scores live in there, and hiding the block takes the line score away from
the two formats that have no quarter breakdown.

**Verified in all seven formats** via `tools_force_format.py` — standard, target, play limit,
chess clock, innings, frames, bust. ⚠️ **Getting a stable window is the hard part**: `fast`
and `turbo` roll the week faster than a page can load, and a game that leaves the current
round leaves `GamesContext` with it. What works is `playoff-test` (instant regular season,
compressed playoffs) plus fetching the current game id and navigating **in one browser call**;
two calls and the round has already moved. Harness: `$CLAUDE_JOB_DIR/tmp/format_run.sh`.

**Still open on the game page** (design specced, not built): the Bleachers composer's
play-specific option group (the `On that play` lines), fan posts merged into the same
reverse-chronological list as the two player voices, and the Compare view the stats page's
button opens onto. The composer currently reuses `TeamFeed` for the viewer's own club.

**Decisions already made, so they are not re-litigated:**
- **Player profile: build option `1a` (Standing), not `1b` (Banner).** They are explicitly
  not mergeable. 1a's flat panels match the front page / standings / game board already
  shipped; 1b's team-color gradient hero is a departure. One component to swap if the
  owner prefers 1b.
- **The profile's data contract needs NOTHING more.** The README asks for two additions;
  `isAwakened` shipped, and per-season `defense` was **already** in `stats[]`
  (`api/main.py`, `row.defense_stats`). Do not rebuild it.

**⚠️ The game page must be checked in ALL SEVEN formats** (owner). A format changes what a
period, a clock and a score mean, so the page cannot be signed off on standard alone. Use
`tools_force_format.py` — formats are otherwise only reachable by winning a Cores rule vote.

### Testing gotchas that cost real time

- **Kill port 8000 before starting a sim.** A readiness poll happily succeeds against a
  STALE server still holding the port, and then you are reading one database while the sim
  writes another. This produced a completely bogus "no games played" result once.
- **`GET /api/standings` returns a BARE LIST**, not the `{success, data}` envelope. Several
  endpoints do this — check before assuming.
- **`GET /api/rules` carries `gameFormat` twice** — once under `rules`, once under
  `defaults`. Reading the last match reports `standard` and looks like the override failed.
- **A fresh DB means the full onboarding flow every time** (name → 5 info steps → team).
  Clicking `Next` faster than React re-renders used to white-screen the whole app; that is
  fixed (the step index is clamped) but the flow still has to be walked.
- **The username generator can offer names it would reject** — fixed, but the generated
  list is where that class of bug shows up first.

## Bugs / smaller fixes
- **League scoring sits ~27.5 in a fresh sim vs the ~36 documented in CLAUDE.md** ⚠️ OPEN — measured
  repeatedly on 2026-08-01 and unchanged by any of that day's work. Either the parity package's
  lower generation seed showing up in a season-1 league, or real drift. ⚠️ **Note for whoever picks
  this up:** paired fresh sims CANNOT resolve small effects here — each regenerates the whole player
  pool and the run-to-run spread was 27.4–31.1 pts/g across four runs. Measure mechanics directly.
- **Docs describe a stale attention model** — `docs/WEATHER_AND_CHROME_PLAN.md` (Part II) and `docs/CRITICALITY_METAGAME_PLAN.md`
  still say four attention sources with cards at 10/wk. Development's `5dcc8dd`/`1078e7f` cut it to
  three with cards at 18, and equipped cards were contributing NOTHING on prod before that fix.
- **Criticality threshold is outrun by the season** ⚠️ OPEN — folded into the Deeper Game plan
  above (the trailing baseline). Needs a design call — the bar
  sits at 0.92× the expected resting level (permanently crossed by construction) AND is
  estimated once at week 6 from an estimator that assumes constant input, so it under-reads
  a growing league ~3×. Result: the crossing carries no information and the 30% dice roll is
  the whole trigger, so Criticality **is** random. A fixed bar can't work (the aggregate
  grows 2-3× a season); it needs a trailing baseline. Can't be validated by `simcheck` —
  FAST mode bypasses the adaptive threshold entirely. Full audit in
  `docs/AWAKENED_POWERS_PLAN.md` "Known defects".
- **Awakening has no deliberate lever** — design work, not a bug; same audit, last section.
- **`PURGE_MAX_CHANCE` (0.45) wants an owner balance pass** — the purge curve was fixed from
  a 10% ceiling to a real one, but the prod-mode value is reasoned, not sim-measured.
- **Showcase dividend rate balance pass** — `SHOWCASE_DIVIDEND_RATE` (0.13) was a calibrated starting point (sustained S ≈ the old ~3000 lump/season, top end uncapped); still wants an owner balance pass.

## Shipped (this cycle)
- **League parity + prospect true-skill package** ✅ — the top-heavy-league fix (Cranes ~26-2, 80% titles in S13 sims). **Distribution levers:** lower/wider generation seed + flattened dev rise (target ~15-20% 4-5★) and a one-time **rank-preserving percentile re-map** of the live pool at the cutover (Phase 3). **Prospect true-skill model:** three-tier ratings (`current` < `trueSkill` < `potential`) — rookies debut below their mature target and grow into it over 2-3 seasons (Phases 1-2). **Salary cap SCRATCHED** — Phase 5 built model B (`3a30b60`), then **pivoted to retention limits** as the parity model instead (re-signs are fan-vote-driven; cap code removed). Commits `674ed92`/`7e687e3`/`3a30b60`→`c8e1ec7`/`af9d51c`. Plan: `docs/PARITY_PROSPECT_PLAN.md`.
- **Playbook diversification** ✅ — a real offensive playbook layered on the sim: run concepts (power/draw/counter/sweep) with deception + execution rolls, gap coherence, and defensive counter-adaptation; play-action; route concepts (mesh/flood/screen vs coverage); RPO (QB reads the box pre-snap); trick plays (flea flicker / statue / reverse) as rare called shots. Coach-gated (aggressiveness = experimental adoption / offensiveMind = standard sophistication), situationally aware, balance-measured (concept ON/OFF for inflation), self-describing PBP with the scheme detail in the Play Insights "Play Design" row. Commits `a3e92ef`…`5c7d077`. Plan: `docs/PLAYBOOK_PLAN.md`. (Tuning `5c7d077`: flood out of PBP → insights only; trick plays cut to ~3.4/team/season from ~42.)
- **Coaching / play-calling depth** ✅ — gameplan wiring made real: `runPassRatio` + a master gameplan switch, situational pass-depth quick-game lever, adaptable coaches re-plan mid-game (not just at halftime), and a Q4 lead-protection floor so every team runs the clock better with a lead. Commits `67e60f3`/`dd03fef`/`6d93c2f`/`20b75ea`.
- **Clock / kneel / FG fixes** ✅ — score before the half + never let a scoring snap die with timeouts; kneel rules (no 4th-down kneel, no draining a stopped clock); cap awakened-kicker range; PBP: a diving catch no longer also stretches for the marker. Commits `deb11ee`/`26328c9`/`6c69afb`/`0c5cb25`/`1cab194`.
- **HoF: never induct an active player** ✅ — a ballot candidate whose `willRetire` was cleared after seeding (longevity retune / re-signed in FA) can no longer be enshrined while rostered; induction guards on actual retirement and drops stale candidates, with reactivation if they later retire for real. Regression `test_hof_active_guard.py`. Commit `445350d`. (Prod records for Chili Arthur / Briam Flumpton repaired.)
- **Rookie Pack** ✅ — a themed card pack for the current draft class (`is_rookie` templates), rotating in the shop. Commit `d9c3819`.
- **Rulebook backend** ✅ — `GET /api/rules` surfacing the current ruleset (foreshadowing the rule-mutation layer). Merged `a8844ce`.
- **Team Markets → Facilities rework** ✅ — fan-funded, fan-voted Facilities (Market = fanbase / Treasury = money / Facilities = built perks driving Appeal → FA order); live-wired funding, contribution achievements (Patron/Benefactor/Underwriter), fully-funded projects build immediately mid-season. Merged via `03bb474`. Plan: `docs/MARKETS_FACILITIES_PLAN.md`.
- **Sim Evolution — Layer 4 (Criticality)** ✅ — awakened powers + the league-wide Criticality fire framework; event paced to ~1/season, uncapped suppressions, `criticality_enabled` admin toggle drives the whole event. Merged via `a690f87`/`6e1e1d1`. Plan: `docs/AWAKENED_POWERS_PLAN.md`.
- **Card Vault + Showcase** ✅ — permanent Vault (trash/reorder/team-sort, vault-aware Level Up + equip exclusion), Showcase weekly-dividend payout + per-card scoring transparency + sets paytable. Merged via `fdc8a6f`/`763daf8`. (Dividend rate balance pass still open — see Bugs.)
- Card-effect tuning pass (Showoff base card OP) ✅
- Bracket achievement tiers unlock only at Floos-Bowl end (not incrementally) ✅
- Day-end site slowness (synchronous email sending off the hot path) ✅
- Playoffs: team streak/form keep moving; games-played tracks regular season only; round-1 bye fatigue reprieve ✅
- Reactions: pointerdown gesture-gate (phantom-reaction fix) ✅
- Front Office: FA Requisition reworked — **thresholdless ranked-choice** (any ballots resolve via IRV to the most-wanted available targets; no probability roll, no pass/fail). Front Office shows the ranked **priority target list**, not a "RATIFIED X/Y votes %" tally. Makes the old floor-2-vs-1 concern moot (no threshold at all). ✅ (backend `ac36be7`, frontend `afebc8a`)
- FA Requisition — **position fill-priority** ✅ (committed `ee47fdc`): new optional `position_priority` on the FA ballot — fans drag-rank all 5 positions (QB/RB/WR/TE/K) for which slot to fill FIRST once voted players run out. Borda-aggregated per team (`gmManager._aggregatePositionPriorities`), consumed by `playerManager._attemptRosterFill` to OVERRIDE best-rated in the fallback (so a team that ranked QB/WR above K won't auto-grab a higher-rated kicker). New `gm_fa_ballots.position_priority` column + migration; `resolveSignFaVotes` now returns a 3-tuple; resolved order surfaced as `faPositionPriority`. UI: a "Set fill priority" toggle + reorder rows in `FaBallotModal`. Full ranked voted list already shown ("Free Agent Vote Tallies" in the FO). Validated via simcheck (rosters 6/6, best-available fallback unchanged with no ballots). ✅
