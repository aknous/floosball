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
- **One sense of pressure.** One felt time-to-pressure, read through his vision and refreshed on his own reaction, against
  one bar that his poise moves. Above it he works the read; below it he has to answer, in this order: throw to a man who
  is there, step or slide if the pocket gives him room, escape if there is somewhere to go, throw it away, or stand in and
  take it. This replaces `POCKET_FEEL_SECONDS`, `PASSER_PANIC_SECONDS` and `POCKET_PANIC_SECONDS`.
- **He escapes into space, not on agility alone.** Today half of the most athletic passers scramble (measured
  2026-10-06: 46-48% of elite-presence dropbacks), because the escape test is his agility against a constant. He leaves
  the pocket when the pocket is gone and there is ground to run to; agility and nerve decide how early he sees it and
  whether he trusts it.
- **A pocket move is one step** (`POCKET_STEP_IS_A_BODY`), not a 1.5-yard slide.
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

## Order of work

1. **The passer** on the new clock, with the timed drop, the one pressure sense and the escape into space. This goes
   first because his decisions are the clock everything else is judged against.
2. **The blocker's one target**, before and in contact.
3. **The rusher's position-based freedom**, then block wear.
4. **The three together in the Film Room**, old and new side by side, then the reference timeline.

Each step is committed on its own, measured against the reference, and published to the viewer for the owner.
