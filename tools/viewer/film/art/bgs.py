"""The stadium at each level as the film page's background: the whole field, end line to end line and beyond,
on the page's own grid (17.4 px a yard along, the field from row 100), and the same stadium from behind the kicker for
the page's kick camera (`gen2.kick_view`, a strip of the whole field: kick0-5.webp, and kick0d.webp, level 0
facing its diamond, and kicktop3-5.webp, the stands' tops; bg0-5h0/h1.webp and bg0-5a0/a1.webp, the home and the visiting fans cheering). Usage: python bgs.py HOME AWAY out_dir"""
import json
import pathlib
import sys

import numpy as np
from PIL import Image

ART = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ART))
import gen  # noqa: E402
import gen2  # noqa: E402

home, away, out = sys.argv[1], sys.argv[2], pathlib.Path(sys.argv[3])
T = {t['abbr']: t for t in json.load(open(ART / 'teams.json'))}
gen.set_matchup(T[home], T[away])
gen.set_camera(2436, 591)                 # the page puts its home goal line at (10 + 10) x 17.4 = 348 px
out.mkdir(parents=True, exist_ok=True)
CHEER_ROWS = 72                           # the stands, down to their front wall (the page's `STANDS_Y1` + 2)
for tier in range(6):
    pic, clean = gen.scene(tier)
    # no bench_people: the page draws the sideline live (its players, coaches and the chains move; painted in, they could not)
    Image.fromarray(np.clip(clean.a, 0, 255).astype(np.uint8)).save(out / f'bg{tier}.webp', lossless=True, method=6)
    print('bg', tier, (out / f'bg{tier}.webp').stat().st_size // 1024, 'KB', flush=True)
    # ⚠️ THE CROWD CHEERS FAN BY FAN (owner, 2026-11-23: *"the crowd cheering animation is weird. it seems like a whole
    # column of pixels raises up and down causing a wave effect"*). The page lifted four-pixel columns of the stands, seats,
    # rails and all. Here the same stands are drawn again with the fans cheering (`gen.fan`'s cheer pose: arms up, and
    # every other one a pixel higher, by the fan), twice, the two frames bobbing each fan on his own; the scene's seed is
    # the level's, so every fan is the same fan in the same seat. Only the stands' rows (`CHEER_ROWS`) are kept.
    # ⚠️ ONE SET PER CLUB (owner, 2026-12-02): bg{tier}h0/h1 the home fans cheering, bg{tier}a0/a1 the visitors' -- each
    # only the fans in that club's colours (`gen.fan`), so the home end's smattering of visitors stays down when the home
    # crowd gets up, and is what gets up when the visitors do. (They replaced bg{tier}c0/c1, every fan cheering.)
    for code, side in (('h', 'home'), ('a', 'away')):
        for t in (0, 1):
            gen.ANIM = {'mode': 'cheer', 't': t, 'side': side}
            _p, cheer = gen.scene(tier)
            gen.ANIM = None
            Image.fromarray(np.clip(cheer.a[:CHEER_ROWS], 0, 255).astype(np.uint8)).save(out / f'bg{tier}{code}{t}.webp', lossless=True, method=6)
gen.set_camera(960, 0)                    # the kick view is drawn on the game view's own 960-wide camera
for tier in range(6):
    strip = gen2.kick_view(actors=False, save_png=False, tier=tier, strip=True)
    Image.fromarray(np.clip(strip.a, 0, 255).astype(np.uint8)).save(out / f'kick{tier}.webp', lossless=True, method=6)
    print('kick', tier, (out / f'kick{tier}.webp').stat().st_size // 1024, 'KB', flush=True)
# level 0 facing the other end, the home end, where the baseball diamond is (the side view draws it by the home goal)
strip = gen2.kick_view(actors=False, save_png=False, tier=0, diamond=True, strip=True)
Image.fromarray(np.clip(strip.a, 0, 255).astype(np.uint8)).save(out / 'kick0d.webp', lossless=True, method=6)
print('kick 0d', (out / 'kick0d.webp').stat().st_size // 1024, 'KB', flush=True)
# what stands above the strip's top row at levels 3-5: the rest of the upper deck, its top and the sky (`gen2.kick_crown`)
for tier in (3, 4, 5):
    crown = gen2.kick_crown(tier)
    Image.fromarray(np.clip(crown.a, 0, 255).astype(np.uint8)).save(out / f'kicktop{tier}.webp', lossless=True, method=6)
    print('kick top', tier, (out / f'kicktop{tier}.webp').stat().st_size // 1024, 'KB', flush=True)
