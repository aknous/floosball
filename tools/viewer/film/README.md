# Film page prototype

How a physical play could look on the website: a pixel overhead camera (Retro Bowl style) and a broadcast camera. Each plays a drive of real-league physical film, including what happens between plays.

| File | What it is |
|---|---|
| `film_views.html` | The page template. `__REEL__` and `__SPRITES__` are filled in by `build.py` |
| `reel.json` | The drive it plays, from `build_reel.py` |
| `sprites/` | The player sprite sheet and its spec (`sprites/README.md`) |
| `build.py` | Template + reel + sheet -> `out/film_views.html`, one file that opens straight from disk |
| `capture.py` | Plays one real-league physical game with every field simulation taped, then joins the tapes to the play-by-play |
| `build_reel.py` | Picks two drives from a captured game and writes a reel |
| `export_sheet.py` | Exports the built-in players as a starter sheet in key colours |

## A new drive

```
.venv/bin/python tools/viewer/film/capture.py 21 /tmp/game.json                          # from the repo root; ~1 min
.venv/bin/python tools/viewer/film/build_reel.py /tmp/game.json x                        # list the drives
.venv/bin/python tools/viewer/film/build_reel.py /tmp/game.json tools/viewer/film/reel.json 9 10 19   # any drives, in order
.venv/bin/python tools/viewer/film/build.py
```

Whole games do not replay from a seed, so each capture is a different game.

## Decisions so far (owner, 2026-10-20)

- Film is kept for the current week only, like play-by-play.
- The next snap waits for the film to finish.
- The overhead is the direction. It always shows sideline to sideline, with one scale for the players' and the ball's height.
- Animation is simple pixel frames, not 3D bodies.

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
