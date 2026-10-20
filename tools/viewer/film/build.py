"""Build the film page: the template with a reel and, when there is one, the hand-drawn sprite sheet, as one HTML file.

    .venv/bin/python tools/viewer/film/build.py [reel.json] [out.html]

Reads `film_views.html`, `reel.json` (from `build_reel.py`) and `sprites/players.json` + `sprites/players.png` (see
`sprites/README.md`), all beside this script, and writes `out/film_views.html`, which opens straight from disk. Without a
sheet the page draws its built-in players."""
import base64
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def build(reel=None, out=None, sprites=True):
    reel = reel or os.path.join(HERE, 'reel.json')
    out = out or os.path.join(HERE, 'out', 'film_views.html')
    page = open(os.path.join(HERE, 'film_views.html')).read()
    page = page.replace('__REEL__', open(reel).read().replace('</', '<\\/'))
    sheet = 'null'
    man, png = os.path.join(HERE, 'sprites', 'players.json'), os.path.join(HERE, 'sprites', 'players.png')
    if sprites and os.path.exists(man) and os.path.exists(png):
        m = json.load(open(man))
        m['image'] = 'data:image/png;base64,' + base64.b64encode(open(png, 'rb').read()).decode()
        sheet = json.dumps(m, separators=(',', ':'))
    page = page.replace('__SPRITES__', sheet)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, 'w').write(page)
    return out, sheet != 'null'


if __name__ == '__main__':
    path, used = build(*(sys.argv[1:3]))
    print('%s (%s)' % (path, 'hand-drawn sprite sheet' if used else 'built-in players'))
