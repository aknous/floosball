# Player skills, trained in drills

Design, 2026-10-08. Owner: *"I feel like we're trying to train players with piece-meal rules when we should be training
players with football skills to use"* and *"what should happen is we model these base skills correctly, the result should
be football"* and *"we should be testing these skills in a drill environment, just like how players train. 1 on 1 tackling
drills, blocking drills, run drills, etc"*.

Builds on `ACTOR_MODEL.md`, which defined what a player IS on a snap (an objective with intent, desire and timed
actions). This defines how he DECIDES, and how each decision is trained and judged before it goes on a play.

## Why

`field_state.py` carries **197 behaviour switches** and **439 tuned numbers**; at least **36 switches are built and
off**, most because each fixed the play it was written for and broke another. One day of Film Room fixes (2026-10-08)
shows the pattern:

- **A special case overrode the general rule.** The end-around gave its tight end and H-back their own jobs, which
  took them off the men their alignment gave them; the line's slide handed those men out wrong. Removing the special
  case fixed it.
- **Correct rules fought each other.** "A lineman outside the TE is his" is right and lifted inside runs 4.5 -> 5.1;
  "no blocking from behind" is right and dropped them to 3.4. Neither was written knowing about the other.
- **Three triggers for one decision.** A sweep turns upfield on "the edge is won", "a block is right in front of him"
  and "stretching buys no more ground" -- each with its own gate and history.
- **Behaviours that only work together were measured apart.** A tackler breaking down pays only if the runner cuts
  against a tackler who arrives too fast; runner control pays only if the tackle gives NFL yards after contact. Each
  alone failed (`APPROACH_CONTROL`, `CONTROL_IN_TRAFFIC`, `GROUND_TACKLER_REACTS`, all built and off).

A rule says *do X in situation Y*. A skill says *here is what you can see, what you can do, and what you are trying to
achieve -- choose*. Rules multiply with situations; skills do not.

## The layers

| Layer | What it is | State today |
|---|---|---|
| **Body** | what a man can physically do | **Built.** Launch, grip, turning, facing, mass, collisions, tackle physics, catching, ball flight |
| **Senses** | what he knows | **Built.** Field of view, read error by distance and motion, reaction time, the Picture |
| **Forecast** | where anyone can be, and when | **Scattered.** Four different predictors that disagree (below) |
| **Value** | what each side is trying to achieve | **Missing.** Each objective scores its own way |
| **Skills** | how he chooses, from what he sees, using forecast and value | **Partial.** The runner's open-field read is close; the rest are triggers |
| **Coaching** | what makes eleven men one unit | **Built, overreaching.** Mixed in with rules that only stand in for missing skills |

Constraints stay constraints: physics, the rules of football (no block in the back) and what a man can see are not
behaviour and are not up for retirement.

### Forecast: one answer to "how soon can he be there"

Every decision on a football field is a race, and the engine answers that question four ways:

- `_contactTime` -- a defender closing in a straight line at top speed, instantly, any direction (the runner's read).
- `interceptSpot` / `pursuitSpot` -- the defender's own intercept, from his speed alone.
- `timeToCover` -- the launch model, from his current speed, no turning.
- `raceToHisPath` -- the pocket's version.

**One function, `reachTime(man, point, as seen by whom)`**: the soonest he can be at that point, from his position,
velocity and facing, paying his reaction (he holds his line until he can answer), his turn (`gripOf`: a change of
velocity over his grip) and his launch. Today's three pieces -- the turn cost (`GROUND_COUNTS_THE_TURN`), the reaction
(`GROUND_TACKLER_REACTS`) and the launch -- are its parts; they were added to one predictor each, which is why some
helped and some measured inert. The same function answers for everybody, which is what makes two players' decisions
agree about the world.

### Value: one currency

**Expected yards for the ball** -- the offense maximises it, the defense minimises it. That is the primary objective,
and **the game situation overrides it with something more specific** at times (owner): *gain at least X* -- the
first-down line, the goal line -- and *gain X, then get out of bounds* when the clock matters. An override changes what
an option is worth (two yards that reach the sticks beat five that stay in bounds with the clock running), not how the
skill chooses. The game already hands the field both (`firstDownX`, `clockOut`). Every skill scores its options in it:

- a runner: yards before contact, plus what he keeps through the hit (`GROUND_COUNTS_THE_HIT`, already built);
- a tackler: the runner's best expected yards against where the tackler chooses to be;
- a blocker: how many expected yards his man would take away if left alone, and how much his block removes;
- a pursuer: the same, from behind.

One currency is what keeps skills from fighting: a blocker and a runner with different goals produce two plays at once.
It can later become win probability (the WP model exists); yards first, because the drills can measure yards.

### Skills: options, a forecast, a choice

A skill is: **the options he has** (directions, speeds, targets, moves), **scored in the currency using the forecast**,
**chosen with his attributes**, and **executed by the body**. Attributes act on the INPUTS and the CHOICE, never on the
result:

| Attribute | Where it acts |
|---|---|
| vision | how far ahead and how wide he reads (horizon, field of view) |
| instinct | his reaction time and his read error |
| discipline | how much he trusts his coaching over his own read |
| creativity / flair | how willing he is to take a high-variance option (a move, a cutback) |
| agility, speed, burst, power | the body: grip, top speed, launch, contact |
| tackling, blocking, hands | the contest physics |

(`ATTRIBUTE_MODEL_NOTES.md` has the D&D-style idea of base attributes with skills derived; this is compatible with it.)

Interaction is **one level deep**: each man predicts the others with the forecast (where they CAN be), not with a model
of what they will decide. That is enough for the emergent behaviours we have been hand-writing:

- **Breaking down** -- a tackler choosing his speed by the runner's best yards: full speed shrinks the ground he can
  still cover when the runner cuts (the turn costs him more), so near the runner a controlled speed scores better --
  unless he is losing the race to the corner, where speed scores better. No 40% constant.
- **The late cut** -- a runner whose forecast has the tackler holding his line for his reaction finds the yards a cut
  buys at the last moment.
- **Glancing contact** -- the currency counts what he keeps through the hit.
- **Turning upfield** -- one decision, "the best direction now", in place of three triggers.

### Two layers of behaviour: skills, and coaching (owner)

1. **Basic football skills** -- what one man can do: read space and run to daylight, take a pursuit angle, break down
   and tackle, get a hat on a man and sustain the block, shed it, protect the ball.
2. **Coached behaviours** -- what makes eleven men play as a cohesive unit: gap responsibility, the force player keeping
   the runner inside him, pursuit lanes, blocking schemes (zone, gap, pin and pull), "the man on or outside you", a
   backer not running into the backfield before the ball, who has whom on a slide.

A play is coaching: it says where the ball is going and who has whom -- *carry it to the left edge*, *you have the C
gap*, *you are the force player* -- and the skills do the rest. Coaching is a PRIOR on a skill's choice (discipline
decides how much it weighs: the disciplined man keeps his gap when the ball looks to be elsewhere, and is right more
often than not), never a script. The end-around then needs no blocking of its own: "the ball is going around the left
edge" plus the line's own rules is enough.

**This is also how the existing rules get sorted.** A rule that is a skill becomes part of that skill; a rule that is
coaching stays, as a prior the skills respect; a rule that is neither -- the engine standing in for a skill it did not
have (a fixed 40% approach speed, "turn up when the edge is won", a 14.04-yard cushion) -- is retired once the skill
covers it.

## Drills: how a skill is trained

Players learn skills in drills before they run plays, and so should the engine. **Individual drills train the skills;
unit drills train the coaching** -- an inside-run drill (the line, the backs and the front seven) or a team pursuit drill
is where gap responsibility and pursuit lanes are seen to work, once the skills under them hold. A drill is a field with only the men it
needs, a scripted start, many reps across attributes, and a few measured outcomes -- each viewable in the Film Room as
its own kind. A skill is not put on a full play until its drill looks like football to the eye and its numbers sit near
the NFL's where tracking can speak.

| Drill | Setup | Skill under test | Judged by | NFL reference |
|---|---|---|---|---|
| **Open-field tackle (1 v 1)** | runner and one tackler in space, 8-15 yd apart, varied angles and speeds | Carry vs Tackle | tackle made / yards after contact / head-on share / approach speeds | `bdb2019_open_field.py` (approach 0.40 of top, head on 29%, speed kept 90%) |
| **Sideline tackle** | runner along the boundary, tackler from inside | Tackle (use the sideline), Carry (cut back or go out) | where it ends, out of bounds share | to measure |
| **Pursuit angle** | carrier breaking clean, chaser from 3-15 yd off at varied angles | Pursue | caught by how far, angle taken | `bdb2019_first_contact.py`, to extend |
| **Two-on-one** | runner vs two tacklers | Carry (pick the gap between them), Tackle (squeeze) | yards, which man made it | to measure |
| **Lead block in the hole** | lead blocker + runner vs one linebacker in a lane | Block (lead), Carry (read the block) | which side the runner takes, yards | `bdb2019_block_side.py` (44% defender side / 39% sealed) |
| **Oklahoma** | blocker + runner vs one defender between two bags | Block (sustain), Shed, Carry | stalemate / shed / runner through | to measure |
| **1 v 1 run block** | lineman vs down lineman, assigned direction | Block (drive, reach, seal), Shed | displacement, time held, legal throughout | `bdb2020_block_angle.py` (front 64% / back 4% at the handoff) |
| **1 v 1 pass rush** | tackle vs edge rusher, passer at depth | PassBlock, RushPasser | time to pressure, win share | `DROPBACK_REBUILD.md` references |
| **Gap fit** | linebacker vs a back pressing two gaps | Fit / Read | gap filled, depth at contact | to measure |
| **Inside run (unit)** | the line, a back and the front seven, assigned gaps | coaching: run fits, the slide, combo blocks | every gap fitted, who makes contact where | `bdb2019_first_contact.py`, `bdb2019_seam.py` |
| **Team pursuit (unit)** | a runner breaking out, eleven defenders flowing | coaching: pursuit lanes, the force player | lanes held, no cutback lane left open | to measure |

The drill harness is a thin layer over `FieldState`: place the men, give them objectives, step, record. Most of it
exists in pieces (`realrun_check`, `light_game`, the Film Room export); what is missing is the isolation -- a field with
two men on it, not twenty-two -- and a drill kind in the viewer.

⚠️ **A DRILL PASSING IS NOT THE GOAL; FOOTBALL IN THE FILM ROOM IS.** NFL numbers are a check on whether a skill does
something real, not a target to fit (`no_fitting_to_target_numbers`). If a drill's numbers match and it looks wrong,
it is wrong.

## What it retires

Each skill, once it holds in its drill and on full plays, retires the triggers it covers -- removed, not left off:

- **Carry**: `SWEEP_TURNS_ON_GROUND`, `SWEEP_TURNS_OFF_A_BLOCK`, the edge-won turn, `CONTROL_IN_TRAFFIC`,
  `SHOULDER_THE_HIT`, `CARRIER_EASES_WHEN_CLEAR`, the end-around's through-mesh pacing as a special case.
- **Tackle / Pursue**: `BREAKDOWN_ENABLED`, `APPROACH_CONTROL`, `LAST_LINE_PACED` and its helped-variant,
  `LAST_LINE_SQUARE`, `LAST_LINE_INSIDE_OUT`, `SIDELINE_SQUEEZE`.
- **Block**: the end-around's and the counter's per-play blocking branches, much of `_slideTheLine`'s special
  counting, `CLEAR_THE_LANE` (a blocker with the currency gets out of his own runner's way).

## Order

1. **Forecast** -- `reachTime`, replacing the four predictors behind a flag; byte-identical where it can be, measured
   where it cannot.
2. **The drill harness** and the first drill, the **open-field tackle**, in the Film Room.
3. **Carry and Tackle** as skills, in that drill, until it looks like football; then on full runs, retiring their
   triggers.
4. **Pursuit and the sideline** drills, the same way.
5. **Blocking** -- 1 v 1 run block, lead block, Oklahoma -- then the inside-run unit drill, and run plays' coaching rewritten as goals.
6. **Pass game** skills (rush, protect, cover, route, catch) last; `DROPBACK_REBUILD.md` is already moving that way.

⚠️ **DO NOT TUNE ANYTHING UNTIL A LAYER IS SETTLED** (`ACTOR_MODEL.md`'s rule). Every tuned number above a layer that
changes is a number that will have to be re-tuned.

## Settled with the owner (2026-10-08)

1. **Objective: yards first; the situation overrides it with something more specific** -- gain at least X for the
   first down or the touchdown, gain X before going out of bounds (`firstDownX`, `clockOut`). Win probability later.
2. **Anticipation: everyone anticipates where others CAN be** (the forecast). **Predicting what another man will
   DECIDE is experience** -- owner: *"thats sort of an experience factor, which is something we dont really have. but it
   fits into the new attribute model ... and experience is something that grows as a player plays games"*. Skills take
   an anticipation input that today is "where can he be" for everybody, and later deepens with an `experience`
   attribute (grows with games played; `ATTRIBUTE_MODEL_NOTES.md`) -- a veteran starting to answer a cut before the
   runner commits to it.
3. **Drills are a test bed only** -- owner: *"purely a test bed to make sure the skills and behaviors we're modeling look
   right"*. Not part of the game a fan sees.
4. **Two layers: skills, then coaching** (owner: *"the first being the basic football skills, and the second being
   coached behaviors which make the players play as a cohesive unit"*). Existing rules are sorted into one or the other
   as each skill reaches them, or retired as the engine standing in for a missing skill. Proposed with reasons, the
   owner decides.
