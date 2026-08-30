# The QB under pressure, and marking the plays only good players make

**Status:** measured, not started. **Parts II and III are superseded in part by Part V** —
owned skills become the archetype, and they dissolve Part II's gate problem. Two requests (owner, 2026-08-28), and they turn out to
be the same goal approached from two sides — **making a player's quality visible in the
feed** — which is also what `docs/FIELD_GRAPHIC_PLAN.md` concluded its whole feature was
for. These are the cheap versions of it.

---

# Part I — What a quarterback does when there is nowhere to throw

## The report

> "I haven't been seeing QBs throw the ball away very much anymore. QBs used to throw the
> ball away if there was nobody open and they were getting pressured heavily. What happens
> when either there's nobody open or there's heavy pressure? Does the QB hold the ball too
> long and run into a sack? Force a throw and risk an interception? Immediately throw it
> away? Escape the pocket and find a receiver on the run? Pull it down and run? Escape and
> throw it away? **Who the QB is should determine what they do here.**"

## ⚠️ Measured: the throwaway is ~10x too rare, and it is not a pressure decision at all

Over 30 games / **2,508 dropbacks**:

| outcome | share of dropbacks |
|---|---|
| complete | 72.5% |
| incomplete | 22.8% |
| sack | 2.9% |
| **throwaway** | **0.4%** |
| interception | 0.8% |
| scramble | 0.6% |

`selectPassTarget`'s own comment names the target: *"real NFL throwaway rate is ~3-5% of
attempts"*. It is running at **0.4%** — an order of magnitude under the number the code
says it is calibrated to.

⚠️ **AND PRESSURE IS NOT AN INPUT.** The signature is
`selectPassTarget(targetList, qbVision, qbDiscipline, mustThrow, aggression)` — there is no
`rushDifferential`, no pressure term, nothing about the pocket. So the second half of the
owner's sentence, *"and they were getting pressured heavily"*, **cannot be modeled today**:
the decision literally cannot see it. The throwaway is a pure coverage decision.

## Why it is so rare

Two gates in series, and the first swallows nearly everything:

1. The target loop returns the most-open receiver on a **"force it anyway" roll** that
   runs `50 + aggrBonus` at discipline 90+, `70` at 75-89, `85` at 60-74, and **`95` below
   60**. A low-discipline QB therefore almost never reaches the bail branch at all.
2. The bail itself requires `qbDiscipline >= 80` **and** `topOpenness < 50 - aggression·k`.

Measured by discipline band:

| band | dropbacks | throwaway | sack | scramble |
|---|---|---|---|---|
| 90+ | 41 | 2.4% | 2.4% | 2.4% |
| 80-89 | 1,397 | 0.3% | 3.3% | 0.7% |
| 70-79 | 1,070 | 0.5% | 2.4% | 0.4% |

⚠️ **The 70-79 band should be structurally incapable of throwing it away** — it is below
the `>= 80` gate — yet it shows the same rate as 80-89. Those are not decisions: they are
`selectedTarget is None`, the empty-target-list path. So **almost every throwaway in the
sim today is an accident of having no targets, not a quarterback choosing.**

## ⚠️ WHY THIS PART WAS THIN: the pocket has no TIME, so "held it too long" cannot exist

The owner's list is not six branches of one choice. Read it again and it is a **sequence** —
what a quarterback does at different POINTS in a collapsing pocket:

| when | what |
|---|---|
| immediately | first read gone, pressure already there → throw it away |
| middle | slide, climb, escape the pocket |
| late | tuck and run, or force it into coverage |
| too late | **the sack** |

⚠️ **THE SIM HAS NO WITHIN-PLAY CLOCK, SO EVERY ONE OF THOSE IS THE SAME INSTANT.**
`dropbackDepth` is a property of the PLAY CALL (3-step / 5-step / 7-step), not of what the
QB does, and `calculateSackProbability` fires **once**, before the throw resolves. There is
no duration, no degradation, nothing that "too long" could be long relative to.

So a plan that says "one `_qbUnderDuress` decision picking between six outcomes"
degenerates into a weighted pick — which is what the first draft of this part proposed, and
why it reads thin against Parts V-VII. **The phenomenon is a progression and the model was
a coin with six faces.**

## ⚠️ AND THERE ARE TWO CLOCKS, NOT ONE — coverage degrades the play as surely as pressure

The owner's original sentence was *"either there's nobody open **or** there's heavy
pressure"* — two conditions — and the first draft of this part collapsed them into one
pressure-driven progression. That is wrong, and the second condition is the more
interesting one.

⚠️ **NEITHER CLOCK EXISTS.** `calculateReceiverOpenness` is called **once** per receiver,
samples a Gaussian, and returns a number. Routes do not develop; coverage does not tighten;
a receiver is as open on the imaginary first second as on the imaginary fourth. So coverage
is a snapshot exactly as the pocket is a single roll — and between them, **nothing in a
dropback has a time dimension at all.**

**Pocket and coverage are independent, and the 2×2 is the whole play:**

| | someone open | nobody open |
|---|---|---|
| **pocket clean** | the ordinary completion | ⚠️ **the interesting cell** — he has TIME and no target |
| **pocket collapsing** | get it out, under duress | the desperate cell — bail, escape, tuck, or go down |

⚠️ **COVERAGE IS WHAT MAKES TIME DANGEROUS.** If someone is open the ball goes there and
the pocket clock never matters. The pocket only becomes a threat while the coverage
question is *unresolved* — which is precisely the top-right cell, and precisely where
"held the ball too long" happens in real football. It is a **coverage sack**, and the sim
cannot currently produce one, because holding costs nothing and openness never changes.

## ⚠️ Routes must DEVELOP, or there is no reason to hold and no decision to make

This is the piece that makes the phase model a decision rather than a countdown. Openness
should be sampled **per phase**, not once, and the depth of the route should decide when it
peaks:

- a **short** route is open early and the defender recovers;
- a **deep** route is covered early and comes open late — if there is a late.

That single change creates the actual quarterback decision: **hold on and the deep route
arrives, but the pocket degrades while you wait.** Without it the phases are just a timer
counting down to a sack, and every QB should bail at phase 1.

⚠️ It also gives `routeRunning` (**5 reads**, Part IV) a real second job — how *fast* a
receiver wins, not merely whether — and it is what would let the field graphic show a route
coming open, if that is ever built.

## ⚠️ THE NUMBER OF CHECKPOINTS IS THE PLAY'S DEPTH — and the sim already has the parameter

**Owner, 2026-08-29:** a pass play has multiple checkpoints depending on its type, the way
a run has gates — so there need to be more sampled moments where decisions can be made or
deferred.

That is the run-gate parallel made exact, and the parameter already exists.
`passPlayBook` carries a `dropback` on every one of the 24 pass plays:

| dropback | value | plays |
|---|---|---|
| short | 0 | 5 |
| medium | 2 | 7 |
| long | 4 | 7 |
| extraLong | 6 | 5 |

⚠️ **AND IT IS CURRENTLY SPENT ON A PROBABILITY PENALTY.**
`calculateSackProbability` does `rushDifferential += (dropbackDepth - 1) * 2` — that is the
whole of it. A seven-step drop is riskier by **a flat modifier**.

But a deep drop is not dangerous because of a +4; it is dangerous because **the quarterback
is in the pocket for more moments, each of which can go wrong.** That is precisely the
substitution `_resolveRunGates` already made on the ground — it replaced "a flat pass/fail
cascade in which a broken tackle was a post-hoc yardage bonus" with staged contests — and
the passing game never got it.

> **Depth should buy CHECKPOINTS, not a modifier.**

| dropback | checkpoints | what that means |
|---|---|---|
| short (0) | **1** | ball is out; barely a decision, which is correct for the quick game |
| medium (2) | **2** | one chance to hold or bail |
| long (4) | **3** | the full sequence |
| extraLong (6) | **4** | most time for the route to arrive, most time to be buried |

⚠️ **THE RISK/REWARD OF THE DEEP BALL THEN BECOMES EMERGENT RATHER THAN TUNED.** More
checkpoints means more chances to be sacked AND more chances for the deep route to come
open — which is the actual trade a quarterback makes, and today it is a hand-set constant
on one side and nothing at all on the other. The same is true of the quick game: a one-
checkpoint play is *structurally* safe, so `RB_CHECKDOWN_PRESSURE_CHANCE` and the
quick-game suppression logic stop needing to assert it.

⚠️ **A checkpoint is a moment where a decision can be DEFERRED, not only made** — which is
the owner's word and the important half. Deferring is what "holding the ball" IS, and it
has to be a real option with a real cost or the sequence collapses back into a countdown
where bailing early always wins.

⚠️ Note this also fixes a measurement artifact recorded in CLAUDE.md: the sack model's tail
was mis-shaped because **"14 of those 24 plays leave only ONE back/TE in to block"**, which
is a per-play protection fact currently folded into a single roll. Staged checkpoints let
protection be spent over time rather than averaged into one number.

## ⚠️ Checkdowns already exist — this is not new ground

`RB_CHECKDOWN_ENABLED` is on, with **two** separate triggers already modelling exactly this
split: `RB_CHECKDOWN_PRESSURE_CHANCE` (12% of would-be sacks dumped to the back) and
`RB_CHECKDOWN_OPEN_CHANCE` (**55% of "no one open" dropbacks**). The play even records
`checkdownReason` as `'pressure'` vs `'checkdown'`, and `insights.pass.checkedDown` flags a
QB who took a shallower target than the concept called for.

So the sim already distinguishes the two clocks **in its checkdown code** and nowhere else.
The phase model should absorb those triggers rather than sit beside them — a checkdown is
what a composed QB does at phase 2 with nobody deep, which is a decision the phases can
express and a flat 55% roll cannot.

## The fix: give the pocket gates, the way the run game got them

⚠️ **THE RUN GAME ALREADY SOLVED THIS EXACT PROBLEM AND THE PASS GAME NEVER GOT IT.**
`_resolveRunGates` replaced "a flat pass/fail cascade in which a broken tackle was a
post-hoc yardage bonus" with three staged contests where **the carrier's state carries
between them** — clean, contacted, fought. That is the same shape a pocket needs, and the
same reason: a single roll cannot express a sequence.

**Pocket phases, not a real-time clock.** Three discrete phases, each with a read and a
decision, state carrying forward:

| phase | the pocket | the routes | what the QB can do |
|---|---|---|---|
| **1 — clean** | holding | short routes at their peak | throw the open short one · **hold for the deep one** |
| **2 — pressured** | edge loose | intermediate arriving | throw it away · **check down** · **escape** (skill) · hold |
| **3 — collapsing** | gone | deep route at its peak, or nothing | force it · **tuck and run** (skill) · **escape and throw** (skill) · go down |

⚠️ Read the right-hand columns together: the reason to survive phase 3 is that it is where
the deep ball lives. A QB who bails at phase 1 every time is safe and never throws deep,
which is a real and recognisable kind of quarterback — and the point is that it should be a
CHOICE with a cost, not the only sane play.

⚠️ This is deliberately NOT the real-time spatial model that `FIELD_GRAPHIC_PLAN.md` costed
and deferred. Three phases is enough to make "too long" mean something — a QB who is still
holding at phase 3 held it too long, and that is a fact the feed can state — without any of
the geometry.

**Where each phase comes from** — and note that this is what finally consumes Part IV's
most-wasted attribute:

- **`blocking`** sets how fast the pocket degrades. 37 distinct values, **read once** in the
  entire engine today, and it is the natural source of the pressure signal this part has
  been missing from the start. One inert attribute and one absent input are the same hole.
- **`dropbackDepth`** biases the starting phase, as it already biases the sack roll.
- The defense's rush rating moves the transition odds, as it already moves the sack.

## ⚠️ And the outcomes are SKILLS — this part predates Part V and was never reconciled

Two of the owner's six outcomes are already in the Part V catalogue by name: **tuck and
run** and **escape and throw**. They should not be a bespoke branch inside the passing code;
they are owned abilities like a stiff arm, subject to the same rules:

- **Not everyone has them.** A QB without *escape and throw* cannot make that play, which is
  what makes quarterbacks differ under pressure without a personality table saying so.
- **They fire on a LOSS.** The pocket collapsing IS the lost contest, so the post-loss save
  model applies unchanged — no second mechanic.
- **The player still has to reach** (Part VI), so a checked-out QB with the skill goes down
  anyway.

⚠️ **THE SACK IS THE ANTI-SKILL, AND THAT FALLS OUT RATHER THAN BEING WRITTEN.** A QB who
reaches phase 3, owns nothing, and is not composed enough to bail has one outcome left. The
owner's *"take the sack — kind of an anti-flair, mostly for low rated players"* is not a
behavior to implement; it is **what remains when every other option is absent**. Which is
also why it correctly reads as a low-rated trait without the archetype being a rating proxy
(Part III).

## The decision tree, cell by cell

Three axes at every checkpoint — **pocket**, **coverage**, and **whether another checkpoint
follows** — resolved against what the quarterback actually has available.

**Coverage has three states, and the middle one only exists before the last checkpoint:**

- **OPEN** — someone is at or above the QB's comfortable-throw bar *right now*
- **DEVELOPING** — nobody yet, but a deeper route is still coming (see routes-develop above)
- **COVERED** — nobody, and nothing arriving

### ⚠️ The tiers differ in HOW MANY OPTIONS THEY HAVE, not in choosing better

This is the load-bearing idea in the whole table, and it is what stops the model needing a
"makes bad decisions" knob:

> A below-average quarterback is not choosing badly. **He has fewer legal moves**, and the
> bad outcome is what is left when the menu runs out.

| tier | rating | owns | can he… |
|---|---|---|---|
| below average | < 72 | **0 skills** | not escape, not tuck. Reads late, so DEFER is often unavailable too |
| average | 72-80 | **1 skill** | bail or check down reliably; one escape route if that is the one he owns |
| above average | 80+ | **2-3 skills** | defer, bail, escape, tuck — the pocket collapsing is survivable |

### Non-final checkpoint — another one is coming, so DEFER is on the menu

| pocket | coverage | below average | average | above average |
|---|---|---|---|---|
| clean | open | **throw** | **throw** | throw, or **defer** for the better route arriving |
| clean | developing | ⚠️ **forces it early** — cannot read that it is early | **defer** | **defer** |
| pressured | open | throw (rushed, quality penalty) | throw | throw |
| pressured | developing | **checkdown or force** | **checkdown** | defer if composed · **escape** if owned |
| collapsing | open | force it | throw | throw |
| collapsing | developing | ⚠️ **sack** | checkdown · throwaway | **escape** (skill) — and the play survives to the next checkpoint |

### Final checkpoint — nothing is coming, so DEFER is gone

| pocket | coverage | below average | average | above average |
|---|---|---|---|---|
| any | open | throw | throw | throw |
| clean | covered | ⚠️ **force it** (the interception cell) | **throwaway** | throwaway |
| pressured | covered | force · sack | throwaway | throwaway · **tuck and run** (skill) |
| collapsing | covered | ⚠️ **sack** | sack · throwaway | **tuck and run** · **escape and throw** (skills) |

### ⚠️ What splits two QBs of the SAME tier

Option count is quality. Which option gets taken is **archetype** (Part III), and whether he
reaches for it at all is **state** (Part VI). So the tables above give the menu; these give
the pick:

| axis | leans toward |
|---|---|
| **pocket vs athlete** (mental − physical contrast) | pocket QB throws it away · athlete escapes or tucks |
| **composed vs rattled** (`pressureHandling` + `attitude`) | composed defers and bails cleanly · rattled forces or freezes |

⚠️ **Two average QBs therefore play differently without any extra machinery**, which is
the whole point of deriving archetypes from a contrast rather than from a rating.

### The three cells that carry the design

1. **Clean pocket, developing coverage, below average → forces it early.** He has time and
   throws anyway, because reading "this is early, the route is still coming" is a *vision*
   check he fails. ⚠️ This finally gives `vision` (**6 reads**, Part IV) a real job — DEFER
   is a read, and failing the read is what makes a poor QB impatient rather than stupid.
2. **Collapsing pocket, developing coverage, above average → escape.** The play survives
   into the next checkpoint. This is the only cell that *extends* a play, and it is why an
   escape skill is worth owning.
3. **Collapsing pocket, covered, below average → sack.** ⚠️ Nothing is written here. It is
   the cell where every other option has been ruled out by not owning a skill, and it is
   how "taking the sack is for low-rated players" becomes true without being coded.

### ⚠️ What this predicts, and how to check it

If it is built right, these should fall out of a sim rather than being tuned in:

- throwaways concentrate in **average and above** QBs (the below-average tier mostly forces)
- interceptions concentrate in **below average** ones, and specifically at the **final
  checkpoint with a clean pocket** — the "he had all day and threw it to nobody" pick
- sacks concentrate in **below average** and in **deep dropbacks** (more checkpoints)
- **escape** plays appear almost exclusively at 80+, because they need an owned skill
- a QB's throwaway-to-interception ratio becomes a readable signature of his archetype

⚠️ Any of those coming out flat means the option menu is not actually narrowing by tier —
which is the single thing this design has to get right.

## Phase 4 — the broken play: schoolyard football

**Owner, 2026-08-29:** when the receivers have run their routes and the QB still has the
ball and is scrambling, it becomes schoolyard football — **receivers should be trying to
get open for him.**

This is not a fifth checkpoint. It is what happens **after the structure is gone**, and it
obeys different rules from everything above.

⚠️ **THE COVERAGE CLOCK INVERTS, AND THAT IS THE WHOLE MECHANIC.**

> **In structure, time favours the DEFENCE.** Routes have a designed break; miss it and the
> coverage closes. That is what makes every checkpoint above a countdown.
>
> **Off-script, time favours the OFFENCE.** Defenders are covering with their backs to the
> ball; the longer the play lives the more likely someone comes free.

Nothing in the sim expresses that today. `_resolveQbScramble` resolves the QB as a
**runner** — "SPEED drives the yardage" — and the receivers are simply not consulted. A
scramble is a rush, full stop. There is no scramble drill, no second chance to throw, and
**"escape and throw" does not exist** (Part I's catalogue).

### What changes once structure is gone

| | in structure | broken play |
|---|---|---|
| openness comes from | `routeRunning` vs coverage | **`instinct`** — does the receiver recognise it and break off? |
| the trend | tightens with the route's break | **loosens the longer it lasts** |
| defender's job | run the coverage | **`discipline`** — stay on the man while the ball moves |
| QB throw | from the pocket | on the run — `armStrength` matters more, `accuracy` degrades |
| play call | governs everything | **irrelevant — it is over** |

⚠️ **`instinct` (9 reads) and `discipline` (26) become the deciding pair**, and neither is
the attribute that decided anything before the play broke. A receiver who runs beautiful
routes but does not read a scramble is a different player from one who does — a distinction
the sim currently cannot make, because `routeRunning` is the only separation input there is.

⚠️ **AND THIS IS THE NATURAL HOME FOR DEFENSIVE FLAIR** (Part III's gap). The defender's
side of a broken play is a real decision: hold the man, or leave him and break on the
quarterback. Getting it right is a play; getting it wrong is a touchdown. That is a skill
worth owning, and it is defensive, and it fires on a contest the defence was otherwise
losing — the same post-loss shape as everything else.

### Getting in, and getting out

- **The way in is the `escape` skill.** That is what makes escape worth owning beyond
  surviving one checkpoint: it does not merely extend the play, it moves the play into the
  phase where *time is on your side*.
- **A below-average QB never gets here at all** — no escape skill, so a collapsing pocket
  ends in the sack cell. Which is another way the option menu narrows by tier without
  anything being written.
- **It has to end, and the rushers are what end it** (owner, 2026-08-29). The pursuit is
  still coming, so a broken play gets **a couple of checkpoints, not unlimited time**, and
  the menu narrows to four:

  | outcome | note |
  |---|---|
  | throw to a receiver | the scramble-drill completion — the big play |
  | throw it away | now trivially legal; he is outside the pocket |
  | pull it down and run | `_resolveQbScramble` as it works today |
  | **get sacked** | ⚠️ the sim cannot currently produce this — a scramble is always a run |

  ⚠️ **DEFER SURVIVES, BUT ONLY ONCE.** Two checkpoints means exactly one decision to
  extend, which is what keeps this bounded without a hard timer: the loop cannot run away
  because there is nowhere for it to run to.

⚠️ **SO PHASE 4 IS A MINIATURE OF THE POCKET SEQUENCE, NOT A NEW MECHANISM** — same staged
shape, fewer checkpoints, narrower menu, and both clocks inverted. That is worth stating
because it means it costs almost nothing extra to build once the checkpoint machinery
exists.

⚠️ **AND ITS CLOCK IS THE QB'S OWN LEGS.** What paces the pursuit is his speed and agility
against the rush, so **an athlete QB genuinely gets more schoolyard time than a pocket
one** — the archetype axis from Part III stops merely choosing *which* option he takes and
starts deciding *how many he gets*. Escape is therefore worth more to an athlete than to a
pocket passer, which is the right answer arrived at without a special case.

### ⚠️ Why this cell is worth the work

Everything above makes a quarterback's *failures* legible — forced throws, sacks, bails.
This is the only part that makes his **best moments** legible, and they are the ones a fan
remembers. It is also the cheapest place in the whole plan to put a play marker, since a
broken-play completion is self-evidently exceptional and needs no gate at all.

## Calibration guardrail

⚠️ Raising throwaways necessarily lowers something else. Completion rate is already **72.5%
against a real-world ~65%**, so the honest source is *forced throws that currently complete*
— not sacks. Watch the interception rate too: a throwaway is the alternative to a bad
decision, so if picks do not move at all, the forcing branch is not being reached.
`SACK_PROB_CAP` was retuned once by chasing a mean while the tail was the fault; measure the
distribution.

---

# Part II — Marking the plays only good players make

## The report

> "It's really hard to see when players are making plays, and what separates better
> players from average ones. There are things players do — stiff arms, hurdling, diving,
> reaching for yards — based on attributes like xFactor or creativity. It would be
> interesting to mark plays where a player did something out of the ordinary, similar to
> clutch or choke."

## ⚠️ Measured: these are FAR too common to mark as-is

Over 20 games / 3,090 plays:

| act | per game | share of plays |
|---|---|---|
| runner move attempted | **17.85** | 11.6% |
| ...succeeded | 14.65 | 9.5% |
| stiff arm | 9.40 | 6.1% |
| spin | 6.15 | 4.0% |
| hurdle | 2.30 | 1.5% |
| stretch for the marker | 6.25 | 4.0% |
| diving catch | 2.05 | 1.3% |
| **existing clutch marker** | **0.30** | 0.19% |
| **existing choke marker** | **0.05** | 0.03% |

**A flair act happens roughly 24 times a game. Clutch fires 0.3 times.** Marking every
stiff arm would put a badge on one play in nine — which is not a highlight, it is
wallpaper, and it would drown the clutch marker that already works.

⚠️ **So the whole design problem is the GATE, not the plumbing.** The plumbing already
exists and is proven: `play.isClutchPlay` / `clutchPerformers` / `chokePerformers` ride the
play payload and `GameModalNew.tsx` already renders them. A skill marker is the same
mechanism with a different trigger — which is why this is the cheap version of the field
graphic rather than a second system.

## What "out of the ordinary" should mean

Clutch keys off a **mental-state swing**. The analogue here is not "did something
audacious" — that is 24 a game — but **"did something a lesser player would not have
managed."** Three candidate gates, most likely combined:

1. **The margin was the player's own.** The move succeeded and the deciding term was the
   player's attribute rather than the roll — i.e. an average player at that position
   would probably have failed the same contest. This is the one that literally answers
   "what separates better players from average ones", and every one of these contests
   already computes the number it needs.
2. **Difficulty.** A hurdle (2.30/game) is four times rarer than a stiff arm (9.40) and
   should not be worth the same badge.
3. **Consequence.** The act produced a first down, a score, or an explosive gain. Free to
   compute and it is what a viewer would call a play.

⚠️ **Target rate: about 1-2 a game.** Enough that most games have one and it is worth
looking for, rare enough that it means something. That is 5-10% of flair acts surviving
the gate — so the gate has to be genuinely selective, and gate 1 is the one that carries
the meaning.

⚠️ **DO NOT REUSE THE CLUTCH BADGE.** They answer different questions — clutch is *mental
state under pressure*, this is *skill creating something*. A player can be both on one
play (a rattled star making a great move), and collapsing them would lose exactly the
distinction that makes either interesting. Separate flag, separate colour, same rail.

## Why this is worth doing before the field graphic

`FIELD_GRAPHIC_PLAN.md` measured that quality is invisible because watching the ball is a
biased estimator — the ball goes to whoever won, so a viewer never sees the 47% of
matchups that were lost. Its fix is a large rendering project.

**This is the same goal for a fraction of the cost.** It cannot show the losses, but it can
name the wins, attributably, in a rail that already exists — and it makes `xFactor` and
`creativity` visible for the first time, which is the reason the runner-move feature was
built (those attributes were "nearly inert in resolution" before it).

## Naming

Follows the house rules: formal or durable, one word preferred, timeless. `Clutch` and
`Choke` are the existing pair, so this wants to sit beside them without echoing them.
Candidates worth weighing rather than a recommendation yet — the mechanic should be built
first and named for what it actually rewards.

---

---

# Part III — Archetypes, and flair for the defense

**Owner, 2026-08-28:** an extended catalogue of flair plays, especially for QBs, and
**players should have archetypes** — "not all QBs will pull down the ball and run, some
might just throw the ball away, some might take the sack (kind of an anti-flair, mostly
for low rated players), some might roll out and try to make a play."

## ⚠️ First: defenders have NO flair today, so there is nothing to mark

Checked rather than assumed. `_flair()` is called **four times in the whole engine**, and
every subject is offensive:

| call | subject |
|---|---|
| runner move — elect | carrier |
| break-through | carrier |
| stretch for the marker | carrier |
| diving catch | receiver |
| `flairOf` — coffin-corner punt | kicker |

The only other reads of `creativity` / `xFactor` are `qbMobility` and a QB throw-quality
argument — offensive both — plus two attribute LISTS used for serialization, not
resolution.

⚠️ **AND THE ASYMMETRY IS SHARPER THAN "NOT YET DONE".** In the runner-move contest a
defender resists with `tackling × 0.65 + discipline × 0.35`: skill and composure, no
creativity, no xFactor. **Defenders are the thing flair is used AGAINST, never a thing
that has any.** They can nullify a hurdle; they cannot do anything a marker would notice.

So this is not a gate change, it is the same feature the runner moves were — those
attributes were "nearly inert in resolution", and that was fixed **for the offense only**.
The defensive half was never built. Candidate acts, each with a contest already in place
to hang off: jumping a route for the interception, the strip attempt at the tackle, a
gambling break on the ball that either takes it away or surrenders the completion.

⚠️ **`players.archetype` / `players.demeanor` DO NOT EXIST.** CLAUDE.md calls them
"legacy-nullable"; the columns are absent from the model and from a live database. The real
precedent for an assigned trait is `personality` (1 of 28) and `quirk` (1 of ~20).

## ⚠️ Measured: an archetype CAN be derived from attributes — but only from a CONTRAST

The obvious risk is that any attribute-derived archetype collapses into a rating ladder,
because generation makes good players good at everything. That risk is real and this
codebase has already been bitten by it (`flairOf` correlates **+0.77** with `instinct`,
which is why the audible grid uses `_undiscipline` instead). Measured over 32 production
QBs, every single attribute correlates with overall rating:

| | corr with rating |
|---|---|
| vision | +0.53 |
| instinct | +0.51 |
| xFactor | +0.47 |
| creativity | +0.39 |
| accuracy | +0.38 |
| discipline | +0.35 |
| agility | +0.33 |
| **pressure handling** | **−0.11** |

**So any single-attribute archetype is a rating ladder wearing a costume.** But the
attributes form two clusters that correlate **negatively with each other** (−0.20 to
−0.34): a MENTAL/pocket group (creativity, xFactor, discipline, instinct, focus, vision)
and a PHYSICAL group (agility, speed, accuracy). And the contrast between them is nearly
free of quality:

| axis | corr with rating |
|---|---|
| mental cluster alone | **+0.53** — a ladder |
| physical cluster alone | **+0.29** — a ladder |
| **mental − physical** | **+0.14** — a STYLE axis |
| **pressure handling** | **−0.11** — a second style axis |
| the two axes against each other | **−0.01** — genuinely independent |

⚠️ **THAT IS THE WHOLE DESIGN CONSTRAINT IN ONE LINE: build the archetype from the
CONTRAST, never from a cluster.** Both axes are rating-neutral and orthogonal to each
other, which is exactly what an archetype needs and what no single attribute provides.

The 2×2 populates on the live league, and the owner's four examples land in it
unprompted — which is the encouraging part, since the axes were chosen from the
correlation structure rather than from the list:

| quadrant | QBs | mean rating | what they do under duress |
|---|---|---|---|
| athlete / composed | 7 | 73.4 | rolls out and makes a play |
| athlete / rattled | 10 | 73.4 | pulls it down and runs |
| pocket / composed | 9 | 73.8 | throws it away |
| pocket / rattled | 6 | 79.7 | takes the sack |

Three of the four sit within 0.4 rating points of each other. The fourth is 6 higher on
**n = 6**, which is small-sample noise rather than signal — but it is the number to re-check
at league scale before committing.

### ⚠️ How to keep "taking the sack is for low-rated players" true anyway

The owner's intuition and rating-neutrality look contradictory and are not. Resolve it as:

> **The archetype decides WHAT you do under duress. The rating decides HOW OFTEN you are
> under duress at all.**

A well-rated pocket/rattled QB rarely faces a collapsed pocket with nobody open; when he
does, he goes down. A poorly-rated one faces it on a third of his dropbacks. The
sack-taker therefore reads as a low-rated trait in the box score — which is what a viewer
notices — without the archetype itself being a rating proxy. That also keeps the axis
honest: if archetypes were assigned by rating, every bad QB would be the same bad QB.

### Why derive rather than assign

`personality` and `quirk` are assigned strings, and that is right for flavor which should
not follow from ability. An archetype is different: it describes how a player *plays*, so
it should be readable off who they are — a scout looking at the attributes should be able
to see it coming, and a player's style should shift if their attributes shift with age.
Deriving it also means no column, no migration, and no generation change.

⚠️ Derive it **once per player per season and cache it**, not per snap: `_scoutError`
already sets the precedent that a belief re-rolled every call produces incoherent
behavior, and an archetype that flickers between snaps is the same failure.

---

# Part IV — Do we need new attributes? No. Eight already exist with no job.

**Owner, 2026-08-28:** "I also wonder if there are attributes we can add to flesh out
archetypes and flair for each player."

⚠️ **MEASURED, AND THE ANSWER IS THE OPPOSITE OF ADDING.** Comments and docstrings stripped
(prose like "reaches the marker" otherwise inflates `reach` from 11 to 65), here is how
hard each attribute actually works in `floosball_game.py`:

| attribute | reads | spread in the live league |
|---|---|---|
| `blocking` | **1** | 55-93, 37 distinct |
| `clutchFactor` | 2 | **0 for all 480 players — deprecated on purpose** |
| `resilience` | **2** | 33-100, 61 distinct |
| `selfBelief` | **2** | 32-100, 61 distinct |
| `attitude` | **3** | 32-100, 63 distinct |
| `creativity` | **3** | 60-100, 41 distinct |
| `luckModifier` | 3 | −5..+5, 11 distinct |
| `xFactor` | **3** | 52-100, 47 distinct |
| `routeRunning` | 5 | |
| `vision` | 6 | |
| `pressureHandling` | 7 | −10..+10, 21 distinct |
| `hands` / `determinationModifier` | 8 | |
| …then the workhorses | | |
| `power` | 30 | |
| `discipline` | 26 | |
| `agility` | 19 | |

**Eight attributes are read four times or fewer.** Three of them — `resilience`,
`selfBelief` and `attitude` — carry the **widest spreads in the entire set** (a 68-point
range across 61-63 distinct values) and are read **two or three times each**. That variety
is being generated, stored, shown on the player page, and then thrown away at resolution.

⚠️ **`blocking` is the single most wasted**: a whole skill dimension, 37 distinct values,
**read once**.

⚠️ **`clutchFactor` is NOT a candidate — it is deliberately dead.** `floosball_player.py`
hardcodes `self.clutchFactor = 0` with a comment saying the column is kept only so DB sync
does not break. Do not revive it on the strength of its name; the clutch marker that exists
is computed from mental-state swings, not from this.

## Why adding would make archetypes WORSE, not better

The archetype axes in Part III are built from `creativity` + `xFactor` (**3 reads each**)
against the physical cluster, with `pressureHandling` (**7 reads**) as the second axis. So
**the archetype work already IS the plan for putting inert attributes to work** — it is the
same project, and the runner-move feature was the first instalment of it ("xFactor and
creativity were nearly inert in play resolution before this").

Adding a ninth unused attribute does not create style. It creates another number on the
player page that nothing reads, and it dilutes the ones that could be carrying the
distinction. **The variety is already generated; the engine simply does not consult it.**

## What to give the inert ones, if a job is wanted

Each of these has a natural home in exactly the work Parts I-III describe, which is the
argument for using them rather than inventing more:

| attribute | the job it is missing |
|---|---|
| `resilience` | how a player carries a FAILED flair attempt — a missed hurdle should cost a brittle player more than a resilient one |
| `selfBelief` | whether they try again after failing one, this drive or this game |
| `attitude` | whether a flair act is selfish or situational (hero-ball vs taking what is there) |
| `blocking` | the pocket's integrity — which is precisely the pressure term Part I needs and cannot currently see |
| `luckModifier` | the coin-flip tail on an audacious act, where a small nudge is exactly right |

⚠️ **`blocking` is the one to do first**, because it is not merely underused — Part I
established that the QB duress decision **cannot see pressure at all**, and an offensive
line's blocking is the most natural source of that signal. One inert attribute and one
missing input turn out to be the same hole.

---

# Part V — Skills as owned abilities: what a player has learned

**Owner, 2026-08-28/29.** Players roll on BASE attributes (speed, power, agility, arm
strength, accuracy, hands, reach). On top of that they own **skills** — stiff arm, hurdle,
spin, one-armed catch, diving catch, stutter step, tuck and run, escape and throw — learned
at higher skill levels and unlockable in offseason training. **If a player LOSES the base
head-to-head, a skill can give them a boost to make the play anyway.** Average and
below-average players have one skill or none.

> "Players now have more than just attribute numbers — they have skills that they've
> learned, and fans can see what they are capable of."

## ⚠️ Why "lose first, THEN spend the skill" is the load-bearing part

It is not how the sim works today. A runner move is currently folded into the roll as a
PRE-EMPTIVE bonus (`carrierRating = bestVal + RUN_MOVE_BONUS`), one roll decides
everything, and `_miss` is a relabel applied afterwards. A post-loss save is materially
different and better on three counts:

- **It cannot inflate the baseline.** A player who WINS the contest never spends the skill,
  so league rates barely move and the recalibration is small. A pre-roll bonus lifts
  everything, which is why the run gates needed seven tuning passes.
- **It only fires in the moments worth watching.** The near-miss becomes the highlight.
- **It is legible.** "He lost that rep and got out of it anyway" is a sentence a fan can
  read; "+7 to his contact rating" is not.

## ⚠️ THIS DISSOLVES PART II'S ENTIRE PROBLEM

Part II's difficulty was that flair acts happen ~24 times a game — runner moves alone are
one play in nine — against a clutch marker that fires 0.3 times, so a badge on every stiff
arm would be wallpaper. The whole design there was the GATE: how do you pick the
exceptional ones out of the ordinary ones?

**Under this model the question disappears.** A skill only fires on a rep the player was
LOSING, so **every skill use is by construction a play they would otherwise have failed.**
There is nothing to select — the mechanic is its own filter. The marker becomes "a skill
fired", which is nameable ("stiff arm", "one-armed catch") rather than a generic badge.

Volume drops on two independent axes at once — ownership, and the loss condition — which
takes runner moves from 17.85 a game toward a few, exactly the band a marker wants.

## ⚠️ The rating trap, and why the owner's version does NOT fall into it

Part IV measured that every attribute correlates **+0.33 to +0.53** with overall rating, so
anything derived from attributes drifts into a rating ladder. Skills unlocked "at higher
skill levels" look like they should trip that — and they do not, because of the split the
owner drew:

> **Quality decides HOW MANY skills you have. Identity decides WHICH ones.**

That is the same resolution Part III reached for the sack-taker (archetype = what you do,
rating = how often you must). A 94-rated back has three skills and is genuinely more
capable; *which* three is who he is, and among the many players holding two, the pair is
the archetype. ⚠️ **Never let rating pick WHICH** — that is the version that collapses,
and it is the version where every elite back is the same elite back.

Offseason training choosing the unlock is ideal here: it makes the choice a player's own
history rather than a derivation, and it gives training something concrete to grant.

## Measured: what a skill-count curve does to the real league

192 rostered players, ratings 60-94 (p25 70, median 74, p75 80). A candidate curve —
**0 skills below 72, 1 at 72+, 2 at 80+, 3 at 88+**:

| skills | players | share |
|---|---|---|
| **0** | 62 | **32%** |
| 1 | 77 | 40% |
| 2 | 45 | 23% |
| **3** | **8** | **4%** |

**Eight three-skill players in the entire league.** That is rare enough that a fan could
name them, which is the point. And a third of the league owning nothing is a real
population rather than a rounding error — the baseline that makes the rest legible.

**64% of ball-handling starters would own at least one skill**, so roughly a third of
touches come from a player with no save at all.

⚠️ Both thresholds are design calls, not derivations. At 88 the top tier is 8 players; at
86 it would be perhaps twice that. Choose them against how often a fan should see something
special, then hold them — the curve is the feature.

## The three layers, and where the inert attributes land

This does not replace the flair model, it completes it — and it gives Part IV's unused
attributes their jobs:

| layer | decided by | question |
|---|---|---|
| the contest | base attributes | did you win the rep |
| the reach | `creativity` / `xFactor` | do you TRY something (3 reads each today) |
| **the save** | **the owned skill** | what you can try, and how well |
| the cost | `resilience` / `selfBelief` | what a FAILED save does to you, and whether you reach again |

## Catalogue — the acts that exist, and the ones that do not

| skill | today |
|---|---|
| stiff arm / spin / hurdle | BUILT, but **every carrier can elect all three** |
| diving catch | BUILT (`_diveCatch`), universal |
| stretch for the marker | BUILT, universal |
| coffin-corner punt | BUILT, `flairOf`-gated, universal |
| **one-armed catch** | ❌ |
| **stutter step** (receiver separation) | ❌ |
| **tuck and run** | exists as `_qbTucksAndRuns`, not owned |
| **escape and throw** | ❌ — escaping always ends in a run (Part I) |
| **any defensive skill** | ❌ — defenders have no flair at all (Part III) |

So the conversion is smaller than it sounds for the offense (the acts exist; ownership is
what is new) and is genuinely new work for the QB duress set and the whole defensive side.

---

# Part VI — The player still chooses, and right now that choice barely exists

**Owner, 2026-08-29:** the player still has to decide whether to reach for a skill —
"it's the difference between a completely locked in player and one who has checked out."

⚠️ That points at mental **STATE**, not the trait, and the code does not currently give it
that authority — in one of the two paths it gives it none at all.

## Measured: two election paths, and they disagree about whether state exists

| path | formula | state weight |
|---|---|---|
| `_runnerMove` | `0.05 + 0.18·flair + 0.06·state` | **0.06** |
| `_contactContest` | `0.18 + 0.55·flair` | **none** |

⚠️ **`flairOf` IS PURE TRAIT.** It is creativity + xFactor and nothing else. CLAUDE.md
describes willingness as *"`_flair` … plus mental state (`_confidenceState` +
`_determinationState`)"* — that is the DESIGN; the function never sees state. Only
`_runnerMove` adds it, separately, at `RUNNER_MOVE_STATE_K = 0.06`.

So a carrier at rock bottom and one on fire elect a move at **the same rate** whenever the
contest runs through `_contactContest`, and differ by at most **six percentage points**
elsewhere — against a flair term worth 18 to 55. "Locked in versus checked out" is
currently a rounding error on one path and literally nothing on the other.

⚠️ **The duplicated decision is a defect on its own merits**, independent of any redesign:
the same question is answered two ways and only one of them knows how the player feels.
Same class as the two copies of the transplant price.

## What Part VI needs

1. **Teach `_contactContest` to see state.** Non-negotiable — it is the path that cannot.
2. **Give state real authority.** At 0.06 it cannot express "checked out"; a genuinely
   disengaged player should approach *never reaching*, which means state must be able to
   drive the elect chance toward zero on its own rather than shading it.
3. **⚠️ Add `attitude` as the disposition underneath.** 32-100 spread, 63 distinct values,
   **3 reads** — one of Part IV's most-wasted attributes, and it is the trait version of
   exactly this axis. Confidence and determination are in-game STATE; attitude is the
   standing disposition. High attitude in a bad state reaches anyway; low attitude checks
   out sooner. That is "locked in versus checked out" as both a person and a moment.

⚠️ **The consequence worth having: ownership and USE come apart.** If checked-out genuinely
suppresses reaching, a three-skill star having a bad afternoon plays like a one-skill
player — visibly, in the feed. That is a thing a fan notices and talks about, and it is
free once state has authority.

---

# Part VII — Luck

**Owner, 2026-08-29:** "lucky players just seem to have things go their way more often than
not **when they shouldn't**, and unlucky just the opposite."

## ⚠️ It already exists, and it is well-positioned

`luck_modifier` is on `player_attributes` today: assigned `randint(-5, 5)` at generation,
**uniformly distributed** (14-20 players at each of the eleven values across a 192-player
league), and — measured — **`corr(luck, rating) = −0.02`**. Completely free of quality,
which is exactly what an axis like this needs and what no other attribute in Part IV's
table manages. Do not add a column.

⚠️ **But its three uses are FLAT ADDITIVE BONUSES** — two fumble-resist calculations and
one sack check, each adding luck straight into a rating sum. **A flat bonus is not luck, it
is a small attribute.** It shifts the mean, which is the one thing luck should not do.

⚠️ **And it is invisible.** Nothing in the frontend surfaces it, so nobody can perceive the
thing whose entire point is being perceived.

## "When they shouldn't" is the whole design constraint

Luck has to act on the **tail, not the mean** — on outcomes that were going the other way.
Which makes it **exactly the same shape as an owned skill**: both fire only *after* the
player has lost the contest.

> **A skill is a save you EARNED and can name. Luck is a save you were BORN with and
> cannot.**

That is the synthesis, and it falls out of the two ideas meeting rather than being designed.
It also supplies the guardrails:

- **Luck must be far weaker than a skill.** A skill is a real rescue; luck is a nudge at
  the margin. If they are comparable, luck becomes a free skill and the ownership model
  the whole of Part V rests on stops meaning anything.
- **Luck applies where skills do not** — which is what stops a zero-skill player being
  purely hopeless. A third of the league owns nothing (Part V); luck is what still lets
  one of them come up with something, rarely, and it is the reason those players are not
  simply worse in every frame.
- **Do not display the number.** The owner's word is *"seem"* — the perception is the
  feature. Showing `Luck: +4` turns a run of fortune into an explanation and kills it.

## Where it should be felt

The play marker from Part II gains a natural pair, and the distinction is exactly the one
a fan would draw watching:

| what happened | marker |
|---|---|
| lost the rep, spent an owned skill | **made a play** — named ("stiff arm", "one-armed catch") |
| lost the rep, no skill, luck intervened | **got away with one** — unnamed |

⚠️ Unnamed on purpose. A named luck event is an explanation; an unnamed one is a shrug,
which is what luck feels like. Over a season the tally is what makes it visible — "this
club has got away with eleven of those" — rather than any single play.

---

# Wiring log — what is live, and the wall the rest is behind

## Status, 2026-08-29 (branch `feature/pocket-checkpoints`)

**Part I — LIVE.** The pocket is a sequence of checkpoints, routes develop toward a peak,
the quarterback walks the checkpoints and defers / throws / forces / checks down / throws
away / escapes / is sacked. Phase 4 (the broken play) is live. Throwaways went 0.5% -> 3.4%
of dropbacks, which is the code's own NFL benchmark and the report this plan opened with.

**Part V — LIVE (ownership AND the save).** `skills.py`: quality decides how many, identity decides
which. Measured on 192 real rostered players, 32/45/20/2% own 0/1/2/3 skills, across 27
distinct sets. The pocket layer consumes owned skills instead of deriving them from
mobility. The save is wired into the run game: `_contactContest` resolves the base contest on
power and discipline, and only a carrier who LOST it and OWNS a move may spend it, with the
chance scaled by how badly he lost. ⚠️ The split is a RE-ATTRIBUTION, not a new source of
broken tackles — a landed save is an extra break on top of a resolved contest where before
it was folded into the same roll, so `RUN_CONTACT_SAVE_OFFSET` takes the base down by what
the save gives back. Uncompensated, saves landing on 2.3% of contests took ypc 3.84 -> 4.13.
Landed: ypc 3.92, break rate 28.9% against a 28.0% baseline, stuff rate unmoved. Controlled,
owning a move is worth +2.76pp of break rate; a third of the league owns none and is now
genuinely worse at breaking a tackle rather than merely no better.

⚠️ STILL PRE-EMPTIVE ELSEWHERE: `_runnerMove` (the post-contact bonus-yards path), the
diving catch and the coffin-corner punt are all still universal and unowned. They are the
same conversion and want the same treatment.

**Throw distance — LIVE.** Owner question, 2026-08-29: is under-center vs shotgun modeled,
and does the drop depth affect how far he can throw? Answers: no formation model exists
anywhere, and `dropbackDepth` reached exactly ONE thing in the engine — the sack
probability. It never touched throw quality, throw distance or arm strength, and there was
no range model at all (arm gated distance only on the hail-mary heave cap). The release
point is now behind the line, the ball travels air yards + drop depth, and beyond a
quarterback's comfortable range the throw degrades.

**Part II — LIVE, as `Craft`.** ⚠️ AN EARLIER REVISION OF THIS LINE SAID PART II WAS
"DISSOLVED" BY PART V AND THAT WAS HALF TRUE AND MISLEADING. Part V dissolves Part II's
DESIGN PROBLEM — the gate — because a skill only fires on a rep the player was losing and
its chance IS his own attribute, which is gate 1 arrived at by construction rather than by
threshold. It does NOT deliver Part II's ACTUAL ASK, which was a marker a fan can see. That
is now built: `play.isCraftPlay` / `craftPerformers` / `craftPlayerName` / `craftSkill`,
carried by all four payload sites and the API layer. Measured 1.43-1.64 a game against the
plan's 1-2 target band, down from 14.65 successful moves a game. Named `Craft` because it
rewards what a player has LEARNED; a separate marker from clutch, per the plan's explicit
instruction, since a player can be both on one play. ⚠️ FRONTEND RENDERING IS NOT DONE —
the payload carries it and nothing draws it yet.

## The skill catalogue, and the two kinds

⚠️ **A SAVE NEEDS A CONTEST TO LOSE, AND NOT EVERY POSITION HAS ONE** (owner, 2026-08-29):
*"kickers will probably be pretty light since there isn't really a contest for their plays,
they just do them or they don't. it makes sense that they can do more special abilities
like coffin corners."* That is a second KIND, not a special case:

| kind | when | gated by |
|---|---|---|
| **SAVE** | rescues a rep already LOST | `attemptSave`, scaled by the deficit |
| **ABILITY** | unlocks something others cannot attempt, or lifts a limit | ownership alone |

⚠️ **An ability must never be routed through `attemptSave`** — it has no deficit, so the
term reads 0 and every ability gets a flat `SAVE_BASE` roll, turning "he can do this" into
"he does this 42% of the time". `attemptSave` refuses non-saves outright.

**Live (11):** carriers `stiff_arm` / `spin` / `hurdle` (saves at contact); receivers
`one_armed_catch` (rescues a BADLY THROWN ball — what the `bailouts` stat already counts)
and `contested_catch` (rescues one thrown into coverage), plus `diving_catch` (an ABILITY —
laying out extends catch RANGE before the ball resolves, so it is not a rescue and must not
be paid twice); quarterbacks `tuck_and_run` / `escape_and_throw` / `pump_fake`, all
abilities that unlock a branch of the pocket walk or buy a checkpoint; kickers
`coffin_corner` and `long_range`, abilities by the nature of the position.

⚠️ **NOTHING ENTERS `CATALOGUE` WITHOUT A CALL SITE.** An entry the engine never consumes
looks identical to one that works — the player owns it, the UI lists it, it never fires.
That is how the weather vocabulary shipped with ten authored keys read by nothing.
`test_player_skills.py` sweeps the catalogue against the engine. **Designed-but-unbuilt
skills belong in this document, not in the code.**

### All 18 are live. Where each one attaches

⚠️ **A SAVE WITH NO SITUATION OF ITS OWN IS A FOURTH GENERIC MOVE WEARING A NEW NAME.** The
four below are the ones whose whole identity is WHERE they fire, and each is pinned by a
regression, because a miswiring here does not break anything — it quietly turns the skill
into something else.

| skill | fires only when | hook |
|---|---|---|
| `jump_cut` | GATE 1 only — avoiding a man IN THE HOLE, not beating a tackler downfield | `_contactContest(gate=1)` |
| `second_effort` | the carrier was STOPPED (`yardage <= 0`) | the `stuffs` condition |
| `toe_tap` | the throw was aimed at the boundary | `play.targetSideline` |
| `off_platform` | the pocket had broken down **and** the ball came out below the bad-throw bar | `_pocketSequence` + `BAD_THROW_THRESHOLD` |

⚠️ **`off_platform` NEEDS BOTH CONDITIONS.** Pressure is a STATE and a state cannot be lost;
what he lost is the THROW. Gating on pressure alone would fire on every pressured dropback.

⚠️ **`back_shoulder` ACTS ON THE BALL, `contested_catch` ON THE CATCH.** That is what lets
the quarterback's skill and the receiver's both exist on one throw without being the same
mechanic — the QB places it where only his man can reach it (raising openness, which the
INTERCEPTION model also reads, so a rescued throw is correctly less pickable), the receiver
wins a ball thrown into coverage. If `back_shoulder` ever starts adjusting catch
probability instead of openness they have collapsed into one skill.

⚠️ **`hang_time` AND `knuckleball` ARE NOT THE SAME SKILL.** `hang` was a property of the
PUNT TYPE alone — a pin or coffin hangs, a boomer does not — so no kicker could put one up
on a punt hit for distance. `hang_time` is that ability and cuts both ways by construction:
the coverage arrives with the ball, so more are fair caught AND more are muffed.
`knuckleball` makes the ball hard to HANDLE without hanging it, so it buys muffs alone and
no fair-catch benefit.

Measured firing rates, per game: back-shoulder 0.44, off-platform 0.27, second effort 0.17,
toe tap 0.14, jump cut 0.11 — on top of the carrier and receiver saves already live. Craft
totals 2.50 a game across ten skills. Completion is unmoved from the pre-wiring baseline
(67.39% both arms), so the two save offsets are absorbing what the saves give back.

### The route takes time — and that is what unblocked the last three

⚠️ **Owner, 2026-08-29: "routes also take time and shouldn't be decided at stage 1."** They
were. `calculateReceiverOpenness` rolls ONCE at the snap and `developmentFactor` applied a
fixed multiplier to that single number, so a receiver won or lost his matchup before the
ball was snapped and the checkpoints merely REVEALED a figure already decided. Nothing
happened between them.

That is the same fact as "these three skills have nowhere to attach": a skill that beats
coverage at the break needs a break to EXIST, and a save needs a beat that can be LOST.
`routes.resolveDevelopment` now resolves each checkpoint as its own contest, drawn around
the developing mean, and `stutter_step` / `double_move` / `anticipation` are live.

⚠️ **RESOLVED ONCE AND CACHED.** The walk reads a checkpoint many times over — the throw
test, the defer comparison, the value ranking, the outcome — so drawing per read would have
them disagreeing about the same instant. That is incoherence, not variance.

⚠️ **PRESERVING THE MEAN DOES NOT PRESERVE ANYTHING DOWNSTREAM OF A THRESHOLD.** The draw is
symmetric and leaves average openness exactly where it was, which is what protects
everything calibrated against the curve — and the throw bar is a THRESHOLD, so for a mean
sitting above it, variance REDUCES the chance of clearing it. That alone took throwaways
3.56% -> 5.14%, past the target band, with nothing else changed. `THROW_BAR` 42 -> 39.
**Any future change adding variance to openness has to re-check that constant.**

⚠️ **TWO SIZING FAULTS, BOTH OF WHICH RECREATED PART II'S WALLPAPER.** A receiver first got
a save attempt at EVERY checkpoint, and the stutter step fired **7.84 times a game** — one
play in six. It is one attempt per ROUTE now. And a save was marked whether or not the ball
came his way: every receiver on the field runs a route, so a badge was landing on men who
were never targeted. The trajectory change is kept either way (a receiver coming open
genuinely changes what the QB reads) but the MARKER only fires if he was thrown to.

⚠️ `double_move` **exists only BEFORE the break** — it sells one move to win a LATER one, so
at or past the peak there is no later beat and only the stutter step is available. Without
that the two are one skill with two names.

⚠️ `anticipation` reads **one** beat ahead. Reading the whole play at its peak is not
anticipation, it is clairvoyance.

Craft now totals ~4 a game across 12 named acts — 2.8% of plays, well inside the "one play
in nine" that Part II rejected as wallpaper.

## The route tree and the concept playbook

⚠️ **THERE WERE NO ROUTES** (owner, 2026-08-29: *"I don't think there's anything that
defines quickouts, slants, comebacks, curls, square in/out, corner, posts, go routes"*).
`PassType` is a DEPTH BAND and nothing else — its own enum comments name real routes only
as examples of a band, and the play-by-play says "out route" and "comeback route" as pure
phrasing over a number.

⚠️ **AND THAT MADE DEPTH AND DEVELOPMENT TIME THE SAME VARIABLE**, which is precisely wrong
for the routes that matter. 19 routes now carry `breaksAt` (when it comes open) and `decay`
(how fast the defender recovers), and depth still comes from the tier so everything keyed
on `PassType` is untouched.

Built against an owner-supplied reference (throwdeeppublishing.com), which corrected three
things intuition got wrong and which are each pinned by a test:
- a **go route is SLOW**, not fast. "A race, not a break" had it peaking at checkpoint 3 —
  the QUICKEST deep route in the tree. You have to run past the man first; the race is the
  DECAY, not the break.
- a **drag is QUICK** (6-8 yards). It had been the latest-breaking medium route.
- **post and corner are 10-12 yards**, so they belong with the dig and the curl. Only the
  go, the seam and the wheel are genuinely deep.

⚠️ **THE SIM'S BANDS RUN DEEPER THAN REAL FOOTBALL** (its `long` averages 17 air yards
against the reference's 10-12), so routes are placed by their ORDER in the tree rather than
by matching yardages. Do not re-band them off the reference's numbers.

### The playbook calls concepts

⚠️ **A TREE NOBODY CALLS FROM IS A LIST OF NAMES.** With routes drawn at random inside
whatever band a play asked for, the ten most-targeted routes came out **90% quick game**,
`curl` at 1.4%, and nothing deeper thrown at all. The 24 plays are now CONCEPTS naming real
routes per receiver — Mesh, Dagger, Flood, Four Verticals, Smash, Sail, Levels, Y-Cross —
and the depth band falls out of each route's tier. 18 distinct routes are targeted in a
game. The pools are DERIVED from the book, so a new concept is playable the moment it is
added rather than needing four separate lists edited.

⚠️ **TWO AUTHORING TRAPS, BOTH MEASURED, BOTH OF WHICH SOUND RIGHT:**

**Deriving the dropback from the concept's deepest route.** Nearly every concept carries a
long route, so it put 17 of 22 plays on a long or extra-long drop where the old book was
balanced — sacks to 5.02%, since dropback depth feeds the rush differential directly. The
drop is the RHYTHM the play is designed around, so it is authored per concept.

**Sending the tight end out on every concept.** `te: None` means he stays in to BLOCK, and
that is the single biggest per-play swing in the model. The old book kept him in on 10 of
24; a first pass sent him out on all of them, taking sacks to 5.38% and the throwaway rate
to 0.04%. Nine concepts keep him in, weighted toward the slow-developing shots.

### The re-derive, and why the baseline was never a target

⚠️ **THE ENGINE IS STRUCTURALLY INCAPABLE OF ITS OWN DOCUMENTED THROWAWAY RATE.** This is
the most expensive misreading in the branch and it cost three re-tunes of `THROW_BAR`, each
chasing the engine arm on the assumption that the engine was correct and the layer had
drifted off it.

`selectPassTarget` accepts a receiver on `perceivedOpenness >= 30 OR a "force it anyway"
roll of 70-95%`, per target. With three targets it therefore reaches its own throwaway
branch at most **0.3³ ≈ 2.7%** of the time, and only when EVERY receiver is under 30
openness. Measured: the bail CONDITION holds on **10.2% of reads** while throwaways come
out at **0.03%**, because the acceptance loop above has already returned. The comment on
that loop says it is "calibrated so ~3-5% of attempts end in throwaway (NFL benchmark)";
it has never produced it.

**So the layer is tuned to the benchmark, not to the engine.** At ~3.7-4.2% it is far
closer to real football than the engine has ever been. `test_qb_decision.py` asserts the
engine's acceptance loop still looks the way this reasoning assumes — if it is ever
repaired, re-derive against the repaired engine instead.

Both constants re-derived against measurement rather than feel:

| constant | why it moved | landed |
|---|---|---|
| `THROW_BAR` | tuned to the 3-5% benchmark | 51.0 → 3.7-4.2% |
| `DEGRADE_BASE` | routes break earlier, so the ball comes out earlier and pockets collapsed less | 0.20 → sacks 3.93% vs the engine's 3.97-4.08% |

### The deep game: what it needed

⚠️ **NINE OF TWENTY-TWO CONCEPTS ASKED FOR A ROUTE THEY HAD NO TIME TO RUN**, and nothing
failed — which is why it took a direct check to find. The dropback decides how many
checkpoints a play has, and a route breaking at checkpoint 4 on a three-checkpoint play
NEVER REACHES ITS PEAK. Dagger and Flood, the two go-route shot plays, were both in that
set: the go breaks at 4 and the play had 3, so the receiver was capped at 0.78 development
times the 0.80 deep separation penalty and was never actually open. The quarterback was
correctly declining to throw a ball that could not be completed.

The drop is now taken from the concept's LATEST BREAK, floored by the authored rhythm.
⚠️ **From the break, NOT the deepest tier** — the distinction an earlier attempt missed,
which put 17 of 22 plays on a long drop and took sacks to 5.02%. Break time is not depth:
a curl is a long route breaking at 3, a drag a medium one breaking at 2, a comeback a long
one needing the deepest drop in the book.

⚠️ **AND THAT MADE THE BOOK ALL LONG DROPS, so it needed more quick game.** Once every
concept must cover its slowest route, a book of 10-12 yard concepts is a book of seven-step
drops — and dropback depth feeds the rush differential directly, so it surfaced as a
league-wide sack rate on BOTH arms. Four quick-game concepts (Snag, Bubble, Hitches,
Crossers) were ADDED rather than the intermediate concepts being distorted into something
they are not. 28 concepts, 39% quick game.

`DEGRADE_BASE` re-derived a second time as a result: deeper drops mean more checkpoints,
more checkpoints mean more chances to degrade, and the identical 0.20 that produced 3.93%
before produced 5.06% after. It is a per-checkpoint rate and the checkpoint count is not
fixed — **anything that changes the drop distribution has to re-derive it.**

Landed: throwaways 3.45%, sacks 4.19% against the engine arm's 4.01%, long+deep share
6.6-7.5% against ~6.3% before the fix.

### The deep game, solved — the quarterback works a PROGRESSION

⚠️ **A PASS PLAY IS TIMED** (owner, 2026-08-29). The build had the quarterback SCANNING
every receiver at every checkpoint and throwing to whoever happened to be most open. That
is not how a pass play works, and it is exactly why the deep game could not be tuned from
the defer path — on a Four Verticals the go route was competing with the CHECKDOWN at the
first beat, when it is not his read yet. Making him decline the checkdown was fixing the
wrong end.

The concept declares a READ ORDER and each route's `breaksAt` is when the quarterback
expects that read to be there. Reads open in order and he keeps the ones he has passed.
⚠️ **THE PRIMARY IS NOT THE DEEPEST ROUTE** — a Dagger is a DIG concept, the go is there to
clear the safety out; read order is a fact about the concept and cannot be derived from
depth or from break time.

Measured on shot plays: decisions at the first checkpoint **40% -> 29%**, short throws
**19% -> 10%**, long **43% -> 49%**.

⚠️ **AND THE SKILL MOVE INVESTS IN THE BREAK** (owner): if the quarterback expects him open
at checkpoint 2, checkpoint 1 is when the receiver works to get there. The first build fired
on a LOST beat and repaired that beat — a receiver stutter-stepping after he was already
covered, on a beat nobody is throwing to. The move now fires before the break and boosts
the break.

⚠️ **THE THROW BAR IS A FUNCTION OF THE READ MODEL, NOT A FREE PARAMETER.** With a
progression only one or two men are live at a beat instead of three, so "nobody open"
happens far more often and the same bar of 51 produced **10.5%** throwaways. It fell to 34.
Any change to how many receivers he reads at once must re-derive it.

**Where it landed — the layer now matches or beats the engine on every measure:**

| | engine | layer |
|---|---|---|
| throwaways | 0.01% | **3.73%** (target 3-5%) |
| interceptions | 0.33% | 0.22% |
| sacks | 4.58% | 3.64% |
| completion | 68.03% | 66.92% |
| points/team-game | 15.14 | **15.70** |
| explosive plays | 1.47 | **1.60** |
| long/deep share | 9.9 / 0.9 | **10.6 / 1.0** |

### The play caller — MEDIUM was swallowing the long and deep game

⚠️ **THE BINDING CONSTRAINT WAS THE CALLER, NOT THE QUARTERBACK.** Tiers were called short
42% / medium 42% / long 14% / **deep 3%**, so only **16.7%** of dropbacks had three or more
checkpoints — on the other 83% a deep route was not on the field at all, and no amount of
patience could produce a deep throw.

First down dominates the blend and its `22/18/8/2` is **44/36/16/4**, against a real-world
~40/30/22/9 by air yards. ⚠️ The comparison is like for like: the sim's bands line up with
those (medium averages 8.25 air yards, long 17.0, deep 27.0).

| | before | after | NFL |
|---|---|---|---|
| short | 42% | 42% | ~40% |
| medium | 42% | **31%** | ~30% |
| long | 14% | **22%** | ~22% |
| deep | 3% | **5%** | ~9% |

Dropbacks with three or more checkpoints: **16.7% → 27.3%**.

⚠️ **EVERY ROW'S PASS TOTAL IS UNCHANGED, AND THAT IS THE GUARD THAT MATTERS.** The run
weights and the pass/run split are separately calibrated to ~60/40 across a drive, with
their own history in that function's docstring. This reshapes the DEPTH mix INSIDE the
passing game and must never touch the balance it sits on — a row whose pass total moves has
silently retuned the whole offense. `test_route_development.py` pins the eight totals.

**Both arms improved, and the layer now leads the engine:**

| | engine | layer |
|---|---|---|
| throwaways | 0.03% | **4.02%** (target 3-5%) |
| interceptions | 0.32% | 0.35% |
| sacks | 4.49% | 3.95% |
| completion | 67.47% | 67.04% |
| points/team-game | 17.32 | **17.71** |
| passing yards | 235.9 | 236.2 |
| explosive plays | 2.18 | 2.15 |
| long/deep share | 15.3 / 2.3 | 16.5 / 1.8 |

### Nothing was suppressing deep — the table was not asking for it

⚠️ **CHECKED RATHER THAN ASSUMED, and the suspects were all innocent.** Traced through the
whole modifier chain, deep loses **0.9 of a point** in total (7.3% -> 6.4% of pass weight),
and every stage after `_applySituationalMods` is flat to two decimals. **98.6%** of pass
calls come through the weighted path, and the realised rate tracks the weight.

⚠️ **Weather measured EXACTLY 1.000 and never once below it.** `deepPassChance` is the
obvious suspect — the weather file shipped as 92% penalties with that key lowered in 32 of
32 conditions — and it does nothing here, because the harness runs at a zero anomaly dial.
It WOULD bite in a live league with storms, so this is a fact about the measurement, not an
all-clear for the key.

The table simply was not asking. Third-and-short and second-and-short legitimately carry
almost no deep, so the blend lands well under whatever first down says. Deep weights raised
across the rows, **pass totals held constant again**:

| called | original | after reshape | after deep raise | NFL |
|---|---|---|---|---|
| short | 42% | 42% | **41%** | ~40% |
| medium | 42% | 31% | **28%** | ~30% |
| long | 14% | 22% | **22%** | ~22% |
| deep | 3% | 5% | **9%** | ~9% |

Dropbacks with three or more checkpoints: **16.7% -> 31.6%**.

⚠️ **AND THE COST IS COMPLETION PERCENTAGE, WHICH IS CORRECT.** A deeper passing game
completes less: the layer falls to 64.2% against the engine's 67.6%, and **64% is closer to
real football than 67.6% is**. Explosive plays rise (2.45 against 2.23) and the long/deep
share of throws reaches 17.1 / 3.0.

⚠️ **OPEN, AND AN OWNER CALL RATHER THAN A BUG**: scoring sits at 16.59 a team against the
engine's 18.06. That is the price of a deeper, less-completed passing game under the sim's
current YAC and completion model, and it is the same shape of decision as the compression
question — a more realistic distribution that scores less. `LEAGUE_COMPRESSION_MEAN` is the
documented dial if the scoring level matters more than the shape.

⚠️ **THE PASSING CALIBRATION WAS OPEN AND HAS NOW HAD ITS PASS.** Real concepts distribute
openness far better than a random route did — a quarterback nearly always has something on
schedule — and that moved the BASELINE, not just this layer: the engine's own throwaway
rate fell **0.62% -> 0.01%** with the pocket layer disabled entirely. `THROW_BAR` has now
had to move three times for changes that never touched it (per-beat variance, then route
timing, then the playbook) and sits at 46 with throwaways at 2.24%, still under the 3-5%
target. It tracks the openness distribution and is not a free parameter. **Do not tune the
layer against a baseline that has itself shifted — re-derive the engine's own rates first.**

## The defense does not know what it is covering

⚠️ **Owner, 2026-08-29: "could the issue be that defenses don't know how to cover the new
plays?" MEASURED, AND YES.** `calculateReceiverOpenness` took a receiver and a coverage
rating and nothing else — no depth, no route — so a defender covered a go route exactly as
well as he covered a screen. Over 4,189 routes, mean openness came out:

| band | before | after |
|---|---|---|
| short | 59.4 | 59.5 |
| medium | 59.5 | 57.4 |
| long | 58.5 | 52.3 |
| **deep** | **61.4** | **49.9** |

Flat across the board, and the deep band the MOST open of all. `SEPARATION_BY_TIER` is the
first half of the fix: separating from a man 20 yards downfield is not the same problem as
separating 3 yards downfield.

⚠️ **THIS IS A PRE-EXISTING DEFECT THE ROUTE WORK EXPOSED RATHER THAN CAUSED, and it is why
`THROW_BAR` kept having to move.** If everyone is ~59 open whatever they run then somebody
is always open, and the bar is the only thing left that can produce a throwaway — the bar
was standing in for coverage. Expect it to need re-deriving now that coverage does its own
job, and re-derive the ENGINE's own rates first.

### The coverage-vs-concept interaction — BUILT

Both halves are live, and they are one mechanism seen from two sides.

**Coverage now has an opinion about the route** (`routes.coverageEdge`). ⚠️ THE VALUE IS
THAT MAN AND ZONE FAIL IN OPPOSITE WAYS, which is what makes it a matrix rather than a
second difficulty number. MAN loses to traffic and change of direction — crossers, rubs, a
comeback that runs the defender off, a double move — and WINS against anything that sits
still, because he is in your hip pocket. ZONE loses to routes that find the hole between
defenders and sit in it, and WINS against crossers, which are simply passed off. Measured
live, openness by route:

| route | vs man | vs zone |
|---|---|---|
| shallow cross | 69.2 | 49.1 |
| drag | 62.5 | 54.8 |
| curl | 42.3 | 63.3 |
| hitch | 46.0 | 64.6 |

⚠️ **MATCH is the MEAN of the other two, never a third table** — it is zone until a receiver
enters the zone and then man, so it inherits both weaknesses at half strength, and
authoring numbers for it would invent a coverage the gameplan does not model.

**The coach reads the tendency, not the call.** He is choosing before the snap so he cannot
know what is coming; what he CAN know is what this defense LIKES to play, which is exactly
what `coverageTendency` holds. Scaled by `offensiveMind` like the personnel matchup beside
it, because reading a tendency and calling into it is coaching. The preferences that fall
out are not scripted anywhere:

- against a MAN-heavy defense: Mesh, Drive, Comebacks, Whip, PostWheel — crossers and
  double moves.
- against a ZONE-heavy defense: CurlFlat, Stick, Spacing, Smash, SquareOut — routes that
  sit in the holes.

⚠️ **A CONCEPT IS JUDGED ON ITS AVERAGE, NOT ITS BEST ROUTE.** One route that beats the
coverage does not help if the quarterback reads the other two first, and picking a concept
for its single best matchup is the "always call the same play" degenerate the tendency read
exists to avoid.

⚠️ **NO ROUTE MAY BEAT BOTH COVERAGES**, asserted over the whole tree. A route that is good
against everything is the same degenerate wearing a different hat.

## YAC, and the deep-completion defect underneath it

⚠️ **YAC WAS NOT THE FIRST PROBLEM.** Measured, air yards per COMPLETION were 6.26 against
a real-world ~5.6 — already slightly HIGH — while yards per catch were 8.90 against ~11.2.
So the whole Y/C gap was YAC (2.64 a catch against ~5.6), and the reason air-per-completion
was inflated turned out to be a separate defect:

| tier | before | after | NFL |
|---|---|---|---|
| short | 74.9% | 76.6% | ~72% |
| medium | 66.9% | 69.3% | ~66% |
| long | 60.3% | 65.4% | ~55% |
| **deep** | **61.7%** | **48.9%** | ~38% |

⚠️ **A 27-YARD THROW WAS COMPLETING ALMOST AS OFTEN AS A 9-YARD ONE.** `SEPARATION_BY_TIER`
was set from intuition and left deep openness at 66.2 against short's 72.8 — 9% tighter for
a ball travelling nine times as far.

⚠️ **THE REALISED RATE RUNS ~9 POINTS ABOVE THE CATCH MODEL'S OWN NUMBER**, because the
quarterback only throws deep when it looks there. That is correct and true of real
quarterbacks, but it means the model must be tuned BELOW the target rather than at it.

⚠️ **AND TIGHTENING ONE TIER PUSHES THROWS INTO THE OTHERS.** Suppressing deep alone took
LONG completion UP from 60.3% to 68.4% — fewer deep throws, more long ones, and the
quarterback cherry-picking the best of those looks. Tune the table as a whole.

### The pairing

`YAC_GATE_A`'s own comment says fixing YAC alone overshoots (measured once at 262-282
passing yards and 43-47 points) and proposes paying for it by cutting ATTEMPTS via
`FIRST_DOWN_RUN_WEIGHT`. There is a second way to buy the same room that does not touch the
pass/run balance: **complete fewer of them.** Tighter downfield coverage removes completions
instead of attempts and lands in the same place — "the same yards from fewer, longer
completions", which is what that note asked for.

| | engine | layer | NFL |
|---|---|---|---|
| throwaways | 0.03% | **4.76%** | 3-5% |
| sacks | 3.58% | **4.03%** | ~4% |
| completion | 67.92% | **64.55%** | ~65% |
| points/team-game | 19.89 | **18.39** | ~18 |
| passing yards | 256.4 | **240.9** | ~235 |
| yards per catch | 9.16 | 9.05 | ~11.2 |
| YAC share | 35.5% | 33.3% | ~50% |

**The layer is now closer to real football than the engine on completion, points, passing
yards and throwaways.**

⚠️ **STILL OPEN, and both are sim-wide rather than layer defects** — the two arms sit within
a point of each other on both. **Y/C 9.05 against 11.2** and **YAC share 33% against 50%**
persist for the reason `constants.py` already records: the sim completes ~26.5 passes a
game against a real ~23, so it gets similar total yards from more, shorter completions.
Closing that needs pass VOLUME to fall, which is a clock and drive-length question.
⚠️ Interceptions run light in the layer (0.30% against the engine's 0.62%).

### Still not built

- ⚠️ **NO KICKOFF SKILLS ARE POSSIBLE**: there is no kickoff model in the engine at all.
- No DEFENSIVE skills — Part III, and still the largest gap: a defender cannot earn a Craft
  marker because defenders have no flair of any kind.

### Two sizing traps this catalogue already hit

⚠️ **AN ABILITY BUILT ON OWNERSHIP ALONE IS A PASSIVE BUFF, NOT AN EVENT.** `pump_fake`
first gave every quarterback who owned it an extra checkpoint on EVERY dropback — measured
27.4 a game, which is not a fake, it is a permanently longer pocket. It needs its own
firing chance (`PUMP_FAKE_CHANCE`); measured 3.7 a game and provably scoring-neutral.

⚠️ **A SAVE'S COMPENSATION MUST BE SIZED TO HOW OFTEN IT ACTUALLY FIRES.** Both receiver
saves are narrow by design and land 0.12 times a game, so `CATCH_SAVE_OFFSET` at 2.0 points
of catch probability charged every throw in the league to fund an event that almost never
happens: completion 67.0% -> 65.9%, 15 passing yards a game. Sized at 0.3.

⚠️ **A KICKER POSITION WITH ONE SKILL HAS NO IDENTITY.** With `coffin_corner` alone, every
kicker rated 72+ owned it and the "which" half of the model was dead for the position;
`long_range` is what makes a kicker's two skills a choice.

**Part III — ARCHETYPES LIVE; defensive flair NOT built.**

`archetypes.py`: four types derived from the CONTRAST between the mental and physical
clusters, plus pressure handling. ⚠️ The plan asked for one number to be re-checked at
league scale before committing — the pocket/rattled quadrant reading 6 rating points high
on n=6 — and it does NOT reproduce: at 192 players it is 75.8 against a 72.0-76.3 spread.
Small-sample noise, as suspected. The axes hold (style vs rating -0.20, composure -0.06,
the two against each other +0.09) and the live league splits 26/24/26/24 with a 5.6-point
rating spread.

Derived and cached per player, never assigned and never per-snap. The bias is a TILT on the
existing duress menu, never a new branch: `skills` is what he CAN do, `composure` is whether
he DOES, and the archetype only says WHICH he reaches for first.

⚠️ **THE `Scenario` HARNESS CANNOT SHOW ARCHETYPES AT ALL** — its QB style axis runs -26.9
to -12.9, so 0% land on the pocket side against the real league's 50%. It generates a
different attribute BALANCE, not merely a different spread. Third instance of this trap
after arm strength and attribute spread; validate archetype work against the real database.

### ⚠️ FOUND WHILE WIRING IT: the walk does not own the sack

`passPlay` overwrites the walk's verdict with `max(self._pocketSequence) is COLLAPSING`.
The comment above that line describes a **partial flip** — the stepping stone from before
the full walk existed — and it was never removed once the walk was built. Measured: the
walk says SACK on **0.05%** of dropbacks while `_resolveSack` runs on **4.85%**.

So the entire duress model — escape, tuck, the dump-off, the throwaway, the forced throw,
and the sack as what REMAINS when a quarterback owns none of them — is **dead code for the
sack outcome**, and so is every archetype bias on it. The archetype still reaches the
throwaway and the scramble, which are honoured; only the sack is overridden.

⚠️ **AND `max()` READS THE WHOLE PLAY**, including checkpoints after he threw — a
quarterback who threw on the first beat is sacked because the pocket would have collapsed
on the third.

**Making the walk the sole authority was TRIED in this session and reverted.** It needs the
whole menu re-derived and does not fit in a tuning pass:
- The clean-throw branch absorbs collapses first, because `throwBar(COLLAPSING)` is 34-5=29
  and almost any receiver clears 29. Reordering so a collapse forces the menu is correct and
  necessary but not sufficient.
- With five ordinary out-rates compounding, only ~20% of collapses end in a sack whatever
  the penalty applied, giving ~2.5% against the ~4% the league runs at.
- Raising the collapse rate to carry 4% fails the pocket model's OWN shape tests (pressure
  51-69% against a plausible ~35%), and those tests are right.
- Slicing the sequence to the decision checkpoint is correct and drops sacks to 1.25%,
  which is worse than the bug — most decisions happen at checkpoint 1, where the pocket is
  rarely collapsed yet.

**The honest conclusion: the sim's ~4% sack rate is not produced by holding the ball, and
making it so is a re-derivation of the duress menu, the collapse curve and the throw bar
together.** That is the next piece of Part III, ahead of defensive flair.

**Not built: defensive flair (Part III), Parts IV, VI, VII.**

⚠️ **FORMATION IS UNSPECCED AND SHOULD NOT BE BOLTED ON.** `QbDropback` (0/2/4/6) is a
per-PLAY property from the playbook, not a formation the offense operates from. Shotgun
versus under centre is a real design item — it trades release time against play-action
viability and protection depth — and it wants its own part rather than an extra field.

⚠️ **THE `Scenario` HARNESS CANNOT MEASURE ARCHETYPE EFFECTS.** Its in-game arm strength
spans 79-85 where the real league spans 55-93 raw (71-88 after compression), so it measured
the arm-range spread at +3.72 throw quality — a fraction of the real 12.3%. This is the
same trap the sack curve documents: model against REAL rosters, never against synthetic
uniformly-seeded teams.



**Branch `feature/pocket-checkpoints`.** Four pure modules (`pocket.py`, `routes.py`,
`qb_decision.py`, `broken_play.py`), 69 assertions, plus telemetry and one live behaviour
change. Reversible in one constant (`POCKET_CHECKPOINTS_ENABLED`).

## Live: the sack is caused by the pocket

Measured over ~2,400 real dropbacks, sacks by the pocket state the sequence reported:

| pocket reached | before | after |
|---|---|---|
| CLEAN | 3.0% | **0%** |
| PRESSURED | 5.9% | **0%** |
| COLLAPSING | 6.7% | **79.6%** |

Overall rate barely moves (3.94% → 3.37%). A sack is now something that happened to the
protection rather than a number that came up.

⚠️ **Only within-arm comparisons are trustworthy here.** The sim is **not reproducible
under a reseed** — the same arm run twice gives different results, which CLAUDE.md records
as id-dependent behaviour. Cross-arm scoring and interception deltas at this sample size
mean nothing and must not be quoted as effects.

## ⚠️ THE WALL: the sack is decided ~200 lines before anyone knows who is open

`passPlay` computes the rush, decides `wouldBeSacked`, and only then — inside the
NOT-sacked branch — builds the target list and their openness. So:

1. **A collapsing pocket can never produce a throwaway**, because the play is already
   over. Measured after wiring pressure into the bail decision: throwaways on a COLLAPSING
   pocket came out at **0%**, and the overall rate went **0.62% → 0.50%** — the change was
   inert by construction and was reverted rather than left as dead code.
2. **The full decision walk cannot run at all**, because it needs the developed openness of
   every target, which does not exist yet at that point.

⚠️ **AND THERE IS A SECOND BLOCKER BEHIND THE FIRST.** Even where the bail IS reachable
(clean and pressured pockets), the loop above it returns the most-open target on a
"force it anyway" roll of **70-95%** depending on discipline — so the bail branch is
rarely reached whatever the pocket is doing. Measured: throwaways on a PRESSURED pocket
(0.3%) came out LOWER than on a CLEAN one (0.6%), which is backwards and is that loop, not
the pocket. **Fixing the ordering alone will not fix the throwaway rate.**

## What the rest of the wiring needs

**Hoist the openness computation above the rush decision.** Both problems are the same
problem: the play resolves pressure before it resolves coverage, and the whole model says
those are two clocks that have to be read together.

⚠️ It is a real refactor, not a patch. The sack branch alone runs ~90 lines with sacker
attribution, fumble resolution and per-player stats entangled in it, and the target build
sits inside the branch that assumes no sack happened. The safe sequence is:

1. Extract the sack resolution into a method so it can be called from either place.
2. Move the target/openness build above the rush decision.
3. Replace the `wouldBeSacked` / `qbScrambles` / `rbDumps` branch with `qb_decision.walk`,
   mapping THROW/FORCE to the existing target path and SACK to the extracted method.
4. Route ESCAPE into `broken_play.resolve`.
5. Re-measure throwaways against the 3-5% target, and re-check completion percentage,
   which is **already 72.5% against a real-world ~65%** before any of this lands.

## Open questions

1. **Part I: what is the target throwaway rate?** The code says 3-5%; that is the NFL
   number and this is not the NFL. 3% of dropbacks is ~1.4 a game per team.
2. **Part I: does the escape-and-throw path need a new resolution**, or can it reuse the
   scramble's tail with a pass at the end?
3. **Part II: does the marker need a per-player season tally** ("12 playmaking plays this
   season") or is the per-play badge enough? A tally is what would make it accumulate into
   a reputation, which is the stated goal.
4. ~~**Part II: defenders.**~~ **ANSWERED** — see Part III. There is nothing to mark
   because defenders have no flair at all; it needs the ACTS built first, and the owner
   has asked for them.
5. **Part III: is the pocket/rattled rating bump real?** 79.7 against ~73.5 on n = 6.
   Re-measure at league scale (all positions, several seasons) before the axis is trusted.
6. **Part IV: is `pressureHandling` big enough to be an axis?** It is a MODIFIER
   (−10..+10, 21 distinct), not a 60-100 attribute like the rest — narrower than the
   contrast axis it is paired with. It measured rating-neutral and independent, so it
   works, but it may want widening if it is to carry half an archetype.
7. **Part III: do archetypes apply beyond QB?** The contrast axis is computed from
   attributes every position has, so it generalizes mechanically — but "what a receiver
   does under duress" is a different and thinner question than it is for a quarterback.
