"""The players' faces from Dotto Emoji: one a personality, a good-mood face and a bad-mood one.

    python3 tools/viewer/film/sprites/src/dotto_faces.py          (from the repo root; writes sprites/faces.png + faces.json)

⚠️ REAL EMOJI, DRAWN AS PIXEL ART (owner, 2026-12-07: *"i want to try using actual emojis (faces or people only) for the
personalities"*, then *"ok lets go with dotto and see how it looks"*). Our own tinted faces (`faces.py`) and the system's
emoji cut down to 16 px (too soft, then too messy) were tried first. Dotto Emoji is a 16 x 16 pixel-art emoji set with
black outlines like the players'. The sheet and its list are vendored in `dotto/`: `dotto_emoji.png` is the set's
`Dotto Emoji.png`, 16 cells a row, each line of `emoji_list.txt` starting a new row (a line longer than 16 runs on into the
next). Its people are not drawn yet, so every pick is a face.

LICENCE: Dotto Emoji by Henry Chandler and the Meritite Union, CC BY-SA 4.0 (`dotto/LICENSE.md`,
https://github.com/meritite-union/dotto-emoji). Used unmodified; credit it wherever the faces are shown.

The sheet is the one `faces.py` wrote: a row a personality in `PICKS` order, good in column 0 and bad in column 1.
"""
import json
import pathlib

from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE / 'dotto'
SHEET, MANIFEST = HERE.parent / 'faces.png', HERE.parent / 'faces.json'
N = 16

PICKS = {   # personality: (good, bad) -- chosen with the owner, 2026-12-07
    'melancholy': ('🥲', '😢'), 'stoic': ('😐', '😑'), 'chill': ('😌', '😓'), 'cool': ('😎', '😒'),
    'lively': ('🤩', '😩'), 'fiery': ('😤', '🤬'), 'unhinged': ('🤪', '🥴'), 'wholesome': ('🥰', '🥺'),
    'goofy': ('😜', '🫠'), 'alien': ('👽', '👾'), 'android': ('🤖', '🤖'), 'prophet': ('😇', '😔'),
    'cursed': ('😈', '💀'), 'time_traveler': ('🧐', '😵'), 'sleepwalker': ('😴', '🥱'), 'superstitious': ('😬', '😨'),
    'oblivious': ('🙂', '😯'), 'prankster': ('😏', '😝'), 'vain': ('😘', '🙄'), 'fossil': ('🥸', '😫'),
    'ghost': ('👻', '😱'), 'perfectionist': ('🤓', '😖'), 'paranoid': ('🫣', '😰'), 'poetic': ('🥹', '😞'),
    'dramatic': ('😂', '😭'), 'trash_talker': ('😆', '😠'), 'mystic': ('🫥', '😵‍💫'), 'knight': ('🫡', '😣'),
}


def clusters(s):
    """The emoji in a line: a code point with whatever joins on to it (ZWJ sequences, variation selectors, skin tones)."""
    out, cur, join = [], '', False
    for ch in s:
        o = ord(ch)
        if ch.isspace():
            if cur:
                out.append(cur)
            cur, join = '', False
            continue
        if cur and (join or o in (0xFE0F, 0xFE0E, 0x20E3) or 0x1F3FB <= o <= 0x1F3FF or 0xE0020 <= o <= 0xE007F):
            cur += ch
            join = False
            continue
        if o == 0x200D:
            cur += ch
            join = True
            continue
        if cur:
            out.append(cur)
        cur = ch
    if cur:
        out.append(cur)
    return out


def cells():
    """emoji -> its cell on the sheet"""
    pos, start = {}, 0
    for line in (SRC / 'emoji_list.txt').read_text(encoding='utf-8').split('\n'):
        es = clusters(line)
        if not es:
            continue
        for i, e in enumerate(es):
            pos.setdefault(e, start + i)
            pos.setdefault(e.replace('️', ''), start + i)
        start += -(-len(es) // N) * N
    return pos


def main():
    src = Image.open(SRC / 'dotto_emoji.png').convert('RGBA')
    pos = cells()
    names = list(PICKS)
    out = Image.new('RGBA', (2 * N, len(names) * N), (0, 0, 0, 0))
    for r, name in enumerate(names):
        for c, e in enumerate(PICKS[name]):
            i = pos.get(e, pos.get(e.replace('️', '')))
            cell = src.crop(((i % N) * N, (i // N) * N, (i % N) * N + N, (i // N) * N + N)) if i is not None else None
            if cell is None or not cell.getbbox():
                raise SystemExit('%s %s: not drawn in Dotto Emoji' % (name, e))
            out.paste(cell, (c * N, r * N))
    out.save(SHEET)
    json.dump({'size': N, 'columns': ['good', 'bad'], 'rows': {n: i for i, n in enumerate(names)},
               'credit': 'Dotto Emoji by Henry Chandler and the Meritite Union, CC BY-SA 4.0'}, open(MANIFEST, 'w'), indent=1)
    print('wrote %s (%d faces)' % (SHEET, 2 * len(names)))


if __name__ == '__main__':
    main()
