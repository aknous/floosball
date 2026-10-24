"""Every club's crest as the stadium art paints it (crests/<Name>_256.png) and the club list the generators read
(teams.json), from config.json and the site's own avatar generator.

    .venv/bin/python tools/viewer/film/art/crests.py        (from the repo root; needs cairosvg)"""
import json
import os
import sys
import tempfile

import cairosvg

ROOT = os.getcwd()
sys.path.insert(0, ROOT)
from avatar_generator import AvatarGenerator  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
out = os.path.join(HERE, 'crests')
os.makedirs(out, exist_ok=True)
cfg = json.load(open(os.path.join(ROOT, 'config.json')))
gen = AvatarGenerator(cacheDir=tempfile.mkdtemp())
teams = []
for tid, t in enumerate(cfg['teams'], start=1):
    svg = gen.generateTeamAvatar(t['name'], t['color'], t['secondaryColor'], t.get('tertiaryColor', t['color']), 256, tid, t.get('logoInvert', False))
    cairosvg.svg2png(bytestring=svg.encode(), write_to=os.path.join(out, f"{t['name']}_256.png"), output_width=256, output_height=256)
    teams.append({'id': tid, 'city': t['city'], 'name': t['name'], 'abbr': t['abbr'], 'color': t['color'],
                  'secondary': t['secondaryColor'], 'tertiary': t.get('tertiaryColor', t['color'])})
json.dump(teams, open(os.path.join(HERE, 'teams.json'), 'w'), indent=1)
print(len(teams), 'crests ->', out)
