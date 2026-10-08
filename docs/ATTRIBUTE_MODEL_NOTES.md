# Attribute model — notes for a future rework

Owner discussion, 2026-10-07. Not scheduled; captured so the passing work can build toward it.

## The passer's skills, as they are being split now

The engine used `accuracy` for two different jobs and had no skill at all for a third. The split being built on
`wip/tackle-as-collision`:

| Skill | What it is | Attribute |
|---|---|---|
| Mechanics | hitting the spot he aimed at; a miss left or right | `accuracy` |
| The lead | aiming where the receiver will be -- his speed and depth judged | `instinct` (was `accuracy`) |
| Touch | taking speed off, putting air under it, dropping it over a man | derived: `creativity` decides whether he TRIES a different throw, `accuracy` whether it comes off |
| Placement | the spot only his receiver can reach | `vision` (which defender he places away from) and touch (how fine he cuts it) |
| Ball speed and arc | how hard, how high | touch, within what `armStrength` allows |

Short and long misses come from causes, each tied to the attribute behind it (owner: *"armstrength [shouldn't] be the
only attribute for underthrows, part of it is just misjudgement, same as overthrows"*):

| Cause | Attribute | Direction |
|---|---|---|
| Misjudging the receiver | `instinct` | both ways, along his route and along the throw |
| Misjudging the ball's carry | touch | both ways, larger on lofted balls |
| Not enough arm | `armStrength` | short, near the limit of his range only |
| Pressure, no room to step into it | `poise` | short |
| Pressure, off balance | `poise` | high / sails |

Touch is derived so a dedicated attribute can replace it later without changing what reads it.

`creativity` everywhere in the engine means WILLINGNESS to try something (via `flairOf`: creativity + xFactor) -- a
runner's move, a corner's gamble, a dive, the passer leaving the pocket. Before touch it touched nothing of the
passer's arm.

## The bigger idea: base attributes, with skills derived from them (D&D-style)

Owner: *"it doesnt make sense for a QB to have say high focus but low instinct ... some base attributes, like from d&d
... and all skills derive from those attributes."*

What is already known, and changes the framing:
- Attributes are ALREADY strongly correlated, along the wrong axis: a QB's mental attributes correlate 0.65-0.77 with one
  another (measured on production QBs, see the backend CLAUDE.md's no-huddle entry), because generation makes good
  players good at everything. High focus with low instinct is already rare.
- The cost is the opposite of incoherence: everything collapses onto one "how good is he" scale. The bold-and-blind
  passer (willing to audible, poor at reading) came out 6% of the league under `flairOf`, and decisions degrade to a
  rating check.

So the point of base attributes would be STRUCTURED correlation: skills that share a base move together, bases that
are independent do not. A sketch, not a decision:
- Body: strength, quickness, coordination.
- Mind: reading (instinct, vision), composure (focus, poise, discipline), daring (creativity, xFactor).
- Some skills could draw on bases with opposite signs (discipline against daring), so trade-offs fall out of the
  model and archetypes (the gunslinger, the game manager) are generated rather than accidental.

What it touches (why it is its own project): player generation, development and potential, the rating formula
(`(skill*3 + playMaking + xFactor)/5`), what fans see on a profile, card effects that read attributes, the front
office's valuations, the live legacy engine (`floosball_game.py`), the database columns, and back-fitting base
attributes onto every existing player. Design doc first.

## Experience (owner, 2026-10-08)

Predicting what another player will DECIDE -- not just where he can be -- is experience: *"thats sort of an experience
factor, which is something we dont really have. but it fits into the new attribute model ... and experience is something
that grows as a player plays games"*. An `experience` attribute that grows with games played, and that deepens a
player's anticipation in the skills model (`PLAYER_SKILLS_DESIGN.md`): everyone forecasts where others CAN be; an
experienced player starts answering what they are about to do -- a veteran tackler reacting to the cut before the runner
commits to it. Unlike the other attributes it is earned on the field rather than generated, which also makes it a story
a fan can follow.
