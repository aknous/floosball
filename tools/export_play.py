"""Dump a resolved play as JSON: every actor's position at every tick.

    .venv/bin/python tools/export_play.py > play.json

Feeds the play viewer. Deliberately dumb — it records what `field_state` produced and
makes no judgement about whether the play is any good, because the whole point is to
SEE what the model does rather than what it is supposed to do.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import initiative as I
import field_state as fs

def _side(slot):
    return 'off' if (slot in fs.OFFENSE_ALIGNMENT) else 'def'


def capture(concept, coverage=None, rounds=6, los=25.0):
    """Run one play and record every position at every tick.

    ⚠️ A REAL LINE OF SCRIMMAGE, NOT ZERO. `clampToField` holds everyone inside the field,
    so aligning at 0 puts the whole backfield behind the own goal line and flattens it —
    measured, the quarterback, the back and both rushers all collapsed onto (0, 0) and the
    drop looked like the QB running FORWARD. Positions are exported LOS-relative so the
    viewer's frame is unchanged.
    """
    routes = {r['slot']: r['route'] for r in concept if r.get('route')}
    # ⚠️ The TE's man is the DE and the RB's is the LB — floosball derives a player's
    # defensive position from his offensive one (QB->S, RB->LB, WR->CB, TE->DE), so this
    # is who those players ARE, not a scheme preference. The safety is left out on
    # purpose: unassigned, he drops into deep help, which is the point of him.
    coverage = coverage or {'cb1': 'wr1', 'cb2': 'wr2', 'de': 'te', 'lb': 'rb'}
    f = fs.FieldState(lineOfScrimmage=los).align(
        offenseSpeeds={r['slot']: r.get('speed', 84.0) for r in concept},
        attrs={r['slot']: r for r in concept})
    f.assignObjectives(routes=routes, coverage=coverage)

    frames = []

    def snap(label):
        frames.append({
            'label': label,
            'actors': {s: {'x': round(a.x - los, 2), 'y': round(a.y, 2),
                           'side': _side(s),
                           'job': type(a.objective).__name__ if a.objective
                                  else ('CoverMan' if isinstance(a.assignment, str)
                                        else ('CoverZone' if a.assignment is not None else None)),
                           'assignment': a.assignment if isinstance(a.assignment, str) else None,
                           'anon': s in fs.ANONYMOUS,
                           'engagedWith': a.engagedWith,
                           'hasBall': bool(a.hasBall)}
                       for s, a in f.actors.items()},
        })

    snap('snap')
    for rnd in range(1, rounds + 1):
        f.advance()
        snap(f'round {rnd}')
    return {
        'los': 0.0,
        'routes': routes,
        'frames': frames,
    }


PLAYS = [
    ('Verticals', [{'slot': 'wr1', 'route': 'go', 'speed': 88.0},
                   {'slot': 'wr2', 'route': 'go', 'speed': 84.0},
                   {'slot': 'te', 'route': 'seam', 'speed': 80.0}]),
    ('Slant / dig', [{'slot': 'wr1', 'route': 'slant', 'speed': 86.0},
                     {'slot': 'wr2', 'route': 'slant', 'speed': 84.0},
                     {'slot': 'te', 'route': 'dig', 'speed': 80.0}]),
    ('Quick game', [{'slot': 'wr1', 'route': 'hitch', 'speed': 84.0},
                    {'slot': 'wr2', 'route': 'quickOut', 'speed': 85.0},
                    {'slot': 'te', 'route': 'flat', 'speed': 79.0}]),
    ('Deep shot', [{'slot': 'wr1', 'route': 'post', 'speed': 90.0},
                   {'slot': 'wr2', 'route': 'comeback', 'speed': 83.0},
                   {'slot': 'te', 'route': 'curl', 'speed': 80.0}]),
]

if __name__ == '__main__':
    out = [{'name': name, **capture(concept)} for name, concept in PLAYS]
    print(json.dumps(out, indent=1))
