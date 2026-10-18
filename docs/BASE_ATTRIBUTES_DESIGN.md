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

## Open questions for the owner

1. **Bases visible or internal?** Shown on a profile (a D&D sheet), or only the skills a fan already knows?
2. **Existing players**: back-fill bases and keep their skills exactly as they are (only new players differ), or
   regenerate the league's skills from fitted bases (players change)?
3. **The list of bases**: Speed / Quickness / Strength / Coordination / Reading / Composure / Daring -- add Size (height,
   reach, mass), or Experience (`ATTRIBUTE_MODEL_NOTES.md`: earned, grows with games)?
4. **How much talent correlation**: target the combine's within-position structure (~0.3 speed-quickness, ~-0.2
   speed-strength), or keep a little more "good players are good" for the game's sake?
5. **Development**: do bases grow and decline (Strength peaks later than Speed?) and skills follow, or do skills develop
   as now?
6. **Order of work**: build generation behind a flag and measure a regenerated league in the engine first (spread, tiers,
   archetypes), before any database or UI change?
