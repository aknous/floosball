"""Build the Field Viewer: a standalone page that replays plays from the spatial engine.

    .venv/bin/python tools/viewer/build.py [--pool N] [--per K] [--seed S] [--check]

Writes `tools/viewer/field_viewer.html`, with the plays embedded, ready to open or publish.
The page is `page.html`; the plays come from `export.py`, which records the engine without
steering it.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import export  # noqa: E402


def build(out=None, drills=False, **opts):
    doc = export.exportDrills() if drills else export.export(**opts)
    data = json.dumps(doc, separators=(',', ':')).replace('</', '<\\/')
    page = open(os.path.join(HERE, 'page.html')).read()
    html = page.replace('/*__PLAYS__*/null', data)
    if drills:
        html = html.replace('<title>Film Room</title>', '<title>Drill Room</title>', 1)
    out = out or os.path.join(HERE, 'drill_room.html' if drills else 'field_viewer.html')
    with open(out, 'w') as fh:
        fh.write(html)
    print(f"{len(doc['plays'])} plays -> {out} ({os.path.getsize(out) / 1e6:.1f} MB)")
    return out


if __name__ == '__main__':
    args = sys.argv[1:]
    build(next((a for a in args if a.endswith('.html')), None), drills='--drills' in args, **export.options(args))
