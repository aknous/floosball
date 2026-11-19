"""Write chosen rows of the rig (`rig.js`) into players.png / players.json, leaving every other row as it is.

    python3 tools/viewer/film/sprites/src/rig_rows.py slide          (from the repo root; needs node)

A row the sheet already has is redrawn in place; a new one is added at the bottom. So a hand-drawn row is never touched
unless it is named here -- the way `views.py` adds its rows -- and a new animation reaches the sheet without rebuilding
the rows drawn over by hand.
"""
import json
import pathlib
import subprocess
import sys

from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
SHEET = HERE.parent / 'players.png'
MANIFEST = HERE.parent / 'players.json'
N = 32


def rigFrames(name):
    js = "const r=require(%s); process.stdout.write(JSON.stringify({rows: r.frames(%s), key: r.KEY}))" % (
        json.dumps(str(HERE / 'rig.js')), json.dumps(name))
    out = json.loads(subprocess.run(['node', '-e', js], check=True, capture_output=True, text=True).stdout)
    return out['rows'], out['key']


def rgba(hexColour):
    h = hexColour.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


def main(names):
    sheet = Image.open(SHEET).convert('RGBA')
    manifest = json.load(open(MANIFEST))
    anims = manifest['animations']
    for name in names:
        if name == 'spin':                                 # half profile, half front and back views: views.py writes it
            sys.exit('the spin row is written by views.py (it mixes the rig\'s profiles with the front and back views)')
        frames, key = rigFrames(name)
        entry = next((a for a in anims if a['name'] == name), None)
        if entry is None:
            entry = {'name': name, 'row': max(a['row'] for a in anims) + 1, 'frames': len(frames)}
            anims.append(entry)
        entry['frames'] = len(frames)
        row = entry['row']
        width = max(sheet.width, len(frames) * N)
        height = max(sheet.height, (row + 1) * N)
        if (width, height) != sheet.size:
            grown = Image.new('RGBA', (width, height), (0, 0, 0, 0))
            grown.paste(sheet, (0, 0))
            sheet = grown
        sheet.paste(Image.new('RGBA', (sheet.width, N), (0, 0, 0, 0)), (0, row * N))
        for i, rows in enumerate(frames):
            for y, line in enumerate(rows):
                for x, ch in enumerate(line):
                    if ch != '.':
                        sheet.putpixel((i * N + x, row * N + y), rgba(key[ch]))
        print('%s: row %d, %d frames' % (name, row, len(frames)))
    sheet.save(SHEET)
    json.dump(manifest, open(MANIFEST, 'w'), indent=2)


if __name__ == '__main__':
    main(sys.argv[1:] or ['slide'])
