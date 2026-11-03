# Player sprite sheet

The film page draws its players from `players.png`, described by `players.json`. When both files are here, `build.py` puts them in the page. Without them the page draws its built-in players.

`players.png` is drawn by `src/rig.js` (v2: a true-profile body with 16-bit shading, 8-frame run, jog and walk cycles, and carry rows). Draw over it, rebuild, and the page uses your frames. `ball.png` / `ball.json` are the ball's own sheet (see **The ball** below). `src/rig.js` and `src/ball.js` are the source; they run in a browser (`FloosRig.sheet()`, `FloosBall.ROWS`) and paint the frames pixel by pixel. ⚠️ `export_sheet.py --force` writes the old built-in frames over this sheet. Everything below is sized so a frame drops in **as drawn, with no rescaling**.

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
  - for `dive`, the ground point under him (the built-in dive floats about 4 px above it).
- **Every frame faces right**, toward the end zone on the right. The page mirrors frames for players facing left, around the anchor.
- **Keep everything inside the cell.** Raised arms can reach row 0.

| Row | Animation | Frames | Used when |
|---|---|---|---|
| 0 | `stand` | 2 | Standing still (an idle loop, 1.1 frames/s) |
| 1 | `run` | 8 | Running. Speed-scaled: `fps` 18 is the base (twice the old 9 for twice the frames), faster for faster men |
| 2 | `walk` | 8 | Walking between plays (8.4 frames/s) |
| 3 | `block` | 2 | Engaged with a man: blocking or shedding (3 frames/s) |
| 4 | `throw` | 2 | The passer. Frame 0 is the ball cocked behind the helmet (**draw the ball**), frame 1 is the release (no ball) |
| 5 | `reach` | 1 | The receiver's hands up for the catch |
| 6 | `celebrate` | 2 | A scorer and his teammates after a touchdown (4 frames/s) |
| 7 | `kneel` | 1 | Getting up off the ground |
| 8 | `dive` | 1 | A tackler wrapping a man, and the tackled man on his way down |
| 9 | `down` | 1 | On the ground (lying face forward, head to the right) |
| 10 | `stiffarm` | 2 | A ball carrier's stiff arm (0.5 s from the moment the engine logs it) |
| 11 | `juke` | 2 | A ball carrier's juke: the plant, then the cut (0.4 s) |
| 12 | `spin` | 4 | A ball carrier's spin move (0.5 s) |
| 13 | `hurdle` | 3 | A ball carrier hurdling a tackler: take-off, in the air, landing (0.55 s). **The page lifts it off the ground**: draw it standing on the anchor |
| 14 | `leap` | 2 | A receiver going up for the ball (0.5 s). Lifted by the page like `hurdle` |
| 15 | `stretch` | 1 | A ball carrier lunging for the line to gain (0.5 s) |
| 16 | `pumpfake` | 1 | The passer's pump fake, ball in hand (**draw the ball**) (0.3 s) |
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
| 27 | `runToward` | 8 | Running or jogging facing more across the field than along it (past 50 degrees), coming at the camera: seen from the front, facemask and the number on the chest. Not mirrored. Drawn by `src/views.py` |
| 28 | `runAway` | 8 | The same going away from the camera: seen from behind, the helmet's stripe and the number on the back |
| 29 | `runTowardCarry` | 8 | `runToward` with the ball tucked under his left arm (screen right) |
| 30 | `runAwayCarry` | 8 | `runAway` with the ball under his arm: from behind, only a sliver of it shows |
| 31 | `slide` | 2 | A ball carrier giving himself up feet first (a quarterback's slide): frame 0 dropping onto the hip, the lead leg out low; frame 1 sliding seated, the lead leg flat with the toe up, the trail knee up, leaning back with a hand down behind him. **Draw the ball**, tucked to the chest. Drawn by `src/rig.js` (`SLIDE`) and written in by `src/rig_rows.py slide` |
| 32 | `takeKnee` | 2 | The quarterback taking a knee in the victory formation: frame 0 sinking, the back knee bending toward the turf; frame 1 down on the back knee, the front shin upright. **Draw the ball**, tucked to the chest. Played from just before the engine's `kneel` mark until he gets up after the whistle. Drawn by `src/rig.js` (`TAKE_KNEE`) and written in by `src/rig_rows.py takeKnee` |

The move rows (10-17) play at the step where the engine made the move, which the film records by name. A missed dive, a diving tackle and a dive for a loose ball use `dive`.

You can change the number of frames: draw more cells to the right and update `frames` (and `fps`) for that row in `players.json`. Animation **names** are fixed, because the page chooses an animation by name. A new kind of animation needs a code change.

**A row your sheet does not have falls back to the built-in frames.** So when the page learns a new animation, a sheet you have already drawn keeps working, and the new animation shows in the built-in style until you draw it. Run `export_sheet.py` into a scratch copy to get the new rows' cells.

**Do not draw the ball** except in `throw` frame 0, `pumpfake`, the carry rows, `punt` frames 0-1, `hold` frame 1, `slide` and `takeKnee`. For a carrier, the page uses the `…Carry` row when the sheet has one and draws nothing over it. In any other frame (the moves) it draws the carry ball from `ball.png` at his chest, about 16 px above the anchor and 3 px in front.

## Colours: draw in the key, and the page dresses each team

Every pixel in a **key colour** is replaced per team (see **Kits** below) and per player (six skin tones). Use these exact values: no anti-aliasing, and alpha either fully on or fully off.

| Part | Key | Becomes |
|---|---|---|
| `helmet` | `#ff0000` | team colour |
| `helmetLit` | `#ff8080` | helmet highlight |
| `stripe` | `#ffff00` | helmet stripe (white) |
| `jersey` | `#00ff00` | team colour at home, white away |
| `jerseyDark` | `#008000` | the jersey in shadow |
| `trim` | `#ff8000` | white at home, team colour away |
| `pants` | `#0000ff` | white at home, team colour away |
| `pantsDark` | `#000080` | the pants in shadow |
| `piping` | `#ff0080` | the pants piping up the leg: the secondary, or the primary where the pants are the secondary |
| `socks` | `#00ffff` | team colour at home, white away |
| `socksDark` | `#008080` | the socks in shadow |
| `skin` | `#ff00ff` | the player's skin tone |
| `skinDark` | `#800080` | the skin in shadow |
| `mask` | `#94a3b8` | the facemask: the secondary colour (or tertiary, or grey) if it shows on the helmet |
| `maskShadow` | `#5b6577` | the facemask's lower bar and the ear hole, the mask colour at 0.62 |

Any other colour is kept exactly as drawn. The sheet uses these fixed colours: outline `#0b1220`, cleats `#111827`, ball `#7a3d14` with laces `#f8fafc`, and the carried ball `#9a5427` / `#4a240e`. You can add new fixed colours. Just keep clear of the key colours.

**Draw your own outline, in `#0b1220`.** The page adds one to its built-in players but does not add one to a sheet. The exported frames already have it.

**The page shades the outer outline.** After recolouring, every outline pixel on the outside of a figure (touching empty space or the edge of its frame) becomes the colour it borders inside the figure, darkened to 75% (`shadeEdges` in `film_views.html`). So skin gets a darker skin edge and a white jersey a grey one, for every club and skin tone. Outline pixels inside a figure, such as an eye or a line between an arm and the body, stay as drawn. The ball sheet, the effects sheet and the sideline crew get the same treatment, so draw them in `#0b1220` too.

## Kits

`kitOf` in `film_views.html` dresses each team from `color`, `secondaryColor` and `tertiaryColor` (exported by `capture.py`). A reel captured before that falls back to the primary and white.

| | Home | Away |
|---|---|---|
| helmet | primary, with a secondary stripe and mask | the same |
| jersey | primary | white |
| trim (sleeves, pads stripe, belt, number, sock band) | secondary | secondary, or primary if the secondary doesn't show on white |
| pants | secondary (white if it doesn't show or is skin-like), piped in the secondary | secondary (primary if it doesn't show on white or is skin-like), piped in the secondary |
| socks | primary | primary |

Every secondary colour is checked against what it sits on: it shows if its colour difference (OKLab) is at least 0.15, so coral on light blue shows though the two are equally bright. If it fails, the tertiary is tried, then white or the primary. Where the pants are the secondary, the piping is the primary. A secondary close to a skin tone never becomes pants, because it reads as bare legs. Minnesota's pale gold is one, so the Pops wear white pants.

## The ball

`ball.png` uses 16 x 16 cells anchored at (8, 8), in fixed colours. The page reads it from `ball.json`.

| Row | Animation | Frames | Used when |
|---|---|---|---|
| 0-3 | `spiral` | 4 each | A pass in the air. One row per nose angle (0, 45, 90, 135 degrees counter-clockwise from facing right), chosen from the ball's direction on screen; the laces roll through the 4 frames |
| 4 | `tumble` | 4 | A kick in the air, end over end |
| 5 | `carry` | 1 | The ball at a carrier's chest, when his frame has no ball drawn in |
| 6 | `dead` | 1 | A dead ball, anchored on the ground (`anchor` in `ball.json`) |

Without `ball.png`, the page draws its old rectangles.

## Workflow

```
.venv/bin/python tools/viewer/film/export_sheet.py        # the starter sheet (refuses to overwrite players.png without --force)
# ... draw over sprites/players.png ...
.venv/bin/python tools/viewer/film/build.py               # writes out/film_views.html, which uses your frames
```

To check a sheet: open `out/film_views.html` and run `__filmTools.selfCheck()` in the console. It compares your frames with the built-in ones. An untouched export reports `differ: 0`, and an edited sheet reports how many frames you changed. Every frame of the v2 sheet differs.
