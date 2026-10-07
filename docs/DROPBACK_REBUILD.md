# The dropback, rebuilt (plan, 2026-10-06)

Owner, 2026-10-06: *"fix the plain defects first, then rebuild the dropback as a whole. NFL reference is a check that
we're in the ballpark. the eye test should determine if its right. it needs to look like football, but with reasonable
outcomes."*

The audit (`docs/PASS_PLAY_AUDIT.md`) found the pass play is a stack of rules each fitted against the others. This
rebuilds the passer, the pass blocker and the pass rusher together, on one clock, each from one principle. It is built
behind one flag, `DROPBACK_V2` (off until the owner has watched it), so the old play stays available for comparison in
the Film Room and in every harness.

## How it is judged

1. **The Film Room decides.** Each stage ships to the viewer with the old and new play side by side on the same seeds.
2. **The NFL reference says whether we're in the ballpark** (BDB 2023 tracking, `tools/nfl_reference/`), on the
   dropback's own timeline rather than only its outcomes:
   - the passer's depth over time and when he sets (`bdb_qbdrift.py`);
   - each blocker's depth and his distance to the passer over time (`bdb_protection.py`);
   - when pressure arrives, and whether a blocker is still in reach of the man who brings it (`--response`);
   - how the last yard closes: time from first being in reach to the sack (`lastYardReport`);
   - how a block wears: the chance the rusher gets level in each second of the rep (`survivalReport`);
   - then, last, sacks, pressure, pressure-to-sack, throwaways and scrambles.
3. **No constant is chosen to land a rate.** A number comes from a measured motion (a pace, a depth, a reaction time),
   from physics, or from an attribute. If a behavior looks right and a rate is off, that is a finding to look at, not a
   dial to turn.

## One clock

Everything on a dropback runs off **time since the snap** and the **play's own timing** (when each route breaks). Nothing
is keyed to a derived moment like "since he set" or "engaged for N seconds", which moves every time something upstream
changes. That is the root of the passer chain (the audit's chain 6) and of the stalls the timed drop exposed.

## The passer: drop with the play, read as you drop, throw on time or answer the pressure you feel

- **The drop is timed to the play** (the measured paces already built as `QB_DROP_TIMED`): the same time from the gun as
  from under centre, at the NFL's speed of retreat. His eyes are on his first read from the snap.
- **The reads run on the routes**, not on his set: read *i* comes when receiver *i* has shown his route and the read
  before it has had its time (`readSecondsFor`). He can throw once his feet are under him at the top of the drop, which
  replaces "one read after the set" and `READ_WAITS_FOR_BREAK`.
- **One sense of pressure, two moments in it.** One felt time-to-pressure, read through his vision from his own picture
  and held for his reaction time (`Passer.felt`), replaces `POCKET_FEEL_SECONDS`, `PASSER_PANIC_SECONDS` and
  `POCKET_PANIC_SECONDS`. *He feels it* below one bar his poise moves (`Passer.bar`, at the feel level the reference
  showed was football's response): he gives that man one step and keeps working the read. *The pocket has run out* when
  the man will be on him before he could look again and get a throw off -- his own reaction plus the throwing motion
  (`Passer.outOfTime`), nothing fitted. Only then does he answer, in this order: the best man he has seen if he is open
  enough, the escape if there is ground, the ball away once he has had a look, or standing in (`_answerTheRush`).
  ⚠️ The first version answered the moment he felt it, 1.6 s out: 45% of dropbacks became scrambles.
- **He escapes into ground that is there, not on agility alone** (`Passer._groundToEscape` against the tuck's own bar).
  Before: 46-48% of elite-presence dropbacks scrambled, because the escape was his agility against a constant.
- **A pocket move is one step, once per man** (one body, not a 1.5-yard slide). Repeated steps from the same man carried
  him 2.5 yards sideways after his set under pressure, against the NFL's 0.4.
- **A throwaway needs a look first**: no throwaway before his first read has been answered (replaces
  `PASSER_AWAY_MIN_HELD`).

## The blocker: keep your body on your man's line to the passer, as far from the passer as the pocket allows

- **His man comes from the call** (`passProtection`, kept), and a man who drops out releases him to help (kept).
- **Before contact** he goes to the point on his man's path to the passer where he can be standing when the man gets
  there, no closer to the passer than the pocket's ring, measured around where the passer *will be* when the man
  arrives. One rule for the tackle on a wide end and the guard on a 3-technique. It replaces the ring point, the vertical
  set, set-on-his-path, `EDGE_SET_ON_HIS_LINE` with its `across` and `lead` patches, and the race's edge-only fallback.
- **In contact** he stays on his man's line to the passer and presses into him. He gives ground when he is pushed (the
  contact law) and as the passer moves, keeping the ring. He does not freeze where he met the man. This replaces the
  anchor, the tug-of-war recovery and the ring retreat, and it is the same rule for linemen, backs and tight ends
  (`ProtectPocket`'s separate engaged branch goes).
- **Help** on a double team is unchanged.

## The rusher: get to the passer, through the man or past him

- **He rushes his lane to the passer** (kept) and the contact law is the push (kept).
- **A move wins position, not a release.** A won move takes the blocker's hands off him for a beat (kept), and his legs
  take him across the man's face. Whether he is free is then a fact about where he is.
- **One definition of "past"**: level with his blocker or beyond him on the blocker's line to the passer. Past, the
  blocker's push no longer stands between him and the passer, and the blocker works back. This replaces
  `_shoulderPast`, the tug-of-war recovery's 0.7-yard test, `_freedByTheBlock`'s 0.35-yard test, and the separate
  `_handFree` grip roll.
- **A block wears.** In the NFL the chance a rusher gets level rises with every second of the rep (edge 19 / 21 / 32 / 36%,
  inside 12 / 17 / 25 / 32% in seconds one to four). The sim's spikes and then falls. The mechanism comes first (what
  tires, what gets learned in a rep), then the reference shows whether it lands in the ballpark.
- **Hands up costs him the rush**: wanting `hands` stops him pressing toward the passer, as its own docstring says it
  should.

## What is kept as it is

The protection call, the line split and stagger, the front's alignment, the 4.5-yard ring as a dimension, contact
forming at contact, the contact law (rigid normal, one arrival impulse, friction, footing, one-way drive), bodies, the
double team, physical sacks and the strip, the throwing motion, the timed release, and the scramble once he is out.

## Stage 1, the passer: built (2026-10-06), under `DROPBACK_V2`

Measured on the same 3,000 dropbacks as the defect-fix baseline (`tools/pass_quick.py 3000 777`):

| | before | V2 passer | NFL |
|---|---|---|---|
| sack % | 6.00 | 7.60 | 7.0 |
| pressure % | 29.1 | 29.5 | 35.0 |
| pressure to sack % | 20.6 | 25.8 | 20.0 |
| completion % | 69.1 | 64.0 | 65.0 |
| INT % of attempts | 2.55 | 3.13 | 2.3 |
| sacks by QB presence, poor / mid / elite | 6.0 / 4.8 / 9.1 | 8.5 / 8.0 / 5.4 | |
| dropbacks that scramble (600, `v2diag`) | ~22 | 6.8 | 11.2 (BDB `dropBackType`) |

The passer against the reference (`bdb_qbdrift.py`, gun): depth 6.0 / 6.8 / 7.5 yards at 1.0 / 1.5 / 2.0 s (NFL 5.5 /
6.6 / 7.6); after his set he moves 0.2 yards sideways when clean and 0.4 under pressure (NFL 0.2 and 0.4).

**He drops facing the field** (owner, Film Room: *"the QB faces backward as it drops back"*). His hips followed his
feet, so the timed drop walked him away facing his own goal line. BDB 2023 orientation (`o`): no NFL passer faces his own
end at any moment of the drop; going backward his body is ~150 degrees off his travel, and he opens to his right as the
drop finishes (gun 7 / 27 / ~60 degrees off downfield at 0.2 / 1.0 / 1.4-1.8 s, under centre ~70 by 1.4 s). Now
(`Passer._dropHips`, `DROP_STANCE_DEG` 65, the measured stance at the top): never facing his own end, 161 degrees off his
travel going back, 3 / 22 / 30 / 43 degrees at 0.2 / 0.8 / 1.0 / 1.8 s.

Open, seen in the measurement:
- **The quick game is early**: 24% of throws leave before 1.5 s, against under 1% in the NFL. The release is timed to the
  route's break, so this is the routes' timing, not the drop.
- **Throwaways and tucked runs are rare** (0.3% each of dropbacks): a passer out of time almost always has ground to
  escape into, and once out he throws on the run or is caught.
- **Pressure to sack is high (25.8%)**: the blockers and rushers are still the old ones, which is stages 2 and 3.

Film Room: `https://claude.ai/artifact/5u7azJ1uwE9tvT9RBsDPpM`, fifteen seeds taped both ways (`tools/viewer/export.py`
kinds ending `-v2`).

## Stage 2, the blocker: deferred by the eye test (2026-10-06)

Owner, watching stage 1: *"I'm not seeing anything especially egregious with the pass protection. the blockers battle
the rushers and it generally looks correct."* The Film Room is the judge, so the blocker's placement is not rebuilt for
its own sake: the audit's case against it (nine rules saying one thing) is a cleanup, and stays on the list as one. Work
moves to what is still measurably off at the end of the rush -- the last yard and pressure to sack -- which is the
rusher's side (stage 3).

### Stage 2 after all: the edge and the pocket (owner, 2026-10-06)

Owner, watching 1018 and 2005: the edge sacks look right -- *"they fight through the blocker, who seems to stay mostly
engaged"* -- and: *"typically blockers on the end let the edge rushers get deep before actually engaging in a block.
they're forming the pocket ... the objective is to keep them out of the pocket not necessarily just behind the LOS. also
pressure comes from the pocket closing"*. Measured first (`sim_protection.py`, `bdb_protection.py 8`):
- **The wide end lined up 1.4 yards outside his tackle** (the H-back's shoulder) against the NFL's 2.2 (p25 1.7, p75 2.8).
  Now `EDGE_ALIGN_OUTSIDE_TACKLE` 2.2 for the D gap, under `DROPBACK_V2`.
- **The tackle stopped kicking back once he had his man** (2.1 -> 2.6 yards deep between 1.0 and 1.5 s, NFL 2.4 ->
  3.7), and the end ran past his depth. The anchor aims into where the man is, so he held where he met him.
- **One rule now, under `DROPBACK_V2`: an engaged lineman's spot is on the pocket's ring, on his man's line to the
  passer.** A man still outside comes to him there; one inside is driven back out. "A body from his man, toward the
  passer" was tried first and left the interior at the line (an interior man in a stalemate never comes on). The ring is
  where NFL linemen block: 4.1-4.7 yards from the passer the whole dropback.

Measured (800 dropbacks, `sim_protection.py`): tackle depth 1.4 / 2.2 / 3.1 / 4.7 / 5.8 / 6.9 yards at 0.5-3.0 s (NFL
1.5 / 2.4 / 3.7 / 4.9 / 5.9 / 6.6); guard and centre 3.9 / 4.3 at 3.0 s (NFL 4.7 / 4.1); every lineman 4.5-4.9 yards
from the passer. 3,000 dropbacks (`pass_quick`): sacks 7.6 -> 6.3% (NFL 7.0), pressure 29.5 -> 23.3% (35.0),
pressure to sack 25.8 -> 27.0% (20.0), completion 64.0 -> 63.2% (65.0).

Open, on the rusher's side, shown to the owner before anything changes:
- **The end gets off faster than the NFL's**: 1.1 yards upfield by 0.5 s (NFL 0.5), 1.9 by 1.0 s (NFL 1.0), so he still
  reaches the tackle at once (first contact 0.3 s, NFL 1.2). The line goes on the snap by the owner's ruling of
  2026-09-19; the reference says an edge rusher's first half second is slow.
- **The end does not bend**: his width outside the tackle stays ~1 yard and he runs on past the passer's depth (6.8 ->
  8.0 yards at 2.5-3.0 s), where the NFL end comes inside to zero width and stops ~6 deep with the tackle riding him.
- **No bull rush**: pressure from a rusher still in front of his blocker is 17% (NFL 37%).
- **The last yard is still free**: 60-78% of pressured rushers are within reach of the passer 0.3-1.0 s after pressure
  (NFL 27-33%).

### How each role starts a play (owner, 2026-10-06)

Owner: *"lets not be beholden to old rules ... I was mostly guessing at behaviors. nothing is sacred"*; *"I'd assume the
offense knows the snap count and would react quicker than the defense. besides that, yes we need role based acceleration
ramps ... even the various routes would require different acceleration ramps"*.

**The snap.** The recorded snap event runs ~0.1-0.15 s ahead of the ball (BDB 2023 week 1: the ball has moved a median
0.21 yd 0.1 s after it, 1.17 yd at 0.2 s), so every start is timed from the BALL MOVING (`tools/nfl_reference/bdb_start.py`).

**Who goes first.** First move (0.25 yd), median from the ball moving: defensive linemen 0.30 s, offensive line in pass
sets 0.40, safeties 0.40, receivers 0.50, tight ends 0.50, corners 0.60, backs on routes 0.60. On a pass the line does
NOT beat the rush off the ball -- the blockers kick back while the rushers key the ball; receivers do get off a touch
before their corners. (Runs are not in this data; measure from BDB 2019/2022 when the run game's turn comes.)

**The ramps** (median speed, yd/s, at 0.2 / 0.5 / 1.0 / 1.5 s): line 0.6 / 1.3 / 2.1 / 2.4; inside rush 0.9 / 2.0 / 3.0 /
2.9; edge rush 1.1 / 2.5 / 4.2 / 4.3; receivers by route (2021 labels) go/post/corner 0.1-0.2 / 1.2-1.5 / 4.0-4.5 /
5.8-6.3, slant/hitch/flat 0.1-0.2 / 1.1 / 3.3-3.8 / 4.8-5.3, screen 0.1 / 0.6 / 1.7 / 1.9; backs on routes 0.1 / 0.8-1.2 /
2.6-3.6 / 3.6-5.1. The sim launched everybody off one curve anchored to a back sprinting to the mesh: a receiver at 1.6 yd/s
0.2 s in (NFL 0.4), 3.1 yards upfield at 1.0 s (NFL 1.6).

**Built, under `DROPBACK_V2`, passing plays only** (`START_PROFILES`, `ROUTE_START`, `FieldState._startCap`): each role's
measured curve caps his speed while he is FREE -- a lineman or a rusher until he engages (a down lineman from the snap,
before his job reads as a rush), a receiver until his route breaks, nobody once the ball is out or past 1.5 s -- scaled by
his speed against the league's, and read for the end of the step he is taking. ⚠️ A median speed is what men did, not
what they could do (an inside rusher levels off at 3 yd/s because he has hit a blocker), hence the release on contact.

Measured (`bdb_getoff.py sim`, `bdb_qbdrift.py sim`, `sim_protection.py`): inside rushers 0.36 / 0.59 / 1.12 / 1.71 yards
upfield at 0.4 / 0.5 / 0.8 / 1.0 s (NFL 0.32 / 0.49 / 1.15 / 1.68); receivers 0.08 / 0.19 / 0.64 / 1.39 (NFL 0.14 / 0.26 /
0.91 / 1.58), first move 0.56 s (0.5); throws before 1.5 s 24% -> 8% (NFL under 1%), median throw 2.6 s; edge first
contact 0.3 -> 0.8 s (NFL 1.2), edge gets past his tackle 57% at 1.4 s -> 33% at 2.1 s (NFL 30% at 2.2). 3,000 dropbacks:
sacks 6.3 -> 4.6% (NFL 7.0), pressure 23 -> 18% (35), completion 64.5% (65).

⚠️ **What it exposed: an engaged pair locks up.** Meeting at sprint speed, the old start's momentum carried the pair back;
meeting at the NFL's speed, the edge rusher stops making ground once engaged (1.6 / 2.6 / 3.7 yards deep at 1.5 / 2.0 / 2.5 s,
NFL 2.8 / 4.5 / 5.6) and the tackle stalls with him (2.4 deep at 1.5 s, NFL 3.7). In the NFL the edge rusher's speed does not
drop at contact (4.2 yd/s at 1.0 s, 4.4 at 1.2). Next: `inContact` / `contactReport` in `protection_report.py`, how a pair
moves while the block is on, both sides.

### While the block is on (2026-10-06)

`protection_report.inContact` / `contactReport`: from first contact until the rusher is level, how the pair moves, split
by where the rusher lined up and who blocks him. NFL (BDB 2023, yd/s at contact -> +1.0 s): a tackle on a rusher 1+ yd
outside him gives ground 1.3 -> 1.8 (his own speed 2.7 -> 2.9) while the rusher comes 3.2 -> 1.8 (speed 4.3 -> 2.8) and
closes into his body (1.4 -> 0.8 yd apart); a back or tight end gives 0.4 -> 1.4 while the rusher comes 2.5 -> 1.4 (speed
3.4 -> 2.6); inside, the blocker gives 0.9 -> 1.6 and the rusher comes ~2.0. In the NFL only 12% of edge blocks are on a
rusher within a yard of his tackle, and backs or tight ends take 11% of the wide ones.

Found in the sim, in order:
- **Backs and tight ends took the wide end twice as often as the tackles did** (720 blocks against 401; NFL 1,556
  against 13,005) **and stepped up into him** (-2.2 yd/s, the rusher pinned at 1.4 yd/s) -- `ProtectPocket` aimed at the
  man's projected spot, the audit's defect. Now the line's ring rule under `DROPBACK_V2`.
- **Neither rule for an engaged blocker is right.** "Drive into him" (the anchor) stalls the pair where it meets; "his
  spot is on the ring" sends his legs AWAY from his man whenever the ring is behind him, and `CONTACT_ONE_WAY` counts only
  a push into the other man, so he resists with nothing but his weight: a back gave ground at 2-2.7 yd/s while the rusher
  came through at 4.5-5.8. The NFL is between: he pushes into the rusher while his feet keep giving ground, and the pair
  settles to one speed (~1.8-2.0 yd/s) within a second.
- **Built, not sufficient: an engaged pass blocker's own speed held to his role's measured pace** (`ENGAGED_PROFILES`):
  the rusher still runs through backs (4.1-4.7 yd/s). It stays as the measured footwork pace; the missing piece is the
  resistance.

Pass harness at this point (800, `sim_protection.py`): sacks 8%, pressure 24% (NFL 32% by this tool's definition).

**Backpedal footing, built (owner, 2026-10-06: *"yes build the backpedal footing change"*; `BACKPEDAL_FOOTING`, under
`DROPBACK_V2`).** An engaged pass blocker's hands press where his hips face, not only where his legs aim
(`pressIntent`), and backpedaling by his own choice costs him that press in proportion to his backward speed, to nothing
at his top backpedal speed (`pressFooting`, `FACING_BACKWARD`); carried back against his will he keeps the braking
footing. Measured (800, `--response`): blocks on backs and tight ends last longer (680 still on at +0.6 s, was 568) but
the wide rusher still slides past at 4.3-4.6 yd/s (NFL 3.4 -> 2.7); inside pairs now move LESS (blocker 1.1 yd/s, rusher
1.3, NFL 2.1 and 2.5), because the inside blocker's hands now push harder. It does not produce the NFL's shared speed.
3,000 dropbacks: pressure 24 -> 31% (NFL 35), sacks 8 -> 9.7% (7.0), pressure to sack 31% (20), completion 62% (65),
sacks by QB presence flat (9.4 / 9.7 / 10.3%).

Also seen: **backs and tight ends block 76% of the wide rushers** (721 against the tackles' 229; NFL 11%). Worth checking
whether the eleventh man -- the nameless blocker, always in protection and set inline -- is handed the widest rusher by
the call (`INLINE_PROTECTORS_IN_CALL`) far more often than an NFL protection keeps a sixth man in.

### "It all looks very slow" (owner, 2026-10-06)

Owner, watching the median curves and backpedal footing: *"just visually it all looks very slow now. so it may be closer
to NFL benchmarks but doesnt look right here"*. The cause: the curves were MEDIANS used as CAPS. A cap is what a man can
do; a median is what the typical man did; so every player on the field moved at or under the typical pace at every
instant, in lockstep, and nobody had the burst the faster half of the league shows. Now every start and engaged-pace cap is
the role's **90th percentile** from the same tracking (`bdb_start.py`, `contactReport` print both) -- e.g. a receiver 3.2
yd/s at 0.5 s (median 1.75), an edge rusher 3.7 (2.5), an engaged tackle 3.5-3.8 (2.7-3.0) -- and whether he reaches it is
his own physics. Backpedal footing is OFF (`BACKPEDAL_FOOTING`): it slowed the inside pairs and did not stop wide rushers
sliding past backs. Each piece now has its own switch: `ROLE_START_CURVES`, `ENGAGED_PACE`, `BACKPEDAL_FOOTING`.
3,000 dropbacks: sacks 8.3% (NFL 7.0), pressure 33.2% (35), pressure to sack 24.9% (20), completion 63.4% (65), sacks by
pass rush 6.4 / 9.0 / 9.4%.

### No holding from behind (owner, 2026-10-06, Film Room 2013)

Owner: *"the TE and HB seem to be literally holding back the rushers that have beaten them. they are directly behind them
but still restricting them from getting to the QB. this would be a holding penalty in real football"*. An engaged pair
was held together whoever was in front (the hold, the grip and the push all kept acting). Now under `DROPBACK_V2` a pass
blocker half a yard or more behind his man on the man's line to the passer -- the reference's own `_where` -- has no block
left (`FieldState._releaseFromBehind`, run before contacts and before the hold). In the NFL such a rusher keeps closing at
~2.9 yd/s.

⚠️ **IT WAS HOLDING UP THE SACK RATE.** Released, sacks went 8.3% -> 22.8% and pressure to sack 25% -> 59%. Traced over 76
sacks by a rusher free of his blocker (`scratchpad sack_story.py`): free a median 1.5 s before the sack, the passer still
DROPPING on 62% of them (he could answer the rush only from the top of a timed drop), and 13 of 76 had answered a read.
Two passer fixes, both what NFL passers do:
- **He cuts his drop short when the rush comes early**: feeling it before his set, he plants where he is (`Passer.target`).
  Sacks halved; 36 of the next 40 sacked passers had answered a read, the rusher still free 1.25 s before the sack.
- **Standing in is forcing it, not waiting** (`_answerTheRush`): out of time with nobody open, the reckless passer gets it
  out to the best man he has seen, the disciplined one throws it away; only with nobody seen at all does he take the hit.

3,000 dropbacks: sacks 8.9% (NFL 7.0), pressure 23.9% (35), pressure to sack 37.4% (20), completion 59.1% (65), INT 4.65%
of attempts (2.3) -- forced throws replacing sacks; sacks by QB presence 11.0 / 8.4 / 7.4% (the best passers sacked least
again), by pass rush flat (9.6 / 8.5 / 8.7).

### The line takes the front first (owner, 2026-10-06, Film Room 2008)

Owner: *"part of the problem has to be the edge rushers being mostly untouched on a lot of plays. nobody on the line even
attempts to block them until they're already in the backfield"*. Traced on 2008 (max protection: tight end and H-back
inline, back in): the call gave BOTH ends to the tight end and H-back and both tackles had nobody, because the inline
protectors were in the one pairing (`INLINE_PROTECTORS_IN_CALL`, 2026-09-29) and, with the ends now 2.2 outside the
tackles, always the closest. They engaged at 0.5 s and lost at ~1.25 s with the ends 3.5 deep. That rule was written when a
tackle could not reach a wide end in time; with the measured starts he can, and in the NFL the tackle has the wide rusher
89% of the time. Under `DROPBACK_V2` the five linemen pair with the front first; inline extra protectors take only what the
line leaves (`_protectionCallFor`). On 2008 the tackles now kick back and meet the ends at ~1.5 s.

3,000 dropbacks: sacks 4.5% (NFL 7.0), pressure 20.7% (35), pressure to sack 21.5% (20), completion 58.2% (65), INT 4.7%
(2.3); sacks by pass rush 3.7 / 4.4 / 5.3%.

### Why completions fell (owner, 2026-10-06: *"why are completions so low again when pressure and sacks dropped?"*)

Split by throw (`scratchpad comp_diag.py`, 800 dropbacks): **40% of all throws were forced** -- complete 41%, intercepted
9.6%, openness 13 -- against 71% and 2.4% for the rest. My own unification in stage 1: the read loop forces the read
whenever the passer is "pressured", and under `DROPBACK_V2` that meant the EARLY bar (he feels a man coming, ~1.6 s out --
the moment to step and keep reading). Now a read is forced only once the pocket has run out (`Passer.ranOut`, the
`outOfTime` moment). Same plays: completion 59.2 -> 64.0% (NFL 65), INT 5.3 -> 3.3%, forced throws 40 -> 25% of throws.
⚠️ **But sacks 3.9 -> 16.1%**: the early forced throws were hiding that the passer's real answer comes too late. Likely
cause, not yet checked: he re-reads his pressure once per reaction (`felt` is held for his reaction window), so he can
notice the pocket has run out up to a reaction late, and `outOfTime` (reaction + throwing motion) has no allowance for it.

### The passer's answer to the rush (owner, 2026-10-06: *"yes take those two next"*)

Traced over sacked dropbacks (`scratchpad late_answer.py`), three things, each fixed under `DROPBACK_V2`:
- **A man already at him read as no threat.** 31 of 84 sacks: the passer never registered the pocket had run out, the
  sacker in his view for a median 3.1 s and closing at 0.0 yd/s -- time-to-arrival ignores a man not closing. Now a rusher
  within arm's reach is time 0 (`_pocketClosest`). ⚠️ The "blind side" explanation offered first was wrong: his picture
  already includes anyone within `SIGHT_NEAR` (`canSee`).
- **He registered it too late.** With that fixed he noticed with the man already in reach (true time 0.00 at the median,
  0.38 s left). A FREE rusher -- not engaged and no blocker between him and the passer, the reference's `_where` -- now
  reads as how soon he COULD be on him: the gap to his reach, covered from his speed at his own acceleration
  (`_blockerBetween`, `pic_rating`). A man a blocker has keeps his real closing rate. Without the "between" test every
  rusher is free at the snap (throwaways 19%).
- **Running was his first answer.** 33 of 53 sacks he saw coming were escapes that were caught (NFL pressured dropbacks:
  throw 72%, scramble 9%). A passer who has had a look now gets rid of it; he runs first only if he backs himself to (the old
  agility-and-nerve test) and there is ground; one who has not had a look runs if there is ground.

3,000 dropbacks: sacks 9.4% (NFL 7.0), pressure 36.2% (35), pressure to sack 26% (20), completion 65.1% (65), INT 3.7% (2.3).
Open: throwaways ~11.5% of dropbacks (NFL ~3-4%), and the best-presence passers are sacked MORE (12.3% against 8.9%) --
the agile escape-first passers being caught, the same inversion the old escape test had.

### Throwaways and the elite-passer inversion (owner, 2026-10-06: *"fix the throwaways and the elite QB sack inversion"*)

Diagnosed first (`scratchpad away_and_presence.py`, 1,200 dropbacks):
- **113 of 123 throwaways came after ONE read**: out of time, the one man he had looked at covered, and the disciplined
  passer gave up the down without looking at his outlet. Now, out of time with nobody open, he glances at every receiver
  he can see (`canSee`) and throws to one who is open enough; only then does the reckless one force it and the disciplined
  one throw it away (`_answerTheRush`). Throwaways 10.2 -> 3.1% of dropbacks.
- **The inversion was all scrambles**: in-pocket sacks flat by presence (3.1 / 2.4 / 2.8%), sacks after a scramble 4.3 /
  7.8 / 11.3%. NFL scrambles (BDB 2023, 744 `dropBackType` SCRAMBLE): run 39%, complete 22%, incomplete 31%, sack 6.5%,
  INT 2%; the sim's ended in a sack 36-61% of the time and tucked runs were 0.3% of dropbacks. ⚠️ Tried first and
  reverted: letting a runner leave when he first FEELS the pocket closing -- elite passers scrambled 55% and were sacked
  after a scramble 20.5%; leaving earlier does not save him, the scramble itself fails. The fix is on the move: a
  scrambler out of time decides on his REACTION, not once a read's length (~0.75 s, which let a chaser catch him between
  decisions), in order -- an open man, a run into ground in front of him inside the tackles or out (`SCRAMBLE_DAYLIGHT_MIN`),
  the ball away, and only then the sack (`_runDownDecision`). Sacks after a scramble 1.3 / 1.4 / 0.8% by presence.

3,000 dropbacks: sacks 5.2% (NFL 7.0), pressure 28.9% (35), pressure to sack 17.9% (20), completion 62.7% (65), INT 4.2%
(2.3); sacks by QB presence 5.8 / 5.0 / 4.6% (the best passers sacked least); throwaways ~5-6% (NFL ~3-4); scrambles 9.5%
of dropbacks (NFL 11.2). Open: interceptions high; tucked runs 0.8% of dropbacks (NFL ~4%, 39% of scrambles).

### The switch (owner, 2026-10-06: *"ok it seems like our numbers are decent. not quite NFL numbers but reasonable"*, *"yes lets make the switch"*)

`DROPBACK_V2` is now ON by default; `FLOOS_DROPBACK_V2=0` (or `light_game.py --set DROPBACK_V2=0`) is the old dropback,
kept as the control. 30 light games each way, same seeds (`light_game.py --games 30`): sacks 6.1 -> 4.0% (NFL 7.0),
completion 69.8 -> 62.1% (65), INT 2.6 -> 3.5% (2.3), yards per attempt 7.9 -> 6.6 (7.1); no crashes.

Tests, flag off against flag on: `test_pocket` 6 -> 5 failures (one more passes); `test_scramble` 1 and `test_field_state`
5 fail either way (pre-existing). NEW with the flag on: `test_physical_sacks` (3 pocket-move tests drive the move by
stubbing the old time-to-pressure, `pocketThreat`, which the new passer's sense never reads, and expect a step over a yard
where the new one is a body) and `test_passer` (calls the old `desire` thresholds directly with no picture, so it crashes
in the new sense). Both test the OLD passer; not rewritten yet -- owner's call whether to pin them to the control or
replace them with tests of the new passer.

### Interceptions and scrambles (owner, 2026-10-06: *"ok lets look at interceptions and scrambles"*)

`scratchpad int_scr_diag.py`, 1,500 dropbacks: interceptions 4.6% of throws -- chosen throws (72%) picked 3.4%, the
picked ones thrown at openness 18 against 50 for all chosen throws (he saw a covered man as open); forced throws (22%)
picked 8.6%; on the run 4.6%. Scrambles never reached the outside: 0% of scramblers were outside the tackles when they
decided, 6.5-7 yards deep with 4-5 yards of room, because he escapes BECAUSE he is out of time and the run-down decision
fired one reaction later, from where he started. Making the whole decision wait let the chaser catch him (36% of scrambles
sacked). Now an open man or room to run is taken at once and giving up the down waits until he has run two reactions
(`_runDownDecision(mayGiveUp=)`): interceptions 3.6% of throws (chosen 2.9, forced 6.0); scrambles end run 16% (NFL 39),
complete 37% (22), incomplete 23% (31), sack 21% (6.5). ⚠️ Still almost none get outside the tackles: he leaves only once
the pocket has run out, with the chaser ~0.6 s away.

**When an NFL passer leaves the pocket** (`tools/nfl_reference/bdb_escape.py`, 723 scramble dropbacks): a median 2.5 s
after the snap, the nearest rusher 3.2 yards away and 2.5 s from him at the rate he is closing (p25 1.4, p75 3.8 s), still
inside the tackles ~6.8 deep -- when he FEELS it, not when it is on him. Built as `EARLY_ESCAPE` (a passer who backs
himself, after a look, with ground) and measured both ways: on, 19.7% of dropbacks scrambled (NFL 11.2), 17% of them
sacked, elite passers sacked 10.1% against poor 3.8%; off, 12.2%, 13%, 6.8 against 4.9. **OFF.** Found on the way and
fixed: the release from behind swung with a scrambling passer -- "behind" is read along the rusher's line to him, so
running sideways released every block at once (the nearest free defender 8.7 -> 3.5 yards in 0.3 s); it now applies only
while he is in the pocket, and the line keeps its blocks through a scramble (nearest free defender 10-11 yards at +0.3-0.6 s).
Scrambles now end run 17% (NFL 39), sack 13% (6.5). Interceptions 4.3% of throws on this sample (chosen 2.6, forced 8.5,
on the run 7.3). The scrambler leaves from a standstill: 1.4 yd/s as he breaks, 5.7 at +1.0 s.

**Interceptions at the catch point** (`tools/nfl_reference/bdb_window.py`, NFL 2021 tracking, 2018 season, 14,993 throws).
At the ball's arrival: the target (the offensive player nearest the ball), his separation from the nearest defender, and
the ball's offset from him. ⚠️ Distances TO THE BALL are not comparable -- NFL tracking is the shoulder pads and the ball
is caught in the hands, so an NFL completion reads 0.99 yards from the ball against the sim's 0.26. Separation (body to
body) and the DIRECTION of an offset are. The sim throws into tight windows as often as the NFL (separation under 1 yard:
15.2% of throws against 15.6%) and the wider bands match, but picks them 10.7% against 4.7%. Two causes, both fixed:
- **Whoever stood nearer the ball owned it.** A defender 0.1 yard closer picked or broke it up and the receiver never had
  a hand on it; on throws the defender reaches first by under 0.3 yard the NFL picks 4.5% and the receiver catches 26.6%,
  the sim picked 17.2% and caught none. A catch takes time to bring under control (`CATCH_SECURE_SECONDS` 0.15), and a man
  whose hands arrive inside it -- closing at his own speed, never slower than a reaching hand (`HAND_SPEED` 4.5 yd/s) --
  has hold of it too: each secures it or not, and both coming down with it is the offense's (`CATCH_POINT_CONTEST`,
  `FLOOS_CATCH_CONTEST`). Scored on identical arrivals: near ties now catch 36-39% and pick 15-16% (was 22-29%).
- **Nothing put the ball where only his man could get it.** In windows under 2 yards the NFL ball arrives on the
  receiver's side AWAY from his nearest defender 63% of the time (75% of completions); the sim's arrived there 33% (22%
  under a yard). The aim is now moved to the receiver's far hand (body + arms) away from any defender who can reach the
  spot before the ball does, reacting to the throw and then running (`PLACE_AWAY`, `FLOOS_PLACE_AWAY`) -- a straight
  projection of each defender found nobody there, because the window closes in the air. ⚠️ It fires on 83% of the throws
  that are still picked and moves the arrival only to 37% away: the defender runs to the new spot, and the sim's receiver
  catches on his body (median 0.26 yards from the ball) instead of putting it between the defender and the ball.
Paired (`realroster_check.run` now seeds each play on its own -- one stream through every play made any change that took
an extra draw a different sample), 3,000 dropbacks: interceptions 3.98% -> 3.52% (contest) -> **3.26%** (both) of throws,
completions 63.2 -> 65.2 -> 64.3%, sacks unchanged at 6.27%. ⚠️ Sim interceptions are led AHEAD of the receiver 70% of the
time (NFL 47%): a defender sitting in his path, which is what a receiver shielding the ball would answer.

**The receiver shields the ball** (`RECEIVER_SHIELD`, `FLOOS_SHIELD`). When a defender can get to the ball, the receiver
runs through the catch on a line beside it, so it comes into the hand away from him -- as far from his center as he
catches without stretching (`CATCH_EASY_SHARE` of his envelope, ~0.6 yd) -- and the line moves ACROSS his run, never along
it (owner: *"receivers wont run through the catch?"* -- an offset along the run would put the ball behind him against a
man undercutting it). A man sitting on a hitch or a curl turns his body to the defender wherever he is. At the arrival a
defender's reach goes round the receiver's body, tangent to tangent (`_reachAroundBody`). Paired, 3,000 dropbacks:
interceptions 3.26 -> 3.30% of throws, completion 64.3 -> 64.1% -- **no change in outcomes**. The geometry moved toward the
NFL: completions in windows under 2 yards arrive on the away side 59% (was 50%, NFL 75%), under a yard 31% (23%, NFL 60%).
⚠️ The interceptions did not move because they are not shielding plays: 77% are led AHEAD of the receiver (NFL 47%) into a
defender sitting in his path, a man he cannot put his body between, since the ball reaches the defender first.

**The passer's read of zone and deep defenders** (`READ_DEFENDER_HEADING`, `FLOOS_READ_HEADING`). Interceptions by the
NFL's own pressure charting (`tools/nfl_reference/bdb_pressure_int.py`, BDB 2023): clean throws picked 2.2%, pressured
3.1%, on a scramble 3.0%; the sim 3.4 / 3.8 / 1.7%. The picks are made by defenders SQUARE to the throw (median 0.99) a
third of a yard from the ball -- zone and deep defenders in the lane. Against where the defender nearest the ball really
got to, the passer's projection at the release was right for man coverage (+0.10 yd) and short for zone (-0.45) and deep
help (-1.15): only man coverage followed where the defender was going (`_manGoal`); everyone else ran on in a straight
line for his reaction. Now the projection heads him at the point his job is taking him (`heldTarget`) for his reaction,
then at the catch: zone -0.28, deep -0.34. Paired, 3,000 dropbacks: interceptions 3.30 -> 3.28%, completion 64.1 -> 65.0%,
sacks 6.27 -> 6.50% (within the noise; the read changes when he throws). ⚠️ It does not move the picks because the picked
throws were already read with that defender 1.1 yards off the catch: he saw him and threw. By kind of throw, CHOSEN throws
are picked 2.3% (NFL clean 2.2%) and FORCED throws -- out of time or out of reads, to the best look -- 6.7% on 24% of
throws (read p50 21, 6 on the picked ones). Forced throws at the NFL's pressured rate would put the total at ~2.4%.

**A forced throw has to beat throwing it away** (`FORCED_THROW_BY_VALUE`, built, **OFF**). Forced throws -- out of time
or out of reads, to the best look -- must pass `_worthThrowing` (expected points off the NFL table, a pick priced by his
discipline) or he throws it away. Paired, 3,000 dropbacks: throwaways 3.9 -> 6.5% of dropbacks, interceptions 2.9% of
dropbacks either way. On the forced throws, by how they ended: picked -- his projection 6, what he saw 18, value +1.56;
caught -- 16, 18, +0.50; the ones the gate turned away were caught 78% and never picked. The gate prices what he SEES,
and the read error (`READ_BLINDNESS` 45 at vision 60, ~22 at 80, one gaussian on the window) is the same for every
defender: 91% of the men who made a pick were in his clear view at the release (`canSee`), against 87% of the men nearest
a completed ball. ⚠️ The open item is the read error itself -- a man in plain sight in the lane is read as loosely as one
outside his eyes.

**Where the play-maker stood in the passer's sight** (`tools/nfl_reference/bdb_qb_sight.py`, BDB 2021, 13,854 throws, 329
interceptions). At the release, and 0.5 and 1.0 s before it, the interceptor stands where every other defender who plays
the ball stands -- the same split by angle off the passer's facing (at the release 36% within 15 degrees, 49% at 15-45,
13% at 45-90, 1.5% behind him, against 33/49/16/1.6 for the man nearest a caught ball) and by depth along the throw line.
⚠️ The tracking carries body orientation, not gaze -- half a second out the passer's body is turned a median 55 degrees
off his target -- so it cannot say what he SAW, and it cannot size a vision error. The sim, at the release: a quarter of
throws go more than 67 degrees off his facing (NFL 35), and 13% of the men who play the ball are behind his eyes (NFL 1.6).

**The passer's vision decides what he sees** (`PASSER_VISION`, `FLOOS_PASSER_VISION`, ON; owner: *"QBs have a vision
attribute for this very thing ... theres also vision depth"*). The window is computed from where he BELIEVES each defender
is (`_seeDefender`): in view, an error growing off his line of sight (1 degree of arc where he looks, 8 at the edge of his
view) and in depth (6% of the range, more for a man well short of or past the spot he is focused on); only a man within
30 degrees of his line of sight is read for where he is going; out of view, where he last saw him, carried on; never
seen, not in it. `vision` scales every error 1.5x (60) to 0.5x (100). Held per look, not re-rolled. ⚠️ The sizes are
argued, not measured. Paired, 3,000 dropbacks: interceptions **3.28 -> 2.65%** of throws, completion 65.0 -> 65.9%, sacks
6.5 -> 6.1% of dropbacks, throwaways 3.9 -> 3.8%. By the NFL's pressure split: clean 2.5% (NFL 2.2), pressured 2.9%
(3.1), on a scramble 3.4% (3.0). Forced throws are still picked 6.5% (21% of throws). ⚠️ NOT YET RUN: the forced-throw
gate on top of vision, and the sack split by passer presence under vision.

**The passer's skills, split** (`LEAD_BY_INSTINCT`, `PLACE_BY_TOUCH`, `CARRY_JUDGMENT`, `MISS_BY_CAUSE`; owner;
`docs/ATTRIBUTE_MODEL_NOTES.md`). Accuracy is mechanics; the lead is instinct; touch is derived (creativity tries,
accuracy lands) and cuts placement fine and judges carry; an off-target throw misses by its cause (arm range, pressure x
poise short or high, big arm x poor accuracy high, mechanics wide). NFL ball flight (`bdb_ball_flight.py`): from ten
yards out NFL passers throw near flat-out at every depth like the sim (ground speed 19-22 yd/s), with only slightly more
air on a deep ball at the same distance (35-40 yd 1.90 s, sim 1.75) -- so touch does not choose the flight. The sim
throws no 40+ yard balls (NFL 6%) and lofts 5-10 yard throws over its own line (0.78 s, NFL 0.50). Paired: interceptions
2.65% unchanged, completion 65.9 -> 66.7%; miss shape vs NFL now 10-20 yd incompletions short/long 63/36 (NFL 63/36),
interceptions 67/32 (66/33). Each attribute forced 60 -> 100 on the same 1,500 dropbacks (on the PLAYED passer --
forcing the database row is not the same thing):
accuracy completion 60.8 -> 73.7%, INT 3.32 -> 1.81%; poise INT 3.58 -> 2.36% but sacks 5.8 -> 7.7%; creativity INT
2.34 -> 2.04%; instinct completion 65.5 -> 66.1%, INT **2.68 -> 3.53%** (backwards), sacks 8.1 -> 2.8%. ⚠️ Open: why
the better lead and the quicker reaction raise interceptions.

**Why instinct raised interceptions** (instinct 60 -> 100 split on the same plays). The LEAD is not it: with reaction held,
a better lead adds completions and no picks (INT 2.80 -> 2.77%). REACTION is: INT 2.83 -> 4.11%, sacks 8.1 -> 2.8%. Ruled
out: more pressure at the release (the quick passer is LESS pressured, 32% against 45%), more looks (median 2 either
way), a stale read while holding a timing throw (held throws are 11-19% and less overrated). Played pair by pair, the
picks only the quick passer throws go to a different man (42 of 54), 0.75 s earlier, 24 of 54 out of the rush answers,
read at 39 against a truth of 7. Cause: the feel's error (`POCKET_BLIND_SECONDS`, ~0.4 s at vision 80) is redrawn every
reaction window and the pocket runs out on the first low draw, so a quick reactor feels a phantom rush sooner. Held per
rusher per play (`FEEL_HELD_PER_RUSHER`, built, **OFF**): instinct points the right way (INT 3.61 -> 3.14%, sacks 8.9 ->
5.5%) but the league gets worse, paired INT 2.65 -> 3.47% of throws, sacks 6.1 -> 7.1%, throwaways 3.8 -> 2.7% -- the
redrawn error was an accidental early warning, and honest, he waits until `outOfTime` (~0.5-0.75 s) where the NFL leaves
the pocket with the rush a median 2.5 s away. ⚠️ Open: when the pocket runs out.

**When the passer answers the rush** (`tools/nfl_reference/bdb_answer.py`, BDB 2023). At a PRESSURED throw the nearest
rusher is 1.79 yd and 0.59 s away in the NFL, 1.41 yd and 0.69 s in the sim -- the pocket does not run out too late for
throws. The "2.5 s away" was ESCAPES, where NFL rushers are close (2.92 yd) but slow to close (2.48 s; sim 0.76 s).
Clean throws come out at 2.50 s in the NFL, 1.80 s in the sim. **The feel's error is now a share of how long he has**
(`FEEL_ERR_PROPORTIONAL`, ON): the same 0.8 s at vision 60 at the moment he first feels it (1.6 s), smaller as the man
closes -- time-to-contact is judged in proportion to the time itself. Paired, 3,000 dropbacks: sacks **6.1 -> 4.2%** of
dropbacks, interceptions 2.65 -> 2.84% of throws, throwaways 3.8 -> 2.8%. Held per rusher on top of it: INT 3.41%, so
held stays off. Forced 60 -> 100: instinct INT 2.76 -> 3.26% (was 2.68 -> 3.53, ~1 se now), sacks 6.2 -> 2.2%; poise
INT 3.45 -> 2.79%, sacks 4.3 -> 5.3% (was 5.8 -> 7.7). ⚠️ Sacks now sit below the NFL's ~7%.

**A teammate makes room for the man with the ball** (`CLEAR_THE_LANE`, `FLOOS_CLEAR_LANE`, ON; owner, Film Room scramble
1005). When the passer tucked it, every free protector became a lead blocker aiming between his man and the ball --
in the carrier's lane by construction. On 1005 the right guard picked up a man, braked from 5.6 to 0.9 yd/s and turned
across the lane in front of the quarterback while the fullback came in from the other side, and the quarterback, squeezed
between them, went from 7.8 to ~1 yd/s. Now an unengaged teammate the carrier is about to run into -- in his lane or
headed into it, by his current velocity OR the way his new aim takes him, within his reaction and a step -- steps aside
on the side he is on, from his own spot, and his job resumes once the carrier is by. Not a man engaged with a defender,
not one who cannot know the carrier is there (`canSee`), and only for a man RUNNING with the ball (a passer in his pocket
is who the blocking is for). Three versions failed on the way: judged by velocity alone (the guard's turn came too late
to see), the aim pinned a body's width off the carrier's line (he shadowed the carrier through every cut), and active in
the pocket (it opened the protection). On 1005 the quarterback now runs clear at 7-8 yd/s. Run harness, seeds 7 and 8:
ypc 3.87/3.89 -> 3.89/3.81, stuffs 23.7/25.0 -> 25.0/25.8% (inside one seed's noise, 0.21 ypc / 0.9 points); pass harness
unchanged.

## Order of work

1. **The passer** on the new clock, with the timed drop, the one pressure sense and the escape into space. This goes
   first because his decisions are the clock everything else is judged against.
2. **The blocker's one target**, before and in contact.
3. **The rusher's position-based freedom**, then block wear.
4. **The three together in the Film Room**, old and new side by side, then the reference timeline.

Each step is committed on its own, measured against the reference, and published to the viewer for the owner.
