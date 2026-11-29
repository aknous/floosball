"""16-bit placeholder art for the kick view, sideline people, name plate, effects and weather.

Builds on gen.py (palette, turf, crowd, the real player sprites). Writes PNGs into boards/.
"""
import math
import pathlib
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gen  # noqa: E402
from gen import (Pic, C, lit, dk, mix, BAYER4, OUTL, PRIM, SEC, APRIM, ASEC, WHITE,  # noqa: E402
                 glyph, terrace, value_noise)

OUT = HERE / 'boards'
OUT.mkdir(exist_ok=True)
gen.ROW.update({'run': 1, 'walk': 2, 'block': 3, 'reach': 5, 'celebrate': 6, 'kneel': 7, 'dive': 8,
                'down': 9, 'jog': 18, 'runCarry': 19, 'kick': 22, 'hold': 24})
GAP = C('0b1220')
AMBER = [C(c) for c in ('fef3c7', 'fde68a', 'f59e0b', 'b45309')]
VIOLET = [C(c) for c in ('f3e8ff', 'd8b4fe', 'c084fc', '7c3aed')]


# ---------------------------------------------------------------- sprite helpers
def raw(anim, f=0):
    r = gen.ROW[anim]
    return np.array(gen.SHEET.crop((f * 32, r * 32, f * 32 + 32, r * 32 + 32)))


def kmap(kind, skin='c68642'):
    sk = C(skin)
    m = {'ff00ff': sk, '800080': dk(sk, 0.3)}
    if kind == 'home':
        P, S = gen.KPRIM, gen.KSEC
        m.update({'ff0000': P, 'ff8080': lit(P, 0.35), 'ffff00': S, '00ff00': P,
                  '008000': dk(P, 0.3), 'ff8000': S, '0000ff': S, '000080': dk(S, 0.3),
                  '00ffff': P, '008080': dk(P, 0.3)})
    elif kind == 'away':
        P, S = gen.AKPRIM, gen.AKSEC
        m.update({'ff0000': P, 'ff8080': lit(P, 0.35), 'ffff00': S, '00ff00': gen.AJERSEY,
                  '008000': gen.AJERSEY_DK, 'ff8000': gen.ATRIM, '0000ff': P, '000080': dk(P, 0.3),
                  '00ffff': gen.ATRIM, '008080': dk(gen.ATRIM, 0.3)})
    elif kind == 'coach':
        m.update({'ff0000': PRIM, 'ff8080': lit(PRIM, 0.3), 'ffff00': SEC, '94a3b8': sk, '5b6577': dk(sk, 0.3),
                  '00ff00': PRIM, '008000': dk(PRIM, 0.3), 'ff8000': SEC, '0000ff': C('d6c7a1'),
                  '000080': C('a8987a'), '00ffff': C('d6c7a1'), '008080': C('a8987a')})
    elif kind == 'asst':
        m.update({'ff0000': C('f1f5f9'), 'ff8080': WHITE, 'ffff00': PRIM, '94a3b8': sk, '5b6577': dk(sk, 0.3),
                  '00ff00': C('f1f5f9'), '008000': C('c4ccd6'), 'ff8000': PRIM, '0000ff': C('334155'),
                  '000080': C('1e293b'), '00ffff': C('334155'), '008080': C('1e293b')})
    elif kind == 'ref':
        m.update({'ff0000': C('f1f5f9'), 'ff8080': WHITE, 'ffff00': C('111827'), '94a3b8': sk,
                  '5b6577': dk(sk, 0.3),
                  '00ff00': lambda x, y: C('f8fafc') if x % 2 == 0 else C('111827'),
                  '008000': lambda x, y: C('c4ccd6') if x % 2 == 0 else C('0b1220'),
                  'ff8000': C('111827'), '0000ff': C('f1f5f9'), '000080': C('c4ccd6'),
                  '00ffff': C('111827'), '008080': C('0b1220')})
    elif kind == 'bench':
        m.update(kmap('home', skin))
        m.update({'ff0000': C('1c1917'), 'ff8080': C('3b2314'), 'ffff00': C('1c1917'), '94a3b8': sk,
                  '5b6577': dk(sk, 0.3)})
    elif kind == 'gold':  # the power-up's lit-up kit
        return palette_kit(C('facc15'), skin)
    return m


def palette_kit(c, skin='c68642'):
    sk = C(skin)
    return {'ff00ff': lit(sk, 0.25), '800080': sk, 'ff0000': c, 'ff8080': lit(c, 0.6), 'ffff00': WHITE,
            '00ff00': c, '008000': dk(c, 0.22), 'ff8000': WHITE, '0000ff': lit(c, 0.35), '000080': c,
            '00ffff': lit(c, 0.5), '008080': c, '94a3b8': WHITE, '5b6577': lit(c, 0.5)}


def recolor(cell, m):
    m = dict(m)
    if 'ff0000' in m and '800000' not in m and not callable(m['ff0000']):
        m['800000'] = dk(m['ff0000'], 0.25)
    if 'ff0080' not in m and 'ff8000' in m:
        m['ff0080'] = m['ff8000']
    out = cell.copy()
    for y in range(out.shape[0]):
        for x in range(out.shape[1]):
            if out[y, x, 3] < 128:
                continue
            k = '%02x%02x%02x' % tuple(int(v) for v in out[y, x, :3])
            if k in m:
                v = m[k]
                out[y, x, :3] = v(x, y) if callable(v) else v
    return out


def spr(anim, f, kind, skin='c68642'):
    if gen.DRESSED and kind in ('home', 'away'):
        return gen.dressed_cell(gen.HOME_ABBR if kind == 'home' else gen.AWAY_ABBR, kind, skin, anim, f)
    return recolor(raw(anim, f), kmap(kind, skin))


def blit(pic, rgba, ox, oy, flip=False):
    if flip:
        rgba = rgba[:, ::-1]
    for y, x in zip(*np.nonzero(rgba[..., 3] > 127)):
        pic.px(ox + x, oy + y, rgba[y, x, :3].astype(np.int16))


def put(pic, rgba, ax, ay, flip=False, shadow=True):
    if shadow:
        for dy in range(-1, 2):
            for dx in range(-6, 7):
                if (dx / 6.5) ** 2 + (dy / 1.6) ** 2 <= 1:
                    pic.px(ax + dx, ay + dy, dk(pic.get(ax + dx, ay + dy), 0.35))
    blit(pic, rgba, ax - (15 if flip else 16), ay - 30, flip)


def silhouette(rgba, color):
    out = rgba.copy()
    out[..., :3] = color
    return out


# ---------------------------------------------------------------- drawing helpers
def turf_cell(w, h, seed=0, tier=2):
    p = Pic(w, h)
    p.a = gen.turf(tier, np.random.default_rng(300 + seed), w=w, h=h, xoff=40 + seed * 13)
    return p


def dark_cell(w, h):
    p = Pic(w, h)
    p.rect(0, 0, w, h, C('1e293b'))
    return p


def polymask(w, h, pts):
    im = Image.new('L', (w, h), 0)
    ImageDraw.Draw(im).polygon(pts, fill=255)
    return np.array(im) > 0


def ellmask(w, h, cx, cy, rx, ry):
    ys, xs = np.mgrid[0:h, 0:w]
    return ((xs - cx) / rx) ** 2 + ((ys - cy) / ry) ** 2 <= 1


def dilate(m):
    d = m.copy()
    d[1:] |= m[:-1]
    d[:-1] |= m[1:]
    d[:, 1:] |= m[:, :-1]
    d[:, :-1] |= m[:, 1:]
    return d


def shade_mask(pic, mask, ramp, ox=0, oy=0, outline=True):
    """Fill a mask 16-bit style: lit top edge, dark bottom edge, dark outline around it."""
    h, w = mask.shape
    if outline:
        ring = dilate(mask) & ~mask
        for y, x in zip(*np.nonzero(ring)):
            pic.px(ox + x, oy + y, OUTL)
    for y, x in zip(*np.nonzero(mask)):
        up = y > 0 and mask[y - 1, x]
        down = y + 1 < h and mask[y + 1, x]
        left = x > 0 and mask[y, x - 1]
        c = ramp[1]
        if not up or not left:
            c = ramp[0]
        elif not down:
            c = ramp[2]
        pic.px(ox + x, oy + y, c)


def burst(pic, cx, cy, R, ramp, rays=8, sharp=5, rot=0.0, core=0.35):
    for y in range(int(cy - R - 1), int(cy + R + 2)):
        for x in range(int(cx - R - 1), int(cx + R + 2)):
            dx, dy = x - cx, y - cy
            r = math.hypot(dx, dy)
            th = math.atan2(dy, dx)
            lim = R * (core + (1 - core) * abs(math.cos(rays / 2 * (th - rot))) ** sharp)
            if r <= lim:
                t = r / max(lim, 0.01)
                c = ramp[0] if t < 0.35 else ramp[1] if t < 0.65 else ramp[2] if t < 0.88 else ramp[3]
                pic.px(x, y, c)


def ring_pts(cx, cy, rx, ry, n=360):
    pts = set()
    for i in range(n):
        a = i / n * 2 * math.pi
        pts.add((int(round(cx + rx * math.cos(a))), int(round(cy + ry * math.sin(a)))))
    return pts


def ring(pic, cx, cy, rx, ry, color, outline=True, lit_front=True):
    pts = ring_pts(cx, cy, rx, ry)
    if outline:
        for (x, y) in pts:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if (x + dx, y + dy) not in pts:
                    pic.px(x + dx, y + dy, OUTL)
    for (x, y) in pts:
        c = color
        if lit_front:
            c = lit(color, 0.3) if y > cy else dk(color, 0.2)
        pic.px(x, y, c)


def sparkle(pic, x, y, size, ramp=AMBER):
    """A 4-point star: size 0 dot, 1 plus, 2 star, 3 big star."""
    if size == 0:
        pic.px(x, y, ramp[0])
        return
    arm = size + 1
    for i in range(-arm, arm + 1):
        c = ramp[0] if abs(i) <= 1 else ramp[1] if abs(i) < arm else ramp[2]
        pic.px(x + i, y, c)
        pic.px(x, y + i, c)
    if size >= 2:
        for dx, dy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            pic.px(x + dx, y + dy, ramp[1])
    pic.px(x, y, WHITE)


def strip(cells, gap=3):
    h = max(c.h for c in cells)
    w = sum(c.w for c in cells) + gap * (len(cells) - 1)
    p = Pic(w, h)
    p.rect(0, 0, w, h, GAP)
    x = 0
    for c in cells:
        p.a[h - c.h:h, x:x + c.w] = c.a
        x += c.w + gap
    return p


def save(p, name):
    p.save(OUT / f'{name}.png')
    print(name, p.w, p.h)


MINI = {'1': [' # ', '## ', ' # ', ' # ', '###'], '2': ['## ', '  #', ' # ', '#  ', '###'],
        '3': ['## ', '  #', ' # ', '  #', '## '], '4': ['# #', '# #', '###', '  #', '  #']}


# ---------------------------------------------------------------- kick view
# The film page's kick camera scrolls up the field with the ball, so it takes the whole field as one strip (`kick_view`,
# `strip`): rows 0-193 the end stands, the far end line at 250, its goal line at 330, 8 px a yard down to the near goal
# line, the near end zone, then the apron.
KICK_NEAR_GOAL = 330 + 100 * 8
KICK_NEAR_END = KICK_NEAR_GOAL + 80
KICK_STRIP_H = KICK_NEAR_END + 60
def kick_backdrop(pic, tier, rng):
    """The end behind the goal posts, by stadium level: rows 0..192, closer up than the
    sideline stands, built from the same pieces."""
    W = 960
    if tier == 0:
        gen.sky(pic, rng, 150, 128)
        gen.grass_bg(pic, rng, 150, 193)
        gen.bleachers(pic, 330, 630, 138, 5, rng, 0.2)
        gen.chain_fence(pic, 166, 193, rng)
        return
    if tier == 1:
        gen.sky(pic, rng, 112, 98)
        gen.grass_bg(pic, rng, 112, 193)
        gen.bleachers(pic, 0, W, 117, 10, rng, 0.4)
        x0, x1, y0, y1 = 390, 570, 30, 92             # the old scoreboard on two posts
        for px_ in (x0 + 26, x1 - 30):
            pic.rect(px_, y1, 4, 117 - y1, C('4b5563'))
            pic.rect(px_, y1, 1, 117 - y1, C('6b7280'))
        pic.rect(x0 - 1, y0 - 1, x1 - x0 + 2, y1 - y0 + 2, OUTL)
        pic.rect(x0, y0, x1 - x0, y1 - y0, C('1f3b2c'))
        pic.rect(x0, y0, x1 - x0, 7, PRIM)
        pic.rect(x0, y0, x1 - x0, 1, lit(PRIM, 0.3))
        pic.rect(x0, y0 + 6, x1 - x0, 1, dk(PRIM, 0.3))
        size = 13
        while size > 8 and gen.itext_width(gen.HOME_NAME, size) > x1 - x0 - 12:
            size -= 1
        gen.itext(pic, gen.HOME_NAME, 480 - gen.itext_width(gen.HOME_NAME, size) // 2, y0 + 17, size, C('f1f5f9'))
        for lx, lab in ((x0 + 22, 'HOME'), (x1 - 62, 'GUEST')):
            gen.itext(pic, lab, lx, y0 + 34, 10, C('cbd5e1'))
            pic.rect(lx + 4, y0 + 42, 30, 18, OUTL)
            gen.itext(pic, '00', lx + 8, y0 + 51, 14, C('fbbf24'))
        gen.front_wall(pic, 1, rng, y0=181)
        return
    if tier == 2:      # a single open stand: sky above its back rail
        gen.sky(pic, rng, 78, 74)
        pic.rect(0, 72, W, 7, C('596270'))           # the back wall and its rail
        pic.rect(0, 72, W, 1, C('a3acb7'))
        pic.rect(0, 78, W, 1, C('3a424d'))
        for x in range(0, W, 4):
            pic.px(x, 71, C('8b95a1'))
        pic.rect(0, 70, W, 1, C('a3acb7'))
        terrace(pic, 0, W, 79, 15, rng, 0.66)
        xs = gen.deck_aisles(pic, 79, 181, 180, 60, w=6)
        gen.walkway(pic, 128, portals=[x + 80 for x in xs])
    elif tier == 3:
        terrace(pic, 0, W, 0, 10, rng, 0.82, seat=PRIM, dim=0.18)
        gen.deck_aisles(pic, 0, 70, 160, 110, dim=0.18)
        pic.rect(0, 70, W, 8, C('596270'))
        pic.rect(0, 70, W, 1, C('8b95a1'))
        pic.rect(0, 72, W, 3, PRIM)
        pic.rect(0, 77, W, 1, C('3a424d'))
        terrace(pic, 0, W, 78, 15, rng, 0.82, seat=PRIM)
        gen.deck_aisles(pic, 78, 181, 160, 30)
        pic.shade(0, 78, W, 10, 0.3, dither=True)      # the upper deck's overhang
        for x in range(60, W, 150):
            gen.banner(pic, x, 162)
    elif tier == 4:
        terrace(pic, 0, W, 0, 9, rng, 0.9, seat=PRIM, dim=0.32)
        gen.deck_aisles(pic, 0, 63, 150, 100, dim=0.32)
        pic.shade(0, 48, W, 15, 0.3, dither=True)
        pic.rect(0, 63, W, 10, OUTL)                    # LED ribbon between the decks
        step = gen.itext_width(gen.HOME_NAME, 11) + 40
        for x in range(4, W, step):
            gen.itext(pic, gen.HOME_NAME, x, 68, 11, SEC)
        terrace(pic, 0, W, 73, 15, rng, 0.9, seat=PRIM)
        gen.deck_aisles(pic, 73, 178, 150, 25)
        pic.shade(0, 73, W, 5, 0.45)
        pic.rect(0, 178, W, 3, C('4a525c'))
        gen.board(pic, 320, 4, 320, 44, gen.HOME_NAME, 26)
    elif tier == 5:
        terrace(pic, 0, W, 0, 6, rng, 0.95, seat=PRIM, dim=0.42)
        gen.deck_aisles(pic, 0, 42, 150, 110, dim=0.42)
        gen.suites(pic, 42, rng)
        pic.rect(0, 66, W, 3, OUTL)
        pic.rect(0, 67, W, 1, PRIM)
        terrace(pic, 0, W, 69, 16, rng, 0.95, seat=PRIM)
        xs = gen.deck_aisles(pic, 69, 181, 150, 40)
        gen.walkway(pic, 125, portals=[x + 70 for x in xs])
        gen.board(pic, 330, 16, 300, 26, gen.HOME_NAME, 20)
        for i in range(18):                             # flags in the crowd
            fx, fy = int(rng.integers(0, W)), int(rng.integers(74, 130))
            pic.rect(fx, fy, 1, 7, C('d1d5db'))
            pic.rect(fx + 1, fy, 5, 4, SEC if i % 2 else WHITE)
            pic.rect(fx + 1, fy + 3, 5, 1, dk(SEC if i % 2 else WHITE, 0.25))
    gen.front_wall(pic, tier, rng, y0=181)
    if tier == 5:
        for x in range(60, W, 140):                     # pyro along the front
            pic.rect(x, 177, 7, 4, C('374151'))
            pic.rect(x, 177, 7, 1, C('9ca3af'))
            gen.flame(pic, x + 3, 176, 8 + x % 4, rng)
    if tier == 2:
        for x in (70, 880):
            gen.light_tower(pic, x, foot=72)


# ⚠️ THE STANDS HAVE A TOP (owner, 2026-11-23: *"issue with the kick view showing vertically infinite bleachers"*). At
# levels 3-5 the strip's upper deck runs off its top row, and the page repeated a band of it for as far as the camera
# climbed. The crown is what stands above the strip: the rest of the upper deck (the same terrace, its rows in step with
# the strip's at the seam), its top -- a back wall at 3, the club's LED ribbon at 4, a canopy lip at 5 -- and open sky
# with no tree line (a tall stand hides the horizon) and no lights (owner: implied above the stands from level 3 up).
# The page draws it on the strip's top row and carries the sky's top band on above it.
KICK_CROWN = {3: (10, 0.18, 8), 4: (9, 0.32, 10), 5: (6, 0.42, 12)}   # the strip's upper deck: its rows, its dim; rows to add
KICK_CROWN_SKY = 96


def kick_crown(tier):
    """What stands above the kick strip's top row at level 3-5 (None below): the upper deck's last rows, its top, sky."""
    if tier not in KICK_CROWN:
        return None
    _rows, dim, add = KICK_CROWN[tier]
    rng = np.random.default_rng(77 + tier)
    W, rim = 960, {3: 9, 4: 12, 5: 14}[tier]
    deck0 = KICK_CROWN_SKY + rim
    pic = Pic(W, deck0 + 7 * add)
    bands = [C(c) for c in gen.SKY]
    for y in range(KICK_CROWN_SKY):                     # the sky, lightening down to the rim
        f = y / KICK_CROWN_SKY * (len(bands) - 2)
        i, t = min(int(f), len(bands) - 3), f - int(f)
        for x in range(W):
            pic.px(x, y, bands[i + 1] if BAYER4[y % 4, x % 4] < t else bands[i])
    for _ in range(5):
        wdt = int(rng.integers(18, 34))
        gen.cloud(pic, int(rng.integers(30, W - 30)), int(rng.integers(int(wdt * 0.6) + 6, KICK_CROWN_SKY - 22)), wdt)
    terrace(pic, 0, W, deck0, add, rng, {3: 0.82, 4: 0.9, 5: 0.95}[tier], seat=PRIM, dim=dim)
    gen.deck_aisles(pic, deck0, deck0 + 7 * add, {3: 160, 4: 150, 5: 150}[tier], {3: 110, 4: 100, 5: 110}[tier], dim=dim)
    y = KICK_CROWN_SKY
    if tier == 3:                                       # a back wall and its rail, as level 2's single stand
        pic.rect(0, y, W, rim, C('596270'))
        pic.rect(0, y, W, 1, C('a3acb7'))
        pic.rect(0, y + 3, W, 2, PRIM)
        pic.rect(0, y + rim - 1, W, 1, C('3a424d'))
        for x in range(0, W, 4):
            pic.px(x, y - 1, C('8b95a1'))
        pic.rect(0, y - 2, W, 1, C('a3acb7'))
    elif tier == 4:                                     # the club's LED ribbon along the top, as between the decks
        pic.rect(0, y, W, rim, OUTL)
        pic.rect(0, y, W, 1, C('8b95a1'))
        step = gen.itext_width(gen.HOME_NAME, 11) + 40
        for x in range(24, W, step):
            gen.itext(pic, gen.HOME_NAME, x, y + 6, 11, SEC)
        pic.rect(0, y + rim - 1, W, 1, C('4a525c'))
    else:                                               # a canopy lip over the top rows, its shade on them
        pic.rect(0, y, W, rim, C('2b3139'))
        pic.rect(0, y, W, 1, C('9ca3af'))
        pic.rect(0, y + 2, W, 2, PRIM)
        pic.rect(0, y + 4, W, 1, lit(PRIM, 0.3))
        for x in range(12, W, 48):                      # its ribs
            pic.rect(x, y + 6, 2, rim - 7, C('4b5563'))
        pic.rect(0, y + rim - 1, W, 1, OUTL)
        pic.shade(0, deck0, W, 14, 0.35, dither=True)
    pic.shade(0, deck0, W, 4, 0.25)
    return pic


def kick_diamond(pic, rng, H=540, near_goal=None):
    """The level 0 field's baseball diamond, seen from behind the end zone it faces.

    Home plate sits on the 17-yard line, near the left sideline from here; the third-base
    line runs straight across the field and the first-base line comes toward the camera,
    so the skinned infield fills the near left corner. Same layout as gen.baseball.

    With `near_goal` (the strip facing the OTHER end): the diamond is behind the kicker, by the
    near goal line, and turned half round -- home plate by the near sideline, now on our right,
    the infield reaching up the screen toward midfield."""
    W = 960
    if near_goal is None:
        hx, hy, sgn, rows, cols = 81, 469, 1, range(469 - 30, H), range(16, 620)
    else:
        hx, hy, sgn = W - 81, near_goal - 139, -1
        rows, cols = range(250, min(H, hy + 31)), range(W - 620, 944)
    mu = 10.8
    mask = np.zeros((H, W), bool)
    for y in rows:
        for x in cols:
            u, v = sgn * (x - hx) / gen.YD, sgn * (y - hy) / 8
            home = math.hypot(u, v * 1.15) <= 3.2
            if not home and (u < -1.2 or v < -1.2):
                continue
            dirt = home or math.hypot(u - mu, v - mu) <= 15
            grass = 1.6 < u < 18.4 and 1.6 < v < 18.4 and math.hypot(u - mu, v - mu) > 3.0
            mask[y, x] = dirt and not grass
    cl = [C(c) for c in gen.CLAY]
    for y, x in zip(*np.nonzero(mask)):
        c = cl[2]
        if rng.random() < 0.06:
            c = cl[3]
        elif rng.random() < 0.03:
            c = cl[1]
        if not mask[y - 1, x]:
            c = cl[0]
        elif y + 1 < H and not mask[y + 1, x]:
            c = cl[3]
        pic.px(x, y, c)
    for y in rows:                     # grass lip over the clay
        for x in cols:
            if not mask[y, x] and y + 1 < H and mask[y + 1, x]:
                pic.px(x, y, C(gen.WORN[0]))
            elif not mask[y, x] and mask[y - 1, x]:
                pic.px(x, y, C(gen.WORN[1]))
    return mask, (hx, hy)


def kick_diamond_marks(pic, hx, hy, chalk):
    """No chalk or bags between games: just home plate set in the clay."""
    pic.rect(hx - 2, hy - 1, 5, 2, C('f8fafc'))
    pic.rect(hx - 1, hy + 1, 3, 1, C('f8fafc'))


def kick_view(actors=True, save_png=True, tier=2, diamond=False, strip=False):
    """The view from behind the kicker at the far end zone. With `strip`, the whole field, end to end, for the film
    page's kick camera to scroll over (`KICK_STRIP_H` rows: the end stands, the far end zone from row 250, the field 8 px
    a yard, the near end zone and its apron), with no posts and no men -- the page draws those where they are."""
    rng = np.random.default_rng(55)
    W, H = 960, (KICK_STRIP_H if strip else 540)
    F1 = KICK_NEAR_END if strip else H              # the field's last row: the near end line, or the picture's foot
    G1 = KICK_NEAR_GOAL if strip else H             # ...and the last row of the field of play
    pic = Pic(W, H)
    kick_backdrop(pic, tier, rng)
    # the ground beyond the end line and along the sidelines
    if tier < 5:
        g = gen.turf(min(tier, 1), rng, w=W, h=H - 193, patches=False)
    else:
        g = np.zeros((H - 193, W, 3), np.int16)
        g[:] = C(gen.TURF[5][0][1])
        g[rng.random((H - 193, W)) < 0.2] = C(gen.TURF[5][0][0])
    pic.a[193:H] = np.array([[dk(c, 0.18) for c in row] for row in g])
    # the field: low tiers are worn grass with no paint, mowed bands from level 2 up
    if tier < 2:
        g = gen.turf(tier, rng, w=F1 - 250, h=928, patches=False)
        g = np.transpose(g, (1, 0, 2))     # its mowing runs across the screen here
        pic.a[250:F1, 16:944] = g
        Y, X = np.arange(H)[:, None], np.arange(W)[None, :]
        if diamond:   # facing the left end: the near sideline is on our left
            along, across = -10 + (Y - 250) / 8.0, gen.WX - (X - 16) / gen.YD
        else:         # facing the right end
            along, across = 110 - (Y - 250) / 8.0, (X - 16) / gen.YD
        pg, cg = gen.field_wear(tier)
        p = gen.sample_wear(pg, along, across)
        wear = gen.sample_wear(cg, along, across)
        worn_lim, dirt_lim = gen.WEAR_LIMS[tier]
        grain = rng.random((H, W))
        wr = [C(c) for c in gen.WORN]
        dr = [C(c) for c in gen.DIRT]
        for y in range(250, F1):
            for x in range(16, 944):
                pv = p[y, x]
                if pv > dirt_lim:
                    c = dr[2]
                    if p[y - 1, x] <= dirt_lim:
                        c = dr[0]
                    elif y + 1 < H and p[y + 1, x] <= dirt_lim:
                        c = dr[3]
                    pic.px(x, y, c)
                elif grain[y, x] < (pv - worn_lim) / 0.35:
                    pic.px(x, y, wr[2] if grain[y, x] < (pv - worn_lim) / 0.7 else wr[1])
    else:
        wear = None
        ra = [C(c) for c in gen.TURF[tier][0]]
        rb = [C(c) for c in gen.TURF[tier][1]]
        noise = {2: 0.08, 3: 0.07, 4: 0.04, 5: 0.03}[tier]
        fine = rng.random((H, W))
        for y in range(250, F1):
            band = ((y - 330) // 40) % 2 if y >= 330 else 1
            r = rb if band else ra
            for x in range(16, 944):
                i = 0 if fine[y, x] < noise else (2 if fine[y, x] > 1 - noise else 1)
                pic.px(x, y, r[i])
        if tier == 5:
            for y, x in zip(*np.nonzero(rng.random((F1 - 250, 928)) < 0.02)):
                pic.px(x + 16, y + 250, C('1b4d2e'))
        blades = {2: 0.015, 3: 0.012, 4: 0.006, 5: 0.004}[tier]
        for y in range(250, F1 - 1):
            for x in range(16, 944):
                if fine[y, x] > 1 - blades * 0.5 or (0.5 < fine[y, x] < 0.5 + blades * 0.5):
                    c = pic.get(x, y)
                    pic.px(x, y, lit(c, 0.18))
                    pic.px(x, y + 1, dk(c, 0.18))
        # end zone in team color, lettered
        for y in range(250, 330):
            for x in range(16, 944):
                pic.px(x, y, PRIM if BAYER4[y % 4, x % 4] < 0.88 else lit(PRIM, 0.08))
        m = gen.squash(gen.ez_lettering(tier), ky=gen.K)     # the game view's lettering, seen end on
        gen.paint_mask(pic, m, 480 - m.shape[1] // 2, 290 - m.shape[0] // 2, SEC, shadow=dk(PRIM, 0.45), shade=True, d=2)
        arr = gen.crest(gen.EZ_CREST, round(gen.EZ_CREST * gen.K))
        for cx in (150, 810):                       # the crest painted flat on either side of the name, in its white border
            gen.put_crest_rimmed(pic, cx, 290, arr)
        if strip:                                   # the near end zone, seen from behind it: upside down
            for y in range(G1, F1):
                for x in range(16, 944):
                    pic.px(x, y, PRIM if BAYER4[y % 4, x % 4] < 0.88 else lit(PRIM, 0.08))
            mn = np.rot90(m, 2)
            gen.paint_mask(pic, mn, 480 - mn.shape[1] // 2, (G1 + F1) // 2 - mn.shape[0] // 2, SEC,
                           shadow=dk(PRIM, 0.45), shade=True, d=2)
            for cx in (150, 810):
                gen.put_crest_rimmed(pic, cx, (G1 + F1) // 2, np.rot90(arr, 2))
    infield = None
    if tier == 0 and diamond:
        infield, home = kick_diamond(pic, rng, H=H)
    elif tier == 0 and strip:       # facing the other end, the whole field's strip still has the diamond, behind the kicker
        infield, home = kick_diamond(pic, rng, H=H, near_goal=G1)
    main, shade, hi = (C(c) for c in gen.LINE[tier])
    gap, fade = (0.70, 0.56) if tier == 0 else (0.84, 0.70)

    def chalk(x, y, c):
        """Paint, faded and broken where the low-tier field is worn."""
        if wear is None:
            pic.px(x, y, c)
            return
        wv = wear[y, x] + (0.2 if infield is not None and infield[y, x] else 0)
        if wv > gap:
            return
        if wv > fade:
            if BAYER4[y % 4, x % 4] < (wv - fade) / (gap - fade):
                return
            c = mix(c, pic.get(x, y), 0.45)
        pic.px(x, y, c)

    def hline(x0, y, w, c):
        for x in range(x0, x0 + w):
            chalk(x, y, c)

    if tier == 1:     # a stenciled name, no paint
        st = Pic(W, H)
        m = gen.squash(gen.ez_lettering(tier), ky=gen.K)
        gen.paint_mask(st, m, 480 - m.shape[1] // 2, 290 - m.shape[0] // 2, WHITE)
        if strip:
            mn = np.rot90(m, 2)
            gen.paint_mask(st, mn, 480 - mn.shape[1] // 2, (G1 + F1) // 2 - mn.shape[0] // 2, WHITE)
        for y, x in zip(*np.nonzero(st.a.sum(2) > 0)):
            chalk(x, y, main)
    if tier == 0:     # the soccer box, in yellow, under the posts
        sm = C(gen.SOCCER[0])
        for (x0, x1, y1) in ((300, 660, 394), (400, 560, 298)):
            for y in range(250, y1):
                chalk(x0, y, sm)
                chalk(x1, y, sm)
            hline(x0, y1, x1 - x0 + 1, sm)
        for x in range(422, 539):           # the arc
            dy = 70 ** 2 - ((x - 480) * 1.0) ** 2
            if dy > 0:
                y = int(346 + math.sqrt(dy) * 0.55)
                if y > 394:
                    chalk(x, y, sm)
        pic.rect(479, 346, 3, 2, sm)
    for yl in (range(330, G1 + 1, 40) if strip else (330, 370, 410, 450, 490, 530)):
        hline(16, yl, 928, main)
        hline(16, yl + 1, 928, shade)
        if wear is None:
            for x in range(16, 944):
                pic.px(x, yl + 2, dk(pic.get(x, yl + 2), 0.22))
    for gl in ((330, G1) if strip else (330,)):     # the goal lines, heavier
        if wear is None:
            pic.rect(16, gl - 2, 928, 2, WHITE)
        else:
            hline(16, gl - 1, 928, main)
    for x0 in (16, 940):
        for y in range(250, F1 + 2 if strip else H):
            for k in range(3):
                chalk(x0 + k, y, main)
            chalk(x0 + 3, y, shade)
    for el in ((250, F1) if strip else (250,)):    # the end lines
        hline(16, el, 928, main)
        hline(16, el + 1, 928, main)
    for y in range(330, G1 if strip else H, 8):
        if (y - 330) % 40:
            hline(424, y, 5, main)
            hline(532, y, 5, main)
            hline(21, y, 3, main)
            hline(936, y, 3, main)
    if tier >= 1:
        marks = ([(330 + 80 * k, str(10 * min(k, 10 - k))) for k in range(1, 10)] if strip
                 else [(410, '10'), (490, '20')])
        for yl, num in marks:
            for side in (0, 1):
                ga, gb = glyph(num[0], 2, True), glyph(num[1], 2, True)
                if side == 0:
                    ga, gb = np.rot90(ga, -1), np.rot90(gb, -1)
                    spots = [(214, yl - 4 - ga.shape[0], ga), (214, yl + 6, gb)]
                else:
                    ga, gb = np.rot90(ga, 1), np.rot90(gb, 1)
                    spots = [(732, yl + 6, ga), (732, yl - 4 - gb.shape[0], gb)]
                for gx0, gy0, g in spots:
                    if wear is None:
                        for gy, gx in zip(*np.nonzero(g)):
                            pic.px(gx0 + gx + 1, gy0 + gy + 1, dk(pic.get(gx0 + gx + 1, gy0 + gy + 1), 0.3))
                    for gy, gx in zip(*np.nonzero(g)):
                        chalk(gx0 + gx, gy0 + gy, main)
    if infield is not None:
        kick_diamond_marks(pic, home[0], home[1], chalk)
    if tier == 5:     # sunshine through the glass roof
        for y in range(193, H):
            for x in range(W):
                d = (x * 0.55 + y) % 150
                if d < 64 or (d < 70 and BAYER4[y % 4, x % 4] < (70 - d) / 6):
                    pic.px(x, y, lit(pic.get(x, y), 0.11))
    if tier == 4:     # the stands throw a shadow across the far end
        pic.shade(0, 193, W, 44, 0.25, dither=True)
    if strip:
        return pic                                  # the page draws the posts and the men where they are
    # goal posts
    post = np.zeros((H, W), bool)
    post[205:210, 425:536] = True
    if tier == 0:     # a combination goal: an H straight off the ground, a soccer bar and net below
        post[12:251, 425:430] = True
        post[12:251, 531:536] = True
        post[216:220, 425:536] = True
        net = C('e2e8f0')
        for y in range(220, 251):
            for x in range(430, 531):
                if (x - 430) % 6 == 0 or (y - 220) % 5 == 0:
                    if BAYER4[y % 4, x % 4] < 0.75:
                        pic.px(x, y, mix(pic.get(x, y), net, 0.6))
        cols = [C('f1f5f9'), C('cbd5e1'), C('94a3b8')]      # galvanized steel
        # the cage behind: a flat roof a yard back from the soccer bar (up the screen here),
        # then the back slopes down to a bar on the ground 2.5 yards behind the line
        for y in range(208, 231):
            for x in range(431, 531):
                if (x - 431) % 4 == 0 or (y - 208) % 3 == 0:
                    pic.px(x, y, mix(pic.get(x, y), net, 0.35))
        frame = [C('e5e7eb'), C('cbd5e1'), C('94a3b8')]
        pic.rect(430, 208, 101, 1, frame[0])                # the back of the roof
        pic.rect(430, 230, 101, 1, frame[1])                # the bar on the ground
        for x0_ in (430, 530):
            for y in range(208, 231):
                pic.px(x0_, y, frame[2])
    else:
        post[12:210, 425:430] = True
        post[12:210, 531:536] = True
        # a gooseneck seen from behind: straight up from a padded base just behind the end
        # line, its elbow turning forward into the crossbar (the turn reads as a rounded cap)
        post[203:245, 478:483] = True
        post[201:203, 479:482] = True
        cols = ([C('ffffff'), C('e5e7eb'), C('aab3bd')] if tier == 1 else
                [C('fef08a'), C('facc15'), C('ca8a04')])
    ring_ = dilate(post) & ~post
    for y, x in zip(*np.nonzero(ring_)):
        pic.px(x, y, OUTL)
    for y, x in zip(*np.nonzero(post)):
        left = not post[y, x - 1]
        right = not post[y, x + 1]
        top = not post[y - 1, x]
        bot = not post[y + 1, x]
        c = cols[0] if (left or top) else cols[2] if (right or bot) else cols[1]
        pic.px(x, y, c)
    if tier >= 1:     # the padding wrapped round the base
        pad = np.zeros((22, 11), bool)
        pad[:, :] = True
        ramp = ([lit(PRIM, 0.3), PRIM, dk(PRIM, 0.3)] if tier >= 2
                else [C('64748b'), C('475569'), C('334155')])
        shade_mask(pic, pad, ramp, 475, 223)
    if tier >= 1:
        for x, flut in ((427, 0), (533, 1)):
            for i in range(8):
                pic.px(x + (i // 3 if flut else -(i // 3)), 3 + i, C('ef4444') if i % 3 else C('fca5a5'))
    if tier == 0:
        for x0 in (425, 531):
            pic.shade(x0 - 3, 251, 12, 3, 0.3, dither=True)
    else:
        pic.shade(472, 245, 18, 3, 0.3, dither=True)
    # the line, the holder and the kicker
    rows = []
    for x in range(387, 580, 26):
        rows.append(('stance', 0, 'away', x, 398, True))
    for x in range(376, 590, 24):
        rows.append(('stance', 0, 'home', x, 413, False))
    rows.append(('hold', 1, 'home', 486, 468, False))
    rows.append(('kick', 0, 'home', 458, 494, False))
    skins = ['5c3a21', '8d5524', 'c68642', 'e0ac69', 'f1c27d', 'a0673d']
    if actors:
        for (anim, f, kind, x, y, flip) in sorted(rows, key=lambda r: r[4]):
            put(pic, spr(anim, f, kind, skins[rng.integers(6)]), x, y, flip)
    if save_png:
        save(pic, 'kickview')
    return pic


# ---------------------------------------------------------------- sideline people
def person_cell(rgba, seed, prop=None):
    c = turf_cell(32, 32, seed, tier=1)
    c.a = np.array([[dk(px_, 0.1) for px_ in row] for row in c.a])
    put(c, rgba, 16, 30)
    if prop:
        prop(c)
    c.px(16, 31, C('f59e0b'))
    return c


def pole(c, x=22, top=1, box=None):
    for y in range(top, 31):
        c.px(x, y, OUTL)
        c.px(x + 1, y, C('4b5563'))
    if box is None:
        m = np.ones((4, 5), bool)
        shade_mask(c, m, [C('fdba74'), C('f97316'), C('c2410c')], x - 2, top - 1)
    else:
        m = np.ones((7, 9), bool)
        shade_mask(c, m, [C('fdba74'), C('f97316'), C('c2410c')], x - 4, top - 4)
        g = MINI[box]
        for gy, row in enumerate(g):
            for gx, ch in enumerate(row):
                if ch == '#':
                    c.px(x - 1 + gx, top - 3 + gy, OUTL)


def sideline_people():
    sk = ['c68642', '8d5524', 'e0ac69', '5c3a21', 'f1c27d']
    chain = [person_cell(spr('stand', 0, 'ref', sk[0]), 1, lambda c: pole(c))]
    for i, f in enumerate((0, 2, 4, 6)):
        chain.append(person_cell(spr('walk', f, 'ref', sk[0]), 2 + i, lambda c, i=i: pole(c, 22 + (i % 2), 1 + (i % 2))))
    chain.append(person_cell(spr('stand', 1, 'ref', sk[1]), 7, lambda c: pole(c, 22, 5, '3')))
    save(strip(chain), 'side_chain')
    bits = []
    for n in '1234':
        b = dark_cell(13, 11)
        m = np.ones((7, 9), bool)
        shade_mask(b, m, [C('fdba74'), C('f97316'), C('c2410c')], 2, 2)
        for gy, row in enumerate(MINI[n]):
            for gx, ch in enumerate(row):
                if ch == '#':
                    b.px(5 + gx, 3 + gy, OUTL)
        bits.append(b)
    t = turf_cell(24, 11, 9, tier=1)
    for x in range(24):
        y = 5 + (1 if (x // 3) % 2 else 0)
        t.px(x, y, C('cbd5e1') if x % 3 else C('64748b'))
        t.px(x, y + 1, C('475569'))
    bits.append(t)
    save(strip(bits), 'side_bits')
    coach = [person_cell(spr('stand', f, 'coach', sk[2]), 10 + f) for f in (0, 1)]
    coach += [person_cell(spr('walk', f, 'coach', sk[2]), 12 + f) for f in (0, 2, 4)]
    coach += [person_cell(spr('celebrate', f, 'coach', sk[2]), 15 + f) for f in (0, 1)]
    coach.append(person_cell(spr('reach', 0, 'coach', sk[2]), 17))
    save(strip(coach), 'side_coach')

    def helmet_in_hand(c, x=21, y=17):
        m = ellmask(7, 6, 3, 2.6, 3.3, 2.8)
        shade_mask(c, m, [lit(PRIM, 0.35), PRIM, dk(PRIM, 0.3)], x, y)
        c.px(x + 2, y + 1, SEC)
        c.px(x + 3, y + 1, SEC)
    staff = [person_cell(spr('stand', 0, 'asst', sk[4]), 20), person_cell(spr('celebrate', 0, 'asst', sk[4]), 21)]
    staff += [person_cell(spr('stand', f, 'bench', sk[3]), 22 + f, helmet_in_hand) for f in (0, 1)]
    staff += [person_cell(spr('celebrate', f, 'bench', sk[3]), 24 + f) for f in (0, 1)]
    staff.append(person_cell(spr('kneel', 0, 'bench', sk[3]), 26, lambda c: helmet_in_hand(c, 22, 23)))
    save(strip(staff), 'side_staff')


# ---------------------------------------------------------------- name plate and marker
def plate(w, kind='plain'):
    h = 17
    p = Pic(w, h)
    a = np.zeros((h, w, 4), np.uint8)
    out = Pic(w, h)
    out.a[:] = -1
    body = C('0f172a') if kind == 'plain' else C('1e293b')
    top = C('1e293b') if kind == 'plain' else C('334155')
    out.rect(0, 0, w, 14, OUTL)
    out.rect(1, 1, w - 2, 12, body)
    out.rect(4, 2, w - 6, 1, top)
    out.rect(1, 1, 3, 12, PRIM)
    out.rect(1, 1, 3, 1, lit(PRIM, 0.35))
    out.rect(3, 2, 1, 11, dk(PRIM, 0.25))
    trim = SEC if kind == 'plain' else AMBER[2]
    out.rect(4, 1, w - 5, 1, trim)
    if kind != 'plain':
        out.rect(w - 2, 1, 1, 12, AMBER[2])
        out.rect(4, 12, w - 5, 1, AMBER[3])
        out.rect(4, 1, w - 5, 1, AMBER[1])
    cx = w // 2
    out.rect(cx - 3, 14, 7, 1, OUTL)
    out.rect(cx - 2, 14, 5, 1, body)
    out.rect(cx - 2, 15, 5, 1, OUTL)
    out.rect(cx - 1, 15, 3, 1, body if kind == 'plain' else AMBER[3])
    out.rect(cx, 16, 1, 1, OUTL)
    a[..., :3] = np.clip(out.a, 0, 255)
    a[..., 3] = np.where(out.a[..., 0] >= 0, 255, 0)
    return a


def ring_marker(c, cx, cy, size=1, pop=False):
    rx, ry = (7, 2.5) if size == 0 else (8, 3) if size == 1 else (9, 3.5)
    if pop:
        ring(c, cx, cy, 10, 4, WHITE, outline=True, lit_front=False)
        for (x, y) in ((cx - 12, cy - 2), (cx + 12, cy - 1), (cx, cy - 6)):
            sparkle(c, x, y, 1)
    else:
        ring(c, cx, cy, rx, ry, SEC)


def plates():
    # the plates on their own: plain, ball carrier, powered
    for kind in ('plain', 'carrier', 'powered'):
        bg = turf_cell(70, 25, {'plain': 1, 'carrier': 2, 'powered': 3}[kind])
        blit(bg, plate(56, kind), 7, 4)
        if kind == 'powered':
            for (x, y, s) in ((4, 4, 1), (65, 7, 1), (62, 21, 0), (3, 17, 0), (34, 1, 0)):
                sparkle(bg, x, y, s)
        save(bg, f'plate_{kind}')
    # parts
    full = plate(20, 'plain')
    parts = []
    for (x0, x1) in ((0, 5), (8, 12), (17, 20)):
        d = turf_cell(x1 - x0 + 4, 18, 20 + x0)
        blit(d, full[:14, x0:x1], 2, 2)
        parts.append(d)
    d = turf_cell(11, 18, 30)
    blit(d, full[14:, 6:13], 2, 7)
    parts.append(d)
    save(strip(parts, 4), 'plate_parts')
    # appear: a thin line, an overshoot, the plate
    frames = []
    f = turf_cell(70, 25, 4)
    f.rect(13, 11, 44, 3, OUTL)
    f.rect(14, 12, 42, 1, SEC)
    frames.append(f)
    f = turf_cell(70, 25, 5)
    big = Pic(62, 16)
    big.rect(0, 0, 62, 16, OUTL)
    big.rect(1, 1, 60, 14, C('334155'))
    big.rect(1, 1, 3, 14, lit(PRIM, 0.2))
    big.rect(4, 1, 57, 1, lit(SEC, 0.4))
    f.a[4:20, 4:66] = big.a
    frames.append(f)
    f = turf_cell(70, 25, 6)
    blit(f, plate(56), 7, 4)
    frames.append(f)
    save(strip(frames), 'plate_appear')
    # ring marker: pulse loop and the pop when the ball changes hands
    cells = []
    for i, (size, pop) in enumerate(((0, False), (1, False), (2, False), (1, True))):
        c = turf_cell(32, 32, 10 + i)
        ring_marker(c, 16, 30, size, pop)
        put(c, spr('stand', 0, 'home'), 16, 30, shadow=False)
        cells.append(c)
    save(strip(cells), 'marker_ring')
    # the head icon option
    arrow = ['.#####.', '.#####.', '#######', '.#####.', '..###..', '...#...']
    am = np.array([[ch == '#' for ch in r] for r in arrow])
    cells = []
    for i, bob in enumerate((0, 1, 2, 1)):
        c = turf_cell(32, 42, 14 + i)
        put(c, spr('stand', 0, 'home'), 16, 40)
        shade_mask(c, am, [lit(SEC, 0.4), SEC, dk(SEC, 0.3)], 13, 1 + bob)
        cells.append(c)
    save(strip(cells), 'marker_icon')
    # in the game: a ball carrier with the ring and his plate
    rng = np.random.default_rng(3)
    _, clean = gen.scene(2)
    sc = Pic(960, 540)
    sc.a = clean.a.copy()
    cx, cy = 640, 352
    ring_marker(sc, cx, cy, 1)
    cast = [('run', 2, 'away', 700, 338, True), ('run', 5, 'away', 690, 372, True),
            ('block', 0, 'home', 668, 346, False), ('runCarry', 3, 'home', cx, cy, False),
            ('run', 1, 'away', 598, 372, True)]
    for (anim, f, kind, x, y, flip) in sorted(cast, key=lambda r: r[4]):
        put(sc, spr(anim, f, kind, ['8d5524', 'c68642', 'e0ac69'][rng.integers(3)]), x, y, flip)
    blit(sc, plate(56, 'carrier'), cx - 28, cy - 30 - 19)
    crop = Pic(160, 100)
    crop.a = sc.a[cy - 70:cy + 30, cx - 80:cx + 80].copy()
    save(crop, 'plate_scene')
    print('plate in crop at', 80 - 28, 70 - 30 - 19)


# ---------------------------------------------------------------- effects
def fx_cell(w=32, h=32, seed=0):
    return turf_cell(w, h, 40 + seed)


def effects():
    me = spr('stand', 0, 'home')
    run = [spr('run', f, 'home') for f in range(8)]
    rng = np.random.default_rng(9)
    # micro-glitch
    cells = []
    c = fx_cell(seed=1)
    blit(c, silhouette(me, C('ef4444')), -1, 0)
    blit(c, silhouette(me, C('22d3ee')), 1, 0)
    blit(c, me, 0, 0)
    for (x, y) in ((6, 9), (25, 17), (24, 18)):
        c.px(x, y, VIOLET[2])
    cells.append(c)
    c = fx_cell(seed=2)
    sl = me.copy()
    sl[10:14] = np.roll(me[10:14], 3, axis=1)
    sl[20:23] = np.roll(me[20:23], -2, axis=1)
    blit(c, sl, 0, 0)
    for (x, y) in ((23, 11), (24, 11), (25, 11), (7, 21), (8, 21)):
        c.px(x, y, VIOLET[2] if x > 15 else C('22d3ee'))
    cells.append(c)
    c = fx_cell(seed=3)
    blit(c, silhouette(me, C('22d3ee')), 1, 0)
    blit(c, me, 0, 0)
    for (x, y) in ((7, 5), (23, 26), (25, 8)):
        c.px(x, y, VIOLET[1])
    cells.append(c)
    save(strip(cells), 'fx_micro')
    # surge: smear forward with a ghost trail
    cells = []
    for i in range(5):
        c = fx_cell(seed=4 + i)
        x = -9 + i * 3
        if i < 4:
            g2 = silhouette(run[(i + 6) % 8], VIOLET[3])
            g1 = silhouette(run[(i + 7) % 8], VIOLET[2])
            for y_, x_ in zip(*np.nonzero(g2[..., 3] > 127)):
                if BAYER4[y_ % 4, x_ % 4] < 0.5:
                    c.px(x - 7 + x_, y_, VIOLET[3])
            blit(c, g1, x - 3, 0)
        if i == 2:
            for y_ in (10, 16, 22):
                for x_ in range(0, x + 6):
                    c.px(x_, y_, VIOLET[0] if x_ % 3 else VIOLET[1])
        blit(c, run[i % 8], x + 5, 0)
        cells.append(c)
    save(strip(cells), 'fx_surge')
    # stumble: jitter back, outline breaking up
    cells = []
    for i, dx in enumerate((0, -3, -1, -4, -2)):
        c = fx_cell(seed=9 + i)
        s = me.copy()
        if i in (1, 2, 3):
            outl = np.all(s[..., :3] == np.array([0x0b, 0x12, 0x20]), axis=-1) & (s[..., 3] > 0)
            ys, xs = np.nonzero(outl)
            for k in range(len(ys)):
                if rng.random() < 0.35:
                    s[ys[k], xs[k], 3] = 0
            if i != 2:
                blit(c, silhouette(me, VIOLET[3]), dx + 3, 0)
        blit(c, s, dx + 2, 0)
        if i in (1, 2, 3):
            for _ in range(5):
                c.px(int(rng.integers(4, 28)), int(rng.integers(4, 28)), VIOLET[int(rng.integers(1, 3))])
        cells.append(c)
    save(strip(cells), 'fx_stumble')
    # power-up: activation burst
    gold = recolor(raw('stand', 0), kmap('gold'))
    white = recolor(raw('stand', 0), palette_kit(C('fef9c3')))
    cells = []
    for i in range(4):
        c = fx_cell(64, 64, 14 + i)
        if i == 0:
            burst(c, 32, 30, 9, AMBER, rays=4, sharp=6)
            put(c, me, 32, 44, shadow=False)
        elif i == 1:
            burst(c, 32, 30, 24, AMBER, rays=8, sharp=4, rot=0.2)
            put(c, gold, 32, 44, shadow=False)
        elif i == 2:
            ring(c, 32, 31, 27, 27, AMBER[2], outline=True, lit_front=False)
            burst(c, 32, 30, 30, [AMBER[1], AMBER[2], AMBER[2], AMBER[3]], rays=8, sharp=12, core=0.0)
            burst(c, 32, 30, 12, AMBER, rays=4, sharp=3)
            put(c, white, 32, 44, shadow=False)
        else:
            for (x, y, s) in ((8, 14, 1), (56, 12, 1), (12, 52, 0), (52, 50, 0), (32, 4, 1), (4, 34, 0), (60, 32, 0)):
                sparkle(c, x, y, s)
            put(c, gold, 32, 44, shadow=False)
        cells.append(c)
    save(strip(cells), 'fx_activate')
    cells = []
    for i, col in enumerate(('facc15', 'f8fafc', '22d3ee', 'f472b6', 'a3e635', 'fb923c')):
        c = fx_cell(seed=20 + i)
        put(c, recolor(raw('run', i), palette_kit(C(col))), 16, 30)
        cells.append(c)
    save(strip(cells), 'fx_palette')
    cells = []
    for s in (0, 1, 2, 3):
        c = dark_cell(16, 16)
        sparkle(c, 8, 8, s if s < 3 else 1)
        if s == 3:
            for (x, y) in ((3, 3), (12, 3), (3, 12), (12, 12)):
                c.px(x, y, AMBER[2])
        cells.append(c)
    save(strip(cells, 2), 'fx_sparkle')
    cells = []
    for i in range(3):
        c = fx_cell(seed=26 + i)
        if i == 0:
            put(c, gold, 16, 30)
            sparkle(c, 5, 6, 1)
            sparkle(c, 27, 12, 0)
        elif i == 1:
            mixed = me.copy()
            for y_, x_ in zip(*np.nonzero(me[..., 3] > 127)):
                if BAYER4[y_ % 4, x_ % 4] < 0.5:
                    mixed[y_, x_] = gold[y_, x_]
            put(c, mixed, 16, 30)
            sparkle(c, 25, 20, 0)
        else:
            put(c, me, 16, 30)
            c.px(24, 6, AMBER[2])
        cells.append(c)
    save(strip(cells), 'fx_fade')
    # tackle impact
    hit = [C('ffffff'), C('fef08a'), C('facc15'), C('ea580c')]
    cells = []
    for i in range(4):
        c = fx_cell(seed=30 + i)
        if i == 0:
            burst(c, 16, 16, 4, hit, rays=4, sharp=2)
        elif i == 1:
            burst(c, 16, 16, 12, hit, rays=8, sharp=6, rot=0.4)
        elif i == 2:
            for k in range(8):
                a = k / 8 * 2 * math.pi + 0.4
                for r in (10, 11, 12):
                    c.px(16 + r * math.cos(a), 16 + r * math.sin(a), hit[1] if r < 12 else hit[3])
            c.px(16, 16, WHITE)
        else:
            for (x, y, r) in ((9, 25, 3), (22, 26, 3.5), (15, 28, 2)):
                m = ellmask(9, 7, 4, 3, r, r * 0.7)
                shade_mask(c, m, [C('e2e8f0'), C('cbd5e1'), C('94a3b8')], x - 4, y - 3, outline=False)
        cells.append(c)
    save(strip(cells), 'fx_tackle')
    # catch flash
    cells = []
    for i in range(3):
        c = fx_cell(seed=34 + i)
        if i == 0:
            m = polymask(32, 32, [(16, 9), (23, 16), (16, 23), (9, 16)])
            shade_mask(c, m, [WHITE, C('fef9c3'), C('fde68a')])
        elif i == 1:
            ring(c, 16, 16, 9, 9, C('fde68a'), outline=True, lit_front=False)
            sparkle(c, 16, 16, 1)
        else:
            for (x, y) in ((6, 9), (26, 7), (8, 24), (25, 24)):
                sparkle(c, x, y, 0 if (x + y) % 2 else 1)
        cells.append(c)
    save(strip(cells), 'fx_catch')
    # fumble / interception alert
    red = [C('fca5a5'), C('ef4444'), C('b91c1c')]
    cells = []
    for i, s in enumerate((8, 22, 16)):
        c = fx_cell(seed=37 + i)
        o = 16 - s // 2
        shade_mask(c, np.ones((s, s), bool), red, o, o)
        bar = max(2, s // 6)
        c.rect(16 - bar // 2, o + s // 6, bar, int(s * 0.45), WHITE)
        c.rect(16 - bar // 2, o + s - s // 6 - bar, bar, bar, WHITE)
        cells.append(c)
    save(strip(cells), 'fx_alert')
    # first down flash along the line
    cells = []
    for i in range(3):
        c = fx_cell(seed=40 + i)
        if i == 0:
            c.rect(15, 0, 2, 32, C('facc15'))
            c.rect(14, 0, 1, 32, C('fef08a'))
        elif i == 1:
            for x in range(11, 21):
                d = abs(x - 15.5)
                c.rect(x, 0, 1, 32, WHITE if d < 2 else C('fef08a') if d < 4 else C('facc15'))
        else:
            c.rect(15, 0, 2, 32, C('facc15'))
            for (x, y) in ((11, 4), (20, 12), (11, 20), (20, 27)):
                sparkle(c, x, y, 0 if y % 2 else 1, [C('ffffff'), C('fef08a'), C('facc15'), C('ca8a04')])
        cells.append(c)
    save(strip(cells), 'fx_firstdown')
    # big hit
    big = [C('ffffff'), C('fde047'), C('f97316'), C('b91c1c')]
    cells = []
    for i in range(4):
        c = fx_cell(64, 64, 44 + i)
        if i == 0:
            m = ellmask(64, 64, 32, 32, 17, 17)
            shade_mask(c, m, [WHITE, WHITE, C('fef9c3')])
        elif i == 1:
            burst(c, 32, 32, 31, [big[2], big[2], big[3], big[3]], rays=10, sharp=3, core=0.45)
            burst(c, 32, 32, 22, big, rays=10, sharp=3, rot=0.3, core=0.45)
        elif i == 2:
            ring(c, 32, 32, 26, 26, big[2], outline=True, lit_front=False)
            for k in range(10):
                a = k / 10 * 2 * math.pi
                m = np.ones((3, 3), bool)
                shade_mask(c, m, [big[1], big[2], big[3]], int(32 + 29 * math.cos(a)) - 1, int(32 + 29 * math.sin(a)) - 1)
        else:
            for (x, y, r) in ((18, 44, 7), (44, 46, 8), (31, 50, 5), (28, 38, 4)):
                m = ellmask(20, 16, 10, 8, r, r * 0.7)
                shade_mask(c, m, [C('cbd5e1'), C('94a3b8'), C('64748b')], x - 10, y - 8)
        cells.append(c)
    save(strip(cells), 'fx_bighit')
    # kick good / no good
    cells = []
    c = fx_cell(64, 64, 48)
    m = polymask(64, 64, [(10, 32), (18, 24), (27, 33), (46, 13), (54, 21), (27, 48)])
    shade_mask(c, m, [C('86efac'), C('22c55e'), C('15803d')])
    for (x, y) in ((8, 12), (56, 44), (44, 54)):
        sparkle(c, x, y, 1, [C('ffffff'), C('bbf7d0'), C('4ade80'), C('15803d')])
    cells.append(c)
    c = fx_cell(64, 64, 49)
    m = polymask(64, 64, [(15, 20), (20, 15), (32, 27), (44, 15), (49, 20), (37, 32), (49, 44), (44, 49),
                          (32, 37), (20, 49), (15, 44), (27, 32)])
    shade_mask(c, m, red)
    cells.append(c)
    save(strip(cells), 'fx_kick')
    # touchdown burst, peak frame
    c = fx_cell(128, 128, 50)
    rng = np.random.default_rng(12)
    for (cx, cy, R, col) in ((40, 34, 24, PRIM), (90, 56, 28, SEC), (58, 92, 18, WHITE)):
        for k in range(16):
            a = k / 16 * 2 * math.pi + 0.1
            for t in range(6):
                r = R - t * 1.6
                x, y = cx + r * math.cos(a), cy + r * math.sin(a)
                cc = WHITE if t == 0 else lit(col, 0.4) if t <= 2 else col if t <= 4 else dk(col, 0.3)
                c.px(x, y, cc)
                if t == 0:
                    c.px(x + 1, y, lit(col, 0.5))
                    c.px(x, y + 1, lit(col, 0.5))
        sparkle(c, cx, cy, 2, [WHITE, lit(col, 0.5), col, dk(col, 0.4)])
    for _ in range(40):
        x, y = int(rng.integers(2, 126)), int(rng.integers(2, 126))
        col = [PRIM, SEC, WHITE][rng.integers(3)]
        if rng.random() < 0.5:
            c.px(x, y, col)
            c.px(x + 1, y, dk(col, 0.3))
        else:
            c.px(x, y, col)
            c.px(x, y + 1, dk(col, 0.3))
    save(c, 'fx_td')


# ---------------------------------------------------------------- weather
def wtile(seed, player=True):
    t = turf_cell(88, 88, 60 + seed)
    t.rect(58, 0, 2, 88, C('eef2f0'))
    t.rect(59, 0, 1, 88, C('cfd6d2'))
    for y in range(88):
        t.px(60, y, dk(t.get(60, y), 0.22))
    if player:
        put(t, spr('run', seed % 8, 'home'), 34, 62)
    return t


def veiled(seed, density, col, col2, rng, cell=22):
    """Haze on the field, the player over it, and only a thin veil over him so he stays readable."""
    t = wtile(seed, player=False)
    fog_layer(t, density, col, col2, rng, cell)
    put(t, spr('run', seed % 8, 'home'), 34, 62, shadow=False)
    me = Pic(88, 88)
    me.a = t.a.copy()
    fog_layer(me, density * 0.3, col, col2, np.random.default_rng(seed), cell)
    for y in range(30, 64):
        for x in range(16, 50):
            t.a[y, x] = me.a[y, x]
    return t


def streak(t, x, y, n, dx, col, head):
    for i in range(n):
        t.px(x + dx * i, y + i, head if i == n - 1 else col)


def fog_layer(t, density, col, col2, rng, cell=22):
    n = value_noise(88, 88, cell, rng)
    for y in range(88):
        for x in range(88):
            d = density * (0.55 + 0.9 * n[y, x])
            b = BAYER4[y % 4, x % 4]
            if b < d:
                t.px(x, y, col2 if b < d * 0.4 else col)


def dark_layer(t, amount, spot=None, spot_r=0):
    for y in range(88):
        for x in range(88):
            k = amount
            if spot:
                d = math.hypot((x - spot[0]) / spot_r, (y - spot[1]) / (spot_r * 0.8))
                if d < 0.75:
                    continue
                if d < 1.0 and BAYER4[y % 4, x % 4] > (d - 0.75) / 0.25:
                    continue
            c = t.get(x, y)
            if k >= 1 or BAYER4[y % 4, x % 4] < k:
                t.px(x, y, mix(c, C('05080f'), 0.8))
            else:
                t.px(x, y, dk(c, 0.35 * k))


def puddle(t, cx, cy, rx, ry, ramp):
    m = ellmask(88, 88, cx, cy, rx, ry)
    rim = dilate(m) & ~m
    for y, x in zip(*np.nonzero(rim)):
        t.px(x, y, dk(t.get(x, y), 0.35))
    for y, x in zip(*np.nonzero(m)):
        top = not m[y - 1, x]
        c = ramp[0] if top else ramp[1] if y < cy else ramp[2]
        if BAYER4[y % 4, x % 4] < 0.12:
            c = ramp[3]
        t.px(x, y, c)
    for i in range(int(rx * 0.6)):
        t.px(cx - rx * 0.5 + i, cy - ry * 0.3, ramp[3])


WATER = [C('1e3a8a'), C('2563eb'), C('1d4ed8'), C('93c5fd')]
MUD = [C('3d2817'), C('5a3a22'), C('4a3020'), C('8f6a45')]
GOO = [C('7c4a03'), C('ca8a04'), C('a16207'), C('fde047')]


def weather():
    rows = {}
    rng = np.random.default_rng(77)
    # rain
    tiles = []
    for k, (n, ln, dx) in enumerate(((30, 4, 0), (70, 5, 0), (150, 7, 1))):
        t = wtile(k)
        if k == 2:
            dark_layer(t, 0.5)
        for _ in range(n):
            x, y = int(rng.integers(-6, 92)), int(rng.integers(-6, 88))
            streak(t, x, y, ln, -dx if dx else 0, C('9ec5f0'), C('e0f0ff'))
        for _ in range((0, 6, 14)[k]):
            x, y = int(rng.integers(4, 84)), int(rng.integers(8, 84))
            t.px(x - 1, y, C('dbeafe'))
            t.px(x + 1, y, C('dbeafe'))
            t.px(x, y - 1, WHITE)
        tiles.append(t)
    rows['rain'] = tiles
    # snow
    tiles = []
    for k in range(3):
        t = wtile(3 + k)
        if k >= 1:
            cover = 0.35 if k == 1 else 0.85
            for y in range(88):
                for x in range(88):
                    b = BAYER4[y % 4, x % 4]
                    c = t.get(x, y)
                    if b < cover and not (c[2] > 150 and c[0] < 80) and c[1] > c[0]:
                        t.px(x, y, C('eef2f7') if b < cover * 0.6 else C('cbd5e1'))
            put(t, spr('run', 3 + k, 'home'), 34, 62, shadow=False)
            for i in range(4):
                fx, fy = 6 + i * 6, 60 + (i % 2) * 3
                t.rect(fx, fy, 3, 2, C('94a3b8'))
                t.px(fx, fy, C('64748b'))
        for _ in range((25, 60, 130)[k]):
            x, y = int(rng.integers(0, 88)), int(rng.integers(0, 88))
            if k and rng.random() < 0.3:
                for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
                    t.px(x + dx, y + dy, WHITE if (dx, dy) == (0, 0) else C('dbe4ee'))
            else:
                t.px(x, y, WHITE)
        tiles.append(t)
    rows['snow'] = tiles
    # fog
    tiles = []
    for k, d in enumerate((0.18, 0.4, 0.65)):
        t = veiled(6 + k, d, C('cbd5e1'), C('e2e8f0'), rng)
        tiles.append(t)
    rows['fog'] = tiles
    # wind and debris
    tiles = []
    for k in range(3):
        t = wtile(9 + k)
        for _ in range((10, 22, 40)[k]):
            x, y, ln = int(rng.integers(-10, 88)), int(rng.integers(0, 88)), int(rng.integers(5, 12))
            for i in range(ln):
                t.px(x + i, y, C('f1f5f9') if i > ln - 3 else C('cbd5e1'))
        for _ in range((3, 8, 14)[k]):
            x, y = int(rng.integers(0, 86)), int(rng.integers(0, 86))
            col = [C('ea580c'), C('a16207'), C('65a30d')][rng.integers(3)]
            t.rect(x, y, 2, 2, col)
            t.px(x + 1, y + 1, dk(col, 0.4))
        if k == 2:
            for _ in range(5):
                x, y = int(rng.integers(0, 84)), int(rng.integers(0, 84))
                t.rect(x, y, 3, 2, C('f8fafc'))
                t.px(x + 2, y + 1, C('94a3b8'))
            for _ in range(16):
                t.px(int(rng.integers(0, 88)), int(rng.integers(0, 88)),
                     [C('f472b6'), C('22d3ee'), C('facc15'), C('a3e635')][rng.integers(4)])
        tiles.append(t)
    rows['wind'] = tiles
    # dust and falling matter
    tiles = []
    for k, d in enumerate((0.15, 0.35, 0.6)):
        t = veiled(12 + k, d, C('c2a06b'), C('d6b98c'), rng, cell=14)
        for _ in range((0, 3, 5)[k]):
            x, y = int(rng.integers(4, 80)), int(rng.integers(4, 80))
            m = ellmask(5, 5, 2, 2, 2.2, 2.2)
            shade_mask(t, m, [C('a8a29e'), C('78716c'), C('57534e')], x, y)
        if k >= 1:
            for (x, y) in ((14, 74), (70, 20)):
                m = ellmask(9, 5, 4, 2.5, 4, 2.2)
                shade_mask(t, m, [C('e7d3ad'), C('d6b98c'), C('b0915f')], x, y, outline=False)
        tiles.append(t)
    rows['dust'] = tiles
    # light and dark
    tiles = []
    t = wtile(15)
    dark_layer(t, 0.4)
    tiles.append(t)
    t = wtile(16)
    dark_layer(t, 0.75, spot=(34, 50), spot_r=22)
    tiles.append(t)
    t = wtile(17)
    dark_layer(t, 1.0, spot=(34, 50), spot_r=17)
    tiles.append(t)
    rows['dark'] = tiles
    # heat
    tiles = []
    for k in range(3):
        t = wtile(18 + k)
        amp = (0, 1, 1)[k]
        src = t.a.copy()
        for y in range(88):
            if (y // 4) % 2 == 0 and amp:
                s = int(round(amp * math.sin(y / 2.0 + k)))
                t.a[y] = np.roll(src[y], s, axis=0)
        for y in range(0, 88, 7):
            for x in range(88):
                if BAYER4[y % 4, x % 4] < (0.15, 0.3, 0.5)[k] and (x + y * 3) % 5 == 0:
                    t.px(x, y, lit(t.get(x, y), 0.25))
        for _ in range((0, 6, 16)[k]):
            x, y = int(rng.integers(0, 88)), int(rng.integers(4, 88))
            t.px(x, y, C('fde047'))
            t.px(x, y + 1, C('f97316'))
            t.px(x, y + 2, C('b45309'))
        if k == 2:
            for (x, y) in ((12, 78), (74, 72)):
                for i in range(7):
                    w_ = 2 - abs(i - 3) // 2
                    for dx in range(-w_, w_ + 1):
                        t.px(x + dx, y - i, [C('fffbe6'), C('fde047'), C('f97316'), C('dc2626')][min(3, abs(dx) + i // 3)])
        tiles.append(t)
    rows['heat'] = tiles
    # ground water and goo
    tiles = []
    t = turf_cell(88, 88, 81)
    t.rect(58, 0, 2, 88, C('eef2f0'))
    puddle(t, 18, 72, 12, 5, WATER)
    put(t, spr('run', 1, 'home'), 34, 62)
    tiles.append(t)
    t = turf_cell(88, 88, 82)
    t.rect(58, 0, 2, 88, C('eef2f0'))
    puddle(t, 36, 62, 22, 8, MUD)
    puddle(t, 72, 20, 9, 4, GOO)
    put(t, spr('run', 2, 'home'), 34, 62)
    tiles.append(t)
    t = turf_cell(88, 88, 83)
    for y in range(38, 88):
        for x in range(88):
            c = WATER[1] if BAYER4[y % 4, x % 4] < 0.8 else WATER[3]
            if y == 38:
                c = WATER[3]
            t.px(x, y, c)
    t.rect(58, 0, 2, 38, C('eef2f0'))
    put(t, spr('run', 4, 'home'), 34, 62, shadow=False)
    for (x, y) in ((26, 60), (43, 59), (24, 63), (45, 62), (30, 57), (40, 56)):
        t.px(x, y, WHITE)
    for x in range(26, 44):
        t.px(x, 63, C('dbeafe'))
    for (x, y, w_) in ((8, 50, 6), (66, 72, 7), (70, 46, 5)):
        t.rect(x, y, w_, 1, WATER[3])
    tiles.append(t)
    rows['water'] = tiles
    for name, tiles in rows.items():
        save(strip(tiles, 8), f'wx_{name}')
    # player marks
    cells = []
    for i in range(3):
        c = turf_cell(16, 16, 90 + i)
        if i == 0:
            c.rect(6, 12, 4, 2, C('93c5fd'))
            c.rect(7, 10, 2, 2, WHITE)
        elif i == 1:
            c.rect(3, 12, 10, 2, C('93c5fd'))
            for (x, y) in ((3, 8), (12, 8), (7, 6)):
                c.rect(x, y, 2 if x != 7 else 2, 3, WHITE)
                c.px(x, y + 2, C('bfdbfe'))
        else:
            c.rect(2, 13, 12, 1, C('93c5fd'))
            for (x, y) in ((1, 9), (14, 8), (8, 4), (4, 6)):
                c.px(x, y, WHITE)
        cells.append(c)
    snow = Pic(16, 16)
    for y in range(16):
        for x in range(16):
            snow.px(x, y, C('eef2f7') if BAYER4[y % 4, x % 4] < 0.85 else C('cbd5e1'))
    s1 = Pic(16, 16)
    s1.a = snow.a.copy()
    for (x, y) in ((3, 5), (9, 9)):
        s1.rect(x, y, 3, 2, C('94a3b8'))
        s1.px(x, y, C('64748b'))
    s2 = Pic(16, 16)
    s2.a = snow.a.copy()
    s2.rect(1, 7, 13, 3, C('cbd5e1'))
    s2.rect(2, 8, 11, 1, C('94a3b8'))
    s2.px(14, 6, WHITE)
    s2.px(14, 10, WHITE)
    cells += [s1, s2]
    c = turf_cell(16, 16, 95)
    m = polymask(16, 16, [(3, 10), (6, 8), (11, 8), (13, 11), (9, 13), (4, 13)])
    shade_mask(c, m, [C('8f6a45'), C('5a3a22'), C('3d2817')], outline=False)
    c.px(2, 7, C('5a3a22'))
    c.px(13, 7, C('5a3a22'))
    cells.append(c)
    c = turf_cell(16, 16, 96)
    m = polymask(16, 16, [(4, 10), (7, 5), (9, 5), (12, 10), (10, 13), (6, 13)])
    shade_mask(c, m, [C('fde047'), C('ca8a04'), C('a16207')], outline=False)
    cells.append(c)
    for i in range(3):
        c = turf_cell(16, 16, 97 + i)
        r = (2.5, 5, 6)[i]
        for (x, y, rr) in ((8, 12, r), (5, 11, r * 0.7), (11, 11, r * 0.7)) if i else ((8, 12, r),):
            m = ellmask(16, 16, x, y, rr, rr * 0.6)
            for yy, xx in zip(*np.nonzero(m)):
                if i < 2 or BAYER4[yy % 4, xx % 4] < 0.6:
                    c.px(xx, yy, C('e7d3ad') if yy < y else C('d6b98c'))
        cells.append(c)
    save(strip(cells, 2), 'wx_marks')


if __name__ == '__main__':
    kick_view()
    sideline_people()
    plates()
    effects()
    weather()
