"""Build the film page: the template with a reel and, when there is one, the hand-drawn sprite sheet, as one HTML file.

    .venv/bin/python tools/viewer/film/build.py [reel.json] [out.html]

Reads `film_views.html`, `reel.json` (from `build_reel.py`) and `sprites/players.json` + `sprites/players.png` and `sprites/ball.json` +
`sprites/ball.png` (see `sprites/README.md`), all beside this script, and writes `out/film_views.html`, which opens straight from disk. Without a
sheet the page draws its built-in players."""
import base64
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def sheet_json(name):
    """A sheet's manifest with its PNG inlined, or 'null' when either file is missing."""
    man, png = os.path.join(HERE, 'sprites', name + '.json'), os.path.join(HERE, 'sprites', name + '.png')
    if not (os.path.exists(man) and os.path.exists(png)):
        return 'null'
    m = json.load(open(man))
    m['image'] = 'data:image/png;base64,' + base64.b64encode(open(png, 'rb').read()).decode()
    return json.dumps(m, separators=(',', ':'))


def build(reel=None, out=None, sprites=True):
    reel = reel or os.path.join(HERE, 'reel.json')
    out = out or os.path.join(HERE, 'out', 'film_views.html')
    page = open(os.path.join(HERE, 'film_views.html')).read()
    page = page.replace('__REEL__', open(reel).read().replace('</', '<\\/'))
    sheet = sheet_json('players') if sprites else 'null'
    page = page.replace('__SPRITES__', sheet)
    page = page.replace('__BALL__', sheet_json('ball') if sprites else 'null')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, 'w').write(page)
    return out, sheet != 'null'


if __name__ == '__main__':
    path, used = build(*(sys.argv[1:3]))
    print('%s (%s)' % (path, 'hand-drawn sprite sheet' if used else 'built-in players'))
