# Kicking game, three-point stance and pre-snap stances

Unpack over the repo root. The changes:

| File | Change |
|---|---|
| `tools/viewer/film/sprites/players.png`, `players.json` | 27 rows, 256 x 864. New: `stance` (21), `kick` (22), `punt` (23), `hold` (24), `set` (25) and `ready` (26). Rows 0-20 are unchanged except for the facemask and the jersey number. |
| `tools/viewer/film/sprites/src/rig.js` | The poses for the four new rows. |
| `tools/viewer/film/sprites/README.md` | Rows 21-24 added. |
| `tools/viewer/film/film_views.html` | Patched from the copy in your repo now, which doesn't have the stance patch yet, so both are applied here: |

- **Pre-snap poses:** `setPose(pos)` gives each man his pose once he reaches his spot before the snap. Linemen (OL, DL, DE) go down in `stance`, receivers (WR, TE) in `set`, and LB, CB, S, RB and FB in `ready`. The QB and the kickers stand. Each pose is one still frame with no idle, held until the man moves after the snap. A defender standing still after the snap keeps his ready stance.
- **Kick:** `KICK` is set in `load()` for `kick` (field goal and extra point), `kickoff` and `punt` films. The kicker is the `K` or `P`, and the holder is the `H`. The kick moment is the last frame with the ball low (under 1.2 yd) before it first climbs past 2.5 yd.
- **Kicker frames:** plant from 0.25 s before the kick (0.35 s for a punter holding the ball out), the strike within 0.08 s of it, and the follow-through to 0.55 s after.
- **Holder frames:** on a knee before the snap, hands out. Once the ball is on the turf within 1.5 yd of him, he holds it up until the kick, and the page skips drawing its own ball for those frames.
- **Drawn ball:** the page doesn't paint its own carried ball over `hold1`, `punt0` and `punt1`, which draw theirs.

If the sheet has no `kick`, `punt`, `hold` or `stance` row, those men use the old frames. On your current reel the kick moment lands at 1.34 s on the field goal and the extra point (the ball leaves the tee between 1.34 and 1.46 s) and at 2.11 s on the punt. A kickoff film starts at the kick, so it shows only the strike and the follow-through.
