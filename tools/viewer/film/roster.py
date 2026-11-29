"""Each team's six players and how good they are, for the film page's players panel and name tags.

`capture.py` records `rosterOf(team)` for both clubs. A game captured before that has none, so `build_reel.py` fills it in
from the league database (`fromDatabase`) -- the players as they are in the database now, which is what the capture read
unless the league has moved on since."""
import os
import sys

SLOTS = ('qb', 'rb', 'wr1', 'wr2', 'te', 'k')
# the physical attributes every player has, then the position skills (a zero is a skill the position does not use)
ATTRS = ('speed', 'agility', 'power', 'hands', 'reach', 'armStrength', 'accuracy', 'routeRunning', 'vision', 'blocking',
         'legStrength')


def rosterOf(team):
    out = []
    for sl in SLOTS:
        p = team.rosterDict.get(sl)
        if p is None:
            continue
        a = p.attributes
        kicker = sl == 'k'
        out.append({'slot': sl, 'pos': p.position.name, 'defPos': None if kicker else p.defensivePosition.name,
                    'name': p.name, 'number': getattr(p, 'currentNumber', None), 'stars': int(p.playerTier.value),
                    'rating': int(p.playerRating), 'off': int(p.offensiveRating),
                    'def': None if kicker else int(p.defensiveRating),
                    'attrs': {k: int(getattr(a, k)) for k in ATTRS if getattr(a, k, 0)},
                    # who he is, for the film's celebrations (owner, 2026-11-25: stoic, performative, fiery)
                    'personality': getattr(a, 'personality', None) or getattr(p, 'personality', None),
                    'discipline': int(getattr(a, 'discipline', 0) or 0)})
    return out


def fromDatabase(abbrs, root):
    """{abbr: roster} for these clubs, read from the repo's league database."""
    for p in (root, os.path.join(root, 'tools')):
        if p not in sys.path:
            sys.path.insert(0, p)
    import parity_check as PCK
    teams = {t.abbr: t for t in PCK._load(os.path.join(root, 'data', 'floosball.db'))}
    return {a: rosterOf(teams[a]) for a in abbrs if a in teams}
