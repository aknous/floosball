# Player sprite sheet

The film page draws its players from `players.png`, described by `players.json`. When both files are here, `build.py` puts them in the page. Without them the page draws its built-in players.

`players.png` is drawn by `src/rig.js` (v3: a true-profile body with 16-bit shading, 8-frame run, jog and walk cycles, and carry rows; since 2026-11-18 the jersey is one block of the team's colour, no rib number in profile, pads that overhang the chest in front only, by a pixel for two rows, and a plain helmet shell with a shadow tone; the back of the body is in the jersey's shadow tone with the pads lit across the top, so the sleeve reads as a shape in front of it; an arm is two pixels thick across its own run at any angle (2026-11-19: stamped as 2 x 2 blocks, a diagonal arm was three wide); the sleeve ends in one trim stripe that runs across the arm at whatever angle the arm is at, with nothing but sleeve above it and skin below; the collar is trim under the chin that hooks down at the throat, not a line across the shoulders; in the walk, jog and run the far arm is drawn only when a real piece of it shows) and, for the front and back rows, by `src/views.py`. Draw over it, rebuild, and the page uses your frames. `ball.png` / `ball.json` are the ball's own sheet (see **The ball** below). `src/rig.js` and `src/ball.js` are the source; they run in a browser (`FloosRig.sheet()`, `FloosBall.ROWS`) and paint the frames pixel by pixel. ⚠️ `export_sheet.py --force` writes the old built-in frames over this sheet. Everything below is sized so a frame drops in **as drawn, with no rescaling**.

## Size: draw at 1:1

One sprite pixel is one pixel of the game picture. Keep `"scale": 1`.

| | |
|---|---|
| Game picture | 960 x 540 (the page shows it about 1.3x, with no smoothing) |
| Along the field | 17.4 px per yard |
| Across the field | 8.0 px per yard (the overhead squashes depth to 0.46) |
| Height | 13 px per yard (the ball in the air uses the same scale) |
| A standing player | about 9 px wide and 27 px tall, plus a 1-px outline (11 x 29) |
| A football | about 6 x 3 px |

These numbers are what make the players the right size for the field. Players 1.5 yards apart across the field stand about 12 px apart up the screen, so a 27-px player overlaps the one behind him. That overlap is expected, and it is why the outline matters.

## Layout

- **Cells are 32 x 32**, laid out in a grid. Each row is one animation and each column is a frame, left to right. A row with fewer frames leaves its other cells empty.
- **The anchor is (16, 30)** in every cell, counting x from the left and y from the top. It marks **the spot on the ground under the player**:
  - for standing frames, between the feet, so the soles sit on row 30;
  - for `down`, the middle of the body, lying on row 30;
  - for `dive`, the ground point under him (the sheet's dive is 2 px clear of it; the built-in one floats about 4 px above).
- **Every frame faces right**, toward the end zone on the right. The page mirrors frames for players facing left, around the anchor.
- **Keep everything inside the cell.** Raised arms can reach row 0.

| Row | Animation | Frames | Used when |
|---|---|---|---|
| 0 | `stand` | 2 | Standing still (an idle loop, 1.1 frames/s) |
| 1 | `run` | 8 | Running, leaning into it, the arms swinging straight. Speed-scaled: `fps` 18 is the base (twice the old 9 for twice the frames), faster for faster men |
| 2 | `walk` | 8 | Walking between plays (8.4 frames/s) |
| 3 | `block` | 2 | Engaged with a man: blocking or shedding (3 frames/s). Sunk, with both hands on him: the far arm two rows above the near one |
| 4 | `throw` | 2 | The passer. Frame 0 is the ball cocked behind the helmet (**draw the ball**), frame 1 is the release (no ball) |
| 5 | `reach` | 4 | A man putting his hands to the ball: a catch, a drop, a pass broken up, a defender's miss, and the quarterback's shotgun snap (frame 0). **Not a loop: the page picks one frame** from the ball's height at his hands and his speed (owner, 2026-11-18). 0: hands out in front at face height, set. 1: the same in stride. 2: arms overhead, set, for a ball above the helmet (1.9 yd). 3: overhead, in stride. Below the knee he uses `stretch` |
| 6 | `celebrate` | 2 | A scorer and his teammates after a touchdown (4 frames/s) |
| 7 | `kneel` | 1 | Getting up off the ground |
| 8 | `dive` | 1 | A tackler wrapping a man, a dive for the ball or the line, and the tackled man on his way down. Head-first: the head and both arms low and reaching, the hips higher, the legs trailing up behind (owner, 2026-11-18; it was the standing figure turned flat) |
| 9 | `down` | 1 | On the ground, on his front, head to the right: an arm on the turf under his head, the far hand past the helmet, one heel kicked up (owner, 2026-11-18) |
| 10 | `stiffarm` | 2 | A ball carrier's stiff arm (0.5 s from the moment the engine logs it): the near arm out level at the shoulder, 6 px then 8 (a whole arm). **Draw the ball**, under the far arm at the belly |
| 11 | `juke` | 2 | A ball carrier's juke: the plant, then the cut (0.4 s). **Draw the ball**, tucked under the near arm; the far arm swings |
| 12 | `spin` | 4 | A ball carrier's spin move (0.5 s), as a turn: side (the plant), back, other side, front (owner, 2026-11-18; it was four profile frames). **Draw the ball**, tucked. The two side frames come from `src/rig.js` (`spin`) and the back and front from `src/views.py`, which writes the whole row: run `src/views.py`, not `rig_rows.py` |
| 13 | `hurdle` | 3 | A ball carrier hurdling a tackler: take-off, in the air, landing (0.55 s). **The page lifts it off the ground**: draw it standing on the anchor. In the air the legs are full length and bent: the lead knee high with the shin hanging under it, the trail thigh back and down with its shin level behind. **Draw the ball**, tucked under the near arm |
| 14 | `leap` | 2 | A receiver going up for the ball (0.5 s). Lifted by the page like `hurdle` |
| 15 | `stretch` | 1 | A ball taken below the knee: both arms on a straight diagonal, forward and down, the hands at about knee height (owner, 2026-11-18). On a sheet with no `lunge` row it is also the carrier's lunge, as it was |
| 16 | `pumpfake` | 1 | The passer's pump fake (0.3 s): the release of `throw` with the ball still in his hand, out ahead of the facemask (**draw the ball**) |
| 17 | `swipe` | 1 | A defender raking at the ball as it arrives (0.3 s) |
| 18 | `jog` | 8 | Between walk and run, when the man is going faster than 1.4 and slower than `JOG_SPEED` (4.5, a first guess). Speed-scaled like `run`, base `fps` 12 |
| 19 | `runCarry` | 8 | The ball carrier running: the same legs, the near arm tucked, **the ball drawn in** |
| 20 | `jogCarry` | 8 | The ball carrier jogging |
| 21 | `stance` | 1 | A lineman (`OL`, `DL`, `DE`) set at the line in a three-point stance: the body sunk so the shoulders sit an arm's length off the turf, a flat back level with the hips, the helmet set into the front of the pads, a thin forearm to a small fist on the turf. Held from the moment he arrives at the line until he moves after the snap |
| 22 | `kick` | 3 | The place kicker: the plant with the leg cocked behind, the strike, the follow-through leaning back. Played around the moment the foot meets the ball |
| 23 | `punt` | 3 | The punter: the ball out at the waist (**draw the ball**), the strike with the ball on the foot (**draw the ball**), the leg above the waist |
| 24 | `hold` | 2 | The field-goal holder (`H`) on one knee: hands out for the snap, then the ball stood on its point with a finger on top (**draw the ball**) |
| 25 | `set` | 1 | A receiver (`WR`, `TE`) set before the snap: a two-point stance: inside foot forward, back foot on its toes, knees bent, chest out over the front knee, arms cocked. Held still until he moves after the snap |
| 26 | `ready` | 1 | A ready stance for the defenders off the line (`LB`, `CB`, `S`) and the backs (`RB`, `FB`): feet square, a soft bend in the knees, the back flat and tipped forward from the hips with a rounded seat, the head up, the hands resting just above the knees. Held still; a defender standing still after the snap keeps it |
| 27 | `runToward` | 8 | Running facing more across the field than along it (past 50 degrees), coming at the camera: seen from the front, facemask and the number on the chest. Not mirrored. Drawn by `src/views.py` |
| 28 | `runAway` | 8 | The same going away from the camera: seen from behind, the helmet's stripe and the number on the back |
| 29 | `runTowardCarry` | 8 | `runToward` with the ball tucked under his left arm (screen right) |
| 30 | `runAwayCarry` | 8 | `runAway` with the ball under his arm: from behind, only a sliver of it shows |
| 31 | `slide` | 2 | A ball carrier giving himself up feet first (a quarterback's slide): frame 0 dropping onto the hip, the lead leg out low; frame 1 sliding seated, the lead leg flat with the toe up, the trail knee up, leaning back with a hand down behind him. **Draw the ball**, tucked to the chest. Drawn by `src/rig.js` (`SLIDE`) and written in by `src/rig_rows.py slide` |
| 32 | `takeKnee` | 2 | The quarterback taking a knee in the victory formation: frame 0 sinking, the back knee bending toward the turf; frame 1 down on the back knee, the front shin upright. **Draw the ball**, tucked to the chest. Played from just before the engine's `kneel` mark until he gets up after the whistle. Drawn by `src/rig.js` (`TAKE_KNEE`) and written in by `src/rig_rows.py takeKnee` |
| 33 | `lunge` | 1 | A ball carrier stretching for the line to gain (the engine's 'stretch' move, 0.5 s): the sunk, leaning body of `stretch` with the arms straight and level and the ball held out on the hands. **Draw the ball.** Drawn by `src/rig.js` (`lunge`) and written in by `src/rig_rows.py lunge` |
| 34 | `jogToward` | 8 | Jogging across the field, coming at the camera (owner, 2026-11-19): the knee comes up half as far as the run's, so the shin still shows; elbows bent with a small pump at the belly, no sway. A sheet without this row and `jogAway` borrows the run's. Drawn by `src/views.py` |
| 35 | `jogAway` | 8 | The same going away |
| 36 | `jogTowardCarry` | 8 | `jogToward` with the ball tucked under his left arm (screen right) |
| 37 | `jogAwayCarry` | 8 | `jogAway` with the ball under his arm: a sliver of it shows |
| 38 | `walkToward` | 8 | Walking across the field, coming at the camera: the feet leave the ground by a pixel, the body rises a pixel as one leg passes the other, the arms hang and swing. Used in a play and between plays (to the huddle, out to his spot). A sheet without this row and `walkAway` keeps the profile walk. There is no carry row: a walking carrier has the ball pasted on, as in profile |
| 39 | `walkAway` | 8 | The same going away |
| 40 | `standToward` | 2 | Standing still facing the camera (owner, 2026-11-19): the profile `stand`'s two frames from the front, the second settled a pixel. Used in a play for a man standing with his facing across the field, and between plays for one looking at the scorer or at the middle of the huddle. Before the snap a standing man is a profile. A sheet without this row and `standAway` keeps the profile. Drawn by `src/views.py` |
| 41 | `standAway` | 2 | The same from behind |
| 42 | `backpedal` | 8 | A defender giving ground with his eyes on the play (owner, 2026-11-19): the `ready` stance's body on short steps that reach back and touch down on the toes, the hands carried in front. The page shows it for a man moving against the way he faces (more than 120 degrees off it), in place of the jog, walk or run, **only while he is slower than 3.8 yd/s**: faster, he has turned and runs the way he is going, his head still on what he faced, until he is under 3.0 again (`findBackpedals`; owner, 2026-11-19, the punt team's jammers backpedalled the length of the punt); not for the carrier, and a man facing the camera or away keeps the front or back view. Frames step with the distance covered. A sheet without the row keeps the jog. **Not yet seen in a film**: step length and speed are first guesses. Drawn by `src/rig.js` |
| 43-63 | `<row>LookBack`, `<row>LookToward`, `<row>LookAway` | as the row | **The head turned on the body** (owner, 2026-11-19: *"players heads need to be able to swivel based on where they are looking"*), for `stand`, `run`, `jog`, `walk`, `runCarry`, `jogCarry` and `backpedal`: the same frames with the profile shell mirrored over the same neck (looking back), the front view's head (looking at the camera) or the back view's (looking away). Drawn by `src/rig.js` (`helmet`, `HEAD_ROWS`) and written in by `src/rig_rows.py` with the names in `HEAD_ROWS` |
| 64-87 | `<row>LookRight`, `<row>LookLeft` | as the row | The same for the front and back rows (`runToward` ... `standAway`, carry rows too): the profile helmet turned to the screen's right or left, its face and bar with no outline. Drawn by `src/views.py` (`head`, `HEAD_ROWS`) |
| 88 | `spike` | 2 | The showman's touchdown (owner, 2026-11-27): the ball up over the helmet in the near hand (**draw the ball**), then slammed down (no ball: the page bounces it off the turf and away). Drawn by `src/rig.js` |
| 89 | `handBall` | 2 | The stoic's touchdown: the ball held out in front at the chest (**draw the ball**), then offered farther; the page has him walk it to the back judge, or drop it and walk away |
| 90 | `pointFwd` | 2 | A showman's first down or great catch: the arm cocked by the helmet, then thrown out level |
| 91 | `flex` | 2 | The fiery man's celebration: both arms curled up at the shoulder, one in front and one behind, then squeezed |
| 92 | `highStep` | 4 | A low-discipline fiery man's uncontested run to the end zone: knees driven to the waist in turn, the ball held up (**draw the ball**) |
| 93 | `walkCarry` | 8 | The walk with the ball tucked (**draw the ball**): the stoic carrying a touchdown ball over to the official |
| 94-96 | `robot`, `chicken`, `shuffle` | 4, 4, 7 | The showman's dances, facing the camera and never mirrored, one at random (owner, 2026-11-27: *"all three, randomly selected"*). Drawn by `src/views.py` (`CELEBS`; `views.py robot chicken shuffle` writes only these rows) |
| 105 | `blockStep` | 4 | An engaged man on the move (owner, 2026-12-08: blockers and rushers slid on planted feet): the block's body and hands on short chop steps, the stagger kept, each foot planting ahead and driven back under him, half a cycle apart. The page shows it in place of the block for an engaged man moving faster than 0.8 yd/s (`BLOCK_STEPS`), seen in profile; frames step with the ground covered (`BLOCK_STEP_UNITS`), played backward for a man giving ground to his man (`drive`). Drawn by `src/rig.js` (`POSE.blockStep`) and written in by `src/rig_rows.py blockStep` |

The page swaps a `Look` row in for its body row on the overhead camera, frame for frame, when the man's head points 40 degrees or more off the way his body is drawn (`headRow` in `film_views.html`). Where his head points comes from the tape (`build_reel.py` writes each man's head turn off his hips as a fourth element of each frame, from the engine's `lookOf`, which turns the head up to 110 degrees). A flip that lasts under three frames is ignored, so a head near a boundary does not flicker. A sheet without a `Look` row keeps the plain row. The broadcast camera draws chips, not sprites, so it has no heads to turn.

The move rows (10-17) play at the step where the engine made the move, which the film records by name. A missed dive, a diving tackle and a dive for a loose ball use `dive`.

You can change the number of frames: draw more cells to the right and update `frames` (and `fps`) for that row in `players.json`. Animation **names** are fixed, because the page chooses an animation by name. A new kind of animation needs a code change.

**A row your sheet does not have falls back to the built-in frames.** So when the page learns a new animation, a sheet you have already drawn keeps working, and the new animation shows in the built-in style until you draw it. Run `export_sheet.py` into a scratch copy to get the new rows' cells.

**Do not draw the ball** except in `throw` frame 0, `pumpfake`, the carry rows, `punt` frames 0-1, `hold` frame 1, `slide`, `takeKnee`, `lunge`, `stiffarm`, `juke`, `hurdle` and `spin`. For a carrier, the page uses the `…Carry` row when the sheet has one and draws nothing over it. In any other frame (a carrier caught in a frame that is not his own) it draws the carry ball from `ball.png` at his chest, about 16 px above the anchor and 3 px in front; on `dive` it goes in his arms, about 8 px above the anchor and 3 px in front, and on `down` at his middle.

## Colours: draw in the key, and the page dresses each team

Every pixel in a **key colour** is replaced per team (see **Kits** below) and per player (six skin tones). Use these exact values: no anti-aliasing, and alpha either fully on or fully off.

| Part | Key | Becomes |
|---|---|---|
| `helmet` | `#ff0000` | team colour |
| `helmetLit` | `#ff8080` | helmet highlight |
| `helmetDark` | `#800000` | the helmet in shadow, under the back of the shell |
| `stripe` | `#ffff00` | helmet stripe: the accent. Drawn on the front and back views only; the profile shell is plain (owner, 2026-11-18) |
| `jersey` | `#00ff00` | the jersey colour at home (see **Kits**), white away |
| `jerseyDark` | `#008000` | the jersey in shadow |
| `trim` | `#ff8000` | the collar, sleeve stripe, belt, sock band and the front and back numbers: the secondary (see **Kits**) |
| `pants` | `#0000ff` | the secondary where it can be, else white at home and the jersey colour away (see **Kits**) |
| `pantsDark` | `#000080` | the pants in shadow |
| `piping` | `#ff0080` | the pants piping up the leg: the secondary, or the primary where the pants are the secondary |
| `socks` | `#00ffff` | the jersey colour at home, the primary away |
| `socksDark` | `#008080` | the socks in shadow |
| `skin` | `#ff00ff` | the player's skin tone |
| `skinDark` | `#800080` | the skin in shadow |
| `mask` | `#94a3b8` | the facemask: the secondary colour (or tertiary, or grey) if it shows on the helmet |
| `maskShadow` | `#5b6577` | the facemask's lower bar and the ear hole, the mask colour at 0.62 |

Any other colour is kept exactly as drawn. The sheet uses these fixed colours: outline `#0b1220`, cleats `#111827`, ball `#7a3d14` with laces `#f8fafc`, and the carried ball `#9a5427` / `#4a240e`. You can add new fixed colours. Just keep clear of the key colours.

**Draw your own outline, in `#0b1220`.** The page adds one to its built-in players but does not add one to a sheet. The exported frames already have it.

**The face and the facemask have no outline in profile** (owner, 2026-11-18). The page shades the outline to a darker tone of what it touches (below), so an outline round the single bar became more bar (a row under it and pixels above and beyond its tip, which read as something strapped over the face) and an outline down the front of the face became more face. In `rig.js` the helmet's skin and mask pixels (`FACE_BARE`) throw no outline; the shell, the body and the limbs keep theirs.

**No outline where a near part crosses a far limb** (owner, 2026-11-18). An outline inside the figure is not shaded by the page, so it stayed the raw outline colour: near-black specks inside the legs and beside the far arm. The far leg and far arm are already drawn in their shadow tones, so in `rig.js` a near part throws no outline onto them. The cleats and the arms keep their outline: the arms are two pixels wide and the outline is most of their bulk.

**No black pixel inside the jersey** (owner, 2026-11-18). Where two parts meet at a corner (a forearm leaving the chest, the step under the pads, the ball against the body, a lineman's arm against his side) their outlines sit two deep, and the page shades only the outer one. The one behind stayed near-black: a crease on a dark jersey, a black dot on a road white. `rig.js` (`creases`) turns an outline pixel that touches no empty cell and does touch the jersey into the jersey's shadow tone, and repeats until nothing changes (after the first pass a pixel beside the ball or the pants is left). The line under the helmet is left alone. Beside an arm or a hand the pixel is the arm's shadow tone (`skinDark`) instead, in profile as on the front and back views (owner, 2026-11-19): a crease that touches skin, and an outline pixel shut in between a hand and the pants or belt, or between the two arms. Beside the ball, the helmet or the mask the outline stays, as their edge. The front and back rows from `views.py` get the same treatment (owner, 2026-11-19; `creases` there): the near-black bar that ran down each side of the jersey, between the forearm and the waist, is the arm's shadow tone (`skinDark`): the inside of the arm in shade. The jersey's shadow tone was tried there first, and on a road white it read as more jersey and made the midsection look wider. A changed pixel that touches no skin (under a sleeve, above the carried ball) is the jersey's shadow tone.

**The page shades the outer outline.** After recolouring, every outline pixel on the outside of a figure (touching empty space or the edge of its frame) becomes the colour it borders inside the figure, darkened to 75% (`shadeEdges` in `film_views.html`). So skin gets a darker skin edge and a white jersey a grey one, for every club and skin tone. Outline pixels inside a figure, such as an eye or a line between an arm and the body, stay as drawn. The ball sheet, the effects sheet and the sideline crew get the same treatment, so draw them in `#0b1220` too.

**Beside white, the players' edge stays white** (owner, 2026-11-18). White at 75% is a light grey, and with white's own grey shadow tone it left a white jersey or white pants with a blurry edge. On the player sheet an outline pixel that borders a pale colour (light and nearly colourless: white, the off-whites and creams, a light silver, and white's shadow tones) takes that colour unshaded, so the part keeps its full size with no grey ring (`keepPale` in `shadeEdges`). The ball, the effects and the sideline crew shade as before.

## Kits

`kitOf` in `film_views.html` dresses each team from `color`, `secondaryColor` and `tertiaryColor` (exported by `capture.py`). A reel captured before that falls back to the primary and white. The rules below are the owner's rulings of 2026-10-30 and 2026-11-18; the reasons are in the comments above `kitOf`.

| | Home | Away |
|---|---|---|
| helmet | primary, with its own lit and shadow tones; the mask in the secondary | the same |
| jersey | primary. **Never white, off-white or silver**: a pale primary (Extras, Trains, Beans) gives the jersey to the secondary and stays on the helmet, trim and pants | white |
| trim (collar, sleeve stripe, belt, sock band, the numbers and helmet stripe on the front and back views) | the colour beside the jersey: the secondary, or the primary where the jersey is the secondary | the secondary, **deepened until it reads on white** (gold becomes an old gold); the primary if the secondary is near white |
| pants | the colour beside the jersey (white if it doesn't show on the jersey or is skin-like), piped in the jersey colour, or on white pants in the secondary | the secondary if it shows on white, is not skin-like and is dark enough to stand under the white jersey (OKLab lightness 0.8 or less); else the jersey colour |
| socks | the jersey colour | the primary (the jersey colour for an off-white primary) |

Every secondary colour is checked against what it sits on: it shows if its colour difference (OKLab) is at least 0.15, so coral on light blue shows though the two are equally bright. If it fails, the tertiary is tried, then white or the primary. Where the pants are the secondary, the piping is the jersey colour.

A skin-like colour never becomes pants, because it reads as bare legs. Skin-like means a tan, peach or brown: an orange hue (20-100 degrees in OKLCH) at low chroma. Minnesota's pale gold is one, so the Pops wear white pants at home, and so do the Grillmeisters (dark brown). A saturated gold, red, coral or maroon is not skin-like: the Strangers wear gold pants and the Monuments red.

The darks and lights (`jerseyDark`, `pantsDark`, `socksDark`, `skinDark`, `helmetLit`, `helmetDark`, `maskShadow`) are tones of the colour made in OKLCH (`kitShade`, `kitLight`), not the colour times a number.

To see every club's kit after a change to these rules, dress the sheet with the page's own `kitOf` (lift the block from `const hexMul` to the end of `kitOf` and call it with `teams = [club, club]` for 0 and 1).

## The ball

`ball.png` uses 16 x 16 cells anchored at (8, 8), in fixed colours. The page reads it from `ball.json`.

| Row | Animation | Frames | Used when |
|---|---|---|---|
| 0-3 | `spiral` | 4 each | A pass in the air. One row per nose angle (0, 45, 90, 135 degrees counter-clockwise from facing right), chosen from the ball's direction on screen; the laces roll through the 4 frames |
| 4 | `tumble` | 4 | A kick in the air, end over end |
| 5 | `carry` | 1 | The ball at a carrier's chest, when his frame has no ball drawn in |
| 6 | `dead` | 1 | A dead ball, anchored on the ground (`anchor` in `ball.json`). It is the spiral's level frame, laces up, so a ball that lands is the same size as it was in the air (owner, 2026-11-25: it used to shrink to a smaller 8 x 5 drawing at the end of a play) |

Without `ball.png`, the page draws its old rectangles.

## Workflow

```
.venv/bin/python tools/viewer/film/export_sheet.py        # the starter sheet (refuses to overwrite players.png without --force)
# ... draw over sprites/players.png ...
.venv/bin/python tools/viewer/film/build.py               # writes out/film_views.html, which uses your frames
```

To check a sheet: open `out/film_views.html` and run `__filmTools.selfCheck()` in the console. It compares your frames with the built-in ones. An untouched export reports `differ: 0`, and an edited sheet reports how many frames you changed. Every frame of the v2 sheet differs.

- **The face opening is six wide** (owner, 2026-11-28: *"the face on sprite helmet face opening looks a bit too narrow"*): the front head in `src/views.py` (`helmet`) and the turned-toward head in `src/rig.js` (`SHELL_TOWARD`) leave a pixel of shell each side of the face; the chin keeps the shell either side of it, the bottom still rounded (filling its corners with shell looked *"too squared off at the shoulders"*). The outline pixel shut in at each corner, which the edge shading cannot reach, is drawn as the shoulder's shadow by the film page (`jawSeams`) instead of near black. Redrawn rows: the front and back views and the three dances (`views.py`), and the seven `*LookToward` rows (`rig_rows.py`); each was first checked to come out of the old code pixel for pixel, so nothing drawn over by hand was lost. Backups: the session scratchpad's `face/players_before_face.png`.

## blockToward / blockAway (2026-11-29)

The block seen from the front and from behind, 2 frames each (`src/views.py`, `blockFrame`): sunk into a wide base, both
hands on his man; frame two drives a pixel lower with the hands a pixel higher. Owner: *"there are a lot of weird instances
where a player is facing the wrong way while grappling"*. The page now turns a blocker (flag 1) or a man holding the carrier
(flag 2) to face the man the tape says he is engaged with, and uses these rows when that is more across the field than
along it (`acrossView`, `VIEW_ACROSS`). Redraw with `python3 tools/viewer/film/sprites/src/views.py blockToward blockAway`.


## throwToward / throwAway (2026-12-06)

The throw seen from the front and from behind, 2 frames each like `throw` (`src/views.py`, `throwFrame`): frame 0 the ball
cocked up by the helmet in his right hand (**the ball is drawn**), frame 1 the release, the ball gone. From the front his
right arm is on the screen's left and comes through across his body at us; from behind it is on the right and goes up past
the helmet, away. The glove arm points at his man, then pulls down. Owner: *"we need a throwing sprite/animation when the
throw is basically sideways like on screens"*. The page uses them when the ball's first quarter second off his hand goes
more across the field than along it (`THROW_VIEW`, `VIEW_ACROSS`): about 4 in 10 passes (screens, hitches, whips, checkdowns
to a wide man). Redraw with `python3 tools/viewer/film/sprites/src/views.py throwToward throwAway`.

## diveToward / diveAway / downToward / downAway: a dive along the camera's line (2026-12-07)

Owner: *"we may need a sprite for when a player dives/falls toward or away from the camera"* -- 40% of the dives drawn and
45% of the men drawn lying down face mostly up or down the field. One frame each, drawn by `src/views.py` (`_diveBody`), head up:
toward the camera his facemask is lowest with both hands reaching under his chin, then his shoulders, his back and his legs
trailing up the screen to his soles; away from it his soles are nearest, then his legs, his back and the back of his helmet
with his arms past it. The helmets are the run's. `dive*` is two rows off the ground, `down*` on it. Never mirrored (`isAcross`).
Tried and dropped the same day: arms flung wide (*"road kill"*), and the profile squashed (*"just looks like the side on but
shorter"*); `DIVE_END_ON_PROFILE` keeps the second as a switch.

## faces.png / faces.json: the players' faces (2026-12-06; Dotto Emoji since 2026-12-07)

⚠️ **Since 2026-12-07 the sheet is Dotto Emoji's** (owner: *"i want to try using actual emojis (faces or people only)"*, then
*"ok lets go with dotto and see how it looks"*): real emoji as 16 x 16 pixel art with black outlines, two a personality, written
by `src/dotto_faces.py` (`PICKS`) from the set's own sheet and list vendored in `src/dotto/`. **Licence: CC BY-SA 4.0**
(`src/dotto/LICENSE.md`); credit *"Dotto Emoji by Henry Chandler and the Meritite Union"* where the faces are shown
(`faces.json` `credit`). Used unmodified; an edited face would have to be shared under the same licence. Running `faces.py`
writes the tinted faces below back over it.


Our own pixel emoji, one a personality (owner: *"I'd like to see actual "emojis", but I guess we'd actually need to create
our own"*; of two sample styles, the tinted one). 16 x 16, a round face in the personality's colour, outlined like the
players, with an expression and a prop (fiery's flames, the android's antenna, the knight's visor, the mystic's third eye).
One row a personality, the good face (a positive moment, a win) in column 0 and the bad in column 1; `faces.json` names
the rows. Drawn by `src/faces.py` (`FACES`: the tint, and each face's eyes, mouth and prop); `--preview PATH` writes a big
labelled sheet. The broadcast shows the speaker's face at the left of his speech bubble and at the start of the line at the
foot of the screen (`film_views.html` `faceImg`); the game sends his personality and the moment's mood with the line
(`film_live.sayFor`, `postgameSays`). Draw over a face like any other sprite; running `faces.py` again redraws them all.
