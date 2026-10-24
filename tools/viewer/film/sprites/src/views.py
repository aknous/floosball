"""The run seen from the front and from behind: rows for a man running toward the camera or away from it.

    python3 tools/viewer/film/sprites/src/views.py          (from the repo root; rewrites only these rows)

⚠️ THE SHEET WAS ALL PROFILE (owner, 2026-10-24: *"we need to have another sprite for when players are running toward and
away from the camera, because it just looks like the RB is looking back at the QB"*). Every frame faces right and the page
mirrors it, so a back running straight across the field was drawn side-on, his facemask pointing up or down the field. These
rows are drawn in the rig's KEY colours (`rig.js`) and outline, 32 x 32 on the anchor (16, 30), symmetric about x 15.5 so a
mirror keeps him in place, and appended to players.png / players.json -- the frames already there are not touched. Draw over
them like any other row. The page uses them while his facing is mostly across the field (`film_views.html`, `VIEW_ACROSS`).
"""
import json
import pathlib

from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
SHEET = HERE.parent / 'players.png'
MANIFEST = HERE.parent / 'players.json'
KEY = {'H': '#ff0000', 'h': '#ff8080', 'Y': '#ffff00', 'J': '#00ff00', 'j': '#008000', 'T': '#ff8000', 'P': '#0000ff',
       'p': '#000080', 'S': '#00ffff', 's': '#008080', 'K': '#ff00ff', 'k': '#800080', '#': '#0b1220', 'm': '#94a3b8',
       'n': '#5b6577', 'c': '#111827', 'b': '#7a3d14', 'l': '#f8fafc'}
N = 32
ROWS = ['runToward', 'runAway', 'runTowardCarry', 'runAwayCarry']


class Cell:
    """A 32 x 32 frame built from parts back to front; each part is outlined where it meets empty space or a part
    listed in `over` (the line between an arm and the body)."""

    def __init__(self):
        self.g = [[None] * N for _ in range(N)]          # (char, group) or None

    def part(self, pixels, group, over=()):
        pix = {(x, y): ch for x, y, ch in pixels if 0 <= x < N and 0 <= y < N}
        for (x, y) in pix:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                X, Y = x + dx, y + dy
                if not (0 <= X < N and 0 <= Y < N) or (X, Y) in pix:
                    continue
                c = self.g[Y][X]
                if c is None or c[1] in over:
                    self.g[Y][X] = ('#', group)
        for (x, y), ch in pix.items():
            self.g[y][x] = (ch, group)

    def mirrored(self):
        out = Cell()
        out.g = [list(reversed(row)) for row in self.g]
        return out


def rect(x, y, w, h, ch):
    return [(x + i, y + j, ch) for j in range(h) for i in range(w)]


def helmet(front, b, sx=0):
    """The helmet, front (facemask) or back (the stripe down it)."""
    px = rect(13, 4 + b, 6, 1, 'H') + rect(12, 5 + b, 8, 5, 'H') + rect(13, 10 + b, 6, 1, 'H')
    px += [(15, 4 + b, 'Y'), (16, 4 + b, 'Y'), (15, 5 + b, 'Y'), (16, 5 + b, 'Y'), (15, 6 + b, 'Y'), (16, 6 + b, 'Y'),
           (13, 5 + b, 'h'), (13, 6 + b, 'h'), (14, 5 + b, 'h')]
    if front:
        # ⚠️ ONE BAR, LIKE THE PROFILES (owner, 2026-10-24: *"they all are supposed to have just a single bar facemask like a
        # kicker"*): the face, the bar across it at the mouth, the chin below
        px += rect(14, 7 + b, 4, 2, 'K') + [(14, 7 + b, '#'), (17, 7 + b, '#')]       # the face, the eyes
        px += rect(13, 9 + b, 6, 1, 'm')                                                # the bar, from side to side
        px += rect(14, 10 + b, 4, 1, 'K') + [(14, 10 + b, 'k'), (17, 10 + b, 'k')]     # the chin
    else:
        px += [(15, y + b, 'Y') for y in range(7, 10)] + [(16, y + b, 'Y') for y in range(7, 10)]
        px += rect(14, 10 + b, 4, 1, 'H') + [(15, 11 + b, 'K'), (16, 11 + b, 'K')]    # the back of the neck
    return [(x + sx, y, ch) for x, y, ch in px]


def torso(front, b, sx=0):
    px = rect(11, 11 + b, 10, 1, 'J') + [(14, 11 + b, 'T'), (15, 11 + b, 'T'), (16, 11 + b, 'T'), (17, 11 + b, 'T')]
    px += rect(10, 12 + b, 12, 2, 'J') + [(10, 12 + b, 'j'), (21, 12 + b, 'j'), (21, 13 + b, 'j')]
    px += rect(11, 14 + b, 10, 1, 'J') + rect(12, 15 + b, 8, 4, 'J')
    px += [(19, y + b, 'j') for y in range(14, 19)] + [(18, y + b, 'j') for y in range(16, 19)]
    px += rect(12, 19 + b, 8, 1, 'T')                                                   # the belt
    # the number: two digits, bigger on the back
    if front:
        digits = [(14, 14), (15, 14), (17, 14), (15, 15), (17, 15), (14, 16), (15, 16), (17, 16)]
    else:
        digits = [(13, 13), (14, 13), (15, 13), (17, 13), (18, 13), (14, 14), (18, 14), (14, 15), (17, 15),
                  (13, 16), (14, 16), (15, 16), (17, 16)]
    px += [(x, y + b, 'T') for x, y in digits]
    return [(x + sx, y, ch) for x, y, ch in px]


def leg(side, lift, b):
    """One leg, on the screen's left (-1) or right (+1): lift 0 planted, 1 half up, 2 knee high -- the thigh comes at the
    camera, so the leg reads short and the foot hangs off the ground."""
    x0 = 12 if side < 0 else 16
    out = 0 if side < 0 else 3                                                          # his outside edge
    px = rect(x0, 20 + b, 4, 2, 'P') + [(x0 + out, 20 + b, 'p'), (x0 + out, 21 + b, 'p')]
    lx = x0 + (1 if side < 0 else 0)
    if lift == 2:
        px += rect(x0, 22 + b, 4, 2, 'P') + [(x0 + out, 22 + b, 'p')]                   # the knee, coming at us
        px += rect(lx, 24 + b, 3, 2, 'S') + [(lx, 25 + b, 'T'), (lx + 1, 25 + b, 'T'), (lx + 2, 25 + b, 'T')]
        px += rect(lx, 26 + b, 3, 1, 'c') + rect(x0, 27 + b, 4, 1, 'c')                  # the sole, off the ground
        return px
    knee, foot = (25, 30) if lift == 0 else (24, 29)
    px += rect(lx, 22 + b, 3, knee - 21 - b, 'P')
    px += [(lx + (0 if side < 0 else 2), y, 'p') for y in range(22 + b, knee + 1)]
    px += rect(lx, knee + 1, 3, foot - 2 - knee, 'S') + rect(lx, knee + 2, 3, 1, 'T')
    px += [(lx + (0 if side < 0 else 2), knee + 1, 's')]
    px += rect(lx - 1 if side < 0 else lx, foot - 1, 4, 2, 'c')
    return px


def arm(side, forward, b, sx=0, carry=False):
    """One arm, on the screen's left (-1) or right (+1): forward (pumped up, the hand at his chest) or back (swung down
    and behind him); carrying, bent with the ball under it."""
    x = (9 if side < 0 else 22) + sx
    inner = 1 if side < 0 else -1
    px = rect(x, 12 + b, 1, 3, 'J') + [(x + inner, 12 + b, 'J')]                         # the sleeve off the pad
    if carry:
        px += rect(x, 15 + b, 1, 2, 'K') + [(x + inner, 17 + b, 'K'), (x + 2 * inner, 17 + b, 'K')]
    elif forward:
        px += [(x, 15 + b, 'K'), (x + inner, 15 + b, 'K'), (x + 2 * inner, 14 + b, 'K'), (x + 3 * inner, 14 + b, 'K'),
               (x + 3 * inner, 13 + b, 'k')]
    else:
        px += rect(x, 15 + b, 1, 3, 'K') + [(x - inner, 18 + b, 'K'), (x - inner, 19 + b, 'k')]
    return px


def ball(front, side, b, sx=0):
    """The carried ball, under the arm on `side`: the front view sees it, the back view a sliver of it."""
    if front:
        x = (18 if side > 0 else 11) + sx
        return rect(x, 15 + b, 3, 2, 'b') + [(x + 1, 15 + b, 'l')]
    x = (22 if side > 0 else 9) + sx
    return [(x, 16 + b, 'b'), (x, 15 + b, 'b')]


def frame(front, rLift, lLift, bob, carry):
    """A frame, given his right and left legs' lift. From the front his right leg is on the screen's left; from behind,
    on its right. The arm opposite the knee that is up comes forward, and he sways over the foot that is down."""
    sl, sr = (rLift, lLift) if front else (lLift, rLift)                                # the screen's left and right legs
    fwdSide = 1 if sl > sr else -1 if sr > sl else 0                                    # the arm across from the knee up
    sx = (1 if sl > sr else -1) if (max(sl, sr) == 2) else 0                           # over the planted foot
    carrySide = 1
    c = Cell()
    for side in (-1, 1):
        if not (carry and side == carrySide) and side != fwdSide:
            c.part(arm(side, False, bob, sx), 'armB')
    c.part(leg(-1, sl, bob), 'legL')
    c.part(leg(1, sr, bob), 'legR', over=('legL',))
    c.part(torso(front, bob, sx), 'body', over=('armB',))
    c.part(helmet(front, bob, sx), 'head', over=('body',))
    for side in (-1, 1):
        if carry and side == carrySide:
            c.part(arm(side, False, bob, sx, carry=True), 'armC', over=('body',))
        elif side == fwdSide:
            c.part(arm(side, True, bob, sx), 'armF', over=('body',))
    if carry:
        c.part(ball(front, carrySide, bob, sx), 'ball', over=('body', 'armC'))
    return c


def cycle(front, carry):
    # (his right leg's lift, his left's, bob): plant, knee up, both off the ground, then the other side
    poses = [(1, 0, 0), (2, 0, -1), (2, 0, -1), (1, 1, 0), (0, 1, 0), (0, 2, -1), (0, 2, -1), (1, 1, 0)]
    return [frame(front, r, l, b, carry) for r, l, b in poses]


def paint(img, cell, col, row):
    px = img.load()
    for y in range(N):
        for x in range(N):
            v = cell.g[y][x]
            h = KEY[v[0]] if v else None
            px[col * N + x, row * N + y] = (int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16), 255) if h else (0, 0, 0, 0)


def main():
    man = json.load(open(MANIFEST))
    anims = [a for a in man['animations'] if a['name'] not in ROWS]
    run = next(a for a in anims if a['name'] == 'run')
    sheet = Image.open(SHEET).convert('RGBA')
    first = max(a['row'] for a in anims) + 1
    h = (first + len(ROWS)) * N
    out = Image.new('RGBA', (max(sheet.width, 8 * N), h), (0, 0, 0, 0))
    out.paste(sheet.crop((0, 0, sheet.width, first * N)), (0, 0))
    for i, name in enumerate(ROWS):
        frames = cycle(front='Toward' in name, carry=name.endswith('Carry'))
        for j, cell in enumerate(frames):
            paint(out, cell, j, first + i)
        anims.append({'name': name, 'row': first + i, 'frames': len(frames), 'fps': run.get('fps', 18)})
    out.save(SHEET)
    man['animations'] = anims
    json.dump(man, open(MANIFEST, 'w'), indent=2)
    print('rows %s at %d-%d; sheet %dx%d' % (', '.join(ROWS), first, first + len(ROWS) - 1, out.width, out.height))


if __name__ == '__main__':
    main()
