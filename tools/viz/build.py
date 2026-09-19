#!/usr/bin/env python3
"""Rebuild the Carry Frames viewer from live engine data.

    .venv/bin/python tools/viz/build.py [outfile]

⚠️ THE SOURCE USED TO LIVE IN A SESSION SCRATCHPAD, which is exactly as durable as the
session. The PUBLISHED page persists on its own, but without this the page could never be
rebuilt or updated -- and an artifact you cannot regenerate is a screenshot.

⚠️ IT REGENERATES FROM THE ENGINE rather than carrying baked data, so the page always shows
what the model does NOW. That is the point of it: the viewer is an instrument, and an
instrument showing last week's readings is worse than none.

Published at: https://claude.ai/code/artifact/5ec8c117-4f72-4c5c-957d-1ad532132f87
To update that page rather than create a second one, republish THIS file's output at the
same path, or pass the URL explicitly.
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, ROOT) if False else None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))


sys.path.insert(0, ROOT)


def runs():
    """Resolved runs plus the distribution they were drawn from.

    ⚠️ THE HISTOGRAM AND THE CARRIES COME FROM ONE SCAN. Measuring the shape separately from
    picking the examples is two measurements that can disagree, and the whole point of the
    page is that the examples ARE the shape.
    """
    raw = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'export_resolved.py')],
                         cwd=ROOT, capture_output=True, text=True).stdout
    doc = json.loads(raw)
    plays, hist = doc['plays'], doc['hist']
    out = []
    for p in (x for x in plays if x.get('kind') == 'run'):
        r = p['result']
        out.append({
            'name': p['name'], 'band': p.get('band'), 'gap': r.get('gap'),
            'concept': p.get('concept', 'inside'),
            'yards': round(r['yards'], 1),
            'atLine': round(r.get('atLine') or 0, 2),
            'after': round(r.get('afterContact') or 0, 2),
            'by': r.get('tackledBy'), 'moves': r.get('moves') or [],
            # ⚠️ TWO NEW COLUMNS, AND THEY ARE NOT THE SAME COLUMN. `HELD` is who has hands on
            # him (contact, ~1.3 yd); `ENG` is who he is assigned to (acquisition, 4.8 yd).
            # §44 measured them disagreeing on 64.6% of the tackles that decide the run game,
            # so a page that draws only one of them cannot show the thing worth looking at.
            'frames': [{'t': f['label'], 'lane': f['lane'], 'stride': f['stride'],
                        'rbv': f.get('rbv'),
                        'ev': f.get('events') or [],
                        'a': {s: [a['x'], a['y'], a['side'][0], 1 if a['anon'] else 0,
                                  a['engagedWith'] or '', a['job'] or '',
                                  a.get('catchR', 0), a.get('deflectR', 0),
                                  a.get('vx', 0), a.get('vy', 0),
                                  a.get('heldBy') or '', a.get('handsOn') or '',
                                  (a.get('aim') or [None, None])[0],
                                  (a.get('aim') or [None, None])[1],
                                  a.get('phase') or '']
                              for s, a in f['actors'].items()}}
                       for f in p['frames']],
        })
    # ⚠️ THE BODY SIZE COMES FROM THE ENGINE, NOT A COPY IN THE PAGE. The viewer draws players
    # at their real radius now, so a hardcoded duplicate is a constant that can go stale
    # silently -- and it did, the moment `BODY_RADIUS` was corrected from 1.1 to 0.5.
    # ⚠️ PASSES WERE EXPORTED ALL ALONG AND THROWN AWAY HERE. `export_resolved` has emitted
    # `kind: 'pass'` plays since it was written and this filtered to runs, so half the engine
    # had no viewer at all. They carry a DIFFERENT frame shape -- `actors` as dicts plus a
    # `ball`, where a run carries the compact array and a lane -- so they are converted to the
    # one the page draws rather than the page learning two.
    for p in (x for x in plays if x.get('kind') == 'pass'):
        r = p['result']
        out.append({
            'name': p['name'], 'band': None, 'gap': None, 'concept': 'pass',
            'take': p.get('take'), 'takes': p.get('takes'),
            'yards': round((r.get('airYards') or 0) + (r.get('yac') or 0), 1),
            'atLine': 0.0, 'after': round(r.get('yac') or 0, 2),
            'by': r.get('tackledBy') or r.get('sackedBy') or r.get('interceptedBy'),
            'moves': r.get('carrierMoves') or [],
            'pass': {'outcome': r.get('outcome'), 'target': r.get('target'),
                     'air': r.get('airYards'), 'yac': r.get('yac'),
                     'quality': r.get('throwQuality'), 'openness': r.get('openness'),
                     'overthrown': bool(r.get('overthrown')),
                     'airYards': r.get('airYards'), 'sep': r.get('sepAtCatch'),
                     'contested': bool(r.get('contested')),
                     'pressured': bool(r.get('pressured'))},
            # ⚠️ THE ARC RIDES ON THE PLAY, NOT THE FRAME. It is fixed the moment the ball
            # leaves his hand, so carrying a copy per frame would be the same polyline
            # forty times and a chance for two of them to disagree.
            'arc': next((f['ball']['arc'] for f in p['frames']
                         if f.get('ball') and f['ball'].get('arc')), None),
            'frames': [{'t': f['label'], 'lane': None, 'stride': None, 'ev': [],
                        'ball': ([f['ball']['x'], f['ball']['y'], f['ball'].get('z', 1.2)]
                                 if f.get('ball') else None),
                        'a': {s: [a['x'], a['y'], a['side'][0], 1 if a['anon'] else 0,
                                  a['engagedWith'] or '', a['job'] or '',
                                  a.get('catchR', 0), a.get('deflectR', 0),
                                  a.get('vx', 0), a.get('vy', 0),
                                  a.get('heldBy') or '', a.get('handsOn') or '',
                                  None, None, '']
                              for s, a in f['actors'].items()}}
                       for f in p['frames']],
        })
    import field_state as _fs
    return {'runs': out, 'hist': hist, 'sweepHist': doc.get('sweepHist'),
            'bodyYd': _fs.BODY_RADIUS}


def build(out):
    read = lambda n: open(os.path.join(HERE, n)).read()
    page = (read('head.html') + read('body.html')
            + read('app.js.html').replace('__RUNS__', json.dumps(runs(), separators=(',', ':'))))
    with open(out, 'w') as fh:
        fh.write(page)
    return len(page)


if __name__ == '__main__':
    dest = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'carry_frames.html')
    n = build(dest)
    print(f'wrote {dest}  ({n/1024:.0f} KB)')
