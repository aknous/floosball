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
| **Body** | what a man can physically do | **Built, balance missing.** Launch, grip (fading with speed), turning, facing (from tracking), mass, collisions, tackle physics, catching, ball flight. **No balance**: asking for more than he has costs nothing (below) |
| **Senses** | what he knows | **Built.** Field of view, read error by distance and motion, reaction time, the Picture |
| **Forecast** | where anyone can be, and when | **Built, not wired.** `forecast.reachTime` (with hips); the four old predictors still decide |
| **Value** | what each side is trying to achieve | **Missing.** Each objective scores its own way |
| **Skills** | how he chooses, from what he sees, using forecast and value | **Partial.** The runner's open-field read is close; the rest are triggers |
| **Coaching** | what makes eleven men one unit | **Built, overreaching.** Mixed in with rules that only stand in for missing skills |

Constraints stay constraints: physics, the rules of football (no block in the back) and what a man can see are not
behaviour and are not up for retirement.

### Body: balance, and what it costs to ask too much (owner, 2026-10-08)

Owner: *"if a runner tries to cut but they lose their footing, or if a defender is trying to meet the runner but the
runner jukes, and the defender falls trying to change course, or a corner falling attempting to cover a receiver, since
it requires coordination with backpedaling and switching direction"*. Today the legs simply deliver the most they can:
a man who asks for a cut sharper than his grip turns as sharply as physics allows, at no risk, so a reckless player
and a disciplined one are identical at the limit. Balance makes the limit a risk instead of a wall.

- **Demand against capacity.** Each step, the change of velocity he asks for against what his grip delivers. Inside it,
  nothing. Past it, the excess goes onto an **imbalance** that recovers over time (body control).
- **Consequences scale with it**: a **slip** (grip collapses for a moment; speed and time lost) or a **fall** (down
  for the fall plus getting up). Contact adds to it (`carrierBalance` already resists a tackler); weather lowers grip,
  which moves the line.
- **The skill side**: how much of his limit a man is willing to use -- a body-control or push trait, in the new
  attribute model. The forecast answers both a safe time (inside his push) and an all-out time with its risk.

**Measured first** (`tools/nfl_reference/bdb_envelope.py`, `bdb_falls.py`, BDB 2021, four weeks):
- The envelope: total acceleration at p99.9 ~9-10 yd/s^2 slow, ~7.5-8 at top speed; turning and braking each lose
  ~20% from a jog to full speed (built: `gripAt`). Each player's own limit: median 9.0 (p10 7.7, p90 10).
- Players rarely run near their own limit: ~1% of fast frames above 80% of it, 0.3% above 90% -- and they differ
  8-10x (the most conservative tenth 0.4-0.5%, the most aggressive 2-5%), which is the push trait, real and wide.
- Untouched falls cannot be labelled from two-dimensional shoulder tracking (a defender giving up on a long touchdown
  looks the same), so only a bound: ~0.4-1.6 a game among skill players and defenders. The clear candidates share a
  shape -- the half second before, travel turning ~200 deg/s (a normal frame 27) while braking ~7 yd/s^2.
- ⚠️ **The fall RATE must emerge** (from push x hazard), never be fitted to that bound; the bound is a sanity check.

Prerequisite, built 2026-10-08: **a cap no longer removes speed in one step** (`capBleeds`) -- speed above a cap
bleeds off at grip, so excess demand is something the engine can see.

**A tackle works on the same meter** (owner, 2026-10-08, built: `BALANCE_TACKLE`, on wherever balance is). The knock-down
was a dice roll beside the meter and blind to it. Now: the hit jolts it by the velocity the collision forced on him
(`hitJolt`); while held, the tacklers' pull over `carrierBalance` is his feet's load, filled or drained by the meter's
own law; held, a slip is a fall; and down by contact makes any fall after a defender's hands a tackle. `carrierBalance`
per unit mass (~3.8 yd/s^2) agrees with the pull that tips a man over his base (g x half-width / centre-of-mass height,
3.4) -- a check, not a fit. Measured in the drills: tackles end 0.44-1.0 s after first contact (NFL one-defender tackles
p50 0.6, p90 1.3, `bdb_after_contact.py`), most at the fall itself because the drill backs come in off balance from
hard cuts.

**From behind he goes for the legs and topples him** (owner, 2026-10-08: *"they're not trying to restrain them from
behind, usually they topple them over"*; `LEG_TACKLE`). A man who caught the back at his own speed was graded as the
weakest wrap and dragged 15 yards over 3.1 s (tackle drill 13). Now a grab from behind the carrier's line is on his
legs: the tackler plants and is an ANCHOR -- his mass on his own grip, as good as his tackling (`legAnchor`) -- a full
centre-of-mass height below the carrier's centre of mass, so it turns him over rather than braking him; and with his
legs held he cannot step under himself, so his balance does not recover. Drill 13 now goes down 0.62 s after first
contact. ⚠️ Open: every drill contact is now a tackle (13 of 13), where the NFL's first man to reach the catcher makes
it 68% from the front, 80% from the side, 82% from behind (`bdb_contact_break.py`). The way out is tearing free
(`gripBreakRate`, ~1/s at parity) inside a topple that takes ~0.1-0.4 s -- the break-free chance is that race.

**The break-free chance, looked at (2026-10-09).**
- What the NFL says decides it (`bdb_contact_break_factors.py`, 2,341 first contacts): almost nothing alone -- 75-83%
  made across carrier speed, 69-81% across weight -- except a big momentum edge (carrier/defender weight x speed 2-4x:
  63%, 4x+: 61%, against 83% even) and a defender arriving fast (closing 6+ yd/s: 70%). Mostly chance, with two
  gradients.
- The sim's escape rate at the wrap measured **0.0-0.27 a second**, not the ~1 the constant reads as: the carrier's
  fight goes through his footing, and at speed a man has almost no leg drive left (`_footing`). The old dice
  knock-down ran at ~1/s, so the two rolls made a ~17% break rate; the meter's topple is faster and the race is gone.
- The drills had every skill player pushing at 0.95 of his grip, which the tracking says nobody does (<1% of fast
  frames above 80% of a player's own limit), so both men reached the wrap 0.9-1.5 off balance and the jolt decided
  everything. Now `drills.SKILL_PUSH` = the safe share, until push is a player trait. Tackles: 15 of 15, p50 0.56 s.
- ⚠️ Tried and reverted: loading the tackler's own meter with the carrier's leg drive. By Newton's third law the grip
  carries ONE force acting on both men, so each man's load is that force over what keeps HIM up -- and then where
  the leverage advantage lives (the pull, or the tackler's set base), what a both-slip step means, and what makes a
  set front tackler stronger are choices for the owner, not for a fit.

**How a tackle is won: low man, square, force** (owner, 2026-10-09; built). The owner's model, checked against the
tracking first (`bdb_contact_break_factors.py`, eight weeks, ~4,400 first contacts): the shorter man -- naturally lower
-- wins (carrier 4+ in shorter: first man makes it 73%; 2+ in taller: 83-84%); a defender facing the man makes it more
at every angle (front 65 -> 73%, side 78 -> 80%, behind 82 -> 86%); momentum wins (even 84%, 4x+ 60%). None moves it
more than 10-25 points: most of a tackle is chance.
- **Pad level is drawn at contact** (`padDrop`), and that draw is the chance. A tackler gets low by his `tackling` and
  the share of his speed he is not spending running; a carrier by his `power`, lowering his shoulder only into a man he
  saw coming.
- **Leverage is lift.** Bodies in contact push centre to centre (`liftShare`): a man whose centre is lower drives up
  through the other, taking weight off his feet and putting it on his own (`footWeight`) -- and grip is weight on the
  feet, so the same balance law decides it.
- **Square is the wrap** (`squareOn`, his chest on the line to the man; `squareWrap`). A force off the carrier's centre
  still stops his centre in full -- off-centre only adds spin -- so squareness does not discount the force: a first
  version that did had side tackles failing 33% against the NFL's 20%, where the NFL says squareness barely matters
  from the side. Side-on a man gets an arm on him without his body behind it (`ARM_ONLY_TACKLE`, the blocked man's
  share), so his grip and pull are weaker and the carrier tears out more often: slipping past him.
- **From behind, his hands get there before his body** (`bodyInSeconds`, `legShare`). A chaser's hands reach the legs at
  arm's length and his body is on them only at body contact, closing that gap at the speed he is still gaining; until
  then what is on the legs is an arm (`ARM_ONLY_TACKLE`) and the carrier can tear it off. A chaser who only matches his
  speed never gets his body there. With the whole weight anchored from the first touch, the first man made it 100% from
  behind against the NFL's 82%.
  ⚠️ **A leg is torn free by leg strength, at any speed** (owner, 2026-10-09): the footing fade is about pushing his
  whole body faster, which at full speed is nearly nothing, while pulling one leg out of a hand is the stride's own
  swing. Fought on footing, 5% broke free from behind; on leg strength, 36% (first man makes it 64% against the NFL's
  82%) -- past the NFL by about as much as it was short. A waist wrap is still fought on his footing.
- **From behind, a man who can get his body there keeps closing** (owner, 2026-10-09, `keepsClosing`): within arm's
  reach from behind he holds off grabbing while the forecast says his body can be on the man before he next
  re-decides, and takes the legs with his hands only once it cannot. The arm window (`bodyInSeconds`) reads the same
  forecast. ⚠️ Two versions failed first: grabbing on "the gap still closing" waited for the worst moment (40 of 40
  broke free), and timing the body off his closing speed credited a man running ACROSS the carrier's path with getting
  there in 0.16 s. The drills' contacts from behind are mostly that -- a defender reaching back as the runner crosses
  behind him -- not a pursuit.
- **A dive and a hands-only grab are both the last resort** (`bodyStillComing`): while the forecast still has his body
  getting to the man, he keeps running. In the pursuit drill a chaser dove from 1.7 yd the instant the runner veered
  (the gap "opened" for a beat), missed, and was on the ground; and one 0.5 s from the man grabbed with his hands
  because the body horizon was his reaction time.
- **The pursuit drill** (`drills.chaseDrill`, owner, 2026-10-09): the back carries straight at 5.5 or 6.5 yd/s, the
  tackler starts 3 or 5 yd behind, straight or 1.5 to one side, already running; the forecast's catch time is in the
  result. ⚠️ At 7 yd/s the chaser could not close: his sprint fades (8.4 -> 7.5 yd/s, `SPRINT_FATIGUE`) and he trailed
  at 1.2 yd for five seconds. **On the sideline** (owner): the back carries 2 yd inside it with the chaser 0.75 or 1.5
  yd to the infield side, so veering away takes him out of bounds; in open grass he veered off and was caught
  alongside. Every rep now ends tackled or out of bounds.
- **An ankle reach is a trip or a grab, by the situation** (owner: *"how fast the runner is doing, how much of a hold
  the defender has. sometimes its just a trip up, other times the defender legitimately grabs at an ankle and the
  runner falls over"*; `tripJolt`, `handShareOf`). A hand holding back one foot mid-stride is a hit at the feet: the
  speed the foot passed the hand at, on one foot of two, as much as the hand got (fingertips at the edge of his reach,
  a full grip at body contact). A hands-only reach hits with an arm, not his body. With his body not coming, he
  reaches where the man passes closest. ⚠️ Measured in the crossing reaches the drills make: the runner passes
  1.07-1.28 yd away against a 1.35 reach -- 0.14-0.43 of a hand, jolts 0.13-0.37 -- so those stay near-misses; a full
  hand at 6.5 yd/s is ~0.9, a trip for a man already off balance.
- **Squareness matters head-on, not alongside** (owner, `frontnessOf`): it counts in proportion to how head-on he
  met the man (from leverage: 1 in his path, 0 alongside or behind). Charged at every angle, a chaser who caught a
  runner alongside, still facing down the field, got an arm and was dragged off -- where the NFL says facing the man
  is worth 8 points from the front and 2 from the side.
- **The Oklahoma drill** (`drills.okDrill`): a 3- or 5-yard lane of CONES (owner: the first version walled it with the
  engine's own players made dummies, and they moved and the quarterback chased), the back and a set linebacker 5 or 7
  yards apart, average / power / scat backs. Both skills read the cones as their field's edge (`halfWidth`) and
  neither man can step past them; the tackler is already reading the runner at the whistle (with nothing to do before
  his first decision the engine drifted him backward and he spun a full circle).
- ⚠️ **Both meters on one clock**: each man's feet are charged with his load from the step before. Charged with
  this step's, the tackler's went one step sooner by bookkeeping and every even contest went to the carrier.
- **One force, both meters.** Each man's balance takes it against what keeps HIM up (`holdLoadOf`, `tacklerLoadOf`);
  the hit jolts both on the weight each has left. Whoever's feet go first loses -- the carrier is down, or the tackler
  has lost him; both in one step is a tackle. Even, the wrestle decides (`gripBreakRate`: the carrier's legs against
  the tackler's arms).
- ⚠️ Two numbers have no tracking behind them (contact height is not in 2-D data), set by argument and judged against
  the rates above, not tuned: `PAD_DROP_MAX` 0.30 of standing centre-of-mass height (a man driving from his hit
  position), `PAD_SPREAD` 0.25 of that range (two sigma covers a man's whole range).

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

1. **Forecast** -- `reachTime`, built and drilled (`tools/forecast_check.py`, the Reach Map); replacing the four
   predictors behind a flag is still to do. ✅ hips (facing, held / open) from tracking.
1b. **Balance** -- imbalance from excess demand, slips and falls, the push trait; the forecast's safe and all-out
   times. Before the skills, because every skill pushes against it.
2. **The drill harness** and the first drill, the **open-field tackle**, in the Film Room.
3. **Carry and Tackle** as skills, in that drill, until it looks like football; then on full runs, retiring their
   triggers.
4. **Pursuit and the sideline** drills, the same way.
5. **Blocking** -- 1 v 1 run block, lead block, Oklahoma -- then the inside-run unit drill, and run plays' coaching rewritten as goals.
6. **Pass game** skills (rush, protect, cover, route, catch) last; `DROPBACK_REBUILD.md` is already moving that way.

⚠️ **DO NOT TUNE ANYTHING UNTIL A LAYER IS SETTLED** (`ACTOR_MODEL.md`'s rule). Every tuned number above a layer that
changes is a number that will have to be re-tuned.

## Skills left to model: the checklist (owner, 2026-10-14: *"lets make a list of what skills are left to model"*)

Kept current as skills land. Status: ✅ a skill (live in full plays unless noted) · partly · OLD JOB (the pre-skills
behaviour, working, not rebuilt) · DICE (built as a score and a roll). Treatment for what is left follows the owner's rule
(2026-10-14): physical for what the viewer sees, a cheap score and a roll for what a player decides; the unnamed players
dumbed down, the named ones deciding.

**Offense**
- ✅ Passer: dropback, reads (the read a glance, `READ_QUICK`), eyes, rollout, throw mechanics, poise. Open (found
  2026-10-14): open throws complete too rarely -- behind the line 71% caught with ~10 yd of room (NFL 89%), mostly
  checkdowns to the back, often forced or marked overthrown on 3-5 yd throws.
- ✅ Catching: the catch machine and the catch-point contest (reach from the body, along the ball's path, the high point,
  hands vs feet). Open: a ball 1-3 yd ahead 29% (crossing routes 52%, NFL 50%; settle routes 0%) vs the NFL's 53%; the
  far shoulder harsh along his run.
- ✅ Ball carrier (`CarryDice`, on). Open: screens behind the line short, the YAC tail thin.
- Partly -- route running (`RunRoute`: route pace, breaks on depth, timing). ✅ Getting open when the route is done
  (`GET_OPEN`, 2026-10-14) beside the scramble drill and the settle window. ✅ Adjusting to the throw: he runs what it
  takes to get under a ball led ahead of him (`ROUTE_TRACK_CATCHES_UP`). Measured and left as they are, nothing to fit:
  releases against press, and sitting down against zone (NFL targets are caught as fast against zone as against man).
  ✅ Separation is not a receiver trait (2026-10-14): nothing to build -- see "Route running as a skill: separation".
- ✅ Pass protection, dice (`LINE_DICE` on 2026-10-14): every pass block once engaged -- unnamed OL and back, and the
  named RB / TE with their own ratings (who to pick up is still `ProtectPocket`'s); fitted to NFL pressure and sacks.
  Open: pressure arrives a little early (2.4 s vs 2.7); the edge's arc past the tackle is not modelled.
- ✅ Run blocking, dice (`RUN_DICE` on 2026-10-14): every run block once it has its man (`RunBlock`, `LeadBlock` --
  line, back, tight end, a receiver's stalk); the approach and the set stay physical. Fitted to NFL 2017 handoffs.
  Open: first contact 0.2 s early and half a yard deep; the back runs into the defender's side of a block too often (55%
  vs 44%) and gains less on the sealed side (median 2.4 vs 4.0) -- the carry's read of the block, for the fitting stage.
- OLD JOB -- who the named TE / RB blocks (lead, kick-out, wham): `LeadBlock`, `ScreenBlock`.
- OLD JOB -- the handoff, fakes, the back's mesh and read of his gap: `HandOff`, `CarryTheBall` before the line,
  `FakeStretch`.

**Defense**
- ✅ Tackling (`TackleDice`, on). Open: finishes a little often from the side.
- ✅ Corner in man (`CoverFollow`, `COVER_SKILLS` on 2026-10-14: every man assignment). Open: inside breakers, the stop
  overrun.
- ✅ Single-high deep safety (`CoverDeep`, on: the one deep man of a Cover 1 shell). Open: late on post/corner.
- ✅ Deep zones over a lane -- Cover 2 halves, Cover 3 thirds, Cover 4 quarters (`CoverDeep(laneY, laneWidth)`,
  `DEEP_LANES_SKILL` on 2026-10-14). Open: yards after a deep catch too many (20-30 air Y/A 18.4 vs the NFL's 11.5).
- ✅ Linebacker in man (2026-10-14): on the TE the follow skill (`CoverFollow`, tracks the NFL's TE-by-LB timeline);
  on a man who starts in the backfield `CoverBack` -- drive on where he is going, then follow him once he is out.
- ✅ Zone coverage (`CoverZoneSkill`, `ZONE_SKILL` on 2026-10-14): picks up the man coming into his area by a roll,
  under / over by the zone's depth, on a leash; underneath landmarks at the NFL's linebacker depth (`UNDER_DEPTH` 7).
  Open: defenders close less in flight than the NFL's (shared with every coverage).
- ✅ Pass rush, dice: the named rusher (DE, a blitzing LB) chooses his move each rep -- speed or power by how he
  matches up, a counter once he has been stopped, the blocker setting to what he keeps seeing -- and how he wins is where
  he gets free; the unnamed rushers roll. Open: lanes before contact are still `RushPasser`'s physics.
- ✅ Shedding a run block, dice: the chance grows as the ball comes to him, a named defender comes off toward it, and
  once the ball is past he turns to chase. Still OLD JOB: gap fits and edge setting before contact (`FillGap`, `FitGap`,
  `EdgeFit`, `Contain`, `ReadRun`).
- Partly -- pursuit (`Tackle` takes over past the line) and the last line on a run (`LastLine`, old).
- OLD JOB, cheap -- reading the play, run or pass (`ReadPlay`, `ReadStance`).

**The kicking game** is physical (`punt.py`, `fieldgoal.py`, `kickoff.py`, 2026-10-01/02: punts, field goals, extra
points, kickoffs, onside kicks, returns, fakes), fitted to the NFL then. ⚠️ **OPEN -- it broke when the body ran the
combine** (`a2d5afc0`, 2026-10-09: quicker launch and top speed) and was never refitted: field goals blocked 0.25% ->
18-24% (NFL ~1-2%), punts blocked 0.5% -> 5%, punts returned 35% -> 14% (fair catches 50 -> 64%). The run dice keep out of
its blocks (`runDice = False` on `punt.Shield`, `punt.HoldUp`, `ReturnBlock`).
**Kick protection as dice (2026-10-15, `FS.KICK_DICE`, on).** From the snap to the kick (`field.kickProtect`, set by
`fieldgoal` / `punt`), every rusher who reaches a protector still between him and the block point -- within arm's reach
(`KICK_DICE_CONTACT` 0.8), engaged or not, since the field goal's seam rush never forms an engagement -- is held in a
dice block, his reps rolled on his reaction clock (`KICK_DICE_BEAT_FG` 0.0006, `KICK_DICE_BEAT_PUNT` 0.004: ten field goal
rushers freed six yards from the ball against a punt's few thirteen out). A seam rusher is held in his seam, the
protector beside him where they met; a protector holding two men is placed by the first block. A rep won frees him past
his man's shoulder toward the block point; whether he gets a hand on it is the kick's geometry as before. Blocked: field
goals 23.5 -> 1.6% (NFL 1.4), punts 4.9 -> 0.6% (0.7); made 97/90/75/65% by 18-29/30-39/40-49/50+ (NFL 98/93/76/62).
Measured with `tools/nfl_reference/st_scorecard.py`. Still broken: the return game (punts returned 15%, NFL 43%; kick
returns 10.6 yd, NFL 22.6).

**The return game (2026-10-15).** Four things, each traced before it was changed:
- *The vise as dice* (`FS.VISE_DICE`): ridden as bodies a gunner with the combine's speed was past his vise at 0.8 s
  (NFL BDB 2018 3.5) and on the returner a second before the ball. The pair rides downfield together (6.5 yd/s, ramped
  over 1.5 s) and the gunner rolls each rep to get by (`VISE_DICE_BEAT` 0.03): 1.6 / 7.6 / 14.1 / 20.6 yd downfield at
  1-4 s (NFL 1.1 / 5.6 / 12.5 / 20.5), by at 3.1 s. The ride ends when the return team has the ball, not when the punter
  does.
- *The fair-catch call is a roll* (`punt.PR_FAIR_DICE`) on the cushion he reads -- each man at the pace he is closing --
  even odds at 1.5 yd for a bold returner, 4.5 for a careful one.
- *Return blocks are the run dice* (`RETURN_DICE`), formed on contact or on a MEETING: a cover man crossing a blocker's
  line to the ball within 3.5 yd of him is picked up on a roll (`RETURN_MEET_ODDS` 0.7, agility against agility) -- at
  9.6 yd/s a man is inside any reach for an instant. They run while the kick is in the air (the coverage reached the
  front before the catch), with their own shed (kickoff 0.05, punt 0.15; a run's 0.20 shed them before the returner
  came). Blockers leave the last man alone.
- *The kicker is the last man* (`RETURN_KICKER_LAST`, `LastLine`): handed the chase at the catch he ran down the middle
  level with the coverage, unblocked, and was the first man to the returner.
Result: punts returned 49.5% (NFL 43.1), fair caught 31.2 (28.1), 8.9 yd a return (8.3); kick returns 23.1 yd (22.6).
⚠️ OPEN: the kick return's SHAPE -- median 19 (NFL 22), p25 11 (17), and 7.6% of returns get past all ten cover men, a
third of them for touchdowns (return TDs 0.90% of kickoffs, NFL 0.22): the wave has holes and nobody catches a returner
who is through.
**Kick return touchdowns, traced (2026-10-15).** The touchdowns were returners bouncing outside the wall to the
sideline: the two widest cover men -- the contain -- were scooped up by the up-backs' meeting roll, so nothing kept the
edge. They are left out of the meeting pick-up (`KO_CONTAIN_FREE`; a contact block still holds them): 40+ yard returns
6.9 -> 4.7% (NFL 4.6), touchdowns 0.90 -> 0.67% of kickoffs (0.22), 21.8 yd a return (22.6). Two tackling defects found
on the way and left OFF behind switches, because each cost the fitted run game ~0.2 yd a carry and barely moved the
returns: a tackler who misses and stays in reach never gets another try (`ENCOUNTER_RETRY`), and a side-on wrap at full
speed is dragged fifteen yards (`WRAP_ENDS`, `WRAP_MAX_SECONDS`, `WRAP_DRAG_SPEED`) -- for the tackling refit.
⚠️ STILL OPEN: return touchdowns 3x the NFL's; typical kick return short (median 18, NFL 22); punt return TDs 0 (0.45%).

**The big moment (2026-10-15).** Owner: *"the kickers nerve should definitely come into effect in high pressure
scenarios"*; *"I'd be interested in seeing some players actually performing better in high pressure scenarios than they do
in normal low pressure situations"*. Before this the physical engine had no game pressure at all: a play knew down,
distance, field position, the hash and `clockOut`; `pressureHandling` was read nowhere; poise meant only the PHYSICAL
pressure of a rusher or a hit. Now the game's pressure (`Game.calculateGamePressure`, quarter / clock / score, 0-100)
reaches a play as `situation['pressure']` (0-1; light games) and a kick as `kicking['pressure']`, stamped on the field.
`FS.nerveOf`: -1 (choker) .. +1 (ice cold), 0.6 `pressureHandling` (-10..+10) + 0.4 focus and poise. `FS.clutchError`:
past 0.3 each pressured act rolls RISE / steady / TIGHTEN (odds 0.15 +/- 0.30 x nerve), rising shrinking his error by
up to 45%, tightening widening it by up to 60%, by how much pressure there is. Where it acts:
- the field goal's kick error (speed, angle, direction): FG made at full pressure, choker 74.3%, average 82.2%, ice cold
  87.0% (81.7% for all three unpressured);
- the passer's accuracy for that throw (+15 points at full pressure rising, -20 tightening; scaling the release angle
  alone moved nothing -- accuracy works through throw quality and the lead): choker 58.6 -> 55.6% comp, 8.51 -> 7.86 Y/A;
  ice cold 56.8 -> 58.0%, 8.33 -> 8.64; average 61.2 -> 60.0%;
- the contested catch's odds (`CATCH_DICE_CLUTCH`): ice cold caught 65.4 -> 67.2%, a choker unmoved -- contested
  catches only, so small.
Measure with `FLOOS_PRESSURE=P` (every snap at that pressure) and `st_tiers.py ... --pressure P`. NOT yet: the carrier
(ball security), tacklers, the punter; and the production seam (`initiative_resolver`) does not pass pressure -- only
light games and the kicking harnesses do.

**Punter placement (2026-10-15).** `tools/nfl_reference/punt_zones.py`: NFL 2018-20 punters put 9-12% of punts out of
bounds from EVERY zone (own 10 as midfield) and get 10-18% downed; the sim kicked away only from a returner past burst
82, only from midfield -- 0% out from inside the 25, 81% of those returned (NFL 61%). Now (`punt.PUNT_SIDELINE`): on any
punt that is not a pooch he rolls to aim 3 yd inside the boundary (odds 0.3 x e^(returner burst - 80)/20 x his care,
discipline against flair), his accuracy deciding out or in; and a returner usually lets a ball coming down within 6 yd of
the sideline go (`PR_SIDELINE_LET`, a bold one 40% less often). The pooch aims at their 10, not 13
(`PUNT_POOCH_TARGET`). Own 10-24: returned 62.3 / fair 19.8 / downed 6.2 / out 9.4% (NFL 61.4 / 18.7 / 9.9 / 9.3);
own 45-55: 11.9 / 41.3 / 21.3 / 8.8, touchbacks 15.7 (11.8 / 45.7 / 18.3 / 9.9, 13.9). League: out of bounds 8.6% (10.3),
downed 10.9 (12.3), returned 38.9 (43.1), touchbacks 8.7 (5.5). ⚠️ OPEN: gross 44.3 (46.5) and net 39.5 (41.8) -- the
middle zones kick 2-4 yd short; inside the 20 29.6% (35.5).

**The returner's mind (2026-10-15).** All-mind tiers hid it: his boldness is flair against discipline, so a man at 99 in
everything reads neutral -- archetypes (`st_tiers.py kr ... profile:NAME`) show it. BOLDNESS: how tight a cushion he will
field a punt in, whether he lets a sideline ball go, how deep he brings a kickoff out. READ (new, `PR_READ_ERROR`): the
cushion he judges carries an error from his vision and instinct (3.0 yd sd at 60, 0.5 at 100). FOCUS (new): his muff odds
x 1.8 at focus 60, x 0.2 at 100. NERVE: a pressured catch rises or tightens (`FS.clutchError` on the muff odds).
Archetypes (body 80): bold fielded 48.3% / fair 25.0 / muffed 1.5 / kick returns 22.8 yd; careful 37.8 / 31.4 / 0.9 / 18.9;
reader 40.5% fielded for 7.8 yd a punt return, blind 44.0% for 7.3; focused muffs 0.3%, jittery 2.5%.

**The kicking plays (2026-10-15).** Already built and fitted: squib and pooch kickoffs by the game's moment
(`kickoff.KICK_CHOICE`), the safety free kick (`SAFETY_KICK_FROM`, punted 64% of the time), the obvious onside kick (the
kicking team recovers 9%, NFL 8%), fakes by the coach's aggressiveness (`light_game._maybeFake`). New: the SURPRISE onside
kick -- a bold coach's call at any point (`SURPRISE_ONSIDE_RATE`, up to 1.2% of kickoffs x boldness^2, ~0.3% for an
average coach), from the ordinary kickoff formation against a return team set for a deep kick, each man reading it on
his instinct before he comes back for it (`LateRead`, 0.1-0.4 s): the kicking team recovers 19% (NFL 14%, few kicks).

**Punt distance (2026-10-15; owner: *"lets try to close the punt distance gap"*).** Broken down by zone and kind:
(1) sideline punts kicked at the placed kick's 58 degrees on 97% of the leg went 40 yd from deep against the boom's 52.5
-- now the standard kick aimed outside, on his whole leg (`PUNT_SIDELINE_FULL`); (2) a pooch from his own 35-44 was
64 yd from his foot, past most legs at 62 degrees, so it was capped and came down at the 13.5 -- now a placed kick he
cannot reach at its angle he kicks flatter, down to the boom's (`PUNT_FLATTEN_TO_REACH`); (3) he booms it only from his
own 25 or deeper (`PUNT_DISTANCE_YTE` 75), the standard kick to his 35, and the pooch aims at their 11. Gross 44.3 -> 45.6
(NFL 46.5), net 39.5 -> 40.6 (41.8), out of bounds 9.6% (10.3), downed 11.7 (12.3). ⚠️ OPEN: touchbacks 10.4% (5.5) --
the scatter and roll of kicks aimed short of the goal line carry into the end zone; most of the net still missing.

**The punt on the ground (2026-10-15; owner: *"I remember seeing the ball being really squirrelly when it landed"*).**
An untouched punt bounced on the loose ball's model: a third of its fall speed back up and any turn to +/-70 degrees at
even odds -- a first hop a median 2.6 yd high (p90 4), a quarter of punts ending 3-8 yd off their line, rolling 2.1 yd.
`punt.PuntBall`: a spiral lands on its flank (0.15-0.30 of its fall speed back up, turns sd 12 degrees, keeps 70-92% of its
pace), an end-over-end ball on a point (0.10-0.45 up, sd 22, 60-95%, after the pooch's own check-up at landing), and 12%
of bounces are bad hops (+/-60). Now a hop a median 0.8 yd (p90 3.2), 90% of punts within 2.8 yd of their line, spirals
rolling 4.3 / 15.2 yd p50 / p90 (NFL 5.9 / 15.4), end over end 1.6 / 7.1 (4.3 / 11.6). Punting results unchanged (net
40.6). Fumbles, muffs, blocked kicks and the onside / squib balls keep their own models.

**Pursuit as a unit, inside the field (2026-10-15).** Owner, from the Film Room: seed 20261045, *"multiple players
overshoot and just run straight out of bounds directly in front of the ball carrier"*; seed 20261055, *"4 players all
grouped up together going after the returner, which makes it easy for the returner to make one move and outmaneuver all
of them"*. The Tackle skill aimed every man at his own lead on the runner, with no field and no teammates in it: a runner
going up the sideline had his lead past it, and a pack ran one line. `football_skills.Tackle._lane`: the point stays
`PURSUIT_SIDELINE_ROOM` (1 yd) inside the boundary (`PURSUIT_IN_BOUNDS`), so he comes from inside and pins the man to it;
and a man within `PURSUIT_WAKE` (3 yd) of a teammate nearer the runner takes a lane -- inside shoulder, outside, alternately,
`PURSUIT_SPREAD` (2 yd) wider each (`PURSUIT_LANES`). 20261045: return 46.6 -> 20.5 yd, nobody out of bounds; 20261055:
57.8 -> 10.5. League totals barely move (kick returns 21.8 -> 22.5 yd; runs and passes unchanged). Also
`CoverKick._pin` (`PUNT_PIN`): on an untouched punt the coverage goes to where it will stop, cut off 2 yd short of the
goal line -- correct, but it did not move touchbacks: most roll in before any coverage man is near.

**Three film fixes (2026-10-15).** (1) Seed 20261041, *"the receiver who catches the ball wanders out of bounds before
coming back"*: getting open after his route, he was handed spots behind him at 6 yd/s and swung round the long way --
out -- two yards past the sideline; a spot needing more than a 100 degree turn he now reaches by cutting toward the middle
first (`FS.GET_OPEN_TURNS_INSIDE`). (2) Seed 20261221, *"the pass seems to go over the RB and it shows the ball past the
receiver, and then snaps back"*: the catch on a ball going over him was found earlier on its path but settled after it
had flown on to its spot, the field carried back; each step of the flight now ends it where it is once it is inside his
reach, going away from him, with its spot out of reach (`initiative.CATCH_AS_IT_PASSES`). (3) Seeds 20261087 / 20261079,
*"home free to the endzone, but for some reason slows up and angles towards the sideline"*: a lane into the end zone was
worth only its yards to the goal (15 from the 15) while a slant that ran sixteen yards untouched scored the open field's
20, so he planted and turned away; a lane that reaches the end zone first now beats every other
(`football_skills.DICE_LANE_SCORES`). League passing and running unmoved within noise.

**The snap report (2026-10-15; owner: *"a second pass through the play after its all computed to smooth over things"*,
*"yes start with the snap report"*).** `tools/viewer/snap_report.py N [kinds]` records plays as the Film Room does and
counts where the film jumps: a player moving further between frames than his recorded speed allows (tagged by what
changed -- a block formed or ended, a wrap, the ball), the ball jumping at a catch or release (net of its own flight),
and a facing flipping at speed. First run, 200 plays: 5.9 player jumps a play (FG 13.8, punts 10.1), 0.17 facing flips,
almost all in blocks. Fixed in the engine, where they came from: `_holdBlocks` yanked a pair a dice block had placed
apart back together in one slice when the dice let go (`HOLD_CLOSES_AT`, 0.12 yd a slice), and pulled a man held by the
dice beside another protector; a body running into a dice-held man moved him (`DICE_BODY_HOLDS`); a dice block set
facing outright (`DICE_TURN_DPS`); a return block formed on a meeting was placed together outright (settled now); a
punt gunner who beat his vise was placed past him -- now the vise loses a step instead (that jump had been doing fitted
work: fair catches 27 -> 21% without it; with the stumble, gunners by at 3.4 s, NFL 3.5; returner cushions 2.0 / 5.5 yd,
punt block rate 0.002 refitted). Now 0.96 player jumps a play (FG 0), no facing flips. Left: a tackler going onto his
grip (+wrap, ~0.6 a play), a pass rusher placed past his blocker's shoulder when he wins a dice rep (~1.8 yd), the field
goal's ball appearing at the hold rather than the holder's hands (1.2 yd). Pass and run fit unchanged.

**The film runs on past the whistle (2026-10-15; owner: *"I'd also like to see drops actually animated, right now it
stops when the ball reaches the target ... same with throw aways"*).** `initiative._afterTheWhistle`: after an
incompletion or a throwaway, and only while a play is being taped (`FILM_AFTER_WHISTLE`, set by `export.record` to
1.2 s; 0 in games, so a league pays nothing), the field runs on with everyone pulling up: a dropped ball pops off his
hands and falls, a ball broken up is knocked away at a third of its pace, an off-target ball flies on to the turf and
bounces, and a throwaway is thrown -- hard and flat, past the nearest sideline -- and the film runs until it lands. The
result and its seconds are written before any of it. The film marks the drop / breakup / throwaway at the whistle's
frame (`Tape.mark(at=...)`), not at the end.

**The film changed the play (2026-10-15; owner: seed 20261035 *"labeled incomplete but it looks like the catch is
made"*).** The film was right and the label wrong: the Film Room picks a play's band from an untaped run and then tapes
it again, and taping changed the outcome on 9 of 150 dropbacks. The tape asks every player his `intent` each frame, and
some answers are not free -- `Passer.intent` reads his pressure for the reaction window and makes his once-a-play rolls
(`feltWindow`, `backsRoll`), `RunRoute.intent` flips `tracking` / `drilling` -- so asking moved when those happened.
`export._quietly` puts the job's state, the player's and the field's random stream back after asking: taped and untaped
now agree on 150 of 150 for every kind. And each play's band is taken from the run that was filmed (`_bandFor`). ⚠️ The
engine's intents should be pure; the two that are not are worth fixing at the source.

**The rest of the snap list (2026-10-15; owner: *"yes continue"*).** (1) Safeties from the 1: the deep shell put them
fourteen yards deep, past the end line, and the field pulled them three yards back in the first frame -- capped 1.5 yd
inside the end line (`initiative.SHELL_END_LINE_ROOM`). (2) The field goal's ball is drawn on the hold, where it is kicked
from (`field.holdSpot`), not on the holder a yard back. (3) A pass rusher who wins a dice rep slips past his man's
shoulder (`FS.DICE_SLIP`, 18 yd/s, two or three frames, then off at the passer) instead of being placed there -- at 7
yd/s the lost head start halved sacks (6.6 -> 3.1%); at 18, 6.5% (NFL 6.4). (4) A tackler taking hold, and his body
arriving behind his hands, close onto the carrier at `GRIP_CLOSE_YPS` (4) from where he is (`_closeGrip`, `gripWant`)
instead of jumping to contact. Snap report, 200 plays: player jumps 5.9 -> 0.66 a play, the largest 1.3 yd (was 2.2),
facing flips 0, ball snaps 0.01. Fit unchanged: sacks 6.5%, 4.20 yd a carry.

**The presentation pass (2026-10-15).** For the film and, later, the UI -- never for the record. `tools/viewer/smooth.py`
eases what is left of the engine's jumps: a forward pass that never steps further than a player's recorded speed allows
(plus 3 yd/s), the same backward, averaged, and no drawn point more than `MAX_OFF` (0.6 yd) from the engine's -- so a
catch, a tackle and a step out of bounds still look like what they were. On 100 plays: 90 jumps raw, 1 smoothed (worst
0.48 yd). Applied when the film is built (`export.SMOOTH`; `build.py --raw` draws the engine's own frames, and
`snap_report.py` always reads the raw). Playback in the page interpolates between frames on Catmull-Rom curves (players,
and the ball in flight; `SMOOTH_PLAYBACK`). The after-the-whistle film is seeded from numbers only, so it is the same in
every process.

**An intent is a report, at the source (2026-10-15; owner: *"fix the intent issue first"*).** The film's workaround
(`export._quietly`, which copied and restored every job, actor and random stream around each question) is gone. Five
latches answered a question by writing, so asking at a moment the play never chose tripped them: the passer's held
reading of the rush (`felt`), his once-a-play roll on running (`_backsHimself`), when he got set (`_set`), and a receiver
finding the ball (`eyesOnBall`) or drilling on a scramble (`_drillDue`). `Passer.intent` and `RunRoute.intent` are now
`@answers`: the field carries `asking` while a question is open, and each latch computes its answer without keeping it
(`asked`). `felt` split into the held reading and a fresh one (`_feel`). Measured: the untaped engine is identical on 210
plays before and after; taped and untaped agree on all 350 plays checked (150 dropbacks, where 9 used to differ).
`test_intent_report.py` asks every man every step on 25 real plays and fails on any change (101 on the old code).

**The arsenal, step 1: a carrier's moves are his own (2026-10-15; owner: *"fix the intent issue first, then the
arsenal"*).** Every carrier owned all four moves (`electMove`), so a 70 back spun and hurdled like a 95, only less well.
Now `FS.arsenalOf`: HOW MANY by his carry quality -- the mean of agility, power, speed and vision, 0.96 with a back's
overall rating over the rostered league (p10 72 / p50 81 / p90 94) -- at under 72 none, 72 one, 80 two, 88 three, 94
four (owner: *"low rated players have one or zero moves, high rated have 2-4"*); WHICH by contrasts, never levels: juke
vision over speed, spin agility over power, stiff arm power over agility, hurdle speed over power. At a tackle he
reaches for his own best move that fits it; willingness stays his mind (`flairOf`). Average backs lost moves, so the
league lost 0.09 yd a carry (4.20 -> 4.11, NFL 4.28); refit through willingness (`MOVE_BASE_CHANCE` 0.05 -> 0.14):
**4.23** a carry, stuffed 18.3% (18.2), 20+ 2.45% (2.31). By tier, successful moves a carry and yards: 60: 0.00 / 2.0;
72: 0.05; 80: 0.09 / 3.9; 90: 0.14 / 5.6; 99: 0.35 / 9.2 (was 0.25 / 8.4 -- the top end, already too high, widens).
Archetypes at the same quality throw different moves: power back jukes and stiff arms, scat back spins and hurdles,
patient back jukes. Not yet: receivers' catches gated the same way (one-handed, diving), and the moves drawn on the film.
**The truck** (owner, 2026-10-15: *"we should add another move, a truck or power move to plow through tackles. so a
power back gets that plus stiff arms"*): squared up (`MOVE_FITS`, as the juke), he lowers his shoulder into the man --
through contact, keeping his feet at 0.88-1.02 of his speed -- and it is resisted by the tackler's strength in place of
his discipline (`resist`), since there is no fake to bite on. Owned by power over speed. Five moves now and four at most,
so even a 99 lacks one. The power back owns stiff arm and truck: 0.14 successful moves a carry (truck 154, stiff arm 52
in 1,500), 3.87 yd (was 0.10 / 3.67). League 4.20 a carry (NFL 4.28), stuffed 18.4% (18.2), 20+ 2.35% (2.31): no refit.

**The arsenal, step 2: a receiver's catches (2026-10-15; owner: *"do the receivers' catches next. we should think of
other moves for receivers, maybe one can be route running related where they are able to fake certain routes to get
better separation"*).** `FS.receiverArsenalOf`, the carrier's rule on his receiving quality -- hands, reach, agility,
speed, route running (0.66 with a wide receiver's overall rating, 0.73 a tight end's; p10 68 / p50 79 / p90 88). Four
moves, owned by contrasts: the DIVING CATCH (speed over hands -- the deep threat) lays out past the routine dive every
receiver makes (`receiverDives`); the ONE-HANDED CATCH (reach over speed) pays 0.4 of the one-handed drop
(`ONE_HAND_OWNED_SHARE`); the CONTESTED CATCH (power over speed -- the big body) gets +0.6 log-odds in the contested roll
(`CATCH_DICE_OWNED`); the ROUTE FAKE (agility over speed) is the next step. After the catch he carries his carrier's
arsenal. The owners' gains lifted league completion 59.9 -> 60.9%; refit at average by the contested roll's base
(`CATCH_DICE_L0` 0.0 -> -0.15): completion 59.9% (NFL 64.7, the old gap), Y/A 9.33 (was 9.39), INT 2.35% (2.35).
Receivers (wr1, caught / yards a target): possession 70.1 -> 72.7% / 11.27 -> 11.97, contested 70.5 -> 73.2% / 11.97 ->
12.54, deep threat 62.9 -> 61.8%, 80 65.3 -> 64.5%, 99 78.7 -> 81.0%. A low-flair, low-nerve man never laid out past the
routine dive anyway, so the dive's gate shows only on bold receivers who do not own it.
**The double move** (owner, 2026-10-15: *"the double move is what I was talking about with the route fake"* -- it
replaces a general fake at the break, built first and measured at +0.26 yd). Owned (route running over power), and
CALLED: at the snap an owner whose route has a double version (`routes.DOUBLE_MOVES`: slant -> sluggo, quick out ->
out-and-up, hitch -> hitch-and-go, post -> post-corner) runs it on his willingness (0.05 + 0.10 x flair), so the passer
knows and leads the real route. A route of two legs (`then`): the called route's break run two yards to sell it (the
hitch's stop, one; the post, three), then the turn up the field or to the corner (`RunRoute.turnedOn`). At the turn the
man on him -- in a zone, the nearest defender within five yards -- bites or reads it on route running and feet against
discipline and instinct (0.45 at even); one who bites drives on the sell 0.4 s longer (`_doubleMoveBite`). Forced onto
every chance (600 dropbacks, 273 run): bitten 52, read 84, nobody near or not yet turned 137; separation at the catch on
a ball thrown to it 4.6 yd bitten, 2.8 read, 1.7 nobody near (11 / 18 / 41 throws: too few to read completion). At the
call rate set, about 6 a 100 dropbacks; the league does not move (completion 59.9 -> 59.7%, Y/A 9.33 -> 9.37, INT
2.35 -> 2.37%). The film: "beats his man with a double move" or "reads his double move and stays with him".
⚠️ The playbook's `postCorner` is a corner route by another name (no post in it); `postCornerDouble` is the real one.

**The release against press** (owner: *"I think all of those are good ideas"*; paused once as a patch, 2026-10-15). A
fifth receiver move (agility over reach -- quick hands and feet, the slot type): when a press jam would land
(`_resolveJams`), he swims or rips through it on his agility and power against the corner's power and discipline
(`RELEASE_BEATS` 0.5 at even), and the corner is the one reaching at air. 300 dropbacks: 378 jam rolls, 204 would have
landed, the release beat 62 (landed 54% -> 38%). Deep threat (owns it): yards a target 11.15 -> 11.38, after the catch
9.5 -> 10.0. Five moves at four most shifted ownership (of 96 real receivers: diving 37 -> 26, contested 26 -> 21,
one-handed 39 -> 33, double move 31 -> 25, release 28), and with the release the league read completion 59.5%,
INT 2.56%; refit at average, contested base `CATCH_DICE_L0` -0.15 -> -0.10 and its interception base `CATCH_DICE_I0`
0.035 -> 0.029: completion **59.7%**, INT **2.34%** (NFL 2.35), sacks 6.4% (6.4), Y/A 9.50 (7.08, the old gap).
**The toe tap -- built and OFF** (`TOE_TAP`). An owner (agility over speed) would play a sideline ball from the line
itself rather than 0.3 yd inside, and keep a catch his momentum carries up to 0.4 yd out on his body control and focus
(`_toeTaps`). It never fires: 500 dropbacks with it on, no toe taps and 2 of 268 catches ruled out -- the passer leads a
receiver inside the line and he plays it feet-in, so nobody catches one AT the line. As a sixth move it only took
ownership from the others (contested catch 21 -> 13 of 96), so off it is out of the arsenal. It wants a throw that puts
the ball on the sideline first.
**The back-shoulder adjustment** (`backShoulderGain`). A ball landing behind his run is where receivers lose: 500
dropbacks, a yard or more behind him completed 33-36% and intercepted 9-11%, against 72% / 1% ahead of him. An owner
(hands over speed -- he catches the ball rather than outruns it) reads the underthrow and works back to it: on a ball
behind his run he counts up to 0.75 yd nearer it, to his reach and in the race with the man trailing him. Owner (the
possession profile): caught 69.4 -> 70.0%, picked 2.1 -> 1.8% -- small, because about 8% of throws land that far behind.
Six moves again thin ownership (of 96: one-handed 28, back shoulder 25, diving 24, release 22, double move 21, contested
13); refit `CATCH_DICE_L0` -0.10 -> -0.08: completion 59.8%, INT 2.34% (NFL 2.35), sacks 6.3% (6.4).

**The hurdle is an open-field move** (owner, 2026-10-16, the Film Room: *"the two hurdles are basically right at the LOS
and in traffic ... the defender that it says is being hurdled doesnt look like they're close enough ... typically
hurdling over a defender is done more in the open field"*). Of six hurdles traced, four were at or behind the line with
2-6 bodies within 3 yd, and every diver was 1.4-2.3 yd off when it was drawn -- the engine decides at the dive's launch.
The hurdle now fits only with nobody but the diver within `HURDLE_CLEAR_YARDS` (3) of the carrier (`MOVE_FITS`), and the
film draws it as the diver reaches him (his closest in the next 0.6 s). Hurdles: 9 in 500 plays -> 1 in 800, a receiver
33 yd downfield with nobody within 6. League 4.20 -> **4.13** a carry (NFL 4.28) -- yards that should not have been
there; raising willingness (0.14 -> 0.17) bought 0.01, so it stays, and the gap is the run game's own fit. The 99 back
8.63 -> 8.07 (still the top end too high).
⚠️ AND ONLY OVER A MAN COMING AT HIM (owner, seed 20261243: *"the defender that the ball carrier is supposed to be
hurdling over is behind them when they hurdle"* -- leverage 0.02, a corner diving at his heels; and *"the front or the
side or at a front angle makes sense too"*). The hurdle needs a dive from the side or in front (`HURDLE_FRONT_LEV` 0.45;
0.5 is square from the side). Of 1,200 plays' dives, 46 come from the side or front with the field clear; with ownership,
willingness and the roll, about one hurdle in 2,500 plays (2 in 5,000: seeds run 20263945, 20264031, both front-angle,
the nearest other man 4.5-5 yd). ⚠️ AND HE LANDS UNDER HIM: beaten, the diver was left stumbling 1.1-1.7 yd off the
runner's line, so on the film there was nothing to go over. He now lays out at the runner's feet, down (`GET_UP_SECONDS`),
and the runner goes over him -- 0.3 yd apart at the hurdle, outcomes unchanged. A hurdle over a man who goes low HEAD-ON
needs a go-low choice for a head-on tackler (open; it changes the fitted tackle).

**The QB arsenal (2026-10-16; owner: *"ok lets move to the QB arsenal"*).** `FS.qbArsenalOf`, the same rule on his
passing quality -- accuracy, arm, vision, instinct (0.82 with a quarterback's overall rating; p10 71 / p50 80 / p90 92).
Six moves, owned by contrasts: pump fake (poise over arm), escape (agility over arm), look-off (vision over agility),
throw on the run (agility over vision), anticipation (instinct over arm), touch throw (accuracy over arm). Of 32 real
quarterbacks: throw on the run 18, touch 10, look-off 8, pump 6, anticipation 5, escape 3.
**The pump fake** (`initiative._pumpFake`): on a read he passes on -- covered, more reads to come -- an owner may pump at
the man on his willingness (0.3 + 0.4 x flair), once a play. Every defender who believes the stare at that man
(`readsTheEyes`) bites and looks again 0.4 s late; the passer spends 0.3 s with it cocked (`busyUntil`). 400 dropbacks:
16 pumps (4%), 7 with a defender biting, 9 with nobody reading the stare. An owner (the cool profile): Y/A 9.19 -> 9.31,
INT 2.5 -> 2.3%, sacks 7.8% either way. The league does not move (completion 59.7%, INT 2.34%, sacks 6.3%). The film:
the arm comes forward with the ball, "QB pump-fakes -- S bites".
**The escape** (`FS.electEscape`). Before it no quarterback made a man miss anywhere (0 of 102 tackle attempts on him in
600 dropbacks: the carrier arsenal's quality rarely reached a passer, and willingness, fit and the roll did the rest). In
the pocket -- he has not started a scramble -- a passer's only move is now his escape: owned (agility over arm), tried on
his willingness, landed on agility and speed against the rusher's tackling and discipline; the rusher who misses takes
his beat and may try again. Running, he is a carrier with his carrier's arsenal. The scrambler profile (agility 95, speed
92, arm 72; owns it): sacks 9.2 -> 8.6%, nothing else moves. Three of 32 real quarterbacks own it; the league reads sacks
6.5% (6.4), completion 59.8%, INT 2.29%. The film draws it as a spin, "spin out of the sack".
**The throw on the run** (`initiative.onTheRunShare`). Everything that widens a release past his accuracy -- his speed
over his throwing pace (`onTheMoveFactor`), his balance at the release, falling away from a rusher, and the flinch's
error in his lead and carry -- an owner (agility over vision) pays 40% of. His accuracy is untouched. The improviser
profile (agility 95, vision 72; owns it): completion 60.9 -> 61.4%, Y/A 9.61 -> 9.85. League: completion 59.8%, INT
2.24%, sacks 6.5%.
**The touch throw** (`initiative.ownsTouchThrow`): dropping a lofted ball in the bucket. How far a throw carries is judged
(`CARRY_JUDGMENT`, a lofted ball the harder), and an owner (accuracy over arm) judges it half as wrong. ⚠️ Built first as
PLACEMENT -- the ball out at his receiver's reach, away from the man -- and the surgeon profile (accuracy 95, arm 72; owns
it) lost completions either way (62.2 -> 61.6% at the whole reach, 61.8% at two hands): the reach cost more than the
defender did. As carry judgment: 62.2 -> 63.3%, Y/A 9.53 -> 9.82, INT 1.5 -> 1.4%. Ten of 32 real quarterbacks own it, so
the league moved (completion 59.8 -> 60.4%, INT 2.24 -> 2.15%); refit at average by the carry error everyone starts from
(`CARRY_ERR_SCALE` 5.0 -> 5.3): completion 60.5%, INT 2.26% (NFL 2.35), sacks 6.5%; the surgeon 63.6%, an 80 passer 58.9%.
**The look-off, owned -- built and OFF** (`initiative.LOOK_OFF_OWNED`). Every passer looks off on a share of his reads
by his instinct and vision; owned, only the 8 of 32 who have it would. The league moved: sacks 6.5 -> 7.0% (NFL 6.4),
Y/A 9.50 -> 9.26, INT 2.26 -> 2.12%. Not through the defense -- reading a plain stare half as often
(`field_state.STARE_READ_SCALE`, added at 1.0) left sacks at 7.0% -- but through the passer: his head follows the eyes
he shows (`Passer._toward`), so the look-off also sets what HE sees of his read and his pocket. Wants understanding
before it is fitted; off, the league is where it was (sacks 6.5%, completion 60.5%, INT 2.26%).
**Anticipation, owned** (`initiative.ownsAnticipation`). Built so as to take nothing from anybody (the look-off's lesson):
every passer reads a STOP route before it stops; an owner (instinct over arm) reads ANY route once its break is the throwing
motion and a beat away (`ANTICIPATION_READ_AHEAD` 0.35 s), and a man breaking across the field at the break, not once he
has turned. The lead's accuracy by instinct stays everyone's. The general profile (vision, instinct 95; owns it): sacks
4.2 -> 3.3%, throwaways 4.9 -> 3.8%, completion 61.6 -> 61.9%, aDOT 8.0 -> 7.3 -- he gets it out before the rush.
The league moved (sacks 6.5 -> 5.8%, INT 2.26 -> 1.96%); refit at average by the pass rush's beat (`DICE_BEAT` 0.08 ->
0.09) and the contested roll's interception base (`CATCH_DICE_I0` 0.029 -> 0.041): sacks **6.4%** (6.4), INT **2.30%**
(2.35), completion 60.6%, Y/A 9.52 (7.08, the old gap); scrambles 2.5% (4.6, were 3.0).
**The escape, reworked** (owner, 2026-10-16: *"the QB seems to spin and immediately throw the ball. when I think escape I
think dodging the rush and escaping the pocket"*). Every escape had come in his throwing motion -- a rusher arriving as he
wound up -- and the ball he had started went out 0.1-0.3 s later. Now: no escape while winding up (committed to the
throw); a won escape commits him to the scramble (`Passer.scrambling`), as his own decision to leave does; on the way out,
still a passer, he gets the escape before his runner's moves; an owner always tries it (on a runner's willingness it fired
1 attempt in 10); and he backs himself to leave the pocket more readily (`ESCAPE_LEAVES` +0.35 on his once-a-play odds).
The scrambler (owns it): sacks 9.8 -> 7.0%, scrambles 5.7 -> 8.1%, throwaways 7.3 -> 9.1%. Traced: he gets 2-5 yd away,
then throws on the move 0.6-0.7 s later, throws it away or runs. 13 escapes in 2,500 dropbacks; league sacks 6.3%,
scrambles 2.8% (were 2.5), INT 2.28%. The film draws a dodge, "dodge out of the pocket".

## Play-action (2026-10-16; owner: *"we should also add some plays like play action that make the QB roll out of the
pocket, make it something coaches call when the defense is blitzing often"*)

The NFL (`tools/nfl_reference/bdb_play_action.py`, 2021 weeks 1-8, 8,556 dropbacks): play-action from the pocket 19.6% of
dropbacks, 8.05 yd a dropback against 6.20, sacks 7.2% against 6.4%; play-action rollouts 4.3%, sacks 2.7%, completion
71%; against a blitz (5+) the rollout is sacked 4.1% against a dropback's 8.8%. Three steps: the fake, the rollout, the
call.
**Step 1, the fake** (`FS.sellPlayAction`, `OffenseCall.playAction`, `PLAY_ACTION`). The draw in reverse, through the
same channel (`shows`): the line pass-protects while SHOWING run blocking until the fake is over (`showsUntil`), the back
crosses the passer's face toward the far B gap, and the passer meets him at the mesh a yard behind where he took it,
facing him (`fakeTo`, `fakeFacing`), for `PLAY_ACTION_SECONDS` (0.6). A defender who believes the line reads run -- a
backer attacks his gap, a safety comes down -- and re-reads once it is over. The passer's first read is a reaction after
the fake or when it was due anyway: stacked in front of the drop (a full read after the fake, 1.5 yd deeper) it cost
0.7 s (thrown at 4.17 s against 3.46, pressured 49% against 33%). `tools/nfl_reference/pa_check.py`, the same 2,000
dropbacks with and without: 2.9 defenders a play read run (0.11 without); time to throw +0.30 s; sacks 5.8 -> 6.8%
(NFL +0.8); yards a dropback 9.38 -> 10.85 (+1.47; NFL +1.85); completion 62.1 -> 60.8% (NFL flat); INT 1.8 -> 2.5% --
thrown deeper after it (aim 8.3 -> 9.9 yd), and picks grow with depth here (the NFL's play-action rate is 2.5%). Nothing
calls it yet: the rollout and the call are steps 2 and 3.
**Step 2, the rollout plays (in progress)** (owner: *"what about plays that have an intentional QB rollout?"*). The engine
had designed rollouts (`OffenseCall.rollout`) from the drills, never called in a game; rolled out on ordinary plays they
were sacked 7.6-9.4% and scrambled 10-21% (NFL rollouts 1.4-2.7%). Built: `Boot` (play-action bootleg) and `Sprint`
(sprint-out) in the playbook, CALLED only (`called`: out of the per-tier pools the legacy engine draws from), flooding the
roll side (`wr2` corner, the tight end dragging across to the flat, `wr1` digging across behind him; read high to low),
rolling RIGHT, away from the tight end and the end over him (rolled into him, the end made 124 of 141 bootleg sacks),
from under centre (`singleback`; 309 of the NFL's 422 designed rollouts), the bootleg's fake going away from the roll.
The passer's start on a designed rollout is the NFL's own (`PASSER_START_PROFILES` `qbGunRoll` / `qbUnderRoll`,
`tools/nfl_reference/bdb_start.py passer`): from the gun as slow as a drop to 0.8 s, then 3.90 yd/s at 1.5 against 2.19.
The roll-side H-back (and a sprint-out's back) is set to double the widest rusher on that side (`PassBlock.helping`; any
offensive man may now join a double, `_joinDoubleTeams` -- league unchanged). `tools/nfl_reference/rollout_check.py`:
**Boot** sacks 4.5% (NFL 2.7), completion 60.1% (71.0), INT 1.2% (1.4), 12.7 yd a dropback; **Sprint** NOT working --
sacks 12.2%, completion 42.0%, throwaways 22.9%, the right edge man 181 of 183 sacks. Traced: the H-back's own block
re-chose whom to help (dl3) and drifted inside, the back stayed in his protect job, and on the traced play the edge man
was never engaged by anybody. A sprint-out needs its protection -- the line sliding to the roll -- and the bootleg's
numbers lean on the fake fooling that same man. Next: the slide, then step 3 (the call).
**The slide (in progress)** (owner: *"yes"*). On a rollout the protection is called from the roll side (`ROLLOUT_SLIDE`,
`_rollKickout`): the roll-side H-back (or back) kicks out the widest rusher there and the line pairs the rest as it would
-- paired strictly in order from the roll side it sent linemen across to men nowhere near them (bootleg sacks 23%). A
sprint-out's back sets on the roll side with no checkdown. Now: **Sprint** sacks 12.2 -> 8.0%, completion 42 -> 61.8%;
**Boot** 4.5 -> 7.5%, 60.1 -> 59.5% (NFL rollouts 1.4-2.7% / 57-71%). The edge man still makes most sacks (111 of 120 on
the sprint-out). Traced: the H-back engages him, drives him wide and up the field, and loses him by 1.25 s -- backs block
physically, outside the line's dice -- while the passer, rolled as a scramble, climbs toward the line and meets him a
yard away. ⚠️ A ROLL TO A LAUNCH POINT AT DROP DEPTH (`ROLL_TO_LAUNCH`, built and OFF) made it worse: sprint-out sacks
20%, a longer trip to the same man. Open: the kick-out held like a block (in the dice), then the roll's path.
**The bootleg for now** (owner: *"lets just go with the bootleg for now"*). The slide is the sprint-out's only: on the
bootleg the fake does that job, and slid its sacks went 4.5 -> 7.5% (`_rollKickout`). `Boot`: sacks 4.5% (NFL 2.7),
completion 60.1% (71.0), INT 1.2% (1.4). `Sprint` stays in the book, uncalled.
**Step 3, the call** (`constants.BOOT_BASE_SHARE`, `gameplan.OffensiveGameplan.bootBias`, `Game._selectPassPlay`). The
bootleg is called at the NFL's play-action rollout share (4.3% of dropbacks), lifted by the offensive plan's lean when it
has been blitzed -- blitzes faced past `BOOT_BLITZ_NORM` (25%, the NFL's rate) on 6+ dropbacks, gated by the coach's
offensive mind and eased in, the back screen's pattern; up to 3x (`BOOT_BIAS_GAIN`). Only where the resolver can play a
fake and a roll: on the legacy resolver it is never called and draws nothing, so a legacy game is byte-identical. The
harness calls it at the base rate off a private stream. League (scorecard): sacks 6.3 -> 6.0%, completion 60.6 ->
60.0%, INT 2.30%. `test_bootleg_call.py`.
⚠️ **The bootleg's fake now goes away from the roll** (owner: *"I thought the QB was supposed to roll out to the opposite
side of the fake?"*). The passer meshed on the fake side, but the back's path still crossed his face to the ROLL side, so
the fake pulled the defense the way the passer was going. Fixed (`sellPlayAction`), and the play got slightly worse:
sacks 4.5 -> 5.1%, completion 60.1 -> 56.1%, throwaways 6.0 -> 9.7% -- the back had been finishing his fake on the roll
side and staying there as an extra protector, and the defense does not follow the fake's direction: a man who buys
play-action plays his run assignment wherever the run is faked (only the second level's stance shuffles with the back's
flow, `READ_SHUFFLES_WITH_FLOW`). The flow toward the fake, leaving the boot side empty, is what a bootleg is built on.
**The flow** (owner: *"yes do the flow next"*). A defender who read play-action as a run believes the back has it
(`Picture.ballCarrier`, `PLAY_ACTION_FLOW`): his run job chases the back the way the fake went, until he re-reads pass;
the read itself reads the real carrier, or the belief would hold itself up. It works where it reaches -- the end who bit
moves toward the back at 2.6 yd/s against 0.6 -- and changes the bootleg not at all (5.1% sacks, 56.3% complete): by 0.8 s
most of the men who bit have re-read pass. ⚠️ THE LINE SHOWING RUN PAST THE MESH (`PLAY_ACTION_LINE_SECONDS`, kept at the
fake's 0.6) made it worse -- 1.2 s: sacks 14.7%; 1.8 s: 29.7% -- and the man is the boot-side end (203 of 220): reading
run, his job is to CONTAIN his edge, so he sits on it whichever way the fake goes, which is how a bootleg is stopped. It
works when he bites and chases the run down the line. Open, and the next step: his choice after the fake -- stay home
by his discipline, or crash after the run.
**A blocker on the end** (owner: *"can we assign a blocker to the end, like the TE?"*). The H-back, the boot-side blocker
in the set, assigned the boot-side end (`_rollKickout`), and -- found doing it -- a designed rollout's protection kept in
the dice (`ROLLOUT_KEEPS_DICE`: `_dicePocket` dropped every block to the physics the moment any roll began). Bootleg, sacks
/ completion: neither 5.1 / 56.3; dice kept 8.3 / 56.1; H-back on the end 11.3 / 53.5; both 9.6 / 61.7 (the sprint-out
improved with both, 8.0 -> 6.8%). The H-back's block is physics, and the end beats it; the dice are a fixed pocket's --
each block sits between its rusher and the passer wherever he is, so on a roll every blocked rusher slides along with him
and the moved launch point buys nothing. Both kept, OFF for the bootleg. A rollout needs blocks a man has to run past to
reach the passer.
**Blocks that stay where the pocket was** (owner: *"lets try it"*). On a designed rollout the dice now hold toward the
pocket he left -- his drop's depth, at most 5, on his snap spot (`_diceCenter`, `ROLL_DICE_ANCHOR_DEPTH`) -- so a held man
stays held there and one who wins his rep is sent at the passer himself and has to run to him. With that the H-back's
block on the bootleg's end holds (`BOOT_KICKOUT`, on). `rollout_check.py`: **Boot** sacks **2.5%** (NFL 2.7), completion
60.6% (71.0), INT 1.6% (1.4), 13.3 yd a dropback (6.8 -- the league's Y/A gap); **Sprint** sacks 2.9% (1.4), completion
62.3% (57.4), scrambles 9.1%. League with the bootleg called: sacks 6.0%, completion 60.4%, INT 2.27%, Y/A 9.65. Open:
the bootleg's completion (60.6 against 71).
**Where he throws from** (owner: *"the QB barely rolls out before passing the ball. can we look at the NFL data to see
where QBs roll out to before actually throwing?"*). `tools/nfl_reference/bdb_rollout_launch.py`, NFL 2021 weeks 1-8, the
passer at `pass_forward`, median: play-action rollouts (n 355) 4.3 yd across from his snap spot, 8.8 behind the line, at
3.1 s, moving 5.1 yd/s; plain rollouts (n 68) 6.2 / 7.7 / 2.5 s / 5.6; a pocket dropback 0.5 / 7.3 / 2.6 s / 0.9. Ours
threw the bootleg from 2.2 across and 2.6 deep at 1.9 s, and the sprint-out from 3.7 / 2.3 / 1.5 s: rolled as a scramble he
climbed toward the line as he widened, then planted. Now (`ROLL_ON_THE_MOVE`) a designed roll goes back and out toward 8
deep and 7 across (`ROLL_MOVE_DEPTH`, `ROLL_MOVE_AIM`), his throws open at 2.5 across (`ROLL_THROW_ACROSS`), and he throws
moving -- no plant. Bootleg: 5.0 across, 6.7 deep, 2.3 s, 5.3 yd/s; sprint-out 3.9 / 5.1 / 1.7 s / 3.4 (still early and
shallow). Results, sacks / completion / INT: Boot 2.0 / 60.3 / 3.0 (NFL 2.7 / 71.0 / 1.4); Sprint 4.5 / 59.8 / 1.7 (1.4 /
57.4 / 1.5). Opening the throws at 4.0 across put him nearer the NFL's spot and cost more (Boot sacks 2.5, INT 3.5;
Sprint throwaways 16%). League: sacks 6.0%, completion 60.6%, INT 2.25%. Open: the bootleg's interceptions doubled (1.6 ->
3.0) with the throw on the move.
**One motion, an arc** (owner: *"it needs to be more of a single motion, where the QB goes from the handoff right to an
arc out of the pocket, more of a fluid rollout"*). `tools/nfl_reference/bdb_rollout_path.py`: NFL play-action rollouts
never slow -- 0.3, 1.7, 3.2, 3.9, 4.3, 4.5 yd/s each quarter second -- and go back first (7.2 deep and 0.2 across at 2.0
s). Ours ran to the mesh, stopped dead on it (it was held as his target past his arrival), reversed (0.3 yd/s at 0.9 s)
and ran a straight line. Now a designed roll skips the mesh as a target -- he still faces the back through the fake --
and steers at a point a lead ahead on a curve (`Passer._rollArc`, `ROLL_ARC_*`): his width grows with his depth, starting
on the fake's side, and past the curve it stays a lead to his side, at most 10 yd across. Speed now 1.6, 2.9, 3.8, 4.4,
4.6, 4.7 yd/s; thrown 5.6 across, 6.7 deep, 2.0 s. Boot sacks / completion / INT 4.2 / 62.8 / 2.1 (was 2.0 / 60.3 / 3.0;
NFL 2.7 / 71 / 1.4); Sprint 5.3 / 59.9 / 1.4. League unchanged. ⚠️ OPEN: the extra bootleg sacks are tucks -- 45 of 63 are
the passer running out of bounds behind the line with no tackler (`SCRAMBLE_BEHIND_THE_LINE_IS_A_SACK`): from the arc's
depth `_runOdds` sees room and he takes off for the sideline.
**Room round the edge closes too.** Outside the tackles the room he read was `_daylight`, the distance to the nearest
man in front as if he stood still: from nine yards deep it read 11.1 yards and he tucked 97% of the time (208 tucks in
1500 bootlegs, 45 run out of bounds behind the line). Now (`EDGE_RUN_CLOSES`) the same read as through the line -- yards
upfield before anybody can meet him, every man closing -- on a fan of 70 degrees (`EDGE_LANE_DEGREES`). Tucks 208 -> 91,
behind the line 45 -> 16, the runs he takes 8.3 yd at the median. Boot sacks 4.2 -> 2.3% (NFL 2.7), completion 62.0, INT
2.3; Sprint sacks 5.3 -> 3.0%. League scrambles 2.8% (NFL 4.6; was 2.7-3.1 run to run). test_pocket / test_scramble /
test_coverage_calls fail the same with it off.
**The flat** (owner: "ok continue" -- the bootleg's completion, 62% against 71). Depth for depth ours completed about
as the NFL does; the mix was the gap. `tools/nfl_reference/bdb_rollout_depth.py` (BDB 2023 tags joined to nflverse air
yards): 61% of NFL play-action rollout throws travel 5 yards or less, ~80% complete; ours 4%, half going to the corner at
16. Nobody was in the boot-side flat -- the tight end lined up backside and crossed at seven, the H-back blocks the end,
and only the wideouts, tight end and back are targets. A set for it (`BOOT_SET`, 'boot'): the tight end on a wing outside
the H-back, running the flat. With the corner still read first: 63.1% / INT 3.2%. Read flat first -- the flat defender's
read, sink and it is the flat, jump and it is the corner: **71.1% complete (NFL 71.0), INT 1.2% (1.4), sacks 2.5%
(2.7)**; 68% of throws 0-5 air yards (NFL 61% at 5 or less, 18% of them behind the line), 11% 20+ (9%). League: sacks
6.0, completion 60.9, INT 2.24. Open: 13.1 yds a dropback (NFL 6.8), the league's Y/A gap. Punts: out of bounds 1.8% (NFL 10.3) and downed 7.8 (12.3) are the punter's placement (skills, next);
net 39.5 (41.8).


**Order:** ~~coverage~~ (done 2026-10-14: corner, single-high and lane safeties, linebacker man, zone) -> ~~the pass rush and
protection~~ (done 2026-10-14) -> ~~run blocking and the shed~~ (done 2026-10-14) -> ~~route running as a skill~~ (2026-10-14: nothing to build) -> then fit the passing and running games against
the NFL with everybody modelled (owner: *"its pointless to start tuning without all the skills yet"*).

### The corner and the safety in full plays (2026-10-14; `field_state.COVER_SKILLS`, on)

`manCover` hands out `CoverFollow` for every man assignment (`defenseJob`, and `callPlay`'s run-read and posture
builds); a call with ONE deep defender (Cover 1's full-width lane, or a single-high `deepHelp`) gets `CoverDeep`; two-high
and three-deep stay `DeepHelp`. Both show the old names to a watcher (`looksLike`); the two type checks became
`isCoverJob`. The league's calls (`initiative.COVERAGE_SHARES`): cover 3 35%, cover 1 24%, cover 4 18%, cover 2 13%,
cover 2 man 5% -- so the follow corner plays ~29% of dropbacks and the deep safety 24%. Same cost. Passing, 3,500 aimed
throws, old / skills / NFL: Y/A 5.97 / 7.03 / 7.08, aDOT 6.52 / 7.20 / 7.78, comp 58.9 / 58.9 / 64.7%, INT 2.99 /
2.55 / 2.35%; at 20-30 air yards comp 25 / 34 / 41%, at 30+ 13 / 28 / 29%; INT at 10-15 7.1 / 5.1 / 3.2%. Not tuned
(the owner: no tuning until every skill is modelled).

### Linebacker coverage: the man in the backfield (2026-10-14; `football_skills.CoverBack`)

NFL (BDB 2026 man coverage, `man_separation_2023`, by the receiver's position and his man's): a TE covered by a LB 3.5
yd at the throw, 2.8 at the catch, caught 69%, separation 5.6 / 4.5 / 3.2 / 2.8 / 3.2 at 0.5-2.5 s; a RB covered by a
LB 3.9 / 2.6 / 68%, 8.4 / 7.4 / 6.2 / 4.9 / 4.0 (a WR, for scale, 2.0 / 1.7 / 57%). The sim's tight end (covered by the
`de`) already tracked it; the back did not -- 10.8 / 10.6 / 10.0 / 8.9 / 8.1, 6.3 at the throw: the follow corner's
cushion, measured from a back six yards deep, came out at eleven yards and was kept. Tried and dropped: the cushion
shrinking with his man's DOWNFIELD speed (the tight end went too tight, the back barely moved), and the cushion measured
from the line (the same). `CoverBack` (handed out by `manCover` to a man lined up more than `BACK_FIELD_YARDS` behind
the line): drive on where he is going -- the dice tackler's lead, at most `BACK_LEAD_SECONDS` -- down to about the line
(`BACK_HOLD_YARDS`; `BACK_HOLD_BLOCKING` while he stays in to block), then follow him once he is `BACK_OUT_YARDS` past
it or the ball is up. After: 10.8 / 10.1 / 8.0 / 5.3 / 3.8, 4.1 at the throw, 3.7 at the catch (the early gap is the
back lining up deeper than the NFL's). Same cost.

### Zone coverage as a skill (2026-10-14; `football_skills.CoverZoneSkill`, `field_state.ZONE_SKILL` on)

NFL reference `tools/nfl_reference/bdb2026_zone.py` (BDB 2026, 2023, zone plays, 10,092 throws): caught 72.6%, INT
2.56%, the target's nearest defender 4.3 yd off at the throw and 2.8 at the catch, over him (deeper) 78%; behind the line
89% caught (9.2 / 5.3 yd), 0-5 air 83% (4.9 / 3.2), 5-10 71% (3.6 / 2.5), 10-15 63% (3.1 / 2.2), 20+ 38% (2.3 / 1.4);
coverage defenders' depth at the throw: ILB 6.2, MLB 6.8, OLB 5.5, CB 10.1, FS 15.9, SS 14.8. The old zone (stand on the
landmark, sit on the deepest man inside the circle): 6.3 / 5.1 yd, caught 61%, hooks at 9-10 yd. Two changes. The
underneath landmarks at 8-10 yd go to the NFL's linebacker depth (`initiative.UNDER_DEPTH` 7; Cover 2's flat corners
and Cover 1's robber keep theirs). The skill: a receiver whose next `ZONE_LOOK` s takes him within `ZONE_REACH` radii of
the landmark is a candidate; one is picked by a roll weighted to the nearest and kept while he stays; underneath he plays
between his man and the passer (`ZONE_UNDER`), deep over the top (`ZONE_OVER`), never more than `ZONE_LEASH` radii from
the landmark; the throw and the passer's eyes as before. After: 5.3 / 4.4 yd, INT against zone 3.3 -> 2.6%, hooks at 7.
All passes: aDOT 7.84 (NFL 7.78), INT 2.56% (2.35), Y/A 7.47 (7.08), completion 57.4% (64.7 -- the passer side, below).
Cheaper (dropback 105 -> 96 ms). Tried and dropped: rallying to the catch once the ball is up -- `chaseBall` already
does, before any coverage job's own logic. Still open: the NFL's defenders close 1.5 yd during the flight, the
engine's 0.9 (shared by every coverage); and open throws complete too rarely -- behind the line 71% with ~10 yd of room
(NFL 89%), mostly checkdowns to the back, often forced or marked overthrown on 3-5 yd throws.

### The deep zones over a lane (2026-10-14; `CoverDeep(laneY, laneWidth)`, `field_state.DEEP_LANES_SKILL` on)

Cover 2's halves, Cover 3's thirds and Cover 4's quarters are the single-high safety's job over part of the field: the
deepest man in HIS lane (`DEEP_LANE_MARGIN` past its edge) in front of him, the passer's eyes only onto a man in it, the
ball as before. ⚠️ Plain, it sat too shallow (safeties ~13 yd at the throw, deep-third corners ~6.6; NFL FS 15.9, SS
14.8) -- the single-high logic sizes everything from the cushion he lined up with, and a deep-third corner lines up with a
small one over a receiver on the line, then gathers on the passer's set -- so a lane is floored at the old deep help's
depth (`DEEP_LANE_FLOOR`, `field_state.DEEP_HELP_DEPTH` 16). Against zone, old deep help / lane skill / NFL: separation
at the throw 5.3 / 4.8 / 4.3, at the catch 4.4 / 3.9 / 2.8, INT 2.6 / 2.5 / 2.6%; 20+ air caught 30 / 40 / 38%, nearest
man over 46 / 44 / 47%; safeties at the throw 16.0 / 15.1 / 14.8-15.9, deep corners 11-12 / 9.5-10 / CB 10.1. ⚠️ The
trade (owner to see at fitting): with the deep man in his lane rather than hanging over the middle, a deep catch runs on
-- Y/A by air yards 10-15 10.4 -> 11.3 (NFL 8.5), 20-30 12.1 -> 18.4 (11.5); all passes 7.47 -> 8.25 (7.08). That is
pursuit and tackling after the catch, the fitting stage. `test_defense_reads`: the safety's posture is the deep help, old
or skill.

### Getting open when the route is done (2026-10-14; owner: *"a general 'get open' skill that the receivers should switch to
if they finish their routes and the QB hasnt thrown the ball yet or is scrambling"*; `field_state.GET_OPEN`, on)

The scramble already had its drill (`RunRoute.drillSpot`) and a settle route its window (`_settleWindow`); a route that had
run its course kept going -- an out to the sideline, a hitch on its spot. `RunRoute._routeDone`: the ball still in the
passer's hand, the route broken, not a settle route or one tracked in flight (a go, a post: he keeps running), and either
`GET_OPEN_HOLD` sat on a stop route or `GET_OPEN_AFTER` run on past the break or within `GET_OPEN_SIDELINE` of the
sideline. `openSpot`: the spots `GET_OPEN_STEP` round him scored by room from the nearest free defender (capped), a
clear lane from the passer (`GET_OPEN_LANE_WEIGHT`), not drifting past `GET_OPEN_DEPTH`; picked by a roll, his instinct the
sharper. NFL by time to throw (BDB 2026, man and zone): the target as open after 3.5 s as at 2.5-3 or more (zone 5.1 yd)
-- the sim already was (7.2), so this is behaviour, not a number: it works on 49% of dropbacks (363 receivers in 400),
late zone separation +0.3-0.5 yd, completion 58.6 -> 57.4% and INT 2.40 -> 2.80% within noise at ~3,500 throws.

### The release against press: measured, and left as it is (2026-10-14; `tools/nfl_reference/bdb2026_press_release.py`)

NFL 2023 (BDB 2026), man coverage, the targeted receiver pressed (801 reps): over the first 0.6 s, 86-90% go straight up
the field (under 0.4 yd across) whatever the corner's leverage -- inside / head-up / outside alike; away from his shade
against into it 1.41 against 1.29 yd at 1.0 s (26 and 13 reps). So a release DECISION against leverage has nothing to fit,
and the lean that does exist -- across as he gets up the field, by route -- is already the route tree's, measured at 3 / 5
/ 8 yd (`routes._PRESS_RELEASE`); with the jam contest (`FieldState._resolveJams`, which fires for the follow corner too)
that is the release. Simple over exact.

### Route running against zone, and adjusting to the throw (2026-10-14)

**Sitting down against zone: nothing to fit.** NFL 2023 (BDB 2026), the targeted receiver's speed at the throw, man /
zone: hitch 3.5 / 3.4 yd/s, in 5.4 / 5.6, out 6.0 / 5.8, cross 7.8 / 7.4, slant 5.3 / 5.2, post 6.6 / 7.1, go 7.4 / 7.4,
flat 6.4 / 5.9 (only the back's angle slows against zone, 5.1 / 3.9); stopped (under 2 yd/s) as rarely against either. The
settle routes and getting open are what there is.

**Running under a ball led ahead of him** (`field_state.ROUTE_TRACK_CATCHES_UP`, on). Tracking a ball he held the speed he
found it at (`ROUTE_TRACKING_HOLDS_SPEED`, NFL-grounded for the ordinary ball); a ball 1-3 yd ahead was out of reach --
the catch machine (`tools/viewer/catch_machine.py routes`) caught 18% there against the NFL's 53%, and a ball planned 2 yd
off arrived 1.4 off. Now he runs what it takes to be under it when it comes down (`perceivedArrival` over the flight
left), up to flat out; on a ball thrown to him that is about the speed he has. Machine: ahead 1-3 yd 18 -> 29%
(crossing 26 -> 52%, NFL 50%; settle 9 -> 0%, NFL n=3), planned 2 / 3 yd off arrived 1.4 / 2.5 -> 1.1 / 1.6, on-target
93% unchanged. Full plays: completion 57.4 -> 57.6%, Y/A 8.27 -> 8.43, 30+ air caught 29 -> 34% (NFL 29).

### Receivers and the sideline; getting open without stopping (2026-10-14; owner: *"when receivers finish their route
they freeze momentarily and then proceed with trying to get open. also they dont seem to be aware of the sideline and run
off the field at times"*)

**The sideline.** Only a route that runs on past its break was kept inside it; one that breaks to a point out wide (the
whip, the flat, the quick out) ran at a spot past the line. Now every route (`RunRoute.aim`, `ROUTE_KNOWS_SIDELINE`) stays
`ROUTE_SIDELINE_ROOM` inside it, and turns up it as far out as it takes -- his speed toward it over his grip
(`ROUTE_SIDELINE_GRIP`) plus the ground he covers before he looks again (`ROUTE_SIDELINE_LOOK`); an aim already held to the
edge counts. Getting open, a spot further toward a sideline than his stopping room allows is not on the list. Receivers
out of bounds while the passer still has the ball, 300 dropbacks: 15 -> 3 (the larger raw counts were throwaways landing
out of bounds, a receiver chasing the ball).

**The freeze.** Getting open braked onto a spot three yards off (a stop route `arrive`s) and waited there for his next
look, and "stay here" was one of his spots -- a target on his own feet stops a man dead. He now picks his way by the spots
and runs on through it (`GET_OPEN_AIM`, `arrive` false while `gettingOpen`), never standing; `GET_OPEN_HOLD` 1.0 -> 0.3 s
after a stop route. Still runs of a receiver working open (under 0.6 yd/s), 300 dropbacks: 39 of ~0.3 s -> 2 of 0.06 s.
Passing within noise (INT 2.80 -> 3.28% at ~3,500 throws).

### The fitting stage, 1: yards after the catch (2026-10-14; owner: *"lets start with the main fitting stage"*)

`tools/nfl_reference/scorecard.py` puts the sim's full dropbacks and runs against NFL 2021-23 play-by-play in one table.
The biggest gap is yards after the catch on intermediate and deep throws (10-15 air: 11.9 vs 3.4; 15-20: 15.6 vs 4.2),
which is most of Y/A 8.8 vs 7.1. Traced (`bdb_window.py`'s rally, BDB 2021): the catch itself is the NFL's -- the
catcher's and the nearest defender's speeds, distances and the defenders within 10 yd all match -- and the tackle skill
from NFL positions, everyone on the field (`replay_scorecard --everyone`, `FLOOS_DICE_DRILLS=1`), is fine or a little
strong. What differs: (1) NFL catchers do not sprint after the catch (open catches ~5 yd/s for two seconds; the sim's
6.4-9.5) -- a carry pace was built (`football_skills.CARRY_PACE`) and measured NOT the fix (10-15 YAC 11.9 -> ~11, runs'
20+ 2.3 -> 0.5-0.9%), left off; (2) the long catches are made with NOBODY deeper than the catcher: at 15-20 air 38% of
the sim's against 4% of the NFL's, because the deep coverage is too shallow -- the NFL's deepest man at the throw is
19.6 (Cover 3) / 18.8 (Cover 1) / 21.1 (Cover 2), lining up at ~14 and backing off faster as the routes develop; the
sim's lined up at 12.0 (`'s'`, `'s2'`) and the deep lanes' floor (`DEEP_HELP_DEPTH`) held them at ~16. Tried (switches,
defaults unchanged): aligned at 14 and the lane floor at 20 put Cover 2/3/4 depths on the NFL's (Cover 3 at 2.5 s 18.6
vs 19.8) and cut 10-15 YAC to 9.9, 15-20 to 12.0 -- still ~3x. Still open: Cover 1's single high (16.0 vs 19.3 at 2.5 s,
no floor), the NFL's rotation of the second safety down to ~8 before the snap in single-high, and routes caught with
nobody in front -- stick (the tight end) YAC median 10.8 (NFL hitch 1.0), post 10.4 (2.0), go 11.3 (2.0), wheel 13.0.

### The fitting stage, 2: the deep coverage (2026-10-14; owner: *"yes take the deep coverage next"*)

NFL 2023 (BDB 2026), the deepest two defenders past the line from the snap (`deepbail.py`, fitting notes): Cover 3
13.9 / 8.5 at the snap, the deepest +1.1 by 1.0 s, +4.0 by 2.0, +5.9 by 2.5 (19.8), +8.0 by 3.0 -- about 0.9 t^2; Cover 1
13.8 / 7.4 -> 19.3 at 2.5 s; Cover 2 14.5 / 10.7 -> 20.2; Cover 4 12.5 / 10.7 -> 17.1. The sim's: both safeties at 12.0
whatever the call, the deepest ~15.4 at 2.5 s, held by the lanes' fixed 16. Two pieces, both on:
- **The shell is the call's** (`initiative.DEEP_SHELL`, `_alignShell`, after the front is placed -- placing the front
  re-set them): a deep job at `SHELL_DEPTH` 14 (Cover 4 `SHELL_DEPTH_QUARTERS` 12.5), the lone deep safety in the middle
  of his lane; a safety the call brings down at `SHELL_ROTATED_DEPTH` 8.
- **The deep man's drop** (`football_skills.DEEP_DROP`): never shallower than his depth at the snap plus
  `DEEP_DROP_ACCEL` (1.8) t^2 / 2, to `DEEP_DROP_MAX` 22, backing off at the drop's own speed while the passer has the
  ball (on a run, a throw or a scramble he plays that). Replaces the lanes' fixed floor; Cover 1's single high too.
Depth at 2.5 s: Cover 3 18.9 (NFL 19.8), Cover 1 19.0 (19.3), Cover 4 17.6 (17.1), Cover 2 18.3 (20.2; its safeties
still come forward in the first second, 12.8 at 1.0 s vs 15.6). Scorecard (4,000): Y/A 8.84 -> 8.10 (NFL 7.08), YAC per
completion 8.8 -> 7.1 (5.2), p90 25.6 -> 16.1 (12), at 10-15 / 15-20 air 11.9 / 15.6 -> 8.4 / 9.3 (3.4 / 4.2); 15-20 yd
catches with nobody deeper 38 -> 4% (NFL 4%); runs unchanged. Open: completion at 10-20 air rose (62% vs 55.6), the
underneath softer; and the man behind a 10-15 yd catch is 7.2 yd off it (NFL 3.4) -- deep enough, but not driving on it.

### The fitting stage, 3: short completions and the sideline (2026-10-14; owner: *"yes lets look at that"*)

Short throws (0-10 air) by separation at the arrival against NFL 2018 (`bdb_window.py`): open throws completed too
rarely (3-5 yd: 72% vs 77; 5+: 67-73% vs 86). Traced arrival by arrival (`shortmiss.py`, fitting notes): of the open
misses, the biggest single kind was FEET OUT -- 1 in 6 of the wide-open short throws, the ball right in his hands. Two
causes, both the sideline: (1) the passer's lead runs along the route and his anticipation and placement push it on, and
nothing asked where the line was -- the ball came down a median 2 yd out of bounds on whips, outs and flats
(`initiative.THROW_KEEPS_INBOUNDS`: his intended spot at most `THROW_SIDELINE_ROOM` 1 yd inside; the measured release and
carry errors still put some out); (2) tracking a ball coming down past the line the receiver ran out after it
(`field_state.RECEIVER_FEET_IN`: he plays it from the nearest spot `FEET_IN_ROOM` 0.3 inside and reaches). Feet-out
incompletions 98 -> 10 per 3,000 dropbacks; open short throws caught 88% with the ball at him (machine fit 94%), 79% with
5+ yd (was 67-73, NFL 86). ⚠️ The scorecard read the 0-5 band 8 points low: the sim's throwaways have no aimed depth and
were all counted at the line; they now count in the totals only. Open: a quarter of short throws are FORCED (pressured or
past his patience with nobody above his bar) and complete 44% -- the passer's pressure decision, with scrambles at 0.2% of
dropbacks against the NFL's 4.6%.

### The fitting stage, 4: the passer under pressure as dice -- built, off (2026-10-14; owner: *"yes go ahead"*)

The sim's passer leaves the pocket on 2.6% of dropbacks (NFL ~11%, BDB 2023 `dropBackType`), runs on 0.2% (NFL 4.6%), and
a third of his throws are FORCED (pressured or past his patience with nobody above his bar), complete ~52% with 4.7%
picked. Built behind `field_state.PASSER_DICE` (off): (1) whether he backs himself to leave the pocket is his call for the
play, rolled once with odds from agility and nerve (`Passer._backsHimself`; it was a fixed test, the same every snap);
(2) pressured with nobody open he may take off from the pocket, and on the move run or keep extending, both a roll on the
yards he would make PAST THE LINE before anybody meets him over the gain he wants (`initiative._runOdds`; read from his
feet, 3.9 yd of room six yards deep sent him off to be caught behind the line, 55 of 94 tucks); (3) a free defender
chases a scramble a reaction late, two if his back is to the passer (`SCRAMBLE_READ_REACTS`, with the dice). ⚠️ LEFT OFF
BECAUSE THE POCKET HAS NO LANES: at the tuck the sim's passer has ~4 yd of daylight to the nearest defender in front
(blocked or not) where NFL scramblers have ~8 -- whatever the odds, half the runs end behind the line. The dice line
places every blocked rusher on the straight line from the passer, pushing in, so the pocket closes evenly round him; NFL
edge rushers arc round the tackles and often run past his depth, which is what opens the middle (the open item from the
pass-rush fit, "the edge's arc past the tackle is not modelled"; reference `bdb_protection.py` edge rush paths).

### The fitting stage, 5: the edge arc (2026-10-14; owner: *"yes model the edge arc"*)

The dice pocket placed every blocked rusher on the straight line from the passer and pushed it in, so the pocket closed
evenly round him: edge rushers stalled 3.7 / 4.3 yd behind the line at 2.0 / 3.0 s (NFL 4.5 / 6.2, `bdb_protection.py`
edge rush paths), and a passer who tucked had ~4 yd of daylight (NFL ~8). Now an EDGE pair (the rusher more than
`DICE_EDGE_BOX` across from the ball when the block forms) is ridden upfield to an apex `DICE_ARC_WIDTH` (4.5) outside the
passer at his depth, at `DICE_ARC_YPS` (4.0) x the matchup, and turns in on him from there at the pocket's own push
(`FieldState._diceLineMove`, `DICE_EDGE_ARC`, on). Fitted (600 dropbacks): edge rushers at 2.0 s 5.0 deep and 0.9 wide
(NFL 4.5, 0.7); pressured 28% at 2.5 s (32%, 2.7); sacks 6.4% (6.4); pressure from in front / the side / behind 57 / 41 / 2%
(54 / 41 / 5). The passer dice (`PASSER_DICE`, off) gain from it but not enough: the escape gate and the run read now give
a free defender his reaction before he chases (`field_state.reactsReach`, with the dice), and he leaves the pocket on
4.5-7% of dropbacks -- but ~30% of his escapes end in a sack (NFL ~6.5%), so the scramble's own movement is the next
layer. Also open: the passer's drop -- 5.6 yd deep at the end (NFL 7.4); quick-game drops (called 3) sit at 5.0 all play.

### The fitting stage, 6: the passer's drop (2026-10-14; owner: *"yes go ahead"*)

NFL 2023 gun passers (`bdb_qbdrift.py`): 4.8 / 5.5 / 6.6 / 7.6 yd deep at 0.5 / 1.0 / 1.5 / 2.0 s, set at a median 7.7, and
the later the throw the deeper it leaves (6.3 / 7.2 / 7.8 at 1.5-2.0 / 2.0-2.5 / 2.5-3.0 s); at the end of the dropback
7.4. The sim's dropped to his call's depth and stood there -- a quick call (28% of dropbacks) at 5.0 however long he held
it -- so throws left from 5.2-5.5 at every moment and the dropback ended 5.6 deep. Now, set and still holding it, he keeps
giving ground at `PASSER_RESET_PACE` (2.0 yd/s) to `PASSER_RESET_MAX` (7.8) (`Passer._heldDepth`), and a pocket step is
taken from where his drift has him (it held him in place: 55% of passers still holding it at 2.0 s had stepped).
Release depth 6.0 / 6.4 / 6.8 / 7.8 at 1.5-2.0 / 2.0-2.5 / 2.5-3.0 / 3.0-4.0 s; the dropback ends 6.6 deep. The middle
stays short of the NFL's (7.2 at 2.0-2.5) whatever the pace -- every pocket step moves him up (the NFL's moves 0.2-0.4 yd
after his set), and there are more with the edge arc. Sacks 5.7% (NFL 6.4), pressure 29% at 2.5 s. ⚠️ `test_pocket`'s
`testAnEvenFrontHoldsButNotForever` reads 2.94 s against its 3.0 floor (its note's 5.25 is older still); two of the file's
old failures now pass. The passer dice still lose 31-36% of his escapes to sacks: the tucks that end behind the line now
come from the scrambler's out-of-time rule (`_runDownDecision`), which reads the room from his feet, not past the line.

### The fitting stage, 7: the passer's calls under pressure as dice, ON (2026-10-14)

With the edge arc and the deeper drop in, `PASSER_DICE` (section 4) went back on with three more fixes: (1) the
scrambler's out-of-time tuck (`_runDownDecision`) rolls on the gain past the line too; (2) the run roll is SHARP
(`SCRAMBLE_RUN_TEMP` 0.4 yd): rolled every look, a soft roll was a hazard rate -- 1-9% a look on a lane that loses
yards adds up over a scramble; (3) he leaves when he FEELS it (`EARLY_ESCAPE`, on with the dice): deciding only when out
of time, he left with the nearest free rusher 1.9 yd off and moving 1 yd/s, and a third of escapes were sacked (NFL
scramblers break with the rusher a median 3.2 yd away, BDB 2023). It was off since 2026-10-06 because every passer who
backed himself left (19.7% of dropbacks); now backing himself is a per-play roll (`PASSER_LEAVE_ODDS` 0.4). Fitted (2,000
dropbacks): leaves the pocket 10.9% (NFL ~11), escapes sacked 19% (from 34), scrambles 2.3% (NFL 4.6; was 0.2), sacks
6.8% (6.4); pressured dropbacks end throw 76 / sack 20 / scramble 5% (NFL 72 / 19 / 9). The gain he wants
(`SCRAMBLE_GAIN_SHARE` 0.15 of his run bar) trades sacks for scrambles one for one -- at 0 scrambles 3.9% and sacks 8.2%
-- because a scramble run in marginal room is stopped behind the line about half the time: the scramble run itself is
the next item. ⚠️ `test_pocket.testNoBlockHoldsForever` fails with the dice on (passes off): the passer now leaves before
the dominant-line fixture's rusher gets home.

### Do players differ? (2026-10-14; owner: *"I am concerned that it seems like player attributes dont create variation in
behavior"*, *"we need to see what a low rated player looks like vs a high rated player"*, *"I'd also like to see how
mental/non physical atributes affect performance"*, *"id hope that archetypes would emerge with different mental
attributes"*)

Two tools: `player_spread.py` (the spread between players with each sample's luck taken out, NFL 2021-23 player-seasons
against the sim) and `tiers.py` (the same seeded plays with ONE player's ratings at 60 / 70 / 80 / 90 / 99 -- all of them,
only the mind (`mental`: instinct, focus, discipline, poise, vision, creativity, xFactor) with the body at 80, only the
body, or an archetype mix (`profile:NAME`)). Fit the league with average players; read the players off the tiers.
**Findings (all ratings 60 -> 80 -> 99):** QB comp 47.5 / 58.1 / 65.8%, Y/A 6.2 / 7.8 / 8.9, INT 6.2 / 2.1 / 1.6%, sacks
7.3 / 6.1 / 5.4%; RB ypc 2.0 / 4.1 / 8.7 (20+ 0.3 / 2.0 / 10.5% -- the top end beyond any NFL back); WR catch 50 / 66 /
73%, yards per target 4.8 / 9.8 / 15.8, but he is TARGETED the same 38-40% whatever he is; CB yards per target allowed
10.7 / 8.6 / 8.6 (weak); the named DE NOTHING -- he never rushed (below). **The mind:** QB mental 60 -> 99 makes him
WORSE in yards (Y/A 8.0 -> 7.1), with more sacks (5.7 -> 7.5%) and throwaways (1.5 -> 6.4%) -- it mostly feeds discipline,
which raises the window he waits for; RB 3.4 -> 4.3 ypc; WR flat above 80; a CORNER'S MIND REACHES NOTHING (identical
rows). **Archetypes (QB, body at 80):** the field general (instinct, vision, focus 95) sacked least (4.0%) and picked
least (2.0%); the game manager (discipline 95) throws away most (7.9%); the cool head (poise, focus 95) stands in --
fewest scrambles, more sacks; the GUNSLINGER (creativity, xFactor 95, discipline 65) is simply better, with no risk
side (INT 2.4% vs 2.9%): nothing yet lets boldness throw into coverage.
**The named DE rushes** (owner: *"yes the named DE should rush on most calls"*; `initiative.DE_RUSHES`,
`DE_RUSH_SHARE` 0.9). He trades places with the lineman on his edge (`DE_SWAP_WITH` dl1; `DefenseCall.swap`, applied
once the front is set -- with the on-the-line flag, or the protection left him to the tight end and the back on 98% of
his reps), rushes with his own ratings, and dl1 takes his job. His move choice pays through the matchup
(`DICE_MOVES_BY_MATCHUP`: speed by his agility over the blocker's, power by power, cubed; a smaller edge for the
counter) where it was flat bonuses. Tiers: team sacks 5.1 / 7.2 / 11.2%, his 0.1 / 1.7 / 7.1% of dropbacks (an average
end about a good NFL starter's 10 a season, a 90 about 17). League: pressured 32% at 2.5 s (NFL 32%, 2.7), pressured
ending throw / sack / scramble 74 / 21 / 6% (72 / 19 / 9), sacks 7.5% (6.4).

### The fitting stage: where it paused (2026-10-14; owner: *"lets find a place to pause when we can"*)

**Done (2026-10-15) -- the contested catch as dice** (`field_state.CATCH_DICE`, `_diceCatch`, ON). The NFL's tight
window is flat to ~15 air yards and then drops at once, so the catch odds are flat to `CATCH_DICE_KNEE` (13) and fall
steeply (`CATCH_DICE_LD` 4.0 per 10 yd) to at most `CATCH_DICE_DROP_MAX` (1.5) below `CATCH_DICE_L0` (0.0); a plain depth
slope could not make that shape. Tight-window completion at the roll (separation read at the arrival): 53 / 56 / 51 / 28
/ 19 / 31% at 0-5 ... 30+ (NFL 54 / 54 / 49 / 23 / 27 / 17; the deep bands are 45-107 throws). The pick odds start lower
and grow faster with depth (`CATCH_DICE_I0` 0.035, `_IA` 0.7): interceptions by depth 0.3 / 1.8 / 2.7 / 3.1 / 1.9 / 4.4 /
7.3% (NFL 0.7 / 1.0 / 1.9 / 3.2 / 4.3 / 5.7 / 7.9), 2.17% overall (2.35); completion 59.2 -> 61.6% (64.7). Open: 30+ air
yards still caught 48% (29%) -- open throws, the deep-shot call (next). Tiers with it on: receiver 60 / 80 / 99 caught
52 / 69 / 79%, picked 2.9 / 1.9 / 0.7%; corner 60 / 80 / 99 (all) thrown at 45 / 37 / 33%, caught on 72 / 69 / 59%, 11.9 /
9.4 / 7.0 yards per target, his picks 2 / 2 / 9 -- passers throw away from a good corner. His MIND alone: 11.2 / 9.4 / 8.3
yards per target, picked 0.7 / 1.4 / 2.4%. ⚠️ The earlier finding that a corner's mind reached nothing was the TOOL:
`tiers.py` set his profile while the harness's coverage entry for the receiver he covers (`defense['coverage']`) is laid
over it by the field; it now sets both.
**Done (2026-10-15) -- the deep shot is his call** (`initiative.DEEP_SHOT`, `_deepShot`, ON). Lowering the window only
changed when he throws (sacks 6.8 -> 4.5%, Y/A up) and left deep throws at 3.4-4.0 yd of separation at the release (NFL
1.7-2.4). Now, each read, a receiver whose catch point is `DEEP_SHOT_AIR` (20)+ yards downfield, one on one -- his man
within `DEEP_SHOT_SEP` (3.5) and trailing or level, nobody over the top -- gets ONE roll per play (a roll every read is a
hazard rate) with odds `DEEP_SHOT_ODDS` (0.5) x e^(`DEEP_SHOT_BOLD_K` (10) x (boldness - 0.5)), boldness = 0.5 flair + 0.3
(1 - discipline) + 0.2 arm. Throws at 15-20 / 20-30 / 30+ air: 9.1 / 7.2 / 3.9% (NFL 8.2 / 7.1 / 4.5; was 9.0 / 4.6 / 2.8).
Archetypes (body at 80): gunslinger aDOT 9.5, throwaways 2.0%, Y/A 9.4; game manager aDOT 7.7, throwaways 8.2%, Y/A 7.9;
field general aDOT 7.7, comp 63.7%, sacks 4.0%, INT 1.6%; cool head scrambles 1.4%, sacks 7.3%. The gunslinger's picks do
not rise (2.0%) -- and the NFL's do not either: a passer's INT rate has no measurable true spread (`player_spread.py`).
⚠️ League Y/A is high (8.9, NFL 7.1): deep catches still gain 10-16 yd after the catch (NFL 4-7), the 0-5 air share is
low (21.9 vs 27.1%) and 10-15 high (15.3 vs 12.3) -- fitting items, older than the shot.

**Agreed order after it:** (2) the deep-shot call -- boldness (creativity, xFactor, low discipline) and arm decide
whether he throws into coverage, so the gunslinger has his big plays and his picks, and discipline means risk rather than
waiting; (3) the corners' minds (instinct: the break, vision: the ball, discipline: the fakes); (4) the passer leaning
to his best receiver. Each step re-runs `tiers.py` (players and archetypes) and `scorecard.py`.
**Then, the arsenal** (owner, 2026-10-14, the original plan: *"give each player special high skill moves based on their
skill level. like spin moves, extra jukes, stiff arms, one armed catches, diving catches, hurdling defenders, etc, and
the higher skilled a player is, the more special moves they have in their arsenal, and willingness to use one was based
off mental attributes"*) -- built so far: jukes (the carry skill's), diving catches (`DIVING_CATCH`, willingness by
flair and nerve), one-handed catches as a reach cost (`oneHandExtraDrop`); the stiff arm, spin and hurdle are not in the
physical model, and nothing yet gates a move on the player's level.
**Open from the fitting:** the kicking game (broken since `a2d5afc0`, deferred), sacks 7.5% (6.4), scrambles 2.7% (4.6),
completion at 0-5 air 61% (73), RB tier top end (99: 8.7 ypc), `test_pocket` 2.94 s vs 3.0 and
`testNoBlockHoldsForever` (passer dice), `test_catch_model` failing since before this stage.

### Route running as a skill: separation (2026-10-14; owner: *"ok lets work on route running"*)

The route's shape is already the NFL's (release, pace, break depths and angles, the cut), and the route-running rating
moves the release and the pace by the NFL's own spread. What was left is the thing a route runner is said to do: beat
the man covering him. **Measured, it is not a receiver trait.** NFL 2023 man-coverage targets (BDB 2026,
`bdb2026_man_separation.py`, now keeping the receiver's and the defender's ids; 4,012 targets), separation less its
route-and-press mean, split in halves of each player's targets: among wide receivers (100+ with 10+ targets) the true
spread between receivers is 0.18 yd at 1.5 s and 0.05 yd at the throw, against a play-to-play sd of 1.9 / 2.5 (split-half
r 0.10 / 0.01). The defender repeats more -- 0.42 / 0.41 yd (r 0.29 / 0.19) -- which is coverage, already a skill.
The sim agrees: 616 man-covered wide receiver targets, separation against the receiver's route skill 0.00 / -0.05 /
+0.03 yd per sd at 1.5 s / 2.0 s / the throw. Levels: median 2.72 / 2.02 / 2.01 (NFL 2.25 / 1.76 / 1.95); the sim's
spread is narrower (sd 1.4-1.5 against 1.9-2.4: the NFL has more wide-open targets) -- a fitting item, not a skill.
Nothing built.

### Run blocking as dice, fitted (2026-10-14; owner: *"yes"*, run blocking and run defense next; `RUN_DICE` on)

NFL 2017 handoffs (BDB 2019, `bdb2019_run_states`, 4,029 runs): ypc 4.12, stuffed 20.7%, 20+ 2.3%, yards p25 / p50 /
p75 / p90 1 / 3 / 6 / 10; first contact (a defender within a yard) 1.3 s after the handoff, 0.1 yd past the line. The
physics line was already close on outcomes (ypc 4.84, stuffed 17.7%, 20+ 2.8%) but not on structure (`bdb2019_block_side`:
an engaged pair near the runner at the line 41% of runs, NFL 82%). Built (`_diceRunForm` / `_diceRunMove` /
`_diceRunRelease`): once a run block has its man the pair leaves the physics; each of the defender's reactions rolls off
the pass rush's measures (`escapeDrive` over every blocker's `blockHold`) whether he gets off -- the chance growing as the
carrier closes on him (`RUN_DICE_SHED` + `RUN_DICE_REACH` x nearness over `RUN_DICE_REACH_YARDS`) -- and how the pair
moves along the line the set left between them (`RUN_DICE_DRIVE_YPS`, the blocker's edge `RUN_DICE_EDGE`). A named
defender comes off toward the ball. Found on the way, each measured: (1) a blocked man kept locked to his blocker after
the ball went by left nobody chasing from behind -- 20+ yard runs 4.8%; past the pair he now turns to chase;
(2) set down at his blocker's shoulder when he got off, he jumped most of a yard into the runner's lane in one step and
first contact came early; he now comes off from where he stands, moving (`RUN_DICE_OFF_SPEED`); (3) sliding blocked pairs
toward the ball (a "fight across the face") cut the median and left the tail alone, so it is not in. Fitted (3,000
carries): ypc 4.28, stuffed 18.0%, 20+ 2.2%, p25 / p50 / p75 / p90 0.7 / 2.9 / 5.9 / 10.3; first contact 1.1 s, 0.7 yd
behind the line; block side 55% / 31% / 14% (NFL 44 / 39 / 17), the pair's defender on him within a second 68% / 39% (NFL
72 / 41). Run plays 78 -> 62 ms. Passing unchanged.

### Pass rush and protection as dice, fitted (2026-10-14; owner: *"lets move on to pass rush and blocking"*; `LINE_DICE` on)

NFL 2021 (BDB 2023, `bdb_protection.py`, 8,533 dropbacks) against the sim (`sim_protection.py`): pressured (a rusher
within 2 yd) 32%, sacks 6%, scrambles 5%, pressure at a median 2.7 s, 19% of pressures a sack, dropbacks a median 2.8 s;
an edge rusher gets past his blocker 30% (median 2.2 s), inside 20% (2.5 s); pressure from in front 54%, the side 41%,
behind 5%. The physics line: pressured 38%, sacks 6%, 19% from BEHIND. Built on the dice line: (1) the named blockers (a
back, a tight end) roll with their own ratings (`DICE_NAMED_BLOCKERS`); (2) a NAMED rusher chooses each rep -- speed if he
is the quicker, power if not -- the blocker setting to a move he keeps seeing (`DICE_SET_PER_REP` per rep), and once
stopped `DICE_COUNTER_AFTER` times the counter is likelier (`DICE_COUNTER_ODDS`) and worth more (`DICE_MOVES`); (3) how he
wins is where he gets free -- round the outside on speed, the inside on a counter, through him on power -- at his man's
shoulder a step past him (`DICE_SHOULDER`, `DICE_PAST`); (4) a rep is won late: the chance ramps in over `DICE_RAMP` s of
the block; (5) a screen's set is left to its choreography. Fitted (`DICE_BEAT` 0.08, `DICE_PUSH_YPS` 0.8, `DICE_RAMP` 1.5,
400-dropback sweeps): pressured 30%, sacks 6%, 21% of pressures a sack, dropbacks 2.8 s, pressure at 2.4 s. Full plays
(2,000): sacks 5.8 -> 5.5%, throwaways 4.8 -> 3.2% (NFL ~3.5), and cheaper (dropback 103 -> 96 ms). Open: pressure a
little early; "got past" low (10-13%) because the NFL's edge counts the arc round a tackle as the passer steps up, which
the dice's line to the passer does not run; scrambles (NFL 5%, 9% of pressures) are the passer's, ~1% here.

## Moves are Carry choices (owner, 2026-10-09)

*"let's make moves like jukes and stiff arms Carry choices"*; *"the juke needs to be a quick movement, so its based on
the runners agility, stiff arm is pure strength"*. A move is one more option Carry scores with value, against his best
plain line, taken only past a margin his flair sets (`jukeMargin`); a runner who chooses his moves does not also get the
engine's dice moves (`Carry.choosesMoves` turns `electMove` off for him).

- **The juke** (built): real motion, not a perception trick -- a lean toward the fake for one of the defender's
  reactions (as the runner reads him), as far as his grip turns him at speed (`grip x jab / speed`), then a planted
  cut that carries him sideways the other way at least `JUKE_LATERAL_MIN` (1.5 yd/s, the measurement's definition --
  a reversal of lateral speed, ~20 deg each way at 5 yd/s; a 45 deg rule braked him to 2.4 yd/s), held until he is round
  onto it (`cutback`: re-reading the moment the jab ended, he took the fake side's line and never cut back). Its value has the fooled defender running at the fake course
  for the jab, then owing a reaction.
  ⚠️ **THE CUTBACK IS NOT PLANTED, AND IT IS FORECAST AS IT RUNS** (owner, 2026-10-09: *"fix the cutback speed"*). The
  tracking's juke keeps its speed: lateral speed comes back at **p50 5.9 yd/s2** (p25 5.4, p75 6.6) while speed along
  his line holds at ~5.7 through the reversal and eases to ~4.8 after (`bdb_juke.py`, the move frame by frame). The
  cutback braked for a planted cut AND aimed at the real line -- whose velocity points 30-40 deg off his course, so its
  share along it is below his speed and the rest is braking -- so the lateral came back at ~5 yd/s2 while he slowed
  7.75 -> 6.44, and the man he faked reached him mid-turn in every drill rep. Now he aims only as far round as his top
  speed (or a drill's pace) still covers his speed along his course, so his grip goes sideways. Measured over the
  drills' jukes: lateral back at **5.7 yd/s2**, speed held 7.3-7.8, reversal **1.7-4.7 yd** from the man (NFL p50 3.6).
  The VALUE was wrong the same way: it scored the jab as holding his line, then a planted cut -- the jab really carries
  him ~1.5-2 yd/s the wrong way, which the reversal must cancel first. The jab is now run out on his legs and the real
  line scored from its end, so the window to consider one includes the jab (`jab + reaction + CUT_TURN_SECONDS`).
  ⚠️ **Honestly forecast, the juke is RARE**: 4 in the drills, all a back running across the field (a sweep) faking
  further outside and cutting up, all beating the man. Head-on, his plain cut already clears the defender or meets
  only a dive, and where he weighs a juke it scores 4-7 yd against 19-21 for the plain cut -- the plain cut is too
  good against this defender, which is the open question below, not the move. ⚠️ **The grip limit falls out**: a sideways cut at a sprint must brake first, so
  in a head-on test the juke is chosen at 7-8 yd/s and not at 9 (owner: *"theyd have to be running slow enough to keep
  their grip"*); at a jog a plain sharp cut does the same job. ⚠️ Two first versions: the fake as a mirror of the real
  cut was nearly backward and planting into it stopped him; and valuing the fooled defender as one who only reacts
  later never beat a plain cut. ⚠️ **OPEN -- THE TACKLE SKILL CANNOT BE JUKED.** It does not chase the runner's
  heading: it takes the line that leaves the runner's BEST ANSWER least, which covers both sides, so in the drills the
  defender drifted toward the real cut while the runner jabbed. Real defenders bite because they MIRROR -- shuffle
  their hips with the runner's lateral motion to stay square -- and a juke turns that against them.
- **NFL jukes, measured** (`bdb_juke.py`, BDB 2021 catches, four weeks, 747 jukes = a quick reversal of lateral
  velocity with a defender in front): a median **3.6 yd** from the man (p25 2.1, p75 4.9), at **5.1 yd/s** (p25 4.1,
  p75 6.3) -- moderate speed, the grip limit. **Close quarters are harder** (owner): the man never got within a yard in
  the next second 20% of the time from 0-2 yd, 32% from 2-3, ~45% from 3-6. **Mirroring is real**: a defender in front
  within six yards follows the runner's lateral velocity (across the line between them) with correlation ~0.8, at
  ~70% of it, strongest 0.3-0.6 s later.
- **The Tackle skill reads and commits, like a goalkeeper** (owner, `READ_YARDS` 8, `readCue`): face to face, he is
  READY (closes on where the runner is), and at the MOMENT -- the meeting within his reaction plus a cut's time -- he
  commits to the side the runner's lateral motion shows if it is clear (1 yd/s, scaled by discipline 0.5-1.5x), or to
  his prior (the side of the runner's best line by value) if not, then intercepts the runner's best line on that side;
  a later clear cue can still turn him. A juke is the false cue, sold by the runner's agility (the jab's lateral speed
  is his grip). ⚠️ Mirroring (follow the runner a reaction late) was built first and never engaged -- the closing
  defender was inside three yards by his first decision -- and committing on the first clear cue went at 7.3 yd,
  wrong 3 of 7, against the NFL's 3.8. **NFL commits measured** (`bdb_commit.py`, from a ready state): a median 3.8 yd
  (p25 2.6, p75 5.1), 0.7 s before they meet, wrong side 16% (26% at 2-3 yd). Sim now (`sim_commit.py`): 4.7 yd, 0.7 s
  before -- the timing matches; the wrong-side rate is 3 of 5, too few to read. ⚠️ OPEN: in the juke drill nobody
  needs to juke -- the defender reads right and the runner tears out of the wrap.
- **The breakdown caps his CLOSING, not his getting across** (owner, 2026-10-09: *"start on the defender"*; built).
  Traced in the juke drill, the runner did not cut at him: from nine yards he angled away at ~45 deg, 3.2-3.8 yd/s
  across, while the defender -- broken down to square speed in TOTAL, ~2.5 yd/s -- could not go with him, and was left
  beside and behind. **The tracking** (`bdb_leverage.py`, BDB 2021, four weeks, 17,259 frames of a defender in front
  within 8 yd): his speed ACROSS follows the runner's (p50 0.4 against a runner going across at 0-1 yd/s, 2.2-2.8 at
  3-4, 4.0-4.9 at 5+), while his CLOSING speed holds at 0.5-3 yd/s whatever the runner does, so his total climbs from
  2.8 to 5.8. The breakdown is about not overrunning a cut, which is speed AT the runner, so it now caps only the part
  of his course toward him (`Tackle._capClosing`, `closeCap`), and READY he mirrors -- closing at square speed and going
  across at the runner's lateral speed as he sees it -- rather than aiming at where the runner is.
  ⚠️ **It moved the drills only a little** (tackle drill tackles 3 -> 5 of 18, Oklahoma 10 -> 9, juke 3 -> 1; first
  wraps now come from further in front) because the bigger gaps are elsewhere, measured by every drill's FIRST wrap
  (`wrap_survey`): **no contact at all in 13 of 18 tackle drill reps** (head-on from 5 yd he commits on his prior at
  once, guesses wrong, reads the real cut half a second later, dives from ~2.2 yd and misses); and **once he has a
  hand on him, the first man makes it 52% from the side and 33% from behind, against the NFL's 80% and 82%** -- side
  wraps lost as a level wrestle the runner's balance wins, from behind hands-only grabs torn off. No first wrap in the
  drills comes from in front.
- **The tackler carries his momentum into the hit: a hit along a man's own line is taken braced** (owner, 2026-10-09:
  *"I would expect the defender to carry momentum into the hit. that definitely seems like a miss to not have momentum
  be a factor"*; built, `BRACED_HIT`, `unbracedDv`). The owner's first guess was the pursuit angle -- the defender
  arriving at the wrong angle, unable to drive through -- and **the angle is not it**: measured at the first wrap with
  the velocities from just before it (`sim_approach`), the sim's defenders arrive from where the NFL's do (front / side
  / behind 30 / 40 / 30%, the NFL's 22 / 41 / 37%). What was wrong is what the angle buys, and it ran backwards: the
  sim's first man made it 89 / 33 / 22% where the NFL's makes it **70 / 79 / 85%** (`bdb_contact_break_factors.py`, eight
  weeks, 4,416 first contacts, now with the APPROACH). The NFL's gradients: **running with him** (course within 30 deg)
  88% against 58% meeting him dead head on, and **his own speed into the runner** 59% moving away to 87% at 6+ yd/s --
  while their **closing** speed, the one a symmetric collision turns on, moves it not at all (71-82%). So the asymmetry
  is which man is set for the force. The hit's jolt was the velocity it forced on each man whatever its direction,
  equal and opposite, so a tackler driving in paid exactly what the runner did. Now the part of the hit that SLOWS a
  man along his own line is taken on his base -- if he saw it coming; the tackler always has -- and the rest (a push
  across his line, a shove on from behind) loads his balance. Measured: **side 33 -> 75%** (NFL 79%); front 89% and
  behind 22% unchanged; drills tackle 5 -> 6 of 18, juke 1 -> 4 of 12, Oklahoma 9 -> 10, pursuit 2 of 8.
  ⚠️ **Tried and reverted: the grip's leverage scale** (`TACKLE_QUALITY_FLOOR` 0.68 behind -> `_CEILING` 1.45 in his
  path), which looks like a double count of squareness now that `squareWrap` exists. Held flat at its alongside value
  it moved the WRONG way (front 89 -> 100%, side 75 -> 67%) and left behind unchanged, because from behind it is a leg
  grab and the leg grab does not use that grip.
  ⚠️ **OPEN -- FROM BEHIND, 22% AGAINST 85%.** Most of the sim's from-behind first contacts are a beaten defender
  reaching for an ankle with his hands only, slower than the runner (juke 10: 5.3 against 6.6 yd/s), and torn off in
  ~0.3 s -- arguably right, and the NFL's 85% is mostly a pursuer who caught up (course within 45 deg, 87% of its
  behind contacts, driving in at a median 5.8 yd/s). But a full leg grab from behind loads the runner only ~0.45 of
  what keeps him up, under the 0.85 his meter fills at, so it can never topple him: it waits on the escape dice. A
  runner whose feet are caught while his body runs on should go over in proportion to his own momentum, which the
  anchor does not see. Front: 89% against 70%, all nine from the Oklahoma drill's narrow lane, where the runner has
  nowhere to go -- not yet a like-for-like comparison.
- **The alley drill: tackling in space, head on** (owner, 2026-10-09: *"is there a better drill for the front tackle?
  because other drills just have the runner angling to the side and avoiding head on collisions"*; built,
  `drills.alleyDrill`). The NFL's front contact (`bdb_contact_break_factors.py`, eight weeks, the new "what a contact
  looks like"): a second before it the two are p50 **6.4 yd** apart (p25 4.8, p75 7.9), the carrier at **5.3 yd/s**
  (3.7-6.5) and the defender at **4.5** (3.2-5.9); at contact 3.8 and 3.0; and only a quarter are dead head on (course
  135-180), the rest a man arriving in the runner's path up to 135 deg off. The Oklahoma drill is none of that -- a back
  jogging at 2 yd/s into a man standing still, in a lane he cannot leave. The alley starts both at those speeds, 12 yd
  apart, inside cones 8 or 12 yd apart: room for a move, not for running around him. **Measured: 11 of 12 reps meet
  from in front** (course 108-161 deg), **and the first man makes it 45% against the NFL's 70%** -- so in a real
  head-on meeting the sim's tackler is too WEAK, and the Oklahoma drill's 89% was its setup. ⚠️ One difference left:
  the drill's back holds his pace into contact (5.3 / 6.5) where the NFL's has slowed to 3.8 by then.
- **The combine: the body, timed against the NFL's** (owner, 2026-10-09: *"are there any agility drills we can create
  and have players run through and time to make sure they match what we'd expect an nfl player would perform in the
  same drill?"*; built, `drills.combineDrill`, reference `tools/nfl_reference/combine_reference.py` on the public
  nflverse combine table, 2000 on, local copy in data/datasets). The 40, the 20-yard shuttle (5-10-5) and the 3-cone --
  the only agility drills with standard public times. Ladder drills were left out (they time FOOT placement, and the
  body has no feet) and so was a zigzag (no NFL standard to time it against). A man is placed by PERCENTILE: speed,
  agility and power all at the league's pth (ratings ~61 / 77 / 91 at p10 / 50 / 90, the same at every position) is
  judged against the NFL's time at that percentile for his position.
  **MEASURED -- THE BODY IS SLOW, AND THAT IS A GAME-WIDE FINDING, NOT A DRILL ONE:**

  | | rating 61 (p10) | 77 (p50) | 91 (p90) |
  |---|---|---|---|
  | 40, sim | 7.64 | 5.93 | 4.99 |
  | 40, NFL RB | 4.75 | 4.57 | 4.41 |
  | shuttle, sim (push 0.85) | 6.33 | 5.41 | 4.93 |
  | shuttle, NFL RB | 4.51 | 4.29 | 4.09 |

  Three causes, from the 40 traced: **top speed** -- rating 77 runs 8.04 yd/s where a 4.57 forty peaks near 10
  (`field.SPEED_FLOOR_YPS` 6.0 / `_CEIL_` 10.8 were set in September to widen the league's SPREAD against per-frame
  game speeds -- p10 4.46 / p50 6.72 / p90 9.13 -- which are speeds at any moment, not a man's top; the same file notes a
  carrier at full sprint peaks at a median 9.99); **the start** -- ten yards at ~1.9 s, against the ~1.5-1.6 s the
  combine's ten-yard split usually reads (not in this table); **the sprint reserve fades him inside the 40**, top 8.04 ->
  7.3 by the line, where real sprinters are still at peak at 40 yards. And **every position runs the same time at the
  same rating**: the body has one mapping, and the league's ratings sit at the same percentiles at every position, so
  a median tight end is exactly as fast as a median receiver -- the NFL's medians are 0.25 s apart.
  ⚠️ **OWNER CALL, NOT CHANGED**: the speed scale, launch and sprint reserve set every chase, every pursuit angle and
  every open-field result in the engine, so moving them is a rebalance of the whole game.
  ⚠️ The shuttle is run at the safe push (0.85 of grip), as every drill is; at full push it is 0.3-0.4 s faster and still
  slow. A line is touched with the body `COMBINE_TOUCH_YARDS` (0.5) short of it -- an assumption.
  ⚠️ The 3-cone is built and left out of the Drill Room: rounding a cone at speed needs the curve planned (a course-
  running skill, close to route running), and aimed straight at each turning point he swings wide and circles them.
- **The body now runs the combine** (owner, 2026-10-09: *"lets try to match to the combine"*; *"keep the combine speeds
  and rework the tests"*). Top speed and launch are solved TOGETHER from the forty and its ten-yard split -- the splits
  from the 2026 combine (`combine_official_splits.csv`, array-carpenter/nfl-draft-data, local only): split = 0.06 +
  0.338 x forty, residual 0.026 s -- for a man at the rostered league's p10 / p50 / p90 rating (65 / 80 / 93; the "73-90"
  in `field.py`'s September note is stale) against the NFL's pooled QB/RB/WR/TE forty at that percentile (4.86 / 4.58 /
  4.41). Result: top **9.78 / 10.37 / 10.77 yd/s** (`field.SPEED_FLOOR_YPS` 9.60 -> `_CEIL_` 11.01), launch **12.7 /
  14.3 / 15.5 yd/s^2** (`LAUNCH_FLOOR_YPSS` 12.2 -> `_CEIL_` 16.15), and the sprint reserve **3.0 yd** so a forty does
  not fade. The forty now runs 4.91 / 4.65 / 4.45 against 4.86 / 4.58 / 4.41 (was 7.64 / 5.93 / 4.99). In-game peaks
  (`bdb_top_speed.py`: receivers p50 9.70, corners 9.87) sit ~0.6 below: a game rarely gives a straight sprint long
  enough, and at the slow end they are too low to run their own forty at any launch.
  ⚠️ **The spread is the combine's, and narrower**: p10 to p90 is 1.0 yd/s, where September's scale made it 3.3.
  Tests built on the wide spread were reworked to the real percentiles (`test_field`'s SLOW/MID/FAST are 65/80/93 and
  the spread test pins the combine fit; the standing-defender intercept is level with the runner; time to top speed is
  read off the launch model; the inside run is judged while he presses his hole).
  ⚠️ **OPEN -- MAN COVERAGE CAME APART** (three `ManCoverageIsLeverage` tests): the receiver now reaches an off corner
  ~1.5 s in, before he has flipped his hips; they tangle within a yard, the receiver steers round him outside, the corner
  follows him wide (to 26 yd) and is run past inside -- even and faster-corner reps end ~6 yd apart, where the old
  speeds held a 1-2 yd hip pocket. `CoverMan`'s backpedal-and-flip timing belongs to the old speeds; that is a coverage
  skill to build, not a test to relax.
  ⚠️ **OPEN -- GRIP**: the shuttle still runs 0.2-0.3 s slow at full effort, and grip x1.3 (8.5-12.4 yd/s^2) matches it
  -- but today's 6.5-9.5 was fitted to the hardest braking and turning in game tracking (~9 yd/s^2 at the top 0.1%,
  `bdb_envelope.py`). The two measurements disagree; possible causes are tracking smoothing at 10 Hz, games rarely
  asking for a true maximum stop, or the shuttle's touch assumption. More grip only partly restores coverage (an even
  rep 6.0 -> 3.7 yd at x1.4), so the two are not one fix.
- **From behind, measured on the NFL's own count** (owner, 2026-10-09: *"from behind needs work obviously, but I feel
  like we're close elsewhere"*). The NFL (`bdb_contact_break_factors.py`, eight weeks): from behind the first man makes
  it 80% when the runner is under 3 yd/s and 86-87% at any speed above, and the runner is down a median **0.6 s**
  after contact at every speed (0.8 from the front or side) -- a man reached from behind goes down fast almost
  regardless of speed, so it is not mainly a speed-driven topple. The sim's 22-27% from behind was two artifacts of the
  comparison and one inconsistency in the model: (1) the survey took the first WRAP, at arm's length (1.0-1.4 yd), where
  the NFL counts the first defender whose centre comes within a yard -- bodies touching; (2) it scored a push out of
  bounds as a miss, where the NFL credits the defender named on "pushed ob"; (3) a hands-only grab (`legShare`: an arm)
  SNAPPED him to body contact, so he was dragged chest to the runner's back while counted as an arm. Now a hands-only
  grab holds at the distance his hand got him (`GRAB_AT_REACH`) and closes when his body arrives. Measured on the NFL's
  count (`sim_contact1yd`): **from behind 5 of 7 made (71%; NFL 85%)**, side 62% (79%), front 84% (70%), small samples.
  The ankle reach itself -- a beaten defender's hand torn off as the runner goes by -- is unchanged and not something
  the tracking can see (it never brings the centres within a yard).
- **Getting a hand on him: a lone defender, measured; the runner sets him up; the defender does not guess** (owner,
  2026-10-09). The NFL's lone defender (nobody else within 12 yd, `bdb_one_on_one.py`) gets within a yard of the
  runner 63-70% from 5 yd, 42-62% from 8, 11-58% from 12 (n 9-43 a cell). The tackle drill now has a SIDELINE where the
  NFL's lone defender has one: 12 yd away on the runner's escape side, the NFL's median (`TACKLE_SIDELINE_YARDS`); in
  open grass the runner had turned away twice as sharply as the NFL's (~40 deg against 21-27), and with it his
  sideways speed matches (2.0-2.4 against 1.9-2.6 yd/s). The defender now starts FACING the runner (he took his
  velocity's direction, up to ~105 deg away).
  **The runner sets the man up** (`SETUP_ENABLED`, `Carry._setUp`): with a live defender within 14 yd in front of him he
  holds the speed at which a 45-deg cut is still his on his own grip (the planted-cut rule) and opens up once the man
  is behind him. The tracking says the defender causes it (`bdb_runner_setup.py`): at 4.5-6 yd/s an NFL runner gains
  1.9 yd/s over the next second in open field and 0.4-0.9 with a lone defender in front; with a man 2-14 yd in front
  he holds a median 5.1-5.8. The drill's runner now holds 4.2-5.1 half a second in (it launched to 7.3-8.7).
  **The defender does not commit without a cue** (`GUESS_WITHOUT_CUE` False): with no lateral motion to read he had
  committed to the runner's best line by the runner's own value, and a reading runner took the other side -- head on at
  five yards he guessed, the back went the other way, and he dived from 2.3 yd. A keeper commits on the shooter's cue.
  ⚠️ **Neither moves the counts measurably, and the counts cannot judge it**: reached 6 -> 8 of 18 (NFL ~57% would give
  10); Oklahoma 12 -> 9 of 12 (closer to the NFL's 70% head on), juke drill 4 -> 2, alley 6 -> 5. With six reps a
  distance, a defender who truly reached the runner 57% of the time comes up with 7 or fewer of 18 about one time in
  eight, so the drill cannot tell a weak tackler from a normal one. The trace still shows the remaining failure: he
  reads the runner's cut and goes the right way, but late, and gets only a hand at arm's length that is torn off.
- **Widened, the defender gets there as often as the NFL's** (owner, 2026-10-09: *"ok try widening the tackle drill"*;
  `drills.tackleSampleRep`, not shown in the Drill Room). 180 reps drawn across the ranges the NFL's lone-defender
  approaches span -- distance within a yard of 5 / 8 / 12, angle 0-55 deg, the runner at 4-7 yd/s, the defender moving
  at 2-5, the sideline 7.6-16.7 yd away on the escape side, both men's ratings 65-93 -- each with its own dice. Reached
  (within a yard, or tackled): **5 yd 68% (95% 56-79) against the NFL's 67% (57-75); 8 yd 58% (46-70) against 54%
  (42-66); 12 yd 45% (33-58) against 42% (29-56)**. The 18 fixed reps were simply unrepresentative.
  ⚠️ One lead, not a finding: by angle (all distances pooled) the sim's defender gets there 77% head on and 43% at 35-55
  deg, where the NFL's runs ~44% head on and ~58-61% at 30-45 -- the other way, but the NFL's head-on cells hold only 34
  approaches between them.
- **Make rates on the widened sample, and two fixes** (owner, 2026-10-09: *"could this just be defects in how the drills
  work? its all 1 on 1, but the rates youre looking at are probably with a full defense"*). The NFL's first man is NOT
  helped by the defense around him: split by the nearest OTHER defender at the moment of contact (decided before the
  outcome, unlike `bdb_contact_break_solo.py`'s split) he makes it 75% with help within 3 yd and **84% with nobody within
  8** -- isolated, ~82% (front ~71, side ~82, behind ~88; by course 0-30 deg 92%, 30-60 81, 60-90 70, 90-120 59,
  120-150 52, 150-180 56). On the sample's first body contacts (360 reps, `make_sample`) the sim made 62%. Traced:
  (1) **defenders arrived already slipping** -- the movement step let braking and turning each use the full grip once
  the combine's launch exceeded it, so a man reversing through his read reached 1.2-1.3 of his safe share (fixed:
  braking and turning share one grip, the launch only adds speed; 62 -> 67%); (2) **a tackler whose feet went let go**,
  so a clean side wrap was a balance coin flip -- now he HANGS ON (`HANG_ON`, `hangForce`: the weight of what of him is
  on the carrier, which only the carrier holds up), and the runner gets out only by tearing free of the arms (67 ->
  **79%**, NFL isolated 82%; side 80% against 82). ⚠️ A release when the runner got under the tackler was tried (the
  owner's low man) and undid it: the pad-level draw puts the runner lower in ~78% of body wraps. The owner chose to
  let leverage work through the loads instead -- the low runner gets out MORE OFTEN (`testTheLowRunnerGetsOutMoreOften`).
  ⚠️ **OPEN**: head on now runs high (90-100% at 90-150 deg against the NFL's 52-59) and the angled wrap low (62% at
  30-60 deg against 81); the sample has no contacts at 0-30 deg or from behind (that is the pursuit drill). The
  pad-level draw (`PAD_DROP_MAX`, `PAD_SPREAD`) has no tracking behind it and makes the runner lower most of the time.
- **Getting low costs the runner speed too** (owner, 2026-10-09: *"look at the pad level draw"*; `PAD_SYMMETRIC`). The
  tackler's drop was his technique x the share of his top speed he is NOT using, the carrier's his power at any speed --
  a back at 7 yd/s sank his hips like a standing one. Both now pay the speed cost. Body wraps: runner lower 74 / tackler
  lower 49 -> 54 / 64; made 79% -> 82% (NFL isolated 82%). The low man still decides a lot (80% made with the runner
  lower, 98% with the tackler lower). Head on stays too strong (94% at 90-120 deg against 59) -- not a pad-level effect.
- **Running a man down, he arrives at a speed he can turn onto him with** (owner, 2026-10-09: *"the defender completely
  overshoots the runner, gets in front of them and never touches them"*; `Tackle._capArrival`, `PURSUIT_ARRIVES`). From
  behind a back on a 5.5 yd/s pace the chaser came up at 9.6 aimed at the soonest point his body could meet the man's
  course -- ahead of him at that speed -- drew level 1.2 yd off, could not turn in, and ran on past. When the runner is
  not coming at him he now holds to the runner's speed plus what his grip sheds over the gap left before body contact
  (the stop-on-a-spot braking law, relative to the runner). The NFL's pursuers are 0.3 yd/s faster than the runner a
  second before contact from behind, 0.9 at it. Pursuit drill 2 -> 4 of 8. ⚠️ The pursuit drill's paces (5.5 / 6.5)
  predate the combine speeds: the chaser now tops out near 10, so it pits a sprinter against a jogger.
- **Head on, a hand is not a body** (owner, 2026-10-09: *"look at why head-on tackles are too strong"*;
  `HANDS_FIRST_ANY_ANGLE`, `BODY_ON_YARDS`, `bodyBeatsTheHands`). How an NFL contact goes, isolated, in the half second
  after first contact (`bdb_contact_break_factors.py`, HOW A CONTACT GOES): head-on (course 90-180) broken contacts keep
  the defender within a yard a median **0.1 s** and **52% are only a brush**, the runner SPEEDING UP past him (3.0 ->
  3.4 yd/s); made ones keep him there 0.4 s. The sim wrapped 68 of 70 head-on contacts and held 96%: any hand that
  reached him from in front or the side was a full wrap on the spot, snapped from arm's length to body contact. Three
  changes, each argued before measuring: (1) the from-behind rule -- keep closing while the body can get there, else a
  hands-only grab (`ARM_ONLY_TACKLE`, held at arm's length) the runner tears out of -- applies at every angle; (2) his
  body is "on the man" at the distance a wrap holds him (`TACKLE_CONTACT_YARDS`, 0.9), not shoulder to shoulder (0.7) --
  with (1) alone, side tackles fell to 54% because men passing 0.8 off counted as hands only; (3) he waits for his body
  only while it beats the man out of his hands' reach -- "can his body ever get there" said yes to a runner going past
  (turn and chase him down two seconds later), so an alley safety with his hands in reach at 1.1 yd chased instead of
  grabbing. Widened sample (first body contacts, made / NFL isolated): 30-60 deg 62 -> 93% (81), 60-90 71 -> 79% (70),
  90-120 94 -> 86% (59), 120-150 100 -> 70% (52), side 78 -> 83% (82), all 81 -> 82%. The alley drill went 85% -> 54%
  made -- the NFL's head-on rate -- as hands-only grabs at the runner's side are torn off; hands-only grabs in the
  sample hold 11% (n 53).
  ⚠️ **OPEN, the runner does not know it yet.** Carry's value still reads any hand in reach as the end of a line, so he
  never chooses the slip. Teaching it (`value.lineValue` with each defender's body reach: body = the tackle, hands = a
  chance at `0.25 / 1.25`, the dive's ratio form) was built and BACKED OUT: runners planned lines the forecast said a
  body could not reach and were wrapped on them -- body contacts 138 -> 184, head on back to ~91%. His forecast of the
  defender (`forecast.reachTime` along the line) underrates the defender this skill now is; that is the next piece
  before the sidestep can be a choice.
- **The runner's forecast of the defender, made honest** (owner, 2026-10-09: *"yes go with that"*; `football_skills`
  `SETUP_IN_PLAN`, `REACTION_BY_PHASE`, `CARRY_KNOWS_HANDS`; `value` `HANDS_ODDS`, `HANDS_MISS_*`). Traced on the reps
  the hands-knowledge build lost, three errors, each a planning/execution mismatch: (1) **he planned at his launch and
  ran at his set-up speed** -- scored every line accelerating to 6.4 yd/s, then held 4.7 because a man was in front of
  him, so he expected to be past a defender a beat before he was; he now plans at the speed he will run; (2) **a new
  line was charged the defender's whole reaction**, where the engine's man answers at his next look (`sinceDecision >=
  reaction`): half a reaction on average, `(r - seen)^2 / 2r` for a line taken `seen` ago; (3) **a torn-off hand was
  scored like a missed dive**, the man gone for good, where the engine's regathers from in front in 0.35 s and comes
  again. Widened sample, the runner's side (360 reps, tackled / mean yards): neither 46% / 24.6; set-up speed alone
  **35% / 28.2** (paired: 82 reps saved, 43 lost, p < 0.001); all four 38% / 26.9 (against set-up alone 41 lost / 30
  saved, p ~0.2: neutral). First-contact make rates, all four: 90-120 deg 75% (NFL 59), 120-150 80% (52), 150-180 73%
  (56), all 76% (79).
  ⚠️ **OPEN, where this paused.** The hands knowledge does not yet produce a measurable sidestep -- it is neutral, kept
  because each piece is argued. The alley drill went back to 35 of 41 made (it was 22 with the engine change alone):
  the runner now avoids the man rather than slipping him at arm's length, so the alley's head-on brush is gone again.
  The tackle drill: runner escapes 35 of 41 (29 before). Remaining suspects: the forecast's defender is the best
  interceptor he COULD be at full speed, while the real one breaks down to the speed he can cut at (`_capClosing`);
  and only a body counts after a torn-off hand (a second hand is not scored).
- **Why the runner never slipped a head-on man, and the defender who could not follow a cut** (owner, 2026-10-10).
  At the runner's reads 0.4-1.2 s before head-on contact, 0 of his 17 lines slipped the defender in almost every rep:
  the forecast's defender is the best he COULD be. Forced onto a line 30 / 45 / 60 deg away 0.6-1.1 s out, the runner
  was tackled 36% / 16% / 15% against 76% on his own line -- the real defender could not follow. The NFL says he
  should (`bdb_headon_cut.py`, BDB 2021 weeks 1-8, 521 lone head-on approaches in that window): he still gets within a
  yard 74% when the runner holds his line, 66% on a 15-30 deg cut away, 53% on 30-45 (45+: 9 cases); and runners
  rarely cut that hard there (5% turn 30+). So the pessimistic forecast was hiding a weak defender, and teaching the
  runner to cut first would have made head-on tackles far too weak. Traced: committed, the defender aimed at the
  soonest point on the runner's line FLAT OUT -- forward, toward the man -- and his breakdown then held that heading to
  2.9 yd/s against the 7.8 the point needed. He now picks it at the speed he will run (`COMMIT_AT_CAP`,
  `Tackle._interceptAtCap`). Forced cuts reached within a yard: 30 deg ~25% -> 61%, 45 deg <25% -> 36% (still weak).
  First contacts made: 90-120 deg 75 -> 84% (n 19), 120-150 80 -> 73%, 150-180 73 -> 60% (NFL 59 / 52 / 56); from
  the side 77 -> 70% (NFL 82); all 76 -> 69% (79). Runner tackled per rep unchanged (38 -> 39%).
  ⚠️ **OPEN**: side tackles dropped -- committed wider, he arrives beside a runner who did not cut instead of square;
  45 deg cuts still beat him too often.
- **He aims at the runner as the runner can run** (2026-10-10, side tackles; `AIM_AT_RUNNER_LAUNCH`, `runnerAlong`).
  The side drop was mostly near-misses becoming contacts (side tackles made went UP, 36 -> 38; 8 of the 11 missed
  side contacts were clean misses before), but traced it showed a real flaw: the committed cut-off and the last-yards
  intercept forecast the runner on his CURRENT velocity, and a runner holding set-up speed opens up the moment the man
  is beside him (4.6 -> 6.0 yd/s across the meeting), so the body never arrived and a hand on the ankle from behind was
  torn off. Both now aim along the runner's line on his own legs (`value.path`). First contacts made: side 70 -> 77%
  (NFL 82), all 69 -> 78% (79); forced cuts reached within a yard 30 deg 61 -> 64% (NFL 53-66), 45 deg 36 -> 44% (53).
  Head on rose again (90-120 / 120-150 / 150-180: 85 / 75 / 80% against 59 / 52 / 56): the defender now answers a
  runner well, and what is missing is the runner's own move -- next, teaching him the cut.
- **The first piece of experience: a runner reads the man coming at him breaking down** (owner, 2026-10-10, choosing
  it over a learned margin; `ANTICIPATE_BREAKDOWN`, `anticipation`, `value.approachReach`). Forced 45 deg cuts showed
  the forecast's defender on the cut line with a median 0.46-0.75 s to spare where the real one got there 44% of the
  time: not reaction timing (half a reaction cannot close half a second) but the defender's behaviour -- he comes at a
  man face to face at his breakdown (`_capClosing`) and goes for the body only inside `TACKLE_CLOSE_YARDS`. The runner
  now reads a face-to-face defender within `READ_YARDS + 2` that way, as much of it as his VISION gives (none at 60, the
  plain forecast; all at 100). Runner tackled per rep 41% -> 36%, mean yards 26.1 -> 27.9. How often he cuts barely
  moved (turns in the 0.6-1.1 s window, toward / held / 15-30 / 30-45 away: 28/48/16/8% -> 30/47/17/7%; NFL
  48/37/10/3%) -- it made his choices better, not more frequent.
  ⚠️ **OPEN, AND IT REFRAMES THE HEAD-ON WORK: the head-on defender reaches the runner far less often than the NFL's.**
  Measured on the same window as `bdb_headon_cut.py` (`sim_headon_cut` in the scratch tools), the defender gets within
  a yard 25-49% of the time against the NFL's 66-76% at every turn class, and the runner is tackled 36-44% per approach
  where the NFL's that-defender-made-it is ~50% (a floor: teammates take some). So the per-contact make rate that read
  "head-on too strong" was selection: the sim's head-on defender reaches too rarely and holds too well when he does.
  Anticipation widens the reach gap a little, since it is the runner avoiding him.
- **The NFL replay scorecard** (owner, 2026-10-11: *"we're trying to measure something against an incomplete system ...
  maybe we just need to create more situations to measure"*; `drills.replayRep`, `tools/viewer/replay_scorecard.py`,
  `bdb_headon_cut.py --states`). Step back first: chasing the per-contact make rate was steering by a number that
  moves with WHICH contacts happen, and the invented drill starts were not the NFL's (a sample defender could begin a
  rep running sideways, its runners came faster and from further off). Patching the Tackle skill's modes one at a time
  (two experiments, A: hold the read once started, B: aim at the meeting point when it is near) moved reach 35 -> 38%
  and both were reverted. Now each NFL head-on approach (480, BDB 2021 weeks 1-8, lone defender coming at the carrier,
  meeting 0.6-1.1 s off) is REPLAYED: the runner and defender start where they were, moving and facing as they were,
  every rating league-average, and the sim plays it out. Baseline (`e670220`): reached within a yard NFL 75% / sim 47%;
  tackled NFL 50% (a floor -- teammates take some) / sim 39%; made once reached 63% / 82%; the runner held his line
  37% / 16% and cut 15+ away 13% / 30%. Case by case the sim barely separates the situations (reached where the NFL
  defender did 48%, where he did not 43%). 69 of 480 replays end in a touchdown: with one defender, nobody is behind him.
  ⚠️ The states are NFL data, under `data/datasets/derived/` (git-excluded), never committed.
- **More situations on the scorecard** (owner, 2026-10-11: *"add more situations to the scorecard first"*, 1-on-1
  slices first, then several defenders). `bdb_approach_states.py` adds lone defenders from the SIDE (1,132) and from
  BEHIND (564); `bdb_group_states.py` the moments with two or more defenders near the carrier (1,800), every defender
  within 10 yd replayed with the Tackle skill and no blockers (`drills.replayGroup`). Defender within a yard, NFL /
  sim: head on 75 / 47%, side 77 / 52%, behind 87 / 68%; the sim's runner steps out of bounds in 31% of side and 28% of
  behind replays. GROUP: a defender within a yard 85 / 91%, ended in a tackle 77 / 78% (2 defenders 67 / 62, 3: 76 / 79,
  4+: 83 / 86), out of bounds 20 / 14%, touchdown 4 / 4%, yards after p50 2.7 / 2.4. ⚠️ **So with the defense around
  him, the sim matches; one on one it does not.** A "lone" NFL defender still has teammates 5+ yd off hemming the runner
  in, and the 1-on-1 replay removes them -- the next version replays the lone moments WITH every defender on the field.
- **...and with every defender on the field, the reach gap is gone** (owner, 2026-10-11; `replayRep(everyone=True)`,
  `--everyone`, sampled `--every 4`, 544 moments; BDB 2021 tracks no defensive linemen, so 6-9 others). Defender within a
  yard, NFL / 1-on-1 / everyone: head on 78 / 50 / 75%, side 76 / 50 / 75%, behind 85 / 67 / 82%. Tackled by anyone 88 /
  41 / 94%, 66 / 34 / 72%, 66 / 43 / 69%. Yards after p50 5.6 / 21.5 / 5.1, 5.4 / 6.1 / 3.9, 3.6 / 3.4 / 2.5. ⚠️ **The
  two days of "the head-on defender reaches too rarely" were the missing teammates**, not the Tackle skill. Still off with
  everyone there: head-on made once reached 82% against 65%, the yards after a little short everywhere, and how the
  runner turns. ⚠️ A replay with everyone costs ~8 s against ~1 s alone -- the skills' forecasts are a search per
  decision in plain Python, and that has to come down before these skills can run whole games.
- **Simplifying, judged by the scorecard** (owner, 2026-10-11: *"is it possible what we have is overkill and can be
  simplified?"*). The rule: remove or simplify one piece, re-run the scorecard; if it gets no worse, the simpler version
  stays. First the cost. Profiled with every defender on the field, ~95% of a replay was the Tackle skill's look-ahead
  and nearly all of that `forecast.reachTime`; two exact speed-ups (`forecast.canReachBy`'s quick no, and a lighter
  look-ahead) took a replay from 7.25 to 2.0 s with identical results (`7cdbd98`). Then **the look-ahead itself is
  GONE**: out in space a defender goes to the soonest point his body meets the carrier running his line as he can.
  Sampled scorecard, every defender on the field, look-ahead / none / NFL: within a yard head on 75 / 69 / 78, side 75 /
  79 / 76, behind 82 / 84 / 85; tackled by anyone 94 / 93 / 88, 72 / 70 / 66, 69 / 67 / 66; yards after p50 5.1 / 5.9 /
  5.6, 3.9 / 4.3 / 5.4, 2.5 / 2.8 / 3.6; group unchanged. Drills: alley identical; tackle drill defender 16 -> 20 of 41;
  chase drill 16 -> 9 out of bounds, 9 -> 13 missed. The whole sampled scorecard (~1,000 replays) now runs in 93 s.
- **Run plays on the scorecard** (owner, 2026-10-11: *"add the run-play situations first"*, before simplifying the
  contact model, which also decides runs at the line; `bdb2019_run_states.py`, `drills.replayRun`, `--kinds
  run_handoff,run_open`). BDB 2019 (2017 weeks 1-6, every player tracked): 4,029 designed runs from the HANDOFF and
  999 moments 2+ yd PAST THE LINE with a defender closing, every player in (the quarterback out), the offense blocking
  with the GENERIC `ReturnBlock` -- the play's assignments are not in the data. Sampled every 4: from the handoff ypc NFL
  4.49 / sim 1.05, median 3.0 / 0.1, stuffed 19 / 49%, 10+ yd 11 / 4%, first contact 1.3 / 1.0 s after the handoff at
  +0.2 / -1.0 yd past the line; past the line, that defender within a yard 81 / 91%, tackled 86 / 96%, yards after p50
  2.9 / 2.3. ⚠️ **Blocking is the gap, not the contact model** (owner: *"we havent revisited the blocking skill yet"*):
  a kick-return block knows no play, gap or man, and blocking has not been rebuilt as a skill the way carrying and
  tackling were. Until it is, these blocks measure blocking first, and they are its test.
- **The yards after contact: a held runner topples, he does not drop** (owner, 2026-10-11). The contact-model
  ablation (`--set`, sixteen layers switched off one at a time on the catch blocks): six layers matter and each pulls
  toward the NFL (the balance tackle itself, fall takes time, grab from behind, hands first, leg tackle, the chaser
  closing for the body); eight do almost nothing there (braced hit, hang on, pad levels and their speed cost, dive reach
  share, missed-lunge stretch, two pile rules) -- kept, to re-check on runs once blocking exists (owner). The open-field
  gap was the yards after the moment, and split it was all AFTER first contact (before it the sim matches the NFL), with
  nearly every sim play ending exactly 0.6 s after contact: the hit's speed loss matched the NFL for 0.3 s, then nine
  falls in ten began within ~0.1 s of the wrap. Two changes, both physics: a held slip is a stumble, not a fall, as for
  everyone (`HELD_SLIP_IS_FALL` removed); and a held runner TOPPLES (`HELD_TOPPLE`, `Actor._toppleBalance`) -- the pull
  past his tipping pull drives his body over his feet at the excess force over his mass, and he goes once it is past the
  edge of his base, instead of the untouched meter's straight-line fill extrapolated to two or three times its limit.
  Wrap to down p50 ~0.55 -> 0.87 s; still going a second after contact 14% -> 23-29% (NFL 37-48); scorecard against the
  old baseline: side tackled 70 -> 64% (NFL 66), side yards 4.3 -> 4.7 (5.4), behind yards 2.8 -> 3.4 (3.6), group yards
  2.6 -> 2.9 (2.9); behind / group tackled now 61 / 71% (NFL 66 / 76) and head-on yards 6.4 (5.6). ⚠️ Open: the SIDE hit
  takes too much speed (4.7 against 5.4 yd/s 0.3 s after contact).
- **A man in front stops a runner speeding up; it does not slow him** (owner, 2026-10-11; `SETUP_HOLDS`,
  `bdb_setup_pressure.py`). On side moments the sim runner reached first contact at 5.1 yd/s against the NFL's 5.6: the
  set-up cap bound in 57% of side replays and braked him 6.4 -> 4.9. The NFL's runners with a man in front hold their
  speed at every speed (change over 0.5 s +0.01 / +0.06 / +0.03 at 4.5-6 / 6-7.5 / 7.5+ yd/s; a pursuer closing as well
  costs ~0.2), so the cap is now the higher of his cut speed and the speed he has. Side speed at contact 5.1 -> 6.0 (NFL
  5.6), +0.3 s 4.7 -> 5.4 (5.2). But the yards after contact did NOT move (side 1.4 against 2.6): side-on, a held runner
  still goes down too soon (23% still going a second after contact, NFL 45%). And faster runners escape more: tackled
  side 64 -> 59%, behind 62 -> 58%, group 72 -> 70% (NFL 66 / 66 / 76). Kept (owner) -- the behaviour is the NFL's, and
  keeping a wrong one because it offsets another error is how the cancelling errors came about.
- **A hit reaches the runner over the contact, not in one step** (owner, 2026-10-11; `HIT_OVER_TIME`,
  `bdb_hit_transfer.py` / `hit_transfer_sim.py`). Side-on the runner's downfield speed went 3.1 -> 1.7 in the 0.3 s after
  contact against the NFL's 3.7 -> 3.4, and almost all of it was lost in the collision step (4.4 -> 2.7; head on only
  4.6 -> 3.7). Tried first and reverted: the pile braked a side tackler's whole drive straight back AND shoved across
  with it again -- correcting that moved side yards after contact only 1.4 -> 1.6 and pushed head on past the NFL. The
  measurement that found it: velocity 0.2 s before the first frame within a yard to 0.3 s after, along the line between
  them, over what a full-mass sticking collision gives. The NFL's runners took 0.50 / 0.28 / -0.43 / -0.77 of it (hit
  from 0-45 / 45-90 / 90-135 / 135-180 deg off his heading) and the pair were STILL closing at ~60% of their speed
  0.3 s on, ~35-40% at 0.6 s, the same counted at 0.7 yd -- a fade with a ~0.6 s time constant. The sim took 1.12 / 1.10
  / 0.64 / -0.14 and closed to zero in the step. Now the collision still decides how much (by mass) and jolts both
  balances at once, but the velocity change reaches him at the measured pace (`HIT_CONTACT_SECONDS` 0.6), and a runner
  who tears free keeps what had not arrived. Shares now 0.69 / 0.53 / 0.01 / -0.45. Side yards after contact 1.4 -> 2.1
  (NFL 2.5), +0.3 s downfield 1.7 -> 3.0 (3.3). Scorecard off -> on: side tackled 59 -> 62% (66), out 36 -> 33%, yards
  4.8 -> 5.5 (5.4); behind 57 -> 58% (66), yards 3.4 -> 3.8 (3.6); head on yards 6.4 -> 6.9 (5.6), reach 68 -> 64%
  (78); group yards 3.1 -> 3.8 (2.9). ⚠️ Open: head on and group now give up too many yards, which the over-strong hit
  had hidden -- the lead is that head-on runners reach the tackler at 5.0 yd/s against the NFL's 4.2; contacts over
  1.2 s are still 15-20% against 26-37%.
- **The side and behind "finishing gap" was the counting, not the tackling** (2026-10-11). The scorecard's NFL
  "made" is the defender being NAMED in the play-by-play, which names every man in a shared tackle and the man who
  pushed the runner out of bounds; the sim's was the one man who brought him down. Split the same way, once the
  defender reached him (NFL / sim, `--every 4`): from the side, tackle with him in on it 53 / 62%, a teammate's tackle
  16 / 12%, out with him on the runner 24 / 17%, out with nobody on him 5 / 6% -- credited 77 / 79%; from behind 60 /
  58, 11 / 10, 23 / 16, 4 / 9 -- credited 83 / 74% (and 4% of sim chasers lose him outright, NFL ~0); HEAD ON 56 / 83,
  31 / 13, 7 / 1, 5 / 1 -- credited 63 / 84%. The scorecard now credits `inOn` (holding him as he went down) or
  `pushedOut`. So side matches, behind is a few points short, and the real outlier is head on: the sim's first man
  finishes alone where the NFL's often only slows him for a teammate.
- **He bends onto his line; he does not cut onto it** (owner, 2026-10-11; `CARRY_BENDS`, `bdb_headon_line.py`,
  `headon_line_sim.py`, `carry_decisions.py`). The owner, watching the head-on replays: the runner angles away, so head
  on becomes side or chase contact. Measured: the sim's runner turned 10 / 18 deg off his line at 0.25 / 0.5 s where
  the NFL's bends 3 / 9 (the total by 1-1.5 s was the same, ~16-21), and every sim runner turned at his grip -- 8.1
  yd/s^2 sideways at each play's hardest (p50) against the NFL's 4.8 head on, 3.5-3.7 side and behind, with 2.1-2.5
  typical. The Carry skill aimed straight down its chosen line every read, so the movement turned him as hard as his
  feet allowed. Two things tried and dropped on the way: the runner does NOT wait after the catch (the NFL's start
  bending 0.3 s after the moment whether the catch was just before or a second before), and making the FIRST read hold
  his course (it alone was free of `CARRY_SWITCH_YARDS`, and took a line 32 deg off his course for +0.8 yd) took away
  the swerve and the bend with it -- the runner either held his course or cut, side and behind reach fell 68 -> 63 /
  73 -> 67%; reverted. Now the turn onto his line is spread over the time he has: until a defender would get hands on
  him on his current course (the read's own `meetSeconds`), or the read's horizon with nobody there -- the gentlest turn
  that has him on it in time, capped in `Actor._withinGrip` for an objective that `bends`; a defender arriving leaves
  little time and that is still a hard cut, planted past his grip. Head on: turn at 0.25 / 0.5 / 0.75 s -10 / -18 / -12
  -> -6 / -13 / -16 (NFL -3 / -9 / -15), hardest sideways 8.1 -> 7.0 (4.8). Scorecard off -> on (NFL): head-on reach
  64 -> 74% (78), yards 6.90 -> 6.55 (5.56); side yards 5.5 -> 5.3 (5.36), tackled 62 -> 59% (66, within noise);
  behind reach 80 -> 82% (85), credited 74 -> 77% (82), tackled 58 -> 60% (66), yards 3.8 -> 3.6 (3.56); group yards
  3.80 -> 3.65 (2.89). ⚠️ Open: two or more hard turns a play 54% against the NFL's 11% (late, near contact); and with
  the meeting now right, head on the first man finishes 88% where the NFL's is credited 65% -- the contact itself.
- **A wrap holds the same wherever he is on the man** (owner, 2026-10-11; `TACKLE_QUALITY`, `bdb_first_contact_hold.py`).
  The hold was scaled 0.68 directly behind the runner to 1.45 squared up in his path. The tracking, split on the replay
  moments: the NFL's first man is credited 64% head on, 77% side, 83% behind, and within a situation it does not move
  with how square he was, the courses, his speed into the runner, the runner's move in the last 0.3 s, or a blocker on
  him (8% of head-on first contacts, 2% otherwise). Held flat at its old alongside value (1.065): behind credited once
  reached 77 -> 83% (82), tackled 60 -> 65% (66); head on tackled 93 -> 88% (88); side and yards within noise. ⚠️ Open:
  head on the first man is still credited 84% against 64%, and none of those tracking factors explains the NFL's --
  the NFL film in the Drill Room is for looking at what does.
- **The NFL Film** (owner, 2026-10-11; `tools/viewer/nfl_film.py`, git-ignored `nfl_film.html`): 28 head-on replay
  moments where the first man reached the runner (20 where the two came apart, 8 where he held), the tracking drawn with
  every player on the field, each followed by the sim's replay of the same moment. Owner: most pairs match well.
- **Defenders forecast the runner the way he runs** (owner, 2026-10-11, the NFL Film: *"the rest of the defense ...
  completely overshoot the runner and end up sort of orbiting the runner"*; `TACKLE_FORECASTS_SETUP`, `setUpCap`,
  `runnerMover`). The launch forecast (`AIM_AT_RUNNER_LAUNCH`) read every runner as about to sprint, while the runner's
  set-up rule holds his speed as long as any man is in front of him. Pair #3 (2018090900 / 1260): someone was always in
  front, the runner held 5.0-5.2 yd/s for 4.8 s, and every pursuer aimed 20-30 yd ahead of him and looped back; he
  gained 21.3 yd (NFL 4.2). One set-up rule now serves both, and the forecast caps him at the speed he will hold: #3 ->
  8.0 yd, the first man's tackle. Scorecard (NFL): head on reach 77 -> 78% (78), tackled 88 -> 94% (88), yards 6.60 ->
  6.10 (5.56); side tackled 58 -> 62% (66), yards 5.40 -> 4.80 (5.36); behind tackled 65 -> 67% (66); group yards
  3.70 -> 3.50 (2.89). Owner: *"this looks much better"*. ⚠️ Head on now tackles too often (94 vs 88%) and the first
  man is credited 87% against 65%: the head-on contact, with nothing masking it.
- **The stiff arm** (later, owner 2026-10-09 chose the sidestep first): pure strength. Grounded in the combine bench
  (nflverse, QB/RB/WR/TE/FB, 1RM by Epley from reps at 225 lb): one arm holds **0.67 of his body weight at power 60 to
  1.00 at 100** (p10/p50/p90 0.71 / 0.81 / 0.94) -- about what a defender's feet push back with, so a fair contest.
  Worked as physics it is a SIDE move: a man closing head on at ~5 yd/s covers the arm's stroke (~0.35 yd) in ~0.07 s
  and is pushed back along his own line (braced, `BRACED_HIT`), while one closing from the side at 1-2 yd/s spends
  0.2-0.35 s on the end of it pushed across his line, and his feet go. So it beats side tackles, not head-on ones --
  and the side make rate was the low one when this was decided.
- **An arsenal by rating** (owner, the end goal): *"the higher rated a player is the more moves that player has. so low
  rated players have one or zero moves, high rated have 2-4"* -- the owned-skills shape (`skills.skillCount`, quality
  decides how many, identity which), widened from today's 0-3. Each Carry move is something a player has or does not.

## The passing game, basics first (owner, 2026-10-11)

*"start with the basics, just route running for receivers, passing, and catching, no defenders yet. we can put some
artificial obstacles that the receivers have to get around or the QB has to avoid with their pass. once we get the
actual throwing and catching right, we can move on to adding a defender."* Drills to come (owner: *"all those drills
sound right"*): drop, read (hi-lo), pocket, placement, catch-point, routes on air / against man / against zone.
Requested (owner, 2026-10-12): a **scramble drill** for quarterbacks -- he rolls out of the pocket and throws on the run,
no defenders, to see throws on the move.

- **The QB decision replay** (`tools/viewer/qb_replay.py`, `bdb_pass_states.py`, BDB 2023): every NFL dropback with all
  22 men on their real paths (the QB's body too, owner's option A) and the engine passer deciding. The window bar is too
  strict (committed by the NFL release on 36% of throws; the NFL's own throws score a median 25 on the engine's window
  measure against a bar of 34, and the measure ranks them correctly -- NFL completion 30 / 51 / 71 / 76 / 85 / 91% from
  the 0-10 band up). The dormant value decision (`THROW_BY_VALUE`) swings the other way (76% of throws on the first
  read), and its outcome table, measured in the sim, completes short throws far below the NFL (open 56% vs 93%) and
  tight deep ones far above (42% vs 19%). Parked for the basics.
- **Pitch and catch on air** (`tools/viewer/pass_drills.py`): a QB and one receiver, nobody else, every route from wide
  and slot. At first 68% caught -- 17% dropped, 16% off target; deep routes 27-47%; the "10-12 yard" routes (curl, dig,
  square-out, comeback) thrown at 17 yd because they sit in the 'long' tier.
- **Where the ball arrives decides the drops, and the NFL says how much** (`bdb_ball_arrival.py`, BDB 2021, 8,598
  throws). ⚠️ The arrival is tagged to a frame and the ball covers ~2 yd of its own line in one, so an offset along the
  flight is partly timing: ahead / behind is read only on throws crossing his run, wide only on throws along it. Open
  throws, within 3 yd: on him ~88-92%, wide 89 / 92 / 88% to 0.5 / 1 / 1.5 yd (1.5-2 yd 94% on 18), ahead 0.5-1 yd
  86%, 1-3 yd 68%, behind 0.5-1 yd 71% (on 17 -- the owner's instinct that a ball behind him is harder holds, on thin
  data). Height is not tracked. A ball behind him costs little stride and no YAC; one well ahead costs ~2 yd of YAC.
- **The catching arm is a straight arm** (owner, 2026-10-11; `CATCH_REACH_BY_WINGSPAN`, `catchArms`). The catch read
  `armsOf`, the arm a man HOLDS somebody with (bent, 0.53 yd at 80), so a receiver reached 0.88 yd from his middle; half
  a combine wide receiver's wingspan is 1.01 / 1.07 / 1.11 yd (p5 / p50 / p95), mapped across `reach`. And a ball inside
  his standing reach costs nothing extra -- the stretch is the dive band's cost. Drill: 0.5-1 / 1-1.5 / 1.5-2 yd wide
  83 / 77 / 29% -> 89 / 92 / 43% (NFL 92 / 88 / 94 thin), 1-3 yd ahead 20 -> 32% (68), caught 68 -> 70%. The same
  reach applies to every catch, defenders' included. ⚠️ Open: past ~1.5 yd it is the dive (43% declined, 16% past his
  1.9-yd layout).
- **A throw misses by an angle at release** (2026-10-11, `RELEASE_ERROR`, OFF; `releaseErrorDeg`). The old miss was a
  dice roll priced by the route TIER (`onTargetChance(air = tier yards)`, then 1.2-3.4 yd x `max(distance, tier)` /
  19.5), so a go route released at 12 yd missed like a 27-yard bomb. The accuracy drill (`pass_drills.py --accuracy`:
  one go route, the ball released at set moments so throws come out 10-70 yd) read it inverted: caught 59 / 66 / 75 /
  92% at 10-20 / 20-30 / 30-45 / 45-70 yd against the NFL's open-throw 89 / 81 / 70 / 37% (`bdb2026_throw_scatter.py`,
  BDB 2026 analytics, 2023 season, 6,333 open throws). The switch replaces the dice with theta ~ N(0, sigma) across the
  REAL throw; carry (`CARRY_JUDGMENT`) and the lead (`pull`) stay. Off target nearly vanishes (85 of 480 -> 13 at 1.5
  deg), because the receiver runs a lateral miss down.
  - ⚠️ **Its size cannot be read off tracking.** The landing has the receiver's adjustment in it, and the drill's
    receiver runs down anything on a long ball (at 2.25 deg, the ball left him p50 0.22 yd at 45-70 yd, caught 94%). The
    route's own line does not isolate it either (`bdb2026_release_line.py`): NFL go balls land 2-5 yd off the line he was
    running at release and he moves 2-4 yd to get them, but the line drifts (fades to the sideline on deep balls, bends
    inside on shorter ones) and placement mixes in, so the spread is route and intent, not release.
  - **What the NFL does say:** the residual ("left", ball against him at the landing, across the throw) is ~0.4 yd at
    every distance, p90 0.90 / 1.01 / 1.53 / 2.24 -- it GROWS with distance, where the drill's shrinks (1.13 / 0.75 /
    0.48 / 0.30 at 1.5 deg). And deep open throws fail with the ball near him: 45-70 yd, left p50 0.42, caught 42%. The
    deep ball is a CATCH problem first; the drill drops 23% at 10-20 yd and 2% at 45-70, the NFL the other way.
  - **Passers differ little.** Per passer (32 with 60+ open throws of 10-30 yd), median landing angle 1.09 / 1.26 /
    1.39 deg p10 / p50 / p90; split-half, the TRUE between-passer sd is 0.088 deg (7%), the rest sampling noise. So
    `RELEASE_ERR_PER_POINT` sizes one accuracy point so the sim's 32 starters (sd 11.2 points) spread 7%.
- **The catch machine** (`tools/viewer/catch_machine.py`, owner 2026-10-11: *"make sure receivers catch balls correctly
  separately from making sure QBs are able to throw"*). No passer error: the machine puts the ball where the drill says.
  `stand`: a ring around a standing receiver's chest, every angle out to 2.5 yd, read against a combine-median body.
  `routes`: every route, the passer picking the moment and the machine the spot (behind / ahead / wide / high / low;
  verticals also released at 1.6 / 2.4 / 3.2 s). `speed`: the ball on his numbers at 12-30 yd/s, by `hands`.
  - ⚠️ **It corrects two earlier readings.** The lateral catch is NOT flat to 1.5 yd: BDB 2026 (2023 season, open
    throws along his run, so frame timing cannot fake a lateral miss) catches 94 / 90 / 70 / 48 / 0% at 0-0.5 / 0.5-1 /
    1-1.5 / 1.5-2 / 2-3 yd wide at 10-20 yd, falling with depth (30-45 yd: 83 / 68 / 33 / 0%). The 2021 "94% at 1.5-2"
    was 18 throws. And deep incompletions are largely balls landing 3+ yd PAST him (13% of open throws at 30-45 yd, 37% at
    45-70, caught 0-2%), which the across-only measure could not see -- so the deep ball is partly the throw.
  - **Reach from the body** (`CATCH_REACH_BY_BODY`, ON; `standingReachAt`). The catch read width and height separately
    (a box), so standing, a ball 2 yd up-and-out was caught 88-92% against an arm that reaches 1.92 there, and over his
    top it was a cost per yard: a ball 11 ft up caught 58%. Now a straight arm (`catchArm`: half the wingspan less
    `CATCH_SHOULDER_HALF`, 6.4 in) from a shoulder at his standing top less the arm, free to shift a step, crouch
    (`CATCH_CROUCH_SHOULDER_Z`) or rise by his jump; past that only a dive, no higher than his shoulders. Standing ring
    after: 2 yd up-right 0%, 2.5 yd up 0%, lateral unchanged (1.37 yd both). Route balls unchanged (none high and wide).
    ⚠️ Open: the engine's leap at 80 is 0.68 yd (24 in, `leapOf` x timing) against a combine-median vertical of 35.5 in.
  - **Ball speed by hands** (owner: *"different hand skill ratings would have a harder time catching high velocity
    passes"*). The engine already has it (`catchDifficulty`, `CATCH_HARD_PER_YDS` past `CATCH_CLEAN_SPEED` 23.5 yd/s,
    scaled by 1 - hands): standing, hands 60 catches 82-88% to 18 yd/s and 70% at 30; hands 100 98-100% throughout;
    hands 80 92-96% to 24, 84-86% at 27-30. NFL, open on-target throws by speed quartile within distance: nearly flat
    (15-20 yd fastest quarter 87% vs 94-95%). Receivers sorted by their catch rate on their OTHER balls (leave one out):
    surest third 96 / 96 / 94% slow / mid / fast, least sure third 90 / 92 / 86% -- the engine's direction, on ~80 balls
    a cell, so not a size.
  - **How far his arm is out decides how many hands are on it** (`CATCH_HOLD_BY_HANDS`, ON; `twoHandReach`,
    `oneHandExtraDrop`). Inside his reach every ball was held alike (the flat `DROP_AT_EVEN`), so the catch was flat to his
    reach and fell off a cliff at the dive. His far hand comes from the far shoulder, so both hands reach a ball only out to
    ~1.0 yd from his middle; past that, standing or diving, it is one hand. A ball is lost only when both hands lose it, so
    one hand drops the square root of the two-handed rate (6% -> 24%) -- no new number. Route arrivals, across, after:
    94 / 94 / 89 / 77 / 40 / 0% at 0-0.25 / 0.25-0.5 / 0.5-1 / 1-1.5 / 1.5-2 / 2-3 yd (before 94 / 94 / 91 / 90 / 52 / 0;
    NFL 94 at 0-0.5, then 90 / 70 / 48 / 0). ⚠️ The far shoulder is assumed a shoulder-width further off in EVERY
    direction; for a ball straight ahead or behind both shoulders are about equally far, so this is harsh along his run
    (behind 1-1.5 yd 60 -> 40%). ⚠️ Open: ahead 1-3 yd 28% against the NFL's 68% -- the catch is decided at one instant,
    where the ball meets the ground plan, and a receiver running under a ball that is still coming down gets no later
    chance at it.
  - **The ball does not stop at its spot** (`CATCH_ALONG_PATH`, ON; `_carryToCatch`). The catch is made at the first
    moment on the rest of the ball's arc, spot to grass (`CATCH_PATH_MAX` 0.6 s), that it is inside his standing reach,
    everyone carried on his own course and the play clock moved on; else where it came closest (a dive). By where it
    was against him at its spot, chest balls: 1.5-2 / 2-3 yd behind 6 / 0% -> 39 / 27% (a short ball keeps coming to
    him), 2-3 yd wide 0 -> 27% (NFL in line 0%, crossing 18%), 1-3 yd AHEAD only 28 -> 32% (NFL 68%). ⚠️ The ahead gap is
    his reach, not the ball: a ball that crosses in front of him moves away faster than he closes, and his reach is the
    same in every direction -- a man running forward reaches with both hands and a lunge, sideways with one arm.
  - **Split by route type** (2023, open throws, the ball within 0.5 yd of his line, by where it reached him along his
    run): the ahead gap is on VERTICALS (0.5-1 yd ahead: NFL 65%, sim 93%) and crossers 1-1.5 yd (NFL 43% on 23; the
    2021 crossing set says 73% on 44); behind is too hard everywhere, worst on verticals (1-1.5 yd behind: sim 34%, NFL
    88%). The "1-3 yd ahead" bin was mostly balls near 1 yd in the NFL and full of 2-3 yd balls in the machine.
  - ⚠️ **Tried and reverted: reach and hold in his facing frame.** Both hands reach 1.16 yd straight ahead, one hand
    1.37 to the side, the shoulders turning 90 degrees off the hips for a ball behind. It moved nothing (tables within a
    point or two): on a crosser a ball 1-1.5 yd ahead keeps crossing and the path rule catches it ~0.03 s later at ~1.1
    yd to his front-side -- in effect he runs into it. Grading the hold by the arm's extension made a ball 0.5-1 yd to
    his side 80% against the NFL's flat 90%: the NFL holds a two-handed ball as well at the end of the far arm.
  - **The behind gap is the momentum cost** (`CATCH_AWAY_PER_YDS`, his own velocity away from the ball). With it at 0:
    verticals 0.5-1 / 1-1.5 yd behind 96 / 69% (NFL 86 / 88), crossers 96 / 73% (NFL 82 / 57), breaking out and
    settling within a few points. It is right on crossers and wrong on verticals -- and on a vertical underthrow the ball
    is travelling his way, toward him, while on a crosser thrown behind it is not.
  - **How he takes it is a choice** (`CATCH_TECHNIQUE`, ON; `catchPosture`). NFL 2018 verticals within 3 yd of the
    receiver, by his shoulder pads against his run at the arrival (`bdb_vertical_catch.py`, open): chest down his run
    26% caught 55%, half turned 51% caught 88%, turned back 23% caught 88% (speed lost 0.5 / 0.7 / 1.5 yd/s); ball as
    close (under 0.5 yd): 81 / 96 / 92%. Running a route (3+ yd/s), he OPENS his shoulders to the ball (up to
    `TORSO_TURN_DEG`, free) unless reaching it takes his top speed -- then chest down his run, over the shoulder, held at
    the one-hand rate; a ball coming down short of him TURNS him back (hips round past the shoulders' turn, the
    backpedal's speed cost). Set, he squares up as his route has him.
  - ⚠️ **Challenged: the momentum cost now applies only to a ball from behind his chest** (owner, 2026-10-12: *"feel
    free to challenge old rules ... if the NFL data contradicts it"*). It charged his drift away from the ball whatever
    way he faced (owner rule, 2026-09-10); squared up to it, a drift away makes the ball softer -- NFL turned-back
    receivers, still moving ~5 yd/s, catch 88-92% of balls behind them, where this charged them to 46%. Reaching back
    across his body, or over his shoulder, it stands. Machine, by where the ball reached him along his run, after:
    verticals 0.5-1 / 1-1.5 yd behind 94 / 70% (was 65 / 34, NFL 86 / 88), crossers 96 / 71% (was 79 / 49, NFL 82 / 57
    -- now a little easy), on him 92-95% on every route type (NFL 89-98). ⚠️ First tries that did not hold: deciding the
    posture every tick (a ball right on him flipped on the read noise and went over his shoulder half the time), and
    "chest down if he must speed up" (fired on 50% of crossers -- a man coming out of his break is always speeding up).
  - ⚠️ **Still open: balls 0.5-1 yd ahead are ~10 points too easy on every route type** (93-97% against the NFL's
    85-86%), and on verticals the two NFL sets disagree about the target (2023 landing 65%, 2021 arrival ~85%). The
    chest-down catch is now rare (1% of vertical balls against the NFL's 26%), because ahead of him in the NFL the two
    techniques split about evenly and catch about equally (open, 0.25-1 yd ahead: 85% / 84%) -- what decides which
    one a receiver uses is not in the ball's position, and is not measured yet.
  - **What decides it, measured** (`bdb_vertical_catch.py` `whoDecides` / `speedShare`, 1,455 catchable vertical balls):
    chest-down rises with his speed (25-32% under 8 yd/s, 59% above), the ball leading him (17% behind -> 66% 1-3 yd
    ahead), hang time (30% under 2 s, ~50% over) and depth -- and it is half the RECEIVER (split-half 0.45; his share
    20 / 38 / 67% p10 / p50 / p90). Against his own season top speed (p50 9.7 yd/s): 26-31% under 0.8 of it, 43% at
    0.8-0.9, 67% above. **Built** (owner: *"what about instinct?"*): chest down when the ball leads his pace and he runs
    at `CHEST_DOWN_SPEED_SHARE` (0.70, which calls the NFL's 38%) of his top speed or more, `instinct` moving that 0.80
    (60) to 0.60 (100) -- the man who reads the flight early stays at speed. The rule is right on 66% of NFL balls
    against 62% for "always open". Machine, verticals: chest-down on balls 0.25-1 yd ahead 15 / 31 / 43% at instinct
    60 / 80 / 100; held 72% chest-down against 86-91% opened (NFL, ball as close: 81 / 96%); 0.5-1 yd ahead 93 -> 82%.
  - **Deep balls: the depth effect is the over-the-shoulder catch dropping in steeply** (`bdb_deep_catch.py`, 2018, 6,990
    open throws, the ball within 1 yd of him at its closest). By depth 0-10 / 10-20 / 20-30 / 30-60 yd: chest down 90 /
    81 / 75 / 47%, half turned 92 / 90 / 93 / 83, turned back 91 / 91 / 94 / -. Inside chest-down: by hang <0.8 / 0.8-1.3
    / 1.3-2 / 2+ s 92 / 89 / 71 / 53%; by fall (estimated, drag-free arc) <12 / 12-20 / 20-30 / 30+ deg 91 / 90 / 77 /
    63%; speed hardly matters at the same fall. The engine's balls hang and fall like the NFL's at every distance
    (`tools/viewer/fall_angles.py`: 30-45 yd 1.68 s / 23 deg against 1.60 / 23). **Built**: the over-the-shoulder hold
    rides the fall (`ballFallDeg`, `OVER_SHOULDER_*`): two-handed to 15 deg, 63% at 35, a straight line between (25 deg
    lands on the 20-30 bin's 77%, a check). Replaces the flat one-hand hold, which mixed every depth: the machine's
    chest-down catches 72 -> 85%. ⚠️ **The deep gap stays** (30-45 yd, by how far to his side: sim 93 / 88 / 74% at
    0-0.5 / 0.5-1 / 1-1.5 yd, NFL 83 / 68 / 33), because the sim's deep receivers seldom take it chest-down: 15% at
    30-45 yd and ~0% at 45-70 against the NFL's 59% at 30+. The rule wants the ball LEADING his pace, and the machine's
    balls are placed on him or short; the NFL keeps the chest down on deep balls whatever their placement.
  - ⚠️ **ROUTE BUG: a route that keeps going braked to a stop at its break** (`RunRoute.arrive`, `ROUTE_RUN_THROUGH`,
    ON). RunRoute never said whether to stand on its target, so every stem took the movement default -- arrive -- and
    a go route braked from 9.9 yd/s to 1.2 at its break 27 yd downfield before running on: deep receivers were at 47%
    of their top speed when the ball came down (NFL ~9 yd/s). Now only a route that stops (no `after`) or settles
    stands on its break; the rest run through and a cut costs what the turn costs (go holds 9-10 yd/s, a post dips to
    8.1, a dig to 5.4, a curl still stops). Tracking the ball keeps the ball's deadline. The passer's projection
    (`_ghost`) uses the same rule. ⚠️ This changes every route in every game; the route and passer tests are unchanged
    off and on, but the light games and QB measures are not re-measured yet. With it, chest-down by depth 23 / 18 / 36 /
    18% at 0-20 / 20-30 / 30-45 / 45-70 yd (NFL 26-32% inside 30, 59% at 30-60); vertical on him 87% (NFL 89).
- **The throwing machine** (`tools/viewer/throw_machine.py`, owner 2026-10-12: *"the QB throws to stationary targets,
  and then moving targets. catches arent the metric here, just how accurate they are"*). The engine's own throw at a
  set moment, read where it comes down with nobody playing it: `stand` (a target 5-40 yd downfield, left / middle /
  right) and `routes` (six routes, released at 1.0-2.8 s, the receiver never looking for the ball).
  - **The dice throw** is laterally all or nothing (wide median 0.00 at every distance; the rest a rolled 1+ yd miss),
    misses mostly SHORT (10% of 40-yd throws 4.8-7.3 yd short) and always at chest height. `RELEASE_ERROR` on: smooth
    lateral scatter growing with distance (~1.0 deg median at 1.5 deg sigma), the big short misses gone, height still
    always chest.
  - **The NFL caps the angle, it does not measure it** (`nfl_quick_wide.py` over the 2023 rows): the landing scatter
    across the throw is ~constant in YARDS at 10-26 yd (median 0.37-0.41, p90 0.9-1.0) -- hands against the shoulder-pad
    chip and his adjustment, not an angle -- and only at 34 / 46 yd (0.50 / 0.62) does it bound the angle, at ~1.1-1.2
    deg sigma if none of it were adjustment. 1.5 is above that.
  - ⚠️ **Challenged: the lead was biased short for every passer** (`LEAD_UNBIASED`, ON; owner: *"yes change the lead
    rule"*). `ANTICIPATION_FLOOR` centred the lead on 82% at instinct 60, 91% at 80, so an average passer threw 0.6-0.9
    yd behind a slant and 1.7-2.7 yd behind a go route every time. Now it centres on where he will be and instinct sets
    only the spread (60 misses ~15% of the lead either way, 100 never). Moving targets, median along his run at releases
    1.6-2.8 s: slant / dig / quick out / curl -0.3..+0.3 yd (were -0.4..-1.3), post / go -0.2..-0.6 (were -1.4..-2.7; the
    rest is the dice's short misses). Pitch-and-catch 77 -> 79% caught. ⚠️ Open: released at 1.0 s, before he has broken
    or reached speed, the passer's projection is still far off (a dig lands 5.6 yd behind and 2.5-3 across).
  - **The passer's projection froze the receiver's start-up** (`GHOST_START_CURVE`, ON; `RunRoute._ghost`). The copy
    of the receiver the passer runs forward carried the speed cap his role's start curve gave him at that moment
    (`startCap`) and never let it rise -- and `_startCap` judges the curve's end and his break off the REAL man, so even
    asked for later it never let go. A receiver projected 1.0 s into his route ran the flight at 5.4 yd/s while the real
    one reached 9+: 1.6 yd behind after one second, 5.5 after two. Now the copy reads the curve at its own moment and
    its own break: projected against actual, 0.02-0.4 yd at every horizon to 2 s. Released at 1.0 s, the moving-target
    miss: dig 5.1 -> 1.2 yd (along his run -4.5 -> -0.7), quick out 2.4 -> 0.7, post -1.6 -> -0.2 along, go -2.3 -> -1.2.
    Pitch-and-catch 79 -> 81% caught (off target 126 -> 98).
  - **The release angle replaces the dice** (`RELEASE_ERROR`, ON at `RELEASE_ERR_DEG` 1.0). The NFL brackets the angle
    (0.8-0.9 deg with the constant hands-against-chip offset taken out, 1.1-1.2 with all of the deep landing scatter
    put on the throw); 1.0 is the middle. Standing targets: wide 0.6-0.7 deg median at every distance. Go routes with
    the receiver adjusting: 30-45 yd caught 70% (NFL 70% open), 45-70 yd 65% (NFL 37%). Pitch-and-catch 81 -> 93%
    caught, nothing out of reach: every remaining miss there had been a dice miss. ⚠️ **Two gaps it exposes**: (1) the
    DISTANCE error (`CARRY_JUDGMENT`) tops out near +2.5 yd at p90 on deep balls where the NFL lands 3+ yd past the
    receiver on 13% of open throws at 30-45 yd and 37% at 45-70 -- the deep incompletion is mostly an overthrow;
    (2) no pressure term (the dice charged pressured and forced throws).
  - **The distance error, measured** (`bdb2026_distance_error.py`, 2023, open throws, the landing against the receiver
    along the throw): a core the same size in yards to 30 yd (IQR 1.3-1.6 -- where his hands meet it, not the throw)
    and, past it, a tail that runs ONE way: 3+ yd past him 0-3% inside 30 yd, 13% at 30-45, 33-36% at 45-70 (66 throws),
    3+ yd short 2-5%; past-3+ balls are caught 0-6%. Crossing throws (no timing) agree where they reach (19% past at 30-45,
    42 throws). Overthrown deep balls went further and hung longer (39 yd / 2.10 s against 35 / 1.80 within 1 yd) and
    missed further across too (0.86 against 0.37 yd): bigger misses, not only long ones.
  - **The carry error x3** (`CARRY_ERR_SCALE` 3.0, the existing rule -- distance x accuracy x loft -- resized). Swept in
    the go-route drill measured the NFL's way: x1 / 3 / 6 put 4 / 13 / 27% past 3+ at 30-45 yd (NFL 13) and 7 / 17 / 28% at
    45-70 (NFL 36), 3+ yd short 0-2% at every size -- the one-sided shape comes on its own, the receiver comes back for the
    short ones. Pitch-and-catch 93 -> 84% caught: 90 / 84 / 67% at 15-20 / 20-30 / 30-45 yd against the NFL's open 89 / 81
    / 70. ⚠️ Open: 45-70 yd 17% against 36% -- the NFL tail triples at the longest throws and an error in proportion to
    the throw does not; small sample, possibly the deliberate deep shot.
  - **Height comes out of the carry, so it gets no rule of its own.** An error up or down at the release and an error in
    carry are one error: a ball released high passes him high and lands long. The engine moves the landing along the
    ball's own arc, so the height as it passes him follows (`throw_machine.py` now reads it there, not at the landing):
    standing targets, p10 / p50 / p90, 10-20 yd 0.80 / 1.13 / 1.37 yd, 30-45 yd short-hop / 1.32 / 2.19, 45-70 yd short-hop
    / 1.44 / 3.21 (17% over his reach). No NFL height to check it against; it implies ~0.5 deg up/down against 1.0 across.
  - **The catch tries the path BEFORE an unreachable spot** (`CATCH_PATH_BEFORE`, ON). An overthrow's spot is past him and
    it passed over him on the way; the catch only ever searched from the spot on, so the high-point catch of a long
    ball could not happen. When the spot is out of his reach, the 0.6 s before it is tried too and the point taken is
    where the ball is deepest inside his reach (as it goes over him); the clock cannot run back, so it is settled at the
    spot's time with everyone carried back along his course. Pitch-and-catch: out of reach 48 -> 8. ⚠️ It made the
    carry error's x3 too small (30-45 yd caught 82%, NFL 70) -- that size had been set against a catch that could not
    play an overthrow -- so the carry is re-sized to **x5**: pitch-and-catch 9% of 30-45 yd balls 3+ yd past (NFL 13),
    caught 88 / 82 / 69% at 15-20 / 20-30 / 30-45 (NFL 89 / 81 / 70). The go drill at set releases reads 21% past; it
    over-weights the deep shot.
- **Route running, read off the NFL's routes** (2026-10-12; `tools/nfl_reference/bdb_route_shapes.py`,
  `tools/viewer/route_shapes_sim.py`). One reading on both sides: where the receiver is and how fast at fixed times
  from the BALL MOVING (the start curves' zero), downfield from where he lined up and inside of it; and where his route
  TURNS (`turnOf`: half his speed toward the route's side, held 0.3 s; a hitch, when he stops coming downfield). NFL:
  BDB 2021 wide receivers split 8+ yd with a FREE RELEASE (nobody within 5 yd at the snap or 2 yd through the first
  1.5 s) -- the drill has no defenders. ⚠️ Press made almost no difference (1.0 s: 1.5-1.8 yd either way), so coverage
  is not why NFL routes are slower. ⚠️ The tracking stops at the throw, so a late moment holds only routes still
  running; the third table holds the one population thrown at 3.0 s or later.
  - **What it found.** (1) The release was the NFL's 90th percentile for every man: 2.8 / 6.0 yd from his alignment at
    1.0 / 1.5 s, against the NFL's p90 2.8 / 5.8 and median 1.6 / 4.2. (2) Every route ran flat out -- 9.5-10 yd/s by
    2.5 s -- where the NFL runs a go at 7.8. (3) Every long route (dig, square out, curl, comeback, post, corner) broke
    at the tier's 17 yd, the quick out, hitch and stick at 8.25; the NFL turns a quick out at 4.0 yd from his alignment,
    a hitch stops at 5.8, a deep out 11.7, a curl 12.2, a dig 12.4, a post 14.1, a corner 14.4, a slant 3.9. (4) Flats
    and crossers ran a stem; the NFL's angle off the line from the release (turn at 0.3 / 0.8 yd, 60 / 53 degrees).
  - **The release is the route-running skill** (owner: *"scale by rating"*, then *"there should be a derived route
    running skill"*; `ROUTE_START_BY_RATING`, `routeStartSpeed`, `routeSkillOf`). A route runner runs the NFL's MEDIAN
    start curve, shifted by a get-off of `ROUTE_GETOFF_PER_SD` (0.05 s) per standard deviation of the player's derived
    `routeRunning` (now carried onto the field; derived the player's way when a drill has none), centred on the league's
    wide receivers (p50 79, sd 6.2). The line and the rush keep the p90. ⚠️ Sized by the RECEIVER's spread, not the
    routes': a first build mapped rating 80 -> 93 onto the median -> p90 of single routes, about four times the real
    gap between receivers -- that p90 is mostly play-to-play noise. Split in halves of his routes a receiver's release
    repeats (r 0.65 with top speed taken out, 156 receivers) at a true spread of 0.20 / 0.30 yd at 1.0 / 1.5 s, which is
    0.05 s of get-off at both; and it is barely his speed (corr +0.15 with his top). After, all 80s: go 1.6 / 4.2 yd at
    1.0 / 1.5 s (NFL 1.6 / 4.2), post 1.9 / 4.7 (1.9 / 4.8), slant 1.5 / 3.6 (1.5 / 3.7); skill 71 / 79 / 87 (the
    league's p10 / 50 / 90) on a go 1.33 / 1.58 / 1.85 yd at 1.0 s and 3.74 / 4.12 / 4.49 at 1.5 s (NFL p90 - p10
    receiver 0.50 / 0.77). ⚠️ The derived skill is 30% speed by its formula and correlates 0.70 with speed in the
    league; the NFL's release correlates 0.15 with top speed.
  - **The pace** (`ROUTE_PACE`, `routePace`, `RunRoute.cruise`). A route is run at a speed of its own, nearly the same
    for every man: free-release go / post / corner / cross at 3.0 s run 7.9 / 7.7 / 8.0 yd/s for the slow / middle /
    fast third by top speed (9.3 / 9.8 / 10.3), pooled slope 0.18 -- `ROUTE_PACE_YPS` 7.8 + 0.18 x (his top - the
    median's) + `ROUTE_PACE_SKILL_YPS` 0.24 per standard deviation of route-running skill (a receiver's pace repeats
    beyond his top speed, r 0.37, true spread 0.24 yd/s; skill 71 / 79 / 87 runs 7.49 / 7.80 / 8.11). Out of a break
    across the field (slant, in, dig, out, flat) 6.0 for everybody (slope -0.08, n 414; not a receiver trait either, r
    -0.06). Off once he is playing a ball thrown to him, and on the scramble drill. The passer's copy runs at it too.
    ⚠️ How much speed he carries into a break is NOT a receiver trait (split-half r -0.04, 97 receivers), so the skill
    leaves the break to his grip.
  - **Per-route depths and angles** (owner: *"per-route NFL depths"*; `routes.NFL_ROUTE_SHAPES`: `breakDepth`, `after`,
    `levelAt`). Each route breaks at its own depth, set so the same turn reading of the engine's route lands on the
    NFL's, and runs off it at the NFL's angle. The tier stays what the legacy resolver and the coverage clock read; the
    physical route no longer breaks at it. Engine against NFL, yards from alignment @ seconds, angle after: slant 4.2 @
    1.60 / +61 (3.9 @ 1.40 / +61), quick out 4.8 @ 1.6 / -68 (4.0 @ 1.5 / -68), deep out 11.4 @ 2.6 / -73 (11.7 @ 2.6 /
    -74), dig 12.6 @ 2.8 / +73 (12.4 @ 2.7 / +73), post 14.4 @ 2.8 / +55 (14.1 @ 2.8 / +55), corner 14.3 @ 2.8 / -48
    (14.4 @ 2.9 / -48), hitch 5.7 @ 2.2 (5.8 @ 2.3), curl 12.2 @ 3.0 (12.2 @ 3.0), cross 1.0 @ 0.8 / +53 (0.8 @ 0.8 /
    +53), flat 0.4 @ 0.6 / -60 (0.3 @ 0.6 / -60). ⚠️ Authored, with no label to read: the comeback (15), the stick
    (read as a hitch), where the shallow cross and the drag flatten (4 / 6; the NFL's CROSS mixes shallow and deep), and
    the flat's flattening (4).
  - **The break is a planted curve.** Steered straight at a direction 70 degrees off his travel, his foot spent itself
    braking along the chord: a dig came out at 2.4 yd/s against the NFL's 6.2. On a route he turns at his grip and
    keeps his speed (`ROUTE_CURVES`, `Actor._curveToward`), and slows before the break only to the speed his grip can
    turn it in `ROUTE_CUT_SECONDS` (1.0 -- a 73-degree turn at grip 8 is the NFL's 6.2; `RunRoute.routeCap`). Dig and
    deep out now come out at 6.0 (NFL 6.2-6.4), post and corner carry 7.8 (7.0-7.3). ⚠️ A break of 80 degrees or more
    is planted on the runner's hard cut (0.6 s) and not curved: curved, a 90-degree whip swung five yards and was
    dropped half the time from a wide split.
  - **Four route bugs it exposed.** (1) A route's far aiming point clamped only sideways at the sideline swung the
    angle downfield -- an out set at 68 degrees ran 45, the old corner ran nearly straight; the line now runs to the
    boundary and turns up it (`ROUTE_SIDELINE_TURN`). (2) A route that runs through its break aimed AT the break
    point, so he passed it before his next look and swung back to it -- a slant went a yard outside first; the stem
    now aims through. (3) The break waited for his next look, a reaction late, so a route's depth could only be set on
    a three-yard grid; the break is part of the route and comes on getting there (`ROUTE_BREAK_ON_DEPTH`, `breakDue`),
    in the passer's copy as well. (4) The start curve let go at the break, so a crosser breaking at the release
    launched to 5.3 yd/s at 0.5 s (NFL 1.3); by rating it holds its 1.5 s.
  - **The passer leads a tracked ball for the speed he has left** (`LEAD_TO_HIS_SPEED`; `project(thrown=True)`). Led at
    the route's pace, a deep ball was one the receiver could always run under once he saw it: the go drill's 3+ yd
    overthrows fell from a quarter of deep balls to 3%. On a route he tracks in flight the copy runs flat out from a
    reaction after the release. Go drill after, caught 92 / 82 / 66 / 47% at 10-20 / 20-30 / 30-45 / 45-70 yd (NFL open
    89 / 81 / 70 / 37; before the route work 87 at 20-30, 67, 60); 3+ yd away 0 / 2 / 20 / 33% (NFL past him 0-3 / 0-3
    / 13 / 33-36). `CARRY_ERR_SCALE` stays x5.
  - **Pitch and catch after**: caught 83 -> 86%, off target 48 -> 15 of 1140; 10-20 / 20-30 yd caught 86 / 85% (NFL
    89 / 81). Air yards are the routes' own now: slant 5.6-6.0 (was ~10), quick out 6.4-7.1 (~14), hitch ~5 (8.8), curl
    11.8 (17), deep out 12-13 (22), dig 13-14 (23). No throw in it travels 30+ yd any more; the deep ball is the go
    drill's.
  - ⚠️ **Open.** A hitch works back toward the passer (-173 degrees) where the NFL's settles and drifts inside (+76);
    the go does not fade outside (NFL -3.1 yd at 3.5 s); a whip from a wide split is caught 70% (83 before); a crosser
    or flat is "ready" from its release, so the passer throws them at 1.05 s; the NFL's deep-break stems run 7.0
    against the engine's 7.8.
- **The catch machine re-read against the NFL by route family** (2026-10-12; `bdb2026_catch_by_route.py`, and
  `catch_machine.py routes` prints the same table beside it). ⚠️ Each bin on the throws that can say it: the tracking's
  landing is where the ball comes DOWN, and a caught ball runs on past his hands along the throw, so ahead / behind is
  read on throws that cross his run and wide on throws along it (as the 2021 arrival was). ⚠️ That corrects the wide
  reference above (94 / 90 / 70 / 48%): it counted balls also off along his run. Held on him along it (within 0.5 yd,
  as the machine's bins are) the NFL catches 94 / 95 / 86 / 60% at 0-0.5 / 0.5-1 / 1-1.5 / 1.5-2 yd wide (10-20 yd).
  - **The route work moved only tails the NFL cannot see.** Behind a crosser 1.5+ yd fell to ~20%, but a throw across
    his run lands more than a yard behind him almost never (3 in the 2023 set). Where there is NFL data the machine
    reads close: 0.5-1 yd behind 91% (NFL 77 on 13), on him 93 (91), 0.5-1 ahead 94 (88), 1-3 ahead 46 (53 on 19).
  - **The one-handed hold, re-sized** (`ONE_HAND_DROP_EXPONENT`, 0.7; was the square root). At 1-1.5 yd wide the
    machine caught 74% against the NFL's 86% (85 throws) -- a one-handed drop near 14%, not the independent-hands 24%.
    The drop is now the two-handed one to the 0.7: 6% -> 14%. A fitted number where the square root was derived. After:
    wide 94 / 95 / 91 / 85 / 75 / 22% at 0-0.25 / 0.25-0.5 / 0.5-1 / 1-1.5 / 1.5-2 / 2-3 yd (NFL 95 / 93 / 94 / 86 / 62
    on 16 / 25 on 4). Pitch-and-catch 86 -> 89% caught (10-20 / 20-30 yd 90 / 88%, NFL open 89 / 81); go drill 95 / 85
    / 67 / 48% (NFL 89 / 81 / 70 / 37). ⚠️ 1.5-2 yd wide rose with it (64 -> 75%, NFL 62 on 16), and pitch-and-catch at
    20-30 yd now reads 7 points over the NFL.

- **The passer waits for the snap** (owner, 2026-10-12, watching pitch and catch in the Drill Room: *"the receiver
  and the QB do not start to move at the same time as if the ball was snapped"*; `PASSER_START_CURVE`). Nothing held
  the quarterback, so he dropped from the first instant -- in the gun, before the ball could have reached him: 0.25 yd
  gone by 0.25 s, his receiver's first move at 0.56. The NFL has it the other way (BDB 2021, traditional dropbacks,
  from the ball moving, first 0.25 yd): gun passer 0.7 s and his receivers 0.6; under centre 0.3 and 0.4. He now runs
  the NFL's MEDIAN start curve, gun or under centre by his depth at the snap -- not the p90 the line and the rush run
  on, as this is when the ball reaches him -- on every passing play. After: receiver 0.50-0.56 s, passer 0.69.
  - **The drill now drops like a game** (`pass_drills.pitchRep`): its passer is the game's own (`offenseJob`, the
    call's depth and the gun's steady 1.9 yd/s retreat); it had its own sprint to a fixed depth. With both, the deep
    routes are held to 2.5-3.2 s and thrown 18-40 yd where they went at 1.1-1.3 s for 6-9: pitch and catch by distance
    caught 90 / 87 / 71 / 48% at 10-20 / 20-30 / 30-45 / 45-70 yd (NFL open 89 / 81 / 70 / 37), 3+ yd off at 45-70 33%
    (NFL 33-36% past him). Overall 89 -> 81%, all of it the deep balls the drill now actually throws.
  - **A caught rep runs on a second** on the engine's own carry, so the film ends with the ball in his hands rather
    than out at the fingertip where the catch was made (owner: *"where the ball ends up ... is often shown away from
    the actual body of the receiver"*); the Drill Room names the catch: both hands, one hand, or a dive, and how far
    from his body.

- **Corner coverage: one corner on one receiver, read against the NFL's man coverage** (owner, 2026-10-12, *"start on
  corner coverage"*; order: the off corner's read and break, press technique, then the drag). Reference:
  `tools/nfl_reference/bdb2026_man_separation.py` (BDB 2026, the 2023 season, PFF's man label, targeted wide
  receivers; his man is the coverage player closest to him from 0.5 s to the throw, press when within 2.5 yd at the
  snap). It reads separation at 0.5-3.0 s and at the throw, how much deeper than him his man is and how fast he gives
  ground, where his man is at the throw (along his run and to the side), and at the break, the cushion and how long
  the man takes to drive. Drill: `pass_drills.py --man` prints every route, press and off, beside it.
  - **The drill lines up at the NFL's gap** (`MAN_GAP`): press 2.0 yd deeper than his receiver, off 5.3 (NFL medians).
    A game stands its corner a fixed depth past the line with its receivers on it, where the NFL's receivers line up
    1.3 yd behind it -- so a game's press corner is 1.0 yd off his man and its off corner 6.0. Open for games.
  - **The off corner reads the stop** (`MAN_READS_THE_STOP`): a receiver who has run at 4+ yd/s and drops under half of
    it has broken, and the corner drives -- the cushion he was keeping goes to his running one. **He gives a share of
    every yard his man runs** (`MAN_OFF_SQUEEZE`, `hold0 * exp(-run / (1.13 * hold0))`, fitted on the NFL's off
    corners) and stops at 2 yd (`MAN_OFF_SQUEEZE_FLOOR`): squeezed to 1.5 he sat on his man's line, and a dig cut
    into his body. **He keeps it against where his man is now** (`MAN_OFF_LEADS`): kept against the picture, a
    reaction old, he sat while his man closed. **He turns for a man about to get deeper than him** (`MAN_FLIP_ON_THREAT`,
    read along his cushion line): read along the man's own run, a quick out breaking away under him read as a vertical
    threat and he turned and ran.
  - **Running with him he plays the hip and matches his speed** (`MAN_PLAYS_THE_HIP`, `MAN_MATCHES_SPEED`). Turned, he
    aimed a cushion AHEAD of his man on his man's line -- in the path of anything that bends -- and post / dig / corner
    against off were caught 0%. He now runs `MAN_TRAIL_YARDS` (0.5) behind and `MAN_HIP_YARDS` (1.1) to one side (NFL
    at the throw: -0.2 / -0.6 / -1.0 yd along a go / post / corner, 1.0-1.25 to the side), at his man's speed plus
    `MAN_MATCH_GAIN` (1.5 yd/s) per yard behind. ⚠️ Braking onto a point that runs at 7.8 yd/s left him further behind
    every look, so `arrive` is off while he trails. ⚠️ The hip rides with his man (an offset from him, not a point
    left where he was at the last look -- that made his pace hunt 4 -> 9.5 -> 7 yd/s). ⚠️ It is ONE hip, chosen when he
    turns, away from the side his man released to (NFL: inside a go's outside release 86%, outside a slant 85%); read
    each look, a release that swung back in put him outside and he ran away from his man.
  - **A press corner is one called to press** (`PRESS_BY_TECHNIQUE`): at the NFL's 2 yd he was outside the 1.5 yd the
    open-on-release rule read.
  - **Against press the receiver releases to a side** (`routes.PRESS_RELEASES`, `RunRoute._readRelease`): a defender
    within 2.5 yd in front at the snap and he leans his stem at the NFL's angle -- outside on the go, hitch family and
    outs (go 2.3 yd across by 3 yd up, 3.5 by 5), inside on the in, corner and post. Off coverage he does not (hitch 0.2
    by 3 yd, in 0.0). ⚠️ **The go's fade is built and OFF** (`routes.GO_FADES`): the NFL's go fades outside against
    either coverage (1.4 by 3 yd, 4.4 by 12), but the longer path arrived ~2 yd short of a ball led for a straight go
    and off man went 45% -> 10% caught, 50% broken up (NFL 33% caught).
  - **The press corner, second pass.**
    - **He takes the other shade of a release** (`MAN_PRESS_SHADES`, 1.0 yd): square and aimed at his man's line he
      matched the step outside one for one and was head-up 1.5 yd later; read the release and sit on the side the
      receiver left (NFL 0.4 yd to the side by 1 yd up, 0.85 by 3).
    - **He paces against his man, not the point he aims at**: the hip was stored from the aiming point, which is led a
      reaction on, so he believed himself level with a hip 1.5 yd ahead of him and ran on top (1.5 yd deeper at 1.5 s,
      NFL 0.75). And he does not pace at all while his man runs off the line he matched to -- measured along it, a
      break made him slow to 4 yd/s exactly when he had to drive.
    - **A turned corner reads the stop** (`MAN_TURNED_READS_STOP`): playing the hip of a man who came back to the ball
      put him downfield of him (press hitch 3.1 yd off at 3.0 s, NFL 1.0). On a stop, or his man turning back, he
      squares and drives with his running cushion.
    - **Within a stride he feels the break** (`MAN_FEELS_THE_BREAK`, `FieldState._feelsTheBreak`; 2.2 yd, 15 degrees):
      a new look at once, no sooner than a simple reaction after the last, like a blocker mirroring by feel.
  - **Every rep is a different matchup** (`pass_drills._manRep`): two identical men at one alignment make a route fixed
    up to the throw, so twenty reps were one trajectory and the table swung chaotically on small changes. Each rep now
    draws its receiver and corner (sd `MAN_SPREAD` 6 about 80) and an alignment from the NFL's targeted receivers'
    (gap and shade, press or off).
  - **Where it stands** (30 reps a row, engine / NFL, separation at the throw):
    press -- slant 1.52 / 1.41, square out 1.30 / 1.26, hitch 1.26 / 1.12, comeback 1.20 / 1.12, curl 1.40, post
    1.25 / 1.16, seam 1.34 / 1.23, dig 1.44 / 1.18, go 0.91 / 1.23, corner 0.66 / 1.15, quick out 2.02 / 1.21 (the
    NFL's press outs that turn inside 1.3 s); at 1.0 / 1.5 s every press row reads 1.2-1.7 / 0.8-1.4 (NFL 1.3-1.4 /
    0.9-1.3).
    off -- go 1.40 / 1.36, corner 1.75 / 1.86, hitch 3.20 / 2.85, drag 2.65 / 3.05 (picked 7%, was 25%), post 1.58 /
    2.09, slant 4.06 / 2.87, quick out 3.58 / 2.78, dig 1.31 / 2.74, square out 1.38 / 2.78, curl 1.62 / 2.85.
  - ⚠️ **Open.** (1) **Catch rates run high at NFL-like separation**: short routes caught 77-97% where the NFL's are
    40-70% -- the contest at the catch point, not the coverage. (2) Press quick out a yard loose; press go and corner
    tight late (0.6-0.9). (3) Off: the quick routes (slant, quick out) loose by a yard, the breaking intermediates
    (dig, square out, curl, comeback) a yard and more tight. (4) The shallow cross against off 5.5 yd at the throw
    (NFL 3.05). (5) Deep throws against off led 4-8 yd past a receiver who cannot run under them -- a passer item.

- **The catch-point contest** (owner, 2026-10-12, after the press corner). Reference: caught % on balls landing within
  a yard of the receiver by how far the nearest defender is from him at the landing (BDB 2026, 2023,
  `throw_scatter_2023`): 41 / 59 / 74 / 80 / 89 / 90 / 94% at 0-0.5 / 0.5-1 / 1-1.5 / 1.5-2 / 2-3 / 3-5 / 5+ yd.
  Engine side: the man drill's arrivals (scratch `contest.py`), and separation throw -> catch beside the NFL's
  (`bdb2026_man_separation`'s `sepCatch`).
  - **A defender reaching him while he secures it plays through his hands** (`hitAtTheCatch`, `CATCH_HIT_SECONDS` 0.7,
    `CATCH_HIT_DROP` 0.36, tilted by the hitter's ball skills). The contest counted a defender only with the ball
    inside his arm's reach the instant it arrived, so a corner 1-2 yd off changed nothing (94% caught, NFL 74-80).
    The drop runs from full for a man on him at once to none for one who needs the whole window, closing at his own
    speed (never slower than a reaching arm) to body contact; with a defender also at the ball, the larger of the two.
    After: 69 / 78 / 87 / 89 / 93 / 100% (NFL 59 / 74 / 80 / 89 / 90 / 94).
  - **Coverage in flight.** Separation at the catch was the bigger fault: the NFL's defenders close while the ball is
    in the air (off man 2.85 -> 1.98 on a hitch, 2.74 -> 1.90 on an in; press holds, 1.18 -> 1.35), the engine's
    opened (press post 1.25 -> 3.8, dig 1.44 -> 2.8, hitch 1.25 -> 2.5). Four fixes:
    - the trailing pace stays on through the flight until he plays the ball (off, he braked onto a point a stride
      ahead of the hip for the whole flight);
    - **he plays the receiver's hands** (`MAN_PLAYS_THE_HANDS`, `CoverMan.handsDue` / `_playsTheHands`): a corner who
      has not found the ball drives on his man once the man turns his head to it, a simple reaction later
      (`PRESS_KEY_SHARE`), and that is a new look at once;
    - a turned corner's stop read runs before the break branch, which caught a man coming back and left him turned;
    - feeling the break works in flight too.
    After: press hitch 1.26 -> 1.76, curl 1.40 -> 1.94 (NFL 1.12 -> 1.25), stick and the crossers hold.
  - **Seen on film, and corrected** (owner, 2026-10-12, the Drill Room's man drill: *"does the corner play the ball with
    their hands like the receiver does?"*). He does -- 10-12 of 30 man reps end broken up -- but the film drew only the
    receiver's hands, and run on past the arrival it showed the hit was wrong: `hitAtTheCatch` closed at the
    defender's own speed, so a corner trailing a receiver at the same speed "knocked it loose" from two yards and never
    arrived. It now closes at their RELATIVE speed, the arm covering the last of it (`armsOf`) at `HAND_SPEED`. That
    left the NFL's 1-2 yd catch rate unexplained (88-90%, NFL 74-80), and what is left is the receiver's:
    **`footstepsAtTheCatch`** -- a drop, not a break-up, nobody touched it -- `CATCH_FOOTSTEPS_DROP` 0.27 at the
    defender's shoulder, gone at `CATCH_FOOTSTEPS_YARDS` 4.5, steadied by his focus. After: 64 / 77 / 81 / 91 / 91 / 95%
    at 0.5-1 / 1-1.5 / 1.5-2 / 2-3 / 3-5 / 5+ yd (NFL 59 / 74 / 80 / 89 / 90 / 94).
    - The film: a break-up says how (`field.breakupHow`: at the ball, or knocked loose), the hands of whoever had the
      ball are drawn on it, and a knocked-loose rep runs on for the catch window so the corner is seen to arrive and
      get an arm in (`rakes at it`). The Drill Room's man drill: every route against press and off, drawn as the man
      table draws them. The original movement drills (cut, flip) are out of the room.
    - **He keeps his alignment, and he remembers his man** (owner: *"the corner starts the play away from the receiver
      and tries to get back to them at the start but overshoots and runs past"*). Lined up 4.8 yd inside his man (an
      NFL alignment -- 11% of off corners shade more than 2.5 yd), he sprinted to head-up at the snap, overran it as a
      shallow cross came under him, lost him behind his back and stood still with nobody in his picture. Now the shade
      he lined up with closes as his man runs (`MAN_KEEPS_SHADE`, over `MAN_SHADE_RUN_YARDS` 5) and a man out of sight
      is played where he was last seen, carried on (`MAN_REMEMBERS`, up to `MAN_MEMORY_SECONDS` 1.0). After, the
      contest curve 56 / 69 / 74 / 89 / 92% (NFL 59 / 74 / 80 / 89 / 90); man drill caught 73% overall.
  - **The receiver in flight, and the lead** (`tools/nfl_reference/bdb2026_receiver_flight.py`; engine side scratch
    `eng_flight.py`). The NFL's targeted receivers hold the speed they had once the ball is in the air -- medians at
    the release / over the flight / at the catch: go 7.4 / 7.9 / 7.5, post 6.7 / 6.9 / 6.8, corner 7.3 / 7.6 / 7.5, out
    6.1 / 6.4 / 6.4, hitch 3.6 / 2.5 / 2.6 -- and the ball is led to where that speed takes them (lead / flight: go 8.0,
    post 7.2). The engine's went flat out once they saw it (go 7.8 -> 9.6, post 7.8 -> 8.8), and the passer led them
    for it (`LEAD_TO_HIS_SPEED`, go 9.5, post 8.6) -- which is how the go drill got its overthrows, and why a corner
    trailing a deep route lost a yard a second in flight.
    - **He holds the speed he found it at** (`ROUTE_TRACKING_HOLDS_SPEED`, `RunRoute.cruise`): plus
      `ROUTE_TRACK_GAIN_YPS` (0.5), never capped under `ROUTE_TRACK_FLOOR_YPS` (4.5, so a comeback can still step to
      it). `LEAD_TO_HIS_SPEED` is OFF: the ball is led for the speed he is running.
    - After: go 7.8 / 7.7 / 8.2, corner 7.8 / 7.6 / 7.9, out 6.0 / 6.1 / 6.3; go flight 2.0 s (NFL 2.1), lead / flight
      8.1 (8.0). Go drill caught 90 / 85 / 74 / 52% at 10-20 / 20-30 / 30-45 / 45-70 yd (NFL open 89 / 81 / 70 / 37;
      was 93 / 85 / 58 / 42), 26% of the longest 3+ yd past him (NFL 33). Pitch and catch 83%. The contest curve:
      68 / 74 / 82 / 93 / 93% at 0.5-1 / 1-1.5 / 1.5-2 / 2-3 / 3-5 yd (NFL 59 / 74 / 80 / 89 / 90).
    - ⚠️ The comeback is caught 50% in the man drill (60% before; the NFL's hitch family 66%), the stick 28% (as
      before); the deep route stems still run ~1 yd/s over the NFL's (post 7.8 at the release, NFL 6.7).
  - **The corner on inside breakers** (2026-10-12). Separation at the throw is the NFL's; the flight is not (press
    post 1.2 -> 3.4, dig 1.4 -> 2.5, slant 1.5 -> 2.6; NFL 1.0-1.4). In the trace the corner turns through the break
    at the receiver's own rate (~50 deg/s at 7.5-8 yd/s) but 0.15-0.25 s behind him, and to close he has to turn
    HARDER than the man he chases -- which at full speed his grip will not give, and nothing slows him to turn tighter.
    - **Kept:** on a man running across the field he trails in his wake, not a body to the side of his line, which on a
      dig is a yard over the top (`MAN_HIP_BY_LINE`; dig 2.72 -> 2.48, post 3.55 -> 3.34).
    - **Tried and out:** curve steering for the turned corner, as receivers have (square out 2.6 -> 5.2-6.3 yd: a curve
      holds him to a gradual turn where steering at a point lets him plant); leading his man round the turn read off
      his heading between looks (no measurable change); a wider "feels the break" range (none).
    - **Tried 2026-10-12, both out.** (a) **A pursuer plants to turn** (the corner capped at the speed his grip turns
      the angle he wants in a hard cut's 0.6 s): WORSE, and monotonically so -- the harder the plant the more he lost
      (post 3.1 -> 3.6 / 3.9 at 0.6 / 0.35 s, dig 2.6 -> 2.9 / 3.4; at 1.0 s no change). A trailing man cannot make up
      ground by slowing while the man he chases does not. (b) **The deep route pace** at 7.0 (from 7.8), probed: the
      corner route 2.9 -> 1.6 and the post 3.1 -> 2.9, but the slant and the dig -- already on the across pace -- did
      not move, so pace is not the cause either. Next: read the NFL's corner in flight the way the receiver was read
      (`bdb2026_receiver_flight`): his speed and line against the receiver's from the throw to the catch.
    - The two ways that were on the table: (a) **a pursuer plants to turn** -- the mover brakes a man whose wanted direction is
      beyond what his grip turns at speed, so he can cut inside a curve rather than run its outside; (b) **the deep
      route pace**: the engine's receivers carry 7.8-8.0 yd/s through a post or corner where the NFL's targeted ones are
      at 6.7-7.3 (`bdb2026_receiver_flight`) -- a faster man on the same lag opens more per second. ROUTE_PACE_YPS was
      fitted on 2021 free releases; re-reading it on 2023 targets moves every route calibration.
  - **The corner was not slow; the ball was early** (2026-10-12; `bdb2026_corner_flight`, `bdb2026_break_reaction`,
    `bdb2026_release_timing`). In flight the NFL's man runs within ~18 deg of the catch point and turns only 14-23 deg on
    an inside breaker -- he is already headed there at the throw -- where the engine's turned 22-57. Against the
    break itself the engine's corner turns as fast as the NFL's (half the receiver's angle in 0.1-0.2 s, both). What
    differed is the throw: the NFL's passers let a short breaker show its turn and throw 0.3-0.4 s after it (slant
    +0.3, in +0.4, out +0.4; post -0.1 and corner 0.0, on the break; hitch -0.2, ahead of the stop), and the engine's
    threw on it (slant +0.1, dig 0.0, square out 0.0) -- so the corner had made 0.16-0.49 of the turn at the throw
    against the NFL's ~1.0, and made the rest in the air.
    - **The passer reads a cross-field break once it has turned** (`PASSER_SEES_THE_TURN`, `RunRoute.turnsAcross` /
      `hasTurned`): a timing route breaking in, out or across counts as shown when half his speed is across the field,
      not when the break begins. Tracked routes (post, corner) are not touched. After: slant +0.4, dig +0.4, quick out
      +0.4, square out +0.3; corner turned by the throw 0.49 -> 0.86 (slant press), 0.16 -> 0.52 (dig). Press, throw ->
      catch: dig 1.92 -> 1.83, square out 2.16 -> 1.33, quick out 1.92 -> 0.89, slant 1.81 -> 2.37 (NFL 1.18 -> 1.35,
      1.26 -> 1.67, 1.41 -> 1.20). Pitch and catch 84%.
    - **A stop route is read before it stops and thrown as he plants** (`PASSER_THROWS_THE_STOP`; `_hasShownRoute`,
      `_onTimeRelease`, `RunRoute.stopsAtBreak`). Read only once he had stopped, the ball could not leave before the stop
      plus the throwing motion (hitch +0.2, curl +0.3, comeback +0.2, stick +0.7). The passer knows where it stops: the
      route is shown once the stop is a look, the motion and `PASSER_STOP_LEAD` (0.2 s) away, and the ball goes out that
      far ahead of it, hung until he has turned (never past `PASSER_STOP_MAX_FLIGHT`, 1.2 s). After: the family -0.25 s
      (p25/p75 -0.4 / -0.1; NFL -0.2, -0.4 / +0.1); press hitch 0.67 -> 1.23 yd throw -> catch, caught 53% (NFL 1.12 ->
      1.25, 48%), curl / comeback / stick 1.0-1.5 at the catch; pitch and catch 84%. Off coverage the hitch goes out
      with the corner 4.0 yd off -- see the next item: against the hitches it should be read beside, that is the NFL's.
    - **The off corner reading the stop as it begins: tried and reverted** (2026-10-13; `MAN_KEYS_THE_STOP`, `FieldState._keysTheStop`,
      `MAN_STOP_KEY_SHARE` 0.8). ⚠️ **The 2.85 was the wrong reference.** It is the whole NFL hitch family -- 9 yd deep at
      the median, curls in it, often thrown after the corner has driven -- and the engine's hitch stops at 5.5 yd and is
      thrown 0.14 s before it. NFL off hitches stopping inside ~6 yd (`bdb2026_man_separation`, `turnRun` <= 6.5, n 96)
      thrown 0.05-0.25 s before the stop are 3.52 yd off at the throw (n 18), thrown on it 4.01 (n 15); the engine's
      3.96 sits there. What was off was the corner's timing: re-reading every reaction (0.33 s at instinct 80) he saw
      his man at 91% of his speed, then stopped, and backpedalled at 3 yd/s through the braking. Square and keeping his
      cushion, his one man sinking to `MAN_STOP_KEY_SHARE` of the speed he showed is a simple key: a new look at once
      (no sooner than `PRESS_KEY_SHARE` of a reaction after the last), and that look reads the stop as begun. Off hitch,
      engine before / after (NFL, stop inside 6 yd): giving 0.83 / 0.53 yd/s at the stop (0.18), drives 0.3 / 0.3 s
      after it (p75 0.4 -> 0.3; NFL 0.1), sep at the throw 3.96 / 3.96, at the catch 3.11 / 2.96 (2.98). Man table: every
      press row identical; off square out 1.89 -> 1.56 at 3.0 s and caught 47% -> 37%, curl 2.00 -> 1.94, nothing else
      moved. ⚠️ **Reverted (owner, 2026-10-13)**: a trigger added to fix a behaviour -- what a corner reads, and when, is
      the corner's to choose from what he sees (see *Skills for the passing game*). The finding stands: against
      hitches of its own depth and timing the off corner is where the NFL's is at the throw; what differs is his braking
      (giving 0.83 yd/s at the stop, NFL 0.18; driving 0.3 s after it, NFL 0.1).
    - **Crossers and flats are released on time in a real play** (2026-10-13, `tools/nfl_reference/sim_release_timing.py`:
      the release against the break on full real-roster plays, `realroster_check.buildPass`, by the NFL's own
      `timing()`). The 0.4-1.0 s after the break they read was the drill's: a drill has one receiver, so every route is
      the first read, and these rarely are. In the game's progressions they come out when the NFL's do -- targeted wide
      receivers, 1,500 plays, after the break p25 / p50 / p75: crosser 1.35 / 2.00 / 2.60 (NFL 1.70 / 2.10 / 2.60),
      thrown 2.5 s (NFL 3.0); the early tail is the Crossers concept reading its drag first (26 of 41 drags, out at
      1.9 s). ⚠️ **Release timing is measured there now, not in a drill.** Seen on the way, both open: (a) a wide
      receiver's flat goes 2.0 s after its break (NFL 1.4, n 23) -- but it breaks at 1.7 s and 2 yd upfield where the
      NFL's turns out at 0.5 s, which is the route's shape rather than the passer; (b) the whip, mapped to FLAT
      (`ROUTE_START`), is 212 of 1,500 targets -- 14% of all throws, always the Whip concept's first read -- and goes
      0.4 s after its break, the NFL out's 0.4.
    - **The dig and post break on time for their depth** (2026-10-13). The 0.3-0.4 s was against every NFL in and post;
      the engine's dig breaks at 11.7 yd and its post at 14.6, and the NFL's at those depths (`bdb2026_release_timing`,
      by `breakRun`) break at 2.6 s (dig, 11-13 yd; engine 2.7-2.8) and 2.9 s (post, 13.5-15.5 yd; engine 2.9), the
      slant at 4-5 yd at 1.6 (engine 1.7). The NFL's press samples cannot settle it: their break is read off the inside
      release (press IN turns at 3.7 yd median, p25 0.9).
    - **A corner feeling a route that curves as it curves: tried and reverted** (`MAN_FEEL_DEGREES` 15 -> 6). Against press every breaker
      opened from the break to the throw where the NFL's hold (`bdb2026_break_reaction`, engine / NFL: slant 1.31 ->
      2.08 / 1.34 -> 1.39, in 1.31 -> 2.05 / 1.19 -> 1.12, out 1.31 -> 2.20 / 1.18 -> 1.26), the NFL's man having made
      0.96-1.14 of his man's turn by the throw and the engine's 0.55-0.79. In the trace (press post) the corner lagged
      the curve 20 degrees through the flight: a route run as a curve turns ~50 deg/s, so 15 degrees was felt a
      reaction apart at best, and by then he was outside the 2.2-yd range. ⚠️ The ANGLE is the lever, not the range --
      a wider range was tried last session and did nothing, and 4.0 yd measured the same again; 10 / 6 / 3 degrees swept,
      6 takes nearly all of it. Press, separation at the catch, 15 -> 6 (NFL): slant 2.33 -> 1.96 (1.20), dig 1.94 ->
      1.23 (1.35), quick out 1.05 -> 1.35 (1.67), square out 1.10 -> 1.29 (1.67), corner 2.18 -> 1.57 (1.50), post 3.51
      -> 2.51 (1.05), go 1.41 -> 1.31 (0.97), seam 1.46 -> 1.29 (0.97); catch rates move inside the noise (60 reps a
      row). Off: dig 2.15 -> 1.77 (1.90), post 2.76 -> 2.19 (2.22); curl 1.67 -> 1.44 and comeback 1.61 -> 1.34, which
      were already under the NFL's 1.98. ⚠️ **Reverted (owner, 2026-10-13)**: tuning a trigger's number until a table
      matched. The finding stands -- every press breaker opens from the break to the throw, the corner lagging a curving
      route ~20 degrees -- and is for the corner's coverage direction to answer (*Skills for the passing game*).
    - **The post runs fast; a post-only pace was tried and taken out** (2026-10-13; measured on full real-roster plays
      by `tools/nfl_reference/sim_receiver_flight.py`, the engine side of `bdb2026_receiver_flight`). On the vertical
      pace the targeted post releases at 7.80 yd/s and runs 7.90 / 8.05 in flight / at the catch, against the NFL's
      7.15 / 7.06 / 6.76 (n 624) -- the NFL's corner runs further than his man in flight (7.28 yd to 7.03) and still
      closes, the engine's has nothing to close with. ⚠️ **The vertical pace itself is right**: crossers on it release at
      7.71 (NFL 7.85) and run 7.85 (7.86). A pace for the post alone (`ROUTE_PACE_POST_YPS`), arms 7.8 / 7.0 / 6.8 over
      4,000 plays (posts n 62-68) and the man drill (60 reps): release 7.80 / 7.03 / 6.85 (NFL 7.15), flight 7.90 / 7.28
      / 7.15 (7.06), caught 85 / 85 / 84%; press post throw -> catch 1.27 -> 2.51 / 1.18 -> 2.23 / 1.13 -> 2.00 (NFL
      1.16 -> 1.05), off 1.18 -> 2.19 / 1.22 -> 1.83 / 1.21 -> 1.64 (2.09 -> 2.22); nothing else moved. ⚠️ **Out (owner,
      2026-10-13: *"it feels weird to have a special rule for one route. I dont want to be adding rules to fix
      behavior"*).** It closed a quarter of the press post's gap by naming the route; why a post is run slower than a
      crosser has to come out of something every route already has (the break it is set up for, what he is reading),
      not a number per route. He also gains in flight (7.80 -> 8.05; NFL 7.15 -> 6.76): `ROUTE_TRACK_GAIN_YPS` 0.5,
      shared by every tracked route.
      - ⚠️ **The corner's pace cannot be read yet**: on full plays the engine throws its corner (and go) routes at
        1.55-1.9 s against the NFL's 2.5-3.0, still in the stem; the NFL's corner runs faster than its post (7.43 /
        7.57). ⚠️ **The early deep throw is the bigger finding** and is open: corner thrown at 1.55 s, go 1.80 s,
        flights 1.1-1.25 s (NFL 1.9-2.1).
    - ⚠️ Open: the press post still opens in flight (3.5 at the catch with both reverted, NFL 1.05): the pace above, and to the side --
      the corner trails 1.8-2.2 yd outside where the NFL's ends in his wake (side -0.78 -> -0.09). Probed:
      the hands phase off, 3.37 -> 3.04 (turning onto his man from outside costs him speed). The press slant still opens
      a little (1.49 -> 1.96, NFL 1.41 -> 1.20); press dig caught 55% (NFL 40%).
  - ⚠️ **Open.** (1) Routes that run away across the field in flight still open: press post 1.25 -> 4.0, dig 1.44 ->
    2.8, square out 1.27 -> 2.9, slant 1.52 -> 2.6 (NFL hold at 1.0-1.7). The receiver goes flat out to a ball led
    well ahead of him (to 9 yd/s on a square out) while the corner, off a turn and on the outside of the curve, builds
    speed slower. Wants the receiver's in-flight speed and the passer's lead read against the NFL. (2) Route-level
    catch rates stay high (77-100% on short routes, NFL 40-70%) mostly through (1). (3) Off: picks on near balls 7%
    (NFL 3-4%).

## Skills for the passing game: directions on the basic movement skills (owner, 2026-10-13)

*"The goal is to model and train skills. So receivers know how to run routes, and their movement skill makes them run
those routes correctly. The corner cover skill is trained using the basic movement skills"* and *"position specific
skills are just directions on how to use their attributes and basic movement skills"*. Written after a day of the
opposite (2026-10-13: a trigger for the off corner's stop read, a trigger's angle tuned to a table, a pace for the post
alone -- all reverted, findings kept above).

**So there is no route decider and no coverage decider.** There is one set of movement skills every player has, and a
position adds three things: a **direction** (what he is trying to achieve, from the play), **how it is scored** (the
value currency) and **which attributes weigh in**. Carry and Tackle (`football_skills.py`) already have this shape --
both move with the forecast's plans and choose by `value`; a route and a man coverage are two more directions on the same
legs and eyes. Nothing in them names a route.

### The basic movement skills (shared)

| Skill | What he can do | Where it lives |
|---|---|---|
| Get there by a time | bend, brake then bend, turn at once -- the soonest way to a spot | `forecast.reachTime` / `_plans` (built) |
| Stay with a moving man | the soonest point on his path, with an offset | `forecast.interceptTime` (built) |
| Hips | held (backpedal, shuffle) or open (turn and run); the flip is comparing the two | `reachTime(hips='best')` (built) |
| How hard | how much of his limit he uses; past it, he slips or falls | `push`, balance (built, **off**) |
| Read | what he sees, how wrong, how late | the Picture, reaction, read error (built) |

### A receiver's direction: be open where and when the passer expects him

- **From the play**: the route (stem, break point and direction) and the moment the passer will look for him. Coaching,
  so a prior his discipline weighs, never a script.
- **Scored by** the window he gives the passer at that moment against the man on him, as he forecasts that man: what a
  throw arriving there then is worth.
- **His choices**: how fast he runs the stem, where he plants and how hard he breaks -- all within what his body allows.
- **Attributes**: route running (how close to the spot and the time he gets), agility and grip (how sharp a break), push
  (how near his limit), instinct (reading the man's leverage), speed (what he has to sell vertical with).
- **What it should produce, to be checked not fitted**: a post run under control (a faster stem buys separation the break
  gives back, and over-speed into the cut costs balance) where a crosser, with nothing to break off, runs flat out -- the
  0.7 yd/s gap measured above (`sim_receiver_flight`), with no pace per route.

### A corner's direction (man): be able to get to any ball thrown to his man

- **From the play**: who his man is, and the technique (press or off, his leverage) -- coaching, weighed by discipline.
- **Scored by** what a throw to his man would be worth now: for the places a ball could arrive in the next second or
  so, can he be there no later than his man (`reachTime` for both). He minimises it, as a tackler minimises the runner's
  yards.
- **His choices**: where to be and how fast (the cushion and the hip fall out of this), hips held or open (he flips when
  held can no longer keep up), when to drive (a man stopping makes the ground in front of him the ground that matters).
- **Attributes**: instinct (how late and how wrong he sees a stop or a break), vision (whether he finds the ball), speed,
  agility and push (the body), discipline (technique against his own read), ball skills (the catch-point contest, built).
- **What it should retire**, once it holds in the man drill and on full plays (removed, not left off): the 14 `MAN_*`
  switches in `field_state.py` (the hip and its side, matching speed, reading the stop squared and turned, feeling the
  break, remembering his man, keeping his shade, the off squeeze, playing the hands, flipping on the threat...) and
  `CoverMan`'s cushion arithmetic.

### A movement a position needs is trained as a movement first (owner, 2026-10-13)

*"If a position skill needs a certain type of movement, that needs to be trained at the base movement skill level so the
position skill can use it."* The direction only chooses among movements the body already does right; it never makes up
for one it does wrong. What the two passing directions ask of the movement layer, and the drill that trains each:

| Movement | Who needs it | What is off today | Drill |
|---|---|---|---|
| Backpedal, then plant and drive forward | the off corner on a stop | still giving 0.83 yd/s at the stop and coming forward 0.3 s after it (NFL 0.18, 0.1) -- and the direction cannot help that if the plant itself is slow | **to build**: a backpedal-and-drive drill, a man backpedalling at a cushion who drives on a cue; checked against the NFL's off corner (`bdb2026_man_separation.breakReport`) |
| Flip the hips and run | the corner on a vertical | -- | the flip drill (`drills.flipConfigs`, built, out of the Drill Room) |
| Turn with a man who curves, a step behind him | the trailing corner on a post or a dig | lags the curve ~20 degrees through the flight | **to build**: a trail drill -- a man running a curve, a follower a step behind; `bdb2026_break_reaction`, `_corner_flight` |
| Choose the speed for a cut that is coming | the receiver into any break | the post runs 0.7 yd/s over the NFL's stem with no cost to it | the cut drill (`drills.cutConfigs`, built) -- once overspeed into a cut costs balance |
| Cut / break | the receiver | -- | the cut drill (built), route breaks on air (`pass_drills.py`) |

So the order is: the movement drills, then the directions on top of them.

- **The off corner against a man who stops** (2026-10-13, follow corner). Two changes kept, one off:
  - **A cushion is kept against a man running at him**: it shrinks with the share of his speed his man still has (his
    speed now against the fastest he has seen him run) -- 1 while his man gets going, 0 stopped.
  - **He turns when he cannot hold his SPOT at a backpedal**, not his man: with a cushion giving way the spot moves at a
    fraction of his man's speed. Off, at the catch: quick out 2.85 -> 2.22 (NFL 2.54), square out 2.58 -> 2.09 (2.54),
    curl 3.98 -> 3.47, comeback 4.04 -> 3.55, hitch 3.73 -> 3.49, dig 3.90 -> 3.25 (NFL 1.9-2.0).
  - **Keyed by sight, built and OFF** (`MAN_KEYS_BY_SIGHT`): `feelsHisMan` by sight of the man he follows, at any
    distance in his picture, as well as by feel within a stride. Mixed: off hitch 3.49 -> 3.04, curl 3.47 -> 3.29,
    press curl 2.15 -> 1.79, off slant 2.92 -> 2.50; off go 2.57 -> 2.83, seam 3.01 -> 3.52; the old corner off slant
    2.46 -> 1.98, post 2.79 -> 2.16, go 1.09 -> 1.68; 0.035 -> 0.065 ms a look (checked every step).
  - **He turns when his man is about to get on top of him, not before** (owner, from film: *"the corner turns from
    their backpedal with the receiver still mostly in front of them, so they assume the longer route before the
    receiver even gets past them"*). In front, square, he backpedals at his pace and turns once his man would close
    what is left between them in his reaction and half a hip turn (`turnRateOf`). Rep 13 (off hitch) never turns, 2.32
    at the catch; rep 15 (off curl) turns with his man 0.9 yd short of him, broken up. Table at the catch: off dig 3.25
    -> 2.96, slant 2.92 -> 2.58, press post 3.39 -> 2.84, curl 2.15 -> 1.78; off stop routes about the same (3.4-3.6),
    off seam 3.01 -> 3.27. ⚠️ On the off stop routes he is now TIGHTER than the NFL at the throw and looser at the
    catch (hitch 2.56 -> 3.42, curl 1.62 -> 3.40, comeback 1.47 -> 3.62; NFL 2.85 -> 1.98): the NFL's is still ~2.8 off
    and square when it is thrown, so he can drive; ours has given up his cushion and is moving with his man.
  - **In flight he faces the point he is going to** (owner, rep 13: *"he turns right after the ball comes out"*). His
    hips left to follow his feet, an off corner still braking out of his backpedal swung round to face down the field
    with the ball and his man in front of him. Rep 13 now stays square and attacks it (2.32 at the catch); the table is
    neutral to better (off seam 3.27 -> 2.60, press square out 1.84 -> 1.47).
  - **Short of his spot he runs a little faster than his man, past it a little slower** (owner, reps 19 old and new:
    *"the only real difference is in the old coverage the corner is able to slow down quicker"*). Paced on how far he
    was from his spot, never which side, a corner already in front of his man sped up to 8.1 yd/s against his man's 7
    and could not stop for the comeback; the old corner, paced against his man, was at 4-5. Signed along his man's way.
    Rep 19: 4.37 -> 1.49 at the catch (old corner 1.92). The table within noise (off curl 3.39 -> 3.11, hitch 3.42 ->
    3.28, comeback 3.55 -> 3.80; press comeback 2.64 -> 2.33, press post 2.91 -> 3.56).
  - **His eyes, and playing the ball and his man together** (owner, go 25: *"the corner is running ahead of the
    receiver and as far as I can tell isnt even looking at the receiver or back at where the ball is coming from"*;
    then *"ideally the corner is playing both the ball and the receiver ... while tracking the ball they should also be
    staying close to the receiver and continuing to follow"*). `CoverFollow.look`: his eyes on his man as far as his
    head turns, on the ball once he plays it. Square he sees the throw; turned, he looks for it only ON TOP of his man
    (in phase) and with it in front of his eyes (`seesPoint`) -- out of phase he plays the hands. With the ball he
    follows his man as his man goes to it (his man's way = the way to where it meets him) and goes to the ball itself in
    its last reaction. At the catch: off go 3.03 -> 1.53 (NFL 1.04), off seam 3.59 -> 1.81 (1.04), press quick out 1.80 ->
    1.17; rep 25 5.6 -> 2.85. ⚠️ Short off routes worse: quick out 2.14 -> 2.95 (2.54), drag 2.54 -> 2.92 (1.77), shallow
    cross 2.69 -> 3.15, flat 3.48 -> 4.56. Tried and out: no cushion once it is thrown (quick out 3.73); "go to a ball he
    can reach, else follow" (lost the deep gains -- he goes for a deep ball he misreads). Looked at on film next.
  - **Across the field there is no cushion to wait on** (owner, drag 5: *"the corner doesnt line up right on the
    receiver, it moves closer but is still on the outside and the receiver cuts inside"*). His turn read only a man
    coming at him down the field; against a drag crossing away he stayed square, shuffling at his comfortable pace while
    his man crossed at 6-7. A man getting away from him across the field faster than that, he turns and runs with. Off
    at the catch: drag 2.92 -> 2.02 (NFL 1.77), quick out 2.95 -> 1.75 (2.54), post 2.98 -> 2.47, dig 2.79 -> 2.59; nothing
    worse. Rep 5 itself stays loose: lined up 4.3 yd outside (an NFL alignment, a wide one), and the drill throws drags
    at 1.86 s (NFL 2.9; on full plays they come out on time), before his man has got away from him.
  - **Two of the old corner's behaviours, adapted as where his spot is** (owner: *"are there any behaviors from the old
    corner that can be adapted?"* -- the old corner is better by 0.5+ yd at the catch on press dig, press comeback, off
    curl and off comeback). Kept: **in his man's wake on a man running across the field** (from `MAN_HIP_BY_LINE`:
    `FOLLOW_HIP_BY_LINE`, the side offset as much of `MAN_HIP_YARDS` as his man runs down the field) -- press slant 1.98 ->
    1.58 at the catch (NFL 1.20), square out 1.50 -> 1.25, seam 1.71 -> 1.48; press curl 1.79 -> 2.04. Tried and out:
    **drive on a man coming back** (from `MAN_TURNED_READS_STOP`): "coming back" (his man's motion toward him) is also a
    dig, an out or a corner breaking toward his side -- press dig 3.05 -> 4.85, square out 1.50 -> 3.09 -- and the off
    comeback and curl did not move (their ball is usually in the air by then). Mean error at the catch over 28 rows:
    0.72 -> 0.69 yd, within 0.5 yd of the NFL 11 -> 13 (old corner 0.56, 17).
  - **Turned, the cushion he has is the one he keeps** (`FOLLOW_KEEPS_CUSHION`). Traced, the eight worst off comebacks
    (5-7 yd at the catch) were one story: squeezed to ~1 yd, turned, he sprinted away from his man to rebuild the 2-yd
    cushion -- 8.5-9 yd/s against his man's 6-6.5 just as the comeback braked -- and was 3-5 yd past him at the stop.
    A cushion is ground given, never taken back. Off at the catch: comeback 3.70 -> 2.45 (NFL 1.98), curl 2.96 -> 2.28,
    post 2.47 -> 1.86, dig 2.59 -> 2.17; quick out 1.75 -> 1.42 and square out 2.34 -> 1.46 now TIGHTER than the NFL (2.54).
    Mean error at the catch 0.69 -> 0.65 yd, within 0.5 yd 13 -> 16 of 28 (old corner 0.56, 17). Left: on the worst
    comebacks he is still 0.5-1.5 yd/s faster than his man at the throw, now from the turn itself.
  - **Turned, he plays his man's hip** (`FOLLOW_TURNED_TO_HIP`; owner, the Drill Room, table rep 9897: *"the follow
    seems to be leading the receiver instead of trying to stay with them, they get in front and essentially allow the
    receiver to break at any time"*). Turned but still "in front", he aimed a reaction ahead of his man plus what was
    left of the cushion, so he led every route and never took the hip. The cushion is a backpedal technique; turned, he
    trails. It is the Cover 1 technique -- help over the top -- and the NFL's default: of man coverage in BDB 2023, 79%
    is Cover 1, 6% Cover 2 man, 15% Cover 0; on go/post/corner the defender is over the top at the throw 28% of the time
    in Cover 1, 7% in Cover 2 man, 46% in Cover 0. Off at the catch: comeback 2.45 -> 1.48 (NFL 1.98), go 1.54 -> 1.25,
    stick 1.62 -> 1.14; the table reps 9527/9083/9120 4.7/3.4/3.3 -> 2.3/1.4/1.2. ⚠️ Worse on routes breaking inside:
    post 1.86 -> 2.52, dig 2.17 -> 2.70, slant 2.21 -> 2.54 (the side he latches when he turns, untraced); mean error at
    the catch 0.65 -> 0.70 yd, within 0.5 yd 16 -> 13 of 28. Left with the corner (owner: *"we can also leave this where
    it is and build out safety skills"*): which side he plays, and a Cover 0 "no help" call (on top, cushion).
  - ⚠️ What is left on the off stop routes (1-1.5 yd looser than the NFL at the catch) looks like his speed, not his
    perception: at curl depth the cushion is at its floor, he is turned and running at his man's 6-7 yd/s, and cannot
    stop in time whatever he sees; the NFL's is nearly square, giving under 1 yd/s at the stop. To be looked at on film.

- **Feeling a man change his motion, a movement skill** (2026-10-13; `field_state.feelsHisMan`, `MAN_FEELS_SPEED`). The
  feel within a stride (`MAN_FEELS_THE_BREAK`) caught a turn, not braking. Now one test: his man's velocity against the
  one he last read, by more than a 15-degree turn at the same speed would change it (2 sin 7.5 = 26%) -- a turn feels as
  before, braking from 7 to 5 now does too. Owner: *"the purpose of having these rules live at the movement layer is so
  we can re-use them for other position skills"* -- any job that names the man it follows (`mark`) and keeps what it last
  read of him (`feltV`) gets it; today the man-coverage corners. Trailing drill, stops at 5 yd/s: lag 0.31 -> 0.06 s,
  1.40 -> 0.46 yd past him (comeback 3.09 -> 1.35); at 7, 2.42 -> 2.27 (he aims a reaction on at his man's current
  velocity, past a man still braking). Man table at the catch, follow corner: press curl 3.12 -> 1.78 (NFL 1.25),
  comeback 3.01 -> 2.64, dig 3.50 -> 3.11; off unchanged (more than a stride off). Old corner: small, toward the NFL
  (press corner 2.50 -> 2.00).

- **The trailing drill, built** (2026-10-13; `drills.trailDrill`, in the Drill Room). The follow corner on his man's hip,
  turned and running with him, against a leader who at 1.0 s stops, comes back, or cuts 45 / 90 deg toward or away from
  him, at 5 and 7 yd/s. Cuts -- half his man's turn made (NFL man corners 0.1-0.2 s after, `bdb2026_break_reaction`):
  toward him 0.12-0.25 s, away 0.25-0.38 (and 1.6-2.1 yd off a second later; toward, 0.7-0.9). Stops: his man brakes to a
  stop in 0.56 / 0.88 s; he sheds half his speed 0.31 / 0.19 s after that -- about half a second behind his man's
  braking -- and runs 1.4 / 2.4 yd past him (comeback 3.1 / 3.5). He re-reads once a reaction; feeling the break (within
  a stride) catches a turn, not a change of speed.

- **Backpedal and drive, built** (2026-10-13; `drills.backpedalDrill`, in the Drill Room; NFL reference
  `tools/nfl_reference/bdb2026_backpedal_drive.py`, whose `plant()` measures both). A corner backpedalling square at
  1.5-4.5 yd/s is told to drive -- no read, the movement alone. The NFL side: 212 off-man corners on targeted WRs who come
  out of a square backpedal into driving (the read is in theirs; it cannot be taken out of tracking). Medians, engine /
  NFL, from where he starts to brake:

  | backpedal | to stopped | braking rate | stopped to driving |
  |---|---|---|---|
  | 1.5 yd/s | 0.3 / 0.5 s | 4.8 / 2.7 yd/s^2 | 0.1 / 0.2 s |
  | 2.5 | 0.4 / 0.7 | 6.2 / 3.9 | 0.1 / 0.2 |
  | 3.5 | 0.6 / 0.7 | 5.9 / 4.9 | 0.1 / 0.2 |
  | 4.5 | 0.7 / 0.7 | 6.5 / 6.0 | 0.1 / 0.1 |

  ⚠️ **The plant is not slow; it is never gentle.** From a fast backpedal the engine's is the NFL's. From a slow one he
  brakes at his limit (grip x push, 6.8 yd/s^2 at 0.85 -- push 0.85 and 0.95 measure the same at 0.1 s) where the NFL's
  corner brakes at about half of it and takes 0.5-0.7 s to stop whatever his speed. Coming forward out of the stop he
  launches at 13.5 yd/s^2 (the forward launch, traced), above the ~9-10 the envelope puts any player at (`bdb_envelope`).
  ⚠️ **So the off corner's lateness at a stop in the man drill (driving 0.3 s after it, NFL 0.1) is not his plant** --
  the plant is quicker than the NFL's -- it is when he starts it: the NFL's starts braking before the stop and brakes
  gently. That is the coverage direction's to produce (the race: ground in front of a man who is stopping is where a
  ball would go). Open at the movement level: nothing chooses a plant gentler than the limit, and the forward launch out
  of a stop is above the envelope.

### What has to be true first (the order above: don't build a skill on an unsettled layer)

1. **Balance -- verified 2026-10-13, and it is two things.** Movement balance (overspeed into a cut fills a meter,
   slips, falls) is what makes a fast stem into a break cost something. The tackle that runs on that meter
   (`BALANCE_TACKLE`, on wherever balance is) is where the trouble is, and it has its own switch:
   - **Drills** (`sim_contact_break`, every tackle-type drill x 20 seeds; first man to reach the carrier makes it,
     balance on / off, NFL): front 83 / 92% (70), side **45** / 67% (79), behind **41** / 64% (85). On, the carrier tears
     out of the grip from the side and behind -- tackle drill 33 / 38%, run drill side 35%, behind 0 of 40. The front is
     too high either way, in every drill including the alley (87-94%).
   - **Full plays** (`sim_after_contact`, 600 dropbacks, tackled catches; off / on, NFL): yards after first contact p50
     2.6 / **1.3** (1.4), mean 3.75 / 3.10 (2.05); seconds to the tackle p50 0.8 / **0.3** (one-defender NFL 0.6); one
     defender within a yard 60 of 215 / 132 of 188. On, the yards are the NFL's but the tackle comes in half the time
     and almost always from the first man.
   - So: **movement balance can come on for the movement and passing drills without the balance tackle**, and the
     tackle stays as it is in games until the tackle is worked on separately. Open for the owner.
2. **A value for a throw: the race first** (owner, 2026-10-13). For the places a ball could arrive to his man in the
   next second or so, who gets there first (`reachTime`, both men). Catch chance and yards come later.
3. **The forecast deciding**, not alongside the old predictors (Order item 1, still to do).
4. **The old switches keep running until the new skill works** (owner, 2026-10-13), then come out together.

### The coverage race, first version (2026-10-13; `football_skills.CoverRace`, the man drill with `FLOOS_COVER_RACE=1`)

Every look the corner scores each of 16 headings, and holding, by how much later than his man he would be at the worst
of the places a ball could meet him (where the man can be in 0.5 / 1.0 / 1.5 s, every way he could go; `reachTime` for
both, his hips whichever is sooner), projected one reaction down the option. Ball in the air: `CoverMan`'s ball and
hands, unchanged. The old corner stays the default.
- **Unweighted, he squats.** The worst places are the short ones -- his man stopping or turning back -- so he sits on
  him: off slant 1.96 yd at the throw (NFL 2.87), off go given up (2.24 at the catch, NFL 1.04); caught 57-87%.
- **Weighted by yards downfield (owner)** -- his lateness to each place times its yards past the line
  (`RACE_BY_YARDS`, floor 1) -- **the cushion comes out of it**: off, at the throw, slant 2.79 (NFL 2.87), hitch 2.75
  (2.85), quick out 2.32 (2.78), no cushion rule anywhere. **After the throw it comes apart**: at the catch, off hitch
  4.33 (NFL 1.98), curl 3.05 (1.98), go 2.72 (1.04), press go 3.13 (0.97); caught 57-90%, few broken up. Until he finds
  the ball or sees the hands, he goes on hedging against every place -- his man stopping, coming back -- with the ball
  already on its way to one of them. Press post 2.19 and press dig 1.91 at the catch are the only rows better than the
  old corner's.
- Tried and out: looking 2.5 s ahead with ties broken by the mean lateness -- no better (`FLOOS_RACE_TIMES`,
  `FLOOS_RACE_TIE_MEAN`, off by default).
- **In flight, the same race** (`RACE_IN_FLIGHT`): once he knows it is thrown, the places are where it can meet his
  man -- along its path as he reads it (`perceivedArrival`) if he sees it, square or turned with the vision for it;
  his man's line at his man's speed (or where he stands) once his man's head tells him (`handsDue`). The old ball /
  hands phases are not used by `CoverRace`. Holding is braking to a stop: aimed at the ground under him the body
  stopped him in one step and left his running velocity stale (⚠️ open in the body layer, `Actor.moveToward`, for
  every objective whose target is the spot it stands on). Options that tie over one look go to the one headed for the
  place he is latest to. At the catch (30 reps, +-0.5): off go 2.72 -> 2.43 (NFL 1.04), off seam 3.21 -> 2.61, press
  drag 2.23 -> 1.69 (1.58); off hitch 4.33 -> 4.79 (1.98), off comeback 2.62 -> 3.40; caught 53-87%.
- ⚠️ **The worst place is the wrong score for anything that stops or comes back.** As his man sinks to a hitch the
  corner runs on deep -- a stopped man can still go deep, and deep is where the yards are -- so he never commits to
  the stop and is five yards off going the wrong way when it is thrown short. The NFL's corner takes that risk because
  the ball is far likelier at the stop. Next: the likelihood of each place, not just its worst case.

### Man coverage, simply: follow him, then play the ball (2026-10-13; `football_skills.CoverFollow`, `FLOOS_COVER_FOLLOW=1`)

Owner: *"would it be better to just have the corner follow the assigned receiver as best as possible and then play the
ball once its in the air?"* and *"once we put all 22 players on the field ... everything can happen fast, so that will
probably mean simplifying things down so that it looks like football even if the numbers they produce dont exactly
match NFL measured numbers"*. The race kept needing a better model of what the corner wants (worst place, yards,
likelihood, expected yards) and ran the man drill in ~2 min against ~10 s.
- **Tried and reverted first: the race weighted by likelihood** (`bdb2026_receiver_next.py`: a running man keeps within
  20 deg of his course 60-98% of the time and essentially never comes back inside a second; a slowing one turns hard,
  stops or comes back 30-45%, and the ball comes sooner). Scored chance x yards x late, being far off cost nothing and
  short catches looked cheap, so he sat deep in front of every route: off hitch 5.76 at the catch, press drag 4.42.
- **The follow corner**: the soonest point he can meet his man's predicted spot (`forecast.interceptTime`, his man
  carried on at his velocity), read once a reaction from his own picture, at the spot his technique puts him
  (coaching: off, a cushion that gives way as his man runs at the NFL's rate, `MAN_OFF_SQUEEZE_SHARE`, to
  `MAN_OFF_SQUEEZE_FLOOR`; press, level beside him; once his man is up to him, a step behind on his hip); on his spot
  he runs at his man's speed and a little more; on the ball once it is up and he sees it (`playTheBall`). In front of
  his man he keeps him in view (left to the forecast he turned side on to shuffle across, lost his man, and stood on a
  stale memory). The whole man table in 8.5 s.
- First numbers (throw -> catch, 30 reps): off post 2.71 -> 2.10 (NFL 2.09 -> 2.22), off drag 2.96 -> 1.75 (3.05 ->
  1.77), press hitch 1.96 -> 1.71 (1.12 -> 1.25); press deep routes loose at the throw (post 3.22, corner 2.82, go 2.12;
  NFL ~1.2), inside breakers and comebacks open in flight (press dig 3.49, comeback 4.64 at the catch); caught 23-90%.

- **The press spot** (2026-10-13). Played level beside his man from the snap, the spot was on the line: the press corner
  ran forward to meet him there and was run past. Press now gives ground like off, from his alignment down to level;
  both mirror their man across the field until he is up to them; the side he trails on is the one he is on when his man
  gets level (latched at the snap, he ran on wider than an outside release); turned and running with him he stays turned
  unless his man comes back at him (the forecast flipped his hips every look). Press at the throw: go 2.12 -> 1.06 (NFL
  1.23), seam 2.29 -> 1.24, corner 2.82 -> 1.01 (1.15), hitch 1.96 -> 1.15 (1.12); off go at the catch 2.63 -> 1.37
  (1.04). Worse: press slant 2.33 -> 3.02 at the throw (1.41) and 4.96 at the catch, square out 5.53 at the catch; press
  post still 2.72 at the throw (1.16). ~27 ms CPU a rep (old corner ~20, the race ~420).

- **Decision cost, tracked** (owner: *"make sure decision making for each skill doesnt get too expensive"*;
  `pass_drills._timedDecisions`, printed under the man table). Per look, man drill: old `CoverMan` 0.031 ms x 11 a rep,
  `CoverFollow` 0.557 ms x 16, `CoverRace` 28.5 ms x 12; every other job 0.02-0.08 ms.
- **The phase and the side are read once a look, from where his man is** -- not inside the spot, which the intercept
  also asks about his man's future: a man predicted past him latched the trail side early. Press at the throw: slant
  3.02 -> 1.17 (NFL 1.41), dig 1.81 -> 1.02 (1.18), quick out 2.38 -> 0.84 (1.26), square out 2.41 -> 0.88, post 2.72
  -> 1.62 (1.16). ⚠️ Press go and seam 4.1-4.3 (1.23): he gives ground square at ~6 yd/s until his man is level, turns
  as his man goes by, and is two yards behind -- they had looked right only through the early latch. Choosing his hips
  for the spot 1.5 s on did not turn him sooner (tried, out). Open, with the in-flight gap: separation opens after the
  throw on most routes (press curl 4.31, square out 3.94 at the catch); caught 50-93%.

- **In the Drill Room beside the original corner** (`pass_drills.followDrill`, drill `follow`: the same reps). From film
  (owner): *"the corner backpedals for too long and seemingly unnaturally fast. on go route 25 the corner backpedals for
  10 yards while still keeping up with the receiver"*; *"seam 26 the corner seems to get too far away from the receiver
  then tries to get back and overshoot"*; *"comeback 18 ... the corner never reacts to it, they just keep running
  downfield"*. Three changes:
  - **He backpedals at a pace he can hold and turns when he cannot.** Eyes on his man while in front, he backpedalled at
    his body's limit (60% of top, `FACING_BACKWARD`, the NFL's top 1%); players usually run backwards at ~45%
    (`bdb_hips.py`, the 90th percentile: `FOLLOW_BACKPEDAL_SHARE`). He turns once his man's speed down the field is more
    than that, and stays turned unless his man comes back at him. Rep 25: 2.2 yd of backpedal, turned at 1.6 s.
  - **He aims where his spot will be when he next looks**, not 1.5 s on: carried on in a straight line, a release angling
    wide put the spot 4-5 yd wider than the route went (rep 26). It also dropped the intercept search: 0.557 -> 0.035 ms
    a look (old corner 0.031).
  - **A ball thrown to his man he plays where it meets him** (`whereItMeetsHim`, shared with the race), not where it would
    come down (the shared `playTheBall`): he ran past a man coming back to catch it short. Rep 18: 6.28 -> 4.87 at the
    catch -- the rest is how late he sees the stop (on his man's hip at 8-9 yd/s, re-read once a reaction, his grip
    brakes him at ~5 yd/s^2), which belongs to the movement skill: the trailing drill, next.
  - Press at the catch (NFL): slant 1.50 (1.20), dig 1.36 (1.35), quick out 1.59 (1.67), hitch 1.71 (1.25), curl 2.09
    (1.25), go 1.60 (0.97). Off routes that stop or come back still open in flight (hitch 4.35, curl 4.00, comeback
    4.42; NFL 1.98), where the original corner, with its stop read and hands phase, holds 1.4-2.3.

### The deep safety in man coverage: the NFL reference (2026-10-13; `tools/nfl_reference/bdb2026_deep_safety.py`)

Owner: *"we can also leave this where it is and build out safety skills"* -- the corner's deep routes are the safety's
job in Cover 1. BDB 2023, man coverage: the deepest coverage defender(s) from the snap to the release (one in Cover 1
and Cover 0, two in Cover 2 man). After the release only flagged players are tracked, so the after-the-throw numbers
are the plays where he was near enough the ball to be flagged (76% of Cover 1 deep throws, 14% of the rest).

Cover 1 (3,129 plays; FS 56%, SS 40%, CB 4%; never the targeted receiver's own man), medians (p25-p75):
- **At the snap**: 13.6 yd deep (11.8-15.3), in the middle -- 1.0 yd off the ball, away from where it goes (-4.2 to +2.6).
- **Before the throw he gives ground slowly and keeps depth**: 0.9 yd/s at 0.5 s, 1.8 at 1.0, 2.6 at 1.5, 3.0-3.4 by
  2.0-2.5 -- about a third of a man's top speed. At the release (2.4 s) he is 18.7 yd deep, 12.8 yd above the target.
- **He reads the passer, a little**: by the release he has moved a median 1.4 yd toward the side the ball goes
  (-0.5 to 3.2); he starts across at 1.5 yd/s on 58% of plays, a median 0.9 s before the ball comes out.
- **Thrown deep (lands 15+ past the line)**: 47% are already running at the landing spot (3+ yd/s) as it leaves; the
  rest break 0.5 s after (0.3-0.9; 70% do), top closing speed 6.4 yd/s. **He is 8.9 yd from the target when the ball
  gets there and the closest defender only 7% of the time.** The help is mostly a deterrent and a tackler, not the one
  contesting the catch -- which is why the man reference (the receiver against his own man) needs no safety.
- Cover 2 man: two, 13.2 deep, 4.9 yd to either side of the ball, slower to commit (already running 19%, the rest break
  0.85 s after). Cover 0: the deepest man is 7.3 deep, usually a robber or a man on someone, closest 28% on deep throws.

### The deep safety, first version (2026-10-13; `football_skills.CoverDeep`, the safety drill `pass_drills.safetyDrill`)

Cover 1's deep middle as a direction on the corner's pieces: eyes on the passer, keep the deepest man in front by the
cushion he lined up with, giving way at `DEEP_GIVE_SHARE` (3.4 x itself of the man's run -- the off corner's rule at a
safety's rate, fitted to the NFL's go routes); backpedal at a holdable pace and, when his spot outruns it, OPEN -- hips
across the field, the body's lateral run (75% of top) -- so the passer stays in front of his eyes (turned straight round
he never saw the ball leave and broke 1.1-2.0 s late); across the field the middle, or the man he reads the passer's
eyes onto (`readsTheEyes`); on the throw, where the ball meets the man it is thrown to (`whereItMeetsHim`).
The drill: go/seam/post/corner against a press and an off follow corner, the safety at an NFL Cover 1 alignment (depth
and side drawn from `bdb2026_deep_safety.py`); 20 reps a row, the new safety against the game's `DeepHelp`:
- Over the receiver at the release: new 9.6-11.1 yd, old 1.0-4.4, NFL 11.4 (go) / 8.0 (post) / 8.4 (corner).
- From the receiver at the catch: new 4.6-15.9, old 1.1-6.5, NFL 9.5 / 6.9 / 7.4; the closest defender: new 0-15%,
  old 15-85%, NFL 2-15%. **The old deep help is a second corner** (slides 5-10 yd to the receiver, 1-3 over him).
- ⚠️ Open: he breaks 0.8-1.2 s after the release (NFL 0.5; 56% of go throws already running at it); he never drifts
  toward the ball (0 yd, NFL 1.4) because the drill's passer only starts his read ~0.3 s before the throw, so there are
  no eyes to read; the drill throws go routes at 3.17 s (NFL 2.4). Cost: 0.069 ms a look (DeepHelp 0.054).

**Two receivers** (owner, the Drill Room: *"the old safety seems to break for the receiver immediately, possibly
because theres only one receiver?"* -- yes: `DeepHelp` leans 55% to the deepest route runner anywhere, and with one on
the field that was him from the snap). The safety drill now runs a pair, one each side (go/post, seam/corner, go/go,
post/corner), each with a follow corner, the passer reading them in a coin-flip order. 20 reps a row, by the route
thrown to (new / old / NFL Cover 1):
- Over the target at the release: go 10.3 / 0.8 / 11.4, post 10.4 / 2.1 / 8.0, corner 10.4 / 2.5 / 8.4.
- Toward the ball's side by the release: 0.0 / -4.5 / 1.4 on go -- the old one now slides to the wrong man as often
  as the right one; the new one never moves, the passer's eyes settling only ~0.3 s before the throw.
- Breaks after the release (those not already running at it): 0.78-1.19 / 0.62-0.82 / 0.40-0.55.
- From the target at the catch: go 4.4 / 9.1 / 9.5, post 7.1 / 2.2 / 6.9, corner 13.4 / 11.5 / 7.4; the closest
  defender 5-12% / 8-70% / 2-15%. Caught 54% / 49%. Cost: CoverDeep 0.094 ms a look, DeepHelp 0.067.

**The break** (owner: *"work on the break"*). Turned as soon as the deepest man outran his backpedal, he was running
away at 6.9 yd/s when the ball came out (NFL Cover 1: giving ground at 3.0-3.8) and needed 0.9 s to stop. Now he stays
square on the follow corner's turn rule (`DEEP_TURNS_ON_THREAT`) and, on the ball, points his hips at the spot he breaks
for (plant and drive). Break after the release, before -> now (NFL): go 0.78 -> 0.57 (0.50), post 1.19 -> 1.00 (0.55),
corner 0.94 -> 0.69 (0.40); over the target at the release 8.1-9.2 (NFL 8.0-11.4). Tried and out: breaking on the
passer's throwing motion (`initiative.THROW_MOTION_SECONDS`, 0.3 s) -- as long as his own reaction, and he re-reads every
0.3 s, so by the time he could act on it he sees the ball anyway; nothing moved. What is left is anticipation: he starts
0.38 s after the release and needs ~0.6 s to stop a 4.5 yd/s backpedal (NFL ~3.3), where theirs are already running at it
on 54-56% of go and corner throws, off the passer's eyes -- which in the drill settle on a man ~0.3 s before the throw.

**The passer's eyes, and the safety shading toward them** (owner: *"work on the passer's eyes"*, then *"make the
safety only shade toward the eyes"*). The read loop said his eyes were on his first read from the snap; they were set
only inside `_read`, when a read was answered -- ~0.3 s before the throw (traced: 2.88 s, thrown 3.17), so a defender
reading them had nothing to use. Now (`initiative.PASSER_EYES_ON_READS`) they go to a read once its man has shown his
route, and to the next as soon as one is answered and not thrown. Sent all the way to the man looked at, the deep safety
was 5-9 yd across by the release; he now shades `DEEP_EYES_SHADE` (0.15, fitted) of the way: across by the release go 1.4
/ post 1.3 / corner 1.0 (NFL 1.4 / 0.5 / 1.8). The early break did not come with it: already running at the landing go
40% / post 15% / corner 0% (NFL 56 / 12 / 54), breaking after it 0.57 / 1.06 / 0.72 s (NFL 0.50 / 0.55 / 0.40) -- left
there (owner: *"lets stop here"*); a late commitment once a stare outlasts a read was the option not taken.
- ⚠️ **`_hasShownRoute` is not read-only**: the first time it is asked about a man it starts the passer's wait on him
  (`READ_WAIT_MAX`). Asked every step from the snap by the eye check, the wait began at the snap and he gave up on routes
  early -- full dropbacks (realroster, 3,000) read completion 58.3 -> 61.1%, Y/A 7.20 -> 8.01, sacks 3.4 -> 2.1% for an
  eyes change. Asked with `record=False`, eyes off -> on: completion 58.3 -> 59.1%, Y/A 7.20 -> 7.37, sacks 3.4 -> 3.2%,
  INT 2.25 -> 2.39% -- within noise. Tried and out on the way: reading a stare only once he is set (the drill's deep drop
  sets at 3.1 s, at the throw).

**From the film** (owner, deep help 2: *"the safety starts over closer to one side of the field so he cant get over
to the other side where the throw goes. also the covering corner stops very abrubtly"*):
- The safety's NFL alignment was drawn off the ball with a random side. The NFL's single-high is shaded off the middle
  too (`acrossMiddle0`: -4.2 to +2.5 yd, p25-p75) -- by the formation and the hash -- and the passer reads it and throws
  away from it (-0.8 median toward the ball's side). The drill is balanced, ball in the middle, and its passer does not
  read the safety, so he now lines up in the middle at an NFL depth.
- The corner playing the hands aimed at where his man would be, from behind him, and ran into his back (9.3 yd/s to 1.6
  in a step, the contact). He now reaches for the hands at his man's side (`FOLLOW_HANDS_BESIDE`, a body's width off his
  line). Man table: mean error at the catch 0.70 -> 0.66 yd, within 0.5 yd 13 -> 15 of 28.
- ⚠️ The other sudden stops in the safety reps are at the catch: the corner, ~2 yd off, dives at the carrier (the tackle
  model) and is down for 0.85 s. A tackle-layer event, left as is.

**Reaction** (owner: *"the safeties reaction time is a bit slow"*). Two one-cue looks, `PRESS_KEY_SHARE` of a reaction
after the cue (`FieldState._feelsTheBreak`): **the throw** for anyone who can see the passer (`SEES_THE_THROW`, shared --
it reaches games: real-roster dropbacks Y/A 7.37 -> 7.17, the rest unchanged; man table 0.66 -> 0.64 yd), and **the
passer's set** for a job that keys it (`keysTheSet`; `Passer.setAt`, `FS.seesPasserSet`), on which the deep safety, square,
gathers -- stops giving ground (`DEEP_GATHERS`). Break after the release go 0.57 -> 0.50 (NFL 0.50), post 1.00 -> 0.90
(0.55), corner 0.68 -> 0.63 (0.40). Tried and out: backpedalling at a third of his top (post 0.75, but 6-7 yd over the
target and the closest defender 72% on posts). ⚠️ What is left is half the drill and half him: the drill throws go/seam
at 3.17 s (NFL 2.4) and its passer sets ~0.3 s before the throw; and from 1.5 s our safety gives ground at his backpedal
cap, 4.3-4.6 yd/s, against the NFL's 2.6-3.0 (2.8-3.3 on go routes) -- the cushion rule pulls him.

**The drill's deep-throw timing** (owner: *"fix the drill passer's deep-throw timing"*). From the gun the engine's
drop for a called depth is its under-centre time at `GUN_DROP_PACE`: 1.0 / 2.3 / 3.5 / 4.8 yd for 3 / 5 / 7 / 9. The NFL's
gun passer drops 3.2 yd on a go, 3.0 on a post, 3.8 on a corner (BDB 2026 `dropback_distance`, traditional, medians;
hitch 2.7, slant 1.9) -- the long call's. The drill's deep routes now take it (`CALL_DEPTH['deep']` 7.0): deep balls out
at 2.49 s (NFL go 2.4, post 2.5, corner 2.9; was 3.17). With the throw on time the deep safety stands where the NFL's do:
over the target 9.2-9.7 (NFL 8.0-11.4), 19.4-20.3 deep (18.9-20.8), the closest 0-28% (2-15%). Still off: the break on a
post / corner 0.90 / 0.75 s (NFL 0.55 / 0.40) and how rarely he is already running at it (0-8%; NFL 12-56%). The man
table's go/seam rows throw earlier too: mean catch error 0.64 -> 0.67 yd (off go 1.26 -> 1.79, NFL 1.04; press go 1.88
-> 1.39, NFL 0.97). ⚠️ Open for full plays: the game's own gun drop on a deep call is the same 4.8 yd, deeper than the
NFL's, yet full plays throw deep at 1.55-1.9 s (NFL 2.4-2.9) -- their timing is set elsewhere.

### The passer on the move: drills (2026-10-13; owner: *"QB non throwing skills next. we need to teach QBs how to move
and throw. we can add a defender that starts to pursue the QB after a certain amount of time to force them to make a
decision"*, then *"I want to see the throw on the run drill"*)

NFL reference (`bdb2026_throw_on_run.py`, every targeted pass): moving 3-7 yd/s at the release is 13.6% of throws and
they are caught 71-72% (from the pocket 68.8%), missing by the same 1.1-1.2 yd; 7+ yd/s 59.7%. Moving, 57% go with his
momentum and 40% across it, both ~71%; back against it 3% and 52%. Designed rollouts: 4.5-5.2 yd/s, 3.6-4.2 yd across,
held 2.8 s, caught 77-78%. Scrambles: 6.2 yd/s, 9.7 yd across, held 4.9 s, caught 65%. The engine prices every throw on
the move as a pressured one (the pressure penalty on `onTargetChance`), with nothing of his speed or direction in it.
- **Pressure drill** (`pass_drills.pressureDrill`): a receiver each side against an off follow corner, and a free rusher
  who stands until 1.0 / 1.75 / 2.5 s, then rushes off the left or right edge or up the middle (the engine's own sack
  contest on). ⚠️ The rusher waits as a `Wait` and becomes a `RushPasser` when he goes: jobs are read by NAME
  (`isJob`), so named a rusher from the snap the passer felt a standing man as one coming and threw from the catch at
  1.1-2.1 s; named anything else he felt nobody even once he came and was sacked at the top of his drop. First reps: at
  1.0 s he runs, throws on the move at 3.5-6.3 yd/s, or is sacked; at 2.5 s he throws from the pocket. ⚠️ From the pocket
  he is still drifting back ~1.3 yd/s, away from the throw, as he lets it go.
- **Throw on the run** (`pass_drills.rolloutDrill`): the engine has no designed rollout, so it is his scramble from the
  snap toward a wide receiver deep and a slot receiver short, free or chased from the backside at 1.0 s. ⚠️ It shows
  the gap: on the move he only has the scramble decision, built for after the routes -- whoever looks open, no route
  timing -- so he throws at 1.05 s, ~1 yd into his roll at 2 yd/s, to the deep man whose corner is still backpedalling;
  comebacks miss by 3.5-7.7 yd. (NFL rollouts: thrown at 2.8 s, 4.5-5.2 yd/s, 3.6-4.2 yd across.)
- Drill Room: both lead the list. The drill band list lacked 'broken up' and 'interception', so man / follow / safety
  reps that ended that way never showed in it; added, with run / thrown away / sack.

### The rollout (2026-10-13; owner: *"lets add the rollout skill. it could be part of designed play or from pressure"*)

A rollout is not a scramble. Both move him along the same roll (`Passer.target`: away to his side, climbing to a
throwing depth, at `SCRAMBLE_DRIFT_SHARE` of his top until chased), but a scramble is after the routes -- whoever he sees
open -- and a rollout is the play still running: `Passer.rolling` (+1 / -1). Rolling he counts as set (his reads run),
his hips follow his feet, and he works his progression on its timing; a read he cannot throw on the run (back across his
body, or behind the line: `_throwableOnTheRun`) is not there (`_read`), and a throw from a roll is not a pressured one.
- **Designed**: `OffenseCall.rollout`, from the snap. Throw-on-the-run drill (12 reps): thrown at a median 1.93 s, 5.7
  yd/s, 3.5 yd across, 0.8 yd off the receiver, 21-69 deg off his line (with or across his momentum); 7 caught. NFL
  designed rollouts: 2.8 s, 4.5-5.2 yd/s, 3.6-4.2 across, caught 77-78%. The corner/flat reps go to the flat at 1.05 s,
  barely moving -- it is the first read and open at once.
- **From pressure** (`PASSER_ROLLS_FROM_PRESSURE`): an escape with reads left becomes a roll, away from the nearest free
  man (`_answerTheRush`); escaping again on the move is the scramble. ⚠️ Rolling he does not give up the down before he
  has run two reactions (`_justRolled`, the scramble's `mayGiveUp`) -- it took all three throwaway paths (the rush
  answer, the read loop's value branch, a held timed throw): flushed into a roll, he had thrown it away a yard into it on
  four of six early rushes. Pressure drill, 1.0 s rushers: now throws on the move at 3.0-4.4 yd/s (one picked), or sacked
  after rolling 1.8-5.8 yd. Full dropbacks, off -> on: completion 59.0 -> 59.0%, sacks 3.2 -> 2.9%, Y/A 7.17 -> 7.19.
- Not done: accuracy by his speed and direction (the NFL's: no cost to 7 yd/s, 59.7% past it, 52% back against his
  momentum) -- a throw from a roll simply is not priced as pressured; the drill's roll is a little fast (5.7 vs 4.5-5.2).

**Accuracy on the move** (owner: *"add the accuracy on the move next"*). ⚠️ First, a correction: the "pressured"
penalty on a throw on the move was never live -- it belongs to the off-target dice (`coverage.onTargetChance`), which
`RELEASE_ERROR` bypasses; the release angle (`releaseErrorDeg`, ~1 deg at 80) has no pressure term, and `pressuredNow`
on a scramble throw only fed the `throwQuality` stat. So there was no cost at all to throwing on the move or under a
rush. Now (`THROW_ON_THE_MOVE`, `onTheMoveFactor`): as clean as the pocket up to his throwing pace -- the one he extends
a play at with his feet under him (`SCRAMBLE_DRIFT_SHARE` of his top, ~6.1 yd/s at 80) -- and spreading by however far
past it he runs, as a share of it (x1.23 at 7.5 yd/s, x1.48 at 9). No direction term: the NFL shows none (back against
his momentum 1.2 yd, with it 1.2). Effectively inert in the drills, as in the NFL (7+ yd/s is 1.6% of its throws, +10%
miss): ours top out ~6.7 yd/s. ⚠️ Open: in the drills, throws at 3-7 yd/s land ~40% further from the receiver than
pocket ones (median ~1.0 against 0.72, 171 throws) where the NFL's do not -- no accuracy rule makes it.
  **Looked into: it is the throws, not the throwing.** The accuracy drill on the move (`accuracyRep(qbMove=...)`: one
  go route, the ball out at a set moment, the passer standing or running across the field at 3 / 5 / 7 yd/s toward the
  receiver's side or away) misses by 0.46-0.54 yd median in every case -- movement alone costs nothing, as in the NFL.
  About half the drills' gap is the passer placing the ball away from a defender who can reach it (`PLACE_AWAY`; off,
  moving 1.03 -> 0.87, pocket 0.72 -> 0.70) -- on the move he throws into tighter windows, more often with a man on him;
  the rest is what he throws: shorter (15 yd against 24, 0.72 s in the air against 1.10), to comebacks and digs at the
  break. Nothing to change.

### Throwing mechanics through balance (2026-10-13; owner: *"I'd imagine we need to improve the passing mechanics.
being on the move would have an effect on pass quality"*, *"also balance I'm sure will play a part"*, option 2)

NFL like for like (`bdb2026_throw_on_run.py`, `likeForLike`): within a throw length the miss moves only past 6 yd/s
(10-20 yd: 1.12 -> 1.29); the ball's speed (length / time in the air) is where moving costs -- 10-20 yd throws, still
18.6 yd/s, back against his motion 0.5-2 yd/s 17.3 (-7%) and 2+ 15.6 (-16%), across it 3-5 yd/s 16.2 (-13%), with it
4+ 19.8 (+6%). There is no passing skill in `football_skills`; the throw is `initiative._throwingMotion` and
`_resolveThrow`, which launched every ball at his full arm (`releaseSpeed`), choosing only the arc.
- **He steps into the throw** (`THROW_MECHANICS`): through the 0.3 s motion his feet drive toward his man at
  `THROW_STEP_PACE` (2 yd/s) or what he has that way, EASED over the motion -- the body changes velocity at its full
  grip whatever it is asked, so asked outright every throw was a maximum effort. Movement balance is on for him through
  the motion (`Actor.balanceOn`): an easy change costs nothing; braking against his momentum or turning across it is at
  his grip and fills his meter.
- **Power**: his legs are `THROW_LEGS_SHARE` (0.1) of the ball's speed, in the share of the step he got toward his man
  by the release (`throwPower`, `solveThrow`). Against a passer held still (accuracy drill, the release at 2.0 s): back
  against his motion ~1 / ~2 yd/s -9 / -16%, across it away from his man -12 / -13%, with it 0% (no carry of his own
  momentum, NFL +6%). **Spread**: x(1 + `THROW_IMBALANCE_SPREAD` (0.3) x his imbalance at the release) on top of
  `onTheMoveFactor`.
- Effects: the pocket passer steps into his throws (he had drifted back ~1.3 yd/s as he let it go); the man table
  unchanged (0.67 -> 0.68 yd); full dropbacks completion 59.0 -> 58.3%, INT 2.5 -> 3.0%, Y/A 7.19 -> 6.84.
- ⚠️ Inside a 0.3 s motion the meter only reaches ~0.33 (its fill rate x the motion), so it reads "unsettled or not";
  graded once the passer's balance runs all the time (a scramble's cuts carrying into the throw) -- movement balance on
  for the passer in general, not done.

**A designed rollout rolls, sets and throws** (owner: *"for roll outs, none of them have the QB kind of settle into a
new area, set and throw, they're all throws on the run. when I think of a roll out, its a QB rolling out of the pocket,
setting and throwing"*, *"which is different from throwing on the run due to pressure"*). `Passer.rollDesigned` (from
`OffenseCall.rollout`): he reads on the way, and at his launch point -- `ROLL_LAUNCH_YARDS` (3) across from where he
started -- he plants: his pocket is his braking distance on along his line at his grip (set on the spot he stood on,
the body's instant stop froze him mid-stride with his speed stale and he never read as planted). A throw he decides on
the way is held until he is there and down to `ROLLOUT_SET_SHARE` x his stepping pace (`_onTimeRelease`). Run down on
the way (`chased`), he does not stop and throws on the run. Rolling from pressure never sets. Rollout drill: free, set
~5.4 yd across, thrown at a median 2.61 s from a set base, 5 of 6 caught (NFL rollouts 2.8 s, 77-78%); chased, on the
run at 2.05-2.61 s, 2 of 6. The pressure drill is unchanged. (No rollout call in the game's playbook yet.)

**Poise: the throw under pressure** (owner: *"give poise a role in the throw under pressure"*, then *"add the flinch
effect on lead and carry"*). NFL 2021 (BDB 2023, the pass-rush set, `bdb2023_throw_pressure.py`): clean 67.8% caught,
ball off the hand 22.4 yd/s, miss p75 2.29; a rusher within 1.5 yd at the release 35.3%, 19.6 (-12%), p75 3.00 (+31%) --
the median miss not moving (1.55 against 1.64): a passer flinching away, not aiming worse. Hit 39.2%, 20.2, INT 5.2%.
⚠️ `poise` had no effect on a throw at all: it went only into the off-target dice and the miss causes, which
`RELEASE_ERROR` bypasses. Now (`_flinchFrom`): with a free rusher inside `THROW_FLINCH_YARDS` (3) as he throws, his step
goes that much away from the rusher -- the man's nearness x how much he lacks poise x `THROW_FLINCH_SHARE` (4), capped
at all of it. The drive he loses is power (`throwPower`); a flinch from a standstill is a launch, not a brake, so the
balance meter does not see it, and the flinch itself widens the throw -- the release sd x (1 + `THROW_FLINCH_SPREAD`
(1.0) x flinch), the lead and the carry sd x (1 + `THROW_FLINCH_JUDGE` (0.15) x flinch; at 0.25 / 1.0 the median miss
moved and completion fell to 40-58%). Accuracy drill, the passer still, a rusher off the far side (`accuracyRep(rushAt=)`),
poise 80: 2.5 / 2.0 / 1.5 yd -> ball -4 / -10 / -12% (NFL -12%), miss p75 +7 / +13 / +23% (NFL +31%), caught 80% -> 75 /
70 / 69%; poise 100 untouched to 2 yd; poise 60 down 12-15% from 2.5 yd. Full dropbacks (flinch, before the lead/carry
term) within noise: completion 58.3 -> 58.0%, INT 2.95 -> 2.61%, Y/A 6.84 -> 6.86.

**The passer's balance all play, and effort** (owner: *"turn on balance for the passer all the time"*). `PASSER_BALANCE`:
movement balance on for him from the snap (`offenseJob`), so what his drop, pocket steps, a roll or a scramble cost him
is on him when he throws. ⚠️ It exposed the body's full-grip quirk: every change of velocity is at his grip, so his
pocket footwork (short steps, re-set every look) sat at the limit and slipped him on 36% of dropbacks (339 of 535 slips
set, 170 on the drop, at 0.6-2.2 yd/s). **`Actor.effort`** (movement level, any job): the share of his grip a man in no
hurry uses -- the passer's footwork at `BALANCE_SAFE_SHARE` (no balance cost), all of it only scrambling or chased (a
step up or a slide away from the rush stays controlled; letting "pressured" count as urgent left 15% with a slip) and
through the throwing motion. Full dropbacks (3,000): a slip on 1% of them (none before the throw); imbalance at the
release p50 0.00 / p90 0.23 / max 0.38 (off: 0.18 / 0.33 / 0.33); completion 58.1 -> 57.6%, INT 2.58 -> 2.61%, sacks 2.7%.

### Carry and Tackle on the field (2026-10-13; owner: *"you can wire them in but we havent worked on the blocking skill so
I wouldnt trust the numbers from them yet"*)

`CARRY_SKILL` / `TACKLE_SKILL` (OFF by default): the Carry skill takes the ball carrier from a catch or a return
(`assignCarryObjectives`) and on a run once he is past the line (`FieldState._skillsTakeTheCarry`; before it the handoff
and the gap are the call's `CarryTheBall`); the Tackle skill takes every man who would pursue (`pursuer()`; `LastLine`
and the run fits keep theirs). Job lookups by name include them (`isCarrying`, `_pursuers`). Sanity only, blocking not a
skill: runs (`realrun_check` carries, 1,200) ypc 5.29 -> 4.68, 20+ 4.7 -> 2.8%, p90 12.1 -> 10.8 (NFL ~4.3 / 2.5% / 10);
passes Y/A 6.89 -> 5.97. ⚠️ OFF because of compute: a carry 124 -> 393 ms, a dropback 224 -> 500 ms -- Carry 72.7 ms a
look (every line against every defender it sees: built in drills with one or two, it scales with eleven), Tackle 5.1 ms
a look x ~20. Next: make both cheap.

### Carry and Tackle made cheaper (2026-10-13; owner: *"commit with the switches off, then make carry and tackle cheap"*)

Carry 72.7 -> ~30 ms a look, Tackle 5.1 -> ~2.3; a dropback with both on 500 -> ~320 ms (224 with them off). Exact (60 plays
of each kind identical): `forecast.plainlyOutOfReach` (the quick no, shared) now also guards `interceptTime`, which ran
the full plans at every 0.05 s of an 8 s horizon; `value.approachWithin` no longer computes one reach twice; a line's
dive is scanned only where the defender's hands never reach it (it was scanned and thrown away). Approximate:
`value._firstReach` skips ahead by half how late a defender is (`REACH_SKIP`) and walks back on a hit; a line's points
every 0.125 s (`PATH_STEP`, was 0.0625); Tackle walks the carrier's course in 0.1 s steps (`TACKLE_INTERCEPT_STEP`;
halving narrows the meeting after). Runs (2,400, same seeds) ypc 4.80 -> 4.65, 20+ 3.0 -> 2.7%, stuffs 17.6 -> 17.7%; passes
Y/A 5.97 -> 5.79 (the yards after the catch). Scorecard (sampled, everyone on the field): side within a yard 76 -> 81% (NFL
76), behind and group and runs unchanged within a point or two; head on 92 of 120 reached in a direct replay either way.
⚠️ The scorecard's pooled run with several kinds reports the cheap version's head-on at 66% (79 of 120) where a direct
replay of the same states gives 92 in any order -- untraced, a harness quirk, not the skills.
The runner forecasts only defenders in his picture (field of view, occlusion): 5.5 a look on average, 0-11.
Follow-up: a coarse path integrated at its own step ran the runner 0.2 yd ahead of the engine, so `value.path` /
`trackPath` move him at `forecast.STEP` and keep every `k`th point; `_rejoin` also looks halfway between points (a
regathered man's chance past a slow runner lasts under a point's spacing).

### Engine-wide cost, exact (2026-10-13; owner: *"what about ... caching perception?"*)

Same plays (60 runs, 60 dropbacks identical, skills off). The contact loops (`_resolveBodies`, `_steerAround`) ask
distance before the job-based exemptions -- `_meshPair` was ~470 pair checks a slice, nearly all of the 3M
`liveObjective` calls. Perception's random vector for a look (`_knotDraw`) is remembered: a pure function of (salt,
viewer, target, look) that was hashed and Box-Mullered every step, twice.
Reading the play (`playTell`, every defender in a `ReadPlay`, every step) took the whole field's picture -- all 22
misjudged -- to use only who he can see and what each looks like he is doing; `Picture.jobsOn` reads just that, and
keeps every man's place in the picture and his job at that moment (`Picture._Pending`) for when someone looks closely.
Not byte-exact: a few things change inside a step (a downed man's speed is zeroed in the decision loop), and the old
eager read froze them early -- 200 dropbacks identical, 4 of 200 runs moved by at most 0.001 yd, no outcome changed.
Quiet machine, skills off: dropback 230 -> 133 ms, run 127 -> 83 ms over the day's speed-ups.

### A picture is one moment (2026-10-13; owner: *"freeze the pictures, then keep the side change"*)

A man keeps his picture for a reaction time and blockers re-aim every slice on the one they hold, but perception was
lazy: a man was looked at the first time someone asked and read where he was THEN, so a held picture could see the field
up to a reaction fresher than the moment it was taken (the old eager reads hid it, and every "read less" change exposed
it). `FieldState.moment()` freezes everybody once a slice (`Frozen`: position, motion, facing and look, hands, the job
shown and done; ratings read from the man); a picture taken in a step reads that. Himself and the ball carrier stay live
(his own feet; twenty-two people watching the ball). Occlusion (off by default) still reads live bodies. Then
`Picture.side(which)` looks only at that side: full looks a dropback 3,602 -> 2,568. Cost neutral (the copy is ~1.6 ms a
play): dropback 131 ms, run 85. Behaviour, skills off, against the last commit: man and safety tables identical; runs
ypc 5.43 -> 5.38; dropbacks sacks 2.5 -> 3.2%, throwaways 2.5 -> 2.0%, completion 58.0 -> 57.6%, Y/A 6.89 -> 7.00 -- the
protection now sets against a rusher where he was when it last looked.

### Simplify for the compute budget (owner, 2026-10-14)

Measured on Fly (`flybench`: the same seeded plays, one process): a performance-1x core (AMD EPYC) is ~2.45x slower than
the M1 Max laptop -- dropback 320 ms, run 198 (Carry/Tackle on: 522 / 402). 16 games a play every ~8 s would take ~53%
of a core with the skills off and ~94% with them on. Owner: *"I can stomach going to 2 cores, but probably not 4"*, so
the physics gets one core, ~300 ms a play on Fly (~120 ms laptop, skills on). And the direction: *"we can also consider
going back to more of a dice roll model for some decisions"* -- physics for what the viewer sees (movement, contact,
the ball), a cheap score and a roll for what a player decides.

**The passer's read is a glance** (`initiative.READ_QUICK`, `_quickWindow`): the catch is where the receiver is heading
(his held aim) after the ball's flight; each of the 3 nearest defenders coasts his reaction, then closes at his launch;
what the passer believes still comes through his eyes (`_seeDefender`). The throw stays physical. The read went from
over a fifth of a dropback to 0.5% (dropback 125 -> 111 ms). Refit: `WINDOW_AT_NEUTRAL` 34 -> 26 (2,000 / 1,200 real-
roster dropbacks): throwaways 2.0 -> 3.6% (NFL ~3.5), sacks 3.2 -> 6.0% (NFL ~6-7), completion 57.6 -> 59.4%, INT 2.5 ->
3.1%, Y/A 7.00 -> 6.85. Next: level of detail -- the rest of a dropback is the field running all 22 at full fidelity.

### The unnamed line as dice (2026-10-14; owner: *"blockers and non named pass rushers can just be dice rolls where as the
named DE makes decisions"*) -- built, OFF (`field_state.LINE_DICE`)

Once an unnamed blocker has a rusher the pair leaves the physics (`Actor.diceBody`); each rusher reaction rolls beat /
hold off `escapeDrive` over the summed `blockHold`, the pocket gives `DICE_PUSH_YPS` x drive, the bodies are placed on
the passer-rusher line, a named rusher picks speed or power off agility; released at the throw / scramble / roll.
Measured (quiet laptop, 80 dropbacks, alternating): per step 1.57 -> 1.48 ms (-6%), but plays ran 68 -> 77 steps
(unfitted) so a dropback 107 -> 114 ms. ⚠️ THE LINE WAS NOT THE COST: by group a dropback is ~14% body contacts, ~19%
the unnamed line, ~20% the named players, ~13% the passer's rush answers and throwing motion. What dice buys is a rush
that does not depend on the step: at 0.125 s, sacks 4.0 -> 7.0% with it against 5.0 -> 12.7% without, for -35% time.
Kept for a coarser step; not fitted.

### Carry and Tackle as dice (2026-10-14; owner: *"commit it switched off, then do carry and tackle as dice"*)

`football_skills.CarryDice` / `TackleDice` (`field_state.SKILLS_DICE`, on; the field still has `CARRY_SKILL` /
`TACKLE_SKILL` off). Carry: each look he races the defenders he can see to 5 points down up to 7 lanes in his view
(`DICE_LANES`, `_diceLane`), worth the yards before the first point he loses; picks by a roll weighted by worth, surer
with vision; keeps the call until something is clearly better, plants hard cuts; moves are the engine's dice again.
Tackle: leads the runner to where he will be when he gets there, the angle's error rolled by instinct
(`DICE_ANGLE_SD`); face to face breaks down, aims at the meeting point and commits a side by the runner's cue and his
read (`DICE_READ_RIGHT`). Both roll the play's own dice. `FLOOS_DICE_DRILLS=1` makes the drills and scorecard use them.
Cost (laptop, skills on): dropback 185 -> 105 ms, run 180 -> 90 -- the same as with the skills off.
Runs (2,400): ypc full 4.73 / dice 4.62 (off 5.42, NFL ~4.3), 20+ 2.7 / 1.8%, p90 10.4 / 10.6. Dropbacks: Y/A full 5.74
/ dice 5.53 (off 6.89) -- yards after the catch short with either. Scorecard (sampled, everyone on), NFL / full / dice:
head on within a yard 78 / 78 / 76, tackled 88 / 96 / 95, yards after p50 5.6 / 6.3 / 4.5; side 76 / 80 / 76, 66 / 63
/ 77, 5.4 / 5.0 / 4.4; behind 85 / 86 / 80, 66 / 66 / 67, 3.6 / 3.4 / 3.2; group within a yard 85 / 92 / 91, tackle 76
/ 73 / 74. To fit: the dice tackler finishes a little often and the yards after run short.

### Fitting Carry and Tackle: the yards after the catch (2026-10-14; owner: *"fit carry and tackle first"*)

NFL reference `tools/nfl_reference/pbp_yac.py` (nflverse 2021-23, completions): YAC mean 5.18, p50 3.0, p90 12, 10+ 16.9%;
by air yards: behind the line 8.9 (10+ 36%), 0-3 5.5, 3-6 3.8, 6-10 3.3, 10-15 3.4, 15+ 4.9. Carry was what cut the yards
after the catch (Tackle alone did not): a receiver who had just caught it was still looking back at the ball, so the
lanes in his view were the ones beside him (a third of first looks saw ONE lane) and he ran sideways. `Carry.look` is now
upfield and the dice lanes are read from where his eyes can be as he decides (`linesInView(look=)`). A teammate running
ahead of him is no longer a wall in the lane (only blocks and near-still bodies). Both skills on, 3,000 dropbacks: YAC
mean 4.39 -> 5.31 (NFL 5.18), p90 8.7 -> 10.2 (12), 10+ 7.2 -> 10.4% (16.9), Y/A 5.39 -> 5.96; runs ypc 4.62 -> 4.55,
20+ 1.8 -> 2.1% (NFL ~2.5). Tried and dropped: reading his blocks (a defender with a teammate between him and the spot
out of the race) -- no change. Still off: the tail (10+ 10% vs 17%), screens behind the line short (6.4 vs 8.9), catches
past 10 yards long (5.7-7.5 vs 3.4-4.9). The speed brakes -- the set-up cap (`SETUP_ENABLED`, `SETUP_YARDS`) and planted
cuts (`DICE_PLANTS`) -- now dials; both NFL-grounded and each moves the tail only a little. The Y/A gap that is left is
the passing (completed air yards 4.7 vs the NFL's 5.75), not the run after the catch.

### Drills that train them

Movement first (above). Then routes on air (`pass_drills.py`, pitch and catch); the man drill (`--man`, press and off,
every route, NFL alignments); the Drill Room's man drill on film. Checks, not targets: `bdb2026_man_separation`,
`_break_reaction`, `_corner_flight`, `_receiver_flight`, `_release_timing`, and the engine's full-play sides
`sim_release_timing` / `sim_receiver_flight`.

## Every skill is made better or worse by the player's attributes (owner, 2026-10-08)

*"we need to make sure all these skills we build uses runner attributes to make them better or worse at the skill"* --
and *"some backs just dont read as well and stick to the called line more than others"*. A skill with no attribute in
it is a rule. Each skill lists what it reads:

| Skill | Attribute | What it changes |
|---|---|---|
| Carry | speed, agility, power | top speed, grip (cuts, planting), launch |
| Carry | push (trait) | how much of his grip he will use: tighter cuts against the risk of a slip |
| Carry | instinct | how accurately he sees each defender (`readError`): a poor reader can miss the better line |
| Carry | discipline | how much he trusts the call (`callMargin`: 1 yd to leave it at 60, 3 at 100) |
| Carry | reaction | how often he re-reads |
| Tackle | speed, agility, power | top speed, grip, launch -- his angle and how he breaks down |
| Tackle | reach | arm length: how close he must get |
| Tackle | instinct, reaction | what he sees of the carrier, how often he re-reads |
| Tackle | tackling | whether the contact holds (the engine's contest) |
| Route | routeRunning (derived) | his release (0.05 s of get-off per sd) and his pace (0.24 yd/s per sd) |
| Route | speed | a little of his pace (0.18 yd/s per yd/s of top), and 30% of the derived skill |
| Route | agility | his grip: how fast he can plant a break, and how tight he curves through it |
| Route | instinct | his reaction: when he finds a ball in flight, and so how far the passer leads him |

⚠️ Gaps, to close as each skill is reworked: the Tackle skill's angle has no skill term of its own beyond what he sees;
`vision` is unused by Carry; moves (juke, stutter, stiff arm, spin) are contact dice, not Carry choices.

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


## Yards after the catch (2026-10-17/18)

The league ran 9.6 yards an attempt against the NFL's 7.1, and the gap was after the catch: 8.4 YAC a completion against
5.2, 20+ on 10.2% of catches against 3.6%, two thirds of those touchdowns against a fifth. Measured, in order:
- **Tackling holds.** Replayed from the same NFL moments (`bdb_first_contact_hold.py` / `first_contact_hold_sim.py`) the
  runner comes apart 14 / 15 / 21% head-on / side / behind against the NFL's 32 / 23 / 17%. Not the tackle.
- **Not speed, not effort.** Every position tops out near 10 yd/s; a passed defender gets back within a yard as often as
  the NFL's (52%, `sim_repursuit.py`).
- **Where the tackle comes from.** 43% of the sim's tackles on catches from behind, NFL 27% (`sim_tackle.py`); a second
  after the catch 58% of the defenders near the carrier are behind him, NFL 35%, and the pursuers' lead is +4..+9 deg
  against +27 (`bdb_pursuit_angle.py`). Leading the carrier to the goal line instead of along his velocity changed
  nothing -- he was already running straight upfield -- and was taken back out, as was running defenders through the
  ball's landing spot (`bdb_break_on_ball.py`: they arrive half a yard further off, not standing).
- **The catcher turned upfield at once** (`bdb_after_catch_race.py`): a second after a hitch / out / flat 87-97% of his
  speed downfield against 57-71%, and 3.8-4.5 yards gained against 1.2-2.7.

**Securing the catch** (owner: *"yes lets try it"*; `CATCH_SECURE_RUN` 0.4 s, `secureTheCatch`): for that long he runs
on along the line he caught it on, no faster than he caught it -- his legs carry on, they do not drive -- or gathers on
the spot if he caught it nearly still or drifting back toward his own goal; then the Carry skill has him. A first version
that only held his line had him sprint along it (6.1 -> 7.6 yd/s) and run screens backwards. Now, a second after the
catch: 66% downfield (NFL 67%), 2.8 yards gained (2.3); out 1.4 yd (1.3), cross 2.0 (2.0), flat 3.5 (2.7), slant 3.4
(3.1), hitch 0.7 (1.2). League (`scorecard.py sim 4000`): Y/A 9.58 -> 8.50 (7.08), YAC 8.37 -> 6.59 (5.18), median 2.9
(3.0), 10+ 16.8% (16.9); completion, interceptions and the run game unchanged. **Open:** throws behind the line, YAC 6.9
-> 3.4 (NFL 8.9) -- the screen receiver catches it drifting back and now gathers first; and intermediate and deep catches,
caught already heading downfield, still run 9-13 YAC against 3-5 -- the breakaway gap, touchdowns 12.4% of catches (7.0).

**The breakaways: nobody over the top** (owner: *"lets look at the reakaways"*). On intermediate and deep catches the
NFL nearly always has a man between the receiver and the end zone 2.5-3 yards off; ours had fewer, 6-8 yards off, and on
20-30 yard catches nobody 58% of the time (NFL 16%; `bdb_catch_space.py`). At the throw our deepest defender was 3-6 yards
shallower and only 47% of plays had two men 12+ deep (NFL 71%). By coverage (`bdb2023_deep_shell.py`, BDB 2023's PFF
labels) our shells lined up near the NFL's but SAGGED in the first second -- a Cover 2 safety 14 -> 12.5 yards where the
NFL's are a yard deeper -- and the Cover 3 / quarters corners pressed at a yard. Three causes, three fixes:
- **Deep help started the snap in his run job** on a run guess (42% of plays) and charged downhill: now he holds and
  reads like the second level (`DEEP_READS_FIRST`).
- **The shell moved the men after their jobs were set**: the reading posture still held the pre-shell 12 yards, the deep
  job took its drop from wherever he was when it first ran, and his steering point was the old one. They now start where
  he lines up (`SHELL_JOBS_FOLLOW`, `_resetDepth`).
- **Deep-zone corners line up off**, 7.5 yards (`DEEP_CORNERS_OFF`, `SHELL_CORNER_DEPTH`; NFL 7-9).
At the same moment after the snap our two deepest now track the NFL's within about a yard (at 2.5 s, Cover 3 19.4 / 12.9
against 20.5 / 14.0; Cover 2 19.4 / 18.7 against 21.4 / 18.2); the rest at the throw is our earlier throws (2.2-2.5 s
against 2.8). League (`scorecard.py sim 4000`): Y/A 8.50 -> 7.66 (NFL 7.08), YAC 6.59 -> 5.66 (5.18; 5.14 on the
harness's own completions), touchdowns 13.6 -> 9.0% of catches (7.0), INT 2.24 -> 2.64% (2.35), ypc 4.10 -> 4.21 (4.28).
**Open:** YAC still high at 10-20 air yards (7.7-10.1 against 3.4-4.2), screens (behind-the-line YAC 3.3 against 8.9),
completion 61.2% (64.7), short interceptions (0-5 air yards 2.2% against 1.0).

**Screens** (owner: *"ok lets look at screens"*, *"yes go ahead with both"*). NFL (BDB 2021, `route` SCREEN;
`tools/nfl_reference/bdb_screen.py`): a receiver screen is thrown at 1.4 s and caught 1.2 behind the line, moving 2.9 yd/s
51% downfield, 7.5 YAC; a back screen thrown at 2.2 s, caught 2.9 behind, 40% downfield, 9.7 YAC. Ours (`sim_screen.py`):
caught drifting back (-6% / -41% downfield) for 3.0 / 5.6 YAC with more room than the NFL's, and the passer threw the back
screen to a wide receiver on 148 of 311 throws. Changes:
- a screen comes forward from its spot to meet the ball (`routes._AFTER` for nowScreen / rbScreen, from the NFL's heading),
  gathered (`SCREEN_COME_PACE` 3.0 / 4.0 yd/s, his speed at the catch, also while tracking it), set on the spot until it is
  thrown (`SCREEN_SETS`);
- it is thrown when he has set, not on the clock (`SCREEN_THROWN_ON_THE_SET`; read in flight like a go it went at 1.18 s
  wherever he was), from a spot two back (`nowScreen` depth -2.0, was -1.0);
- a screen is its own read (`SCREEN_ONE_READ`): no checkdowns appended, and the answer to the rush he lets in is the
  screen, not a glance at a clear-out (`_screenTargets`). Out of the pocket he still throws to whoever is open.
Receiver screen now thrown at 1.6 s, caught at the line moving forward, 82% complete, YAC 4.7; league throws behind the line
Y/A 0.94 -> 2.02 (NFL 4.49), YAC 3.25 -> 4.46 (8.88), completion 77 -> 68% (80) -- the back screen, now thrown to the back,
completes 37% of calls: 22% thrown away, 9% sacked. **Open:** the back screen's protection and timing; screen YAC low
while securing the catch caps him at his catch speed in space.
**The back screen's throw.** A screen is a window call, not a value call (`SCREEN_THROW_BAR` 15: a ball caught three
behind the line lost to giving up the down): back screens complete 155 of 400 (148), thrown away 81 (90). The pressure
answer and the look-off read the screen's own man (`_screenTargets`). ⚠️ Patience for screens (`SCREEN_PATIENCE`, OFF):
three reads traded throwaways for sacks (61 / 56 against 81 / 35). 46 of the throwaways never looked at the back -- he is
rarely open to throw to in time, with the rush let past him; the next step is where the back sets and how the wall forms.

## The tier check, receivers: the dive (2026-10-19)

Owner: *"lets look at the dives, I definitely see that happening a lot"*. Receivers' yards after the catch were too wide
between players (true sd 1.71 against the NFL's 1.11) and the wrong shape by depth -- climbing with the throw (10-15 air
yd 7.0, 20+ 11.8) where the NFL's is U-shaped (3.4, 5.6) (`tools/nfl_reference/yac_shape.py`). Given the same room, the
sim's receiver made far more of it: with a defender within a yard at the catch, 4.7 yards after it against the NFL's 0.8
(`bdb_catch_space.yacByRoom`). On 42% of those catches the nearest defender had dived for the ball and was lying beside
the receiver: the contested catch is decided by the roll (`_diceCatch`, from how close he is), whoever leaves his feet,
so a dive at a ball the receiver reached first changed nothing but put the defender on the ground (7.1 yards after the
catch).

**He lays out only if he gets there first** (`DIVE_ONLY_FIRST`): otherwise he plays through the hands on his feet. Dives
9.7% -> 1.2% of aimed throws, and now 98% of them get the ball (72% broken up, 26% picked). League (regenerated, 10,000
dropbacks): yards after the catch 5.52 -> 5.24 (NFL 5.18), Y/A 7.87 -> 7.68 (7.08), completion 62.4 -> 62.3, INT 2.32 ->
2.28, sacks unchanged.

**Measured and left alone:** limiting the help a dive counts on (behind him or near him) cut dives by a third but yards
after the catch by 0.1; the carrier's pace (`CARRY_PACE`) at a 4-yard trigger 0.1 off receivers for 0.26 a carry off the
run game. **Still open:** the receiver catches it faster than the NFL's (5.8 against 5.1 yd/s) and keeps that through the
securing, so with a man 1-4 yd off half a second later he runs 6.3-6.5 where the NFL's slows to 4.8-5.0; and deep catches
are made with nobody in front (20+ air yd: 45% against 16%) -- the safeties do not break on the throw (closing -0.8 yd/s
as it leaves the hand against 3.3; a throw-motion cue was tried and reverted, 4.6 -> 4.1 yd at the catch).

**Securing the catch costs pace** (owner: *"look at the receivers speed after the catch"*; `CATCH_SECURE_PACE` 0.85). By
route, the NFL's receiver loses 4-16% of his speed in the half second after the catch; the sim's kept it or gained, so
half a second on, a man 1-4 yd off him, he ran 6.3-6.5 yd/s against 4.8-5.0. Securing at 0.85 of his catch speed:
receivers' yards after the catch 5.10 -> 4.68 (NFL 4.44); between receivers (true sd), yards after the catch 1.55 -> 0.98
(1.11) and yards a target 1.10 -> 0.75 (0.93); league Y/A 7.68 -> 7.36 (7.08), yards after the catch 5.24 -> 4.73 (5.18 --
under now, the backs' and screens' catches behind the line still short of the NFL's 8.2); completion, picks, sacks and the
run game unmoved. Still open: deep catches with nobody in front (20+ air yd, 10.2 yards after against 5.6).

**The safety (2026-10-19).** NFL 2023 (BDB 2026, `bdb2026_safety_slide.py`, every deep safety, completed passes 10+ air
yd): the whole secondary drifts toward the throw from ~0.6 s before it -- the safety nearest the landing spot across toward
its side at 0.7-2.1 yd/s at the release (Cover 1 2.1, Cover 3 1.7, Cover 4 1.0, Cover 2 0.8), still giving ground at ~3
yd/s, the far safety too. The sim's do not move across at all (0.0 in every call) and give ground faster (~4 yd/s).
Neither cue the sim gives a safety carries it: widening his read of the passer's eyes (`DEEP_EYES_SHADE` 0.3, 0.5, across
lanes) pulled him after reads the passer left and deep yards after the catch rose; a cue on the throwing motion
(reverted earlier) moved him 0.5 yd at the catch. The NFL's passer squares his body to his man a median 0.1 s before the
release (`qb_eyes_on_target.py`), so it is not a long stare either -- most likely the routes.

**Cover 2's width** (owner: *"try the width first"*; `COVER2_SAFETY_Y` 9.5, `bdb2026_safety_width.py`): the halves were
played from their middles, 13.3 yd off the middle of the field, 26.6 apart; the NFL's Cover 2 safeties are 6.8 off at the
snap and 9.5 at the throw, 19 apart (Cover 4 7.0 -- the sim's 6.7 already). A deep lane now carries where across it is
played (`CoverDeep.home`) apart from the lane itself. League unmoved (completion 62.5, Y/A 7.40, yards after the catch 4.73);
it is the right shell, not the yards-after fix.

## Fumbles in light games (2026-10-19)

Owner: *"lets look at the fumbles next"*; and on the bar: *"the numbers dont have to perfectly match NFL numbers, its just a
guide ... the same goes for all stats. as long as it looks reasonable and plays like football"*. The light-game report read
2.3% of touches fumbled, 46% lost -- its own error (sack fumbles counted over runs and catches, against a quoted 60-65%);
by play type against NFL 2021-23 (nflverse) it now reads each over its own plays. Fumbles are a roll whose odds are the
contact's physics (the holds' pull against his ball security, tucked if he saw the hit) and a physical loose ball after.
Backs fumbled 1.42% of designed runs against the NFL's 0.78%: the roll ran on while a stalled pile held him, where an
official is only waiting on the whistle. **No fumble once forward progress is stopped** (`NO_FUMBLE_IN_STALLED_PILE`):
runs 1.09%, catches 0.83% (NFL 1.21), the two together 0.97% (1.00), 52% lost (53), over 160 light games a setting. Tried
and dropped: a catch not yet secured held in one hand (0.88 -> 0.89%). Left, as reasonable: sacks fumbled 17.6% (13.0);
scramblers never fumble (a slide or the sideline ends most scrambles before a hold).

## Kickoff return touchdowns (2026-10-19)

Owner: *"yes look at the kickoff return touchdowns"*. The typical return was the NFL's (mean 23.0, NFL 2018-20 22.6) but
the tail was not: 50+ yards 6.5% of returns (2.2), touchdowns 5.2% of returns, 2.12% of kickoffs (0.22). BDB 2018 tracking
(`bdb_kick_return_second_level.py` and its `sim_` twin): once the returner had gained 25 yards the NFL had 5.7 cover men in
front of him in his lane and 5.0 behind; the sim 3.7 and 2.5, with 4.7 in front but wide. A held cover man stood still --
the kickoff's blocks shed at 0.05 a second, a third of a punt's -- so the coverage closed from 31 yards to 17 in three
seconds after the catch where the NFL's closes from 35 to 5.5. **One shed for every return block** (`RETURN_DICE_SHED`
0.15, the punt's): 50+ 2.3%, touchdowns 1.7% of returns, 0.87% of kickoffs. Punts unchanged.
⚠️ OPEN: the mean return fell to 18.4 (22.6) -- 23.0 was two errors cancelling. The short end (p25 10, NFL 17; 37% of
returns met first by a man never blocked, 8 yards after the catch) is the coverage pace: every cover man is the team's own
player at top speed (9.6 yd/s at the catch, NFL 8.5), 7 yards nearer at the catch (median man 31, NFL 38). Widening the
blocks' meeting reach or odds barely moves it.

## Deep yards after the catch: over the top (2026-10-19)

Owner: *"lets look at deep YAC again. thats more important than interception returns"*. Measured on the same definitions
(`bdb_deep_help.py` / `sim_deep_help.py`, BDB 2021 all 17 weeks): 20-30 yd completions gain 6.0 after the catch in the NFL,
9.7 in the sim; 30+ 10.5 against 9.1. The receiver's depth and speed at the throw (14.3 / 7.7 yd/s; sim 14.5 / 7.8), the
throw's timing and the nearest man at the catch all match. What differs: nobody in front of the catcher 44% of the time
on 20-30 yd catches (NFL 16%), at every distance of the nearest man. The help -- the defender nearest the receiver among
those deeper at the throw -- ends 2.4-3.0 yd across in both, but the NFL's half a yard PAST the catch (beaten 38%) and the
sim's level or a step behind (52%): on the throw the deep man ran to the very point the ball meets him. Now he aims
`DEEP_OVER_TOP` (1 yd) past it on his own goal line's side: help +0.6 at the catch, beaten 41%; 20-30 yd YAC 9.7 -> 8.4,
30+ 9.1 -> 7.1; scorecard (nflverse bands) 15-20 7.5 -> 5.9 (4.2), 30+ 10.6 -> 9.3 (6.6); completion, picks, runs unmoved.
Tried and dropped: no gather on the passer's set, a deeper drop (26), a securing receiver fighting a hold at a share of
his strength (tight catches 3.4 -> 2.9 YAC; the breaks only move past the window). Still high: 20-30 yd YAC 8.4 against 6.0.

## Interception returns: the turnover is read (2026-10-19)

Owner: *"lets look at interception returns next"*. Light games (640, 1,045 picks): mean 7.2 yd, median 0.5, 20+ 11%
(NFL BDB 2018, `bdb_int_return.py`: 12.6, 5.3, 28%). At the pick the intended receiver is 1.3 yd from the interceptor
(median) and every man of the passing team was a tackler that instant (`changePossession`), so the receiver wrapped him
before he could turn: 43% of returns went nowhere (27%). Now each man who lost the ball keeps on along his own line until
he has read it -- his instinct, 0.1-0.4 s, the surprise onside kick's read -- and only then pursues and can tackle
(`ReadsTheTurnover`, `TURNOVER_READ_SECONDS`). Mean 12.5, median 3.1, nothing 33%, 20+ 20%, out of bounds 13% (16), pick
sixes 15.8% of picks (10.7 -- somewhat high, which the owner accepts for return touchdowns). 0.3-0.7 s overshot (mean 17.2).

## Medium completions: measured, not yet fixed (2026-10-20)

Owner: *"yes look at the medium completion rate"*. 10-15 air yards completed 66.6% against the NFL's ~58% (throwaways out).
- **Not the throw.** Where every targeted ball lands around its man (`sim_throw_landing.py` against BDB 2026's saved
  scatter): the tails match (p90 along 2.2-2.5 against 2.5-2.8, across ~1.0 both); the sim has more balls within 0.75 yd
  (49% against 36%), part of which may be the NFL's hands-ahead-of-body offset. FTN charting's "not catchable" (13.9% of
  NFL attempts against the sim's 5.1% off target) is a charter's call that overlaps breakups -- it misled the first read.
- **Not the catch.** Caught, by the miss and the separation at the landing (10-30 yd throws): the sim catches LESS than
  the NFL in most cells -- 2-3 yd off a defender, a good ball 68% against 91% (the hit at the catch and the footsteps,
  fitted 2026-10-12 before the contested roll, charge again what the roll decides: both off, 91.4%), and an open man off
  a 1.5+ yd miss 70 / 40% against 86 / 65%. Turning those off lifts completion everywhere (67.7%, 10-15 air 73%), so it
  waits on the windows.
- **Not the passer's bar.** `WINDOW_AT_NEUTRAL` 26 -> 22 / 18 / 14 moves when he throws (sacks 6.0 -> 4.7%), not where.
- **The windows: zone.** Separation at the release (`bdb2026_release_window.py`): man matches (10-15 air 2.1 yd against
  1.8); zone does not -- 4.2 against 3.1 at 10-15, 4.6 against 3.2 at 15-20, under 2 yd 11 / 6% against 24 / 28%. The
  NFL's nearest man is a corner 55% of the time at 2.8 yd. Cover 3/4 corners at the throw: 12.0 deep with their nearest
  receiver at 6.4 (NFL 10.6 and 8.1), 6.7 yd from him (3.8). Neither the deep drop for corners nor a corner's give rate
  (1.13 for 3.4) moves them: the deep-lane job keeps him over the DEEPEST man in his lane, not the one the ball goes to.
- **The deep-lane corner matching the man in front of him** (`CoverDeepMatch`, `DEEP_CORNER_MATCH`, built and OFF; owner:
  *"yes, build it"*): he takes the receiver nearest the middle of his lane at the snap and plays him with the follow
  corner's technique while that man stays in the lane. Zone windows then match (10-15 / 15-20 air 3.1 / 2.9 yd, NFL
  3.1 / 3.2), the corner nearest the target 53% at 2.3 yd (55% at 2.8), 9.2 deep at the throw (10.6). But completion
  falls to 59.0% and picks rise to 2.94% (2.35); with the catch-at-arrival terms off as well completion is 64.1 but
  0-5 air 79.5 (73.0), 5-10 73.0 (67.1), 10-15 68.4 (55.6), 20-30 48.6 (40.5). The medium gap is not only the windows:
  with them right, 10-15 yd throws still complete ~7 points high and gain 6 yards after the catch (NFL 3.4).
