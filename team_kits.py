"""Each club's kits, as the broadcast dresses its players (owner, 2026-11-27: *"we also have to make sure that the jersey on
every player page matches the kits"*).

The kits are set by hand in the Kit Room (the film page's kit room mode) and kept in `tools/viewer/film/kits.json`; what a
club wears in every part, hand-set or worked out, is resolved by the film page's own dressing (`kitOf`) into
`tools/viewer/film/kits_resolved.json` by `tools/viewer/film/art/resolve_kits.mjs`. This module only reads that file, so
the site's pages and the broadcast cannot disagree about a colour.

⚠️ REGENERATE `kits_resolved.json` WHENEVER `kits.json` OR A CLUB'S COLOURS CHANGE: `python build.py --kitroom REEL OUT`,
then `node art/resolve_kits.mjs OUT kits_resolved.json` (from tools/viewer/film). A club missing from it has no kit here
and the site falls back to its colours."""
import json
import os

KITS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools', 'viewer', 'film', 'kits_resolved.json')
PARTS = ('helmet', 'stripe', 'mask', 'jersey', 'trim', 'pants', 'piping', 'socks')
_CACHE = {'mtime': None, 'kits': {}}


def _kits():
    """The resolved kits, read again only when the file changes."""
    try:
        m = os.path.getmtime(KITS_PATH)
    except OSError:
        return {}
    if m != _CACHE['mtime']:
        try:
            with open(KITS_PATH) as f:
                _CACHE['kits'] = json.load(f)
        except (OSError, ValueError):
            _CACHE['kits'] = {}
        _CACHE['mtime'] = m
    return _CACHE['kits']


def kitOf(abbr):
    """A club's kits, {'home': {part: '#rrggbb'}, 'away': {...}}, or None when it has none."""
    k = _kits().get(abbr) if abbr else None
    if not k:
        return None
    return {side: {p: k[side][p] for p in PARTS if p in k.get(side, {})} for side in ('home', 'away') if side in k}
