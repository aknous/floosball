"""Animated placeholder art: every board's animations as looping GIFs at native size, into anim/.

Built on gen.py (scenes, crowd), gen2.py (helpers, effects) and civ.py (the civilian rig).
"""
import math
import pathlib
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gen  # noqa: E402
import gen2  # noqa: E402
import civ  # noqa: E402
from gen import Pic, C, lit, dk, mix, BAYER4, OUTL, PRIM, SEC, WHITE, terrace  # noqa: E402
from gen2 import (spr, put, blit, silhouette, turf_cell, sparkle, burst, ring, ring_marker, plate,  # noqa: E402
                  shade_mask, ellmask, polymask, recolor, raw, kmap, palette_kit, AMBER, VIOLET, MINI)

gen.ROW.update({'throw': 4})
OUT = HERE / 'anim'
OUT.mkdir(exist_ok=True)
FONT = ImageFont.truetype(gen.INC_PATH, 11)
BALL = np.array(gen.BALL)
GAPC = C('0b1220')


# ---------------------------------------------------------------- output
def save_gif(frames, name, ms):
    ims = [Image.fromarray(np.clip(f.a, 0, 255).astype(np.uint8)) for f in frames]
    first = ims[0].quantize(colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    pal = [im.quantize(palette=first, dither=Image.Dither.NONE) for im in ims]   # every frame mapped the same way
    pal[0].save(OUT / f'{name}.gif', save_all=True, append_images=pal[1:], duration=ms, loop=0, disposal=1)
    print(name, frames[0].w, frames[0].h, len(frames))


def copy(p):
    q = Pic(p.w, p.h)
    q.a = p.a.copy()
    return q


def row(cells, gap=3):
    return gen2.strip(cells, gap)


def ball_cell(r, f):
    return BALL[r * 16:(r + 1) * 16, f * 16:(f + 1) * 16]


def put_ball(pic, x, y, r=4, f=0):
    b = ball_cell(r, f)
    for yy, xx in zip(*np.nonzero(b[..., 3] > 127)):
        pic.px(int(x) - 8 + xx, int(y) - 8 + yy, b[yy, xx, :3].astype(np.int16))


def plate_text(pic, x0, y0, w, name, bright=False):
    """The name, set in the site's Inconsolata at 11 px, inside a plate drawn at (x0, y0)."""
    im = Image.new('RGBA', (w, 14), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((w // 2 + 1, 7), name, font=FONT, anchor='mm',
                            fill=(255, 255, 255, 255) if bright else (226, 232, 240, 255))
    a = np.array(im)
    for y, x in zip(*np.nonzero(a[..., 3] > 0)):
        t = a[y, x, 3] / 255
        pic.px(x0 + x, y0 + y, mix(pic.get(x0 + x, y0 + y), a[y, x, :3].astype(np.int16), t))


# ---------------------------------------------------------------- sideline people
def side_bg(i):
    p = turf_cell(32, 32, i, tier=1)
    p.a = np.array([[dk(px, 0.1) for px in r] for r in p.a])
    return p


def civ_cell(bg, frame):
    c = copy(bg)
    put(c, frame, 16, 30)
    return c


def stamp_box_numeral(c, rows, n):
    pts = [(x, y) for y, r in enumerate(rows) for x, ch in enumerate(r) if ch == 'R']
    if not pts:
        return
    x0 = min(p[0] for p in pts)
    y0 = min(p[1] for p in pts)
    for gy, r in enumerate(MINI[n]):
        for gx, ch in enumerate(r):
            if ch == '#':
                c.px(x0 + 2 + gx, y0 + gy, OUTL)


def sideline():
    T = 16
    F = civ.FRAMES
    refHold = civ.frames('refPole', 'hold', 'ref', skin='8d5524')
    refWalk = civ.frames('refPole', 'walkHold', 'ref', skin='8d5524')
    box = civ.frames('refBox', 'hold', 'ref', skin='5c3a21')
    bgs = [side_bg(i) for i in range(20)]
    out = []
    for t in range(T):
        b = civ_cell(bgs[2], box[(t // 8) % 2])
        stamp_box_numeral(b, F['refBox']['hold'][(t // 8) % 2], '1234'[(t // 4) % 4])
        out.append(row([civ_cell(bgs[0], refHold[(t // 8) % 2]), civ_cell(bgs[1], refWalk[t % 8]), b]))
    save_gif(out, 'side_chain', 120)

    stand = civ.frames('coachSheet', 'stand', 'coach')
    walk = civ.frames('coachSheet', 'walk', 'coach')
    clap = civ.frames('coach', 'clap', 'coach')
    cele = civ.frames('coach', 'celebrate', 'coach')
    frus = civ.frames('coach', 'frustrated', 'coach')
    out = []
    for t in range(T):
        out.append(row([civ_cell(bgs[3], stand[(t // 8) % 2]), civ_cell(bgs[4], walk[t % 8]),
                        civ_cell(bgs[5], clap[(t // 2) % 2]), civ_cell(bgs[6], cele[(t // 3) % 2]),
                        civ_cell(bgs[7], frus[(t // 4) % 2])]))
    save_gif(out, 'side_coach', 120)

    a_st = civ.frames('asst', 'stand', 'asst', skin='f1c27d')
    a_cl = civ.frames('asst', 'clap', 'asst', skin='f1c27d')
    a_ce = civ.frames('asst', 'celebrate', 'asst', skin='f1c27d')
    b_st = civ.frames('benchHelmet', 'stand', 'bench', skin='8d5524', hair='1c1917')
    b_ce = civ.frames('bench', 'celebrate', 'bench', skin='8d5524', hair='1c1917')
    b_kn = civ.frames('bench', 'kneel', 'bench', skin='e0ac69', hair='d6b370')
    out = []
    for t in range(T):
        out.append(row([civ_cell(bgs[8], a_st[(t // 8) % 2]), civ_cell(bgs[9], a_cl[(t // 2) % 2]),
                        civ_cell(bgs[10], a_ce[(t // 3) % 2]), civ_cell(bgs[11], b_st[((t + 4) // 8) % 2]),
                        civ_cell(bgs[12], b_ce[(t // 3) % 2]), civ_cell(bgs[13], b_kn[0])]))
    save_gif(out, 'side_staff', 120)


# ---------------------------------------------------------------- name plate and marker
APPEAR = ['blank', 'line', 'over', 'plate']


def draw_plate(pic, x0, y0, kind, name, phase='plate', w=56):
    if phase == 'blank':
        return
    cx = x0 + w // 2
    if phase == 'line':
        pic.rect(cx - 22, y0 + 7, 44, 3, OUTL)
        pic.rect(cx - 21, y0 + 8, 42, 1, SEC)
        return
    if phase == 'over':
        pic.rect(cx - 31, y0 - 1, 62, 16, OUTL)
        pic.rect(cx - 30, y0, 60, 14, C('334155'))
        pic.rect(cx - 30, y0, 3, 14, lit(PRIM, 0.2))
        pic.rect(cx - 27, y0, 57, 1, lit(SEC, 0.4))
        return
    blit(pic, plate(w, kind), x0, y0)
    plate_text(pic, x0 + 2, y0, w - 4, name, bright=kind != 'plain')


def plates():
    # the in-game demo: the camera follows a ball carrier, ring pulsing, plate popping in above him
    _, clean = gen.scene(2)
    T = 32
    out = []
    cy = 352
    for t in range(T):
        cx = 520 + 6 * t
        sc = copy(clean)
        ring_marker(sc, cx, cy, [0, 1, 2, 1][(t // 3) % 4])
        cast = [('run', (t + 3) % 8, 'away', cx - 58 + t, cy + 16, False),
                ('run', (t + 6) % 8, 'away', cx - 72 + int(t * 1.4), cy - 20, False),
                ('run', (t + 1) % 8, 'home', cx + 24, cy - 10, False),
                ('runCarry', t % 8, 'home', cx, cy, False)]
        for (anim, f, kind, x, y, flip) in sorted(cast, key=lambda r: r[4]):
            put(sc, spr(anim, f, kind, ['8d5524', 'c68642', 'e0ac69', '5c3a21'][hash(anim + kind) % 4]), x, y, flip)
        phase = APPEAR[min(t, 3)] if t < 4 else 'plate'
        draw_plate(sc, cx - 28, cy - 49, 'carrier', 'M. FLOOS', phase)
        crop = Pic(160, 100)
        crop.a = sc.a[cy - 70:cy + 30, cx - 80:cx + 80].copy()
        out.append(crop)
    save_gif(out, 'plate_scene', 60)

    # the three plates with names; the powered one sparkles
    T = 12
    bgs = [turf_cell(70, 25, 1 + i) for i in range(3)]
    out = []
    for t in range(T):
        cells = []
        for i, kind in enumerate(('plain', 'carrier', 'powered')):
            c = copy(bgs[i])
            draw_plate(c, 7, 4, kind, 'M. FLOOS')
            if kind == 'powered':
                for j, (x, y) in enumerate(((4, 4), (65, 7), (62, 21), (3, 17), (34, 1))):
                    s = [0, 1, 2, 1, 0, -1][(t + j * 2) % 6]
                    if s >= 0:
                        sparkle(c, x, y, s)
            cells.append(c)
        out.append(row(cells, 4))
    save_gif(out, 'plate_kinds', 110)

    # pop in, hold, pop out
    seq = ['blank'] * 3 + ['line', 'over'] + ['plate'] * 14 + ['over', 'line'] + ['blank'] * 3
    bg = turf_cell(70, 25, 4)
    out = []
    for ph in seq:
        c = copy(bg)
        draw_plate(c, 7, 4, 'plain', 'M. FLOOS', ph)
        out.append(c)
    save_gif(out, 'plate_appear', 70)

    # the two marker options side by side: ring at the feet, icon above the head
    arrow = ['.#####.', '.#####.', '#######', '.#####.', '..###..', '...#...']
    am = np.array([[ch == '#' for ch in r] for r in arrow])
    me = [spr('stand', f, 'home') for f in (0, 1)]
    bgR, bgI = turf_cell(32, 42, 21), turf_cell(32, 42, 22)
    T = 24
    out = []
    for t in range(T):
        a = copy(bgR)
        if 18 <= t <= 19:
            ring_marker(a, 16, 40, pop=True)
        else:
            ring_marker(a, 16, 40, [0, 1, 2, 1][(t // 3) % 4])
        put(a, me[(t // 6) % 2], 16, 40, shadow=False)
        b = copy(bgI)
        put(b, me[(t // 6) % 2], 16, 40)
        shade_mask(b, am, [lit(SEC, 0.4), SEC, dk(SEC, 0.3)], 13, 1 + [0, 1, 2, 1][(t // 3) % 4])
        out.append(row([a, b], 6))
    save_gif(out, 'marker', 100)


# ---------------------------------------------------------------- effects
ME = [spr('run', f, 'home') for f in range(8)]
STAND = spr('stand', 0, 'home')


def fxbg(w, h, seed):
    return turf_cell(w, h, 40 + seed)


def ghost(c, rgba, ox, oy, col, dither=False):
    for y, x in zip(*np.nonzero(rgba[..., 3] > 127)):
        if dither and BAYER4[y % 4, x % 4] >= 0.5:
            continue
        c.px(ox + x, oy + y, col)


def broken(rgba, rng, p=0.35):
    s = rgba.copy()
    outl = np.all(s[..., :3] == np.array([0x0b, 0x12, 0x20]), axis=-1) & (s[..., 3] > 0)
    ys, xs = np.nonzero(outl)
    for k in range(len(ys)):
        if rng.random() < p:
            s[ys[k], xs[k], 3] = 0
    return s


def effects():
    rng = np.random.default_rng(4)
    # glitches, three levels. 1 and 2 are cosmetic: he ends where he would have. 3 changes the play.
    CYAN, RED = C('22d3ee'), C('ef4444')

    def tear(f, bands):                  # the sprite cut into horizontal bands, each slid sideways
        s = f.copy()
        for (y0, y1, dx) in bands:
            s[y0:y1] = np.roll(f[y0:y1], dx, axis=1)
        return s

    def split(c, f, ox, d=1):            # red and cyan copies either side: the chroma split
        ghost(c, f, ox - d, 0, RED)
        ghost(c, f, ox + d, 0, CYAN)

    def blocks(c, x, y, n, seed):        # little squares of corrupted pixels round him
        r = np.random.default_rng(seed)
        for _ in range(n):
            bx, by = x + int(r.integers(-14, 14)), y + int(r.integers(-12, 10))
            w, h = int(r.integers(2, 5)), int(r.integers(1, 3))
            col = [VIOLET[2], CYAN, VIOLET[3], OUTL][int(r.integers(0, 4))]
            for yy in range(by, by + h):
                for xx in range(bx, bx + w):
                    if (xx + yy) % 2 == 0 or col is not OUTL:
                        c.px(xx, yy, col)

    def dissolve(c, f, ox, k, seed):     # broken into scanlines that slide apart and thin out
        r = np.random.default_rng(seed)
        for y, x in zip(*np.nonzero(f[..., 3] > 127)):
            if y % 2 == k % 2 or r.random() < 0.25 * k:
                continue
            dx = (2 + k) * (1 if (y // 2) % 2 else -1)
            c.px(ox + x + dx, y, VIOLET[1] if (x + y) % 3 else CYAN)

    # levels 1 and 2 are a STATE for the whole play, not a blip (owner: a one-off was easy to miss). Between bursts he
    # carries a colour fringe -- level 2 adds scanlines crawling over him -- and a burst fires every half-second or so.
    def fringeOf(c, f, ox, d, dither):
        ghost(c, f, ox - d, 0, RED, dither=dither)
        ghost(c, f, ox + d, 0, CYAN, dither=dither)

    def scanlines(c, f, ox, t):
        for y, x in zip(*np.nonzero(f[..., 3] > 127)):
            if (y + t) % 5 == 0:
                c.px(ox + x + (t + y) % 3 - 1, y, VIOLET[1] if y % 2 else CYAN)

    # level 1: a faint fringe all play, a two-frame flicker every ~0.7 s
    bg = fxbg(48, 32, 1)
    out = []
    for t in range(24):
        c = copy(bg)
        f = ME[t % 8]
        if t in (5, 17):
            split(c, f, 8, 2)
            blit(c, f, 8, 0)
            c.px(10, 9, VIOLET[2])
            c.px(36, 17, CYAN)
        elif t in (6, 18):
            blit(c, tear(f, [(9, 13, 3), (19, 22, -2)]), 8, 0)
            c.px(34, 11, VIOLET[2])
            c.px(35, 11, VIOLET[2])
        else:
            put(c, f, 24, 30)
            fringeOf(c, f, 8, 1, True)
            blit(c, f, 8, 0)
        out.append(c)
    save_gif(out, 'fx_glitch1', 60)

    # level 2: a heavy fringe and crawling scanlines all play, a three-frame fit every ~0.35 s
    bg = fxbg(64, 32, 2)
    out = []
    fits = {3: 0, 4: 1, 5: 2, 10: 3, 11: 4, 12: 5, 17: 1, 18: 3, 19: 0, 24: 2, 25: 4, 26: 5}
    for t in range(28):
        c = copy(bg)
        f = ME[t % 8]
        k = fits.get(t)
        if k == 0:
            split(c, f, 16, 2)
            blit(c, silhouette(f, VIOLET[2]), 16, 0)
        elif k == 1:
            blit(c, tear(f, [(4, 10, -4), (10, 16, 3), (16, 22, -2), (22, 28, 5)]), 16, 0)
            blocks(c, 32, 16, 5, t)
        elif k == 2:
            ghost(c, f, 23, 0, VIOLET[3], dither=True)
            blit(c, broken(f, rng, 0.5), 16, 0)
            blocks(c, 32, 16, 3, t)
        elif k == 3:
            blit(c, tear(f, [(6, 12, 3), (12, 19, -4), (19, 26, 2)]), 16, 0)
            for x in range(64):
                c.px(x, 14, CYAN if x % 4 else VIOLET[1])
        elif k == 4:
            inv = f.copy()
            inv[..., :3] = 255 - inv[..., :3]
            blit(c, inv, 16, 0)
            blocks(c, 32, 16, 4, t)
        elif k == 5:
            split(c, f, 16, 1)
            blit(c, f, 16, 0)
        else:
            put(c, f, 32, 30)
            fringeOf(c, f, 16, 2 if t % 4 == 0 else 1, False)
            blit(c, f, 16, 0)
            scanlines(c, f, 16, t)
            if t % 3 == 0:
                blocks(c, 32, 16, 1, t)
        out.append(c)
    save_gif(out, 'fx_glitch2', 60)


    # level 3, through: he breaks up as the tackle arrives, the tackler dives through nothing,
    # and he comes back together on the far side and keeps going
    bg = fxbg(112, 36, 3)
    out = []
    for t in range(36):
        c = copy(bg)
        if t < 9:
            put(c, spr('ready', 0, 'away'), 62, 33, flip=True)
        elif t < 12:
            put(c, spr('dive', 0, 'away'), 56, 33, flip=True)
        else:
            put(c, spr('down', 0, 'away'), 54, 34, flip=True)
            if t < 17:                                     # dust where he landed
                g = t - 12
                for (x, y, r) in ((48, 32, 3), (60, 33, 3)):
                    m = ellmask(9, 7, 4, 3, r * (1 + g * 0.15), r * 0.6)
                    shade_mask(c, m, [C('e2e8f0'), C('cbd5e1'), C('94a3b8')], x - 4, y - 3 - g // 2, outline=False)
        f = spr('runCarry', t % 8, 'home')
        # he closes at a run, skips forward through the tackle while broken up, then runs on
        x = 8 + t * 3 if t <= 9 else {10: 42, 11: 54, 12: 68, 13: 82, 14: 84}.get(t, 84 + (t - 14) * 3)
        if t <= 8:
            put(c, f, x, 33)
        elif t == 9:
            split(c, f, x - 16, 2)
            blit(c, tear(f, [(8, 14, 2), (18, 24, -3)]), x - 16, 0)
        elif 10 <= t <= 12:
            dissolve(c, f, x - 16, t - 9, t)
            for j in range(3):                             # streaks running on ahead
                yy = 10 + j * 7
                for xx in range(x - 14, x + 8):
                    if (xx + j) % 3:
                        c.px(xx, yy, VIOLET[1] if xx % 2 else CYAN)
        elif t == 13:
            dissolve(c, f, x - 16, 1, t)
            blit(c, broken(f, rng, 0.6), x - 16, 0)
        elif t == 14:
            split(c, f, x - 16, 2)
            blit(c, f, x - 16, 0)
        elif x < 124:
            put(c, f, x, 33)
        out.append(c)
    save_gif(out, 'fx_glitch3_through', 70)

    # level 3, backwards: mid-stride he snaps back the way he came, trailing afterimages, stutters,
    # and has to run it again from there
    bg = fxbg(112, 32, 4)
    out = []
    path = [10 + 3 * t for t in range(13)]           # up to x 46 at t 12
    for t in range(36):
        c = copy(bg)
        f = ME[t % 8]
        if t <= 11:
            x = path[t]
            put(c, f, x, 30)
        elif t == 12:
            x = path[12]
            split(c, f, x - 16, 2)
            blit(c, tear(f, [(5, 12, -3), (14, 20, 4), (22, 27, -2)]), x - 16, 0)
            blocks(c, x, 16, 4, 5)
        elif t in (13, 14):
            x = 22
            for j, gx in enumerate((46, 38, 30)):          # afterimages back along the rewind
                if t == 14 and j == 0:
                    continue
                ghost(c, f, gx - 16, 0, [VIOLET[1], VIOLET[2], VIOLET[3]][j], dither=j > 0)
            for y in (9, 15, 21):
                for xx in range(x + 4, 50):
                    if xx % 3:
                        c.px(xx, y, CYAN if xx % 2 else VIOLET[1])
            blit(c, broken(f, rng, 0.4), x - 16, 0)
        elif t in (15, 16, 17):
            x = 22 + [2, -2, 1][t - 15]                   # the stutter
            split(c, f, x - 16, 1)
            blit(c, broken(f, rng, 0.3) if t < 17 else f, x - 16, 0)
        else:
            x = 22 + (t - 17) * 3
            put(c, f, x, 30)
        out.append(c)
    save_gif(out, 'fx_glitch3_back', 70)

    # the power-up: activation, a lit-up run with a sparkle trail, the fade
    bg = fxbg(64, 64, 4)
    colors = [C(c) for c in ('facc15', 'f8fafc', '22d3ee', 'f472b6', 'a3e635', 'fb923c')]
    runs = [raw('run', f) for f in range(8)]
    gold = [recolor(r, palette_kit(C('facc15'))) for r in runs]
    white = [recolor(r, palette_kit(C('fef9c3'))) for r in runs]
    sparks = []
    out = []
    for t in range(44):
        c = copy(bg)
        f = t % 8
        if 4 <= t <= 11:                                   # a quick flash through gold and white, no burst
            i = (t - 4) // 2
            body = [ME[f], gold[f], white[f], gold[f]][i]
        elif 12 <= t <= 35:
            body = recolor(runs[f], palette_kit(colors[(t // 2) % 6]))
            if t % 2 == 0:
                sparks.append([24, 30 + int(rng.integers(-8, 12)), t])
        elif 36 <= t <= 41:
            i = (t - 36) // 2
            if i == 0:
                body = gold[f]
            elif i == 1:
                body = ME[f].copy()
                for y_, x_ in zip(*np.nonzero(ME[f][..., 3] > 127)):
                    if BAYER4[y_ % 4, x_ % 4] < 0.5:
                        body[y_, x_] = gold[f][y_, x_]
            else:
                body = ME[f]
        else:
            body = ME[f]
        alive = []
        for s in sparks:
            age = t - s[2]
            if age < 7:
                sz = [1, 2, 2, 1, 1, 0, 0][age]
                sparkle(c, s[0] - age * 3, s[1] - age, sz)
                alive.append(s)
        sparks[:] = alive
        put(c, body, 32, 44)
        out.append(c)
    save_gif(out, 'fx_powerup', 70)

    # tackle: carrier runs into a diving tackler
    bg = fxbg(64, 32, 5)
    hit = [C('ffffff'), C('fef08a'), C('facc15'), C('ea580c')]
    away_dive = spr('dive', 0, 'away')
    out = []
    for t in range(24):
        c = copy(bg)
        if t < 8:
            put(c, spr('runCarry', t % 8, 'home'), 6 + t * 3, 30)
            put(c, spr('ready', 0, 'away'), 46, 30, flip=True)
        elif t < 11:
            put(c, away_dive, 38, 30, flip=True)
            put(c, spr('runCarry', t % 8, 'home'), 30, 30)
        else:
            put(c, spr('down', 0, 'home'), 34, 30)
            put(c, away_dive, 42, 28, flip=True)
        k = t - 9
        if k == 0:
            burst(c, 36, 16, 4, hit, rays=4, sharp=2)
        elif k == 1:
            burst(c, 36, 16, 12, hit, rays=8, sharp=6, rot=0.4)
        elif k == 2:
            for j in range(8):
                a = j / 8 * 2 * math.pi + 0.4
                for r in (10, 11, 12):
                    c.px(36 + r * math.cos(a), 16 + r * math.sin(a), hit[1] if r < 12 else hit[3])
        elif 3 <= k <= 6:
            for (x, y, r) in ((28, 27, 3), (44, 28, 3.5), (36, 29, 2)):
                m = ellmask(9, 7, 4, 3, r * (1 + (k - 3) * 0.15), r * 0.6)
                shade_mask(c, m, [C('e2e8f0'), C('cbd5e1'), C('94a3b8')], x - 4, y - 3 - (k - 3), outline=False)
        out.append(c)
    save_gif(out, 'fx_tackle', 70)

    # catch: the ball arrives, flash at the hands, he takes off
    bg = fxbg(44, 40, 6)
    out = []
    for t in range(20):
        c = copy(bg)
        if t < 6:
            put(c, spr('reach', 0, 'home'), 26, 38)
            put_ball(c, -2 + t * 4, 6 + t * 1, 0, t % 4)
        elif t < 9:
            put(c, spr('reach', 0, 'home'), 26, 38)
            k = t - 6
            if k == 0:
                m = polymask(44, 40, [(24, 4), (30, 10), (24, 16), (18, 10)])
                shade_mask(c, m, [WHITE, C('fef9c3'), C('fde68a')])
            elif k == 1:
                ring(c, 24, 10, 8, 8, C('fde68a'), outline=True, lit_front=False)
                sparkle(c, 24, 10, 1)
            else:
                for (x, y) in ((14, 6), (34, 4), (16, 18), (33, 16)):
                    sparkle(c, x, y, 1)
        else:
            put(c, spr('runCarry', t % 8, 'home'), 26, 38)
        out.append(c)
    save_gif(out, 'fx_catch', 70)

    # turnover alert: a red "!" pops over the ball and bobs. Fumbles and interceptions both.
    red = [C('fca5a5'), C('ef4444'), C('b91c1c')]

    def alert(c, cx, top, k):            # k frames since it appeared
        s = {0: 8, 1: 20, 2: 14}.get(k, 14)
        bob = [0, -1, 0, 1][(k // 3) % 4] if k > 2 else 0
        y = top + bob + (14 - s) // 2
        shade_mask(c, np.ones((s, s), bool), red, cx - s // 2, y)
        bar = max(2, s // 6)
        c.rect(cx - bar // 2, y + s // 6, bar, int(s * 0.45), WHITE)
        c.rect(cx - bar // 2, y + s - s // 6 - bar, bar, bar, WHITE)

    bg = fxbg(44, 44, 7)
    out = []
    for t in range(24):
        c = copy(bg)
        put(c, spr('down', 0, 'home'), 18, 42)
        bx = 34 + min(t, 6)
        by = 38 - [0, 3, 5, 3, 0, 1, 0][min(t, 6)]
        put_ball(c, bx, by, 6, 0)
        if t >= 3:
            alert(c, 22, 4, t - 3)
        out.append(c)
    save_gif(out, 'fx_alert', 80)

    # the same alert on an interception: the pass is picked off and he takes it the other way
    bg = fxbg(64, 48, 12)
    out = []
    for t in range(28):
        c = copy(bg)
        if t < 7:
            put(c, spr('reach', 0, 'away'), 32, 44, flip=True)
            put_ball(c, -2 + t * 5, 14 + t, 0, t % 4)
        else:
            put(c, spr('runCarry', t % 8, 'away'), 32, 44, flip=True)
            alert(c, 32, 2, t - 7)
        out.append(c)
    save_gif(out, 'fx_alert_int', 80)

    # first down: the line flashes, sparkles run up it
    bg = fxbg(32, 32, 8)
    out = []
    for t in range(16):
        c = copy(bg)
        if 4 <= t <= 6:
            w = [2, 5, 3][t - 4]
            for x in range(16 - w, 16 + w):
                d = abs(x - 15.5)
                c.rect(x, 0, 1, 32, WHITE if d < w * 0.4 else C('fef08a'))
        c.rect(15, 0, 2, 32, C('facc15'))
        if 6 <= t <= 12:
            for j, x in enumerate((11, 20, 12, 19)):
                y = 30 - (t - 6) * 4 - j * 7
                if 0 <= y < 32:
                    sparkle(c, x, y, 1 if (t + j) % 2 else 0, [C('ffffff'), C('fef08a'), C('facc15'), C('ca8a04')])
        out.append(c)
    save_gif(out, 'fx_firstdown', 70)

    # big hit: a sack. No explosion -- the frame jolts, a few impact stars, dust settles
    bg = fxbg(64, 64, 9)
    out = []
    for t in range(22):
        c = copy(bg)
        if t < 4:
            put(c, spr('throw', 0, 'home'), 26, 46)
            put(c, spr('run', t % 8, 'away'), 58 - t * 6, 46, flip=True)
        elif t < 6:
            put(c, spr('throw', 0, 'home'), 26, 46)
            put(c, spr('dive', 0, 'away'), 36, 44, flip=True)
        else:
            put(c, spr('down', 0, 'home'), 28, 48)
            put(c, spr('dive', 0, 'away'), 36, 44, flip=True)
        k = t - 4
        if 0 <= k <= 2:                                  # impact lines and stars at the contact
            for j, a in enumerate((-2.4, -1.6, -0.8, 0.2, 2.6)):
                r0, r1 = 7 + k * 2, 10 + k * 3
                for r in range(r0, r1):
                    c.px(30 + r * math.cos(a), 30 + r * math.sin(a), WHITE if r < r1 - 1 else C('fde68a'))
            for j, (x, y) in enumerate(((24, 22), (38, 24), (31, 19))):
                sparkle(c, x, y - k, 1 if (k + j) % 2 == 0 else 0, [C('ffffff'), C('fef08a'), C('facc15'), C('ca8a04')])
        if 2 <= k <= 7:                                  # dust kicked up
            g = k - 2
            for (x, y, r) in ((20, 47, 4), (42, 48, 5), (31, 51, 3)):
                m = ellmask(24, 20, 12, 10, r + g * 0.8, (r + g * 0.8) * 0.6)
                shade_mask(c, m, [C('e2e8f0'), C('cbd5e1'), C('94a3b8')], x - 12, y - 10 - g // 2, outline=False)
        shake = {0: 3, 1: -2, 2: 1}.get(k, 0)           # the jolt
        if shake:
            c.a = np.roll(c.a, shake, axis=1)
        out.append(c)
    save_gif(out, 'fx_bighit', 70)

    # kick good / no good: pop in, settle, sparkle (and the X shakes)
    bgG, bgN = fxbg(64, 64, 10), fxbg(64, 64, 11)
    check = [(10, 32), (18, 24), (27, 33), (46, 13), (54, 21), (27, 48)]
    cross = [(15, 20), (20, 15), (32, 27), (44, 15), (49, 20), (37, 32), (49, 44), (44, 49), (32, 37), (20, 49), (15, 44), (27, 32)]
    green = [C('86efac'), C('22c55e'), C('15803d')]

    def scaled(pts, s, dx=0):
        return [(32 + (x - 32) * s + dx, 32 + (y - 32) * s) for x, y in pts]
    out = []
    for t in range(18):
        a, b = copy(bgG), copy(bgN)
        s = {0: 0, 1: 0, 2: 0.45, 3: 1.2}.get(t, 1.0)
        if s:
            shade_mask(a, polymask(64, 64, scaled(check, s)), green)
            shake = [0, 2, -2, 1, -1, 0][t - 4] if 4 <= t <= 9 else 0
            shade_mask(b, polymask(64, 64, scaled(cross, s, shake)), red)
            if t >= 4:
                for j, (x, y) in enumerate(((8, 12), (56, 44), (44, 54), (50, 8))):
                    sz = [0, 1, 2, 1, 0, -1][(t + j * 2) % 6]
                    if sz >= 0:
                        sparkle(a, x, y, sz, [C('ffffff'), C('bbf7d0'), C('4ade80'), C('15803d')])
        out.append(row([a, b], 3))
    save_gif(out, 'fx_kick', 80)

    # touchdown: fireworks launch, burst and fall; confetti all the while
    bg = fxbg(128, 128, 12)
    shows = [(0, 40, 34, PRIM), (6, 90, 50, SEC), (12, 58, 30, WHITE), (16, 30, 60, SEC)]
    conf = [(int(rng.integers(0, 128)), int(rng.integers(0, 136)), [PRIM, SEC, WHITE][k % 3]) for k in range(36)]
    out = []
    for t in range(28):
        c = copy(bg)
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
                        if r <= 0:
                            continue
                        x, y = bx + r * math.cos(a), by + r * math.sin(a) + drop
                        cc = WHITE if s_ == 0 and k < 5 else lit(col, 0.4) if s_ == 0 else col if s_ == 1 else dk(col, 0.35)
                        if k > 5 and (j + k) % 2:
                            continue
                        c.px(x, y, cc)
                if k < 3:
                    sparkle(c, bx, by, 2 - k, [WHITE, lit(col, 0.5), col, dk(col, 0.4)])
        out.append(c)
    save_gif(out, 'fx_td', 70)


# ---------------------------------------------------------------- weather
WRAP = 96


def wbase(seed, player=True, t=0):
    t_ = gen2.wtile(seed, player=False)
    if player:
        put(t_, ME[(t + seed) % 8], 34, 62)
    return t_


def pnoise(w, h, cell, seed):
    """Value noise that wraps horizontally at w, so it can scroll forever."""
    rng = np.random.default_rng(seed)
    gw = w // cell
    gh = h // cell + 2
    g = rng.random((gh, gw))
    out = np.zeros((h, w))
    for y in range(h):
        fy = y / cell
        y0 = int(fy)
        ty = fy - y0
        ty = ty * ty * (3 - 2 * ty)
        for x in range(w):
            fx = x / cell
            x0 = int(fx)
            tx = fx - x0
            tx = tx * tx * (3 - 2 * tx)
            a, b = g[y0, x0 % gw], g[y0, (x0 + 1) % gw]
            cc, d = g[y0 + 1, x0 % gw], g[y0 + 1, (x0 + 1) % gw]
            out[y, x] = (a + (b - a) * tx) * (1 - ty) + (cc + (d - cc) * tx) * ty
    return out


class Overlay(Pic):
    """A weather layer drawn on its own, so the viewer can fade it over the field as a whole."""
    def __init__(self, w=88, h=88):
        super().__init__(w, h)
        self.m = np.zeros((h, w), bool)

    def px(self, x, y, c):
        x, y = int(x), int(y)
        if 0 <= x < self.w and 0 <= y < self.h:
            self.a[y, x] = c
            self.m[y, x] = True

    def rect(self, x, y, w, h, c):
        for yy in range(int(y), int(y + h)):
            for xx in range(int(x), int(x + w)):
                self.px(xx, yy, c)


PLAYER_BOX = (18, 30, 50, 64)


def composite(tl, ov, alpha, playerScale=1.0):
    """Fade a weather layer over the tile; lighter still where the player is, so the action reads."""
    for y, x in zip(*np.nonzero(ov.m)):
        a = alpha
        if PLAYER_BOX[0] <= x < PLAYER_BOX[2] and PLAYER_BOX[1] <= y < PLAYER_BOX[3]:
            a *= playerScale
        tl.a[y, x] = mix(tl.a[y, x], ov.a[y, x], a)


def haze(tile, noise, shift, density, col, col2, region=None):
    for y in range(88):
        for x in range(88):
            if region and region[0] <= x < region[2] and region[1] <= y < region[3]:
                d = density * 0.3
            else:
                d = density
            dd = d * (0.55 + 0.9 * noise[y, (x + shift) % WRAP])
            b = BAYER4[y % 4, x % 4]
            if b < dd:
                tile.px(x, y, col2 if b < dd * 0.4 else col)


def weather_rows():
    rng = np.random.default_rng(77)
    rows = {}

    # rain: drops fall at a speed that wraps exactly, splashes pop and fade
    T = 24
    drops = [[(int(rng.integers(0, WRAP)), int(rng.integers(0, WRAP)), ln) for _ in range(n)]
             for n, ln in ((30, 4), (70, 5), (110, 7))]
    splashes = [[(int(rng.integers(4, 84)), int(rng.integers(10, 86)), int(rng.integers(0, 8))) for _ in range(n)]
                for n in (2, 8, 18)]
    base = [gen2.wtile(k, player=False) for k in range(3)]
    gen2.dark_layer(base[2], 0.3)
    frames = []
    for t in range(T):
        tiles = []
        for k in range(3):
            tl = copy(base[k])
            put(tl, ME[(t + k) % 8], 34, 62)
            v, slant = (8, 8, 12)[k], (0, 0.3, 0.45)[k]
            ov = Overlay()
            for (x0, y0, ln) in drops[k]:
                y = (y0 + v * t) % WRAP - 4
                x = (x0 - slant * y) % WRAP - 4
                for i in range(ln):
                    ov.px(x - slant * i, y + i, C('e0f0ff') if i == ln - 1 else C('9ec5f0'))
            for (x, y, ph) in splashes[k]:
                age = (t - ph) % 8
                if age == 0:
                    ov.px(x, y, WHITE)
                elif age == 1:
                    ov.px(x - 1, y, C('dbeafe'))
                    ov.px(x + 1, y, C('dbeafe'))
                    ov.px(x, y - 1, WHITE)
                elif age == 2:
                    ov.px(x - 2, y, C('bfdbfe'))
                    ov.px(x + 2, y, C('bfdbfe'))
            composite(tl, ov, (0.45, 0.5, 0.55)[k])
            tiles.append(tl)
        frames.append(gen2.strip(tiles, 8))
    rows['rain'] = (frames, 60)

    # snow: flakes drift down with a sway, the field whitens with intensity
    T = 48
    flakes = [[(int(rng.integers(0, WRAP)), int(rng.integers(0, WRAP)), rng.random() * 6.28, int(rng.integers(0, 3)))
               for _ in range(n)] for n in (25, 60, 130)]
    base = []
    for k in range(3):
        tl = gen2.wtile(3 + k, player=False)
        if k >= 1:
            cover = 0.35 if k == 1 else 0.85
            for y in range(88):
                for x in range(88):
                    b = BAYER4[y % 4, x % 4]
                    c_ = tl.get(x, y)
                    if b < cover and c_[1] > c_[0]:
                        tl.px(x, y, C('eef2f7') if b < cover * 0.6 else C('cbd5e1'))
            for i in range(4):
                fx, fy = 6 + i * 6, 60 + (i % 2) * 3
                tl.rect(fx, fy, 3, 2, C('94a3b8'))
                tl.px(fx, fy, C('64748b'))
        base.append(tl)
    frames = []
    for t in range(T):
        tiles = []
        for k in range(3):
            tl = copy(base[k])
            put(tl, ME[(t // 2 + k) % 8], 34, 62, shadow=k == 0)
            v = (2, 2, 4)[k]
            ov = Overlay()
            for (x0, y0, ph, sz) in flakes[k]:
                y = (y0 + v * t) % WRAP - 4
                x = x0 + round(2 * math.sin(2 * math.pi * 2 * t / T + ph))
                if sz == 2 and k:
                    for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
                        ov.px(x + dx, y + dy, WHITE if (dx, dy) == (0, 0) else C('dbe4ee'))
                else:
                    ov.px(x, y, WHITE)
            if k == 2:
                haze(ov, pnoise(WRAP, 88, 24, 5), t * 2, 0.18, C('e2e8f0'), C('f1f5f9'))
            composite(tl, ov, (0.8, 0.75, 0.6)[k])
            tiles.append(tl)
        frames.append(gen2.strip(tiles, 8))
    rows['snow'] = (frames, 80)

    # fog: banks drift across; a thin veil over the player keeps him readable
    T = 48
    nz = pnoise(WRAP, 88, 24, 11)
    frames = []
    for t in range(T):
        tiles = []
        for k, d in enumerate((0.18, 0.4, 0.65)):
            tl = gen2.wtile(6 + k, player=False)
            ov = Overlay()
            haze(ov, nz, t * 2 + k * 30, d, C('cbd5e1'), C('e2e8f0'))
            composite(tl, ov, (0.55, 0.65, 0.75)[k])          # banks lying on the field, under the players
            put(tl, ME[(t // 2 + k) % 8], 34, 62)
            composite(tl, ov, (0.12, 0.16, 0.2)[k])           # and a thin veil drifting over them
            tiles.append(tl)
        frames.append(gen2.strip(tiles, 8))
    rows['fog'] = (frames, 90)

    # wind: swirling gusts that curl as they travel, leaves and litter riding the curls
    T = 24

    def curl(x0, y0, r, v, loops, ph, tau):
        w = 2 * math.pi * loops / T
        return x0 + v * tau + r * math.sin(w * tau + ph), y0 + r * 0.7 * math.cos(w * tau + ph)
    gusts = []
    for k, (n, v, loops, r) in enumerate(((5, 4, 1, 7), (8, 4, 2, 10), (12, 8, 3, 11))):
        gusts.append([(int(rng.integers(0, WRAP)), int(rng.integers(8, 80)), r * (0.7 + 0.6 * rng.random()), v, loops,
                       rng.random() * 6.28) for _ in range(n)])
    trail = [C('f8fafc'), C('e2e8f0'), C('cbd5e1'), C('94a3b8')]
    leafcol = [C('ea580c'), C('a16207'), C('65a30d')]
    junk = [C('f472b6'), C('22d3ee'), C('facc15'), C('a3e635')]
    frames = []
    for t in range(T):
        tiles = []
        for k in range(3):
            tl = gen2.wtile(9 + k, player=False)
            put(tl, ME[(t + k) % 8], 34, 62)
            ov = Overlay()
            for gi, (x0, y0, r, v, loops, ph) in enumerate(gusts[k]):
                tail = (5, 7, 9)[k]
                steps = int(tail / 0.05)
                prev = None
                for s_ in range(steps):
                    tau = t - s_ * 0.05
                    x, y = curl(x0, y0, r, v, loops, ph, tau)
                    x = x % WRAP - 4
                    age = s_ / steps
                    col = trail[min(3, int(age * 4))]
                    if age > 0.8 and (s_ // 6) % 2:
                        prev = None
                        continue
                    if prev is not None and abs(prev[0] - x) < 6:
                        n = int(max(abs(prev[0] - x), abs(prev[1] - y))) + 1
                        for i in range(n + 1):
                            ov.px(prev[0] + (x - prev[0]) * i / n, prev[1] + (y - prev[1]) * i / n, col)
                    if s_ < steps * 0.12 and k:
                        ov.px(x, y + 1, trail[1])
                    prev = (x, y)
                if gi % 2 == 0:
                    x, y = curl(x0, y0, r, v, loops, ph, t + 0.5)
                    x = x % WRAP - 4
                    col = leafcol[gi % 3]
                    if (t + gi) % 2:
                        tl.rect(x, y, 2, 2, col)
                        tl.px(x + 1, y + 1, dk(col, 0.4))
                    else:
                        tl.rect(x, y, 2, 1, col)
                        tl.px(x, y + 1, dk(col, 0.4))
                elif k == 2:
                    x, y = curl(x0, y0, r, v, loops, ph, t - 1.5)
                    x = x % WRAP - 4
                    if gi % 4 == 1:
                        tl.rect(x, y, 3, 2, C('f8fafc'))
                        tl.px(x + 2, y + 1, C('94a3b8'))
                    else:
                        tl.px(x, y, junk[gi % 4])
            composite(tl, ov, (0.45, 0.45, 0.5)[k])
            tiles.append(tl)
        frames.append(gen2.strip(tiles, 8))
    rows['wind'] = (frames, 60)

    # dust: a drifting haze, rocks falling through it, puffs where they land
    T = 48
    nz = pnoise(WRAP, 88, 16, 13)
    rocks = [[(int(rng.integers(4, 84)), int(rng.integers(0, WRAP))) for _ in range(n)] for n in (0, 3, 5)]
    frames = []
    for t in range(T):
        tiles = []
        for k, d in enumerate((0.15, 0.35, 0.6)):
            tl = gen2.wtile(12 + k, player=False)
            ov = Overlay()
            haze(ov, nz, t * 2 + k * 20, d, C('c2a06b'), C('d6b98c'))
            composite(tl, ov, (0.55, 0.65, 0.75)[k])
            put(tl, ME[(t // 2 + k) % 8], 34, 62)
            composite(tl, ov, (0.12, 0.16, 0.2)[k])
            for (x, y0) in rocks[k]:
                y = (y0 + 4 * t) % WRAP - 4
                shade_mask(tl, ellmask(5, 5, 2, 2, 2.2, 2.2), [C('a8a29e'), C('78716c'), C('57534e')], x, y)
                if 80 <= y < 88:
                    shade_mask(tl, ellmask(9, 5, 4, 2.5, 4, 2.2), [C('e7d3ad'), C('d6b98c'), C('b0915f')], x - 2, 82, outline=False)
            tiles.append(tl)
        frames.append(gen2.strip(tiles, 8))
    rows['dust'] = (frames, 80)

    # light and dark: gloom, a follow spot that tracks him, a power cut that flickers
    T = 24
    frames = []
    for t in range(T):
        tiles = []
        tl = gen2.wtile(15, player=False)
        put(tl, ME[t % 8], 34, 62)
        gen2.dark_layer(tl, 0.4)
        tiles.append(tl)
        tl = gen2.wtile(16, player=False)
        put(tl, ME[(t + 1) % 8], 34, 62)
        gen2.dark_layer(tl, 0.75, spot=(34 + round(2 * math.sin(2 * math.pi * t / T)), 50), spot_r=22)
        tiles.append(tl)
        tl = gen2.wtile(17, player=False)
        put(tl, ME[(t + 2) % 8], 34, 62)
        if t in (8, 9, 15, 19):
            gen2.dark_layer(tl, 1.0)
        else:
            gen2.dark_layer(tl, 1.0, spot=(34, 50), spot_r=17)
        tiles.append(tl)
        frames.append(gen2.strip(tiles, 8))
    rows['dark'] = (frames, 80)

    # heat: rows shimmer in a travelling wave, sparks rise, flare-ups flicker
    T = 24
    sparks = [[(int(rng.integers(0, 88)), int(rng.integers(0, WRAP))) for _ in range(n)] for n in (0, 6, 16)]
    frames = []
    for t in range(T):
        tiles = []
        for k in range(3):
            tl = gen2.wtile(18 + k, player=False)
            put(tl, ME[(t + k) % 8], 34, 62)
            if k:
                src = tl.a.copy()
                for y in range(88):
                    if (y // 3) % 2 == 0:
                        s = int(round(1.0 * math.sin(y / 2.0 + 2 * math.pi * 2 * t / T)))
                        tl.a[y] = np.roll(src[y], s, axis=0)
            for y in range(0, 88, 7):
                for x in range(88):
                    if BAYER4[y % 4, x % 4] < (0.15, 0.3, 0.5)[k] and (x + y * 3 + t) % 5 == 0:
                        tl.px(x, y, lit(tl.get(x, y), 0.25))
            for (x, y0) in sparks[k]:
                y = (y0 - 4 * t) % WRAP - 4
                tl.px(x, y, C('fde047'))
                tl.px(x, y + 1, C('f97316'))
                tl.px(x, y + 2, C('b45309'))
            if k == 2:
                for i, (x, y) in enumerate(((12, 78), (74, 72))):
                    h = 5 + (t + i * 2) % 4
                    for j in range(h):
                        w_ = 2 - abs(j - h // 2) // 2
                        for dx in range(-w_, w_ + 1):
                            tl.px(x + dx, y - j, [C('fffbe6'), C('fde047'), C('f97316'), C('dc2626')][min(3, abs(dx) + j // 3)])
            tiles.append(tl)
        frames.append(gen2.strip(tiles, 8))
    rows['heat'] = (frames, 70)

    # ground water and goo: a puddle that ripples, mud he splashes through, a flood
    T = 24
    WATER, MUD, GOO = gen2.WATER, gen2.MUD, gen2.GOO
    frames = []
    for t in range(T):
        tiles = []
        tl = turf_cell(88, 88, 81)
        tl.rect(58, 0, 2, 88, C('eef2f0'))
        gen2.puddle(tl, 18, 72, 12, 5, WATER)
        r = (t % 8) * 0.9
        if r > 0.5:
            for (x, y) in gen2.ring_pts(16, 72, r * 1.6, r * 0.6):
                if gen2.ellmask(88, 88, 18, 72, 12, 5)[min(87, max(0, y)), min(87, max(0, x))]:
                    tl.px(x, y, WATER[3])
        put(tl, ME[t % 8], 34, 62)
        tiles.append(tl)
        tl = turf_cell(88, 88, 82)
        tl.rect(58, 0, 2, 88, C('eef2f0'))
        gen2.puddle(tl, 36, 62, 22, 8, MUD)
        gen2.puddle(tl, 72, 20, 9, 4, GOO)
        tl.px(68 + (t // 3) % 6, 19, C('fef08a'))
        put(tl, ME[(t + 1) % 8], 34, 62)
        if (t + 1) % 4 == 0:
            for (x, y) in ((28, 58), (42, 59), (31, 56), (39, 56)):
                tl.px(x, y, MUD[3])
        tiles.append(tl)
        tl = turf_cell(88, 88, 83)
        for y in range(38, 88):
            for x in range(88):
                cc = WATER[1] if BAYER4[(y + t // 2) % 4, (x + t) % 4] < 0.8 else WATER[3]
                tl.px(x, y, WATER[3] if y == 38 else cc)
        tl.rect(58, 0, 2, 38, C('eef2f0'))
        put(tl, ME[(t + 2) % 8], 34, 62, shadow=False)
        age = t % 4
        crown = [((26, 60), (43, 59)), ((24, 57), (45, 56), (30, 55), (40, 54)), ((22, 59), (47, 58)), ()][age]
        for (x, y) in crown:
            tl.px(x, y, WHITE)
            tl.px(x, y + 1, C('dbeafe'))
        rr = 6 + age * 3
        for (x, y) in gen2.ring_pts(34, 63, rr, rr * 0.3):
            if y > 38 and BAYER4[y % 4, x % 4] < 0.6:
                tl.px(x, y, WATER[3])
        tiles.append(tl)
        frames.append(gen2.strip(tiles, 8))
    rows['water'] = (frames, 80)

    for name, (frames, ms) in rows.items():
        save_gif(frames, f'wx_{name}', ms)

    # player marks
    T = 12
    snow = Pic(16, 16)
    for y in range(16):
        for x in range(16):
            snow.px(x, y, C('eef2f7') if BAYER4[y % 4, x % 4] < 0.85 else C('cbd5e1'))
    frames = []
    for t in range(T):
        cells = []
        c = turf_cell(16, 16, 90)
        a = t % 6
        if a == 0:
            c.rect(6, 12, 4, 2, C('93c5fd'))
            c.rect(7, 10, 2, 2, WHITE)
        elif a == 1:
            c.rect(3, 12, 10, 2, C('93c5fd'))
            for (x, y) in ((3, 8), (12, 8), (7, 6)):
                c.rect(x, y, 2, 3, WHITE)
        elif a == 2:
            c.rect(2, 13, 12, 1, C('93c5fd'))
            for (x, y) in ((1, 9), (14, 8), (8, 4), (4, 6)):
                c.px(x, y, WHITE)
        cells.append(c)
        s1 = copy(snow)
        for i, (x, y) in enumerate(((2, 11), (6, 7), (10, 11), (13, 6))):
            age = (t - i * 2) % 12
            if 0 <= age < 8:
                for yy in range(2):
                    for xx in range(3):
                        if age < 5 or BAYER4[(y + yy) % 4, (x + xx) % 4] < (8 - age) / 3:
                            s1.px(x + xx, y + yy, C('94a3b8') if xx else C('64748b'))
        cells.append(s1)
        c = turf_cell(16, 16, 95)
        if t % 6 >= 1:
            sc = min(1.0, (t % 6) / 2)
            m = polymask(16, 16, [(8 - 5 * sc, 10), (8 - 2 * sc, 8), (8 + 3 * sc, 8), (8 + 5 * sc, 11), (8 + 1 * sc, 13), (8 - 4 * sc, 13)])
            shade_mask(c, m, [C('8f6a45'), C('5a3a22'), C('3d2817')], outline=False)
        cells.append(c)
        c = turf_cell(16, 16, 96)
        h = [3, 5, 7, 5][(t // 2) % 4]
        m = polymask(16, 16, [(4, 10), (7, 12 - h), (9, 12 - h), (12, 10), (10, 13), (6, 13)])
        shade_mask(c, m, [C('fde047'), C('ca8a04'), C('a16207')], outline=False)
        cells.append(c)
        c = turf_cell(16, 16, 97)
        a = t % 6
        if a < 4:
            r = [2.5, 5, 6, 6][a]
            for (x, y, rr) in ((8, 12, r), (5, 11, r * 0.7), (11, 11, r * 0.7)) if a else ((8, 12, r),):
                m = ellmask(16, 16, x, y - a, rr, rr * 0.6)
                for yy, xx in zip(*np.nonzero(m)):
                    if a < 3 or BAYER4[yy % 4, xx % 4] < 0.5:
                        c.px(xx, yy, C('e7d3ad') if yy < y - a else C('d6b98c'))
        cells.append(c)
        frames.append(gen2.strip(cells, 2))
    save_gif(frames, 'wx_marks', 100)


# ---------------------------------------------------------------- stands and the game scene
def scenes():
    T = 16
    for tier in range(6):
        _, clean = gen.scene(tier)
        frames = []
        for t in range(T):
            gen.ANIM = {'t': t, 'mode': 'idle' if t < 10 else 'cheer'}
            f = copy(clean)
            gen.sideline(f, tier, np.random.default_rng(700 + tier))
            gen.stands(f, tier, np.random.default_rng(800 + tier))
            gen.scrimmage_lines(f)
            gen.bench_people(f, np.random.default_rng(900 + tier), tier)
            gen.players(f, np.random.default_rng(1000 + tier))
            frames.append(f)
        gen.ANIM = None
        save_gif(frames, f'scene_L{tier}', 150)
        crops = []
        for f in frames:
            c = Pic(420, 100)
            c.a = f.a[0:100, 120:540].copy()
            crops.append(c)
        save_gif(crops, f'stands_L{tier}', 150)


def kick_stands(pic, rng):
    gen2.kick_backdrop(pic, 2, rng)     # the level 2 end stand, redrawn each frame so the crowd moves


def kick_anim():
    global POSTS
    base = gen2.kick_view(actors=False, save_png=False)
    post = np.zeros((540, 960), bool)          # the same H gen2 draws, plus its outline and ribbons
    post[205:210, 425:536] = True
    post[12:210, 425:430] = True
    post[12:210, 531:536] = True
    post[205:251, 478:483] = True
    POSTS = gen2.dilate(post)
    POSTS[0:13, 422:432] = True
    POSTS[0:13, 528:540] = True
    T = 40
    skins = ['5c3a21', '8d5524', 'c68642', 'e0ac69', 'f1c27d', 'a0673d']
    check = [(10, 32), (18, 24), (27, 33), (46, 13), (54, 21), (27, 48)]
    green = [C('86efac'), C('22c55e'), C('15803d')]
    frames = []
    for t in range(T):
        gen.ANIM = {'t': t, 'mode': 'idle' if t < 24 else 'cheer'}
        f = copy(base)
        kick_stands(f, np.random.default_rng(56))
        f.a[POSTS] = base.a[POSTS]          # the uprights stand in front of the crowd
        actors = []
        snapped = t >= 3
        for i, x in enumerate(range(387, 580, 26)):
            actors.append(('block' if snapped else 'stance', (t // 2 + i) % 2 if snapped else 0, 'away', x, 398, True))
        for i, x in enumerate(range(376, 590, 24)):
            actors.append(('block' if snapped else 'stance', (t // 2 + i + 1) % 2 if snapped else 0, 'home', x, 413, False))
        if t >= 28:
            actors.append(('celebrate', (t // 3) % 2, 'home', 486, 468, False))
        else:
            actors.append(('hold', 1 if t >= 6 else 0, 'home', 486, 468, False))
        if t < 3:
            actors.append(('stand', 0, 'home', 446, 502, False))
        elif t < 9:
            k = t - 3
            actors.append(('jog', k % 8, 'home', 446 + k * 4, 502 - k * 2, False))
        elif t < 12:
            actors.append(('kick', min(2, t - 9), 'home', 470, 490, False))
        elif t >= 28:
            actors.append(('celebrate', (t // 3 + 1) % 2, 'home', 470, 490, False))
        else:
            actors.append(('kick', 2, 'home', 470, 490, False))
        for j, (anim, fr, kind, x, y, flip) in enumerate(sorted(actors, key=lambda r: r[4])):
            put(f, spr(anim, fr, kind, skins[(x // 7) % 6]), x, y, flip)
        if 3 <= t <= 5:
            k = (t - 3) / 2
            put_ball(f, 480 + (488 - 480) * k, 405 + (456 - 405) * k, 4, t % 4)
        if 10 <= t <= 24:
            k = (t - 10) / 14
            e = 1 - (1 - k) ** 2
            put_ball(f, 488 - 8 * e, 456 - (456 - 118) * e, 4, t % 4)
        if t >= 26:
            s = {26: 0.45, 27: 1.2}.get(t, 1.0)
            m = polymask(64, 64, [(32 + (x - 32) * s, 32 + (y - 32) * s) for x, y in check])
            shade_mask(f, m, green, 448, 98)
            if t >= 28:
                for j, (x, y) in enumerate(((440, 104), (520, 120), (500, 160), (452, 150))):
                    sz = [0, 1, 2, 1, 0, -1][(t + j * 2) % 6]
                    if sz >= 0:
                        sparkle(f, x, y, sz, [C('ffffff'), C('bbf7d0'), C('4ade80'), C('15803d')])
        frames.append(f)
    gen.ANIM = None
    save_gif(frames, 'kickview', 80)


if __name__ == '__main__':
    which = sys.argv[1:] or ['side', 'plates', 'fx', 'wx', 'scenes', 'kick']
    if 'side' in which:
        sideline()
    if 'plates' in which:
        plates()
    if 'fx' in which:
        effects()
    if 'wx' in which:
        weather_rows()
    if 'scenes' in which:
        scenes()
    if 'kick' in which:
        kick_anim()
