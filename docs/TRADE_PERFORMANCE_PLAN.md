# Trade Value and Player Performance Plan

Status: PLANNED, nothing built (2026-11-27). Owner direction from the season-16 trade window.

## The question

Do GMs account for a player's performance in trades, as they do for contracts?
Season 16 example: the Dry Heat send a 4-star TE (career performance 81) to the
Midnights for a 2-star TE (career performance 92) plus a pick.

## How it works today

- `FrontOfficeBrain.perceivedValue` = forward projection (`seenForward`) + scout error
  + `performanceAdjustment`, times `positionValue`.
- `performanceAdjustment`: mean (performance - rating) over the last
  `FO_PERF_HISTORY_SEASONS` (3), zero inside `FO_PERF_DEADBAND` (10), excess x
  `FO_PERF_WEIGHT` (0.5) x trust (`FO_PERF_SINGLE_SEASON_TRUST` 0.5 on one season),
  capped at `FO_PERF_MAX_ADJUST` (8). The owner's 2026-08-31 ruling.
- `_resultsCredit` (re-signs, cuts, plan re-sign terms): last season only,
  performance minus rating, amplified by team win%, weighted by adaptability.
- **In trades, performance reaches only the BUYER's read of the incoming player**
  (`bidFor` -> `perceivedValue`). These read raw rating with no performance:
  - the seller's ask (`_priceListing` -> `trading.askAndFloor(ratingFor(...))`)
  - the displaced player (`_displacedBy`)
  - the pipeline value (`_pipelineValue`)
  - swap pieces in `_tradeableAssets` (`playerRating`)
- Proposal 33: Tuggenay's four seasons at 89-94 on a 73 rating count nowhere; he is
  valued at 0.94 and the S18 R1 pick (31.66) is nearly the whole payment.
- ⚠️ The cancellation principle (CLAUDE.md, `nowWeight`, position weight): a term
  applied identically to both sides cancels out of WHETHER a trade happens.
  Sell-high / buy-low needs GMs to disagree.

## Owner's model

1. **Skill sets the baseline; performance raises or lowers it.** That is selling high
   and buying low: sell when a player's stock is high, buy when it is low and you
   think he can perform better, for example with better players around him.
2. **Scouting should tell WHY a player underperforms his skill**: environment or
   mental makeup. Better-scouting teams find diamonds in the rough more easily.
3. **The seller moves on** because the GM no longer believes in the player, or thinks
   he will not reach his potential on that team.

## Measured on the 11-23 prod snapshot (pre-attribute-pass engine)

About 2,400 player-seasons. Gap = performance minus that season's rating.

Persistence of the gap, season t to t+1 (slope):

| Group | Slope |
|---|---|
| All | 0.52 |
| QB | 0.64 |
| RB | 0.68 |
| WR | 0.52 |
| TE | 0.49 |
| K | 0.12 |
| Stayed on team | 0.55 |
| Changed teams | 0.33 |

What explains the gap, controlling for rating level (rating points per 1 SD; R2 for
rating only -> + teammates -> + mental):

| Pos | Rating | Teammates | Mental | R2 |
|---|---|---|---|---|
| QB | -7.0 | +1.4 | +3.1 | .30 -> .32 -> .39 |
| RB | -1.6 | +1.1 | -0.2 | .06 -> .08 -> .08 |
| WR | -3.6 | +1.8 | +0.2 | .20 -> .26 -> .26 |
| TE | -2.3 | +1.1 | +0.3 | .09 -> .11 -> .11 |

- Teammates = the players who feed him (a receiver's QB; a QB's receivers and TE;
  a back's TE and QB). Mental = mean of discipline, focus, resilience, self_belief,
  pressure_handling, attitude, instinct, creativity.
- **Environment is real at every position**, modest (+1.1 to +1.8 per SD).
- **Mental makeup matters for QBs only** (consistent with the owner's 2026-11-24
  ruling that a QB's decision-making picks the target).
- **Most of the gap is neither**: a persistent player-specific part the rating does
  not capture, plus noise.
- For movers, a change in teammate quality predicted ~0 of the next gap; the
  teammate-average measure is crude.
- ⚠️ **This is the OLD engine.** The 11-24 attribute pass changed what drives
  production (the RB discipline cliff, which shows as raw RB discipline -0.38, is
  gone). Gaps should be smaller and come from different places. **Re-measure at the
  end of season 16, on games played on the new engine, before setting any weight.**

## Design

**Stock price (public).** Every GM sees rating plus recent performance.

**Each GM's read (private, scouting-gated).** A GM splits a player's gap into:
- **Environment**: goes away when he moves; re-read against the NEW team's
  supporting cast, so a receiver held back by a poor QB looks like a bargain to a
  team with a good one.
- **Player-specific** (mental makeup, mostly QBs, plus the persistent residual):
  travels with him.
- **Noise**: regresses.

A strong scouting team (`scoutingVision`) splits it accurately. A weak one sees only
the total: it treats a slump as who the player is, or a hot streak as permanent.
That is where diamonds in the rough come from.

**The seller's two reasons to move on**, both from the same read:
- "I don't believe in him anymore": weak scouting or a low-patience GM takes the
  slump at face value and values him below the market.
- "He won't reach his potential here": a good scout correctly reads the gap as
  environmental and not fixable on this roster (poor QB with years left), so selling
  to a team with a better setup is rational.

**The buyer** values him on its own read, in its own environment. A trade happens
when the buyer's read beats the seller's.

**Pricing applies to every piece**: the seller's ask, the displaced player, the
pipeline value and swap pieces all read the performance-adjusted value, each through
its own GM's read. Possible `sell_high` / `buy_low` listing and inquiry triggers.

## Order

1. This note.
2. Build the mechanism on `next-season`, environment and mental weights as
   placeholders.
3. End of season 16: re-measure persistence and the decomposition on the new engine,
   then set the weights from that.

## Open owner decisions

- Replace the 2026-08-31 deadband/cap rule with measured persistence?
- Trades only first, or contracts (re-signs, FA draft) too? Recommended: trades first.
