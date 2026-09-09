# Actions, physics, and plays as scripts

**Owner direction, 2026-09-08:** *"define the actions each player can take and the physics and
let it be what it is, instead of trying to come up with constants and variables to fit it into a
box, and let the results be more emergent. we can mess with formations and plays so that
receivers and RBs go the right way."*

## Why, in one paragraph

Over one session, seven structural defects were found by **watching plays** and none by the
fitter: blockers aiming past their man, blocked defenders making 94.6% of tackles for loss,
blocks held twelve seconds past the whistle, the defensive end engaged on 75% of ticks and
making 2 tackles in 278, the defense fielding nine men against ten, linebackers given a
safety's objective and retreating off their own alignment, and receivers running fourteen yards
sideways while never blocking a corner. Meanwhile the fits repeatedly *improved the score by
breaking the football* -- pushing the safety to 21 yards deep, collapsing the loss rate to 3.1%,
trading the sack rate away for run shape. ⚠️ **A distribution target is a thing an optimiser
games. A wrong objective is a thing you can see.** The engine has been tuned toward a histogram
while the players were doing things no footballer does.

## The rule

1. Define what a player can **do**, and the **physics** those actions run under.
2. Let the outcome be whatever it is.
3. Steer football through **formations and plays**, not through constants.
4. `bandError` is a **smell detector, not a target**. It is what found the missing linebacker
   ("nothing finishes past fifteen yards") and the retreating second level ("one-to-three is
   starved"). Keep reading it. Never fit to it.

## The actions

⚠️ **THE ASYMMETRY IS THE POINT.** The offense recites a script it was trained on. The defense
has no script -- it has reads. Everything interesting comes from that gap.

**Offense** -- four verbs:
| verb | what it means |
|---|---|
| `block` | get between a man and the ball, and stay there |
| `escape` | a passer avoiding pressure |
| `route` | run the path the script says |
| `carry` | run the ball to gain yards |

**Defense** -- five verbs:
| verb | what it means |
|---|---|
| `cover` | a man, or an area (zone) |
| `read` | decide what the play IS, and be wrong sometimes |
| `pursue` | go to the ball once you know where it is |
| `shed` | get off a block |
| `tackle` | bring the carrier down |

Today's sixteen objective classes collapse onto these. Several are the same verb wearing a
position's name (`FillGap`, `LastLine`, `DeepHelp`, `Contain` and `PursueBall` are all *pursue*
with different reads; `PassBlock`, `RunBlock`, `LeadBlock` and `ProtectPocket` are all *block*
with different targets), and one -- `ReadRun` -- is *read* already built, wrapping the others.

⚠️ **`read` IS THE ONE THAT MUST BE REAL.** It was built, and I kept it disabled for two
sessions because the defense could not afford it. That was backwards: a corner who knows the
play at the snap is not a defender, and the cost was telling us the front seven was broken.

## Plays are scripts

A play is **data**, not code:

    FORMATION  who lines up where
    ASSIGNMENT per player: the verb, plus its parameter (a route, a gap, a man to block)
    CONCEPT    what the script is pretending to be (play-action, RPO, draw, counter)

⚠️ **THE ENGINE CURRENTLY HARDCODES ALL THREE.** There is ONE offensive alignment
(`OFFENSE_ALIGNMENT`), runs are a gap string plus a `sweep` flag, and who blocks whom lives in
engine constants -- `_STALK_BY_RECEIVER`, `LEAD_BACK_DEPTH`, `LEAD_BACK_GAP_SHARE`. Every time
the owner has said "the receiver should do X", the fix has been an edit to the engine. That is
the thing to invert: those become play data, authored per play.

Concepts worth having, in the order they teach the model something:
`draw` (a run that looks like a pass), `counter` (misdirection), `play-action` (a pass that
looks like a run), `RPO` (the read is the quarterback's), `screen`.

⚠️ **A CONCEPT IS A LIE THE SCRIPT TELLS, AND ITS VALUE IS WHAT IT DOES TO THE DEFENSE'S READ.**
`ReadRun` already exists to be fooled. A draw is not a run with different constants; it is a run
the defense reads as a pass for half a second.

## What happens to the 156 constants

Three kinds, and only the third goes away:

- **Anchored** -- top speed, acceleration, gravity, reaction time, tick length, body radius.
  Measurable from reality, and this project has already caught two of them wrong against real
  tracking data. These stay and should be *checked*, not fitted.
- **Attribute to ability** -- how a rating becomes a capability. Design, but principled:
  monotonic, interpretable, testable by *does a better player do better*. These stay.
- **Outcome dials** -- justified only by the histogram: `TACKLE_AT_EVEN`, `BLOCKED_AT_EVEN`,
  `RUN_SHED_ADVANTAGE`, `FORWARD_PROGRESS_YARDS`, `FOLLOW_THE_BLOCK`. Each needs a physical
  meaning or it goes.

⚠️ Expect things to move when the dials come out. Some current behaviour is only right *because*
it was fitted -- the 4-7 band being heavy is a candidate.

## Validation, which has to change with it

Stop asking "does the histogram match the NFL". Ask what can actually be defended:

1. **Legibility** -- a better blocker beats a worse one, a faster back outruns a slower one.
   `fit.legibilityError` already measures this and is currently a minor term inside the fit. It
   should be the main assertion. Measured today: the line moves ypc -0.81 -> 9.81 between
   blocking 40 and 100, which is the shape wanted.
2. **Variance** -- the same play run twice does not give the same answer.
3. **Recognisability** -- a sweep looks like a sweep, a draw looks like a draw. This is what the
   viewer is for, and it is the only test that caught any of today's seven.
4. **Sanity bounds, not targets** -- ypc in 3-6, sacks in 4-10. A bound you notice breaking, not
   a number you tune toward.

## Build order

1. **Play data.** Lift formation and assignments out of the engine into a declarative play. No
   behaviour change; `_STALK_BY_RECEIVER` and friends become the first play's data.
2. **Collapse the objectives onto the nine verbs.** Mostly renaming and merging; `pursue` is
   five classes today.
3. **Concepts.** Draw, counter, play-action, RPO -- each expressed as what it does to the
   defense's read, not as its own code path.
4. **Retire the dials.** One at a time, each either grounded or removed, watching legibility and
   the viewer rather than band error.
5. **Delete the distribution fit.** Keep `bandError` as a report.

## Known open, carried over

- 4-7 heavy (41% against a real 30) and 7-15 light (10% against 18): the middle is a yard short.
- Nothing finishes between 12 and 25 yards, under every constant combination tried.
- Pass rush soft: 4.8 sacks against a real 7.0, given away by a fit buying run shape.
- `daylightLane` is dead code with no callers, and looks exactly like the live read.
