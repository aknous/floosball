"""What happened, recorded as coordinates — the thing the animation plays back.

⚠️ REPLAY MUST NOT RE-RUN THE SIMULATION, and this project already has the scar. `CLAUDE.md`
records darts games persisting no `format_state`, so the client fell back to the league's
CURRENT ruleset and every past game re-rendered against whatever had been voted since: "a game
has to carry its own win condition or it misreports itself the moment the league moves on."

Re-simulating for replay is that failure with a wider blast radius. Tune one constant and EVERY
game ever played re-renders differently — a fan who watched a touchdown last week comes back and
it is an interception. A trajectory is a record of what happened, not a recipe for recomputing
it.

⚠️ POSITIONS ALONE ARE NOT ENOUGH, and the events are the half that gets forgotten. The
animation has to know WHEN to play a tackle rather than infer it from two dots converging, and
the play feed has to narrate from the same source. Without them you get correct movement and no
readable story, which is the failure mode a continuous simulation is most prone to.

Format:
    {'v': 1, 'los': float, 'hz': float,
     'slots': ['qb', 'rb', ...],                    # column order, once
     'frames': [[x, y, x, y, ...], ...],            # tenths of a yard, ints, per slot
     'ball': [[x, y, z] or null, ...],              # tenths of a yard, per frame
     'events': [{'t': frameIndex, 'kind': str, 'who': slot, ...}, ...]}

⚠️ THE BALL IS A THIRD COLUMN AND A THIRD DIMENSION, and it is not a player. It exists only
while a pass is in the air, so it cannot ride the fixed `slots` array without writing a
sentinel on every running play; and it is the one thing on the field with a HEIGHT, because a
throw over a receiver's head is a real outcome that two ground coordinates cannot express.
An animation drawing 22 dots and no ball is not showing the play.

⚠️ TENTHS OF A YARD, AS INTEGERS. The field is 1200 x 530 in tenths, which fits `int16` with
room to spare, and nobody can see a hundredth of a yard. At 10Hz a five-second play is ~50
frames x 22 players x 2 coordinates = ~4.4 KB raw, and delta-encoding between frames (nobody
moves more than a yard in a frame) puts it near 2 KB before compression. That is ~150 KB a game
and ~67 MB a season as one blob per game -- a different conversation from the "far larger than
these totals" that keeps play-by-play unpersisted.

⚠️ RECORD AT THE SIMULATION RATE, NEVER AT THE FRAME RATE. Interpolate to 60fps in the client.
Recording what was actually computed is the whole point; recording smoothed output would make
the file a rendering rather than a record.
"""
from typing import Dict, List, Optional

FORMAT_VERSION = 1
SCALE = 10.0            # tenths of a yard


class Recorder:
    """A read-only observer that turns a simulated play into a replayable trajectory.

    ⚠️ IT IS AN OBSERVER, WHICH IS WHY THIS IS SMALL. `FieldState.advance` already calls
    `observer(field, 'tick')` and the Carry Frames exporter already rides that hook, so nothing
    new has to be threaded through the engine. A recorder that needed engine changes would be a
    recorder that could drift from what the engine did.
    """

    def __init__(self, hz: float = None, probes: Dict = None):
        # ⚠️ PROBES KEEP THIS FILE GENERIC. A trajectory is positions and events; "how clear is
        # the lane" and "how much of his stride is he getting" are FOOTBALL, and hard-coding
        # them here would make a general recorder know about gaps. The caller passes functions
        # and they are sampled at every frame, so a viewer keeps its diagnostics without the
        # recorder growing a sport.
        self.probes = dict(probes or {})
        self.series: Dict[str, List] = {k: [] for k in self.probes}
        self._field = None
        self._intent = {}
        self.slots: Optional[List[str]] = None
        self.frames: List[List[int]] = []
        self.ball: List[Optional[List[int]]] = []
        self.events: List[Dict] = []
        self.los: Optional[float] = None
        self.hz = hz

    # ── recording ───────────────────────────────────────────────────────────
    def bind(self, field) -> 'Recorder':
        """Attach to a field so this can also ride the per-SLICE `onStep` hook.

        ⚠️ THE `observer` HOOK FIRES ONCE A ROUND, WHICH IS 1.33Hz -- far too coarse to
        animate, and half the reason a round was never the right unit. `advance(onStep=...)`
        fires per slice and is the rate the physics actually runs at, but it is handed
        `(before, slice_)` rather than the field, so a recorder has to hold its own reference.
        Record what was computed, at the rate it was computed.
        """
        self._field = field
        return self

    def __call__(self, *args):
        """Usable as `observer(field, label)` or, once bound, as `onStep(before, slice_)`."""
        if args and hasattr(args[0], 'actors'):
            self.capture(args[0])
        elif getattr(self, '_field', None) is not None:
            self.capture(self._field)

    def capture(self, field) -> None:
        if self.slots is None:
            # ⚠️ SORTED, AND FIXED FOR THE WHOLE PLAY. `field.actors` is a dict and its order is
            # an accident of construction; a column order that shifted mid-play would silently
            # swap two players' paths halfway through a replay.
            self.slots = sorted(field.actors)
            self.los = field.los
        row: List[int] = []
        for slot in self.slots:
            a = field.actors.get(slot)
            if a is None:
                row.extend((0, 0))
            else:
                row.append(int(round(a.x * SCALE)))
                row.append(int(round(a.y * SCALE)))
        self.frames.append(row)
        b = getattr(field, 'ball', None)
        if b is None:
            self.ball.append(None)
        else:
            self.ball.append([int(round(b.at[0] * SCALE)), int(round(b.at[1] * SCALE)),
                              int(round(float(getattr(b, 'z', 1.2)) * SCALE))])
        for name, fn in self.probes.items():
            try:
                self.series[name].append(fn(field))
            except Exception:
                self.series[name].append(None)

    def intents(self, field) -> None:
        """Record what each actor is TRYING to do, whenever it changes.

        ⚠️ ON CHANGE, NOT EVERY FRAME. A pose per player per frame is the trajectory again in
        a second, larger encoding; what a reader and an animation both want is the MOMENT a
        man switches from pressing to cutting. Storing transitions makes the file a story
        rather than a second copy of the positions.
        """
        for slot, a in field.actors.items():
            if a.objective is None:
                continue
            try:
                now = a.objective.intent(a, field)
            except Exception:
                continue
            if self._intent.get(slot) != now:
                self._intent[slot] = now
                self.mark('intent', slot, to=now)

    def mark(self, kind: str, who: str = None, **extra) -> None:
        """Record something that HAPPENED, at the current frame."""
        e = {'t': max(0, len(self.frames) - 1), 'kind': kind}
        if who is not None:
            e['who'] = who
        e.update(extra)
        self.events.append(e)

    # ── output ──────────────────────────────────────────────────────────────
    def payload(self, deltas: bool = True) -> Dict:
        frames = self.frames
        if deltas and len(frames) > 1:
            # ⚠️ DELTAS AFTER THE FIRST FRAME. A player moves well under a yard per frame at
            # 10Hz, so every value past the first row fits in a byte's worth of range and
            # compresses hard. The first row stays absolute so a decoder never needs the engine.
            out = [list(frames[0])]
            for prev, cur in zip(frames, frames[1:]):
                out.append([c - p for p, c in zip(prev, cur)])
            frames = out
        return {'v': FORMAT_VERSION, 'los': self.los, 'hz': self.hz,
                'series': self.series, 'ball': self.ball,
                'slots': self.slots or [], 'delta': bool(deltas and len(self.frames) > 1),
                'frames': frames, 'events': self.events}


def decode(payload: Dict) -> List[Dict[str, tuple]]:
    """Back to yards, as a list of {slot: (x, y)} per frame — the shape a renderer wants."""
    slots = payload['slots']
    rows = payload['frames']
    if payload.get('delta') and rows:
        abs_ = [list(rows[0])]
        for d in rows[1:]:
            abs_.append([p + c for p, c in zip(abs_[-1], d)])
        rows = abs_
    balls = payload.get('ball') or []
    out = []
    for n, row in enumerate(rows):
        frame = {s: (row[2 * i] / SCALE, row[2 * i + 1] / SCALE)
                 for i, s in enumerate(slots)}
        b = balls[n] if n < len(balls) else None
        if b is not None:
            frame['ball'] = (b[0] / SCALE, b[1] / SCALE, b[2] / SCALE)
        out.append(frame)
    return out
