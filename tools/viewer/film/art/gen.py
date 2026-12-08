"""16-bit placeholder environment: field and stands for stadium levels 0-5.

Writes scene_L{n}.png (960x540 game picture with the real player sprites),
field_L{n}.png and stands_L{n}.png crops into this folder.
"""
import math
import os
import pathlib
import numpy as np
from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
SPRITES = HERE.parent / 'sprites'

W, H = 960, 540
STANDS_H = 84          # rows 0..83
FY, FH = 100, 427      # field rows 100..526
# ⚠️ THE SIDELINE IS OUT OF BOUNDS, AND ITS INNER EDGE IS THE ENGINE'S (owner, 2026-12-07: *"sideline catches look like the
# player is just barely out of bounds"*). The white band was painted four rows INSIDE the field (26.17-26.67 yd from the
# middle) while the engine's out of bounds starts at `field.FIELD_HALF_WIDTH`, 26.5: a receiver legitimately in at 26.1-26.4
# stood on the paint. Each band now ends where the engine's sideline begins and runs four rows outward from it
# (`sideline_bands`, painted after `sideline` so the ground outside the field does not cover it).
ENGINE_HALF_WIDTH = 26.5                              # `field.FIELD_HALF_WIDTH`, yards from the middle to a sideline
SIDE_INSET = int(round((53.333 / 2 - ENGINE_HALF_WIDTH) * FH / 53.333))   # rows: the field edge to the engine's sideline
SIDE_TOP = FY + SIDE_INSET - 4                        # the far band: rows SIDE_TOP..SIDE_TOP+3
SIDE_BOT = FY + FH - SIDE_INSET                       # the near band: rows SIDE_BOT..SIDE_BOT+3
X0 = 18                # a 5-yard line
YD = 17.4
CAMX = 0               # world offset of the camera; the full-field view shifts everything right
GL = -243              # x of the left goal line (the 15 sits at X0)


def yx(yd):
    """Screen x of a yard line, counted from the left goal line (-10 and 110 are the end lines)."""
    return GL + yd * YD


def set_camera(width, camx):
    """960 wide at camx 0 is the game view; a wider canvas with camx > 0 shows more field."""
    global W, CAMX, GL, X0
    W, CAMX = width, camx
    GL, X0 = -243 + camx, 18 + camx


def C(h):
    h = h.lstrip('#')
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.int16)


def mix(a, b, t):
    return np.round(a * (1 - t) + b * t).astype(np.int16)


WHITE, BLACK = C('ffffff'), C('000000')
OUTL = C('0b1220')
# ⚠️ AN OUTLINE IS THE COLOUR IT OUTLINES, DARKENED (owner, 2026-10-24: *"change the stadium scripts to shade the edges. we
# should also try to do the same for the crest on the field"*), the film page's rule for its sprites (`shadeEdges`). OUTL
# is still the colour of solid dark hardware -- the LED housings, the light-tower lamp bank, the level-4 ribbon -- which is
# a panel, not an edge.
EDGE_SHADE = 0.75


def edge(c):
    """The edge of something this colour."""
    return np.round(np.asarray(c, dtype=np.float64) * EDGE_SHADE).astype(np.int16)


def lit(c, t):
    return mix(c, WHITE, t)


def dk(c, t):
    return mix(c, BLACK, t)


# the home team (Boston Normals) and the visitors (Philadelphia Broads), from config.json
HOME_NAME, HOME_ABBR = 'NORMALS', 'BOS'
AWAY_ABBR = 'PHI'
PRIM, SEC = C('ff8c00'), C('1565c0')
APRIM, ASEC = C('c51162'), C('00bcd4')
# the visitors' road kit: white with team trim (see set_matchup for pale-colored teams)
AJERSEY, AJERSEY_DK, ATRIM = C('f1f5f9'), C('c4ccd6'), APRIM
# kit colors: a team whose main color is near-white wears its other color (see set_matchup)
KPRIM, KSEC, AKPRIM, AKSEC = PRIM, SEC, APRIM, ASEC

def luma(c):
    return (0.299 * int(c[0]) + 0.587 * int(c[1]) + 0.114 * int(c[2])) / 255


def set_matchup(home, away):
    """Point every generator at a home and a visiting team (rows from teams.json)."""
    import sys
    v = {'HOME_NAME': home['name'].upper(), 'HOME_ABBR': home['abbr'], 'AWAY_ABBR': away['abbr'], 'HOME_TEAM': home['name'],
         'PRIM': C(home['color'].lstrip('#')), 'SEC': C(home['secondary'].lstrip('#')),
         'APRIM': C(away['color'].lstrip('#')), 'ASEC': C(away['secondary'].lstrip('#')),
         'CREST_TERTIARY': C(home['tertiary'].lstrip('#'))}
    def kit_pair(p, s):
        whitish = luma(p) > 0.82 and int(p.max()) - int(p.min()) < 40
        return (s, p) if whitish else (p, s)
    v['KPRIM'], v['KSEC'] = kit_pair(v['PRIM'], v['SEC'])
    v['AKPRIM'], v['AKSEC'] = kit_pair(v['APRIM'], v['ASEC'])
    if luma(v['KPRIM']) > 0.75:     # a pale home jersey: the visitors wear their color instead of white
        v['AJERSEY'], v['AJERSEY_DK'], v['ATRIM'] = v['AKPRIM'], dk(v['AKPRIM'], 0.3), v['AKSEC']
    else:
        trim = next((c for c in (v['AKPRIM'], v['AKSEC']) if luma(c) < 0.7), dk(v['AKPRIM'], 0.45))
        v['AJERSEY'], v['AJERSEY_DK'], v['ATRIM'] = C('f1f5f9'), C('c4ccd6'), trim
    for name in ('gen', 'gen2', 'gen3', 'civ'):
        mod = sys.modules.get(name) or (sys.modules['__main__'] if name == 'gen' and __name__ == '__main__' else None)
        if mod is None:
            continue
        for k, val in v.items():
            if hasattr(mod, k):
                setattr(mod, k, val)
    _CREST.clear()


ANIM = None   # {'t': tick, 'mode': 'idle'|'cheer'} while rendering animation frames

BAYER4 = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) / 16.0


class Pic:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.a = np.zeros((h, w, 3), np.int16)

    def px(self, x, y, c):
        x, y = int(x), int(y)
        if 0 <= x < self.w and 0 <= y < self.h:
            self.a[y, x] = c

    def get(self, x, y):
        x, y = int(x), int(y)
        if 0 <= x < self.w and 0 <= y < self.h:
            return self.a[y, x].copy()
        return BLACK

    def rect(self, x, y, w, h, c):
        x0, y0 = max(0, int(x)), max(0, int(y))
        x1, y1 = min(self.w, int(x + w)), min(self.h, int(y + h))
        if x1 > x0 and y1 > y0:
            self.a[y0:y1, x0:x1] = c

    def shade(self, x, y, w, h, t, dither=False):
        """Darken a box by t; with dither, only on half the pixels (Bayer)."""
        x0, y0 = max(0, int(x)), max(0, int(y))
        x1, y1 = min(self.w, int(x + w)), min(self.h, int(y + h))
        for yy in range(y0, y1):
            for xx in range(x0, x1):
                if dither and BAYER4[yy % 4, xx % 4] >= 0.5:
                    continue
                self.a[yy, xx] = dk(self.a[yy, xx], t)

    def save(self, path):
        Image.fromarray(np.clip(self.a, 0, 255).astype(np.uint8)).save(path)


def value_noise(w, h, cell, rng):
    gw, gh = w // cell + 3, h // cell + 3
    g = rng.random((gh, gw))
    ys, xs = np.arange(h) / cell, np.arange(w) / cell
    yi, xi = ys.astype(int), xs.astype(int)
    ty, tx = ys - yi, xs - xi
    ty, tx = ty * ty * (3 - 2 * ty), tx * tx * (3 - 2 * tx)
    a = g[yi][:, xi]
    b = g[yi][:, xi + 1]
    c = g[yi + 1][:, xi]
    d = g[yi + 1][:, xi + 1]
    top = a + (b - a) * tx[None, :]
    bot = c + (d - c) * tx[None, :]
    return top + (bot - top) * ty[:, None]


# ---------------------------------------------------------------- team lettering
from PIL import ImageDraw, ImageFont  # noqa: E402
_INC = {}
# the site's lettering font, from the floosball-react checkout beside this repo (FLOOS_INCONSOLATA to point elsewhere)
INC_PATH = os.environ.get('FLOOS_INCONSOLATA', '/Users/andrew/Projects/floosball-react/src/fonts/Inconsolata-SemiBold.ttf')


def _incMask(s, size):
    if size not in _INC:
        _INC[size] = ImageFont.truetype(INC_PATH, size)
    f = _INC[size]
    l, t, r, b = f.getbbox(s)
    im = Image.new('L', (r + 2, b + 2), 0)
    ImageDraw.Draw(im).text((0, 0), s, font=f, fill=255)
    m = np.array(im) > 110
    ys, xs = np.nonzero(m)
    return m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


HOME_TEAM = 'Normals'
CREST_TERTIARY = C('ffa733')
_CREST = {}


def crest(w, h, outline=True):
    """The home team's real crest (rendered from avatar_generator), pixelated to w x h:
    hard alpha, colors snapped to the team palette, edged in its own colours darkened (`edge`)."""
    key = (w, h, outline)
    if key in _CREST:
        return _CREST[key]
    src = Image.open(HERE / 'crests' / f'{HOME_TEAM}_256.png').convert('RGBA').resize((w, h), Image.LANCZOS)
    a = np.array(src).astype(np.int16)
    pal = crest_colors()
    out = np.zeros((h + 2, w + 2, 4), np.uint8)
    solid = a[..., 3] >= 128
    for y, x in zip(*np.nonzero(solid)):
        c = a[y, x, :3].astype(np.int64)
        best = min(pal, key=lambda p: int(((p.astype(np.int64) - c) ** 2).sum()))
        out[y + 1, x + 1, :3] = best
        out[y + 1, x + 1, 3] = 255
    if outline:
        m = out[..., 3] > 0
        ring = np.zeros_like(m)
        ring[1:] |= m[:-1]; ring[:-1] |= m[1:]; ring[:, 1:] |= m[:, :-1]; ring[:, :-1] |= m[:, 1:]
        ring &= ~m
        H2, W2 = m.shape
        for y, x in zip(*np.nonzero(ring)):
            votes = {}
            for dx, dy, wgt in ((1, 0, 2), (-1, 0, 2), (0, 1, 2), (0, -1, 2), (1, 1, 1), (1, -1, 1), (-1, 1, 1), (-1, -1, 1)):
                ny, nx = y + dy, x + dx
                if 0 <= ny < H2 and 0 <= nx < W2 and m[ny, nx]:
                    k = tuple(int(v) for v in out[ny, nx, :3])
                    votes[k] = votes.get(k, 0) + wgt
            out[y, x, :3] = edge(max(votes, key=votes.get))
            out[y, x, 3] = 255
    _CREST[key] = out
    return out


def crest_colors():
    """The flat fills of the home crest (anti-aliased edge pixels dropped)."""
    big = np.array(Image.open(HERE / 'crests' / f'{HOME_TEAM}_256.png').convert('RGBA'))
    px = big[big[..., 3] == 255][:, :3]
    cols, counts = np.unique(px, axis=0, return_counts=True)
    keep = cols[counts >= 0.01 * len(px)]
    return [c.astype(np.int16) for c in keep]


def put_crest_rimmed(pic, cx, cy, arr, rim=None):
    """A crest array (`crest`, turned however it lies) centred on (cx, cy), in a white border `rim` px wide following its
    outline -- the end-zone crests (`end_zones`, the kick view): edged in its own colours it sinks into an end zone
    painted the same team colour."""
    rim = EZ_CREST_RIM if rim is None else rim
    hh, ww = arr.shape[:2]
    x0, y0 = cx - ww // 2, cy - hh // 2
    solid = arr[..., 3] > 0
    ring = np.pad(solid, rim)
    for _ in range(rim):
        grown = ring.copy()
        grown[1:] |= ring[:-1]; grown[:-1] |= ring[1:]; grown[:, 1:] |= ring[:, :-1]; grown[:, :-1] |= ring[:, 1:]
        ring = grown
    ring &= ~np.pad(solid, rim)
    for y, x in zip(*np.nonzero(ring)):
        pic.px(x0 + x - rim, y0 + y - rim, WHITE)
    for y, x in zip(*np.nonzero(solid)):
        pic.px(x0 + x, y0 + y, arr[y, x, :3].astype(np.int16))


def put_crest(pic, cx, cy, w, h, outline=True):
    arr = crest(w, h, outline)
    hh, ww = arr.shape[:2]
    x0, y0 = cx - ww // 2, cy - hh // 2
    for y, x in zip(*np.nonzero(arr[..., 3] > 0)):
        pic.px(x0 + x, y0 + y, arr[y, x, :3].astype(np.int16))


def itext_width(s, size):
    return _incMask(s, size).shape[1]


def itext(pic, s, x, cy, size, color, shadow=None, shade=False):
    """Team lettering: the site's Inconsolata, hard-edged, centred vertically on cy."""
    m = _incMask(s, size)
    paint_mask(pic, m, x, cy - m.shape[0] // 2, color, shadow, shade, max(1, size // 14))
    return m.shape[1]


def paint_mask(pic, m, x, y0, color, shadow=None, shade=False, d=1):
    """Draw a lettering mask: an optional drop shadow d px down-right, lit top and dark bottom edges."""
    h, w = m.shape
    pts = list(zip(*np.nonzero(m)))
    if shadow is not None:
        for gy, gx in pts:
            pic.px(x + gx + d, y0 + gy + d, shadow)
    for gy, gx in pts:
        c = color
        if shade:
            above = gy > 0 and m[gy - 1, gx]
            below = gy + 1 < h and m[gy + 1, gx]
            c = lit(color, 0.35) if not above else (dk(color, 0.25) if not below else color)
        pic.px(x + gx, y0 + gy, c)


def squash(m, kx=1.0, ky=1.0):
    """Resample a mask onto the field's screen scale (the across-field axis is K of the along)."""
    h, w = m.shape
    im = Image.fromarray((m * 255).astype(np.uint8)).resize((max(1, round(w * kx)), max(1, round(h * ky))), Image.BOX)
    return np.array(im) > 110


def ez_lettering(tier):
    """The end-zone name as painted on the ground, at along-field scale (YD px per yard both ways):
    letters about 5 yards deep, shrunk for long names to stay between the two crests."""
    size = 120 if tier == 1 else 138
    while itext_width(HOME_NAME, size) > 560:
        size -= 2
    return _incMask(HOME_NAME, size)


K = 8 / 17.4            # across-field screen px per along-field px: the film camera's squash
EZ_CREST = 70           # the end-zone crests are 4 yards square on the ground
EZ_CREST_RIM = 2         # px of white round them (`end_zones`)


# ---------------------------------------------------------------- font
FONT = {
    '0': [' ### ', '#   #', '#   #', '#   #', '#   #', '#   #', ' ### '],
    '1': ['  #  ', ' ##  ', '  #  ', '  #  ', '  #  ', '  #  ', ' ### '],
    '2': [' ### ', '#   #', '    #', '   # ', '  #  ', ' #   ', '#####'],
    '3': ['#####', '   # ', '  #  ', '   # ', '    #', '#   #', ' ### '],
    '4': ['   # ', '  ## ', ' # # ', '#  # ', '#####', '   # ', '   # '],
    '5': ['#####', '#    ', '#### ', '    #', '    #', '#   #', ' ### '],
    '6': ['  ## ', ' #   ', '#    ', '#### ', '#   #', '#   #', ' ### '],
    '7': ['#####', '    #', '   # ', '  #  ', ' #   ', ' #   ', ' #   '],
    '8': [' ### ', '#   #', '#   #', ' ### ', '#   #', '#   #', ' ### '],
    '9': [' ### ', '#   #', '#   #', ' ####', '    #', '   # ', ' ##  '],
    'F': ['#####', '#    ', '#    ', '#### ', '#    ', '#    ', '#    '],
    'L': ['#    ', '#    ', '#    ', '#    ', '#    ', '#    ', '#####'],
    'O': [' ### ', '#   #', '#   #', '#   #', '#   #', '#   #', ' ### '],
    'S': [' ####', '#    ', '#    ', ' ### ', '    #', '    #', '#### '],
    'B': ['#### ', '#   #', '#   #', '#### ', '#   #', '#   #', '#### '],
    'A': [' ### ', '#   #', '#   #', '#####', '#   #', '#   #', '#   #'],
    ' ': ['     '] * 7,
    '*': ['     ', '  #  ', ' ### ', '#####', ' ### ', '  #  ', '     '],
}


def glyph(ch, scale=1, bold=False):
    rows = FONT[ch]
    m = np.array([[c == '#' for c in r] for r in rows], dtype=bool)
    if bold:
        m = np.pad(m, ((0, 0), (0, 1)))
        m[:, 1:] |= m[:, :-1].copy()
    return np.kron(m, np.ones((scale, scale), dtype=bool))


def text(pic, s, x, y, color, scale=1, shadow=None, gap=1):
    cx = x
    for ch in s:
        g = glyph(ch, scale)
        for gy, gx in zip(*np.nonzero(g)):
            if shadow is not None:
                pic.px(cx + gx + 1, y + gy + 1, shadow)
        for gy, gx in zip(*np.nonzero(g)):
            pic.px(cx + gx, y + gy, color)
        cx += g.shape[1] + gap * scale
    return cx


def text_width(s, scale=1, gap=1):
    return len(s) * 5 * scale + (len(s) - 1) * gap * scale


# ---------------------------------------------------------------- turf
TURF = {
    0: ['3a6426', '467530', '52833a', '609245'],
    1: ['376d2c', '417c33', '4b8a3a', '589844'],
    2: (['357530', '3d8337', '45903d'], ['3a7d34', '438b3b', '4b9842']),
    3: (['2e772f', '358336', '3d8f3d'], ['3f9340', '479f47', '50ab4f']),
    4: (['338a36', '3a963c', '42a143'], ['3f9a40', '48a748', '52b251']),
    5: (['1d7a42', '23874a', '2a9351'], ['22874a', '299352', '30a05a']),
}
DIRT = ['5e4127', '7a5634', '96703f', 'b08a55']


TUFTS = [
    [(0, 0, 'd'), (2, 0, 'd'), (1, 1, 'd')],
    [(0, 0, 'd'), (2, 0, 'd'), (1, 1, 'd'), (1, 0, 'l')],
    [(0, 0, 'l'), (0, 1, 'd')],
    [(0, 0, 'l'), (0, 1, 'd'), (2, 1, 'l'), (2, 2, 'd')],
    [(1, 0, 'l'), (0, 1, 'd'), (1, 1, 'd'), (2, 1, 'd')],
]
WORN = ['5f7a33', '72893b', '84994a']


# ---------------------------------------------------------------- one worn field, in yards
# Wear lives in field coordinates so the game view and the kick views agree: along = yards
# from the left goal line (-10 and 110 are the end lines), across = yards from the far
# sideline (0) to the near one (53.33).
WG = 8                       # grid samples per yard
WA0, WA1, WX = -12, 112, 53.33
WEAR_LIMS = {0: (0.22, 0.78), 1: (0.32, 0.84)}   # worn grass from, bare dirt from
_FW = {}


def field_wear(tier):
    """(p, chalk) grids for a low tier: p drives worn grass and dirt holes, chalk fades paint."""
    if tier in _FW:
        return _FW[tier]
    rng = np.random.default_rng(4242 + tier)
    nw, nh = (WA1 - WA0) * WG, int(WX * WG) + 2
    n = value_noise(nw, nh, 8, rng) * 0.6 + value_noise(nw, nh, 3, rng) * 0.4
    A = (WA0 + np.arange(nw) / WG)[None, :]
    X = (np.arange(nh) / WG)[:, None]
    inside = ((A >= -10) & (A <= 110)).astype(float)
    lat = np.exp(-((X - WX / 2) / 11.0) ** 2)                   # between the hashes
    lng = np.exp(-((A - 50) / 30.0) ** 2) * inside               # most at midfield, tapering off
    p = lat * lng * (0.9 if tier == 0 else 0.8) + (n - 0.5) * 0.6
    p = p + 0.10 * np.exp(-((X - 0.75) / 1.25) ** 2) * inside    # sideline traffic by the bench
    if tier == 0:   # the goalies' patches: holes in each goal mouth, trailing out toward the spot
        holes = value_noise(nw, nh, 3, rng)
        for end, sgn in ((-10, 1), (110, -1)):
            d = (A - end) * sgn
            bump = (np.exp(-((X - WX / 2) / 3.0) ** 2 - ((d - 1.75) / 2.5) ** 2)
                    + 0.5 * np.exp(-((X - WX / 2) / 1.4) ** 2 - ((d - 6.25) / 4.5) ** 2)) * (d > -0.5)
            p = p + bump * (0.5 + (holes - 0.3) * 1.0)
    chalk = n * 0.7 + lat * lng * 0.35
    _FW[tier] = (p, chalk)
    return _FW[tier]


def sample_wear(grid, along, across):
    """Bilinear lookup of a wear grid at yard positions (broadcastable arrays)."""
    gx = np.clip((along - WA0) * WG, 0, grid.shape[1] - 1.001)
    gy = np.clip(across * WG, 0, grid.shape[0] - 1.001)
    gx, gy = np.broadcast_arrays(gx, gy)
    x0, y0 = gx.astype(int), gy.astype(int)
    fx, fy = gx - x0, gy - y0
    return (grid[y0, x0] * (1 - fx) * (1 - fy) + grid[y0, x0 + 1] * fx * (1 - fy)
            + grid[y0 + 1, x0] * (1 - fx) * fy + grid[y0 + 1, x0 + 1] * fx * fy)


def turf_low(tier, rng, w, h, xs, ys, patches):
    """Flat two-tone grass, blended with an ordered dither, textured with stamped tufts."""
    ramp = np.array([C(c) for c in TURF[tier]])
    bay = BAYER4[(ys % 4)[:, None], (xs % 4)[None, :]]
    # fine random grain, its density drifting gently: no hard-edged patches
    t = 0.10 + value_noise(w, h, 40, rng) * 0.22
    if tier == 1:
        odd = ((np.floor((xs - X0) / 87).astype(int)) % 2)[None, :]
        t = t + odd * 0.12
    img = np.where((rng.random((h, w)) < t)[..., None], ramp[2], ramp[1])
    worn = np.zeros((h, w), bool)
    dirt = np.zeros((h, w), bool)
    if patches:
        if h == FH:  # the field itself
            p = sample_wear(field_wear(tier)[0], ((xs - GL) / YD)[None, :], (ys / 8.0)[:, None])
        else:        # bench area: trampled all along
            n = value_noise(w, h, 9, rng) * 0.6 + value_noise(w, h, 4, rng) * 0.4
            p = 0.55 + (n - 0.5) * 0.6
        worn_lim, dirt_lim = WEAR_LIMS[tier]
        grain = rng.random((h, w))
        wr = np.array([C(c) for c in WORN])
        tw = np.clip((p - worn_lim) / 0.35, 0, 1)
        worn = grain < tw
        img = np.where(worn[..., None], np.where((grain < tw * 0.5)[..., None], wr[2], wr[1]), img)
        dirt = p > dirt_lim
        dr = np.array([C(c) for c in DIRT])
        img[dirt] = dr[2]
        up = np.zeros_like(dirt)
        up[1:] = dirt[:-1]
        down = np.zeros_like(dirt)
        down[:-1] = dirt[1:]
        img[dirt & ~up] = dr[0]                 # shadowed top lip inside the hole
        img[dirt & up & ~np.roll(up, 1, 0)] = dr[1]
        img[dirt & ~down] = dr[3]               # lit bottom edge
        img[~dirt & down] = wr[0]               # grass overhang above the dirt
        for _ in range(int(dirt.sum() * 0.012)):  # pebbles
            yy, xx = int(rng.integers(0, h - 1)), int(rng.integers(0, w - 1))
            if dirt[yy, xx] and dirt[yy + 1, xx + 1]:
                img[yy, xx] = dr[3]
                img[yy + 1, xx] = dr[0]
                img[yy, xx + 1] = dr[1]
    for gy in range(0, h, 6):
        for gx in range(0, w, 7):
            if rng.random() > (0.6 if tier == 0 else 0.5):
                continue
            tuft = TUFTS[rng.integers(len(TUFTS))]
            ox, oy = gx + int(rng.integers(0, 5)), gy + int(rng.integers(0, 4))
            for dx, dy, kind in tuft:
                x, y = ox + dx, oy + dy
                if not (0 <= x < w and 0 <= y < h):
                    continue
                if dirt[y, x]:
                    if patches and p[y, x] < dirt_lim + 0.12 and kind == 'd':
                        img[y, x] = C(WORN[0])
                    continue
                if worn[y, x]:
                    img[y, x] = C(WORN[0]) if kind == 'd' else C(WORN[2])
                else:
                    img[y, x] = ramp[0] if kind == 'd' else ramp[3]
    return img


def turf(tier, rng, w=W, h=FH, xoff=0, patches=True):
    xs = np.arange(w) + xoff
    ys = np.arange(h)
    fine = rng.random((h, w))
    img = np.zeros((h, w, 3), np.int16)
    if tier in (0, 1):
        return turf_low(tier, rng, w, h, xs, ys, patches)
    else:
        ra, rb = TURF[tier]
        ra = np.array([C(c) for c in ra])
        rb = np.array([C(c) for c in rb])
        bx = (np.floor((xs - X0) / 87).astype(int)) % 2
        band = np.broadcast_to(bx[None, :], (h, w))
        idx = np.full((h, w), 1)
        noise = {2: 0.10, 3: 0.07, 4: 0.04, 5: 0.03}[tier]
        idx[fine < noise] = 0
        idx[fine > 1 - noise] = 2
        img = np.where(band[..., None] == 1, rb[idx], ra[idx])
        if tier == 5:   # rubber crumb in the synthetic carpet
            crumb = rng.random((h, w)) < 0.02
            img[crumb] = C('1b4d2e')
    # grass blades: a lit pixel over a dark one
    blades = {0: 0.05, 1: 0.05, 2: 0.03, 3: 0.022, 4: 0.008, 5: 0.006}[tier]
    by, bx_ = np.nonzero(rng.random((h - 1, w)) < blades)
    for y, x in zip(by, bx_):
        c = img[y, x]
        if c[1] > c[0] + 20:  # grass only, not dirt
            img[y, x] = lit(c, 0.18)
            img[y + 1, x] = dk(c, 0.18)
    return img


# ---------------------------------------------------------------- lines
LINE = {
    0: ('dcd6bc', 'bdb79d', 'e8e3cc'),
    1: ('e6e8de', 'c9ccc0', 'f0f2ea'),
    2: ('eef2f0', 'cfd6d2', 'ffffff'),
    3: ('f4f7f5', 'd3dad6', 'ffffff'),
    4: ('f8faf9', 'd8dfdb', 'ffffff'),
    5: ('ffffff', 'dbe2de', 'ffffff'),
}


WEAR = None
INFIELD = None
CLAY = ['6e3b22', '8a4a2c', '9e5a38', 'b56f48']
SOCCER = ('e3cf6a', 'c4b052', 'efdf8f')


def baseball(pic, rng):
    """A little-league diamond in the corner of the multi-use field.

    The first-base line runs along the near sideline and the third-base line straight up
    the field, so the foul lines meet square at home plate on screen as well as on the ground."""
    global INFIELD
    hx, hy = int(round(yx(17.41))), FY + FH - 30
    mu = 10.8             # mound, yards along each foul line (46 ft from home)
    INFIELD = np.zeros((H, W), bool)
    for y in range(FY, FY + FH):
        for x in range(max(0, hx - 80), min(W, hx + 540)):
            u, v = (x - hx) / YD, (hy - y) / 8
            home = math.hypot(u, v * 1.15) <= 3.2
            if not home and (u < -1.2 or v < -1.2):
                continue
            dirt = home or math.hypot(u - mu, v - mu) <= 15
            grass = 1.6 < u < 18.4 and 1.6 < v < 18.4 and math.hypot(u - mu, v - mu) > 3.0
            INFIELD[y, x] = dirt and not grass
    cl = [C(c) for c in CLAY]
    for y, x in zip(*np.nonzero(INFIELD)):
        c = cl[2]
        if BAYER4[y % 4, x % 4] < 0.12 or rng.random() < 0.03:
            c = cl[3]
        elif rng.random() < 0.03:
            c = cl[1]
        if not INFIELD[y - 1, x]:
            c = cl[0]
        elif y + 1 < H and not INFIELD[y + 1, x]:
            c = cl[3]
        pic.px(x, y, c)
    for y in range(FY, FY + FH):  # grass lip over the clay
        for x in range(max(0, hx - 80), min(W, hx + 540)):
            if not INFIELD[y, x] and y + 1 < H and INFIELD[y + 1, x]:
                pic.px(x, y, C(WORN[0]))
            elif not INFIELD[y, x] and INFIELD[y - 1, x]:
                pic.px(x, y, C(WORN[1]))
    mx, my = hx + mu * YD, hy - mu * 8
    for y in range(int(my) - 6, int(my) + 7):
        for x in range(int(mx) - 14, int(mx) + 15):
            d = ((x - mx) / 13.5) ** 2 + ((y - my) / 6.2) ** 2
            if d <= 1:
                c = cl[3] if y < my else cl[2]
                if d > 0.75 and y > my:
                    c = cl[1]
                pic.px(x, y, c)
    pic.rect(int(mx) - 2, int(my) - 1, 5, 1, C('f8fafc'))
    pic.rect(hx - 1, hy - 1, 3, 2, C('f8fafc'))   # home plate
    pic.px(hx, hy + 1, C('f8fafc'))


def soccer(pic, rng):
    """Soccer markings in yellow: halfway line beside the 50 and the center circle."""
    main, shade, hi = (C(c) for c in SOCCER)
    def dab(x, y):
        x, y = int(x), int(y)
        if 0 <= x < W and FY + 4 <= y < FY + FH - 4 and WEAR[y, x] < 0.66:
            c = main if BAYER4[y % 4, x % 4] < 0.8 else shade
            if WEAR[y, x] > 0.52:
                c = mix(c, pic.get(x, y), 0.5)
            pic.px(x, y, c)
    cx, cy = yx(50), FY + FH / 2
    for y in range(FY + 4, FY + FH - 4):
        dab(cx + 3, y)
    rx, ry = 10 * YD, 10 * 8
    for i in range(1400):
        a = i / 1400 * 2 * math.pi
        dab(cx + rx * math.cos(a), cy + ry * math.sin(a))
    pic.rect(int(cx) + 2, int(cy) - 1, 3, 2, main)
    mid = FY + WX / 2 * 8
    for end, sgn in ((-10, 1), (110, -1)):
        for depth, half in ((18, 10.35), (6, 4.6)):          # penalty box, goal box (yards)
            xe, xi = yx(end), yx(end + sgn * depth)
            for y in range(int(mid - half * 8), int(mid + half * 8) + 1):
                dab(xi, y)
            for x in range(int(min(xe, xi)), int(max(xe, xi)) + 1):
                dab(x, mid - half * 8)
                dab(x, mid + half * 8)
        for i in range(600):                                  # the arc beyond the box
            a = i / 600 * 2 * math.pi
            d, c = 12 + 4.8 * math.cos(a), 4.0 * math.sin(a)
            if d > 18:
                dab(yx(end + sgn * d), mid + c * 8)
        sx = yx(end + sgn * 12)
        pic.rect(int(sx) - 1, int(mid) - 1, 3, 2, main)


def paint(pic, x, y, tier, rng, edge='mid'):
    main, shade, hi = (C(c) for c in LINE[tier])
    if tier in (0, 1):
        if not (0 <= x < W and 0 <= y < H):
            return
        wv = WEAR[int(y), int(x)] + (0.2 if INFIELD is not None and INFIELD[int(y), int(x)] else 0)
        gap, fade = (0.70, 0.56) if tier == 0 else (0.84, 0.70)
        if wv > gap:
            return
        c = shade if edge == 'lo' else main
        if wv > fade:
            if BAYER4[int(y) % 4, int(x) % 4] < (wv - fade) / (gap - fade):
                return
            c = mix(c, pic.get(x, y), 0.45)
        pic.px(x, y, c)
    else:
        pic.px(x, y, hi if edge == 'hi' and tier >= 3 else (shade if edge == 'lo' else main))


def lines(pic, tier, rng):
    xa, xb = int(round(yx(-10))), int(round(yx(110)))
    for yd in [-10] + list(range(0, 101, 5)) + [110]:
        x = int(round(yx(yd)))
        if not -3 < x < W + 3:
            continue
        for y in range(FY, FY + FH):
            paint(pic, x, y, tier, rng, 'hi')
            paint(pic, x + 1, y, tier, rng, 'mid')
            if tier >= 2:
                pic.px(x + 2, y, dk(pic.get(x + 2, y), 0.22))
    # (the sidelines themselves: `sideline_bands`, after the ground outside the field)
    # yard ticks
    rows = [(FY + 5, 3), (FY + 186, 4), (FY + 237, 4), (FY + FH - 8, 3)]
    if tier == 0:
        rows = [rows[0], rows[3]]
    for j in range(1, 100):
        if j % 5 == 0:
            continue
        x = int(round(yx(j)))
        if not 0 <= x < W:
            continue
        for (y, n) in rows:
            if tier == 0 and rng.random() < 0.3:
                continue
            for i in range(n):
                paint(pic, x, y + i, tier, rng)


def numbers(pic, tier, rng):
    main, shade, hi = (C(c) for c in LINE[tier])
    for yd in range(10, 100, 10):
        x = int(round(yx(yd)))
        if not -40 < x < W + 40:
            continue
        s = str(min(yd, 100 - yd))
        for flip, yc in ((False, FY + FH - 96), (True, FY + 96)):
            gl = [glyph(s[0], 2, True), glyph(s[1], 2, True)]
            if flip:
                gl = [np.rot90(gl[1], 2), np.rot90(gl[0], 2)]
            gh, gw = gl[0].shape
            spots = [(x - 3 - gw, gl[0]), (x + 5, gl[1])]
            if tier == 1:  # stencil bridges
                for i in range(2):
                    g = spots[i][1].copy()
                    g[gh // 2 - 1, :] = False
                    spots[i] = (spots[i][0], g)
            for gx0, g in spots:
                gy0 = yc - gh // 2
                pts = list(zip(*np.nonzero(g)))
                rowoff = {r: 0 for r in range(gh)}
                if tier >= 2:
                    for gy, gx in pts:
                        X, Y = gx0 + gx + rowoff[gy] + 1, gy0 + gy + 1
                        pic.px(X, Y, dk(pic.get(X, Y), 0.3))
                if tier == 5:
                    for gy, gx in pts:
                        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                            X, Y = gx0 + gx + dx, gy0 + gy + dy
                            pic.px(X, Y, PRIM)
                for gy, gx in pts:
                    X, Y = gx0 + gx + rowoff[gy], gy0 + gy
                    below = gy + 1 < gh and g[gy + 1, gx]
                    above = gy > 0 and g[gy - 1, gx]
                    edge = 'lo' if not below else ('hi' if not above else 'mid')
                    paint(pic, X, Y, tier, rng, edge)
            # direction arrow toward the nearer goal
            if yd != 50 and tier >= 1:
                left = yd < 50
                ax = spots[0][0] - 6 if left else spots[1][0] + gw + 5
                for i in range(4):
                    for j in range(-i, i + 1):
                        px = ax - (3 - i) if left else ax + (3 - i)
                        if tier == 5:
                            pass
                        paint(pic, px, yc + j, tier, rng)


def stadium_light(pic, tier):
    """What a big stadium does to its field: the stands throw a shadow across it, and at the
    showpiece the light towers pool on the turf. Dithered, like everything else."""
    if tier < 4:
        return
    depth = 70 if tier == 4 else 90
    for y in range(FY, FY + depth):
        t = 1 - (y - FY) / depth
        for x in range(W):
            if BAYER4[y % 4, x % 4] < t * 1.1:
                pic.px(x, y, dk(pic.get(x, y), 0.2))
    if tier == 5:
        # daylight through a glass roof: broad diagonal shafts between the panels
        for y in range(FY, FY + FH):
            for x in range(W):
                d = (x * 0.55 + y) % 150
                c = pic.get(x, y)
                if d < 64 or (d < 70 and BAYER4[y % 4, x % 4] < (70 - d) / 6):
                    c = lit(c, 0.11)
                pic.px(x, y, c)


def end_zones(pic, tier, rng):
    """Painted end zones with the name reading up the field (level 2 up), a stenciled name
    at level 1, plain grass at level 0. The kick views show the same thing head on."""
    if tier == 0:
        return
    mid = FY + int(WX / 2 * 8)
    for end, sgn in ((-10, 1), (100, 1)):
        x0, x1 = int(round(yx(end))), int(round(yx(end + 10)))
        if x1 < 0 or x0 >= W:
            continue
        if tier >= 2:
            for y in range(FY, FY + FH):
                for x in range(max(0, x0 + 2), min(W, x1)):
                    pic.px(x, y, PRIM if BAYER4[y % 4, x % 4] < 0.88 else lit(PRIM, 0.08))
        a = np.rot90(squash(ez_lettering(tier), kx=K), 1 if end < 50 else -1)   # reads up the field from each sideline
        ah, aw = a.shape
        sx = (x0 + x1) // 2 - aw // 2
        sy = mid - ah // 2
        if tier >= 2:
            paint_mask(pic, a, sx, sy, SEC, shadow=dk(PRIM, 0.45), shade=True, d=2)
        else:
            for y, x in zip(*np.nonzero(a)):
                paint(pic, sx + x, sy + y, tier, rng)
        if tier >= 2:      # the crests lie the same way as the name, tops toward the end line
            arr = np.rot90(crest(round(EZ_CREST * K), EZ_CREST), 1 if end < 50 else -1)
            hh, ww = arr.shape[:2]
            # ⚠️ A WHITE BORDER, AS THE MIDFIELD CREST HAS (owner, 2026-10-24: *"what if we do the same thing that we do with
            # the midfield crest and give it a white border?"*): edged in its own colours (`edge`) the crest sank into an end
            # zone painted the same team colour, where the old black ring had held it apart
            for cy in (FY + 62, FY + FH - 62):
                put_crest_rimmed(pic, (x0 + x1) // 2 - ww // 2 + ww // 2, cy, arr)


def goal_posts(pic, tier):
    """The posts from the side: height rises up the screen and leans out of the field a little
    so the crossbar (which runs across the field) and the uprights stay apart. Level 0 has the
    combination goal, an H straight off the ground with a soccer bar and a net cage behind it;
    from level 1 up, a gooseneck rises from a padded base behind the end line and bends
    forward into the middle of the crossbar."""
    mid = FY + WX / 2 * 8
    up = 2.4                      # screen px per foot of height
    half = 9.25 / 3 * 8           # half the upright spread (18.5 ft), in screen px across
    if tier == 0:
        cols = [C('f1f5f9'), C('cbd5e1'), C('94a3b8')]
    elif tier == 1:
        cols = [C('ffffff'), C('e5e7eb'), C('aab3bd')]
    else:
        cols = [C('fef08a'), C('facc15'), C('ca8a04')]
    far = [dk(c, 0.3) for c in cols]

    def seg(xa, ya, xb_, yb, w, ramp, outline=True):
        n = int(max(abs(xb_ - xa), abs(yb - ya))) + 1
        for i in range(n + 1):
            x, y = xa + (xb_ - xa) * i / n, ya + (yb - ya) * i / n
            if outline:
                for k in range(-1, w + 1):
                    pic.px(int(x) + k, int(y), edge(ramp[1]))
            for k in range(w):
                pic.px(int(x) + k, int(y), ramp[0] if k == 0 else ramp[2] if k == w - 1 else ramp[1])

    def curve(pts, w, ramp):
        (ax, ay), (bx, by), (cx_, cy_), (dx, dy) = pts
        last = None
        for i in range(25):
            t = i / 24
            m = 1 - t
            p = (m ** 3 * ax + 3 * m * m * t * bx + 3 * m * t * t * cx_ + t ** 3 * dx,
                 m ** 3 * ay + 3 * m * m * t * by + 3 * m * t * t * cy_ + t ** 3 * dy)
            if last:
                seg(*last, *p, w, ramp)
            last = p

    for end in (-10, 110):
        out = -1 if end < 0 else 1           # outward, away from the field
        lean = 0.7 * out                     # the posts lean out of the field so the H reads

        def at(x, across_px, ft, lean=lean):   # a point on the post: base x, offset across, height
            return x + ft * lean, mid + across_px - ft * up

        xb = yx(end) + (0 if end < 0 else 2)
        if not -80 < xb < W + 80:
            continue
        if tier == 0:
            net = C('e2e8f0')
            xr = xb + out * 2.5 * YD         # the cage's back bar, on the ground
            xt = xb + out * 1.0 * YD         # where the flat roof ends and the back slopes down

            def cage(k, f):                  # a point on the roof-then-back profile, 0..1
                if f < 0.4:
                    return at(xb + (xt - xb) * f / 0.4, k, 8)
                g_ = (f - 0.4) / 0.6
                x1, y1 = at(xt, k, 8)
                return x1 + (xr - x1) * g_, y1 + (mid + k - y1) * g_
            for k in range(int(-half), int(half) + 1, 3):     # strands front to back
                for i in range(0, 61):
                    x, y = cage(k, i / 60)
                    pic.px(int(x), int(y), mix(pic.get(int(x), int(y)), net, 0.5))
            for i in range(0, 61, 4):                           # strands across
                for k in range(int(-half), int(half) + 1):
                    x, y = cage(k, i / 60)
                    pic.px(int(x), int(y), mix(pic.get(int(x), int(y)), net, 0.4))
            for ft10 in range(0, 81):                           # the front face
                for k in range(int(-half), int(half) + 1):
                    if k % 3 and ft10 % 10:
                        continue
                    x, y = at(xb, k, ft10 / 10)
                    pic.px(int(x) + 1, int(y), mix(pic.get(int(x) + 1, int(y)), net, 0.55))
            frame = [C('e5e7eb'), C('cbd5e1'), C('94a3b8')]
            for s in (-half, half):                             # roof bar, back stay, ground bar
                seg(*at(xb, s, 8), *at(xt, s, 8), 1, frame, outline=False)
                seg(*at(xt, s, 8), xr, mid + s, 1, frame, outline=False)
                seg(xb, mid + s, xr, mid + s, 1, frame, outline=False)
            seg(*at(xt, -half, 8), *at(xt, half, 8), 1, frame, outline=False)
            seg(xr, mid - half, xr, mid + half, 1, frame, outline=False)
            seg(*at(xb, -half, 0), *at(xb, -half, 30), 3, far)        # far post, in shade
            seg(*at(xb, half, 0), *at(xb, half, 30), 3, cols)
            seg(*at(xb, -half, 8), *at(xb, half, 8), 2, cols)
            seg(*at(xb, -half, 10), *at(xb, half, 10), 3, cols)
            continue
        if tier >= 2:
            # ⚠️ THE NET (owner, 2026-11-23: nets behind the posts in the real stadiums, not the two park levels): on two
            # poles a yard behind the uprights, 30 ft wide (`NET` in film_views.html: 12 to 60 ft up, a third above the
            # uprights' tops). This art draws its uprights to 30 ft rather than 45, so the net keeps that proportion to
            # them -- 8 to 40 ft -- rather than the feet, or it stood twice their height
            xn, nh = xb + out * 1.0 * YD, 5 * 8
            net = C('e2e8f0')
            for ft in range(8, 41):                                     # strands along, every foot or so of height
                for k in range(-nh, nh + 1):
                    if k % 3 and ft % 2:
                        continue
                    x, y = at(xn, k, ft)
                    pic.px(int(x), int(y), mix(pic.get(int(x), int(y)), net, 0.35 if ft % 2 else 0.25))
            pole = [C('94a3b8'), C('64748b'), C('475569')]
            seg(*at(xn, -nh, 0), *at(xn, -nh, 42), 2, [dk(c, 0.3) for c in pole], outline=False)
            seg(*at(xn, nh, 0), *at(xn, nh, 42), 2, pole, outline=False)
            seg(*at(xn, -nh, 40), *at(xn, nh, 40), 1, [C('f1f5f9')] * 3, outline=False)
        xo = xb + out * 0.75 * YD            # the base, just behind the end line
        p0, p1 = (xo, mid), at(xo, 0, 7)
        top = at(xb, 0, 10)
        seg(*p0, *p1, 4, cols)
        corner = at(xo, 0, 10)               # one elbow, turning forward at crossbar height
        curve([p1, (p1[0] + (corner[0] - p1[0]) * 0.8, p1[1] + (corner[1] - p1[1]) * 0.8),
               (corner[0] + (top[0] - corner[0]) * 0.2, corner[1]), top], 4, cols)
        pad = ([lit(PRIM, 0.3), PRIM, dk(PRIM, 0.35)] if tier >= 2
               else [C('64748b'), C('475569'), C('334155')])
        seg(*p0, *at(xo, 0, 6), 7, pad)      # the padding wrapped round the base
        pic.shade(int(xo) - 4, int(mid) + 1, 14, 2, 0.3, dither=True)
        seg(*at(xb, -half, 10), *at(xb, -half, 30), 3, far)
        seg(*at(xb, -half, 10), *at(xb, half, 10), 3, cols)
        seg(*at(xb, half, 10), *at(xb, half, 30), 3, cols)


def midfield_logo(pic, tier):
    """The home team's crest at midfield: a team-colored disc and ring with its abbreviation."""
    if tier < 3:
        return
    cx, cy = int(round(yx(50))), FY + 213
    rx, ry = {3: (26, 12), 4: (32, 15), 5: (38, 18)}[tier]
    if tier == 5:   # a painted drop shadow under the crest
        for y in range(cy - ry + 3, cy + ry + 5):
            for x in range(cx - rx + 3, cx + rx + 5):
                if ((x - cx - 3) / rx) ** 2 + ((y - cy - 3) / ry) ** 2 <= 1:
                    pic.px(x, y, dk(pic.get(x, y), 0.3))
    for y in range(cy - ry - 3, cy + ry + 4):
        for x in range(cx - rx - 3, cx + rx + 4):
            d = ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2
            if d > 1.0 + (0.32 if tier >= 4 else 0.16):
                continue
            if d > 1.16:
                pic.px(x, y, WHITE)
            elif d > 1.0:
                pic.px(x, y, edge(PRIM) if tier == 3 else SEC)
    put_crest(pic, cx, cy, 2 * rx, 2 * ry)


# ---------------------------------------------------------------- sideline strips
def sideline_bands(pic, tier, rng):
    """The two sidelines: four rows of paint from the engine's sideline outward (`SIDE_TOP`, `SIDE_BOT`)."""
    xa, xb = int(round(yx(-10))), int(round(yx(110)))
    x0, x1 = max(0, xa), min(W, xb + 2)
    for top, ys in ((True, range(SIDE_TOP, SIDE_TOP + 4)), (False, range(SIDE_BOT, SIDE_BOT + 4))):
        for x in range(x0, x1):
            for i, y in enumerate(ys):
                paint(pic, x, y, tier, rng, 'hi' if i == 0 else ('lo' if i == 3 else 'mid'))
        if tier >= 2 and top:
            for x in range(x0, x1):
                pic.px(x, SIDE_TOP + 4, dk(pic.get(x, SIDE_TOP + 4), 0.2))


def sideline(pic, tier, rng):
    for (y0, h) in ((STANDS_H, FY - STANDS_H), (FY + FH, H - FY - FH)):
        if tier <= 2:
            t = turf(min(tier, 1), rng, W, h, patches=tier < 2)
            t = np.array([[dk(c, 0.18 if tier == 2 else 0.1) for c in row] for row in t])
            pic.a[y0:y0 + h] = t
        elif tier == 3:
            base = dk(PRIM, 0.45)
            for y in range(y0, y0 + h):
                for x in range(W):
                    pic.px(x, y, base if BAYER4[y % 4, x % 4] < 0.85 else lit(base, 0.08))
        elif tier == 4:   # plain slate, one team-colored stripe along the field
            for y in range(y0, y0 + h):
                for x in range(W):
                    pic.px(x, y, C('343c47') if BAYER4[y % 4, x % 4] < 0.85 else C('3d4652'))
            edge = y0 + h - 2 if y0 < FY else y0 + 1
            pic.rect(0, edge, W, 1, PRIM)
        else:
            # a modern dark surround: charcoal and a team-colored edge stripe
            for y in range(y0, y0 + h):
                for x in range(W):
                    pic.px(x, y, C('1f2630') if BAYER4[y % 4, x % 4] < 0.8 else C('29313d'))
            edge = y0 + h - 1 if y0 < FY else y0
            inner = -1 if y0 < FY else 1
            pic.rect(0, edge, W, 1, WHITE)
            pic.rect(0, edge + inner, W, 2 * (1 if inner > 0 else 1), PRIM)
            pic.rect(0, edge + inner * 3, W, 1, SEC)
        if tier == 3 and h >= 12:
            for x in range(0, W, 10):
                pic.rect(x, y0 + h // 2, 6, 1, lit(C('f8fafc'), 0))


# ---------------------------------------------------------------- crowd
HAIR = [C(c) for c in ('1c1917', '3b2314', '6b4423', 'd6b370', '9ca3af', '7c2d12')]
SKINS = [C(c) for c in ('5c3a21', '8d5524', 'c68642', 'e0ac69', 'f1c27d')]


def shirt_pick(rng):
    """A fan's shirt and whose fan that makes him: 'home' in the home colours, 'away' in the visitors', None in white or grey."""
    r = rng.random()
    if r < 0.5:
        return PRIM, 'home'
    if r < 0.68:
        return SEC, 'home'
    if r < 0.8:
        return C('f1f5f9'), None
    if r < 0.9:
        return C('64748b'), None
    return APRIM, 'away'


def shirt_color(rng):
    return shirt_pick(rng)[0]


def fan(pic, x, y, rng, cheer_p=0.08, dim=0.0):
    skin = SKINS[rng.integers(len(SKINS))]
    shirt, side = shirt_pick(rng)
    if dim:
        skin, shirt = dk(skin, dim), dk(shirt, dim)
    r = rng.random()
    top = PRIM if r < 0.18 else (skin if r < 0.26 else HAIR[rng.integers(len(HAIR))])
    if dim:
        top = dk(top, dim)
    cheer = rng.random() < cheer_p
    if ANIM is not None:
        h = (x * 7919 + y * 104729) % 97
        if ANIM['mode'] == 'cheer':
            # ⚠️ ONLY THAT CLUB'S FANS (owner, 2026-12-02: *"theres a smattering of fans with the away team colors, so they
            # shouldnt cheer when the home fans do"*): with a side ('home' / 'away'), a fan cheers only in its colours;
            # white and grey shirts stay in their seats either way
            want = ANIM.get('side')
            cheer = h % 10 < 9 and side == want if want else h % 10 < 7
            if cheer and (ANIM['t'] + h) % 2:
                y -= 1
        else:
            cheer = False
            if (ANIM['t'] // 2 + h) % 4 == 0:
                y += 1
    if cheer:
        for yy in (y - 1, y):
            pic.px(x, yy, skin)
            pic.px(x + 3, yy, skin)
        pic.px(x, y + 1, shirt)
        pic.px(x + 3, y + 1, shirt)
    pic.px(x + 1, y, top)
    pic.px(x + 2, y, lit(top, 0.25) if r < 0.18 else top)
    pic.px(x + 1, y + 1, skin)
    pic.px(x + 2, y + 1, dk(skin, 0.28))
    for yy in range(y + 2, y + 6):
        for xx in range(x, x + 4):
            c = shirt
            if xx == x + 3 or yy == y + 5:
                c = dk(shirt, 0.3)
            elif yy == y + 2 and xx in (x + 1, x + 2):
                c = lit(shirt, 0.2)
            pic.px(xx, yy, c)


def terrace(pic, x0, x1, ytop, rows, rng, fill, ramp=('a3acb7', '8b95a1', '6b7480', '4a525c'),
            seat=None, pitch=7, dim=0.0):
    ramp = [C(c) for c in ramp]
    if dim:
        ramp = [dk(c, dim) for c in ramp]
    for r in range(rows):
        ry = ytop + r * pitch
        pic.rect(x0, ry, x1 - x0, 1, ramp[0])
        pic.rect(x0, ry + 1, x1 - x0, pitch - 3, ramp[1])
        pic.rect(x0, ry + pitch - 2, x1 - x0, 1, ramp[2])
        pic.rect(x0, ry + pitch - 1, x1 - x0, 1, ramp[3])
    for r in range(rows):
        ry = ytop + r * pitch
        off = 2 if r % 2 else 0
        for sx in range(x0 + off, x1 - 4, 5):
            if seat is not None:
                sc = dk(seat, dim) if dim else seat
                pic.rect(sx, ry + 1, 4, 3, sc)
                pic.rect(sx, ry + 1, 4, 1, lit(sc, 0.25))
                pic.rect(sx + 3, ry + 2, 1, 2, dk(sc, 0.3))
            if rng.random() < fill:
                fan(pic, sx, ry - 2, rng, dim=dim)


def bleachers(pic, x0, x1, ytop, rows, rng, fill):
    for r in range(rows):
        ry = ytop + r * 6
        pic.rect(x0, ry, x1 - x0, 4, C('262c33'))
        pic.rect(x0, ry + 4, x1 - x0, 1, C('e5e7eb'))
        pic.rect(x0, ry + 5, x1 - x0, 1, C('9aa3ad'))
    for x in range(x0, x1, 40):
        pic.rect(x, ytop, 2, rows * 6, C('4b5563'))
        pic.rect(x, ytop, 1, rows * 6, C('6b7280'))
    for r in range(rows):
        ry = ytop + r * 6
        for ex in (x0 - 1, x1):
            pic.rect(ex, ry, 1, 4, edge(C('262c33')))
            pic.px(ex, ry + 4, edge(C('e5e7eb')))
            pic.px(ex, ry + 5, edge(C('9aa3ad')))
    for r in range(rows):
        ry = ytop + r * 6
        for sx in range(x0 + (2 if r % 2 else 0), x1 - 4, 5):
            if rng.random() < fill:
                fan(pic, sx, ry - 1, rng)


def aisle(pic, x, y0, y1, pitch=7, w=7, dim=0.0):
    """A stair aisle down through a seating deck: concrete treads, two to a row of seats, with
    painted nosings and a handrail down the middle."""
    ramp = [C(c) for c in ('c9ced6', 'a3acb7', '7b8592', '4a525c')]
    nose = C('fde047')
    if dim:
        ramp, nose = [dk(c, dim) for c in ramp], dk(nose, dim)
    half = pitch / 2
    for y in range(y0, y1):
        k = (y - y0) % half
        c = ramp[0] if k < 1 else (ramp[1] if k < half - 1 else ramp[2])
        pic.rect(x, y, w, 1, c)
        if k < 1 and int((y - y0) // half) % 2 == 0:
            pic.rect(x, y, w, 1, nose)
    pic.rect(x - 1, y0, 1, y1 - y0, ramp[3])          # the ends of the seat rows either side
    pic.rect(x + w, y0, 1, y1 - y0, ramp[3])
    pic.rect(x + w // 2, y0, 1, y1 - y0, dk(ramp[3], 0.3))   # handrail
    for y in range(y0, y1, pitch * 2):
        pic.px(x + w // 2, y, ramp[0])


def walkway(pic, y, x0=0, x1=None, h=4, dim=0.0, portals=(), pw=11):
    """A cross aisle along a deck, a rail on its front edge, with dark tunnel mouths (vomitories)
    opening onto it from below."""
    x1 = W if x1 is None else x1
    ramp = [C(c) for c in ('d5d9df', 'aab2bd', '6b7480', '2b3038')]
    if dim:
        ramp = [dk(c, dim) for c in ramp]
    pic.rect(x0, y, x1 - x0, 1, ramp[0])
    pic.rect(x0, y + 1, x1 - x0, h - 2, ramp[1])
    pic.rect(x0, y + h - 1, x1 - x0, 1, ramp[2])
    for x in range(x0, x1, 4):                         # rail posts
        pic.px(x, y - 1, ramp[2])
    pic.rect(x0, y - 2, x1 - x0, 1, ramp[0])
    for px_ in portals:
        pic.rect(px_ - 1, y + h, pw + 2, 6, ramp[3])
        pic.rect(px_, y + h, pw, 5, C('0b0f14') if not dim else dk(C('0b0f14'), 0))
        pic.rect(px_ - 1, y + h, 1, 6, ramp[0])
        pic.rect(px_ + pw, y + h, 1, 6, ramp[2])
        pic.rect(px_ - 1, y + h + 6, pw + 2, 1, ramp[2])


def deck_aisles(pic, y0, y1, step, off, pitch=7, dim=0.0, w=7):
    """Stair aisles every `step` px across a deck; returns their x so portals can line up."""
    xs = list(range(off, W, step))
    for x in xs:
        aisle(pic, x, y0, y1, pitch, w, dim)
    return xs


def tree(pic, cx, cy, r):
    ramp = [C(c) for c in ('1f3a17', '2f5a22', '3f7230', '5a8f3d')]
    for y in range(cy - r - 1, cy + r + 2):
        for x in range(cx - r - 1, cx + r + 2):
            d = math.hypot(x - cx, (y - cy) * 1.1)
            if d > r + 0.5:
                continue
            l = -(x - cx) * 0.5 - (y - cy) * 0.8
            c = ramp[2] if l > -1 else ramp[1]
            if l > r * 0.45:
                c = ramp[3]
            if d > r - 0.7:
                c = ramp[0]
            pic.px(x, y, c)


def grass_bg(pic, rng, y0, y1):
    t = turf(1, rng, W, y1 - y0, patches=False)
    pic.a[y0:y1] = np.array([[dk(c, 0.22) for c in row] for row in t])


SKY = ['3a6ccf', '4a80db', '5e95e6', '78acee', '98c5f4', 'b9dbf8']


CLOUD = [C(c) for c in ('f7fbff', 'e6f1fb', 'c9e0f4', 'a9cbea')]   # white to pale sky blue


def cloud(pic, cx, cy, wdt):
    """A pixel cumulus after the owner's references: wide and flat-bottomed with rounded ends,
    a bumpy top tallest toward the middle. The mass is lit as one: bright at the crown, a mid
    tone through the body, a shaded band at the base. Billows overlap back to front, and each
    keeps half its own curved light so the tops stay round. Four flat tones."""
    r = np.random.default_rng(cx * 7919 + cy * 131 + wdt)
    half = wdt * 1.2
    base_h = max(2.0, wdt * 0.32)
    bumps = []
    n = 6 + int(r.integers(0, 4))
    for i in range(n):
        u = -0.9 + 1.8 * (i + r.uniform(0.2, 0.8)) / n                   # spread across the width
        rad = wdt * r.uniform(0.3, 0.48) * (1.1 - 0.45 * abs(u))
        rise = wdt * (0.95 - 0.6 * abs(u)) * r.uniform(0.7, 1.05)       # top of the billow above the base
        bumps.append((cx + u * half, cy - rise + rad, rad, r.uniform(0, 6.3), r.uniform(0, 6.3)))
    bumps.sort(key=lambda b: b[1] - b[2])          # tallest first: lower billows sit in front
    left = min(b[0] - b[2] for b in bumps) + 1
    right = max(b[0] + b[2] for b in bumps) - 1
    x0, x1 = int(left - base_h) - 1, int(right + base_h) + 2
    top = min(b[1] - b[2] for b in bumps)
    y0 = int(top) - 2

    def in_base(x, y):                              # a slab with rounded ends on the flat bottom
        if y > cy or y < cy - base_h:
            return False
        if left <= x <= right:
            return True
        ex = left if x < left else right
        return (x - ex) ** 2 + (y - cy) ** 2 <= base_h ** 2

    for y in range(y0, int(cy) + 1):
        t = (y - top) / max(1.0, cy - top)          # 0 at the crown, 1 at the base
        for x in range(x0, x1):
            owner = None
            for (bx, by, br, p1, p2) in bumps:
                dx, dy = x - bx, y - by
                th = math.atan2(dy, dx)
                reff = br * (1 + 0.06 * math.sin(5 * th + p1) + 0.04 * math.sin(9 * th + p2))
                dist = math.hypot(dx, dy)
                if dist <= reff:
                    owner = (dx, dy, dist, reff)
            if owner is None and not in_base(x, y):
                continue
            if owner is not None:              # half the billow's own curved light, half the mass's
                dx, dy, dist, reff = owner
                nx, ny = dx / reff, dy / reff
                nz = math.sqrt(max(0.0, 1 - nx * nx - ny * ny))
                light = -0.5 * nx - 0.65 * ny + 0.57 * nz
                s = 0.5 * (1 - light) / 2 + 0.5 * t
            else:
                s = 0.5 * 0.55 + 0.5 * t
            tone = 0 if s < 0.3 else 1 if s < 0.47 else 2 if s < 0.64 else 3
            if y >= cy - 1:                        # the flat underside
                tone = max(tone, 2 if y < cy else 3)
            pic.px(x, y, CLOUD[tone])


def sky(pic, rng, y1, horizon):
    """Banded sky with dithered steps, a few clouds and a tree line at the horizon."""
    bands = [C(c) for c in SKY]
    for y in range(0, y1):
        f = y / max(1, horizon) * (len(bands) - 1)
        i, t = min(int(f), len(bands) - 2), f - int(f)
        for x in range(W):
            pic.px(x, y, bands[i + 1] if BAYER4[y % 4, x % 4] < t else bands[i])
    tall = horizon > 60                                   # the kick views have real sky
    for _ in range(max(5, W // 190)):                     # held still: a short loop can't drift without a jump
        cx = int(rng.integers(20, W - 20))
        if tall:
            wdt = int(rng.integers(18, 38))
            cy = int(rng.integers(int(wdt * 0.6) + 8, max(int(wdt * 0.6) + 10, horizon - 10)))
        else:                                             # a thin strip: small, whole clouds
            wdt = int(rng.integers(8, 14))
            cy = int(rng.integers(int(wdt * 0.6) + 3, max(int(wdt * 0.6) + 4, horizon - 4)))
        cloud(pic, cx, cy, wdt)
    ramp = [C(c) for c in ('1f3a17', '2a4f1f', '36632a', '4a7d36')]
    x = -6
    while x < W + 6:
        r = int(rng.integers(5, 10))
        cy = horizon - int(rng.integers(0, 4))
        for yy in range(cy - r, y1):
            for xx in range(x - r, x + r + 1):
                d = math.hypot(xx - x, (yy - cy) * 1.2)
                if yy > cy or d <= r:
                    c = ramp[1]
                    if yy < cy - r * 0.35 and xx < x:
                        c = ramp[3] if d < r - 1.5 else ramp[2]
                    elif yy < cy and d > r - 1:
                        c = ramp[0] if xx > x else ramp[2]
                    elif yy >= cy:
                        c = ramp[0]
                    pic.px(xx, yy, c)
        x += int(rng.integers(7, 13))


def chain_fence(pic, y0, y1, rng):
    for y in range(y0, y1):
        for x in range(W):
            if (x + y) % 4 == 0 or (x - y) % 4 == 0:
                pic.px(x, y, C('a3acb6') if (x + y) % 8 else C('cbd5e1'))
    pic.rect(0, y0, W, 1, C('d1d5db'))
    pic.rect(0, y0 + 1, W, 1, C('6b7280'))
    for x in range(10, W, 60):
        pic.rect(x, y0, 2, y1 - y0, C('6b7280'))
        pic.rect(x, y0, 1, y1 - y0, C('d1d5db'))


def front_wall(pic, tier, rng, y0=72):
    if tier == 1:
        for x in range(0, W, 7):
            pic.rect(x, y0 + 1, 6, 11, C('e7e2d3'))
            pic.rect(x + 5, y0 + 1, 1, 11, C('b8b09a'))
            pic.rect(x + 6, y0 + 1, 1, 11, C('5b5345'))
        pic.rect(0, y0, W, 1, C('f5f1e6'))
        pic.rect(0, y0 + 12, W, 0, OUTL)
        return
    if tier == 5:
        t = (ANIM or {}).get('t', 0)
        pic.rect(0, y0, W, 1, C('dbeefe'))            # the glass rail
        pic.rect(0, y0 + 1, W, 1, C('7fa6c8'))
        pic.rect(0, y0 + 2, W, 11, edge(dk(PRIM, 0.45)))
        for y in range(y0 + 3, y0 + 12):
            for x in range(W):
                wave = (math.sin((x + t * 6) / 38.0) + 1) / 2
                c = PRIM if BAYER4[y % 4, x % 4] < wave else dk(PRIM, 0.45)
                pic.px(x, y, c)
        step = itext_width(HOME_NAME, 12) + 60
        shift = (t * 4) % step
        for x in range(-step, W, step):
            itext(pic, HOME_NAME, x + shift, y0 + 7, 12, WHITE, shadow=dk(SEC, 0.2))
        return
    pic.rect(0, y0, W, 1, C('e5e7eb'))
    pic.rect(0, y0 + 1, W, 1, C('6b7280'))
    face = C('596270') if tier == 2 else C('1f2937')
    pic.rect(0, y0 + 2, W, 10, face)
    pic.rect(0, y0 + 2, W, 1, lit(face, 0.15))
    pic.rect(0, y0 + 11, W, 1, dk(face, 0.35))
    if tier == 2:
        pic.rect(0, y0 + 5, W, 3, PRIM)
        pic.rect(0, y0 + 5, W, 1, lit(PRIM, 0.3))
        pic.rect(0, y0 + 7, W, 1, dk(PRIM, 0.3))
    elif tier == 3:
        pic.rect(0, y0 + 4, W, 6, PRIM)
        pic.rect(0, y0 + 4, W, 1, lit(PRIM, 0.3))
        pic.rect(0, y0 + 9, W, 1, dk(PRIM, 0.35))
    else:
        # LED boards
        pic.rect(0, y0 + 2, W, 10, OUTL)
        step = itext_width(HOME_NAME, 10) + 30
        for x in range(0, W, step * 2):
            pic.rect(x + 1, y0 + 3, step - 2, 8, dk(PRIM, 0.1))
            pic.rect(x + step + 1, y0 + 3, step - 2, 8, C('111827'))
            # 5x7 font clipped to 6 rows reads as LED type
            seg = Pic(step, 7)
            scroll = ((ANIM or {}).get('t', 0) * 3) % step
            itext(seg, HOME_NAME, 15 - scroll, 3, 10, SEC)
            itext(seg, HOME_NAME, 15 - scroll + step, 3, 10, SEC)
            for yy in range(7):
                for xx in range(step - 2):
                    c = seg.a[yy, xx]
                    if c.any():
                        pic.px(x + 1 + xx, y0 + 4 + yy, c)
            put_crest(pic, x + step + step // 2, y0 + 7, 14, 7)


def banner(pic, x, y):
    pic.rect(x - 1, y - 1, 12, 19, edge(PRIM))
    pic.rect(x - 1, y + 14, 12, 4, edge(SEC))
    pic.rect(x, y, 10, 17, PRIM)
    pic.rect(x, y, 1, 17, lit(PRIM, 0.25))
    pic.rect(x + 9, y, 1, 17, dk(PRIM, 0.3))
    pic.rect(x, y + 14, 10, 3, SEC)
    pic.rect(x, y + 14, 10, 1, lit(SEC, 0.3))
    put_crest(pic, x + 5, y + 7, 8, 8)


def flame(pic, x, y, h, rng):
    cols = [C('fffbe6'), C('fde047'), C('f97316'), C('dc2626')]
    for i in range(h):
        wdt = max(1, int(3 - abs(i - h * 0.6) / 2))
        for dx in range(-wdt, wdt + 1):
            if rng.random() < 0.15 and abs(dx) == wdt:
                continue
            t = abs(dx) / (wdt + 0.5) + i / h * 0.6
            pic.px(x + dx, y - i, cols[min(3, int(t * 2.2))])


def light_tower(pic, x, foot=60):
    for y in range(6, foot):
        pic.px(x, y, C('6b7280'))
        pic.px(x + 3, y, C('374151'))
        if y % 4 == 0:
            for xx in range(x, x + 4):
                pic.px(xx, y, C('9ca3af'))
        elif (y % 4) in (1, 3):
            pic.px(x + 1 + (y % 4 == 3), y, C('4b5563'))
    pic.rect(x - 5, 0, 14, 8, OUTL)
    for i in range(3):
        for j in range(2):
            lx, ly = x - 4 + i * 4, 1 + j * 3
            pic.rect(lx, ly, 3, 2, C('fffbe6'))
            pic.px(lx + 2, ly + 1, C('fde68a'))
    for y in range(0, 16):
        for xx in range(x - 9, x + 13):
            if pic.get(xx, y).sum() > 0 and BAYER4[y % 4, xx % 4] < 0.25 and abs(xx - x - 2) > 7 - y // 3:
                pic.px(xx, y, lit(pic.get(xx, y), 0.35))


def board(pic, x, y, w, h, msg, scale):
    pic.rect(x, y, w, h, edge(dk(PRIM, 0.35)))
    pic.rect(x + 1, y + 1, w - 2, 1, C('475569'))
    pic.rect(x + 2, y + 2, w - 4, h - 4, dk(PRIM, 0.35))
    for yy in range(y + 2, y + h - 2):
        for xx in range(x + 2, x + w - 2):
            if BAYER4[yy % 4, xx % 4] < (yy - y) / h * 0.8:
                pic.px(xx, yy, dk(PRIM, 0.15))
    cs = h - 8
    while scale > 8 and cs + 6 + itext_width(msg, scale) > w - 10:   # long names step down
        scale -= 1
    tw = itext_width(msg, scale)
    total = cs + 6 + tw
    x0 = x + (w - total) // 2
    put_crest(pic, x0 + cs // 2 + 1, y + h // 2, cs, cs)
    itext(pic, msg, x0 + cs + 6, y + h // 2, scale, C('f8fafc'), shadow=dk(PRIM, 0.65))


def suites(pic, y0, rng):
    """A row of luxury suites: smoked glass, warm lit rooms, people inside, heavy frames,
    on a team-colored fascia."""
    pic.rect(0, y0, W, 3, PRIM)
    pic.rect(0, y0, W, 1, lit(PRIM, 0.3))
    pic.rect(0, y0 + 2, W, 1, SEC)
    g0, g1 = y0 + 3, y0 + 20
    for bx in range(0, W, 30):
        pic.rect(bx, g0, 3, g1 - g0, C('111827'))
        pic.rect(bx, g0, 1, g1 - g0, C('4b5563'))
        x0, x1 = bx + 3, min(W, bx + 30)
        warm = C('5a4330') if (bx // 30) % 3 else C('6b5236')
        pic.rect(x0, g0, x1 - x0, g1 - g0, warm)
        for x in range(x0 + 2, x1, 5):            # ceiling lights
            pic.px(x, g0 + 4, C('fcd34d'))
        for _ in range(int(rng.integers(1, 4)) if x1 - x0 >= 8 else 0):    # people inside (a sliver of a bay at the edge has none)
            px = int(rng.integers(x0 + 2, x1 - 4))
            pic.rect(px, g0 + 9, 2, 2, C('1c1917'))
            pic.rect(px - 1, g0 + 11, 4, g1 - g0 - 11, C('1c1917'))
        for x in range(x0, x1):                     # smoked glass: reflection across the top
            for y in range(g0, g0 + 3):
                pic.px(x, y, mix(pic.get(x, y), C('9cc3e6'), 0.55))
            if (x + bx) % 13 in (0, 1):
                pic.px(x, g0 + 3, C('cfe6fb'))
                pic.px(x + 1, g0 + 2, C('cfe6fb'))
        pic.rect(x0, g1 - 3, x1 - x0, 1, C('9ca3af'))   # the rail
    pic.rect(0, g1, W, 4, PRIM)
    pic.rect(0, g1, W, 1, lit(PRIM, 0.25))
    pic.rect(0, g1 + 3, W, 1, dk(PRIM, 0.35))


def stands(pic, tier, rng):
    if tier == 0:
        grass_bg(pic, rng, 34, STANDS_H)
        sky(pic, rng, 36, 30)
        for yd, fill in ((5, 0.14), (35, 0.18), (65, 0.16), (95, 0.12)):   # four, spread end to end
            cx = int(round(yx(yd)))
            if -140 < cx < W + 140:
                bleachers(pic, cx - 130, cx + 130, 44, 5, rng, fill)
        chain_fence(pic, 74, STANDS_H, rng)
    elif tier == 1:
        grass_bg(pic, rng, 28, STANDS_H)
        sky(pic, rng, 32, 26)
        bleachers(pic, 0, W, 34, 6, rng, 0.38)
        # press box, on the 50
        x0 = int(round(yx(50))) - 65
        x1 = x0 + 130
        pic.rect(x0 - 1, 6, x1 - x0 + 2, 29, edge(C('d8cfb8')))
        pic.rect(x0 - 1, 6, x1 - x0 + 2, 5, edge(C('4b5563')))
        pic.rect(x0, 7, x1 - x0, 4, C('4b5563'))
        pic.rect(x0, 7, x1 - x0, 1, C('9ca3af'))
        pic.rect(x0, 11, x1 - x0, 23, C('d8cfb8'))
        pic.rect(x1 - 3, 11, 3, 23, C('b3a98f'))
        for i in range(7):
            wx = x0 + 5 + i * 18
            pic.rect(wx, 14, 14, 11, edge(C('d8cfb8')))
            pic.rect(wx + 1, 15, 12, 3, C('93c5fd'))
            pic.rect(wx + 1, 18, 12, 4, C('3b82f6'))
            pic.rect(wx + 1, 22, 12, 2, C('1e3a8a'))
            pic.px(wx + 3, 17, WHITE)
            pic.px(wx + 4, 16, WHITE)
        pic.rect(x0, 27, x1 - x0, 3, PRIM)
        pic.rect(x0, 27, x1 - x0, 1, lit(PRIM, 0.3))
        front_wall(pic, 1, rng)
    elif tier == 2:
        pic.rect(0, 0, W, 6, C('3a424d'))
        pic.rect(0, 5, W, 1, C('a3acb7'))
        terrace(pic, 0, W, 9, 9, rng, 0.62)
        for ax in range(80, W, 200):  # aisles
            for y in range(9, 72):
                pic.rect(ax, y, 6, 1, C('8b95a1') if y % 3 else C('fde047'))
        front_wall(pic, 2, rng)
    elif tier == 3:
        terrace(pic, 0, W, 0, 4, rng, 0.82, seat=PRIM, dim=0.18)
        deck_aisles(pic, 0, 28, 150, 100, dim=0.18)
        pic.rect(0, 28, W, 6, C('596270'))
        pic.rect(0, 28, W, 1, C('8b95a1'))
        pic.rect(0, 30, W, 2, PRIM)
        pic.rect(0, 33, W, 1, C('3a424d'))
        terrace(pic, 0, W, 34, 5, rng, 0.82, seat=PRIM)
        deck_aisles(pic, 34, 69, 150, 25)
        pic.shade(0, 34, W, 5, 0.3, dither=True)      # the upper deck's overhang
        front_wall(pic, 3, rng)
        for x in range(60, W, 150):
            banner(pic, x, 64)
    elif tier == 4:
        terrace(pic, 0, W, 0, 4, rng, 0.9, seat=PRIM, dim=0.32)
        deck_aisles(pic, 0, 28, 130, 90, dim=0.32)
        pic.shade(0, 22, W, 6, 0.3, dither=True)
        pic.rect(0, 28, W, 9, OUTL)
        step = itext_width(HOME_NAME, 11) + 40
        shift = ((ANIM or {}).get('t', 0) * 3) % step
        for x in range(4 - step, W, step):
            itext(pic, HOME_NAME, x + shift, 32, 11, SEC)
        terrace(pic, 0, W, 37, 5, rng, 0.9, seat=PRIM)
        deck_aisles(pic, 37, 72, 130, 25)
        pic.shade(0, 37, W, 3, 0.45)
        board(pic, 600, 0, 170, 20, HOME_NAME, 13)
        front_wall(pic, 4, rng)
    if tier == 2:
        for x in range(70, W, 810):
            light_tower(pic, x)
    if tier == 5:
        terrace(pic, 0, W, 0, 3, rng, 0.95, seat=PRIM, dim=0.42)
        deck_aisles(pic, 0, 20, 140, 110, dim=0.42)
        suites(pic, 20, rng)
        pic.rect(0, 44, W, 3, edge(PRIM))
        pic.rect(0, 45, W, 1, PRIM)
        terrace(pic, 0, W, 47, 4, rng, 0.95, seat=PRIM)
        deck_aisles(pic, 47, 72, 140, 40)
        board(pic, 360, 0, 240, 28, HOME_NAME, 22)
        front_wall(pic, 5, rng)
        for x in range(110, W, 170):
            pic.rect(x, 70, 7, 4, C('374151'))
            pic.rect(x, 70, 7, 1, C('9ca3af'))
            t = (ANIM or {}).get('t', 0)
            flame(pic, x + 3, 69, 7 + (t + x) % 4, np.random.default_rng(t * 31 + x) if ANIM else rng)
        for i in range(14):  # flags in the crowd
            fx, fy = int(rng.integers(0, W)), int(rng.integers(48, 64))
            fy += ((ANIM or {}).get('t', 0) + i) % 2 if ANIM else 0
            pic.rect(fx, fy, 1, 6, C('d1d5db'))
            pic.rect(fx + 1, fy, 4, 3, SEC if i % 2 else WHITE)
            pic.rect(fx + 1, fy + 2, 4, 1, dk(SEC if i % 2 else WHITE, 0.25))


# ---------------------------------------------------------------- players
SHEET = Image.open(SPRITES / 'players.png').convert('RGBA')
BALL = Image.open(SPRITES / 'ball.png').convert('RGBA')
ROW = {'stand': 0, 'stance': 21, 'set': 25, 'ready': 26}


def kit(home, skin):
    sk = C(skin)
    if home:
        P, S = KPRIM, KSEC
        m = {'ff0000': P, 'ff8080': lit(P, 0.35), 'ffff00': S, '00ff00': P, '008000': dk(P, 0.3),
             'ff8000': S, '0000ff': S, '000080': dk(S, 0.3), '00ffff': P, '008080': dk(P, 0.3)}
    else:
        P = AKPRIM
        m = {'ff0000': P, 'ff8080': lit(P, 0.35), 'ffff00': AKSEC, '00ff00': AJERSEY,
             '008000': AJERSEY_DK, 'ff8000': ATRIM, '0000ff': P, '000080': dk(P, 0.3),
             '00ffff': ATRIM, '008080': dk(ATRIM, 0.3)}
    m['ff00ff'] = sk
    m['800080'] = dk(sk, 0.3)
    return {tuple(C(k)): tuple(int(x) for x in v) for k, v in m.items()}


# The film's own dressing of the sheet (kit, skin and the outline shaded to what it touches), exported from the page by
# `__filmTools.recoloured` as <ABBR>_<home|away>_<skin>.png into $FLOOS_DRESSED (art/dress.mjs writes them). With it every player here is the film's
# player exactly; without it the old key recolour below stands in (it predates the helmet shadow, piping and mask keys).
DRESSED = pathlib.Path(os.environ['FLOOS_DRESSED']) if os.environ.get('FLOOS_DRESSED') else None
FILM_SKINS = ['5c3a21', '8d5524', 'a8693f', 'c68642', 'e0ac69', 'f1c27d']
_DRESSED = {}


def film_skin(skin):
    s = C(skin).astype(int)
    return min(range(6), key=lambda i: int(((C(FILM_SKINS[i]).astype(int) - s) ** 2).sum()))


def dressed_cell(abbr, side, skin, anim, frame):
    key = (abbr, side, film_skin(skin))
    if key not in _DRESSED:
        _DRESSED[key] = Image.open(DRESSED / f'{abbr}_{side}_{key[2]}.png').convert('RGBA')
    r = ROW[anim] if isinstance(anim, str) else anim
    return np.array(_DRESSED[key].crop((frame * 32, r * 32, frame * 32 + 32, r * 32 + 32)))


def sprite(anim, frame, home, skin):
    if DRESSED:
        return dressed_cell(HOME_ABBR if home else AWAY_ABBR, 'home' if home else 'away', skin, anim, frame)
    cell = np.array(SHEET.crop((frame * 32, ROW[anim] * 32, frame * 32 + 32, ROW[anim] * 32 + 32)))
    m = kit(home, skin)
    for y in range(32):
        for x in range(32):
            k = tuple(int(v) for v in cell[y, x, :3])
            if cell[y, x, 3] and k in m:
                cell[y, x, :3] = m[k]
    return cell


def put(pic, cell, ax, ay, flip=False):
    if flip:
        cell = cell[:, ::-1]
        left = ax - 15
    else:
        left = ax - 16
    top = ay - 30
    for dy in range(-1, 2):  # ground shadow
        for dx in range(-6, 7):
            if (dx / 6.5) ** 2 + (dy / 1.6) ** 2 <= 1:
                pic.px(ax + dx, ay + dy, dk(pic.get(ax + dx, ay + dy), 0.35))
    for y in range(32):
        for x in range(32):
            if cell[y, x, 3] > 127:
                pic.px(left + x, top + y, cell[y, x, :3].astype(np.int16))


FORMATION = [  # (anim, x, y, home)
    ('set', 532, 150, True), ('set', 532, 476, True),
    ('stance', 530, 289, True), ('stance', 530, 301, True), ('stance', 530, 313, True),
    ('stance', 530, 325, True), ('stance', 530, 337, True), ('set', 531, 352, True),
    ('stand', 470, 313, True), ('ready', 468, 333, True),
    ('stance', 552, 295, False), ('stance', 552, 307, False), ('stance', 552, 319, False),
    ('stance', 552, 331, False),
    ('ready', 602, 284, False), ('ready', 604, 313, False), ('ready', 600, 345, False),
    ('ready', 574, 152, False), ('ready', 574, 474, False),
    ('ready', 705, 232, False), ('ready', 702, 398, False),
]
SKIN_TONES = ['5c3a21', '8d5524', 'c68642', 'e0ac69', 'f1c27d', 'a0673d']


def players(pic, rng):
    for (anim, x, y, home) in sorted(FORMATION, key=lambda p: p[2]):
        put(pic, sprite(anim, 0, home, SKIN_TONES[rng.integers(len(SKIN_TONES))]), x + CAMX, y, flip=not home)
    ball = np.array(BALL.crop((0, 6 * 16, 16, 7 * 16)))
    for y in range(16):
        for x in range(16):
            if ball[y, x, 3] > 127:
                pic.px(CAMX + 541 - 8 + x, 313 - 9 + y, ball[y, x, :3].astype(np.int16))


def bench_people(pic, rng, tier):
    # a bench and a few players on the far sideline
    bx0, bx1 = 150 + CAMX, 340 + CAMX
    if tier == 0:
        pic.rect(bx0, 92, bx1 - bx0, 2, C('9ca3af'))
        pic.rect(bx0, 91, bx1 - bx0, 1, C('e5e7eb'))
        for x in range(bx0 + 4, bx1, 30):
            pic.rect(x, 94, 1, 3, C('4b5563'))
    else:
        col = C('6b7280') if tier == 1 else (PRIM if tier < 4 else C('1f2937'))
        pic.rect(bx0 - 1, 89, bx1 - bx0 + 2, 6, OUTL)
        pic.rect(bx0, 90, bx1 - bx0, 4, col)
        pic.rect(bx0, 90, bx1 - bx0, 1, lit(col, 0.3))
        if tier >= 5:
            for x in range(bx0 + 6, bx1, 12):
                pic.rect(x, 92, 4, 1, C('f97316'))
    for i, x in enumerate(v + CAMX for v in (162, 190, 214, 251, 280, 318, 376)):
        f = int(rng.integers(0, 2))
        if ANIM is not None:
            f = (i + ANIM['t'] // 4) % 2
        put(pic, sprite('stand', f, True, SKIN_TONES[rng.integers(6)]), x, 97)
    # down markers on the far sideline
    for x, c in ((541 + CAMX, C('f97316')), (715 + CAMX, C('f97316'))):
        pic.rect(x, 78, 1, 20, OUTL)
        pic.rect(x - 3, 75, 7, 4, OUTL)
        pic.rect(x - 2, 76, 5, 2, c)


def scrimmage_lines(pic):
    for y in range(FY + 4, FY + FH - 4):
        pic.px(540 + CAMX, y, C('3b82f6'))
        pic.px(541 + CAMX, y, C('60a5fa'))
        pic.px(714 + CAMX, y, C('facc15'))
        pic.px(715 + CAMX, y, C('fde047'))


def scene(tier):
    global WEAR
    rng = np.random.default_rng(100 + tier)
    if tier < 2:
        xs, ys = np.arange(W), np.arange(H)
        WEAR = sample_wear(field_wear(tier)[1], ((xs - GL) / YD)[None, :], ((ys - FY) / 8.0)[:, None])
    else:
        WEAR = np.zeros((H, W))
    pic = Pic(W, H)
    global INFIELD
    INFIELD = None
    pic.a[FY:FY + FH] = turf(tier, rng, w=W)
    xa, xb = int(round(yx(-10))), int(round(yx(110)))
    if tier >= 2:     # past the end lines: no mowing, a darker apron
        for x in list(range(0, max(0, xa))) + list(range(min(W, xb + 2), W)):
            pic.a[FY:FY + FH, x] = [dk(c, 0.15) for c in pic.a[FY:FY + FH, x]]
    end_zones(pic, tier, rng)
    if tier == 0:
        baseball(pic, rng)
    lines(pic, tier, rng)
    numbers(pic, tier, rng)
    if tier == 0:
        soccer(pic, rng)
    midfield_logo(pic, tier)
    goal_posts(pic, tier)
    stadium_light(pic, tier)
    sideline(pic, tier, rng)
    sideline_bands(pic, tier, rng)
    stands(pic, tier, rng)
    clean = Pic(W, H)
    clean.a = pic.a.copy()
    scrimmage_lines(pic)
    bench_people(pic, rng, tier)
    players(pic, rng)
    return pic, clean


if __name__ == '__main__':
    for tier in range(6):
        pic, clean = scene(tier)
        pic.save(HERE / f'scene_L{tier}.png')
        f = Pic(174, 200)
        f.a = clean.a[180:380, 432:606].copy()
        f.save(HERE / f'field_L{tier}.png')
        s = Pic(420, 100)
        s.a = pic.a[0:100, 120:540].copy()
        s.save(HERE / f'stands_L{tier}.png')
        print('tier', tier)
