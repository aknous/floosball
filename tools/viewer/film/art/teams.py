"""Every team's stadium at each level, its kick view, kit card and crest icon, into teams/.
Team i hosts team i+1, so each kit shows once at home and once on the road.
Usage: python3 teams.py [start] [stop]"""
import json
import pathlib
import sys

import numpy as np
from PIL import Image

import gen
import gen2

HERE = pathlib.Path(__file__).parent
OUT = HERE / 'teams'
OUT.mkdir(exist_ok=True)
TEAMS = json.load(open(HERE / 'teams.json'))
TURF = gen.C('2f7d3a')
POSES = [(0, 0), (1, 2), (4, 1)]   # (sheet row, frame): stand, run, throw


def save(arr_or_pic, name):
    a = arr_or_pic.a if hasattr(arr_or_pic, 'a') else arr_or_pic
    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert('RGB')
    img.save(OUT / name, optimize=True)


def cell(row, frame, home):
    if gen.DRESSED:
        return gen.dressed_cell(gen.HOME_ABBR if home else gen.AWAY_ABBR, 'home' if home else 'away', 'c68642', row, frame)
    c = np.array(gen.SHEET.crop((frame * 32, row * 32, frame * 32 + 32, row * 32 + 32)))
    m = gen.kit(home, 'c68642')
    for y in range(32):
        for x in range(32):
            k = tuple(int(v) for v in c[y, x, :3])
            if c[y, x, 3] and k in m:
                c[y, x, :3] = m[k]
    return c


def kit_card(t):
    """Home kit, then the road kit (as worn at a dark-jerseyed home), three poses each."""
    W = 3 * 34 * 2 + 14
    card = np.zeros((36, W, 3), np.int16)
    card[:] = TURF
    plain_home = {'name': 'X', 'abbr': 'X', 'color': '#1f2937', 'secondary': '#475569', 'tertiary': '#1f2937'}
    for side, (home, away, is_home) in enumerate([(t, t, True), (plain_home, t, False)]):
        gen.set_matchup(home, away)
        for k, (row, frame) in enumerate(POSES):
            c = cell(row, frame, is_home)
            x0 = side * (3 * 34 + 14) + k * 34 + 1
            a = c[..., 3] > 0
            card[2:34, x0:x0 + 32][a] = c[..., :3][a]
    return card


def crest_icon(t):
    gen.set_matchup(t, t)
    arr = gen.crest(30, 30)
    return Image.fromarray(arr, 'RGBA')


def run(i):
    home, away = TEAMS[i], TEAMS[(i + 1) % len(TEAMS)]
    ab = home['abbr']
    gen.set_matchup(home, away)
    for tier in range(6):
        pic, _ = gen.scene(tier)
        save(pic, f'{ab}_L{tier}.png')
    gen.set_matchup(home, away)
    for tier in range(6):
        save(gen2.kick_view(actors=True, save_png=False, tier=tier), f'{ab}_kick{tier}.png')
    save(gen2.kick_view(actors=True, save_png=False, tier=0, diamond=True), f'{ab}_kick0d.png')
    save(kit_card(home), f'{ab}_kit.png')
    crest_icon(home).save(OUT / f'{ab}_crest.png', optimize=True)
    print(ab, flush=True)


if __name__ == '__main__':
    a = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    b = int(sys.argv[2]) if len(sys.argv) > 2 else len(TEAMS)
    for i in range(a, b):
        run(i)
