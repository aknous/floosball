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
               + ['bg%d%s%d.webp' % (t, k, c) for k in ('h', 'a') for t in range(6) for c in (0, 1)]):
        if not os.path.isdir(os.path.join(ART, 'crests')):
            sys.exit('no crests: run art/crests.py from the repo root first')
        for script in ('bgs.py', 'fxsheet.py'):
            subprocess.run([sys.executable, os.path.join(ART, script), home, away, d], check=True, stdout=subprocess.DEVNULL)
    fx = json.load(open(os.path.join(d, 'fx.json')))
    fx['image'] = uri(os.path.join(d, 'fx.png'), 'image/png')
    bgs = [uri(os.path.join(d, 'bg%d.webp' % t), 'image/webp') for t in range(6)]
    bgs += [uri(os.path.join(d, 'bg%d%s%d.webp' % (t, k, c)), 'image/webp')   # 6-17: the home fans cheering, 18-29: the visitors'
            for k in ('h', 'a') for t in range(6) for c in (0, 1)]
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


def kits_json():
    """The kits set by hand (`kits.json`, owner 2026-11-27): {ABBR: {home: {part: colour}, away: {...}}}; the page's `kitOf`."""
    path = os.path.join(HERE, 'kits.json')
    return open(path).read().replace('</', '<\\/') if os.path.exists(path) else '{}'


def crests(r):
    """Each club's crest as a 64px data URL, keyed by abbreviation (`art/crests.py` paints them at 256), for the +FP toasts."""
    import base64, io
    from PIL import Image
    out = {}
    for side in ('home', 'away'):
        t = r[side]
        path = os.path.join(ART, 'crests', '%s_256.png' % t['name'])
        if not os.path.exists(path):
            continue
        buf = io.BytesIO()
        Image.open(path).convert('RGBA').resize((64, 64), Image.LANCZOS).save(buf, 'PNG')
        out[t['abbr']] = 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()
    return out


def with_replays(r):
    """A reel's plays given the live game's slow-motion replays (`film_live.replayFor`), so the film page shows them too."""
    root = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
    if root not in sys.path:
        sys.path.insert(0, root)
    import film_live
    for p in r.get('plays') or []:
        if 'replay' not in p:
            rp = film_live.replayFor(p)
            if rp is not None:
                p['replay'] = rp
    return r


def build(reel=None, out=None, sprites=True, demo=None):
    reel = reel or os.path.join(HERE, 'reel.json')
    out = out or os.path.join(HERE, 'out', 'film_views.html')
    r = json.load(open(reel))
    page = open(os.path.join(HERE, 'film_views.html')).read()
    page = page.replace('__INTRO__', intro(r))
    with_replays(r)
    page = page.replace('__REEL__', json.dumps(r, separators=(',', ':')).replace('</', '<\\/'))
    page = page.replace('__KITS__', kits_json())
    sheet = sheet_json('players') if sprites else 'null'
    page = page.replace('__SPRITES__', sheet)
    page = page.replace('__BALL__', sheet_json('ball') if sprites else 'null')
    page = page.replace('__FACES__', sheet_json('faces'))
    fx, bgs, kicks = art_assets(r['home']['abbr'], r['away']['abbr'])
    page = page.replace('__FX__', fx).replace('__BG__', bgs).replace('__KICK__', kicks)
    page = page.replace('__DEMO__', open(demo).read() if demo else '{}')
    page = page.replace('__CRESTS__', json.dumps(crests(r)))
    page = page.replace('__LIVE__', 'null')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, 'w').write(page)
    return out, sheet != 'null'


def build_kitroom(reel, out):
    """The kit room (owner, 2026-11-27; the page's `kitRoom`): the page with one play, no stadium, and every club's colours
    and crest, to set each club's kits by hand. Its picks go into `kits.json`."""
    import base64, io, tempfile
    from PIL import Image
    r = json.load(open(reel))
    r['plays'] = r['plays'][:1]
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
        json.dump(r, f)
    build(f.name, out)
    os.unlink(f.name)
    clubs = []
    for t in json.load(open(os.path.join(ART, 'teams.json'))):
        crest, path = None, os.path.join(ART, 'crests', '%s_256.png' % t['name'])
        if os.path.exists(path):
            buf = io.BytesIO()
            Image.open(path).convert('RGBA').resize((48, 48), Image.LANCZOS).save(buf, 'PNG')
            crest = 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()
        clubs.append({'abbr': t['abbr'], 'city': t['city'], 'name': t['name'], 'color': t['color'],
                      'secondaryColor': t.get('secondary'), 'tertiaryColor': t.get('tertiary'), 'crest': crest})
    page = open(out).read()
    page = page.replace('<title>Floosball Film</title>', '<title>Floosball Kit Room</title>', 1)
    import re
    page = re.sub(r'(<script type="application/json" id="(?:stadium|kickstrips)">).*?(</script>)', r'\1[]\2', page, flags=re.S)
    page = page.replace('__CLUBS__', json.dumps(clubs, separators=(',', ':')))
    open(out, 'w').write(page)
    return out


if __name__ == '__main__':
    args, demo = sys.argv[1:], None
    if '--kitroom' in args:
        args.remove('--kitroom')
        print(build_kitroom(*args[:2]))
        sys.exit(0)
    if '--demo' in args:
        i = args.index('--demo'); demo = args[i + 1]; del args[i:i + 2]
    path, used = build(*args[:2], demo=demo)
    print('%s (%s)' % (path, 'hand-drawn sprite sheet' if used else 'built-in players'))
