"""Weather over the whole field, end line to end line, as animated WebP.

Each family draws in three passes: ground effects (wet sheen, snow cover, puddles, fog banks
lying on the turf) under the players, the players themselves, then what falls or drifts in the
air over everything at partial opacity so the action stays readable. Strength `s` scales every
family; the level 5 showpiece runs at ROOF of it, a perk of the showpiece venue.
Usage: python3 wx_field.py [family ...]"""
import json
import math
import pathlib
import sys

import numpy as np
from PIL import Image

import gen
import gen2
from gen import C, BAYER4

HERE = pathlib.Path(__file__).parent
OUT = HERE / 'preview' / 'weather'
OUT.mkdir(parents=True, exist_ok=True)
ROOF = 0.5
FAMILIES = ['rain', 'snow', 'fog', 'wind', 'dust', 'dark', 'heat', 'water']


def col(h):
    return np.array(C(h), np.float32)


def bayer(h, w, y0=0):
    return np.tile(BAYER4, (h // 4 + 2, w // 4 + 1))[y0 % 4:y0 % 4 + h, :w]


def wrap_noise(w, h, cell, seed):
    """Value noise that wraps horizontally at w, so it scrolls forever."""
    rng = np.random.default_rng(seed)
    gw, gh = w // cell, h // cell + 2
    g = rng.random((gh, gw))
    fy, fx = np.arange(h) / cell, np.arange(w) / cell
    y0, x0 = fy.astype(int), fx.astype(int)
    ty, tx = fy - y0, fx - x0
    ty, tx = ty * ty * (3 - 2 * ty), tx * tx * (3 - 2 * tx)
    a, b = g[y0][:, x0 % gw], g[y0][:, (x0 + 1) % gw]
    c, d = g[y0 + 1][:, x0 % gw], g[y0 + 1][:, (x0 + 1) % gw]
    top = a + (b - a) * tx[None, :]
    bot = c + (d - c) * tx[None, :]
    return top + (bot - top) * ty[:, None]


class Layer:
    """An overlay: colors plus coverage, faded over the frame as a whole."""
    def __init__(self, h, w):
        self.a = np.zeros((h, w, 3), np.float32)
        self.m = np.zeros((h, w), np.float32)

    def put(self, xs, ys, c, m=1.0):
        xs, ys = np.asarray(xs).astype(int), np.asarray(ys).astype(int)
        ok = (xs >= 0) & (xs < self.a.shape[1]) & (ys >= 0) & (ys < self.a.shape[0])
        self.a[ys[ok], xs[ok]] = c
        self.m[ys[ok], xs[ok]] = m

    def over(self, img, alpha):
        k = (self.m * alpha)[..., None]
        return img * (1 - k) + self.a * k


def setup(tier):
    """The empty field, the same field with the players, and where the players are."""
    gen.set_camera(2232, 489)
    pic, clean = gen.scene(tier)
    base = clean.a.astype(np.float32)
    full = pic.a.astype(np.float32)
    who = np.any(np.abs(full - base) > 0.5, axis=2)
    return base, full, who


def posts_mask(tier):
    """Where the goal posts stand, so ground cover goes under them, not over."""
    p = gen.Pic(gen.W, gen.H)
    p.a[:] = 7
    gen.goal_posts(p, tier)
    m = np.any(p.a != 7, axis=2)
    return m | np.roll(m, 1, 1) | np.roll(m, -1, 1)


def compose(ground, full, who):
    return np.where(who[..., None], full, ground)


def render(name, tier, s, tag=None):
    base, full, who = setup(tier)
    H, W = base.shape[:2]
    FY, FH = gen.FY, gen.FH
    field = np.zeros((H, W), bool)
    field[FY:FY + FH, max(0, int(gen.yx(-10))):int(gen.yx(110)) + 2] = True
    rng = np.random.default_rng(7)
    B = bayer(H, W)
    frames, ms = [], 80

    if name == 'rain':
        T, v, ms = 12, 45, 60                         # 45 px a frame, 12 frames: falls exactly 540
        n = int(5200 * s)
        x0, y0 = rng.integers(0, W + 200, n), rng.integers(0, H, n)
        ln = rng.integers(6, 11, n)
        wet = base.copy()
        wet[field] = wet[field] * (1 - 0.14 * s) + col('35607e') * 0.14 * s     # a wet sheen
        spl = np.argwhere(field)[rng.integers(0, field.sum(), int(500 * s))]
        ph = rng.integers(0, 6, len(spl))
        for t in range(T):
            img = compose(wet, full, who)
            lay = Layer(H, W)
            for i in range(11):
                y = (y0 + v * t) % H + i
                x = x0 - 0.35 * y - 100
                use = i < ln
                lay.put(x[use], y[use], col('e0f0ff') if i >= 8 else col('9ec5f0'))
            for k, (yy, xx) in enumerate(spl):         # splashes on the turf
                age = (t - ph[k]) % 6
                if age == 0:
                    lay.put([xx], [yy], col('ffffff'))
                elif age == 1:
                    lay.put([xx - 1, xx + 1, xx], [yy, yy, yy - 1], col('dbeafe'))
                elif age == 2:
                    lay.put([xx - 2, xx + 2], [yy, yy], col('bfdbfe'))
            frames.append(lay.over(img, 0.5))

    elif name == 'snow':
        T, v, ms = 24, 22.5, 80                       # 24 frames x 22.5 px: falls exactly 540
        n = int(3600 * s)
        x0, y0 = rng.integers(0, W, n), rng.integers(0, H, n)
        ph, big = rng.random(n) * 6.28, rng.random(n) < 0.25
        cover = float(np.clip(1.15 * s - 0.15, 0, 1))  # the share of the ground under snow: all of it when heavy
        grain = rng.random((H, W))                     # drifts: solid patches with grainy edges
        drift = wrap_noise(W, H, 40, 3) * 0.65 + wrap_noise(W, H, 10, 4) * 0.35 + (grain - 0.5) * 0.12
        ground = np.zeros((H, W), bool)
        ground[gen.STANDS_H:] = True                   # the sidelines and the aprons as well as the field
        swept = np.zeros((H, W), bool)                 # the crew keeps the yard lines and sidelines brushed
        xa, xb = int(round(gen.yx(-10))), int(round(gen.yx(110)))
        for yd in [-10] + list(range(0, 101, 5)) + [110]:
            x = int(round(gen.yx(yd)))
            swept[FY - 1:FY + FH + 1, max(0, x - 2):x + 4] = True
        for y in (gen.SIDE_TOP, gen.SIDE_BOT):        # the sidelines as painted (`gen.sideline_bands`)
            swept[y - 2:y + 6, max(0, xa - 2):xb + 4] = True
        thr = np.quantile(drift[ground], 1 - cover) if cover < 1 else -1
        lay_m = ground & ~swept & (drift > thr) & ~posts_mask(tier)
        cov = base.copy()
        cov[lay_m] = col('eef2f7')
        cov[lay_m & (wrap_noise(W, H, 24, 5) + (B - 0.5) * 0.12 < 0.36)] = col('e2e8f0')   # soft hollows
        inner = np.roll(lay_m, 1, 0) & np.roll(lay_m, -1, 0) & np.roll(lay_m, 1, 1) & np.roll(lay_m, -1, 1)
        cov[lay_m & ~inner] = col('cbd5e1')            # a drift's edge, and the bank where a line was swept
        cov[lay_m & (grain < 0.006)] = col('dbe4ee')
        dust = np.zeros((H, W), bool)
        dust[:gen.STANDS_H] = grain[:gen.STANDS_H] < 0.05 + 0.25 * cover    # settling on the stands and crowd
        cov[dust] = cov[dust] * 0.35 + col('f1f5f9') * 0.65
        for t in range(T):
            img = compose(cov, full, who)
            lay = Layer(H, W)
            y = (y0 + v * t) % H
            x = x0 + np.round(2 * np.sin(2 * math.pi * 2 * t / T + ph))
            lay.put(x, y, col('ffffff'))
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                lay.put(x[big] + dx, y[big] + dy, col('dbe4ee'))
            frames.append(lay.over(img, 0.85 if tier < 5 else 0.7))

    elif name in ('fog', 'dust'):
        T, ms = 24, 90
        WN = 480                                        # the bank pattern repeats every 480 px
        nz = wrap_noise(WN, H, 48, 11) * 0.65 + wrap_noise(WN, H, 16, 12) * 0.35
        c1, c2 = (col('cbd5e1'), col('e2e8f0')) if name == 'fog' else (col('c2a06b'), col('d6b98c'))
        dens = (0.5 if name == 'fog' else 0.4) * s
        grit = rng.integers(0, W, (int(900 * s), 2)) if name == 'dust' else None
        grain_f = rng.random((H, W))
        for t in range(T):
            shift = t * WN // T
            nn = np.tile(np.roll(nz, -shift, axis=1), (1, W // WN + 1))[:, :W]
            dd = np.clip(dens * (0.35 + 1.1 * nn), 0, 1)
            dd = np.floor(dd * 6 + grain_f * 0.9) / 6     # a few soft steps, broken by a little grain
            lay = Layer(H, W)
            lay.a[:] = np.where((nn > 0.6)[..., None], c2, c1)
            lay.m[:] = dd
            ground = lay.over(base, 0.9)                 # banks lying on the field, under the players
            img = compose(ground, full, who)
            img = lay.over(img, 0.18)                    # and a thin veil drifting over them
            if grit is not None:                         # grit blowing through
                g = Layer(H, W)
                gx = (grit[:, 0] + 30 * t) % W
                gy = grit[:, 1] % H
                g.put(gx, gy, col('8a6a3e'))
                g.put(gx - 1, gy, col('b0915f'))
                img = g.over(img, 0.8)
            frames.append(img)

    elif name == 'wind':
        # blowing left to right, shown by what it moves: the ribbons on the uprights, a windsock on
        # each far corner, gusts combing the grass and a little litter skittering across
        T, ms = 24, 70
        WN = 480
        comb = (wrap_noise(WN, H * 6, 40, 21) * 0.7 + wrap_noise(WN, H * 6, 14, 22) * 0.3)[::6]   # long streaks
        turf = np.zeros((H, W), bool)
        turf[FY:FY + FH] = True
        if tier <= 2:
            turf[gen.STANDS_H:] = True
        turf &= (base[..., 1] > base[..., 0] + 12) & (base[..., 1] > base[..., 2] + 12)   # the grass, not the paint
        mid = FY + gen.WX / 2 * 8
        half = 9.25 / 3 * 8
        tops = []
        for end in (-10, 110):
            out = -1 if end < 0 else 1
            xb = gen.yx(end) + (0 if end < 0 else 2)
            for side in (-half, half):
                tops.append((xb + 30 * 0.7 * out + 1, mid + side - 72, side < 0))
        xa, xe = gen.yx(-10), gen.yx(110)
        socks = [(xa - 34, FY - 3), (xe + 36, FY - 3)]
        n = int(36 * s) + 4
        lit_ = [(rng.integers(0, W), rng.integers(FY + 6, FY + FH - 4), rng.uniform(5, 9), int(rng.integers(0, T)),
                 rng.integers(0, 4)) for _ in range(n)]
        litter = [col('f8fafc'), col('ea580c'), col('a16207'), col('fde68a')]
        RIB = [col('f97316'), col('c2410c')]
        SOCK = [col('f97316'), col('f8fafc')]

        def ribbon(lay, tx, ty, t, ph, far):
            L = 7 + 13 * s
            a = math.radians(18 + 66 * s)                   # from hanging straight down to streaming out
            dx, dy = math.sin(a), math.cos(a)
            for k in range(2):                              # two ribbons a post
                for u in np.arange(0, L, 0.5):
                    w = (0.3 + 1.3 * s) * (u / L) * math.sin(u * 0.9 - 2 * math.pi * 3 * t / T + ph + k * 1.7)
                    x, y = tx + u * dx + w * dy + k, ty + u * dy - w * dx + k * 0.5
                    c = RIB[k] * (0.7 if far else 1.0)
                    lay.put([round(x), round(x)], [round(y), round(y) + 1], c)

        def windsock(lay, bx, by, t):
            hp = 44
            ys_ = np.arange(by - hp, by + 1)                # the pole
            lay.put(np.full(len(ys_), bx - 1), ys_, gen.OUTL)
            lay.put(np.full(len(ys_), bx + 2), ys_, gen.OUTL)
            lay.put(np.full(len(ys_), bx), ys_, col('cbd5e1'))
            lay.put(np.full(len(ys_), bx + 1), ys_, col('64748b'))
            mx, my = bx + 2, by - hp + 3
            L = 30 * (0.7 + 0.3 * s)
            a = math.radians(14 + 74 * s)
            dx, dy = math.sin(a), math.cos(a)
            for rim, pass_ in ((1, 0), (0, 1)):
                for u in np.arange(0, L, 0.35):
                    r = 5.2 - 2.8 * u / L + rim
                    w = (0.2 + 1.4 * s) * (u / L) ** 1.2 * math.sin(u * 0.45 - 2 * math.pi * 2 * t / T)
                    cx, cy = mx + u * dx + w * dy, my + u * dy - w * dx
                    band = SOCK[int(u / (L / 5)) % 2]
                    for vv in np.arange(-r, r + 0.01, 0.5):
                        x, y = round(cx + vv * dy), round(cy - vv * dx)
                        if pass_ == 0:
                            lay.put([x], [y], gen.OUTL)
                        else:
                            lay.put([x], [y], band * (1.0 if vv < r * 0.3 else 0.78))
        for t in range(T):
            nn = np.tile(np.roll(comb, -t * WN // T, axis=1), (1, W // WN + 1))[:, :W]
            img = compose(base, full, who)
            g = turf & ~who & (nn > 0.7 - 0.1 * s) & (B < 0.5)
            img[g] = img[g] * 0.88 + col('d9f99d') * 0.12    # a gust running over the grass
            items = Layer(H, W)
            for (x0, y0, vx, p, ci) in lit_:
                age = (t + p) % T
                x = (x0 + vx * age) % W
                y = y0 + round(1.5 * math.sin(age * 0.8 + x0))
                if age % 2:
                    items.put([x, x + 1], [y, y], litter[ci])
                else:
                    items.put([x, x], [y, y - 1], litter[ci])
                items.put([x + 1], [y + 2], col('1e293b'))   # its shadow on the turf
            for i, (tx, ty, far) in enumerate(tops):
                ribbon(items, tx, ty, t, i * 1.3, far)
            for bx, by in socks:
                windsock(items, round(bx), by, t)
            frames.append(items.over(img, 1.0))

    elif name == 'dark':
        T, ms = 8, 120
        g = 0.62 * s
        ys, xs = np.mgrid[0:H, 0:W]
        pools = np.zeros((H, W), np.float32)
        towers = list(range(70, W, 810)) if tier in (2, 3, 4) else []
        for tx in towers:                                # light towers pool on the near field
            pools = np.maximum(pools, np.exp(-(((xs - tx) / 420.0) ** 2 + ((ys - (gen.FY + 160)) / 220.0) ** 2)))
        if tier == 5:                                    # lights above the stands, all along
            pools = np.maximum(pools, 0.55 * np.exp(-((ys - (gen.FY + gen.FH / 2)) / 260.0) ** 2))
        for t in range(T):
            flick = 1.0 + 0.04 * math.sin(2 * math.pi * t / T)
            k = g * (1 - 0.75 * pools) * flick
            k = (np.round(k * 12 + (B - 0.5)) / 12)[..., None]   # dithered steps, not a smooth wash
            img = compose(base, full, who) * (1 - k) + col('0b1430') * k * 0.6
            frames.append(img)

    elif name == 'heat':
        T, ms = 12, 70
        img0 = compose(base, full, who)
        warm = img0 * (1 - 0.08 * s) + col('ffb36b') * 0.08 * s
        for t in range(T):
            img = warm.copy()
            for y in range(gen.FY, gen.FY + gen.FH):    # rows shimmer in a travelling wave
                if (y // 3) % 2 == 0:
                    sft = int(round(1.4 * s * math.sin(y / 2.0 + 2 * math.pi * t / T)))
                    if sft:
                        img[y] = np.roll(warm[y], sft, axis=0)
            on = (B < 0.12 * s) & (((np.arange(W)[None, :] + np.arange(H)[:, None] * 3 + t) % 5) == 0) & field
            img[on] = img[on] * 0.75 + 255 * 0.25
            frames.append(img)

    elif name == 'water':
        # standing water: puddles in the low spots of a crowned field (out toward the sidelines)
        # and in the worn middle, each with a dark wet rim, shallow edges the grass shows through,
        # deeper water inside, glints, and drips rippling out
        from scipy import ndimage
        T, ms = 12, 90
        WATER = [col(h) for h in ('2b5573', '3b6e8f', '4f86a8', '6ba3c4', 'a5cfe6', 'eff8ff')]
        Hs = int(H / gen.K) + 2                         # noise laid on the ground, then squashed like the field
        rows = (np.arange(H) / gen.K).astype(int)
        nz = (wrap_noise(W, Hs, 64, 31) * 0.55 + wrap_noise(W, Hs, 22, 32) * 0.35
              + wrap_noise(W, Hs, 9, 33) * 0.1)[rows]
        ys, xs = np.mgrid[0:H, 0:W]
        acr = np.clip((ys - FY) / FH, 0, 1)
        along = (xs - gen.GL) / gen.YD
        crown = np.abs(acr - 0.5) * 2
        worn = np.exp(-((acr - 0.5) / 0.16) ** 2) * np.exp(-((along - 50) / 32) ** 2)
        depth = nz * 0.75 + 0.3 * crown ** 2 + 0.3 * worn
        ground = np.zeros((H, W), bool)
        ground[FY + 5:FY + FH - 5] = True
        thr = np.quantile(depth[ground], 1 - (0.04 + 0.12 * s))
        pud = ground & (depth > thr)
        pud = ndimage.binary_opening(pud, np.ones((2, 3), bool))
        lab, k = ndimage.label(pud)
        size = ndimage.sum(pud, lab, range(1, k + 1))
        pud = np.isin(lab, 1 + np.flatnonzero(size >= 25))
        d = np.zeros((H, W))
        d[pud] = (depth[pud] - thr) / max(1e-6, depth[pud].max() - thr)
        rim = ndimage.binary_dilation(pud, np.ones((3, 5), bool), iterations=1) & ~pud
        ground_ = base.copy()
        ground_[rim] = ground_[rim] * 0.68 + col('3f3a24') * 0.12     # soaked turf round the edge
        lvl = np.clip(np.floor(d * 4.5 + (B - 0.5) * 0.35), 0, 3).astype(int)
        shallow = pud & (lvl == 0)
        ground_[shallow] = ground_[shallow] * 0.45 + WATER[3] * 0.55   # the grass shows through
        for L_, c in ((1, WATER[2]), (2, WATER[1]), (3, WATER[0])):
            ground_[pud & (lvl == L_)] = c
        top = pud & ~np.roll(pud, 1, 0)
        bot = pud & ~np.roll(pud, -1, 0)
        ground_[top] = ground_[top] * 0.6                # the far bank's shade
        ground_[bot & (lvl > 0)] = WATER[4]              # sky caught on the near edge
        grain = rng.random((H, W))
        glint = np.argwhere(pud & (lvl > 1) & (grain < 0.004))
        gph = rng.integers(0, T, len(glint))
        cand = np.argwhere(pud & (lvl > 0))
        drips = cand[rng.integers(0, len(cand), int(18 * s) + 4)]
        dph = rng.integers(0, T, len(drips))
        for t in range(T):
            img = ground_.copy()
            on = ((t + gph) % T) < 2
            img[glint[on, 0], glint[on, 1]] = WATER[5]
            for (cy, cx), p in zip(drips, dph):          # a ring spreading from each drip
                age = (t + p) % T
                if age > 5:
                    continue
                r = 1 + age * 1.3
                for th in np.linspace(0, 2 * math.pi, int(8 + r * 6), endpoint=False):
                    y, x = int(round(cy + r * 0.5 * math.sin(th))), int(round(cx + r * math.cos(th)))
                    if 0 <= y < H and 0 <= x < W and pud[y, x]:
                        img[y, x] = WATER[4] if age < 4 else WATER[3]
            frames.append(compose(img, full, who))

    gen.set_camera(960, 0)
    out = OUT / f'{name}_{tag or "L%d" % tier}.webp'
    ims = [Image.fromarray(np.clip(f, 0, 255).astype(np.uint8)) for f in frames]
    ims[0].save(out, save_all=True, append_images=ims[1:], duration=ms, loop=0, lossless=True, method=3)
    print(out.name, len(frames), f'{out.stat().st_size / 1e6:.1f} MB', flush=True)


if __name__ == '__main__':
    T = {x['abbr']: x for x in json.load(open(HERE / 'teams.json'))}
    gen.set_matchup(T['BOS'], T['PHI'])
    for name in sys.argv[1:] or FAMILIES:
        render(name, 2, 1.0)
        render(name, 5, ROOF)
