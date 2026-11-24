"""Build the film page: the template with a reel, the sprite sheets, the stadium and the effects, as one HTML file.

    .venv/bin/python tools/viewer/film/build.py [reel.json] [out.html] [--demo demo.json]

Reads `film_views.html`, `reel.json` (from `build_reel.py`) and `sprites/players.json` + `sprites/players.png` and `sprites/ball.json` +
`sprites/ball.png` (see `sprites/README.md`), all beside this script, and writes `out/film_views.html`, which opens straight from disk. Without a
sheet the page draws its built-in players.

The stadium at each level and the effects sheet are the placeholder art from `art/`, drawn for the reel's two clubs (home colours and
lettering, the visitors' kit) by `art/bgs.py` and `art/fxsheet.py` into `out/assets/HOME_AWAY/` the first time a matchup is built.
`art/crests.py` must have run once first (it writes the crests the stadium paints). A demo file lays glitches and power-ups over chosen
plays, since the tape does not record them: `{"<play index>": {"glitch": [{"who": k, "t": s, "level": 1-3}], "power": {"who": k, "t": s}}}`."""
import base64
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(HERE, 'art')


def sheet_json(name):
    """A sheet's manifest with its PNG inlined, or 'null' when either file is missing."""
    man, png = os.path.join(HERE, 'sprites', name + '.json'), os.path.join(HERE, 'sprites', name + '.png')
    if not (os.path.exists(man) and os.path.exists(png)):
        return 'null'
    m = json.load(open(man))
    m['image'] = 'data:image/png;base64,' + base64.b64encode(open(png, 'rb').read()).decode()
    return json.dumps(m, separators=(',', ':'))


def uri(path, mime):
    return 'data:%s;base64,%s' % (mime, base64.b64encode(open(path, 'rb').read()).decode())


def art_assets(home, away):
    """The six stadium backgrounds, the seven kick-camera strips (level 0 twice, once facing its diamond), the tops of the stands above them at levels 3-5 and the effects sheet for this matchup, drawn once and
    kept in out/assets."""
    d = os.path.join(HERE, 'out', 'assets', '%s_%s' % (home, away))
    if not all(os.path.exists(os.path.join(d, f)) for f in ['fx.json', 'fx.png'] + ['bg%d.webp' % t for t in range(6)]
               + ['kick%d.webp' % t for t in range(6)] + ['kick0d.webp'] + ['kicktop%d.webp' % t for t in (3, 4, 5)]
               + ['bg%dc%d.webp' % (t, c) for t in range(6) for c in (0, 1)]):
        if not os.path.isdir(os.path.join(ART, 'crests')):
            sys.exit('no crests: run art/crests.py from the repo root first')
        for script in ('bgs.py', 'fxsheet.py'):
            subprocess.run([sys.executable, os.path.join(ART, script), home, away, d], check=True, stdout=subprocess.DEVNULL)
    fx = json.load(open(os.path.join(d, 'fx.json')))
    fx['image'] = uri(os.path.join(d, 'fx.png'), 'image/png')
    bgs = [uri(os.path.join(d, 'bg%d.webp' % t), 'image/webp') for t in range(6)]
    bgs += [uri(os.path.join(d, 'bg%dc%d.webp' % (t, c)), 'image/webp') for t in range(6) for c in (0, 1)]   # 6-17: cheering
    return (json.dumps(fx, separators=(',', ':')), json.dumps(bgs),
            json.dumps([uri(os.path.join(d, f), 'image/webp') for f in ['kick%d.webp' % t for t in range(6)] + ['kick0d.webp']
                                                                       + ['kicktop%d.webp' % t for t in (3, 4, 5)]]))


def intro(r):
    h, a, last = r['home'], r['away'], r['plays'][-1]
    return ('%d plays from a physical game, %s %s against %s %s (%s %s, %s %s after the last of them), played on the current engine '
            'in the placeholder art: the stadium by level (switch it below), the ring at the ball carrier\'s feet and the effects '
            'wherever the engine\'s tape records the event. Between plays the players get up, walk back, huddle and break into '
            'the next formation. Use <b>Between snaps</b> to speed it up, or click any play in the list to jump to it.'
            % (len(r['plays']), h['city'], h['name'], a['city'], a['name'], h['abbr'], last.get('home', 0), a['abbr'], last.get('away', 0)))


def build(reel=None, out=None, sprites=True, demo=None):
    reel = reel or os.path.join(HERE, 'reel.json')
    out = out or os.path.join(HERE, 'out', 'film_views.html')
    r = json.load(open(reel))
    page = open(os.path.join(HERE, 'film_views.html')).read()
    page = page.replace('__INTRO__', intro(r))
    page = page.replace('__REEL__', open(reel).read().replace('</', '<\\/'))
    sheet = sheet_json('players') if sprites else 'null'
    page = page.replace('__SPRITES__', sheet)
    page = page.replace('__BALL__', sheet_json('ball') if sprites else 'null')
    fx, bgs, kicks = art_assets(r['home']['abbr'], r['away']['abbr'])
    page = page.replace('__FX__', fx).replace('__BG__', bgs).replace('__KICK__', kicks)
    page = page.replace('__DEMO__', open(demo).read() if demo else '{}')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, 'w').write(page)
    return out, sheet != 'null'


if __name__ == '__main__':
    args, demo = sys.argv[1:], None
    if '--demo' in args:
        i = args.index('--demo'); demo = args[i + 1]; del args[i:i + 2]
    path, used = build(*args[:2], demo=demo)
    print('%s (%s)' % (path, 'hand-drawn sprite sheet' if used else 'built-in players'))
