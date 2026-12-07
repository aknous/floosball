# Film page prototype

How a physical play could look on the website: a pixel overhead camera (Retro Bowl style), cutting to a camera behind the kicker for field goals and extra points. The broadcast camera was removed on 2026-11-25 (owner: *"I think we can get rid of the broadcast view altogether"*). It plays a drive of real-league physical film, including what happens between plays.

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

## Arcade effects (owner, 2026-11-25)

The owner wants watching to feel like an addictive mobile game: visual only for now (no sound), keyed to the film's own events.

- **Fireball.** A pass that leaves the hand at 24.45 yd/s (50 mph) or faster (2026-11-26: it marks a cannon. The engine now holds every ball to the passer's arm, so the fastest ball in the league is ~55 mph; an arm-85 passer gets to 50 only stepping fully into a flat-out throw, an arm-100 on nearly any flat-out throw) burns to the receiver: a short, thin flame (yellow at the ball to a red tail, about a ball-width and a half wide and an eighth of a second long), licking slightly on the 20-a-second clock, a faint wisp of smoke, a small glow at the ball, and a few sparks where it ends (caught, dropped, knocked down or picked). The speed is the ball's 3D speed over its first quarter second out of the hand (`FIRE_SPEED`, `drawFire`). On a real-league game passes leave at a median 42 mph and the hardest at 53. It must also be a throw: the ball flies 15 yards or more from the hand to where it ends (`FIRE_REACH`; the owner did not want a screen burning). Only arms of 85 and up burn: over 60 light games about 4% of throws from an 85-89 arm and 12% from a 90+, none below 85 (about two a game in the light games' strong-arm pool); a game between two average arms burns none. The owner had it dialled back on 2026-11-26 (it read as too much): the flame is half as wide and half as long, has no white core, and the sparks are halved.
- **Hit-stop and shake.** At the impact the film's clock holds (`HOLD`: 0.24 s on a sack, 0.26 on a pick, 0.22 on a ball knocked loose, 0.15 on a big tackle; first built at 0.08-0.12, which the owner could not see) and the field and its labels shake both ways in stepped pixels for 0.3 s of real time (`JOLTS`, `joltOffset`). Read off the tape: every sack, every interception, a forced fumble, and a tackle whose tackler closed at `BIG_HIT_YPS` (12 yd/s) or more within 2.5 yd in the last 0.9 s (`closingSpeed`; three filmed games: median 6.4, p90 11.9, so 6-10 a game), which also takes the big-hit burst. Only the play freezes: the bursts, alerts and call-outs age on through the hold (`fxAge`, `joltLog`), so PICKED OFF and FUMBLE pop on the impact instead of after it, while each still ends where it did in the play (FUMBLE hands over to BALL! at the recovery). Only while playing; a scrub spends the jolts behind it.
- **TOUCHDOWN!** is a splash in the middle of the screen (owner, 2026-11-26): the scoring club's own chip, like BALL!, much bigger, with a gold ring so it shows on any end zone. Since 2026-11-27 it carries the club's crest beside the word and the scorer's name under it (left off for a man the film has no name for).
- **Celebrations by personality** (owner, 2026-11-25 and 2026-11-27; `celebrationsFor`, `scorerCeleb`). Only a named man has a personality (`roster.rosterOf` carries it and his discipline; `build_reel.py` fills it in for an older capture). Three groups (`CELEB_GROUP`):
  - stoic: a touchdown is walked over to the back judge (who appears at the back of the end zone) and handed to him, or dropped where he stands and walked away from; nothing else;
  - showman: a touchdown is spiked (the ball flies off the turf and away) and then danced, the robot, the chicken or the shuffle at random; a first down or a great catch is pointed out (`pointFwd`); a sack or a takeaway is danced;
  - fiery: everything is flexed, and a man under `HIGH_STEP_DISCIPLINE` (75) high-steps the last yards of a run to the end zone with nobody within `UNCONTESTED_YDS` (5).
  Teammates leave a celebrating scorer room (a wider ring, and they come once it has had its moment) and meet a stoic one on his way back out. A non-scoring celebration lasts `CELEB_SECS` (1.3 s) once he is up, before he walks back. Each choice is the play's own (`hash`), so a replay celebrates the same way.
- **Font** (control under the film; `&font=pixel` in a deep link). Inconsolata by default (owner, 2026-11-26: the rest of the site is Consolas, and Inconsolata was preferred over it): every on-field call, the ticker, banners, toasts and the scorebug, bold and 1.4x (`--fz`); 8-bit restores Press Start 2P.
- **Yardage ticker** (`ticker`). A counter beside the ball carrier, his yards from the line read off his own position. It appears only once a gain passes 5 yards (`TICK_FROM`) and stays up to the whistle, then holds where he went down and fades; a play that never got there shows its yards only at the whistle, losses and sacks included (owner, 2026-11-26). Stages by length, each larger: yellow, amber from 15, red from 30 with a cream outline so a big gain never reads like a loss (pale pink, dark outline, small). Flames, behind it and then in the digits, were tried and dropped (owner, 2026-11-26).
- **FIRST DOWN / fourth down** (`downCalls`, `goesForIt`). FIRST DOWN pops over the man who carries it past the line to gain at that moment; on fourth down 4TH DOWN CONVERSION!. A third down that falls short ends on 4TH DOWN (orange) over the spot of the next snap, at the whistle (owner: the call that fourth down is coming). A fourth-down try that comes up short gets TURNOVER ON DOWNS on the defense's colour (a pre-snap GOING FOR IT banner was tried and dropped).
- **Streak banners** (`findStreaks`, `overlays`). Under the scorebug between plays, when a streak reaches a rung: drive first downs 3/5/7, straight completions 4/6/8, 5+ yard runs 3/4/5, three-and-outs in a row 2/3/4, field goals in a row 3/4/5 (and every second step past the top). Grey, team colour, then gold with a flickering badge. **Milestones** join them (owner, 2026-11-26): a player's game total crossing a mark, always shown: rushing and receiving every 50 yards, passing every 100, touchdowns from the second (run or caught), TD passes from the second (`MILESTONES`). Up to two banners a play, one after the other; in the ANA-TOR film 33 of 143 plays carry one.
- **+FP toasts** (`fpGains`, `overlays`). At the whistle, everyone whose fantasy total moved on the play, top right under the next-snap count: crest (`build.py` embeds the two clubs' crests from `art/crests`), surname, team and position, the points counting up; gold 6+, green, red for a loss. The points are the engine's own: `capture.py` now saves each player's `fantasyPoints` as the 20th number of his stat line; older reels fall back to the box-score rules.
- Next, in order: screen shake and hit-stop on big hits, sacks and picks; a yardage ticker and streak banners; particles and trails. Then celebrations by personality, with the goal-line drop as a real engine event.

## The broadcast on the site (owner, 2026-11-27)
The page the API serves for a live game (`GET /api/games/{id}/watch`, `film_live.watchPage`) runs in broadcast mode (`BROADCAST`; any reel opens that way with `#broadcast` in its link). Viewers never see the word "film": it is a live broadcast.
- The screen alone, as large as the window takes: the window's width, held between 16:9 and 2.2:1 by its height (`fitBroadcast`). No controls, no play list, no notes. Every view is drawn the smooth way (crisp at the next whole scale, then shrunk to the box).
- Sideline to sideline: 480 of the 540 rows (`B_ZOOM`), from the far sideline's men to the near sideline, so the camera never tilts. It moves along the field only to keep what it follows inside a box round the middle (`DZ_X`; the other views' camera has the same box, and `DZ_Y` across).
- The scorebug carries both crests, bigger clock, quarter and down.
- The players' stats are a panel on the screen, in Inconsolata, opened and closed with the STATS button.
- **The fans' feed and their rallies** (owner, 2026-12-02). The site's Watch view keeps the broadcast full size: who is watching, the two cheer buttons and the spectator bar sit in the bar above it, and the Bleachers feed opens like the stats. The site says it can show one (`{type: 'floosball:host', feed: true}`, posted into the frame), a FEED button appears beside STATS, and pressing it tells the site (`{type: 'floosball:feed', open, rect}`: the screen's box in the page and the room the buttons need under it) to lay the feed over the right of the screen where the stats panel goes; one of the two at a time. A rally surge (the game page's "The fans are rallying behind the ..."), passed in as `{type: 'floosball:rally', teamId}` (the reel's `home.id` / `away.id`, `film_live.teamHeader`), gets that club's fans up for about 6 s on the wall clock (`RALLY`, `rallyLevel`, merged with the play's own crowd) and calls it in the banner (waiting out a replay or a streak, up to 12 s). Only the team id is taken from a message; the words are the page's own.
- **Only a club's own fans cheer** (owner, 2026-12-02). The stands are drawn cheering once per club (`art/bgs.py`: `bg{level}h0/h1` the fans in the home colours, `bg{level}a0/a1` those in the visitors'; `gen.fan` by its shirt, `gen.shirt_pick`: about two thirds home colours, a tenth the visitors', the rest white or grey, who stay seated), so a big play or a rally lifts only the cheering club's fans, wherever they sit; there are no visitors' sections. A matchup drawn before this has neither set and is drawn again (`film_live.CHEER_FILES` in `ART_FILES`).
- Breaks in play are called out over the field (`drawBreak`): TIMEOUT (crest, club, timeouts left), END OF Q1/Q3/REGULATION/OVERTIME, HALFTIME, FINAL. The engine marks them (`Game._filmMark`): each rides on the next play's item (`breaks`) and is called in the gap before it, which waits 2.6 s a break longer; live, the game's current break comes with the poll (`break`) and is called while the page waits through it.
- Between plays (owner, 2026-11-27): the offense huddles after every play that keeps the ball (not a score, not a turnover), eight yards behind the next line, and the defense waits on its side of it; at the end of Q1 and Q3 that line is at the other end and they walk there. After a field goal or a try everybody goes to his own sideline. A timeout sends everybody to his sideline; halftime and the final whistle take them off the field past the nearer end (`breakMode`, `postModel`'s second leg). Where the next snap is comes with each play (`film.next`: {los, dir, offense}; live, the game's own guess, `Game._filmNextSnap`), so a touchback gathers at the receiving team's line, not where it was kicked from. The game writes it once the play is fully applied, at the wait after it (`Game._filmSettleNext`): a punt, a pick or a kick is broadcast before the ball changes hands. A quarter whose clock runs out in the next huddle is only known from its break, so the page moves the huddle to the other end then (`breakMode` 'ends'). The gap before the next play is held longer for a break's walk (`BREAK_WALK`).
- A score is called with the score (owner, 2026-11-28): TOUCHDOWN!, FIELD GOAL (once the view cuts back from behind the kicker) and SAFETY share one card, the scoring club's chip with its crest, the scorer, and both clubs' scores, the scorer's number showing the score before and then counting up and popping (`scoreCard`, `scoreLine`).
- The streak banner has a dark border, so a home-colour banner reads over the home end zone (`.banner` drop shadows round the cut `.bi`).
- FIRST DOWN and the first-down point fire only on a play that made one (`playResult` '1st Down'), not whenever the carrier's body crossed the line.
- At the final whistle the winners gather and celebrate where the last play ended and the losers walk slowly toward their sideline (`breakMode` 'final').
- **The live clock, and no cuts** (owner, 2026-11-28: *"the clock also needs to tick down ... instead of having the camera cut away after every play, everything happens live on the field"*; **7 s** from the whistle to the snap, *"so the games dont take a long time"*). Each play carries the clock at its snap, at its end and whether it runs on (`clockSnap`, `clockEnd`, `clockRuns`; `Game._filmTape`, `_filmSettleNext`): the scorebug runs it through the play with the action and, running, down to the next snap over the gap (about 6x real time), stopped, holds it (`clockNow`). The gap is `B_PACE` 7 s, the game's own wait (`film_live.POST_SECONDS`; `timingManager.waitBetweenPlays` waits exactly the film when it is on), so the broadcast and the game stay in step (two plays behind, the page closes up at `B_CATCHUP` 5 s). Between plays nobody cuts: each man of the next play walks into his spot from where the gap left him (`matchCarry`: the same named man, the same slot, then the nearest teammate; `PRE_LEN` 1.6-4 s for the longest walk), and only a walk over `CUT_YDS` (30) cuts, as television would. The field goal keeps its cut to the camera behind the kicker (owner: *"the kicker cut is what would actually happen"*). The broadcast hides the Next snap chip.
- **The gap is real time, with a cut** (owner, 2026-11-28: *"if a team is not actually in hurry up mode, then we show the teams huddling and then cut to when they're lining up again, with the amount of time used for the huddle taken off the clock. so the clock never actually moves faster"*; and *"teams need to be calling timeouts and the clock stopping at the time they call it"*). The game now decides the gap before it waits: any timeout, the huddle or no huddle, the clock at the next snap, written on the play as `gap` (`film_live.gapFor`, `Game._filmGap`; also `gap` on `GET /film` for a page that already has the play) and waited at the snap (`physics_worker.waitHere`, so sync play-calling code can wait on the loop). The page plays it: a huddle's gap (`GAP_SECONDS` 8 s) is the whistle and the walk to the huddle with a running clock running second for second, then a cut (a fade, the camera jumps) to the offense out of the huddle walking up to the line (`cutCarry`, `CUT_UP`, `cutPreLen`), the huddle's time gone from the clock in the cut and the rest running down with the line-up to the snap (`clockNow`, `CLOCK_IN`); no huddle is no cut, the gap is the clock's own run (6-20 s) and there is no replay; a timeout stops the clock at the whistle, is called from the gap (not again off the next play's breaks) and adds `TIMEOUT_SECONDS` 3 s for its card and the walk to the sideline. A gap that arrives late (after a kickoff, whose own wait came first) or a reel without one plays the gap as before. About 35 minutes a game (estimated from two games: 32 before). A kneel's play-clock run-off (~40 s) is the gap's, not the kneel's (`Game._filmSettleClock` before it; owner, 2026-11-29, game 291: the clock dropped in the kneel and then stood still); one that runs the game out shows the clock running until the FINAL card, then 0:00.
- **Second pass on the broadcast** (owner, 2026-11-29): replays run on past the whistle into the page's fall and pile (`film_live.REPLAY_PAST` 1.2 s; a fumble's to its recovery, a sack's a second past the whistle); after the cut both sides are already set, `CUT_SET` 2.2 s before the snap (no walk-on); the gap's camera heads for where the next play's opens (`cutCamX`, `snapCamX`) and the cut keeps it when it is within the hold box; FAIR CATCH is called on the returner (a kick's tape has no events, so the page adds one from the play's text); the bench wears the club's kit for the day (`kitOf`, the Kit Room's home or away) instead of its colours; the broadcast shows 510 of the 540 rows (`B_ZOOM`), more of the stands; each game's stadium is drawn as the game starts (`film_live.drawArt`, two at a time) and a page opened before it was drawn takes it off the poll (`art` on `GET /film`, `lateArt`).
- No trail behind the ball carrier.
- **Slow-motion replays of the big moments** (owner, 2026-11-28: *"a slo mo replay of big plays. Ideally just partial replays of the most important moments"*). Touchdowns, turnovers, runs and catches of 25+ yards, and sacks on third and fourth down (not field goals, which have the kicker's camera). The engine picks the moment off the tape's own events (`film_live.replayFor`): the pick, the strip, the last move or broken tackle that sprang the carrier, else the catch, else the dive over the line, else the burst past the line; 1.0 s before it to 0.8 s after, at 0.35 of real speed. Each item carries it as `replay` {t0, t1, rate, side, why, secs}; `build.py` adds it to a reel too. After the whistle's call-outs (3.1 s in, 4.1 s on a score, after its card) the gap's clock stops, a wipe in the key team's colours with its crest and REPLAY covers the cut, the moment plays at the live view's zoom with a REPLAY tag and a slight wash (no tags, call-outs or banners), a wipe back, and the walk to the line picks up where it stopped (`rpView`, `drawWipe`, `RP_HALF`). The game waits for it (`film_live.filmSeconds` adds `secs`: about 4-6 s, ~10-14 a game, about a minute). A page catching up on a live game skips it.
- The profile helmet's outline over the top and down the back (not the pixel tucked under it) is its stripe, in the stripe's colour (`stripeProfiles`, on the key sheet as it loads); the front and back views keep the stripe down the middle. The outline beside a front or back view's piping is the pants' shadow, so white piping stays one pixel (`pipingEdges`, on the keys; a rule on colours alone also caught the helmet's one-pixel white sides and gave them brown ears).
- Streak banners are in the club's colour at every rung.
- Kits can be set by hand (`kits.json`: {ABBR: {home: {part: colour}, away: {...}}}, parts helmet, stripe, mask, jersey, trim, pants, piping, socks; the page's `kitOf`). `python build.py --kitroom REEL OUT` builds the kit room, the page that shows every club's kits to set them part by part. Its picks are saved in the Kit Room artifact's store and copied into `kits.json` with `python art/kits_from_store.py DIR` (DIR: the store's `kits` collection, a JSON file a club). Every club's whole kit as worn is then resolved by this page's own `kitOf` into `kits_resolved.json` (`node art/resolve_kits.mjs KITROOM_HTML kits_resolved.json`), which the site's pages read through the engine's `team_kits.py` (the player page's jersey: home jersey and trim). Re-run it whenever `kits.json` or a club's colours change.

## The stadium, the plates and the kick (owner, 2026-11-23)

- The kick view's stands have a top. At levels 3-5 the strip's upper deck ran off its top row and the page repeated a band of it for as far as the camera climbed. Now `gen2.kick_crown` draws what stands above the strip: the rest of the upper deck, a back wall at level 3, the club's LED ribbon at 4, a canopy lip at 5, then open sky with no tree line and no lights. It is written as `kicktop3-5.webp` and drawn on the strip's top row, and the sky's top band carries on above it. Levels 0-2 already had sky.
- The ball's shadow falls on the ground only. Past the end line the ground under the ball projects up the screen into the stands and the sky. The kick view's ground ends at the foot of the wall behind the end zone (strip row 193, `KICK_STRIP.ground`) and the overhead's at its far wall (`STANDS_Y1`). Past that there is no shadow, for the ball or its trail.
- The field goal's verdict is words over the posts, not the check and cross (owner, 2026-11-24): *IT'S GOOD!* in white on green, *NO GOOD* or *BLOCKED* in pale red on dark red, shaking for its first half second. Every call-out (the moves, CATCH, SACK and the rest) now pops in past full size, settles, drifts up a few pixels and fades over its last third of a second, with a hard 2 px outline so it reads over turf, crowd or net (`callOut`). The motion comes from the call's age in the film, so a paused frame or a deep link shows the same thing.
- A recovered fumble says whose ball it is (owner, 2026-11-25: hard to tell who recovered fumbles): *DET BALL!* on the recovering club's colour, the scorebug's chip, instead of RECOVERED, when the ball changes hands; when the side that had it (the fumbler's) falls on it, a plain *BUF RECOVERS* in its colour at a call's usual size (owner, the same day). Text on a club's colour (these calls and the scorebug's abbreviations) is white or ink, whichever has the higher WCAG contrast (`inkOn`): it was always ink, unreadable on the dark clubs. A dark club's RECOVERS is white letters outlined in its colour. The man who falls on it is usually an unnamed lineman in a pile. FUMBLE and the fumble's alert end when the ball is recovered, so the two no longer stack; the recovery has no alert of its own.
- Nets behind the posts from level 2 up (levels 0 and 1 are parks). Each is on two poles a yard behind the uprights, 30 ft wide, from 12 ft to 60 ft (`NET`). The kick view draws it, the stadium art draws it from the side (`gen.goal_posts`), and a kick that reaches it stops and drops down its face (`kickAfter`). Made kicks cross the posts at about 45-55 ft since the arc came down (`fieldgoal.FG_ANGLE`, 2026-11-23), so the net catches most of them; the odd high one sails over it as in the NFL.
- The name plate sits at the player's feet, for every named player by default. It is under the carrier's ring, see-through, and shows his surname alone (with Jr. and the like kept; the rating came off on 2026-11-24 to make it less obtrusive, and stays on the old plate over the head). The plates are drawn on the grass under every man, the ball and the effects (`drawPlates`, overhead and kick view), so a player always covers a plate and never the other way (owner, the same day: the page tags over the canvas were still intrusive). Plates that would sit on each other stack down. The old plate over the head is still in the **Names** menu, as a page tag.
- The **Names** menu's default is now *At the snap, then the play* (owner, 2026-11-24). Before the snap, every named player wears a large plate, so you can see who is where. Over the first third of a second the plates shrink, and all fade except those in the play (`plateWeights`, `involved`):
  - the man with the ball;
  - with the ball in the air, the man it is going to (`AIMED`): the receiver named by the tape's catch, drop or break-up, the returner who first has a kick, or else that side's nearest named man to where the ball came down;
  - the other side's named men within 3-5.5 yards of him, fading in and out by distance;
  - the passer until just after his throw, and the kicker or punter until just after his kick.

  After the whistle the last of them stay up 1.5 s. *Every named player* keeps the old always-on plates. Deep link `#play=N&pre=S` shows the walk-up before the snap. Add `&go=1` to any deep link and the film plays on from there instead of holding a still (used to record the clips on the art board, 2026-11-25); `__filmTools.recoloured(team, skin)` returns the player sheet in that kit.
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
