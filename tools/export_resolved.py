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
import field_state as fs
import rush as _rush


def capture(name, concept, defense, offense, depth=5.0, los=25.0, seed=3):
    import random
    frames = []

    def watch(st, label):
        f = st.field
        ball = None
        if st.target is not None and st.outcome:
            r = f.get(st.target['slot'])
            if r is not None:
                ball = {'to': st.target['slot'], 'x': round(r.x - los, 2), 'y': round(r.y, 2)}
        frames.append({
            'label': label,
            'ball': ball,
            'outcome': st.outcome,
            'actors': {s: {'x': round(a.x - los, 2), 'y': round(a.y, 2),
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


QB = {'name': 'QB', 'accuracy': 84, 'instinct': 82, 'focus': 80,
      'discipline': 78, 'agility': 78, 'speed': 80, 'power': 78, 'armStrength': 84}


def defense():
    return {
        # ⚠️ 68, NOT A LEAGUE-AVERAGE 80, AND THAT IS A VIEWER SETTING RATHER THAN A FIX.
        # `initiative.resolve()` standalone is not calibrated — it was only ever measured
        # through the engine adapter, which passes an `effectivePassRush` carrying
        # modifiers this offline path knows nothing about. Measured here over 200 plays a
        # rating: 68 gives 9.5% sacks and 61.5% completions, near real football's 7% and
        # 65%, while 82 gives 70.5% sacks and 19.5% completions. Every play would be a
        # sack and the viewer would show nothing but the rush.
        'rushers': [{'name': n, 'rating': 68, 'speed': 68} for n in ('DL1', 'DL2', 'DL3', 'DL4')],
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
]

if __name__ == '__main__':
    # Seeds chosen so each play resolves to something worth watching rather than four
    # sacks in a row. The viewer is for seeing the model work, not for sampling it.
    seeds = {'Verticals': 50, 'Slant / dig': 0, 'Quick game': 1, 'Deep shot': 50}
    out = []
    for name, concept in PLAYS:
        out.append(capture(name, concept, defense(), {'qb': QB}, seed=seeds.get(name, 3)))
    print(json.dumps(out, indent=1))
