"""The Kit Room's saved picks into `kits.json` (owner, 2026-11-27: the kits set by hand, club by club).

    python art/kits_from_store.py DIR        (from tools/viewer/film)

DIR holds the Kit Room artifact's `kits` collection as one JSON file a club (`<ABBR>.json`: {home: {part: colour},
away: {...}, done}), as Claude's `ArtifactData list ... out_dir` saves it. Only the eight parts and real colours are kept.
Then resolve every club's whole kit for the site (`art/resolve_kits.mjs`, see `team_kits.py`)."""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARTS = ('helmet', 'stripe', 'mask', 'jersey', 'trim', 'pants', 'piping', 'socks')
HEX = re.compile(r'^#[0-9a-f]{6}$')


def main(src):
    out, done = {}, 0
    files = sorted(glob.glob(os.path.join(src, '*.json')))
    for path in files:
        d = json.load(open(path))
        d = d.get('data', d)
        k = {side: {p: v.lower() for p, v in (d.get(side) or {}).items() if p in PARTS and isinstance(v, str) and HEX.match(v.lower())}
             for side in ('home', 'away')}
        done += bool(d.get('done'))
        if k['home'] or k['away']:
            out[os.path.basename(path)[:-5]] = k
    old = json.load(open(os.path.join(HERE, 'kits.json'))) if os.path.exists(os.path.join(HERE, 'kits.json')) else {}
    changed = sorted(a for a in set(old) | set(out) if old.get(a) != out.get(a))
    json.dump(out, open(os.path.join(HERE, 'kits.json'), 'w'), indent=1, sort_keys=True)
    print('%d clubs read, %d with picks, %d done; changed: %s' % (len(files), len(out), done, ', '.join(changed) or 'none'))


if __name__ == '__main__':
    main(sys.argv[1])
