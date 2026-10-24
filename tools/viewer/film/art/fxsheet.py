"""The placeholder effects as transparent sprite strips for the film page: fx.png + fx.json.

Same drawing as the art board (gen3.effects), but only the effect itself -- no turf, no players -- so the page can lay
it over a real play. Each effect is one row of equal cells; `anchor` is the point the page puts on the spot.
Usage: python fxsheet.py HOME_ABBR AWAY_ABBR out_dir"""
import json
import math
import pathlib
import sys

import numpy as np
from PIL import Image

ART = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ART))
import gen  # noqa: E402
import gen2  # noqa: E402
from gen import Pic, C, lit, dk, WHITE  # noqa: E402
from gen2 import burst, ring, sparkle, shade_mask, ellmask, polymask, AMBER  # noqa: E402

KEY = (255, 0, 255)
DUST = [C('e2e8f0'), C('cbd5e1'), C('94a3b8')]
GOLD = [C('ffffff'), C('fef08a'), C('facc15'), C('ca8a04')]
GREEN = [C('86efac'), C('22c55e'), C('15803d')]
RED = [C('fca5a5'), C('ef4444'), C('b91c1c')]


def cell(w, h):
    p = Pic(w, h)
    p.a[:] = KEY
    return p


def puffs(c, cx, cy, spots, g, scale=1.0):
    for (dx, dy, r) in spots:
        m = ellmask(24, 20, 12, 10, (r + g * 0.8) * scale, (r + g * 0.8) * 0.6 * scale)
        shade_mask(c, m, DUST, cx + dx - 12, cy + dy - 10 - g // 2, outline=False)


def hit():
    """The tackle: a small burst, a big one, a ring of sparks, then dust."""
    out = []
    for k in range(7):
        c = cell(40, 34)
        cx, cy = 20, 14
        if k == 0:
            burst(c, cx, cy, 4, GOLD[:1] + GOLD[1:], rays=4, sharp=2)
        elif k == 1:
            burst(c, cx, cy, 12, [C('ffffff'), C('fef08a'), C('facc15'), C('ea580c')], rays=8, sharp=6, rot=0.4)
        elif k == 2:
            for j in range(8):
                a = j / 8 * 2 * math.pi + 0.4
                for r in (10, 11, 12):
                    c.px(cx + r * math.cos(a), cy + r * math.sin(a), C('fef08a') if r < 12 else C('ea580c'))
        else:
            g = k - 3
            for (dx, dy, r) in ((-8, 11, 3), (8, 12, 3.5), (0, 13, 2)):
                m = ellmask(9, 7, 4, 3, r * (1 + g * 0.15), r * 0.6)
                shade_mask(c, m, DUST, cx + dx - 4, cy + dy - 3 - g, outline=False)
        out.append(c)
    return out, (20, 14), 70


def catch():
    out = []
    for k in range(3):
        c = cell(28, 24)
        cx, cy = 14, 12
        if k == 0:
            m = polymask(28, 24, [(cx, cy - 6), (cx + 6, cy), (cx, cy + 6), (cx - 6, cy)])
            shade_mask(c, m, [WHITE, C('fef9c3'), C('fde68a')])
        elif k == 1:
            ring(c, cx, cy, 8, 8, C('fde68a'), outline=True, lit_front=False)
            sparkle(c, cx, cy, 1)
        else:
            for (dx, dy) in ((-10, -4), (10, -6), (-8, 8), (9, 6)):
                sparkle(c, cx + dx, cy + dy, 1)
        out.append(c)
    return out, (14, 12), 70


def alert():
    """The turnover '!': pop in over three frames, then four bob frames the page loops."""
    out = []
    for k, (s, bob) in enumerate([(8, 0), (20, 0), (14, 0), (14, 0), (14, -1), (14, 0), (14, 1)]):
        c = cell(24, 24)
        y = 2 + bob + (20 - s) // 2
        shade_mask(c, np.ones((s, s), bool), RED, 12 - s // 2, y)
        bar = max(2, s // 6)
        c.rect(12 - bar // 2, y + s // 6, bar, int(s * 0.45), WHITE)
        c.rect(12 - bar // 2, y + s - s // 6 - bar, bar, bar, WHITE)
        out.append(c)
    return out, (12, 23), 80


def bighit():
    """A sack: impact lines and stars at contact, then dust. The page jolts the screen itself."""
    out = []
    for k in range(8):
        c = cell(64, 56)
        cx, cy = 32, 26
        if k <= 2:
            for a in (-2.4, -1.6, -0.8, 0.2, 2.6):
                r0, r1 = 7 + k * 2, 10 + k * 3
                for r in range(r0, r1):
                    c.px(cx + r * math.cos(a), cy + r * math.sin(a), WHITE if r < r1 - 1 else C('fde68a'))
            for j, (dx, dy) in enumerate(((-6, -8), (8, -6), (1, -11))):
                sparkle(c, cx + dx, cy + dy - k, 1 if (k + j) % 2 == 0 else 0, GOLD)
        if k >= 2:
            puffs(c, cx, cy, ((-10, 17, 4), (12, 18, 5), (1, 21, 3)), k - 2)
        out.append(c)
    return out, (32, 26), 70


def sparkles():
    out = []
    for ramp in (GOLD, AMBER, [C('ffffff'), C('e9d5ff'), C('c084fc'), C('7c3aed')]):
        for s in range(3):
            c = cell(9, 9)
            sparkle(c, 4, 4, s, ramp)
            out.append(c)
    return out, (4, 4), 70


def kickcall(good):
    check = [(10, 32), (18, 24), (27, 33), (46, 13), (54, 21), (27, 48)]
    cross = [(15, 20), (20, 15), (32, 27), (44, 15), (49, 20), (37, 32), (49, 44), (44, 49), (32, 37), (20, 49), (15, 44), (27, 32)]
    out = []
    for t in range(2, 18):
        c = cell(64, 64)
        s = {2: 0.45, 3: 1.2}.get(t, 1.0)
        shake = [0, 2, -2, 1, -1, 0][t - 4] if 4 <= t <= 9 and not good else 0
        pts = [(32 + (x - 32) * s + shake, 32 + (y - 32) * s) for x, y in (check if good else cross)]
        shade_mask(c, polymask(64, 64, pts), GREEN if good else RED)
        if good and t >= 4:
            for j, (x, y) in enumerate(((8, 12), (56, 44), (44, 54), (50, 8))):
                sz = [0, 1, 2, 1, 0, -1][(t + j * 2) % 6]
                if sz >= 0:
                    sparkle(c, x, y, sz, [C('ffffff'), C('bbf7d0'), C('4ade80'), C('15803d')])
        out.append(c)
    return out, (32, 32), 80


def td(prim, sec):
    rng = np.random.default_rng(4)
    shows = [(0, 40, 34, prim), (6, 90, 50, sec), (12, 58, 30, WHITE), (16, 30, 60, sec)]
    conf = [(int(rng.integers(0, 128)), int(rng.integers(0, 136)), [prim, sec, WHITE][k % 3]) for k in range(36)]
    out = []
    for t in range(28):
        c = cell(128, 128)
        for (x0, y0, col) in conf:
            y = (y0 + 2 * t) % 136 - 4
            x = x0 + int(round(math.sin((t + x0) / 3)))
            c.px(x, y, col)
            c.px(x + (1 if (t + x0) % 2 else 0), y + (0 if (t + x0) % 2 else 1), dk(col, 0.3))
        for (tl, bx, by, col) in shows:
            age = (t - tl) % 28
            if age < 4:
                yy = 128 - (128 - by) * (age + 1) / 4
                c.px(bx, yy, WHITE)
                c.px(bx, yy + 1, lit(col, 0.4))
                c.px(bx, yy + 2, col)
            elif age < 12:
                k = age - 4
                R = 4 + k * 3.2
                drop = 0.18 * k * k
                for j in range(16):
                    a = j / 16 * 2 * math.pi + 0.1
                    for s_ in range(3):
                        r = R - s_ * 2
                        if r <= 0 or (k > 5 and (j + k) % 2):
                            continue
                        x, y = bx + r * math.cos(a), by + r * math.sin(a) + drop
                        cc = WHITE if s_ == 0 and k < 5 else lit(col, 0.4) if s_ == 0 else col if s_ == 1 else dk(col, 0.35)
                        c.px(x, y, cc)
                if k < 3:
                    sparkle(c, bx, by, 2 - k, [WHITE, lit(col, 0.5), col, dk(col, 0.4)])
        out.append(c)
    return out, (64, 100), 70


def marker(sec):
    c = cell(22, 10)
    ring(c, 11, 5, 8, 3, sec)
    return [c], (11, 5), 100


def main():
    home, away, outDir = sys.argv[1], sys.argv[2], pathlib.Path(sys.argv[3])
    T = {t['abbr']: t for t in json.load(open(ART / 'teams.json'))}
    gen.set_matchup(T[home], T[away])
    hp, hs = gen.PRIM, gen.SEC
    gen.set_matchup(T[away], T[home])
    ap, as_ = gen.PRIM, gen.SEC
    rows = {'hit': hit(), 'catch': catch(), 'alert': alert(), 'bighit': bighit(), 'sparkle': sparkles(),
            'good': kickcall(True), 'nogood': kickcall(False), 'td0': td(hp, hs), 'td1': td(ap, as_),
            'ring0': marker(hs), 'ring1': marker(as_)}
    W = max(len(f) * f[0].w for f, _, _ in rows.values())
    H = sum(f[0].h for f, _, _ in rows.values())
    sheet = np.zeros((H, W, 4), np.uint8)
    man, y = {}, 0
    for name, (frames, anchor, ms) in rows.items():
        w, h = frames[0].w, frames[0].h
        for i, f in enumerate(frames):
            a = np.clip(f.a, 0, 255).astype(np.uint8)
            alpha = np.where(np.all(a == KEY, axis=2), 0, 255).astype(np.uint8)
            sheet[y:y + h, i * w:(i + 1) * w, :3] = a
            sheet[y:y + h, i * w:(i + 1) * w, 3] = alpha
        man[name] = {'y': y, 'w': w, 'h': h, 'frames': len(frames), 'anchor': list(anchor), 'ms': ms}
        y += h
    outDir.mkdir(parents=True, exist_ok=True)
    Image.fromarray(sheet, 'RGBA').save(outDir / 'fx.png', optimize=True)
    json.dump(man, open(outDir / 'fx.json', 'w'))
    print('fx.png', W, H, len(man), 'effects')


if __name__ == '__main__':
    main()
