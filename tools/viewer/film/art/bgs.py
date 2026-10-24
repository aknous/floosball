"""The stadium at each level as the film page's background: the whole field, end line to end line and beyond,
on the page's own grid (17.4 px a yard along, the field from row 100). Usage: python bgs.py HOME AWAY out_dir"""
import json
import pathlib
import sys

import numpy as np
from PIL import Image

ART = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ART))
import gen  # noqa: E402

home, away, out = sys.argv[1], sys.argv[2], pathlib.Path(sys.argv[3])
T = {t['abbr']: t for t in json.load(open(ART / 'teams.json'))}
gen.set_matchup(T[home], T[away])
gen.set_camera(2436, 591)                 # the page puts its home goal line at (10 + 10) x 17.4 = 348 px
out.mkdir(parents=True, exist_ok=True)
for tier in range(6):
    pic, clean = gen.scene(tier)
    # no bench_people: the page draws the sideline live (its players, coaches and the chains move; painted in, they could not)
    Image.fromarray(np.clip(clean.a, 0, 255).astype(np.uint8)).save(out / f'bg{tier}.webp', lossless=True, method=6)
    print('bg', tier, (out / f'bg{tier}.webp').stat().st_size // 1024, 'KB', flush=True)
