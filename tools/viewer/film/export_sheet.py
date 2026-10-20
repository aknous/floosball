"""Export the built-in players as a starter sprite sheet in key colours: sprites/players.png + sprites/players.json.

    .venv/bin/python tools/viewer/film/export_sheet.py [--force]

Draw over the PNG (Aseprite or any pixel editor) and rebuild the page (`build.py`): the page then uses your frames. The
layout, the anchor and the key colours are in `sprites/README.md`. ⚠️ It will not overwrite an existing players.png
without --force -- that would throw away hand-drawn frames.

How: the page draws the sheet (`window.__filmTools.keySheet`) and a headless Chrome screenshots it at one pixel to one
pixel on a transparent background; the result is checked to hold only the key and fixed colours."""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build as B   # noqa: E402

CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
ANIMS = [('stand', 2, 1.1), ('run', 4, 9.0), ('walk', 4, 4.2), ('block', 2, 3.0), ('throw', 2, None), ('reach', 1, None),
         ('celebrate', 2, 4.0), ('kneel', 1, None), ('dive', 1, None), ('down', 1, None),
         ('stiffarm', 2, None), ('juke', 2, None), ('spin', 4, None), ('hurdle', 3, None), ('leap', 2, None),
         ('stretch', 1, None), ('pumpfake', 1, None), ('swipe', 1, None)]
KEYS = {'helmet': '#ff0000', 'helmetLit': '#ff8080', 'stripe': '#ffff00', 'jersey': '#00ff00', 'jerseyDark': '#008000',
        'trim': '#ff8000', 'pants': '#0000ff', 'pantsDark': '#000080', 'socks': '#00ffff', 'socksDark': '#008080',
        'skin': '#ff00ff', 'skinDark': '#800080'}
FIXED = {'outline': '#0b1220', 'facemask': '#94a3b8', 'cleats': '#111827', 'ball': '#7a3d14', 'laces': '#f8fafc'}
CELL, ANCHOR = 32, [16, 30]


def main():
    png, man = os.path.join(HERE, 'sprites', 'players.png'), os.path.join(HERE, 'sprites', 'players.json')
    if os.path.exists(png) and '--force' not in sys.argv:
        sys.exit('%s exists; pass --force to overwrite it with the built-in frames' % png)
    tmp = tempfile.mkdtemp(prefix='sheet_')
    page, _ = B.build(out=os.path.join(tmp, 'page.html'), sprites=False)
    html = open(page).read().replace('<script type="application/json" id="reel">', '<script>window.__filmNoStart = true</script>\n<script type="application/json" id="reel">', 1)
    html = ('<!doctype html><html><head><meta charset="utf-8"></head><body style="margin:0;background:transparent">' + html +
            '<script>setTimeout(() => { const c = window.__filmTools.keySheet(); document.body.innerHTML = ""; '
            'document.body.style.background = "transparent"; document.documentElement.style.background = "transparent"; '
            'c.style.cssText = "position:fixed;left:0;top:0;image-rendering:pixelated"; document.body.appendChild(c); }, 200)</script></body></html>')
    open(page, 'w').write(html)
    shot = os.path.join(tmp, 'shot.png')
    subprocess.run([CHROME, '--headless=new', '--disable-gpu-sandbox', '--force-device-scale-factor=1', '--hide-scrollbars',
                    '--default-background-color=00000000', '--virtual-time-budget=1500',
                    '--window-size=%d,%d' % (max(n for _, n, _ in ANIMS) * CELL + 64, len(ANIMS) * CELL + 64),   # the whole sheet in the shot
                    '--screenshot=' + shot, 'file://' + page], capture_output=True)
    from PIL import Image
    cols = max(n for _, n, _ in ANIMS)
    im = Image.open(shot).convert('RGBA')
    if im.width < cols * CELL or im.height < len(ANIMS) * CELL:
        sys.exit('the screenshot (%dx%d) is smaller than the sheet' % im.size)
    im = im.crop((0, 0, cols * CELL, len(ANIMS) * CELL))
    allowed = {tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) for h in list(KEYS.values()) + list(FIXED.values())}
    import numpy as np
    px = np.array(im).reshape(-1, 4)
    stray = {tuple(int(v) for v in p[:3]) for p in px[px[:, 3] > 0]} - allowed
    if stray:
        sys.exit('the export picked up colours outside the key: %s' % sorted(stray)[:8])
    os.makedirs(os.path.dirname(png), exist_ok=True)
    im.save(png)
    json.dump({'cell': [CELL, CELL], 'anchor': ANCHOR, 'scale': 1, 'facing': 'right',
               'animations': [dict({'name': n, 'row': r, 'frames': f}, **({'fps': fps} if fps else {})) for r, (n, f, fps) in enumerate(ANIMS)],
               'keys': KEYS, 'fixed': FIXED}, open(man, 'w'), indent=2)
    print('%s  %dx%d, %d animations' % (png, im.width, im.height, len(ANIMS)))
    print(man)


if __name__ == '__main__':
    main()
