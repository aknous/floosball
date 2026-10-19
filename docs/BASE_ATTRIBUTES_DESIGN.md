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
- **Size is a real base** (height, reach, mass), not a hidden draw.
- **Per-base age curves now**, part of this project.
- **Ratings: hold today's distribution** (widen the talent spread to compensate), so cards, tiers and the front office keep
  their spread.

## How a player is drawn

**Scale.** Bases are on the same 60-100-ish scale as ratings, centred where attributes are today: mean
`GEN_TRUESKILL_MEAN` (78), and each base's spread across players kept at today's attribute spread (sd ~10), so the
LEVEL of the league does not move -- only how a player's numbers relate to each other.

**Two talents, as now.** Body talent and mind talent stay separate, independent draws (they already are; that part of the
league is right). Each base is its talent plus a deviation of its own:

    base = sqrt(r) * talent' + sqrt(1 - r) * own'      (both standardised, then scaled to mean 78, sd 10)

`r` is **the talent link** (`BASE_TALENT_LINK`, the dial): the correlation between any two bases of a group. 1 is today
(one number); 0 is fully independent. The combine says ~0.3 for speed-quickness and slightly NEGATIVE for speed-strength,
which one dial cannot express -- that is what **Size** does.

**Size** is a fifth body base (owner: a real base). It is drawn like the others, but it is about build, not ability: it
pushes the skills that a bigger body is better or worse at --
- up: power, reach, mass (and so his weight in every collision, block and tackle),
- down: speed and agility (the combine: 40 yd ~ weight +0.24-0.38, heavier is slower; bench ~ weight +0.15-0.31).
So a big back is strong and slow, a small one quick and light, at the same talent; the speed-strength opposition falls out
of it. Its spread within a position is the combine's weight spread (~7% of a position's mean); positions differ in mean
size the way they already do in mass (`field_state.MASS_BY_SLOT`).

**Skills from bases.** Each skill the engine and the game read is a weighted mix of bases plus a small own deviation
(sd 3, as today's within-player spread), clipped 60-100 as now:

| Skill | From | Note |
|---|---|---|
| speed | Speed - 0.25 (Size - talent) | heavier is slower |
| agility | 0.8 Quickness + 0.2 Speed - 0.2 (Size - talent) | the combine's speed-cone link, partly |
| power | 0.7 Strength + 0.3 Size | |
| hands | Coordination | |
| reach | 0.7 Size + 0.3 Coordination | length is size; using it is coordination |
| mass (engine) | position mass x (0.6 + 0.4 Size / 80) | today `massOf` reads power; the one engine change |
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
version: the same -- every base centred on the talent (Size centred on the position's build) -- so the change is the
correlation. Position profiles (a back's Strength and Speed drawn a little higher than his Coordination) are a later
step, measured on their own.

## Ratings (decided: hold the distribution)

The rating formulas stay (skillRating per position; overall = (skill x 3 + playMaking + xFactor) / 5). A rating averages
skills, and less correlated skills average to a NARROWER spread -- fewer players are high at everything. Cards, tiers
(S >= 92...) and the front office all read `playerRating`, so the talent spread is widened until the regenerated league's
rating distribution (mean, p10 / p50 / p90, the share in each tier, per position) matches today's. The widening is
measured, not derived: it depends on `r`.

## Development and potential (decided: a curve per base)

Today (`player_development.py`): one career arc per player -- rise to a peak at 55-65% of his longevity
(`DEV_PEAK_FRACTION_LOW/HIGH`), plateau, decline -- applied to his physical primaries only, each capped at its trueSkill
with a chance to overshoot to potential; mental attributes do not develop (attitude and discipline drift +-5).

Proposal: **development moves bases**; skills are recomputed from them (each skill's own deviation fixed for the player);
trueSkill / potential become per base. Each base has its own arc, as a share of longevity (to be measured and fitted):

| Base | Peak (share of career) | Then |
|---|---|---|
| Speed | early, ~0.40-0.50 | the first to fade, and steepest |
| Quickness | ~0.45-0.55 | fades after Speed |
| Strength | later, ~0.60-0.70 | holds, slow decline |
| Size | early, then stable | a little up in the first seasons, flat |
| Coordination | ~0.55-0.65 | slow decline |
| Reading | late, ~0.80-0.95 | keeps growing nearly to the end (experience) |
| Composure | late, ~0.70-0.85 | slow |
| Daring | early | eases with age |

So a veteran is slower but reads the game better, and a young star wins on his legs -- careers get a shape a fan can
follow. **Reference to fit against:** the tracking sets carry birth dates (BDB 2021 / 2023 `players.csv`), so top speed and
acceleration by age within position can be measured; season stats by age (play-by-play with rosters) give the rest. The
mind bases have no direct NFL measure; their arcs are judgment, checked by what they do in the engine.

Prospects (the 11-point entry discount, the late bloomer) discount the bases. Mental attributes developing at all is new:
today they are fixed for a career.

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

## Experience (owner, 2026-10-18: *"lets figure out how experience works"*)

**What it is.** Knowledge of the game, earned by playing it -- not generated, and never lost (the body ages, what he has
learned does not). It is the half of anticipation the skills model left for later (`PLAYER_SKILLS_DESIGN.md`, settled
2026-10-08): everybody forecasts where another man CAN be; experience is predicting what he will DO. Reading is how much
of the field a man can take in; experience is how much of it he has learned to use.

**How big, in the NFL** (`tools/nfl_reference/pbp_experience.py`, the same passer one season to the next, 2016-24):
year 1 -> 2 completion +2.3 points and +0.31 yards an attempt (about one NFL standard deviation between passers); after
that within noise (n 25 / 19 / 13 / 8 by season). So the whole effect, rookie to veteran, is bounded at about that size.

**Decided (owner):**
- **Earned by games played** -- every game the same, both ways (in this league he plays offense and defense).
- **Grows steadily over a career**, not front-loaded like the NFL's: a long career keeps a visible edge (a story a fan
  follows). Proposed: 0 at his first game, about half by his third season (84 games at 28 a season), about 85% by his
  sixth, full by his eighth to tenth -- `experience = 100 x (1 - exp(-games / G))` with `G` about four seasons. The SIZE
  of the rookie-to-veteran difference stays the NFL's; only its pace is the game's.
- **It changes decisions, never the body**, in all four places:
  1. *Reading others' decisions* -- the anticipation layer: a runner reading the breakdown (`ANTICIPATE_BREAKDOWN`, today
     by vision alone), a tackler reading the cut before it comes (`TackleDice`'s side read), a corner jumping a route he
     has seen (the corners'-minds skill, still to build).
  2. *Fewer bites on deception* -- play-action (`seesThrough`), the pump fake and the look-off (`readsTheEyes`), the
     double move (`RunRoute._doubleMoveBite`).
  3. *Faster reads* -- a defender knowing it is a run (`runReadSeconds`), a passer working his progression, a back
     picking his hole.
  4. *Fewer rookie mistakes* -- a passer holding the ball and throwing into coverage, a missed assignment in protection.
- **Reading keeps its late growth too**: both add.

**How it enters.** Each of those places already reads a mind attribute (instinct, vision, discipline). Experience shifts
that attribute for that use, by up to `EXPERIENCE_SWING` rating points either side of the league's average experience --
so a league-average player is unchanged and the fit made with average players holds; a rookie reads as a few points
worse, a ten-year veteran a few better. The swing is sized so a rookie and a veteran of the same talent differ by about
the NFL's year-one gap in what they produce (completion ~+2, Y/A ~+0.3 for a passer), measured with `tiers.py` holding
everything else equal.

**Stored or derived.** Derived from his career games played (the career stat line already counts them), so nothing new
to store or keep in step; a migrated player starts with the experience his career earned. Prospects who have not played
start at 0.

**Out of scope, noted:** familiarity with teammates or a system (chemistry) is a different thing -- it belongs to the
team, not the man.

## Still open

1. **Visibility** (decided: later) -- experience in particular reads as a story; a candidate to show first.

## Build order (once the doc is agreed)

1. Generation behind `BASE_ATTRIBUTES`: bases, Size, skills from bases; an in-memory regenerated league.
2. Measure it (above) and choose `r` and the talent widening.
3. `massOf` from Size (the one engine change); re-run the scorecard and tiers.
4. Per-base development; measure age curves against the NFL (top speed by age) over simulated careers.
4b. Experience: derived from career games; `EXPERIENCE_SWING` into the four decision places; sized against the NFL's
    year-one gap.
5. Database columns for the bases (inline migration), load / save, and the regeneration of existing players on a copy
   of production.

## Steps 1-2 done (2026-10-18)

Built: `base_attributes.py`; new players from bases under `FLOOS_BASE_ATTRIBUTES`; the harness's real league regenerated
under `FLOOS_REGEN_BASES` (talents fitted from his skills, seed fixed by his id -- the migration's method). Ratings
stretched back per position (`RATING_STRETCH`, owner: *"stretch the rating"*): widening the attributes to hold the ratings
would have widened the play spread back with them, since a rating averages the same skills play is made of.

The sweep (`BASE_TALENT_LINK` 0.20 / 0.35 / 0.50), regenerated league: 0.20 lands on the combine's speed ~ power and
agility ~ power (backs -0.11 / +0.02 against -0.13 / -0.05) and the closest spread; chosen (owner). Agility rebuilt 0.9
Quickness + 0.1 Speed (speed ~ agility backs +0.48, receivers +0.32, tight ends +0.48; combine +0.31 / +0.26 / +0.49).
The league lost yards a carry (3.99): refit by the run block's shed rate, 0.20 -> 0.16 for a league drawn from bases only
(`RUN_DICE_SHED`).

Regenerated league against the NFL: RB ypc 10th / median / 90th player 3.45 / 4.13 / 4.92 (3.57 / 4.27 / 5.02), true sd
0.41 (0.37; today 0.81); QB completion sd 2.6 (2.2; 3.2), Y/A 0.64 (0.51; 0.82), sack 1.4 (1.7; 0.6). League: ypc 4.22, sacks
6.3%, INT 2.44%, Y/A 7.65, YAC 5.43 -- held. Next: step 3, mass from Size.

## Step 3 done: mass from Size (2026-10-18)

`Actor.size` (None for a player not drawn from bases, who still weighs by power) and `Actor.mass` from it
(`MASS_FROM_SIZE`); the harness passes Size in every attribute dict it builds (`realroster_check._sizeOf`). ⚠️ CENTRED: the
engine was fitted weighing a man by compressed power (mean 80.5, sd 4.7 on the skill positions); Size is uncompressed
(mean 78, sd ~10 -- build, not ability, so not pulled toward the league mean). Used raw, every body was ~1% lighter and the
run game rose (ypc 4.22 -> 4.38, stuffed 17.2 -> 16.0%); centred on 80.5 (`MASS_SIZE_CENTRE`) it is back within noise
(4.16, 16.9%), and the wider spread of weight is the build's (~5% of a position's weight; NFL ~7%). Spread between players
held (RB true sd 0.41, QB completion 2.2). Next: step 4, per-base development, and 4b, experience.

## Step 4 done: per-base development (2026-10-18)

**The NFL reference** (`tools/nfl_reference/bdb_speed_by_age.py`, a player-season's top speed = his three fastest games):
the cross-section holds to about 25 and falls about 0.1 yd/s a season after (receivers 9.3 -> 8.5, defensive backs
9.7 -> 9.0 from 25 to 31 on special teams -- survivors, so an underestimate); the same man 2021 -> 2023 (snap to throw)
falls a further 0.15 yd/s a year past 27 against the young. ⚠️ Within a player the tracking is noisy (sd ~1 yd/s from one
season to the next: role and play mix), and each source drifts as a whole from one season to the next (special teams
-0.18 yd/s a season at every age), so only the shape and the rough size are usable. One speed point is 0.035 yd/s (`field`),
so about 3 points a season after 26, ~15 by 30. The old arc already lost about that much; it peaked late (0.55-0.65 of
longevity, ~26).

**Built.** A player drawn from bases carries his bases today, his true bases (what he grows into), his potential bases
(true + up to `POTENTIAL_HEADROOM`, Size 3) and his skills' own deviations, drawn once (`drawPlayer`). Each offseason every
base runs the old arc (`PlayerDevelopment.developmentChange`, refactored out of `developAttribute`; the old path is
byte-identical) on its own clock and pace (`AGING`), and his skills, true skills and potentials are recomputed from them
(`syncSkills`), so everything reading the skill tiers -- the expected and ceiling ratings, the scouted band, the front
office -- keeps working. The entry discount and the late bloom act on the bases; the expected and ceiling ratings lift the
bases (mind too) rather than the skills. Mental attributes develop for the first time.

| Base | Peak (share of longevity) | Rise | Decline | Rookie discount |
|---|---|---|---|---|
| Speed | 0.35-0.45 | 1.0 | 1.0 | full |
| Quickness | 0.45-0.55 | 1.0 | 0.9 | full |
| Strength | 0.60-0.70 | 1.0 | 0.7 | full |
| Coordination | 0.55-0.65 | 1.0 | 0.6 | full |
| Size | 0.15-0.25 | 0.5 | holds | 0.3 |
| Reading | 0.85-0.95 | 0.5 | 0.15 | 0.4 |
| Composure | 0.70-0.85 | 0.6 | 0.25 | 0.3 |
| Daring | 0.15-0.30 | 0.5 | 0.20 | none |

**Measured** (`tools/career_check.py`, 800 careers a position, the old arc and bases from the same seeds, an average
coach, seasons inside a career = up to longevity + 1):
- top speed peaks in season 3 (~24) and is 0.38 yd/s below his best by season 9 (~30), against the NFL's ~0.4-0.5; the old
  arc 0.22, peaking a season later;
- Reading grows through the career (73 -> 79), Composure to about season 7 (75 -> 79), Daring eases (78 -> 70), so
  discipline rises with age (75 -> 81) -- the veteran is steadier, the rookie bolder;
- ⚠️ THE STRETCH WAS REFITTED ON CAREERS. A player's bases rise and fall together, so the stretch fitted on new players
  magnified the career arc too: the league (every season inside a career) came out wider and backs lower (RB 71.3 sd 7.8
  against 73.2 sd 7.2). `RATING_STRETCH` refitted so the league's mean and spread are the old arc's (`FLOOS_FIT_STRETCH=1`):
  QB 73.1 sd 7.0 (old 73.9 / 7.0), RB 73.2 / 7.6 (73.4 / 7.6), WR 73.2 / 7.3 (73.2 / 7.2), TE 71.7 / 6.6 (71.9 / 6.8), K 74.5 /
  7.1 (74.6 / 6.8). A new back rates ~2 above today's at his true skill, since his speed fades sooner;
- the career shape is a little stronger: rookies rate 2 lower than today's (68.9 against 70.9; the mind takes part of the
  discount) and the peak 0.4 higher.

Bases live in memory only until step 5 (a player loaded from the database has none and keeps the old arc). Next: 4b,
experience.

## Step 4b done: experience (2026-10-18)

`base_attributes.experienceOf(games)` = 100 x (1 - exp(-games / 112)): half by his third season, ~85% by his sixth.
`Player.experience` derives it from his career games (`careerStatsDict['gp']`), so nothing new is stored. In the engine
an actor carries `experience` (None = the league's average man, so every fixture and harness built without it is
unchanged) and `field_state.experienced(a, value)` shifts the mind attribute a decision already reads:
2 x `EXPERIENCE_SWING` x (experience - league mean) / 100. The league mean is the league's own
(`setLeagueExperience`; the harness sets it from its roster, 56.5 locally; 58 derived for a league of 4-10-season careers).

**Where it reaches** (decisions only -- never his eyes, his reaction or his body):
1. *Reading others' decisions*: the runner's read of a tackler's breakdown (`football_skills.anticipation`), the tackler's
   read of the cut (`TackleDice`), the passer leading his receiver to where he will be (the lead, `anticip`), a back
   trusting a block to get there (`aboutToBeBlocked`).
2. *Fewer bites*: play-action and every fake (`seesThrough`), the passer's eyes and the look-off (`readsTheEyes`), the double
   move (`_doubleMoveBite`).
3. *Faster reads*: a defender knowing it is a run (`runReadSeconds`), a read in the progression (`readSecondsFor`), the
   passer's read of a window (`_seenOpenness`, the trust in a look).
4. *Rookie mistakes*: holding the ball when nothing comes open (scramble patience).
⚠️ NOT the throwing window: discipline there is caution, and caution is throwaways (discipline 60 -> 99: completion -4.2,
throwaways 3.0 -> 10.7%); the NFL's second-year passer does not throw away more, he completes more.

**Sized** against the NFL's year-one gap for the same passer (`pbp_experience.py`: completion +2.27 se 0.85, Y/A +0.31 se
0.13, INT -0.03, sacks -0.28 se 0.40), rookie (0) against veteran (100), everything else as drawn (`tiers.py qb N experience
0 100`): swing 9 -> completion +1.4, Y/A +0.14; 14 -> +2.9, +0.21, sacks -2.2, INT -0.1. **12** chosen (about +2.4 / +0.2).
⚠️ The passer's mind is a weak lever in this engine (his whole mind 60 -> 99 moves completion 1.2 points), so the swing is
large: a rookie decides at ~14 points below his rating, a seasoned man ~5 above. Y/A comes in short of the NFL's and
sacks fall more than the NFL's (within its noise, -0.3 se 0.4).

**The league holds** (`scorecard.py sim 12000`, every real player at his own experience against none): completion 61.2 ->
61.4, Y/A 7.83 -> 7.90, INT 2.62 -> 2.49, sacks 6.3 -> 6.6, ypc 4.24 -> 4.25, stuffed 17.7 -> 17.3 -- all within noise. ⚠️ A
4,000-play pair first read +1.6 completion; that was sampling. Split by side at 4,000 (`FLOOS_EXPERIENCE_SIDES`), the defence's
experience leaned the defence weaker -- a bimodal league (a quarter near 0) and a defence about as good as its worst
reader -- but that, too, sits inside the noise.

**Other positions, rookie against veteran** (8,000 plays each): a back gains nothing (ypc 4.31 / 4.31, stuffed 17.0 / 17.2%)
-- his run is his body and his eyes, and the block trust he reads barely changes his lane; a corner gives up a little less
(yards a target at his man 8.62 -> 8.40, YAC 5.6 -> 5.3, his picks 49 -> 44). No NFL reference for either here.

Not yet: the corners'-minds skill (jumping a route he has seen) and a missed protection assignment have no decision place
to reach; experience will feed them when they exist. Visibility (a fan reading his experience) is still the owner's call.

## Step 5 done: storage and the regeneration (2026-10-18)

**Stored.** `player_attributes.bases` (JSON, inline migration): {'bases', 'trueBases', 'potentialBases', 'noise'}. Written
by both save paths (`base_attributes.stateOf`), read at load (`loadState`). ⚠️ A player loaded from the database is first
BUILT by his position class, which under the flag draws bases of its own before the stored skills are written over them;
`loadState` therefore sets the stored bases or CLEARS them, never leaves the constructor's.

**Career games** (found on the way): a game adds to the career line's `gp`, but the career row was saved from `gamesPlayed`,
which nothing increments, so `player_career_stats.games_played` was always 0 and a reload started every career at no games.
The save now writes `gp`; the load sets `gp` from the sum of his season rows, which were always right. Experience reads it.

**The regeneration** (`playerManager._regenerateFromBases`, at load, under `BASE_ATTRIBUTES` only): every active player
with no bases is redrawn (`base_attributes.regeneratePlayer`) -- talents fitted from his skills, bases drawn from a seed
fixed by his id, true and potential bases keeping the headroom he had, redrawn (up to 400 times) until his player rating
moves no more than 2. ⚠️ NO MARKER: it touches only a player with no bases and the draw is seeded, so it is idempotent by
its own data -- a restart before the week-end save redoes the identical draw. Retired players are left as they were.
⚠️ THE STRETCH IS ONLY FOR BASE-DRAWN SKILLS: under the flag it was applied to every player, so an old-generation player's
card moved at load before he was regenerated, and the redraw aimed at the moved card (S-tier 10 -> 19).

**On a copy of production** (`tools/regen_check.py`, the local season-7 copy: 290 active, 195 users): every player within 2
of his card (mean -0.02); against the stored `player_rating` 289 of 290 (one +3: stored ratings lag the recomputed by a
point here and there). Tiers S / A / B / C / D 10 / 54 / 81 / 107 / 38 -> 10 / 51 / 80 / 111 / 38. By position K -0.5, QB +0.1,
RB +0.4, TE -0.3, WR +0.1. Saved and reloaded: 290 of 290 with the same bases, skills and rating; a second load regenerates
nobody. Experience from career games: mean 56.5, 69 players under 10.

**To go live:** `FLOOS_BASE_ATTRIBUTES=1` in production. Its first boot migrates the column and regenerates the league; the
first week-end save persists it. Run `tools/regen_check.py` on a fresh copy of production first.
