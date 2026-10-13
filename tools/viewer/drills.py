"""Drills: one skill on open grass, the way players train it -- a test bed for the body and the skills, never part of
the game (owner, 2026-10-08: *"purely a test bed to make sure the skills and behaviors we're modeling look right"*).

Each drill is a tiny field stepped by the engine's own physics, so the Film Room tapes it like any play. Balance is
switched on inside a drill (`field_state.BALANCE_ENABLED`) and restored after.

  cut   -- a runner at speed reaches a cone and cuts, at 30 to 150 degrees, at three push levels and three entry speeds
           (4, 6, 8 yd/s), held to the cone so the cut happens at that speed.
           The careful man (push 0.85) turns wider and keeps his feet; the aggressive one turns tighter and risks them.
  flip  -- a corner backpedals with his hips held on the receiver, who runs a go, a post or a comeback; once the
           receiver is on him the corner opens his hips and runs. Three push levels, two backpedal speeds.

Each returns `(result, extra)` the way `export._play` does: `result['outcome']` is the band (clean / slip / fall) and
`extra['balance']` is every man's imbalance by frame, for the meter ring the page draws."""
import math

import field_state as FS

CUT_ANGLES = (30, 45, 60, 90, 120, 150)
PUSHES = (0.85, 0.95, 1.0)
CUT_ENTRY = (4.0, 6.0, 8.0)       # held to the cone (`Actor.chosenSpeed`), so the cut happens at this speed
# HOW he cuts. 'round': reaches the cone at speed and turns on his grip -- an arc of radius speed^2 / grip, the engine's
# steering today. 'plant': brakes into the cone to the speed at which the turn takes CUT_TURN_SECONDS on his grip --
# `grip x seconds / angle` -- then drives out. So a gentle cut keeps its speed and a hard one sinks deep.
# ⚠️ GROUNDED, BOTH WAYS (`tools/nfl_reference/bdb_route_breaks.py`, four weeks of labelled routes): receivers keep
# ~100% of their speed through 35-55 deg breaks, 90% at 55-75, 73% at 75-105, 43% at 105-135, and nearly stop past
# 135; the rule gives 6.1 / 4.6 / 3.1 / 2.3 yd/s at 45 / 60 / 90 / 120 deg against the measured 5.6 / 4.7 / 3.5 / 1.9.
# And 0.6 s is not fitted to that: it is the p99 unbroken spell real players hold above 85% of their limit
# (`bdb_envelope.py`) -- a cut is planned to fit inside what the feet will hold. (A first version planted every cut
# at 2 yd/s, and a 45 deg cut from 6 sank to half speed for nothing.)
# ⚠️ How late he brakes and how long a turn he allows himself is TECHNIQUE -- the route-running / carrying skill's
# choice, which this drill fixes at the league's measured behaviour.
CUT_TECHNIQUES = ('round', 'plant')
CUT_TURN_SECONDS = 0.6
FLIP_ROUTES = ('go', 'post', 'comeback')
FLIP_BACKPEDAL = (2.5, 4.0)
CUT_SECONDS = 3.5
FLIP_SECONDS = 4.0


class HoldHips(FS.Objective):
    """A drill's only job for a defender: keep his hips where the drill says until it lets go of them."""

    def __init__(self, face):
        self.face = face
        self.held = True

    def facing(self, a, field, at):
        return self.face if self.held else None

    def target(self, a, field, at):
        return None

    def intent(self, a, field):
        return 'backpedal' if self.held else 'turn and run'


# ⚠️ TRIMMED TO WHAT THE CARRY SKILL DOES (owner, 2026-10-08: *"we dont need all of those cut drills in there, just one
# per speed and angle is fine"*): the planted cut at the skill's push. The rounded cut and the other push levels made
# their point (a hard cut at speed slips; a planted one keeps its feet) and stay available through these constants.
CUT_SHOWN = (('plant',), (0.95,))     # (techniques, pushes) the Drill Room shows


def cutConfigs():
    techs, pushes = CUT_SHOWN
    return [(ang, push, entry, tech) for tech in techs for entry in CUT_ENTRY for ang in CUT_ANGLES for push in pushes]


FLIP_PUSHES = (0.95,)                 # one push level: the three showed the same thing (the corner keeps his feet)


def flipConfigs():
    return [(route, push, bp) for route in FLIP_ROUTES for bp in FLIP_BACKPEDAL for push in FLIP_PUSHES]


def _launch(a, vx, vy, face=None):
    a.vxs, a.vys = vx, vy
    a.currentSpeed = math.hypot(vx, vy)
    sp = a.currentSpeed
    if face is not None:
        a.fx, a.fy = face
    elif sp > 1e-6:
        a.fx, a.fy = vx / sp, vy / sp


def _run(f, seconds, targetsOf, mark, watch):
    """Step the drill field, recording every man's imbalance and marking each slip and fall as it happens."""
    balance = {s: [round(100 * a.imbalance)] for s, a in f.actors.items()}
    seen = {s: (a.slips, a.falls) for s, a in f.actors.items()}
    peak = {s: 0.0 for s in f.actors}
    while f.clock < seconds:
        f.step(targets=targetsOf())
        watch()
        for s, a in f.actors.items():
            balance[s].append(round(100 * a.imbalance))
            peak[s] = max(peak[s], a.imbalance)
            sl, fa = seen[s]
            if a.slips > sl and mark:
                mark('slip', s)
            if a.falls > fa and mark:
                mark('fall', s)
            seen[s] = (a.slips, a.falls)
    return balance, peak


def _outcome(a):
    return 'fall' if a.falls else 'slip' if a.slips else 'clean'


def cutDrill(i, mark=None):
    ang, push, entry, tech = cutConfigs()[i % len(cutConfigs())]
    was = FS.BALANCE_ENABLED
    FS.BALANCE_ENABLED = True
    try:
        f = FS.FieldState(30.0)
        f.addActor('rb', FS.OFFENSE, 34.0, 0.0, {'agility': 80.0, 'power': 80.0}, speed=85.0)
        a = f.get('rb')
        _launch(a, entry, 0.0)
        a.push = push
        a.chosenSpeed = entry                         # held at the entry speed until the cone
        cone = (40.0, 0.0)
        r = math.radians(ang)
        cut = (cone[0] + 25.0 * math.cos(r), cone[1] + 25.0 * math.sin(r))
        state = {'cut': None}

        def targets():
            if tech == 'plant' and state['cut'] is None:
                # brake so he arrives at the cone at PLANT_SPEED: the fastest he can be going at this distance and
                # still get there, on the grip he is willing to use
                d = max(0.0, cone[0] - 0.3 - a.x)              # to where the cut starts
                g = FS.gripAt(a.agility, a.currentSpeed) * a.push
                plant = min(entry, g * CUT_TURN_SECONDS / math.radians(ang))
                state['plantSpeed'] = plant
                a.chosenSpeed = min(entry, math.sqrt(plant ** 2 + 2.0 * g * d))
            if state['cut'] is None and a.x >= cone[0] - 0.3:
                state['cut'] = f.clock
                state['speedAtCut'] = a.currentSpeed
                a.chosenSpeed = None                  # then flat out, as the engine's steering asks today
            return {'rb': cut if state['cut'] is not None else (cone[0] + 10.0, 0.0)}

        balance, peak = _run(f, CUT_SECONDS, targets, mark, lambda: None)
        # how tight the cut was: the furthest he ran past the cone along his old line
        result = {'drill': 'cut', 'angle': ang, 'push': push, 'entry': entry, 'technique': tech, 'outcome': _outcome(a),
                  'slips': a.slips, 'falls': a.falls, 'peak': round(peak['rb'], 2), 'seconds': round(f.clock, 2),
                  'cutAt': round(state['cut'], 2) if state['cut'] is not None else None, 'who': 'rb',
                  'speedAtCut': round(state.get('speedAtCut', 0.0), 2)}
        return result, {'balance': balance, 'cones': [list(cone)]}
    finally:
        FS.BALANCE_ENABLED = was


def flipDrill(i, mark=None):
    route, push, bp = flipConfigs()[i % len(flipConfigs())]
    was = FS.BALANCE_ENABLED
    FS.BALANCE_ENABLED = True
    try:
        f = FS.FieldState(30.0)
        # ⚠️ OUTSIDE LEVERAGE: the corner shades a yard outside him (+y is the sideline), as man coverage lines up. With
        # the corner head-up and the receiver a yard and a half outside, an inside break ran straight through the
        # corner's body -- 0.7 s of the two pressed together on the post and the comeback, the receiver slowed to 1.8
        f.addActor('cb1', FS.DEFENSE, 40.0, 1.0, {'agility': 80.0, 'power': 75.0}, speed=88.0)
        f.addActor('wr1', FS.OFFENSE, 32.0, 0.0, {'agility': 80.0, 'power': 75.0}, speed=88.0)
        cb, wr = f.get('cb1'), f.get('wr1')
        _launch(cb, bp, 0.0, face=(-1.0, 0.0))            # backpedalling, eyes on the receiver
        _launch(wr, 7.5, 0.0)
        cb.push, wr.push = push, BALANCE_SAFE_WR
        cb.objective = HoldHips((-1.0, 0.0))
        cb.faceWant = (-1.0, 0.0)
        state = {'flip': None, 'break': None}

        def wrTarget():
            if route == 'go':
                return (75.0, 0.0)
            if route == 'post':
                if state['break'] is None and wr.x >= cb.x - 2.0:
                    state['break'] = f.clock
                return (75.0, -15.5) if state['break'] is not None else (75.0, 0.0)
            if state['break'] is None and wr.x >= 52.0:
                state['break'] = f.clock
            return (48.0, 4.0) if state['break'] is not None else (75.0, 0.0)

        def targets():
            if state['flip'] is None and wr.x >= cb.x - 1.0:
                state['flip'] = f.clock
                cb.objective.held = False
            if state['flip'] is None:
                aim = (cb.x + 6.0, 1.0)                     # keep backpedalling, square to him, on his outside
            else:
                aim = (wr.x + wr.vxs * 0.4, wr.y + wr.vys * 0.4)
                # ⚠️ PLAY HIS HIP, NOT HIS BODY: close to him, aim a yard off his shoulder on the corner's own side --
                # aimed at the man himself, a trailing corner runs into him on any route that turns back
                dx, dy = cb.x - wr.x, cb.y - wr.y
                n = math.hypot(dx, dy)
                if n < 2.5 and n > 1e-6:
                    aim = (aim[0] + dx / n * 1.0, aim[1] + dy / n * 1.0)
            return {'cb1': aim, 'wr1': wrTarget()}

        balance, peak = _run(f, FLIP_SECONDS, targets, mark, lambda: None)
        result = {'drill': 'flip', 'route': route, 'push': push, 'backpedal': bp, 'outcome': _outcome(cb),
                  'slips': cb.slips, 'falls': cb.falls, 'peak': round(peak['cb1'], 2), 'seconds': round(f.clock, 2),
                  'flipAt': round(state['flip'], 2) if state['flip'] is not None else None,
                  'breakAt': round(state['break'], 2) if state['break'] is not None else None,
                  'separation': round(math.hypot(wr.x - cb.x, wr.y - cb.y), 2), 'who': 'cb1'}
        return result, {'balance': balance}
    finally:
        FS.BALANCE_ENABLED = was


BALANCE_SAFE_WR = 0.85     # the receiver runs his route inside his limit, so the drill is about the corner


# ── the trailing drill: staying with a man who stops, comes back, or cuts (2026-10-13) ───────────────────────────────
# A movement a position needs is trained as a movement first (`docs/PLAYER_SKILLS_DESIGN.md`). A man-coverage corner on
# his man's hip -- the follow corner (`football_skills.CoverFollow`), already turned and running with him -- against a
# leader who runs straight at `TRAIL_SPEEDS` and at `TRAIL_EVENT_AT` stops, comes back, or cuts toward or away from the
# follower's side. What it measures is the follower: how long until he has turned half as far as his man on a cut (the
# NFL's man corners: 0.1-0.2 s, `bdb2026_break_reaction`), how long until he has shed half his speed on a stop, how far
# past his man he runs, and how far apart they are 0.5 and 1.0 s after it. No ball, no passer.
TRAIL_SPEEDS = (5.0, 7.0)
TRAIL_EVENTS = ('stop', 'comeback', 'cut45 toward', 'cut45 away', 'cut90 toward', 'cut90 away')
TRAIL_EVENT_AT = 1.0
TRAIL_SECONDS = 2.6


def trailConfigs():
    return [(ev, sp) for sp in TRAIL_SPEEDS for ev in TRAIL_EVENTS]


def trailDrill(i, mark=None):
    import football_skills as K
    ev, spd = trailConfigs()[i % len(trailConfigs())]
    was = FS.BALANCE_ENABLED
    FS.BALANCE_ENABLED = True
    try:
        f = FS.FieldState(30.0)
        side = 1.0                                         # the follower trails on the +y side of his man
        f.addActor('wr1', FS.OFFENSE, 35.0, 0.0, {'agility': 80.0, 'power': 75.0}, speed=88.0)
        f.addActor('cb1', FS.DEFENSE, 35.0 - FS.MAN_TRAIL_YARDS, side * FS.MAN_HIP_YARDS,
                   {'agility': 80.0, 'power': 75.0}, speed=88.0)
        wr, cb = f.get('wr1'), f.get('cb1')
        _launch(wr, spd, 0.0)
        _launch(cb, spd, 0.0, face=(1.0, 0.0))             # turned, running with him
        wr.push, cb.push = BALANCE_SAFE_WR, 0.85
        cb.technique = 'press'
        obj = K.CoverFollow(mark='wr1')
        obj.cushion0, obj.runFrom, obj.side, obj.opened = 0.0, wr.x, side, True
        cb.objective = obj
        state = {'event': None}
        track = []
        nxt = [0.0]
        toward = 'toward' in ev
        deg = 45.0 if '45' in ev else 90.0
        sgn = side if toward else -side

        def wrTarget():
            t = f.clock
            if state['event'] is None and t >= TRAIL_EVENT_AT - 1e-9:
                state['event'] = t
                state['at'] = (wr.x, wr.y)
                if mark:
                    mark(ev, 'wr1')
            if state['event'] is None:
                wr.chosenSpeed = spd
                return (wr.x + 20.0, 0.0)
            if ev in ('stop', 'comeback'):
                if ev == 'comeback' and math.hypot(wr.vxs, wr.vys) < 0.5:
                    state['back'] = True
                if state.get('back'):
                    wr.chosenSpeed = 4.0
                    return (wr.x - 20.0, wr.y + 20.0)       # back toward the line, outside, at 45 deg
                wr.chosenSpeed = 0.0
                return (wr.x + 1.0, wr.y)
            wr.chosenSpeed = spd
            r = math.radians(deg) * sgn
            ax, ay = state['at']
            return (ax + 30.0 * math.cos(r), ay + 30.0 * math.sin(r))

        def watch():
            if f.clock + 1e-9 >= nxt[0]:
                track.append((f.clock, wr.x, wr.y, wr.vxs, wr.vys, cb.x, cb.y, cb.vxs, cb.vys))
                nxt[0] += 0.05

        balance, peak = _run(f, TRAIL_SECONDS, lambda: {'wr1': wrTarget()}, mark, watch)
        t0 = state['event']
        hd = lambda vx, vy: math.atan2(vy, vx)
        before = [x for x in track if x[0] <= t0]
        after = [x for x in track if x[0] > t0]
        res = {'drill': 'trail', 'event': ev, 'speed': spd, 'who': 'cb1', 'outcome': _outcome(cb), 'slips': cb.slips,
               'falls': cb.falls, 'peak': round(peak['cb1'], 2), 'eventAt': round(t0, 2), 'seconds': round(f.clock, 2)}
        sepAt = lambda dt: next((math.hypot(x[1] - x[5], x[2] - x[6]) for x in track if x[0] >= t0 + dt), None)
        res['sep0'] = round(sepAt(0.0), 2)
        res['sep05'] = round(sepAt(0.5), 2) if sepAt(0.5) is not None else None
        res['sep10'] = round(sepAt(1.0), 2) if sepAt(1.0) is not None else None
        if ev.startswith('cut'):
            # the leader's turn, and when the follower has made half of it, the way it went
            lead = next((x[0] for x in after if abs(math.degrees(hd(x[3], x[4]))) >= 0.5 * deg), None)
            foll = next((x[0] for x in after if math.degrees(hd(x[7], x[8])) * sgn >= 0.5 * deg), None)
            res['leaderHalf'] = round(lead - t0, 2) if lead is not None else None
            res['lag'] = round(foll - lead, 2) if (lead is not None and foll is not None) else None
        else:
            stopT = next((x[0] for x in after if math.hypot(x[3], x[4]) < 1.5), None)
            v0 = math.hypot(before[-1][7], before[-1][8]) if before else spd
            half = next((x[0] for x in after if x[7] <= 0.5 * v0), None)
            res['leaderStopped'] = round(stopT - t0, 2) if stopT is not None else None
            res['lag'] = round(half - stopT, 2) if (half is not None and stopT is not None) else None
            res['overrun'] = round(max(x[5] - x[1] for x in after), 2)
        return res, {'balance': balance}
    finally:
        FS.BALANCE_ENABLED = was

# ── backpedal and drive: the off corner's plant, the movement alone (2026-10-13) ────────────────────────────────────
# A movement a position needs is trained as a movement first (`docs/PLAYER_SKILLS_DESIGN.md`). An off corner on a stop
# has to come out of his backpedal and drive forward, and in the man drill he was still giving ground at the stop and
# came forward late (0.83 yd/s, 0.3 s after it; NFL 0.18, 0.1) -- read and plant together. This takes the read out: a
# corner backpedalling square at a set speed is TOLD to drive at `BACKPEDAL_CUE`, and is measured the way the NFL's off
# corners are (`bdb2026_backpedal_drive.plant`: from where he starts to brake, how long until he has stopped giving
# ground and until he drives, and how hard he brakes). The NFL's: 0.6 s to stopped, 0.8-0.9 to driving, braking
# 4.6 / 5.6 / 6.8 / 7.9 yd/s^2 from a 1.5 / 2.5 / 3.5 / 4.6 yd/s backpedal.
BACKPEDAL_SPEEDS = (1.5, 2.5, 3.5, 4.5)   # the NFL's bands, their medians
BACKPEDAL_PUSHES = (0.85, 0.95)
BACKPEDAL_CUE = 0.8                        # s: settled in his backpedal, then told to drive
BACKPEDAL_SECONDS = 2.6


def backpedalConfigs():
    return [(bp, push) for push in BACKPEDAL_PUSHES for bp in BACKPEDAL_SPEEDS]


def backpedalDrill(i, mark=None):
    import os, sys
    ref = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'nfl_reference')
    if ref not in sys.path:
        sys.path.insert(0, ref)
    import bdb2026_backpedal_drive as BD
    bp, push = backpedalConfigs()[i % len(backpedalConfigs())]
    was = FS.BALANCE_ENABLED
    FS.BALANCE_ENABLED = True
    try:
        f = FS.FieldState(30.0)
        f.addActor('cb1', FS.DEFENSE, 37.0, 0.0, {'agility': 80.0, 'power': 75.0}, speed=88.0)
        cb = f.get('cb1')
        _launch(cb, bp, 0.0, face=(-1.0, 0.0))            # backpedalling, square to the line
        cb.push = push
        cb.objective = HoldHips((-1.0, 0.0))               # a plant keeps him square: his hips never open
        cb.faceWant = (-1.0, 0.0)
        cb.chosenSpeed = bp
        state = {'cue': None}
        downs = []
        nxt = [0.0]

        def targets():
            if state['cue'] is None and f.clock >= BACKPEDAL_CUE - 1e-9:
                state['cue'] = f.clock
                cb.chosenSpeed = None                      # drive: as hard as he is willing to push
                if mark:
                    mark('drive', 'cb1')
            if state['cue'] is None:
                return {'cb1': (cb.x + 6.0, 0.0)}           # keep backpedalling
            return {'cb1': (cb.x - 15.0, 0.0)}              # come forward

        def watch():
            if f.clock + 1e-9 >= nxt[0]:
                downs.append(cb.x - f.los)
                nxt[0] += BD.DT

        balance, peak = _run(f, BACKPEDAL_SECONDS, targets, mark, watch)
        m = BD.plant(downs, fromFrame=1) or {}
        # the brake and the drive apart: his braking rate to a stop, then how long from stopped to driving
        if m:
            m['brake'] = m['back'] / max(BD.DT, m['toStop'])
            m['stopToDrive'] = m['toDrive'] - m['toStop']
        keep = ('back', 'toStop', 'toDrive', 'brake', 'stopToDrive', 'driveSpeed')
        result = {'drill': 'backpedal', 'backpedal': bp, 'push': push, 'outcome': _outcome(cb), 'slips': cb.slips,
                  'falls': cb.falls, 'peak': round(peak['cb1'], 2), 'seconds': round(f.clock, 2), 'who': 'cb1',
                  'cueAt': round(state['cue'], 2) if state['cue'] is not None else None,
                  **{k: round(m[k], 2) for k in keep if k in m}}
        return result, {'balance': balance}
    finally:
        FS.BALANCE_ENABLED = was


# ── the open-field tackle: one carrier, one tackler, open grass ─────────────────────────────────────────────────────
# The classic 1-on-1. The carrier has it in space at a speed; the tackler starts some yards off him at an angle --
# ahead (head-on), off his shoulder, or level with him from the side -- standing, square to him. Both run the
# ENGINE'S CURRENT behaviour (`CarryTheBall` in the open field, `PursueBall`), the tackle decided each step by the
# engine's own contest (`contestCarrier` / `holdCarrier`), so this is the picture the Carry and Tackle skills are
# built against. Value (`value.expectedYards`) is read along the way: what the carrier's best line was worth, and
# which line it was.
# ⚠️ EVERY SETUP MUST BE MAKEABLE (owner: *"some of the tackle drills are impossible for the defender to make the
# tackle, they start from too far away"*). Checked with the forecast: from the side (90 deg or more) a tackler level
# with an equal-speed runner who is already going never reaches him, standing or moving, at any distance. With the
# tackler already moving toward the carrier's lane -- as a defender in a play is -- every head-on to 45 deg setup is
# reachable in 0.4-1.3 s. Each rep records that soonest reach (`result['reachBy']`).
TACKLE_DISTANCE = (5.0, 8.0, 12.0)
TACKLE_ANGLE = (0, 30, 45)          # where the tackler starts, degrees off the carrier's line (0 = straight ahead)
TACKLER_START_SPEED = 4.0           # he is already moving, toward the carrier's lane a second ahead of him
TACKLE_CARRIER_SPEED = (5.0, 7.0)
# ⚠️ ON A FIELD WITH A SIDELINE (owner, 2026-10-09: *"add a sideline to the tackle drill"*). In open grass the runner turned
# away from a lone defender twice as sharply as the NFL's (~40 deg against 21-27 in the first second) and the defender
# got a hand on him 2 of 6 from five yards against the NFL's 63-70% -- with the whole field his to use, running around
# the man was simply right. A real lone defender plays a runner with a sideline on the side he is not covering: in the
# NFL's lone-defender approaches it sits a median 12.8 yd away on the escape side (p25 7.6, p75 16.7;
# `bdb_one_on_one.py`). So the runner starts that far inside it, the defender on the field side of him.
TACKLE_SIDELINE_YARDS = 12.0
TACKLE_SECONDS = 5.0
# ⚠️ ONLY THE CARRY SKILL NOW (owner: clean out the drills not using the new carry model). The engine's CarryTheBall
# was the before picture; 'engine' still runs it if added back here.
TACKLE_CARRIERS = ('skill',)
# ⚠️ ONLY THE SKILLS WHERE A SKILL IS BUILT (owner, 2026-10-08: *"I'm only interested in seeing drills for the skills
# we're modeling. if we dont have a skill build yet then using the existing one is fine"*). Carry and Tackle both
# exist, so the drills are Carry against Tackle; 'engine' (CarryTheBall / PursueBall) still runs if added back.
TACKLE_TACKLERS = ('skill',)
VALUE_EVERY = 4                     # steps between value reads (a quarter second)


def tackleConfigs():
    # tackler outermost, so the reps that existed before the Tackle skill keep their seeds
    return [(dist, ang, spd, who, tk) for tk in TACKLE_TACKLERS for who in TACKLE_CARRIERS for spd in TACKLE_CARRIER_SPEED
            for dist in TACKLE_DISTANCE for ang in TACKLE_ANGLE]


def tackleDrill(i, mark=None):
    import random
    dist, ang, spd, who, tk = tackleConfigs()[i % len(tackleConfigs())]
    per = len(TACKLE_CARRIER_SPEED) * len(TACKLE_DISTANCE) * len(TACKLE_ANGLE)
    rng = random.Random(1000 + (i % per))       # the same dice for every pairing of the same setup
    return tackleRep(dist, ang, spd, rng, mark=mark, who=who, tk=tk)


# ── the tackle drill, widened: a measurement sample (owner, 2026-10-09: *"ok try widening the tackle drill"*) ──────────
# Six reps a distance cannot tell a weak tackler from a normal one: at the NFL's ~57% a defender comes up with 7 or fewer
# of 18 about one time in eight. The sample draws reps across the ranges the NFL's lone-defender approaches span
# (`bdb_one_on_one.py`): distance within a yard of 5 / 8 / 12, angle off the runner's line 0-55 deg, the runner at
# 4-7 yd/s (the NFL's p50 at that frame is 4.5-6), the defender already moving at 2-5, the sideline on the escape side
# 7.6-16.7 yd away (the NFL's p25-p75), and both men's ratings across the league's rostered p10-p90 (65-93). Each rep
# has its own dice. Not shown in the Drill Room -- a measurement, not a film.
TACKLE_SAMPLE_DISTANCES = (5.0, 8.0, 12.0)


def tackleSampleConfig(k):
    """The kth rep of the widened sample: (dist, ang, spd, rbAttrs, rbSpeed, tkAttrs, tkSpeed, tkStart, sideline)."""
    import random
    r = random.Random(77000 + k)
    dist = TACKLE_SAMPLE_DISTANCES[k % len(TACKLE_SAMPLE_DISTANCES)] + r.uniform(-1.0, 1.0)
    rating = lambda: r.uniform(65.0, 93.0)
    rbA = {'agility': rating(), 'power': rating()}
    tkA = {'agility': rating(), 'power': rating(), 'tackling': rating()}
    return (dist, r.uniform(0.0, 55.0), r.uniform(4.0, 7.0), rbA, rating(), tkA, rating(), r.uniform(2.0, 5.0),
            r.uniform(7.6, 16.7))


def tackleSampleRep(k):
    import random
    dist, ang, spd, rbA, rbS, tkA, tkS, tkStart, side = tackleSampleConfig(k)
    return tackleRep(dist, ang, spd, random.Random(91000 + k), rbAttrs=rbA, rbSpeed=rbS, tkAttrs=tkA, tkSpeed=tkS,
                     tkStart=tkStart, sideline=side)


def tackleRep(dist, ang, spd, rng, mark=None, who='skill', tk='skill', rbAttrs=None, rbSpeed=85.0, tkAttrs=None,
              tkSpeed=86.0, tkStart=None, sideline=None):
    """One tackle-drill rep: the carrier at `spd` yd/s, a lone tackler `dist` yd away `ang` deg off his line, on the
    field side of him, the sideline `sideline` yd away on the other."""
    import value as V
    import football_skills as SK
    rbAttrs = rbAttrs or {'agility': 82.0, 'power': 78.0}
    tkAttrs = tkAttrs or {'agility': 80.0, 'power': 80.0, 'tackling': 80.0}
    tkStart = TACKLER_START_SPEED if tkStart is None else tkStart
    f = FS.FieldState(30.0)
    y0 = -(FS.FIELD_HALF_WIDTH - (TACKLE_SIDELINE_YARDS if sideline is None else sideline))   # the sideline on his escape side
    f.addActor('rb', FS.OFFENSE, 35.0, y0, dict(rbAttrs), speed=rbSpeed)
    r = math.radians(ang)
    tx, ty = 35.0 + dist * math.cos(r), y0 + dist * math.sin(r)
    f.addActor('ss', FS.DEFENSE, tx, ty, dict(tkAttrs), speed=tkSpeed)
    rb, ss = f.get('rb'), f.get('ss')
    _launch(rb, spd, 0.0)
    lx, ly = rb.x + spd * 1.0 - ss.x, y0 - ss.y
    n = math.hypot(lx, ly) or 1.0
    # ⚠️ FACING THE MAN WITH THE BALL (owner, 2026-10-09: *"the defender starts not even looking at the runner and has to
    # spend the first moments orienting themselves"*). His hips took his velocity, and that velocity is toward the
    # runner's lane a second ahead -- mostly SIDEWAYS for a man 30-45 deg off it -- so he started turned up to ~105 deg
    # away from the runner, often with the runner outside his field of view. A defender playing a ball carrier is
    # looking at him; he moves toward the lane with his eyes and hips on the man, as every other drill starts him.
    fx, fy = rb.x - ss.x, rb.y - ss.y
    fn = math.hypot(fx, fy) or 1.0
    _launch(ss, tkStart * lx / n, tkStart * ly / n, face=(fx / fn, fy / fn))
    import forecast as F
    reach0 = 2.0 * FS.BODY_RADIUS + FS.armsOf(getattr(ss, 'reach', 80.0))
    reachBy = F.interceptTime(FS.moverOf(ss, f, reaction=0.0), lambda t: (rb.x + spd * t, 0.0), within=reach0, horizon=4.0)
    f.ballCarrier = 'rb'
    if who == 'skill':
        rb.objective = SK.Carry(goalX=110.0)
        rb.push = SKILL_PUSH
    else:
        rb.objective = FS.CarryTheBall(tookIt=True, committed=True, meshSeconds=0.0, laneY=0.0)   # already has it
        rb.push = FS.BALANCE_SAFE_SHARE              # the engine's carrier never chooses how hard to push
    ss.objective = SK.Tackle(goalX=110.0) if tk == 'skill' else FS.PursueBall()
    ss.push = SKILL_PUSH if tk == 'skill' else FS.BALANCE_SAFE_SHARE
    got = {}

    def contest(before, slice_):
        if got:
            return
        who, _move, _when = FS.contestCarrier(f, rng, before, carrierSlot='rb')
        if who is None:
            who = FS.holdCarrier(f, rng, 'rb', before, f.sliceSeconds)
        if who is not None:
            got['by'] = who
            if mark:
                mark('tackle', who, on='rb')

    was = FS.BALANCE_ENABLED
    FS.BALANCE_ENABLED = who == 'skill' or tk == 'skill'   # a skill chooses how hard to push; the engine's men never have
    fieldV = V.Field(goalX=110.0, halfWidth=FS.FIELD_HALF_WIDTH)
    reach = [2.0 * FS.BODY_RADIUS + FS.armsOf(getattr(ss, 'reach', 80.0))]
    start = V.expectedYards(FS.moverOf(rb, f), [FS.moverOf(ss, f)], fieldV, reaches=reach)[0]
    reads, x0, n = [], rb.x, 0
    closest = math.hypot(rb.x - ss.x, rb.y - ss.y)
    while (not got and abs(rb.y) < FS.FIELD_HALF_WIDTH
           and (f.clock < TACKLE_SECONDS or (f.clock < TACKLE_SECONDS + 3.0 and _beingTackled(f, rb)))):
        if n % VALUE_EVERY == 0:
            best = V.expectedYards(FS.moverOf(rb, f), [FS.moverOf(ss, f)], fieldV, reaches=reach)[0]
            reads.append([n, round(best.heading), round(best.yards, 1)])
        f.step(onStep=contest)
        closest = min(closest, math.hypot(rb.x - ss.x, rb.y - ss.y))
        n += 1
    FS.BALANCE_ENABLED = was
    out = 'tackle' if got else 'out' if abs(rb.y) >= FS.FIELD_HALF_WIDTH else 'missed'
    result = {'drill': 'tackle', 'distance': dist, 'angle': ang, 'speed': spd, 'carrier': who, 'tackler': tk, 'outcome': out,
              'slips': rb.slips, 'falls': rb.falls, 'reachBy': None if reachBy is None else round(reachBy, 2),
              'yards': round(rb.x - x0, 1), 'valueAtStart': round(start.yards, 1), 'bestLineAtStart': start.heading,
              'madeTackle': got.get('by'), 'seconds': round(f.clock, 2), 'who': 'rb',
              'closest': round(closest, 2), 'reached': closest <= 1.0 or bool(got)}
    return result, {'valueReads': reads}


# ── NFL replays: a rep started from a real moment (owner, 2026-10-11) ───────────────────────────────────────────────
# *"it kind of sounds like we're trying to measure something against an incomplete system ... maybe we just need to
# create more situations to measure"*. The drills invent their starts, and an invented start is not the NFL's: the
# widened tackle sample's defender could begin the rep running sideways, its runners came faster and from further off,
# and whenever sim and NFL disagreed nobody could say whether the defender was wrong or the drill was. A replay starts
# from the tracking itself (`tools/nfl_reference/bdb_headon_cut.py --states`): the runner and the defender where they
# were, moving and facing as they were, the real sideline -- and the sim plays it out with its own skills, so each NFL
# outcome has a sim twin from the same moment. The ratings are NOT the NFL's (nothing there is ours to read): every man
# is league-average (`REPLAY_RATING`), so a replay measures the skills, not the roster.
# ⚠️ The states are NFL data: they live under `data/datasets/` (git-excluded) and are never committed.
REPLAY_RATING = 80.0
REPLAY_SECONDS = 5.0


def replayRep(state, mark=None, everyone=False):
    """One NFL moment played out by the sim: the Carry skill against the Tackle skill, one on one -- or, `everyone`,
    with every other defender who was on the field there too, each running the Tackle skill (owner, 2026-10-11: a lone
    NFL defender has nobody within 5 yd, but his teammates are still out there hemming the runner in).
    Returns the outcome, whether THE defender (the one the moment is about) got within a yard and made the tackle (`made`:
    he brought the runner down; `inOn`: he was holding him as he went down, which is what the NFL's play-by-play
    credits -- a shared tackle names every man in it), and
    how far the runner turned over the first 0.5 s (signed away from the side that defender was on, as
    `bdb_headon_cut.py` measures it)."""
    import random
    import football_skills as SK
    r0, s0 = state['rb'], state['ss']
    rng = random.Random(int(state['gameId']) * 10000 + int(state['playId']))
    f = FS.FieldState(max(1.0, r0['x'] - 5.0))
    attrs = {k: REPLAY_RATING for k in ('agility', 'power', 'tackling', 'reach', 'vision', 'instinct', 'discipline')}
    f.addActor('rb', FS.OFFENSE, r0['x'], r0['y'], dict(attrs), speed=REPLAY_RATING)
    f.addActor('ss', FS.DEFENSE, s0['x'], s0['y'], dict(attrs), speed=REPLAY_RATING)
    rb, ss = f.get('rb'), f.get('ss')
    for a, st in ((rb, r0), (ss, s0)):
        face = (st['fx'], st['fy']) if st.get('fx') is not None else None
        _launch(a, st['vx'], st['vy'], face=face)
    f.ballCarrier = 'rb'
    rb.objective = SK.Carry(goalX=FS.GOAL_LINE)
    ss.objective = SK.Tackle(goalX=FS.GOAL_LINE)
    rb.push = ss.push = SKILL_PUSH
    taken = {'ss'}
    for d in (state.get('others') or []) if everyone else []:
        slot = _replaySlot(d.get('position'), taken)
        taken.add(slot)
        f.addActor(slot, FS.DEFENSE, d['x'], d['y'], dict(attrs), speed=REPLAY_RATING)
        o = f.get(slot)
        _launch(o, d['vx'], d['vy'], face=(d['fx'], d['fy']) if d.get('fx') is not None else None)
        o.objective = SK.Tackle(goalX=FS.GOAL_LINE)
        o.push = SKILL_PUSH
    got = {}

    def contest(before, slice_):
        if got:
            return
        who, _move, _when = FS.contestCarrier(f, rng, before, carrierSlot='rb')
        if who is None:
            who = FS.holdCarrier(f, rng, 'rb', before, f.sliceSeconds)
        if who is not None:
            got['by'] = who
            # in on it: everyone holding him as he went down, as the NFL's play-by-play names every man in a shared tackle
            got['inOn'] = {d.slot for d in f.side(FS.DEFENSE) if d.wrapping == 'rb'} | {who}
            if mark:
                mark('tackle', who, on='rb')

    was = FS.BALANCE_ENABLED
    FS.BALANCE_ENABLED = True
    h0 = math.atan2(rb.vys, rb.vxs)
    sp0 = math.hypot(rb.vxs, rb.vys) or 1.0
    away = -1.0 if (rb.vxs / sp0 * (ss.y - rb.y) - rb.vys / sp0 * (ss.x - rb.x)) > 0.0 else 1.0
    turn, x0 = None, rb.x
    closest = math.hypot(rb.x - ss.x, rb.y - ss.y)
    while (not got and abs(rb.y) < FS.FIELD_HALF_WIDTH and rb.x < FS.GOAL_LINE
           and (f.clock < REPLAY_SECONDS or (f.clock < REPLAY_SECONDS + 3.0 and _beingTackled(f, rb)))):
        f.step(onStep=contest)
        closest = min(closest, math.hypot(rb.x - ss.x, rb.y - ss.y))
        if turn is None and f.clock >= 0.5 - 1e-9:
            h1 = math.atan2(rb.vys, rb.vxs)
            turn = math.degrees((h1 - h0 + math.pi) % (2.0 * math.pi) - math.pi) * away
    FS.BALANCE_ENABLED = was
    out = ('tackle' if got else 'out' if abs(rb.y) >= FS.FIELD_HALF_WIDTH else 'touchdown' if rb.x >= FS.GOAL_LINE
           else 'missed')
    # pushed out: the NFL's play-by-play credits the man who drove him out of bounds as the tackler, and from the side or
    # behind that is a quarter of the plays its defender reached -- holding him, or on him, as he went out
    pushedOut = out == 'out' and (ss.wrapping == 'rb' or math.hypot(rb.x - ss.x, rb.y - ss.y) <= 1.0)
    return {'outcome': out, 'reached': closest <= 1.0 or got.get('by') == 'ss', 'closest': round(closest, 2),
            'pushedOut': pushedOut,
            'turn': None if turn is None else round(turn, 1), 'yards': round(rb.x - x0, 1),
            'seconds': round(f.clock, 2), 'by': got.get('by'), 'made': got.get('by') == 'ss',
            'inOn': 'ss' in got.get('inOn', ())}


REPLAY_SLOT = (('CB', 'cb'), ('SS', 's'), ('FS', 's'), ('S', 's'), ('DB', 's'), ('MLB', 'lb'), ('ILB', 'lb'),
               ('OLB', 'lb'), ('LB', 'lb'), ('DE', 'de'), ('DT', 'dl'), ('NT', 'dl'), ('DL', 'dl'))


def _replaySlot(position, taken):
    """The engine slot for an NFL defender (his body follows it, `field_state.massOf`), numbered to be unique."""
    base = next((slot for pos, slot in REPLAY_SLOT if str(position).upper() == pos), 's')
    k = 1
    while '%s%d' % (base, k) in taken:
        k += 1
    return '%s%d' % (base, k)


def replayGroup(state, mark=None):
    """One NFL moment with several defenders near the carrier, played out by the sim: the Carry skill against every one
    of them running the Tackle skill, no blockers (`bdb_group_states.py`). Returns the outcome, the yards after the
    moment and whether any defender got within a yard."""
    import random
    import football_skills as SK
    r0 = state['rb']
    rng = random.Random(int(state['gameId']) * 10000 + int(state['playId']))
    f = FS.FieldState(max(1.0, r0['x'] - 5.0))
    attrs = {k: REPLAY_RATING for k in ('agility', 'power', 'tackling', 'reach', 'vision', 'instinct', 'discipline')}
    f.addActor('rb', FS.OFFENSE, r0['x'], r0['y'], dict(attrs), speed=REPLAY_RATING)
    slots = []
    for d in state['defenders']:
        slot = _replaySlot(d.get('position'), set(slots))
        slots.append(slot)
        f.addActor(slot, FS.DEFENSE, d['x'], d['y'], dict(attrs), speed=REPLAY_RATING)
        a = f.get(slot)
        _launch(a, d['vx'], d['vy'], face=(d['fx'], d['fy']) if d.get('fx') is not None else None)
        a.objective = SK.Tackle(goalX=FS.GOAL_LINE)
        a.push = SKILL_PUSH
    rb = f.get('rb')
    _launch(rb, r0['vx'], r0['vy'], face=(r0['fx'], r0['fy']) if r0.get('fx') is not None else None)
    f.ballCarrier = 'rb'
    rb.objective = SK.Carry(goalX=FS.GOAL_LINE)
    rb.push = SKILL_PUSH
    got = {}

    def contest(before, slice_):
        if got:
            return
        who, _move, _when = FS.contestCarrier(f, rng, before, carrierSlot='rb')
        if who is None:
            who = FS.holdCarrier(f, rng, 'rb', before, f.sliceSeconds)
        if who is not None:
            got['by'] = who
            if mark:
                mark('tackle', who, on='rb')

    was = FS.BALANCE_ENABLED
    FS.BALANCE_ENABLED = True
    x0 = rb.x

    def nearest():
        return min(math.hypot(rb.x - f.get(s).x, rb.y - f.get(s).y) for s in slots)
    closest = nearest()
    while (not got and abs(rb.y) < FS.FIELD_HALF_WIDTH and rb.x < FS.GOAL_LINE
           and (f.clock < REPLAY_SECONDS or (f.clock < REPLAY_SECONDS + 3.0 and _beingTackled(f, rb)))):
        f.step(onStep=contest)
        closest = min(closest, nearest())
    FS.BALANCE_ENABLED = was
    out = ('tackle' if got else 'out' if abs(rb.y) >= FS.FIELD_HALF_WIDTH else 'touchdown' if rb.x >= FS.GOAL_LINE
           else 'missed')
    return {'outcome': out, 'reached': closest <= 1.0 or bool(got), 'closest': round(closest, 2),
            'yards': round(rb.x - x0, 1), 'seconds': round(f.clock, 2), 'defenders': len(slots)}


REPLAY_OFFENSE_SLOT = (('T', 'ol'), ('G', 'ol'), ('C', 'ol'), ('OT', 'ol'), ('OG', 'ol'), ('TE', 'te'), ('WR', 'wr'),
                       ('FB', 'hb'), ('RB', 'hb'), ('HB', 'hb'), ('QB', 'qb'))


def replayRun(state, mark=None):
    """One NFL run moment with every player on the field (`bdb2019_run_states.py`): the carrier on the Carry skill, every
    defender on the Tackle skill, every other offensive player blocking for him with `ReturnBlock` -- a generic block
    (pick a man coming for the ball and get between them), not the play's real assignments, which the replay does not
    know. Returns the run's yards from the line, how it ended, first contact (seconds and yards past the line), and for
    a past-the-line moment whether the defender it is about got within a yard."""
    import random
    import football_skills as SK
    rng = random.Random(int(state['gameId']) * 10000 + int(state['playId']) + (7 if state['kind'] == 'run_open' else 0))
    los = state['los']
    f = FS.FieldState(los)
    attrs = {k: REPLAY_RATING for k in ('agility', 'power', 'tackling', 'reach', 'vision', 'instinct', 'discipline',
                                        'blocking')}
    taken, slotOf = set(), {}
    for m in state['men']:
        if m['carrier']:
            slot = 'rb'
        elif m['offense']:
            base = next((s for p, s in REPLAY_OFFENSE_SLOT if m['position'].upper() == p), 'wr')
            k = 1
            while '%s%d' % (base, k) in taken:
                k += 1
            slot = '%s%d' % (base, k)
        else:
            slot = _replaySlot(m['position'], taken)
        taken.add(slot)
        slotOf[m['nflId']] = slot
        f.addActor(slot, FS.OFFENSE if m['offense'] else FS.DEFENSE, m['x'], m['y'], dict(attrs), speed=REPLAY_RATING)
        a = f.get(slot)
        _launch(a, m['vx'], m['vy'], face=(m['fx'], m['fy']))
        a.push = SKILL_PUSH
        if m['carrier']:
            a.objective = SK.Carry(goalX=FS.GOAL_LINE)
        elif m['offense']:
            a.objective = FS.ReturnBlock(gapY=m['y'])
        else:
            a.objective = SK.Tackle(goalX=FS.GOAL_LINE)
    rb = f.get('rb')
    f.ballCarrier = 'rb'
    got = {}

    def contest(before, slice_):
        if got:
            return
        who, _move, _when = FS.contestCarrier(f, rng, before, carrierSlot='rb')
        if who is None:
            who = FS.holdCarrier(f, rng, 'rb', before, f.sliceSeconds)
        if who is not None:
            got['by'] = who
            if mark:
                mark('tackle', who, on='rb')

    was = FS.BALANCE_ENABLED
    FS.BALANCE_ENABLED = True
    x0 = rb.x
    focus = slotOf.get(state.get('focus'))
    first, focusMin = None, 99.0
    while (not got and abs(rb.y) < FS.FIELD_HALF_WIDTH and rb.x < FS.GOAL_LINE
           and (f.clock < REPLAY_SECONDS or (f.clock < REPLAY_SECONDS + 3.0 and _beingTackled(f, rb)))):
        f.step(onStep=contest)
        if first is None and any(math.hypot(d.x - rb.x, d.y - rb.y) <= 1.0 for d in f.side(FS.DEFENSE)):
            first = (round(f.clock, 2), round(rb.x - los, 1))
        if focus:
            d = f.get(focus)
            focusMin = min(focusMin, math.hypot(d.x - rb.x, d.y - rb.y))
    FS.BALANCE_ENABLED = was
    out = ('tackle' if got else 'out' if abs(rb.y) >= FS.FIELD_HALF_WIDTH else 'touchdown' if rb.x >= FS.GOAL_LINE
           else 'missed')
    return {'outcome': out, 'yards': round(rb.x - los, 1), 'after': round(rb.x - x0, 1), 'firstContact': first,
            'reached': (focusMin <= 1.0 or got.get('by') == focus) if focus else None, 'seconds': round(f.clock, 2)}


# ── run plays against dummies (owner, 2026-10-08) ───────────────────────────────────────────────────────────────────
# *"we need to set up dummies in certain places. for example, a sweep run play where the runner has to start in the
# backfield and run a sweep and the defender starts at either a linebacker or safety position. same with runs up the
# middle, set up dummies for the lineman and some other defenders that the runner has to navigate and have the
# defender pursue them"* -- *"having stationary traffic will help see how the runner navigates it"*. The engine's own
# alignment (`FieldState.align`), the quarterback, receivers and corners taken off, every other man a DUMMY
# (`Actor.dummy`: stands where he lines up, collides like anyone, never tackles or blocks) except the back and one live
# defender -- the linebacker over the right side or the safety. The back has it at his alignment and runs the call to
# the line: the sweep around the edge outside the tight end and H-back, or the inside run through the B gap. Then he
# reads (the Carry skill) or runs the engine's own read (`CarryTheBall`).
RUN_PLAYS = {
    # call: (waypoints of the called path to the line, where the call ends and he reads, engine gap, engine concept)
    'sweep': ([(27.0, 6.0), (29.5, 7.8)], 29.0, 'D-right', 'sweep'),
    # the middle of the B gap: halfway between the guard (y 1.52) and the tackle (y 3.10), where neither body is in the way
    'inside': ([(28.0, 2.31), (29.6, 2.31)], 29.3, 'B-right', 'inside'),
}
RUN_DEFENDERS = ('lb', 's2')           # the linebacker over the right side, or the safety on that side
# the back: how well he reads (instinct, his read error) and how much he trusts the call (discipline, `callMargin`)
RUN_BACKS = {'average': (80.0, 80.0), 'reader': (95.0, 65.0), 'by the book': (65.0, 95.0)}   # (instinct, discipline)
RUN_SECONDS = 6.0
# How much of his grip a Carry or Tackle skill player is willing to use in the tackle and run drills (`Actor.push`).
# ⚠️ 0.95 WAS CARRIED OVER FROM THE CUT DRILL, where it shows the planted cut at the limit, and it is not what players
# do: under 1% of fast frames sit above 80% of a player's own limit, and the most aggressive tenth reach it 2-5% of the
# time (BDB 2021, `bdb_envelope.py`). Every drill back and tackler arrived at the wrap 0.9-1.5 off balance, so the jolt
# decided every contact. Until push is a player trait, the drills use the share below which nothing builds.
SKILL_PUSH = FS.BALANCE_SAFE_SHARE


def _beingTackled(f, rb):
    return getattr(rb, 'fallLeft', None) is not None or any(d.wrapping == rb.slot for d in f.side(FS.DEFENSE))


def runConfigs():
    return [(play, dfn, who, tk, back) for tk in TACKLE_TACKLERS for who in TACKLE_CARRIERS for play in RUN_PLAYS
            for dfn in RUN_DEFENDERS for back in RUN_BACKS]


def runDrill(i, mark=None):
    import random
    import football_skills as SK
    play, dfn, who, tk, back = runConfigs()[i % len(runConfigs())]
    track, untilX, gap, concept = RUN_PLAYS[play]
    rng = random.Random(2000 + (i // len(RUN_BACKS)) % (len(RUN_PLAYS) * len(RUN_DEFENDERS)))   # same dice per setup
    was = FS.BALANCE_ENABLED
    FS.BALANCE_ENABLED = who == 'skill' or tk == 'skill'
    try:
        f = FS.FieldState(30.0).align()
        for s in ('qb', 'wr1', 'wr2', 'cb1', 'cb2'):
            del f.actors[s]
        for s, a in f.actors.items():
            a.objective = None
            a.dummy = s not in ('rb', dfn)
        rb, d = f.get('rb'), f.get(dfn)
        rb.instinct, rb.discipline = RUN_BACKS[back]
        f.ballCarrier = 'rb'
        tx, ty = track[0]
        n = math.hypot(tx - rb.x, ty - rb.y) or 1.0
        _launch(rb, 3.0 * (tx - rb.x) / n, 3.0 * (ty - rb.y) / n)      # moving off the handoff
        d.fx, d.fy = -1.0, 0.0                                         # square to the line
        # the engine's own men never choose how hard to push, so with balance on for a skill they use the careful
        # share and keep their feet -- the before picture stays the before picture
        if who == 'skill':
            rb.objective = SK.Carry(goalX=110.0, track=track, trackUntilX=untilX)
            rb.push = SKILL_PUSH
        else:
            rb.objective = FS.CarryTheBall(gap=gap, concept=concept, meshSeconds=0.0, committed=False, tookIt=True)
            rb.push = FS.BALANCE_SAFE_SHARE
        d.objective = SK.Tackle(goalX=110.0) if tk == 'skill' else FS.PursueBall()
        d.push = SKILL_PUSH if tk == 'skill' else FS.BALANCE_SAFE_SHARE
        got = {}

        def contest(before, slice_):
            if got:
                return
            w, _m, _t = FS.contestCarrier(f, rng, before, carrierSlot='rb')
            if w is None:
                w = FS.holdCarrier(f, rng, 'rb', before, f.sliceSeconds)
            if w is not None:
                got['by'] = w
                if mark:
                    mark('tackle', w, on='rb')

        balance = {s: [0] for s in f.actors}
        # ⚠️ A TACKLE UNDER WAY FINISHES. Stopped at the bell, a back being brought down at 5.9 s was scored a miss
        # (sweep vs the linebacker, the reader): the drill runs on while somebody has him or he is going down.
        while (not got and abs(rb.y) < FS.FIELD_HALF_WIDTH
               and (f.clock < RUN_SECONDS or (f.clock < RUN_SECONDS + 3.0 and _beingTackled(f, rb)))):
            f.step(onStep=contest)
            for s, a in f.actors.items():
                balance[s].append(round(100 * a.imbalance))
        out = 'tackle' if got else 'out' if abs(rb.y) >= FS.FIELD_HALF_WIDTH else 'missed'
        leftAt = getattr(rb.objective, 'leftCall', None)
        result = {'drill': 'run', 'play': play, 'defender': dfn, 'carrier': who, 'tackler': tk, 'outcome': out,
                  'back': back,
                  'leftCall': None if leftAt is None else round(leftAt, 2),
                  'yards': round(rb.x - 30.0, 1), 'tackler_': got.get('by'), 'seconds': round(f.clock, 2), 'who': 'rb',
                  'slips': rb.slips, 'falls': rb.falls}
        return result, {'balance': balance}
    finally:
        FS.BALANCE_ENABLED = was


# ── the Oklahoma drill (owner, 2026-10-09) ───────────────────────────────────────────────────────────────────────
# *"maybe make the oklahoma drill where the runner and tackler can only operate in a narrow space"*. A lane of cones,
# the back at one end and the tackler at the other, facing each other: nowhere to go but through him, so every contact
# is head-on -- the case the other drills never make (the NFL's first man makes it 68% from the front,
# `bdb_contact_break_factors.py`). The back takes it at a jog; the tackler starts square and set, already reading him.
# ⚠️ CONES, NOT BODIES (owner, 2026-10-09: *"the players on the sides move, and the QB even chases the runner. can you
# just make these cones that the players have to stay inside?"*). The lane was walled with the engine's own players
# made dummies, and the quarterback's own job ran anyway. Now nobody else is on the field: both skills read the cones as
# the edge of their field (`halfWidth`), and neither man can step past them.
# It plays the tackling model out: who gets lower (`padDrop`), how square (`squareOn`), whose force wins, the wrestle.
OK_WIDTHS = (3.0, 5.0)             # yards between the walls
OK_DISTANCE = (5.0, 7.0)           # yards between the back and the tackler at the start
# the back's body: what the contest reads -- power to lower his shoulder and fight, agility to keep his feet
OK_BACKS = {'average': {}, 'power back': {'power': 95.0, 'agility': 72.0}, 'scatback': {'power': 65.0, 'agility': 95.0}}
OK_TACKLER = 'lb'
OK_START_SPEED = 2.0               # the back takes it at a jog off the handoff
OK_CONE_SPACING = 1.0              # yards between the cones the page draws along each edge
OK_SECONDS = 4.0


def okConfigs():
    return [(w, d, back) for w in OK_WIDTHS for d in OK_DISTANCE for back in OK_BACKS]


def okDrill(i, mark=None):
    import random
    import football_skills as SK
    w, dist, back = okConfigs()[i % len(okConfigs())]
    rng = random.Random(3000 + i)
    was = FS.BALANCE_ENABLED
    FS.BALANCE_ENABLED = True
    try:
        f = FS.FieldState(30.0).align()
        rb, d = f.get('rb'), f.get(OK_TACKLER)
        for s in [s for s in f.actors if s not in ('rb', OK_TACKLER)]:
            del f.actors[s]
        x0, xEnd = 25.0, 25.0 + dist + 4.0
        edge = w / 2.0
        cones = [[x0 - 1.0 + OK_CONE_SPACING * k, side * edge] for side in (1.0, -1.0)
                 for k in range(int((xEnd - x0 + 1.0) / OK_CONE_SPACING) + 1)]
        for k, v in OK_BACKS[back].items():
            setattr(rb, k, v)
        rb.x, rb.y = x0, 0.0
        d.x, d.y = x0 + dist, 0.0
        f.ballCarrier = 'rb'
        _launch(rb, OK_START_SPEED, 0.0)
        _launch(d, 0.0, 0.0, face=(-1.0, 0.0))                       # square to him, set
        rb.objective = SK.Carry(goalX=110.0, halfWidth=edge)
        d.objective = SK.Tackle(goalX=110.0, halfWidth=edge)
        # ⚠️ SET AND READING HIM FROM THE WHISTLE (owner: *"at the start of the drill, the defender does a full spin
        # around"*). His first decision waits his reaction time, and with nothing to do before it the engine drifted
        # him backward and his hips turned with the drift -- a full circle. He is already playing the man.
        d.heldTarget = (rb.x, rb.y)
        rb.heldTarget = (rb.x + 5.0, 0.0)

        def inside(a):
            lim = edge - FS.BODY_RADIUS                              # his body inside the cones
            if abs(a.y) > lim:
                a.y = math.copysign(lim, a.y)
                a.vys = 0.0
                a.currentSpeed = math.hypot(a.vxs, a.vys)
        rb.push = d.push = SKILL_PUSH
        got = {}

        def contest(before, slice_):
            if got:
                return
            who, _m, _t = FS.contestCarrier(f, rng, before, carrierSlot='rb')
            if who is None:
                who = FS.holdCarrier(f, rng, 'rb', before, f.sliceSeconds)
            if who is not None:
                got['by'] = who
                if mark:
                    mark('tackle', who, on='rb')

        balance = {s: [0] for s in f.actors}
        while (not got and rb.x < xEnd
               and (f.clock < OK_SECONDS or (f.clock < OK_SECONDS + 3.0 and _beingTackled(f, rb)))):
            f.step(onStep=contest)
            inside(rb)
            inside(d)
            for s, a in f.actors.items():
                balance[s].append(round(100 * a.imbalance))
        out = 'tackle' if got else 'missed'
        result = {'drill': 'oklahoma', 'width': w, 'distance': dist, 'back': back, 'outcome': out,
                  'yards': round(rb.x - x0, 1), 'madeTackle': got.get('by'), 'seconds': round(f.clock, 2),
                  'who': 'rb', 'slips': rb.slips, 'falls': rb.falls, 'through': rb.x >= xEnd}
        return result, {'balance': balance, 'cones': cones}
    finally:
        FS.BALANCE_ENABLED = was


# ── the alley drill: tackling in space, head on (owner, 2026-10-09) ─────────────────────────────────────────────
# *"is there a better drill for the front tackle? because other drills just have the runner angling to the side and
# avoiding head on collisions"*. The Oklahoma drill is head on but nothing like a real one: a back jogging at 2 yd/s into
# a man standing still, in a lane he cannot leave, so every contact is forced. The NFL's front contact (BDB 2021, eight
# weeks, `bdb_contact_break_factors.py`): a second before it they are p50 6.4 yd apart (p25 4.8, p75 7.9), the carrier
# at 5.3 yd/s (3.7-6.5) and the defender at 4.5 (3.2-5.9) -- both at speed, coming together -- and only a quarter are
# dead head on: the rest meet up to 135 deg off, a man arriving in the runner's path. So here both start at that speed,
# far enough apart to be ~6 yd apart a second out, in an ALLEY of cones wide enough to make a move in and not to run
# around him at those speeds: tackling in space between the numbers and the sideline.
ALLEY_WIDTHS = (8.0, 12.0)         # yards between the cones
ALLEY_PACE = (5.3, 6.5)            # the back's pace, yd/s: the NFL's median and upper quartile a second before contact
ALLEY_DEFENDER_SPEED = 4.5         # the defender coming at him: the NFL's median a second before contact
ALLEY_DISTANCE = 12.0              # yards apart at the start: ~6 a second out at those closing speeds
ALLEY_BACKS = OK_BACKS
ALLEY_TACKLER = 's'
ALLEY_SECONDS = 4.0


def alleyConfigs():
    return [(w, pace, back) for w in ALLEY_WIDTHS for pace in ALLEY_PACE for back in ALLEY_BACKS]


def alleyDrill(i, mark=None):
    import random
    import football_skills as SK
    w, pace, back = alleyConfigs()[i % len(alleyConfigs())]
    rng = random.Random(6000 + i)
    was = FS.BALANCE_ENABLED
    FS.BALANCE_ENABLED = True
    try:
        f = FS.FieldState(30.0).align()
        rb, d = f.get('rb'), f.get(ALLEY_TACKLER)
        for s in [s for s in f.actors if s not in ('rb', ALLEY_TACKLER)]:
            del f.actors[s]
        x0 = 25.0
        xEnd = x0 + ALLEY_DISTANCE + 6.0
        edge = w / 2.0
        cones = [[x0 - 1.0 + OK_CONE_SPACING * k, side * edge] for side in (1.0, -1.0)
                 for k in range(int((xEnd - x0 + 1.0) / OK_CONE_SPACING) + 1)]
        for k, v in ALLEY_BACKS[back].items():
            setattr(rb, k, v)
        rb.x, rb.y = x0, 0.0
        d.x, d.y = x0 + ALLEY_DISTANCE, 0.0
        f.ballCarrier = 'rb'
        _launch(rb, pace, 0.0)
        _launch(d, -ALLEY_DEFENDER_SPEED, 0.0, face=(-1.0, 0.0))
        rb.objective = _PacedCarry(SK.Carry(goalX=110.0, halfWidth=edge), pace)
        d.objective = SK.Tackle(goalX=110.0, halfWidth=edge)
        d.heldTarget = (rb.x, rb.y)
        rb.heldTarget = (rb.x + 5.0, 0.0)

        def inside(a):
            lim = edge - FS.BODY_RADIUS                              # his body inside the cones
            if abs(a.y) > lim:
                a.y = math.copysign(lim, a.y)
                a.vys = 0.0
                a.currentSpeed = math.hypot(a.vxs, a.vys)
        rb.push = d.push = SKILL_PUSH
        got = {}

        def contest(before, slice_):
            if got:
                return
            who, _m, _t = FS.contestCarrier(f, rng, before, carrierSlot='rb')
            if who is None:
                who = FS.holdCarrier(f, rng, 'rb', before, f.sliceSeconds)
            if who is not None:
                got['by'] = who
                if mark:
                    mark('tackle', who, on='rb')

        balance = {s: [0] for s in f.actors}
        while (not got and rb.x < xEnd
               and (f.clock < ALLEY_SECONDS or (f.clock < ALLEY_SECONDS + 3.0 and _beingTackled(f, rb)))):
            f.step(onStep=contest)
            inside(rb)
            inside(d)
            for s, a in f.actors.items():
                balance[s].append(round(100 * a.imbalance))
        out = 'tackle' if got else 'missed'
        result = {'drill': 'alley', 'width': w, 'pace': pace, 'back': back, 'outcome': out,
                  'yards': round(rb.x - x0, 1), 'madeTackle': got.get('by'), 'seconds': round(f.clock, 2),
                  'who': 'rb', 'slips': rb.slips, 'falls': rb.falls, 'through': rb.x >= xEnd}
        return result, {'balance': balance, 'cones': cones}
    finally:
        FS.BALANCE_ENABLED = was


# ── the combine: the body, timed against the NFL's (owner, 2026-10-09) ──────────────────────────────────────────
# *"are there any agility drills we can create and have players run through and time to make sure they match what we'd
# expect an nfl player would perform in the same drill?"* The three with standardized public times
# (`tools/nfl_reference/combine_reference.py`, nflverse, 2000 on): the 40-yard dash (launch and top speed), the 20-yard
# shuttle, 5-10-5 (two stops and reversals: braking and grip) and the 3-cone L-drill (cuts and turns round cones at
# speed). They test the BODY -- launch, top speed, grip, turning -- that every skill sits on, so there is no skill here:
# the athlete runs the course as fast as his body allows, with the same planted-cut speed rule the Carry skill uses.
# A man is placed by PERCENTILE: one whose speed, agility and power all sit at the league's pth percentile for his
# position (rostered players' ratings p10 65, p50 80, p90 93 at every position in a live league) should run the NFL's pth-percentile
# time for that position. ⚠️ Two assumptions, stated: a line is TOUCHED with the hand while the body is
# `COMBINE_TOUCH_YARDS` short of it (an arm's reach down to the ground), and he runs at full push (a fresh body in a
# timed drill, not a man saving his legs in a game).
COMBINE_PERCENTILES = (10, 50, 90)
COMBINE_RATING = {10: 65.0, 50: 80.0, 90: 93.0}      # rostered players' speed at that percentile (every position alike)
COMBINE_POSITIONS = (('rb', 'RB'), ('wr1', 'WR'), ('te', 'TE'), ('qb', 'QB'))
# ⚠️ THE 3-CONE IS BUILT AND LEFT OUT: running a tight curve round a cone is a skill (close to route running), not the
# body, and aimed straight at each turning point at the speed he carries his turning circle is wider than the 0.75-yd
# clearance -- he swings wide and circles points before reaching them (11 s against the NFL's 7.1). Add 'cone' back
# once a course-running skill plans the curve.
COMBINE_DRILLS = ('forty', 'shuttle')
COMBINE_TOUCH_YARDS = 0.5
COMBINE_PUSH = 1.0                 # all out: a four-second timed drill on a fresh body, not a man saving his legs in a game
COMBINE_CONE_CLEAR = 0.75          # how wide of a cone's centre he runs round it: his body and the cone
COMBINE_WAYPOINT_YARDS = 0.4       # within this of a turning point he is round it and runs at the next
COMBINE_SECONDS = 12.0


_NFL_COMBINE = {}


def nflCombineTime(event, pos, pct):
    """The NFL's time at this percentile for this position (`combine_reference`), or None without the local data."""
    if 'table' not in _NFL_COMBINE:
        try:
            import os, sys
            sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'nfl_reference'))
            import combine_reference
            _NFL_COMBINE['table'] = combine_reference.table()
        except Exception:
            _NFL_COMBINE['table'] = None
    t = _NFL_COMBINE['table']
    # the reference is TIMES, where p10 is the fastest tenth; a man at the league's 90th percentile of rating is the fast
    # one, so he is judged against the NFL's 10th percentile of time
    return None if t is None else t.get(pos, {}).get(event, {}).get(100 - pct)


def combineConfigs():
    return [(drill, slot, pos, pct) for drill in COMBINE_DRILLS for slot, pos in COMBINE_POSITIONS
            for pct in COMBINE_PERCENTILES]


def _combineCourse(drill, x0):
    """[(point, kind)]: 'touch' -- stop on it and reverse; 'round' -- a cone to run round; 'finish' -- the line he is
    timed through, crossed along (dx, dy). Field x is downfield; the shuttle runs across."""
    T, R = COMBINE_TOUCH_YARDS, COMBINE_CONE_CLEAR
    if drill == 'forty':
        return [((x0 + 40.0, 0.0), 'finish', (1.0, 0.0))]
    if drill == 'shuttle':
        # straddling the middle line: 5 one way, touch; 10 back, touch; 5 back through the middle
        return [((x0, 5.0 - T), 'touch', None), ((x0, -5.0 + T), 'touch', None), ((x0, 0.0), 'finish', (0.0, 1.0))]
    # the 3-cone: cone 1 at the start, cone 2 five yards on, cone 3 five yards to his right of it. To cone 2 and touch,
    # back to cone 1 and touch, to cone 2 and round it to his right, round cone 3, back round cone 2 and home through
    # cone 1.
    bx, cx, cy = x0 + 5.0, x0 + 5.0, -5.0
    return [((bx - T, 0.0), 'touch', None), ((x0 + T, 0.0), 'touch', None),
            ((bx + R, 0.0), 'round', None), ((cx + R, cy - R), 'round', None), ((cx - R, cy - R), 'round', None),
            ((cx - R, cy + R), 'round', None), ((bx - R, 0.0 + R), 'round', None),
            ((x0, R), 'finish', (-1.0, 0.0))]


class _RunTheCourse(FS.Objective):
    """A combine drill's only job: run the course flat out. The drill hands him the point; this says whether to stop on
    it (a line to touch) or run at it (a cone, the finish)."""

    def __init__(self):
        self.stop = False

    def target(self, a, field, at):
        return None

    def arrive(self, a, field):
        return self.stop

    def facing(self, a, field, at):
        return None

    def intent(self, a, field):
        return 'running the drill'


def combineDrill(i, mark=None):
    drill, slot, pos, pct = combineConfigs()[i % len(combineConfigs())]
    was = FS.BALANCE_ENABLED
    FS.BALANCE_ENABLED = True
    try:
        f = FS.FieldState(30.0)
        r = COMBINE_RATING[pct]
        x0 = 30.0
        f.addActor(slot, FS.OFFENSE, x0, 0.0, {'agility': r, 'power': r}, speed=r)
        a = f.get(slot)
        a.push = COMBINE_PUSH
        _launch(a, 0.0, 0.0, face=(1.0, 0.0))            # from his stance, facing downfield
        a.objective = _RunTheCourse()
        course = _combineCourse(drill, x0)
        st = {'leg': 0, 'done': None, 'touches': []}
        cones = []
        if drill == 'shuttle':
            cones = [[x0, 5.0], [x0, 0.0], [x0, -5.0]]
        elif drill == 'cone':
            cones = [[x0, 0.0], [x0 + 5.0, 0.0], [x0 + 5.0, -5.0]]
        else:
            cones = [[x0, 0.0], [x0 + 40.0, 0.0]]

        def turnAt(k):
            """How far he turns at leg k's point, onto the next leg."""
            if k + 1 >= len(course):
                return 0.0
            (px, py), _kind, _d = course[k]
            (qx, qy), _k2, _d2 = course[k + 1]
            prev = (a.vxs, a.vys) if k == st['leg'] else None
            ax, ay = (px - a.x, py - a.y) if prev is None else prev
            h0, h1 = math.atan2(ay, ax), math.atan2(qy - py, qx - px)
            return abs((h1 - h0 + math.pi) % (2.0 * math.pi) - math.pi)

        def targets():
            if st['done'] is not None:
                return {}
            (px, py), kind, _d = course[st['leg']]
            dist = math.hypot(px - a.x, py - a.y)
            sp = math.hypot(a.vxs, a.vys)
            if kind == 'touch' and dist <= 0.1:              # the arrival braking has him stopped on it
                st['touches'].append(round(f.clock, 2))
                st['leg'] += 1
            elif kind == 'round' and dist <= COMBINE_WAYPOINT_YARDS:
                st['leg'] += 1
            (px, py), kind, _d = course[st['leg']]
            a.objective.stop = kind == 'touch'
            a.chosenSpeed = None
            if kind == 'round':
                # the planted-cut rule, as the Carry skill takes a cut: arrive at the speed at which the turn onto the
                # next leg takes `CUT_TURN_SECONDS` on his grip, braking on that grip to get there
                turn = turnAt(st['leg'])
                if turn > 1e-3:
                    g = FS.gripAt(a.agility, sp) * max(0.05, min(1.0, a.push))
                    plant = g * CUT_TURN_SECONDS / turn
                    d = max(0.0, math.hypot(px - a.x, py - a.y) - COMBINE_WAYPOINT_YARDS)
                    a.chosenSpeed = math.sqrt(plant * plant + 2.0 * g * d)
            if kind == 'finish':
                dx, dy = _d
                return {slot: (px + dx * 20.0, py + dy * 20.0)}
            return {slot: (px, py)}

        balance = {slot: [0]}
        prev = (a.x, a.y, f.clock)
        while f.clock < COMBINE_SECONDS and st['done'] is None:
            f.step(targets=targets())
            balance[slot].append(round(100 * a.imbalance))
            (px, py), kind, d = course[st['leg']]
            if kind == 'finish':
                dx, dy = d
                was0 = (prev[0] - px) * dx + (prev[1] - py) * dy
                now = (a.x - px) * dx + (a.y - py) * dy
                if was0 < 0.0 <= now:
                    st['done'] = prev[2] + (f.clock - prev[2]) * (-was0) / max(1e-9, now - was0)
            prev = (a.x, a.y, f.clock)
            if mark and a.slips:
                pass
        result = {'drill': 'combine', 'event': drill, 'position': pos, 'percentile': pct, 'rating': r,
                  'time': None if st['done'] is None else round(st['done'], 2), 'touches': st['touches'],
                  'nfl': None if nflCombineTime(drill, pos, pct) is None else round(nflCombineTime(drill, pos, pct), 2),
                  'outcome': _outcome(a), 'slips': a.slips, 'falls': a.falls, 'who': slot,
                  'seconds': round(f.clock, 2)}
        return result, {'balance': balance, 'cones': cones}
    finally:
        FS.BALANCE_ENABLED = was


# ── the pursuit drill (owner, 2026-10-09) ────────────────────────────────────────────────────────────────────────
# *"add a pursuit drill where the tackler chases from behind, but they have to start at a reasonable distance where
# they can close the gap"*. Every contact from behind the other drills made was a defender reaching back as the runner
# crossed behind him -- never a man running another down -- so the keep-closing choice (`field_state.keepsClosing`) had
# nothing to show. Here the back carries straight down the field at a set pace and the tackler starts behind him,
# already running, faster: directly behind or a little to one side. Each setup is one the forecast says he can close
# (`catchAt`, its intercept to body contact), so the drill is about HOW he takes him, not whether he gets there.
CHASE_PACE = (5.5, 6.5)            # the back's pace, yd/s: slow enough that a faster man can run him down -- at 7 the chaser's sprint fades (8.4 -> 7.5 yd/s, `SPRINT_FATIGUE`) and he trails at 1.2 yd forever
CHASE_GAP = (3.0, 5.0)             # yards behind him at the start
CHASE_OFFSET = (0.75, 1.5)         # yards to the infield side: always between him and the open field, so the sideline boxes him in
CHASE_TACKLER = 's'
# ⚠️ ON THE SIDELINE (owner, 2026-10-09: *"the drill should also have a sideline where the runner cant veer away without
# going out of bounds"*). In open grass the back sensed the chaser and veered off, so he was caught alongside rather than
# run down from behind. Now he carries this far inside the sideline with the chaser on the infield side: veering away
# takes him out of bounds.
CHASE_SIDELINE_GAP = 2.0
CHASE_START_SPEED = 7.0            # the tackler is already in his pursuit
CHASE_SECONDS = 6.0
CHASE_HORIZON = 4.0                # the forecast must have him catching up inside this


class _PacedCarry:
    """The Carry skill, held to a pace: every decision is his, but never faster than the drill's speed."""

    def __init__(self, inner, pace):
        self.inner, self.pace = inner, pace
        inner.pace = pace                    # the skill knows its ceiling: a cutback aims round it without braking

    def __getattr__(self, k):
        return getattr(self.inner, k)

    def target(self, a, pic, at):
        out = self.inner.target(a, pic, at)
        a.chosenSpeed = self.pace if a.chosenSpeed is None else min(a.chosenSpeed, self.pace)
        return out


def chaseConfigs():
    return [(pace, gap, off) for pace in CHASE_PACE for gap in CHASE_GAP for off in CHASE_OFFSET]


def chaseDrill(i, mark=None):
    import random
    import football_skills as SK
    import forecast as F
    pace, gap, off = chaseConfigs()[i % len(chaseConfigs())]
    rng = random.Random(4000 + i)
    was = FS.BALANCE_ENABLED
    FS.BALANCE_ENABLED = True
    try:
        f = FS.FieldState(30.0).align()
        rb, d = f.get('rb'), f.get(CHASE_TACKLER)
        for s in [s for s in f.actors if s not in ('rb', CHASE_TACKLER)]:
            del f.actors[s]
        x0, y0 = 30.0, FS.FIELD_HALF_WIDTH - CHASE_SIDELINE_GAP
        rb.x, rb.y = x0, y0
        d.x, d.y = x0 - gap, y0 - off                                  # the infield side
        f.ballCarrier = 'rb'
        _launch(rb, pace, 0.0)
        _launch(d, CHASE_START_SPEED, 0.0)
        inner = SK.Carry(goalX=110.0)
        rb.objective = _PacedCarry(inner, pace)
        d.objective = SK.Tackle(goalX=110.0)
        rb.push = d.push = SKILL_PUSH
        rb.heldTarget, d.heldTarget = (rb.x + 20.0, y0), (rb.x, rb.y)
        catch = F.interceptTime(FS.moverOf(d, reaction=0.0), lambda t: (rb.x + pace * t, y0),
                                within=2.0 * FS.BODY_RADIUS, horizon=CHASE_HORIZON)
        got = {}

        def contest(before, slice_):
            if got:
                return
            who, _m, _t = FS.contestCarrier(f, rng, before, carrierSlot='rb')
            if who is None:
                who = FS.holdCarrier(f, rng, 'rb', before, f.sliceSeconds)
            if who is not None:
                got['by'] = who
                if mark:
                    mark('tackle', who, on='rb')

        balance = {s: [0] for s in f.actors}
        grabbedAt = {}
        while (not got and abs(rb.y) < FS.FIELD_HALF_WIDTH
               and (f.clock < CHASE_SECONDS or (f.clock < CHASE_SECONDS + 3.0 and _beingTackled(f, rb)))):
            f.step(onStep=contest)
            if d.wrapping == 'rb' and 'gap' not in grabbedAt:
                grabbedAt['gap'] = round(math.hypot(rb.x - d.x, rb.y - d.y), 2)
                grabbedAt['legs'] = bool(d.gripLow)
                grabbedAt['bodyIn'] = round(d.bodyInLeft, 2)
            for s, a in f.actors.items():
                balance[s].append(round(100 * a.imbalance))
        out = 'tackle' if got else 'out' if abs(rb.y) >= FS.FIELD_HALF_WIDTH else 'missed'
        result = {'drill': 'chase', 'pace': pace, 'gap': gap, 'offset': off, 'outcome': out,
                  'yards': round(rb.x - x0, 1), 'madeTackle': got.get('by'), 'seconds': round(f.clock, 2),
                  'catchAt': None if catch is None else round(catch, 2), 'grabGap': grabbedAt.get('gap'),
                  'grabBodyIn': grabbedAt.get('bodyIn'), 'who': 'rb', 'slips': rb.slips, 'falls': rb.falls}
        return result, {'balance': balance}
    finally:
        FS.BALANCE_ENABLED = was


# ── the juke drill (2026-10-09) ──────────────────────────────────────────────────────────────────────────────────
# One on one in the open field, head-on: the back running at a set pace straight at a defender squared up in front of
# him, so the defender mirrors and the back has a juke to choose (`football_skills.Carry._considerJuke`). The NFL's
# jukes come at a median 3.6 yards from the man and 5.1 yd/s (`bdb_juke.py`), so the start puts him outside that and
# lets them close into it. Three backs: the shifty one (agility and flair), the average one, and a power back who never
# tries anything (flair low, so his margin is three yards).
JUKE_PACE = (5.0, 6.5)
JUKE_GAP = (8.0, 11.0)          # far enough for ready, read and commit to play out: the NFL encounters start within 8 (`bdb_commit.py`)
JUKE_DEFENDER_SPEED = 1.5         # he comes to meet the man, under control: NFL closing speed at a juke p50 6.1 yd/s (`bdb_juke.py`)
JUKE_BACKS = {'shifty': {'agility': 95.0, 'creativity': 95.0, 'xFactor': 95.0},
              'average': {},
              'power, no flair': {'power': 95.0, 'agility': 70.0, 'creativity': 60.0, 'xFactor': 60.0}}
JUKE_SECONDS = 4.0


def jukeConfigs():
    return [(pace, gap, back) for pace in JUKE_PACE for gap in JUKE_GAP for back in JUKE_BACKS]


def jukeDrill(i, mark=None):
    import random
    import football_skills as SK
    pace, gap, back = jukeConfigs()[i % len(jukeConfigs())]
    rng = random.Random(5000 + i)
    was = FS.BALANCE_ENABLED
    FS.BALANCE_ENABLED = True
    try:
        f = FS.FieldState(30.0).align()
        rb, d = f.get('rb'), f.get('s')
        for s in [s for s in f.actors if s not in ('rb', 's')]:
            del f.actors[s]
        for k, v in JUKE_BACKS[back].items():
            setattr(rb, k, v)
        x0 = 30.0
        rb.x, rb.y = x0, 0.0
        d.x, d.y = x0 + gap, 0.0
        f.ballCarrier = 'rb'
        _launch(rb, pace, 0.0)
        _launch(d, -JUKE_DEFENDER_SPEED, 0.0, face=(-1.0, 0.0))
        carry = SK.Carry(goalX=110.0)
        rb.objective = _PacedCarry(carry, pace)
        d.objective = SK.Tackle(goalX=110.0)
        rb.push = d.push = SKILL_PUSH
        rb.heldTarget, d.heldTarget = (rb.x + 20.0, 0.0), (rb.x, rb.y)
        got = {}

        def contest(before, slice_):
            if got:
                return
            who, _m, _t = FS.contestCarrier(f, rng, before, carrierSlot='rb')
            if who is None:
                who = FS.holdCarrier(f, rng, 'rb', before, f.sliceSeconds)
            if who is not None:
                got['by'] = who
                if mark:
                    mark('tackle', who, on='rb')

        balance = {s: [0] for s in f.actors}
        while (not got and abs(rb.y) < FS.FIELD_HALF_WIDTH
               and (f.clock < JUKE_SECONDS or (f.clock < JUKE_SECONDS + 3.0 and _beingTackled(f, rb)))):
            f.step(onStep=contest)
            for s, a in f.actors.items():
                balance[s].append(round(100 * a.imbalance))
        jukes = carry.jukes
        out = 'tackle' if got else 'out' if abs(rb.y) >= FS.FIELD_HALF_WIDTH else 'missed'
        result = {'drill': 'juke', 'pace': pace, 'gap': gap, 'back': back, 'outcome': out,
                  'yards': round(rb.x - x0, 1), 'madeTackle': got.get('by'), 'seconds': round(f.clock, 2),
                  'jukes': len(jukes), 'jukedAt': None if not jukes else round(jukes[0][0], 2),
                  'who': 'rb', 'slips': rb.slips, 'falls': rb.falls}
        return result, {'balance': balance}
    finally:
        FS.BALANCE_ENABLED = was


# ── NFL replays in the Drill Room (owner, 2026-10-11: *"I want to see it in the viewer"*) ───────────────────────────
# A fixed sample of the replay scorecard's catch moments -- head on, from the side, from behind, every defender on the
# field -- taped like any drill, with what the NFL play did beside what the sim did. ⚠️ The starts are NFL tracking: a
# Drill Room built with them carries licensed data, so it is for looking at locally, never committed or published.
REPLAY_FILM_PER_KIND = 10
REPLAY_FILM_STATES = '/Users/andrew/Projects/floosball/data/datasets/derived/approach_states.jsonl'


def replayFilmConfigs():
    import json as _json
    import os as _os
    if not _os.path.exists(REPLAY_FILM_STATES):
        return []
    states = [_json.loads(l) for l in open(REPLAY_FILM_STATES)]
    out = []
    for kind in ('headon', 'side', 'behind'):
        g = [x for x in states if x['kind'] == kind and x['drive'] >= 1.0]
        step = max(1, len(g) // REPLAY_FILM_PER_KIND)
        out += g[::step][:REPLAY_FILM_PER_KIND]
    return out


def replayFilmDrill(i, mark=None):
    s = replayFilmConfigs()[i]
    r = replayRep(s, mark=mark, everyone=True)
    out = r['outcome'] if r['outcome'] in ('tackle', 'out') else 'missed'
    result = {'drill': 'replay', 'situation': s['kind'], 'outcome': out, 'yards': r['yards'], 'seconds': r['seconds'],
              'madeBy': r['by'], 'defenders': 1 + len(s.get('others') or []), 'who': 'rb',
              'nflEnded': s.get('ended'), 'nflYards': round(s['yards'], 1) if s.get('yards') is not None else None,
              'nflMade': bool(s.get('made')), 'gameId': s['gameId'], 'playId': s['playId']}
    return result, {}


def play(name, i, mark=None):
    if name == 'pitch':
        import pass_drills as _P
        return _P.pitchDrill(i, mark)
    if name == 'man':
        import pass_drills as _P
        return _P.manDrill(i, mark)
    if name == 'follow':
        import pass_drills as _P
        return _P.followDrill(i, mark)
    if name == 'pressure':
        import pass_drills as _P
        return _P.pressureDrill(i, mark)
    if name == 'rollout':
        import pass_drills as _P
        return _P.rolloutDrill(i, mark)
    if name == 'safety':
        import pass_drills as _P
        return _P.safetyDrill(i, mark)
    if name == 'tablerep':
        import pass_drills as _P
        return _P.tableRepDrill(i, mark)
    return {'cut': cutDrill, 'tackle': tackleDrill, 'run': runDrill, 'oklahoma': okDrill,
            'chase': chaseDrill, 'juke': jukeDrill, 'alley': alleyDrill,
            'combine': combineDrill, 'replay': replayFilmDrill, 'backpedal': backpedalDrill, 'trail': trailDrill}.get(name, flipDrill)(i, mark)


def allDrills():
    # the original movement drills (cut, flip) are retired from the room (owner, 2026-10-12); `play` still runs them
    return ([('tackle', i) for i in range(len(tackleConfigs()))] + [('run', i) for i in range(len(runConfigs()))]
            + [('oklahoma', i) for i in range(len(okConfigs()))] + [('chase', i) for i in range(len(chaseConfigs()))]
            + [('juke', i) for i in range(len(jukeConfigs()))] + [('alley', i) for i in range(len(alleyConfigs()))]
            + [('combine', i) for i in range(len(combineConfigs()))]
            + [('replay', i) for i in range(len(replayFilmConfigs()))]
            + [('backpedal', i) for i in range(len(backpedalConfigs()))]
            + [('trail', i) for i in range(len(trailConfigs()))] + _pitchDrills() + _manDrills() + _followDrills() + _tableRepDrills() + _safetyDrills() + _passerDrills())


def _manDrills():
    """Man coverage: a passer, one receiver and one corner, every route against press and off (`pass_drills.manDrill`)."""
    import pass_drills as _P
    return [('man', i) for i in range(len(_P.manConfigs()))]


def _followDrills():
    """The man drill again, the corner following his man (`pass_drills.followDrill`, `football_skills.CoverFollow`)."""
    import pass_drills as _P
    return [('follow', i) for i in range(len(_P.manConfigs()))]


def _passerDrills():
    """The passer on the move: a free rusher after a delay (`pass_drills.pressureDrill`), and a designed rollout
    (`pass_drills.rolloutDrill`)."""
    import pass_drills as _P
    return ([('pressure', i) for i in range(len(_P.pressureConfigs()))]
            + [('rollout', i) for i in range(len(_P.rolloutConfigs()))])


def _safetyDrills():
    """Deep help: the deep routes with a Cover 1 safety over the top, the new skill then the old (`pass_drills.safetyDrill`)."""
    import pass_drills as _P
    return [('safety', i) for i in range(2 * len(_P.safetyConfigs()))]


def _tableRepDrills():
    """The man table's worst off comebacks, the old corner beside the follow corner (`pass_drills.tableRepDrill`)."""
    import pass_drills as _P
    return [('tablerep', i) for i in range(2 * len(_P.TABLE_REPS))]


def _pitchDrills():
    """Pitch and catch: a passer and one receiver, every route from a wide and a slot split (`pass_drills.pitchDrill`)."""
    import pass_drills as _P
    return [('pitch', i) for i in range(len(_P.pitchConfigs()))]
