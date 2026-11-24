# Film page prototype

How a physical play could look on the website: a pixel overhead camera (Retro Bowl style) and a broadcast camera. Each plays a drive of real-league physical film, including what happens between plays.

| File | What it is |
|---|---|
| `film_views.html` | The page template. `__INTRO__`, `__REEL__`, `__SPRITES__`, `__BALL__`, `__FX__`, `__BG__` and `__DEMO__` are filled in by `build.py` |
| `reel.json` | The drive it plays, from `build_reel.py` |
| `sprites/` | The player sprite sheet and its spec (`sprites/README.md`) |
| `build.py` | Template + reel + sheets + stadium + effects -> `out/film_views.html`, one file that opens straight from disk |
| `art/` | The 16-bit placeholder art: stadium by level, kick view, sideline people, effects, weather (see below) |
| `roster.py` | Each club's six players and their ratings (stars, overall, offence, defence, physical and position skills) for the page's players panel and name tags; `capture.py` records them, and `build_reel.py` reads them from the league database for a game captured before it did |
| `refilm.py` | Films chosen plays of a captured game again from their saved inputs, after an engine fix |
| `capture.py` | Plays one real-league physical game with every field simulation taped, then joins the tapes to the play-by-play; keeps each run and pass play's inputs in `out.json.inputs/` |
| `build_reel.py` | Picks drives from a captured game, or the whole game (`all`), and writes a reel |
| `export_sheet.py` | Exports the built-in players as a starter sheet in key colours |

## A new drive

```
.venv/bin/python tools/viewer/film/capture.py 21 /tmp/game.json                          # from the repo root; ~1 min
.venv/bin/python tools/viewer/film/build_reel.py /tmp/game.json x                        # list the drives
.venv/bin/python tools/viewer/film/build_reel.py /tmp/game.json tools/viewer/film/reel.json 9 10 19   # any drives, in order
.venv/bin/python tools/viewer/film/build.py
```

Whole games do not replay from a seed, so each capture is a different game.

## A whole game

```
.venv/bin/python tools/viewer/film/art/crests.py                                         # once: the crests the stadium paints
.venv/bin/python tools/viewer/film/capture.py 141 /tmp/game.json
.venv/bin/python tools/viewer/film/build_reel.py /tmp/game.json /tmp/reel.json all
.venv/bin/python tools/viewer/film/build.py /tmp/reel.json tools/viewer/film/out/full_game.html
```

`build.py` draws the stadium at all six levels and the effects sheet for the reel's two clubs into `out/assets/HOME_AWAY/` the
first time it meets that matchup (about 15 s), and inlines them. To film a play again after an engine fix:
`refilm.py /tmp/game.json /tmp/game.json IDX ...` (IDX is the tape's `_idx`), then rebuild the reel.

## The placeholder art (`art/`)

Generated, not drawn: every picture is a Python script, so a ruling changes code and the art follows for all 32 clubs. The
home club's colours, lettering and crest go on the stadium; the visitors wear their road kit.

| File | What it draws |
|---|---|
| `gen.py` | The field and stands for stadium levels 0-5 (`scene(tier)`), team lettering and crests, field wear; `set_matchup`, `set_camera` |
| `gen2.py` | Players, plates, effects parts, the kick view and its end stands |
| `gen3.py` | The animated boards: sideline, plates, effects, weather, kick view, scenes (`python3 gen3.py side plates fx wx kick scenes`) |
| `civ_rig.js` + `civ_additions.js` -> `civ_dump.js` -> `civ.json` | The civilian rig (coaches, assistants, officials, chain crew, bench): `node civ_dump.js > civ.json` |
| `civ.py` | Colours the civilian frames |
| `wx_field.py` | Full-field weather by family and strength |
| `teams.py`, `pack.py` | Every club's stadium at each level, kick view and kit card, and a sheet per club |
| `crests.py` | Each club's crest from the site's avatar generator, and `teams.json` |
| `bgs.py` | The stadium at each level as the film page's background, on the page's own grid |
| `fxsheet.py` | The effects as sprite strips for the page (`fx.png` + `fx.json`) |

The lettering font is the site's Inconsolata from the `floosball-react` checkout (`FLOOS_INCONSOLATA` to point elsewhere).
Everything the scripts write is ignored by git. The owner's rulings on this art are in the Design canvas the art was approved on.

## Decisions so far (owner, 2026-10-20)

- Film is kept for the current week only, like play-by-play.
- The next snap waits for the film to finish.
- The overhead is the direction. It always shows sideline to sideline, with one scale for the players' and the ball's height.
- Animation is simple pixel frames, not 3D bodies.

## Decisions on the players and kits (owner, 2026-11-18)

- In profile the jersey is the team's colour with no rib number: a jersey sleeve that ends in one trim stripe. The front and back views keep their numbers.
- The helmet in profile is a plain shell. A centre stripe there read as a circle on top; the stripe is drawn on the front and back views.
- The facemask stays a single bar. Cages do not suit the pixel style.
- The face and the bar carry no outline in profile; the shell, the uniform and the limbs keep theirs. The shaded outline made the bar look like an apparatus over the face.
- No black line where a near part crosses the far leg or far arm in profile; the far limb's shadow tone separates it. The cleats and the arms keep their outline.
- On the players the shaded edge beside white stays white. White darkened to grey gave white jerseys and pants a blurry look; colours still get their darker edge.
- `dive` and `down` are their own poses, not the standing figure turned flat: a head-first dive, and down on his front (chosen over on his back with a knee up).
- `reach` is four frames, picked by where the ball is and whether he is moving: hands in front or overhead, set or in stride. A ball below the knee is still `stretch`.
- `stretch` is the ball below the knee, arms straight down and forward. The carrier stretching for the line is a new row, `lunge`, with the ball held out in his hands.
- The carrier's moves hold the ball: `stiffarm`, `juke` and `hurdle` draw it in under an arm, and the page pastes none over them. The stiff arm is a normal arm's length; the hurdle's legs are full length in the air.
- `spin` is a turn: side, back, other side, front, with the ball tucked. `sprites/src/views.py` writes the row.
- From the audit's small fixes: the sprint leans (its arms swing straight: a bent-elbow pump was tried and taken back as a lump on the jersey); the front and back runs have eight different frames; the block has both hands up; the pump fake holds the ball ahead of the mask; the stance's down arm angles forward; no foot sits below the ground line.
- The midsection is kept clean: in the walk, jog and run the far arm is drawn only when a real piece of it shows, the sleeve's stripe is the width of the sleeve, and the shoulder pads overhang the chest in front only (they looked bulbous standing out behind the back). Flush in front as well was tried, to cure a block under the chin in the sprint, and taken back: it looked blocky and lost the roundedness that worked. The round front is kept one row shorter instead: proud of the chest for two rows, then stepping in.
- Shoulder, sleeve and arm are told apart by shading, not by lines: the back of the body is in the jersey's shadow, the pads are lit across the top, and the sleeve stays lit in front of it. Edging the arm in a darker tone was tried and made the torso busier.
- The sleeve has one stripe, where it ends. It runs across the arm at the arm's own angle, with only sleeve above it and only skin below, so no skin shows on the jersey and no stripe runs into the arm.
- The neckline keeps the trim colour but is a collar that hooks down at the throat. A straight trim line across the top of the shoulders is gone. On the front view the collar is a V at the throat with the neck in shadow inside it (2026-11-19); from behind it was already broken by the neck.
- No black pixel inside the jersey in profile: an outline pixel shut in between two parts (arm and chest, ball and body) is the jersey's shadow tone. They showed as random black dots on the road whites.
- The jog and the walk have their own front and back views (2026-11-19), like the run's: before, a jog across the field borrowed the run's and a walk across it was drawn side-on. Between plays the page now carries which way a moving man is headed, so the walk to the huddle and out to the line uses them too. Standing has the two views as well: a man standing in a play with his facing across the field, and between plays one looking at the scorer or at the middle of the huddle. Set before the snap, he is a profile.
- No black line between the arm and the body on the front and back views (2026-11-19): it is the arm's shadow tone. The jersey's shadow tone there made a white jersey look wider in the midsection; a deeper grey on pale jerseys was offered and the arm's shadow chosen, because the arms are a better size with it.
- The profiles follow the same rule (2026-11-19): beside an arm or a hand, a crease or a shut-in outline pixel is the arm's shadow tone, not the jersey's and not black.
- An arm in profile is two pixels thick at any angle (2026-11-19). It was a 2 x 2 block stamped along its length, which made a diagonal arm three wide and club-like next to a hanging one. The arms are the same length as before.
- The walk's arms are the length of the standing arm (2026-11-19): swung back, the rear hand reached the knee. The swipe's arm is two columns shorter. The run's and the jog's arms keep their length: the same cut was mocked up for them and looked stubby.
- An arm does not run into the face (2026-11-19). The face has no outline, so an arm across it was skin on skin. A near arm raised overhead (the overhead reaches, the leap, the celebration) is drawn behind the helmet, so the face and the bar stay whole; where an arm's skin still lies against the face, that edge of the arm is the skin's shadow tone; and the front-on reaches' far hand is under the chin, not at eye level.
- A defender giving ground backpedals (2026-11-19): the ready stance's crouch on short backward steps, shown for a man moving against the way he faces. Kept for now, to be judged in action; an upright first version was turned down for the crouch.
- Heads turn on the body (2026-11-19): a man running downfield looking back at the ball, or across the field looking up it, has his head turned that way. The engine already turns every man's head (`field_state.lookOf`, up to 110 degrees off his hips); the reel now carries it and the sheet has a turned-head row for every moving and standing row (`sprites/README.md`, rows 43-87).
- A backpedal tops out at 3.8 yd/s (2026-11-19): faster, the man has turned and runs where he is going, his head on what he was facing. On punts the engine has the jammers face the gunners the whole way downfield at 6-7 yd/s, and the page drew that as a six-second backpedal.
- A carrier's cut is shown (2026-11-19): where his path bends 25 degrees or more between the quarter second before a frame and the quarter second after (running at least 2.4 yd/s each way, nobody on him, under 150 degrees), he plays the juke row's plant and push-off for 0.3 s and the plant foot throws turf back from the way he leaves (`findCuts`, `CUT_DEG`). The engine's backs bend as often and as hard as NFL backs by tracking, but a 30-degree bend barely changed the drawn body. About 18 a game, most of them within a yard or two of a defender.
- A man in a play runs from 3.2 yd/s, not 4.5, and his stride lengthens with speed, so cadence rises more slowly than speed: about 3.2 steps a second at 4 yd/s (it was 2.5), 4.8 at 9 (it was 5.6). The runners looked tentative; the engine's backs are as fast as the NFL's or faster, so this is the film's (`JOG_SPEED`, `STRIDE_AT`).
- A home jersey is never white, off-white or silver. The Extras wear brown, the Trains teal and the Beans blue with silver pants; the pale colour stays on the helmet, trim and pants.
- A light colour drawn on the road white is deepened until it reads.

The rules are in `kitOf` (`film_views.html`) and written out in `sprites/README.md` under **Kits**.

## The stadium, the plates and the kick (owner, 2026-11-23)

- The kick view's stands have a top. At levels 3-5 the strip's upper deck ran off its top row and the page repeated a band of it for as far as the camera climbed. Now `gen2.kick_crown` draws what stands above the strip: the rest of the upper deck, a back wall at level 3, the club's LED ribbon at 4, a canopy lip at 5, then open sky with no tree line and no lights. It is written as `kicktop3-5.webp` and drawn on the strip's top row, and the sky's top band carries on above it. Levels 0-2 already had sky.
- The ball's shadow falls on the ground only. Past the end line the ground under the ball projects up the screen into the stands and the sky. The kick view's ground ends at the foot of the wall behind the end zone (strip row 193, `KICK_STRIP.ground`) and the overhead's at its far wall (`STANDS_Y1`). Past that there is no shadow, for the ball or its trail.
- Nets behind the posts from level 2 up (levels 0 and 1 are parks). Each is on two poles a yard behind the uprights, 30 ft wide, from 12 ft to 60 ft (`NET`). The kick view draws it, the stadium art draws it from the side (`gen.goal_posts`), and a kick that reaches it stops and drops down its face (`kickAfter`). Made kicks cross the posts at about 45-55 ft since the arc came down (`fieldgoal.FG_ANGLE`, 2026-11-23), so the net catches most of them; the odd high one sails over it as in the NFL.
- The name plate sits at the player's feet, for every named player by default. It is under the carrier's ring, see-through, and shows his surname alone (with Jr. and the like kept; the rating came off on 2026-11-24 to make it less obtrusive, and stays on the old plate over the head). The plates are drawn on the grass under every man, the ball and the effects (`drawPlates`, overhead and kick view), so a player always covers a plate and never the other way (owner, the same day: the page tags over the canvas were still intrusive). Plates that would sit on each other stack down. The broadcast camera keeps page tags; the old plate over the head is still in the **Names** menu.
- The **Names** menu's default is now *At the snap, then the play* (owner, 2026-11-24). Before the snap, every named player wears a large plate, so you can see who is where. Over the first third of a second the plates shrink, and all fade except those in the play (`plateWeights`, `involved`):
  - the man with the ball;
  - with the ball in the air, the man it is going to (`AIMED`): the receiver named by the tape's catch, drop or break-up, the returner who first has a kick, or else that side's nearest named man to where the ball came down;
  - the other side's named men within 3-5.5 yards of him, fading in and out by distance;
  - the passer until just after his throw, and the kicker or punter until just after his kick.

  After the whistle the last of them stay up 1.5 s. *Every named player* keeps the old always-on plates. Deep link `#play=N&pre=S` shows the walk-up before the snap.
- A kick names both units (2026-11-23): kickoffs, punts, field goals and extra points name the six skill players of each team on the field, the returner among them, where before only the kicker or punter had a name and the opening kickoff none. The units carry their team (`live_field.teamUnit` 'abbr') and `capture.py` names each field slot from the kick's `roles`.
- The crowd cheers fan by fan (2026-11-23): the page lifted four-pixel columns of the whole stand (seats, rails and all) on their own timers, which read as a wave. `bgs.py` now draws each level's stands a second time with the fans cheering (`gen.fan`'s cheer pose, arms up, two frames that bob each fan on his own; the scene's seed keeps every fan in his seat), and the cheering side's 50-pixel sections swap to it as the noise builds (`drawCrowd`). Towels and flashes are unchanged.
- Field goals curve: the engine's (`fieldgoal.FG_HOOK`). Each kicker has a usual curve one way or the other, sized on the NFL's ball tracks (a 40-yarder bows about a third of a yard), and a mishit hooks or slices further. After the film ends at the posts, the page keeps the curve it read off the last half second.

Between plays the page draws its own choreography, because the film stops at the whistle:
- a tackled man and his tacklers fall: the engine says how each carry ended (`field.whistle`, set by
  `initiative.carryUntilDown` and the sack: tackled, sacked, slide, out of bounds, touchdown, with the tackler and the
  men with hands on him), and the tape files it as a `whistle` event. A film from before it is guessed from who was near;
- downed players get up;
- a scorer runs on into the end zone and his team swarms him;
- players walk, jog or hustle back, with pace scaled to distance, gathering at the next snap (the reel records where the game
  really snapped next, so a touchback or an incompletion does not pull everyone to where the ball died);
- the offense huddles and breaks into the next formation when the same team snaps next.

The posts are edge-on to the overhead camera, so the page casts shadows toward midfield: the posts throw an H on the end
zone and the ball's shadow crosses it where the ball crosses the posts. A kick also gets a GOOD / NO GOOD call-out from its result.
Plays sit on their real hash: the tape is centred on the ball, and `build_reel.py` shifts it by the snap's `hash`.
The teams change ends every quarter (2026-11-19): home attacks to the right in Q1 and Q3 (and the first overtime period)
and to the left in Q2 and Q4 (`build_reel.attacks`). A play's `dir` is only where it is drawn; which side has the ball is
`off` (0 home, 1 away), which the page read off `dir` before (`offOf` falls back to that for an older reel). At the end of a
quarter nobody walks to the next snap, since it is at the other end.

A field goal or an extra point is watched from behind the kicker (`drawKick`): from the snap to the whistle the overhead
cuts to itself turned round -- across the field along the screen at 17.4 px a yard, the field's length up it at the
overhead's squash, height at 13 px a yard, sprites 1:1, the posts a flat H -- and the camera scrolls up the field keeping
the ball and the ground under it in frame.

Pre-snap and kicking frames (sheet rows 21-26): once a man reaches his spot before the snap he takes a still pose by position
(`setPose`), held until he moves after the snap. Linemen (`OL`, `DL`, `DE`) within 2 yards of the line go down in a
three-point `stance` (a lineman's slot standing off the ball stands `ready` instead), receivers (`WR`, `TE`) take a two-point
`set`, and `LB`, `CB`, `S`, `RB` and `FB` stand `ready`; the QB and the kickers stand. A defender still reading after the
snap keeps his ready stance. The kicking units carry no positions (only `LS`, `R`, `K`, `P`, `H`): on a field goal or a
punt the men on the line go down in a stance and the rest stand ready; a kickoff has no line, so everyone but the kicker
stands ready. `load()`
finds the kick: the last frame with the ball low before it climbs past 2.5 yd. The `K` or `P` plants, strikes and follows
through around it, and the `H` kneels with hands out, then stands the ball up until the kick; while he holds it neither view
draws its own ball.
