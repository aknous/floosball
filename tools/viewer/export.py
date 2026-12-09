"""Record plays from the spatial engine for the Field Viewer.

    .venv/bin/python tools/viewer/export.py [outfile.json] [--pool N] [--per K]

Simulates a pool of seeded real-roster runs and passes, sorts them by outcome, then re-runs
the chosen seeds with a tape recorder on and writes them as JSON for `tools/viewer/build.py`.

⚠️ IT OBSERVES; IT DOES NOT STEER. The tape hooks `FieldState.step` -- the one call every play
loop now goes through -- and reads the field after each step. Nothing it records is fed back,
and perception (the one thing it computes rather than reads) is deterministic per (viewer,
target, moment) and consumes no randomness, so recording it cannot change the play. A viewer
that changed what it watched would be showing its own plays.

⚠️ PLAYS ARE DETERMINISTIC FROM THEIR SEED, which is why the pool is cheap: the classification
pass records nothing, and only the plays kept are replayed with the tape on. `test` the claim
with `--check`, which replays every kept play and asserts the outcome matches.

Frame format (per step, per slot in `slots` order), ints:
    x, y            tenths of a yard
    face            facing, whole degrees
    spd             tenths of a yard per second
    aimX, aimY      where he is steering, tenths of a yard (or the sentinel 32767)
    flags           1 engaged, 2 wrapping, 4 on the ground, 8 regathering, 16 has the ball
    with            slot index he is engaged with or wrapping, -1 for none
    look            where his eyes point, whole degrees (his head, which can turn off his hips)
"""
import json
import math
import os
import random
import sys
import logging

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
logging.disable(logging.CRITICAL)

import field_state as FS          # noqa: E402
import initiative as I            # noqa: E402
import realroster_check as RC     # noqa: E402
import realrun_check as RR        # noqa: E402

RC.VERBOSE = False
NONE = 32767
FIELDS = 9                       # numbers per man per frame: x, y, facing, speed, aim x, aim y, flags, other, look
PERCEPTION_EVERY = 4              # steps between perception samples (0.25s at 0.0625s)

RUN_BANDS = (('stuff', lambda y: y <= 0.0), ('short', lambda y: y < 5.0),
             ('medium', lambda y: y < 10.0), ('long', lambda y: y < 20.0),
             ('breakaway', lambda y: True))


def _bandFor(kind, r):
    """The outcome band a play's result falls in, for its kind."""
    base = kind.replace('-v2', '').replace('-34', '')
    if base in ('run', 'sweep', 'goalline', 'sneak', 'endaround', 'jet', 'reverse'):
        return 'fumble' if r.get('fumble') else runBand(r['yards'])
    if kind == 'punt' or kind.startswith('fake@'):
        return puntBand(r)
    if kind in ('fg', 'xp') or kind.startswith('fgfake@'):
        return fgBand(r)
    if kind in KO_KINDS:
        return koBand(r)
    if kind in ('kneel', 'spike'):
        return kind
    return passBand(r)


def passBand(r):
    o = r['outcome']
    if (r.get('carry') or {}).get('fumble'):
        return 'fumble'
    if o == 'complete':
        gain = (r.get('airYards') or 0.0) + (r.get('yac') or 0.0)
        return 'complete 10+' if gain >= 10.0 else 'complete <10'
    return o


def runBand(y):
    for name, test in RUN_BANDS:
        if test(y):
            return name


# ── the plays ─────────────────────────────────────────────────────────────────
def endAroundPlay(seed, motion=False):
    """An end-around between two real-roster teams (`--also endaround:3`, in motion `--also jet:3`): the receiver on the
    far side comes back across behind the back's stretch fake the other way (`field_state.isEndAround`)."""
    rng = random.Random(seed)
    off, dfn = RR.carry(rng)
    side = 'right' if rng.random() < 0.5 else 'left'
    gap, carrier = 'D-' + side, ('wr1' if side == 'right' else 'wr2')
    name = 'end-around in motion' if motion else 'end-around'
    off['call'] = (gap, 'sweep', name)
    formation = rng.choice(FS.RUN_FORMATIONS)
    return (I.resolveRun(off, dfn, gap=gap, concept='sweep', rng=rng, formation=formation, carrier=carrier,
                         motion=motion),
            {'gap': gap, 'formation': formation, 'concept': name, 'fieldConcept': 'sweep',
             'situation': _situation(off.get('situation')), 'expects': dfn.get('expects'), 'front': dfn.get('front')})


def reversePlay(seed):
    """A reverse between two real-roster teams (`--also reverse:3`): the back takes the sweep and hands it to the
    receiver coming back the other way (`field_state.isReverse`)."""
    rng = random.Random(seed)
    off, dfn = RR.carry(rng)
    side = 'right' if rng.random() < 0.5 else 'left'
    gap, wr = 'D-' + side, ('wr2' if side == 'right' else 'wr1')
    off['call'] = (gap, 'sweep', 'reverse')
    formation = rng.choice(FS.RUN_FORMATIONS)
    return (I.resolveRun(off, dfn, gap=gap, concept='sweep', rng=rng, formation=formation, reverseTo=wr),
            {'gap': gap, 'formation': formation, 'concept': 'reverse', 'fieldConcept': 'sweep',
             'situation': _situation(off.get('situation')), 'expects': dfn.get('expects'), 'front': dfn.get('front')})


def runPlay(seed, sweep=False, goalLine=False, sneak=False):
    """A carry between two real-roster teams. `sweep` forces the outside run to the D gap (`--also sweep:3`), as
    `tools/nfl_reference/sim_sweep.py` measures it; `goalLine` draws carries until one is snapped inside the 3
    (`--also goalline:3`); `sneak` draws one with 1-2 to go and gives it to the quarterback (`--also sneak:3`)."""
    rng = random.Random(seed)
    while True:
        off, dfn = RR.carry(rng)
        sit = off.get('situation') or {}
        if goalLine and sit.get('toEndzone', 99.0) > FS.GOAL_LINE_YARDS:
            continue
        if sneak and sit.get('ytg', 99.0) > 2:
            continue
        break
    gap, concept = ((off['call'][0], off['call'][1]) if off.get('call')
                    else (FS.GAP_ORDER[seed % len(FS.GAP_ORDER)], 'inside'))
    if sweep:
        gap, concept = 'D-' + ('left' if rng.random() < 0.5 else 'right'), 'sweep'
        off['call'] = (gap, concept, 'sweep')
    if sneak:
        gap, concept = 'B-' + ('left' if rng.random() < 0.5 else 'right'), 'sneak'
        off['call'] = (gap, concept, 'sneak')
    formation = rng.choice(FS.RUN_FORMATIONS)
    return (I.resolveRun(off, dfn, gap=gap, concept=concept, rng=rng, formation=formation),
            {'gap': gap, 'formation': formation, 'concept': (off['call'][2] if off.get('call') else concept),
             'fieldConcept': concept, 'situation': _situation(off.get('situation')),
             'expects': dfn.get('expects'), 'front': dfn.get('front')})


_PLAY_ACTION = False              # a `-pa` kind: the dropback with the play-action fake (`_play`)


def passPlay(seed, forced=None):
    """`forced` names the concept, for a play someone asked to see (`--also pass@RBScreen:3`); the
    call then draws no randomness, so a forced play is its own seed, not the unforced one's."""
    rng = random.Random(seed)
    call = RC.callPass
    if forced:
        RC.callPass = lambda sit, _r: (forced, 'short')
    try:
        offense, defense, concept, depth, _rushers, _qb = RC.buildPass(rng)
    finally:
        RC.callPass = call
    if _PLAY_ACTION:
        concept = dict(concept, playAction=True)
    return I.resolve(offense, defense, concept, depth, rng), {
        'routes': {s: r.get('route') for s, r in concept['receivers'].items()},
        'order': list(concept.get('order') or ()), 'depth': depth,
        'concept': (concept.get('name') or '') + (' (play-action)' if concept.get('playAction') else ''),
        'formation': concept.get('formation'),
        'situation': _situation(concept.get('situation')), 'expects': defense.get('expects'),
        'front': defense.get('front'),
        'calledTier': concept.get('calledTier')}


def puntPlay(seed, fake='auto'):
    """A punt between two real-roster teams (`punt.harnessPunt`). `fake` forces one (`--also fake@pass:7`), from
    4th and 2 around midfield."""
    import punt as PU
    rng = random.Random(seed)
    kicking, receiving, los, hashY = PU.harnessPunt(rng)
    ytg = kicking.get('ytg')
    if fake != 'auto':
        los, ytg = 45.0, 2.0
    out = PU.resolvePunt(kicking, receiving, rng, los=los, hashY=hashY, ytg=ytg, fake=fake)
    return out, {'puntType': out.get('puntType'), 'situation': {'down': 4, 'ytg': None, 'toEndzone': round(100.0 - los, 1)},
                 'punterSkills': sorted(kicking.get('skills') or ())}


def fgPlay(seed, fake=None):
    """A field goal between two real-roster teams (`fieldgoal.harnessFieldGoal`): 20 to 59 yards, by a kicker whose leg
    reaches it. `fake` forces one (`--also fgfake@pass:3`), on 4th and 1 to 4."""
    import fieldgoal as FGM
    rng = random.Random(seed)
    kicking, defending, los, hashY = FGM.harnessFieldGoal(rng, inRange=True)
    ytg = 1 + int(4 * rng.random()) if fake else None
    out = FGM.resolveFieldGoal(kicking, defending, rng, los=los, hashY=hashY, fake=fake, ytg=ytg)
    return out, {'puntType': 'field goal', 'situation': {'down': 4, 'ytg': None, 'toEndzone': round(100.0 - los, 1)},
                 'punterSkills': sorted(kicking.get('skills') or ())}


def xpPlay(seed):
    """An extra point between two real-roster teams (`fieldgoal.harnessExtraPoint`): snapped from the 15."""
    import fieldgoal as FGM
    rng = random.Random(seed)
    kicking, defending, los, hashY = FGM.harnessExtraPoint(rng)
    out = FGM.resolveFieldGoal(kicking, defending, rng, los=los, hashY=hashY, kind='xp')
    return out, {'puntType': 'extra point', 'situation': {'down': 4, 'ytg': None, 'toEndzone': round(100.0 - los, 1)},
                 'punterSkills': sorted(kicking.get('skills') or ())}


def clockPlay(seed, kind):
    """A kneel from the victory formation, or a spike from under centre, between two real-roster teams
    (`--also kneel:2`, `--also spike:2`)."""
    rng = random.Random(seed)
    off, dfn = RR.carry(rng)
    out = (I.resolveKneel if kind == 'kneel' else I.resolveSpike)(off, dfn, rng=rng)
    return out, {'formation': out.get('formation'), 'concept': kind, 'situation': _situation(off.get('situation'))}


KO_KINDS = ('ko', 'onside', 'pooch', 'squib', 'safety')


def koPlay(seed, onside=False, kind='ko'):
    """A kickoff between two real-roster teams (`kickoff.harnessKickoff`); `onside` kicks it short (`--also onside:5`),
    and `pooch:`, `squib:` and `safety:` (the free kick after a safety) the other kicks."""
    import kickoff as KO
    rng = random.Random(seed)
    kicking, receiving = KO.harnessKickoff(rng)
    safety = kind == 'safety'
    out = KO.resolveKickoff(kicking, receiving, rng, onside=onside,
                            kind=kind if kind in ('pooch', 'squib') else None, safety=safety)
    return out, {'puntType': 'onside kick' if onside else 'kickoff',
                 'situation': {'down': 0, 'ytg': None,
                               'toEndzone': 100.0 - (KO.SAFETY_KICK_FROM if safety else KO.KICKOFF_FROM)},
                 'punterSkills': sorted(kicking.get('skills') or ())}


KO_BANDS = ('return 20+', 'return', 'touchback', 'muffed', 'out of bounds', 'onside kept', 'onside lost')


def koBand(r):
    o = r.get('outcome') or ''
    if r.get('kind') == 'onside':
        return 'onside lost' if r.get('possession') == 'kicking' else 'onside kept'
    if o.startswith('return'):
        return 'return 20+' if (r.get('returnYards') or 0.0) >= 20.0 else 'return'
    if o.startswith('muffed'):
        return 'muffed'
    if o == 'out of bounds':
        return 'out of bounds'
    return 'touchback'


FG_BANDS = ('good', 'wide', 'upright', 'short', 'blocked', 'fake')


def fgBand(r):
    o = r.get('outcome') or ''
    if o.startswith('blocked'):
        return 'blocked'
    if o.startswith('fake'):
        return 'fake'
    if o == 'good':
        return 'good'
    if 'wide' in o:
        return 'wide'
    if 'upright' in o or 'crossbar' in o:
        return 'upright'
    return 'short'


PUNT_BANDS = ('return 20+', 'return', 'fair catch', 'downed', 'out of bounds', 'touchback', 'muffed', 'blocked',
              'fake')


def puntBand(r):
    o = r.get('outcome') or ''
    if o.startswith('fake'):
        return 'fake'
    if o.startswith('blocked'):
        return 'blocked'
    if o.startswith('muffed'):
        return 'muffed'
    if o.startswith('return'):
        return 'return 20+' if (r.get('returnYards') or 0.0) >= 20.0 else 'return'
    return o if o in PUNT_BANDS else 'downed'


def _situation(sit):
    """Down, distance and field position, for the chyron. None on a play with no situation."""
    if not sit:
        return None
    return {'down': sit.get('down'), 'ytg': sit.get('ytg'),
            'toEndzone': round(float(sit.get('toEndzone', 0.0)), 1)}


# ── the tape ──────────────────────────────────────────────────────────────────
RAKE_YARDS = 1.4                 # a defender this near the ball as it arrives is drawn with an arm in at it


import smooth as _smooth          # noqa: E402  (the presentation pass)
SMOOTH = True                     # the film is smoothed for the eye (`smooth.py`); `build.py --raw` draws the engine's own


REACH_ONCE_SECONDS = 0.4      # a defender who reached for it in flight this recently is not drawn reaching again at the catch


class Tape:
    """Everything that happened on one field, step by step."""

    def __init__(self):
        self.field = None
        self.slots = None
        self.frames = []
        self.ball = []
        self.clock = []
        self.events = []
        self.perception = {}          # frame index -> {viewer: [slot idx, x, y, ...]}
        self._prev = None
        self._intent = {}
        self._job = {}
        self._shows = {}
        self._lane = {}
        self._thrown = False

    def _idx(self, slot):
        return self.slots.index(slot) if slot in self.slots else -1

    def attach(self, field):
        if self.field is not None:
            return
        self.field = field
        self.slots = sorted(field.actors)
        # in the frame the tape draws (a punt is set up in the return team's frame from the snap, `punt.resolvePunt`)
        self.los = field.realX(field.los)
        # ⚠️ READ AT THE SNAP, LIKE THE LINE: a turnover turns the field round and flips the hash's sign
        # (`changePossession`), and read at the end the page drew both sidelines mirrored (Film Room 1479)
        self.hashY = float(field.realY(getattr(field, 'hashY', 0.0) or 0.0))
        self.info = {s: _profile(a) for s, a in field.actors.items()}
        # the carry to the catch is one move, not steps: the field hands the tape its frames (`field_state._filmTheCarry`)
        field.onCarryStep = lambda f: self.capture() if f is self.field else None
        call = next((a.playCall for a in field.actors.values()
                     if a.side == FS.DEFENSE and getattr(a, 'playCall', None) is not None), None)
        self.defenseCall = ({'expects': getattr(call, 'expects', None), 'reads': bool(getattr(call, 'reads', False)),
                             'shift': getattr(call, 'shift', 0)} if call is not None else None)
        self.capture()

    def capture(self):
        f = self.field
        row = []
        now = {}
        # ⚠️ A TURNOVER ROTATES THE FIELD (`FieldState.changePossession`); the tape stays in the original frame
        flip = bool(getattr(f, 'flipped', False))
        rx, ry = (f.realX, f.realY)
        sg = -1.0 if flip else 1.0
        # ⚠️ A KICK'S HELD RUSHER IS DRAWN IN HIS BLOCK (owner, 2026-12-02: *"on field goals, it doesnt seem like the defense
        # makes any attempt to get into the backfield. the players on the edges just sit there"*). The kick protection holds a
        # rusher who has reached a protector whether or not the two formed an engagement (`FieldState._diceKickForm`): 57% of
        # those held at the kick had none, so the tape showed a man standing beside a blocker. A dice pair is the block.
        held = {}
        for st in (getattr(f, '_dice', None) or {}).values():
            if st.get('kick') and st.get('b'):
                held.setdefault(st['r'], st['b'][0])
                for b in st['b']:
                    held.setdefault(b, st['r'])
        for slot in self.slots:
            a = f.actors[slot]
            aim = a.heldTarget
            aim = (rx(aim[0]), ry(aim[1])) if aim else None
            lk = FS.lookOf(a)
            inBlock = a.engagedWith or (held.get(slot) if a.diceBody else None)
            flags = ((1 if inBlock else 0) | (2 if a.wrapping else 0)
                     | (4 if a.downFor > 0.0 else 0) | (8 if a.shedding > 0.0 else 0)
                     | (16 if f.ballCarrier == slot else 0)
                     | (32 if getattr(a, 'slipLeft', 0.0) > 0.0 else 0)
                     | (64 if a.wrapping and getattr(a, 'hanging', False) else 0))   # off his feet, holding on (`HANG_ON`)
            other = a.wrapping or inBlock
            row.extend((round(rx(a.x) * 10), round(ry(a.y) * 10),
                        round(math.degrees(math.atan2(sg * a.fy, sg * a.fx))),
                        round(a.currentSpeed * 10),
                        round(aim[0] * 10) if aim else NONE, round(aim[1] * 10) if aim else NONE,
                        flags, self._idx(other) if other else -1,
                        round(math.degrees(math.atan2(sg * lk[1], sg * lk[0])))))
            now[slot] = (a.engagedWith, a.wrapping, a.downFor > 0.0, a.shedding > 0.0)
        self.frames.append(row)
        self.clock.append(round(f.clock, 4))
        b = f.ball
        lb = getattr(f, 'looseBall', None)
        if b is None and lb is not None:
            # a fumble: the ball on the ground, where it is (it has no target)
            self.ball.append([round(rx(lb.x) * 10), round(ry(lb.y) * 10), round(lb.z * 10),
                              round(rx(lb.x) * 10), round(ry(lb.y) * 10)])
        elif b is None and f.ballCarrier == 'h' and getattr(f, 'holdSpot', None) is not None:
            # ⚠️ ON THE HOLD, WHERE IT IS KICKED FROM -- drawn on the holder, it jumped a yard at the kick (the snap report)
            hx, hy, hz = f.holdSpot
            self.ball.append([round(rx(hx) * 10), round(ry(hy) * 10), round(hz * 10), round(rx(hx) * 10), round(ry(hy) * 10)])
        elif b is None:
            self.ball.append(None)
        else:
            pos = b.posAt(b.flown())
            self.ball.append([round(rx(pos[0]) * 10), round(ry(pos[1]) * 10), round(pos[2] * 10),
                              round(rx(b.at[0]) * 10), round(ry(b.at[1]) * 10)])
        self._events(now)
        if (len(self.frames) - 1) % PERCEPTION_EVERY == 0:
            self._perceive()

    def reach(self, who):
        """How he got his hands to the ball: where it met him (`field.arrivalPoint`, the engine's own catch point, which
        the film's frames straddle -- the ball travels a yard between two of them), as the ball's offset from his body
        in tape units (`off`, x / y, and height in tenths of a yard), and what reached it -- both hands, one hand, or a
        dive -- by the engine's reach (`field_state.twoHandReach`, `standingCatchReach`). The page draws his arms out
        to it and brings it in to his body."""
        f = self.field
        pt = getattr(f, 'arrivalPoint', None) if f is not None else None
        a = f.actors.get(who) if f is not None else None
        if not pt or a is None:
            return {}
        if pt.get('to') == who:
            (bx, by, bz), (rx_, ry_) = pt['ball'], pt['r']
        elif who in (pt.get('d') or {}):
            (bx, by, bz), (rx_, ry_) = pt['ball'], pt['d'][who]     # a defender who got his hands to it
        else:
            return {}
        gap = math.hypot(bx - rx_, by - ry_)
        hands = 'dive' if gap > FS.standingCatchReach(a) else 'two' if gap <= FS.twoHandReach(a, bz) else 'one'
        # in the tape's frame: a turnover would have rotated the field (`capture`)
        # ⚠️ IN THE FRAME IT WAS TAKEN IN, NOT THE ONE NOW (2026-10-27, a diving pick drawn 3 yd behind the ball): a pick turns
        # the field round (`changePossession`) before this mark, and the arrival point was measured before it
        sgn = -1.0 if pt.get('flipped', False) else 1.0
        ox = sgn * (bx - rx_)
        oy = sgn * (by - ry_)
        return {'off': [round(ox * 10), round(oy * 10), round(bz * 10)], 'hands': hands, 'gap': round(gap, 2)}

    def handsOn(self, note):
        """The hands to draw on a broken-up ball: at the ball, the defender's on it; knocked loose, the receiver's on a
        ball he did not hold (`reachWho` says whose)."""
        if note.get('kind') != 'broken up' or not note.get('by') or note.get('late'):
            return {}                         # (knocked loose after the catch: the ball is in his arms, not his hands)
        who = note.get('on') if note.get('how') in ('hit', 'hands') else note['by']
        got = self.reach(who) if who else {}
        return dict(got, reachWho=who) if got and got.get('gap', 99.0) <= 2.5 else {}

    def rakes(self, note):
        """Knocked loose with the defender within arm's length of the ball as it came in: his arm in at it too."""
        if note.get('kind') != 'broken up' or note.get('how') not in ('hit', 'hands') or not note.get('by') or note.get('late'):
            return
        got = self.reach(note['by'])
        if got and got.get('gap', 99.0) <= RAKE_YARDS:
            self.mark('rakes at it', note['by'], **got)

    def mark(self, kind, who=None, at=None, **extra):
        e = {'t': len(self.frames) - 1 if at is None else at, 'kind': kind}
        if who is not None:
            e['who'] = who
        e.update(extra)
        self.events.append(e)

    def _events(self, now):
        f = self.field
        prev = self._prev or {s: (None, None, False, False) for s in now}
        prevBall = self.ball[-2] if len(self.ball) > 1 else None
        for s, (eng, wrap, down, regather) in now.items():
            pe, pw, pd, pr = prev.get(s, (None, None, False, False))
            if eng and eng != pe and f.actors[s].side == FS.DEFENSE:
                self.mark('block', eng, on=s)
            if pe and not eng and f.actors[s].side == FS.DEFENSE:
                self.mark('shed', s, off=pe)
            if wrap and not pw:
                self.mark('wrap', s, on=wrap)
            if pw and not wrap and not down:
                self.mark('grip broken', s, off=pw)
            if down and not pd:
                self.mark('on the ground', s)
            # an intent is a report and changes nothing (`field_state.answers`); `test_intent_report.py` holds it to that
            it = f.actors[s].objective.intent(f.actors[s], f)
            if it is not None and self._intent.get(s) != it:
                self._intent[s] = it
                self.mark('intent', s, to=it)
            self._watchJob(s, f.actors[s])
        if self._prev is not None and getattr(self, '_carrier', None) != f.ballCarrier:
            if f.ballCarrier and getattr(f, 'fumble', None) and (f.fumble.get('recoveredBy') == f.ballCarrier):
                pass                              # a scoop: the recovery event already says so
            elif f.ballCarrier and getattr(f, 'kickPlay', False):
                pass                              # a kick tells its own story: the snap, the kick, the fielding
            elif f.ballCarrier and getattr(self, '_pitched', False):
                self.mark('takes pitch', f.ballCarrier)
                self._pitched = False
            elif f.ballCarrier:
                if self._thrown:
                    self.mark('catch', f.ballCarrier, **self.reach(f.ballCarrier))
                    # ...and the defender at the catch point who lost it to him reached for it too
                    pt = getattr(f, 'arrivalPoint', None) or {}
                    for ds in (pt.get('d') or {}):
                        got = self.reach(ds) if ds in f.actors and ds != f.ballCarrier else {}
                        recent = f.clock - self.__dict__.get('_reachedAt', {}).get(ds, -9.0) < REACH_ONCE_SECONDS
                        if got and got.get('gap', 99.0) <= FS.standingCatchReach(f.actors[ds]) and not recent:
                            self.mark('reaches', ds, off=got['off'])      # (one play on the ball is one reach)
                else:
                    self.mark('handoff', f.ballCarrier)
        self._carrier = f.ballCarrier
        # ⚠️ A DEFENDER WHO PLAYED THE BALL AND MISSED IT REACHED FOR IT (owner, 2026-11-01: *"if a player makes a play on a pass,
        # there should be a sprite that shows that, even if they miss the ball altogether"*): his missed hands in flight
        # (`initiative._reachInFlight`, `missedReaches`), at the moment the ball came nearest him
        mrs = getattr(f, 'missedReaches', None) or []
        self._missed = getattr(self, '_missed', 0)
        while self._missed < len(mrs) and mrs[self._missed]['t'] <= f.clock + 1e-9:
            m = mrs[self._missed]
            self._missed += 1
            (bx, by, bz), (dx_, dy_) = m['ball'], m['d']
            sgn = -1.0 if m.get('flipped') else 1.0
            self.mark('reaches', m['who'], off=[round(sgn * (bx - dx_) * 10), round(sgn * (by - dy_) * 10), round(bz * 10)])
            self.__dict__.setdefault('_reachedAt', {})[m['who']] = f.clock
        moves = getattr(f, 'moveLog', [])
        reachOf = getattr(f, 'diveReach', None) or {}
        for i, (carrier, tackler, move) in enumerate(moves[getattr(self, '_moves', 0):], getattr(self, '_moves', 0)):
            if move in ('slide', 'outOfBounds', 'stretch', 'dive for ball', 'goes up', 'dive for the line'):
                self.mark(move, carrier)
            elif move == 'blocked punt':
                self.mark('punt blocked', carrier)
            elif move == 'blocked kick':
                self.mark('fg blocked', carrier)
            elif move in ('kickoff', 'onside kick'):
                self.mark('kick', carrier, how='onside' if move == 'onside kick' else 'kickoff')
            elif move == 'kneels: touchback':
                self.mark('punt touchback', carrier)
            elif move == 'loose ball muffed':
                self.mark('loose muff', carrier)
            elif move == 'kickoff out of bounds':
                self.mark('punt out of bounds', carrier)
            elif move.startswith('kickoff '):
                how = move[8:]
                if how == 'early':
                    self.mark('touched early', carrier)
                elif how in ('fell', 'scoop'):
                    self.mark('recovery', carrier, how=how)
                elif how in ('touchback', 'out'):
                    self.mark('punt touchback' if how == 'touchback' else 'punt out of bounds', carrier)
            elif move in ('fg kick', 'xp kick'):
                self.mark('kick', carrier, how='field goal')
            elif move.startswith('kick '):
                self.mark('fg result', carrier, how=move[5:])
            elif move == 'bad snap':
                self.mark('bad snap', carrier)
            elif move in ('kneel', 'spike'):
                self.mark(move, carrier)
            elif move == 'toss':
                pass                              # the pitch is marked when the ball goes up, below
            elif move == 'toss on the ground':
                self._pitched = False
                self.mark('pitch on the ground', carrier)
            elif move.startswith('blocked '):
                pass                              # how it ended reads off the recovery and the whistle
            elif move.startswith('fake ') and move != 'fake throw':
                self.mark('fake', carrier, how=move[5:])
            elif move == 'fake throw':
                self.mark('throw', carrier)
            elif move.startswith('punt ') or move == 'shank':
                self.mark('kick', carrier, how=move[5:] if move != 'shank' else 'shank')
            elif move in ('fair catch', 'fields it', 'muff', 'touchback', 'downed', 'dead', 'out of bounds'):
                self.mark('punt ' + move, carrier)
            elif move == 'trucked':
                self.mark('trucked', tackler, on=carrier)     # a truck put him on the ground (`field_state.truckHit`)
            elif move in ('missed dive', 'diving tackle', 'trip tackle'):
                # (how much of him reached: a lunge a hand short is drawn as a grab, not a layout, `film_views.html`)
                self.mark(move, tackler, on=carrier, **({'reach': round(float(reachOf[i]), 2)} if i in reachOf else {}))
            elif move in ('pulls up', 'stays down'):
                self.mark(move, carrier, **({'frm': tackler} if tackler else {}))
            elif move in ('step up', 'pocket slide'):
                self.mark(move, carrier, frm=tackler)
            elif move == 'pump fake':
                self.mark('pump fake', carrier, **({'on': tackler} if tackler else {}))   # (`initiative._pumpFake`)
            elif move == 'fake read':
                self.mark('fake read', tackler, on=carrier)      # the covering man read the double move (`_doubleMoveBite`)
            else:
                self.mark('move', carrier, move=move, on=tackler)
        self._moves = len(moves)
        note = getattr(f, 'catchNote', None)
        if note is not None and note is not getattr(self, '_note', None):
            self.mark(note['kind'], note.get('by'), **{k: v for k, v in note.items() if k in ('on', 'how', 'great', 'effort')},
                      **self.handsOn(note),
                      **(self.reach(note['by']) if note['kind'] == 'dropped' and note.get('by') else {}))
            self.rakes(note)
        self._note = note
        air = f.ball is not None
        if air and not getattr(self, '_air', False) and getattr(f, 'tossInFlight', None):
            # a sweep's pitch: the ball is in the air, but it is a run (`field_state.SWEEP_TOSS`)
            self._pitched = True
            self.mark('pitch', 'qb', to=f.tossInFlight)
        elif air and not getattr(self, '_air', False):
            self._thrown = True
            if getattr(f, 'kickPlay', False):
                if f.ball.frm == 'ls':
                    self.mark('snap', 'ls')
            elif not (self.events and self.events[-1]['kind'] == 'spike'):
                self.mark('throw', 'qb')
        self._air = air
        lb = getattr(f, 'looseBall', None)
        fum = getattr(f, 'fumble', None) or {}
        if lb is not None and not getattr(self, '_loose', False):
            self.mark('fumble', fum.get('by'), forcedBy=fum.get('forcedBy'))
        if lb is None and getattr(self, '_loose', False):
            self.mark('recovery', fum.get('recoveredBy'), how=fum.get('recovery'))
        self._loose = lb is not None
        self._prev = now

    def _watchJob(self, s, a):
        """The job he is doing NOW, which a read, a handoff or a release can change mid-play: a
        backer who reads run leaves his hook, a draw's line stops pass-setting, a back releases."""
        live = FS.liveObjective(a) if a.objective else None
        name = type(live).__name__ if live is not None else ''
        read = getattr(a.objective, 'readAs', None)
        key = (name, read)
        first = s not in self._job
        if self._job.get(s) != key:
            self._job[s] = key
            if not first:
                self.mark('job', s, to=name, read=read)
        shows = getattr(a, 'shows', '') or ''
        if self._shows.get(s, shows) and not shows:
            self.mark('disguise off', s, was=self._shows[s])
        self._shows[s] = shows
        lane = getattr(live, 'laneY', None) if isinstance(live, FS.FitGap) and live.fitted else None
        if lane is not None and self._lane.get(s) is None:
            self._lane[s] = lane
            if abs(lane - FS.frontGapY(live.home)) > 0.1:
                self.mark('fit', s, frm=live.home, to=_gapName(lane))

    def _perceive(self):
        """What each man believes about everyone else, at this moment. Deterministic, no RNG."""
        f = self.field
        out = {}
        for s, a in f.actors.items():
            # ⚠️ BUILT HERE, NOT READ OFF `a.picture`: the field clears that the moment a decision
            # is made. A Picture is deterministic per (viewer, target, moment) and touches no
            # state, so building one to look at is the same picture he would have been handed.
            pic = FS.Picture(f, a)
            seen = []
            for o in pic.everyone():
                if o.slot == s:
                    continue
                seen.extend((self._idx(o.slot), round(f.realX(o.x) * 10), round(f.realY(o.y) * 10)))
            out[s] = seen
        self.perception[len(self.frames) - 1] = out

    def payload(self, meta):
        # how the play ended, from the engine (`initiative.carryUntilDown`): who had it, why the whistle blew, who brought
        # him down and who had hands on him. Without it the page guesses the tackle from who was near the man.
        w = getattr(self.field, 'whistle', None)
        if w and not any(e['kind'] == 'whistle' and 'how' in e for e in self.events):
            self.mark('whistle', w['carrier'], how=w['how'], by=w['by'], hands=list(w['hands']))
        prot = getattr(self.field, '_protectionCall', None)
        return dict(meta, slots=self.slots, los=round(self.los * 10), info=self.info,
                    defenseCall=self.defenseCall, protection=dict(prot) if prot else None,
                    hash=round(self.hashY, 2), hangFlag=True,     # frames carry flag 64, off his feet holding on
                    clock=self.clock, frames=(_smooth.smoothFrames(self.frames, self.clock, len(self.slots))
                                              if SMOOTH else self.frames), ball=self.ball,
                    events=self.events,
                    perception={str(k): v for k, v in self.perception.items()})


def _gapName(y):
    return min(FS.FRONT_GAP_LADDER, key=lambda g: abs(FS.frontGapY(g) - y))


def _profile(a):
    """Who he is and what he was given at the snap."""
    keys = ('speed', 'agility', 'power', 'instinct', 'vision', 'discipline', 'creativity',
            'xFactor', 'tackling', 'blocking', 'hands', 'reach')
    live = FS.liveObjective(a) if a.objective else None
    outer = a.objective
    out = {'side': a.side, 'mass': round(a.mass), 'dummy': bool(getattr(a, 'dummy', False)),
           'job': type(live).__name__ if live is not None else '',
           # the wrapper he reads through (ReadPlay, DrawBlock, CheckRelease), when there is one
           'wrap': type(outer).__name__ if outer is not None and outer is not live else '',
           'shows': getattr(a, 'shows', '') or '',
           'gap': getattr(a, 'frontGap', '') or '',
           'man': getattr(live, 'man', None) or None,
           **{k: round(float(getattr(a, k, 80.0)), 1) for k in keys}}
    rp = outer if isinstance(outer, FS.ReadPlay) else None
    if rp is not None:
        out['passJob'] = type(rp.passJob).__name__
        out['runJob'] = type(rp.runJob).__name__
    return out


_TAPE = [None]
_origStep = FS.FieldState.step


def _step(self, *args, **kw):
    tape = _TAPE[0]
    if tape is not None:
        tape.attach(self)
    out = _origStep(self, *args, **kw)
    if tape is not None and tape.field is self:
        tape.capture()
    return out


FS.FieldState.step = _step
_origCarry = I.carryUntilDown


def _carry(field, *args, **kw):
    """Tape the carry's ends as well as its steps (owner, 2026-10-23, the full-game film: *"it says the pass is complete
    but the ball is shown on the ground and the receiver isnt shown as tackled"*). A catch the tackle lands on in the same
    instant is caught and brought down without the field taking a step, so the film ended on the ball still in the air
    short of him, and nobody holding it: about one catch in a hundred. A frame as the carry starts, with the ball in his
    hands, and one as it ends."""
    tape = _TAPE[0]
    if tape is not None and tape.field is field:
        tape.capture()
    out = _origCarry(field, *args, **kw)
    if tape is not None and tape.field is field:
        tape.capture()
    return out


I.carryUntilDown = _carry
_origPreSnap = FS.FieldState.runPreSnap


def _preSnap(self):
    """Tape the pre-snap motion too (`FieldState.runPreSnap`): the frames run from minus the motion to the snap."""
    tape = _TAPE[0]
    if tape is None:
        return _origPreSnap(self)

    def hook(f, event, who):
        if tape.field is None:
            tape.attach(f)
        elif tape.field is f and event is None:
            tape.capture()
        if event is not None and tape.field is f:
            tape.mark(event, who)

    self.onPreSnapStep = hook
    try:
        return _origPreSnap(self)
    finally:
        self.onPreSnapStep = None


FS.FieldState.runPreSnap = _preSnap


def _drill(kind, seed):
    import drills as _D
    tape = _TAPE[0]
    return _D.play(kind[len('drill'):], seed, mark=tape.mark if tape is not None else None)


def _play(kind, seed):
    """A run, a pass, or a pass with its concept forced (`pass@Name`). A kind ending '-34' is played against a 3-4
    defense (`run-34`, `sweep-34`, `pass-34`, `pass@Name-34`): the team's base and pass-rush fronts become its 3-4.
    A kind ending '-v2' is played under the rebuilt dropback (`field_state.DROPBACK_V2`), so one seed can be watched both
    ways (`pass-v2`, `pass@Name-v2`)."""
    if kind.endswith('-pa'):
        # ⚠️ PLAY-ACTION, THE SAME DROPBACK WITH THE FAKE (`field_state.PLAY_ACTION`): a seed watched both ways
        global _PLAY_ACTION
        was, _PLAY_ACTION = _PLAY_ACTION, True
        try:
            return _play(kind[:-3], seed)
        finally:
            _PLAY_ACTION = was
    if kind.endswith('-v2'):
        was = FS.DROPBACK_V2
        FS.DROPBACK_V2 = True
        try:
            return _play(kind[:-3], seed)
        finally:
            FS.DROPBACK_V2 = was
    if kind.endswith('-34'):
        orig = RC.defenseFront
        RC.defenseFront = lambda sit, expects: RC.schemeFront(orig(sit, expects), "34")
        try:
            return _play(kind[:-3], seed)
        finally:
            RC.defenseFront = orig
    if kind.startswith('drill'):
        return _drill(kind, seed)
    if kind == 'run':
        return runPlay(seed)
    if kind == 'sweep':
        return runPlay(seed, sweep=True)
    if kind == 'goalline':
        return runPlay(seed, goalLine=True)
    if kind == 'sneak':
        return runPlay(seed, sneak=True)
    if kind == 'endaround':
        return endAroundPlay(seed)
    if kind == 'jet':
        return endAroundPlay(seed, motion=True)
    if kind == 'reverse':
        return reversePlay(seed)
    if kind in ('kneel', 'spike'):
        return clockPlay(seed, kind)
    if kind == 'punt':
        return puntPlay(seed)
    if kind == 'fg':
        return fgPlay(seed)
    if kind == 'xp':
        return xpPlay(seed)
    if kind in KO_KINDS:
        return koPlay(seed, onside=kind == 'onside', kind=kind)
    if kind.startswith('fgfake@'):
        return fgPlay(seed, fake=kind.split('@', 1)[1])
    if kind.startswith('fake@'):
        return puntPlay(seed, fake=kind.split('@', 1)[1])
    return passPlay(seed, kind.split('@', 1)[1] if '@' in kind else None)


AFTER_WHISTLE_SECONDS = 1.2     # film past an incompletion or a throwaway (`initiative.FILM_AFTER_WHISTLE`)


def record(kind, seed):
    tape = Tape()
    _TAPE[0] = tape
    I.FILM_AFTER_WHISTLE = AFTER_WHISTLE_SECONDS
    try:
        result, extra = _play(kind, seed)
    finally:
        _TAPE[0] = None
        I.FILM_AFTER_WHISTLE = 0.0
    tape.result = result                          # the whole answer, for its band (`export`)
    # the whistle's frame, when the film ran on past it (`initiative._afterTheWhistle`)
    wc = getattr(tape.field, 'whistleClock', None) if tape.field is not None else None
    whistle = max((i for i, c in enumerate(tape.clock) if c <= wc + 1e-6), default=None) if wc is not None else None
    clean = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in result.items()
             if isinstance(v, (int, float, str, bool, type(None), list))}
    # the whistle: these are decided inside the resolver, so they are read off its answer
    fum = result.get('fumble') or (result.get('carry') or {}).get('fumble')
    for key, what in (('interceptedBy', 'interception'), ('sackedBy', 'sack'),
                      ('tackledBy', 'tackle')):
        if key == 'tackledBy' and fum and fum.get('recovery') != 'scoop':
            continue                              # a fumble ends on the recovery, not on the man who forced it
        if result.get(key):
            tape.mark(what, result[key])
    # a ball that falls incomplete ends the play on the step it arrives, so its note is read at the whistle
    note = getattr(tape.field, 'catchNote', None) if tape.field is not None else None
    if note is not None and note is not getattr(tape, '_note', None):
        extra = {k: v for k, v in note.items() if k in ('on', 'how', 'great', 'effort')}
        if note['kind'] == 'dropped' and note.get('by'):
            extra.update(tape.reach(note['by']))          # his hands got there: draw them on the ball he lost
        else:
            extra.update(tape.handsOn(note))
        tape.mark(note['kind'], note.get('by'), at=whistle, **extra)
        tape.rakes(note)
    if result.get('outcome') == 'throwaway' and whistle is not None:
        tape.mark('throw away', 'qb', at=whistle)
    # a ball fallen on ends the play inside the loose-ball loop, so the tape never sees it go: say so at the whistle
    if fum and not any(e['kind'] == 'recovery' for e in tape.events):
        tape.mark('recovery', fum.get('recoveredBy'), how=fum.get('recovery'))
    return tape, clean, extra


# ── selection ─────────────────────────────────────────────────────────────────
# The skills the Film Room can filter on: what a player DID, read off the field's move log and the catch note. A
# runner's moves (juke, spin, stiff arm, hurdle) are all 'move'. Each is kept in up to `SKILL_PER` extra plays from the
# pool, so a rare one (a stretch at the goal line) is there to look at even when no outcome band happened to keep it.
SKILL_PER = 2
_LOG_SKILLS = {'missed dive', 'diving tackle', 'trip tackle', 'stretch', 'slide', 'step up', 'pocket slide',
               'dive for ball', 'pulls up', 'goes up', 'stays down', 'dive for the line'}
_NOTE_SKILLS = {'catch how', 'pick how', 'broken up', 'dropped'}


def _skillsOf(field):
    out = set()
    for _c, _t, move in getattr(field, 'moveLog', []) or []:
        if move in _LOG_SKILLS:
            out.add(move)
        elif move not in ('outOfBounds', 'kneel', 'spike'):
            out.add('move')
    note = getattr(field, 'catchNote', None)
    if note and note.get('kind') in _NOTE_SKILLS:
        out.add(note['kind'])
    return out


def _withField(play, seed):
    """Run a play untaped and hand back the field it ran on, for its skills."""
    seen = []
    real = FS.FieldState.step

    def step(self, *a, **k):
        if not seen:
            seen.append(self)
        return real(self, *a, **k)

    FS.FieldState.step = step
    try:
        r, x = play(seed)
    finally:
        FS.FieldState.step = real
    return r, x, (_skillsOf(seen[0]) if seen else set())


def choose(pool, per, base, kinds=None):
    """Run `pool` plays of each kind untaped, bucket them, keep up to `per` of each bucket -- and up to
    `SKILL_PER` more of each skill nobody's bucket kept. `kinds`: only these (the Drill Room's full plays)."""
    picked = []
    counts = {}
    for kind, play, band in (('run', runPlay, lambda r: 'fumble' if r.get('fumble') else runBand(r['yards'])),
                             ('pass', passPlay, passBand), ('punt', puntPlay, puntBand), ('ko', koPlay, koBand),
                             ('fg', fgPlay, fgBand)):
        if kinds is not None and kind not in kinds:
            continue
        buckets = {}
        skills = {}
        # a punt is a long play; a quarter of the pool is plenty to fill its bands
        for i in range(pool if kind not in ('punt', 'fg', 'ko') else max(40, pool // 4)):
            seed = base + i
            r, _x, sk = _withField(play, seed)
            b = band(r)
            counts[(kind, b)] = counts.get((kind, b), 0) + 1
            if len(buckets.setdefault(b, [])) < per:
                buckets[b].append(seed)
            for k in sk:
                skills.setdefault(k, []).append((b, seed))
        kept = {s for seeds in buckets.values() for s in seeds}
        for b, seeds in buckets.items():
            picked.extend((kind, b, s) for s in seeds)
        for k, found in skills.items():
            have = sum(1 for _b, sd in found if sd in kept)
            for b, sd in found:
                if have >= SKILL_PER:
                    break
                if sd not in kept:
                    picked.append((kind, b, sd))
                    kept.add(sd)
                    have += 1
    return picked, counts


def export(pool=400, per=4, base=1000, check=False, also=()):
    """The viewer's whole document: the kept plays, taped, plus how often each outcome came up.

    `also` is `(kind, seed)` pairs taped whatever band they land in -- the plays someone asked about,
    which a change to the engine can move out of the bucket that first showed them."""
    picked, counts = choose(pool, per, base)
    have = {(k, sd) for k, _b, sd in picked}
    for kind, seed in also:
        if (kind, seed) not in have:
            r, _x = _play(kind, seed)
            picked.append((kind, _bandFor(kind, r), seed))
    plays = []
    for kind, band, seed in picked:
        tape, result, extra = record(kind, seed)
        # ⚠️ LABELLED BY THE RUN THAT WAS FILMED (owner, 2026-10-15, seed 20261035: *"labeled incomplete but it looks like
        # the catch is made"*). The band came from the untaped run that picked the play, and the taped run can differ
        # (`check` measures it): the film showed a catch under an "incomplete" label.
        band = _bandFor(kind, getattr(tape, 'result', None) or result)
        if check:
            again, _x = _play(kind, seed)
            same = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in again.items()
                    if k in result}
            assert same == result, (kind, seed, 'replay diverged')
        base_ = kind.replace('-v2', '').replace('-34', '')
        plays.append(tape.payload({'kind': base_ if base_ in ('run', 'punt', 'fg', 'ko') else 'run' if base_ in ('sweep', 'goalline', 'sneak', 'endaround', 'jet', 'reverse') else 'fg' if kind == 'xp' or kind.startswith('fgfake@')
                                   else 'ko' if kind in KO_KINDS
                                   else 'clock' if kind in ('kneel', 'spike')
                                   else 'punt' if kind.startswith('fake@')
                                   else 'pass', 'band': band,
                                   'seed': seed, 'result': result,
                                   **({'variant': 'new dropback'} if kind.endswith('-v2') else {}),
                                   **({'forced': base_.split('@', 1)[1]} if '@' in base_ else {}),
                                   **extra}))
    return {'v': 2, 'step': FS.STEP_SECONDS, 'pool': pool,
            'gaps': [[g, FS.frontGapY(g)] for g in FS.FRONT_GAP_LADDER],
            'counts': [{'kind': k, 'band': b, 'n': n} for (k, b), n in sorted(counts.items())],
            'plays': plays}


# ⚠️ FULL PLAYS IN THE DRILL ROOM (owner, 2026-10-14: *"update the drill room with plays that include all the changes we've
# made"*): a small pool of full passes and runs beside the drills, chosen the Film Room's way (`choose`, up to
# DRILL_ROOM_PER of each outcome), so every skill the field now hands out is on tape together.
DRILL_ROOM_POOL = 60
DRILL_ROOM_PER = 2


def exportDrills(fullPool=DRILL_ROOM_POOL, fullPer=DRILL_ROOM_PER, base=1000):
    """Every drill, taped, and a pool of full passes and runs: the Drill Room's document (`tools/viewer/drills.py`)."""
    import drills as _D
    plays, counts = [], {}
    for name, i in _D.allDrills():
        tape, result, extra = record('drill' + name, i)
        band = result['outcome']
        counts[('drill', band)] = counts.get(('drill', band), 0) + 1
        plays.append(tape.payload({'kind': 'drill', 'band': band, 'seed': i, 'result': result, **extra}))
    if fullPool:
        picked, full = choose(fullPool, fullPer, base, kinds=('run', 'pass'))
        counts.update(full)
        for kind, band, seed in picked:
            tape, result, extra = record(kind, seed)
            plays.append(tape.payload({'kind': kind, 'band': band, 'seed': seed, 'result': result, **extra}))
    return {'v': 2, 'step': FS.STEP_SECONDS, 'pool': len(plays), 'drills': True,
            'gaps': [[g, FS.frontGapY(g)] for g in FS.FRONT_GAP_LADDER],
            'counts': [{'kind': k, 'band': b, 'n': n} for (k, b), n in sorted(counts.items())],
            'plays': plays}


def options(args):
    get = lambda flag, d: int(args[args.index(flag) + 1]) if flag in args else d
    also = []
    if '--also' in args:                     # --also run:1127,run:1178,pass@RBScreen:3
        for tok in args[args.index('--also') + 1].split(','):
            kind, seed = tok.rsplit(':', 1)
            also.append((kind, int(seed)))
    global SMOOTH
    SMOOTH = '--raw' not in args
    return dict(pool=get('--pool', 400), per=get('--per', 4), base=get('--seed', 1000),
                check='--check' in args, also=also)


def main():
    args = sys.argv[1:]
    out = next((a for a in args if a.endswith('.json')), os.path.join(HERE, 'plays.json'))
    doc = export(**options(args))
    with open(out, 'w') as fh:
        json.dump(doc, fh, separators=(',', ':'))
    print(f"{len(doc['plays'])} plays -> {out} ({os.path.getsize(out) / 1e6:.1f} MB)")


if __name__ == '__main__':
    main()
