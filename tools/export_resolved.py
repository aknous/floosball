"""Dump REAL resolved plays for the viewer — the ball included.

    .venv/bin/python tools/export_resolved.py > plays.json

⚠️ THE EARLIER EXPORTER ONLY RAN MOVEMENT. It ticked `field_state` and nothing else, so
routes and the rush were real and the QUARTERBACK NEVER THREW — the viewer showed
geometry rather than a play. This runs `initiative.resolve()`, which is the thing that
actually decides when he lets it go, to whom, and what happens next, and watches it
through the read-only observer.

⚠️ TWO MODELS OF THE RUSH ARE RUNNING AT ONCE, and the drawing shows the field's. The
sack verdict comes from `rush.py`'s own Rusher objects, which carry no position; the
bodies on screen are `field_state`'s. They agree about whether pressure happened and not
about where anybody was standing. Reconciling them is the open item — do not read the
drawn rush as the reason for a sack.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import initiative as I
import field as F
import field_state as fs
import rush as _rush


def capture(name, concept, defense, offense, depth=5.0, seed=3):
    import random
    frames = []

    def watch(st, label):
        f = st.field
        los = f.los     # read it from the field, never assume it
        # ⚠️ THIS USED TO EMIT THE RECEIVER'S POSITION AND CALL IT THE BALL. The viewer then
        # lerped from the passer to wherever the man currently was -- no arc, no height, and it
        # TRACKED HIM rather than flying, which is why a throw could not be seen. It was a
        # stand-in from before the ball had a position of its own; `BallInAir` now carries the
        # release point, the flight time and the arc, so it can simply be asked.
        ball = None
        if getattr(f, 'ball', None) is not None:
            bx, by, bz = f.ball.pos()
            ball = {'to': f.ball.to,
                    'x': round(bx - los, 2), 'y': round(by, 2), 'z': round(bz, 2),
                    'progress': round(f.ball.flown() / max(1e-6, f.ball.total), 3)}
            # ⚠️ AND THE WHOLE PATH, SAMPLED FINELY, BECAUSE ONE POINT PER TICK IS NOT A FLIGHT.
            # The ball covers 12-18 yards in a tick against a body a yard wide, so per-frame
            # positions are a teleport, not an arc. The trajectory is fixed the moment it is
            # thrown, so it is emitted once and the page draws it as a line.
            # ⚠️ ONCE PER PLAY, AND THE FIRST VERSION OF THIS DID IT ON EVERY FRAME. The guard
            # looked for `arc` on the FRAME while it is stored on the frame's BALL, so it was
            # always true -- and each point called `posAt` three times, so a play cost 147
            # solves per ball-frame instead of 49 once. The export hung.
            already = any(fr.get('ball') and fr['ball'].get('arc') for fr in frames)
            if not already:
                ball['arc'] = [[round(q[0] - los, 2), round(q[1], 2), round(q[2], 2)]
                               for q in (f.ball.posAt(f.ball.total * i / 48.0)
                                         for i in range(49))]
        frames.append({
            'label': label,
            'ball': ball,
            'outcome': st.outcome,
            # ⚠️ THE REACH VOLUMES COME FROM THE ENGINE, not a copy in the page. `catchVolume`
            # and `deflectVolume` differ per player AND per situation -- a blocked lineman keeps
            # his arm and loses the ground -- so a hardcoded circle would be a lie that looks
            # like a feature.
            # ⚠️ VELOCITY IS A VECTOR AND THE PAGE HAD NEITHER HALF OF IT. Every question the
            # viewer has actually been asked -- why did the receiver stall after the catch, is
            # the corner running the wrong way, did the back reverse -- is a question about
            # HEADING and SPEED, and both were on the actors the whole time (`vxs`/`vys`, yards
            # per second) and thrown away at the export. Acceleration is derived on the page
            # from consecutive frames rather than stored, because it IS the difference between
            # them and storing it invites the two disagreeing.
            'actors': {s: {'x': round(a.x - los, 2), 'y': round(a.y, 2),
                           'vx': round(getattr(a, 'vxs', 0.0), 2),
                           'vy': round(getattr(a, 'vys', 0.0), 2),
                           'catchR': round(fs.catchVolume(a)[0], 2),
                           'deflectR': round(fs.deflectVolume(a)[0], 2),
                           'reachTop': round(fs.catchVolume(a)[1], 2),
                           'side': 'off' if s in fs.OFFENSE_ALIGNMENT else 'def',
                           'job': type(a.objective).__name__ if a.objective
                                  else ('CoverMan' if isinstance(a.assignment, str)
                                        else ('CoverZone' if a.assignment is not None else None)),
                           'assignment': a.assignment if isinstance(a.assignment, str) else None,
                           'engagedWith': a.engagedWith,
                           'anon': s in fs.ANONYMOUS,
                           'hasBall': bool(a.hasBall)}
                       for s, a in f.actors.items()},
        })

    out = I.resolve(offense, defense, concept, depth,
                    rng=random.Random(seed), observer=watch)
    return {'name': name, 'los': 0.0, 'result': out, 'frames': frames}



# ── runs ────────────────────────────────────────────────────────────────────
# ⚠️ THE RUN OBSERVER IS HANDED THE FIELD, NOT THE STATE. `resolveRun` calls
# `observer(field, 'tick')` where the pass calls `observer(state, label)`, because a carry
# has no throw to describe -- everything worth seeing is already on the field. Frames come
# out in the same shape either way so one viewer renders both.
def captureRunRecorded(name, offense, defense, gap, seed=3, concept='inside'):
    """A carry as a RECORDED TRAJECTORY, which is what the site will actually play back.

    ⚠️ THE VIEWER MUST READ A RECORD, NOT RE-RUN THE SIMULATION. `captureRun` below watches a
    live play through the observer and re-derives frames from it, which is fine for a
    development viewer and wrong for a product: tune one constant and every game ever played
    re-renders differently. This project already has that scar in the darts `format_state` bug.

    ⚠️ AND IT SAMPLES AT THE RATE THE PHYSICS RUNS. The observer fires once a round (0.75s);
    the recorder rides `onStep` and fires per slice, so a drawn carry has three times the
    frames and no gaps for a body to cross between.
    """
    import random
    from trajectory import Recorder, decode
    # ⚠️ A RECORDED RUN USED TO CARRY POSITIONS AND NOTHING ELSE -- every actor was exported
    # with `engagedWith: None` and `job: None` -- so the viewer's engagement links and its
    # blocked-defender shading were DEAD on exactly the play type the run game is judged on.
    # They worked on passes, which is why it was never obvious.
    #
    # ⚠️ AND THE TWO ARE DIFFERENT QUESTIONS, WHICH IS THE WHOLE POINT OF SHOWING BOTH (§44).
    # `engagedWith` is the ASSIGNMENT -- formed at a 4.8-yard acquisition radius and held to
    # 3.0 -- while `armsOn` is CONTACT, about 1.25-1.5 yards. Measured, of the engaged defenders
    # who make a tackle for loss, **64.6% have nobody's hands on them at all**. A viewer that
    # draws only the first shows a front that is fully blocked; drawing both shows the gap.
    def _perActor(fn):
        return lambda f: {s: fn(a) for s, a in f.actors.items()}

    def _intentOf(a):
        o = getattr(a, 'objective', None)
        if o is None or not hasattr(o, 'intent'):
            return ''
        try:
            return o.intent(a, _fieldRef[0]) or ''
        except Exception:
            return ''
    _fieldRef = [None]
    rec = Recorder(hz=fs.MOVEMENT_SUBSTEPS / F.ROUND_SECONDS, probes={
        '_bind': lambda f: _fieldRef.__setitem__(0, f),
        'lane': lambda f: round(fs.laneClearance(f, f.get('rb'), f.get('rb').y), 2)
                          if f.get('rb') else None,
        'stride': lambda f: round(fs.trafficFraction(f, f.get('rb')), 3) if f.get('rb') else None,
        'eng': _perActor(lambda a: getattr(a, 'engagedWith', None) or ''),
        'arms': _perActor(lambda a: getattr(a, 'armsOn', '') or ''),
        'job': _perActor(lambda a: type(a.objective).__name__ if a.objective else ''),
        # ⚠️ WHERE HE IS TRYING TO GO, WHICH IS THE THING POSITIONS CANNOT SHOW. Every defect
        # found on this page in 2026-09 was an INTENT defect and none of them was visible from
        # the bodies: the set aimed a full body-width to the SIDE of the man so the blocker
        # parked exactly on the contact boundary; the strike aims `+/- GAP_WIDTH` (1.6 yards)
        # wide, so a drive block steers AROUND its man; and the second level's first movement
        # after the snap is BACKWARD. Drawn, each of those reads at a glance.
        #
        # ⚠️ `heldTarget` IS THE DECIDED POINT, NOT A RECOMPUTATION. He holds it between
        # decisions -- that is what a reaction time IS -- so asking the objective again here
        # would draw an intent he has not formed yet and hide the staleness that the whole
        # `Picture` layer exists to model.
        'aim': _perActor(lambda a: ([round(a.heldTarget[0], 2), round(a.heldTarget[1], 2)]
                                    if getattr(a, 'heldTarget', None) else None)),
        # what he is DOING, in his own words -- 'set' and 'drive' are the two halves of a block
        'phase': _perActor(lambda a: _intentOf(a)),
        # ⚠️ HIS SPEED, BECAUSE A CARRY THAT DIES AT THE LINE AND ONE THAT IS NEVER GOING
        # ANYWHERE LOOK IDENTICAL IN POSITION. §32 found the handoff was costing 57% of it.
        'rbv': lambda f: (round((f.get('rb').vxs ** 2 + f.get('rb').vys ** 2) ** 0.5, 2)
                          if f.get('rb') else None),
    })
    out = I.resolveRun(offense, defense, gap=gap, rng=random.Random(seed),
                       concept=concept, recorder=rec)
    payload = rec.payload()
    positions = decode(payload)
    los = payload['los'] or 0.0
    byFrame = {}
    for e in payload['events']:
        byFrame.setdefault(e['t'], []).append(e)
    frames = []
    ser = payload['series']
    at = lambda key, i: (ser.get(key) or [None])[i] if i < len(ser.get(key) or []) else None
    for i, row in enumerate(positions):
        eng, arms, job = at('eng', i) or {}, at('arms', i) or {}, at('job', i) or {}
        frames.append({
            'label': f'{i / max(1e-9, payload["hz"]):.2f}s',
            'ball': None, 'outcome': None,
            'lane': at('lane', i), 'stride': at('stride', i), 'rbv': at('rbv', i),
            'events': byFrame.get(i, []),
            'actors': {s: {'x': round(x - los, 2), 'y': round(y, 2),
                           # ⚠️ SHIFTED INTO THE SAME FRAME AS THE BODIES. `heldTarget` is a
                           # WORLD point while every actor here is drawn relative to the line of
                           # scrimmage, so an unshifted aim shows up a full `los` downfield --
                           # which on a mid-field snap is off the drawing entirely.
                           'aim': (lambda v: [round(v[0] - los, 2), v[1]] if v else None)(
                               (at('aim', i) or {}).get(s)),
                           'phase': ((at('phase', i) or {}).get(s) or None),
                           'side': 'off' if s in fs.OFFENSE_ALIGNMENT else 'def',
                           'job': job.get(s) or None, 'assignment': None,
                           'engagedWith': eng.get(s) or None,
                           # whose hands are on HIM -- the contact, read from the other side
                           'handsOn': arms.get(s) or None,
                           # ⚠️ AN OPPONENT'S HANDS. A team-mate brushing past is not blocking
                           # you -- measured, this reported a tackle being "held by te" when the
                           # tight end's hands were on his own left guard.
                           'heldBy': next((o for o, t in arms.items()
                                           if t == s and o != s
                                           and (o in fs.OFFENSE_ALIGNMENT)
                                               != (s in fs.OFFENSE_ALIGNMENT)), None),
                           'anon': s in fs.ANONYMOUS, 'hasBall': s == 'rb'}
                       for s, (x, y) in row.items()},
        })
    return {'name': name, 'los': 0.0, 'result': out, 'frames': frames,
            'kind': 'run', 'recorded': True}


def captureRun(name, offense, defense, gap, seed=3):
    import random
    frames = []

    def watch(f, label):
        rb = f.get('rb')
        frames.append({
            'label': f"turn {f.tick}",
            'ball': None,
            'outcome': None,
            # What the CARRIER can see and do this turn, which is the whole question a run
            # asks: how clear is the lane he is in, and how much of his stride does the
            # traffic leave him.
            'lane': round(fs.laneClearance(f, rb, rb.y), 2) if rb else None,
            'stride': round(fs.trafficFraction(f, rb), 3) if rb else None,
            'actors': {s: {'x': round(a.x - f.los, 2), 'y': round(a.y, 2),
                           'side': 'off' if s in fs.OFFENSE_ALIGNMENT else 'def',
                           'job': type(a.objective).__name__ if a.objective else None,
                           'assignment': None,
                           'engagedWith': a.engagedWith,
                           'anon': s in fs.ANONYMOUS,
                           'hasBall': s == 'rb'}
                       for s, a in f.actors.items()},
        })

    out = I.resolveRun(offense, defense, gap=gap, rng=random.Random(seed), observer=watch)
    return {'name': name, 'los': 0.0, 'result': out, 'frames': frames, 'kind': 'run'}


def runRosters(seed=11):
    """Real players, because empty rosters make every carry identical.

    ⚠️ `resolveRun({}, {})` puts the default 80 on every man, so the back's depth at each
    turn has a standard deviation of 0.02 yards and three different carries draw the SAME
    picture. A viewer fed that shows a recording, not a model.
    """
    import random, realrun_check  # noqa: F401  (imports the real-roster pools)
    return None

QB = {'name': 'QB', 'accuracy': 84, 'instinct': 82, 'focus': 80,
      'discipline': 78, 'agility': 78, 'speed': 80, 'power': 78, 'armStrength': 84}


def defense():
    return {
        # A front a little above the 80 line, so the viewer shows a rush that sometimes
        # wins. Since the field took over the rush this no longer has to be detuned to be
        # watchable: at 80 against 80 the model sacks 2.0% and completes 66.3%.
        'rushers': [{'name': n, 'rating': 84, 'speed': 84} for n in ('DL1', 'DL2', 'DL3', 'DL4')],
        'coverage': {'wr1': {'name': 'CB1', 'coverage': 80, 'speed': 84, 'instinct': 78},
                     'wr2': {'name': 'CB2', 'coverage': 78, 'speed': 83, 'instinct': 77},
                     'te': {'name': 'DE', 'coverage': 72, 'speed': 78, 'instinct': 76}},
    }


PLAYS = [
    ('Verticals', {'receivers': {'wr1': {'route': 'go', 'speed': 88, 'hands': 82},
                                 'wr2': {'route': 'go', 'speed': 84, 'hands': 80},
                                 'te': {'route': 'seam', 'speed': 80, 'hands': 78}},
                   'throwBar': 34.0, 'patience': 3}),
    ('Slant / dig', {'receivers': {'wr1': {'route': 'slant', 'speed': 86, 'hands': 84},
                                   'wr2': {'route': 'slant', 'speed': 84, 'hands': 80},
                                   'te': {'route': 'dig', 'speed': 80, 'hands': 79}},
                     'throwBar': 34.0, 'patience': 3}),
    ('Quick game', {'receivers': {'wr1': {'route': 'hitch', 'speed': 84, 'hands': 83},
                                  'wr2': {'route': 'quickOut', 'speed': 85, 'hands': 81},
                                  'te': {'route': 'flat', 'speed': 79, 'hands': 80}},
                    'throwBar': 30.0, 'patience': 2}),
    ('Deep shot', {'receivers': {'wr1': {'route': 'post', 'speed': 90, 'hands': 84},
                                 'wr2': {'route': 'comeback', 'speed': 83, 'hands': 82},
                                 'te': {'route': 'curl', 'speed': 80, 'hands': 78}},
                   'throwBar': 38.0, 'patience': 4}),
    # ⚠️ THE BACK IS NOT ALWAYS A BLOCKER. Releasing him gives up a layer of protection
    # and buys a checkdown, and the trade is the point: the linebacker who would have
    # blitzed has to cover him instead, so the rush is a man lighter and the passer has
    # somewhere to go when nothing downfield opens.
    ('Checkdown', {'receivers': {'wr1': {'route': 'go', 'speed': 88, 'hands': 82},
                                 'wr2': {'route': 'curl', 'speed': 84, 'hands': 81},
                                 'te': {'route': 'dig', 'speed': 80, 'hands': 79},
                                 'rb': {'route': 'flat', 'speed': 85, 'hands': 80}},
                   'throwBar': 34.0, 'patience': 3}),
]

# ⚠️ SAMPLE BY OUTCOME, NOT BY SEED. Six takes off consecutive seeds is a fair sample of the
# league and therefore a USELESS viewer: 85% of carries in this model gain under three yards,
# so twenty-four random takes draw the same picture twenty-one times and the two interesting
# ones are whichever happened to land. The question a viewer has to answer is "what does a
# four-yard run look like, and how is it different from a seventy-five" -- which means one
# carry FROM EACH BAND, chosen because of what it did.
#
# ⚠️ THE SCAN IS THE HISTOGRAM TOO, so the shape on the page and the carries under it are the
# same measurement rather than two that can drift.
RUN_BANDS = [
    (-99.0,  0.0, 'stuffed'),
    (  0.0,  2.0, 'under 2'),
    (  2.0,  4.0, '2 to 4'),
    (  4.0,  7.0, '4 to 7'),
    (  7.0, 12.0, '7 to 12'),
    ( 12.0, 25.0, '12 to 25'),
    ( 25.0, 999.0, 'housed'),
]


def _oneRoster(rr, seed):
    """⚠️ TWO RNGs, ONE SEED. `carry()` consumes the generator it is handed, so a play run
    with a single rng cannot be replayed to capture frames -- the roster draw has already
    moved the stream on. Splitting them makes any carry reproducible from its seed alone."""
    import random
    return rr.carry(random.Random(seed))


def sampleRunsByBand(rr, perBand=3, tries=2600, concept='inside', focus=None):
    """⚠️ SWEEPS ARE SAMPLED SEPARATELY, not mixed into the inside bands. A sweep is a
    different PLAY, and averaging it into the same histogram hides both -- the question the
    page has to answer is what a sweep looks like AS a sweep."""
    import random
    # ⚠️ SAMPLE THE BAND THAT IS THE QUESTION. A third of every carry in this model LOSES
    # yardage against a real ~5%, so three examples of it and three of a housecall gives the
    # page equal weight on a 32% problem and a 4% one. `focus` oversamples without changing
    # the histogram, which is still measured over every carry.
    want = lambda name: (focus or {}).get(name, perBand)
    picked = {b[2]: [] for b in RUN_BANDS}
    counts = {b[2]: 0 for b in RUN_BANDS}
    total = 0
    wide = ('D-right', 'D-left')
    for k in range(tries):
        seed = 1000 + k * 7
        gap = wide[k % 2] if concept == 'sweep' else fs.GAP_ORDER[k % 6]
        off, dfn = _oneRoster(rr, seed)
        y = I.resolveRun(off, dfn, gap=gap, rng=random.Random(seed + 1),
                         concept=concept)['yards']
        total += 1
        for lo, hi, name in RUN_BANDS:
            if lo <= y < hi:
                counts[name] += 1
                if len(picked[name]) < want(name):
                    picked[name].append((name, seed, gap))
                break
    hist = [{'band': n, 'pct': round(100.0 * counts[n] / max(1, total), 1),
             'n': counts[n]} for _, _, n in RUN_BANDS]
    order = [(n, sd, g, concept) for _, _, n in RUN_BANDS for (n, sd, g) in picked[n]]
    return {'total': total, 'bands': hist}, order


if __name__ == '__main__':
    # ⚠️ SEVERAL TAKES OF EACH CONCEPT, NOT ONE. A single pinned seed makes the viewer a
    # recording: the same call always resolves the same way, so you cannot see whether a
    # concept has sensible variance, which is most of what there is to judge. Each play is
    # run TAKES times from consecutive seeds and the viewer cycles them.
    TAKES = 6
    out = []
    for name, concept in PLAYS:
        for take in range(TAKES):
            p = capture(name, concept, defense(), {'qb': QB}, seed=100 + take * 7)
            p['take'] = take + 1
            p['takes'] = TAKES
            p['kind'] = 'pass'
            out.append(p)
    # Runs, over REAL rosters — see `sampleRunsByBand`.
    # ⚠️  PRINTS ITS OWN REPORT AT IMPORT TIME, and this tool writes JSON
    # to stdout -- so importing it normally corrupts the file with a table of sack rates.
    import contextlib, io as _io
    with contextlib.redirect_stdout(_io.StringIO()):
        import realrun_check as _rr
    hist, picks = sampleRunsByBand(_rr, focus={'stuffed': 8, 'under 2': 5, '4 to 7': 4})
    sweepHist, sweepPicks = sampleRunsByBand(_rr, perBand=2, tries=1400, concept='sweep')
    for band, seed, gap, concept in picks + sweepPicks:
        off, dfn = _oneRoster(_rr, seed)
        # ⚠️ THE RECORDED PATH, NOT THE LIVE ONE. What the site plays back has to be a
        # RECORD -- re-running the sim for replay means every game re-renders differently the
        # moment a constant moves.
        label = band if concept == 'inside' else f'sweep · {band}'
        p = captureRunRecorded(label, off, dfn, gap, seed=seed + 1, concept=concept)
        p['band'] = band
        p['concept'] = concept
        out.append(p)
    print(json.dumps({'plays': out, 'hist': hist, 'sweepHist': sweepHist},
                     separators=(',', ':')))
