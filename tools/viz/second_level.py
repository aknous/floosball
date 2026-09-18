#!/usr/bin/env python3
"""Build "The Second Level" — a DEPTH-over-TIME view of a carry.

    .venv/bin/python tools/viz/second_level.py [outfile]

⚠️ THIS IS NOT ANOTHER FIELD REPLAY. `carry_frames.html` draws a play from above, which answers
"what happened"; three sessions of that have established that the run's faults are not at the
line. The open question is a DEPTH one -- the model's tackles land at roughly 0, 3 and 10 yards
with nothing between, and the 4-6 yard band is 7% against a real 17% -- so this plots every
defender's depth against time and asks whether a corridor exists that nobody covers.

⚠️ IT SHARES `head.html`'s TOKENS ON PURPOSE. The two pages are instruments for one engine and
should read as a pair; what differs is the axes, because the question differs.
"""
import collections
import json
import os
import random
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import contextlib, io as _io
with contextlib.redirect_stdout(_io.StringIO()):
    import realrun_check as RC
import field_state as FS
import initiative as I

ROLE = {'dl': 'line', 'lb': 'second', 'de': 'second', 's': 'deep', 'cb': 'wide'}


def roleOf(slot):
    for k, v in ROLE.items():
        if slot.startswith(k):
            return v
    return 'wide'


def sample(n=700, keep=14, seed=7):
    """One scan produces the carries AND the aggregate, so the examples ARE the shape.

    ⚠️ PER SLICE, NOT PER ROUND. `observer` fires once a round (0.75s), so a two-second carry is
    THREE frames -- enough for a field replay, useless for a time axis, and a chart drawn from it
    would read as three straight lines whatever the model did. `trajectory.Recorder` rides
    `onStep` at `MOVEMENT_SUBSTEPS / ROUND_SECONDS`, which is the rate the physics actually runs.
    """
    from trajectory import Recorder, decode
    rng = random.Random(seed)
    plays, tackles = [], []
    occupancy = collections.Counter()
    frames_seen = 0
    bandOf = lambda d: int(d // 2) * 2
    for i in range(n):
        off, dfn = RC.carry(rng)
        rec = Recorder(hz=FS.MOVEMENT_SUBSTEPS / 0.75)
        r = I.resolveRun(off, dfn, gap=FS.GAP_ORDER[i % 6], rng=rng, recorder=rec)
        payload = rec.payload()
        los = payload['los'] or 0.0
        hz = payload['hz'] or 4.0
        rows = []
        for k, frame in enumerate(decode(payload)):
            rb = frame.get('rb')
            if rb is None:
                continue
            row = {'t': round(k / hz, 2), 'rb': round(rb[0] - los, 2), 'd': {}}
            frames_seen += 1
            for slot, (x, _y) in frame.items():
                if slot in FS.OFFENSE_ALIGNMENT:
                    continue
                dep = x - los
                row['d'][slot] = round(dep, 2)
                if 0 <= dep < 22:
                    occupancy[bandOf(dep)] += 1
            rows.append(row)
        who = r.get('tackledBy')
        tackles.append({'by': who, 'role': roleOf(who or 'none'),
                        'yards': round(r['yards'], 2)})
        if len(plays) < keep and len(rows) > 3:
            plays.append({'gap': FS.GAP_ORDER[i % 6], 'yards': round(r['yards'], 2),
                          'by': who or 'none', 'role': roleOf(who or 'none'),
                          'rows': rows})
    return plays, tackles, occupancy, frames_seen, n


def build(out):
    plays, tackles, occupancy, frames, n = sample()
    bands = list(range(0, 22, 2))
    occ = [{'band': b, 'men': round(occupancy[b] / max(1, frames), 3)} for b in bands]
    # where tackles land, against real football
    real = {-2: 5, 0: 13, 2: 20, 4: 17, 6: 12, 8: 9, 10: 6, 12: 5, 14: 3, 16: 2, 18: 2, 20: 6}
    hist = collections.Counter()
    for t in tackles:
        hist[min(max(int(t['yards'] // 2) * 2, -2), 20)] += 1
    land = [{'band': b, 'pct': round(100 * hist[b] / max(1, len(tackles)), 1),
             'real': real.get(b, 0)} for b in range(-2, 22, 2)]
    byRole = collections.Counter(t['role'] for t in tackles)
    depthByRole = collections.defaultdict(list)
    for t in tackles:
        depthByRole[t['role']].append(t['yards'])
    roles = [{'role': r, 'pct': round(100 * byRole[r] / max(1, len(tackles)), 1),
              'p50': round(sorted(depthByRole[r])[len(depthByRole[r]) // 2], 1)}
             for r in ('line', 'second', 'deep', 'wide', 'none') if byRole[r]]
    align = {s: round(FS.DEFENSE_ALIGNMENT[s][0], 2) for s in FS.DEFENSE_ALIGNMENT}
    data = {'plays': plays, 'occ': occ, 'land': land, 'roles': roles,
            'align': align, 'n': n, 'los': 0.0}
    page = (open(os.path.join(HERE, 'head.html')).read()
            + open(os.path.join(HERE, 'second_body.html')).read()
            + open(os.path.join(HERE, 'second_app.js.html')).read()
              .replace('__DATA__', json.dumps(data, separators=(',', ':'))))
    with open(out, 'w') as fh:
        fh.write(page)
    return len(page)


if __name__ == '__main__':
    dest = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'second_level.html')
    print(f'wrote {dest}  ({build(dest)/1024:.0f} KB)')
