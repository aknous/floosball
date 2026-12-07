"""The run, the jog and the walk seen from the front and from behind: rows for a man coming at the camera or going away.

    python3 tools/viewer/film/sprites/src/views.py          (from the repo root; rewrites only these rows)

⚠️ THE SHEET WAS ALL PROFILE (owner, 2026-10-24: *"we need to have another sprite for when players are running toward and
away from the camera, because it just looks like the RB is looking back at the QB"*). Every frame faces right and the page
mirrors it, so a back running straight across the field was drawn side-on, his facemask pointing up or down the field. These
rows are drawn in the rig's KEY colours (`rig.js`) and outline, 32 x 32 on the anchor (16, 30), symmetric about x 15.5 so a
mirror keeps him in place, and redrawn in place in players.png / players.json (appended if missing) -- other rows are not touched. Draw over
them like any other row. The page uses them while his facing is mostly across the field (`film_views.html`, `VIEW_ACROSS`).

⚠️ THE SPIN ROW IS WRITTEN HERE TOO (owner, 2026-11-18). A spin was four profile frames with the arms opening and closing:
nothing turned. It is now side, back, other side, front -- the rig's two profile halves (`rig.js` `spin`: the plant, and the
step through, mirrored here about the anchor to face the other way) with a back view and a front view from this file between
them, all four at one height and with the ball tucked. Needs node, for the rig's frames. `rig_rows.py` refuses the row.

⚠️ THE JOG AND THE WALK HAVE THEIR OWN FRONT AND BACK ROWS (owner, 2026-11-19: *"weren't there some sprites that you thought
could be added? like walking and jogging towards and away from camera?"*, and of the mock-up, *"I think it looks right"*).
Only the run had these views, so a man jogging across the field pumped his knees at a sprint and a man walking across it
was drawn side-on. `GAITS` below: the jog's knee comes up half as far as the run's, so the shin still shows, with the
elbows bent and no sway; the walk's feet leave the ground by a pixel, the body rises a pixel as one leg passes the other,
and the arms hang and swing. The run's own rows are drawn as before (`cycle`).
"""
import json
import re
import pathlib
import subprocess

from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
SHEET = HERE.parent / 'players.png'
MANIFEST = HERE.parent / 'players.json'
KEY = {'H': '#ff0000', 'h': '#ff8080', 'Y': '#ffff00', 'J': '#00ff00', 'j': '#008000', 'T': '#ff8000', 'P': '#0000ff',
       'p': '#000080', 'S': '#00ffff', 's': '#008080', 'K': '#ff00ff', 'k': '#800080', '#': '#0b1220', 'm': '#94a3b8',
       'n': '#5b6577', 'c': '#111827', 'b': '#7a3d14', 'l': '#f8fafc', 'Q': '#ff0080', 'e': '#800000',
       'B': '#9a5427', 'D': '#4a240e'}        # B, D: the carried ball's light and dark, in the rig's frames
N = 32
# ⚠️ A SEAM INSIDE THE FIGURE IS THE DARK OF WHAT IT CROSSES, NOT BLACK (owner, 2026-10-30: *"the face on and facing away
# sprites have weird black splotches"*). Outlining every part in black where it overlaps the one under it put a 6-px black
# bar across the collar under the chin and black blocks where an arm crosses the jersey; the profiles' own seams are one
# dark pixel. Over empty space the outline stays black (the page shades it, `shadeEdges`).
SEAM = {'J': 'j', 'j': 'j', 'P': 'p', 'p': 'p', 'S': 's', 's': 's', 'K': 'k', 'k': 'k', 'H': 'H', 'e': 'e', 'T': 'T', 'Q': 'Q'}
VIEW_ROWS = ['runToward', 'runAway', 'runTowardCarry', 'runAwayCarry',
             'jogToward', 'jogAway', 'jogTowardCarry', 'jogAwayCarry', 'walkToward', 'walkAway', 'standToward', 'standAway']
HEAD_ROWS = [b + 'Look' + l for b in VIEW_ROWS for l in ('Right', 'Left')]   # the same bodies with a turned head (`head`)
ROWS = VIEW_ROWS[:4] + ['spin'] + VIEW_ROWS[4:] + HEAD_ROWS + ['blockToward', 'blockAway', 'throwToward', 'throwAway',
                                                                'diveToward', 'diveAway', 'downToward', 'downAway']


class Cell:
    """A 32 x 32 frame built from parts back to front; each part is outlined where it meets empty space or a part
    listed in `over` (the line between an arm and the body)."""

    def __init__(self):
        self.g = [[None] * N for _ in range(N)]          # (char, group) or None

    def part(self, pixels, group, over=(), bare=''):
        pix = {(x, y): ch for x, y, ch in pixels if 0 <= x < N and 0 <= y < N}
        for (x, y) in pix:
            if pix[(x, y)] in bare:                      # the face and the bar in profile throw no outline (`rig.js` FACE_BARE)
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                X, Y = x + dx, y + dy
                if not (0 <= X < N and 0 <= Y < N) or (X, Y) in pix:
                    continue
                c = self.g[Y][X]
                if c is None:
                    self.g[Y][X] = ('#', group)
                elif c[1] in over and c[0] != '#':
                    self.g[Y][X] = (SEAM.get(c[0], '#'), c[1])
        for (x, y), ch in pix.items():
            self.g[y][x] = (ch, group)

    def mirrored(self):
        out = Cell()
        out.g = [list(reversed(row)) for row in self.g]
        return out


def creases(cell):
    """⚠️ NO BLACK LINE BETWEEN THE ARM AND THE BODY (owner, 2026-11-19: *"theres still the black border between the arms and
    body. it doesnt look terrible"*, and of the softened mock-up, *"yes that looks good"*). The forearm hangs a pixel off
    the waist and both throw an outline into the gap, which the page does not shade (it shades only what touches the grass),
    so a near-black bar ran down each side of the jersey: starkest on a road white. As in the profiles (`rig.js`,
    `creases`): an outline pixel that touches no empty cell and does touch the jersey -- or the jersey's own trim, the belt
    -- is no longer outline. One beside the helmet or the mask is left; from the second pass on, so is one beside the ball
    or the pants. The eyes touch no jersey.

    ⚠️ BESIDE AN ARM THE LINE IS THE ARM'S SHADOW TONE, NOT THE JERSEY'S (owner, 2026-11-19). The jersey's shadow was tried
    first and on a road white, where it is a light grey, the line read as more jersey: *"it just makes the player look
    wider in the midsection because the outline just looks like an extension of the jersey"*. Offered a deeper grey on pale
    jerseys or the skin's shadow, he chose the skin's: *"I actually think B looks best, the arms are a better size"*. So a
    changed pixel that touches skin, or is joined to one that does, is `k`: the inside of the arm in shade, which leaves
    the body its own width and gives the 1-px forearm some weight. One that touches no skin (under a sleeve, above the
    carried ball) stays the jersey's shadow tone, as in the profiles."""
    g = [row[:] for row in cell.g]
    jersey = lambda v: v is not None and v[0] in 'Jj'
    for n in range(4):
        at = lambda x, y: g[y][x] if 0 <= x < N and 0 <= y < N else None
        out, changed = [row[:] for row in g], 0
        for y in range(N):
            for x in range(N):
                v = g[y][x]
                if v is None or v[0] != '#':
                    continue
                around = [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
                nb = [at(X, Y) for X, Y in around]
                if any(c is None for c in nb) or any(c[0] in 'HhemnY' for c in nb):
                    continue
                if n and any(c[0] in 'BDblPpQ' for c in nb):
                    continue
                trim = not n and any(at(X, Y)[0] == 'T' and any(jersey(at(X + i, Y + j)) for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                                     for X, Y in around)
                if any(jersey(c) for c in nb) or trim:
                    out[y][x] = ('j', v[1]); changed += 1
        g = out
        if not changed:
            break
    turned = {(x, y) for y in range(N) for x in range(N) if g[y][x] != cell.g[y][x]}
    skin = lambda x, y: 0 <= x < N and 0 <= y < N and g[y][x] is not None and g[y][x][0] in 'Kk' and (x, y) not in turned
    arm = {p for p in turned if any(skin(p[0] + i, p[1] + j) for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1)))}
    todo = list(arm)
    while todo:                                                           # the rest of the same line
        x, y = todo.pop()
        for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if q in turned and q not in arm:
                arm.add(q); todo.append(q)
    for x, y in arm:
        g[y][x] = ('k', g[y][x][1])
    done = Cell(); done.g = g
    return done


def rect(x, y, w, h, ch):
    return [(x + i, y + j, ch) for j in range(h) for i in range(w)]


# ⚠️ THE HEAD TURNS ON THE BODY (owner, 2026-11-19; `rig.js` `helmet`). A row named with a `Look` suffix
# (`runTowardLookRight`, `standAwayLookLeft`, ...) is the same front or back body with the profile helmet on it, turned to
# the screen's right or left: a man running across the field with his eyes up or down it. `LOOK` is set by `rowFrames`.
# The profile shell is the rig's (`rig.js` SHELL), its face and bar with no outline, over the same neck.
SHELL = ['..HHHH...', '.HhlhHHH.', 'HHhHHHHH.', 'HHhHHK#K.', 'eHHnHKKK.', 'eeHHnmmmm', '.eeHHkK..']
LOOK = ''


def profileHead(b, sx, left):
    rows = [r[::-1] for r in SHELL] if left else SHELL
    x0 = 11 if left else 12
    return [(x0 + i + sx, 4 + b + j, ch) for j, r in enumerate(rows) for i, ch in enumerate(r) if ch != '.']


def head(front, b, sx=0):
    """The helmet as `LOOK` turns it: the front or back view's, or the profile's to one side."""
    if LOOK in ('Right', 'Left'):
        return profileHead(b, sx, LOOK == 'Left')
    return helmet(front, b, sx)


def helmet(front, b, sx=0):
    """The helmet, front (facemask) or back (the stripe down it)."""
    px = rect(13, 4 + b, 6, 1, 'H') + rect(12, 5 + b, 8, 5, 'H') + rect(13, 10 + b, 6, 1, 'H')
    px += [(15, 4 + b, 'Y'), (16, 4 + b, 'Y'), (15, 5 + b, 'Y'), (16, 5 + b, 'Y'), (15, 6 + b, 'Y'), (16, 6 + b, 'Y'),
           (13, 5 + b, 'h'), (13, 6 + b, 'h'), (14, 5 + b, 'h')]
    px += [(19, 8 + b, 'e'), (19, 9 + b, 'e'), (18, 10 + b, 'e')]                       # the shell in shadow, away from the light (`helmetDark`)
    if front:
        # ⚠️ ONE BAR, LIKE THE PROFILES (owner, 2026-10-24: *"they all are supposed to have just a single bar facemask like a
        # kicker"*): the face, the bar across it at the mouth, the chin below
        # ⚠️ THE OPENING IS SIX WIDE (owner, 2026-11-28: *"the face on sprite helmet face opening looks a bit too narrow"*):
        # it was four inside an eight-wide shell; now the shell is a pixel each side of the face, the eyes where they were,
        # the cheeks either side of them. The jaw keeps the shell either side of the chin (owner: with it gone the corners
        # went dark, *"they look like ears almost"*)
        px += rect(13, 7 + b, 6, 2, 'K') + [(14, 7 + b, '#'), (17, 7 + b, '#')]       # the face, the eyes
        px += rect(13, 9 + b, 6, 1, 'm')                                                # the bar, from side to side
        px += rect(14, 10 + b, 4, 1, 'K') + [(14, 10 + b, 'k'), (17, 10 + b, 'k')]     # the chin, the shell's jaw either side
    else:
        px += [(15, y + b, 'Y') for y in range(7, 10)] + [(16, y + b, 'Y') for y in range(7, 10)]
        px += rect(14, 10 + b, 4, 1, 'H') + [(15, 11 + b, 'K'), (16, 11 + b, 'K')]    # the back of the neck
    return [(x + sx, y, ch) for x, y, ch in px]


def torso(front, b, sx=0):
    px = rect(11, 11 + b, 10, 1, 'J') + [(14, 11 + b, 'T'), (15, 11 + b, 'T'), (16, 11 + b, 'T'), (17, 11 + b, 'T')]
    px += rect(10, 12 + b, 12, 2, 'J') + [(10, 12 + b, 'j'), (21, 12 + b, 'j'), (21, 13 + b, 'j')]
    if front:
        # ⚠️ THE FRONT COLLAR IS A V, NOT A LINE (owner, 2026-11-19, to match the profile's hook: there he liked the neckline's
        # colour but *"my issue with it is that its just a straight line"*). The trim comes down each side of the throat and
        # meets a row lower, with the neck in shadow between. From behind the collar is already broken by the neck, and a
        # row lower it would run into the number.
        px += [(15, 11 + b, 'k'), (16, 11 + b, 'k'), (15, 12 + b, 'T'), (16, 12 + b, 'T')]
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
    px = rect(x0, 20 + b, 4, 2, 'P') + [(x0 + out, 20 + b, 'Q'), (x0 + out, 21 + b, 'Q')]   # the piping, up the outside
    lx = x0 + (1 if side < 0 else 0)
    if lift == 2:
        px += rect(x0, 22 + b, 4, 2, 'P') + [(x0 + out, 22 + b, 'Q')]                   # the knee, coming at us
        px += rect(lx, 24 + b, 3, 2, 'S') + [(lx, 25 + b, 'T'), (lx + 1, 25 + b, 'T'), (lx + 2, 25 + b, 'T')]
        px += rect(lx, 26 + b, 3, 1, 'c') + rect(x0, 27 + b, 4, 1, 'c')                  # the sole, off the ground
        return px
    knee, foot = (25, 30) if lift == 0 else (24, 29)
    px += rect(lx, 22 + b, 3, knee - 21 - b, 'P')
    px += [(lx + (0 if side < 0 else 2), y, 'Q') for y in range(22 + b, knee + 1)]
    px += rect(lx, knee + 1, 3, foot - 2 - knee, 'S') + rect(lx, knee + 2, 3, 1, 'T')
    px += [(lx + (0 if side < 0 else 2), knee + 1, 's')]
    px += rect(lx - 1 if side < 0 else lx, foot - 1, 4, 2, 'c')
    return px


def arm(side, forward, b, sx=0, carry=False):
    """One arm, on the screen's left (-1) or right (+1): forward (pumped up, the hand at his chest) or back (swung down
    and behind him); carrying, bent with the ball under it."""
    x = (9 if side < 0 else 22) + sx
    inner = 1 if side < 0 else -1
    # the sleeve off the pad: the jersey, ending in a trim cuff, as the profiles' are (rig.js v3; owner, 2026-11-18)
    px = rect(x, 12 + b, 1, 2, 'J') + [(x + inner, 12 + b, 'J'), (x, 14 + b, 'T')]
    if carry:
        px += rect(x, 15 + b, 1, 2, 'K') + [(x + inner, 17 + b, 'K'), (x + 2 * inner, 17 + b, 'K')]
    elif forward:
        px += [(x, 15 + b, 'K'), (x + inner, 15 + b, 'K'), (x + 2 * inner, 14 + b, 'K'), (x + 3 * inner, 14 + b, 'K'),
               (x + 3 * inner, 13 + b, 'k')]
    else:
        # the forearm hangs a pixel in, so one seam (not two outlines) lies between it and the narrower waist
        px += rect(x + inner, 15 + b, 1, 3, 'K') + [(x, 18 + b, 'K'), (x, 19 + b, 'k')]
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
    c.part(head(front, bob, sx), 'head', over=('body',), bare='Kkm' if LOOK else '')
    for side in (-1, 1):
        if carry and side == carrySide:
            c.part(arm(side, False, bob, sx, carry=True), 'armC', over=('body',))
        elif side == fwdSide:
            c.part(arm(side, True, bob, sx), 'armF', over=('body',))
    if carry:
        c.part(ball(front, carrySide, bob, sx), 'ball', over=('body', 'armC'))
    return creases(c)


def cycle(front, carry):
    # (his right leg's lift, his left's, bob): plant, knee up, both off the ground, then the other side
    # ⚠️ NO TWO FRAMES ALIKE (the audit, 2026-11-18): frames 1-2 and 5-6 were the same picture, so the cycle had six real
    # frames and hung for one each stride. The knee now comes up before the body rises on it.
    poses = [(1, 0, 0), (2, 0, 0), (2, 0, -1), (1, 1, 0), (0, 1, 0), (0, 2, 0), (0, 2, -1), (1, 1, 0)]
    return [frame(front, r, l, b, carry) for r, l, b in poses]


def gaitLeg(side, lift, b):
    """`leg`, with one more height: 'j', the jog's knee -- up, but the shin still shows (the run's knee hides it)."""
    if lift != 'j':
        return leg(side, lift, b)
    x0 = 12 if side < 0 else 16
    out = 0 if side < 0 else 3
    px = rect(x0, 20 + b, 4, 2, 'P') + [(x0 + out, 20 + b, 'Q'), (x0 + out, 21 + b, 'Q')]
    lx = x0 + (1 if side < 0 else 0)
    knee, foot = 23, 28
    px += rect(lx, 22 + b, 3, knee - 21 - b, 'P')
    px += [(lx + (0 if side < 0 else 2), y, 'Q') for y in range(22 + b, knee + 1)]
    px += rect(lx, knee + 1, 3, foot - 2 - knee, 'S') + rect(lx, knee + 2, 3, 1, 'T')
    px += [(lx + (0 if side < 0 else 2), knee + 1, 's')]
    px += rect(lx - 1 if side < 0 else lx, foot - 1, 4, 2, 'c')
    return px


def gaitArm(side, pose, b):
    """An arm by pose: 'hang' (straight down), 'swingF' / 'swingB' (the walk: a little short coming at us, a little long
    going back), 'pumpF' / 'pumpB' (the jog: the elbow bent, the hand at the belly or the elbow drawn back), 'carry'. The
    forearm hangs a pixel in, as the run's back arm does, so one seam lies between it and the waist."""
    x = 9 if side < 0 else 22
    inner = 1 if side < 0 else -1
    px = rect(x, 12 + b, 1, 2, 'J') + [(x + inner, 12 + b, 'J'), (x, 14 + b, 'T')]
    if pose == 'hang':
        px += rect(x + inner, 15 + b, 1, 3, 'K') + [(x + inner, 18 + b, 'k')]
    elif pose == 'swingF':
        px += rect(x + inner, 15 + b, 1, 2, 'K') + [(x + inner, 17 + b, 'k')]
    elif pose == 'swingB':
        px += rect(x + inner, 15 + b, 1, 3, 'K') + [(x, 18 + b, 'K'), (x, 19 + b, 'k')]
    elif pose == 'pumpF':
        px += [(x, 15 + b, 'K'), (x, 16 + b, 'K'), (x + inner, 16 + b, 'K'), (x + 2 * inner, 16 + b, 'K'), (x + 2 * inner, 15 + b, 'k')]
    elif pose == 'pumpB':
        px += [(x, 15 + b, 'K'), (x + inner, 16 + b, 'K'), (x + inner, 17 + b, 'k')]
    elif pose == 'carry':
        px += rect(x, 15 + b, 1, 2, 'K') + [(x + inner, 17 + b, 'K'), (x + 2 * inner, 17 + b, 'K')]
    return px


def gaitFrame(front, rLift, lLift, bob, rArm, lArm, carry=False):
    """A jog or walk frame from his right and left legs' lift and his right and left arms' pose. From the front his right
    side is on the screen's left. An arm in front of the body ('pumpF', 'carry') is drawn over it; the others behind.
    Carrying, the ball is under the arm on the screen's right, as in the run's carry rows."""
    sl, sr = (rLift, lLift) if front else (lLift, rLift)
    al, ar = (rArm, lArm) if front else (lArm, rArm)
    if carry:
        ar = 'carry'
    over = ('pumpF', 'carry')
    c = Cell()
    for side, a in ((-1, al), (1, ar)):
        if a not in over:
            c.part(gaitArm(side, a, bob), 'armB')
    c.part(gaitLeg(-1, sl, bob), 'legL')
    c.part(gaitLeg(1, sr, bob), 'legR', over=('legL',))
    c.part(torso(front, bob), 'body', over=('armB',))
    c.part(head(front, bob), 'head', over=('body',), bare='Kkm' if LOOK else '')
    for side, a in ((-1, al), (1, ar)):
        if a in over:
            c.part(gaitArm(side, a, bob), 'armF', over=('body',))
    if carry:
        c.part(ball(front, 1, bob), 'ball', over=('body', 'armF'))
    return creases(c)


# (his right leg's lift, his left's, bob, his right arm, his left arm): an arm swings with the opposite leg. No two
# frames in a row alike; frames 3 and 7 of the jog (both feet off the ground) are the same picture, half a stride apart.
GAITS = {
    'jog': [(1, 0, 0, 'pumpB', 'pumpF'), ('j', 0, 0, 'pumpB', 'pumpF'), ('j', 0, -1, 'pumpB', 'pumpF'), (1, 1, -1, 'pumpB', 'pumpB'),
            (0, 1, 0, 'pumpF', 'pumpB'), (0, 'j', 0, 'pumpF', 'pumpB'), (0, 'j', -1, 'pumpF', 'pumpB'), (1, 1, -1, 'pumpB', 'pumpB')],
    'walk': [(0, 0, 0, 'swingB', 'swingF'), (0, 1, 0, 'swingB', 'swingF'), (0, 1, -1, 'hang', 'hang'), (0, 1, 0, 'swingF', 'swingB'),
             (0, 0, 0, 'swingF', 'swingB'), (1, 0, 0, 'swingF', 'swingB'), (1, 0, -1, 'hang', 'hang'), (1, 0, 0, 'swingB', 'swingF')],
    # standing: the profile's two frames, the second settled a pixel (owner, 2026-11-19: a man who stopped facing the camera
    # or away from it snapped to a profile; with the walk's views in, the huddle showed it)
    'stand': [(0, 0, 0, 'hang', 'hang'), (0, 0, 1, 'hang', 'hang')],
}


def gait(name, front, carry):
    return [gaitFrame(front, r, l, b, ra, la, carry) for r, l, b, ra, la in GAITS[name]]


# ── celebrations facing the camera (owner, 2026-11-27: a dance *"looking right at the camera"*; the disco and the peace sign
# were tried and dropped the same day). Drawn for the screen's left arm and mirrored for the right (the cell is symmetric
# about x 15.5). Each pose is the sleeve off the pad (jersey, then the trim cuff) and the bare arm to the hand.
def _celebArmPath(pose):
    """The screen-left arm's pixels for a celebration pose, with b = 0."""
    if pose == 'up':                         # straight up beside the helmet
        return rect(9, 10, 2, 2, 'J') + rect(9, 9, 2, 1, 'T') + rect(9, 4, 2, 5, 'K') + [(9, 4, 'k')] + rect(9, 2, 2, 2, 'K')
    if pose == 'pump':                       # bent, the hand at the belly (the jog's forward arm)
        return [(9, 12, 'J'), (9, 13, 'J'), (10, 12, 'J'), (9, 14, 'T'), (9, 15, 'K'), (9, 16, 'K'), (10, 16, 'K'), (11, 16, 'K'), (11, 15, 'k')]
    if pose == 'robotUp':                    # the robot: the upper arm out level, the forearm straight up, a fist
        return ([(9, 12, 'J'), (8, 12, 'J'), (7, 12, 'T'), (6, 12, 'K'), (5, 12, 'K')]
                + [(5, y, 'K') for y in range(8, 12)] + [(6, y, 'k') for y in range(9, 12)] + rect(5, 7, 2, 1, 'K'))
    if pose == 'robotDown':                  # the upper arm out level, the forearm straight down
        return ([(9, 12, 'J'), (8, 12, 'J'), (7, 12, 'T'), (6, 12, 'K'), (5, 12, 'K')]
                + [(5, y, 'K') for y in range(13, 17)] + [(6, y, 'k') for y in range(13, 16)] + rect(5, 17, 2, 1, 'K'))
    if pose == 'wingUp':                     # the chicken: the elbow flapped up and out, the hand tucked at the armpit
        return [(9, 12, 'J'), (8, 11, 'J'), (7, 10, 'T'), (6, 9, 'K'), (5, 9, 'K'), (6, 10, 'K'), (7, 11, 'K'), (8, 12, 'K'), (9, 13, 'K'), (10, 13, 'K')]
    if pose == 'wingDown':                   # the elbow down by his side, the hand still at the armpit
        return [(9, 12, 'J'), (8, 13, 'J'), (7, 14, 'T'), (7, 15, 'K'), (6, 15, 'K'), (7, 16, 'k'), (8, 15, 'K'), (9, 14, 'K'), (10, 13, 'K')]
    raise ValueError(pose)


def celebArm(side, pose, b, sx=0):
    px = _celebArmPath(pose)
    if side > 0:
        px = [(31 - x, y, ch) for x, y, ch in px]
    return [(x + sx, y + b, ch) for x, y, ch in px]


# (screen-left arm, screen-right arm, screen-left leg's lift, screen-right's, bob, sway). Candidates for the owner to pick.
CELEBS = {
    # the robot: arms locked at right angles, one forearm up and one down, swapping, with a stiff bob
    'robot': [('robotUp', 'robotDown', 0, 0, 0, 0), ('robotUp', 'robotDown', 0, 0, 1, 0),
              ('robotDown', 'robotUp', 0, 0, 0, 0), ('robotDown', 'robotUp', 0, 0, 1, 0)],
    # the chicken: elbows flapping, a knee coming up on the flap, sinking between
    'chicken': [('wingUp', 'wingUp', 1, 0, 0, 0), ('wingDown', 'wingDown', 0, 0, 1, 0),
                ('wingUp', 'wingUp', 0, 1, 0, 0), ('wingDown', 'wingDown', 0, 0, 1, 0)],
    # the shuffle: a step to one side and back, the other side and back, arms pumping, then a hop with both arms up
    'shuffle': [('pump', 'pump', 1, 0, 0, -1), ('pump', 'pump', 0, 0, 1, -1), ('pump', 'pump', 0, 1, 0, 1),
                ('pump', 'pump', 0, 0, 1, 1), ('pump', 'pump', 1, 0, 0, -1), ('pump', 'pump', 0, 1, 0, 1), ('up', 'up', 2, 2, -1, 0)],
}
CROSSING = ('pump',)                         # an arm drawn over the body; the rest behind it


def celebration(name, front=True):
    out = []
    for al, ar, ll, lr, b, sx in CELEBS[name]:
        c = Cell()
        for side, a in ((-1, al), (1, ar)):
            if a not in CROSSING:
                c.part(celebArm(side, a, b, sx), 'armB')
        c.part(leg(-1, ll, b), 'legL')
        c.part(leg(1, lr, b), 'legR', over=('legL',))
        c.part(torso(front, b, sx), 'body', over=('armB',))
        c.part(head(front, b, sx), 'head', over=('body', 'armB'))
        for side, a in ((-1, al), (1, ar)):
            if a in CROSSING:
                c.part(celebArm(side, a, b, sx), 'armF', over=('body',))
        out.append(creases(c))
    return out


# ── the block seen from the front and from behind (owner, 2026-11-29: *"there are a lot of weird instances where a player
# is facing the wrong way while grappling"*): a blocker, or a man with hold of the carrier, engaged across the field was
# drawn side-on with everyone round him turned. Sunk into a wide base, knees bent, both hands on his man: from the front
# the hands are on his chest at us, from behind the elbows show either side and the hands are hidden past him. Frame two
# drives: a pixel lower, the hands a pixel higher.
def blockLeg(side, b):
    """A bent leg in a wide base, on the screen's left (-1) or right (+1): the thigh out from the hip, the shin and foot
    set outside it."""
    x0 = 12 if side < 0 else 16
    out = 0 if side < 0 else 3
    px = rect(x0, 20 + b, 4, 2, 'P') + [(x0 + out, 20 + b, 'Q'), (x0 + out, 21 + b, 'Q')]
    tx = x0 - 1 if side < 0 else x0 + 1                                                 # the thigh, splayed out
    px += rect(tx, 22 + b, 4, 2, 'P') + [(tx + (0 if side < 0 else 3), 22 + b, 'Q'), (tx + (0 if side < 0 else 3), 23 + b, 'Q')]
    sx = x0 - 2 if side < 0 else x0 + 3                                                 # the shin, outside the knee
    top = 24 + b
    px += rect(sx, top, 3, 28 - top, 'S') + rect(sx, top + 1, 3, 1, 'T') + [(sx + (0 if side < 0 else 2), top, 's')]
    px += rect(sx - 1 if side < 0 else sx, 28, 4, 2, 'c')
    return px


def blockArm(side, front, b, punch):
    """An arm on his man: from the front, out from the pad and in to a hand on the chest at us; from behind, the elbow
    out and the forearm gone forward past him."""
    x = 9 if side < 0 else 22
    inner = 1 if side < 0 else -1
    px = rect(x, 12 + b, 1, 2, 'J') + [(x + inner, 12 + b, 'J'), (x, 14 + b, 'T')]
    if front:
        hy = 14 + b - punch
        px += [(x, 15 + b, 'K'), (x + inner, 15 + b, 'K'), (x + inner, 16 + b, 'k')]
        hx = 11 if side < 0 else 19
        px += rect(hx, hy, 2, 2, 'K') + [(hx + (1 if side < 0 else 0), hy + 1, 'k')]        # the hand, on his chest
        px += [(x + 2 * inner, hy + 1, 'K')] if punch == 0 else []
    else:
        px += [(x - inner, 15 + b, 'K'), (x, 15 + b, 'K'), (x - inner, 16 + b, 'k')]        # the elbow out to the side
    return px


def blockFrame(front, drive):
    b = 2 + drive
    c = Cell()
    if not front:
        for side in (-1, 1):
            c.part(blockArm(side, False, b, drive), 'armB')
    c.part(blockLeg(-1, b), 'legL')
    c.part(blockLeg(1, b), 'legR', over=('legL',))
    c.part(torso(front, b), 'body', over=('armB',))
    c.part(head(front, b), 'head', over=('body',), bare='Kkm' if LOOK else '')
    if front:
        for side in (-1, 1):
            c.part(blockArm(side, True, b, drive), 'armF', over=('body',))
    return creases(c)


# ── the throw seen from the front and from behind (owner, 2026-12-06: *"I feel like we need a throwing sprite/animation when
# the throw is basically sideways like on screens"*). The throw was profile only, so a pass across the field -- a screen
# to the flat -- was thrown side-on, at a man up or down the screen. Two frames as the profile's: the ball cocked up by
# the helmet in his right hand (drawn), then the release, the arm through and the ball gone. His right arm is on the
# screen's left from the front, on its right from behind. The glove arm points at his man and then pulls down; he steps
# into it on his left foot.
def _throwArmPath(pose):
    """The screen-left throwing arm's pixels with b = 0: 'cock' (up by the helmet, the ball in the hand), 'through' (from
    the front: across his body at us), 'over' (from behind: up and over, away from us)."""
    if pose == 'cock':
        return ([(9, 12, 'J'), (10, 12, 'J'), (9, 11, 'J'), (10, 11, 'J'), (8, 10, 'J'), (9, 10, 'J'), (8, 9, 'T'), (9, 9, 'T')]
                + [(8, 8, 'K'), (9, 8, 'k'), (8, 7, 'K'), (9, 7, 'K'), (8, 6, 'K'), (9, 6, 'K')]
                + [(7, 4, 'b'), (8, 4, 'l'), (9, 4, 'b'), (7, 5, 'b'), (8, 5, 'b'), (9, 5, 'b')])
    if pose == 'through':
        return ([(9, 12, 'J'), (10, 12, 'J'), (9, 13, 'J'), (10, 13, 'J'), (10, 14, 'T'), (11, 14, 'T')]
                + [(11, 15, 'K'), (12, 15, 'K'), (13, 15, 'K'), (14, 15, 'K'), (12, 16, 'k'), (13, 16, 'k'), (14, 14, 'K'), (15, 14, 'K')])
    if pose == 'over':                       # up past the side of the helmet, the hand at its crown, reaching away
        return ([(9, 12, 'J'), (10, 12, 'J'), (9, 11, 'J'), (10, 11, 'J'), (10, 10, 'J'), (10, 9, 'T'), (11, 9, 'T')]
                + [(10, 8, 'K'), (11, 8, 'k'), (10, 7, 'K'), (11, 7, 'K'), (11, 6, 'K'), (11, 5, 'K'), (12, 4, 'K'), (12, 3, 'K')])
    raise ValueError(pose)


def throwArm(side, pose, b):
    px = _throwArmPath(pose)
    if side > 0:
        px = [(31 - x, y, ch) for x, y, ch in px]
    return [(x, y + b, ch) for x, y, ch in px]


def throwFrame(front, release):
    """From the front his right arm is on the screen's left and he steps toward us on his left (the screen's right);
    from behind both are mirrored. Cocked: the glove arm forward at his man; released: the glove arm down."""
    tSide = -1 if front else 1                                                          # the throwing arm's side on the screen
    gSide = -tSide
    lead = 1 if release else 0                                                          # the lead knee, up as he steps
    c = Cell()
    # from behind the arm going over is past his head, so the head is drawn over it; the cocked arm is beside it either way
    behindHead = not front and release
    if behindHead:
        c.part(throwArm(tSide, 'over', 0), 'armT')
    c.part(arm(gSide, not release, 0), 'armB') if not front else None
    c.part(leg(-1, 0 if gSide < 0 else lead, 0), 'legL')
    c.part(leg(1, lead if gSide > 0 else 0, 0), 'legR', over=('legL',))
    c.part(torso(front, 0), 'body', over=('armB', 'armT'))
    c.part(head(front, 0), 'head', over=('body', 'armT'), bare='Kkm' if LOOK else '')
    if front:
        c.part(arm(gSide, not release, 0), 'armF', over=('body',))
    if not behindHead:
        c.part(throwArm(tSide, 'through' if release else 'cock', 0), 'armT2', over=('body', 'head', 'armF'))
    return creases(c)


# ⚠️ A DIVE ACROSS THE FIELD IS SEEN END ON (owner, 2026-12-07: *"we may need a sprite for when a player dives/falls toward
# or away from the camera"*). The dive and the man lying after it were profile only, so a defender laying out up or down the
# field was drawn side-on. Laid out chest down: toward the camera his hands reach at us under the crown of his helmet, his
# back above it and his legs trailing up the screen, the field's depth squashing him to about two thirds of the profile's
# length; away from it his soles are nearest, then his legs and back, and the back of his helmet with his hands reaching on
# past it. `dive*` is in the air, two rows clear of the ground as the profile dive is; `down*` the same man lying on it.
def _limb(pts, w, ch, tip=None, tipCh=None):
    """A limb along `pts` (x, y) pixels, `w` wide across it (to the screen's right), with its last `tip` points in `tipCh`."""
    out = []
    for i, (x, y) in enumerate(pts):
        c = tipCh if (tip and i >= len(pts) - tip) else ch
        out += [(x + k, y, c) for k in range(w)]
    return out


def _diveBody(front, lift):
    """(parts) of a man laid out chest down along the camera's line, `lift` rows off the ground, head up: toward the camera
    his facemask is lowest, his arms reaching past his chin, his shoulders and back above it and his legs trailing up the
    screen to the soles of his cleats; away from it his soles are nearest, then his legs, his back and the back of his helmet,
    his arms reaching past it. The helmets are the run's (`helmet`); the body between is foreshortened, as the field's depth
    is. (Owner, 2026-12-07, of the first tries: *"they look like road kill. the arms are too skinny looking, and the chest in
    the away sprites are too bulbous"*.)"""
    o = -lift
    if front:
        legs = rect(12, 7 + o, 3, 3, 'P') + rect(17, 7 + o, 3, 3, 'P') + rect(15, 9 + o, 2, 1, 'P')
        legs += [(12, y + o, 'Q') for y in range(7, 10)] + [(19, y + o, 'Q') for y in range(7, 10)]
        legs += rect(12, 6 + o, 3, 1, 'S') + rect(17, 6 + o, 3, 1, 'S')
        legs += rect(12, 4 + o, 3, 2, 'c') + rect(17, 4 + o, 3, 2, 'c') + [(13, 4 + o, 'n'), (18, 4 + o, 'n')]   # his soles, up
        body = rect(12, 10 + o, 8, 1, 'T')                                                  # the belt
        body += rect(11, 11 + o, 10, 4, 'J')                                                # his back, the number on it
        body += [(13, 12 + o, 'T'), (14, 12 + o, 'T'), (17, 12 + o, 'T'), (18, 12 + o, 'T'), (14, 13 + o, 'T'), (17, 13 + o, 'T')]
        body += [(20, 12 + o, 'j'), (20, 13 + o, 'j'), (20, 14 + o, 'j')]
        body += rect(10, 15 + o, 12, 3, 'J') + [(21, 15 + o, 'j'), (21, 16 + o, 'j'), (21, 17 + o, 'j')]   # the shoulder pads
        head = [(x, y + o, ch) for x, y, ch in helmet(True, 13)]                            # the facemask, rows 17-24
        arms = []
        for side in (-1, 1):
            x = 9 if side < 0 else 21
            i = 1 if side < 0 else -1
            arms += rect(x, 16 + o, 2, 3, 'J') + [(x, 19 + o, 'T'), (x + 1, 19 + o, 'T')]   # the sleeve, the cuff
            arms += [(x, 20 + o, 'K'), (x + 1, 20 + o, 'K'), (x, 21 + o, 'K'), (x + 1, 21 + o, 'K'),
                     (x + i, 22 + o, 'K'), (x + 1 + i, 22 + o, 'K'), (x + i, 23 + o, 'K'), (x + 1 + i, 23 + o, 'K'),
                     (x + 2 * i, 24 + o, 'K'), (x + 1 + 2 * i, 24 + o, 'k')]             # the forearm in to his hands, under his chin
        parts = [(legs, 'legs', ()), (body, 'body', ('legs',)), (head, 'head', ('body',)), (arms, 'armF', ('body', 'head'))]
    else:
        head = [(x, y + o, ch) for x, y, ch in helmet(False, 3)]                            # the back of his helmet, rows 7-14
        arms = []
        for side in (-1, 1):
            x = 9 if side < 0 else 21
            arms += rect(x, 13 + o, 2, 2, 'J') + [(x, 12 + o, 'T'), (x + 1, 12 + o, 'T')]
            arms += rect(x + (1 if side < 0 else -1), 8 + o, 2, 4, 'K') + [(x + (1 if side < 0 else -1), 7 + o, 'K'), (x + (2 if side < 0 else 0), 7 + o, 'k')]
        body = rect(10, 14 + o, 12, 2, 'J') + [(21, 14 + o, 'j'), (21, 15 + o, 'j')]      # the shoulder pads
        body += rect(11, 16 + o, 10, 2, 'J') + rect(12, 18 + o, 8, 1, 'J') + rect(12, 19 + o, 8, 1, 'T')   # his back to the belt
        body += [(13, 16 + o, 'T'), (14, 16 + o, 'T'), (17, 16 + o, 'T'), (18, 16 + o, 'T'), (14, 17 + o, 'T'), (17, 17 + o, 'T'),
                 (13, 18 + o, 'T'), (14, 18 + o, 'T'), (17, 18 + o, 'T'), (18, 18 + o, 'T')]
        body += [(20, 16 + o, 'j'), (20, 17 + o, 'j'), (19, 18 + o, 'j')]
        legs = rect(12, 20 + o, 3, 3, 'P') + rect(17, 20 + o, 3, 3, 'P') + rect(15, 20 + o, 2, 1, 'P')
        legs += [(12, y + o, 'Q') for y in range(20, 23)] + [(19, y + o, 'Q') for y in range(20, 23)]
        legs += rect(12, 23 + o, 3, 1, 'S') + rect(17, 23 + o, 3, 1, 'S')
        legs += rect(11, 24 + o, 4, 3, 'c') + rect(17, 24 + o, 4, 3, 'c') + [(12, 25 + o, 'n'), (13, 25 + o, 'n'), (18, 25 + o, 'n'), (19, 25 + o, 'n')]
        parts = [(arms, 'armB', ()), (head, 'head', ('armB',)), (body, 'body', ('head', 'armB')), (legs, 'legs', ('body',))]
    c = Cell()
    for px, grp, over in parts:
        c.part(px, grp, over=over)
    return creases(c)


DIVE_END_ON_SQUASH = 0.6          # the profile's length kept, end on (owner chose this over drawing him end on, 2026-12-07)


def _squashedProfile(row, keep=DIVE_END_ON_SQUASH):
    """The sheet's own profile frame (`dive`, `down`), shortened along its length about the anchor: a man laid out at an
    angle to the camera. The drawn end-on bodies (`_diveBody`) were tried twice and read as *"road kill"*; the profile is
    the frame everyone already reads as a dive, so it is kept, foreshortened."""
    man = json.load(open(MANIFEST))
    r = next(a for a in man['animations'] if a['name'] == row)['row']
    sheet = Image.open(SHEET).convert('RGBA')
    src = sheet.crop((0, r * N, N, r * N + N)).load()
    inv = {tuple(int(KEY[k][i:i + 2], 16) for i in (1, 3, 5)): k for k in KEY}
    c = Cell()
    ax = 15.5
    for x in range(N):
        sx = int(round(ax + (x - ax) / keep))                # nearest source column for this one
        if not 0 <= sx < N:
            continue
        for y in range(N):
            px = src[sx, y]
            if px[3] and px[:3] in inv:
                c.g[y][x] = (inv[px[:3]], 'body')
    return c


def diveFrames(name):
    if DIVE_END_ON_PROFILE:
        return [_squashedProfile('dive' if name.startswith('dive') else 'down')]
    front = 'Toward' in name
    return [_diveBody(front, 2 if name.startswith('dive') else 0)]


DIVE_END_ON_PROFILE = False         # (the squashed profile, tried 2026-12-07: *"it just looks like the side on but shorter"*)


def rigFrames(name):
    """A row's frames from the rig (`rig.js`), each 32 strings of its KEY characters."""
    js = 'const r=require(%s); process.stdout.write(JSON.stringify(r.frames(%s)))' % (json.dumps(str(HERE / 'rig.js')), json.dumps(name))
    return json.loads(subprocess.run(['node', '-e', js], check=True, capture_output=True, text=True).stdout)


def fromRig(rows, mirror=False):
    """A rig frame as a Cell; mirrored, it is flipped about the anchor's x (16) to face left."""
    c = Cell()
    for y, line in enumerate(rows):
        for x, ch in enumerate(line):
            X = N - x if mirror else x
            if ch != '.' and 0 <= X < N:
                c.g[y][X] = (ch, 'rig')
    return c


def spin():
    """The spin: side (the plant), back, other side (the step through), front. The views sink a pixel (bob 1) to stand as
    low as the rig's two frames, so he does not bob as the view changes."""
    plant, step = rigFrames('spin')
    return [fromRig(plant), frame(False, 0, 1, 1, True), fromRig(step, mirror=True), frame(True, 1, 0, 1, True)]


def paint(img, cell, col, row):
    px = img.load()
    for y in range(N):
        for x in range(N):
            v = cell.g[y][x]
            h = KEY[v[0]] if v else None
            px[col * N + x, row * N + y] = (int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16), 255) if h else (0, 0, 0, 0)


def rowFrames(name):
    """A row's frames by name; a `Look` suffix draws the same body with the head turned (`head`)."""
    global LOOK
    m = re.match(r'^(.*)Look(Right|Left)$', name)
    if m:
        LOOK = m.group(2)
        try:
            return rowFrames(m.group(1))
        finally:
            LOOK = ''
    if name == 'spin':
        return spin()
    if name in CELEBS:
        return celebration(name)
    if name in ('blockToward', 'blockAway'):
        return [blockFrame(name == 'blockToward', d) for d in (0, 1)]
    if name in ('diveToward', 'diveAway', 'downToward', 'downAway'):
        return diveFrames(name)
    if name in ('throwToward', 'throwAway'):
        return [throwFrame(name == 'throwToward', r) for r in (False, True)]
    base = next((g for g in GAITS if name.startswith(g)), None)
    front, carry = 'Toward' in name, name.endswith('Carry')
    return gait(base, front, carry) if base else cycle(front=front, carry=carry)


def main(names=None):
    """Draw these rows into the sheet: in place where the sheet has them, appended where it does not. Named rows only
    when given (`views.py robot chicken shuffle`), so the others -- which may have been drawn over -- are left alone."""
    man = json.load(open(MANIFEST))
    anims = man['animations']
    run = next(a for a in anims if a['name'] == 'run')
    sheet = Image.open(SHEET).convert('RGBA')
    for name in (names or ROWS):
        entry = next((a for a in anims if a['name'] == name), None)
        if entry is None:
            # a new row takes the frame rate of the profile row it stands in for (the page reads it for the walk)
            like = next((a for a in anims if a['name'] == name.split('Look')[0]), None) or \
                next((a for a in anims if a['name'] == name.split('Toward')[0].split('Away')[0]), run)
            entry = {'name': name, 'row': max(a['row'] for a in anims) + 1}
            if like.get('fps'):
                entry['fps'] = like['fps']
            anims.append(entry)
        frames = rowFrames(name)
        entry['frames'] = len(frames)
        need = (max(sheet.width, len(frames) * N), max(sheet.height, (entry['row'] + 1) * N))
        if need != sheet.size:
            grown = Image.new('RGBA', need, (0, 0, 0, 0)); grown.paste(sheet, (0, 0)); sheet = grown
        sheet.paste(Image.new('RGBA', (sheet.width, N), (0, 0, 0, 0)), (0, entry['row'] * N))
        for j, cell in enumerate(frames):
            paint(sheet, cell, j, entry['row'])
    sheet.save(SHEET)
    json.dump(man, open(MANIFEST, 'w'), indent=2)
    print('rows %s redrawn; sheet %dx%d' % (', '.join(names or ROWS), sheet.width, sheet.height))


if __name__ == '__main__':
    import sys
    main(sys.argv[1:] or None)
