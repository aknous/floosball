# Player sprite sheet

The film page draws its players from `players.png`, described by `players.json`. When both files are here, `build.py` puts them in the page. Without them the page draws its built-in players.

`players.png` was exported from the built-in players (`export_sheet.py`). Draw over it, rebuild, and the page uses your frames. Everything below is sized so a frame drops in **as drawn, with no rescaling**.

## Size: draw at 1:1

One sprite pixel is one pixel of the game picture. Keep `"scale": 1`.

| | |
|---|---|
| Game picture | 960 x 540 (the page shows it about 1.3x, with no smoothing) |
| Along the field | 17.4 px per yard |
| Across the field | 8.0 px per yard (the overhead squashes depth to 0.46) |
| Height | 13 px per yard (the ball in the air uses the same scale) |
| A standing player | about 11 px wide and 27 px tall, plus a 1-px outline (13 x 29) |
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
| 1 | `run` | 4 | Running. Speed-scaled: `fps` 9 is the base, faster for faster men |
| 2 | `walk` | 4 | Walking between plays (4.2 frames/s) |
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

The move rows (10-17) play at the step where the engine made the move, which the film records by name. A missed dive, a diving tackle and a dive for a loose ball use `dive`.

You can change the number of frames: draw more cells to the right and update `frames` (and `fps`) for that row in `players.json`. Animation **names** are fixed, because the page chooses an animation by name. A new kind of animation needs a code change.

**A row your sheet does not have falls back to the built-in frames.** So when the page learns a new animation, a sheet you have already drawn keeps working, and the new animation shows in the built-in style until you draw it. Run `export_sheet.py` into a scratch copy to get the new rows' cells.

**Do not draw the ball** except in `throw` frame 0. The page draws the carrier's ball at his chest, about 16 px above the anchor and 3 px in front.

## Colours: draw in the key, and the page dresses each team

Every pixel in a **key colour** is replaced per team (home in its colour, away in white trimmed in its colour) and per player (six skin tones). Use these exact values: no anti-aliasing, and alpha either fully on or fully off.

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
| `socks` | `#00ffff` | team colour at home, white away |
| `socksDark` | `#008080` | the socks in shadow |
| `skin` | `#ff00ff` | the player's skin tone |
| `skinDark` | `#800080` | the skin in shadow |

Any other colour is kept exactly as drawn. The exported sheet uses these fixed colours: outline `#0b1220`, facemask `#94a3b8`, cleats `#111827`, ball `#7a3d14` with laces `#f8fafc`. You can add new fixed colours. Just keep clear of the key colours.

**Draw your own outline.** The page adds one to its built-in players but does not add one to a sheet. The exported frames already have it.

## Workflow

```
.venv/bin/python tools/viewer/film/export_sheet.py        # the starter sheet (refuses to overwrite players.png without --force)
# ... draw over sprites/players.png ...
.venv/bin/python tools/viewer/film/build.py               # writes out/film_views.html, which uses your frames
```

To check a sheet: open `out/film_views.html` and run `__filmTools.selfCheck()` in the console. It compares your frames with the built-in ones. An untouched export reports `differ: 0`, and an edited sheet reports how many frames you changed.
