"""Color the civilian rig's frames (civ.json, from civ_rig.js) into RGBA cells."""
import json
import pathlib

import numpy as np

from gen import C, lit, dk, OUTL, PRIM, SEC, WHITE

HERE = pathlib.Path(__file__).resolve().parent
FRAMES = json.load(open(HERE / 'civ.json'))


def palette(kind, skin='c68642', hair='3b2314'):
    sk, hr = C(skin), C(hair)
    base = {'#': OUTL, 'K': sk, 'k': dk(sk, 0.28), 'c': C('111827'), 'l': WHITE, 'E': C('1f2937'),
            'B': C('3b2314'), 'G': C('f8fafc'), 'g': C('cbd5e1'), 'O': C('4b5563'), 'R': C('f97316')}
    if kind == 'coach':
        base.update({'A': PRIM, 'a': dk(PRIM, 0.3), 'V': SEC, 'J': PRIM, 'j': dk(PRIM, 0.3), 'T': SEC,
                     'P': C('d6c7a1'), 'p': C('a8987a')})
    elif kind == 'asst':
        base.update({'A': hr, 'a': lit(hr, 0.25), 'J': C('f1f5f9'), 'j': C('c4ccd6'), 'T': PRIM,
                     'P': C('334155'), 'p': C('1e293b')})
    elif kind == 'ref':
        base.update({'A': C('f8fafc'), 'a': C('cbd5e1'), 'V': C('111827'), 'J': C('f8fafc'), 'j': C('cbd5e1'),
                     'Z': C('111827'), 'T': C('111827'), 'P': C('111827'), 'p': C('0b1220'), 'c': C('0b1220')})
    elif kind == 'bench':
        base.update({'A': hr, 'a': lit(hr, 0.25),
                     'H': PRIM, 'h': lit(PRIM, 0.35), 'Y': SEC, 'J': PRIM, 'j': dk(PRIM, 0.3), 'T': SEC,
                     'P': SEC, 'p': dk(SEC, 0.3), 'S': PRIM, 's': dk(PRIM, 0.3), 'm': C('94a3b8'), 'n': C('5b6577')})
    return base


def cell(style, name, frame, kind, **kw):
    rows = FRAMES[style][name][frame]
    pal = palette(kind, **kw)
    out = np.zeros((32, 32, 4), np.uint8)
    for y, r in enumerate(rows):
        for x, ch in enumerate(r):
            if ch == '.':
                continue
            out[y, x, :3] = np.clip(pal.get(ch, C('ff00ff')), 0, 255)
            out[y, x, 3] = 255
    return out


def frames(style, name, kind, **kw):
    return [cell(style, name, i, kind, **kw) for i in range(len(FRAMES[style][name]))]
