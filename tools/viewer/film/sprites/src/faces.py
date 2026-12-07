"""The players' faces: a small pixel emoji for each personality, one for a good moment and one for a bad one.

    python3 tools/viewer/film/sprites/src/faces.py            (from the repo root; writes sprites/faces.png + faces.json)
    python3 tools/viewer/film/sprites/src/faces.py --preview  (also a big labelled sheet in the scratch folder given)

⚠️ OUR OWN EMOJI, IN THE PERSONALITY'S COLOUR (owner, 2026-12-06: *"each player has a personality. are there emojis that
could be used with each quote that matches the players personality?"* ... *"I'd like to see actual "emojis", but I guess
we'd actually need to create our own"*; of the two sample styles, *"I like the tinted versions"*). Each face is 16 x 16 on
a round face tinted for the personality (`FACES`), outlined like the players, its expression and a prop telling it apart:
the good face for a positive moment (a big play, a win), the bad face for a negative one. The broadcast shows it beside the
speaker's name in his speech bubble and in the line at the foot of the screen (`film_views.html` `faceImg`).

The sheet: one row a personality in `FACES` order, the good face in column 0 and the bad in column 1; `faces.json` names
the rows. Draw over a face like any other sprite and it is kept until this script is run again.
"""
import json
import pathlib
import sys

from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
SHEET, MANIFEST = HERE.parent / 'faces.png', HERE.parent / 'faces.json'
N = 16
OUT = '#0b1220'                 # the outline, the players' own
D = '#1e1b16'                   # eyes and mouths
MASK = {(x, y) for y in range(N) for x in range(N) if (x - 7.5) ** 2 + (y - 8.0) ** 2 <= 6.9 ** 2}


def shade(c, f):
    c = c.lstrip('#')
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return '#%02x%02x%02x' % tuple(max(0, min(255, int(v * f))) for v in (r, g, b))


def ink(c):
    """Eyes and mouth dark on a light face, light on a dark one."""
    c = c.lstrip('#')
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return D if 0.299 * r + 0.587 * g + 0.114 * b > 110 else '#f1f5f9'


def put(px, pts, c):
    for p in pts:
        if 0 <= p[0] < N and 0 <= p[1] < N:
            px[p] = c


# ── the parts ────────────────────────────────────────────────────────────────────────────────────────────────────────
EYES = {
    'dot': [(5, 6), (5, 7), (10, 6), (10, 7)],
    'happy': [(4, 7), (5, 6), (6, 7), (9, 7), (10, 6), (11, 7)],                          # ^ ^
    'closed': [(4, 7), (5, 8), (6, 7), (9, 7), (10, 8), (11, 7)],                         # u u, at peace
    'wide': [(4, 6), (5, 6), (4, 7), (5, 7), (10, 6), (11, 6), (10, 7), (11, 7)],
    'x': [(4, 6), (6, 6), (5, 7), (4, 8), (6, 8), (9, 6), (11, 6), (10, 7), (9, 8), (11, 8)],
    'line': [(4, 7), (5, 7), (6, 7), (9, 7), (10, 7), (11, 7)],                           # shut, or half shut
    'sad': [(5, 7), (5, 8), (10, 7), (10, 8), (4, 6), (11, 6)],
    'angry': [(4, 5), (5, 6), (6, 6), (11, 5), (10, 6), (9, 6), (5, 7), (10, 7)],
    'wink': [(5, 6), (5, 7), (9, 7), (10, 7), (11, 7)],
    'odd': [(4, 5), (5, 5), (4, 6), (5, 6), (4, 7), (5, 7), (10, 7)],                     # one big, one small
    'side': [(4, 7), (9, 7), (5, 7), (10, 7)],                                            # looking off to the side
    'cross': [(6, 7), (5, 6), (9, 7), (10, 6)],                                           # cross-eyed
    'flatbrow': [(4, 5), (5, 5), (6, 5), (9, 5), (10, 5), (11, 5), (5, 7), (10, 7)],      # brows level, eyes set
    'raised': [(4, 4), (5, 4), (6, 5), (9, 6), (10, 6), (11, 6), (5, 7), (10, 7)],        # one brow up
    'worried': [(4, 6), (5, 5), (11, 6), (10, 5), (5, 7), (10, 7)],
    'star': [(5, 5), (4, 6), (5, 6), (6, 6), (5, 7), (10, 5), (9, 6), (10, 6), (11, 6), (10, 7)],
}
MOUTHS = {
    'smile': [(5, 10), (6, 11), (7, 11), (8, 11), (9, 11), (10, 10)],
    'small': [(6, 11), (7, 11), (8, 11), (9, 11), (5, 10), (10, 10)],
    'grin': [(4, 10), (5, 10), (6, 10), (7, 10), (8, 10), (9, 10), (10, 10), (11, 10), (5, 11), (6, 12), (7, 12), (8, 12), (9, 12), (10, 11)],
    'frown': [(5, 12), (6, 11), (7, 11), (8, 11), (9, 11), (10, 12)],
    'flat': [(5, 11), (6, 11), (7, 11), (8, 11), (9, 11), (10, 11)],
    'o': [(7, 10), (8, 10), (6, 11), (9, 11), (7, 12), (8, 12)],
    'gasp': [(6, 10), (7, 10), (8, 10), (9, 10), (5, 11), (10, 11), (5, 12), (10, 12), (6, 13), (7, 13), (8, 13), (9, 13)],
    'wavy': [(4, 11), (5, 10), (6, 11), (7, 10), (8, 11), (9, 10), (10, 11), (11, 10)],
    'snarl': [(4, 11), (5, 11), (6, 11), (7, 11), (8, 11), (9, 11), (10, 11), (11, 11), (5, 12), (10, 12), (6, 10), (9, 10)],
    'smirk': [(6, 11), (7, 11), (8, 11), (9, 11), (10, 10), (11, 9)],
    'tongue': [(5, 10), (6, 10), (7, 10), (8, 10), (9, 10), (10, 10)],
    'pout': [(7, 11), (8, 11), (6, 12), (9, 12)],
}
TONGUE = [(7, 11), (8, 11), (7, 12), (8, 12)]
TEETH = [(6, 11), (7, 11), (8, 11), (9, 11)]


# ── the props ────────────────────────────────────────────────────────────────────────────────────────────────────────
def tear(px): put(px, [(4, 9), (4, 10), (3, 11)], '#60a5fa')
def tears(px): put(px, [(4, 9), (4, 10), (4, 11), (11, 9), (11, 10), (11, 11)], '#60a5fa')
def blush(px): put(px, [(3, 9), (4, 9), (11, 9), (12, 9)], '#fb7185')
def sweat(px): put(px, [(12, 3), (12, 4), (13, 4), (12, 5)], '#93c5fd')
def flames(px): put(px, [(4, 1), (5, 0), (5, 1), (6, 1), (7, 0), (7, 1), (8, 1), (10, 0), (10, 1), (11, 1)], '#f97316'); put(px, [(5, 1), (7, 1), (10, 1)], '#fde047')
def steam(px): put(px, [(1, 3), (2, 2), (1, 1), (14, 3), (13, 2), (14, 1)], '#cbd5e1')
def shades(px): put(px, [(3, 6), (4, 6), (5, 6), (6, 6), (7, 6), (8, 6), (9, 6), (10, 6), (11, 6), (12, 6), (4, 7), (5, 7), (6, 7), (9, 7), (10, 7), (11, 7)], '#0f172a'); put(px, [(4, 6), (9, 6)], '#64748b')
def antenna(px): put(px, [(8, 0), (8, 1)], '#64748b'); put(px, [(8, 0)], '#ef4444'); put(px, [(1, 8), (14, 8)], '#64748b')
def zz(px): put(px, [(11, 1), (12, 1), (12, 2), (11, 3), (12, 3), (13, 4), (14, 4), (14, 5), (13, 6), (14, 6)], '#ede9fe')
def sparkle(px): put(px, [(13, 2), (12, 3), (13, 3), (14, 3), (13, 4)], '#fef08a')
def sparkles(px): sparkle(px); put(px, [(2, 1), (1, 2), (2, 2), (3, 2), (2, 3)], '#fef08a')
def halo(px): put(px, [(5, 0), (6, 0), (7, 0), (8, 0), (9, 0), (10, 0), (4, 1), (11, 1)], '#fde047')
def hood(px): put(px, [(x, y) for (x, y) in MASK if y <= 3 or ((x <= 2 or x >= 13) and y <= 10)], '#7c3aed')
def cloud(px): put(px, [(11, 0), (12, 0), (13, 0), (10, 1), (11, 1), (12, 1), (13, 1), (14, 1)], '#64748b'); put(px, [(11, 2), (13, 2)], '#93c5fd')
def darkcircles(px): put(px, [(4, 8), (5, 8), (6, 8), (9, 8), (10, 8), (11, 8)], '#1e293b')
def goggles(px): put(px, [(3, 3), (4, 3), (5, 3), (6, 3), (9, 3), (10, 3), (11, 3), (12, 3), (7, 3), (8, 3)], '#78350f'); put(px, [(4, 3), (5, 3), (10, 3), (11, 3)], '#fbbf24')
def clover(px): put(px, [(12, 1), (13, 1), (12, 2), (13, 2), (14, 2), (13, 3), (14, 3)], '#16a34a'); put(px, [(12, 4)], '#15803d')
def question(px): put(px, [(12, 1), (13, 1), (14, 2), (13, 3), (13, 5)], '#f8fafc')
def mustache(px): put(px, [(4, 10), (5, 9), (6, 9), (7, 9), (8, 9), (9, 9), (10, 9), (11, 10)], '#e5e7eb')
def wrinkles(px): put(px, [(5, 3), (6, 3), (7, 3), (9, 3), (10, 3), (6, 4), (8, 4), (9, 4)], '#a1886a')
def wisps(px):
    for (x, y) in list(px):
        if y >= 13 and x % 3 == 0:
            px.pop((x, y), None)
def specs(px): put(px, [(3, 6), (4, 5), (5, 5), (6, 5), (7, 6), (6, 7), (5, 8), (4, 8), (3, 7), (8, 6), (9, 5), (10, 5), (11, 5), (12, 6), (12, 7), (11, 8), (10, 8), (9, 7)], '#334155')
def beret(px): put(px, [(3, 2), (4, 1), (5, 1), (6, 1), (7, 1), (8, 1), (9, 2), (4, 2), (5, 2), (6, 2), (7, 2), (8, 2), (7, 0)], '#7f1d1d')
def thirdeye(px): put(px, [(7, 3), (8, 3), (7, 4), (8, 4)], '#fde047'); put(px, [(7, 4)], '#0b1220')
def visor(px):
    put(px, [(x, y) for (x, y) in MASK if y <= 8], '#94a3b8')
    put(px, [(x, 6) for x in range(3, 13)], '#1e293b')
    put(px, [(7, y) for y in range(1, 6)] + [(8, y) for y in range(1, 6)], '#64748b')
def plume(px): put(px, [(8, 0), (9, 0), (10, 0), (9, 1), (10, 1)], '#dc2626')
def alieneyes(px, sad=False):
    put(px, [(4, 6), (5, 6), (3, 7), (4, 7), (5, 7), (4, 8), (10, 6), (11, 6), (10, 7), (11, 7), (12, 7), (11, 8)], '#0b1220')
    put(px, [(4, 6), (11, 6)], '#e2e8f0')
def stalks(px): put(px, [(4, 0), (4, 1), (11, 0), (11, 1)], '#15803d'); put(px, [(4, 0), (11, 0)], '#bbf7d0')
def crack(px): put(px, [(11, 3), (10, 4), (11, 5), (12, 6)], '#57534e')
def spiral(px): put(px, [(4, 6), (5, 6), (6, 6), (6, 7), (5, 8), (4, 7), (9, 6), (10, 6), (11, 6), (11, 7), (10, 8), (9, 7)], D)
def both(*fs):
    return lambda px: [f(px) for f in fs]


# ── the faces: personality -> (tint, good (eyes, mouth, prop, teeth/tongue), bad (...)) ─────────────────────────────────
FACES = {
    # ⚠️ NO LITTLE PROPS IN THE CORNERS (owner, 2026-12-06: *"some of them have this artifact in the top right ... what are the
    # others"*, then, after a 32 x 32 trial, *"lets go back to 16x16, and remove those smaller details"*): the sweat drop, the
    # clover, the question mark, the sparkles, the rain cloud, the steam, the zz and the crack were two or three pixels each and
    # read as smudges. What is left is the face itself: its colour, its expression, and the props that are part of it.
    'melancholy':    ('#93c5fd', ('happy', 'small', tear, None), ('sad', 'frown', tears, None)),
    'stoic':         ('#a8a29e', ('flatbrow', 'small', None, None), ('flatbrow', 'flat', None, None)),
    'chill':         ('#86efac', ('line', 'smile', None, None), ('line', 'wavy', None, None)),
    'cool':          ('#38bdf8', ('dot', 'smirk', shades, None), ('dot', 'flat', shades, None)),
    'lively':        ('#fde047', ('star', 'grin', None, 'teeth'), ('wide', 'gasp', None, None)),
    'fiery':         ('#ef4444', ('angry', 'grin', flames, 'teeth'), ('angry', 'snarl', None, 'teeth')),
    'unhinged':      ('#e879f9', ('odd', 'grin', None, 'teeth'), (None, 'snarl', spiral, 'teeth')),
    'wholesome':     ('#fda4af', ('happy', 'smile', blush, None), ('sad', 'small', both(blush, tear), None)),
    'goofy':         ('#fdba74', ('wink', 'tongue', None, 'tongue'), ('cross', 'wavy', None, None)),
    'alien':         ('#4ade80', (None, 'small', both(alieneyes, stalks), None), (None, 'frown', both(alieneyes, stalks), None)),
    'android':       ('#94a3b8', ('wide', 'flat', antenna, None), ('x', 'flat', antenna, None)),
    'prophet':       ('#d8b4fe', ('closed', 'small', hood, None), ('closed', 'frown', hood, None)),
    'cursed':        ('#64748b', ('line', 'smirk', darkcircles, None), ('x', 'frown', darkcircles, None)),
    'time_traveler': ('#fcd34d', ('dot', 'smile', goggles, None), ('wide', 'o', goggles, None)),
    'sleepwalker':   ('#c4b5fd', ('line', 'small', None, None), ('line', 'wavy', None, None)),
    'superstitious': ('#6ee7b7', ('happy', 'smile', None, None), ('worried', 'wavy', None, None)),
    'oblivious':     ('#fde68a', ('dot', 'smile', None, None), ('dot', 'o', None, None)),
    'prankster':     ('#fb923c', ('wink', 'grin', None, 'teeth'), ('wink', 'tongue', None, 'tongue')),
    'vain':          ('#f9a8d4', ('closed', 'smirk', None, None), ('closed', 'pout', None, None)),
    'fossil':        ('#d6c7a1', ('dot', 'smile', both(wrinkles, mustache), None), ('dot', 'frown', both(wrinkles, mustache), None)),
    'ghost':         ('#f1f5f9', ('wide', 'small', wisps, None), ('sad', 'wavy', wisps, None)),
    'perfectionist': ('#a5b4fc', ('dot', 'small', specs, None), ('dot', 'flat', specs, None)),
    'paranoid':      ('#bef264', ('side', 'small', None, None), ('wide', 'wavy', None, None)),
    'poetic':        ('#fecdd3', ('closed', 'smile', beret, None), ('closed', 'frown', both(beret, tear), None)),
    'dramatic':      ('#fb7185', ('star', 'gasp', None, None), ('sad', 'gasp', tears, None)),
    'trash_talker':  ('#fbbf24', ('raised', 'smirk', None, None), ('angry', 'tongue', None, 'tongue')),
    'mystic':        ('#818cf8', ('closed', 'small', thirdeye, None), ('closed', 'frown', thirdeye, None)),
    'knight':        ('#cbd5e1', (None, 'smile', both(visor, plume), None), (None, 'frown', both(visor, plume), None)),
}


def face(tint, spec):
    eyes, mouth, prop, extra = spec
    px = {}
    for (x, y) in MASK:
        px[(x, y)] = tint
        if x + y > 18 and (x - 7.5) ** 2 + (y - 8) ** 2 > 4.8 ** 2:
            px[(x, y)] = shade(tint, .78)                                     # in shadow, lower right
    put(px, [(5, 3), (4, 4)], shade(tint, 1.25))                              # the light, upper left
    c = ink(tint)
    if eyes:
        put(px, EYES[eyes], c)
    put(px, MOUTHS[mouth], c)
    if extra == 'teeth':
        put(px, TEETH, '#f8fafc')
    elif extra == 'tongue':
        put(px, TONGUE, '#f43f5e')
    if prop:
        prop(px)
    out = {}
    for (x, y) in px:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            p = (x + dx, y + dy)
            if p not in px and 0 <= p[0] < N and 0 <= p[1] < N:
                out[p] = OUT
    px.update(out)
    return px


def paint(img, px, col, row, s=1):
    d = img.load()
    for (x, y), c in px.items():
        rgb = tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
        for i in range(s):
            for j in range(s):
                d[col * N * s + x * s + i, row * N * s + y * s + j] = rgb + (255,)


def main(preview=None):
    names = list(FACES)
    img = Image.new('RGBA', (2 * N, len(names) * N), (0, 0, 0, 0))
    for r, name in enumerate(names):
        tint, good, bad = FACES[name]
        paint(img, face(tint, good), 0, r)
        paint(img, face(tint, bad), 1, r)
    img.save(SHEET)
    json.dump({'size': N, 'columns': ['good', 'bad'], 'rows': {n: i for i, n in enumerate(names)}}, open(MANIFEST, 'w'), indent=1)
    print('faces: %d personalities -> %s' % (len(names), SHEET))
    if preview:
        from PIL import ImageDraw, ImageFont
        s, per = 6, 7
        cw, ch = 2 * N * s + 3 * s + 10, N * s + 34
        sheet = Image.new('RGB', (per * cw + 10, ((len(names) + per - 1) // per) * ch + 10), '#1b5e20')
        dr = ImageDraw.Draw(sheet)
        try:
            font = ImageFont.truetype('/System/Library/Fonts/Menlo.ttc', 13)
        except Exception:
            font = None
        for i, name in enumerate(names):
            tint, good, bad = FACES[name]
            x0, y0 = 10 + (i % per) * cw, 10 + (i // per) * ch
            dr.text((x0, y0), name, fill='#fde68a', font=font)
            for j, spec in enumerate((good, bad)):
                tile = Image.new('RGBA', (N * s, N * s), (0, 0, 0, 0))
                paint(tile, face(tint, spec), 0, 0, s)
                sheet.paste(tile, (x0 + j * (N * s + s), y0 + 18), tile)
        sheet.save(preview)
        print('preview ->', preview)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--preview') + 1] if '--preview' in sys.argv else None)
