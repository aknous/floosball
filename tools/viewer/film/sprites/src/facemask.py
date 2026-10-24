"""A two-bar facemask on every profile frame of players.png.

    python3 tools/viewer/film/sprites/src/facemask.py [--preview out.png]     (from the repo root)

⚠️ THE CAGE WAS ONE BAR (owner, 2026-10-24: *"the players only have a single bar facemasks"*). In profile the mask was a
single grey bar jutting from the chin. Each frame's bar (a run of 3+ mask pixels, `mask` #94a3b8) gets an upright at its
front end and a short upper bar running back from it in front of the eyes, outlined where it meets empty space -- the
bar it had becomes the chin bar of a cage. A frame already caged is left alone, so it can be run again; a frame with no
such bar (the face turned up or the man on the ground) is not touched.
"""
import pathlib
import sys

from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
SHEET = HERE.parent / 'players.png'
MASK = (0x94, 0xa3, 0xb8, 255)
OUTL = (0x0b, 0x12, 0x20, 255)
N = 32


def bars(px, x0, y0):
    """Each run of 3+ mask pixels in the cell: (y, first x, last x), cell coordinates."""
    out = []
    for y in range(N):
        run = []
        for x in range(N + 1):
            if x < N and px[x0 + x, y0 + y] == MASK:
                run.append(x)
                continue
            if len(run) >= 3:
                out.append((y, run[0], run[-1]))
            run = []
    return out


def cage(px, x0, y0):
    """Add the upright and the upper bar to the cell's chin bar. True if it changed anything."""
    bs = bars(px, x0, y0)
    if len(bs) != 1:
        return False                          # none (no profile face) or already caged / a front view
    y, xa, xe = bs[0]
    if y < 3 or px[x0 + xe, y0 + y - 1] == MASK:
        return False
    new = [(xe, y - 1), (xe, y - 2), (xe - 1, y - 2)]          # the upright, then the upper bar back toward the face
    for x, yy in new:
        px[x0 + x, y0 + yy] = MASK
    for x, yy in new:                                         # outlined where the cage meets empty space
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            X, Y = x + dx, yy + dy
            if 0 <= X < N and 0 <= Y < N and px[x0 + X, y0 + Y][3] == 0:
                px[x0 + X, y0 + Y] = OUTL
    return True


def main():
    preview = sys.argv[sys.argv.index('--preview') + 1] if '--preview' in sys.argv else None
    im = Image.open(SHEET).convert('RGBA')
    before = im.copy()
    px = im.load()
    n = 0
    for row in range(im.height // N):
        for col in range(im.width // N):
            n += cage(px, col * N, row * N)
    if preview:
        picks = [(0, 0), (1, 0), (1, 3), (3, 0), (4, 0), (18, 2), (21, 0), (26, 0)]   # stand, run, block, throw, jog, stance, ready
        out = Image.new('RGBA', (len(picks) * N, 2 * N), (40, 110, 60, 255))
        for i, (r, c) in enumerate(picks):
            out.alpha_composite(before.crop((c * N, r * N, c * N + N, r * N + N)), (i * N, 0))
            out.alpha_composite(im.crop((c * N, r * N, c * N + N, r * N + N)), (i * N, N))
        out.resize((out.width * 8, out.height * 8), Image.NEAREST).save(preview)
        print('preview: %d frames would change' % n)
        return
    im.save(SHEET)
    print('%d frames caged' % n)


if __name__ == '__main__':
    main()
