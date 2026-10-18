# Base attributes -- design (draft)

Owner, 2026-10-18, on the running back tier check: *"this might be a good time to start thinking about the player
attribute generation change that I've sketched out"* (the sketch: `ATTRIBUTE_MODEL_NOTES.md`, "The bigger idea: base
attributes, with skills derived from them"). A draft to decide on, not a plan to build yet. Open questions are at the end.

## Why now: what the tier check found

The physics engine was fitted with average players, then checked by rating tier (`tools/nfl_reference/tiers.py`) and on
real rosters against the NFL's spread between players with each player's luck taken out
(`tools/nfl_reference/player_spread.py`, NFL 2021-23):

| | NFL true sd between players | Ours, real rosters |
|---|---|---|
| RB yards per carry | 0.37 | 0.81 |
| QB completion | 2.2 pts | 3.2 |
| QB yards per attempt | 0.51 | 0.82 |
| QB sack rate | 1.7 pts | 0.6 |

The running back is the clearest. Each body attribute alone moves a carry a moderate amount (72 -> 86: speed +0.46, agility
+0.52, power +0.50 yards a carry), and they add. The spread is wide because in our league a back's speed, agility and power
move together -- correlation 0.90-0.92 -- so a good back is good at all of them and the three effects stack. Softening the
one double-counted factor in a back's strength in contact narrowed it only 0.81 -> 0.76; the moves and the arsenal are
not it (0.76-0.78 with them off).

## The cause: two seeds, and everything drawn tight around them

`playerManager.createPlayer(position, physicalSeed, mentalSeed)` (`managers/playerManager.py:954`): each player gets a
physical seed and a mental seed, each N(78, 10) clipped 60-100 (`constants.GEN_TRUESKILL_MEAN/STD`). Then
(`floosball_player.PlayerAttributes.getPlayerAttributes`, `floosball_player.py:1027`):
- every body attribute is N(physicalSeed, 3) -- the seed's spread (sd 10) swamps the attribute's own (sd 3), so any two
  body attributes correlate ~100/109 = 0.92;
- instinct, focus, creativity, discipline are N(mentalSeed, 5): ~0.8;
- the seeds are independent, so body and mind are uncorrelated -- the one structure the league already has.

Measured on the current league (real rosters), mean correlation between attributes of a group:

| Position | body-body | mind-mind | body-mind |
|---|---|---|---|
| QB | +0.86 | +0.55 | +0.22 |
| RB | +0.88 | +0.58 | +0.07 |
| WR | +0.75 | +0.54 | -0.05 |
| TE | +0.82 | +0.55 | -0.22 |
| K | +0.85 | +0.54 | -0.19 |

## What real bodies look like: the NFL combine

`data/datasets/nflverse_combine.csv` (2000 on), within position:

| | RB | WR | TE | QB |
|---|---|---|---|---|
| 40 yd (speed) ~ 3-cone (agility) | +0.31 | +0.26 | +0.49 | +0.44 |
| 40 yd ~ bench (strength) | -0.13 | -0.15 | -0.26 | -- |
| 3-cone ~ bench | -0.05 | +0.02 | -0.11 | -- |
| 40 yd ~ weight | +0.27 | +0.24 | +0.38 | +0.25 |

(Times: lower is faster, so +0.31 means the fast in the 40 tend to be quick in the cone; speed and strength are slightly
OPPOSED, through weight.) Real players at a position are fast OR strong OR quick in many combinations; ours are one number.

## The proposal (the sketch, made concrete)

**A few bases, nearly independent, and the skills drawn from them.** Each base is drawn per player; each skill is a
weighted mix of bases plus its own noise. Correlation between skills then falls out of which bases they share.

Body (the combine is the reference):
- **Speed** -- top speed, long acceleration. (40 yd, flying splits)
- **Quickness** -- start, change of direction, footwork. (3-cone, shuttle, short splits; correlates ~+0.3-0.5 with Speed)
- **Strength** -- power, mass, holding and breaking contact. (bench, weight; ~-0.2 with Speed)
- **Coordination** -- hands, accuracy, ball skills, timing of the body. (no combine test: judgment)

Mind (as sketched):
- **Reading** -- instinct, vision: seeing what the play is.
- **Composure** -- focus, poise, discipline: doing it under pressure.
- **Daring** -- creativity, xFactor: willingness to try something. Can enter discipline with a negative sign, so the
  gunslinger and the game manager are generated rather than accidental.

Skills (what the engine reads today), for example:
- speed = Speed; agility = Quickness (with a little Speed); power = Strength
- hands = Coordination; accuracy = Coordination (+ Composure for a passer?); armStrength = Strength + Coordination
- reach = size (Strength-linked) -- or its own base
- instinct, vision = Reading; focus, discipline = Composure (discipline - Daring); creativity, xFactor = Daring

**Talent still exists.** A player's overall level is a draw too, and each base is talent plus a base-specific deviation,
so bases correlate a little (a good player tends to be good) -- but at the combine's level (~0.0-0.4 between body
bases), not 0.9. Position sets which bases a position draws high (a back's Speed and Strength around his talent, a
receiver's Speed and Coordination), and how much each one can vary.

## What it fixes, and what it changes

- **The spread.** A back's speed, agility and power stop stacking: the 90th-percentile back is great at some of them, not
  all, and the yards-per-carry spread narrows toward the NFL's without softening what any attribute does in the engine.
  (To be measured: regenerate a league, re-run `player_spread.py sim`.)
- **Styles.** The fast back who is not strong, the power back who is not quick, the possession receiver -- the archetypes
  the arsenal already reads (`arsenalOf`'s attribute contrasts) -- become common instead of rare.
- **Ratings.** The rating formula (`floosball_player.py`: skillRating per position, overall = (skill x 3 + playMaking +
  xFactor) / 5) keeps working on the skills; with less correlated skills the same rating covers more different players,
  and the rating spread itself narrows (fewer players are high at everything). Tiers (S >= 92, A >= 84...) may need
  re-cutting to keep the star counts.

## What it touches (from the code map)

- **Generation**: `createPlayer` and every caller -- founding league, retirement backfill, supply top-up, rookie class,
  last-resort free agent (`playerManager.py:841, 3864, 3959, 4069, 4174, 4338`).
- **Potential and development** (`player_development.py`): today only physical primaries train, mental attributes do not
  (attitude and discipline drift +-5). Do bases develop, or skills? trueSkill / potential per attribute, the late
  bloomer, the 11-point prospect discount.
- **Derived attributes**: xFactor, vision, routeRunning, blocking, playMakingAbility (`floosball_player.py:947-957`);
  poise, flair, touch at read time; the defensive attributes (CB / S / LB / DE from the offensive ones,
  `floosball_player.py:1150-1228`).
- **Readers**: the physics engine (hundreds of reads, but of the SKILLS, which keep their names -- no change needed),
  the legacy engine, `archetypes.py` / `skills.py`. Cards read only `playerRating`; the front office reads playerRating,
  ceilings and attitude.
- **Database**: `player_attributes` columns for the bases (inline migration), and **back-filling every existing player**
  -- estimate bases from his current skills (a least-squares fit of the derivation), so nobody's displayed attributes
  jump.
- **What fans see**: the profile shows skills today; bases could be shown, or stay internal.

## Decided (owner, 2026-10-18)

- **Visibility: decide later.** Build the bases internal; profiles keep showing skills until we see how bases read.
- **Existing players: regenerate their skills** from bases (not a back-fill that freezes today's numbers).
- **The talent link: measure first.** A dial, chosen by how the engine's spread compares with the NFL's.
- **Design doc first**, then code.

## How a player is drawn

**Scale.** Bases are on the same 60-100-ish scale as ratings, centred where attributes are today: mean
`GEN_TRUESKILL_MEAN` (78), and each base's spread across players kept at today's attribute spread (sd ~10), so the
LEVEL of the league does not move -- only how a player's numbers relate to each other.

**Two talents, as now.** Body talent and mind talent stay separate, independent draws (they already are; that part of the
league is right). Each base is its talent plus a deviation of its own:

    base = sqrt(r) * talent' + sqrt(1 - r) * own'      (both standardised, then scaled to mean 78, sd 10)

`r` is **the talent link** (`BASE_TALENT_LINK`, the dial): the correlation between any two bases of a group. 1 is today
(one number); 0 is fully independent. The combine says ~0.3 for speed-quickness and slightly NEGATIVE for speed-strength,
which one dial cannot express, so the body has one more term:

- **Size**, a hidden per-player draw (not a base anyone reads): Strength `+= k * size`, Speed and Quickness `-= k * size`.
  It is what makes the strong slower; `k` is set so speed-strength lands near the combine's -0.15 at the chosen `r`.

**Skills from bases.** Each skill the engine and the game read is a weighted mix of bases plus a small own deviation
(sd 3, as today's within-player spread), clipped 60-100 as now:

| Skill | From | Note |
|---|---|---|
| speed | Speed | |
| agility | 0.8 Quickness + 0.2 Speed | the combine's speed-cone link, partly |
| power | Strength | |
| hands | Coordination | |
| reach | 0.5 Strength + 0.5 own | length goes with size; not a base |
| armStrength | 0.6 Strength + 0.4 Coordination | |
| accuracy | Coordination | composure under pressure is already `poise` |
| legStrength | 0.7 Strength + 0.3 Coordination | |
| instinct | Reading | |
| focus | Composure | |
| discipline | 0.7 Composure - 0.3 (Daring - mind talent) | the bold are less disciplined: the gunslinger falls out |
| creativity | Daring | |

Derived attributes keep their formulas (`floosball_player.py:947-957`: xFactor, vision, routeRunning, blocking,
playMakingAbility) and read the new skills; so do the defensive ones (CB / S / LB / DE from the offensive skills).
The locker-room pool (attitude, resilience, selfBelief) and the independent rolls (pressureHandling, defensiveTalent,
luck...) stay as they are: personality, not ability.

**Position.** Today a position names three "primary" attributes but draws every attribute around the same seed. First
version: the same -- every base centred on the talent -- so the change is only the correlation. Position profiles (a
back's Strength and Speed drawn a little higher than his Coordination) are a later step, measured on their own.

## Ratings

The rating formulas stay (skillRating per position; overall = (skill x 3 + playMaking + xFactor) / 5). A rating averages
skills, and less correlated skills average to a NARROWER spread -- fewer players are high at everything -- so the same
talent spread gives fewer stars and fewer scrubs. Cards, tiers (S >= 92...) and the front office all read
`playerRating`. Two options, to be measured:
- keep the rating distribution where it is by widening the talent spread to compensate (more stars at the same counts),
- or re-cut the tiers to the new distribution.
The first keeps every downstream system's assumptions; the doc's working choice.

## Development and potential

Today (`player_development.py`): only physical primaries train, per attribute, capped at trueSkill with a chance to
overshoot to potential; mental attributes do not develop (attitude and discipline drift +-5). Proposal: **development
moves bases**, skills are recomputed from them (with each skill's own deviation kept fixed for the player), and
trueSkill / potential become per base. That makes an age curve per base possible -- Speed peaking early and fading first,
Strength later, Reading growing with experience (`ATTRIBUTE_MODEL_NOTES.md`) -- but the first version keeps today's
single curve, applied to bases instead of skills. Prospects (the 11-point entry discount, the late bloomer) discount the
bases.

## Existing players (regenerate)

A one-shot migration, guarded by an app_setting like the other one-shots (`_collapseLiveGenerationalNames`):
1. Fit each player's two talents from his current skills (the mean of his body skills, of his mind skills), so a star
   stays a star.
2. Draw his bases around them with the new structure, from a seed fixed by his player id (reproducible).
3. Recompute his skills; constrain the draw so his `playerRating` moves no more than ~2 points (redraw otherwise), so
   cards, tiers and the front office see the same player at almost the same value.
4. Re-derive trueSkill / potential per base with the same headroom he had.
Season-to-season stats keep their history; a fan sees his attribute bars change once. Run on a copy of production first.

## Measuring it (before any database work)

Behind a flag (`BASE_ATTRIBUTES`), regenerate a test league's players in memory and run the existing harnesses against
it:
- attribute correlations by position against the combine (`nflverse_combine.csv`);
- `player_spread.py sim`: real-roster spread against the NFL's (RB ypc true sd target 0.37; QB comp / Y/A / sack);
- the rating distribution and tier counts against today's;
- `tiers.py` and the archetypes (`arsenalOf` picks, `tiers.py ... profile:`);
- the league averages (`scorecard.py`) unchanged.
The talent link `r` is chosen from these: the smallest `r` that keeps the game's stars visible while the spreads land
near the NFL's.

## Still open

1. **Visibility** (decided: later).
2. **The base list**: add Size as a real base (height, reach, mass), or keep it hidden? Experience (earned, grows with
   games) -- part of this, or its own step?
3. **Development by base**: one curve for all bases at first (proposed), or per-base age curves now?
4. **Ratings**: hold the distribution (proposed) or re-cut the tiers?
